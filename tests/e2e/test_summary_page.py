"""End-to-end loopback smoke tests for the Summary page.

A temporary site is built from the real ``web/`` templates + ``config/app.yml``,
the four pages' existing JSON payloads are written under ``site/api/``, and the
tree is served on an ephemeral loopback port. Only loopback traffic is used; no
external network access happens here and no Summary collector is involved.
"""

from __future__ import annotations

import contextlib
import functools
import http.server
import json
import re
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from scripts.build_site import build_site, load_app_config

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
APP_CONFIG_PATH = REPO_ROOT / "config" / "app.yml"

SHELL_LINKS = [
    "/static/vendor/bootstrap/bootstrap.min.css",
    "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
    "/static/css/amd-style.css",
    "/static/css/app.css",
    "/static/css/summary.css",
]
SHELL_SCRIPTS = [
    "/static/vendor/bootstrap/bootstrap.bundle.min.js",
    "/static/js/app.js",
    "/static/js/summary.js",
]
SUMMARY_IDS = (
    "sum-header",
    "sum-shot",
    "sum-capture",
    "sum-body",
    "sum-cards",
    "sum-coverage",
    "sum-coverage-status",
    "sum-coverage-body",
    "sum-coverage-age",
    "sum-nightly",
    "sum-nightly-status",
    "sum-nightly-body",
    "sum-nightly-age",
    "sum-day0",
    "sum-day0-status",
    "sum-day0-body",
    "sum-day0-age",
    "sum-npu-prs",
    "sum-npu-prs-status",
    "sum-npu-prs-body",
    "sum-npu-prs-age",
    "sum-attention-card",
    "sum-attention-count",
    "sum-attention-toggle",
    "sum-attention-collapse",
    "sum-attention",
)
SUMMARY_MARKERS = (
    "SGLang Ascend NPU CI Summary",
    "Copy as image",
    "Needs attention",
    "Open Coverage",
    "Open Nightly CI",
    "Open Day-0",
    "Open NPU PRs",
    "Loading&hellip;",
)
NAV_LINKS = (
    ("/summary/", "Summary"),
    ("/coverage/", "Coverage"),
    ("/nightly-ci/", "Nightly CI"),
    ("/day0/", "Day-0"),
    ("/docker-images/", "Docker Images"),
    ("/npu-prs/", "NPU PRs"),
)
REMOVED_NAV_HREFS = ("/benchmarks/", "/runner-health/")
SUMMARY_API = (
    "/api/coverage/overview.json",
    "/api/nightly-ci/status-days-7.json",
    "/api/day0/status.json",
    "/api/npu-prs/open.json",
    "/api/npu-prs/merged-trend.json",
    "/api/npu-prs/upstream.json",
)
# External assets are forbidden in the page HTML; JS fills any external link.
FORBIDDEN_IN_HTML = ("http://", "https://", "cdn")


def _coverage_fixture() -> dict[str, Any]:
    return {
        "generated_at": "2026-12-26T09:16:07Z",
        "degraded": False,
        "warnings": [],
        "rules": {
            "headline": {"status": "configured", "version": 1},
            "excluded": {"status": "pending"},
            "tiers": {"status": "pending"},
        },
        "summary": {
            "npu_registered_files": 300,
            "npu_registered_registrations": 354,
            "npu_enabled_files": 275,
            "npu_enabled_registrations": 329,
            "npu_disabled_registrations": 21,
            "cuda_registered_registrations": 2210,
            "cuda_enabled_files": 2039,
            "cuda_disabled_registrations": 23,
            "npu_excluded_files": None,
            "npu_gap_files": None,
            "npu_comparable_enabled_files": 1,
            "headline_metric": "enabled",
            "headline_unit": "files",
            "headline_pct": 0.05,
        },
        "backend_summary": {
            "CUDA": {"total": 2210, "enabled": 2187, "disabled": 23},
            "NPU": {"total": 354, "enabled": 333, "disabled": 21},
            "AMD": {"total": 1378, "enabled": 1300, "disabled": 78},
            "CPU": {"total": 1485, "enabled": 1479, "disabled": 6},
            "XPU": {"total": 130, "enabled": 127, "disabled": 3},
            "MUSA": {"total": 7, "enabled": 7, "disabled": 0},
            "MLX": {"total": 30, "enabled": 30, "disabled": 0},
            "MPS": {"total": 6, "enabled": 6, "disabled": 0},
            "PPU": {"total": 29, "enabled": 29, "disabled": 0},
            "MLU": {"total": 24, "enabled": 24, "disabled": 0},
        },
        "tiers": {
            "cuda": {
                "core": {"enabled_registrations": 597},
                "extra": {"enabled_registrations": 284},
                "kernel": {"enabled_registrations": 814},
            },
            "npu": None,
            "npu_status": "pending",
            "npu_pending_reason": "NQ-19: NPU tier mapping pending business confirmation",
        },
    }


