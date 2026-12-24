from __future__ import annotations

from collections.abc import Callable
from dataclasses import FrozenInstanceError, fields
from datetime import datetime, timezone
from typing import Any, get_type_hints

import pytest

from collector.nightly_ci.models import (
    FailedFile,
    JobMeta,
    LogFetchResult,
    LogParseResult,
    NormalizedJob,
    RunMeta,
    TestFileResult,
)

UTC = timezone.utc
CREATED_AT = datetime(2026, 12, 22, 16, 6, 6, tzinfo=UTC)


def field_names(cls: type[Any]) -> list[str]:
    return [item.name for item in fields(cls)]


# --- RunMeta ----------------------------------------------------------------


def test_run_meta_field_order_matches_interface() -> None:
    assert field_names(RunMeta) == [
        "line_id",
        "run_id",
        "run_number",
        "workflow_file",
        "status",
        "conclusion",
        "event",
        "created_at",
        "run_started_at",
        "updated_at",
        "html_url",
        "head_sha",
        "display_title",
        "run_attempt",
    ]


def test_run_meta_is_frozen_and_holds_parsed_values() -> None:
    run = RunMeta(
        line_id="npu_nightly",
        run_id=51104596975,
        run_number=2276,
        workflow_file="nightly-test-npu.yml",
        status="completed",
        conclusion="failure",
        event="schedule",
        created_at=CREATED_AT,
        run_started_at=CREATED_AT,
        updated_at=CREATED_AT,
        html_url="https://example.test/run",
        head_sha="c23de43b",
        display_title="Nightly Test (NPU)",
        run_attempt=1,
    )

    assert run.line_id == "npu_nightly"
    assert run.run_id == 51104596975
    assert run.created_at == CREATED_AT
    assert run.run_attempt == 1
    with pytest.raises(FrozenInstanceError):
        run.conclusion = "success"  # type: ignore[misc]


def test_run_meta_optional_fields_default_to_none() -> None:
    run = RunMeta(line_id="npu_nightly", run_id=None)

    assert run.run_number is None
    assert run.workflow_file == ""
    assert run.status is None
    assert run.conclusion is None
    assert run.event is None
    assert run.created_at is None
    assert run.run_started_at is None
    assert run.updated_at is None
    assert run.html_url is None
    assert run.head_sha is None
    assert run.display_title is None
    assert run.run_attempt is None


def test_run_meta_field_types() -> None:
    hints = get_type_hints(RunMeta)

    assert hints["line_id"] is str
    assert hints["run_id"] == int | None
    assert hints["run_number"] == int | None
    assert hints["workflow_file"] is str
    assert hints["status"] == str | None
    assert hints["conclusion"] == str | None
    assert hints["event"] == str | None
    assert hints["created_at"] == datetime | None
    assert hints["run_started_at"] == datetime | None
    assert hints["updated_at"] == datetime | None
    assert hints["html_url"] == str | None
    assert hints["head_sha"] == str | None
    assert hints["display_title"] == str | None
    assert hints["run_attempt"] == int | None


# --- JobMeta ----------------------------------------------------------------


def test_job_meta_field_order_matches_interface() -> None:
    assert field_names(JobMeta) == [
        "line_id",
        "run_id",
        "job_id",
        "name",
        "status",
        "conclusion",
        "created_at",
        "started_at",
        "completed_at",
        "labels",
        "runner_name",
        "html_url",
    ]


def test_job_meta_labels_is_a_tuple_and_model_is_frozen() -> None:
    assert get_type_hints(JobMeta)["labels"] == tuple[str, ...]

    job = JobMeta(
        line_id="npu_nightly",
        run_id=51104596975,
        job_id=14000000002,
        name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
        status="completed",
        conclusion="failure",
        created_at=CREATED_AT,
        started_at=CREATED_AT,
        completed_at=CREATED_AT,
        labels=("self-hosted", "linux-aarch64-a3-2-"),
        runner_name="linux-aarch64-a3-2-runner-01",
        html_url="https://example.test/job",
    )

    assert job.labels == ("self-hosted", "linux-aarch64-a3-2-")
    assert isinstance(job.labels, tuple)
    assert job.name == "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)"
    with pytest.raises(FrozenInstanceError):
        job.labels = ()  # type: ignore[misc]


