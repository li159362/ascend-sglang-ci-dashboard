"""Atomic JSON export for the Docker Images page.

Published files (``docs/design/02-data-contracts.md`` §9):

* ``<site_dir>/api/docker-images/status.json`` — 14-day nightly availability
  grid, recent workflow runs, signals and provenance;
* ``<site_dir>/api/docker-images/releases.json`` — release tags per release and
  their availability on ``lmsysorg/sglang-npu``;
* ``<site_dir>/api/docker-images/cann.json`` — CANN stable/pre-release rows,
  CI track and latest/CI-lag facts.

All files use the shared envelope (``schema_version``, UTC ``generated_at``,
``timezone``, ``source``, ``degraded``, ``warnings``), are UTF-8 without BOM,
pretty JSON with LF newlines, and are written atomically (temp file + chmod
0644 + ``os.replace``). Every payload is serialized before the first write so
a non-serializable value cannot leave a half-written set.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "0.1"
API_SUBDIR = ("api", "docker-images")
STATUS_FILE = "status.json"
RELEASES_FILE = "releases.json"
CANN_FILE = "cann.json"

# Stable warning codes (page/tests key off them).
WARN_RUNS_FETCH_FAILED = "RUNS_FETCH_FAILED"
WARN_JOBS_FETCH_FAILED = "JOBS_FETCH_FAILED"
WARN_WORKFLOW_SNAPSHOT_FAILED = "WORKFLOW_SNAPSHOT_FAILED"
WARN_WORKFLOW_MATRIX_MISMATCH = "WORKFLOW_MATRIX_MISMATCH"
WARN_DOCKERHUB_FETCH_FAILED = "DOCKERHUB_FETCH_FAILED"
WARN_RELEASES_FETCH_FAILED = "RELEASES_FETCH_FAILED"
WARN_RELEASE_WORKFLOW_FALLBACK = "RELEASE_WORKFLOW_FALLBACK"
WARN_CANN_FETCH_FAILED = "CANN_FETCH_FAILED"
WARN_CANN_SOURCE_FAILED = "CANN_SOURCE_FAILED"
WARN_CANN_RELEASE_LIST_UNAVAILABLE = "CANN_RELEASE_LIST_UNAVAILABLE"
WARN_SNAPSHOT_WRITE_FAILED = "SNAPSHOT_WRITE_FAILED"


def warning(code: str, message: str, source: str, at: str) -> dict[str, str]:
    """Return one contract warning entry."""
    return {"code": code, "message": message, "source": source, "at": at}


def source_block(repo: str) -> dict[str, str]:
    """Return the contract ``source`` block (no single sglang commit)."""
    return {"repo": repo, "commit": "", "collected_by": "collector-cli"}


def write_json(path: str | os.PathLike[str], data: Any) -> Path:
    """Atomically write strict pretty JSON to ``path``."""
    target = Path(path)
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    _write_payload(target, payload)
    return target


def write_docker_images_files(
    site_dir: str | os.PathLike[str],
    *,
    status: Mapping[str, Any],
    releases: Mapping[str, Any],
    cann: Mapping[str, Any],
) -> list[Path]:
    """Write ``status.json``, ``releases.json`` and ``cann.json`` atomically."""
    api_dir = Path(site_dir).joinpath(*API_SUBDIR)
    items = [
        (api_dir / STATUS_FILE, json.dumps(status, ensure_ascii=False, indent=2, allow_nan=False) + "\n"),
        (api_dir / RELEASES_FILE, json.dumps(releases, ensure_ascii=False, indent=2, allow_nan=False) + "\n"),
        (api_dir / CANN_FILE, json.dumps(cann, ensure_ascii=False, indent=2, allow_nan=False) + "\n"),
    ]
    written: list[Path] = []
    for path, payload in items:
        _write_payload(path, payload)
        written.append(path)
    return written


def _write_payload(target: Path, payload: str) -> None:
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


def write_cache_json(path: str | os.PathLike[str], data: Any) -> bool:
    """Atomically write a cache/snapshot JSON file; return False on OSError."""
    target = Path(path)
    try:
        payload = json.dumps(data, ensure_ascii=False, indent=1, allow_nan=False)
        _write_payload(target, payload)
        return True
    except (OSError, TypeError, ValueError):
        return False
