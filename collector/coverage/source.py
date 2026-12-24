"""Access to the local upstream sgl-project/sglang clone.

The Coverage collector never talks to GitHub for the snapshot: the business
decision is to parse a fixed, recorded sglang commit from the local clone under
``data/cache/sglang`` (config ``source.cache_path``). This module validates the
clone, records its ``HEAD`` commit, lists the files to parse, and provides a
small ``git`` runner for the history collector.

Failures are loud and actionable (:class:`CoverageSourceError`): a missing
clone, a missing upstream AST registry module, or a failed ``git`` call raises
with the exact path/command so the collector never publishes empty/fake data.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from collector.coverage.config import SourceConfig


class CoverageSourceError(RuntimeError):
    """Raised when the sglang clone or its expected layout is unavailable."""


@dataclass(frozen=True)
class SourceRepo:
    """A validated sglang clone at a recorded commit."""

    root: Path
    repo: str
    commit: str
    remote: str
    registered_dir: str
    multimodal_gen_dir: str
    ci_register_path: str
    dirty: bool = False


def open_source(config: SourceConfig) -> SourceRepo:
    """Validate ``config.cache_path`` and return a :class:`SourceRepo`.

    Raises:
        CoverageSourceError: if the clone directory, its ``.git`` metadata, the
            registered-test directory, the multimodal_gen test directory or the
            upstream ``ci_register.py`` module is missing, or ``git`` cannot
            report ``HEAD``. The message tells the operator which path is
            missing and how the clone is expected to be prepared.
    """
    root = Path(config.cache_path)
    if not root.is_dir():
        raise CoverageSourceError(
            f"sglang clone not found at {root}; prepare the cached clone "
            f"(e.g. git clone --filter=blob:none --depth ... into {config.cache_path}) "
            "or point source.cache_path in config/coverage.yml at an existing clone"
        )
    if not (root / ".git").exists():
        raise CoverageSourceError(
            f"{root} exists but is not a git clone (missing .git); the Coverage "
            "collector records source.commit from the clone and needs history "
            "for Trends/Recently Added"
        )
    if shutil.which("git") is None:
        raise CoverageSourceError(
            "git executable not found on PATH; it is required to record the "
            "sglang source commit and backfill Coverage history"
        )
    registered_dir = root / config.registered_dir
    if not registered_dir.is_dir():
        raise CoverageSourceError(
            f"registered test directory not found: {registered_dir} "
            f"(expected upstream sglang/{config.registered_dir})"
        )
    mm_dir = root / config.multimodal_gen_dir
    if not mm_dir.is_dir():
        raise CoverageSourceError(
            f"multimodal_gen test directory not found: {mm_dir} "
            f"(expected upstream sglang/{config.multimodal_gen_dir})"
        )
    ci_register = root / config.ci_register_path
    if not ci_register.is_file():
        raise CoverageSourceError(
            f"upstream AST registry module not found: {ci_register} "
            f"(expected sglang/{config.ci_register_path}); Coverage parses "
            "registrations with the clone's own ci_register.py"
        )

    commit = run_git(root, ["rev-parse", "HEAD"]).strip()
    if not commit:
        raise CoverageSourceError(f"git rev-parse HEAD returned empty for {root}")
    # Ignore file-mode-only differences: on Windows/WSL cross-mounted clones the
    # executable bit is not visible, which would otherwise report clean tracked
    # files as modified and degrade every snapshot.
    dirty = bool(
        run_git(
            root,
            [
                "-c",
                "core.filemode=false",
                "status",
                "--porcelain",
                "--",
                config.registered_dir,
                config.multimodal_gen_dir,
            ],
        ).strip()
    )
    return SourceRepo(
        root=root,
        repo=config.repo,
        commit=commit,
        remote=config.remote,
        registered_dir=config.registered_dir,
        multimodal_gen_dir=config.multimodal_gen_dir,
        ci_register_path=config.ci_register_path,
        dirty=dirty,
    )


def list_registered_files(source: SourceRepo) -> list[str]:
    """Return repo-relative POSIX paths of every ``*.py`` under ``test/registered``."""
    base = source.root / source.registered_dir
    return sorted(
        path.relative_to(source.root).as_posix()
        for path in base.rglob("*.py")
        if path.is_file()
    )


def list_mm_gen_files(source: SourceRepo) -> list[str]:
    """Return repo-relative POSIX paths of every ``test_*.py`` under mm_gen test."""
    base = source.root / source.multimodal_gen_dir
    return sorted(
        path.relative_to(source.root).as_posix()
        for path in base.glob("**/test_*.py")
        if path.is_file()
    )


def read_source_file(source: SourceRepo, rel_path: str) -> str:
    """Read one repo-relative text file from the clone (UTF-8)."""
    path = source.root / rel_path
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise CoverageSourceError(f"cannot read {path}: {exc}") from exc


def run_git(
    root: Path,
    args: list[str],
    *,
    timeout: int = 120,
    stdin_text: str | None = None,
    check: bool = True,
    env: Mapping[str, str] | None = None,
) -> str:
    """Run ``git -C root ...`` and return stdout as UTF-8 text.

    Raises:
        CoverageSourceError: if git is unavailable, times out, or exits non-zero
            (when ``check`` is true). The error includes the git subcommand and
            trimmed stderr so the operator can act on it.
    """
    command = ["git", "-C", str(root), *args]
    full_env = None if env is None else {**os.environ, **env}
    try:
        completed = subprocess.run(
            command,
            input=stdin_text,
            env=full_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise CoverageSourceError("git executable not found on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise CoverageSourceError(
            f"git {' '.join(args[:3])} timed out after {timeout}s in {root}"
        ) from exc
    if check and completed.returncode != 0:
        stderr = completed.stderr.strip().splitlines()
        detail = stderr[-1] if stderr else f"exit code {completed.returncode}"
        raise CoverageSourceError(
            f"git {' '.join(args[:3])} failed in {root}: {detail}"
        )
    return completed.stdout
