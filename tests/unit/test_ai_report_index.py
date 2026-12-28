"""Unit tests for the AI-report index exporter/checker (scripts/build_ai_report_index.py).

The real export uses ``ai-report-<date>.json``; the contract sample uses
``<date>.json``. The exporter accepts both, prefers the real name per date and
fails closed on malformed report files so a broken report cannot publish a
misleading index.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from scripts.build_ai_report_index import (
    DEFAULT_SOURCE_ISSUE_REPO,
    build_index,
    check_index,
    check_report,
    collect_report_files,
    main,
    write_index,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "ai-report"
SAMPLE_REPORT: dict[str, Any] = json.loads(
    (FIXTURE_DIR / "2026-12-27.json").read_text(encoding="utf-8")
)
SAMPLE_INDEX: dict[str, Any] = json.loads(
    (FIXTURE_DIR / "index.json").read_text(encoding="utf-8")
)
GENERATED_AT = "2026-12-28T11:30:00Z"


def clone_report(date: str = "2026-12-27", **changes: Any) -> dict[str, Any]:
    report = copy.deepcopy(SAMPLE_REPORT)
    report["date"] = date
    report.update(changes)
    return report


def write_report(directory: Path, report: dict[str, Any], name: str | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (name or f"{report['date']}.json")
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def real_export_shape() -> dict[str, Any]:
    """The first real export's extras: ask, failed_jobs, null function, history."""
    report = clone_report(
        generated_at="2026-12-28T13:55:44Z",
        model="deepseek/deepseek-v4-pro",
        ask=["Inspect the failing job logs.", "Bisect the range."],
        status="RED",
    )
    report["issue"] = {
        "number": 1,
        "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/1",
        "state": "open",
        "updated_at": "2026-12-28T13:55:44Z",
    }
    report["summary"] = {
        "problems": 4,
        "covered": 4,
        "test_problems": 4,
        "failed_jobs": 4,
        "target_run": 52134850847,
        "workflow": "nightly-test-npu.yml",
    }
    for problem in report["problems"]:
        problem["fix_note"] = None
        problem["notes_status"] = "first seen today"
        problem["history"] = {
            "last_pass_run": 51972598113,
            "first_fail_run": 52134850847,
            "occurrences": 1,
            "compare_url": "https://github.com/sgl-project/sglang/compare/a...b",
            "total_commits": 101,
        }
    report["problems"][2]["tests"][0]["function"] = None
    report["board"] = {"window": "report 2026-12-27", "authors": []}
    report["validation"] = {"errors": [], "warnings": [], "downgraded": [], "dropped": []}
    report["generated_by"] = "npu-ci-bot phase3"
    return report


# --- contract checks ---------------------------------------------------------


def test_sample_fixture_is_valid_and_the_exporter_reproduces_its_index() -> None:
    assert check_report(SAMPLE_REPORT, "2026-12-27") == []
    reports = collect_report_files(FIXTURE_DIR)
    assert [date for date, _ in reports] == ["2026-12-27"]
    built = build_index(FIXTURE_DIR, generated_at=GENERATED_AT)
    assert built == SAMPLE_INDEX
    assert built["available"] is True
    assert built["dates"] == ["2026-12-27"]
    assert built["latest"] == "2026-12-27"
    assert built["source_issue_repo"] == DEFAULT_SOURCE_ISSUE_REPO
    assert built["issues"] == [
        {
            "date": "2026-12-27",
            "number": 1,
            "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/1",
            "status": "open",
            "updated_at": "2026-12-28T11:30:00Z",
        }
    ]


def test_real_export_extras_are_accepted() -> None:
    report = real_export_shape()
    assert check_report(report, "2026-12-27") == []
    assert check_report(report, "2026-12-26") != []  # date must match filename


