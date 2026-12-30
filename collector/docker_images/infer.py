"""Pure inference for the Docker Images nightly availability grid.

Docker Hub only exposes **current** tags and the nightly tag is mutable, so a
past day is inferred with this priority:

1. an explicit tag update observed on that day (current Docker Hub tag's
   ``last_updated`` in Asia/Shanghai, or a local daily snapshot captured after
   the day's run finished);
2. the run's own build/merge jobs (a successful merge means the multi-arch
   manifest was published; a failed build/merge means it was not);
3. otherwise ``unknown`` — never ``available`` and never a guess.

Statuses are technical: ``available`` / ``failed`` / ``missing`` / ``pending``
/ ``not_run`` / ``unknown`` (plus ``not_built`` for a release device the tag's
own workflow did not build). The expected set is the workflow matrix, not a
business-required list (those rules stay pending).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from collector.common.timeutil import SHANGHAI, UTC, parse_utc

FAILURE_CONCLUSIONS = frozenset({"failure", "timed_out", "startup_failure"})
SUCCESS_CONCLUSIONS = frozenset({"success"})
NO_VERDICT_CONCLUSIONS = frozenset({"cancelled", "skipped", "neutral", "stale"})
CELL_STATUSES = ("available", "failed", "missing", "pending", "not_run", "unknown")
TAG_STATES = ("updated", "newer", "older", "missing", "unavailable")

_BUILD_RE = re.compile(r"^build (amd64|arm64)-([A-Za-z0-9_]+)$")
_MERGE_RE = re.compile(r"^merge multi-arch manifest \(([^,]+), ([A-Za-z0-9_]+)\)$")
_MERGE_GENERIC_RE = re.compile(r"^merge multi-arch manifest$")


def parse_ts(value: Any) -> datetime | None:
    """Parse an ISO timestamp (``Z`` or offset) into an aware UTC datetime."""
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return parse_utc(value.strip())
    except (ValueError, TypeError):
        return None


def local_day(value: Any, tz: timezone | Any = SHANGHAI) -> str:
    """Return the Asia/Shanghai calendar day as ``YYYYMMDD`` (or ``""``)."""
    parsed = parse_ts(value)
    if parsed is None:
        return ""
    return parsed.astimezone(tz).strftime("%Y%m%d")


def local_date(value: Any, tz: timezone | Any = SHANGHAI) -> str:
    """Return the Asia/Shanghai calendar day as ``YYYY-MM-DD`` (or ``""``)."""
    parsed = parse_ts(value)
    if parsed is None:
        return ""
    return parsed.astimezone(tz).date().isoformat()


def date_to_compact(local_date_value: str) -> str:
    return local_date_value.replace("-", "")


def compact_to_date(compact: str) -> str:
    return f"{compact[0:4]}-{compact[4:6]}-{compact[6:8]}" if len(compact) == 8 else compact


def day_window(now: datetime, days: int, tz: Any = SHANGHAI) -> list[dict[str, str]]:
    """Return ``days`` local days ending at ``now``'s local date (newest first)."""
    if days <= 0:
        raise ValueError("days must be positive")
    end = now.astimezone(tz).date()
    out: list[dict[str, str]] = []
    for offset in range(days):
        current = end - timedelta(days=offset)
        compact = current.strftime("%Y%m%d")
        out.append({"date": compact, "local_date": current.isoformat()})
    return out



def normalize_run(raw: Any) -> dict[str, Any]:
    """Normalize a GitHub Actions workflow-run object."""
    if not isinstance(raw, dict):
        raise ValueError("run must be a mapping")
    return {
        "id": raw.get("id"),
        "run_number": raw.get("run_number"),
        "status": raw.get("status"),
        "conclusion": raw.get("conclusion"),
        "event": raw.get("event"),
        "created_at": raw.get("created_at"),
        "updated_at": raw.get("updated_at"),
        "run_started_at": raw.get("run_started_at"),
        "html_url": raw.get("html_url"),
        "head_branch": raw.get("head_branch"),
        "head_sha": raw.get("head_sha"),
        "display_title": raw.get("display_title"),
        "actor": (raw.get("actor") or {}).get("login") if isinstance(raw.get("actor"), dict) else raw.get("actor"),
    }


def normalize_job(raw: Any) -> dict[str, Any]:
    """Normalize a GitHub Actions job object."""
    if not isinstance(raw, dict):
        raise ValueError("job must be a mapping")
    return {
        "id": raw.get("id"),
        "run_id": raw.get("run_id"),
        "name": raw.get("name") or "",
        "status": raw.get("status"),
        "conclusion": raw.get("conclusion"),
        "started_at": raw.get("started_at"),
        "completed_at": raw.get("completed_at"),
        "html_url": raw.get("html_url"),
    }


