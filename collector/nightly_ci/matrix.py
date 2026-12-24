"""Job Status Matrix construction for Nightly CI.

Pure functions that build the contract §3.5 ``job_status_matrix`` block:
suite/build-job rows × local dates, with cells carrying a state, the valid run
and contributing job ids, and aggregated test counts.

State rules (see ``docs/design/02-data-contracts.md`` §3.4/§3.5 and spec 002
§5/FR-NC-06/07):

* Only scheduled runs of the line are candidates; runs with another event,
  another line, or no ``created_at`` are ignored defensively. A run's date is
  the local date of its ``created_at`` in the display timezone (``tz``).
* Rows group observed matrix-kind jobs by ``(line_id, suite, case)`` from
  scheduled runs whose local date is in the window (invalid runs included).
  Partitions aggregate into the suite row; multi-node case names stay separate.
  Test lines only observe test-like kinds and build lines only build/merge
  kinds, so gate/config/other jobs never become rows.
* A row is never flagged missing before it existed (spec §8.9): for a row,
  dates earlier than its first observed local date are ``not_scheduled`` with
  empty run ids/job ids and null test counts. The first observed date is the
  row's earliest observed job across the supplied scheduled runs; out-of-window
  observations count because the row already existed then.
* When a date has no valid scheduled run (``is_valid_run``): a date that
  expects no slot is ``not_scheduled``; an expected date with a missed slot is
  ``missing``; an expected date whose slots are still pending (or was met by a
  run on another local date) is ``not_scheduled``. ``run_ids``/``job_ids`` are
  empty and test counts are null for those cells.
* When valid runs exist on the date, each row collects its jobs from those
  runs only: no jobs -> ``conditional`` for a conditional row, otherwise
  ``missing``; a terminal failure in any contributing job -> ``fail``;
  otherwise any unfinished job -> ``running``; otherwise all success -> ``pass``;
  otherwise -> ``skip``. Multiple runs on one day aggregate their jobs, so any
  failure wins. ``run_ids`` always lists every valid run on the date.
* A row is conditional when any observed job is conditional or its suite
  matches ``line.conditional_jobs`` (case-insensitive fnmatch). Conditional
  rows are not reported missing when valid runs exist without their job, while
  ``not_scheduled``/``missing`` line-date states take precedence.
* Excluded failure-analysis/recommendation jobs (see
  :func:`collector.nightly_ci.normalize.is_excluded_job`) never become rows or
  cells, even when a direct caller passes them in.
* Cell test counts sum ``tests_passed``/``tests_total`` only when every
  contributing job has both values; otherwise both are null. Build/merge rows
  never report test counts.
* Each row carries a persistent-failure marker computed over the window's fail
  cells: ``failure_count`` (all fail cells), ``trailing_fail_streak``
  (consecutive fail cells ending at the newest column), and
  ``persistent_failure`` (``failure_count >= 3 or trailing_fail_streak >= 2``).
  Missing/conditional/not_scheduled cells never count as fails or extend a
  streak.
* The matrix also exposes a top-level ``slot_coverage`` mapping by line id
  (same shape as ``LineSummary.slot_coverage``) so line-level missed slots are
  visible even though cells never overwrite run outcomes; missed *line* slots
  still make the line-date cell ``missing`` when there is no valid run.
"""

from __future__ import annotations

import fnmatch
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any
from zoneinfo import ZoneInfo

from collector.common.timeutil import UTC, date_str, local_date
from collector.nightly_ci.aggregate import (
    BUILD_JOB_KINDS,
    TEST_JOB_KINDS,
    is_valid_run,
    slot_coverage,
)
from collector.nightly_ci.config import LineConfig
from collector.nightly_ci.models import NormalizedJob, RunMeta
from collector.nightly_ci.normalize import filter_excluded_jobs, is_matrix_kind
from collector.nightly_ci.schedule import (
    Slot,
    expected_local_dates,
    iter_slots,
    slot_state,
)

_FAIL_CONCLUSIONS: frozenset[str] = frozenset({"failure", "timed_out", "startup_failure"})
_SCHEDULE_EVENT = "schedule"
# A row is a persistent failure when it has at least this many failed cells in
# the window, or at least this many consecutive failed cells ending at the
# newest column.
_PERSISTENT_FAILURE_COUNT = 3
_PERSISTENT_TRAILING_STREAK = 2
_RELEVANT_KINDS: dict[str, frozenset[str]] = {
    "test": TEST_JOB_KINDS,
    "image_build": BUILD_JOB_KINDS,
}


@dataclass(frozen=True)
class _RunEntry:
    """One scheduled run of the line with its attributed date and jobs."""

    run: RunMeta
    local_day: date
    jobs: tuple[NormalizedJob, ...]
    valid: bool


