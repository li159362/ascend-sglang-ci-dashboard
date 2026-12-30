"""Release image comparison for the Docker Images page.

Each recent SGLang release is compared with **its own tag's workflow matrix**:

* the current tags of ``lmsysorg/sglang-npu`` are matched against
  ``<tag>-cann<cann>-<device>`` (manifest) and ``...-<platform>`` (platform
  detail);
* v1.0.1 onward builds to ``lmsysorg/sglang-npu``; before v1.0.1 the NPU
  release workflow built to ``lmsysorg/sglang``. The workflow file at the
  release tag is read (and cached) to tell the two apart, so an older release
  is ``unknown`` here rather than falsely ``missing``;
* an expected tag that is absent while the build succeeded is ``missing``
  (Docker Hub only lists current tags; the tag may have been removed or
  overwritten). A failed run makes it ``failed``; no run is ``not_run``.

No business-required release set is applied: ``expected`` is the workflow
matrix at that release tag, and the rule slot stays pending.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Callable

from collector.common.timeutil import SHANGHAI

from . import export
from .infer import (
    FAILURE_CONCLUSIONS,
    NO_VERDICT_CONCLUSIONS,
    SUCCESS_CONCLUSIONS,
    local_date,
    local_day,
    normalize_run,
    parse_ts,
    run_is_complete,
)

_RELEASE_TAG_RE = re.compile(r"^v(\d+\.\d+\.\d+.*)$")
_RELEASE_TAG_IMAGE_RE = re.compile(
    r"^v(?P<version>.+?)-cann(?P<cann>\d+(?:\.\d+)+(?:-(?:alpha|beta|rc)[0-9A-Za-z.\-]*)?)"
    r"-(?P<device>[A-Za-z0-9_]+)(?:-(?P<platform>amd64|arm64))?$"
)
_DEVICE_LABELS = {"a3": "A3", "950": "950", "910b": "910B", "a2": "A2", "a5": "A5"}


def device_label(device: str) -> str:
    return _DEVICE_LABELS.get(str(device).lower(), str(device))


def is_release_tag(tag: str) -> bool:
    return bool(_RELEASE_TAG_RE.match(str(tag or "")))


def normalize_release(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a GitHub release object (or a run-derived fallback)."""
    tag = str(raw.get("tag_name") or raw.get("tag") or "").strip()
    version = tag[1:] if tag.startswith("v") else tag
    return {
        "tag": tag,
        "version": version,
        "released_at": raw.get("published_at") or raw.get("created_at") or raw.get("released_at"),
        "release_url": raw.get("html_url") or raw.get("release_url")
        or f"https://github.com/sgl-project/sglang/releases/tag/{tag}",
        "prerelease": bool(raw.get("prerelease", False)),
        "source": raw.get("source") or "github_releases",
    }


