"""End-to-end loopback test for the Day-0 page and published status JSON.

Builds the static site into a temporary directory, runs the Day-0 collector
against the three committed real recipe fixtures, serves the tree with
``python -m http.server`` on an ephemeral loopback port, and checks the AMD-
shaped page (header/actions, Signals, summary cards, Models table skeleton and
pending row, footnote), local assets (including the vendored html2canvas) and
the published JSON. No external network is used.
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


def _build_day0_site(base: Path, *, base_path: str = "") -> tuple[Path, Path]:
    data_dir = write_fixture_data(base)
    site_dir = base / "site"
    config = load_app_config(APP_CONFIG_PATH)
    if base_path:
        config = {**config, "base_path": base_path}
    build_site(WEB_DIR, site_dir, config)
    day0_config = replace(
        load_config(REAL_CONFIG_PATH),
        recipe_cache_dir="cache/sglang",
        recipe_root="docs/src/snippets/configs",
        recipe_commit=FIXTURE_COMMIT,
    )
    collect_day0(None, day0_config, site_dir, data_dir, NOW)
    return site_dir, data_dir


@pytest.fixture(scope="module")
def served_day0(tmp_path_factory: pytest.TempPathFactory):
    base = tmp_path_factory.mktemp("day0_e2e")
    site_dir, _data_dir = _build_day0_site(base)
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
        document = json.loads(
            (site_dir / "api" / "day0" / "status.json").read_text(encoding="utf-8")
        )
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


def test_day0_page_is_amd_shaped_with_pending_slots(served_day0):
    base = served_day0["base_url"]
    status, headers, body = http_get(f"{base}/day0/")
    assert status == 200
    assert "text/html" in headers.get("content-type", "")
    html = body.decode("utf-8")

    # Required header/title/icon and AMD-shaped header actions.
    assert 'id="day0-header"' in html
    assert "Day-0 Models" in html
    assert "bi-rocket-takeoff" in html
    assert "Ascend NPU coverage for the confirmed Day-0 model list" in html
    assert 'id="day0-image"' in html
    assert "CI image filter (not available)" in html
    assert 'id="day0-shot"' in html
    assert "Copy as image" in html
    assert 'data-no-capture' in html
    assert 'id="day0-cookbook"' in html
    assert "Cookbook" in html
    assert 'id="day0-hf"' in html
    assert "NPU on Hugging Face" in html
    assert 'id="day0-prs"' in html
    assert "Day-0 PRs" in html
    assert 'href="/npu-prs/"' in html

    # AMD-shaped page slots; the old custom pending/parser cards are gone.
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
        'id="day0-footnote"',
        'id="day0-parser-note"',
        'id="day0-legend"',
    ):
        assert marker in html
    assert 'id="day0-pending"' not in html
    assert 'id="day0-recipe-card"' not in html
    assert "Pending business confirmation" not in html

    # Loading text and empty/pending model row in the AMD table skeleton.
    assert "Loading the day-0 models..." in html
    assert "Model list not confirmed yet" in html
    assert "Pending business inputs: model list (P-01), required recipe cells (P-09), checkpoint list/source (P-03)" in html
    assert "Required-cell rules are provisional (P-09)" in html
    assert "P-09" in html
    assert "P-02" not in html  # P-02 answered: no longer a pending/page input

    # Models table mirrors AMD columns (NPU mapping) + chevron.
    for header in (
        "Model",
        "CI pass rate",
        "CI coverage",
        "Recipe image",
        "Recipe NPUs",
        "NPU PRs",
    ):
        assert f">{header}</th>" in html
    assert ">Checkpoints</th>" not in html
    assert "recipe 未声明" in html
    assert "signals" in html.lower()
    assert "Recipe NPUs" in html and "Recipe image" in html

    # Methodology footnote mirrors AMD's six-column footnote + cause/fix note.
    for expected in (
        "CI pass rate",
        "CI coverage",
        "Recipe NPUs",
        "Recipe image",
        "NPU PRs",
        "NPU checkpoints",
        "Cause",
        "Fix",
        "Warnings and pending inputs are collapsed under",
        "Required recipe cells (P-09 pending)",
        "multiple recipe options",
        "14 recipes / 40 NPU cells",
        "36 verified / 4 unverified",
        "dynamic/no-static-cell A3/A5 recipes (6)",
        "runModes=python",
        "Required-cell coverage stays pending until P-09 is answered",
        "recipe 未声明",
        "non-blocking (NQ-07 A)",
        "never a CI default image",
        "NPU Model Inventory",
        "Asia/Shanghai",
        "Recipe parser readiness",
    ):
        assert expected in html
    assert "Status rule v1" not in html
    assert "Model CI jobs passing" not in html  # old custom card text/label

    # Local assets only: no external URLs/CDN in the static HTML, all resource
    # tags are same-origin /static/.
    assert "http://" not in html and "https://" not in html
    assert "cdn" not in html.lower()
    assert "nvidia" not in html.lower()
    assert 'href="/static/css/day0.css"' in html
    assert '<script type="module" src="/static/js/day0.js"></script>' in html
    assert 'href="/static/vendor/bootstrap/bootstrap.min.css"' in html
    assert 'href="/static/vendor/bootstrap-icons/bootstrap-icons.min.css"' in html
    assert not re.search(r'<script[^>]+src="https?://', html)
    assert not re.search(r'<link[^>]+href="https?://', html)
    resources = re.findall(r'<(?:script|link|img)\b[^>]*\b(?:src|href)="([^"]+)"', html)
    assert resources and all(url.startswith("/static/") for url in resources), resources


def test_day0_assets_are_local_and_reference_status_endpoint(served_day0):
    base = served_day0["base_url"]
    status, headers, body = http_get(f"{base}/static/js/day0.js")
    assert status == 200
    js = body.decode("utf-8")
    assert "api/day0/status.json" in js
    assert "AppShell.appUrl" in js
    assert "vendor/html2canvas/html2canvas.min.js" in js
    assert "Model list not confirmed yet" in js
    assert "recipe 未声明" in js
    assert "copyDay0Image" in js
    assert "NPU tests: not collected" in js
    assert "NPU PRs not connected" in js
    assert "Cause/Fix PRs: not collected" in js
    assert "Required-cell coverage pending (P-09)" in js
    assert "Pending required-cell rules (P-09)" in js
    assert "CI image filter (not available)" in js
    assert "Pending workflows (P-02)" not in js
    # The only fetch target is the same-origin Day-0 status JSON.
    assert re.findall(r"fetch\(([^;]+)\);", js) == [
        'apiUrl("/api/day0/status.json"), { cache: "no-store" }'
    ]
    assert not re.search(r"fetch\(\s*['\"]https?://", js)

    status, headers, body = http_get(f"{base}/static/css/day0.css")
    assert status == 200
    css = body.decode("utf-8")
    assert "http://" not in css and "https://" not in css
    assert ".day0-empty-copy" in css
    assert ".pr-badge.cause" in css
    assert "@media (max-width: 575.98px)" in css

    # Copy as image is served from a locally vendored html2canvas (no CDN).
    status, _headers, body = http_get(f"{base}/static/vendor/html2canvas/html2canvas.min.js")
    assert status == 200
    assert b"html2canvas" in body
    status, _headers, body = http_get(f"{base}/static/vendor/html2canvas/LICENSE")
    assert status == 200
    assert b"Permission is hereby granted" in body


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
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]
    assert [item["id"] for item in document["pending_details"]] == ["P-01", "P-09", "P-03"]
    assert [item["key"] for item in document["pending_details"]] == document["pending"]
    assert all(item["description"].strip() for item in document["pending_details"])
    assert all(item["current_handling"].strip() for item in document["pending_details"])
    p09 = document["pending_details"][1]
    assert p09["label"] == "Required recipe cells"
    assert "multiple recipe options" in p09["description"]
    assert "all static A3/A5 cells" in p09["description"]
    assert "4 unverified" in p09["description"]
    assert "runModes=python" in p09["description"]
    assert "14 recipes / 40 NPU cells" in p09["current_handling"]
    assert "36 verified / 4 unverified" in p09["current_handling"]
    assert "Dynamic / no-static-cell A3/A5 recipes (6)" in p09["current_handling"]
    assert "A2 are excluded" in p09["current_handling"]
    assert "workflows" not in [item["key"] for item in document["pending_details"]]
    assert "P-02" not in [item["id"] for item in document["pending_details"]]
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

    # Recipe-parser stats never leak into model rows or summary coverage.
    assert document["sources"]["recipes_parsed"] == 3
    assert document["sources"]["recipe_commit"] == FIXTURE_COMMIT
    # P-02 answered: workflows confirmed; no CI load/warning while P-01 is pending.
    assert document["sources"]["ci_source"] == "nightly-ci"
    assert document["sources"]["ci_source_pending"] is False
    assert document["sources"]["ci_data_loaded"] is False
    assert document["sources"]["required_cells_pending"] is True
    assert document["sources"]["prs_source"] == "pending"
    assert document["modules"]["models"] == {"status": "pending", "pending": ["P-01"]}
    assert document["modules"]["ci"] == {"status": "pending", "pending": ["P-01"]}
    assert document["modules"]["recipes"] == {"status": "ready", "pending": ["P-09"]}
    assert document["modules"]["required_cells"] == {"status": "pending", "pending": ["P-09"]}
    assert document["modules"]["checkpoints"] == {"status": "pending", "pending": ["P-03"]}
    assert document["rules"]["status"]["window_days"] == 14
    assert document["rules"]["status"]["workflows_pending"] is False
    assert document["rules"]["status"]["mapping"] == "configured"
    assert document["rules"]["required_cells"] == {
        "pending": True,
        "provisional_basis": "all_static_a3_a5_cells_from_all_matched_recipes",
        "excludes": ["a2", "dynamic_no_static_cells"],
        "pending_id": "P-09",
    }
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


def test_day0_page_builds_under_nonempty_base_path(tmp_path: Path):
    base_path = "/ascend-sglang-ci-dashboard"
    site_dir, _data_dir = _build_day0_site(tmp_path, base_path=base_path)
    html = (site_dir / "day0" / "index.html").read_text(encoding="utf-8")
    assert f'href="{base_path}/static/css/day0.css"' in html
    assert f'<script type="module" src="{base_path}/static/js/day0.js"></script>' in html
    assert f'href="{base_path}/npu-prs/"' in html
    assert "http://" not in html and "https://" not in html
    assert "cdn" not in html.lower()
    config_match = re.search(r"window\.APP_CONFIG = (\{.*?\});</script>", html)
    assert config_match is not None
    assert json.loads(config_match.group(1))["base_path"] == base_path
    # Built assets exist under the same tree; the base path is only a deployment prefix.
    assert (site_dir / "static" / "js" / "day0.js").is_file()
    assert (site_dir / "static" / "vendor" / "html2canvas" / "html2canvas.min.js").is_file()
    assert (site_dir / "api" / "day0" / "status.json").is_file()
