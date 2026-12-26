from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml

from collector.nightly_ci.config import LineConfig, NightlyConfig, SlotConfig, load_config

REPO_ROOT = Path(__file__).resolve().parents[3]
REPO_CONFIG = REPO_ROOT / "config" / "nightly_ci.yml"

EXPECTED_LINES = (
    ("npu_nightly", "Nightly Test (NPU)", "npu", "test", "nightly-test-npu.yml", "0 16 * * *"),
    (
        "npu_nightly_pr",
        "Nightly PR Test (NPU)",
        "npu",
        "test",
        "nightly-pr-test-npu.yml",
        "0 8,20 * * *",
    ),
    (
        "npu_image",
        "Release Docker Images Nightly (NPU)",
        "npu",
        "image_build",
        "release-docker-npu-nightly.yml",
        "0 14 * * *",
    ),
)
LINE_IDS = tuple(line[0] for line in EXPECTED_LINES)
EXPECTED_LINE_METADATA = tuple(line[:5] for line in EXPECTED_LINES)
EXPECTED_SLOT_CRONS = tuple((line[0], line[5]) for line in EXPECTED_LINES)
CONDITIONAL_JOBS = (
    "multi-node-poc-accuracy-odd-day",
    "multi-node-poc-accuracy-even-day",
)

BASE_CONFIG: dict[str, Any] = {
    "timezone": "Asia/Shanghai",
    "grace_minutes": 240,
    "windows": [7, 14],
    "backfill_days": 14,
    "file_level_recent_days": 7,
    "log_max_workers": 3,
    "lines": [
        {
            "id": "npu_nightly",
            "label": "Nightly Test (NPU)",
            "vendor": "npu",
            "kind": "test",
            "repo": "sgl-project/sglang",
            "workflow_file": "nightly-test-npu.yml",
            "expected_slots": [{"cron": "0 16 * * *", "tz": "UTC"}],
        }
    ],
}


def write_config(tmp_path: Path, data: dict[str, Any]) -> Path:
    path = tmp_path / "nightly_ci.yml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_repo_config_has_three_npu_lines_in_expected_order() -> None:
    config = load_config(REPO_CONFIG)
    assert isinstance(config, NightlyConfig)
    assert tuple(line.id for line in config.lines) == LINE_IDS


def test_repo_config_top_level_values() -> None:
    config = load_config(REPO_CONFIG)
    assert config.timezone == "Asia/Shanghai"
    assert config.windows == (7, 14)
    assert config.backfill_days == 14
    assert config.file_level_recent_days == 7
    assert config.log_max_workers == 3


@pytest.mark.parametrize(
    ("line_id", "label", "vendor", "kind", "workflow_file"),
    EXPECTED_LINE_METADATA,
    ids=LINE_IDS,
)
def test_repo_config_line_metadata(
    line_id: str,
    label: str,
    vendor: str,
    kind: str,
    workflow_file: str,
) -> None:
    config = load_config(REPO_CONFIG)
    line = config.line(line_id)
    assert isinstance(line, LineConfig)
    assert line.id == line_id
    assert line.label == label
    assert line.vendor == vendor
    assert line.kind == kind
    assert line.repo == "sgl-project/sglang"
    assert line.workflow_file == workflow_file
    assert line.enabled is True


@pytest.mark.parametrize(("line_id", "cron"), EXPECTED_SLOT_CRONS, ids=LINE_IDS)
def test_repo_config_line_has_one_utc_slot_with_default_grace(line_id: str, cron: str) -> None:
    config = load_config(REPO_CONFIG)
    line = config.line(line_id)
    assert isinstance(line.expected_slots, tuple)
    assert line.expected_slots == (SlotConfig(cron=cron, tz="UTC", grace_minutes=240),)


def test_repo_config_npu_image_is_image_build() -> None:
    config = load_config(REPO_CONFIG)
    assert config.line("npu_image").kind == "image_build"


