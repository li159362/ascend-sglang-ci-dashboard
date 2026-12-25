"""Service tests for incremental merged collection and permanent upstream days.

A cold run backfills the window and writes ``merged-cache.json``; a warm run
reuses cached raw items outside the recheck window and fetches only the last
``recheck_days`` ending at the cached ``covered_to`` plus newer days. The cache
is rewritten only when the merged collection is complete; failures leave cache
bytes untouched and stay warnings/gaps. ``use_cache=False`` disables both the
merged cache and the upstream day cache.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from collector.common.timeutil import parse_utc
from collector.npu_prs import collect_npu_prs
from collector.npu_prs.search import (
    MERGED_CACHE_VERSION,
    MergedCache,
    SearchClient,
)
from tests.unit.npu_prs.fixtures import (
    CONFIG_PATH,
    END,
    NOW,
    START,
    api_dir,
    merged_items,
    open_items,
    run_collect,
    upstream_items,
)
from tests.unit.npu_prs.support import FakeGitHub, make_pr, server_error


def cache_path(tmp_path: Path) -> Path:
    return tmp_path / "data" / "cache" / "npu-prs" / "merged-cache.json"


def upstream_cache_dir(tmp_path: Path) -> Path:
    return tmp_path / "data" / "cache" / "npu-prs" / "upstream-days"


def read(tmp_path: Path, name: str) -> dict[str, Any]:
    return json.loads((api_dir(tmp_path) / name).read_text(encoding="utf-8"))


def merged_queries(fake: FakeGitHub) -> list[str]:
    return [q for q in fake.queries() if "label:npu" in q and "is:merged" in q]


def upstream_queries(fake: FakeGitHub) -> list[str]:
    return [q for q in fake.queries() if "label:" not in q]


def recheck_ranges(fake: FakeGitHub) -> list[str]:
    return [query.split("merged:")[-1] for query in merged_queries(fake)]


def warm_merged_items() -> list[dict[str, Any]]:
    """Warm-run source: #1001 omitted (cache-only), #1002 loses the label,
    #1005 gains it, #1100 is new. Everything else matches the cold fixture."""
    items: list[dict[str, Any]] = []
    for item in merged_items():
        number = item["number"]
        if number == 1001:
            continue
        if number == 1002:
            items.append(
                make_pr(
                    1002,
                    merged_at="2026-11-30T17:00:00Z",
                    author="bob",
                    labels=("run-ci-npu-extra",),
                    title="[NPU] kernel tuning",
                )
            )
            continue
        if number == 1005 and item["title"] == "[NPU] not included":
            items.append(
                make_pr(
                    1005,
                    merged_at="2026-12-11T10:00:00Z",
                    author="dave",
                    labels=("npu",),
                    title="[NPU] not included",
                )
            )
            continue
        items.append(item)
    items.append(
        make_pr(
            1100,
            merged_at="2026-12-24T14:00:00Z",
            author="zoe",
            title="[NPU] new after cache",
        )
    )
    return items


# --- cold then warm ---------------------------------------------------------


