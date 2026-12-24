"""Config loader/validation tests for Coverage (rules, tiers, excluded, history)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from collector.coverage.config import load_coverage_config
from tests.unit.coverage.helpers import write_coverage_config

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_repo_coverage_config_matches_confirmed_rules() -> None:
    config = load_coverage_config(REPO_ROOT / "config" / "coverage.yml")
    assert config.timezone == "Asia/Shanghai"
    assert config.source.repo == "sgl-project/sglang"
    assert config.source.registered_dir == "test/registered"
    assert config.source.multimodal_gen_dir == "python/sglang/multimodal_gen/test"
    assert config.parser_version == "1.0"
    assert config.summary_source == "recomputed_from_registrations"

    assert config.rule_states["mapping"].status == "configured"
    assert config.rule_states["mapping"].form["key"] == "file_path"
    assert config.rule_states["headline"].status == "configured"
    assert config.rule_states["headline"].form == {
        "metric": "enabled",
        "unit": "files",
        "formula": "npu_comparable_enabled_files / cuda_enabled_files * 100",
    }
    assert config.rule_states["excluded"].status == "pending"
    assert config.rule_states["excluded"].version is None
    assert "NQ-18" in (config.rule_states["excluded"].pending_reason or "")
    assert config.rule_states["tiers"].status == "pending"
    assert "NQ-19" in (config.rule_states["tiers"].pending_reason or "")

    assert config.special.multimodal_gen_included is True
    assert config.special.full_suite_included is True
    assert config.special.full_suite_label == "manual"
    assert config.special.empty_suite_handling == "unknown"
    assert config.special.workflow_matrix_parsing is False

    assert config.excluded.status == "pending"
    assert config.excluded.version is None
    assert config.excluded.rules == ()
    assert config.tiers.cuda_status == "configured"
    assert config.tiers.npu_status == "pending"
    assert config.tiers.cuda_rules[0].id == "TIER-CUDA-001"
    assert [rule.tier for rule in config.tiers.cuda_rules] == [
        "kernel",
        "kernel",
        "extra",
        "core",
    ]
    assert config.history.enabled is True
    assert config.history.days == (30, 90)
    assert config.history.recently_added_days == 30
    assert config.history.cache_dir == Path("cache/coverage")
    assert config.output.overview == "overview.json"
    assert config.output.trends_pattern == "trends-days-{days}.json"


def _mutate(tmp_path: Path, filename: str, mutate) -> None:
    path = tmp_path / "config" / filename
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(raw)
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")


def _load(tmp_path: Path):
    return load_coverage_config(tmp_path / "config" / "coverage.yml")


def test_relative_rule_files_resolve_and_cache_dir_stays_relative(tmp_path: Path) -> None:
    config = write_coverage_config(tmp_path, tmp_path / "sglang")
    assert config.history.cache_dir == Path("cache/coverage")
    assert config.excluded.status == "pending"
    assert config.tiers.npu_status == "pending"


@pytest.mark.parametrize(
    ("filename", "mutate", "message"),
    [
        (
            "coverage.yml",
            lambda raw: raw["rules"]["headline"].update({"metric": "registered"}),
            "NQ-15 fixes the headline",
        ),
        (
            "coverage.yml",
            lambda raw: raw["rules"]["mapping"].update({"key": "model_scenario"}),
            "rules.mapping.key must be 'file_path'",
        ),
        (
            "coverage.yml",
            lambda raw: raw["rules"]["excluded"].pop("pending_reason"),
            "pending_reason is required",
        ),
        (
            "coverage.yml",
            lambda raw: raw["special_items"].update({"workflow_matrix_parsing": True}),
            "does not parse workflow matrices",
        ),
        (
            "coverage.yml",
            lambda raw: raw["special_items"].update({"full_suite_included": False}),
            "full_suite_included must be true",
        ),
        (
            "coverage.yml",
            lambda raw: raw["special_items"].update({"empty_suite_handling": "headline"}),
            "empty_suite_handling",
        ),
        (
            "coverage.yml",
            lambda raw: raw["output"].update({"trends_pattern": "trends.json"}),
            "must contain '{days}'",
        ),
        (
            "coverage.yml",
            lambda raw: raw["output"].update({"overview": "../overview.json"}),
            "plain file names",
        ),
        (
            "coverage.yml",
            lambda raw: raw["history"].update({"days": [30, 30]}),
            "duplicate",
        ),
        (
            "coverage.yml",
            lambda raw: raw["history"].update({"days": []}),
            "non-empty list",
        ),
        (
            "coverage.yml",
            lambda raw: raw["source"].update({"registered_dir": "/abs/test"}),
            "repo-relative",
        ),
        (
            "coverage.yml",
            lambda raw: raw["rules"]["tiers"].update({"status": "configured"}),
            "does not match",
        ),
        (
            "coverage_tiers.yml",
            lambda raw: raw["cuda"]["rules"].append(dict(raw["cuda"]["rules"][0])),
            "duplicate tier rule id",
        ),
        (
            "coverage_tiers.yml",
            lambda raw: raw["cuda"]["rules"][0]["match"].update({"suite_regex": "("}),
            "invalid regex",
        ),
        (
            "coverage_tiers.yml",
            lambda raw: raw["cuda"]["rules"][0].update({"tier": "gold"}),
            "tier must be one of",
        ),
        (
            "coverage_tiers.yml",
            lambda raw: raw["cuda"].update({"rules": []}),
            "must not be empty",
        ),
        (
            "coverage_tiers.yml",
            lambda raw: raw["cuda"].update({"file_priority": ["kernel", "extra"]}),
            "include 'unknown'",
        ),
        (
            "coverage_tiers.yml",
            lambda raw: raw["npu"].pop("pending_reason"),
            "npu.pending_reason is required",
        ),
        (
            "coverage_tiers.yml",
            lambda raw: raw["cuda"]["rules"][0]["match"].update({"mystery": "x"}),
            "unknown key",
        ),
    ],
)
def test_invalid_configs_raise_actionable_errors(tmp_path: Path, filename, mutate, message) -> None:
    write_coverage_config(tmp_path, tmp_path / "sglang")
    _mutate(tmp_path, filename, mutate)
    with pytest.raises(ValueError, match=message):
        _load(tmp_path)


def test_excluded_rules_validation(tmp_path: Path) -> None:
    configured_excluded = {
        "version": 1,
        "status": "configured",
        "source": "test",
        "rules": [
            {
                "id": "EX-001",
                "reason": "hardware suite",
                "match": {"backend": "CUDA", "suite_regex": "^base-b-test-4-gpu-b200$"},
            }
        ],
    }
    config = write_coverage_config(
        tmp_path, tmp_path / "sglang", excluded=configured_excluded
    )
    assert config.excluded.status == "configured"
    assert config.excluded.version == 1
    assert config.excluded.rules[0].id == "EX-001"
    assert config.rule_states["excluded"].status == "configured"

    # Rules targeting non-CUDA backends are rejected (NPU-Excluded is NVIDIA-only).
    bad_backend = {
        **configured_excluded,
        "rules": [
            {
                "id": "EX-002",
                "reason": "wrong side",
                "match": {"backend": "NPU", "suite_regex": "^extra-"},
            }
        ],
    }
    tmp2 = tmp_path / "case2"
    with pytest.raises(ValueError, match="must be 'CUDA'"):
        write_coverage_config(tmp2, tmp2 / "sglang", excluded=bad_backend)

    # Configured rules require a version.
    no_version = {**configured_excluded, "version": None}
    tmp3 = tmp_path / "case3"
    with pytest.raises(ValueError, match="version is required"):
        write_coverage_config(tmp3, tmp3 / "sglang", excluded=no_version)

    # A configured excluded file cannot be paired with pending rules.excluded.
    mismatch = dict(configured_excluded)
    tmp4 = tmp_path / "case4"
    write_coverage_config(tmp4, tmp4 / "sglang", excluded=configured_excluded)
    _mutate(tmp4, "coverage.yml", lambda raw: raw["rules"]["excluded"].update({"status": "pending", "pending_reason": "pending"}))
    with pytest.raises(ValueError, match="does not match"):
        _load(tmp4)
    assert mismatch["status"] == "configured"


def test_tiers_accept_configured_npu_rules(tmp_path: Path) -> None:
    config = write_coverage_config(
        tmp_path,
        tmp_path / "sglang",
        npu_tiers_status="configured",
        npu_tier_rules=[
            {
                "id": "TIER-NPU-001",
                "tier": "extra",
                "description": "fixture NPU extra",
                "match": {"suite_regex": "^extra-"},
            }
        ],
    )
    assert config.tiers.npu_status == "configured"
    assert [rule.id for rule in config.tiers.npu_rules] == ["TIER-NPU-001"]
    assert config.rule_states["tiers"].status == "configured"


def test_missing_required_top_level_field(tmp_path: Path) -> None:
    write_coverage_config(tmp_path, tmp_path / "sglang")
    _mutate(tmp_path, "coverage.yml", lambda raw: raw.pop("special_items"))
    with pytest.raises(ValueError, match="missing required field"):
        _load(tmp_path)


def test_version_mismatch_between_coverage_and_tier_file(tmp_path: Path) -> None:
    write_coverage_config(tmp_path, tmp_path / "sglang")
    _mutate(tmp_path, "coverage_tiers.yml", lambda raw: raw.update({"version": 7}))
    with pytest.raises(ValueError, match="does not match rules.tiers.version"):
        _load(tmp_path)
