"""Unit tests for NPU PRs export builders and atomic JSON writes."""

from __future__ import annotations

import json
import os
import stat
from datetime import date
from pathlib import Path

import pytest

from collector.npu_prs import export
from collector.npu_prs.config import load_config

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG = load_config(REPO_ROOT / "config" / "npu_prs.yml")
GENERATED_AT = "2026-12-24T13:00:00Z"


# --- builders ---------------------------------------------------------------


def test_warning_and_source_blocks_match_contract_shape() -> None:
    entry = export.warning("UPSTREAM_DAY_FAILED", "day failed", "upstream", GENERATED_AT)
    assert list(entry) == ["code", "message", "source", "at"]
    assert entry == {
        "code": "UPSTREAM_DAY_FAILED",
        "message": "day failed",
        "source": "upstream",
        "at": GENERATED_AT,
    }
    assert export.source_block("sgl-project/sglang") == {
        "repo": "sgl-project/sglang",
        "commit": "",
        "collected_by": "collector-cli",
    }


def test_pending_and_rules_blocks_keep_sections_pending() -> None:
    pending = export.pending_entries(CONFIG)
    assert [entry["id"] for entry in pending] == ["repo_scope", "sections", "run_ci_npu_extra"]
    assert all(entry["status"] == "pending" for entry in pending)
    rules = export.rules_block(CONFIG)
    assert rules == {
        "sections": {
            "status": "pending",
            "version": None,
            "pending_reason": CONFIG.sections.pending_reason,
        }
    }
    config = export.config_block(CONFIG)
    assert config["repos"] == ["sgl-project/sglang"]
    assert config["sections_version"] == "pending"
    assert config["inclusion"] == {
        "labels": ["npu"],
        "title_regex": [],
        "authors": [],
        "mode": "label",
    }
    assert config["window_definition"] == "merged_at date in timezone"
    assert config["upstream_enabled"] is True


def test_merged_trend_document_builds_contract_keys_and_coverage() -> None:
    start, end = date(2026, 12, 21), date(2026, 12, 24)
    covered = {date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 24)}  # Dec 23 gap
    prs = [
        {
            "number": 2,
            "repo": "sgl-project/sglang",
            "author": "bob",
            "merged_at": "2026-12-22T01:00:00Z",
            "state": "merged",
            "sections": [],
        },
        {
            "number": 1,
            "repo": "sgl-project/sglang",
            "author": "alice",
            "merged_at": "2026-12-21T01:00:00Z",
            "state": "merged",
            "sections": [],
        },
    ]
    stats = {
        "by_day": {"2026-12-21": 1, "2026-12-22": 1, "2026-12-24": 0},
        "by_author": [
            {"login": "alice", "count": 1},
            {"login": "bob", "count": 1},
        ],
        "by_section": [{"id": "uncategorized", "label": "Uncategorized", "count": 2}],
        "by_repo": {"sgl-project/sglang": 2},
        "total": 2,
        "contributors": 2,
        "covered_days": 3,
    }
    doc = export.merged_trend_document(
        generated_at=GENERATED_AT,
        config=CONFIG,
        days=4,
        start=start,
        end=end,
        covered_dates=covered,
        prs=prs,
        stats=stats,
        search_coverage={"bucket": "month", "buckets": [], "failed_buckets": []},
    )
    assert doc["schema_version"] == "0.1"
    assert doc["generated_at"] == GENERATED_AT
    assert doc["timezone"] == "Asia/Shanghai"
    assert doc["source"]["repo"] == "sgl-project/sglang"
    assert doc["source"]["commit"] == ""
    assert doc["degraded"] is False
    assert doc["warnings"] == []
    assert doc["version"] == 1
    assert doc["days"] == 4
    assert doc["base"] == "main"
    assert doc["start"] == "2026-12-21"
    assert doc["end"] == "2026-12-24"
    assert doc["covered_from"] == "2026-12-21"
    assert doc["coverage"] == {
        "complete": False,
        "gap_dates": ["2026-12-23"],
        "covered_days": 3,
        "total_days": 4,
    }
    assert doc["config"]["sections_version"] == "pending"
    assert doc["rules"]["sections"]["status"] == "pending"
    assert doc["sections"] == []
    assert [entry["id"] for entry in doc["pending"]] == [
        "repo_scope",
        "sections",
        "run_ci_npu_extra",
    ]
    assert doc["npu_prs"] == prs
    assert doc["stats"] == stats
    assert doc["npu_authors"] == ["alice", "bob"]
    assert doc["search_coverage"] == {"bucket": "month", "buckets": [], "failed_buckets": []}


