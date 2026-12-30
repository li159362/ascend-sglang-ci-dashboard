"""Docker Images collection service: nightly grid, release images and CANN.

Entry point wired by the CLI and the static build hook::

    collect_docker_images(client, config, site_dir, data_dir, now)

The collector is read-only: GitHub Actions runs/jobs/workflows/releases, public
Docker Hub tags and official Ascend CANN pages. It never reruns workflows,
comments on PRs or writes to the upstream clone. ``client`` may be any GitHub
client exposing ``get_json(path, params)``; ``None`` uses ``GITHUB_TOKEN`` /
``GH_TOKEN`` / ``gh auth token`` when available and otherwise the public
unauthenticated GitHub API (the deploy build has no token env).

Outputs (``site/api/docker-images/``): ``status.json``, ``releases.json``,
``cann.json``. Caches/snapshots (``data/cache/docker-images/``): daily Docker
Hub snapshots, per-run job cache, workflow-at-ref cache and the CANN snapshot.
Network failures become warnings and honest ``unknown``/pending states; they
never fabricate a tag, tag date or release.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

from collector.common.timeutil import UTC, parse_utc

from . import cann as cann_mod
from . import export, infer, releases as releases_mod, workflows
from .config import DockerImagesConfig, load_config, parse_config
from .dockerhub import DockerHubClient, DockerHubError
from .github_public import resolve_github_client

_FAILURE = infer.FAILURE_CONCLUSIONS
_SUCCESS = infer.SUCCESS_CONCLUSIONS
_SEVERITY_ORDER = {"error": 0, "warning": 1, "success": 2, "info": 3}


def collect_docker_images(
    client: Any | None,
    config: DockerImagesConfig | Mapping[str, Any] | str | Path,
    site_dir: str | Path,
    data_dir: str | Path | None,
    now: datetime | str,
    *,
    history_days: int | None = None,
    releases_limit: int | None = None,
    use_cache: bool = True,
    github_session: requests.Session | None = None,
    dockerhub_client: Any | None = None,
    cann_session: requests.Session | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run one Docker Images collection and publish the three JSON files."""
    started = time.monotonic()
    cfg = _coerce_config(config)
    now_utc = _coerce_now(now)
    tz = ZoneInfo(cfg.timezone)
    site_path = Path(site_dir)
    data_path = Path(data_dir) if data_dir is not None else None
    cache_root = data_path / "cache" / "docker-images" if data_path is not None else None
    days = _coerce_days(history_days, cfg)
    limit = _coerce_limit(releases_limit, cfg)
    generated_at = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    today_local = now_utc.astimezone(tz).date()
    gh, auth_mode = resolve_github_client(client, session=github_session)
    hub = dockerhub_client if dockerhub_client is not None else DockerHubClient()

    status_warnings: list[dict[str, str]] = []
    release_warnings: list[dict[str, str]] = []
    cann_warnings: list[dict[str, str]] = []

    def warn(bucket: list[dict[str, str]], code: str, message: str, source: str) -> None:
        bucket.append(export.warning(code, message, source, generated_at))

    def note(message: str) -> None:
        if progress is not None:
            progress(f"docker-images: {message}")

    # --- 1. Docker Hub current tags + daily snapshots ------------------------
    snapshots = _load_snapshots(cache_root) if use_cache else []
    nightly_tags, nightly_hub = _hub_tags(hub, cfg.dockerhub.nightly_repo, cfg, now_utc)
    release_tags, release_hub = _hub_tags(hub, cfg.dockerhub.release_repo, cfg, now_utc)
    night_live = bool(nightly_hub["ok"])
    release_live = bool(release_hub["ok"])
    night_fallback = _latest_snapshot_for(snapshots, "tags")
    release_fallback = _latest_snapshot_for(snapshots, "release_tags")
    if not night_live:
        message = f"Docker Hub nightly tags unavailable: {nightly_hub['error']}"
        if night_fallback is not None:
            message += f"; using snapshot captured {night_fallback['captured_at']}"
            nightly_source = "snapshot"
            snapshot_captured_at = night_fallback["captured_at"]
        else:
            nightly_source = "unavailable"
            snapshot_captured_at = None
        warn(status_warnings, export.WARN_DOCKERHUB_FETCH_FAILED, message, cfg.dockerhub.nightly_repo)
        warn(release_warnings, export.WARN_DOCKERHUB_FETCH_FAILED, message, cfg.dockerhub.nightly_repo)
    else:
        nightly_source = "live"
        snapshot_captured_at = generated_at
    if not release_live:
        message = f"Docker Hub release tags unavailable: {release_hub['error']}"
        if release_fallback is not None:
            message += f"; using snapshot captured {release_fallback['captured_at']}"
        warn(status_warnings, export.WARN_DOCKERHUB_FETCH_FAILED, message, cfg.dockerhub.release_repo)
        warn(release_warnings, export.WARN_DOCKERHUB_FETCH_FAILED, message, cfg.dockerhub.release_repo)
    # Resolve per-repo availability only after the snapshot fallback decision:
    # a snapshot is valid tag evidence just like a live read.
    if nightly_source == "live":
        nightly_tags = nightly_tags or {}
        nightly_tags_available = True
    elif nightly_source == "snapshot":
        nightly_tags = night_fallback["tags"] if night_fallback else {}
        nightly_tags_available = night_fallback is not None
    else:
        nightly_tags = nightly_tags or {}
        nightly_tags_available = False
    if release_live:
        release_tags = release_tags or {}
        release_tags_available = True
    elif release_fallback is not None:
        release_tags = release_fallback["release_tags"]
        release_tags_available = True
    else:
        release_tags = release_tags or {}
        release_tags_available = False

    # Save today's snapshot and make it available as evidence for today's run.
    in_memory_snapshot: dict[str, Any] | None = None
    if night_live:
        release_entry: dict[str, Any]
        if release_live:
            release_entry = {
                "repo": cfg.dockerhub.release_repo,
                "available": True,
                "source": "live",
                "fetched_at": generated_at,
                "tags": release_tags,
            }
        elif release_fallback is not None:
            release_entry = {
                "repo": cfg.dockerhub.release_repo,
                "available": False,
                "source": "snapshot",
                "fetched_at": release_fallback["captured_at"],
                "tags": release_tags,
            }
        else:
            release_entry = {
                "repo": cfg.dockerhub.release_repo,
                "available": False,
                "source": "unavailable",
                "fetched_at": None,
                "tags": {},
            }
        snapshot_payload = {
            "captured_at": generated_at,
            "timezone": cfg.timezone,
            "dockerhub": {
                "nightly": {
                    "repo": cfg.dockerhub.nightly_repo,
                    "available": True,
                    "source": "live",
                    "fetched_at": generated_at,
                    "tags": nightly_tags,
                },
                "release": release_entry,
            },
        }
        in_memory_snapshot = {
            "name": f"{today_local.isoformat()}.json",
            "captured_at": generated_at,
            "captured_at_dt": now_utc,
            "tags": nightly_tags,
            "release_tags": release_tags,
        }
        if use_cache and cache_root is not None:
            snap_path = cache_root / "snapshots" / f"{today_local.isoformat()}.json"
            if export.write_cache_json(snap_path, snapshot_payload):
                pass
            else:
                warn(
                    status_warnings,
                    export.WARN_SNAPSHOT_WRITE_FAILED,
                    f"could not write Docker Hub snapshot {snap_path}",
                    "dockerhub-snapshot",
                )
        snapshots = list(snapshots) + [in_memory_snapshot]

    # --- 2. Current workflow matrix (nightly + release) ----------------------
    nightly_loaded = _load_parse_workflow(
        gh,
        cfg.github.repo,
        cfg.github.nightly_workflow,
        "main",
        cache_root=cache_root,
        use_cache=use_cache,
        warnings=status_warnings,
        warn=warn,
        at=generated_at,
        label="nightly",
    )
    release_loaded = _load_parse_workflow(
        gh,
        cfg.github.repo,
        cfg.github.release_workflow,
        "main",
        cache_root=cache_root,
        use_cache=use_cache,
        warnings=status_warnings,
        warn=warn,
        at=generated_at,
        label="release",
    )
    nightly_parsed = nightly_loaded["parsed"]
    release_parsed = release_loaded["parsed"]
    _check_nightly_matrix(cfg, nightly_parsed, warn, status_warnings)

    ci = _build_ci(
        cfg,
        nightly_parsed,
        release_parsed,
        nightly_source=nightly_loaded["source"],
        release_source=release_loaded["source"],
    )
    if ci["release_cann"] != ci["cann_version"]:
        warn(
            status_warnings,
            export.WARN_WORKFLOW_MATRIX_MISMATCH,
            f"nightly workflow uses CANN {ci['cann_version']} but release workflow uses "
            f"CANN {ci['release_cann']}",
            "workflows",
        )

    # --- 3. Workflow runs and jobs -------------------------------------------
    nightly_runs, nightly_runs_ok = _fetch_runs(
        gh,
        cfg.github.repo,
        cfg.github.nightly_workflow,
        ("schedule", "workflow_dispatch"),
        warnings=status_warnings,
        warn=warn,
        at=generated_at,
        label="nightly",
    )
    release_runs, _release_runs_ok = _fetch_runs(
        gh,
        cfg.github.repo,
        cfg.github.release_workflow,
        ("push", "workflow_dispatch"),
        warnings=status_warnings,
        warn=warn,
        at=generated_at,
        label="release",
    )
    runs_available = nightly_runs_ok
    window = infer.day_window(now_utc, days, tz)
    window_dates = {entry["date"] for entry in window}
    runs_by_day: dict[str, list[dict[str, Any]]] = {}
    for run in nightly_runs:
        day = infer.local_day(run.get("created_at"), tz)
        if day in window_dates:
            runs_by_day.setdefault(day, []).append(run)

    job_cache_dir = (cache_root / "jobs") if cache_root is not None else None
    jobs_by_run: dict[Any, list[dict[str, Any]] | None] = {}
    jobs_ok: dict[Any, bool] = {}
    for entry in window:
        day_runs = runs_by_day.get(entry["date"]) or []
        representative = infer.select_representative_run(day_runs)
        if representative is None or not infer.run_is_complete(representative):
            continue
        run_id = representative.get("id")
        if run_id in jobs_by_run:
            continue
        jobs, ok = _load_jobs(
            gh,
            cfg.github.repo,
            representative,
            cache_dir=job_cache_dir,
            use_cache=use_cache,
        )
        jobs_by_run[run_id] = jobs
        jobs_ok[run_id] = ok
        if not ok:
            warn(
                status_warnings,
                export.WARN_JOBS_FETCH_FAILED,
                f"jobs for nightly run #{representative.get('run_number')} ({run_id}) could not be fetched",
                f"run/{run_id}",
            )

    manifests = [
        {"key": manifest.key, "label": manifest.label, "device": manifest.device, "cann": manifest.cann, "tag": manifest.tag}
        for manifest in cfg.nightly.manifests
    ]
    platforms = list(cfg.nightly.platforms)
    days_out: list[dict[str, Any]] = []
    for entry in window:
        day_runs = sorted(
            runs_by_day.get(entry["date"]) or [],
            key=lambda run: str(run.get("created_at") or ""),
            reverse=True,
        )
        representative = infer.select_representative_run(day_runs)
        jobs = jobs_by_run.get(representative.get("id")) if representative else None
        jobs_fetched = jobs_ok.get(representative.get("id"), False) if representative else False
        day_doc = infer.infer_day(
            day_date=entry["date"],
            local_date_value=entry["local_date"],
            run=representative,
            runs=day_runs,
            jobs=jobs,
            jobs_available=jobs_fetched,
            tags=nightly_tags if nightly_tags_available else {},
            dockerhub_available=nightly_tags_available,
            runs_available=runs_available,
            snapshots=snapshots,
            now=now_utc,
            tz=tz,
            schedule_utc=cfg.nightly.schedule_utc,
            manifests=manifests,
            platforms=platforms,
        )
        days_out.append(day_doc)

    events = _nightly_events(
        days_out,
        manifests=manifests,
        tags=nightly_tags,
        tags_available=nightly_tags_available,
        runs_available=runs_available,
        tz=tz,
    )
    recent_runs = {
        "nightly": nightly_runs[: cfg.recent_runs],
        "release": release_runs[: cfg.recent_runs],
    }

    # --- 4. Releases ---------------------------------------------------------
    release_entries, releases_available, releases_error = _fetch_releases(
        gh,
        cfg.github.repo,
        release_runs,
        warnings=release_warnings,
        warn=warn,
        at=generated_at,
    )
    release_entries = [
        entry for entry in release_entries if releases_mod.is_release_tag(entry["tag"])
    ][:limit]
    if not releases_available:
        warn(
            release_warnings,
            export.WARN_RELEASES_FETCH_FAILED,
            f"GitHub releases unavailable: {releases_error}",
            "github:releases",
        )
    workflow_ref_cache: dict[str, dict[str, Any] | None] = {}

    def workflow_loader(ref: str) -> dict[str, Any] | None:
        if ref in workflow_ref_cache:
            return workflow_ref_cache[ref]
        try:
            loaded = workflows.load_workflow(
                gh,
                cfg.github.repo,
                cfg.github.release_workflow,
                ref,
                cache_dir=cache_root,
                use_cache=use_cache,
                immutable=True,
            )
            parsed = workflows.parse_workflow(loaded["text"], loaded["file"])
            result: dict[str, Any] = {
                "document": parsed,
                "source": loaded.get("source", "github"),
                "fetched_at": loaded.get("fetched_at"),
                "error": loaded.get("error"),
            }
            if loaded.get("error"):
                warn(
                    release_warnings,
                    export.WARN_RELEASE_WORKFLOW_FALLBACK,
                    f"workflow at {ref} used cache fallback: {loaded['error']}",
                    f"workflows/{ref}",
                )
        except Exception as exc:  # noqa: BLE001 - per-tag fallback
            result = {
                "document": None,
                "source": "unavailable",
                "fetched_at": None,
                "error": f"{type(exc).__name__}: {str(exc)[:200]}",
            }
        workflow_ref_cache[ref] = result
        return result

    release_rows = releases_mod.build_releases_rows(
        repo=cfg.github.repo,
        release_repo=cfg.dockerhub.release_repo,
        release_entries=release_entries,
        release_runs=release_runs,
        release_tags=release_tags,
        tags_available=release_tags_available,
        workflow_file=cfg.github.release_workflow,
        workflow_loader=workflow_loader,
        config_devices=cfg.release.devices,
        config_platforms=cfg.release.platforms,
        release_cann_fallback=cfg.release.cann_version,
        now=now_utc,
        tz=tz,
        at=generated_at,
    )
    release_workflow_current = _workflow_current_block(
        cfg, release_parsed, source=release_loaded["source"]
    )
    release_rules = {
        "required_release_images": {
            "status": cfg.rules["required_release_images"].status,
            "reason": cfg.rules["required_release_images"].reason,
        }
    }
    releases_doc = releases_mod.release_document(
        repo=cfg.github.repo,
        release_repo=cfg.dockerhub.release_repo,
        rows=release_rows,
        workflow_file=cfg.github.release_workflow,
        workflow_current=release_workflow_current,
        warnings=release_warnings,
        rules=release_rules,
        pending=[
            {
                "id": "required_release_images",
                "note": cfg.rules["required_release_images"].reason,
            }
        ],
        available=releases_available or bool(release_rows["releases"]),
        generated_at=generated_at,
        timezone=cfg.timezone,
        snapshot_captured_at=snapshot_captured_at,
        notes=[
            "Release images are compared with each release tag's own workflow matrix; this is a technical expectation, not a business-required rule.",
            f"Compared against current tags of {cfg.dockerhub.release_repo}; Docker Hub only lists current tags, so a tag missing now may have been removed or overwritten.",
            "Before v1.0.1 the NPU release workflow built to lmsysorg/sglang; those releases are shown as unknown here rather than missing.",
        ],
    )

    # --- 5. CANN versions ----------------------------------------------------
    release_images = _release_images_for_cann(
        release_rows["releases"], release_cann=ci["release_cann"]
    )
    cann_doc, cann_warnings = _build_cann(
        cfg,
        data_path,
        cache_root,
        ci,
        release_images=release_images,
        today_local=today_local,
        now_utc=now_utc,
        generated_at=generated_at,
        use_cache=use_cache,
        cann_session=cann_session,
        warn=warn,
    )

    # --- 6. Status document --------------------------------------------------
    status_rules = {
        "required_images": {
            "status": cfg.rules["required_images"].status,
            "reason": cfg.rules["required_images"].reason,
        }
    }
    columns = [
        {
            "key": manifest["key"],
            "label": manifest["label"],
            "device": manifest["device"],
            "cann": manifest["cann"],
            "tag": manifest["tag"],
            "platform_tags": {
                platform: f"{manifest['tag']}-{platform}" for platform in platforms
            },
        }
        for manifest in manifests
    ]
    status_doc = {
        "schema_version": export.SCHEMA_VERSION,
        "generated_at": generated_at,
        "timezone": cfg.timezone,
        "source": export.source_block(cfg.github.repo),
        "available": bool(runs_available or nightly_tags_available),
        "degraded": bool(status_warnings),
        "warnings": list(status_warnings),
        "days_count": days,
        "window": {
            "start": window[-1]["local_date"] if window else None,
            "end": window[0]["local_date"] if window else None,
            "days": days,
            "timezone": cfg.timezone,
        },
        "source_kind": nightly_source,
        "snapshot_captured_at": snapshot_captured_at,
        "dockerhub": {
            "nightly": {
                "repo": cfg.dockerhub.nightly_repo,
                "available": nightly_tags_available,
                "source": nightly_source,
                "fetched_at": generated_at if night_live else None,
                "captured_at": snapshot_captured_at,
                "tag_count": len(nightly_tags),
                "tag_names": sorted(nightly_tags),
            },
            "release": {
                "repo": cfg.dockerhub.release_repo,
                "available": release_tags_available,
                "source": "live" if release_live else ("snapshot" if release_fallback is not None else "unavailable"),
                "fetched_at": generated_at if release_live else None,
                "tag_count": len(release_tags),
                "tag_names": sorted(release_tags),
            },
        },
        "workflows": {
            "nightly": _workflow_public_block(cfg, nightly_parsed, source=nightly_loaded["source"], label="nightly"),
            "release": _workflow_public_block(cfg, release_parsed, source=release_loaded["source"], label="release"),
        },
        "workflow_matrix": {
            "label": "workflow matrix (technical expectation, not a business-required set)",
            "source": "config + workflow_snapshot" if nightly_parsed else "config",
            "nightly": {
                "cann_version": cfg.nightly.cann_version,
                "devices": list(cfg.nightly.devices),
                "platforms": list(cfg.nightly.platforms),
                "manifests": columns,
                "expected_tags": [manifest["tag"] for manifest in manifests]
                + [f"{manifest['tag']}-{platform}" for manifest in manifests for platform in platforms],
                "schedule": {
                    "cron": (nightly_parsed or {}).get("crons", [None])[0] if nightly_parsed and nightly_parsed.get("crons") else "0 14 * * *",
                    "utc": cfg.nightly.schedule_utc,
                    "local": "22:00",
                    "timezone": cfg.timezone,
                },
            },
            "release": {
                "cann_version": ci["release_cann"],
                "devices": list(cfg.release.devices),
                "platforms": list(cfg.release.platforms),
                "tag_pattern": f"v<version>-cann{ci['release_cann']}-<device>",
            },
        },
        "columns": columns,
        "days": days_out,
        "events": events,
        "recent_runs": recent_runs,
        "rules": status_rules,
        "pending": [
            {"id": "required_images", "note": cfg.rules["required_images"].reason}
        ],
        "provenance": {
            "generated_at": generated_at,
            "dockerhub_captured_at": snapshot_captured_at,
            "snapshot_captured_at": snapshot_captured_at,
            "inference": "current-tag-update > after-run snapshot > workflow run/jobs > unknown",
            "auth": auth_mode,
        },
        "notes": [
            "Availability columns are the two final multi-arch manifests the nightly workflow builds (A3 and 950, CANN 9.2.0); the four platform tags are secondary detail.",
            "Expectations are the workflow matrix, not a business-required image set; business-required rules are pending.",
            "Dates are Asia/Shanghai; the 14:00 UTC nightly schedule is 22:00 Beijing.",
            "Docker Hub only exposes current tags and the nightly tag is mutable: past days are inferred from the current tag's last_updated, after-run snapshots and the run's build/merge jobs; cells marked inferred have no direct tag/snapshot evidence for that day.",
            f"Docker Hub tags are {'live' if night_live else 'from a snapshot'} (captured {snapshot_captured_at or 'unknown'}).",
        ],
    }

    # --- 7. Write files ------------------------------------------------------
    files = export.write_docker_images_files(
        site_path, status=status_doc, releases=releases_doc, cann=cann_doc
    )

    warnings_all: list[dict[str, str]] = []
    for item in list(status_warnings) + list(release_warnings) + list(cann_warnings):
        if item not in warnings_all:
            warnings_all.append(item)
    grid_counts: dict[str, int] = {}
    for day in days_out:
        grid_counts[day["status"]] = grid_counts.get(day["status"], 0) + 1
    release_status_counts: dict[str, int] = {}
    for row in release_rows["releases"]:
        release_status_counts[row["status"]] = release_status_counts.get(row["status"], 0) + 1
    cann_summary = cann_doc.get("summary") or {}
    note("collected")
    return {
        "target": "docker-images",
        "generated_at": generated_at,
        "days": days,
        "window": status_doc["window"],
        "auth": auth_mode,
        "dockerhub": {
            "nightly": {"source": nightly_source, "tags": len(nightly_tags)},
            "release": {
                "source": status_doc["dockerhub"]["release"]["source"],
                "tags": len(release_tags),
            },
        },
        "grid": grid_counts,
        "releases": {
            "count": len(release_rows["releases"]),
            "available": bool(releases_doc["available"]),
            "statuses": release_status_counts,
            "events": len(release_rows["events"]),
        },
        "cann": {
            "release_list_available": bool(cann_doc["release_list"]["available"]),
            "latest_stable": cann_doc.get("latest_stable"),
            "ci_version": cann_summary.get("ci_version"),
            "ci_lag_versions": cann_summary.get("ci_lag_versions"),
            "ci_lag_days": cann_summary.get("ci_lag_days"),
            "cache": cann_doc.get("cache", {}).get("mode"),
        },
        "events": len(events),
        "warnings": warnings_all,
        "degraded": bool(warnings_all),
        "files": [str(path) for path in files],
        "elapsed_seconds": round(time.monotonic() - started, 2),
    }


