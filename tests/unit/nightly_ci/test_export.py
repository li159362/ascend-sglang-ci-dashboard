"""Unit tests for Nightly CI run detail and JSON export (Task 11)."""

from __future__ import annotations

import json
import os
import stat
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from collector.common.timeutil import date_str, parse_utc, window_dates
from collector.nightly_ci import export
from collector.nightly_ci.config import NightlyConfig, load_config
from collector.nightly_ci.export import (
    run_detail_document,
    status_document,
    workflow_meta,
    write_json,
    write_status_files,
)
from collector.nightly_ci.models import FailedFile, TestFileResult

REPO_ROOT = Path(__file__).resolve().parents[3]
GEN = parse_utc("2026-12-24T12:00:00Z")
GEN_ISO = "2026-12-24T12:00:00Z"
END_DATE = date(2026, 12, 24)

EXPECTED_SOURCE = {
    "repo": "sgl-project/sglang",
    "commit": "",
    "collected_by": "collector-cli",
}
EXPECTED_EVENTS = {
    "scheduled": ["schedule"],
    "manual": ["workflow_dispatch"],
    "excluded": ["pull_request"],
}
EXPECTED_LINES = {
    "npu_nightly": ("Nightly Test (NPU)", "npu", "test", "nightly-test-npu.yml"),
    "npu_nightly_pr": (
        "Nightly PR Test (NPU)",
        "npu",
        "test",
        "nightly-pr-test-npu.yml",
    ),
    "npu_image": (
        "Release Docker Images Nightly (NPU)",
        "npu",
        "image_build",
        "release-docker-npu-nightly.yml",
    ),
    "nv_pr": ("PR Test Base", "nvidia", "test", "pr-test.yml"),
    "nv_nightly": ("Nightly Test (Nvidia)", "nvidia", "test", "nightly-test-nvidia.yml"),
    "nv_weekly": ("Weekly Test (Nvidia)", "nvidia", "test", "weekly-test-nvidia.yml"),
}
WORKFLOW_META_KEYS = {
    "label",
    "vendor",
    "kind",
    "repo",
    "workflow_file",
    "html_url",
    "expected_slots",
    "job_expectations",
    "expected",
    "events",
    "enabled",
}
STATUS_KEYS = {
    "schema_version",
    "generated_at",
    "timezone",
    "source",
    "degraded",
    "warnings",
    "days",
    "workflows",
    "health",
    "job_status_matrix",
    "jobs_detail_coverage",
    "config",
}
STATUS_CONFIG_KEYS = {
    "windows",
    "backfill_days",
    "file_level_recent_days",
    "log_max_workers",
    "events",
}
RUN_DETAIL_KEYS = {
    "schema_version",
    "generated_at",
    "run_id",
    "run_attempt",
    "workflow_id",
    "head_sha",
    "jobs",
    "warnings",
}
JOB_DETAIL_KEYS = {
    "id",
    "run_id",
    "line_id",
    "name",
    "suite",
    "partition",
    "case",
    "kind",
    "hardware",
    "conditional",
    "status",
    "conclusion",
    "created_at",
    "started_at",
    "completed_at",
    "duration_minutes",
    "labels",
    "runner_name",
    "html_url",
    "log_url",
    "tests_passed",
    "tests_total",
    "tests_summary",
    "tests",
    "tests_source",
    "failed_files",
    "parse_warnings",
    "log_available",
    "log_parsed",
}

TIMED_TEST = TestFileResult("test/registered/npu/test_a.py", True, 3.0)
FAILED_TEST = FailedFile("test/registered/npu/test_a.py", 1, None)


@pytest.fixture(scope="module")
def repo_config() -> NightlyConfig:
    return load_config(REPO_ROOT / "config" / "nightly_ci.yml")


