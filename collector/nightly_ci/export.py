"""Status/run-detail JSON documents and atomic JSON writes for Nightly CI.

The module turns the in-memory pipeline output into the published files from
``docs/design/02-data-contracts.md`` section 1 and section 3:

* :func:`workflow_meta` builds one ``WorkflowMeta`` entry (line id keyed by the
  caller): label/vendor/kind/repo, full ``.github/workflows/...`` path and
  Actions URL, resolved ``expected_slots`` (cron/tz/grace), observed-only job
  expectations, events, ``expected=true`` and ``enabled``.
* :func:`status_document` wraps health, matrix, coverage and the effective
  config in the contract envelope (``schema_version``, UTC ``generated_at``,
  timezone, fixed source, ``degraded``, ``warnings``, ``days``).
* :func:`run_detail_document` writes per-run job detail: normalized job fields
  plus ``tests_summary``, ``tests`` (TIMINGS), ``failed_files``,
  ``parse_warnings``, ``tests_source``, ``log_available`` (raw log
  fetched/cached, or parse artifacts present) and ``log_parsed`` (at least one
  structured finding). Excluded failure-analysis/recommendation jobs are
  omitted even for direct callers. Build/merge jobs never expose test counts,
  summary, TIMINGS or tests source; ``tests`` is ``null`` for them. The run's
  ``head_sha`` is included on the document (never ``headline_sha``).
* :func:`write_json` serializes first, then atomically replaces the target via a
  temporary file in the same directory. It writes UTF-8 without BOM,
  ``ensure_ascii=False``, ``indent=2``, LF newlines, and rejects non-finite
  floats (``allow_nan=False``) so published files are strict JSON. The temp
  file is chmodded to ``0644`` before the replace so a static server running as
  another user can read published JSON.
* :func:`write_status_files` publishes ``site/api/nightly-ci/status-days-
  <days>.json`` for every window in ``config.windows`` and
  ``site/api/nightly-ci/runs/<run_id>.json`` for each supplied run detail. Run
  files are written before status files so a new status snapshot never points
  at a missing run file. Run details are accepted as a mapping keyed by run id
  (primary form, e.g. from the service) or as an iterable of documents carrying
  ``run_id``; keys and document ids must agree, and files are written in
  ascending run id order. Only configured windows are published, and missing
  health/matrix data for a configured window raises before any file is written.

Pure builders do not mutate their inputs and return plain JSON-serializable
data. ``generated_at`` accepts an aware datetime or an ISO 8601 string and is
normalized to UTC with a ``Z`` suffix; naive timestamps are rejected. Job
timestamps use the same UTC ``Z`` format. ``tests_summary`` is derived from
``tests_passed``/``tests_total`` when both are present; its ``raw`` field is
``null`` because the parser models retain only the counts, not the raw line.
``log_available`` is true when the service fetched/cached a raw log
(``job.log_fetched``) or when the serialized parse artifacts prove a log was
parsed (direct callers that build jobs without the flag); a fetched-but-empty
or unparsed log is therefore ``log_available: true`` with ``log_parsed: false``,
while a never-fetched job (or a build job, whose log is never fetched) reports
both ``false``. A build job's suppressed test artifacts never count as log
availability. Non-finite numeric values (for example a ``NaN`` TIMINGS elapsed) are
serialized as ``null`` so run detail stays strict JSON; a non-finite precomputed
duration falls back to the timestamps before becoming ``null``. ``workflow_meta``
accepts ``config`` for interface symmetry; every field currently comes from the
line, whose slots already carry resolved grace.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from collector.common.timeutil import UTC
from collector.nightly_ci.aggregate import BUILD_JOB_KINDS
from collector.nightly_ci.config import LineConfig, NightlyConfig
from collector.nightly_ci.models import (
    FailedFile,
    NormalizedJob,
    RunMeta,
    TestFileResult,
)
from collector.nightly_ci.normalize import duration_minutes, is_excluded_job

_SCHEMA_VERSION = "0.1"
_SOURCE = {
    "repo": "sgl-project/sglang",
    "commit": "",
    "collected_by": "collector-cli",
}
_EVENTS = {
    "scheduled": ["schedule"],
    "manual": ["workflow_dispatch"],
    "excluded": ["pull_request"],
}
_CONFIG_EVENTS = ["schedule"]
_JOB_EXPECTATIONS_MODE = "observed_only"


def workflow_meta(line: LineConfig, config: NightlyConfig) -> dict[str, Any]:
    """Return the contract ``WorkflowMeta`` dict for ``line``.

    ``workflow_file`` is exported as the full repository path
    ``.github/workflows/<line.workflow_file>`` (the config stores the bare
    filename), while ``html_url`` uses the workflow basename. ``expected_slots``
    lists resolved ``{cron, tz, grace_minutes}`` slots, ``job_expectations`` is
    observed-only with the configured conditional jobs, and ``events`` maps the
    scheduled/manual/excluded event names. ``expected`` is always ``true`` for a
    configured line; ``enabled`` mirrors ``line.enabled``. ``config`` is accepted
    for interface symmetry and is not currently read.
    """
    workflow_path = f".github/workflows/{line.workflow_file}"
    basename = PurePosixPath(line.workflow_file).name
    return {
        "label": line.label,
        "vendor": line.vendor,
        "kind": line.kind,
        "repo": line.repo,
        "workflow_file": workflow_path,
        "html_url": (
            f"https://github.com/{line.repo}/actions/workflows/{basename}"
        ),
        "expected_slots": [
            {
                "cron": slot.cron,
                "tz": slot.tz,
                "grace_minutes": slot.grace_minutes,
            }
            for slot in line.expected_slots
        ],
        "job_expectations": {
            "mode": _JOB_EXPECTATIONS_MODE,
            "conditional_jobs": list(line.conditional_jobs),
        },
        "expected": True,
        "events": {
            "scheduled": list(_EVENTS["scheduled"]),
            "manual": list(_EVENTS["manual"]),
            "excluded": list(_EVENTS["excluded"]),
        },
        "enabled": bool(line.enabled),
    }


def run_detail_document(
    run: RunMeta,
    jobs: Iterable[NormalizedJob],
    generated_at: datetime | str,
) -> dict[str, Any]:
    """Return the contract section 3.3 run detail document for ``run``.

    Jobs are serialized in input order, except excluded failure-analysis/
    recommendation jobs (see
    :func:`collector.nightly_ci.normalize.is_excluded_job`), which are omitted
    even for direct callers. The document carries ``run_id``, ``run_attempt``,
    ``workflow_id`` (the line id), ``head_sha``, ``jobs`` and a (currently
    empty) ``warnings`` list. Each job includes normalized identity and status
    fields (``id`` is the GitHub job id, ``run_id``/``line_id`` the job's run
    and line), plus parse artifacts. See :func:`_job_detail` for the build/merge
    and ``log_available``/``log_parsed`` rules.
    """
    serialized_jobs = [
        _job_detail(job) for job in jobs if not is_excluded_job(job.raw_name)
    ]
    return {
        "schema_version": _SCHEMA_VERSION,
        "generated_at": _iso_timestamp(generated_at, "generated_at"),
        "run_id": run.run_id,
        "run_attempt": run.run_attempt,
        "workflow_id": run.line_id,
        "head_sha": run.head_sha,
        "jobs": serialized_jobs,
        "warnings": [],
    }


def status_document(
    days: int,
    generated_at: datetime | str,
    config: NightlyConfig,
    workflows: Mapping[str, Mapping[str, Any]],
    health: Mapping[str, Any],
    matrix: Mapping[str, Any],
    coverage: Mapping[str, Any],
    warnings: Sequence[Mapping[str, Any]],
    degraded: bool,
) -> dict[str, Any]:
    """Return the contract section 3.2 window status document.

    ``workflows`` maps line id to :func:`workflow_meta` output and its
    top-level mapping is copied; ``health`` is the Task 9
    ``{"summary": ..., "daily": ...}`` block, ``matrix`` the Task 10 matrix and
    ``coverage`` the ``jobs_detail_coverage`` block. ``warnings`` is copied to a
    list and ``degraded`` is coerced to a JSON boolean. ``config`` records the
    effective windows, backfill/file-level settings, log concurrency and counted
    events. ``days`` must be a positive integer.
    """
    _require_days(days)
    return {
        "schema_version": _SCHEMA_VERSION,
        "generated_at": _iso_timestamp(generated_at, "generated_at"),
        "timezone": config.timezone,
        "source": dict(_SOURCE),
        "degraded": bool(degraded),
        "warnings": list(warnings),
        "days": days,
        "workflows": dict(workflows),
        "health": dict(health),
        "job_status_matrix": dict(matrix),
        "jobs_detail_coverage": dict(coverage),
        "config": {
            "windows": list(config.windows),
            "backfill_days": config.backfill_days,
            "file_level_recent_days": config.file_level_recent_days,
            "log_max_workers": config.log_max_workers,
            "events": list(_CONFIG_EVENTS),
        },
    }


def write_json(path: str | os.PathLike[str], data: Any) -> Path:
    """Atomically write ``data`` as pretty UTF-8 JSON to ``path``.

    Serialization happens before anything on disk is touched, so a
    non-serializable value (including ``NaN``/``Infinity``) leaves an existing
    target and even its parent directory untouched. The payload is written to a
    temporary file in the target directory, flushed and closed, chmodded to
    ``0644``, then moved into place with :func:`os.replace`; a failed write or
    replace removes the temp file and propagates the error. The mode makes
    published JSON readable by a static server running under another user.
    Output uses ``ensure_ascii=False``, ``indent=2``, LF newlines and no trailing
    newline. Returns the target path.
    """
    target = Path(path)
    payload = _dumps(data)
    _write_payload(target, payload)
    return target


def write_status_files(
    site_dir: str | os.PathLike[str],
    generated_at: datetime | str,
    config: NightlyConfig,
    health_by_window: Mapping[int, Mapping[str, Any]],
    matrix_by_window: Mapping[int, Mapping[str, Any]],
    run_details: Mapping[int, Mapping[str, Any]] | Iterable[Mapping[str, Any]],
    coverage: Mapping[str, Any],
    warnings: Sequence[Mapping[str, Any]],
    degraded: bool,
) -> list[Path]:
    """Publish status and run-detail files under ``<site_dir>/api/nightly-ci``.

    ``health_by_window`` and ``matrix_by_window`` are keyed by integer window
    days; every window in ``config.windows`` is written as
    ``status-days-<days>.json`` using :func:`workflow_meta` for every configured
    line (in config order). ``run_details`` is either a mapping
    ``{run_id: document}`` (the primary form) or an iterable of documents that
    carry ``run_id``; each is validated and written to ``runs/<run_id>.json`` in
    ascending run id order. Missing health/matrix data for a configured window,
    or an inconsistent/duplicate run detail, raises before anything is written.
    Run files are published before status files. Returns the written paths in
    write order (run files ascending, then status files in window order).
    """
    site_root = Path(site_dir)
    api_dir = site_root / "api" / "nightly-ci"
    runs_dir = api_dir / "runs"
    workflows = {line.id: workflow_meta(line, config) for line in config.lines}
    run_items = _run_items(run_details)

    status_items: list[tuple[Path, dict[str, Any]]] = []
    for days in config.windows:
        if days not in health_by_window:
            raise KeyError(f"missing health for window {days}")
        if days not in matrix_by_window:
            raise KeyError(f"missing matrix for window {days}")
        status_items.append(
            (
                api_dir / f"status-days-{days}.json",
                status_document(
                    days,
                    generated_at,
                    config,
                    workflows,
                    health_by_window[days],
                    matrix_by_window[days],
                    coverage,
                    warnings,
                    degraded,
                ),
            )
        )

    written: list[Path] = []
    for run_id, doc in run_items:
        path = runs_dir / f"{run_id}.json"
        write_json(path, doc)
        written.append(path)
    for path, doc in status_items:
        write_json(path, doc)
        written.append(path)
    return written


# --- job detail builders ----------------------------------------------------


def _job_detail(job: NormalizedJob) -> dict[str, Any]:
    """Return one contract run-detail job dict.

    ``id`` is the GitHub job id; ``name`` is the raw job name. Timestamps use
    UTC ``Z`` strings and ``duration_minutes`` falls back to
    ``started_at``/``completed_at`` when the precomputed value is missing.

    Build/merge jobs (``BUILD_JOB_KINDS``) always suppress test artifacts:
    ``tests_passed``, ``tests_total``, ``tests_summary``, ``tests`` and
    ``tests_source`` are ``null`` (``tests`` is ``null``, not ``[]``), regardless
    of values attached to the model. ``failed_files`` and ``parse_warnings`` are
    serialized as provided (real build jobs carry neither because their logs are
    never fetched).

    ``log_available`` is true when the service fetched or cached the raw log
    (``job.log_fetched``) or when artifacts serialized in this document prove a
    log was parsed (counts/summary, non-empty TIMINGS, failed files, or parse
    warnings). ``log_parsed`` is true when parsing produced at least one finding
    (``job.log_parsed`` or serialized artifacts). A fetched log that yielded
    nothing is therefore available but unparsed; a never-fetched job reports
    both ``false``. Build-job test artifacts are suppressed before this check,
    so they never imply a fetched log.
    """
    is_build = job.kind in BUILD_JOB_KINDS
    failed_files = [_failed_file_entry(failed) for failed in job.failed_files]
    parse_warnings = list(job.parse_warnings)
    if is_build:
        tests_passed = None
        tests_total = None
        tests_summary = None
        tests = None
        tests_source = None
    else:
        tests_passed = job.tests_passed
        tests_total = job.tests_total
        tests_summary = _tests_summary(tests_passed, tests_total)
        tests = [_test_entry(test) for test in job.tests]
        tests_source = "timings" if tests else None

    has_artifacts = bool(
        tests
        or tests_summary is not None
        or tests_passed is not None
        or tests_total is not None
        or failed_files
        or parse_warnings
    )
    log_available = bool(job.log_fetched or has_artifacts)
    log_parsed = bool(job.log_parsed or has_artifacts)
    duration = _finite_or_none(job.duration_minutes)
    if duration is None:
        duration = _finite_or_none(
            duration_minutes(job.started_at, job.completed_at)
        )

    return {
        "id": job.job_id,
        "run_id": job.run_id,
        "line_id": job.line_id,
        "name": job.raw_name,
        "suite": job.suite,
        "partition": job.partition,
        "case": job.case,
        "kind": job.kind,
        "hardware": job.hardware,
        "conditional": bool(job.conditional),
        "status": job.status,
        "conclusion": job.conclusion,
        "created_at": _iso_optional(job.created_at, "job.created_at"),
        "started_at": _iso_optional(job.started_at, "job.started_at"),
        "completed_at": _iso_optional(job.completed_at, "job.completed_at"),
        "duration_minutes": duration,
        "labels": list(job.labels),
        "runner_name": job.runner_name,
        "html_url": job.html_url,
        "log_url": None,
        "tests_passed": tests_passed,
        "tests_total": tests_total,
        "tests_summary": tests_summary,
        "tests": tests,
        "tests_source": tests_source,
        "failed_files": failed_files,
        "parse_warnings": parse_warnings,
        "log_available": log_available,
        "log_parsed": log_parsed,
    }


def _test_entry(test: TestFileResult) -> dict[str, Any]:
    return {
        "file": test.file,
        "passed": test.passed,
        "elapsed": _finite_or_none(test.elapsed),
    }


def _failed_file_entry(failed: FailedFile) -> dict[str, Any]:
    return {
        "file": failed.file,
        "exit_code": failed.exit_code,
        "timeout_seconds": failed.timeout_seconds,
    }


def _tests_summary(passed: int | None, total: int | None) -> dict[str, Any] | None:
    """Return ``{passed, total, raw}`` when both counts are known, else ``None``.

    ``raw`` is always ``None``: the parser models keep counts only, so no raw
    summary text is fabricated.
    """
    if passed is None or total is None:
        return None
    return {"passed": passed, "total": total, "raw": None}


# --- run detail validation --------------------------------------------------


def _run_items(
    run_details: Mapping[int, Mapping[str, Any]] | Iterable[Mapping[str, Any]],
) -> list[tuple[int, Mapping[str, Any]]]:
    """Validate ``run_details`` and return ``(run_id, document)`` ascending.

    Mapping form: the key and ``document["run_id"]`` must both be integer run
    ids and must agree. Iterable form: every document must carry an integer
    ``run_id`` and ids must be unique. Non-mapping documents raise ``TypeError``;
    id problems raise ``ValueError``.
    """
    items: list[tuple[int, Mapping[str, Any]]] = []
    if isinstance(run_details, Mapping):
        for key, doc in run_details.items():
            if not isinstance(doc, Mapping):
                raise TypeError(
                    f"run_details[{key!r}] must be a mapping document; "
                    f"got {type(doc).__name__}"
                )
            run_id = _require_run_id(key, "run_details key")
            if "run_id" not in doc or doc["run_id"] is None:
                raise ValueError(
                    f"run_details[{key!r}] must include an integer 'run_id' field"
                )
            doc_run_id = _require_run_id(
                doc["run_id"], f"run_details[{key!r}]['run_id']"
            )
            if doc_run_id != run_id:
                raise ValueError(
                    f"run_details[{key!r}] document has run_id {doc_run_id}; "
                    "mapping key and document run_id must match"
                )
            items.append((run_id, doc))
    else:
        seen: set[int] = set()
        for index, doc in enumerate(run_details):
            if not isinstance(doc, Mapping):
                raise TypeError(
                    f"run_details[{index}] must be a mapping document; "
                    f"got {type(doc).__name__}"
                )
            if "run_id" not in doc or doc["run_id"] is None:
                raise ValueError(
                    f"run_details[{index}] must include an integer 'run_id' field"
                )
            run_id = _require_run_id(doc["run_id"], f"run_details[{index}]['run_id']")
            if run_id in seen:
                raise ValueError(f"duplicate run_id {run_id} in run_details")
            seen.add(run_id)
            items.append((run_id, doc))
    items.sort(key=lambda item: item[0])
    return items


def _require_run_id(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{where} must be an integer run id; got {value!r}")
    return value


# --- serialization and time helpers -----------------------------------------


def _finite_or_none(value: float | None) -> float | None:
    """Return ``value`` unless it is a non-finite float (not valid JSON)."""
    if value is None:
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _dumps(data: Any) -> str:
    """Serialize ``data`` as strict, pretty, UTF-8-preserving JSON text."""
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)


def _write_payload(target: Path, payload: str) -> None:
    """Write ``payload`` to ``target`` via a same-directory temp file + replace."""
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
        os.chmod(temp_name, 0o644)
        os.replace(temp_name, target)
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _require_days(days: int) -> None:
    if isinstance(days, bool) or not isinstance(days, int) or days <= 0:
        raise ValueError(f"days must be a positive integer; got {days!r}")


def _iso_timestamp(value: datetime | str, name: str) -> str:
    """Normalize an aware datetime or ISO 8601 string to UTC with ``Z``."""
    original = value
    if isinstance(value, str):
        text = value.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            value = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(
                f"{name} must be an ISO 8601 timestamp; got {original!r}"
            ) from exc
    if not isinstance(value, datetime):
        raise TypeError(
            f"{name} must be a timezone-aware datetime or ISO 8601 string; "
            f"got {original!r}"
        )
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware; got {original!r}")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _iso_optional(value: datetime | None, name: str) -> str | None:
    if value is None:
        return None
    return _iso_timestamp(value, name)
