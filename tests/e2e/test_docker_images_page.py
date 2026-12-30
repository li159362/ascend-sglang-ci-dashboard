"""End-to-end loopback tests for the Docker Images page and published JSON.

Builds the real static site, publishes a 3-day fixture snapshot through the
real collector service (fixture GitHub/Docker Hub/CANN fakes), serves the tree
over loopback HTTP and checks the page HTML, local assets, nav state and the
three API files. No external network access happens here.
"""

from __future__ import annotations

import functools
import http.server
import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from scripts.build_site import build_site, load_app_config
from tests.unit.docker_images.fixtures import run_collect

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
APP_CONFIG_PATH = REPO_ROOT / "config" / "app.yml"

EXPECTED_STYLESHEETS = [
    "/static/vendor/bootstrap/bootstrap.min.css",
    "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
    "/static/css/amd-style.css",
    "/static/css/app.css",
    "/static/css/docker-images.css",
]
EXPECTED_SCRIPTS = [
    "/static/vendor/bootstrap/bootstrap.bundle.min.js",
    "/static/js/app.js",
    "/static/js/docker-images.js",
]
PAGE_HOOKS = (
    "docker-capture",
    "docker-header",
    "docker-capture",
    "docker-pending",
    "docker-warnings",
    "days-shown",
    "link-hub-nightly",
    "link-nightly-workflow",
    "link-release-workflow",
    "docker-shot",
    "grid-card",
    "data-source",
    "grid-refresh",
    "grid-loading",
    "grid-error",
    "grid-empty",
    "grid-table",
    "grid-head-row",
    "grid-rows",
    "grid-provenance-note",
    "snapshot-note",
    "workflows-card",
    "workflows-loading",
    "workflows-content",
    "signals-card",
    "signals-loading",
    "signals-empty",
    "signals-list",
    "release-section",
    "link-release-workflow-2",
    "link-release-hub",
    "release-signals",
    "release-loading",
    "release-error",
    "release-empty",
    "release-table",
    "release-head-row",
    "release-rows",
    "cann-versions",
    "cann-header",
    "cann-updated",
    "cann-shot",
    "link-cann-bulletins",
    "link-cann-download",
    "link-cann-notes",
    "link-cann-compat",
    "cann-loading",
    "cann-error",
    "cann-content",
    "cann-summary-cards",
    "cann-newest",
    "cann-tracks",
    "cann-gaps",
    "cann-signals",
    "cann-signals-summary",
    "cann-signals-list",
    "cann-pending",
    "cann-table-card",
    "cann-show-superseded",
    "cann-show-superseded-label",
    "cann-rows",
    "cann-prerelease-card",
    "cann-prerelease-rows",
    "cann-sources-note",
    "cann-ci-provenance",
)
REMOVED_CUSTOM_HOOKS = ("main-loading", "main-error", "dashboard", "summary-cards")
PAGE_MARKERS = (
    "Docker Image Status",
    "Nightly Image Availability",
    "Release Images (NPU)",
    "CANN Versions",
    "Copy as image",
    "Business-required image rules are pending",
    "workflow matrix",
    "A3",
    "950",
    "main-cann9.2.0-a3",
    "main-cann9.2.0-950",
    "Show superseded releases",
    "Beta / alpha / RC releases",
    "CANN 9.2.0",
)


