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
  drop excluded failure-analysis/recommendation jobs, fetch/cache logs
  (selection uses ``config.file_level_recent_days``; failed jobs are always
  eligible), and parse fetched or cached logs onto the jobs. Build/merge jobs
  are never selected for logs and therefore never receive tests.
* Excluded jobs: ``Analyze failure report``, its
  ``cross-reference failures with recommendations`` child, and
  ``Recommend tests from coverage`` / ``recommend-tests-from-coverage`` are
  removed right after normalization (see :func:`normalize.is_excluded_job`).
  They never enter log selection, run detail, daily job/test counts, the
  matrix, or ``jobs_total``; gate/build/config jobs such as
  ``check-all-jobs``, ``pr-gate``, ``build``, ``merge``, ``check-changes``, and
  ``set-image-config`` are kept.
* Logs are cached by job id under ``data_dir/cache/nightly-ci/logs``, so a
  second call reuses them without downloading again. Cached logs are parsed on
  every call, so run detail and aggregate test counts stay reproducible.
* Health and matrix blocks are built for every configured window and exported
  with run details, coverage, warnings, ``degraded``, and an effective config
  (``backfill_days`` set to the backfill actually applied: the override or
  config value, capped at the largest window) through
  :func:`collector.nightly_ci.export.write_status_files`.

Failure policy: a failed line run-list fetch is recorded as a warning and that
line is skipped (no runs/jobs/run details), while the remaining lines continue.
A failed run job-list fetch is recorded as a warning; the run itself is still
included (so its status/link is not hidden) with an empty job list and an empty
run detail. Per-job log failures come back in ``LogFetchResult.errors`` and
become warnings; the job keeps its conclusion and Actions link, and its test
fields stay ``None`` (never ``0``). Any failure sets ``degraded=True``. Warning
entries match the published contract ``{code, message, source, at}`` with
``source`` the line id (``<line_id>/run/<run_id>`` for per-job
``LOG_UNPARSED``/``LOG_PARSE_FAILED`` warnings) and ``at`` the UTC ``Z``
collection timestamp; ``code`` is one of ``LINE_FETCH_FAILED``,
``JOB_FETCH_FAILED``, ``LOG_FETCH_FAILED``, ``LOG_PARSE_FAILED``,
``LOG_UNPARSED``, ``LOG_FETCH_CAPPED``, or ``RUN_ID_MISSING`` (a run record
without an id cannot be fetched and is skipped). A whole-line log-fetcher
exception is recorded as one ``LOG_FETCH_FAILED`` warning (and one missing
log), while the fetched jobs stay in the output without parsed test data.

Parse isolation: every fetched/cached log is parsed inside its own try/except.
A parser exception becomes a ``LOG_PARSE_FAILED`` warning naming the job and
run, sets ``degraded=True``, leaves that job's test fields unknown (the raw log
is still marked fetched, so ``log_available: true`` / ``log_parsed: false``),
and never stops the remaining jobs or lines.

Unparsed-log policy: a fetched or cached log for a ``test``, ``perf``, or
``accuracy`` job that parses to no Test Summary, no TIMINGS entries, no failed
files, and no parse warnings is recorded as a ``LOG_UNPARSED`` warning naming
the job id and name, sets ``degraded=True``, and increments
``jobs_detail_coverage.unparsed_logs``; the job keeps its conclusion and Actions
link, its raw log is still marked fetched (``log_available: true``,
``log_parsed: false``), and its test fields stay unknown (``None``), never
``0``. ``multi-node`` jobs are exempt because spec 002 §8.6 allows multi-node
logs without a Test Summary; jobs whose log fetch failed are counted in
``missing_logs`` instead (``log_available: false``), and logs that only yield
parse warnings are not treated as unparsed (``log_parsed: true``). Per-job
parse findings (for example a Test Summary/TIMINGS mismatch warning) are
attached to the job's ``parse_warnings``; they are consistency notes rather than
fetch failures, so they neither add top-level warnings nor set ``degraded``.

