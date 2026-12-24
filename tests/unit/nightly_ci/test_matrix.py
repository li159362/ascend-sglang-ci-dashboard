"""Unit tests for the Nightly CI Job Status Matrix (Task 10)."""

from __future__ import annotations

import json
from datetime import date, datetime, tzinfo
from typing import Any

import pytest

from collector.common.timeutil import SHANGHAI, parse_utc
from collector.nightly_ci.config import LineConfig, SlotConfig
from collector.nightly_ci.matrix import build_job_status_matrix
from collector.nightly_ci.models import NormalizedJob, RunMeta

TZ = "Asia/Shanghai"
DEC20 = date(2026, 12, 20)
DEC21 = date(2026, 12, 21)
DEC22 = date(2026, 12, 22)
DEC23 = date(2026, 12, 23)
DEC24 = date(2026, 12, 24)
DEC25 = date(2026, 12, 25)

DAILY_WINDOW = [DEC23, DEC24, DEC25]
DAILY_NOW = parse_utc("2026-12-27T00:00:00Z")
RUN_CREATED = {
    DEC23: parse_utc("2026-12-22T16:00:00Z"),
    DEC24: parse_utc("2026-12-23T16:00:00Z"),
    DEC25: parse_utc("2026-12-24T16:00:00Z"),
}
CONDITIONAL_JOBS = (
    "multi-node-poc-accuracy-odd-day",
    "multi-node-poc-accuracy-even-day",
)


def make_line(
    *,
    line_id: str = "npu_nightly",
    kind: str = "test",
    cron: str = "0 16 * * *",
    slot_tz: str = "UTC",
    grace_minutes: int = 240,
    conditional_jobs: tuple[str, ...] = (),
) -> LineConfig:
    return LineConfig(
        id=line_id,
        label=line_id,
        vendor="npu",
        kind=kind,
        repo="sgl-project/sglang",
        workflow_file=f"{line_id}.yml",
        expected_slots=(SlotConfig(cron=cron, tz=slot_tz, grace_minutes=grace_minutes),),
        conditional_jobs=conditional_jobs,
    )


DAILY_LINE = make_line(conditional_jobs=CONDITIONAL_JOBS)
BUILD_LINE = make_line(line_id="npu_image", kind="image_build", cron="0 14 * * *")
WEEKLY_LINE = make_line(
    line_id="weekly_line", cron="0 0 * * 0", conditional_jobs=("weekly-cond",)
)
TWO_SLOT_LINE = make_line(line_id="npu_nightly_pr", cron="0 8,20 * * *")
TZ_LINE = make_line(line_id="tz_line", cron="0 0 * * *")


def make_run(
    run_id: int = 101,
    *,
    line_id: str = "npu_nightly",
    status: str | None = "completed",
    conclusion: str | None = "success",
    created_at: datetime | None = RUN_CREATED[DEC23],
    event: str | None = "schedule",
) -> RunMeta:
    return RunMeta(
        line_id=line_id,
        run_id=run_id,
        run_number=run_id,
        status=status,
        conclusion=conclusion,
        event=event,
        created_at=created_at,
    )


def make_job(
    job_id: int = 1000,
    *,
    line_id: str = "npu_nightly",
    run_id: int = 101,
    suite: str = "nightly-test-1-npu-a3",
    partition: int | None = 0,
    case: str | None = None,
    kind: str = "test",
    hardware: str | None = "a3",
    conditional: bool = False,
    status: str | None = "completed",
    conclusion: str | None = "success",
    tests_passed: int | None = None,
    tests_total: int | None = None,
) -> NormalizedJob:
    raw_name = suite if partition is None else f"{suite} ({partition})"
    return NormalizedJob(
        line_id=line_id,
        run_id=run_id,
        job_id=job_id,
        raw_name=raw_name,
        suite=suite,
        partition=partition,
        case=case,
        kind=kind,
        hardware=hardware,
        conditional=conditional,
        status=status,
        conclusion=conclusion,
        tests_passed=tests_passed,
        tests_total=tests_total,
    )


def build(
    lines: list[LineConfig],
    runs_by_line: dict[str, list[RunMeta]],
    jobs_by_run: dict[int, list[NormalizedJob]],
    dates: list[date | str] | None = None,
    *,
    now: datetime = DAILY_NOW,
    tz: str | tzinfo = TZ,
) -> dict[str, Any]:
    return build_job_status_matrix(
        lines,
        runs_by_line,
        jobs_by_run,
        DAILY_WINDOW if dates is None else dates,
        now,
        tz,
    )


def row_for(
    matrix: dict[str, Any],
    suite: str,
    case: str | None = None,
    line_id: str = "npu_nightly",
) -> dict[str, Any]:
    matches = [
        row
        for row in matrix["rows"]
        if row["line_id"] == line_id
        and row["suite"] == suite
        and row["case"] == case
    ]
    assert len(matches) == 1, f"expected one row for {(line_id, suite, case)}"
    return matches[0]


def cell_for(row: dict[str, Any], day: date | str) -> dict[str, Any]:
    key = day.isoformat() if isinstance(day, date) else day
    matches = [cell for cell in row["cells"] if cell["date"] == key]
    assert len(matches) == 1, f"expected one cell for {key}"
    return matches[0]


def expected_cell(
    day: date | str,
    state: str,
    *,
    run_ids: list[int] | None = None,
    job_ids: list[int] | None = None,
    tests_passed: int | None = None,
    tests_total: int | None = None,
) -> dict[str, Any]:
    return {
        "date": day.isoformat() if isinstance(day, date) else day,
        "state": state,
        "run_ids": [] if run_ids is None else run_ids,
        "job_ids": [] if job_ids is None else job_ids,
        "tests_passed": tests_passed,
        "tests_total": tests_total,
    }


# --- structure, columns, and row grouping ----------------------------------


def test_matrix_has_contract_shape_columns_and_rows() -> None:
    runs = [make_run(101)]
    jobs = {101: [make_job(1001, run_id=101, tests_passed=30, tests_total=30)]}

    matrix = build([DAILY_LINE], {"npu_nightly": runs}, jobs)

    assert set(matrix) == {"window_days", "columns", "rows", "slot_coverage"}
    assert matrix["window_days"] == 3
    assert matrix["columns"] == ["2026-12-23", "2026-12-24", "2026-12-25"]
    assert set(matrix["slot_coverage"]) == {"npu_nightly"}
    assert matrix["slot_coverage"]["npu_nightly"] == {
        "expected": 3,
        "met": 1,
        "missed": 2,
        "pending": 0,
        "missed_slots": [
            {"scheduled_at": "2026-12-23T16:00:00Z", "local_date": "2026-12-24"},
            {"scheduled_at": "2026-12-24T16:00:00Z", "local_date": "2026-12-25"},
        ],
        "pending_slots": [],
    }
    assert len(matrix["rows"]) == 1
    row = matrix["rows"][0]
    assert set(row) == {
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
    assert row["line_id"] == "npu_nightly"
    assert row["suite"] == "nightly-test-1-npu-a3"
    assert row["case"] is None
    assert row["kind"] == "test"
    assert row["hardware"] == "a3"
    assert row["conditional"] is False
    assert row["cells"] == [
        expected_cell(
            DEC23,
            "pass",
            run_ids=[101],
            job_ids=[1001],
            tests_passed=30,
            tests_total=30,
        ),
        expected_cell(DEC24, "missing"),
        expected_cell(DEC25, "missing"),
    ]
    for cell in row["cells"]:
        assert set(cell) == {
            "date",
            "state",
            "run_ids",
            "job_ids",
            "tests_passed",
            "tests_total",
        }
    assert json.loads(json.dumps(matrix)) == matrix


def test_dates_are_sorted_deduplicated_and_accept_iso_strings() -> None:
    runs = [make_run(101)]
    jobs = {101: [make_job(1001, run_id=101)]}

    from_dates = build(
        [DAILY_LINE],
        {"npu_nightly": runs},
        jobs,
        dates=[DEC25, DEC23, DEC24, DEC23],
    )
    from_strings = build(
        [DAILY_LINE],
        {"npu_nightly": runs},
        jobs,
        dates=["2026-12-25", "2026-12-23", "2026-12-24", "2026-12-23"],
    )

    assert from_dates["columns"] == ["2026-12-23", "2026-12-24", "2026-12-25"]
    assert from_dates["window_days"] == 3
    assert from_dates == from_strings


def test_partitioned_jobs_aggregate_into_one_suite_row() -> None:
    runs = [make_run(101)]
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                suite="nightly-test-2-npu-a3",
                partition=0,
                tests_passed=30,
                tests_total=30,
            ),
            make_job(
                1002,
                run_id=101,
                suite="nightly-test-2-npu-a3",
                partition=1,
                tests_passed=20,
                tests_total=20,
            ),
        ]
    }

    matrix = build([DAILY_LINE], {"npu_nightly": runs}, jobs, dates=[DEC23])

    assert len(matrix["rows"]) == 1
    row = matrix["rows"][0]
    assert row["suite"] == "nightly-test-2-npu-a3"
    assert row["case"] is None
    assert row["kind"] == "test"
    assert row["hardware"] == "a3"
    assert cell_for(row, DEC23) == expected_cell(
        DEC23,
        "pass",
        run_ids=[101],
        job_ids=[1001, 1002],
        tests_passed=50,
        tests_total=50,
    )


