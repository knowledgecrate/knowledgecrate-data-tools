"""Email automation: a real IMAP-over-TLS conversation with a local test server, rules that run a saved
workflow on matching emails, result emails, and the safety rules (read-only, private addresses,
password steps, stopping after refused logins)."""
from __future__ import annotations

import ipaddress
import json
from datetime import datetime, timedelta, timezone

import fitz
import pytest
from sqlalchemy import select

from app.db import get_sessionmaker
from app.models import Job, MailConnection, MailRule, MailRun, User
from app.services import crypto, settings_store, webfetch
from app.services import mail_automation as ma
from tests.helpers import make_pdf, make_png, run_job_inline
from tests.imap_fake import HOST, FakeIMAP, message
from tests.test_admin import login, make_user
from tests.test_workflows import STAMP, go_pro

PDF = "application/pdf"
PW = "app pass word"
CHANGES = ("STORE", "COPY", "MOVE", "EXPUNGE", "DELETE", "APPEND", "SELECT")


@pytest.fixture(autouse=True)
def no_queue(monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a, **k: None)


@pytest.fixture
def imap(monkeypatch):
    srv = FakeIMAP()
    monkeypatch.setattr(ma, "PORT", srv.port)
    monkeypatch.setattr(ma, "ssl_context", srv.client_context)
    monkeypatch.setattr(webfetch, "is_public", lambda ip: str(ip) == "127.0.0.1")
    real = webfetch.resolve

    def resolve(host, port, allow=webfetch.is_public):
        ip = {HOST: "127.0.0.1", "private.example.com": "10.0.0.5"}.get(host)
        if ip is None:
            return real(host, port, allow)
        if not allow(ipaddress.ip_address(ip)):
            raise webfetch.FetchError("That address is on a private or local network, which is not allowed.")
        return ip

    monkeypatch.setattr(webfetch, "resolve", resolve)
    yield srv
    srv.close()


@pytest.fixture
def mails(monkeypatch):
    sent: list[tuple[str, str, str, list | None]] = []
    from app.services import email

    monkeypatch.setattr(email, "send", lambda to, s, b, att=None: sent.append((to, s, b, att)) or True)
    return sent


def pro_member(client, db, email="pro@example.com") -> User:
    u = go_pro(db, email)
    login(client, email)
    return u


def save(client, steps, name="Stamp invoices") -> str:
    r = client.post("/api/v1/me/workflows", json={"name": name, "steps": steps})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def connect(client, srv, password=PW, folder="INBOX"):
    return client.put("/api/v1/account/mail/connection",
                      json={"host": HOST, "username": srv.user, "password": password, "folder": folder})


def rule(client, wid, **kw):
    body = {"name": "Invoices", "from_contains": "shop.example", "subject_contains": "invoice", "source": "attachments",
            "workflow_id": wid, "send_results": True, "enabled": True} | kw
    return client.post("/api/v1/account/mail/rules", json=body)


def tick():
    ma.tick(get_sessionmaker())


def due(db):
    """Make the mailbox due for its next check now."""
    c = db.execute(select(MailConnection)).scalar_one()
    c.next_check_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()


def test_connecting_checks_the_login_and_starts_from_the_newest_email(client, db, imap):
    make_user(db, "free@example.com")
    login(client, "free@example.com")
    assert client.get("/api/v1/account/mail").json()["allowed"] is False
    assert connect(client, imap).status_code == 403
    client.post("/api/v1/auth/logout")

    pro_member(client, db)
    old = imap.add(message())  # already in the mailbox: never processed
    r = connect(client, imap, password="wrong")
    assert r.status_code == 400 and "refused the user name or app password" in r.json()["detail"]
    r = connect(client, imap, folder="Invoices")
    assert r.status_code == 400 and "wasn't found" in r.json()["detail"]
    r = client.put("/api/v1/account/mail/connection", json={"host": "private.example.com", "username": "x", "password": "y"})
    assert r.status_code == 400 and "private or local network" in r.json()["detail"]
    r = client.put("/api/v1/account/mail/connection", json={"host": "10.0.0.5", "username": "x", "password": "y"})
    assert r.status_code == 400
    r = connect(client, imap)
    assert r.status_code == 200, r.text
    view = client.get("/api/v1/account/mail").json()
    assert view["connection"]["host"] == HOST and view["connection"]["enabled"] is True
    assert PW not in json.dumps(view)
    c = db.execute(select(MailConnection)).scalar_one()
    assert c.last_uid == old and PW not in c.password_enc and crypto.decrypt(c.password_enc, ma.PURPOSE) == PW
    # changing the folder keeps the saved password; a new user name needs it again
    imap.folders.add("Invoices")
    assert client.put("/api/v1/account/mail/connection", json={"host": HOST, "username": imap.user, "folder": "Invoices"}).status_code == 200
    r = client.put("/api/v1/account/mail/connection", json={"host": HOST, "username": "other@example.com"})
    assert r.status_code == 400 and "app password" in r.json()["detail"]
    assert not [c for c in imap.commands if c.split(" ")[0] in CHANGES]


