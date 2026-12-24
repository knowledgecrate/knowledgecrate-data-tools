"""Database schema. Every change requires an Alembic migration.

File contents are never stored here: only metadata and paths relative to the
storage root.
"""
from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


TS = DateTime(timezone=True)


class JobState(str, enum.Enum):
    CREATED = "CREATED"
    UPLOADING = "UPLOADING"
    VALIDATING = "VALIDATING"
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


ACTIVE_JOB_STATES = (JobState.CREATED, JobState.UPLOADING, JobState.VALIDATING, JobState.QUEUED, JobState.PROCESSING)


class UserStatus(str, enum.Enum):
    PENDING = "PENDING"  # registered, email not verified
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"
    DELETED = "DELETED"


# ---------------------------------------------------------------- identity
class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    email_normalized: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    display_name: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[UserStatus] = mapped_column(Enum(UserStatus, name="user_status"), default=UserStatus.PENDING, nullable=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(TS)
    is_super_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    marketing_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(TS)
    deleted_at: Mapped[datetime | None] = mapped_column(TS)
    # TOTP two-factor authentication (secret encrypted with a key derived from KC_SECRET_KEY)
    mfa_secret_enc: Mapped[str | None] = mapped_column(String(255))
    mfa_enabled_at: Mapped[datetime | None] = mapped_column(TS)
    mfa_last_step: Mapped[int | None] = mapped_column(BigInteger)  # last accepted TOTP step (replay protection)

    roles: Mapped[list["AdminRole"]] = relationship(secondary="user_roles", lazy="selectin")


class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    csrf_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    ip_hash: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(TS)
    mfa_verified_at: Mapped[datetime | None] = mapped_column(TS)


class ApiKey(Base):
    """A personal API key for the jobs API. Only a keyed hash is stored; the key is shown once."""

    __tablename__ = "api_keys"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)  # first characters, to recognise a key
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(TS)
    revoked_at: Mapped[datetime | None] = mapped_column(TS)


class Workflow(Base):
    """A saved chain of tools. Steps hold tool slugs and options; password options are never stored."""

    __tablename__ = "workflows"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    steps: Mapped[list] = mapped_column(JSONB, nullable=False)  # [{"tool": slug, "options": {...}}]
    branch: Mapped[dict | None] = mapped_column(JSONB)  # optional check with "yes"/"no" branches (services/workflows.py)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(TS)


class WebhookEndpoint(Base):
    """Where to send job events for jobs created with the user's API keys. The signing secret is
    stored encrypted (it must be readable to sign) and shown to the user once."""

    __tablename__ = "webhook_endpoints"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    secret_enc: Mapped[str] = mapped_column(String(300), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    disabled_at: Mapped[datetime | None] = mapped_column(TS)
    disabled_reason: Mapped[str | None] = mapped_column(String(200))
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    last_success_at: Mapped[datetime | None] = mapped_column(TS)


class WorkflowNotice(Base):
    """An "email me" step of a finished workflow, sent to the account's own address by the API (the
    worker has no internet). Holds no file names or content. Kept 7 days."""

    __tablename__ = "workflow_notices"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="pending", nullable=False)  # pending | sent | failed | skipped
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(TS)


class MailConnection(Base):
    """Email automation: the one mailbox an account lets us read (IMAP over TLS, opened read-only).
    The app password is stored encrypted (it must be readable to log in). Only messages with a UID
    above `last_uid` are looked at; the first check sets it to the newest message, so mail that was
    already there is never processed."""

    __tablename__ = "mail_connections"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    host: Mapped[str] = mapped_column(String(253), nullable=False)
    port: Mapped[int] = mapped_column(Integer, default=993, nullable=False)
    username: Mapped[str] = mapped_column(String(254), nullable=False)
    password_enc: Mapped[str] = mapped_column(String(1000), nullable=False)
    folder: Mapped[str] = mapped_column(String(200), default="INBOX", nullable=False)
    uidvalidity: Mapped[int | None] = mapped_column(BigInteger)
    last_uid: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    next_check_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(TS)
    last_ok_at: Mapped[datetime | None] = mapped_column(TS)
    last_error: Mapped[str | None] = mapped_column(String(300))
    failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    auth_failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    disabled_at: Mapped[datetime | None] = mapped_column(TS)
    disabled_reason: Mapped[str | None] = mapped_column(String(200))


