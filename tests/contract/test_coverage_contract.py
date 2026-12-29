"""Contract tests for the published Coverage JSON files (docs §2 + §8.1).

These assert the field names, enums, formula and pending-state semantics the
page and downstream consumers rely on. They run against a hermetic fixture clone
so they are fast and deterministic.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from collector.coverage.service import collect_coverage
from tests.unit.coverage.helpers import (
    DEFAULT_NOW,
    excluded_rules_config,
    make_clone,
    write_coverage_config,
)

UTC = timezone.utc
ISO_Z = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")

SUMMARY_INT_FIELDS = (
    "npu_registered_files",
    "npu_registered_registrations",
    "npu_enabled_files",
    "npu_enabled_registrations",
    "npu_disabled_files",
    "npu_disabled_registrations",
    "cuda_registered_files",
    "cuda_registered_registrations",
    "cuda_enabled_files",
    "cuda_enabled_registrations",
    "cuda_disabled_files",
    "cuda_disabled_registrations",
    "comparable_cuda_files",
    "comparable_cuda_registrations",
    "npu_comparable_enabled_files",
    "npu_comparable_enabled_registrations",
    "npu_only_enabled_files",
    "npu_only_enabled_registrations",
    "cuda_unmatched_enabled_files",
)
SUMMARY_NULL_WHEN_PENDING = (
    "npu_excluded_files",
    "npu_excluded_registrations",
    "npu_gap_files",
    "npu_gap_registrations",
)
TEST_STATUS = {"per-commit", "nightly", "disabled"}
SUITE_TYPES = {"nightly", "per-commit"}
TIERS = ("core", "extra", "kernel", "unknown")
PLATFORMS = {"npu", "nvidia", "both", "shared"}
CHANGE_STATUS = {"added", "removed", "modified"}
KINDS = {"registered", "mm_gen"}
IMPACT_KEYS = {
    "npu_enabled_files",
    "cuda_enabled_files",
    "npu_enabled_registrations",
    "cuda_enabled_registrations",
}


def _collect(tmp_path: Path, **config_kwargs):
    clone = make_clone(tmp_path)
    config = write_coverage_config(tmp_path, clone, **config_kwargs)
    site = tmp_path / "site"
    overview = collect_coverage(None, config, site, tmp_path / "data", DEFAULT_NOW)
    return overview, site


def _json(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    assert "NaN" not in text and "Infinity" not in text
    return json.loads(text)


def _assert_envelope(document: dict[str, Any], *, commit: str | None) -> None:
    assert document["schema_version"] == "0.1"
    assert ISO_Z.match(document["generated_at"]), document["generated_at"]
    assert document["timezone"] == "Asia/Shanghai"
    source = document["source"]
    assert set(source) == {"repo", "commit", "collected_by"}
    assert source["repo"] == "sgl-project/sglang"
    assert source["collected_by"] == "collector-cli"
    if commit is not None:
        assert source["commit"] == commit
        assert SHA_RE.match(commit)
    assert isinstance(document["degraded"], bool)
    assert isinstance(document["warnings"], list)
    for warning in document["warnings"]:
        assert set(warning) == {"code", "message", "source", "at"}
        assert isinstance(warning["code"], str) and warning["code"]
        assert isinstance(warning["message"], str) and warning["message"]
        assert ISO_Z.match(warning["at"])


# --- overview.json -----------------------------------------------------------


def test_overview_contract_with_pending_rules(tmp_path: Path) -> None:
    overview, site = _collect(tmp_path)
    api = site / "api" / "coverage"
    published = _json(api / "overview.json")
    assert overview == published

    commit = published["source"]["commit"]
    _assert_envelope(published, commit=commit)
    required = {
        "source_config",
        "rules",
        "summary",
        "backend_summary",
        "folder_summary",
        "tiers",
        "tests_by_folder",
        "tests_by_suite",
        "disabled_tests",
        "npu_excluded",
        "npu_gap",
        "npu_gap_summary",
        "npu_only",
        "special_items",
        "history",
        "pending",
        "caveats",
        "collection",
    }
    assert required <= set(published)

    # source_config audit fields
    sc = published["source_config"]
    assert sc["multimodal_gen_included"] is True
    assert sc["workflow_matrix_parsing"] is False
    assert sc["full_suite_label"] == "manual"
    assert sc["empty_suite_handling"] == "unknown"
    assert sc["parser_version"] == "1.0"
    assert sc["source_commit"] == commit
    assert sc["summary_source"] == "recomputed_from_registrations"
    assert sc["consistency"]["ok"] is True
    assert ISO_Z.match(sc["consistency"]["checked_at"])
    assert sc["consistency"]["backend_vs_breakdown"]["NPU"]["backend_summary_total"] == 9
    assert sc["consistency"]["backend_vs_breakdown"]["NPU"]["tests_by_suite_total"] == 9

    # rules (per-module statuses, versioned)
    rules = published["rules"]
    assert rules["mapping"]["status"] == "configured"
    assert rules["mapping"]["key"] == "file_path"
    assert rules["mapping"]["version"] == 1
    assert rules["headline"]["status"] == "configured"
    assert rules["headline"]["metric"] == "enabled"
    assert rules["headline"]["unit"] == "files"
    assert rules["headline"]["formula"] == (
        "npu_comparable_enabled_files / cuda_enabled_files * 100"
    )
    assert rules["excluded"]["status"] == "pending"
    assert rules["excluded"]["pending_reason"]
    assert rules["tiers"]["status"] == "pending"
    assert rules["tiers"]["cuda_status"] == "configured"
    assert rules["tiers"]["npu_status"] == "pending"
    assert rules["tiers"]["pending_reason"]
    assert rules["pending_reasons"] == ["EXCLUDED", "TIERS"]
    assert rules["tiers"]["version"] == 1
    assert rules["excluded"]["version"] is None

    # summary: enabled-only headline, unique files, pending = null not zero
    summary = published["summary"]
    expected_summary_keys = set(SUMMARY_INT_FIELDS) | set(SUMMARY_NULL_WHEN_PENDING) | {
        "coverage_pct_enabled",
        "coverage_pct_registered",
        "headline_metric",
        "headline_unit",
        "headline_pct",
        "units",
    }
    assert expected_summary_keys <= set(summary)
    for field in SUMMARY_INT_FIELDS:
        assert isinstance(summary[field], int) and not isinstance(summary[field], bool), field
    for field in SUMMARY_NULL_WHEN_PENDING:
        assert summary[field] is None, field
    assert summary["npu_enabled_files"] == 6
    assert summary["npu_enabled_registrations"] == 6
    assert summary["cuda_enabled_files"] == 3
    assert summary["npu_comparable_enabled_files"] == 1
    assert summary["npu_only_enabled_files"] == 5
    assert summary["comparable_cuda_files"] == summary["cuda_enabled_files"] == 3
    assert summary["comparable_cuda_registrations"] == 3
    assert summary["cuda_unmatched_enabled_files"] == 2
    # Formula: comparable enabled / CUDA enabled * 100, unit = files.
    assert summary["coverage_pct_enabled"] == round(
        summary["npu_comparable_enabled_files"] / summary["cuda_enabled_files"] * 100, 2
    )
    assert summary["headline_metric"] == "enabled"
    assert summary["headline_unit"] == "files"
    assert summary["headline_pct"] == summary["coverage_pct_enabled"] == 33.33
    assert summary["npu_enabled_files"] == (
        summary["npu_comparable_enabled_files"] + summary["npu_only_enabled_files"]
    )
    assert summary["units"] == {
        "files": "unique test files",
        "registrations": "registry records",
    }
    # Empty-suite enabled file is outside headline; full-* and mm_gen included.
    assert summary["npu_unknown_suite_enabled_files"] == 1
    assert summary["npu_full_suite_enabled_files"] == 1
    assert summary["npu_mm_gen_enabled_files"] == 2

    # Pending panels are null (page shows pending, never 0).
    assert published["npu_excluded"] is None
    assert published["npu_gap"] is None
    assert published["npu_gap_summary"] is None
    pending_modules = [item["module"] for item in published["pending"]]
    assert pending_modules == ["excluded", "tiers", "npu_tiers"]
    assert all(item["status"] == "pending" and item["reason"] for item in published["pending"])
    codes = {item["code"] for item in published["caveats"]}
    assert {"FILE_PATH_COMPARABILITY", "NPU_EXCLUDED_PENDING", "NPU_TIERS_PENDING"} <= codes
    comparability = next(
        item for item in published["caveats"] if item["code"] == "FILE_PATH_COMPARABILITY"
    )
    assert "NPU-only" in comparability["message"]
    assert "not an overall measure" in comparability["message"]

    # backend_summary: upstream registration counts, complete backends
    bs = published["backend_summary"]
    assert {"CUDA", "AMD", "NPU"} <= set(bs)
    for backend, row in bs.items():
        assert set(row) == {"total", "enabled", "disabled", "per_commit", "nightly"}, backend
        assert row["total"] == row["enabled"] + row["disabled"]
        assert row["enabled"] == row["per_commit"] + row["nightly"]
    assert bs["NPU"] == {
        "total": 9,
        "enabled": 7,
        "disabled": 2,
        "per_commit": 4,
        "nightly": 3,
    }
    assert bs["CUDA"] == {
        "total": 3,
        "enabled": 3,
        "disabled": 0,
        "per_commit": 3,
        "nightly": 0,
    }

    # folder_summary: one row per folder, backend counts + total
    fs = published["folder_summary"]
    assert fs["npu"]["total"] == 6
    for folder, row in fs.items():
        assert row["total"] == sum(
            count for key, count in row.items() if key != "total"
        ), folder
        assert row["total"] == sum(
            block["total"] for name, block in published["tests_by_folder"].items() if name == folder
        )

    # tests_by_folder: TestRecord shape/enums + repo-relative paths
    tbf = published["tests_by_folder"]
    record_count = 0
    for folder, entry in tbf.items():
        assert set(entry) == {"total", "backends"}
        folder_records = 0
        for backend, records in entry["backends"].items():
            assert backend in bs
            for record in records:
                record_count += 1
                folder_records += 1
                assert set(record) == {
                    "filename",
                    "path",
                    "folder",
                    "suite",
                    "est_time",
                    "status",
                    "disabled_reason",
                    "manual",
                }
                assert record["status"] in TEST_STATUS
                assert record["folder"] == folder
                assert record["path"].startswith(("test/registered/", "python/sglang/multimodal_gen/test/"))
                assert isinstance(record["manual"], bool)
                if record["status"] == "disabled":
                    assert isinstance(record["disabled_reason"], str) and record["disabled_reason"]
                else:
                    assert record["disabled_reason"] is None
        assert entry["total"] == folder_records
    assert record_count == sum(row["total"] for row in bs.values()) == 13
    # full-* marked manual; mm_gen virtual folders present.
    full_records = [
        rec
        for entry in tbf.values()
        for records in entry["backends"].values()
        for rec in records
        if rec["suite"].startswith("full-")
    ]
    assert full_records and all(rec["manual"] for rec in full_records)
    assert any(folder.startswith("mm_gen/") for folder in tbf)

    # tests_by_suite: suite shape/enums, empty suite separate, full manual
    tbs = published["tests_by_suite"]
    assert set(tbs) == set(bs)
    for backend, block in tbs.items():
        assert set(block) == {"total", "enabled", "disabled", "suites"}
        assert block["total"] == block["enabled"] + block["disabled"] == bs[backend]["total"]
        for suite_name, suite in block["suites"].items():
            assert set(suite) == {
                "total",
                "enabled",
                "disabled",
                "est_time",
                "type",
                "manual",
                "empty_suite",
                "tests",
            }
            assert suite["type"] in SUITE_TYPES
            assert suite["total"] == suite["enabled"] + suite["disabled"]
            assert suite["manual"] == suite_name.startswith("full-")
            assert suite["empty_suite"] == (suite_name == "")
            for test in suite["tests"]:
                assert set(test) == {
                    "filename",
                    "path",
                    "folder",
                    "est_time",
                    "status",
                    "disabled_reason",
                    "manual",
                }
                assert test["status"] in TEST_STATUS
    npu_suites = tbs["NPU"]["suites"]
    assert "" in npu_suites and npu_suites[""]["empty_suite"] is True
    assert npu_suites["full-test-1-npu-a3"]["manual"] is True
    assert npu_suites["mm-gen-npu"]["type"] == "per-commit"
    # full-* record is enabled nightly and manual; empty-suite record is not manual.
    assert npu_suites["full-test-1-npu-a3"]["tests"][0]["manual"] is True
    assert all(test["manual"] is False for test in npu_suites[""]["tests"])

    # disabled_tests: only disabled registrations, contract fields
    disabled = published["disabled_tests"]
    assert len(disabled) == 2
    for record in disabled:
        assert set(record) == {
            "filename",
            "path",
            "backend",
            "suite",
            "folder",
            "nightly",
            "reason",
        }
        assert record["reason"]
        assert record["backend"] in bs
    assert {record["path"] for record in disabled} == {
        "test/registered/npu/test_disabled_npu.py",
        "test/registered/npu/test_npu_a.py",
    }

    # The Coverage page's fourth card is AMD's "All Registrations": it sums
    # backend_summary[*].total, and its caption sums backend_summary[*].disabled.
    # Both derive from existing fields and must reconcile with the records, so
    # the card never shows a number the Backend Summary table cannot explain.
    assert sum(row["total"] for row in bs.values()) == record_count == 13
    assert sum(row["disabled"] for row in bs.values()) == len(disabled) == 2

    # npu_only: separately counted, reconciles with headline
    npu_only = published["npu_only"]
    assert npu_only["enabled_files"] == 5
    assert npu_only["enabled_registrations"] == 5
    assert npu_only["enabled_files"] == len(npu_only["items"])
    assert npu_only["enabled_files"] == summary["npu_only_enabled_files"]
    for item in npu_only["items"]:
        assert set(item) == {
            "filename",
            "path",
            "folder",
            "suite",
            "est_time",
            "status",
            "manual",
            "mm_gen",
            "registrations",
        }
        assert item["status"] in TEST_STATUS
    assert {item["mm_gen"] for item in npu_only["items"]} == {False, True}

    # special_items (NQ-16)
    special = published["special_items"]
    assert set(special) == {
        "multimodal_gen",
        "full_suites",
        "empty_suite",
        "workflow_matrix_parsing",
    }
    assert special["workflow_matrix_parsing"] is False
    assert special["multimodal_gen"]["included"] is True
    assert special["multimodal_gen"]["npu_enabled_files"] == 2
    assert special["multimodal_gen"]["cuda_enabled_files"] == 1
    assert special["full_suites"]["label"] == "manual"
    assert special["full_suites"]["npu_suites"] == ["full-test-1-npu-a3"]
    empty = special["empty_suite"]
    assert empty["handling"] == "unknown"
    assert empty["in_headline"] is False
    assert empty["in_gap"] is False
    assert empty["by_backend"]["NPU"] == {
        "registrations": 1,
        "enabled_registrations": 1,
        "disabled_registrations": 0,
    }
    assert empty["npu_enabled_files_not_in_headline"] == 1
    assert len(empty["tests"]) == 1
    assert empty["tests"][0]["path"] == "test/registered/npu/test_empty.py"
    assert empty["tests"][0]["status"] == "nightly"

    # tiers: CUDA configured, NPU pending; no tier coverage/gap percentages.
    tiers = published["tiers"]
    assert tiers["npu"] is None
    assert tiers["npu_status"] == "pending"
    assert tiers["npu_pending_reason"]
    cuda_tiers = tiers["cuda"]
    assert cuda_tiers["status"] == "configured"
    assert cuda_tiers["version"] == 1
    assert [rule["id"] for rule in cuda_tiers["rules"]] == [
        "TIER-CUDA-001",
        "TIER-CUDA-002",
        "TIER-CUDA-003",
        "TIER-CUDA-004",
    ]
    for tier in TIERS:
        block = cuda_tiers[tier]
        assert set(block) == {
            "enabled_files",
            "enabled_registrations",
            "per_commit_registrations",
            "nightly_registrations",
            "per_commit_files",
            "nightly_files",
            "rule_ids",
            "coverage_pct",
            "gap_files",
        }
        assert block["coverage_pct"] is None
        assert block["gap_files"] is None
        assert block["per_commit_registrations"] + block["nightly_registrations"] == block[
            "enabled_registrations"
        ]
    assert cuda_tiers["core"]["enabled_files"] == 0
    assert cuda_tiers["extra"]["enabled_files"] == 1
    assert cuda_tiers["kernel"]["enabled_files"] == 1
    assert cuda_tiers["unknown"]["enabled_files"] == 1
    assert cuda_tiers["extra"]["rule_ids"] == ["TIER-CUDA-003"]
    assert cuda_tiers["kernel"]["rule_ids"] == ["TIER-CUDA-001"]
    assert cuda_tiers["unknown"]["rule_ids"] == []
    assert cuda_tiers["total"]["enabled_files"] == 3
    assert cuda_tiers["total"]["enabled_registrations"] == 3
    assert cuda_tiers["unmapped"] == {
        "files": 1,
        "registrations": 1,
        "note": cuda_tiers["unmapped"]["note"],
    }
    assert tiers["unmapped"]["npu_registrations"] == 6
    assert tiers["unmapped"]["cuda_enabled_files"] == 1

    # collection timing
    assert published["collection"]["elapsed_seconds"] >= 0
    assert published["collection"]["history_days"] == [2, 3]
    assert published["collection"]["history_available"] == {"2": True, "3": True}


# --- history files -----------------------------------------------------------


def test_trends_and_recently_added_contract(tmp_path: Path) -> None:
    overview, site = _collect(tmp_path)
    api = site / "api" / "coverage"
    commit = overview["source"]["commit"]

    trends = _json(api / "trends-days-3.json")
    _assert_envelope(trends, commit=commit)
    assert trends["days"] == 3
    assert trends["window"] == {
        "start": "2026-12-21",
        "end": "2026-12-24",
        "timezone": "Asia/Shanghai",
    }
    assert trends["coverage"] == {
        "complete": True,
        "covered_from": "2026-12-21",
        "missing_dates": [],
    }
    assert trends["source_commit"] == commit
    assert isinstance(trends["notes"], list) and trends["notes"]
    points = trends["dates"]
    assert points == trends["trends"]
    assert len(points) == 4
    required_point_keys = {
        "date",
        "date_formatted",
        "npu_enabled_files",
        "cuda_enabled_files",
        "npu_registered_files",
        "cuda_registered_files",
        "npu_comparable_enabled_files",
        "npu_only_enabled_files",
        "coverage_pct",
        "npu_enabled_registrations",
        "cuda_enabled_registrations",
        "npu_disabled_files",
        "cuda_disabled_files",
        "npu_unknown_suite_enabled_files",
        "npu_full_suite_enabled_files",
        "npu_mm_gen_enabled_files",
        "npu_excluded_files",
        "npu_gap_files",
    }
    previous_date = ""
    for point in points:
        assert required_point_keys <= set(point)
        assert DATE_RE.match(point["date"])
        assert point["date"] == point["date_formatted"]
        assert point["date"] > previous_date
        previous_date = point["date"]
        assert point["npu_excluded_files"] is None
        assert point["npu_gap_files"] is None
        assert point["npu_enabled_files"] == (
            point["npu_comparable_enabled_files"] + point["npu_only_enabled_files"]
        )
        if point["coverage_pct"] is not None:
            expected = round(
                point["npu_comparable_enabled_files"]
                / point["cuda_enabled_files"]
                * 100,
                2,
            )
            assert point["coverage_pct"] == expected
    # Last point reconciles with the overview.
    last = points[-1]
    assert last["date"] == "2026-12-24"
    assert last["npu_enabled_files"] == overview["summary"]["npu_enabled_files"]
    assert last["cuda_enabled_files"] == overview["summary"]["cuda_enabled_files"]
    assert last["coverage_pct"] == overview["summary"]["headline_pct"]

    recent = _json(api / "recently-added.json")
    _assert_envelope(recent, commit=commit)
    assert recent["days"] == 2
    assert recent["window"] == {
        "start": "2026-12-22",
        "end": "2026-12-24",
        "timezone": "Asia/Shanghai",
    }
    assert recent["coverage"]["complete"] is True
    assert isinstance(recent["changes"], list) and len(recent["changes"]) == 5
    for change in recent["changes"]:
        assert set(change) == {
            "path",
            "file",
            "status",
            "change_type",
            "author",
            "pr",
            "pr_url",
            "date",
            "commit",
            "parent_sha",
            "commit_msg",
            "registered_backends",
            "platform",
            "has_new_registration",
            "coverage_impact",
            "previous_path",
            "kind",
        }
        assert change["status"] in CHANGE_STATUS
        assert change["change_type"] == change["status"]
        assert change["platform"] in PLATFORMS
        assert change["kind"] in KINDS
        assert DATE_RE.match(change["date"])
        assert SHA_RE.match(change["commit"])
        assert change["parent_sha"] is None or SHA_RE.match(change["parent_sha"])
        assert isinstance(change["registered_backends"], list)
        assert set(change["registered_backends"]) <= set(overview["backend_summary"])
        assert isinstance(change["has_new_registration"], bool)
        assert change["pr"] is None or isinstance(change["pr"], int)
        assert change["previous_path"] is None
        impact = change["coverage_impact"]
        assert set(impact) <= IMPACT_KEYS
        assert all(isinstance(value, int) and value != 0 for value in impact.values())
        if change["status"] == "added":
            assert change["has_new_registration"] is True
            assert sum(impact.values()) > 0
        if change["status"] == "removed":
            assert change["has_new_registration"] is False
        if change["kind"] == "mm_gen":
            assert "multimodal_gen" in change["path"]

    # history meta references the files and window actually produced
    history = overview["history"]
    assert history["method"] == "git-history"
    assert history["granularity"] == "daily"
    assert history["complete"] is True
    assert history["covered_from"] == "2026-12-21"
    assert history["missing_dates"] == []
    assert history["trends"]["2"]["file"] == "trends-days-2.json"
    assert history["trends"]["3"]["file"] == "trends-days-3.json"
    assert history["recently_added"]["file"] == "recently-added.json"
    assert history["recently_added"]["items"] == 5
    assert history["blobs"]["unavailable"] == 0
    assert history["blobs"]["parse_errors"] == 0


# --- configured NPU-Excluded rules (future-ready contract) -------------------


def test_configured_excluded_and_gap_contract(tmp_path: Path) -> None:
    excluded = excluded_rules_config(
        [
            {
                "id": "EX-001",
                "reason": "Hardware-specific suite (base-b-kernel-unit-test-1-gpu-small)",
                "match": {
                    "backend": "CUDA",
                    "suite_regex": "^base-b-kernel-unit-test-1-gpu-small$",
                },
            }
        ]
    )
    overview, _ = _collect(tmp_path, excluded=excluded)
    summary = overview["summary"]
    assert overview["rules"]["excluded"]["status"] == "configured"
    assert overview["rules"]["pending_reasons"] == ["TIERS"]
    assert [item["module"] for item in overview["pending"]] == ["tiers", "npu_tiers"]

    excluded_records = overview["npu_excluded"]
    assert isinstance(excluded_records, list)
    # Only the kernel base-b CUDA file matches; the shared file registers CUDA
    # in extra-a-test-1-gpu-small and the mm_gen file uses mm-gen-cuda.
    assert [item["path"] for item in excluded_records] == [
        "test/registered/kernels/test_kernel_cuda.py"
    ]
    for record in excluded_records:
        assert set(record) == {
            "filename",
            "path",
            "folder",
            "suite",
            "reason",
            "est_time",
            "nightly",
            "rule_id",
            "rule_source",
        }
        assert record["rule_id"] == "EX-001"
        assert record["rule_source"] == "business-confirmed"

    assert summary["npu_excluded_files"] == 1
    assert summary["npu_excluded_registrations"] == 1
    assert summary["cuda_enabled_files"] == 3
    assert summary["comparable_cuda_files"] == 2
    assert summary["comparable_cuda_registrations"] == 2
    assert summary["coverage_pct_enabled"] == 50.0
    assert summary["npu_comparable_enabled_files"] == 1
    assert summary["npu_only_enabled_files"] == 5
    assert summary["cuda_unmatched_enabled_files"] == 1
    assert summary["headline_pct"] == 50.0

    gap = overview["npu_gap"]
    assert isinstance(gap, list) and len(gap) == 1
    record = gap[0]
    assert set(record) == {
        "filename",
        "path",
        "folder",
        "tier",
        "suite",
        "est_time",
        "nightly",
    }
    assert record["path"] == "python/sglang/multimodal_gen/test/server/test_server_1_gpu.py"
    assert record["tier"] == "unknown"
    assert record["folder"] == "mm_gen/server"
    assert record["suite"] == "mm-gen-cuda"
    assert overview["npu_gap_summary"] == {
        "files": 1,
        "registrations": 1,
        "by_tier": {"core": 0, "extra": 0, "kernel": 0, "unknown": 1},
        "by_folder": {"mm_gen/server": 1},
    }
    assert summary["npu_gap_files"] == 1
    assert summary["npu_gap_registrations"] == 1
    # Excluded file is not a gap record; empty-suite file is neither.
    gap_paths = {item["path"] for item in gap}
    assert "test/registered/kernels/test_kernel_cuda.py" not in gap_paths
    assert "test/registered/npu/test_empty.py" not in gap_paths
    # Excluded rule reduced the denominator; consistency still holds.
    assert overview["source_config"]["consistency"]["ok"] is True


# --- history disabled / pending contract -------------------------------------


def test_history_disabled_publishes_pending_meta_and_no_history_files(
    tmp_path: Path,
) -> None:
    overview, site = _collect(tmp_path, history_enabled=False)
    api = site / "api" / "coverage"
    assert sorted(path.name for path in api.iterdir()) == ["overview.json"]
    history = overview["history"]
    assert history["enabled"] is False
    assert history["days"] == [2, 3]
    assert "reason" in history
    assert overview["collection"]["history_days"] == []
    assert overview["collection"]["history_available"] == {}
    assert overview["collection"]["recently_added_available"] is False
    # Core overview data is still published and consistent.
    assert overview["summary"]["npu_enabled_files"] == 6
    assert overview["degraded"] is False
