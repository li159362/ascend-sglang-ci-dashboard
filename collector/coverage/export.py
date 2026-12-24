"""Publication helpers for Coverage JSON files.

``write_json`` mirrors the Nightly CI exporter: serialize first, then write a
same-directory temp file, ``chmod 0644`` and ``os.replace`` so readers never
see a partial payload and a static server running as another user can read it.
Output is strict UTF-8 JSON (no BOM, ``allow_nan=False``, ``indent=2``, LF, no
trailing newline).

``write_coverage_files`` publishes:

* ``<site>/api/coverage/trends-days-<N>.json`` for each configured history day
* ``<site>/api/coverage/recently-added.json``
* ``<site>/api/coverage/overview.json`` (last, so it never references history
  files that were not written)

History files are written before the overview. When a history document is
unavailable (``None``: history disabled/failed/incomplete at the source), its
previous published file is removed instead of left stale, so the page honestly
shows a pending/empty state for that module.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from collector.common.timeutil import UTC
from collector.coverage.config import CoverageConfig


def iso_utc(value: datetime | str) -> str:
    """Normalize an aware datetime or ISO 8601 string to UTC with ``Z``."""
    if isinstance(value, str):
        text = value.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            value = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"not an ISO 8601 timestamp: {value!r}") from exc
    if not isinstance(value, datetime):
        raise TypeError(f"expected datetime or ISO string, got {type(value).__name__}")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def write_json(path: str | os.PathLike[str], data: Any) -> Path:
    """Atomically write ``data`` as pretty strict UTF-8 JSON (0644)."""
    target = Path(path)
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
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
    return target


def write_coverage_files(
    site_dir: str | os.PathLike[str],
    config: CoverageConfig,
    overview: Mapping[str, Any],
    trends: Mapping[int, Mapping[str, Any] | None],
    recently_added: Mapping[str, Any] | None,
) -> list[Path]:
    """Publish overview + history JSON under ``<site_dir>/api/coverage/``.

    ``trends`` maps window days to a trends document (or ``None`` when that
    window was not produced): documents are written, ``None`` entries and stale
    configured windows not present in the mapping are removed. Returns the
    written paths in write order (removed stale targets are not listed).
    """
    api_dir = Path(site_dir) / "api" / "coverage"
    written: list[Path] = []
    for days in sorted(trends):
        target = api_dir / config.output.trends_pattern.format(days=days)
        document = trends[days]
        if document is None:
            _remove_stale(target)
            continue
        write_json(target, document)
        written.append(target)
    # Remove stale files for configured windows that were not produced this run
    # (history disabled/failed, or a --history-days override) so the page never
    # reads an old snapshot as current.
    for days in sorted(set(config.history.days) - set(trends)):
        _remove_stale(api_dir / config.output.trends_pattern.format(days=days))
    recent_target = api_dir / config.output.recently_added
    if recently_added is None:
        _remove_stale(recent_target)
    else:
        write_json(recent_target, recently_added)
        written.append(recent_target)
    overview_target = api_dir / config.output.overview
    write_json(overview_target, overview)
    written.append(overview_target)
    return written


def _remove_stale(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        return
    except OSError:
        # A stale unreadable file must not break collection; the page will
        # still try to load it, so surface the failure to the caller instead.
        raise
