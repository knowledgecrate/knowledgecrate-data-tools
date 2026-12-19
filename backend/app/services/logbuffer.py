"""Recent application log lines in a Redis ring buffer, for Admin → System → Logs.

Lines are redacted before they are stored (email addresses, bearer tokens, query strings, IPs),
capped in size and count, and the handler backs off for a while if Redis is unavailable so
logging never slows requests down.
"""
from __future__ import annotations

import json
import logging
import os
import re
import socket
import time

KEY = "kc:logs"
MAX_LINES = 2000
MAX_LEN = 1000

_REDACTIONS = [
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "[email]"),
    (re.compile(r"([?&](t|token|code)=)[^&\s\"']+", re.I), r"\1[redacted]"),
    # long opaque strings (session/retrieval tokens, hashes), but not UUIDs such as job IDs
    (re.compile(r"\b(?![0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b)[A-Za-z0-9_-]{32,}", re.I), "[token]"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "[ip]"),
    (re.compile(r"\b(?:[0-9a-f]{1,4}:){3,7}[0-9a-f]{1,4}\b", re.I), "[ip]"),
]


def redact(text: str) -> str:
    for rx, repl in _REDACTIONS:
        text = rx.sub(repl, text)
    return text[:MAX_LEN]


class RedisLogHandler(logging.Handler):
    def __init__(self, process: str, level: int = logging.INFO):
        super().__init__(level)
        self.process = f"{process}@{socket.gethostname()}:{os.getpid()}"
        self._client = None
        self._down_until = 0.0

    def _redis(self):
        if self._client is None:
            import redis

            from app.config import get_settings

            self._client = redis.Redis.from_url(get_settings().redis_url, socket_timeout=0.5, socket_connect_timeout=0.5)
        return self._client

    def emit(self, record: logging.LogRecord) -> None:
        if record.name.startswith(("redis", "uvicorn.access")) or time.monotonic() < self._down_until:
            return
        try:
            msg = record.getMessage()
            if record.exc_info:
                msg += " | " + (self.formatException(record.exc_info).strip().splitlines() or [""])[-1]
            line = json.dumps({"ts": record.created, "level": record.levelname, "logger": record.name,
                               "process": self.process, "msg": redact(msg)})
            pipe = self._redis().pipeline()
            pipe.lpush(KEY, line)
            pipe.ltrim(KEY, 0, MAX_LINES - 1)
            pipe.execute()
        except Exception:  # noqa: BLE001
            self._down_until = time.monotonic() + 30


def install(process: str) -> None:
    root = logging.getLogger()
    if not any(isinstance(h, RedisLogHandler) for h in root.handlers):
        root.addHandler(RedisLogHandler(process))


class RedactQueryFilter(logging.Filter):
    """Strip query strings from uvicorn access logs (download URLs carry ?t=<retrieval token>)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) >= 3 and isinstance(record.args[2], str):
            args = list(record.args)
            args[2] = args[2].split("?", 1)[0]
            record.args = tuple(args)
        return True


def read(limit: int = 300, level: str | None = None, q: str | None = None) -> list[dict]:
    from app.services.ratelimit import get_redis

    order = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}
    floor = order.get((level or "").upper(), 0)
    out = []
    for raw in get_redis().lrange(KEY, 0, MAX_LINES - 1):
        try:
            item = json.loads(raw)
        except ValueError:
            continue
        if order.get(item.get("level"), 0) < floor:
            continue
        if q and q.lower() not in (item.get("msg", "") + " " + item.get("logger", "")).lower():
            continue
        out.append(item)
        if len(out) >= limit:
            break
    return out
