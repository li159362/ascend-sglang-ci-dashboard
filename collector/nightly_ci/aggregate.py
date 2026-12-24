"""Health and daily aggregation for Nightly CI.

Pure functions that turn normalized runs/jobs into contract-shaped,
JSON-serializable dictionaries for ``site/api/nightly-ci/status-days-*.json``:

* :func:`run_outcome` maps a run's status/conclusion to pass/fail/other/running.
* :func:`is_valid_run` decides whether a run actually ran something for its line.
* :func:`line_summary` builds the per-line health card (``LineSummary``).
* :func:`daily_entry` aggregates one line for one local date.
* :func:`build_health` assembles ``{"summary": {...}, "daily": [...]}``.

Rules (see ``docs/design/02-data-contracts.md`` §3.2 and spec 002 §5):

* Only ``event == "schedule"`` runs enter health and daily output;
  ``pull_request``, ``workflow_dispatch`` and runs with an unknown event are
  excluded. :func:`is_valid_run` does not inspect ``event`` (the health/daily
  selectors do), so Task 10's matrix should be fed schedule runs only or filter
  on event itself.
* Dates and windows use the display timezone (``tz``, normally Asia/Shanghai);
  a run is attributed to the local date of its ``created_at``.
* Summary counts only valid runs inside the date window. ``total_runs`` is
  ``passed + failed + other + in_progress`` (all valid scheduled runs,
  including in-progress ones), while ``pass_rate`` is
  ``passed / (passed + failed) * 100`` over completed valid runs only (``other``
  completed runs are excluded from the denominator; ``None`` when the
  denominator is zero).
* ``latest`` is the latest valid scheduled run by ``created_at``, including
  in-progress runs. ``streak`` counts consecutive completed valid runs from the
  most recent one; an ``other`` completion breaks the streak (``none``/``0``).
* Daily entries include every scheduled run on the local date regardless of
  validity (each ``RunRecord`` carries ``valid``), while summary counts use
  valid runs only. Daily test totals sum only test-like jobs
  (``test``/``perf``/``accuracy``/``multi-node``) that have both
  ``tests_passed`` and ``tests_total``; other test-like jobs are counted as
  ``tests_unknown_jobs``. Build lines have no test counts (all ``None``).
* ``slot_coverage`` summarises expected schedule slots for the window (or a
  single local date in :func:`daily_entry`): each expected slot is ``met``,
  ``missed``, or ``pending`` at ``now``; future/pending slots count in
  ``expected``; ``missed_slots``/``pending_slots`` carry ``scheduled_at`` (ISO
  UTC) and ``local_date``. Coverage is computed from valid scheduled runs and
  never overwrites run outcomes.
* Excluded failure-analysis/recommendation jobs (see
  :func:`collector.nightly_ci.normalize.is_excluded_job`) are filtered out
  defensively even for direct callers.
* Job records expose ``log_available`` (raw log fetched/cached, or parse
  artifacts present) and ``log_parsed`` (at least one structured finding); a
  fetched-but-unparsed log is available but not parsed.
* ``daily_entry`` returns the per-line block; :func:`build_health` wraps it as
  ``{"date": ..., "timezone": ..., "workflows": {line_id: block}}``.
* Timestamps are emitted as ISO 8601 UTC strings with ``Z``; missing values are
  ``None``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any, Literal
from zoneinfo import ZoneInfo

from collector.common.timeutil import UTC, date_str, local_date
from collector.nightly_ci.config import LineConfig
from collector.nightly_ci.models import NormalizedJob, RunMeta
from collector.nightly_ci.normalize import duration_minutes, filter_excluded_jobs
from collector.nightly_ci.schedule import Slot, iter_slots, slot_state

TEST_JOB_KINDS: frozenset[str] = frozenset({"test", "perf", "accuracy", "multi-node"})
BUILD_JOB_KINDS: frozenset[str] = frozenset({"build", "merge"})
_RELEVANT_KINDS: dict[str, frozenset[str]] = {
    "test": TEST_JOB_KINDS,
    "image_build": BUILD_JOB_KINDS,
}
_TERMINAL_CONCLUSIONS: frozenset[str] = frozenset(
    {"success", "failure", "timed_out", "startup_failure"}
)
_FAIL_CONCLUSIONS: frozenset[str] = frozenset({"failure", "timed_out", "startup_failure"})
_SCHEDULE_EVENT = "schedule"


def run_outcome(run: RunMeta) -> Literal["pass", "fail", "other", "running"]:
    """Map a run to ``pass``/``fail``/``other``/``running``.

    Runs whose status is not ``completed`` (including ``None``) are
    ``running``. Completed runs map ``success`` to ``pass``,
    ``failure``/``timed_out``/``startup_failure`` to ``fail``, and every other
    conclusion (``cancelled``, ``skipped``, ``neutral``, ``action_required``,
    ``None``, or an unknown value) to ``other`` so an unknown conclusion can
    never count as a pass.
    """
    if run.status != "completed":
        return "running"
    if run.conclusion == "success":
        return "pass"
    if run.conclusion in _FAIL_CONCLUSIONS:
        return "fail"
    return "other"


def is_valid_run(
    line: LineConfig,
    run: RunMeta,
    jobs: Iterable[NormalizedJob],
) -> bool:
    """Return whether ``run`` really ran work for ``line``.

    Relevant job kinds are ``test``/``perf``/``accuracy``/``multi-node`` for a
    ``test`` line and ``build``/``merge`` for an ``image_build`` line.

    * A run that is not completed is valid when at least one relevant job
      exists (queued/in-progress jobs allowed), so running state can surface.
    * A completed run is valid when at least one relevant job reached a
      terminal conclusion (``success``/``failure``/``timed_out``/
      ``startup_failure``). All-skipped, gate-only, config-only, and empty runs
      are therefore invalid, as are runs with only cancelled/neutral/action
      required relevant jobs.
    """
    relevant = _relevant_kinds(line)
    relevant_jobs = [job for job in jobs if job.kind in relevant]
    if not relevant_jobs:
        return False
    if run.status != "completed":
        return True
    return any(job.conclusion in _TERMINAL_CONCLUSIONS for job in relevant_jobs)


def line_summary(
    line: LineConfig,
    runs: Iterable[RunMeta],
    jobs_by_run: Mapping[int, Sequence[NormalizedJob]],
    dates: Iterable[date | str],
    now: datetime,
    tz: str | tzinfo,
) -> dict[str, Any]:
    """Build the ``LineSummary`` dict for ``line`` over ``dates``.

    ``dates`` are local dates (or ISO ``YYYY-MM-DD`` strings); only runs whose
    ``created_at`` falls on one of them (in ``tz``) are counted. See the module
    docstring for validity, pass-rate, ``latest``, ``streak``, and
    ``slot_coverage`` rules. ``now`` must be timezone-aware and classifies each
    expected slot as met/missed/pending in ``slot_coverage``; it does not change
    the run window or outcomes, which are determined by ``dates`` and run
    timestamps only.
    """
    _require_aware("now", now)
    display_tz = _as_tz(tz)
    window = _normalize_dates(dates)
    run_list = list(runs)
    valid_runs = _select_runs(
        line,
        run_list,
        tz=display_tz,
        dates=set(window),
        jobs_by_run=jobs_by_run,
        valid_only=True,
    )
    outcomes = [(run, run_outcome(run)) for run in valid_runs]
    passed = sum(1 for _, outcome in outcomes if outcome == "pass")
    failed = sum(1 for _, outcome in outcomes if outcome == "fail")
    other = sum(1 for _, outcome in outcomes if outcome == "other")
    in_progress = sum(1 for _, outcome in outcomes if outcome == "running")
    completed = passed + failed
    pass_rate = round(passed / completed * 100, 1) if completed else None
    latest_run = _latest_run(valid_runs)
    return {
        "label": line.label,
        "url": _workflow_url(line),
        "kind": line.kind,
        "total_runs": passed + failed + other + in_progress,
        "passed": passed,
        "failed": failed,
        "other": other,
        "in_progress": in_progress,
        "pass_rate": pass_rate,
        "latest": _latest_record(latest_run) if latest_run is not None else None,
        "streak": _streak(outcomes),
        "slot_coverage": slot_coverage(
            line, run_list, jobs_by_run, window, now, display_tz
        ),
    }


def daily_entry(
    date: date | str,
    line: LineConfig,
    runs: Iterable[RunMeta],
    jobs_by_run: Mapping[int, Sequence[NormalizedJob]],
    now: datetime,
    tz: str | tzinfo,
) -> dict[str, Any]:
    """Aggregate ``line`` for one local date; return the per-line block.

    ``date`` may be a ``date`` or an ISO ``YYYY-MM-DD`` string; it is matched
    against the run's ``created_at`` local date in ``tz``. The returned block is
    what :func:`build_health` places under ``DailyEntry.workflows[line.id]``.
    Every scheduled run on the date is included regardless of validity (each
    ``RunRecord`` carries ``valid``), and ``ongoing``/``has_ongoing`` are both
    true when any included run is not completed. ``runs`` are ordered ascending
    by ``created_at`` (``run_id`` breaks ties). The block also carries
    ``slot_coverage`` for that one local date, so a missed slot is visible even
    when another slot on the same date was met by a run.

    Job counts cover every job of every included run: ``success`` jobs are
    passed, ``failure``/``timed_out``/``startup_failure`` are failed, and
    ``skipped`` is skipped; other conclusions (``cancelled``, ``neutral``,
    ``action_required``, ``None``) and unfinished jobs count only in
    ``jobs_total``. Test totals cover test-like jobs with both
    ``tests_passed`` and ``tests_total`` parsed; build lines emit ``None`` for
    all four test fields.
    """
    _require_aware("now", now)
    display_tz = _as_tz(tz)
    local_day = _as_date(date)
    run_list = list(runs)
    selected = _select_runs(
        line,
        run_list,
        tz=display_tz,
        dates={local_day},
        jobs_by_run=jobs_by_run,
        valid_only=False,
    )
    run_records: list[dict[str, Any]] = []
    all_jobs: list[NormalizedJob] = []
    for run in selected:
        jobs = _jobs_for(jobs_by_run, run)
        all_jobs.extend(jobs)
        run_records.append(_run_record(line, run, jobs))
    ongoing = any(run.status != "completed" for run in selected)
    jobs_passed, jobs_failed, jobs_skipped = _job_counts(all_jobs)
    test_fields = _test_counts(line, all_jobs)
    return {
        "runs": run_records,
        "run_count": len(selected),
        "ongoing": ongoing,
        "has_ongoing": ongoing,
        "jobs_passed": jobs_passed,
        "jobs_failed": jobs_failed,
        "jobs_skipped": jobs_skipped,
        "jobs_total": len(all_jobs),
        "tests_passed": test_fields["tests_passed"],
        "tests_total": test_fields["tests_total"],
        "tests_known_jobs": test_fields["tests_known_jobs"],
        "tests_unknown_jobs": test_fields["tests_unknown_jobs"],
        "slot_coverage": slot_coverage(
            line, run_list, jobs_by_run, [local_day], now, display_tz
        ),
    }


def build_health(
    lines: Sequence[LineConfig],
    runs_by_line: Mapping[str, Sequence[RunMeta]],
    jobs_by_run: Mapping[int, Sequence[NormalizedJob]],
    dates: Iterable[date | str],
    now: datetime,
    tz: str | tzinfo,
) -> dict[str, Any]:
    """Build ``{"summary": {line_id: LineSummary}, "daily": [DailyEntry]}``.

    ``daily`` is ordered ascending by local date and contains one entry for
    every date in ``dates`` (including dates without runs). Each entry is
    ``{"date": ISO date, "timezone": timezone name, "workflows": {...}}`` where
    ``workflows`` maps every line id to :func:`daily_entry`'s block. ``summary``
    maps every line id to :func:`line_summary` over the same dates. Lines
    missing from ``runs_by_line`` are treated as having no runs.
    """
    _require_aware("now", now)
    display_tz = _as_tz(tz)
    tz_name = _tz_name(tz)
    window = _normalize_dates(dates)
    # Materialize once so an iterable of lines can be walked for both outputs.
    line_list = list(lines)
    summary: dict[str, dict[str, Any]] = {}
    per_line_runs: dict[str, list[RunMeta]] = {}
    for line in line_list:
        line_runs = list(runs_by_line.get(line.id, ()))
        per_line_runs[line.id] = line_runs
        summary[line.id] = line_summary(
            line, line_runs, jobs_by_run, window, now, display_tz
        )
    daily: list[dict[str, Any]] = []
    for day in window:
        workflows = {
            line.id: daily_entry(
                day, line, per_line_runs[line.id], jobs_by_run, now, display_tz
            )
            for line in line_list
        }
        daily.append({"date": date_str(day), "timezone": tz_name, "workflows": workflows})
    return {"summary": summary, "daily": daily}


def slot_coverage(
    line: LineConfig,
    runs: Iterable[RunMeta],
    jobs_by_run: Mapping[int, Sequence[NormalizedJob]],
    dates: Iterable[date | str],
    now: datetime,
    tz: str | tzinfo,
) -> dict[str, Any]:
    """Return the contract ``slot_coverage`` object for ``line`` over ``dates``.

    Expected slots are the line's cron slots whose ``local_date`` falls on one
    of ``dates`` (window dates for :func:`line_summary`, one date for
    :func:`daily_entry`). Every slot is classified at ``now`` by
    :func:`collector.nightly_ci.schedule.slot_state` against valid scheduled
    runs supplied for the line: ``met`` (a valid run was created in the slot
    window), ``missed`` (grace passed with no such run), or ``pending`` (grace
    not over yet, including future slots). ``expected`` always equals
    ``met + missed + pending``. ``missed_slots``/``pending_slots`` are ordered
    by scheduled time and carry ISO UTC ``scheduled_at`` plus ``local_date``.
    """
    _require_aware("now", now)
    display_tz = _as_tz(tz)
    window = _normalize_dates(dates)
    empty: dict[str, Any] = {
        "expected": 0,
        "met": 0,
        "missed": 0,
        "pending": 0,
        "missed_slots": [],
        "pending_slots": [],
    }
    if not window:
        return empty

    window_days = set(window)
    valid_runs = [
        run
        for run in runs
        if run.line_id == line.id
        and run.event == _SCHEDULE_EVENT
        and run.created_at is not None
        and is_valid_run(line, run, _jobs_for(jobs_by_run, run))
    ]
    since, until = _local_day_bounds(window[0], window[-1], display_tz)
    slots = [
        slot
        for slot in iter_slots(line, since, until, display_tz)
        if slot.local_date in window_days
    ]
    met = 0
    missed_slots: list[dict[str, Any]] = []
    pending_slots: list[dict[str, Any]] = []
    for slot in slots:
        state = slot_state(slot, valid_runs, now)
        if state == "met":
            met += 1
        elif state == "missed":
            missed_slots.append(_slot_record(slot))
        else:
            pending_slots.append(_slot_record(slot))
    return {
        "expected": len(slots),
        "met": met,
        "missed": len(missed_slots),
        "pending": len(pending_slots),
        "missed_slots": missed_slots,
        "pending_slots": pending_slots,
    }


# --- selection and counting helpers -----------------------------------------


def _relevant_kinds(line: LineConfig) -> frozenset[str]:
    kinds = _RELEVANT_KINDS.get(line.kind)
    if kinds is None:
        expected = ", ".join(sorted(_RELEVANT_KINDS))
        raise ValueError(
            f"unsupported line kind {line.kind!r}; expected one of {expected}"
        )
    return kinds


def _select_runs(
    line: LineConfig,
    runs: Iterable[RunMeta],
    *,
    tz: tzinfo,
    dates: set[date],
    jobs_by_run: Mapping[int, Sequence[NormalizedJob]],
    valid_only: bool,
) -> list[RunMeta]:
    """Return the line's schedule runs on ``dates``, ascending by creation.

    Runs from other lines, non-schedule events, and runs without an aware
    ``created_at`` are skipped. ``valid_only`` additionally drops runs that
    :func:`is_valid_run` rejects.
    """
    selected: list[RunMeta] = []
    for run in runs:
        if run.line_id != line.id or run.event != _SCHEDULE_EVENT:
            continue
        if run.created_at is None:
            continue
        created_at = _require_aware("run.created_at", run.created_at)
        if local_date(created_at, tz) not in dates:
            continue
        if valid_only and not is_valid_run(line, run, _jobs_for(jobs_by_run, run)):
            continue
        selected.append(run)
    selected.sort(key=_run_sort_key)
    return selected


def _jobs_for(
    jobs_by_run: Mapping[int, Sequence[NormalizedJob]], run: RunMeta
) -> list[NormalizedJob]:
    """Return ``run``'s jobs with excluded AI/recommendation jobs removed."""
    if run.run_id is None:
        return []
    return filter_excluded_jobs(jobs_by_run.get(run.run_id, ()))


