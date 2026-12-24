"""History backfill tests: real git walk over a hermetic multi-day fixture clone."""

from __future__ import annotations

import json
import stat
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from collector.coverage.config import load_coverage_config
from collector.coverage.service import collect_coverage
from tests.unit.coverage.helpers import (
    DEFAULT_NOW,
    CommitSpec,
    cuda_reg,
    make_clone,
    npu_reg,
    write_coverage_config,
)

UTC = timezone.utc


def _run(tmp_path: Path, *, clone: Path | None = None, config_kwargs: dict | None = None, now=DEFAULT_NOW, history_days=None):
    clone = clone or make_clone(tmp_path)
    config_kwargs = config_kwargs or {}
    config = write_coverage_config(tmp_path, clone, **config_kwargs)
    site = tmp_path / "site"
    data = tmp_path / "data"
    overview = collect_coverage(None, config, site, data, now, history_days=history_days)
    return clone, config, site, data, overview


def _load(site: Path, name: str):
    return json.loads((site / "api" / "coverage" / name).read_text(encoding="utf-8"))


def _trend_by_date(document):
    return {point["date"]: point for point in document["dates"]}


# --- daily snapshots ---------------------------------------------------------


def test_daily_trends_are_reconstructed_from_git_history(tmp_path: Path) -> None:
    _, _, site, _, overview = _run(tmp_path)
    api = site / "api" / "coverage"
    assert sorted(path.name for path in api.iterdir()) == [
        "overview.json",
        "recently-added.json",
        "trends-days-2.json",
        "trends-days-3.json",
    ]

    trends3 = _load(site, "trends-days-3.json")
    assert trends3["days"] == 3
    assert trends3["coverage"] == {
        "complete": True,
        "covered_from": "2026-12-21",
        "missing_dates": [],
    }
    assert trends3["window"] == {
        "start": "2026-12-21",
        "end": "2026-12-24",
        "timezone": "Asia/Shanghai",
    }
    # Window includes the end date + N days (AMD parity): 31/91 points at 30/90d.
    assert [point["date"] for point in trends3["dates"]] == [
        "2026-12-21",
        "2026-12-22",
        "2026-12-23",
        "2026-12-24",
    ]
    assert [point["date_formatted"] for point in trends3["dates"]] == [
        "2026-12-21",
        "2026-12-22",
        "2026-12-23",
        "2026-12-24",
    ]
    assert trends3["dates"] == trends3["trends"]  # AMD-compatible alias
    by_day = _trend_by_date(trends3)
    # Dec 21: shared file added (CUDA+NPU) -> 1 matched of 4 CUDA enabled = 25.0%.
    assert by_day["2026-12-21"]["npu_enabled_files"] == 4
    assert by_day["2026-12-21"]["cuda_enabled_files"] == 4
    assert by_day["2026-12-21"]["npu_comparable_enabled_files"] == 1
    assert by_day["2026-12-21"]["npu_only_enabled_files"] == 3
    assert by_day["2026-12-21"]["coverage_pct"] == 25.0
    # Dec 22: test_npu_a disabled (-1 NPU) and test_npu_c added (+1 NPU) -> same counts.
    assert by_day["2026-12-22"]["npu_enabled_files"] == 4
    assert by_day["2026-12-22"]["coverage_pct"] == 25.0
    # Dec 23: CUDA-only file removed and a mm_gen NPU file added.
    assert by_day["2026-12-23"]["npu_enabled_files"] == 5
    assert by_day["2026-12-23"]["cuda_enabled_files"] == 3
    assert by_day["2026-12-23"]["coverage_pct"] == 33.33
    # Dec 24: a new nightly NPU file added.
    assert by_day["2026-12-24"]["npu_enabled_files"] == 6
    assert by_day["2026-12-24"]["cuda_enabled_files"] == 3
    assert by_day["2026-12-24"]["coverage_pct"] == 33.33
    # Empty-suite file never enters the headline; full-* and mm_gen stay separate.
    assert by_day["2026-12-24"]["npu_unknown_suite_enabled_files"] == 1
    assert by_day["2026-12-24"]["npu_full_suite_enabled_files"] == 1
    assert by_day["2026-12-24"]["npu_mm_gen_enabled_files"] == 2
    # Registered counts are audit-only fields on the snapshot.
    assert by_day["2026-12-24"]["npu_registered_files"] == 9
    assert by_day["2026-12-24"]["cuda_registered_files"] == 3

    # The last snapshot equals the overview headline (same rules, same commit).
    last = by_day["2026-12-24"]
    summary = overview["summary"]
    assert last["npu_enabled_files"] == summary["npu_enabled_files"] == 6
    assert last["cuda_enabled_files"] == summary["cuda_enabled_files"] == 3
    assert last["npu_comparable_enabled_files"] == 1
    assert last["npu_only_enabled_files"] == 5
    assert last["coverage_pct"] == summary["coverage_pct_enabled"] == 33.33
    assert last["npu_excluded_files"] is None and last["npu_gap_files"] is None

    trends2 = _load(site, "trends-days-2.json")
    assert trends2["days"] == 2
    assert [point["date"] for point in trends2["dates"]] == [
        "2026-12-22",
        "2026-12-23",
        "2026-12-24",
    ]
    assert [point["coverage_pct"] for point in trends2["dates"]] == [25.0, 33.33, 33.33]

    # History metadata is explicit and never claims more coverage than the clone.
    history = overview["history"]
    assert history["enabled"] is True
    assert history["method"] == "git-history"
    assert history["granularity"] == "daily"
    assert history["timezone"] == "Asia/Shanghai"
    assert history["window"] == {
        "start": "2026-12-21",
        "end": "2026-12-24",
        "timezone": "Asia/Shanghai",
    }
    assert history["complete"] is True
    assert history["covered_from"] == "2026-12-21"
    assert history["missing_dates"] == []
    assert history["source_commit"] == overview["source"]["commit"]
    assert history["commits_in_window"] == 4  # Dec 21..24; README-only commit excluded
    assert history["trends"]["3"] == {
        "file": "trends-days-3.json",
        "points": 4,
        "complete": True,
        "covered_from": "2026-12-21",
    }
    assert history["trends"]["2"]["points"] == 3
    assert history["recently_added"]["file"] == "recently-added.json"
    assert history["recently_added"]["items"] == 5
    assert history["recently_added"]["complete"] is True
    # 2 old blobs are needed to undo the Dec 22/23 modifications; local only.
    assert history["blobs"]["needed"] == 2
    assert history["blobs"]["fetched"] == 0
    assert history["blobs"]["unavailable"] == 0
    assert overview["degraded"] is False
    assert overview["warnings"] == []


