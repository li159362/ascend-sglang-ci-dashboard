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
    write_fixture_data,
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
) -> tuple[dict[str, Any], Path]:
    data = data_dir if data_dir is not None else write_fixture_data(tmp_path)
    site = tmp_path / "site"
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
        # Direct nightly A5 failure for DeepSeek-V4 Flash.
        ci_job("nightly-acc-test-4-npu-a5", hardware="a5", job_id=1, conclusion="failure"),
        # extra-* comes from nightly-pr-test-npu; extra-a-test-npu has no hardware.
        ci_job(
            "extra-a-test-npu",
            workflow="nightly-pr-test-npu.yml",
            hardware=None,
            job_id=2,
            conclusion="success",
        ),
        # Two multi-node cases in the same suite: exact case matching is required.
        ci_job(
            "multi-node-poc",
            case="deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa",
            hardware=None,
            job_id=3,
            conclusion="success",
        ),
        ci_job(
            "multi-node-poc",
            case="glm_5_3_flash_w8a8_1p1d_16p_gpqa",
            hardware=None,
            job_id=4,
            conclusion="success",
        ),
    ]
    document, site = _collect(tmp_path, config, jobs=jobs)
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
    # Final P-01/P-09/P-03 remain pending; P-10 is recorded as provisional metadata
    # only (no separate API pending key) and P-02 is answered.
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]
    assert [item["id"] for item in document["pending_details"]] == ["P-01", "P-09", "P-03"]
    assert [item["key"] for item in document["pending_details"]] == document["pending"]
    assert "P-10" not in [item["id"] for item in document["pending_details"]]
    p01 = document["pending_details"][0]
    assert "provisional" in p01["description"].lower()
    assert "P-10" in p01["description"]
    assert "Provisional list of 13 models" in p01["current_handling"]
    p09 = document["pending_details"][1]
    assert "14 recipes / 40 NPU cells" in p09["current_handling"]
    assert document["rules"]["model_list"] == {
        "pending": True,
        "provisional": True,
        "pending_ids": ["P-01", "P-10"],
        "provisional_pending_id": "P-10",
    }
    assert document["rules"]["required_cells"]["pending"] is True

    # CI is computed despite provisional P-01/P-09; required-cell summary stays null.
    summary = document["summary"]
    assert summary["models"] == 13
    assert summary["by_status"]["passing"] == 3
    assert summary["by_status"]["failing"] == 1
    assert summary["by_status"]["not_scheduled"] == 9
    assert summary["with_ci"] == 4
    assert summary["with_recipe"] == 1  # only deepseek-v4_1.jsx exists in fixtures
    assert summary["with_checkpoint"] is None
    assert summary["deployable"] is None
    assert summary["ci"] == {"jobs_passing": 3, "jobs_rated": 4, "pass_rate": 75.0}
    assert summary["required_cells"] == {"covered": None, "missing": None, "total": None}

    modules = document["modules"]
    assert modules["models"] == {"status": "pending", "pending": ["P-01"]}
    assert modules["ci"] == {"status": "ready", "pending": []}
    assert modules["recipes"] == {"status": "ready", "pending": ["P-09"]}
    assert modules["required_cells"] == {"status": "pending", "pending": ["P-09"]}
    assert modules["checkpoints"] == {"status": "pending", "pending": ["P-03"]}
    assert modules["signals"]["status"] == "partial"
    assert document["sources"]["ci_data_loaded"] is True
    assert document["sources"]["required_cells_pending"] is True
    assert document["degraded"] is False
    assert document["warnings"] == []

    by_key = {record["key"]: record for record in document["models"]}
    assert by_key["deepseek-v4-flash"]["status"] == "failing"
    assert by_key["deepseek-v4-pro"]["status"] == "passing"
    assert by_key["glm-5.3-flash"]["status"] == "passing"
    assert by_key["kimi-k3"]["status"] == "not_scheduled"
    # Multi-node job case is preserved and only the exact mapped case is counted.
    pro_jobs = by_key["deepseek-v4-pro"]["ci"]["jobs"]
    assert [(job["suite"], job["case"], job["verdict"]) for job in pro_jobs] == [
        ("multi-node-poc", "deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa", "passing")
    ]
    assert pro_jobs[0]["hardware"] is None
    flash_jobs = by_key["glm-5.3-flash"]["ci"]["jobs"]
    assert [(job["case"], job["verdict"]) for job in flash_jobs] == [
        ("glm_5_3_flash_w8a8_1p1d_16p_gpqa", "passing")
    ]
    # Every recipe cell stays pending (P-09); no final required-cell total is claimed.
    for record in document["models"]:
        assert all(cell["status"] == "pending" for cell in record["recipe"]["required_cells"])
        assert record["ci"]["required_cells_pending"] is True
    assert by_key["deepseek-v4.1-flash"]["recipe"]["required_cells"]  # fixture recipe
    assert by_key["glm-5.3"]["recipe"]["status"] == "missing"
    assert "The model list is provisional (P-01 final / P-10 pending)" in document["recipe_parser"]["note"]
    assert "Required-cell rules are pending (P-09)" in document["recipe_parser"]["note"]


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
