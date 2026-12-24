from types import SimpleNamespace
from typing import Any

import pytest
import requests

from collector.common import github
from collector.common.github import (
    GitHubApiError,
    GitHubAuthError,
    GitHubClient,
    resolve_token,
)

TOKEN = "ghp_test_token"
API = "https://api.github.com"


class FakeResponse:
    def __init__(
        self,
        status_code: int = 200,
        payload: Any = None,
        *,
        headers: dict[str, str] | None = None,
        content: bytes = b"",
        text: str | None = None,
    ) -> None:
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.content = content
        self.text = text if text is not None else content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        if isinstance(self._payload, Exception):
            raise self._payload
        if self._payload is None:
            raise ValueError("response has no JSON payload")
        return self._payload


class FakeSession:
    def __init__(self, *responses: FakeResponse | Exception) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        if not self._responses:
            raise AssertionError(f"unexpected request to {url}")
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class FakeSleep:
    def __init__(self) -> None:
        self.calls: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


def make_client(
    session: FakeSession,
    sleep: FakeSleep | None = None,
    **kwargs: Any,
) -> GitHubClient:
    return GitHubClient(TOKEN, session=session, sleep=sleep or FakeSleep(), **kwargs)


def unexpected_gh(*args: Any, **kwargs: Any) -> Any:
    raise AssertionError("gh should not be invoked")


# --- get_json ---------------------------------------------------------------


def test_get_json_sends_bearer_token_and_returns_parsed_json() -> None:
    payload = {"total_count": 1, "workflow_runs": [{"id": 1}]}
    session = FakeSession(FakeResponse(200, payload=payload))
    client = make_client(session)

    result = client.get_json("/repos/x/y/actions/runs", params={"per_page": 5})

    assert result == payload
    call = session.calls[0]
    assert call["url"] == f"{API}/repos/x/y/actions/runs"
    assert call["params"] == {"per_page": 5}
    assert call["timeout"] == 30.0
    assert call["headers"]["Authorization"] == f"Bearer {TOKEN}"
    assert call["headers"]["Accept"] == "application/vnd.github+json"
    assert call["headers"]["User-Agent"]
    assert TOKEN not in repr(client)


def test_get_json_uses_custom_base_url() -> None:
    session = FakeSession(FakeResponse(200, payload={"ok": True}))
    client = GitHubClient(TOKEN, session=session, base_url="https://ghe.example/api/v3/")

    assert client.get_json("repos/x/y") == {"ok": True}

    call = session.calls[0]
    assert call["url"] == "https://ghe.example/api/v3/repos/x/y"
    assert call["params"] is None


def test_get_json_wraps_invalid_json_in_api_error() -> None:
    session = FakeSession(FakeResponse(200, payload=ValueError("bad json")))

    with pytest.raises(GitHubApiError) as excinfo:
        make_client(session).get_json("/repos/x/y")

    assert excinfo.value.status_code == 200
    assert "invalid JSON" in str(excinfo.value)
    assert TOKEN not in str(excinfo.value)


# --- resolve_token ----------------------------------------------------------


def test_resolve_token_prefers_github_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github.subprocess, "run", unexpected_gh)

    token = resolve_token({"GITHUB_TOKEN": "primary", "GH_TOKEN": "secondary"})

    assert token == "primary"


def test_resolve_token_falls_back_to_gh_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github.subprocess, "run", unexpected_gh)

    assert resolve_token({"GH_TOKEN": "secondary"}) == "secondary"
    assert resolve_token({"GITHUB_TOKEN": "   ", "GH_TOKEN": "secondary"}) == "secondary"


def test_resolve_token_falls_back_to_gh_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str], **kwargs: Any) -> SimpleNamespace:
        calls.append(list(args))
        return SimpleNamespace(returncode=0, stdout="gh-cli-token\n", stderr="")

    monkeypatch.setattr(github.subprocess, "run", fake_run)

    assert resolve_token({}) == "gh-cli-token"
    assert calls == [["gh", "auth", "token"]]


