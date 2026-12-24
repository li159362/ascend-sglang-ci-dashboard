"""Expected schedule slots and slot-state evaluation for Nightly CI lines.

Cron expressions are evaluated in each ``expected_slots`` entry's own timezone;
the resulting instants are stored as aware UTC datetimes.  A slot's
``local_date`` is the calendar date of that instant in the dashboard timezone
(``tz``), which is how runs and slots are grouped by day.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Literal
from zoneinfo import ZoneInfo

from croniter import croniter

from collector.common.timeutil import UTC, local_date
from collector.nightly_ci.config import LineConfig
from collector.nightly_ci.models import RunMeta

# A slot counts as met for runs created up to this many minutes before the
# scheduled time; lateness is bounded by the slot's own grace window.
SLOT_EARLY_TOLERANCE_MINUTES = 5


@dataclass(frozen=True)
class Slot:
    """One expected run slot: a UTC instant plus its dashboard-local date."""

    line_id: str
    scheduled_at: datetime
    local_date: date
    grace_minutes: int


def iter_slots(
    line: LineConfig,
    since: datetime,
    until: datetime,
    tz: str | tzinfo,
) -> list[Slot]:
    """Return the line's expected slots with ``since <= scheduled_at < until``.

    Each slot config's cron is evaluated in that config's timezone and converted
    to UTC.  ``local_date`` is the slot's calendar date in ``tz`` (a timezone
    name or ``tzinfo``).  ``since`` is inclusive and ``until`` is exclusive;
    the iteration stops at ``until``, so the range bounds the work.
    """
    _require_aware("since", since)
    _require_aware("until", until)
    since_utc = since.astimezone(UTC)
    until_utc = until.astimezone(UTC)
    display_tz = _as_tz(tz)

    slots: list[Slot] = []
    if until_utc <= since_utc:
        return slots

    for config in line.expected_slots:
        slot_tz = _as_tz(config.tz)
        # croniter returns the first match strictly after its start; seeding one
        # microsecond early keeps a slot that falls exactly on ``since``.
        start = since_utc.astimezone(slot_tz) - timedelta(microseconds=1)
        cron = croniter(config.cron, start, ret_type=datetime)
        while True:
            scheduled_local = cron.get_next(datetime)
            scheduled = scheduled_local.astimezone(UTC)
            if scheduled >= until_utc:
                break
            if scheduled < since_utc:
                continue
            slots.append(
                Slot(
                    line_id=line.id,
                    scheduled_at=scheduled,
                    local_date=local_date(scheduled, display_tz),
                    grace_minutes=config.grace_minutes,
                )
            )

    slots.sort(key=lambda slot: slot.scheduled_at)
    return slots


def expected_local_dates(
    line: LineConfig,
    start_date: date,
    end_date: date,
    tz: str | tzinfo,
) -> list[date]:
    """Return the local dates in ``[start_date, end_date]`` that expect a slot.

    Both bounds are inclusive; dates with no expected slot (for example a
    Monday on the weekly line) are omitted, and dates with several slots appear
    once, ascending.
    """
    if end_date < start_date:
        return []
    display_tz = _as_tz(tz)
    since = datetime.combine(start_date, time.min, tzinfo=display_tz).astimezone(UTC)
    until = datetime.combine(
        end_date + timedelta(days=1), time.min, tzinfo=display_tz
    ).astimezone(UTC)
    return sorted({slot.local_date for slot in iter_slots(line, since, until, display_tz)})


def slot_state(
    slot: Slot,
    valid_runs: Iterable[RunMeta],
    now: datetime,
) -> Literal["met", "missed", "pending"]:
    """Return ``"met"``, ``"pending"`` or ``"missed"`` for ``slot`` at ``now``.

    A slot is ``met`` when any run for the same line was created within
    ``[scheduled_at - 5 minutes, scheduled_at + grace_minutes]`` (inclusive).
    With no such run it stays ``pending`` through the grace deadline and is
    ``missed`` only once ``now`` is past ``scheduled_at + grace_minutes``.
    Runs with a missing timestamp are ignored; all datetimes must be
    timezone-aware.
    """
    _require_aware("slot.scheduled_at", slot.scheduled_at)
    _require_aware("now", now)
    scheduled = slot.scheduled_at.astimezone(UTC)
    now_utc = now.astimezone(UTC)
    window_start = scheduled - timedelta(minutes=SLOT_EARLY_TOLERANCE_MINUTES)
    window_end = scheduled + timedelta(minutes=slot.grace_minutes)

    for run in valid_runs:
        if run.line_id != slot.line_id or run.created_at is None:
            continue
        created_at = _require_aware("run.created_at", run.created_at).astimezone(UTC)
        if window_start <= created_at <= window_end:
            return "met"

    if now_utc <= window_end:
        return "pending"
    return "missed"


def _as_tz(value: str | tzinfo) -> tzinfo:
    if isinstance(value, str):
        return ZoneInfo(value)
    return value


def _require_aware(name: str, value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be a timezone-aware datetime; got {value!r}")
    return value
