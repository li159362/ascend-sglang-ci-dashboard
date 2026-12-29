"""End-to-end loopback test for the Day-0 page and published status JSON.

Builds the static site into a temporary directory, runs the Day-0 collector
against the three committed real recipe fixtures, serves the tree with
``python -m http.server`` on an ephemeral loopback port, and checks the AMD-
shaped page (header/actions, Signals, summary cards, Models table, footnote),
local assets (including the vendored html2canvas) and the published JSON for the
shipped P-10 provisional model list (rows render while P-01/P-09/P-03 stay
pending; multi-node cases are matched by exact case). No external network is used.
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
    ci_job,
    pr_item,
    write_fixture_data,
    write_prs_snapshot,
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


def _fixture_jobs() -> list[dict]:
    """Deterministic CI observations for P-11 (dedicated/shared + multi-node A3)."""
    return [
        # Flash: nightly A5 and extra-c A3 are shared coverage only.
        ci_job("nightly-acc-test-4-npu-a5", hardware="a5", job_id=1, conclusion="success"),
        ci_job("extra-c-acc-test-16-npu-a3", hardware="a3", job_id=2, conclusion="success"),
        # V4.1: extra-a is dedicated but runs on a CPU controller (unknown HW);
        # HiCache multi-node case is dedicated A3 (new Nightly attribution).
        ci_job(
            "extra-a-test-npu",
            workflow="nightly-pr-test-npu.yml",
            hardware=None,
            job_id=3,
            conclusion="success",
        ),
        ci_job(
            "multi-node-poc-hicache",
            case="test_npu_deepseek_v4_1_flash_1017_w4a8_1p1d_16p_mooncake",
            hardware="a3",
            job_id=4,
            conclusion="success",
        ),
        # Flash dedicated multi-node failure (failing decides even though shared passes).
        ci_job(
            "multi-node-poc",
            case="deepseek_v4_flash_0731_w8a8_1p1d_16p_gpqa",
            hardware="a3",
            job_id=5,
            conclusion="failure",
        ),
        # Pro / GLM-5.3 Flash dedicated multi-node cases (exact case matching).
        ci_job(
            "multi-node-poc",
            case="deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa",
            hardware="a3",
            job_id=6,
            conclusion="success",
        ),
        ci_job(
            "multi-node-poc",
            case="glm_5_3_flash_w8a8_1p1d_16p_gpqa",
            hardware="a3",
            job_id=7,
            conclusion="success",
        ),
        # GLM-5.2: shared coverage only, no dedicated job.
        ci_job("nightly-test-2-npu-a3", hardware="a3", job_id=8, conclusion="success"),
    ]


def _write_fixture_ai_reports(directory: Path) -> None:
    """Fixture CI Monitor AI report for Day-0 Cause/Fix mapping.

    Problem Rtest0001 maps by exact job id 5 (DeepSeek-V4 Flash's failing
    multi-node job) and by its registered test file; Rtest0002 maps only by
    the registered test file; Rtest0003 matches nothing (honest unmapped).
    """
    directory.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": "ai-report-v1",
        "date": "2026-12-24",
        "generated_at": "2026-12-24T12:00:00Z",
        "issue": {
            "number": 9,
            "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/9",
            "state": "open",
            "updated_at": "2026-12-24T12:00:00Z",
        },
        "status": "RED",
        "problems": [
            {
                "id": "Rtest0001",
                "title": "DeepSeek-V4 Flash GPQA job failed",
                "kind": "test",
                "status": "new",
                "confidence": "LOW",
                "hypothesis": "The GPQA job failed on the newest nightly.",
                "tests": [
                    {
                        "file": "test/registered/npu/performance/deepseek_v4_flash/test_npu_deepseek_v4_flash_sample.py",
                        "function": "test_sample",
                        "error": "AssertionError: boom",
                    }
                ],
                "jobs": [
                    {
                        "id": 5,
                        "name": "multi-node-poc (deepseek_v4_flash_0731_w8a8_1p1d_16p_gpqa, 16, test/registered/npu/performance/...)",
                        "url": "https://github.com/sgl-project/sglang/actions/runs/5001/job/5",
                        "hardware": "a3",
                    }
                ],
            },
            {
                "id": "Rtest0002",
                "title": "DeepSeek-V4 Flash sample test failed",
                "kind": "test",
                "status": "continuing",
                "confidence": "LOW",
                "tests": [
                    {
                        "file": "test/registered/npu/performance/deepseek_v4_flash/test_npu_deepseek_v4_flash_sample.py",
                        "function": None,
                        "error": "script/test failed",
                    }
                ],
                "jobs": [
                    {
                        "id": 999999,
                        "name": "some-unmapped-suite (unrelated-case)",
                        "url": "",
                        "hardware": "",
                    }
                ],
            },
            {
                "id": "Rtest0003",
                "title": "Unrelated failure not mapped to a Day-0 model",
                "kind": "test",
                "status": "new",
                "confidence": "LOW",
                "tests": [
                    {
                        "file": "test/registered/npu/accuracy/unknown/test_unknown.py",
                        "function": None,
                        "error": "script/test failed",
                    }
                ],
                "jobs": [
                    {
                        "id": 888888,
                        "name": "unknown-suite (unknown-case)",
                        "url": "",
                        "hardware": "",
                    }
                ],
            },
        ],
        "prs": [
            {
                "problem_id": "Rtest0001",
                "kind": "cause",
                "repo": "sgl-project/sglang",
                "number": 9002,
                "url": "https://github.com/sgl-project/sglang/pull/9002",
                "title": "[NPU] cause PR for GPQA failure",
                "author": "alice",
                "state": "merged",
                "confidence": "LOW",
            },
            {
                "problem_id": "Rtest0001",
                "kind": "fix",
                "repo": "sgl-project/sglang",
                "number": 9001,
                "url": "https://github.com/sgl-project/sglang/pull/9001",
                "title": "[NPU] fix GPQA failure",
                "author": "bob",
                "state": "open",
            },
            {
                "problem_id": "Rtest0001",
                "kind": "fix",
                "repo": "sgl-project/sglang",
                "number": 9003,
                "url": "https://github.com/sgl-project/sglang/pull/9003",
                "title": "[NPU] closed fix (hidden by the page)",
                "author": "carol",
                "state": "closed",
            },
        ],
    }
    (directory / "ai-report-2026-12-24.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    index = {
        "available": True,
        "generated_at": "2026-12-24T12:00:00Z",
        "dates": ["2026-12-24"],
        "latest": "2026-12-24",
        "source_issue_repo": "li159362/ascend-sglang-ci-bot",
        "issues": [
            {
                "date": "2026-12-24",
                "number": 9,
                "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/9",
                "status": "open",
            }
        ],
    }
    (directory / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _fixture_prs() -> tuple[list[dict], list[dict]]:
    """Deterministic NPU PR snapshot rows (already identity=label:npu)."""
    merged = [
        pr_item(100, "[Feat] [NPU] deepseek-v4: support BF16 rollouts", labels=["deepseek"]),
        pr_item(101, "[Feat] [NPU] deepseek-v4.1: interleaved prefill", labels=["deepseek"]),
        pr_item(102, "[Feat] [NPU] GLM-5.3-Flash: route DSA attention", merged_at="2026-12-21T10:00:00Z"),
        pr_item(103, "[Test] [NPU] glm5.3: update GLM-5.3 and GLM-5.3-Flash cases", merged_at="2026-12-20T10:00:00Z"),
        pr_item(104, 'Revert "[NPU] Kimi-K3: use pod-local cache"', merged_at="2026-12-19T10:00:00Z"),
        pr_item(105, "[Feat] [NPU] Qwen3.6-27B/35B: tune perf", merged_at="2026-12-18T10:00:00Z"),
        pr_item(106, "[Test] [NPU] Moonlight GSM8K baseline", merged_at="2026-12-17T10:00:00Z"),
        pr_item(107, "[Feat] [NPU] GLM-5.2: DSpark support", merged_at="2026-12-16T10:00:00Z"),
    ]
    open_prs = [
        pr_item(201, "[Fix] [NPU] dsv41: metadata buffers", state="open", created_at="2026-12-24T10:00:00Z"),
        pr_item(202, "[Perf] [NPU] Qwen3.5/Qwen3.6 models", state="open", created_at="2026-12-23T10:00:00Z"),
        pr_item(203, "[CI] [NPU] GLM-5.3 PCP accuracy", state="open", created_at="2026-12-22T10:00:00Z"),
        pr_item(204, "[Fix] [NPU] Qwen3-32B and Qwen3-8B docs", state="open", created_at="2026-12-21T10:00:00Z"),
        pr_item(205, "[Feat] [NPU] Qwen-Image 2.1 on Ascend", state="open", created_at="2026-12-20T10:00:00Z"),
        pr_item(206, "[Feat] [NPU] GLM-5.4 support", state="open", created_at="2026-12-19T10:00:00Z"),
        pr_item(207, "[Feat] [NPU] DeepSeek-V4.1-Flash: fix", state="open", created_at="2026-12-18T10:00:00Z"),
        pr_item(208, "[Fix] [NPU] qwen3.6-35b: fix", state="open", created_at="2026-12-17T10:00:00Z"),
        pr_item(209, "[Test] [NPU] glm5.3-flash: drop env", state="open", created_at="2026-12-16T10:00:00Z"),
    ]
    return merged, open_prs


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
    merged, open_prs = _fixture_prs()
    write_prs_snapshot(site_dir, merged=merged, open_prs=open_prs)
    ai_reports_dir = base / "ai-reports"
    _write_fixture_ai_reports(ai_reports_dir)
    collect_day0(
        None,
        day0_config,
        site_dir,
        data_dir,
        NOW,
        ci_jobs=_fixture_jobs(),
        ai_reports_dir=ai_reports_dir,
    )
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
    assert "Ascend NPU coverage for the Day-0 model list" in html
    assert "confirmed Day-0 model list" not in html
    assert 'id="day0-image"' in html
    assert "No recipe image declared (pending)" in html
    assert 'id="day0-image-note"' in html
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
        'id="day0-required-cells-note"',
        'id="day0-provisional-note"',
        'id="day0-prs-note"',
        'id="day0-cookbook-note"',
        'id="day0-tests-note"',
        'id="day0-ci-scope-note"',
        'id="day0-legend"',
    ):
        assert marker in html
    assert 'id="day0-pending"' not in html
    assert 'id="day0-recipe-card"' not in html
    assert "Pending business confirmation" not in html

    # Loading text and empty/pending model row in the AMD table skeleton.
    assert "Loading the day-0 models..." in html
    assert "Model list not confirmed yet" in html
    assert "Pending business inputs: model list (P-01), required recipe cells (P-09 formal), checkpoint list/source (P-03)" in html
    assert "P-11 model+hardware rule" in html
    assert "A2 not excluded" in html
    assert "P-09 formal" in html and "P-09" in html
    assert "P-02" not in html  # P-02 answered: no longer a pending/page input
    # P-10 provisional list copy (rows render, final P-01 still pending).
    assert "Provisional model list (P-01 final + P-10 pending)" in html
    assert "P-10" in html
    assert "the 13 models with dedicated tests in the 3 Day-0 workflows are shown temporarily" in html
    assert "the final model list still needs business confirmation" in html
    # CI scope note: extra-* from nightly-pr, pr-test-npu per-PR not in snapshot.
    assert "extra-*" in html and "pr-test-npu" in html
    assert "per-PR run data is not in the Nightly snapshot" in html
    assert "multi-node cases are matched by exact suite + case" in html
    # NPU PR attribution copy: label:npu only, title aliases, 1y merged+open.
    assert "PR attribution (approved 2026-12-26)" in html
    assert "label:npu" in html
    assert "no all-PR/non-NPU denominator" in html
    assert "X merged &middot; Y open" in html
    assert "N NPU PRs naming it" in html
    assert "no <code>[NPU]</code>/<code>[Ascend]</code> title-tag identity" in html
    assert "no author matching" in html and "no <code>deepseek</code> label" in html
    assert "no sections" in html and "no day0 metric" in html
    assert "base-only titles count for all variants" in html
    assert "variant-specific titles only that variant" in html
    assert "multi-model titles count for each" in html
    assert "2025-12-26..2026-12-25" in html
    assert "missing snapshot stays pending with a warning, never 0" in html
    # Cookbook docs vs GitHub recipe source + registered NPU tests copy.
    assert "Cookbook links" in html and "docs.sglang.io cookbook page" in html
    assert "no cookbook page" in html
    assert "Recipe source" in html and "GitHub recipe file" in html
    assert "Registered NPU tests are counted from the local clone" in html
    assert "register_npu_ci" in html
    assert "multi-node matrix" in html
    assert "NPU tests (registered files): pending" in html
    assert "diffusion/generic/infra excluded" in html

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
        "Required recipe cells (formal P-09 pending; temporary P-11 rule)",
        "model/submodel + hardware",
        "A2 not excluded",
        "unverified cells count",
        "dynamic/no-static-cell recipes are excluded",
        "no-recipe models are",
        "shared_only",
        "P-09 formal business confirmation remains pending",
        "P-01/P-10 remain pending",
        "job → suite → case → model",
        "multi-node jobs match by exact case and are attributed to A3",
        "Model-dedicated jobs decide pass/fail",
        "model + hardware",
        "Provisional model list (P-01 final + P-10 pending)",
        "PR attribution (approved 2026-12-26)",
        "no all-PR/non-NPU denominator",
        "links to the docs.sglang.io cookbook page",
        "links the GitHub recipe file",
        "Registered NPU tests are counted from the local clone",
        "label:npu",
        "recipe 未声明",
        "non-blocking (NQ-07 A)",
        "never a CI default image",
        "NPU Model Inventory",
        "Asia/Shanghai",
        "Recipe parser readiness",
        "AMD's <strong>CI image</strong> selector is filled from these recipe A3/A5 tags",
        "CI jobs in the Nightly snapshot do not carry the image they ran",
        "does not recompute CI results, statuses or summary cards",
        "No CI image mapping is claimed",
        "published CI Monitor AI reports",
        "GitHub job id, a model multi-node case in the report job name, or an exact registered NPU test file path",
        "no free-text model-name/title matching and no invented PRs",
        "explicit pending/empty state",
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
    assert "NPU tests: not collected" not in js
    assert "testsDetailHtml" in js
    assert "testsCellLine" in js
    assert "NPU tests pending" in js
    assert "p11Required" in js and "p11MatrixHtml" in js and "ciCoverageCellP11" in js
    assert "required model+hardware units" in js
    assert "P-11 provisional" in js
    assert "recipe cells (quant" in js or "Recipe cells (quant" in js
    assert "not_required" in js and "shared_only" in js
    assert "extra-a-test-npu" in js
    assert "NPU tests: pending" in js
    assert "registered NPU test file" in js
    assert "day0-test-list" in js
    assert "cookbook page" in js and "no cookbook page" in js
    assert "recipe.source_urls" in js
    assert "Recipe source:" in js
    assert "Cookbook:" in js
    assert "day0-tests-note" in js
    assert "NPU PR snapshot unavailable" in js
    assert "Cause/Fix: no CI Monitor AI report" in js
    assert "Cause/Fix pending" not in js  # rendered by day0-render.js (see below)
    assert "Required-cell coverage pending (P-09)" in js
    assert "Pending required-cell rules (P-09)" in js
    assert "No recipe image declared (pending)" in js
    assert 'from "./day0-render.js"' in js
    assert "modelCauseFixHtml" in js and "jobCauseFixCells" in js
    assert "recipeImageOptions" in js and "filterModelsByRecipeImage" in js
    assert "imageFilterNote" in js and "causeFixFootnote" in js
    assert "renderImageNote" in js
    assert "All NPU (recipe images)" in js
    assert "Filtering models by recipe image" not in js  # pure helper in day0-render.js
    assert "Pending workflows (P-02)" not in js
    assert "Provisional model list (P-01 final + P-10 pending)" in js
    assert "Provisional list &middot; P-01 final &amp; P-10 pending" in js
    assert "jobLabel" in js
    assert "job.case" in js
    assert "models_provisional" in js
    assert "day0-provisional-note" in js
    assert "P-10" in js
    assert "Recipe parser readiness (not model coverage)" in js
    assert "function prsDetailHtml" in js
    assert "day0-prs-note" in js
    assert "NPU PRs naming it" in js
    assert "label:npu" in js
    assert "matched_alias" in js
    assert "revert" in js
    assert "day0-pr-list" in js
    assert "No merged/open" in js
    # The only fetch target is the same-origin Day-0 status JSON.
    assert re.findall(r"fetch\(([^;]+)\);", js) == [
        'apiUrl("/api/day0/status.json"), { cache: "no-store" }'
    ]
    assert not re.search(r"fetch\(\s*['\"]https?://", js)

    status, headers, day0_render_js = http_get(f"{base}/static/js/day0-render.js")
    assert status == 200 and "javascript" in headers.get("content-type", "")
    for marker in (
        b"export function recipeImageOptions",
        b"export function filterModelsByRecipeImage",
        b"export function modelCauseFixHtml",
        b"export function jobCauseFixCells",
        b"export function causeFixBadges",
        b"export function causeFixFootnote",
        b"export function imageFilterNote",
        b"CI image mapping unavailable",
        b"no free-text model-name/title matching",
        b"no CI Monitor AI report is published yet",
        b"not a verified bisect",
        b"never an invented PR",
    ):
        assert marker in day0_render_js, f"day0-render.js missing {marker!r}"
    assert b"http://" not in day0_render_js and b"https://" not in day0_render_js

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


def test_day0_status_json_is_provisional_contract_and_matches_service_output(served_day0):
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
    # P-10 provisional rows render, but P-01 final, P-09 and P-03 stay pending.
    assert document["available"] is True
    assert document["models_provisional"] is True
    assert len(document["models"]) == 13
    assert [model["name"] for model in document["models"]] == [
        "DeepSeek-V4 Flash",
        "DeepSeek-V4 Pro",
        "DeepSeek-V4.1 Flash",
        "GLM-5.3",
        "GLM-5.3 Flash",
        "GLM-5 Top64 pruned",
        "GLM-5.2",
        "Kimi-K3",
        "Qwen3.6-27B",
        "Qwen3.6-35B-A3B",
        "Qwen3.5-397B",
        "Qwen3-8B",
        "MoonshotAI Moonlight-16B-A3B",
    ]
    assert document["families"] == ["DeepSeek", "GLM", "Kimi", "Qwen", "MoonshotAI"]
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]
    assert [item["id"] for item in document["pending_details"]] == ["P-01", "P-09", "P-03"]
    assert [item["key"] for item in document["pending_details"]] == document["pending"]
    assert all(item["description"].strip() for item in document["pending_details"])
    assert all(item["current_handling"].strip() for item in document["pending_details"])
    assert "P-10" not in [item["id"] for item in document["pending_details"]]
    p01 = document["pending_details"][0]
    assert "provisional" in p01["description"].lower()
    assert "P-10" in p01["description"]
    assert "Provisional list of 13 models" in p01["current_handling"]
    assert "P-10" in p01["current_handling"]
    assert "models_provisional: false" in p01["resolution"]
    p09 = document["pending_details"][1]
    assert p09["label"] == "Required recipe cells"
    assert "multiple recipe options" in p09["description"]
    assert "all static A3/A5 cells" in p09["description"]
    assert "4 unverified" in p09["description"]
    assert "runModes=python" in p09["description"]
    assert "14 recipes / 40 NPU cells" in p09["current_handling"]
    assert "36 verified / 4 unverified" in p09["current_handling"]
    assert "temporary P-11 rule" in p09["current_handling"]
    assert "A2 is not excluded" in p09["current_handling"]
    assert "Matrix/required are provisional (P-11), not final." in p09["current_handling"]
    assert "workflows" not in [item["key"] for item in document["pending_details"]]
    assert "P-02" not in [item["id"] for item in document["pending_details"]]
    assert document["degraded"] is False
    assert document["warnings"] == []

    # AMD's CI image slot is filled from parsed recipe images; this fixture has
    # no matched model with an A3/A5 recipe image, so it is honest pending (no
    # fake image) while the selector mode/mapping are explicit.
    ci_images = document["ci"]
    assert ci_images["source"] == "recipe"
    assert ci_images["selector_mode"] == "recipe_image_model_filter"
    assert ci_images["ci_image_mapping"] == "unavailable"
    assert ci_images["images"] == []
    assert ci_images["pending"] is True
    assert ci_images["models_with_image"] == 0
    assert ci_images["models_without_image"] == 13
    assert "No matched model recipe declares an A3/A5 image" in ci_images["note"]
    assert ci_images["readiness"]["a3"] == {
        "recipes_with_cells": 3,
        "recipes_with_image": 1,
        "recipes_missing_image": 2,
    }
    assert ci_images["readiness"]["a5"] == {
        "recipes_with_cells": 1,
        "recipes_with_image": 0,
        "recipes_missing_image": 1,
    }
    assert document["modules"]["ci_images"] == {"status": "unavailable", "pending": []}
    assert document["rules"]["ci_images"]["model_filter"] is True
    assert document["rules"]["ci_images"]["ci_image_mapping"] == "unavailable"
    assert document["sources"]["ci_images_source"] == "recipe"
    assert document["sources"]["ci_images_count"] == 0
    assert document["sources"]["models_with_recipe_image"] == 0
    assert document["sources"]["models_without_recipe_image"] == 13
    assert document["sources"]["ci_image_mapping"] == "unavailable"

    # CI Monitor AI report Cause/Fix mapping: exact job id + test-file joins,
    # unmapped problems stay out of model rows; no fabricated mapping.
    cf = document["cause_fix"]
    assert cf["source"] == "nightly-ci-ai-report"
    assert cf["available"] is True and cf["pending"] is False
    assert cf["problems_total"] == 3
    assert cf["problems_mapped"] == 2
    assert cf["problems_unmapped"] == 1
    assert cf["mapped_models"] == ["deepseek-v4-flash"]
    assert [p["id"] for p in cf["unmapped_problems"]] == ["Rtest0003"]
    assert cf["reports"] == [
        {
            "date": "2026-12-24",
            "generated_at": "2026-12-24T12:00:00Z",
            "status": "RED",
            "issue_url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/9",
        }
    ]
    assert cf["rules"]["job_id"] is True and cf["rules"]["job_name_case"] is True
    assert cf["rules"]["test_file"] is True and cf["rules"]["model_name_text"] is False
    assert "no free-text model-name/title matching" in cf["rules"]["note"]
    assert document["modules"]["cause_fix"] == {"status": "ready", "pending": []}
    assert document["rules"]["cause_fix"] == cf["rules"]
    assert document["sources"]["ai_reports_source"] == "nightly-ci-ai-report"
    assert document["sources"]["ai_reports_available"] is True
    assert document["sources"]["ai_reports_dates"] == ["2026-12-24"]
    assert document["sources"]["ai_reports_problems"] == 3
    assert document["sources"]["ai_reports_mapped_problems"] == 2
    assert document["sources"]["ai_reports_unmapped_problems"] == 1
    assert document["sources"]["ai_reports_dir"].endswith("ai-reports")

    summary = document["summary"]
    assert summary["models"] == 13
    assert summary["by_status"]["passing"] == 3
    assert summary["by_status"]["failing"] == 1
    assert summary["by_status"]["shared_only"] == 2  # GLM-5.2 + GLM-5 Top64
    assert summary["by_status"]["not_scheduled"] == 7
    assert summary["with_ci"] == 6
    assert summary["with_recipe"] == 1  # only deepseek-v4_1.jsx exists in fixtures
    assert summary["with_checkpoint"] is None
    assert summary["deployable"] is None
    assert summary["ci"] == {"jobs_passing": 4, "jobs_rated": 5, "pass_rate": 80.0}
    # P-11 provisional: required cells are model+hardware units; summary is an
    # integer total with covered/missing/shared-only detail; P-09 stays pending.
    assert document["required_rule"] == "model_hw_p11"
    assert document["required_cells_provisional"] is True
    assert document["rules"]["required_cells"]["rule"] == "model_hw_p11"
    assert document["rules"]["required_cells"]["formal_pending"] is True
    assert document["rules"]["required_cells"]["hardware_scope"] == ["a2", "a3", "a5"]
    assert document["rules"]["status"]["coverage_basis"] == "model_hw_p11"
    assert summary["required_cells"] == 2
    assert summary["required_rule"] == "model_hw_p11"
    assert summary["required_cells_provisional"] is True
    assert summary["required_cells_detail"] == {
        "covered": 1,
        "missing": 1,
        "total": 2,
        "shared_only": 0,
        "passing": 1,
        "failing": 0,
        "not_required": 37,
        "provisional": True,
        "rule": "model_hw_p11",
    }

    # Cookbook page (docs.sglang.io) vs GitHub recipe source.
    expected_cookbook = {
        "deepseek-v4-flash": "https://docs.sglang.io/cookbook/autoregressive/DeepSeek/DeepSeek-V4",
        "deepseek-v4-pro": "https://docs.sglang.io/cookbook/autoregressive/DeepSeek/DeepSeek-V4",
        "deepseek-v4.1-flash": "https://docs.sglang.io/cookbook/autoregressive/DeepSeek/DeepSeek-V4_1",
        "glm-5.3": "https://docs.sglang.io/cookbook/autoregressive/GLM/GLM-5.3",
        "glm-5.3-flash": "https://docs.sglang.io/cookbook/autoregressive/GLM/GLM-5.3-Flash",
        "glm-5-top64-pruned": "https://docs.sglang.io/cookbook/autoregressive/GLM/GLM-5",
        "glm-5.2": "https://docs.sglang.io/cookbook/autoregressive/GLM/GLM-5.2",
        "kimi-k3": "https://docs.sglang.io/cookbook/autoregressive/Moonshotai/Kimi-K3",
        "qwen3.6-27b": "https://docs.sglang.io/cookbook/autoregressive/Qwen/Qwen3.6",
        "qwen3.6-35b-a3b": "https://docs.sglang.io/cookbook/autoregressive/Qwen/Qwen3.6",
        "qwen3.5-397b": "https://docs.sglang.io/cookbook/autoregressive/Qwen/Qwen3.5",
        "qwen3-8b": "https://docs.sglang.io/cookbook/autoregressive/Qwen/Qwen3",
        "moonshotai-moonlight-16b-a3b": None,
    }
    by_key = {model["key"]: model for model in document["models"]}
    assert {key: by_key[key]["recipe"]["cookbook_url"] for key in expected_cookbook} == expected_cookbook
    for key, expected in expected_cookbook.items():
        recipe = by_key[key]["recipe"]
        assert recipe["cookbook_urls"] == ([expected] if expected else []), key
        assert "source_url" in recipe and "source_urls" in recipe
        if recipe["status"] == "matched":
            assert recipe["source_url"].startswith("https://github.com/sgl-project/sglang/blob/")
            assert recipe["source_urls"][0] == recipe["source_url"]
            assert recipe["cookbook_url"] != recipe["source_url"]
        else:
            assert recipe["status"] == "missing"
            assert recipe["source_url"] is None and recipe["source_urls"] == []
    assert by_key["deepseek-v4.1-flash"]["recipe"]["source_url"].endswith(
        "/docs/src/snippets/configs/deepseek-ai/deepseek-v4_1.jsx"
    )
    assert by_key["glm-5-top64-pruned"]["recipe"]["cookbook_url"].endswith("/GLM/GLM-5")
    assert by_key["moonshotai-moonlight-16b-a3b"]["recipe"]["cookbook_url"] is None

    # Registered NPU tests (fixture inventory + multi-node workflow).
    assert document["rules"]["tests"]["scheduled_prefixes"] == ["nightly-", "extra-"]
    assert document["rules"]["tests"]["manual_prefixes"] == ["full-"]
    assert document["modules"]["tests"] == {"status": "ready", "pending": []}
    assert document["sources"]["tests_source"] == "registered-npu-tests"
    assert document["sources"]["tests_source_pending"] is False
    assert document["sources"]["tests_data_loaded"] is True
    assert document["sources"]["tests_source_commit"] == FIXTURE_COMMIT
    assert document["sources"]["tests_multi_node_cases"] == 1
    expected_tests = {
        "deepseek-v4-flash": 1,
        "deepseek-v4-pro": 0,
        "deepseek-v4.1-flash": 1,
        "glm-5.3": 0,
        "glm-5.3-flash": 0,
        "glm-5-top64-pruned": 0,
        "glm-5.2": 0,
        "kimi-k3": 0,
        "qwen3.6-27b": 1,
        "qwen3.6-35b-a3b": 1,
        "qwen3.5-397b": 0,
        "qwen3-8b": 1,
        "moonshotai-moonlight-16b-a3b": 0,
    }
    for key, expected_total in expected_tests.items():
        tests = by_key[key]["tests"]
        assert tests["available"] is True and tests["pending"] is False, key
        assert tests["total"] == expected_total == tests["scheduled"] + tests["not_scheduled"], key
        for item in tests["items"]:
            assert set(item) >= {
                "path", "kind", "suite", "suites", "scheduled", "disabled",
                "disabled_reason", "nightly", "multi_node", "case", "source",
            }
    flash_item = by_key["deepseek-v4-flash"]["tests"]["items"][0]
    assert (flash_item["kind"], flash_item["scheduled"], flash_item["multi_node"], flash_item["case"]) == (
        "multi-node", True, True, "deepseek_v4_flash_sample",
    )
    assert flash_item["suite"] == "multi-node-poc"
    assert by_key["deepseek-v4.1-flash"]["tests"]["items"][0]["kind"] == "accuracy"
    q8_item = by_key["qwen3-8b"]["tests"]["items"][0]
    assert (q8_item["kind"], q8_item["scheduled"], q8_item["disabled"]) == ("accuracy", False, False)
    assert by_key["glm-5.3"]["tests"]["items"] == []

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
    assert "The model list is provisional (P-01 final / P-10 pending)" in parser["note"]
    assert "formal P-09 business confirmation is pending" in parser["note"]
    assert "temporary P-11 model+hardware rule" in parser["note"]

    # Recipe-parser stats never leak into model rows or summary coverage.
    assert document["sources"]["recipes_parsed"] == 3
    assert document["sources"]["recipe_commit"] == FIXTURE_COMMIT
    assert document["sources"]["ci_source"] == "nightly-ci"
    assert document["sources"]["ci_source_pending"] is False
    assert document["sources"]["ci_data_loaded"] is True
    assert document["sources"]["required_cells_pending"] is True
    assert document["sources"]["required_cells_formal_pending"] is True
    assert document["sources"]["required_rule"] == "model_hw_p11"
    assert document["sources"]["required_cells_provisional"] is True
    assert document["sources"]["required_cells_computation_pending"] is False
    modules = document["modules"]
    assert modules["models"] == {"status": "pending", "pending": ["P-01"]}
    assert modules["ci"] == {"status": "ready", "pending": []}
    assert modules["recipes"] == {"status": "ready", "pending": ["P-09"]}
    assert modules["required_cells"] == {
        "status": "provisional",
        "pending": ["P-09"],
        "rule": "model_hw_p11",
        "formal_pending": True,
    }
    assert modules["checkpoints"] == {"status": "pending", "pending": ["P-03"]}
    assert modules["signals"]["status"] == "partial"
    assert document["rules"]["status"]["window_days"] == 14
    assert document["rules"]["status"]["workflows_pending"] is False
    assert document["rules"]["status"]["mapping"] == "configured"
    required_rule = document["rules"]["required_cells"]
    assert required_rule["pending"] is True and required_rule["pending_id"] == "P-09"
    assert required_rule["formal_pending"] is True
    assert required_rule["rule"] == "model_hw_p11"
    assert required_rule["required_cells_provisional"] is True
    assert required_rule["granularity"] == "model_hw"
    assert required_rule["hardware_scope"] == ["a2", "a3", "a5"]
    assert required_rule["a2"] == "included_not_excluded"
    assert required_rule["unverified"] == "counted_with_verified_false"
    assert required_rule["no_recipe"] == "allowed_not_required"
    assert required_rule["dynamic_no_static"] == "excluded"
    assert required_rule["excludes"] == ["dynamic_no_static_cells"]
    assert document["rules"]["model_list"] == {
        "pending": True,
        "provisional": True,
        "pending_ids": ["P-01", "P-10"],
        "provisional_pending_id": "P-10",
    }
    assert document["rules"]["image"]["missing_label"] == "recipe 未声明"

    # NPU PR attribution: label:npu only + title aliases, 1y merged+open.
    assert document["rules"]["prs"] == {
        "source": "npu-prs",
        "identity": "label:npu",
        "attribution": "title_aliases",
        "window": {"start": "2025-12-26", "end": "2026-12-25", "days": 365},
        "states": ["merged", "open"],
        "denominator": None,
        "all_pr_denominator": False,
        "title_tag_identity": False,
        "author_matching": False,
        "labels_for_identity": ["npu"],
        "deepseek_label_used": False,
        "sections": False,
        "day0_flag": "skip",
        "revert": "badge_only",
        "missing_snapshot": "pending_with_warning",
        "base_only_rule": True,
        "multi_model_titles": True,
    }
    assert document["sources"]["prs_source"] == "npu-prs"
    assert document["sources"]["prs_source_pending"] is False
    assert document["sources"]["prs_data_loaded"] is True
    assert document["sources"]["prs_window_start"] == "2025-12-26"
    assert document["sources"]["prs_window_end"] == "2026-12-25"
    assert document["modules"]["prs"] == {"status": "ready", "pending": []}

    by_key = {model["key"]: model for model in document["models"]}
    assert by_key["deepseek-v4-flash"]["status"] == "failing"

    # Cause/Fix attached to the failing model by exact job id + test file; the
    # closed fix PR stays in the data (the page hides closed fixes).
    flash_cf = by_key["deepseek-v4-flash"]["cause_fix"]
    assert flash_cf["available"] is True and flash_cf["pending"] is False
    assert flash_cf["mapped"] is True
    assert [problem["id"] for problem in flash_cf["problems"]] == ["Rtest0001", "Rtest0002"]
    p1 = flash_cf["problems"][0]
    assert p1["mapped_by"] == ["job_id", "test_file"]
    assert p1["job_ids"] == ["5"]
    assert p1["test_files"] == [
        "test/registered/npu/performance/deepseek_v4_flash/test_npu_deepseek_v4_flash_sample.py"
    ]
    assert [pr["number"] for pr in p1["cause_prs"]] == [9002]
    assert [pr["number"] for pr in p1["fix_prs"]] == [9001, 9003]
    assert (p1["fix_prs"][1]["state"], p1["fix_prs"][1]["kind"]) == ("closed", "fix")
    p2 = flash_cf["problems"][1]
    assert p2["mapped_by"] == ["test_file"]
    assert p2["cause_prs"] == [] and p2["fix_prs"] == []
    assert flash_cf["note"] is None
    flash_job5 = next(job for job in by_key["deepseek-v4-flash"]["ci"]["jobs"] if job["job_id"] == 5)
    assert flash_job5["cause_fix"]["problems"][0]["id"] == "Rtest0001"
    assert [pr["number"] for pr in flash_job5["cause_fix"]["cause_prs"]] == [9002]
    assert [pr["number"] for pr in flash_job5["cause_fix"]["fix_prs"]] == [9001, 9003]
    # Models with no mapped problem get an explicit empty block (never invented).
    for key in ("deepseek-v4-pro", "glm-5.3", "kimi-k3", "qwen3-8b"):
        empty = by_key[key]["cause_fix"]
        assert empty["available"] is True and empty["pending"] is False
        assert empty["mapped"] is False and empty["problems"] == []
        assert empty["cause_prs"] == [] and empty["fix_prs"] == []
        assert "No CI Monitor report problem maps to this model" in empty["note"]
    # Shared-only/non-failing models do not get a fake cause/fix.
    assert all(job["cause_fix"] is None for job in by_key["deepseek-v4-pro"]["ci"]["jobs"])
    assert by_key["deepseek-v4.1-flash"]["status"] == "passing"
    assert by_key["deepseek-v4-pro"]["status"] == "passing"
    assert by_key["glm-5.3-flash"]["status"] == "passing"
    assert by_key["glm-5.2"]["status"] == "shared_only"
    assert by_key["glm-5-top64-pruned"]["status"] == "shared_only"
    assert by_key["kimi-k3"]["status"] == "not_scheduled"
    # Exact multi-node case matching: the Pro case and the GLM-5.3 Flash case are
    # separate jobs in the same suite and are not cross-counted.
    pro_jobs = by_key["deepseek-v4-pro"]["ci"]["jobs"]
    assert [(job["suite"], job["case"], job["verdict"], job["hardware"]) for job in pro_jobs] == [
        ("multi-node-poc", "deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa", "passing", "a3")
    ]
    flash_jobs = by_key["glm-5.3-flash"]["ci"]["jobs"]
    assert [(job["case"], job["verdict"], job["hardware"]) for job in flash_jobs] == [
        ("glm_5_3_flash_w8a8_1p1d_16p_gpqa", "passing", "a3")
    ]
    # PR attribution: base-only vs variant, multi-model, revert, zero, hidden leak.
    def prs_of(key: str) -> dict:
        block = by_key[key]["prs"]
        assert {"total", "merged", "open", "items", "available", "pending"} <= set(block)
        assert block["available"] is True and block["pending"] is False
        assert block["total"] == block["merged"] + block["open"] == len(block["items"])
        assert "denominator" not in block and "day0" not in block
        for item in block["items"]:
            assert set(item) == {
                "number", "title", "url", "state", "author", "merged_at",
                "created_at", "revert", "match", "matched_alias",
            }
        return block

    assert prs_of("deepseek-v4-flash")["items"][0]["number"] == 100
    assert {i["match"] for i in prs_of("deepseek-v4-flash")["items"]} == {"base"}
    assert prs_of("deepseek-v4-pro")["total"] == 1
    ds41 = prs_of("deepseek-v4.1-flash")
    assert (ds41["merged"], ds41["open"], ds41["total"]) == (1, 2, 3)
    assert {i["number"] for i in ds41["items"]} == {101, 201, 207}
    glm = prs_of("glm-5.3")
    assert {i["number"] for i in glm["items"]} == {103, 203}
    glm_flash = prs_of("glm-5.3-flash")
    assert {i["number"] for i in glm_flash["items"]} == {102, 103, 209}
    assert all(i["match"] == "variant" for i in glm_flash["items"])
    top64 = prs_of("glm-5-top64-pruned")
    assert (top64["merged"], top64["open"], top64["total"], top64["items"]) == (0, 0, 0, [])
    kimi = prs_of("kimi-k3")
    assert kimi["items"][0]["number"] == 104 and kimi["items"][0]["revert"] is True
    qwen27 = prs_of("qwen3.6-27b")
    assert {(i["number"], i["match"]) for i in qwen27["items"]} == {(105, "variant"), (202, "base")}
    qwen35b = prs_of("qwen3.6-35b-a3b")
    assert {(i["number"], i["match"]) for i in qwen35b["items"]} == {
        (105, "variant"), (202, "base"), (208, "variant"),
    }
    assert prs_of("qwen3.5-397b")["items"][0]["number"] == 202
    assert prs_of("qwen3-8b")["items"][0]["number"] == 204
    assert prs_of("moonshotai-moonlight-16b-a3b")["items"][0]["number"] == 106
    all_pr_numbers = {i["number"] for m in document["models"] for i in m["prs"]["items"]}
    assert 205 not in all_pr_numbers and 206 not in all_pr_numbers  # diffusion/hidden
    assert 101 not in {i["number"] for i in by_key["deepseek-v4-flash"]["prs"]["items"]}
    assert all(m["fields_status"]["prs"] == "confirmed" for m in document["models"])

    # P-11: required units are model+hardware; only the V4.1 fixture recipe
    # supplies required units (A3 passing, A5 missing); A2 is present but not
    # required here; no-recipe models remain not_required. No cell is pending.
    for model in document["models"]:
        assert [cell["hardware"] for cell in model["ci"]["hardware_matrix"]] == ["a2", "a3", "a5"]
        assert model["ci"]["required_cells_pending"] is False
        assert model["ci"]["required_cells_provisional"] is True
        assert model["ci"]["required_rule"] == "model_hw_p11"
        assert all(cell["status"] in {
            "passing", "failing", "missing", "shared_only", "not_required", "unknown"
        } for cell in model["ci"]["hardware_matrix"])
        assert all(cell["status"] != "pending" for cell in model["recipe"]["required_cells"])
    v41 = by_key["deepseek-v4.1-flash"]
    v41_cells = {cell["hardware"]: cell for cell in v41["ci"]["hardware_matrix"]}
    assert (v41_cells["a2"]["required"], v41_cells["a2"]["status"]) == (False, "not_required")
    assert (v41_cells["a3"]["required"], v41_cells["a3"]["status"], v41_cells["a3"]["covered"]) == (True, "passing", True)
    assert (v41_cells["a3"]["dedicated"], v41_cells["a3"]["shared"], v41_cells["a3"]["tests"]) == (1, 0, 1)
    assert {cell["quant"] for cell in v41_cells["a3"]["recipe_cells"]} == {"w8a8", "w4a8"}
    assert all({"quant", "strategy", "nodes", "variant", "verified"} <= set(cell) for cell in v41_cells["a3"]["recipe_cells"])
    assert (v41_cells["a5"]["required"], v41_cells["a5"]["status"], v41_cells["a5"]["covered"]) == (True, "missing", False)
    assert [cell["hardware"] for cell in v41["recipe"]["required_cells"]] == ["a3", "a5"]
    assert [job["suite"] for job in v41["ci"]["unknown_hardware_jobs"]] == ["extra-a-test-npu"]
    assert v41["recipe"]["required_status"] == "required"
    # GLM-5.2 shared-only model: no dedicated, no pass rate; A3 shared, A5 missing
    # only if required (no fixture recipe => not_required).
    glm52 = by_key["glm-5.2"]
    assert glm52["ci"]["pass_rate"] is None and glm52["ci"]["jobs_total"] == 0
    assert glm52["ci"]["jobs_observed"] == 0
    assert (glm52["ci"]["jobs"][0]["scope"], glm52["ci"]["jobs"][0]["hardware"]) == ("shared", "a3")
    flash = by_key["deepseek-v4-flash"]
    assert flash["ci"]["jobs_total"] == 1 and flash["ci"]["jobs_passed"] == 0
    flash_cells = {cell["hardware"]: cell for cell in flash["ci"]["hardware_matrix"]}
    assert (flash_cells["a3"]["dedicated"], flash_cells["a3"]["shared"]) == (1, 1)
    assert (flash_cells["a5"]["dedicated"], flash_cells["a5"]["shared"]) == (0, 1)
    assert by_key["deepseek-v4.1-flash"]["recipe"]["required_cells"]
    assert by_key["glm-5.3"]["recipe"]["status"] == "missing"
    assert by_key["glm-5.3"]["recipe"]["required_status"] == "no_recipe"
    assert by_key["qwen3-8b"]["recipe"]["status"] == "missing"
    assert by_key["qwen3-8b"]["ci"]["required_total"] == 0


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