def test_resolve_token_raises_when_gh_cli_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(args: list[str], **kwargs: Any) -> Any:
        raise FileNotFoundError("gh")

    monkeypatch.setattr(github.subprocess, "run", fake_run)

    with pytest.raises(GitHubAuthError):
        resolve_token({})


@pytest.mark.parametrize(("returncode", "stdout"), [(1, ""), (0, "  \n")])
def test_resolve_token_raises_when_gh_cli_has_no_token(
    monkeypatch: pytest.MonkeyPatch,
    returncode: int,
    stdout: str,
) -> None:
    def fake_run(args: list[str], **kwargs: Any) -> SimpleNamespace:
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr="not logged in")

    monkeypatch.setattr(github.subprocess, "run", fake_run)

    with pytest.raises(GitHubAuthError):
        resolve_token({})


# --- get_paginated ----------------------------------------------------------


def test_get_paginated_follows_link_and_increments_without_duplicates() -> None:
    next_url = f"{API}/repos/x/y/items?page=2&per_page=2"
    link = f'<{API}/repos/x/y/items?page=1>; rel="prev", <{next_url}>; rel="next"'
    session = FakeSession(
        FakeResponse(
            200,
            payload={"total_count": 5, "items": [{"id": 1}, {"id": 2}]},
            headers={"Link": link},
        ),
        FakeResponse(200, payload={"total_count": 5, "items": [{"id": 3}, {"id": 4}]}),
        FakeResponse(200, payload={"total_count": 5, "items": [{"id": 5}]}),
    )
    client = make_client(session)

    records = client.get_paginated("/repos/x/y/items", per_page=2)

    assert [record["id"] for record in records] == [1, 2, 3, 4, 5]
    assert len(session.calls) == 3
    assert session.calls[0]["url"] == f"{API}/repos/x/y/items"
    assert session.calls[0]["params"] == {"per_page": 2}
    assert session.calls[1]["url"] == next_url
    assert session.calls[1]["params"] is None
    assert session.calls[2]["url"] == f"{API}/repos/x/y/items"
    assert session.calls[2]["params"] == {"per_page": 2, "page": 3}


def test_get_paginated_increments_page_when_no_link() -> None:
    session = FakeSession(
        FakeResponse(200, payload={"total_count": 3, "items": [{"id": 1}, {"id": 2}]}),
        FakeResponse(200, payload={"total_count": 3, "items": [{"id": 3}]}),
    )
    client = make_client(session)
    params = {"state": "open"}

    records = client.get_paginated("/repos/x/y/issues", params=params, per_page=2)

    assert [record["id"] for record in records] == [1, 2, 3]
    assert len(session.calls) == 2
    assert session.calls[0]["params"] == {"state": "open", "per_page": 2}
    assert session.calls[1]["params"] == {"state": "open", "per_page": 2, "page": 2}
    assert params == {"state": "open"}


def test_get_paginated_stops_when_total_count_is_reached() -> None:
    session = FakeSession(
        FakeResponse(200, payload={"total_count": 2, "items": [{"id": 1}, {"id": 2}]}),
    )

    records = make_client(session).get_paginated("/repos/x/y/items", per_page=2)

    assert [record["id"] for record in records] == [1, 2]
    assert len(session.calls) == 1


def test_get_paginated_reads_actions_response_list_key() -> None:
    payload = {"total_count": 2, "workflow_runs": [{"id": 10}, {"id": 11}]}
    session = FakeSession(FakeResponse(200, payload=payload))

    records = make_client(session).get_paginated("/repos/x/y/actions/runs", per_page=100)

    assert records == [{"id": 10}, {"id": 11}]


# --- retries and errors -----------------------------------------------------


def test_get_json_retries_502_then_succeeds() -> None:
    sleep = FakeSleep()
    session = FakeSession(
        FakeResponse(502, payload={"message": "Bad Gateway"}),
        FakeResponse(200, payload={"ok": True}),
    )
    client = make_client(session, sleep=sleep)

    assert client.get_json("/repos/x/y") == {"ok": True}
    assert len(session.calls) == 2
    assert sleep.calls == [1.0]
    assert session.calls[1]["headers"]["Authorization"] == f"Bearer {TOKEN}"


