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
2. Collects merged NPU PRs incrementally. Raw Search items plus coverage are
   cached at ``<data_dir>/cache/npu-prs/merged-cache.json`` after every
   complete merged collection. A cold/missing/corrupt/incomplete cache, a
   wider requested window than the cache covers, or changed repo/labels does
   a full backfill of ``[start, end]`` in monthly (or daily) buckets. A usable
   cache (complete, ``covered_from <= start``, ``covered_to <= end``) reuses
   cached raw items outside the recheck window and fetches only the last
   ``recheck_days`` (default 30) ending at the cached ``covered_to`` plus any
   newer days through ``end``; new raw items override cached ones for the same
   PR, so new merges and label changes in the recheck window are picked up.
   All raw items are normalized with the current config, filtered to
   ``[start, end]`` and deduplicated by ``(repo, number)``; cached items
   outside the window and items in failed recheck ranges are dropped. The
   cache is rewritten only when the merged collection is complete (no failed
   buckets and every requested day covered); failures leave any existing cache
   bytes untouched and remain warnings/gaps. ``use_cache=False`` disables both
   the merged cache and the upstream day cache. In every bucket a range above
   the GitHub Search 1000-result cap is split before fetching (a single day
   over cap is a failure), a failed bucket becomes a warning plus uncovered
   dates (never a zero-filled day), and items are re-checked locally (repo,
   ``label:npu``, non-null ``merged_at``, local date in window).
3. Collects the current open snapshot (open + draft + bot, ``label:npu``;
   closed-unmerged excluded). If any page or range fails, ``open.json`` is
   written with ``available: false``, ``stats.total: null`` and a warning
   instead of a partial or fake-zero count.
4. Collects the upstream background line when enabled: one Search per UTC day
   for ``merged:YYYY-MM-DD`` (all merged PRs, no label filter), cached under
   ``<data_dir>/cache/npu-prs/upstream-days``. Historical UTC days are reused
   without expiry by default (``ttl_hours=None``); the two most recent days
   are never cached and are refetched every run (partial / still indexing),
   and a failed day is retried on the next run. Items are re-bucketed by
   ``merged_at`` into Asia/Shanghai days; a failed day is a warning and its
   dependent local dates are gaps.
5. Builds and atomically writes ``merged-trend.json``, ``open.json`` and
   ``upstream.json`` under ``<site_dir>/api/npu-prs/`` and returns a summary
   dict (counts, coverage, warnings, elapsed time, Search request/retry
   counts, ``merged_cache`` mode/fetched buckets, and upstream cache hits) for
   the CLI/log/report.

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

from zoneinfo import ZoneInfo