def test_cold_run_backfills_and_writes_cache_warm_run_rechecks_only_the_tail(
    tmp_path: Path,
) -> None:
    summary1, fake1, _ = run_collect(tmp_path, use_cache=True)

    assert summary1["merged_cache"]["mode"] == "full"
    assert summary1["merged_cache"]["cache_hit"] is False
    assert summary1["merged_cache"]["cache_written"] is True
    assert summary1["merged_cache"]["reason"] == "missing"
    assert summary1["merged_cache"]["recheck_from"] is None
    assert summary1["merged_cache"]["recheck_to"] is None
    assert summary1["merged_cache"]["recheck_days"] == 30
    assert summary1["merged_cache"]["cached_items"] == 0
    assert summary1["merged_cache"]["reused_items"] == 0
    assert summary1["merged_cache"]["rechecked_items"] == 5
    assert summary1["merged_cache"]["buckets_fetched"] == 2
    assert summary1["merged_cache"]["complete"] is True
    assert [b["local_start"] for b in summary1["merged_cache"]["fetched_buckets"]] == [
        "2026-11-20",
        "2026-12-01",
    ]
    assert summary1["search"]["merged_cache_hit"] is False
    assert summary1["search"]["merged_cache_written"] is True
    assert summary1["search"]["requests"] == 39 == len(fake1.calls)
    assert recheck_ranges(fake1) == ["2026-11-19..2026-11-30", "2026-11-30..2026-12-24"]
    assert len(upstream_queries(fake1)) == 36
    assert len(list(upstream_cache_dir(tmp_path).glob("*.json"))) == 34

    loaded = MergedCache(cache_path(tmp_path)).load()
    assert loaded.reason == "ok" and loaded.data is not None
    cached = loaded.data
    assert cached.repo == "sgl-project/sglang"
    assert cached.labels == ("npu",)
    assert (cached.covered_from, cached.covered_to) == (date(2026, 11, 20), date(2026, 12, 24))
    assert len(cached.covered_dates) == 35
    assert cached.updated_at == "2026-12-24T13:00:00Z"
    assert sorted(item["number"] for item in cached.items) == [1001, 1002, 1003, 1004, 1009]

    # --- warm run -----------------------------------------------------------
    fake2 = FakeGitHub(
        merged=warm_merged_items(),
        open_prs=open_items(),
        upstream=upstream_items(),
    )
    summary2, _, _ = run_collect(tmp_path, fake=fake2, use_cache=True)

    # Only the last 30 cached days (Nov 25..Dec 24) are fetched; old months are
    # not refetched.
    assert recheck_ranges(fake2) == ["2026-11-24..2026-11-30", "2026-11-30..2026-12-24"]
    assert all("merged:2026-11-19" not in query for query in merged_queries(fake2))
    assert summary2["merged_cache"]["mode"] == "incremental"
    assert summary2["merged_cache"]["cache_hit"] is True
    assert summary2["merged_cache"]["cache_written"] is True
    assert summary2["merged_cache"]["reason"] == "ok"
    assert summary2["merged_cache"]["recheck_days"] == 30
    assert summary2["merged_cache"]["recheck_from"] == "2026-11-25"
    assert summary2["merged_cache"]["recheck_to"] == "2026-12-24"
    assert summary2["merged_cache"]["cached_items"] == 5
    assert summary2["merged_cache"]["reused_items"] == 1
    assert summary2["merged_cache"]["rechecked_items"] == 5
    assert summary2["merged_cache"]["buckets_fetched"] == 2
    assert [b["local_start"] for b in summary2["merged_cache"]["fetched_buckets"]] == [
        "2026-11-25",
        "2026-12-01",
    ]
    assert summary2["merged_cache"]["complete"] is True
    # 2 merged recheck queries + 1 open page + 2 upstream days; the other 34
    # upstream days are hits from the permanent day cache.
    assert summary2["search"]["requests"] == 5 == len(fake2.calls)
    assert summary2["search"]["cache_hits"] == 34
    assert summary2["search"]["merged_cache_hit"] is True
    assert summary2["search"]["merged_cache_written"] is True
    assert [q.split("merged:")[-1] for q in upstream_queries(fake2)] == [
        "2026-12-23",
        "2026-12-24",
    ]

    merged = read(tmp_path, "merged-trend.json")
    assert [pr["number"] for pr in merged["npu_prs"]] == [1009, 1100, 1004, 1005, 1003, 1001]
    # #1001 came from the cache (absent from the warm source); #1002 lost its
    # label in the recheck window and was dropped; #1005 gained the label and
    # #1100 is new.
    cached_only = next(pr for pr in merged["npu_prs"] if pr["number"] == 1001)
    assert cached_only["title"] == "[NPU] init"
    numbers = {pr["number"] for pr in merged["npu_prs"]}
    assert 1002 not in numbers and 1008 not in numbers and 1006 not in numbers
    assert merged["stats"]["by_day"]["2026-11-20"] == 1
    assert merged["stats"]["by_day"]["2026-12-10"] == 1
    assert merged["stats"]["by_day"]["2026-12-11"] == 1
    assert merged["stats"]["by_day"]["2026-12-24"] == 3
    assert len(merged["stats"]["by_day"]) == 35
    assert sum(merged["stats"]["by_day"].values()) == 6
    assert merged["stats"]["contributors"] == 5
    assert merged["coverage"] == {
        "complete": True,
        "gap_dates": [],
        "covered_days": 35,
        "total_days": 35,
    }
    assert merged["covered_from"] == "2026-11-20"
    assert merged["degraded"] is False and merged["warnings"] == []
    search_cov = merged["search_coverage"]
    assert search_cov["mode"] == "incremental"
    assert search_cov["cache_used"] is True
    assert search_cov["recheck_from"] == "2026-11-25"
    assert search_cov["recheck_to"] == "2026-12-24"
    assert search_cov["recheck_days"] == 30
    assert search_cov["cached_items"] == 5
    assert search_cov["reused_items"] == 1
    assert search_cov["rechecked_items"] == 5
    assert [b["local_start"] for b in search_cov["buckets"]] == ["2026-11-25", "2026-12-01"]
    assert search_cov["failed_buckets"] == []

    # The warm cache now reflects the recheck: stale #1002 is gone, #1005 and
    # #1100 are in, and #1001 is retained from the previous cache.
    loaded2 = MergedCache(cache_path(tmp_path)).load()
    assert loaded2.data is not None
    assert sorted(item["number"] for item in loaded2.data.items) == [
        1001,
        1003,
        1004,
        1005,
        1009,
        1100,
    ]
    assert (loaded2.data.covered_from, loaded2.data.covered_to) == (
        date(2026, 11, 20),
        date(2026, 12, 24),
    )

    # Open and upstream remain healthy and consistent.
    open_doc = read(tmp_path, "open.json")
    assert open_doc["available"] is True and open_doc["stats"]["total"] == 3
    upstream = read(tmp_path, "upstream.json")
    assert upstream["coverage"]["complete"] is True
    assert upstream["degraded"] is False
    assert upstream["by_day"] == read(tmp_path, "upstream.json")["by_day"]


