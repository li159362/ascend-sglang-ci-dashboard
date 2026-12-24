"""Service + export tests: atomic JSON, publication order, error/degraded paths."""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import pytest

from collector.coverage.export import iso_utc, write_coverage_files, write_json
from collector.coverage.history import HistoryResult
from collector.coverage.service import collect_coverage
from collector.coverage.source import CoverageSourceError
from tests.unit.coverage.helpers import (
    DEFAULT_NOW,
    CommitSpec,
    make_clone,
    npu_reg,  # noqa: F401  (re-exported for readability of fixture files)
    write_coverage_config,
)

UTC = timezone.utc


# --- export ------------------------------------------------------------------


def test_write_json_is_strict_utf8_pretty_lf_and_atomic(tmp_path: Path) -> None:
    target = tmp_path / "api" / "x.json"
    write_json(target, {"message": "昇腾", "value": 1.5})
    raw = target.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" not in raw
    assert raw.endswith(b"}")  # no trailing newline (matches Nightly exporter)
    assert raw.decode("utf-8") == '{\n  "message": "昇腾",\n  "value": 1.5\n}'
    assert json.loads(raw) == {"message": "昇腾", "value": 1.5}
    # No temp files are left behind.
    assert [path.name for path in target.parent.iterdir()] == ["x.json"]

    # Serialization validates before touching the target: NaN keeps old content.
    with pytest.raises(ValueError):
        write_json(target, {"bad": math.nan})
    assert json.loads(target.read_text(encoding="utf-8")) == {"message": "昇腾", "value": 1.5}
    # Non-serializable objects fail before write as well.
    with pytest.raises(TypeError):
        write_json(target, {"bad": object()})
    assert json.loads(target.read_text(encoding="utf-8")) == {"message": "昇腾", "value": 1.5}


def test_write_coverage_files_publishes_history_first_and_removes_stale(tmp_path: Path) -> None:
    config = write_coverage_config(tmp_path, tmp_path / "sglang", days=(2, 3))
    site = tmp_path / "site"
    api = site / "api" / "coverage"
    api.mkdir(parents=True)
    stale_trend = api / "trends-days-3.json"
    stale_recent = api / "recently-added.json"
    stale_trend.write_text("{}", encoding="utf-8")
    stale_recent.write_text("{}", encoding="utf-8")

    trends = {
        2: {"schema_version": "0.1", "days": 2, "dates": []},
        3: None,
    }
    written = write_coverage_files(
        site, config, {"schema_version": "0.1", "marker": "overview"}, trends, None
    )
    assert [path.name for path in written] == ["trends-days-2.json", "overview.json"]
    assert not stale_trend.exists()
    assert not stale_recent.exists()
    assert json.loads((api / "trends-days-2.json").read_text(encoding="utf-8"))["days"] == 2
    assert json.loads((api / "overview.json").read_text(encoding="utf-8"))["marker"] == "overview"
    # Overview is written after history files (it references them).
    overview_mtime = (api / "overview.json").stat().st_mtime_ns
    trend_mtime = (api / "trends-days-2.json").stat().st_mtime_ns
    assert overview_mtime >= trend_mtime


def test_write_coverage_files_removes_configured_windows_missing_from_mapping(
    tmp_path: Path,
) -> None:
    config = write_coverage_config(tmp_path, tmp_path / "sglang", days=(2, 3))
    site = tmp_path / "site"
    api = site / "api" / "coverage"
    api.mkdir(parents=True)
    (api / "trends-days-3.json").write_text("{}", encoding="utf-8")
    write_coverage_files(site, config, {"ok": True}, {}, None)
    assert not (api / "trends-days-2.json").exists()
    assert not (api / "trends-days-3.json").exists()
    assert (api / "overview.json").exists()


def test_iso_utc_normalizes_and_rejects_naive() -> None:
    assert iso_utc(datetime(2026, 12, 24, 4, 0, tzinfo=UTC)) == "2026-12-24T04:00:00Z"
    assert iso_utc("2026-12-24T12:00:00+08:00") == "2026-12-24T04:00:00Z"
    with pytest.raises(ValueError):
        iso_utc(datetime(2026, 12, 24, 4, 0))
    with pytest.raises(ValueError):
        iso_utc("not-a-time")