def release_runs_by_tag(runs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Map a release tag to its newest tag-push workflow run."""
    mapping: dict[str, dict[str, Any]] = {}
    ordered = sorted(runs, key=lambda run: str(run.get("created_at") or ""), reverse=True)
    for run in ordered:
        if run.get("event") != "push":
            continue
        tag = str(run.get("head_branch") or "").strip()
        if is_release_tag(tag) and tag not in mapping:
            mapping[tag] = run
    return mapping


def parse_release_tags(tag: str, tags: dict[str, Any] | None) -> dict[str, Any]:
    """Extract manifest/platform tags for one release from current Docker Hub tags."""
    manifests: dict[str, dict[str, Any]] = {}
    platforms: dict[str, dict[str, dict[str, Any]]] = {}
    cann_versions: set[str] = set()
    for name, tag_obj in (tags or {}).items():
        match = _RELEASE_TAG_IMAGE_RE.match(str(name))
        if not match or match.group("version") != tag.lstrip("v"):
            continue
        cann = match.group("cann")
        device = match.group("device")
        platform = match.group("platform")
        cann_versions.add(cann)
        if platform:
            platforms.setdefault(device, {})[platform] = {"tag": name, **tag_obj}
        else:
            manifests[device] = {"tag": name, **tag_obj}
    return {
        "manifests": manifests,
        "platforms": platforms,
        "cann_versions": sorted(cann_versions),
        "cann": sorted(cann_versions)[0] if len(cann_versions) == 1 else None,
        "devices": sorted(manifests) + sorted(d for d in platforms if d not in manifests),
    }


def _run_summary(run: dict[str, Any] | None) -> dict[str, Any] | None:
    if not run:
        return None
    return {
        "id": run.get("id"),
        "run_number": run.get("run_number"),
        "status": run.get("status"),
        "conclusion": run.get("conclusion"),
        "event": run.get("event"),
        "created_at": run.get("created_at"),
        "html_url": run.get("html_url"),
        "head_branch": run.get("head_branch"),
        "actor": run.get("actor"),
    }


def _device_platforms(
    *,
    device: str,
    actual: dict[str, Any],
    expected_cann: str | None,
    tag: str,
    platforms: tuple[str, ...],
    tags_available: bool,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    actual_platforms = (actual.get("platforms") or {}).get(device, {})
    for platform in platforms:
        actual_tag = actual_platforms.get(platform)
        platform_tag = (
            f"{tag}-cann{expected_cann}-{device}-{platform}" if expected_cann else None
        )
        if actual_tag:
            out[platform] = {
                "platform": platform,
                "tag": actual_tag.get("tag"),
                "status": "available",
                "provenance": "tag",
                "tag_last_updated": actual_tag.get("last_updated"),
                "digest": actual_tag.get("digest"),
                "reason": "Docker Hub tag present",
            }
        else:
            out[platform] = {
                "platform": platform,
                "tag": platform_tag,
                "status": "unknown" if not tags_available else "missing",
                "provenance": "none",
                "tag_last_updated": None,
                "digest": None,
                "reason": (
                    "Docker Hub tags unavailable"
                    if not tags_available
                    else "platform tag not among Docker Hub's current tags"
                ),
            }
    return out


def build_releases_rows(
    *,
    repo: str,
    release_repo: str,
    release_entries: list[dict[str, Any]],
    release_runs: list[dict[str, Any]],
    release_tags: dict[str, Any],
    tags_available: bool,
    workflow_file: str,
    workflow_loader: Callable[[str], dict[str, Any] | None],
    config_devices: tuple[str, ...],
    config_platforms: tuple[str, ...],
    release_cann_fallback: str,
    now: datetime,
    tz: Any = SHANGHAI,
    at: str = "",
) -> dict[str, Any]:
    """Build release rows and their technical events."""
    runs_by_tag = release_runs_by_tag(release_runs)
    rows: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    for entry in release_entries:
        tag = entry["tag"]
        run = runs_by_tag.get(tag)
        run_summary = _run_summary(run)
        actual = parse_release_tags(tag, release_tags) if tags_available else {
            "manifests": {},
            "platforms": {},
            "cann_versions": [],
            "cann": None,
            "devices": [],
        }
        actual_manifests = actual["manifests"]
        need_workflow = (not actual_manifests) or any(
            device not in actual_manifests for device in config_devices
        )
        workflow_info: dict[str, Any] = {
            "ref": tag,
            "file": workflow_file,
            "url": f"https://github.com/{repo}/blob/{tag}/.github/workflows/{workflow_file}",
            "source": "not_fetched",
            "image_repo": None,
            "cann_version": None,
            "devices": [],
            "platforms": [],
            "fetched_at": None,
            "error": None,
        }
        loaded: dict[str, Any] | None = None
        if need_workflow:
            loaded = workflow_loader(tag)
            if loaded and loaded.get("document"):
                parsed = loaded["document"]
                workflow_info = {
                    "ref": tag,
                    "file": workflow_file,
                    "url": f"https://github.com/{repo}/blob/{tag}/.github/workflows/{workflow_file}",
                    "source": loaded.get("source", "github"),
                    "image_repo": parsed.get("image_repo"),
                    "cann_version": (parsed.get("cann_versions") or [None])[0],
                    "devices": list(parsed.get("devices") or []),
                    "platforms": list(parsed.get("platforms") or []),
                    "fetched_at": loaded.get("fetched_at"),
                    "error": loaded.get("error"),
                }
            else:
                workflow_info["source"] = "unavailable"
                workflow_info["error"] = (loaded or {}).get("error") or "workflow at tag unavailable"

        parsed = (loaded or {}).get("document") if loaded else None
        wf_repo = (parsed or {}).get("image_repo") or workflow_info.get("image_repo")
        wf_cann = None
        if parsed:
            cann_values = list(parsed.get("cann_versions") or [])
            if len(cann_values) == 1:
                wf_cann = cann_values[0]
            elif release_cann_fallback in cann_values:
                wf_cann = release_cann_fallback
            elif cann_values:
                wf_cann = cann_values[0]
        comparable = bool(actual_manifests) or (wf_repo == release_repo)
        if not tags_available and not actual_manifests:
            comparable = bool(parsed) and wf_repo == release_repo
        repo_mismatch = bool(wf_repo) and wf_repo != release_repo and not actual_manifests

        # Expected matrix for the a3/950 columns.
        if actual_manifests and not parsed:
            expected_devices = [device for device in config_devices if device in actual_manifests]
            expected_cann = actual["cann"]
            expected_source = "actual_tags"
        elif parsed:
            wf_devices = [str(device) for device in parsed.get("devices") or []]
            expected_devices = [device for device in config_devices if device in wf_devices]
            expected_cann = wf_cann
            expected_source = "workflow_at_tag"
        elif actual_manifests:
            expected_devices = [device for device in config_devices if device in actual_manifests]
            expected_cann = actual["cann"]
            expected_source = "actual_tags"
        else:
            expected_devices = []
            expected_cann = None
            expected_source = None
        if comparable and not expected_devices:
            # Same image repo but the workflow at this tag could not be read:
            # fall back to the configured devices so the absence is visible as
            # unknown rather than hidden.
            expected_devices = list(config_devices)
            expected_source = expected_source or "config_fallback"
        expected_tags = {
            device: f"{tag}-cann{expected_cann}-{device}"
            for device in expected_devices
            if expected_cann
        }
        if expected_cann is None and comparable:
            # No CANN version to compare: expected tags unknown; cells stay unknown.
            expected_tags = {}
        if not need_workflow and actual_manifests:
            # All expected manifests are present on the current repo: no
            # workflow-at-tag fetch is needed; record what the tags prove.
            workflow_info = {
                "ref": tag,
                "file": workflow_file,
                "url": f"https://github.com/{repo}/blob/{tag}/.github/workflows/{workflow_file}",
                "source": "actual_tags",
                "image_repo": release_repo,
                "cann_version": expected_cann,
                "devices": list(expected_devices),
                "platforms": list(config_platforms),
                "fetched_at": None,
                "error": None,
            }

        images: dict[str, dict[str, Any]] = {}
        for device in config_devices:
            if device not in expected_devices and not actual_manifests.get(device):
                images[device] = {
                    "device": device,
                    "label": device_label(device),
                    "tag": None,
                    "expected_tag": None,
                    "status": "not_built",
                    "provenance": "none",
                    "tag_last_updated": None,
                    "digest": None,
                    "reason": "not built by this release tag's workflow",
                    "platforms": {},
                }
                continue
            actual_tag = actual_manifests.get(device)
            expected_tag = expected_tags.get(device)
            if actual_tag is not None:
                tag_name = actual_tag.get("tag")
                platforms_detail = _device_platforms(
                    device=device,
                    actual=actual,
                    expected_cann=expected_cann or actual.get("cann"),
                    tag=tag,
                    platforms=config_platforms,
                    tags_available=tags_available,
                )
                images[device] = {
                    "device": device,
                    "label": device_label(device),
                    "tag": tag_name,
                    "expected_tag": expected_tag or tag_name,
                    "status": "available",
                    "provenance": "tag",
                    "tag_last_updated": actual_tag.get("last_updated"),
                    "digest": actual_tag.get("digest"),
                    "reason": "Docker Hub tag present",
                    "platforms": platforms_detail,
                }
                continue
            if repo_mismatch or not comparable:
                reason = (
                    f"not compared with {release_repo}: the workflow at {tag} built to {wf_repo}"
                    if repo_mismatch
                    else (
                        f"workflow at {tag} could not be read; expected image tags are unknown"
                        if not parsed
                        else f"not comparable with {release_repo}"
                    )
                )
                images[device] = {
                    "device": device,
                    "label": device_label(device),
                    "tag": None,
                    "expected_tag": expected_tag,
                    "status": "unknown",
                    "provenance": "none",
                    "tag_last_updated": None,
                    "digest": None,
                    "reason": reason,
                    "platforms": {},
                    "workflow_image_repo": wf_repo,
                }
                continue
            # Comparable but the expected tag is not on Docker Hub now.
            if expected_tag is None:
                images[device] = {
                    "device": device,
                    "label": device_label(device),
                    "tag": None,
                    "expected_tag": None,
                    "status": "unknown",
                    "provenance": "none",
                    "tag_last_updated": None,
                    "digest": None,
                    "reason": "expected image tag unknown (CANN version not resolved)",
                    "platforms": {},
                }
                continue
            if run is None:
                cell = {
                    "status": "not_run",
                    "provenance": "none",
                    "reason": "no release-docker-npu.yml run found for this tag in the fetched history",
                }
            elif not run_is_complete(run):
                cell = {"status": "pending", "provenance": "run", "reason": "release run is queued or in progress"}
            else:
                conclusion = str(run.get("conclusion") or "").lower()
                if conclusion in FAILURE_CONCLUSIONS:
                    cell = {
                        "status": "failed",
                        "provenance": "run",
                        "reason": f"release run #{run.get('run_number')} failed; tag not found on Docker Hub",
                    }
                elif conclusion in SUCCESS_CONCLUSIONS:
                    if not tags_available:
                        cell = {
                            "status": "unknown",
                            "provenance": "run",
                            "reason": "Docker Hub tags unavailable; tag presence not verified",
                        }
                    else:
                        cell = {
                            "status": "missing",
                            "provenance": "run",
                            "reason": (
                                "tag not among Docker Hub's current tags though the release "
                                "run succeeded (Docker Hub only lists current tags; it may have "
                                "been removed or overwritten)"
                            ),
                        }
                elif conclusion in NO_VERDICT_CONCLUSIONS:
                    cell = {
                        "status": "unknown",
                        "provenance": "run",
                        "reason": f"release run #{run.get('run_number')} ended without a verdict ({conclusion})",
                    }
                else:
                    cell = {"status": "unknown", "provenance": "run", "reason": "release run has no verdict"}
            images[device] = {
                "device": device,
                "label": device_label(device),
                "tag": None,
                "expected_tag": expected_tag,
                "status": cell["status"],
                "provenance": cell["provenance"],
                "tag_last_updated": None,
                "digest": None,
                "reason": cell["reason"],
                "platforms": {
                    platform: {
                        "platform": platform,
                        "tag": f"{expected_tag}-{platform}",
                        "status": "unknown",
                        "provenance": "none",
                        "tag_last_updated": None,
                        "digest": None,
                        "reason": "manifest tag not present; platform tag not read",
                    }
                    for platform in config_platforms
                },
            }

        statuses = [cell["status"] for cell in images.values()]
        available_count = statuses.count("available")
        expected_count = sum(
            1 for cell in images.values() if cell["status"] != "not_built"
        )
        missing_count = statuses.count("missing") + statuses.count("failed")
        pending_count = statuses.count("pending")
        unknown_count = statuses.count("unknown")
        not_run_count = statuses.count("not_run")
        not_built_count = statuses.count("not_built")

        if not comparable:
            overall = "unknown"
            expected_out = None
            published_out = None
            missing_out = None
            pending_out = None
            unknown_out = None
            not_run_out = None
        else:
            expected_out = expected_count
            published_out = available_count
            missing_out = missing_count
            pending_out = pending_count
            unknown_out = unknown_count
            not_run_out = not_run_count
            if expected_count == 0:
                overall = "unknown"
            elif available_count == expected_count:
                overall = "available"
            elif "failed" in statuses:
                overall = "failed"
            elif pending_count:
                overall = "pending"
            elif missing_count:
                overall = "missing"
            elif not_run_count and available_count == 0:
                overall = "not_run"
            elif unknown_count:
                overall = "unknown"
            else:
                overall = "unknown"

        notes: list[str] = []
        if repo_mismatch:
            notes.append(
                f"Not compared with {release_repo}: the workflow at {tag} built to {wf_repo}."
            )
        if need_workflow and not parsed:
            notes.append(f"Workflow at {tag} could not be read; expected image tags are unknown.")
        if expected_source == "workflow_at_tag" and expected_cann:
            notes.append(
                f"Expected tags use the workflow matrix at {tag} (CANN {expected_cann}); "
                "this is a technical expectation, not a business-required rule."
            )
        if expected_source == "actual_tags" and expected_cann:
            notes.append(
                "Expected tags were read from the manifest tags present for this release; "
                "this is a technical expectation, not a business-required rule."
            )
        if missing_count and run is not None and str(run.get("conclusion") or "").lower() in SUCCESS_CONCLUSIONS:
            notes.append(
                "Docker Hub only lists current tags; a tag missing now may have been removed "
                "or overwritten after the release."
            )
        if run is None:
            notes.append("No release-docker-npu.yml run found for this tag in the fetched history.")

        row = {
            "version": entry.get("version"),
            "tag": tag,
            "released_at": entry.get("released_at"),
            "release_url": entry.get("release_url"),
            "prerelease": bool(entry.get("prerelease", False)),
            "status": overall,
            "comparable": comparable,
            "expected": expected_out,
            "published": published_out,
            "missing": missing_out,
            "pending": pending_out,
            "unknown": unknown_out,
            "not_run": not_run_out,
            "not_built": not_built_count,
            "expected_cann": expected_cann,
            "expected_cann_source": expected_source,
            "expected_tags": expected_tags,
            "expected_devices": expected_devices,
            "images": images,
            "run": run_summary,
            "runs": [run_summary] if run_summary else [],
            "workflow": workflow_info,
            "source": entry.get("source") or "github_releases",
            "notes": notes,
        }
        rows.append(row)

        # Technical events (release failures / missing expected tags).
        if run is not None and run_is_complete(run):
            conclusion = str(run.get("conclusion") or "").lower()
            if conclusion in FAILURE_CONCLUSIONS:
                message = f"{tag}: release-docker-npu.yml run #{run.get('run_number')} failed."
                if repo_mismatch:
                    message += f" (Built to {wf_repo}, not {release_repo}; not compared.)"
                elif comparable and expected_out is not None:
                    message += f" {published_out}/{expected_out} expected manifest tag(s) present on {release_repo}."
                events.append(
                    {
                        "date": local_day(run.get("created_at"), tz),
                        "local_date": local_date(run.get("created_at"), tz),
                        "type": "release_failed",
                        "severity": "error",
                        "message": message,
                        "url": run.get("html_url"),
                        "tag": tag,
                    }
                )
        if comparable and expected_out and published_out is not None and published_out < expected_out:
            missing_tags = [
                cell.get("expected_tag")
                for cell in images.values()
                if cell.get("expected_tag") and cell.get("status") not in ("available", "not_built")
            ]
            success_run = run is not None and str(run.get("conclusion") or "").lower() in SUCCESS_CONCLUSIONS
            severity = "error" if run is not None and run_is_complete(run) and str(run.get("conclusion") or "").lower() in FAILURE_CONCLUSIONS else "warning"
            message = (
                f"{tag}: {published_out}/{expected_out} manifest tag(s) expected by the release "
                f"workflow are on {release_repo}"
            )
            if missing_tags:
                message += f"; missing {', '.join(str(item) for item in missing_tags)}"
            if success_run:
                message += " (build succeeded; Docker Hub only lists current tags)"
            date_value = local_day(
                (run or {}).get("created_at") or entry.get("released_at"), tz
            )
            events.append(
                {
                    "date": date_value,
                    "local_date": local_date(
                        (run or {}).get("created_at") or entry.get("released_at"), tz
                    ),
                    "type": "release_image_missing",
                    "severity": severity,
                    "message": message,
                    "url": (run or {}).get("html_url") or entry.get("release_url"),
                    "tag": tag,
                }
            )

    severity_order = {"error": 0, "warning": 1, "success": 2, "info": 3}
    events.sort(key=lambda event: (event.get("date") or "", -severity_order.get(event.get("severity"), 9)), reverse=True)
    columns = [
        {"key": device, "label": device_label(device), "device": device}
        for device in config_devices
    ]
    return {"releases": rows, "events": events, "columns": columns}


def release_document(
    *,
    repo: str,
    release_repo: str,
    rows: dict[str, Any],
    workflow_file: str,
    workflow_current: dict[str, Any] | None,
    warnings: list[dict[str, str]],
    rules: dict[str, Any],
    pending: list[dict[str, str]],
    available: bool,
    generated_at: str,
    timezone: str,
    snapshot_captured_at: str | None,
    notes: list[str] | None = None,
) -> dict[str, Any]:
    """Wrap release rows into the published ``releases.json`` document."""
    return {
        "schema_version": export.SCHEMA_VERSION,
        "generated_at": generated_at,
        "timezone": timezone,
        "source": export.source_block(repo),
        "available": bool(available),
        "degraded": bool(warnings),
        "warnings": list(warnings),
        "repo": release_repo,
        "workflow": {
            "file": workflow_file,
            "url": f"https://github.com/{repo}/actions/workflows/{workflow_file}",
            "current": workflow_current,
        },
        "columns": rows["columns"],
        "releases": rows["releases"],
        "events": rows["events"],
        "rules": rules,
        "pending": pending,
        "notes": list(notes or []),
        "snapshot_captured_at": snapshot_captured_at,
    }