def build_job_status_matrix(
    lines: Sequence[LineConfig],
    runs_by_line: Mapping[str, Sequence[RunMeta]],
    jobs_by_run: Mapping[int, Sequence[NormalizedJob]],
    dates: Iterable[date | str],
    now: datetime,
    tz: str | tzinfo,
) -> dict[str, Any]:
    """Build the contract ``job_status_matrix`` dict for ``lines`` over ``dates``.

    ``dates`` may be ``date`` objects or ISO ``YYYY-MM-DD`` strings; columns are
    the unique dates sorted ascending and ``window_days`` is their count.
    ``lines`` keep their input order; within a line, rows are ordered by
    ``(suite, case)``. ``runs_by_line`` maps line id to schedule runs and
    ``jobs_by_run`` maps run id to normalized jobs; missing entries are treated
    as empty. ``now`` must be timezone-aware and decides ``pending`` vs
    ``missed`` windows; ``tz`` (name or ``tzinfo``) is the display timezone.
    The result also carries top-level ``slot_coverage`` keyed by line id (same
    shape and values as ``LineSummary.slot_coverage`` for the same window).
    """
    _require_aware("now", now)
    display_tz = _as_tz(tz)
    window = _normalize_dates(dates)
    line_list = list(lines)
    if not window:
        return {
            "window_days": 0,
            "columns": [],
            "rows": [],
            "slot_coverage": {
                line.id: slot_coverage(
                    line, (), jobs_by_run, (), now, display_tz
                )
                for line in line_list
            },
        }

    rows: list[dict[str, Any]] = []
    coverage_by_line: dict[str, dict[str, Any]] = {}
    for line in line_list:
        line_runs = runs_by_line.get(line.id, ())
        coverage_by_line[line.id] = slot_coverage(
            line, line_runs, jobs_by_run, window, now, display_tz
        )
        rows.extend(
            _line_rows(line, line_runs, jobs_by_run, window, now, display_tz)
        )
    return {
        "window_days": len(window),
        "columns": [date_str(day) for day in window],
        "rows": rows,
        "slot_coverage": coverage_by_line,
    }


# --- per-line assembly ------------------------------------------------------


def _line_rows(
    line: LineConfig,
    runs: Iterable[RunMeta],
    jobs_by_run: Mapping[int, Sequence[NormalizedJob]],
    window: Sequence[date],
    now: datetime,
    tz: tzinfo,
) -> list[dict[str, Any]]:
    """Return the matrix rows for one line over ``window``."""
    line_kinds = _line_kinds(line)
    entries = _line_entries(line, runs, jobs_by_run, tz)
    window_days = set(window)
    window_entries = [entry for entry in entries if entry.local_day in window_days]

    # Earliest local date each row was observed at, across all supplied
    # scheduled runs: a row observed before the window already existed and must
    # not be treated as new. Rows themselves are still created only by
    # window-observed jobs below.
    first_seen: dict[tuple[str, str | None], date] = {}
    for entry in entries:
        for job in entry.jobs:
            if not is_matrix_kind(job.kind) or job.kind not in line_kinds:
                continue
            key = (job.suite, job.case)
            seen = first_seen.get(key)
            if seen is None or entry.local_day < seen:
                first_seen[key] = entry.local_day

    observed_by_row: dict[tuple[str, str | None], list[NormalizedJob]] = {}
    for entry in window_entries:
        for job in entry.jobs:
            if not is_matrix_kind(job.kind) or job.kind not in line_kinds:
                continue
            observed_by_row.setdefault((job.suite, job.case), []).append(job)
    if not observed_by_row:
        return []

    valid_entries = [entry for entry in entries if entry.valid]
    valid_runs = [entry.run for entry in valid_entries]
    valid_by_day: dict[date, list[_RunEntry]] = defaultdict(list)
    for entry in valid_entries:
        if entry.local_day in window_days:
            valid_by_day[entry.local_day].append(entry)

    expected_dates = set(expected_local_dates(line, window[0], window[-1], tz))
    since, until = _slot_bounds(window[0], window[-1], tz)
    slots_by_day: dict[date, list[Slot]] = defaultdict(list)
    for slot in iter_slots(line, since, until, tz):
        slots_by_day[slot.local_date].append(slot)

    absence_states = {
        day: _absence_state(
            day, expected_dates, slots_by_day, valid_runs, now
        )
        for day in window
        if day not in valid_by_day
    }

    rows: list[dict[str, Any]] = []
    for suite, case in sorted(observed_by_row, key=lambda key: (key[0], key[1] or "")):
        observed = observed_by_row[(suite, case)]
        kind = observed[0].kind
        conditional = _row_conditional(line, suite, observed)
        cells = [
            _build_cell(
                day=day,
                valid_entries=valid_by_day.get(day, ()),
                absence=absence_states.get(day),
                first_seen=first_seen[(suite, case)],
                line_kinds=line_kinds,
                suite=suite,
                case=case,
                kind=kind,
                conditional=conditional,
            )
            for day in window
        ]
        failure_count = sum(1 for cell in cells if cell["state"] == "fail")
        trailing_fail_streak = _trailing_fail_streak(cells)
        persistent_failure = (
            failure_count >= _PERSISTENT_FAILURE_COUNT
            or trailing_fail_streak >= _PERSISTENT_TRAILING_STREAK
        )
        rows.append(
            {
                "line_id": line.id,
                "suite": suite,
                "case": case,
                "kind": kind,
                "hardware": _first_hardware(observed),
                "conditional": conditional,
                "failure_count": failure_count,
                "trailing_fail_streak": trailing_fail_streak,
                "persistent_failure": persistent_failure,
                "cells": cells,
            }
        )
    return rows


