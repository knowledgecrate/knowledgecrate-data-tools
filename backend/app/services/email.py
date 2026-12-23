"""Outbound email over SMTP (the only notification channel).

SMTP settings come from Admin → Email (stored in app_settings, password encrypted) and fall back
to the .env / secret-file settings when no host is set there.
"""
from __future__ import annotations

import logging
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import parseaddr
from string import Template

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import EmailTemplate

log = logging.getLogger("kc.email")

DEFAULT_TEMPLATES = {
    "verify_email": ("Your KnowledgeCrate verification code",
                     "Hello,\n\nYour KnowledgeCrate verification code is: $code\n\nIt expires in 10 minutes. If you did not request this, ignore this email.\n\n— KnowledgeCrate"),
    "magic_link": ("Your KnowledgeCrate sign-in link",
                   "Hello,\n\nUse this link to sign in to KnowledgeCrate (valid for 15 minutes, single use):\n\n$link\n\nIf you did not request this, ignore this email.\n\n— KnowledgeCrate"),
    "password_reset": ("Reset your KnowledgeCrate password",
                       "Hello,\n\nUse this link to reset your password (valid for 30 minutes, single use):\n\n$link\n\nIf you did not request this, you can ignore this email; your password is unchanged.\n\n— KnowledgeCrate"),
    "account_deleted": ("Your KnowledgeCrate account was deleted",
                        "Hello,\n\nYour KnowledgeCrate account and associated personal data have been deleted as you requested.\n\n— KnowledgeCrate"),
    "mfa_enabled": ("Two-factor authentication is on",
                    "Hello,\n\nTwo-factor authentication was turned on for your KnowledgeCrate account. Keep your recovery codes somewhere safe.\n\nIf this wasn't you, reset your password now: $site_url/forgot-password\n\n— KnowledgeCrate"),
    "mfa_disabled": ("Two-factor authentication was turned off",
                     "Hello,\n\nTwo-factor authentication was turned off for your KnowledgeCrate account ($reason).\n\nIf this wasn't you, reset your password now: $site_url/forgot-password\n\n— KnowledgeCrate"),
    "admin_notification": ("[KnowledgeCrate] $title",
                           "$title\n\n$body\n\nOpen the admin area: $site_url/admin\n\nYou receive this because your address is listed under Admin → Email → Notifications."),
    "plan_activated": ("Your KnowledgeCrate $plan plan is confirmed",
                       "Hello,\n\nThank you. Your $plan plan runs from $starts_on to $ends_on.\n\n"
                       "It does not renew automatically; we'll email you a week before it ends.\n\nYour plan and today's limits: $site_url/account\n\n— KnowledgeCrate"),
    "plan_expiring": ("Your KnowledgeCrate $plan plan ends on $ends_on",
                      "Hello,\n\nYour $plan plan ends on $ends_on. It does not renew automatically.\n\n"
                      "To continue, request a renewal on the pricing page: $site_url/pricing\n\nAfter it ends your account keeps working with the free limits.\n\n— KnowledgeCrate"),
    "plan_expired": ("Your KnowledgeCrate $plan plan has ended",
                     "Hello,\n\nYour $plan plan ended on $ends_on. Your account now has the free limits.\n\n"
                     "You can request the plan again any time: $site_url/pricing\n\n— KnowledgeCrate"),
    "plan_request_received": ("We received your $plan plan request",
                              "Hello,\n\nThanks for requesting the $plan plan ($period). We'll reply to this address with payment details.\n\n"
                              "Your plan starts as soon as the payment is confirmed. You can see or cancel the request on your account page: $site_url/account\n\n— KnowledgeCrate"),
    "api_key_created": ("A new KnowledgeCrate API key was created",
                        "Hello,\n\nA new API key \"$name\" ($prefix…) was created for your KnowledgeCrate account.\n\n"
                        "If this wasn't you, revoke it now on your account page ($site_url/account) and change your password.\n\n— KnowledgeCrate"),
    "workflow_finished": ("Your workflow \"$name\" has finished",
                          "Hello,\n\nYour workflow \"$name\" has finished.\n\n$summary\n\n"
                          "Download the results within $minutes minutes, on the page where you ran it or under Recent jobs on your account page: $site_url/account\n\n— KnowledgeCrate"),
    "mail_rule_finished": ("Mail rule \"$rule\": $outcome",
                           "Hello,\n\nYour mail rule \"$rule\" acted on an email from $sender, \"$subject\" ($received).\n\n$summary\n\n"
                           "Results stay on your account page for $minutes minutes, under Recent jobs: $site_url/account\n\n"
                           "Change or switch off your mail rules: $site_url/account#mail\n\n— KnowledgeCrate"),
    "mail_stopped": ("We stopped checking your mailbox",
                     "Hello,\n\nKnowledgeCrate has stopped checking $mailbox for your mail rules.\n\nReason: $reason\n\n"
                     "Fix the details and switch it on again on your account page: $site_url/account#mail\n\n— KnowledgeCrate"),
    "test_email": ("KnowledgeCrate test email",
                   "This is a test email from $site_url. If you can read it, outgoing email works.\n\n— KnowledgeCrate"),
}
# Variables each template may use (validated when an admin edits a template).
TEMPLATE_VARS = {
    "verify_email": ("code",),
    "magic_link": ("link",),
    "password_reset": ("link",),
    "account_deleted": (),
    "mfa_enabled": ("site_url",),
    "mfa_disabled": ("site_url", "reason"),
    "admin_notification": ("title", "body", "site_url"),
    "test_email": ("site_url",),
    "plan_activated": ("plan", "starts_on", "ends_on", "site_url"),
    "plan_expiring": ("plan", "ends_on", "site_url"),
    "plan_expired": ("plan", "ends_on", "site_url"),
    "plan_request_received": ("plan", "period", "site_url"),
    "api_key_created": ("name", "prefix", "site_url"),
    "workflow_finished": ("name", "summary", "minutes", "site_url"),
    "mail_rule_finished": ("rule", "outcome", "sender", "subject", "received", "summary", "minutes", "site_url"),
    "mail_stopped": ("mailbox", "reason", "site_url"),
}
TEMPLATE_LABELS = {
    "verify_email": "Email verification code", "magic_link": "Magic sign-in link", "password_reset": "Password reset link",
    "account_deleted": "Account deleted confirmation", "mfa_enabled": "Two-factor turned on", "mfa_disabled": "Two-factor turned off",
    "admin_notification": "Admin notification", "test_email": "Test email",
    "plan_activated": "Plan confirmed", "plan_expiring": "Plan ends in 7 days", "plan_expired": "Plan ended",
    "plan_request_received": "Plan request received", "api_key_created": "API key created",
    "workflow_finished": "Workflow finished (email me)",
    "mail_rule_finished": "Mail rule result", "mail_stopped": "Mailbox checks stopped",
}
_PLACEHOLDER = re.compile(r"\$(?:\{(\w+)\}|(\w+))")


