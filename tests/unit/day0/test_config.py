"""Day-0 configuration loading, validation and pending-state derivation."""

from __future__ import annotations

from pathlib import Path

import pytest

from collector.day0.config import (
    DEFAULT_INCLUDE_WORKFLOWS,
    Day0ConfigError,
    load_config,
    parse_config_dict,
)
from tests.unit.day0.support import REAL_CONFIG_PATH, base_config, model


def test_shipped_config_is_provisional_and_pending():
    config = load_config(REAL_CONFIG_PATH)
    assert config.version == 1
    assert config.timezone == "Asia/Shanghai"
    # P-10 provisional list of the 13 models with dedicated CI tests in the 3 workflows.
    assert len(config.models) == 13
    assert config.models_provisional is True
    assert config.model_list_pending is True  # final P-01 still pending
    assert [m["name"] for m in config.models] == [
        "DeepSeek-V4 Flash",
        "DeepSeek-V4 Pro",
        "DeepSeek-V4.1 Flash",
        "GLM-5.3",
        "GLM-5.3 Flash",
        "GLM-5 Top64 pruned",
        "GLM-5.2",
        "Kimi-K3",
        "Qwen3.6-27B",
        "Qwen3.6-35B-A3B",
        "Qwen3.5-397B",
        "Qwen3-8B",
        "MoonshotAI Moonlight-16B-A3B",
    ]
    assert [m["family"] for m in config.models] == [
        "DeepSeek",
        "DeepSeek",
        "DeepSeek",
        "GLM",
        "GLM",
        "GLM",
        "GLM",
        "Kimi",
        "Qwen",
        "Qwen",
        "Qwen",
        "Qwen",
        "MoonshotAI",
    ]
    assert len({m["key"] for m in config.models}) == 13
    # P-02 answered: workflows are confirmed; P-09/P-03 remain pending; P-10 is
    # recorded in copy/rules but P-01/P-09/P-03 remain the API pending keys.
    assert config.workflows_pending is False
    assert config.required_cells_pending is True  # P-09 formal pending (P-11 provisional rule)
    assert config.required_rule == "model_hw_p11"
    assert config.required_cells_provisional is True
    assert config.checkpoint_source_pending is True
    assert config.pending_keys() == ("model_list", "required_cells", "checkpoint_source")
    assert config.window_days == 14
    assert config.include_workflows == DEFAULT_INCLUDE_WORKFLOWS
    assert config.include_workflows == (
        "nightly-test-npu.yml",
        "nightly-pr-test-npu.yml",
        "pr-test-npu.yml",
    )
    assert config.manual_workflows == ("full-test-npu.yml",)
    assert config.manual_policy == "separate_not_counted"
    assert config.recipe_root == "docs/src/snippets/configs"
    assert config.recipe_cache_dir == "cache/sglang"
    assert config.recipe_commit is None
    assert config.image_policy["ci_default_as_recipe"] is False
    assert config.image_policy["missing_label"] == "recipe 未声明"
    assert config.checkpoint_policy["links_only"] is True
    assert config.checkpoint_policy["verify_available"] is False
    assert config.checkpoint_policy["model_inventory_gate"] is False
    assert config.checkpoint_policy["runner_cache_shown"] is False

    details = config.pending_details()
    assert [item["id"] for item in details] == ["P-01", "P-09", "P-03"]
    assert [item["key"] for item in details] == [
        "model_list",
        "required_cells",
        "checkpoint_source",
    ]
    assert [item["label"] for item in details] == [
        "Model list",
        "Required recipe cells",
        "Checkpoint list/source",
    ]
    assert all(item["description"].strip() for item in details)
    assert all(item["current_handling"].strip() for item in details)
    assert all(item["status"] == "pending" for item in details)
    assert "workflows" not in [item["key"] for item in details]
    assert "P-02" not in [item["id"] for item in details]
    # P-10 is a provisional/workbook pending item, not a separate API key.
    assert "P-10" not in [item["id"] for item in details]
    p01 = details[0]
    assert "provisional" in p01["description"].lower()
    assert "P-10" in p01["description"]
    assert "Provisional list of 13 models" in p01["current_handling"]
    assert "P-10" in p01["current_handling"]
    assert "models_provisional: false" in p01["resolution"]

    p09 = details[1]
    assert p09["priority"] == "P0"
    assert "multiple recipe options" in p09["description"]
    assert "all static A3/A5 cells" in p09["description"]
    assert "4 unverified" in p09["description"]
    assert "runModes=python" in p09["description"]
    assert "14 recipes / 40 NPU cells" in p09["current_handling"]
    assert "36 verified / 4 unverified" in p09["current_handling"]
    assert "temporary P-11 rule" in p09["current_handling"]
    assert "model/submodel + hardware" in p09["current_handling"]
    assert "A2 is not excluded" in p09["current_handling"]
    assert "Matrix/required are provisional (P-11), not final." in p09["current_handling"]
    assert "required_cells_pending: false" in p09["resolution"]

    by_key = {m["key"]: m for m in config.models}
    expected_recipes = {
        "deepseek-v4-flash": ["docs/src/snippets/configs/deepseek-ai/deepseek-v4.jsx"],
        "deepseek-v4-pro": ["docs/src/snippets/configs/deepseek-ai/deepseek-v4.jsx"],
        "deepseek-v4.1-flash": ["docs/src/snippets/configs/deepseek-ai/deepseek-v4_1.jsx"],
        "glm-5.3": ["docs/src/snippets/configs/zai-org/glm-5.3.jsx"],
        "glm-5.3-flash": ["docs/src/snippets/configs/zai-org/glm-5.3-flash.jsx"],
        "glm-5.2": ["docs/src/snippets/configs/zai-org/glm-5.2.jsx"],
        "kimi-k3": ["docs/src/snippets/configs/moonshotai/kimi-k3.jsx"],
    }
    for key, recipe_paths in expected_recipes.items():
        assert by_key[key]["recipes"] == recipe_paths
    # No exact recipe exists for these six: leave recipes unset (do not guess).
    for key in (
        "glm-5-top64-pruned",
        "qwen3.6-27b",
        "qwen3.6-35b-a3b",
        "qwen3.5-397b",
        "qwen3-8b",
        "moonshotai-moonlight-16b-a3b",
    ):
        assert not by_key[key].get("recipes")
    assert sum(1 for m in config.models if m.get("recipes")) == 7

    # Multi-node cases are mapped by exact suite + case; direct suites as given.
    multi_node_cases = {
        (m["key"], entry["suite"], entry["case"])
        for m in config.models
        for entry in ((m.get("ci") or {}).get("suites") or [])
        if isinstance(entry, dict) and entry.get("case")
    }
    assert multi_node_cases == {
        ("deepseek-v4-flash", "multi-node-poc", "deepseek_v4_flash_w8a8_1p1d_16p_in128k_out1k_prefix90_20ms"),
        ("deepseek-v4-flash", "multi-node-poc", "deepseek_v4_flash_0731_w8a8_1p1d_16p_gpqa"),
        ("deepseek-v4-pro", "multi-node-poc", "deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa"),
        ("deepseek-v4.1-flash", "multi-node-poc-hicache", "test_npu_deepseek_v4_1_flash_1017_w4a8_1p1d_16p_mooncake"),
        ("glm-5.3", "multi-node-poc", "glm_5_3_w8a8_1p1d_32p_in128k_out1k_prefix90_20ms"),
        ("glm-5.3", "multi-node-poc-accuracy-odd-day", "glm_5_3_w8a8_1p1d_32p_dcp_gpqa"),
        ("glm-5.3", "multi-node-poc-accuracy-even-day", "glm_5_3_w8a8_1p1d_32p_pcp_gpqa"),
        ("glm-5.3", "multi-node-poc-hicache", "test_npu_glm_5_3_1p1d_16p_dcp_mooncake_dummy"),
        ("glm-5.3-flash", "multi-node-poc", "glm_5_3_flash_w8a8_1p1d_16p_in128k_out1k_prefix100_20ms"),
        ("glm-5.3-flash", "multi-node-poc", "glm_5_3_flash_w8a8_1p1d_16p_gpqa"),
        ("glm-5.3-flash", "multi-node-poc-hicache", "test_npu_glm_5_3_flash_w8a8_1p1d_16p_mooncake"),
        ("kimi-k3", "multi-node-mix-poc", "kimi_k3_w4a8_32p_gpqa"),
        ("kimi-k3", "multi-node-mix-poc", "kimi_k3_w4a8_32p_mix_in128k_out1_prefill"),
        ("kimi-k3", "multi-node-mix-poc", "kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix"),
        ("kimi-k3", "multi-node-poc-hicache", "test_npu_kimi_k3_1p1d_mooncake_dummy"),
        ("qwen3.5-397b", "multi-node-poc-hicache", "test_npu_qwen3_5_397b_w4a8_1p1d_16p_mooncake"),
    }
    # P-11 dedicated/shared split: suites decide pass/fail; shared_suites are
    # coverage only. 22 dedicated / 14 shared (36 total); manual full-* never mapped.
    direct_dedicated = {
        m["key"]: [entry for entry in ((m.get("ci") or {}).get("suites") or []) if isinstance(entry, str)]
        for m in config.models
    }
    shared = {
        m["key"]: list((m.get("ci") or {}).get("shared_suites") or [])
        for m in config.models
    }
    assert direct_dedicated == {
        "deepseek-v4-flash": [],
        "deepseek-v4-pro": [],
        "deepseek-v4.1-flash": ["extra-a-test-npu"],
        "glm-5.3": [],
        "glm-5.3-flash": [],
        "glm-5-top64-pruned": ["nightly-acc-test-16-npu-a3"],
        "glm-5.2": [],
        "kimi-k3": [],
        "qwen3.6-27b": ["nightly-perf-test-4-npu-a3"],
        "qwen3.6-35b-a3b": [],
        "qwen3.5-397b": ["nightly-perf-test-16-npu-a3", "extra-c-perf-test-16-npu-a3"],
        "qwen3-8b": [],
        "moonshotai-moonlight-16b-a3b": ["extra-c-acc-test-2-npu-a3"],
    }
    assert shared == {
        "deepseek-v4-flash": ["nightly-acc-test-4-npu-a5", "extra-c-acc-test-16-npu-a3"],
        "deepseek-v4-pro": [],
        "deepseek-v4.1-flash": [],
        "glm-5.3": [],
        "glm-5.3-flash": [],
        "glm-5-top64-pruned": ["extra-c-acc-test-16-npu-a3"],
        "glm-5.2": ["nightly-test-2-npu-a3", "extra-b-test-2-npu-a3"],
        "kimi-k3": [],
        "qwen3.6-27b": ["nightly-perf-test-2-npu-a3", "nightly-acc-test-2-npu-a3", "extra-c-perf-test-2-npu-a3"],
        "qwen3.6-35b-a3b": ["nightly-perf-test-2-npu-a3", "nightly-acc-test-2-npu-a3", "extra-c-perf-test-2-npu-a3"],
        "qwen3.5-397b": [],
        "qwen3-8b": ["nightly-test-8-npu-a3", "extra-b-test-8-npu-a3"],
        "moonshotai-moonlight-16b-a3b": ["nightly-acc-test-2-npu-a3"],
    }
    dedicated_count = sum(
        len((m.get("ci") or {}).get("suites") or []) for m in config.models
    )
    shared_count = sum(len((m.get("ci") or {}).get("shared_suites") or []) for m in config.models)
    assert (dedicated_count, shared_count) == (22, 14)
    all_suites = [
        entry if isinstance(entry, str) else entry["suite"]
        for m in config.models
        for entry in ((m.get("ci") or {}).get("suites") or [])
        + ((m.get("ci") or {}).get("shared_suites") or [])
    ]
    assert len(all_suites) == 36
    assert not any(suite.startswith("full-") for suite in all_suites)
    # Shared-only models have no dedicated suites.
    for key in ("glm-5.2", "qwen3.6-35b-a3b", "qwen3-8b"):
        assert not (by_key[key].get("ci") or {}).get("suites")
        assert (by_key[key].get("ci") or {}).get("shared_suites")
    # Flash A5 and Top64 extra-c are shared coverage only; A3 multi-node cases
    # and the dedicated perf/acc suites stay in suites.
    flash_suites = (by_key["deepseek-v4-flash"].get("ci") or {}).get("suites") or []
    assert len(flash_suites) == 2 and all(isinstance(e, dict) and e["suite"] == "multi-node-poc" for e in flash_suites)

    # Cookbook page URLs (docs.sglang.io) vs GitHub recipe source; Moonlight has
    # no cookbook page (null).
    expected_cookbook = {
        "deepseek-v4-flash": "https://docs.sglang.io/cookbook/autoregressive/DeepSeek/DeepSeek-V4",
        "deepseek-v4-pro": "https://docs.sglang.io/cookbook/autoregressive/DeepSeek/DeepSeek-V4",
        "deepseek-v4.1-flash": "https://docs.sglang.io/cookbook/autoregressive/DeepSeek/DeepSeek-V4_1",
        "glm-5.3": "https://docs.sglang.io/cookbook/autoregressive/GLM/GLM-5.3",
        "glm-5.3-flash": "https://docs.sglang.io/cookbook/autoregressive/GLM/GLM-5.3-Flash",
        "glm-5-top64-pruned": "https://docs.sglang.io/cookbook/autoregressive/GLM/GLM-5",
        "glm-5.2": "https://docs.sglang.io/cookbook/autoregressive/GLM/GLM-5.2",
        "kimi-k3": "https://docs.sglang.io/cookbook/autoregressive/Moonshotai/Kimi-K3",
        "qwen3.6-27b": "https://docs.sglang.io/cookbook/autoregressive/Qwen/Qwen3.6",
        "qwen3.6-35b-a3b": "https://docs.sglang.io/cookbook/autoregressive/Qwen/Qwen3.6",
        "qwen3.5-397b": "https://docs.sglang.io/cookbook/autoregressive/Qwen/Qwen3.5",
        "qwen3-8b": "https://docs.sglang.io/cookbook/autoregressive/Qwen/Qwen3",
        "moonshotai-moonlight-16b-a3b": None,
    }
    assert {m["key"]: m.get("cookbook_url") for m in config.models} == expected_cookbook
    # P-11 submodel filter: only DeepSeek-V4 Flash/Pro restrict recipe cell
    # variants (flash-official / pro-official); other models are unchanged.
    by_key_models = {m["key"]: m for m in config.models}
    assert by_key_models["deepseek-v4-flash"]["recipe_variants"] == ["flash-official"]
    assert by_key_models["deepseek-v4-pro"]["recipe_variants"] == ["pro-official"]
    assert all(
        "recipe_variants" not in m
        for key, m in by_key_models.items()
        if key not in ("deepseek-v4-flash", "deepseek-v4-pro")
    )
    assert all(
        m.get("cookbook_url") is None or m["cookbook_url"].startswith("https://docs.sglang.io/cookbook/")
        for m in config.models
    )
    # Registered NPU tests policy + per-model path aliases (basename tokens).
    assert config.tests_policy == {
        "root": "test/registered/npu",
        "multi_node_workflow": ".github/workflows/nightly-test-npu.yml",
        "scheduled_prefixes": ["nightly-", "extra-"],
        "manual_prefixes": ["full-"],
        "include_full_manual": True,
    }
    assert all(m.get("tests") for m in config.models)
    tests_by_key = {m["key"]: m["tests"] for m in config.models}
    assert tests_by_key["deepseek-v4-flash"] == {
        "base_aliases": ["deepseek-v4", "dsv4"],
        "variant_tokens": ["flash"],
        "sibling_tokens": ["pro"],
    }
    assert tests_by_key["glm-5.3"]["exclude_after"] == ["flash"]
    assert tests_by_key["glm-5.3-flash"]["variant_aliases"] == ["glm-5.3-flash", "glm5.3-flash"]
    assert tests_by_key["glm-5.2"]["aliases"] == ["glm-5.2", "glm5.2", "glm52"]
    assert tests_by_key["kimi-k3"]["aliases"] == [
        "kimi-k3",
        "kimi_k3",
        "kimi k3",
        "kimi-k3.1",
        "kimi_k3.1",
    ]
    assert "kimi" not in tests_by_key["kimi-k3"]["aliases"]  # K2.6/VL tests excluded
    assert tests_by_key["qwen3.5-397b"]["aliases"] == ["qwen3_5_397b", "qwen3-5-397b", "qwen3.5-397b"]
    assert "qwen3_5" not in tests_by_key["qwen3.5-397b"]["aliases"]  # Qwen3.5-9B excluded
    assert "qwen3_ffn_prefetch" in tests_by_key["qwen3-8b"]["aliases"]
    assert tests_by_key["qwen3.6-27b"]["base_aliases"] == ["qwen3.6", "qwen-3.6", "qwen3_6"]
    assert tests_by_key["qwen3.6-27b"]["variant_tokens"] == ["27b"]
    assert tests_by_key["qwen3.6-27b"]["sibling_tokens"] == ["35b", "a3b"]
    assert tests_by_key["qwen3.6-35b-a3b"]["sibling_tokens"] == ["27b"]

    # Day-0 NPU PR attribution policy (approved 2026-12-26).
    assert config.prs_policy == {
        "source": "npu-prs",
        "identity": "label:npu",
        "merged_snapshot": "api/npu-prs/merged-trend.json",
        "open_snapshot": "api/npu-prs/open.json",
        "window_days": 365,
        "day0_flag": "skip",
        "revert_badge": True,
    }
    # Every provisional model carries title-alias config; hidden/extra models have
    # no rows or aliases (diffusion/hidden titles cannot leak into these 13).
    assert all(m.get("prs") for m in config.models)
    prs_by_key = {m["key"]: m["prs"] for m in config.models}
    assert prs_by_key["deepseek-v4-flash"] == {
        "base_aliases": ["deepseek-v4", "dsv4"],
        "variant_tokens": ["flash"],
        "sibling_tokens": ["pro"],
    }
    assert prs_by_key["deepseek-v4-pro"]["variant_tokens"] == ["pro"]
    assert prs_by_key["deepseek-v4.1-flash"]["aliases"] == [
        "deepseek-v4.1",
        "deepseek-v4_1",
        "dsv4.1",
        "dsv41",
        "v4.1",
    ]
    assert prs_by_key["glm-5.3"]["exclude_after"] == ["flash"]
    assert prs_by_key["glm-5.3-flash"]["variant_aliases"] == ["glm-5.3-flash", "glm5.3-flash"]
    assert prs_by_key["glm-5-top64-pruned"]["aliases"] == [
        "glm-5-top64",
        "glm5-top64",
        "glm-5 top64",
        "glm5 top64",
    ]
    assert "top64" not in prs_by_key["glm-5-top64-pruned"]["aliases"]
    assert prs_by_key["kimi-k3"]["aliases"][0] == "kimi"
    assert prs_by_key["kimi-k3"]["context_aliases"] == [{"alias": "k3.1", "requires": ["kimi"]}]
    assert prs_by_key["qwen3.6-27b"]["variant_tokens"] == ["27b"]
    assert prs_by_key["qwen3.6-27b"]["sibling_tokens"] == ["35b", "a3b"]
    assert prs_by_key["qwen3.6-35b-a3b"]["sibling_tokens"] == ["27b"]
    assert prs_by_key["qwen3-8b"]["aliases"] == ["qwen3-8b", "qwen3_8b", "qwen3 8b"]
    assert prs_by_key["moonshotai-moonlight-16b-a3b"]["aliases"] == [
        "moonlight",
        "moonlight-16b-a3b",
    ]

    assert config.workflow_groups["nightly-test-npu.yml"] == "nightly"
    assert config.workflow_groups["pr-test-npu.yml"] == "pr"
    assert config.workflow_aliases["npu_nightly"] == "nightly-test-npu.yml"