def test_job_meta_optional_fields_default_to_none_or_empty() -> None:
    job = JobMeta(line_id="npu_nightly", run_id=1, job_id=None)

    assert job.name is None
    assert job.status is None
    assert job.conclusion is None
    assert job.created_at is None
    assert job.started_at is None
    assert job.completed_at is None
    assert job.labels == ()
    assert job.runner_name is None
    assert job.html_url is None
    assert get_type_hints(JobMeta)["created_at"] == datetime | None
    assert get_type_hints(JobMeta)["started_at"] == datetime | None
    assert get_type_hints(JobMeta)["completed_at"] == datetime | None


# --- NormalizedJob ----------------------------------------------------------


def test_normalized_job_field_order_matches_interface() -> None:
    assert field_names(NormalizedJob) == [
        "line_id",
        "run_id",
        "job_id",
        "raw_name",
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
        "labels",
        "runner_name",
        "html_url",
        "duration_minutes",
        "tests_passed",
        "tests_total",
        "tests",
        "failed_files",
        "parse_warnings",
        "log_fetched",
        "log_parsed",
    ]


def test_normalized_job_defaults_and_field_types() -> None:
    job = NormalizedJob()

    assert job.kind == "other"
    assert job.conditional is False
    assert job.labels == ()
    assert job.tests_passed is None
    assert job.tests_total is None
    assert job.tests == ()
    assert job.failed_files == ()
    assert job.parse_warnings == ()
    assert job.log_fetched is False
    assert job.log_parsed is False

    hints = get_type_hints(NormalizedJob)
    assert hints["labels"] == tuple[str, ...]
    assert hints["tests"] == tuple[TestFileResult, ...]
    assert hints["failed_files"] == tuple[FailedFile, ...]
    assert hints["parse_warnings"] == tuple[str, ...]
    assert hints["tests_passed"] == int | None
    assert hints["tests_total"] == int | None
    assert hints["log_fetched"] is bool
    assert hints["log_parsed"] is bool
    assert hints["duration_minutes"] == float | None
    assert hints["created_at"] == datetime | None
    assert hints["started_at"] == datetime | None
    assert hints["completed_at"] == datetime | None


def test_normalized_job_is_mutable() -> None:
    test_file = TestFileResult(file="test/registered/npu/test_a.py", passed=True, elapsed=12.5)
    failed_file = FailedFile(file="test/registered/npu/test_b.py", exit_code=137)
    job = NormalizedJob(
        line_id="npu_nightly",
        run_id=51104596975,
        job_id=14000000002,
        raw_name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
        suite="nightly-test-1-npu-a3",
        partition=0,
        case=None,
        kind="test",
        hardware="a3",
        conditional=False,
        status="completed",
        conclusion="failure",
        created_at=CREATED_AT,
        started_at=CREATED_AT,
        completed_at=CREATED_AT,
        labels=("self-hosted", "linux-aarch64-a3-2-"),
        runner_name="linux-aarch64-a3-2-runner-01",
        html_url="https://example.test/job",
        duration_minutes=97.83,
        tests_passed=9,
        tests_total=10,
        tests=(test_file,),
        failed_files=(failed_file,),
        parse_warnings=("mismatch",),
    )

    assert job.raw_name == "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)"
    assert job.suite == "nightly-test-1-npu-a3"
    assert job.partition == 0
    assert job.case is None
    assert job.hardware == "a3"
    assert job.duration_minutes == 97.83
    assert job.tests == (test_file,)
    assert job.failed_files == (failed_file,)
    assert job.parse_warnings == ("mismatch",)

    job.tests_passed = 10
    job.tests_total = 10
    job.tests = (TestFileResult("test/a.py", True, 1.0),)
    job.failed_files = ()
    job.parse_warnings = ()

    assert job.tests_passed == 10
    assert job.tests_total == 10
    assert job.tests == (TestFileResult("test/a.py", True, 1.0),)
    assert job.failed_files == ()
    assert job.parse_warnings == ()


# --- log models -------------------------------------------------------------


def test_test_file_result_and_failed_file_fields() -> None:
    assert field_names(TestFileResult) == ["file", "passed", "elapsed"]
    assert field_names(FailedFile) == ["file", "exit_code", "timeout_seconds"]

    result = TestFileResult(file="test/registered/npu/test_a.py", passed=False, elapsed=120)
    assert result.file == "test/registered/npu/test_a.py"
    assert result.passed is False
    assert result.elapsed == 120
    assert isinstance(result.elapsed, int)
    with pytest.raises(FrozenInstanceError):
        result.passed = True  # type: ignore[misc]

    failed = FailedFile(file="test/registered/npu/test_b.py")
    assert failed.file == "test/registered/npu/test_b.py"
    assert failed.exit_code is None
    assert failed.timeout_seconds is None

    timed_out = FailedFile(
        file="test/registered/npu/test_c.py",
        exit_code=137,
        timeout_seconds=1800,
    )
    assert timed_out.exit_code == 137
    assert timed_out.timeout_seconds == 1800
    with pytest.raises(FrozenInstanceError):
        timed_out.exit_code = 1  # type: ignore[misc]

    hints = get_type_hints(TestFileResult)
    assert hints["file"] is str
    assert hints["passed"] is bool
    assert hints["elapsed"] == float | None
    failed_hints = get_type_hints(FailedFile)
    assert failed_hints["exit_code"] == int | None
    assert failed_hints["timeout_seconds"] == int | None