def template_problems(key: str, subject: str, body: str) -> list[str]:
    allowed = set(TEMPLATE_VARS[key])
    used = {a or b for a, b in _PLACEHOLDER.findall(subject + "\n" + body)}
    out = [f"Unknown placeholder ${v}." for v in sorted(used - allowed)]
    if key in ("verify_email",) and "code" not in used:
        out.append("The body must include $code.")
    if key in ("magic_link", "password_reset") and "link" not in used:
        out.append("The body must include $link.")
    if "\n" in subject or "\r" in subject:
        out.append("The subject must be a single line.")
    return out


def render(db: Session, key: str, **vars) -> tuple[str, str]:
    row = db.get(EmailTemplate, key)
    subject, body = (row.subject, row.body_text) if row else DEFAULT_TEMPLATES[key]
    vars.setdefault("site_url", get_settings().public_base_url)
    return Template(subject).safe_substitute(vars), Template(body).safe_substitute(vars)


def smtp_config(db: Session | None = None) -> dict | None:
    """Effective SMTP settings, or None when email is not configured."""
    from app.db import get_sessionmaker
    from app.services import crypto, settings_store

    s = get_settings()
    try:
        if db is None:
            with get_sessionmaker()() as own:
                cfg = settings_store.get(own, "smtp")
        else:
            cfg = settings_store.get(db, "smtp")
    except Exception:  # noqa: BLE001  (DB down: fall back to .env)
        cfg = {"host": ""}
    if cfg.get("host"):
        pw = None
        if cfg.get("password_enc"):
            try:
                pw = crypto.decrypt(cfg["password_enc"], "smtp-password")
            except Exception:  # noqa: BLE001
                log.error("Stored SMTP password cannot be decrypted (was KC_SECRET_KEY rotated?)")
        return {"host": cfg["host"], "port": int(cfg["port"]), "username": cfg["username"] or None, "password": pw,
                "security": cfg["security"], "mail_from": cfg["mail_from"] or s.mail_from}
    if s.smtp_enabled:
        return {"host": s.smtp_host, "port": s.smtp_port, "username": s.smtp_username, "password": s.smtp_password,
                "security": "starttls" if s.smtp_starttls else "none", "mail_from": s.mail_from}
    return None