def test_issue_is_optional_but_validated_when_present() -> None:
    report = clone_report()
    report["issue"] = None
    assert check_report(report, "2026-12-27") == []
    report["issue"] = {"number": 0, "url": "ftp://example.test/1"}
    errors = check_report(report, "2026-12-27")
    assert any("issue.number" in error for error in errors)
    assert any("issue.url" in error for error in errors)


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (lambda r: r.update(schema_version="ai-report-v0"), "schema_version"),
        (lambda r: r.update(date="2026-12-26"), "does not match the filename"),
        (lambda r: r.pop("status"), "status must be a string"),
        (lambda r: r.update(tldr="not a list"), "tldr must be a list"),
        (lambda r: r.update(ask="not a list"), "ask must be a list"),
        (lambda r: r.update(summary={"problems": -1}), "summary.problems"),
        (lambda r: r.update(summary={"failed_jobs": "four"}), "summary.failed_jobs"),
        (lambda r: r["problems"][0].update(id=""), "problems[0].id"),
        (lambda r: r["problems"][1].update(id=r["problems"][0]["id"]), "duplicates"),
        (lambda r: r["problems"][0].update(hypothesis=None), "hypothesis must be a string"),
        (lambda r: r["problems"][0]["tests"][0].update(function=7), "tests[0].function"),
        (lambda r: r["problems"][0]["jobs"][0].update(url="/job/1"), "jobs[0].url"),
        (lambda r: r["problems"][0]["jobs"][0].update(url="javascript:alert(1)"), "jobs[0].url"),
        (lambda r: r["problems"][0].update(evidence=["javascript:alert(1)"]), "evidence"),
        (lambda r: r.update(prs=[{
            "problem_id": "R1", "kind": "suspect", "repo": "sgl-project/sglang", "number": 1,
            "url": "https://github.com/sgl-project/sglang/pull/1", "title": "t", "author": "a", "state": "open"
        }]), "prs[0].kind"),
        (lambda r: r.update(prs=[{
            "problem_id": "R1", "kind": "cause", "repo": "sgl-project/sglang", "number": 0,
            "url": "https://github.com/sgl-project/sglang/pull/1", "title": "t", "author": "a", "state": "open"
        }]), "prs[0].number"),
        (lambda r: r.update(prs=[{
            "problem_id": "R1", "kind": "cause", "repo": "sgl-project/sglang", "number": 1,
            "url": "javascript:alert(1)", "title": "t", "author": "a", "state": "open"
        }]), "prs[0].url"),
        (lambda r: r.update(board={"window": "latest report", "authors": [{"author": "", "causes": [], "fixes": []}]}), "board.authors[0].author"),
        (lambda r: r.update(board={"window": "latest report", "authors": [{"author": "a", "causes": [{"number": 1, "title": "t", "url": "javascript:alert(1)"}], "fixes": []}]}), "board.authors[0].causes[0].url"),
        (lambda r: r.update(issue_comments=[{"author": "a", "url": "javascript:alert(1)", "body": "b"}]), "issue_comments[0].url"),
    ],
)
def test_check_report_rejects_contract_violations(mutate, needle: str) -> None:
    report = clone_report()
    mutate(report)
    errors = check_report(report, "2026-12-27")
    assert errors, f"expected an error mentioning {needle!r}"
    assert any(needle in error for error in errors), errors


# --- file discovery and index building ---------------------------------------


def test_build_index_prefers_real_export_name_and_sorts_newest_first(tmp_path: Path) -> None:
    reports_dir = tmp_path / "ai-report"
    # The real export for 12/27 wins over a leftover 12/27 sample.
    write_report(reports_dir, real_export_shape(), "ai-report-2026-12-27.json")
    write_report(reports_dir, clone_report(), "2026-12-27.json")
    older = real_export_shape()
    older["date"] = "2026-12-26"
    older["issue"] = {
        "number": 9,
        "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/9",
        "state": "closed",
        "updated_at": "2026-12-27T13:55:44Z",
    }
    write_report(reports_dir, older, "ai-report-2026-12-26.json")
    (reports_dir / "index.json").write_text("{}", encoding="utf-8")
    (reports_dir / "notes.json").write_text("{}", encoding="utf-8")

    index = build_index(reports_dir, generated_at="2026-12-28T14:00:00Z")
    assert index == {
        "available": True,
        "generated_at": "2026-12-28T14:00:00Z",
        "dates": ["2026-12-27", "2026-12-26"],
        "latest": "2026-12-27",
        "source_issue_repo": "li159362/ascend-sglang-ci-bot",
        "issues": [
            {
                "date": "2026-12-27",
                "number": 1,
                "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/1",
                "status": "open",
                # 13:55:44 is the real export's updated_at, not the sample's 11:30.
                "updated_at": "2026-12-28T13:55:44Z",
            },
            {
                "date": "2026-12-26",
                "number": 9,
                "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/9",
                "status": "closed",
                "updated_at": "2026-12-27T13:55:44Z",
            },
        ],
    }
    assert DEFAULT_SOURCE_ISSUE_REPO == "li159362/ascend-sglang-ci-bot"