def test_a_matching_email_runs_the_workflow_and_the_results_are_emailed(client, db, imap, mails):
    pro_member(client, db)
    wid = save(client, [STAMP])
    assert connect(client, imap).status_code == 200
    assert rule(client, wid).status_code == 201
    hit = imap.add(message(attachments=[("invoice-12.pdf", make_pdf(2), PDF), ("logo.png", make_png(), "image/png")]))
    imap.add(message(sender="Friend <pal@mail.example>", subject="Holiday photos",
                     attachments=[("trip.pdf", make_pdf(1), PDF)]))
    imap.add(message(subject="Newsletter"))  # right sender, wrong subject
    due(db)
    tick()
    runs = db.execute(select(MailRun)).scalars().all()
    assert len(runs) == 1 and runs[0].status == "queued" and runs[0].files == 1  # only the PDF suits the workflow
    assert runs[0].sender == "billing@shop.example" and runs[0].subject == "Your invoice"
    # only the matching email was downloaded; the others were looked at by their headers alone
    fetched = [c for c in imap.commands if "BODY.PEEK[]" in c]
    assert len(fetched) == 1 and f"FETCH {hit} " in fetched[0]
    assert "EXAMINE" in " ".join(imap.commands) and not [c for c in imap.commands if c.split(" ")[0] in CHANGES]
    job = db.get(Job, runs[0].job_id)
    assert job.tool_slug == "workflow" and job.options["name"] == "Stamp invoices"
    run_job_inline(str(job.id))
    tick()
    db.expire_all()
    run = db.get(MailRun, runs[0].id)
    assert run.status == "done" and run.notice == "sent"
    to, subject, body, att = mails[-1]
    assert to == "pro@example.com" and subject == 'Mail rule "Invoices": results ready'
    assert "billing@shop.example" in body and "Your invoice" in body and "attached" in body
    assert len(att) == 1 and att[0][2] == PDF and fitz.open(stream=att[0][1], filetype="pdf").page_count == 2
    # nothing new: the next check starts nothing and downloads nothing
    n = len(imap.commands)
    due(db)
    tick()
    assert db.execute(select(MailRun)).scalars().all().__len__() == 1
    assert not [c for c in imap.commands[n:] if "BODY.PEEK[]" in c]
    view = client.get("/api/v1/account/mail").json()
    assert view["runs"][0]["status"] == "done" and view["runs"][0]["emailed"] is True
    assert view["rules"][0]["workflow_name"] == "Stamp invoices" and view["rules"][0]["problem"] is None


def test_the_email_itself_can_be_the_input(client, db, imap, mails):
    pro_member(client, db)
    wid = save(client, [{"tool": "text-to-pdf", "options": {}}], name="Mail to PDF")
    stamp = save(client, [STAMP], name="Stamp")
    connect(client, imap)
    r = rule(client, stamp, source="email")
    assert r.status_code == 400 and "takes text or HTML" in r.json()["detail"]
    assert rule(client, wid, name="Receipts", source="email", subject_contains="receipt", send_results=False).status_code == 201
    assert rule(client, stamp, name="Attachments", subject_contains="receipt").status_code == 201
    imap.add(message(subject="Your receipt", body="Order 4471 total 2,499 INR"))
    due(db)
    tick()
    runs = {r.rule_name: r for r in db.execute(select(MailRun)).scalars()}
    assert runs["Attachments"].status == "skipped" and runs["Attachments"].notice == "none"  # no PDF attached: no email
    job = db.get(Job, runs["Receipts"].job_id)
    run_job_inline(str(job.id))
    tick()
    db.expire_all()
    done = db.get(MailRun, runs["Receipts"].id)
    assert done.status == "done" and done.notice == "none" and mails == []  # results not emailed when switched off
    out = client.get(f"/api/v1/jobs/{job.id}").json()["outputs"][0]
    pdf = client.get(f"/api/v1/jobs/{job.id}/files/{out['id']}").content
    text = "".join(p.get_text() for p in fitz.open(stream=pdf, filetype="pdf"))
    assert "Your receipt" in text and "Order 4471" in text and "billing@shop.example" in text