def _line_entries(
    line: LineConfig,
    runs: Iterable[RunMeta],
    jobs_by_run: Mapping[int, Sequence[NormalizedJob]],
    tz: tzinfo,
) -> list[_RunEntry]:
    """Collect the line's scheduled runs (all dates), ascending by creation.

    Runs from other lines, non-schedule events, and runs without a
    ``created_at`` are ignored; a naive ``created_at`` raises ``ValueError``.
    Validity is decided by ``is_valid_run`` over the run's normalized jobs.
    """
    entries: list[_RunEntry] = []
    for run in runs:
        if run.line_id != line.id or run.event != _SCHEDULE_EVENT:
            continue
        if run.created_at is None:
            continue
        created_at = _require_aware("run.created_at", run.created_at)
        jobs = tuple(filter_excluded_jobs(_jobs_for(jobs_by_run, run)))
        entries.append(
            _RunEntry(
                run=run,
                local_day=local_date(created_at, tz),
                jobs=jobs,
                valid=is_valid_run(line, run, jobs),
            )
        )
    entries.sort(key=lambda entry: _run_sort_key(entry.run))
    return entries


def _absence_state(
    day: date,
    expected_dates: set[date],
    slots_by_day: Mapping[date, Sequence[Slot]],
    valid_runs: Sequence[RunMeta],
    now: datetime,
) -> str:
    """Return ``not_scheduled`` or ``missing`` for a date without valid runs.

    A date that expects no slot is ``not_scheduled``. An expected date is
    ``missing`` as soon as one of its slots is ``missed``; otherwise it is
    ``not_scheduled`` (pending/upcoming slots). A slot met by a run attributed
    to another local date falls back to ``not_scheduled`` because the date has
    no valid run to display.
    """
    if day not in expected_dates:
        return "not_scheduled"
    states = {slot_state(slot, valid_runs, now) for slot in slots_by_day.get(day, ())}
    if "missed" in states:
        return "missing"
    return "not_scheduled"


def _build_cell(
    *,
    day: date,
    valid_entries: Sequence[_RunEntry],
    absence: str | None,
    first_seen: date,
    line_kinds: frozenset[str],
    suite: str,
    case: str | None,
    kind: str,
    conditional: bool,
) -> dict[str, Any]:
    """Build one cell for a row on ``day``.

    Priority: dates before the row's first observed local date are
    ``not_scheduled`` with empty ids/tests (never retroactively missing, spec
    §8.9); then line-date states without valid runs (``not_scheduled``/
    ``missing``); then row absence from valid runs (``conditional`` for a
    conditional row, otherwise ``missing``); then job outcomes
    (``fail`` > ``running`` > ``pass`` > ``skip``).
    """
    if day < first_seen:
        return _cell(day, "not_scheduled", [], [], None, None)
    if not valid_entries:
        return _cell(day, absence or "not_scheduled", [], [], None, None)

    run_ids = [entry.run.run_id for entry in valid_entries]
    jobs = [
        job
        for entry in valid_entries
        for job in entry.jobs
        if job.kind in line_kinds and job.suite == suite and job.case == case
    ]
    if not jobs:
        state = "conditional" if conditional else "missing"
        return _cell(day, state, run_ids, [], None, None)
    tests_passed, tests_total = _test_totals(kind, jobs)
    return _cell(
        day,
        _job_state(jobs),
        run_ids,
        [job.job_id for job in jobs],
        tests_passed,
        tests_total,
    )


def _cell(
    day: date,
    state: str,
    run_ids: list[int | None],
    job_ids: list[int | None],
    tests_passed: int | None,
    tests_total: int | None,
) -> dict[str, Any]:
    return {
        "date": date_str(day),
        "state": state,
        "run_ids": run_ids,
        "job_ids": job_ids,
        "tests_passed": tests_passed,
        "tests_total": tests_total,
    }


