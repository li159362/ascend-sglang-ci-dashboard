"""Tests for the static site shell and build script.

The shell mirrors the AMD SGLang CI dashboard: Bootstrap 5.3.0 and Bootstrap
Icons 1.11.0 are vendored locally, AMD's style.css is copied/adapted, and the
Nightly CI page is a NPU-only clone of AMD's Nightly CI page.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from jinja2 import StrictUndefined, UndefinedError

from scripts.build_site import (
    build_environment,
    build_parser,
    build_site,
    load_app_config,
    main,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
APP_CONFIG_PATH = REPO_ROOT / "config" / "app.yml"
STATIC_DIR = WEB_DIR / "static"
VENDOR_DIR = STATIC_DIR / "vendor"
VENDOR_CHART = VENDOR_DIR / "chart.umd.min.js"
VENDOR_CHART_LICENSE = VENDOR_DIR / "Chart.js.LICENSE.md"
VENDOR_BOOTSTRAP_CSS = VENDOR_DIR / "bootstrap" / "bootstrap.min.css"
VENDOR_BOOTSTRAP_JS = VENDOR_DIR / "bootstrap" / "bootstrap.bundle.min.js"
VENDOR_BOOTSTRAP_LICENSE = VENDOR_DIR / "bootstrap" / "LICENSE"
VENDOR_ICONS_CSS = VENDOR_DIR / "bootstrap-icons" / "bootstrap-icons.min.css"
VENDOR_ICONS_FONTS = VENDOR_DIR / "bootstrap-icons" / "fonts"
VENDOR_ICONS_LICENSE = VENDOR_DIR / "bootstrap-icons" / "LICENSE"
AMD_STYLE_CSS = STATIC_DIR / "css" / "amd-style.css"
APP_CSS = STATIC_DIR / "css" / "app.css"
NIGHTLY_CSS = STATIC_DIR / "css" / "nightly-ci.css"

EXPECTED_RENDERED_FILES = (
    "coverage/index.html",
    "nightly-ci/index.html",
    "day0/index.html",
    "npu-prs/index.html",
    "index.html",
    "404.html",
)
EXPECTED_STATIC_FILES = (
    "css/amd-style.css",
    "css/app.css",
    "css/coverage.css",
    "css/day0.css",
    "css/nightly-ci.css",
    "css/npu-prs.css",
    "js/app.js",
    "js/coverage.js",
    "js/day0.js",
    "js/nightly.js",
    "js/nightly-render.js",
    "js/npu-prs.js",
    "vendor/bootstrap/bootstrap.min.css",
    "vendor/bootstrap/bootstrap.bundle.min.js",
    "vendor/bootstrap/LICENSE",
    "vendor/bootstrap/VERSION",
    "vendor/bootstrap-icons/bootstrap-icons.min.css",
    "vendor/bootstrap-icons/fonts/bootstrap-icons.woff2",
    "vendor/bootstrap-icons/fonts/bootstrap-icons.woff",
    "vendor/bootstrap-icons/LICENSE",
    "vendor/bootstrap-icons/VERSION",
    "vendor/chart.umd.min.js",
    "vendor/Chart.js.LICENSE.md",
    "vendor/html2canvas/html2canvas.min.js",
    "vendor/html2canvas/LICENSE",
    "vendor/html2canvas/VERSION",
)
REQUIRED_NIGHTLY_IDS = (
    "nightly-header",
    "cache-status",
    "nightly-shot",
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
    "runReportLink",
    "runReportLabel",
    "selected-jobs-label",
    "jobs-placeholder",
    "jobs-content",
    "job-rows",
    "prCard",
    "prCount",
    "prFilterLabel",
    "prDate",
    "prUpdated",
    "prGroup",
    "prImage",
    "prUnlinked",
    "prBotComments",
    "prShot",
    "prBody",
    "reportCard",
    "reportDate",
    "reportStatus",
    "reportSnapshot",
    "reportIssueLink",
    "reportIssueLabel",
    "reportBody",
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
    "boardCard",
    "boardRange",
    "boardCauses",
    "boardCausesCount",
    "boardFixes",
    "boardFixesCount",
    "updated-at",
    "timezone-label",
)
FORBIDDEN_MARKERS = (
    "nvidia",
    "pr-test-nvidia",
    "nightly-test-nvidia",
    "weekly-test-nvidia",
    "nv pr",
    "nv nightly",
    "nv weekly",
    "aiter",
    "miles",
    "amd bot",
    "amd-bot",
    "amd prs",
    "rocm",
    "mi355x",
    "how to read this page",
    "explanation-details",
    "warning-strip",
    "line-health",
    "line-card",
    "line-chip",
)
EXPECTED_NAV_TABS = (
    "Summary",
    "Coverage",
    "Benchmarks",
    "Nightly CI",
    "Day-0",
    "Docker Images",
    "Runner Health",
    "NPU PRs",
)
# The ordered pages declared by config/app.yml (AMD nav order).
EXPECTED_PAGES = [
    {
        "id": "summary",
        "label": "Summary",
        "path": "/summary/",
        "icon": "bi-grid-1x2",
        "enabled": False,
    },
    {
        "id": "coverage",
        "label": "Coverage",
        "path": "/coverage/",
        "icon": "bi-bar-chart-steps",
        "enabled": True,
    },
    {
        "id": "benchmarks",
        "label": "Benchmarks",
        "path": "/benchmarks/",
        "icon": "bi-speedometer2",
        "enabled": False,
    },
    {
        "id": "nightly-ci",
        "label": "Nightly CI",
        "path": "/nightly-ci/",
        "icon": "bi-moon-stars",
        "enabled": True,
    },
    {
        "id": "day0",
        "label": "Day-0",
        "path": "/day0/",
        "icon": "bi-rocket-takeoff",
        "enabled": True,
    },
    {
        "id": "docker-images",
        "label": "Docker Images",
        "path": "/docker-images/",
        "icon": "bi-box-seam",
        "enabled": False,
    },
    {
        "id": "runner-health",
        "label": "Runner Health",
        "path": "/runner-health/",
        "icon": "bi-heart-pulse",
        "enabled": False,
    },
    {
        "id": "npu-prs",
        "label": "NPU PRs",
        "path": "/npu-prs/",
        "icon": "bi-git",
        "enabled": True,
    },
]


def write_app_config(path: Path, overrides: dict[str, Any] | None = None) -> Path:
    """Write a minimal app config to ``path`` with optional overrides."""
    raw: dict[str, Any] = {
        "site_title": "SGLang CI · Ascend NPU",
        "base_path": "",
        "default_window_days": 7,
        "pages": [{"id": "nightly-ci", "label": "Nightly CI", "path": "/nightly-ci/"}],
    }
    if overrides:
        raw.update(overrides)
    path.write_text(
        yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return path


def extract_app_config(html: str) -> dict[str, Any]:
    """Parse the inline ``window.APP_CONFIG = {...}`` assignment from HTML."""
    marker = "window.APP_CONFIG = "
    assert marker in html, "window.APP_CONFIG assignment missing"
    start = html.index(marker) + len(marker)
    end = html.index(";</script>", start)
    parsed = json.loads(html[start:end])
    assert isinstance(parsed, dict)
    return parsed


def script_sources(html: str) -> list[str]:
    """Return the ``src`` values of all script tags in document order."""
    return re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)


def link_hrefs(html: str) -> list[str]:
    """Return the ``href`` values of all stylesheet link tags in order."""
    return re.findall(r'<link\b[^>]*\brel="stylesheet"[^>]*\bhref="([^"]+)"', html)


def resource_urls(html: str) -> list[str]:
    """Return resource URLs referenced by script/link/img tags."""
    return re.findall(
        r'<(?:script|link|img)\b[^>]*\b(?:src|href)="([^"]+)"', html
    )


def assert_local_resources(html: str) -> None:
    """Every script/link/img resource must point at a local path."""
    urls = resource_urls(html)
    assert urls, "expected local CSS/JS resources"
    for url in urls:
        assert not re.match(r"^(?:https?:)?//", url), f"external resource: {url}"
        assert "cdn" not in url.lower(), f"CDN resource: {url}"


def assert_no_cdn_hosts(html: str) -> None:
    """No known CDN host may appear anywhere in the HTML."""
    lowered = html.lower()
    for marker in ("cdn.jsdelivr", "unpkg", "cdnjs", "jsdelivr", "googleapis"):
        assert marker not in lowered, f"unexpected CDN reference: {marker}"


def window_button(html: str, days: int) -> str:
    """Return the opening tag of the window button for ``days``."""
    match = re.search(rf'<button\b[^>]*\bdata-window-days="{days}"[^>]*>', html)
    assert match is not None, f"window button for {days}d not found"
    return match.group(0)


def nav_items(html: str) -> list[str]:
    """Return the visible text of each primary navbar tab, in order."""
    block_match = re.search(
        r'<ul class="navbar-nav me-auto">([\s\S]*?)</ul>', html
    )
    assert block_match is not None, "primary nav list missing"
    items = re.findall(r'<li class="nav-item">([\s\S]*?)</li>', block_match.group(1))
    labels: list[str] = []
    for item in items:
        item = re.sub(r'<span class="visually-hidden">[\s\S]*?</span>', "", item)
        inner = re.search(r"<(?:a|span)\b[^>]*>([\s\S]*?)</(?:a|span)>", item)
        assert inner is not None, f"unrecognized nav item: {item!r}"
        text = re.sub(r"<[^>]+>", " ", inner.group(1))
        labels.append(" ".join(text.split()))
    return labels


def table_headers(html: str, table_id: str) -> list[str]:
    """Return stripped ``<th>`` heading texts for the table with ``table_id``."""
    match = re.search(
        rf'<table\b[^>]*\bid="{re.escape(table_id)}"[^>]*>([\s\S]*?)</table>',
        html,
    )
    assert match is not None, f"table {table_id} missing"
    thead = re.search(r"<thead[^>]*>([\s\S]*?)</thead>", match.group(1))
    assert thead is not None, f"table {table_id} has no thead"
    cells = re.findall(r"<th\b[^>]*>([\s\S]*?)</th>", thead.group(1))
    return [" ".join(re.sub(r"<[^>]+>", "", cell).split()) for cell in cells]


@pytest.fixture(scope="module")
def built_site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    site_dir = tmp_path_factory.mktemp("built_site")
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG_PATH))
    return site_dir


@pytest.fixture(scope="module")
def nightly_html(built_site: Path) -> str:
    return (built_site / "nightly-ci" / "index.html").read_text(encoding="utf-8")


# --- config and builder ------------------------------------------------------


def test_repo_app_config_declares_site_shell() -> None:
    raw = yaml.safe_load(APP_CONFIG_PATH.read_text(encoding="utf-8"))
    config = load_app_config(APP_CONFIG_PATH)
    expected = {
        "site_title": "SGLang CI · Ascend NPU",
        "base_path": "",
        "default_window_days": 7,
        "home_page": "nightly-ci",
        "pages": EXPECTED_PAGES,
    }
    assert config == expected
    assert raw == expected


@pytest.mark.parametrize(
    ("raw_base_path", "expected"),
    [
        ("", ""),
        ("/", ""),
        ("sglang-ci", "/sglang-ci"),
        ("sglang-ci/", "/sglang-ci"),
        ("/sglang-ci/", "/sglang-ci"),
    ],
)
def test_load_app_config_normalizes_base_path(
    tmp_path: Path, raw_base_path: str, expected: str
) -> None:
    path = write_app_config(tmp_path / "app.yml", {"base_path": raw_base_path})
    assert load_app_config(path)["base_path"] == expected


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"site_title": None}, "site_title"),
        ({"site_title": "   "}, "site_title"),
        ({"base_path": "https://evil.example/x"}, "base_path"),
        ({"default_window_days": 30}, "default_window_days"),
        ({"default_window_days": True}, "default_window_days"),
        ({"pages": []}, "pages"),
        ({"pages": [{"id": "nightly-ci", "label": "Nightly CI", "path": "/"}]}, "path"),
        (
            {"pages": [{"id": "nightly-ci", "label": "Nightly CI", "path": "/../secret/"}]},
            "path",
        ),
        (
            {"pages": [{"id": "Nightly CI", "label": "Nightly CI", "path": "/nightly-ci/"}]},
            "id",
        ),
    ],
)
def test_load_app_config_rejects_invalid_config(
    tmp_path: Path, override: dict[str, Any], message: str
) -> None:
    path = write_app_config(tmp_path / "app.yml", override)
    with pytest.raises(ValueError, match=message):
        load_app_config(path)


def test_build_site_writes_pages_and_copies_static_assets(built_site: Path) -> None:
    for relative in EXPECTED_RENDERED_FILES:
        path = built_site / relative
        assert path.is_file(), f"missing built file: {relative}"
        assert path.stat().st_size > 0, f"empty built file: {relative}"
    for relative in EXPECTED_STATIC_FILES:
        path = built_site / "static" / relative
        assert path.is_file(), f"missing built file: static/{relative}"
        assert path.stat().st_size > 0, f"empty built file: static/{relative}"

    source_files = {
        p.relative_to(STATIC_DIR) for p in STATIC_DIR.rglob("*") if p.is_file()
    }
    built_static = built_site / "static"
    built_files = {
        p.relative_to(built_static) for p in built_static.rglob("*") if p.is_file()
    }
    assert built_files == source_files
    for relative in source_files:
        assert (built_static / relative).read_bytes() == (
            STATIC_DIR / relative
        ).read_bytes(), f"static file differs after copy: {relative}"


# --- shell / navbar ----------------------------------------------------------


def test_shell_mirrors_amd_navbar_banner_and_updated_bar(nightly_html: str) -> None:
    html = nightly_html
    assert '<nav class="navbar navbar-expand-lg navbar-dark bg-primary" aria-label="Primary">' in html
    assert '<i class="bi bi-graph-up"></i> SGLang Dashboard' in html
    assert '<span class="navbar-brand__tag">NPU</span>' in html
    assert nav_items(html) == list(EXPECTED_NAV_TABS)
    assert 'href="/nightly-ci/"' in html
    assert 'aria-current="page"' in html
    assert (
        '<a class="nav-link active" href="/nightly-ci/" aria-current="page">'
        '<i class="bi bi-moon-stars"></i> Nightly CI</a>'
    ) in html
    assert html.count('aria-current="page"') == 1
    # Page templates may add their own aria-disabled placeholders (e.g. pending
    # report buttons); the shell's four disabled future tabs are nav spans.
    assert (
        len(
            re.findall(
                r'<span class="nav-link disabled" aria-disabled="true" title="Coming soon">',
                html,
            )
        )
        == 4
    )
    assert "Coming soon" in html

    # The navbar is rendered from config/app.yml: every page carries its icon,
    # enabled pages are links, disabled pages are "Coming soon" spans.
    for item in EXPECTED_PAGES:
        icon = f'<i class="bi {item["icon"]}"></i>'
        assert icon in html, f"nav icon missing for {item['id']}"
        if item["enabled"]:
            assert f'href="{item["path"]}"' in html, f"nav link missing for {item['id']}"
        else:
            assert (
                '<span class="nav-link disabled" aria-disabled="true" title="Coming soon">'
                f'{icon} {item["label"]}'
            ) in html, f"disabled nav span missing for {item['id']}"

    # AMD-style static banner: same copy shape/cadence as AMD (auto-updates
    # every 20 minutes), with the NPU dashboard owner wording kept generic.
    banner = re.search(r'<div class="static-banner"[^>]*>([\s\S]*?)</div>', html)
    assert banner is not None
    banner_text = " ".join(re.sub(r"<[^>]+>", " ", banner.group(1)).split())
    assert banner_text == (
        "This is a static snapshot. Data auto-updates every 20 minutes. "
        "Please reach out to the CI dashboard owner for any question."
    )
    assert "bi-clock-history" in banner.group(1)

    # Last Updated + AMD's timezone selector (Local / Beijing / Pacific / UTC)
    # in the right-aligned bar. The legacy #updated-at / #timezone-label hooks
    # stay for the shared tests and page controllers.
    assert 'id="page-updated-bar"' in html
    assert "Last Updated:" in html
    assert 'id="page-updated-stamp"' in html
    assert 'id="page-last-updated"' in html
    assert '<time id="updated-at" data-updated-at>' in html
    assert 'id="timeZoneSelect"' in html
    assert 'onchange="setDisplayTimeZone(this.value)"' in html
    assert 'data-no-capture' in html
    assert 'aria-label="Time zone"' in html
    assert (
        'title="Time zone for every time on the site. '
        'Remembered for your next visit."'
    ) in html
    for value, label in (
        ("local", "Local time"),
        ("beijing", "Beijing time"),
        ("pt", "Pacific time"),
        ("utc", "UTC"),
    ):
        assert f'<option value="{value}">{label}</option>' in html
    assert (
        '<label class="visually-hidden" id="timezone-label" for="timeZoneSelect">'
        "Time zone</label>"
    ) in html

    # GitHub dropdown: NPU workflow links, repo, live status text + status dot.
    assert 'id="githubDropdown"' in html
    assert 'id="github-status-dot"' in html
    assert 'id="github-status-link"' in html
    assert 'id="github-status-text">checking...</span>' in html
    for key in ("nightly", "pr_test", "image", "repo", "status"):
        assert f'data-github-key="{key}"' in html

    # Footer mirrors AMD: GitHub Status + visitors slot. The NPU site has no
    # visitor counter API yet, so the slot shows an empty placeholder (—).
    footer = re.search(r'<footer\b[\s\S]*?</footer>', html)
    assert footer is not None
    footer_html = footer.group(0)
    assert 'data-github-key="status"' in footer_html
    assert 'id="visitor-count">—</span> visitors' in footer_html
    assert 'data-github-key="repo"' not in footer_html
    assert "http://" not in html
    assert "https://" not in html


def test_nightly_page_has_amd_header_window_and_npu_actions(nightly_html: str) -> None:
    html = nightly_html
    assert '<h1 class="display-6"><i class="bi bi-moon-stars"></i> Nightly CI Health</h1>' in html
    assert "Upstream nightly test pass/fail tracking" in html
    assert "scheduled runs on <code>main</code>" in html
    assert "Ascend NPU workflows" in html

    # AMD header: cache freshness slot + Copy as image before refresh (no custom window range).
    assert 'id="cache-status"' in html
    assert 'id="nightly-shot"' in html
    assert "Copy as image" in html
    assert 'id="window-range"' not in html
    assert 'id="refresh-button"' in html
    seven = window_button(html, 7)
    fourteen = window_button(html, 14)
    assert 'aria-pressed="true"' in seven and "active" in seven
    assert 'aria-pressed="false"' in fourteen and "active" not in fourteen
    assert ">7d</button>" in html and ">14d</button>" in html

    assert 'id="workflow-actions"' in html
    for action_id, line_id, label in (
        ("action-pr-test", "npu_nightly_pr", "PR Test"),
        ("action-nightly", "npu_nightly", "Nightly"),
        ("action-image", "npu_image", "Release Docker Images"),
    ):
        tag = re.search(rf'<a\b[^>]*\bid="{action_id}"[^>]*>', html)
        assert tag is not None, f"missing workflow action {action_id}"
        assert f'data-workflow-action="{line_id}"' in tag.group(0)
        assert label in html
    assert "NV PR Test" not in html
    assert "NV Nightly" not in html
    assert "NV Weekly" not in html


# --- page layout and controls ------------------------------------------------


def test_nightly_page_has_amd_two_equal_columns_and_loading_hooks(nightly_html: str) -> None:
    html = nightly_html
    # Two equal main columns (left overview/trend + right Test Results); the PR-author board
    # below also splits 50/50 with the same Bootstrap column class.
    assert html.count('<div class="col-lg-6">') == 2
    assert html.count('<div class="col-lg-6 results-col">') == 1
    assert html.count('<div class="col-lg-6 border-end">') == 1
    assert html.index('<div class="col-lg-6">') < html.index('<div class="col-lg-6 results-col">')
    assert 'class="col-lg-7"' not in html
    assert 'id="overview-card"' in html
    assert 'id="test-results"' in html
    assert 'id="main-loading"' in html
    assert 'id="main-error"' in html
    assert 'id="dashboard"' in html
    assert 'id="empty-state"' in html
    assert 'id="warnings"' in html
    assert 'class="spinner-border text-primary"' in html


def test_daily_run_overview_clones_amd_card(nightly_html: str) -> None:
    html = nightly_html
    assert "Daily Run Overview" in html
    assert 'id="line-select"' in html
    assert '<option value="">All NPU lines</option>' in html
    assert ">Hide trend</span>" in html
    assert 'id="trend-toggle"' in html
    assert 'id="selected-run-label"' in html
    assert 'id="selected-run-summary"' in html

    table = re.search(r'<table\b[^>]*\bid="overview-table"[^>]*>', html)
    assert table is not None
    assert 'class="table table-hover table-sm mb-0 overview-table"' in table.group(0)
    assert 'style="max-height: 550px;"' in html
    assert table_headers(html, "overview-table") == [
        "Date",
        "Workflow",
        "Jobs Passed",
        "Failed",
        "Skip/Cncl",
        "Tests Passed",
        "Pass Rate",
        "Duration",
        "Run",
    ]
    assert 'id="daily-rows"' in html
    assert 'id="window-range"' not in html
    # Pending daily-report icon slot is rendered by the JS date cell; the static header keeps AMD's 9 columns.


def test_pass_rate_trend_card_clones_amd_controls(nightly_html: str) -> None:
    html = nightly_html
    assert 'id="trend-card"' in html
    assert '<h6 class="mb-0" id="trend-title">Pass Rate Trend</h6>' in html
    assert 'data-metric="pass_rate"' in html
    assert 'data-metric="duration"' in html
    assert ">Pass Rate</button>" in html and ">Duration</button>" in html
    assert "Last <span id=\"range-label\">7</span> days" in html
    assert 'id="trend-chart"' in html
    assert 'id="trend-placeholder"' in html


def test_test_results_card_clones_amd_controls_and_job_table(nightly_html: str) -> None:
    html = nightly_html
    assert 'id="test-results"' in html
    assert "Test Results" in html
    assert 'id="selected-jobs-label"' in html
    # AMD's Daily report slot starts as a pending (disabled) control until the
    # AI-report index/report for the selected run's Beijing date is loaded.
    assert 'id="runReportLink"' in html
    assert 'id="runReportLabel"' in html
    assert "Daily report (pending)" in html
    assert "Pending — no CI Monitor daily report is available for the selected run's Beijing date (Asia/Shanghai, UTC+8) yet" in html
    assert 'id="jobs-placeholder"' in html
    assert 'id="jobs-content"' in html
    assert 'id="job-rows"' in html
    # The NPU-only Test Results toolbar/meta is gone: AMD's table has only these columns and a row click.
    for removed in (
        'id="run-actions"',
        'id="run-select"',
        'id="hardware-filter"',
        'id="only-failed"',
        'id="run-meta"',
        'id="jobs-note"',
        'id="job-filters"',
    ):
        assert removed not in html, f"non-AMD Test Results hook still present: {removed}"
    table = re.search(r'<table\b[^>]*class="table table-sm table-hover table-wrap mb-0 results-table"[^>]*>', html)
    assert table is not None
    results_thead = re.search(
        r'<table class="table table-sm table-hover table-wrap mb-0 results-table"[\s\S]*?<thead[^>]*>([\s\S]*?)</thead>',
        html,
    )
    assert results_thead is not None
    headers = [
        " ".join(re.sub(r"<[^>]+>", " ", cell).split())
        for cell in re.findall(r"<th\b[^>]*>([\s\S]*?)</th>", results_thead.group(1))
    ]
    assert headers == ["Job Name", "Status", "Duration", "Log", "Cause PR", "In-flight fix"]
    assert "Click a row in Daily Run Overview to see job details" in html
    assert 'style="width: 68px;"' in html and 'style="width: 64px;"' in html and 'style="width: 34px;"' in html
    # The CI Monitor column tooltips now describe the real Cause PR / In-flight
    # fix semantics; the pending state is rendered in the cells, not the header.
    assert "The PR the CI monitor thinks broke this job (or whose new test first caught it)" in html
    assert "The PR fixing it: green = the bot confirmed it, yellow = a candidate it has not" in html


def test_job_status_matrix_clones_amd_card_and_controls(nightly_html: str) -> None:
    html = nightly_html
    assert 'id="matrix-card"' in html
    assert '<i class="bi bi-table"></i> Job Status Matrix' in html
    assert 'id="show-passing-jobs"' in html
    assert "Show passing jobs" in html
    assert 'id="matrix-hardware-filter"' in html
    assert 'id="matrix-line-filter"' in html
    assert 'data-matrix-line=""' in html
    assert ">All NPU lines</button>" in html
    assert 'id="matrix-scroll"' in html
    assert 'style="max-height: 600px; overflow: auto;"' in html
    assert 'id="matrix-table"' in html
    assert 'id="matrix-head"' in html
    assert 'id="matrix-body"' in html
    assert 'id="matrix-legend"' in html
    assert 'id="matrix-slot-coverage"' in html

    legend = re.search(r'<div class="matrix-legend[^>]*" id="matrix-legend">([\s\S]*?)</div>', html)
    assert legend is not None
    legend_html = legend.group(1)
    for marker in (
        "Pass",
        "Fail",
        "Skip",
        "Missing",
        "Not scheduled",
        "Conditional",
        "Running",
        "Unknown",
        "Persistent failure (N fails)",
        "Tests under a cell",
    ):
        assert marker in legend_html, f"matrix legend missing {marker}"
    for symbol in ("✓", "✗", "○", "⊘", "◐", "⧖", "?"):
        assert symbol in legend_html, f"matrix legend missing symbol {symbol}"


def test_nightly_page_is_npu_only_and_drops_old_custom_sections(nightly_html: str) -> None:
    html = nightly_html
    lowered = html.lower()
    for marker in FORBIDDEN_MARKERS:
        assert marker not in lowered, f"forbidden marker in page: {marker}"
    for old_id in (
        'id="health"',
        'id="line-cards"',
        'id="explanation"',
        'id="explanation-lines"',
        'id="overview-kpis"',
        'id="run-summary"',
        'id="run-actions"',
        'id="run-select"',
        'id="hardware-filter"',
        'id="only-failed"',
        'id="run-meta"',
        'id="jobs-note"',
        'id="window-range"',
        'id="daily-table"',
    ):
        assert old_id not in html, f"old custom hook still present: {old_id}"
    assert 'id="matrix-table"' in html
    assert "nvidia" not in lowered
    assert re.search(r"\bNV\b", html) is None
    assert "How to read this page" not in html


def test_amd_only_report_modules_start_as_pending_placeholders(nightly_html: str) -> None:
    """The static HTML keeps honest pending fallbacks until the AI API is fetched."""
    html = nightly_html
    # AMD's order: overview/trend + Test Results row, Cause & Fix PRs, CI Monitor Daily Report,
    # Job Status Matrix, CI Failures by PR Author.
    order = [
        html.index('id="nightly-top"'),
        html.index('id="prCard"'),
        html.index('id="reportCard"'),
        html.index('id="matrix-card"'),
        html.index('id="boardCard"'),
    ]
    assert order == sorted(order), "AMD module order must be top row, Cause & Fix, Daily Report, Matrix, PR Author board"

    assert '<i class="bi bi-git"></i> Cause &amp; Fix PRs' in html
    assert '<i class="bi bi-journal-text"></i> CI Monitor Daily Report' in html
    assert '<i class="bi bi-people"></i> CI Failures by PR Author' in html
    assert "PRs linked to CI failures" in html
    assert "Fixes for CI failures" in html
    assert "CI Monitor report data is not loaded yet" in html
    assert "CI Monitor report data is not loaded yet — pending." in html
    assert "no PR data is fabricated" in html
    assert "no narrative, problems or run analysis are fabricated" in html

    # Empty count slots (no invented PR/cluster numbers).
    for slot in ("prCount", "reportStatus", "boardCausesCount", "boardFixesCount"):
        assert re.search(rf'id="{slot}"></span>', html), f"{slot} should start empty"
    # Pending slots say pending, not a number.
    for slot in ("prUpdated", "reportSnapshot", "boardRange"):
        assert re.search(rf'id="{slot}"[^>]*>pending</', html), f"{slot} should read pending"
    # Report-date selectors are disabled with a pending option; no fake dates/options.
    for select_id in ("prDate", "reportDate"):
        select_tag = re.search(rf'<select\b[^>]*\bid="{select_id}"[^>]*>', html).group(0)
        assert "disabled" in select_tag, select_id
        assert html[html.index(select_tag):html.index(select_tag) + 260].count('<option value="">pending</option>') == 1, select_id
    for select_id in ("prGroup", "prImage"):
        select_tag = re.search(rf'<select\b[^>]*\bid="{select_id}"[^>]*>', html).group(0)
        assert "disabled" in select_tag, select_id
    # Copy-as-image for the PR card is disabled until report data exists (like AMD).
    pr_shot = re.search(r'<button\b[^>]*\bid="prShot"[^>]*>', html).group(0)
    assert "disabled" in pr_shot
    # AMD hides the optional carry-over / bot-comment toggles until a report loads.
    for toggle_id in ("prUnlinked", "prBotComments"):
        toggle = re.search(rf'<button\b[^>]*\bid="{toggle_id}"[^>]*>', html).group(0)
        assert "d-none" in toggle, toggle_id

    # The report card's body also starts with the honest pending fallback, and
    # no PR / issue links or numbers are fabricated there.
    pr_body = re.search(r'id="prBody">([\s\S]*?)</div>', html).group(1)
    report_body = re.search(r'id="reportBody">([\s\S]*?)</div>', html).group(1)
    board_causes = re.search(r'id="boardCauses">([\s\S]*?)</div>', html).group(1)
    for body in (pr_body, report_body, board_causes):
        assert not re.search(r"PR\s*#\d+|issue\s*#\d+|#\d+", body), body
    # AMD's PR legend / state badges are kept (adapted copy: no amd-bot, no AMD-contributor clause).
    for marker in ("pr-badge cause", "pr-badge fix", "pr-badge fix-candidate", "pr-badge bot-comment", "pr-state merged", "pr-state open", "pr-state draft"):
        assert marker in html, f"PR legend missing {marker}"
    assert "amd-bot" not in html.lower()
    assert "(AMD)" not in html
    assert "all comments" not in html.lower()


def test_nightly_page_has_copy_as_image_and_amd_controls_marked_no_capture(nightly_html: str) -> None:
    html = nightly_html
    assert 'id="nightly-shot"' in html
    assert '<i class="bi bi-image"></i>' in html
    assert "Copy as image" in html
    assert 'id="cache-status"' in html
    # AMD tags the copy button, selects and show/hide toggles so screenshots leave them out.
    shot = re.search(r'<button\b[^>]*\bid="nightly-shot"[^>]*>', html).group(0)
    assert "data-no-capture" in shot
    for target_id in ("line-select", "trend-toggle", "prDate", "prGroup", "prImage", "prShot", "prUnlinked", "prBotComments"):
        tag = re.search(rf'<(?:select|button)\b[^>]*\bid="{target_id}"[^>]*>', html).group(0)
        assert "data-no-capture" in tag, f"{target_id} should be data-no-capture"
    assert html.count("data-no-capture") >= 10
    # html2canvas is loaded lazily from the local vendor path by the controller, not from a script tag/CDN.
    assert "html2canvas" not in html
    nightly_js = (WEB_DIR / "static" / "js" / "nightly.js").read_text(encoding="utf-8")
    assert "/static/vendor/html2canvas/html2canvas.min.js" in nightly_js
    assert "copied" not in nightly_js.lower() or "Copied image" in nightly_js
    assert "cdn.jsdelivr" not in nightly_js.lower()


# --- assets and stylesheets --------------------------------------------------


def test_nightly_page_loads_vendored_bootstrap_icons_and_amd_stack(nightly_html: str) -> None:
    html = nightly_html
    assert link_hrefs(html) == [
        "/static/vendor/bootstrap/bootstrap.min.css",
        "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
        "/static/css/amd-style.css",
        "/static/css/app.css",
        "/static/css/nightly-ci.css",
    ]
    sources = script_sources(html)
    assert sources == [
        "/static/vendor/bootstrap/bootstrap.bundle.min.js",
        "/static/js/app.js",
        "/static/vendor/chart.umd.min.js",
        "/static/js/nightly.js",
    ]
    assert '<script type="module" src="/static/js/nightly.js"></script>' in html
    assert all(source.startswith("/static/") for source in sources)
    assert 'href="/static/vendor/bootstrap-icons/fonts/' not in html  # font is resolved from CSS
    assert_local_resources(html)
    assert_no_cdn_hosts(html)
    assert "http://" not in html and "https://" not in html


def test_nightly_page_app_config_uses_default_window(nightly_html: str) -> None:
    config = extract_app_config(nightly_html)
    assert config == {
        "site_title": "SGLang CI · Ascend NPU",
        "base_path": "",
        "default_window_days": 7,
        "window_options": [7, 14],
        "pages": EXPECTED_PAGES,
    }


def test_amd_stylesheet_is_vendored_light_only_and_local() -> None:
    css = AMD_STYLE_CSS.read_text(encoding="utf-8")
    for selector in (
        ".navbar-brand",
        ".card",
        ".card-header",
        ".table-hover tbody tr:hover",
        ".spinner-border",
        ".badge",
        ".table",
        "footer",
    ):
        assert selector in css, f"AMD stylesheet missing {selector}"
    assert "color-scheme: light" in css
    assert "prefers-color-scheme" not in css
    assert ".flatpickr" not in css
    assert "@import" not in css
    assert "http://" not in css and "https://" not in css


def test_nightly_stylesheet_covers_cloned_components_and_responsive_rules() -> None:
    css = NIGHTLY_CSS.read_text(encoding="utf-8")
    for selector in (
        ".status-badge",
        ".status-badge.pass",
        ".status-badge.failed",
        ".status-badge.skipped",
        ".status-badge.cancelled",
        ".status-badge.running",
        ".run-row",
        ".run-row:hover",
        ".run-row.selected",
        ".run-row--invalid",
        ".overview-table",
        ".overview-date",
        ".pass-rate-warn",
        "#selected-run-summary .fs-4",
        ".image-build-tag",
        ".badge--missed",
        ".badge--pending",
        ".chart-container",
        ".chart-placeholder",
        ".results-table",
        ".jobs-scroll",
        ".results-col",
        ".job-row-fail",
        ".job-name__main",
        ".meta-badge--hw",
        ".meta-badge--conditional",
        ".job-files__details",
        ".file-list",
        ".failed-file",
        ".exit-code",
        ".parse-warnings",
        "#matrix-table .matrix-task",
        ".wf-section-header",
        ".matrix-row--persistent",
        ".matrix-cell",
        ".matrix-cell__tests",
        ".cell--pass",
        ".cell--fail",
        ".cell--skip",
        ".cell--missing",
        ".cell--not-scheduled",
        ".cell--conditional",
        ".cell--running",
        ".cell--unknown",
        ".matrix-fail-link",
        ".badge--persistent",
        ".matrix-legend",
        ".matrix-slot-coverage",
        ".warning-alert",
        ".warning-alert .warning-list",
        ".pr-badge",
        ".pr-badge.cause",
        ".pr-badge.fix-candidate",
        ".pr-state",
        ".pr-state.merged",
        ".pr-legend",
        ".report-body",
        ".report-date-badge",
        ".matrix-total-row",
        ".job-name__tests",
        ".job-name__meta .job-files__hint",
        ".job-files__hint",
    ):
        assert selector in css, f"Nightly stylesheet missing {selector}"
    assert re.search(r"@media\s*\(min-width:\s*992px\)", css)
    assert re.search(r"@media\s*\(max-width:\s*575\.98px\)", css)
    assert "prefers-color-scheme" not in css
    assert "@import" not in css
    assert "http://" not in css and "https://" not in css


def test_shell_stylesheet_covers_navbar_banner_and_404() -> None:
    css = APP_CSS.read_text(encoding="utf-8")
    for selector in (
        ".navbar-brand__tag",
        ".navbar-dark .navbar-nav .nav-link.disabled",
        ".static-banner",
        "#page-updated-bar",
        "#timeZoneSelect",
        "#not-found",
    ):
        assert selector in css, f"shell stylesheet missing {selector}"
    assert "color-scheme: light" in css
    assert "prefers-color-scheme" not in css
    assert "@import" not in css
    assert "http://" not in css and "https://" not in css


# --- vendored third-party assets ---------------------------------------------


def test_bootstrap_vendor_is_5_3_0_mit_and_complete() -> None:
    css_bytes = VENDOR_BOOTSTRAP_CSS.read_bytes()
    js_bytes = VENDOR_BOOTSTRAP_JS.read_bytes()
    assert not css_bytes.startswith(b"\xef\xbb\xbf")
    assert not js_bytes.startswith(b"\xef\xbb\xbf")
    css = css_bytes.decode("utf-8")
    js = js_bytes.decode("utf-8")
    assert css.startswith('@charset "UTF-8";')
    assert "Bootstrap  v5.3.0" in css[:300] or "Bootstrap v5.3.0" in css[:300]
    assert len(css_bytes) > 200_000
    for marker in (
        ".navbar-expand-lg",
        ".d-none{display:none!important}",
        ".form-switch",
        ".bg-info-subtle",
        ".text-info-emphasis",
        ".table-hover",
    ):
        assert marker in css, f"Bootstrap CSS missing {marker}"
    assert "sourceMappingURL" not in css
    assert "Bootstrap v5.3.0" in js[:200]
    assert len(js_bytes) > 70_000
    assert "sourceMappingURL" not in js
    license_text = VENDOR_BOOTSTRAP_LICENSE.read_text(encoding="utf-8")
    assert "The MIT License (MIT)" in license_text
    assert "Bootstrap Authors" in license_text


def test_bootstrap_icons_vendor_is_1_11_0_mit_with_local_fonts() -> None:
    css = VENDOR_ICONS_CSS.read_text(encoding="utf-8")
    assert not VENDOR_ICONS_CSS.read_bytes().startswith(b"\xef\xbb\xbf")
    assert "bootstrap-icons" in css
    assert 'url("fonts/bootstrap-icons.woff2' in css
    assert 'url("fonts/bootstrap-icons.woff' in css
    assert 'url("http' not in css, "icon fonts must be local, not a CDN URL"
    assert "sourceMappingURL" not in css
    # The npm 1.11.0 package's CSS header still says v1.10.5; pin the actual
    # 1.11.0 content hash (see vendor/bootstrap-icons/VERSION) so the vendored
    # version is unambiguous.
    import hashlib

    digest = hashlib.sha256(VENDOR_ICONS_CSS.read_bytes()).hexdigest()
    assert digest == "42cc7996b4ad1d9c91f5112a85417c890b7bdd7d3a73c2c62143f3a4e87046b2"
    version = (VENDOR_ICONS_CSS.parent / "VERSION").read_text(encoding="utf-8")
    assert "bootstrap-icons@1.11.0" in version
    assert "v1.10.5" in version
    for icon in (
        ".bi-moon-stars::before",
        ".bi-github::before",
        ".bi-graph-up::before",
        ".bi-table::before",
        ".bi-box-arrow-up-right::before",
        ".bi-exclamation-triangle-fill::before",
        ".bi-globe2::before",
        ".bi-heart-pulse::before",
    ):
        assert icon in css, f"Bootstrap Icons missing {icon}"
    woff2 = VENDOR_ICONS_FONTS / "bootstrap-icons.woff2"
    woff = VENDOR_ICONS_FONTS / "bootstrap-icons.woff"
    assert woff2.is_file() and woff2.stat().st_size > 100_000
    assert woff.is_file() and woff.stat().st_size > 100_000
    license_text = VENDOR_ICONS_LICENSE.read_text(encoding="utf-8")
    assert "The MIT License (MIT)" in license_text
    assert "Bootstrap Authors" in license_text


def test_html2canvas_vendor_is_local_mit_and_versioned() -> None:
    vendor = VENDOR_DIR / "html2canvas"
    js_path = vendor / "html2canvas.min.js"
    js = js_path.read_bytes()
    assert not js.startswith(b"\xef\xbb\xbf")
    assert len(js) > 100_000
    header = js[:300].decode("utf-8")
    assert "html2canvas 1.4.1" in header
    assert "MIT License" in header
    assert "sourceMappingURL" not in js.decode("utf-8")
    license_text = (vendor / "LICENSE").read_text(encoding="utf-8")
    assert "Permission is hereby granted, free of charge" in license_text
    assert "Niklas von Hertzen" in license_text
    version = (vendor / "VERSION").read_text(encoding="utf-8")
    assert "html2canvas@1.4.1" in version
    assert "local" in version.lower()


def test_chart_js_vendor_is_versioned_mit_and_non_empty() -> None:
    chart = VENDOR_CHART.read_bytes()
    license_text = VENDOR_CHART_LICENSE.read_text(encoding="utf-8")
    assert len(chart) > 100_000
    header = chart[:400].decode("utf-8")
    assert "Chart.js v4.6.3" in header
    assert "MIT License" in header
    assert "The MIT License (MIT)" in license_text
    assert "Chart.js Contributors" in license_text
    assert not chart.startswith(b"\xef\xbb\xbf")
    assert not VENDOR_CHART_LICENSE.read_bytes().startswith(b"\xef\xbb\xbf")


# --- base_path, 404, root redirect -------------------------------------------


def test_build_site_honors_base_path_and_default_window(tmp_path: Path) -> None:
    site_dir = tmp_path / "site"
    config_path = write_app_config(
        tmp_path / "app.yml",
        {"base_path": "/sglang-ci", "default_window_days": 14},
    )
    build_site(WEB_DIR, site_dir, config_path)

    page_path = site_dir / "nightly-ci" / "index.html"
    html = page_path.read_text(encoding="utf-8")
    assert link_hrefs(html) == [
        "/sglang-ci/static/vendor/bootstrap/bootstrap.min.css",
        "/sglang-ci/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
        "/sglang-ci/static/css/amd-style.css",
        "/sglang-ci/static/css/app.css",
        "/sglang-ci/static/css/nightly-ci.css",
    ]
    assert '<a class="navbar-brand" href="/sglang-ci/">' in html
    assert 'href="/sglang-ci/nightly-ci/"' in html
    assert 'aria-current="page"' in html
    sources = script_sources(html)
    assert sources == [
        "/sglang-ci/static/vendor/bootstrap/bootstrap.bundle.min.js",
        "/sglang-ci/static/js/app.js",
        "/sglang-ci/static/vendor/chart.umd.min.js",
        "/sglang-ci/static/js/nightly.js",
    ]
    assert all(source.startswith("/sglang-ci/static/") for source in sources)

    config = extract_app_config(html)
    assert config["base_path"] == "/sglang-ci"
    assert config["default_window_days"] == 14
    assert config["window_options"] == [7, 14]

    fourteen = window_button(html, 14)
    seven = window_button(html, 7)
    assert 'aria-pressed="true"' in fourteen and "active" in fourteen
    assert 'aria-pressed="false"' in seven and "active" not in seven

    root = (site_dir / "index.html").read_text(encoding="utf-8")
    assert re.search(
        r'<meta[^>]*http-equiv="refresh"[^>]*content="0; url=/sglang-ci/nightly-ci/"',
        root,
    )
    assert '<link rel="canonical" href="/sglang-ci/nightly-ci/">' in root

    not_found = (site_dir / "404.html").read_text(encoding="utf-8")
    assert 'href="/sglang-ci/nightly-ci/"' in not_found
    assert page_path.is_file()
    assert_local_resources(html)
    assert_no_cdn_hosts(html)


def test_root_index_redirects_to_nightly_ci(built_site: Path) -> None:
    index_path = built_site / "index.html"
    html = index_path.read_text(encoding="utf-8")
    assert "<title>SGLang CI · Ascend NPU</title>" in html
    assert re.search(
        r'<meta[^>]*http-equiv="refresh"[^>]*content="0; url=/nightly-ci/"', html
    )
    assert '<link rel="canonical" href="/nightly-ci/">' in html
    assert 'href="/nightly-ci/"' in html
    assert b"\r\n" not in index_path.read_bytes()
    assert_local_resources(html)
    assert_no_cdn_hosts(html)


def test_404_page_uses_shared_bootstrap_shell(built_site: Path) -> None:
    page_path = built_site / "404.html"
    html = page_path.read_text(encoding="utf-8")
    assert "<title>SGLang CI · Ascend NPU</title>" in html
    assert 'id="not-found"' in html
    assert "Page not found" in html
    assert "The page you requested does not exist in this static snapshot." in html
    assert 'aria-label="Primary"' in html
    assert 'href="/nightly-ci/"' in html
    assert 'aria-current="page"' not in html
    assert "static snapshot" in html.lower()
    assert 'id="updated-at"' in html
    assert 'class="navbar navbar-expand-lg navbar-dark bg-primary"' in html
    assert "/static/vendor/bootstrap/bootstrap.min.css" in link_hrefs(html)
    assert "/static/vendor/bootstrap/bootstrap.bundle.min.js" in script_sources(html)
    assert "/static/js/app.js" in script_sources(html)
    assert "/static/js/nightly.js" not in script_sources(html)
    assert "/static/js/nightly-render.js" not in script_sources(html)
    assert b"\r\n" not in page_path.read_bytes()
    assert_local_resources(html)
    assert_no_cdn_hosts(html)
    assert "http://" not in html and "https://" not in html


# --- builder mechanics -------------------------------------------------------


def test_build_site_preserves_api_payloads_and_replaces_static_tree(
    tmp_path: Path,
) -> None:
    site_dir = tmp_path / "site"
    api_payload = '{"generated_at": "2026-12-23T00:00:00Z"}\n'
    api_file = site_dir / "api" / "nightly-ci" / "status-days-7.json"
    api_file.parent.mkdir(parents=True)
    api_file.write_text(api_payload, encoding="utf-8")
    stale_static = site_dir / "static" / "stale.txt"
    stale_static.parent.mkdir(parents=True)
    stale_static.write_text("stale\n", encoding="utf-8")

    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG_PATH))

    assert api_file.is_file()
    assert api_file.read_text(encoding="utf-8") == api_payload
    assert not stale_static.exists()
    assert (site_dir / "nightly-ci" / "index.html").is_file()


def test_template_environment_is_strict_and_autoescaped() -> None:
    env = build_environment(WEB_DIR)
    assert env.undefined is StrictUndefined
    with pytest.raises(UndefinedError):
        env.from_string("{{ missing_variable }}").render()

    assert env.autoescape("nightly-ci.html") is True
    rendered = env.from_string("{{ value }}").render(value="<b>x</b>")
    assert "&lt;b&gt;x&lt;/b&gt;" in rendered


def test_build_parser_defaults() -> None:
    args = build_parser().parse_args([])
    assert args.web == "web"
    assert args.site == "site"
    assert args.config == "config/app.yml"


def test_main_builds_site_and_prints_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    site_dir = tmp_path / "site"
    result = main(
        [
            "--web",
            str(WEB_DIR),
            "--site",
            str(site_dir),
            "--config",
            str(APP_CONFIG_PATH),
        ]
    )
    captured = capsys.readouterr()
    assert result == 0
    assert (site_dir / "nightly-ci" / "index.html").is_file()
    assert str(site_dir) in captured.out
    assert captured.err == ""


def test_main_reports_errors_and_returns_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    result = main(
        [
            "--web",
            str(WEB_DIR),
            "--site",
            str(tmp_path / "site"),
            "--config",
            str(tmp_path / "missing.yml"),
        ]
    )
    captured = capsys.readouterr()
    assert result == 1
    assert captured.out == ""
    assert captured.err.startswith("error: ")


def test_script_entrypoint_builds_site(tmp_path: Path) -> None:
    site_dir = tmp_path / "site"
    result = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "build_site.py"),
            "--site",
            str(site_dir),
            "--config",
            str(APP_CONFIG_PATH),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert (site_dir / "nightly-ci" / "index.html").is_file()
    assert (site_dir / "static" / "vendor" / "chart.umd.min.js").is_file()
    assert (site_dir / "static" / "vendor" / "bootstrap" / "bootstrap.min.css").is_file()
    assert (
        site_dir / "static" / "vendor" / "bootstrap-icons" / "fonts" / "bootstrap-icons.woff2"
    ).is_file()

def test_main_base_path_override_for_project_pages(tmp_path: Path, capsys) -> None:
    site_dir = tmp_path / "site"
    assert main(
        [
            "--web",
            str(WEB_DIR),
            "--site",
            str(site_dir),
            "--config",
            str(APP_CONFIG_PATH),
            "--base-path",
            "/ascend-sglang-ci-dashboard",
        ]
    ) == 0
    html = (site_dir / "nightly-ci" / "index.html").read_text(encoding="utf-8")
    assert '/ascend-sglang-ci-dashboard/static/js/nightly.js' in html
    assert "/ascend-sglang-ci-dashboard/nightly-ci/" in html
    root = (site_dir / "index.html").read_text(encoding="utf-8")
    assert "url=/ascend-sglang-ci-dashboard/nightly-ci/" in root
    app = extract_app_config(html) if "extract_app_config" in globals() else None
    assert "ascend-sglang-ci-dashboard" in html
    assert "Built site in" in capsys.readouterr().out