def _round_trip(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def _workflows(config: NightlyConfig) -> dict[str, dict]:
    return {line.id: workflow_meta(line, config) for line in config.lines}


def _window_inputs(config: NightlyConfig) -> tuple[dict[int, dict], dict[int, dict]]:
    health = {
        days: {"summary": {}, "daily": []}
        for days in config.windows
    }
    matrix = {
        days: {"window_days": days, "columns": [], "rows": []}
        for days in config.windows
    }
    return health, matrix


# --- workflow_meta ----------------------------------------------------------


def test_workflow_meta_for_all_configured_lines(repo_config: NightlyConfig) -> None:
    assert set(EXPECTED_LINES) == {line.id for line in repo_config.lines}
    for line in repo_config.lines:
        label, vendor, kind, bare_file = EXPECTED_LINES[line.id]
        meta = workflow_meta(line, repo_config)
        assert set(meta) == WORKFLOW_META_KEYS
        assert meta["label"] == label
        assert meta["vendor"] == vendor
        assert meta["kind"] == kind
        assert meta["repo"] == "sgl-project/sglang"
        assert meta["workflow_file"] == f".github/workflows/{bare_file}"
        assert meta["html_url"] == (
            "https://github.com/sgl-project/sglang/actions/workflows/"
            f"{bare_file}"
        )
        assert meta["expected_slots"] == [
            {"cron": slot.cron, "tz": slot.tz, "grace_minutes": slot.grace_minutes}
            for slot in line.expected_slots
        ]
        assert meta["job_expectations"] == {
            "mode": "observed_only",
            "conditional_jobs": list(line.conditional_jobs),
        }
        assert meta["events"] == EXPECTED_EVENTS
        assert meta["expected"] is True
        assert meta["enabled"] is True
        assert _round_trip(meta) == meta


def test_workflow_meta_npu_lines_and_slots(repo_config: NightlyConfig) -> None:
    npu_nightly = workflow_meta(repo_config.line("npu_nightly"), repo_config)
    assert npu_nightly["expected_slots"] == [
        {"cron": "0 16 * * *", "tz": "UTC", "grace_minutes": 240}
    ]
    assert npu_nightly["job_expectations"]["conditional_jobs"] == [
        "multi-node-poc-accuracy-odd-day",
        "multi-node-poc-accuracy-even-day",
    ]
    npu_pr = workflow_meta(repo_config.line("npu_nightly_pr"), repo_config)
    assert npu_pr["expected_slots"] == [
        {"cron": "0 8,20 * * *", "tz": "UTC", "grace_minutes": 240}
    ]
    image = workflow_meta(repo_config.line("npu_image"), repo_config)
    assert image["kind"] == "image_build"
    assert image["label"] == "Release Docker Images Nightly (NPU)"
    weekly = workflow_meta(repo_config.line("nv_weekly"), repo_config)
    assert weekly["expected_slots"] == [
        {"cron": "0 0 * * 0", "tz": "UTC", "grace_minutes": 240}
    ]
    assert weekly["vendor"] == "nvidia"


def test_workflow_meta_disabled_line_and_fresh_mutable_values(
    repo_config: NightlyConfig,
) -> None:
    line = replace(repo_config.line("npu_nightly"), enabled=False)
    meta = workflow_meta(line, repo_config)
    assert meta["enabled"] is False
    assert meta["expected"] is True

    meta["expected_slots"].append({"cron": "1 2 * * *", "tz": "UTC", "grace_minutes": 1})
    meta["job_expectations"]["conditional_jobs"].append("mutated")
    meta["events"]["scheduled"].append("mutated")

    again = workflow_meta(line, repo_config)
    assert again["expected_slots"] == [
        {"cron": "0 16 * * *", "tz": "UTC", "grace_minutes": 240}
    ]
    assert again["job_expectations"]["conditional_jobs"] == [
        "multi-node-poc-accuracy-odd-day",
        "multi-node-poc-accuracy-even-day",
    ]
    assert again["events"] == EXPECTED_EVENTS


# --- run_detail_document ----------------------------------------------------


def test_run_detail_document_has_contract_shape(run_factory) -> None:
    run = run_factory(run_id=51104596975, run_attempt=2, head_sha="c23de43b")
    doc = run_detail_document(run, [], GEN)
    assert set(doc) == RUN_DETAIL_KEYS
    assert doc["schema_version"] == "0.1"
    assert doc["generated_at"] == GEN_ISO
    assert doc["run_id"] == 51104596975
    assert doc["run_attempt"] == 2
    assert doc["workflow_id"] == "npu_nightly"
    assert doc["head_sha"] == "c23de43b"
    assert "headline_sha" not in doc
    assert doc["jobs"] == []
    assert doc["warnings"] == []
    assert _round_trip(doc) == doc


def test_run_detail_serializes_test_job_and_parse_artifacts(
    run_factory, normalized_job_factory
) -> None:
    job = normalized_job_factory(
        status="completed",
        conclusion="failure",
        tests_passed=29,
        tests_total=30,
        tests=(
            TestFileResult("test/registered/npu/test_ok.py", True, 120.5),
            TestFileResult("test/registered/npu/test_fail.py", False, 42.0),
        ),
        failed_files=(
            FailedFile("test/registered/npu/test_fail.py", 137, None),
            FailedFile("test/registered/npu/test_timeout.py", None, 1800),
        ),
        parse_warnings=("Test Summary 29/30 does not match TIMINGS 1/2",),
    )
    run = run_factory()
    doc = run_detail_document(run, [job], GEN)
    assert set(doc) == RUN_DETAIL_KEYS
    assert len(doc["jobs"]) == 1
    serialized = doc["jobs"][0]
    assert set(serialized) == JOB_DETAIL_KEYS
    assert serialized["id"] == 14000000002
    assert serialized["run_id"] == 51104596975
    assert serialized["line_id"] == "npu_nightly"
    assert serialized["name"] == "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)"
    assert serialized["suite"] == "nightly-test-1-npu-a3"
    assert serialized["partition"] == 0
    assert serialized["case"] is None
    assert serialized["kind"] == "test"
    assert serialized["hardware"] == "a3"
    assert serialized["conditional"] is False
    assert serialized["status"] == "completed"
    assert serialized["conclusion"] == "failure"
    assert serialized["created_at"] == "2026-12-22T16:06:09Z"
    assert serialized["started_at"] == "2026-12-22T16:07:10Z"
    assert serialized["completed_at"] == "2026-12-22T17:45:00Z"
    assert serialized["duration_minutes"] == 97.83
    assert serialized["labels"] == ["self-hosted", "linux-aarch64-a3-2-"]
    assert serialized["runner_name"] == "linux-aarch64-a3-2-runner-01"
    assert serialized["html_url"] == (
        "https://github.com/sgl-project/sglang/actions/runs/"
        "51104596975/job/14000000002"
    )
    assert serialized["log_url"] is None
    assert serialized["tests_passed"] == 29
    assert serialized["tests_total"] == 30
    assert serialized["tests_summary"] == {"passed": 29, "total": 30, "raw": None}
    assert serialized["tests"] == [
        {"file": "test/registered/npu/test_ok.py", "passed": True, "elapsed": 120.5},
        {"file": "test/registered/npu/test_fail.py", "passed": False, "elapsed": 42.0},
    ]
    assert serialized["tests_source"] == "timings"
    assert serialized["failed_files"] == [
        {
            "file": "test/registered/npu/test_fail.py",
            "exit_code": 137,
            "timeout_seconds": None,
        },
        {
            "file": "test/registered/npu/test_timeout.py",
            "exit_code": None,
            "timeout_seconds": 1800,
        },
    ]
    assert serialized["parse_warnings"] == [
        "Test Summary 29/30 does not match TIMINGS 1/2"
    ]
    assert serialized["log_available"] is True
    assert serialized["log_parsed"] is True
    assert _round_trip(doc) == doc


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        pytest.param(
            {"tests_passed": 30, "tests_total": 30},
            {
                "tests_passed": 30,
                "tests_total": 30,
                "tests_summary": {"passed": 30, "total": 30, "raw": None},
                "tests": [],
                "tests_source": None,
                "failed_files": [],
                "parse_warnings": [],
                "log_available": True,
                "log_parsed": True,
            },
            id="summary-only",
        ),
        pytest.param(
            {},
            {
                "tests_passed": None,
                "tests_total": None,
                "tests_summary": None,
                "tests": [],
                "tests_source": None,
                "failed_files": [],
                "parse_warnings": [],
                "log_available": False,
                "log_parsed": False,
            },
            id="no-parse-artifacts",
        ),
        pytest.param(
            {"tests": (TIMED_TEST,)},
            {
                "tests_passed": None,
                "tests_total": None,
                "tests_summary": None,
                "tests": [
                    {
                        "file": "test/registered/npu/test_a.py",
                        "passed": True,
                        "elapsed": 3.0,
                    }
                ],
                "tests_source": "timings",
                "failed_files": [],
                "parse_warnings": [],
                "log_available": True,
                "log_parsed": True,
            },
            id="timings-only",
        ),
        pytest.param(
            {"tests_passed": 12},
            {
                "tests_passed": 12,
                "tests_total": None,
                "tests_summary": None,
                "tests": [],
                "tests_source": None,
                "failed_files": [],
                "parse_warnings": [],
                "log_available": True,
                "log_parsed": True,
            },
            id="half-known-summary",
        ),
        pytest.param(
            {"failed_files": (FAILED_TEST,)},
            {
                "tests_passed": None,
                "tests_total": None,
                "tests_summary": None,
                "tests": [],
                "tests_source": None,
                "failed_files": [
                    {
                        "file": "test/registered/npu/test_a.py",
                        "exit_code": 1,
                        "timeout_seconds": None,
                    }
                ],
                "parse_warnings": [],
                "log_available": True,
                "log_parsed": True,
            },
            id="failed-files-only",
        ),
        pytest.param(
            {"parse_warnings": ("malformed TIMINGS line",)},
            {
                "tests_passed": None,
                "tests_total": None,
                "tests_summary": None,
                "tests": [],
                "tests_source": None,
                "failed_files": [],
                "parse_warnings": ["malformed TIMINGS line"],
                "log_available": True,
                "log_parsed": True,
            },
            id="parse-warnings-only",
        ),
        pytest.param(
            {"log_fetched": True},
            {
                "tests_passed": None,
                "tests_total": None,
                "tests_summary": None,
                "tests": [],
                "tests_source": None,
                "failed_files": [],
                "parse_warnings": [],
                "log_available": True,
                "log_parsed": False,
            },
            id="fetched-but-unparsed",
        ),
        pytest.param(
            {"log_fetched": True, "log_parsed": True},
            {
                "tests_passed": None,
                "tests_total": None,
                "tests_summary": None,
                "tests": [],
                "tests_source": None,
                "failed_files": [],
                "parse_warnings": [],
                "log_available": True,
                "log_parsed": True,
            },
            id="fetched-and-parsed-flags-only",
        ),
    ],
)
def test_run_detail_tests_source_and_log_availability(
    normalized_job_factory, run_factory, overrides, expected
) -> None:
    job = normalized_job_factory(**overrides)
    doc = run_detail_document(run_factory(), [job], GEN)
    serialized = doc["jobs"][0]
    for key, value in expected.items():
        assert serialized[key] == value, key


