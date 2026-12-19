"""Currency converter rates: the European Central Bank's daily euro reference rates (free, no key).

Fetched by the API (the worker has no internet) at most every 12 hours from the periodic loop, stored in
app_settings "fx_rates". The ECB publishes once per working day around 16:00 CET, so rates are
reference values, not live market or bank rates; the UI says so and shows the date.
"""
from __future__ import annotations

import logging
import urllib.request
from datetime import datetime, timedelta, timezone

from defusedxml import ElementTree
from sqlalchemy.orm import Session

from app.services import settings_store

log = logging.getLogger("kc.fx")
ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
REFRESH = timedelta(hours=12)
RETRY = timedelta(minutes=30)
_last_attempt: datetime | None = None


class FxError(Exception):
    pass


def parse(xml: bytes) -> dict:
    """ECB daily XML -> {"date": "YYYY-MM-DD", "rates": {"USD": 1.08, ...}} (per 1 EUR, EUR included)."""
    try:
        root = ElementTree.fromstring(xml, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except Exception as e:  # noqa: BLE001
        raise FxError(f"unreadable ECB response: {type(e).__name__}") from None
    date, rates = "", {"EUR": 1.0}
    for el in root.iter():
        if not el.tag.endswith("Cube"):
            continue
        if el.get("time"):
            date = el.get("time")
        cur, rate = el.get("currency"), el.get("rate")
        if cur and rate and len(cur) == 3 and cur.isalpha():
            try:
                v = float(rate)
            except ValueError:
                continue
            if v > 0:
                rates[cur.upper()] = v
    if not date or len(rates) < 10:
        raise FxError("ECB response had no rates")
    return {"date": date, "rates": rates}


def fetch(timeout: float = 15) -> dict:
    req = urllib.request.Request(ECB_URL, headers={"User-Agent": "KnowledgeCrate/1.0 (currency converter)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - fixed https URL
        return parse(r.read(512 * 1024))


def refresh_if_stale(db: Session, force: bool = False, fetcher=fetch) -> bool:
    global _last_attempt
    now = datetime.now(timezone.utc)
    cur = settings_store.get(db, "fx_rates")
    try:
        fetched = datetime.fromisoformat(cur["fetched_at"]) if cur.get("fetched_at") else None
    except ValueError:
        fetched = None
    if not force and fetched and now - fetched < REFRESH:
        return False
    if not force and _last_attempt and now - _last_attempt < RETRY:
        return False
    _last_attempt = now
    try:
        data = fetcher()
    except Exception as e:  # noqa: BLE001
        log.warning("ECB rate fetch failed: %s", type(e).__name__)
        return False
    settings_store.put(db, "fx_rates", {**data, "fetched_at": now.isoformat()})
    db.commit()
    return True


def current(db: Session) -> dict:
    cur = settings_store.get(db, "fx_rates")
    return {"date": cur.get("date") or None, "base": "EUR", "rates": cur.get("rates") or {},
            "source": "European Central Bank euro foreign exchange reference rates"}