def test_recently_added_lists_registration_changes_with_impact(tmp_path: Path) -> None:
    _, _, site, _, overview = _run(tmp_path)
    recent = _load(site, "recently-added.json")
    assert recent["days"] == 2
    assert recent["window"] == {
        "start": "2026-12-22",
        "end": "2026-12-24",
        "timezone": "Asia/Shanghai",
    }
    assert recent["coverage"] == {
        "complete": True,
        "covered_from": "2026-12-22",
        "missing_dates": [],
    }
    assert recent["degraded"] is False
    changes = recent["changes"]
    assert len(changes) == 5
    by_path = {item["path"]: item for item in changes if item["status"] != "removed"}
    removed = [item for item in changes if item["status"] == "removed"]
    assert len(removed) == 1
    assert removed[0]["path"] == "test/registered/attention/test_cuda_only.py"

    assert [item["date"] for item in changes] == [
        "2026-12-24",
        "2026-12-23",
        "2026-12-23",
        "2026-12-22",
        "2026-12-22",
    ]
    for item in changes:
        assert len(item["commit"]) == 40
        assert item["author"] == "Coverage Test"
        assert item["pr"] is None and item["pr_url"] is None
        assert item["change_type"] == item["status"]
        assert item["previous_path"] is None
        assert set(item["coverage_impact"]) <= {
            "npu_enabled_files",
            "cuda_enabled_files",
            "npu_enabled_registrations",
            "cuda_enabled_registrations",
        }

    added_d = by_path["test/registered/npu/test_npu_d.py"]
    assert added_d["status"] == "added"
    assert added_d["kind"] == "registered"
    assert added_d["registered_backends"] == ["NPU"]
    assert added_d["platform"] == "npu"
    assert added_d["has_new_registration"] is True
    assert added_d["coverage_impact"] == {
        "npu_enabled_files": 1,
        "npu_enabled_registrations": 1,
    }
    # First parent is recorded so removed files can link to the pre-delete blob.
    assert added_d["parent_sha"] is not None

    modified = by_path["test/registered/npu/test_npu_a.py"]
    assert modified["status"] == "modified"
    assert modified["has_new_registration"] is False
    assert modified["coverage_impact"] == {
        "npu_enabled_files": -1,
        "npu_enabled_registrations": -1,
    }

    added_c = by_path["test/registered/npu/test_npu_c.py"]
    assert added_c["status"] == "added"
    assert added_c["coverage_impact"] == {
        "npu_enabled_files": 1,
        "npu_enabled_registrations": 1,
    }

    removed_cuda = removed[0]
    assert removed_cuda["platform"] == "nvidia"
    assert removed_cuda["registered_backends"] == ["CUDA"]
    assert removed_cuda["coverage_impact"] == {
        "cuda_enabled_files": -1,
        "cuda_enabled_registrations": -1,
    }
    # For a removed file the link target is the parent commit's blob.
    assert removed_cuda["parent_sha"] is not None
    assert removed_cuda["parent_sha"] != removed_cuda["commit"]

    added_mm = by_path["python/sglang/multimodal_gen/test/server/ascend/test_server_2_npu.py"]
    assert added_mm["kind"] == "mm_gen"
    assert added_mm["platform"] == "npu"
    assert added_mm["coverage_impact"] == {
        "npu_enabled_files": 1,
        "npu_enabled_registrations": 1,
    }
    # Non-test changes (README) and registration-neutral edits (mm_gen file
    # content) are not recent-change entries.
    assert all("README" not in item["path"] for item in changes)
    assert overview["history"]["recently_added"]["items"] == 5


