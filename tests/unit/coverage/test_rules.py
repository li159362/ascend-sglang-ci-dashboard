"""Unit tests for Coverage rules: matching, headline, pending states, tiers, specials."""

from __future__ import annotations

from pathlib import Path

from collector.coverage.rules import (
    analyze_coverage,
    backend_file_stats,
    build_npu_only,
    build_tiers,
    check_consistency,
    compute_excluded,
    compute_headline,
    match_excluded_rule,
)
from tests.unit.coverage.helpers import (
    excluded_rules_config,
    reg,
    write_coverage_config,
)

CHECKED_AT = "2026-12-24T04:00:00Z"


def _analyze(regs, config):
    return analyze_coverage(regs, config, checked_at=CHECKED_AT)


# --- headline: enabled files, file-path matching ----------------------------


def test_headline_matches_enabled_files_by_path_only(tmp_path: Path) -> None:
    config = write_coverage_config(tmp_path, tmp_path / "sglang")
    regs = [
        reg("test/registered/npu/test_a.py"),
        reg(
            "test/registered/npu/test_b.py",
            disabled="flaky",
        ),
        reg("test/registered/shared/test_shared.py"),
        reg("test/registered/npu/test_empty.py", suite="", nightly=True),
        reg(
            "test/registered/npu/llm/test_full.py",
            suite="full-test-1-npu-a3",
            nightly=True,
        ),
        reg(
            "python/sglang/multimodal_gen/test/server/ascend/test_mm_npu.py",
            suite="mm-gen-npu",
        ),
        reg(
            "test/registered/shared/test_shared.py",
            backend="CUDA",
            suite="extra-a-test-1-gpu-small",
        ),
        reg(
            "test/registered/attention/test_cuda.py",
            backend="CUDA",
            suite="base-b-test-1-gpu-small",
        ),
        reg(
            "test/registered/attention/test_cuda_disabled.py",
            backend="CUDA",
            suite="base-b-test-1-gpu-small",
            disabled="bad on B200",
        ),
    ]
    analysis = _analyze(regs, config)
    summary = analysis["summary"]

    # Enabled-only headline in unique files; registered counts are audit-only.
    assert summary["npu_registered_files"] == 6
    assert summary["npu_registered_registrations"] == 6
    assert summary["npu_enabled_files"] == 4  # a, shared, full, mm (empty-suite excluded)
    assert summary["npu_enabled_registrations"] == 4
    assert summary["npu_disabled_files"] == 1
    assert summary["npu_disabled_registrations"] == 1
    assert summary["cuda_registered_files"] == 3
    assert summary["cuda_enabled_files"] == 2  # shared, cuda
    assert summary["cuda_disabled_files"] == 1
    assert summary["npu_comparable_enabled_files"] == 1
    assert summary["npu_only_enabled_files"] == 3
    assert summary["cuda_unmatched_enabled_files"] == 1
    assert summary["coverage_pct_enabled"] == 50.0
    assert summary["headline_pct"] == 50.0
    assert summary["headline_metric"] == "enabled"
    assert summary["headline_unit"] == "files"
    # Registered coverage is audit-only: 1 shared path / 3 CUDA registered files.
    assert summary["coverage_pct_registered"] == 33.33
    assert summary["comparable_cuda_files"] == 2
    assert summary["comparable_cuda_registrations"] == 2
    assert summary["units"] == {
        "files": "unique test files",
        "registrations": "registry records",
    }
    # Empty suite is a separate unknown bucket, not in headline/gap.
    assert summary["npu_unknown_suite_enabled_files"] == 1
    assert summary["npu_unknown_suite_enabled_registrations"] == 1
    assert summary["npu_full_suite_enabled_files"] == 1
    assert summary["npu_mm_gen_enabled_files"] == 1

    # Pending NPU-Excluded / gap are null, NOT zero, and nothing is deducted.
    assert summary["npu_excluded_files"] is None
    assert summary["npu_excluded_registrations"] is None
    assert summary["npu_gap_files"] is None
    assert summary["npu_gap_registrations"] is None
    assert analysis["npu_excluded"] is None
    assert analysis["npu_gap"] is None
    assert analysis["npu_gap_summary"] is None
    assert analysis["npu_only"]["enabled_files"] == 3
    assert analysis["npu_only"]["enabled_registrations"] == 3
    assert analysis["consistency"]["ok"] is True

    # The one shared file is still an NPU-only? No: it is comparable, not listed.
    paths_only = [item["path"] for item in analysis["npu_only"]["items"]]
    assert "test/registered/shared/test_shared.py" not in paths_only
    assert "test/registered/npu/test_a.py" in paths_only
    assert "test/registered/npu/test_b.py" not in paths_only  # disabled
    assert "test/registered/npu/test_empty.py" not in paths_only  # unknown bucket


