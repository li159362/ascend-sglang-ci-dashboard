from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from collector.common.github import GitHubApiError, GitHubClient
from collector.common.timeutil import parse_utc
from collector.nightly_ci.config import LineConfig, SlotConfig, load_config
from collector.nightly_ci.models import JobMeta, RunMeta
from collector.nightly_ci.source import fetch_line_runs, fetch_run_jobs

REPO_ROOT = Path(__file__).resolve().parents[3]
REPO_CONFIG = REPO_ROOT / "config" / "nightly_ci.yml"
GITHUB_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "github"
RUNS_FIXTURE = GITHUB_FIXTURES / "runs_npu_nightly.json"
JOBS_FIXTURE = GITHUB_FIXTURES / "jobs_npu_nightly.json"

TOKEN = "ghp_test_token"
API = "https://api.github.com"
RUN_ID = 51104596975
SINCE = parse_utc("2026-12-15T00:00:00Z")
UNTIL = parse_utc("2026-12-24T00:00:00Z")


def load_records(path: Path, key: str) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    records = payload[key]
    assert isinstance(records, list)
    assert payload["total_count"] == len(records)
    return records


@pytest.fixture
def npu_line() -> LineConfig:
    return load_config(REPO_CONFIG).line("npu_nightly")


@pytest.fixture
def custom_line() -> LineConfig:
    return LineConfig(
        id="custom_line",
        label="Custom Line",
        vendor="npu",
        kind="test",
        repo="example/other",
        workflow_file="custom-workflow.yml",
        expected_slots=(SlotConfig(cron="0 0 * * *", tz="UTC", grace_minutes=240),),
        conditional_jobs=(),
    )


def run_record(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "id": 1001,
        "run_number": 42,
        "run_attempt": 1,
        "workflow_id": 123456789,
        "path": ".github/workflows/nightly-test-npu.yml",
        "event": "schedule",
        "status": "completed",
        "conclusion": "success",
        "created_at": "2026-12-22T16:00:00Z",
        "run_started_at": "2026-12-22T16:00:05Z",
        "updated_at": "2026-12-22T18:00:00Z",
        "html_url": "https://github.com/sgl-project/sglang/actions/runs/1001",
        "head_sha": "aaaa0000bbbb1111cccc2222dddd3333eeee4444",
        "display_title": "Nightly Test (NPU)",
    }
    record.update(overrides)
    return record


