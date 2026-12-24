"""Unit tests for NPU PR aggregations, coverage gaps, and upstream re-bucketing."""

from __future__ import annotations

from datetime import date

from collector.npu_prs.aggregate import (
    aggregate_merged,
    aggregate_open,
    aggregate_upstream,
    coverage_block,
    covered_from,
    upstream_search_days,
)
from tests.unit.npu_prs.support import make_pr


def pr(number: int, merged_at: str, author: str = "alice", repo: str = "sgl-project/sglang"):
    return {
        "number": number,
        "repo": repo,
        "author": author,
        "merged_at": merged_at,
        "state": "merged",
        "sections": [],
    }


# --- coverage ---------------------------------------------------------------


def test_coverage_block_lists_gaps_and_never_zero_fills_uncovered_dates() -> None:
    start, end = date(2026, 12, 21), date(2026, 12, 24)
    covered = {date(2026, 12, 21), date(2026, 12, 24)}
    block = coverage_block(start, end, covered)
    assert block == {
        "complete": False,
        "gap_dates": ["2026-12-22", "2026-12-23"],
        "covered_days": 2,
        "total_days": 4,
    }
    assert covered_from(start, end, covered) == "2026-12-21"
    assert coverage_block(start, end, [date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 23), date(2026, 12, 24)]) == {
        "complete": True,
        "gap_dates": [],
        "covered_days": 4,
        "total_days": 4,
    }
    assert covered_from(start, end, []) is None
    # Out-of-window dates do not count as coverage.
    assert coverage_block(start, end, [date(2026, 12, 20), date(2026, 12, 25)])["covered_days"] == 0
    assert covered_from(start, end, [date(2026, 12, 20), date(2026, 12, 25)]) is None


# --- merged aggregation -----------------------------------------------------


def test_aggregate_merged_uses_shanghai_days_and_only_covered_keys() -> None:
    start, end = date(2026, 12, 20), date(2026, 12, 23)
    covered = {start, date(2026, 12, 22), date(2026, 12, 23)}  # Dec 21 failed
    prs = [
        pr(1, "2026-12-20T02:00:00Z", author="alice"),  # local Dec 20
        pr(2, "2026-12-20T17:00:00Z", author="bob"),  # local Dec 21 (gap!)
        pr(3, "2026-12-21T17:30:00Z", author="bob"),  # local Dec 22
        pr(4, "2026-12-22T17:00:00Z", author="alice"),  # local Dec 23
        pr(5, "2026-12-22T18:00:00Z", author="carol"),  # local Dec 23
    ]
    stats = aggregate_merged(prs, start=start, end=end, covered_dates=covered)
    assert stats["by_day"] == {
        "2026-12-20": 1,
        "2026-12-22": 1,
        "2026-12-23": 2,
    }
    assert "2026-12-21" not in stats["by_day"]  # gap, not 0
    assert stats["total"] == 5
    assert stats["contributors"] == 3
    assert stats["covered_days"] == 3
    assert stats["by_author"] == [
        {"login": "alice", "count": 2},
        {"login": "bob", "count": 2},
        {"login": "carol", "count": 1},
    ]
    assert stats["by_section"] == [
        {"id": "uncategorized", "label": "Uncategorized", "count": 5}
    ]
    assert stats["by_repo"] == {"sgl-project/sglang": 5}


def test_aggregate_merged_zero_fills_covered_days_but_not_gaps() -> None:
    start, end = date(2026, 12, 21), date(2026, 12, 24)
    covered = {date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 24)}  # Dec 23 gap
    stats = aggregate_merged(
        [pr(1, "2026-12-24T01:00:00Z")], start=start, end=end, covered_dates=covered
    )
    assert stats["by_day"] == {
        "2026-12-21": 0,
        "2026-12-22": 0,
        "2026-12-24": 1,
    }
    assert "2026-12-23" not in stats["by_day"]
    assert stats["by_author"] == [{"login": "alice", "count": 1}]


def test_aggregate_merged_author_sort_is_deterministic() -> None:
    start = end = date(2026, 12, 24)
    prs = [
        pr(1, "2026-12-24T01:00:00Z", author="Bob"),
        pr(2, "2026-12-24T02:00:00Z", author="alice"),
        pr(3, "2026-12-24T03:00:00Z", author="alice"),
    ]
    stats = aggregate_merged(prs, start=start, end=end, covered_dates={start})
    # Count desc, then case-insensitive login, then exact login.
    assert stats["by_author"] == [
        {"login": "alice", "count": 2},
        {"login": "Bob", "count": 1},
    ]


# --- open aggregation -------------------------------------------------------


def test_aggregate_open() -> None:
    open_prs = [
        {"number": 1, "repo": "sgl-project/sglang", "author": "alice", "state": "open"},
        {"number": 2, "repo": "sgl-project/sglang", "author": "alice", "state": "open"},
        {"number": 3, "repo": "sgl-project/sglang", "author": "bob", "state": "open"},
    ]
    stats = aggregate_open(open_prs)
    assert stats == {
        "total": 3,
        "by_author": [
            {"login": "alice", "count": 2},
            {"login": "bob", "count": 1},
        ],
        "by_section": [{"id": "uncategorized", "label": "Uncategorized", "count": 3}],
        "by_repo": {"sgl-project/sglang": 3},
    }