def test_rules_refuse_password_steps_and_big_emails_are_not_downloaded(client, db, imap, mails):
    pro_member(client, db)
    locked = save(client, [{"tool": "protect-pdf", "options": {}}], name="Lock")
    r = rule(client, locked)
    assert r.status_code == 400 and "needs a password" in r.json()["detail"]
    wid = save(client, [STAMP])
    connect(client, imap)
    assert rule(client, wid).status_code == 201
    settings_store.put(db, "mail", {"max_message_mb": 1})
    db.commit()
    imap.add(message(attachments=[("big.pdf", b"%PDF-1.4\n" + b"0" * 1_400_000, PDF)]))
    due(db)
    tick()
    run = db.execute(select(MailRun)).scalar_one()
    assert run.status == "failed" and "larger than 1 MB" in run.detail and run.notice == "sent"
    assert not [c for c in imap.commands if "BODY.PEEK[]" in c]
    assert "couldn't process the email" in mails[-1][1] and "larger than 1 MB" in mails[-1][2]
    # deleting the workflow leaves the rule, which then says why it can't run
    client.delete(f"/api/v1/me/workflows/{wid}")
    assert "was deleted" in client.get("/api/v1/account/mail").json()["rules"][0]["problem"]


def test_refused_logins_stop_the_checks_and_the_owner_is_told(client, db, imap, mails):
    pro_member(client, db)
    connect(client, imap)
    imap.password = "changed"
    for _ in range(ma.AUTH_STOP_AFTER):
        due(db)
        tick()
    db.expire_all()
    c = db.execute(select(MailConnection)).scalar_one()
    assert c.disabled_at and "refused" in c.disabled_reason and c.auth_failures == ma.AUTH_STOP_AFTER
    assert mails[-1][1] == "We stopped checking your mailbox"
    logins = imap.logins
    due(db)
    tick()
    assert imap.logins == logins  # switched off: no more attempts
    # switching on again re-checks from the newest email
    imap.password = PW
    imap.add(message())
    r = client.patch("/api/v1/account/mail/connection", json={"enabled": True})
    assert r.status_code == 200 and r.json()["enabled"] is True
    tick()
    db.expire_all()
    c = db.execute(select(MailConnection)).scalar_one()
    assert c.last_uid == max(imap.messages) and c.last_error is None and db.execute(select(MailRun)).first() is None


def test_plan_ending_pauses_rules_and_data_is_exported_and_deleted(client, db, imap):
    u = pro_member(client, db)
    wid = save(client, [STAMP])
    connect(client, imap)
    rule(client, wid)
    export = client.get("/api/v1/auth/export").json()["mail_automation"]
    assert export["mailbox"][0]["host"] == HOST and export["rules"][0]["name"] == "Invoices"
    assert PW not in json.dumps(export)
    from app.models import PlanGrant

    for g in db.execute(select(PlanGrant)).scalars():
        db.delete(g)
    db.commit()
    imap.add(message(attachments=[("a.pdf", make_pdf(1), PDF)]))
    logins = imap.logins
    due(db)
    tick()
    db.expire_all()
    c = db.execute(select(MailConnection)).scalar_one()
    assert "paid plans" in c.last_error and imap.logins == logins and not c.disabled_at
    db.delete(db.get(User, u.id))
    db.commit()
    assert db.execute(select(MailConnection)).first() is None and db.execute(select(MailRule)).first() is None


def test_parsing_and_matching():
    raw = message(sender='"Shop, Billing" <Billing@Shop.Example>', subject="=?utf-8?q?Your_=E2=82=B9_invoice?=",
                  html="<html><head><style>p{}</style></head><body><p>Hi<br>there</p><script>x()</script></body></html>",
                  attachments=[("a.pdf", b"%PDF", PDF)])
    m = ma.parse(raw)
    assert m.sender == "Billing@Shop.Example" and m.sender_name == "Shop, Billing" and m.subject == "Your ₹ invoice"
    assert m.received.isoformat() == "2026-12-23T10:15:00+05:30" and m.attachments == [("a.pdf", b"%PDF")]
    assert ma.html_to_text(m.html) == "Hi\nthere"
    r = MailRule(from_contains="shop.example, other", subject_contains="")
    assert ma.matches(r, m)
    r.subject_contains = "receipt, INVOICE"
    assert ma.matches(r, m)
    r.from_contains = "nobody"
    assert not ma.matches(r, m)
    assert ma.clean_terms(" a ,, b  c ,") == "a, b c"
    with pytest.raises(ma.MailError):
        ma.check_host("localhost")
    with pytest.raises(ma.MailError):
        ma.check_folder("Boîte")
    name, data = ma.email_file(m, ".html")
    assert name.startswith("Your") and name.endswith(".html") and b"Shop, Billing &lt;Billing@Shop.Example&gt;" in data