Bounded smoke/debug collection: ``max_log_jobs`` (CLI ``--max-log-jobs``) caps
the number of selected job logs per line, preferring the newest runs first (see
:func:`collector.nightly_ci.logs.select_log_jobs`); ``0`` disables log fetching.
Cache hits count toward the cap, so repeated calls select the same jobs and
reuse the cache. When the cap actually skips eligible jobs, the line records a
``LOG_FETCH_CAPPED`` warning naming the cap, eligible and skipped counts, which
sets ``degraded=True``; capped-away jobs keep their conclusions and Actions
links, are not counted in ``missing_logs`` or ``unparsed_logs``, and keep
unknown test fields (``None``, never ``0``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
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
from collector.nightly_ci.logs import LogStore, fetch_logs, select_log_jobs
from collector.nightly_ci.matrix import build_job_status_matrix
from collector.nightly_ci.models import (
    LogFetchResult,
    LogParseResult,
    NormalizedJob,
    RunMeta,
)
from collector.nightly_ci.normalize import filter_excluded_jobs, normalize_jobs
from collector.nightly_ci.source import fetch_line_runs, fetch_run_jobs

_LINE_FETCH_FAILED = "LINE_FETCH_FAILED"
_JOB_FETCH_FAILED = "JOB_FETCH_FAILED"
_LOG_FETCH_FAILED = "LOG_FETCH_FAILED"
_LOG_PARSE_FAILED = "LOG_PARSE_FAILED"
_LOG_UNPARSED = "LOG_UNPARSED"
_LOG_FETCH_CAPPED = "LOG_FETCH_CAPPED"
_RUN_ID_MISSING = "RUN_ID_MISSING"
# Multi-node jobs are deliberately absent: spec 002 §8.6 allows multi-node logs
# without a Test Summary, so an empty multi-node log is not an unparsed warning.
_UNPARSED_LOG_KINDS: frozenset[str] = frozenset({"test", "perf", "accuracy"})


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
    max_log_jobs: int | None = None,
) -> CollectSummary:
    """Collect, parse, aggregate, and export Nightly CI data for one run.

    ``now`` must be a timezone-aware datetime (it is treated as an instant and
    converted to UTC for timestamps). ``backfill_days`` overrides
    ``config.backfill_days`` and ``max_workers`` overrides
    ``config.log_max_workers``; both must be positive integers and are
    validated before any network or filesystem work. ``max_log_jobs`` (smoke/
    debug bound) caps selected job logs per line and must be a non-negative
    integer when given; see the module docstring for its warning and cache
    semantics. The effective config
    exported to the status documents records the backfill actually applied
    (the override or config value, capped at the largest configured window), so
    published ``config.backfill_days`` matches what was fetched. See the module
    docstring for window, failure, cache, unparsed-log, and coverage semantics.
    Published files are written under ``site_dir/api/nightly-ci``; logs are
    cached under ``data_dir/cache/nightly-ci/logs``.

    ``jobs_detail_coverage`` reports: ``with_jobs`` (included runs with at least
    one normalized job), ``completed`` (included runs whose status is
    ``completed``), ``failed_fetches`` (failed line run-list and run job-list
    fetches), ``missing_logs`` (log fetch failures: one per failed job, or one
    for a whole-line log-fetcher exception), ``unparsed_logs`` (fetched/cached
    logs for ``test``/``perf``/``accuracy`` jobs that yielded no summary,
    TIMINGS, failed files, or parse warnings; ``multi-node`` jobs exempt),
    ``logs_fetched``/``logs_cached`` (this run's downloads/cache hits), and
    ``jobs_total`` (normalized jobs across included runs).
    """
    _require_aware("now", now)
    tz = ZoneInfo(config.timezone)
    today_local = local_date(now, tz)
    window_start = window_dates(today_local, max(config.windows))[0]
    backfill = config.backfill_days if backfill_days is None else backfill_days
    workers = config.log_max_workers if max_workers is None else max_workers
    _require_positive_int("backfill_days", backfill)
    _require_positive_int("max_workers", workers)
    if max_log_jobs is not None:
        _require_non_negative_int("max_log_jobs", max_log_jobs)

    since_local = max(
        window_start, today_local - timedelta(days=backfill - 1)
    )
    since_utc = datetime.combine(since_local, time.min, tzinfo=tz).astimezone(UTC)
    until_utc = now
    effective_backfill_days = (today_local - since_local).days + 1
    effective_config = replace(config, backfill_days=effective_backfill_days)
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
    unparsed_logs = 0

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
            normalized = filter_excluded_jobs(normalize_jobs(job_metas, line))
            jobs_by_run[run.run_id] = normalized
            line_jobs.extend(normalized)

        runs_by_id = {run.run_id: run for run in runs}
        eligible_log_jobs: int | None = None
        if max_log_jobs is not None:
            eligible_log_jobs = len(
                select_log_jobs(
                    line_jobs,
                    runs_by_id,
                    now,
                    config.file_level_recent_days,
                    tz,
                )
            )
        log_result = LogFetchResult()
        line_log_failed = False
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
                max_jobs=max_log_jobs,
            )
        except Exception as exc:  # Unexpected line-level log failure.
            line_log_failed = True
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
        if (
            not line_log_failed
            and max_log_jobs is not None
            and eligible_log_jobs is not None
            and eligible_log_jobs > max_log_jobs
        ):
            skipped_log_jobs = eligible_log_jobs - max_log_jobs
            warnings.append(
                _warning(
                    _LOG_FETCH_CAPPED,
                    f"Log fetching was capped at {max_log_jobs} job(s) per line "
                    f"for {line.id!r}: {skipped_log_jobs} of {eligible_log_jobs} "
                    "eligible job logs were not fetched (--max-log-jobs); their "
                    "test counts stay unknown",
                    line.id,
                    generated_at,
                )
            )
        logs_fetched += len(log_result.fetched)
        logs_cached += len(log_result.cached)
        parsed_logs, parse_warnings = _parse_logs(
            log_result.logs,
            jobs=line_jobs,
            line_id=line.id,
            at=generated_at,
        )
        warnings.extend(parse_warnings)
        _attach_parsed_logs(line_jobs, parsed_logs, set(log_result.logs))
        for job in line_jobs:
            if _is_unparsed_log(job, parsed_logs):
                warnings.append(
                    _unparsed_log_warning(job, line.id, generated_at)
                )
                unparsed_logs += 1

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
        "unparsed_logs": unparsed_logs,
        "logs_fetched": logs_fetched,
        "logs_cached": logs_cached,
        "jobs_total": jobs_total,
    }

    export.write_status_files(
        site_dir,
        generated_at,
        effective_config,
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


def _parse_logs(
    logs: Mapping[int, str],
    *,
    jobs: Sequence[NormalizedJob],
    line_id: str,
    at: str,
) -> tuple[dict[int, LogParseResult], list[dict[str, str]]]:
    """Parse each fetched/cached log once, isolating per-job parser failures.

    A parser exception for one job is recorded as a ``LOG_PARSE_FAILED``
    warning (contract-shaped, source ``<line_id>/run/<run_id>``); the job is
    omitted from the returned parse map so its test fields stay unknown while
    the other jobs continue. Returns ``(parsed_logs, warnings)``.
    """
    jobs_by_id = {job.job_id: job for job in jobs if job.job_id is not None}
    parsed_logs: dict[int, LogParseResult] = {}
    warnings: list[dict[str, str]] = []
    for job_id, text in logs.items():
        try:
            parsed_logs[job_id] = parse_log(text)
        except Exception as exc:
            warnings.append(
                _parse_failed_warning(
                    jobs_by_id.get(job_id), job_id, line_id, at, exc
                )
            )
    return parsed_logs, warnings


def _parse_failed_warning(
    job: NormalizedJob | None,
    job_id: int,
    line_id: str,
    at: str,
    exc: Exception,
) -> dict[str, str]:
    """Return the ``LOG_PARSE_FAILED`` warning for ``job_id``."""
    label = f"job {job_id}"
    if job is not None and job.raw_name:
        label = f"{label} ({job.raw_name})"
    source = f"{line_id}/run/{job.run_id}" if job is not None else line_id
    return _warning(
        _LOG_PARSE_FAILED,
        f"Failed to parse log for {label}: {_error_detail(exc)}; "
        "test fields stay unknown",
        source,
        at,
    )


def _attach_parsed_logs(
    jobs: list[NormalizedJob],
    parsed_logs: Mapping[int, LogParseResult],
    fetched_ids: set[int] | frozenset[int] = frozenset(),
) -> None:
    """Attach fetched/parse state and findings to jobs with a fetched/cached log.

    Every job whose id is in ``fetched_ids`` is marked ``log_fetched=True`` even
    when parsing failed or yielded nothing. Jobs with a parse entry get their
    counts/TIMINGS/failed files/warnings attached and ``log_parsed`` set to
    whether any finding was produced. Jobs without a log keep their normalized
    empty parse fields (``None`` counts, empty tuples), so missing logs never
    become zero. ``tests_passed``/``tests_total`` are set only from a parsed
    Test Summary.
    """
    for job in jobs:
        if job.job_id is None:
            continue
        if job.job_id in fetched_ids:
            job.log_fetched = True
        parsed = parsed_logs.get(job.job_id)
        if parsed is None:
            continue
        if parsed.tests_summary is not None:
            job.tests_passed, job.tests_total = parsed.tests_summary
        job.tests = parsed.tests
        job.failed_files = parsed.failed_files
        job.parse_warnings = parsed.warnings
        job.log_parsed = _has_parse_findings(parsed)


def _has_parse_findings(parsed: LogParseResult) -> bool:
    """Return whether a parse result contains at least one structured finding."""
    return (
        parsed.tests_summary is not None
        or bool(parsed.tests)
        or bool(parsed.failed_files)
        or bool(parsed.warnings)
    )


def _is_unparsed_log(
    job: NormalizedJob, parsed_logs: Mapping[int, LogParseResult]
) -> bool:
    """Return whether a fetched/cached log yielded no parseable findings.

    Only ``test``, ``perf``, and ``accuracy`` jobs are checked. ``multi-node``
    jobs are exempt because spec 002 §8.6 allows multi-node logs without a Test
    Summary; other kinds are never selected for logs. A job whose log fetch
    failed has no parsed entry here (it is counted in ``missing_logs``), and a
    log that produced only parse warnings is not treated as unparsed.
    """
    if job.job_id is None or job.kind not in _UNPARSED_LOG_KINDS:
        return False
    parsed = parsed_logs.get(job.job_id)
    if parsed is None:
        return False
    return not _has_parse_findings(parsed)


def _unparsed_log_warning(
    job: NormalizedJob, line_id: str, at: str
) -> dict[str, str]:
    """Return the ``LOG_UNPARSED`` warning for ``job``.

    The message names the job id and raw job name; ``source`` identifies the
    line and run (``<line_id>/run/<run_id>``).
    """
    label = f"job {job.job_id}"
    if job.raw_name:
        label = f"{label} ({job.raw_name})"
    return _warning(
        _LOG_UNPARSED,
        f"Log for {label} produced no Test Summary, TIMINGS, failed files, "
        "or parse warnings",
        f"{line_id}/run/{job.run_id}",
        at,
    )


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


def _require_non_negative_int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer; got {value!r}")
    return value
