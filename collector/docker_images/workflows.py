"""Fetch and parse the NPU Docker workflows (read-only).

The nightly and release workflow YAML files are read from the upstream
repository through the GitHub contents API (``?ref=main`` for the current
matrix; ``?ref=<release tag>`` for the workflow a release actually ran). The
parsed matrix supplies the expected image tags and the CI CANN/kernel facts;
``config/docker_images.yml`` remains the fallback when the API is unavailable.
"""

from __future__ import annotations

import base64
import itertools
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from collector.common.timeutil import UTC

_KERNEL_TAG_RE = re.compile(r"SGLANG_KERNEL_NPU_TAG\s*=\s*([0-9A-Za-z._-]+)")
_IMAGE_REPO_RE = re.compile(r"lmsysorg/sglang(?:-npu)?(?:-nightly)?")
_SCHEDULE_PREFIX_RE = re.compile(r"type=schedule,pattern=([A-Za-z0-9._-]+)")
_SAFE_REF_RE = re.compile(r"[^A-Za-z0-9._-]")

MATRIX_KEYS = ("cann_version", "device_type", "platform")


class WorkflowError(Exception):
    """Raised when a workflow file cannot be fetched or parsed."""


def workflow_api_path(repo: str, filename: str) -> str:
    return f"/repos/{repo.strip('/')}/contents/.github/workflows/{filename}"


def fetch_workflow_text(github: Any, repo: str, filename: str, ref: str = "main") -> str:
    """Fetch one workflow file as UTF-8 text via the GitHub contents API."""
    payload = github.get_json(workflow_api_path(repo, filename), params={"ref": ref})
    if isinstance(payload, str):
        return payload
    if isinstance(payload, dict) and payload.get("encoding") == "base64":
        content = payload.get("content")
        if isinstance(content, str):
            try:
                return base64.b64decode(content).decode("utf-8")
            except (ValueError, UnicodeDecodeError) as exc:
                raise WorkflowError(f"{filename}@{ref}: invalid base64 content") from exc
    raise WorkflowError(f"{filename}@{ref}: GitHub contents response has no base64 content")


def _cache_path(cache_dir: str | Path | None, filename: str, ref: str) -> Path | None:
    if cache_dir is None:
        return None
    safe_ref = _SAFE_REF_RE.sub("_", ref) or "ref"
    return Path(cache_dir) / "workflows" / f"{safe_ref}--{filename}.json"


def read_workflow_cache(
    cache_dir: str | Path | None, filename: str, ref: str
) -> dict[str, Any] | None:
    path = _cache_path(cache_dir, filename, ref)
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("text"), str):
        return None
    return data


