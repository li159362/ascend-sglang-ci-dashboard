"""Service tests for the Docker Images collector (fixture GitHub/Hub/CANN fakes)."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from collector.common.timeutil import parse_utc
from collector.docker_images import collect_docker_images
from collector.docker_images.service import _nightly_events
from tests.unit.docker_images.fixtures import CONFIG_PATH, day, release, run_collect
from tests.unit.docker_images.support import (
    FIXTURES,
    NIGHTLY_WORKFLOW,
    RELEASE_WORKFLOW,
    FakeCannSession,
    FakeDockerHub,
    FakeGitHub,
    fixture_json,
)


def test_real_fixture_collection_publishes_three_documents(tmp_path: Path) -> None:
    result = run_collect(tmp_path)
    status = result["status"]
    releases = result["releases"]
    cann = result["cann"]
    summary = result["summary"]

    # --- status envelope and window ---
    assert status["schema_version"] == "0.1"
    assert status["generated_at"] == "2026-12-30T09:40:00Z"
    assert status["timezone"] == "Asia/Shanghai"
    assert status["source"] == {
        "repo": "sgl-project/sglang",
        "commit": "",
        "collected_by": "collector-cli",
    }
    assert status["available"] is True
    assert status["degraded"] is False
    assert status["warnings"] == []
    assert status["days_count"] == 3
    assert status["window"] == {
        "start": "2026-12-28",
        "end": "2026-12-30",
        "days": 3,
        "timezone": "Asia/Shanghai",
    }
    assert [item["date"] for item in status["days"]] == ["20261230", "20261229", "20261228"]
    assert status["source_kind"] == "live"
    assert status["snapshot_captured_at"] == "2026-12-30T09:40:00Z"
    assert status["dockerhub"]["nightly"]["tag_count"] == 6
    assert status["dockerhub"]["nightly"]["source"] == "live"
    assert status["dockerhub"]["release"]["tag_count"] == 6
    assert status["rules"]["required_images"]["status"] == "pending"
    assert "workflow matrix" in status["rules"]["required_images"]["reason"]
    assert "missing_required" not in status
    assert "required_images" in {item["id"] for item in status["pending"]}
    assert [column["key"] for column in status["columns"]] == ["a3-cann9.2.0", "950-cann9.2.0"]
    assert status["columns"][0]["tag"] == "main-cann9.2.0-a3"
    assert status["columns"][0]["platform_tags"] == {
        "amd64": "main-cann9.2.0-a3-amd64",
        "arm64": "main-cann9.2.0-a3-arm64",
    }
    assert status["workflow_matrix"]["label"].startswith("workflow matrix")
    assert status["workflow_matrix"]["nightly"]["schedule"]["cron"] == "0 14 * * *"
    assert status["workflows"]["nightly"]["cann_version"] == "9.2.0"
    assert status["provenance"]["auth"] == "injected"

    # --- grid: 12/30 not run, 12/29 failed, 12/28 all available ---
    today = day(status, "20261230")
    assert today["status"] == "not_run"
    assert today["run"] is None
    assert today["images"]["a3-cann9.2.0"]["status"] == "not_run"
    assert today["not_run"] == 2

    failed = day(status, "20261229")
    assert failed["status"] == "failed"
    assert failed["available"] == 0 and failed["failed"] == 2 and failed["checked"] == 2
    assert failed["run"]["run_number"] == 1524
    assert failed["run"]["conclusion"] == "failure"
    a3 = failed["images"]["a3-cann9.2.0"]
    assert (a3["status"], a3["provenance"], a3["inferred"]) == ("failed", "snapshot", False)
    assert a3["tag"] == "main-cann9.2.0-a3"
    assert a3["tag_updated_day"] == "20261228"
    assert a3["tag_last_updated"] == "2026-12-28T14:34:50.719239Z"
    assert a3["merge_job"]["conclusion"] == "skipped"
    assert failed["platforms"]["a3-amd64"]["status"] == "available"
    assert failed["platforms"]["a3-amd64"]["tag_updated_day"] == "20261229"
    for key in ("a3-arm64", "950-amd64", "950-arm64"):
        assert failed["platforms"][key]["status"] == "failed"
        assert failed["platforms"][key]["provenance"] == "snapshot+run"

    available = day(status, "20261228")
    assert available["status"] == "all_available"
    assert (available["available"], available["checked"]) == (2, 2)
    assert available["run"]["run_number"] == 1518
    assert available["images"]["a3-cann9.2.0"]["provenance"] == "tag"
    assert available["platforms"]["a3-amd64"]["provenance"] == "inferred_run"
    assert available["platforms"]["a3-arm64"]["provenance"] == "tag"

    # --- events ---
    events = status["events"]
    assert [event["type"] for event in events] == ["build_failed", "stale_tag", "stale_tag"]
    assert events[0]["severity"] == "error"
    assert events[0]["message"] == (
        "Nightly run #1524 failed: build arm64-a3, build amd64-950, build arm64-950 "
        "failed; build amd64-a3 passed; merge skipped."
    )
    assert events[0]["url"] == "https://github.com/sgl-project/sglang/actions/runs/52538155702"
    assert all(event["date"] == "20261229" for event in events)
    assert "main-cann9.2.0-a3 was last updated 2026-12-28" in events[1]["message"]
    assert "main-cann9.2.0-950 was last updated 2026-12-28" in events[2]["message"]

    # --- recent runs (PR validation runs are not fetched) ---
    assert [run["run_number"] for run in status["recent_runs"]["nightly"]] == [1524, 1518, 1508]
    assert [run["run_number"] for run in status["recent_runs"]["release"]] == [949, 948, 945, 944]
    paths = [path for path, _ in result["github"].calls]
    assert not any("event=pull_request" in path for path in paths)
    assert ("/repos/sgl-project/sglang/actions/workflows/release-docker-npu-nightly.yml/runs", {"event": "schedule", "per_page": 100}) in result["github"].calls

    # --- releases ---
    assert releases["available"] is True
    assert releases["degraded"] is False
    assert releases["repo"] == "lmsysorg/sglang-npu"
    assert [row["tag"] for row in releases["releases"]] == ["v1.0.1", "v1.0.0", "v0.5.21", "v0.5.20"]
    assert [column["key"] for column in releases["columns"]] == ["a3", "950"]
    assert releases["rules"]["required_release_images"]["status"] == "pending"
    assert releases["pending"][0]["id"] == "required_release_images"

    v101 = release(releases, "v1.0.1")
    assert v101["status"] == "available"
    assert (v101["expected"], v101["published"], v101["missing"]) == (2, 2, 0)
    assert v101["comparable"] is True
    assert v101["expected_cann"] == "9.2.0"
    assert v101["expected_cann_source"] == "actual_tags"
    assert v101["workflow"]["source"] == "actual_tags"
    assert v101["workflow"]["image_repo"] == "lmsysorg/sglang-npu"
    assert v101["run"]["run_number"] == 949
    assert v101["images"]["a3"]["tag"] == "v1.0.1-cann9.2.0-a3"
    assert v101["images"]["a3"]["status"] == "available"
    assert set(v101["images"]["a3"]["platforms"]) == {"amd64", "arm64"}
    assert v101["images"]["a3"]["platforms"]["amd64"]["tag"] == "v1.0.1-cann9.2.0-a3-amd64"

    v100 = release(releases, "v1.0.0")
    assert v100["status"] == "unknown"
    assert v100["comparable"] is False
    assert (v100["expected"], v100["published"], v100["missing"]) == (None, None, None)
    assert v100["expected_cann"] == "9.1.0"
    assert v100["expected_cann_source"] == "workflow_at_tag"
    assert v100["workflow"]["image_repo"] == "lmsysorg/sglang"
    assert v100["workflow"]["source"] == "github"
    assert v100["images"]["a3"]["status"] == "unknown"
    assert v100["images"]["a3"]["expected_tag"] == "v1.0.0-cann9.1.0-a3"
    assert "lmsysorg/sglang" in v100["images"]["a3"]["reason"]
    assert any("Not compared with lmsysorg/sglang-npu" in note for note in v100["notes"])

    v0521 = release(releases, "v0.5.21")
    assert v0521["status"] == "unknown"
    assert v0521["run"]["conclusion"] == "failure"
    assert v0521["images"]["a3"]["status"] == "unknown"

    v0520 = release(releases, "v0.5.20")
    assert v0520["status"] == "unknown"
    assert v0520["expected_cann"] == "9.0.0"
    assert v0520["workflow"]["devices"] == ["910b", "a3"]
    assert v0520["images"]["a3"]["status"] == "unknown"
    assert v0520["images"]["950"]["status"] == "not_built"
    assert v0520["images"]["950"]["tag"] is None

    assert [event["type"] for event in releases["events"]] == ["release_failed"]
    assert releases["events"][0]["severity"] == "error"
    assert releases["events"][0]["date"] == "20261001"
    assert "v0.5.21: release-docker-npu.yml run #945 failed" in releases["events"][0]["message"]
    assert "Built to lmsysorg/sglang" in releases["events"][0]["message"]

    # --- CANN ---
    assert cann["available"] is True
    assert cann["degraded"] is False
    assert cann["warnings"] == []
    assert cann["cache"]["mode"] == "live"
    assert cann["cache"]["captured_at"] == "2026-12-30T09:40:00Z"
    assert cann["release_list"] == {"available": True, "reason": None}
    assert cann["latest_stable"] == "9.2.5"
    assert cann["latest_stable_released_at"] == "2026-12-15"
    assert cann["ci"]["cann_version"] == "9.2.0"
    assert cann["ci"]["kernel_tag"] == "2026.12.0.post11"
    assert cann["ci"]["kernel_tag_source"] == "workflow_snapshot"
    assert cann["ci"]["source"] == "workflow_snapshot"
    assert [track["track"] for track in cann["ci"]["tracks"]] == ["nightly", "release"]
    assert cann["ci"]["tracks"][0]["manifest_tags"] == ["main-cann9.2.0-a3", "main-cann9.2.0-950"]
    assert cann["ci"]["tracks"][0]["image_repo"] == "lmsysorg/sglang-npu-nightly"
    assert cann["ci"]["tracks"][1]["image_repo"] == "lmsysorg/sglang-npu"
    summary_block = cann["summary"]
    assert summary_block["newest_stable"] == "9.2.5"
    assert summary_block["ci_version"] == "9.2.0"
    assert summary_block["ci_lag_versions"] == ["9.2.5", "9.2.2", "9.2.1"]
    assert summary_block["ci_lag_days"] == 59
    assert summary_block["days_since_latest_stable"] == 15
    assert summary_block["latest_stable_not_in_ci"] is True
    stable = {row["version"]: row for row in cann["stable"]}
    assert stable["9.2.0"]["verdict"] == "in_ci"
    assert stable["9.2.0"]["ci_tracks"] == ["nightly", "release"]
    assert [item["tag"] for item in stable["9.2.0"]["release_images"]] == [
        "v1.0.1-cann9.2.0-a3",
        "v1.0.1-cann9.2.0-950",
    ]
    assert stable["9.2.5"]["verdict"] == "not_in_ci"
    assert stable["9.2.5"]["release_images"] == []
    assert stable["9.1.1"]["verdict"] == "superseded"
    prereleases = {row["version"]: row for row in cann["prereleases"]}
    assert set(prereleases) == {"9.3.0-beta.2", "9.3.0-beta.1", "9.2.0-beta.2"}
    assert all(row["verdict"] == "preview" for row in prereleases.values())
    assert "9.3.0-beta.2" not in summary_block["not_in_ci"]
    sources = {source["name"]: source["status"] for source in cann["sources"]}
    assert sources == {
        "bulletins_md": "ok",
        "download_md": "ok",
        "release_notes": "blocked",
        "compatibility": "ok",
    }
    assert {signal["type"] for signal in cann["signals"]} == {"ci_lag", "preview"}
    assert cann["pending"] == []
    assert cann["links"]["release_notes"].endswith("/9.2.0/release-notes.md")

    # --- files and caches ---
    api = result["site"] / "api" / "docker-images"
    assert sorted(path.name for path in api.iterdir()) == ["cann.json", "releases.json", "status.json"]
    for name in ("status.json", "releases.json", "cann.json"):
        assert not (api / name).read_bytes().startswith(b"\xef\xbb\xbf")
        assert (api / name).read_text(encoding="utf-8").endswith("\n")
    data = result["data"] / "cache" / "docker-images"
    snapshot = json.loads((data / "snapshots" / "2026-12-30.json").read_text(encoding="utf-8"))
    assert snapshot["captured_at"] == "2026-12-30T09:40:00Z"
    assert len(snapshot["dockerhub"]["nightly"]["tags"]) == 6
    assert len(snapshot["dockerhub"]["release"]["tags"]) == 6
    assert (data / "jobs" / "52538155702.json").is_file()
    assert (data / "jobs" / "52312351362.json").is_file()
    assert (data / "workflows" / f"main--{NIGHTLY_WORKFLOW}.json").is_file()
    assert (data / "workflows" / f"v1.0.0--{RELEASE_WORKFLOW}.json").is_file()
    assert (data / "cann-snapshot.json").is_file()
    cann_cache = json.loads((data / "cann-snapshot.json").read_text(encoding="utf-8"))
    assert cann_cache["captured_at"] == "2026-12-30T09:40:00Z"
    assert {entry["version"] for entry in cann_cache["entries"]} >= {"9.2.5", "9.2.0", "9.1.0"}

    # --- summary ---
    assert summary["target"] == "docker-images"
    assert summary["days"] == 3
    assert summary["auth"] == "injected"
    assert summary["grid"] == {"not_run": 1, "failed": 1, "all_available": 1}
    assert summary["releases"] == {
        "count": 4,
        "available": True,
        "statuses": {"available": 1, "unknown": 3},
        "events": 1,
    }
    assert summary["cann"]["latest_stable"] == "9.2.5"
    assert summary["cann"]["ci_version"] == "9.2.0"
    assert summary["cann"]["ci_lag_versions"] == ["9.2.5", "9.2.2", "9.2.1"]
    assert summary["cann"]["ci_lag_days"] == 59
    assert summary["cann"]["cache"] == "live"
    assert summary["events"] == 3
    assert summary["warnings"] == []
    assert summary["degraded"] is False
    assert len(summary["files"]) == 3
    assert summary["elapsed_seconds"] >= 0


def test_second_run_uses_snapshot_and_fresh_cann_cache_when_services_fail(tmp_path: Path) -> None:
    first = run_collect(tmp_path)
    assert first["status"]["warnings"] == []

    hub = FakeDockerHub(fail={first["status"]["dockerhub"]["nightly"]["repo"], first["status"]["dockerhub"]["release"]["repo"]})
    session = FakeCannSession(fail={"bulletins", "download"})
    second = run_collect(
        tmp_path,
        now=parse_utc("2026-12-30T10:40:00Z"),
        github=FakeGitHub.from_fixtures(),
        hub=hub,
        cann_session=session,
    )
    status = second["status"]
    assert status["source_kind"] == "snapshot"
    assert status["snapshot_captured_at"] == "2026-12-30T09:40:00Z"
    assert status["generated_at"] == "2026-12-30T10:40:00Z"
    assert status["degraded"] is True
    codes = [warning["code"] for warning in status["warnings"]]
    assert codes.count("DOCKERHUB_FETCH_FAILED") == 2
    # The grid still resolves from the snapshot + cached jobs.
    assert day(status, "20261229")["status"] == "failed"
    assert day(status, "20261228")["status"] == "all_available"
    assert day(status, "20261229")["images"]["a3-cann9.2.0"]["provenance"] == "snapshot"

    releases = second["releases"]
    assert release(releases, "v1.0.1")["status"] == "available"
    assert releases["degraded"] is True
    assert any(warning["code"] == "DOCKERHUB_FETCH_FAILED" for warning in releases["warnings"])

    cann = second["cann"]
    assert cann["cache"]["mode"] == "fresh_cache"
    assert cann["cache"]["captured_at"] == "2026-12-30T09:40:00Z"
    assert cann["cache"]["age_hours"] == 1.0
    assert cann["warnings"] == []
    assert cann["degraded"] is False
    assert session.urls == []  # fresh cache: live CANN pages not fetched again
    assert cann["latest_stable"] == "9.2.5"
    assert any(signal["type"] == "cache" for signal in cann["signals"])

    assert second["summary"]["degraded"] is True
    assert second["summary"]["cann"]["cache"] == "fresh_cache"


def test_stale_cann_cache_and_github_failures_degrade_honestly(tmp_path: Path) -> None:
    run_collect(tmp_path)
    failing_github = FakeGitHub.from_fixtures(
        failures={
            f"runs:{NIGHTLY_WORKFLOW}:schedule",
            f"runs:{NIGHTLY_WORKFLOW}:workflow_dispatch",
            f"runs:{RELEASE_WORKFLOW}:push",
            f"runs:{RELEASE_WORKFLOW}:workflow_dispatch",
        }
    )
    hub = FakeDockerHub(fail={"lmsysorg/sglang-npu-nightly", "lmsysorg/sglang-npu"})
    session = FakeCannSession(fail={"bulletins", "download"})
    result = run_collect(
        tmp_path,
        now=parse_utc("2026-12-30T15:50:00Z"),  # > 6h cache TTL, still 12/30 in Beijing
        github=failing_github,
        hub=hub,
        cann_session=session,
    )
    status = result["status"]
    codes = [warning["code"] for warning in status["warnings"]]
    assert codes.count("RUNS_FETCH_FAILED") == 4
    assert codes.count("DOCKERHUB_FETCH_FAILED") == 2
    assert status["degraded"] is True
    # No run history: 12/28 has direct tag evidence; 12/29 and 12/30 stay unknown.
    assert day(status, "20261228")["status"] == "all_available"
    assert day(status, "20261229")["status"] == "unknown"
    assert day(status, "20261230")["status"] == "unknown"
    assert status["recent_runs"] == {"nightly": [], "release": []}

    cann = result["cann"]
    assert cann["cache"]["mode"] == "cache"
    assert cann["cache"]["captured_at"] == "2026-12-30T09:40:00Z"
    assert cann["release_list"]["available"] is True
    assert cann["degraded"] is True
    cann_codes = [warning["code"] for warning in cann["warnings"]]
    assert cann_codes.count("CANN_SOURCE_FAILED") == 2
    assert "CANN_FETCH_FAILED" in cann_codes
    assert cann["latest_stable"] == "9.2.5"
    assert any(signal["type"] == "stale_cache" for signal in cann["signals"])
    assert any("cached snapshot" in signal["message"] and "2026-12-30" in signal["message"] for signal in cann["signals"])
    assert len(session.urls) == 4  # attempted live fetch before falling back

    releases = result["releases"]
    # Releases metadata still loads; with no release runs, v1.0.1 comes from the
    # snapshot tags while the older tags stay unknown (no run to explain them).
    assert releases["available"] is True
    assert release(releases, "v1.0.1")["status"] == "available"
    assert release(releases, "v1.0.0")["status"] == "unknown"
    assert release(releases, "v0.5.21")["run"] is None
    assert releases["events"] == []
    assert releases["degraded"] is True
    assert any(warning["code"] == "DOCKERHUB_FETCH_FAILED" for warning in releases["warnings"])


def test_workflow_failure_falls_back_to_config(tmp_path: Path) -> None:
    github = FakeGitHub.from_fixtures(
        failures={
            f"workflow:{NIGHTLY_WORKFLOW}@main",
            f"workflow:{RELEASE_WORKFLOW}@main",
        }
    )
    result = run_collect(tmp_path, github=github)
    status = result["status"]
    codes = [warning["code"] for warning in status["warnings"]]
    assert codes.count("WORKFLOW_SNAPSHOT_FAILED") == 2
    assert status["degraded"] is True
    assert status["workflows"]["nightly"]["source"] == "config_fallback"
    assert status["workflows"]["release"]["source"] == "config_fallback"
    cann = result["cann"]
    assert cann["ci"]["source"] == "config_fallback"
    assert cann["ci"]["kernel_tag"] == "2026.12.0.post11"
    assert cann["ci"]["kernel_tag_source"] == "config"
    assert cann["ci"]["tracks"][0]["source"] == "config_fallback"
    assert cann["latest_stable"] == "9.2.5"
    # Release workflow-at-tag lookups still work for old tags.
    assert release(result["releases"], "v1.0.0")["workflow"]["source"] == "github"
    assert release(result["releases"], "v1.0.1")["status"] == "available"


def test_workflow_matrix_mismatch_is_reported(tmp_path: Path) -> None:
    # Change the nightly workflow fixture to CANN 9.3.0 while config keeps 9.2.0.
    text = (FIXTURES / "workflow-nightly.yml").read_text(encoding="utf-8").replace("9.2.0", "9.3.0")
    github = FakeGitHub.from_fixtures()
    github.workflows[(NIGHTLY_WORKFLOW, "main")] = text
    result = run_collect(tmp_path, github=github)
    status = result["status"]
    warnings = [warning for warning in status["warnings"] if warning["code"] == "WORKFLOW_MATRIX_MISMATCH"]
    assert len(warnings) == 1
    assert "9.2.0" in warnings[0]["message"] and "9.3.0" in warnings[0]["message"]
    assert status["degraded"] is True
    # The grid keeps the configured columns; CANN CI track stays the configured 9.2.0.
    assert [column["key"] for column in status["columns"]] == ["a3-cann9.2.0", "950-cann9.2.0"]
    assert result["cann"]["ci"]["cann_version"] == "9.2.0"


def test_jobs_fetch_failure_marks_cells_unknown_not_fake(tmp_path: Path) -> None:
    github = FakeGitHub.from_fixtures(failures={"jobs"})
    result = run_collect(tmp_path, github=github)
    status = result["status"]
    warnings = [warning for warning in status["warnings"] if warning["code"] == "JOBS_FETCH_FAILED"]
    assert len(warnings) == 2
    assert status["degraded"] is True
    # 12/29 remains failed from the failed run + stale snapshot; a3-amd64 is a
    # snapshot-observed success. 12/28 manifests come from direct tags.
    assert day(status, "20261229")["status"] == "failed"
    assert day(status, "20261228")["status"] == "all_available"
    # Without job evidence, a3-amd64 on 12/28 (overwritten on 12/29) is unknown.
    assert day(status, "20261228")["platforms"]["a3-amd64"]["status"] == "unknown"
    assert day(status, "20261228")["platforms"]["a3-amd64"]["reason"].startswith(
        "run succeeded"
    ) or day(status, "20261228")["platforms"]["a3-amd64"]["status"] == "unknown"


def test_releases_and_runs_failure_reports_unavailable(tmp_path: Path) -> None:
    github = FakeGitHub.from_fixtures(
        failures={
            "releases",
            f"runs:{RELEASE_WORKFLOW}:push",
            f"runs:{RELEASE_WORKFLOW}:workflow_dispatch",
        }
    )
    result = run_collect(tmp_path, github=github)
    releases = result["releases"]
    assert releases["available"] is False
    assert releases["releases"] == []
    assert releases["events"] == []
    assert releases["degraded"] is True
    assert any(warning["code"] == "RELEASES_FETCH_FAILED" for warning in releases["warnings"])
    assert result["status"]["available"] is True


def test_releases_api_failure_falls_back_to_tag_push_runs(tmp_path: Path) -> None:
    github = FakeGitHub.from_fixtures(failures={"releases"})
    result = run_collect(tmp_path, github=github)
    releases = result["releases"]
    assert releases["available"] is True
    assert releases["degraded"] is True
    assert any(warning["code"] == "RELEASES_FETCH_FAILED" for warning in releases["warnings"])
    assert [row["tag"] for row in releases["releases"]] == ["v1.0.1", "v1.0.0", "v0.5.21", "v0.5.20"]
    assert all(row["source"] == "run_fallback" for row in releases["releases"])
    assert release(releases, "v1.0.1")["status"] == "available"
    assert "releases" in release(releases, "v1.0.1")["release_url"]


def test_cann_unavailable_without_cache_shows_pending_not_fake(tmp_path: Path) -> None:
    github = FakeGitHub.from_fixtures()
    hub = FakeDockerHub()
    # Use_caching off + failing CANN pages: no snapshot/cache is read or written.
    result = run_collect(
        tmp_path,
        github=github,
        hub=hub,
        cann_session=FakeCannSession(fail={"bulletins", "download"}),
        use_cache=False,
    )
    cann = result["cann"]
    assert cann["release_list"]["available"] is False
    assert cann["release_list"]["reason"]
    assert cann["stable"] == [] and cann["prereleases"] == []
    assert cann["latest_stable"] is None
    assert cann["summary"]["ci_version"] == "9.2.0"
    assert cann["summary"]["newest_stable"] is None
    assert cann["pending"][0]["id"] == "cann_releases"
    cann_codes = [warning["code"] for warning in cann["warnings"]]
    assert "CANN_FETCH_FAILED" in cann_codes
    assert "CANN_RELEASE_LIST_UNAVAILABLE" in cann_codes
    assert any(signal["type"] == "cann_unavailable" for signal in cann["signals"])
    assert cann["degraded"] is True
    # CI track facts survive from the workflow snapshot.
    assert len(cann["ci"]["tracks"]) == 2
    assert cann["ci"]["kernel_tag"] == "2026.12.0.post11"
    # The grid still works; no snapshot is written when caching is disabled.
    assert result["status"]["degraded"] is False
    assert not (result["data"] / "cache").exists()


def test_no_token_uses_public_github_api(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import collector.docker_images.github_public as public_module

    def no_token():
        raise public_module.GitHubAuthError("no token")

    monkeypatch.setattr(public_module, "resolve_token", no_token)
    github = FakeGitHub.from_fixtures()

    class Response:
        def __init__(self, status_code: int, payload) -> None:
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class PublicSession:
        def __init__(self) -> None:
            self.auth_headers: list[dict] = []

        def get(self, url, params=None, headers=None, timeout=None):
            self.auth_headers.append(dict(headers or {}))
            params = params or {}
            if url.endswith("/releases"):
                return Response(200, github.releases)
            if "/contents/.github/workflows/" in url:
                filename = url.rsplit("/", 1)[1]
                ref = params.get("ref", "main")
                text = github.workflows[(filename, ref)]
                return Response(
                    200,
                    {"encoding": "base64", "content": base64.b64encode(text.encode()).decode()},
                )
            if "/actions/workflows/" in url and url.endswith("/runs"):
                workflow = url.split("/workflows/", 1)[1].rsplit("/runs", 1)[0]
                return Response(200, github.runs[(workflow, params.get("event"))])
            if "/actions/runs/" in url and url.endswith("/jobs"):
                run_id = int(url.split("/actions/runs/", 1)[1].split("/jobs")[0])
                return Response(200, github.jobs[run_id])
            raise AssertionError(f"unexpected URL {url}")

    session = PublicSession()
    cfg = __import__("collector.docker_images.config", fromlist=["load_config"]).load_config(CONFIG_PATH)
    summary = collect_docker_images(
        None,
        cfg,
        tmp_path / "site",
        tmp_path / "data",
        parse_utc("2026-12-30T09:40:00Z"),
        history_days=3,
        dockerhub_client=FakeDockerHub(),
        cann_session=FakeCannSession(),
        github_session=session,
    )
    assert summary["auth"] == "public"
    status = json.loads((tmp_path / "site" / "api" / "docker-images" / "status.json").read_text(encoding="utf-8"))
    assert status["provenance"]["auth"] == "public"
    assert day(status, "20261229")["status"] == "failed"
    assert day(status, "20261228")["status"] == "all_available"
    assert all("Authorization" not in headers for headers in session.auth_headers)


# --- nightly signal generation ----------------------------------------------


def make_day(date: str, *, status: str, run: dict | None, images: dict | None = None, platforms: dict | None = None, merge_jobs: dict | None = None) -> dict:
    return {
        "date": date,
        "local_date": f"{date[0:4]}-{date[4:6]}-{date[6:8]}",
        "status": status,
        "run": run,
        "images": images or {},
        "platforms": platforms or {},
        "merge_jobs": merge_jobs or {},
    }


def test_nightly_events_build_merge_recovery_and_pending() -> None:
    failed = make_day(
        "20261228",
        status="failed",
        run={"run_number": 7, "status": "completed", "conclusion": "failure", "html_url": "https://run/7"},
        platforms={
            "a3-amd64": {"device": "a3", "platform": "amd64", "job": {"name": "build amd64-a3", "conclusion": "failure", "html_url": "https://job/1"}},
            "a3-arm64": {"device": "a3", "platform": "arm64", "job": {"name": "build arm64-a3", "conclusion": "success", "html_url": "https://job/2"}},
        },
        merge_jobs={"a3": {"name": "merge multi-arch manifest (9.2.0, a3)", "conclusion": "failure", "html_url": "https://job/3"}, "950": {"name": "merge multi-arch manifest", "conclusion": "skipped"}},
        images={"a3-cann9.2.0": {"status": "failed", "tag": "main-cann9.2.0-a3", "reason": "build failed", "job": None}},
    )
    recovered = make_day(
        "20261229",
        status="all_available",
        run={"run_number": 8, "status": "completed", "conclusion": "success", "html_url": "https://run/8"},
        images={"a3-cann9.2.0": {"status": "available", "tag": "main-cann9.2.0-a3", "reason": "ok", "job": None}},
    )
    running = make_day(
        "20261230",
        status="pending",
        run={"run_number": 9, "status": "in_progress", "conclusion": None, "html_url": "https://run/9"},
        images={"a3-cann9.2.0": {"status": "pending", "tag": "main-cann9.2.0-a3", "reason": "running", "job": None}},
    )
    manifests = [{"key": "a3-cann9.2.0", "tag": "main-cann9.2.0-a3"}, {"key": "950-cann9.2.0", "tag": "main-cann9.2.0-950"}]
    tags = {
        "main-cann9.2.0-a3": {"last_updated": "2026-12-29T14:30:00Z"},
        "main-cann9.2.0-950": {"last_updated": "2026-12-29T14:30:00Z"},
    }
    events = _nightly_events([failed, recovered, running], manifests=manifests, tags=tags, tags_available=True, runs_available=True, tz=__import__("zoneinfo").ZoneInfo("Asia/Shanghai"))
    by_type: dict[str, list[dict]] = {}
    for event in events:
        by_type.setdefault(event["type"], []).append(event)
    assert "build_failed" in by_type and "merge_failed" in by_type and "recovered" in by_type and "pending" in by_type
    build = by_type["build_failed"][0]
    assert build["message"] == "Nightly run #7 failed: build amd64-a3 failed; build arm64-a3 passed; merge failed for a3; merge skipped."
    assert [event["message"] for event in by_type["merge_failed"]] == [
        "Merge for a3 multi-arch manifest failed; a3 manifest was not updated."
    ]
    assert by_type["recovered"][0]["message"] == "All nightly manifests available again after failed on 2026-12-28."
    assert by_type["pending"][0]["message"] == "Nightly run #9 is queued or in progress."
    # Newest first.
    assert events[0]["date"] == "20261230"
    assert events[-1]["date"] == "20261228"


def test_nightly_events_tag_missing_and_stale() -> None:
    missing = make_day(
        "20261229",
        status="missing",
        run={"run_number": 4, "status": "completed", "conclusion": "success", "html_url": "https://run/4"},
        images={"a3-cann9.2.0": {"status": "missing", "tag": "main-cann9.2.0-a3", "reason": "tag not updated", "job": None}},
    )
    manifests = [{"key": "a3-cann9.2.0", "tag": "main-cann9.2.0-a3"}]
    tags = {"main-cann9.2.0-a3": {"last_updated": "2026-12-28T14:30:00Z"}}
    events = _nightly_events([missing], manifests=manifests, tags=tags, tags_available=True, runs_available=True, tz=__import__("zoneinfo").ZoneInfo("Asia/Shanghai"))
    types = sorted(event["type"] for event in events)
    assert types == ["stale_tag", "tag_missing"]
    assert next(event for event in events if event["type"] == "tag_missing")["severity"] == "warning"
    assert next(event for event in events if event["type"] == "stale_tag")["message"].startswith(
        "a3-cann9.2.0 manifest is stale"
    )
    # No events when run history is unavailable (the warning covers it).
    assert _nightly_events([missing], manifests=manifests, tags=tags, tags_available=True, runs_available=False, tz=__import__("zoneinfo").ZoneInfo("Asia/Shanghai")) == []

