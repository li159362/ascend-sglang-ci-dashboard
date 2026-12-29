"""Day-0 Cause/Fix attribution from the published CI Monitor AI reports.

The Nightly CI page consumes the bot's read-only CI Monitor daily reports
(``api/nightly-ci/ai-report/``; source files tracked under ``ai-reports/``):
each report lists ``problems`` with failing ``tests`` (file/function/error),
failing ``jobs`` (GitHub job id, name, url, hardware) and cause/fix ``prs``
keyed by ``problem_id``. This module maps those problems to the Day-0 model
records using only defensible, exact joins:

* **job id** — the report job's GitHub job id equals a model CI job's
  ``job_id`` (the strongest join; the same mapping the Nightly CI job table
  uses);
* **job name / case** — when the job id does not match, a multi-node matrix
  case name (``model.ci.jobs[].case``) appears verbatim in the report job's
  name (case names are unique per model configuration);
* **registered test file** — the report problem's test file path equals a
  registered NPU test path attributed to the model (``model.tests[].path``).

No free-text model-name or title-token guessing is performed. A problem that
does not match any model stays unmapped and is reported in the document's
``cause_fix`` summary; a model with no mapped problem gets an empty, explicit
block (never an invented PR or a fake count). Missing/unreadable reports are an
unavailable source (``pending``/empty), not a failure of Day-0 and never a
fabricated cause/fix. Only malformed report files that were expected produce a
warning.

The AI report schema is ``ai-report-v1``; like Nightly CI's
``nightly-ai-report.js``, report files are accepted as
``ai-report-<date>.json`` (real export) or ``<date>.json`` (contract sample),
and a published ``index.json`` is used when present (otherwise the directory is
scanned). All strings are kept as data; the Day-0 page escapes them and only
http(s) URLs become links.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

AI_REPORTS_SOURCE = "nightly-ci-ai-report"
AI_REPORT_WARNING_CODE = "AI_REPORT_PARSE_FAILED"
AI_REPORT_DIR = ("api", "nightly-ci", "ai-report")
DEFAULT_MAX_REPORTS = 60
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_REPORT_FILE_RE = re.compile(r"^ai-report-(\d{4}-\d{2}-\d{2})\.json$")
_PLAIN_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.json$")
_CAUSE_KINDS = {"cause", "exposed"}
_FIX_KINDS = {"fix", "fix_candidate"}
_ROLES = ("cause", "fix")


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _safe_url(value: Any) -> str:
    text = _text(value)
    return text if text.lower().startswith(("http://", "https://")) else ""


def _norm_path(value: Any) -> str:
    text = _text(value).replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list) else []


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def normalize_report(raw: Any, *, date_hint: str = "") -> dict[str, Any] | None:
    """Normalize one ``ai-report-v1`` document; returns None for non-objects."""
    if not isinstance(raw, Mapping):
        return None
    if raw.get("available") is False:
        return None
    raw_date = _text(raw.get("date"))
    date = raw_date if _DATE_RE.match(raw_date) else (date_hint if _DATE_RE.match(date_hint) else "")
    issue = raw.get("issue") if isinstance(raw.get("issue"), Mapping) else {}
    problems: list[dict[str, Any]] = []
    for item in _as_list(raw.get("problems")):
        if not isinstance(item, Mapping):
            continue
        problem_id = _text(item.get("id"))
        if not problem_id:
            continue
        tests: list[dict[str, Any]] = []
        for test in _as_list(item.get("tests")):
            if not isinstance(test, Mapping):
                continue
            file_path = _norm_path(test.get("file"))
            if not file_path:
                continue
            tests.append(
                {
                    "file": file_path,
                    "function": _text(test.get("function")),
                    "error": _text(test.get("error")),
                }
            )
        jobs: list[dict[str, Any]] = []
        for job in _as_list(item.get("jobs")):
            if not isinstance(job, Mapping):
                continue
            job_id = _as_int(job.get("id"))
            job_id_text = str(job_id) if job_id is not None else _text(job.get("id"))
            if not job_id_text:
                continue
            jobs.append(
                {
                    "id": job_id_text,
                    "name": _text(job.get("name")),
                    "url": _safe_url(job.get("url")),
                    "hardware": _text(job.get("hardware")),
                }
            )
        problems.append(
            {
                "id": problem_id,
                "title": _text(item.get("title")),
                "kind": _text(item.get("kind")),
                "status": _text(item.get("status")),
                "confidence": _text(item.get("confidence")),
                "hypothesis": _text(item.get("hypothesis")),
                "triage": _text(item.get("triage")),
                "fix_note": _text(item.get("fix_note")),
                "tests": tests,
                "jobs": jobs,
            }
        )
    prs: list[dict[str, Any]] = []
    for item in _as_list(raw.get("prs")):
        if not isinstance(item, Mapping):
            continue
        problem_id = _text(item.get("problem_id"))
        kind = _text(item.get("kind")).lower()
        if kind not in _CAUSE_KINDS | _FIX_KINDS:
            continue
        number = _as_int(item.get("number"))
        repo = _text(item.get("repo")) or "sgl-project/sglang"
        url = _safe_url(item.get("url"))
        if not url and number is not None:
            url = f"https://github.com/{repo}/pull/{number}"
        if number is None and not url:
            continue
        prs.append(
            {
                "problem_id": problem_id,
                "kind": kind,
                "repo": repo,
                "number": number,
                "url": url,
                "title": _text(item.get("title")),
                "author": _text(item.get("author")),
                "state": _text(item.get("state")).lower(),
                "confidence": _text(item.get("confidence")),
            }
        )
    return {
        "date": date,
        "generated_at": _text(raw.get("generated_at")),
        "status": _text(raw.get("status")),
        "issue_url": _safe_url(issue.get("url")),
        "issue_number": _as_int(issue.get("number")),
        "problems": problems,
        "prs": prs,
    }


def _dates_from_index(index: Any) -> tuple[list[str], dict[str, dict[str, Any]]]:
    if not isinstance(index, Mapping):
        return [], {}
    dates: set[str] = set()
    issues: dict[str, dict[str, Any]] = {}
    for item in _as_list(index.get("dates")):
        if isinstance(item, str) and _DATE_RE.match(item):
            dates.add(item)
    for item in _as_list(index.get("issues")):
        if not isinstance(item, Mapping):
            continue
        date = _text(item.get("date"))
        if not _DATE_RE.match(date):
            continue
        dates.add(date)
        issues[date] = {
            "number": _as_int(item.get("number")),
            "url": _safe_url(item.get("url")),
            "state": _text(item.get("state") or item.get("status")),
        }
    return sorted(dates), issues


def _scan_dates(directory: Path) -> dict[str, Path]:
    """date -> preferred report path (ai-report-<date>.json wins)."""
    found: dict[str, Path] = {}
    try:
        entries = sorted(directory.iterdir())
    except OSError:
        return found
    for entry in entries:
        if not entry.is_file():
            continue
        match = _REPORT_FILE_RE.match(entry.name)
        if match:
            found[match.group(1)] = entry
            continue
        match = _PLAIN_FILE_RE.match(entry.name)
        if match and match.group(1) not in found:
            found[match.group(1)] = entry
    return found


def _resolve_source_dir(
    site_dir: str | Path,
    explicit: str | Path | None,
) -> tuple[Path | None, str | None]:
    """Pick the AI-report directory.

    Explicit path wins (even when absent). Otherwise prefer the tracked
    repo-root ``ai-reports/`` source (the files build_site copies) when it has
    report content, so a local collector run does not read a stale site copy;
    fall back to the published ``site/api/nightly-ci/ai-report/`` copy, else
    the site path (possibly absent -> pending).
    """
    if explicit is not None:
        return Path(explicit), None
    repo_root = Path(__file__).resolve().parents[2]
    tracked = repo_root / "ai-reports"
    if tracked.is_dir() and ((tracked / "index.json").is_file() or _scan_dates(tracked)):
        return tracked, None
    site_path = Path(site_dir).joinpath(*AI_REPORT_DIR)
    if site_path.is_dir() and ((site_path / "index.json").is_file() or _scan_dates(site_path)):
        return site_path, None
    return site_path, None


def _issue_url_for(date: str, issues: Mapping[str, Mapping[str, Any]], report: Mapping[str, Any]) -> str:
    if report.get("issue_url"):
        return str(report["issue_url"])
    issue = issues.get(date) or {}
    return _safe_url(issue.get("url"))


def _load_reports(
    site_dir: str | Path,
    *,
    at: str,
    ai_reports_dir: str | Path | None,
    max_reports: int,
) -> tuple[list[dict[str, Any]], list[dict[str, str]], dict[str, Any]]:
    directory, error = _resolve_source_dir(site_dir, ai_reports_dir)
    warnings: list[dict[str, str]] = []
    source_info: dict[str, Any] = {
        "source": AI_REPORTS_SOURCE,
        "source_dir": str(directory) if directory is not None else None,
        "available": False,
        "pending": True,
        "dates": [],
        "issue_urls": {},
        "error": error,
    }
    if directory is None or not directory.is_dir():
        source_info["note"] = "CI Monitor AI report directory is not published"
        return [], warnings, source_info

    index_path = directory / "index.json"
    index_dates: list[str] = []
    index_issues: dict[str, dict[str, Any]] = {}
    if index_path.is_file():
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            warnings.append(
                {
                    "code": AI_REPORT_WARNING_CODE,
                    "message": f"CI Monitor AI report index could not be read at {index_path}: {exc}; falling back to report files.",
                    "source": str(index_path),
                    "at": at,
                }
            )
        else:
            index_dates, index_issues = _dates_from_index(index)
    scanned = _scan_dates(directory)
    dates = sorted(set(index_dates) | set(scanned), reverse=True)[: max(1, int(max_reports))]
    if not dates:
        source_info["note"] = "No CI Monitor AI report is published yet"
        return [], warnings, source_info

    reports: list[dict[str, Any]] = []
    for date in dates:
        path = directory / f"ai-report-{date}.json"
        if not path.is_file():
            path = directory / f"{date}.json"
        if not path.is_file():
            warnings.append(
                {
                    "code": AI_REPORT_WARNING_CODE,
                    "message": f"CI Monitor AI report for {date} is listed but {path.name} is missing.",
                    "source": str(path),
                    "at": at,
                }
            )
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            warnings.append(
                {
                    "code": AI_REPORT_WARNING_CODE,
                    "message": f"CI Monitor AI report {path.name} could not be read: {exc}",
                    "source": str(path),
                    "at": at,
                }
            )
            continue
        report = normalize_report(raw, date_hint=date)
        if report is None:
            warnings.append(
                {
                    "code": AI_REPORT_WARNING_CODE,
                    "message": f"CI Monitor AI report {path.name} is not a valid ai-report-v1 object.",
                    "source": str(path),
                    "at": at,
                }
            )
            continue
        if not report["date"]:
            report["date"] = date
        report["issue_url"] = _issue_url_for(date, index_issues, report)
        report["path"] = str(path)
        reports.append(report)

    if reports:
        source_info.update(
            {
                "available": True,
                "pending": False,
                "dates": [report["date"] for report in reports],
                "issue_urls": {
                    report["date"]: report["issue_url"]
                    for report in reports
                    if report.get("issue_url")
                },
            }
        )
        source_info.pop("error", None)
    else:
        source_info["note"] = "No readable CI Monitor AI report was found"
    return reports, warnings, source_info


def aggregate_problems(reports: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Group problems by id across reports (newest report wins metadata).

    Problems are created from every report first; PRs are merged in a second
    pass so a newer report can link a PR to a problem described in an older
    report (or omit repeating the problem text) without losing it.
    """
    groups: dict[str, dict[str, Any]] = {}
    ordered_reports = sorted(
        reports, key=lambda item: str(item.get("date") or ""), reverse=True
    )
    for report in ordered_reports:
        report_date = str(report.get("date") or "")
        for problem in report.get("problems") or []:
            if not isinstance(problem, Mapping):
                continue
            problem_id = str(problem.get("id") or "")
            if not problem_id:
                continue
            group = groups.get(problem_id)
            if group is None:
                group = {
                    "id": problem_id,
                    "title": "",
                    "kind": "",
                    "status": "",
                    "confidence": "",
                    "hypothesis": "",
                    "triage": "",
                    "fix_note": "",
                    "report_dates": [],
                    "report_url": str(report.get("issue_url") or ""),
                    "jobs": [],
                    "tests": [],
                    "prs": [],
                }
                groups[problem_id] = group
            # Latest report's descriptive fields win; older metadata is fallback.
            if report_date and report_date not in group["report_dates"]:
                group["report_dates"].append(report_date)
            if not group["title"]:
                group["title"] = str(problem.get("title") or "")
                group["kind"] = str(problem.get("kind") or "")
                group["status"] = str(problem.get("status") or "")
                group["confidence"] = str(problem.get("confidence") or "")
                group["hypothesis"] = str(problem.get("hypothesis") or "")
                group["triage"] = str(problem.get("triage") or "")
                group["fix_note"] = str(problem.get("fix_note") or "")
                if report.get("issue_url"):
                    group["report_url"] = str(report["issue_url"])
            for job in problem.get("jobs") or []:
                if not isinstance(job, Mapping):
                    continue
                job_id = str(job.get("id") or "")
                if not job_id:
                    continue
                if not any(existing.get("id") == job_id for existing in group["jobs"]):
                    group["jobs"].append(
                        {
                            "id": job_id,
                            "name": str(job.get("name") or ""),
                            "url": str(job.get("url") or ""),
                            "hardware": str(job.get("hardware") or ""),
                        }
                    )
            for test in problem.get("tests") or []:
                if not isinstance(test, Mapping):
                    continue
                file_path = _norm_path(test.get("file"))
                if not file_path:
                    continue
                marker = (file_path, str(test.get("function") or ""))
                if not any(
                    (existing.get("file"), existing.get("function")) == marker
                    for existing in group["tests"]
                ):
                    group["tests"].append(
                        {
                            "file": file_path,
                            "function": str(test.get("function") or ""),
                            "error": str(test.get("error") or ""),
                        }
                    )
    for report in ordered_reports:
        for pr in report.get("prs") or []:
            if not isinstance(pr, Mapping):
                continue
            problem_id = str(pr.get("problem_id") or "")
            group = groups.get(problem_id)
            if group is None:
                continue
            marker = (pr.get("kind"), pr.get("repo"), pr.get("number"), pr.get("url"))
            if not any(
                (existing.get("kind"), existing.get("repo"), existing.get("number"), existing.get("url")) == marker
                for existing in group["prs"]
            ):
                group["prs"].append(dict(pr))
    # Newest report first; within one date, problem ids ascending (stable sort).
    ordered = sorted(groups.values(), key=lambda group: group["id"])
    ordered.sort(
        key=lambda group: max(group["report_dates"]) if group["report_dates"] else "",
        reverse=True,
    )
    return ordered