@pytest.mark.parametrize(
    ("kind", "suite", "hardware"),
    [
        ("build", "build amd64-a3", "a3"),
        ("merge", "merge multi-arch manifest", None),
    ],
)
def test_run_detail_build_jobs_suppress_test_artifacts(
    kind, suite, hardware, normalized_job_factory, run_factory
) -> None:
    job = normalized_job_factory(
        job_id=3001,
        line_id="npu_image",
        run_id=51104597000,
        raw_name=f"release-docker / {suite}",
        suite=suite,
        partition=None,
        case=None,
        kind=kind,
        hardware=hardware,
        tests_passed=5,
        tests_total=5,
        tests=(TestFileResult("test/registered/npu/test_a.py", True, 1.0),),
    )
    run = run_factory(run_id=51104597000, line_id="npu_image")
    doc = run_detail_document(run, [job], GEN)
    serialized = doc["jobs"][0]
    assert serialized["id"] == 3001
    assert serialized["kind"] == kind
    assert serialized["suite"] == suite
    assert serialized["tests_passed"] is None
    assert serialized["tests_total"] is None
    assert serialized["tests_summary"] is None
    assert serialized["tests"] is None
    assert serialized["tests_source"] is None
    assert serialized["failed_files"] == []
    assert serialized["parse_warnings"] == []
    assert serialized["log_available"] is False
    assert serialized["log_parsed"] is False