class MailRule(Base):
    """Email automation: which emails to act on (sender / subject words) and the saved workflow to run
    on their attachments or on the email itself. Every rule that matches runs."""

    __tablename__ = "mail_rules"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    from_contains: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    subject_contains: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    source: Mapped[str] = mapped_column(String(12), default="attachments", nullable=False)  # attachments | email
    workflow_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workflows.id", ondelete="SET NULL"))
    send_results: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    last_matched_at: Mapped[datetime | None] = mapped_column(TS)


class MailRun(Base):
    """Email automation activity: one matched email and what happened to it. Shown only to the account
    owner, emailed to their own address, kept 7 days."""

    __tablename__ = "mail_runs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    rule_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("mail_rules.id", ondelete="SET NULL"))
    rule_name: Mapped[str] = mapped_column(String(80), nullable=False)
    sender: Mapped[str] = mapped_column(String(254), default="", nullable=False)
    subject: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    received_at: Mapped[datetime | None] = mapped_column(TS)
    files: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(12), default="queued", nullable=False)  # queued | done | failed
    detail: Mapped[str | None] = mapped_column(String(300))
    notice: Mapped[str] = mapped_column(String(12), default="none", nullable=False)  # none | pending | sent | failed
    notice_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_notice_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)


class WebhookDelivery(Base):
    """One event for one endpoint, retried with backoff. Kept 7 days."""

    __tablename__ = "webhook_deliveries"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    endpoint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("webhook_endpoints.id", ondelete="CASCADE"), index=True, nullable=False)
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # no FK: the event outlives the job record
    event: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="pending", nullable=False)  # pending | sent | failed | skipped
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    last_status_code: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    delivered_at: Mapped[datetime | None] = mapped_column(TS)


class MFARecoveryCode(Base):
    __tablename__ = "mfa_recovery_codes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)


class MFAChallenge(Base):
    """Password (or magic link) accepted; waiting for the second factor. Lives 5 minutes."""

    __tablename__ = "mfa_challenges"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    method: Mapped[str] = mapped_column(String(20), nullable=False)  # password | magic_link
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(TS)


class OAuthAccount(Base):
    __tablename__ = "oauth_accounts"
    __table_args__ = (UniqueConstraint("provider", "provider_subject"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_subject: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)


class OTPPurpose(str, enum.Enum):
    VERIFY_EMAIL = "VERIFY_EMAIL"
    LOGIN = "LOGIN"
    DELETE_ACCOUNT = "DELETE_ACCOUNT"


class OTPCode(Base):
    __tablename__ = "otp_codes"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    purpose: Mapped[OTPPurpose] = mapped_column(Enum(OTPPurpose, name="otp_purpose"), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(TS)


class MagicLink(Base):
    __tablename__ = "magic_links"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(TS)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(TS)


class AnonymousSession(Base):
    __tablename__ = "anonymous_sessions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    ip_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TS, nullable=False)


# ---------------------------------------------------------------- RBAC
class AdminRole(Base):
    __tablename__ = "admin_roles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(255))
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    permissions: Mapped[list["AdminPermission"]] = relationship(secondary="role_permissions", lazy="selectin")


class AdminPermission(Base):
    __tablename__ = "admin_permissions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(255))


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[int] = mapped_column(ForeignKey("admin_roles.id", ondelete="CASCADE"), primary_key=True)
    permission_id: Mapped[int] = mapped_column(ForeignKey("admin_permissions.id", ondelete="CASCADE"), primary_key=True)


class UserRole(Base):
    __tablename__ = "user_roles"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("admin_roles.id", ondelete="CASCADE"), primary_key=True)


# ---------------------------------------------------------------- jobs & files
class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_state_expires", "state", "expires_at"),
        Index("ix_jobs_user_created", "user_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tool_slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    state: Mapped[JobState] = mapped_column(Enum(JobState, name="job_state"), default=JobState.CREATED, nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    anon_session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("anonymous_sessions.id", ondelete="SET NULL"), index=True)
    retrieval_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    options: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(60))
    error_message: Mapped[str | None] = mapped_column(String(500))
    result_note: Mapped[str | None] = mapped_column(String(500))  # shown with a completed result; never file names
    progress: Mapped[str | None] = mapped_column(String(120))  # workflows: the step being run ("2/4 Watermark")
    priority: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)  # paid plan: jobs_priority queue
    api_key_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("api_keys.id", ondelete="SET NULL"), index=True)  # created through the API
    celery_task_id: Mapped[str | None] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow, nullable=False)
    queued_at: Mapped[datetime | None] = mapped_column(TS)
    started_at: Mapped[datetime | None] = mapped_column(TS)
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    expires_at: Mapped[datetime] = mapped_column(TS, nullable=False)

    files: Mapped[list["JobFile"]] = relationship(back_populates="job", cascade="all, delete-orphan", lazy="selectin")