def test_models_provisional_keeps_model_list_pending_while_rows_exist():
    raw = base_config(
        [model("demo", "Demo", "Demo", ci={"suites": ["suite-a"]})],
        models_provisional=True,
        required_cells_pending=True,
        checkpoint_source_pending=False,
    )
    config = parse_config_dict(raw)
    assert len(config.models) == 1
    assert config.models_provisional is True
    assert config.model_list_pending is True
    assert config.pending_keys() == ("model_list", "required_cells")
    assert [item["id"] for item in config.pending_details()] == ["P-01", "P-09"]
    # Without the provisional flag a configured list resolves P-01.
    resolved = parse_config_dict(
        base_config(
            [model("demo", "Demo", "Demo")],
            required_cells_pending=False,
            checkpoint_source_pending=False,
        )
    )
    assert resolved.model_list_pending is False
    assert resolved.pending_keys() == ()


def test_pending_keys_are_derived_from_state_not_stale_yaml_entries():
    raw = base_config(
        [model("demo", "Demo", "Demo", ci={"suites": ["suite-a"]})],
        required_cells_pending=False,
        checkpoint_source_pending=False,
    )
    raw["pending"] = [
        {"id": "P-01", "key": "model_list", "label": "Model list"},
        {"id": "P-09", "key": "required_cells", "label": "Required recipe cells"},
        {"id": "P-03", "key": "checkpoint_source", "label": "Checkpoints"},
    ]
    config = parse_config_dict(raw)
    assert config.pending_keys() == ()
    assert config.pending_details() == []


