"""Tests for the Nightly CI collection service.

The service is exercised against a fake GitHub client serving the repo's
checked-in run/job/log fixtures plus a small synthetic build-line run. No real
network access or external cache is used; every call writes into ``tmp_path``.
"""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from collector.common.github import GitHubApiError
from collector.common.timeutil import parse_utc
from collector.nightly_ci import service
from collector.nightly_ci.config import NightlyConfig, load_config
from collector.nightly_ci.service import CollectSummary, collect_nightly

REPO_ROOT = Path(__file__).resolve().parents[3]
REPO_CONFIG = REPO_ROOT / "config" / "nightly_ci.yml"
GITHUB_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "github"
LOG_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "logs"
RUNS_FIXTURE = GITHUB_FIXTURES / "runs_npu_nightly.json"
JOBS_FIXTURE = GITHUB_FIXTURES / "jobs_npu_nightly.json"

# 2026-12-24 20:00 in Asia/Shanghai; the 14 local dates are 12-11..12-24 and the
# 7 local dates are 12-18..12-24.
NOW = parse_utc("2026-12-24T12:00:00Z")
NOW_ISO = "2026-12-24T12:00:00Z"

NPU_RUN_ID = 51104596975
PR_RUN_ID = 51296256365
DISPATCH_RUN_ID = 51307607216
OLD_NPU_RUN_ID = 51086012345
BUILD_RUN_ID = 52000000001
BUILD_PR_RUN_ID = 52000000002

NPU_FAILED_JOB_ID = 14000000002
NPU_SUCCESS_JOB_ID = 14000000003
NPU_MULTI_NODE_JOB_ID = 14000000004
NPU_ACCURACY_ODD_JOB_ID = 14000000005
NPU_ACCURACY_EVEN_JOB_ID = 14000000006
BUILD_JOB_ID = 15000000001
MERGE_JOB_ID = 15000000002

FAILED_LOG = (LOG_FIXTURES / "npu_failed.txt").read_text(encoding="utf-8")
SUCCESS_LOG = (LOG_FIXTURES / "npu_success.txt").read_text(encoding="utf-8")

EXPECTED_LINES = [
    "npu_nightly",
    "npu_nightly_pr",
    "npu_image",
    "nv_pr",
    "nv_nightly",
    "nv_weekly",
]
FAILED_TEST_FILE = (
    "test/registered/npu/performance/qwen3_6_35b_a3b/"
    "test_npu_qwen3_6_35b_a3b_1p_in3k5_out1k5_50ms.py"
)


# --- fixture loading and fake client ---------------------------------------


def load_records(path: Path, key: str) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    records = payload[key]
    assert isinstance(records, list)
    assert payload["total_count"] == len(records)
    return records


def npu_run_records() -> list[dict[str, Any]]:
    return load_records(RUNS_FIXTURE, "workflow_runs")


def npu_job_records() -> list[dict[str, Any]]:
    return load_records(JOBS_FIXTURE, "jobs")


def build_run_records() -> list[dict[str, Any]]:
    """Return one synthetic scheduled build-line run and one PR-triggered run."""
    base: dict[str, Any] = {
        "name": "Release Docker Images Nightly (NPU)",
        "display_title": "Release Docker Images Nightly (NPU)",
        "run_number": 77,
        "run_attempt": 1,
        "workflow_id": 123456790,
        "path": ".github/workflows/release-docker-npu-nightly.yml",
        "status": "completed",
        "head_sha": "b00d0000b00d0000b00d0000b00d0000b00d0000",
        "html_url": f"https://github.com/sgl-project/sglang/actions/runs/{BUILD_RUN_ID}",
    }
    scheduled = {
        **base,
        "id": BUILD_RUN_ID,
        "event": "schedule",
        "conclusion": "success",
        "created_at": "2026-12-22T14:05:00Z",
        "run_started_at": "2026-12-22T14:05:05Z",
        "updated_at": "2026-12-22T14:50:00Z",
    }
    pull_request = {
        **base,
        "id": BUILD_PR_RUN_ID,
        "run_number": 78,
        "event": "pull_request",
        "conclusion": "failure",
        "created_at": "2026-12-23T14:05:00Z",
        "run_started_at": "2026-12-23T14:05:05Z",
        "updated_at": "2026-12-23T14:40:00Z",
        "html_url": (
            "https://github.com/sgl-project/sglang/actions/runs/"
            f"{BUILD_PR_RUN_ID}"
        ),
    }
    return [pull_request, scheduled]


def build_job_records() -> list[dict[str, Any]]:
    """Return the two completed build/merge jobs of the scheduled build run."""
    base: dict[str, Any] = {
        "run_id": BUILD_RUN_ID,
        "run_attempt": 1,
        "status": "completed",
        "conclusion": "success",
        "labels": ["ubuntu-24.04"],
        "runner_name": "GitHub Actions 5",
    }
    return [
        {
            **base,
            "id": BUILD_JOB_ID,
            "name": "build amd64-a3",
            "created_at": "2026-12-22T14:05:10Z",
            "started_at": "2026-12-22T14:05:20Z",
            "completed_at": "2026-12-22T14:30:00Z",
            "html_url": (
                "https://github.com/sgl-project/sglang/actions/runs/"
                f"{BUILD_RUN_ID}/job/{BUILD_JOB_ID}"
            ),
        },
        {
            **base,
            "id": MERGE_JOB_ID,
            "name": "merge multi-arch manifest",
            "runner_name": "GitHub Actions 6",
            "created_at": "2026-12-22T14:30:10Z",
            "started_at": "2026-12-22T14:30:20Z",
            "completed_at": "2026-12-22T14:40:00Z",
            "html_url": (
                "https://github.com/sgl-project/sglang/actions/runs/"
                f"{BUILD_RUN_ID}/job/{MERGE_JOB_ID}"
            ),
        },
    ]


def scheduled_run_record(run_id: int, created_at: str) -> dict[str, Any]:
    """Build a minimal scheduled workflow-run API record."""
    return {
        "id": run_id,
        "run_number": run_id % 10000,
        "run_attempt": 1,
        "event": "schedule",
        "status": "completed",
        "conclusion": "success",
        "created_at": created_at,
        "run_started_at": created_at,
        "updated_at": created_at,
        "head_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "display_title": "Nightly Test (NPU)",
        "html_url": f"https://github.com/sgl-project/sglang/actions/runs/{run_id}",
    }


class FakeNightlyClient:
    """Fake GitHub client serving workflow runs, run jobs, and job logs."""

    def __init__(
        self,
        *,
        runs_by_workflow: dict[str, list[dict[str, Any]]] | None = None,
        jobs_by_run: dict[int, list[dict[str, Any]]] | None = None,
        logs: dict[int, str] | None = None,
        run_errors: dict[str, Exception] | None = None,
        job_errors: dict[int, Exception] | None = None,
        log_errors: dict[int, Exception] | None = None,
    ) -> None:
        self.runs_by_workflow = runs_by_workflow or {}
        self.jobs_by_run = {
            int(run_id): list(records) for run_id, records in (jobs_by_run or {}).items()
        }
        self.logs = logs or {}
        self.run_errors = run_errors or {}
        self.job_errors = {int(key): value for key, value in (job_errors or {}).items()}
        self.log_errors = {int(key): value for key, value in (log_errors or {}).items()}
        self.requests: list[str] = []
        self.downloads: list[int] = []

    def get_paginated(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        per_page: int = 100,
    ) -> list[dict[str, Any]]:
        self.requests.append(path)
        if path.endswith("/jobs"):
            run_id = int(path.rsplit("/", 2)[-2])
            error = self.job_errors.get(run_id)
            if error is not None:
                raise error
            return copy.deepcopy(self.jobs_by_run.get(run_id, []))
        workflow = path.split("/actions/workflows/", 1)[1].rsplit("/runs", 1)[0]
        error = self.run_errors.get(workflow)
        if error is not None:
            raise error
        return copy.deepcopy(self.runs_by_workflow.get(workflow, []))

    def download_job_log(self, repo: str, job_id: int) -> str:
        self.downloads.append(job_id)
        error = self.log_errors.get(job_id)
        if error is not None:
            raise error
        return self.logs.get(job_id, "")


def make_client(**overrides: Any) -> FakeNightlyClient:
    """Return a fake client wired to the fixture runs, jobs, and logs."""
    values: dict[str, Any] = {
        "runs_by_workflow": {
            "nightly-test-npu.yml": npu_run_records(),
            "release-docker-npu-nightly.yml": build_run_records(),
        },
        "jobs_by_run": {
            NPU_RUN_ID: npu_job_records(),
            BUILD_RUN_ID: build_job_records(),
        },
        "logs": {
            NPU_FAILED_JOB_ID: FAILED_LOG,
            NPU_SUCCESS_JOB_ID: SUCCESS_LOG,
            NPU_MULTI_NODE_JOB_ID: FAILED_LOG,
            NPU_ACCURACY_EVEN_JOB_ID: SUCCESS_LOG,
        },
    }
    values.update(overrides)
    return FakeNightlyClient(**values)


# --- collection / output helpers -------------------------------------------


def run_collect(
    client: FakeNightlyClient,
    config: NightlyConfig,
    tmp_path: Path,
    *,
    now: datetime = NOW,
    **kwargs: Any,
) -> tuple[CollectSummary, Path, Path]:
    site = tmp_path / "site"
    data = tmp_path / "data"
    summary = collect_nightly(client, config, site, data, now, **kwargs)
    return summary, site, data


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def status_for(site: Path, days: int) -> dict[str, Any]:
    return read_json(site / "api" / "nightly-ci" / f"status-days-{days}.json")


