"""Collect co-authors, reviewers and merger metadata for merged NPU PRs.

The NPU PRs page mirrors AMD's PR Tracker, whose By Author table has
Total / Author / Co-auth / Review / Merged columns and whose merged-PR data
carries ``coauthors``, ``reviewers`` and ``merged_by``. GitHub's Search API
(which feeds the merged/open lists) does not expose those roles, so this
module fetches them read-only from the PR's commits and reviews:

* ``coauthors`` — GitHub logins of the PR's commit authors other than the PR
  author (any commit on the PR, merge commits included, matching the shape of
  AMD's data) plus GitHub ``Co-authored-by:`` trailers whose e-mail is a
  ``users.noreply.github.com`` address. Unlinked commit authors and non-GitHub
  trailer e-mails cannot be resolved to a login and are skipped rather than
  guessed.
* ``reviewers`` — logins of users who submitted a review (any state except
  PENDING), excluding the PR author and automated ``Bot`` accounts (GitHub
  App bots such as ``claude[bot]``); plain bot accounts such as
  ``sglang-bot`` are kept, matching AMD's data. Reviews are sorted
  case-insensitively.
* ``merged_by`` — the PR's ``merged_by.login`` / ``mergedBy.login``.
* ``updated_at`` — the PR's last update timestamp; it is already on the
  Search item and is also returned here for cache-keying.

Two read-only transports are implemented:

* :class:`GraphQLRolesTransport` — batches up to ``batch_size`` PRs in one
  GraphQL request (``mergedBy``, ``reviews``, ``commits`` and commit parents),
  which is dramatically cheaper than three REST calls per PR. The real CLI
  path uses this with the existing token (``resolve_token``); the token is
  never logged or stored.
* :class:`RestRolesTransport` — a per-PR REST fallback (PR details, reviews,
  commits) used when a caller injects a GitHub client without a usable token.

Role metadata is cached per PR under ``data/cache/npu-prs/pr-roles.json`` and
reused while the PR's Search ``updated_at`` is unchanged; a warm incremental
run therefore only fetches new or changed merged PRs. A failed fetch never
fails the merged collection: the affected PRs keep ``null`` role fields (the
page renders ``—`` instead of a fake 0) and one warning is emitted; failed PRs
are not cached and are retried on the next run.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from collector.common.github import (
    GitHubAuthError,
    GitHubClient,
    resolve_token,
)
from collector.common.timeutil import UTC, parse_utc

ROLES_SOURCE = "npu-prs-roles"
ROLES_CACHE_VERSION = 1
DEFAULT_BATCH_SIZE = 20
DEFAULT_REST_MIN_INTERVAL = 0.75
ROLES_WARNING_CODE = "NPU_PR_ROLES_FAILED"

# A GitHub noreply address embeds the login: "12345+login@users.noreply.github.com"
# or "login@users.noreply.github.com". Bot logins look like "name[bot]".
_NOREPLY_RE = re.compile(
    r"^(?:\d+\+)?([^@\s]+)@users\.noreply\.github\.com$", re.IGNORECASE
)
_COAUTHOR_RE = re.compile(r"(?im)^\s*co-authored-by:\s*(.+?)\s*<([^>]+)>\s*$")
_LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9_.-]{0,38})$")


class RolesError(Exception):
    """Raised when a role metadata request fails."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _utc_iso(value: Any) -> str | None:
    """Normalize a GitHub timestamp to UTC ``Z``; ``None`` when absent/invalid."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = parse_utc(value.strip())
    except ValueError:
        return None
    return parsed.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _login(value: Any) -> str:
    if isinstance(value, Mapping):
        login = value.get("login")
    else:
        login = value
    return login.strip() if isinstance(login, str) and login.strip() else ""


def _is_bot(user: Any) -> bool:
    """True for GitHub App / bot reviewers (GraphQL Bot or ``[bot]`` login)."""
    if isinstance(user, Mapping):
        if str(user.get("__typename") or "") == "Bot":
            return True
        login = _login(user)
    else:
        login = _login(user)
    return login.endswith("[bot]")


def _sort_logins(logins: set[str]) -> list[str]:
    return sorted(logins, key=lambda login: (login.casefold(), login))


def _noreply_login(email: Any) -> str:
    if not isinstance(email, str) or not email.strip():
        return ""
    match = _NOREPLY_RE.match(email.strip())
    return match.group(1).strip() if match else ""


def _trailer_logins(message: Any) -> list[str]:
    if not isinstance(message, str) or not message:
        return []
    logins: list[str] = []
    for _name, email in _COAUTHOR_RE.findall(message):
        login = _noreply_login(email)
        if login and login not in logins:
            logins.append(login)
    return logins


def _clean_login(value: Any) -> str:
    login = _login(value)
    if not login or not _LOGIN_RE.match(login):
        return ""
    return login


def _coauthors_from_commits(
    commits: Sequence[Mapping[str, Any]], *, author: str
) -> tuple[list[str], bool]:
    """Return ``(sorted logins, truncated)`` from commit nodes/records.

    Accepts both the GraphQL shape (``commit.author.user.login`` plus
    ``commit.parents.totalCount``) and the REST shape (``author.login`` plus
    ``commit.author.email`` and ``parents``). Unlinked authors are resolved only
    through a GitHub noreply e-mail. Merge commits are included (AMD's data
    counts commit authors of the whole PR).
    """
    author_key = author.casefold()
    found: set[str] = set()
    for node in commits:
        if not isinstance(node, Mapping):
            continue
        commit = node.get("commit") if isinstance(node.get("commit"), Mapping) else node
        graphql_author = (
            commit.get("author") if isinstance(commit.get("author"), Mapping) else {}
        )
        graphql_user = (
            graphql_author.get("user")
            if isinstance(graphql_author.get("user"), Mapping)
            else {}
        )
        rest_author = node.get("author") if isinstance(node.get("author"), Mapping) else {}
        login = _login(graphql_user) or _login(rest_author)
        if not login:
            login = _noreply_login(graphql_author.get("email"))
        if not login:
            login = _noreply_login(
                (commit.get("author") or {}).get("email")
                if isinstance(commit.get("author"), Mapping)
                else None
            )
        if login and login.casefold() != author_key:
            found.add(login)
        message = commit.get("message")
        for trailer in _trailer_logins(message):
            if trailer.casefold() != author_key:
                found.add(trailer)
    truncated = False
    return _sort_logins(found), truncated


def _reviewers_from_reviews(
    reviews: Sequence[Mapping[str, Any]], *, author: str
) -> list[str]:
    """Return sorted unique non-author, non-bot reviewer logins."""
    author_key = author.casefold()
    found: set[str] = set()
    for review in reviews:
        if not isinstance(review, Mapping):
            continue
        user = review.get("author") if isinstance(review.get("author"), Mapping) else review.get("user")
        state = str(review.get("state") or "").strip().upper()
        if state == "PENDING":
            continue
        if _is_bot(user):
            continue
        login = _login(user)
        if login and login.casefold() != author_key:
            found.add(login)
    return _sort_logins(found)


def _record(
    *,
    number: int,
    updated_at: str | None,
    merged_at: str | None,
    merged_by: str | None,
    coauthors: list[str] | None,
    reviewers: list[str] | None,
    truncated: bool = False,
) -> dict[str, Any]:
    return {
        "number": number,
        "updated_at": updated_at,
        "merged_at": merged_at,
        "merged_by": merged_by,
        "coauthors": coauthors,
        "reviewers": reviewers,
        "truncated": bool(truncated),
    }


# ---------------------------------------------------------------------------
# Transports
# ---------------------------------------------------------------------------


class GraphQLRolesTransport:
    """Batched read-only GraphQL role fetcher using a GitHub token."""

    source = "graphql"

    def __init__(
        self,
        token: str | None = None,
        *,
        post: Callable[[dict[str, Any]], Any] | None = None,
        base_url: str = "https://api.github.com/graphql",
        timeout: float = 60.0,
        batch_size: int = DEFAULT_BATCH_SIZE,
        max_retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
        page_size: int = 100,
    ) -> None:
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        self._token = token.strip() if isinstance(token, str) and token.strip() else None
        self._post = post
        self._base_url = base_url
        self._timeout = timeout
        self._batch_size = int(batch_size)
        self._max_retries = int(max_retries)
        self._sleep = sleep
        self._page_size = int(page_size)
        self.request_count = 0
        self.batch_count = 0

    def _ensure_token(self) -> str:
        if self._token is None:
            self._token = resolve_token()
        return self._token

    def _send(self, query: str, variables: Mapping[str, Any]) -> dict[str, Any]:
        payload = {"query": query, "variables": dict(variables)}
        if self._post is not None:
            self.request_count += 1
            result = self._post(payload)
            if not isinstance(result, Mapping):
                raise RolesError("GraphQL role request returned a non-object payload")
            return dict(result)
        token = self._ensure_token()
        import requests

        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "ascend-sglang-ci-dashboard",
        }
        last_error = "GraphQL role request failed"
        for attempt in range(self._max_retries + 1):
            self.request_count += 1
            try:
                response = requests.post(
                    self._base_url,
                    headers=headers,
                    json=payload,
                    timeout=self._timeout,
                )
            except requests.RequestException as exc:
                last_error = f"{type(exc).__name__}: {str(exc)[:160]}"
                if attempt < self._max_retries:
                    self._sleep(2 ** attempt)
                    continue
                raise RolesError(last_error) from exc
            if response.status_code in (429, 500, 502, 503, 504):
                last_error = f"GraphQL role request failed with HTTP {response.status_code}"
                if attempt < self._max_retries:
                    self._sleep(2 ** attempt)
                    continue
                raise RolesError(last_error)
            if response.status_code < 200 or response.status_code >= 300:
                raise RolesError(
                    f"GraphQL role request failed with HTTP {response.status_code}"
                )
            try:
                body = response.json()
            except ValueError as exc:
                raise RolesError("GraphQL role request returned invalid JSON") from exc
            if not isinstance(body, Mapping):
                raise RolesError("GraphQL role request returned a non-object payload")
            return dict(body)
        raise RolesError(last_error)  # pragma: no cover

    def _query(self, numbers: Sequence[int]) -> tuple[str, dict[str, Any]]:
        fields = """
        number
        updatedAt
        mergedAt
        mergedBy { login }
        author { login }
        reviews(first: 100) {
          totalCount
          nodes { state author { login __typename } }
        }
        commits(first: 100) {
          totalCount
          nodes {
            commit {
              message
              author { user { login __typename } name email }
              parents(first: 2) { totalCount }
            }
          }
        }"""
        alias_parts = [
            f"p{index}: pullRequest(number: {int(number)}) {{ {fields} }}"
            for index, number in enumerate(numbers)
        ]
        query = (
            "query($owner: String!, $name: String!) {"
            " repository(owner: $owner, name: $name) { "
            + " ".join(alias_parts)
            + " } }"
        )
        return query, {}

    def _fetch_batch(
        self, repo: str, numbers: Sequence[int]
    ) -> tuple[dict[int, dict[str, Any]], dict[int, str]]:
        owner, _, name = repo.partition("/")
        if not owner or not name:
            raise RolesError(f"invalid repository: {repo!r}")
        query, _ = self._query(numbers)
        body = self._send(query, {"owner": owner, "name": name})
        errors: dict[int, str] = {}
        for error in body.get("errors") or []:
            if not isinstance(error, Mapping):
                continue
            path = error.get("path") or []
            message = str(error.get("message") or "GraphQL error")[:200]
            if len(path) >= 2 and str(path[0]) in ("repository", "data"):
                alias = str(path[1])
                if alias.startswith("p") and alias[1:].isdigit():
                    index = int(alias[1:])
                    if 0 <= index < len(numbers):
                        errors.setdefault(int(numbers[index]), message)
            else:
                errors.setdefault(0, message)
        data = body.get("data")
        repository = data.get("repository") if isinstance(data, Mapping) else None
        if not isinstance(repository, Mapping):
            message = next(iter(errors.values()), "GraphQL role request returned no repository data")
            raise RolesError(message)
        records: dict[int, dict[str, Any]] = {}
        for index, number in enumerate(numbers):
            pr = repository.get(f"p{index}")
            if not isinstance(pr, Mapping):
                errors.setdefault(int(number), "PR not returned by GraphQL")
                continue
            author = _login(pr.get("author"))
            reviews_block = pr.get("reviews") if isinstance(pr.get("reviews"), Mapping) else {}
            review_nodes = [
                node for node in (reviews_block.get("nodes") or []) if isinstance(node, Mapping)
            ]
            commits_block = pr.get("commits") if isinstance(pr.get("commits"), Mapping) else {}
            commit_nodes = [
                node for node in (commits_block.get("nodes") or []) if isinstance(node, Mapping)
            ]
            truncated = False
            for block, nodes in ((reviews_block, review_nodes), (commits_block, commit_nodes)):
                total = block.get("totalCount")
                if isinstance(total, int) and total > len(nodes):
                    truncated = True
            coauthors, _ = _coauthors_from_commits(commit_nodes, author=author)
            reviewers = _reviewers_from_reviews(review_nodes, author=author)
            records[int(number)] = _record(
                number=int(number),
                updated_at=_utc_iso(pr.get("updatedAt")),
                merged_at=_utc_iso(pr.get("mergedAt")),
                merged_by=_login(pr.get("mergedBy")) or None,
                coauthors=coauthors,
                reviewers=reviewers,
                truncated=truncated,
            )
        # A top-level error that is not tied to an alias applies to the batch.
        if 0 in errors:
            message = errors.pop(0)
            for number in numbers:
                errors.setdefault(int(number), message)
        return records, errors

    def fetch(
        self, repo: str, numbers: Sequence[int]
    ) -> tuple[dict[int, dict[str, Any]], dict[int, str]]:
        ordered = sorted({int(number) for number in numbers if int(number) > 0})
        records: dict[int, dict[str, Any]] = {}
        errors: dict[int, str] = {}
        for start in range(0, len(ordered), self._batch_size):
            chunk = ordered[start : start + self._batch_size]
            self.batch_count += 1
            try:
                batch_records, batch_errors = self._fetch_batch(repo, chunk)
            except (RolesError, GitHubAuthError) as exc:
                for number in chunk:
                    errors[number] = str(exc)[:300]
                continue
            records.update(batch_records)
            errors.update(batch_errors)
        return records, errors


class RestRolesTransport:
    """Per-PR REST fallback (details + reviews + commits)."""

    source = "rest"

    def __init__(
        self,
        get_json: Callable[..., Any],
        *,
        min_interval: float = DEFAULT_REST_MIN_INTERVAL,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        max_pages: int = 10,
        page_size: int = 100,
    ) -> None:
        if not callable(get_json):
            raise TypeError("RestRolesTransport needs a get_json callable")
        self._get_json = get_json
        self._min_interval = max(0.0, float(min_interval))
        self._sleep = sleep
        self._monotonic = monotonic
        self._max_pages = max(1, int(max_pages))
        self._page_size = max(1, int(page_size))
        self._last_request: float | None = None
        self.request_count = 0
        self.batch_count = 0

    def _call(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        if self._last_request is not None:
            wait = self._min_interval - (self._monotonic() - self._last_request)
            if wait > 0:
                self._sleep(wait)
        self.request_count += 1
        try:
            return self._get_json(path, dict(params or {}))
        finally:
            self._last_request = self._monotonic()

    def _pages(self, path: str) -> tuple[list[dict[str, Any]], bool]:
        items: list[dict[str, Any]] = []
        for page in range(1, self._max_pages + 1):
            payload = self._call(path, {"per_page": self._page_size, "page": page})
            if not isinstance(payload, list):
                raise RolesError(f"unexpected REST payload for {path}")
            records = [item for item in payload if isinstance(item, Mapping)]
            items.extend(records)
            if len(payload) < self._page_size:
                return items, False
        return items, True

    def _fetch_one(self, repo: str, number: int) -> dict[str, Any]:
        details = self._call(f"/repos/{repo}/pulls/{number}")
        if not isinstance(details, Mapping):
            raise RolesError("unexpected PR details payload")
        author = _login(details.get("user"))
        reviews, reviews_truncated = self._pages(
            f"/repos/{repo}/pulls/{number}/reviews"
        )
        commits, commits_truncated = self._pages(
            f"/repos/{repo}/pulls/{number}/commits"
        )
        coauthors, _ = _coauthors_from_commits(commits, author=author)
        reviewers = _reviewers_from_reviews(reviews, author=author)
        return _record(
            number=number,
            updated_at=_utc_iso(details.get("updated_at")),
            merged_at=_utc_iso(details.get("merged_at")),
            merged_by=_login(details.get("merged_by")) or None,
            coauthors=coauthors,
            reviewers=reviewers,
            truncated=bool(reviews_truncated or commits_truncated),
        )

    def fetch(
        self, repo: str, numbers: Sequence[int]
    ) -> tuple[dict[int, dict[str, Any]], dict[int, str]]:
        ordered = sorted({int(number) for number in numbers if int(number) > 0})
        records: dict[int, dict[str, Any]] = {}
        errors: dict[int, str] = {}
        for number in ordered:
            self.batch_count += 1
            try:
                records[number] = self._fetch_one(repo, number)
            except Exception as exc:  # One failed PR must not fail the others.
                errors[number] = f"{type(exc).__name__}: {str(exc)[:200]}"
        return records, errors


class MethodRolesTransport:
    """Adapter for an injected ``fetch_pr_roles(repo, numbers)`` callable."""

    def __init__(self, fetch: Callable[..., Any], *, source: str = "injected") -> None:
        if not callable(fetch):
            raise TypeError("roles transport fetch must be callable")
        self._fetch = fetch
        self.source = source
        self.request_count = 0
        self.batch_count = 0

    def fetch(
        self, repo: str, numbers: Sequence[int]
    ) -> tuple[dict[int, dict[str, Any]], dict[int, str]]:
        self.request_count += 1
        self.batch_count += 1
        result = self._fetch(repo, list(numbers))
        if not isinstance(result, tuple) or len(result) != 2:
            raise RolesError("roles transport must return (records, errors)")
        records, errors = result
        return dict(records or {}), {int(k): str(v) for k, v in (errors or {}).items()}


def resolve_roles_transport(
    client: Any = None,
    *,
    roles_client: Any | None = None,
    get_json: Callable[..., Any] | None = None,
    token: str | None = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    rest_min_interval: float = DEFAULT_REST_MIN_INTERVAL,
) -> Any:
    """Choose the role transport for a collection run.

    Priority: explicit ``roles_client``; an injected client exposing
    ``fetch_pr_roles`` (tests) or ``roles_transport``; GraphQL with the existing
    token for the real GitHub client / ``client=None`` path; then the REST
    fallback over the injected ``get_json`` (if any). Returns ``None`` when no
    transport is available; the service then reports honest ``null`` roles.
    """
    if roles_client is not None:
        if hasattr(roles_client, "fetch") and callable(roles_client.fetch):
            return roles_client
        if hasattr(roles_client, "fetch_pr_roles"):
            return MethodRolesTransport(roles_client.fetch_pr_roles)
        if callable(roles_client):
            return MethodRolesTransport(roles_client)
        raise TypeError("roles_client must expose fetch(repo, numbers) or be callable")
    source_client = None
    if client is not None:
        candidates = [client]
        source_client = getattr(client, "source_client", None)
        if source_client is not None:
            candidates.append(source_client)
        for candidate in candidates:
            if callable(getattr(candidate, "fetch_pr_roles", None)):
                return MethodRolesTransport(candidate.fetch_pr_roles)
            transport = getattr(candidate, "roles_transport", None)
            if transport is not None:
                return transport
    real_client = (
        client is None
        or isinstance(client, GitHubClient)
        or isinstance(source_client, GitHubClient)
    )
    if real_client:
        try:
            return GraphQLRolesTransport(
                token if token is not None else resolve_token(),
                batch_size=batch_size,
            )
        except GitHubAuthError:
            pass
    if get_json is not None:
        return RestRolesTransport(
            get_json,
            min_interval=rest_min_interval,
        )
    return None


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------


class RolesCache:
    """Per-PR role metadata cache keyed by the Search item's ``updated_at``."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)

    def load(self, repo: str) -> tuple[dict[int, dict[str, Any]] | None, str]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None, "missing"
        except (OSError, ValueError):
            return None, "corrupt"
        if not isinstance(raw, dict):
            return None, "corrupt"
        if raw.get("version") != ROLES_CACHE_VERSION:
            return None, "version"
        if raw.get("repo") != repo:
            return None, "repo_changed"
        items = raw.get("items")
        if not isinstance(items, dict):
            return None, "corrupt"
        cleaned: dict[int, dict[str, Any]] = {}
        for key, value in items.items():
            try:
                number = int(key)
            except (TypeError, ValueError):
                continue
            if not isinstance(value, Mapping) or number <= 0:
                continue
            record = _sanitize_cached_record(number, value)
            if record is not None:
                cleaned[number] = record
        return cleaned, "ok"

    def write(self, repo: str, items: Mapping[int, Mapping[str, Any]], *, at: str) -> bool:
        payload = {
            "version": ROLES_CACHE_VERSION,
            "repo": repo,
            "updated_at": at,
            "items": {
                str(number): {
                    "updated_at": record.get("updated_at"),
                    "merged_at": record.get("merged_at"),
                    "merged_by": record.get("merged_by"),
                    "coauthors": list(record.get("coauthors") or []),
                    "reviewers": list(record.get("reviewers") or []),
                    "truncated": bool(record.get("truncated")),
                }
                for number, record in sorted(items.items())
            },
        }
        try:
            _write_json_atomic(self.path, payload)
        except OSError:
            return False
        return True


