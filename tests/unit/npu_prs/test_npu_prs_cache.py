"""Unit tests for the NPU PRs caches: permanent upstream days + merged cache.

* Upstream daily cache: historical UTC days are reused without expiry by
  default (``ttl_hours=None``); the two most recent days are always refetched;
  a numeric TTL still works for tests/operations.
* Merged cache: raw merged Search items + coverage metadata round-trip, are
  written compactly/atomically, and missing/corrupt/wrong-version/incomplete
  caches are rejected with a stable reason so the service can backfill.
"""

from __future__ import annotations

import json
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from collector.npu_prs import search as search_module
from collector.npu_prs.search import (
    DEFAULT_CACHE_TTL_HOURS,
    DEFAULT_RECHECK_DAYS,
    MERGED_CACHE_VERSION,
    MergedCache,
    MergedCacheData,
    SearchClient,
    UpstreamDayCache,
    collect_upstream_days,
)
from tests.unit.npu_prs.support import FakeGitHub, make_pr


def make_client(fake: FakeGitHub) -> SearchClient:
    return SearchClient(
        fake,
        min_interval=0.0,
        sleep=lambda delay: None,
        monotonic=lambda: 0.0,
    )


# --- upstream day cache -----------------------------------------------------


def test_upstream_default_cache_never_expires_historical_days_but_refreshes_recent(
    tmp_path: Path,
) -> None:
    assert DEFAULT_CACHE_TTL_HOURS is None
    now = {"t": time.time()}

    def make_cache() -> UpstreamDayCache:
        return UpstreamDayCache(
            tmp_path / "upstream-days", clock=lambda: now["t"]
        )

    search_days = [date(2026, 12, 20) + timedelta(days=offset) for offset in range(5)]
    skip = {date(2026, 12, 23), date(2026, 12, 24)}
    upstream = [
        make_pr(1, merged_at="2026-12-21T10:00:00Z", labels=()),
        make_pr(2, merged_at="2026-12-23T10:00:00Z", labels=()),
    ]
    fake1 = FakeGitHub(upstream=upstream)
    first = collect_upstream_days(
        make_client(fake1),
        repo="sgl-project/sglang",
        search_days=search_days,
        cache=make_cache(),
        cache_skip_days=skip,
    )
    assert first.cache_hits == 0
    assert len(fake1.calls) == 5
    assert sorted(path.name for path in (tmp_path / "upstream-days").glob("*.json")) == [
        "2026-12-20.json",
        "2026-12-21.json",
        "2026-12-22.json",
    ]

    # 30 days later the historical days still hit (no expiry); the two most
    # recent days are skipped from the cache and fetched again.
    now["t"] += 30 * 86400
    fake2 = FakeGitHub(upstream=upstream)
    second = collect_upstream_days(
        make_client(fake2),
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
    assert [item["number"] for item in second.days[date(2026, 12, 21)]] == [1]
    # No cache files are written for the two skipped recent days.
    cached_names = sorted(
        path.name for path in (tmp_path / "upstream-days").glob("*.json")
    )
    assert cached_names == ["2026-12-20.json", "2026-12-21.json", "2026-12-22.json"]


def test_upstream_cache_explicit_ttl_still_expires(tmp_path: Path) -> None:
    now = {"t": time.time()}
    cache = UpstreamDayCache(
        tmp_path / "d", ttl_hours=12, clock=lambda: now["t"]
    )
    cache.put(date(2026, 12, 20), [make_pr(1, merged_at="2026-12-20T10:00:00Z", labels=())])
    assert cache.get(date(2026, 12, 20)) is not None
    now["t"] += 13 * 3600
    assert cache.get(date(2026, 12, 20)) is None


def test_upstream_cache_rejects_negative_ttl(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="ttl_hours"):
        UpstreamDayCache(tmp_path / "d", ttl_hours=-1)


def test_upstream_cache_tolerates_corrupt_day_files(tmp_path: Path) -> None:
    cache = UpstreamDayCache(tmp_path / "d")
    path = tmp_path / "d" / "2026-12-20.json"
    path.parent.mkdir(parents=True)
    path.write_text("not json", encoding="utf-8")
    assert cache.get(date(2026, 12, 20)) is None
    path.write_text(json.dumps({"day": "2026-12-21", "fetched_at": "x", "items": []}), encoding="utf-8")
    assert cache.get(date(2026, 12, 20)) is None


# --- merged cache -----------------------------------------------------------


def _covered_dates(start: date, end: date) -> list[str]:
    return [
        (start + timedelta(days=offset)).isoformat()
        for offset in range((end - start).days + 1)
    ]


def _cache_data(**overrides: Any) -> MergedCacheData:
    start, end = date(2026, 11, 20), date(2026, 12, 24)
    values: dict[str, Any] = {
        "repo": "sgl-project/sglang",
        "labels": ("npu",),
        "covered_from": start,
        "covered_to": end,
        "covered_dates": {
            start + timedelta(days=offset) for offset in range((end - start).days + 1)
        },
        "items": [
            make_pr(1001, merged_at="2026-11-20T02:00:00Z", author="alice", title="[NPU] init"),
            make_pr(1002, merged_at="2026-11-30T17:00:00Z", author="bob", title="[NPU] kernel"),
        ],
        "updated_at": "2026-12-24T13:00:00Z",
    }
    values.update(overrides)
    return MergedCacheData(**values)


def test_merged_cache_round_trip_keeps_raw_items_and_coverage(tmp_path: Path) -> None:
    data = _cache_data()
    cache = MergedCache(tmp_path / "merged-cache.json")
    assert cache.write(data) is True
    raw_text = (tmp_path / "merged-cache.json").read_text(encoding="utf-8")
    # Compact internal artifact: no pretty-print newlines/spaces.
    assert "\n" not in raw_text
    payload = json.loads(raw_text)
    assert payload["version"] == MERGED_CACHE_VERSION == 1
    assert payload["complete"] is True
    assert payload["repo"] == "sgl-project/sglang"
    assert payload["labels"] == ["npu"]
    assert payload["covered_from"] == "2026-11-20"
    assert payload["covered_to"] == "2026-12-24"
    assert payload["covered_dates"] == _covered_dates(date(2026, 11, 20), date(2026, 12, 24))
    assert payload["updated_at"] == "2026-12-24T13:00:00Z"
    assert [item["number"] for item in payload["items"]] == [1001, 1002]
    # Raw Search items are stored as returned (title/user/pull_request kept).
    assert payload["items"][0]["title"] == "[NPU] init"
    assert payload["items"][0]["pull_request"]["merged_at"] == "2026-11-20T02:00:00Z"

    loaded = cache.load()
    assert loaded.reason == "ok"
    assert loaded.data is not None
    assert loaded.data.repo == data.repo
    assert loaded.data.labels == ("npu",)
    assert loaded.data.covered_from == date(2026, 11, 20)
    assert loaded.data.covered_to == date(2026, 12, 24)
    assert loaded.data.covered_dates == data.covered_dates
    assert loaded.data.items == data.items
    assert loaded.data.updated_at == "2026-12-24T13:00:00Z"
    assert DEFAULT_RECHECK_DAYS == 30


def _write_payload(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _valid_payload() -> dict[str, Any]:
    start, end = date(2026, 11, 20), date(2026, 12, 24)
    return {
        "version": MERGED_CACHE_VERSION,
        "complete": True,
        "repo": "sgl-project/sglang",
        "labels": ["npu"],
        "covered_from": start.isoformat(),
        "covered_to": end.isoformat(),
        "covered_dates": _covered_dates(start, end),
        "updated_at": "2026-12-24T13:00:00Z",
        "items": [
            make_pr(1001, merged_at="2026-11-20T02:00:00Z"),
            make_pr(1002, merged_at="2026-11-30T17:00:00Z"),
        ],
    }


def test_merged_cache_load_reports_missing_corrupt_version_and_incomplete(
    tmp_path: Path,
) -> None:
    cache = MergedCache(tmp_path / "merged-cache.json")
    assert cache.load() == search_module.MergedCacheLoad(None, "missing")

    # Corrupt JSON and wrong top-level shape.
    (tmp_path / "merged-cache.json").write_text("not json at all", encoding="utf-8")
    assert cache.load().reason == "corrupt"
    _write_payload(tmp_path / "merged-cache.json", [1, 2, 3])
    assert cache.load().reason == "corrupt"

    # Wrong version.
    payload = _valid_payload()
    payload["version"] = 99
    _write_payload(tmp_path / "merged-cache.json", payload)
    loaded = cache.load()
    assert loaded.data is None and loaded.reason == "version"

    # Incomplete marker.
    payload = _valid_payload()
    payload["complete"] = False
    _write_payload(tmp_path / "merged-cache.json", payload)
    assert cache.load().reason == "incomplete"

    # Missing a covered date between the endpoints.
    payload = _valid_payload()
    payload["covered_dates"] = payload["covered_dates"][:-1]
    _write_payload(tmp_path / "merged-cache.json", payload)
    assert cache.load().reason == "incomplete"

    # Endpoints reversed.
    payload = _valid_payload()
    payload["covered_from"], payload["covered_to"] = payload["covered_to"], payload["covered_from"]
    _write_payload(tmp_path / "merged-cache.json", payload)
    assert cache.load().reason == "incomplete"

    # Invalid date values / shape.
    for mutate in (
        lambda p: p.__setitem__("covered_from", "2026-13-99"),
        lambda p: p.__setitem__("labels", []),
        lambda p: p.__setitem__("repo", ""),
        lambda p: p.__setitem__("items", ["not-a-dict"]),
        lambda p: p.__setitem__("covered_dates", "nope"),
    ):
        payload = _valid_payload()
        mutate(payload)
        _write_payload(tmp_path / "merged-cache.json", payload)
        assert cache.load().reason == "corrupt", mutate

    # A valid payload loads again with reason "ok".
    _write_payload(tmp_path / "merged-cache.json", _valid_payload())
    assert cache.load().reason == "ok"


def test_merged_cache_write_failure_returns_false_without_raising(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = MergedCache(tmp_path / "merged-cache.json")

    def boom(path, data, *, compact=False):
        raise OSError("disk full")

    monkeypatch.setattr(search_module, "_write_json_atomic", boom)
    assert cache.write(_cache_data()) is False
    assert not (tmp_path / "merged-cache.json").exists()
    # A pre-existing cache is left untouched by a failed write.
    (tmp_path / "merged-cache.json").write_text('{"old": true}', encoding="utf-8")
    assert cache.write(_cache_data()) is False
    assert (tmp_path / "merged-cache.json").read_text(encoding="utf-8") == '{"old": true}'


def test_merged_cache_write_is_atomic_and_leaves_no_temp_files(tmp_path: Path) -> None:
    cache = MergedCache(tmp_path / "merged-cache.json")
    cache.write(_cache_data())
    assert [path.name for path in tmp_path.iterdir()] == ["merged-cache.json"]
    # A second write replaces the file in place.
    cache.write(_cache_data(updated_at="2026-12-24T14:00:00Z"))
    assert cache.load().data is not None
    assert cache.load().data.updated_at == "2026-12-24T14:00:00Z"
    assert [path.name for path in tmp_path.iterdir()] == ["merged-cache.json"]
