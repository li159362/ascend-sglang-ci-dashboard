"""Contract tests for the Nightly CI AI-report static API.

Two sources are validated:

1. The committed sample fixtures under ``tests/fixtures/ai-report/`` — the
   contract-shaped 2026-12-27 dry-run report (4 test problems, ``prs: []``,
   ``board.authors: []``, no issue comments) plus its derived ``index.json``.
2. The live export under ``site/api/nightly-ci/ai-report/`` when present (the
   repo keeps ``site/`` untracked; root copies the real bot export there). It
   uses the real ``ai-report-<date>.json`` file name and may carry the bot's
   extra fields (``ask``, ``summary.failed_jobs``, ``history``, ``model``).
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest

from scripts.build_ai_report_index import (
    DEFAULT_SOURCE_ISSUE_REPO,
    build_index,
    check_index,
    check_report,
    collect_report_files,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "ai-report"
SITE_DIR = REPO_ROOT / "site" / "api" / "nightly-ci" / "ai-report"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REPORT_FILE_RES = (
    re.compile(r"^ai-report-(\d{4}-\d{2}-\d{2})\.json$"),
    re.compile(r"^(\d{4}-\d{2}-\d{2})\.json$"),
)


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def fixture_report() -> dict[str, Any]:
    return load(FIXTURE_DIR / "2026-12-27.json")


def fixture_index() -> dict[str, Any]:
    return load(FIXTURE_DIR / "index.json")


def report_files(directory: Path) -> list[Path]:
    paths = []
    for path in sorted(directory.iterdir()):
        if path.is_file() and any(pattern.fullmatch(path.name) for pattern in REPORT_FILE_RES):
            paths.append(path)
    return paths


# --- committed sample fixture -------------------------------------------------


def test_sample_report_matches_the_ai_report_contract() -> None:
    report = fixture_report()
    assert check_report(report, "2026-12-27") == []
    assert report["schema_version"] == "ai-report-v1"
    assert report["date"] == "2026-12-27"
    assert report["status"] == "RED"
    assert report["issue"] == {
        "number": 1,
        "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/1",
        "state": "open",
        "updated_at": "2026-12-28T11:30:00Z",
    }
    assert report["summary"] == {
        "problems": 4,
        "covered": 4,
        "test_problems": 4,
        "failing": 4,
    }
    assert report["tldr"] and all(isinstance(line, str) for line in report["tldr"])

    problems = report["problems"]
    assert len(problems) == 4
    assert [problem["id"] for problem in problems] == [
        "R26166e8d",
        "R6b87cc72",
        "R9bfccee5",
        "Rcd40d610",
    ]
    for problem in problems:
        assert problem["kind"] == "test"
        assert problem["status"] == "new"
        assert problem["confidence"] in {"LOW", "MEDIUM", "HIGH"}
        assert problem["hypothesis"] and problem["triage"]
        assert problem["tests"], problem["id"]
        assert problem["jobs"], problem["id"]
        assert problem["evidence"], problem["id"]
        for test in problem["tests"]:
            assert test["file"].startswith("test/registered/npu/")
            assert test["error"]
        for job in problem["jobs"]:
            assert isinstance(job["id"], int) and job["id"] > 0
            assert job["url"].startswith("https://github.com/sgl-project/sglang/actions/runs/")
            assert job["hardware"] == "a3"
        for evidence in problem["evidence"]:
            assert evidence.startswith("https://github.com/")

    # First report: honestly no suspect/fix PRs and no board authors.
    assert report["prs"] == []
    assert report["board"] == {"window": "latest report", "authors": []}
    assert report["issue_comments"] == []


def test_sample_index_contract_and_exporter_parity() -> None:
    index = fixture_index()
    assert set(index) == {
        "available",
        "generated_at",
        "dates",
        "latest",
        "source_issue_repo",
        "issues",
    }
    assert index["available"] is True
    assert index["dates"] == ["2026-12-27"]
    assert all(DATE_RE.match(date) for date in index["dates"])
    assert index["latest"] == "2026-12-27"
    assert index["latest"] in index["dates"]
    assert index["source_issue_repo"] == DEFAULT_SOURCE_ISSUE_REPO
    assert index["generated_at"].endswith("Z")
    assert len(index["issues"]) == 1
    issue = index["issues"][0]
    assert set(issue) == {"date", "number", "url", "status", "updated_at"}
    assert issue["date"] == "2026-12-27"
    assert issue["number"] == 1
    assert issue["url"] == "https://github.com/li159362/ascend-sglang-ci-bot/issues/1"
    assert issue["status"] == "open"
    assert issue["updated_at"] == "2026-12-28T11:30:00Z"

    # The index is exactly what the exporter derives from the dated report; no
    # PR/count data is duplicated into the index.
    assert build_index(FIXTURE_DIR, generated_at=index["generated_at"]) == index
    assert set(index).isdisjoint({"prs", "problems", "board", "tldr"})


def test_sample_is_honest_about_missing_prs_and_boards() -> None:
    report = fixture_report()
    assert report["prs"] == []
    assert report["board"]["authors"] == []
    # The report still carries the real problem evidence for the cards.
    assert {problem["id"] for problem in report["problems"]} == {
        "R26166e8d",
        "R6b87cc72",
        "R9bfccee5",
        "Rcd40d610",
    }
    # No fabricated PR/issue references inside the body strings.
    body = json.dumps(report, ensure_ascii=False)
    assert "pull/" not in body
    assert body.count("https://github.com/li159362/ascend-sglang-ci-bot/issues/") == 1


# --- real export (present locally; site/ is untracked) ------------------------


def test_live_site_export_is_contract_valid_and_indexed(tmp_path: Path) -> None:
    if not SITE_DIR.is_dir():
        pytest.skip("site/ is not checked in; the real AI-report export is copied at deploy time")
    files = report_files(SITE_DIR)
    assert files, "site AI-report directory has no dated report files"
    reports = collect_report_files(SITE_DIR)
    assert reports, "no valid AI reports found"
    dates = [date for date, _ in reports]
    assert dates == sorted(dates)

    index = load(SITE_DIR / "index.json")
    assert index["available"] is True
    assert index["source_issue_repo"] == DEFAULT_SOURCE_ISSUE_REPO
    assert index["dates"] and index["latest"] == index["dates"][0]
    assert all(DATE_RE.fullmatch(date) for date in index["dates"])
    assert all(DATE_RE.fullmatch(issue["date"]) for issue in index["issues"])

    # The live index agrees with what the exporter derives from the report
    # files (generated_at is allowed to differ; it is only a build timestamp).
    errors = check_index(SITE_DIR, SITE_DIR / "index.json")
    assert errors == [], errors

    # Every live report is well-formed and uses the real export's naming when
    # both names are present (a leftover sample cannot shadow it).
    for path in files:
        if path.name == "index.json":
            continue
        document = load(path)
        match = next(pattern.fullmatch(path.name) for pattern in REPORT_FILE_RES if pattern.fullmatch(path.name))
        date = match.group(1)
        assert check_report(document, date) == [], path.name
        assert isinstance(document["prs"], list)
        assert isinstance(document["board"]["authors"], list)
        assert isinstance(document["issue_comments"], list)
        assert isinstance(document["tldr"], list)
        assert document["problems"], path.name

    # If the first real report is present, its issue/date match the index. Its
    # PR/board lists may be empty (the first dry-run issue) or populated later
    # (the real issue gained a cause PR and a board author); either way the
    # dashboard renders only what the export lists and never invents entries.
    real = SITE_DIR / "ai-report-2026-12-27.json"
    if real.is_file():
        document = load(real)
        assert document["date"] == "2026-12-27"
        assert document["issue"]["number"] == 1
        assert document["issue"]["url"] == "https://github.com/li159362/ascend-sglang-ci-bot/issues/1"
        assert document["issue"]["state"] == "open"
        assert isinstance(document["prs"], list)
        assert isinstance(document["board"]["authors"], list)
        for pr in document["prs"]:
            assert pr["kind"] in {"cause", "exposed", "fix", "fix_candidate"}
            assert pr["url"].startswith("https://github.com/")
            assert isinstance(pr["number"], int) and pr["number"] > 0
        for author in document["board"]["authors"]:
            assert isinstance(author["author"], str) and author["author"]
            assert isinstance(author["causes"], list) and isinstance(author["fixes"], list)
        # The real export carries optional extras (ask, summary.failed_jobs,
        # history, model); the validator tolerates them and the page renders
        # ask when present. Nothing here is fabricated by the dashboard.
        assert isinstance(document["problems"], list) and document["problems"]
        for problem in document["problems"]:
            assert problem["jobs"] and problem["tests"] and problem["evidence"]
        issue = next(issue for issue in index["issues"] if issue["date"] == "2026-12-27")
        assert issue["number"] == document["issue"]["number"]
        assert issue["url"] == document["issue"]["url"]
        assert issue["status"] == document["issue"]["state"]
        assert issue["updated_at"] == document["issue"]["updated_at"]


def test_index_without_report_files_is_not_fabricated(tmp_path: Path) -> None:
    # A missing/empty reports directory produces available:false, never fake
    # dates or issues; the page then keeps its pending/empty state.
    empty = tmp_path / "empty"
    empty.mkdir()
    index = build_index(empty, generated_at="2026-12-28T00:00:00Z")
    assert index["available"] is False
    assert index["dates"] == []
    assert index["latest"] == ""
    assert index["issues"] == []


def test_check_report_checks_url_shapes_but_not_github_facts() -> None:
    report = copy.deepcopy(fixture_report())
    report["prs"] = [
        {
            "problem_id": "R26166e8d",
            "kind": "cause",
            "repo": "sgl-project/sglang",
            "number": 123,
            "url": "https://github.com/sgl-project/sglang/pull/123",
            "title": "A plausible but unverified PR",
            "author": "someone",
            "state": "open",
        }
    ]
    # A syntactically valid PR is accepted by the contract checker (it cannot
    # verify GitHub facts); the page only renders what the report says. This
    # test pins that a bogus URL shape is still rejected.
    assert check_report(report, "2026-12-27") == []
    report["prs"][0]["url"] = "javascript:alert(1)"
    errors = check_report(report, "2026-12-27")
    assert any("prs[0].url" in error for error in errors)
    report["prs"][0]["url"] = "https://github.com/sgl-project/sglang/pull/123"
    report["issue"]["url"] = "https://evil.test/issues/1"
    assert check_report(report, "2026-12-27") == []  # contract allows any https URL
    # ... and a non-http issue URL is rejected.
    report["issue"]["url"] = "javascript:alert(1)"
    assert any("issue.url" in error for error in check_report(report, "2026-12-27"))