def _sanitize_cached_record(number: int, value: Mapping[str, Any]) -> dict[str, Any] | None:
    """Validate a cached entry; malformed entries are ignored (cache miss)."""
    merged_by = value.get("merged_by")
    if merged_by is not None and not isinstance(merged_by, str):
        return None
    for field in ("coauthors", "reviewers"):
        list_value = value.get(field)
        if not isinstance(list_value, list) or not all(
            isinstance(item, str) and item.strip() for item in list_value
        ):
            return None
    updated_at = value.get("updated_at")
    merged_at = value.get("merged_at")
    if updated_at is not None and not isinstance(updated_at, str):
        return None
    if merged_at is not None and not isinstance(merged_at, str):
        return None
    return _record(
        number=number,
        updated_at=updated_at,
        merged_at=merged_at,
        merged_by=merged_by,
        coauthors=_sort_logins({item.strip() for item in value["coauthors"]}),
        reviewers=_sort_logins({item.strip() for item in value["reviewers"]}),
        truncated=bool(value.get("truncated", False)),
    )


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    fd, temp_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
        os.chmod(temp_name, 0o644)
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def _cache_hit(cached: Mapping[str, Any] | None, pr: Mapping[str, Any]) -> bool:
    if not cached:
        return False
    updated_at = pr.get("updated_at")
    if not isinstance(updated_at, str) or not updated_at:
        return False
    return cached.get("updated_at") == updated_at


