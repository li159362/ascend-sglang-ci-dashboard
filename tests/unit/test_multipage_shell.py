"""Tests for the shared multi-page shell, routes and page assets.

The dashboard mirrors the AMD SGLang CI navbar order from ``config/app.yml``:
Summary (first tab), Coverage, Nightly CI, Day-0, Docker Images and NPU PRs are
enabled and rendered. Benchmarks and Runner Health were removed from the
navbar, so no "Coming soon" spans remain on the real site. The root redirect
honours ``home_page`` (still nightly-ci), and the builder still supports
disabled placeholder pages for custom configs.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from jinja2 import TemplateError

from scripts.build_site import (
    DEFAULT_PAGE_ICON,
    build_site,
    load_app_config,
    validate_app_config,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
APP_CONFIG_PATH = REPO_ROOT / "config" / "app.yml"
STATIC_DIR = WEB_DIR / "static"

REPO_PAGES = [
    ("summary", "Summary", "/summary/", "bi-grid-1x2", True),
    ("coverage", "Coverage", "/coverage/", "bi-bar-chart-steps", True),
    ("nightly-ci", "Nightly CI", "/nightly-ci/", "bi-moon-stars", True),
    ("day0", "Day-0", "/day0/", "bi-rocket-takeoff", True),
    ("docker-images", "Docker Images", "/docker-images/", "bi-box-seam", True),
    ("npu-prs", "NPU PRs", "/npu-prs/", "bi-git", True),
]
NAV_LABELS = [page[1] for page in REPO_PAGES]
NAV_ICONS = [page[3] for page in REPO_PAGES]
ENABLED_PAGE_IDS = [page[0] for page in REPO_PAGES if page[4]]
DISABLED_PAGE_IDS = [page[0] for page in REPO_PAGES if not page[4]]
PLACEHOLDER_PAGES = {
    "summary": {
        "title": "SGLang Ascend NPU CI Summary",
        "icon": "bi-grid-1x2",
        "header": "sum-header",
        "markers": (
            "Needs attention",
            "Copy as image",
            "Open Coverage",
            "Open Nightly CI",
            "Open Day-0",
            "Open NPU PRs",
        ),
    },
    "coverage": {
        "title": "Coverage Overview",
        "icon": "bi-bar-chart-steps",
        "markers": (
            "Coverage data is being built; pending rules: NPU-Excluded, NPU tier mapping",
            "Coverage data is not available yet",
        ),
    },
    "day0": {
        "title": "Day-0 Models",
        "icon": "bi-rocket-takeoff",
        "markers": (
            "Model list, CI pipeline mapping and checkpoint list are not configured yet",
            "Day-0 models are not available yet",
        ),
    },
    "docker-images": {
        "title": "Docker Image Status",
        "icon": "bi-box-seam",
        "header": "docker-header",
        "markers": (
            "Nightly Image Availability",
            "Release Images (NPU)",
            "CANN Versions",
            "Copy as image",
            "Docker Hub",
            "workflow matrix",
        ),
    },
    "npu-prs": {
        "title": "NPU PR Tracker",
        "icon": "bi-git",
        "markers": (
            "NPU PR data is pending collection",
            "repository scope",
            "PR section classification",
            "NPU PR data is not available yet",
        ),
    },
}
SHELL_LINK_PREFIX = (
    "/static/vendor/bootstrap/bootstrap.min.css",
    "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
    "/static/css/amd-style.css",
    "/static/css/app.css",
)
SHELL_SCRIPT_PREFIX = (
    "/static/vendor/bootstrap/bootstrap.bundle.min.js",
    "/static/js/app.js",
)


def make_config(
    pages: list[dict[str, Any]] | None = None, **overrides: Any
) -> dict[str, Any]:
    """Return a raw (unvalidated) app config mapping."""
    raw: dict[str, Any] = {
        "site_title": "SGLang CI · Ascend NPU",
        "base_path": "",
        "default_window_days": 7,
        "pages": pages
        if pages is not None
        else [{"id": "nightly-ci", "label": "Nightly CI", "path": "/nightly-ci/"}],
    }
    raw.update(overrides)
    return raw


def write_config(path: Path, raw: dict[str, Any]) -> Path:
    """Write a raw app config mapping to ``path`` as YAML."""
    path.write_text(
        yaml.safe_dump(raw, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
        newline="\n",
    )
    return path


def page(page_id: str, label: str, path: str, **overrides: Any) -> dict[str, Any]:
    """Return one raw page mapping with optional overrides."""
    raw: dict[str, Any] = {"id": page_id, "label": label, "path": path}
    raw.update(overrides)
    return raw


def extract_app_config(html: str) -> dict[str, Any]:
    """Parse the inline ``window.APP_CONFIG = {...}`` assignment from HTML."""
    marker = "window.APP_CONFIG = "
    assert marker in html, "window.APP_CONFIG assignment missing"
    start = html.index(marker) + len(marker)
    end = html.index(";</script>", start)
    parsed = json.loads(html[start:end])
    assert isinstance(parsed, dict)
    return parsed


def link_hrefs(html: str) -> list[str]:
    """Return the ``href`` values of all stylesheet link tags in order."""
    return re.findall(r'<link\b[^>]*\brel="stylesheet"[^>]*\bhref="([^"]+)"', html)


def script_sources(html: str) -> list[str]:
    """Return the ``src`` values of all script tags in document order."""
    return re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)


def resource_urls(html: str) -> list[str]:
    """Return resource URLs referenced by script/link/img tags."""
    return re.findall(
        r'<(?:script|link|img)\b[^>]*\b(?:src|href)="([^"]+)"', html
    )


def nav_entries(html: str) -> list[dict[str, Any]]:
    """Return the primary navbar entries with label, icon, state and href."""
    block_match = re.search(
        r'<ul class="navbar-nav me-auto">([\s\S]*?)</ul>', html
    )
    assert block_match is not None, "primary nav list missing"
    entries: list[dict[str, Any]] = []
    items = re.findall(
        r'<li class="nav-item">([\s\S]*?)</li>', block_match.group(1)
    )
    for item in items:
        icon_match = re.search(r'<i class="bi (bi-[a-z0-9-]+)"></i>', item)
        assert icon_match is not None, f"nav item has no icon: {item!r}"
        cleaned = re.sub(
            r'<span class="visually-hidden">[\s\S]*?</span>', "", item
        )
        label_match = re.search(r"</i>([\s\S]*?)</(?:a|span)>", cleaned)
        assert label_match is not None, f"unrecognized nav item: {item!r}"
        label = " ".join(label_match.group(1).split())
        anchor = re.search(
            r'<a class="nav-link([^"]*)" href="([^"]+)"([^>]*)>', item
        )
        if anchor is not None:
            assert "aria-disabled" not in item
            entries.append(
                {
                    "label": label,
                    "icon": icon_match.group(1),
                    "enabled": True,
                    "href": anchor.group(2),
                    "active": "active" in anchor.group(1).split(),
                    "aria_current": 'aria-current="page"' in anchor.group(3),
                }
            )
        else:
            assert (
                '<span class="nav-link disabled" aria-disabled="true" title="Coming soon">'
                in item
            ), f"unrecognized nav item: {item!r}"
            entries.append(
                {
                    "label": label,
                    "icon": icon_match.group(1),
                    "enabled": False,
                    "href": None,
                    "active": False,
                    "aria_current": False,
                }
            )
    return entries


@pytest.fixture(scope="module")
def full_site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the site from the repository ``config/app.yml``."""
    site_dir = tmp_path_factory.mktemp("multipage_site")
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG_PATH))
    return site_dir


