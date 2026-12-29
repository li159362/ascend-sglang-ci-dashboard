"""GitHub Search client and bucketed collectors for NPU PRs.

GitHub's Search API is the only practical way to enumerate PRs by label over a
long window, but it has two hard limits:

* **30 requests/minute** authenticated (HTTP 403/429 when exceeded). The client
  paces every request (default 2.1 s, i.e. ~28.6/min) and retries rate-limit,
  5xx and transient network failures with exponential backoff (5, 10, 20, 40,
  65 s), so a long collection of ~370 daily upstream searches stays under the
  limit; elapsed time and request/retry counts are tracked for reporting.
* **1000 results per query** (pages 1-10 at 100 per page). Every query first
  reads ``total_count``; a range above the cap is split in half before pages
  are fetched (merged buckets split by local date, open snapshots split by
  ``created:`` date), recursively down to a single day. A single day above the
  cap is reported as a failed bucket (``SearchCapExceeded``) and its dates are
  left uncovered — never silently truncated or zero-filled.

Pagination is strict for merged/upstream ranges: a query whose fetched items
are fewer than its ``total_count`` is retried and then fails the bucket instead
of returning a partial list. Open snapshots tolerate a moving count between
pages (PRs can close mid-collection); a failed page still fails the open
snapshot.

The same Search client also collects the upstream background line (NQ-11 A):
one ``repo:... is:pr is:merged merged:YYYY-MM-DD`` search per UTC day, returning
the merged PR items so :mod:`collector.npu_prs.aggregate` can re-bucket them by
``merged_at`` in Asia/Shanghai (the same day definition as the NPU series).
UTC day responses are cached under ``data/cache/npu-prs/upstream-days`` so an
interrupted year-long run can resume; historical days are kept **without
expiry** by default (``ttl_hours=None``; a numeric TTL is still supported for
tests/operations), while the two most recent days are never cached because
they are partial / still indexing and are refetched on every run.

:class:`MergedCache` stores the raw merged Search items plus their coverage
metadata (``data/cache/npu-prs/merged-cache.json``) so the service can run
incrementally: only the recheck window is fetched on a warm run and older raw
items are reused from the cache.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from collector.common.github import GitHubApiError
from collector.common.timeutil import SHANGHAI, UTC, local_date, parse_utc

SEARCH_PATH = "/search/issues"
DEFAULT_PAGE_SIZE = 100
DEFAULT_CAP = 1000
DEFAULT_MIN_INTERVAL = 2.1
DEFAULT_MAX_RETRIES = 5
DEFAULT_BACKOFF_BASE = 5.0
DEFAULT_MAX_BACKOFF = 65.0
# Historical upstream days never expire by default; pass a numeric ttl_hours to
# UpstreamDayCache for expiry (tests/operations). The two most recent days are
# never cached regardless (cache_skip_days in the collector).
DEFAULT_CACHE_TTL_HOURS: float | None = None
MERGED_CACHE_VERSION = 1
DEFAULT_RECHECK_DAYS = 30

_RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
_RATE_LIMIT_MARKERS = ("rate limit", "secondary rate", "abuse detection")


class SearchError(Exception):
    """Raised when a Search query cannot be completed after retries."""

    def __init__(
        self,
        message: str,
        *,
        query: str | None = None,
        status_code: int | None = None,
        attempts: int | None = None,
    ) -> None:
        super().__init__(message)
        self.query = query
        self.status_code = status_code
        self.attempts = attempts


class SearchCapExceeded(SearchError):
    """Raised when a query's ``total_count`` is above the GitHub 1000 cap."""

    def __init__(self, query: str, total_count: int, cap: int) -> None:
        super().__init__(
            f"query has {total_count} results, above the {cap} Search API cap: {query}",
            query=query,
        )
        self.total_count = total_count
        self.cap = cap


