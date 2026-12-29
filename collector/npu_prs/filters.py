"""Inclusion rules, PR normalization, and window helpers for NPU PRs.

Confirmed rules (``docs/design/02-data-contracts.md`` §8.2, NQ-10/12):

* Inclusion is ``label:npu`` only. ``label:run-ci-npu-extra`` alone never
  includes a PR; a PR that carries both is included once with
  ``criteria = ["label:npu"]``. A PR can never be counted twice: every merged
  or open list is deduplicated by ``(repo, number)``.
* Merged PRs need ``pull_request.merged_at != null``; a closed-unmerged PR has
  no ``merged_at`` and is therefore neither merged nor open. The merged date is
  the ``merged_at`` calendar date in the configured timezone (Asia/Shanghai),
  and only dates in the inclusive window ``[start, end]`` are kept.
* Open PRs are a snapshot: open + draft + bot PRs with ``label:npu`` are kept;
  closed-unmerged and merged PRs are not open.
* Sections are pending: every PR has ``sections = []``; the page renders
  ``Uncategorized``.

Raw GitHub Search issue records are never trusted for inclusion by themselves:
each item goes through :func:`match_inclusion` and the normalizers below, so a
mis-scoped search bucket or a PR whose label changed between pages cannot leak
into the published lists.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from collector.common.timeutil import SHANGHAI, UTC, local_date, parse_utc

from .config import InclusionConfig

__all__ = [
    "dedupe_prs",
    "exclude_merged_at",
    "item_labels",
    "item_merged_at",
    "item_merged_local_date",
    "item_merged_utc",
    "item_merged_utc_date",
    "match_inclusion",
    "merge_window",
    "normalize_merged_pr",
    "normalize_open_pr",
    "window_local_dates",
]

# Field order of a normalized NPU PR (contract §5.2 NpuPR). ``updated_at`` is
# the Search item's last-update timestamp; ``coauthors``/``reviewers``/
# ``merged_by`` are filled for merged PRs by :mod:`collector.npu_prs.roles`
# (``null`` when unknown, never a fake empty list). Open PRs keep them null:
# the AMD columns that use roles are the merged By Author table.
PR_FIELDS: tuple[str, ...] = (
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
)


def merge_window(
    now: datetime, history_days: int, timezone: str = "Asia/Shanghai"
) -> tuple[date, date]:
    """Return the inclusive local-date window ``(start, end)`` for merged PRs.

    ``end`` is ``now``'s calendar date in ``timezone``; ``start`` is
    ``end - (history_days - 1)`` so the window always contains exactly
    ``history_days`` local dates. ``now`` must be timezone-aware.
    """
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    if isinstance(history_days, bool) or not isinstance(history_days, int) or history_days <= 0:
        raise ValueError(f"history_days must be a positive integer; got {history_days!r}")
    tz = _zone(timezone)
    end = local_date(now.astimezone(UTC), tz)
    start = end - timedelta(days=history_days - 1)
    return start, end


def window_local_dates(start: date, end: date) -> list[date]:
    """Return every inclusive local date from ``start`` to ``end``, ascending."""
    if end < start:
        raise ValueError(f"end {end} is before start {start}")
    count = (end - start).days + 1
    return [start + timedelta(days=offset) for offset in range(count)]


def item_labels(item: Mapping[str, Any]) -> list[str]:
    """Return the label names of a GitHub issue/PR search item."""
    labels = item.get("labels")
    if not isinstance(labels, Sequence) or isinstance(labels, (str, bytes)):
        return []
    names: list[str] = []
    for entry in labels:
        if isinstance(entry, str):
            name = entry.strip()
        elif isinstance(entry, Mapping):
            name = entry.get("name")
            name = name.strip() if isinstance(name, str) else ""
        else:
            name = ""
        if name and name not in names:
            names.append(name)
    return names


def match_inclusion(item: Mapping[str, Any], inclusion: InclusionConfig) -> list[str]:
    """Return the matched audit criteria, or ``[]`` when the PR is not included.

    v1 inclusion is ``label:npu`` only: every configured label must be present
    (GitHub Search ANDs multiple ``label:`` qualifiers), and each match is
    recorded as ``label:<name>`` using the configured spelling. Title and
    author rules are rejected by config validation and never evaluated here.
    """
    if inclusion.mode != "label":
        return []
    present = {name.casefold() for name in item_labels(item)}
    matched: list[str] = []
    for label in inclusion.labels:
        if label.casefold() not in present:
            return []
        matched.append(f"label:{label}")
    return matched


def item_merged_at(item: Mapping[str, Any]) -> datetime | None:
    """Return ``pull_request.merged_at`` as an aware UTC datetime, else ``None``.

    Search issue items carry the merge timestamp under ``pull_request``; the
    compact upstream day cache stores it top-level (or under ``pull_request``),
    so both shapes are accepted. A closed-unmerged PR has neither, hence
    ``None``.
    """
    pull_request = item.get("pull_request")
    raw: Any = None
    if isinstance(pull_request, Mapping):
        raw = pull_request.get("merged_at")
    if raw is None:
        raw = item.get("merged_at")
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return parse_utc(raw.strip())
    except ValueError:
        return None


def exclude_merged_at(item: Mapping[str, Any]) -> bool:
    """Return ``True`` when the item has no ``merged_at`` (closed-unmerged)."""
    return item_merged_at(item) is None


def item_merged_utc(item: Mapping[str, Any]) -> datetime | None:
    """Return the merge instant in UTC (alias kept for upstream aggregation)."""
    return item_merged_at(item)


def item_merged_utc_date(item: Mapping[str, Any]) -> date | None:
    """Return the UTC calendar date of ``merged_at`` (GitHub search day)."""
    merged = item_merged_at(item)
    return merged.date() if merged is not None else None


def item_merged_local_date(
    item: Mapping[str, Any], timezone: str = "Asia/Shanghai"
) -> date | None:
    """Return the ``merged_at`` calendar date in ``timezone``."""
    merged = item_merged_at(item)
    if merged is None:
        return None
    return local_date(merged, _zone(timezone))


def normalize_merged_pr(
    item: Mapping[str, Any],
    *,
    repo: str,
    inclusion: InclusionConfig,
    timezone: str = "Asia/Shanghai",
    start: date,
    end: date,
) -> dict[str, Any] | None:
    """Normalize one merged search item to the contract ``NpuPR`` shape.

    Returns ``None`` unless the item is a pull request in ``repo`` that carries
    the inclusion label(s), has a non-null ``merged_at``, and merged on a local
    date within ``[start, end]`` (inclusive). Closed-unmerged PRs (no
    ``merged_at``) are rejected, and every returned PR has ``sections = []``
    because section rules are pending.
    """
    if not _is_pull_request(item):
        return None
    if not _in_repo(item, repo):
        return None
    criteria = match_inclusion(item, inclusion)
    if not criteria:
        return None
    merged = item_merged_at(item)
    if merged is None:
        return None
    merged_date = local_date(merged, _zone(timezone))
    if merged_date < start or merged_date > end:
        return None

    number = _pr_number(item)
    if number is None:
        return None
    return {
        "number": number,
        "repo": repo,
        "title": _title(item),
        "author": _author(item),
        "url": _url(item, repo, number),
        "state": "merged",
        "draft": bool(item.get("draft", False)),
        "created_at": _utc_iso(item.get("created_at")),
        "merged_at": _utc_iso(merged),
        "closed_at": _utc_iso(item.get("closed_at")),
        "updated_at": _utc_iso(item.get("updated_at")),
        "labels": item_labels(item),
        "criteria": criteria,
        "sections": [],
        "coauthors": None,
        "reviewers": None,
        "merged_by": None,
    }


def normalize_open_pr(
    item: Mapping[str, Any],
    *,
    repo: str,
    inclusion: InclusionConfig,
) -> dict[str, Any] | None:
    """Normalize one open search item to the contract ``NpuPR`` shape.

    Open PRs include drafts and bots. A merged or closed PR (state other than
    ``open``, or a non-null ``merged_at``) is rejected even if it carries the
    label. Closed-unmerged PRs are therefore absent from both lists.
    """
    if not _is_pull_request(item):
        return None
    if not _in_repo(item, repo):
        return None
    criteria = match_inclusion(item, inclusion)
    if not criteria:
        return None
    state = item.get("state")
    if state != "open":
        return None
    if item_merged_at(item) is not None:
        return None
    number = _pr_number(item)
    if number is None:
        return None
    created_at = _utc_iso(item.get("created_at"))
    if created_at is None:
        return None
    return {
        "number": number,
        "repo": repo,
        "title": _title(item),
        "author": _author(item),
        "url": _url(item, repo, number),
        "state": "open",
        "draft": bool(item.get("draft", False)),
        "created_at": created_at,
        "merged_at": None,
        "closed_at": None,
        "updated_at": _utc_iso(item.get("updated_at")),
        "labels": item_labels(item),
        "criteria": criteria,
        "sections": [],
        "coauthors": None,
        "reviewers": None,
        "merged_by": None,
    }


def dedupe_prs(prs: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Return PRs deduplicated by ``(repo, number)``, preserving first order."""
    seen: set[tuple[str, int]] = set()
    result: list[dict[str, Any]] = []
    for pr in prs:
        key = (str(pr.get("repo", "")).casefold(), pr.get("number"))
        if key in seen:
            continue
        seen.add(key)
        result.append(dict(pr))
    return result