def test_build_index_handles_empty_directories_and_missing_issue(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    index = build_index(empty, generated_at="2026-12-28T00:00:00Z")
    assert index == {
        "available": False,
        "generated_at": "2026-12-28T00:00:00Z",
        "dates": [],
        "latest": "",
        "source_issue_repo": DEFAULT_SOURCE_ISSUE_REPO,
        "issues": [],
    }

    no_issue_dir = tmp_path / "no-issue"
    report = clone_report()
    report["issue"] = None
    write_report(no_issue_dir, report, "ai-report-2026-12-27.json")
    no_issue = build_index(no_issue_dir, generated_at="2026-12-28T00:00:00Z")
    assert no_issue["dates"] == ["2026-12-27"]
    assert no_issue["latest"] == "2026-12-27"
    assert no_issue["issues"] == []

    with pytest.raises(FileNotFoundError):
        build_index(tmp_path / "missing")


def test_collect_report_files_fails_closed_on_bad_json_or_contract(tmp_path: Path) -> None:
    reports_dir = tmp_path / "reports"
    reports_dir.mkdir()
    (reports_dir / "2026-12-27.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        collect_report_files(reports_dir)

    bad_dir = tmp_path / "bad"
    bad = clone_report()
    bad["prs"] = [
        {
            "problem_id": "R1",
            "kind": "suspect",
            "repo": "sgl-project/sglang",
            "number": 1,
            "url": "https://github.com/sgl-project/sglang/pull/1",
            "title": "t",
            "author": "a",
            "state": "open",
        }
    ]
    write_report(bad_dir, bad)
    with pytest.raises(ValueError, match="prs\\[0\\]\\.kind"):
        collect_report_files(bad_dir)
    with pytest.raises(FileNotFoundError):
        collect_report_files(FIXTURE_DIR / "missing")


def test_collect_report_files_ignores_unrelated_files(tmp_path: Path) -> None:
    reports_dir = tmp_path / "reports"
    write_report(reports_dir, clone_report(), "2026-12-27.json")
    (reports_dir / "index.json").write_text("{}", encoding="utf-8")
    (reports_dir / "notes.json").write_text("{}", encoding="utf-8")
    (reports_dir / "2026-12-27.json.bak").write_text("{}", encoding="utf-8")
    (reports_dir / "subdir").mkdir()
    reports = collect_report_files(reports_dir)
    assert [date for date, _ in reports] == ["2026-12-27"]


# --- write/check CLI ---------------------------------------------------------


def test_write_index_and_check_index_detect_drift(tmp_path: Path) -> None:
    reports_dir = tmp_path / "ai-report"
    write_report(reports_dir, real_export_shape(), "ai-report-2026-12-27.json")
    output = reports_dir / "index.json"
    index = build_index(reports_dir, generated_at="2026-12-28T14:00:00Z")
    assert write_index(index, output) == output
    assert output.read_text(encoding="utf-8").endswith("\n")
    assert check_index(reports_dir, output) == []

    # generated_at alone is not drift.
    drifted = {**index, "generated_at": "2026-12-29T00:00:00Z"}
    write_index(drifted, output)
    assert check_index(reports_dir, output) == []

    # A missing/extra date is drift.
    write_index({**index, "dates": [], "latest": ""}, output)
    errors = check_index(reports_dir, output)
    assert any("dates is out of date" in error for error in errors)
    assert any("latest is out of date" in error for error in errors)

    # Missing or invalid index files are reported, not ignored.
    output.unlink()
    assert "does not exist" in check_index(reports_dir, output)[0]
    output.write_text("{bad", encoding="utf-8")
    assert "not valid JSON" in check_index(reports_dir, output)[0]
    output.write_text("[]", encoding="utf-8")
    assert "must be a JSON object" in check_index(reports_dir, output)[0]


def test_cli_builds_and_checks_the_index(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    reports_dir = tmp_path / "ai-report"
    write_report(reports_dir, clone_report(), "ai-report-2026-12-27.json")
    output = reports_dir / "index.json"
    code = main(
        [
            "--dir",
            str(reports_dir),
            "--output",
            str(output),
            "--generated-at",
            "2026-12-28T11:30:00Z",
        ]
    )
    assert code == 0
    assert "1 report" in capsys.readouterr().out
    assert json.loads(output.read_text(encoding="utf-8"))["latest"] == "2026-12-27"

    assert main(["--dir", str(reports_dir), "--output", str(output), "--check"]) == 0
    assert "up to date" in capsys.readouterr().out

    output.write_text("{}", encoding="utf-8")
    assert main(["--dir", str(reports_dir), "--output", str(output), "--check"]) == 1
    assert "out of date" in capsys.readouterr().err

    # A broken report fails closed (exit 1) and prints the contract error.
    write_report(reports_dir, clone_report(tldr="bad"), "ai-report-2026-12-26.json")
    assert main(["--dir", str(reports_dir)]) == 1
    assert "tldr must be a list" in capsys.readouterr().err
