"""Nightly CI collection service: fetch, parse, aggregate, and export.

:func:`collect_nightly` orchestrates the whole pipeline for one collection run:

* The window dates are the last ``max(config.windows)`` local dates ending at
  ``now``'s date in ``config.timezone`` (inclusive). Collection starts at local
  midnight of the backfill start (``today - (backfill_days - 1)``) and ends at
  ``now``; ``backfill_days`` defaults to ``config.backfill_days`` and is capped
  so runs before the largest configured window are never fetched. Thus the
  default 14-day backfill fetches the same 14 local dates.
* Each configured line (in config order; ``enabled`` is exported metadata
  only and does not skip collection) is processed independently: fetch
  scheduled runs, fetch every run's latest-attempt jobs, normalize them,
  fetch/cache logs (selection uses ``config.file_level_recent_days``; failed
  jobs are always eligible), and parse fetched or cached logs onto the jobs.
  Build/merge jobs are never selected for logs and therefore never receive
  tests.
* Logs are cached by job id under ``data_dir/cache/nightly-ci/logs``, so a
  second call reuses them without downloading again. Cached logs are parsed on
  every call, so run detail and aggregate test counts stay reproducible.
* Health and matrix blocks are built for every configured window and exported
  with run details, coverage, warnings, and ``degraded`` through
  :func:`collector.nightly_ci.export.write_status_files`.

Failure policy: a failed line run-list fetch is recorded as a warning and that
line is skipped (no runs/jobs/run details), while the remaining lines continue.
A failed run job-list fetch is recorded as a warning; the run itself is still
included (so its status/link is not hidden) with an empty job list and an empty
run detail. Per-job log failures come back in ``LogFetchResult.errors`` and
become warnings; the job keeps its conclusion and Actions link, and its test
fields stay ``None`` (never ``0``). Any failure sets ``degraded=True``. Warning
entries match the published contract ``{code, message, source, at}`` with
``source`` the line id and ``at`` the UTC ``Z`` collection timestamp;
``code`` is one of ``LINE_FETCH_FAILED``, ``JOB_FETCH_FAILED``,
``LOG_FETCH_FAILED``, or ``RUN_ID_MISSING`` (a run record without an id cannot
be fetched and is skipped). A whole-line log-fetcher exception is recorded as
one ``LOG_FETCH_FAILED`` warning (and one missing log), while the fetched jobs
stay in the output without parsed test data. Per-job parse findings (for
example a Test Summary/TIMINGS mismatch warning) are attached to the job's
``parse_warnings``; they are consistency notes rather than fetch failures, so
they neither add top-level warnings nor set ``degraded``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from collector.common.github import GitHubClient
from collector.common.timeutil import UTC, local_date, window_dates
from collector.nightly_ci import export
from collector.nightly_ci.aggregate import build_health
from collector.nightly_ci.config import NightlyConfig
from collector.nightly_ci.logparse import parse_log
from collector.nightly_ci.logs import LogStore, fetch_logs
from collector.nightly_ci.matrix import build_job_status_matrix
from collector.nightly_ci.models import LogFetchResult, NormalizedJob, RunMeta
from collector.nightly_ci.normalize import normalize_jobs
from collector.nightly_ci.source import fetch_line_runs, fetch_run_jobs

_LINE_FETCH_FAILED = "LINE_FETCH_FAILED"
_JOB_FETCH_FAILED = "JOB_FETCH_FAILED"
_LOG_FETCH_FAILED = "LOG_FETCH_FAILED"
_RUN_ID_MISSING = "RUN_ID_MISSING"


@dataclass
class CollectSummary:
    """Outcome of one :func:`collect_nightly` call.

    ``lines`` lists the line ids whose run-list fetch succeeded, in config
    order. ``runs``/``jobs`` count included scheduled runs and normalized jobs;
    ``logs_fetched``/``logs_cached``/``log_errors`` count log downloads, cache
    hits, and missing logs; ``warnings`` holds the published warning dicts and
    ``degraded`` is true when any warning was recorded. ``windows`` is the
    configured window list.
    """

    lines: list[str] = field(default_factory=list)
    runs: int = 0
    jobs: int = 0
    logs_fetched: int = 0
    logs_cached: int = 0
    log_errors: int = 0
    warnings: list[dict[str, str]] = field(default_factory=list)
    degraded: bool = False
    windows: list[int] = field(default_factory=list)


def collect_nightly(
    client: GitHubClient,
    config: NightlyConfig,
    site_dir: str | Path,
    data_dir: str | Path,
    now: datetime,
    backfill_days: int | None = None,
    max_workers: int | None = None,
) -> CollectSummary:
    """Collect, parse, aggregate, and export Nightly CI data for one run.

    ``now`` must be a timezone-aware datetime (it is treated as an instant and
    converted to UTC for timestamps). ``backfill_days`` overrides
    ``config.backfill_days`` and ``max_workers`` overrides
    ``config.log_max_workers``; both must be positive integers and are
    validated before any network or filesystem work. See the module docstring
    for window, failure, cache, and coverage semantics. Published files are
    written under ``site_dir/api/nightly-ci``; logs are cached under
    ``data_dir/cache/nightly-ci/logs``.

    ``jobs_detail_coverage`` reports: ``with_jobs`` (included runs with at least
    one normalized job), ``completed`` (included runs whose status is
    ``completed``), ``failed_fetches`` (failed line run-list and run job-list
    fetches), ``missing_logs`` (log fetch failures: one per failed job, or one
    for a whole-line log-fetcher exception), ``logs_fetched``/``logs_cached``
    (this run's downloads/cache hits), and ``jobs_total`` (normalized jobs
    across included runs).
    """
    _require_aware("now", now)
    tz = ZoneInfo(config.timezone)
    today_local = local_date(now, tz)
    window_start = window_dates(today_local, max(config.windows))[0]
    backfill = config.backfill_days if backfill_days is None else backfill_days
    workers = config.log_max_workers if max_workers is None else max_workers
    _require_positive_int("backfill_days", backfill)
    _require_positive_int("max_workers", workers)

    since_local = max(
        window_start, today_local - timedelta(days=backfill - 1)
    )
    since_utc = datetime.combine(since_local, time.min, tzinfo=tz).astimezone(UTC)
    until_utc = now
    generated_at = _iso_utc(now)
    store = LogStore(Path(data_dir) / "cache" / "nightly-ci" / "logs")

    runs_by_line: dict[str, list[RunMeta]] = {}
    jobs_by_run: dict[int, list[NormalizedJob]] = {}
    run_details: dict[int, dict[str, Any]] = {}
    warnings: list[dict[str, str]] = []
    processed_lines: list[str] = []
    failed_fetches = 0
    logs_fetched = 0
    logs_cached = 0
    log_errors = 0

    for line in config.lines:
        try:
            fetched_runs = fetch_line_runs(client, line, since_utc, until_utc)
        except Exception as exc:  # A failed line must not stop the other lines.
            warnings.append(
                _warning(
                    _LINE_FETCH_FAILED,
                    f"Failed to fetch runs for line {line.id!r}: "
                    f"{_error_detail(exc)}",
                    line.id,
                    generated_at,
                )
            )
            failed_fetches += 1
            continue

        runs: list[RunMeta] = []
        for run in fetched_runs:
            if run.run_id is None:
                warnings.append(
                    _warning(
                        _RUN_ID_MISSING,
                        f"Skipped run without an id on line {line.id!r}",
                        line.id,
                        generated_at,
                    )
                )
                continue
            runs.append(run)
        processed_lines.append(line.id)
        runs_by_line[line.id] = runs

        line_jobs: list[NormalizedJob] = []
        for run in runs:
            try:
                job_metas = fetch_run_jobs(client, line, run.run_id)
            except Exception as exc:
                warnings.append(
                    _warning(
                        _JOB_FETCH_FAILED,
                        f"Failed to fetch jobs for run {run.run_id} "
                        f"on line {line.id!r}: {_error_detail(exc)}",
                        line.id,
                        generated_at,
                    )
                )
                failed_fetches += 1
                jobs_by_run[run.run_id] = []
                continue
            normalized = normalize_jobs(job_metas, line)
            jobs_by_run[run.run_id] = normalized
            line_jobs.extend(normalized)

        runs_by_id = {run.run_id: run for run in runs}
        log_result = LogFetchResult()
        try:
            log_result = fetch_logs(
                client,
                line,
                line_jobs,
                runs_by_id,
                store,
                now,
                config.file_level_recent_days,
                tz,
                max_workers=workers,
            )
        except Exception as exc:  # Unexpected line-level log failure.
            warnings.append(
                _warning(
                    _LOG_FETCH_FAILED,
                    f"Failed to fetch logs for line {line.id!r}: "
                    f"{_error_detail(exc)}",
                    line.id,
                    generated_at,
                )
            )
            log_errors += 1
        else:
            for job_id, message in log_result.errors.items():
                warnings.append(
                    _warning(
                        _LOG_FETCH_FAILED,
                        f"Failed to fetch log for job {job_id} on line "
                        f"{line.id!r}: {message}",
                        line.id,
                        generated_at,
                    )
                )
                log_errors += 1
        logs_fetched += len(log_result.fetched)
        logs_cached += len(log_result.cached)
        _attach_parsed_logs(line_jobs, log_result.logs)

        for run in runs:
            run_details[run.run_id] = export.run_detail_document(
                run,
                jobs_by_run.get(run.run_id, []),
                generated_at,
            )

    dates_by_window = {
        days: window_dates(today_local, days) for days in config.windows
    }
    health_by_window = {
        days: build_health(
            config.lines,
            runs_by_line,
            jobs_by_run,
            dates,
            now,
            config.timezone,
        )
        for days, dates in dates_by_window.items()
    }
    matrix_by_window = {
        days: build_job_status_matrix(
            config.lines,
            runs_by_line,
            jobs_by_run,
            dates,
            now,
            config.timezone,
        )
        for days, dates in dates_by_window.items()
    }

    all_runs = [run for runs in runs_by_line.values() for run in runs]
    runs_total = len(all_runs)
    jobs_total = sum(len(jobs) for jobs in jobs_by_run.values())
    with_jobs = sum(1 for run in all_runs if jobs_by_run.get(run.run_id))
    completed = sum(1 for run in all_runs if run.status == "completed")
    degraded = bool(warnings)
    coverage = {
        "with_jobs": with_jobs,
        "completed": completed,
        "failed_fetches": failed_fetches,
        "missing_logs": log_errors,
        "logs_fetched": logs_fetched,
        "logs_cached": logs_cached,
        "jobs_total": jobs_total,
    }

    export.write_status_files(
        site_dir,
        generated_at,
        config,
        health_by_window,
        matrix_by_window,
        run_details,
        coverage,
        warnings,
        degraded,
    )
    return CollectSummary(
        lines=processed_lines,
        runs=runs_total,
        jobs=jobs_total,
        logs_fetched=logs_fetched,
        logs_cached=logs_cached,
        log_errors=log_errors,
        warnings=warnings,
        degraded=degraded,
        windows=list(config.windows),
    )


def _attach_parsed_logs(
    jobs: list[NormalizedJob], logs: Mapping[int, str]
) -> None:
    """Parse ``logs`` once per job id and attach the findings to ``jobs``.

    Only jobs whose id has a fetched/cached log are touched; jobs without a log
    keep their normalized empty parse fields (``None`` counts, empty tuples),
    so missing logs never become zero. ``tests_passed``/``tests_total`` are set
    only from a parsed Test Summary; TIMINGS, failed files, and parse warnings
    are always copied from the parse result.
    """
    if not logs:
        return
    parsed_by_job = {
        job_id: parse_log(text) for job_id, text in logs.items()
    }
    for job in jobs:
        if job.job_id is None:
            continue
        parsed = parsed_by_job.get(job.job_id)
        if parsed is None:
            continue
        if parsed.tests_summary is not None:
            job.tests_passed, job.tests_total = parsed.tests_summary
        job.tests = parsed.tests
        job.failed_files = parsed.failed_files
        job.parse_warnings = parsed.warnings


def _warning(code: str, message: str, source: str, at: str) -> dict[str, str]:
    """Return one contract-shaped warning entry."""
    return {"code": code, "message": message, "source": source, "at": at}


def _error_detail(exc: Exception) -> str:
    """Format an exception type and message for warning output."""
    message = str(exc).strip()
    if message:
        return f"{type(exc).__name__}: {message}"
    return type(exc).__name__


def _iso_utc(value: datetime) -> str:
    """Format an aware datetime as an ISO 8601 UTC string ending in ``Z``."""
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _require_aware(name: str, value: datetime) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(
            f"{name} must be a timezone-aware datetime; got {value!r}"
        )
    return value


def _require_positive_int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer; got {value!r}")
    return value
