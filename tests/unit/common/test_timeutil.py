from datetime import date, datetime, timezone

from collector.common.timeutil import SHANGHAI, date_str, local_date, parse_utc, window_dates


def test_parse_utc_treats_z_as_utc() -> None:
    assert parse_utc("2026-12-23T16:05:00Z") == datetime(2026, 12, 23, 16, 5, tzinfo=timezone.utc)


def test_local_date_uses_shanghai_day_boundary() -> None:
    assert local_date(parse_utc("2026-12-23T16:05:00Z"), SHANGHAI) == date(2026, 12, 24)
    assert local_date(parse_utc("2026-12-23T15:59:00Z"), SHANGHAI) == date(2026, 12, 23)


def test_window_dates_are_ascending_and_inclusive() -> None:
    dates = window_dates(date(2026, 12, 24), 7)
    assert dates[0] == date(2026, 12, 18)
    assert dates[-1] == date(2026, 12, 24)
    assert dates == [
        date(2026, 12, 18),
        date(2026, 12, 19),
        date(2026, 12, 20),
        date(2026, 12, 21),
        date(2026, 12, 22),
        date(2026, 12, 23),
        date(2026, 12, 24),
    ]
    assert len(window_dates(date(2026, 12, 24), 14)) == 14


def test_date_str_formats_iso_date() -> None:
    assert date_str(date(2026, 12, 24)) == "2026-12-24"