# --- upstream ---------------------------------------------------------------


def test_upstream_search_days_include_previous_utc_day() -> None:
    assert upstream_search_days(date(2026, 12, 21), date(2026, 12, 24)) == [
        date(2026, 12, 20),
        date(2026, 12, 21),
        date(2026, 12, 22),
        date(2026, 12, 23),
        date(2026, 12, 24),
    ]


def test_aggregate_upstream_rebuckets_by_shanghai_day_and_keeps_utc_audit() -> None:
    start, end = date(2026, 12, 21), date(2026, 12, 24)
    search_days = upstream_search_days(start, end)
    # UTC Dec 21: 3 merged, one at 17:00 -> local Dec 22.
    days = {
        date(2026, 12, 20): [make_pr(100, merged_at="2026-12-20T10:00:00Z", labels=())],
        date(2026, 12, 21): [
            make_pr(101, merged_at="2026-12-21T01:00:00Z", labels=()),
            make_pr(102, merged_at="2026-12-21T08:00:00Z", labels=()),
            make_pr(103, merged_at="2026-12-21T17:00:00Z", labels=()),
        ],
        date(2026, 12, 22): [
            make_pr(104, merged_at="2026-12-22T00:30:00Z", labels=()),
        ],
        date(2026, 12, 23): [
            make_pr(105, merged_at="2026-12-23T16:30:00Z", labels=()),  # local Dec 24
        ],
        date(2026, 12, 24): [],
    }
    agg = aggregate_upstream(
        days,
        search_days=search_days,
        covered_search_days=set(days),
        start=start,
        end=end,
    )
    # Local: Dec 21 = UTC Dec 20 16:00..Dec 21 16:00 -> 101, 102 (2)
    #        Dec 22 = 103 + 104 (2); Dec 23 = 0; Dec 24 = 105 (1)
    assert agg["by_day"] == {
        "2026-12-21": 2,
        "2026-12-22": 2,
        "2026-12-23": 0,
        "2026-12-24": 1,
    }
    # UTC audit counts: Dec 21 = 3, Dec 22 = 1, Dec 23 = 1, Dec 24 = 0.
    assert agg["by_day_utc"] == {
        "2026-12-21": 3,
        "2026-12-22": 1,
        "2026-12-23": 1,
        "2026-12-24": 0,
    }
    assert agg["covered_from"] == "2026-12-21"
    assert agg["coverage"] == {
        "complete": True,
        "gap_dates": [],
        "covered_days": 4,
        "total_days": 4,
    }
    assert agg["search_coverage"] == {
        "from": "2026-12-20",
        "to": "2026-12-24",
        "covered_days": 5,
        "total_days": 5,
        "failed_days": [],
    }


def test_aggregate_upstream_failed_day_creates_two_local_gaps_not_zeros() -> None:
    start, end = date(2026, 12, 21), date(2026, 12, 24)
    search_days = upstream_search_days(start, end)
    days = {
        date(2026, 12, 20): [],
        date(2026, 12, 21): [make_pr(101, merged_at="2026-12-21T01:00:00Z", labels=())],
        # UTC Dec 22 failed: missing from days.
        date(2026, 12, 23): [
            make_pr(105, merged_at="2026-12-23T17:00:00Z", labels=())  # local Dec 24
        ],
        date(2026, 12, 24): [make_pr(106, merged_at="2026-12-24T01:00:00Z", labels=())],
    }
    agg = aggregate_upstream(
        days,
        search_days=search_days,
        covered_search_days=set(days),
        start=start,
        end=end,
    )
    # Local Dec 21 needs UTC Dec 20+21 (ok); Dec 22 needs 21+22 (22 missing);
    # Dec 23 needs 22+23 (22 missing); Dec 24 needs 23+24 (ok).
    assert agg["by_day"] == {"2026-12-21": 1, "2026-12-24": 2}
    assert agg["coverage"] == {
        "complete": False,
        "gap_dates": ["2026-12-22", "2026-12-23"],
        "covered_days": 2,
        "total_days": 4,
    }
    assert agg["covered_from"] == "2026-12-21"
    assert agg["by_day_utc"] == {
        "2026-12-21": 1,
        "2026-12-23": 1,
        "2026-12-24": 1,
    }
    assert "2026-12-22" not in agg["by_day_utc"]
    assert agg["search_coverage"]["failed_days"] == ["2026-12-22"]
    assert agg["search_coverage"]["covered_days"] == 4
    assert agg["search_coverage"]["total_days"] == 5


def test_aggregate_upstream_deduplicates_items_and_ignores_unmerged() -> None:
    start = end = date(2026, 12, 24)
    days = {
        date(2026, 12, 23): [make_pr(1, merged_at="2026-12-23T17:00:00Z", labels=())],
        date(2026, 12, 24): [
            make_pr(1, merged_at="2026-12-23T17:00:00Z", labels=()),  # duplicate
            make_pr(2, merged_at="2026-12-24T01:00:00Z", labels=()),
            {"number": 3, "state": "closed", "pull_request": {"merged_at": None}},
        ],
    }
    agg = aggregate_upstream(
        days,
        search_days=upstream_search_days(start, end),
        covered_search_days=set(days),
        start=start,
        end=end,
    )
    assert agg["by_day"] == {"2026-12-24": 2}
    assert agg["coverage"]["complete"] is True