def test_file_level_stats_do_not_mix_registrations_and_files(tmp_path: Path) -> None:
    regs = [
        reg("test/registered/npu/test_multi.py", suite="extra-a-test-npu"),
        reg("test/registered/npu/test_multi.py", suite="nightly-test-1-npu-a3", nightly=True),
        reg("test/registered/npu/test_off.py", disabled="off"),
        reg("test/registered/npu/test_off.py", suite="extra-a-test-npu"),
    ]
    stats = backend_file_stats(regs, "NPU")
    assert stats.registered_registrations == 4
    assert len(stats.registered_files) == 2
    assert stats.enabled_registrations == 3
    assert len(stats.enabled_files) == 2
    assert stats.disabled_registrations == 1
    assert len(stats.disabled_files) == 1


def test_mapping_pending_nulls_path_comparison(tmp_path: Path) -> None:
    config = write_coverage_config(
        tmp_path, tmp_path / "sglang", mapping_status="pending"
    )
    regs = [
        reg("test/registered/npu/test_a.py"),
        reg("test/registered/attention/test_c.py", backend="CUDA", suite="base-b-test-1-gpu-small"),
    ]
    summary = _analyze(regs, config)["summary"]
    assert summary["npu_enabled_files"] == 1
    assert summary["cuda_enabled_files"] == 1
    assert summary["comparable_cuda_files"] is None
    assert summary["npu_comparable_enabled_files"] is None
    assert summary["npu_only_enabled_files"] is None
    assert summary["cuda_unmatched_enabled_files"] is None
    assert summary["coverage_pct_enabled"] is None
    assert summary["headline_pct"] is None
    assert summary["headline_metric"] is None
    assert summary["headline_unit"] is None


def test_headline_pending_nulls_percentage_but_keeps_counts(tmp_path: Path) -> None:
    config = write_coverage_config(
        tmp_path, tmp_path / "sglang", headline_status="pending"
    )
    regs = [
        reg("test/registered/shared/test_shared.py"),
        reg(
            "test/registered/shared/test_shared.py",
            backend="CUDA",
            suite="base-b-test-1-gpu-small",
        ),
    ]
    summary = _analyze(regs, config)["summary"]
    assert summary["npu_comparable_enabled_files"] == 1
    assert summary["coverage_pct_enabled"] is None
    assert summary["coverage_pct_registered"] is None
    assert summary["headline_pct"] is None


# --- excluded / gap rules engine (future-ready; pending in v1) --------------


