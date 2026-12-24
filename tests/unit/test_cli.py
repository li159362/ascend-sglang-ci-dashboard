"""Tests for the collector CLI (``python -m collector.cli collect nightly-ci``)."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import collector.cli as cli
from collector.cli import build_parser, main
from collector.common.github import GitHubAuthError
from collector.common.timeutil import UTC, parse_utc
from collector.nightly_ci.config import NightlyConfig, load_config
from collector.nightly_ci.service import CollectSummary

REPO_ROOT = Path(__file__).resolve().parents[2]
REPO_CONFIG = REPO_ROOT / "config" / "nightly_ci.yml"


def read_status(site: Path, days: int) -> dict[str, Any]:
    path = site / "api" / "nightly-ci" / f"status-days-{days}.json"
    return json.loads(path.read_text(encoding="utf-8"))


class EmptyGitHubClient:
    """Fake client returning no runs/jobs for the CLI-to-service wiring test."""

    def __init__(self, token: str) -> None:
        self.token = token
        self.paths: list[str] = []

    def get_paginated(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        per_page: int = 100,
    ) -> list[dict[str, Any]]:
        self.paths.append(path)
        return []

    def download_job_log(self, repo: str, job_id: int) -> str:
        raise AssertionError("no logs should be downloaded when there are no runs")


def make_summary(**overrides: Any) -> CollectSummary:
    values: dict[str, Any] = {
        "lines": ["npu_nightly", "npu_image"],
        "runs": 2,
        "jobs": 11,
        "logs_fetched": 4,
        "logs_cached": 0,
        "log_errors": 0,
        "warnings": [],
        "degraded": False,
        "windows": [7, 14],
    }
    values.update(overrides)
    return CollectSummary(**values)


def summary_payload(summary: CollectSummary) -> dict[str, Any]:
    return {
        "lines": list(summary.lines),
        "runs": summary.runs,
        "jobs": summary.jobs,
        "logs_fetched": summary.logs_fetched,
        "logs_cached": summary.logs_cached,
        "log_errors": summary.log_errors,
        "warnings": list(summary.warnings),
        "degraded": summary.degraded,
        "windows": list(summary.windows),
    }


def patch_collect_run(
    monkeypatch: pytest.MonkeyPatch, summary: CollectSummary
) -> tuple[dict[str, Any], NightlyConfig]:
    """Patch token/client/config/collection collaborators and record calls."""
    calls: dict[str, Any] = {}
    config = load_config(REPO_CONFIG)

    class FakeClient:
        def __init__(self, token: str) -> None:
            calls["token"] = token
            calls["client"] = self

    def fake_load_config(path: Any) -> NightlyConfig:
        calls["config_path"] = path
        return config

    def fake_collect(
        client: Any,
        config_arg: Any,
        site_dir: Any,
        data_dir: Any,
        now: Any,
        backfill_days: int | None = None,
        max_workers: int | None = None,
        max_log_jobs: int | None = None,
    ) -> CollectSummary:
        calls.update(
            client=client,
            config=config_arg,
            site_dir=site_dir,
            data_dir=data_dir,
            now=now,
            backfill_days=backfill_days,
            max_workers=max_workers,
            max_log_jobs=max_log_jobs,
        )
        return summary

    monkeypatch.setattr(cli, "resolve_token", lambda: "test-token")
    monkeypatch.setattr(cli, "GitHubClient", FakeClient)
    monkeypatch.setattr(cli, "load_config", fake_load_config)
    monkeypatch.setattr(cli, "collect_nightly", fake_collect)
    return calls, config


# --- parser ------------------------------------------------------------------


def test_build_parser_nightly_ci_defaults() -> None:
    args = build_parser().parse_args(["collect", "nightly-ci"])

    assert args.site == "site"
    assert args.data == "data"
    assert args.config == "config/nightly_ci.yml"
    assert args.days is None
    assert args.now is None
    assert args.max_workers is None
    assert args.max_log_jobs is None


def test_build_parser_nightly_ci_overrides() -> None:
    args = build_parser().parse_args(
        [
            "collect",
            "nightly-ci",
            "--site",
            "out/site",
            "--data",
            "out/data",
            "--config",
            "custom/nightly_ci.yml",
            "--days",
            "2",
            "--now",
            "2026-12-24T12:00:00Z",
            "--max-workers",
            "5",
            "--max-log-jobs",
            "6",
        ]
    )

    assert args.site == "out/site"
    assert args.data == "out/data"
    assert args.config == "custom/nightly_ci.yml"
    assert args.days == 2
    assert args.now == "2026-12-24T12:00:00Z"
    assert isinstance(args.days, int)
    assert args.max_workers == 5
    assert isinstance(args.max_workers, int)
    assert args.max_log_jobs == 6
    assert isinstance(args.max_log_jobs, int)


# --- success path ------------------------------------------------------------


def test_main_collects_and_prints_summary_with_overrides(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = make_summary(
        lines=["npu_nightly"],
        runs=1,
        jobs=9,
        logs_fetched=2,
        logs_cached=1,
        windows=[7, 14],
    )
    calls, config = patch_collect_run(monkeypatch, summary)

    code = main(
        [
            "collect",
            "nightly-ci",
            "--site",
            "out/site",
            "--data",
            "out/data",
            "--config",
            "custom/nightly_ci.yml",
            "--days",
            "2",
            "--now",
            "2026-12-24T12:00:00Z",
            "--max-workers",
            "5",
            "--max-log-jobs",
            "6",
        ]
    )

    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert json.loads(captured.out) == summary_payload(summary)
    assert calls["token"] == "test-token"
    assert calls["client"] is not None
    assert calls["config"] is config
    assert calls["config_path"] == Path("custom/nightly_ci.yml")
    assert calls["site_dir"] == Path("out/site")
    assert calls["data_dir"] == Path("out/data")
    assert calls["now"] == parse_utc("2026-12-24T12:00:00Z")
    assert calls["now"].utcoffset() == timedelta(0)
    assert calls["backfill_days"] == 2
    assert calls["max_workers"] == 5
    assert calls["max_log_jobs"] == 6


def test_main_defaults_use_site_data_config_and_current_utc_time(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = make_summary()
    calls, config = patch_collect_run(monkeypatch, summary)

    before = datetime.now(UTC)
    code = main(["collect", "nightly-ci"])
    after = datetime.now(UTC)

    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert json.loads(captured.out) == summary_payload(summary)
    assert calls["config"] is config
    assert calls["config_path"] == Path("config/nightly_ci.yml")
    assert calls["site_dir"] == Path("site")
    assert calls["data_dir"] == Path("data")
    assert calls["backfill_days"] is None
    assert calls["max_workers"] is None
    assert calls["max_log_jobs"] is None
    now = calls["now"]
    assert isinstance(now, datetime)
    assert now.tzinfo == UTC
    assert before <= now <= after


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-24T12:00:00Z", "2026-12-24T12:00:00Z"),
        ("2026-12-25T00:00:00+08:00", "2026-12-24T16:00:00Z"),
        # A naive ISO timestamp is interpreted as UTC, never as host-local time.
        ("2026-12-24T12:00:00", "2026-12-24T12:00:00Z"),
    ],
)
def test_main_now_parses_iso_timestamps_as_utc(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    value: str,
    expected: str,
) -> None:
    calls, _ = patch_collect_run(monkeypatch, make_summary())

    code = main(["collect", "nightly-ci", "--now", value])

    assert code == 0
    capsys.readouterr()
    assert calls["now"] == parse_utc(expected)
    assert calls["now"].tzinfo == UTC


def test_main_returns_0_for_degraded_summary_with_warnings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    warnings = [
        {
            "code": "LOG_FETCH_FAILED",
            "message": "Failed to fetch log for job 14000000002 ...",
            "source": "npu_nightly",
            "at": "2026-12-24T12:00:00Z",
        }
    ]
    summary = make_summary(log_errors=1, warnings=warnings, degraded=True)
    patch_collect_run(monkeypatch, summary)

    code = main(
        ["collect", "nightly-ci", "--now", "2026-12-24T12:00:00Z"]
    )

    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["degraded"] is True
    assert payload["log_errors"] == 1
    assert payload["warnings"] == warnings


# --- error paths -------------------------------------------------------------


def test_main_missing_token_prints_error_and_returns_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def missing_token() -> str:
        raise GitHubAuthError(
            "No GitHub token found; set GITHUB_TOKEN or GH_TOKEN, or run "
            "`gh auth login`"
        )

    def unexpected(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("collection must not start without a token")

    monkeypatch.setattr(cli, "resolve_token", missing_token)
    monkeypatch.setattr(cli, "GitHubClient", unexpected)
    monkeypatch.setattr(cli, "load_config", unexpected)
    monkeypatch.setattr(cli, "collect_nightly", unexpected)

    code = main(["collect", "nightly-ci"])

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err.startswith("error:")
    assert "No GitHub token found" in captured.err


def test_main_collection_failure_prints_error_and_returns_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls, _ = patch_collect_run(monkeypatch, make_summary())

    def failing_collect(*args: Any, **kwargs: Any) -> CollectSummary:
        raise RuntimeError("collection exploded")

    monkeypatch.setattr(cli, "collect_nightly", failing_collect)

    code = main(["collect", "nightly-ci"])

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err.startswith("error:")
    assert "collection exploded" in captured.err
    # The token and config were resolved before collection failed.
    assert calls["token"] == "test-token"


def test_main_config_failure_prints_error_and_returns_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    collected: list[Any] = []

    def bad_config(path: Any) -> NightlyConfig:
        raise ValueError(f"bad config: {path}")

    monkeypatch.setattr(cli, "resolve_token", lambda: "test-token")
    monkeypatch.setattr(cli, "GitHubClient", lambda token: object())
    monkeypatch.setattr(cli, "load_config", bad_config)
    monkeypatch.setattr(
        cli, "collect_nightly", lambda *args, **kwargs: collected.append(args)
    )

    code = main(["collect", "nightly-ci", "--config", "missing.yml"])

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err.startswith("error:")
    assert "bad config" in captured.err
    assert collected == []


def test_main_invalid_now_prints_error_and_returns_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    collected: list[Any] = []

    def unexpected(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("must not run before --now is validated")

    monkeypatch.setattr(cli, "resolve_token", lambda: "test-token")
    monkeypatch.setattr(cli, "GitHubClient", unexpected)
    monkeypatch.setattr(cli, "load_config", unexpected)
    monkeypatch.setattr(
        cli, "collect_nightly", lambda *args, **kwargs: collected.append(args)
    )

    code = main(
        ["collect", "nightly-ci", "--now", "not-a-timestamp"]
    )

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err.startswith("error:")
    assert "not-a-timestamp" in captured.err
    assert collected == []


def test_main_days_override_is_published_in_effective_status_config(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    clients: list[EmptyGitHubClient] = []

    def make_client(token: str) -> EmptyGitHubClient:
        client = EmptyGitHubClient(token)
        clients.append(client)
        return client

    monkeypatch.setattr(cli, "resolve_token", lambda: "test-token")
    monkeypatch.setattr(cli, "GitHubClient", make_client)

    common = [
        "collect",
        "nightly-ci",
        "--config",
        str(REPO_CONFIG),
        "--now",
        "2026-12-24T12:00:00Z",
    ]

    # Without --days the config file's backfill_days (14) is published.
    default_site = tmp_path / "default-site"
    code = main(
        common
        + [
            "--site",
            str(default_site),
            "--data",
            str(tmp_path / "default-data"),
        ]
    )
    assert code == 0
    default_output = capsys.readouterr()
    assert default_output.err == ""
    default_summary = json.loads(default_output.out)
    assert default_summary["windows"] == [7, 14]
    assert default_summary["runs"] == 0
    assert default_summary["degraded"] is False
    for days in (7, 14):
        status = read_status(default_site, days)
        assert status["config"]["backfill_days"] == 14
        assert status["config"]["windows"] == [7, 14]
        assert status["days"] == days
        assert status["generated_at"] == "2026-12-24T12:00:00Z"
        assert status["degraded"] is False
        assert status["warnings"] == []

    # --days 2 is reflected in the published effective config of both windows.
    site = tmp_path / "site"
    code = main(
        common
        + [
            "--site",
            str(site),
            "--data",
            str(tmp_path / "data"),
            "--days",
            "2",
        ]
    )
    assert code == 0
    output = capsys.readouterr()
    assert output.err == ""
    summary = json.loads(output.out)
    assert summary["windows"] == [7, 14]
    assert summary["runs"] == 0
    assert summary["degraded"] is False
    for days in (7, 14):
        status = read_status(site, days)
        assert status["config"] == {
            "windows": [7, 14],
            "backfill_days": 2,
            "file_level_recent_days": 7,
            "log_max_workers": 3,
            "events": ["schedule"],
        }
        assert status["days"] == days
        assert status["generated_at"] == "2026-12-24T12:00:00Z"
    assert [client.token for client in clients] == ["test-token", "test-token"]
    assert all(client.paths for client in clients)


# --- module entry point ------------------------------------------------------


def test_python_m_collector_cli_help_works() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "collector.cli", "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "collect" in result.stdout
    assert "nightly-ci" in result.stdout
    assert result.stderr == ""

    sub_result = subprocess.run(
        [sys.executable, "-m", "collector.cli", "collect", "nightly-ci", "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert sub_result.returncode == 0, sub_result.stderr
    for flag in (
        "--site",
        "--data",
        "--config",
        "--days",
        "--now",
        "--max-workers",
        "--max-log-jobs",
    ):
        assert flag in sub_result.stdout
    assert sub_result.stderr == ""