def test_warm_run_on_next_day_fetches_new_days_and_drops_items_outside_window(
    tmp_path: Path,
) -> None:
    first, _, _ = run_collect(tmp_path, use_cache=True)
    assert first["merged_cache"]["cache_written"] is True

    next_day = parse_utc("2026-12-25T13:00:00Z")
    merged_next = merged_items() + [
        make_pr(
            1101,
            merged_at="2026-12-25T02:00:00Z",
            author="yuki",
            title="[NPU] next day",
        )
    ]
    upstream_next = upstream_items() + [
        make_pr(3007, merged_at="2026-12-25T01:00:00Z", labels=(), title="upstream dec25")
    ]
    fake2 = FakeGitHub(
        merged=merged_next, open_prs=open_items(), upstream=upstream_next
    )
    summary, _, _ = run_collect(tmp_path, fake=fake2, use_cache=True, now=next_day)

    merged = read(tmp_path, "merged-trend.json")
    assert merged["start"] == "2026-11-21"
    assert merged["end"] == "2026-12-25"
    assert merged["days"] == 35
    assert merged["coverage"] == {
        "complete": True,
        "gap_dates": [],
        "covered_days": 35,
        "total_days": 35,
    }
    # #1101 is new, #1008 (local Dec 25) is now in the window, #1001 (local
    # Nov 20) fell out of the shifted window, and the recheck picked up the
    # already-known Dec merges.
    assert [pr["number"] for pr in merged["npu_prs"]] == [
        1101,
        1008,
        1009,
        1004,
        1003,
        1002,
    ]
    assert merged["stats"]["by_day"]["2026-12-24"] == 2
    assert merged["stats"]["by_day"]["2026-12-25"] == 2
    assert "2026-11-20" not in merged["stats"]["by_day"]
    assert merged["stats"]["by_day"]["2026-11-21"] == 0
    assert len(merged["stats"]["by_day"]) == 35
    assert merged["covered_from"] == "2026-11-21"

    assert summary["merged_cache"]["mode"] == "incremental"
    assert summary["merged_cache"]["reason"] == "ok"
    assert summary["merged_cache"]["recheck_from"] == "2026-11-25"
    assert summary["merged_cache"]["recheck_to"] == "2026-12-25"
    assert summary["merged_cache"]["reused_items"] == 0
    assert summary["merged_cache"]["rechecked_items"] == 6
    assert summary["merged_cache"]["cache_written"] is True
    assert recheck_ranges(fake2) == ["2026-11-24..2026-11-30", "2026-11-30..2026-12-25"]
    # Historical upstream days hit the permanent cache; the shifted window adds
    # Dec 23 (newly cached) and refreshes the two most recent days.
    assert summary["search"]["cache_hits"] == 33
    assert [q.split("merged:")[-1] for q in upstream_queries(fake2)] == [
        "2026-12-23",
        "2026-12-24",
        "2026-12-25",
    ]
    assert summary["search"]["requests"] == 6 == len(fake2.calls)

    upstream = read(tmp_path, "upstream.json")
    assert upstream["window"] == {"start": "2026-11-21", "end": "2026-12-25", "days": 35}
    assert upstream["search_coverage"] == {
        "from": "2026-11-20",
        "to": "2026-12-25",
        "covered_days": 36,
        "total_days": 36,
        "failed_days": [],
    }
    assert upstream["by_day"]["2026-12-25"] == 2
    assert upstream["coverage"]["complete"] is True

    loaded = MergedCache(cache_path(tmp_path)).load()
    assert loaded.data is not None
    assert (loaded.data.covered_from, loaded.data.covered_to) == (
        date(2026, 11, 21),
        date(2026, 12, 25),
    )
    assert sorted(item["number"] for item in loaded.data.items) == [
        1002,
        1003,
        1004,
        1008,
        1009,
        1101,
    ]


