"""Unit tests for Nightly CI health and daily aggregation (Task 9)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from collector.common.timeutil import SHANGHAI, parse_utc
from collector.nightly_ci.aggregate import (
    build_health,
    daily_entry,
    is_valid_run,
    line_summary,
    run_outcome,
)
from collector.nightly_ci.config import LineConfig, SlotConfig, load_config
from collector.nightly_ci.models import (
    FailedFile,
    NormalizedJob,
    RunMeta,
    TestFileResult,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
WINDOW = [date(2026, 12, 22), date(2026, 12, 23), date(2026, 12, 24)]
NOW = parse_utc("2026-12-25T00:00:00Z")
DEFAULT_CREATED = parse_utc("2026-12-23T08:00:00Z")


@pytest.fixture(scope="module")
def repo_config():
    return load_config(REPO_ROOT / "config" / "nightly_ci.yml")


def make_line(
    *,
    kind: str = "test",
    line_id: str = "test_line",
    label: str = "Test Line",
) -> LineConfig:
    return LineConfig(
        id=line_id,
        label=label,
        vendor="npu",
        kind=kind,
        repo="sgl-project/sglang",
        workflow_file=f"{line_id}.yml",
        expected_slots=(SlotConfig(cron="0 16 * * *", tz="UTC", grace_minutes=240),),
        conditional_jobs=(),
    )


TEST_LINE = make_line()
BUILD_LINE = make_line(kind="image_build", line_id="image_line", label="Image Build")


def make_run(
    run_id: int = 1,
    *,
    line_id: str = "test_line",
    status: str | None = "completed",
    conclusion: str | None = "success",
    created_at: datetime | None = DEFAULT_CREATED,
    event: str | None = "schedule",
    run_started_at: datetime | None = None,
    updated_at: datetime | None = None,
    run_number: int | None = 1,
    html_url: str | None = None,
    head_sha: str | None = "abc1234",
    display_title: str | None = "Test Line",
    run_attempt: int | None = 1,
) -> RunMeta:
    if html_url is None:
        html_url = f"https://github.com/sgl-project/sglang/actions/runs/{run_id}"
    return RunMeta(
        line_id=line_id,
        run_id=run_id,
        run_number=run_number,
        workflow_file="",
        status=status,
        conclusion=conclusion,
        event=event,
        created_at=created_at,
        run_started_at=run_started_at,
        updated_at=updated_at,
        html_url=html_url,
        head_sha=head_sha,
        display_title=display_title,
        run_attempt=run_attempt,
    )


def make_job(
    job_id: int = 100,
    *,
    run_id: int = 1,
    kind: str = "test",
    status: str | None = "completed",
    conclusion: str | None = "success",
    tests_passed: int | None = None,
    tests_total: int | None = None,
    suite: str = "nightly-test-1-npu-a3",
    partition: int | None = 0,
    case: str | None = None,
    hardware: str | None = "a3",
    raw_name: str | None = None,
    created_at: datetime | None = DEFAULT_CREATED,
    started_at: datetime | None = None,
    completed_at: datetime | None = None,
    duration_minutes: float | None = None,
    labels: tuple[str, ...] = ("self-hosted", "linux-aarch64-a3-16"),
    runner_name: str | None = "runner-a3-1",
    html_url: str | None = None,
    tests: tuple[TestFileResult, ...] = (),
    failed_files: tuple[FailedFile, ...] = (),
    parse_warnings: tuple[str, ...] = (),
    log_fetched: bool = False,
    log_parsed: bool = False,
) -> NormalizedJob:
    if raw_name is None:
        raw_name = suite if partition is None else f"{suite} ({partition})"
    if html_url is None:
        html_url = f"https://github.com/sgl-project/sglang/actions/runs/{run_id}/job/{job_id}"
    return NormalizedJob(
        line_id="test_line",
        run_id=run_id,
        job_id=job_id,
        raw_name=raw_name,
        suite=suite,
        partition=partition,
        case=case,
        kind=kind,
        hardware=hardware,
        conditional=False,
        status=status,
        conclusion=conclusion,
        created_at=created_at,
        started_at=started_at,
        completed_at=completed_at,
        labels=labels,
        runner_name=runner_name,
        html_url=html_url,
        duration_minutes=duration_minutes,
        tests_passed=tests_passed,
        tests_total=tests_total,
        tests=tests,
        failed_files=failed_files,
        parse_warnings=parse_warnings,
        log_fetched=log_fetched,
        log_parsed=log_parsed,
    )


# --- run_outcome ------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "conclusion", "expected"),
    [
        ("completed", "success", "pass"),
        ("completed", "failure", "fail"),
        ("completed", "timed_out", "fail"),
        ("completed", "startup_failure", "fail"),
        ("completed", "cancelled", "other"),
        ("completed", "skipped", "other"),
        ("completed", "neutral", "other"),
        ("completed", "action_required", "other"),
        ("completed", None, "other"),
        ("completed", "unexpected_value", "other"),
        ("queued", None, "running"),
        ("in_progress", None, "running"),
        ("queued", "success", "running"),
        ("waiting", None, "running"),
        (None, None, "running"),
        (None, "success", "running"),
    ],
)
def test_run_outcome_maps_status_and_conclusion(
    status: str | None, conclusion: str | None, expected: str
) -> None:
    run = make_run(status=status, conclusion=conclusion)
    assert run_outcome(run) == expected


# --- is_valid_run -----------------------------------------------------------


@pytest.mark.parametrize("kind", ["test", "perf", "accuracy", "multi-node"])
def test_test_line_is_valid_with_terminal_test_like_job(kind: str) -> None:
    jobs = [make_job(kind=kind, conclusion="success")]
    assert is_valid_run(TEST_LINE, make_run(), jobs) is True


@pytest.mark.parametrize("conclusion", ["success", "failure", "timed_out", "startup_failure"])
def test_test_line_accepts_all_terminal_conclusions(conclusion: str) -> None:
    jobs = [make_job(conclusion=conclusion)]
    assert is_valid_run(TEST_LINE, make_run(conclusion=conclusion), jobs) is True


def test_all_skipped_test_run_is_invalid() -> None:
    jobs = [make_job(conclusion="skipped"), make_job(2, conclusion="skipped")]
    assert is_valid_run(TEST_LINE, make_run(conclusion="failure"), jobs) is False


@pytest.mark.parametrize(
    "kinds",
    [
        ("gate",),
        ("config",),
        ("gate", "config"),
        ("other",),
        ("build", "merge"),
    ],
)
def test_test_run_with_only_non_test_kinds_is_invalid(kinds: tuple[str, ...]) -> None:
    jobs = [
        make_job(100 + index, kind=kind, conclusion="success")
        for index, kind in enumerate(kinds)
    ]
    assert is_valid_run(TEST_LINE, make_run(), jobs) is False


@pytest.mark.parametrize(
    "conclusion", ["cancelled", "skipped", "neutral", "action_required", None]
)
def test_test_run_needs_a_terminal_relevant_job(conclusion: str | None) -> None:
    jobs = [make_job(conclusion=conclusion)]
    assert is_valid_run(TEST_LINE, make_run(conclusion=conclusion), jobs) is False


@pytest.mark.parametrize("job_status", ["queued", "in_progress", "completed"])
def test_in_progress_test_run_is_valid_when_a_test_job_exists(job_status: str) -> None:
    run = make_run(status="in_progress", conclusion=None)
    jobs = [make_job(status=job_status, conclusion=None)]
    assert is_valid_run(TEST_LINE, run, jobs) is True


def test_in_progress_run_with_only_gate_jobs_or_no_jobs_is_invalid() -> None:
    run = make_run(status="in_progress", conclusion=None)
    gate = make_job(kind="gate", status="in_progress", conclusion=None)
    assert is_valid_run(TEST_LINE, run, [gate]) is False
    assert is_valid_run(TEST_LINE, run, []) is False


def test_completed_run_with_unfinished_test_job_is_invalid() -> None:
    run = make_run(status="completed", conclusion=None)
    jobs = [make_job(status="in_progress", conclusion=None)]
    assert is_valid_run(TEST_LINE, run, jobs) is False


@pytest.mark.parametrize("kind", ["build", "merge"])
@pytest.mark.parametrize("conclusion", ["success", "failure", "timed_out", "startup_failure"])
def test_image_build_is_valid_with_terminal_build_or_merge_job(
    kind: str, conclusion: str
) -> None:
    run = make_run(line_id="image_line", conclusion=conclusion)
    jobs = [make_job(kind=kind, conclusion=conclusion)]
    assert is_valid_run(BUILD_LINE, run, jobs) is True


@pytest.mark.parametrize(
    "kind",
    ["test", "perf", "accuracy", "multi-node", "gate", "config", "other"],
)
def test_build_line_ignores_non_build_jobs(kind: str) -> None:
    run = make_run(line_id="image_line")
    jobs = [make_job(kind=kind, conclusion="success")]
    assert is_valid_run(BUILD_LINE, run, jobs) is False


@pytest.mark.parametrize(
    "conclusion", ["skipped", "cancelled", "neutral", "action_required", None]
)
def test_build_line_skipped_or_cancelled_build_jobs_are_invalid(conclusion: str | None) -> None:
    run = make_run(line_id="image_line", conclusion=conclusion)
    jobs = [make_job(kind="build", conclusion=conclusion)]
    assert is_valid_run(BUILD_LINE, run, jobs) is False


@pytest.mark.parametrize("kind", ["build", "merge"])
def test_in_progress_build_run_is_valid_when_build_job_exists(kind: str) -> None:
    run = make_run(line_id="image_line", status="in_progress", conclusion=None)
    jobs = [make_job(kind=kind, status="queued", conclusion=None)]
    assert is_valid_run(BUILD_LINE, run, jobs) is True


def test_unknown_line_kind_is_rejected() -> None:
    line = make_line(kind="custom")
    with pytest.raises(ValueError, match="custom"):
        is_valid_run(line, make_run(), [make_job()])


# --- line_summary -----------------------------------------------------------


def test_summary_pass_rate_latest_and_streak_from_completed() -> None:
    runs = [
        make_run(1, conclusion="success", created_at=parse_utc("2026-12-22T08:00:00Z")),
        make_run(2, conclusion="success", created_at=parse_utc("2026-12-23T02:00:00Z")),
        make_run(3, conclusion="failure", created_at=parse_utc("2026-12-23T08:00:00Z")),
        make_run(
            4,
            status="in_progress",
            conclusion=None,
            created_at=parse_utc("2026-12-24T02:00:00Z"),
        ),
    ]
    jobs = {
        1: [make_job(11, run_id=1)],
        2: [make_job(12, run_id=2)],
        3: [make_job(13, run_id=3, conclusion="failure")],
        4: [make_job(14, run_id=4, status="in_progress", conclusion=None)],
    }

    summary = line_summary(TEST_LINE, runs, jobs, WINDOW, NOW, SHANGHAI)

    assert summary["label"] == "Test Line"
    assert summary["kind"] == "test"
    assert summary["url"] == "https://github.com/sgl-project/sglang/actions/workflows/test_line.yml"
    assert summary["total_runs"] == 4
    assert summary["passed"] == 2
    assert summary["failed"] == 1
    assert summary["other"] == 0
    assert summary["in_progress"] == 1
    assert summary["pass_rate"] == 66.7
    assert summary["latest"]["run_id"] == 4
    assert summary["latest"]["status"] == "in_progress"
    assert summary["latest"]["conclusion"] is None
    assert summary["streak"] == {"type": "fail", "count": 1}


def test_summary_latest_has_contract_fields_with_iso_utc_timestamps() -> None:
    created = parse_utc("2026-12-23T08:00:00Z")
    started = parse_utc("2026-12-23T08:01:30Z")
    updated = parse_utc("2026-12-23T09:30:00Z")
    run = make_run(
        42,
        run_number=7,
        conclusion="success",
        created_at=created,
        run_started_at=started,
        updated_at=updated,
        html_url="https://github.com/sgl-project/sglang/actions/runs/42",
        head_sha="c23de43b",
        display_title="Nightly Test (NPU)",
        run_attempt=2,
    )

    summary = line_summary(
        TEST_LINE, [run], {42: [make_job(420, run_id=42)]}, WINDOW, NOW, SHANGHAI
    )

    assert summary["latest"] == {
        "run_id": 42,
        "run_number": 7,
        "status": "completed",
        "conclusion": "success",
        "event": "schedule",
        "created_at": "2026-12-23T08:00:00Z",
        "updated_at": "2026-12-23T09:30:00Z",
        "html_url": "https://github.com/sgl-project/sglang/actions/runs/42",
        "head_sha": "c23de43b",
        "display_title": "Nightly Test (NPU)",
        "run_attempt": 2,
    }


def test_summary_latest_keeps_null_optional_fields() -> None:
    run = make_run(
        5,
        run_number=None,
        conclusion="success",
        created_at=parse_utc("2026-12-23T08:00:00Z"),
        updated_at=None,
        head_sha=None,
        display_title=None,
        run_attempt=None,
    )

    summary = line_summary(TEST_LINE, [run], {5: [make_job(50, run_id=5)]}, WINDOW, NOW, SHANGHAI)

    assert summary["latest"]["run_id"] == 5
    assert summary["latest"]["run_number"] is None
    assert summary["latest"]["updated_at"] is None
    assert summary["latest"]["head_sha"] is None
    assert summary["latest"]["display_title"] is None
    assert summary["latest"]["run_attempt"] is None
    assert summary["latest"]["created_at"] == "2026-12-23T08:00:00Z"


def test_summary_normalizes_offset_timestamps_to_utc_iso() -> None:
    created = datetime(2026, 12, 23, 16, 5, tzinfo=timezone(timedelta(hours=8)))
    run = make_run(1, conclusion="success", created_at=created)

    summary = line_summary(
        TEST_LINE, [run], {1: [make_job(11, run_id=1)]}, WINDOW, NOW, SHANGHAI
    )

    assert summary["total_runs"] == 1
    assert summary["latest"]["created_at"] == "2026-12-23T08:05:00Z"


def test_summary_is_empty_for_no_runs() -> None:
    summary = line_summary(TEST_LINE, [], {}, WINDOW, NOW, SHANGHAI)

    assert summary["total_runs"] == 0
    assert summary["passed"] == 0
    assert summary["failed"] == 0
    assert summary["other"] == 0
    assert summary["in_progress"] == 0
    assert summary["pass_rate"] is None
    assert summary["latest"] is None
    assert summary["streak"] == {"type": "none", "count": 0}


def test_cancelled_run_is_other_and_excluded_from_pass_rate_denominator() -> None:
    runs = [
        make_run(1, conclusion="success", created_at=parse_utc("2026-12-22T08:00:00Z")),
        make_run(2, conclusion="failure", created_at=parse_utc("2026-12-23T02:00:00Z")),
        make_run(3, conclusion="cancelled", created_at=parse_utc("2026-12-23T08:00:00Z")),
    ]
    jobs = {
        1: [make_job(11, run_id=1)],
        2: [make_job(12, run_id=2, conclusion="failure")],
        # A terminal test job makes the cancelled run valid (outcome "other").
        3: [make_job(13, run_id=3)],
    }

    summary = line_summary(TEST_LINE, runs, jobs, WINDOW, NOW, SHANGHAI)

    assert summary["total_runs"] == 3
    assert summary["passed"] == 1
    assert summary["failed"] == 1
    assert summary["other"] == 1
    assert summary["in_progress"] == 0
    assert summary["pass_rate"] == 50.0
    assert summary["streak"] == {"type": "none", "count": 0}


def test_invalid_schedule_runs_are_excluded_from_summary() -> None:
    runs = [
        make_run(1, conclusion="success", created_at=parse_utc("2026-12-22T08:00:00Z")),
        make_run(2, conclusion="failure", created_at=parse_utc("2026-12-23T02:00:00Z")),
        make_run(
            3,
            status="in_progress",
            conclusion=None,
            created_at=parse_utc("2026-12-23T08:00:00Z"),
        ),
        # No jobs are recorded for this newer run, so it cannot be valid.
        make_run(4, conclusion="success", created_at=parse_utc("2026-12-23T09:00:00Z")),
    ]
    jobs = {
        1: [make_job(11, run_id=1)],
        2: [make_job(12, run_id=2, conclusion="skipped")],
        3: [make_job(13, run_id=3, kind="gate", status="in_progress", conclusion=None)],
    }

    summary = line_summary(TEST_LINE, runs, jobs, WINDOW, NOW, SHANGHAI)

    assert summary["total_runs"] == 1
    assert summary["passed"] == 1
    assert summary["failed"] == 0
    assert summary["in_progress"] == 0
    assert summary["pass_rate"] == 100.0
    assert summary["latest"]["run_id"] == 1
    assert summary["streak"] == {"type": "pass", "count": 1}


@pytest.mark.parametrize("event", ["pull_request", "workflow_dispatch", None])
def test_summary_excludes_non_schedule_events(event: str | None) -> None:
    runs = [
        make_run(1, conclusion="success", created_at=parse_utc("2026-12-22T08:00:00Z")),
        make_run(
            2,
            conclusion="failure",
            event=event,
            created_at=parse_utc("2026-12-23T08:00:00Z"),
        ),
    ]
    jobs = {
        1: [make_job(11, run_id=1)],
        2: [make_job(12, run_id=2, conclusion="failure")],
    }

    summary = line_summary(TEST_LINE, runs, jobs, WINDOW, NOW, SHANGHAI)

    assert summary["total_runs"] == 1
    assert summary["passed"] == 1
    assert summary["failed"] == 0
    assert summary["latest"]["run_id"] == 1
    assert summary["streak"] == {"type": "pass", "count": 1}


def test_summary_only_counts_runs_inside_window_local_dates() -> None:
    runs = [
        # Shanghai 2026-12-21 23:59:59 -> outside.
        make_run(1, conclusion="failure", created_at=parse_utc("2026-12-21T15:59:59Z")),
        # Shanghai 2026-12-22 00:00:00 -> first in-window instant.
        make_run(2, conclusion="success", created_at=parse_utc("2026-12-21T16:00:00Z")),
        # Shanghai 2026-12-24 23:59:59 -> last in-window instant.
        make_run(3, conclusion="success", created_at=parse_utc("2026-12-24T15:59:59Z")),
        # Shanghai 2026-12-25 00:00:00 -> outside, and newer than every in-window run.
        make_run(4, conclusion="failure", created_at=parse_utc("2026-12-24T16:00:00Z")),
    ]
    jobs = {
        1: [make_job(11, run_id=1, conclusion="failure")],
        2: [make_job(12, run_id=2)],
        3: [make_job(13, run_id=3)],
        4: [make_job(14, run_id=4, conclusion="failure")],
    }

    summary = line_summary(TEST_LINE, runs, jobs, WINDOW, NOW, SHANGHAI)

    assert summary["total_runs"] == 2
    assert summary["passed"] == 2
    assert summary["failed"] == 0
    assert summary["pass_rate"] == 100.0
    assert summary["latest"]["run_id"] == 3
    assert summary["streak"] == {"type": "pass", "count": 2}


def test_summary_accepts_iso_date_strings() -> None:
    run = make_run(1, conclusion="success", created_at=parse_utc("2026-12-23T08:00:00Z"))

    included = line_summary(
        TEST_LINE, [run], {1: [make_job(11, run_id=1)]}, ["2026-12-23"], NOW, SHANGHAI
    )
    excluded = line_summary(
        TEST_LINE, [run], {1: [make_job(11, run_id=1)]}, ["2026-12-22"], NOW, SHANGHAI
    )

    assert included["total_runs"] == 1
    assert included["passed"] == 1
    assert excluded["total_runs"] == 0
    assert excluded["latest"] is None


def test_streak_counts_consecutive_completed_runs_and_stops_at_other() -> None:
    runs = [
        make_run(1, conclusion="failure", created_at=parse_utc("2026-12-22T00:00:00Z")),
        make_run(2, conclusion="success", created_at=parse_utc("2026-12-22T06:00:00Z")),
        make_run(3, conclusion="cancelled", created_at=parse_utc("2026-12-22T12:00:00Z")),
        make_run(4, conclusion="success", created_at=parse_utc("2026-12-23T00:00:00Z")),
        make_run(5, conclusion="success", created_at=parse_utc("2026-12-23T06:00:00Z")),
        make_run(
            6,
            status="in_progress",
            conclusion=None,
            created_at=parse_utc("2026-12-23T12:00:00Z"),
        ),
    ]
    jobs = {
        1: [make_job(11, run_id=1, conclusion="failure")],
        2: [make_job(12, run_id=2)],
        3: [make_job(13, run_id=3)],
        4: [make_job(14, run_id=4)],
        5: [make_job(15, run_id=5)],
        6: [make_job(16, run_id=6, status="in_progress", conclusion=None)],
    }

    summary = line_summary(TEST_LINE, runs, jobs, WINDOW, NOW, SHANGHAI)

    # Completed runs descending: pass, pass, other, pass, fail -> pass x 2.
    assert summary["streak"] == {"type": "pass", "count": 2}
    assert summary["passed"] == 3
    assert summary["failed"] == 1
    assert summary["other"] == 1
    assert summary["in_progress"] == 1
    assert summary["total_runs"] == 6
    assert summary["pass_rate"] == 75.0
    assert summary["latest"]["run_id"] == 6


def test_streak_is_none_when_newest_completed_run_is_other() -> None:
    runs = [
        make_run(1, conclusion="success", created_at=parse_utc("2026-12-22T08:00:00Z")),
        make_run(2, conclusion="cancelled", created_at=parse_utc("2026-12-23T08:00:00Z")),
    ]
    jobs = {
        1: [make_job(11, run_id=1)],
        2: [make_job(12, run_id=2)],
    }

    summary = line_summary(TEST_LINE, runs, jobs, WINDOW, NOW, SHANGHAI)

    assert summary["streak"] == {"type": "none", "count": 0}
    assert summary["other"] == 1
    assert summary["pass_rate"] == 100.0


def test_streak_counts_consecutive_failures_and_ignores_in_progress() -> None:
    runs = [
        make_run(1, conclusion="success", created_at=parse_utc("2026-12-22T08:00:00Z")),
        make_run(2, conclusion="failure", created_at=parse_utc("2026-12-23T02:00:00Z")),
        make_run(3, conclusion="timed_out", created_at=parse_utc("2026-12-23T04:00:00Z")),
        make_run(
            4,
            status="in_progress",
            conclusion=None,
            created_at=parse_utc("2026-12-23T10:00:00Z"),
        ),
    ]
    jobs = {
        1: [make_job(11, run_id=1)],
        2: [make_job(12, run_id=2, conclusion="failure")],
        3: [make_job(13, run_id=3, conclusion="timed_out")],
        4: [make_job(14, run_id=4, status="in_progress", conclusion=None)],
    }

    summary = line_summary(TEST_LINE, runs, jobs, WINDOW, NOW, SHANGHAI)

    assert summary["streak"] == {"type": "fail", "count": 2}
    assert summary["passed"] == 1
    assert summary["failed"] == 2
    assert summary["in_progress"] == 1
    assert summary["pass_rate"] == 33.3
    assert summary["latest"]["run_id"] == 4


def test_summary_ignores_other_lines_and_runs_without_created_at() -> None:
    runs = [
        make_run(1, conclusion="success", created_at=parse_utc("2026-12-22T08:00:00Z")),
        make_run(
            2,
            line_id="other_line",
            conclusion="failure",
            created_at=parse_utc("2026-12-23T02:00:00Z"),
        ),
        make_run(3, conclusion="failure", created_at=None),
    ]
    jobs = {
        1: [make_job(11, run_id=1)],
        2: [make_job(12, run_id=2, conclusion="failure")],
        3: [make_job(13, run_id=3, conclusion="failure")],
    }

    summary = line_summary(TEST_LINE, runs, jobs, WINDOW, NOW, SHANGHAI)

    assert summary["total_runs"] == 1
    assert summary["passed"] == 1
    assert summary["failed"] == 0
    assert summary["latest"]["run_id"] == 1
    assert summary["streak"] == {"type": "pass", "count": 1}


def test_image_build_summary_pass_rate_from_build_runs_and_no_test_fields(
    repo_config,
) -> None:
    line = repo_config.line("npu_image")
    runs = [
        make_run(
            1,
            line_id="npu_image",
            conclusion="cancelled",
            created_at=parse_utc("2026-12-22T06:00:00Z"),
        ),
        make_run(
            2,
            line_id="npu_image",
            conclusion="success",
            created_at=parse_utc("2026-12-22T08:00:00Z"),
        ),
        make_run(
            3,
            line_id="npu_image",
            conclusion="failure",
            created_at=parse_utc("2026-12-23T02:00:00Z"),
        ),
        make_run(
            4,
            line_id="npu_image",
            conclusion="success",
            created_at=parse_utc("2026-12-23T08:00:00Z"),
        ),
        make_run(
            5,
            line_id="npu_image",
            status="in_progress",
            conclusion=None,
            created_at=parse_utc("2026-12-24T02:00:00Z"),
        ),
    ]
    jobs = {
        1: [make_job(11, run_id=1, kind="build")],
        2: [make_job(12, run_id=2, kind="build")],
        3: [make_job(13, run_id=3, kind="merge", conclusion="failure")],
        4: [make_job(14, run_id=4, kind="build"), make_job(15, run_id=4, kind="merge")],
        5: [make_job(16, run_id=5, kind="build", status="queued", conclusion=None)],
    }

    summary = line_summary(line, runs, jobs, WINDOW, NOW, SHANGHAI)

    assert summary["label"] == "Release Docker Images Nightly (NPU)"
    assert summary["kind"] == "image_build"
    assert summary["url"] == (
        "https://github.com/sgl-project/sglang/actions/workflows/release-docker-npu-nightly.yml"
    )
    assert summary["total_runs"] == 5
    assert summary["passed"] == 2
    assert summary["failed"] == 1
    assert summary["other"] == 1
    assert summary["in_progress"] == 1
    assert summary["pass_rate"] == 66.7
    assert summary["latest"]["run_id"] == 5
    assert summary["streak"] == {"type": "pass", "count": 1}
    assert not any(key.startswith("tests_") for key in summary)


def test_image_build_summary_excludes_runs_without_terminal_build_or_merge() -> None:
    runs = [
        make_run(
            1,
            line_id="image_line",
            conclusion="failure",
            created_at=parse_utc("2026-12-22T08:00:00Z"),
        ),
        make_run(
            2,
            line_id="image_line",
            conclusion="success",
            created_at=parse_utc("2026-12-23T02:00:00Z"),
        ),
        make_run(
            3,
            line_id="image_line",
            conclusion="success",
            created_at=parse_utc("2026-12-23T08:00:00Z"),
        ),
    ]
    jobs = {
        1: [make_job(11, run_id=1, kind="gate", conclusion="failure")],
        2: [make_job(12, run_id=2, kind="merge")],
        3: [make_job(13, run_id=3, kind="build", conclusion="skipped")],
    }

    summary = line_summary(BUILD_LINE, runs, jobs, WINDOW, NOW, SHANGHAI)

    assert summary["total_runs"] == 1
    assert summary["passed"] == 1
    assert summary["failed"] == 0
    assert summary["latest"]["run_id"] == 2
    assert summary["pass_rate"] == 100.0
    assert summary["streak"] == {"type": "pass", "count": 1}


# --- daily_entry ------------------------------------------------------------


def test_daily_entry_aggregates_two_runs_on_same_shanghai_date() -> None:
    runs = [
        make_run(
            1,
            conclusion="success",
            created_at=parse_utc("2026-12-23T02:00:00Z"),
            run_started_at=parse_utc("2026-12-23T02:00:00Z"),
            updated_at=parse_utc("2026-12-23T03:30:00Z"),
        ),
        make_run(
            2,
            conclusion="failure",
            created_at=parse_utc("2026-12-23T10:00:00Z"),
            run_started_at=parse_utc("2026-12-23T10:00:00Z"),
            updated_at=parse_utc("2026-12-23T10:45:00Z"),
        ),
    ]
    jobs = {
        1: [
            make_job(
                1,
                run_id=1,
                tests_passed=10,
                tests_total=10,
                created_at=parse_utc("2026-12-23T02:00:00Z"),
                started_at=parse_utc("2026-12-23T02:15:00Z"),
                completed_at=parse_utc("2026-12-23T03:00:00Z"),
                duration_minutes=45.0,
            ),
            make_job(
                2,
                run_id=1,
                conclusion="failure",
                tests_passed=8,
                tests_total=10,
                started_at=parse_utc("2026-12-23T02:00:00Z"),
                completed_at=parse_utc("2026-12-23T02:30:00Z"),
            ),
            make_job(3, run_id=1, kind="gate"),
            make_job(4, run_id=1, kind="config"),
        ],
        2: [
            make_job(5, run_id=2, tests_passed=30, tests_total=30),
            make_job(6, run_id=2, kind="perf", tests_passed=None, tests_total=None),
            make_job(7, run_id=2, kind="multi-node", tests_passed=None, tests_total=None),
            make_job(8, run_id=2, kind="gate", conclusion="skipped"),
        ],
    }

    block = daily_entry(date(2026, 12, 23), TEST_LINE, runs, jobs, NOW, SHANGHAI)

    assert block["run_count"] == 2
    assert block["ongoing"] is False
    assert block["has_ongoing"] is False
    assert [run["run_id"] for run in block["runs"]] == [1, 2]
    assert block["jobs_passed"] == 6
    assert block["jobs_failed"] == 1
    assert block["jobs_skipped"] == 1
    assert block["jobs_total"] == 8
    assert block["tests_passed"] == 48
    assert block["tests_total"] == 50
    assert block["tests_known_jobs"] == 3
    assert block["tests_unknown_jobs"] == 2

    run1 = block["runs"][0]
    assert set(run1) == {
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
    assert run1["run_id"] == 1
    assert run1["run_number"] == 1
    assert run1["status"] == "completed"
    assert run1["conclusion"] == "success"
    assert run1["event"] == "schedule"
    assert run1["run_attempt"] == 1
    assert run1["head_sha"] == "abc1234"
    assert run1["display_title"] == "Test Line"
    assert run1["created_at"] == "2026-12-23T02:00:00Z"
    assert run1["run_started_at"] == "2026-12-23T02:00:00Z"
    assert run1["updated_at"] == "2026-12-23T03:30:00Z"
    assert run1["html_url"] == "https://github.com/sgl-project/sglang/actions/runs/1"
    assert run1["duration_minutes"] == 90.0
    assert run1["ongoing"] is False
    assert run1["valid"] is True
    assert [job["id"] for job in run1["jobs"]] == [1, 2, 3, 4]

    assert set(run1["jobs"][0]) == {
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
    assert run1["jobs"][0] == {
        "id": 1,
        "name": "nightly-test-1-npu-a3 (0)",
        "suite": "nightly-test-1-npu-a3",
        "partition": 0,
        "case": None,
        "kind": "test",
        "hardware": "a3",
        "status": "completed",
        "conclusion": "success",
        "created_at": "2026-12-23T02:00:00Z",
        "started_at": "2026-12-23T02:15:00Z",
        "completed_at": "2026-12-23T03:00:00Z",
        "duration_minutes": 45.0,
        "labels": ["self-hosted", "linux-aarch64-a3-16"],
        "runner_name": "runner-a3-1",
        "html_url": "https://github.com/sgl-project/sglang/actions/runs/1/job/1",
        "tests_passed": 10,
        "tests_total": 10,
        "tests_source": "test_summary",
        "log_available": True,
        "log_parsed": True,
    }

    # Job duration falls back to started_at/completed_at when not precomputed.
    assert run1["jobs"][1]["duration_minutes"] == 30.0

    run2 = block["runs"][1]
    assert run2["conclusion"] == "failure"
    assert run2["valid"] is True
    assert run2["ongoing"] is False
    assert run2["duration_minutes"] == 45.0
    unparsed = run2["jobs"][1]
    assert unparsed["kind"] == "perf"
    assert unparsed["tests_passed"] is None
    assert unparsed["tests_total"] is None
    assert unparsed["tests_source"] is None
    assert unparsed["log_available"] is False
    assert unparsed["log_parsed"] is False


def test_daily_runs_are_ordered_by_created_at_not_input_order() -> None:
    runs = [
        make_run(2, conclusion="failure", created_at=parse_utc("2026-12-23T10:00:00Z")),
        make_run(1, conclusion="success", created_at=parse_utc("2026-12-23T02:00:00Z")),
    ]
    jobs = {
        1: [make_job(11, run_id=1)],
        2: [make_job(12, run_id=2, conclusion="failure")],
    }

    block = daily_entry(date(2026, 12, 23), TEST_LINE, runs, jobs, NOW, SHANGHAI)

    assert [run["run_id"] for run in block["runs"]] == [1, 2]
    assert block["jobs_passed"] == 1
    assert block["jobs_failed"] == 1


def test_daily_entry_1605z_run_lands_on_next_local_date() -> None:
    runs = [
        make_run(1, conclusion="success", created_at=parse_utc("2026-12-23T15:59:59Z")),
        make_run(2, conclusion="success", created_at=parse_utc("2026-12-23T16:05:00Z")),
    ]
    jobs = {
        1: [make_job(11, run_id=1, tests_passed=10, tests_total=10)],
        2: [make_job(12, run_id=2, tests_passed=20, tests_total=20)],
    }

    day_23 = daily_entry(date(2026, 12, 23), TEST_LINE, runs, jobs, NOW, SHANGHAI)
    day_24 = daily_entry(date(2026, 12, 24), TEST_LINE, runs, jobs, NOW, SHANGHAI)

    assert [run["run_id"] for run in day_23["runs"]] == [1]
    assert day_23["run_count"] == 1
    assert day_23["tests_passed"] == 10
    assert day_23["tests_total"] == 10
    assert day_23["tests_known_jobs"] == 1
    assert [run["run_id"] for run in day_24["runs"]] == [2]
    assert day_24["run_count"] == 1
    assert day_24["tests_passed"] == 20
    assert day_24["tests_total"] == 20
    assert day_24["tests_known_jobs"] == 1


def test_daily_entry_excludes_other_dates_lines_and_events() -> None:
    runs = [
        make_run(1, conclusion="success", created_at=parse_utc("2026-12-23T08:00:00Z")),
        make_run(2, conclusion="success", created_at=parse_utc("2026-12-24T02:00:00Z")),
        make_run(
            3,
            conclusion="success",
            event="pull_request",
            created_at=parse_utc("2026-12-23T08:05:00Z"),
        ),
        make_run(
            4,
            conclusion="success",
            event="workflow_dispatch",
            created_at=parse_utc("2026-12-23T08:06:00Z"),
        ),
        make_run(
            5,
            line_id="other_line",
            conclusion="success",
            created_at=parse_utc("2026-12-23T08:07:00Z"),
        ),
        make_run(6, conclusion="success", created_at=None),
    ]
    jobs = {
        1: [make_job(11, run_id=1)],
        2: [make_job(12, run_id=2)],
        3: [make_job(13, run_id=3)],
        4: [make_job(14, run_id=4)],
        5: [make_job(15, run_id=5)],
        6: [make_job(16, run_id=6)],
    }

    block = daily_entry(date(2026, 12, 23), TEST_LINE, runs, jobs, NOW, SHANGHAI)

    assert [run["run_id"] for run in block["runs"]] == [1]
    assert block["run_count"] == 1
    assert block["jobs_passed"] == 1
    assert block["jobs_total"] == 1


def test_daily_entry_keeps_invalid_runs_and_reports_ongoing_flags() -> None:
    runs = [
        make_run(
            1,
            status="in_progress",
            conclusion=None,
            created_at=parse_utc("2026-12-24T02:00:00Z"),
        ),
        make_run(
            2,
            status="in_progress",
            conclusion=None,
            created_at=parse_utc("2026-12-24T03:00:00Z"),
        ),
        make_run(3, conclusion="failure", created_at=parse_utc("2026-12-24T04:00:00Z")),
    ]
    jobs = {
        1: [make_job(11, run_id=1, status="in_progress", conclusion=None)],
        2: [make_job(12, run_id=2, kind="gate", status="queued", conclusion=None)],
        3: [make_job(13, run_id=3, conclusion="skipped")],
    }

    block = daily_entry(date(2026, 12, 24), TEST_LINE, runs, jobs, NOW, SHANGHAI)

    assert [run["run_id"] for run in block["runs"]] == [1, 2, 3]
    assert [run["valid"] for run in block["runs"]] == [True, False, False]
    assert [run["ongoing"] for run in block["runs"]] == [True, True, False]
    assert block["run_count"] == 3
    assert block["ongoing"] is True
    assert block["has_ongoing"] is True
    assert block["jobs_passed"] == 0
    assert block["jobs_failed"] == 0
    assert block["jobs_skipped"] == 1
    assert block["jobs_total"] == 3
    assert block["tests_passed"] == 0
    assert block["tests_total"] == 0
    assert block["tests_known_jobs"] == 0
    assert block["tests_unknown_jobs"] == 2


def test_daily_job_counts_classify_conclusions() -> None:
    run = make_run(1, conclusion="failure", created_at=parse_utc("2026-12-23T08:00:00Z"))
    jobs = {
        1: [
            make_job(1, run_id=1, kind="test", conclusion="success"),
            make_job(2, run_id=1, kind="test", conclusion="failure"),
            make_job(3, run_id=1, kind="test", conclusion="timed_out"),
            make_job(4, run_id=1, kind="test", conclusion="startup_failure"),
            make_job(5, run_id=1, kind="test", conclusion="skipped"),
            make_job(6, run_id=1, kind="test", conclusion="cancelled"),
            make_job(7, run_id=1, kind="test", conclusion="neutral"),
            make_job(8, run_id=1, kind="test", conclusion="action_required"),
            make_job(9, run_id=1, kind="test", status="in_progress", conclusion=None),
        ]
    }

    block = daily_entry(date(2026, 12, 23), TEST_LINE, [run], jobs, NOW, SHANGHAI)

    assert block["jobs_passed"] == 1
    assert block["jobs_failed"] == 3
    assert block["jobs_skipped"] == 1
    assert block["jobs_total"] == 9
    # Every test-like job lacks parsed test counts, so all are unknown.
    assert block["tests_passed"] == 0
    assert block["tests_total"] == 0
    assert block["tests_known_jobs"] == 0
    assert block["tests_unknown_jobs"] == 9


def test_daily_tests_known_requires_both_counts_and_test_like_kinds() -> None:
    run = make_run(1, conclusion="success", created_at=parse_utc("2026-12-23T08:00:00Z"))
    jobs = {
        1: [
            make_job(1, run_id=1, kind="test", tests_passed=10, tests_total=10),
            make_job(2, run_id=1, kind="perf", tests_passed=3, tests_total=5),
            make_job(3, run_id=1, kind="multi-node", tests_passed=0, tests_total=0),
            make_job(4, run_id=1, kind="accuracy", tests_passed=10, tests_total=None),
            make_job(5, run_id=1, kind="test", tests_passed=None, tests_total=10),
            make_job(6, run_id=1, kind="gate", tests_passed=5, tests_total=5),
            make_job(7, run_id=1, kind="config", tests_passed=None, tests_total=None),
            make_job(8, run_id=1, kind="build", tests_passed=2, tests_total=2),
        ]
    }

    block = daily_entry(date(2026, 12, 23), TEST_LINE, [run], jobs, NOW, SHANGHAI)

    assert block["tests_passed"] == 13
    assert block["tests_total"] == 15
    assert block["tests_known_jobs"] == 3
    assert block["tests_unknown_jobs"] == 2
    assert block["jobs_total"] == 8
    assert block["jobs_passed"] == 8


def test_daily_job_record_infers_tests_source_and_log_available() -> None:
    run = make_run(1, conclusion="failure", created_at=parse_utc("2026-12-23T08:00:00Z"))
    jobs = {
        1: [
            make_job(1, run_id=1, conclusion="failure", tests_passed=30, tests_total=30),
            make_job(
                2,
                run_id=1,
                conclusion="failure",
                tests=(TestFileResult("test/a.py", True, 1.5),),
            ),
            make_job(
                3,
                run_id=1,
                conclusion="failure",
                failed_files=(FailedFile("test/b.py", exit_code=137),),
            ),
            make_job(4, run_id=1, conclusion="failure", parse_warnings=("warn",)),
            make_job(5, run_id=1, conclusion="failure"),
        ]
    }

    block = daily_entry(date(2026, 12, 23), TEST_LINE, [run], jobs, NOW, SHANGHAI)
    records = block["runs"][0]["jobs"]

    assert [record["id"] for record in records] == [1, 2, 3, 4, 5]
    assert records[0]["tests_source"] == "test_summary"
    assert records[0]["log_available"] is True
    assert records[0]["log_parsed"] is True
    assert records[1]["tests_source"] is None
    assert records[1]["tests_passed"] is None
    assert records[1]["log_available"] is True
    assert records[1]["log_parsed"] is True
    assert records[2]["tests_source"] is None
    assert records[2]["log_available"] is True
    assert records[2]["log_parsed"] is True
    assert records[3]["tests_source"] is None
    assert records[3]["log_available"] is True
    assert records[3]["log_parsed"] is True
    assert records[4]["tests_source"] is None
    assert records[4]["log_available"] is False
    assert records[4]["log_parsed"] is False
    assert block["tests_passed"] == 30
    assert block["tests_total"] == 30
    assert block["tests_known_jobs"] == 1
    assert block["tests_unknown_jobs"] == 4


def test_daily_entry_build_line_has_none_test_fields_and_job_counts() -> None:
    runs = [
        make_run(
            1,
            line_id="image_line",
            conclusion="success",
            created_at=parse_utc("2026-12-23T02:00:00Z"),
        ),
        make_run(
            2,
            line_id="image_line",
            conclusion="failure",
            created_at=parse_utc("2026-12-23T04:00:00Z"),
        ),
        make_run(
            3,
            line_id="image_line",
            status="in_progress",
            conclusion=None,
            created_at=parse_utc("2026-12-23T06:00:00Z"),
        ),
        make_run(
            4,
            line_id="image_line",
            conclusion="failure",
            created_at=parse_utc("2026-12-23T08:00:00Z"),
        ),
    ]
    jobs = {
        1: [
            make_job(11, run_id=1, kind="build", suite="build-image-npu-a3", partition=None),
            make_job(12, run_id=1, kind="merge", suite="merge-image-npu-a3", partition=None),
        ],
        2: [
            make_job(
                13,
                run_id=2,
                kind="build",
                suite="build-image-npu-a3",
                partition=None,
                conclusion="failure",
            )
        ],
        3: [
            make_job(
                14,
                run_id=3,
                kind="build",
                suite="build-image-npu-a3",
                partition=None,
                status="queued",
                conclusion=None,
            )
        ],
        4: [
            make_job(
                15,
                run_id=4,
                kind="gate",
                suite="pr-gate",
                partition=None,
                conclusion="failure",
            )
        ],
    }

    block = daily_entry(date(2026, 12, 23), BUILD_LINE, runs, jobs, NOW, SHANGHAI)

    assert [run["run_id"] for run in block["runs"]] == [1, 2, 3, 4]
    assert [run["valid"] for run in block["runs"]] == [True, True, True, False]
    assert [run["ongoing"] for run in block["runs"]] == [False, False, True, False]
    assert block["run_count"] == 4
    assert block["ongoing"] is True
    assert block["has_ongoing"] is True
    assert block["jobs_passed"] == 2
    assert block["jobs_failed"] == 2
    assert block["jobs_skipped"] == 0
    assert block["jobs_total"] == 5
    assert block["tests_passed"] is None
    assert block["tests_total"] is None
    assert block["tests_known_jobs"] is None
    assert block["tests_unknown_jobs"] is None
    build_job = block["runs"][0]["jobs"][0]
    assert build_job["kind"] == "build"
    assert build_job["partition"] is None
    assert build_job["name"] == "build-image-npu-a3"
    assert build_job["tests_passed"] is None
    assert build_job["tests_total"] is None
    assert build_job["tests_source"] is None
    assert build_job["log_available"] is False


def test_daily_run_duration_prefers_started_at_and_handles_missing_values() -> None:
    runs = [
        make_run(
            1,
            created_at=parse_utc("2026-12-23T08:00:00Z"),
            run_started_at=parse_utc("2026-12-23T08:05:00Z"),
            updated_at=parse_utc("2026-12-23T09:20:00Z"),
        ),
        make_run(
            2,
            created_at=parse_utc("2026-12-23T09:00:00Z"),
            run_started_at=None,
            updated_at=parse_utc("2026-12-23T09:45:00Z"),
        ),
        make_run(
            3,
            created_at=parse_utc("2026-12-23T10:00:00Z"),
            run_started_at=parse_utc("2026-12-23T10:00:00Z"),
            updated_at=None,
        ),
        make_run(
            4,
            created_at=parse_utc("2026-12-23T11:00:00Z"),
            run_started_at=parse_utc("2026-12-23T11:30:00Z"),
            updated_at=parse_utc("2026-12-23T11:00:00Z"),
        ),
    ]
    jobs = {
        1: [make_job(11, run_id=1)],
        2: [make_job(12, run_id=2)],
        3: [make_job(13, run_id=3)],
        4: [make_job(14, run_id=4)],
    }

    block = daily_entry(date(2026, 12, 23), TEST_LINE, runs, jobs, NOW, SHANGHAI)

    assert [run["run_id"] for run in block["runs"]] == [1, 2, 3, 4]
    assert [run["duration_minutes"] for run in block["runs"]] == [75.0, 45.0, None, None]


def test_daily_entry_accepts_iso_date_string() -> None:
    run = make_run(1, conclusion="success", created_at=parse_utc("2026-12-23T08:00:00Z"))
    jobs = {1: [make_job(11, run_id=1)]}

    from_date = daily_entry(date(2026, 12, 23), TEST_LINE, [run], jobs, NOW, SHANGHAI)
    from_string = daily_entry("2026-12-23", TEST_LINE, [run], jobs, NOW, SHANGHAI)

    assert from_string == from_date
    assert from_string["run_count"] == 1


def test_daily_entry_rejects_unknown_line_kind() -> None:
    line = make_line(kind="custom")
    with pytest.raises(ValueError, match="custom"):
        daily_entry(date(2026, 12, 23), line, [], {}, NOW, SHANGHAI)


# --- build_health -----------------------------------------------------------


def test_build_health_wraps_summary_and_daily_by_line_and_date() -> None:
    build_line = make_line(kind="image_build", line_id="image_line", label="Image Build")
    runs_by_line = {
        "test_line": [
            make_run(1, conclusion="success", created_at=parse_utc("2026-12-23T02:00:00Z")),
            make_run(2, conclusion="failure", created_at=parse_utc("2026-12-23T10:00:00Z")),
            make_run(
                3,
                status="in_progress",
                conclusion=None,
                created_at=parse_utc("2026-12-23T16:05:00Z"),
            ),
        ],
        "image_line": [
            make_run(
                10,
                line_id="image_line",
                conclusion="success",
                created_at=parse_utc("2026-12-24T02:00:00Z"),
            ),
        ],
    }
    jobs = {
        1: [make_job(11, run_id=1, tests_passed=10, tests_total=10)],
        2: [make_job(12, run_id=2, conclusion="failure", tests_passed=8, tests_total=10)],
        3: [make_job(13, run_id=3, status="in_progress", conclusion=None)],
        10: [make_job(20, run_id=10, kind="build", suite="build-image", partition=None)],
    }

    health = build_health(
        [TEST_LINE, build_line], runs_by_line, jobs, WINDOW, NOW, "Asia/Shanghai"
    )

    assert set(health) == {"summary", "daily"}
    summary = health["summary"]
    assert set(summary) == {"test_line", "image_line"}
    assert summary["test_line"]["total_runs"] == 3
    assert summary["test_line"]["passed"] == 1
    assert summary["test_line"]["failed"] == 1
    assert summary["test_line"]["other"] == 0
    assert summary["test_line"]["in_progress"] == 1
    assert summary["test_line"]["pass_rate"] == 50.0
    assert summary["test_line"]["latest"]["run_id"] == 3
    assert summary["test_line"]["streak"] == {"type": "fail", "count": 1}
    assert summary["image_line"]["kind"] == "image_build"
    assert summary["image_line"]["total_runs"] == 1
    assert summary["image_line"]["passed"] == 1
    assert summary["image_line"]["failed"] == 0
    assert summary["image_line"]["pass_rate"] == 100.0
    assert summary["image_line"]["latest"]["run_id"] == 10

    daily = health["daily"]
    assert [entry["date"] for entry in daily] == ["2026-12-22", "2026-12-23", "2026-12-24"]
    assert all(entry["timezone"] == "Asia/Shanghai" for entry in daily)
    assert [set(entry["workflows"]) for entry in daily] == [
        {"test_line", "image_line"}
    ] * 3

    # 12-22: no runs, but the date is present for every line.
    day_22 = daily[0]["workflows"]
    assert day_22["test_line"]["runs"] == []
    assert day_22["test_line"]["run_count"] == 0
    assert day_22["test_line"]["ongoing"] is False
    assert day_22["test_line"]["has_ongoing"] is False
    assert day_22["test_line"]["jobs_total"] == 0
    assert day_22["test_line"]["tests_passed"] == 0
    assert day_22["test_line"]["tests_total"] == 0
    assert day_22["test_line"]["tests_known_jobs"] == 0
    assert day_22["test_line"]["tests_unknown_jobs"] == 0
    assert day_22["image_line"]["run_count"] == 0
    assert day_22["image_line"]["tests_passed"] is None

    # 12-23: two local runs; the 16:05Z run belongs to 12-24 in Shanghai.
    day_23 = daily[1]["workflows"]
    test_23 = day_23["test_line"]
    assert [run["run_id"] for run in test_23["runs"]] == [1, 2]
    assert test_23["run_count"] == 2
    assert test_23["ongoing"] is False
    assert test_23["has_ongoing"] is False
    assert test_23["jobs_passed"] == 1
    assert test_23["jobs_failed"] == 1
    assert test_23["jobs_skipped"] == 0
    assert test_23["jobs_total"] == 2
    assert test_23["tests_passed"] == 18
    assert test_23["tests_total"] == 20
    assert test_23["tests_known_jobs"] == 2
    assert test_23["tests_unknown_jobs"] == 0
    assert day_23["image_line"]["run_count"] == 0

    # 12-24: the cross-midnight run is ongoing; image build ran too.
    day_24 = daily[2]["workflows"]
    test_24 = day_24["test_line"]
    assert [run["run_id"] for run in test_24["runs"]] == [3]
    assert test_24["run_count"] == 1
    assert test_24["ongoing"] is True
    assert test_24["has_ongoing"] is True
    assert test_24["runs"][0]["valid"] is True
    assert test_24["runs"][0]["ongoing"] is True
    assert test_24["jobs_total"] == 1
    assert test_24["tests_known_jobs"] == 0
    assert test_24["tests_unknown_jobs"] == 1
    image_24 = day_24["image_line"]
    assert [run["run_id"] for run in image_24["runs"]] == [10]
    assert image_24["run_count"] == 1
    assert image_24["jobs_passed"] == 1
    assert image_24["ongoing"] is False
    assert image_24["tests_passed"] is None
    assert image_24["tests_total"] is None
    assert image_24["tests_known_jobs"] is None
    assert image_24["tests_unknown_jobs"] is None

    # Everything is JSON-serializable and round-trips unchanged.
    assert json.loads(json.dumps(health)) == health


def test_build_health_sorts_and_deduplicates_dates_and_uses_tz_name() -> None:
    runs_by_line = {
        "test_line": [
            make_run(1, conclusion="success", created_at=parse_utc("2026-12-24T02:00:00Z"))
        ]
    }
    jobs = {1: [make_job(11, run_id=1)]}

    health = build_health(
        [TEST_LINE],
        runs_by_line,
        jobs,
        [date(2026, 12, 24), date(2026, 12, 22), date(2026, 12, 22)],
        NOW,
        SHANGHAI,
    )

    assert [entry["date"] for entry in health["daily"]] == ["2026-12-22", "2026-12-24"]
    assert {entry["timezone"] for entry in health["daily"]} == {"Asia/Shanghai"}
    assert health["summary"]["test_line"]["total_runs"] == 1
    assert health["summary"]["test_line"]["passed"] == 1


def test_build_health_accepts_iso_date_strings_and_missing_runs_by_line() -> None:
    health = build_health(
        [TEST_LINE, BUILD_LINE],
        {},
        {},
        ["2026-12-23", "2026-12-22"],
        NOW,
        SHANGHAI,
    )

    assert [entry["date"] for entry in health["daily"]] == ["2026-12-22", "2026-12-23"]
    assert set(health["summary"]) == {"test_line", "image_line"}
    assert all(line_summary["total_runs"] == 0 for line_summary in health["summary"].values())
    assert all(
        set(entry["workflows"]) == {"test_line", "image_line"} for entry in health["daily"]
    )


def test_build_health_with_no_dates_returns_empty_daily() -> None:
    runs_by_line = {"test_line": [make_run(1, conclusion="success")]}
    jobs = {1: [make_job(11, run_id=1)]}

    health = build_health([TEST_LINE], runs_by_line, jobs, [], NOW, SHANGHAI)

    assert health["daily"] == []
    assert health["summary"]["test_line"]["total_runs"] == 0
    assert health["summary"]["test_line"]["latest"] is None
    assert health["summary"]["test_line"]["pass_rate"] is None


# --- input validation -------------------------------------------------------


def test_naive_now_is_rejected_by_public_functions() -> None:
    naive = datetime(2026, 12, 24, 12, 0)
    with pytest.raises(ValueError, match="now"):
        line_summary(TEST_LINE, [], {}, WINDOW, naive, SHANGHAI)
    with pytest.raises(ValueError, match="now"):
        daily_entry(date(2026, 12, 23), TEST_LINE, [], {}, naive, SHANGHAI)
    with pytest.raises(ValueError, match="now"):
        build_health([TEST_LINE], {}, {}, WINDOW, naive, SHANGHAI)


def test_naive_run_created_at_is_rejected() -> None:
    run = make_run(created_at=datetime(2026, 12, 23, 8, 0))
    with pytest.raises(ValueError, match="created_at"):
        line_summary(TEST_LINE, [run], {}, WINDOW, NOW, SHANGHAI)
    with pytest.raises(ValueError, match="created_at"):
        daily_entry(date(2026, 12, 23), TEST_LINE, [run], {}, NOW, SHANGHAI)


def test_naive_job_timestamp_is_rejected_when_serialized() -> None:
    run = make_run()
    jobs = {1: [make_job(created_at=datetime(2026, 12, 23, 8, 0))]}
    with pytest.raises(ValueError, match="created_at"):
        daily_entry(date(2026, 12, 23), TEST_LINE, [run], jobs, NOW, SHANGHAI)


# --- slot coverage ----------------------------------------------------------

TWO_SLOT_LINE = LineConfig(
    id="two_slot",
    label="Two Slot Line",
    vendor="npu",
    kind="test",
    repo="sgl-project/sglang",
    workflow_file="two_slot.yml",
    expected_slots=(SlotConfig(cron="0 8,20 * * *", tz="UTC", grace_minutes=240),),
    conditional_jobs=(),
)


def test_summary_slot_coverage_reports_missed_and_pending_slots_with_runs() -> None:
    # Local window 12-23..12-24 with 2 slots/day (04:00 and 16:00 Asia/Shanghai).
    # Runs exist on both dates, yet the 12-23 04:00 slot was missed; the 12-24
    # 16:00 slot is still pending at now. Coverage must surface both.
    now = parse_utc("2026-12-24T12:00:00Z")  # 2026-12-24 20:00 Asia/Shanghai
    runs = [
        make_run(
            1,
            line_id="two_slot",
            conclusion="success",
            created_at=parse_utc("2026-12-23T08:05:00Z"),
        ),
        make_run(
            2,
            line_id="two_slot",
            conclusion="failure",
            created_at=parse_utc("2026-12-23T20:05:00Z"),
        ),
    ]
    jobs = {
        1: [make_job(11, run_id=1, tests_passed=10, tests_total=10)],
        2: [make_job(12, run_id=2, conclusion="failure", tests_passed=8, tests_total=10)],
    }

    summary = line_summary(
        TWO_SLOT_LINE,
        runs,
        jobs,
        [date(2026, 12, 23), date(2026, 12, 24)],
        now,
        SHANGHAI,
    )

    coverage = summary["slot_coverage"]
    assert coverage["expected"] == 4
    assert coverage["met"] == 2
    assert coverage["missed"] == 1
    assert coverage["pending"] == 1
    assert coverage["missed_slots"] == [
        {"scheduled_at": "2026-12-22T20:00:00Z", "local_date": "2026-12-23"}
    ]
    assert coverage["pending_slots"] == [
        {"scheduled_at": "2026-12-24T08:00:00Z", "local_date": "2026-12-24"}
    ]
    assert summary["total_runs"] == 2
    assert summary["pass_rate"] == 50.0

    day23 = daily_entry(
        date(2026, 12, 23), TWO_SLOT_LINE, runs, jobs, now, SHANGHAI
    )
    assert day23["slot_coverage"] == {
        "expected": 2,
        "met": 1,
        "missed": 1,
        "pending": 0,
        "missed_slots": [
            {"scheduled_at": "2026-12-22T20:00:00Z", "local_date": "2026-12-23"}
        ],
        "pending_slots": [],
    }
    day24 = daily_entry(
        date(2026, 12, 24), TWO_SLOT_LINE, runs, jobs, now, SHANGHAI
    )
    assert day24["slot_coverage"] == {
        "expected": 2,
        "met": 1,
        "missed": 0,
        "pending": 1,
        "missed_slots": [],
        "pending_slots": [
            {"scheduled_at": "2026-12-24T08:00:00Z", "local_date": "2026-12-24"}
        ],
    }


def test_slot_coverage_marks_missed_with_no_run_and_zero_expected_off_schedule() -> None:
    now = parse_utc("2026-12-25T00:00:00Z")
    line = make_line()  # one slot/day at 16:00 UTC (local next day 00:00)

    # 2026-12-23 local expects the 2026-12-22T16:00Z slot; no runs -> missed.
    missed = daily_entry(date(2026, 12, 23), line, [], {}, now, SHANGHAI)
    assert missed["slot_coverage"] == {
        "expected": 1,
        "met": 0,
        "missed": 1,
        "pending": 0,
        "missed_slots": [
            {"scheduled_at": "2026-12-22T16:00:00Z", "local_date": "2026-12-23"}
        ],
        "pending_slots": [],
    }
    assert missed["run_count"] == 0

    weekly = make_line(line_id="weekly_line")
    weekly = LineConfig(
        id="weekly_line",
        label="Weekly",
        vendor="nvidia",
        kind="test",
        repo="sgl-project/sglang",
        workflow_file="weekly.yml",
        expected_slots=(SlotConfig(cron="0 0 * * 0", tz="UTC", grace_minutes=240),),
        conditional_jobs=(),
    )
    # 2026-12-21 is a Monday: no expected slot.
    off_schedule = daily_entry(date(2026, 12, 21), weekly, [], {}, now, SHANGHAI)
    assert off_schedule["slot_coverage"] == {
        "expected": 0,
        "met": 0,
        "missed": 0,
        "pending": 0,
        "missed_slots": [],
        "pending_slots": [],
    }


def test_daily_entry_filters_excluded_failure_analysis_and_recommendation_jobs() -> None:
    run = make_run(1, conclusion="failure", created_at=parse_utc("2026-12-23T08:00:00Z"))
    jobs = {
        1: [
            make_job(1, run_id=1, raw_name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)", tests_passed=10, tests_total=10),
            make_job(2, run_id=1, raw_name="pr-test-npu / Analyze failure report", kind="test", tests_passed=99, tests_total=99),
            make_job(3, run_id=1, raw_name="pr-test-npu / Analyze failure report / cross-reference failures with recommendations", kind="other"),
            make_job(4, run_id=1, raw_name="Recommend tests from coverage", kind="test", tests_passed=50, tests_total=50),
            make_job(5, run_id=1, raw_name="pr-test-npu / recommend-tests-from-coverage", kind="test"),
            make_job(6, run_id=1, raw_name="check-all-jobs", kind="gate", hardware=None),
            make_job(7, run_id=1, raw_name="set-image-config", kind="config", hardware=None),
        ]
    }

    block = daily_entry(date(2026, 12, 23), TEST_LINE, [run], jobs, NOW, SHANGHAI)

    assert [job["id"] for job in block["runs"][0]["jobs"]] == [1, 6, 7]
    assert block["jobs_total"] == 3
    assert block["jobs_passed"] == 3
    assert block["jobs_failed"] == 0
    assert block["tests_passed"] == 10
    assert block["tests_total"] == 10
    assert block["tests_known_jobs"] == 1
    assert block["tests_unknown_jobs"] == 0


def test_daily_job_record_uses_explicit_log_fetched_and_log_parsed() -> None:
    run = make_run(1, conclusion="failure", created_at=parse_utc("2026-12-23T08:00:00Z"))
    jobs = {
        1: [
            # Fetched raw log with no structured findings: available, unparsed.
            make_job(1, run_id=1, conclusion="failure", log_fetched=True, log_parsed=False),
            # Fetched and parsed (flags only, no serialized artifacts).
            make_job(2, run_id=1, conclusion="failure", log_fetched=True, log_parsed=True),
            # Never fetched.
            make_job(3, run_id=1, conclusion="failure"),
        ]
    }

    block = daily_entry(date(2026, 12, 23), TEST_LINE, [run], jobs, NOW, SHANGHAI)
    records = block["runs"][0]["jobs"]

    assert (records[0]["log_available"], records[0]["log_parsed"]) == (True, False)
    assert (records[1]["log_available"], records[1]["log_parsed"]) == (True, True)
    assert (records[2]["log_available"], records[2]["log_parsed"]) == (False, False)
    assert block["tests_passed"] == 0
    assert block["tests_total"] == 0
    assert block["tests_unknown_jobs"] == 3