def test_multi_node_case_rows_are_preserved() -> None:
    runs = [make_run(101)]
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                suite="multi-node-poc",
                partition=None,
                kind="multi-node",
                hardware="a3",
            ),
            make_job(
                1002,
                run_id=101,
                suite="multi-node-poc",
                partition=None,
                case="deepseek_v4_flash_w8a8",
                kind="multi-node",
                hardware="a3",
            ),
            make_job(
                1003,
                run_id=101,
                suite="multi-node-poc",
                partition=None,
                case="qwen3_omni",
                kind="multi-node",
                hardware="a3",
            ),
        ]
    }

    matrix = build([DAILY_LINE], {"npu_nightly": runs}, jobs, dates=[DEC23])

    assert [(row["suite"], row["case"]) for row in matrix["rows"]] == [
        ("multi-node-poc", None),
        ("multi-node-poc", "deepseek_v4_flash_w8a8"),
        ("multi-node-poc", "qwen3_omni"),
    ]
    first = row_for(matrix, "multi-node-poc", "deepseek_v4_flash_w8a8")
    second = row_for(matrix, "multi-node-poc", "qwen3_omni")
    no_case = row_for(matrix, "multi-node-poc", None)
    assert first["kind"] == second["kind"] == no_case["kind"] == "multi-node"
    assert first["hardware"] == "a3"
    assert cell_for(first, DEC23) == expected_cell(
        DEC23, "pass", run_ids=[101], job_ids=[1002]
    )
    assert cell_for(second, DEC23) == expected_cell(
        DEC23, "pass", run_ids=[101], job_ids=[1003]
    )
    assert cell_for(no_case, DEC23) == expected_cell(
        DEC23, "pass", run_ids=[101], job_ids=[1001]
    )


def test_perf_and_accuracy_suites_become_rows_with_their_kinds() -> None:
    runs = [make_run(101)]
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                suite="nightly-perf-test-1-npu-a5",
                partition=None,
                kind="perf",
                hardware="a5",
                tests_passed=4,
                tests_total=4,
            ),
            make_job(
                1002,
                run_id=101,
                suite="nightly-acc-test-2-npu-a3",
                partition=None,
                kind="accuracy",
                hardware="a3",
                tests_passed=20,
                tests_total=20,
            ),
        ]
    }

    matrix = build([DAILY_LINE], {"npu_nightly": runs}, jobs, dates=[DEC23])

    assert [(row["suite"], row["kind"], row["hardware"]) for row in matrix["rows"]] == [
        ("nightly-acc-test-2-npu-a3", "accuracy", "a3"),
        ("nightly-perf-test-1-npu-a5", "perf", "a5"),
    ]


def test_image_build_line_rows_are_build_and_merge_jobs_without_test_counts() -> None:
    run22 = make_run(
        501, line_id="npu_image", created_at=parse_utc("2026-12-22T14:00:00Z")
    )
    run23 = make_run(
        502,
        line_id="npu_image",
        conclusion="failure",
        created_at=parse_utc("2026-12-23T14:00:00Z"),
    )
    jobs = {
        501: [
            make_job(
                5001,
                line_id="npu_image",
                run_id=501,
                suite="build amd64-a3",
                partition=None,
                kind="build",
                hardware="a3",
            ),
            make_job(
                5002,
                line_id="npu_image",
                run_id=501,
                suite="build arm64-950",
                partition=None,
                kind="build",
                hardware="950",
            ),
            make_job(
                5003,
                line_id="npu_image",
                run_id=501,
                suite="merge multi-arch manifest",
                partition=None,
                kind="merge",
                hardware=None,
            ),
            make_job(
                5004,
                line_id="npu_image",
                run_id=501,
                suite="check-changes",
                partition=None,
                kind="gate",
                hardware=None,
            ),
            make_job(
                5005,
                line_id="npu_image",
                run_id=501,
                suite="set-image-config",
                partition=None,
                kind="config",
                hardware=None,
            ),
            make_job(
                5006,
                line_id="npu_image",
                run_id=501,
                suite="nightly-test-1-npu-a3",
                partition=None,
                kind="test",
                hardware="a3",
            ),
        ],
        502: [
            make_job(
                5011,
                line_id="npu_image",
                run_id=502,
                suite="build amd64-a3",
                partition=None,
                kind="build",
                hardware="a3",
            ),
            make_job(
                5012,
                line_id="npu_image",
                run_id=502,
                suite="merge multi-arch manifest",
                partition=None,
                kind="merge",
                hardware=None,
                conclusion="failure",
            ),
            make_job(
                5013,
                line_id="npu_image",
                run_id=502,
                suite="nightly-test-1-npu-a3",
                partition=None,
                kind="test",
                hardware="a3",
            ),
        ],
    }

    matrix = build(
        [BUILD_LINE],
        {"npu_image": [run22, run23]},
        jobs,
        dates=[DEC22, DEC23, DEC24],
    )

    assert [(row["suite"], row["kind"], row["hardware"]) for row in matrix["rows"]] == [
        ("build amd64-a3", "build", "a3"),
        ("build arm64-950", "build", "950"),
        ("merge multi-arch manifest", "merge", None),
    ]
    assert all(row["line_id"] == "npu_image" for row in matrix["rows"])
    assert all(row["conditional"] is False for row in matrix["rows"])

    # Dec 22: all three build-line jobs succeed; tests stay null.
    for suite, job_id in (
        ("build amd64-a3", 5001),
        ("build arm64-950", 5002),
        ("merge multi-arch manifest", 5003),
    ):
        cell = cell_for(row_for(matrix, suite, line_id="npu_image"), DEC22)
        assert cell == expected_cell(
            DEC22, "pass", run_ids=[501], job_ids=[job_id], tests_passed=None, tests_total=None
        )

    # Dec 23: amd64 build passes, merge fails, arm64 build was not run.
    build_cell = cell_for(
        row_for(matrix, "build amd64-a3", line_id="npu_image"), DEC23
    )
    assert build_cell == expected_cell(DEC23, "pass", run_ids=[502], job_ids=[5011])
    merge_cell = cell_for(
        row_for(matrix, "merge multi-arch manifest", line_id="npu_image"), DEC23
    )
    assert merge_cell == expected_cell(DEC23, "fail", run_ids=[502], job_ids=[5012])
    arm_cell = cell_for(
        row_for(matrix, "build arm64-950", line_id="npu_image"), DEC23
    )
    assert arm_cell == expected_cell(DEC23, "missing", run_ids=[502])

    # Dec 24: no valid run, expected slot missed -> missing for every row.
    for row in matrix["rows"]:
        assert cell_for(row, DEC24) == expected_cell(DEC24, "missing")