# --- cache / disabled / incomplete / missing blobs --------------------------


def test_blob_cache_is_reused_on_the_second_run(tmp_path: Path) -> None:
    clone = make_clone(tmp_path)
    config = write_coverage_config(tmp_path, clone)
    site = tmp_path / "site"
    data = tmp_path / "data"
    first = collect_coverage(None, config, site, data, DEFAULT_NOW)
    cache_path = data / "cache" / "coverage" / "blob-cache-v1.0.json"
    assert cache_path.is_file()
    cached = json.loads(cache_path.read_text(encoding="utf-8"))
    assert cached["parser_version"] == "1.0"
    assert len(cached["blobs"]) == 2
    assert all(entry["error"] is None for entry in cached["blobs"].values())
    assert first["history"]["blobs"]["from_cache"] == 0
    assert first["history"]["blobs"]["parsed"] == 2

    second = collect_coverage(None, config, site, data, DEFAULT_NOW)
    assert second["history"]["blobs"]["from_cache"] == 2
    assert second["history"]["blobs"]["parsed"] == 0
    assert second["history"]["blobs"]["fetched"] == 0
    assert second["history"]["blobs"]["unavailable"] == 0
    assert second["summary"]["npu_enabled_files"] == 6


def test_history_disabled_hides_trends_and_removes_stale_files(tmp_path: Path) -> None:
    clone = make_clone(tmp_path)
    config = write_coverage_config(tmp_path, clone)
    site = tmp_path / "site"
    data = tmp_path / "data"
    collect_coverage(None, config, site, data, DEFAULT_NOW)
    api = site / "api" / "coverage"
    assert (api / "trends-days-2.json").exists()
    assert (api / "recently-added.json").exists()

    disabled = write_coverage_config(tmp_path, clone, history_enabled=False)
    overview = collect_coverage(None, disabled, site, data, DEFAULT_NOW)
    assert not (api / "trends-days-2.json").exists()
    assert not (api / "trends-days-3.json").exists()
    assert not (api / "recently-added.json").exists()
    assert (api / "overview.json").exists()
    assert overview["history"]["enabled"] is False
    assert overview["history"]["reason"] == "history.enabled is false in config/coverage.yml"
    assert overview["degraded"] is False
    assert overview["warnings"] == []
    assert overview["collection"]["history_days"] == []
    assert overview["collection"]["history_available"] == {}
    assert overview["collection"]["recently_added_available"] is False
    assert overview["summary"]["npu_enabled_files"] == 6