from collector.common.timeutil import SHANGHAI, UTC, local_date, parse_utc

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
    item_merged_at,
    merge_window,
    normalize_merged_pr,
    normalize_open_pr,
    sort_merged_prs,
    sort_open_prs,
    window_local_dates,
)
from .roles import RolesCache, collect_pr_roles, resolve_roles_transport
from .search import (
    MergedCache,
    MergedCacheData,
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
    recheck_days: int | None = None,
    roles_client: Any | None = None,
) -> dict[str, Any]:
    """Run one NPU PR collection and publish the three JSON files.

    See the module docstring for parameters and failure policy. ``progress``
    receives short human-readable lines (bucket / day progress and failures);
    the CLI may pass ``print`` or a logger. ``include_upstream`` overrides
    ``config.upstream.enabled`` (useful for a fast merged/open-only run).
    ``use_cache=False`` disables the merged cache, the upstream day cache and
    the PR-role cache (no reads, no writes, full fetch). ``recheck_days``
    overrides ``config.recheck_days`` (default 30) for incremental runs.
    ``roles_client`` optionally injects a PR-role transport (tests); by default
    the existing GitHub token is used with batched GraphQL reads, falling back
    to REST when only a generic injected client is available.

    The default is incremental after the first run: a complete merged cache
    lets later runs fetch only the recheck window, while historical upstream
    days hit the permanent day cache (only the two most recent days are
    refetched). Returns a JSON-serializable summary dict with the window,
    merged/open/upstream counts, merged and upstream coverage, combined
    warnings, written file paths, elapsed seconds, ``merged_cache`` (mode
    full/incremental/disabled, cache hit/written, recheck window, reused and
    rechecked item counts, fetched buckets) and Search request/retry/cache
    statistics (``search.cache_hits`` counts upstream day cache hits).
    """
    started = time.monotonic()
    cfg = _coerce_config(config)
    now_utc = _coerce_now(now)
    days = _coerce_history_days(history_days, cfg)
    site_path = Path(site_dir)
    data_path = Path(data_dir) if data_dir is not None else None
    tz_name = cfg.timezone
    tz = _zone(tz_name)
    recheck = _coerce_recheck_days(recheck_days, cfg)

    start, end = merge_window(now_utc, days, tz_name)
    repo_config = cfg.main_repo
    repo = repo_config.repo
    generated_at = _iso_z(now_utc)
    search = _coerce_search_client(client)

    merged_warnings: list[dict[str, str]] = []
    open_warnings: list[dict[str, str]] = []
    upstream_warnings: list[dict[str, str]] = []

    # --- merged NPU PRs (incremental when a usable cache exists) -----------
    all_window_dates = set(window_local_dates(start, end))
    cache_path = (
        data_path / "cache" / "npu-prs" / "merged-cache.json"
        if data_path is not None
        else None
    )
    merged_cache = (
        MergedCache(cache_path) if (cache_path is not None and use_cache) else None
    )
    cached: MergedCacheData | None = None
    cache_reason = "disabled" if merged_cache is None else "missing"
    incremental = False
    recheck_from: date | None = None
    if merged_cache is not None:
        loaded = merged_cache.load()
        if loaded.data is None:
            cache_reason = loaded.reason
        else:
            usable, reason, recheck_candidate = _plan_incremental_merged(
                loaded.data,
                repo=repo,
                labels=cfg.inclusion.labels,
                start=start,
                end=end,
                recheck_days=recheck,
            )
            if usable:
                cached = loaded.data
                cache_reason = "ok"
                incremental = True
                recheck_from = recheck_candidate
            else:
                cache_reason = reason

    if progress is not None:
        if incremental and cached is not None and recheck_from is not None:
            progress(
                f"[npu-prs] merged incremental ({repo}): {len(cached.items)} cached "
                f"raw items cover {cached.covered_from}..{cached.covered_to}; "
                f"rechecking {recheck_from}..{end} (last {recheck} cached days + "
                f"new days); target window {start}..{end}"
            )
        else:
            progress(
                f"[npu-prs] merged full backfill ({cache_reason}): "
                f"label:{','.join(cfg.inclusion.labels)} for {repo} "
                f"{start}..{end} ({days} days, Asia/Shanghai)"
            )

    fetch_start = recheck_from if incremental and recheck_from is not None else start
    merged_result = collect_merged_buckets(
        search,
        repo=repo,
        labels=cfg.inclusion.labels,
        start=fetch_start,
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

    reused_items: list[dict[str, Any]] = []
    if incremental and cached is not None and recheck_from is not None:
        recheck_dates = set(window_local_dates(recheck_from, end))
        new_covered = {
            day for day in merged_result.covered_dates if recheck_from <= day <= end
        }
        covered_dates = (
            (cached.covered_dates - recheck_dates) | new_covered
        ) & all_window_dates
        reused_items = [
            item
            for item in cached.items
            if (day := _raw_item_local_date(item, tz)) is not None
            and start <= day <= end
            and day not in recheck_dates
        ]
        raw_by_key: dict[Any, dict[str, Any]] = {}
        for item in reused_items:
            key = _raw_item_key(item)
            if key is not None:
                raw_by_key[key] = item
        # Rechecked raw items override cached copies of the same PR, so new
        # merges and label changes inside the recheck window win; cached copies
        # in a failed recheck range were already excluded above.
        for item in merged_result.items:
            day = _raw_item_local_date(item, tz)
            if day is not None and recheck_from <= day <= end:
                key = _raw_item_key(item)
                if key is not None:
                    raw_by_key[key] = item
        raw_items = list(raw_by_key.values())
    else:
        covered_dates = {
            day for day in merged_result.covered_dates if start <= day <= end
        }
        raw_by_key = {}
        for item in merged_result.items:
            day = _raw_item_local_date(item, tz)
            if day is not None and start <= day <= end:
                key = _raw_item_key(item)
                if key is not None:
                    raw_by_key[key] = item
        raw_items = list(raw_by_key.values())
    rechecked_items = len(raw_items) - len(reused_items)

    normalized = [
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
            for item in raw_items
        )
        if pr is not None
    ]
    # Keep the PR list consistent with coverage: only merges on covered dates.
    normalized = [
        pr
        for pr in normalized
        if (day := _pr_local_date(pr, tz)) is not None and day in covered_dates
    ]
    merged_prs = sort_merged_prs(dedupe_prs(normalized))

    # Co-authors / reviewers / merger for merged PRs (AMD By Author columns).
    # The Search API does not carry these roles; the role cache is keyed by the
    # Search item's updated_at so a warm incremental run only fetches new or
    # changed merged PRs. Failures leave the affected fields null (rendered as
    # —) with one warning and never fail the merged collection.
    roles_transport = resolve_roles_transport(
        client,
        roles_client=roles_client,
        get_json=getattr(search, "get_json", None),
    )
    roles_cache = (
        RolesCache(data_path / "cache" / "npu-prs" / "pr-roles.json")
        if (data_path is not None and use_cache)
        else None
    )
    roles_summary, roles_warnings = collect_pr_roles(
        merged_prs,
        repo=repo,
        transport=roles_transport,
        cache=roles_cache,
        at=generated_at,
        use_cache=use_cache,
    )
    merged_warnings.extend(roles_warnings)

    merged_complete = (
        not merged_result.failures
    ) and covered_dates == all_window_dates

    cache_written = False
    if merged_cache is not None and merged_complete:
        cache_items = [
            item
            for item in raw_items
            if (day := _raw_item_local_date(item, tz)) is not None
            and day in covered_dates
        ]
        cache_written = merged_cache.write(
            MergedCacheData(
                repo=repo,
                labels=tuple(cfg.inclusion.labels),
                covered_from=start,
                covered_to=end,
                covered_dates=set(covered_dates),
                items=cache_items,
                updated_at=generated_at,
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
    mode = (
        "incremental"
        if incremental
        else ("disabled" if merged_cache is None else "full")
    )
    merged_cache_summary = {
        "mode": mode,
        "cache_hit": bool(incremental),
        "cache_written": bool(cache_written),
        "reason": cache_reason,
        "cache_path": str(cache_path) if cache_path is not None else None,
        "recheck_days": recheck,
        "recheck_from": (
            recheck_from.isoformat() if incremental and recheck_from is not None else None
        ),
        "recheck_to": end.isoformat() if incremental else None,
        "cached_items": len(cached.items) if incremental and cached is not None else 0,
        "reused_items": len(reused_items),
        "rechecked_items": rechecked_items,
        "buckets_fetched": len(merged_result.buckets),
        "fetched_buckets": [dict(bucket) for bucket in merged_result.buckets],
        "complete": merged_complete,
    }
    search_coverage = {
        "bucket": cfg.bucket,
        "mode": mode,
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
        "cache_used": bool(incremental),
        "recheck_from": (
            recheck_from.isoformat() if incremental and recheck_from is not None else None
        ),
        "recheck_to": end.isoformat() if incremental else None,
        "recheck_days": recheck,
        "cached_items": len(cached.items) if incremental and cached is not None else 0,
        "reused_items": len(reused_items),
        "rechecked_items": rechecked_items,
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
        role_metadata=roles_summary,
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
            # Historical UTC days never expire by default; the two most recent
            # days are skipped (never read/written) and refetched every run.
            cache = UpstreamDayCache(
                data_path / "cache" / "npu-prs" / "upstream-days"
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
        "merged_cache": merged_cache_summary,
        "roles": roles_summary,
        "elapsed_seconds": round(elapsed, 2),
        "search": {
            "requests": search.requests,
            "retries": search.retries,
            "sleep_seconds": round(search.sleep_seconds, 1),
            "cache_hits": cache_hits,
            "merged_cache_hit": bool(incremental),
            "merged_cache_written": bool(cache_written),
        },
    }
    if progress is not None:
        progress(
            f"[npu-prs] done in {elapsed:.1f}s: merged={summary['merged_total']} "
            f"open={summary['open_total']} upstream={upstream_total} "
            f"degraded={summary['degraded']} "
            f"merged_cache={merged_cache_summary['mode']} "
            f"(reused={merged_cache_summary['reused_items']} "
            f"rechecked={merged_cache_summary['rechecked_items']}) "
            f"requests={search.requests} retries={search.retries} "
            f"upstream_cache_hits={cache_hits}"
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


def _zone(timezone: str) -> ZoneInfo:
    return SHANGHAI if timezone == "Asia/Shanghai" else ZoneInfo(timezone)


def _coerce_recheck_days(recheck_days: Any, cfg: NpuPrsConfig) -> int:
    if recheck_days is None:
        return cfg.recheck_days
    if isinstance(recheck_days, bool) or not isinstance(recheck_days, int) or recheck_days <= 0:
        raise ValueError(
            f"recheck_days must be a positive integer; got {recheck_days!r}"
        )
    return recheck_days


def _raw_item_local_date(item: Mapping[str, Any], tz: ZoneInfo) -> date | None:
    """Asia/Shanghai merged date of a raw Search item, or None if unparseable."""
    merged = item_merged_at(item)
    if merged is None:
        return None
    return local_date(merged, tz)


def _raw_item_key(item: Mapping[str, Any]) -> Any:
    """Stable identity of a raw merged item (PR number, then URL)."""
    number = item.get("number")
    if isinstance(number, int) and not isinstance(number, bool):
        return number
    html_url = item.get("html_url")
    if isinstance(html_url, str) and html_url:
        return html_url
    return None


def _pr_local_date(pr: Mapping[str, Any], tz: ZoneInfo) -> date | None:
    raw = pr.get("merged_at")
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return local_date(parse_utc(raw), tz)
    except ValueError:
        return None


def _plan_incremental_merged(
    cached: MergedCacheData,
    *,
    repo: str,
    labels: tuple[str, ...],
    start: date,
    end: date,
    recheck_days: int,
) -> tuple[bool, str, date | None]:
    """Decide whether ``cached`` can drive an incremental merged run.

    Returns ``(usable, reason, recheck_from)``. A cache is usable when it was
    built for the same repo and inclusion labels, starts at or before the
    requested ``start`` and does not extend past the requested ``end``; its
    completeness was already validated by :meth:`MergedCache.load`. The recheck
    window is the last ``recheck_days`` ending at the cached ``covered_to``,
    extended through ``end`` so newer days are fetched as well. Any other case
    returns a stable reason and the caller does a full backfill.
    """
    if cached.repo != repo:
        return False, "repo_changed", None
    if tuple(cached.labels) != tuple(labels):
        return False, "labels_changed", None
    if cached.covered_from > start:
        return False, "coverage_start", None
    if cached.covered_to > end:
        return False, "coverage_end", None
    recheck_from = max(start, cached.covered_to - timedelta(days=recheck_days - 1))
    return True, "ok", recheck_from


__all__ = ["collect_npu_prs"]