def http_get(url: str) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, headers={"Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, {key.lower(): value for key, value in response.headers.items()}, response.read()
    except urllib.error.HTTPError as error:
        return error.code, {key.lower(): value for key, value in error.headers.items()}, error.read()


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


def _serve(directory: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = functools.partial(QuietHandler, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


@pytest.fixture(scope="module")
def served(tmp_path_factory: pytest.TempPathFactory):
    tmp = tmp_path_factory.mktemp("docker_e2e")
    run_collect(tmp)
    site_dir = tmp / "site"
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG_PATH))
    server, base_url = _serve(site_dir)
    try:
        yield {"base_url": base_url, "site_dir": site_dir, "tmp": tmp}
    finally:
        server.shutdown()
        server.server_close()


def test_served_docker_images_page_html_nav_and_assets(served: dict[str, Any]) -> None:
    status, headers, body = http_get(f"{served['base_url']}/docker-images/")
    assert status == 200
    assert "text/html" in headers.get("content-type", "")
    assert not body.startswith(b"\xef\xbb\xbf")
    html = body.decode("utf-8")

    assert '<body data-page="docker-images">' in html
    assert "Docker Image Status" in html
    assert '<a class="nav-link active" href="/docker-images/" aria-current="page">' in html
    assert html.count('aria-current="page"') == 1
    # Nav order restored: Summary, Coverage, Nightly CI, Day-0, Docker Images, NPU PRs.
    nav_block = re.search(r'<ul class="navbar-nav me-auto">([\s\S]*?)</ul>', html)
    assert nav_block is not None
    labels = re.findall(r"</i>\s*([^<]+?)\s*</a>", nav_block.group(1))
    assert labels == ["Summary", "Coverage", "Nightly CI", "Day-0", "Docker Images", "NPU PRs"]
    for href in ("/summary/", "/coverage/", "/nightly-ci/", "/day0/", "/docker-images/", "/npu-prs/"):
        assert f'href="{href}"' in html
    # Benchmarks / Runner Health stay removed; no Coming-soon spans remain.
    assert 'title="Coming soon"' not in html
    for removed in ("/benchmarks/", "/runner-health/"):
        assert f'href="{removed}"' not in html

    lowered = html.lower()
    for marker in ("nvidia", "cuda", "rocm"):
        assert marker not in lowered, f"unexpected marker {marker!r} in Docker Images HTML"
    for marker in PAGE_MARKERS:
        assert marker in html, f"page missing marker {marker!r}"
    for hook in PAGE_HOOKS:
        assert f'id="{hook}"' in html, f"missing hook id={hook}"
    for removed in REMOVED_CUSTOM_HOOKS:
        assert f'id="{removed}"' not in html
    assert 'id="docker-shot" data-no-capture' in html
    assert 'data-no-capture' in html

    # No external resources or inline remote URLs in the static HTML (JS fills links).
    assert "http://" not in html and "https://" not in html
    assert "cdn" not in lowered
    links = re.findall(r'<link\b[^>]*\brel="stylesheet"[^>]*\bhref="([^"]+)"', html)
    assert links == EXPECTED_STYLESHEETS
    scripts = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)
    assert scripts == EXPECTED_SCRIPTS
    assert '<script type="module" src="/static/js/docker-images.js"></script>' in html
    assert "/static/js/nightly.js" not in html
    for url in re.findall(r'<(?:script|link|img)\b[^>]*\b(?:src|href)="([^"]+)"', html):
        assert url.startswith("/static/"), url


def test_served_docker_images_assets_carry_contract_markers(served: dict[str, Any]) -> None:
    base = served["base_url"]
    status, headers, js = http_get(f"{base}/static/js/docker-images.js")
    assert status == 200 and "javascript" in headers.get("content-type", "")
    for marker in (
        b'from "./docker-images-render.js"',
        b"/api/docker-images/",
        b"status.json",
        b"releases.json",
        b"cann.json",
        b"copyScreenshot",
        b"releaseDetailId",
        b"onTimeZoneChange",
        b"setPageLastUpdated",
        b"data-no-capture",
        b"html2canvas",
        b"Show superseded",
        b"grid-empty",
        b"release-empty",
        b"cann-error",
    ):
        assert marker in js, f"docker-images.js missing {marker!r}"
    assert b"nvidia" not in js.lower()
    assert b"rocm" not in js.lower()
    assert b"cuda" not in js.lower()

    status, headers, render_js = http_get(f"{base}/static/js/docker-images-render.js")
    assert status == 200 and "javascript" in headers.get("content-type", "")
    for exported in (
        b"export function renderGridRows",
        b"export function manifestCellHtml",
        b"export function gridHeadHtml",
        b"export function renderReleaseRows",
        b"export function releaseCellHtml",
        b"export function releaseDetailId",
        b"export function renderCannNewest",
        b"export function renderCannTracks",
        b"export function renderCannGaps",
        b"export function renderCannRows",
        b"export function renderCannPrereleases",
        b"export function renderCannSignals",
        b"export function renderCannSourcesNote",
        b"export const VERDICT_BADGES",
        b"cell-inferred",
    ):
        assert exported in render_js, f"render module missing {exported!r}"
    lowered = render_js.lower()
    for marker in (b"nvidia", b"rocm", b"cuda"):
        assert marker not in lowered

    status, headers, css = http_get(f"{base}/static/css/docker-images.css")
    assert status == 200 and "text/css" in headers.get("content-type", "")
    for marker in (
        b".cell-inferred",
        b".platform-chip",
        b".detail-grid",
        b".detail-row",
        b".pending-note",
        b"#docker-capture",
    ):
        assert marker in css
    assert b"@import" not in css
    assert b"http" not in css


