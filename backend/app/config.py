"""Application configuration.

Values come from environment variables. Secrets are read from files (Docker
secrets mounted under /run/secrets), so they never appear in `docker inspect`.
"""
from __future__ import annotations

import ipaddress
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _read_secret(path: str | None) -> str | None:
    if not path:
        return None
    p = Path(path)
    if p.is_file():
        return p.read_text(encoding="utf-8").strip()
    return None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KC_", extra="ignore", populate_by_name=True)

    env: str = "development"  # development | staging | production
    app_name: str = "KnowledgeCrate"
    public_base_url: str = "http://localhost:8080"
    timezone: str = "Asia/Kolkata"

    # Database / queue
    database_url: str | None = None
    database_url_file: str | None = "/run/secrets/kc_database_url"
    redis_url_value: str | None = Field(None, alias="KC_REDIS_URL")
    redis_url_file: str | None = "/run/secrets/kc_redis_url"
    db_pool_size: int = 5
    db_max_overflow: int = 2

    # Secrets
    secret_key: str | None = None
    secret_key_file: str | None = "/run/secrets/kc_secret_key"

    # Storage
    storage_root: Path = Path("/var/lib/knowledgecrate/storage")
    min_free_disk_mb: int = 5120  # refuse uploads below this free-space floor
    max_storage_mb: int = 20480  # hard ceiling for uploads+outputs

    # Limits (defaults; admin settings in DB override at runtime)
    max_upload_mb: int = 50
    max_files_per_job: int = 20
    ocr_max_pages: int = 30
    retention_minutes: int = 60
    anon_daily_jobs: int = 2
    user_daily_jobs: int = 10
    job_timeout_seconds: int = 300
    workflow_timeout_seconds: int = 600  # a whole workflow run (all steps); keep under the reconciler's 15 min
    max_queue_length: int = 25
    # clamd for malware scanning of uploads (empty = scanning not available, e.g. in tests)
    clamav_host: str = ""
    clamav_port: int = 3310
    clamav_timeout: int = 180
    worker_concurrency: int = 1  # jobs processed at once; size the worker container to match (≈1 core + 1.5 GB each)
    max_image_pixels: int = 50_000_000
    max_pdf_pages: int = 500

    # Cookies & security
    cookie_secure: bool = True
    session_days: int = 14
    trusted_proxies: str = ""  # comma-separated CIDRs whose X-Forwarded-For we honour
    trust_cf_connecting_ip: bool = False

    # Email
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password_file: str | None = "/run/secrets/kc_smtp_password"
    smtp_starttls: bool = True
    mail_from: str = "KnowledgeCrate <no-reply@knowledgecrate.in>"

    # Bootstrap super admin (email only; password set via CLI)
    bootstrap_admin_email: str | None = None

    @property
    def trusted_networks(self) -> list[ipaddress._BaseNetwork]:
        return [ipaddress.ip_network(c.strip(), strict=False) for c in self.trusted_proxies.split(",") if c.strip()]

    @property
    def db_url(self) -> str:
        url = self.database_url or _read_secret(self.database_url_file)
        if not url:
            raise RuntimeError("Database URL not configured (KC_DATABASE_URL or secret file)")
        return url

    @property
    def redis_url(self) -> str:
        return self.redis_url_value or _read_secret(self.redis_url_file) or "redis://redis:6379/0"

    @property
    def secret(self) -> str:
        s = self.secret_key or _read_secret(self.secret_key_file)
        if not s or len(s) < 32:
            raise RuntimeError("KC_SECRET_KEY missing or shorter than 32 chars")
        return s

    @property
    def smtp_password(self) -> str | None:
        return _read_secret(self.smtp_password_file)

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.smtp_host)


@lru_cache
def get_settings() -> Settings:
    return Settings()