def test_test_line_rows_exclude_gate_config_other_and_build_jobs() -> None:
    runs = [make_run(101)]
    jobs = {
        101: [
            make_job(1001, run_id=101, tests_passed=10, tests_total=10),
            make_job(
                1002,
                run_id=101,
                suite="pr-gate",
                partition=None,
                kind="gate",
                hardware=None,
                tests_passed=1,
                tests_total=1,
            ),
            make_job(
                1003,
                run_id=101,
                suite="set-image-config",
                partition=None,
                kind="config",
                hardware=None,
            ),
            make_job(
                1004,
                run_id=101,
                suite="Analyze failure report",
                partition=None,
                kind="other",
                hardware=None,
            ),
            make_job(
                1005,
                run_id=101,
                suite="build amd64-a3",
                partition=None,
                kind="build",
                hardware="a3",
            ),
        ]
    }

    matrix = build([DAILY_LINE], {"npu_nightly": runs}, jobs, dates=[DEC23])

    assert [(row["suite"], row["kind"]) for row in matrix["rows"]] == [
        ("nightly-test-1-npu-a3", "test")
    ]
    cell = cell_for(matrix["rows"][0], DEC23)
    assert cell == expected_cell(
        DEC23, "pass", run_ids=[101], job_ids=[1001], tests_passed=10, tests_total=10
    )


def test_gate_and_config_only_runs_do_not_create_rows() -> None:
    runs = [make_run(101)]
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                suite="pr-gate",
                partition=None,
                kind="gate",
                hardware=None,
            ),
            make_job(
                1002,
                run_id=101,
                suite="set-image-config",
                partition=None,
                kind="config",
                hardware=None,
            ),
        ]
    }

    matrix = build([DAILY_LINE], {"npu_nightly": runs}, jobs)

    assert matrix["window_days"] == 3
    assert matrix["rows"] == []


# --- cell states ------------------------------------------------------------


def test_pass_fail_and_skip_states_with_test_sums_and_unknowns() -> None:
    runs = [
        make_run(101, created_at=RUN_CREATED[DEC23]),
        make_run(
            102,
            conclusion="failure",
            created_at=RUN_CREATED[DEC24],
        ),
        make_run(103, created_at=RUN_CREATED[DEC25]),
    ]
    jobs = {
        101: [
            make_job(1001, run_id=101, partition=0, tests_passed=30, tests_total=30),
            make_job(1002, run_id=101, partition=1, tests_passed=20, tests_total=20),
        ],
        102: [
            make_job(1003, run_id=102, partition=0, tests_passed=30, tests_total=30),
            make_job(
                1004,
                run_id=102,
                partition=1,
                conclusion="failure",
                tests_passed=20,
                tests_total=20,
            ),
        ],
        103: [
            make_job(1005, run_id=103, partition=0, tests_passed=30, tests_total=30),
            make_job(1006, run_id=103, partition=1, conclusion="skipped"),
        ],
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": runs}, jobs), "nightly-test-1-npu-a3"
    )

    assert cell_for(row, DEC23) == expected_cell(
        DEC23,
        "pass",
        run_ids=[101],
        job_ids=[1001, 1002],
        tests_passed=50,
        tests_total=50,
    )
    assert cell_for(row, DEC24) == expected_cell(
        DEC24,
        "fail",
        run_ids=[102],
        job_ids=[1003, 1004],
        tests_passed=50,
        tests_total=50,
    )
    assert cell_for(row, DEC25) == expected_cell(
        DEC25, "skip", run_ids=[103], job_ids=[1005, 1006]
    )


@pytest.mark.parametrize("conclusion", ["failure", "timed_out", "startup_failure"])
def test_failure_conclusions_make_the_cell_fail(conclusion: str) -> None:
    run = make_run(101, conclusion=conclusion)
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                conclusion=conclusion,
                tests_passed=3,
                tests_total=3,
            )
        ]
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": [run]}, jobs, dates=[DEC23]),
        "nightly-test-1-npu-a3",
    )

    assert cell_for(row, DEC23) == expected_cell(
        DEC23, "fail", run_ids=[101], job_ids=[1001], tests_passed=3, tests_total=3
    )


@pytest.mark.parametrize(
    "conclusion", ["skipped", "cancelled", "neutral", "action_required"]
)
def test_other_completed_conclusions_are_skip(conclusion: str) -> None:
    run = make_run(101)
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                partition=0,
                tests_passed=10,
                tests_total=10,
            ),
            make_job(
                1002,
                run_id=101,
                partition=1,
                conclusion=conclusion,
            ),
        ]
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": [run]}, jobs, dates=[DEC23]),
        "nightly-test-1-npu-a3",
    )

    # One 10/10 partition succeeds, the other ended without success -> skip.
    assert cell_for(row, DEC23) == expected_cell(
        DEC23, "skip", run_ids=[101], job_ids=[1001, 1002]
    )


def test_running_state_when_any_job_is_not_completed() -> None:
    run = make_run(
        102,
        status="in_progress",
        conclusion=None,
        created_at=RUN_CREATED[DEC24],
    )
    jobs = {
        102: [
            make_job(1003, run_id=102, partition=0, tests_passed=10, tests_total=10),
            make_job(
                1004,
                run_id=102,
                partition=1,
                status="in_progress",
                conclusion=None,
            ),
        ]
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": [run]}, jobs), "nightly-test-1-npu-a3"
    )

    # The row is first observed on Dec 24, so Dec 23 is not retroactively missing.
    assert cell_for(row, DEC23) == expected_cell(DEC23, "not_scheduled")
    assert cell_for(row, DEC24) == expected_cell(
        DEC24, "running", run_ids=[102], job_ids=[1003, 1004]
    )
    assert cell_for(row, DEC25) == expected_cell(DEC25, "missing")


def test_running_cell_sums_tests_only_when_every_job_is_known() -> None:
    run = make_run(
        102,
        status="in_progress",
        conclusion=None,
        created_at=RUN_CREATED[DEC24],
    )
    jobs = {
        102: [
            make_job(1003, run_id=102, partition=0, tests_passed=10, tests_total=10),
            make_job(
                1004,
                run_id=102,
                partition=1,
                status="in_progress",
                conclusion=None,
                tests_passed=5,
                tests_total=10,
            ),
        ]
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": [run]}, jobs, dates=[DEC24]),
        "nightly-test-1-npu-a3",
    )

    assert cell_for(row, DEC24) == expected_cell(
        DEC24,
        "running",
        run_ids=[102],
        job_ids=[1003, 1004],
        tests_passed=15,
        tests_total=20,
    )


