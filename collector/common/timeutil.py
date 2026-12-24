"""UTC and Asia/Shanghai time helpers."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc
SHANGHAI = ZoneInfo("Asia/Shanghai")


def parse_utc(value: str) -> datetime:
    """Parse an ISO 8601 timestamp into a UTC-aware datetime; ``Z`` means UTC."""
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    return datetime.fromisoformat(text).astimezone(UTC)


def local_date(dt: datetime, tz: ZoneInfo) -> date:
    """Return the calendar date of ``dt`` in ``tz``."""
    return dt.astimezone(tz).date()


def window_dates(end_date: date, days: int) -> list[date]:
    """Return ``days`` dates ending at ``end_date``, ascending and inclusive."""
    return [end_date - timedelta(days=offset) for offset in range(days - 1, -1, -1)]


def date_str(d: date) -> str:
    """Format a date as ``YYYY-MM-DD``."""
    return d.isoformat()