# ---------------------------------------------------------------------------
# Configuration / time coercion
# ---------------------------------------------------------------------------


def _coerce_config(config: Any) -> DockerImagesConfig:
    if isinstance(config, DockerImagesConfig):
        return config
    if isinstance(config, (str, Path)):
        return load_config(config)
    if isinstance(config, Mapping):
        return parse_config(config)
    raise TypeError("config must be a DockerImagesConfig, mapping or path")


def _coerce_now(now: datetime | str) -> datetime:
    if isinstance(now, str):
        parsed = parse_utc(now)
    elif isinstance(now, datetime):
        parsed = now.astimezone(UTC) if now.tzinfo else now.replace(tzinfo=UTC)
    else:
        raise TypeError("now must be a datetime or ISO 8601 string")
    return parsed.astimezone(UTC)


def _coerce_days(value: Any, cfg: DockerImagesConfig) -> int:
    if value is None:
        return cfg.history_days
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"history_days must be a positive integer; got {value!r}")
    return value


def _coerce_limit(value: Any, cfg: DockerImagesConfig) -> int:
    if value is None:
        return cfg.releases_limit
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"releases_limit must be a positive integer; got {value!r}")
    return value


# ---------------------------------------------------------------------------
# Docker Hub helpers and snapshots
# ---------------------------------------------------------------------------


