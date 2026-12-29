"""Tests for Day-0 CI-image selector metadata and Cause/Fix AI-report mapping."""

from __future__ import annotations

import json
from pathlib import Path

from collector.day0.ai_reports import (
    AI_REPORT_WARNING_CODE,
    attach_cause_fix,
    load_ai_reports,
)
from collector.day0.service import collect_day0
from tests.unit.day0.support import (
    DEEPSEEK_PATH,
    GLM_PATH,
    NOW,
    base_config,
    ci_job,
    model,
    write_fixture_data,
    write_prs_snapshot,
)

DEEPSEEK_MODEL = {
    "key": "deepseek-v4.1",
    "name": "DeepSeek-V4.1",
    "family": "DeepSeek",
    "variants": "Flash",
    "recipes": [DEEPSEEK_PATH],
    "ci": {"suites": ["ds-a3"]},
    "tests": {"aliases": ["deepseek-v4.1"]},
}
GLM_MODEL = {
    "key": "glm-5.1",
    "name": "GLM-5.1",
    "family": "GLM",
    "recipes": [GLM_PATH],
    "ci": {"suites": ["ds-a3"]},
}


def _run(tmp_path: Path, config, *, jobs=None, ai_reports_dir=None, prs=True):
    data = write_fixture_data(tmp_path)
    site = tmp_path / "site"
    if prs:
        write_prs_snapshot(site)
    return collect_day0(
        None,
        config,
        site,
        data,
        NOW,
        ci_jobs=jobs if jobs is not None else [],
        ai_reports_dir=ai_reports_dir if ai_reports_dir is not None else tmp_path / "no-ai-reports",
    )


def _report(date: str, problems: list[dict], prs: list[dict] | None = None) -> dict:
    return {
        "schema_version": "ai-report-v1",
        "date": date,
        "generated_at": f"{date}T12:00:00Z",
        "issue": {
            "number": 9,
            "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/9",
            "state": "open",
        },
        "status": "RED",
        "problems": problems,
        "prs": prs or [],
    }