def test_excluded_configured_deducts_denominator_and_gap_excludes_empty_suite(
    tmp_path: Path,
) -> None:
    config = write_coverage_config(
        tmp_path,
        tmp_path / "sglang",
        excluded=excluded_rules_config(
            [
                {
                    "id": "EX-001",
                    "reason": "Hardware-specific suite (base-b-test-4-gpu-b200)",
                    "match": {"backend": "CUDA", "suite_regex": "^base-b-test-4-gpu-b200$"},
                }
            ]
        ),
    )
    regs = [
        reg("test/registered/attention/test_excluded.py", backend="CUDA", suite="base-b-test-4-gpu-b200"),
        reg("test/registered/attention/test_gap.py", backend="CUDA", suite="base-b-test-1-gpu-small"),
        reg("test/registered/attention/test_match.py", backend="CUDA", suite="base-b-test-1-gpu-small"),
        reg("test/registered/attention/test_match.py", backend="NPU", suite="extra-a-test-npu"),
        reg("test/registered/npu/test_only.py", backend="NPU", suite="extra-a-test-npu"),
        reg("test/registered/npu/test_empty.py", backend="NPU", suite="", nightly=True),
    ]
    analysis = _analyze(regs, config)
    summary = analysis["summary"]

    excluded = analysis["npu_excluded"]
    assert excluded is not None and len(excluded) == 1
    assert excluded[0]["path"] == "test/registered/attention/test_excluded.py"
    assert excluded[0]["rule_id"] == "EX-001"
    assert excluded[0]["rule_source"] == "business-confirmed"
    assert excluded[0]["reason"].startswith("Hardware-specific suite")
    assert summary["npu_excluded_files"] == 1
    assert summary["npu_excluded_registrations"] == 1

    # Excluded CUDA file is removed from the comparable denominator.
    assert summary["cuda_enabled_files"] == 3
    assert summary["comparable_cuda_files"] == 2
    assert summary["comparable_cuda_registrations"] == 2
    assert summary["npu_comparable_enabled_files"] == 1
    assert summary["coverage_pct_enabled"] == 50.0
    assert summary["npu_enabled_files"] == 2  # match + only; empty-suite excluded
    assert summary["npu_only_enabled_files"] == 1
    assert summary["cuda_unmatched_enabled_files"] == 1

    # Gap = comparable CUDA enabled files with no NPU enabled file. The excluded
    # file and the empty-suite NPU file never enter the gap.
    gap = analysis["npu_gap"]
    assert gap is not None and [item["path"] for item in gap] == [
        "test/registered/attention/test_gap.py"
    ]
    assert gap[0]["tier"] == "core"
    assert gap[0]["folder"] == "attention"
    assert gap[0]["suite"] == "base-b-test-1-gpu-small"
    assert gap[0]["nightly"] is False
    assert analysis["npu_gap_summary"] == {
        "files": 1,
        "registrations": 1,
        "by_tier": {"core": 1, "extra": 0, "kernel": 0, "unknown": 0},
        "by_folder": {"attention": 1},
    }
    assert summary["npu_gap_files"] == 1
    assert summary["npu_gap_registrations"] == 1

    # Empty suite still not in headline/gap.
    assert summary["npu_unknown_suite_enabled_files"] == 1
    assert analysis["special_items"]["empty_suite"]["in_gap"] is False


def test_excluded_first_match_wins_and_records_rule_id(tmp_path: Path) -> None:
    config = write_coverage_config(
        tmp_path,
        tmp_path / "sglang",
        excluded=excluded_rules_config(
            [
                {
                    "id": "EX-002",
                    "reason": "Fake suite",
                    "match": {"backend": "CUDA", "suite_regex": "^base-"},
                },
                {
                    "id": "EX-003",
                    "reason": "Never reached",
                    "match": {"backend": "CUDA", "suite_regex": "^base-"},
                },
            ]
        ),
    )
    regs = [reg("test/registered/attention/test_a.py", backend="CUDA", suite="base-b-test-1-gpu-small")]
    result = compute_excluded(regs, config.excluded)
    assert result.records is not None and len(result.records) == 1
    assert result.records[0]["rule_id"] == "EX-002"
    assert result.registrations == 1
    # Non-CUDA regs are never matched by an excluded rule.
    assert match_excluded_rule(reg("test/registered/npu/test_x.py"), config.excluded.rules) is None


def test_excluded_pending_returns_nulls(tmp_path: Path) -> None:
    config = write_coverage_config(tmp_path, tmp_path / "sglang")
    regs = [reg("test/registered/attention/test_a.py", backend="CUDA", suite="base-b-test-1-gpu-small")]
    result = compute_excluded(regs, config.excluded)
    assert result.records is None
    assert result.registrations is None
    assert result.files == frozenset()
    headline = compute_headline(regs, config, excluded_files=result.files)
    assert headline.summary["comparable_cuda_files"] == 1
    assert headline.summary["npu_excluded_files"] is None


# --- tiers -------------------------------------------------------------------


