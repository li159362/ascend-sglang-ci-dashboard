"""Atomic JSON publishing tests for Day-0."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from collector.day0 import export
from collector.day0.export import status_path, write_json, write_status


def test_write_json_is_pretty_strict_utf8_and_leaves_no_temp_files(tmp_path: Path):
    target = tmp_path / "nested" / "status.json"
    payload = {"name": "模型", "value": None, "ok": True, "n": 1.5}
    result = write_json(target, payload)
    assert result == target
    raw = target.read_bytes()
    assert b"\r\n" not in raw
    assert not raw.endswith(b"\n")
    assert json.loads(raw.decode("utf-8")) == payload
    assert "模型".encode("utf-8") in raw
    assert sorted(path.name for path in target.parent.iterdir()) == ["status.json"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes only")
def test_write_json_sets_0644_mode(tmp_path: Path):
    target = write_json(tmp_path / "status.json", {"a": 1})
    assert stat.S_IMODE(target.stat().st_mode) == 0o644


def test_write_json_chmods_the_temp_file_before_replace(tmp_path: Path, monkeypatch):
    calls: list[tuple[str, int]] = []
    real_chmod = os.chmod

    def spy(path, mode):
        calls.append((str(path), mode))
        return real_chmod(path, mode)

    monkeypatch.setattr(export.os, "chmod", spy)
    target = write_json(tmp_path / "status.json", {"a": 1})
    assert calls
    assert calls[0][1] == 0o644
    assert calls[0][0] != str(target)  # temp file, then os.replace into place
    assert target.is_file()


def test_failed_serialization_keeps_existing_target_and_leaves_no_temp(tmp_path: Path):
    target = write_json(tmp_path / "status.json", {"old": True})
    before = target.read_bytes()
    with pytest.raises(ValueError, match="strict JSON"):
        write_json(target, {"bad": float("nan")})
    assert target.read_bytes() == before
    assert sorted(path.name for path in target.parent.iterdir()) == ["status.json"]


def test_write_status_uses_contract_path(tmp_path: Path):
    document = {"schema_version": "0.1", "available": False}
    published = write_status(tmp_path, document)
    assert published == tmp_path / "api" / "day0" / "status.json"
    assert published == status_path(tmp_path)
    assert json.loads(published.read_text(encoding="utf-8")) == document