def test_log_parse_result_defaults_and_types() -> None:
    assert field_names(LogParseResult) == [
        "tests_summary",
        "tests",
        "failed_files",
        "warnings",
    ]

    empty = LogParseResult()
    assert empty.tests_summary is None
    assert empty.tests == ()
    assert empty.failed_files == ()
    assert empty.warnings == ()
    with pytest.raises(FrozenInstanceError):
        empty.tests_summary = (1, 2)  # type: ignore[misc]

    parsed = LogParseResult(
        tests_summary=(30, 30),
        tests=(TestFileResult("test/a.py", True, 1.0),),
        failed_files=(FailedFile("test/b.py", exit_code=137),),
        warnings=("mismatch",),
    )
    assert parsed.tests_summary == (30, 30)
    assert parsed.tests == (TestFileResult("test/a.py", True, 1.0),)
    assert parsed.failed_files == (FailedFile("test/b.py", exit_code=137),)
    assert parsed.warnings == ("mismatch",)

    hints = get_type_hints(LogParseResult)
    assert hints["tests_summary"] == tuple[int, int] | None
    assert hints["tests"] == tuple[TestFileResult, ...]
    assert hints["failed_files"] == tuple[FailedFile, ...]
    assert hints["warnings"] == tuple[str, ...]


def test_log_fetch_result_defaults_are_independent() -> None:
    assert field_names(LogFetchResult) == ["logs", "errors", "fetched", "cached"]

    first = LogFetchResult()
    second = LogFetchResult()

    assert first.logs == {}
    assert first.errors == {}
    assert first.fetched == []
    assert first.cached == []
    assert first.logs is not second.logs
    assert first.errors is not second.errors
    assert first.fetched is not second.fetched
    assert first.cached is not second.cached
    with pytest.raises(FrozenInstanceError):
        first.fetched = [1]  # type: ignore[misc]

    result = LogFetchResult(
        logs={10: "log text"},
        errors={11: "boom"},
        fetched=[10],
        cached=[12],
    )
    assert result.logs == {10: "log text"}
    assert result.errors == {11: "boom"}
    assert result.fetched == [10]
    assert result.cached == [12]
    assert isinstance(result.fetched, list)
    assert isinstance(result.cached, list)

    hints = get_type_hints(LogFetchResult)
    assert hints["logs"] == dict[int, str]
    assert hints["errors"] == dict[int, str]
    assert hints["fetched"] == list[int]
    assert hints["cached"] == list[int]


# --- shared test factories --------------------------------------------------


def test_conftest_factories_provide_overridable_defaults(
    run_factory: Callable[..., RunMeta],
    job_factory: Callable[..., JobMeta],
    normalized_job_factory: Callable[..., NormalizedJob],
) -> None:
    run = run_factory(run_id=7, conclusion="failure")
    assert isinstance(run, RunMeta)
    assert run.line_id == "npu_nightly"
    assert run.run_id == 7
    assert run.conclusion == "failure"
    assert run.event == "schedule"
    assert run.created_at == CREATED_AT

    job = job_factory(job_id=8, name="build amd64-a3", labels=("ubuntu-24.04",))
    assert isinstance(job, JobMeta)
    assert job.line_id == "npu_nightly"
    assert job.run_id == 51104596975
    assert job.job_id == 8
    assert job.name == "build amd64-a3"
    assert job.labels == ("ubuntu-24.04",)

    normalized = normalized_job_factory(suite="nightly-test-1-npu-a3", partition=1)
    assert isinstance(normalized, NormalizedJob)
    assert normalized.line_id == "npu_nightly"
    assert normalized.run_id == 51104596975
    assert normalized.job_id == 14000000002
    assert normalized.suite == "nightly-test-1-npu-a3"
    assert normalized.partition == 1
    assert normalized.kind == "test"
    assert normalized.hardware == "a3"
    assert normalized.tests_passed is None
    assert normalized.tests_total is None
