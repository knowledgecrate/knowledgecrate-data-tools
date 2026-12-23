"""Email automation: read new emails from the user's own mailbox and run a saved workflow on them.

* One mailbox per account, reached over IMAP with TLS on port 993 only. The address goes through the
  same SSRF guard as Web page to PDF (every resolved address public, connection pinned to the checked
  address, certificate verified for the host name).
* The app password is stored encrypted (it must be readable to log in), never shown again or logged.
* The mailbox is opened read-only: nothing is marked read, moved or deleted. The first check records
  the newest message, so only mail that arrives after connecting is looked at.
* For each new message only the From, Subject and Date headers are read. The whole message is
  downloaded only when one of the user's rules matches, and only up to `max_message_mb`.
* Every matching rule starts a run of its saved workflow through the normal upload path (type checks,
  malware scan, daily job limit). Results are emailed to the account's own address (attached when
  small) and stay under Recent jobs for the plan's retention time.
* The worker has no internet access, so the API does all of this in a background loop. A Redis lock
  makes one API process at a time do it.
"""
from __future__ import annotations

import asyncio
import copy
import email
import html
import imaplib
import ipaddress
import logging
import re
import socket
import ssl
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email import policy
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FileRole, Job, JobFile, JobState, MailConnection, MailRule, MailRun, User, UserStatus, Workflow
from app.services import crypto, plans, settings_store, webfetch
from app.services import workflows as wf

log = logging.getLogger("kc.mail")

PURPOSE = "mail-password"
PORT = 993
TIMEOUT = 30
AUTH_STOP_AFTER = 3  # refused logins in a row before we stop (so the provider doesn't lock the account)
STOP_AFTER = 100  # other failed checks in a row (about 8 hours at 5 minutes)
MAX_ATTACHMENTS = 20
NOTICE_ATTEMPTS = 5
LOCK_KEY = "kc:mail:lock"
FINISHED = (JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED, JobState.EXPIRED)
SOURCES = ("attachments", "email")
_HOST = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
ssl_context: Callable[[], ssl.SSLContext] = ssl.create_default_context  # tests trust their own certificate


class MailError(ValueError):
    """User-facing reason."""


class AuthError(MailError):
    pass


# ---------------------------------------------------------------- who may use it
def settings(db: Session) -> dict:
    return settings_store.get(db, "mail")


def allowed(db: Session, user: User | None) -> bool:
    """Verified accounts on a plan that includes it, with saved workflows (rules run one)."""
    if not user or not user.email_verified_at or user.status != UserStatus.ACTIVE:
        return False
    cfg = settings(db)
    if not cfg.get("enabled", True):
        return False
    ent = plans.entitlements(db, user)
    if not cfg.get("free" if ent["plan"] == "free" else "paid", False):
        return False
    lim = wf.limits(db, ent)
    return bool(lim["enabled"] and lim["saved"] > 0)


# ---------------------------------------------------------------- talking to the mail server
def check_host(host: str, allow=None) -> tuple[str, str]:
    """A plain public host name; returns (host, checked IP address)."""
    host = (host or "").strip().lower().rstrip(".")
    if not _HOST.fullmatch(host):
        raise MailError("Enter the mail server's name, such as imap.gmail.com.")
    try:
        is_ip = bool(ipaddress.ip_address(host))
    except ValueError:
        is_ip = False
    if is_ip:
        raise MailError("Enter the mail server's name, not an IP address.")
    try:
        ip = webfetch.resolve(host, PORT, allow or webfetch.is_public)
    except webfetch.FetchError as e:
        raise MailError(str(e).replace("web address", "mail server")) from None
    return host, ip


def check_folder(folder: str) -> str:
    folder = (folder or "").strip() or "INBOX"
    if len(folder) > 200 or not all(32 <= ord(c) < 127 for c in folder):
        raise MailError("Folder names may use only plain letters, digits and punctuation (up to 200).")
    return folder


class _IMAP(imaplib.IMAP4_SSL):
    """IMAP over TLS to an address checked beforehand; the certificate must match the host name."""

    def __init__(self, ip: str, host: str, port: int, timeout: float):
        self._ip = ip
        super().__init__(host, port, ssl_context=ssl_context(), timeout=timeout)

    def _create_socket(self, timeout):  # noqa: D401 - imaplib hook
        sock = socket.create_connection((self._ip, self.port), timeout)
        return self.ssl_context.wrap_socket(sock, server_hostname=self.host)