@pytest.mark.parametrize(
    ("status", "headers", "expected_sleep"),
    [
        (403, {"Retry-After": "7"}, 7.0),
        (403, {"X-RateLimit-Remaining": "0"}, 1.0),
        (429, {"Retry-After": "2"}, 2.0),
        (429, {}, 1.0),
    ],
)
def test_get_json_retries_rate_limited_responses(
    status: int,
    headers: dict[str, str],
    expected_sleep: float,
) -> None:
    sleep = FakeSleep()
    session = FakeSession(
        FakeResponse(status, payload={"message": "rate limited"}, headers=headers),
        FakeResponse(200, payload={"ok": True}),
    )
    client = make_client(session, sleep=sleep)

    assert client.get_json("/repos/x/y") == {"ok": True}
    assert len(session.calls) == 2
    assert sleep.calls == [expected_sleep]


def test_get_json_raises_immediately_on_forbidden_without_rate_limit() -> None:
    sleep = FakeSleep()
    session = FakeSession(
        FakeResponse(403, payload={"message": "Resource not accessible by integration"})
    )

    with pytest.raises(GitHubApiError) as excinfo:
        make_client(session, sleep=sleep).get_json("/repos/x/y")

    assert excinfo.value.status_code == 403
    assert len(session.calls) == 1
    assert sleep.calls == []


@pytest.mark.parametrize(
    ("max_retries", "expected_calls", "expected_sleeps"),
    [(0, 1, []), (1, 2, [1.0]), (2, 3, [1.0, 2.0])],
)
def test_get_json_honors_custom_max_retries(
    max_retries: int,
    expected_calls: int,
    expected_sleeps: list[float],
) -> None:
    sleep = FakeSleep()
    session = FakeSession(
        *[FakeResponse(502, payload={"message": "Bad Gateway"}) for _ in range(5)]
    )

    with pytest.raises(GitHubApiError):
        make_client(session, sleep=sleep, max_retries=max_retries).get_json("/repos/x/y")

    assert len(session.calls) == expected_calls
    assert sleep.calls == expected_sleeps


def test_get_json_raises_after_exhausting_retries() -> None:
    sleep = FakeSleep()
    session = FakeSession(
        *[FakeResponse(502, payload={"message": "Bad Gateway"}) for _ in range(4)]
    )

    with pytest.raises(GitHubApiError) as excinfo:
        make_client(session, sleep=sleep).get_json("/repos/x/y")

    assert len(session.calls) == 4  # initial attempt + 3 retries
    assert sleep.calls == [1.0, 2.0, 4.0]
    assert excinfo.value.status_code == 502
    assert "502" in str(excinfo.value)
    assert TOKEN not in str(excinfo.value)


def test_get_json_raises_immediately_on_404_without_leaking_token() -> None:
    sleep = FakeSleep()
    session = FakeSession(FakeResponse(404, payload={"message": "Not Found"}))

    with pytest.raises(GitHubApiError) as excinfo:
        make_client(session, sleep=sleep).get_json("/repos/x/y")

    assert excinfo.value.status_code == 404
    assert len(session.calls) == 1
    assert sleep.calls == []
    assert "404" in str(excinfo.value)
    assert "Not Found" in str(excinfo.value)
    assert TOKEN not in str(excinfo.value)
    assert TOKEN not in repr(excinfo.value)


# --- transient network errors ------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        requests.exceptions.SSLError("EOF occurred in violation of protocol"),
        requests.exceptions.ConnectionError("connection reset by peer"),
        requests.exceptions.ReadTimeout("read timed out"),
        requests.exceptions.ChunkedEncodingError("response ended prematurely"),
    ],
    ids=["ssl", "connection", "timeout", "chunked"],
)
def test_get_json_retries_transient_network_errors_then_succeeds(
    error: Exception,
) -> None:
    sleep = FakeSleep()
    session = FakeSession(error, FakeResponse(200, payload={"ok": True}))
    client = make_client(session, sleep=sleep)

    assert client.get_json("/repos/x/y") == {"ok": True}
    assert len(session.calls) == 2
    assert sleep.calls == [1.0]
    assert session.calls[1]["headers"]["Authorization"] == f"Bearer {TOKEN}"