def _two_run_matrix(
    first_conclusion: str,
    second_conclusion: str,
) -> dict[str, Any]:
    first = make_run(
        201,
        line_id="npu_nightly_pr",
        conclusion=first_conclusion,
        created_at=parse_utc("2026-12-22T20:00:00Z"),
    )
    second = make_run(
        202,
        line_id="npu_nightly_pr",
        conclusion=second_conclusion,
        created_at=parse_utc("2026-12-23T08:00:00Z"),
    )
    jobs = {
        201: [
            make_job(
                2001,
                line_id="npu_nightly_pr",
                run_id=201,
                conclusion=first_conclusion,
                tests_passed=10,
                tests_total=10,
            )
        ],
        202: [
            make_job(
                2002,
                line_id="npu_nightly_pr",
                run_id=202,
                conclusion=second_conclusion,
                tests_passed=5,
                tests_total=5,
            )
        ],
    }
    return build(
        [TWO_SLOT_LINE],
        {"npu_nightly_pr": [first, second]},
        jobs,
        dates=[DEC23],
    )


@pytest.mark.parametrize(
    ("first_conclusion", "second_conclusion", "expected_state"),
    [
        ("failure", "success", "fail"),
        ("success", "failure", "fail"),
        ("failure", "failure", "fail"),
        ("success", "success", "pass"),
    ],
)
def test_two_runs_same_local_day_any_failure_is_fail(
    first_conclusion: str,
    second_conclusion: str,
    expected_state: str,
) -> None:
    matrix = _two_run_matrix(first_conclusion, second_conclusion)

    assert len(matrix["rows"]) == 1
    cell = cell_for(matrix["rows"][0], DEC23)
    assert cell == expected_cell(
        DEC23,
        expected_state,
        run_ids=[201, 202],
        job_ids=[2001, 2002],
        tests_passed=15,
        tests_total=15,
    )


def test_run_ids_are_ordered_by_creation_time_regardless_of_input_order() -> None:
    later = make_run(
        202,
        line_id="npu_nightly_pr",
        created_at=parse_utc("2026-12-23T08:00:00Z"),
    )
    earlier = make_run(
        201,
        line_id="npu_nightly_pr",
        created_at=parse_utc("2026-12-22T20:00:00Z"),
    )
    jobs = {
        201: [
            make_job(
                2001,
                line_id="npu_nightly_pr",
                run_id=201,
                tests_passed=10,
                tests_total=10,
            )
        ],
        202: [
            make_job(
                2002,
                line_id="npu_nightly_pr",
                run_id=202,
                tests_passed=5,
                tests_total=5,
            )
        ],
    }

    row = row_for(
        build(
            [TWO_SLOT_LINE],
            {"npu_nightly_pr": [later, earlier]},
            jobs,
            dates=[DEC23],
        ),
        "nightly-test-1-npu-a3",
        line_id="npu_nightly_pr",
    )

    assert cell_for(row, DEC23) == expected_cell(
        DEC23,
        "pass",
        run_ids=[201, 202],
        job_ids=[2001, 2002],
        tests_passed=15,
        tests_total=15,
    )


def test_terminal_failure_wins_over_unfinished_sibling_job_and_run() -> None:
    failed = make_run(
        201,
        line_id="npu_nightly_pr",
        conclusion="failure",
        created_at=parse_utc("2026-12-22T20:00:00Z"),
    )
    running = make_run(
        202,
        line_id="npu_nightly_pr",
        status="in_progress",
        conclusion=None,
        created_at=parse_utc("2026-12-23T08:00:00Z"),
    )
    jobs = {
        201: [
            make_job(
                2001,
                line_id="npu_nightly_pr",
                run_id=201,
                conclusion="failure",
                tests_passed=10,
                tests_total=10,
            )
        ],
        202: [
            make_job(
                2002,
                line_id="npu_nightly_pr",
                run_id=202,
                status="in_progress",
                conclusion=None,
            )
        ],
    }

    row = row_for(
        build(
            [TWO_SLOT_LINE],
            {"npu_nightly_pr": [failed, running]},
            jobs,
            dates=[DEC23],
        ),
        "nightly-test-1-npu-a3",
        line_id="npu_nightly_pr",
    )

    assert cell_for(row, DEC23) == expected_cell(
        DEC23, "fail", run_ids=[201, 202], job_ids=[2001, 2002]
    )


def test_terminal_failure_in_one_partition_wins_over_unfinished_partition() -> None:
    run = make_run(
        201,
        status="in_progress",
        conclusion=None,
        created_at=parse_utc("2026-12-22T20:00:00Z"),
    )
    jobs = {
        201: [
            make_job(2001, run_id=201, partition=0, conclusion="failure"),
            make_job(
                2002,
                run_id=201,
                partition=1,
                status="in_progress",
                conclusion=None,
            ),
        ]
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": [run]}, jobs, dates=[DEC23]),
        "nightly-test-1-npu-a3",
    )

    assert cell_for(row, DEC23) == expected_cell(
        DEC23, "fail", run_ids=[201], job_ids=[2001, 2002]
    )


# --- missing rows, conditional rows, and precedence -------------------------


def test_row_missing_when_absent_from_valid_run() -> None:
    run23 = make_run(101, created_at=RUN_CREATED[DEC23])
    run24 = make_run(102, created_at=RUN_CREATED[DEC24])
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                suite="nightly-test-1-npu-a3",
                tests_passed=10,
                tests_total=10,
            ),
            make_job(
                1002,
                run_id=101,
                suite="nightly-test-2-npu-a3",
                tests_passed=5,
                tests_total=5,
            ),
        ],
        102: [
            make_job(
                1003,
                run_id=102,
                suite="nightly-test-1-npu-a3",
                tests_passed=10,
                tests_total=10,
            )
        ],
    }

    matrix = build(
        [DAILY_LINE],
        {"npu_nightly": [run23, run24]},
        jobs,
        dates=[DEC23, DEC24],
    )

    row_b = row_for(matrix, "nightly-test-2-npu-a3")
    assert cell_for(row_b, DEC23) == expected_cell(
        DEC23, "pass", run_ids=[101], job_ids=[1002], tests_passed=5, tests_total=5
    )
    # Dec 24 has a valid run (102), but no job for this row -> row-level missing.
    assert cell_for(row_b, DEC24) == expected_cell(DEC24, "missing", run_ids=[102])

    row_a = row_for(matrix, "nightly-test-1-npu-a3")
    assert cell_for(row_a, DEC24) == expected_cell(
        DEC24,
        "pass",
        run_ids=[102],
        job_ids=[1003],
        tests_passed=10,
        tests_total=10,
    )


def test_row_first_observed_late_is_not_retroactively_missing() -> None:
    run23 = make_run(101, created_at=RUN_CREATED[DEC23])
    run24 = make_run(102, created_at=RUN_CREATED[DEC24])
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                suite="nightly-test-1-npu-a3",
                tests_passed=10,
                tests_total=10,
            )
        ],
        102: [
            make_job(
                1002,
                run_id=102,
                suite="nightly-test-1-npu-a3",
                tests_passed=10,
                tests_total=10,
            ),
            make_job(
                1003,
                run_id=102,
                suite="nightly-test-2-npu-a3",
                tests_passed=5,
                tests_total=5,
            ),
        ],
    }

    matrix = build([DAILY_LINE], {"npu_nightly": [run23, run24]}, jobs)

    late = row_for(matrix, "nightly-test-2-npu-a3")
    # First observed on Dec 24: never retroactively missing on Dec 23.
    assert cell_for(late, DEC23) == expected_cell(DEC23, "not_scheduled")
    assert cell_for(late, DEC24) == expected_cell(
        DEC24, "pass", run_ids=[102], job_ids=[1003], tests_passed=5, tests_total=5
    )
    # After it exists, a missed expected date is still missing.
    assert cell_for(late, DEC25) == expected_cell(DEC25, "missing")

    existing = row_for(matrix, "nightly-test-1-npu-a3")
    assert cell_for(existing, DEC23)["state"] == "pass"
    assert cell_for(existing, DEC24)["state"] == "pass"
    assert cell_for(existing, DEC25) == expected_cell(DEC25, "missing")


