"""Integration test fixtures: real PostgreSQL (kc_test DB) and Redis (db 15)."""
from __future__ import annotations

import os
import re
import tempfile

os.environ.setdefault("KC_ENV", "development")
os.environ["KC_COOKIE_SECURE"] = "false"
os.environ["KC_STORAGE_ROOT"] = tempfile.mkdtemp(prefix="kc-test-")
os.environ["KC_MIN_FREE_DISK_MB"] = "100"
os.environ["KC_PUBLIC_BASE_URL"] = "http://testserver"
if "KC_TEST_DATABASE_URL" in os.environ:
    os.environ["KC_DATABASE_URL"] = os.environ["KC_TEST_DATABASE_URL"]
if "KC_TEST_REDIS_URL" in os.environ:
    os.environ["KC_REDIS_URL"] = os.environ["KC_TEST_REDIS_URL"]

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import get_engine, get_sessionmaker  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    eng = get_engine()
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    command.upgrade(Config("alembic.ini"), "head")
    yield


@pytest.fixture(autouse=True)
def clean(database):
    from app.services import iprules, settings_store
    from app.services.ratelimit import get_redis

    settings_store._cache.clear()
    settings_store._epoch.update(seen=None, checked=0.0)
    iprules._state.update(rules=None, loaded=0.0)
    with get_engine().begin() as c:
        c.execute(text("TRUNCATE users, jobs, anonymous_sessions, quota_usage, audit_logs, consent_records, "
                       "data_requests, app_settings, faqs, announcements, content_pages, tools, tool_categories, ip_rules, "
                       "email_templates, seo_metadata CASCADE"))
        c.execute(text("DELETE FROM admin_roles WHERE NOT is_builtin"))
        c.execute(text("TRUNCATE invoices, invoice_counters, plan_grants, plan_requests"))
    with get_sessionmaker()() as s:  # undo plan edits made by earlier tests
        from app.models import Plan
        from app.services.plans import PRO_DEFAULT

        pro = s.query(Plan).filter_by(slug="pro").one()
        for k, v in PRO_DEFAULT.items():
            setattr(pro, k, v)
        s.commit()
    get_redis().flushdb()
    yield


@pytest.fixture
def db():
    with get_sessionmaker()() as s:
        yield s


class Client(TestClient):
    """TestClient that performs the CSRF double-submit like the SPA does."""

    def request(self, method, url, **kw):
        if method.upper() not in ("GET", "HEAD", "OPTIONS"):
            if "kc_csrf" not in self.cookies:
                super().request("GET", "/api/v1/auth/csrf")
            headers = dict(kw.pop("headers", None) or {})
            headers.setdefault("X-CSRF-Token", self.cookies.get("kc_csrf", ""))
            kw["headers"] = headers
        return super().request(method, url, **kw)


@pytest.fixture
def client():
    from app.main import app

    with Client(app) as c:
        yield c


@pytest.fixture
def outbox(monkeypatch):
    sent: list[tuple] = []  # (to, subject, body, attachments or None)
    from app.services import email

    monkeypatch.setattr(email, "send", lambda to, s, b, attachments=None: sent.append((to, s, b, attachments)) or True)
    return sent


def otp_from(outbox) -> str:
    return re.search(r"\b(\d{6})\b", outbox[-1][2]).group(1)
