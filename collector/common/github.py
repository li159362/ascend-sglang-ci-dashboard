"""Minimal GitHub REST client used by the collectors."""

from __future__ import annotations

import os
import re
import subprocess
import time
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import parse_qs, urlsplit

import requests

_USER_AGENT = "ascend-sglang-ci-dashboard"
_GITHUB_API_VERSION = "2022-11-28"
_RETRYABLE_STATUSES = frozenset({429, 502})
# Network-level failures (TLS/connection resets, timeouts, truncated bodies) are
# transient on real links and are retried like retryable HTTP responses.
_TRANSIENT_EXCEPTIONS = (
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
    requests.exceptions.ChunkedEncodingError,
)
_MAX_BACKOFF_SECONDS = 60.0
_GH_AUTH_TIMEOUT_SECONDS = 10


class GitHubAuthError(Exception):
    """Raised when no GitHub token can be resolved."""


class GitHubApiError(Exception):
    """Raised when a GitHub API request fails or exhausts its retries."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        url: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.url = url


def resolve_token(env: Mapping[str, str] | None = None) -> str:
    """Resolve a GitHub token from the environment or the local ``gh`` CLI.

    Precedence is ``GITHUB_TOKEN``, then ``GH_TOKEN``, then ``gh auth token``.
    Raises ``GitHubAuthError`` when none is available; the token is never
    included in error messages.
    """
    environment = os.environ if env is None else env
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        value = environment.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()

    token = _gh_auth_token()
    if token is not None:
        return token
    raise GitHubAuthError(
        "No GitHub token found; set GITHUB_TOKEN or GH_TOKEN, or run `gh auth login`"
    )


def _gh_auth_token() -> str | None:
    try:
        result = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            check=False,
            timeout=_GH_AUTH_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    token = (result.stdout or "").strip()
    return token or None


class GitHubClient:
    """GitHub REST GET client with token auth, retries, pagination, and logs.

    ``max_retries`` is the number of retries after the initial request, so a
    request is attempted at most ``max_retries + 1`` times. Retryable failures
    are HTTP 429, HTTP 502, HTTP 403 rate-limit responses, and transient
    network errors (connection/TLS resets, timeouts, and truncated response
    bodies); ``Retry-After`` is honored when present, otherwise exponential
    backoff (1s, 2s, 4s, ...) is used. Other non-2xx responses, including 404
    and permission 403s, raise immediately. Exhausting network retries raises
    :class:`GitHubApiError` with ``status_code=None``; other non-network
    exceptions (for example an invalid URL) propagate unchanged.
    """

    def __init__(
        self,
        token: str,
        session: requests.Session | None = None,
        base_url: str = "https://api.github.com",
        timeout: float = 30.0,
        max_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not isinstance(token, str) or not token.strip():
            raise GitHubAuthError("A non-empty GitHub token is required")
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        self._token = token.strip()
        self._session = session if session is not None else requests.Session()
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._max_retries = max_retries
        self._sleep = sleep

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """GET ``path`` and return its decoded JSON body."""
        url = self._url(path)
        response = self._request(url, params=params)
        return _decode_json(response, url)

    def get_paginated(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        per_page: int = 100,
    ) -> list[dict[str, Any]]:
        """GET all pages of a list endpoint and return the records in order.

        Follows ``Link: <...>; rel="next"`` when present. Otherwise it requests
        the next ``page`` while a full page of ``per_page`` records comes back,
        unless the payload's ``total_count`` shows everything was collected.
        """
        if per_page <= 0:
            raise ValueError("per_page must be positive")
        base_params = dict(params or {})
        base_params["per_page"] = per_page
        page = _as_page(base_params.get("page"), default=1)
        url = self._url(path)
        request_params: dict[str, Any] | None = dict(base_params)
        records: list[dict[str, Any]] = []

        while True:
            response = self._request(url, params=request_params)
            payload = _decode_json(response, url)
            items = _page_records(payload)
            records.extend(items)

            next_link = _next_link(_header(response, "Link"))
            if next_link is not None:
                url = next_link
                page = _page_from_url(next_link, default=page)
                request_params = None
                continue

            if len(items) < per_page:
                break
            total = _total_count(payload)
            if total is not None and len(records) >= total:
                break
            page += 1
            url = self._url(path)
            request_params = {**base_params, "page": page}

        return records

    def download_job_log(self, repo: str, job_id: int) -> str:
        """Download one Actions job's log as UTF-8 text, following redirects."""
        path = f"/repos/{repo.strip('/')}/actions/jobs/{job_id}/logs"
        response = self._request(path, allow_redirects=True)
        content = response.content
        if isinstance(content, bytes):
            return content.decode("utf-8", errors="replace")
        return str(content)

    def _url(self, path: str) -> str:
        if path.startswith(("http://", "https://")):
            return path
        return f"{self._base_url}/{path.lstrip('/')}"

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": _USER_AGENT,
            "X-GitHub-Api-Version": _GITHUB_API_VERSION,
        }

    def _request(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        allow_redirects: bool | None = None,
    ) -> requests.Response:
        url = self._url(path)
        kwargs: dict[str, Any] = {
            "params": params,
            "headers": self._headers(),
            "timeout": self._timeout,
        }
        if allow_redirects is not None:
            kwargs["allow_redirects"] = allow_redirects

        for attempt in range(self._max_retries + 1):
            try:
                response = self._session.get(url, **kwargs)
            except _TRANSIENT_EXCEPTIONS as exc:
                if attempt < self._max_retries:
                    self._sleep(_backoff_delay(attempt + 1))
                    continue
                raise _network_error(exc, url, attempt + 1) from exc
            if 200 <= response.status_code < 300:
                return response
            if attempt < self._max_retries and _is_retryable(response):
                self._sleep(_retry_delay(response, attempt + 1))
                continue
            raise _api_error(response, url)
        raise AssertionError("unreachable")  # pragma: no cover