def test_first_seen_counts_jobs_observed_before_the_window() -> None:
    pre_window = make_run(100, created_at=parse_utc("2026-12-21T16:00:00Z"))
    run23 = make_run(101, created_at=RUN_CREATED[DEC23])
    run24 = make_run(102, created_at=RUN_CREATED[DEC24])
    jobs = {
        100: [
            make_job(
                1000,
                run_id=100,
                suite="nightly-test-2-npu-a3",
                tests_passed=5,
                tests_total=5,
            )
        ],
        101: [make_job(1001, run_id=101, suite="nightly-test-1-npu-a3")],
        102: [
            make_job(1002, run_id=102, suite="nightly-test-1-npu-a3"),
            make_job(
                1003,
                run_id=102,
                suite="nightly-test-2-npu-a3",
                tests_passed=5,
                tests_total=5,
            ),
        ],
    }

    matrix = build(
        [DAILY_LINE],
        {"npu_nightly": [pre_window, run23, run24]},
        jobs,
        dates=[DEC23, DEC24],
    )

    # The row already existed before the window, so its Dec 23 absence is missing.
    row_b = row_for(matrix, "nightly-test-2-npu-a3")
    assert cell_for(row_b, DEC23) == expected_cell(
        DEC23, "missing", run_ids=[101]
    )
    assert cell_for(row_b, DEC24) == expected_cell(
        DEC24, "pass", run_ids=[102], job_ids=[1003], tests_passed=5, tests_total=5
    )


def test_invalid_runs_observe_rows_but_do_not_contribute_cells() -> None:
    valid = make_run(101, created_at=RUN_CREATED[DEC23])
    invalid = make_run(
        102,
        conclusion="skipped",
        created_at=parse_utc("2026-12-22T17:00:00Z"),
    )
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                suite="nightly-test-1-npu-a3",
                tests_passed=10,
                tests_total=10,
            )
        ],
        102: [
            make_job(
                1002,
                run_id=102,
                suite="nightly-test-2-npu-a3",
                conclusion="skipped",
            )
        ],
    }

    matrix = build(
        [DAILY_LINE],
        {"npu_nightly": [valid, invalid]},
        jobs,
        dates=[DEC23, DEC24],
    )

    row_b = row_for(matrix, "nightly-test-2-npu-a3")
    assert cell_for(row_b, DEC23) == expected_cell(
        DEC23, "missing", run_ids=[101]
    )
    assert cell_for(row_b, DEC24) == expected_cell(DEC24, "missing")

    row_a = row_for(matrix, "nightly-test-1-npu-a3")
    assert cell_for(row_a, DEC23) == expected_cell(
        DEC23, "pass", run_ids=[101], job_ids=[1001], tests_passed=10, tests_total=10
    )


def test_conditional_rows_absent_from_run_date_are_conditional_not_missing() -> None:
    runs = [
        make_run(101, created_at=RUN_CREATED[DEC23]),
        make_run(102, created_at=RUN_CREATED[DEC24]),
    ]
    jobs = {
        101: [
            make_job(1001, run_id=101, partition=0, tests_passed=30, tests_total=30),
            make_job(
                1002,
                run_id=101,
                suite="multi-node-poc-accuracy-odd-day",
                partition=None,
                case="deepseek_v4_flash_w8a8",
                kind="multi-node",
                conditional=True,
                hardware="a3",
            ),
        ],
        102: [
            make_job(1003, run_id=102, partition=0, tests_passed=30, tests_total=30),
            make_job(
                1004,
                run_id=102,
                suite="multi-node-poc-accuracy-even-day",
                partition=None,
                case="deepseek_v4_flash_w8a8",
                kind="multi-node",
                conditional=True,
                hardware="a3",
            ),
        ],
    }

    matrix = build([DAILY_LINE], {"npu_nightly": runs}, jobs)

    normal = row_for(matrix, "nightly-test-1-npu-a3")
    odd = row_for(
        matrix, "multi-node-poc-accuracy-odd-day", "deepseek_v4_flash_w8a8"
    )
    even = row_for(
        matrix, "multi-node-poc-accuracy-even-day", "deepseek_v4_flash_w8a8"
    )
    assert normal["conditional"] is False
    assert odd["conditional"] is True
    assert even["conditional"] is True

    assert cell_for(odd, DEC23) == expected_cell(
        DEC23, "pass", run_ids=[101], job_ids=[1002]
    )
    # The even-day row is first observed on Dec 24; Dec 23 is before it existed.
    assert cell_for(even, DEC23) == expected_cell(DEC23, "not_scheduled")
    assert cell_for(odd, DEC24) == expected_cell(DEC24, "conditional", run_ids=[102])
    assert cell_for(even, DEC24) == expected_cell(
        DEC24, "pass", run_ids=[102], job_ids=[1004]
    )
    # Dec 25 has no valid run and a missed slot -> missing beats conditional.
    for row in (odd, even):
        assert cell_for(row, DEC25) == expected_cell(DEC25, "missing")
    assert cell_for(normal, DEC24)["state"] == "pass"


def test_conditional_row_absent_on_two_run_day_is_conditional_with_all_run_ids() -> None:
    line = make_line(
        line_id="npu_nightly_pr",
        cron="0 8,20 * * *",
        conditional_jobs=("multi-node-poc-accuracy-odd-day",),
    )
    run23 = make_run(
        201,
        line_id="npu_nightly_pr",
        created_at=parse_utc("2026-12-22T20:00:00Z"),
    )
    run24a = make_run(
        202,
        line_id="npu_nightly_pr",
        created_at=parse_utc("2026-12-23T20:00:00Z"),
    )
    run24b = make_run(
        203,
        line_id="npu_nightly_pr",
        created_at=parse_utc("2026-12-24T08:00:00Z"),
    )
    jobs = {
        201: [
            make_job(
                2001,
                line_id="npu_nightly_pr",
                run_id=201,
                suite="multi-node-poc-accuracy-odd-day",
                partition=None,
                case="case-a",
                kind="multi-node",
                conditional=True,
                hardware="a3",
            )
        ],
        202: [
            make_job(
                2002,
                line_id="npu_nightly_pr",
                run_id=202,
                tests_passed=10,
                tests_total=10,
            )
        ],
        203: [
            make_job(
                2003,
                line_id="npu_nightly_pr",
                run_id=203,
                tests_passed=5,
                tests_total=5,
            )
        ],
    }

    matrix = build(
        [line],
        {"npu_nightly_pr": [run23, run24a, run24b]},
        jobs,
        dates=[DEC23, DEC24],
    )

    cond = row_for(
        matrix,
        "multi-node-poc-accuracy-odd-day",
        "case-a",
        line_id="npu_nightly_pr",
    )
    assert cond["conditional"] is True
    assert cell_for(cond, DEC23) == expected_cell(
        DEC23, "pass", run_ids=[201], job_ids=[2001]
    )
    assert cell_for(cond, DEC24) == expected_cell(
        DEC24, "conditional", run_ids=[202, 203]
    )

    normal = row_for(matrix, "nightly-test-1-npu-a3", line_id="npu_nightly_pr")
    # The normal row is first observed on Dec 24, so Dec 23 is not retroactively missing.
    assert cell_for(normal, DEC23) == expected_cell(DEC23, "not_scheduled")
    assert cell_for(normal, DEC24) == expected_cell(
        DEC24,
        "pass",
        run_ids=[202, 203],
        job_ids=[2002, 2003],
        tests_passed=15,
        tests_total=15,
    )