def test_run_detail_duration_uses_precomputed_or_timestamp_fallback(
    normalized_job_factory, run_factory
) -> None:
    precomputed = normalized_job_factory(job_id=1, duration_minutes=12.34)
    fallback = normalized_job_factory(
        job_id=2,
        duration_minutes=None,
        started_at=parse_utc("2026-12-22T16:00:00Z"),
        completed_at=parse_utc("2026-12-22T17:30:00Z"),
    )
    missing = normalized_job_factory(
        job_id=3, duration_minutes=None, started_at=None, completed_at=None
    )
    negative = normalized_job_factory(
        job_id=4,
        duration_minutes=None,
        started_at=parse_utc("2026-12-22T17:00:00Z"),
        completed_at=parse_utc("2026-12-22T16:00:00Z"),
    )
    doc = run_detail_document(run_factory(), [precomputed, fallback, missing, negative], GEN)
    assert [job["duration_minutes"] for job in doc["jobs"]] == [12.34, 90.0, None, None]


def test_run_detail_non_finite_numbers_serialize_as_null(
    normalized_job_factory, run_factory
) -> None:
    fallback = normalized_job_factory(
        job_id=1,
        duration_minutes=float("nan"),
        started_at=parse_utc("2026-12-22T16:00:00Z"),
        completed_at=parse_utc("2026-12-22T17:30:00Z"),
        tests=(
            TestFileResult("test/registered/npu/test_nan.py", True, float("nan")),
            TestFileResult("test/registered/npu/test_inf.py", False, float("inf")),
        ),
    )
    no_timestamps = normalized_job_factory(
        job_id=2,
        duration_minutes=float("-inf"),
        started_at=None,
        completed_at=None,
    )
    doc = run_detail_document(run_factory(), [fallback, no_timestamps], GEN)
    first = doc["jobs"][0]
    assert first["duration_minutes"] == 90.0
    assert [test["elapsed"] for test in first["tests"]] == [None, None]
    assert first["tests_source"] == "timings"
    assert first["log_available"] is True
    assert first["log_parsed"] is True
    assert doc["jobs"][1]["duration_minutes"] is None
    assert json.loads(json.dumps(doc, allow_nan=False)) == doc


def test_run_detail_preserves_job_order_and_identity(
    normalized_job_factory, run_factory
) -> None:
    jobs = [
        normalized_job_factory(
            job_id=30,
            raw_name="pr-test-npu / pr-gate",
            suite="pr-gate",
            partition=None,
            kind="gate",
            hardware=None,
        ),
        normalized_job_factory(
            job_id=10,
            raw_name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (1)",
            suite="nightly-test-1-npu-a3",
            partition=1,
        ),
        normalized_job_factory(
            job_id=20,
            raw_name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
            suite="nightly-test-1-npu-a3",
            partition=0,
        ),
    ]
    doc = run_detail_document(run_factory(), jobs, GEN)
    assert [job["id"] for job in doc["jobs"]] == [30, 10, 20]
    assert [job["kind"] for job in doc["jobs"]] == ["gate", "test", "test"]
    assert {job["run_id"] for job in doc["jobs"]} == {51104596975}
    assert {job["line_id"] for job in doc["jobs"]} == {"npu_nightly"}


def test_run_detail_serializes_missing_values_as_null(
    normalized_job_factory, run_factory
) -> None:
    run = run_factory(run_attempt=None, head_sha=None)
    job = normalized_job_factory(
        job_id=None,
        raw_name=None,
        suite="unknown",
        partition=None,
        case=None,
        kind="other",
        hardware=None,
        status=None,
        conclusion=None,
        created_at=None,
        started_at=None,
        completed_at=None,
        labels=(),
        runner_name=None,
        html_url=None,
        duration_minutes=None,
    )
    doc = run_detail_document(run, [job], GEN)
    assert doc["run_attempt"] is None
    assert doc["head_sha"] is None
    serialized = doc["jobs"][0]
    for key in (
        "id",
        "partition",
        "case",
        "hardware",
        "status",
        "conclusion",
        "created_at",
        "started_at",
        "completed_at",
        "duration_minutes",
        "runner_name",
        "html_url",
        "tests_passed",
        "tests_total",
        "tests_summary",
    ):
        assert serialized[key] is None, key
    assert serialized["name"] is None
    assert serialized["labels"] == []
    assert serialized["tests"] == []
    assert serialized["tests_source"] is None
    assert serialized["failed_files"] == []
    assert serialized["parse_warnings"] == []
    assert serialized["log_available"] is False
    assert serialized["log_parsed"] is False