def _run_sort_key(run: RunMeta) -> tuple[datetime, int]:
    """Sort runs by ``created_at`` ascending; ``run_id`` breaks ties."""
    created_at = _require_aware("run.created_at", run.created_at)
    return (created_at, run.run_id if run.run_id is not None else -1)


def _latest_run(runs: Sequence[RunMeta]) -> RunMeta | None:
    if not runs:
        return None
    return max(runs, key=_run_sort_key)


def _streak(outcomes: Sequence[tuple[RunMeta, str]]) -> dict[str, Any]:
    """Return ``{"type": "pass"|"fail"|"none", "count": int}``.

    Only completed outcomes participate (in-progress runs are ignored). The
    most recent completed run decides the type; an ``other`` completion breaks
    the streak (and yields ``none``/``0`` when it is the newest completion).
    """
    completed = sorted(
        ((run, outcome) for run, outcome in outcomes if outcome != "running"),
        key=lambda item: _run_sort_key(item[0]),
        reverse=True,
    )
    if not completed:
        return {"type": "none", "count": 0}
    latest_outcome = completed[0][1]
    if latest_outcome not in ("pass", "fail"):
        return {"type": "none", "count": 0}
    count = 0
    for _, outcome in completed:
        if outcome != latest_outcome:
            break
        count += 1
    return {"type": latest_outcome, "count": count}