def test_incomplete_shallow_history_marks_missing_dates_not_zero(tmp_path: Path) -> None:
    clone = make_clone(tmp_path)
    config = write_coverage_config(tmp_path, clone, days=(5,), recently_added_days=3)
    site = tmp_path / "site"
    overview = collect_coverage(None, config, site, tmp_path / "data", DEFAULT_NOW)
    api = site / "api" / "coverage"
    trends = _load(site, "trends-days-5.json")
    assert trends["coverage"] == {
        "complete": False,
        "covered_from": "2026-12-20",
        "missing_dates": ["2026-12-19"],
    }
    assert [point["date"] for point in trends["dates"]] == [
        "2026-12-20",
        "2026-12-21",
        "2026-12-22",
        "2026-12-23",
        "2026-12-24",
    ]
    # Dec 20 (the earliest available snapshot): shared file not added yet.
    first = trends["dates"][0]
    assert first["npu_enabled_files"] == 3
    assert first["cuda_enabled_files"] == 3
    assert first["coverage_pct"] == 0.0
    # No fabricated 2026-12-19 point, no zero-filled dates before coverage.
    assert all(point["date"] != "2026-12-19" for point in trends["dates"])

    history = overview["history"]
    assert history["complete"] is False
    assert history["covered_from"] == "2026-12-20"
    assert history["missing_dates"] == ["2026-12-19"]
    assert history["trends"]["5"]["complete"] is False
    assert history["trends"]["5"]["points"] == 5
    assert overview["degraded"] is True
    codes = [warning["code"] for warning in overview["warnings"]]
    assert "HISTORY_INCOMPLETE" in codes
    assert "HISTORY_INCOMPLETE" in [warning["code"] for warning in trends["warnings"]]
    assert trends["degraded"] is True

    recent = _load(site, "recently-added.json")
    assert recent["coverage"]["complete"] is True
    assert recent["coverage"]["covered_from"] == "2026-12-21"
    # Dec 21 shared-file add is included; both edge backends are surfaced.
    shared = [item for item in recent["changes"] if item["path"].endswith("test_shared.py")]
    assert len(shared) == 1
    assert shared[0]["status"] == "added"
    assert shared[0]["platform"] == "both"
    assert shared[0]["registered_backends"] == ["CUDA", "NPU"]
    assert shared[0]["coverage_impact"] == {
        "npu_enabled_files": 1,
        "cuda_enabled_files": 1,
        "npu_enabled_registrations": 1,
        "cuda_enabled_registrations": 1,
    }
    assert len(recent["changes"]) == 6
    assert (api / "trends-days-5.json").exists()