def test_run_detail_omits_excluded_analysis_and_recommendation_jobs(
    normalized_job_factory, run_factory
) -> None:
    jobs = [
        normalized_job_factory(job_id=1),
        normalized_job_factory(
            job_id=2,
            raw_name="pr-test-npu / Analyze failure report",
            kind="other",
        ),
        normalized_job_factory(
            job_id=3,
            raw_name=(
                "pr-test-npu / Analyze failure report / "
                "cross-reference failures with recommendations"
            ),
            kind="other",
        ),
        normalized_job_factory(
            job_id=4,
            raw_name="Recommend tests from coverage",
            kind="other",
        ),
        normalized_job_factory(
            job_id=5,
            raw_name="pr-test-npu / recommend-tests-from-coverage",
            kind="other",
        ),
        normalized_job_factory(
            job_id=6, raw_name="pr-test-npu / check-all-jobs", kind="gate"
        ),
    ]
    doc = run_detail_document(run_factory(), jobs, GEN)
    assert [job["id"] for job in doc["jobs"]] == [1, 6]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(GEN, GEN_ISO, id="utc-datetime"),
        pytest.param(
            datetime(2026, 12, 24, 20, 0, 0, tzinfo=timezone(timedelta(hours=8))),
            GEN_ISO,
            id="offset-datetime",
        ),
        pytest.param("2026-12-24T12:00:00Z", GEN_ISO, id="z-string"),
        pytest.param("2026-12-24T20:00:00+08:00", GEN_ISO, id="offset-string"),
        pytest.param("2026-12-24T12:00:00+00:00", GEN_ISO, id="plus-zero-string"),
        pytest.param(
            "2026-12-24T12:00:00.123456Z",
            "2026-12-24T12:00:00.123456Z",
            id="fractional-seconds",
        ),
    ],
)
def test_run_detail_generated_at_is_normalized_to_utc_z(
    run_factory, value, expected
) -> None:
    doc = run_detail_document(run_factory(), [], value)
    assert doc["generated_at"] == expected


@pytest.mark.parametrize(
    ("value", "error"),
    [
        pytest.param(datetime(2026, 12, 24, 12, 0, 0), ValueError, id="naive-datetime"),
        pytest.param("2026-12-24T12:00:00", ValueError, id="naive-string"),
        pytest.param("not-a-timestamp", ValueError, id="bad-string"),
        pytest.param("", ValueError, id="empty-string"),
        pytest.param(None, TypeError, id="none"),
        pytest.param(123, TypeError, id="int"),
    ],
)
def test_run_detail_rejects_invalid_generated_at(run_factory, value, error) -> None:
    with pytest.raises(error):
        run_detail_document(run_factory(), [], value)


@pytest.mark.parametrize("field", ["created_at", "started_at", "completed_at"])
def test_run_detail_rejects_naive_job_timestamps(
    normalized_job_factory, run_factory, field
) -> None:
    job = normalized_job_factory(**{field: datetime(2026, 12, 22, 16, 0, 0)})
    with pytest.raises(ValueError, match=f"job.{field}"):
        run_detail_document(run_factory(), [job], GEN)


# --- status_document --------------------------------------------------------


def test_status_document_has_contract_keys_envelope_and_config(
    repo_config: NightlyConfig,
) -> None:
    workflows = _workflows(repo_config)
    health = {
        "summary": {"npu_nightly": {"label": "Nightly Test (NPU)", "total_runs": 2}},
        "daily": [{"date": "2026-12-24", "timezone": "Asia/Shanghai", "workflows": {}}],
    }
    matrix = {"window_days": 7, "columns": [], "rows": []}
    coverage = {"with_jobs": 2, "completed": 2, "failed_fetches": 0, "missing_logs": 0}
    warnings = [
        {
            "code": "LOG_FETCH_FAILED",
            "message": "日志缺失：部分 job 无法解析",
            "source": "npu_nightly",
            "at": GEN_ISO,
        }
    ]
    doc = status_document(
        7, GEN, repo_config, workflows, health, matrix, coverage, warnings, True
    )
    assert set(doc) == STATUS_KEYS
    assert doc["schema_version"] == "0.1"
    assert doc["generated_at"] == GEN_ISO
    assert doc["timezone"] == "Asia/Shanghai"
    assert doc["source"] == EXPECTED_SOURCE
    assert doc["degraded"] is True
    assert doc["warnings"] == warnings
    assert doc["days"] == 7
    assert doc["workflows"] == workflows
    assert list(doc["workflows"]) == [line.id for line in repo_config.lines]
    assert doc["health"] == health
    assert doc["job_status_matrix"] == matrix
    assert doc["jobs_detail_coverage"] == coverage
    assert doc["config"] == {
        "windows": [7, 14],
        "backfill_days": 14,
        "file_level_recent_days": 7,
        "log_max_workers": 3,
        "events": ["schedule"],
    }
    assert set(doc["config"]) == STATUS_CONFIG_KEYS
    assert _round_trip(doc) == doc


