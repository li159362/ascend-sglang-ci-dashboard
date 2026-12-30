"""End-to-end smoke tests for the shared AMD-style shell.

Builds the site from ``config/app.yml``, serves it on an ephemeral loopback
port, and checks the shell on every enabled route: banner copy, Last Updated +
timezone selector, GitHub dropdown status hooks, footer visitor placeholder,
nav active/disabled states, the locally served app.js helpers, and the project
Pages ``base_path`` prefix. Only loopback traffic is used; no external network
access happens here.
"""

from __future__ import annotations

import functools
import http.server
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from scripts.build_site import build_site, load_app_config

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
APP_CONFIG_PATH = REPO_ROOT / "config" / "app.yml"
ENABLED_PAGES = ("summary", "coverage", "nightly-ci", "day0", "docker-images", "npu-prs")
BANNER_TEXT = (
    "This is a static snapshot. Data auto-updates every 20 minutes. "
    "Please reach out to the CI dashboard owner for any question."
)
PROJECT_PAGES_PREFIX = "/ascend-sglang-ci-dashboard"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        pass


def _serve(directory: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = functools.partial(QuietHandler, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


@pytest.fixture(scope="module")
def served_shell(tmp_path_factory: pytest.TempPathFactory):
    site_dir = tmp_path_factory.mktemp("shell_e2e") / "site"
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG_PATH))
    server, base_url = _serve(site_dir)
    try:
        yield {"site_dir": site_dir, "base_url": base_url}
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def served_shell_base_path(tmp_path_factory: pytest.TempPathFactory):
    outer = tmp_path_factory.mktemp("shell_e2e_basepath")
    site_dir = outer / PROJECT_PAGES_PREFIX.lstrip("/")
    config = load_app_config(APP_CONFIG_PATH)
    config["base_path"] = PROJECT_PAGES_PREFIX
    build_site(WEB_DIR, site_dir, config)
    server, base_url = _serve(outer)
    try:
        yield {"site_dir": site_dir, "base_url": base_url}
    finally:
        server.shutdown()
        server.server_close()


def http_get(url: str) -> tuple[int, dict[str, str], bytes]:
    """GET ``url`` and return (status, lower-case headers, body)."""
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return (
                response.status,
                {key.lower(): value for key, value in response.headers.items()},
                response.read(),
            )
    except urllib.error.HTTPError as error:
        return (
            error.code,
            {key.lower(): value for key, value in error.headers.items()},
            error.read(),
        )


def test_served_shell_matches_amd_banner_timezone_github_and_footer(
    served_shell: dict[str, Any],
) -> None:
    base_url = served_shell["base_url"]
    for page_id in ENABLED_PAGES:
        status, headers, body = http_get(f"{base_url}/{page_id}/")
        assert status == 200, f"/{page_id}/ did not return 200"
        assert "text/html" in headers.get("content-type", "")
        assert not body.startswith(b"\xef\xbb\xbf")
        html = body.decode("utf-8")

        assert f'<body data-page="{page_id}">' in html

        # AMD static-snapshot banner copy/cadence (20-minute auto-updates).
        banner = re.search(r'<div class="static-banner"[^>]*>([\s\S]*?)</div>', html)
        assert banner is not None
        banner_text = " ".join(re.sub(r"<[^>]+>", " ", banner.group(1)).split())
        assert banner_text == BANNER_TEXT

        # Last Updated stamp + AMD timezone selector.
        assert 'id="page-updated-bar"' in html
        assert "Last Updated:" in html
        assert 'id="page-updated-stamp"' in html
        assert 'id="page-last-updated"' in html
        assert '<time id="updated-at" data-updated-at>' in html
        assert 'id="timeZoneSelect"' in html
        assert 'onchange="setDisplayTimeZone(this.value)"' in html
        assert 'aria-label="Time zone"' in html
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

        # GitHub dropdown: workflow links + repo + live status hooks/dot.
        assert 'id="githubDropdown"' in html
        assert 'id="github-status-dot"' in html
        assert 'id="github-status-link"' in html
        assert 'id="github-status-text">checking...</span>' in html
        for key in ("nightly", "pr_test", "image", "repo", "status"):
            assert f'data-github-key="{key}"' in html, f"missing GitHub link {key}"

        # Footer mirrors AMD (GitHub Status + visitors slot); the visitor
        # counter is pending, so the slot renders an empty placeholder.
        footer = re.search(r"<footer\b[\s\S]*?</footer>", html)
        assert footer is not None
        footer_html = footer.group(0)
        assert 'data-github-key="status"' in footer_html
        assert 'id="visitor-count">—</span> visitors' in footer_html
        assert 'data-github-key="repo"' not in footer_html

        # No external URLs or CDN assets in static HTML; JS fills the links.
        assert "http://" not in html and "https://" not in html
        assert "cdn" not in html.lower()