def test_cuda_tiers_by_naming_and_npu_pending(tmp_path: Path) -> None:
    config = write_coverage_config(tmp_path, tmp_path / "sglang")
    regs = [
        reg("test/registered/kernels/test_k.py", backend="CUDA", suite="base-b-kernel-unit-test-1-gpu-small"),
        reg("test/registered/kernels/test_kn.py", backend="CUDA", suite="nightly-kernel-1-gpu", nightly=True),
        reg("test/registered/attention/test_kernel_suite.py", backend="CUDA", suite="base-b-kernel-unit-test-1-gpu-small"),
        reg("test/registered/attention/test_extra.py", backend="CUDA", suite="extra-a-test-1-gpu-small"),
        reg("test/registered/attention/test_base.py", backend="CUDA", suite="base-b-test-1-gpu-small"),
        reg("test/registered/attention/test_nightly.py", backend="CUDA", suite="nightly-test-4-gpu-b200"),
        reg("test/registered/attention/test_stage.py", backend="CUDA", suite="stage-test-1-gpu-small"),
        # Two registrations in different tiers: registrations follow their own
        # rule; the file is assigned to kernel/extra/core priority (extra here).
        reg("test/registered/attention/test_extra_priority.py", backend="CUDA", suite="base-b-test-1-gpu-small"),
        reg("test/registered/attention/test_extra_priority.py", backend="CUDA", suite="extra-a-test-1-gpu-small"),
        reg("test/registered/mm/test_mm.py", backend="CUDA", suite="mm-gen-cuda"),
        reg("test/registered/mm/test_stress.py", backend="CUDA", suite="stress"),
        reg("test/registered/attention/test_disabled.py", backend="CUDA", suite="base-b-test-1-gpu-small", disabled="off"),
        # NPU registrations stay unmapped while the mapping is pending.
        reg("test/registered/npu/test_npu.py"),
        reg("test/registered/npu/test_full.py", suite="full-test-1-npu-a3", nightly=True),
    ]
    tiers = build_tiers(regs, config)
    assert tiers["npu"] is None
    assert tiers["npu_status"] == "pending"
    assert "NQ-19" in tiers["npu_pending_reason"] or "pending" in tiers["npu_pending_reason"]
    cuda = tiers["cuda"]
    assert cuda["status"] == "configured"
    assert cuda["version"] == 1
    assert cuda["rules"][0]["id"] == "TIER-CUDA-001"
    assert cuda["rules"][0]["match"] == {"folder_regex": "^kernels$"}

    assert cuda["core"]["enabled_files"] == 3  # base, nightly, stage
    assert cuda["core"]["enabled_registrations"] == 4  # + priority file's base reg
    assert cuda["core"]["per_commit_registrations"] == 3
    assert cuda["core"]["nightly_registrations"] == 1
    assert cuda["core"]["rule_ids"] == ["TIER-CUDA-004"]
    assert cuda["core"]["coverage_pct"] is None
    assert cuda["core"]["gap_files"] is None

    assert cuda["extra"]["enabled_files"] == 2  # extra + priority file
    assert cuda["extra"]["enabled_registrations"] == 2
    assert cuda["extra"]["per_commit_registrations"] == 2
    assert cuda["extra"]["nightly_registrations"] == 0
    assert cuda["extra"]["rule_ids"] == ["TIER-CUDA-003"]

    assert cuda["kernel"]["enabled_files"] == 3
    assert cuda["kernel"]["enabled_registrations"] == 3
    assert cuda["kernel"]["per_commit_registrations"] == 2
    assert cuda["kernel"]["nightly_registrations"] == 1
    assert cuda["kernel"]["rule_ids"] == ["TIER-CUDA-001", "TIER-CUDA-002"]

    assert cuda["unknown"]["enabled_files"] == 2
    assert cuda["unknown"]["enabled_registrations"] == 2
    assert cuda["unknown"]["rule_ids"] == []
    assert cuda["unmapped"]["files"] == 2
    assert cuda["unmapped"]["registrations"] == 2

    # File counts reconcile with the CUDA enabled total; registration counts too.
    assert cuda["total"]["enabled_files"] == 10
    assert cuda["total"]["enabled_registrations"] == 11
    assert cuda["total"]["per_commit_registrations"] == 9
    assert cuda["total"]["nightly_registrations"] == 2
    assert (
        cuda["core"]["enabled_files"]
        + cuda["extra"]["enabled_files"]
        + cuda["kernel"]["enabled_files"]
        + cuda["unknown"]["enabled_files"]
        == cuda["total"]["enabled_files"]
    )
    assert (
        cuda["core"]["enabled_registrations"]
        + cuda["extra"]["enabled_registrations"]
        + cuda["kernel"]["enabled_registrations"]
        + cuda["unknown"]["enabled_registrations"]
        == cuda["total"]["enabled_registrations"]
    )
    assert tiers["unmapped"]["npu_registrations"] == 2
    assert tiers["unmapped"]["cuda_enabled_files"] == 2


# --- special items -----------------------------------------------------------