def test_status_document_clean_envelope_and_custom_config(
    repo_config: NightlyConfig,
) -> None:
    config = replace(
        repo_config,
        timezone="UTC",
        windows=(7,),
        backfill_days=3,
        file_level_recent_days=1,
        log_max_workers=5,
    )
    doc = status_document(
        7,
        "2026-12-24T20:00:00+08:00",
        config,
        {},
        {"summary": {}, "daily": []},
        {"window_days": 7, "columns": [], "rows": []},
        {"with_jobs": 0, "completed": 0, "failed_fetches": 0, "missing_logs": 0},
        (),
        0,
    )
    assert set(doc) == STATUS_KEYS
    assert doc["generated_at"] == GEN_ISO
    assert doc["timezone"] == "UTC"
    assert doc["degraded"] is False
    assert doc["warnings"] == []
    assert doc["days"] == 7
    assert doc["workflows"] == {}
    assert doc["config"] == {
        "windows": [7],
        "backfill_days": 3,
        "file_level_recent_days": 1,
        "log_max_workers": 5,
        "events": ["schedule"],
    }
    assert _round_trip(doc) == doc


@pytest.mark.parametrize(
    "days", [0, -7, 7.0, "7", True, None], ids=["zero", "negative", "float", "str", "bool", "none"]
)
def test_status_document_rejects_invalid_days(repo_config: NightlyConfig, days) -> None:
    with pytest.raises(ValueError, match="days"):
        status_document(
            days,
            GEN,
            repo_config,
            {},
            {"summary": {}, "daily": []},
            {"window_days": 7, "columns": [], "rows": []},
            {},
            [],
            False,
        )


def test_status_document_returns_fresh_envelope_and_copies_warnings(
    repo_config: NightlyConfig,
) -> None:
    workflows = _workflows(repo_config)
    warnings = [{"code": "PARTIAL", "message": "m", "source": "s", "at": GEN_ISO}]
    args = (
        repo_config,
        workflows,
        {"summary": {}, "daily": []},
        {"window_days": 7, "columns": [], "rows": []},
        {},
        warnings,
        False,
    )
    first = status_document(7, GEN, *args)
    first["source"]["repo"] = "mutated/repo"
    first["config"]["windows"].append(30)
    first["config"]["events"].append("mutated")
    first["warnings"].append({"code": "MUTATED"})
    first["workflows"]["extra"] = {}

    second = status_document(7, GEN, *args)
    assert second["source"] == EXPECTED_SOURCE
    assert second["config"]["windows"] == [7, 14]
    assert second["config"]["events"] == ["schedule"]
    assert second["warnings"] == warnings
    assert "extra" not in second["workflows"]
    assert "extra" not in workflows
    assert warnings == [{"code": "PARTIAL", "message": "m", "source": "s", "at": GEN_ISO}]


# --- write_json -------------------------------------------------------------


def test_write_json_writes_utf8_pretty_json_and_creates_parents(tmp_path: Path) -> None:
    target = tmp_path / "site" / "api" / "nightly-ci" / "sample.json"
    data = {
        "message": "日志缺失 → 跳过",
        "nested": {"count": 2, "ok": True},
        "missing": None,
    }
    written = write_json(target, data)
    assert written == target
    assert target.is_file()
    raw = target.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8")
    assert "\r" not in text
    assert "日志缺失 → 跳过" in text
    assert "\\u65e5" not in text
    assert text == json.dumps(data, ensure_ascii=False, indent=2)
    assert json.loads(text) == data
    assert [path.name for path in target.parent.iterdir()] == [target.name]


