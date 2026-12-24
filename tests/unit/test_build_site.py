"""Tests for the static site shell and build script (Task 13)."""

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
VENDOR_CHART = WEB_DIR / "static" / "vendor" / "chart.umd.min.js"
VENDOR_LICENSE = WEB_DIR / "static" / "vendor" / "Chart.js.LICENSE.md"

EXPECTED_RENDERED_FILES = (
    "nightly-ci/index.html",
    "index.html",
    "404.html",
)
EXPECTED_STATIC_FILES = (
    "css/app.css",
    "js/app.js",
    "js/nightly.js",
    "vendor/chart.umd.min.js",
    "vendor/Chart.js.LICENSE.md",
)
REQUIRED_NIGHTLY_IDS = (
    "window-switch",
    "line-cards",
    "daily-table",
    "trend-chart",
    "trend-placeholder",
    "test-results",
    "line-select",
    "run-select",
    "hardware-filter",
    "only-failed",
    "run-jobs",
    "matrix-table",
    "explanation",
    "page-state",
    "warnings",
    "updated-at",
    "window-range",
    "explanation-lines",
    "run-summary",
    "overview-kpis",
    "header-actions",
    "run-actions",
)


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


@pytest.fixture(scope="module")
def built_site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    site_dir = tmp_path_factory.mktemp("built_site")
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG_PATH))
    return site_dir


