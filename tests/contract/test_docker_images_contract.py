"""Contract tests for the published ``api/docker-images/`` documents.

Drives the real collector service against fixture-backed GitHub/Docker Hub/CANN
fakes and checks the three files against docs/design/02-data-contracts.md §9:
the shared envelope, the technical status enums, the A=2-manifest grid, the
pending business-required rules, the release comparison semantics and the
stable-vs-prerelease CANN split.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.unit.docker_images.fixtures import api_dir, run_collect

ENVELOPE_FIELDS = [
    "schema_version",
    "generated_at",
    "timezone",
    "source",
    "degraded",
    "warnings",
]
WARNING_FIELDS = ["code", "message", "source", "at"]
DAY_STATUSES = {"all_available", "failed", "missing", "pending", "not_run", "unknown"}
IMAGE_STATUSES = {"available", "failed", "missing", "pending", "not_run", "unknown"}
RELEASE_STATUSES = {"available", "failed", "missing", "pending", "not_run", "unknown"}
PROVENANCES = {"tag", "snapshot", "snapshot+run", "inferred_run", "jobs", "run", "none"}
CANN_CHANNELS = {"stable", "alpha", "beta", "rc"}
CANN_VERDICTS = {"in_ci", "not_in_ci", "superseded", "preview", "unknown"}


def assert_envelope(doc: dict[str, Any]) -> None:
    for field in ENVELOPE_FIELDS:
        assert field in doc, f"missing envelope field {field}"
    assert doc["schema_version"] == "0.1"
    assert doc["timezone"] == "Asia/Shanghai"
    assert doc["source"] == {
        "repo": "sgl-project/sglang",
        "commit": "",
        "collected_by": "collector-cli",
    }
    assert isinstance(doc["degraded"], bool)
    assert isinstance(doc["warnings"], list)
    for warning in doc["warnings"]:
        assert set(warning) == set(WARNING_FIELDS)
        assert all(isinstance(warning[field], str) for field in WARNING_FIELDS)
        assert warning["at"] == doc["generated_at"]
    # A warning always marks the file degraded; pending rules do not.
    assert doc["degraded"] is bool(doc["warnings"])


@pytest.fixture(scope="module")
def docs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, Any]]:
    tmp = tmp_path_factory.mktemp("docker_contract")
    result = run_collect(tmp)
    return {
        "status": result["status"],
        "releases": result["releases"],
        "cann": result["cann"],
        "summary": result["summary"],
        "tmp": tmp,
    }


def test_status_contract(docs: dict[str, Any]) -> None:
    status = docs["status"]
    assert_envelope(status)
    assert status["available"] is True
    assert status["degraded"] is False
    assert status["timezone"] == "Asia/Shanghai"
    assert status["days_count"] == 3
    assert status["window"] == {
        "start": "2026-12-28",
        "end": "2026-12-30",
        "days": 3,
        "timezone": "Asia/Shanghai",
    }
    assert status["source_kind"] in {"live", "snapshot", "unavailable"}
    assert status["snapshot_captured_at"] == "2026-12-30T09:40:00Z"

    # A = only the two final multi-arch manifests are primary columns.
    columns = status["columns"]
    assert [column["key"] for column in columns] == ["a3-cann9.2.0", "950-cann9.2.0"]
    assert [column["tag"] for column in columns] == [
        "main-cann9.2.0-a3",
        "main-cann9.2.0-950",
    ]
    assert all(column["cann"] == "9.2.0" for column in columns)
    assert all(set(column["platform_tags"]) == {"amd64", "arm64"} for column in columns)
    assert [manifest["tag"] for manifest in status["workflow_matrix"]["nightly"]["manifests"]] == [
        "main-cann9.2.0-a3",
        "main-cann9.2.0-950",
    ]

    # Expected set is the workflow matrix, never a business-required image set.
    assert status["workflow_matrix"]["label"] == (
        "workflow matrix (technical expectation, not a business-required set)"
    )
    assert status["rules"]["required_images"]["status"] == "pending"
    assert status["pending"] == [
        {"id": "required_images", "note": status["rules"]["required_images"]["reason"]}
    ]
    assert "missing_required" not in status
    assert not any("required" in key and key != "required_images" for key in status["rules"])

    days = status["days"]
    assert len(days) == status["days_count"] == 3
    assert [day["date"] for day in days] == ["20261230", "20261229", "20261228"]
    for day in days:
        assert day["status"] in DAY_STATUSES
        assert day["date"] == day["local_date"].replace("-", "")
        assert day["checked"] == len(columns)
        assert day["checked"] == (
            day["available"] + day["failed"] + day["missing"] + day["pending"] + day["not_run"] + day["unknown"]
        )
        assert set(day["images"]) == {column["key"] for column in columns}
        for cell in day["images"].values():
            assert cell["status"] in IMAGE_STATUSES
            assert cell["provenance"] in PROVENANCES
            assert isinstance(cell["inferred"], bool)
            assert cell["tag"] in {"main-cann9.2.0-a3", "main-cann9.2.0-950"}
            assert isinstance(cell["reason"], str) and cell["reason"]
        assert set(day["platforms"]) == {
            "a3-amd64",
            "a3-arm64",
            "950-amd64",
            "950-arm64",
        }
        for platform in day["platforms"].values():
            assert platform["status"] in IMAGE_STATUSES
            assert platform["tag"].startswith("main-cann9.2.0-")
        if day["run"] is not None:
            assert day["run"]["run_number"] is not None
            assert day["run"]["html_url"].startswith("https://github.com/")
    # 12/29 failure example: a3-amd64 updated, both manifests stale/failed.
    failed = next(day for day in days if day["date"] == "20261229")
    assert failed["status"] == "failed"
    assert failed["platforms"]["a3-amd64"]["status"] == "available"
    assert failed["images"]["a3-cann9.2.0"]["status"] == "failed"
    assert failed["images"]["950-cann9.2.0"]["status"] == "failed"
    assert failed["images"]["a3-cann9.2.0"]["tag_updated_day"] == "20261228"

    for event in status["events"]:
        assert set(event) >= {"date", "local_date", "type", "severity", "message", "url"}
        assert event["severity"] in {"error", "warning", "success", "info"}
        assert event["type"] in {
            "build_failed",
            "merge_failed",
            "tag_missing",
            "stale_tag",
            "pending",
            "recovered",
        }
        assert event["date"] == event["local_date"].replace("-", "")
    for run in status["recent_runs"]["nightly"] + status["recent_runs"]["release"]:
        assert run["event"] in {"schedule", "workflow_dispatch", "push"}
        assert run["event"] != "pull_request"
    assert "nvidia" not in json.dumps(status).lower()
    assert "missing_required" not in json.dumps(status)


def test_releases_contract(docs: dict[str, Any]) -> None:
    doc = docs["releases"]
    assert_envelope(doc)
    assert doc["available"] is True
    assert doc["repo"] == "lmsysorg/sglang-npu"
    assert doc["workflow"]["file"] == "release-docker-npu.yml"
    assert [column["key"] for column in doc["columns"]] == ["a3", "950"]
    assert doc["rules"]["required_release_images"]["status"] == "pending"
    assert doc["pending"] == [
        {
            "id": "required_release_images",
            "note": doc["rules"]["required_release_images"]["reason"],
        }
    ]
    # No business-required complete/incomplete verdicts are emitted.
    assert not any(row["status"] in ("complete", "incomplete") for row in doc["releases"])
    for row in doc["releases"]:
        assert row["status"] in RELEASE_STATUSES
        assert row["status"] not in ("complete", "incomplete")
        assert row["tag"].startswith("v")
        assert row["release_url"].startswith("https://github.com/")
        assert set(row["images"]) == {"a3", "950"}
        assert all(
            tag == f"{row['tag']}-cann{row['expected_cann']}-{device}"
            for device, tag in row["expected_tags"].items()
        )
        for device, cell in row["images"].items():
            assert cell["device"] == device
            assert cell["status"] in IMAGE_STATUSES | {"not_built"}
            if cell["status"] == "available":
                assert cell["tag"] is not None
                assert cell["tag"].startswith(row["tag"])
                assert cell["tag_last_updated"]
            assert isinstance(cell["platforms"], dict)
        if row["comparable"]:
            assert isinstance(row["expected"], int)
            assert isinstance(row["published"], int)
            assert 0 <= row["published"] <= row["expected"]
            assert isinstance(row["missing"], int)
        else:
            assert row["expected"] is None and row["published"] is None
            assert row["status"] == "unknown"
            assert row["notes"]
        assert row["workflow"]["ref"] == row["tag"]
        assert row["workflow"]["source"] in {"github", "cache", "not_fetched", "actual_tags", "unavailable"}
    for event in doc["events"]:
        assert event["type"] in {"release_failed", "release_image_missing"}
        assert event["severity"] in {"error", "warning"}
        assert event["date"] == event["local_date"].replace("-", "")

    # The real v1.0.1 example: both manifests + platform tags on lmsysorg/sglang-npu.
    v101 = next(row for row in doc["releases"] if row["tag"] == "v1.0.1")
    assert v101["status"] == "available"
    assert (v101["expected"], v101["published"], v101["missing"]) == (2, 2, 0)
    assert v101["images"]["a3"]["tag"] == "v1.0.1-cann9.2.0-a3"
    assert v101["images"]["950"]["tag"] == "v1.0.1-cann9.2.0-950"
    assert set(v101["images"]["a3"]["platforms"]) == {"amd64", "arm64"}
    # Old releases built to lmsysorg/sglang: honest unknown, not missing.
    v100 = next(row for row in doc["releases"] if row["tag"] == "v1.0.0")
    assert v100["status"] == "unknown"
    assert v100["comparable"] is False
    assert v100["images"]["a3"]["status"] == "unknown"
    assert "lmsysorg/sglang" in v100["workflow"]["image_repo"]


def test_cann_contract(docs: dict[str, Any]) -> None:
    doc = docs["cann"]
    assert_envelope(doc)
    assert doc["available"] is True
    assert doc["release_list"] == {"available": True, "reason": None}
    assert doc["cache"]["mode"] in {"live", "fresh_cache", "cache", "none"}
    assert doc["cache"]["ttl_hours"] == 6.0
    ci = doc["ci"]
    assert ci["cann_version"] == "9.2.0"
    assert ci["kernel_tag"] == "2026.12.0.post11"
    assert ci["kernel_tag_source"] in {"workflow_snapshot", "config"}
    assert ci["source"] in {"workflow_snapshot", "config_fallback"}
    assert [track["track"] for track in ci["tracks"]] == ["nightly", "release"]
    for track in ci["tracks"]:
        assert track["cann_version"] in {"9.2.0"}
        assert track["image_repo"].startswith("lmsysorg/sglang-npu")
    # Stable and pre-release rows are separate; only stable drives latest/lag.
    stable = doc["stable"]
    prereleases = doc["prereleases"]
    assert stable and prereleases
    assert all(row["channel"] == "stable" and row["prerelease"] is False for row in stable)
    assert all(row["prerelease"] is True for row in prereleases)
    assert all(row["verdict"] in {"in_ci", "not_in_ci", "superseded", "unknown"} for row in stable)
    assert all(row["verdict"] == "preview" for row in prereleases)
    assert doc["latest_stable"] == "9.2.5"
    assert doc["latest_stable_released_at"] == "2026-12-15"
    assert doc["summary"]["newest_stable"] == "9.2.5"
    assert doc["summary"]["ci_lag_versions"] == ["9.2.5", "9.2.2", "9.2.1"]
    assert doc["summary"]["ci_lag_days"] == 59
    assert doc["summary"]["days_since_latest_stable"] == 15
    assert doc["summary"]["ci_version_age_days"] == 74
    assert doc["summary"]["latest_stable_not_in_ci"] is True
    assert set(doc["summary"]["preview"]) == {row["version"] for row in prereleases}
    assert not (set(doc["summary"]["preview"]) & set(doc["summary"]["not_in_ci"]))
    for row in stable + prereleases:
        assert row["channel"] in CANN_CHANNELS
        assert row["verdict"] in CANN_VERDICTS
        assert row["release_url"].startswith("https://www.hiascend.com/")
        assert row["released_at"] and len(row["released_at"]) == 10
        if row["verdict"] == "not_in_ci":
            assert row["ci_tracks"] == []
            assert row["release_images"] == []
        if row["verdict"] == "in_ci":
            assert row["ci_tracks"] == ["nightly", "release"]
    in_ci = next(row for row in stable if row["version"] == "9.2.0")
    assert [item["tag"] for item in in_ci["release_images"]] == [
        "v1.0.1-cann9.2.0-a3",
        "v1.0.1-cann9.2.0-950",
    ]
    assert set(doc["links"]) == {"bulletins", "download", "release_notes", "compatibility"}
    sources = {source["name"]: source["status"] for source in doc["sources"]}
    assert sources == {
        "bulletins_md": "ok",
        "download_md": "ok",
        "release_notes": "blocked",
        "compatibility": "ok",
    }
    assert doc["pending"] == []
    assert all("nvidia" not in json.dumps(row).lower() for row in stable)


def test_summary_and_cli_contract(docs: dict[str, Any]) -> None:
    summary = docs["summary"]
    assert summary["target"] == "docker-images"
    assert summary["days"] == 3
    assert set(summary["files"]) == {
        str(docs["tmp"] / "site" / "api" / "docker-images" / "status.json"),
        str(docs["tmp"] / "site" / "api" / "docker-images" / "releases.json"),
        str(docs["tmp"] / "site" / "api" / "docker-images" / "cann.json"),
    }
    assert summary["degraded"] is bool(summary["warnings"])
    assert summary["grid"] == {"not_run": 1, "failed": 1, "all_available": 1}
    assert summary["releases"]["count"] == 4
    assert summary["cann"]["latest_stable"] == "9.2.5"
    assert summary["cann"]["ci_version"] == "9.2.0"


def test_published_files_are_strict_json_without_bom(docs: dict[str, Any]) -> None:
    path = api_dir(docs["tmp"])
    for name in ("status.json", "releases.json", "cann.json"):
        raw = (path / name).read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        text = raw.decode("utf-8")
        assert text.endswith("\n")
        parsed = json.loads(text)
        assert isinstance(parsed, dict)


def test_live_site_snapshot_when_present() -> None:
    """Validate the live site/api snapshot if the repo has one (real run)."""
    from tests.unit.docker_images.fixtures import REPO_ROOT

    live = REPO_ROOT / "site" / "api" / "docker-images"
    if not (live / "status.json").is_file():
        pytest.skip("no live site/api/docker-images snapshot present")
    status = json.loads((live / "status.json").read_text(encoding="utf-8"))
    releases = json.loads((live / "releases.json").read_text(encoding="utf-8"))
    cann = json.loads((live / "cann.json").read_text(encoding="utf-8"))
    for doc in (status, releases, cann):
        assert_envelope(doc)
    assert [column["key"] for column in status["columns"]] == ["a3-cann9.2.0", "950-cann9.2.0"]
    assert status["rules"]["required_images"]["status"] == "pending"
    assert releases["rules"]["required_release_images"]["status"] == "pending"
    assert len(status["days"]) == status["days_count"] == 14
    for day in status["days"]:
        assert day["status"] in DAY_STATUSES
        assert len(day["images"]) == 2
    for row in releases["releases"]:
        assert row["status"] in RELEASE_STATUSES
        assert "complete" not in row["status"] and "incomplete" not in row["status"]
    assert all(row["channel"] == "stable" for row in cann["stable"])
    assert all(row["prerelease"] for row in cann["prereleases"])
    assert cann["latest_stable"] not in set(cann["summary"]["preview"])