def test_write_json_replaces_existing_file(tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    target.write_text('{"stale": true}', encoding="utf-8")
    write_json(target, {"fresh": True})
    assert json.loads(target.read_text(encoding="utf-8")) == {"fresh": True}
    assert [path.name for path in tmp_path.iterdir()] == [target.name]


@pytest.mark.parametrize(
    "data",
    [
        pytest.param({"bad": object()}, id="object"),
        pytest.param({"bad": {1, 2}}, id="set"),
        pytest.param({"bad": float("nan")}, id="nan"),
        pytest.param({"bad": float("inf")}, id="inf"),
        pytest.param({"bad": float("-inf")}, id="neg-inf"),
    ],
)
def test_write_json_serialization_failure_leaves_existing_file_intact(
    tmp_path: Path, data
) -> None:
    target = tmp_path / "out.json"
    target.write_bytes(b'{"old": true}\n')
    original = target.read_bytes()
    with pytest.raises((TypeError, ValueError)):
        write_json(target, data)
    assert target.read_bytes() == original
    assert [path.name for path in tmp_path.iterdir()] == [target.name]


def test_write_json_serialization_failure_does_not_touch_filesystem(tmp_path: Path) -> None:
    target = tmp_path / "missing" / "out.json"
    with pytest.raises(TypeError):
        write_json(target, {"bad": object()})
    assert not target.parent.exists()
    assert not target.exists()


def test_write_json_chmods_temp_file_to_0644_before_replace(
    tmp_path: Path, monkeypatch
) -> None:
    target = tmp_path / "out.json"
    calls: list[tuple[Path, int]] = []
    real_chmod = os.chmod

    def spy(path, mode):
        calls.append((Path(path), mode))
        return real_chmod(path, mode)

    monkeypatch.setattr(export.os, "chmod", spy)
    write_json(target, {"ok": True})

    assert len(calls) == 1
    temp_path, mode = calls[0]
    assert mode == 0o644
    assert temp_path.parent == target.parent
    assert temp_path.name.startswith(".out.json.")
    assert not temp_path.exists()
    assert target.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes only")
def test_write_json_publishes_world_readable_files(tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    write_json(target, {"ok": True})
    assert stat.S_IMODE(target.stat().st_mode) == 0o644


def test_write_json_replace_failure_preserves_existing_and_cleans_temp(
    tmp_path: Path, monkeypatch
) -> None:
    target = tmp_path / "out.json"
    target.write_bytes(b'{"old": true}\n')
    original = target.read_bytes()
    calls: list[tuple[Path, Path]] = []

    def failing_replace(src, dst):
        calls.append((Path(src), Path(dst)))
        raise OSError("replace failed")

    monkeypatch.setattr(export.os, "replace", failing_replace)
    with pytest.raises(OSError, match="replace failed"):
        write_json(target, {"new": True})

    assert target.read_bytes() == original
    assert len(calls) == 1
    src, dst = calls[0]
    assert dst == target
    assert src.parent == target.parent
    assert not src.exists()
    assert [path.name for path in tmp_path.iterdir()] == [target.name]


# --- write_status_files -----------------------------------------------------


def test_write_status_files_writes_status_and_run_files(
    tmp_path: Path, repo_config: NightlyConfig, run_factory, normalized_job_factory
) -> None:
    site = tmp_path / "site"
    health_by_window = {
        days: {
            "summary": {"npu_nightly": {"label": "Nightly Test (NPU)", "total_runs": days}},
            "daily": [
                {"date": "2026-12-24", "timezone": "Asia/Shanghai", "workflows": {}}
            ],
        }
        for days in repo_config.windows
    }
    matrix_by_window = {
        days: {
            "window_days": days,
            "columns": [date_str(day) for day in window_dates(END_DATE, days)],
            "rows": [],
        }
        for days in repo_config.windows
    }
    coverage = {"with_jobs": 2, "completed": 2, "failed_fetches": 0, "missing_logs": 0}
    warnings = [
        {
            "code": "PARTIAL_DATA",
            "message": "部分日志缺失",
            "source": "npu_nightly",
            "at": GEN_ISO,
        }
    ]
    run_a = run_factory(head_sha="a" * 40)
    run_b = run_factory(run_id=51104596976, head_sha="b" * 40)
    job_a = normalized_job_factory(tests_passed=30, tests_total=30)
    job_b = normalized_job_factory(
        run_id=51104596976, job_id=14000000003, tests_passed=29, tests_total=30
    )
    run_details = {
        run_a.run_id: run_detail_document(run_a, [job_a], GEN),
        run_b.run_id: run_detail_document(run_b, [job_b], GEN),
    }

    written = write_status_files(
        site,
        GEN,
        repo_config,
        health_by_window,
        matrix_by_window,
        run_details,
        coverage,
        warnings,
        True,
    )

    api_dir = site / "api" / "nightly-ci"
    expected_files = {
        api_dir / "status-days-7.json",
        api_dir / "status-days-14.json",
        api_dir / "runs" / "51104596975.json",
        api_dir / "runs" / "51104596976.json",
    }
    assert set(written) == expected_files
    assert {path for path in site.rglob("*") if path.is_file()} == expected_files

    expected_workflows = _workflows(repo_config)
    for days in (7, 14):
        status = json.loads(
            (api_dir / f"status-days-{days}.json").read_text(encoding="utf-8")
        )
        assert set(status) == STATUS_KEYS
        assert status["schema_version"] == "0.1"
        assert status["generated_at"] == GEN_ISO
        assert status["timezone"] == "Asia/Shanghai"
        assert status["source"] == EXPECTED_SOURCE
        assert status["degraded"] is True
        assert status["warnings"] == warnings
        assert status["days"] == days
        assert status["workflows"] == expected_workflows
        assert list(status["workflows"]) == [line.id for line in repo_config.lines]
        assert status["health"] == health_by_window[days]
        assert status["job_status_matrix"] == matrix_by_window[days]
        assert status["jobs_detail_coverage"] == coverage
        assert status["config"] == {
            "windows": [7, 14],
            "backfill_days": 14,
            "file_level_recent_days": 7,
            "log_max_workers": 3,
            "events": ["schedule"],
        }

    for run_id, doc in run_details.items():
        saved = json.loads(
            (api_dir / "runs" / f"{run_id}.json").read_text(encoding="utf-8")
        )
        assert saved == doc
        assert saved["run_id"] == run_id


def test_write_status_files_accepts_sequence_and_sorts_run_files(
    tmp_path: Path, repo_config: NightlyConfig, run_factory
) -> None:
    site = tmp_path / "site"
    health_by_window, matrix_by_window = _window_inputs(repo_config)
    doc_200 = run_detail_document(run_factory(run_id=200, head_sha="2" * 40), [], GEN)
    doc_100 = run_detail_document(run_factory(run_id=100, head_sha="1" * 40), [], GEN)

    written = write_status_files(
        str(site),
        GEN,
        repo_config,
        health_by_window,
        matrix_by_window,
        [doc_200, doc_100],
        {"with_jobs": 0},
        (),
        False,
    )

    api_dir = site / "api" / "nightly-ci"
    assert [path.name for path in written[:2]] == ["100.json", "200.json"]
    assert [path.name for path in written[2:]] == [
        "status-days-7.json",
        "status-days-14.json",
    ]
    assert json.loads((api_dir / "runs" / "100.json").read_text(encoding="utf-8")) == doc_100
    assert json.loads((api_dir / "runs" / "200.json").read_text(encoding="utf-8")) == doc_200
    assert {path for path in site.rglob("*") if path.is_file()} == set(written)
    for days in (7, 14):
        saved = json.loads(
            (api_dir / f"status-days-{days}.json").read_text(encoding="utf-8")
        )
        assert saved["days"] == days
        assert saved["warnings"] == []
        assert saved["degraded"] is False


@pytest.mark.parametrize(
    ("run_details", "error"),
    [
        pytest.param({1: {"run_id": 2}}, ValueError, id="mapping-key-mismatch"),
        pytest.param({1: {"schema_version": "0.1"}}, ValueError, id="mapping-missing-doc-run-id"),
        pytest.param({1: {"run_id": None}}, ValueError, id="mapping-null-doc-run-id"),
        pytest.param({True: {"run_id": 1}}, ValueError, id="mapping-bool-key"),
        pytest.param({1: ["not-a-doc"]}, TypeError, id="mapping-non-mapping-doc"),
        pytest.param([{"schema_version": "0.1"}], ValueError, id="sequence-missing-run-id"),
        pytest.param([{"run_id": 1}, {"run_id": 1}], ValueError, id="sequence-duplicate-run-id"),
        pytest.param([{"run_id": True}], ValueError, id="sequence-bool-run-id"),
    ],
)
def test_write_status_files_rejects_inconsistent_run_details_before_writing(
    tmp_path: Path, repo_config: NightlyConfig, run_details, error
) -> None:
    site = tmp_path / "site"
    health_by_window, matrix_by_window = _window_inputs(repo_config)
    with pytest.raises(error):
        write_status_files(
            site,
            GEN,
            repo_config,
            health_by_window,
            matrix_by_window,
            run_details,
            {"with_jobs": 0},
            (),
            False,
        )
    assert not site.exists()


def test_write_status_files_only_writes_configured_windows(
    tmp_path: Path, repo_config: NightlyConfig
) -> None:
    site = tmp_path / "site"
    config = replace(repo_config, windows=(7,))
    health_by_window, matrix_by_window = _window_inputs(repo_config)
    written = write_status_files(
        site,
        GEN,
        config,
        health_by_window,
        matrix_by_window,
        {},
        {"with_jobs": 0},
        (),
        False,
    )
    api_dir = site / "api" / "nightly-ci"
    assert written == [api_dir / "status-days-7.json"]
    assert (api_dir / "status-days-7.json").is_file()
    assert not (api_dir / "status-days-14.json").exists()
    saved = json.loads((api_dir / "status-days-7.json").read_text(encoding="utf-8"))
    assert saved["config"]["windows"] == [7]
    assert saved["health"] == health_by_window[7]
    assert saved["job_status_matrix"] == matrix_by_window[7]


@pytest.mark.parametrize("missing", ["health", "matrix"])
def test_write_status_files_rejects_missing_window_data_before_writing(
    tmp_path: Path, repo_config: NightlyConfig, missing
) -> None:
    site = tmp_path / "site"
    health_by_window, matrix_by_window = _window_inputs(repo_config)
    if missing == "health":
        del health_by_window[14]
    else:
        del matrix_by_window[14]
    with pytest.raises(KeyError, match="14"):
        write_status_files(
            site,
            GEN,
            repo_config,
            health_by_window,
            matrix_by_window,
            {},
            {"with_jobs": 0},
            (),
            False,
        )
    assert not site.exists()


def test_write_status_files_empty_run_details_and_clean_envelope(
    tmp_path: Path, repo_config: NightlyConfig
) -> None:
    site = tmp_path / "site"
    health_by_window, matrix_by_window = _window_inputs(repo_config)
    written = write_status_files(
        site,
        GEN,
        repo_config,
        health_by_window,
        matrix_by_window,
        {},
        {"with_jobs": 0},
        (),
        False,
    )
    api_dir = site / "api" / "nightly-ci"
    assert set(written) == {
        api_dir / "status-days-7.json",
        api_dir / "status-days-14.json",
    }
    assert not (api_dir / "runs").exists()
    for days in (7, 14):
        saved = json.loads(
            (api_dir / f"status-days-{days}.json").read_text(encoding="utf-8")
        )
        assert saved["days"] == days
        assert saved["warnings"] == []
        assert saved["degraded"] is False
        assert saved["workflows"] == _workflows(repo_config)