def run_is_complete(run: dict[str, Any] | None) -> bool:
    if not run:
        return False
    if run.get("status"):
        return run.get("status") == "completed"
    return run.get("conclusion") is not None


def _run_sort_key(run: dict[str, Any]) -> str:
    return str(run.get("created_at") or "")


def select_representative_run(runs: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    """Pick the run that explains a day's images (AMD's rule).

    Prefer the newest completed success (a succeeded publish decides the day),
    then an unfinished run, then a completed run with a verdict, then the
    newest run. Cancelled/skipped runs never decide a day over a verdict run.
    """
    if not runs:
        return None
    ordered = sorted(runs, key=_run_sort_key, reverse=True)
    for run in ordered:
        if run_is_complete(run) and run.get("conclusion") == "success":
            return run
    for run in ordered:
        if not run_is_complete(run):
            return run
    for run in ordered:
        if run_is_complete(run) and run.get("conclusion") not in NO_VERDICT_CONCLUSIONS:
            return run
    return ordered[0]


def classify_jobs(jobs: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Split normalized jobs into build/merge evidence by device/platform."""
    builds: dict[str, dict[str, Any]] = {}
    merges: dict[str, dict[str, Any]] = {}
    merge_generic: dict[str, Any] | None = None
    cann_by_device: dict[str, str] = {}
    version_job: dict[str, Any] | None = None
    for job in jobs or []:
        name = str(job.get("name") or "")
        if name == "version":
            version_job = job
            continue
        match = _BUILD_RE.match(name)
        if match:
            platform, device = match.groups()
            builds[f"{device}-{platform}"] = job
            continue
        match = _MERGE_RE.match(name)
        if match:
            cann, device = match.groups()
            merges[device] = job
            cann_by_device[device] = cann.strip()
            continue
        if _MERGE_GENERIC_RE.match(name):
            merge_generic = job
    return {
        "builds": builds,
        "merges": merges,
        "merge_generic": merge_generic,
        "cann_by_device": cann_by_device,
        "version_job": version_job,
    }


def build_for_device(
    jobs_info: dict[str, Any], device: str, platform: str
) -> dict[str, Any] | None:
    return (jobs_info.get("builds") or {}).get(f"{device}-{platform}")


def merge_for_device(
    jobs_info: dict[str, Any], device: str
) -> dict[str, Any] | None:
    merges = jobs_info.get("merges") or {}
    if device in merges:
        return merges[device]
    generic = jobs_info.get("merge_generic")
    if generic is not None and job_state_of(generic) == "skipped":
        return generic
    return None


def job_state_of(job: dict[str, Any] | None) -> str:
    """Map a job to ``success`` / ``failed`` / ``skipped`` / ``absent``."""
    if not job:
        return "absent"
    conclusion = str(job.get("conclusion") or "").lower()
    if conclusion == "success":
        return "success"
    if conclusion in FAILURE_CONCLUSIONS:
        return "failed"
    if conclusion in ("skipped", "cancelled", "neutral"):
        return "skipped"
    return "absent"


def failure_state_of(job: dict[str, Any] | None) -> str:
    """Map a job to ``failed`` / ``success`` / ``skipped`` (for evidence)."""
    return job_state_of(job)


def manifest_job_state(
    jobs_info: dict[str, Any],
    device: str,
    platforms: tuple[str, ...] | list[str],
    *,
    jobs_available: bool = True,
    run: dict[str, Any] | None = None,
) -> str:
    """Return the evidence state for a device's multi-arch manifest."""
    if not jobs_available:
        return "absent"
    merge = merge_for_device(jobs_info, device)
    if merge is not None:
        state = job_state_of(merge)
        if state in ("failed", "success", "skipped"):
            return state
    build_states = [
        job_state_of(build_for_device(jobs_info, device, platform))
        for platform in platforms
    ]
    if any(state == "failed" for state in build_states):
        return "failed"
    generic = jobs_info.get("merge_generic")
    if generic is not None:
        generic_state = job_state_of(generic)
        if generic_state == "failed":
            return "failed"
        if generic_state == "skipped":
            return "skipped"
        if generic_state == "success" and build_states and all(
            state == "success" for state in build_states
        ):
            return "success"
    if build_states and all(state == "skipped" for state in build_states):
        return "skipped"
    if (
        run
        and str(run.get("conclusion") or "").lower() in SUCCESS_CONCLUSIONS
        and build_states
        and all(state == "success" for state in build_states)
        and generic is None
        and merge is None
    ):
        # All platform builds passed and the run succeeded, but no merge job
        # was found (e.g. an older workflow without a merge job). The manifest
        # cannot be confirmed from jobs alone.
        return "absent"
    return "absent"


def failed_jobs_for(
    jobs_info: dict[str, Any], device: str, platforms: tuple[str, ...] | list[str]
) -> list[dict[str, Any]]:
    """Return failed/skipped build or merge jobs for ``device``."""
    failed: list[dict[str, Any]] = []
    for platform in platforms:
        job = build_for_device(jobs_info, device, platform)
        if job is not None and job_state_of(job) in ("failed", "skipped"):
            failed.append(job)
    merge = merge_for_device(jobs_info, device)
    if merge is not None and job_state_of(merge) in ("failed", "skipped"):
        failed.append(merge)
    return failed


def tag_state(
    tag: dict[str, Any] | None, day_date: str, *, tag_available: bool, tz: Any = SHANGHAI
) -> str:
    """Classify a current tag relative to ``day_date`` (``YYYYMMDD``)."""
    if not tag_available:
        return "unavailable"
    if not tag:
        return "missing"
    updated_day = local_day(tag.get("last_updated"), tz)
    if not updated_day:
        return "unavailable"
    if updated_day == day_date:
        return "updated"
    if updated_day > day_date:
        return "newer"
    return "older"


def snapshot_tag_state(
    snapshots: list[dict[str, Any]] | None,
    run: dict[str, Any] | None,
    tag_name: str,
    day_date: str,
    *,
    tz: Any = SHANGHAI,
    schedule_utc: str = "14:00",
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Return snapshot evidence for a day, only when captured after its run.

    A snapshot is usable for day D when captured at/after the run finished and
    before the next day's scheduled run. Snapshots are captured by the
    collector under ``data/cache/docker-images/snapshots/``.
    """
    if not snapshots or run is None or not run_is_complete(run):
        return None
    run_end = parse_ts(run.get("updated_at") or run.get("completed_at") or run.get("created_at"))
    if run_end is None:
        return None
    day = date(int(day_date[0:4]), int(day_date[4:6]), int(day_date[6:8]))
    hours, minutes = (int(part) for part in schedule_utc.split(":"))
    # Next local day's schedule, expressed in UTC. With the current 14:00 UTC
    # cron the UTC day equals the Beijing day (22:00); use explicit +1 day on
    # the UTC date to bound the window.
    next_bound = datetime(day.year, day.month, day.day, hours, minutes, tzinfo=UTC) + timedelta(days=1)
    usable: list[dict[str, Any]] = []
    for snapshot in snapshots:
        captured = snapshot.get("captured_at_dt") or parse_ts(snapshot.get("captured_at"))
        if captured is None:
            continue
        if not (run_end <= captured < next_bound):
            continue
        tags = snapshot.get("tags")
        if not isinstance(tags, dict):
            continue
        usable.append(snapshot)
    if not usable:
        return None
    chosen = usable[-1]
    tags = chosen.get("tags") or {}
    tag = tags.get(tag_name)
    if tag is None:
        state = "absent"
    elif local_day(tag.get("last_updated"), tz) == day_date:
        state = "updated"
    else:
        state = "stale"
    return {
        "state": state,
        "captured_at": chosen.get("captured_at"),
        "snapshot": chosen.get("name"),
        "tag": tag,
    }


def decide_cell(
    *,
    day_date: str,
    run: dict[str, Any] | None,
    tag: dict[str, Any] | None,
    tag_available: bool,
    snapshot: dict[str, Any] | None,
    job_state: str,
    run_jobs_available: bool,
    runs_available: bool,
    tz: Any = SHANGHAI,
) -> dict[str, Any]:
    """Return ``{status, provenance, reason, inferred}`` for one image cell."""
    tstate = tag_state(tag, day_date, tag_available=tag_available, tz=tz)
    snapshot_state = snapshot.get("state") if snapshot else None
    tag_day = local_date(tag.get("last_updated"), tz) if tag and tag_available else None

    def result(status: str, provenance: str, reason: str) -> dict[str, Any]:
        return {
            "status": status,
            "provenance": provenance,
            "reason": reason,
            "inferred": provenance in ("inferred_run", "snapshot+run"),
        }

    if snapshot_state == "updated":
        return result(
            "available",
            "snapshot",
            f"tag observed in snapshot captured {snapshot.get('captured_at')}",
        )
    if tstate == "updated":
        return result("available", "tag", f"Docker Hub tag last updated {tag_day}")

    if not runs_available:
        return result("unknown", "none", "workflow run history unavailable; no snapshot for this day")
    if run is None:
        return result("not_run", "none", "workflow did not run for this day")
    if not run_is_complete(run):
        return result("pending", "run", "workflow run is queued or in progress")

    conclusion = str(run.get("conclusion") or "").lower()
    failed_run = conclusion in FAILURE_CONCLUSIONS
    succeeded_run = conclusion in SUCCESS_CONCLUSIONS
    prefix = ""
    if snapshot_state in ("stale", "absent"):
        prefix = f"snapshot captured after the run shows the tag {snapshot_state}; "
    if snapshot_state in ("stale", "absent"):
        if job_state == "failed":
            return result("failed", "snapshot+run", prefix + "build/merge job failed")
        if job_state == "success":
            return result(
                "missing",
                "snapshot+run",
                prefix + "job succeeded but the tag was not updated",
            )
        if failed_run:
            return result("failed", "snapshot", prefix + "run failed")
        if succeeded_run:
            return result(
                "missing",
                "snapshot+run",
                prefix + "run succeeded but the tag was not updated",
            )
        return result("unknown", "none", prefix + "could not attribute a verdict")
    if job_state == "failed":
        return result("failed", "jobs", "build or merge job failed; tag not updated for this day")
    if job_state == "skipped":
        if failed_run:
            return result("failed", "jobs", "build/merge job was skipped after a failure")
        if succeeded_run:
            return result("missing", "jobs", "run succeeded but the build/merge job was skipped")
        return result("unknown", "jobs", "build/merge job skipped without a run verdict")
    if job_state == "success":
        if tstate in ("older", "missing"):
            return result("missing", "inferred_run", "build/merge succeeded but the tag is not updated or not found on Docker Hub")
        if tstate == "newer":
            return result(
                "available",
                "inferred_run",
                "build/merge succeeded; the current tag now points to a later update",
            )
        return result(
            "available",
            "inferred_run",
            "build/merge succeeded; Docker Hub tags were unavailable for verification",
        )
    if not run_jobs_available:
        if failed_run:
            return result("failed", "run", "run failed; job list unavailable")
        if succeeded_run:
            if tstate in ("older", "missing"):
                return result("missing", "run", "run succeeded but the tag was not updated for this day")
            return result("unknown", "none", "run succeeded; job list and tag update unavailable")
        return result("unknown", "none", "no run verdict and no job list")
    if failed_run:
        return result("failed", "run", "run failed; no passing merge/build job found")
    if succeeded_run:
        if tstate in ("older", "missing"):
            return result("missing", "run", "run succeeded but the tag was not updated or not found")
        return result("unknown", "none", "run succeeded but no merge/build job could be attributed")
    return result("unknown", "none", "run has no verdict")


def _job_summary(job: dict[str, Any] | None) -> dict[str, Any] | None:
    if not job:
        return None
    return {
        "id": job.get("id"),
        "name": job.get("name"),
        "status": job.get("status"),
        "conclusion": job.get("conclusion"),
        "html_url": job.get("html_url"),
    }


def infer_day(
    *,
    day_date: str,
    local_date_value: str,
    run: dict[str, Any] | None,
    runs: list[dict[str, Any]],
    jobs: list[dict[str, Any]] | None,
    jobs_available: bool,
    tags: dict[str, Any] | None,
    dockerhub_available: bool,
    runs_available: bool,
    snapshots: list[dict[str, Any]] | None,
    now: datetime | None,
    tz: Any,
    schedule_utc: str,
    manifests: list[dict[str, Any]],
    platforms: list[str],
) -> dict[str, Any]:
    """Build one grid day (two manifest columns + platform detail)."""
    jobs_info = classify_jobs(jobs)
    images: dict[str, dict[str, Any]] = {}
    platform_cells: dict[str, dict[str, Any]] = {}
    merge_jobs: dict[str, dict[str, Any] | None] = {}
    for manifest in manifests:
        device = manifest["device"]
        tag_name = manifest["tag"]
        tag = (tags or {}).get(tag_name) if dockerhub_available else None
        snapshot = snapshot_tag_state(
            snapshots,
            run,
            tag_name,
            day_date,
            tz=tz,
            schedule_utc=schedule_utc,
            now=now,
        )
        state = manifest_job_state(
            jobs_info, device, platforms, jobs_available=jobs_available, run=run
        )
        decision = decide_cell(
            day_date=day_date,
            run=run,
            tag=tag,
            tag_available=dockerhub_available,
            snapshot=snapshot,
            job_state=state,
            run_jobs_available=jobs_available,
            runs_available=runs_available,
            tz=tz,
        )
        merge_job = merge_for_device(jobs_info, device)
        failed = failed_jobs_for(jobs_info, device, platforms)
        evidence_job = merge_job
        if state == "failed" and failed:
            evidence_job = failed[0]
        images[manifest["key"]] = {
            "key": manifest["key"],
            "label": manifest.get("label"),
            "device": device,
            "cann": manifest.get("cann"),
            "tag": tag_name,
            "status": decision["status"],
            "provenance": decision["provenance"],
            "inferred": decision["inferred"],
            "reason": decision["reason"],
            "tag_last_updated": (tag or {}).get("last_updated") if tag else None,
            "tag_updated_day": local_day((tag or {}).get("last_updated"), tz) if tag else None,
            "snapshot_at": snapshot.get("captured_at") if snapshot else None,
            "snapshot_name": snapshot.get("snapshot") if snapshot else None,
            "job": _job_summary(evidence_job),
            "merge_job": _job_summary(merge_job),
            "failed_jobs": [_job_summary(job) for job in failed if job],
            "platforms": {},
        }
        merge_jobs[device] = _job_summary(merge_job)
        for platform in platforms:
            platform_tag = f"{tag_name}-{platform}"
            platform_tag_obj = (tags or {}).get(platform_tag) if dockerhub_available else None
            platform_snapshot = snapshot_tag_state(
                snapshots,
                run,
                platform_tag,
                day_date,
                tz=tz,
                schedule_utc=schedule_utc,
                now=now,
            )
            build_job = build_for_device(jobs_info, device, platform)
            platform_state = job_state_of(build_job) if jobs_available else "absent"
            platform_decision = decide_cell(
                day_date=day_date,
                run=run,
                tag=platform_tag_obj,
                tag_available=dockerhub_available,
                snapshot=platform_snapshot,
                job_state=platform_state,
                run_jobs_available=jobs_available,
                runs_available=runs_available,
                tz=tz,
            )
            cell = {
                "key": f"{device}-{platform}",
                "device": device,
                "platform": platform,
                "tag": platform_tag,
                "status": platform_decision["status"],
                "provenance": platform_decision["provenance"],
                "inferred": platform_decision["inferred"],
                "reason": platform_decision["reason"],
                "tag_last_updated": (platform_tag_obj or {}).get("last_updated") if platform_tag_obj else None,
                "tag_updated_day": local_day((platform_tag_obj or {}).get("last_updated"), tz) if platform_tag_obj else None,
                "snapshot_at": platform_snapshot.get("captured_at") if platform_snapshot else None,
                "job": _job_summary(build_job),
            }
            platform_cells[f"{device}-{platform}"] = cell
            images[manifest["key"]]["platforms"][platform] = {
                "platform": platform,
                "status": cell["status"],
                "tag": platform_tag,
                "provenance": cell["provenance"],
                "inferred": cell["inferred"],
                "tag_last_updated": cell["tag_last_updated"],
                "job": cell["job"],
            }

    counts = {status: 0 for status in CELL_STATUSES}
    for cell in images.values():
        counts[cell["status"]] = counts.get(cell["status"], 0) + 1
    statuses = [cell["status"] for cell in images.values()]
    if counts["failed"]:
        day_status = "failed"
    elif counts["missing"]:
        day_status = "missing"
    elif counts["pending"]:
        day_status = "pending"
    elif counts["unknown"]:
        day_status = "unknown"
    elif statuses and counts["available"] == len(statuses):
        day_status = "all_available"
    elif statuses and counts["not_run"] == len(statuses):
        day_status = "not_run"
    else:
        day_status = "unknown"
    return {
        "date": day_date,
        "local_date": local_date_value,
        "status": day_status,
        "run": run,
        "runs": runs,
        "images": images,
        "platforms": platform_cells,
        "merge_jobs": merge_jobs,
        "snapshot_at": next(
            (
                cell["snapshot_at"]
                for cell in images.values()
                if cell.get("snapshot_at")
            ),
            None,
        ),
        "checked": len(statuses),
        "available": counts["available"],
        "failed": counts["failed"],
        "missing": counts["missing"],
        "pending": counts["pending"],
        "not_run": counts["not_run"],
        "unknown": counts["unknown"],
        "inferred": any(cell["inferred"] for cell in images.values()),
    }


def previous_verdict_runs(
    days: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return days that had a scheduled/manual run, oldest first."""
    chosen = [day for day in days if day.get("run")]
    return sorted(chosen, key=lambda day: day["date"])