def test_repo_app_config_declares_site_shell() -> None:
    raw = yaml.safe_load(APP_CONFIG_PATH.read_text(encoding="utf-8"))
    config = load_app_config(APP_CONFIG_PATH)
    expected = {
        "site_title": "SGLang CI · Ascend NPU",
        "base_path": "",
        "default_window_days": 7,
        "pages": [{"id": "nightly-ci", "label": "Nightly CI", "path": "/nightly-ci/"}],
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

    source_static = WEB_DIR / "static"
    built_static = built_site / "static"
    source_files = {
        p.relative_to(source_static) for p in source_static.rglob("*") if p.is_file()
    }
    built_files = {
        p.relative_to(built_static) for p in built_static.rglob("*") if p.is_file()
    }
    assert built_files == source_files
    for relative in source_files:
        assert (built_static / relative).read_bytes() == (
            source_static / relative
        ).read_bytes(), f"static file differs after copy: {relative}"


def test_nightly_page_is_strict_local_shell_with_js_hooks(built_site: Path) -> None:
    page_path = built_site / "nightly-ci" / "index.html"
    html = page_path.read_text(encoding="utf-8")

    assert "<title>SGLang CI · Ascend NPU</title>" in html
    assert '<html lang="en">' in html
    assert 'aria-label="Primary"' in html
    assert "Nightly CI</a>" in html
    assert 'aria-current="page"' in html
    assert "Static snapshot" in html
    assert "Updated" in html
    assert "Asia/Shanghai" in html

    for element_id in REQUIRED_NIGHTLY_IDS:
        assert f'id="{element_id}"' in html, f"missing id={element_id}"

    sources = script_sources(html)
    for expected in (
        "/static/js/app.js",
        "/static/vendor/chart.umd.min.js",
        "/static/js/nightly.js",
    ):
        assert expected in sources
    assert sources.index("/static/vendor/chart.umd.min.js") < sources.index(
        "/static/js/nightly.js"
    )
    assert all(source.startswith("/static/") for source in sources)

    assert_local_resources(html)
    assert_no_cdn_hosts(html)
    assert b"\r\n" not in page_path.read_bytes()


def test_nightly_page_uses_compact_amd_style_layout(built_site: Path) -> None:
    html = (built_site / "nightly-ci" / "index.html").read_text(encoding="utf-8")

    # AMD-like top bar and page header.
    assert "SGLang Dashboard" in html
    assert 'class="brand__tag">NPU</span>' in html
    assert "Nightly CI Health" in html
    assert "Upstream nightly test pass/fail tracking" in html
    for tab in ("Coverage", "Nightly CI", "Day-0", "NPU PRs"):
        assert tab in html
    assert html.count('aria-disabled="true"') >= 3
    assert 'aria-current="page"' in html

    # Two-column AMD dashboard: left overview + trend, right test results.
    assert 'class="col-lg-7"' in html
    assert 'class="col-lg-5"' in html
    assert 'id="overview-card"' in html
    assert 'id="trend-card"' in html
    assert 'id="test-results"' in html
    assert 'id="run-summary"' in html
    assert 'id="header-actions"' in html
    assert 'id="overview-actions"' in html
    assert 'id="run-actions"' in html
    assert 'id="overview-kpis"' in html

    # Static-snapshot bar carries the update stamp and timezone.
    snapshot = re.search(r'<div class="snapshot-bar"[^>]*>(.*?)</div>', html, re.DOTALL)
    assert snapshot is not None
    assert "Static snapshot" in snapshot.group(1)
    assert "Last Updated" in snapshot.group(1)
    assert 'id="updated-at"' in snapshot.group(1)
    assert "Asia/Shanghai" in snapshot.group(1)

    # Explanation is a collapsed <details> inside the required section hook.
    explanation = re.search(
        r'<section[^>]*\bid="explanation".*?</section>', html, re.DOTALL
    )
    assert explanation is not None
    explanation_html = explanation.group(0)
    assert '<details class="explanation-details">' in explanation_html
    assert '<details class="explanation-details" open' not in explanation_html
    assert "How to read this page" in explanation_html
    assert 'id="explanation-lines"' in explanation_html
    assert "slot_coverage" in explanation_html

    # Warnings are JS-rendered into one strip hook; no static warning banners.
    assert 'id="warnings"' in html
    assert 'id="page-state"' in html
    assert "banner--warning" not in html
    assert "http://" not in html
    assert "https://" not in html


def test_stylesheet_covers_amd_layout_components(built_site: Path) -> None:
    css = (built_site / "static" / "css" / "app.css").read_text(encoding="utf-8")
    for selector in (
        ".line-chip",
        ".line-chip--good",
        ".line-chip--bad",
        ".line-chip--missed",
        ".kpi-grid",
        ".kpi--bad",
        ".warning-strip",
        ".dashboard-row",
        ".col-lg-7",
        ".col-lg-5",
        ".daily-overview-table",
        ".run-chip--good",
        ".run-chip--bad",
        ".explanation-details",
        ".btn-outline-primary",
        ".card-header",
    ):
        assert selector in css, f"stylesheet missing AMD component selector: {selector}"
    assert "color-scheme: light" in css
    assert "prefers-color-scheme" not in css
    assert "@import" not in css
    assert "http://" not in css
    assert "https://" not in css


def test_nightly_page_window_switch_uses_default_window(built_site: Path) -> None:
    html = (built_site / "nightly-ci" / "index.html").read_text(encoding="utf-8")
    seven = window_button(html, 7)
    fourteen = window_button(html, 14)
    assert 'aria-pressed="true"' in seven
    assert "is-active" in seven
    assert 'aria-pressed="false"' in fourteen
    assert "is-active" not in fourteen
    assert ">7d</button>" in html
    assert ">14d</button>" in html


def test_nightly_page_explanation_covers_reporting_rules(built_site: Path) -> None:
    html = (built_site / "nightly-ci" / "index.html").read_text(encoding="utf-8")
    match = re.search(
        r'<section[^>]*\bid="explanation".*?</section>', html, re.DOTALL
    )
    assert match is not None, "explanation section missing"
    explanation = match.group(0)
    for heading in (
        "Lines",
        "Event filter",
        "Slots and grace",
        "Windows",
        "Timezone",
        "Pass rate",
        "Build line",
        "Logs and missing data",
    ):
        assert heading in explanation, f"missing explanation heading: {heading}"
    for term in (
        "event=schedule",
        "not_scheduled",
        "missed",
        "Asia/Shanghai",
        "passed / (passed + failed)",
        "npu_image",
        "build and merge",
        "Test Summary",
        "TIMINGS",
        "never counted as 0",
        "static snapshot",
        "4-hour grace",
        "slot_coverage",
        "Conditional jobs are marked",
        "missed line slot still shows",
        "Persistent failure",
        "Excluded jobs",
        "log fetched; no Test Summary/TIMINGS",
    ):
        assert term in explanation, f"missing explanation term: {term}"


def test_app_config_inline_contains_base_path_and_default_window(
    built_site: Path,
) -> None:
    html = (built_site / "nightly-ci" / "index.html").read_text(encoding="utf-8")
    assert "window.APP_CONFIG = {" in html
    config = extract_app_config(html)
    assert config["base_path"] == ""
    assert config["default_window_days"] == 7
    assert config["window_options"] == [7, 14]
    assert config["site_title"] == "SGLang CI · Ascend NPU"
    assert config["pages"] == [
        {"id": "nightly-ci", "label": "Nightly CI", "path": "/nightly-ci/"}
    ]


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


def test_404_page_uses_shared_shell(built_site: Path) -> None:
    page_path = built_site / "404.html"
    html = page_path.read_text(encoding="utf-8")
    assert "<title>SGLang CI · Ascend NPU</title>" in html
    assert "Page not found" in html
    assert 'aria-label="Primary"' in html
    assert 'href="/nightly-ci/"' in html
    assert 'aria-current="page"' not in html
    assert "Static snapshot" in html
    assert 'id="updated-at"' in html
    assert "/static/js/app.js" in script_sources(html)
    assert "/static/js/nightly.js" not in script_sources(html)
    assert b"\r\n" not in page_path.read_bytes()
    assert_local_resources(html)
    assert_no_cdn_hosts(html)


def test_build_site_honors_base_path_and_default_window(tmp_path: Path) -> None:
    site_dir = tmp_path / "site"
    config_path = write_app_config(
        tmp_path / "app.yml",
        {"base_path": "/sglang-ci", "default_window_days": 14},
    )
    build_site(WEB_DIR, site_dir, config_path)

    page_path = site_dir / "nightly-ci" / "index.html"
    html = page_path.read_text(encoding="utf-8")
    assert 'href="/sglang-ci/static/css/app.css"' in html
    assert 'class="brand"' in html
    assert 'href="/sglang-ci/"' in html
    assert 'href="/sglang-ci/nightly-ci/"' in html
    assert 'aria-current="page"' in html

    sources = script_sources(html)
    for expected in (
        "/sglang-ci/static/js/app.js",
        "/sglang-ci/static/vendor/chart.umd.min.js",
        "/sglang-ci/static/js/nightly.js",
    ):
        assert expected in sources
    assert all(source.startswith("/sglang-ci/static/") for source in sources)

    config = extract_app_config(html)
    assert config["base_path"] == "/sglang-ci"
    assert config["default_window_days"] == 14
    assert config["window_options"] == [7, 14]

    fourteen = window_button(html, 14)
    seven = window_button(html, 7)
    assert 'aria-pressed="true"' in fourteen
    assert "is-active" in fourteen
    assert 'aria-pressed="false"' in seven
    assert "is-active" not in seven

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


def test_stylesheet_covers_shell_components(built_site: Path) -> None:
    css = (built_site / "static" / "css" / "app.css").read_text(encoding="utf-8")
    for selector in (
        ".site-header",
        ".site-nav",
        ".site-footer",
        ".snapshot-bar",
        ".page-head",
        ".window-switch",
        ".panel",
        ".line-cards",
        ".line-card",
        ".toolbar",
        ".control",
        ".chart-frame",
        ".table-scroll",
        ".data-table",
        ".matrix-table",
        ".matrix-cell",
        ".badge",
        ".badge--good",
        ".badge--warn",
        ".badge--bad",
        ".badge--running",
        ".badge--unknown",
        ".badge--not-scheduled",
        ".badge--missed",
        ".badge--conditional",
        ".badge--build",
        ".cell--pass",
        ".cell--fail",
        ".cell--skip",
        ".cell--missing",
        ".cell--not-scheduled",
        ".cell--conditional",
        ".cell--running",
        ".empty-state",
        ".error-state",
        ".state--loading",
        ".state--empty",
        ".state--error",
        ".banner--warning",
        ".banner--error",
        ".not-found",
    ):
        assert selector in css, f"stylesheet missing selector: {selector}"
    assert re.search(r"@media\s*\(max-width:\s*\d+px\)", css)
    assert "@import" not in css
    assert "http://" not in css
    assert "https://" not in css


def test_chart_js_vendor_is_versioned_mit_and_non_empty() -> None:
    chart = VENDOR_CHART.read_bytes()
    license_text = VENDOR_LICENSE.read_text(encoding="utf-8")
    assert len(chart) > 100_000
    header = chart[:400].decode("utf-8")
    assert "Chart.js v4.6.3" in header
    assert "MIT License" in header
    assert "The MIT License (MIT)" in license_text
    assert "Chart.js Contributors" in license_text
    assert not chart.startswith(b"\xef\xbb\xbf")
    assert not VENDOR_LICENSE.read_bytes().startswith(b"\xef\xbb\xbf")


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