def collect_pr_roles(
    prs: Sequence[dict[str, Any]],
    *,
    repo: str,
    transport: Any = None,
    cache: RolesCache | None = None,
    at: str,
    use_cache: bool = True,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Fill role fields on merged ``prs`` in place and return (summary, warnings).

    ``prs`` are normalized merged PRs (with ``number``, ``merged_at`` and
    ``updated_at``). PRs whose roles could not be fetched keep ``null``
    ``coauthors``/``reviewers``/``merged_by``; they are never filled with empty
    lists (which would read as a known zero on the page).
    """
    warnings: list[dict[str, str]] = []
    summary: dict[str, Any] = {
        "source": getattr(transport, "source", None) or "unavailable",
        "available": transport is not None,
        "prs_total": len(prs),
        "cache_hits": 0,
        "fetched": 0,
        "failed": 0,
        "truncated": 0,
        "requests": int(getattr(transport, "request_count", 0) or 0),
        "batches": int(getattr(transport, "batch_count", 0) or 0),
        "cache_hit": False,
        "cache_written": False,
        "errors": [],
    }
    if not prs:
        return summary, warnings

    cached_items: dict[int, dict[str, Any]] = {}
    if cache is not None and use_cache:
        loaded, _reason = cache.load(repo)
        cached_items = dict(loaded or {})
    if cache is None or not use_cache:
        summary["cache_hit"] = False

    misses: list[dict[str, Any]] = []
    hit_count = 0
    truncated = 0
    for pr in prs:
        number = pr.get("number")
        if not isinstance(number, int) or isinstance(number, bool):
            continue
        cached = cached_items.get(number)
        if _cache_hit(cached, pr):
            _apply_record(pr, cached)
            hit_count += 1
            if cached.get("truncated"):
                truncated += 1
            continue
        misses.append(pr)

    records: dict[int, dict[str, Any]] = {}
    errors: dict[int, str] = {}
    if transport is not None and misses:
        try:
            records, errors = transport.fetch(repo, [int(pr["number"]) for pr in misses])
        except Exception as exc:  # A transport bug must not fail merged collection.
            error = f"{type(exc).__name__}: {str(exc)[:200]}"
            for pr in misses:
                errors[int(pr["number"])] = error
    elif misses:
        for pr in misses:
            errors[int(pr["number"])] = "role metadata transport unavailable"

    fetched = 0
    failed = 0
    for pr in misses:
        number = int(pr["number"])
        record = records.get(number)
        if record is not None and number not in errors:
            _apply_record(pr, record)
            cached_items[number] = record
            fetched += 1
            if record.get("truncated"):
                truncated += 1
        else:
            failed += 1
            error = errors.get(number) or "no role metadata returned"
            summary["errors"].append({"number": number, "error": str(error)[:200]})

    cache_written = False
    if cache is not None and use_cache and fetched:
        cache_written = cache.write(repo, cached_items, at=at)
        summary["cache_written"] = bool(cache_written)
    summary.update(
        {
            "available": bool(transport is not None) and failed == 0,
            "cache_hits": hit_count,
            "fetched": fetched,
            "failed": failed,
            "truncated": truncated,
            "requests": int(getattr(transport, "request_count", 0) or 0),
            "batches": int(getattr(transport, "batch_count", 0) or 0),
            "cache_hit": hit_count > 0,
            "errors": summary["errors"][:5],
        }
    )
    if failed:
        sample = summary["errors"][0]["error"] if summary["errors"] else "unknown error"
        warnings.append(
            {
                "code": ROLES_WARNING_CODE,
                "message": (
                    f"Roles (co-authors/reviewers/merger) for {failed} of "
                    f"{len(prs)} merged PR(s) could not be collected ({sample}); "
                    "Co-auth/Review/Merged show — for those PRs rather than 0."
                ),
                "source": "roles",
                "at": at,
            }
        )
    return summary, warnings


def _apply_record(pr: dict[str, Any], record: Mapping[str, Any]) -> None:
    coauthors = record.get("coauthors")
    reviewers = record.get("reviewers")
    pr["coauthors"] = _sort_logins(set(coauthors)) if isinstance(coauthors, list) else None
    pr["reviewers"] = _sort_logins(set(reviewers)) if isinstance(reviewers, list) else None
    merged_by = record.get("merged_by")
    pr["merged_by"] = merged_by if isinstance(merged_by, str) and merged_by else None
    if not pr.get("updated_at"):
        updated_at = record.get("updated_at")
        if isinstance(updated_at, str) and updated_at:
            pr["updated_at"] = updated_at


__all__ = [
    "DEFAULT_BATCH_SIZE",
    "DEFAULT_REST_MIN_INTERVAL",
    "GraphQLRolesTransport",
    "MethodRolesTransport",
    "ROLES_CACHE_VERSION",
    "ROLES_SOURCE",
    "ROLES_WARNING_CODE",
    "RestRolesTransport",
    "RolesCache",
    "RolesError",
    "collect_pr_roles",
    "resolve_roles_transport",
]
