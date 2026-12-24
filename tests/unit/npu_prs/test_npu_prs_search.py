"""Unit tests for the paced GitHub Search client and bucketed collectors."""

from __future__ import annotations

import time
from datetime import date, timedelta

import pytest

from collector.common.github import GitHubApiError
from collector.npu_prs.search import (
    SearchCapExceeded,
    SearchClient,
    SearchError,
    UpstreamDayCache,
    collect_merged_buckets,
    collect_open_prs,
    collect_upstream_days,
    merged_query,
    month_ranges,
    open_query,
    upstream_day_query,
)
from tests.unit.npu_prs.support import (
    FakeGitHub,
    forbidden_error,
    make_pr,
    rate_limit_error,
    server_error,
)


class Clock:
    """Fake monotonic clock whose sleep advances time and records delays."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, delay: float) -> None:
        self.sleeps.append(delay)
        self.now += delay


def make_client(fake, **kwargs):
    clock = kwargs.pop("clock", Clock())
    kwargs.setdefault("min_interval", 0.0)
    kwargs.setdefault("sleep", clock.sleep)
    kwargs.setdefault("monotonic", clock.monotonic)
    return SearchClient(fake, **kwargs), clock


def total_payload(total: int, items: list[dict], *, incomplete: bool = False) -> dict:
    return {"total_count": total, "incomplete_results": incomplete, "items": items}


# --- query builders ---------------------------------------------------------


def test_query_builders_match_confirmed_rules() -> None:
    assert merged_query(
        "sgl-project/sglang", ("npu",), date(2025, 12, 24), date(2026, 1, 31)
    ) == (
        "repo:sgl-project/sglang is:pr is:merged label:npu "
        "merged:2025-12-24..2026-01-31"
    )
    assert upstream_day_query("sgl-project/sglang", date(2026, 12, 22)) == (
        "repo:sgl-project/sglang is:pr is:merged merged:2026-12-22"
    )
    assert open_query("sgl-project/sglang", ("npu",)) == (
        "repo:sgl-project/sglang is:pr is:open label:npu"
    )
    assert open_query(
        "sgl-project/sglang", ("npu",), date(2020, 1, 1), date(2020, 6, 1)
    ) == (
        "repo:sgl-project/sglang is:pr is:open label:npu "
        "created:2020-01-01..2020-06-01"
    )


def test_month_ranges_clip_to_window() -> None:
    ranges = month_ranges(date(2025, 12, 25), date(2026, 3, 2))
    assert ranges == [
        (date(2025, 12, 25), date(2025, 12, 31)),
        (date(2026, 1, 1), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 28)),
        (date(2026, 3, 1), date(2026, 3, 2)),
    ]


# --- SearchClient pagination, pacing, rate limits ---------------------------


def test_collect_query_paginates_and_counts_requests() -> None:
    items = [
        make_pr(number, merged_at="2026-01-15T10:00:00Z")
        for number in range(1, 251)
    ]
    fake = FakeGitHub(merged=items)
    client, clock = make_client(fake, page_size=100)
    total, got = client.collect_query(
        "repo:sgl-project/sglang is:pr is:merged label:npu merged:2026-01-01..2026-01-31"
    )
    assert total == 250
    assert [item["number"] for item in got] == list(range(1, 251))
    assert client.requests == 3
    assert [call["params"]["page"] for call in fake.calls] == [1, 2, 3]
    assert client.retries == 0


def test_search_client_paces_requests_to_stay_under_rate_limit() -> None:
    fake = FakeGitHub(
        merged=[
            make_pr(number, merged_at="2026-01-15T10:00:00Z")
            for number in range(1, 251)
        ]
    )
    clock = Clock()
    client = SearchClient(
        fake,
        min_interval=2.1,
        sleep=clock.sleep,
        monotonic=clock.monotonic,
    )
    client.collect_query(
        "repo:sgl-project/sglang is:pr is:merged label:npu merged:2026-01-01..2026-01-31"
    )
    # First request is immediate; each later request waits the full interval.
    assert clock.sleeps == [pytest.approx(2.1), pytest.approx(2.1)]
    assert client.sleep_seconds == pytest.approx(4.2)


def test_search_client_retries_rate_limit_with_backoff_and_reports_counts() -> None:
    attempts = {"n": 0}

    def handler(path, params):
        attempts["n"] += 1
        if attempts["n"] <= 2:
            raise rate_limit_error()
        return total_payload(1, [make_pr(1, merged_at="2026-12-20T00:00:00Z")])

    clock = Clock()
    client = SearchClient(
        handler,
        min_interval=0.0,
        max_retries=3,
        backoff_base=1.0,
        sleep=clock.sleep,
        monotonic=clock.monotonic,
    )
    total, items = client.collect_query(
        "repo:sgl-project/sglang is:pr is:merged label:npu merged:2026-12-20..2026-12-20"
    )
    assert total == 1 and len(items) == 1
    assert client.requests == 3
    assert client.retries == 2
    assert clock.sleeps == [1.0, 2.0]
    assert attempts["n"] == 3


def test_search_client_gives_up_after_max_retries_with_clear_error() -> None:
    calls = {"n": 0}

    def handler(path, params):
        calls["n"] += 1
        raise rate_limit_error()

    clock = Clock()
    client = SearchClient(
        handler,
        min_interval=0.0,
        max_retries=2,
        backoff_base=1.0,
        sleep=clock.sleep,
        monotonic=clock.monotonic,
    )
    with pytest.raises(SearchError, match="after 3 attempt"):
        client.collect_query("repo:sgl-project/sglang is:pr is:merged merged:2026-12-20..2026-12-20")
    assert client.requests == 3
    assert client.retries == 2
    assert clock.sleeps == [1.0, 2.0]
    assert calls["n"] == 3


def test_non_rate_limit_403_and_422_are_not_retried() -> None:
    for error in (forbidden_error(), GitHubApiError("bad query", status_code=422)):
        calls = {"n": 0}

        def handler(path, params, error=error):
            calls["n"] += 1
            raise error

        clock = Clock()
        client = SearchClient(
            handler,
            min_interval=0.0,
            max_retries=3,
            sleep=clock.sleep,
            monotonic=clock.monotonic,
        )
        with pytest.raises(SearchError):
            client.collect_query("repo:sgl-project/sglang is:pr is:merged merged:2026-12-20")
        assert calls["n"] == 1
        assert client.retries == 0
        assert clock.sleeps == []


def test_incomplete_results_is_retried_then_accepted() -> None:
    page = [
        {"number": 1, "pull_request": {"merged_at": "2026-12-20T00:00:00Z"}},
    ]
    responses = [
        total_payload(1, page, incomplete=True),
        total_payload(1, page, incomplete=False),
    ]
    client = SearchClient(
        lambda path, params: responses.pop(0),
        min_interval=0.0,
        max_retries=2,
        backoff_base=1.0,
        sleep=lambda delay: None,
        monotonic=lambda: 0.0,
    )
    total, items = client.collect_query("q")
    assert total == 1 and len(items) == 1
    assert client.retries == 1


def test_short_pagination_fails_strict_queries_but_open_tolerates_it() -> None:
    def handler(path, params):
        if params["page"] == 1:
            return total_payload(250, [make_pr(i) for i in range(1, 101)])
        return total_payload(250, [])

    client = SearchClient(
        handler,
        min_interval=0.0,
        sleep=lambda delay: None,
        monotonic=lambda: 0.0,
    )
    with pytest.raises(SearchError, match="returned 100 of 250"):
        client.collect_query("q", require_complete=True)
    total, items = client.collect_query("q", require_complete=False)
    assert total == 250
    assert len(items) == 100


def test_query_over_cap_raises_before_fetching_more_pages() -> None:
    fake = FakeGitHub(
        merged=[
            make_pr(number, merged_at="2026-01-15T10:00:00Z")
            for number in range(1, 1501)
        ]
    )
    client, _ = make_client(fake, page_size=100)
    with pytest.raises(SearchCapExceeded) as excinfo:
        client.collect_query(
            "repo:sgl-project/sglang is:pr is:merged label:npu merged:2026-01-01..2026-01-31"
        )
    assert excinfo.value.total_count == 1500
    assert excinfo.value.cap == 1000
    assert client.requests == 1
    assert len(fake.calls) == 1


def test_from_client_wraps_github_like_objects_and_rejects_others() -> None:
    fake = FakeGitHub(open_prs=[make_pr(1)])
    client = SearchClient.from_client(fake, min_interval=0.0)
    total, items = client.collect_query(
        "repo:sgl-project/sglang is:pr is:open label:npu"
    )
    assert total == 1 and len(items) == 1
    assert SearchClient.from_client(client) is client
    with pytest.raises(TypeError):
        SearchClient("not-a-client")
    with pytest.raises(ValueError):
        SearchClient(fake, cap=1001)


# --- merged buckets ---------------------------------------------------------


def test_collect_merged_buckets_queries_with_utc_buffer_and_local_filter() -> None:
    merged_items = [
        make_pr(1, merged_at="2026-11-30T17:00:00Z"),  # local Dec 1
        make_pr(2, merged_at="2026-11-30T10:00:00Z"),  # local Nov 30
        make_pr(3, merged_at="2026-12-24T16:30:00Z"),  # local Dec 25 -> outside
        make_pr(4, merged_at="2026-12-10T10:00:00Z"),  # local Dec 10
    ]
    fake = FakeGitHub(merged=merged_items)
    client, _ = make_client(fake)
    result = collect_merged_buckets(
        client,
        repo="sgl-project/sglang",
        labels=("npu",),
        start=date(2026, 11, 20),
        end=date(2026, 12, 24),
        bucket="month",
    )
    assert [call["params"]["q"] for call in fake.calls] == [
        "repo:sgl-project/sglang is:pr is:merged label:npu merged:2026-11-19..2026-11-30",
        "repo:sgl-project/sglang is:pr is:merged label:npu merged:2026-11-30..2026-12-24",
    ]
    assert [item["number"] for item in result.items] == [2, 1, 4]
    assert result.complete is True
    assert result.failures == []
    assert result.covered_dates == {
        date(2026, 11, 20) + timedelta(days=offset) for offset in range(35)
    }
    assert result.buckets[0]["local_start"] == "2026-11-20"
    assert result.buckets[0]["local_end"] == "2026-11-30"
    assert result.buckets[0]["total_count"] == 2
    assert result.buckets[0]["fetched"] == 1  # only local Nov 30 item kept
    assert result.buckets[1]["local_start"] == "2026-12-01"
    # The UTC buffer overlaps the previous day, so the raw query sees 4 PRs
    # (including #2 and #3) while local filtering keeps only Dec 1 and Dec 10.
    assert result.buckets[1]["total_count"] == 4
    assert result.buckets[1]["fetched"] == 2


def test_collect_merged_buckets_splits_ranges_above_the_1000_cap() -> None:
    # 1100 merged PRs across December 2026: the month bucket exceeds 1000 and
    # is split in half before fetching, so nothing is truncated.
    items = [
        make_pr(number, merged_at=f"2026-12-{1 + (number % 28):02d}T10:00:00Z")
        for number in range(1, 1101)
    ]
    fake = FakeGitHub(merged=items)
    client, _ = make_client(fake)
    result = collect_merged_buckets(
        client,
        repo="sgl-project/sglang",
        labels=("npu",),
        start=date(2026, 12, 1),
        end=date(2026, 12, 31),
        bucket="month",
    )
    assert result.complete is True
    assert result.failures == []
    assert len(result.items) == 1100
    assert len(result.covered_dates) == 31
    queries = [call["params"]["q"] for call in fake.calls]
    # Parent over-cap query first, then the two halves (each paginated, so the
    # same child query repeats for its pages); nothing is truncated.
    assert queries[0] == (
        "repo:sgl-project/sglang is:pr is:merged label:npu "
        "merged:2026-11-30..2026-12-31"
    )
    assert list(dict.fromkeys(queries)) == [
        "repo:sgl-project/sglang is:pr is:merged label:npu "
        "merged:2026-11-30..2026-12-31",
        "repo:sgl-project/sglang is:pr is:merged label:npu "
        "merged:2026-11-30..2026-12-15",
        "repo:sgl-project/sglang is:pr is:merged label:npu "
        "merged:2026-12-15..2026-12-31",
    ]
    assert len(queries) == 1 + 6 + 6
    assert [bucket["local_start"] for bucket in result.buckets] == [
        "2026-12-01",
        "2026-12-16",
    ]


def test_single_day_above_cap_is_a_failure_not_a_truncation() -> None:
    items = [
        make_pr(number, merged_at="2026-12-10T10:00:00Z") for number in range(1, 1002)
    ]
    fake = FakeGitHub(merged=items)
    client, _ = make_client(fake)
    result = collect_merged_buckets(
        client,
        repo="sgl-project/sglang",
        labels=("npu",),
        start=date(2026, 12, 10),
        end=date(2026, 12, 10),
        bucket="month",
    )
    assert result.complete is False
    assert result.items == []
    assert result.covered_dates == set()
    assert len(result.failures) == 1
    assert result.failures[0].kind == "cap"
    assert result.failures[0].local_start == date(2026, 12, 10)
    assert "1001" in result.failures[0].reason


def test_failed_merged_bucket_is_reported_and_dates_stay_uncovered() -> None:
    items = [
        make_pr(1, merged_at="2026-11-25T10:00:00Z"),
        make_pr(2, merged_at="2026-12-10T10:00:00Z"),
    ]

    def fail(query, params):
        if "merged:2026-11-19..2026-11-30" in query:
            return server_error(502)
        return None

    fake = FakeGitHub(merged=items, fail=fail)
    client, clock = make_client(fake, max_retries=1, backoff_base=1.0)
    result = collect_merged_buckets(
        client,
        repo="sgl-project/sglang",
        labels=("npu",),
        start=date(2026, 11, 20),
        end=date(2026, 12, 24),
        bucket="month",
    )
    assert result.complete is False
    assert len(result.failures) == 1
    failure = result.failures[0]
    assert failure.kind == "failed"
    assert (failure.local_start, failure.local_end) == (
        date(2026, 11, 20),
        date(2026, 11, 30),
    )
    # Only December is covered; November dates are gaps, not zeros.
    assert result.covered_dates == {
        date(2026, 12, 1) + timedelta(days=offset) for offset in range(24)
    }
    assert [item["number"] for item in result.items] == [2]
    assert clock.sleeps == [1.0]


# --- open snapshot ----------------------------------------------------------


def test_collect_open_prs_uses_current_snapshot_query() -> None:
    fake = FakeGitHub(open_prs=[make_pr(1), make_pr(2, draft=True)])
    client, _ = make_client(fake)
    result = collect_open_prs(
        client, repo="sgl-project/sglang", labels=("npu",), today=date(2026, 12, 24)
    )
    assert result.complete is True
    assert result.expected_total == 2
    assert [item["number"] for item in result.items] == [1, 2]
    assert [call["params"]["q"] for call in fake.calls] == [
        "repo:sgl-project/sglang is:pr is:open label:npu"
    ]


def test_collect_open_prs_splits_created_ranges_when_over_cap() -> None:
    start_day = date(2024, 1, 1)
    items = [
        make_pr(
            number,
            created_at=(start_day + timedelta(days=number - 1)).isoformat()
            + "T00:00:00Z",
        )
        for number in range(1, 1002)
    ]
    fake = FakeGitHub(open_prs=items)
    client, _ = make_client(fake)
    result = collect_open_prs(
        client, repo="sgl-project/sglang", labels=("npu",), today=date(2026, 12, 24)
    )
    assert result.complete is True
    assert result.expected_total == 1001
    assert len(result.items) == 1001
    assert len({item["number"] for item in result.items}) == 1001
    queries = [call["params"]["q"] for call in fake.calls]
    assert queries[0] == "repo:sgl-project/sglang is:pr is:open label:npu"
    assert all("created:" in query for query in queries[1:])
    assert sum(1 for query in queries if "created:" in query) >= 2


def test_open_snapshot_failure_marks_incomplete() -> None:
    fake = FakeGitHub(
        open_prs=[make_pr(1)],
        fail=lambda query, params: server_error(503),
    )
    client, _ = make_client(fake, max_retries=1)
    result = collect_open_prs(
        client, repo="sgl-project/sglang", labels=("npu",), today=date(2026, 12, 24)
    )
    assert result.complete is False
    assert result.expected_total is None
    assert result.items == []
    assert len(result.failures) == 1
    assert result.failures[0].kind == "failed"
    assert result.failures[0].created_from is None


def test_open_single_day_over_cap_is_a_failure() -> None:
    items = [
        make_pr(number, created_at="2026-01-01T00:00:00Z")
        for number in range(1, 1002)
    ]
    fake = FakeGitHub(open_prs=items)
    client, _ = make_client(fake)
    result = collect_open_prs(
        client,
        repo="sgl-project/sglang",
        labels=("npu",),
        today=date(2026, 12, 24),
        max_depth=40,
    )
    assert result.complete is False
    assert result.failures
    assert any(
        failure.kind == "cap"
        and failure.created_from == date(2026, 1, 1)
        and failure.created_to == date(2026, 1, 1)
        for failure in result.failures
    )
    assert result.expected_total == 1001


# --- upstream daily ---------------------------------------------------------


def test_collect_upstream_days_queries_one_search_per_utc_day() -> None:
    upstream = [
        make_pr(1, merged_at="2026-12-20T10:00:00Z", labels=()),
        make_pr(2, merged_at="2026-12-21T10:00:00Z", labels=()),
        make_pr(3, merged_at="2026-12-21T17:00:00Z", labels=()),
        make_pr(4, merged_at="2026-12-23T10:00:00Z", labels=()),
    ]
    fake = FakeGitHub(upstream=upstream)
    client, _ = make_client(fake)
    search_days = [date(2026, 12, 20) + timedelta(days=offset) for offset in range(5)]
    result = collect_upstream_days(
        client, repo="sgl-project/sglang", search_days=search_days
    )
    assert result.failures == []
    assert sorted(result.days) == search_days
    assert len(result.days[date(2026, 12, 21)]) == 2
    assert result.days[date(2026, 12, 22)] == []
    assert [call["params"]["q"] for call in fake.calls] == [
        "repo:sgl-project/sglang is:pr is:merged merged:2026-12-20",
        "repo:sgl-project/sglang is:pr is:merged merged:2026-12-21",
        "repo:sgl-project/sglang is:pr is:merged merged:2026-12-22",
        "repo:sgl-project/sglang is:pr is:merged merged:2026-12-23",
        "repo:sgl-project/sglang is:pr is:merged merged:2026-12-24",
    ]
    # No label filter: upstream is the unfiltered background line.
    assert all("label:" not in query for query in fake.queries())


def test_upstream_failed_day_is_recorded_and_omitted() -> None:
    upstream = [
        make_pr(1, merged_at="2026-12-21T10:00:00Z", labels=()),
        make_pr(2, merged_at="2026-12-23T10:00:00Z", labels=()),
    ]

    def fail(query, params):
        if query.endswith("merged:2026-12-22"):
            return server_error(502)
        return None

    fake = FakeGitHub(upstream=upstream, fail=fail)
    client, _ = make_client(fake, max_retries=1, backoff_base=1.0)
    search_days = [date(2026, 12, 20) + timedelta(days=offset) for offset in range(5)]
    result = collect_upstream_days(
        client, repo="sgl-project/sglang", search_days=search_days
    )
    assert sorted(result.days) == [
        date(2026, 12, 20),
        date(2026, 12, 21),
        date(2026, 12, 23),
        date(2026, 12, 24),
    ]
    assert result.failed_days == [date(2026, 12, 22)]
    failure = result.failures[0]
    assert failure["day"] == date(2026, 12, 22)
    assert failure["kind"] == "failed"
    assert failure["query"] == (
        "repo:sgl-project/sglang is:pr is:merged merged:2026-12-22"
    )


def test_upstream_day_cache_resumes_and_skips_recent_days(tmp_path) -> None:
    upstream = [
        make_pr(1, merged_at="2026-12-21T10:00:00Z", labels=()),
        make_pr(2, merged_at="2026-12-23T10:00:00Z", labels=()),
    ]
    search_days = [date(2026, 12, 20) + timedelta(days=offset) for offset in range(5)]
    skip = {date(2026, 12, 23), date(2026, 12, 24)}
    now = {"t": time.time()}

    def make_cache():
        return UpstreamDayCache(
            tmp_path / "upstream-days", ttl_hours=12, clock=lambda: now["t"]
        )

    fake1 = FakeGitHub(upstream=upstream)
    client1, _ = make_client(fake1)
    first = collect_upstream_days(
        client1,
        repo="sgl-project/sglang",
        search_days=search_days,
        cache=make_cache(),
        cache_skip_days=skip,
    )
    assert first.cache_hits == 0
    assert len(fake1.calls) == 5
    cache_files = sorted(path.name for path in (tmp_path / "upstream-days").glob("*.json"))
    assert cache_files == [
        "2026-12-20.json",
        "2026-12-21.json",
        "2026-12-22.json",
    ]
    # Cached items are compact but keep the merge identity/timestamp.
    cached_item = first.days[date(2026, 12, 21)]
    assert cached_item[0]["number"] == 1

    fake2 = FakeGitHub(upstream=upstream)
    client2, _ = make_client(fake2)
    second = collect_upstream_days(
        client2,
        repo="sgl-project/sglang",
        search_days=search_days,
        cache=make_cache(),
        cache_skip_days=skip,
    )
    assert second.cache_hits == 3
    assert [call["params"]["q"] for call in fake2.calls] == [
        "repo:sgl-project/sglang is:pr is:merged merged:2026-12-23",
        "repo:sgl-project/sglang is:pr is:merged merged:2026-12-24",
    ]
    assert sorted(second.days) == search_days
    assert len(second.days[date(2026, 12, 21)]) == 1

    # After the 12 h TTL every cached day is fetched again.
    now["t"] += 13 * 3600
    fake3 = FakeGitHub(upstream=upstream)
    client3, _ = make_client(fake3)
    third = collect_upstream_days(
        client3,
        repo="sgl-project/sglang",
        search_days=search_days,
        cache=make_cache(),
        cache_skip_days=skip,
    )
    assert third.cache_hits == 0
    assert len(fake3.calls) == 5