def test_repo_config_npu_nightly_conditional_jobs() -> None:
    config = load_config(REPO_CONFIG)
    assert config.line("npu_nightly").conditional_jobs == CONDITIONAL_JOBS


@pytest.mark.parametrize(
    "line_id",
    ["npu_nightly_pr", "npu_image"],
)
def test_repo_config_other_lines_have_no_conditional_jobs(line_id: str) -> None:
    config = load_config(REPO_CONFIG)
    assert config.line(line_id).conditional_jobs == ()


def test_repo_config_npu_nightly_multi_node_hardware() -> None:
    config = load_config(REPO_CONFIG)
    assert config.line("npu_nightly").multi_node_hardware == "a3"
    assert config.line("npu_nightly_pr").multi_node_hardware is None
    assert config.line("npu_image").multi_node_hardware is None


def test_line_config_multi_node_hardware_defaults_none_and_validates(tmp_path: Path) -> None:
    assert load_config(write_config(tmp_path, copy.deepcopy(BASE_CONFIG))).line(
        "npu_nightly"
    ).multi_node_hardware is None

    data = copy.deepcopy(BASE_CONFIG)
    data["lines"][0]["multi_node_hardware"] = "A3"
    assert load_config(write_config(tmp_path, data)).line("npu_nightly").multi_node_hardware == "a3"

    for bad in ("a4", "", 3, ["a3"]):
        data = copy.deepcopy(BASE_CONFIG)
        data["lines"][0]["multi_node_hardware"] = bad
        with pytest.raises(ValueError, match="multi_node_hardware"):
            load_config(write_config(tmp_path, data))


def test_repo_config_line_lookup_returns_matching_line() -> None:
    config = load_config(REPO_CONFIG)
    line = config.line("npu_nightly_pr")
    assert isinstance(line, LineConfig)
    assert line.id == "npu_nightly_pr"


def test_line_lookup_unknown_id_raises_key_error() -> None:
    config = load_config(REPO_CONFIG)
    with pytest.raises(KeyError):
        config.line("does_not_exist")


def test_line_config_enabled_defaults_to_true() -> None:
    slot = SlotConfig("0 0 * * *", "UTC", 240)
    line = LineConfig(
        "line",
        "Line",
        "npu",
        "test",
        "sgl-project/sglang",
        "line.yml",
        (slot,),
        (),
    )
    assert line.enabled is True


def test_load_config_accepts_minimal_config(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path, copy.deepcopy(BASE_CONFIG)))
    line = config.line("npu_nightly")
    assert line.expected_slots == (SlotConfig("0 16 * * *", "UTC", 240),)
    assert line.conditional_jobs == ()
    assert line.enabled is True


def test_load_config_applies_slot_grace_override(tmp_path: Path) -> None:
    data = copy.deepcopy(BASE_CONFIG)
    data["lines"][0]["expected_slots"][0]["grace_minutes"] = 90
    config = load_config(write_config(tmp_path, data))
    assert config.line("npu_nightly").expected_slots[0].grace_minutes == 90


def test_load_config_rejects_non_mapping_document(tmp_path: Path) -> None:
    path = tmp_path / "nightly_ci.yml"
    path.write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(ValueError, match="mapping"):
        load_config(path)


@pytest.mark.parametrize(
    "field",
    [
        "timezone",
        "grace_minutes",
        "windows",
        "backfill_days",
        "file_level_recent_days",
        "log_max_workers",
        "lines",
    ],
)
def test_load_config_rejects_missing_top_level_field(tmp_path: Path, field: str) -> None:
    data = copy.deepcopy(BASE_CONFIG)
    del data[field]
    with pytest.raises(ValueError, match=field):
        load_config(write_config(tmp_path, data))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("timezone", ""),
        ("timezone", None),
        ("grace_minutes", 0),
        ("grace_minutes", "240"),
        ("windows", []),
        ("windows", [7, "14"]),
        ("windows", "7,14"),
        ("backfill_days", 0),
        ("file_level_recent_days", -1),
        ("log_max_workers", 0),
    ],
)
def test_load_config_rejects_invalid_top_level_value(
    tmp_path: Path, field: str, value: Any
) -> None:
    data = copy.deepcopy(BASE_CONFIG)
    data[field] = value
    with pytest.raises(ValueError, match=field):
        load_config(write_config(tmp_path, data))