def _trailing_fail_streak(cells: Sequence[Mapping[str, Any]]) -> int:
    """Count consecutive fail cells ending at the newest (last) column."""
    streak = 0
    for cell in reversed(cells):
        if cell.get("state") != "fail":
            break
        streak += 1
    return streak


def _job_state(jobs: Sequence[NormalizedJob]) -> str:
    """Aggregate contributing jobs into ``fail``/``running``/``pass``/``skip``.

    A terminal failure in any job (``failure``/``timed_out``/
    ``startup_failure``) wins over an unfinished sibling; otherwise any job
    whose status is not ``completed`` makes the cell ``running``; all-success
    jobs are ``pass`` and every remaining mix (skipped/cancelled/neutral/other)
    is ``skip``.
    """
    if any(job.conclusion in _FAIL_CONCLUSIONS for job in jobs):
        return "fail"
    if any(job.status != "completed" for job in jobs):
        return "running"
    if all(job.conclusion == "success" for job in jobs):
        return "pass"
    return "skip"


def _test_totals(
    kind: str, jobs: Sequence[NormalizedJob]
) -> tuple[int | None, int | None]:
    """Sum cell test counts when known; otherwise return ``(None, None)``.

    Build/merge rows never report test counts. Any contributing job with a
    missing ``tests_passed`` or ``tests_total`` makes the cell's counts unknown.
    """
    if kind in BUILD_JOB_KINDS:
        return None, None
    passed = 0
    total = 0
    for job in jobs:
        if job.tests_passed is None or job.tests_total is None:
            return None, None
        passed += job.tests_passed
        total += job.tests_total
    return passed, total


def _row_conditional(
    line: LineConfig, suite: str, observed_jobs: Sequence[NormalizedJob]
) -> bool:
    """Return whether the row is conditional.

    True when any observed job for the row is flagged conditional, or the suite
    matches one of ``line.conditional_jobs`` (case-insensitive fnmatch).
    """
    if any(job.conditional for job in observed_jobs):
        return True
    patterns = [pattern.strip().lower() for pattern in line.conditional_jobs]
    patterns = [pattern for pattern in patterns if pattern]
    candidate = suite.strip().lower()
    if not patterns or not candidate:
        return False
    return any(fnmatch.fnmatchcase(candidate, pattern) for pattern in patterns)


def _first_hardware(jobs: Sequence[NormalizedJob]) -> str | None:
    """Return the first non-null hardware among the row's observed jobs."""
    for job in jobs:
        if job.hardware is not None:
            return job.hardware
    return None


# --- run, slot, and time helpers --------------------------------------------


def _line_kinds(line: LineConfig) -> frozenset[str]:
    kinds = _RELEVANT_KINDS.get(line.kind)
    if kinds is None:
        expected = ", ".join(sorted(_RELEVANT_KINDS))
        raise ValueError(
            f"unsupported line kind {line.kind!r}; expected one of {expected}"
        )
    return kinds


def _jobs_for(
    jobs_by_run: Mapping[int, Sequence[NormalizedJob]], run: RunMeta
) -> Sequence[NormalizedJob]:
    if run.run_id is None:
        return ()
    return jobs_by_run.get(run.run_id, ())


def _run_sort_key(run: RunMeta) -> tuple[datetime, int]:
    """Sort runs by ``created_at`` ascending; ``run_id`` breaks ties."""
    created_at = _require_aware("run.created_at", run.created_at)
    return (created_at, run.run_id if run.run_id is not None else -1)


def _slot_bounds(
    start: date, end: date, tz: tzinfo
) -> tuple[datetime, datetime]:
    """Return the UTC ``[since, until)`` bounds covering local dates start..end."""
    since = datetime.combine(start, time.min, tzinfo=tz).astimezone(UTC)
    until = datetime.combine(
        end + timedelta(days=1), time.min, tzinfo=tz
    ).astimezone(UTC)
    return since, until


def _require_aware(name: str, value: datetime | None) -> datetime:
    if value is None or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be a timezone-aware datetime; got {value!r}")
    return value


def _as_tz(value: str | tzinfo) -> tzinfo:
    if isinstance(value, str):
        return ZoneInfo(value)
    return value


def _as_date(value: date | str) -> date:
    if isinstance(value, str):
        return date.fromisoformat(value)
    if isinstance(value, datetime) or not isinstance(value, date):
        raise TypeError(f"expected a date or ISO date string; got {value!r}")
    return value


def _normalize_dates(dates: Iterable[date | str]) -> list[date]:
    """Return unique dates sorted ascending."""
    return sorted({_as_date(value) for value in dates})