def _quote(folder: str) -> str:
    return '"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"'


@dataclass
class Box:
    imap: imaplib.IMAP4_SSL
    uidvalidity: int
    uidnext: int | None

    def close(self) -> None:
        try:
            self.imap.logout()
        except Exception:  # noqa: BLE001
            pass


def open_mailbox(host: str, username: str, password: str, folder: str, allow=None) -> Box:
    host, ip = check_host(host, allow)
    try:
        imap = _IMAP(ip, host, PORT, TIMEOUT)
    except ssl.SSLCertVerificationError:
        raise MailError(f"The certificate of {host} isn't valid, so we didn't send your password.") from None
    except (OSError, imaplib.IMAP4.error, ssl.SSLError):
        raise MailError(f"Couldn't connect to {host} on port 993 (IMAP with TLS).") from None
    box = Box(imap, 0, None)
    try:
        try:
            imap.login(username, password)
        except UnicodeEncodeError:
            raise AuthError("The user name and app password may use only plain letters, digits and punctuation.") from None
        except imaplib.IMAP4.error:
            raise AuthError("The mail server refused the user name or app password. Most providers need an app "
                            "password here, not your normal password, and IMAP switched on.") from None
        typ, _ = imap.select(_quote(folder), readonly=True)
        if typ != "OK":
            raise MailError(f"The folder \"{folder}\" wasn't found in that mailbox.")
        box.uidvalidity = _num(imap.response("UIDVALIDITY")[1]) or 0
        box.uidnext = _num(imap.response("UIDNEXT")[1])
        return box
    except MailError:
        box.close()
        raise
    except (OSError, imaplib.IMAP4.error, ssl.SSLError):
        box.close()
        raise MailError("The connection to the mail server broke off.") from None


def _num(data) -> int | None:
    for d in data or ():
        if d is not None:
            try:
                return int(d)
            except (TypeError, ValueError):
                return None
    return None


def latest_uid(box: Box) -> int:
    if box.uidnext:
        return box.uidnext - 1
    typ, data = box.imap.uid("SEARCH", None, "ALL")
    uids = [int(x) for x in (data[0] or b"").split()] if typ == "OK" else []
    return max(uids, default=0)


def new_uids(box: Box, last_uid: int, limit: int) -> list[int]:
    typ, data = box.imap.uid("SEARCH", None, f"UID {last_uid + 1}:*")
    if typ != "OK":
        raise MailError("The mail server didn't answer a search.")
    return sorted(u for u in (int(x) for x in (data[0] or b"").split()) if u > last_uid)[:limit]


_SIZE = re.compile(rb"RFC822\.SIZE (\d+)")


