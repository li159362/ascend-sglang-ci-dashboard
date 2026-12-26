"""Day-0 collector service tests: pending document, failure modes and status rules."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from collector.day0.config import load_config
from collector.day0.recipes import build_catalog
from collector.day0.service import STATUS_ENUM, collect_day0
from tests.unit.day0.support import (
    DEEPSEEK_PATH,
    FIXTURE_COMMIT,
    FIXTURE_CONFIGS,
    GLM_PATH,
    NOW,
    NOW_ISO,
    REAL_CONFIG_PATH,
    REAL_DATA_DIR,
    REAL_RECIPE_ROOT,
    base_config,
    ci_job,
    model,
    pending_config,
    write_fixture_data,
    write_prs_snapshot,
)

DEEPSEEK_MODEL = {
    "key": "deepseek-v4.1",
    "name": "DeepSeek-V4.1",
    "family": "DeepSeek",
    "variants": "Flash",
    "recipes": [DEEPSEEK_PATH],
}
GLM_MODEL = {
    "key": "glm-5.1",
    "name": "GLM-5.1",
    "family": "GLM",
    "recipes": [GLM_PATH],
}


def _run(
    tmp_path: Path,
    config: Any,
    *,
    jobs: list[dict[str, Any]] | None = None,
    data_dir: Path | None = None,
    site_dir: Path | None = None,
    prs: Any = None,
):
    data = data_dir if data_dir is not None else write_fixture_data(tmp_path)
    site = site_dir if site_dir is not None else tmp_path / "site"
    # Default: an available empty NPU PR snapshot (no warning). Tests for the
    # missing-snapshot path pass prs=False; PR tests pass {"merged":..., "open":...}.
    if prs is not False and not (site / "api" / "npu-prs").is_dir():
        if isinstance(prs, dict):
            write_prs_snapshot(
                site,
                merged=prs.get("merged", []),
                open_prs=prs.get("open", []),
                start=prs.get("start", "2025-12-26"),
                end=prs.get("end", "2026-12-25"),
            )
        else:
            write_prs_snapshot(site)
    document = collect_day0(None, config, site, data, NOW, ci_jobs=jobs)
    return document, site, data


def _read_published(site: Path) -> dict[str, Any]:
    return json.loads((site / "api" / "day0" / "status.json").read_text(encoding="utf-8"))


def _model(document: dict[str, Any], key: str) -> dict[str, Any]:
    return next(record for record in document["models"] if record["key"] == key)


# ---------------------------------------------------------------------------
# Pending document (the shipped v1 state)
# ---------------------------------------------------------------------------


def test_pending_document_matches_contract_and_is_published_atomically(tmp_path: Path):
    # Empty model list (shipped config now carries the provisional P-10 list, so
    # this covers the honest all-pending state separately).
    config = pending_config()
    document, site, _data = _run(tmp_path, config)

    published_path = site / "api" / "day0" / "status.json"
    assert published_path.is_file()
    assert _read_published(site) == document
    assert sorted(path.name for path in published_path.parent.iterdir()) == ["status.json"]

    assert document["schema_version"] == "0.1"
    assert document["generated_at"] == NOW_ISO
    assert document["timezone"] == "Asia/Shanghai"
    assert document["source"] == {
        "repo": "sgl-project/sglang",
        "commit": FIXTURE_COMMIT,
        "collected_by": "collector-cli",
    }
    assert document["degraded"] is False
    assert document["warnings"] == []
    assert document["available"] is False
    assert document["models_provisional"] is False
    assert document["models"] == []
    assert document["families"] == []
    assert document["statuses"] == list(STATUS_ENUM)
    assert document["signals"] == []
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]
    assert [item["id"] for item in document["pending_details"]] == ["P-01", "P-09", "P-03"]
    assert [item["key"] for item in document["pending_details"]] == document["pending"]
    assert all(item["description"].strip() for item in document["pending_details"])
    assert all(item["current_handling"].strip() for item in document["pending_details"])
    p09 = document["pending_details"][1]
    assert p09["label"] == "Required recipe cells"
    assert "multiple recipe options" in p09["description"]
    assert "14 recipes / 40 NPU cells" in p09["current_handling"]
    assert "36 verified / 4 unverified" in p09["current_handling"]
    assert "temporary P-11 rule" in p09["current_handling"]
    assert "A2 is not excluded" in p09["current_handling"]

    # Every summary value is unknown/pending, never a fake 0.
    summary = document["summary"]
    assert summary["models"] is None
    assert summary["by_status"] is None
    assert summary["with_ci"] is None
    assert summary["with_recipe"] is None
    assert summary["with_checkpoint"] is None
    assert summary["deployable"] is None
    assert summary["ci"] == {"jobs_passing": None, "jobs_rated": None, "pass_rate": None}
    assert summary["required_cells"] == {
        "covered": None,
        "missing": None,
        "total": None,
    }

    modules = document["modules"]
    assert modules["models"] == {"status": "pending", "pending": ["P-01"]}
    # P-02 is answered; with no model list CI is pending on P-01, not P-02.
    assert modules["ci"] == {"status": "pending", "pending": ["P-01"]}
    assert modules["recipes"] == {"status": "ready", "pending": ["P-09"]}
    assert modules["required_cells"] == {"status": "pending", "pending": ["P-09"]}
    assert modules["checkpoints"] == {"status": "pending", "pending": ["P-03"]}
    assert modules["signals"]["status"] == "pending"
    assert modules["deployment"]["status"] == "pending"
    assert modules["prs"]["status"] == "pending"

    sources = document["sources"]
    assert sources["models_config_version"] == 1
    assert sources["recipe_commit"] == FIXTURE_COMMIT
    assert sources["recipe_repo"] == "sgl-project/sglang"
    assert sources["recipes_dir"] == "docs/src/snippets/configs"
    assert sources["recipes_parsed"] == 3
    assert sources["recipe_configs"] == 3
    assert sources["npu_cells"] == 14
    # P-02 answered: CI workflows are confirmed; data is not loaded while P-01
    # is pending and no CI warning/degraded state is raised.
    assert sources["ci_source"] == "nightly-ci"
    assert sources["ci_source_pending"] is False
    assert sources["ci_data_loaded"] is False
    assert sources["required_cells_pending"] is True
    assert sources["prs_source"] == "pending"
    assert sources["prs_source_pending"] is True
    assert sources["recipe_tree_url"] == (
        f"https://github.com/sgl-project/sglang/tree/{FIXTURE_COMMIT}/docs/src/snippets/configs"
    )

    parser = document["recipe_parser"]
    assert parser["status"] == "ready"
    assert parser["files_scanned"] == 3
    assert parser["recipes_parsed"] == 3
    assert parser["recipe_configs"] == 3
    assert parser["benchmark_files"] == 0
    assert parser["index_files"] == 0
    assert parser["parse_failures"] == 0
    assert parser["recipes_with_npu_cells"] == 3
    assert parser["npu_cells"] == 14
    assert parser["npu_cells_verified"] == 14
    assert parser["npu_cells_unverified"] == 0
    assert parser["npu_recipes_with_a3_image"] == 1
    assert parser["npu_recipes_with_a5_image"] == 0
    assert parser["checkpoint_candidates"] == 15
    assert parser["note"].startswith("Readiness only")
    assert "never added to the model list" in parser["note"]
    assert "The model list is pending (P-01)." in parser["note"]
    assert "Required-cell rules are pending (P-09)" in parser["note"]
    assert "all static A3/A5 cells are provisional" in parser["note"]
    assert parser["limitation_counts"] == {"dynamic_run_modes": 1}
    assert any("No recipe in the current corpus declares an explicit checkpoints" in note for note in parser["limitations"])

    rules = document["rules"]
    assert rules["status"]["window_days"] == 14
    assert rules["status"]["include_workflows"] == [
        "nightly-test-npu.yml",
        "nightly-pr-test-npu.yml",
        "pr-test-npu.yml",
    ]
    assert rules["status"]["manual_workflows"] == ["full-test-npu.yml"]
    assert rules["status"]["manual_policy"] == "separate_not_counted"
    assert rules["status"]["workflows_pending"] is False
    assert rules["status"]["mapping"] == "configured"
    assert rules["required_cells"] == {
        "pending": True,
        "provisional_basis": "all_static_a3_a5_cells_from_all_matched_recipes",
        "excludes": ["a2", "dynamic_no_static_cells"],
        "pending_id": "P-09",
    }
    assert rules["model_list"] == {
        "pending": True,
        "provisional": False,
        "pending_ids": ["P-01"],
        "provisional_pending_id": "P-10",
    }
    assert rules["image"]["ci_default_as_recipe"] is False
    assert rules["image"]["missing_label"] == "recipe 未声明"
    assert rules["checkpoint"]["links_only"] is True


@pytest.mark.skipif(
    not REAL_RECIPE_ROOT.is_dir(),
    reason="local sglang recipe cache is not present (data/cache/sglang)",
)
def test_real_run_provisional_models_recipe_readiness_and_missing_ci_source(tmp_path: Path):
    """Shipped config: 13 provisional rows + real recipe readiness; no runs => honest CI warning."""
    config = load_config(REAL_CONFIG_PATH)
    site = tmp_path / "site"
    document = collect_day0(None, config, site, REAL_DATA_DIR, NOW)
    assert (site / "api" / "day0" / "status.json").is_file()
    assert document["available"] is True
    assert document["models_provisional"] is True
    assert len(document["models"]) == 13
    # P-01 final, P-09 required cells and P-03 checkpoints remain pending.
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]
    assert [item["id"] for item in document["pending_details"]] == ["P-01", "P-09", "P-03"]
    assert document["rules"]["model_list"] == {
        "pending": True,
        "provisional": True,
        "pending_ids": ["P-01", "P-10"],
        "provisional_pending_id": "P-10",
    }
    # No Nightly run details and no NPU PR snapshot in the temp site: CI + PR
    # source warnings, statuses none (not pending for P-02), PR blocks pending
    # (never 0), and no fake zeros.
    assert document["degraded"] is True
    assert [warning["code"] for warning in document["warnings"]] == [
        "CI_SOURCE_MISSING",
        "PRS_SOURCE_MISSING",
    ]
    assert {record["status"] for record in document["models"]} == {"none"}
    assert document["modules"]["prs"] == {"status": "pending", "pending": []}
    assert document["sources"]["prs_source"] == "npu-prs"
    assert document["sources"]["prs_source_pending"] is True
    assert document["sources"]["prs_data_loaded"] is False
    assert all(record["prs"]["pending"] is True for record in document["models"])
    assert all(record["prs"]["total"] is None for record in document["models"])
    assert all(record["prs"]["merged"] is None for record in document["models"])
    assert all(record["prs"]["open"] is None for record in document["models"])
    assert all(record["prs"]["items"] == [] for record in document["models"])
    assert all(record["fields_status"]["prs"] == "pending" for record in document["models"])
    summary = document["summary"]
    assert summary["models"] == 13
    assert summary["by_status"]["none"] == 13
    assert summary["with_ci"] is None
    assert summary["with_recipe"] == 7
    assert summary["with_checkpoint"] is None
    assert summary["ci"] == {"jobs_passing": None, "jobs_rated": None, "pass_rate": None}
    # P-11 provisional: required units are computed even without CI data (unknown
    # status, never fake covered/missing); summary.required_cells is the integer
    # count of required model+hardware units; P-09 remains formally pending.
    assert document["required_rule"] == "model_hw_p11"
    assert document["required_cells_provisional"] is True
    assert summary["required_cells"] == 13
    assert summary["required_cells_detail"] == {
        "covered": 0,
        "missing": 0,
        "total": 13,
        "shared_only": 0,
        "passing": 0,
        "failing": 0,
        "not_required": 26,
        "provisional": True,
        "rule": "model_hw_p11",
    }
    assert summary["required_rule"] == "model_hw_p11"
    modules = document["modules"]
    assert modules["models"] == {"status": "pending", "pending": ["P-01"]}
    assert modules["ci"] == {"status": "unavailable", "pending": []}
    assert modules["recipes"] == {"status": "ready", "pending": ["P-09"]}
    assert modules["required_cells"] == {
        "status": "provisional",
        "pending": ["P-09"],
        "rule": "model_hw_p11",
        "formal_pending": True,
    }
    assert modules["checkpoints"] == {"status": "pending", "pending": ["P-03"]}
    assert modules["signals"]["status"] == "partial"

    assert len(document["source"]["commit"]) >= 7
    parser = document["recipe_parser"]
    assert parser["status"] == "ready"
    assert parser["files_scanned"] == 240
    assert parser["recipes_parsed"] == 240
    assert parser["recipe_configs"] == 185
    assert parser["benchmark_files"] == 54
    assert parser["index_files"] == 1
    assert parser["parse_failures"] == 0
    assert parser["recipes_with_npu_cells"] == 14
    assert parser["npu_cells"] == 40
    assert parser["npu_cells_verified"] == 36
    assert parser["npu_cells_unverified"] == 4
    assert parser["npu_recipes_with_a3_image"] == 11
    assert parser["npu_recipes_with_a5_image"] == 2
    assert parser["recipes_with_checkpoint_candidates"] == 87
    assert parser["checkpoint_candidates"] == 219
    assert parser["recipes_with_explicit_checkpoints"] == 0
    assert parser["hf_links"] == 0
    assert document["sources"]["recipes_parsed"] == 240
    assert document["sources"]["recipe_commit"] == document["source"]["commit"]
    assert "The model list is provisional (P-01 final / P-10 pending)" in parser["note"]
    assert "formal P-09 business confirmation is pending" in parser["note"]
    assert "temporary P-11 model+hardware rule" in parser["note"]
    assert "A2 not excluded" in parser["note"]
    assert document["sources"]["required_rule"] == "model_hw_p11"
    assert document["sources"]["required_cells_provisional"] is True
    assert document["sources"]["required_cells_computation_pending"] is False
    assert document["sources"]["required_cells_formal_pending"] is True
    assert document["sources"]["required_cells_pending"] is True
    assert document["rules"]["required_cells"]["rule"] == "model_hw_p11"
    assert document["rules"]["required_cells"]["formal_pending"] is True
    assert document["rules"]["required_cells"]["required_cells_provisional"] is True
    assert document["rules"]["required_cells"]["hardware_scope"] == ["a2", "a3", "a5"]
    # Cookbook page URL vs GitHub recipe source, and registered NPU tests.
    by_key_real = {record["key"]: record for record in document["models"]}
    assert by_key_real["deepseek-v4-flash"]["recipe"]["cookbook_url"] == (
        "https://docs.sglang.io/cookbook/autoregressive/DeepSeek/DeepSeek-V4"
    )
    assert by_key_real["deepseek-v4-flash"]["recipe"]["source_url"].startswith(
        "https://github.com/sgl-project/sglang/blob/"
    )
    assert by_key_real["deepseek-v4-flash"]["recipe"]["cookbook_url"] != by_key_real["deepseek-v4-flash"]["recipe"]["source_url"]
    assert by_key_real["glm-5-top64-pruned"]["recipe"]["cookbook_url"] == (
        "https://docs.sglang.io/cookbook/autoregressive/GLM/GLM-5"
    )
    assert by_key_real["glm-5-top64-pruned"]["recipe"]["source_url"] is None
    assert by_key_real["glm-5-top64-pruned"]["recipe"]["source_urls"] == []
    assert by_key_real["moonshotai-moonlight-16b-a3b"]["recipe"]["cookbook_url"] is None
    assert by_key_real["moonshotai-moonlight-16b-a3b"]["recipe"]["cookbook_urls"] == []
    assert document["modules"]["tests"] == {"status": "ready", "pending": []}
    assert document["sources"]["tests_source"] == "registered-npu-tests"
    assert document["sources"]["tests_source_pending"] is False
    assert document["sources"]["tests_data_loaded"] is True
    assert document["sources"]["tests_source_commit"] == document["source"]["commit"]
    assert document["sources"]["tests_multi_node_cases"] >= 16
    assert document["rules"]["tests"]["scheduled_prefixes"] == ["nightly-", "extra-"]
    assert all(record["tests"]["available"] is True and record["tests"]["pending"] is False for record in document["models"])
    all_test_paths = {item["path"] for record in document["models"] for item in record["tests"]["items"]}
    assert "test/registered/npu/accuracy/kimi_k2_6/test_npu_kimi_k2_6_w4a8_16p_in64k_out1k_100ms_aime25.py" not in all_test_paths
    assert "test/registered/npu/accuracy/qwen3_5_9b/test_npu_qwen3_5_9b_bf16_1p_gsm8k.py" not in all_test_paths
    assert "test/registered/npu/accuracy/test_npu_wan_mxfp4_projection.py" not in all_test_paths
    assert by_key_real["deepseek-v4-flash"]["tests"]["total"] >= 7
    assert by_key_real["qwen3.6-27b"]["tests"]["total"] >= 9
    assert by_key_real["qwen3-8b"]["tests"]["not_scheduled"] >= 3
    assert by_key_real["glm-5.3"]["tests"]["total"] == 5
    assert by_key_real["glm-5.3-flash"]["tests"]["total"] == 3

    # Seven models map an exact recipe; six have no exact recipe and honestly
    # report recipe missing (no guessed recipe).
    assert sum(1 for m in document["models"] if m["recipe"]["status"] == "matched") == 7
    assert sum(1 for m in document["models"] if m["recipe"]["status"] == "missing") == 6
    assert sum(1 for m in document["models"] if m["recipe"]["required_cells"]) == 7
    # No CI jobs in the temp site: required units are unknown (not pending/null
    # and not fake missing/covered); each matrix always has A2/A3/A5 hardware cells.
    assert all(cell["status"] == "unknown" for m in document["models"] for cell in m["recipe"]["required_cells"])
    assert all(
        [cell["hardware"] for cell in m["ci"]["hardware_matrix"]] == ["a2", "a3", "a5"]
        for m in document["models"]
    )
    assert all(
        m["ci"]["required_cells_pending"] is False
        and m["ci"]["required_rule"] == "model_hw_p11"
        and m["ci"]["required_cells_provisional"] is True
        for m in document["models"]
    )
    assert {
        m["key"]: m["ci"]["required_total"] for m in document["models"]
    } == {
        "deepseek-v4-flash": 2,
        "deepseek-v4-pro": 1,  # pro-official has A3 only; A5 flash-official is filtered out
        "deepseek-v4.1-flash": 2,
        "glm-5.3": 2,
        "glm-5.3-flash": 2,
        "glm-5-top64-pruned": 0,
        "glm-5.2": 2,
        "kimi-k3": 2,
        "qwen3.6-27b": 0,
        "qwen3.6-35b-a3b": 0,
        "qwen3.5-397b": 0,
        "qwen3-8b": 0,
        "moonshotai-moonlight-16b-a3b": 0,
    }
    # DeepSeek-V4 submodel filter (review fix): Flash keeps flash-official cells
    # (A3 modelslim + A5 fp8); Pro keeps pro-official A3 only, so A5 is filtered
    # out / not required (never "missing"); other models are unchanged.
    flash = by_key_real["deepseek-v4-flash"]
    pro = by_key_real["deepseek-v4-pro"]
    assert flash["recipe"]["required_variant_filter"] == ["flash-official"]
    assert pro["recipe"]["required_variant_filter"] == ["pro-official"]
    assert [c["variant"] for c in flash["recipe"]["cells"]] == ["flash-official", "flash-official"]
    assert [c["variant"] for c in pro["recipe"]["cells"]] == ["pro-official"]
    assert len(flash["recipe"]["ascend_cells_all"]) == 3
    assert len(pro["recipe"]["ascend_cells_all"]) == 3
    flash_cells = {c["hardware"]: c for c in flash["ci"]["hardware_matrix"]}
    pro_cells = {c["hardware"]: c for c in pro["ci"]["hardware_matrix"]}
    assert flash_cells["a3"]["required"] is True and flash_cells["a5"]["required"] is True
    assert {c["variant"] for c in flash_cells["a3"]["recipe_cells"]} == {"flash-official"}
    assert {c["variant"] for c in flash_cells["a5"]["recipe_cells"]} == {"flash-official"}
    assert {c["quant"] for c in flash_cells["a3"]["recipe_cells"]} == {"modelslim"}
    assert {c["quant"] for c in flash_cells["a5"]["recipe_cells"]} == {"fp8"}
    assert pro_cells["a3"]["required"] is True and pro_cells["a5"]["required"] is False
    assert {c["variant"] for c in pro_cells["a3"]["recipe_cells"]} == {"pro-official"}
    assert pro_cells["a5"]["status"] == "not_required"
    assert pro_cells["a5"]["recipe_status"] == "filtered_out"
    assert pro_cells["a5"]["recipe_cells_filtered_out"] == 1
    assert pro_cells["a5"]["recipe_excluded_reason"] == "variant_filter"
    assert [c["hardware"] for c in pro["recipe"]["required_cells"]] == ["a3"]
    assert [c["hardware"] for c in flash["recipe"]["required_cells"]] == ["a3", "a5"]
    for key in ("glm-5.3", "glm-5.3-flash", "glm-5.2", "kimi-k3"):
        assert not by_key_real[key]["recipe"]["required_variant_filter"], key
        assert by_key_real[key]["ci"]["required_total"] == 2, key


def test_provisional_models_render_rows_while_p01_p09_stay_pending(tmp_path: Path):
    models = [
        {
            **DEEPSEEK_MODEL,
            "ci": {"suites": ["ds-a3"]},
        },
        {
            **GLM_MODEL,
            "ci": {"suites": ["glm-a3"]},
        },
    ]
    config = base_config(
        models,
        models_provisional=True,
        required_cells_pending=True,
        checkpoint_source_pending=True,
    )
    jobs = [
        ci_job("ds-a3", hardware="a3", job_id=1, conclusion="success"),
        ci_job("glm-a3", hardware="a3", job_id=2, conclusion="failure"),
    ]
    document, site, _ = _run(tmp_path, config, jobs=jobs)
    assert document["available"] is True
    assert document["models_provisional"] is True
    assert len(document["models"]) == 2
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]
    assert [item["id"] for item in document["pending_details"]] == ["P-01", "P-09", "P-03"]
    p01 = document["pending_details"][0]
    assert "provisional" in p01["description"].lower()
    assert "P-10" in p01["description"]
    assert "provisional" in p01["current_handling"].lower()
    deep = _model(document, "deepseek-v4.1")
    glm = _model(document, "glm-5.1")
    # CI status/rows are computed (P-02 and P-01-provisional do not make them pending).
    assert deep["status"] == "passing"
    assert deep["ci"]["required_cells_pending"] is True
    assert {cell["status"] for cell in deep["recipe"]["required_cells"]} == {"pending"}
    assert glm["status"] == "failing"
    assert glm["status_detail"] == "1 of 1 model CI job failing (A3)"
    summary = document["summary"]
    assert summary["models"] == 2
    assert summary["by_status"]["passing"] == 1
    assert summary["by_status"]["failing"] == 1
    assert summary["with_ci"] == 2
    assert summary["with_recipe"] == 2
    assert summary["ci"] == {"jobs_passing": 1, "jobs_rated": 2, "pass_rate": 50.0}
    # P-09 pending: required-cell summary stays null even though rows/CI exist.
    assert summary["required_cells"] == {"covered": None, "missing": None, "total": None}
    modules = document["modules"]
    assert modules["models"] == {"status": "pending", "pending": ["P-01"]}
    assert modules["ci"] == {"status": "ready", "pending": []}
    assert modules["recipes"] == {"status": "ready", "pending": ["P-09"]}
    assert modules["required_cells"] == {"status": "pending", "pending": ["P-09"]}
    assert modules["checkpoints"] == {"status": "pending", "pending": ["P-03"]}
    assert modules["signals"]["status"] == "partial"
    assert document["rules"]["model_list"] == {
        "pending": True,
        "provisional": True,
        "pending_ids": ["P-01", "P-10"],
        "provisional_pending_id": "P-10",
    }
    assert "The model list is provisional (P-01 final / P-10 pending)" in document["recipe_parser"]["note"]
    assert "Required-cell rules are pending (P-09)" in document["recipe_parser"]["note"]
    # No coverage-gap signal while required cells are pending; failing CI still warns.
    assert [signal["type"] for signal in deep["signals"]] == ["missing_image"]
    assert {signal["type"] for signal in glm["signals"]} == {"ci_failing"}
    assert _read_published(site) == document


def test_multi_node_case_matching_is_exact_and_preserved(tmp_path: Path):
    model_cfg = {
        **DEEPSEEK_MODEL,
        "ci": {
            "suites": [
                {"suite": "multi-node-poc", "case": "case-a"},
                {"suite": "multi-node-poc", "case": "case-b"},
                {"suite": "multi-node-poc-hicache", "match": {"case": "hicache-x"}},
                "nightly-test-2-npu-a3",
            ]
        },
    }
    config = base_config([model_cfg], required_cells_pending=True)
    jobs = [
        ci_job("multi-node-poc", case="case-a", hardware=None, job_id=1, when="2026-12-20T10:00:00Z", conclusion="failure"),
        ci_job("multi-node-poc", case="case-a", hardware=None, job_id=2, when="2026-12-22T10:00:00Z", conclusion="success"),
        ci_job("multi-node-poc", case="case-b", hardware=None, job_id=3, when="2026-12-22T10:00:00Z", conclusion="failure"),
        ci_job("multi-node-poc", case="case-c-unmapped", hardware=None, job_id=4, when="2026-12-23T10:00:00Z", conclusion="failure"),
        ci_job("multi-node-poc", case=None, hardware=None, job_id=5, when="2026-12-23T10:00:00Z", conclusion="failure"),
        ci_job("multi-node-poc-hicache", case="hicache-x", hardware=None, job_id=6, when="2026-12-22T10:00:00Z", conclusion="success"),
        ci_job("nightly-test-2-npu-a3", hardware="a3", job_id=7, when="2026-12-22T10:00:00Z", conclusion="success"),
    ]
    document, _, _ = _run(tmp_path, config, jobs=jobs)
    record = _model(document, "deepseek-v4.1")
    # Only the three exact (suite, case) mappings match; unmapped/None cases are ignored.
    assert [(job["suite"], job["case"], job["verdict"]) for job in record["ci"]["jobs"]] == [
        ("multi-node-poc", "case-a", "passing"),
        ("multi-node-poc", "case-b", "failing"),
        ("multi-node-poc-hicache", "hicache-x", "passing"),
        ("nightly-test-2-npu-a3", None, "passing"),
    ]
    assert record["status"] == "failing"
    assert record["status_detail"] == "1 of 4 model CI jobs failing (A3)"
    assert record["ci"]["jobs_passed"] == 3
    assert record["ci"]["jobs_total"] == 4
    assert record["ci"]["jobs_observed"] == 4
    assert record["ci"]["jobs_failed"] == 1
    assert record["ci"]["pass_rate"] == 75.0
    # Case is preserved on the public job entries; multi-node jobs have no hardware.
    assert record["ci"]["jobs"][0]["hardware"] is None
    assert record["ci"]["jobs"][0]["case"] == "case-a"
    failing_signals = [signal for signal in record["signals"] if signal["type"] == "ci_failing"]
    assert len(failing_signals) == 1
    assert failing_signals[0]["count"] == 1


def test_cookbook_page_and_recipe_source_are_separate(tmp_path: Path):
    docs_url = "https://docs.sglang.io/cookbook/autoregressive/DeepSeek/DeepSeek-V4_1"
    models = [
        {
            **DEEPSEEK_MODEL,
            "cookbook_url": docs_url,
        },
        {
            **model("ghost", "Ghost", "Ghost"),
            "cookbook_url": "https://docs.sglang.io/cookbook/autoregressive/GLM/GLM-5",
        },
        model("moonlight", "Moonnight", "MoonshotAI"),
    ]
    config = base_config(models, required_cells_pending=True)
    document, _, _ = _run(tmp_path, config)
    by_key = {record["key"]: record for record in document["models"]}
    deep = by_key["deepseek-v4.1"]
    assert deep["recipe"]["status"] == "matched"
    assert deep["recipe"]["cookbook_url"] == docs_url
    assert deep["recipe"]["cookbook_urls"] == [docs_url]
    assert deep["recipe"]["source_url"] == deep["recipe"]["source_urls"][0]
    assert deep["recipe"]["source_url"].startswith("https://github.com/sgl-project/sglang/blob/")
    assert deep["recipe"]["source_url"].endswith("/docs/src/snippets/configs/deepseek-ai/deepseek-v4_1.jsx")
    assert deep["recipe"]["cookbook_url"] != deep["recipe"]["source_url"]
    assert deep["recipe"]["files"] == [DEEPSEEK_PATH]
    # Recipe missing but cookbook page exists: docs link still shown, no source.
    ghost = by_key["ghost"]
    assert ghost["recipe"]["status"] == "missing"
    assert ghost["recipe"]["cookbook_url"] == "https://docs.sglang.io/cookbook/autoregressive/GLM/GLM-5"
    assert ghost["recipe"]["cookbook_urls"] == [ghost["recipe"]["cookbook_url"]]
    assert ghost["recipe"]["source_url"] is None and ghost["recipe"]["source_urls"] == []
    # No cookbook page and no recipe: honest null/no cookbook page, no source.
    moon = by_key["moonlight"]
    assert moon["recipe"]["cookbook_url"] is None and moon["recipe"]["cookbook_urls"] == []
    assert moon["recipe"]["source_url"] is None and moon["recipe"]["source_urls"] == []


def test_missing_npu_tests_source_is_pending_with_warning_not_zero(tmp_path: Path):
    data_dir = write_fixture_data(tmp_path, with_tests=False)
    model_cfg = {
        **DEEPSEEK_MODEL,
        "ci": {"suites": ["ds-a3"]},
        "tests": {"aliases": ["deepseek-v4.1"]},
    }
    config = base_config([model_cfg], required_cells_pending=True)
    jobs = [ci_job("ds-a3", hardware="a3", job_id=1, conclusion="success")]
    document, site, _ = _run(tmp_path, config, data_dir=data_dir, jobs=jobs)
    assert document["available"] is True
    assert document["degraded"] is True
    codes = [warning["code"] for warning in document["warnings"]]
    assert codes == ["TESTS_SOURCE_MISSING"]
    record = _model(document, "deepseek-v4.1")
    tests = record["tests"]
    assert tests["available"] is False and tests["pending"] is True
    assert (tests["total"], tests["scheduled"], tests["not_scheduled"]) == (None, None, None)
    assert tests["items"] == []
    assert tests["note"] == "registered NPU test data unavailable"
    assert tests["source_commit"] == FIXTURE_COMMIT
    assert document["modules"]["tests"] == {"status": "pending", "pending": []}
    assert document["sources"]["tests_source"] == "registered-npu-tests"
    assert document["sources"]["tests_source_pending"] is True
    assert document["sources"]["tests_data_loaded"] is False
    # CI and PR attribution still work; required cells remain P-09 pending.
    assert record["status"] == "passing"
    assert record["prs"]["pending"] is True  # no PR alias config on this fixture model
    assert document["pending"] == ["required_cells"]
    assert _read_published(site) == document


def test_fixture_model_without_test_aliases_is_pending_not_zero(tmp_path: Path):
    config = base_config(
        [{**DEEPSEEK_MODEL, "ci": {"suites": ["ds-a3"]}}],
        required_cells_pending=False,
    )
    jobs = [ci_job("ds-a3", hardware="a3", job_id=1, conclusion="success")]
    document, _, _ = _run(tmp_path, config, jobs=jobs)
    record = _model(document, "deepseek-v4.1")
    tests = record["tests"]
    assert tests["available"] is True and tests["pending"] is True
    assert (tests["total"], tests["scheduled"], tests["not_scheduled"]) == (None, None, None)
    assert tests["items"] == []
    assert tests["note"] == "test path aliases are not configured for this model"
    assert document["degraded"] is False
    assert document["warnings"] == []


# ---------------------------------------------------------------------------
# Failure modes: config/source/commit/parse failures still write valid JSON
# ---------------------------------------------------------------------------


def test_missing_config_reports_warning_and_keeps_valid_pending_document(tmp_path: Path):
    data_dir = write_fixture_data(tmp_path)
    site = tmp_path / "site"
    document = collect_day0(
        None, tmp_path / "missing.yml", site, data_dir, NOW
    )
    assert (site / "api" / "day0" / "status.json").is_file()
    assert _read_published(site) == document
    assert document["available"] is False
    assert document["models"] == []
    assert document["degraded"] is True
    codes = [warning["code"] for warning in document["warnings"]]
    assert "CONFIG_LOAD_FAILED" in codes
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]
    assert [item["id"] for item in document["pending_details"]] == ["P-01", "P-09", "P-03"]
    assert document["pending_details"][0]["label"] == "Model list"
    assert document["pending_details"][1]["label"] == "Required recipe cells"
    assert "multiple recipe options" in document["pending_details"][1]["description"]
    # Recipe parsing still runs even when the model config is unavailable.
    assert document["recipe_parser"]["files_scanned"] == 3
    assert document["recipe_parser"]["npu_cells"] == 14
    assert document["summary"]["models"] is None


def test_corrupt_config_reports_warning_and_writes_valid_json(tmp_path: Path):
    data_dir = write_fixture_data(tmp_path)
    corrupt = tmp_path / "day0_models.yml"
    corrupt.write_text("version: [unclosed\n", encoding="utf-8")
    document, site, _ = _run(tmp_path, corrupt, data_dir=data_dir)
    assert document["available"] is False
    assert document["degraded"] is True
    assert any(w["code"] == "CONFIG_LOAD_FAILED" for w in document["warnings"])
    assert _read_published(site) == document
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]


def test_missing_recipe_source_is_actionable_without_commit_noise(tmp_path: Path):
    config = base_config(
        [],
        checkpoint_source_pending=True,
        recipe_commit=None,
        sources={
            "repo": "sgl-project/sglang",
            "recipe_cache_dir": "cache/sglang",
            "recipe_root": "does/not/exist",
            "recipe_commit": None,
        },
    )
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    document, site, _ = _run(tmp_path, config, data_dir=data_dir)
    assert document["available"] is False
    assert document["degraded"] is True
    codes = [warning["code"] for warning in document["warnings"]]
    assert codes == ["RECIPE_SOURCE_MISSING"]
    assert "data/cache/sglang" in document["warnings"][0]["message"]
    parser = document["recipe_parser"]
    assert parser["status"] == "unavailable"
    assert parser["files_scanned"] is None
    assert parser["npu_cells"] is None
    assert parser["limitations"]
    assert parser["error"]
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]
    assert _read_published(site) == document


def test_recipe_parse_failure_is_isolated_and_reported(tmp_path: Path):
    data_dir = write_fixture_data(tmp_path)
    config_root = data_dir / "cache" / "sglang" / "docs" / "src" / "snippets" / "configs"
    (config_root / "broken.jsx").write_text(
        'export const config = { modelName: "Broken", cells: [', encoding="utf-8"
    )
    document, site, _ = _run(tmp_path, pending_config(), data_dir=data_dir)
    assert document["degraded"] is True
    assert [warning["code"] for warning in document["warnings"]] == ["RECIPE_PARSE_FAILED"]
    assert "broken.jsx" in document["warnings"][0]["message"]
    parser = document["recipe_parser"]
    assert parser["status"] == "partial"
    assert parser["files_scanned"] == 4
    assert parser["parse_failures"] == 1
    assert parser["recipes_with_npu_cells"] == 3
    assert parser["npu_cells"] == 14
    assert _read_published(site) == document
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]


def test_unknown_commit_is_reported_when_source_is_parsed_without_git(tmp_path: Path):
    config = base_config(
        [],
        checkpoint_source_pending=True,
        recipe_commit=None,
    )
    document, site, _ = _run(tmp_path, config)
    assert document["degraded"] is True
    codes = [warning["code"] for warning in document["warnings"]]
    assert codes == ["RECIPE_COMMIT_UNKNOWN"]
    assert document["source"]["commit"] == ""
    assert document["sources"]["recipe_commit"] is None
    assert document["sources"]["recipe_tree_url"].endswith(
        "/main/docs/src/snippets/configs"
    )
    assert document["recipe_parser"]["status"] == "ready"
    assert _read_published(site) == document


# ---------------------------------------------------------------------------
# Status rules with a supplied model list and CI observations
# ---------------------------------------------------------------------------


def test_required_cells_pending_computes_ci_status_but_keeps_coverage_pending(tmp_path: Path):
    """P-02 is answered; P-09 keeps required-cell coverage pending/null, not CI status."""
    model_cfg = {
        **DEEPSEEK_MODEL,
        "ci": {"suites": ["ds-a3"]},
    }
    config = base_config(
        [model_cfg],
        required_cells_pending=True,
        checkpoint_source_pending=True,
    )
    jobs = [ci_job("ds-a3", hardware="a3", job_id=1, conclusion="success")]
    document, site, _ = _run(tmp_path, config, jobs=jobs)
    assert document["available"] is True
    assert document["pending"] == ["required_cells", "checkpoint_source"]
    assert [item["id"] for item in document["pending_details"]] == ["P-09", "P-03"]
    assert [item["key"] for item in document["pending_details"]] == [
        "required_cells",
        "checkpoint_source",
    ]
    record = _model(document, "deepseek-v4.1")
    # CI status/pass rate is computed (no longer pending for P-02) ...
    assert record["status"] == "passing"
    assert record["status_detail"] == "1 model CI job passing (A3)"
    assert record["fields_status"]["ci"] == "confirmed"
    assert record["fields_status"]["recipe"] == "confirmed"
    assert record["ci"]["mapping_status"] == "configured"
    assert record["ci"]["pass_rate"] == 100.0
    assert record["ci"]["jobs_passed"] == 1
    assert record["ci"]["jobs_total"] == 1
    assert [job["suite"] for job in record["ci"]["jobs"]] == ["ds-a3"]
    # ... but P-09 keeps all required-cell coverage pending and provisional.
    assert record["ci"]["required_cells_pending"] is True
    assert len(record["recipe"]["cells"]) == 4
    assert len(record["recipe"]["required_cells"]) == 4
    assert {cell["status"] for cell in record["recipe"]["required_cells"]} == {"pending"}
    assert record["ci"]["coverage_matrix"] == {
        "A3": {"w8a8": "pending", "w4a8": "pending"},
        "A5": {"fp4": "pending"},
    }
    # Missing image is still a deterministic recipe fact; no coverage-gap signal
    # is claimed while required cells are pending.
    assert [signal["type"] for signal in record["signals"]] == ["missing_image"]
    assert record["signals"][0]["severity"] == "info"
    assert record["recipe"]["image"]["a3"]["source"] == "unknown"
    assert record["recipe"]["image"]["a3"]["note"] == "recipe 未声明"

    summary = document["summary"]
    assert summary["models"] == 1
    assert summary["by_status"]["passing"] == 1
    assert summary["by_status"]["pending"] == 0
    assert summary["with_ci"] == 1
    assert summary["with_recipe"] == 1
    assert summary["with_checkpoint"] is None
    assert summary["deployable"] is None
    assert summary["ci"] == {"jobs_passing": 1, "jobs_rated": 1, "pass_rate": 100.0}
    assert summary["required_cells"] == {
        "covered": None,
        "missing": None,
        "total": None,
    }
    modules = document["modules"]
    assert modules["models"] == {"status": "ready", "pending": []}
    assert modules["ci"] == {"status": "ready", "pending": []}
    assert modules["recipes"] == {"status": "ready", "pending": ["P-09"]}
    assert modules["required_cells"] == {"status": "pending", "pending": ["P-09"]}
    assert modules["checkpoints"] == {"status": "pending", "pending": ["P-03"]}
    assert modules["signals"]["status"] == "partial"
    assert "model list comes from config/day0_models.yml" in document["recipe_parser"]["note"]
    assert "Required-cell rules are pending (P-09)" in document["recipe_parser"]["note"]
    assert document["rules"]["required_cells"]["pending"] is True
    assert "workflows" not in document["pending"]
    assert _read_published(site) == document


def test_passing_and_failing_rules_use_latest_windowed_dedicated_jobs(tmp_path: Path):
    models = [
        {
            **DEEPSEEK_MODEL,
            "ci": {"suites": ["ds-a3"], "shared_suites": ["shared"]},
        },
        {**GLM_MODEL, "ci": {"suites": ["glm-a3"]}},
    ]
    config = base_config(models)
    jobs = [
        # DeepSeek: old pass outside the 14-day window, newer failing run, then
        # the newest run passes -> passing; manual/unknown/future runs ignored.
        ci_job("ds-a3", when="2026-12-01T00:00:00Z", job_id=1, conclusion="success"),
        ci_job("ds-a3", when="2026-12-20T10:00:00Z", job_id=2, conclusion="failure"),
        ci_job("ds-a3", when="2026-12-22T10:00:00Z", job_id=3, conclusion="success"),
        ci_job(
            "ds-a3",
            workflow="full-test-npu.yml",
            when="2026-12-23T10:00:00Z",
            job_id=4,
            conclusion="failure",
        ),
        ci_job(
            "ds-a3",
            workflow="unrelated-workflow.yml",
            when="2026-12-23T11:00:00Z",
            job_id=5,
            conclusion="failure",
        ),
        ci_job("ds-a3", when="2026-12-25T10:00:00Z", job_id=6, conclusion="failure"),
        # A failing shared job counts for coverage only, never for pass rate.
        ci_job(
            "shared",
            when="2026-12-21T10:00:00Z",
            job_id=7,
            conclusion="failure",
        ),
        # GLM: newest dedicated result fails -> failing.
        ci_job("glm-a3", when="2026-12-20T10:00:00Z", job_id=20, conclusion="success"),
        ci_job("glm-a3", when="2026-12-21T10:00:00Z", job_id=21, conclusion="failure"),
    ]
    document, site, _ = _run(tmp_path, config, jobs=jobs)

    deepseek = _model(document, "deepseek-v4.1")
    assert deepseek["status"] == "passing"
    assert deepseek["status_detail"] == "1 model CI job passing (A3)"
    assert deepseek["fields_status"]["ci"] == "confirmed"
    assert deepseek["ci"]["pass_rate"] == 100.0
    assert deepseek["ci"]["jobs_passed"] == 1
    assert deepseek["ci"]["jobs_total"] == 1
    assert deepseek["ci"]["jobs_observed"] == 1
    assert deepseek["ci"]["jobs_failed"] == 0
    assert deepseek["ci"]["groups"] == ["nightly"]
    assert [job["job_id"] for job in deepseek["ci"]["jobs"]] == [3, 7]
    assert [job["scope"] for job in deepseek["ci"]["jobs"]] == ["model", "shared"]
    # Shared job is recorded with its own failing verdict but does not fail the model.
    assert deepseek["ci"]["jobs"][1]["verdict"] == "failing"
    assert deepseek["ci"]["coverage_matrix"] == {
        "A3": {"w8a8": "covered", "w4a8": "covered"},
        "A5": {"fp4": "missing"},
    }
    cells = {cell["key"]: cell for cell in deepseek["recipe"]["required_cells"]}
    assert cells["hw=a3|nodes=single|quant=w8a8|strategy=balanced|variant=flash-1017"]["status"] == "covered"
    assert cells["hw=a3|nodes=single|quant=w4a8|strategy=balanced|variant=flash-1214"]["status"] == "covered"
    assert cells["hw=a5|nodes=single|quant=fp4|strategy=balanced|variant=flash-1017"]["status"] == "missing"
    assert cells["hw=a3|nodes=single|quant=w8a8|strategy=balanced|variant=flash-1017"]["suites"] == [
        "ds-a3",
        "shared",
    ]
    assert sorted(signal["type"] for signal in deepseek["signals"]) == [
        "coverage_gap",
        "missing_image",
    ]
    assert {signal["type"]: signal["count"] for signal in deepseek["signals"]} == {
        "missing_image": 2,
        "coverage_gap": 2,
    }

    glm = _model(document, "glm-5.1")
    assert glm["status"] == "failing"
    assert glm["status_detail"] == "1 of 1 model CI job failing (A3)"
    assert glm["fields_status"]["ci"] == "confirmed"
    assert glm["ci"]["pass_rate"] == 0.0
    assert glm["ci"]["jobs_passed"] == 0
    assert glm["ci"]["jobs_total"] == 1
    assert glm["ci"]["jobs_failed"] == 1
    assert [job["job_id"] for job in glm["ci"]["jobs"]] == [21]
    assert glm["recipe"]["image"]["a3"]["source"] == "recipe"
    assert glm["recipe"]["image"]["a3"]["value"] == "quay.io/ascend/sglang:main-cann9.2.0-a3"
    assert [signal["type"] for signal in glm["signals"]] == ["ci_failing"]
    assert glm["signals"][0]["severity"] == "warning"
    assert glm["signals"][0]["url"].endswith("/job/21")
    # GLM has only A3 cells and has an A3 recipe image, so no missing-image signal.
    assert glm["signals"][0]["type"] != "missing_image"

    summary = document["summary"]
    assert summary["models"] == 2
    assert summary["by_status"]["passing"] == 1
    assert summary["by_status"]["failing"] == 1
    assert summary["with_ci"] == 2
    assert summary["with_recipe"] == 2
    assert summary["with_checkpoint"] == 0
    assert summary["ci"] == {"jobs_passing": 1, "jobs_rated": 2, "pass_rate": 50.0}
    assert summary["required_cells"] == {"covered": 5, "missing": 2, "total": 7}
    assert sorted(signal["type"] for signal in document["signals"]) == [
        "ci_failing",
        "coverage_gap",
        "missing_image",
    ]
    assert _read_published(site) == document


def test_in_progress_no_result_shared_only_untested_and_not_scheduled(tmp_path: Path):
    models = [
        model("inprog", "In Progress", ci={"suites": ["ip"]}),
        model("noresult", "No Result", ci={"suites": ["nr"]}),
        {
            **model("shared", "Shared Only", ci={"shared_suites": ["shared2"]}),
            "recipes": [DEEPSEEK_PATH],
        },
        model("untested", "Untested"),
        model("notsched", "Not Scheduled", ci={"suites": ["never"]}),
    ]
    config = base_config(models)
    jobs = [
        ci_job("ip", status="in_progress", conclusion=None, when="2026-12-24T10:00:00Z", job_id=1),
        ci_job("nr", status="completed", conclusion="skipped", when="2026-12-20T10:00:00Z", job_id=2),
        ci_job("shared2", status="completed", conclusion="success", when="2026-12-20T10:00:00Z", job_id=3),
        ci_job("unmapped", status="completed", conclusion="failure", when="2026-12-20T10:00:00Z", job_id=4),
    ]
    document, _site, _ = _run(tmp_path, config, jobs=jobs)

    inprog = _model(document, "inprog")
    assert inprog["status"] == "in_progress"
    assert inprog["status_detail"] == "model CI job in progress"
    assert inprog["ci"]["jobs_observed"] == 1
    assert inprog["ci"]["jobs_in_progress"] == 1
    assert inprog["ci"]["jobs_total"] == 0
    assert inprog["ci"]["pass_rate"] is None
    assert inprog["fields_status"]["ci"] == "confirmed"

    noresult = _model(document, "noresult")
    assert noresult["status"] == "no_result"
    assert "no result" in noresult["status_detail"]
    assert noresult["ci"]["jobs_no_result"] == 1
    assert noresult["ci"]["jobs_total"] == 0
    assert noresult["ci"]["pass_rate"] is None

    shared = _model(document, "shared")
    assert shared["status"] == "shared_only"
    assert shared["status_detail"] == (
        "only shared/generic CI coverage (1 suite); no model-dedicated job"
    )
    assert shared["fields_status"]["ci"] == "partial"
    assert shared["ci"]["jobs_observed"] == 0
    assert shared["ci"]["jobs_passed"] == 0
    assert shared["ci"]["jobs_total"] == 0
    assert shared["ci"]["pass_rate"] is None
    assert [job["scope"] for job in shared["ci"]["jobs"]] == ["shared"]
    assert {cell["status"] for cell in shared["recipe"]["required_cells"]} == {
        "covered",
        "missing",
    }

    untested = _model(document, "untested")
    assert untested["status"] == "untested"
    assert untested["fields_status"]["ci"] == "missing"
    assert untested["ci"]["mapping_status"] == "missing"
    assert untested["ci"]["jobs_observed"] is None
    assert untested["ci"]["pass_rate"] is None

    notsched = _model(document, "notsched")
    assert notsched["status"] == "not_scheduled"
    assert notsched["status_detail"] == (
        "mapped CI suites have no job in the 14-day window"
    )
    assert notsched["fields_status"]["ci"] == "partial"
    assert notsched["ci"]["mapping_status"] == "configured"
    assert notsched["ci"]["jobs_observed"] == 0
    assert notsched["ci"]["jobs"] == []

    summary = document["summary"]
    assert summary["models"] == 5
    assert summary["by_status"]["in_progress"] == 1
    assert summary["by_status"]["no_result"] == 1
    assert summary["by_status"]["shared_only"] == 1
    assert summary["by_status"]["untested"] == 1
    assert summary["by_status"]["not_scheduled"] == 1
    assert summary["with_ci"] == 3
    assert summary["with_recipe"] == 1
    assert summary["ci"] == {"jobs_passing": 0, "jobs_rated": 0, "pass_rate": None}
    assert summary["required_cells"] == {"covered": 2, "missing": 2, "total": 4}
    # Unmapped job 4 doesn't count anywhere; shared model still has its own gap signals.
    shared_signals = {signal["type"]: signal["count"] for signal in shared["signals"]}
    assert shared_signals == {"missing_image": 2, "coverage_gap": 2}


def test_mapping_dimensions_narrow_required_cell_coverage(tmp_path: Path):
    models = [
        {
            **DEEPSEEK_MODEL,
            "ci": {
                "suites": [
                    {
                        "suite": "ds-a3-exact",
                        "hw": "a3",
                        "variant": "flash-1017",
                        "quant": "w8a8",
                        "strategy": "balanced",
                        "nodes": "single",
                    }
                ]
            },
        }
    ]
    config = base_config(models)
    jobs = [ci_job("ds-a3-exact", hardware="a3", job_id=1, conclusion="success")]
    document, _site, _ = _run(tmp_path, config, jobs=jobs)
    record = _model(document, "deepseek-v4.1")
    assert record["status"] == "passing"
    assert record["ci"]["jobs_passed"] == 1
    assert record["ci"]["jobs_total"] == 1
    cells = {cell["key"]: cell for cell in record["recipe"]["required_cells"]}
    covered = [key for key, cell in cells.items() if cell["status"] == "covered"]
    missing = [key for key, cell in cells.items() if cell["status"] == "missing"]
    assert covered == ["hw=a3|nodes=single|quant=w8a8|strategy=balanced|variant=flash-1017"]
    assert len(missing) == 3
    assert cells[covered[0]]["suites"] == ["ds-a3-exact"]
    assert record["ci"]["coverage_matrix"] == {
        "A3": {"w8a8": "covered", "w4a8": "missing"},
        "A5": {"fp4": "missing"},
    }
    assert document["summary"]["required_cells"] == {
        "covered": 1,
        "missing": 3,
        "total": 4,
    }
    gap = next(signal for signal in record["signals"] if signal["type"] == "coverage_gap")
    assert gap["count"] == 3


def test_window_uses_asia_shanghai_calendar_days(tmp_path: Path):
    models = [
        model("boundary-in", "Boundary In", ci={"suites": ["s-in"]}),
        model("boundary-out", "Boundary Out", ci={"suites": ["s-out"]}),
    ]
    config = base_config(models)
    jobs = [
        # 2026-12-11 00:00 Asia/Shanghai == 2026-12-10T16:00:00Z: included.
        ci_job("s-in", when="2026-12-10T16:00:00Z", job_id=1, conclusion="success"),
        # 2026-12-10 23:59:59 Asia/Shanghai: before the window; ignored.
        ci_job("s-in", when="2026-12-10T15:59:59Z", job_id=2, conclusion="failure"),
        # For the second model, the boundary job fails while the pre-window pass is ignored.
        ci_job("s-out", when="2026-12-10T16:00:00Z", job_id=3, conclusion="failure"),
        ci_job("s-out", when="2026-12-10T15:59:59Z", job_id=4, conclusion="success"),
    ]
    document, _site, _ = _run(tmp_path, config, jobs=jobs)
    assert _model(document, "boundary-in")["status"] == "passing"
    assert _model(document, "boundary-out")["status"] == "failing"


def test_auto_recipe_matching_and_explicit_missing_path(tmp_path: Path):
    models = [
        # Auto-match by normalised model name.
        model(
            "auto-deepseek",
            "DeepSeek-V4.1",
            "DeepSeek",
            ci={"suites": ["s1"]},
        ),
        # Auto-match via alias ("GLM-5.1" == recipe modelName).
        model(
            "alias-glm",
            "Alias GLM",
            "GLM",
            aliases=["GLM-5.1"],
            ci={"suites": ["s2"]},
        ),
        # Explicit path that does not exist: reported, never silently guessed.
        model(
            "missing-recipe",
            "Missing Recipe",
            "Test",
            recipes=["docs/src/snippets/configs/demo/missing.jsx"],
        ),
    ]
    config = base_config(models)
    jobs = [
        ci_job("s1", job_id=1, conclusion="success"),
        ci_job("s2", job_id=2, conclusion="success"),
    ]
    document, _site, _ = _run(tmp_path, config, jobs=jobs)

    auto = _model(document, "auto-deepseek")
    assert auto["recipe"]["match_mode"] == "auto"
    assert auto["recipe"]["files"] == [DEEPSEEK_PATH]
    assert len(auto["recipe"]["required_cells"]) == 4
    assert auto["status"] == "passing"

    alias = _model(document, "alias-glm")
    assert alias["recipe"]["files"] == [GLM_PATH]
    assert len(alias["recipe"]["required_cells"]) == 3
    assert alias["recipe"]["image"]["a3"]["value"] == "quay.io/ascend/sglang:main-cann9.2.0-a3"

    missing = _model(document, "missing-recipe")
    assert missing["recipe"]["status"] == "missing"
    assert missing["recipe"]["match_mode"] == "explicit"
    assert missing["recipe"]["missing_paths"] == [
        "docs/src/snippets/configs/demo/missing.jsx"
    ]
    assert missing["recipe"]["files"] == []
    assert missing["recipe"]["required_cells"] == []
    assert missing["fields_status"]["recipe"] == "missing"
    assert missing["recipe"]["image"]["a3"]["note"] == "no recipe matched"
    assert missing["status"] == "untested"


def test_checkpoint_pending_vs_configured_and_recipe_candidates_not_auto_used(tmp_path: Path):
    checkpoint_items = [
        {
            "source": "huggingface",
            "id": "deepseek-ai/DeepSeek-V4.1-Flash",
            "url": "https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash",
            "status": "unverified",
        },
        "Eco-Tech/DeepSeek-V4.1-Flash-1017-w8a8",
    ]
    pending_model = {
        **DEEPSEEK_MODEL,
        "checkpoints": checkpoint_items,
        "ci": {"suites": ["s1"]},
    }
    pending_doc, _site, _ = _run(
        tmp_path / "a",
        base_config(
            [pending_model],
            checkpoint_source_pending=True,
        ),
        jobs=[ci_job("s1", job_id=1)],
    )
    pending_record = _model(pending_doc, "deepseek-v4.1")
    assert pending_record["checkpoints"] == []
    assert pending_record["fields_status"]["checkpoints"] == "pending"
    assert pending_doc["pending"] == ["checkpoint_source"]
    assert pending_doc["summary"]["with_checkpoint"] is None

    configured_doc, _site, _ = _run(
        tmp_path / "b",
        base_config([pending_model]),
        jobs=[ci_job("s1", job_id=1)],
    )
    configured = _model(configured_doc, "deepseek-v4.1")
    assert len(configured["checkpoints"]) == 2
    assert configured["checkpoints"][0] == checkpoint_items[0]
    assert configured["checkpoints"][1] == {
        "source": "unknown",
        "id": "Eco-Tech/DeepSeek-V4.1-Flash-1017-w8a8",
        "url": None,
        "status": "unverified",
    }
    assert configured["fields_status"]["checkpoints"] == "partial"
    assert configured_doc["summary"]["with_checkpoint"] == 1
    assert configured_doc["pending"] == []

    # A model without configured checkpoints never inherits recipe modelNames candidates.
    no_cp_model = {**DEEPSEEK_MODEL, "ci": {"suites": ["s1"]}}
    no_cp_doc, _site, _ = _run(
        tmp_path / "c",
        base_config([no_cp_model]),
        jobs=[ci_job("s1", job_id=1)],
    )
    no_cp = _model(no_cp_doc, "deepseek-v4.1")
    assert no_cp["checkpoints"] == []
    assert no_cp["fields_status"]["checkpoints"] == "missing"
    assert no_cp_doc["summary"]["with_checkpoint"] == 0
    # The recipe parser still exposes candidates separately (readiness only).
    assert no_cp_doc["recipe_parser"]["checkpoint_candidates"] == 15

    confirmed_item = {
        "source": "huggingface",
        "id": "deepseek-ai/DeepSeek-V4.1-Flash",
        "url": "https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash",
        "status": "confirmed",
    }
    confirmed_model = {
        **DEEPSEEK_MODEL,
        "checkpoints": [confirmed_item],
        "ci": {"suites": ["s1"]},
    }
    confirmed_doc, _site, _ = _run(
        tmp_path / "d",
        base_config([confirmed_model]),
        jobs=[ci_job("s1", job_id=1)],
    )
    confirmed = _model(confirmed_doc, "deepseek-v4.1")
    assert confirmed["fields_status"]["checkpoints"] == "confirmed"


def test_conflicting_recipe_images_are_pending_not_guessed(tmp_path: Path):
    data_dir = write_fixture_data(tmp_path)
    config_root = data_dir / "cache" / "sglang" / "docs" / "src" / "snippets" / "configs"
    (config_root / "conflict").mkdir()
    for index, image in enumerate(("registry/one:a3", "registry/two:a3"), start=1):
        (config_root / "conflict" / f"r{index}.jsx").write_text(
            f'''
export const config = {{
  modelName: "Conflict",
  supportedHardware: ["a3"],
  cells: [
    {{ match: {{ hw: "a3", quant: "w8a8", strategy: "balanced" }}, verified: true }},
  ],
  dockerImages: {{ a3: "{image}" }},
}};
''',
            encoding="utf-8",
        )
    model_cfg = model(
        "conflict",
        "Conflict",
        "Demo",
        recipes=[
            "conflict/r1.jsx",
            "conflict/r2.jsx",
        ],
        ci={"suites": ["conflict-suite"]},
    )
    config = base_config([model_cfg])
    document, _site, _ = _run(
        tmp_path, config, jobs=[ci_job("conflict-suite", job_id=1)], data_dir=data_dir
    )
    record = _model(document, "conflict")
    assert record["recipe"]["image"]["a3"] == {
        "value": None,
        "source": "unknown",
        "status": "pending",
        "note": "recipe declares conflicting images",
        "values": ["registry/one:a3", "registry/two:a3"],
    }
    assert record["recipe"]["image"]["a5"]["status"] == "missing"
    assert record["recipe"]["image"]["a3"]["source"] != "ci_default"
    # Conflicting cell identity is deduped across the two recipes.
    assert len(record["recipe"]["required_cells"]) == 1


def test_ci_observations_are_loaded_from_nightly_run_details(tmp_path: Path):
    data_dir = write_fixture_data(tmp_path)
    site = tmp_path / "site"
    api = site / "api" / "nightly-ci"
    runs = api / "runs"
    runs.mkdir(parents=True)
    (api / "status-days-14.json").write_text(
        json.dumps(
            {
                "workflows": {
                    "npu_nightly": {
                        "workflow_file": ".github/workflows/nightly-test-npu.yml"
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    (runs / "7001.json").write_text(
        json.dumps(
            {
                "run_id": 7001,
                "jobs": [
                    {
                        "id": 9001,
                        "run_id": 7001,
                        "line_id": "npu_nightly",
                        "suite": "ds-a3",
                        "hardware": "a3",
                        "status": "completed",
                        "conclusion": "success",
                        "created_at": "2026-12-20T09:00:00Z",
                        "completed_at": "2026-12-20T10:00:00Z",
                        "html_url": "https://github.com/sgl-project/sglang/actions/runs/7001/job/9001",
                        "name": "nightly-test-1-npu-a3",
                    },
                    {
                        "id": 9002,
                        "run_id": 7001,
                        "line_id": "npu_manual",
                        "suite": "ds-a3",
                        "hardware": "a3",
                        "status": "completed",
                        "conclusion": "failure",
                        "completed_at": "2026-12-23T10:00:00Z",
                        "html_url": "https://github.com/sgl-project/sglang/actions/runs/7001/job/9002",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    config = base_config(
        [{**DEEPSEEK_MODEL, "ci": {"suites": ["ds-a3"]}}],
    )
    config["status"]["workflow_aliases"] = {
        "npu_nightly": "nightly-test-npu.yml",
        "npu_nightly_pr": "nightly-pr-test-npu.yml",
        "npu_manual": "full-test-npu.yml",
    }
    write_prs_snapshot(site)
    document = collect_day0(None, config, site, data_dir, NOW)
    record = _model(document, "deepseek-v4.1")
    assert record["status"] == "passing"
    assert record["status_detail"] == "1 model CI job passing (A3)"
    assert record["ci"]["jobs"][0]["workflow"] == "nightly-test-npu.yml"
    assert record["ci"]["jobs"][0]["job_id"] == 9001
    assert document["sources"]["ci_data_loaded"] is True
    assert document["sources"]["ci_source"] == "nightly-ci"
    assert document["sources"]["ci_source_pending"] is False
    assert document["warnings"] == []
    assert document["degraded"] is False
    assert document["modules"]["ci"]["status"] == "ready"


def test_workflows_confirmed_without_ci_data_reports_none_and_missing_source(tmp_path: Path):
    config = base_config([{**DEEPSEEK_MODEL, "ci": {"suites": ["ds-a3"]}}])
    document, site, _ = _run(tmp_path, config)
    assert document["degraded"] is True
    assert [warning["code"] for warning in document["warnings"]] == ["CI_SOURCE_MISSING"]
    record = _model(document, "deepseek-v4.1")
    assert record["status"] == "none"
    assert record["status_detail"] == "CI data source is not available"
    assert record["fields_status"]["ci"] == "pending"
    assert {cell["status"] for cell in record["recipe"]["required_cells"]} == {"pending"}
    assert record["ci"]["mapping_status"] == "configured"
    assert record["ci"]["jobs"] == []
    assert record["ci"]["pass_rate"] is None
    assert document["modules"]["ci"]["status"] == "unavailable"
    assert document["summary"]["with_ci"] is None
    assert document["summary"]["required_cells"] == {
        "covered": None,
        "missing": None,
        "total": 4,
    }
    assert _read_published(site) == document


def test_family_and_variant_fields_and_aliases_are_rendered_from_config(tmp_path: Path):
    models = [
        {
            "key": "m1",
            "name": "Model One",
            "family": "FamA",
            "variants": ["Flash", "Pro"],
            "aliases": ["M1", "Model-1"],
            "ci": {"suites": ["s1"]},
        },
        {
            "key": "m2",
            "name": "Model Two",
            "family": "FamB",
            "ci": {"suites": ["s2"]},
        },
        {
            "key": "m3",
            "name": "Model Three",
            "family": "FamA",
            "ci": {"suites": ["s3"]},
        },
    ]
    config = base_config(models)
    jobs = [
        ci_job("s1", job_id=1),
        ci_job("s2", job_id=2),
        ci_job("s3", job_id=3),
    ]
    document, _site, _ = _run(tmp_path, config, jobs=jobs)
    assert document["families"] == ["FamA", "FamB"]
    first = _model(document, "m1")
    assert first["variants"] == "Flash, Pro"
    assert first["aliases"] == ["M1", "Model-1"]
    assert first["family"] == "FamA"
    assert _model(document, "m2")["variants"] is None
    summary = document["summary"]
    assert summary["models"] == 3
    assert summary["by_status"]["passing"] == 3
    assert summary["with_recipe"] == 0
    assert summary["with_checkpoint"] == 0
    assert summary["required_cells"] == {"covered": 0, "missing": 0, "total": 0}
    assert document["pending"] == []
    assert document["statuses"] == list(STATUS_ENUM)
