"""Docker Images fixture collection helper.

Default run: ``now = 2026-12-30T09:40:00Z``, ``history_days = 3`` — the grid is
2026-12-28 (success), 2026-12-29 (failure) and 2026-12-30 (not run yet).
Docker Hub/current tags, runs/jobs, releases and CANN pages come from
``tests/fixtures/docker-images`` through the fakes in ``support.py``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from collector.common.timeutil import parse_utc
from collector.docker_images import collect_docker_images
from collector.docker_images.config import DockerImagesConfig, load_config

from .support import FIXTURES, NOW, FakeCannSession, FakeDockerHub, FakeGitHub

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = REPO_ROOT / "config" / "docker_images.yml"
DEFAULT_NOW = parse_utc(NOW)


def api_dir(tmp_path: Path) -> Path:
    return tmp_path / "site" / "api" / "docker-images"


def run_collect(
    tmp_path: Path,
    *,
    now: Any = DEFAULT_NOW,
    history_days: int = 3,
    releases_limit: int = 10,
    github: Any = None,
    hub: Any = None,
    cann_session: Any = None,
    use_cache: bool = True,
    config: DockerImagesConfig | None = None,
) -> dict[str, Any]:
    cfg = config or load_config(CONFIG_PATH)
    gh = github if github is not None else FakeGitHub.from_fixtures()
    dockerhub = hub if hub is not None else FakeDockerHub()
    session = cann_session if cann_session is not None else FakeCannSession()
    site = tmp_path / "site"
    data = tmp_path / "data"
    summary = collect_docker_images(
        gh,
        cfg,
        site,
        data,
        now,
        history_days=history_days,
        releases_limit=releases_limit,
        use_cache=use_cache,
        dockerhub_client=dockerhub,
        cann_session=session,
    )
    out = api_dir(tmp_path)
    result = {
        "summary": summary,
        "status": json.loads((out / "status.json").read_text(encoding="utf-8")),
        "releases": json.loads((out / "releases.json").read_text(encoding="utf-8")),
        "cann": json.loads((out / "cann.json").read_text(encoding="utf-8")),
        "site": site,
        "data": data,
        "github": gh,
        "hub": dockerhub,
        "cann_session": session,
    }
    return result


def day(status: dict[str, Any], date: str) -> dict[str, Any]:
    for item in status["days"]:
        if item["date"] == date:
            return item
    raise KeyError(date)


def release(doc: dict[str, Any], tag: str) -> dict[str, Any]:
    for item in doc["releases"]:
        if item["tag"] == tag:
            return item
    raise KeyError(tag)


__all__ = [
    "CONFIG_PATH",
    "DEFAULT_NOW",
    "FIXTURES",
    "api_dir",
    "day",
    "release",
    "run_collect",
]