def _nightly_fixture() -> dict[str, Any]:
    def block(passed: int, failed: int, skipped: int, total: int, **extra: Any) -> dict[str, Any]:
        return {
            "run_count": 1,
            "ongoing": False,
            "jobs_passed": passed,
            "jobs_failed": failed,
            "jobs_skipped": skipped,
            "jobs_total": total,
            "tests_passed": 0,
            "tests_total": 0,
            "tests_known_jobs": 0,
            "tests_unknown_jobs": 31,
            "runs": [],
            **extra,
        }

    return {
        "generated_at": "2026-12-24T09:09:09Z",
        "degraded": False,
        "warnings": [],
        "workflows": {
            "npu_nightly": {"label": "Nightly Test (NPU)", "kind": "test"},
            "npu_nightly_pr": {"label": "Nightly PR Test (NPU)", "kind": "test"},
            "npu_image": {"label": "Release Docker Images Nightly (NPU)", "kind": "image_build"},
        },
        "health": {
            "summary": {},
            "daily": [
                {
                    "date": "2026-12-24",
                    "workflows": {
                        "npu_nightly": block(28, 5, 2, 35, tests_passed=59, tests_total=60, tests_known_jobs=6, tests_unknown_jobs=25),
                        "npu_nightly_pr": {
                            **block(44, 4, 6, 54, tests_passed=104, tests_total=104, tests_known_jobs=5, tests_unknown_jobs=33),
                            "run_count": 2,
                        },
                        "npu_image": block(6, 0, 0, 6),
                    },
                }
            ],
        },
    }


def _day0_fixture() -> dict[str, Any]:
    return {
        "generated_at": "2026-12-26T09:13:54Z",
        "available": True,
        "models_provisional": True,
        "pending": ["model_list", "required_cells", "checkpoint_source"],
        "models": [
            {"name": "DeepSeek-V4 Flash", "status": "failing", "ci": {"jobs_failed": 1}},
            {"name": "GLM-5.3", "status": "failing", "ci": {"jobs_failed": 1}},
            {"name": "GLM-5.2", "status": "shared_only", "ci": {"jobs_failed": 0}},
            {"name": "DeepSeek-V4 Pro", "status": "passing", "ci": {"jobs_failed": 0}},
        ],
        "summary": {
            "models": 13,
            "by_status": {"passing": 8, "failing": 2, "shared_only": 3},
            "ci": {"jobs_passing": 20, "jobs_rated": 22, "pass_rate": 90.9},
            "required_cells": 13,
            "required_cells_detail": {"covered": 8, "missing": 5, "total": 13, "shared_only": 2, "provisional": True},
        },
        "signals": [
            {
                "severity": "warning",
                "message": "1 of 2 model CI jobs failing (A3)",
                "url": "https://github.com/sgl-project/sglang/actions/runs/51377200404/job/159149782230",
            }
        ],
    }


def _npu_prs_fixtures() -> dict[str, dict[str, Any]]:
    pending = [{"id": "repo_scope"}, {"id": "sections"}, {"id": "run_ci_npu_extra"}]
    return {
        "open.json": {
            "generated_at": "2026-12-25T02:51:28Z",
            "degraded": False,
            "pending": pending,
            "coverage": {"complete": True, "gap_dates": []},
            "stats": {"total": 619, "by_author": [{"login": "a", "count": 1}]},
        },
        "merged-trend.json": {
            "generated_at": "2026-12-25T02:51:28Z",
            "degraded": False,
            "days": 365,
            "pending": pending,
            "coverage": {"complete": True, "gap_dates": []},
            "stats": {"total": 1547, "contributors": 331, "by_author": [{"login": "a", "count": 1}]},
        },
        "upstream.json": {
            "generated_at": "2026-12-25T02:51:28Z",
            "by_day": {"2026-01-01": 100, "2026-01-02": 18464},
        },
    }


def _write_summary_apis(site: Path) -> dict[str, Any]:
    documents = {
        "coverage/overview.json": _coverage_fixture(),
        "nightly-ci/status-days-7.json": _nightly_fixture(),
        "day0/status.json": _day0_fixture(),
    }
    for name, doc in _npu_prs_fixtures().items():
        documents[f"npu-prs/{name}"] = doc
    for relative, document in documents.items():
        target = site / "api" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(document), encoding="utf-8")
    return documents


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


