from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from collector.common.timeutil import SHANGHAI, UTC, parse_utc
from collector.nightly_ci.config import LineConfig, NightlyConfig, SlotConfig, load_config
from collector.nightly_ci.models import RunMeta
from collector.nightly_ci.schedule import (
    SLOT_EARLY_TOLERANCE_MINUTES,
    Slot,
    expected_local_dates,
    iter_slots,
    slot_state,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
REPO_CONFIG = REPO_ROOT / "config" / "nightly_ci.yml"

SLOT_AT = parse_utc("2026-12-22T16:00:00Z")
GRACE = 240


@pytest.fixture(scope="module")
def repo_config() -> NightlyConfig:
    return load_config(REPO_CONFIG)


@pytest.fixture
def slot() -> Slot:
    return Slot("npu_nightly", SLOT_AT, date(2026, 12, 23), GRACE)


def make_line(*slot_configs: SlotConfig, line_id: str = "custom_line") -> LineConfig:
    return LineConfig(
        id=line_id,
        label="Custom Line",
        vendor="npu",
        kind="test",
        repo="example/repo",
        workflow_file="custom-workflow.yml",
        expected_slots=slot_configs,
        conditional_jobs=(),
    )


# --- iter_slots: repo config slots -----------------------------------------


def test_npu_nightly_slots_and_local_dates_over_three_days(
    repo_config: NightlyConfig,
) -> None:
    line = repo_config.line("npu_nightly")
    since = parse_utc("2026-12-22T00:00:00Z")
    until = parse_utc("2026-12-25T00:00:00Z")

    slots = iter_slots(line, since, until, SHANGHAI)

    assert slots == [
        Slot("npu_nightly", parse_utc("2026-12-22T16:00:00Z"), date(2026, 12, 23), 240),
        Slot("npu_nightly", parse_utc("2026-12-23T16:00:00Z"), date(2026, 12, 24), 240),
        Slot("npu_nightly", parse_utc("2026-12-24T16:00:00Z"), date(2026, 12, 25), 240),
    ]
    assert [slot.scheduled_at for slot in slots] == [
        parse_utc("2026-12-22T16:00:00Z"),
        parse_utc("2026-12-23T16:00:00Z"),
        parse_utc("2026-12-24T16:00:00Z"),
    ]
    assert [slot.local_date for slot in slots] == [
        date(2026, 12, 23),
        date(2026, 12, 24),
        date(2026, 12, 25),
    ]
    assert all(slot.scheduled_at.tzinfo is timezone.utc for slot in slots)
    assert all(slot.line_id == "npu_nightly" for slot in slots)
    assert all(slot.grace_minutes == 240 for slot in slots)


def test_npu_nightly_pr_has_two_utc_slots_per_day(repo_config: NightlyConfig) -> None:
    line = repo_config.line("npu_nightly_pr")

    slots = iter_slots(
        line,
        parse_utc("2026-12-22T00:00:00Z"),
        parse_utc("2026-12-24T00:00:00Z"),
        SHANGHAI,
    )

    assert [(slot.scheduled_at, slot.local_date) for slot in slots] == [
        (parse_utc("2026-12-22T08:00:00Z"), date(2026, 12, 22)),
        (parse_utc("2026-12-22T20:00:00Z"), date(2026, 12, 23)),
        (parse_utc("2026-12-23T08:00:00Z"), date(2026, 12, 23)),
        (parse_utc("2026-12-23T20:00:00Z"), date(2026, 12, 24)),
    ]


def test_every_other_day_line_has_a_14z_slot_every_second_day() -> None:
    line = make_line(SlotConfig("0 14 */2 * *", "UTC", 240), line_id="every_other_day")

    slots = iter_slots(
        line,
        parse_utc("2026-12-22T00:00:00Z"),
        parse_utc("2026-12-27T00:00:00Z"),
        SHANGHAI,
    )

    assert [(slot.scheduled_at, slot.local_date) for slot in slots] == [
        (parse_utc("2026-12-23T14:00:00Z"), date(2026, 12, 23)),
        (parse_utc("2026-12-25T14:00:00Z"), date(2026, 12, 25)),
    ]


def test_weekly_line_has_a_sunday_midnight_utc_slot() -> None:
    line = make_line(SlotConfig("0 0 * * 0", "UTC", 240), line_id="weekly_line")

    slots = iter_slots(
        line,
        parse_utc("2026-12-19T00:00:00Z"),
        parse_utc("2027-01-04T00:00:00Z"),
        SHANGHAI,
    )

    assert [(slot.scheduled_at, slot.local_date) for slot in slots] == [
        (parse_utc("2026-12-20T00:00:00Z"), date(2026, 12, 20)),
        (parse_utc("2026-12-27T00:00:00Z"), date(2026, 12, 27)),
        (parse_utc("2027-01-03T00:00:00Z"), date(2027, 1, 3)),
    ]


def test_npu_image_14z_slot_is_22_local_same_day(repo_config: NightlyConfig) -> None:
    line = repo_config.line("npu_image")

    slots = iter_slots(
        line,
        parse_utc("2026-12-22T00:00:00Z"),
        parse_utc("2026-12-23T00:00:00Z"),
        SHANGHAI,
    )

    assert [(slot.scheduled_at, slot.local_date) for slot in slots] == [
        (parse_utc("2026-12-22T14:00:00Z"), date(2026, 12, 22)),
    ]


# --- iter_slots: range, timezone, and ordering behavior --------------------


def test_iter_slots_includes_slot_at_since_and_excludes_slot_at_until() -> None:
    line = make_line(SlotConfig("0 16 * * *", "UTC", 240))

    slots = iter_slots(
        line,
        parse_utc("2026-12-22T16:00:00Z"),
        parse_utc("2026-12-24T16:00:00Z"),
        SHANGHAI,
    )
    assert [slot.scheduled_at for slot in slots] == [
        parse_utc("2026-12-22T16:00:00Z"),
        parse_utc("2026-12-23T16:00:00Z"),
    ]

    after_since = iter_slots(
        line,
        parse_utc("2026-12-22T16:00:01Z"),
        parse_utc("2026-12-24T16:00:00Z"),
        SHANGHAI,
    )
    assert [slot.scheduled_at for slot in after_since] == [
        parse_utc("2026-12-23T16:00:00Z"),
    ]


def test_iter_slots_caps_iteration_at_until() -> None:
    line = make_line(SlotConfig("* * * * *", "UTC", 240))

    slots = iter_slots(
        line,
        parse_utc("2026-12-22T00:00:00Z"),
        parse_utc("2026-12-22T00:10:00Z"),
        SHANGHAI,
    )

    assert len(slots) == 10
    assert slots[0].scheduled_at == parse_utc("2026-12-22T00:00:00Z")
    assert slots[-1].scheduled_at == parse_utc("2026-12-22T00:09:00Z")


@pytest.mark.parametrize(
    ("since", "until"),
    [
        ("2026-12-22T00:00:00Z", "2026-12-22T00:00:00Z"),
        ("2026-12-23T00:00:00Z", "2026-12-22T00:00:00Z"),
    ],
    ids=["equal", "reversed"],
)
def test_iter_slots_returns_empty_list_for_empty_range(since: str, until: str) -> None:
    line = make_line(SlotConfig("0 16 * * *", "UTC", 240))

    assert iter_slots(line, parse_utc(since), parse_utc(until), SHANGHAI) == []


def test_iter_slots_evaluates_cron_in_slot_timezone_and_localizes_date() -> None:
    line = make_line(SlotConfig("0 0 * * *", "Asia/Shanghai", 120))
    since = parse_utc("2026-12-21T00:00:00Z")
    until = parse_utc("2026-12-23T00:00:00Z")

    in_shanghai = iter_slots(line, since, until, SHANGHAI)
    assert [(slot.scheduled_at, slot.local_date) for slot in in_shanghai] == [
        (parse_utc("2026-12-21T16:00:00Z"), date(2026, 12, 22)),
        (parse_utc("2026-12-22T16:00:00Z"), date(2026, 12, 23)),
    ]
    assert all(slot.grace_minutes == 120 for slot in in_shanghai)

    in_utc = iter_slots(line, since, until, UTC)
    assert [slot.scheduled_at for slot in in_utc] == [
        parse_utc("2026-12-21T16:00:00Z"),
        parse_utc("2026-12-22T16:00:00Z"),
    ]
    assert [slot.local_date for slot in in_utc] == [
        date(2026, 12, 21),
        date(2026, 12, 22),
    ]


def test_iter_slots_accepts_timezone_name_or_zoneinfo(repo_config: NightlyConfig) -> None:
    line = repo_config.line("npu_nightly")
    since = parse_utc("2026-12-22T00:00:00Z")
    until = parse_utc("2026-12-25T00:00:00Z")

    assert iter_slots(line, since, until, "Asia/Shanghai") == iter_slots(
        line, since, until, SHANGHAI
    )


def test_iter_slots_merges_multiple_slot_configs_in_time_order() -> None:
    line = make_line(
        SlotConfig("0 20 * * *", "UTC", 60),
        SlotConfig("0 8 * * *", "UTC", 240),
    )

    slots = iter_slots(
        line,
        parse_utc("2026-12-22T00:00:00Z"),
        parse_utc("2026-12-24T00:00:00Z"),
        SHANGHAI,
    )

    assert [(slot.scheduled_at, slot.grace_minutes) for slot in slots] == [
        (parse_utc("2026-12-22T08:00:00Z"), 240),
        (parse_utc("2026-12-22T20:00:00Z"), 60),
        (parse_utc("2026-12-23T08:00:00Z"), 240),
        (parse_utc("2026-12-23T20:00:00Z"), 60),
    ]


@pytest.mark.parametrize("field", ["since", "until"])
def test_iter_slots_rejects_naive_datetimes(field: str) -> None:
    line = make_line(SlotConfig("0 16 * * *", "UTC", 240))
    values = {
        "since": parse_utc("2026-12-22T00:00:00Z"),
        "until": parse_utc("2026-12-25T00:00:00Z"),
    }
    values[field] = values[field].replace(tzinfo=None)

    with pytest.raises(ValueError, match="timezone-aware"):
        iter_slots(line, values["since"], values["until"], SHANGHAI)


# --- expected_local_dates ---------------------------------------------------


def test_expected_local_dates_for_nightly_line(repo_config: NightlyConfig) -> None:
    line = repo_config.line("npu_nightly")

    assert expected_local_dates(line, date(2026, 12, 23), date(2026, 12, 25), SHANGHAI) == [
        date(2026, 12, 23),
        date(2026, 12, 24),
        date(2026, 12, 25),
    ]
    # The slot exactly at local end_date + 1 midnight is outside the range.
    assert expected_local_dates(line, date(2026, 12, 23), date(2026, 12, 24), SHANGHAI) == [
        date(2026, 12, 23),
        date(2026, 12, 24),
    ]


def test_expected_local_dates_for_every_other_day_line() -> None:
    line = make_line(SlotConfig("0 14 */2 * *", "UTC", 240), line_id="every_other_day")

    assert expected_local_dates(line, date(2026, 12, 22), date(2026, 12, 26), SHANGHAI) == [
        date(2026, 12, 23),
        date(2026, 12, 25),
    ]


def test_expected_local_dates_for_weekly_line() -> None:
    line = make_line(SlotConfig("0 0 * * 0", "UTC", 240), line_id="weekly_line")

    assert expected_local_dates(line, date(2026, 12, 19), date(2027, 1, 3), SHANGHAI) == [
        date(2026, 12, 20),
        date(2026, 12, 27),
        date(2027, 1, 3),
    ]


def test_expected_local_dates_is_empty_for_unscheduled_weekday() -> None:
    line = make_line(SlotConfig("0 0 * * 0", "UTC", 240), line_id="weekly_line")

    assert expected_local_dates(line, date(2026, 12, 21), date(2026, 12, 21), SHANGHAI) == []


def test_expected_local_dates_deduplicates_two_slots_on_one_local_day(
    repo_config: NightlyConfig,
) -> None:
    line = repo_config.line("npu_nightly_pr")

    assert expected_local_dates(line, date(2026, 12, 22), date(2026, 12, 24), SHANGHAI) == [
        date(2026, 12, 22),
        date(2026, 12, 23),
        date(2026, 12, 24),
    ]


def test_expected_local_dates_single_day_is_inclusive(repo_config: NightlyConfig) -> None:
    line = repo_config.line("npu_image")

    assert expected_local_dates(line, date(2026, 12, 22), date(2026, 12, 22), SHANGHAI) == [
        date(2026, 12, 22),
    ]
    assert expected_local_dates(line, date(2026, 12, 22), date(2026, 12, 23), SHANGHAI) == [
        date(2026, 12, 22),
        date(2026, 12, 23),
    ]


def test_expected_local_dates_returns_empty_when_end_is_before_start(
    repo_config: NightlyConfig,
) -> None:
    line = repo_config.line("npu_nightly")

    assert expected_local_dates(line, date(2026, 12, 25), date(2026, 12, 23), SHANGHAI) == []


def test_expected_local_dates_accepts_timezone_name(repo_config: NightlyConfig) -> None:
    line = repo_config.line("npu_nightly")

    assert expected_local_dates(
        line, date(2026, 12, 23), date(2026, 12, 25), "Asia/Shanghai"
    ) == expected_local_dates(line, date(2026, 12, 23), date(2026, 12, 25), SHANGHAI)


# --- slot_state -------------------------------------------------------------


def test_slot_early_tolerance_is_five_minutes() -> None:
    assert SLOT_EARLY_TOLERANCE_MINUTES == 5


@pytest.mark.parametrize(
    "offset",
    [
        timedelta(minutes=-5),
        timedelta(0),
        timedelta(minutes=1),
        timedelta(minutes=GRACE),
    ],
    ids=["early-tolerance-edge", "on-time", "one-minute-late", "grace-edge"],
)
def test_slot_is_met_when_run_created_within_window(
    slot: Slot,
    run_factory: Callable[..., RunMeta],
    offset: timedelta,
) -> None:
    run = run_factory(created_at=SLOT_AT + offset)
    now = SLOT_AT + timedelta(minutes=GRACE, hours=1)

    assert slot_state(slot, [run], now) == "met"


@pytest.mark.parametrize(
    "offset",
    [
        timedelta(minutes=-5, seconds=-1),
        timedelta(minutes=GRACE, seconds=1),
        timedelta(hours=5),
    ],
    ids=["too-early", "just-past-grace", "five-hours-late"],
)
def test_slot_ignores_runs_outside_window(
    slot: Slot,
    run_factory: Callable[..., RunMeta],
    offset: timedelta,
) -> None:
    run = run_factory(created_at=SLOT_AT + offset)
    now = SLOT_AT + timedelta(minutes=GRACE, hours=1)

    assert slot_state(slot, [run], now) == "missed"


@pytest.mark.parametrize(
    "offset",
    [timedelta(hours=-1), timedelta(0), timedelta(minutes=GRACE)],
    ids=["before-slot", "at-slot", "grace-edge"],
)
def test_slot_is_pending_before_grace_expires_without_run(
    slot: Slot, offset: timedelta
) -> None:
    now = SLOT_AT + offset

    assert slot_state(slot, [], now) == "pending"


@pytest.mark.parametrize(
    "offset",
    [timedelta(minutes=GRACE, seconds=1), timedelta(hours=5)],
    ids=["one-second-past-grace", "five-hours-past-grace"],
)
def test_slot_is_missed_after_grace_without_run(slot: Slot, offset: timedelta) -> None:
    now = SLOT_AT + offset

    assert slot_state(slot, [], now) == "missed"


def test_slot_is_pending_when_only_early_run_exists_and_grace_not_expired(
    slot: Slot, run_factory: Callable[..., RunMeta]
) -> None:
    run = run_factory(created_at=SLOT_AT - timedelta(minutes=5, seconds=1))

    assert slot_state(slot, [run], SLOT_AT) == "pending"


def test_slot_is_met_when_any_run_matches_even_if_others_are_outside_window(
    slot: Slot, run_factory: Callable[..., RunMeta]
) -> None:
    runs = [
        run_factory(run_id=1, created_at=SLOT_AT + timedelta(hours=5)),
        run_factory(run_id=2, created_at=SLOT_AT + timedelta(minutes=2)),
        run_factory(run_id=3, created_at=SLOT_AT - timedelta(hours=1)),
    ]

    assert slot_state(slot, runs, SLOT_AT + timedelta(hours=6)) == "met"


def test_slot_ignores_runs_from_another_line(
    slot: Slot, run_factory: Callable[..., RunMeta]
) -> None:
    run = run_factory(line_id="npu_nightly_pr", created_at=SLOT_AT + timedelta(minutes=1))
    now = SLOT_AT + timedelta(minutes=GRACE, seconds=1)

    assert slot_state(slot, [run], now) == "missed"


def test_slot_ignores_runs_without_created_at(
    slot: Slot, run_factory: Callable[..., RunMeta]
) -> None:
    runs = [
        run_factory(run_id=1, created_at=None),
        run_factory(run_id=2, created_at=None),
    ]

    assert slot_state(slot, runs, SLOT_AT) == "pending"
    assert slot_state(slot, runs, SLOT_AT + timedelta(minutes=GRACE, seconds=1)) == "missed"


@pytest.mark.parametrize("target", ["now", "slot", "run"])
def test_slot_state_rejects_naive_datetimes(
    slot: Slot,
    run_factory: Callable[..., RunMeta],
    target: str,
) -> None:
    now: datetime = SLOT_AT + timedelta(minutes=10)
    run = run_factory(created_at=SLOT_AT + timedelta(minutes=1))
    if target == "now":
        now = now.replace(tzinfo=None)
    elif target == "slot":
        slot = Slot(slot.line_id, slot.scheduled_at.replace(tzinfo=None), slot.local_date, GRACE)
    else:
        run = run_factory(created_at=(SLOT_AT + timedelta(minutes=1)).replace(tzinfo=None))

    with pytest.raises(ValueError, match="timezone-aware"):
        slot_state(slot, [run], now)
