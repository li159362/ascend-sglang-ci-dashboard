"""Publish ``api/day0/status.json`` with the same atomic-write discipline as
Nightly CI.

Serialization happens before any filesystem write, the payload is written to a
temporary file in the destination directory, chmodded to ``0644`` and moved
into place with :func:`os.replace`. A failed serialization or write never
leaves a partial JSON document, and a static server running as another user can
read the published file. Output is strict JSON (no NaN/Infinity), UTF-8, LF
newlines, no trailing newline.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "0.1"


def status_path(site_dir: str | os.PathLike[str]) -> Path:
    """Return the published Day-0 status path for ``site_dir``."""
    return Path(site_dir) / "api" / "day0" / "status.json"


def _dumps(data: Any) -> str:
    try:
        return json.dumps(
            data,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
            sort_keys=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Day-0 status is not strict JSON-serializable: {exc}") from exc


def write_json(path: str | os.PathLike[str], data: Any) -> Path:
    """Atomically write ``data`` as pretty UTF-8 JSON to ``path``.

    The temp file is created in the target directory so :func:`os.replace` is
    atomic on the same filesystem. The target is created only after successful
    serialization. The temp file is removed on any failure.
    """
    target = Path(path)
    payload = _dumps(data)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temp_path, 0o644)
        except OSError:
            # Best effort on platforms where chmod is not meaningful.
            pass
        os.replace(temp_path, target)
    except BaseException:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return target


def write_status(
    site_dir: str | os.PathLike[str], document: dict[str, Any]
) -> Path:
    """Publish the Day-0 ``status.json`` under ``<site_dir>/api/day0``."""
    return write_json(status_path(site_dir), document)


__all__ = [
    "SCHEMA_VERSION",
    "status_path",
    "write_json",
    "write_status",
]
