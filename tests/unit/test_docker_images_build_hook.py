"""The build_site Docker Images hook runs only in GitHub Actions and is best-effort."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from scripts import build_site as build_site_module
from scripts.build_site import build_site, load_app_config

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
APP_CONFIG = REPO_ROOT / "config" / "app.yml"


def test_build_hook_runs_docker_collector_only_in_github_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        calls.append(list(command))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(build_site_module.subprocess, "run", fake_run)
    site_dir = tmp_path / "site"
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG))
    assert (site_dir / "docker-images" / "index.html").is_file()
    docker_calls = [command for command in calls if "docker-images" in command]
    assert len(docker_calls) == 1
    command = docker_calls[0]
    assert command[:4] == [sys.executable, "-m", "collector.cli", "collect"]
    assert command[4:] == [
        "docker-images",
        "--site",
        str(site_dir),
        "--data",
        "data",
    ]
    # The Docker hook runs before the AI-report sync (the only other Actions-only subprocess).
    assert calls[0][4] == "docker-images"


def test_build_hook_is_best_effort_when_collector_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        raise subprocess.TimeoutExpired(command, 1)

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(build_site_module.subprocess, "run", boom)
    site_dir = tmp_path / "site"
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG))
    assert (site_dir / "docker-images" / "index.html").is_file()
    assert (site_dir / "index.html").is_file()


def test_build_hook_does_not_run_under_pytest_even_in_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    called: list[Any] = []
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "test_build_hook_does_not_run_under_pytest_even_in_actions")
    monkeypatch.setattr(build_site_module.subprocess, "run", lambda *a, **k: called.append((a, k)))
    build_site(WEB_DIR, tmp_path / "site", load_app_config(APP_CONFIG))
    # The pre-existing AI-report sync may still run under Actions; the Docker
    # collector must not.
    assert not any("docker-images" in " ".join(str(part) for part in call[0]) for call in called)


def test_build_hook_does_not_run_outside_github_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    called: list[Any] = []
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(build_site_module.subprocess, "run", lambda *a, **k: called.append((a, k)))
    site_dir = tmp_path / "site"
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG))
    assert called == []
    assert (site_dir / "docker-images" / "index.html").is_file()
