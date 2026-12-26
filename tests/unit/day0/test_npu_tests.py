"""Registered NPU test attribution tests (unique files, scheduled/disabled, exclusions)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from collector.day0.config import load_config
from collector.day0.npu_tests import (
    TESTS_PARSE_FAILED,
    TESTS_SOURCE_MISSING,
    build_tests_block,
    load_npu_tests,
)
from tests.unit.day0.support import REAL_CONFIG_PATH, REAL_RECIPE_ROOT

ALL_KEYS = [
    "deepseek-v4-flash",
    "deepseek-v4-pro",
    "deepseek-v4.1-flash",
    "glm-5.3",
    "glm-5.3-flash",
    "glm-5-top64-pruned",
    "glm-5.2",
    "kimi-k3",
    "qwen3.6-27b",
    "qwen3.6-35b-a3b",
    "qwen3.5-397b",
    "qwen3-8b",
    "moonshotai-moonlight-16b-a3b",
]


@pytest.fixture(scope="module")
def config():
    cfg = load_config(REAL_CONFIG_PATH)
    assert [m["key"] for m in cfg.models] == ALL_KEYS
    return cfg


def _reg(suite: str = "", *, nightly: bool = True, disabled: str | None = None) -> str:
    parts = [f"est_time=1", f'suite="{suite}"', f"nightly={nightly}"]
    if disabled is not None:
        parts.append(f'disabled="{disabled}"')
    return f"register_npu_ci({', '.join(parts)})\n"


FILES: dict[str, str] = {
    # DeepSeek V4 family (base/variant, dsv4/dsv4 base-only, V4.1 isolation)
    "test/registered/npu/accuracy/deepseek_v4_flash/test_npu_deepseek_v4_flash_a.py": _reg("nightly-acc-test-4-npu-a5"),
    "test/registered/npu/performance/deepseek_v4_flash/test_npu_deepseek_v4_flash_b.py": _reg(""),
    "test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_c.py": _reg(""),
    "test/registered/npu/accuracy/deepseek_v4_1/test_npu_deepseek_v4_1_flash_d.py": _reg(""),
    "test/registered/npu/basic_function/HiCache/test_npu_dsv4_hicache_e.py": _reg("extra-b-test-1-npu-a3", nightly=False),
    "test/registered/npu/rl/indexer_replay/test_npu_return_indexer_topk_deepseek_v4.py": _reg("nightly-test-2-npu-a3") + _reg("extra-b-test-2-npu-a3"),
    "test/registered/npu/accuracy/deepseek_v3_2/test_npu_deepseek_v3_2_old.py": _reg("nightly-acc-test-2-npu-a3"),
    # GLM family
    "test/registered/npu/accuracy/glm5_3/test_npu_glm_5_3_base.py": _reg("", disabled="accuracy testcase"),
    "test/registered/npu/performance/glm5_3/test_npu_glm_5_3_base_g.py": _reg("full-perf-test-16-npu-a3"),
    "test/registered/npu/accuracy/glm5_3/test_npu_glm_5_3_flash_f.py": _reg("", disabled="accuracy testcase"),
    "test/registered/npu/accuracy/glm5_top64_pruned/test_npu_glm5_top64_pruned_h.py": _reg("extra-c-acc-test-16-npu-a3") + _reg("nightly-acc-test-16-npu-a3"),
    "test/registered/npu/rl/indexer_replay/test_npu_return_indexer_topk_glm52.py": _reg("nightly-test-2-npu-a3") + _reg("extra-b-test-2-npu-a3"),
    "test/registered/npu/accuracy/glm5_4/test_npu_glm_5_4_old.py": _reg("nightly-acc-test-2-npu-a3"),
    # Kimi family (K3 only; K2.6 / VL excluded)
    "test/registered/npu/accuracy/kimi_k3/test_npu_kimi_k3_gpqa.py": _reg("", disabled="accuracy testcase"),
    "test/registered/npu/accuracy/kimi_k2_6/test_npu_kimi_k2_6_old.py": _reg("nightly-test-2-npu-a3"),
    "test/registered/npu/vlm_models/test_npu_kimi_vl_a3b.py": _reg("nightly-test-2-npu-a3"),
    # Qwen3.6 family (base-only, variants, multi-suite, matrix-only)
    "test/registered/npu/accuracy/qwen3_6_27b/test_npu_qwen3_6_27b_1p.py": _reg("nightly-acc-test-2-npu-a3"),
    "test/registered/npu/accuracy/qwen3_6_27b/test_npu_qwen3_6_27b_multi.py": _reg("extra-c-acc-test-2-npu-a3") + _reg("full-acc-test-2-npu-a3"),
    "test/registered/npu/accuracy/qwen3_6_generic/test_npu_qwen3_6_base.py": _reg("nightly-acc-test-2-npu-a3"),
    "test/registered/npu/performance/qwen3_6_27b/test_npu_qwen3_6_27b_matrix_only.py": "# matrix-only, no register_npu_ci\n",
    "test/registered/npu/performance/qwen3_6_35b_a3b/test_npu_qwen3_6_35b_a3b_1p.py": _reg("nightly-perf-test-2-npu-a3"),
    "test/registered/npu/performance/qwen3_6_35b_a3b/test_npu_qwen3_6_35b_a3b_multi.py": _reg("extra-c-perf-test-2-npu-a3"),
    # Qwen3.5-397B vs Qwen3.5-9B
    "test/registered/npu/performance/qwen3_5_397b/test_npu_qwen3_5_397b_1p.py": _reg("extra-c-perf-test-16-npu-a3") + _reg("nightly-perf-test-16-npu-a3"),
    "test/registered/npu/accuracy/qwen3_5_9b/test_npu_qwen3_5_9b_old.py": _reg("nightly-acc-test-2-npu-a3"),
    # Qwen3-8B (dir hyphen + ffn prefetch; 32B/VL/30B excluded)
    "test/registered/npu/accuracy/qwen3-8b/test_npu_qwen3_8b_a.py": _reg("full-acc-test-2-npu-a3"),
    "test/registered/npu/accuracy/test_npu_qwen3_ffn_prefetch.py": _reg("extra-b-test-8-npu-a3") + _reg("nightly-test-8-npu-a3"),
    "test/registered/npu/accuracy/qwen3_32b/test_npu_qwen3_32b_old.py": _reg("nightly-test-2-npu-a3"),
    "test/registered/npu/vlm_models/test_npu_qwen3_vl_8b.py": _reg("nightly-test-2-npu-a3"),
    "test/registered/npu/accuracy/qwen3_30b_a3b/test_npu_qwen3_30b_old.py": _reg("nightly-test-2-npu-a3"),
    # Moonlight
    "test/registered/npu/accuracy/moonshotai_moonlight_16b_a3b/test_npu_moonlight_16b_a3b.py": _reg("extra-c-acc-test-2-npu-a3") + _reg("nightly-acc-test-2-npu-a3"),
    # Excluded diffusion / generic / other models
    "test/registered/npu/accuracy/test_npu_wan_mxfp4_projection.py": _reg("nightly-acc-test-4-npu-a5"),
    "test/registered/npu/accuracy/test_npu_mla_fia_low_heads.py": _reg("nightly-test-1-npu-a3"),
    "test/registered/npu/performance/glm5_1/test_npu_glm5_1_old.py": _reg("nightly-perf-test-2-npu-a3"),
}

MULTI_CASES = [
    ("multi-node-poc", "flash-b", "test/registered/npu/performance/deepseek_v4_flash/test_npu_deepseek_v4_flash_b.py"),
    ("multi-node-poc", "pro-c", "test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_c.py"),
    ("multi-node-poc-hicache", "hicache-d", "test/registered/npu/accuracy/deepseek_v4_1/test_npu_deepseek_v4_1_flash_d.py"),
    ("multi-node-poc", "flash-f", "test/registered/npu/accuracy/glm5_3/test_npu_glm_5_3_flash_f.py"),
    ("multi-node-mix-poc", "kimi-gpqa", "test/registered/npu/accuracy/kimi_k3/test_npu_kimi_k3_gpqa.py"),
    ("multi-node-poc", "matrix-only", "test/registered/npu/performance/qwen3_6_27b/test_npu_qwen3_6_27b_matrix_only.py"),
    ("multi-node-poc", "35b-multi", "test/registered/npu/performance/qwen3_6_35b_a3b/test_npu_qwen3_6_35b_a3b_multi.py"),
]


def _write_repo(base: Path, *, files: dict[str, str] | None = None, multi_cases: list[tuple[str, str, str]] | None = None) -> Path:
    repo = base / "repo"
    for rel, content in (files or {}).items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    if multi_cases is not None:
        jobs: dict[str, Any] = {}
        for suite, case, rel in multi_cases:
            job = jobs.setdefault(
                suite,
                {
                    "name": suite,
                    "strategy": {"matrix": {"test_config": []}},
                },
            )
            job["strategy"]["matrix"]["test_config"].append({"name": case, "test_case": rel})
        workflow = repo / ".github" / "workflows" / "nightly-test-npu.yml"
        workflow.parent.mkdir(parents=True, exist_ok=True)
        workflow.write_text(yaml.safe_dump({"name": "Nightly Test NPU", "jobs": jobs}, sort_keys=False), encoding="utf-8")
    return repo


def _blocks(config, snapshot) -> dict[str, dict[str, Any]]:
    return {m["key"]: build_tests_block(m, snapshot, source_commit="test-commit") for m in config.models}


def test_registered_test_attribution_scheduled_disabled_and_exclusions(tmp_path: Path, config):
    repo = _write_repo(tmp_path, files=FILES, multi_cases=MULTI_CASES)
    snapshot, warnings = load_npu_tests(repo, config.tests_policy, at="2026-12-26T02:30:00Z", source_commit="test-commit")
    assert warnings == []
    assert snapshot is not None
    assert snapshot["multi_node_cases"] == 7
    blocks = _blocks(config, snapshot)
    assert {k: (b["total"], b["scheduled"], b["not_scheduled"]) for k, b in blocks.items()} == {
        "deepseek-v4-flash": (4, 4, 0),
        "deepseek-v4-pro": (3, 3, 0),
        "deepseek-v4.1-flash": (1, 1, 0),
        "glm-5.3": (2, 0, 2),
        "glm-5.3-flash": (1, 1, 0),
        "glm-5-top64-pruned": (1, 1, 0),
        "glm-5.2": (1, 1, 0),
        "kimi-k3": (1, 1, 0),
        "qwen3.6-27b": (4, 4, 0),
        "qwen3.6-35b-a3b": (3, 3, 0),
        "qwen3.5-397b": (1, 1, 0),
        "qwen3-8b": (2, 1, 1),
        "moonshotai-moonlight-16b-a3b": (1, 1, 0),
    }
    for key, block in blocks.items():
        assert block["available"] is True and block["pending"] is False
        assert block["total"] == len(block["items"]) == block["scheduled"] + block["not_scheduled"]
        assert block["source_commit"] == "test-commit"
        assert block["root"] == "test/registered/npu"
        assert block["multi_node_workflow"] == ".github/workflows/nightly-test-npu.yml"
        for item in block["items"]:
            assert set(item) >= {
                "path", "kind", "suite", "suites", "scheduled", "disabled",
                "disabled_reason", "nightly", "multi_node", "case", "source",
            }
            assert item["kind"] in {"accuracy", "perf", "test", "multi-node"}

    def items(key: str) -> list[dict[str, Any]]:
        return blocks[key]["items"]

    # DeepSeek: V4.1 does not count for V4; base dsv4/deepseek_v4 counts for both
    # Flash and Pro; variant files only for that variant; multi-node cases are
    # kind=multi-node + scheduled, registered suite empty.
    flash_paths = [i["path"] for i in items("deepseek-v4-flash")]
    pro_paths = [i["path"] for i in items("deepseek-v4-pro")]
    v41_paths = [i["path"] for i in items("deepseek-v4.1-flash")]
    assert any(p.endswith("test_npu_deepseek_v4_flash_a.py") for p in flash_paths)
    assert any(p.endswith("test_npu_deepseek_v4_flash_b.py") for p in flash_paths)
    assert not any("deepseek_v4_pro" in p for p in flash_paths)
    assert not any("deepseek_v4_1" in p for p in flash_paths)
    assert not any("deepseek_v4_flash" in p for p in pro_paths)
    assert not any("deepseek_v4_1" in p for p in pro_paths)
    assert v41_paths == ["test/registered/npu/accuracy/deepseek_v4_1/test_npu_deepseek_v4_1_flash_d.py"]
    for key in ("deepseek-v4-flash", "deepseek-v4-pro"):
        paths = [i["path"] for i in items(key)]
        assert "test/registered/npu/basic_function/HiCache/test_npu_dsv4_hicache_e.py" in paths
        assert "test/registered/npu/rl/indexer_replay/test_npu_return_indexer_topk_deepseek_v4.py" in paths
        assert not any("deepseek_v3_2" in p for p in paths)
    flash_a = next(i for i in items("deepseek-v4-flash") if i["path"].endswith("_flash_a.py"))
    assert (flash_a["kind"], flash_a["scheduled"], flash_a["disabled"], flash_a["nightly"]) == ("accuracy", True, False, True)
    flash_b = next(i for i in items("deepseek-v4-flash") if i["path"].endswith("_flash_b.py"))
    assert flash_b["kind"] == "multi-node" and flash_b["multi_node"] is True and flash_b["scheduled"] is True
    assert flash_b["case"] == "flash-b" and flash_b["suite"] == "multi-node-poc"
    v41 = items("deepseek-v4.1-flash")[0]
    assert (v41["kind"], v41["scheduled"], v41["case"]) == ("multi-node", True, "hicache-d")
    assert v41["suite"] == "multi-node-poc-hicache"

    # GLM: Flash-only files never count for GLM-5.3 base; base files do not count
    # for Flash; disabled marker stays true; full-* is not scheduled.
    assert [i["path"].rsplit("/", 1)[-1] for i in items("glm-5.3")] == [
        "test_npu_glm_5_3_base.py",
        "test_npu_glm_5_3_base_g.py",
    ]
    base = items("glm-5.3")[0]
    assert (base["kind"], base["scheduled"], base["disabled"], base["disabled_reason"]) == (
        "accuracy", False, True, "accuracy testcase",
    )
    base_g = items("glm-5.3")[1]
    assert (base_g["kind"], base_g["scheduled"], base_g["disabled"]) == ("perf", False, False)
    flash = items("glm-5.3-flash")[0]
    assert (flash["kind"], flash["scheduled"], flash["disabled"], flash["case"]) == (
        "multi-node", True, True, "flash-f",
    )
    assert "glm5_4" not in " ".join(i["path"] for i in items("glm-5.3"))
    assert blocks["glm-5-top64-pruned"]["items"][0]["kind"] == "accuracy"
    assert blocks["glm-5-top64-pruned"]["items"][0]["suite"] == "extra-c-acc-test-16-npu-a3, nightly-acc-test-16-npu-a3"
    assert blocks["glm-5.2"]["items"][0]["path"].endswith("test_npu_return_indexer_topk_glm52.py")
    assert blocks["glm-5.2"]["items"][0]["suite"] == "extra-b-test-2-npu-a3, nightly-test-2-npu-a3"

    # Kimi: only K3; K2.6/VL excluded; disabled multi-node case is still scheduled.
    kimi = items("kimi-k3")[0]
    assert kimi["path"].endswith("test_npu_kimi_k3_gpqa.py")
    assert (kimi["kind"], kimi["scheduled"], kimi["disabled"], kimi["case"]) == (
        "multi-node", True, True, "kimi-gpqa",
    )
    all_paths = {i["path"] for b in blocks.values() for i in b["items"]}
    for excluded in (
        "test/registered/npu/accuracy/kimi_k2_6/test_npu_kimi_k2_6_old.py",
        "test/registered/npu/vlm_models/test_npu_kimi_vl_a3b.py",
        "test/registered/npu/accuracy/qwen3_5_9b/test_npu_qwen3_5_9b_old.py",
        "test/registered/npu/accuracy/qwen3_32b/test_npu_qwen3_32b_old.py",
        "test/registered/npu/vlm_models/test_npu_qwen3_vl_8b.py",
        "test/registered/npu/accuracy/qwen3_30b_a3b/test_npu_qwen3_30b_old.py",
        "test/registered/npu/accuracy/glm5_4/test_npu_glm_5_4_old.py",
        "test/registered/npu/accuracy/deepseek_v3_2/test_npu_deepseek_v3_2_old.py",
        "test/registered/npu/accuracy/test_npu_wan_mxfp4_projection.py",
        "test/registered/npu/accuracy/test_npu_mla_fia_low_heads.py",
        "test/registered/npu/performance/glm5_1/test_npu_glm5_1_old.py",
    ):
        assert excluded not in all_paths, excluded

    # Qwen3.6: base-only counts for both; variants/siblings; multi-suite; matrix-only.
    q27 = items("qwen3.6-27b")
    q35 = items("qwen3.6-35b-a3b")
    assert {i["path"].rsplit("/", 1)[-1] for i in q27} == {
        "test_npu_qwen3_6_27b_1p.py",
        "test_npu_qwen3_6_27b_multi.py",
        "test_npu_qwen3_6_base.py",
        "test_npu_qwen3_6_27b_matrix_only.py",
    }
    assert {i["path"].rsplit("/", 1)[-1] for i in q35} == {
        "test_npu_qwen3_6_35b_a3b_1p.py",
        "test_npu_qwen3_6_35b_a3b_multi.py",
        "test_npu_qwen3_6_base.py",
    }
    multi = next(i for i in q27 if i["path"].endswith("_multi.py"))
    assert multi["kind"] == "accuracy" and multi["scheduled"] is True
    assert multi["suites"] == ["extra-c-acc-test-2-npu-a3", "full-acc-test-2-npu-a3"]
    base_q = next(i for i in q27 if i["path"].endswith("qwen3_6_base.py"))
    assert base_q["scheduled"] is True
    assert "test/registered/npu/accuracy/qwen3_6_generic/test_npu_qwen3_6_base.py" in {
        i["path"] for i in q35
    }
    matrix_only = next(i for i in q27 if i["path"].endswith("_matrix_only.py"))
    assert matrix_only["source"] == "multi-node-matrix"
    assert (matrix_only["kind"], matrix_only["scheduled"], matrix_only["multi_node"], matrix_only["case"]) == (
        "multi-node", True, True, "matrix-only",
    )
    assert matrix_only["suite"] == "multi-node-poc"
    q35_multi = next(i for i in q35 if i["path"].endswith("test_npu_qwen3_6_35b_a3b_multi.py"))
    assert q35_multi["kind"] == "multi-node" and q35_multi["scheduled"] is True
    assert q35_multi["suites"] == ["extra-c-perf-test-2-npu-a3", "multi-node-poc"]

    # Qwen3.5/Qwen3-8B/Moonlight.
    assert [i["path"].rsplit("/", 1)[-1] for i in items("qwen3.5-397b")] == ["test_npu_qwen3_5_397b_1p.py"]
    q8 = items("qwen3-8b")
    assert [i["path"].rsplit("/", 1)[-1] for i in q8] == [
        "test_npu_qwen3_8b_a.py",
        "test_npu_qwen3_ffn_prefetch.py",
    ]
    q8_acc = next(i for i in q8 if i["path"].endswith("_8b_a.py"))
    assert (q8_acc["kind"], q8_acc["scheduled"]) == ("accuracy", False)
    q8_ffn = next(i for i in q8 if i["path"].endswith("qwen3_ffn_prefetch.py"))
    assert (q8_ffn["kind"], q8_ffn["scheduled"]) == ("test", True)
    assert blocks["moonshotai-moonlight-16b-a3b"]["items"][0]["kind"] == "accuracy"


def test_missing_tests_source_workflow_and_parser_failures(tmp_path: Path, config):
    model = next(m for m in config.models if m["key"] == "deepseek-v4.1-flash")
    # Missing test root => pending + warning (never zero).
    repo = tmp_path / "empty"
    repo.mkdir()
    snapshot, warnings = load_npu_tests(repo, config.tests_policy, at="2026-12-26T02:30:00Z")
    assert snapshot is None
    assert [w["code"] for w in warnings] == [TESTS_SOURCE_MISSING]
    assert "stays pending" in warnings[0]["message"] and "not zero" in warnings[0]["message"]
    block = build_tests_block(model, snapshot, source_commit="test-commit")
    assert block["available"] is False and block["pending"] is True
    assert (block["total"], block["scheduled"], block["not_scheduled"]) == (None, None, None)
    assert block["items"] == []
    assert block["note"] == "registered NPU test data unavailable"
    assert block["source_commit"] == "test-commit"

    # Test root exists but workflow missing => pending + warning.
    repo2 = _write_repo(tmp_path / "no-workflow", files=FILES, multi_cases=None)
    snapshot, warnings = load_npu_tests(repo2, config.tests_policy, at="2026-12-26T02:30:00Z")
    assert snapshot is None and [w["code"] for w in warnings] == [TESTS_SOURCE_MISSING]
    assert "multi-node workflow not found" in warnings[0]["message"]

    # Parser failure: invalid Python plus one valid file => partial + warning; all
    # invalid (and no matrix) => pending + warning.
    repo3 = _write_repo(
        tmp_path / "parse",
        files={
            "test/registered/npu/accuracy/deepseek_v4_1/test_npu_deepseek_v4_1_ok.py": _reg("nightly-acc-test-2-npu-a3"),
            "test/registered/npu/accuracy/deepseek_v4_1/test_npu_deepseek_v4_1_bad.py": "def broken(:\n",
        },
        multi_cases=[],
    )
    snapshot, warnings = load_npu_tests(repo3, config.tests_policy, at="2026-12-26T02:30:00Z", source_commit="test-commit")
    assert snapshot is not None
    assert [w["code"] for w in warnings] == [TESTS_PARSE_FAILED]
    assert "bad.py" in warnings[0]["message"]
    block = build_tests_block(model, snapshot, source_commit="test-commit")
    assert block["total"] == 1 and block["scheduled"] == 1 and block["pending"] is False
    repo4 = _write_repo(
        tmp_path / "all-bad",
        files={
            "test/registered/npu/accuracy/deepseek_v4_1/test_npu_deepseek_v4_1_bad.py": "def broken(:\n",
        },
        multi_cases=[],
    )
    snapshot, warnings = load_npu_tests(repo4, config.tests_policy, at="2026-12-26T02:30:00Z")
    assert snapshot is None
    assert warnings and all(w["code"] == TESTS_PARSE_FAILED for w in warnings)
    assert any("could not be parsed" in w["message"] for w in warnings)
    assert any("stays pending" in w["message"] for w in warnings)


def test_unconfigured_model_pending_and_zero_matches_is_honest_zero(tmp_path: Path, config):
    repo = _write_repo(tmp_path, files=FILES, multi_cases=MULTI_CASES)
    snapshot, warnings = load_npu_tests(repo, config.tests_policy, at="2026-12-26T02:30:00Z", source_commit="test-commit")
    assert warnings == [] and snapshot is not None
    unconfigured = build_tests_block({"key": "demo", "name": "Demo", "family": "Demo"}, snapshot, source_commit="test-commit")
    assert unconfigured["available"] is True and unconfigured["pending"] is True
    assert (unconfigured["total"], unconfigured["scheduled"], unconfigured["not_scheduled"]) == (None, None, None)
    assert unconfigured["items"] == []
    assert unconfigured["note"] == "test path aliases are not configured for this model"
    zero = build_tests_block(
        {"key": "demo", "name": "Demo", "family": "Demo", "tests": {"aliases": ["no-such-model-token"]}},
        snapshot,
        source_commit="test-commit",
    )
    assert zero["available"] is True and zero["pending"] is False
    assert (zero["total"], zero["scheduled"], zero["not_scheduled"], zero["items"]) == (0, 0, 0, [])
    assert zero["note"] is None


@pytest.mark.skipif(not REAL_RECIPE_ROOT.is_dir(), reason="local sglang clone is not present")
def test_real_clone_registered_tests_are_attributed_and_exclusions_hold(config):
    repo = REAL_RECIPE_ROOT.parents[3]  # data/cache/sglang (docs/src/snippets/configs -> clone)
    snapshot, warnings = load_npu_tests(repo, config.tests_policy, at="2026-12-26T02:30:00Z", source_commit="real")
    assert warnings == []
    assert snapshot is not None
    assert snapshot["multi_node_cases"] >= 16
    blocks = _blocks(config, snapshot)
    for key, block in blocks.items():
        assert block["available"] is True and block["pending"] is False, key
        assert block["total"] is not None and block["total"] > 0, key
        assert block["total"] == block["scheduled"] + block["not_scheduled"], key
        for item in block["items"]:
            assert item["kind"] in {"accuracy", "perf", "test", "multi-node"}
    all_paths = {i["path"] for b in blocks.values() for i in b["items"]}
    assert "test/registered/npu/accuracy/kimi_k2_6/test_npu_kimi_k2_6_w4a8_16p_in64k_out1k_100ms_aime25.py" not in all_paths
    assert "test/registered/npu/accuracy/qwen3_5_9b/test_npu_qwen3_5_9b_bf16_1p_gsm8k.py" not in all_paths
    assert "test/registered/npu/accuracy/qwen3_32b/test_npu_qwen3_32b_bf16_8p_gpqa.py" not in all_paths
    assert "test/registered/npu/accuracy/qwen3_vl_8b/test_npu_qwen3_vl_8b_bf16_2p_gsm8k.py" not in all_paths
    assert "test/registered/npu/accuracy/test_npu_wan_mxfp4_projection.py" not in all_paths
    assert "test/registered/npu/accuracy/glm4_7_flash/test_npu_glm4_7_flash_1p_aime25.py" not in all_paths
    assert "test/registered/npu/accuracy/deepseek_v4_flash/test_npu_deepseek_v3_2_8p_aime25.py" not in all_paths
    # GLM-5.3 base and Flash stay disjoint; Flash-only paths never in base.
    glm_base = {i["path"] for i in blocks["glm-5.3"]["items"]}
    glm_flash = {i["path"] for i in blocks["glm-5.3-flash"]["items"]}
    assert glm_base and glm_flash and not (glm_base & glm_flash)
    assert not any("glm_5_3_flash" in p for p in glm_base)
    assert all("glm_5_3_flash" in p for p in glm_flash)
    # Multi-node cases are present and scheduled; qwen3_ffn_prefetch belongs to Qwen3-8B.
    for key in ("deepseek-v4-flash", "deepseek-v4-pro", "deepseek-v4.1-flash", "glm-5.3", "glm-5.3-flash", "kimi-k3", "qwen3.5-397b"):
        assert any(i["multi_node"] and i["scheduled"] for i in blocks[key]["items"]), key
    assert any(
        i["path"].endswith("test_npu_qwen3_ffn_prefetch.py") and i["scheduled"]
        for i in blocks["qwen3-8b"]["items"]
    )
    assert blocks["qwen3-8b"]["not_scheduled"] >= 3
    assert blocks["glm-5.3"]["not_scheduled"] >= 1