class FileRole(str, enum.Enum):
    INPUT = "INPUT"
    OUTPUT = "OUTPUT"


class JobFile(Base):
    __tablename__ = "job_files"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True, nullable=False)
    role: Mapped[FileRole] = mapped_column(Enum(FileRole, name="file_role"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(255), nullable=False)  # relative to storage root, random name
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)  # sanitised, display only
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(TS)  # cleanup must not delete while leased
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(TS)

    job: Mapped[Job] = relationship(back_populates="files")


class JobEvent(Base):
    __tablename__ = "job_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True, nullable=False)
    from_state: Mapped[str | None] = mapped_column(String(20))
    to_state: Mapped[str] = mapped_column(String(20), nullable=False)
    message: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)


class MalwareScanResult(Base):
    __tablename__ = "malware_scan_results"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job_files.id", ondelete="CASCADE"), index=True, nullable=False)
    scanner: Mapped[str] = mapped_column(String(60), nullable=False)
    verdict: Mapped[str] = mapped_column(String(20), nullable=False)  # clean | infected | error | skipped
    details: Mapped[str | None] = mapped_column(String(500))
    scanned_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)


# ---------------------------------------------------------------- quotas
class QuotaUsage(Base):
    __tablename__ = "quota_usage"
    __table_args__ = (UniqueConstraint("subject_type", "subject_key", "day"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    subject_type: Mapped[str] = mapped_column(String(10), nullable=False)  # user | anon | ip
    subject_key: Mapped[str] = mapped_column(String(64), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)  # in KC timezone
    accepted_jobs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class QuotaReservation(Base):
    __tablename__ = "quota_reservations"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), unique=True, nullable=False)
    quota_usage_id: Mapped[int] = mapped_column(ForeignKey("quota_usage.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="held", nullable=False)  # held | committed | released
    units: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)  # jobs counted (workflow batches: one per file)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)


# ---------------------------------------------------------------- catalogue & content
class ToolCategory(Base):
    __tablename__ = "tool_categories"
    slug: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    visible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Tool(Base):
    """Admin-controlled overlay on the code registry (visibility, order, copy).

    A tool can only appear publicly if it is also implemented in code.
    """

    __tablename__ = "tools"
    slug: Mapped[str] = mapped_column(String(80), primary_key=True)
    category_slug: Mapped[str] = mapped_column(ForeignKey("tool_categories.slug"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    short_description: Mapped[str] = mapped_column(String(300), nullable=False)
    visible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    popular: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    added_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)


class AppSetting(Base):
    """Key/value settings: limits, branding, SMTP (non-secret), analytics, retention."""

    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ContentPage(Base):
    __tablename__ = "content_pages"
    slug: Mapped[str] = mapped_column(String(80), primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[str] = mapped_column(String(20), default="1.0", nullable=False)
    published: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow, nullable=False)


class FAQ(Base):
    __tablename__ = "faqs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scope: Mapped[str] = mapped_column(String(80), default="home", nullable=False, index=True)  # home | tool slug
    question: Mapped[str] = mapped_column(String(300), nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    published: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Announcement(Base):
    __tablename__ = "announcements"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    level: Mapped[str] = mapped_column(String(10), default="info", nullable=False)
    starts_at: Mapped[datetime | None] = mapped_column(TS)
    ends_at: Mapped[datetime | None] = mapped_column(TS)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class SEOMetadata(Base):
    __tablename__ = "seo_metadata"
    path: Mapped[str] = mapped_column(String(200), primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(String(320), nullable=False)
    noindex: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class EmailTemplate(Base):
    __tablename__ = "email_templates"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow, nullable=False)


# ---------------------------------------------------------------- plans
class Plan(Base):
    """A paid plan. "Free" is not a row: it is the site-wide limits in app_settings."""

    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    price_month_paise: Mapped[int | None] = mapped_column(Integer)  # INR, smallest unit; None = not sold monthly
    price_year_paise: Mapped[int | None] = mapped_column(Integer)
    # daily_jobs, max_upload_mb, max_files_per_job, retention_minutes, ocr_max_pages, priority
    limits: Mapped[dict] = mapped_column(JSONB, nullable=False)
    features: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)  # marketing bullets for the pricing page
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)  # inactive: not offered; existing passes still honoured
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow, nullable=False)


