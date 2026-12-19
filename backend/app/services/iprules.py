"""IP block/allow rules, enforced on every API request (see main.py) and for the admin allow list.

A rule targets either a CIDR (entered by an admin) or the pseudonymised IP hash that the audit
log shows, so an admin can block "whoever caused these failed logins" without ever seeing the
address. An allow rule wins over a block rule. Rules are cached per process for 30 s and
reloaded at once when any process changes them (settings_store cache epoch).
"""
from __future__ import annotations

import ipaddress
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import IPRule

_TTL = 30.0
_lock = threading.Lock()
_state: dict = {"rules": None, "loaded": 0.0}


@dataclass(frozen=True)
class Rule:
    id: int
    net: ipaddress._BaseNetwork | None
    ip_hash: str | None
    action: str
    expires_at: datetime | None


def invalidate() -> None:
    _state["loaded"] = 0.0


def _load(db: Session) -> list[Rule]:
    rules = []
    for r in db.execute(select(IPRule)).scalars():
        net = ipaddress.ip_network(str(r.cidr), strict=False) if r.cidr is not None else None
        rules.append(Rule(r.id, net, r.ip_hash, r.action, r.expires_at))
    return rules


def rules(db: Session) -> list[Rule]:
    now = time.monotonic()
    if _state["rules"] is None or now - _state["loaded"] > _TTL:
        with _lock:
            if _state["rules"] is None or now - _state["loaded"] > _TTL:
                _state["rules"] = _load(db)
                _state["loaded"] = now
    return _state["rules"]


def matches(rule: Rule, ip: ipaddress._BaseAddress | None, iph: str) -> bool:
    if rule.ip_hash is not None:
        return rule.ip_hash == iph
    return ip is not None and rule.net is not None and ip.version == rule.net.version and ip in rule.net


def decide_from(rule_list: list[Rule], ip: str, iph: str) -> str | None:
    """'allow', 'block' or None (no rule applies)."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        addr = None
    now = datetime.now(timezone.utc)
    hit = None
    for r in rule_list:
        if r.expires_at is not None and r.expires_at <= now:
            continue
        if matches(r, addr, iph):
            if r.action == "allow":
                return "allow"
            hit = "block"
    return hit


def decide(db: Session, ip: str, iph: str) -> str | None:
    return decide_from(rules(db), ip, iph)


def parse_target(value: str) -> str:
    """Normalise an IP or CIDR typed by an admin; raises ValueError."""
    net = ipaddress.ip_network(value.strip(), strict=False)
    if net.prefixlen == 0:
        raise ValueError("A rule for every address is not allowed.")
    return str(net)


def decide_request(ip: str, iph: str) -> str | None:
    """Middleware entry point: uses the cache, opens a DB session only when rules must be reloaded.
    Fails open (no decision) if the database is unavailable, so an outage doesn't block everyone."""
    from app.services import settings_store

    settings_store._check_epoch(time.monotonic())
    if _state["rules"] is None or time.monotonic() - _state["loaded"] > _TTL:
        try:
            from app.db import get_sessionmaker

            with get_sessionmaker()() as db:
                rules(db)
        except Exception:  # noqa: BLE001
            import logging

            logging.getLogger("kc.iprules").warning("IP rules could not be loaded; retrying in %ss", int(_TTL))
            _state["loaded"] = time.monotonic()  # retry after the TTL, not on every request
            if _state["rules"] is None:
                _state["rules"] = []
    return decide_from(_state["rules"] or [], ip, iph)
