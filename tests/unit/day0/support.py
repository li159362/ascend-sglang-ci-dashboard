"""Shared fixtures for Day-0 unit/contract tests (no network, no real clone needed)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from collector.common.timeutil import parse_utc

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURE_CONFIGS = REPO_ROOT / "tests" / "fixtures" / "day0" / "configs"
REAL_RECIPE_ROOT = REPO_ROOT / "data" / "cache" / "sglang" / "docs" / "src" / "snippets" / "configs"
REAL_DATA_DIR = REPO_ROOT / "data"
REAL_CONFIG_PATH = REPO_ROOT / "config" / "day0_models.yml"

FIXTURE_COMMIT = "fixture-commit-0123456789abcdef"
NOW = parse_utc("2026-12-24T13:30:00Z")
NOW_ISO = "2026-12-24T13:30:00Z"

# DeepSeek-V4.1 fixture recipe: 4 NPU cells, no A3/A5 image, function runModes.
DEEPSEEK_PATH = "docs/src/snippets/configs/deepseek-ai/deepseek-v4_1.jsx"
GLM_PATH = "docs/src/snippets/configs/zai-org/glm-5.1-ascend.jsx"
QWEN3_PATH = "docs/src/snippets/configs/Qwen/qwen3-ascend.jsx"

DEEPSEEK_CELL_KEYS = {
    "hw=a3|nodes=single|quant=w8a8|strategy=balanced|variant=flash-1017",
    "hw=a5|nodes=single|quant=fp4|strategy=balanced|variant=flash-1017",
    "hw=a3|nodes=single|quant=w4a8|strategy=balanced|variant=flash-1214",
    "hw=a5|nodes=single|quant=fp4|strategy=balanced|variant=flash-1214",
}


def write_fixture_tests(data_dir: Path) -> None:
    """Create a minimal registered-NPU-test inventory + multi-node workflow."""
    repo = data_dir / "cache" / "sglang"
    files = {
        "test/registered/npu/accuracy/deepseek_v4_1/test_npu_deepseek_v4_1_sample.py": (
            'register_npu_ci(est_time=1, suite="nightly-acc-test-2-npu-a3", nightly=True)\n'
        ),
        "test/registered/npu/accuracy/qwen3_6_27b/test_npu_qwen3_6_27b_sample.py": (
            'register_npu_ci(est_time=1, suite="extra-c-acc-test-2-npu-a3", nightly=True)\n'
        ),
        "test/registered/npu/performance/qwen3_6_35b_a3b/test_npu_qwen3_6_35b_a3b_sample.py": (
            'register_npu_ci(est_time=1, suite="nightly-perf-test-2-npu-a3", nightly=True)\n'
        ),
        "test/registered/npu/accuracy/qwen3-8b/test_npu_qwen3_8b_sample.py": (
            'register_npu_ci(est_time=1, suite="full-acc-test-2-npu-a3", nightly=True)\n'
        ),
        "test/registered/npu/performance/deepseek_v4_flash/test_npu_deepseek_v4_flash_sample.py": (
            'register_npu_ci(est_time=1, suite="", nightly=True)\n'
        ),
    }
    for rel, content in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    workflow = repo / ".github" / "workflows" / "nightly-test-npu.yml"
    workflow.parent.mkdir(parents=True, exist_ok=True)
    workflow.write_text(
        "name: Nightly Test NPU\n"
        "jobs:\n"
        "  multi-node-poc:\n"
        "    name: multi-node-poc\n"
        "    strategy:\n"
        "      matrix:\n"
        "        test_config:\n"
        "          - name: deepseek_v4_flash_sample\n"
        "            test_case: test/registered/npu/performance/deepseek_v4_flash/test_npu_deepseek_v4_flash_sample.py\n",
        encoding="utf-8",
    )


def write_fixture_data(base: Path, *, with_tests: bool = True) -> Path:
    """Create a temp ``data`` tree with fixture recipes (+ minimal NPU tests)."""
    data_dir = base / "data"
    target = data_dir / "cache" / "sglang" / "docs" / "src" / "snippets" / "configs"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(FIXTURE_CONFIGS, target)
    if with_tests:
        write_fixture_tests(data_dir)
    return data_dir


def base_config(
    models: list[dict[str, Any]] | None = None,
    *,
    required_cells_pending: bool | None = None,
    required_rule: str = "quant_cell_p09",
    checkpoint_source_pending: bool = False,
    models_provisional: bool = False,
    window_days: int = 14,
    recipe_commit: str | None = FIXTURE_COMMIT,
    **overrides: Any,
) -> dict[str, Any]:
    """Build an inline Day-0 config for fixture data.

    ``required_cells_pending`` defaults to ``True`` while the model list is
    empty (shipped pending state) and to ``False`` once models are supplied
    (as if P-09 were answered) unless a test passes it explicitly. P-02
    workflows are confirmed (``workflows_pending`` is metadata only).

    ``required_rule`` defaults to the legacy ``quant_cell_p09`` rule so the
    existing quant-cell P-09 regression tests keep covering that explicit mode;
    P-11 tests and the shipped config pass ``required_rule="model_hw_p11"``.
    """
    config: dict[str, Any] = {
        "version": 1,
        "timezone": "Asia/Shanghai",
        "models": models or [],
        "required_cells_pending": (not (models or [])) if required_cells_pending is None else required_cells_pending,
        "required_rule": required_rule,
        "required_cells_provisional": required_rule == "model_hw_p11",
        "models_provisional": models_provisional,
        "status": {
            "window_days": window_days,
            "include_workflows": [
                "nightly-test-npu.yml",
                "nightly-pr-test-npu.yml",
                "pr-test-npu.yml",
            ],
            "manual_workflows": ["full-test-npu.yml"],
            "manual_policy": "separate_not_counted",
            "workflows_pending": False,
        },
        "sources": {
            "repo": "sgl-project/sglang",
            "recipe_cache_dir": "cache/sglang",
            "recipe_root": "docs/src/snippets/configs",
            "recipe_commit": recipe_commit,
        },
        "checkpoint_policy": {"source_pending": checkpoint_source_pending, "links_only": True, "verify_available": False},
        "image_policy": {"source": "recipe", "ci_default_as_recipe": False, "missing_label": "recipe 未声明"},
    }
    config.update(overrides)
    return config


def pending_config() -> dict[str, Any]:
    """Inline config with no models and pending required-cell rules/checkpoints (P-01/P-09/P-03)."""
    return base_config([], checkpoint_source_pending=True)


def model(
    key: str,
    name: str,
    family: str = "Test",
    **overrides: Any,
) -> dict[str, Any]:
    entry: dict[str, Any] = {"key": key, "name": name, "family": family}
    entry.update(overrides)
    return entry


def ci_job(
    suite: str,
    *,
    workflow: str = "nightly-test-npu.yml",
    hardware: str | None = "a3",
    status: str = "completed",
    conclusion: str | None = "success",
    when: str = "2026-12-20T10:00:00Z",
    job_id: int = 1001,
    run_id: int = 5001,
    html_url: str | None = None,
    name: str | None = None,
    case: str | None = None,
) -> dict[str, Any]:
    return {
        "workflow": workflow,
        "suite": suite,
        "case": case,
        "hardware": hardware,
        "status": status,
        "conclusion": conclusion,
        "completed_at": when if status == "completed" else None,
        "created_at": when,
        "job_id": job_id,
        "run_id": run_id,
        "html_url": html_url or f"https://github.com/sgl-project/sglang/actions/runs/{run_id}/job/{job_id}",
        "name": name or suite,
    }

def pr_item(
    number: int,
    title: str,
    *,
    state: str = "merged",
    author: str = "tester",
    merged_at: str | None = "2026-12-20T10:00:00Z",
    created_at: str = "2026-12-19T10:00:00Z",
    url: str | None = None,
    repo: str = "sgl-project/sglang",
    labels: list[str] | None = None,
) -> dict[str, Any]:
    """Build one NPU PR snapshot row (already identity=label:npu)."""
    data: dict[str, Any] = {
        "number": number,
        "repo": repo,
        "title": title,
        "author": author,
        "url": url or f"https://github.com/{repo}/pull/{number}",
        "state": state,
        "created_at": created_at,
        "merged_at": merged_at if state == "merged" else None,
        "closed_at": merged_at if state == "merged" else None,
        "labels": labels if labels is not None else ["npu"],
        "criteria": ["label:npu"],
    }
    return data


def write_prs_snapshot(
    site_dir: Path,
    *,
    merged: list[dict[str, Any]] | None = None,
    open_prs: list[dict[str, Any]] | None = None,
    start: str = "2025-12-26",
    end: str = "2026-12-25",
    generated_at: str = "2026-12-25T02:51:28Z",
    open_available: bool = True,
) -> None:
    """Write minimal NPU PR snapshots under ``site_dir/api/npu-prs``."""
    import json

    target = site_dir / "api" / "npu-prs"
    target.mkdir(parents=True, exist_ok=True)
    merged_doc = {
        "schema_version": "0.1",
        "generated_at": generated_at,
        "start": start,
        "end": end,
        "base": "main",
        "covered_from": start,
        "degraded": False,
        "warnings": [],
        "stats": {"total": len(merged or [])},
        "rules": {"sections": {"status": "pending"}},
        "npu_prs": list(merged or []),
    }
    open_doc = {
        "schema_version": "0.1",
        "generated_at": generated_at,
        "available": open_available,
        "degraded": False,
        "warnings": [],
        "stats": {"total": len(open_prs or [])},
        "rules": {"sections": {"status": "pending"}},
        "open_prs": list(open_prs or []),
    }
    (target / "merged-trend.json").write_text(
        json.dumps(merged_doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (target / "open.json").write_text(
        json.dumps(open_doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