def test_row_conditional_true_from_observed_job_or_suite_pattern() -> None:
    line = make_line(
        line_id="cond_line",
        conditional_jobs=("multi-node-poc-accuracy-*",),
    )
    run = make_run(101, line_id="cond_line")
    jobs = {
        101: [
            make_job(
                1001,
                line_id="cond_line",
                run_id=101,
                suite="multi-node-poc-accuracy-odd-day",
                partition=None,
                case="case-a",
                kind="multi-node",
                conditional=False,
            ),
            make_job(
                1002,
                line_id="cond_line",
                run_id=101,
                suite="nightly-test-1-npu-a3",
                conditional=False,
            ),
            make_job(
                1003,
                line_id="cond_line",
                run_id=101,
                suite="nightly-test-2-npu-a3",
                conditional=True,
            ),
        ]
    }

    matrix = build([line], {"cond_line": [run]}, jobs, dates=[DEC23])

    pattern_row = row_for(
        matrix, "multi-node-poc-accuracy-odd-day", "case-a", line_id="cond_line"
    )
    plain_row = row_for(matrix, "nightly-test-1-npu-a3", line_id="cond_line")
    flagged_row = row_for(matrix, "nightly-test-2-npu-a3", line_id="cond_line")
    assert pattern_row["conditional"] is True
    assert flagged_row["conditional"] is True
    assert plain_row["conditional"] is False
    # A conditional row that has a job on the date uses the job's outcome.
    assert cell_for(pattern_row, DEC23)["state"] == "pass"
    assert cell_for(flagged_row, DEC23)["state"] == "pass"
    assert cell_for(plain_row, DEC23)["state"] == "pass"


def test_unobserved_conditional_patterns_do_not_create_rows() -> None:
    line = make_line(
        line_id="cond_line",
        conditional_jobs=("multi-node-poc-accuracy-odd-day",),
    )
    run = make_run(101, line_id="cond_line")
    jobs = {
        101: [
            make_job(
                1001,
                line_id="cond_line",
                run_id=101,
                suite="nightly-test-1-npu-a3",
            )
        ]
    }

    matrix = build([line], {"cond_line": [run]}, jobs, dates=[DEC23])

    assert [row["suite"] for row in matrix["rows"]] == ["nightly-test-1-npu-a3"]


@pytest.mark.parametrize(
    ("run_status", "run_conclusion", "cond_status", "cond_conclusion", "expected_state"),
    [
        ("completed", "success", "completed", "success", "pass"),
        ("completed", "failure", "completed", "failure", "fail"),
        ("completed", "success", "completed", "skipped", "skip"),
        ("in_progress", None, "in_progress", None, "running"),
    ],
)
def test_conditional_row_with_job_uses_job_outcome(
    run_status: str | None,
    run_conclusion: str | None,
    cond_status: str | None,
    cond_conclusion: str | None,
    expected_state: str,
) -> None:
    run = make_run(
        101,
        status=run_status,
        conclusion=run_conclusion,
        created_at=RUN_CREATED[DEC23],
    )
    normal_conclusion = "success" if run_status == "in_progress" else run_conclusion
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                partition=0,
                conclusion=normal_conclusion,
                tests_passed=30,
                tests_total=30,
            ),
            make_job(
                1002,
                run_id=101,
                suite="multi-node-poc-accuracy-odd-day",
                partition=None,
                case="case-a",
                kind="multi-node",
                conditional=True,
                hardware="a3",
                status=cond_status,
                conclusion=cond_conclusion,
            ),
        ]
    }

    row = row_for(
        build(
            [DAILY_LINE],
            {"npu_nightly": [run]},
            jobs,
            dates=[DEC23, DEC24],
        ),
        "multi-node-poc-accuracy-odd-day",
        "case-a",
    )

    assert cell_for(row, DEC23)["state"] == expected_state


# --- schedule expectations --------------------------------------------------


def test_weekly_monday_is_not_scheduled_even_for_conditional_rows() -> None:
    run = make_run(
        601,
        line_id="weekly_line",
        created_at=parse_utc("2026-12-20T00:00:00Z"),
    )
    jobs = {
        601: [
            make_job(
                6001,
                line_id="weekly_line",
                run_id=601,
                suite="weekly-test-npu-a3",
                partition=None,
                hardware="a3",
                tests_passed=12,
                tests_total=12,
            ),
            make_job(
                6002,
                line_id="weekly_line",
                run_id=601,
                suite="weekly-cond",
                partition=None,
                case="case-a",
                kind="multi-node",
                conditional=True,
                hardware="a3",
            ),
        ]
    }

    matrix = build(
        [WEEKLY_LINE],
        {"weekly_line": [run]},
        jobs,
        dates=[DEC20, DEC21, DEC22],
        now=parse_utc("2026-12-22T00:00:00Z"),
    )

    normal = row_for(matrix, "weekly-test-npu-a3", line_id="weekly_line")
    cond = row_for(matrix, "weekly-cond", "case-a", line_id="weekly_line")
    assert normal["conditional"] is False
    assert cond["conditional"] is True
    assert cell_for(normal, DEC20) == expected_cell(
        DEC20,
        "pass",
        run_ids=[601],
        job_ids=[6001],
        tests_passed=12,
        tests_total=12,
    )
    for row in (normal, cond):
        for day in (DEC21, DEC22):
            assert cell_for(row, day) == expected_cell(day, "not_scheduled")


@pytest.mark.parametrize(
    ("now", "expected_state"),
    [
        (parse_utc("2026-12-20T03:00:00Z"), "not_scheduled"),
        (parse_utc("2026-12-20T04:00:00Z"), "not_scheduled"),
        (parse_utc("2026-12-20T04:01:00Z"), "missing"),
    ],
)
def test_expected_weekly_date_is_not_scheduled_while_pending_then_missing(
    now: datetime,
    expected_state: str,
) -> None:
    # An all-skipped run observes the row but is not a valid run.
    run = make_run(
        601,
        line_id="weekly_line",
        conclusion="skipped",
        created_at=parse_utc("2026-12-20T00:00:00Z"),
    )
    jobs = {
        601: [
            make_job(
                6001,
                line_id="weekly_line",
                run_id=601,
                suite="weekly-cond",
                partition=None,
                case="case-a",
                kind="multi-node",
                conditional=True,
                conclusion="skipped",
                hardware="a3",
            )
        ]
    }

    matrix = build(
        [WEEKLY_LINE],
        {"weekly_line": [run]},
        jobs,
        dates=[DEC20, DEC21],
        now=now,
    )

    cond = row_for(matrix, "weekly-cond", "case-a", line_id="weekly_line")
    assert cond["conditional"] is True
    assert cell_for(cond, DEC20) == expected_cell(DEC20, expected_state)
    assert cell_for(cond, DEC21) == expected_cell(DEC21, "not_scheduled")


def test_missing_when_expected_slot_is_missed_and_no_valid_run() -> None:
    run = make_run(101, created_at=RUN_CREATED[DEC23])
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                suite="nightly-test-1-npu-a3",
                tests_passed=30,
                tests_total=30,
            )
        ]
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": [run]}, jobs),
        "nightly-test-1-npu-a3",
    )

    assert cell_for(row, DEC23)["state"] == "pass"
    for day in (DEC24, DEC25):
        assert cell_for(row, day) == expected_cell(day, "missing")


# --- filtering and defensive behavior ---------------------------------------