def test_special_items_mm_gen_full_manual_and_empty_suite(tmp_path: Path) -> None:
    config = write_coverage_config(tmp_path, tmp_path / "sglang")
    regs = [
        reg("test/registered/npu/test_a.py", suite="extra-a-test-npu"),
        reg("test/registered/npu/llm/test_full.py", suite="full-test-1-npu-a3", nightly=True),
        reg("test/registered/npu/test_empty.py", suite="", nightly=True),
        reg("test/registered/npu/test_empty_disabled.py", suite="", nightly=True, disabled="manual only"),
        reg(
            "python/sglang/multimodal_gen/test/server/ascend/test_server_1_npu.py",
            suite="mm-gen-npu",
        ),
        reg(
            "python/sglang/multimodal_gen/test/unit/test_diffusion_bcg_npu.py",
            suite="mm-gen-npu",
        ),
        reg(
            "python/sglang/multimodal_gen/test/server/test_server_1_gpu.py",
            backend="CUDA",
            suite="mm-gen-cuda",
        ),
        reg(
            "python/sglang/multimodal_gen/test/server/test_server_1_gpu.py",
            backend="AMD",
            suite="mm-gen-amd",
        ),
    ]
    analysis = _analyze(regs, config)
    special = analysis["special_items"]

    mm = special["multimodal_gen"]
    assert mm["included"] is True
    assert mm["npu_enabled_files"] == 2
    assert mm["npu_enabled_registrations"] == 2
    assert mm["cuda_enabled_files"] == 1
    assert mm["npu_folders"] == ["mm_gen/server/ascend", "mm_gen/unit"]

    full = special["full_suites"]
    assert full["included"] is True
    assert full["label"] == "manual"
    assert full["npu_suites"] == ["full-test-1-npu-a3"]
    assert full["npu_enabled_files"] == 1
    assert full["npu_enabled_registrations"] == 1

    empty = special["empty_suite"]
    assert empty["handling"] == "unknown"
    assert empty["in_headline"] is False
    assert empty["in_gap"] is False
    assert empty["by_backend"] == {
        "NPU": {"registrations": 2, "enabled_registrations": 1, "disabled_registrations": 1}
    }
    assert empty["npu_enabled_files_not_in_headline"] == 1
    assert [item["status"] for item in empty["tests"]] == ["nightly", "disabled"]
    assert special["workflow_matrix_parsing"] is False

    # Tests by suite marks full-* manual and the empty suite separately; the
    # empty-suite record is not counted as a normal enabled suite test in any
    # headline number.
    npu_suites = analysis["tests_by_suite"]["NPU"]["suites"]
    assert npu_suites["full-test-1-npu-a3"]["manual"] is True
    assert npu_suites["full-test-1-npu-a3"]["type"] == "nightly"
    assert npu_suites[""]["empty_suite"] is True
    assert npu_suites[""]["manual"] is False
    assert npu_suites[""]["enabled"] == 1
    assert npu_suites[""]["disabled"] == 1
    assert analysis["summary"]["npu_enabled_files"] == 4  # a, full, mm*2
    assert analysis["summary"]["npu_unknown_suite_enabled_files"] == 1
    # The empty-suite file has no registrations in any normal suite.
    assert analysis["summary"]["npu_enabled_registrations"] == 4
    assert analysis["summary"]["npu_disabled_files"] == 1

    # multimodal_gen files live under their virtual mm_gen folders in the folder
    # breakdown and are listed per backend with status badges.
    folders = analysis["tests_by_folder"]
    assert folders["mm_gen/server/ascend"]["total"] == 1
    assert "CUDA" not in folders["mm_gen/server/ascend"]["backends"]
    assert folders["mm_gen/server/ascend"]["backends"]["NPU"][0]["manual"] is False
    assert folders["mm_gen/server"]["total"] == 2
    assert sorted(folders["mm_gen/server"]["backends"]) == ["AMD", "CUDA"]
    assert folders["mm_gen/unit"]["backends"]["NPU"][0]["path"].endswith(
        "test_diffusion_bcg_npu.py"
    )


# --- breakdowns + consistency ------------------------------------------------


