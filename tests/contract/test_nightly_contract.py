"""Contract tests for published Nightly CI JSON documents (Task 11).

The fixture builds real status and run-detail documents through the Task 9
aggregation, Task 10 matrix, and Task 11 export pipeline, then validates the
files written under ``site/api/nightly-ci/`` against ``docs/design/
02-data-contracts.md`` section 1 and section 3.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from collector.common.timeutil import parse_utc, window_dates
from collector.nightly_ci.aggregate import build_health
from collector.nightly_ci.config import load_config
from collector.nightly_ci.export import (
    run_detail_document,
    workflow_meta,
    write_status_files,
)
from collector.nightly_ci.matrix import build_job_status_matrix
from collector.nightly_ci.models import FailedFile, TestFileResult

REPO_ROOT = Path(__file__).resolve().parents[2]
NOW = parse_utc("2026-12-25T00:00:00Z")
GENERATED_ISO = "2026-12-25T00:00:00Z"
END_DATE = date(2026, 12, 24)
UTC_Z_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

RUN_NPU_FAIL = 51104596975
RUN_NPU_PASS = 51104596976
RUN_IMAGE = 51104597000
RUN_NPU_PR = 51104597001
RUN_PULL_REQUEST = 51104597002
RUN_DISPATCH = 51104597003
SCHEDULE_RUN_IDS = [RUN_NPU_FAIL, RUN_NPU_PASS, RUN_IMAGE, RUN_NPU_PR]
EXCLUDED_RUN_IDS = {RUN_PULL_REQUEST, RUN_DISPATCH}
RUN_LINES = {
    RUN_NPU_FAIL: "npu_nightly",
    RUN_NPU_PASS: "npu_nightly",
    RUN_IMAGE: "npu_image",
    RUN_NPU_PR: "npu_nightly_pr",
}
RUN_HEADS = {
    RUN_NPU_FAIL: "c23de43b2f8a4c6d9e1a7b3c5d8e0f2a4b6c8d1e",
    RUN_NPU_PASS: "3eead4132ea0e801266bf644bbbb22f16eae4c2a",
    RUN_IMAGE: "c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3",
    RUN_NPU_PR: "d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4",
}
JOB_GATE = 2001
JOB_NPU_P0 = 2002
JOB_NPU_P1 = 2003
JOB_MULTI_NODE = 2004
JOB_CONFIG = 2100
JOB_NPU_PASS_P0 = 2101
JOB_BUILD = 3001
JOB_MERGE = 3002
JOB_NPU_PR_P0 = 3101
JOB_PR_RUN = 4001
JOB_DISPATCH_RUN = 4002
EXPECTED_JOB_IDS = {
    RUN_NPU_FAIL: [JOB_GATE, JOB_NPU_P0, JOB_NPU_P1, JOB_MULTI_NODE],
    RUN_NPU_PASS: [JOB_CONFIG, JOB_NPU_PASS_P0],
    RUN_IMAGE: [JOB_BUILD, JOB_MERGE],
    RUN_NPU_PR: [JOB_NPU_PR_P0],
}
EXPECTED_LOG_AVAILABLE = {
    JOB_GATE: False,
    JOB_NPU_P0: True,
    JOB_NPU_P1: True,
    JOB_MULTI_NODE: False,
    JOB_CONFIG: False,
    JOB_NPU_PASS_P0: True,
    JOB_BUILD: False,
    JOB_MERGE: False,
    JOB_NPU_PR_P0: True,
}
# The fixture jobs carry parse artifacts (never raw-log flags), so availability
# and parsed-ness agree: every job with structured findings is both available
# and parsed; jobs without findings are neither.
EXPECTED_LOG_PARSED = dict(EXPECTED_LOG_AVAILABLE)

LINE_IDS = {
    "npu_nightly",
    "npu_nightly_pr",
    "npu_image",
    "nv_pr",
    "nv_nightly",
    "nv_weekly",
}
STATUS_TOP_LEVEL_KEYS = {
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
VENDORS = {"npu", "nvidia"}
LINE_KINDS = {"test", "image_build"}
EXPECTED_EVENTS = {
    "scheduled": ["schedule"],
    "manual": ["workflow_dispatch"],
    "excluded": ["pull_request"],
}
LINE_SUMMARY_KEYS = {
    "label",
    "url",
    "kind",
    "total_runs",
    "passed",
    "failed",
    "other",
    "in_progress",
    "pass_rate",
    "latest",
    "streak",
    "slot_coverage",
}
SLOT_COVERAGE_KEYS = {
    "expected",
    "met",
    "missed",
    "pending",
    "missed_slots",
    "pending_slots",
}
SLOT_ENTRY_KEYS = {"scheduled_at", "local_date"}
LATEST_KEYS = {
    "run_id",
    "run_number",
    "status",
    "conclusion",
    "event",
    "created_at",
    "updated_at",
    "html_url",
    "head_sha",
    "display_title",
    "run_attempt",
}
RUN_RECORD_KEYS = {
    "run_id",
    "run_number",
    "status",
    "conclusion",
    "event",
    "run_attempt",
    "head_sha",
    "display_title",
    "created_at",
    "run_started_at",
    "updated_at",
    "html_url",
    "duration_minutes",
    "ongoing",
    "valid",
    "jobs",
}
JOB_RECORD_KEYS = {
    "id",
    "name",
    "suite",
    "partition",
    "case",
    "kind",
    "hardware",
    "status",
    "conclusion",
    "created_at",
    "started_at",
    "completed_at",
    "duration_minutes",
    "labels",
    "runner_name",
    "html_url",
    "tests_passed",
    "tests_total",
    "tests_source",
    "log_available",
    "log_parsed",
}
DAILY_ENTRY_KEYS = {"date", "timezone", "workflows"}
DAILY_BLOCK_KEYS = {
    "runs",
    "run_count",
    "ongoing",
    "has_ongoing",
    "jobs_passed",
    "jobs_failed",
    "jobs_skipped",
    "jobs_total",
    "tests_passed",
    "tests_total",
    "tests_known_jobs",
    "tests_unknown_jobs",
    "slot_coverage",
}
MATRIX_KEYS = {"window_days", "columns", "rows", "slot_coverage"}
MATRIX_ROW_KEYS = {
    "line_id",
    "suite",
    "case",
    "kind",
    "hardware",
    "conditional",
    "failure_count",
    "trailing_fail_streak",
    "persistent_failure",
    "cells",
}
MATRIX_CELL_KEYS = {
    "date",
    "state",
    "run_ids",
    "job_ids",
    "tests_passed",
    "tests_total",
}
MATRIX_STATES = {
    "pass",
    "fail",
    "skip",
    "missing",
    "not_scheduled",
    "conditional",
    "running",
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
JOB_KINDS = {
    "test",
    "perf",
    "accuracy",
    "multi-node",
    "gate",
    "build",
    "merge",
    "config",
    "other",
}
JOB_STATUSES = {"queued", "in_progress", "completed"}
CONCLUSIONS = {
    "success",
    "failure",
    "cancelled",
    "skipped",
    "neutral",
    "timed_out",
    "action_required",
}
HARDWARE = {"a3", "a5", "950", "cpu"}
EXPECTED_SOURCE = {
    "repo": "sgl-project/sglang",
    "commit": "",
    "collected_by": "collector-cli",
}
WARNING_MESSAGE = "job 2004: 日志获取失败，测试数未知"


def _job_url(run_id: int, job_id: int) -> str:
    return f"https://github.com/sgl-project/sglang/actions/runs/{run_id}/job/{job_id}"


def _job_window(start: str, minutes: int) -> tuple[datetime, datetime, datetime]:
    started = parse_utc(start)
    return started - timedelta(minutes=1), started, started + timedelta(minutes=minutes)


def _schedule_run(
    run_factory,
    *,
    run_id: int,
    line_id: str,
    created: str,
    started: str,
    updated: str,
    conclusion: str,
    head_sha: str,
    display_title: str,
    event: str = "schedule",
):
    return run_factory(
        run_id=run_id,
        line_id=line_id,
        run_number=run_id,
        event=event,
        status="completed",
        conclusion=conclusion,
        created_at=parse_utc(created),
        run_started_at=parse_utc(started),
        updated_at=parse_utc(updated),
        html_url=f"https://github.com/sgl-project/sglang/actions/runs/{run_id}",
        head_sha=head_sha,
        display_title=display_title,
        run_attempt=1,
    )


def _make_job(
    normalized_job_factory,
    *,
    job_id: int,
    run_id: int,
    line_id: str,
    raw_name: str,
    suite: str,
    kind: str,
    hardware: str | None,
    start: str,
    minutes: int,
    partition: int | None = None,
    case: str | None = None,
    conditional: bool = False,
    conclusion: str = "success",
    labels: tuple[str, ...] = ("self-hosted", "linux-aarch64-a3-2-"),
    runner_name: str = "linux-aarch64-a3-2-runner-01",
    tests_passed: int | None = None,
    tests_total: int | None = None,
    tests: tuple[TestFileResult, ...] = (),
    failed_files: tuple[FailedFile, ...] = (),
    parse_warnings: tuple[str, ...] = (),
):
    created_at, started_at, completed_at = _job_window(start, minutes)
    return normalized_job_factory(
        job_id=job_id,
        run_id=run_id,
        line_id=line_id,
        raw_name=raw_name,
        suite=suite,
        partition=partition,
        case=case,
        kind=kind,
        hardware=hardware,
        conditional=conditional,
        status="completed",
        conclusion=conclusion,
        created_at=created_at,
        started_at=started_at,
        completed_at=completed_at,
        duration_minutes=None,
        labels=labels,
        runner_name=runner_name,
        html_url=_job_url(run_id, job_id),
        tests_passed=tests_passed,
        tests_total=tests_total,
        tests=tests,
        failed_files=failed_files,
        parse_warnings=parse_warnings,
    )


@pytest.fixture
def contract_site(tmp_path, run_factory, normalized_job_factory) -> dict[str, Any]:
    """Build and publish a realistic 7/14-day contract snapshot."""
    config = load_config(REPO_ROOT / "config" / "nightly_ci.yml")
    site_dir = tmp_path / "site"

    run_npu_fail = _schedule_run(
        run_factory,
        run_id=RUN_NPU_FAIL,
        line_id="npu_nightly",
        created="2026-12-22T16:05:00Z",
        started="2026-12-22T16:06:00Z",
        updated="2026-12-23T04:21:19Z",
        conclusion="failure",
        head_sha=RUN_HEADS[RUN_NPU_FAIL],
        display_title="Nightly Test (NPU)",
    )
    run_npu_pass = _schedule_run(
        run_factory,
        run_id=RUN_NPU_PASS,
        line_id="npu_nightly",
        created="2026-12-23T16:05:00Z",
        started="2026-12-23T16:06:00Z",
        updated="2026-12-24T04:21:19Z",
        conclusion="success",
        head_sha=RUN_HEADS[RUN_NPU_PASS],
        display_title="Nightly Test (NPU)",
    )
    run_image = _schedule_run(
        run_factory,
        run_id=RUN_IMAGE,
        line_id="npu_image",
        created="2026-12-23T14:04:00Z",
        started="2026-12-23T14:05:00Z",
        updated="2026-12-23T14:35:00Z",
        conclusion="success",
        head_sha=RUN_HEADS[RUN_IMAGE],
        display_title="Release Docker Images Nightly (NPU)",
    )
    run_npu_pr = _schedule_run(
        run_factory,
        run_id=RUN_NPU_PR,
        line_id="npu_nightly_pr",
        created="2026-12-23T20:05:00Z",
        started="2026-12-23T20:06:00Z",
        updated="2026-12-24T01:11:00Z",
        conclusion="success",
        head_sha=RUN_HEADS[RUN_NPU_PR],
        display_title="Nightly PR Test (NPU)",
    )
    run_pull_request = _schedule_run(
        run_factory,
        run_id=RUN_PULL_REQUEST,
        line_id="npu_nightly",
        created="2026-12-23T09:19:06Z",
        started="2026-12-23T09:19:06Z",
        updated="2026-12-23T10:00:00Z",
        conclusion="failure",
        head_sha="9b1d2c3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c",
        display_title="Nightly Test (NPU)",
        event="pull_request",
    )
    run_dispatch = _schedule_run(
        run_factory,
        run_id=RUN_DISPATCH,
        line_id="npu_nightly",
        created="2026-12-23T10:00:00Z",
        started="2026-12-23T10:00:05Z",
        updated="2026-12-23T10:30:00Z",
        conclusion="success",
        head_sha="a6a6a6a6a6a6a6a6a6a6a6a6a6a6a6a6a6a6a6a6",
        display_title="Nightly Test (NPU)",
        event="workflow_dispatch",
    )

    job_gate = _make_job(
        normalized_job_factory,
        job_id=JOB_GATE,
        run_id=RUN_NPU_FAIL,
        line_id="npu_nightly",
        raw_name="pr-test-npu / pr-gate",
        suite="pr-gate",
        kind="gate",
        hardware=None,
        start="2026-12-22T16:06:06Z",
        minutes=1,
        labels=("ubuntu-latest",),
        runner_name="GitHub Actions 1",
    )
    job_npu_p0 = _make_job(
        normalized_job_factory,
        job_id=JOB_NPU_P0,
        run_id=RUN_NPU_FAIL,
        line_id="npu_nightly",
        raw_name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
        suite="nightly-test-1-npu-a3",
        partition=0,
        kind="test",
        hardware="a3",
        start="2026-12-22T16:07:10Z",
        minutes=98,
        tests_passed=30,
        tests_total=30,
        tests=(
            TestFileResult("test/registered/npu/test_ok_a.py", True, 120.0),
            TestFileResult("test/registered/npu/test_ok_b.py", True, 45.5),
        ),
    )
    job_npu_p1 = _make_job(
        normalized_job_factory,
        job_id=JOB_NPU_P1,
        run_id=RUN_NPU_FAIL,
        line_id="npu_nightly",
        raw_name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (1)",
        suite="nightly-test-1-npu-a3",
        partition=1,
        kind="test",
        hardware="a3",
        start="2026-12-22T16:07:12Z",
        minutes=103,
        conclusion="failure",
        tests_passed=29,
        tests_total=30,
        tests=(
            TestFileResult("test/registered/npu/test_ok_c.py", True, 60.0),
            TestFileResult("test/registered/npu/test_fail.py", False, 42.0),
        ),
        failed_files=(
            FailedFile("test/registered/npu/test_fail.py", 137, None),
            FailedFile("test/registered/npu/test_timeout.py", None, 1800),
        ),
        parse_warnings=("Test Summary 29/30 does not match TIMINGS 1/2",),
    )
    job_multi = _make_job(
        normalized_job_factory,
        job_id=JOB_MULTI_NODE,
        run_id=RUN_NPU_FAIL,
        line_id="npu_nightly",
        raw_name=(
            "multi-node-poc-accuracy-odd-day (deepseek_v4_flash_w8a8, 1, 1, 1, "
            "test/registered/npu/test_multi.py / case)"
        ),
        suite="multi-node-poc-accuracy-odd-day",
        case="deepseek_v4_flash_w8a8",
        kind="multi-node",
        hardware="a3",
        conditional=True,
        start="2026-12-22T16:07:20Z",
        minutes=120,
    )
    job_config = _make_job(
        normalized_job_factory,
        job_id=JOB_CONFIG,
        run_id=RUN_NPU_PASS,
        line_id="npu_nightly",
        raw_name="set-image-config",
        suite="set-image-config",
        kind="config",
        hardware=None,
        start="2026-12-23T16:06:06Z",
        minutes=1,
        labels=("ubuntu-latest",),
        runner_name="GitHub Actions 1",
    )
    job_npu_pass_p0 = _make_job(
        normalized_job_factory,
        job_id=JOB_NPU_PASS_P0,
        run_id=RUN_NPU_PASS,
        line_id="npu_nightly",
        raw_name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
        suite="nightly-test-1-npu-a3",
        partition=0,
        kind="test",
        hardware="a3",
        start="2026-12-23T16:07:10Z",
        minutes=98,
        tests_passed=30,
        tests_total=30,
        tests=(
            TestFileResult("test/registered/npu/test_ok_a.py", True, 120.0),
            TestFileResult("test/registered/npu/test_ok_b.py", True, 45.5),
        ),
    )
    job_build = _make_job(
        normalized_job_factory,
        job_id=JOB_BUILD,
        run_id=RUN_IMAGE,
        line_id="npu_image",
        raw_name="release-docker / build amd64-a3",
        suite="build amd64-a3",
        kind="build",
        hardware="a3",
        start="2026-12-23T14:06:00Z",
        minutes=20,
    )
    job_merge = _make_job(
        normalized_job_factory,
        job_id=JOB_MERGE,
        run_id=RUN_IMAGE,
        line_id="npu_image",
        raw_name="release-docker / merge multi-arch manifest",
        suite="merge multi-arch manifest",
        kind="merge",
        hardware=None,
        start="2026-12-23T14:27:00Z",
        minutes=5,
    )
    job_npu_pr_p0 = _make_job(
        normalized_job_factory,
        job_id=JOB_NPU_PR_P0,
        run_id=RUN_NPU_PR,
        line_id="npu_nightly_pr",
        raw_name="nightly-pr-test-npu / nightly-test-1-npu-a3 (0)",
        suite="nightly-test-1-npu-a3",
        partition=0,
        kind="test",
        hardware="a3",
        start="2026-12-23T20:06:10Z",
        minutes=25,
        tests_passed=25,
        tests_total=25,
    )
    job_pr_run = _make_job(
        normalized_job_factory,
        job_id=JOB_PR_RUN,
        run_id=RUN_PULL_REQUEST,
        line_id="npu_nightly",
        raw_name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
        suite="nightly-test-1-npu-a3",
        partition=0,
        kind="test",
        hardware="a3",
        start="2026-12-23T09:20:00Z",
        minutes=40,
        conclusion="failure",
        tests_passed=10,
        tests_total=10,
    )
    job_dispatch_run = _make_job(
        normalized_job_factory,
        job_id=JOB_DISPATCH_RUN,
        run_id=RUN_DISPATCH,
        line_id="npu_nightly",
        raw_name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
        suite="nightly-test-1-npu-a3",
        partition=0,
        kind="test",
        hardware="a3",
        start="2026-12-23T10:00:10Z",
        minutes=30,
        tests_passed=10,
        tests_total=10,
    )

    runs_by_line = {
        "npu_nightly": [
            run_npu_fail,
            run_npu_pass,
            run_pull_request,
            run_dispatch,
        ],
        "npu_nightly_pr": [run_npu_pr],
        "npu_image": [run_image],
        "nv_pr": [],
        "nv_nightly": [],
        "nv_weekly": [],
    }
    jobs_by_run = {
        RUN_NPU_FAIL: [job_gate, job_npu_p0, job_npu_p1, job_multi],
        RUN_NPU_PASS: [job_config, job_npu_pass_p0],
        RUN_IMAGE: [job_build, job_merge],
        RUN_NPU_PR: [job_npu_pr_p0],
        RUN_PULL_REQUEST: [job_pr_run],
        RUN_DISPATCH: [job_dispatch_run],
    }
    schedule_runs = [run_npu_fail, run_npu_pass, run_image, run_npu_pr]

    dates_by_window = {
        days: window_dates(END_DATE, days) for days in config.windows
    }
    health_by_window = {
        days: build_health(
            config.lines,
            runs_by_line,
            jobs_by_run,
            dates,
            NOW,
            config.timezone,
        )
        for days, dates in dates_by_window.items()
    }
    matrix_by_window = {
        days: build_job_status_matrix(
            config.lines,
            runs_by_line,
            jobs_by_run,
            dates,
            NOW,
            config.timezone,
        )
        for days, dates in dates_by_window.items()
    }
    run_details = {
        run.run_id: run_detail_document(run, jobs_by_run[run.run_id], NOW)
        for run in schedule_runs
    }
    coverage = {
        "with_jobs": 4,
        "completed": 4,
        "failed_fetches": 1,
        "missing_logs": 1,
    }
    warnings = [
        {
            "code": "LOG_FETCH_FAILED",
            "message": WARNING_MESSAGE,
            "source": "npu_nightly",
            "at": GENERATED_ISO,
        }
    ]
    degraded = True

    write_status_files(
        site_dir,
        NOW,
        config,
        health_by_window,
        matrix_by_window,
        run_details,
        coverage,
        warnings,
        degraded,
    )
    return {
        "site_dir": site_dir,
        "config": config,
        "dates_by_window": dates_by_window,
        "health_by_window": health_by_window,
        "matrix_by_window": matrix_by_window,
        "run_details": run_details,
        "coverage": coverage,
        "warnings": warnings,
        "degraded": degraded,
    }


def _api_dir(site: dict[str, Any]) -> Path:
    return site["site_dir"] / "api" / "nightly-ci"


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _assert_slot_coverage(coverage: dict[str, Any]) -> None:
    assert set(coverage) == SLOT_COVERAGE_KEYS
    for field in ("expected", "met", "missed", "pending"):
        value = coverage[field]
        assert isinstance(value, int) and not isinstance(value, bool)
        assert value >= 0
    assert coverage["expected"] == (
        coverage["met"] + coverage["missed"] + coverage["pending"]
    )
    assert coverage["missed"] == len(coverage["missed_slots"])
    assert coverage["pending"] == len(coverage["pending_slots"])
    for key in ("missed_slots", "pending_slots"):
        slots = coverage[key]
        assert isinstance(slots, list)
        for slot in slots:
            assert set(slot) == SLOT_ENTRY_KEYS
            assert UTC_Z_RE.match(slot["scheduled_at"])
            assert DATE_RE.match(slot["local_date"])
        assert [slot["scheduled_at"] for slot in slots] == sorted(
            slot["scheduled_at"] for slot in slots
        )


def _status(site: dict[str, Any], days: int) -> dict[str, Any]:
    return _load(_api_dir(site) / f"status-days-{days}.json")


def _target_job(doc: dict[str, Any], job_id: int) -> dict[str, Any]:
    matches = [job for job in doc["jobs"] if job["id"] == job_id]
    assert len(matches) == 1, f"expected one job with id {job_id}"
    return matches[0]


def test_status_document_has_contract_envelope_and_top_level_keys(
    contract_site: dict[str, Any],
) -> None:
    for days in (7, 14):
        status = _status(contract_site, days)
        assert set(status) == STATUS_TOP_LEVEL_KEYS
        assert status["schema_version"] == "0.1"
        assert status["generated_at"] == GENERATED_ISO
        assert UTC_Z_RE.match(status["generated_at"])
        assert status["timezone"] == "Asia/Shanghai"
        assert status["source"] == EXPECTED_SOURCE
        assert status["degraded"] is True
        assert status["warnings"] == contract_site["warnings"]
        assert isinstance(status["warnings"], list)
        for warning in status["warnings"]:
            assert set(warning) == {"code", "message", "source", "at"}
            assert isinstance(warning["code"], str) and warning["code"]
            assert isinstance(warning["message"], str) and warning["message"]
            assert isinstance(warning["source"], str) and warning["source"]
            assert UTC_Z_RE.match(warning["at"])
        assert status["days"] == days
        assert status["jobs_detail_coverage"] == contract_site["coverage"]
        assert status["config"] == {
            "windows": [7, 14],
            "backfill_days": 14,
            "file_level_recent_days": 7,
            "log_max_workers": 3,
            "events": ["schedule"],
        }
        assert set(status["config"]) == STATUS_CONFIG_KEYS
        assert status["job_status_matrix"]["window_days"] == days
        assert len(status["health"]["daily"]) == days
        assert json.loads(json.dumps(status, ensure_ascii=False)) == status


def test_workflow_meta_matches_contract_for_all_lines(
    contract_site: dict[str, Any],
) -> None:
    config = contract_site["config"]
    for days in (7, 14):
        workflows = _status(contract_site, days)["workflows"]
        assert list(workflows) == [line.id for line in config.lines]
        assert set(workflows) == LINE_IDS
        for line in config.lines:
            meta = workflows[line.id]
            assert set(meta) == WORKFLOW_META_KEYS
            assert meta["label"] == line.label
            assert meta["vendor"] in VENDORS
            assert meta["vendor"] == line.vendor
            assert meta["kind"] in LINE_KINDS
            assert meta["kind"] == line.kind
            assert meta["repo"] == "sgl-project/sglang"
            assert meta["workflow_file"] == (
                f".github/workflows/{line.workflow_file}"
            )
            assert meta["html_url"] == (
                "https://github.com/sgl-project/sglang/actions/workflows/"
                f"{line.workflow_file}"
            )
            assert isinstance(meta["expected_slots"], list)
            assert meta["expected_slots"]
            for slot in meta["expected_slots"]:
                assert set(slot) == {"cron", "tz", "grace_minutes"}
                assert isinstance(slot["cron"], str) and slot["cron"]
                assert isinstance(slot["tz"], str) and slot["tz"]
                assert isinstance(slot["grace_minutes"], int)
                assert not isinstance(slot["grace_minutes"], bool)
                assert slot["grace_minutes"] > 0
            assert meta["expected_slots"] == [
                {
                    "cron": slot.cron,
                    "tz": slot.tz,
                    "grace_minutes": slot.grace_minutes,
                }
                for slot in line.expected_slots
            ]
            assert meta["job_expectations"] == {
                "mode": "observed_only",
                "conditional_jobs": list(line.conditional_jobs),
            }
            assert meta["events"] == EXPECTED_EVENTS
            assert meta["expected"] is True
            assert meta["enabled"] is True
            assert meta == workflow_meta(line, config)
            assert json.loads(json.dumps(meta)) == meta

    assert workflows["npu_image"]["kind"] == "image_build"
    assert workflows["npu_nightly"]["kind"] == "test"
    assert workflows["npu_nightly"]["vendor"] == "npu"
    assert workflows["nv_nightly"]["vendor"] == "nvidia"
    assert workflows["npu_nightly"]["job_expectations"]["conditional_jobs"] == [
        "multi-node-poc-accuracy-odd-day",
        "multi-node-poc-accuracy-even-day",
    ]


def test_health_and_daily_match_contract(contract_site: dict[str, Any]) -> None:
    status = _status(contract_site, 7)
    health = status["health"]
    assert set(health) == {"summary", "daily"}
    summary = health["summary"]
    assert set(summary) == LINE_IDS

    for line_id, line_summary in summary.items():
        assert set(line_summary) == LINE_SUMMARY_KEYS
        assert line_summary["label"] == contract_site["config"].line(line_id).label
        assert isinstance(line_summary["url"], str)
        assert line_summary["url"].startswith(
            "https://github.com/sgl-project/sglang/actions/workflows/"
        )
        assert line_summary["kind"] in LINE_KINDS
        for field in ("total_runs", "passed", "failed", "other", "in_progress"):
            assert isinstance(line_summary[field], int)
            assert not isinstance(line_summary[field], bool)
            assert line_summary[field] >= 0
        assert line_summary["total_runs"] == (
            line_summary["passed"]
            + line_summary["failed"]
            + line_summary["other"]
            + line_summary["in_progress"]
        )
        assert line_summary["pass_rate"] is None or isinstance(
            line_summary["pass_rate"], (int, float)
        )
        streak = line_summary["streak"]
        assert set(streak) == {"type", "count"}
        assert streak["type"] in {"pass", "fail", "none"}
        assert isinstance(streak["count"], int) and streak["count"] >= 0
        _assert_slot_coverage(line_summary["slot_coverage"])
        if line_summary["latest"] is not None:
            latest = line_summary["latest"]
            assert set(latest) == LATEST_KEYS
            assert "headline_sha" not in latest
            assert latest["head_sha"] is not None
            assert latest["run_id"] not in EXCLUDED_RUN_IDS
            assert UTC_Z_RE.match(latest["created_at"])
            assert UTC_Z_RE.match(latest["updated_at"])
        else:
            assert line_summary["pass_rate"] is None

    npu = summary["npu_nightly"]
    assert (
        npu["total_runs"],
        npu["passed"],
        npu["failed"],
        npu["other"],
        npu["in_progress"],
    ) == (2, 1, 1, 0, 0)
    assert npu["pass_rate"] == 50.0
    assert npu["latest"]["run_id"] == RUN_NPU_PASS
    assert npu["latest"]["head_sha"] == RUN_HEADS[RUN_NPU_PASS]
    assert npu["streak"] == {"type": "pass", "count": 1}

    image = summary["npu_image"]
    assert image["kind"] == "image_build"
    assert (image["total_runs"], image["passed"], image["failed"]) == (1, 1, 0)
    assert image["pass_rate"] == 100.0
    assert image["latest"]["run_id"] == RUN_IMAGE

    npu_pr = summary["npu_nightly_pr"]
    assert (npu_pr["total_runs"], npu_pr["passed"], npu_pr["failed"]) == (1, 1, 0)
    assert npu_pr["latest"]["run_id"] == RUN_NPU_PR

    for line_id in ("nv_pr", "nv_nightly", "nv_weekly"):
        nv = summary[line_id]
        assert nv["total_runs"] == 0
        assert nv["pass_rate"] is None
        assert nv["latest"] is None
        assert nv["streak"] == {"type": "none", "count": 0}

    # Slot coverage (7d: 2026-12-18..2026-12-24; now 2026-12-25T00:00:00Z).
    npu_cov = npu["slot_coverage"]
    assert (
        npu_cov["expected"],
        npu_cov["met"],
        npu_cov["missed"],
        npu_cov["pending"],
    ) == (7, 2, 5, 0)
    assert npu_cov["missed_slots"] == [
        {"scheduled_at": "2026-12-17T16:00:00Z", "local_date": "2026-12-18"},
        {"scheduled_at": "2026-12-18T16:00:00Z", "local_date": "2026-12-19"},
        {"scheduled_at": "2026-12-19T16:00:00Z", "local_date": "2026-12-20"},
        {"scheduled_at": "2026-12-20T16:00:00Z", "local_date": "2026-12-21"},
        {"scheduled_at": "2026-12-21T16:00:00Z", "local_date": "2026-12-22"},
    ]
    assert npu_cov["pending_slots"] == []

    pr_cov = npu_pr["slot_coverage"]
    assert (
        pr_cov["expected"],
        pr_cov["met"],
        pr_cov["missed"],
        pr_cov["pending"],
    ) == (14, 1, 13, 0)
    assert {"scheduled_at": "2026-12-23T20:00:00Z", "local_date": "2026-12-24"} not in pr_cov["missed_slots"]

    image_cov = image["slot_coverage"]
    assert (
        image_cov["expected"],
        image_cov["met"],
        image_cov["missed"],
        image_cov["pending"],
    ) == (7, 1, 6, 0)
    assert (summary["nv_pr"]["slot_coverage"]["expected"], summary["nv_pr"]["slot_coverage"]["missed"]) == (14, 14)
    assert (summary["nv_nightly"]["slot_coverage"]["expected"], summary["nv_nightly"]["slot_coverage"]["missed"]) == (3, 3)
    assert (summary["nv_weekly"]["slot_coverage"]["expected"], summary["nv_weekly"]["slot_coverage"]["missed"]) == (1, 1)

    status14 = _status(contract_site, 14)
    summary14 = status14["health"]["summary"]
    assert (
        summary14["npu_nightly"]["slot_coverage"]["expected"],
        summary14["npu_nightly"]["slot_coverage"]["met"],
        summary14["npu_nightly"]["slot_coverage"]["missed"],
    ) == (14, 2, 12)
    assert summary14["npu_nightly"]["slot_coverage"]["missed_slots"][0] == {
        "scheduled_at": "2026-12-10T16:00:00Z",
        "local_date": "2026-12-11",
    }
    assert (
        summary14["npu_nightly_pr"]["slot_coverage"]["expected"],
        summary14["npu_nightly_pr"]["slot_coverage"]["met"],
        summary14["npu_nightly_pr"]["slot_coverage"]["missed"],
    ) == (28, 1, 27)
    assert (summary14["npu_image"]["slot_coverage"]["expected"], summary14["npu_image"]["slot_coverage"]["missed"]) == (14, 13)
    assert (summary14["nv_pr"]["slot_coverage"]["expected"], summary14["nv_pr"]["slot_coverage"]["missed"]) == (28, 28)
    assert (summary14["nv_nightly"]["slot_coverage"]["expected"], summary14["nv_nightly"]["slot_coverage"]["missed"]) == (7, 7)
    assert (summary14["nv_weekly"]["slot_coverage"]["expected"], summary14["nv_weekly"]["slot_coverage"]["missed"]) == (2, 2)

    expected_dates = [day.isoformat() for day in contract_site["dates_by_window"][7]]
    assert [entry["date"] for entry in health["daily"]] == expected_dates
    blocks: dict[tuple[str, str], dict[str, Any]] = {}
    for entry in health["daily"]:
        assert set(entry) == DAILY_ENTRY_KEYS
        assert entry["timezone"] == "Asia/Shanghai"
        assert set(entry["workflows"]) == LINE_IDS
        for line_id, block in entry["workflows"].items():
            assert set(block) == DAILY_BLOCK_KEYS
            _assert_slot_coverage(block["slot_coverage"])
            blocks[(entry["date"], line_id)] = block
            for run in block["runs"]:
                assert set(run) == RUN_RECORD_KEYS
                assert "headline_sha" not in run
                assert run["event"] == "schedule"
                assert run["run_id"] in SCHEDULE_RUN_IDS
                assert run["run_id"] not in EXCLUDED_RUN_IDS
                assert run["valid"] is True
                assert UTC_Z_RE.match(run["created_at"])
                assert UTC_Z_RE.match(run["run_started_at"])
                assert UTC_Z_RE.match(run["updated_at"])
                for job in run["jobs"]:
                    assert set(job) == JOB_RECORD_KEYS
                    assert job["kind"] in JOB_KINDS
                    assert job["status"] in JOB_STATUSES
                    assert (
                        job["conclusion"] is None
                        or job["conclusion"] in CONCLUSIONS
                    )
                    assert (
                        job["hardware"] is None
                        or job["hardware"] in HARDWARE
                    )
                    assert job["tests_source"] in {"test_summary", None}
                    assert isinstance(job["log_available"], bool)
                    assert isinstance(job["log_parsed"], bool)
                    assert job["log_parsed"] is EXPECTED_LOG_PARSED[job["id"]]
                    assert isinstance(job["labels"], list)
                    if job["tests_passed"] is None or job["tests_total"] is None:
                        assert job["tests_passed"] is None
                        assert job["tests_total"] is None
                    else:
                        assert isinstance(job["tests_passed"], int)
                        assert isinstance(job["tests_total"], int)

    dec23 = blocks[("2026-12-23", "npu_nightly")]
    assert dec23["run_count"] == 1
    assert dec23["ongoing"] is False
    assert dec23["has_ongoing"] is False
    assert (
        dec23["jobs_passed"],
        dec23["jobs_failed"],
        dec23["jobs_skipped"],
        dec23["jobs_total"],
    ) == (3, 1, 0, 4)
    assert (
        dec23["tests_passed"],
        dec23["tests_total"],
        dec23["tests_known_jobs"],
        dec23["tests_unknown_jobs"],
    ) == (59, 60, 2, 1)
    assert [run["run_id"] for run in dec23["runs"]] == [RUN_NPU_FAIL]
    assert dec23["runs"][0]["head_sha"] == RUN_HEADS[RUN_NPU_FAIL]

    assert dec23["slot_coverage"] == {
        "expected": 1,
        "met": 1,
        "missed": 0,
        "pending": 0,
        "missed_slots": [],
        "pending_slots": [],
    }
    assert blocks[("2026-12-22", "npu_nightly")]["slot_coverage"] == {
        "expected": 1,
        "met": 0,
        "missed": 1,
        "pending": 0,
        "missed_slots": [
            {"scheduled_at": "2026-12-21T16:00:00Z", "local_date": "2026-12-22"}
        ],
        "pending_slots": [],
    }
    assert blocks[("2026-12-24", "npu_nightly_pr")]["slot_coverage"] == {
        "expected": 2,
        "met": 1,
        "missed": 1,
        "pending": 0,
        "missed_slots": [
            {"scheduled_at": "2026-12-24T08:00:00Z", "local_date": "2026-12-24"}
        ],
        "pending_slots": [],
    }
    assert blocks[("2026-12-23", "npu_nightly_pr")]["slot_coverage"]["missed"] == 2
    assert blocks[("2026-12-24", "npu_image")]["slot_coverage"] == {
        "expected": 1,
        "met": 0,
        "missed": 1,
        "pending": 0,
        "missed_slots": [
            {"scheduled_at": "2026-12-24T14:00:00Z", "local_date": "2026-12-24"}
        ],
        "pending_slots": [],
    }

    dec24 = blocks[("2026-12-24", "npu_nightly")]
    assert dec24["run_count"] == 1
    assert dec24["slot_coverage"]["met"] == 1
    assert (
        dec24["jobs_passed"],
        dec24["jobs_failed"],
        dec24["jobs_skipped"],
        dec24["jobs_total"],
    ) == (2, 0, 0, 2)
    assert (
        dec24["tests_passed"],
        dec24["tests_total"],
        dec24["tests_known_jobs"],
        dec24["tests_unknown_jobs"],
    ) == (30, 30, 1, 0)
    assert [run["run_id"] for run in dec24["runs"]] == [RUN_NPU_PASS]
    assert dec24["runs"][0]["head_sha"] == RUN_HEADS[RUN_NPU_PASS]

    image23 = blocks[("2026-12-23", "npu_image")]
    assert image23["run_count"] == 1
    assert (image23["jobs_passed"], image23["jobs_failed"]) == (2, 0)
    for field in (
        "tests_passed",
        "tests_total",
        "tests_known_jobs",
        "tests_unknown_jobs",
    ):
        assert image23[field] is None
    for entry in health["daily"]:
        image_block = entry["workflows"]["npu_image"]
        for field in (
            "tests_passed",
            "tests_total",
            "tests_known_jobs",
            "tests_unknown_jobs",
        ):
            assert image_block[field] is None
        for run in image_block["runs"]:
            for job in run["jobs"]:
                assert job["tests_passed"] is None
                assert job["tests_total"] is None
                assert job["tests_source"] is None

    all_run_ids = {
        run["run_id"]
        for entry in health["daily"]
        for block in entry["workflows"].values()
        for run in block["runs"]
    }
    assert all_run_ids == set(SCHEDULE_RUN_IDS)
    assert all_run_ids.isdisjoint(EXCLUDED_RUN_IDS)


def test_job_status_matrix_matches_contract(contract_site: dict[str, Any]) -> None:
    expected_suite_row = ("npu_nightly", "nightly-test-1-npu-a3", None)
    expected_multi_row = (
        "npu_nightly",
        "multi-node-poc-accuracy-odd-day",
        "deepseek_v4_flash_w8a8",
    )
    expected_build_row = ("npu_image", "build amd64-a3", None)
    expected_merge_row = ("npu_image", "merge multi-arch manifest", None)
    expected_pr_row = ("npu_nightly_pr", "nightly-test-1-npu-a3", None)

    for days in (7, 14):
        status = _status(contract_site, days)
        matrix = status["job_status_matrix"]
        assert set(matrix) == MATRIX_KEYS
        assert matrix["window_days"] == days
        columns = [day.isoformat() for day in contract_site["dates_by_window"][days]]
        assert matrix["columns"] == columns
        assert len(matrix["rows"]) == 5

        for row in matrix["rows"]:
            assert set(row) == MATRIX_ROW_KEYS
            assert row["line_id"] in LINE_IDS
            assert isinstance(row["suite"], str) and row["suite"]
            assert row["case"] is None or isinstance(row["case"], str)
            assert row["kind"] in JOB_KINDS
            assert row["hardware"] is None or row["hardware"] in HARDWARE
            assert isinstance(row["conditional"], bool)
            for field in ("failure_count", "trailing_fail_streak"):
                value = row[field]
                assert isinstance(value, int) and not isinstance(value, bool)
                assert value >= 0
            assert isinstance(row["persistent_failure"], bool)
            assert row["persistent_failure"] is (
                row["failure_count"] >= 3 or row["trailing_fail_streak"] >= 2
            )
            assert row["failure_count"] == sum(
                1 for cell in row["cells"] if cell["state"] == "fail"
            )
            assert len(row["cells"]) == days
            assert [cell["date"] for cell in row["cells"]] == columns
            for cell in row["cells"]:
                assert set(cell) == MATRIX_CELL_KEYS
                assert cell["state"] in MATRIX_STATES
                assert isinstance(cell["run_ids"], list)
                assert isinstance(cell["job_ids"], list)
                assert all(run_id in SCHEDULE_RUN_IDS for run_id in cell["run_ids"])
                assert all(
                    isinstance(job_id, int) for job_id in cell["job_ids"]
                )
                assert (cell["tests_passed"] is None) == (
                    cell["tests_total"] is None
                )
                if cell["state"] in {
                    "not_scheduled",
                    "missing",
                    "conditional",
                }:
                    assert cell["job_ids"] == []
                    assert cell["tests_passed"] is None
                    assert cell["tests_total"] is None
                if cell["state"] == "not_scheduled":
                    assert cell["run_ids"] == []
                if row["line_id"] == "npu_image":
                    assert cell["tests_passed"] is None
                    assert cell["tests_total"] is None

        assert set(matrix["slot_coverage"]) == LINE_IDS
        for line_id, coverage in matrix["slot_coverage"].items():
            _assert_slot_coverage(coverage)
            assert coverage == status["health"]["summary"][line_id]["slot_coverage"]

        rows = {
            (row["line_id"], row["suite"], row["case"]): row
            for row in matrix["rows"]
        }
        assert set(rows) == {
            expected_suite_row,
            expected_multi_row,
            expected_build_row,
            expected_merge_row,
            expected_pr_row,
        }

        suite_cells = {
            cell["date"]: cell for cell in rows[expected_suite_row]["cells"]
        }
        assert suite_cells["2026-12-23"] == {
            "date": "2026-12-23",
            "state": "fail",
            "run_ids": [RUN_NPU_FAIL],
            "job_ids": [JOB_NPU_P0, JOB_NPU_P1],
            "tests_passed": 59,
            "tests_total": 60,
        }
        assert suite_cells["2026-12-24"] == {
            "date": "2026-12-24",
            "state": "pass",
            "run_ids": [RUN_NPU_PASS],
            "job_ids": [JOB_NPU_PASS_P0],
            "tests_passed": 30,
            "tests_total": 30,
        }
        first_date = columns[0]
        assert suite_cells[first_date]["state"] == "not_scheduled"
        assert suite_cells[first_date]["run_ids"] == []
        assert suite_cells[first_date]["job_ids"] == []
        suite_row = rows[expected_suite_row]
        assert (suite_row["failure_count"], suite_row["trailing_fail_streak"], suite_row["persistent_failure"]) == (1, 0, False)
        multi = rows[expected_multi_row]
        assert (multi["failure_count"], multi["trailing_fail_streak"], multi["persistent_failure"]) == (0, 0, False)
        for key in (expected_build_row, expected_merge_row, expected_pr_row):
            row = rows[key]
            assert (row["failure_count"], row["trailing_fail_streak"], row["persistent_failure"]) == (0, 0, False)

        multi_row = rows[expected_multi_row]
        assert multi_row["conditional"] is True
        multi_cells = {cell["date"]: cell for cell in multi_row["cells"]}
        assert multi_cells["2026-12-23"] == {
            "date": "2026-12-23",
            "state": "pass",
            "run_ids": [RUN_NPU_FAIL],
            "job_ids": [JOB_MULTI_NODE],
            "tests_passed": None,
            "tests_total": None,
        }
        assert multi_cells["2026-12-24"] == {
            "date": "2026-12-24",
            "state": "conditional",
            "run_ids": [RUN_NPU_PASS],
            "job_ids": [],
            "tests_passed": None,
            "tests_total": None,
        }

        build_cells = {
            cell["date"]: cell for cell in rows[expected_build_row]["cells"]
        }
        assert build_cells["2026-12-23"] == {
            "date": "2026-12-23",
            "state": "pass",
            "run_ids": [RUN_IMAGE],
            "job_ids": [JOB_BUILD],
            "tests_passed": None,
            "tests_total": None,
        }
        assert build_cells["2026-12-24"] == {
            "date": "2026-12-24",
            "state": "missing",
            "run_ids": [],
            "job_ids": [],
            "tests_passed": None,
            "tests_total": None,
        }
        assert build_cells[first_date]["state"] == "not_scheduled"

        merge_cells = {
            cell["date"]: cell for cell in rows[expected_merge_row]["cells"]
        }
        assert merge_cells["2026-12-23"]["state"] == "pass"
        assert merge_cells["2026-12-23"]["job_ids"] == [JOB_MERGE]
        assert merge_cells["2026-12-24"]["state"] == "missing"

        pr_cells = {cell["date"]: cell for cell in rows[expected_pr_row]["cells"]}
        assert pr_cells["2026-12-23"] == {
            "date": "2026-12-23",
            "state": "not_scheduled",
            "run_ids": [],
            "job_ids": [],
            "tests_passed": None,
            "tests_total": None,
        }
        assert pr_cells["2026-12-24"] == {
            "date": "2026-12-24",
            "state": "pass",
            "run_ids": [RUN_NPU_PR],
            "job_ids": [JOB_NPU_PR_P0],
            "tests_passed": 25,
            "tests_total": 25,
        }
        assert pr_cells[first_date]["state"] == "not_scheduled"


def test_run_detail_files_match_contract(contract_site: dict[str, Any]) -> None:
    api_dir = _api_dir(contract_site)
    run_files = sorted((api_dir / "runs").glob("*.json"))
    assert {path.stem for path in run_files} == {
        str(run_id) for run_id in SCHEDULE_RUN_IDS
    }
    assert {path.stem for path in run_files}.isdisjoint(
        {str(run_id) for run_id in EXCLUDED_RUN_IDS}
    )

    for run_id in SCHEDULE_RUN_IDS:
        doc = _load(api_dir / "runs" / f"{run_id}.json")
        assert set(doc) == RUN_DETAIL_KEYS
        assert doc["schema_version"] == "0.1"
        assert doc["generated_at"] == GENERATED_ISO
        assert doc["run_id"] == run_id
        assert doc["run_attempt"] == 1
        assert doc["workflow_id"] == RUN_LINES[run_id]
        assert doc["head_sha"] == RUN_HEADS[run_id]
        assert "headline_sha" not in doc
        assert doc["warnings"] == []
        assert [job["id"] for job in doc["jobs"]] == EXPECTED_JOB_IDS[run_id]

        for job in doc["jobs"]:
            assert set(job) == JOB_DETAIL_KEYS
            assert job["id"] in EXPECTED_LOG_AVAILABLE
            assert job["run_id"] == run_id
            assert job["line_id"] == doc["workflow_id"]
            assert job["name"] is None or isinstance(job["name"], str)
            assert isinstance(job["suite"], str) and job["suite"]
            assert job["partition"] is None or isinstance(job["partition"], int)
            assert job["case"] is None or isinstance(job["case"], str)
            assert job["kind"] in JOB_KINDS
            assert job["hardware"] is None or job["hardware"] in HARDWARE
            assert isinstance(job["conditional"], bool)
            assert job["status"] in JOB_STATUSES
            assert job["conclusion"] is None or job["conclusion"] in CONCLUSIONS
            for field in ("created_at", "started_at", "completed_at"):
                assert job[field] is not None
                assert UTC_Z_RE.match(job[field])
            assert isinstance(job["duration_minutes"], (int, float))
            assert not isinstance(job["duration_minutes"], bool)
            assert job["duration_minutes"] > 0
            assert isinstance(job["labels"], list)
            assert all(isinstance(label, str) for label in job["labels"])
            assert job["runner_name"] is None or isinstance(job["runner_name"], str)
            assert job["html_url"] is None or isinstance(job["html_url"], str)
            assert job["html_url"] == _job_url(run_id, job["id"])
            assert job["log_url"] is None
            assert job["tests_source"] in {"timings", None}
            assert isinstance(job["failed_files"], list)
            for failed in job["failed_files"]:
                assert set(failed) == {"file", "exit_code", "timeout_seconds"}
                assert isinstance(failed["file"], str) and failed["file"]
                assert failed["exit_code"] is None or isinstance(
                    failed["exit_code"], int
                )
                assert failed["timeout_seconds"] is None or isinstance(
                    failed["timeout_seconds"], int
                )
            assert isinstance(job["parse_warnings"], list)
            assert all(isinstance(w, str) for w in job["parse_warnings"])
            assert isinstance(job["log_available"], bool)
            assert isinstance(job["log_parsed"], bool)

            counts_known = (
                job["tests_passed"] is not None and job["tests_total"] is not None
            )
            assert (job["tests_passed"] is None) == (job["tests_total"] is None)
            if job["tests_summary"] is not None:
                summary = job["tests_summary"]
                assert set(summary) == {"passed", "total", "raw"}
                assert isinstance(summary["passed"], int)
                assert isinstance(summary["total"], int)
                assert summary["raw"] is None
                assert counts_known
                assert job["tests_passed"] == summary["passed"]
                assert job["tests_total"] == summary["total"]

            if job["tests"] is None:
                assert job["tests_source"] is None
                assert job["tests_summary"] is None
                assert job["tests_passed"] is None
                assert job["tests_total"] is None
            else:
                assert isinstance(job["tests"], list)
                for test in job["tests"]:
                    assert set(test) == {"file", "passed", "elapsed"}
                    assert isinstance(test["file"], str) and test["file"]
                    assert isinstance(test["passed"], bool)
                    assert test["elapsed"] is None or isinstance(
                        test["elapsed"], (int, float)
                    )
                if job["tests"]:
                    assert job["tests_source"] == "timings"
                else:
                    assert job["tests_source"] is None

            if job["kind"] in {"build", "merge"}:
                assert job["tests"] is None
                assert job["tests_summary"] is None
                assert job["tests_source"] is None
                assert job["tests_passed"] is None
                assert job["tests_total"] is None
            else:
                assert isinstance(job["tests"], list)
            assert job["log_available"] is EXPECTED_LOG_AVAILABLE[job["id"]]
            assert job["log_parsed"] is EXPECTED_LOG_PARSED[job["id"]]
            if job["kind"] in {"build", "merge"}:
                assert job["log_available"] is False
                assert job["log_parsed"] is False

        assert json.loads(
            json.dumps(doc, ensure_ascii=False, allow_nan=False)
        ) == doc

    fail_doc = _load(api_dir / "runs" / f"{RUN_NPU_FAIL}.json")
    p0 = _target_job(fail_doc, JOB_NPU_P0)
    assert p0["tests_summary"] == {"passed": 30, "total": 30, "raw": None}
    assert p0["tests"] == [
        {"file": "test/registered/npu/test_ok_a.py", "passed": True, "elapsed": 120.0},
        {"file": "test/registered/npu/test_ok_b.py", "passed": True, "elapsed": 45.5},
    ]
    assert p0["failed_files"] == []
    assert p0["parse_warnings"] == []

    p1 = _target_job(fail_doc, JOB_NPU_P1)
    assert p1["conclusion"] == "failure"
    assert p1["tests_summary"] == {"passed": 29, "total": 30, "raw": None}
    assert p1["tests"] == [
        {"file": "test/registered/npu/test_ok_c.py", "passed": True, "elapsed": 60.0},
        {"file": "test/registered/npu/test_fail.py", "passed": False, "elapsed": 42.0},
    ]
    assert p1["failed_files"] == [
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
    assert p1["parse_warnings"] == [
        "Test Summary 29/30 does not match TIMINGS 1/2"
    ]
    assert p1["tests_source"] == "timings"

    multi = _target_job(fail_doc, JOB_MULTI_NODE)
    assert multi["kind"] == "multi-node"
    assert multi["case"] == "deepseek_v4_flash_w8a8"
    assert multi["conditional"] is True
    assert multi["tests"] == []
    assert multi["tests_summary"] is None
    assert multi["tests_source"] is None

    pass_doc = _load(api_dir / "runs" / f"{RUN_NPU_PASS}.json")
    pass_job = _target_job(pass_doc, JOB_NPU_PASS_P0)
    assert pass_job["tests_summary"] == {"passed": 30, "total": 30, "raw": None}
    assert pass_job["tests_source"] == "timings"

    image_doc = _load(api_dir / "runs" / f"{RUN_IMAGE}.json")
    for job_id in (JOB_BUILD, JOB_MERGE):
        build_job = _target_job(image_doc, job_id)
        assert build_job["kind"] in {"build", "merge"}
        assert build_job["tests"] is None
        assert build_job["tests_summary"] is None
        assert build_job["tests_passed"] is None
        assert build_job["tests_total"] is None
        assert build_job["tests_source"] is None
        assert build_job["log_available"] is False
        assert build_job["log_parsed"] is False

    pr_doc = _load(api_dir / "runs" / f"{RUN_NPU_PR}.json")
    pr_job = _target_job(pr_doc, JOB_NPU_PR_P0)
    assert pr_job["tests_summary"] == {"passed": 25, "total": 25, "raw": None}
    assert pr_job["tests"] == []
    assert pr_job["tests_source"] is None
    assert pr_job["log_available"] is True
    assert pr_job["log_parsed"] is True


def test_all_published_json_files_are_strict_utf8_json(
    contract_site: dict[str, Any],
) -> None:
    api_dir = _api_dir(contract_site)
    expected_relative = {
        "status-days-7.json",
        "status-days-14.json",
        "runs/51104596975.json",
        "runs/51104596976.json",
        "runs/51104597000.json",
        "runs/51104597001.json",
    }
    files = sorted(path for path in api_dir.rglob("*") if path.is_file())
    assert {path.relative_to(api_dir).as_posix() for path in files} == expected_relative

    for path in files:
        raw = path.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        text = raw.decode("utf-8")
        assert "\r" not in text
        assert "NaN" not in text
        assert "Infinity" not in text
        doc = json.loads(text)
        assert json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) == text
        assert isinstance(doc.get("schema_version"), str)
        assert doc["schema_version"] == "0.1"
        assert doc["generated_at"] == GENERATED_ISO
        if "days" in doc:
            assert "日志获取失败" in text
            assert "\\u65e5" not in text

    status7 = _status(contract_site, 7)
    assert list(status7) == [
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
    ]