def _job_counts(jobs: Sequence[NormalizedJob]) -> tuple[int, int, int]:
    """Return ``(passed, failed, skipped)`` job counts by conclusion."""
    passed = sum(1 for job in jobs if job.conclusion == "success")
    failed = sum(1 for job in jobs if job.conclusion in _FAIL_CONCLUSIONS)
    skipped = sum(1 for job in jobs if job.conclusion == "skipped")
    return passed, failed, skipped


def _test_counts(
    line: LineConfig, jobs: Sequence[NormalizedJob]
) -> dict[str, int | None]:
    """Return the four daily test fields for ``line``.

    Build lines have no test counts (all ``None``). Test lines count only
    test-like jobs; a job is known when both ``tests_passed`` and
    ``tests_total`` are present, otherwise unknown. Non-test kinds (gate,
    config, other, build, merge) never contribute to test counts.
    """
    _relevant_kinds(line)
    if line.kind == "image_build":
        return {
            "tests_passed": None,
            "tests_total": None,
            "tests_known_jobs": None,
            "tests_unknown_jobs": None,
        }
    passed = 0
    total = 0
    known = 0
    unknown = 0
    for job in jobs:
        if job.kind not in TEST_JOB_KINDS:
            continue
        if job.tests_passed is None or job.tests_total is None:
            unknown += 1
            continue
        known += 1
        passed += job.tests_passed
        total += job.tests_total
    return {
        "tests_passed": passed,
        "tests_total": total,
        "tests_known_jobs": known,
        "tests_unknown_jobs": unknown,
    }


