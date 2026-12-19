"""Admin CLI: python -m app.cli create-superadmin --email you@example.com"""
from __future__ import annotations

import argparse
import getpass
import sys
from datetime import datetime, timezone

from sqlalchemy import select

from app.db import get_sessionmaker
from app.models import User, UserStatus
from app.security import hash_password, password_problems
from app.services.catalogue import sync_registry


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-superadmin")
    c.add_argument("--email", required=True)
    sub.add_parser("sync-catalogue")
    r = sub.add_parser("reset-mfa", help="turn off two-factor for an account that lost its phone and recovery codes")
    r.add_argument("--email", required=True)
    sub.add_parser("unlock-admin", help="remove all IP rules and turn off the admin IP allow list (lockout recovery)")
    t = sub.add_parser("record-task", help="record a cron task result (used by scripts/cron-run.sh); reads detail from stdin")
    t.add_argument("--name", required=True)
    t.add_argument("--status", required=True, choices=["ok", "failed"])
    t.add_argument("--duration", type=int)
    e = sub.add_parser("email-check", help="send every email template, with sample values, to one address over the real SMTP server")
    e.add_argument("--to", required=True)
    args = ap.parse_args()
    if args.cmd == "email-check":
        from app.services.email import email_check

        sys.exit(email_check(args.to))
    with get_sessionmaker()() as db:
        if args.cmd == "sync-catalogue":
            sync_registry(db)
            print("catalogue synced")
            return
        if args.cmd == "record-task":
            from app.services import tasks

            detail = "" if sys.stdin.isatty() else sys.stdin.read(20000)
            try:
                tasks.record(db, args.name, args.status, detail, args.duration)
            except ValueError as err:
                sys.exit(str(err))
            print(f"recorded {args.name}: {args.status}")
            return
        if args.cmd == "reset-mfa":
            from app.api.auth import audit
            from app.api.mfa import clear_mfa
            from sqlalchemy import update
            from app.models import UserSession

            u = db.execute(select(User).where(User.email_normalized == args.email.strip().lower())).scalar_one_or_none()
            if not u:
                sys.exit("no such user")
            clear_mfa(db, u)
            db.execute(update(UserSession).where(UserSession.user_id == u.id).values(revoked_at=datetime.now(timezone.utc)))
            audit(db, "cli.mfa_reset", None, None, target=str(u.id))
            db.commit()
            print("two-factor turned off and sessions signed out; the user must set it up again to use the admin area")
            return
        if args.cmd == "unlock-admin":
            from app.api.auth import audit
            from sqlalchemy import delete
            from app.models import IPRule
            from app.services import settings_store

            n = db.execute(delete(IPRule)).rowcount
            settings_store.put(db, "security", {"admin_ip_allowlist": False})
            audit(db, "cli.unlock_admin", None, None, removed_rules=n)
            db.commit()
            settings_store.bump_epoch()
            print(f"removed {n} IP rules and turned off the admin IP allow list")
            return
        pw = getpass.getpass("Password: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
        if p := password_problems(pw):
            sys.exit(" ".join(p))
        email = args.email.strip().lower()
        u = db.execute(select(User).where(User.email_normalized == email)).scalar_one_or_none()
        if not u:
            u = User(email=args.email.strip(), email_normalized=email)
            db.add(u)
        u.password_hash = hash_password(pw)
        u.status = UserStatus.ACTIVE
        u.email_verified_at = u.email_verified_at or datetime.now(timezone.utc)
        u.is_super_admin = True
        db.commit()
        print(f"super admin ready: {email}")


if __name__ == "__main__":
    main()