def _hub_tags(
    hub: Any, repo: str, cfg: DockerImagesConfig, now_utc: datetime
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    try:
        result = hub.fetch_tags(repo, page_size=cfg.dockerhub.page_size, now=now_utc)
    except (DockerHubError, TypeError, ValueError, AttributeError) as exc:
        return None, {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    tags = result.get("tags") if isinstance(result, dict) else None
    if not isinstance(tags, dict):
        return None, {"ok": False, "error": "Docker Hub response had no tags mapping"}
    return tags, {"ok": True, "error": None, "fetched_at": result.get("fetched_at")}


def _load_snapshots(cache_root: Path | None) -> list[dict[str, Any]]:
    if cache_root is None:
        return []
    snap_dir = cache_root / "snapshots"
    if not snap_dir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for path in sorted(snap_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        captured = infer.parse_ts(data.get("captured_at"))
        if captured is None:
            continue
        dockerhub = data.get("dockerhub") if isinstance(data.get("dockerhub"), dict) else {}
        nightly = dockerhub.get("nightly") if isinstance(dockerhub.get("nightly"), dict) else {}
        release = dockerhub.get("release") if isinstance(dockerhub.get("release"), dict) else {}
        out.append(
            {
                "name": path.name,
                "captured_at": data.get("captured_at"),
                "captured_at_dt": captured,
                "tags": nightly.get("tags") if isinstance(nightly.get("tags"), dict) else {},
                "release_tags": release.get("tags") if isinstance(release.get("tags"), dict) else {},
            }
        )
    out.sort(key=lambda item: str(item.get("captured_at") or ""))
    return out


def _latest_snapshot_for(
    snapshots: list[dict[str, Any]], key: str
) -> dict[str, Any] | None:
    for snapshot in reversed(snapshots):
        if snapshot.get(key):
            return snapshot
    return None


# ---------------------------------------------------------------------------
# Workflow helpers
# ---------------------------------------------------------------------------


def _load_parse_workflow(
    gh: Any,
    repo: str,
    filename: str,
    ref: str,
    *,
    cache_root: Path | None,
    use_cache: bool,
    warnings: list[dict[str, str]],
    warn: Callable[..., None],
    at: str,
    label: str,
) -> dict[str, Any]:
    try:
        loaded = workflows.load_workflow(
            gh,
            repo,
            filename,
            ref,
            cache_dir=cache_root,
            use_cache=use_cache,
            immutable=False,
        )
        parsed = workflows.parse_workflow(loaded["text"], loaded["file"])
        if loaded.get("error"):
            warn(
                warnings,
                export.WARN_WORKFLOW_SNAPSHOT_FAILED,
                f"{label} workflow {filename}@{ref} used cache fallback: {loaded['error']}",
                f"workflows/{filename}",
            )
        return {"parsed": parsed, "source": "workflow_snapshot", "loaded": loaded}
    except Exception as exc:  # noqa: BLE001 - config fallback
        warn(
            warnings,
            export.WARN_WORKFLOW_SNAPSHOT_FAILED,
            f"{label} workflow {filename}@{ref} could not be read: {type(exc).__name__}: {str(exc)[:200]}",
            f"workflows/{filename}",
        )
        return {"parsed": None, "source": "config_fallback", "loaded": None}


def _check_nightly_matrix(
    cfg: DockerImagesConfig,
    parsed: dict[str, Any] | None,
    warn: Callable[..., None],
    warnings: list[dict[str, str]],
) -> None:
    if not parsed:
        return
    cann_values = list(parsed.get("cann_versions") or [])
    if cann_values and cfg.nightly.cann_version not in cann_values:
        warn(
            warnings,
            export.WARN_WORKFLOW_MATRIX_MISMATCH,
            f"configured nightly CANN {cfg.nightly.cann_version} is not in the workflow matrix "
            f"({', '.join(cann_values)}); the grid keeps the configured columns",
            "workflows/nightly",
        )
    wf_devices = set(parsed.get("devices") or [])
    missing_devices = [device for device in cfg.nightly.devices if device not in wf_devices]
    if missing_devices:
        warn(
            warnings,
            export.WARN_WORKFLOW_MATRIX_MISMATCH,
            f"configured nightly device(s) {missing_devices} are not in the workflow matrix",
            "workflows/nightly",
        )
    wf_platforms = set(parsed.get("platforms") or [])
    missing_platforms = [
        platform for platform in cfg.nightly.platforms if platform not in wf_platforms
    ]
    if missing_platforms:
        warn(
            warnings,
            export.WARN_WORKFLOW_MATRIX_MISMATCH,
            f"configured nightly platform(s) {missing_platforms} are not in the workflow matrix",
            "workflows/nightly",
        )
    prefix = parsed.get("schedule_prefix")
    if prefix and prefix != cfg.nightly.tag_prefix:
        warn(
            warnings,
            export.WARN_WORKFLOW_MATRIX_MISMATCH,
            f"workflow schedule tag prefix is {prefix!r} but config uses {cfg.nightly.tag_prefix!r}",
            "workflows/nightly",
        )


def _build_ci(
    cfg: DockerImagesConfig,
    nightly_parsed: dict[str, Any] | None,
    release_parsed: dict[str, Any] | None,
    *,
    nightly_source: str,
    release_source: str,
) -> dict[str, Any]:
    nightly_cann = cfg.nightly.cann_version
    nightly_kernel = (nightly_parsed or {}).get("kernel_tag") or cfg.nightly.kernel_tag
    release_cann_values = list((release_parsed or {}).get("cann_versions") or [])
    if len(release_cann_values) == 1:
        release_cann = release_cann_values[0]
    elif cfg.release.cann_version in release_cann_values:
        release_cann = cfg.release.cann_version
    elif release_cann_values:
        release_cann = release_cann_values[0]
    else:
        release_cann = cfg.release.cann_version
    release_kernel = (release_parsed or {}).get("kernel_tag") or cfg.nightly.kernel_tag
    nightly_track = {
        "track": "nightly",
        "label": "Nightly",
        "workflow": cfg.github.nightly_workflow,
        "workflow_url": workflows.workflow_url(cfg.github.repo, cfg.github.nightly_workflow),
        "ref": "main",
        "cron": ((nightly_parsed or {}).get("crons") or [None])[0] if nightly_parsed else None,
        "schedule_utc": cfg.nightly.schedule_utc,
        "cann_version": nightly_cann,
        "kernel_tag": nightly_kernel,
        "devices": list(cfg.nightly.devices),
        "platforms": list(cfg.nightly.platforms),
        "image_repo": ((nightly_parsed or {}).get("image_repo") or cfg.dockerhub.nightly_repo),
        "manifest_tags": [manifest.tag for manifest in cfg.nightly.manifests],
        "tag_prefix": cfg.nightly.tag_prefix,
        "source": nightly_source,
    }
    release_track = {
        "track": "release",
        "label": "Release",
        "workflow": cfg.github.release_workflow,
        "workflow_url": workflows.workflow_url(cfg.github.repo, cfg.github.release_workflow),
        "ref": "main",
        "triggers": (release_parsed or {}).get("triggers") or {
            "push": True,
            "workflow_dispatch": True,
        },
        "cann_version": release_cann,
        "kernel_tag": release_kernel,
        "devices": list(cfg.release.devices),
        "platforms": list(cfg.release.platforms),
        "image_repo": ((release_parsed or {}).get("image_repo") or cfg.dockerhub.release_repo),
        "tag_pattern": f"v<version>-cann{release_cann}-<device>",
        "source": release_source,
    }
    return {
        "cann_version": nightly_cann,
        "release_cann": release_cann,
        "kernel_tag": nightly_kernel,
        "kernel_tag_source": "workflow_snapshot"
        if (nightly_parsed or {}).get("kernel_tag")
        else "config",
        "workflow_snapshot": "live" if nightly_parsed else "fallback",
        "tracks": [nightly_track, release_track],
        "source": "workflow_snapshot" if nightly_parsed else "config_fallback",
    }


def _workflow_public_block(
    cfg: DockerImagesConfig,
    parsed: dict[str, Any] | None,
    *,
    source: str,
    label: str,
) -> dict[str, Any]:
    if label == "nightly":
        filename = cfg.github.nightly_workflow
        cann = cfg.nightly.cann_version
        devices = list(cfg.nightly.devices)
        platforms = list(cfg.nightly.platforms)
    else:
        filename = cfg.github.release_workflow
        cann = cfg.release.cann_version
        devices = list(cfg.release.devices)
        platforms = list(cfg.release.platforms)
    return {
        "file": filename,
        "url": workflows.workflow_url(cfg.github.repo, filename),
        "name": (parsed or {}).get("name"),
        "crons": list((parsed or {}).get("crons") or []),
        "triggers": (parsed or {}).get("triggers") or {},
        "cann_version": cann,
        "kernel_tag": (parsed or {}).get("kernel_tag") or cfg.nightly.kernel_tag,
        "devices": list((parsed or {}).get("devices") or devices),
        "platforms": list((parsed or {}).get("platforms") or platforms),
        "image_repo": (parsed or {}).get("image_repo"),
        "source": source,
    }


def _workflow_current_block(
    cfg: DockerImagesConfig,
    parsed: dict[str, Any] | None,
    *,
    source: str,
) -> dict[str, Any]:
    return {
        "file": cfg.github.release_workflow,
        "ref": "main",
        "cann_version": (
            (parsed or {}).get("cann_versions")
            or [cfg.release.cann_version]
        )[0],
        "devices": list((parsed or {}).get("devices") or cfg.release.devices),
        "platforms": list((parsed or {}).get("platforms") or cfg.release.platforms),
        "image_repo": (parsed or {}).get("image_repo") or cfg.dockerhub.release_repo,
        "source": source,
    }


# ---------------------------------------------------------------------------
# Runs, jobs, releases
# ---------------------------------------------------------------------------


def _fetch_runs(
    gh: Any,
    repo: str,
    workflow: str,
    events: tuple[str, ...],
    *,
    warnings: list[dict[str, str]],
    warn: Callable[..., None],
    at: str,
    label: str,
) -> tuple[list[dict[str, Any]], bool]:
    runs: list[dict[str, Any]] = []
    ok = True
    for event in events:
        try:
            payload = gh.get_json(
                f"/repos/{repo}/actions/workflows/{workflow}/runs",
                params={"event": event, "per_page": 100},
            )
        except Exception as exc:  # noqa: BLE001 - warning + degraded
            ok = False
            warn(
                warnings,
                export.WARN_RUNS_FETCH_FAILED,
                f"{label} runs ({event}) for {workflow} could not be fetched: "
                f"{type(exc).__name__}: {str(exc)[:200]}",
                f"github:{workflow}",
            )
            continue
        items = payload.get("workflow_runs") if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            ok = False
            warn(
                warnings,
                export.WARN_RUNS_FETCH_FAILED,
                f"{label} runs ({event}) for {workflow} had no workflow_runs list",
                f"github:{workflow}",
            )
            continue
        for raw in items:
            if not isinstance(raw, dict):
                continue
            try:
                runs.append(infer.normalize_run(raw))
            except (TypeError, ValueError):
                continue
    deduped: dict[Any, dict[str, Any]] = {}
    for run in runs:
        run_id = run.get("id")
        if run_id is None or run_id in deduped:
            continue
        deduped[run_id] = run
    ordered = sorted(
        deduped.values(), key=lambda run: str(run.get("created_at") or ""), reverse=True
    )
    return ordered, ok


def _load_jobs(
    gh: Any,
    repo: str,
    run: dict[str, Any],
    *,
    cache_dir: Path | None,
    use_cache: bool,
) -> tuple[list[dict[str, Any]] | None, bool]:
    run_id = run.get("id")
    path = (cache_dir / f"{run_id}.json") if cache_dir is not None else None
    cached: list[dict[str, Any]] | None = None
    if use_cache and path is not None and path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("jobs"), list):
                cached = data["jobs"]
        except (OSError, ValueError):
            cached = None
    if cached is not None and infer.run_is_complete(run):
        return cached, True
    try:
        payload = gh.get_json(
            f"/repos/{repo}/actions/runs/{run_id}/jobs", params={"per_page": 100}
        )
    except Exception:  # noqa: BLE001
        if cached is not None:
            return cached, True
        return None, False
    raw_jobs = payload.get("jobs") if isinstance(payload, dict) else payload
    if not isinstance(raw_jobs, list):
        if cached is not None:
            return cached, True
        return None, False
    jobs = []
    for raw in raw_jobs:
        if not isinstance(raw, dict):
            continue
        try:
            jobs.append(infer.normalize_job(raw))
        except (TypeError, ValueError):
            continue
    if use_cache and path is not None and infer.run_is_complete(run):
        try:
            export.write_cache_json(
                path,
                {
                    "run_id": run_id,
                    "fetched_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "jobs": jobs,
                },
            )
        except Exception:  # noqa: BLE001 - cache write is best-effort
            pass
    return jobs, True


def _fetch_releases(
    gh: Any,
    repo: str,
    release_runs: list[dict[str, Any]],
    *,
    warnings: list[dict[str, str]],
    warn: Callable[..., None],
    at: str,
) -> tuple[list[dict[str, Any]], bool, str | None]:
    try:
        payload = gh.get_json(f"/repos/{repo}/releases", params={"per_page": 50})
        raw_releases = payload if isinstance(payload, list) else (payload or {}).get("releases")
        if not isinstance(raw_releases, list):
            raise ValueError("GitHub releases response has no list")
        entries = []
        for raw in raw_releases:
            if not isinstance(raw, dict) or raw.get("draft"):
                continue
            entry = releases_mod.normalize_release(raw)
            if releases_mod.is_release_tag(entry["tag"]):
                entries.append(entry)
        entries.sort(key=lambda item: str(item.get("released_at") or ""), reverse=True)
        return entries, True, None
    except Exception as exc:  # noqa: BLE001 - fallback to release runs
        error = f"{type(exc).__name__}: {str(exc)[:200]}"
        fallback: list[dict[str, Any]] = []
        seen: set[str] = set()
        for run in release_runs:
            if run.get("event") != "push":
                continue
            tag = str(run.get("head_branch") or "").strip()
            if not releases_mod.is_release_tag(tag) or tag in seen:
                continue
            seen.add(tag)
            fallback.append(
                releases_mod.normalize_release(
                    {
                        "tag": tag,
                        "created_at": run.get("created_at"),
                        "html_url": f"https://github.com/{repo}/releases/tag/{tag}",
                        "source": "run_fallback",
                    }
                )
            )
        fallback.sort(key=lambda item: str(item.get("released_at") or ""), reverse=True)
        if fallback:
            warn(
                warnings,
                export.WARN_RELEASES_FETCH_FAILED,
                f"GitHub releases could not be fetched ({error}); derived {len(fallback)} release(s) from tag-push runs",
                "github:releases",
            )
            return fallback, True, error
        return [], False, error


# ---------------------------------------------------------------------------
# Nightly events
# ---------------------------------------------------------------------------


def _compact_date(local_date_value: str | None) -> str:
    return (local_date_value or "").replace("-", "")


def _nightly_events(
    days: list[dict[str, Any]],
    *,
    manifests: list[dict[str, Any]],
    tags: dict[str, Any],
    tags_available: bool,
    runs_available: bool,
    tz: Any,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    if not runs_available:
        return events

    def add(day: dict[str, Any], kind: str, severity: str, message: str, url: str | None) -> None:
        events.append(
            {
                "date": day["date"],
                "local_date": day["local_date"],
                "type": kind,
                "severity": severity,
                "message": message,
                "url": url,
            }
        )

    for day in sorted(days, key=lambda item: item["date"]):
        run = day.get("run")
        if not run:
            continue
        run_number = run.get("run_number")
        conclusion = str(run.get("conclusion") or "").lower()
        if not infer.run_is_complete(run):
            add(
                day,
                "pending",
                "info",
                f"Nightly run #{run_number} is queued or in progress.",
                run.get("html_url"),
            )
            continue
        failed_builds: list[str] = []
        passed_builds: list[str] = []
        for cell in (day.get("platforms") or {}).values():
            job = cell.get("job")
            state = infer.job_state_of(job)
            name = f"build {cell.get('platform')}-{cell.get('device')}"
            if state == "failed":
                failed_builds.append(name)
            elif state == "success":
                passed_builds.append(name)
        merge_failed: list[str] = []
        merge_skipped: list[str] = []
        merge_passed: list[str] = []
        for device, job in (day.get("merge_jobs") or {}).items():
            state = infer.job_state_of(job)
            if state == "failed":
                merge_failed.append(device)
            elif state == "skipped":
                merge_skipped.append(device)
            elif state == "success":
                merge_passed.append(device)
        if conclusion in _FAILURE:
            details: list[str] = []
            if failed_builds:
                details.append(", ".join(failed_builds) + " failed")
            if passed_builds:
                details.append(", ".join(passed_builds) + " passed")
            if merge_failed:
                details.append("merge failed for " + ", ".join(merge_failed))
            if merge_skipped:
                details.append("merge skipped")
            message = f"Nightly run #{run_number} failed"
            message += (": " + "; ".join(details) + ".") if details else "."
            add(day, "build_failed", "error", message, run.get("html_url"))
        for device in merge_failed:
            merge_job = (day.get("merge_jobs") or {}).get(device) or {}
            add(
                day,
                "merge_failed",
                "error",
                f"Merge for {device} multi-arch manifest failed; {device} manifest was not updated.",
                merge_job.get("html_url") or run.get("html_url"),
            )
        for key, cell in (day.get("images") or {}).items():
            if cell.get("status") == "missing":
                add(
                    day,
                    "tag_missing",
                    "warning",
                    f"{key} manifest tag {cell.get('tag')} was not updated on {day['local_date']}: {cell.get('reason')}.",
                    (cell.get("job") or {}).get("html_url") or run.get("html_url"),
                )

    # Current stale-tag signals: compare the latest run day with each tag's
    # last update (mutable nightly tags; the latest run should have refreshed).
    run_days = [day for day in days if day.get("run")]
    if run_days:
        latest_day = max(run_days, key=lambda day: day["date"])
        latest_run = latest_day.get("run") or {}
        if tags_available:
            for manifest in manifests:
                tag = tags.get(manifest["tag"])
                if not tag:
                    continue
                tag_day = infer.local_day(tag.get("last_updated"), tz)
                if tag_day and tag_day < latest_day["date"]:
                    add(
                        latest_day,
                        "stale_tag",
                        "warning",
                        f"{manifest['key']} manifest is stale: {manifest['tag']} was last updated "
                        f"{infer.local_date(tag.get('last_updated'), tz)}; the "
                        f"{latest_day['local_date']} nightly run (#{latest_run.get('run_number')}) "
                        "did not update it.",
                        latest_run.get("html_url"),
                    )

    # Recovery: a run day back to all available after a failed/missing run day.
    previous_status: str | None = None
    previous_day: dict[str, Any] | None = None
    for day in sorted(run_days, key=lambda item: item["date"]):
        status = day.get("status")
        if (
            previous_day is not None
            and status == "all_available"
            and previous_status in ("failed", "missing")
        ):
            add(
                day,
                "recovered",
                "success",
                f"All nightly manifests available again after {previous_status} on {previous_day['local_date']}.",
                (day.get("run") or {}).get("html_url"),
            )
        if status in ("all_available", "failed", "missing", "pending", "unknown"):
            previous_status = status
            previous_day = day

    events.sort(
        key=lambda event: (
            event.get("date") or "",
            -_SEVERITY_ORDER.get(event.get("severity"), 9),
        ),
        reverse=True,
    )
    return events


# ---------------------------------------------------------------------------
# CANN
# ---------------------------------------------------------------------------


def _release_images_for_cann(
    releases: list[dict[str, Any]], *, release_cann: str
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for release in releases:
        expected_cann = release.get("expected_cann")
        if expected_cann != release_cann:
            continue
        for device, cell in (release.get("images") or {}).items():
            if cell.get("status") == "available" and cell.get("tag"):
                out.append(
                    {
                        "tag": cell["tag"],
                        "release": release["tag"],
                        "device": device,
                        "cann": expected_cann,
                    }
                )
    return out


def _build_cann(
    cfg: DockerImagesConfig,
    data_path: Path | None,
    cache_root: Path | None,
    ci: dict[str, Any],
    *,
    release_images: list[dict[str, Any]],
    today_local: Any,
    now_utc: datetime,
    generated_at: str,
    use_cache: bool,
    cann_session: requests.Session | None,
    warn: Callable[..., None],
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    warnings: list[dict[str, str]] = []
    cache = cann_mod.load_cache(data_path) if (use_cache and data_path is not None) else None
    cache_dt = infer.parse_ts(cache.get("captured_at")) if cache else None
    cache_fresh = bool(
        cache
        and cache_dt is not None
        and (now_utc - cache_dt).total_seconds() < cfg.cann.cache_ttl_hours * 3600
    )
    cache_mode = "none"
    cache_captured_at: str | None = None
    entries: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    release_list_available = False
    release_list_reason: str | None = None

    if cache_fresh and cache is not None:
        entries = list(cache.get("entries") or [])
        sources = list(cache.get("sources") or [])
        cache_mode = "fresh_cache"
        cache_captured_at = cache.get("captured_at")
        release_list_available = bool(entries)
        if not entries:
            release_list_reason = "cached CANN snapshot is empty"
    else:
        docs = cann_mod.fetch_cann_sources(cfg.cann.sources, session=cann_session, timeout=30.0)
        texts = docs.get("texts") or {}
        source_status = {entry.get("name"): entry for entry in docs.get("sources") or []}
        bulletins = cann_mod.parse_product_bulletins(texts.get("bulletins_md", ""))
        history = cann_mod.parse_download_history(texts.get("download_md", ""))
        bulletins_status = source_status.get("bulletins_md", {}).get("status", "not_fetched")
        download_status = source_status.get("download_md", {}).get("status", "not_fetched")
        if bulletins or history:
            entries = cann_mod.merge_cann_entries(
                bulletins,
                history,
                now_date=today_local,
                history_days=cfg.cann.history_days,
                ci_version=ci["cann_version"],
            )
        sources = [
            source_status.get(name)
            or {"name": name, "url": getattr(cfg.cann.sources, name), "status": "not_fetched", "note": None}
            for name in ("bulletins_md", "download_md", "release_notes", "compatibility")
        ]
        if bulletins_status != "ok":
            warn(
                warnings,
                export.WARN_CANN_SOURCE_FAILED,
                f"CANN product bulletins source {bulletins_status}: "
                f"{source_status.get('bulletins_md', {}).get('note') or 'no detail'}",
                "cann:product_bulletins",
            )
        if download_status != "ok":
            warn(
                warnings,
                export.WARN_CANN_SOURCE_FAILED,
                f"CANN download-history source {download_status}: "
                f"{source_status.get('download_md', {}).get('note') or 'no detail'}",
                "cann:download_history",
            )
        if entries:
            cache_mode = "live"
            cache_captured_at = generated_at
            release_list_available = True
            if use_cache and data_path is not None and bulletins_status == "ok" and download_status == "ok":
                cann_mod.save_cache(
                    data_path, entries, captured_at=now_utc, sources=sources
                )
        if not entries:
            # Live fetch produced nothing: fall back to any cached snapshot.
            stale = cann_mod.load_cache(data_path) if (use_cache and data_path is not None) else None
            if stale and stale.get("entries"):
                entries = list(stale["entries"])
                sources = list(stale.get("sources") or sources)
                cache_mode = "cache"
                cache_captured_at = stale.get("captured_at")
                release_list_available = True
                warn(
                    warnings,
                    export.WARN_CANN_FETCH_FAILED,
                    "official CANN pages could not be parsed; using cached snapshot captured "
                    f"{cache_captured_at}",
                    "cann",
                )
            else:
                cache_mode = "none"
                release_list_available = False
                release_list_reason = (
                    "official CANN pages returned no parseable release list and no cache exists"
                )
                warn(
                    warnings,
                    export.WARN_CANN_FETCH_FAILED,
                    "official CANN pages returned no parseable release list"
                    + (
                        f" (product bulletins: {bulletins_status}; download history: {download_status})"
                    ),
                    "cann",
                )
                warn(
                    warnings,
                    export.WARN_CANN_RELEASE_LIST_UNAVAILABLE,
                    "CANN release list unavailable; CI track facts are still shown",
                    "cann",
                )

    cache_age_hours: float | None = None
    if cache_captured_at:
        captured_dt = infer.parse_ts(cache_captured_at)
        if captured_dt is not None:
            cache_age_hours = round((now_utc - captured_dt).total_seconds() / 3600, 2)
    rows = cann_mod.build_cann_rows(
        entries,
        ci_version=ci["cann_version"],
        ci_tracks=ci["tracks"],
        release_images=release_images,
        release_cann=ci["release_cann"],
        now_date=today_local,
    )
    signals = cann_mod.build_signals(
        rows,
        cache_mode=cache_mode,
        cache_captured_at=cache_captured_at,
        release_list_available=release_list_available,
        release_list_reason=release_list_reason,
    )
    sources_public = []
    for source in sources:
        item = dict(source)
        if cache_mode in ("cache",) and item.get("status") == "ok":
            item["note"] = (item.get("note") or "") + " (served from cached snapshot)"
        sources_public.append(item)
    pending: list[dict[str, str]] = []
    if not release_list_available:
        pending.append(
            {
                "id": "cann_releases",
                "note": release_list_reason or "CANN release list unavailable",
            }
        )
    document = {
        "schema_version": export.SCHEMA_VERSION,
        "generated_at": generated_at,
        "timezone": cfg.timezone,
        "source": export.source_block(cfg.github.repo),
        "available": True,
        "degraded": bool(warnings),
        "warnings": list(warnings),
        "cache": {
            "mode": cache_mode,
            "captured_at": cache_captured_at,
            "ttl_hours": cfg.cann.cache_ttl_hours,
            "age_hours": cache_age_hours,
        },
        "release_list": {
            "available": release_list_available,
            "reason": release_list_reason,
        },
        "ci": ci,
        "links": {
            "bulletins": cfg.cann.sources.bulletins_html,
            "download": cfg.cann.sources.download_html,
            "release_notes": cfg.cann.sources.release_notes,
            "compatibility": cfg.cann.sources.compatibility,
        },
        "sources": sources_public,
        "latest_stable": rows["latest_stable"],
        "latest_stable_released_at": rows["latest_stable_released_at"],
        "stable": rows["stable"],
        "prereleases": rows["prereleases"],
        "rows": rows["rows"],
        "summary": rows["summary"],
        "signals": signals,
        "pending": pending,
        "notes": [
            "Newest / CI lag / not-in-CI use stable releases only; alpha/beta/RC releases are listed separately and excluded from those conclusions.",
            "CI CANN version and kernel tag are read from the current nightly/release workflows (config is the fallback).",
            "Release dates and links come from official Ascend product bulletins and the historical download list; the CANN 9.2.0 release-notes page is anti-bot protected in automated fetches (recorded as blocked in sources).",
            "This is the technical CI CANN track, not a business-required CANN list.",
        ],
    }
    return document, warnings