# --- cache usability fallbacks ---------------------------------------------


def test_requested_window_older_than_cache_triggers_full_backfill(tmp_path: Path) -> None:
    first, _, _ = run_collect(tmp_path, use_cache=True)
    assert first["merged_cache"]["mode"] == "full"
    assert first["merged_cache"]["cache_written"] is True

    older = merged_items() + [
        make_pr(
            900,
            merged_at="2026-10-28T10:00:00Z",
            author="old",
            title="[NPU] old PR",
        )
    ]
    fake2 = FakeGitHub(merged=older, open_prs=open_items(), upstream=upstream_items())
    summary, _, _ = run_collect(
        tmp_path,
        fake=fake2,
        use_cache=True,
        history_days=60,
        include_upstream=False,
    )

    assert summary["days"] == 60
    assert summary["merged_cache"]["mode"] == "full"
    assert summary["merged_cache"]["cache_hit"] is False
    assert summary["merged_cache"]["reason"] == "coverage_start"
    assert summary["merged_cache"]["cache_written"] is True
    assert summary["merged_cache"]["reused_items"] == 0
    assert summary["merged_cache"]["rechecked_items"] == 7
    assert summary["merged_cache"]["buckets_fetched"] == 3
    assert [b["local_start"] for b in summary["merged_cache"]["fetched_buckets"]] == [
        "2026-10-26",
        "2026-11-01",
        "2026-12-01",
    ]
    assert recheck_ranges(fake2) == [
        "2026-10-25..2026-10-31",
        "2026-10-31..2026-11-30",
        "2026-11-30..2026-12-24",
    ]
    assert upstream_queries(fake2) == []
    assert summary["search"]["requests"] == 4 == len(fake2.calls)

    merged = read(tmp_path, "merged-trend.json")
    assert merged["start"] == "2026-10-26" and merged["days"] == 60
    assert [pr["number"] for pr in merged["npu_prs"]] == [
        1009,
        1004,
        1003,
        1002,
        1001,
        1007,
        900,
    ]
    assert merged["stats"]["by_day"]["2026-10-28"] == 1
    assert merged["stats"]["by_day"]["2026-11-19"] == 1
    assert len(merged["stats"]["by_day"]) == 60
    assert merged["coverage"]["complete"] is True
    assert merged["search_coverage"]["mode"] == "full"
    assert merged["search_coverage"]["cache_used"] is False

    loaded = MergedCache(cache_path(tmp_path)).load()
    assert loaded.data is not None
    assert (loaded.data.covered_from, loaded.data.covered_to) == (
        date(2026, 10, 26),
        date(2026, 12, 24),
    )
    assert len(loaded.data.covered_dates) == 60
    assert sorted(item["number"] for item in loaded.data.items) == [
        900,
        1001,
        1002,
        1003,
        1004,
        1007,
        1009,
    ]