def test_get_json_raises_api_error_after_exhausting_network_retries() -> None:
    sleep = FakeSleep()
    session = FakeSession(
        *[requests.exceptions.SSLError("UNEXPECTED_EOF_WHILE_READING") for _ in range(4)]
    )
    client = make_client(session, sleep=sleep)

    with pytest.raises(GitHubApiError) as excinfo:
        client.get_json("/repos/x/y")

    assert len(session.calls) == 4  # initial attempt + 3 retries
    assert sleep.calls == [1.0, 2.0, 4.0]
    assert excinfo.value.status_code is None
    assert "failed after 4 attempt(s)" in str(excinfo.value)
    assert "SSLError" in str(excinfo.value)
    assert TOKEN not in str(excinfo.value)
    assert TOKEN not in repr(excinfo.value)


def test_get_json_honors_zero_retries_for_network_errors() -> None:
    sleep = FakeSleep()
    session = FakeSession(requests.exceptions.ConnectionError("refused"))
    client = make_client(session, sleep=sleep, max_retries=0)

    with pytest.raises(GitHubApiError) as excinfo:
        client.get_json("/repos/x/y")

    assert len(session.calls) == 1
    assert sleep.calls == []
    assert "failed after 1 attempt(s)" in str(excinfo.value)


def test_get_json_does_not_retry_non_transient_request_errors() -> None:
    sleep = FakeSleep()
    session = FakeSession(requests.exceptions.InvalidURL("bad url"))
    client = make_client(session, sleep=sleep)

    with pytest.raises(requests.exceptions.InvalidURL):
        client.get_json("/repos/x/y")

    assert len(session.calls) == 1
    assert sleep.calls == []


def test_download_job_log_retries_transient_network_error() -> None:
    sleep = FakeSleep()
    encoded = "恢复后的日志\nPASS\n".encode("utf-8")
    session = FakeSession(
        requests.exceptions.SSLError("EOF occurred in violation of protocol"),
        FakeResponse(200, content=encoded, headers={"Content-Type": "text/plain"}),
    )
    client = make_client(session, sleep=sleep)

    assert client.download_job_log("sgl-project/sglang", 123) == "恢复后的日志\nPASS\n"
    assert len(session.calls) == 2
    assert sleep.calls == [1.0]


# --- download_job_log -------------------------------------------------------


def test_download_job_log_returns_utf8_text_and_follows_redirects() -> None:
    log_text = "测试日志\nPASS ✅\n"
    encoded = log_text.encode("utf-8")
    response = FakeResponse(
        200,
        content=encoded,
        text=encoded.decode("latin-1"),
        headers={"Content-Type": "text/plain"},
    )
    session = FakeSession(response)
    client = make_client(session)

    assert client.download_job_log("sgl-project/sglang", 123) == log_text

    call = session.calls[0]
    assert call["url"] == f"{API}/repos/sgl-project/sglang/actions/jobs/123/logs"
    assert call["allow_redirects"] is True
    assert call["headers"]["Accept"] == "application/vnd.github+json"
    assert call["headers"]["Authorization"] == f"Bearer {TOKEN}"


def test_download_job_log_raises_on_forbidden() -> None:
    sleep = FakeSleep()
    session = FakeSession(
        FakeResponse(403, payload={"message": "Resource not accessible by integration"})
    )

    with pytest.raises(GitHubApiError) as excinfo:
        make_client(session, sleep=sleep).download_job_log("sgl-project/sglang", 123)

    assert excinfo.value.status_code == 403
    assert len(session.calls) == 1
    assert sleep.calls == []