# --- service -----------------------------------------------------------------


def test_collect_coverage_returns_and_publishes_the_overview(tmp_path: Path) -> None:
    clone = make_clone(tmp_path)
    config_path = tmp_path / "config" / "coverage.yml"
    write_coverage_config(tmp_path, clone)
    site = tmp_path / "site"
    data = tmp_path / "data"
    overview = collect_coverage(object(), str(config_path), site, data, DEFAULT_NOW)

    published = json.loads((site / "api" / "coverage" / "overview.json").read_text(encoding="utf-8"))
    assert overview == published
    assert overview["schema_version"] == "0.1"
    assert overview["generated_at"] == "2026-12-24T04:00:00Z"
    assert overview["timezone"] == "Asia/Shanghai"
    assert overview["source"]["repo"] == "sgl-project/sglang"
    assert overview["source"]["commit"] == overview["source_config"]["source_commit"]
    assert len(overview["source"]["commit"]) == 40
    assert overview["source"]["collected_by"] == "collector-cli"
    assert overview["degraded"] is False
    assert overview["warnings"] == []
    assert overview["summary"]["headline_metric"] == "enabled"
    assert overview["summary"]["headline_unit"] == "files"
    assert overview["summary"]["headline_pct"] == 33.33
    assert overview["source_config"]["multimodal_gen_included"] is True
    assert overview["source_config"]["workflow_matrix_parsing"] is False
    assert overview["source_config"]["parser_version"] == "1.0"
    assert overview["source_config"]["consistency"]["ok"] is True
    assert overview["source_config"]["registered_files_parsed"] == 8
    assert overview["source_config"]["multimodal_gen_files_seen"] == 3
    assert overview["source_config"]["multimodal_gen_unmatched_files"] == 0
    assert overview["source_config"]["parser_errors"] == 0
    assert overview["collection"]["elapsed_seconds"] >= 0
    assert overview["collection"]["history_days"] == [2, 3]
    assert overview["collection"]["history_available"] == {"2": True, "3": True}
    assert overview["collection"]["recently_added_available"] is True
    assert overview["history"]["enabled"] is True
    assert len(overview["caveats"]) >= 3
    assert overview["pending"] == [
        {
            "module": "excluded",
            "status": "pending",
            "reason": "fixture excluded pending",
        },
        {
            "module": "tiers",
            "status": "pending",
            "reason": "fixture NPU tier mapping pending",
        },
        {
            "module": "npu_tiers",
            "status": "pending",
            "reason": "fixture NPU tier mapping pending",
        },
    ]
    assert overview["npu_excluded"] is None
    assert overview["npu_gap"] is None
    assert overview["npu_gap_summary"] is None


def test_collect_coverage_now_handling(tmp_path: Path) -> None:
    clone = make_clone(tmp_path)
    config = write_coverage_config(tmp_path, clone, history_enabled=False)
    site = tmp_path / "site"
    data = tmp_path / "data"
    # ISO string with offset -> UTC Z.
    overview = collect_coverage(None, config, site, data, "2026-12-24T12:00:00+08:00")
    assert overview["generated_at"] == "2026-12-24T04:00:00Z"
    # None -> current UTC time (valid, recent).
    overview = collect_coverage(None, config, site, data, None)
    parsed = datetime.fromisoformat(overview["generated_at"].replace("Z", "+00:00"))
    assert parsed.tzinfo is not None
    assert abs((datetime.now(UTC) - parsed).total_seconds()) < 300
    with pytest.raises(ValueError, match="timezone-aware"):
        collect_coverage(None, config, site, data, datetime(2026, 12, 24, 4, 0))
    with pytest.raises(ValueError, match="ISO 8601"):
        collect_coverage(None, config, site, data, "yesterday")


