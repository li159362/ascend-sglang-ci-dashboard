"""Workflow fetch/parse tests for the Docker Images collector."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

from collector.docker_images.workflows import (
    WorkflowError,
    fetch_workflow_text,
    load_workflow,
    parse_workflow,
    read_workflow_cache,
    workflow_api_path,
    workflow_url,
)
from tests.unit.docker_images.support import (
    NIGHTLY_WORKFLOW,
    RELEASE_WORKFLOW,
    FakeGitHub,
    fixture_text,
)


def test_parse_nightly_workflow_matrix() -> None:
    parsed = parse_workflow(fixture_text("workflow-nightly.yml"), NIGHTLY_WORKFLOW)
    assert parsed["name"] == "Release Docker Images Nightly (NPU)"
    assert parsed["crons"] == ["0 14 * * *"]
    assert parsed["triggers"]["schedule"] is True
    assert parsed["triggers"]["workflow_dispatch"] is True
    assert parsed["triggers"]["pull_request"] is True
    assert parsed["cann_versions"] == ["9.2.0"]
    assert parsed["devices"] == ["a3", "950"]
    assert parsed["platforms"] == ["amd64", "arm64"]
    assert parsed["image_repo"] == "lmsysorg/sglang-npu-nightly"
    assert parsed["kernel_tag"] == "2026.12.0.post11"
    assert parsed["schedule_prefix"] == "main"
    assert parsed["per_platform_builds"] is True
    assert parsed["has_merge"] is True
    builds = {(b["device"], b["platform"]): b for b in parsed["build_matrix"]}
    assert set(builds) == {("a3", "amd64"), ("a3", "arm64"), ("950", "amd64"), ("950", "arm64")}
    assert all(b["cann"] == "9.2.0" for b in parsed["build_matrix"])
    assert {(m["device"], m["cann"]) for m in parsed["merge_matrix"]} == {
        ("a3", "9.2.0"),
        ("950", "9.2.0"),
    }


def test_parse_release_workflow_matrix() -> None:
    parsed = parse_workflow(fixture_text("workflow-release.yml"), RELEASE_WORKFLOW)
    assert parsed["crons"] == []
    assert parsed["triggers"]["push"] is True
    assert parsed["triggers"]["workflow_dispatch"] is True
    assert parsed["triggers"]["schedule"] is False
    assert parsed["image_repo"] == "lmsysorg/sglang-npu"
    assert parsed["cann_versions"] == ["9.2.0"]
    assert parsed["devices"] == ["a3", "950"]
    assert parsed["platforms"] == ["amd64", "arm64"]
    assert parsed["kernel_tag"] == "2026.12.0.post11"
    assert parsed["per_platform_builds"] is True
    assert len(parsed["build_matrix"]) == 4
    assert len(parsed["merge_matrix"]) == 2


def test_parse_historical_release_workflows() -> None:
    v100 = parse_workflow(fixture_text("workflow-release-v1.0.0.yml"), RELEASE_WORKFLOW)
    # v1.0.0 built to lmsysorg/sglang with CANN 9.1.0; the NPU-specific repo
    # starts at v1.0.1.
    assert v100["image_repo"] == "lmsysorg/sglang"
    assert v100["cann_versions"] == ["9.1.0"]
    assert v100["devices"] == ["a3", "950"]
    assert v100["platforms"] == ["amd64", "arm64"]
    assert v100["kernel_tag"] == "2026.11.0.post8"

    v0520 = parse_workflow(fixture_text("workflow-release-v0.5.20.yml"), RELEASE_WORKFLOW)
    assert v0520["image_repo"] == "lmsysorg/sglang"
    assert v0520["cann_versions"] == ["9.0.0"]
    assert v0520["devices"] == ["910b", "a3"]
    assert v0520["platforms"] == []
    assert v0520["per_platform_builds"] is False
    assert v0520["has_merge"] is False
    assert v0520["kernel_tag"] == "2026.9.0"


def test_parse_workflow_rejects_invalid_input() -> None:
    with pytest.raises(WorkflowError, match="invalid YAML"):
        parse_workflow("jobs: [", "bad.yml")
    with pytest.raises(WorkflowError, match="not a mapping"):
        parse_workflow("- a\n- b\n", "bad.yml")
    with pytest.raises(WorkflowError, match="no jobs"):
        parse_workflow("name: x\non: workflow_dispatch\n", "bad.yml")


def test_fetch_workflow_text_decodes_base64_and_accepts_text() -> None:
    class Client:
        def __init__(self, payload):
            self.payload = payload

        def get_json(self, path, params=None):
            assert path == workflow_api_path("o/r", "x.yml")
            assert params == {"ref": "v1.0.0"}
            return self.payload

    text = "name: x\n"
    encoded = base64.b64encode(text.encode()).decode()
    assert fetch_workflow_text(Client({"encoding": "base64", "content": encoded}), "o/r", "x.yml", "v1.0.0") == text
    assert fetch_workflow_text(Client(text), "o/r", "x.yml", "v1.0.0") == text
    with pytest.raises(WorkflowError, match="no base64 content"):
        fetch_workflow_text(Client({"encoding": "utf-8", "content": text}), "o/r", "x.yml", "v1.0.0")


def test_load_workflow_caches_immutable_refs_and_falls_back(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    gh = FakeGitHub.from_fixtures()
    first = load_workflow(
        gh, "sgl-project/sglang", RELEASE_WORKFLOW, "v1.0.0", cache_dir=cache, immutable=True
    )
    assert first["source"] == "github"
    assert first["error"] is None
    calls = len(gh.calls)
    second = load_workflow(
        gh, "sgl-project/sglang", RELEASE_WORKFLOW, "v1.0.0", cache_dir=cache, immutable=True
    )
    assert second["source"] == "cache"
    assert len(gh.calls) == calls
    cached = read_workflow_cache(cache, RELEASE_WORKFLOW, "v1.0.0")
    assert cached is not None and cached["text"] == first["text"]

    # A mutable ref always refetches, and falls back to its cached copy on error.
    main = load_workflow(
        gh, "sgl-project/sglang", NIGHTLY_WORKFLOW, "main", cache_dir=cache, immutable=False
    )
    assert main["source"] == "github"
    gh.failures.add(f"workflow:{NIGHTLY_WORKFLOW}@main")
    fallback = load_workflow(
        gh, "sgl-project/sglang", NIGHTLY_WORKFLOW, "main", cache_dir=cache, immutable=False
    )
    assert fallback["source"] == "cache"
    assert "simulated workflow failure" in (fallback["error"] or "")
    assert fallback["text"] == main["text"]


def test_load_workflow_without_cache_raises(tmp_path: Path) -> None:
    gh = FakeGitHub.from_fixtures(failures={"workflow:release-docker-npu.yml@main"})
    with pytest.raises(WorkflowError, match="could not fetch"):
        load_workflow(gh, "sgl-project/sglang", RELEASE_WORKFLOW, "main", cache_dir=tmp_path)


def test_workflow_url() -> None:
    assert workflow_url("o/r", "x.yml") == "https://github.com/o/r/actions/workflows/x.yml"
    assert (
        workflow_url("o/r", "x.yml", "v1.0.0")
        == "https://github.com/o/r/blob/v1.0.0/.github/workflows/x.yml"
    )
