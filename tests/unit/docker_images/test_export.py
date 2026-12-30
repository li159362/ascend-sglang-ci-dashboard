"""Atomic export tests for the Docker Images collector."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from collector.docker_images import export


def test_write_json_is_atomic_pretty_and_0644(tmp_path: Path) -> None:
    target = tmp_path / "api" / "docker-images" / "status.json"
    export.write_json(target, {"a": 1, "text": "café"})
    text = target.read_text(encoding="utf-8")
    assert text.startswith('{\n  "a": 1,')
    assert text.endswith("}\n")
    assert json.loads(text) == {"a": 1, "text": "café"}
    if os.name == "posix":
        assert stat.S_IMODE(target.stat().st_mode) == 0o644
    assert [path.name for path in target.parent.iterdir()] == ["status.json"]
    assert not text.startswith("\ufeff")


def test_write_json_rejects_nan(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        export.write_json(tmp_path / "x.json", {"x": float("nan")})
    assert not (tmp_path / "x.json").exists()


def test_write_docker_images_files_preserves_other_api(tmp_path: Path) -> None:
    site = tmp_path / "site"
    other = site / "api" / "coverage" / "overview.json"
    other.parent.mkdir(parents=True)
    other.write_text('{"keep": true}\n', encoding="utf-8")
    files = export.write_docker_images_files(
        site,
        status={"status": True},
        releases={"releases": True},
        cann={"cann": True},
    )
    assert [path.name for path in files] == ["status.json", "releases.json", "cann.json"]
    assert all(path.is_file() for path in files)
    assert json.loads(other.read_text(encoding="utf-8")) == {"keep": True}
    assert json.loads((site / "api" / "docker-images" / "status.json").read_text(encoding="utf-8")) == {"status": True}
    if os.name == "posix":
        assert all(stat.S_IMODE(path.stat().st_mode) == 0o644 for path in files)


def test_write_cache_json_returns_boolean(tmp_path: Path) -> None:
    target = tmp_path / "cache" / "snapshot.json"
    assert export.write_cache_json(target, {"ok": True}) is True
    assert json.loads(target.read_text(encoding="utf-8")) == {"ok": True}
    # A non-serializable payload is reported as False, not raised.
    assert export.write_cache_json(target, {"bad": object()}) is False


def test_warning_and_source_blocks() -> None:
    warning = export.warning("CODE", "message", "source", "2026-12-30T09:40:00Z")
    assert warning == {
        "code": "CODE",
        "message": "message",
        "source": "source",
        "at": "2026-12-30T09:40:00Z",
    }
    assert export.source_block("sgl-project/sglang") == {
        "repo": "sgl-project/sglang",
        "commit": "",
        "collected_by": "collector-cli",
    }
    assert export.SCHEMA_VERSION == "0.1"
    assert export.API_SUBDIR == ("api", "docker-images")
