"""Docker Hub public tag reader for the Docker Images collector.

Only the public read API is used (no Docker Hub credentials are required):
``https://hub.docker.com/v2/repositories/<owner>/<name>/tags``. Docker Hub
exposes **current** tags only and nightly tags are mutable, so historical days
are inferred from workflow runs/jobs and the local daily snapshots.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

import requests

from collector.common.timeutil import UTC

_USER_AGENT = "Mozilla/5.0 (compatible; ascend-sglang-ci-dashboard/docker-images)"
_DEFAULT_BASE = "https://hub.docker.com/v2/repositories"
_TRANSIENT = (
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
    requests.exceptions.ChunkedEncodingError,
)


class DockerHubError(Exception):
    """Raised when a Docker Hub tag listing cannot be fetched or decoded."""


class DockerHubClient:
    """Fetch current tags for one or more Docker Hub repositories."""

    def __init__(
        self,
        session: requests.Session | None = None,
        base_url: str = _DEFAULT_BASE,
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

    def fetch_tags(
        self,
        repo: str,
        page_size: int = 100,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Return normalized current tags for ``repo`` (owner/name)."""
        if not isinstance(repo, str) or repo.count("/") != 1:
            raise DockerHubError(f"invalid Docker Hub repository {repo!r}")
        url = f"{self._base_url}/{repo}/tags"
        params = {"page_size": page_size, "ordering": "last_updated"}
        headers = {"Accept": "application/json", "User-Agent": _USER_AGENT}
        last_error = ""
        for attempt in range(self._max_retries + 1):
            try:
                response = self._session.get(
                    url, params=params, headers=headers, timeout=self._timeout
                )
            except _TRANSIENT as exc:
                last_error = f"{type(exc).__name__}: {str(exc)[:160]}"
                if attempt < self._max_retries:
                    self._sleep(1.0)
                    continue
                raise DockerHubError(f"Docker Hub GET {url} failed: {last_error}") from exc
            if response.status_code == 200:
                try:
                    payload = response.json()
                except ValueError as exc:
                    raise DockerHubError(
                        f"Docker Hub GET {url} returned invalid JSON"
                    ) from exc
                fetched_at = (now or datetime.now(UTC)).astimezone(UTC)
                return parse_hub_payload(payload, repo, fetched_at)
            last_error = f"HTTP {response.status_code}"
            if response.status_code in (429, 502, 503) and attempt < self._max_retries:
                self._sleep(1.0)
                continue
            raise DockerHubError(
                f"Docker Hub GET {url} failed with HTTP {response.status_code}"
            )
        raise AssertionError("unreachable")  # pragma: no cover


def parse_hub_payload(
    payload: Any,
    repo: str,
    fetched_at: datetime,
) -> dict[str, Any]:
    """Normalize a Docker Hub ``.../tags`` payload into a stable shape."""
    if not isinstance(payload, dict):
        raise DockerHubError("Docker Hub tags payload is not an object")
    results = payload.get("results")
    if not isinstance(results, list):
        raise DockerHubError("Docker Hub tags payload has no results list")
    tags: dict[str, dict[str, Any]] = {}
    for raw in results:
        if not isinstance(raw, dict):
            continue
        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        images: list[dict[str, Any]] = []
        raw_images = raw.get("images")
        if isinstance(raw_images, list):
            for image in raw_images:
                if not isinstance(image, dict):
                    continue
                images.append(
                    {
                        "architecture": image.get("architecture"),
                        "os": image.get("os"),
                        "digest": image.get("digest"),
                        "size": image.get("size"),
                    }
                )
        tags[name] = {
            "name": name,
            "last_updated": raw.get("last_updated"),
            "tag_status": raw.get("tag_status"),
            "digest": raw.get("digest"),
            "full_size": raw.get("full_size"),
            "images": images,
        }
    return {
        "repo": repo,
        "fetched_at": fetched_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "available": True,
        "count": payload.get("count", len(tags)),
        "tags": tags,
    }


def tag_platforms(tag: dict[str, Any] | None) -> list[str]:
    """Return the architectures recorded on a Docker Hub tag (sorted)."""
    if not tag:
        return []
    arches = {
        str(image.get("architecture"))
        for image in tag.get("images") or []
        if isinstance(image, dict) and image.get("architecture")
    }
    return sorted(arches)
