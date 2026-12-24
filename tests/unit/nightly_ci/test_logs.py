from __future__ import annotations

import os
import stat
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from collector.common.github import GitHubApiError
from collector.common.timeutil import SHANGHAI, parse_utc
from collector.nightly_ci import logs as logs_module
from collector.nightly_ci.config import LineConfig, SlotConfig
from collector.nightly_ci.logs import (
    LogStore,
    fetch_logs,
    select_log_jobs,
    should_fetch_log,
)
from collector.nightly_ci.models import LogFetchResult, NormalizedJob, RunMeta

# 2026-12-24 20:00 in Asia/Shanghai; the recent 7 local dates are 12-18..12-24.
NOW = parse_utc("2026-12-24T12:00:00Z")
TZ = SHANGHAI
RECENT_DAYS = 7
REPO = "sgl-project/sglang"
DEFAULT_SLOT = SlotConfig("0 16 * * *", "UTC", 240)


def make_line(**overrides: Any) -> LineConfig:
    values: dict[str, Any] = {
        "id": "npu_nightly",
        "label": "Nightly Test (NPU)",
        "vendor": "npu",
        "kind": "test",
        "repo": REPO,
        "workflow_file": "nightly-test-npu.yml",
        "expected_slots": (DEFAULT_SLOT,),
        "conditional_jobs": (),
    }
    values.update(overrides)
    return LineConfig(**values)


def make_run(
    run_id: int = 100,
    *,
    created_at: datetime | None = None,
    run_started_at: datetime | None = None,
) -> RunMeta:
    return RunMeta(
        line_id="npu_nightly",
        run_id=run_id,
        created_at=created_at,
        run_started_at=run_started_at,
    )


def recent_run(run_id: int = 100, days_ago: int = 1) -> RunMeta:
    return make_run(run_id, created_at=NOW - timedelta(days=days_ago))


def make_job(
    job_id: int | None,
    *,
    run_id: int = 100,
    kind: str = "test",
    status: str | None = "completed",
    conclusion: str | None = "success",
) -> NormalizedJob:
    return NormalizedJob(
        line_id="npu_nightly",
        run_id=run_id,
        job_id=job_id,
        kind=kind,
        status=status,
        conclusion=conclusion,
    )


def is_selected(job: NormalizedJob, run: RunMeta, recent_days: int = RECENT_DAYS) -> bool:
    return should_fetch_log(job, run, NOW, recent_days, TZ)


class FakeLogClient:
    """Fake GitHub client serving per-job log text and recording download calls."""

    def __init__(
        self,
        logs: dict[int, str] | None = None,
        errors: dict[int, Exception] | None = None,
    ) -> None:
        self.logs = logs or {}
        self.errors = errors or {}
        self.calls: list[tuple[str, int]] = []

    def download_job_log(self, repo: str, job_id: int) -> str:
        self.calls.append((repo, job_id))
        error = self.errors.get(job_id)
        if error is not None:
            raise error
        return self.logs.get(job_id, f"log {job_id}")


# --- selection ---


@pytest.mark.parametrize("kind", ["test", "perf", "accuracy", "multi-node"])
def test_recent_successful_test_like_jobs_are_fetched(kind: str) -> None:
    assert is_selected(make_job(1, kind=kind), recent_run()) is True


def test_old_successful_job_is_not_fetched() -> None:
    assert is_selected(make_job(1), recent_run(days_ago=8)) is False


@pytest.mark.parametrize("conclusion", ["failure", "timed_out"])
def test_old_failed_jobs_are_still_fetched(conclusion: str) -> None:
    job = make_job(1, conclusion=conclusion)
    assert is_selected(job, recent_run(days_ago=8)) is True


@pytest.mark.parametrize("kind", ["gate", "build", "merge", "config", "other"])
def test_non_test_kinds_are_never_fetched(kind: str) -> None:
    failed_job = make_job(1, kind=kind, conclusion="failure")
    assert is_selected(failed_job, recent_run(days_ago=8)) is False
    assert is_selected(make_job(2, kind=kind), recent_run()) is False


