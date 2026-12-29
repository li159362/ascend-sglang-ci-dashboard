"""Shared fakes for NPU PRs tests (no network).

``FakeGitHub`` mimics the slice of ``GitHubClient`` the Search client uses:
``get_json("/search/issues", params)``. It routes the three query shapes built
by :mod:`collector.npu_prs.search` against in-memory PR lists, honours
``per_page``/``page`` pagination, and can raise rate-limit/server errors for
selected queries. No token is involved.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from collector.common.github import GitHubApiError

DEFAULT_REPO = "sgl-project/sglang"
_MERGED_RANGE = re.compile(r"merged:(\d{4}-\d{2}-\d{2})(?:\.\.(\d{4}-\d{2}-\d{2}))?")
_CREATED_RANGE = re.compile(r"created:(\d{4}-\d{2}-\d{2})(?:\.\.(\d{4}-\d{2}-\d{2}))?")
_REPO = re.compile(r"repo:([^\s]+)")


class FakeGitHub:
    """In-memory GitHub Search transport (``get_json``)."""

    def __init__(
        self,
        *,
        merged: Iterable[Mapping[str, Any]] = (),
        open_prs: Iterable[Mapping[str, Any]] = (),
        upstream: Iterable[Mapping[str, Any]] = (),
        fail: Callable[[str, Mapping[str, Any]], Exception | None] | None = None,
        roles_fail: Callable[[int], Any] | None = None,
    ) -> None:
        self.merged_items = [dict(item) for item in merged]
        self.open_items = [dict(item) for item in open_prs]
        self.upstream_items = [dict(item) for item in upstream]
        self.fail = fail
        self.roles_fail = roles_fail
        # ``calls`` stays Search-only; role metadata is tracked separately so
        # existing request-count contracts remain about GitHub Search.
        self.calls: list[dict[str, Any]] = []
        self.roles_calls: list[dict[str, Any]] = []

    def get_json(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        if path != "/search/issues":
            raise AssertionError(f"unexpected GitHub path: {path}")
        payload_params = dict(params or {})
        self.calls.append({"path": path, "params": payload_params})
        query = str(payload_params.get("q", ""))
        if self.fail is not None:
            error = self.fail(query, payload_params)
            if error is not None:
                raise error
        matching = self._route(query)
        total = len(matching)
        per_page = int(payload_params.get("per_page", 100))
        page = int(payload_params.get("page", 1))
        start = (page - 1) * per_page
        items = matching[start : start + per_page]
        return {
            "total_count": total,
            "incomplete_results": False,
            "items": items,
        }

    def queries(self) -> list[str]:
        return [call["params"].get("q", "") for call in self.calls]

    def fetch_pr_roles(
        self, repo: str, numbers: Sequence[int]
    ) -> tuple[dict[int, dict[str, Any]], dict[int, str]]:
        """Synthetic commit/review/merged_by role metadata for tests.

        Mirrors the service's role transport contract: returns per-PR records
        (coauthors/reviewers/merged_by/updated_at) plus per-PR errors. Items may
        carry extra ``reviewers``/``coauthors``/``merged_by`` fields via
        ``make_pr``; ``merged_by`` defaults to the PR author for merged PRs.
        """
        self.roles_calls.append({"repo": repo, "numbers": [int(n) for n in numbers]})
        merged = {
            item["number"]: item
            for item in self.merged_items
            if isinstance(item.get("number"), int)
        }
        records: dict[int, dict[str, Any]] = {}
        errors: dict[int, str] = {}
        for raw in numbers:
            number = int(raw)
            if self.roles_fail is not None:
                failure = self.roles_fail(number)
                if failure is not None:
                    text = f"{type(failure).__name__}: {failure}" if isinstance(failure, Exception) else str(failure)
                    errors[number] = text
                    continue
            item = merged.get(number)
            if item is None:
                errors[number] = f"PR #{number} not found"
                continue
            pull_request = item.get("pull_request") if isinstance(item.get("pull_request"), Mapping) else {}
            user = item.get("user") if isinstance(item.get("user"), Mapping) else {}
            author = user.get("login") if isinstance(user.get("login"), str) else "ghost"
            merged_at = pull_request.get("merged_at") if isinstance(pull_request.get("merged_at"), str) else None
            updated_at = item.get("updated_at") or merged_at or item.get("created_at")
            merged_by = item.get("merged_by", author if merged_at else None)
            if merged_by is not None and not isinstance(merged_by, str):
                merged_by = None
            reviewers = [
                value
                for value in (item.get("reviewers") or [])
                if isinstance(value, str) and value.strip()
            ]
            coauthors = [
                value
                for value in (item.get("coauthors") or [])
                if isinstance(value, str) and value.strip()
            ]
            records[number] = {
                "number": number,
                "updated_at": updated_at,
                "merged_at": merged_at,
                "merged_by": merged_by,
                "coauthors": sorted(set(coauthors), key=lambda login: (login.casefold(), login)),
                "reviewers": sorted(set(reviewers), key=lambda login: (login.casefold(), login)),
                "truncated": False,
            }
        return records, errors

    def _route(self, query: str) -> list[dict[str, Any]]:
        repo_match = _REPO.search(query)
        repo = repo_match.group(1) if repo_match else DEFAULT_REPO
        labeled = "label:npu" in query
        if "is:open" in query:
            items = [
                item
                for item in self.open_items
                if _in_repo(item, repo) and item.get("state") == "open"
            ]
            if labeled:
                items = [item for item in items if _has_label(item, "npu")]
            created = _CREATED_RANGE.search(query)
            if created:
                lo = created.group(1)
                hi = created.group(2) or lo
                items = [item for item in items if _utc_day(_created_at(item)) is not None and lo <= _utc_day(_created_at(item)) <= hi]
            return items
        if "is:merged" in query:
            merged = _MERGED_RANGE.search(query)
            if merged is None:
                raise AssertionError(f"unexpected query (no merged range): {query}")
            lo = merged.group(1)
            hi = merged.group(2) or lo
            source = self.merged_items if labeled else self.upstream_items
            items = []
            for item in source:
                if not _in_repo(item, repo):
                    continue
                if labeled and not _has_label(item, "npu"):
                    continue
                merged_at = item.get("pull_request", {}).get("merged_at")
                day = _utc_day(merged_at)
                if day is None:
                    continue
                if lo <= day <= hi:
                    items.append(item)
            return items
        raise AssertionError(f"unexpected query: {query}")


def make_pr(
    number: int,
    *,
    merged_at: str | None = None,
    created_at: str = "2026-12-01T00:00:00Z",
    closed_at: str | None = None,
    labels: Sequence[str] = ("npu",),
    author: str = "alice",
    title: str | None = None,
    draft: bool = False,
    state: str | None = None,
    repo: str = DEFAULT_REPO,
    html_url: str | None = None,
    updated_at: str | None = None,
    reviewers: Sequence[str] | None = None,
    coauthors: Sequence[str] | None = None,
    merged_by: str | None = None,
) -> dict[str, Any]:
    """Build a GitHub Search issue/PR item.

    ``merged_at`` sets ``pull_request.merged_at`` and a closed state; when it is
    ``None`` the item is open (or closed-unmerged when ``state='closed'``).
    ``labels`` may be empty for unfiltered upstream items.
    """
    url = html_url or f"https://github.com/{repo}/pull/{number}"
    if state is None:
        state = "closed" if merged_at is not None else "open"
    resolved_closed = closed_at if closed_at is not None else merged_at
    item: dict[str, Any] = {
        "number": number,
        "title": title or f"NPU change #{number}",
        "state": state,
        "draft": draft,
        "user": {"login": author},
        "labels": [{"name": label} for label in labels],
        "created_at": created_at,
        "updated_at": updated_at if updated_at is not None else (resolved_closed or created_at),
        "closed_at": resolved_closed,
        "html_url": url,
        "repository_url": f"https://api.github.com/repos/{repo}",
        "pull_request": {"html_url": url, "merged_at": merged_at},
    }
    # Synthetic role metadata read only by FakeGitHub.fetch_pr_roles; real
    # Search items do not carry these fields.
    if reviewers is not None:
        item["reviewers"] = list(reviewers)
    if coauthors is not None:
        item["coauthors"] = list(coauthors)
    if merged_by is not None:
        item["merged_by"] = merged_by
    return item


def rate_limit_error() -> GitHubApiError:
    """Return a GitHub 403 rate-limit error (as raised by GitHubClient)."""
    return GitHubApiError(
        "GitHub API GET https://api.github.com/search/issues failed with HTTP 403: "
        "API rate limit exceeded for installation",
        status_code=403,
        url="https://api.github.com/search/issues",
    )


def server_error(status: int = 502) -> GitHubApiError:
    return GitHubApiError(
        f"GitHub API GET https://api.github.com/search/issues failed with HTTP {status}",
        status_code=status,
        url="https://api.github.com/search/issues",
    )


def forbidden_error() -> GitHubApiError:
    return GitHubApiError(
        "GitHub API GET https://api.github.com/search/issues failed with HTTP 403: "
        "Resource not accessible by integration",
        status_code=403,
        url="https://api.github.com/search/issues",
    )


def _has_label(item: Mapping[str, Any], name: str) -> bool:
    for label in item.get("labels", ()):
        if isinstance(label, Mapping) and str(label.get("name", "")).casefold() == name.casefold():
            return True
        if isinstance(label, str) and label.casefold() == name.casefold():
            return True
    return False


def _in_repo(item: Mapping[str, Any], repo: str) -> bool:
    repository_url = item.get("repository_url")
    if isinstance(repository_url, str) and repository_url:
        return repository_url.casefold().endswith(f"/repos/{repo.casefold()}")
    return True


def _utc_day(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    return value[:10]


def _created_at(item: Mapping[str, Any]) -> Any:
    return item.get("created_at")
