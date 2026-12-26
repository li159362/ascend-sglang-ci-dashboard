"""Registered NPU test attribution for Day-0 (approved 2026-12-26).

Definition: unique registered NPU test files attributable to a model from the
local sglang clone:

* every ``*.py`` under ``test/registered/npu`` with one or more
  ``register_npu_ci(...)`` calls (suite/nightly/disabled); and
* multi-node test cases in ``.github/workflows/nightly-test-npu.yml`` matrix
  ``test_config`` (paths under ``test/registered/npu``) — merged into the same
  unique file when already registered, added when not.

Attribution uses the model's ``tests`` path aliases (same matcher/rules as PR
titles: case-insensitive tokens, base-only/sibling/variant rules, exclude-after;
base-only same-family rule where relevant). Diffusion (Qwen-Image/Wan/FLUX),
generic/infra and other-model files are not attributed.

``scheduled`` is true when the file runs in the three Day-0 workflows (a suite
starting with ``nightly-`` or ``extra-``) or in the nightly multi-node matrix.
``full-*`` (manual) tests are included with ``scheduled=false``. ``disabled`` is
the register_npu_ci marker only; multi-node matrix cases still run and are
``scheduled=true`` even when their suite registration is disabled/empty.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

import yaml

from collector.day0.prs import has_alias_config, match_alias_config

TESTS_SOURCE_MISSING = "TESTS_SOURCE_MISSING"
TESTS_PARSE_FAILED = "TESTS_PARSE_FAILED"
TESTS_PENDING_NOTE = "registered NPU test data unavailable"
TESTS_UNCONFIGURED_NOTE = "test path aliases are not configured for this model"

_PATH_RE = re.compile(r"test/registered/npu/.+\.py$")


def _warning(code: str, at: str, message: str, source: str) -> dict[str, str]:
    return {"code": code, "message": message, "source": source, "at": at}


def _literal(node: ast.AST | None, default: Any = None) -> Any:
    if node is None:
        return default
    try:
        return ast.literal_eval(node)
    except Exception:
        return default


def _call_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _posix(path: Path) -> str:
    return path.as_posix()


def _suite_kind(suite: str) -> str:
    lowered = suite.lower()
    if "acc" in lowered:
        return "accuracy"
    if "perf" in lowered:
        return "perf"
    return "test"


def _path_kind(path: str) -> str:
    lowered = path.lower()
    if "/accuracy/" in lowered:
        return "accuracy"
    if "/performance/" in lowered:
        return "perf"
    return "test"


def _parse_workflow(path: Path) -> tuple[dict[str, dict[str, Any]] | None, str | None]:
    """Return ``{test_case_path: {suite, case}}`` for multi-node matrix cases."""
    if not path.is_file():
        return None, f"multi-node workflow not found at {path}"
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        return None, f"multi-node workflow could not be parsed at {path}: {exc}"
    if not isinstance(doc, dict):
        return None, f"multi-node workflow at {path} is not a mapping"
    jobs = doc.get("jobs")
    if not isinstance(jobs, dict):
        return None, f"multi-node workflow at {path} has no jobs mapping"
    cases: dict[str, dict[str, Any]] = {}
    for job_key, job in jobs.items():
        if not isinstance(job, dict):
            continue
        strategy = job.get("strategy")
        matrix = strategy.get("matrix") if isinstance(strategy, dict) else None
        if not isinstance(matrix, dict):
            continue
        test_config = matrix.get("test_config")
        if not isinstance(test_config, list):
            continue
        suite = job.get("name") if isinstance(job.get("name"), str) and job["name"].strip() else str(job_key)
        for entry in test_config:
            if not isinstance(entry, dict):
                continue
            test_case = entry.get("test_case")
            if not isinstance(test_case, str):
                continue
            rel = test_case.strip().replace("\\", "/")
            if not _PATH_RE.match(rel):
                continue
            cases[rel] = {
                "suite": suite,
                "case": entry.get("name") if isinstance(entry.get("name"), str) else None,
            }
    return cases, None


def _parse_registration_file(path: Path, rel: str, at: str) -> tuple[list[dict[str, Any]], str | None]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
    except (OSError, SyntaxError, ValueError) as exc:
        return [], f"{rel}: {type(exc).__name__}: {exc}"
    registrations: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _call_name(node) != "register_npu_ci":
            continue
        keywords = {kw.arg: kw.value for kw in node.keywords if kw.arg}
        suite_raw = _literal(keywords.get("suite"), "")
        suite = suite_raw.strip() if isinstance(suite_raw, str) else ""
        nightly = bool(_literal(keywords.get("nightly"), False))
        disabled_node = keywords.get("disabled")
        disabled_reason: str | None = None
        if disabled_node is not None:
            disabled_value = _literal(disabled_node, None)
            if disabled_value is not None and disabled_value is not False:
                text = str(disabled_value).strip()
                if text and text.lower() != "false":
                    disabled_reason = text
        registrations.append(
            {
                "suite": suite,
                "nightly": nightly,
                "disabled_reason": disabled_reason,
            }
        )
    return registrations, None


def load_npu_tests(
    repo_dir: str | Path,
    policy: Mapping[str, Any] | None,
    *,
    at: str,
    source_commit: str | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """Load the registered NPU test inventory from the local sglang clone.

    Returns ``(snapshot, warnings)``; missing root/workflow or a completely
    unreadable inventory returns ``(None, warnings)`` so the service publishes
    pending test blocks + a warning (never fake 0s).
    """
    policy = policy or {}
    root_rel = str(policy.get("root") or "test/registered/npu").replace("\\", "/").rstrip("/")
    workflow_rel = str(
        policy.get("multi_node_workflow") or ".github/workflows/nightly-test-npu.yml"
    ).replace("\\", "/")
    repo = Path(repo_dir)
    root = repo / root_rel
    workflow_path = repo / workflow_rel
    if not root.is_dir():
        return None, [
            _warning(
                TESTS_SOURCE_MISSING,
                at,
                (
                    f"Registered NPU test directory not found at {root}; Day-0 NPU test "
                    "attribution stays pending (not zero). Populate the local sglang cache."
                ),
                str(root),
            )
        ]
    multi_cases, workflow_error = _parse_workflow(workflow_path)
    if multi_cases is None:
        return None, [
            _warning(
                TESTS_SOURCE_MISSING,
                at,
                (
                    f"{workflow_error}; Day-0 NPU test attribution stays pending (not zero)."
                ),
                str(workflow_path),
            )
        ]

    scheduled_prefixes = tuple(
        str(item) for item in (policy.get("scheduled_prefixes") or ["nightly-", "extra-"])
    )
    manual_prefixes = tuple(str(item) for item in (policy.get("manual_prefixes") or ["full-"]))
    include_full_manual = bool(policy.get("include_full_manual", True))

    files = sorted(root.rglob("*.py"))
    if not files:
        return None, [
            _warning(
                TESTS_SOURCE_MISSING,
                at,
                (
                    f"No registered NPU test files found under {root}; Day-0 NPU test "
                    "attribution stays pending (not zero)."
                ),
                str(root),
            )
        ]

    warnings: list[dict[str, str]] = []
    items: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    parsed_ok = 0
    for file_path in files:
        rel = _posix(file_path.relative_to(repo))
        if not _PATH_RE.match(rel):
            continue
        registrations, error = _parse_registration_file(file_path, rel, at)
        if error is not None:
            warnings.append(
                _warning(
                    TESTS_PARSE_FAILED,
                    at,
                    f"Registered NPU test file could not be parsed ({error}); it is not counted.",
                    rel,
                )
            )
            continue
        if not registrations:
            continue
        parsed_ok += 1
        suites = sorted({reg["suite"] for reg in registrations if reg["suite"]})
        disabled_reasons = [reg["disabled_reason"] for reg in registrations if reg["disabled_reason"]]
        disabled = bool(registrations) and all(reg["disabled_reason"] is not None for reg in registrations)
        if not include_full_manual and suites and all(s.startswith(manual_prefixes) for s in suites):
            continue
        matrix = multi_cases.get(rel)
        multi_node = matrix is not None
        all_suites = list(suites)
        if matrix is not None and matrix["suite"] not in all_suites:
            all_suites.append(matrix["suite"])
        if multi_node:
            kind = "multi-node"
            scheduled = True
        else:
            kinds = [_suite_kind(suite) for suite in suites]
            if "accuracy" in kinds:
                kind = "accuracy"
            elif "perf" in kinds:
                kind = "perf"
            elif kinds:
                kind = "test"
            else:
                kind = _path_kind(rel)
            scheduled = any(suite.startswith(scheduled_prefixes) for suite in suites)
        items.append(
            {
                "path": rel,
                "kind": kind,
                "suite": ", ".join(all_suites),
                "suites": all_suites,
                "scheduled": bool(scheduled),
                "disabled": disabled,
                "disabled_reason": disabled_reasons[0] if disabled and disabled_reasons else None,
                "nightly": any(reg["nightly"] for reg in registrations),
                "multi_node": multi_node,
                "case": matrix["case"] if matrix is not None else None,
                "source": "register_npu_ci+multi-node-matrix" if multi_node else "register_npu_ci",
            }
        )
        seen_paths.add(rel)

    # Multi-node test cases that are not covered by any register_npu_ci file are
    # still unique registered NPU tests for Day-0 (add them, do not double count).
    for rel, matrix in sorted(multi_cases.items()):
        if rel in seen_paths:
            continue
        if not _PATH_RE.match(rel):
            continue
        file_path = repo / rel
        if not file_path.is_file():
            warnings.append(
                _warning(
                    TESTS_SOURCE_MISSING,
                    at,
                    f"Multi-node test case path {rel} was listed in {workflow_rel} but the file is missing.",
                    str(file_path),
                )
            )
            continue
        items.append(
            {
                "path": rel,
                "kind": "multi-node",
                "suite": matrix["suite"],
                "suites": [matrix["suite"]],
                "scheduled": True,
                "disabled": False,
                "disabled_reason": None,
                "nightly": False,
                "multi_node": True,
                "case": matrix["case"],
                "source": "multi-node-matrix",
            }
        )

    if parsed_ok == 0 and not multi_cases:
        return None, warnings + [
            _warning(
                TESTS_PARSE_FAILED,
                at,
                (
                    f"No registered NPU test file under {root} could be parsed; Day-0 NPU "
                    "test attribution stays pending (not zero)."
                ),
                str(root),
            )
        ]

    items.sort(key=lambda item: item["path"])
    snapshot = {
        "items": items,
        "root": root_rel,
        "multi_node_workflow": workflow_rel,
        "source_commit": source_commit,
        "multi_node_cases": len(multi_cases),
        "files_found": len(files),
    }
    return snapshot, warnings


def build_tests_block(
    model: Mapping[str, Any],
    snapshot: Mapping[str, Any] | None,
    *,
    source_commit: str | None = None,
) -> dict[str, Any]:
    """Build one model's ``tests`` block (unique registered files + schedule)."""
    commit = (
        snapshot.get("source_commit") if isinstance(snapshot, Mapping) else None
    ) or source_commit
    base = {
        "total": None,
        "scheduled": None,
        "not_scheduled": None,
        "items": [],
        "available": snapshot is not None,
        "pending": True,
        "note": TESTS_PENDING_NOTE,
        "source_commit": commit,
        "root": snapshot.get("root") if isinstance(snapshot, Mapping) else None,
        "multi_node_workflow": (
            snapshot.get("multi_node_workflow") if isinstance(snapshot, Mapping) else None
        ),
    }
    if snapshot is None:
        return base
    cfg = model.get("tests")
    if not has_alias_config(cfg):
        base["note"] = TESTS_UNCONFIGURED_NOTE
        return base
    matched: list[dict[str, Any]] = []
    for raw in snapshot.get("items") or []:
        if not isinstance(raw, Mapping):
            continue
        path = str(raw.get("path") or "")
        # Match the file basename: model/variant tokens live in test file names
        # (e.g. test_npu_glm_5_3_flash_*.py); directories such as glm5_3/ are
        # shared by base and Flash files and must not turn Flash tests into GLM-5.3.
        basename = PurePosixPath(path).name
        if match_alias_config(basename, cfg) is None:
            continue
        matched.append(dict(raw))
    matched.sort(key=lambda item: str(item.get("path") or ""))
    total = len(matched)
    scheduled = sum(1 for item in matched if item.get("scheduled") is True)
    return {
        "total": total,
        "scheduled": scheduled,
        "not_scheduled": total - scheduled,
        "items": matched,
        "available": True,
        "pending": False,
        "note": None,
        "source_commit": commit,
        "root": snapshot.get("root"),
        "multi_node_workflow": snapshot.get("multi_node_workflow"),
    }


__all__ = [
    "TESTS_PARSE_FAILED",
    "TESTS_PENDING_NOTE",
    "TESTS_SOURCE_MISSING",
    "TESTS_UNCONFIGURED_NOTE",
    "build_tests_block",
    "load_npu_tests",
]
