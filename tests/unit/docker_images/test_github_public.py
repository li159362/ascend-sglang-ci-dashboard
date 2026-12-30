"""Read-only GitHub client tests for the Docker Images collector."""

from __future__ import annotations

import pytest
import requests

from collector.common.github import GitHubApiError, GitHubAuthError
from collector.docker_images.github_public import (
    PublicGitHubClient,
    resolve_github_client,
)


class Response:
    def __init__(self, status_code: int, payload=None, *, json_error: bool = False) -> None:
        self.status_code = status_code
        self._payload = payload
        self._json_error = json_error

    def json(self):
        if self._json_error:
            raise ValueError("bad json")
        return self._payload


class Session:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_public_client_gets_json_without_auth() -> None:
    session = Session([Response(200, {"ok": True})])
    client = PublicGitHubClient(session=session, sleep=lambda seconds: None)
    assert client.get_json("/repos/o/r/releases", params={"per_page": 50}) == {"ok": True}
    url, kwargs = session.calls[0]
    assert url == "https://api.github.com/repos/o/r/releases"
    assert kwargs["params"] == {"per_page": 50}
    assert "Authorization" not in kwargs["headers"]
    assert kwargs["headers"]["Accept"] == "application/vnd.github+json"
    assert "User-Agent" in kwargs["headers"]


def test_public_client_retries_transient_and_rate_limit() -> None:
    session = Session(
        [
            requests.exceptions.ConnectionError("reset"),
            Response(200, {"ok": 1}),
        ]
    )
    client = PublicGitHubClient(session=session, sleep=lambda seconds: None)
    assert client.get_json("/x") == {"ok": 1}

    rate_limited = Session([Response(403, {"message": "API rate limit exceeded"}), Response(200, {"ok": 2})])
    client = PublicGitHubClient(session=rate_limited, sleep=lambda seconds: None)
    assert client.get_json("/x") == {"ok": 2}

    exhausted = Session(
        [
            requests.exceptions.Timeout("slow"),
            requests.exceptions.Timeout("slow"),
        ]
    )
    client = PublicGitHubClient(session=exhausted, sleep=lambda seconds: None)
    with pytest.raises(GitHubApiError, match="failed after 2 attempt"):
        client.get_json("/x")

    not_found = Session([Response(404, {"message": "Not Found"})])
    client = PublicGitHubClient(session=not_found, sleep=lambda seconds: None)
    with pytest.raises(GitHubApiError, match="HTTP 404"):
        client.get_json("/missing")

    bad_json = Session([Response(200, None, json_error=True)])
    client = PublicGitHubClient(session=bad_json, sleep=lambda seconds: None)
    with pytest.raises(GitHubApiError, match="invalid JSON"):
        client.get_json("/x")


def test_resolve_github_client_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    import collector.docker_images.github_public as module

    marker = object()
    assert resolve_github_client(marker) == (marker, "injected")

    monkeypatch.setattr(module, "resolve_token", lambda: "tok")
    client, mode = resolve_github_client(None)
    assert mode == "token"
    assert client.__class__.__name__ == "GitHubClient"

    def no_token():
        raise GitHubAuthError("no token")

    monkeypatch.setattr(module, "resolve_token", no_token)
    session = Session([])
    client, mode = resolve_github_client(None, session=session)
    assert mode == "public"
    assert isinstance(client, PublicGitHubClient)
