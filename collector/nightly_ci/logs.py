"""Select, fetch, and cache raw GitHub Actions job logs.

Selection covers completed test-like jobs (``test``/``perf``/``accuracy``/
``multi-node``): logs are fetched for jobs whose run belongs to the recent
``recent_days`` local dates and for every failed job (``failure`` or
``timed_out``), regardless of age. Gate, build, merge, config, and other jobs
are never fetched, and neither are skipped or cancelled jobs.

Raw logs are cached on disk by job id; :class:`LogStore` reads and writes them
atomically as exact UTF-8 text. :func:`fetch_logs` downloads cache misses
through a bounded :class:`~concurrent.futures.ThreadPoolExecutor`, catches
per-job exceptions into ``LogFetchResult.errors`` so other jobs continue, and
returns ``logs``/``errors``/``fetched``/``cached`` in the input job order.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from collector.common.github import GitHubClient
from collector.common.timeutil import local_date
from collector.nightly_ci.config import LineConfig
from collector.nightly_ci.models import LogFetchResult, NormalizedJob, RunMeta

_FETCHABLE_KINDS: frozenset[str] = frozenset({"test", "perf", "accuracy", "multi-node"})
_FAILED_CONCLUSIONS: frozenset[str] = frozenset({"failure", "timed_out"})
_SKIPPED_CONCLUSIONS: frozenset[str] = frozenset({"skipped", "cancelled"})
_CACHE_SUFFIX = ".log"


class LogStore:
    """On-disk cache of raw job logs keyed by GitHub job id.

    ``root`` is the cache directory (e.g. ``data/logs``); it is created on the
    first write. Each job maps to ``<root>/<job_id>.log``.
    """

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def path(self, job_id: int) -> Path:
        """Return the cache file path for ``job_id``."""
        return self.root / f"{job_id}{_CACHE_SUFFIX}"

    def read(self, job_id: int) -> str | None:
        """Return the cached text for ``job_id``, or ``None`` when not cached."""
        try:
            with self.path(job_id).open("r", encoding="utf-8", newline="") as handle:
                return handle.read()
        except FileNotFoundError:
            return None

    def write(self, job_id: int, text: str) -> Path:
        """Atomically cache ``text`` for ``job_id`` and return its path."""
        target = self.path(job_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        handle, temp_name = tempfile.mkstemp(
            dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
        )
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
                stream.write(text)
            os.replace(temp_name, target)
        except BaseException:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
        return target


def should_fetch_log(
    job: NormalizedJob,
    run: RunMeta,
    now: datetime,
    recent_days: int,
    tz: ZoneInfo,
) -> bool:
    """Return whether ``job``'s log should be fetched.

    Only completed ``test``/``perf``/``accuracy``/``multi-node`` jobs with a
    job id are eligible. Failed jobs (``failure``/``timed_out``) are always
    fetched; other eligible jobs are fetched when the run's local date falls in
    the ``recent_days`` local dates ending at ``now``'s local date (inclusive).
    The run's local date comes from ``run.created_at``, falling back to
    ``run.run_started_at``; a run with neither date is treated as not recent.
    """
    if job.job_id is None or job.kind not in _FETCHABLE_KINDS:
        return False
    if job.status != "completed":
        return False
    if job.conclusion in _SKIPPED_CONCLUSIONS:
        return False
    if job.conclusion in _FAILED_CONCLUSIONS:
        return True

    run_date = _run_local_date(run, tz)
    if run_date is None:
        return False
    today = local_date(now, tz)
    return today - timedelta(days=recent_days - 1) <= run_date <= today


def fetch_logs(
    client: GitHubClient,
    line: LineConfig,
    jobs: Sequence[NormalizedJob],
    runs_by_id: Mapping[int, RunMeta],
    store: LogStore,
    now: datetime,
    recent_days: int,
    tz: ZoneInfo,
    max_workers: int = 3,
) -> LogFetchResult:
    """Select, fetch, and cache logs for ``jobs``.

    Jobs are selected with :func:`should_fetch_log`; jobs without a job id or
    whose run is missing from ``runs_by_id`` are skipped. Selected jobs are
    deduplicated by job id. Cached logs are read from ``store`` and only cache
    misses are downloaded through ``client.download_job_log(line.repo, job_id)``
    and cached. A per-job exception (cache read, download, or cache write) is
    recorded in ``errors[job_id]`` and does not stop the other jobs. ``logs``,
    ``errors``, ``fetched``, and ``cached`` follow the input job order, so the
    result is deterministic even when downloads finish out of order.
    """
    selected = _select_jobs(jobs, runs_by_id, now, recent_days, tz)
    if not selected:
        return LogFetchResult()

    def process(job_id: int) -> tuple[int, str, str]:
        try:
            text = store.read(job_id)
            if text is not None:
                return job_id, "cached", text
            text = client.download_job_log(line.repo, job_id)
            store.write(job_id, text)
            return job_id, "fetched", text
        except Exception as exc:  # A per-job failure must not stop the other jobs.
            return job_id, "error", _error_message(exc)

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        outcomes = list(executor.map(process, selected))

    logs: dict[int, str] = {}
    errors: dict[int, str] = {}
    fetched: list[int] = []
    cached: list[int] = []
    for job_id, status, payload in outcomes:
        if status == "error":
            errors[job_id] = payload
        else:
            logs[job_id] = payload
            if status == "cached":
                cached.append(job_id)
            else:
                fetched.append(job_id)
    return LogFetchResult(logs=logs, errors=errors, fetched=fetched, cached=cached)


def _select_jobs(
    jobs: Sequence[NormalizedJob],
    runs_by_id: Mapping[int, RunMeta],
    now: datetime,
    recent_days: int,
    tz: ZoneInfo,
) -> list[int]:
    """Return selected job ids in input order, deduplicated and skippable-free."""
    selected: list[int] = []
    seen: set[int] = set()
    for job in jobs:
        if job.job_id is None or job.job_id in seen:
            continue
        seen.add(job.job_id)
        run = runs_by_id.get(job.run_id)
        if run is not None and should_fetch_log(job, run, now, recent_days, tz):
            selected.append(job.job_id)
    return selected


def _run_local_date(run: RunMeta, tz: ZoneInfo) -> date | None:
    """Return the local date a run belongs to, or ``None`` without timestamps."""
    timestamp = run.created_at or run.run_started_at
    if timestamp is None:
        return None
    return local_date(timestamp, tz)


def _error_message(exc: Exception) -> str:
    message = str(exc).strip()
    if message:
        return f"{type(exc).__name__}: {message}"
    return type(exc).__name__
