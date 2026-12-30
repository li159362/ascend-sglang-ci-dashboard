"""Pure inference tests for the Docker Images nightly grid."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from collector.common.timeutil import parse_utc
from collector.docker_images import infer
from collector.docker_images.config import load_config
from tests.unit.docker_images.fixtures import CONFIG_PATH
from tests.unit.docker_images.support import FIXTURES, FakeDockerHub, fixture_json

TZ = ZoneInfo("Asia/Shanghai")
NOW = parse_utc("2026-12-30T09:40:00Z")
SCHEDULE = "14:00"


def jobs_for(name: str) -> list[dict]:
    return [infer.normalize_job(job) for job in fixture_json(name)["jobs"]]


def runs_for(name: str) -> list[dict]:
    return [infer.normalize_run(run) for run in fixture_json(name)["workflow_runs"]]


def tags() -> dict:
    return FakeDockerHub().fetch_tags("lmsysorg/sglang-npu-nightly")["tags"]


def manifests() -> list[dict]:
    config = load_config(CONFIG_PATH)
    return [
        {
            "key": m.key,
            "label": m.label,
            "device": m.device,
            "cann": m.cann,
            "tag": m.tag,
        }
        for m in config.nightly.manifests
    ]


def snapshot(name: str = "2026-12-30.json", captured: str = "2026-12-30T09:40:00Z") -> dict:
    return {
        "name": name,
        "captured_at": captured,
        "captured_at_dt": parse_utc(captured),
        "tags": tags(),
    }


def run(**overrides) -> dict:
    values = {
        "id": 1,
        "run_number": 100,
        "status": "completed",
        "conclusion": "success",
        "event": "schedule",
        "created_at": "2026-12-29T14:10:24Z",
        "updated_at": "2026-12-29T14:29:15Z",
        "html_url": "https://github.com/sgl-project/sglang/actions/runs/1",
    }
    values.update(overrides)
    return values


# --- day window / run selection --------------------------------------------


def test_day_window_is_descending_beijing_days() -> None:
    window = infer.day_window(NOW, 3, TZ)
    assert [item["local_date"] for item in window] == ["2026-12-30", "2026-12-29", "2026-12-28"]
    assert [item["date"] for item in window] == ["20261230", "20261229", "20261228"]


def test_day_window_rejects_non_positive() -> None:
    with pytest.raises(ValueError):
        infer.day_window(NOW, 0, TZ)


def test_run_selection_prefers_success_over_newer_failure_and_in_progress() -> None:
    success = run(id=1, conclusion="success", created_at="2026-12-28T14:10:00Z")
    failure = run(id=2, conclusion="failure", created_at="2026-12-28T16:00:00Z")
    running = run(id=3, status="in_progress", conclusion=None, created_at="2026-12-28T18:00:00Z")
    assert infer.select_representative_run([failure, success, running])["id"] == 1
    assert infer.select_representative_run([failure, running])["id"] == 3
    cancelled = run(id=4, conclusion="cancelled", created_at="2026-12-28T19:00:00Z")
    assert infer.select_representative_run([failure, cancelled])["id"] == 2
    assert infer.select_representative_run([]) is None


def test_run_is_complete_uses_status_then_conclusion() -> None:
    assert infer.run_is_complete({"status": "completed", "conclusion": None}) is True
    assert infer.run_is_complete({"status": "in_progress", "conclusion": None}) is False
    assert infer.run_is_complete({"conclusion": "success"}) is True
    assert infer.run_is_complete({"status": "completed", "conclusion": "failure"}) is True
    assert infer.run_is_complete(None) is False


# --- job classification -----------------------------------------------------


def test_classify_jobs_real_failure_and_success() -> None:
    failed = infer.classify_jobs(jobs_for("jobs-1524.json"))
    assert set(failed["builds"]) == {"a3-amd64", "a3-arm64", "950-amd64", "950-arm64"}
    assert failed["merges"] == {}
    assert failed["merge_generic"]["conclusion"] == "skipped"
    # The generic skipped merge job makes the manifest state "skipped"; the
    # failed build plus the failed run turn that into a failed cell.
    assert infer.manifest_job_state(failed, "a3", ["amd64", "arm64"]) == "skipped"
    assert infer.manifest_job_state(failed, "950", ["amd64", "arm64"]) == "skipped"
    assert [j["name"] for j in infer.failed_jobs_for(failed, "a3", ["amd64", "arm64"])] == [
        "build arm64-a3",
        "merge multi-arch manifest",
    ]

    succeeded = infer.classify_jobs(jobs_for("jobs-1518.json"))
    assert set(succeeded["merges"]) == {"a3", "950"}
    assert succeeded["cann_by_device"] == {"a3": "9.2.0", "950": "9.2.0"}
    assert infer.manifest_job_state(succeeded, "a3", ["amd64", "arm64"]) == "success"
    assert infer.manifest_job_state(succeeded, "950", ["amd64", "arm64"]) == "success"
    assert infer.failed_jobs_for(succeeded, "a3", ["amd64", "arm64"]) == []


def test_job_state_mapping() -> None:
    assert infer.job_state_of(None) == "absent"
    assert infer.job_state_of({"conclusion": "success"}) == "success"
    assert infer.job_state_of({"conclusion": "failure"}) == "failed"
    assert infer.job_state_of({"conclusion": "timed_out"}) == "failed"
    assert infer.job_state_of({"conclusion": "skipped"}) == "skipped"
    assert infer.job_state_of({"conclusion": "cancelled"}) == "skipped"
    assert infer.job_state_of({"conclusion": None, "status": "in_progress"}) == "absent"


def test_manifest_state_ignores_unattributable_generic_merge() -> None:
    jobs_info = infer.classify_jobs(
        [
            {"name": "build amd64-a3", "conclusion": "success"},
            {"name": "build arm64-a3", "conclusion": "success"},
            {"name": "merge multi-arch manifest", "conclusion": "success"},
        ]
    )
    assert infer.manifest_job_state(jobs_info, "a3", ["amd64", "arm64"]) == "success"
    assert infer.manifest_job_state(jobs_info, "950", ["amd64", "arm64"]) == "absent"


# --- tag / snapshot evidence ------------------------------------------------


def test_tag_state_relative_to_day() -> None:
    tag = {"last_updated": "2026-12-29T14:27:04.847146Z"}
    assert infer.tag_state(tag, "20261229", tag_available=True, tz=TZ) == "updated"
    assert infer.tag_state(tag, "20261228", tag_available=True, tz=TZ) == "newer"
    assert infer.tag_state(tag, "20261230", tag_available=True, tz=TZ) == "older"
    assert infer.tag_state(None, "20261229", tag_available=True, tz=TZ) == "missing"
    assert infer.tag_state(tag, "20261229", tag_available=False, tz=TZ) == "unavailable"
    # 22:27 Beijing on 12/29 is still 12/29 locally; UTC date is the same.
    assert infer.tag_state({"last_updated": "2026-12-29T16:30:00Z"}, "20261229", tag_available=True, tz=TZ) == "newer"


def test_snapshot_evidence_boundaries() -> None:
    failed = runs_for("runs-nightly-schedule.json")[0]
    assert failed["run_number"] == 1524
    snap = snapshot()
    evidence = infer.snapshot_tag_state([snap], failed, "main-cann9.2.0-a3", "20261229", tz=TZ, schedule_utc=SCHEDULE)
    assert evidence is not None
    assert evidence["state"] == "stale"
    assert evidence["snapshot"] == "2026-12-30.json"
    # a3-amd64 was pushed on 12/29 -> updated in the snapshot.
    evidence = infer.snapshot_tag_state([snap], failed, "main-cann9.2.0-a3-amd64", "20261229", tz=TZ, schedule_utc=SCHEDULE)
    assert evidence is not None and evidence["state"] == "updated"
    # A snapshot taken after the next scheduled run is not evidence for 12/29.
    late = snapshot("2026-12-30-late.json", "2026-12-30T14:30:00Z")
    assert infer.snapshot_tag_state([late], failed, "main-cann9.2.0-a3", "20261229", tz=TZ, schedule_utc=SCHEDULE) is None
    # A snapshot taken before the run finished is not evidence.
    early = snapshot("2026-12-29-early.json", "2026-12-29T14:20:00Z")
    assert infer.snapshot_tag_state([early], failed, "main-cann9.2.0-a3", "20261229", tz=TZ, schedule_utc=SCHEDULE) is None
    # A snapshot on the next Beijing evening (before 22:00) is still after 12/29's run.
    next_evening = snapshot("2026-12-30-1800.json", "2026-12-30T10:00:00Z")
    evidence = infer.snapshot_tag_state([next_evening], failed, "main-cann9.2.0-a3", "20261229", tz=TZ, schedule_utc=SCHEDULE)
    assert evidence is not None and evidence["state"] == "stale"
    # Snapshots only apply when the run completed.
    running = run(status="in_progress", conclusion=None, updated_at=None)
    assert infer.snapshot_tag_state([snap], running, "main-cann9.2.0-a3", "20261229", tz=TZ, schedule_utc=SCHEDULE) is None


def test_snapshot_evidence_deleted_tag_is_absent() -> None:
    failed = runs_for("runs-nightly-schedule.json")[0]
    snap = snapshot()
    snap["tags"] = {}
    evidence = infer.snapshot_tag_state([snap], failed, "main-cann9.2.0-a3", "20261229", tz=TZ, schedule_utc=SCHEDULE)
    assert evidence is not None and evidence["state"] == "absent"


# --- decision matrix --------------------------------------------------------


def decide(**overrides) -> dict:
    values = {
        "day_date": "20261229",
        "run": run(conclusion="success", updated_at="2026-12-29T14:29:15Z"),
        "tag": {"last_updated": "2026-12-28T14:34:50Z"},
        "tag_available": True,
        "snapshot": None,
        "job_state": "absent",
        "run_jobs_available": True,
        "runs_available": True,
        "tz": TZ,
    }
    values.update(overrides)
    return infer.decide_cell(**values)


def test_decide_cell_tag_and_snapshot_evidence_win() -> None:
    updated = decide(tag={"last_updated": "2026-12-29T14:34:50Z"})
    assert (updated["status"], updated["provenance"]) == ("available", "tag")
    snap = decide(
        tag=None,
        tag_available=False,
        snapshot={"state": "updated", "captured_at": "2026-12-30T09:40:00Z", "snapshot": "x.json"},
        job_state="failed",
    )
    assert (snap["status"], snap["provenance"]) == ("available", "snapshot")
    assert decide(tag=None, tag_available=False, snapshot=None, job_state="absent")["status"] == "unknown"
    assert decide(runs_available=False)["status"] == "unknown"


def test_decide_cell_failure_and_missing() -> None:
    failed = decide(job_state="failed")
    assert (failed["status"], failed["provenance"]) == ("failed", "jobs")
    skipped = decide(run=run(conclusion="failure"), job_state="skipped")
    assert (skipped["status"], skipped["provenance"]) == ("failed", "jobs")
    missing = decide(
        job_state="success",
        tag={"last_updated": "2026-12-28T14:34:50Z"},
    )
    assert (missing["status"], missing["provenance"], missing["inferred"]) == (
        "missing",
        "inferred_run",
        True,
    )
    inferred = decide(
        job_state="success",
        tag={"last_updated": "2026-12-30T14:34:50Z"},
    )
    assert inferred["status"] == "available" and inferred["inferred"] is True
    stale_snapshot = decide(
        job_state="success",
        snapshot={"state": "stale", "captured_at": "2026-12-30T09:40:00Z", "snapshot": "x.json"},
    )
    assert (stale_snapshot["status"], stale_snapshot["provenance"]) == ("missing", "snapshot+run")
    failed_snapshot = decide(
        run=run(conclusion="failure"),
        job_state="failed",
        snapshot={"state": "stale", "captured_at": "2026-12-30T09:40:00Z", "snapshot": "x.json"},
    )
    assert (failed_snapshot["status"], failed_snapshot["provenance"]) == ("failed", "snapshot+run")


def test_decide_cell_pending_not_run_and_unavailable_jobs() -> None:
    pending = decide(run=run(status="in_progress", conclusion=None, updated_at=None))
    assert (pending["status"], pending["provenance"]) == ("pending", "run")
    not_run = decide(run=None)
    assert (not_run["status"], not_run["provenance"]) == ("not_run", "none")
    no_jobs_failed = decide(run=run(conclusion="failure"), run_jobs_available=False, job_state="absent")
    assert no_jobs_failed["status"] == "failed"
    no_jobs_missing = decide(run=run(conclusion="success"), run_jobs_available=False, job_state="absent")
    assert no_jobs_missing["status"] == "missing"
    no_jobs_unknown = decide(
        run=run(conclusion="success"),
        run_jobs_available=False,
        job_state="absent",
        tag={"last_updated": "2026-12-30T14:00:00Z"},
    )
    assert no_jobs_unknown["status"] == "unknown"
    cancelled = decide(
        run=run(conclusion="cancelled"),
        job_state="absent",
        tag={"last_updated": "2026-12-28T14:34:50Z"},
    )
    assert cancelled["status"] == "unknown"


def test_decide_cell_inferred_available_when_dockerhub_unavailable() -> None:
    inferred = decide(
        tag=None,
        tag_available=False,
        job_state="success",
        snapshot=None,
    )
    assert (inferred["status"], inferred["provenance"], inferred["inferred"]) == (
        "available",
        "inferred_run",
        True,
    )
    # No job evidence and no tags: unknown, never a guess.
    assert decide(tag=None, tag_available=False, job_state="absent")["status"] == "unknown"


# --- full day inference on the real fixture ---------------------------------


def test_infer_day_20261229_real_failure() -> None:
    runs = runs_for("runs-nightly-schedule.json")
    failed_run = next(r for r in runs if r["run_number"] == 1524)
    succeeded_run = next(r for r in runs if r["run_number"] == 1518)
    day = infer.infer_day(
        day_date="20261229",
        local_date_value="2026-12-29",
        run=failed_run,
        runs=[failed_run],
        jobs=jobs_for("jobs-1524.json"),
        jobs_available=True,
        tags=tags(),
        dockerhub_available=True,
        runs_available=True,
        snapshots=[snapshot()],
        now=NOW,
        tz=TZ,
        schedule_utc=SCHEDULE,
        manifests=manifests(),
        platforms=["amd64", "arm64"],
    )
    assert day["status"] == "failed"
    assert (day["checked"], day["available"], day["failed"], day["missing"], day["not_run"], day["unknown"]) == (
        2,
        0,
        2,
        0,
        0,
        0,
    )
    a3 = day["images"]["a3-cann9.2.0"]
    assert (a3["status"], a3["provenance"], a3["inferred"]) == ("failed", "snapshot", False)
    assert a3["tag"] == "main-cann9.2.0-a3"
    assert a3["tag_updated_day"] == "20261228"
    assert a3["tag_last_updated"] == "2026-12-28T14:34:50.719239Z"
    assert a3["merge_job"]["conclusion"] == "skipped"
    assert {j["name"] for j in a3["failed_jobs"]} == {
        "build arm64-a3",
        "merge multi-arch manifest",
    }
    plat = day["platforms"]
    # a3-amd64 was pushed on 12/29 -> the only available platform build.
    assert (plat["a3-amd64"]["status"], plat["a3-amd64"]["provenance"]) == ("available", "snapshot")
    assert plat["a3-amd64"]["tag_updated_day"] == "20261229"
    for key in ("a3-arm64", "950-amd64", "950-arm64"):
        assert plat[key]["status"] == "failed"
        assert plat[key]["provenance"] == "snapshot+run"
        assert plat[key]["job"]["conclusion"] == "failure"
    assert day["merge_jobs"]["a3"]["conclusion"] == "skipped"
    assert day["merge_jobs"]["950"]["conclusion"] == "skipped"
    assert day["snapshot_at"] == "2026-12-30T09:40:00Z"
    # The earlier success run does not exist on this day; 12/28's run is not used.
    assert succeeded_run["run_number"] == 1518


def test_infer_day_20261228_available_and_20261230_not_run() -> None:
    runs = runs_for("runs-nightly-schedule.json")
    succeeded_run = next(r for r in runs if r["run_number"] == 1518)
    day = infer.infer_day(
        day_date="20261228",
        local_date_value="2026-12-28",
        run=succeeded_run,
        runs=[succeeded_run],
        jobs=jobs_for("jobs-1518.json"),
        jobs_available=True,
        tags=tags(),
        dockerhub_available=True,
        runs_available=True,
        snapshots=[snapshot()],
        now=NOW,
        tz=TZ,
        schedule_utc=SCHEDULE,
        manifests=manifests(),
        platforms=["amd64", "arm64"],
    )
    assert day["status"] == "all_available"
    assert (day["available"], day["checked"]) == (2, 2)
    a3 = day["images"]["a3-cann9.2.0"]
    assert (a3["status"], a3["provenance"], a3["inferred"]) == ("available", "tag", False)
    # a3-amd64 was overwritten on 12/29, so 12/28 is inferred from the build job.
    assert day["platforms"]["a3-amd64"]["status"] == "available"
    assert day["platforms"]["a3-amd64"]["provenance"] == "inferred_run"
    assert day["platforms"]["a3-amd64"]["inferred"] is True
    assert day["platforms"]["a3-arm64"]["provenance"] == "tag"

    today = infer.infer_day(
        day_date="20261230",
        local_date_value="2026-12-30",
        run=None,
        runs=[],
        jobs=None,
        jobs_available=False,
        tags=tags(),
        dockerhub_available=True,
        runs_available=True,
        snapshots=[snapshot()],
        now=NOW,
        tz=TZ,
        schedule_utc=SCHEDULE,
        manifests=manifests(),
        platforms=["amd64", "arm64"],
    )
    assert today["status"] == "not_run"
    assert today["not_run"] == 2
    assert today["images"]["a3-cann9.2.0"]["status"] == "not_run"
    assert today["run"] is None


def test_infer_day_unknown_when_runs_unavailable_but_tag_updated() -> None:
    day = infer.infer_day(
        day_date="20261228",
        local_date_value="2026-12-28",
        run=None,
        runs=[],
        jobs=None,
        jobs_available=False,
        tags=tags(),
        dockerhub_available=True,
        runs_available=False,
        snapshots=[],
        now=NOW,
        tz=TZ,
        schedule_utc=SCHEDULE,
        manifests=manifests(),
        platforms=["amd64", "arm64"],
    )
    # 12/28 tags were last updated on 12/28 -> direct tag evidence still proves availability.
    assert day["status"] == "all_available"
    assert day["images"]["a3-cann9.2.0"]["provenance"] == "tag"

    unknown_day = infer.infer_day(
        day_date="20261229",
        local_date_value="2026-12-29",
        run=None,
        runs=[],
        jobs=None,
        jobs_available=False,
        tags=tags(),
        dockerhub_available=True,
        runs_available=False,
        snapshots=[],
        now=NOW,
        tz=TZ,
        schedule_utc=SCHEDULE,
        manifests=manifests(),
        platforms=["amd64", "arm64"],
    )
    assert unknown_day["status"] == "unknown"
    assert unknown_day["images"]["a3-cann9.2.0"]["status"] == "unknown"