def test_backend_folder_suite_and_disabled_breakdowns(tmp_path: Path) -> None:
    config = write_coverage_config(tmp_path, tmp_path / "sglang")
    regs = [
        reg("test/registered/npu/test_a.py", suite="extra-a-test-npu"),
        reg("test/registered/npu/test_a.py", suite="nightly-test-1-npu-a3", nightly=True),
        reg("test/registered/attention/test_b.py", backend="CUDA", suite="base-b-test-1-gpu-small"),
        reg("test/registered/attention/test_b.py", backend="AMD", suite="base-b-test-1-gpu-small"),
        reg("test/registered/attention/test_c.py", backend="CPU", suite="base-a-test-cpu"),
        reg("test/registered/npu/test_off.py", suite="extra-a-test-npu", disabled="flaky"),
    ]
    analysis = _analyze(regs, config)
    summary = analysis["summary"]

    assert analysis["backend_summary"] == {
        "CUDA": {"total": 1, "enabled": 1, "disabled": 0, "per_commit": 1, "nightly": 0},
        "AMD": {"total": 1, "enabled": 1, "disabled": 0, "per_commit": 1, "nightly": 0},
        "NPU": {"total": 3, "enabled": 2, "disabled": 1, "per_commit": 1, "nightly": 1},
        "CPU": {"total": 1, "enabled": 1, "disabled": 0, "per_commit": 1, "nightly": 0},
    }
    assert analysis["folder_summary"]["npu"]["NPU"] == 3
    assert analysis["folder_summary"]["npu"]["total"] == 3
    assert analysis["folder_summary"]["attention"]["CUDA"] == 1
    assert analysis["folder_summary"]["attention"]["AMD"] == 1
    assert analysis["folder_summary"]["attention"]["total"] == 3
    assert analysis["folder_summary"]["attention"]["NPU"] == 0

    folder = analysis["tests_by_folder"]["npu"]
    assert folder["total"] == 3
    npu_records = folder["backends"]["NPU"]
    # Records are sorted by (path, suite): extra-a-test-npu < nightly-test-*
    assert [(item["filename"], item["status"]) for item in npu_records] == [
        ("test_a.py", "per-commit"),
        ("test_a.py", "nightly"),
        ("test_off.py", "disabled"),
    ]
    assert npu_records[2]["disabled_reason"] == "flaky"
    # Every TestRecord carries its repo-relative path and folder (contract §2.2).
    assert all(item["path"].startswith("test/registered/npu/") for item in npu_records)
    assert all(item["folder"] == "npu" for item in npu_records)

    assert analysis["disabled_tests"] == [
        {
            "filename": "test_off.py",
            "path": "test/registered/npu/test_off.py",
            "backend": "NPU",
            "suite": "extra-a-test-npu",
            "folder": "npu",
            "nightly": False,
            "reason": "flaky",
        }
    ]
    suite = analysis["tests_by_suite"]["NPU"]["suites"]["extra-a-test-npu"]
    assert suite["total"] == 2
    assert suite["enabled"] == 1
    assert suite["disabled"] == 1
    assert suite["type"] == "per-commit"
    assert suite["tests"][1]["status"] == "disabled"
    assert suite["tests"][1]["disabled_reason"] == "flaky"
    assert analysis["consistency"]["ok"] is True
    assert summary["npu_enabled_files"] == 1
    assert summary["cuda_enabled_files"] == 1
    assert summary["coverage_pct_enabled"] == 0.0
    assert summary["npu_only_enabled_files"] == 1


def test_consistency_detects_mismatched_breakdown(tmp_path: Path) -> None:
    regs = [
        reg("test/registered/npu/test_a.py"),
        reg("test/registered/npu/test_a.py", suite="nightly-test-1-npu-a3", nightly=True),
    ]
    config = write_coverage_config(tmp_path, tmp_path / "sglang")
    analysis = _analyze(regs, config)
    assert analysis["consistency"]["ok"] is True
    backend_summary = dict(analysis["backend_summary"])
    backend_summary["NPU"] = {**backend_summary["NPU"], "total": 99}
    broken = check_consistency(
        summary=analysis["summary"],
        backend_summary=backend_summary,
        folder_summary=analysis["folder_summary"],
        tests_by_folder=analysis["tests_by_folder"],
        tests_by_suite=analysis["tests_by_suite"],
        registrations=regs,
        checked_at=CHECKED_AT,
    )
    assert broken["ok"] is False
    assert any("NPU" in issue and "backend_summary.total=99" in issue for issue in broken["issues"])
