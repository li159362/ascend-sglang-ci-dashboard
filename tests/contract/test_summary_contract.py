"""Data-source contract for the Summary page.

The Summary page is a read-only view over JSON that four existing pages already
publish. This test pins that contract: no summary collector or API payload may
be added, and every API URL the Summary reads must belong to an existing page.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
STATIC_JS = WEB_DIR / "static" / "js"

# The only JSON the Summary page may read: four existing pages' endpoints.
SUMMARY_API = {
    "/api/coverage/overview.json",  # Coverage
    "/api/nightly-ci/status-days-7.json",  # Nightly CI (7-day window)
    "/api/day0/status.json",  # Day-0
    "/api/npu-prs/open.json",  # NPU PRs
    "/api/npu-prs/merged-trend.json",  # NPU PRs
    "/api/npu-prs/upstream.json",  # NPU PRs (optional background line)
}


def _js(name: str) -> str:
    return (STATIC_JS / name).read_text(encoding="utf-8")


def test_summary_reads_only_the_existing_four_pages_json() -> None:
    source = _js("summary.js") + "\n" + _js("summary-render.js")
    found = set(re.findall(r'["\'](/api/[^"\']+)["\']', source))
    assert found == SUMMARY_API, f"Summary API sources changed: {sorted(found)}"

    # Every endpoint is already loaded by its page's own controller.
    assert '"/api/coverage/overview.json"' in _js("coverage.js")
    assert "/api/nightly-ci/status-days-" in _js("nightly.js")
    # The Summary pins the same 7-day window the Nightly page publishes.
    assert '"/api/nightly-ci/status-days-7.json"' in source
    assert '"/api/day0/status.json"' in _js("day0.js")
    npu_prs = _js("npu-prs.js")
    for name in ("open.json", "merged-trend.json", "upstream.json"):
        assert name in npu_prs, name

    # No Summary collector, config or API payload was introduced.
    assert not (REPO_ROOT / "collector" / "summary").exists()
    assert not (REPO_ROOT / "config" / "summary.yml").exists()
    assert not (REPO_ROOT / "config" / "summary.yaml").exists()


def test_summary_template_is_amd_layout_with_local_assets() -> None:
    template = (WEB_DIR / "templates" / "summary.html").read_text(encoding="utf-8")
    for marker in (
        "SGLang Ascend NPU CI Summary",
        'id="sum-header"',
        'id="sum-capture"',
        'id="sum-cards"',
        'id="sum-coverage"',
        'id="sum-nightly"',
        'id="sum-day0"',
        'id="sum-npu-prs"',
        'id="sum-attention-card"',
        "Needs attention",
        "Copy as image",
        "Open Coverage",
        "Open Nightly CI",
        "Open Day-0",
        "Open NPU PRs",
    ):
        assert marker in template, f"summary template missing {marker!r}"
    # AMD card order: Coverage, Nightly CI, Day-0, NPU PRs.
    order = [
        template.index(f'id="{card}"')
        for card in ("sum-coverage", "sum-nightly", "sum-day0", "sum-npu-prs")
    ]
    assert order == sorted(order)
    assert "{{ base_path }}/static/css/summary.css" in template
    assert "{{ base_path }}/static/js/summary.js" in template
    assert "http://" not in template and "https://" not in template
    assert "cdn" not in template.lower()


def test_summary_render_reads_existing_payload_shapes() -> None:
    source = _js("summary-render.js") + "\n" + _js("coverage-render.js")
    # Fields the four existing payloads already publish (no invented fields).
    for marker in (
        "backend_summary",
        "headline_pct",
        "npu_enabled_files",
        "cuda_enabled_files",
        "npu_registered_registrations",
        "npu_gap_files",
        "npu_excluded_files",
        "health",
        "daily",
        "workflows",
        "tests_total",
        "tests_passed",
        "jobs_failed",
        "jobs_skipped",
        "run_count",
        "runs",
        "conclusion",
        "suite",
        "by_status",
        "required_cells_detail",
        "shared_only",
        "models_provisional",
        "stats",
        "contributors",
        "by_day",
    ):
        assert marker in source, f"summary renderer no longer reads existing field {marker!r}"
