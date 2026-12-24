"""Data models shared by the Nightly CI collector stages.

Task 4 owns every dataclass later stages consume: source records from GitHub
Actions, normalized jobs, and log parse/fetch results. Models are frozen where
reasonable; :class:`NormalizedJob` is mutable so later stages can attach the
parsed test results to it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class RunMeta:
    """A workflow run selected from GitHub Actions (only ``schedule`` runs)."""

    line_id: str
    run_id: int | None
    run_number: int | None = None
    workflow_file: str = ""
    status: str | None = None
    conclusion: str | None = None
    event: str | None = None
    created_at: datetime | None = None
    run_started_at: datetime | None = None
    updated_at: datetime | None = None
    html_url: str | None = None
    head_sha: str | None = None
    display_title: str | None = None
    run_attempt: int | None = None


@dataclass(frozen=True)
class JobMeta:
    """A job (including reusable-workflow jobs) from a run's latest attempt."""

    line_id: str
    run_id: int
    job_id: int | None
    name: str | None = None
    status: str | None = None
    conclusion: str | None = None
    created_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    labels: tuple[str, ...] = ()
    runner_name: str | None = None
    html_url: str | None = None


@dataclass(frozen=True)
class TestFileResult:
    """One TIMINGS entry: a test file, whether it passed, and its elapsed time."""

    # Keep pytest from collecting this dataclass as a test class by its name.
    __test__ = False

    file: str
    passed: bool
    elapsed: float | None


@dataclass(frozen=True)
class FailedFile:
    """A failed or timed-out test file reported in a job log."""

    file: str
    exit_code: int | None = None
    timeout_seconds: int | None = None


@dataclass(frozen=True)
class LogParseResult:
    """Structured findings parsed from one job log."""

    tests_summary: tuple[int, int] | None = None
    tests: tuple[TestFileResult, ...] = ()
    failed_files: tuple[FailedFile, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class LogFetchResult:
    """Result of selecting, fetching, and caching job logs for one line.

    ``fetched`` and ``cached`` are lists because Task 7's interface uses
    ``list[int]``; ``logs``/``errors`` are keyed by job id.
    """

    logs: dict[int, str] = field(default_factory=dict)
    errors: dict[int, str] = field(default_factory=dict)
    fetched: list[int] = field(default_factory=list)
    cached: list[int] = field(default_factory=list)


@dataclass
class NormalizedJob:
    """A job with normalized suite/partition/kind metadata and parse results.

    Mutable: later stages attach log parse results to the trailing fields.
    """

    line_id: str = ""
    run_id: int = 0
    job_id: int | None = None
    raw_name: str | None = None
    suite: str = ""
    partition: int | None = None
    case: str | None = None
    kind: str = "other"
    hardware: str | None = None
    conditional: bool = False
    status: str | None = None
    conclusion: str | None = None
    created_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    labels: tuple[str, ...] = ()
    runner_name: str | None = None
    html_url: str | None = None
    duration_minutes: float | None = None
    tests_passed: int | None = None
    tests_total: int | None = None
    tests: tuple[TestFileResult, ...] = ()
    failed_files: tuple[FailedFile, ...] = ()
    parse_warnings: tuple[str, ...] = ()
    # Explicit raw-log provenance set by the collection service. ``log_fetched``
    # is true when a raw log was downloaded or read from cache, even if parsing
    # yielded nothing; ``log_parsed`` is true only when parsing produced at least
    # one structured finding (Test Summary, TIMINGS, failed files, or parse
    # warnings). The published JSON calls the former ``log_available``.
    log_fetched: bool = False
    log_parsed: bool = False