def test_non_schedule_runs_are_ignored() -> None:
    scheduled = make_run(101, created_at=RUN_CREATED[DEC23])
    pull_request = make_run(
        102,
        event="pull_request",
        conclusion="failure",
        created_at=RUN_CREATED[DEC24],
    )
    dispatch = make_run(
        103,
        event="workflow_dispatch",
        conclusion="failure",
        created_at=RUN_CREATED[DEC25],
    )
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                suite="nightly-test-1-npu-a3",
                tests_passed=10,
                tests_total=10,
            )
        ],
        102: [
            make_job(
                1002,
                run_id=102,
                suite="nightly-test-1-npu-a3",
                conclusion="failure",
            ),
            make_job(
                1003,
                run_id=102,
                suite="nightly-test-9-npu-a3",
                partition=None,
                conclusion="failure",
            ),
        ],
        103: [
            make_job(
                1004,
                run_id=103,
                suite="nightly-test-1-npu-a3",
                conclusion="failure",
            )
        ],
    }

    matrix = build(
        [DAILY_LINE],
        {"npu_nightly": [scheduled, pull_request, dispatch]},
        jobs,
    )

    assert [row["suite"] for row in matrix["rows"]] == ["nightly-test-1-npu-a3"]
    row = matrix["rows"][0]
    assert cell_for(row, DEC23)["state"] == "pass"
    for day in (DEC24, DEC25):
        assert cell_for(row, day) == expected_cell(day, "missing")


def test_other_lines_and_runs_without_created_at_are_ignored() -> None:
    valid = make_run(101, created_at=RUN_CREATED[DEC23])
    other_line_run = make_run(
        201,
        line_id="other_line",
        created_at=RUN_CREATED[DEC23],
    )
    wrong_line_under_key = make_run(
        202,
        line_id="other_line",
        created_at=RUN_CREATED[DEC24],
    )
    no_created_at = make_run(203, created_at=None)
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                suite="nightly-test-1-npu-a3",
                tests_passed=10,
                tests_total=10,
            )
        ],
        201: [
            make_job(
                2001,
                line_id="other_line",
                run_id=201,
                suite="nightly-test-8-npu-a2",
            )
        ],
        202: [
            make_job(
                2002,
                line_id="other_line",
                run_id=202,
                suite="nightly-test-7-npu-a2",
            )
        ],
        203: [
            make_job(
                2003,
                run_id=203,
                suite="nightly-test-6-npu-a2",
            )
        ],
    }

    matrix = build(
        [DAILY_LINE],
        {
            "npu_nightly": [valid, wrong_line_under_key, no_created_at],
            "other_line": [other_line_run],
        },
        jobs,
    )

    assert [row["suite"] for row in matrix["rows"]] == ["nightly-test-1-npu-a3"]
    row = matrix["rows"][0]
    assert cell_for(row, DEC23) == expected_cell(
        DEC23, "pass", run_ids=[101], job_ids=[1001], tests_passed=10, tests_total=10
    )
    for day in (DEC24, DEC25):
        assert cell_for(row, day) == expected_cell(day, "missing")


def test_missing_runs_by_line_and_jobs_by_run_are_safe() -> None:
    missed_slots = [
        {"scheduled_at": "2026-12-22T16:00:00Z", "local_date": "2026-12-23"},
        {"scheduled_at": "2026-12-23T16:00:00Z", "local_date": "2026-12-24"},
        {"scheduled_at": "2026-12-24T16:00:00Z", "local_date": "2026-12-25"},
    ]
    assert build([DAILY_LINE], {}, {}) == {
        "window_days": 3,
        "columns": ["2026-12-23", "2026-12-24", "2026-12-25"],
        "rows": [],
        "slot_coverage": {
            "npu_nightly": {
                "expected": 3,
                "met": 0,
                "missed": 3,
                "pending": 0,
                "missed_slots": missed_slots,
                "pending_slots": [],
            }
        },
    }

    # A listed run with no jobs is invalid and observes no rows.
    assert build([DAILY_LINE], {"npu_nightly": [make_run(101)]}, {})["rows"] == []


def test_empty_dates_returns_empty_matrix() -> None:
    runs = {"npu_nightly": [make_run(101)]}
    jobs = {101: [make_job(1001, run_id=101)]}

    assert build([DAILY_LINE], runs, jobs, dates=[]) == {
        "window_days": 0,
        "columns": [],
        "rows": [],
        "slot_coverage": {
            "npu_nightly": {
                "expected": 0,
                "met": 0,
                "missed": 0,
                "pending": 0,
                "missed_slots": [],
                "pending_slots": [],
            }
        },
    }


def test_local_date_attribution_uses_display_timezone() -> None:
    line = TZ_LINE
    early = make_run(
        301,
        line_id="tz_line",
        created_at=parse_utc("2026-12-22T16:05:00Z"),
    )
    late = make_run(
        302,
        line_id="tz_line",
        created_at=parse_utc("2026-12-23T15:59:00Z"),
    )
    next_day = make_run(
        303,
        line_id="tz_line",
        created_at=parse_utc("2026-12-23T16:00:00Z"),
    )
    jobs = {
        301: [
            make_job(
                3001,
                line_id="tz_line",
                run_id=301,
                suite="nightly-test-1-npu-a3",
                tests_passed=10,
                tests_total=10,
            )
        ],
        302: [
            make_job(
                3002,
                line_id="tz_line",
                run_id=302,
                suite="nightly-test-1-npu-a3",
                tests_passed=5,
                tests_total=5,
            )
        ],
        303: [
            make_job(
                3003,
                line_id="tz_line",
                run_id=303,
                suite="nightly-test-2-npu-a3",
                tests_passed=1,
                tests_total=1,
            )
        ],
    }
    runs = {"tz_line": [early, late, next_day]}
    now = parse_utc("2026-12-25T00:00:00Z")

    matrix = build([line], runs, jobs, dates=[DEC23], now=now)

    assert [row["suite"] for row in matrix["rows"]] == ["nightly-test-1-npu-a3"]
    row = matrix["rows"][0]
    assert cell_for(row, DEC23) == expected_cell(
        DEC23,
        "pass",
        run_ids=[301, 302],
        job_ids=[3001, 3002],
        tests_passed=15,
        tests_total=15,
    )
    assert build([line], runs, jobs, dates=[DEC23], now=now, tz=SHANGHAI) == matrix


@pytest.mark.parametrize(
    ("unknown_passed", "unknown_total"),
    [(None, None), (20, None), (None, 30)],
)
def test_cell_tests_are_null_when_any_contributing_job_is_unknown(
    unknown_passed: int | None,
    unknown_total: int | None,
) -> None:
    runs = [make_run(101)]
    jobs = {
        101: [
            make_job(1001, run_id=101, partition=0, tests_passed=30, tests_total=30),
            make_job(
                1002,
                run_id=101,
                partition=1,
                tests_passed=unknown_passed,
                tests_total=unknown_total,
            ),
        ]
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": runs}, jobs, dates=[DEC23]),
        "nightly-test-1-npu-a3",
    )

    assert cell_for(row, DEC23) == expected_cell(DEC23, "pass", run_ids=[101], job_ids=[1001, 1002])


def test_build_cells_never_report_test_counts() -> None:
    run = make_run(
        501,
        line_id="npu_image",
        created_at=parse_utc("2026-12-22T14:00:00Z"),
    )
    jobs = {
        501: [
            make_job(
                5001,
                line_id="npu_image",
                run_id=501,
                suite="build amd64-a3",
                partition=None,
                kind="build",
                hardware="a3",
                tests_passed=7,
                tests_total=7,
            )
        ]
    }

    row = row_for(
        build([BUILD_LINE], {"npu_image": [run]}, jobs, dates=[DEC22]),
        "build amd64-a3",
        line_id="npu_image",
    )

    assert cell_for(row, DEC22) == expected_cell(
        DEC22, "pass", run_ids=[501], job_ids=[5001]
    )