class RecordingClient:
    """Fake client recording ``get_paginated`` calls; ``get_json`` must not be used."""

    def __init__(
        self,
        records: list[dict[str, Any]] | None = None,
        *,
        error: Exception | None = None,
    ) -> None:
        self.records = list(records or [])
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def get_paginated(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        per_page: int = 100,
    ) -> list[dict[str, Any]]:
        self.calls.append({"path": path, "params": params, "per_page": per_page})
        if self.error is not None:
            raise self.error
        return list(self.records)

    def get_json(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("source must use get_paginated for list endpoints")


class FakeResponse:
    def __init__(self, payload: Any, *, headers: dict[str, str] | None = None) -> None:
        self.status_code = 200
        self._payload = payload
        self.headers = headers or {}

    def json(self) -> Any:
        return self._payload


class FakeSession:
    def __init__(self, *responses: FakeResponse) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        if not self._responses:
            raise AssertionError(f"unexpected request to {url}")
        return self._responses.pop(0)


# --- fixtures ---------------------------------------------------------------


def test_runs_fixture_is_github_shaped() -> None:
    records = load_records(RUNS_FIXTURE, "workflow_runs")

    assert [record["event"] for record in records] == [
        "workflow_dispatch",
        "pull_request",
        "schedule",
        "schedule",
    ]
    required = {
        "id",
        "name",
        "display_title",
        "run_number",
        "run_attempt",
        "path",
        "event",
        "status",
        "conclusion",
        "head_sha",
        "created_at",
        "run_started_at",
        "updated_at",
        "html_url",
    }
    for record in records:
        assert required <= set(record)
        assert record["path"] == ".github/workflows/nightly-test-npu.yml"

    scheduled = [record for record in records if record["event"] == "schedule"]
    assert len(scheduled) == 2
    assert any(parse_utc(record["created_at"]) < SINCE for record in scheduled)
    assert any(SINCE <= parse_utc(record["created_at"]) <= UNTIL for record in scheduled)

    non_scheduled = [record for record in records if record["event"] != "schedule"]
    assert {record["event"] for record in non_scheduled} == {
        "pull_request",
        "workflow_dispatch",
    }
    for record in non_scheduled:
        assert SINCE <= parse_utc(record["created_at"]) <= UNTIL


def test_jobs_fixture_is_github_shaped() -> None:
    records = load_records(JOBS_FIXTURE, "jobs")
    required = {
        "id",
        "run_id",
        "name",
        "status",
        "conclusion",
        "created_at",
        "started_at",
        "completed_at",
        "labels",
        "runner_name",
        "html_url",
    }
    for record in records:
        assert required <= set(record)
        assert record["run_id"] == RUN_ID
        assert isinstance(record["name"], str)
        assert isinstance(record["labels"], list)
        assert all(isinstance(label, str) for label in record["labels"])

    names = [record["name"] for record in records]
    assert "set-image-config" in names
    assert "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)" in names
    assert "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (1)" in names
    assert any(name.startswith("multi-node-poc (") for name in names)
    assert any(name.startswith("multi-node-poc-accuracy-odd-day") for name in names)
    assert any(name.startswith("multi-node-poc-accuracy-even-day") for name in names)
    assert "build amd64-a3" in names
    assert "merge multi-arch manifest" in names
    assert "pr-test-npu / pr-gate" in names


# --- fetch_line_runs --------------------------------------------------------


def test_fetch_line_runs_keeps_only_in_window_scheduled_runs(npu_line: LineConfig) -> None:
    client = RecordingClient(load_records(RUNS_FIXTURE, "workflow_runs"))

    runs = fetch_line_runs(client, npu_line, SINCE, UNTIL)

    assert [run.run_id for run in runs] == [51104596975]
    assert all(isinstance(run, RunMeta) for run in runs)
    assert runs[0].event == "schedule"
    assert len(client.calls) == 1
    assert client.calls[0]["path"] == (
        "/repos/sgl-project/sglang/actions/workflows/nightly-test-npu.yml/runs"
    )


def test_fetch_line_runs_bounds_api_query_to_schedule_runs_since_window(
    npu_line: LineConfig,
) -> None:
    # Real workflows can hold tens of thousands of PR-triggered runs
    # (pr-test.yml had 40,000 at smoke time); paging all history would be slow
    # and hit rate limits. The API query must narrow to schedule runs created
    # at/after the window start, while local filtering still enforces event and
    # the inclusive [since, until] window.
    client = RecordingClient()

    assert fetch_line_runs(client, npu_line, SINCE, UNTIL) == []

    assert client.calls[0]["params"] == {
        "event": "schedule",
        "created": ">=2026-12-15T00:00:00Z",
    }
    assert client.calls[0]["per_page"] == 100


def test_fetch_line_runs_maps_run_fields_and_timestamps(npu_line: LineConfig) -> None:
    records = load_records(RUNS_FIXTURE, "workflow_runs")

    runs = fetch_line_runs(RecordingClient(records), npu_line, SINCE, UNTIL)

    run = runs[0]
    assert run.line_id == "npu_nightly"
    assert run.run_id == 51104596975
    assert run.run_number == 2276
    assert run.workflow_file == "nightly-test-npu.yml"
    assert run.status == "completed"
    assert run.conclusion == "failure"
    assert run.event == "schedule"
    assert run.created_at == datetime(2026, 12, 22, 16, 6, 6, tzinfo=timezone.utc)
    assert isinstance(run.created_at, datetime)
    assert run.created_at.tzinfo is timezone.utc
    assert run.run_started_at == parse_utc("2026-12-22T16:06:12Z")
    assert run.updated_at == parse_utc("2026-12-23T04:21:19Z")
    assert run.html_url == "https://github.com/sgl-project/sglang/actions/runs/51104596975"
    assert run.head_sha == "c23de43b2f8a4c6d9e1a7b3c5d8e0f2a4b6c8d1e"
    assert run.display_title == "Nightly Test (NPU)"
    assert run.run_attempt == 1


def test_fetch_line_runs_sorts_ascending_by_created_at(npu_line: LineConfig) -> None:
    records = [
        run_record(id=30, created_at="2026-12-22T16:06:06Z"),
        run_record(id=31, event="pull_request", created_at="2026-12-23T09:19:06Z"),
        run_record(id=32, created_at="2026-12-20T16:00:00Z"),
        run_record(id=33, created_at="2026-12-21T16:00:00Z"),
    ]

    runs = fetch_line_runs(RecordingClient(records), npu_line, SINCE, UNTIL)

    assert [run.run_id for run in runs] == [32, 33, 30]
    created = [run.created_at for run in runs]
    assert all(value is not None for value in created)
    assert created == sorted(created)


def test_fetch_line_runs_window_is_inclusive_and_skips_missing_created_at(
    npu_line: LineConfig,
) -> None:
    missing_created_at = {
        key: value for key, value in run_record(id=15).items() if key != "created_at"
    }
    records = [
        run_record(id=10, created_at="2026-12-15T00:00:00Z"),
        run_record(id=11, created_at="2026-12-14T23:59:59Z"),
        run_record(id=12, created_at="2026-12-24T00:00:00Z"),
        run_record(id=13, created_at="2026-12-24T00:00:01Z"),
        run_record(id=14, created_at=None),
        missing_created_at,
    ]

    runs = fetch_line_runs(RecordingClient(records), npu_line, SINCE, UNTIL)

    assert [run.run_id for run in runs] == [10, 12]


def test_fetch_line_runs_skips_missing_or_non_schedule_event(npu_line: LineConfig) -> None:
    records = [
        {"id": 18, "created_at": "2026-12-22T16:00:00Z"},
        run_record(id=19, event="workflow_call", created_at="2026-12-22T16:00:00Z"),
        run_record(id=20, event="schedule", created_at="2026-12-22T16:00:00Z"),
    ]

    runs = fetch_line_runs(RecordingClient(records), npu_line, SINCE, UNTIL)

    assert [run.run_id for run in runs] == [20]


def test_fetch_line_runs_parses_offset_timestamps_to_utc(npu_line: LineConfig) -> None:
    record = run_record(id=60, created_at="2026-12-23T00:06:06+08:00")

    runs = fetch_line_runs(RecordingClient([record]), npu_line, SINCE, UNTIL)

    assert runs[0].created_at == datetime(2026, 12, 22, 16, 6, 6, tzinfo=timezone.utc)
    assert runs[0].created_at is not None
    assert runs[0].created_at.tzinfo is timezone.utc


def test_fetch_line_runs_maps_missing_fields_to_none(npu_line: LineConfig) -> None:
    minimal = {"id": 40, "event": "schedule", "created_at": "2026-12-22T16:06:06Z"}
    without_id = {"event": "schedule", "created_at": "2026-12-22T16:06:06Z"}

    runs = fetch_line_runs(RecordingClient([minimal, without_id]), npu_line, SINCE, UNTIL)

    assert [run.run_id for run in runs] == [40, None]
    first = runs[0]
    assert first.line_id == "npu_nightly"
    assert first.run_number is None
    assert first.workflow_file == "nightly-test-npu.yml"
    assert first.status is None
    assert first.conclusion is None
    assert first.run_started_at is None
    assert first.updated_at is None
    assert first.html_url is None
    assert first.head_sha is None
    assert first.display_title is None
    assert first.run_attempt is None
    assert runs[1].run_id is None
    assert runs[1].created_at == parse_utc("2026-12-22T16:06:06Z")


def test_fetch_line_runs_workflow_file_comes_from_line_config(npu_line: LineConfig) -> None:
    record = run_record(id=41, path=".github/workflows/some-other-workflow.yml")

    runs = fetch_line_runs(RecordingClient([record]), npu_line, SINCE, UNTIL)

    assert runs[0].workflow_file == "nightly-test-npu.yml"


@pytest.mark.parametrize(
    ("line_id", "workflow_file"),
    [
        ("npu_nightly", "nightly-test-npu.yml"),
        ("npu_nightly_pr", "nightly-pr-test-npu.yml"),
        ("npu_image", "release-docker-npu-nightly.yml"),
        ("nv_pr", "pr-test.yml"),
        ("nv_nightly", "nightly-test-nvidia.yml"),
        ("nv_weekly", "weekly-test-nvidia.yml"),
    ],
)
def test_fetch_line_runs_uses_configured_workflow_file_in_api_path(
    line_id: str, workflow_file: str
) -> None:
    line = load_config(REPO_CONFIG).line(line_id)
    client = RecordingClient()

    assert fetch_line_runs(client, line, SINCE, UNTIL) == []
    assert [call["path"] for call in client.calls] == [
        f"/repos/{line.repo}/actions/workflows/{workflow_file}/runs"
    ]


def test_fetch_line_runs_returns_empty_list_when_client_has_no_runs(
    npu_line: LineConfig,
) -> None:
    assert fetch_line_runs(RecordingClient([]), npu_line, SINCE, UNTIL) == []


def test_fetch_line_runs_paginates_across_pages_and_sorts(npu_line: LineConfig) -> None:
    page_one = [
        run_record(id=101, created_at="2026-12-22T16:06:06Z"),
        run_record(id=102, created_at="2026-12-01T16:00:00Z"),
    ]
    page_two = [
        run_record(id=103, event="pull_request", created_at="2026-12-23T09:19:06Z"),
        run_record(id=104, created_at="2026-12-21T16:00:00Z"),
    ]
    next_url = (
        f"{API}/repos/sgl-project/sglang/actions/workflows/nightly-test-npu.yml/runs"
        "?page=2&per_page=100"
    )
    session = FakeSession(
        FakeResponse(
            {"total_count": 4, "workflow_runs": page_one},
            headers={"Link": f'<{next_url}>; rel="next"'},
        ),
        FakeResponse({"total_count": 4, "workflow_runs": page_two}),
    )
    client = GitHubClient(TOKEN, session=session)

    runs = fetch_line_runs(client, npu_line, SINCE, UNTIL)

    assert [run.run_id for run in runs] == [104, 101]
    assert len(session.calls) == 2
    assert session.calls[0]["url"] == (
        f"{API}/repos/sgl-project/sglang/actions/workflows/nightly-test-npu.yml/runs"
    )
    assert session.calls[0]["params"] == {
        "event": "schedule",
        "created": ">=2026-12-15T00:00:00Z",
        "per_page": 100,
    }
    assert session.calls[1]["url"] == next_url
    assert session.calls[1]["params"] is None


def test_fetch_line_runs_propagates_malformed_timestamp_errors(npu_line: LineConfig) -> None:
    client = RecordingClient([run_record(id=70, created_at="not-a-timestamp")])

    with pytest.raises(ValueError):
        fetch_line_runs(client, npu_line, SINCE, UNTIL)


@pytest.mark.parametrize(
    "error",
    [RuntimeError("boom"), GitHubApiError("rate limited", status_code=403)],
    ids=["runtime", "github-api"],
)
def test_fetch_line_runs_propagates_client_errors(
    npu_line: LineConfig, error: Exception
) -> None:
    client = RecordingClient(error=error)

    with pytest.raises(type(error)) as excinfo:
        fetch_line_runs(client, npu_line, SINCE, UNTIL)

    assert excinfo.value is error


# --- fetch_run_jobs ---------------------------------------------------------


def test_fetch_run_jobs_uses_run_jobs_endpoint_with_latest_filter(npu_line: LineConfig) -> None:
    client = RecordingClient(load_records(JOBS_FIXTURE, "jobs"))

    jobs = fetch_run_jobs(client, npu_line, RUN_ID)

    assert len(jobs) == 9
    assert len(client.calls) == 1
    assert client.calls[0]["path"] == (
        f"/repos/sgl-project/sglang/actions/runs/{RUN_ID}/jobs"
    )
    assert client.calls[0]["params"] == {"filter": "latest"}


def test_fetch_run_jobs_maps_fixture_jobs(npu_line: LineConfig) -> None:
    records = load_records(JOBS_FIXTURE, "jobs")

    jobs = fetch_run_jobs(RecordingClient(records), npu_line, RUN_ID)

    assert [job.name for job in jobs] == [record["name"] for record in records]
    assert all(isinstance(job, JobMeta) for job in jobs)
    assert all(job.line_id == "npu_nightly" for job in jobs)
    assert all(job.run_id == RUN_ID for job in jobs)
    assert all(isinstance(job.labels, tuple) for job in jobs)
    assert all(isinstance(label, str) for job in jobs for label in job.labels)

    first = jobs[0]
    assert first.job_id == 14000000001
    assert first.name == "set-image-config"
    assert first.status == "completed"
    assert first.conclusion == "success"
    assert first.created_at == parse_utc("2026-12-22T16:06:06Z")
    assert first.started_at == parse_utc("2026-12-22T16:06:12Z")
    assert first.completed_at == parse_utc("2026-12-22T16:07:00Z")
    assert first.labels == ("ubuntu-latest",)
    assert first.runner_name == "GitHub Actions 1"
    assert first.html_url == (
        "https://github.com/sgl-project/sglang/actions/runs/51104596975/job/14000000001"
    )

    nested = jobs[1]
    assert nested.name == "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)"
    assert nested.labels == ("self-hosted", "linux-aarch64-a3-2-")
    assert nested.created_at == parse_utc("2026-12-22T16:06:09Z")
    assert nested.started_at == parse_utc("2026-12-22T16:07:10Z")
    assert nested.completed_at == parse_utc("2026-12-22T17:45:00Z")

    multi_node = jobs[3]
    assert multi_node.name.startswith("multi-node-poc (")
    assert multi_node.conclusion == "failure"
    assert multi_node.labels == ("self-hosted", "linux-aarch64-a3-16-")
    assert multi_node.completed_at == parse_utc("2026-12-22T19:00:00Z")

    skipped = jobs[4]
    assert skipped.name.startswith("multi-node-poc-accuracy-odd-day")
    assert skipped.status == "completed"
    assert skipped.conclusion == "skipped"
    assert skipped.created_at == parse_utc("2026-12-22T16:06:12Z")
    assert skipped.started_at is None
    assert skipped.completed_at is None
    assert skipped.runner_name is None


def test_fetch_run_jobs_maps_missing_fields_and_labels_to_empty_tuple(
    npu_line: LineConfig,
) -> None:
    records = [
        {"id": 50, "name": "build amd64-a3"},
        {"name": "gate without id"},
        {"id": 52, "name": "labels null", "labels": None},
        {"id": 53, "name": "labels empty", "labels": []},
        {"id": 54, "name": "labels list", "labels": ["self-hosted", "a3"]},
    ]

    jobs = fetch_run_jobs(RecordingClient(records), npu_line, 999)

    assert [job.job_id for job in jobs] == [50, None, 52, 53, 54]
    first = jobs[0]
    assert first.line_id == "npu_nightly"
    assert first.run_id == 999
    assert first.name == "build amd64-a3"
    assert first.status is None
    assert first.conclusion is None
    assert first.created_at is None
    assert first.started_at is None
    assert first.completed_at is None
    assert first.labels == ()
    assert first.runner_name is None
    assert first.html_url is None
    assert [job.labels for job in jobs[1:]] == [
        (),
        (),
        (),
        ("self-hosted", "a3"),
    ]
    assert all(isinstance(job.labels, tuple) for job in jobs)
    assert all(job.run_id == 999 for job in jobs)


def test_fetch_run_jobs_returns_empty_list_when_client_has_no_jobs(
    npu_line: LineConfig,
) -> None:
    assert fetch_run_jobs(RecordingClient([]), npu_line, RUN_ID) == []


def test_fetch_run_jobs_paginates_across_pages(npu_line: LineConfig) -> None:
    job_one = {
        "id": 201,
        "name": "set-image-config",
        "status": "completed",
        "conclusion": "success",
        "labels": [],
    }
    job_two = {
        "id": 202,
        "name": "build amd64-a3",
        "status": "completed",
        "conclusion": "success",
        "labels": [],
    }
    job_three = {
        "id": 203,
        "name": "merge multi-arch manifest",
        "status": "completed",
        "conclusion": "success",
        "labels": [],
    }
    next_url = (
        f"{API}/repos/sgl-project/sglang/actions/runs/{RUN_ID}/jobs"
        "?filter=latest&per_page=100&page=2"
    )
    session = FakeSession(
        FakeResponse(
            {"total_count": 3, "jobs": [job_one, job_two]},
            headers={"Link": f'<{next_url}>; rel="next"'},
        ),
        FakeResponse({"total_count": 3, "jobs": [job_three]}),
    )
    client = GitHubClient(TOKEN, session=session)

    jobs = fetch_run_jobs(client, npu_line, RUN_ID)

    assert [job.job_id for job in jobs] == [201, 202, 203]
    assert len(session.calls) == 2
    assert session.calls[0]["url"] == (
        f"{API}/repos/sgl-project/sglang/actions/runs/{RUN_ID}/jobs"
    )
    assert session.calls[0]["params"] == {"filter": "latest", "per_page": 100}
    assert session.calls[1]["url"] == next_url
    assert session.calls[1]["params"] is None


@pytest.mark.parametrize(
    "error",
    [RuntimeError("boom"), GitHubApiError("rate limited", status_code=403)],
    ids=["runtime", "github-api"],
)
def test_fetch_run_jobs_propagates_client_errors(
    npu_line: LineConfig, error: Exception
) -> None:
    client = RecordingClient(error=error)

    with pytest.raises(type(error)) as excinfo:
        fetch_run_jobs(client, npu_line, RUN_ID)

    assert excinfo.value is error


# --- line metadata in API paths ---------------------------------------------


def test_paths_use_line_repo_workflow_file_and_run_id(custom_line: LineConfig) -> None:
    runs_client = RecordingClient(
        [
            run_record(
                id=80,
                path=".github/workflows/custom-workflow.yml",
                created_at="2026-12-22T16:00:00Z",
            )
        ]
    )

    runs = fetch_line_runs(runs_client, custom_line, SINCE, UNTIL)

    assert [run.line_id for run in runs] == ["custom_line"]
    assert [run.workflow_file for run in runs] == ["custom-workflow.yml"]
    assert runs_client.calls[0]["path"] == (
        "/repos/example/other/actions/workflows/custom-workflow.yml/runs"
    )

    jobs_client = RecordingClient([{"id": 81, "name": "build amd64-a3"}])

    jobs = fetch_run_jobs(jobs_client, custom_line, 555)

    assert [job.line_id for job in jobs] == ["custom_line"]
    assert [job.run_id for job in jobs] == [555]
    assert jobs_client.calls[0]["path"] == "/repos/example/other/actions/runs/555/jobs"
    assert jobs_client.calls[0]["params"] == {"filter": "latest"}
