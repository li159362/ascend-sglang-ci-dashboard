"""Aggregations for NPU PRs: merged/open stats, coverage, and upstream.

Coverage policy (``docs/design/02-data-contracts.md`` §5.2 and §8.2):

* A merged bucket that failed (or hit the Search 1000-result cap even after
  splitting to a single local day) contributes **no** dates to
  ``covered_dates``. ``by_day`` has a key for every covered local date (a
  covered day without a PR is an explicit ``0``) and **no key** for uncovered
  dates; uncovered days are never zero-filled. ``coverage`` lists them in
  ``gap_dates`` and sets ``complete = false``. ``covered_from`` is the first
  covered local date.
* The upstream background line is collected as one GitHub Search per UTC day
  (``merged:YYYY-MM-DD``) and re-bucketed with each PR's actual ``merged_at``
  into the same Asia/Shanghai calendar days as the NPU series, so both series
  share the "merged date in timezone" definition. A local day is covered only
  when both UTC search days it spans succeeded (local day ``D`` covers UTC
  ``[D-1 16:00, D 16:00)``), and only covered local dates appear in
  ``by_day``. ``by_day_utc`` keeps the per-search-day totals for auditing
  against the raw GitHub Search counts.
* Authors and repositories are counted from the merged list in the window or
  the open snapshot; each PR is counted once (lists are deduplicated before
  aggregation).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from collector.common.timeutil import SHANGHAI, local_date, parse_utc

from .filters import (
    item_merged_at,
    merge_window,
    window_local_dates,
)


def coverage_block(
    start: date, end: date, covered_dates: Iterable[date]
) -> dict[str, Any]:
    """Return the contract coverage block for the inclusive window."""
    window = window_local_dates(start, end)
    covered = {day for day in covered_dates if start <= day <= end}
    gap_dates = [day for day in window if day not in covered]
    return {
        "complete": not gap_dates,
        "gap_dates": [day.isoformat() for day in gap_dates],
        "covered_days": len(window) - len(gap_dates),
        "total_days": len(window),
    }


def covered_from(start: date, end: date, covered_dates: Iterable[date]) -> str | None:
    """Return the first covered local date in the window (ISO), or ``None``."""
    covered = sorted(day for day in covered_dates if start <= day <= end)
    if not covered:
        return None
    return covered[0].isoformat()


def aggregate_merged(
    prs: Sequence[Mapping[str, Any]],
    *,
    start: date,
    end: date,
    covered_dates: Iterable[date],
    uncategorized_id: str = "uncategorized",
    uncategorized_label: str = "Uncategorized",
    timezone: str = "Asia/Shanghai",
) -> dict[str, Any]:
    """Build ``merged-trend.json`` ``stats`` from normalized merged PRs.

    ``by_day`` contains every covered local date in ascending order (0 for a
    covered day without merges) and never contains an uncovered date. PRs are
    expected to be deduplicated and already filtered to ``[start, end]``; a PR
    whose local merged date is somehow uncovered is left out of ``by_day`` but
    still counted in ``total``/authors so no included PR disappears silently.
    ``by_section`` is a single ``Uncategorized`` bucket while rules are pending.
    """
    covered = {day for day in covered_dates if start <= day <= end}
    window = window_local_dates(start, end)
    tz = _zone(timezone)

    by_day_counts: Counter[date] = Counter()
    for pr in prs:
        merged_date = _pr_local_date(pr, tz)
        if merged_date is not None and merged_date in covered:
            by_day_counts[merged_date] += 1

    by_day = {
        day.isoformat(): int(by_day_counts.get(day, 0))
        for day in window
        if day in covered
    }
    authors = _author_counts(prs)
    repos = Counter(str(pr.get("repo", "")) for pr in prs)
    return {
        "by_day": by_day,
        "by_author": authors,
        "by_section": [
            {
                "id": uncategorized_id,
                "label": uncategorized_label,
                "count": len(prs),
            }
        ],
        "by_repo": {repo: int(count) for repo, count in sorted(repos.items())},
        "total": len(prs),
        "contributors": len(authors),
        "covered_days": len(covered),
    }


def aggregate_open(
    prs: Sequence[Mapping[str, Any]],
    *,
    uncategorized_id: str = "uncategorized",
    uncategorized_label: str = "Uncategorized",
) -> dict[str, Any]:
    """Build ``open.json`` ``stats`` from normalized open PRs."""
    authors = _author_counts(prs)
    repos = Counter(str(pr.get("repo", "")) for pr in prs)
    return {
        "total": len(prs),
        "by_author": authors,
        "by_section": [
            {
                "id": uncategorized_id,
                "label": uncategorized_label,
                "count": len(prs),
            }
        ],
        "by_repo": {repo: int(count) for repo, count in sorted(repos.items())},
    }


def aggregate_upstream(
    days_items: Mapping[date, Sequence[Mapping[str, Any]]],
    *,
    search_days: Sequence[date],
    covered_search_days: Iterable[date],
    start: date,
    end: date,
    timezone: str = "Asia/Shanghai",
) -> dict[str, Any]:
    """Re-bucket upstream daily Search items into local days and coverage.

    ``days_items`` maps each successfully fetched UTC search day to its merged
    PR items. A **local** date ``D`` is covered only when both UTC days it spans
    (``D - 1`` and ``D``) are in ``covered_search_days``; uncovered local dates
    are omitted from ``by_day`` and listed in ``coverage.gap_dates``. Similarly
    ``by_day_utc`` contains only covered UTC search days in ``[start, end]``
    (these keys match raw ``merged:YYYY-MM-DD`` GitHub counts, except that the
    current day is partial). ``covered_from`` is the first covered local date.
    """
    tz = _zone(timezone)
    search_day_set = set(search_days)
    covered_utc = {day for day in covered_search_days if day in search_day_set}
    window = window_local_dates(start, end)
    covered_local = {
        day
        for day in window
        if (day - timedelta(days=1)) in covered_utc and day in covered_utc
    }

    local_counts: Counter[date] = Counter()
    utc_counts: Counter[date] = Counter()
    seen: set[Any] = set()
    for utc_day in sorted(covered_utc):
        for item in days_items.get(utc_day, ()):
            merged = item_merged_at(item)
            if merged is None:
                continue
            key = _item_key(item)
            if key is not None:
                if key in seen:
                    continue
                seen.add(key)
            utc_date = merged.date()
            local_d = local_date(merged, tz)
            if utc_date in covered_utc and start <= utc_date <= end:
                utc_counts[utc_date] += 1
            if local_d in covered_local:
                local_counts[local_d] += 1

    by_day = {
        day.isoformat(): int(local_counts.get(day, 0))
        for day in window
        if day in covered_local
    }
    by_day_utc = {
        day.isoformat(): int(utc_counts.get(day, 0))
        for day in window
        if day in covered_utc
    }
    search_coverage = {
        "from": search_days[0].isoformat() if search_days else None,
        "to": search_days[-1].isoformat() if search_days else None,
        "covered_days": len(covered_utc),
        "total_days": len(search_days),
        "failed_days": [
            day.isoformat() for day in search_days if day not in covered_utc
        ],
    }
    return {
        "by_day": by_day,
        "by_day_utc": by_day_utc,
        "covered_from": covered_from(start, end, covered_local),
        "coverage": coverage_block(start, end, covered_local),
        "search_coverage": search_coverage,
    }


def upstream_search_days(start: date, end: date) -> list[date]:
    """Return the UTC search days needed for local window ``[start, end]``.

    A local (Asia/Shanghai) day ``D`` spans UTC ``[D-1 16:00, D 16:00)``, so
    covering local days ``start..end`` needs UTC search days ``start-1..end``
    inclusive.
    """
    return window_local_dates(start - timedelta(days=1), end)


def _pr_local_date(pr: Mapping[str, Any], tz: Any) -> date | None:
    raw = pr.get("merged_at")
    if not isinstance(raw, str):
        return None
    try:
        return local_date(parse_utc(raw), tz)
    except ValueError:
        return None


def _author_counts(prs: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    for pr in prs:
        author = pr.get("author")
        login = author.strip() if isinstance(author, str) and author.strip() else "ghost"
        counts[login] += 1
    return [
        {"login": login, "count": int(count)}
        for login, count in sorted(
            counts.items(), key=lambda entry: (-entry[1], entry[0].casefold(), entry[0])
        )
    ]


def _item_key(item: Mapping[str, Any]) -> Any:
    number = item.get("number")
    if isinstance(number, int) and not isinstance(number, bool):
        return number
    html_url = item.get("html_url")
    if isinstance(html_url, str) and html_url:
        return html_url
    return None


def _zone(timezone: str) -> Any:
    return SHANGHAI if timezone == "Asia/Shanghai" else ZoneInfo(timezone)


# Re-exported for callers that build summaries without importing filters.
__all__ = [
    "aggregate_merged",
    "aggregate_open",
    "aggregate_upstream",
    "coverage_block",
    "covered_from",
    "merge_window",
    "upstream_search_days",
]