@contextlib.contextmanager
def _serve(site_dir: Path) -> Iterator[str]:
    handler = functools.partial(_QuietHandler, directory=str(site_dir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _get(url: str) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, headers={"Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            headers = {key.lower(): value for key, value in response.headers.items()}
            return response.status, headers, response.read()
    except urllib.error.HTTPError as error:
        headers = {key.lower(): value for key, value in error.headers.items()}
        return error.code, headers, error.read()


def _build_site(tmp_path: Path) -> tuple[Path, dict[str, Any]]:
    site = tmp_path / "site"
    build_site(WEB_DIR, site, load_app_config(APP_CONFIG_PATH))
    return site, _write_summary_apis(site)


@pytest.fixture(scope="module")
def served_summary(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    root = tmp_path_factory.mktemp("summary_e2e")
    site, documents = _build_site(root)
    with _serve(site) as base_url:
        yield {"base_url": base_url, "site": site, "documents": documents}


# --- page shell + local assets ----------------------------------------------


def test_served_summary_page_is_amd_layout_with_local_assets_only(served_summary: dict[str, Any]) -> None:
    base_url = served_summary["base_url"]
    status, headers, body = _get(f"{base_url}/summary/")
    assert status == 200
    assert "text/html" in headers.get("content-type", "")
    assert not body.startswith(b"\xef\xbb\xbf"), "served page must not carry a UTF-8 BOM"
    html = body.decode("utf-8")

    assert '<body data-page="summary">' in html
    assert '<a class="nav-link active" href="/summary/" aria-current="page">' in html
    assert html.count('aria-current="page"') == 1
    for marker in SUMMARY_MARKERS:
        assert marker in html, f"missing summary marker: {marker}"
    for hook in SUMMARY_IDS:
        assert f'id="{hook}"' in html, f"missing hook id={hook}"
    assert 'id="sum-shot" onclick="copySummaryImage()" data-no-capture' in html

    # AMD card order: Coverage, Nightly CI, Day-0, NPU PRs; attention panel last.
    order = [html.index(f'id="{card}"') for card in ("sum-coverage", "sum-nightly", "sum-day0", "sum-npu-prs", "sum-attention-card")]
    assert order == sorted(order)
    for card, title in (
        ("sum-coverage", "Coverage"),
        ("sum-nightly", "Nightly CI"),
        ("sum-day0", "Day-0"),
        ("sum-npu-prs", "NPU PRs"),
    ):
        assert f'id="{card}" data-title="{title}"' in html

    # Six-page navbar: Summary first, then Coverage, Nightly CI, Day-0,
    # Docker Images and NPU PRs (Summary content itself stays four cards).
    nav_block = re.search(r'<ul class="navbar-nav me-auto">([\s\S]*?)</ul>', html)
    assert nav_block is not None
    nav_hrefs = re.findall(r'href="([^"]+)"', nav_block.group(1))
    assert nav_hrefs == [href for href, _ in NAV_LINKS]
    for href, label in NAV_LINKS:
        assert f'href="{href}"' in html, f"missing nav link {href}"
        assert label in html
    for removed in REMOVED_NAV_HREFS:
        assert f'href="{removed}"' not in html, f"removed nav link still present: {removed}"
    assert 'title="Coming soon"' not in html
    assert 'aria-disabled="true"' not in nav_block.group(1)

    # Local asset stack: shared shell + summary.css/summary.js; no external assets.
    links = re.findall(r'<link\b[^>]*\brel="stylesheet"[^>]*\bhref="([^"]+)"', html)
    scripts = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)
    assert links == SHELL_LINKS
    assert scripts == SHELL_SCRIPTS
    assert '<script type="module" src="/static/js/summary.js"></script>' in html
    for url in re.findall(r'<(?:script|link|img)\b[^>]*\b(?:src|href)="([^"]+)"', html):
        assert url.startswith("/static/"), url
    lowered = html.lower()
    for marker in FORBIDDEN_IN_HTML:
        assert marker not in lowered, f"unexpected marker in page HTML: {marker!r}"


def test_served_summary_assets_carry_amd_copy_and_read_only_existing_apis(
    served_summary: dict[str, Any],
) -> None:
    base_url = served_summary["base_url"]

    status, headers, js_body = _get(f"{base_url}/static/js/summary.js")
    assert status == 200
    assert "javascript" in headers.get("content-type", "")
    js = js_body.decode("utf-8")
    for needle in (
        'from "./summary-render.js"',
        "SUMMARY_SOURCES",
        "html2canvas.min.js",
        "copySummaryImage",
        "window.copySummaryImage",
        "sum-attention",
        "section.urls.map(apiUrl)",
        "window.AppShell",
        "openAttentionIfFailure",
        "attentionAutoOpened",
        "Collapse.getOrCreateInstance",
    ):
        assert needle in js, f"summary.js missing {needle!r}"
    assert "/api/" not in js, "summary.js must resolve API paths through SUMMARY_SOURCES"

    status, headers, render_body = _get(f"{base_url}/static/js/summary-render.js")
    assert status == 200
    assert "javascript" in headers.get("content-type", "")
    render_js = render_body.decode("utf-8")
    for needle in (
        "renderCoverage",
        "renderNightly",
        "renderDay0",
        "renderNpuPrs",
        "workflowRows",
        "summarizeLatest",
        "Run failed",
        "failed jobs",
        "failedJobNames",
        "jobs_skipped",
        "All registrations",
        "P-11 provisional",
        "label:npu",
        "SUMMARY_SOURCES",
        "status-days-7.json",
    ):
        assert needle in render_js, f"summary-render.js missing {needle!r}"
    api_refs = sorted(set(re.findall(r'"(/api/[^"]+)"', render_js)))
    assert api_refs == sorted(SUMMARY_API), f"summary uses unexpected API sources: {api_refs}"

    status, headers, css_body = _get(f"{base_url}/static/css/summary.css")
    assert status == 200
    assert "text/css" in headers.get("content-type", "")
    assert not css_body.startswith(b"\xef\xbb\xbf")
    css = css_body.decode("utf-8")
    for selector in (
        ".sum-card .card-header",
        ".sum-headline",
        ".sum-row",
        ".sum-dot.good",
        ".sum-dot.warn",
        ".sum-dot.bad",
        ".sum-dot.run",
        ".sum-footer",
        "#sum-attention .alert",
    ):
        assert selector in css, f"summary stylesheet missing {selector}"
    assert "@import" not in css
    assert "http" not in css.lower()


# --- data sources: only the existing four pages' JSON -----------------------


def test_served_summary_data_endpoints_are_existing_page_payloads(
    served_summary: dict[str, Any],
) -> None:
    base_url = served_summary["base_url"]
    for relative, document in served_summary["documents"].items():
        status, headers, raw = _get(f"{base_url}/api/{relative}")
        assert status == 200, relative
        assert "application/json" in headers.get("content-type", "")
        assert json.loads(raw.decode("utf-8")) == document

    # No Summary collector/API was added.
    for missing in ("/api/summary/status.json", "/api/summary/overview.json"):
        status, _, _ = _get(f"{base_url}{missing}")
        assert status == 404, missing


def test_summary_is_first_nav_item_while_home_page_stays_nightly_ci(served_summary: dict[str, Any]) -> None:
    base_url = served_summary["base_url"]
    status, _, root = _get(f"{base_url}/")
    assert status == 200
    root_html = root.decode("utf-8")
    assert 'content="0; url=/nightly-ci/"' in root_html
    assert '<link rel="canonical" href="/nightly-ci/">' in root_html

    status, _, body = _get(f"{base_url}/nightly-ci/")
    assert status == 200
    html = body.decode("utf-8")
    nav_block = re.search(r'<ul class="navbar-nav me-auto">([\s\S]*?)</ul>', html)
    assert nav_block is not None
    assert re.findall(r'href="([^"]+)"', nav_block.group(1))[0] == "/summary/"
    assert '<a class="nav-link active" href="/nightly-ci/" aria-current="page">' in html


# --- project Pages base_path ------------------------------------------------


def test_summary_page_supports_project_pages_base_path(tmp_path: Path) -> None:
    prefix = "/ascend-sglang-ci-dashboard"
    raw = load_app_config(APP_CONFIG_PATH)
    raw["base_path"] = prefix
    # Project Pages serve the built tree under the prefix directory; mirror
    # tests/e2e/test_shell_parity.py and serve the outer directory.
    site = tmp_path / prefix.lstrip("/")
    build_site(WEB_DIR, site, raw)
    _write_summary_apis(site)
    html = (site / "summary" / "index.html").read_text(encoding="utf-8")

    links = re.findall(r'<link\b[^>]*\brel="stylesheet"[^>]*\bhref="([^"]+)"', html)
    scripts = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)
    assert links == [f"{prefix}{path}" for path in SHELL_LINKS]
    assert scripts == [f"{prefix}{path}" for path in SHELL_SCRIPTS]
    assert f'href="{prefix}/summary/"' in html
    assert 'aria-current="page"' in html
    for href in (
        f"{prefix}/coverage/",
        f"{prefix}/nightly-ci/",
        f"{prefix}/day0/",
        f"{prefix}/docker-images/",
        f"{prefix}/npu-prs/",
    ):
        assert f'href="{href}"' in html, f"card/open link not prefixed: {href}"
    assert '"base_path": "/ascend-sglang-ci-dashboard"' in html
    assert "http://" not in html and "https://" not in html

    js = (site / "static" / "js" / "summary.js").read_text(encoding="utf-8")
    assert "section.urls.map(apiUrl)" in js
    assert "Shell.appUrl" in js

    with _serve(tmp_path) as base_url:
        status, _, body = _get(f"{base_url}{prefix}/summary/")
        assert status == 200
        assert "SGLang Ascend NPU CI Summary" in body.decode("utf-8")