def _payload_text(mutate=None, *, covered_to: str = "2026-12-24") -> str:
    start, end = date(2026, 11, 20), date.fromisoformat(covered_to)
    payload: dict[str, Any] = {
        "version": MERGED_CACHE_VERSION,
        "complete": True,
        "repo": "sgl-project/sglang",
        "labels": ["npu"],
        "covered_from": start.isoformat(),
        "covered_to": end.isoformat(),
        "covered_dates": [
            (start + timedelta(days=offset)).isoformat()
            for offset in range((end - start).days + 1)
        ],
        "updated_at": "2026-12-24T00:00:00Z",
        "items": [
            make_pr(1001, merged_at="2026-11-20T02:00:00Z", author="alice", title="[NPU] init")
        ],
    }
    if mutate is not None:
        mutate(payload)
    return json.dumps(payload)


@pytest.mark.parametrize(
    ("name", "text", "reason"),
    [
        ("corrupt-json", "not json at all", "corrupt"),
        ("corrupt-shape", "[1, 2, 3]", "corrupt"),
        (
            "wrong-version",
            _payload_text(lambda p: p.__setitem__("version", 99)),
            "version",
        ),
        (
            "complete-false",
            _payload_text(lambda p: p.__setitem__("complete", False)),
            "incomplete",
        ),
        (
            "missing-covered-date",
            _payload_text(lambda p: p.__setitem__("covered_dates", p["covered_dates"][:-1])),
            "incomplete",
        ),
        (
            "labels-changed",
            _payload_text(lambda p: p.__setitem__("labels", ["other"])),
            "labels_changed",
        ),
        (
            "repo-changed",
            _payload_text(lambda p: p.__setitem__("repo", "other/repo")),
            "repo_changed",
        ),
        (
            "covered-to-after-window",
            _payload_text(covered_to="2026-12-26"),
            "coverage_end",
        ),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_unusable_cache_falls_back_to_full_backfill_and_rewrites_cache(
    tmp_path: Path, name: str, text: str, reason: str
) -> None:
    cache_file = cache_path(tmp_path)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(text, encoding="utf-8")

    summary, fake, _ = run_collect(tmp_path, use_cache=True)

    assert summary["merged_cache"]["mode"] == "full", name
    assert summary["merged_cache"]["cache_hit"] is False, name
    assert summary["merged_cache"]["reason"] == reason, name
    assert summary["merged_cache"]["cache_written"] is True, name
    assert summary["merged_cache"]["reused_items"] == 0, name
    assert summary["merged_cache"]["buckets_fetched"] == 2, name
    assert recheck_ranges(fake) == ["2026-11-19..2026-11-30", "2026-11-30..2026-12-24"], name
    assert summary["search"]["requests"] == 39 == len(fake.calls), name
    merged = read(tmp_path, "merged-trend.json")
    assert [pr["number"] for pr in merged["npu_prs"]] == [1009, 1004, 1003, 1002, 1001], name
    assert merged["coverage"]["complete"] is True, name
    assert merged["degraded"] is False, name

    loaded = MergedCache(cache_file).load()
    assert loaded.reason == "ok", name
    assert loaded.data is not None
    assert (loaded.data.covered_from, loaded.data.covered_to) == (
        date(2026, 11, 20),
        date(2026, 12, 24),
    ), name
    assert len(loaded.data.items) == 5, name


# --- failures leave the cache unchanged ------------------------------------


def test_warm_recheck_failure_keeps_cache_bytes_and_reports_gaps(tmp_path: Path) -> None:
    first, _, _ = run_collect(tmp_path, use_cache=True)
    assert first["merged_cache"]["cache_written"] is True
    cache_file = cache_path(tmp_path)
    before = cache_file.read_bytes()

    def fail(query, params):
        if (
            "label:npu" in query
            and "is:merged" in query
            and "merged:2026-11-30..2026-12-24" in query
        ):
            return server_error(502)
        return None

    summary, fake, _ = run_collect(
        tmp_path,
        fail=fail,
        use_cache=True,
        client_kwargs={"max_retries": 1, "backoff_base": 1.0},
    )

    assert summary["merged_cache"]["mode"] == "incremental"
    assert summary["merged_cache"]["cache_hit"] is True
    assert summary["merged_cache"]["cache_written"] is False
    assert summary["merged_cache"]["complete"] is False
    assert summary["merged_cache"]["reused_items"] == 1
    assert summary["merged_cache"]["rechecked_items"] == 0
    assert summary["merged_cache"]["buckets_fetched"] == 1
    assert [b["local_start"] for b in summary["merged_cache"]["fetched_buckets"]] == [
        "2026-11-25"
    ]
    assert summary["merged_cache"]["recheck_from"] == "2026-11-25"
    # Nov recheck bucket (ok) + Dec recheck bucket (2 attempts) + open + 2 upstream.
    assert summary["search"]["requests"] == 6 == len(fake.calls)
    assert summary["search"]["cache_hits"] == 34

    merged = read(tmp_path, "merged-trend.json")
    assert merged["degraded"] is True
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
    assert [pr["number"] for pr in merged["npu_prs"]] == [1001]
    assert merged["covered_from"] == "2026-11-20"
    assert [w["code"] for w in merged["warnings"]] == ["NPU_PR_BUCKET_FAILED"]
    assert "2026-12-01..2026-12-24" in merged["warnings"][0]["message"]
    assert merged["search_coverage"]["failed_buckets"][0]["local_start"] == "2026-12-01"
    assert merged["search_coverage"]["failed_buckets"][0]["kind"] == "failed"
    assert merged["search_coverage"]["cache_used"] is True

    # The old cache bytes are untouched and still describe the complete cold run.
    assert cache_file.read_bytes() == before
    loaded = MergedCache(cache_file).load()
    assert loaded.reason == "ok" and loaded.data is not None
    assert (loaded.data.covered_from, loaded.data.covered_to) == (
        date(2026, 11, 20),
        date(2026, 12, 24),
    )
    assert len(loaded.data.items) == 5
    assert [item["number"] for item in loaded.data.items] == [1001, 1002, 1003, 1004, 1009]

    # Open and upstream are unaffected by the merged gap.
    assert read(tmp_path, "open.json")["degraded"] is False
    assert read(tmp_path, "upstream.json")["degraded"] is False
    assert summary["degraded"] is True
    assert [w["code"] for w in summary["warnings"]] == ["NPU_PR_BUCKET_FAILED"]


def test_failed_cold_run_writes_no_cache_and_next_run_backfills(tmp_path: Path) -> None:
    def fail(query, params):
        if (
            "label:npu" in query
            and "is:merged" in query
            and "merged:2026-11-30..2026-12-24" in query
        ):
            return server_error(502)
        return None

    failed, _, _ = run_collect(
        tmp_path,
        fail=fail,
        use_cache=True,
        client_kwargs={"max_retries": 1, "backoff_base": 1.0},
    )
    assert failed["merged_cache"]["mode"] == "full"
    assert failed["merged_cache"]["cache_written"] is False
    assert failed["merged_cache"]["complete"] is False
    assert not cache_path(tmp_path).exists()
    failed_doc = read(tmp_path, "merged-trend.json")
    assert failed_doc["degraded"] is True
    assert failed_doc["coverage"]["complete"] is False

    # No cache exists, so the next successful run is a full backfill that writes it.
    summary, fake, _ = run_collect(tmp_path, use_cache=True)
    assert summary["merged_cache"]["mode"] == "full"
    assert summary["merged_cache"]["reason"] == "missing"
    assert summary["merged_cache"]["cache_written"] is True
    assert recheck_ranges(fake) == ["2026-11-19..2026-11-30", "2026-11-30..2026-12-24"]
    assert read(tmp_path, "merged-trend.json")["degraded"] is False
    loaded = MergedCache(cache_path(tmp_path)).load()
    assert loaded.reason == "ok" and loaded.data is not None
    assert len(loaded.data.items) == 5


# --- recheck_days -----------------------------------------------------------


def test_recheck_days_from_config_and_keyword_override(tmp_path: Path) -> None:
    raw = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    raw["recheck_days"] = 7

    cold, _, _ = run_collect(tmp_path, use_cache=True, config=raw)
    assert cold["merged_cache"]["mode"] == "full"
    assert cold["merged_cache"]["recheck_days"] == 7

    warm, fake2, _ = run_collect(tmp_path, use_cache=True, config=raw)
    assert warm["merged_cache"]["mode"] == "incremental"
    assert warm["merged_cache"]["recheck_days"] == 7
    assert warm["merged_cache"]["recheck_from"] == "2026-12-18"
    assert warm["merged_cache"]["recheck_to"] == "2026-12-24"
    assert warm["merged_cache"]["buckets_fetched"] == 1
    assert recheck_ranges(fake2) == ["2026-12-17..2026-12-24"]
    assert warm["merged_cache"]["cached_items"] == 5
    assert warm["merged_cache"]["reused_items"] == 3  # #1001, #1002, #1003
    assert warm["merged_cache"]["rechecked_items"] == 2  # #1004, #1009
    assert warm["search"]["requests"] == 4 == len(fake2.calls)
    merged = read(tmp_path, "merged-trend.json")
    assert [pr["number"] for pr in merged["npu_prs"]] == [1009, 1004, 1003, 1002, 1001]
    assert merged["coverage"]["complete"] is True

    # Keyword override wins over config: 5 days ending Dec 24 -> Dec 20..24.
    warm5, fake3, _ = run_collect(
        tmp_path, use_cache=True, config=raw, recheck_days=5
    )
    assert warm5["merged_cache"]["mode"] == "incremental"
    assert warm5["merged_cache"]["recheck_days"] == 5
    assert warm5["merged_cache"]["recheck_from"] == "2026-12-20"
    assert warm5["merged_cache"]["buckets_fetched"] == 1
    assert recheck_ranges(fake3) == ["2026-12-19..2026-12-24"]
    assert warm5["merged_cache"]["reused_items"] == 3
    assert warm5["merged_cache"]["rechecked_items"] == 2
    assert warm5["search"]["requests"] == 4 == len(fake3.calls)


def test_invalid_recheck_days_rejected_before_any_work(tmp_path: Path) -> None:
    fake = FakeGitHub()
    client = SearchClient(
        fake, min_interval=0.0, sleep=lambda delay: None, monotonic=lambda: 0.0
    )
    for bad in (0, -1, True, "30", 1.5):
        with pytest.raises(ValueError, match="recheck_days"):
            collect_npu_prs(
                client,
                CONFIG_PATH,
                tmp_path / "site",
                tmp_path / "data",
                NOW,
                include_upstream=False,
                recheck_days=bad,
            )
    assert fake.calls == []
    assert not (tmp_path / "site").exists()
    assert not (tmp_path / "data").exists()


# --- shorter/history override + use_cache=False + missing data dir ---------


def test_shorter_history_reuses_cache_then_wider_history_backfills(tmp_path: Path) -> None:
    cold, _, _ = run_collect(tmp_path, use_cache=True)
    assert cold["merged_cache"]["cache_written"] is True

    short, fake_short, _ = run_collect(tmp_path, use_cache=True, history_days=7)
    assert short["merged_cache"]["mode"] == "incremental"
    assert short["merged_cache"]["recheck_from"] == "2026-12-18"
    assert short["merged_cache"]["reused_items"] == 0
    assert short["merged_cache"]["rechecked_items"] == 2
    assert recheck_ranges(fake_short) == ["2026-12-17..2026-12-24"]
    merged_short = read(tmp_path, "merged-trend.json")
    assert merged_short["start"] == "2026-12-18"
    assert merged_short["end"] == "2026-12-24"
    assert merged_short["days"] == 7
    assert [pr["number"] for pr in merged_short["npu_prs"]] == [1009, 1004]
    assert list(merged_short["stats"]["by_day"]) == [
        "2026-12-18",
        "2026-12-19",
        "2026-12-20",
        "2026-12-21",
        "2026-12-22",
        "2026-12-23",
        "2026-12-24",
    ]
    assert merged_short["covered_from"] == "2026-12-18"
    loaded = MergedCache(cache_path(tmp_path)).load()
    assert loaded.data is not None
    assert (loaded.data.covered_from, loaded.data.covered_to) == (
        date(2026, 12, 18),
        date(2026, 12, 24),
    )
    assert sorted(item["number"] for item in loaded.data.items) == [1004, 1009]

    # A wider request than the rewritten 7-day cache needs a full backfill.
    wider, fake_wider, _ = run_collect(tmp_path, use_cache=True)
    assert wider["merged_cache"]["mode"] == "full"
    assert wider["merged_cache"]["reason"] == "coverage_start"
    assert wider["merged_cache"]["cache_written"] is True
    assert recheck_ranges(fake_wider) == ["2026-11-19..2026-11-30", "2026-11-30..2026-12-24"]
    merged_wide = read(tmp_path, "merged-trend.json")
    assert [pr["number"] for pr in merged_wide["npu_prs"]] == [1009, 1004, 1003, 1002, 1001]
    assert merged_wide["coverage"]["complete"] is True


def test_use_cache_false_uses_full_fetches_and_writes_no_cache(tmp_path: Path) -> None:
    summary, fake, _ = run_collect(tmp_path, use_cache=False)
    assert summary["merged_cache"]["mode"] == "disabled"
    assert summary["merged_cache"]["cache_hit"] is False
    assert summary["merged_cache"]["cache_written"] is False
    assert summary["merged_cache"]["reason"] == "disabled"
    assert summary["merged_cache"]["buckets_fetched"] == 2
    assert summary["search"]["merged_cache_hit"] is False
    assert summary["search"]["merged_cache_written"] is False
    assert summary["search"]["cache_hits"] == 0
    assert summary["search"]["requests"] == 39 == len(fake.calls)
    assert not cache_path(tmp_path).exists()
    assert not upstream_cache_dir(tmp_path).exists()
    assert recheck_ranges(fake) == ["2026-11-19..2026-11-30", "2026-11-30..2026-12-24"]
    assert len(upstream_queries(fake)) == 36
    assert read(tmp_path, "merged-trend.json")["coverage"]["complete"] is True


def test_use_cache_false_ignores_and_preserves_existing_cache(tmp_path: Path) -> None:
    cold, _, _ = run_collect(tmp_path, use_cache=True)
    assert cold["merged_cache"]["cache_written"] is True
    cache_file = cache_path(tmp_path)
    before_cache = cache_file.read_bytes()
    before_upstream = sorted(
        path.name for path in upstream_cache_dir(tmp_path).glob("*.json")
    )
    assert len(before_upstream) == 34

    # #1001 is removed from the source: if the cache were read it would still
    # appear, so its absence proves the cache was bypassed.
    without_1001 = [
        item for item in merged_items() if item["number"] != 1001
    ]
    fake2 = FakeGitHub(
        merged=without_1001, open_prs=open_items(), upstream=upstream_items()
    )
    summary, _, _ = run_collect(tmp_path, fake=fake2, use_cache=False)
    merged = read(tmp_path, "merged-trend.json")
    assert [pr["number"] for pr in merged["npu_prs"]] == [1009, 1004, 1003, 1002]
    assert summary["merged_cache"]["mode"] == "disabled"
    assert summary["merged_cache"]["cache_hit"] is False
    assert summary["merged_cache"]["cache_written"] is False
    assert summary["search"]["cache_hits"] == 0
    assert summary["search"]["requests"] == 39 == len(fake2.calls)
    # Neither cache is modified by a cache-disabled run.
    assert cache_file.read_bytes() == before_cache
    assert (
        sorted(path.name for path in upstream_cache_dir(tmp_path).glob("*.json"))
        == before_upstream
    )
    # The next cached run still sees the old complete cache.
    loaded = MergedCache(cache_file).load()
    assert loaded.reason == "ok" and loaded.data is not None
    assert len(loaded.data.items) == 5


def test_missing_data_dir_disables_cache_without_failing(tmp_path: Path) -> None:
    fake = FakeGitHub(merged=merged_items(), open_prs=open_items(), upstream=[])
    client = SearchClient(
        fake, min_interval=0.0, sleep=lambda delay: None, monotonic=lambda: 0.0
    )
    summary = collect_npu_prs(
        client,
        CONFIG_PATH,
        tmp_path / "site",
        None,
        NOW,
        35,
        include_upstream=False,
    )
    assert summary["merged_cache"]["mode"] == "disabled"
    assert summary["merged_cache"]["cache_path"] is None
    assert summary["merged_cache"]["cache_written"] is False
    assert summary["merged_cache"]["reason"] == "disabled"
    assert summary["merged_cache"]["buckets_fetched"] == 2
    assert summary["search"]["requests"] == 3 == len(fake.calls)
    assert read(tmp_path, "merged-trend.json")["coverage"]["complete"] is True
    assert not (tmp_path / "data").exists()