@pytest.mark.parametrize("conclusion", ["skipped", "cancelled"])
def test_skipped_and_cancelled_jobs_are_not_fetched(conclusion: str) -> None:
    assert is_selected(make_job(1, conclusion=conclusion), recent_run()) is False


def test_recent_window_covers_seven_local_dates_inclusive() -> None:
    job = make_job(1)
    # 2026-12-17T16:00Z is 2026-12-18 00:00 in Asia/Shanghai, the oldest recent date.
    assert is_selected(job, make_run(created_at=parse_utc("2026-12-17T16:00:00Z"))) is True
    assert is_selected(job, make_run(created_at=parse_utc("2026-12-17T15:59:59Z"))) is False
    # A wider window admits the local date just outside the 7-day window.
    assert is_selected(job, make_run(created_at=parse_utc("2026-12-17T15:59:59Z")), 8) is True
    # run_started_at is the fallback date when the run has no created_at.
    started_only = make_run(run_started_at=parse_utc("2026-12-17T16:00:00Z"))
    assert is_selected(job, started_only) is True


@pytest.mark.parametrize("status", ["queued", "in_progress"])
def test_incomplete_jobs_are_not_fetched(status: str) -> None:
    job = make_job(1, status=status, conclusion=None)
    assert is_selected(job, recent_run()) is False


def test_job_without_job_id_is_not_fetched() -> None:
    assert is_selected(make_job(None), recent_run()) is False


# --- bounded selection ---


def test_select_log_jobs_caps_to_newest_runs_and_returns_input_order() -> None:
    runs = {100: recent_run(100, days_ago=2), 200: recent_run(200, days_ago=1)}
    jobs = [
        make_job(1, run_id=100),
        make_job(2, run_id=200),
        make_job(3, run_id=100, kind="gate"),
        make_job(4, run_id=200),
        make_job(5, run_id=100),
        make_job(6, run_id=200, kind="perf"),
    ]

    assert select_log_jobs(jobs, runs, NOW, RECENT_DAYS, TZ) == [1, 2, 4, 5, 6]
    # The newest run's eligible jobs win first; the kept ids stay in input order.
    assert select_log_jobs(jobs, runs, NOW, RECENT_DAYS, TZ, max_jobs=2) == [2, 4]
    assert select_log_jobs(jobs, runs, NOW, RECENT_DAYS, TZ, max_jobs=3) == [2, 4, 6]
    assert select_log_jobs(jobs, runs, NOW, RECENT_DAYS, TZ, max_jobs=4) == [1, 2, 4, 6]
    assert select_log_jobs(jobs, runs, NOW, RECENT_DAYS, TZ, max_jobs=0) == []
    # A cap at or above the eligible count changes nothing.
    assert select_log_jobs(jobs, runs, NOW, RECENT_DAYS, TZ, max_jobs=5) == [1, 2, 4, 5, 6]


@pytest.mark.parametrize("bad", [-1, True, False, 1.5, "2"])
def test_select_log_jobs_rejects_invalid_max_jobs(bad: object) -> None:
    jobs = [make_job(1)]
    runs = {100: recent_run()}

    with pytest.raises(ValueError, match="max_jobs"):
        select_log_jobs(jobs, runs, NOW, RECENT_DAYS, TZ, max_jobs=bad)  # type: ignore[arg-type]


# --- cache store ---


