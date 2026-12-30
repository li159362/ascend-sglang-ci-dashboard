"""Fakes and fixture loaders for the Docker Images collector tests.

The fixtures under ``tests/fixtures/docker-images/`` are trimmed copies of the
real 2026-12-30 probe data (Docker Hub 6+6 tags, nightly runs 1524/1518/1508,
jobs for 1524/1518, releases v1.0.1/v1.0.0/v0.5.21/v0.5.20, workflows at
main and historical tags, official CANN bulletins/download markdown). No test
touches the network.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from collector.docker_images.dockerhub import DockerHubError

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "docker-images"
NOW = "2026-12-30T09:40:00Z"
NIGHTLY_WORKFLOW = "release-docker-npu-nightly.yml"
RELEASE_WORKFLOW = "release-docker-npu.yml"


def fixture_json(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class FakeGitHub:
    """In-memory GitHub client routed by endpoint; records every call."""

    def __init__(
        self,
        *,
        runs: dict[tuple[str, str], Any] | None = None,
        jobs: dict[int, Any] | None = None,
        releases: Any = None,
        workflows: dict[tuple[str, str], str] | None = None,
        failures: set[str] | None = None,
    ) -> None:
        self.runs = runs or {}
        self.jobs = jobs or {}
        self.releases = releases if releases is not None else []
        self.workflows = workflows or {}
        self.failures = failures or set()
        self.calls: list[tuple[str, dict[str, Any]]] = []

    @classmethod
    def from_fixtures(cls, **overrides: Any) -> "FakeGitHub":
        runs = {
            (NIGHTLY_WORKFLOW, "schedule"): fixture_json("runs-nightly-schedule.json"),
            (NIGHTLY_WORKFLOW, "workflow_dispatch"): fixture_json("runs-nightly-dispatch.json"),
            (RELEASE_WORKFLOW, "push"): fixture_json("runs-release-push.json"),
            (RELEASE_WORKFLOW, "workflow_dispatch"): fixture_json("runs-release-dispatch.json"),
        }
        jobs = {
            52538155702: fixture_json("jobs-1524.json"),
            52312351362: fixture_json("jobs-1518.json"),
        }
        releases = fixture_json("releases.json")
        workflows = {
            (NIGHTLY_WORKFLOW, "main"): fixture_text("workflow-nightly.yml"),
            (RELEASE_WORKFLOW, "main"): fixture_text("workflow-release.yml"),
            (RELEASE_WORKFLOW, "v1.0.1"): fixture_text("workflow-release.yml"),
            (RELEASE_WORKFLOW, "v1.0.0"): fixture_text("workflow-release-v1.0.0.yml"),
            (RELEASE_WORKFLOW, "v0.5.21"): fixture_text("workflow-release-v0.5.21.yml"),
            (RELEASE_WORKFLOW, "v0.5.20"): fixture_text("workflow-release-v0.5.20.yml"),
        }
        overrides.setdefault("runs", runs)
        overrides.setdefault("jobs", jobs)
        overrides.setdefault("releases", releases)
        overrides.setdefault("workflows", workflows)
        return cls(**overrides)

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        params = params or {}
        self.calls.append((path, dict(params)))
        if "/actions/workflows/" in path and path.endswith("/runs"):
            workflow = path.split("/workflows/", 1)[1].rsplit("/runs", 1)[0]
            event = str(params.get("event") or "")
            if f"runs:{workflow}:{event}" in self.failures:
                raise RuntimeError(f"simulated run fetch failure for {workflow} {event}")
            payload = self.runs.get((workflow, event))
            if payload is None:
                raise RuntimeError(f"no runs fixture for {workflow} {event}")
            return payload
        if "/actions/runs/" in path and path.endswith("/jobs"):
            run_id = int(path.split("/actions/runs/", 1)[1].split("/jobs")[0])
            if "jobs" in self.failures:
                raise RuntimeError("simulated jobs failure")
            payload = self.jobs.get(run_id)
            if payload is None:
                raise RuntimeError(f"no jobs fixture for run {run_id}")
            return payload
        if path.endswith("/releases"):
            if "releases" in self.failures:
                raise RuntimeError("simulated releases failure")
            return self.releases
        if "/contents/.github/workflows/" in path:
            filename = path.rsplit("/", 1)[1]
            ref = str(params.get("ref") or "main")
            if f"workflow:{filename}@{ref}" in self.failures:
                raise RuntimeError(f"simulated workflow failure {filename}@{ref}")
            text = self.workflows.get((filename, ref))
            if text is None:
                raise RuntimeError(f"no workflow fixture for {filename}@{ref}")
            return {
                "encoding": "base64",
                "content": base64.b64encode(text.encode("utf-8")).decode("ascii"),
            }
        raise AssertionError(f"unexpected GitHub call: {path} {params}")


class FakeDockerHub:
    """Docker Hub client returning the fixture tag lists."""

    def __init__(
        self,
        *,
        nightly: Any = None,
        release: Any = None,
        fail: set[str] | None = None,
    ) -> None:
        self.nightly = nightly if nightly is not None else fixture_json("hub-nightly.json")
        self.release = release if release is not None else fixture_json("hub-release.json")
        self.fail = fail or set()
        self.calls: list[tuple[str, int]] = []

    def fetch_tags(self, repo: str, page_size: int = 100, *, now: Any = None) -> dict[str, Any]:
        self.calls.append((repo, page_size))
        if repo in self.fail:
            raise DockerHubError(f"simulated Docker Hub failure for {repo}")
        payload = self.nightly if "nightly" in repo else self.release
        tags = {}
        for raw in payload.get("results", []):
            name = raw.get("name")
            if not name:
                continue
            tags[name] = {
                "name": name,
                "last_updated": raw.get("last_updated"),
                "tag_status": raw.get("tag_status"),
                "digest": raw.get("digest"),
                "full_size": raw.get("full_size"),
                "images": raw.get("images") or [],
            }
        return {
            "repo": repo,
            "fetched_at": "2026-12-30T09:40:00Z",
            "available": True,
            "count": payload.get("count", len(tags)),
            "tags": tags,
        }


class FakeResponse:
    def __init__(self, status_code: int, text: str) -> None:
        self.status_code = status_code
        self.text = text


class FakeCannSession:
    """Fake requests session for the official CANN pages."""

    def __init__(self, *, fail: set[str] | None = None) -> None:
        self.fail = fail or set()
        self.urls: list[str] = []

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.urls.append(url)
        if "productbulletins.md" in url:
            if "bulletins" in self.fail:
                raise RuntimeError("simulated bulletins failure")
            return FakeResponse(200, fixture_text("cann-bulletins.md"))
        if "developer_download_community_result.md" in url:
            if "download" in self.fail:
                raise RuntimeError("simulated download failure")
            return FakeResponse(200, fixture_text("cann-download.md"))
        if "release-notes" in url:
            if "release_notes" in self.fail:
                return FakeResponse(500, "error")
            return FakeResponse(200, fixture_text("cann-waf.html"))
        if "compatibility" in url:
            if "compatibility" in self.fail:
                return FakeResponse(503, "unavailable")
            return FakeResponse(200, fixture_text("cann-compat.html"))
        return FakeResponse(404, "not found")