def write_workflow_cache(
    cache_dir: str | Path | None,
    filename: str,
    ref: str,
    text: str,
    *,
    fetched_at: datetime | None = None,
) -> None:
    path = _cache_path(cache_dir, filename, ref)
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "file": filename,
        "ref": ref,
        "text": text,
        "fetched_at": (fetched_at or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "github",
    }
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def load_workflow(
    github: Any,
    repo: str,
    filename: str,
    ref: str = "main",
    *,
    cache_dir: str | Path | None = None,
    use_cache: bool = True,
    immutable: bool = False,
) -> dict[str, Any]:
    """Return ``{"text", "source", "ref", "file", "fetched_at", "error"}``.

    ``immutable=True`` (release tags) reuses a cached copy without fetching.
    Mutable refs (``main``) always refetch and fall back to any cache on error.
    """
    cached = read_workflow_cache(cache_dir, filename, ref) if use_cache else None
    if immutable and cached is not None:
        return {
            "text": cached["text"],
            "source": "cache",
            "ref": ref,
            "file": filename,
            "fetched_at": cached.get("fetched_at"),
            "error": None,
        }
    try:
        text = fetch_workflow_text(github, repo, filename, ref)
        fetched_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if use_cache:
            write_workflow_cache(cache_dir, filename, ref, text, fetched_at=datetime.now(UTC))
        return {
            "text": text,
            "source": "github",
            "ref": ref,
            "file": filename,
            "fetched_at": fetched_at,
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001 - surfaced as a warning/fallback
        if cached is not None:
            return {
                "text": cached["text"],
                "source": "cache",
                "ref": ref,
                "file": filename,
                "fetched_at": cached.get("fetched_at"),
                "error": f"{type(exc).__name__}: {str(exc)[:240]}",
            }
        raise WorkflowError(
            f"could not fetch {filename}@{ref}: {type(exc).__name__}: {str(exc)[:240]}"
        ) from exc


def parse_workflow(text: str, filename: str = "<workflow>") -> dict[str, Any]:
    """Parse one public NPU Docker workflow into its matrix facts."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise WorkflowError(f"{filename}: invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise WorkflowError(f"{filename}: workflow YAML is not a mapping")
    on_block = data.get("on", data.get(True))
    crons: list[str] = []
    triggers: dict[str, Any] = {}
    if isinstance(on_block, dict):
        schedule = on_block.get("schedule")
        if isinstance(schedule, list):
            crons = [str(item.get("cron")) for item in schedule if isinstance(item, dict) and item.get("cron")]
        triggers = {
            "schedule": bool(crons),
            "workflow_dispatch": "workflow_dispatch" in on_block,
            "pull_request": "pull_request" in on_block,
            "push": "push" in on_block,
        }
    elif isinstance(on_block, list):
        triggers = {str(name): True for name in on_block}
        triggers["schedule"] = "schedule" in triggers
    jobs = data.get("jobs")
    if not isinstance(jobs, dict):
        raise WorkflowError(f"{filename}: workflow has no jobs mapping")
    build = jobs.get("build")
    merge = jobs.get("merge")
    build_matrix = _matrix_entries(build, ("device_type", "cann_version", "platform"))
    merge_matrix = _matrix_entries(merge, ("cann_version", "device_type"))
    builds: list[dict[str, Any]] = []
    for entry in build_matrix:
        device = _text(entry.get("device_type"))
        cann = _text(entry.get("cann_version"))
        platform = _text(entry.get("platform"))
        if not device or not cann:
            continue
        builds.append(
            {
                "device": device,
                "cann": cann,
                "platform": platform or None,
                "runner": entry.get("runner"),
            }
        )
    merges: list[dict[str, Any]] = []
    for entry in merge_matrix:
        device = _text(entry.get("device_type"))
        cann = _text(entry.get("cann_version"))
        if device and cann:
            merges.append({"device": device, "cann": cann})
    cann_versions = _ordered_unique(
        [item["cann"] for item in builds] + [item["cann"] for item in merges]
    )
    devices = _ordered_unique([item["device"] for item in builds] + [item["device"] for item in merges])
    platforms = _ordered_unique([item["platform"] for item in builds if item["platform"]])
    kernel_match = _KERNEL_TAG_RE.search(text)
    repo_match = _IMAGE_REPO_RE.search(text)
    prefix_match = _SCHEDULE_PREFIX_RE.search(text)
    return {
        "file": filename,
        "name": data.get("name"),
        "crons": crons,
        "triggers": triggers,
        "build_matrix": builds,
        "merge_matrix": merges,
        "cann_versions": cann_versions,
        "devices": devices,
        "platforms": platforms,
        "kernel_tag": kernel_match.group(1) if kernel_match else None,
        "image_repo": repo_match.group(0) if repo_match else None,
        "schedule_prefix": prefix_match.group(1) if prefix_match else None,
        "per_platform_builds": bool(platforms),
        "has_merge": bool(merges) or bool(
            merge and isinstance(merge, dict)
        ),
    }


def _matrix_entries(job: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if not isinstance(job, dict):
        return []
    strategy = job.get("strategy")
    matrix = strategy.get("matrix") if isinstance(strategy, dict) else None
    if not isinstance(matrix, dict):
        return []
    entries: list[dict[str, Any]] = []
    include = matrix.get("include")
    if isinstance(include, list):
        for item in include:
            if not isinstance(item, dict):
                continue
            if all(key in item for key in keys):
                entries.append({key: item[key] for key in keys})
    lists: dict[str, list[Any]] = {}
    for key in keys:
        value = matrix.get(key)
        if isinstance(value, list) and value:
            lists[key] = value
    if lists:
        ordered = [key for key in keys if key in lists]
        for combo in itertools.product(*(lists[key] for key in ordered)):
            entry = dict(zip(ordered, combo))
            if entry not in entries:
                entries.append(entry)
    return entries


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return str(value).strip()


def _ordered_unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            out.append(value)
    return out


def workflow_url(repo: str, filename: str, ref: str | None = None) -> str:
    base = f"https://github.com/{repo}/actions/workflows/{filename}"
    if ref and ref != "main":
        base = f"https://github.com/{repo}/blob/{ref}/.github/workflows/{filename}"
    return base