def sort_merged_prs(prs: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Sort merged PRs newest merge first, then by number descending."""
    return sorted(
        (dict(pr) for pr in prs),
        key=lambda pr: (
            pr.get("merged_at") or "",
            pr.get("number") if isinstance(pr.get("number"), int) else 0,
        ),
        reverse=True,
    )


def sort_open_prs(prs: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Sort open PRs newest created first, then by number descending."""
    return sorted(
        (dict(pr) for pr in prs),
        key=lambda pr: (
            pr.get("created_at") or "",
            pr.get("number") if isinstance(pr.get("number"), int) else 0,
        ),
        reverse=True,
    )


# --- item field helpers -----------------------------------------------------


def _zone(timezone: str) -> ZoneInfo:
    if timezone == "Asia/Shanghai":
        return SHANGHAI
    return ZoneInfo(timezone)


def _is_pull_request(item: Mapping[str, Any]) -> bool:
    # Search over issues returns both issues and PRs; ``pull_request`` marks PRs.
    return isinstance(item.get("pull_request"), Mapping)


def _in_repo(item: Mapping[str, Any], repo: str) -> bool:
    repository_url = item.get("repository_url")
    if isinstance(repository_url, str) and repository_url.strip():
        return repository_url.rstrip("/").casefold().endswith(
            f"/repos/{repo.casefold()}"
        )
    return True


def _pr_number(item: Mapping[str, Any]) -> int | None:
    number = item.get("number")
    if isinstance(number, bool) or not isinstance(number, int) or number <= 0:
        return None
    return number


def _title(item: Mapping[str, Any]) -> str:
    title = item.get("title")
    return title.strip() if isinstance(title, str) else ""


def _author(item: Mapping[str, Any]) -> str:
    user = item.get("user")
    login: Any = None
    if isinstance(user, Mapping):
        login = user.get("login")
    if isinstance(login, str) and login.strip():
        return login.strip()
    return "ghost"


def _url(item: Mapping[str, Any], repo: str, number: int) -> str:
    html_url = item.get("html_url")
    if isinstance(html_url, str) and html_url.startswith("https://github.com/"):
        return html_url
    pull_request = item.get("pull_request")
    if isinstance(pull_request, Mapping):
        pr_url = pull_request.get("html_url")
        if isinstance(pr_url, str) and pr_url.startswith("https://github.com/"):
            return pr_url
    return f"https://github.com/{repo}/pull/{number}"


def _utc_iso(value: Any) -> str | None:
    """Normalize an API timestamp to UTC ``Z``; return ``None`` when absent."""
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            return None
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = parse_utc(value.strip())
    except ValueError:
        return None
    return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")