# --- record builders --------------------------------------------------------


def _latest_record(run: RunMeta) -> dict[str, Any]:
    """Return the ``LineSummary.latest`` projection of ``run``."""
    return {
        "run_id": run.run_id,
        "run_number": run.run_number,
        "status": run.status,
        "conclusion": run.conclusion,
        "event": run.event,
        "created_at": _iso(run.created_at, "run.created_at"),
        "updated_at": _iso(run.updated_at, "run.updated_at"),
        "html_url": run.html_url,
        "head_sha": run.head_sha,
        "display_title": run.display_title,
        "run_attempt": run.run_attempt,
    }


def _run_record(
    line: LineConfig, run: RunMeta, jobs: Sequence[NormalizedJob]
) -> dict[str, Any]:
    """Return a contract ``RunRecord`` (with ``jobs``) for daily output."""
    created_at = _iso(run.created_at, "run.created_at")
    run_started_at = _iso(run.run_started_at, "run.run_started_at")
    updated_at = _iso(run.updated_at, "run.updated_at")
    return {
        "run_id": run.run_id,
        "run_number": run.run_number,
        "status": run.status,
        "conclusion": run.conclusion,
        "event": run.event,
        "run_attempt": run.run_attempt,
        "head_sha": run.head_sha,
        "display_title": run.display_title,
        "created_at": created_at,
        "run_started_at": run_started_at,
        "updated_at": updated_at,
        "html_url": run.html_url,
        "duration_minutes": _run_duration(run),
        "ongoing": run.status != "completed",
        "valid": is_valid_run(line, run, jobs),
        "jobs": [_job_record(job) for job in jobs],
    }