def test_collect_coverage_missing_clone_fails_before_any_write(tmp_path: Path) -> None:
    config = write_coverage_config(tmp_path, tmp_path / "missing-clone", history_enabled=False)
    site = tmp_path / "site"
    with pytest.raises(CoverageSourceError, match="sglang clone not found"):
        collect_coverage(None, config, site, tmp_path / "data", DEFAULT_NOW)
    assert not (site / "api" / "coverage").exists()


def test_dirty_worktree_warns_and_parses_worktree(tmp_path: Path) -> None:
    clone = make_clone(tmp_path)
    target = clone / "test/registered/npu/test_npu_d.py"
    target.write_text(npu_reg("extra-a-test-npu", disabled="dirty edit"), encoding="utf-8", newline="\n")
    config = write_coverage_config(tmp_path, clone, history_enabled=False)
    site = tmp_path / "site"
    overview = collect_coverage(None, config, site, tmp_path / "data", DEFAULT_NOW)
    assert overview["degraded"] is True
    assert [warning["code"] for warning in overview["warnings"]] == ["SOURCE_DIRTY"]
    # Worktree registration reflects the dirty edit: test_npu_d is disabled now.
    assert overview["summary"]["npu_disabled_files"] == 3
    assert overview["summary"]["npu_enabled_files"] == 5


def test_parse_errors_are_warnings_and_isolated(tmp_path: Path) -> None:
    clone = make_clone(
        tmp_path,
        commits=[
            CommitSpec(
                when=DEFAULT_NOW.replace(hour=2),
                files={
                    "test/registered/npu/test_good.py": npu_reg("extra-a-test-npu"),
                    "test/registered/npu/test_bad.py": (
                        "from sglang.test.ci.ci_register import register_npu_ci\n"
                        "register_npu_ci(est_time='oops', suite='x')\n"
                    ),
                },
            )
        ],
    )
    config = write_coverage_config(tmp_path, clone, history_enabled=False)
    site = tmp_path / "site"
    overview = collect_coverage(None, config, site, tmp_path / "data", DEFAULT_NOW)
    assert overview["degraded"] is True
    codes = [warning["code"] for warning in overview["warnings"]]
    assert codes == ["PARSE_FAILED"]
    assert "test_bad.py" in overview["warnings"][0]["message"]
    assert overview["source_config"]["parser_errors"] == 1
    assert overview["summary"]["npu_enabled_files"] == 1
    assert overview["source_config"]["consistency"]["ok"] is True
    assert (site / "api" / "coverage" / "overview.json").exists()


def test_history_failure_is_degraded_and_removes_stale_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clone = make_clone(tmp_path)
    config = write_coverage_config(tmp_path, clone)
    site = tmp_path / "site"
    data = tmp_path / "data"
    collect_coverage(None, config, site, data, DEFAULT_NOW)
    api = site / "api" / "coverage"
    assert (api / "trends-days-2.json").exists()
    assert (api / "recently-added.json").exists()

    fake = HistoryResult(
        trends={2: None, 3: None},
        recently_added=None,
        meta={"enabled": True, "error": "simulated git failure", "days": [2, 3]},
        warnings=[
            {
                "code": "HISTORY_FAILED",
                "message": "Coverage history backfill failed: simulated git failure",
                "source": "sgl-project/sglang",
                "at": "2026-12-24T04:00:00Z",
            }
        ],
        degraded=True,
    )
    monkeypatch.setattr("collector.coverage.service.collect_history", lambda *a, **k: fake)
    overview = collect_coverage(None, config, site, data, DEFAULT_NOW)
    assert overview["degraded"] is True
    assert [warning["code"] for warning in overview["warnings"]] == ["HISTORY_FAILED"]
    assert overview["history"]["error"] == "simulated git failure"
    assert not (api / "trends-days-2.json").exists()
    assert not (api / "trends-days-3.json").exists()
    assert not (api / "recently-added.json").exists()
    assert overview["collection"]["history_days"] == []
    assert overview["collection"]["history_available"] == {"2": False, "3": False}
    assert overview["collection"]["recently_added_available"] is False
    # The overview itself is still published and non-empty.
    assert overview["summary"]["npu_enabled_files"] == 6
    assert (api / "overview.json").exists()