def test_merged_trend_document_marks_degraded_when_warnings_present() -> None:
    entry = export.warning(
        export.WARN_MERGED_BUCKET_FAILED, "bucket failed", "merged-trend", GENERATED_AT
    )
    doc = export.merged_trend_document(
        generated_at=GENERATED_AT,
        config=CONFIG,
        days=1,
        start=date(2026, 12, 24),
        end=date(2026, 12, 24),
        covered_dates=set(),
        prs=[],
        stats={"by_day": {}, "by_author": [], "by_section": [], "by_repo": {}},
        warnings=[entry],
    )
    assert doc["degraded"] is True
    assert doc["warnings"] == [entry]
    assert doc["coverage"] == {
        "complete": False,
        "gap_dates": ["2026-12-24"],
        "covered_days": 0,
        "total_days": 1,
    }
    assert doc["covered_from"] is None
    assert doc["npu_authors"] == []


def test_open_document_unavailable_state_uses_null_total() -> None:
    entry = export.warning(
        export.WARN_OPEN_FETCH_FAILED, "open failed", "open", GENERATED_AT
    )
    doc = export.open_document(
        generated_at=GENERATED_AT,
        config=CONFIG,
        prs=[],
        stats={"total": None, "by_author": [], "by_section": [], "by_repo": {}},
        available=False,
        coverage={"complete": False, "expected_total": None, "fetched_total": 0, "normalized_total": 0},
        warnings=[entry],
    )
    assert doc["available"] is False
    assert doc["stats"]["total"] is None
    assert doc["degraded"] is True
    assert doc["open_prs"] == []
    assert doc["repos"] == ["sgl-project/sglang"]
    assert doc["rules"]["sections"]["status"] == "pending"
    assert doc["sections"] == []
    assert doc["pending"][0]["status"] == "pending"


def test_upstream_document_shape() -> None:
    doc = export.upstream_document(
        generated_at=GENERATED_AT,
        config=CONFIG,
        repo="sgl-project/sglang",
        days=4,
        start=date(2026, 12, 21),
        end=date(2026, 12, 24),
        by_day={"2026-12-21": 2, "2026-12-24": 1},
        by_day_utc={"2026-12-21": 3, "2026-12-24": 2},
        covered_from_date="2026-12-21",
        coverage={"complete": False, "gap_dates": ["2026-12-22", "2026-12-23"], "covered_days": 2, "total_days": 4},
        search_coverage={"from": "2026-12-20", "to": "2026-12-24", "covered_days": 4, "total_days": 5, "failed_days": ["2026-12-22"]},
    )
    assert doc["repo"] == "sgl-project/sglang"
    assert doc["window"] == {"start": "2026-12-21", "end": "2026-12-24", "days": 4}
    assert doc["by_day"] == {"2026-12-21": 2, "2026-12-24": 1}
    assert doc["by_day_utc"] == {"2026-12-21": 3, "2026-12-24": 2}
    assert doc["covered_from"] == "2026-12-21"
    assert doc["coverage"]["gap_dates"] == ["2026-12-22", "2026-12-23"]
    assert doc["search_coverage"]["failed_days"] == ["2026-12-22"]
    assert "Asia/Shanghai" in doc["method"]
    assert doc["degraded"] is False