def _job_record(job: NormalizedJob) -> dict[str, Any]:
    """Return a contract ``JobRecord`` for daily output.

    ``duration_minutes`` uses the precomputed normalized value and falls back
    to ``started_at``/``completed_at``. ``tests_source`` is ``"test_summary"``
    when either test count is present. ``log_available``/``log_parsed`` come
    from :func:`_log_status`: a fetched-but-unparsed log is available but not
    parsed, while a never-fetched job is neither.
    """
    created_at = _iso(job.created_at, "job.created_at")
    started_at = _iso(job.started_at, "job.started_at")
    completed_at = _iso(job.completed_at, "job.completed_at")
    has_summary = job.tests_passed is not None or job.tests_total is not None
    log_available, log_parsed = _log_status(job)
    duration = job.duration_minutes
    if duration is None:
        duration = duration_minutes(job.started_at, job.completed_at)
    return {
        "id": job.job_id,
        "name": job.raw_name,
        "suite": job.suite,
        "partition": job.partition,
        "case": job.case,
        "kind": job.kind,
        "hardware": job.hardware,
        "status": job.status,
        "conclusion": job.conclusion,
        "created_at": created_at,
        "started_at": started_at,
        "completed_at": completed_at,
        "duration_minutes": duration,
        "labels": list(job.labels),
        "runner_name": job.runner_name,
        "html_url": job.html_url,
        "tests_passed": job.tests_passed,
        "tests_total": job.tests_total,
        "tests_source": "test_summary" if has_summary else None,
        "log_available": log_available,
        "log_parsed": log_parsed,
    }