def test_served_docker_images_api_documents(served: dict[str, Any]) -> None:
    base = served["base_url"]
    status, headers, raw = http_get(f"{base}/api/docker-images/status.json")
    assert status == 200
    assert "application/json" in headers.get("content-type", "")
    doc = json.loads(raw.decode("utf-8"))
    assert doc["schema_version"] == "0.1"
    assert doc["days_count"] == 3
    assert [day["date"] for day in doc["days"]] == ["20261230", "20261229", "20261228"]
    assert doc["rules"]["required_images"]["status"] == "pending"
    assert "missing_required" not in doc
    assert [column["key"] for column in doc["columns"]] == ["a3-cann9.2.0", "950-cann9.2.0"]
    failed = next(day for day in doc["days"] if day["date"] == "20261229")
    assert failed["status"] == "failed"
    assert failed["run"]["run_number"] == 1524
    assert [event["type"] for event in doc["events"]] == ["build_failed", "stale_tag", "stale_tag"]
    assert doc["recent_runs"]["nightly"][0]["run_number"] == 1524

    status, _, raw = http_get(f"{base}/api/docker-images/releases.json")
    assert status == 200
    releases = json.loads(raw.decode("utf-8"))
    assert releases["rules"]["required_release_images"]["status"] == "pending"
    first = releases["releases"][0]
    assert first["tag"] == "v1.0.1" and first["status"] == "available"
    assert [first["images"][device]["tag"] for device in ("a3", "950")] == [
        "v1.0.1-cann9.2.0-a3",
        "v1.0.1-cann9.2.0-950",
    ]
    assert all(row["status"] not in ("complete", "incomplete") for row in releases["releases"])

    status, _, raw = http_get(f"{base}/api/docker-images/cann.json")
    assert status == 200
    cann = json.loads(raw.decode("utf-8"))
    assert cann["latest_stable"] == "9.2.5"
    assert cann["ci"]["cann_version"] == "9.2.0"
    assert cann["ci"]["kernel_tag"] == "2026.12.0.post11"
    assert cann["summary"]["ci_lag_versions"] == ["9.2.5", "9.2.2", "9.2.1"]
    assert cann["summary"]["ci_lag_days"] == 59
    assert all(row["channel"] == "stable" for row in cann["stable"])
    assert {row["version"] for row in cann["prereleases"]} == {
        "9.3.0-beta.2",
        "9.3.0-beta.1",
        "9.2.0-beta.2",
    }
    assert {source["name"]: source["status"] for source in cann["sources"]}["release_notes"] == "blocked"

    status, _, _ = http_get(f"{base}/api/docker-images/does-not-exist.json")
    assert status == 404


def test_docker_images_page_with_base_path(tmp_path: Path) -> None:
    tmp = tmp_path / "base"
    run_collect(tmp)
    prefix = "/ascend-sglang-ci-dashboard"
    site_dir = tmp / "site" / prefix.lstrip("/")
    config = load_app_config(APP_CONFIG_PATH)
    config["base_path"] = prefix
    build_site(WEB_DIR, site_dir, config)
    server, base_url = _serve(site_dir.parent)
    try:
        status, _, body = http_get(f"{base_url}{prefix}/docker-images/")
        assert status == 200
        html = body.decode("utf-8")
        assert f'href="{prefix}/static/css/docker-images.css"' in html
        assert f'src="{prefix}/static/js/docker-images.js"' in html
        assert f'<a class="nav-link active" href="{prefix}/docker-images/" aria-current="page">' in html
        assert f'src="{prefix}/static/js/app.js"' in html
        assert "http://" not in html and "https://" not in html
        status, _, js = http_get(f"{base_url}{prefix}/static/js/docker-images.js")
        assert status == 200
        assert b"appUrl" in js
    finally:
        server.shutdown()
        server.server_close()
