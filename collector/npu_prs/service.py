"""NPU PRs collection service: search, filter, aggregate, and export.

:func:`collect_npu_prs` is the single entry point wired by the CLI::

    collect_npu_prs(client, config, site_dir, data_dir, now, history_days=None)

``client`` may be a :class:`~collector.npu_prs.search.SearchClient`, any
GitHub client exposing ``get_json(path, params)`` (for example
``collector.common.github.GitHubClient``), a bare ``get_json`` callable, or
``None`` to build a client from the local GitHub token
(``collector.common.github.resolve_token``). The token is never logged or
stored. ``config`` may be an :class:`~collector.npu_prs.config.NpuPrsConfig`, a
path to ``config/npu_prs.yml``, or an in-memory mapping.

The collection run:

1. Resolves the inclusive Asia/Shanghai window ``end = now's local date``,
   ``start = end - (history_days - 1)`` (``history_days`` overrides
   ``config.history_days``; default 365).
2. Collects merged NPU PRs in monthly (or daily) buckets; a bucket above the
   GitHub Search 1000-result cap is split before fetching, and a failed bucket
   becomes a warning plus uncovered dates (never a zero-filled day). Items are
   re-checked locally (repo, ``label:npu``, non-null ``merged_at``, local date
   in window), deduplicated by ``(repo, number)`` and sorted newest-first.
3. Collects the current open snapshot (open + draft + bot, ``label:npu``;
   closed-unmerged excluded). If any page or range fails, ``open.json`` is
   written with ``available: false``, ``stats.total: null`` and a warning
   instead of a partial or fake-zero count.
4. Collects the upstream background line when enabled: one Search per UTC day
   for ``merged:YYYY-MM-DD`` (all merged PRs, no label filter), cached under
   ``<data_dir>/cache/npu-prs/upstream-days`` (12 h TTL; the two most recent
   days are never cached), re-bucketed by ``merged_at`` into Asia/Shanghai
   days. A failed day is a warning and its dependent local dates are gaps.
5. Builds and atomically writes ``merged-trend.json``, ``open.json`` and
   ``upstream.json`` under ``<site_dir>/api/npu-prs/`` and returns a summary
   dict (counts, coverage, warnings, elapsed time, Search request/retry counts
   and cache hits) for the CLI/log/report.

Failure policy: bucket/day failures and an unavailable open snapshot are
recorded as warnings on the affected file and set ``degraded=true`` there;
they leave the remaining data intact, with missing dates omitted from
``by_day`` and listed in ``coverage.gap_dates``. A whole-run failure to even
write files propagates as an exception. Pending rules (sections, repository
scope, ``run-ci-npu-extra``) are not warnings and never set ``degraded``.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from collector.common.timeutil import UTC, parse_utc

from . import export
from .aggregate import (
    aggregate_merged,
    aggregate_open,
    aggregate_upstream,
    upstream_search_days,
)
from .config import NpuPrsConfig, load_config, parse_config
from .filters import (
    dedupe_prs,
    merge_window,
    normalize_merged_pr,
    normalize_open_pr,
    sort_merged_prs,
    sort_open_prs,
)
from .search import (
    DEFAULT_CACHE_TTL_HOURS,
    SearchClient,
    UpstreamDayCache,
    collect_merged_buckets,
    collect_open_prs,
    collect_upstream_days,
)

DEFAULT_GITHUB_TIMEOUT = 60.0

_EMPTY_OPEN_STATS: dict[str, Any] = {
    "total": None,
    "by_author": [],
    "by_section": [],
    "by_repo": {},
}


def collect_npu_prs(
    client: Any,
    config: NpuPrsConfig | Mapping[str, Any] | str | Path,
    site_dir: str | Path,
    data_dir: str | Path | None,
    now: datetime | str,
    history_days: int | None = None,
    *,
    progress: Callable[[str], None] | None = None,
    include_upstream: bool | None = None,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Run one NPU PR collection and publish the three JSON files.

    See the module docstring for parameters and failure policy. ``progress``
    receives short human-readable lines (bucket / day progress and failures);
    the CLI may pass ``print`` or a logger. ``include_upstream`` overrides
    ``config.upstream.enabled`` (useful for a fast merged/open-only run);
    ``use_cache=False`` disables the upstream day cache.

    Returns a JSON-serializable summary dict with the window, merged/open/
    upstream counts, merged and upstream coverage, combined warnings, written
    file paths, elapsed seconds and Search request/retry/cache statistics.
    """
    started = time.monotonic()
    cfg = _coerce_config(config)
    now_utc = _coerce_now(now)
    days = _coerce_history_days(history_days, cfg)
    site_path = Path(site_dir)
    data_path = Path(data_dir) if data_dir is not None else None
    tz_name = cfg.timezone

    start, end = merge_window(now_utc, days, tz_name)
    repo_config = cfg.main_repo
    repo = repo_config.repo
    generated_at = _iso_z(now_utc)
    search = _coerce_search_client(client)

    merged_warnings: list[dict[str, str]] = []
    open_warnings: list[dict[str, str]] = []
    upstream_warnings: list[dict[str, str]] = []

    # --- merged NPU PRs ----------------------------------------------------
    if progress is not None:
        progress(
            f"[npu-prs] collecting merged label:{','.join(cfg.inclusion.labels)} "
            f"for {repo} {start}..{end} ({days} days, Asia/Shanghai)"
        )
    merged_result = collect_merged_buckets(
        search,
        repo=repo,
        labels=cfg.inclusion.labels,
        start=start,
        end=end,
        bucket=cfg.bucket,
        timezone=tz_name,
        progress=progress,
    )
    for failure in merged_result.failures:
        code = (
            export.WARN_MERGED_BUCKET_CAP
            if failure.kind == "cap"
            else export.WARN_MERGED_BUCKET_FAILED
        )
        merged_warnings.append(
            export.warning(
                code,
                _short(
                    f"merged PRs for {failure.local_start}..{failure.local_end} "
                    f"not collected: {failure.reason}"
                ),
                "merged-trend",
                generated_at,
            )
        )
    covered_dates = {
        day for day in merged_result.covered_dates if start <= day <= end
    }
    merged_prs = sort_merged_prs(
        dedupe_prs(
            pr
            for pr in (
                normalize_merged_pr(
                    item,
                    repo=repo,
                    inclusion=cfg.inclusion,
                    timezone=tz_name,
                    start=start,
                    end=end,
                )
                for item in merged_result.items
            )
            if pr is not None
        )
    )
    merged_stats = aggregate_merged(
        merged_prs,
        start=start,
        end=end,
        covered_dates=covered_dates,
        uncategorized_id=cfg.sections.uncategorized_id,
        uncategorized_label=cfg.sections.uncategorized_label,
        timezone=tz_name,
    )
    search_coverage = {
        "bucket": cfg.bucket,
        "buckets": list(merged_result.buckets),
        "failed_buckets": [
            {
                "local_start": failure.local_start.isoformat(),
                "local_end": failure.local_end.isoformat(),
                "query": failure.query,
                "reason": failure.reason,
                "kind": failure.kind,
            }
            for failure in merged_result.failures
        ],
    }
    merged_doc = export.merged_trend_document(
        generated_at=generated_at,
        config=cfg,
        days=days,
        start=start,
        end=end,
        covered_dates=covered_dates,
        prs=merged_prs,
        stats=merged_stats,
        search_coverage=search_coverage,
        warnings=merged_warnings,
    )

    # --- open snapshot -----------------------------------------------------
    if progress is not None:
        progress(f"[npu-prs] collecting open snapshot for {repo}")
    open_result = collect_open_prs(
        search,
        repo=repo,
        labels=cfg.inclusion.labels,
        today=end,
        progress=progress,
    )
    for failure in open_result.failures:
        code = (
            export.WARN_OPEN_CAP
            if failure.kind == "cap"
            else export.WARN_OPEN_FETCH_FAILED
        )
        if failure.created_from is None or failure.created_to is None:
            scope = "open PR snapshot"
        else:
            scope = (
                f"open PRs created {failure.created_from}..{failure.created_to}"
            )
        open_warnings.append(
            export.warning(
                code,
                _short(f"{scope} not collected: {failure.reason}"),
                "open",
                generated_at,
            )
        )
    open_available = open_result.complete
    open_prs: list[dict[str, Any]] = []
    if open_available:
        open_prs = sort_open_prs(
            dedupe_prs(
                pr
                for pr in (
                    normalize_open_pr(
                        item, repo=repo, inclusion=cfg.inclusion
                    )
                    for item in open_result.items
                )
                if pr is not None
            )
        )
        open_stats = aggregate_open(
            open_prs,
            uncategorized_id=cfg.sections.uncategorized_id,
            uncategorized_label=cfg.sections.uncategorized_label,
        )
    else:
        open_stats = {
            **_EMPTY_OPEN_STATS,
            "by_author": [],
            "by_section": [],
            "by_repo": {},
        }
    open_coverage = {
        "complete": open_available,
        "expected_total": open_result.expected_total,
        "fetched_total": len(open_result.items),
        "normalized_total": len(open_prs),
    }
    open_doc = export.open_document(
        generated_at=generated_at,
        config=cfg,
        prs=open_prs,
        stats=open_stats,
        available=open_available,
        coverage=open_coverage,
        warnings=open_warnings,
    )

    # --- upstream background line -----------------------------------------
    upstream_enabled = (
        bool(cfg.upstream.enabled)
        if include_upstream is None
        else bool(include_upstream)
    )
    upstream_doc: dict[str, Any] | None = None
    upstream_coverage: dict[str, Any] | None = None
    upstream_total: int | None = None
    cache_hits = 0
    if upstream_enabled:
        search_days = upstream_search_days(start, end)
        cache = None
        if data_path is not None and use_cache:
            cache = UpstreamDayCache(
                data_path / "cache" / "npu-prs" / "upstream-days",
                ttl_hours=DEFAULT_CACHE_TTL_HOURS,
            )
        if progress is not None:
            progress(
                f"[npu-prs] collecting upstream merged PRs for {cfg.upstream.repo}: "
                f"{len(search_days)} UTC days {search_days[0]}..{search_days[-1]}"
            )
        # The current local day spans two UTC days; both may still be partial
        # or indexing, so neither is cached.
        cache_skip = {end - timedelta(days=1), end}
        upstream_result = collect_upstream_days(
            search,
            repo=cfg.upstream.repo,
            search_days=search_days,
            cache=cache,
            cache_skip_days=cache_skip,
            progress=progress,
        )
        cache_hits = upstream_result.cache_hits
        for failure in upstream_result.failures:
            day = failure["day"]
            code = (
                export.WARN_UPSTREAM_DAY_CAP
                if failure["kind"] == "cap"
                else export.WARN_UPSTREAM_DAY_FAILED
            )
            upstream_warnings.append(
                export.warning(
                    code,
                    _short(
                        f"upstream merged PRs for UTC day {day} not collected: "
                        f"{failure['reason']}"
                    ),
                    "upstream",
                    generated_at,
                )
            )
        upstream_agg = aggregate_upstream(
            upstream_result.days,
            search_days=search_days,
            covered_search_days=set(upstream_result.days.keys()),
            start=start,
            end=end,
            timezone=tz_name,
        )
        upstream_coverage = upstream_agg["coverage"]
        upstream_total = sum(upstream_agg["by_day"].values())
        upstream_doc = export.upstream_document(
            generated_at=generated_at,
            config=cfg,
            repo=cfg.upstream.repo,
            days=days,
            start=start,
            end=end,
            by_day=upstream_agg["by_day"],
            by_day_utc=upstream_agg["by_day_utc"],
            covered_from_date=upstream_agg["covered_from"],
            coverage=upstream_agg["coverage"],
            search_coverage=upstream_agg["search_coverage"],
            warnings=upstream_warnings,
        )

    # --- export ------------------------------------------------------------
    written = export.write_npu_prs_files(
        site_path,
        merged=merged_doc,
        open_doc=open_doc,
        upstream=upstream_doc,
    )

    all_warnings = [*merged_warnings, *open_warnings, *upstream_warnings]
    elapsed = time.monotonic() - started
    summary: dict[str, Any] = {
        "repo": repo,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days": days,
        "merged_total": merged_stats["total"],
        "merged_contributors": merged_stats["contributors"],
        "covered_from": merged_doc["covered_from"],
        "coverage": merged_doc["coverage"],
        "open_available": open_available,
        "open_total": open_stats["total"],
        "upstream_enabled": upstream_enabled,
        "upstream_total": upstream_total,
        "upstream_coverage": upstream_coverage,
        "degraded": bool(all_warnings),
        "warnings": all_warnings,
        "files": [str(path) for path in written],
        "elapsed_seconds": round(elapsed, 2),
        "search": {
            "requests": search.requests,
            "retries": search.retries,
            "sleep_seconds": round(search.sleep_seconds, 1),
            "cache_hits": cache_hits,
        },
    }
    if progress is not None:
        progress(
            f"[npu-prs] done in {elapsed:.1f}s: merged={summary['merged_total']} "
            f"open={summary['open_total']} upstream={upstream_total} "
            f"degraded={summary['degraded']} "
            f"requests={search.requests} retries={search.retries} "
            f"cache_hits={cache_hits}"
        )
    return summary


