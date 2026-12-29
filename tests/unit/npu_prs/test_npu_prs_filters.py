"""Unit tests for NPU PR inclusion, normalization, and window rules."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from collector.common.timeutil import UTC, parse_utc
from collector.npu_prs.config import load_config
from collector.npu_prs.filters import (
    dedupe_prs,
    item_labels,
    item_merged_at,
    item_merged_local_date,
    match_inclusion,
    merge_window,
    normalize_merged_pr,
    normalize_open_pr,
    sort_merged_prs,
    window_local_dates,
)
from tests.unit.npu_prs.support import make_pr

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG = load_config(REPO_ROOT / "config" / "npu_prs.yml")
INCLUSION = CONFIG.inclusion
START = date(2025, 12, 25)
END = date(2026, 12, 24)


def merged_pr(item, *, start=START, end=END):
    return normalize_merged_pr(
        item, repo="sgl-project/sglang", inclusion=INCLUSION, start=start, end=end
    )


def open_pr(item):
    return normalize_open_pr(item, repo="sgl-project/sglang", inclusion=INCLUSION)


# --- window -----------------------------------------------------------------


def test_merge_window_uses_asia_shanghai_calendar_dates() -> None:
    # 16:30 UTC on Dec 24 is already Dec 25 in Asia/Shanghai.
    start, end = merge_window(parse_utc("2026-12-24T16:30:00Z"), 365)
    assert end == date(2026, 12, 25)
    assert start == date(2025, 12, 26)
    assert (end - start).days + 1 == 365
    # 15:59 UTC on Dec 24 is still Dec 24 in Asia/Shanghai.
    start2, end2 = merge_window(parse_utc("2026-12-24T15:59:59Z"), 365)
    assert (start2, end2) == (date(2025, 12, 25), date(2026, 12, 24))
    assert len(window_local_dates(start2, end2)) == 365


def test_merge_window_rejects_naive_now_and_bad_days() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        merge_window(datetime(2026, 12, 24, 12, 0, 0), 365)
    with pytest.raises(ValueError, match="history_days"):
        merge_window(parse_utc("2026-12-24T12:00:00Z"), 0)
    with pytest.raises(ValueError, match="history_days"):
        merge_window(parse_utc("2026-12-24T12:00:00Z"), True)


# --- inclusion --------------------------------------------------------------


def test_match_inclusion_is_label_npu_only() -> None:
    assert match_inclusion(make_pr(1, labels=("npu",)), INCLUSION) == ["label:npu"]
    # Case-insensitive label match.
    assert match_inclusion(make_pr(2, labels=("NPU",)), INCLUSION) == ["label:npu"]
    # run-ci-npu-extra alone never includes a PR (NQ-10).
    assert match_inclusion(make_pr(3, labels=("run-ci-npu-extra",)), INCLUSION) == []
    # Both labels: included once with the single confirmed criterion.
    assert match_inclusion(make_pr(4, labels=("run-ci-npu-extra", "npu")), INCLUSION) == [
        "label:npu"
    ]
    # A title mentioning NPU/Ascend is not enough.
    assert match_inclusion(make_pr(5, labels=(), title="[NPU] add Ascend kernel"), INCLUSION) == []
    # Substring labels are not matched (e.g. "npu-ci" is not "npu").
    assert match_inclusion(make_pr(6, labels=("npu-ci",)), INCLUSION) == []
    assert item_labels(make_pr(7, labels=("npu", "documentation"))) == [
        "npu",
        "documentation",
    ]


# --- merged normalization ---------------------------------------------------


def test_merged_pr_uses_merged_at_in_shanghai_and_records_criteria() -> None:
    item = make_pr(
        60924,
        title="[NPU] kernel fix",
        author="alice",
        labels=("npu", "documentation"),
        created_at="2026-12-20T01:00:00Z",
        merged_at="2026-12-23T17:30:00Z",
        draft=False,
    )
    pr = merged_pr(item)
    assert pr is not None
    assert list(pr) == [
        "number",
        "repo",
        "title",
        "author",
        "url",
        "state",
        "draft",
        "created_at",
        "merged_at",
        "closed_at",
        "updated_at",
        "labels",
        "criteria",
        "sections",
        "coauthors",
        "reviewers",
        "merged_by",
    ]
    assert pr["number"] == 60924
    assert pr["repo"] == "sgl-project/sglang"
    assert pr["title"] == "[NPU] kernel fix"
    assert pr["author"] == "alice"
    assert pr["url"] == "https://github.com/sgl-project/sglang/pull/60924"
    assert pr["state"] == "merged"
    assert pr["draft"] is False
    assert pr["created_at"] == "2026-12-20T01:00:00Z"
    assert pr["merged_at"] == "2026-12-23T17:30:00Z"
    assert pr["closed_at"] == "2026-12-23T17:30:00Z"
    # make_pr defaults updated_at to the merged/closed timestamp; role fields
    # stay null here and are filled for merged PRs by collector.npu_prs.roles.
    assert pr["updated_at"] == "2026-12-23T17:30:00Z"
    assert pr["labels"] == ["npu", "documentation"]
    assert pr["criteria"] == ["label:npu"]
    assert pr["sections"] == []
    assert pr["coauthors"] is None
    assert pr["reviewers"] is None
    assert pr["merged_by"] is None
    # 17:30 UTC Dec 23 is Dec 24 in Asia/Shanghai.
    assert item_merged_local_date(item) == date(2026, 12, 24)


def test_merged_pr_window_is_by_local_date_and_end_inclusive() -> None:
    # Local Dec 24 00:30 = UTC Dec 23 16:30 -> inside a window ending Dec 24.
    at_end = make_pr(1, merged_at="2026-12-24T15:59:59Z")
    assert merged_pr(at_end, start=date(2026, 12, 24), end=date(2026, 12, 24)) is not None
    # 16:00 UTC Dec 24 is local Dec 25 -> outside a window ending Dec 24.
    after_end = make_pr(2, merged_at="2026-12-24T16:00:00Z")
    assert merged_pr(after_end, start=date(2026, 12, 24), end=date(2026, 12, 24)) is None
    # Local Dec 25 00:30 = UTC Dec 24 16:30 -> start inclusive for Dec 25.
    at_start = make_pr(3, merged_at="2026-12-24T16:30:00Z")
    assert merged_pr(at_start, start=date(2025, 12, 25), end=date(2026, 12, 24)) is None
    assert merged_pr(at_start, start=date(2026, 12, 25), end=date(2026, 12, 25)) is not None
    # Local Dec 24 23:59 = UTC Dec 24 15:59 -> inside 1y ending Dec 24.
    assert merged_pr(make_pr(4, merged_at="2026-12-24T15:59:00Z")) is not None
    # Local Dec 25 00:00 = UTC Dec 24 16:00 -> outside 1y ending Dec 24.
    assert merged_pr(make_pr(5, merged_at="2026-12-24T16:00:00Z")) is None
    # Before start (local Dec 24) is excluded from a window starting Dec 25.
    assert (
        merged_pr(
            make_pr(6, merged_at="2026-12-24T10:00:00Z"),
            start=date(2026, 12, 25),
            end=date(2026, 12, 31),
        )
        is None
    )


def test_closed_unmerged_is_neither_merged_nor_open() -> None:
    closed = make_pr(
        10,
        labels=("npu",),
        state="closed",
        merged_at=None,
        closed_at="2026-12-22T10:00:00Z",
    )
    assert item_merged_at(closed) is None
    assert merged_pr(closed) is None
    assert open_pr(closed) is None


def test_merged_requires_label_npu_and_configured_repo() -> None:
    assert merged_pr(make_pr(1, labels=("run-ci-npu-extra",), merged_at="2026-12-20T00:00:00Z")) is None
    assert merged_pr(make_pr(2, labels=(), merged_at="2026-12-20T00:00:00Z")) is None
    other_repo = make_pr(
        3,
        labels=("npu",),
        merged_at="2026-12-20T00:00:00Z",
        repo="Ascend/sglang",
    )
    assert merged_pr(other_repo) is None


def test_merged_dedupes_once_even_with_multiple_criteria_labels() -> None:
    items = [
        merged_pr(make_pr(7, labels=("npu", "run-ci-npu-extra"), merged_at="2026-12-20T00:00:00Z")),
        merged_pr(make_pr(7, labels=("npu",), merged_at="2026-12-20T00:00:00Z")),
        merged_pr(make_pr(8, labels=("npu",), merged_at="2026-12-21T00:00:00Z")),
    ]
    deduped = dedupe_prs([pr for pr in items if pr is not None])
    assert [pr["number"] for pr in deduped] == [7, 8]
    assert all(pr["criteria"] == ["label:npu"] for pr in deduped)
    assert [pr["number"] for pr in sort_merged_prs(deduped)] == [8, 7]


def test_same_number_in_different_repos_is_not_deduped() -> None:
    first = {"repo": "a/b", "number": 1, "merged_at": "2026-12-20T00:00:00Z"}
    second = {"repo": "c/d", "number": 1, "merged_at": "2026-12-20T00:00:00Z"}
    assert len(dedupe_prs([first, second, first])) == 2


# --- open normalization -----------------------------------------------------


def test_open_snapshot_includes_draft_and_bot_and_excludes_closed_or_merged() -> None:
    open_plain = make_pr(1, labels=("npu",), created_at="2026-12-20T00:00:00Z")
    open_draft = make_pr(
        2, labels=("npu",), draft=True, author="dependabot[bot]", created_at="2026-12-21T00:00:00Z"
    )
    open_bot = make_pr(
        3,
        labels=("npu", "run-ci-npu-extra"),
        author="sglang-ci-bot",
        created_at="2026-12-22T00:00:00Z",
    )
    no_label = make_pr(4, labels=())
    closed = make_pr(5, labels=("npu",), state="closed", closed_at="2026-12-22T00:00:00Z")
    merged = make_pr(6, labels=("npu",), merged_at="2026-12-22T00:00:00Z")
    extra_only = make_pr(7, labels=("run-ci-npu-extra",))

    normalized = [open_pr(item) for item in (open_plain, open_draft, open_bot, no_label, closed, merged, extra_only)]
    kept = [pr for pr in normalized if pr is not None]
    assert [pr["number"] for pr in kept] == [1, 2, 3]
    assert kept[0]["state"] == "open"
    assert kept[0]["merged_at"] is None
    assert kept[0]["closed_at"] is None
    assert kept[0]["sections"] == []
    assert kept[0]["criteria"] == ["label:npu"]
    assert kept[0]["updated_at"] == "2026-12-20T00:00:00Z"
    assert kept[0]["coauthors"] is None and kept[0]["reviewers"] is None and kept[0]["merged_by"] is None
    assert kept[1]["draft"] is True
    assert kept[1]["author"] == "dependabot[bot]"
    assert kept[2]["author"] == "sglang-ci-bot"
    assert kept[2]["criteria"] == ["label:npu"]


def test_open_requires_created_at_and_open_state() -> None:
    item = make_pr(1, labels=("npu",))
    item["created_at"] = None
    assert open_pr(item) is None
    item = make_pr(2, labels=("npu",), state="closed", closed_at="2026-12-23T00:00:00Z")
    assert open_pr(item) is None

def test_inclusion_is_label_only_and_never_filters_on_title_content() -> None:
    """A real npu-labelled PR that touches NVIDIA/ROCm code stays included.

    Inclusion is label:npu only (NQ-10); the page has no NVIDIA pipelines and
    no content filter: real PR titles/labels that mention NVIDIA or ROCm are
    still NPU PRs when they carry label:npu.
    """
    nvidia_titled = make_pr(
        20,
        title="[NVIDIA] shared runtime fix that also carries the npu label",
        labels=("npu",),
        merged_at="2026-12-20T00:00:00Z",
    )
    included = merged_pr(nvidia_titled)
    assert included is not None
    assert included["criteria"] == ["label:npu"]
    assert "NVIDIA" in included["title"]
    # The reverse never holds: an NPU title without label:npu is excluded.
    npu_title_only = make_pr(
        21,
        title="[NPU] add Ascend kernel",
        labels=("bug",),
        merged_at="2026-12-20T00:00:00Z",
    )
    assert merged_pr(npu_title_only) is None
    # run-ci-npu-extra on the same PR is not a criterion.
    both = make_pr(
        22,
        title="[NVIDIA] label mix",
        labels=("npu", "run-ci-npu-extra"),
        merged_at="2026-12-20T00:00:00Z",
    )
    result = merged_pr(both)
    assert result is not None and result["criteria"] == ["label:npu"]