def _log_status(job: NormalizedJob) -> tuple[bool, bool]:
    """Return ``(log_available, log_parsed)`` for a daily ``JobRecord``.

    ``log_available`` is true when the raw log was fetched or read from cache
    (``job.log_fetched``) or when parse artifacts prove a log was parsed (for
    direct callers that construct jobs without the service's explicit flags).
    ``log_parsed`` is true when parsing produced at least one finding. A
    fetched log that yielded nothing is therefore available but unparsed, and a
    never-fetched job is neither.
    """
    has_artifacts = _has_parse_artifacts(job)
    return (
        bool(job.log_fetched or has_artifacts),
        bool(job.log_parsed or has_artifacts),
    )


def _has_parse_artifacts(job: NormalizedJob) -> bool:
    """Return whether ``job`` carries any structured parse artifact."""
    return (
        job.tests_passed is not None
        or job.tests_total is not None
        or bool(job.tests)
        or bool(job.failed_files)
        or bool(job.parse_warnings)
    )


def _slot_record(slot: Slot) -> dict[str, Any]:
    """Project a slot to the contract ``{scheduled_at, local_date}`` shape."""
    return {
        "scheduled_at": _iso(slot.scheduled_at, "slot.scheduled_at"),
        "local_date": date_str(slot.local_date),
    }