# --- atomic writes ----------------------------------------------------------


def test_write_json_serializes_strict_pretty_json_and_chmods_0644(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[Path, int]] = []
    real_chmod = os.chmod

    def spy(path, mode):
        calls.append((Path(path), mode))
        return real_chmod(path, mode)

    monkeypatch.setattr(export.os, "chmod", spy)
    target = tmp_path / "api" / "npu-prs" / "merged-trend.json"
    payload = {"b": 1, "a": "中文", "nested": {"list": [1, 2, 3]}}
    result = export.write_json(target, payload)
    assert result == target
    raw = target.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" not in raw
    assert "中文".encode("utf-8") in raw
    assert raw.decode("utf-8") == json.dumps(payload, ensure_ascii=False, indent=2)
    assert json.loads(raw.decode("utf-8")) == payload
    assert calls, "os.chmod must be called on the temp file before replace"
    assert calls[0][1] == 0o644
    assert calls[0][0].parent == target.parent
    assert calls[0][0] != target
    # No temp files left behind; target replaced atomically.
    assert [path.name for path in target.parent.iterdir()] == ["merged-trend.json"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes only")
def test_write_json_publishes_readable_mode_on_posix(tmp_path: Path) -> None:
    target = tmp_path / "x.json"
    export.write_json(target, {"ok": True})
    assert stat.S_IMODE(target.stat().st_mode) == 0o644


def test_write_json_rejects_non_finite_values_without_touching_existing_file(
    tmp_path: Path,
) -> None:
    target = tmp_path / "x.json"
    target.write_text("old snapshot", encoding="utf-8")
    with pytest.raises(ValueError):
        export.write_json(target, {"bad": float("nan")})
    assert target.read_text(encoding="utf-8") == "old snapshot"
    assert [path.name for path in tmp_path.iterdir()] == ["x.json"]


def test_write_npu_prs_files_serializes_everything_before_writing(tmp_path: Path) -> None:
    api_dir = tmp_path / "api" / "npu-prs"
    api_dir.mkdir(parents=True)
    existing = api_dir / "merged-trend.json"
    existing.write_text("old merged", encoding="utf-8")
    with pytest.raises(ValueError):
        export.write_npu_prs_files(
            tmp_path,
            merged={"ok": True},
            open_doc={"ok": True},
            upstream={"bad": float("inf")},
        )
    # Nothing was written or replaced because serialization failed first.
    assert existing.read_text(encoding="utf-8") == "old merged"
    assert sorted(path.name for path in api_dir.iterdir()) == ["merged-trend.json"]


def test_write_npu_prs_files_writes_three_files_and_upstream_is_optional(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    modes: list[int] = []
    real_chmod = os.chmod
    monkeypatch.setattr(export.os, "chmod", lambda path, mode: (modes.append(mode), real_chmod(path, mode))[1])

    paths = export.write_npu_prs_files(
        tmp_path,
        merged={"doc": "merged"},
        open_doc={"doc": "open"},
        upstream={"doc": "upstream"},
    )
    assert [path.name for path in paths] == [
        "merged-trend.json",
        "open.json",
        "upstream.json",
    ]
    assert all(path.parent == tmp_path / "api" / "npu-prs" for path in paths)
    assert [json.loads(path.read_text(encoding="utf-8")) for path in paths] == [
        {"doc": "merged"},
        {"doc": "open"},
        {"doc": "upstream"},
    ]
    assert modes and set(modes) == {0o644}

    only_two = export.write_npu_prs_files(
        tmp_path, merged={"doc": "merged2"}, open_doc={"doc": "open2"}, upstream=None
    )
    assert [path.name for path in only_two] == ["merged-trend.json", "open.json"]
    assert json.loads((tmp_path / "api" / "npu-prs" / "merged-trend.json").read_text(encoding="utf-8")) == {
        "doc": "merged2"
    }
