"""End-to-end loopback tests for the NPU PRs page and published JSON.

Builds the real static site into a temporary directory, publishes a snapshot
through the real collector service against the in-memory fake GitHub, serves
the tree with ``python -m http.server`` on an ephemeral loopback port, and
checks the page, its local assets and the three JSON files over HTTP. No
external network access happens here and no shared e2e file is edited.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts.build_site import build_site, load_app_config, validate_app_config
from tests.unit.npu_prs.fixtures import run_collect

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
APP_CONFIG_PATH = REPO_ROOT / "config" / "app.yml"

EXPECTED_SCRIPTS = [
    "/static/vendor/bootstrap/bootstrap.bundle.min.js",
    "/static/js/app.js",
    "/static/vendor/chart.umd.min.js",
    "/static/js/npu-prs.js",
]
EXPECTED_STYLESHEETS = [
    "/static/vendor/bootstrap/bootstrap.min.css",
    "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
    "/static/css/amd-style.css",
    "/static/css/app.css",
    "/static/css/npu-prs.css",
]
PAGE_HOOKS = (
    "npu-prs-header",
    "npu-prs-pending",
    "main-loading",
    "main-error",
    "dashboard",
    "npu-prs-warnings",
    "npu-prs-coverage",
    "summary-cards",
    "summary-merged",
    "summary-merged-value",
    "summary-merged-note",
    "summary-open",
    "summary-open-value",
    "summary-open-note",
    "summary-contributors",
    "summary-contributors-value",
    "summary-contributors-note",
    "summary-avg",
    "summary-avg-value",
    "summary-avg-note",
    "section-card",
    "section-window",
    "section-tiles",
    "section-note",
    "trend-card",
    "trend-title",
    "trend-criteria",
    "trend-ranges",
    "trend-range-7",
    "trend-range-30",
    "trend-range-90",
    "trend-range-365",
    "trend-range-730",
    "trend-range-ytd",
    "trend-summary",
    "trend-status",
    "trend-chart-box",
    "trend-chart",
    "author-card",
    "author-window",
    "author-status",
    "author-table",
    "author-summary",
    "author-rows",
    "prs-card",
    "merged-tab",
    "merged-count",
    "open-tab",
    "open-count",
    "merged-pane",
    "open-pane",
    "prs-filter-info",
    "merged-search",
    "prs-pagination",
    "prs-loading",
    "prs-empty",
    "prs-table",
    "prs-rows",
    "open-prs-loading",
    "open-prs-empty",
    "open-prs-table",
    "open-prs-filter-info",
    "open-search",
    "open-prs-pagination",
    "open-prs-rows",
    "npu-prs-refresh",
    "prs-updated-time",
    "link-upstream",
    "link-npu-search",
    "repo-buttons",
    "prTabs",
)


def http_get(url: str) -> tuple[int, dict[str, str], bytes]:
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
        stderr = process.stderr.read() if process.stderr is not None else ""
        pytest.fail(f"http.server did not report a port (line={line!r}, stderr={stderr!r})")
    return match.group(1)


@pytest.fixture(scope="module")
def served(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Build the page, publish fake-collected JSON, and serve on loopback."""
    tmp_path = tmp_path_factory.mktemp("npu_prs_e2e")
    site_dir = tmp_path / "site"
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG_PATH))
    summary, _, _ = run_collect(tmp_path)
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
            "tmp_path": tmp_path,
            "summary": summary,
            "base_url": f"http://127.0.0.1:{port}",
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