@pytest.mark.parametrize("kind", ["benchmark", "deploy"])
def test_load_config_rejects_unknown_kind(tmp_path: Path, kind: str) -> None:
    data = copy.deepcopy(BASE_CONFIG)
    data["lines"][0]["kind"] = kind
    with pytest.raises(ValueError, match="kind"):
        load_config(write_config(tmp_path, data))


@pytest.mark.parametrize("kind", ["build", "image"])
def test_load_config_rejects_non_test_or_image_build_kind(tmp_path: Path, kind: str) -> None:
    data = copy.deepcopy(BASE_CONFIG)
    data["lines"][0]["kind"] = kind
    with pytest.raises(ValueError, match="kind"):
        load_config(write_config(tmp_path, data))


def test_load_config_rejects_duplicate_line_id(tmp_path: Path) -> None:
    data = copy.deepcopy(BASE_CONFIG)
    data["lines"].append(copy.deepcopy(data["lines"][0]))
    with pytest.raises(ValueError, match="duplicate"):
        load_config(write_config(tmp_path, data))


@pytest.mark.parametrize("mode", ["absent", "empty", "null"])
def test_load_config_rejects_missing_lines(tmp_path: Path, mode: str) -> None:
    data = copy.deepcopy(BASE_CONFIG)
    if mode == "absent":
        del data["lines"]
    elif mode == "empty":
        data["lines"] = []
    else:
        data["lines"] = None
    with pytest.raises(ValueError, match="lines"):
        load_config(write_config(tmp_path, data))


@pytest.mark.parametrize("mode", ["absent", "empty", "null"])
def test_load_config_rejects_missing_expected_slots(tmp_path: Path, mode: str) -> None:
    data = copy.deepcopy(BASE_CONFIG)
    line = data["lines"][0]
    if mode == "absent":
        del line["expected_slots"]
    elif mode == "empty":
        line["expected_slots"] = []
    else:
        line["expected_slots"] = None
    with pytest.raises(ValueError, match="expected_slots"):
        load_config(write_config(tmp_path, data))


@pytest.mark.parametrize("field", ["id", "label", "vendor", "kind", "repo", "workflow_file"])
def test_load_config_rejects_line_missing_required_field(tmp_path: Path, field: str) -> None:
    data = copy.deepcopy(BASE_CONFIG)
    del data["lines"][0][field]
    with pytest.raises(ValueError, match=field):
        load_config(write_config(tmp_path, data))


@pytest.mark.parametrize("field", ["cron", "tz"])
def test_load_config_rejects_slot_missing_required_field(tmp_path: Path, field: str) -> None:
    data = copy.deepcopy(BASE_CONFIG)
    del data["lines"][0]["expected_slots"][0][field]
    with pytest.raises(ValueError, match=field):
        load_config(write_config(tmp_path, data))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("conditional_jobs", "multi-node-poc-accuracy-odd-day"),
        ("conditional_jobs", [1]),
        ("enabled", "yes"),
        ("enabled", 1),
    ],
)
def test_load_config_rejects_invalid_line_value(
    tmp_path: Path, field: str, value: Any
) -> None:
    data = copy.deepcopy(BASE_CONFIG)
    data["lines"][0][field] = value
    with pytest.raises(ValueError, match=field):
        load_config(write_config(tmp_path, data))


def test_load_config_rejects_non_mapping_line(tmp_path: Path) -> None:
    data = copy.deepcopy(BASE_CONFIG)
    data["lines"] = ["npu_nightly"]
    with pytest.raises(ValueError, match="mapping"):
        load_config(write_config(tmp_path, data))
