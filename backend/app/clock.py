"""Business-date clock.

The backend is the single authority for "today". Timestamps are stored in UTC;
business dates are the calendar date in the store's timezone (Asia/Kolkata by
default), never the server host's local date and never the browser's date.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone, tzinfo
from functools import lru_cache

from .config import settings

log = logging.getLogger("bakery.clock")

# Used only if the OS has no tz database (Windows without the tzdata package).
_FIXED_OFFSETS = {"Asia/Kolkata": timedelta(hours=5, minutes=30), "Asia/Calcutta": timedelta(hours=5, minutes=30),
                  "UTC": timedelta(0)}


@lru_cache(maxsize=8)
def _zone(name: str) -> tzinfo:
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        if name in _FIXED_OFFSETS:
            log.warning("Timezone database unavailable; using fixed offset for %s", name)
            return timezone(_FIXED_OFFSETS[name], name)
        raise RuntimeError(f"Unknown timezone {name!r}. Install the 'tzdata' package or set BAKERY_TIMEZONE.")


def store_tz() -> tzinfo:
    return _zone(settings.timezone)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def business_date(at: datetime | None = None) -> str:
    """Business date (YYYY-MM-DD) of an instant. Naive datetimes are taken as UTC."""
    at = at or now_utc()
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at.astimezone(store_tz()).date().isoformat()


def to_store_local(at: datetime) -> datetime:
    """Convert an aware datetime to store-local time. Naive values are already store-local."""
    return at.astimezone(store_tz()).replace(tzinfo=None) if at.tzinfo else at