def test_served_npu_prs_page_has_amd_tracker_hooks_and_local_assets(served) -> None:
    base_url = served["base_url"]
    status, headers, body = http_get(f"{base_url}/npu-prs/")
    assert status == 200
    assert "text/html" in headers.get("content-type", "")
    assert not body.startswith(b"\xef\xbb\xbf"), "served page must not carry a UTF-8 BOM"
    html = body.decode("utf-8")

    # Local stack only: shared shell + local Chart.js + page module.
    sources = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)
    assert sources == EXPECTED_SCRIPTS
    assert '<script type="module" src="/static/js/npu-prs.js"></script>' in html
    links = re.findall(r'<link\b[^>]*\brel="stylesheet"[^>]*\bhref="([^"]+)"', html)
    assert links == EXPECTED_STYLESHEETS
    assert "http://" not in html and "https://" not in html
    assert "cdn" not in html.lower()
    assert "nvidia" not in html.lower()
    assert "rocm" not in html.lower()

    # Page title/icon/header hooks and the tracker-shaped sections.
    assert '<body data-page="npu-prs">' in html
    assert "NPU PR Tracker" in html
    assert "bi-git" in html
    assert re.search(r'<a class="nav-link active" href="/npu-prs/" aria-current="page">', html)
    for hook in PAGE_HOOKS:
        assert f'id="{hook}"' in html, f"missing hook id={hook}"
    for text in (
        "By Section",
        "Merged per Day",
        "PRs by Author",
        "NPU PRs",
        "Merged",
        "Open",
        "Uncategorized",
        "label:npu",
        "pending",
        "7d",
        "30d",
        "90d",
        "1y",
        "2y",
        "YTD",
        "Search #, title, author, label",
        "Asia/Shanghai",
        "draft",
        "run-ci-npu-extra",
    ):
        assert text in html, f"page is missing {text!r}"
    # The page must not switch to NVIDIA or AMD section vocabulary.
    for forbidden in ("nvidia", "rocm", "aiter", "kernels", "MI300", "Cause & Fix", "AI Review"):
        assert forbidden not in html, f"unexpected content on NPU PRs page: {forbidden}"

    # Local assets are served and carry the page behaviour.
    status, headers, js = http_get(f"{base_url}/static/js/npu-prs.js")
    assert status == 200 and "javascript" in headers.get("content-type", "")
    for marker in (
        b'from "./npu-prs-render.js"',
        b"/api/npu-prs/",
        b"merged-trend.json",
        b"open.json",
        b"upstream.json",
        b"globalThis.Chart",
        b"new ChartCtor",
    ):
        assert marker in js, f"npu-prs.js missing {marker!r}"
    assert b"nvidia" not in js.lower()
    assert b"data-retry-merged" in js
    assert b"data-retry-open" in js
    assert b"data-page=" in js

    status, headers, render_js = http_get(f"{base_url}/static/js/npu-prs-render.js")
    assert status == 200 and "javascript" in headers.get("content-type", "")
    for exported in (
        b"export function resolveWindow",
        b"export function buildTrendSeries",
        b"export function buildAuthorRows",
        b"export function filterPrs",
        b"export function paginate",
        b"export function coverageNote",
        b"export function sectionBadges",
    ):
        assert exported in render_js, f"render module missing {exported!r}"
    assert b"nvidia" not in render_js.lower()

    for path, markers in (
        ("/static/css/npu-prs.css", (b".section-tile", b".author-scroll", b".pr-summary-card", b".pr-search-box")),
        ("/static/css/amd-style.css", (b".card-header",)),
        ("/static/css/app.css", (b".navbar-brand__tag",)),
    ):
        status, headers, css = http_get(f"{base_url}{path}")
        assert status == 200, path
        assert "text/css" in headers.get("content-type", ""), path
        for marker in markers:
            assert marker in css, f"{path} missing {marker!r}"
        assert not css.startswith(b"\xef\xbb\xbf"), path
        assert b"http://" not in css and b"https://" not in css, path
        assert b"@import" not in css, path

    status, headers, chart = http_get(f"{base_url}/static/vendor/chart.umd.min.js")
    assert status == 200 and "javascript" in headers.get("content-type", "")
    assert len(chart) > 100_000
    assert b"Chart.js v4.6.3" in chart[:400]