class PlanGrant(Base):
    """A prepaid pass: plan entitlements from starts_at to ends_at (no auto-renewal).

    Kept after account deletion with user_id cleared, as a record of what was paid."""

    __tablename__ = "plan_grants"
    __table_args__ = (Index("ix_plan_grants_user_ends", "user_id", "ends_at"),
                      CheckConstraint("ends_at > starts_at", name="ck_plan_grants_period"))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id", ondelete="RESTRICT"), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    ends_at: Mapped[datetime] = mapped_column(TS, nullable=False)
    period: Mapped[str] = mapped_column(String(10), nullable=False)  # month | year | custom
    source: Mapped[str] = mapped_column(String(20), default="manual", nullable=False)  # manual | payment (later)
    amount_paise: Mapped[int | None] = mapped_column(Integer)  # what was received, for the owner's records
    reference: Mapped[str | None] = mapped_column(String(200))  # e.g. UPI transaction reference
    granted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(TS)
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revoke_reason: Mapped[str | None] = mapped_column(String(300))
    reminded_at: Mapped[datetime | None] = mapped_column(TS)  # "expires in 7 days" email sent
    expired_notified_at: Mapped[datetime | None] = mapped_column(TS)

    plan: Mapped[Plan] = relationship(lazy="joined")


class PlanRequest(Base):
    """A signed-in user asking for a plan while online payment is not available."""

    __tablename__ = "plan_requests"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id", ondelete="CASCADE"), nullable=False)
    period: Mapped[str] = mapped_column(String(10), nullable=False)  # month | year
    message: Mapped[str | None] = mapped_column(String(500))
    # billing details for the invoice (services/invoices.py); state = GST state code, the place of supply
    bill_name: Mapped[str | None] = mapped_column(String(200))
    bill_state: Mapped[str | None] = mapped_column(String(2))
    bill_gstin: Mapped[str | None] = mapped_column(String(15))
    bill_address: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(12), default="open", nullable=False)  # open | granted | declined | cancelled
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(TS)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    plan: Mapped[Plan] = relationship(lazy="joined")


class Invoice(Base):
    """A tax invoice (GST-registered) or receipt for a paid pass. Everything printed on it is frozen in
    `data` when it is issued, so it reads the same forever. Kept after account deletion (user_id cleared),
    as a tax record; cancelling keeps the number."""

    __tablename__ = "invoices"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    number: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    fy: Mapped[str] = mapped_column(String(5), nullable=False)  # financial year, e.g. 26-27
    kind: Mapped[str] = mapped_column(String(12), nullable=False)  # tax_invoice | receipt
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    grant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("plan_grants.id", ondelete="SET NULL"), unique=True)
    issued_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    total_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    issued_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    cancelled_at: Mapped[datetime | None] = mapped_column(TS)
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    cancel_reason: Mapped[str | None] = mapped_column(String(300))


class InvoiceCounter(Base):
    """Last invoice number used in each financial year (numbers run on without gaps)."""

    __tablename__ = "invoice_counters"
    fy: Mapped[str] = mapped_column(String(5), primary_key=True)
    last: Mapped[int] = mapped_column(Integer, nullable=False)


# ---------------------------------------------------------------- security & privacy
class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(80))
    ip_hash: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False, index=True)


class IPRule(Base):
    """Block/allow rules enforced on the API. Either a CIDR, or the pseudonymised IP hash seen in the audit log."""

    __tablename__ = "ip_rules"
    __table_args__ = (CheckConstraint("cidr IS NOT NULL OR ip_hash IS NOT NULL", name="ip_rules_target"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cidr: Mapped[str | None] = mapped_column(INET)
    ip_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(10), nullable=False)  # block | allow
    reason: Mapped[str | None] = mapped_column(String(255))
    expires_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ConsentRecord(Base):
    """Proof of cookie/analytics consent (GDPR Art. 7(1), DPDPA s.6). No IP or email is stored."""

    __tablename__ = "consent_records"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    consent_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True, nullable=False)  # random, client-generated
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    policy_version: Mapped[str] = mapped_column(String(20), nullable=False)
    choices: Mapped[dict] = mapped_column(JSONB, nullable=False)  # {"necessary":true,"analytics":false,...}
    source: Mapped[str] = mapped_column(String(20), nullable=False)  # banner | settings | gpc
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)


class DataRequest(Base):
    """Data-subject / data-principal rights requests (access, erasure, correction, grievance)."""

    __tablename__ = "data_requests"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # access | erasure | correction | grievance | optout
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False)
    details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(TS)