def read_page(site_dir: Path, page_id: str) -> str:
    """Read a rendered page's HTML."""
    return (site_dir / page_id / "index.html").read_text(encoding="utf-8")


# --- config validation -------------------------------------------------------


def test_validate_app_config_defaults_enabled_true_and_icon() -> None:
    config = validate_app_config(
        {"site_title": "T", "pages": [page("nightly-ci", "Nightly CI", "/nightly-ci/")]}
    )
    assert config == {
        "site_title": "T",
        "base_path": "",
        "default_window_days": 7,
        "home_page": None,
        "pages": [
            {
                "id": "nightly-ci",
                "label": "Nightly CI",
                "path": "/nightly-ci/",
                "icon": DEFAULT_PAGE_ICON,
                "enabled": True,
            }
        ],
    }


def test_validate_app_config_preserves_order_and_normalizes_paths() -> None:
    pages = [
        page("nightly-ci", "Nightly CI", "nightly-ci", icon="bi-moon-stars"),
        page("summary", "Summary", "/summary/", icon="bi-grid-1x2", enabled=False),
        page("coverage", "Coverage", "/coverage", icon="bi-bar-chart-steps"),
    ]
    config = validate_app_config(make_config(pages, home_page="coverage"))
    assert [item["id"] for item in config["pages"]] == [
        "nightly-ci",
        "summary",
        "coverage",
    ]
    assert [item["enabled"] for item in config["pages"]] == [True, False, True]
    assert [item["path"] for item in config["pages"]] == [
        "/nightly-ci/",
        "/summary/",
        "/coverage/",
    ]
    assert config["home_page"] == "coverage"


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (
            make_config(
                [page("nightly-ci", "Nightly CI", "/nightly-ci/", enabled="yes")]
            ),
            "enabled",
        ),
        (
            make_config(
                [page("nightly-ci", "Nightly CI", "/nightly-ci/", enabled=1)]
            ),
            "enabled",
        ),
        (
            make_config(
                [page("nightly-ci", "Nightly CI", "/nightly-ci/", icon=42)]
            ),
            "icon",
        ),
        (
            make_config(
                [page("nightly-ci", "Nightly CI", "/nightly-ci/", icon="moon-stars")]
            ),
            "icon",
        ),
        (
            make_config([page("nightly-ci", "Nightly CI", "/nightly-ci/", icon="")]),
            "icon",
        ),
        (
            make_config(
                [page("nightly-ci", "Nightly CI", "/nightly-ci/", enabled=False)]
            ),
            "enabled page",
        ),
        (make_config(home_page="missing"), "home_page"),
        (make_config(home_page=7), "home_page"),
        (make_config(home_page=""), "home_page"),
        (
            make_config(
                [
                    page("coverage", "Coverage", "/coverage/"),
                    page("summary", "Summary", "/summary/", enabled=False),
                ],
                home_page="summary",
            ),
            "home_page",
        ),
    ],
)
def test_validate_app_config_rejects_invalid_enabled_icon_or_home_page(
    raw: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        validate_app_config(raw)


def test_repo_config_uses_amd_nav_order_and_enabled_pages() -> None:
    config = load_app_config(APP_CONFIG_PATH)
    assert config["home_page"] == "nightly-ci"
    assert config["default_window_days"] == 7
    assert [(item["id"], item["label"], item["path"], item["icon"], item["enabled"]) for item in config["pages"]] == REPO_PAGES


# --- rendering: enabled pages only, redirect, 404 ---------------------------


def test_full_site_renders_enabled_pages_only(full_site: Path) -> None:
    for page_id in ENABLED_PAGE_IDS:
        page_path = full_site / page_id / "index.html"
        assert page_path.is_file(), f"missing rendered page: {page_id}"
        assert page_path.stat().st_size > 0
    for page_id in DISABLED_PAGE_IDS:
        assert not (full_site / page_id).exists(), f"disabled page was rendered: {page_id}"
    assert (full_site / "404.html").is_file()
    assert (full_site / "index.html").is_file()


def test_root_redirect_targets_home_page_nightly_ci(full_site: Path) -> None:
    root = (full_site / "index.html").read_text(encoding="utf-8")
    assert re.search(
        r'<meta[^>]*http-equiv="refresh"[^>]*content="0; url=/nightly-ci/"', root
    )
    assert '<link rel="canonical" href="/nightly-ci/">' in root
    assert 'href="/nightly-ci/"' in root


def test_nav_has_all_enabled_links_disabled_spans_and_icons(full_site: Path) -> None:
    for page_id in ENABLED_PAGE_IDS:
        html = read_page(full_site, page_id)
        entries = nav_entries(html)
        assert [entry["label"] for entry in entries] == NAV_LABELS, page_id
        assert [entry["icon"] for entry in entries] == NAV_ICONS, page_id
        assert [entry["enabled"] for entry in entries] == [
            flag for _, _, _, _, flag in REPO_PAGES
        ], page_id
        active = [entry for entry in entries if entry["active"]]
        assert len(active) == 1, page_id
        assert active[0]["href"] == f"/{page_id}/"
        assert active[0]["aria_current"] is True
        assert all(
            not entry["aria_current"] for entry in entries if not entry["active"]
        )
        assert html.count('aria-current="page"') == 1
        assert (
            len(
                re.findall(
                    r'<span class="nav-link disabled" aria-disabled="true" title="Coming soon">',
                    html,
                )
            )
            == len(DISABLED_PAGE_IDS)
        )
        for entry in entries:
            if entry["enabled"]:
                assert f'href="{entry["href"]}"' in html
            else:
                assert entry["href"] is None
                assert (
                    '<span class="nav-link disabled" aria-disabled="true" title="Coming soon">'
                    f'<i class="bi {entry["icon"]}"></i> {entry["label"]}'
                ) in html


def test_home_page_wins_over_first_enabled_page(tmp_path: Path) -> None:
    raw = make_config(
        [
            page("coverage", "Coverage", "/coverage/", icon="bi-bar-chart-steps"),
            page("nightly-ci", "Nightly CI", "/nightly-ci/", icon="bi-moon-stars"),
            page("day0", "Day-0", "/day0/", icon="bi-rocket-takeoff"),
        ],
        home_page="day0",
    )
    site_dir = tmp_path / "site"
    build_site(WEB_DIR, site_dir, write_config(tmp_path / "app.yml", raw))

    root = (site_dir / "index.html").read_text(encoding="utf-8")
    assert 'content="0; url=/day0/"' in root
    assert '<link rel="canonical" href="/day0/">' in root

    not_found = (site_dir / "404.html").read_text(encoding="utf-8")
    assert 'href="/day0/"' in not_found
    assert "Open Day-0" in not_found
    assert 'aria-current="page"' not in not_found


def test_root_redirect_falls_back_to_first_enabled_page(tmp_path: Path) -> None:
    raw = make_config(
        [
            page("summary", "Summary", "/summary/", icon="bi-grid-1x2", enabled=False),
            page("coverage", "Coverage", "/coverage/", icon="bi-bar-chart-steps"),
            page("nightly-ci", "Nightly CI", "/nightly-ci/", icon="bi-moon-stars"),
        ]
    )
    site_dir = tmp_path / "site"
    build_site(WEB_DIR, site_dir, write_config(tmp_path / "app.yml", raw))

    root = (site_dir / "index.html").read_text(encoding="utf-8")
    assert 'content="0; url=/coverage/"' in root
    assert "Summary" not in root
    not_found = (site_dir / "404.html").read_text(encoding="utf-8")
    assert 'href="/coverage/"' in not_found
    assert "Open Coverage" in not_found


def test_nav_is_config_driven_not_hardcoded(tmp_path: Path) -> None:
    raw = make_config(
        [page("coverage", "Coverage", "/coverage/", icon="bi-bar-chart-steps")]
    )
    site_dir = tmp_path / "site"
    build_site(WEB_DIR, site_dir, write_config(tmp_path / "app.yml", raw))

    html = read_page(site_dir, "coverage")
    entries = nav_entries(html)
    assert entries == [
        {
            "label": "Coverage",
            "icon": "bi-bar-chart-steps",
            "enabled": True,
            "href": "/coverage/",
            "active": True,
            "aria_current": True,
        }
    ]
    assert "nav-link disabled" not in html
    # Page-specific nav links are gone; only the GitHub dropdown keeps its own
    # "Release Docker Images (NPU)" item, so "Docker Images" is checked via the
    # nav entries above rather than by a substring ban.
    for hardcoded in (
        "Summary",
        "Benchmarks",
        "Nightly CI",
        "Day-0",
        "Runner Health",
        "NPU PRs",
    ):
        assert hardcoded not in html
    assert not (site_dir / "nightly-ci").exists()


def test_disabled_page_does_not_require_a_template(tmp_path: Path) -> None:
    raw = make_config(
        [
            page("nightly-ci", "Nightly CI", "/nightly-ci/", icon="bi-moon-stars"),
            page("summary", "Summary", "/summary/", icon="bi-grid-1x2", enabled=False),
        ]
    )
    site_dir = tmp_path / "site"
    build_site(WEB_DIR, site_dir, write_config(tmp_path / "app.yml", raw))
    assert (site_dir / "nightly-ci" / "index.html").is_file()
    assert not (site_dir / "summary").exists()
    html = read_page(site_dir, "nightly-ci")
    assert "Summary" in html
    assert (
        '<span class="nav-link disabled" aria-disabled="true" title="Coming soon">'
        in html
    )


def test_enabled_page_requires_a_template(tmp_path: Path) -> None:
    raw = make_config(
        [page("dashboard", "Dashboard", "/dashboard/", icon="bi-grid-1x2")]
    )
    with pytest.raises(TemplateError, match="dashboard.html"):
        build_site(WEB_DIR, tmp_path / "site", write_config(tmp_path / "app.yml", raw))


# --- placeholder pages ------------------------------------------------------


@pytest.mark.parametrize("page_id", sorted(PLACEHOLDER_PAGES))
def test_enabled_page_has_amd_header_and_local_hooks(
    full_site: Path, page_id: str
) -> None:
    spec = PLACEHOLDER_PAGES[page_id]
    html = read_page(full_site, page_id)

    assert f'<body data-page="{page_id}">' in html
    assert spec["title"] in html
    assert spec["icon"] in html
    assert f'id="{spec.get("header", f"{page_id}-header")}"' in html
    assert "http://" not in html and "https://" not in html
    assert "cdn" not in html.lower()

    # Local assets: shared shell + this page's CSS/JS (Chart.js optional).
    links = link_hrefs(html)
    for expected in (*SHELL_LINK_PREFIX, f"/static/css/{page_id}.css"):
        assert expected in links, f"{page_id} missing stylesheet {expected}"
    scripts = script_sources(html)
    for expected in (*SHELL_SCRIPT_PREFIX, f"/static/js/{page_id}.js"):
        assert expected in scripts, f"{page_id} missing script {expected}"
    assert (
        f'<script type="module" src="/static/js/{page_id}.js"></script>' in html
    )
    assert "/static/js/nightly.js" not in html
    for url in resource_urls(html):
        assert url.startswith("/static/"), url


@pytest.mark.parametrize("page_id", sorted(PLACEHOLDER_PAGES))
def test_enabled_page_assets_are_local_and_copied(
    full_site: Path, page_id: str
) -> None:
    js_path = STATIC_DIR / "js" / f"{page_id}.js"
    css_path = STATIC_DIR / "css" / f"{page_id}.css"
    assert js_path.is_file() and css_path.is_file()
    js = js_path.read_text(encoding="utf-8")
    css = css_path.read_text(encoding="utf-8")
    assert js_path.stat().st_size > 0 and css_path.stat().st_size > 0
    assert "@import" not in css
    assert "http://" not in css and "https://" not in css
    built_js = full_site / "static" / "js" / f"{page_id}.js"
    built_css = full_site / "static" / "css" / f"{page_id}.css"
    assert built_js.read_bytes() == js_path.read_bytes()
    assert built_css.read_bytes() == css_path.read_bytes()


def test_shell_nav_links_the_six_pages_and_drops_removed_tabs(full_site: Path) -> None:
    html = read_page(full_site, "coverage")
    for href in (
        "/summary/",
        "/coverage/",
        "/nightly-ci/",
        "/day0/",
        "/docker-images/",
        "/npu-prs/",
    ):
        assert f'href="{href}"' in html, f"missing nav link {href}"
    # Removed tabs are gone from the navbar (and no Coming-soon span replaces them).
    for removed in ("/benchmarks/", "/runner-health/"):
        assert f'href="{removed}"' not in html, f"removed nav link still present: {removed}"
    assert "Coming soon" not in html


# --- base_path and shared shell ---------------------------------------------


def test_base_path_prefixes_nav_home_links_and_page_assets(tmp_path: Path) -> None:
    raw = make_config(
        [
            page("summary", "Summary", "/summary/", icon="bi-grid-1x2", enabled=False),
            page("coverage", "Coverage", "/coverage/", icon="bi-bar-chart-steps"),
            page("nightly-ci", "Nightly CI", "/nightly-ci/", icon="bi-moon-stars"),
        ],
        base_path="/sglang-ci",
        home_page="coverage",
    )
    site_dir = tmp_path / "site"
    build_site(WEB_DIR, site_dir, write_config(tmp_path / "app.yml", raw))

    html = read_page(site_dir, "coverage")
    entries = nav_entries(html)
    assert [entry["href"] for entry in entries] == [
        None,
        "/sglang-ci/coverage/",
        "/sglang-ci/nightly-ci/",
    ]
    active = [entry for entry in entries if entry["active"]]
    assert len(active) == 1
    assert active[0]["href"] == "/sglang-ci/coverage/"
    assert link_hrefs(html) == [
        *[f"/sglang-ci{path}" for path in SHELL_LINK_PREFIX],
        "/sglang-ci/static/css/coverage.css",
    ]
    assert script_sources(html) == [
        *[f"/sglang-ci{path}" for path in SHELL_SCRIPT_PREFIX],
        "/sglang-ci/static/js/coverage.js",
    ]
    config = extract_app_config(html)
    assert config["base_path"] == "/sglang-ci"
    assert [item["id"] for item in config["pages"]] == [
        "summary",
        "coverage",
        "nightly-ci",
    ]

    root = (site_dir / "index.html").read_text(encoding="utf-8")
    assert 'content="0; url=/sglang-ci/coverage/"' in root
    not_found = (site_dir / "404.html").read_text(encoding="utf-8")
    assert 'href="/sglang-ci/coverage/"' in not_found


def test_404_page_uses_shared_shell_and_home_page_without_active_nav(
    full_site: Path,
) -> None:
    html = (full_site / "404.html").read_text(encoding="utf-8")
    assert "<title>SGLang CI · Ascend NPU</title>" in html
    assert 'id="not-found"' in html
    assert "Page not found" in html
    assert 'aria-label="Primary"' in html
    assert 'aria-current="page"' not in html
    entries = nav_entries(html)
    assert [entry["label"] for entry in entries] == NAV_LABELS
    assert all(not entry["active"] for entry in entries)
    assert 'href="/nightly-ci/"' in html
    assert "Open Nightly CI" in html
    assert "/static/js/nightly.js" not in script_sources(html)
    assert "http://" not in html and "https://" not in html


def test_shared_shell_provides_banner_updated_bar_github_dropdown_and_footer(
    full_site: Path,
) -> None:
    for page_id in ENABLED_PAGE_IDS:
        html = read_page(full_site, page_id)
        assert '<nav class="navbar navbar-expand-lg navbar-dark bg-primary" aria-label="Primary">' in html
        assert '<i class="bi bi-graph-up"></i> SGLang Dashboard' in html
        assert '<span class="navbar-brand__tag">NPU</span>' in html
        assert "static-banner" in html
        assert "Data auto-updates every 20 minutes." in html
        assert "static snapshot" in html.lower()
        assert 'id="page-updated-bar"' in html
        assert "Last Updated:" in html
        assert 'id="page-updated-stamp"' in html
        assert 'id="page-last-updated"' in html
        assert '<time id="updated-at" data-updated-at>' in html
        assert 'id="timeZoneSelect"' in html
        assert 'onchange="setDisplayTimeZone(this.value)"' in html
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
        assert 'id="githubDropdown"' in html
        assert 'id="github-status-dot"' in html
        assert 'id="github-status-link"' in html
        assert 'id="github-status-text">checking...</span>' in html
        for key in ("nightly", "pr_test", "image", "repo", "status"):
            assert f'data-github-key="{key}"' in html
        assert '<footer class="bg-light text-center text-muted py-3 mt-5">' in html
        assert 'id="visitor-count">—</span> visitors' in html
        assert 'href="/"' in html  # brand links to the site root


# --- AMD shell parity: timezone helpers, GitHub status, footer ---------------


def test_app_js_exposes_amd_timezone_and_github_status_shell_helpers() -> None:
    js = (STATIC_DIR / "js" / "app.js").read_text(encoding="utf-8")
    for marker in (
        'TIME_ZONE_KEY = "display_time_zone"',
        "timeZoneSelect",
        "getDisplayTimeZone",
        "displayTimeZoneId",
        "onTimeZoneChange",
        "setDisplayTimeZone",
        "zoneOptions",
        "formatTimestamp",
        "formatShortTime",
        "formatDate",
        "formatIsoDate",
        "zonedClock",
        "localizeSchedule",
        "localizeClocks",
        "setPageLastUpdated",
        "setUpdatedAt",
        "setGithubLinks",
        "github-status-dot",
        "github-status-text",
        "https://www.githubstatus.com/api/v2/status.json",
        "Local time (",
        "window.AppShell",
    ):
        assert marker in js, f"app.js shell helper missing {marker!r}"

    # AMD-compatible globals must be defined for page controllers.
    for global_name in (
        "getDisplayTimeZone",
        "displayTimeZoneId",
        "onTimeZoneChange",
        "setDisplayTimeZone",
        "zoneOptions",
        "formatTimestamp",
        "formatShortTime",
        "formatDate",
        "formatIsoDate",
        "setPageLastUpdated",
    ):
        assert f"window.{global_name} = " in js, f"missing window.{global_name}"

    # Local-only assets: the shell must not pull in a CDN script/stylesheet.
    lowered = js.lower()
    for remote in ("cdn.jsdelivr", "unpkg", "cdnjs", "googleapis"):
        assert remote not in lowered, f"unexpected CDN reference in app.js: {remote}"


def test_app_js_prefills_npu_workflow_github_links_and_never_nvidia() -> None:
    js = (STATIC_DIR / "js" / "app.js").read_text(encoding="utf-8")
    for url in (
        "https://github.com/sgl-project/sglang/actions/workflows/nightly-test-npu.yml",
        "https://github.com/sgl-project/sglang/actions/workflows/nightly-pr-test-npu.yml",
        "https://github.com/sgl-project/sglang/actions/workflows/release-docker-npu-nightly.yml",
        "https://github.com/sgl-project/sglang",
        "https://www.githubstatus.com/",
    ):
        assert url in js, f"app.js default GitHub link missing: {url}"
    # The dropdown is complete on every page; only NPU workflows are linked.
    assert "nightly-test-nvidia" not in js.lower()
    assert "nvidia" not in js.lower()


def test_footer_visitor_slot_is_an_empty_placeholder_without_api_calls() -> None:
    js = (STATIC_DIR / "js" / "app.js").read_text(encoding="utf-8")
    # AMD fills the footer visitor count from /api/visitor-count; the NPU site
    # has no such endpoint, so the slot stays an em-dash placeholder and the
    # shell does not issue a request that would 404.
    assert "visitor-count" not in js
    assert "/api/visitor" not in js