def _local_day_bounds(
    start: date, end: date, tz: tzinfo
) -> tuple[datetime, datetime]:
    """Return the UTC ``[since, until)`` bounds covering local dates start..end."""
    since = datetime.combine(start, time.min, tzinfo=tz).astimezone(UTC)
    until = datetime.combine(
        end + timedelta(days=1), time.min, tzinfo=tz
    ).astimezone(UTC)
    return since, until


def _run_duration(run: RunMeta) -> float | None:
    """Run duration in minutes from run_started_at (or created_at) to updated_at.

    Uses :func:`collector.nightly_ci.normalize.duration_minutes` (two-decimal
    rounding); returns ``None`` when either bound is missing or the interval is
    negative.
    """
    if run.run_started_at is not None:
        start = _require_aware("run.run_started_at", run.run_started_at)
    elif run.created_at is not None:
        start = _require_aware("run.created_at", run.created_at)
    else:
        return None
    if run.updated_at is None:
        return None
    end = _require_aware("run.updated_at", run.updated_at)
    return duration_minutes(start, end)


def _workflow_url(line: LineConfig) -> str:
    return f"https://github.com/{line.repo}/actions/workflows/{line.workflow_file}"


# --- time, date, and timezone helpers ---------------------------------------


def _iso(value: datetime | None, name: str) -> str | None:
    """Format an aware datetime as an ISO 8601 UTC string ending in ``Z``."""
    if value is None:
        return None
    return _require_aware(name, value).astimezone(UTC).isoformat().replace("+00:00", "Z")


def _require_aware(name: str, value: datetime | None) -> datetime:
    if value is None or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be a timezone-aware datetime; got {value!r}")
    return value


def _as_tz(value: str | tzinfo) -> tzinfo:
    if isinstance(value, str):
        return ZoneInfo(value)
    return value


def _tz_name(value: str | tzinfo) -> str:
    """Return a stable timezone name for the ``DailyEntry.timezone`` field."""
    if isinstance(value, str):
        return value
    key = getattr(value, "key", None)
    if isinstance(key, str) and key:
        return key
    name = value.tzname(None)
    return name or str(value)


def _as_date(value: date | str) -> date:
    if isinstance(value, str):
        return date.fromisoformat(value)
    if isinstance(value, datetime) or not isinstance(value, date):
        raise TypeError(f"expected a date or ISO date string; got {value!r}")
    return value


def _normalize_dates(dates: Iterable[date | str]) -> list[date]:
    """Return unique dates sorted ascending."""
    return sorted({_as_date(value) for value in dates})