# --- input coercion ---------------------------------------------------------


def _coerce_config(config: Any) -> NpuPrsConfig:
    if isinstance(config, NpuPrsConfig):
        return config
    if isinstance(config, (str, Path)):
        return load_config(config)
    if isinstance(config, Mapping):
        return parse_config(config)
    raise TypeError(
        "config must be a NpuPrsConfig, a path to npu_prs.yml, or a mapping; "
        f"got {type(config).__name__}"
    )


def _coerce_now(now: Any) -> datetime:
    if isinstance(now, str):
        try:
            now = parse_utc(now)
        except ValueError as exc:
            raise ValueError(f"now must be an ISO 8601 timestamp or datetime: {now!r}") from exc
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    return now.astimezone(UTC)


def _coerce_history_days(history_days: Any, cfg: NpuPrsConfig) -> int:
    if history_days is None:
        return cfg.history_days
    if isinstance(history_days, bool) or not isinstance(history_days, int) or history_days <= 0:
        raise ValueError(
            f"history_days must be a positive integer; got {history_days!r}"
        )
    return history_days


def _coerce_search_client(client: Any) -> SearchClient:
    if isinstance(client, SearchClient):
        return client
    if client is None:
        from collector.common.github import GitHubClient, resolve_token

        token = resolve_token()
        github = GitHubClient(token, timeout=DEFAULT_GITHUB_TIMEOUT, max_retries=0)
        return SearchClient(github)
    return SearchClient.from_client(client)


def _iso_z(value: datetime) -> str:
    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _short(text: str, limit: int = 400) -> str:
    """Trim long error strings so warnings stay readable (never includes a token)."""
    cleaned = " ".join(str(text).split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1] + "…"


__all__ = ["collect_npu_prs"]