def run_detail_for(site: Path, run_id: int) -> dict[str, Any]:
    return read_json(site / "api" / "nightly-ci" / "runs" / f"{run_id}.json")


def daily_for(status: dict[str, Any], date: str) -> dict[str, Any]:
    for entry in status["health"]["daily"]:
        if entry["date"] == date:
            return entry
    raise AssertionError(f"missing daily entry for {date}")


def run_ids_for(
    status: dict[str, Any], date: str, line_id: str = "npu_nightly"
) -> list[int]:
    runs = daily_for(status, date)["workflows"][line_id]["runs"]
    return [run["run_id"] for run in runs]


def matrix_row(
    status: dict[str, Any], line_id: str, suite: str, case: str | None = None
) -> dict[str, Any]:
    rows = [
        row
        for row in status["job_status_matrix"]["rows"]
        if row["line_id"] == line_id and row["suite"] == suite and row["case"] == case
    ]
    assert len(rows) == 1, rows
    return rows[0]


def cell_for(row: dict[str, Any], date: str) -> dict[str, Any]:
    for cell in row["cells"]:
        if cell["date"] == date:
            return cell
    raise AssertionError(f"missing cell for {date}")


def jobs_by_id(run_detail: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {job["id"]: job for job in run_detail["jobs"]}


@pytest.fixture
def config() -> NightlyConfig:
    return load_config(REPO_CONFIG)


# --- export files, envelope, summary, coverage ------------------------------


def test_collect_nightly_exports_7_and_14_day_status_and_run_detail_files(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client()

    summary, site, data = run_collect(client, config, tmp_path)

    nightly_dir = site / "api" / "nightly-ci"
    assert sorted(path.name for path in nightly_dir.iterdir()) == [
        "runs",
        "status-days-14.json",
        "status-days-7.json",
    ]
    assert sorted(path.name for path in (nightly_dir / "runs").iterdir()) == [
        f"{NPU_RUN_ID}.json",
        f"{BUILD_RUN_ID}.json",
    ]

    expected_coverage = {
        "with_jobs": 2,
        "completed": 2,
        "failed_fetches": 0,
        "missing_logs": 0,
        "unparsed_logs": 0,
        "logs_fetched": 4,
        "logs_cached": 0,
        "jobs_total": 11,
    }
    for days, dates in (
        (7, [f"2026-12-{day:02d}" for day in range(18, 25)]),
        (14, [f"2026-12-{day:02d}" for day in range(11, 25)]),
    ):
        status = status_for(site, days)
        assert status["schema_version"] == "0.1"
        assert status["generated_at"] == NOW_ISO
        assert status["timezone"] == "Asia/Shanghai"
        assert status["source"] == {
            "repo": "sgl-project/sglang",
            "commit": "",
            "collected_by": "collector-cli",
        }
        assert status["degraded"] is False
        assert status["warnings"] == []
        assert status["days"] == days
        assert list(status["workflows"]) == EXPECTED_LINES
        assert status["workflows"]["npu_image"]["kind"] == "image_build"
        assert [entry["date"] for entry in status["health"]["daily"]] == dates
        assert status["job_status_matrix"]["window_days"] == days
        assert status["job_status_matrix"]["columns"] == dates
        assert status["jobs_detail_coverage"] == expected_coverage
        assert status["config"] == {
            "windows": [7, 14],
            "backfill_days": 14,
            "file_level_recent_days": 7,
            "log_max_workers": 3,
            "events": ["schedule"],
        }

    detail = run_detail_for(site, NPU_RUN_ID)
    assert detail["run_id"] == NPU_RUN_ID
    assert detail["workflow_id"] == "npu_nightly"
    assert len(detail["jobs"]) == 9
    build_detail = run_detail_for(site, BUILD_RUN_ID)
    assert build_detail["run_id"] == BUILD_RUN_ID
    assert build_detail["workflow_id"] == "npu_image"
    assert len(build_detail["jobs"]) == 2

    assert summary == CollectSummary(
        lines=EXPECTED_LINES,
        runs=2,
        jobs=11,
        logs_fetched=4,
        logs_cached=0,
        log_errors=0,
        warnings=[],
        degraded=False,
        windows=[7, 14],
    )
    # Logs were cached beneath the data directory, keyed by job id.
    cache_dir = data / "cache" / "nightly-ci" / "logs"
    assert sorted(path.name for path in cache_dir.iterdir()) == [
        f"{NPU_FAILED_JOB_ID}.log",
        f"{NPU_SUCCESS_JOB_ID}.log",
        f"{NPU_MULTI_NODE_JOB_ID}.log",
        f"{NPU_ACCURACY_EVEN_JOB_ID}.log",
    ]
    assert (cache_dir / f"{NPU_FAILED_JOB_ID}.log").read_text(encoding="utf-8") == (
        FAILED_LOG
    )
    assert (cache_dir / f"{NPU_SUCCESS_JOB_ID}.log").read_text(encoding="utf-8") == (
        SUCCESS_LOG
    )


# --- event filtering and window placement -----------------------------------


def test_collect_nightly_collects_only_schedule_runs_and_excludes_pr_and_dispatch(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client()

    summary, site, _ = run_collect(client, config, tmp_path)

    status = status_for(site, 7)
    runs_dir = site / "api" / "nightly-ci" / "runs"
    assert sorted(path.name for path in runs_dir.iterdir()) == [
        f"{NPU_RUN_ID}.json",
        f"{BUILD_RUN_ID}.json",
    ]
    # PR-triggered, workflow_dispatch, PR-triggered build, and out-of-window
    # schedule runs are all absent from published run details.
    for excluded_id in (
        PR_RUN_ID,
        DISPATCH_RUN_ID,
        BUILD_PR_RUN_ID,
        OLD_NPU_RUN_ID,
    ):
        assert not (runs_dir / f"{excluded_id}.json").exists()
        assert str(excluded_id) not in json.dumps(status)

    summary_npu = status["health"]["summary"]["npu_nightly"]
    assert summary_npu["total_runs"] == 1
    assert summary_npu["passed"] == 0
    assert summary_npu["failed"] == 1
    assert summary_npu["other"] == 0
    assert summary_npu["in_progress"] == 0
    assert summary_npu["pass_rate"] == 0.0
    assert summary_npu["latest"]["run_id"] == NPU_RUN_ID
    assert summary_npu["latest"]["event"] == "schedule"
    assert summary_npu["streak"] == {"type": "fail", "count": 1}

    summary_image = status["health"]["summary"]["npu_image"]
    assert summary_image["total_runs"] == 1
    assert summary_image["passed"] == 1
    assert summary_image["failed"] == 0
    assert summary_image["pass_rate"] == 100.0
    assert summary_image["latest"]["run_id"] == BUILD_RUN_ID
    assert summary_image["latest"]["event"] == "schedule"
    assert summary_image["streak"] == {"type": "pass", "count": 1}

    for line_id in ("npu_nightly_pr", "nv_pr", "nv_nightly", "nv_weekly"):
        empty = status["health"]["summary"][line_id]
        assert empty["total_runs"] == 0
        assert empty["pass_rate"] is None
        assert empty["latest"] is None
        assert empty["streak"] == {"type": "none", "count": 0}

    # The fixture schedule run at 2026-12-22T16:06:06Z is 2026-12-23 in Shanghai;
    # the PR and dispatch runs are also local 12-23 runs and must stay out.
    dec_23 = daily_for(status, "2026-12-23")
    assert [run["run_id"] for run in dec_23["workflows"]["npu_nightly"]["runs"]] == [
        NPU_RUN_ID
    ]
    dec_22 = daily_for(status, "2026-12-22")
    assert dec_22["workflows"]["npu_nightly"]["runs"] == []
    assert [run["run_id"] for run in dec_22["workflows"]["npu_image"]["runs"]] == [
        BUILD_RUN_ID
    ]
    # The PR-triggered build run is local 12-23 and must not appear there.
    assert dec_23["workflows"]["npu_image"]["runs"] == []
    assert summary.runs == 2
    assert summary.lines == EXPECTED_LINES


def test_collect_nightly_places_1605z_npu_run_on_next_shanghai_date(
    config: NightlyConfig, tmp_path: Path
) -> None:
    runs = npu_run_records()
    for record in runs:
        if record["id"] == NPU_RUN_ID:
            record["created_at"] = "2026-12-22T16:05:00Z"
            record["run_started_at"] = "2026-12-22T16:05:10Z"
    client = make_client(runs_by_workflow={"nightly-test-npu.yml": runs})

    _, site, _ = run_collect(client, config, tmp_path)

    status = status_for(site, 7)
    dec_23 = daily_for(status, "2026-12-23")
    assert [run["run_id"] for run in dec_23["workflows"]["npu_nightly"]["runs"]] == [
        NPU_RUN_ID
    ]
    dec_22 = daily_for(status, "2026-12-22")
    assert dec_22["workflows"]["npu_nightly"]["runs"] == []

    latest = status["health"]["summary"]["npu_nightly"]["latest"]
    assert latest["run_id"] == NPU_RUN_ID
    assert latest["created_at"] == "2026-12-22T16:05:00Z"

    row = matrix_row(status, "npu_nightly", "nightly-test-1-npu-a3")
    assert cell_for(row, "2026-12-23")["run_ids"] == [NPU_RUN_ID]
    before = cell_for(row, "2026-12-22")
    assert before["run_ids"] == []
    assert before["state"] == "not_scheduled"


# --- log parsing, daily totals, and matrix cells -----------------------------


def test_collect_nightly_parses_logs_into_run_details_and_daily_totals(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client()

    summary, site, _ = run_collect(client, config, tmp_path)

    detail = run_detail_for(site, NPU_RUN_ID)
    assert detail["generated_at"] == NOW_ISO
    assert detail["run_attempt"] == 1
    assert detail["head_sha"] == (
        "c23de43b2f8a4c6d9e1a7b3c5d8e0f2a4b6c8d1e"
    )
    assert detail["warnings"] == []
    jobs = jobs_by_id(detail)
    assert [job["id"] for job in detail["jobs"]] == [
        record["id"] for record in npu_job_records()
    ]

    failed = jobs[NPU_FAILED_JOB_ID]
    assert failed["conclusion"] == "failure"
    assert failed["tests_passed"] == 9
    assert failed["tests_total"] == 10
    assert failed["tests_summary"] == {"passed": 9, "total": 10, "raw": None}
    assert failed["tests_source"] == "timings"
    assert failed["log_available"] is True
    assert failed["log_parsed"] is True
    assert len(failed["tests"]) == 10
    failed_file = next(
        test for test in failed["tests"] if test["file"] == FAILED_TEST_FILE
    )
    assert failed_file == {"file": FAILED_TEST_FILE, "passed": False, "elapsed": 131.0}
    assert failed["failed_files"] == [
        {"file": FAILED_TEST_FILE, "exit_code": 137, "timeout_seconds": None}
    ]
    assert failed["parse_warnings"] == []
    assert failed["html_url"] == (
        "https://github.com/sgl-project/sglang/actions/runs/"
        f"{NPU_RUN_ID}/job/{NPU_FAILED_JOB_ID}"
    )

    successful = jobs[NPU_SUCCESS_JOB_ID]
    assert successful["tests_passed"] == 30
    assert successful["tests_total"] == 30
    assert successful["tests_summary"] == {"passed": 30, "total": 30, "raw": None}
    # The fixture has 30 summary files but 29 unique TIMINGS entries; both the
    # summary and the parsed TIMINGS are preserved verbatim and the mismatch is
    # attached as a per-job parse warning (not a fetch failure).
    assert len(successful["tests"]) == 29
    assert successful["failed_files"] == []
    assert successful["parse_warnings"] == [
        "Test Summary 30/30 does not match TIMINGS 29/29"
    ]
    assert successful["log_available"] is True
    assert successful["log_parsed"] is True
    assert summary.warnings == []
    assert summary.degraded is False

    multi_node = jobs[NPU_MULTI_NODE_JOB_ID]
    assert multi_node["kind"] == "multi-node"
    assert multi_node["tests_passed"] == 9
    assert multi_node["tests_total"] == 10
    assert multi_node["failed_files"] == [
        {"file": FAILED_TEST_FILE, "exit_code": 137, "timeout_seconds": None}
    ]

    accuracy_even = jobs[NPU_ACCURACY_EVEN_JOB_ID]
    assert accuracy_even["tests_passed"] == 30
    assert accuracy_even["tests_total"] == 30

    # Gate/config/skipped jobs never fetch logs and stay unparsed (never 0).
    for job_id in (14000000001, 14000000005, 14000000007):
        unparsed = jobs[job_id]
        assert unparsed["tests_passed"] is None
        assert unparsed["tests_total"] is None
        assert unparsed["tests_summary"] is None
        assert unparsed["tests"] == []
        assert unparsed["failed_files"] == []
        assert unparsed["parse_warnings"] == []
        assert unparsed["log_available"] is False
        assert unparsed["log_parsed"] is False
    # Build/merge jobs suppress test artifacts entirely in run detail.
    for job_id in (14000000008, 14000000009):
        build_job = jobs[job_id]
        assert build_job["tests_passed"] is None
        assert build_job["tests_total"] is None
        assert build_job["tests_summary"] is None
        assert build_job["tests"] is None
        assert build_job["tests_source"] is None
        assert build_job["failed_files"] == []
        assert build_job["log_available"] is False
        assert build_job["log_parsed"] is False
    assert jobs[14000000001]["kind"] == "config"
    assert jobs[14000000007]["kind"] == "gate"
    assert jobs[14000000008]["kind"] == "build"
    assert jobs[14000000009]["kind"] == "merge"
    assert set(client.downloads) == {
        NPU_FAILED_JOB_ID,
        NPU_SUCCESS_JOB_ID,
        NPU_MULTI_NODE_JOB_ID,
        NPU_ACCURACY_EVEN_JOB_ID,
    }

    status = status_for(site, 7)
    daily = daily_for(status, "2026-12-23")["workflows"]["npu_nightly"]
    assert daily["run_count"] == 1
    assert daily["jobs_passed"] == 5
    assert daily["jobs_failed"] == 3
    assert daily["jobs_skipped"] == 1
    assert daily["jobs_total"] == 9
    assert daily["tests_passed"] == 78
    assert daily["tests_total"] == 80
    assert daily["tests_known_jobs"] == 4
    # The skipped conditional multi-node job is still a test-like job whose
    # tests are unknown (its log is never fetched); it is never counted as 0.
    assert daily["tests_unknown_jobs"] == 1

    nightly_row = matrix_row(status, "npu_nightly", "nightly-test-1-npu-a3")
    assert nightly_row["kind"] == "test"
    assert nightly_row["hardware"] == "a3"
    assert nightly_row["conditional"] is False
    nightly_cell = cell_for(nightly_row, "2026-12-23")
    assert nightly_cell == {
        "date": "2026-12-23",
        "state": "fail",
        "run_ids": [NPU_RUN_ID],
        "job_ids": [NPU_FAILED_JOB_ID, NPU_SUCCESS_JOB_ID],
        "tests_passed": 39,
        "tests_total": 40,
    }
    assert cell_for(nightly_row, "2026-12-22")["state"] == "not_scheduled"
    assert cell_for(nightly_row, "2026-12-24")["state"] == "missing"

    multi_row = matrix_row(
        status, "npu_nightly", "multi-node-poc", "deepseek_v4_flash_w8a8"
    )
    assert multi_row["kind"] == "multi-node"
    assert multi_row["conditional"] is False
    multi_cell = cell_for(multi_row, "2026-12-23")
    assert multi_cell["state"] == "fail"
    assert multi_cell["job_ids"] == [NPU_MULTI_NODE_JOB_ID]
    assert multi_cell["tests_passed"] == 9
    assert multi_cell["tests_total"] == 10

    even_row = matrix_row(
        status,
        "npu_nightly",
        "multi-node-poc-accuracy-even-day",
        "deepseek_v4_flash_w8a8",
    )
    assert even_row["conditional"] is True
    even_cell = cell_for(even_row, "2026-12-23")
    assert even_cell["state"] == "pass"
    assert even_cell["job_ids"] == [NPU_ACCURACY_EVEN_JOB_ID]
    assert even_cell["tests_passed"] == 30
    assert even_cell["tests_total"] == 30

    odd_row = matrix_row(
        status,
        "npu_nightly",
        "multi-node-poc-accuracy-odd-day",
        "deepseek_v4_flash_w8a8",
    )
    assert odd_row["conditional"] is True
    odd_cell = cell_for(odd_row, "2026-12-23")
    assert odd_cell["state"] == "skip"
    assert odd_cell["job_ids"] == [NPU_ACCURACY_ODD_JOB_ID]
    assert odd_cell["tests_passed"] is None
    assert odd_cell["tests_total"] is None
    # The conditional job is not reported missing on the scheduled next day;
    # the line-date itself is missing because no valid run exists yet.
    assert cell_for(odd_row, "2026-12-24")["state"] == "missing"

    # The 14-day window shares the same rows and adds a week of leading dates.
    status14 = status_for(site, 14)
    nightly_row14 = matrix_row(status14, "npu_nightly", "nightly-test-1-npu-a3")
    assert cell_for(nightly_row14, "2026-12-11")["state"] == "not_scheduled"
    assert cell_for(nightly_row14, "2026-12-23")["state"] == "fail"


# --- build line --------------------------------------------------------------


def test_collect_nightly_build_line_has_no_tests_and_excludes_pr_triggered_run(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client()

    _, site, _ = run_collect(client, config, tmp_path)

    detail = run_detail_for(site, BUILD_RUN_ID)
    assert detail["workflow_id"] == "npu_image"
    assert detail["head_sha"] == "b00d0000b00d0000b00d0000b00d0000b00d0000"
    jobs = jobs_by_id(detail)
    assert [job["id"] for job in detail["jobs"]] == [BUILD_JOB_ID, MERGE_JOB_ID]
    for job in detail["jobs"]:
        assert job["kind"] in {"build", "merge"}
        assert job["tests_passed"] is None
        assert job["tests_total"] is None
        assert job["tests_summary"] is None
        assert job["tests"] is None
        assert job["tests_source"] is None
        assert job["failed_files"] == []
        assert job["parse_warnings"] == []
        assert job["log_available"] is False
        assert job["log_parsed"] is False
        assert job["conclusion"] == "success"
        assert job["html_url"] is not None
    assert jobs[BUILD_JOB_ID]["kind"] == "build"
    assert jobs[MERGE_JOB_ID]["kind"] == "merge"
    # Build/merge jobs never download logs.
    assert BUILD_JOB_ID not in client.downloads
    assert MERGE_JOB_ID not in client.downloads
    assert set(client.downloads) == {
        NPU_FAILED_JOB_ID,
        NPU_SUCCESS_JOB_ID,
        NPU_MULTI_NODE_JOB_ID,
        NPU_ACCURACY_EVEN_JOB_ID,
    }

    status = status_for(site, 7)
    daily = daily_for(status, "2026-12-22")["workflows"]["npu_image"]
    assert daily["run_count"] == 1
    assert daily["jobs_passed"] == 2
    assert daily["jobs_failed"] == 0
    assert daily["jobs_skipped"] == 0
    assert daily["jobs_total"] == 2
    assert daily["tests_passed"] is None
    assert daily["tests_total"] is None
    assert daily["tests_known_jobs"] is None
    assert daily["tests_unknown_jobs"] is None
    run = daily["runs"][0]
    assert run["run_id"] == BUILD_RUN_ID
    assert run["event"] == "schedule"
    assert run["valid"] is True
    assert {job["kind"] for job in run["jobs"]} == {"build", "merge"}
    assert all(job["tests_passed"] is None for job in run["jobs"])
    assert all(job["tests_total"] is None for job in run["jobs"])

    rows = [
        row for row in status["job_status_matrix"]["rows"] if row["line_id"] == "npu_image"
    ]
    assert [row["suite"] for row in rows] == ["build amd64-a3", "merge multi-arch manifest"]
    assert {row["kind"] for row in rows} == {"build", "merge"}
    build_row = matrix_row(status, "npu_image", "build amd64-a3")
    build_cell = cell_for(build_row, "2026-12-22")
    assert build_cell["state"] == "pass"
    assert build_cell["run_ids"] == [BUILD_RUN_ID]
    assert build_cell["job_ids"] == [BUILD_JOB_ID]
    assert build_cell["tests_passed"] is None
    assert build_cell["tests_total"] is None
    assert cell_for(build_row, "2026-12-23")["state"] == "missing"
    assert cell_for(build_row, "2026-12-24")["state"] == "not_scheduled"
    # The PR-triggered build run (failure) is excluded, so the build line stays
    # green and its run id never appears in published data.
    assert str(BUILD_PR_RUN_ID) not in json.dumps(status)
    assert not (site / "api" / "nightly-ci" / "runs" / f"{BUILD_PR_RUN_ID}.json").exists()


# --- cache reuse -------------------------------------------------------------


def test_collect_nightly_reuses_cached_logs_on_second_call(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client()

    first, site, data = run_collect(client, config, tmp_path)
    assert first.logs_fetched == 4
    assert first.logs_cached == 0
    assert len(client.downloads) == 4
    downloads_after_first = list(client.downloads)

    second = collect_nightly(client, config, site, data, NOW)

    assert second.logs_fetched == 0
    assert second.logs_cached == 4
    assert second.log_errors == 0
    assert second.degraded is False
    assert second.runs == 2
    assert second.jobs == 11
    assert client.downloads == downloads_after_first
    assert len(client.downloads) == 4

    status = status_for(site, 7)
    assert status["jobs_detail_coverage"] == {
        "with_jobs": 2,
        "completed": 2,
        "failed_fetches": 0,
        "missing_logs": 0,
        "unparsed_logs": 0,
        "logs_fetched": 0,
        "logs_cached": 4,
        "jobs_total": 11,
    }
    # Cached logs are still parsed and attached on the second call.
    failed = jobs_by_id(run_detail_for(site, NPU_RUN_ID))[NPU_FAILED_JOB_ID]
    assert failed["tests_passed"] == 9
    assert failed["tests_total"] == 10
    assert len(failed["tests"]) == 10
    assert failed["failed_files"] == [
        {"file": FAILED_TEST_FILE, "exit_code": 137, "timeout_seconds": None}
    ]
    daily = daily_for(status, "2026-12-23")["workflows"]["npu_nightly"]
    assert daily["tests_passed"] == 78
    assert daily["tests_total"] == 80


# --- failure handling --------------------------------------------------------


def test_log_fetch_failure_records_warning_and_keeps_job_conclusion_and_link(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client(
        log_errors={NPU_FAILED_JOB_ID: RuntimeError("log download failed")}
    )

    summary, site, _ = run_collect(client, config, tmp_path)

    expected_warning = {
        "code": "LOG_FETCH_FAILED",
        "message": (
            "Failed to fetch log for job 14000000002 on line 'npu_nightly': "
            "RuntimeError: log download failed"
        ),
        "source": "npu_nightly",
        "at": NOW_ISO,
    }
    assert summary.warnings == [expected_warning]
    assert summary.degraded is True
    assert summary.log_errors == 1
    assert summary.logs_fetched == 3
    assert summary.logs_cached == 0
    assert summary.runs == 2
    assert summary.jobs == 11
    assert set(client.downloads) == {
        NPU_FAILED_JOB_ID,
        NPU_SUCCESS_JOB_ID,
        NPU_MULTI_NODE_JOB_ID,
        NPU_ACCURACY_EVEN_JOB_ID,
    }

    status = status_for(site, 7)
    assert status["degraded"] is True
    assert status["warnings"] == [expected_warning]
    assert status["jobs_detail_coverage"] == {
        "with_jobs": 2,
        "completed": 2,
        "failed_fetches": 0,
        "missing_logs": 1,
        "unparsed_logs": 0,
        "logs_fetched": 3,
        "logs_cached": 0,
        "jobs_total": 11,
    }
    # The failed job keeps its conclusion and Actions link in both run detail
    # and daily output even though its log was unavailable.
    failed = jobs_by_id(run_detail_for(site, NPU_RUN_ID))[NPU_FAILED_JOB_ID]
    assert failed["conclusion"] == "failure"
    assert failed["html_url"] == (
        "https://github.com/sgl-project/sglang/actions/runs/"
        f"{NPU_RUN_ID}/job/{NPU_FAILED_JOB_ID}"
    )
    assert failed["tests_passed"] is None
    assert failed["tests_total"] is None
    assert failed["tests_summary"] is None
    assert failed["tests"] == []
    assert failed["failed_files"] == []
    assert failed["log_available"] is False
    assert failed["log_parsed"] is False
    # Other jobs for the line are still parsed.
    succeeded = jobs_by_id(run_detail_for(site, NPU_RUN_ID))[NPU_SUCCESS_JOB_ID]
    assert succeeded["tests_passed"] == 30
    assert succeeded["tests_total"] == 30

    daily = daily_for(status, "2026-12-23")["workflows"]["npu_nightly"]
    assert daily["runs"][0]["run_id"] == NPU_RUN_ID
    failed_record = next(
        job for job in daily["runs"][0]["jobs"] if job["id"] == NPU_FAILED_JOB_ID
    )
    assert failed_record["conclusion"] == "failure"
    assert failed_record["tests_passed"] is None
    assert failed_record["tests_total"] is None
    # Missing log data is never counted as zero: 3 known test-like jobs remain,
    # the failed job and the skipped conditional multi-node job are unknown, and
    # totals cover only the known jobs.
    assert daily["tests_known_jobs"] == 3
    assert daily["tests_unknown_jobs"] == 2
    assert daily["tests_passed"] == 69
    assert daily["tests_total"] == 70
    nightly_row = matrix_row(status, "npu_nightly", "nightly-test-1-npu-a3")
    assert cell_for(nightly_row, "2026-12-23")["state"] == "fail"
    assert cell_for(nightly_row, "2026-12-23")["tests_passed"] is None
    assert cell_for(nightly_row, "2026-12-23")["tests_total"] is None


@pytest.mark.parametrize(
    "bad_log",
    [
        "",
        "2026-12-22T16:10:00Z runner started\nno structured markers in this log\n",
    ],
    ids=["empty", "unparseable"],
)
def test_empty_or_unparseable_test_log_warns_and_keeps_job_conclusion_and_link(
    config: NightlyConfig, tmp_path: Path, bad_log: str
) -> None:
    client = make_client(
        logs={
            NPU_FAILED_JOB_ID: bad_log,
            NPU_SUCCESS_JOB_ID: SUCCESS_LOG,
            NPU_MULTI_NODE_JOB_ID: FAILED_LOG,
            NPU_ACCURACY_EVEN_JOB_ID: SUCCESS_LOG,
        }
    )

    summary, site, data = run_collect(client, config, tmp_path)

    expected_warning = {
        "code": "LOG_UNPARSED",
        "message": (
            "Log for job 14000000002 "
            "(nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)) "
            "produced no Test Summary, TIMINGS, failed files, or parse warnings"
        ),
        "source": f"npu_nightly/run/{NPU_RUN_ID}",
        "at": NOW_ISO,
    }
    assert summary.warnings == [expected_warning]
    assert summary.degraded is True
    assert summary.log_errors == 0
    assert summary.logs_fetched == 4
    assert summary.logs_cached == 0
    assert summary.runs == 2
    assert summary.jobs == 11

    status = status_for(site, 7)
    assert status["degraded"] is True
    assert status["warnings"] == [expected_warning]
    assert status["jobs_detail_coverage"] == {
        "with_jobs": 2,
        "completed": 2,
        "failed_fetches": 0,
        "missing_logs": 0,
        "unparsed_logs": 1,
        "logs_fetched": 4,
        "logs_cached": 0,
        "jobs_total": 11,
    }
    jobs = jobs_by_id(run_detail_for(site, NPU_RUN_ID))
    failed = jobs[NPU_FAILED_JOB_ID]
    assert failed["conclusion"] == "failure"
    assert failed["html_url"] == (
        "https://github.com/sgl-project/sglang/actions/runs/"
        f"{NPU_RUN_ID}/job/{NPU_FAILED_JOB_ID}"
    )
    assert failed["tests_passed"] is None
    assert failed["tests_total"] is None
    assert failed["tests_summary"] is None
    assert failed["tests"] == []
    assert failed["failed_files"] == []
    assert failed["parse_warnings"] == []
    assert failed["log_available"] is True
    assert failed["log_parsed"] is False
    # Other test jobs are still parsed; the unparsed job is unknown, never 0.
    assert jobs[NPU_SUCCESS_JOB_ID]["tests_passed"] == 30
    daily = daily_for(status, "2026-12-23")["workflows"]["npu_nightly"]
    assert daily["tests_known_jobs"] == 3
    assert daily["tests_unknown_jobs"] == 2
    assert daily["tests_passed"] == 69
    assert daily["tests_total"] == 70

    # The same unparsed log is reused from cache and warns again on the next run.
    second = collect_nightly(client, config, site, data, NOW)
    assert second.warnings == [expected_warning]
    assert second.degraded is True
    assert second.log_errors == 0
    assert second.logs_fetched == 0
    assert second.logs_cached == 4
    status2 = status_for(site, 7)
    assert status2["jobs_detail_coverage"] == {
        "with_jobs": 2,
        "completed": 2,
        "failed_fetches": 0,
        "missing_logs": 0,
        "unparsed_logs": 1,
        "logs_fetched": 0,
        "logs_cached": 4,
        "jobs_total": 11,
    }


def test_multi_node_empty_log_is_exempt_from_unparsed_warning(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client(
        logs={
            NPU_FAILED_JOB_ID: FAILED_LOG,
            NPU_SUCCESS_JOB_ID: SUCCESS_LOG,
            NPU_MULTI_NODE_JOB_ID: "",
            NPU_ACCURACY_EVEN_JOB_ID: SUCCESS_LOG,
        }
    )

    summary, site, _ = run_collect(client, config, tmp_path)

    assert summary.warnings == []
    assert summary.degraded is False
    assert summary.log_errors == 0
    assert summary.logs_fetched == 4
    status = status_for(site, 7)
    assert status["degraded"] is False
    assert status["warnings"] == []
    assert status["jobs_detail_coverage"] == {
        "with_jobs": 2,
        "completed": 2,
        "failed_fetches": 0,
        "missing_logs": 0,
        "unparsed_logs": 0,
        "logs_fetched": 4,
        "logs_cached": 0,
        "jobs_total": 11,
    }
    jobs = jobs_by_id(run_detail_for(site, NPU_RUN_ID))
    multi_node = jobs[NPU_MULTI_NODE_JOB_ID]
    assert multi_node["kind"] == "multi-node"
    assert multi_node["conclusion"] == "failure"
    assert multi_node["html_url"] == (
        "https://github.com/sgl-project/sglang/actions/runs/"
        f"{NPU_RUN_ID}/job/{NPU_MULTI_NODE_JOB_ID}"
    )
    assert multi_node["tests_passed"] is None
    assert multi_node["tests_total"] is None
    assert multi_node["tests"] == []
    assert multi_node["failed_files"] == []
    assert multi_node["parse_warnings"] == []
    assert multi_node["log_available"] is True
    assert multi_node["log_parsed"] is False
    # Known test totals exclude the empty multi-node log instead of zero-filling.
    daily = daily_for(status, "2026-12-23")["workflows"]["npu_nightly"]
    assert daily["tests_known_jobs"] == 3
    assert daily["tests_unknown_jobs"] == 2
    assert daily["tests_passed"] == 69
    assert daily["tests_total"] == 70
    row = matrix_row(
        status, "npu_nightly", "multi-node-poc", "deepseek_v4_flash_w8a8"
    )
    cell = cell_for(row, "2026-12-23")
    assert cell["state"] == "fail"
    assert cell["job_ids"] == [NPU_MULTI_NODE_JOB_ID]
    assert cell["tests_passed"] is None
    assert cell["tests_total"] is None


def test_unparsed_log_warning_covers_test_perf_and_accuracy_but_not_multi_node(
    config: NightlyConfig, tmp_path: Path
) -> None:
    run_id = 7001
    job_ids = [16000000001, 16000000002, 16000000003, 16000000004]
    names = [
        "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
        "nightly-perf-test-2-npu-a3 / nightly-perf-test-2-npu-a3 (0)",
        "nightly-acc-test-1-npu-a3 / nightly-acc-test-1-npu-a3 (0)",
        (
            "multi-node-poc (deepseek_v4_flash_w8a8, 1, 1, 1, "
            "test/registered/npu/test_v4_flash.py / case)"
        ),
    ]
    jobs: list[dict[str, Any]] = []
    for index, (job_id, name) in enumerate(zip(job_ids, names)):
        jobs.append(
            {
                "id": job_id,
                "run_id": run_id,
                "run_attempt": 1,
                "name": name,
                "status": "completed",
                "conclusion": "success",
                "created_at": "2026-12-23T16:00:05Z",
                "started_at": "2026-12-23T16:00:10Z",
                "completed_at": f"2026-12-23T16:0{index + 1}:00Z",
                "labels": ["self-hosted", "linux-aarch64-a3-2-"],
                "runner_name": f"linux-aarch64-a3-2-runner-{index + 1:02d}",
                "html_url": (
                    "https://github.com/sgl-project/sglang/actions/runs/"
                    f"{run_id}/job/{job_id}"
                ),
            }
        )
    client = make_client(
        runs_by_workflow={
            "nightly-test-npu.yml": [
                scheduled_run_record(run_id, "2026-12-23T16:00:00Z")
            ]
        },
        jobs_by_run={run_id: jobs},
        logs={job_id: "" for job_id in job_ids},
    )

    summary, site, _ = run_collect(client, config, tmp_path)

    expected_ids = job_ids[:3]
    assert len(summary.warnings) == 3
    assert [warning["code"] for warning in summary.warnings] == ["LOG_UNPARSED"] * 3
    assert [warning["source"] for warning in summary.warnings] == [
        f"npu_nightly/run/{run_id}"
    ] * 3
    assert [warning["at"] for warning in summary.warnings] == [NOW_ISO] * 3
    for job_id, name, warning in zip(expected_ids, names[:3], summary.warnings):
        assert f"job {job_id}" in warning["message"]
        assert name in warning["message"]
    assert all(str(job_ids[3]) not in warning["message"] for warning in summary.warnings)
    assert summary.degraded is True
    assert summary.jobs == 4

    status = status_for(site, 7)
    assert status["degraded"] is True
    assert status["jobs_detail_coverage"] == {
        "with_jobs": 1,
        "completed": 1,
        "failed_fetches": 0,
        "missing_logs": 0,
        "unparsed_logs": 3,
        "logs_fetched": 4,
        "logs_cached": 0,
        "jobs_total": 4,
    }
    jobs_detail = jobs_by_id(run_detail_for(site, run_id))
    assert list(jobs_detail) == job_ids
    assert [jobs_detail[job_id]["kind"] for job_id in job_ids] == [
        "test",
        "perf",
        "accuracy",
        "multi-node",
    ]
    for job_id in job_ids:
        detail_job = jobs_detail[job_id]
        assert detail_job["conclusion"] == "success"
        assert detail_job["html_url"] == (
            "https://github.com/sgl-project/sglang/actions/runs/"
            f"{run_id}/job/{job_id}"
        )
        assert detail_job["tests_passed"] is None
        assert detail_job["tests_total"] is None
        assert detail_job["tests"] == []
        assert detail_job["failed_files"] == []
        assert detail_job["parse_warnings"] == []
        assert detail_job["log_available"] is True
        assert detail_job["log_parsed"] is False


def test_log_with_parse_warnings_only_is_not_treated_as_unparsed(
    config: NightlyConfig, tmp_path: Path
) -> None:
    malformed_timings = (
        "========== TIMINGS BEGIN ==========\n"
        "not json\n"
        "========== TIMINGS END ==========\n"
    )
    client = make_client(
        logs={
            NPU_FAILED_JOB_ID: malformed_timings,
            NPU_SUCCESS_JOB_ID: SUCCESS_LOG,
            NPU_MULTI_NODE_JOB_ID: FAILED_LOG,
            NPU_ACCURACY_EVEN_JOB_ID: SUCCESS_LOG,
        }
    )

    summary, site, _ = run_collect(client, config, tmp_path)

    assert summary.warnings == []
    assert summary.degraded is False
    status = status_for(site, 7)
    assert status["degraded"] is False
    assert status["warnings"] == []
    assert status["jobs_detail_coverage"]["unparsed_logs"] == 0
    assert status["jobs_detail_coverage"]["missing_logs"] == 0
    failed = jobs_by_id(run_detail_for(site, NPU_RUN_ID))[NPU_FAILED_JOB_ID]
    assert failed["conclusion"] == "failure"
    assert failed["parse_warnings"] == ["TIMINGS line 2: malformed JSON"]
    assert failed["tests_passed"] is None
    assert failed["tests_total"] is None
    assert failed["tests"] == []
    assert failed["failed_files"] == []
    assert failed["log_available"] is True
    assert failed["log_parsed"] is True


def test_line_fetch_failure_records_warning_and_continues_other_lines(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client(
        run_errors={
            "nightly-test-npu.yml": GitHubApiError("runs boom", status_code=500)
        }
    )

    summary, site, _ = run_collect(client, config, tmp_path)

    expected_warning = {
        "code": "LINE_FETCH_FAILED",
        "message": (
            "Failed to fetch runs for line 'npu_nightly': "
            "GitHubApiError: runs boom"
        ),
        "source": "npu_nightly",
        "at": NOW_ISO,
    }
    assert summary.warnings == [expected_warning]
    assert summary.degraded is True
    assert summary.lines == [
        "npu_nightly_pr",
        "npu_image",
        "nv_pr",
        "nv_nightly",
        "nv_weekly",
    ]
    assert summary.runs == 1
    assert summary.jobs == 2
    assert summary.logs_fetched == 0
    assert summary.log_errors == 0
    # The failed line was attempted before the other lines were still fetched.
    assert any("nightly-test-npu.yml/runs" in path for path in client.requests)
    assert any("release-docker-npu-nightly.yml/runs" in path for path in client.requests)

    status = status_for(site, 7)
    assert status["degraded"] is True
    assert status["warnings"] == [expected_warning]
    assert "npu_nightly" in status["workflows"]
    assert status["health"]["summary"]["npu_nightly"]["total_runs"] == 0
    assert status["health"]["summary"]["npu_nightly"]["latest"] is None
    assert daily_for(status, "2026-12-23")["workflows"]["npu_nightly"]["runs"] == []
    assert status["jobs_detail_coverage"] == {
        "with_jobs": 1,
        "completed": 1,
        "failed_fetches": 1,
        "missing_logs": 0,
        "unparsed_logs": 0,
        "logs_fetched": 0,
        "logs_cached": 0,
        "jobs_total": 2,
    }
    # The build line is unaffected; the failed line has no run details.
    runs_dir = site / "api" / "nightly-ci" / "runs"
    assert sorted(path.name for path in runs_dir.iterdir()) == [
        f"{BUILD_RUN_ID}.json"
    ]
    assert run_detail_for(site, BUILD_RUN_ID)["workflow_id"] == "npu_image"
    assert str(NPU_RUN_ID) not in json.dumps(status)


def test_job_fetch_failure_records_warning_and_keeps_run_without_jobs(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client(
        job_errors={BUILD_RUN_ID: GitHubApiError("jobs boom", status_code=502)}
    )

    summary, site, _ = run_collect(client, config, tmp_path)

    expected_warning = {
        "code": "JOB_FETCH_FAILED",
        "message": (
            "Failed to fetch jobs for run 52000000001 on line 'npu_image': "
            "GitHubApiError: jobs boom"
        ),
        "source": "npu_image",
        "at": NOW_ISO,
    }
    assert summary.warnings == [expected_warning]
    assert summary.degraded is True
    assert summary.lines == EXPECTED_LINES
    # The run itself was fetched and stays in outputs with an empty job list;
    # the npu_nightly run is collected normally.
    assert summary.runs == 2
    assert summary.jobs == 9
    assert summary.logs_fetched == 4
    assert summary.log_errors == 0

    status = status_for(site, 7)
    assert status["degraded"] is True
    assert status["warnings"] == [expected_warning]
    assert status["jobs_detail_coverage"] == {
        "with_jobs": 1,
        "completed": 2,
        "failed_fetches": 1,
        "missing_logs": 0,
        "unparsed_logs": 0,
        "logs_fetched": 4,
        "logs_cached": 0,
        "jobs_total": 9,
    }
    build_detail = run_detail_for(site, BUILD_RUN_ID)
    assert build_detail["workflow_id"] == "npu_image"
    assert build_detail["jobs"] == []
    daily = daily_for(status, "2026-12-22")["workflows"]["npu_image"]
    assert daily["run_count"] == 1
    assert daily["runs"][0]["run_id"] == BUILD_RUN_ID
    assert daily["runs"][0]["valid"] is False
    assert daily["runs"][0]["jobs"] == []
    assert daily["jobs_total"] == 0
    assert status["health"]["summary"]["npu_image"]["total_runs"] == 0

    # npu_nightly still has all of its job detail and parsed logs.
    assert len(run_detail_for(site, NPU_RUN_ID)["jobs"]) == 9
    failed = jobs_by_id(run_detail_for(site, NPU_RUN_ID))[NPU_FAILED_JOB_ID]
    assert failed["tests_passed"] == 9
    assert failed["tests_total"] == 10


def test_run_without_an_id_is_skipped_with_warning(
    config: NightlyConfig, tmp_path: Path
) -> None:
    record = npu_run_records()[2]
    assert record["event"] == "schedule"
    del record["id"]
    client = make_client(
        runs_by_workflow={"nightly-test-npu.yml": [record]},
        jobs_by_run={},
        logs={},
    )

    summary, site, _ = run_collect(client, config, tmp_path)

    expected_warning = {
        "code": "RUN_ID_MISSING",
        "message": "Skipped run without an id on line 'npu_nightly'",
        "source": "npu_nightly",
        "at": NOW_ISO,
    }
    assert summary.warnings == [expected_warning]
    assert summary.degraded is True
    assert summary.lines == EXPECTED_LINES
    assert summary.runs == 0
    assert summary.jobs == 0
    # No job endpoint can be called for a run without an id.
    assert not any(path.endswith("/jobs") for path in client.requests)
    status = status_for(site, 7)
    assert status["degraded"] is True
    assert status["warnings"] == [expected_warning]
    assert status["jobs_detail_coverage"] == {
        "with_jobs": 0,
        "completed": 0,
        "failed_fetches": 0,
        "missing_logs": 0,
        "unparsed_logs": 0,
        "logs_fetched": 0,
        "logs_cached": 0,
        "jobs_total": 0,
    }
    assert not (site / "api" / "nightly-ci" / "runs").exists()


def test_unexpected_log_fetcher_failure_keeps_jobs_and_warns(
    config: NightlyConfig,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    npu_only = replace(config, lines=(config.line("npu_nightly"),))
    client = make_client(
        runs_by_workflow={"nightly-test-npu.yml": npu_run_records()},
        jobs_by_run={NPU_RUN_ID: npu_job_records()},
        logs={},
    )

    def failing_fetch_logs(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("log backend down")

    monkeypatch.setattr(service, "fetch_logs", failing_fetch_logs)

    summary, site, _ = run_collect(client, npu_only, tmp_path)

    expected_warning = {
        "code": "LOG_FETCH_FAILED",
        "message": (
            "Failed to fetch logs for line 'npu_nightly': "
            "RuntimeError: log backend down"
        ),
        "source": "npu_nightly",
        "at": NOW_ISO,
    }
    assert summary.warnings == [expected_warning]
    assert summary.degraded is True
    assert summary.log_errors == 1
    assert summary.logs_fetched == 0
    assert summary.logs_cached == 0
    assert summary.runs == 1
    assert summary.jobs == 9

    status = status_for(site, 7)
    assert status["degraded"] is True
    assert status["warnings"] == [expected_warning]
    assert status["jobs_detail_coverage"] == {
        "with_jobs": 1,
        "completed": 1,
        "failed_fetches": 0,
        "missing_logs": 1,
        "unparsed_logs": 0,
        "logs_fetched": 0,
        "logs_cached": 0,
        "jobs_total": 9,
    }
    # Job conclusions and links survive a line-level log failure; test fields
    # stay unknown because no log was parsed.
    detail = run_detail_for(site, NPU_RUN_ID)
    assert len(detail["jobs"]) == 9
    jobs = jobs_by_id(detail)
    failed = jobs[NPU_FAILED_JOB_ID]
    assert failed["conclusion"] == "failure"
    assert failed["html_url"] == (
        "https://github.com/sgl-project/sglang/actions/runs/"
        f"{NPU_RUN_ID}/job/{NPU_FAILED_JOB_ID}"
    )
    assert failed["tests_passed"] is None
    assert failed["tests_total"] is None
    assert failed["tests"] == []
    assert failed["failed_files"] == []
    assert failed["log_available"] is False
    assert failed["log_parsed"] is False
    assert all(job["tests_passed"] is None for job in detail["jobs"])


# --- bounded log fetching (smoke/debug option) ------------------------------


def test_max_log_jobs_caps_each_line_and_publishes_a_capped_warning(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client()

    summary, site, data = run_collect(client, config, tmp_path, max_log_jobs=2)

    assert summary.runs == 2
    assert summary.jobs == 11
    assert summary.logs_fetched == 2
    assert summary.logs_cached == 0
    assert summary.log_errors == 0
    assert summary.degraded is True
    assert [warning["code"] for warning in summary.warnings] == ["LOG_FETCH_CAPPED"]
    warning = summary.warnings[0]
    assert warning["source"] == "npu_nightly"
    assert warning["at"] == NOW_ISO
    assert "capped at 2 job(s) per line" in warning["message"]
    assert "2 of 4 eligible job logs" in warning["message"]
    # The newest run's eligible jobs win: the failed and successful test jobs.
    assert client.downloads == [NPU_FAILED_JOB_ID, NPU_SUCCESS_JOB_ID]

    status = status_for(site, 7)
    assert status["degraded"] is True
    assert status["warnings"] == [warning]
    assert status["jobs_detail_coverage"] == {
        "with_jobs": 2,
        "completed": 2,
        "failed_fetches": 0,
        "missing_logs": 0,
        "unparsed_logs": 0,
        "logs_fetched": 2,
        "logs_cached": 0,
        "jobs_total": 11,
    }
    detail = jobs_by_id(run_detail_for(site, NPU_RUN_ID))
    failed = detail[NPU_FAILED_JOB_ID]
    assert failed["tests_passed"] == 9
    assert failed["tests_total"] == 10
    assert failed["failed_files"] == [
        {"file": FAILED_TEST_FILE, "exit_code": 137, "timeout_seconds": None}
    ]
    assert detail[NPU_SUCCESS_JOB_ID]["tests_passed"] == 30
    # Jobs beyond the cap are not warnings, not errors, and never become zero.
    for job_id in (NPU_MULTI_NODE_JOB_ID, NPU_ACCURACY_EVEN_JOB_ID):
        capped = detail[job_id]
        assert capped["tests_passed"] is None
        assert capped["tests_total"] is None
        assert capped["failed_files"] == []
        assert capped["log_available"] is False
        assert capped["log_parsed"] is False
    assert "LOG_UNPARSED" not in json.dumps(status["warnings"])
    daily = daily_for(status, "2026-12-23")["workflows"]["npu_nightly"]
    assert daily["tests_passed"] == 39
    assert daily["tests_total"] == 40
    assert daily["tests_known_jobs"] == 2
    assert daily["tests_unknown_jobs"] == 3

    # The same cap selection is reused from cache on a second call; cache hits
    # count toward the cap and the capped warning remains (the snapshot is still
    # partial).
    second = collect_nightly(client, config, site, data, NOW, max_log_jobs=2)
    assert second.logs_fetched == 0
    assert second.logs_cached == 2
    assert second.log_errors == 0
    assert second.degraded is True
    assert [warning["code"] for warning in second.warnings] == ["LOG_FETCH_CAPPED"]
    assert client.downloads == [NPU_FAILED_JOB_ID, NPU_SUCCESS_JOB_ID]
    status2 = status_for(site, 7)
    assert status2["jobs_detail_coverage"]["logs_fetched"] == 0
    assert status2["jobs_detail_coverage"]["logs_cached"] == 2


def test_max_log_jobs_zero_skips_all_logs_and_keeps_job_conclusions(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client()

    summary, site, _ = run_collect(client, config, tmp_path, max_log_jobs=0)

    assert client.downloads == []
    assert summary.logs_fetched == 0
    assert summary.logs_cached == 0
    assert summary.log_errors == 0
    assert summary.degraded is True
    assert [warning["code"] for warning in summary.warnings] == ["LOG_FETCH_CAPPED"]
    warning = summary.warnings[0]
    assert "capped at 0 job(s) per line" in warning["message"]
    assert "4 of 4 eligible job logs" in warning["message"]
    assert warning["source"] == "npu_nightly"

    status = status_for(site, 7)
    assert status["degraded"] is True
    assert status["jobs_detail_coverage"] == {
        "with_jobs": 2,
        "completed": 2,
        "failed_fetches": 0,
        "missing_logs": 0,
        "unparsed_logs": 0,
        "logs_fetched": 0,
        "logs_cached": 0,
        "jobs_total": 11,
    }
    detail = jobs_by_id(run_detail_for(site, NPU_RUN_ID))
    assert detail[NPU_FAILED_JOB_ID]["conclusion"] == "failure"
    assert detail[NPU_FAILED_JOB_ID]["html_url"] is not None
    assert all(job["tests_passed"] is None for job in detail.values())
    assert all(job["tests_total"] is None for job in detail.values())
    assert "LOG_UNPARSED" not in json.dumps(status["warnings"])


def test_max_log_jobs_at_or_above_eligible_count_is_not_degraded(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client()

    summary, site, _ = run_collect(client, config, tmp_path, max_log_jobs=4)

    assert summary.logs_fetched == 4
    assert summary.degraded is False
    assert summary.warnings == []
    assert status_for(site, 7)["degraded"] is False


# --- overrides and validation ------------------------------------------------


def test_overrides_control_backfill_since_and_log_workers(
    config: NightlyConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Local dates: 12-09 (outside the 14-day window), 12-20, and 12-24 (today).
    runs = [
        scheduled_run_record(6000, "2026-12-09T00:00:00Z"),
        scheduled_run_record(6001, "2026-12-19T16:00:00Z"),
        scheduled_run_record(6002, "2026-12-23T16:00:00Z"),
    ]
    client = make_client(
        runs_by_workflow={"nightly-test-npu.yml": runs},
        jobs_by_run={},
        logs={},
    )

    captured: list[dict[str, Any]] = []
    real_fetch_logs = service.fetch_logs

    def spy(
        client_arg: Any,
        line: Any,
        jobs: Any,
        runs_by_id: Any,
        store: Any,
        now: Any,
        recent_days: int,
        tz: Any,
        max_workers: int = 3,
        max_jobs: int | None = None,
    ) -> Any:
        captured.append(
            {
                "line_id": line.id,
                "recent_days": recent_days,
                "tz": tz,
                "now": now,
                "max_workers": max_workers,
                "max_jobs": max_jobs,
            }
        )
        return real_fetch_logs(
            client_arg,
            line,
            jobs,
            runs_by_id,
            store,
            now,
            recent_days,
            tz,
            max_workers=max_workers,
            max_jobs=max_jobs,
        )

    monkeypatch.setattr(service, "fetch_logs", spy)

    # Defaults: backfill 14 days covers local 12-11..12-24, so 12-20 and 12-24
    # are fetched; 12-09 is outside, and fetch_logs uses the config workers.
    summary, site, _ = run_collect(client, config, tmp_path / "default")
    assert summary.runs == 2
    assert summary.jobs == 0
    assert summary.warnings == []
    assert len(captured) == len(EXPECTED_LINES)
    assert {call["max_workers"] for call in captured} == {config.log_max_workers}
    assert {call["max_jobs"] for call in captured} == {None}
    assert {call["recent_days"] for call in captured} == {
        config.file_level_recent_days
    }
    assert {str(call["tz"]) for call in captured} == {config.timezone}
    assert {call["now"] for call in captured} == {NOW}
    status = status_for(site, 14)
    assert run_ids_for(status, "2026-12-20") == [6001]
    assert run_ids_for(status, "2026-12-24") == [6002]
    assert status["config"]["backfill_days"] == 14

    # backfill_days=2 narrows the fetch start to local 12-23 (12-22T16:00Z), so
    # only the run created on local 12-24 remains; max_workers overrides the
    # config concurrency.
    captured.clear()
    summary2, site2, _ = run_collect(
        client,
        config,
        tmp_path / "narrow",
        backfill_days=2,
        max_workers=5,
    )
    assert summary2.runs == 1
    assert {call["max_workers"] for call in captured} == {5}
    assert {call["recent_days"] for call in captured} == {
        config.file_level_recent_days
    }
    status2 = status_for(site2, 14)
    assert run_ids_for(status2, "2026-12-20") == []
    assert run_ids_for(status2, "2026-12-24") == [6002]
    # The effective config published for both windows records the override.
    for days in (7, 14):
        effective = status_for(site2, days)
        assert effective["config"] == {
            "windows": [7, 14],
            "backfill_days": 2,
            "file_level_recent_days": 7,
            "log_max_workers": 3,
            "events": ["schedule"],
        }
        assert effective["days"] == days

    # A backfill larger than the largest window never fetches runs before the
    # 14-day window start (local 12-11), so the 12-09 run stays excluded; the
    # published effective config records the clamped 14-day backfill actually
    # used.
    summary3, site3, _ = run_collect(
        client, config, tmp_path / "wide", backfill_days=30
    )
    assert summary3.runs == 2
    assert status_for(site3, 7)["config"]["backfill_days"] == 14


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"backfill_days": 0}, "backfill_days"),
        ({"backfill_days": -1}, "backfill_days"),
        ({"backfill_days": True}, "backfill_days"),
        ({"max_workers": 0}, "max_workers"),
        ({"max_workers": -3}, "max_workers"),
        ({"max_workers": False}, "max_workers"),
        ({"max_log_jobs": -1}, "max_log_jobs"),
        ({"max_log_jobs": True}, "max_log_jobs"),
        ({"max_log_jobs": False}, "max_log_jobs"),
    ],
)
def test_invalid_overrides_are_rejected_before_any_fetch(
    config: NightlyConfig,
    tmp_path: Path,
    kwargs: dict[str, Any],
    match: str,
) -> None:
    client = make_client()

    with pytest.raises(ValueError, match=match):
        collect_nightly(
            client, config, tmp_path / "site", tmp_path / "data", NOW, **kwargs
        )

    assert client.requests == []
    assert not (tmp_path / "site").exists()
    assert not (tmp_path / "data").exists()


def test_naive_now_is_rejected(config: NightlyConfig, tmp_path: Path) -> None:
    client = make_client()

    with pytest.raises(ValueError, match="now"):
        collect_nightly(
            client,
            config,
            tmp_path / "site",
            tmp_path / "data",
            datetime(2026, 12, 24, 12, 0, 0),
        )

    assert client.requests == []


# --- excluded jobs, parse isolation, and slot coverage ----------------------


def test_excluded_analysis_and_recommendation_jobs_are_not_collected_or_rendered(
    config: NightlyConfig, tmp_path: Path
) -> None:
    run_id = 7002
    job_ids = [16100000001 + index for index in range(9)]
    names = [
        "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
        "pr-test-npu / Analyze failure report",
        (
            "pr-test-npu / Analyze failure report / "
            "cross-reference failures with recommendations"
        ),
        "Recommend tests from coverage",
        "pr-test-npu / recommend-tests-from-coverage",
        "pr-test-npu / check-all-jobs",
        "pr-test-npu / pr-gate",
        "set-image-config",
        "release-docker / build amd64-a3",
    ]
    job_records: list[dict[str, Any]] = []
    for index, (job_id, name) in enumerate(zip(job_ids, names)):
        job_records.append(
            {
                "id": job_id,
                "run_id": run_id,
                "run_attempt": 1,
                "name": name,
                "status": "completed",
                "conclusion": "success",
                "created_at": f"2026-12-23T16:00:{index + 10:02d}Z",
                "started_at": f"2026-12-23T16:00:{index + 10:02d}Z",
                "completed_at": f"2026-12-23T16:0{index + 1}:00Z",
                "labels": ["self-hosted", "linux-aarch64-a3-2-"],
                "runner_name": f"linux-aarch64-a3-2-runner-{index + 1:02d}",
                "html_url": (
                    "https://github.com/sgl-project/sglang/actions/runs/"
                    f"{run_id}/job/{job_id}"
                ),
            }
        )
    client = make_client(
        runs_by_workflow={
            "nightly-test-npu.yml": [
                scheduled_run_record(run_id, "2026-12-23T16:00:00Z")
            ]
        },
        jobs_by_run={run_id: job_records},
        logs={job_ids[0]: SUCCESS_LOG},
    )

    summary, site, _ = run_collect(client, config, tmp_path)

    assert summary.jobs == 5
    assert summary.logs_fetched == 1
    assert client.downloads == [job_ids[0]]
    assert summary.warnings == []

    detail = run_detail_for(site, run_id)
    assert [job["id"] for job in detail["jobs"]] == [
        job_ids[0],
        job_ids[5],
        job_ids[6],
        job_ids[7],
        job_ids[8],
    ]
    assert [job["name"] for job in detail["jobs"]] == [
        names[0],
        names[5],
        names[6],
        names[7],
        names[8],
    ]
    detail_json = json.dumps(detail)
    for excluded_index in (1, 2, 3, 4):
        assert str(job_ids[excluded_index]) not in detail_json
        assert names[excluded_index] not in detail_json

    status = status_for(site, 7)
    assert str(job_ids[1]) not in json.dumps(status)
    assert str(job_ids[2]) not in json.dumps(status)
    assert str(job_ids[3]) not in json.dumps(status)
    assert str(job_ids[4]) not in json.dumps(status)
    daily = daily_for(status, "2026-12-24")["workflows"]["npu_nightly"]
    assert daily["run_count"] == 1
    assert daily["jobs_total"] == 5
    assert daily["jobs_passed"] == 5
    assert daily["jobs_failed"] == 0
    assert daily["tests_passed"] == 30
    assert daily["tests_total"] == 30
    assert daily["tests_known_jobs"] == 1
    assert daily["tests_unknown_jobs"] == 0
    assert [job["id"] for job in daily["runs"][0]["jobs"]] == [
        job_ids[0],
        job_ids[5],
        job_ids[6],
        job_ids[7],
        job_ids[8],
    ]

    # The excluded names never become matrix rows; gate/config/build rows are
    # never matrix rows either, so only the real suite row remains.
    rows = [
        row for row in status["job_status_matrix"]["rows"] if row["line_id"] == "npu_nightly"
    ]
    assert [row["suite"] for row in rows] == ["nightly-test-1-npu-a3"]
    cell = cell_for(rows[0], "2026-12-24")
    assert cell["job_ids"] == [job_ids[0]]
    assert cell["tests_passed"] == 30
    assert cell["tests_total"] == 30


def test_parser_exception_is_isolated_per_job_and_warns(
    config: NightlyConfig,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = make_client(
        logs={
            NPU_FAILED_JOB_ID: "BOOM",
            NPU_SUCCESS_JOB_ID: SUCCESS_LOG,
            NPU_MULTI_NODE_JOB_ID: FAILED_LOG,
            NPU_ACCURACY_EVEN_JOB_ID: SUCCESS_LOG,
        }
    )
    real_parse_log = service.parse_log

    def flaky_parse_log(text: str) -> Any:
        if text == "BOOM":
            raise ValueError("pathological log")
        return real_parse_log(text)

    monkeypatch.setattr(service, "parse_log", flaky_parse_log)

    summary, site, _ = run_collect(client, config, tmp_path)

    expected_warning = {
        "code": "LOG_PARSE_FAILED",
        "message": (
            "Failed to parse log for job 14000000002 "
            "(nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)): "
            "ValueError: pathological log; test fields stay unknown"
        ),
        "source": f"npu_nightly/run/{NPU_RUN_ID}",
        "at": NOW_ISO,
    }
    assert summary.warnings == [expected_warning]
    assert summary.degraded is True
    assert summary.log_errors == 0
    assert summary.logs_fetched == 4
    assert summary.jobs == 11

    status = status_for(site, 7)
    assert status["degraded"] is True
    assert status["warnings"] == [expected_warning]
    assert status["jobs_detail_coverage"]["missing_logs"] == 0
    assert status["jobs_detail_coverage"]["unparsed_logs"] == 0

    jobs = jobs_by_id(run_detail_for(site, NPU_RUN_ID))
    failed = jobs[NPU_FAILED_JOB_ID]
    assert failed["conclusion"] == "failure"
    assert failed["tests_passed"] is None
    assert failed["tests_total"] is None
    assert failed["tests"] == []
    assert failed["failed_files"] == []
    assert failed["parse_warnings"] == []
    # The raw log was fetched; only parsing failed.
    assert failed["log_available"] is True
    assert failed["log_parsed"] is False
    # Other jobs still parsed normally.
    assert jobs[NPU_SUCCESS_JOB_ID]["tests_passed"] == 30
    assert jobs[NPU_ACCURACY_EVEN_JOB_ID]["tests_passed"] == 30
    assert jobs[NPU_MULTI_NODE_JOB_ID]["tests_passed"] == 9
    assert (site / "api" / "nightly-ci" / "runs" / f"{NPU_RUN_ID}.json").is_file()

    daily = daily_for(status, "2026-12-23")["workflows"]["npu_nightly"]
    assert daily["tests_known_jobs"] == 3
    assert daily["tests_unknown_jobs"] == 2
    assert daily["tests_passed"] == 69
    assert daily["tests_total"] == 70
    # The failed-parse job is not double-counted as LOG_UNPARSED.
    assert "LOG_UNPARSED" not in json.dumps(status["warnings"])


def test_collect_nightly_reports_slot_coverage_for_summary_matrix_and_days(
    config: NightlyConfig, tmp_path: Path
) -> None:
    client = make_client()

    _, site, _ = run_collect(client, config, tmp_path)

    status7 = status_for(site, 7)
    status14 = status_for(site, 14)
    npu7 = status7["health"]["summary"]["npu_nightly"]["slot_coverage"]
    npu7_missed = [
        {"scheduled_at": f"2026-12-{day:02d}T16:00:00Z", "local_date": f"2026-12-{day + 1:02d}"}
        for day in (17, 18, 19, 20, 21, 23)
    ]
    assert npu7 == {
        "expected": 7,
        "met": 1,
        "missed": 6,
        "pending": 0,
        "missed_slots": npu7_missed,
        "pending_slots": [],
    }
    assert status7["job_status_matrix"]["slot_coverage"]["npu_nightly"] == npu7
    npu14 = status14["health"]["summary"]["npu_nightly"]["slot_coverage"]
    assert (npu14["expected"], npu14["met"], npu14["missed"], npu14["pending"]) == (
        14,
        1,
        13,
        0,
    )
    assert len(npu14["missed_slots"]) == 13
    assert npu14["missed_slots"][0] == {
        "scheduled_at": "2026-12-10T16:00:00Z",
        "local_date": "2026-12-11",
    }

    # npu_nightly_pr has two slots/day and no runs in this fixture. The 14 local
    # dates give 28 expected slots: 27 missed and today's 16:00 slot pending.
    pr7 = status7["health"]["summary"]["npu_nightly_pr"]["slot_coverage"]
    assert (pr7["expected"], pr7["met"], pr7["missed"], pr7["pending"]) == (
        14,
        0,
        13,
        1,
    )
    assert pr7["pending_slots"] == [
        {"scheduled_at": "2026-12-24T08:00:00Z", "local_date": "2026-12-24"}
    ]
    assert status7["job_status_matrix"]["slot_coverage"]["npu_nightly_pr"] == pr7

    dec24_pr = daily_for(status7, "2026-12-24")["workflows"]["npu_nightly_pr"]
    assert dec24_pr["slot_coverage"] == {
        "expected": 2,
        "met": 0,
        "missed": 1,
        "pending": 1,
        "missed_slots": [
            {"scheduled_at": "2026-12-23T20:00:00Z", "local_date": "2026-12-24"}
        ],
        "pending_slots": [
            {"scheduled_at": "2026-12-24T08:00:00Z", "local_date": "2026-12-24"}
        ],
    }
    dec23_pr = daily_for(status7, "2026-12-23")["workflows"]["npu_nightly_pr"]
    assert dec23_pr["slot_coverage"] == {
        "expected": 2,
        "met": 0,
        "missed": 2,
        "pending": 0,
        "missed_slots": [
            {"scheduled_at": "2026-12-22T20:00:00Z", "local_date": "2026-12-23"},
            {"scheduled_at": "2026-12-23T08:00:00Z", "local_date": "2026-12-23"},
        ],
        "pending_slots": [],
    }

    # A run day reports its met slot; a day without a run still reports its
    # missed slot. In this fixture npu_nightly runs on local 12-23 and has no
    # run on 12-24.
    dec24_npu = daily_for(status7, "2026-12-24")["workflows"]["npu_nightly"]
    assert dec24_npu["run_count"] == 0
    assert dec24_npu["slot_coverage"] == {
        "expected": 1,
        "met": 0,
        "missed": 1,
        "pending": 0,
        "missed_slots": [
            {"scheduled_at": "2026-12-23T16:00:00Z", "local_date": "2026-12-24"}
        ],
        "pending_slots": [],
    }
    dec23_npu = daily_for(status7, "2026-12-23")["workflows"]["npu_nightly"]
    assert dec23_npu["run_count"] == 1
    assert dec23_npu["slot_coverage"] == {
        "expected": 1,
        "met": 1,
        "missed": 0,
        "pending": 0,
        "missed_slots": [],
        "pending_slots": [],
    }