def test_models_present_removes_only_model_list_pending():
    raw = base_config(
        [model("demo", "Demo", "Demo")],
        required_cells_pending=True,
        checkpoint_source_pending=True,
    )
    config = parse_config_dict(raw)
    assert config.model_list_pending is False
    assert config.pending_keys() == ("required_cells", "checkpoint_source")
    assert [item["key"] for item in config.pending_details()] == [
        "required_cells",
        "checkpoint_source",
    ]
    # Default copy is generated when the YAML does not provide pending items.
    details = config.pending_details()
    assert [item["id"] for item in details] == ["P-09", "P-03"]
    assert details[0]["label"] == "Required recipe cells"
    assert "multiple recipe options" in details[0]["description"]
    assert "14 recipes / 40 NPU cells" in details[0]["current_handling"]
    assert details[1]["label"] == "Checkpoint list/source"


def test_workflows_are_no_longer_a_pending_key_even_if_legacy_flag_is_set():
    raw = base_config(
        [model("demo", "Demo", "Demo")],
        required_cells_pending=False,
        checkpoint_source_pending=False,
    )
    raw["status"]["workflows_pending"] = True
    raw["pending"] = [{"id": "P-02", "key": "workflows", "label": "Workflows"}]
    config = parse_config_dict(raw)
    assert config.workflows_pending is True  # parsed metadata only
    assert config.pending_keys() == ()
    assert config.pending_details() == []


