"""Scheduled maintenance task tracking (cron → record-task) and the SMTP email check."""
from __future__ import annotations

import smtplib
from datetime import datetime, timedelta, timezone

import pytest

from app.models import AppSetting
from app.services import email, notify, settings_store, tasks
from tests.test_admin import admin_login, make_user


def _notifications(db):
    settings_store.put(db, "notifications", {"enabled": True, "recipients": "ops@example.com", "job_failures_per_hour": 0,
                                             "failed_logins_per_hour": 0, "disk_free_below_mb": 0, "queue_length_above": 0})
    db.commit()


def test_record_ok_then_failure_alerts_once(db, outbox):
    _notifications(db)
    e = tasks.record(db, "backup", "ok", "backup ok: /home/backups/x (2M)", 4)
    assert e["last_ok_at"] == e["last_run_at"] and outbox == []
    tasks.record(db, "backup", "failed", "pg_dump: error for someone@example.com", 1)
    tasks.record(db, "backup", "failed", "again", 1)  # cooldown: no second email
    assert len(outbox) == 1 and "Scheduled task failed" in outbox[0][1]
    assert "someone@example.com" not in outbox[0][2] and "[email]" in outbox[0][2]
    st = {t["name"]: t for t in tasks.status(db)}["backup"]
    assert st["last_status"] == "failed" and st["last_ok_at"] == e["last_ok_at"] and not st["overdue"]


def test_unknown_task_and_status_rejected(db):
    with pytest.raises(ValueError):
        tasks.record(db, "rm_rf", "ok")
    with pytest.raises(ValueError):
        tasks.record(db, "backup", "maybe")


def test_never_run_is_not_overdue_but_stale_success_is(db, outbox):
    assert tasks.overdue(db) == []
    _notifications(db)
    old = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()
    db.merge(AppSetting(key=tasks.KEY, value={"backup": {"last_run_at": old, "last_status": "ok", "last_ok_at": old}}))
    db.commit()
    assert [t["name"] for t in tasks.overdue(db)] == ["backup"]
    assert notify.periodic_check(db, 0, 999999) == ["task_overdue:backup"]
    assert "Scheduled task overdue" in outbox[-1][1]
    assert notify.periodic_check(db, 0, 999999) == []  # cooldown


def test_on_demand_tests_task_is_never_overdue(db, outbox):
    _notifications(db)
    old = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
    db.merge(AppSetting(key=tasks.KEY, value={"tests": {"last_run_at": old, "last_status": "ok", "last_ok_at": old}}))
    db.commit()
    assert tasks.overdue(db) == []
    tasks.record(db, "tests", "failed", "Commit abc1234\nFAILED: Frontend tests", 300)
    assert len(outbox) == 1 and "Scheduled task failed" in outbox[0][1]
    assert not {t["name"]: t for t in tasks.status(db)}["tests"]["overdue"]


def test_tasks_endpoint_requires_system_view(client, db):
    tasks.record(db, "docker_prune", "ok", "Total reclaimed space: 0B", 2)
    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    data = client.get("/api/v1/admin/system/tasks").json()["tasks"]
    assert {t["name"] for t in data} == set(tasks.KNOWN)
    assert next(t for t in data if t["name"] == "docker_prune")["last_status"] == "ok"
    client.cookies.clear()
    assert client.get("/api/v1/admin/system/tasks").status_code in (401, 403)


def test_email_check(db, capsys):
    assert email.email_check("not-an-address") == 2
    assert email.email_check("ops@example.com") == 2  # SMTP not configured
    assert "not configured" in capsys.readouterr().out
    settings_store.put(db, "smtp", {"host": "smtp.example.com", "mail_from": "KnowledgeCrate <kc@example.com>"})
    db.commit()
    sent = []
    assert email.email_check("ops@example.com", sender=lambda cfg, to, s, b: sent.append((s, b))) == 0
    assert len(sent) == len(email.DEFAULT_TEMPLATES) and all(s.startswith("[test] ") for s, _ in sent)
    assert not any("$" in s + b for s, b in sent)  # every placeholder filled

    def flaky(cfg, to, s, b):
        if "sign-in link" in s:
            raise smtplib.SMTPRecipientsRefused({to: (550, b"no")})
    assert email.email_check("ops@example.com", sender=flaky) == 1
    assert "FAILED  magic_link" in capsys.readouterr().out


def test_public_responses_cached_and_invalidated_by_admin_changes(client, db):
    from sqlalchemy import text

    from app.models import Tool

    def visible():
        return {t["slug"] for t in client.get("/api/v1/catalogue").json()["tools"]}

    assert "merge-pdf" in visible()
    # A change that bypasses the ORM (no flush event) is not seen until the cache is invalidated: it is cached.
    db.execute(text("UPDATE tools SET visible = false WHERE slug = 'merge-pdf'"))
    db.commit()
    assert "merge-pdf" in visible()
    settings_store.bump_epoch()
    assert "merge-pdf" not in visible()
    # An ORM change (what every admin endpoint does) invalidates at once.
    db.get(Tool, "merge-pdf").visible = True
    db.commit()
    assert "merge-pdf" in visible()
    site = client.get("/api/v1/site").json()
    settings_store.put(db, "branding", {"site_name": "Renamed"})
    db.commit()
    assert client.get("/api/v1/site").json()["branding"]["site_name"] == "Renamed" != site["branding"]["site_name"]