def deliver(cfg: dict, to: str, subject: str, body: str, attachments: list[tuple[str, bytes, str]] | None = None) -> None:
    """Send one message; raises smtplib.SMTPException / OSError on failure.
    attachments: (file name, content, MIME type) — only ever the recipient's own result files."""
    msg = EmailMessage()
    msg["From"] = cfg["mail_from"]
    msg["To"] = to
    msg["Subject"] = " ".join(subject.split())
    msg.set_content(body)
    for name, data, mime in attachments or ():
        main, _, sub = (mime or "application/octet-stream").partition("/")
        msg.add_attachment(data, maintype=main, subtype=sub or "octet-stream", filename=name)
    ctx = ssl.create_default_context()
    if cfg["security"] == "ssl":
        smtp = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=15, context=ctx)
    else:
        smtp = smtplib.SMTP(cfg["host"], cfg["port"], timeout=15)
    with smtp:
        if cfg["security"] == "starttls":
            smtp.starttls(context=ctx)
        if cfg["username"]:
            smtp.login(cfg["username"], cfg["password"] or "")
        smtp.send_message(msg)


def send(to: str, subject: str, body: str, attachments: list[tuple[str, bytes, str]] | None = None) -> bool:
    s = get_settings()
    cfg = smtp_config()
    if cfg is None:
        if s.env == "development":
            log.warning("SMTP not configured (dev): would send subject=%r", subject)
        else:
            log.error("SMTP not configured; an email was not sent (subject=%r)", subject)
        return False
    try:
        if attachments:
            deliver(cfg, to, subject, body, attachments)
        else:
            deliver(cfg, to, subject, body)
        return True
    except (smtplib.SMTPException, OSError) as e:
        log.error("SMTP send failed: %s", type(e).__name__)
        return False


def valid_address(addr: str) -> bool:
    name, email = parseaddr(addr)
    return bool(re.fullmatch(r"[^@\s<>\"]+@[^@\s<>\"]+\.[^@\s<>\"]+", email)) and "\n" not in addr and "\r" not in addr


SAMPLE_VARS = {"code": "123456", "link": "(sample link: this is a test email, the link is not valid)",
               "reason": "test", "title": "Test notification", "body": "This is a sample admin notification.",
               "plan": "Pro", "period": "1 month", "starts_on": "16 Dec 2026", "ends_on": "15 Jan 2027",
               "name": "Sample key", "prefix": "kc_AbCdEfGh", "minutes": "60",
               "summary": "1 of 2 files matched the check (contains one of your words) and 1 did not.",
               "rule": "Invoices to PDF", "outcome": "results ready", "sender": "billing@example.com",
               "subject": "Your invoice", "received": "23 Dec 2026, 10:15 IST", "mailbox": "you@example.com",
               "reason": "the mail server refused the user name or app password."}


def email_check(to: str, sender=None) -> int:
    """Send every template with sample values over the real SMTP server and report each result.

    Returns a process exit code: 0 all sent, 1 some failed, 2 not configured / bad address.
    The sample values are fixed and harmless; no real code or link is ever sent.
    """
    from app.db import get_sessionmaker

    if not valid_address(to):
        print("invalid recipient address")
        return 2
    with get_sessionmaker()() as db:
        cfg = smtp_config(db)
        if cfg is None:
            print("SMTP is not configured: set it in Admin → Email (or .env) first")
            return 2
        print(f"SMTP {cfg['host']}:{cfg['port']} ({cfg['security']}), from {cfg['mail_from']}")
        failed = 0
        for key in DEFAULT_TEMPLATES:
            subject, body = render(db, key, **SAMPLE_VARS)
            try:
                (sender or deliver)(cfg, to, f"[test] {subject}", body)
                print(f"  sent    {key}")
            except (smtplib.SMTPException, OSError) as e:
                failed += 1
                print(f"  FAILED  {key}: {type(e).__name__}: {str(e)[:200]}")
    print("all templates sent; check the inbox (and the spam folder)" if not failed else f"{failed} failed")
    return 1 if failed else 0
