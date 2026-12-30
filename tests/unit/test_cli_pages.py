"""CLI wiring tests for the Coverage, Day-0 and NPU PRs collectors."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import collector.cli as cli
from collector.common.github import GitHubAuthError


def test_build_parser_accepts_new_page_targets() -> None:
    parser = cli.build_parser()

    coverage = parser.parse_args(["collect", "coverage", "--history-days", "30"])
    assert coverage.target == "coverage"
    assert coverage.config == "config/coverage.yml"
    assert coverage.site == "site"
    assert coverage.data == "data"
    assert coverage.history_days == 30

    day0 = parser.parse_args(
        ["collect", "day0", "--site", "s", "--data", "d", "--config", "c.yml"]
    )
    assert day0.target == "day0"
    assert (day0.site, day0.data, day0.config) == ("s", "d", "c.yml")

    prs = parser.parse_args(
        ["collect", "npu-prs", "--history-days", "7", "--no-upstream"]
    )
    assert prs.target == "npu-prs"
    assert prs.history_days == 7
    assert prs.no_upstream is True
    assert prs.config == "config/npu_prs.yml"


def test_main_collect_coverage_wires_service(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: dict[str, Any] = {}

    def fake_collect(client: Any, config: Any, site: Path, data: Path, now: Any, history_days: Any = None) -> dict[str, Any]:
        calls.update(client=client, config=config, site=site, data=data, now=now, history_days=history_days)
        return {
            "generated_at": "2026-12-24T12:00:00Z",
            "summary": {"headline_metric": "enabled", "headline_pct": 0.05},
            "rules": {"mapping": {"status": "configured"}, "excluded": {"status": "pending"}},
            "pending": ["EXCLUDED", "TIERS"],
            "degraded": False,
            "warnings": [],
        }

    monkeypatch.setattr(cli, "load_coverage_config", lambda path: {"config": str(path)})
    monkeypatch.setattr(cli, "collect_coverage", fake_collect)

    assert cli.main(["collect", "coverage", "--site", "s", "--data", "d", "--history-days", "30"]) == 0
    assert calls["client"] is None
    assert calls["config"] == {"config": str(Path("config/coverage.yml"))}
    assert calls["site"] == Path("s") and calls["data"] == Path("d")
    assert calls["history_days"] == 30
    payload = json.loads(capsys.readouterr().out)
    assert payload["target"] == "coverage"
    assert payload["summary"]["headline_metric"] == "enabled"
    assert payload["rules"] == {"mapping": "configured", "excluded": "pending"}


def test_main_collect_day0_wires_service(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: dict[str, Any] = {}

    def fake_collect(client: Any, config: Any, site: Path, data: Path, now: Any) -> dict[str, Any]:
        calls.update(client=client, config=config, site=site, data=data, now=now)
        return {
            "generated_at": "2026-12-24T12:00:00Z",
            "available": False,
            "pending": ["model_list", "workflows", "checkpoint_source"],
            "models": [],
            "degraded": False,
            "warnings": [],
        }

    monkeypatch.setattr(cli, "load_day0_config", lambda path: {"config": str(path)})
    monkeypatch.setattr(cli, "collect_day0", fake_collect)

    assert cli.main(["collect", "day0", "--site", "s", "--data", "d"]) == 0
    assert calls["client"] is None
    assert calls["site"] == Path("s") and calls["data"] == Path("d")
    payload = json.loads(capsys.readouterr().out)
    assert payload["target"] == "day0"
    assert payload["available"] is False
    assert payload["pending"] == ["model_list", "workflows", "checkpoint_source"]


def test_main_collect_npu_prs_wires_token_client_and_options(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, token: str, **kwargs: Any) -> None:
            calls["client_init"] = (token, kwargs)
            calls["client_obj"] = self

    def fake_collect(client: Any, config: Any, site: Path, data: Path, now: Any, history_days: Any = None, **kwargs: Any) -> dict[str, Any]:
        calls.update(
            client=client,
            config=config,
            site=site,
            data=data,
            now=now,
            history_days=history_days,
            **kwargs,
        )
        return {"days": 7, "merged": 2, "open": 1, "warnings": [], "degraded": False}

    monkeypatch.setattr(cli, "resolve_token", lambda: "test-token")
    monkeypatch.setattr(cli, "GitHubClient", FakeClient)
    monkeypatch.setattr(cli, "load_npu_prs_config", lambda path: {"config": str(path)})
    monkeypatch.setattr(cli, "collect_npu_prs", fake_collect)

    assert (
        cli.main(["collect", "npu-prs", "--site", "s", "--data", "d", "--history-days", "7", "--no-upstream"])
        == 0
    )
    assert calls["client"] is calls["client_obj"]
    assert calls["client_init"] == ("test-token", {"timeout": 60, "max_retries": 0})
    assert calls["history_days"] == 7
    assert calls["include_upstream"] is False
    payload = json.loads(capsys.readouterr().out)
    assert payload["merged"] == 2


def test_main_npu_prs_missing_token_returns_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail() -> str:
        raise GitHubAuthError("no token")

    monkeypatch.setattr(cli, "resolve_token", fail)
    assert cli.main(["collect", "npu-prs"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "no token" in captured.err


def test_main_coverage_failure_returns_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "load_coverage_config", lambda path: {"config": str(path)})

    def fail(*args: Any, **kwargs: Any) -> Any:
        raise ValueError("clone missing")

    monkeypatch.setattr(cli, "collect_coverage", fail)
    assert cli.main(["collect", "coverage"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "clone missing" in captured.err


def test_build_parser_accepts_docker_images_target() -> None:
    parser = cli.build_parser()
    args = parser.parse_args(
        ["collect", "docker-images", "--days", "7", "--releases-limit", "5"]
    )
    assert args.target == "docker-images"
    assert args.config == "config/docker_images.yml"
    assert (args.site, args.data) == ("site", "data")
    assert args.days == 7
    assert args.releases_limit == 5
    assert args.now is None


def test_main_collect_docker_images_wires_service_without_requiring_token(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: dict[str, Any] = {}

    def fake_collect(
        client: Any,
        config: Any,
        site: Path,
        data: Path,
        now: Any,
        history_days: Any = None,
        releases_limit: Any = None,
    ) -> dict[str, Any]:
        calls.update(
            client=client,
            config=config,
            site=site,
            data=data,
            now=now,
            history_days=history_days,
            releases_limit=releases_limit,
        )
        return {
            "target": "docker-images",
            "days": 7,
            "grid": {"failed": 1, "all_available": 6},
            "cann": {"latest_stable": "9.2.5", "ci_version": "9.2.0"},
            "warnings": [],
            "degraded": False,
        }

    def unexpected(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("docker-images must not require a GitHub token in the CLI")

    monkeypatch.setattr(cli, "resolve_token", unexpected)
    monkeypatch.setattr(cli, "load_docker_images_config", lambda path: {"config": str(path)})
    monkeypatch.setattr(cli, "collect_docker_images", fake_collect)

    code = cli.main(
        [
            "collect",
            "docker-images",
            "--site",
            "s",
            "--data",
            "d",
            "--config",
            "c.yml",
            "--days",
            "7",
            "--releases-limit",
            "5",
        ]
    )
    assert code == 0
    assert calls["client"] is None
    assert calls["config"] == {"config": "c.yml"}
    assert calls["site"] == Path("s") and calls["data"] == Path("d")
    assert calls["history_days"] == 7
    assert calls["releases_limit"] == 5
    payload = json.loads(capsys.readouterr().out)
    assert payload["target"] == "docker-images"
    assert payload["days"] == 7
    assert payload["cann"]["latest_stable"] == "9.2.5"


def test_main_docker_images_failure_returns_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "load_docker_images_config", lambda path: {"config": str(path)})

    def fail(*args: Any, **kwargs: Any) -> Any:
        raise ValueError("bad config")

    monkeypatch.setattr(cli, "collect_docker_images", fail)
    assert cli.main(["collect", "docker-images"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "bad config" in captured.err