def test_missing_historical_blob_is_reported_not_fabricated(tmp_path: Path) -> None:
    clone = make_clone(tmp_path)
    # old blob of test_npu_a before the Dec 22 modification (version at Dec 21).
    old_sha = subprocess.run(
        ["git", "rev-parse", "HEAD~3:test/registered/npu/test_npu_a.py"],
        cwd=clone,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    object_path = clone / ".git" / "objects" / old_sha[:2] / old_sha[2:]
    if not object_path.is_file():
        pytest.skip("fixture object is packed; cannot simulate a missing loose blob")
    object_path.chmod(stat.S_IWRITE)
    object_path.unlink()

    config = write_coverage_config(tmp_path, clone, days=(3,), recently_added_days=2)
    site = tmp_path / "site"
    overview = collect_coverage(None, config, site, tmp_path / "data", DEFAULT_NOW)

    codes = [warning["code"] for warning in overview["warnings"]]
    assert "HISTORY_BLOB_UNAVAILABLE" in codes
    assert overview["degraded"] is True
    assert overview["history"]["blobs"]["unavailable"] == 1
    trends = _load(site, "trends-days-3.json")
    by_day = _trend_by_date(trends)
    # Dec 21 cannot know test_npu_a was enabled (the blob is unavailable), so the
    # snapshot reports 3 NPU enabled files instead of inventing the 4th.
    assert by_day["2026-12-21"]["npu_enabled_files"] == 3
    assert by_day["2026-12-21"]["coverage_pct"] == 25.0
    # Dec 22+ are unaffected (their new state comes from HEAD / newer blobs).
    assert by_day["2026-12-22"]["npu_enabled_files"] == 4
    assert by_day["2026-12-24"]["npu_enabled_files"] == 6
    assert overview["summary"]["npu_enabled_files"] == 6


def test_recent_change_events_capture_pr_number_and_author(tmp_path: Path) -> None:
    clone = make_clone(
        tmp_path,
        commits=[
            CommitSpec(
                when=datetime(2026, 12, 20, 2, 0, tzinfo=UTC),
                files={
                    "test/registered/attention/test_cuda_base.py": cuda_reg(
                        "base-b-test-1-gpu-small"
                    )
                },
                message="[CUDA] base test",
            ),
            CommitSpec(
                when=datetime(2026, 12, 24, 2, 0, tzinfo=UTC),
                files={
                    "test/registered/npu/test_npu_new.py": npu_reg("extra-a-test-npu")
                },
                message="[NPU] add coverage test (#12345)",
            ),
        ],
    )
    config = write_coverage_config(tmp_path, clone, days=(1,), recently_added_days=1)
    site = tmp_path / "site"
    overview = collect_coverage(None, config, site, tmp_path / "data", DEFAULT_NOW)
    recent = _load(site, "recently-added.json")
    assert len(recent["changes"]) == 1
    change = recent["changes"][0]
    assert change["path"] == "test/registered/npu/test_npu_new.py"
    assert change["status"] == "added"
    assert change["pr"] == 12345
    assert change["pr_url"] == "https://github.com/sgl-project/sglang/pull/12345"
    assert change["author"] == "Coverage Test"
    assert change["commit_msg"] == "[NPU] add coverage test (#12345)"
    assert change["commit"] == overview["source"]["commit"]
    trends = _load(site, "trends-days-1.json")
    assert [point["date"] for point in trends["dates"]] == ["2026-12-23", "2026-12-24"]
    assert [point["npu_enabled_files"] for point in trends["dates"]] == [0, 1]
    assert trends["coverage"]["complete"] is True


def test_history_days_override_replaces_configured_trend_windows(tmp_path: Path) -> None:
    _, _, site, _, overview = _run(tmp_path, history_days=2)
    api = site / "api" / "coverage"
    assert (api / "trends-days-2.json").exists()
    assert not (api / "trends-days-3.json").exists()  # stale configured window removed
    assert overview["history"]["trends"].keys() == {"2"}
    assert overview["collection"]["history_days"] == [2]
    assert overview["collection"]["history_available"] == {"2": True}
