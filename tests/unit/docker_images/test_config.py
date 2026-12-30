"""Config validation tests for the Docker Images collector."""

from __future__ import annotations

import copy
import re
from pathlib import Path

import pytest
import yaml

from collector.docker_images.config import (
    DockerImagesConfig,
    NightlyManifest,
    load_config,
    parse_config,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = REPO_ROOT / "config" / "docker_images.yml"


def raw_config() -> dict:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def test_repo_config_fixes_phase_a_scope() -> None:
    config = load_config(CONFIG_PATH)
    assert isinstance(config, DockerImagesConfig)
    assert config.version == 1
    assert config.timezone == "Asia/Shanghai"
    assert config.history_days == 14
    assert config.releases_limit == 10
    assert config.recent_runs == 5
    assert config.github.repo == "sgl-project/sglang"
    assert config.github.nightly_workflow == "release-docker-npu-nightly.yml"
    assert config.github.release_workflow == "release-docker-npu.yml"
    assert config.dockerhub.nightly_repo == "lmsysorg/sglang-npu-nightly"
    assert config.dockerhub.release_repo == "lmsysorg/sglang-npu"
    assert config.dockerhub.page_size == 100
    assert config.nightly.schedule_utc == "14:00"
    assert config.nightly.kernel_tag == "2026.12.0.post11"
    assert config.nightly.cann_version == "9.2.0"
    assert config.nightly.devices == ("a3", "950")
    assert config.nightly.platforms == ("amd64", "arm64")
    assert config.nightly.tag_prefix == "main"
    # Availability columns = the two final multi-arch manifests only.
    assert [m.key for m in config.nightly.manifests] == ["a3-cann9.2.0", "950-cann9.2.0"]
    assert [m.tag for m in config.nightly.manifests] == [
        "main-cann9.2.0-a3",
        "main-cann9.2.0-950",
    ]
    assert all(isinstance(m, NightlyManifest) for m in config.nightly.manifests)
    assert config.manifest("a3-cann9.2.0").label == "A3"
    assert config.manifest("950-cann9.2.0").device == "950"
    assert config.release.cann_version == "9.2.0"
    assert config.release.devices == ("a3", "950")
    assert config.release.workflow_ref == "main"
    assert config.cann.history_days == 365
    assert config.cann.cache_ttl_hours == 6.0
    assert config.cann.sources.release_notes.startswith(
        "https://www.hiascend.com/document/detail/zh/CANNCommunityEdition/920/"
    )
    # Business-required rules stay pending; no required image set is defined.
    assert config.rules["required_images"].status == "pending"
    assert config.rules["required_release_images"].status == "pending"
    assert "workflow matrix" in config.rules["required_images"].reason
    assert "required" in config.rules["required_release_images"].reason


def test_manifest_lookup_rejects_unknown_key() -> None:
    config = load_config(CONFIG_PATH)
    with pytest.raises(KeyError):
        config.manifest("nope")


def test_parse_config_accepts_mapping() -> None:
    config = parse_config(raw_config())
    assert config.nightly.kernel_tag == "2026.12.0.post11"


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda raw: raw.update({"version": 2}), "unsupported config version"),
        (lambda raw: raw.pop("github"), "missing required field"),
        (lambda raw: raw["github"].update({"repo": "bad"}), "github.repo must be"),
        (lambda raw: raw["github"].update({"nightly_workflow": "release-docker-npu.yml"}), "must differ"),
        (lambda raw: raw["github"].update({"nightly_workflow": "bad.txt"}), "workflow YAML filename"),
        (lambda raw: raw["dockerhub"].update({"nightly_repo": "lmsysorg/sglang-npu"}), "must differ"),
        (lambda raw: raw["dockerhub"].update({"page_size": 1000}), "must be <= 100"),
        (lambda raw: raw["nightly"].update({"schedule_utc": "2pm"}), "HH:MM"),
        (lambda raw: raw["nightly"]["manifests"].pop(), "missing device column"),
        (lambda raw: raw["nightly"]["manifests"][0].update({"tag": "main-cann9.2.0-950"}), "must be"),
        (lambda raw: raw["nightly"]["manifests"][0].update({"cann": "9.1.0"}), "must equal"),
        (lambda raw: raw["nightly"]["manifests"][0].update({"device": "a2"}), "not in nightly.devices"),
        (lambda raw: raw["nightly"]["manifests"][1].update({"key": "a3-cann9.2.0"}), "duplicate"),
        (lambda raw: raw["rules"]["required_images"].update({"status": "configured"}), "must be 'pending'"),
        (lambda raw: raw["cann"].update({"cache_ttl_hours": 0}), "positive number"),
        (lambda raw: raw["cann"]["sources"].update({"compatibility": "http://example.test"}), "https URL"),
        (lambda raw: raw.update({"history_days": 0}), "positive integer"),
    ],
)
def test_parse_config_rejects_invalid_values(mutate, message: str) -> None:
    raw = copy.deepcopy(raw_config())
    mutate(raw)
    with pytest.raises(ValueError, match=message):
        parse_config(raw)


def test_load_config_reports_path(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yml"
    bad.write_text("version: 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match=re.escape(str(bad))):
        load_config(bad)
