"""End-to-end smoke tests for the built multi-page dashboard site.

The test builds the static site into a temporary directory, writes a minimal
contract-shaped status snapshot (7-day and 14-day windows) plus run details
under ``site/api/nightly-ci/``, serves the tree with ``python -m http.server``
on an ephemeral port, and checks the page, JSON payloads, local scripts,
stylesheet, and vendored Chart.js over HTTP. Only loopback traffic is used;
no external network access happens here.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from scripts.build_site import build_site, load_app_config

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
APP_CONFIG_PATH = REPO_ROOT / "config" / "app.yml"

END_DATE = date(2026, 12, 24)
GENERATED_AT = "2026-12-25T00:00:00Z"
FAIL_RUN = 51104596975
IMAGE_RUN = 51104597000
JOB_PASS = 2002
JOB_FAIL = 2003
JOB_MULTI = 2004
JOB_BUILD = 3001
JOB_MERGE = 3002
WARNING_MESSAGE = "job 2004: 日志获取失败，测试数未知"

LINE_ORDER = ["npu_nightly", "npu_image"]
LINE_META = {
    "npu_nightly": {
        "label": "Nightly Test (NPU)",
        "kind": "test",
        "workflow_file": "nightly-test-npu.yml",
    },
    "npu_image": {
        "label": "Release Docker Images Nightly (NPU)",
        "kind": "image_build",
        "workflow_file": "release-docker-npu-nightly.yml",
    },
}


def _dates(days: int) -> list[str]:
    start = END_DATE - timedelta(days=days - 1)
    return [(start + timedelta(days=offset)).isoformat() for offset in range(days)]


def _run_record(
    run_id: int,
    *,
    created_at: str,
    conclusion: str,
    line_id: str,
    head_sha: str,
    display_title: str,
) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "run_number": 2276,
        "status": "completed",
        "conclusion": conclusion,
        "event": "schedule",
        "run_attempt": 1,
        "head_sha": head_sha,
        "display_title": display_title,
        "created_at": created_at,
        "run_started_at": created_at,
        "updated_at": created_at,
        "html_url": (
            f"https://github.com/sgl-project/sglang/actions/runs/{run_id}"
        ),
        "duration_minutes": 420.5,
        "ongoing": False,
        "valid": True,
        "jobs": [],
    }


def _latest(run_id: int, *, created_at: str, conclusion: str, line_id: str) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "run_number": 2276,
        "status": "completed",
        "conclusion": conclusion,
        "event": "schedule",
        "created_at": created_at,
        "updated_at": created_at,
        "html_url": (
            f"https://github.com/sgl-project/sglang/actions/runs/{run_id}"
        ),
        "head_sha": "c23de43b2f8a4c6d9e1a7b3c5d8e0f2a4b6c8d1e",
        "display_title": LINE_META[line_id]["label"],
        "run_attempt": 1,
    }


def _empty_block(line_id: str) -> dict[str, Any]:
    is_build = LINE_META[line_id]["kind"] == "image_build"
    return {
        "runs": [],
        "run_count": 0,
        "ongoing": False,
        "has_ongoing": False,
        "jobs_passed": 0,
        "jobs_failed": 0,
        "jobs_skipped": 0,
        "jobs_total": 0,
        "tests_passed": None if is_build else 0,
        "tests_total": None if is_build else 0,
        "tests_known_jobs": None if is_build else 0,
        "tests_unknown_jobs": None if is_build else 0,
    }


def _workflow_meta(line_id: str) -> dict[str, Any]:
    meta = LINE_META[line_id]
    workflow_file = meta["workflow_file"]
    return {
        "label": meta["label"],
        "vendor": "npu",
        "kind": meta["kind"],
        "repo": "sgl-project/sglang",
        "workflow_file": f".github/workflows/{workflow_file}",
        "html_url": (
            "https://github.com/sgl-project/sglang/actions/workflows/"
            f"{workflow_file}"
        ),
        "expected_slots": [
            {"cron": "0 16 * * *", "tz": "UTC", "grace_minutes": 240}
        ],
        "job_expectations": {
            "mode": "observed_only",
            "conditional_jobs": ["multi-node-poc-accuracy-odd-day"],
        },
        "expected": True,
        "events": {
            "scheduled": ["schedule"],
            "manual": ["workflow_dispatch"],
            "excluded": ["pull_request"],
        },
        "enabled": True,
    }


def _cell(
    day: str,
    state: str,
    *,
    run_ids: list[int] | None = None,
    job_ids: list[int] | None = None,
    tests_passed: int | None = None,
    tests_total: int | None = None,
) -> dict[str, Any]:
    return {
        "date": day,
        "state": state,
        "run_ids": run_ids or [],
        "job_ids": job_ids or [],
        "tests_passed": tests_passed,
        "tests_total": tests_total,
    }


def _matrix_rows(dates: list[str]) -> list[dict[str, Any]]:
    def cells(overrides: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            _cell(day, "not_scheduled") if day not in overrides else overrides[day]
            for day in dates
        ]

    return [
        {
            "line_id": "npu_nightly",
            "suite": "nightly-test-1-npu-a3",
            "case": None,
            "kind": "test",
            "hardware": "a3",
            "conditional": False,
            "cells": cells(
                {
                    "2026-12-24": _cell(
                        "2026-12-24",
                        "fail",
                        run_ids=[FAIL_RUN],
                        job_ids=[JOB_PASS, JOB_FAIL],
                        tests_passed=59,
                        tests_total=60,
                    )
                }
            ),
        },
        {
            "line_id": "npu_nightly",
            "suite": "multi-node-poc-accuracy-odd-day",
            "case": "deepseek_v4_flash_w8a8",
            "kind": "multi-node",
            "hardware": "a5",
            "conditional": True,
            "cells": cells(
                {
                    "2026-12-24": _cell(
                        "2026-12-24",
                        "pass",
                        run_ids=[FAIL_RUN],
                        job_ids=[JOB_MULTI],
                    )
                }
            ),
        },
        {
            "line_id": "npu_image",
            "suite": "build amd64-a3",
            "case": None,
            "kind": "build",
            "hardware": "a3",
            "conditional": False,
            "cells": cells(
                {
                    "2026-12-23": _cell(
                        "2026-12-23",
                        "pass",
                        run_ids=[IMAGE_RUN],
                        job_ids=[JOB_BUILD],
                    ),
                    "2026-12-24": _cell("2026-12-24", "missing"),
                }
            ),
        },
        {
            "line_id": "npu_image",
            "suite": "merge multi-arch manifest",
            "case": None,
            "kind": "merge",
            "hardware": None,
            "conditional": False,
            "cells": cells(
                {
                    "2026-12-23": _cell(
                        "2026-12-23",
                        "pass",
                        run_ids=[IMAGE_RUN],
                        job_ids=[JOB_MERGE],
                    ),
                    "2026-12-24": _cell("2026-12-24", "missing"),
                }
            ),
        },
    ]


def status_document(days: int) -> dict[str, Any]:
    """Return a minimal contract-shaped status document for one window."""
    dates = _dates(days)
    daily: list[dict[str, Any]] = []
    for day in dates:
        blocks = {line_id: _empty_block(line_id) for line_id in LINE_ORDER}
        if day == "2026-12-23":
            blocks["npu_image"].update(
                {
                    "runs": [
                        _run_record(
                            IMAGE_RUN,
                            created_at="2026-12-23T14:04:00Z",
                            conclusion="success",
                            line_id="npu_image",
                            head_sha="c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3",
                            display_title=LINE_META["npu_image"]["label"],
                        )
                    ],
                    "run_count": 1,
                    "jobs_passed": 2,
                    "jobs_total": 2,
                }
            )
        if day == "2026-12-24":
            blocks["npu_nightly"].update(
                {
                    "runs": [
                        _run_record(
                            FAIL_RUN,
                            created_at="2026-12-23T16:05:00Z",
                            conclusion="failure",
                            line_id="npu_nightly",
                            head_sha=(
                                "c23de43b2f8a4c6d9e1a7b3c5d8e0f2a4b6c8d1e"
                            ),
                            display_title=LINE_META["npu_nightly"]["label"],
                        )
                    ],
                    "run_count": 1,
                    "jobs_passed": 2,
                    "jobs_failed": 1,
                    "jobs_total": 3,
                    "tests_passed": 59,
                    "tests_total": 60,
                    "tests_known_jobs": 2,
                    "tests_unknown_jobs": 1,
                }
            )
        daily.append({"date": day, "timezone": "Asia/Shanghai", "workflows": blocks})

    summary = {
        "npu_nightly": {
            "label": LINE_META["npu_nightly"]["label"],
            "url": _workflow_meta("npu_nightly")["html_url"],
            "kind": "test",
            "total_runs": 1,
            "passed": 0,
            "failed": 1,
            "other": 0,
            "in_progress": 0,
            "pass_rate": 0.0,
            "latest": _latest(
                FAIL_RUN,
                created_at="2026-12-23T16:05:00Z",
                conclusion="failure",
                line_id="npu_nightly",
            ),
            "streak": {"type": "fail", "count": 1},
        },
        "npu_image": {
            "label": LINE_META["npu_image"]["label"],
            "url": _workflow_meta("npu_image")["html_url"],
            "kind": "image_build",
            "total_runs": 1,
            "passed": 1,
            "failed": 0,
            "other": 0,
            "in_progress": 0,
            "pass_rate": 100.0,
            "latest": _latest(
                IMAGE_RUN,
                created_at="2026-12-23T14:04:00Z",
                conclusion="success",
                line_id="npu_image",
            ),
            "streak": {"type": "pass", "count": 1},
        },
    }
    return {
        "schema_version": "0.1",
        "generated_at": GENERATED_AT,
        "timezone": "Asia/Shanghai",
        "source": {
            "repo": "sgl-project/sglang",
            "commit": "",
            "collected_by": "collector-cli",
        },
        "degraded": True,
        "warnings": [
            {
                "code": "LOG_FETCH_FAILED",
                "message": WARNING_MESSAGE,
                "source": "npu_nightly",
                "at": GENERATED_AT,
            }
        ],
        "days": days,
        "workflows": {line_id: _workflow_meta(line_id) for line_id in LINE_ORDER},
        "health": {"summary": summary, "daily": daily},
        "job_status_matrix": {
            "window_days": days,
            "columns": dates,
            "rows": _matrix_rows(dates),
        },
        "jobs_detail_coverage": {
            "with_jobs": 2,
            "completed": 2,
            "failed_fetches": 0,
            "missing_logs": 1,
            "unparsed_logs": 0,
            "logs_fetched": 3,
            "logs_cached": 0,
            "jobs_total": 5,
        },
        "config": {
            "windows": [7, 14],
            "backfill_days": 14,
            "file_level_recent_days": 7,
            "log_max_workers": 3,
            "events": ["schedule"],
        },
    }


def _failed_file(file: str, exit_code: int | None, timeout: int | None) -> dict[str, Any]:
    return {"file": file, "exit_code": exit_code, "timeout_seconds": timeout}


def _job_detail(
    *,
    job_id: int,
    run_id: int,
    line_id: str,
    name: str,
    suite: str,
    kind: str,
    hardware: str | None,
    conclusion: str,
    tests_passed: int | None,
    tests_total: int | None,
    tests: list[dict[str, Any]] | None,
    failed_files: list[dict[str, Any]],
    parse_warnings: list[str],
    html_url: str | None,
    conditional: bool = False,
    partition: int | None = None,
    case: str | None = None,
    duration_minutes: float = 42.0,
    log_available: bool = True,
) -> dict[str, Any]:
    return {
        "id": job_id,
        "run_id": run_id,
        "line_id": line_id,
        "name": name,
        "suite": suite,
        "partition": partition,
        "case": case,
        "kind": kind,
        "hardware": hardware,
        "conditional": conditional,
        "status": "completed",
        "conclusion": conclusion,
        "created_at": "2026-12-23T16:06:00Z",
        "started_at": "2026-12-23T16:07:00Z",
        "completed_at": "2026-12-23T18:00:00Z",
        "duration_minutes": duration_minutes,
        "labels": ["self-hosted"],
        "runner_name": "linux-aarch64-a3-2-runner-01",
        "html_url": html_url,
        "log_url": None,
        "tests_passed": tests_passed,
        "tests_total": tests_total,
        "tests_summary": (
            None
            if tests_passed is None or tests_total is None
            else {"passed": tests_passed, "total": tests_total, "raw": None}
        ),
        "tests": tests,
        "tests_source": "timings" if tests else None,
        "failed_files": failed_files,
        "parse_warnings": parse_warnings,
        "log_available": log_available,
    }


def run_detail_document(run_id: int, line_id: str, jobs: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema_version": "0.1",
        "generated_at": GENERATED_AT,
        "run_id": run_id,
        "run_attempt": 1,
        "workflow_id": line_id,
        "head_sha": "c23de43b2f8a4c6d9e1a7b3c5d8e0f2a4b6c8d1e",
        "jobs": jobs,
        "warnings": [],
    }


def fail_run_detail() -> dict[str, Any]:
    base = f"https://github.com/sgl-project/sglang/actions/runs/{FAIL_RUN}"
    jobs = [
        _job_detail(
            job_id=JOB_PASS,
            run_id=FAIL_RUN,
            line_id="npu_nightly",
            name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
            suite="nightly-test-1-npu-a3",
            partition=0,
            kind="test",
            hardware="a3",
            conclusion="success",
            tests_passed=30,
            tests_total=30,
            tests=[
                {
                    "file": "test/registered/npu/test_ok_a.py",
                    "passed": True,
                    "elapsed": 120.0,
                },
                {
                    "file": "test/registered/npu/test_ok_b.py",
                    "passed": True,
                    "elapsed": 45.5,
                },
            ],
            failed_files=[],
            parse_warnings=[],
            html_url=f"{base}/job/{JOB_PASS}",
            duration_minutes=98.0,
        ),
        _job_detail(
            job_id=JOB_FAIL,
            run_id=FAIL_RUN,
            line_id="npu_nightly",
            name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (1)",
            suite="nightly-test-1-npu-a3",
            partition=1,
            kind="test",
            hardware="a3",
            conclusion="failure",
            tests_passed=29,
            tests_total=30,
            tests=[
                {
                    "file": "test/registered/npu/test_ok_c.py",
                    "passed": True,
                    "elapsed": 60.0,
                },
                {
                    "file": "test/registered/npu/test_fail.py",
                    "passed": False,
                    "elapsed": 42.0,
                },
            ],
            failed_files=[
                _failed_file(
                    "test/registered/npu/test_fail.py", exit_code=137, timeout=None
                ),
                _failed_file(
                    "test/registered/npu/test_timeout.py",
                    exit_code=None,
                    timeout=1800,
                ),
            ],
            parse_warnings=["Test Summary 29/30 does not match TIMINGS 1/2"],
            html_url=f"{base}/job/{JOB_FAIL}",
            duration_minutes=103.0,
        ),
        _job_detail(
            job_id=JOB_MULTI,
            run_id=FAIL_RUN,
            line_id="npu_nightly",
            name=(
                "multi-node-poc-accuracy-odd-day (deepseek_v4_flash_w8a8, 1, 1, 1, "
                "test/registered/npu/test_multi.py / case)"
            ),
            suite="multi-node-poc-accuracy-odd-day",
            case="deepseek_v4_flash_w8a8",
            kind="multi-node",
            hardware="a5",
            conclusion="success",
            tests_passed=None,
            tests_total=None,
            tests=[],
            failed_files=[],
            parse_warnings=[],
            html_url=None,
            conditional=True,
            duration_minutes=120.0,
            log_available=False,
        ),
    ]
    return run_detail_document(FAIL_RUN, "npu_nightly", jobs)


def image_run_detail() -> dict[str, Any]:
    base = f"https://github.com/sgl-project/sglang/actions/runs/{IMAGE_RUN}"
    jobs = [
        _job_detail(
            job_id=JOB_BUILD,
            run_id=IMAGE_RUN,
            line_id="npu_image",
            name="release-docker / build amd64-a3",
            suite="build amd64-a3",
            kind="build",
            hardware="a3",
            conclusion="success",
            tests_passed=None,
            tests_total=None,
            tests=None,
            failed_files=[],
            parse_warnings=[],
            html_url=f"{base}/job/{JOB_BUILD}",
            duration_minutes=20.0,
            log_available=False,
        ),
        _job_detail(
            job_id=JOB_MERGE,
            run_id=IMAGE_RUN,
            line_id="npu_image",
            name="release-docker / merge multi-arch manifest",
            suite="merge multi-arch manifest",
            kind="merge",
            hardware=None,
            conclusion="success",
            tests_passed=None,
            tests_total=None,
            tests=None,
            failed_files=[],
            parse_warnings=[],
            html_url=None,
            duration_minutes=5.0,
            log_available=False,
        ),
    ]
    return run_detail_document(IMAGE_RUN, "npu_image", jobs)


def write_fixture_snapshot(site_dir: Path) -> None:
    """Publish fixture status (7d/14d) and run details under site/api."""
    api_dir = site_dir / "api" / "nightly-ci"
    runs_dir = api_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    for days in (7, 14):
        payload = json.dumps(status_document(days), ensure_ascii=False, indent=2)
        (api_dir / f"status-days-{days}.json").write_text(
            payload, encoding="utf-8", newline="\n"
        )
    (runs_dir / f"{FAIL_RUN}.json").write_text(
        json.dumps(fail_run_detail(), ensure_ascii=False, indent=2),
        encoding="utf-8",
        newline="\n",
    )
    (runs_dir / f"{IMAGE_RUN}.json").write_text(
        json.dumps(image_run_detail(), ensure_ascii=False, indent=2),
        encoding="utf-8",
        newline="\n",
    )


def http_get(url: str) -> tuple[int, dict[str, str], bytes]:
    """GET ``url`` and return (status, lower-case headers, body)."""
    request = urllib.request.Request(url, headers={"Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            headers = {key.lower(): value for key, value in response.headers.items()}
            return response.status, headers, response.read()
    except urllib.error.HTTPError as error:
        headers = {key.lower(): value for key, value in error.headers.items()}
        return error.code, headers, error.read()


def _find_port(process: subprocess.Popen[str]) -> str:
    assert process.stdout is not None
    line = process.stdout.readline()
    match = re.search(r"port (\d+)", line)
    if match is None:
        stderr = ""
        if process.stderr is not None:
            stderr = process.stderr.read()
        pytest.fail(
            f"http.server did not report a port (line={line!r}, stderr={stderr!r})"
        )
    return match.group(1)


@pytest.fixture(scope="module")
def served_site(tmp_path_factory: pytest.TempPathFactory):
    """Build the site with fixture JSON and serve it on an ephemeral port."""
    site_dir = tmp_path_factory.mktemp("nightly_e2e") / "site"
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG_PATH))
    write_fixture_snapshot(site_dir)

    process = subprocess.Popen(
        [
            sys.executable,
            "-u",
            "-m",
            "http.server",
            "0",
            "--bind",
            "127.0.0.1",
            "--directory",
            str(site_dir),
        ],
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        port = _find_port(process)
        yield {
            "site_dir": site_dir,
            "base_url": f"http://127.0.0.1:{port}",
            "port": int(port),
        }
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()


NIGHTLY_IDS = (
    "nightly-header",
    "refresh-button",
    "window-switch",
    "workflow-actions",
    "action-pr-test",
    "action-nightly",
    "action-image",
    "main-loading",
    "main-error",
    "dashboard",
    "warnings",
    "empty-state",
    "overview-card",
    "line-select",
    "trend-toggle",
    "selected-run-label",
    "selected-run-summary",
    "overview-table",
    "daily-rows",
    "trend-card",
    "trend-title",
    "trend-metric",
    "range-label",
    "trend-chart",
    "trend-placeholder",
    "test-results",
    "run-actions",
    "selected-jobs-label",
    "run-select",
    "hardware-filter",
    "only-failed",
    "jobs-placeholder",
    "jobs-content",
    "run-meta",
    "jobs-note",
    "job-rows",
    "matrix-card",
    "show-passing-jobs",
    "matrix-hardware-filter",
    "matrix-line-filter",
    "matrix-scroll",
    "matrix-table",
    "matrix-head",
    "matrix-body",
    "matrix-legend",
    "matrix-slot-coverage",
    "updated-at",
    "timezone-label",
)
EXPECTED_SCRIPTS = [
    "/static/vendor/bootstrap/bootstrap.bundle.min.js",
    "/static/js/app.js",
    "/static/vendor/chart.umd.min.js",
    "/static/js/nightly.js",
]
EXPECTED_STYLESHEETS = [
    "/static/vendor/bootstrap/bootstrap.min.css",
    "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
    "/static/css/amd-style.css",
    "/static/css/app.css",
    "/static/css/nightly-ci.css",
]
OLD_CUSTOM_HOOKS = (
    "line-cards",
    "explanation",
    "explanation-lines",
    "overview-kpis",
    "daily-table",
    "warning-strip",
    "How to read this page",
)


def test_served_page_references_vendored_stack_and_amd_clone_hooks(
    served_site: dict[str, Any],
) -> None:
    base_url = served_site["base_url"]
    status, headers, body = http_get(f"{base_url}/nightly-ci/")
    assert status == 200
    assert "text/html" in headers.get("content-type", "")
    assert not body.startswith(b"\xef\xbb\xbf"), "served page must not carry a UTF-8 BOM"
    html = body.decode("utf-8")

    sources = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)
    assert sources == EXPECTED_SCRIPTS
    assert '<script type="module" src="/static/js/nightly.js"></script>' in html
    links = re.findall(r'<link\b[^>]*\brel="stylesheet"[^>]*\bhref="([^"]+)"', html)
    assert links == EXPECTED_STYLESHEETS
    assert '<script src="/static/vendor/bootstrap/bootstrap.bundle.min.js"></script>' in html

    # AMD-style shell + page hooks.
    assert '<nav class="navbar navbar-expand-lg navbar-dark bg-primary" aria-label="Primary">' in html
    assert "SGLang Dashboard" in html
    assert '<span class="navbar-brand__tag">NPU</span>' in html
    assert "Nightly CI Health" in html
    assert "All NPU lines" in html
    assert "Daily Run Overview" in html
    assert "Pass Rate Trend" in html
    assert "Test Results" in html
    assert "Job Status Matrix" in html
    assert "Show passing jobs" in html
    assert "Release Docker Images" in html
    assert 'data-metric="duration"' in html
    assert 'id="workflow-actions"' in html
    for expected_id in NIGHTLY_IDS:
        assert f'id="{expected_id}"' in html, f"missing hook id={expected_id}"
    for old_hook in OLD_CUSTOM_HOOKS:
        assert old_hook not in html, f"old custom hook still served: {old_hook}"
    assert 'id="run-summary"' not in html

    lowered = html.lower()
    for marker in (
        "cdn.jsdelivr",
        "unpkg",
        "cdnjs",
        "jsdelivr",
        "googleapis",
        "http://",
        "https://",
        "nvidia",
        "nv pr",
        "nv nightly",
        "nv weekly",
        "aiter",
        "miles",
        "amd bot",
        "amd prs",
        "ci monitor daily report",
        "cause & fix",
        "ci failures by pr author",
    ):
        assert marker not in lowered, f"unexpected external/forbidden reference: {marker}"
    assert re.search(r"\bNV\b", html) is None
    assert not re.search(r"\bline-card", lowered)

    status, headers, nightly_js = http_get(f"{base_url}/static/js/nightly.js")
    assert status == 200
    assert "javascript" in headers.get("content-type", "")
    assert b'from "./nightly-render.js"' in nightly_js
    assert b"window.Chart" in nightly_js
    assert b"data-retry-status" in nightly_js
    assert b"data-retry-run" in nightly_js
    assert b"/api/nightly-ci/status-days-" in nightly_js
    assert b"NVIDIA" not in nightly_js


def test_served_site_exposes_snapshot_run_detail_and_local_assets(
    served_site: dict[str, Any],
) -> None:
    base_url = served_site["base_url"]

    status, headers, chart = http_get(f"{base_url}/static/vendor/chart.umd.min.js")
    assert status == 200
    assert "javascript" in headers.get("content-type", "")
    assert len(chart) > 100_000
    assert b"Chart.js v4.6.3" in chart[:400]

    status, headers, render_js = http_get(f"{base_url}/static/js/nightly-render.js")
    assert status == 200
    assert "javascript" in headers.get("content-type", "")
    for exported in (
        b"export function renderDailyOverviewRows",
        b"export function renderRunKpis",
        b"export function renderJobRows",
        b"export function renderMatrixRows",
        b"export function renderMatrixSlotCoverage",
        b"export function trendSeries",
        b"export function renderWarnings",
        b"export function githubMenuLinks",
    ):
        assert exported in render_js, f"render module missing {exported!r}"
    assert b"export function renderLineCards" not in render_js
    assert b"export function renderLineChips" not in render_js
    assert b"NVIDIA" not in render_js

    # Stylesheets (AMD global + shell + Nightly CI page).
    for path, marker in (
        ("/static/css/amd-style.css", b".card-header"),
        ("/static/css/app.css", b".navbar-brand__tag"),
        ("/static/css/nightly-ci.css", b".matrix-cell"),
        ("/static/css/nightly-ci.css", b".run-row.selected"),
        ("/static/css/nightly-ci.css", b".results-table"),
    ):
        status, headers, css = http_get(f"{base_url}{path}")
        assert status == 200, path
        assert "text/css" in headers.get("content-type", ""), path
        assert marker in css, f"{path} missing {marker!r}"
        assert not css.startswith(b"\xef\xbb\xbf"), path

    status, headers, bootstrap_css = http_get(
        f"{base_url}/static/vendor/bootstrap/bootstrap.min.css"
    )
    assert status == 200
    assert "text/css" in headers.get("content-type", "")
    assert len(bootstrap_css) > 200_000
    assert bootstrap_css.startswith(b'@charset "UTF-8";')
    assert b"Bootstrap  v5.3.0" in bootstrap_css[:300]
    assert b".navbar-expand-lg" in bootstrap_css
    assert b".d-none{display:none!important}" in bootstrap_css
    assert b"sourceMappingURL" not in bootstrap_css

    status, headers, bootstrap_js = http_get(
        f"{base_url}/static/vendor/bootstrap/bootstrap.bundle.min.js"
    )
    assert status == 200
    assert "javascript" in headers.get("content-type", "")
    assert len(bootstrap_js) > 70_000
    assert b"Bootstrap v5.3.0" in bootstrap_js[:200]
    assert b"sourceMappingURL" not in bootstrap_js

    status, headers, icons_css = http_get(
        f"{base_url}/static/vendor/bootstrap-icons/bootstrap-icons.min.css"
    )
    assert status == 200
    assert "text/css" in headers.get("content-type", "")
    assert b"bootstrap-icons" in icons_css
    assert b'url("fonts/bootstrap-icons.woff2' in icons_css
    assert b'url("http' not in icons_css

    status, headers, woff2 = http_get(
        f"{base_url}/static/vendor/bootstrap-icons/fonts/bootstrap-icons.woff2"
    )
    assert status == 200
    assert woff2.startswith(b"wOF2")
    assert len(woff2) > 100_000
    status, headers, woff = http_get(
        f"{base_url}/static/vendor/bootstrap-icons/fonts/bootstrap-icons.woff"
    )
    assert status == 200
    assert woff.startswith(b"wOFF")
    assert len(woff) > 100_000

    for path, marker in (
        ("/static/vendor/bootstrap/LICENSE", b"The MIT License (MIT)"),
        ("/static/vendor/bootstrap-icons/LICENSE", b"The MIT License (MIT)"),
        ("/static/vendor/bootstrap/VERSION", b"bootstrap@5.3.0"),
        ("/static/vendor/bootstrap-icons/VERSION", b"bootstrap-icons@1.11.0"),
        ("/static/vendor/Chart.js.LICENSE.md", b"The MIT License (MIT)"),
    ):
        status, _, license_body = http_get(f"{base_url}{path}")
        assert status == 200, path
        assert marker in license_body, f"{path} missing {marker!r}"

    status, headers, raw = http_get(
        f"{base_url}/api/nightly-ci/status-days-7.json"
    )
    assert status == 200
    assert "application/json" in headers.get("content-type", "")
    text = raw.decode("utf-8")
    assert "日志获取失败" in text
    assert "nvidia" not in text.lower()
    status7 = json.loads(text)
    assert status7["days"] == 7
    assert status7["degraded"] is True
    assert set(status7["workflows"]) == {"npu_nightly", "npu_image"}
    assert all(not line.startswith("nv") for line in status7["workflows"])
    assert [entry["date"] for entry in status7["health"]["daily"]] == _dates(7)
    assert status7["health"]["summary"]["npu_image"]["kind"] == "image_build"
    assert status7["job_status_matrix"]["columns"] == _dates(7)
    assert "nvidia" not in json.dumps(status7["health"]).lower()

    status, _, raw14 = http_get(
        f"{base_url}/api/nightly-ci/status-days-14.json"
    )
    assert status == 200
    assert json.loads(raw14.decode("utf-8"))["days"] == 14

    status, headers, raw_run = http_get(
        f"{base_url}/api/nightly-ci/runs/{FAIL_RUN}.json"
    )
    assert status == 200
    assert "application/json" in headers.get("content-type", "")
    run_doc = json.loads(raw_run.decode("utf-8"))
    assert run_doc["run_id"] == FAIL_RUN
    assert [job["id"] for job in run_doc["jobs"]] == [JOB_PASS, JOB_FAIL, JOB_MULTI]
    failed_job = next(job for job in run_doc["jobs"] if job["id"] == JOB_FAIL)
    assert failed_job["failed_files"][0]["exit_code"] == 137
    assert "nvidia" not in raw_run.decode("utf-8").lower()

    status, _, raw_image_run = http_get(
        f"{base_url}/api/nightly-ci/runs/{IMAGE_RUN}.json"
    )
    assert status == 200
    image_doc = json.loads(raw_image_run.decode("utf-8"))
    assert [job["kind"] for job in image_doc["jobs"]] == ["build", "merge"]
    assert all(job["tests"] is None for job in image_doc["jobs"])

    missing_status, _, _ = http_get(
        f"{base_url}/api/nightly-ci/runs/99999999999.json"
    )
    assert missing_status == 404


# --- multi-page shell and placeholder routes ---------------------------------

MULTIPAGE_ROUTES = {
    "coverage": ("Coverage Overview", "coverage"),
    "day0": ("Day-0 Models", "day0"),
    "npu-prs": ("NPU PR Tracker", "npu-prs"),
}
ENABLED_HREFS = ("/coverage/", "/nightly-ci/", "/day0/", "/npu-prs/")
DISABLED_NAV_LABELS = ("Summary", "Benchmarks", "Docker Images", "Runner Health")


def test_served_multipage_shell_routes_and_placeholders(
    served_site: dict[str, Any],
) -> None:
    base_url = served_site["base_url"]

    # The root redirect follows config home_page (nightly-ci).
    status, headers, root = http_get(f"{base_url}/")
    assert status == 200
    assert "text/html" in headers.get("content-type", "")
    root_html = root.decode("utf-8")
    assert 'content="0; url=/nightly-ci/"' in root_html
    assert '<link rel="canonical" href="/nightly-ci/">' in root_html

    for page_id, (title, asset) in MULTIPAGE_ROUTES.items():
        status, headers, body = http_get(f"{base_url}/{asset}/")
        assert status == 200, f"/{asset}/ did not return 200"
        assert "text/html" in headers.get("content-type", "")
        assert not body.startswith(b"\xef\xbb\xbf"), f"/{asset}/ carries a UTF-8 BOM"
        html = body.decode("utf-8")

        assert f'<body data-page="{page_id}">' in html
        assert title in html
        assert (
            f'<a class="nav-link active" href="/{asset}/" aria-current="page">'
            in html
        ), f"/{asset}/ is not marked as the active navbar link"
        assert html.count('aria-current="page"') == 1
        for href in ENABLED_HREFS:
            assert f'href="{href}"' in html, f"missing enabled nav link {href}"
        assert html.count('aria-disabled="true"') == len(DISABLED_NAV_LABELS)
        for label in DISABLED_NAV_LABELS:
            assert f'title="Coming soon"' in html
            assert f"</i> {label}<span" in html, f"missing disabled nav span {label}"

        # Page-local CSS/JS only, no Nightly controller or Chart.js on placeholders.
        assert f'<link rel="stylesheet" href="/static/css/{asset}.css">' in html
        assert (
            f'<script type="module" src="/static/js/{asset}.js"></script>' in html
        )
        assert "/static/js/nightly.js" not in html
        assert "/static/vendor/chart.umd.min.js" not in html
        assert "http://" not in html and "https://" not in html
        assert "cdn" not in html.lower()

        # Clear pending/empty state, no fake metrics/tables/charts.
        assert f'id="{asset}-pending"' in html
        assert f'id="{asset}-empty"' in html
        assert "<table" not in html and "<canvas" not in html

        # Placeholder modules are served locally and are side-effect free.
        status, headers, js = http_get(f"{base_url}/static/js/{asset}.js")
        assert status == 200
        assert "javascript" in headers.get("content-type", "")
        assert b"export {}" in js
        assert b"fetch(" not in js and b"XMLHttpRequest" not in js
        status, headers, css = http_get(f"{base_url}/static/css/{asset}.css")
        assert status == 200
        assert "text/css" in headers.get("content-type", "")
        assert b"@import" not in css and b"http" not in css

    # Nightly CI is still served and is the configured home page.
    status, _, nightly = http_get(f"{base_url}/nightly-ci/")
    assert status == 200
    nightly_html = nightly.decode("utf-8")
    assert 'href="/nightly-ci/"' in nightly_html
    assert 'aria-current="page"' in nightly_html
    assert "Nightly CI Health" in nightly_html
    assert "/static/js/nightly.js" in nightly_html