def _pr_public(pr: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "problem_id": str(pr.get("problem_id") or ""),
        "kind": str(pr.get("kind") or ""),
        "repo": str(pr.get("repo") or "sgl-project/sglang"),
        "number": pr.get("number") if isinstance(pr.get("number"), int) else None,
        "url": _safe_url(pr.get("url")),
        "title": str(pr.get("title") or ""),
        "author": str(pr.get("author") or ""),
        "state": str(pr.get("state") or ""),
        "confidence": str(pr.get("confidence") or ""),
    }


def _merge_prs(target: list[dict[str, Any]], prs: Sequence[Mapping[str, Any]]) -> None:
    for pr in prs:
        public = _pr_public(pr)
        marker = (public["kind"], public["repo"], public["number"], public["url"])
        if not any(
            (existing.get("kind"), existing.get("repo"), existing.get("number"), existing.get("url")) == marker
            for existing in target
        ):
            target.append(public)


def _problem_entry(group: Mapping[str, Any], *, mapped_by: Sequence[str], job_ids: Sequence[str], test_files: Sequence[str]) -> dict[str, Any]:
    prs = [_pr_public(pr) for pr in group.get("prs") or []]
    cause = [pr for pr in prs if pr["kind"] in _CAUSE_KINDS]
    fix = [pr for pr in prs if pr["kind"] in _FIX_KINDS]
    return {
        "id": str(group.get("id") or ""),
        "title": str(group.get("title") or ""),
        "kind": str(group.get("kind") or ""),
        "status": str(group.get("status") or ""),
        "confidence": str(group.get("confidence") or ""),
        "report_dates": list(group.get("report_dates") or []),
        "report_url": _safe_url(group.get("report_url")),
        "mapped_by": sorted(set(mapped_by)),
        "job_ids": sorted(set(job_ids)),
        "test_files": sorted(set(test_files)),
        "tests": [
            {
                "file": str(test.get("file") or ""),
                "function": str(test.get("function") or ""),
                "error": str(test.get("error") or ""),
            }
            for test in group.get("tests") or []
            if isinstance(test, Mapping)
        ],
        "cause_prs": cause,
        "fix_prs": fix,
    }


