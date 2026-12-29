"""Contract tests for the published ``api/npu-prs/`` documents.

These tests drive the real collector service against the in-memory fake GitHub
in ``tests/unit/npu_prs/fixtures.py`` and check the published files against
``docs/design/02-data-contracts.md`` §5 and §8.2 plus the confirmed business
rules (label:npu only, 1-year window, Shanghai merged dates, open snapshot
including draft/bot, closed-unmerged excluded, one PR counted once, upstream
background line unfiltered and re-bucketed to Shanghai days, sections pending).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from collector.common.timeutil import parse_utc
from tests.unit.npu_prs.fixtures import (
    END,
    HISTORY_DAYS,
    NOW,
    START,
    WINDOW_DAYS,
    api_dir,
    run_collect,
)
from tests.unit.npu_prs.support import server_error

PR_FIELDS = [
    "number",
    "repo",
    "title",
    "author",
    "url",
    "state",
    "draft",
    "created_at",
    "merged_at",
    "closed_at",
    "updated_at",
    "labels",
    "criteria",
    "sections",
    "coauthors",
    "reviewers",
    "merged_by",
]
WARNING_FIELDS = ["code", "message", "source", "at"]
ENVELOPE_FIELDS = [
    "schema_version",
    "generated_at",
    "timezone",
    "source",
    "degraded",
    "warnings",
]
MERGED_WARNING_CODES = {"NPU_PR_BUCKET_FAILED", "NPU_PR_BUCKET_CAP"}
OPEN_WARNING_CODES = {"OPEN_FETCH_FAILED", "OPEN_CAP"}
UPSTREAM_WARNING_CODES = {"UPSTREAM_DAY_FAILED", "UPSTREAM_DAY_CAP"}


def load(tmp_path: Path, name: str) -> dict[str, Any]:
    return json.loads((api_dir(tmp_path) / name).read_text(encoding="utf-8"))


def assert_envelope(doc: dict[str, Any], *, repo: str = "sgl-project/sglang") -> None:
    for field in ENVELOPE_FIELDS:
        assert field in doc, f"missing envelope field {field}"
    assert doc["schema_version"] == "0.1"
    assert isinstance(doc["generated_at"], str) and doc["generated_at"].endswith("Z")
    assert parse_utc(doc["generated_at"]).tzinfo is not None
    assert doc["timezone"] == "Asia/Shanghai"
    assert doc["source"] == {
        "repo": repo,
        "commit": "",
        "collected_by": "collector-cli",
    }
    assert isinstance(doc["degraded"], bool)
    assert isinstance(doc["warnings"], list)
    for warning in doc["warnings"]:
        assert list(warning) == WARNING_FIELDS
        assert isinstance(warning["code"], str) and warning["code"]
        assert isinstance(warning["message"], str) and warning["message"]
        assert isinstance(warning["source"], str) and warning["source"]
        assert warning["at"] == doc["generated_at"]
    assert doc["degraded"] is bool(doc["warnings"])


@pytest.fixture(scope="module")
def happy(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    tmp_path = tmp_path_factory.mktemp("npu_prs_contract")
    summary, _, _ = run_collect(tmp_path)
    return {
        "tmp": tmp_path,
        "summary": summary,
        "merged": load(tmp_path, "merged-trend.json"),
        "open": load(tmp_path, "open.json"),
        "upstream": load(tmp_path, "upstream.json"),
    }


# --- merged-trend.json ------------------------------------------------------


def test_merged_trend_envelope_and_window_contract(happy) -> None:
    doc = happy["merged"]
    assert_envelope(doc)
    assert doc["generated_at"] == "2026-12-24T13:00:00Z"
    assert doc["version"] == 1
    assert doc["days"] == HISTORY_DAYS == WINDOW_DAYS
    assert doc["base"] == "main"
    assert doc["start"] == START and doc["end"] == END
    assert doc["covered_from"] == START
    assert doc["coverage"] == {
        "complete": True,
        "gap_dates": [],
        "covered_days": WINDOW_DAYS,
        "total_days": WINDOW_DAYS,
    }
    assert doc["degraded"] is False and doc["warnings"] == []


def test_merged_trend_config_rules_sections_and_pending_are_explicit(happy) -> None:
    doc = happy["merged"]
    config = doc["config"]
    assert config["repos"] == ["sgl-project/sglang"]
    assert config["inclusion"] == {
        "labels": ["npu"],
        "title_regex": [],
        "authors": [],
        "mode": "label",
    }
    assert config["sections_version"] == "pending"
    assert config["window_definition"] == "merged_at date in timezone"
    assert config["timezone"] == "Asia/Shanghai"
    assert config["bucket"] == "month"
    assert config["upstream_enabled"] is True
    rules = doc["rules"]["sections"]
    assert rules["status"] == "pending"
    assert rules["version"] is None
    assert isinstance(rules["pending_reason"], str) and rules["pending_reason"]
    # Sections pending: empty section list, every PR uncategorized, no invented
    # AMD-style sections.
    assert doc["sections"] == []
    assert doc["stats"]["by_section"] == [
        {"id": "uncategorized", "label": "Uncategorized", "count": len(doc["npu_prs"])}
    ]
    pending = doc["pending"]
    assert [entry["id"] for entry in pending] == ["repo_scope", "sections", "run_ci_npu_extra"]
    assert all(entry["status"] == "pending" and entry["note"] for entry in pending)
    # Pending rules are not a failure: nothing is degraded.
    assert doc["degraded"] is False


def test_merged_trend_npu_pr_records_match_contract_and_confirmed_rules(happy) -> None:
    doc = happy["merged"]
    prs = doc["npu_prs"]
    assert [pr["number"] for pr in prs] == [1009, 1004, 1003, 1002, 1001]
    assert len({pr["number"] for pr in prs}) == len(prs), "one PR counted once"
    for pr in prs:
        assert list(pr) == PR_FIELDS
        assert pr["state"] == "merged"
        assert pr["repo"] == "sgl-project/sglang"
        assert pr["url"] == f"https://github.com/sgl-project/sglang/pull/{pr['number']}"
        assert pr["merged_at"] is not None
        assert pr["criteria"] == ["label:npu"]
        assert pr["sections"] == []
        assert "npu" in [label.casefold() for label in pr["labels"]]
        assert isinstance(pr["draft"], bool)
        assert pr["author"] and isinstance(pr["author"], str)
        assert pr["title"] and isinstance(pr["title"], str)
        assert pr["created_at"] and pr["created_at"].endswith("Z")
        assert pr["closed_at"] is not None
        assert pr["updated_at"] and pr["updated_at"].endswith("Z")
        assert isinstance(pr["coauthors"], list)
        assert isinstance(pr["reviewers"], list)
        assert isinstance(pr["merged_by"], str) and pr["merged_by"]
        # Merged date in Asia/Shanghai is inside [start, end].
        local_day = pr["merged_at"][:10]
        local_day = _shanghai_day(pr["merged_at"])
        assert START <= local_day <= END
    numbers = {pr["number"] for pr in prs}
    # run-ci-npu-extra only is never included; closed-unmerged is not merged;
    # out-of-window PRs are excluded.
    assert 1005 not in numbers
    assert 1006 not in numbers
    assert 1007 not in numbers
    assert 1008 not in numbers
    # A PR carrying both labels is included once with the single criterion.
    both = next(pr for pr in prs if pr["number"] == 1002)
    assert "run-ci-npu-extra" in both["labels"]
    assert both["criteria"] == ["label:npu"]
    # merged_at is preserved verbatim (UTC Z) and matches the date bucket.
    heidi = next(pr for pr in prs if pr["number"] == 1009)
    assert heidi["merged_at"] == "2026-12-24T15:59:00Z"
    assert _shanghai_day(heidi["merged_at"]) == "2026-12-24"

    # K-07 roles: co-authors, reviewers and merger (AMD By Author columns) are
    # collected for merged PRs, sorted case-insensitively; an empty role is an
    # empty list (known none), never a fake 0 and never a placeholder.
    roles = {
        pr["number"]: (pr["coauthors"], pr["reviewers"], pr["merged_by"])
        for pr in prs
    }
    assert roles[1001] == (["bob"], ["carol"], "alice")
    assert roles[1002] == (["alice"], ["dave", "maint"], "maint")
    assert roles[1003] == ([], ["alice"], "maint")
    assert roles[1004] == (["dave"], ["carol", "maint"], "maint")
    assert roles[1009] == ([], [], "heidi")
    # The Search item's updated_at is preserved (not the role fetch time).
    assert next(pr for pr in prs if pr["number"] == 1004)["updated_at"] == "2026-12-24T13:00:00Z"
    metadata = doc["role_metadata"]
    assert metadata["source"] == "injected"
    assert metadata["available"] is True
    assert metadata["prs_total"] == len(prs) == 5
    assert metadata["failed"] == 0 and metadata["cache_hits"] == 0
    assert metadata["fetched"] == 5
    assert metadata["truncated"] == 0
    assert doc["degraded"] is False
    assert summary_roles(happy)["prs_total"] == 5


def test_merged_trend_stats_are_recomputable_from_npu_prs_and_coverage(happy) -> None:
    doc = happy["merged"]
    prs = doc["npu_prs"]
    stats = doc["stats"]
    covered = {
        day
        for day in (f"2026-11-{d:02d}" for d in range(20, 31))
    } | {f"2026-12-{d:02d}" for d in range(1, 25)}
    assert set(stats["by_day"]) == covered
    assert list(stats["by_day"]) == sorted(stats["by_day"])
    assert all(isinstance(value, int) for value in stats["by_day"].values())
    recomputed = {day: 0 for day in covered}
    for pr in prs:
        recomputed[_shanghai_day(pr["merged_at"])] += 1
    assert stats["by_day"] == recomputed
    assert stats["total"] == len(prs) == 5
    assert stats["by_repo"] == {"sgl-project/sglang": len(prs)}
    assert stats["contributors"] == len(stats["by_author"])
    assert sum(entry["count"] for entry in stats["by_author"]) == len(prs)
    assert [entry["count"] for entry in stats["by_author"]] == sorted(
        (entry["count"] for entry in stats["by_author"]), reverse=True
    )
    assert doc["npu_authors"] == sorted(
        {pr["author"] for pr in prs}, key=lambda login: (login.casefold(), login)
    )
    buckets = doc["search_coverage"]["buckets"]
    assert doc["search_coverage"]["bucket"] == "month"
    assert [bucket["status"] for bucket in buckets] == ["ok", "ok"]
    assert sum(bucket["total_count"] for bucket in buckets) >= len(prs)
    assert doc["search_coverage"]["failed_buckets"] == []


# --- open.json --------------------------------------------------------------


def test_open_snapshot_contract_includes_open_draft_bot_only(happy) -> None:
    doc = happy["open"]
    assert_envelope(doc)
    assert doc["available"] is True
    assert doc["repos"] == ["sgl-project/sglang"]
    assert doc["sections"] == []
    assert doc["rules"]["sections"]["status"] == "pending"
    assert doc["config"]["sections_version"] == "pending"
    assert [entry["id"] for entry in doc["pending"]] == [
        "repo_scope",
        "sections",
        "run_ci_npu_extra",
    ]
    prs = doc["open_prs"]
    assert [pr["number"] for pr in prs] == [2003, 2002, 2001]
    for pr in prs:
        assert list(pr) == PR_FIELDS
        assert pr["state"] == "open"
        assert pr["merged_at"] is None
        assert pr["closed_at"] is None
        assert pr["criteria"] == ["label:npu"]
        assert pr["sections"] == []
        assert pr["created_at"] and pr["created_at"].endswith("Z")
        assert pr["updated_at"] and pr["updated_at"].endswith("Z")
        assert pr["coauthors"] is None and pr["reviewers"] is None and pr["merged_by"] is None
        assert isinstance(pr["draft"], bool)
        assert pr["url"] == f"https://github.com/sgl-project/sglang/pull/{pr['number']}"
    numbers = {pr["number"] for pr in prs}
    assert 2004 not in numbers  # run-ci-npu-extra only
    assert 2005 not in numbers  # closed-unmerged is not open
    assert 2006 not in numbers  # merged is not open
    assert 2007 not in numbers  # no label:npu
    by_number = {pr["number"]: pr for pr in prs}
    assert by_number[2002]["draft"] is True
    assert by_number[2003]["author"] == "sglang-ci-bot"
    # Updated (updated_at) is real for the open snapshot: 2001/2002/2003 were
    # updated on different days and keep the Search item's timestamp.
    assert by_number[2001]["updated_at"] == "2026-12-23T00:00:00Z"
    assert by_number[2002]["updated_at"] == "2026-12-22T00:00:00Z"
    assert by_number[2003]["updated_at"] == "2026-12-24T01:00:00Z"
    stats = doc["stats"]
    assert stats["total"] == len(prs) == 3
    assert sum(entry["count"] for entry in stats["by_author"]) == 3
    assert stats["by_section"] == [
        {"id": "uncategorized", "label": "Uncategorized", "count": 3}
    ]
    assert stats["by_repo"] == {"sgl-project/sglang": 3}
    assert doc["coverage"] == {
        "complete": True,
        "expected_total": 3,
        "fetched_total": 3,
        "normalized_total": 3,
    }


# --- upstream.json ----------------------------------------------------------


def test_upstream_background_line_contract_and_unfiltered_counts(happy) -> None:
    doc = happy["upstream"]
    assert_envelope(doc)
    assert doc["repo"] == "sgl-project/sglang"
    assert doc["window"] == {"start": START, "end": END, "days": WINDOW_DAYS}
    assert doc["covered_from"] == START
    assert doc["coverage"] == {
        "complete": True,
        "gap_dates": [],
        "covered_days": WINDOW_DAYS,
        "total_days": WINDOW_DAYS,
    }
    by_day = doc["by_day"]
    assert len(by_day) == WINDOW_DAYS
    assert list(by_day) == sorted(by_day)
    assert set(by_day) == {
        day for day in (f"2026-11-{d:02d}" for d in range(20, 31))
    } | {f"2026-12-{d:02d}" for d in range(1, 25)}
    assert by_day["2026-11-20"] == 1
    assert by_day["2026-12-01"] == 1
    assert by_day["2026-12-02"] == 1
    assert by_day["2026-12-24"] == 1
    assert sum(by_day.values()) == 4
    # by_day_utc mirrors raw merged:YYYY-MM-DD search days for auditing.
    by_day_utc = doc["by_day_utc"]
    assert len(by_day_utc) == WINDOW_DAYS
    assert by_day_utc["2026-12-01"] == 2
    assert by_day_utc["2026-12-24"] == 2
    assert sum(by_day_utc.values()) == 5
    assert doc["search_coverage"] == {
        "from": "2026-11-19",
        "to": END,
        "covered_days": 36,
        "total_days": 36,
        "failed_days": [],
    }
    assert "merged:YYYY-MM-DD" in doc["method"]
    assert "Asia/Shanghai" in doc["method"]
    assert doc["degraded"] is False and doc["warnings"] == []


# --- failures / gaps --------------------------------------------------------


def test_bucket_failure_contract_is_a_gap_with_warning_and_no_zero_fill(tmp_path) -> None:
    def fail(query, params):
        if "label:npu" in query and "is:merged" in query and "merged:2026-11-30..2026-12-24" in query:
            return server_error(502)
        return None

    summary, _, _ = run_collect(
        tmp_path, fail=fail, client_kwargs={"max_retries": 1, "backoff_base": 1.0}
    )
    merged = load(tmp_path, "merged-trend.json")
    assert_envelope(merged)
    assert merged["degraded"] is True
    assert len(merged["warnings"]) == 1
    warning = merged["warnings"][0]
    assert warning["code"] in MERGED_WARNING_CODES
    assert warning["source"] == "merged-trend"
    coverage = merged["coverage"]
    assert coverage["complete"] is False
    assert coverage["gap_dates"] == [f"2026-12-{d:02d}" for d in range(1, 25)]
    assert coverage["covered_days"] + len(coverage["gap_dates"]) == WINDOW_DAYS
    # Uncovered dates are absent from by_day (not zero-filled) and the PR list
    # only contains merges from covered dates.
    assert not set(coverage["gap_dates"]) & set(merged["stats"]["by_day"])
    assert set(merged["stats"]["by_day"]) == {
        f"2026-11-{d:02d}" for d in range(20, 31)
    }
    for pr in merged["npu_prs"]:
        assert _shanghai_day(pr["merged_at"]) in merged["stats"]["by_day"]
    assert merged["covered_from"] == "2026-11-20"
    assert merged["search_coverage"]["failed_buckets"][0]["local_start"] == "2026-12-01"
    # Other files stay healthy and independent.
    assert load(tmp_path, "open.json")["degraded"] is False
    assert load(tmp_path, "upstream.json")["degraded"] is False
    assert summary["degraded"] is True
    assert [entry["code"] for entry in summary["warnings"]] == [warning["code"]]


def test_upstream_day_failure_contract_marks_local_gaps(tmp_path) -> None:
    def fail(query, params):
        if query.endswith("merged:2026-12-23"):
            return server_error(502)
        return None

    run_collect(tmp_path, fail=fail, client_kwargs={"max_retries": 1, "backoff_base": 1.0})
    upstream = load(tmp_path, "upstream.json")
    assert_envelope(upstream)
    assert upstream["degraded"] is True
    warning = upstream["warnings"][0]
    assert warning["code"] in UPSTREAM_WARNING_CODES
    assert warning["source"] == "upstream"
    assert upstream["coverage"]["complete"] is False
    assert upstream["coverage"]["gap_dates"] == ["2026-12-23", "2026-12-24"]
    assert "2026-12-23" not in upstream["by_day"]
    assert "2026-12-24" not in upstream["by_day"]
    assert set(upstream["by_day"]).isdisjoint(upstream["coverage"]["gap_dates"])
    assert upstream["search_coverage"]["failed_days"] == ["2026-12-23"]
    assert upstream["search_coverage"]["covered_days"] == 35
    assert upstream["search_coverage"]["total_days"] == 36
    assert load(tmp_path, "merged-trend.json")["degraded"] is False


def test_open_failure_contract_is_unavailable_not_zero(tmp_path) -> None:
    def fail(query, params):
        if "is:open" in query:
            return server_error(503)
        return None

    run_collect(tmp_path, fail=fail, client_kwargs={"max_retries": 1, "backoff_base": 1.0})
    doc = load(tmp_path, "open.json")
    assert_envelope(doc)
    assert doc["available"] is False
    assert doc["stats"]["total"] is None
    assert doc["open_prs"] == []
    assert doc["coverage"]["complete"] is False
    assert doc["degraded"] is True
    assert doc["warnings"][0]["code"] in OPEN_WARNING_CODES
    assert doc["warnings"][0]["source"] == "open"
    assert load(tmp_path, "merged-trend.json")["degraded"] is False


def test_role_fetch_failure_is_honest_null_plus_one_warning(tmp_path) -> None:
    def roles_fail(number: int):
        if number == 1002:
            return "HTTP 502 from role metadata"
        return None

    summary, _, _ = run_collect(tmp_path, roles_fail=roles_fail)
    merged = load(tmp_path, "merged-trend.json")
    assert_envelope(merged)
    assert merged["degraded"] is True
    warning = next(w for w in merged["warnings"] if w["code"] == "NPU_PR_ROLES_FAILED")
    assert warning["source"] == "roles"
    assert "1 of 5" in warning["message"]
    by_number = {pr["number"]: pr for pr in merged["npu_prs"]}
    # The failed PR keeps null roles (rendered as —, never a fake 0); the
    # others keep their real role data.
    assert by_number[1002]["coauthors"] is None
    assert by_number[1002]["reviewers"] is None
    assert by_number[1002]["merged_by"] is None
    assert by_number[1001]["coauthors"] == ["bob"]
    assert by_number[1003]["reviewers"] == ["alice"]
    metadata = merged["role_metadata"]
    assert metadata["available"] is False
    assert metadata["failed"] == 1 and metadata["fetched"] == 4
    assert metadata["errors"] == [{"number": 1002, "error": "HTTP 502 from role metadata"}]
    assert summary["roles"]["failed"] == 1
    # Only merged-trend carries the role warning; open/upstream stay healthy.
    assert load(tmp_path, "open.json")["degraded"] is False
    assert load(tmp_path, "upstream.json")["degraded"] is False


def test_no_nvidia_or_amd_content_in_published_documents(happy) -> None:
    for name in ("merged-trend.json", "open.json", "upstream.json"):
        text = (api_dir(happy["tmp"]) / name).read_text(encoding="utf-8").lower()
        assert "nvidia" not in text, name
        assert "rocm" not in text, name
        assert "aiter" not in text, name
        # No external URLs are embedded other than GitHub PR links.
        assert "cdn" not in text, name


# --- helpers ----------------------------------------------------------------


def summary_roles(happy) -> dict[str, Any]:
    return happy["summary"]["roles"]


def _shanghai_day(iso: str) -> str:
    from collector.common.timeutil import SHANGHAI, local_date

    return local_date(parse_utc(iso), SHANGHAI).isoformat()