def test_multiple_lines_keep_line_id_and_line_order() -> None:
    test_run = make_run(101, line_id="npu_nightly", created_at=RUN_CREATED[DEC23])
    build_run = make_run(
        501,
        line_id="npu_image",
        created_at=parse_utc("2026-12-22T14:00:00Z"),
    )
    jobs = {
        101: [
            make_job(
                1001,
                run_id=101,
                suite="nightly-test-1-npu-a3",
                tests_passed=10,
                tests_total=10,
            )
        ],
        501: [
            make_job(
                5001,
                line_id="npu_image",
                run_id=501,
                suite="build amd64-a3",
                partition=None,
                kind="build",
                hardware="a3",
            )
        ],
    }

    matrix = build(
        [BUILD_LINE, DAILY_LINE],
        {"npu_nightly": [test_run], "npu_image": [build_run]},
        jobs,
        dates=[DEC22, DEC23, DEC24],
    )

    assert [(row["line_id"], row["suite"]) for row in matrix["rows"]] == [
        ("npu_image", "build amd64-a3"),
        ("npu_nightly", "nightly-test-1-npu-a3"),
    ]


def test_naive_now_is_rejected() -> None:
    with pytest.raises(ValueError, match="now"):
        build([DAILY_LINE], {}, {}, now=datetime(2026, 12, 27, 0, 0))


def test_naive_run_created_at_is_rejected() -> None:
    run = make_run(101, created_at=datetime(2026, 12, 22, 16, 0))

    with pytest.raises(ValueError, match="run.created_at"):
        build([DAILY_LINE], {"npu_nightly": [run]}, {101: [make_job(1001, run_id=101)]})


def test_unsupported_line_kind_is_rejected() -> None:
    line = make_line(line_id="bad_line", kind="bogus")

    with pytest.raises(ValueError, match="unsupported line kind"):
        build([line], {}, {})


# --- persistent failure marker ---------------------------------------------


def test_persistent_failure_row_flagged_for_three_failed_days() -> None:
    runs = [
        make_run(101, conclusion="failure", created_at=RUN_CREATED[DEC23]),
        make_run(102, conclusion="failure", created_at=RUN_CREATED[DEC24]),
        make_run(103, conclusion="failure", created_at=RUN_CREATED[DEC25]),
    ]
    jobs = {
        101: [make_job(1001, run_id=101, conclusion="failure")],
        102: [make_job(1002, run_id=102, conclusion="failure")],
        103: [make_job(1003, run_id=103, conclusion="failure")],
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": runs}, jobs), "nightly-test-1-npu-a3"
    )

    assert row["failure_count"] == 3
    assert row["trailing_fail_streak"] == 3
    assert row["persistent_failure"] is True
    assert [cell["state"] for cell in row["cells"]] == ["fail", "fail", "fail"]


def test_persistent_failure_row_flagged_for_two_trailing_fails() -> None:
    # Two consecutive failed cells ending at the newest column are enough even
    # though the total failure count is only 2.
    runs = [
        make_run(101, conclusion="success", created_at=RUN_CREATED[DEC23]),
        make_run(102, conclusion="failure", created_at=RUN_CREATED[DEC24]),
        make_run(103, conclusion="failure", created_at=RUN_CREATED[DEC25]),
    ]
    jobs = {
        101: [make_job(1001, run_id=101)],
        102: [make_job(1002, run_id=102, conclusion="failure")],
        103: [make_job(1003, run_id=103, conclusion="failure")],
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": runs}, jobs), "nightly-test-1-npu-a3"
    )

    assert [cell["state"] for cell in row["cells"]] == ["pass", "fail", "fail"]
    assert row["failure_count"] == 2
    assert row["trailing_fail_streak"] == 2
    assert row["persistent_failure"] is True


def test_single_fail_closed_by_pass_is_not_persistent() -> None:
    runs = [
        make_run(101, conclusion="failure", created_at=RUN_CREATED[DEC23]),
        make_run(102, conclusion="success", created_at=RUN_CREATED[DEC24]),
    ]
    jobs = {
        101: [make_job(1001, run_id=101, conclusion="failure")],
        102: [make_job(1002, run_id=102)],
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": runs}, jobs), "nightly-test-1-npu-a3"
    )

    assert [cell["state"] for cell in row["cells"]][:2] == ["fail", "pass"]
    assert row["failure_count"] == 1
    assert row["trailing_fail_streak"] == 0
    assert row["persistent_failure"] is False


def test_stable_pass_row_is_not_persistent() -> None:
    runs = [
        make_run(101, created_at=RUN_CREATED[DEC23]),
        make_run(102, created_at=RUN_CREATED[DEC24]),
        make_run(103, created_at=RUN_CREATED[DEC25]),
    ]
    jobs = {
        101: [make_job(1001, run_id=101)],
        102: [make_job(1002, run_id=102)],
        103: [make_job(1003, run_id=103)],
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": runs}, jobs), "nightly-test-1-npu-a3"
    )

    assert [cell["state"] for cell in row["cells"]] == ["pass", "pass", "pass"]
    assert row["failure_count"] == 0
    assert row["trailing_fail_streak"] == 0
    assert row["persistent_failure"] is False


def test_missing_cell_does_not_extend_or_count_as_fail_streak() -> None:
    runs = [
        make_run(101, conclusion="failure", created_at=RUN_CREATED[DEC23]),
        make_run(103, conclusion="success", created_at=RUN_CREATED[DEC25]),
    ]
    jobs = {
        101: [make_job(1001, run_id=101, conclusion="failure")],
        103: [make_job(1003, run_id=103)],
    }

    row = row_for(
        build([DAILY_LINE], {"npu_nightly": runs}, jobs), "nightly-test-1-npu-a3"
    )

    assert [cell["state"] for cell in row["cells"]] == ["fail", "missing", "pass"]
    assert row["failure_count"] == 1
    assert row["trailing_fail_streak"] == 0
    assert row["persistent_failure"] is False


def test_matrix_filters_excluded_analysis_and_recommendation_jobs_even_if_test_kind() -> None:
    runs = [make_run(101)]
    jobs = {
        101: [
            make_job(1001, run_id=101, tests_passed=10, tests_total=10),
            make_job(
                1002,
                run_id=101,
                suite="Recommend tests from coverage",
                partition=None,
                kind="test",
                hardware="a3",
                tests_passed=50,
                tests_total=50,
            ),
            make_job(
                1003,
                run_id=101,
                suite="Analyze failure report",
                partition=None,
                kind="test",
                hardware="a3",
                tests_passed=50,
                tests_total=50,
            ),
            make_job(
                1004,
                run_id=101,
                suite="cross-reference failures with recommendations",
                partition=None,
                kind="other",
                hardware=None,
            ),
            make_job(
                1005,
                run_id=101,
                suite="check-all-jobs",
                partition=None,
                kind="gate",
                hardware=None,
            ),
        ]
    }

    matrix = build([DAILY_LINE], {"npu_nightly": runs}, jobs, dates=[DEC23])

    assert [row["suite"] for row in matrix["rows"]] == ["nightly-test-1-npu-a3"]
    cell = cell_for(matrix["rows"][0], DEC23)
    assert cell["job_ids"] == [1001]
    assert cell["tests_passed"] == 10
    assert cell["tests_total"] == 10