def _write_reports(directory: Path, reports: list[dict], *, index: bool = True) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for report in reports:
        (directory / f"ai-report-{report['date']}.json").write_text(
            json.dumps(report, ensure_ascii=False), encoding="utf-8"
        )
    if index:
        dates = sorted({report["date"] for report in reports}, reverse=True)
        (directory / "index.json").write_text(
            json.dumps(
                {
                    "available": True,
                    "dates": dates,
                    "latest": dates[0] if dates else "",
                    "issues": [
                        {"date": date, "number": 9, "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/9"}
                        for date in dates
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )


def _problem(problem_id: str, *, jobs=None, tests=None) -> dict:
    return {
        "id": problem_id,
        "title": f"Problem {problem_id}",
        "kind": "test",
        "status": "new",
        "confidence": "LOW",
        "hypothesis": "hypothesis",
        "tests": tests or [],
        "jobs": jobs or [],
    }


def _pr(problem_id: str, number: int, *, kind="fix", state="open") -> dict:
    return {
        "problem_id": problem_id,
        "kind": kind,
        "repo": "sgl-project/sglang",
        "number": number,
        "url": f"https://github.com/sgl-project/sglang/pull/{number}",
        "title": f"PR {number}",
        "author": "tester",
        "state": state,
    }


# --- loading / normalization ------------------------------------------------


def test_missing_ai_reports_is_pending_without_warning(tmp_path: Path) -> None:
    source, warnings = load_ai_reports(
        tmp_path / "site", at="2026-12-24T13:30:00Z", ai_reports_dir=tmp_path / "absent"
    )
    assert warnings == []
    assert source["available"] is False and source["pending"] is True
    assert source["reports"] == [] and source["dates"] == []
    assert source["source_dir"].endswith("absent")


def test_loads_index_and_normalizes_reports_across_dates(tmp_path: Path) -> None:
    directory = tmp_path / "ai-reports"
    _write_reports(
        directory,
        [
            _report(
                "2026-12-23",
                [
                    _problem(
                        "R1",
                        jobs=[{"id": 5, "name": "job", "url": "https://example.test/job/5", "hardware": "a3"}],
                        tests=[{"file": "test\\registered\\npu\\a.py", "function": "f", "error": "e"}],
                    )
                ],
                [_pr("R1", 10, kind="cause", state="merged")],
            ),
            _report(
                "2026-12-24",
                [
                    _problem(
                        "R1",
                        jobs=[{"id": 6, "name": "job2", "url": "", "hardware": "a3"}],
                        tests=[],
                    )
                ],
                [_pr("R1", 11, kind="fix", state="open"), _pr("R1", 12, kind="fix", state="closed")],
            ),
        ],
    )
    source, warnings = load_ai_reports(
        tmp_path / "site", at="2026-12-24T13:30:00Z", ai_reports_dir=directory
    )
    assert warnings == []
    assert source["available"] is True and source["pending"] is False
    assert source["dates"] == ["2026-12-24", "2026-12-23"]
    assert source["reports"][0]["date"] == "2026-12-24"
    assert source["reports"][0]["issue_url"] == "https://github.com/li159362/ascend-sglang-ci-bot/issues/9"
    assert source["reports"][1]["problems"][0]["tests"][0]["file"] == "test/registered/npu/a.py"
    assert source["reports"][1]["problems"][0]["jobs"][0]["id"] == "5"


def test_malformed_or_missing_expected_reports_warn_and_stay_unavailable(tmp_path: Path) -> None:
    directory = tmp_path / "ai-reports"
    directory.mkdir()
    (directory / "index.json").write_text('{"dates":["2026-12-24","2026-12-23"]}', encoding="utf-8")
    (directory / "ai-report-2026-12-24.json").write_text("{not json", encoding="utf-8")
    source, warnings = load_ai_reports(tmp_path / "site", at="2026-12-24T13:30:00Z", ai_reports_dir=directory)
    assert source["available"] is False and source["pending"] is True
    assert [warning["code"] for warning in warnings] == [AI_REPORT_WARNING_CODE, AI_REPORT_WARNING_CODE]
    assert "could not be read" in warnings[0]["message"]
    assert "missing" in warnings[1]["message"]


# --- mapping rules ----------------------------------------------------------


def test_attach_cause_fix_maps_by_job_id_job_name_case_and_test_file(tmp_path: Path) -> None:
    directory = tmp_path / "ai-reports"
    _write_reports(
        directory,
        [
            _report(
                "2026-12-23",
                [
                    _problem(
                        "Rjob",
                        jobs=[{"id": 5, "name": "multi-node-poc (case-alpha, 16)", "hardware": "a3"}],
                    ),
                    _problem("Rcase", jobs=[{"id": 999, "name": "multi-node-poc (case-alpha, 16)", "hardware": "a3"}]),
                ],
                [_pr("Rjob", 10, kind="cause", state="merged")],
            ),
            _report(
                "2026-12-24",
                [
                    _problem("Rjob", jobs=[{"id": 5, "name": "job again"}], tests=[]),
                    _problem("Rtest", tests=[{"file": "test/registered/npu/alpha/test_a.py", "function": "f", "error": "e"}]),
                    _problem(
                        "Rboth",
                        jobs=[{"id": 7, "name": "multi-node-poc (case-beta)"}],
                        tests=[{"file": "test/registered/npu/beta/test_b.py"}],
                    ),
                    _problem("Runmapped", jobs=[{"id": 888, "name": "unknown (case-unknown)"}], tests=[{"file": "test/unknown.py"}]),
                ],
                [
                    _pr("Rjob", 11, kind="fix", state="open"),
                    _pr("Rjob", 12, kind="fix", state="closed"),
                    _pr("Rcase", 13, kind="fix", state="open"),
                    _pr("Rboth", 14, kind="cause", state="merged"),
                ],
            ),
        ],
    )
    source, warnings = load_ai_reports(tmp_path / "site", at="2026-12-24T13:30:00Z", ai_reports_dir=directory)
    assert warnings == []
    records = [
        {
            "key": "m1",
            "ci": {
                "jobs": [
                    {"job_id": 5, "case": "case-alpha", "scope": "model", "verdict": "failing"},
                    {"job_id": 8, "case": None, "scope": "model", "verdict": "passing"},
                ]
            },
            "tests": {"items": [{"path": "test/registered/npu/alpha/test_a.py"}]},
        },
        {
            "key": "m2",
            "ci": {"jobs": [{"job_id": 7, "case": "case-beta", "scope": "model", "verdict": "failing"}]},
            "tests": {"items": [{"path": "test/registered/npu/beta/test_b.py"}]},
        },
        {
            "key": "m3",
            "ci": {"jobs": [{"job_id": 9, "case": None, "scope": "model", "verdict": "passing"}]},
            "tests": {"items": []},
        },
    ]
    summary, attach_warnings = attach_cause_fix(records, source, at="2026-12-24T13:30:00Z")
    assert attach_warnings == []
    assert summary["available"] is True
    assert summary["problems_total"] == 5
    assert summary["problems_mapped"] == 4
    assert summary["problems_unmapped"] == 1
    assert summary["mapped_models"] == ["m1", "m2"]
    assert [p["id"] for p in summary["unmapped_problems"]] == ["Runmapped"]

    m1 = records[0]["cause_fix"]
    assert m1["mapped"] is True and m1["available"] is True and m1["pending"] is False
    assert [p["id"] for p in m1["problems"]] == ["Rjob", "Rtest", "Rcase"]
    by_id = {p["id"]: p for p in m1["problems"]}
    job_problem = by_id["Rjob"]
    assert job_problem["mapped_by"] == ["job_id"]
    assert job_problem["job_ids"] == ["5"]
    # The same problem id across two reports pools jobs/tests/PRs; both open and
    # closed fixes stay in the data (the page hides closed fixes).
    assert [pr["number"] for pr in job_problem["fix_prs"]] == [11, 12]
    assert [pr["number"] for pr in job_problem["cause_prs"]] == [10]
    assert by_id["Rcase"]["mapped_by"] == ["job_name_case"]
    assert by_id["Rcase"]["job_ids"] == ["5"]
    assert [pr["number"] for pr in by_id["Rcase"]["fix_prs"]] == [13]
    assert by_id["Rtest"]["mapped_by"] == ["test_file"]
    assert by_id["Rtest"]["test_files"] == ["test/registered/npu/alpha/test_a.py"]
    assert by_id["Rtest"]["job_ids"] == []
    job5 = records[0]["ci"]["jobs"][0]
    # Job rows carry exact-job-id mappings only; the same-case problem from
    # another run is model-level (mapped_by job_name_case), not painted on job 5.
    assert [p["id"] for p in job5["cause_fix"]["problems"]] == ["Rjob"]
    assert [pr["number"] for pr in job5["cause_fix"]["cause_prs"]] == [10]
    assert [pr["number"] for pr in job5["cause_fix"]["fix_prs"]] == [11, 12]
    assert records[0]["ci"]["jobs"][1]["cause_fix"] is None

    m2 = records[1]["cause_fix"]
    both = m2["problems"][0]
    assert both["id"] == "Rboth"
    assert both["mapped_by"] == ["job_id", "test_file"]
    assert both["job_ids"] == ["7"]
    assert both["test_files"] == ["test/registered/npu/beta/test_b.py"]
    assert [pr["number"] for pr in both["cause_prs"]] == [14]
    assert records[1]["ci"]["jobs"][0]["cause_fix"]["problems"][0]["id"] == "Rboth"

    m3 = records[2]["cause_fix"]
    assert m3["available"] is True and m3["mapped"] is False and m3["problems"] == []
    assert "No CI Monitor report problem maps to this model" in m3["note"]


# --- CI image selector ------------------------------------------------------


def test_ci_image_selector_uses_recipe_images_and_readiness(tmp_path: Path) -> None:
    config = base_config(
        [GLM_MODEL],
        required_cells_pending=False,
        required_rule="quant_cell_p09",
        models_provisional=True,
    )
    document = _run(tmp_path, config, jobs=[])
    ci = document["ci"]
    assert ci["source"] == "recipe"
    assert ci["selector_mode"] == "recipe_image_model_filter"
    assert ci["ci_image_mapping"] == "unavailable"
    assert ci["pending"] is False
    assert ci["models_with_image"] == 1
    assert ci["models_without_image"] == 0
    assert ci["images"] == [
        {
            "key": "a3:quay.io/ascend/sglang:main-cann9.2.0-a3",
            "hardware": "a3",
            "tag": "quay.io/ascend/sglang:main-cann9.2.0-a3",
            "label": "A3 · quay.io/ascend/sglang:main-cann9.2.0-a3",
            "source": "recipe",
            "models": ["glm-5.1"],
        }
    ]
    assert ci["readiness"]["a3"] == {
        "recipes_with_cells": 3,
        "recipes_with_image": 1,
        "recipes_missing_image": 2,
    }
    assert "are not recomputed per image" in ci["note"]
    assert "do not carry the Docker image" in ci["note"]
    assert document["modules"]["ci_images"] == {"status": "ready", "pending": []}
    assert document["rules"]["ci_images"]["model_filter"] is True
    assert document["rules"]["ci_images"]["ci_image_mapping"] == "unavailable"
    assert document["sources"]["ci_images_count"] == 1
    assert document["sources"]["models_with_recipe_image"] == 1
    assert document["sources"]["models_without_recipe_image"] == 0
    record = document["models"][0]
    assert record["recipe"]["image"]["a3"]["value"] == "quay.io/ascend/sglang:main-cann9.2.0-a3"
    assert record["recipe"]["image"]["a3"]["source"] == "recipe"


def test_ci_image_selector_is_pending_without_recipe_images_or_models(tmp_path: Path) -> None:
    config = base_config(
        [DEEPSEEK_MODEL],
        required_cells_pending=False,
        required_rule="quant_cell_p09",
        models_provisional=True,
    )
    document = _run(tmp_path, config, jobs=[])
    assert document["ci"]["images"] == []
    assert document["ci"]["pending"] is True
    assert document["ci"]["models_with_image"] == 0
    assert document["ci"]["models_without_image"] == 1
    assert "No matched model recipe declares an A3/A5 image" in document["ci"]["note"]
    assert document["modules"]["ci_images"] == {"status": "unavailable", "pending": []}
    assert document["sources"]["ci_images_count"] == 0

    pending = _run(tmp_path / "pending", base_config([], checkpoint_source_pending=True), jobs=[])
    assert pending["available"] is False
    assert pending["ci"]["images"] == [] and pending["ci"]["pending"] is True
    assert "Model list pending (P-01)" in pending["ci"]["note"]
    assert pending["modules"]["ci_images"] == {"status": "pending", "pending": []}
    assert pending["cause_fix"]["available"] is False and pending["cause_fix"]["pending"] is True
    assert pending["modules"]["cause_fix"] == {"status": "pending", "pending": []}


# --- service integration: Cause/Fix -----------------------------------------


def _service_report(tmp_path: Path, **overrides) -> Path:
    directory = tmp_path / "ai-reports"
    report = _report(
        "2026-12-24",
        [
            _problem(
                "Rjob",
                jobs=[{"id": 5, "name": "multi-node-poc (deepseek_v4_1_sample)", "hardware": "a3"}],
            ),
            _problem(
                "Rtest",
                tests=[
                    {
                        "file": "test/registered/npu/accuracy/deepseek_v4_1/test_npu_deepseek_v4_1_sample.py",
                        "function": "test_sample",
                        "error": "AssertionError",
                    }
                ],
            ),
        ],
        [_pr("Rjob", 10, kind="cause", state="merged"), _pr("Rjob", 11, kind="fix", state="open")],
    )
    report.update(overrides)
    _write_reports(directory, [report])
    return directory


def test_service_attaches_ai_report_cause_fix_and_exposes_summary(tmp_path: Path) -> None:
    reports = _service_report(tmp_path)
    config = base_config(
        [DEEPSEEK_MODEL],
        required_cells_pending=False,
        required_rule="quant_cell_p09",
        models_provisional=True,
    )
    document = _run(
        tmp_path, config, jobs=[ci_job("ds-a3", job_id=5, conclusion="failure")], ai_reports_dir=reports
    )
    record = document["models"][0]
    assert record["status"] == "failing"
    block = record["cause_fix"]
    assert block["available"] is True and block["pending"] is False and block["mapped"] is True
    assert [problem["id"] for problem in block["problems"]] == ["Rjob", "Rtest"]
    by_id = {problem["id"]: problem for problem in block["problems"]}
    assert by_id["Rjob"]["mapped_by"] == ["job_id"]
    assert by_id["Rjob"]["job_ids"] == ["5"]
    assert [pr["number"] for pr in by_id["Rjob"]["cause_prs"]] == [10]
    assert [pr["number"] for pr in by_id["Rjob"]["fix_prs"]] == [11]
    assert by_id["Rtest"]["mapped_by"] == ["test_file"]
    assert by_id["Rtest"]["cause_prs"] == []
    assert [pr["number"] for pr in block["fix_prs"]] == [11]
    assert [pr["number"] for pr in block["cause_prs"]] == [10]
    job = record["ci"]["jobs"][0]
    assert job["cause_fix"]["problems"][0]["id"] == "Rjob"
    assert [pr["number"] for pr in job["cause_fix"]["fix_prs"]] == [11]

    summary = document["cause_fix"]
    assert summary["available"] is True and summary["pending"] is False
    assert summary["problems_total"] == 2 and summary["problems_mapped"] == 2 and summary["problems_unmapped"] == 0
    assert summary["mapped_models"] == ["deepseek-v4.1"]
    assert summary["reports"][0]["date"] == "2026-12-24"
    assert summary["reports"][0]["status"] == "RED"
    assert summary["rules"]["model_name_text"] is False
    assert document["modules"]["cause_fix"] == {"status": "ready", "pending": []}
    assert document["rules"]["cause_fix"] == summary["rules"]
    assert document["sources"]["ai_reports_available"] is True
    assert document["sources"]["ai_reports_dates"] == ["2026-12-24"]
    assert document["sources"]["ai_reports_mapped_problems"] == 2
    assert document["degraded"] is False and document["warnings"] == []


def test_service_cause_fix_is_honest_pending_when_reports_absent_or_malformed(tmp_path: Path) -> None:
    config = base_config(
        [DEEPSEEK_MODEL],
        required_cells_pending=False,
        required_rule="quant_cell_p09",
        models_provisional=True,
    )
    jobs = [ci_job("ds-a3", job_id=5, conclusion="failure")]
    document = _run(tmp_path, config, jobs=jobs, ai_reports_dir=tmp_path / "no-ai-reports")
    block = document["models"][0]["cause_fix"]
    assert block["available"] is False and block["pending"] is True and block["mapped"] is False
    assert block["problems"] == [] and block["cause_prs"] == [] and block["fix_prs"] == []
    assert "source unavailable" in block["note"]
    assert document["cause_fix"]["available"] is False and document["cause_fix"]["pending"] is True
    assert document["cause_fix"]["problems_total"] == 0
    assert document["modules"]["cause_fix"] == {"status": "unavailable", "pending": []}
    assert document["degraded"] is False and document["warnings"] == []
    # The job row has no invented cause/fix mapping.
    assert document["models"][0]["ci"]["jobs"][0]["cause_fix"] is None

    bad = tmp_path / "bad-ai-reports"
    bad.mkdir()
    (bad / "ai-report-2026-12-24.json").write_text("{broken", encoding="utf-8")
    document2 = _run(tmp_path / "bad", config, jobs=jobs, ai_reports_dir=bad)
    assert document2["degraded"] is True
    assert [warning["code"] for warning in document2["warnings"]] == [AI_REPORT_WARNING_CODE]
    assert document2["models"][0]["cause_fix"]["pending"] is True
    assert document2["cause_fix"]["available"] is False


def test_service_does_not_match_by_free_text_model_name(tmp_path: Path) -> None:
    directory = tmp_path / "ai-reports"
    _write_reports(
        directory,
        [
            _report(
                "2026-12-24",
                [
                    _problem(
                        "Rnameonly",
                        jobs=[{"id": 123456, "name": "deepseek-v4.1 unrelated-job"}],
                        tests=[{"file": "test/registered/npu/accuracy/deepseek_v4_1/not_a_real_test.py"}],
                    )
                ],
            )
        ],
    )
    config = base_config(
        [DEEPSEEK_MODEL],
        required_cells_pending=False,
        required_rule="quant_cell_p09",
        models_provisional=True,
    )
    document = _run(
        tmp_path, config, jobs=[ci_job("ds-a3", job_id=5, conclusion="failure")], ai_reports_dir=directory
    )
    block = document["models"][0]["cause_fix"]
    assert block["mapped"] is False and block["problems"] == []
    assert document["cause_fix"]["problems_unmapped"] == 1
    assert document["cause_fix"]["mapped_models"] == []
    assert "No CI Monitor report problem maps to this model" in block["note"]
    assert document["models"][0]["ci"]["jobs"][0]["cause_fix"] is None
