"""File storage on the local filesystem with random names and leases.

Layout under KC storage_root:
  uploads/<job_id>/<file_uuid>   inputs
  outputs/<job_id>/<file_uuid>   results
  work/<job_id>/                 per-job scratch (worker only)
"""
from __future__ import annotations

import hashlib
import os
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import get_settings


class StorageFull(RuntimeError):
    pass


class TooLarge(ValueError):
    pass


def root() -> Path:
    return get_settings().storage_root


def resolve(rel: str) -> Path:
    """Resolve a stored relative path, refusing anything outside the root."""
    base = root().resolve()
    p = (base / rel).resolve()
    if base not in p.parents:
        raise ValueError("path escapes storage root")
    return p


def job_dir(kind: str, job_id: uuid.UUID) -> Path:
    assert kind in ("uploads", "outputs", "work")
    d = root() / kind / str(job_id)
    d.mkdir(parents=True, exist_ok=True, mode=0o750)
    return d


def free_mb() -> int:
    st = shutil.disk_usage(root())
    return st.free // (1024 * 1024)


def used_mb() -> int:
    total = 0
    for kind in ("uploads", "outputs", "work"):
        d = root() / kind
        if d.exists():
            for dirpath, _, files in os.walk(d):
                for f in files:
                    try:
                        total += os.lstat(os.path.join(dirpath, f)).st_size
                    except FileNotFoundError:
                        pass
    return total // (1024 * 1024)


def ensure_capacity(incoming_mb: int = 0) -> None:
    s = get_settings()
    if free_mb() - incoming_mb < s.min_free_disk_mb:
        raise StorageFull("Server storage is temporarily full. Please try again later.")


async def save_stream(upload, dest: Path, max_bytes: int) -> tuple[int, str]:
    """Stream an UploadFile to disk in chunks, enforcing the size limit."""
    h = hashlib.sha256()
    size = 0
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    try:
        with os.fdopen(fd, "wb") as out:
            while chunk := await upload.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise TooLarge(f"File exceeds the {max_bytes // (1024 * 1024)} MB limit.")
                h.update(chunk)
                out.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return size, h.hexdigest()


def new_file_path(kind: str, job_id: uuid.UUID) -> tuple[Path, str]:
    fid = uuid.uuid4().hex
    p = job_dir(kind, job_id) / fid
    return p, str(p.relative_to(root()))


def lease_until(minutes: int = 10) -> datetime:
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


def remove_job_dirs(job_id: uuid.UUID) -> None:
    for kind in ("uploads", "outputs", "work"):
        shutil.rmtree(root() / kind / str(job_id), ignore_errors=True)
