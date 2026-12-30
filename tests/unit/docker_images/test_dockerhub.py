"""Docker Hub public tag reader tests."""

from __future__ import annotations

from datetime import datetime

import pytest
import requests

from collector.common.timeutil import parse_utc
from collector.docker_images.dockerhub import (
    DockerHubClient,
    DockerHubError,
    parse_hub_payload,
    tag_platforms,
)
from tests.unit.docker_images.support import fixture_json

NOW = parse_utc("2026-12-30T09:40:00Z")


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


def test_parse_hub_payload_real_nightly_fixture() -> None:
    payload = parse_hub_payload(fixture_json("hub-nightly.json"), "lmsysorg/sglang-npu-nightly", NOW)
    assert payload["repo"] == "lmsysorg/sglang-npu-nightly"
    assert payload["available"] is True
    assert payload["fetched_at"] == "2026-12-30T09:40:00Z"
    assert payload["count"] == 6
    tags = payload["tags"]
    assert set(tags) == {
        "main-cann9.2.0-a3-amd64",
        "main-cann9.2.0-a3",
        "main-cann9.2.0-950",
        "main-cann9.2.0-950-amd64",
        "main-cann9.2.0-a3-arm64",
        "main-cann9.2.0-950-arm64",
    }
    assert tags["main-cann9.2.0-a3"]["last_updated"] == "2026-12-28T14:34:50.719239Z"
    assert tags["main-cann9.2.0-a3-amd64"]["last_updated"] == "2026-12-29T14:27:04.847146Z"
    assert tag_platforms(tags["main-cann9.2.0-a3"]) == ["amd64", "arm64"]
    assert tag_platforms(tags["main-cann9.2.0-a3-amd64"]) == ["amd64"]
    assert tag_platforms(None) == []
    assert tags["main-cann9.2.0-a3"]["images"][0]["architecture"] == "amd64"


def test_parse_hub_payload_rejects_bad_shapes() -> None:
    with pytest.raises(DockerHubError, match="not an object"):
        parse_hub_payload([], "o/r", NOW)
    with pytest.raises(DockerHubError, match="no results list"):
        parse_hub_payload({"results": "nope"}, "o/r", NOW)
    payload = parse_hub_payload({"results": [{"name": ""}, "bad", {"name": "x", "images": "bad"}]}, "o/r", NOW)
    assert set(payload["tags"]) == {"x"}
    assert payload["tags"]["x"]["images"] == []


def test_client_fetches_and_normalizes() -> None:
    session = Session([Response(200, fixture_json("hub-release.json"))])
    client = DockerHubClient(session=session, sleep=lambda seconds: None)
    result = client.fetch_tags("lmsysorg/sglang-npu", page_size=50, now=NOW)
    assert result["count"] == 6
    assert "v1.0.1-cann9.2.0-a3" in result["tags"]
    url, kwargs = session.calls[0]
    assert url == "https://hub.docker.com/v2/repositories/lmsysorg/sglang-npu/tags"
    assert kwargs["params"] == {"page_size": 50, "ordering": "last_updated"}
    assert "Authorization" not in kwargs["headers"]


def test_client_errors_and_retries() -> None:
    client = DockerHubClient(session=Session([Response(500, {})]), sleep=lambda seconds: None)
    with pytest.raises(DockerHubError, match="HTTP 500"):
        client.fetch_tags("lmsysorg/sglang-npu", now=NOW)

    retry = DockerHubClient(
        session=Session([Response(502, {}), Response(200, fixture_json("hub-release.json"))]),
        sleep=lambda seconds: None,
    )
    assert retry.fetch_tags("lmsysorg/sglang-npu", now=NOW)["count"] == 6

    transient = DockerHubClient(
        session=Session(
            [
                requests.exceptions.ConnectionError("reset"),
                Response(200, fixture_json("hub-release.json")),
            ]
        ),
        sleep=lambda seconds: None,
    )
    assert transient.fetch_tags("lmsysorg/sglang-npu", now=NOW)["count"] == 6

    exhausted = DockerHubClient(
        session=Session([requests.exceptions.Timeout("slow"), requests.exceptions.Timeout("slow")]),
        sleep=lambda seconds: None,
    )
    with pytest.raises(DockerHubError, match="failed"):
        exhausted.fetch_tags("lmsysorg/sglang-npu", now=NOW)

    bad_json = DockerHubClient(session=Session([Response(200, None, json_error=True)]), sleep=lambda seconds: None)
    with pytest.raises(DockerHubError, match="invalid JSON"):
        bad_json.fetch_tags("lmsysorg/sglang-npu", now=NOW)

    with pytest.raises(DockerHubError, match="invalid Docker Hub repository"):
        client.fetch_tags("nope", now=NOW)


def test_client_retry_is_configurable() -> None:
    with pytest.raises(ValueError):
        DockerHubClient(max_retries=-1)
    client = DockerHubClient(session=Session([Response(502, {})]), max_retries=0, sleep=lambda seconds: None)
    with pytest.raises(DockerHubError, match="HTTP 502"):
        client.fetch_tags("lmsysorg/sglang-npu", now=NOW)
