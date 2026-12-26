"""Pure job-name normalization for the Nightly CI collector.

GitHub Actions exposes jobs with nested reusable-workflow prefixes, matrix
partitions, and multi-node argument lists.  This module turns those raw names
into stable identities (``suite`` / ``partition`` / ``case``) plus ``kind``,
``hardware``, and ``conditional`` flags for later aggregation.  It performs no
I/O and does not mutate the input models.
"""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Sequence
from datetime import datetime

from collector.nightly_ci.config import LineConfig
from collector.nightly_ci.models import JobMeta, NormalizedJob

_MATRIX_KINDS: frozenset[str] = frozenset(
    {"test", "perf", "accuracy", "multi-node", "build", "merge"}
)
_TEST_LIKE_KINDS: frozenset[str] = frozenset({"test", "perf", "accuracy", "multi-node"})
_TEST_TOKENS: frozenset[str] = frozenset({"test", "tests", "pytest", "unittest"})
# First tokens of known non-test helper jobs that would otherwise look like
# test jobs (``recommend-tests-from-coverage``) or failure analysis.
_OTHER_FIRST_TOKENS: frozenset[str] = frozenset({"recommend", "analyze"})
# Excluded job families (spec 002 section 2/12, FR-NC-17 no-AI): failure
# analysis and test-recommendation jobs never enter run detail, daily counts,
# log selection, or the matrix. Patterns are matched case-insensitively against
# a whitespace-normalized, hyphen/underscore-to-space job name.
_EXCLUDED_JOB_PATTERNS: tuple[str, ...] = (
    "analyze failure report",
    "cross reference failures with recommendations",
    "recommend tests from coverage",
)
_PARTITION_RE = re.compile(r"\((\d+)\)\s*$")
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_HARDWARE_RE = re.compile(r"(?<![0-9a-z])(a3|a5|950)(?![0-9a-z])", re.IGNORECASE)
_UNKNOWN_SUITE = "unknown"


def normalize_jobs(jobs: Sequence[JobMeta], line: LineConfig) -> list[NormalizedJob]:
    """Normalize ``jobs`` for ``line``, preserving input order."""
    return [normalize_job(job, line) for job in jobs]


def normalize_job(job: JobMeta, line: LineConfig) -> NormalizedJob:
    """Normalize one GitHub Actions job into a :class:`NormalizedJob`.

    All ``JobMeta`` identity/status fields are copied, ``duration_minutes`` is
    derived from ``started_at``/``completed_at``, and parse fields keep their
    default empty values for Task 6/7 to fill in.  ``line_id`` comes from the
    job and falls back to ``line.id`` if the job has no line identity.
    """
    raw_name = job.name
    suite, partition, case, is_multi_node, base_name = _parse_identity(raw_name)
    kind = _classify_kind(suite, is_multi_node=is_multi_node)
    hardware = _detect_hardware(suite, job.labels, kind)
    if (
        hardware is None
        and kind == "multi-node"
        and line.multi_node_hardware is not None
    ):
        # Multi-node jobs run on a CPU controller; when the workflow/image is
        # known (e.g. image_a3), the line config attributes them explicitly.
        hardware = line.multi_node_hardware
    conditional = _is_conditional(
        line,
        suite=suite,
        base_name=base_name,
        raw_name=raw_name,
    )

    return NormalizedJob(
        line_id=job.line_id or line.id,
        run_id=job.run_id,
        job_id=job.job_id,
        raw_name=raw_name,
        suite=suite,
        partition=partition,
        case=case,
        kind=kind,
        hardware=hardware,
        conditional=conditional,
        status=job.status,
        conclusion=job.conclusion,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        labels=job.labels,
        runner_name=job.runner_name,
        html_url=job.html_url,
        duration_minutes=duration_minutes(job.started_at, job.completed_at),
    )


def is_excluded_job(raw_name: str | None) -> bool:
    """Return whether a job belongs to an excluded failure-analysis/AI family.

    Matches the real excluded job names case-insensitively after normalizing
    hyphens/underscores and whitespace: ``Analyze failure report``,
    ``cross-reference failures with recommendations``, and
    ``Recommend tests from coverage`` / ``recommend-tests-from-coverage``.
    Gate, build, config, and ordinary test jobs are never matched. Excluded
    jobs are filtered out before aggregation, matrix, log selection, and export
    by :func:`filter_excluded_jobs`.
    """
    if not raw_name:
        return False
    normalized = " ".join(
        raw_name.lower().replace("-", " ").replace("_", " ").split()
    )
    return any(pattern in normalized for pattern in _EXCLUDED_JOB_PATTERNS)


def filter_excluded_jobs(jobs: Sequence[NormalizedJob]) -> list[NormalizedJob]:
    """Return ``jobs`` without excluded failure-analysis/recommendation jobs."""
    return [job for job in jobs if not is_excluded_job(job.raw_name)]


def is_matrix_kind(kind: str) -> bool:
    """Return whether ``kind`` is a Job Status Matrix row kind.

    Test-line rows are ``test``/``perf``/``accuracy``/``multi-node`` and
    build-line rows are ``build``/``merge``.  Gate, config, other, and unknown
    kinds never become matrix rows.
    """
    return kind in _MATRIX_KINDS