def test_log_store_chmods_temp_file_to_0644_before_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = LogStore(tmp_path / "logs")
    calls: list[tuple[Path, int]] = []
    real_chmod = os.chmod

    def spy(path: Any, mode: int) -> None:
        calls.append((Path(path), mode))
        return real_chmod(path, mode)

    monkeypatch.setattr(logs_module.os, "chmod", spy)

    written = store.write(7, "cached log text")

    assert len(calls) == 1
    temp_path, mode = calls[0]
    assert mode == 0o644
    assert temp_path.parent == written.parent
    assert temp_path.name.startswith(".7.log.")
    assert not temp_path.exists()
    assert written.read_text(encoding="utf-8") == "cached log text"


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes only")
def test_log_store_cache_file_is_world_readable(tmp_path: Path) -> None:
    store = LogStore(tmp_path / "logs")
    written = store.write(9, "text")
    assert stat.S_IMODE(written.stat().st_mode) == 0o644


def test_log_store_round_trips_exact_text_and_reports_missing(tmp_path: Path) -> None:
    store = LogStore(tmp_path / "nested" / "logs")
    job_id = 987654321

    assert store.path(job_id) == store.root / "987654321.log"
    assert store.read(job_id) is None

    text = "line one\r\nline two\nUNICODE: 昇腾 ✓\n"
    written = store.write(job_id, text)

    assert written == store.path(job_id)
    assert written.parent == store.root
    assert written.read_bytes() == text.encode("utf-8")
    assert store.read(job_id) == text


# --- fetching ---


def test_fetch_logs_max_jobs_downloads_newest_runs_and_reuses_cache_within_cap(
    tmp_path: Path,
) -> None:
    store = LogStore(tmp_path / "logs")
    line = make_line()
    runs = {100: recent_run(100, days_ago=2), 200: recent_run(200, days_ago=1)}
    jobs = [
        make_job(1, run_id=100),
        make_job(2, run_id=200),
        make_job(3, run_id=100),
        make_job(4, run_id=200),
    ]
    client = FakeLogClient()

    first = fetch_logs(
        client,
        line,
        jobs,
        runs,
        store,
        NOW,
        RECENT_DAYS,
        TZ,
        max_workers=1,
        max_jobs=2,
    )

    assert client.calls == [(REPO, 2), (REPO, 4)]
    assert first.logs == {2: "log 2", 4: "log 4"}
    assert first.fetched == [2, 4]
    assert first.cached == []
    assert first.errors == {}
    assert store.read(1) is None
    assert store.read(3) is None

    # Cache hits count toward the cap, so the same two jobs are selected and no
    # additional uncached jobs are downloaded on the second call.
    second = fetch_logs(
        client,
        line,
        jobs,
        runs,
        store,
        NOW,
        RECENT_DAYS,
        TZ,
        max_workers=1,
        max_jobs=2,
    )

    assert client.calls == [(REPO, 2), (REPO, 4)]
    assert second.logs == {2: "log 2", 4: "log 4"}
    assert second.fetched == []
    assert second.cached == [2, 4]
    assert second.errors == {}


def test_fetch_logs_max_jobs_zero_selects_nothing(tmp_path: Path) -> None:
    store = LogStore(tmp_path / "logs")
    line = make_line()
    runs = {100: recent_run()}
    jobs = [make_job(1), make_job(2)]
    client = FakeLogClient()

    result = fetch_logs(
        client,
        line,
        jobs,
        runs,
        store,
        NOW,
        RECENT_DAYS,
        TZ,
        max_workers=1,
        max_jobs=0,
    )

    assert client.calls == []
    assert result == LogFetchResult()
    assert store.read(1) is None
    assert store.read(2) is None