def test_required_rule_p11_defaults_and_legacy_mode():
    raw = base_config([])
    raw.pop("required_rule", None)
    raw.pop("required_cells_provisional", None)
    config = parse_config_dict(raw)
    assert config.required_rule == "model_hw_p11"
    assert config.required_cells_provisional is True
    assert config.required_cells_pending is True

    legacy = base_config([], required_rule="quant_cell_p09")
    config_legacy = parse_config_dict(legacy)
    assert config_legacy.required_rule == "quant_cell_p09"
    assert config_legacy.required_cells_provisional is False

    explicit = base_config([], required_rule="model_hw_p11")
    explicit["required_cells_provisional"] = False
    assert parse_config_dict(explicit).required_cells_provisional is False

    for bad in ("amd_quant_cell", "", 3, "MODEL_HW_P11"):
        data = base_config([])
        data["required_rule"] = bad
        with pytest.raises(Day0ConfigError, match="required_rule"):
            parse_config_dict(data)
    bad_flag = base_config([])
    bad_flag["required_cells_provisional"] = "yes"
    with pytest.raises(Day0ConfigError, match="required_cells_provisional"):
        parse_config_dict(bad_flag)


def test_required_cells_pending_defaults_true_and_can_be_disabled():
    default_config = parse_config_dict({"version": 1, "models": []})
    assert default_config.required_cells_pending is True
    assert "required_cells" in default_config.pending_keys()
    disabled = parse_config_dict(
        {
            "version": 1,
            "models": [{"key": "k", "name": "N", "family": "F"}],
            "required_cells_pending": False,
        }
    )
    assert disabled.required_cells_pending is False
    assert "required_cells" not in disabled.pending_keys()