class SearchClient:
    """Paced, retrying GitHub Search client with bucketed pagination."""

    def __init__(
        self,
        get_json: Any,
        *,
        min_interval: float = DEFAULT_MIN_INTERVAL,
        max_retries: int = DEFAULT_MAX_RETRIES,
        page_size: int = DEFAULT_PAGE_SIZE,
        cap: int = DEFAULT_CAP,
        backoff_base: float = DEFAULT_BACKOFF_BASE,
        max_backoff: float = DEFAULT_MAX_BACKOFF,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if callable(get_json):
            self._get_json = get_json
            self._source: Any = get_json
        elif hasattr(get_json, "get_json") and callable(get_json.get_json):
            self._get_json = get_json.get_json
            self._source = get_json
        else:
            raise TypeError("SearchClient needs a callable or an object with get_json()")
        if min_interval < 0:
            raise ValueError("min_interval must be non-negative")
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        if page_size <= 0:
            raise ValueError("page_size must be positive")
        if cap <= 0 or cap > 1000:
            raise ValueError("cap must be between 1 and 1000 (GitHub Search limit)")
        self._min_interval = float(min_interval)
        self._max_retries = int(max_retries)
        self._page_size = int(page_size)
        self._cap = int(cap)
        self._backoff_base = float(backoff_base)
        self._max_backoff = float(max_backoff)
        self._sleep = sleep
        self._monotonic = monotonic
        self._last_request: float | None = None
        # Counters for reporting; never include credentials.
        self.requests = 0
        self.retries = 0
        self.sleep_seconds = 0.0

    @classmethod
    def from_client(cls, client: Any, **kwargs: Any) -> "SearchClient":
        """Wrap a GitHubClient-like object (or return an existing SearchClient)."""
        if isinstance(client, cls):
            return client
        return cls(client, **kwargs)

    @property
    def source_client(self) -> Any:
        """The client/callable wrapped by this SearchClient (role metadata)."""
        return self._source

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """Raw GET through the wrapped client (unpaced; role metadata fallback)."""
        return self._get_json(path, params)

    # --- low-level request -------------------------------------------------

    def _pace(self) -> None:
        if self._last_request is None:
            return
        wait = self._min_interval - (self._monotonic() - self._last_request)
        if wait > 0:
            self._sleep_for(wait)

    def _sleep_for(self, delay: float) -> None:
        if delay <= 0:
            return
        self.sleep_seconds += delay
        self._sleep(delay)

    def _call(
        self,
        query: str,
        *,
        page: int,
        per_page: int,
        sort: str,
        order: str,
    ) -> dict[str, Any]:
        """Run one Search request with pacing, retries and payload validation."""
        params = {
            "q": query,
            "per_page": per_page,
            "page": page,
            "sort": sort,
            "order": order,
        }
        attempt = 0
        while True:
            attempt += 1
            self._pace()
            self.requests += 1
            try:
                payload = self._get_json(SEARCH_PATH, params)
            except GitHubApiError as exc:
                if attempt <= self._max_retries and _is_retryable(exc):
                    self.retries += 1
                    self._sleep_for(self._backoff(attempt))
                    continue
                raise SearchError(
                    f"GitHub Search failed after {attempt} attempt(s): {exc}",
                    query=query,
                    status_code=exc.status_code,
                    attempts=attempt,
                ) from exc
            finally:
                self._last_request = self._monotonic()

            if not isinstance(payload, Mapping) or not isinstance(
                payload.get("items"), list
            ):
                raise SearchError(
                    "GitHub Search returned an unexpected payload "
                    "(missing items list)",
                    query=query,
                    attempts=attempt,
                )
            total = payload.get("total_count")
            if isinstance(total, bool) or not isinstance(total, int) or total < 0:
                raise SearchError(
                    "GitHub Search returned an unexpected payload "
                    "(missing total_count)",
                    query=query,
                    attempts=attempt,
                )
            if payload.get("incomplete_results") is True:
                # Search timed out server-side; the count and page are not
                # trustworthy, so retry the same page instead of accepting it.
                if attempt <= self._max_retries:
                    self.retries += 1
                    self._sleep_for(self._backoff(attempt))
                    continue
                raise SearchError(
                    "GitHub Search reported incomplete_results after "
                    f"{attempt} attempt(s)",
                    query=query,
                    attempts=attempt,
                )
            return dict(payload)

    def _backoff(self, retry_number: int) -> float:
        return min(
            self._max_backoff,
            self._backoff_base * (2 ** (retry_number - 1)),
        )

    # --- pagination --------------------------------------------------------

    def collect_query(
        self,
        query: str,
        *,
        cap: int | None = None,
        sort: str = "created",
        order: str = "desc",
        require_complete: bool = True,
    ) -> tuple[int, list[dict[str, Any]]]:
        """Fetch every page of ``query`` when its ``total_count`` fits the cap.

        Returns ``(total_count, items)``. Raises :class:`SearchCapExceeded` when
        ``total_count`` is above the cap (the caller must split the range) and
        :class:`SearchError` when pagination fails or comes up short.
        """
        limit = self._cap if cap is None else int(cap)
        first = self._call(
            query, page=1, per_page=self._page_size, sort=sort, order=order
        )
        total = first["total_count"]
        items: list[dict[str, Any]] = list(first["items"])
        if total > limit:
            raise SearchCapExceeded(query, total, limit)

        pages = max(1, math.ceil(total / self._page_size))
        page = 1
        while page < pages and (require_complete or len(items) < total):
            page += 1
            payload = self._call(
                query, page=page, per_page=self._page_size, sort=sort, order=order
            )
            page_items = list(payload["items"])
            if not page_items:
                break
            items.extend(page_items)

        if require_complete and len(items) < total:
            raise SearchError(
                f"GitHub Search returned {len(items)} of {total} results for: {query}",
                query=query,
            )
        return total, items


# --- query builders ---------------------------------------------------------


def merged_query(
    repo: str,
    labels: Sequence[str],
    utc_from: date,
    utc_to: date,
) -> str:
    """Build the merged-PR Search query for ``merged:utc_from..utc_to``."""
    label_terms = " ".join(f"label:{label}" for label in labels)
    parts = [f"repo:{repo}", "is:pr", "is:merged"]
    if label_terms:
        parts.append(label_terms)
    parts.append(f"merged:{utc_from.isoformat()}..{utc_to.isoformat()}")
    return " ".join(parts)


def upstream_day_query(repo: str, utc_day: date) -> str:
    """Build the unfiltered upstream merged-PR query for one UTC day."""
    return (
        f"repo:{repo} is:pr is:merged merged:{utc_day.isoformat()}"
    )


def open_query(
    repo: str,
    labels: Sequence[str],
    created_from: date | None = None,
    created_to: date | None = None,
) -> str:
    """Build the open-PR Search query, optionally restricted by ``created:``."""
    label_terms = " ".join(f"label:{label}" for label in labels)
    parts = [f"repo:{repo}", "is:pr", "is:open"]
    if label_terms:
        parts.append(label_terms)
    if created_from is not None and created_to is not None:
        parts.append(f"created:{created_from.isoformat()}..{created_to.isoformat()}")
    return " ".join(parts)


# --- bucket results ---------------------------------------------------------


@dataclass(frozen=True)
class BucketFailure:
    """One merged bucket that failed (or exceeded the cap at a single day)."""

    local_start: date
    local_end: date
    query: str
    reason: str
    kind: str = "failed"  # "failed" | "cap"


@dataclass
class MergedBucketResult:
    """Raw merged items plus which local dates are fully covered."""

    items: list[dict[str, Any]] = field(default_factory=list)
    covered_dates: set[date] = field(default_factory=set)
    failures: list[BucketFailure] = field(default_factory=list)
    buckets: list[dict[str, Any]] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.failures


@dataclass(frozen=True)
class OpenFailure:
    """One open-PR range that failed (or exceeded the cap at a single day)."""

    created_from: date | None
    created_to: date | None
    query: str
    reason: str
    kind: str = "failed"


@dataclass
class OpenResult:
    """Open snapshot items and whether the snapshot is complete."""

    items: list[dict[str, Any]] = field(default_factory=list)
    expected_total: int | None = None
    failures: list[OpenFailure] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.failures


@dataclass
class UpstreamDaysResult:
    """Upstream merged items keyed by UTC search day."""

    days: dict[date, list[dict[str, Any]]] = field(default_factory=dict)
    failures: list[dict[str, Any]] = field(default_factory=list)
    cache_hits: int = 0

    @property
    def failed_days(self) -> list[date]:
        return sorted(
            {failure["day"] for failure in self.failures if isinstance(failure.get("day"), date)}
        )


# --- merged bucket collection ----------------------------------------------


def month_ranges(start: date, end: date) -> list[tuple[date, date]]:
    """Split ``[start, end]`` into inclusive month buckets, clipped to the window."""
    if end < start:
        raise ValueError(f"end {end} is before start {start}")
    ranges: list[tuple[date, date]] = []
    cursor = start
    while cursor <= end:
        if cursor.month == 12:
            next_month = date(cursor.year + 1, 1, 1)
        else:
            next_month = date(cursor.year, cursor.month + 1, 1)
        month_end = next_month - timedelta(days=1)
        ranges.append((cursor, min(month_end, end)))
        cursor = next_month
    return ranges


def day_ranges(start: date, end: date) -> list[tuple[date, date]]:
    """Split ``[start, end]`` into inclusive single-day buckets."""
    if end < start:
        raise ValueError(f"end {end} is before start {start}")
    return [
        (start + timedelta(days=offset), start + timedelta(days=offset))
        for offset in range((end - start).days + 1)
    ]


def _split_range(local_start: date, local_end: date) -> list[tuple[date, date]]:
    span = (local_end - local_start).days + 1
    mid = local_start + timedelta(days=span // 2 - 1)
    return [(local_start, mid), (mid + timedelta(days=1), local_end)]


def collect_merged_buckets(
    client: SearchClient,
    *,
    repo: str,
    labels: Sequence[str],
    start: date,
    end: date,
    bucket: str = "month",
    timezone: str = "Asia/Shanghai",
    cap: int = DEFAULT_CAP,
    progress: Callable[[str], None] | None = None,
    max_depth: int = 8,
) -> MergedBucketResult:
    """Collect merged NPU PR items in split-on-cap buckets.

    Each bucket query spans one extra UTC day at the start
    (``merged:local_start-1..local_end``) because a local (Asia/Shanghai) day
    starts at 16:00 UTC the previous day; items are then filtered to local
    dates inside the bucket, so adjacent buckets overlap at most by that buffer
    and the service deduplicates by ``(repo, number)``. A bucket whose range
    exceeds the Search cap is split in half recursively before any page is
    fetched; a single day above the cap or any exhausted search becomes a
    :class:`BucketFailure` and none of its local dates are marked covered.
    """
    ranges = month_ranges(start, end) if bucket == "month" else day_ranges(start, end)
    result = MergedBucketResult()
    tz = _zone(timezone)

    def collect_range(local_start: date, local_end: date, depth: int) -> None:
        utc_from = local_start - timedelta(days=1)
        query = merged_query(repo, labels, utc_from, local_end)
        try:
            total, items = client.collect_query(query, cap=cap)
        except SearchCapExceeded as exc:
            if local_start < local_end and depth < max_depth:
                for child_start, child_end in _split_range(local_start, local_end):
                    collect_range(child_start, child_end, depth + 1)
                return
            result.failures.append(
                BucketFailure(
                    local_start=local_start,
                    local_end=local_end,
                    query=query,
                    reason=str(exc),
                    kind="cap",
                )
            )
            if progress is not None:
                progress(
                    f"merged bucket {local_start}..{local_end} over cap: {exc}"
                )
            return
        except SearchError as exc:
            result.failures.append(
                BucketFailure(
                    local_start=local_start,
                    local_end=local_end,
                    query=query,
                    reason=str(exc),
                    kind="failed",
                )
            )
            if progress is not None:
                progress(f"merged bucket {local_start}..{local_end} failed: {exc}")
            return

        kept: list[dict[str, Any]] = []
        for item in items:
            local_d = _item_local_date(item, tz)
            if local_d is not None and local_start <= local_d <= local_end:
                kept.append(item)
        result.items.extend(kept)
        result.covered_dates.update(
            local_start + timedelta(days=offset)
            for offset in range((local_end - local_start).days + 1)
        )
        result.buckets.append(
            {
                "local_start": local_start.isoformat(),
                "local_end": local_end.isoformat(),
                "utc_from": utc_from.isoformat(),
                "utc_to": local_end.isoformat(),
                "total_count": int(total),
                "fetched": len(kept),
                "status": "ok",
            }
        )
        if progress is not None:
            progress(
                f"merged bucket {local_start}..{local_end}: "
                f"{len(kept)} of {total} query results in range"
            )

    for range_start, range_end in ranges:
        collect_range(range_start, range_end, 0)
    return result


# --- open snapshot collection ----------------------------------------------


def collect_open_prs(
    client: SearchClient,
    *,
    repo: str,
    labels: Sequence[str],
    today: date,
    cap: int = DEFAULT_CAP,
    progress: Callable[[str], None] | None = None,
    max_depth: int = 8,
) -> OpenResult:
    """Collect current open PR items, splitting by ``created:`` on cap.

    The root query is the plain open snapshot. Only when its ``total_count``
    exceeds the Search cap does it split into ``created:`` date ranges; a
    single day above the cap or any failed page fails the snapshot (the service
    then publishes ``open.json`` with ``available: false`` and ``total: null``
    instead of a partial or fake-zero list).
    """
    result = OpenResult()
    root_query = open_query(repo, labels)
    try:
        total, items = client.collect_query(
            root_query, cap=cap, require_complete=False
        )
    except SearchCapExceeded as exc:
        result.expected_total = exc.total_count
    except SearchError as exc:
        result.failures.append(
            OpenFailure(
                created_from=None,
                created_to=None,
                query=root_query,
                reason=str(exc),
                kind="failed",
            )
        )
        if progress is not None:
            progress(f"open snapshot failed: {exc}")
        return result
    else:
        result.items.extend(items)
        result.expected_total = total
        if progress is not None:
            progress(f"open snapshot: {len(items)} items (total {total})")
        return result

    # Root exceeded the cap: partition open PRs by their UTC creation date.
    lo = date(2010, 1, 1)
    hi = today + timedelta(days=1)

    def collect_range(created_from: date, created_to: date, depth: int) -> None:
        query = open_query(repo, labels, created_from, created_to)
        try:
            total, items = client.collect_query(
                query, cap=cap, require_complete=False
            )
        except SearchCapExceeded as exc:
            if created_from < created_to and depth < max_depth:
                for child_from, child_to in _split_range(created_from, created_to):
                    collect_range(child_from, child_to, depth + 1)
                return
            result.failures.append(
                OpenFailure(
                    created_from=created_from,
                    created_to=created_to,
                    query=query,
                    reason=str(exc),
                    kind="cap",
                )
            )
            if progress is not None:
                progress(f"open range {created_from}..{created_to} over cap: {exc}")
            return
        except SearchError as exc:
            result.failures.append(
                OpenFailure(
                    created_from=created_from,
                    created_to=created_to,
                    query=query,
                    reason=str(exc),
                    kind="failed",
                )
            )
            if progress is not None:
                progress(f"open range {created_from}..{created_to} failed: {exc}")
            return
        result.items.extend(items)
        if progress is not None:
            progress(
                f"open range {created_from}..{created_to}: "
                f"{len(items)} items (total {total})"
            )

    for child_from, child_to in _split_range(lo, hi):
        collect_range(child_from, child_to, 1)
    return result


# --- upstream daily collection ---------------------------------------------


class UpstreamDayCache:
    """Per-UTC-day cache for upstream merged items (resumable and permanent).

    Historical UTC days are reused indefinitely by default
    (``ttl_hours=None``): the ~366 daily searches are paid once and later runs
    only refresh the two most recent days (which the collector never caches).
    Passing a numeric ``ttl_hours`` restores expiry for tests/operations.
    Corrupt/mismatched day files are ignored (cache miss); write failures are
    swallowed so a cache problem never fails collection.
    """

    def __init__(
        self,
        cache_dir: str | os.PathLike[str],
        *,
        ttl_hours: float | None = DEFAULT_CACHE_TTL_HOURS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if ttl_hours is not None and ttl_hours < 0:
            raise ValueError(f"ttl_hours must be non-negative or None; got {ttl_hours!r}")
        self._dir = Path(cache_dir)
        self._ttl_seconds = None if ttl_hours is None else float(ttl_hours) * 3600.0
        self._clock = clock

    def _path(self, day: date) -> Path:
        return self._dir / f"{day.isoformat()}.json"

    def get(self, day: date) -> list[dict[str, Any]] | None:
        path = self._path(day)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(raw, dict) or raw.get("day") != day.isoformat():
            return None
        fetched_at = raw.get("fetched_at")
        if not isinstance(fetched_at, str):
            return None
        try:
            age = self._clock() - parse_utc(fetched_at).timestamp()
        except ValueError:
            return None
        # A sub-second negative age comes from microsecond rounding when the
        # timestamp is serialized; treat it as fresh. With the default
        # ttl_hours=None historical days never expire; only an explicit TTL
        # can make a day stale.
        if self._ttl_seconds is not None and age > self._ttl_seconds:
            return None
        items = raw.get("items")
        if not isinstance(items, list):
            return None
        return [item for item in items if isinstance(item, dict)]

    def put(self, day: date, items: Iterable[Mapping[str, Any]]) -> None:
        compact = [_compact_upstream_item(item) for item in items]
        payload = {
            "day": day.isoformat(),
            "fetched_at": datetime.fromtimestamp(self._clock(), timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
            "items": [item for item in compact if item is not None],
        }
        try:
            _write_json_atomic(self._path(day), payload)
        except OSError:
            # A cache write failure must never fail collection.
            return


@dataclass
class MergedCacheData:
    """Raw merged Search items plus the coverage they fully cover."""

    repo: str
    labels: tuple[str, ...]
    covered_from: date
    covered_to: date
    covered_dates: set[date]
    items: list[dict[str, Any]]
    version: int = MERGED_CACHE_VERSION
    updated_at: str | None = None


@dataclass(frozen=True)
class MergedCacheLoad:
    """Result of reading ``merged-cache.json``: data (or None) plus a reason."""

    data: MergedCacheData | None
    reason: str  # "ok" | "missing" | "corrupt" | "version" | "incomplete"


class MergedCache:
    """File cache for incremental merged collection.

    Stores the raw merged Search items for every covered local date together
    with the coverage metadata (``repo``, ``labels``, ``covered_from``,
    ``covered_to``, ``covered_dates``, ``items``, ``version``, ``complete``).
    A cache is written only after a complete merged collection (no failed
    buckets and every requested local date covered), so a failed run never
    overwrites a good cache. :meth:`load` rejects missing, corrupt,
    wrong-version and incomplete caches with a stable reason; the service then
    falls back to a full backfill. Items are stored as returned by GitHub
    Search (normalization keeps only the fields it needs); the file is written
    compactly because it is an internal cache, not a published artifact.
    """

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)

    def load(self) -> MergedCacheLoad:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return MergedCacheLoad(None, "missing")
        except (OSError, ValueError):
            return MergedCacheLoad(None, "corrupt")
        if not isinstance(raw, dict):
            return MergedCacheLoad(None, "corrupt")
        if raw.get("version") != MERGED_CACHE_VERSION:
            return MergedCacheLoad(None, "version")
        if raw.get("complete") is not True:
            return MergedCacheLoad(None, "incomplete")
        repo = raw.get("repo")
        labels = raw.get("labels")
        if not isinstance(repo, str) or not repo.strip():
            return MergedCacheLoad(None, "corrupt")
        if (
            not isinstance(labels, list)
            or not labels
            or not all(isinstance(label, str) and label.strip() for label in labels)
        ):
            return MergedCacheLoad(None, "corrupt")
        try:
            covered_from = date.fromisoformat(str(raw.get("covered_from")))
            covered_to = date.fromisoformat(str(raw.get("covered_to")))
        except ValueError:
            return MergedCacheLoad(None, "corrupt")
        if covered_to < covered_from:
            return MergedCacheLoad(None, "incomplete")
        raw_dates = raw.get("covered_dates")
        items = raw.get("items")
        if not isinstance(raw_dates, list) or not isinstance(items, list):
            return MergedCacheLoad(None, "corrupt")
        try:
            covered_dates = {date.fromisoformat(str(day)) for day in raw_dates}
        except ValueError:
            return MergedCacheLoad(None, "corrupt")
        expected = {
            covered_from + timedelta(days=offset)
            for offset in range((covered_to - covered_from).days + 1)
        }
        if covered_dates != expected:
            # A cache that does not cover every day between its endpoints is
            # not usable for incremental reuse; let the service backfill.
            return MergedCacheLoad(None, "incomplete")
        if not all(isinstance(item, dict) for item in items):
            return MergedCacheLoad(None, "corrupt")
        updated_at = raw.get("updated_at")
        return MergedCacheLoad(
            MergedCacheData(
                repo=repo.strip(),
                labels=tuple(label.strip() for label in labels),
                covered_from=covered_from,
                covered_to=covered_to,
                covered_dates=covered_dates,
                items=[dict(item) for item in items],
                updated_at=updated_at if isinstance(updated_at, str) else None,
            ),
            "ok",
        )

    def write(self, data: MergedCacheData) -> bool:
        """Atomically persist ``data``; return False (never raise) on OSError."""
        payload = {
            "version": MERGED_CACHE_VERSION,
            "complete": True,
            "repo": data.repo,
            "labels": list(data.labels),
            "covered_from": data.covered_from.isoformat(),
            "covered_to": data.covered_to.isoformat(),
            "covered_dates": [day.isoformat() for day in sorted(data.covered_dates)],
            "updated_at": data.updated_at,
            "items": data.items,
        }
        try:
            _write_json_atomic(self.path, payload, compact=True)
        except OSError:
            return False
        return True


def collect_upstream_days(
    client: SearchClient,
    *,
    repo: str,
    search_days: Sequence[date],
    cache: UpstreamDayCache | None = None,
    cache_skip_days: Iterable[date] = (),
    cap: int = DEFAULT_CAP,
    progress: Callable[[str], None] | None = None,
) -> UpstreamDaysResult:
    """Collect unfiltered upstream merged PR items for each UTC search day.

    Each day is one ``merged:YYYY-MM-DD`` Search query (paginated when a day has
    more than 100 merged PRs). A failed or over-cap day is recorded in
    ``failures`` and omitted from ``days``; the aggregate then marks the local
    days that depend on it as gaps instead of zero-filling them. Days in
    ``cache_skip_days`` (the partial current days) are neither read from nor
    written to the cache.
    """
    skip = set(cache_skip_days)
    result = UpstreamDaysResult()
    total_days = len(search_days)
    for index, day in enumerate(search_days, start=1):
        can_cache = cache is not None and day not in skip
        if can_cache:
            cached = cache.get(day)  # type: ignore[union-attr]
            if cached is not None:
                result.days[day] = cached
                result.cache_hits += 1
                if progress is not None and (index % 25 == 0 or index == total_days):
                    progress(
                        f"upstream {index}/{total_days} {day}: "
                        f"{len(cached)} merged (cached)"
                    )
                continue
        query = upstream_day_query(repo, day)
        try:
            total, items = client.collect_query(query, cap=cap)
        except SearchCapExceeded as exc:
            result.failures.append(
                {
                    "day": day,
                    "query": query,
                    "reason": str(exc),
                    "kind": "cap",
                }
            )
            if progress is not None:
                progress(f"upstream {index}/{total_days} {day} over cap: {exc}")
            continue
        except SearchError as exc:
            result.failures.append(
                {
                    "day": day,
                    "query": query,
                    "reason": str(exc),
                    "kind": "failed",
                }
            )
            if progress is not None:
                progress(f"upstream {index}/{total_days} {day} failed: {exc}")
            continue
        result.days[day] = items
        if can_cache:
            cache.put(day, items)  # type: ignore[union-attr]
        if progress is not None and (index % 25 == 0 or index == total_days):
            progress(
                f"upstream {index}/{total_days} {day}: {len(items)} merged "
                f"(total {total})"
            )
    return result


# --- helpers ----------------------------------------------------------------


def _compact_upstream_item(item: Mapping[str, Any]) -> dict[str, Any] | None:
    """Keep only the merge identity/timestamp for the upstream day cache."""
    number = item.get("number")
    merged = None
    pull_request = item.get("pull_request")
    if isinstance(pull_request, Mapping):
        merged = pull_request.get("merged_at")
    if merged is None:
        merged = item.get("merged_at")
    if not isinstance(merged, str):
        return None
    compact: dict[str, Any] = {"pull_request": {"merged_at": merged}}
    if isinstance(number, int) and not isinstance(number, bool):
        compact["number"] = number
    html_url = item.get("html_url")
    if isinstance(html_url, str):
        compact["html_url"] = html_url
    return compact


def _write_json_atomic(path: Path, data: Any, *, compact: bool = False) -> None:
    if compact:
        payload = json.dumps(
            data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )
    else:
        payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
        os.chmod(temp_name, 0o644)
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _zone(timezone: str) -> ZoneInfo:
    return SHANGHAI if timezone == "Asia/Shanghai" else ZoneInfo(timezone)


def _item_local_date(item: Mapping[str, Any], tz: ZoneInfo) -> date | None:
    pull_request = item.get("pull_request")
    raw = pull_request.get("merged_at") if isinstance(pull_request, Mapping) else None
    if raw is None:
        raw = item.get("merged_at")
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return local_date(parse_utc(raw.strip()), tz)
    except ValueError:
        return None


def _is_retryable(exc: GitHubApiError) -> bool:
    status = exc.status_code
    if status is None:
        return True  # exhausted transient network error from the transport
    if status in _RETRYABLE_STATUSES:
        return True
    if status == 403:
        text = str(exc).lower()
        return any(marker in text for marker in _RATE_LIMIT_MARKERS)
    return False


__all__ = [
    "BucketFailure",
    "DEFAULT_BACKOFF_BASE",
    "DEFAULT_CAP",
    "DEFAULT_CACHE_TTL_HOURS",
    "DEFAULT_MAX_BACKOFF",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_MIN_INTERVAL",
    "DEFAULT_RECHECK_DAYS",
    "MERGED_CACHE_VERSION",
    "MergedBucketResult",
    "MergedCache",
    "MergedCacheData",
    "MergedCacheLoad",
    "OpenFailure",
    "OpenResult",
    "SEARCH_PATH",
    "SearchCapExceeded",
    "SearchClient",
    "SearchError",
    "UpstreamDayCache",
    "UpstreamDaysResult",
    "collect_merged_buckets",
    "collect_open_prs",
    "collect_upstream_days",
    "day_ranges",
    "merged_query",
    "month_ranges",
    "open_query",
    "upstream_day_query",
]