def _decode_json(response: Any, url: str) -> Any:
    try:
        return response.json()
    except ValueError as exc:
        raise GitHubApiError(
            f"GitHub API GET {url} returned invalid JSON",
            status_code=response.status_code,
            url=url,
        ) from exc


def _page_records(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        items = payload.get("items")
        if isinstance(items, list):
            return items
        # Actions endpoints return their records under keys such as
        # ``workflow_runs`` or ``jobs``; accept the sole list-valued field.
        lists = [value for value in payload.values() if isinstance(value, list)]
        if len(lists) == 1:
            return lists[0]
    raise GitHubApiError("GitHub paginated response has no record list")


def _total_count(payload: Any) -> int | None:
    if isinstance(payload, dict):
        total = payload.get("total_count")
        if isinstance(total, int) and not isinstance(total, bool):
            return total
    return None


def _header(response: Any, name: str) -> str | None:
    headers = getattr(response, "headers", None) or {}
    value = headers.get(name)
    if value is not None:
        return str(value)
    lowered = name.lower()
    for key, candidate in headers.items():
        if str(key).lower() == lowered:
            return str(candidate)
    return None


def _is_retryable(response: Any) -> bool:
    status = response.status_code
    if status in _RETRYABLE_STATUSES:
        return True
    return status == 403 and _is_rate_limited(response)


def _is_rate_limited(response: Any) -> bool:
    if _header(response, "Retry-After") is not None:
        return True
    remaining = _header(response, "X-RateLimit-Remaining")
    return remaining is not None and remaining.strip() == "0"


def _retry_delay(response: Any, retry_number: int) -> float:
    retry_after = _header(response, "Retry-After")
    if retry_after is not None:
        try:
            return max(0.0, float(retry_after))
        except ValueError:
            pass
    return _backoff_delay(retry_number)


def _backoff_delay(retry_number: int) -> float:
    """Return the exponential backoff delay (1s, 2s, 4s, ...) capped at 60s."""
    return min(_MAX_BACKOFF_SECONDS, float(2 ** (retry_number - 1)))


def _network_error(exc: Exception, url: str, attempts: int) -> GitHubApiError:
    """Wrap an exhausted transient network failure without leaking the token."""
    message = (
        f"GitHub API GET {url} failed after {attempts} attempt(s): "
        f"{_exception_text(exc)}"
    )
    return GitHubApiError(message, status_code=None, url=url)


def _exception_text(exc: BaseException) -> str:
    """Format an exception type and truncated message for error output."""
    detail = str(exc).strip()
    text = f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__
    return text[:200]


_LINK_PART = re.compile(r"<([^>]+)>\s*;\s*(.*)")


def _next_link(link_header: str | None) -> str | None:
    if not link_header:
        return None
    for part in link_header.split(","):
        match = _LINK_PART.match(part.strip())
        if not match:
            continue
        url, params = match.groups()
        for param in params.split(";"):
            name, _, value = param.partition("=")
            if name.strip().lower() == "rel" and value.strip().strip('"').lower() == "next":
                return url.strip()
    return None


def _as_page(value: Any, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        page = int(value)
    except (TypeError, ValueError):
        return default
    return page if page > 0 else default


def _page_from_url(url: str, default: int) -> int:
    values = parse_qs(urlsplit(url).query).get("page")
    if values:
        return _as_page(values[0], default=default)
    return default


def _api_error(response: Any, url: str) -> GitHubApiError:
    status = response.status_code
    message = f"GitHub API GET {url} failed with HTTP {status}"
    detail = _response_message(response)
    if detail:
        message = f"{message}: {detail}"
    return GitHubApiError(message, status_code=status, url=url)


def _response_message(response: Any) -> str:
    try:
        payload = response.json()
    except (TypeError, ValueError):
        return ""
    if isinstance(payload, dict):
        message = payload.get("message")
        if isinstance(message, str):
            return message.strip()[:200]
    return ""
