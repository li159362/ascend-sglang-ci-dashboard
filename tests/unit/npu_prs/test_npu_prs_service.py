"""Service-level tests for ``collect_npu_prs`` with an in-memory fake GitHub."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from collector.common.timeutil import UTC, parse_utc
from collector.npu_prs import collect_npu_prs, load_config
from collector.npu_prs.search import SearchClient
from tests.unit.npu_prs.fixtures import (
    CONFIG_PATH,
    END,
    HISTORY_DAYS,
    NOW,
    REPO_ROOT,
    START,
    WINDOW_DAYS,
    api_dir,
    merged_items,
    open_items,
    run_collect,
    upstream_items,
)
from tests.unit.npu_prs.support import (
    FakeGitHub,
    make_pr,
    server_error,
)


def read(tmp_path: Path, name: str) -> dict[str, Any]:
    path = api_dir(tmp_path) / name
    assert path.is_file(), f"missing published file {path}"
    return json.loads(path.read_text(encoding="utf-8"))


# --- happy path -------------------------------------------------------------


def test_collect_writes_three_files_from_real_shaped_search_items(tmp_path) -> None:
    summary, fake, client = run_collect(tmp_path, use_cache=True)

    merged = read(tmp_path, "merged-trend.json")
    open_doc = read(tmp_path, "open.json")
    upstream = read(tmp_path, "upstream.json")

    # Merged list: label:npu only, merged_at only, Shanghai days, end inclusive,
    # closed-unmerged / run-ci-npu-extra-only / out-of-window PRs excluded,
    # one PR counted once.
    assert [pr["number"] for pr in merged["npu_prs"]] == [1009, 1004, 1003, 1002, 1001]
    assert all(pr["state"] == "merged" for pr in merged["npu_prs"])
    assert all(pr["criteria"] == ["label:npu"] for pr in merged["npu_prs"])
    assert all(pr["sections"] == [] for pr in merged["npu_prs"])
    assert all("run-ci-npu-extra" not in pr["criteria"] for pr in merged["npu_prs"])
    heidi = next(pr for pr in merged["npu_prs"] if pr["number"] == 1009)
    assert heidi["merged_at"] == "2026-12-24T15:59:00Z"  # local Dec 24 23:59
    assert merged["start"] == START and merged["end"] == END and merged["days"] == 35
    assert merged["covered_from"] == START
    assert merged["coverage"] == {
        "complete": True,
        "gap_dates": [],
        "covered_days": 35,
        "total_days": 35,
    }
    # by_day: every covered day present (0-filled), Shanghai day of merged_at.
    by_day = merged["stats"]["by_day"]
    assert len(by_day) == 35
    assert list(by_day) == sorted(by_day)
    assert by_day["2026-11-20"] == 1  # #1001
    assert by_day["2026-12-01"] == 1  # #1002 (UTC Nov 30 17:00)
    assert by_day["2026-12-10"] == 1  # #1003 once (duplicate deduped)
    assert by_day["2026-12-24"] == 2  # #1004 and #1009
    assert sum(by_day.values()) == 5
    assert merged["stats"]["total"] == 5
    assert merged["stats"]["contributors"] == 4
    assert merged["stats"]["by_author"] == [
        {"login": "alice", "count": 2},
        {"login": "bob", "count": 1},
        {"login": "carol", "count": 1},
        {"login": "heidi", "count": 1},
    ]
    assert merged["stats"]["by_section"] == [
        {"id": "uncategorized", "label": "Uncategorized", "count": 5}
    ]
    assert merged["stats"]["by_repo"] == {"sgl-project/sglang": 5}
    assert merged["npu_authors"] == ["alice", "bob", "carol", "heidi"]
    assert merged["degraded"] is False
    assert merged["warnings"] == []
    assert merged["sections"] == []
    assert merged["rules"]["sections"]["status"] == "pending"
    assert [entry["id"] for entry in merged["pending"]] == [
        "repo_scope",
        "sections",
        "run_ci_npu_extra",
    ]
    assert merged["config"]["sections_version"] == "pending"
    assert merged["config"]["inclusion"] == {
        "labels": ["npu"],
        "title_regex": [],
        "authors": [],
        "mode": "label",
    }
    # Per-bucket audit: Nov bucket sees the UTC buffer PRs but keeps only
    # local Nov 20..30; Dec bucket keeps local Dec 1..24.
    assert merged["search_coverage"]["bucket"] == "month"
    buckets = merged["search_coverage"]["buckets"]
    assert [(b["local_start"], b["local_end"]) for b in buckets] == [
        ("2026-11-20", "2026-11-30"),
        ("2026-12-01", "2026-12-24"),
    ]
    assert merged["search_coverage"]["failed_buckets"] == []

    # Open snapshot: open + draft + bot with label:npu; closed-unmerged and
    # merged PRs are not open; run-ci-npu-extra alone is not included.
    assert [pr["number"] for pr in open_doc["open_prs"]] == [2003, 2002, 2001]
    assert open_doc["available"] is True
    assert all(pr["state"] == "open" and pr["merged_at"] is None for pr in open_doc["open_prs"])
    assert all(pr["sections"] == [] for pr in open_doc["open_prs"])
    drafts = {pr["number"]: pr for pr in open_doc["open_prs"]}
    assert drafts[2002]["draft"] is True
    assert drafts[2002]["author"] == "dependabot[bot]"
    assert drafts[2003]["author"] == "sglang-ci-bot"
    assert drafts[2003]["criteria"] == ["label:npu"]
    assert open_doc["stats"]["total"] == 3
    assert open_doc["stats"]["by_author"] == [
        {"login": "alice", "count": 1},
        {"login": "dependabot[bot]", "count": 1},
        {"login": "sglang-ci-bot", "count": 1},
    ]
    assert open_doc["stats"]["by_section"] == [
        {"id": "uncategorized", "label": "Uncategorized", "count": 3}
    ]
    assert open_doc["coverage"] == {
        "complete": True,
        "expected_total": 3,
        "fetched_total": 3,
        "normalized_total": 3,
    }
    assert open_doc["degraded"] is False and open_doc["warnings"] == []

    # Upstream: unfiltered merged PRs for the same repo/window, re-bucketed to
    # Asia/Shanghai days; by_day_utc keeps the raw search-day totals.
    assert upstream["repo"] == "sgl-project/sglang"
    assert upstream["window"] == {"start": START, "end": END, "days": 35}
    up_by_day = upstream["by_day"]
    assert len(up_by_day) == 35
    assert up_by_day["2026-11-20"] == 1  # #3002
    assert up_by_day["2026-12-01"] == 1  # #3004
    assert up_by_day["2026-12-02"] == 1  # #3003 (UTC Dec 1 17:00)
    assert up_by_day["2026-12-24"] == 1  # #3005; #3006 is local Dec 25
    assert up_by_day["2026-12-23"] == 0
    assert sum(up_by_day.values()) == 4
    up_utc = upstream["by_day_utc"]
    assert len(up_utc) == 35
    assert up_utc["2026-12-01"] == 2  # #3003 + #3004
    assert up_utc["2026-12-24"] == 2  # #3005 + #3006
    assert up_utc["2026-11-20"] == 1
    assert sum(up_utc.values()) == 5  # includes local-Dec-25 #3006, excludes Nov 19
    assert "2026-11-19" not in up_utc
    assert upstream["coverage"] == {
        "complete": True,
        "gap_dates": [],
        "covered_days": 35,
        "total_days": 35,
    }
    assert upstream["covered_from"] == START
    assert upstream["search_coverage"] == {
        "from": "2026-11-19",
        "to": END,
        "covered_days": 36,
        "total_days": 36,
        "failed_days": [],
    }
    assert upstream["degraded"] is False and upstream["warnings"] == []

    # Upstream queries never filter by label; merged queries always do.
    upstream_queries = [q for q in fake.queries() if "label:" not in q]
    assert len(upstream_queries) == 36
    assert all("is:pr is:merged merged:" in q for q in upstream_queries)
    merged_queries = [q for q in fake.queries() if "is:merged" in q and "label:npu" in q]
    assert len(merged_queries) == 2

    # Summary reports counts, coverage, warnings, elapsed and search stats.
    assert summary["merged_total"] == 5
    assert summary["open_total"] == 3
    assert summary["open_available"] is True
    assert summary["upstream_enabled"] is True
    assert summary["upstream_total"] == 4
    assert summary["days"] == 35
    assert summary["covered_from"] == START
    assert summary["degraded"] is False
    assert summary["warnings"] == []
    assert summary["elapsed_seconds"] >= 0
    assert summary["search"]["requests"] == len(fake.calls)
    assert summary["search"]["retries"] == 0
    # Cold run: full merged backfill, and the complete merged result is cached.
    assert summary["merged_cache"]["mode"] == "full"
    assert summary["merged_cache"]["cache_hit"] is False
    assert summary["merged_cache"]["cache_written"] is True
    merged_cache_file = tmp_path / "data" / "cache" / "npu-prs" / "merged-cache.json"
    assert merged_cache_file.is_file()
    assert summary["search"]["merged_cache_hit"] is False
    assert summary["search"]["merged_cache_written"] is True
    assert len(summary["files"]) == 3
    assert [Path(path).name for path in summary["files"]] == [
        "merged-trend.json",
        "open.json",
        "upstream.json",
    ]
    assert all(Path(path).is_file() for path in summary["files"])


def test_default_history_days_is_one_year_with_13_month_buckets(tmp_path) -> None:
    summary, fake, _ = run_collect(
        tmp_path,
        merged=[],
        open_prs=[],
        upstream=[],
        history_days=None,
        include_upstream=False,
    )
    merged = read(tmp_path, "merged-trend.json")
    assert summary["days"] == 365
    assert merged["start"] == "2025-12-25" and merged["end"] == "2026-12-24"
    assert len(merged["stats"]["by_day"]) == 365
    assert set(merged["stats"]["by_day"].values()) == {0}
    assert merged["coverage"] == {
        "complete": True,
        "gap_dates": [],
        "covered_days": 365,
        "total_days": 365,
    }
    assert merged["npu_prs"] == []
    assert merged["stats"]["by_author"] == []
    assert merged["stats"]["by_section"] == [
        {"id": "uncategorized", "label": "Uncategorized", "count": 0}
    ]
    # 13 month buckets: Dec 2025 partial + Jan..Dec 2026 (Dec partial).
    bucket_queries = [
        q for q in fake.queries() if "label:npu" in q and "is:merged" in q
    ]
    assert len(bucket_queries) == 13
    assert "merged:2025-12-24..2025-12-31" in bucket_queries[0]
    assert "merged:2026-11-30..2026-12-24" in bucket_queries[-1]
    assert merged["degraded"] is False
    assert not (api_dir(tmp_path) / "upstream.json").exists()
    assert summary["upstream_enabled"] is False
    assert summary["upstream_total"] is None


def test_history_days_override_shrinks_window_and_upstream_days(tmp_path) -> None:
    summary, fake, _ = run_collect(tmp_path, history_days=3)
    merged = read(tmp_path, "merged-trend.json")
    assert merged["start"] == "2026-12-22" and merged["end"] == "2026-12-24"
    assert merged["days"] == 3
    assert [pr["number"] for pr in merged["npu_prs"]] == [1009, 1004]
    assert len(merged["stats"]["by_day"]) == 3
    assert merged["stats"]["by_day"]["2026-12-24"] == 2
    # Upstream searches cover UTC Dec 21..Dec 24 (start-1 .. end) = 4 days.
    upstream = read(tmp_path, "upstream.json")
    assert upstream["search_coverage"]["from"] == "2026-12-21"
    assert upstream["search_coverage"]["to"] == "2026-12-24"
    assert upstream["search_coverage"]["total_days"] == 4
    assert upstream["by_day"] == {
        "2026-12-22": 0,
        "2026-12-23": 0,
        "2026-12-24": 1,
    }
    assert summary["days"] == 3


# --- merged bucket failures / gaps -----------------------------------------


def test_failed_merged_bucket_is_a_gap_not_zero_and_other_files_continue(tmp_path) -> None:
    def fail(query, params):
        if "label:npu" in query and "merged:2026-11-30..2026-12-24" in query:
            return server_error(502)
        return None

    summary, fake, _ = run_collect(
        tmp_path,
        fail=fail,
        use_cache=True,
        client_kwargs={"max_retries": 1, "backoff_base": 1.0},
    )
    merged = read(tmp_path, "merged-trend.json")
    open_doc = read(tmp_path, "open.json")
    upstream = read(tmp_path, "upstream.json")

    # November is covered; December is a gap (no zero-filled dates, no PRs).
    assert merged["coverage"] == {
        "complete": False,
        "gap_dates": [f"2026-12-{day:02d}" for day in range(1, 25)],
        "covered_days": 11,
        "total_days": 35,
    }
    assert list(merged["stats"]["by_day"]) == [
        f"2026-11-{day:02d}" for day in range(20, 31)
    ]
    assert merged["stats"]["by_day"]["2026-11-20"] == 1
    assert "2026-12-01" not in merged["stats"]["by_day"]
    assert [pr["number"] for pr in merged["npu_prs"]] == [1001]
    assert merged["stats"]["total"] == 1
    assert merged["covered_from"] == "2026-11-20"
    assert merged["degraded"] is True
    assert len(merged["warnings"]) == 1
    warning = merged["warnings"][0]
    assert warning["code"] == "NPU_PR_BUCKET_FAILED"
    # An incomplete merged collection never writes/overwrites the merged cache.
    assert summary["merged_cache"]["cache_written"] is False
    assert summary["merged_cache"]["complete"] is False
    assert not (
        tmp_path / "data" / "cache" / "npu-prs" / "merged-cache.json"
    ).exists()
    assert warning["source"] == "merged-trend"
    assert "2026-12-01..2026-12-24" in warning["message"]
    assert warning["at"] == merged["generated_at"]
    assert merged["search_coverage"]["failed_buckets"][0]["local_start"] == "2026-12-01"
    assert merged["search_coverage"]["failed_buckets"][0]["kind"] == "failed"

    # The open snapshot and upstream line are unaffected by the merged gap.
    assert open_doc["available"] is True and open_doc["degraded"] is False
    assert upstream["coverage"]["complete"] is True and upstream["degraded"] is False
    assert summary["degraded"] is True
    assert [w["code"] for w in summary["warnings"]] == ["NPU_PR_BUCKET_FAILED"]


def test_single_day_over_cap_is_reported_as_cap_warning(tmp_path) -> None:
    items = [
        make_pr(number, merged_at="2026-12-24T05:00:00Z")
        for number in range(1, 1002)
    ]
    summary, _, _ = run_collect(
        tmp_path,
        merged=items,
        open_prs=[],
        history_days=1,
        include_upstream=False,
        use_cache=True,
        client_kwargs={"min_interval": 0.0},
    )
    merged = read(tmp_path, "merged-trend.json")
    assert merged["npu_prs"] == []
    assert merged["stats"]["by_day"] == {}
    assert merged["coverage"] == {
        "complete": False,
        "gap_dates": ["2026-12-24"],
        "covered_days": 0,
        "total_days": 1,
    }
    assert merged["covered_from"] is None
    assert merged["degraded"] is True
    assert merged["warnings"][0]["code"] == "NPU_PR_BUCKET_CAP"
    assert "1001" in merged["warnings"][0]["message"]
    assert merged["search_coverage"]["failed_buckets"][0]["kind"] == "cap"
    assert summary["degraded"] is True
    assert summary["merged_cache"]["cache_written"] is False
    assert not (
        tmp_path / "data" / "cache" / "npu-prs" / "merged-cache.json"
    ).exists()


def test_month_bucket_above_cap_is_split_and_all_prs_kept(tmp_path) -> None:
    items = [
        make_pr(number, merged_at=f"2026-12-{1 + (number % 24):02d}T10:00:00Z")
        for number in range(1, 1101)
    ]
    summary, fake, _ = run_collect(
        tmp_path,
        merged=items,
        open_prs=[],
        include_upstream=False,
    )
    merged = read(tmp_path, "merged-trend.json")
    assert merged["coverage"]["complete"] is True
    assert merged["coverage"]["covered_days"] == 35
    assert len(merged["npu_prs"]) == 1100
    assert len({pr["number"] for pr in merged["npu_prs"]}) == 1100
    assert sum(merged["stats"]["by_day"].values()) == 1100
    assert merged["warnings"] == []
    # Parent over-cap query, then two paginated halves; nothing truncated.
    merged_queries = [
        q for q in fake.queries() if "label:npu" in q and "is:merged" in q
    ]
    assert merged_queries[0].endswith("merged:2026-11-19..2026-11-30")
    assert merged_queries[1].endswith("merged:2026-11-30..2026-12-24")
    assert any(q.endswith("merged:2026-11-30..2026-12-12") for q in merged_queries)
    assert any(q.endswith("merged:2026-12-12..2026-12-24") for q in merged_queries)
    assert summary["merged_total"] == 1100


# --- upstream failures ------------------------------------------------------


def test_upstream_failed_day_creates_two_local_gaps_and_warning(tmp_path) -> None:
    def fail(query, params):
        if query.endswith("merged:2026-12-23"):
            return server_error(502)
        return None

    summary, _, _ = run_collect(
        tmp_path, fail=fail, client_kwargs={"max_retries": 1, "backoff_base": 1.0}
    )
    upstream = read(tmp_path, "upstream.json")
    merged = read(tmp_path, "merged-trend.json")

    # UTC Dec 23 failed -> local Dec 23 and Dec 24 are uncovered (each needs
    # two UTC days); earlier local days stay covered and are zero-filled.
    assert upstream["coverage"] == {
        "complete": False,
        "gap_dates": ["2026-12-23", "2026-12-24"],
        "covered_days": 33,
        "total_days": 35,
    }
    assert len(upstream["by_day"]) == 33
    assert "2026-12-23" not in upstream["by_day"]
    assert "2026-12-24" not in upstream["by_day"]
    assert upstream["by_day"]["2026-12-22"] == 0
    assert upstream["by_day"]["2026-12-01"] == 1
    assert upstream["by_day"]["2026-12-02"] == 1
    assert upstream["by_day"]["2026-11-20"] == 1
    assert upstream["covered_from"] == "2026-11-20"
    # UTC audit drops only the failed day; Dec 24 (two UTC PRs) stays audited.
    assert "2026-12-23" not in upstream["by_day_utc"]
    assert upstream["by_day_utc"]["2026-12-24"] == 2
    assert upstream["search_coverage"] == {
        "from": "2026-11-19",
        "to": "2026-12-24",
        "covered_days": 35,
        "total_days": 36,
        "failed_days": ["2026-12-23"],
    }
    assert upstream["degraded"] is True
    assert len(upstream["warnings"]) == 1
    warning = upstream["warnings"][0]
    assert warning["code"] == "UPSTREAM_DAY_FAILED"
    assert warning["source"] == "upstream"
    assert "2026-12-23" in warning["message"]
    assert warning["at"] == upstream["generated_at"]
    # The NPU merged series and open snapshot are unaffected.
    assert merged["degraded"] is False
    assert read(tmp_path, "open.json")["degraded"] is False
    assert summary["degraded"] is True
    assert summary["upstream_total"] == 3  # Nov 20, Dec 1, Dec 2
    assert [w["code"] for w in summary["warnings"]] == ["UPSTREAM_DAY_FAILED"]


def test_upstream_cache_resumes_across_runs(tmp_path) -> None:
    summary1, fake1, _ = run_collect(tmp_path, use_cache=True, include_upstream=True)
    cache_dir = tmp_path / "data" / "cache" / "npu-prs" / "upstream-days"
    cached = sorted(path.name for path in cache_dir.glob("*.json"))
    # 36 search days minus the two most recent days (never cached).
    assert len(cached) == 34
    assert cached[0] == "2026-11-19.json"
    assert cached[-1] == "2026-12-22.json"
    assert "2026-12-23.json" not in cached and "2026-12-24.json" not in cached

    fake2 = FakeGitHub(
        merged=merged_items(), open_prs=open_items(), upstream=upstream_items()
    )
    summary2, _, _ = run_collect(tmp_path, fake=fake2, use_cache=True)
    upstream = read(tmp_path, "upstream.json")
    assert summary2["search"]["cache_hits"] == 34
    # The second run is incremental for merged too: only the last 30 cached
    # days (Nov 25..Dec 24) are refetched, and old cached PRs are reused.
    assert summary1["merged_cache"]["mode"] == "full"
    assert summary1["merged_cache"]["cache_written"] is True
    assert summary2["merged_cache"]["mode"] == "incremental"
    assert summary2["merged_cache"]["cache_hit"] is True
    assert summary2["merged_cache"]["cache_written"] is True
    assert summary2["merged_cache"]["reused_items"] == 1
    assert summary2["merged_cache"]["recheck_from"] == "2026-11-25"
    assert summary2["merged_cache"]["recheck_to"] == "2026-12-24"
    assert summary2["search"]["requests"] == 5 == len(fake2.calls)
    merged_queries_second = [
        q for q in fake2.queries() if "label:npu" in q and "is:merged" in q
    ]
    assert [q.split("merged:")[-1] for q in merged_queries_second] == [
        "2026-11-24..2026-11-30",
        "2026-11-30..2026-12-24",
    ]
    assert summary2["upstream_total"] == summary1["upstream_total"]
    assert upstream["coverage"]["complete"] is True
    assert upstream["by_day"] == read(tmp_path, "upstream.json")["by_day"]
    # Only the two uncached recent days hit the network for upstream.
    upstream_calls = [q for q in fake2.queries() if "label:" not in q]
    assert upstream_calls == [
        "repo:sgl-project/sglang is:pr is:merged merged:2026-12-23",
        "repo:sgl-project/sglang is:pr is:merged merged:2026-12-24",
    ]
    assert [w["code"] for w in summary2["warnings"]] == []


def test_upstream_can_be_disabled_without_writing_the_file(tmp_path) -> None:
    summary, fake, _ = run_collect(tmp_path, include_upstream=False)
    assert not (api_dir(tmp_path) / "upstream.json").exists()
    assert summary["upstream_enabled"] is False
    assert summary["upstream_total"] is None
    assert summary["upstream_coverage"] is None
    assert summary["degraded"] is False
    assert all("label:" in q for q in fake.queries())


# --- open snapshot failures -------------------------------------------------


def test_open_snapshot_failure_publishes_unavailable_not_fake_zero(tmp_path) -> None:
    def fail(query, params):
        if "is:open" in query:
            return server_error(503)
        return None

    summary, _, _ = run_collect(
        tmp_path,
        fail=fail,
        use_cache=True,
        client_kwargs={"max_retries": 1, "backoff_base": 1.0},
    )
    open_doc = read(tmp_path, "open.json")
    assert open_doc["available"] is False
    assert open_doc["open_prs"] == []
    assert open_doc["stats"]["total"] is None
    assert open_doc["stats"]["by_author"] == []
    assert open_doc["stats"]["by_section"] == []
    assert open_doc["stats"]["by_repo"] == {}
    assert open_doc["coverage"] == {
        "complete": False,
        "expected_total": None,
        "fetched_total": 0,
        "normalized_total": 0,
    }
    assert open_doc["degraded"] is True
    assert [w["code"] for w in open_doc["warnings"]] == ["OPEN_FETCH_FAILED"]
    assert open_doc["warnings"][0]["source"] == "open"
    # Merged and upstream still succeed.
    merged = read(tmp_path, "merged-trend.json")
    assert merged["degraded"] is False and merged["stats"]["total"] == 5
    assert read(tmp_path, "upstream.json")["degraded"] is False
    assert summary["open_available"] is False
    assert summary["open_total"] is None
    assert summary["degraded"] is True
    # Merged collection was complete, so its cache is still written even though
    # the open snapshot failed (the caches are independent).
    assert summary["merged_cache"]["cache_written"] is True
    assert (tmp_path / "data" / "cache" / "npu-prs" / "merged-cache.json").is_file()


def test_open_page_failure_marks_snapshot_unavailable(tmp_path) -> None:
    open_many = [
        make_pr(
            5000 + number,
            state="open",
            created_at=f"2026-12-{(number % 24) + 1:02d}T00:00:00Z",
            author="alice",
        )
        for number in range(150)
    ]

    def fail(query, params):
        if "is:open" in query and int(params.get("page", 1)) == 2:
            return server_error(502)
        return None

    summary, fake, _ = run_collect(
        tmp_path,
        merged=[],
        open_prs=open_many,
        include_upstream=False,
        fail=fail,
        client_kwargs={"max_retries": 1, "backoff_base": 1.0},
    )
    open_doc = read(tmp_path, "open.json")
    assert open_doc["available"] is False
    assert open_doc["stats"]["total"] is None
    assert open_doc["open_prs"] == []
    assert open_doc["coverage"]["expected_total"] is None
    assert [w["code"] for w in open_doc["warnings"]] == ["OPEN_FETCH_FAILED"]
    assert summary["open_available"] is False


# --- input coercion / validation -------------------------------------------


def test_collect_accepts_config_path_mapping_and_object_and_iso_now(tmp_path) -> None:
    raw = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    results = []
    for index, config in enumerate(
        [CONFIG_PATH, raw, load_config(CONFIG_PATH)]
    ):
        path = tmp_path / f"run{index}"
        fake = FakeGitHub(merged=[], open_prs=[], upstream=[])
        summary, _, _ = run_collect(
            path,
            merged=[],
            open_prs=[],
            upstream=[],
            include_upstream=False,
            history_days=2,
            config=config,
            fake=fake,
        )
        results.append(summary)
        assert (path / "site" / "api" / "npu-prs" / "merged-trend.json").is_file()
    assert [summary["days"] for summary in results] == [2, 2, 2]
    assert results[0]["end"] == results[1]["end"] == results[2]["end"] == "2026-12-24"

    # ISO string `now` is accepted and normalized like an aware datetime.
    fake = FakeGitHub(merged=[], open_prs=[], upstream=[])
    summary, _, _ = run_collect(
        tmp_path / "iso",
        merged=[],
        open_prs=[],
        upstream=[],
        include_upstream=False,
        history_days=2,
        now="2026-12-24T13:00:00Z",
        fake=fake,
    )
    assert summary["end"] == "2026-12-24"


def test_collect_rejects_naive_now_bad_history_days_and_bad_config(tmp_path) -> None:
    fake = FakeGitHub()
    client = SearchClient(fake, min_interval=0.0, sleep=lambda delay: None, monotonic=lambda: 0.0)
    with pytest.raises(ValueError, match="timezone-aware"):
        collect_npu_prs(client, CONFIG_PATH, tmp_path / "site", tmp_path / "data", parse_utc("2026-12-24T13:00:00Z").replace(tzinfo=None))
    with pytest.raises(ValueError, match="history_days"):
        collect_npu_prs(client, CONFIG_PATH, tmp_path / "site", tmp_path / "data", NOW, history_days=0)
    with pytest.raises(ValueError, match="history_days"):
        collect_npu_prs(client, CONFIG_PATH, tmp_path / "site", tmp_path / "data", NOW, history_days=True)
    with pytest.raises(TypeError, match="config"):
        collect_npu_prs(client, 42, tmp_path / "site", tmp_path / "data", NOW)
    raw = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    raw["sections"]["status"] = "configured"
    with pytest.raises(ValueError, match="sections.status"):
        collect_npu_prs(client, raw, tmp_path / "site", tmp_path / "data", NOW)
    # No files were written by the failed validation runs.
    assert not (tmp_path / "site").exists()
