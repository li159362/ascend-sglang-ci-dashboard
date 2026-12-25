"""Unit tests for NPU PRs config loading and confirmed-rule validation."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml

from collector.npu_prs.config import (
    DEFAULT_HISTORY_DAYS,
    DEFAULT_RECHECK_DAYS,
    NpuPrsConfig,
    load_config,
    parse_config,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = REPO_ROOT / "config" / "npu_prs.yml"


def raw_config() -> dict[str, Any]:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def test_repo_config_matches_confirmed_npu_prs_rules() -> None:
    config = load_config(CONFIG_PATH)
    assert isinstance(config, NpuPrsConfig)
    assert config.version == 1
    assert config.timezone == "Asia/Shanghai"
    assert config.history_days == DEFAULT_HISTORY_DAYS == 365
    assert config.bucket == "month"
    # Incremental merged collection rechecks the last 30 cached days.
    assert config.recheck_days == DEFAULT_RECHECK_DAYS == 30
    assert [repo.repo for repo in config.repos] == ["sgl-project/sglang"]
    assert [(repo.repo, repo.label, repo.enabled) for repo in config.repos] == [
        ("sgl-project/sglang", "SGLang", True)
    ]
    assert config.main_repo.repo == "sgl-project/sglang"
    # Confirmed inclusion: label:npu only; run-ci-npu-extra is not a rule.
    assert config.inclusion.mode == "label"
    assert config.inclusion.labels == ("npu",)
    assert config.inclusion.title_regex == ()
    assert config.inclusion.authors == ()
    assert config.inclusion.criteria == ("label:npu",)
    assert "run-ci-npu-extra" not in config.inclusion.labels
    # Sections are pending (NQ-13); no AMD-style rules are copied in.
    assert config.sections.status == "pending"
    assert config.sections.rules == ()
    assert config.sections.uncategorized_id == "uncategorized"
    assert config.sections.uncategorized_label == "Uncategorized"
    # Upstream (NQ-11 A) is enabled for the same repository.
    assert config.upstream.enabled is True
    assert config.upstream.repo == "sgl-project/sglang"
    assert config.upstream.method == "daily_search"
    # No author rule/list in v1; pending notes cover repo scope, sections and
    # run-ci-npu-extra.
    assert config.authors == ()
    assert [note.id for note in config.pending] == [
        "repo_scope",
        "sections",
        "run_ci_npu_extra",
    ]
    assert all(note.note for note in config.pending)


def test_parse_config_accepts_in_memory_mapping() -> None:
    config = parse_config(raw_config())
    assert config == load_config(CONFIG_PATH)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda raw: raw.pop("repos"), "missing required"),
        (lambda raw: raw.__setitem__("version", 2), "version"),
        (lambda raw: raw.__setitem__("version", True), "version"),
        (lambda raw: raw.__setitem__("bucket", "week"), "bucket"),
        (lambda raw: raw.__setitem__("history_days", 0), "history_days"),
        (lambda raw: raw.__setitem__("timezone", ""), "timezone"),
        (
            lambda raw: raw["inclusion"].__setitem__("mode", "label_or_title"),
            "mode",
        ),
        (
            lambda raw: raw["inclusion"].__setitem__("title_regex", ["\\[NPU\\]"]),
            "title_regex",
        ),
        (
            lambda raw: raw["inclusion"].__setitem__("authors", ["alice"]),
            "authors",
        ),
        (lambda raw: raw["inclusion"].__setitem__("labels", []), "labels"),
        (
            lambda raw: raw["sections"].__setitem__("status", "configured"),
            "status",
        ),
        (
            lambda raw: raw["sections"].__setitem__(
                "rules", [{"id": "kernel", "label": "Kernels"}]
            ),
            "rules",
        ),
        (
            lambda raw: raw["sections"].__setitem__("pending_reason", ""),
            "pending_reason",
        ),
        (
            lambda raw: raw["upstream"].__setitem__("enabled", "yes"),
            "enabled",
        ),
        (
            lambda raw: raw["upstream"].__setitem__("repo", "other/repo"),
            "upstream.repo",
        ),
        (
            lambda raw: raw["upstream"].__setitem__("method", "list_api"),
            "method",
        ),
        (
            lambda raw: raw["repos"].append(
                {"repo": "Ascend/sglang", "label": "Fork", "enabled": True}
            ),
            "exactly one enabled repository",
        ),
        (
            lambda raw: raw["repos"][0].__setitem__("enabled", False),
            "exactly one enabled repository",
        ),
        (
            lambda raw: raw.__setitem__("authors", ["alice"]),
            "label:npu only",
        ),
        (
            lambda raw: raw.__setitem__(
                "pending", [{"id": "x", "note": "a"}, {"id": "x", "note": "b"}]
            ),
            "duplicate pending",
        ),
    ],
)
def test_parse_config_rejects_guessed_or_unsupported_rules(
    mutate, message: str
) -> None:
    raw = copy.deepcopy(raw_config())
    mutate(raw)
    with pytest.raises(ValueError, match=message):
        parse_config(raw)


def test_load_config_error_names_the_path(tmp_path: Path) -> None:
    raw = raw_config()
    raw["bucket"] = "week"
    path = tmp_path / "npu_prs.yml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="npu_prs.yml"):
        load_config(path)


def test_extra_labels_are_recorded_in_criteria_not_run_ci_npu_extra() -> None:
    raw = raw_config()
    raw["inclusion"]["labels"] = ["npu"]
    config = parse_config(raw)
    assert config.inclusion.criteria == ("label:npu",)
    raw["inclusion"]["labels"] = ["npu", "ascend"]
    config = parse_config(raw)
    assert config.inclusion.criteria == ("label:npu", "label:ascend")

def test_recheck_days_is_optional_and_defaults_to_30() -> None:
    assert DEFAULT_RECHECK_DAYS == 30
    raw = raw_config()
    assert raw["recheck_days"] == 30
    assert parse_config(raw).recheck_days == 30
    # Older configs without the field still load with the default.
    del raw["recheck_days"]
    assert parse_config(raw).recheck_days == 30
    raw["recheck_days"] = 7
    assert parse_config(raw).recheck_days == 7


@pytest.mark.parametrize("bad", [0, -1, True, False, "30", 1.5, 30.0])
def test_recheck_days_rejects_invalid_values(bad) -> None:
    raw = raw_config()
    raw["recheck_days"] = bad
    with pytest.raises(ValueError, match="recheck_days"):
        parse_config(raw)

