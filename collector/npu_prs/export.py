"""JSON document builders and atomic export for NPU PRs.

Published files (``docs/design/02-data-contracts.md`` §5 and §8.2):

* ``<site_dir>/api/npu-prs/merged-trend.json`` — merged NPU PRs for the
  1-year (or overridden) window plus ``by_day``/author/section/repository
  stats, coverage and pending notes;
* ``<site_dir>/api/npu-prs/open.json`` — the current open snapshot;
* ``<site_dir>/api/npu-prs/upstream.json`` — the unfiltered upstream merged
  background line (NQ-11 A), re-bucketed to Asia/Shanghai days.

Every document carries the shared envelope (``schema_version``, UTC
``generated_at`` with ``Z``, ``timezone``, ``source``, ``degraded``,
``warnings``). Warnings have the stable shape ``{code, message, source, at}``
with ``at`` equal to ``generated_at``. A warning always sets ``degraded=true``
on its file; pending rules do **not** set ``degraded`` (they are known pending
business items, surfaced through ``pending`` / ``rules`` / ``sections``).

``write_json`` serializes before touching disk, writes a same-directory temp
file, chmods it 0644 and replaces atomically. ``write_npu_prs_files`` prepares
and serializes every document before writing any file, so a non-serializable
payload never leaves a half-written set behind. Files use UTF-8 without BOM,
``ensure_ascii=False``, indent 2, LF newlines, strict JSON (no NaN/Infinity).

Sections: v1 rules are pending (NQ-13), so ``sections`` is ``[]``,
``rules.sections.status`` is ``pending`` and every PR has ``sections = []``;
``stats.by_section`` is a single ``Uncategorized`` bucket. ``npu_authors`` is
the sorted set of authors observed on included merged PRs (audit/display);
the author inclusion rule itself stays empty because inclusion is
``label:npu`` only.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

from collector.common.timeutil import UTC

from .aggregate import covered_from, coverage_block
from .config import NpuPrsConfig

SCHEMA_VERSION = "0.1"
API_SUBDIR = ("api", "npu-prs")
MERGED_TREND_FILE = "merged-trend.json"
OPEN_FILE = "open.json"
UPSTREAM_FILE = "upstream.json"
WINDOW_DEFINITION = "merged_at date in timezone"
UPSTREAM_METHOD = (
    "daily GitHub Search (repo:... is:pr is:merged merged:YYYY-MM-DD); "
    "merged_at re-bucketed into Asia/Shanghai days"
)

# Published warning codes (stable; page and tests key off them).
WARN_MERGED_BUCKET_FAILED = "NPU_PR_BUCKET_FAILED"
WARN_MERGED_BUCKET_CAP = "NPU_PR_BUCKET_CAP"
WARN_OPEN_FETCH_FAILED = "OPEN_FETCH_FAILED"
WARN_OPEN_CAP = "OPEN_CAP"
WARN_UPSTREAM_DAY_FAILED = "UPSTREAM_DAY_FAILED"
WARN_UPSTREAM_DAY_CAP = "UPSTREAM_DAY_CAP"


def warning(code: str, message: str, source: str, at: str) -> dict[str, str]:
    """Return one contract warning entry."""
    return {"code": code, "message": message, "source": source, "at": at}


def source_block(repo: str) -> dict[str, str]:
    """Return the contract ``source`` block for PR data (``commit`` empty)."""
    return {"repo": repo, "commit": "", "collected_by": "collector-cli"}


def pending_entries(config: NpuPrsConfig) -> list[dict[str, str]]:
    """Return the page/JSON pending notes from config, all marked pending."""
    return [
        {"id": note.id, "status": "pending", "note": note.note}
        for note in config.pending
    ]


def rules_block(config: NpuPrsConfig) -> dict[str, Any]:
    """Return the ``rules`` block; sections stay pending in v1."""
    return {
        "sections": {
            "status": config.sections.status,
            "version": None,
            "pending_reason": config.sections.pending_reason,
        }
    }


def config_block(config: NpuPrsConfig) -> dict[str, Any]:
    """Return the ``config`` block describing effective collection rules."""
    return {
        "repos": [repo.repo for repo in config.enabled_repos],
        "inclusion": {
            "labels": list(config.inclusion.labels),
            "title_regex": list(config.inclusion.title_regex),
            "authors": list(config.inclusion.authors),
            "mode": config.inclusion.mode,
        },
        "sections_version": config.sections.status,
        "window_definition": WINDOW_DEFINITION,
        "timezone": config.timezone,
        "bucket": config.bucket,
        "upstream_enabled": bool(config.upstream.enabled),
    }


def merged_trend_document(
    *,
    generated_at: str,
    config: NpuPrsConfig,
    days: int,
    start: date,
    end: date,
    covered_dates: Sequence[date] | set[date],
    prs: Sequence[Mapping[str, Any]],
    stats: Mapping[str, Any],
    search_coverage: Mapping[str, Any] | None = None,
    role_metadata: Mapping[str, Any] | None = None,
    warnings: Sequence[Mapping[str, Any]] = (),
    degraded: bool | None = None,
) -> dict[str, Any]:
    """Build the ``merged-trend.json`` document.

    ``stats`` comes from :func:`collector.npu_prs.aggregate.aggregate_merged`;
    ``by_day`` keys already contain only covered dates. ``npu_authors`` is
    derived from the merged PRs' authors (sorted). Coverage comes from the
    covered local dates, so a failed bucket is a gap, never a zero.
    """
    repo = config.main_repo.repo
    warnings_list = [dict(entry) for entry in warnings]
    coverage = coverage_block(start, end, covered_dates)
    authors = sorted(
        {
            str(pr.get("author"))
            for pr in prs
            if isinstance(pr.get("author"), str) and str(pr.get("author")).strip()
        },
        key=lambda login: (login.casefold(), login),
    )
    document: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "timezone": config.timezone,
        "source": source_block(repo),
        "degraded": bool(warnings_list) if degraded is None else bool(degraded),
        "warnings": warnings_list,
        "version": 1,
        "days": int(days),
        "base": "main",
        "start": start.isoformat(),
        "end": end.isoformat(),
        "covered_from": covered_from(start, end, covered_dates),
        "coverage": coverage,
        "config": config_block(config),
        "rules": rules_block(config),
        "sections": [],
        "pending": pending_entries(config),
        "npu_prs": [dict(pr) for pr in prs],
        "stats": dict(stats),
        "npu_authors": authors,
    }
    if search_coverage is not None:
        document["search_coverage"] = dict(search_coverage)
    if role_metadata is not None:
        document["role_metadata"] = dict(role_metadata)
    return document


def open_document(
    *,
    generated_at: str,
    config: NpuPrsConfig,
    prs: Sequence[Mapping[str, Any]],
    stats: Mapping[str, Any],
    available: bool,
    coverage: Mapping[str, Any],
    warnings: Sequence[Mapping[str, Any]] = (),
    degraded: bool | None = None,
) -> dict[str, Any]:
    """Build the ``open.json`` snapshot document.

    When collection failed, callers pass ``available=False``, an empty
    ``prs`` list, ``stats.total = None`` and the failure warning; the page then
    shows an unavailable state instead of ``0`` open PRs. Pending notes and
    rules are repeated so the open tab stays self-describing.
    """
    repo = config.main_repo.repo
    warnings_list = [dict(entry) for entry in warnings]
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "timezone": config.timezone,
        "source": source_block(repo),
        "degraded": bool(warnings_list) if degraded is None else bool(degraded),
        "warnings": warnings_list,
        "available": bool(available),
        "repos": [repo],
        "config": config_block(config),
        "rules": rules_block(config),
        "sections": [],
        "pending": pending_entries(config),
        "open_prs": [dict(pr) for pr in prs],
        "stats": dict(stats),
        "coverage": dict(coverage),
    }


def upstream_document(
    *,
    generated_at: str,
    config: NpuPrsConfig,
    repo: str,
    days: int,
    start: date,
    end: date,
    by_day: Mapping[str, int],
    by_day_utc: Mapping[str, int],
    covered_from_date: str | None,
    coverage: Mapping[str, Any],
    search_coverage: Mapping[str, Any],
    warnings: Sequence[Mapping[str, Any]] = (),
    degraded: bool | None = None,
) -> dict[str, Any]:
    """Build the ``upstream.json`` background-line document."""
    warnings_list = [dict(entry) for entry in warnings]
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "timezone": config.timezone,
        "source": source_block(repo),
        "degraded": bool(warnings_list) if degraded is None else bool(degraded),
        "warnings": warnings_list,
        "repo": repo,
        "window": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "days": int(days),
        },
        "by_day": {key: int(value) for key, value in by_day.items()},
        "by_day_utc": {key: int(value) for key, value in by_day_utc.items()},
        "covered_from": covered_from_date,
        "coverage": dict(coverage),
        "search_coverage": dict(search_coverage),
        "method": UPSTREAM_METHOD,
    }


def write_json(path: str | os.PathLike[str], data: Any) -> Path:
    """Atomically write strict pretty JSON to ``path`` (see module docstring)."""
    target = Path(path)
    payload = _dumps(data)
    _write_payload(target, payload)
    return target


def write_npu_prs_files(
    site_dir: str | os.PathLike[str],
    *,
    merged: Mapping[str, Any],
    open_doc: Mapping[str, Any],
    upstream: Mapping[str, Any] | None = None,
) -> list[Path]:
    """Write ``merged-trend.json``, ``open.json`` and optional ``upstream.json``.

    Every payload is serialized before the first file is written; each file is
    then replaced atomically. Returns the written paths in write order.
    """
    api_dir = Path(site_dir).joinpath(*API_SUBDIR)
    items: list[tuple[Path, str]] = [
        (api_dir / MERGED_TREND_FILE, _dumps(merged)),
        (api_dir / OPEN_FILE, _dumps(open_doc)),
    ]
    if upstream is not None:
        items.append((api_dir / UPSTREAM_FILE, _dumps(upstream)))
    written: list[Path] = []
    for path, payload in items:
        _write_payload(path, payload)
        written.append(path)
    return written


def _dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)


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


__all__ = [
    "API_SUBDIR",
    "MERGED_TREND_FILE",
    "OPEN_FILE",
    "SCHEMA_VERSION",
    "UPSTREAM_FILE",
    "UPSTREAM_METHOD",
    "WARN_MERGED_BUCKET_CAP",
    "WARN_MERGED_BUCKET_FAILED",
    "WARN_OPEN_CAP",
    "WARN_OPEN_FETCH_FAILED",
    "WARN_UPSTREAM_DAY_CAP",
    "WARN_UPSTREAM_DAY_FAILED",
    "config_block",
    "merged_trend_document",
    "open_document",
    "pending_entries",
    "rules_block",
    "source_block",
    "upstream_document",
    "warning",
    "write_json",
    "write_npu_prs_files",
]
