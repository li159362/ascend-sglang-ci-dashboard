"""Read-only GitHub clients for the Docker Images collector.

The deploy build runs without a GitHub token in the environment, so Docker
collection uses the public GitHub REST API when no token is available and
falls back to the authenticated :class:`collector.common.github.GitHubClient`
only when one is. Both expose ``get_json(path, params)``.
"""

from __future__ import annotations

import time
from typing import Any

import requests

from collector.common.github import (
    GitHubApiError,
    GitHubAuthError,
    GitHubClient,
    resolve_token,
)

_USER_AGENT = "ascend-sglang-ci-dashboard/docker-images"
_API_VERSION = "2022-11-28"
_TRANSIENT = (
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
    requests.exceptions.ChunkedEncodingError,
)


class PublicGitHubClient:
    """Unauthenticated GitHub REST GET client (60 requests/hour limit)."""

    def __init__(
        self,
        session: requests.Session | None = None,
        base_url: str = "https://api.github.com",
        timeout: float = 30.0,
        max_retries: int = 1,
        sleep: Any = time.sleep,
    ) -> None:
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        self._session = session if session is not None else requests.Session()
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._max_retries = max_retries
        self._sleep = sleep

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """GET ``path`` and return its decoded JSON body."""
        url = path if path.startswith(("http://", "https://")) else f"{self._base_url}/{path.lstrip('/')}"
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": _USER_AGENT,
            "X-GitHub-Api-Version": _API_VERSION,
        }
        for attempt in range(self._max_retries + 1):
            try:
                response = self._session.get(url, params=params, headers=headers, timeout=self._timeout)
            except _TRANSIENT as exc:
                if attempt < self._max_retries:
                    self._sleep(1.0)
                    continue
                raise GitHubApiError(
                    f"GitHub public API GET {url} failed after {attempt + 1} attempt(s): "
                    f"{type(exc).__name__}: {str(exc)[:160]}",
                    status_code=None,
                    url=url,
                ) from exc
            if 200 <= response.status_code < 300:
                try:
                    return response.json()
                except ValueError as exc:
                    raise GitHubApiError(
                        f"GitHub public API GET {url} returned invalid JSON",
                        status_code=response.status_code,
                        url=url,
                    ) from exc
            detail = _response_detail(response)
            if response.status_code in (403, 429) and attempt < self._max_retries:
                self._sleep(2.0)
                continue
            message = f"GitHub public API GET {url} failed with HTTP {response.status_code}"
            if detail:
                message = f"{message}: {detail}"
            raise GitHubApiError(message, status_code=response.status_code, url=url)
        raise AssertionError("unreachable")  # pragma: no cover


def _response_detail(response: Any) -> str:
    try:
        payload = response.json()
    except (TypeError, ValueError):
        return ""
    if isinstance(payload, dict):
        message = payload.get("message")
        if isinstance(message, str):
            return message.strip()[:200]
    return ""


def resolve_github_client(
    client: Any | None = None,
    *,
    session: requests.Session | None = None,
) -> tuple[Any, str]:
    """Return ``(client, auth_mode)`` using a token when available, else public.

    ``auth_mode`` is ``"token"`` (existing GITHUB_TOKEN / GH_TOKEN / gh login),
    ``"injected"`` (a client passed by a caller/test), or ``"public"``.
    """
    if client is not None:
        return client, "injected"
    try:
        token = resolve_token()
    except GitHubAuthError:
        return PublicGitHubClient(session=session), "public"
    return GitHubClient(token), "token"