def fetch_head(box: Box, uid: int) -> tuple[int, bytes]:
    """Size and the From / Subject / Date headers of one message (nothing else is read)."""
    typ, data = box.imap.uid("FETCH", str(uid), "(RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
    if typ != "OK":
        raise MailError("The mail server didn't send a message.")
    for part in data or ():
        if isinstance(part, tuple):
            m = _SIZE.search(part[0])
            return (int(m.group(1)) if m else 0), part[1]
    return 0, b""


def fetch_message(box: Box, uid: int) -> bytes:
    typ, data = box.imap.uid("FETCH", str(uid), "(BODY.PEEK[])")
    if typ != "OK":
        raise MailError("The mail server didn't send a message.")
    for part in data or ():
        if isinstance(part, tuple):
            return part[1]
    return b""


# ---------------------------------------------------------------- reading a message
def _line(s, n: int) -> str:
    return " ".join(str(s or "").split())[:n]


@dataclass
class Mail:
    sender: str = ""
    sender_name: str = ""
    subject: str = ""
    received: datetime | None = None
    attachments: list[tuple[str, bytes]] = field(default_factory=list)
    text: str = ""
    html: str = ""


def parse(raw: bytes, headers_only: bool = False) -> Mail:
    msg = email.message_from_bytes(raw, policy=policy.default)
    m = Mail()
    try:
        name, addr = parseaddr(str(msg.get("From", "")))
    except Exception:  # noqa: BLE001 - a malformed header is just empty
        name, addr = "", ""
    m.sender, m.sender_name = _line(addr, 254), _line(name, 120)
    try:
        m.subject = _line(msg.get("Subject", ""), 200)
    except Exception:  # noqa: BLE001
        m.subject = ""
    try:
        m.received = parsedate_to_datetime(str(msg["Date"])) if msg["Date"] else None
        if m.received and m.received.tzinfo is None:
            m.received = m.received.replace(tzinfo=timezone.utc)
    except Exception:  # noqa: BLE001
        m.received = None
    if headers_only:
        return m
    for part in msg.walk():
        if part.is_multipart() or len(m.attachments) >= MAX_ATTACHMENTS:
            continue
        fn = part.get_filename()
        if fn and part.get_content_disposition() in ("attachment", "inline"):
            data = part.get_payload(decode=True) or b""
            if data:
                m.attachments.append((str(fn), data))
    for kind in ("plain", "html"):
        try:
            body = msg.get_body(preferencelist=(kind,))
            if body is not None and not body.get_filename():
                setattr(m, "text" if kind == "plain" else "html", body.get_content())
        except Exception:  # noqa: BLE001 - unknown charset and the like
            pass
    return m


class _Text(HTMLParser):
    SKIP = {"script", "style", "head", "title"}
    BREAK = {"br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BREAK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(s: str) -> str:
    p = _Text()
    p.feed(s)
    return re.sub(r"\n\s*\n+", "\n\n", "".join(p.out)).strip()


def email_file(m: Mail, ext: str) -> tuple[str, bytes]:
    """The email itself as one file: plain text (.txt) or a simple HTML page (.html)."""
    from app.security import sanitize_filename

    when = m.received.strftime("%d %b %Y %H:%M %Z") if m.received else ""
    head = [("From", f"{m.sender_name} <{m.sender}>" if m.sender_name else m.sender), ("Date", when), ("Subject", m.subject)]
    body = m.text or (html_to_text(m.html) if m.html else "")
    name = sanitize_filename((m.subject or "email")[:80], "email") + ext
    if ext == ".txt":
        return name, ("\n".join(f"{k}: {v}" for k, v in head) + "\n\n" + body).encode()
    rows = "".join(f"<p><b>{k}:</b> {html.escape(v)}</p>" for k, v in head)
    page = (f"<!doctype html><html><head><meta charset=\"utf-8\"><title>{html.escape(m.subject)}</title></head>"
            f"<body>{rows}<hr><pre style=\"white-space:pre-wrap;font-family:sans-serif\">{html.escape(body)}</pre></body></html>")
    return name, page.encode()


# ---------------------------------------------------------------- rules
def terms(s: str) -> list[str]:
    return [t.casefold() for t in (x.strip() for x in (s or "").split(",")) if t]


def clean_terms(s: str) -> str:
    t = [" ".join(x.split()) for x in str(s or "").split(",")]
    out = ", ".join(x for x in t if x)
    if len(out) > 500:
        raise MailError("Keep the words to 500 characters.")
    return out


def matches(rule: MailRule, m: Mail) -> bool:
    who = f"{m.sender_name} <{m.sender}>".casefold()
    f, s = terms(rule.from_contains), terms(rule.subject_contains)
    return (not f or any(t in who for t in f)) and (not s or any(t in m.subject.casefold() for t in s))


def plan_for(db: Session, user: User, workflow: Workflow | None, source: str) -> tuple[dict, tuple[str, ...]]:
    """Check that a saved workflow can run from email; returns (plan, extensions it takes)."""
    from app.tools.registry import TOOLS_BY_SLUG

    if not workflow or workflow.user_id != user.id:
        raise MailError("The rule's saved workflow was deleted. Choose another one.")
    for st in wf.numbered_steps(workflow.steps or [], workflow.branch):
        t = TOOLS_BY_SLUG.get(st.get("tool"))
        if t and wf._secret_names(t):
            raise MailError(f"\"{workflow.name}\" has a step that needs a password ({t.name}). Passwords are never "
                            "stored, so it can't run from email.")
    lim = wf.limits(db, plans.entitlements(db, user))
    if not lim["enabled"]:
        raise MailError("Workflows are turned off at the moment.")
    try:
        plan = wf.validate_workflow(db, copy.deepcopy(workflow.steps), copy.deepcopy(workflow.branch), lim)
        _, exts = wf.first_takes(plan)
    except wf.WorkflowError as e:
        raise MailError(f"\"{workflow.name}\" can't run with your plan: {e}") from None
    if source == "email" and not {".txt", ".html"} & set(exts):
        raise MailError(f"\"{workflow.name}\" doesn't start with a step that takes text or HTML, such as Text to PDF, "
                        "so it can't work on the email itself.")
    return plan, exts


def files_for(source: str, m: Mail, exts: tuple[str, ...]) -> list[tuple[str, bytes]]:
    if source == "email":
        return [email_file(m, ".txt" if ".txt" in exts else ".html")]
    return [(n, b) for n, b in m.attachments if Path(n).suffix.lower() in exts]


class _Upload:
    """What accept_upload reads from an UploadFile: a name and async reads."""

    def __init__(self, name: str, data: bytes):
        import io

        self.filename = name
        self._b = io.BytesIO(data)

    async def read(self, n: int = -1) -> bytes:
        return self._b.read(n)


def start(db: Session, user: User, rule: MailRule, m: Mail) -> MailRun:
    """Run the rule's workflow on one matched email (through the normal upload path); returns the
    activity row, already committed."""
    from fastapi import HTTPException, Response

    from app.api.workflows import start_run
    from app.deps import Identity
    from app.security import ip_hash

    uid, rid, rname, source = user.id, rule.id, rule.name, rule.source
    run = dict(user_id=uid, rule_id=rid, rule_name=rname, sender=m.sender, subject=m.subject, received_at=m.received)
    rule.last_matched_at = datetime.now(timezone.utc)
    db.commit()
    try:
        w = db.get(Workflow, rule.workflow_id) if rule.workflow_id else None
        plan, exts = plan_for(db, user, w, source)
        files = files_for(source, m, exts)
        if not files:
            row = MailRun(**run, status="skipped", detail=f"No attachment of a type \"{w.name}\" takes ({', '.join(exts)}).")
        else:
            ident = Identity(user=user, session=None, anon=None, ip_hash=ip_hash("mail-automation"))
            res = asyncio.run(start_run(db, ident, Response(), copy.deepcopy(w.steps), copy.deepcopy(w.branch), w.name,
                                        [_Upload(n, b) for n, b in files], w))
            row = MailRun(**run, files=len(files), job_id=uuid.UUID(res["job"]["id"]), status="queued")
    except MailError as e:
        row = MailRun(**run, status="failed", detail=str(e)[:300], notice="pending")
    except HTTPException as e:
        db.rollback()
        row = MailRun(**run, status="failed", detail=str(e.detail)[:300], notice="pending")
    db.add(row)
    db.commit()
    return row


# ---------------------------------------------------------------- the background loop
def _stop(db: Session, conn: MailConnection, reason: str) -> None:
    from app.services import email as mail

    conn.disabled_at, conn.disabled_reason = datetime.now(timezone.utc), reason[:200]
    db.commit()
    u = db.get(User, conn.user_id)
    if u and u.status == UserStatus.ACTIVE:
        subject, body = mail.render(db, "mail_stopped", mailbox=conn.username, reason=reason)
        mail.send(u.email, subject, body)


def _failed(db: Session, conn: MailConnection, e: MailError) -> None:
    conn.failures += 1
    conn.last_error = str(e)[:300]
    if isinstance(e, AuthError):
        conn.auth_failures += 1
        if conn.auth_failures >= AUTH_STOP_AFTER:
            return _stop(db, conn, f"the mail server refused the user name or app password {AUTH_STOP_AFTER} times in a row.")
    if conn.failures >= STOP_AFTER:
        return _stop(db, conn, f"the last {STOP_AFTER} checks failed ({conn.last_error})")
    db.commit()


def check(db: Session, conn: MailConnection, allow=None) -> int:
    """Read one mailbox: new messages since the last check, rules applied. Returns runs started."""
    cfg = settings(db)
    now = datetime.now(timezone.utc)
    conn.last_checked_at = now
    user = db.get(User, conn.user_id)
    if not allowed(db, user):
        conn.last_error = "Email automation is part of paid plans. Nothing is checked until your plan includes it."
        db.commit()
        return 0
    rules = db.execute(select(MailRule).where(MailRule.user_id == user.id, MailRule.enabled.is_(True))
                       .order_by(MailRule.created_at)).scalars().all()
    try:
        password = crypto.decrypt(conn.password_enc, PURPOSE)
    except Exception:  # noqa: BLE001
        _stop(db, conn, "the saved app password can't be read any more. Enter it again.")
        return 0
    try:
        box = open_mailbox(conn.host, conn.username, password, conn.folder, allow)
    except MailError as e:
        _failed(db, conn, e)
        return 0
    started = 0
    try:
        if conn.uidvalidity != box.uidvalidity or conn.last_uid is None or not rules:
            # first check, the server renumbered its messages, or nothing to do: start from the newest
            conn.uidvalidity, conn.last_uid = box.uidvalidity, latest_uid(box)
        else:
            max_bytes = int(cfg.get("max_message_mb", 20)) * 1024 * 1024
            for uid in new_uids(box, conn.last_uid, max(1, int(cfg.get("max_per_check", 10)))):
                conn.last_uid = uid  # recorded first: a message that breaks something is never retried forever
                db.commit()
                size, head = fetch_head(box, uid)
                m = parse(head, headers_only=True)
                hits = [r for r in rules if matches(r, m)]
                if not hits:
                    continue
                if size > max_bytes:
                    for r in hits:
                        db.add(MailRun(user_id=user.id, rule_id=r.id, rule_name=r.name, sender=m.sender, subject=m.subject,
                                       received_at=m.received, status="failed", notice="pending",
                                       detail=f"The email is larger than {max_bytes // (1024 * 1024)} MB, so it wasn't downloaded."))
                    db.commit()
                    continue
                full = parse(fetch_message(box, uid))
                for r in hits:
                    start(db, user, r, full)
                    started += 1
        conn.failures = conn.auth_failures = 0
        conn.last_ok_at, conn.last_error = datetime.now(timezone.utc), None
        db.commit()
    except MailError as e:
        _failed(db, conn, e)
    except (OSError, imaplib.IMAP4.error, ssl.SSLError):
        _failed(db, conn, MailError("The connection to the mail server broke off."))
    finally:
        box.close()
    return started


def claim_due(SessionLocal, limit: int = 10) -> list[uuid.UUID]:
    """Mailboxes due for a check; each is pushed to its next slot first, so no two processes take it."""
    with SessionLocal() as db:
        minutes = max(1, int(settings(db).get("check_minutes", 5)))
        rows = db.execute(select(MailConnection).where(
            MailConnection.disabled_at.is_(None), MailConnection.next_check_at <= datetime.now(timezone.utc))
            .order_by(MailConnection.next_check_at).limit(limit).with_for_update(skip_locked=True)).scalars().all()
        for c in rows:
            c.next_check_at = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        db.commit()
        return [c.id for c in rows]


def _summary(db: Session, run: MailRun, job: Job | None, attach_max: int) -> tuple[str, str, list]:
    """(outcome for the subject, summary for the body, attachments)."""
    if run.status != "done" or not job:
        return "couldn't process the email", f"It wasn't processed: {run.detail or 'unknown error'}", []
    name = str((job.options or {}).get("name") or "your workflow")
    lines = [f"\"{name}\" ran on {run.files} file{'s' if run.files != 1 else ''}."]
    if job.result_note:
        lines.append(job.result_note)
    outs = db.execute(select(JobFile).where(JobFile.job_id == job.id, JobFile.role == FileRole.OUTPUT,
                                            JobFile.deleted_at.is_(None)).order_by(JobFile.position)).scalars().all()
    total = sum(f.size_bytes for f in outs)
    files = []
    if outs and total <= attach_max:
        from app.services import storage

        try:
            files = [(f.original_name, storage.resolve(f.storage_path).read_bytes(), f.mime_type) for f in outs]
            lines.append(f"The result{'s are' if len(outs) > 1 else ' is'} attached.")
        except OSError:
            files = []
    if outs and not files:
        lines.append(f"The results are larger than {attach_max // (1024 * 1024)} MB, so they aren't attached." if total > attach_max
                     else "The results couldn't be attached.")
    return "results ready", "\n".join(lines), files


def finish_due(SessionLocal, limit: int = 25) -> int:
    """Mark runs whose job has finished, and send pending result emails to the account's own address."""
    done = 0
    with SessionLocal() as db:
        rows = db.execute(select(MailRun, Job).outerjoin(Job, Job.id == MailRun.job_id).where(MailRun.status == "queued")
                          .limit(200).with_for_update(of=MailRun, skip_locked=True)).all()
        for run, job in rows:
            if job is None:
                run.status, run.detail = "failed", "The job was removed before it finished."
            elif job.state in FINISHED:
                ok = job.state == JobState.COMPLETED
                run.status = "done" if ok else "failed"
                run.detail = (job.result_note if ok else job.error_message or "The job didn't finish.")
                if ok and run.detail:
                    run.detail = run.detail[:300]
            else:
                continue
            rule = db.get(MailRule, run.rule_id) if run.rule_id else None
            run.notice = "pending" if (run.status == "failed" or (rule.send_results if rule else True)) else "none"
        db.commit()
    for _ in range(limit):
        with SessionLocal() as db:
            run = db.execute(select(MailRun).where(MailRun.notice == "pending", MailRun.next_notice_at <= datetime.now(timezone.utc))
                             .order_by(MailRun.id).limit(1).with_for_update(skip_locked=True)).scalar_one_or_none()
            if not run:
                break
            try:
                _notify(db, run)
            except Exception:  # noqa: BLE001 - never let one bad row stop the loop
                log.exception("mail run notice %s crashed", run.id)
                run.notice = "failed"
            db.commit()
            done += 1
    return done


def _notify(db: Session, run: MailRun) -> None:
    from app.services import email as mail

    u = db.get(User, run.user_id)
    if not u or u.status != UserStatus.ACTIVE:
        run.notice = "failed"
        return
    cfg = settings(db)
    job = db.get(Job, run.job_id) if run.job_id else None
    outcome, summary, files = _summary(db, run, job, int(cfg.get("attach_max_mb", 10)) * 1024 * 1024)
    minutes = plans.entitlements(db, u)["retention_minutes"]
    when = run.received_at.astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %Y, %H:%M IST") if run.received_at else "date unknown"
    subject, body = mail.render(db, "mail_rule_finished", rule=_line(run.rule_name, 80), outcome=outcome,
                                sender=run.sender or "an unknown sender", subject=run.subject or "(no subject)",
                                received=when, summary=summary, minutes=str(minutes))
    run.notice_attempts += 1
    if mail.send(u.email, subject, body, files or None):
        run.notice = "sent"
    elif run.notice_attempts >= NOTICE_ATTEMPTS:
        run.notice = "failed"
    else:
        run.next_notice_at = datetime.now(timezone.utc) + timedelta(minutes=2 ** run.notice_attempts)


def tick(SessionLocal, allow=None) -> int:
    """One round of the API background loop (runs in a thread)."""
    try:
        from app.services.ratelimit import get_redis

        r = get_redis()
        if not r.set(LOCK_KEY, "1", nx=True, ex=600):
            return 0
    except Exception:  # noqa: BLE001 - no Redis: skip this round rather than risk two processes reading a mailbox
        return 0
    started = 0
    try:
        with SessionLocal() as db:
            if not settings(db).get("enabled", True):
                return 0
        for cid in claim_due(SessionLocal):
            with SessionLocal() as db:
                conn = db.get(MailConnection, cid)
                if conn and not conn.disabled_at:
                    try:
                        started += check(db, conn, allow)
                    except Exception:  # noqa: BLE001
                        log.exception("mailbox check %s crashed", cid)
        finish_due(SessionLocal)
    finally:
        try:
            r.delete(LOCK_KEY)
        except Exception:  # noqa: BLE001
            pass
    return started


# ---------------------------------------------------------------- views
def connection_view(c: MailConnection) -> dict:
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return {"host": c.host, "username": c.username, "folder": c.folder, "enabled": c.disabled_at is None,
            "disabled_reason": c.disabled_reason, "created_at": iso(c.created_at), "last_checked_at": iso(c.last_checked_at),
            "last_ok_at": iso(c.last_ok_at), "last_error": c.last_error, "next_check_at": iso(c.next_check_at)}


def rule_view(r: MailRule, workflows: dict) -> dict:
    w = workflows.get(r.workflow_id)
    return {"id": str(r.id), "name": r.name, "enabled": r.enabled, "from_contains": r.from_contains,
            "subject_contains": r.subject_contains, "source": r.source, "send_results": r.send_results,
            "workflow_id": str(r.workflow_id) if r.workflow_id else None, "workflow_name": w.name if w else None,
            "created_at": r.created_at.isoformat(), "last_matched_at": r.last_matched_at.isoformat() if r.last_matched_at else None}


def run_view(r: MailRun) -> dict:
    return {"id": r.id, "rule_name": r.rule_name, "sender": r.sender, "subject": r.subject,
            "received_at": r.received_at.isoformat() if r.received_at else None, "files": r.files,
            "job_id": str(r.job_id) if r.job_id else None, "status": r.status, "detail": r.detail,
            "emailed": r.notice == "sent", "created_at": r.created_at.isoformat()}