def test_fetch_logs_downloads_only_selected_jobs_and_caches_them(tmp_path: Path) -> None:
    store = LogStore(tmp_path / "logs")
    line = make_line()
    runs = {100: recent_run(100), 200: recent_run(200, days_ago=8)}
    jobs = [
        make_job(1, run_id=100),
        make_job(2, run_id=200),
        make_job(3, run_id=200, kind="perf", conclusion="failure"),
        make_job(4, run_id=100, kind="gate"),
        make_job(5, run_id=100, conclusion="skipped"),
        make_job(None, run_id=100),
        make_job(6, run_id=999),
    ]
    store.write(2, "stale cached log for an unselected job")
    client = FakeLogClient()

    result = fetch_logs(client, line, jobs, runs, store, NOW, RECENT_DAYS, TZ, max_workers=1)

    assert client.calls == [(REPO, 1), (REPO, 3)]
    assert result.logs == {1: "log 1", 3: "log 3"}
    assert result.errors == {}
    assert result.fetched == [1, 3]
    assert result.cached == []
    assert store.read(1) == "log 1"
    assert store.read(3) == "log 3"
    assert store.read(2) == "stale cached log for an unselected job"
    for skipped_id in (4, 5, 6):
        assert store.read(skipped_id) is None


def test_fetch_logs_reuses_cached_logs_and_only_downloads_misses(tmp_path: Path) -> None:
    store = LogStore(tmp_path)
    line = make_line()
    runs = {100: recent_run()}
    jobs = [make_job(11), make_job(12), make_job(13)]
    store.write(11, "cached log 11")
    store.write(13, "")  # An empty cached log is still a cache hit.
    client = FakeLogClient()

    result = fetch_logs(client, line, jobs, runs, store, NOW, RECENT_DAYS, TZ, max_workers=1)

    assert client.calls == [(REPO, 12)]
    assert result.logs == {11: "cached log 11", 12: "log 12", 13: ""}
    assert result.fetched == [12]
    assert result.cached == [11, 13]
    assert result.errors == {}
    assert store.read(12) == "log 12"

    second = fetch_logs(client, line, jobs, runs, store, NOW, RECENT_DAYS, TZ, max_workers=1)

    assert client.calls == [(REPO, 12)]
    assert second.logs == {11: "cached log 11", 12: "log 12", 13: ""}
    assert second.fetched == []
    assert second.cached == [11, 12, 13]
    assert second.errors == {}


@pytest.mark.parametrize(
    "error",
    [RuntimeError("boom"), GitHubApiError("download failed with HTTP 403", status_code=403)],
    ids=["generic", "github-api"],
)
def test_fetch_logs_records_per_job_errors_and_continues(
    tmp_path: Path, error: Exception
) -> None:
    store = LogStore(tmp_path)
    line = make_line()
    runs = {100: recent_run()}
    jobs = [make_job(1), make_job(2), make_job(3)]
    client = FakeLogClient(errors={2: error})

    result = fetch_logs(client, line, jobs, runs, store, NOW, RECENT_DAYS, TZ, max_workers=1)

    assert client.calls == [(REPO, 1), (REPO, 2), (REPO, 3)]
    assert result.logs == {1: "log 1", 3: "log 3"}
    assert result.fetched == [1, 3]
    assert result.cached == []
    assert list(result.errors) == [2]
    assert str(error) in result.errors[2]
    assert store.read(2) is None


def test_fetch_logs_runs_downloads_concurrently_and_keeps_input_order(tmp_path: Path) -> None:
    second_started = threading.Event()
    calls: list[int] = []
    lock = threading.Lock()

    class ConcurrentClient:
        def download_job_log(self, repo: str, job_id: int) -> str:
            with lock:
                calls.append(job_id)
            if job_id == 1:
                if not second_started.wait(timeout=5):
                    raise RuntimeError("downloads did not run concurrently")
            elif job_id == 2:
                second_started.set()
            return f"log {job_id}"

    store = LogStore(tmp_path)
    line = make_line()
    runs = {100: recent_run()}
    jobs = [make_job(1), make_job(2)]

    result = fetch_logs(
        ConcurrentClient(), line, jobs, runs, store, NOW, RECENT_DAYS, TZ, max_workers=2
    )

    assert sorted(calls) == [1, 2]
    assert result.logs == {1: "log 1", 2: "log 2"}
    assert list(result.logs) == [1, 2]
    assert result.fetched == [1, 2]
    assert result.cached == []
    assert result.errors == {}
