"""End-to-end loopback test for the Day-0 page and published status JSON.

Builds the static site into a temporary directory, runs the Day-0 collector
against the three committed real recipe fixtures, serves the tree with
``python -m http.server`` on an ephemeral loopback port, and checks the page,
published JSON and local assets over HTTP. No external network is used.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import replace
from pathlib import Path

import pytest

from collector.day0.config import load_config
from collector.day0.service import collect_day0
from scripts.build_site import build_site, load_app_config
from tests.unit.day0.support import (
    FIXTURE_COMMIT,
    NOW,
    REAL_CONFIG_PATH,
    REPO_ROOT,
    write_fixture_data,
)

WEB_DIR = REPO_ROOT / "web"
APP_CONFIG_PATH = REPO_ROOT / "config" / "app.yml"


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
        stderr = ""
        if process.stderr is not None:
            stderr = process.stderr.read()
        pytest.fail(
            f"http.server did not report a port (line={line!r}, stderr={stderr!r})"
        )
    return match.group(1)


@pytest.fixture(scope="module")
def served_day0(tmp_path_factory: pytest.TempPathFactory):
    base = tmp_path_factory.mktemp("day0_e2e")
    data_dir = write_fixture_data(base)
    site_dir = base / "site"
    build_site(WEB_DIR, site_dir, load_app_config(APP_CONFIG_PATH))
    config = replace(
        load_config(REAL_CONFIG_PATH),
        recipe_cache_dir="cache/sglang",
        recipe_root="docs/src/snippets/configs",
        recipe_commit=FIXTURE_COMMIT,
    )
    document = collect_day0(None, config, site_dir, data_dir, NOW)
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
            "document": document,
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


def test_day0_page_serves_pending_shape_and_local_assets(served_day0):
    base = served_day0["base_url"]
    status, headers, body = http_get(f"{base}/day0/")
    assert status == 200
    assert "text/html" in headers.get("content-type", "")
    html = body.decode("utf-8")

    # Required header/title/icon and pending panel.
    assert 'id="day0-header"' in html
    assert "Day-0 Models" in html
    assert "bi-rocket-takeoff" in html
    assert 'id="day0-pending"' in html
    assert "Pending business confirmation" in html
    for expected in (
        "P-01",
        "Model list",
        "P-02",
        "Workflows",
        "P-03",
        "Checkpoint list/source",
        "Model list not confirmed yet",
        "Recipe parser",
        "readiness only",
        "Signals",
        "Status rule v1",
        "recipe 未声明",
        "no AI or root-cause claims",
    ):
        assert expected in html

    # Data containers and local assets only (no CDN / external asset delivery).
    for marker in (
        'id="day0-loading"',
        'id="day0-error"',
        'id="day0-content"',
        'id="day0-signals"',
        'id="day0-summary"',
        'id="day0-models"',
        'id="day0-families"',
        'id="day0-status"',
        'id="day0-rows"',
        'id="day0-empty-state"',
        'id="day0-table-wrap"',
        'id="day0-recipe-card"',
        'id="day0-recipe-stats"',
        'id="day0-footnote"',
    ):
        assert marker in html
    assert 'href="/static/css/day0.css"' in html
    assert '<script type="module" src="/static/js/day0.js"></script>' in html
    assert 'href="/static/vendor/bootstrap/bootstrap.min.css"' in html
    assert 'href="/static/vendor/bootstrap-icons/bootstrap-icons.min.css"' in html
    assert "cdn." not in html.lower()
    assert "https://cdn" not in html
    assert not re.search(r'<script[^>]+src="https?://', html)
    assert not re.search(r'<link[^>]+href="https?://', html)


def test_day0_assets_are_local_and_reference_status_endpoint(served_day0):
    base = served_day0["base_url"]
    status, headers, body = http_get(f"{base}/static/js/day0.js")
    assert status == 200
    js = body.decode("utf-8")
    assert "api/day0/status.json" in js
    assert "AppShell.appUrl" in js
    assert "day0-empty-state" in js
    assert "recipe 未声明" in js
    assert "day0-retry" in js
    assert "fetch(" in js
    # The only fetch target is the same-origin Day-0 status JSON.
    assert re.findall(r"fetch\(([^;]+)\);", js) == [
        'apiUrl("/api/day0/status.json"), { cache: "no-store" }'
    ]
    assert not re.search(r"fetch\(\s*['\"]https?://", js)

    status, headers, body = http_get(f"{base}/static/css/day0.css")
    assert status == 200
    css = body.decode("utf-8")
    assert ".day0-status--pending" in css
    assert "@media (max-width: 575.98px)" in css
    assert "https://" not in css


def test_day0_status_json_is_pending_contract_and_matches_service_output(served_day0):
    base = served_day0["base_url"]
    status, headers, body = http_get(f"{base}/api/day0/status.json")
    assert status == 200
    assert "json" in headers.get("content-type", "")
    document = json.loads(body.decode("utf-8"))
    assert document == served_day0["document"]
    published = json.loads(
        (served_day0["site_dir"] / "api" / "day0" / "status.json").read_text(encoding="utf-8")
    )
    assert document == published

    assert document["schema_version"] == "0.1"
    assert document["generated_at"] == "2026-12-24T13:30:00Z"
    assert document["source"]["commit"] == FIXTURE_COMMIT
    assert document["available"] is False
    assert document["models"] == []
    assert document["families"] == []
    assert document["signals"] == []
    assert document["pending"] == ["model_list", "workflows", "checkpoint_source"]
    assert [item["id"] for item in document["pending_details"]] == ["P-01", "P-02", "P-03"]
    assert [item["key"] for item in document["pending_details"]] == document["pending"]
    assert all(item["description"].strip() for item in document["pending_details"])
    assert document["degraded"] is False
    assert document["warnings"] == []

    summary = document["summary"]
    assert summary["models"] is None
    assert summary["by_status"] is None
    assert summary["ci"] == {"jobs_passing": None, "jobs_rated": None, "pass_rate": None}
    assert summary["required_cells"] == {
        "covered": None,
        "missing": None,
        "total": None,
    }

    parser = document["recipe_parser"]
    assert parser["status"] == "ready"
    assert parser["files_scanned"] == 3
    assert parser["recipes_parsed"] == 3
    assert parser["recipe_configs"] == 3
    assert parser["parse_failures"] == 0
    assert parser["recipes_with_npu_cells"] == 3
    assert parser["npu_cells"] == 14
    assert parser["npu_cells_verified"] == 14
    assert parser["npu_cells_unverified"] == 0
    assert parser["npu_recipes_with_a3_image"] == 1
    assert parser["npu_recipes_with_a5_image"] == 0
    assert parser["recipes_with_checkpoint_candidates"] == 3
    assert parser["checkpoint_candidates"] == 15
    assert "never added to the model list" in parser["note"]

    # The recipe-parser stats never leak into models or summary coverage.
    assert document["sources"]["recipes_parsed"] == 3
    assert document["sources"]["recipe_commit"] == FIXTURE_COMMIT
    assert document["sources"]["ci_source"] == "pending"
    assert document["sources"]["prs_source"] == "pending"
    assert document["modules"]["models"]["status"] == "pending"
    assert document["modules"]["ci"]["status"] == "pending"
    assert document["modules"]["recipes"]["status"] == "ready"
    assert document["rules"]["status"]["window_days"] == 14
    assert document["rules"]["image"]["missing_label"] == "recipe 未声明"


def test_day0_route_redirects_and_404_still_work(served_day0):
    base = served_day0["base_url"]
    # /day0 (no slash) is redirected by the static server to /day0/.
    request = urllib.request.Request(f"{base}/day0", headers={"Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=10) as response:
        assert response.status == 200
        assert "Day-0 Models" in response.read().decode("utf-8")
    status, _headers, _body = http_get(f"{base}/does-not-exist/")
    assert status == 404