def _empty_cause_fix(source: Mapping[str, Any], note: str) -> dict[str, Any]:
    return {
        "available": bool(source.get("available")),
        "pending": bool(source.get("pending")),
        "source": AI_REPORTS_SOURCE,
        "reports": list(source.get("dates") or []),
        "problems": [],
        "cause_prs": [],
        "fix_prs": [],
        "mapped": False,
        "note": note,
    }


def attach_cause_fix(
    records: Sequence[dict[str, Any]],
    source: Mapping[str, Any],
    *,
    at: str,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Attach AI-report cause/fix problems to Day-0 model records in place.

    Returns ``(document_summary, warnings)``. ``records`` must already carry
    ``key``, ``ci.jobs`` (with ``job_id``/``case``/``scope``/``verdict``) and
    ``tests.items`` (with ``path``). Matching is exact:
    report job id -> model job id; else a model multi-node ``case`` contained in
    the report job name; report test file -> model registered test path. No
    free-text model-name/title matching is done.
    """
    warnings: list[dict[str, str]] = []
    available = bool(source.get("available"))
    pending = bool(source.get("pending"))
    dates = list(source.get("dates") or [])
    problems = aggregate_problems(source.get("reports") or []) if available else []

    jobs_by_id: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    jobs_by_case: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    tests_by_path: dict[str, list[str]] = {}
    for record in records:
        key = str(record.get("key") or "")
        if not key:
            continue
        ci = record.get("ci") if isinstance(record.get("ci"), dict) else {}
        for job in ci.get("jobs") or []:
            if not isinstance(job, dict):
                continue
            job["cause_fix"] = None
            job_id = job.get("job_id")
            if job_id is not None:
                jobs_by_id.setdefault(str(job_id), []).append((key, job))
            case = _text(job.get("case"))
            if case:
                jobs_by_case.setdefault(case, []).append((key, job))
        tests = record.get("tests") if isinstance(record.get("tests"), dict) else {}
        for item in tests.get("items") or []:
            if not isinstance(item, Mapping):
                continue
            path = _norm_path(item.get("path"))
            if path and key not in tests_by_path.setdefault(path, []):
                tests_by_path[path].append(key)

    # Model-level blocks start empty/explicit for every model (never absent).
    for record in records:
        key = str(record.get("key") or "")
        if available:
            note = (
                f"No CI Monitor report problem maps to this model's CI jobs (job id/case) "
                f"or registered NPU tests (reports: {', '.join(dates)})."
                if problems
                else "CI Monitor report lists no problems to map."
            )
        else:
            note = "CI Monitor AI report source unavailable; Cause/Fix pending."
        record["cause_fix"] = _empty_cause_fix(source, note)

    mapped_problem_ids: set[str] = set()
    unmapped: list[dict[str, Any]] = []
    for group in problems:
        # Exact job id matches attach to both the job and its model. Case-name
        # matches are model-level only: a report problem from a different run
        # with the same multi-node case must not be painted onto one specific
        # job row of an older run.
        job_matches: dict[tuple[str, str], dict[str, Any]] = {}
        for report_job in group.get("jobs") or []:
            job_id = str(report_job.get("id") or "")
            for key, job in jobs_by_id.get(job_id, []) if job_id else []:
                job_matches[(key, str(job.get("job_id")))] = {
                    "job": job,
                    "mapped_by": "job_id",
                }
        case_matches: dict[tuple[str, str], dict[str, Any]] = {}
        for report_job in group.get("jobs") or []:
            job_id = str(report_job.get("id") or "")
            if job_id and jobs_by_id.get(job_id):
                # Exact id already matched this report job; no case fallback.
                continue
            name = str(report_job.get("name") or "")
            if not name:
                continue
            for case, entries in jobs_by_case.items():
                if case and case in name:
                    for key, job in entries:
                        case_matches[(key, str(job.get("job_id")))] = {
                            "job": job,
                            "mapped_by": "job_name_case",
                        }
        # test file matches -> model
        test_matches: dict[str, dict[str, Any]] = {}
        for test in group.get("tests") or []:
            path = _norm_path(test.get("file"))
            for key in tests_by_path.get(path, []):
                entry = test_matches.setdefault(key, {"test_files": set()})
                entry["test_files"].add(path)

        model_matches: dict[str, dict[str, Any]] = {}
        for (key, _job_id), match in job_matches.items():
            entry = model_matches.setdefault(
                key, {"mapped_by": set(), "job_ids": set(), "test_files": set()}
            )
            entry["mapped_by"].add(match["mapped_by"])
            entry["job_ids"].add(str(match["job"].get("job_id")))
        for (key, _job_id), match in case_matches.items():
            entry = model_matches.setdefault(
                key, {"mapped_by": set(), "job_ids": set(), "test_files": set()}
            )
            entry["mapped_by"].add(match["mapped_by"])
            entry["job_ids"].add(str(match["job"].get("job_id")))
        for key, match in test_matches.items():
            entry = model_matches.setdefault(
                key, {"mapped_by": set(), "job_ids": set(), "test_files": set()}
            )
            entry["mapped_by"].add("test_file")
            entry["test_files"].update(match["test_files"])

        if not model_matches:
            unmapped.append(
                {
                    "id": group["id"],
                    "title": group["title"],
                    "report_dates": list(group.get("report_dates") or []),
                    "job_ids": [str(job.get("id")) for job in group.get("jobs") or []],
                    "test_files": [str(test.get("file")) for test in group.get("tests") or []],
                }
            )
            continue
        mapped_problem_ids.add(group["id"])

        # Per-job Cause PR / In-flight fix cells (exact job mappings only).
        for (key, job_id), match in job_matches.items():
            job = match["job"]
            entry = job.get("cause_fix")
            if not isinstance(entry, dict):
                entry = {"problems": [], "cause_prs": [], "fix_prs": []}
                job["cause_fix"] = entry
            problem = _problem_entry(
                group,
                mapped_by=[match["mapped_by"]],
                job_ids=[job_id],
                test_files=[],
            )
            if not any(existing.get("id") == problem["id"] for existing in entry["problems"]):
                entry["problems"].append(problem)
            _merge_prs(entry["cause_prs"], problem["cause_prs"])
            _merge_prs(entry["fix_prs"], problem["fix_prs"])

        # Model-level pooled block.
        for key, match in model_matches.items():
            record = next((item for item in records if item.get("key") == key), None)
            if record is None:
                continue
            block = record.get("cause_fix")
            if not isinstance(block, dict):
                block = _empty_cause_fix(source, "")
                record["cause_fix"] = block
            problem = _problem_entry(
                group,
                mapped_by=match["mapped_by"],
                job_ids=match["job_ids"],
                test_files=match["test_files"],
            )
            if not any(existing.get("id") == problem["id"] for existing in block["problems"]):
                block["problems"].append(problem)
            _merge_prs(block["cause_prs"], problem["cause_prs"])
            _merge_prs(block["fix_prs"], problem["fix_prs"])

    for record in records:
        block = record.get("cause_fix")
        if not isinstance(block, dict):
            continue
        if block["problems"]:
            block["mapped"] = True
            block["available"] = available
            block["pending"] = False
            block["note"] = None
            if not block["reports"]:
                block["reports"] = dates
        else:
            if available:
                block["mapped"] = False
                block["pending"] = False
                block["available"] = True
                block["note"] = (
                    f"No CI Monitor report problem maps to this model's CI jobs (job id/case) "
                    f"or registered NPU tests (reports: {', '.join(dates)})."
                    if dates
                    else "CI Monitor report lists no problems to map."
                )
            else:
                block["mapped"] = False
                block["pending"] = True
                block["available"] = False
                block["note"] = "CI Monitor AI report source unavailable; Cause/Fix pending."

    rules = {
        "job_id": True,
        "job_name_case": True,
        "test_file": True,
        "model_name_text": False,
        "note": (
            "Exact joins only: GitHub job id, a model multi-node case string in the report job "
            "name, or an exact registered NPU test file path; no free-text model-name/title matching. "
            "A cause PR is the CI monitor bot's hypothesis, not a verified bisect."
        ),
    }
    summary = {
        "source": AI_REPORTS_SOURCE,
        "available": available,
        "pending": pending,
        "source_dir": source.get("source_dir"),
        "reports": [
            {
                "date": str(report.get("date") or ""),
                "generated_at": str(report.get("generated_at") or ""),
                "status": str(report.get("status") or ""),
                "issue_url": _safe_url(report.get("issue_url")),
            }
            for report in source.get("reports") or []
            if isinstance(report, Mapping)
        ],
        "problems_total": len(problems),
        "problems_mapped": len(mapped_problem_ids),
        "problems_unmapped": len(unmapped),
        "mapped_models": sorted(
            str(record.get("key")) for record in records if (record.get("cause_fix") or {}).get("mapped")
        ),
        "unmapped_problems": unmapped[:20],
        "rules": rules,
        "note": None if available else "CI Monitor AI report source unavailable; Cause/Fix pending.",
    }
    return summary, warnings


def load_ai_reports(
    site_dir: str | Path,
    *,
    at: str,
    ai_reports_dir: str | Path | None = None,
    max_reports: int = DEFAULT_MAX_REPORTS,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Load and normalize the CI Monitor AI reports for Day-0 Cause/Fix.

    Returns ``(source_info, warnings)``. ``source_info`` always has
    ``available``/``pending``/``source_dir``/``reports``/``dates``; a missing
    directory is ``available=False, pending=True`` with no warning (the bot has
    simply not published a report yet). Malformed expected files are warnings.
    """
    reports, warnings, info = _load_reports(
        site_dir, at=at, ai_reports_dir=ai_reports_dir, max_reports=max_reports
    )
    info = dict(info)
    info["reports"] = reports
    return info, warnings


__all__ = [
    "AI_REPORTS_SOURCE",
    "AI_REPORT_DIR",
    "AI_REPORT_WARNING_CODE",
    "aggregate_problems",
    "attach_cause_fix",
    "load_ai_reports",
    "normalize_report",
]