def test_models_schema_accepts_explicit_recipes_and_ci_mapping():
    raw = base_config(
        [
            model(
                "deepseek-v4.1",
                "DeepSeek-V4.1",
                "DeepSeek",
                variants="Flash",
                aliases=["DeepSeek-V4.1-Flash"],
                recipes=["docs/src/snippets/configs/deepseek-ai/deepseek-v4_1.jsx"],
                ci={
                    "suites": [
                        "nightly-test-1-npu-a3",
                        {
                            "suite": "nightly-test-2-npu-a3",
                            "hw": "a3",
                            "variant": "flash-1017",
                            "quant": "w8a8",
                            "strategy": "balanced",
                            "nodes": "single",
                        },
                    ],
                    "shared_suites": ["extra-a-test-npu"],
                },
                checkpoints=[
                    {
                        "source": "huggingface",
                        "id": "deepseek-ai/DeepSeek-V4.1-Flash",
                        "url": "https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash",
                        "status": "unverified",
                    }
                ],
            )
        ]
    )
    config = parse_config_dict(raw)
    assert len(config.models) == 1
    assert config.models[0]["variants"] == "Flash"
    assert config.models[0]["ci"]["shared_suites"] == ["extra-a-test-npu"]


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        ({}, "version"),
        ({"version": 0}, "version"),
        ({"version": 1, "models": "nope"}, "models"),
        ({"version": 1, "models": [{"key": "k", "name": "N"}]}, "family"),
        (
            {
                "version": 1,
                "models": [
                    {"key": "k", "name": "A", "family": "F"},
                    {"key": "k", "name": "B", "family": "F"},
                ],
            },
            "duplicate model key",
        ),
        ({"version": 1, "status": {"window_days": 0}}, "window_days"),
        (
            {"version": 1, "status": {"include_workflows": [""]}},
            "include_workflows",
        ),
        (
            {"version": 1, "status": {"workflow_groups": {"a.yml": 1}}},
            "workflow_groups",
        ),
        ({"version": 1, "status": {"workflows_pending": "yes"}}, "workflows_pending"),
        ({"version": 1, "required_cells_pending": "yes"}, "required_cells_pending"),
        ({"version": 1, "models_provisional": "yes"}, "models_provisional"),
        ({"version": 1, "prs": {"identity": "title-tag"}}, "prs.identity"),
        (
            {"version": 1, "models": [{"key": "k", "name": "N", "family": "F", "cookbook_url": "ftp://x"}]},
            "cookbook_url",
        ),
        ({"version": 1, "tests": {"root": ""}}, "tests.root"),
        (
            {"version": 1, "models": [{"key": "k", "name": "N", "family": "F", "recipe_variants": "flash-official"}]},
            "recipe_variants",
        ),
        (
            {"version": 1, "models": [{"key": "k", "name": "N", "family": "F", "recipe_variants": [1]}]},
            "recipe_variants",
        ),
        (
            {"version": 1, "models": [{"key": "k", "name": "N", "family": "F", "tests": {"base_aliases": [1]}}]},
            "tests.base_aliases",
        ),
        ({"version": 1, "prs": {"day0_flag": "count"}}, "prs.day0_flag"),
        ({"version": 1, "prs": {"revert_badge": "yes"}}, "prs.revert_badge"),
        ({"version": 1, "prs": {"window_days": 0}}, "prs.window_days"),
        (
            {
                "version": 1,
                "models": [
                    {"key": "k", "name": "N", "family": "F", "prs": {"aliases": [1]}}
                ],
            },
            "prs.aliases",
        ),
        (
            {
                "version": 1,
                "models": [
                    {
                        "key": "k",
                        "name": "N",
                        "family": "F",
                        "prs": {"context_aliases": [{"alias": "k3.1", "requires": "kimi"}]},
                    }
                ],
            },
            "prs.context_aliases[0].requires",
        ),
        ({"version": 1, "pending": [{"id": "P-01"}]}, "pending[0].key"),
        (
            {
                "version": 1,
                "models": [
                    {"key": "k", "name": "N", "family": "F", "ci": {"suites": [1]}}
                ],
            },
            "suites",
        ),
    ],
)
def test_invalid_configs_raise_actionable_errors(raw: dict, fragment: str):
    with pytest.raises(Day0ConfigError) as excinfo:
        parse_config_dict(raw)
    assert fragment in str(excinfo.value)


def test_load_config_reports_missing_and_corrupt_files(tmp_path: Path):
    missing = tmp_path / "nope.yml"
    with pytest.raises(Day0ConfigError, match="not found"):
        load_config(missing)

    corrupt = tmp_path / "corrupt.yml"
    corrupt.write_text("version: [unclosed\n", encoding="utf-8")
    with pytest.raises(Day0ConfigError, match="invalid YAML"):
        load_config(corrupt)

    empty = tmp_path / "empty.yml"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(Day0ConfigError, match="empty"):
        load_config(empty)
