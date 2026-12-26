"""Contract tests for ``api/day0/status.json`` (pending and model-list states).

Validates the published document against docs/design/02-data-contracts.md §4 and
§8.3 and the confirmed pending inputs P-01..P-03.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from collector.day0.config import load_config
from collector.day0.service import STATUS_ENUM, collect_day0
from tests.unit.day0.support import (
    DEEPSEEK_PATH,
    FIXTURE_COMMIT,
    GLM_PATH,
    NOW,
    REAL_CONFIG_PATH,
    base_config,
    ci_job,
    model,
    pending_config,
    pr_item,
    write_fixture_data,
    write_prs_snapshot,
)

UTC_Z_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
FIELD_STATUSES = {"confirmed", "partial", "pending", "missing"}
IMAGE_SOURCES = {"recipe", "unknown"}
IMAGE_STATUSES = {"confirmed", "missing", "pending"}
CELL_STATUSES = {"covered", "missing", "pending"}
SIGNAL_TYPES = {
    "coverage_gap",
    "ci_failing",
    "missing_recipe_cell",
    "missing_image",
    "checkpoint_pending",
    "stale_data",
    "other",
}
SIGNAL_SEVERITIES = {"info", "warning", "error"}


def _assert_envelope(document: dict[str, Any]) -> None:
    assert document["schema_version"] == "0.1"
    assert UTC_Z_RE.match(document["generated_at"])
    assert document["timezone"] == "Asia/Shanghai"
    source = document["source"]
    assert source["repo"] == "sgl-project/sglang"
    assert isinstance(source["commit"], str)
    assert source["collected_by"] == "collector-cli"
    assert isinstance(document["degraded"], bool)
    assert isinstance(document["models_provisional"], bool)
    assert isinstance(document["warnings"], list)
    for warning in document["warnings"]:
        assert {"code", "message", "source", "at"} <= set(warning)
        assert UTC_Z_RE.match(warning["at"])


def _collect(
    tmp_path: Path,
    config: Any,
    *,
    jobs: list[dict[str, Any]] | None = None,
    data_dir: Path | None = None,
    prs: Any = None,
) -> tuple[dict[str, Any], Path]:
    data = data_dir if data_dir is not None else write_fixture_data(tmp_path)
    site = tmp_path / "site"
    if prs is not False:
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
    return document, site


def test_pending_status_contract(tmp_path: Path):
    # Empty model list pending contract (the shipped config now shows the P-10
    # provisional list; this covers the honest all-pending state separately).
    config = pending_config()
    document, site = _collect(tmp_path, config)

    published = site / "api" / "day0" / "status.json"
    assert json.loads(published.read_text(encoding="utf-8")) == document
    _assert_envelope(document)
    assert document["generated_at"] == "2026-12-24T13:30:00Z"

    # Pending state: model list is empty and never populated from recipes.
    assert document["available"] is False
    assert document["models_provisional"] is False
    assert document["models"] == []
    assert document["families"] == []
    assert document["signals"] == []
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]
    assert [item["id"] for item in document["pending_details"]] == ["P-01", "P-09", "P-03"]
    assert [item["key"] for item in document["pending_details"]] == document["pending"]
    p09 = document["pending_details"][1]
    assert p09["label"] == "Required recipe cells"
    assert "multiple recipe options" in p09["description"]
    assert "14 recipes / 40 NPU cells" in p09["current_handling"]
    assert "36 verified / 4 unverified" in p09["current_handling"]
    assert document["statuses"] == list(STATUS_ENUM)

    # No fake zero coverage: every numeric summary field is null while pending.
    summary = document["summary"]
    for field in (
        "models",
        "by_status",
        "with_ci",
        "with_recipe",
        "with_checkpoint",
        "deployable",
    ):
        assert summary[field] is None
    assert all(value is None for value in summary["ci"].values())
    assert all(value is None for value in summary["required_cells"].values())

    # Recipe readiness is reported separately and is not model coverage.
    parser = document["recipe_parser"]
    assert parser["files_scanned"] == 3
    assert parser["recipes_parsed"] == 3
    assert parser["recipe_configs"] == 3
    assert parser["parse_failures"] == 0
    assert parser["npu_cells"] == 14
    assert parser["limitations"]
    assert "never added to the model list" in parser["note"]

    sources = document["sources"]
    assert sources["models_config_version"] == 1
    assert sources["recipe_commit"] == FIXTURE_COMMIT
    assert sources["prs_source"] == "pending"
    # P-02 answered: workflows confirmed; no CI load/warning while P-01 is pending.
    assert sources["ci_source"] == "nightly-ci"
    assert sources["ci_source_pending"] is False
    assert sources["ci_data_loaded"] is False
    assert sources["required_cells_pending"] is True
    assert sources["recipes_parsed"] == 3

    modules = document["modules"]
    assert modules["models"]["status"] == "pending"
    assert modules["ci"] == {"status": "pending", "pending": ["P-01"]}
    assert modules["checkpoints"]["status"] == "pending"
    assert modules["recipes"] == {"status": "ready", "pending": ["P-09"]}
    assert modules["required_cells"] == {"status": "pending", "pending": ["P-09"]}
    assert modules["signals"]["status"] == "pending"
    assert "workflows" not in [item["key"] for item in document["pending_details"]]
    assert "P-02" not in [item["id"] for item in document["pending_details"]]
    assert document["rules"]["model_list"] == {
        "pending": True,
        "provisional": False,
        "pending_ids": ["P-01"],
        "provisional_pending_id": "P-10",
    }
    assert document["rules"]["required_cells"]["pending"] is True


def test_provisional_model_list_contract(tmp_path: Path):
    """Shipped P-10 provisional list: rows render but P-01/P-09/P-03 stay pending."""
    config = replace(
        load_config(REAL_CONFIG_PATH),
        recipe_cache_dir="cache/sglang",
        recipe_root="docs/src/snippets/configs",
        recipe_commit=FIXTURE_COMMIT,
    )
    jobs = [
        # Flash A5 shared coverage only; extra-c A3 shared coverage too.
        ci_job("nightly-acc-test-4-npu-a5", hardware="a5", job_id=1, conclusion="success"),
        ci_job("extra-c-acc-test-16-npu-a3", hardware="a3", job_id=2, conclusion="success"),
        # V4.1 dedicated: extra-a has no hardware (CPU aggregator); HiCache is A3.
        ci_job(
            "extra-a-test-npu",
            workflow="nightly-pr-test-npu.yml",
            hardware=None,
            job_id=3,
            conclusion="success",
        ),
        ci_job(
            "multi-node-poc-hicache",
            case="test_npu_deepseek_v4_1_flash_1017_w4a8_1p1d_16p_mooncake",
            hardware="a3",
            job_id=4,
            conclusion="success",
        ),
        # Multi-node cases now carry A3 hardware (Nightly attribution); exact case
        # matching is still required.
        ci_job(
            "multi-node-poc",
            case="deepseek_v4_flash_0731_w8a8_1p1d_16p_gpqa",
            hardware="a3",
            job_id=5,
            conclusion="failure",
        ),
        ci_job(
            "multi-node-poc",
            case="deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa",
            hardware="a3",
            job_id=6,
            conclusion="success",
        ),
        ci_job(
            "multi-node-poc",
            case="glm_5_3_flash_w8a8_1p1d_16p_gpqa",
            hardware="a3",
            job_id=7,
            conclusion="success",
        ),
        # GLM-5.2: no dedicated job; shared coverage only.
        ci_job("nightly-test-2-npu-a3", hardware="a3", job_id=8, conclusion="success"),
    ]
    prs = {
        "merged": [
            pr_item(100, "[Feat] [NPU] deepseek-v4: support BF16 rollouts", labels=["deepseek"]),
            pr_item(101, "[Feat] [NPU] deepseek-v4.1: interleaved prefill", labels=["deepseek"]),
            pr_item(102, "[Feat] [NPU] GLM-5.3-Flash: route DSA attention", merged_at="2026-12-21T10:00:00Z"),
            pr_item(103, "[Test] [NPU] glm5.3: update GLM-5.3 and GLM-5.3-Flash cases", merged_at="2026-12-20T10:00:00Z"),
            pr_item(104, 'Revert "[NPU] Kimi-K3: use pod-local cache"', merged_at="2026-12-19T10:00:00Z"),
            pr_item(105, "[Feat] [NPU] Qwen3.6-27B/35B: tune perf", merged_at="2026-12-18T10:00:00Z"),
            pr_item(106, "[Test] [NPU] Moonlight GSM8K baseline", merged_at="2026-12-17T10:00:00Z"),
            pr_item(107, "[Feat] [NPU] GLM-5.2: DSpark support", merged_at="2026-12-16T10:00:00Z"),
        ],
        "open": [
            pr_item(201, "[Fix] [NPU] dsv41: metadata buffers", state="open", created_at="2026-12-24T10:00:00Z"),
            pr_item(202, "[Perf] [NPU] Qwen3.5/Qwen3.6 models", state="open", created_at="2026-12-23T10:00:00Z"),
            pr_item(203, "[CI] [NPU] GLM-5.3 PCP accuracy", state="open", created_at="2026-12-22T10:00:00Z"),
            pr_item(204, "[Fix] [NPU] Qwen3-32B and Qwen3-8B docs", state="open", created_at="2026-12-21T10:00:00Z"),
            pr_item(205, "[Feat] [NPU] Qwen-Image 2.1 on Ascend", state="open", created_at="2026-12-20T10:00:00Z"),
            pr_item(206, "[Feat] [NPU] GLM-5.4 support", state="open", created_at="2026-12-19T10:00:00Z"),
            pr_item(207, "[Feat] [NPU] DeepSeek-V4.1-Flash: fix", state="open", created_at="2026-12-18T10:00:00Z"),
            pr_item(208, "[Fix] [NPU] qwen3.6-35b: fix", state="open", created_at="2026-12-17T10:00:00Z"),
            pr_item(209, "[Test] [NPU] glm5.3-flash: drop env", state="open", created_at="2026-12-16T10:00:00Z"),
        ],
    }
    document, site = _collect(tmp_path, config, jobs=jobs, prs=prs)
    assert json.loads((site / "api" / "day0" / "status.json").read_text(encoding="utf-8")) == document
    _assert_envelope(document)
    assert document["available"] is True
    assert document["models_provisional"] is True
    assert len(document["models"]) == 13
    assert [m["name"] for m in document["models"]] == [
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
    # P-11: formal P-01/P-09/P-03 remain pending while matrix/required are
    # computed provisionally under model+hardware; P-10 stays metadata only.
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]
    assert [item["id"] for item in document["pending_details"]] == ["P-01", "P-09", "P-03"]
    assert [item["key"] for item in document["pending_details"]] == document["pending"]
    assert "P-10" not in [item["id"] for item in document["pending_details"]]
    p01 = document["pending_details"][0]
    assert "provisional" in p01["description"].lower()
    assert "P-10" in p01["description"]
    assert "Provisional list of 13 models" in p01["current_handling"]
    p09 = document["pending_details"][1]
    assert "temporary P-11 rule" in p09["current_handling"]
    assert "14 recipes / 40 NPU cells" in p09["current_handling"]
    assert "A2 is not excluded" in p09["current_handling"]
    assert document["required_rule"] == "model_hw_p11"
    assert document["required_cells_provisional"] is True
    assert document["rules"]["model_list"] == {
        "pending": True,
        "provisional": True,
        "pending_ids": ["P-01", "P-10"],
        "provisional_pending_id": "P-10",
    }
    required_rule = document["rules"]["required_cells"]
    assert required_rule["pending"] is True  # P-09 formal pending key
    assert required_rule["formal_pending"] is True
    assert required_rule["rule"] == "model_hw_p11"
    assert required_rule["required_cells_provisional"] is True
    assert required_rule["hardware_scope"] == ["a2", "a3", "a5"]
    assert required_rule["a2"] == "included_not_excluded"
    assert required_rule["unverified"] == "counted_with_verified_false"
    assert required_rule["no_recipe"] == "allowed_not_required"
    assert required_rule["dynamic_no_static"] == "excluded"
    assert document["rules"]["status"]["coverage_basis"] == "model_hw_p11"

    # Dedicated jobs decide pass/fail; shared jobs are coverage only; required
    # units are model+hardware; only the V4.1 fixture recipe supplies required
    # units (A3+A5); no-recipe models are not_required, never guessed.
    summary = document["summary"]
    assert summary["models"] == 13
    assert summary["by_status"]["passing"] == 3
    assert summary["by_status"]["failing"] == 1
    assert summary["by_status"]["shared_only"] == 2  # GLM-5.2 + GLM-5 Top64 (shared only)
    assert summary["by_status"]["not_scheduled"] == 7
    assert summary["with_ci"] == 6
    assert summary["with_recipe"] == 1  # only deepseek-v4_1.jsx exists in fixtures
    assert summary["with_checkpoint"] is None
    assert summary["deployable"] is None
    assert summary["ci"] == {"jobs_passing": 4, "jobs_rated": 5, "pass_rate": 80.0}
    assert summary["required_cells"] == 2
    assert summary["required_rule"] == "model_hw_p11"
    assert summary["required_cells_provisional"] is True
    assert summary["required_cells_detail"] == {
        "covered": 1,
        "missing": 1,
        "total": 2,
        "shared_only": 0,
        "passing": 1,
        "failing": 0,
        "not_required": 37,
        "provisional": True,
        "rule": "model_hw_p11",
    }

    modules = document["modules"]
    assert modules["models"] == {"status": "pending", "pending": ["P-01"]}
    assert modules["ci"] == {"status": "ready", "pending": []}
    assert modules["recipes"] == {"status": "ready", "pending": ["P-09"]}
    assert modules["required_cells"] == {
        "status": "provisional",
        "pending": ["P-09"],
        "rule": "model_hw_p11",
        "formal_pending": True,
    }
    assert modules["checkpoints"] == {"status": "pending", "pending": ["P-03"]}
    assert modules["signals"]["status"] == "partial"
    assert document["sources"]["ci_data_loaded"] is True
    assert document["sources"]["required_cells_pending"] is True
    assert document["sources"]["required_cells_formal_pending"] is True
    assert document["sources"]["required_rule"] == "model_hw_p11"
    assert document["sources"]["required_cells_provisional"] is True
    assert document["sources"]["required_cells_computation_pending"] is False
    assert document["degraded"] is False
    assert document["warnings"] == []

    by_key = {record["key"]: record for record in document["models"]}
    assert by_key["deepseek-v4-flash"]["status"] == "failing"
    assert by_key["deepseek-v4-pro"]["status"] == "passing"
    assert by_key["deepseek-v4.1-flash"]["status"] == "passing"
    assert by_key["glm-5.3-flash"]["status"] == "passing"
    assert by_key["glm-5.2"]["status"] == "shared_only"
    assert by_key["glm-5-top64-pruned"]["status"] == "shared_only"
    assert by_key["glm-5.2"]["ci"]["pass_rate"] is None
    assert by_key["glm-5.2"]["ci"]["jobs_total"] == 0
    assert by_key["glm-5.2"]["ci"]["jobs_observed"] == 0
    assert by_key["kimi-k3"]["status"] == "not_scheduled"
    # Multi-node job case is preserved and now carries A3 hardware; exact case
    # matching is required (Pro counts only its own case).
    pro_jobs = by_key["deepseek-v4-pro"]["ci"]["jobs"]
    assert [(job["suite"], job["case"], job["verdict"], job["hardware"]) for job in pro_jobs] == [
        ("multi-node-poc", "deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa", "passing", "a3")
    ]
    flash_jobs = by_key["glm-5.3-flash"]["ci"]["jobs"]
    assert [(job["case"], job["verdict"], job["hardware"]) for job in flash_jobs] == [
        ("glm_5_3_flash_w8a8_1p1d_16p_gpqa", "passing", "a3")
    ]
    # Flash: dedicated multi-node failure decides failing even though shared A3/A5
    # jobs pass; no recipe fixture => hardware cells not_required (no required units).
    flash = by_key["deepseek-v4-flash"]
    assert flash["ci"]["jobs_passed"] == 0 and flash["ci"]["jobs_total"] == 1
    flash_cells = {cell["hardware"]: cell for cell in flash["ci"]["hardware_matrix"]}
    assert [cell["status"] for cell in flash["ci"]["hardware_matrix"]] == ["not_required", "not_required", "not_required"]
    assert (flash_cells["a3"]["dedicated"], flash_cells["a3"]["shared"], flash_cells["a3"]["status"]) == (1, 1, "not_required")
    assert (flash_cells["a5"]["dedicated"], flash_cells["a5"]["shared"]) == (0, 1)
    assert flash["recipe"]["required_cells"] == []
    # V4.1: required A3+A5 from fixture recipe; A3 passing (HiCache; extra-a has
    # unknown hardware and is reported separately), A5 missing; no A2 cells.
    v41 = by_key["deepseek-v4.1-flash"]
    v41_cells = {cell["hardware"]: cell for cell in v41["ci"]["hardware_matrix"]}
    assert [cell["hardware"] for cell in v41["ci"]["hardware_matrix"]] == ["a2", "a3", "a5"]
    a3 = v41_cells["a3"]
    assert a3["required"] is True and a3["status"] == "passing" and a3["covered"] is True
    assert (a3["dedicated"], a3["shared"], a3["tests"]) == (1, 0, 1)
    assert a3["verified"] is True and a3["unverified_cells"] == 0
    assert len(a3["recipe_cells"]) == 2
    assert all(
        {"quant", "strategy", "nodes", "variant", "verified"} <= set(cell)
        for cell in a3["recipe_cells"]
    )
    assert {cell["quant"] for cell in a3["recipe_cells"]} == {"w8a8", "w4a8"}
    a5 = v41_cells["a5"]
    assert a5["required"] is True and a5["status"] == "missing" and a5["covered"] is False
    assert (a5["dedicated"], a5["shared"]) == (0, 0)
    a2 = v41_cells["a2"]
    assert a2["required"] is False and a2["status"] == "not_required" and a2["recipe_cells"] == []
    assert [cell["hardware"] for cell in v41["recipe"]["required_cells"]] == ["a3", "a5"]
    assert v41["ci"]["required_total"] == 2
    assert v41["ci"]["required_covered"] == 1
    assert v41["ci"]["required_missing"] == 1
    assert v41["ci"]["required_cells_pending"] is False
    assert v41["ci"]["required_cells_provisional"] is True
    assert v41["ci"]["required_cells_formal_pending"] is True
    # extra-a runs on a CPU controller with unknown hardware: dedicated for
    # pass/fail, but excluded from A2/A3/A5 cells and reported separately.
    assert v41["ci"]["jobs_observed"] == 2
    assert [job["suite"] for job in v41["ci"]["unknown_hardware_jobs"]] == ["extra-a-test-npu"]
    # GLM-5.2: shared_only model; A3 shared coverage only, no dedicated; A5 missing.
    glm52_cells = {cell["hardware"]: cell for cell in by_key["glm-5.2"]["ci"]["hardware_matrix"]}
    assert [cell["status"] for cell in by_key["glm-5.2"]["ci"]["hardware_matrix"]] == [
        "not_required",
        "not_required",
        "not_required",
    ]
    assert (glm52_cells["a3"]["dedicated"], glm52_cells["a3"]["shared"]) == (0, 1)
    # No recipe models never claim required units; fixture tests still map to A3.
    assert by_key["qwen3.6-27b"]["ci"]["required_total"] == 0
    assert all(cell["status"] == "not_required" for cell in by_key["qwen3.6-27b"]["ci"]["hardware_matrix"])
    q27_a3 = {cell["hardware"]: cell for cell in by_key["qwen3.6-27b"]["ci"]["hardware_matrix"]}["a3"]
    assert q27_a3["tests"] == 1 and q27_a3["test_paths"] == [
        "test/registered/npu/accuracy/qwen3_6_27b/test_npu_qwen3_6_27b_sample.py"
    ]
    assert all(
        record["ci"]["required_cells_pending"] is False
        and record["ci"]["required_rule"] == "model_hw_p11"
        for record in document["models"]
    )
    assert "The model list is provisional (P-01 final / P-10 pending)" in document["recipe_parser"]["note"]
    assert "formal P-09 business confirmation is pending" in document["recipe_parser"]["note"]
    assert "temporary P-11 model+hardware rule" in document["recipe_parser"]["note"]

    # ---- Cookbook page (docs) vs GitHub recipe source; registered NPU tests ----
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
    for key, expected in expected_cookbook.items():
        recipe = by_key[key]["recipe"]
        assert recipe["cookbook_url"] == expected, key
        assert recipe["cookbook_urls"] == ([expected] if expected else []), key
        assert "cookbook_url" in recipe and "cookbook_urls" in recipe
        assert "source_url" in recipe and "source_urls" in recipe
        if expected:
            assert "https://docs.sglang.io/cookbook/" in recipe["cookbook_url"]
        if recipe["status"] == "matched":
            assert recipe["source_url"].startswith("https://github.com/sgl-project/sglang/blob/")
            assert recipe["source_urls"] and recipe["source_urls"][0] == recipe["source_url"]
            assert recipe["cookbook_paths"]
            assert recipe["cookbook_url"] != recipe["source_url"]
        else:
            assert recipe["status"] == "missing"
            assert recipe["source_url"] is None and recipe["source_urls"] == []
    assert by_key["deepseek-v4.1-flash"]["recipe"]["cookbook_url"].endswith("/DeepSeek-V4_1")
    assert by_key["glm-5-top64-pruned"]["recipe"]["cookbook_url"].endswith("/GLM/GLM-5")
    assert by_key["moonshotai-moonlight-16b-a3b"]["recipe"]["cookbook_url"] is None

    tests_meta = document["rules"]["tests"]
    assert tests_meta["definition"] == "unique registered NPU test files attributable to the model"
    assert tests_meta["root"] == "test/registered/npu"
    assert tests_meta["multi_node_workflow"] == ".github/workflows/nightly-test-npu.yml"
    assert tests_meta["scheduled_prefixes"] == ["nightly-", "extra-"]
    assert tests_meta["manual_prefixes"] == ["full-"]
    assert tests_meta["include_full_manual"] is True
    assert tests_meta["missing_source"] == "pending_with_warning"
    assert document["modules"]["tests"] == {"status": "ready", "pending": []}
    assert document["sources"]["tests_source"] == "registered-npu-tests"
    assert document["sources"]["tests_source_pending"] is False
    assert document["sources"]["tests_data_loaded"] is True
    assert document["sources"]["tests_root"] == "test/registered/npu"
    assert document["sources"]["tests_multi_node_workflow"] == ".github/workflows/nightly-test-npu.yml"
    assert document["sources"]["tests_source_commit"] == FIXTURE_COMMIT
    assert document["sources"]["tests_multi_node_cases"] == 1
    expected_tests = {
        "deepseek-v4-flash": 1,
        "deepseek-v4-pro": 0,
        "deepseek-v4.1-flash": 1,
        "glm-5.3": 0,
        "glm-5.3-flash": 0,
        "glm-5-top64-pruned": 0,
        "glm-5.2": 0,
        "kimi-k3": 0,
        "qwen3.6-27b": 1,
        "qwen3.6-35b-a3b": 1,
        "qwen3.5-397b": 0,
        "qwen3-8b": 1,
        "moonshotai-moonlight-16b-a3b": 0,
    }
    for key, expected_total in expected_tests.items():
        tests = by_key[key]["tests"]
        assert tests["available"] is True and tests["pending"] is False, key
        assert tests["total"] == expected_total == tests["scheduled"] + tests["not_scheduled"], key
        assert tests["source_commit"] == FIXTURE_COMMIT
        for item in tests["items"]:
            assert set(item) >= {
                "path", "kind", "suite", "suites", "scheduled", "disabled",
                "disabled_reason", "nightly", "multi_node", "case", "source",
            }
    flash_tests = by_key["deepseek-v4-flash"]["tests"]
    assert (flash_tests["scheduled"], flash_tests["not_scheduled"]) == (1, 0)
    flash_item = flash_tests["items"][0]
    assert flash_item["kind"] == "multi-node" and flash_item["multi_node"] is True
    assert flash_item["suite"] == "multi-node-poc" and flash_item["case"] == "deepseek_v4_flash_sample"
    assert flash_item["scheduled"] is True and flash_item["disabled"] is False
    assert flash_item["path"].endswith("test_npu_deepseek_v4_flash_sample.py")
    v41_tests = by_key["deepseek-v4.1-flash"]["tests"]
    assert v41_tests["items"][0]["kind"] == "accuracy" and v41_tests["items"][0]["scheduled"] is True
    q8_tests = by_key["qwen3-8b"]["tests"]
    assert (q8_tests["scheduled"], q8_tests["not_scheduled"]) == (0, 1)
    assert q8_tests["items"][0]["kind"] == "accuracy" and q8_tests["items"][0]["scheduled"] is False
    assert q8_tests["items"][0]["path"].endswith("test_npu_qwen3_8b_sample.py")
    # Honest zero for models with no attributed registered files (fixture tree).
    assert by_key["glm-5.3"]["tests"]["items"] == []
    assert by_key["glm-5.3"]["tests"]["total"] == 0

    # ---- NPU PR attribution (label:npu + title aliases, 1y merged+open) ----
    prs_meta = {
        "source": "npu-prs",
        "identity": "label:npu",
        "attribution": "title_aliases",
        "window": {"start": "2025-12-26", "end": "2026-12-25", "days": 365},
        "states": ["merged", "open"],
        "denominator": None,
        "all_pr_denominator": False,
        "title_tag_identity": False,
        "author_matching": False,
        "labels_for_identity": ["npu"],
        "deepseek_label_used": False,
        "sections": False,
        "day0_flag": "skip",
        "revert": "badge_only",
        "missing_snapshot": "pending_with_warning",
        "base_only_rule": True,
        "multi_model_titles": True,
    }
    assert document["rules"]["prs"] == prs_meta
    assert document["sources"]["prs_source"] == "npu-prs"
    assert document["sources"]["prs_source_pending"] is False
    assert document["sources"]["prs_data_loaded"] is True
    assert document["sources"]["prs_window_start"] == "2025-12-26"
    assert document["sources"]["prs_window_end"] == "2026-12-25"
    assert document["modules"]["prs"] == {"status": "ready", "pending": []}
    assert document["degraded"] is False
    assert document["warnings"] == []

    def prs_of(key: str) -> dict[str, Any]:
        block = by_key[key]["prs"]
        assert {"total", "merged", "open", "items", "available", "pending"} <= set(block)
        assert block["available"] is True and block["pending"] is False
        assert block["total"] == block["merged"] + block["open"] == len(block["items"])
        assert "denominator" not in block and "day0" not in block
        assert block["window_start"] == "2025-12-26" and block["window_end"] == "2026-12-25"
        for item in block["items"]:
            assert set(item) == {
                "number", "title", "url", "state", "author", "merged_at",
                "created_at", "revert", "match", "matched_alias",
            }
            assert item["state"] in ("merged", "open")
            assert item["match"] in ("base", "variant")
            assert item["matched_alias"]
        return block

    ds_flash_prs = prs_of("deepseek-v4-flash")
    assert (ds_flash_prs["merged"], ds_flash_prs["open"], ds_flash_prs["total"]) == (1, 0, 1)
    assert [(i["number"], i["match"], i["matched_alias"]) for i in ds_flash_prs["items"]] == [(100, "base", "deepseek-v4")]
    ds_pro_prs = prs_of("deepseek-v4-pro")
    assert (ds_pro_prs["merged"], ds_pro_prs["open"], ds_pro_prs["total"]) == (1, 0, 1)
    assert [(i["number"], i["match"], i["matched_alias"]) for i in ds_pro_prs["items"]] == [(100, "base", "deepseek-v4")]
    ds41_prs = prs_of("deepseek-v4.1-flash")
    assert (ds41_prs["merged"], ds41_prs["open"], ds41_prs["total"]) == (1, 2, 3)
    assert {i["number"] for i in ds41_prs["items"]} == {101, 201, 207}
    assert all(i["match"] == "base" for i in ds41_prs["items"])
    assert ds_flash_prs["items"][0]["number"] != 101  # V4.1 does not count as V4

    glm_prs = prs_of("glm-5.3")
    assert (glm_prs["merged"], glm_prs["open"], glm_prs["total"]) == (1, 1, 2)
    assert {i["number"] for i in glm_prs["items"]} == {103, 203}  # Flash-only 102/209 excluded
    glm_flash_prs = prs_of("glm-5.3-flash")
    assert (glm_flash_prs["merged"], glm_flash_prs["open"], glm_flash_prs["total"]) == (2, 1, 3)
    assert {i["number"] for i in glm_flash_prs["items"]} == {102, 103, 209}
    assert all(i["match"] == "variant" for i in glm_flash_prs["items"])

    top64_prs = prs_of("glm-5-top64-pruned")
    assert (top64_prs["merged"], top64_prs["open"], top64_prs["total"], top64_prs["items"]) == (0, 0, 0, [])
    glm52_prs = prs_of("glm-5.2")
    assert (glm52_prs["merged"], glm52_prs["open"], glm52_prs["total"]) == (1, 0, 1)
    assert glm52_prs["items"][0]["number"] == 107

    kimi_prs = prs_of("kimi-k3")
    assert (kimi_prs["merged"], kimi_prs["open"], kimi_prs["total"]) == (1, 0, 1)
    kimi_item = kimi_prs["items"][0]
    assert kimi_item["number"] == 104 and kimi_item["revert"] is True
    assert kimi_item["match"] == "base" and kimi_item["matched_alias"] == "kimi-k3"

    qwen27_prs = prs_of("qwen3.6-27b")
    assert (qwen27_prs["merged"], qwen27_prs["open"], qwen27_prs["total"]) == (1, 1, 2)
    assert {(i["number"], i["match"], i["matched_alias"]) for i in qwen27_prs["items"]} == {
        (105, "variant", "qwen3.6 + 27b"),
        (202, "base", "qwen3.5/qwen3.6"),
    }
    qwen35b_prs = prs_of("qwen3.6-35b-a3b")
    assert (qwen35b_prs["merged"], qwen35b_prs["open"], qwen35b_prs["total"]) == (1, 2, 3)
    assert {(i["number"], i["match"]) for i in qwen35b_prs["items"]} == {
        (105, "variant"), (202, "base"), (208, "variant"),
    }
    qwen35_prs = prs_of("qwen3.5-397b")
    assert (qwen35_prs["merged"], qwen35_prs["open"], qwen35_prs["total"]) == (0, 1, 1)
    assert qwen35_prs["items"][0]["number"] == 202
    qwen8_prs = prs_of("qwen3-8b")
    assert (qwen8_prs["merged"], qwen8_prs["open"], qwen8_prs["total"]) == (0, 1, 1)
    assert qwen8_prs["items"][0]["number"] == 204
    moon_prs = prs_of("moonshotai-moonlight-16b-a3b")
    assert (moon_prs["merged"], moon_prs["open"], moon_prs["total"]) == (1, 0, 1)
    assert moon_prs["items"][0]["number"] == 106

    # Hidden/diffusion PRs (205 Qwen-Image, 206 GLM-5.4) leak into no row; items
    # are sorted newest first; no deepseek-label filtering (100/101 have only the
    # deepseek label but are in the label:npu snapshot) and no title-tag rules.
    all_pr_numbers = {
        item["number"]
        for record in document["models"]
        for item in record["prs"]["items"]
    }
    assert 205 not in all_pr_numbers and 206 not in all_pr_numbers
    assert {i["number"] for i in ds41_prs["items"]} == {101, 201, 207}
    assert [i["number"] for i in ds41_prs["items"]] == [201, 101, 207]
    assert all(record["fields_status"]["prs"] == "confirmed" for record in document["models"])
    # P-11: required/matrix computed provisionally; formal P-09 remains pending.
    assert all(record["ci"]["required_cells_pending"] is False for record in document["models"])
    assert all(record["ci"]["required_cells_provisional"] is True for record in document["models"])
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]


def test_missing_npu_tests_source_contract(tmp_path: Path):
    """Missing registered-NPU-test inventory => pending blocks + warning, never 0."""
    data_dir = write_fixture_data(tmp_path, with_tests=False)
    models = [
        {
            **model("deepseek-v4.1", "DeepSeek-V4.1", "DeepSeek"),
            "recipes": [DEEPSEEK_PATH],
            "ci": {"suites": ["nightly-test-1-npu-a3"]},
            "tests": {"aliases": ["deepseek-v4.1"]},
        }
    ]
    config = base_config(models, required_cells_pending=True, checkpoint_source_pending=False)
    jobs = [ci_job("nightly-test-1-npu-a3", hardware="a3", job_id=11, conclusion="success")]
    document, site = _collect(tmp_path, config, jobs=jobs, data_dir=data_dir)
    assert json.loads((site / "api" / "day0" / "status.json").read_text(encoding="utf-8")) == document
    _assert_envelope(document)
    assert document["available"] is True
    assert document["degraded"] is True
    assert [warning["code"] for warning in document["warnings"]] == ["TESTS_SOURCE_MISSING"]
    assert "stays pending" in document["warnings"][0]["message"]
    assert document["sources"]["tests_source"] == "registered-npu-tests"
    assert document["sources"]["tests_source_pending"] is True
    assert document["sources"]["tests_data_loaded"] is False
    assert document["modules"]["tests"] == {"status": "pending", "pending": []}
    record = document["models"][0]
    tests = record["tests"]
    assert tests["available"] is False and tests["pending"] is True
    assert (tests["total"], tests["scheduled"], tests["not_scheduled"]) == (None, None, None)
    assert tests["items"] == []
    assert tests["note"] == "registered NPU test data unavailable"
    assert tests["source_commit"] == FIXTURE_COMMIT
    assert record["status"] == "passing"
    assert record["prs"]["pending"] is True  # no PR alias config; snapshot available
    assert document["summary"]["required_cells"] == {"covered": None, "missing": None, "total": None}


def test_missing_prs_snapshot_contract(tmp_path: Path):
    """Missing NPU PR snapshot => pending blocks + warning, never fake zeros."""
    models = [
        {
            **model("deepseek-v4.1", "DeepSeek-V4.1", "DeepSeek"),
            "recipes": [DEEPSEEK_PATH],
            "ci": {"suites": ["nightly-test-1-npu-a3"]},
            "prs": {"aliases": ["deepseek-v4.1"]},
        }
    ]
    config = base_config(models, required_cells_pending=True, checkpoint_source_pending=False)
    jobs = [ci_job("nightly-test-1-npu-a3", hardware="a3", job_id=11, conclusion="success")]
    document, site = _collect(tmp_path, config, jobs=jobs, prs=False)
    assert json.loads((site / "api" / "day0" / "status.json").read_text(encoding="utf-8")) == document
    _assert_envelope(document)
    assert document["available"] is True
    assert document["degraded"] is True
    assert document["warnings"] == [
        {
            "code": "PRS_SOURCE_MISSING",
            "message": document["warnings"][0]["message"],
            "source": str(site / "api" / "npu-prs" / "merged-trend.json"),
            "at": "2026-12-24T13:30:00Z",
        }
    ]
    assert "stays pending" in document["warnings"][0]["message"]
    assert document["sources"]["prs_source"] == "npu-prs"
    assert document["sources"]["prs_source_pending"] is True
    assert document["sources"]["prs_data_loaded"] is False
    assert document["modules"]["prs"] == {"status": "pending", "pending": []}
    record = document["models"][0]
    assert record["fields_status"]["prs"] == "pending"
    prs = record["prs"]
    assert prs["available"] is False and prs["pending"] is True
    assert prs["total"] is None and prs["merged"] is None and prs["open"] is None
    assert prs["items"] == []
    assert prs["note"] == "NPU PR snapshot unavailable"
    assert document["rules"]["prs"]["missing_snapshot"] == "pending_with_warning"
    # CI still computed; P-09 still pending.
    assert record["status"] == "passing"
    assert document["summary"]["required_cells"] == {"covered": None, "missing": None, "total": None}
    assert document["pending"] == ["required_cells"]


def test_required_cells_pending_contract_with_model_list_and_ci(tmp_path: Path):
    """P-09 pending keeps required-cell coverage pending/null while CI status computes."""
    models = [
        {
            **model("deepseek-v4.1", "DeepSeek-V4.1", "DeepSeek", variants="Flash"),
            "recipes": [DEEPSEEK_PATH],
            "ci": {"suites": ["nightly-test-1-npu-a3"]},
        }
    ]
    config = base_config(models, required_cells_pending=True)
    jobs = [ci_job("nightly-test-1-npu-a3", hardware="a3", job_id=11, conclusion="success")]
    document, site = _collect(tmp_path, config, jobs=jobs)
    assert json.loads((site / "api" / "day0" / "status.json").read_text(encoding="utf-8")) == document
    _assert_envelope(document)
    assert document["available"] is True
    assert document["pending"] == ["required_cells"]
    assert [item["id"] for item in document["pending_details"]] == ["P-09"]
    record = document["models"][0]
    assert record["status"] == "passing"  # CI status is not pending for P-02/P-09
    assert record["fields_status"]["ci"] == "confirmed"
    assert record["ci"]["required_cells_pending"] is True
    assert record["ci"]["pass_rate"] == 100.0
    assert {cell["status"] for cell in record["recipe"]["required_cells"]} == {"pending"}
    assert record["ci"]["coverage_matrix"] == {
        "A3": {"w8a8": "pending", "w4a8": "pending"},
        "A5": {"fp4": "pending"},
    }
    summary = document["summary"]
    assert summary["ci"] == {"jobs_passing": 1, "jobs_rated": 1, "pass_rate": 100.0}
    assert summary["required_cells"] == {"covered": None, "missing": None, "total": None}
    assert document["modules"]["ci"] == {"status": "ready", "pending": []}
    assert document["modules"]["required_cells"] == {"status": "pending", "pending": ["P-09"]}
    assert document["modules"]["recipes"] == {"status": "ready", "pending": ["P-09"]}
    assert document["rules"]["required_cells"] == {
        "pending": True,
        "provisional_basis": "all_static_a3_a5_cells_from_all_matched_recipes",
        "excludes": ["a2", "dynamic_no_static_cells"],
        "pending_id": "P-09",
    }
    # No coverage-gap signal is claimed while required cells are pending.
    assert [signal["type"] for signal in record["signals"]] == ["missing_image"]


def test_available_model_list_status_contract(tmp_path: Path):
    models = [
        {
            **model("deepseek-v4.1", "DeepSeek-V4.1", "DeepSeek", variants="Flash"),
            "aliases": ["DeepSeek-V4.1-Flash"],
            "recipes": [DEEPSEEK_PATH],
            "ci": {"suites": ["nightly-test-1-npu-a3"], "shared_suites": ["extra-a-test-npu"]},
            "checkpoints": [
                {
                    "source": "huggingface",
                    "id": "deepseek-ai/DeepSeek-V4.1-Flash",
                    "url": "https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash",
                    "status": "unverified",
                }
            ],
        },
        {
            **model("glm-5.1", "GLM-5.1", "GLM"),
            "recipes": [GLM_PATH],
            "ci": {"suites": ["glm-a3"]},
        },
    ]
    config = base_config(models, checkpoint_source_pending=False)
    jobs = [
        ci_job("nightly-test-1-npu-a3", hardware="a3", job_id=11, conclusion="success"),
        ci_job("extra-a-test-npu", hardware="a3", job_id=12, conclusion="success"),
        ci_job("glm-a3", hardware="a3", job_id=21, conclusion="failure"),
    ]
    document, site = _collect(tmp_path, config, jobs=jobs)

    assert json.loads((site / "api" / "day0" / "status.json").read_text(encoding="utf-8")) == document
    _assert_envelope(document)
    assert document["available"] is True
    assert document["pending"] == []
    assert document["pending_details"] == []
    assert document["families"] == ["DeepSeek", "GLM"]
    assert len(document["models"]) == 2
    assert set(document) >= {
        "schema_version",
        "generated_at",
        "timezone",
        "source",
        "degraded",
        "warnings",
        "available",
        "families",
        "statuses",
        "models",
        "summary",
        "signals",
        "sources",
        "pending",
    }

    for record in document["models"]:
        assert record["status"] in STATUS_ENUM
        assert isinstance(record["status_detail"], str) and record["status_detail"]
        assert record["family"] in document["families"]
        assert set(record["fields_status"]) == {
            "ci",
            "recipe",
            "checkpoints",
            "deployment",
            "prs",
        }
        assert set(record["fields_status"].values()) <= FIELD_STATUSES
        assert record["deployment"]["status"] == "pending"
        assert record["prs"]["pending"] is True
        ci = record["ci"]
        assert ci["mapping_status"] in {"pending", "configured", "missing"}
        assert ci["pass_rate"] is None or isinstance(ci["pass_rate"], (int, float))
        assert ci["jobs_total"] is None or isinstance(ci["jobs_total"], int)
        assert ci["jobs_passed"] is None or isinstance(ci["jobs_passed"], int)
        assert isinstance(ci["jobs"], list)
        for job in ci["jobs"]:
            assert {"workflow", "suite", "status", "verdict", "hardware", "html_url"} <= set(job)
            assert job["verdict"] in {"passing", "failing", "no_result", "in_progress"}
            assert job["scope"] in {"model", "shared"}
        assert isinstance(ci["coverage_matrix"], dict)
        for hw, columns in ci["coverage_matrix"].items():
            assert hw in {"A3", "A5"}
            for status in columns.values():
                assert status in {"covered", "missing", "pending", "unknown", "not_scheduled"}
        recipe = record["recipe"]
        assert recipe["status"] in {"matched", "missing", "pending"}
        assert isinstance(recipe["files"], list)
        assert isinstance(recipe["required_cells"], list)
        for cell in recipe["required_cells"]:
            assert cell["status"] in CELL_STATUSES
            assert {"key", "hw", "verified", "recipe_path"} <= set(cell)
        assert set(recipe["image"]) == {"a3", "a5"}
        for image in recipe["image"].values():
            assert image["source"] in IMAGE_SOURCES
            assert image["status"] in IMAGE_STATUSES
            assert "ci_default" not in image["source"]
        assert isinstance(record["checkpoints"], list)
        for checkpoint in record["checkpoints"]:
            assert checkpoint["source"] in {"huggingface", "modelscope", "internal", "unknown"}
            assert checkpoint["status"] in {"confirmed", "unverified", "missing", "pending"}
        for signal in record["signals"]:
            assert signal["type"] in SIGNAL_TYPES
            assert signal["severity"] in SIGNAL_SEVERITIES
            assert signal["model"] == record["key"]
            assert signal["message"]

    summary = document["summary"]
    assert summary["models"] == 2
    assert summary["by_status"]["passing"] == 1
    assert summary["by_status"]["failing"] == 1
    assert summary["with_ci"] == 2
    assert summary["with_recipe"] == 2
    assert summary["with_checkpoint"] == 1
    assert summary["deployable"] is None
    assert summary["ci"] == {"jobs_passing": 1, "jobs_rated": 2, "pass_rate": 50.0}
    assert summary["required_cells"] == {"covered": 5, "missing": 2, "total": 7}
    assert {signal["type"] for signal in document["signals"]} == {
        "missing_image",
        "coverage_gap",
        "ci_failing",
    }
    assert document["sources"]["ci_data_loaded"] is True
    assert document["sources"]["ci_source"] == "nightly-ci"
    assert document["modules"]["ci"]["status"] == "ready"
