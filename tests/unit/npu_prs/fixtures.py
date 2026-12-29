"""Deterministic NPU PRs fixture dataset and collection helper for tests.

The window is 2026-11-20 .. 2026-12-24 (35 Asia/Shanghai days) with
``now = 2026-12-24T13:00:00Z``; the default collection therefore spans two
month buckets and 36 upstream UTC search days (2026-11-19 .. 2026-12-24).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from collector.common.timeutil import parse_utc
from collector.npu_prs import collect_npu_prs
from collector.npu_prs.search import SearchClient
from tests.unit.npu_prs.support import FakeGitHub, make_pr

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = REPO_ROOT / "config" / "npu_prs.yml"
NOW = parse_utc("2026-12-24T13:00:00Z")
HISTORY_DAYS = 35
START = "2026-11-20"
END = "2026-12-24"
WINDOW_DAYS = 35


def merged_items() -> list[dict[str, Any]]:
    return [
        # Local Nov 20 (in window; Nov bucket).
        make_pr(
            1001,
            merged_at="2026-11-20T02:00:00Z",
            author="alice",
            title="[NPU] init",
            reviewers=("carol",),
            coauthors=("bob",),
            merged_by="alice",
        ),
        # Local Dec 1 (UTC Nov 30 17:00; Dec bucket only after local filter).
        make_pr(
            1002,
            merged_at="2026-11-30T17:00:00Z",
            author="bob",
            labels=("npu", "run-ci-npu-extra"),
            title="[NPU] kernel tuning",
            reviewers=("maint", "dave"),
            coauthors=("alice",),
            merged_by="maint",
        ),
        # Local Dec 10; listed twice to exercise deduplication.
        make_pr(
            1003,
            merged_at="2026-12-10T10:00:00Z",
            author="carol",
            title="[NPU] docs",
            reviewers=("alice",),
            merged_by="maint",
        ),
        make_pr(
            1003,
            merged_at="2026-12-10T10:00:00Z",
            author="carol",
            title="[NPU] docs",
            reviewers=("alice",),
            merged_by="maint",
        ),
        # Local Dec 24 (in window, today).
        make_pr(
            1004,
            merged_at="2026-12-24T13:00:00Z",
            author="alice",
            title="[NPU] model",
            reviewers=("carol", "maint"),
            coauthors=("dave",),
            merged_by="maint",
        ),
        # run-ci-npu-extra only -> never included.
        make_pr(
            1005,
            merged_at="2026-12-11T10:00:00Z",
            author="dave",
            labels=("run-ci-npu-extra",),
            title="[NPU] not included",
        ),
        # Closed unmerged -> not merged and not open.
        make_pr(
            1006,
            merged_at=None,
            state="closed",
            closed_at="2026-12-12T10:00:00Z",
            author="erin",
            title="[NPU] closed unmerged",
        ),
        # Local Nov 19 -> before the window (UTC query buffer must not leak).
        make_pr(1007, merged_at="2026-11-19T10:00:00Z", author="frank", title="[NPU] too old"),
        # Local Dec 25 -> after the window (end is inclusive at local Dec 24).
        make_pr(1008, merged_at="2026-12-24T16:30:00Z", author="grace", title="[NPU] too new"),
        # Local Dec 24 23:59 -> end inclusive.
        make_pr(
            1009,
            merged_at="2026-12-24T15:59:00Z",
            author="heidi",
            title="[NPU] late merge",
            merged_by="heidi",
        ),
    ]


def open_items() -> list[dict[str, Any]]:
    return [
        make_pr(
            2001,
            state="open",
            created_at="2026-12-20T00:00:00Z",
            updated_at="2026-12-23T00:00:00Z",
            author="alice",
            title="[NPU] open plain",
        ),
        make_pr(
            2002,
            state="open",
            draft=True,
            created_at="2026-12-21T00:00:00Z",
            updated_at="2026-12-22T00:00:00Z",
            author="dependabot[bot]",
            title="[NPU] open draft",
        ),
        make_pr(
            2003,
            state="open",
            created_at="2026-12-22T00:00:00Z",
            updated_at="2026-12-24T01:00:00Z",
            author="sglang-ci-bot",
            labels=("npu", "run-ci-npu-extra"),
            title="[NPU] open bot",
        ),
        make_pr(
            2004,
            state="open",
            created_at="2026-12-22T00:00:00Z",
            labels=("run-ci-npu-extra",),
            title="[NPU] open extra only",
        ),
        make_pr(
            2005,
            state="closed",
            closed_at="2026-12-22T00:00:00Z",
            created_at="2026-12-21T00:00:00Z",
            title="[NPU] closed unmerged open-list",
        ),
        make_pr(
            2006,
            merged_at="2026-12-22T00:00:00Z",
            created_at="2026-12-21T00:00:00Z",
            title="[NPU] merged open-list",
        ),
        make_pr(
            2007,
            state="open",
            created_at="2026-12-22T00:00:00Z",
            labels=(),
            title="[NPU] open no label",
        ),
    ]


def upstream_items() -> list[dict[str, Any]]:
    return [
        # UTC Nov 19 (search buffer day) -> local Nov 19, outside the window.
        make_pr(3001, merged_at="2026-11-19T10:00:00Z", labels=(), title="upstream buffer"),
        make_pr(3002, merged_at="2026-11-20T10:00:00Z", labels=(), title="upstream nov20"),
        make_pr(3003, merged_at="2026-12-01T17:00:00Z", labels=(), title="upstream -> dec2"),
        make_pr(3004, merged_at="2026-12-01T02:00:00Z", labels=(), title="upstream dec1"),
        make_pr(3005, merged_at="2026-12-24T13:00:00Z", labels=(), title="upstream dec24"),
        make_pr(3006, merged_at="2026-12-24T16:30:00Z", labels=(), title="upstream -> dec25"),
    ]


def make_client(fake: FakeGitHub, **kwargs: Any) -> SearchClient:
    kwargs.setdefault("min_interval", 0.0)
    kwargs.setdefault("sleep", lambda delay: None)
    kwargs.setdefault("monotonic", lambda: 0.0)
    return SearchClient(fake, **kwargs)


def run_collect(
    tmp_path: Path,
    *,
    merged: list[dict[str, Any]] | None = None,
    open_prs: list[dict[str, Any]] | None = None,
    upstream: list[dict[str, Any]] | None = None,
    fail=None,
    history_days: int | None = HISTORY_DAYS,
    now=NOW,
    include_upstream: bool | None = None,
    use_cache: bool = False,
    recheck_days: int | None = None,
    client: SearchClient | None = None,
    fake: FakeGitHub | None = None,
    client_kwargs: dict[str, Any] | None = None,
    config: Any = None,
    roles_fail=None,
    roles_client: Any = None,
) -> tuple[dict[str, Any], FakeGitHub, SearchClient]:
    """Run ``collect_npu_prs`` against an in-memory fake into ``tmp_path``."""
    if fake is None:
        fake = FakeGitHub(
            merged=merged_items() if merged is None else merged,
            open_prs=open_items() if open_prs is None else open_prs,
            upstream=upstream_items() if upstream is None else upstream,
            fail=fail,
            roles_fail=roles_fail,
        )
    if client is None:
        client = make_client(fake, **(client_kwargs or {}))
    summary = collect_npu_prs(
        client,
        config if config is not None else CONFIG_PATH,
        tmp_path / "site",
        tmp_path / "data",
        now,
        history_days=history_days,
        include_upstream=include_upstream,
        use_cache=use_cache,
        recheck_days=recheck_days,
        roles_client=roles_client,
    )
    return summary, fake, client


def api_dir(tmp_path: Path) -> Path:
    return tmp_path / "site" / "api" / "npu-prs"