def test_served_app_js_exposes_amd_shell_helpers(
    served_shell: dict[str, Any],
) -> None:
    base_url = served_shell["base_url"]
    status, headers, js = http_get(f"{base_url}/static/js/app.js")
    assert status == 200
    assert "javascript" in headers.get("content-type", "")
    source = js.decode("utf-8")
    for marker in (
        "display_time_zone",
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
        "setPageLastUpdated",
        "setUpdatedAt",
        "setGithubLinks",
        "github-status-dot",
        "github-status-text",
        "https://www.githubstatus.com/api/v2/status.json",
        "nightly-test-npu.yml",
        "nightly-pr-test-npu.yml",
        "release-docker-npu-nightly.yml",
    ):
        assert marker in source, f"app.js missing shell helper: {marker}"
    lowered = source.lower()
    for remote in ("cdn.jsdelivr", "unpkg", "cdnjs", "googleapis"):
        assert remote not in lowered, f"unexpected CDN reference in app.js: {remote}"
    assert "nvidia" not in lowered
    assert "visitor-count" not in lowered  # no dead visitor API request

    status, headers, css = http_get(f"{base_url}/static/css/app.css")
    assert status == 200
    assert "text/css" in headers.get("content-type", "")
    assert b"#timeZoneSelect" in css
    assert b"width: auto" in css
    assert b".navbar-brand__tag" in css


def test_served_shell_nav_states_and_root_redirect(
    served_shell: dict[str, Any],
) -> None:
    base_url = served_shell["base_url"]
    status, _, root = http_get(f"{base_url}/")
    assert status == 200
    assert 'content="0; url=/nightly-ci/"' in root.decode("utf-8")

    for page_id in ENABLED_PAGES:
        status, _, body = http_get(f"{base_url}/{page_id}/")
        assert status == 200
        html = body.decode("utf-8")
        assert (
            f'<a class="nav-link active" href="/{page_id}/" aria-current="page">'
            in html
        )
        assert html.count('aria-current="page"') == 1
        # The six-page navbar has no disabled "Coming soon" tabs and none of
        # the removed Benchmarks / Runner Health entries; Docker Images is back.
        assert 'title="Coming soon"' not in html
        for label in ("Summary", "Coverage", "Nightly CI", "Day-0", "Docker Images", "NPU PRs"):
            assert label in html
        for removed in ("href=\"/benchmarks/\"", "href=\"/runner-health/\""):
            assert removed not in html


def test_served_shell_supports_project_pages_base_path(
    served_shell_base_path: dict[str, Any],
) -> None:
    base_url = served_shell_base_path["base_url"]
    prefix = PROJECT_PAGES_PREFIX

    status, _, root = http_get(f"{base_url}{prefix}/")
    assert status == 200
    assert f'content="0; url={prefix}/nightly-ci/"' in root.decode("utf-8")

    status, _, body = http_get(f"{base_url}{prefix}/coverage/")
    assert status == 200
    html = body.decode("utf-8")
    assert (
        f'<a class="nav-link active" href="{prefix}/coverage/" aria-current="page">'
        in html
    )
    for href in (
        f"{prefix}/summary/",
        f"{prefix}/coverage/",
        f"{prefix}/nightly-ci/",
        f"{prefix}/day0/",
        f"{prefix}/docker-images/",
        f"{prefix}/npu-prs/",
        f"{prefix}/static/css/app.css",
        f"{prefix}/static/js/app.js",
    ):
        assert f'href="{href}"' in html or f'src="{href}"' in html, href
    assert 'id="timeZoneSelect"' in html
    assert 'id="visitor-count">—</span> visitors' in html
    assert "http://" not in html and "https://" not in html

    status, headers, js = http_get(f"{base_url}{prefix}/static/js/app.js")
    assert status == 200
    assert "javascript" in headers.get("content-type", "")
    assert b"display_time_zone" in js
    assert b"githubstatus.com/api/v2/status.json" in js