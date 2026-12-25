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


def test_shipped_config_is_pending_and_empty():
    config = load_config(REAL_CONFIG_PATH)
    assert config.version == 1
    assert config.timezone == "Asia/Shanghai"
    assert config.models == ()
    assert config.model_list_pending is True
    # P-02 answered: workflows are confirmed; P-09 required cells are pending.
    assert config.workflows_pending is False
    assert config.required_cells_pending is True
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
    # P-02 no longer appears as a pending input.
    assert "workflows" not in [item["key"] for item in details]
    assert "P-02" not in [item["id"] for item in details]

    p09 = details[1]
    assert p09["priority"] == "P0"
    assert "multiple recipe options" in p09["description"]
    assert "all static A3/A5 cells" in p09["description"]
    assert "4 unverified" in p09["description"]
    assert "runModes=python" in p09["description"]
    assert "14 recipes / 40 NPU cells" in p09["current_handling"]
    assert "36 verified / 4 unverified" in p09["current_handling"]
    assert "Dynamic / no-static-cell A3/A5 recipes (6)" in p09["current_handling"]
    assert "A2 are excluded" in p09["current_handling"]
    assert "required_cells_pending: false" in p09["resolution"]

    assert config.workflow_groups["nightly-test-npu.yml"] == "nightly"
    assert config.workflow_groups["pr-test-npu.yml"] == "pr"
    assert config.workflow_aliases["npu_nightly"] == "nightly-test-npu.yml"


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
