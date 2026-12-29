"""End-to-end loopback smoke tests for the Coverage page and its JSON files.

A temporary site is built from the real ``web/`` templates + ``config/app.yml``,
Coverage JSON is produced by the real collector against a hermetic git fixture
clone, and the tree is served on an ephemeral loopback port. Only loopback
traffic is used; no external network access happens here.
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

from collector.coverage.service import collect_coverage
from scripts.build_site import build_site, load_app_config
from tests.unit.coverage.helpers import (
    DEFAULT_NOW,
    make_clone,
    write_coverage_config,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
APP_CONFIG_PATH = REPO_ROOT / "config" / "app.yml"

SHELL_LINKS = [
    "/static/vendor/bootstrap/bootstrap.min.css",
    "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
    "/static/css/amd-style.css",
    "/static/css/app.css",
    "/static/css/coverage.css",
]
SHELL_SCRIPTS = [
    "/static/vendor/bootstrap/bootstrap.bundle.min.js",
    "/static/js/app.js",
    "/static/js/coverage.js",
]
COVERAGE_IDS = (
    "coverage-header",
    "overview-shot",
    "coverage-loading",
    "coverage-error",
    "coverage-error-msg",
    "coverage-content",
    "coverage-warnings",
    "coverage-overview",
    "card-coverage",
    "card-coverage-bar",
    "card-coverage-progress",
    "card-coverage-detail",
    "card-npu",
    "card-npu-detail",
    "card-npu-only",
    "card-cuda",
    "card-cuda-detail",
    "card-cuda-note",
    "card-all-registrations",
    "card-total",
    "card-disabled",
    "card-disabled-detail",
    "card-disabled-note",
    "backend-summary-table",
    "backend-summary-rows",
    "backend-toggle-details",
    "backend-chart-wrap",
    "backendChart",
    "backend-chart-fallback",
    "backend-footer",
    "generated-at",
    "coverage-trends-days-label",
    "cov-btn-30-days",
    "cov-btn-90-days",
    "coverage-trends-summary",
    "coverage-trends-chart-wrap",
    "coverageTrendsChart",
    "coverage-trends-empty",
    "tiers-table",
    "tiers-body",
    "tiers-why",
    "tiers-pending-note",
    "tiers-toggle-details",
    "tiers-notes",
    "folder-filter",
    "folder-summary-rows",
    "folderChart",
    "tests-by-folder",
    "folder-empty",
    "npu-excluded",
    "npu-excluded-count",
    "npuExcludedTable",
    "npu-excluded-intro",
    "npu-excluded-groups",
    "npu-gap",
    "npu-gap-count",
    "npuGapTable",
    "npu-gap-intro",
    "npu-gap-groups",
    "npu-only",
    "npu-only-count",
    "npu-only-note",
    "npuOnlyTable",
    "npu-only-body",
    "disabled-card",
    "disabled-count",
    "disabledTable",
    "disabled-rows",
    "coverage-by-day",
    "cbd-btn-7",
    "cbd-btn-30",
    "coverage-by-day-content",
    "recent-tests-card",
    "recent-test-count",
    "showModifiedToggle",
    "recent-tests-content",
    "roadmap",
    "roadmap-gap-count",
)
PAGE_MARKERS = (
    "Coverage Overview",
    "Home",
    "Copy as image",
    "ci_coverage_report.py",
    "Daily workflow",
    "test/registered",
    "NPU vs NVIDIA Coverage",
    "NPU Tests",
    "NVIDIA Tests",
    "All Registrations",
    "Disabled Tests",
    "Coverage Trends",
    "Test Tiers (CUDA vs NPU)",
    "Tests by Folder",
    "NPU-Excluded NVIDIA Tests",
    "NVIDIA Tests Not Run on NPU",
    "NPU-only Tests",
    "Coverage detail by day",
    "Recently Added Tests",
    "Roadmap",
    "Open coverage roadmap",
    "Test registration coverage, not code coverage",
    "CI Coverage Overview",
)
# Removed in the AMD parity pass: custom top pending/caveat banners, refresh,
# retry and methodology modules are not part of AMD's Coverage page.
OLD_CUSTOM_HOOKS = (
    "coverage-pending",
    "coverage-caveats",
    "coverage-refresh",
    "coverage-retry",
    "methodology",
    "header-status",
    "header-commit",
)
# External assets are forbidden in the page HTML; nav labels legitimately come
# from the shared shell. (The shell-only nav test covers the "Backend Summary"
# title being completed by JS so a coverage-only config embeds no nav names.)
FORBIDDEN_IN_HTML = (
    "http://",
    "https://",
    "cdn",
)
EXPECTED_SCRIPTS_AND_LINKS = (SHELL_LINKS, SHELL_SCRIPTS)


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


def _build_site(tmp_path: Path, *, history_enabled: bool = True) -> tuple[Path, dict[str, Any]]:
    clone = make_clone(tmp_path)
    config = write_coverage_config(tmp_path, clone, history_enabled=history_enabled)
    site = tmp_path / "site"
    overview = collect_coverage(None, config, site, tmp_path / "data", DEFAULT_NOW)
    build_site(WEB_DIR, site, load_app_config(APP_CONFIG_PATH))
    return site, overview


@pytest.fixture(scope="module")
def served_site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    root = tmp_path_factory.mktemp("coverage_e2e")
    site, overview = _build_site(root)
    with _serve(site) as base_url:
        yield {"base_url": base_url, "site": site, "overview": overview}


# --- page shell + local assets ----------------------------------------------


def test_served_coverage_page_uses_local_assets_and_expected_hooks(
    served_site: dict[str, Any],
) -> None:
    base_url = served_site["base_url"]
    status, headers, body = _get(f"{base_url}/coverage/")
    assert status == 200
    assert "text/html" in headers.get("content-type", "")
    assert not body.startswith(b"\xef\xbb\xbf"), "served page must not carry a UTF-8 BOM"
    html = body.decode("utf-8")

    assert '<body data-page="coverage">' in html
    assert '<a class="nav-link active" href="/coverage/" aria-current="page">' in html
    for marker in PAGE_MARKERS:
        assert marker in html, f"missing page marker: {marker}"
    for hook in COVERAGE_IDS:
        assert f'id="{hook}"' in html, f"missing hook id={hook}"
    for old_hook in OLD_CUSTOM_HOOKS:
        assert f'id="{old_hook}"' not in html, f"old custom hook still served: {old_hook}"
    assert "bi-bar-chart-steps" in html
    # AMD header controls: static anchors carry no external URL; the module
    # fills the GitHub targets from the recorded source repo (so the HTML stays
    # local-asset only and base_path-safe).
    for key in ("report", "workflow", "registered"):
        assert f'data-coverage-link="{key}"' in html, key
    assert html.count('data-coverage-link="workflow"') == 2  # subtitle + Daily workflow
    assert '<a href="#" class="btn btn-outline-secondary" data-coverage-link="report"' in html
    assert '<a href="#" class="btn btn-outline-primary" data-coverage-link="workflow"' in html
    assert '<a href="#" class="btn btn-outline-info" data-coverage-link="registered"' in html
    assert 'class="btn btn-primary disabled" aria-disabled="true" tabindex="-1"' in html
    # The runtime Backend Summary title is completed by JS (the static HTML says
    # "Backend") so a coverage-only config never embeds the shared-nav word.
    assert html.count("data-backend-title") == 2
    assert "Backend Summary" not in html
    assert "<h1 class=\"display-5 mb-1\">" in html
    assert '<ol class="breadcrumb mb-0">' in html

    # Card 4 mirrors AMD's "All Registrations" (all registered tests across
    # every backend) and keeps the disabled count in the caption; the lower
    # Disabled Tests section still lists the disabled records.
    assert '<h6 class="card-subtitle mb-2 text-muted">All Registrations</h6>' in html
    assert '<span id="card-disabled">-</span> disabled' in html
    assert html.index(">All Registrations<") < html.index("Disabled Tests (")

    # Exact local asset stack (Chart.js is loaded on demand by the module so the
    # shared shell's script list stays unchanged); no external assets.
    links = re.findall(r'<link\b[^>]*\brel="stylesheet"[^>]*\bhref="([^"]+)"', html)
    scripts = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)
    assert links == SHELL_LINKS
    assert scripts == SHELL_SCRIPTS
    assert '<script type="module" src="/static/js/coverage.js"></script>' in html
    for url in re.findall(r'<(?:script|link|img)\b[^>]*\b(?:src|href)="([^"]+)"', html):
        assert url.startswith("/static/"), url
    lowered = html.lower()
    for marker in FORBIDDEN_IN_HTML:
        assert marker not in html, f"unexpected marker in page HTML: {marker!r}"
    assert "http://" not in lowered and "https://" not in lowered
    assert "cdn" not in lowered

    # Coverage module: API paths are built through AppShell.appUrl (base-path
    # aware), Chart.js is loaded from the local vendor directory, and the
    # runtime "Backend Summary" title / GitHub links are built in JS only.
    status, headers, js_body = _get(f"{base_url}/static/js/coverage.js")
    assert status == 200
    assert "javascript" in headers.get("content-type", "")
    js = js_body.decode("utf-8")
    for needle in (
        'apiUrl("/api/coverage/overview.json")',
        "/api/coverage/trends-days-",
        "/api/coverage/recently-added.json",
        'apiUrl("/static/vendor/chart.umd.min.js")',
        'apiUrl("/static/vendor/html2canvas/html2canvas.min.js")',
        'from "./coverage-render.js"',
        "window.AppShell",
        "Backend Summary",
        "All Registrations",
        "card-total",
        "card-disabled-detail",
        "across all backends",
        "copyScreenshot",
        "copyOverviewImage",
        "data-coverage-link",
        "ci-coverage-overview.yml",
        "https://github.com/",
    ):
        assert needle in js, f"coverage.js missing {needle!r}"
    assert "cdn" not in js.lower()
    assert "document.write" not in js

    # Local Copy-as-image library (vendored html2canvas 1.4.1 + MIT license); no
    # external asset is referenced by the page or the module.
    status, headers, h2c = _get(f"{base_url}/static/vendor/html2canvas/html2canvas.min.js")
    assert status == 200
    assert "javascript" in headers.get("content-type", "")
    assert len(h2c) > 100_000
    assert b"html2canvas 1.4.1" in h2c[:400]
    assert b"sourceMappingURL" not in h2c
    status, headers, lic = _get(f"{base_url}/static/vendor/html2canvas/LICENSE")
    assert status == 200
    assert b"MIT License" in lic or b"Permission is hereby granted" in lic

    # Stylesheet is local and carries Coverage-specific rules, no imports or URLs.
    status, headers, css_body = _get(f"{base_url}/static/css/coverage.css")
    assert status == 200
    assert "text/css" in headers.get("content-type", "")
    assert not css_body.startswith(b"\xef\xbb\xbf")
    css = css_body.decode("utf-8")
    assert ".coverage-card" in css
    assert ".folder-table-scroll" in css
    assert ".day-detail-scroll" in css
    assert ".tier-detail-row" in css
    assert "@import" not in css
    assert "http" not in css.lower()


# --- published JSON over HTTP ------------------------------------------------


def test_served_coverage_json_matches_contract(served_site: dict[str, Any]) -> None:
    base_url = served_site["base_url"]
    overview = served_site["overview"]

    status, headers, raw = _get(f"{base_url}/api/coverage/overview.json")
    assert status == 200
    assert "application/json" in headers.get("content-type", "")
    text = raw.decode("utf-8")
    assert "NaN" not in text and "Infinity" not in text
    published = json.loads(text)
    assert published == overview
    assert published["generated_at"] == "2026-12-24T04:00:00Z"
    assert published["degraded"] is False
    assert published["source"]["commit"] == overview["source"]["commit"]
    assert published["summary"]["headline_metric"] == "enabled"
    assert published["summary"]["headline_unit"] == "files"
    assert published["summary"]["npu_enabled_files"] == 6
    assert published["summary"]["cuda_enabled_files"] == 3
    assert published["summary"]["npu_comparable_enabled_files"] == 1
    assert published["summary"]["headline_pct"] == 33.33
    assert published["summary"]["npu_excluded_files"] is None
    assert published["summary"]["npu_gap_files"] is None
    assert published["npu_excluded"] is None
    assert published["npu_gap"] is None
    assert published["tiers"]["npu"] is None
    assert published["tiers"]["npu_status"] == "pending"
    assert published["tiers"]["cuda"]["status"] == "configured"
    assert published["rules"]["pending_reasons"] == ["EXCLUDED", "TIERS"]
    assert published["npu_only"]["enabled_files"] == 5
    assert published["special_items"]["empty_suite"]["in_headline"] is False
    assert published["history"]["complete"] is True

    status, headers, raw = _get(f"{base_url}/api/coverage/trends-days-30.json")
    assert status == 404, "fixture only configures 2- and 3-day windows"

    for days, expected_points in ((2, 3), (3, 4)):
        status, headers, raw = _get(f"{base_url}/api/coverage/trends-days-{days}.json")
        assert status == 200
        assert "application/json" in headers.get("content-type", "")
        document = json.loads(raw.decode("utf-8"))
        assert document["days"] == days
        assert len(document["dates"]) == expected_points
        assert document["dates"] == document["trends"]
        assert document["coverage"]["complete"] is True
        assert document["degraded"] is False
        assert document["source"]["commit"] == overview["source"]["commit"]
        for point in document["dates"]:
            assert re.match(r"^\d{4}-\d{2}-\d{2}$", point["date"])
            assert point["npu_enabled_files"] == (
                point["npu_comparable_enabled_files"] + point["npu_only_enabled_files"]
            )
            if point["coverage_pct"] is not None:
                assert point["coverage_pct"] == round(
                    point["npu_comparable_enabled_files"] / point["cuda_enabled_files"] * 100, 2
                )
        last = document["dates"][-1]
        assert last["date"] == "2026-12-24"
        assert last["npu_enabled_files"] == published["summary"]["npu_enabled_files"]
        assert last["coverage_pct"] == published["summary"]["headline_pct"]

    status, headers, raw = _get(f"{base_url}/api/coverage/recently-added.json")
    assert status == 200
    assert "application/json" in headers.get("content-type", "")
    recent = json.loads(raw.decode("utf-8"))
    assert recent["days"] == 2
    assert len(recent["changes"]) == 5
    assert recent["coverage"]["complete"] is True
    statuses = {item["status"] for item in recent["changes"]}
    assert statuses == {"added", "removed", "modified"}
    assert all(item["change_type"] == item["status"] for item in recent["changes"])
    removed = [item for item in recent["changes"] if item["status"] == "removed"]
    assert removed[0]["path"] == "test/registered/attention/test_cuda_only.py"
    assert removed[0]["coverage_impact"] == {
        "cuda_enabled_files": -1,
        "cuda_enabled_registrations": -1,
    }


def test_missing_history_is_404_and_overview_stays_usable(tmp_path: Path) -> None:
    site, overview = _build_site(tmp_path, history_enabled=False)
    assert overview["history"]["enabled"] is False
    assert overview["degraded"] is False
    assert (site / "api" / "coverage" / "overview.json").is_file()
    assert not (site / "api" / "coverage" / "trends-days-2.json").exists()
    assert not (site / "api" / "coverage" / "recently-added.json").exists()
    with _serve(site) as base_url:
        status, _, body = _get(f"{base_url}/coverage/")
        assert status == 200
        assert "Coverage Overview" in body.decode("utf-8")
        for name in ("trends-days-2.json", "trends-days-3.json", "recently-added.json"):
            missing_status, _, _ = _get(f"{base_url}/api/coverage/{name}")
            assert missing_status == 404, name
        status, _, raw = _get(f"{base_url}/api/coverage/overview.json")
        assert status == 200
        data = json.loads(raw.decode("utf-8"))
        assert data["history"]["enabled"] is False
        assert data["summary"]["npu_enabled_files"] == 6


def test_base_path_prefixes_coverage_assets_and_js_is_prefix_aware(tmp_path: Path) -> None:
    """The page/JS must work under a non-empty base_path (deployment prefix)."""
    clone = make_clone(tmp_path)
    config = write_coverage_config(tmp_path, clone, history_enabled=False)
    site = tmp_path / "site"
    collect_coverage(None, config, site, tmp_path / "data", DEFAULT_NOW)
    raw = load_app_config(APP_CONFIG_PATH)
    raw["base_path"] = "/sglang-ci"
    build_site(WEB_DIR, site, raw)
    html = (site / "coverage" / "index.html").read_text(encoding="utf-8")
    links = re.findall(r'<link\b[^>]*\brel="stylesheet"[^>]*\bhref="([^"]+)"', html)
    scripts = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)
    assert links == [f"/sglang-ci{path}" for path in SHELL_LINKS]
    assert scripts == [f"/sglang-ci{path}" for path in SHELL_SCRIPTS]
    assert 'href="/sglang-ci/coverage/"' in html
    assert 'aria-current="page"' in html
    # The module resolves API + Chart.js through AppShell.appUrl (prefix-aware).
    js = (site / "static" / "js" / "coverage.js").read_text(encoding="utf-8")
    assert 'apiUrl("/api/coverage/overview.json")' in js
    assert 'apiUrl("/static/vendor/chart.umd.min.js")' in js
    assert 'window.AppShell' in js
    # base_path is injected by the shared shell for app.js/coverage.js.
    assert '"base_path": "/sglang-ci"' in html