def test_served_npu_prs_json_matches_contract_and_collection_summary(served) -> None:
    base_url = served["base_url"]
    summary = served["summary"]

    status, headers, raw = http_get(f"{base_url}/api/npu-prs/merged-trend.json")
    assert status == 200
    assert "application/json" in headers.get("content-type", "")
    merged = json.loads(raw.decode("utf-8"))
    assert merged["timezone"] == "Asia/Shanghai"
    assert merged["start"] == "2026-11-20" and merged["end"] == "2026-12-24"
    assert merged["days"] == 35
    assert merged["coverage"]["complete"] is True
    assert merged["config"]["sections_version"] == "pending"
    assert merged["rules"]["sections"]["status"] == "pending"
    assert merged["sections"] == []
    assert merged["stats"]["total"] == summary["merged_total"] == 5
    assert len(merged["npu_prs"]) == 5
    assert [pr["number"] for pr in merged["npu_prs"]] == [1009, 1004, 1003, 1002, 1001]
    assert all(pr["criteria"] == ["label:npu"] for pr in merged["npu_prs"])
    assert all(pr["sections"] == [] for pr in merged["npu_prs"])
    assert "2026-12-24" in merged["stats"]["by_day"]
    assert "2026-11-20" in merged["stats"]["by_day"]
    assert merged["degraded"] is False

    status, headers, raw_open = http_get(f"{base_url}/api/npu-prs/open.json")
    assert status == 200
    assert "application/json" in headers.get("content-type", "")
    open_doc = json.loads(raw_open.decode("utf-8"))
    assert open_doc["available"] is True
    assert open_doc["stats"]["total"] == summary["open_total"] == 3
    assert [pr["number"] for pr in open_doc["open_prs"]] == [2003, 2002, 2001]
    assert all(pr["state"] == "open" and pr["merged_at"] is None for pr in open_doc["open_prs"])
    assert open_doc["open_prs"][1]["draft"] is True

    status, headers, raw_up = http_get(f"{base_url}/api/npu-prs/upstream.json")
    assert status == 200
    assert "application/json" in headers.get("content-type", "")
    upstream = json.loads(raw_up.decode("utf-8"))
    assert upstream["repo"] == "sgl-project/sglang"
    assert upstream["window"] == {"start": "2026-11-20", "end": "2026-12-24", "days": 35}
    assert upstream["coverage"]["complete"] is True
    assert sum(upstream["by_day"].values()) == summary["upstream_total"] == 4
    assert sum(upstream["by_day_utc"].values()) == 5
    assert upstream["degraded"] is False
    for text in (raw, raw_open, raw_up):
        lowered = text.decode("utf-8").lower()
        assert "nvidia" not in lowered and "rocm" not in lowered

    # A missing JSON file is a plain 404 (the page shows its error/empty state).
    status, _, _ = http_get(f"{base_url}/api/npu-prs/does-not-exist.json")
    assert status == 404


def test_build_is_additive_for_published_npu_prs_json(served) -> None:
    site_dir = served["site_dir"]
    merged_path = site_dir / "api" / "npu-prs" / "merged-trend.json"
    before = merged_path.read_bytes()
    # Rebuilding the shell must never remove or rewrite collected payloads.
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG_PATH))
    assert merged_path.read_bytes() == before
    assert (site_dir / "api" / "npu-prs" / "open.json").is_file()
    assert (site_dir / "api" / "npu-prs" / "upstream.json").is_file()


def test_base_path_prefixes_page_assets_and_links(tmp_path: Path) -> None:
    raw = yaml.safe_load(APP_CONFIG_PATH.read_text(encoding="utf-8"))
    raw["base_path"] = "/sglang-ci"
    config = validate_app_config(raw)
    site_dir = tmp_path / "site"
    build_site(WEB_DIR, site_dir, config)
    html = (site_dir / "npu-prs" / "index.html").read_text(encoding="utf-8")
    sources = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)
    assert sources == [f"/sglang-ci{path}" for path in EXPECTED_SCRIPTS]
    links = re.findall(r'<link\b[^>]*\brel="stylesheet"[^>]*\bhref="([^"]+)"', html)
    assert links == [f"/sglang-ci{path}" for path in EXPECTED_STYLESHEETS]
    assert '<a class="nav-link active" href="/sglang-ci/npu-prs/" aria-current="page">' in html
    assert 'href="/sglang-ci/"' in html
    assert "http://" not in html and "https://" not in html
    assert 'window.APP_CONFIG = ' in html
    assert '"base_path": "/sglang-ci"' in html


def test_page_error_hooks_exist_without_published_json(tmp_path: Path) -> None:
    site_dir = tmp_path / "site"
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG_PATH))
    html = (site_dir / "npu-prs" / "index.html").read_text(encoding="utf-8")
    # Without JSON the page still serves its shell; the controller shows the
    # loading -> error state with a Retry button instead of fabricating data.
    assert 'id="main-loading"' in html
    assert 'id="main-error"' in html and 'class="d-none"' in html
    assert 'id="dashboard" class="d-none"' in html
    assert not (site_dir / "api" / "npu-prs" / "merged-trend.json").exists()
    assert "NPU PR data is not available yet" in (
        (REPO_ROOT / "web" / "static" / "js" / "npu-prs.js").read_text(encoding="utf-8")
    )