def duration_minutes(
    started_at: datetime | None, completed_at: datetime | None
) -> float | None:
    """Return job duration in minutes rounded to two decimals, or ``None``.

    ``None`` is returned when either timestamp is missing or when
    ``completed_at`` precedes ``started_at`` (an unusable interval).
    """
    if started_at is None or completed_at is None:
        return None
    elapsed_seconds = (completed_at - started_at).total_seconds()
    if elapsed_seconds < 0:
        return None
    return round(elapsed_seconds / 60, 2)


def _parse_identity(
    raw_name: str | None,
) -> tuple[str, int | None, str | None, bool, str]:
    """Parse ``(suite, partition, case, is_multi_node, base_name)`` from a name."""
    stripped = raw_name.strip() if raw_name is not None else ""
    if not stripped:
        return _UNKNOWN_SUITE, None, None, False, ""

    base_name, partition = _split_partition(stripped)
    multi_node = _multi_node_identity(base_name, partition)
    if multi_node is not None:
        return multi_node

    suite = base_name.rsplit("/", 1)[-1].strip()
    if not suite:
        suite = base_name.strip() or _UNKNOWN_SUITE
    return suite, partition, None, suite.lower().startswith("multi-node"), base_name


def _multi_node_identity(
    base_name: str, partition: int | None
) -> tuple[str, int | None, str | None, bool, str] | None:
    """Handle ``multi-node* (<case>, ...)`` names; ``None`` for other names."""
    split = _split_trailing_args(base_name)
    if split is None:
        return None
    prefix, args = split
    prefix_tail = prefix.rsplit("/", 1)[-1].strip()
    if not prefix_tail.lower().startswith("multi-node"):
        return None
    return prefix_tail, partition, _first_arg(args), True, base_name


def _split_partition(name: str) -> tuple[str, int | None]:
    """Strip a trailing ``(n)`` matrix partition from ``name``."""
    match = _PARTITION_RE.search(name)
    if match is None:
        return name, None
    return name[: match.start()].rstrip(), int(match.group(1))


def _split_trailing_args(name: str) -> tuple[str, str] | None:
    """Split ``prefix (args)`` at the first ``" ("``; ``None`` when absent."""
    index = name.find(" (")
    if index < 0:
        return None
    return name[:index].strip(), name[index + 2 :]


def _first_arg(args: str) -> str | None:
    """Return the first comma-separated matrix argument, respecting parens."""
    text = args[:-1] if args.endswith(")") else args
    depth = 0
    end = len(text)
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            if depth > 0:
                depth -= 1
        elif char == "," and depth == 0:
            end = index
            break
    candidate = text[:end].strip()
    return candidate or None


def _classify_kind(suite: str, *, is_multi_node: bool) -> str:
    """Classify a normalized suite name into a contract kind.

    Precedence matters: multi-node first (``multi-node-poc-accuracy-*`` is not
    ``accuracy``), then non-matrix job families (``pr-test-npu / pr-gate`` is
    not ``test``), then accuracy/perf before generic test names
    (``nightly-acc-test-*`` / ``nightly-perf-test-*``).
    """
    if is_multi_node:
        return "multi-node"

    tokens = _TOKEN_RE.findall(suite.lower())
    first = tokens[0] if tokens else ""

    if "config" in tokens or first == "setup":
        return "config"
    if "gate" in tokens or first == "check" or "finish" in tokens:
        return "gate"
    if first == "build":
        return "build"
    if first == "merge":
        return "merge"
    if first in _OTHER_FIRST_TOKENS:
        return "other"
    if "accuracy" in tokens or "acc" in tokens:
        return "accuracy"
    if "performance" in tokens or "perf" in tokens:
        return "perf"
    if any(token in _TEST_TOKENS for token in tokens):
        return "test"
    return "other"


def _detect_hardware(suite: str, labels: tuple[str, ...], kind: str) -> str | None:
    """Infer ``a3``/``a5``/``950``, preferring the job name over runner labels.

    Test-like jobs (including multi-node cases, whose suite does not embed the
    hardware) fall back to runner labels, e.g. ``linux-aarch64-a3-16-``.  For
    build/merge jobs the hardware is the target image architecture from the
    job name; for gate/config/other jobs runner hardware is not meaningful.
    """
    match = _HARDWARE_RE.search(suite)
    if match is not None:
        return match.group(1).lower()
    if kind in _TEST_LIKE_KINDS:
        match = _HARDWARE_RE.search(" ".join(labels))
        if match is not None:
            return match.group(1).lower()
    return None


def _is_conditional(
    line: LineConfig,
    *,
    suite: str,
    base_name: str,
    raw_name: str | None,
) -> bool:
    """Match ``line.conditional_jobs`` fnmatch patterns against job names.

    Patterns are compared case-insensitively against the normalized suite, the
    partition-stripped full job name, and the raw job name, so both suite-level
    patterns (``multi-node-poc-accuracy-odd-day``) and full-name patterns
    (``pr-test-npu / *``) work.
    """
    patterns = [pattern.strip().lower() for pattern in line.conditional_jobs]
    patterns = [pattern for pattern in patterns if pattern]
    if not patterns:
        return False

    candidates = {suite.lower(), base_name.strip().lower()}
    if raw_name is not None:
        candidates.add(raw_name.strip().lower())
    candidates.discard("")

    return any(
        fnmatch.fnmatchcase(candidate, pattern)
        for candidate in candidates
        for pattern in patterns
    )
