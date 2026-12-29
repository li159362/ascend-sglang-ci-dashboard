"""Day-0 collection service: parse recipes, apply status rules, publish status.

The page is pending-driven: P-02 (workflows) is answered (the three confirmed
NPU workflows; manual ``full-test-npu.yml`` stays separate), while the final
model list (P-01), the required-recipe-cell rules (P-09) and the checkpoint
list/source (P-03) are still awaiting business answers. From 2026-12-25 the
shipped config shows the P-10 **provisional** model list (13 models with
dedicated tests in the three workflows; ``models_provisional: true``) with
``required_cells_pending: true``. The published ``api/day0/status.json`` can
therefore have ``available: true`` with rows while ``pending`` remains
``["model_list", "required_cells", "checkpoint_source"]`` and
``models_provisional: true``. The recipe parser still runs against the local
sglang cache and reports readiness statistics (parsed files, NPU cells, images,
limitations); those statistics are never added to ``models`` and are not
presented as model coverage.

When business provides a model list, the same collector computes model records
using these rules (NQ-04 / NQ-05/06 / NQ-07 / NQ-08/09):

* **Required cells** come from the recipe cells with ``match.hw`` in
  ``a3``/``a5`` (``hw``/``variant``/``quant``/``strategy``/``nodes`` and any
  extra match dimensions). No separate required-cell list is requested.
* **Status v1**: 14-day local window; the confirmed P-02 workflows
  ``nightly-test-npu.yml``, ``nightly-pr-test-npu.yml`` and ``pr-test-npu.yml``
  count; manual ``full-test-npu.yml`` runs are kept out of the status
  (documented as ``separate_not_counted``). ``shared_only`` means only
  shared/generic coverage with no model-dedicated job. A model with no CI
  mapping is ``untested``; a mapped model with no CI data source is ``none``; a
  mapped model with no job in the window is ``not_scheduled``. CI mapping is
  ``job -> suite -> case -> model`` via the model's ``ci.suites`` /
  ``ci.shared_suites``; multi-node jobs share a suite and are matched by exact
  ``case`` (``{suite, case}`` mappings), unmapped jobs/cases never count. CI
  status is no longer pending for P-02; it is pending/unavailable only while
  there is no model list (P-01 empty) or CI data is missing.
* **CI pass rate** uses the newest job per mapped suite in the window. Only
  model-dedicated suites decide pass rate; shared suites count as coverage
  only. A model passes only when it has at least one dedicated result and every
  dedicated result passes.
* **Cell coverage** (``required_cells[].status`` / ``coverage_matrix``): a cell
  is covered when a mapped job on the cell's hardware ran in the window
  (dedicated or shared). If the suite mapping carries cell dimensions
  (``variant``/``quant``/``strategy``/``nodes``) they must match the cell;
  otherwise coverage is hardware-level only (documented limitation, since CI
  jobs do not carry quant/variant/strategy in v1). **P-09 pending:** while
  ``required_cells_pending`` is true, required cells are only provisional (all
  static A3/A5 cells from all matched recipes; 6 dynamic/no-static-cell A3/A5
  recipes and A2 excluded), so cell statuses/matrix stay ``pending`` and the
  summary required-cell block stays ``null``; model CI status/pass rate can
  still be computed once the model list and CI data exist. Once P-09 is
  answered, coverage is ``pending`` while the mapping or CI data are not
  available; gaps are ``missing``.
* **Images**: ``image.source`` is ``recipe`` or ``unknown``; a missing A3/A5
  recipe image is non-blocking (NQ-07 A) and reported as ``recipe 未声明``. A
  CI default image is never used as a recipe image.
* **Checkpoints**: only displayed when the checkpoint source is no longer
  pending; links only, no download/availability verification, no NPU Model
  Inventory gate, runner weight caches are not shown.
* **NPU PRs** (approved 2026-12-26): identity is ``label:npu`` only, using the
  NPU PRs page snapshots (``npu_prs`` merged + ``open_prs`` open, 1-year
  window). Attribution is by PR title aliases from ``models[].prs`` (tokens,
  base-only vs variant, multi-model, revert badge); no title-tag/author/
  deepseek-label identity, no sections, no all-PR denominator and no day0
  metric. Missing snapshot keeps PR blocks pending with a warning (never 0).
* **Signals** are deterministic rule output (missing recipe image, failing CI,
  coverage gaps); they never claim an AI/root-cause conclusion. While the model
  list is pending, ``signals`` is empty and the Signals module is pending.

``collect_day0(client, config, site_dir, data_dir, now)`` is the public entry
point. ``client`` is accepted for interface symmetry with other collectors and
is currently unused (no network access is required or performed). It parses
``data_dir/cache/sglang/docs/src/snippets/configs/**/*.jsx``, resolves the
recipe commit from the local checkout, loads CI observations from
``site_dir/api/nightly-ci/runs/*.json`` once a model list is configured
(P-02 workflows are confirmed), writes ``site_dir/api/day0/status.json``
atomically, and returns the published document.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import replace
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

from collector.common.timeutil import UTC
from collector.day0.ai_reports import (
    AI_REPORTS_SOURCE,
    attach_cause_fix,
    load_ai_reports,
)
from collector.day0.config import (
    Day0Config,
    Day0ConfigError,
    load_config,
    parse_config_dict,
)
from collector.day0.export import SCHEMA_VERSION, write_status
from collector.day0.npu_tests import build_tests_block, load_npu_tests
from collector.day0.prs import build_prs_block, load_prs_snapshot
from collector.day0.recipes import (
    CELL_DIMENSIONS,
    MISSING_IMAGE_NOTE,
    build_catalog,
)
from collector.day0.recipes import _cell_key  # shared identity helper

STATUS_ENUM: tuple[str, ...] = (
    "passing",
    "failing",
    "no_result",
    "shared_only",
    "not_scheduled",
    "untested",
    "in_progress",
    "none",
    "unknown",
    "pending",
)
CHECKPOINT_SOURCES = ("huggingface", "modelscope", "internal", "unknown")
CHECKPOINT_STATUSES = ("confirmed", "unverified", "missing", "pending")
_GROUP_ORDER = ("nightly", "pr")
_TRUTHY_RUNNING = {"in_progress", "queued", "waiting", "pending", "requested"}


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------


def _iso_utc(value: datetime) -> str:
    return (
        value.astimezone(UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _warning(code: str, message: str, source: str, at: str) -> dict[str, str]:
    return {"code": code, "message": message, "source": source, "at": at}


def _parse_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _norm_name(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _empty_summary() -> dict[str, Any]:
    return {
        "models": None,
        "by_status": None,
        "with_ci": None,
        "with_recipe": None,
        "with_checkpoint": None,
        "deployable": None,
        "ci": {
            "jobs_passing": None,
            "jobs_rated": None,
            "pass_rate": None,
        },
        "required_cells": {
            "covered": None,
            "missing": None,
            "total": None,
        },
    }


def _fallback_config(source_path: str | None) -> Day0Config:
    config = parse_config_dict(
        {
            "version": 1,
            "models": [],
            "status": {"workflows_pending": False},
            "required_cells_pending": True,
            "checkpoint_policy": {"source_pending": True},
        }
    )
    return replace(config, source_path=source_path)


# ---------------------------------------------------------------------------
# Recipe commit resolution and CI observation loading
# ---------------------------------------------------------------------------


def _resolve_recipe_commit(
    repo_dir: Path, configured: str | None
) -> tuple[str | None, str | None]:
    """Resolve the recipe source commit from config or the local git checkout."""
    if configured:
        return configured.strip(), None
    git_dir = repo_dir / ".git"
    if git_dir.is_file():
        try:
            text = git_dir.read_text(encoding="utf-8").strip()
        except OSError:
            text = ""
        if text.startswith("gitdir:"):
            git_dir = (repo_dir / text.split(":", 1)[1].strip()).resolve()
    head_file = git_dir / "HEAD"
    if not head_file.is_file():
        return None, f"no git metadata at {repo_dir}"
    try:
        head = head_file.read_text(encoding="utf-8").strip()
    except OSError as exc:
        return None, f"cannot read {head_file}: {exc}"
    if head.startswith("ref: "):
        ref = head[5:].strip()
        ref_file = git_dir / ref
        if ref_file.is_file():
            try:
                sha = ref_file.read_text(encoding="utf-8").strip()
            except OSError:
                sha = ""
            if sha:
                return sha, None
        packed = git_dir / "packed-refs"
        if packed.is_file():
            try:
                for line in packed.read_text(encoding="utf-8").splitlines():
                    parts = line.strip().split()
                    if len(parts) >= 2 and parts[1] == ref:
                        return parts[0], None
            except OSError:
                pass
        return None, f"ref {ref} not found in {repo_dir}"
    if re.fullmatch(r"[0-9a-fA-F]{7,64}", head):
        return head, None
    return None, f"unrecognised HEAD in {repo_dir}"


def _nightly_status_workflows(site_dir: Path, window_days: int) -> dict[str, str]:
    """Read line-id -> workflow filename mapping from the Nightly snapshot."""
    path = site_dir / "api" / "nightly-ci" / f"status-days-{window_days}.json"
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    workflows = payload.get("workflows") if isinstance(payload, dict) else None
    if not isinstance(workflows, dict):
        return {}
    mapping: dict[str, str] = {}
    for line_id, meta in workflows.items():
        if not isinstance(meta, dict):
            continue
        workflow = meta.get("workflow_file")
        if isinstance(workflow, str) and workflow.strip():
            mapping[str(line_id)] = workflow.replace("\\", "/").split("/")[-1]
    return mapping


def _load_ci_jobs(
    site_dir: Path, config: Day0Config, *, at: str
) -> tuple[list[dict[str, Any]], bool, list[dict[str, str]]]:
    """Load CI job observations from published Nightly run details.

    Only called when a model list is configured (P-02 workflows are confirmed).
    Returns ``(jobs, available, warnings)``; a missing run-detail directory is
    reported as an actionable warning and ``available=False``.
    """
    generated_at = at
    runs_dir = site_dir / "api" / "nightly-ci" / "runs"
    if not runs_dir.is_dir():
        return (
            [],
            False,
            [
                _warning(
                    "CI_SOURCE_MISSING",
                    (
                        "Day-0 workflow mapping is configured but Nightly CI run details "
                        f"were not found at {runs_dir}; model statuses cannot be computed."
                    ),
                    str(runs_dir),
                    generated_at,
                )
            ],
        )
    aliases = dict(config.workflow_aliases)
    aliases.update(_nightly_status_workflows(site_dir, config.window_days))
    jobs: list[dict[str, Any]] = []
    warnings: list[dict[str, str]] = []
    for run_file in sorted(runs_dir.glob("*.json")):
        try:
            payload = json.loads(run_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            warnings.append(
                _warning(
                    "CI_RUN_PARSE_FAILED",
                    f"could not read Nightly run detail {run_file.name}: {exc}",
                    str(run_file),
                    generated_at,
                )
            )
            continue
        if not isinstance(payload, dict):
            continue
        raw_jobs = payload.get("jobs")
        if not isinstance(raw_jobs, list):
            continue
        run_id = payload.get("run_id")
        for raw in raw_jobs:
            if not isinstance(raw, dict):
                continue
            job = dict(raw)
            if job.get("run_id") is None and run_id is not None:
                job["run_id"] = run_id
            line_id = job.get("line_id")
            workflow = None
            if isinstance(line_id, str):
                workflow = aliases.get(line_id)
            if workflow is None:
                candidate = job.get("workflow")
                if isinstance(candidate, str) and candidate.strip():
                    workflow = candidate.replace("\\", "/").split("/")[-1]
            job["workflow"] = workflow
            jobs.append(job)
    return jobs, True, warnings


# ---------------------------------------------------------------------------
# CI job normalization / window filter
# ---------------------------------------------------------------------------


def _resolve_workflow(job: Mapping[str, Any], config: Day0Config) -> str | None:
    candidate: Any = job.get("workflow") or job.get("workflow_file") or job.get("line_id")
    if not isinstance(candidate, str) or not candidate.strip():
        return None
    workflow = candidate.strip().replace("\\", "/").split("/")[-1]
    workflow = config.workflow_aliases.get(workflow, workflow)
    return workflow


def _job_verdict(job: Mapping[str, Any]) -> str:
    status = str(job.get("status") or "").strip().lower()
    conclusion = job.get("conclusion")
    c = str(conclusion).strip().lower() if conclusion is not None else None
    if status in _TRUTHY_RUNNING:
        return "in_progress"
    if c == "success":
        return "passing"
    if c in ("failure", "timed_out", "startup_failure"):
        return "failing"
    return "no_result"


def _job_timestamp(job: Mapping[str, Any]) -> datetime | None:
    for field_name in ("completed_at", "created_at", "started_at"):
        parsed = _parse_dt(job.get(field_name))
        if parsed is not None:
            return parsed
    return None


def _window_start(now: datetime, config: Day0Config) -> datetime:
    tz = ZoneInfo(config.timezone)
    today = now.astimezone(tz).date()
    start_local = today - timedelta(days=config.window_days - 1)
    return datetime.combine(start_local, time.min, tzinfo=tz).astimezone(UTC)


def _filter_ci_jobs(
    ci_jobs: Iterable[Mapping[str, Any]], config: Day0Config, now: datetime
) -> tuple[list[dict[str, Any]], int]:
    """Filter and normalize CI jobs for the Day-0 status window.

    Returns ``(included_jobs, manual_jobs_count)``. Only the configured
    ``include_workflows`` count; manual workflows stay separate
    (``manual_policy: separate_not_counted``) and unknown workflows are ignored.
    Each normalized job preserves ``case`` and ``partition`` so multi-node
    matrix jobs in the same suite can be matched exactly.
    """
    include = set(config.include_workflows)
    manual = set(config.manual_workflows)
    start = _window_start(now, config)
    jobs: list[dict[str, Any]] = []
    manual_count = 0
    for raw in ci_jobs:
        if not isinstance(raw, Mapping):
            continue
        workflow = _resolve_workflow(raw, config)
        if workflow is None:
            continue
        if workflow in manual:
            manual_count += 1
            continue
        if workflow not in include:
            continue
        when = _job_timestamp(raw)
        if when is None or when < start or when > now:
            continue
        suite = raw.get("suite")
        if not isinstance(suite, str) or not suite.strip():
            continue
        job_id = raw.get("job_id", raw.get("id"))
        run_id = raw.get("run_id")
        group = config.workflow_groups.get(workflow, "other")
        jobs.append(
            {
                "suite": suite.strip(),
                "workflow": workflow,
                "group": group,
                "job_id": job_id if isinstance(job_id, int) else None,
                "run_id": run_id if isinstance(run_id, int) else None,
                "hardware": raw.get("hardware")
                if isinstance(raw.get("hardware"), str)
                else None,
                "case": raw.get("case").strip()
                if isinstance(raw.get("case"), str) and raw.get("case").strip()
                else None,
                "partition": raw.get("partition")
                if isinstance(raw.get("partition"), int)
                else None,
                "status": raw.get("status"),
                "conclusion": raw.get("conclusion"),
                "verdict": _job_verdict(raw),
                "html_url": raw.get("html_url")
                if isinstance(raw.get("html_url"), str)
                else None,
                "name": raw.get("name") if isinstance(raw.get("name"), str) else None,
                "created_at": raw.get("created_at")
                if isinstance(raw.get("created_at"), str)
                else None,
                "completed_at": raw.get("completed_at")
                if isinstance(raw.get("completed_at"), str)
                else None,
                "time": when,
            }
        )
    return jobs, manual_count


# ---------------------------------------------------------------------------
# Recipe matching / model recipe block
# ---------------------------------------------------------------------------


def _recipe_identity_tokens(entry: Mapping[str, Any]) -> set[str]:
    tokens: set[str] = set()
    model_name = entry.get("model_name")
    if isinstance(model_name, str):
        tokens.add(_norm_name(model_name))
    cookbook = entry.get("cookbook_path")
    if isinstance(cookbook, str) and cookbook.strip():
        tokens.add(_norm_name(cookbook.strip().split("/")[-1]))
    recipe_path = entry.get("recipe_path")
    if isinstance(recipe_path, str) and recipe_path:
        tokens.add(_norm_name(Path(recipe_path).stem))
    tokens.discard("")
    return tokens


def _match_recipes(
    model: Mapping[str, Any], recipe_entries: Sequence[Mapping[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Match a configured model to recipe entries.

    Explicit ``model.recipes`` paths win; otherwise exact normalised names
    (model name/key/aliases against recipe modelName, cookbook model basename
    and recipe filename stem) are used. No fuzzy/substring guessing.
    """
    recipe_entries = [dict(entry) for entry in recipe_entries if entry.get("kind") == "recipe"]
    explicit = model.get("recipes") or []
    explicit_paths = [str(path).strip() for path in explicit if str(path).strip()]
    if explicit_paths:
        matched: list[dict[str, Any]] = []
        missing: list[str] = []
        for raw_path in explicit_paths:
            wanted = raw_path.replace("\\", "/").lstrip("./")
            found = None
            for entry in recipe_entries:
                entry_path = entry.get("path", "")
                entry_rel = entry.get("recipe_path", "")
                if (
                    wanted == entry_path
                    or wanted == entry_rel
                    or entry_path.endswith("/" + wanted)
                    or wanted.endswith("/" + entry_rel)
                ):
                    found = entry
                    break
            if found is None:
                missing.append(raw_path)
            elif found not in matched:
                matched.append(found)
        return matched, {
            "mode": "explicit",
            "missing_paths": missing,
        }

    model_tokens = {
        _norm_name(model.get("key")),
        _norm_name(model.get("name")),
    }
    for alias in model.get("aliases") or []:
        model_tokens.add(_norm_name(alias))
    model_tokens.discard("")
    matched = [
        entry
        for entry in recipe_entries
        if model_tokens & _recipe_identity_tokens(entry)
    ]
    return matched, {
        "mode": "auto" if matched else "none",
        "missing_paths": [],
    }


def _recipe_variant_filter(model: Mapping[str, Any]) -> tuple[str, ...]:
    """Normalized per-model submodel/variant filter (P-11 ``recipe_variants``)."""
    raw = model.get("recipe_variants")
    if not isinstance(raw, list):
        return ()
    values = tuple(
        str(item).strip().lower()
        for item in raw
        if isinstance(item, str) and str(item).strip()
    )
    return values


def _cell_variant_allowed(
    cell: Mapping[str, Any], variant_filter: Sequence[str]
) -> bool:
    """Keep cells whose exposed variant matches the filter.

    Only cells that expose ``variant`` are filtered; cells without a variant are
    never dropped by a submodel filter (the filter only applies where the recipe
    distinguishes submodels). Unconfigured models keep every cell.
    """
    if not variant_filter:
        return True
    variant = cell.get("variant")
    if variant is None:
        match = cell.get("match")
        if isinstance(match, Mapping):
            variant = match.get("variant")
    if variant is None or not str(variant).strip():
        return True
    return str(variant).strip().lower() in set(variant_filter)


def _dedupe_cells(
    entries: Sequence[Mapping[str, Any]],
    variant_filter: Sequence[str] = (),
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Combine NPU cells across matched recipes, deduped by cell identity."""
    seen: set[str] = set()
    cells: list[dict[str, Any]] = []
    for entry in entries:
        recipe_path = entry.get("path")
        for raw in entry.get("npu_cells", []) or []:
            if not _cell_variant_allowed(raw, variant_filter):
                continue
            cell = dict(raw)
            key = cell.get("key") or _cell_key(cell.get("match", {}))
            if key in seen:
                continue
            seen.add(key)
            cell["recipe_path"] = recipe_path
            cells.append(cell)
    return cells, [dict(cell) for cell in cells]


P11_HARDWARE: tuple[str, ...] = ("a2", "a3", "a5")


def _dedupe_ascend_cells(
    entries: Sequence[Mapping[str, Any]],
    variant_filter: Sequence[str] = (),
) -> list[dict[str, Any]]:
    """Combine ALL static Ascend cells (A2/A3/A5) across matched recipes.

    Unlike ``_dedupe_cells`` (A3/A5 readiness/legacy P-09 cells), this includes
    A2 for the temporary P-11 model+hardware rule.
    """
    seen: set[str] = set()
    cells: list[dict[str, Any]] = []
    for entry in entries:
        recipe_path = entry.get("path")
        for raw in entry.get("cells", []) or []:
            match = raw.get("match") if isinstance(raw, Mapping) else None
            hw = str(
                (match or {}).get("hw") or raw.get("hw") or ""
            ).lower()
            if hw not in P11_HARDWARE:
                continue
            if not _cell_variant_allowed(raw, variant_filter):
                continue
            cell = dict(raw)
            key = cell.get("key") or _cell_key(cell.get("match", {}))
            if key in seen:
                continue
            seen.add(key)
            cell["recipe_path"] = recipe_path
            cells.append(cell)
    return cells


def _required_exclusion_reason(
    entries: Sequence[Mapping[str, Any]],
    ascend_cells: Sequence[Mapping[str, Any]],
    *,
    variant_filter: Sequence[str] = (),
    raw_ascend_cells: Sequence[Mapping[str, Any]] = (),
) -> str | None:
    """Explain why a matched recipe contributes no static required cells."""
    if not entries or ascend_cells:
        return None
    if variant_filter and raw_ascend_cells:
        return "variant_filter"
    limitations: set[str] = set()
    for entry in entries:
        for item in entry.get("limitations") or []:
            if isinstance(item, str):
                limitations.add(item)
    if "dynamic_cells" in limitations:
        return "dynamic_cells"
    if "non_literal_cells" in limitations:
        return "non_literal_cells"
    if "npu_hardware_without_static_cells" in limitations:
        return "no_static_cells"
    return "no_static_cells"


def _image_block(
    entries: Sequence[Mapping[str, Any]],
    recipe_available: bool,
    matched: bool,
) -> dict[str, Any]:
    images: dict[str, Any] = {}
    for hw in ("a3", "a5"):
        if not recipe_available:
            images[hw] = {
                "value": None,
                "source": "unknown",
                "status": "pending",
                "note": "recipe parser unavailable",
            }
            continue
        if not matched:
            images[hw] = {
                "value": None,
                "source": "unknown",
                "status": "missing",
                "note": "no recipe matched",
            }
            continue
        values: list[str] = []
        for entry in entries:
            image = (entry.get("npu_images") or {}).get(hw)
            if isinstance(image, dict) and isinstance(image.get("value"), str):
                if image["value"] not in values:
                    values.append(image["value"])
        if len(values) == 1:
            images[hw] = {
                "value": values[0],
                "source": "recipe",
                "status": "confirmed",
                "note": None,
            }
        elif len(values) > 1:
            images[hw] = {
                "value": None,
                "source": "unknown",
                "status": "pending",
                "note": "recipe declares conflicting images",
                "values": values,
            }
        else:
            images[hw] = {
                "value": None,
                "source": "unknown",
                "status": "missing",
                "note": MISSING_IMAGE_NOTE,
            }
    return images


def _run_mode(entries: Sequence[Mapping[str, Any]]) -> str:
    modes: set[str] = set()
    for entry in entries:
        for mode in entry.get("run_modes") or []:
            if isinstance(mode, str):
                modes.add(mode)
    if modes == {"python"}:
        return "python"
    if modes == {"docker"}:
        return "docker"
    return "unknown"


def _build_recipe_block(
    model: Mapping[str, Any],
    matched_entries: Sequence[Mapping[str, Any]],
    match_info: Mapping[str, Any],
    *,
    recipe_available: bool,
) -> tuple[dict[str, Any], list[str]]:
    """Build the ``ModelRecord.recipe`` block and its field status.

    ``cookbook_url``/``cookbook_urls`` are the model's docs.sglang.io cookbook
    page(s) from config; ``source_url``/``source_urls`` are the GitHub recipe
    files (only when a recipe matched). They are deliberately separate.
    """
    docs_url = model.get("cookbook_url") if isinstance(model.get("cookbook_url"), str) else None
    docs_url = docs_url.strip() if isinstance(docs_url, str) and docs_url.strip() else None
    docs_urls = [docs_url] if docs_url else []
    if not recipe_available:
        block = {
            "status": "pending",
            "match_mode": match_info.get("mode", "none"),
            "missing_paths": list(match_info.get("missing_paths", [])),
            "files": [],
            "supported_hardware": [],
            "cells": [],
            "required_cells": [],
            "image": _image_block([], False, False),
            "run_mode": "unknown",
            "cookbook_url": docs_url,
            "cookbook_urls": docs_urls,
            "source_url": None,
            "source_urls": [],
            "cookbook_paths": [],
            "ascend_cells": [],
            "ascend_cells_all": [],
            "required_variant_filter": [],
            "required_status": "pending",
            "required_excluded_reason": None,
        }
        return block, "pending"

    matched = bool(matched_entries)
    hardware: list[str] = []
    for entry in matched_entries:
        for hw in entry.get("supported_hardware", []) or []:
            if isinstance(hw, str) and hw not in hardware:
                hardware.append(hw)
    variant_filter = _recipe_variant_filter(model)
    cells, required = _dedupe_cells(matched_entries, variant_filter)
    ascend_cells_all = _dedupe_ascend_cells(matched_entries)
    ascend_cells = _dedupe_ascend_cells(matched_entries, variant_filter)
    excluded_reason = _required_exclusion_reason(
        matched_entries,
        ascend_cells,
        variant_filter=variant_filter,
        raw_ascend_cells=ascend_cells_all,
    )
    source_urls = [
        entry.get("source_url")
        for entry in matched_entries
        if isinstance(entry.get("source_url"), str)
    ]
    cookbook_paths = [
        entry.get("cookbook_path")
        for entry in matched_entries
        if isinstance(entry.get("cookbook_path"), str)
    ]
    images = _image_block(matched_entries, True, matched)
    block = {
        "status": "matched" if matched else "missing",
        "match_mode": match_info.get("mode", "none"),
        "missing_paths": list(match_info.get("missing_paths", [])),
        "files": [entry.get("path") for entry in matched_entries],
        "supported_hardware": hardware,
        "cells": cells,
        "required_cells": required,
        "image": images,
        "run_mode": _run_mode(matched_entries) if matched else "unknown",
        "cookbook_url": docs_url,
        "cookbook_urls": docs_urls,
        "source_url": source_urls[0] if source_urls else None,
        "source_urls": source_urls,
        "cookbook_paths": cookbook_paths,
        "ascend_cells": ascend_cells,
        "ascend_cells_all": ascend_cells_all,
        "required_variant_filter": list(variant_filter),
        "required_status": (
            "required"
            if ascend_cells
            else ("excluded" if matched else "no_recipe")
        ),
        "required_excluded_reason": excluded_reason,
    }
    if not matched:
        return block, "missing"
    partial = any(entry.get("parse_status") != "ok" for entry in matched_entries)
    return block, "partial" if partial else "confirmed"


# ---------------------------------------------------------------------------
# CI mapping / status rules
# ---------------------------------------------------------------------------


def _mapping_entries(model: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Normalize ``model.ci`` suites into dedicated/shared mapping entries."""
    raw_ci = model.get("ci")
    if not isinstance(raw_ci, Mapping):
        return []
    entries: list[dict[str, Any]] = []
    for scope, field_name in (("model", "suites"), ("shared", "shared_suites")):
        raw_suites = raw_ci.get(field_name) or []
        if not isinstance(raw_suites, list):
            continue
        for raw in raw_suites:
            if isinstance(raw, str):
                suite = raw.strip()
                dims: dict[str, Any] = {}
            elif isinstance(raw, Mapping):
                suite_raw = raw.get("suite")
                if not isinstance(suite_raw, str) or not suite_raw.strip():
                    continue
                suite = suite_raw.strip()
                dims = {}
                match = raw.get("match")
                if isinstance(match, Mapping):
                    for dim, value in match.items():
                        if isinstance(value, (str, int, float, bool)) and value is not None:
                            dims[str(dim)] = value
                for dim in ("hw", "variant", "quant", "strategy", "nodes", "case"):
                    if dim in raw and isinstance(raw[dim], (str, int, float, bool)):
                        dims[dim] = raw[dim]
            else:
                continue
            entries.append({"suite": suite, "scope": scope, "dims": dims})
    return entries


def _entry_matches_job(entry: Mapping[str, Any], job: Mapping[str, Any]) -> bool:
    hw = entry.get("dims", {}).get("hw")
    if hw is not None:
        if isinstance(hw, list):
            if job.get("hardware") not in hw:
                return False
        elif job.get("hardware") != hw:
            return False
    # Multi-node jobs share a suite and are distinguished by the exact case
    # (Nightly normalizes the matrix name into ``case``). A mapping that carries
    # a case only matches that case; a bare suite string matches any case.
    case = entry.get("dims", {}).get("case")
    if case is not None and job.get("case") != case:
        return False
    return True


def _mapping_covers_cell(
    entry: Mapping[str, Any], job: Mapping[str, Any], cell: Mapping[str, Any]
) -> bool:
    """Does a mapped job cover a required cell?

    Hardware must be known and equal (from the job or the mapping). Dimensions
    present on the mapping (``match`` or top-level) must equal the cell's
    dimensions; when the mapping carries no cell dimensions, coverage is
    hardware-level only.
    """
    cell_hw = cell.get("hw")
    job_hw = job.get("hardware")
    dims = entry.get("dims", {})
    entry_hw = dims.get("hw")
    if job_hw is not None:
        if cell_hw is not None and job_hw != cell_hw:
            return False
    elif entry_hw is not None:
        if cell_hw is not None and entry_hw != cell_hw:
            return False
    else:
        # No hardware anywhere: do not claim coverage.
        return False
    if entry_hw is not None and cell_hw is not None and entry_hw != cell_hw:
        return False
    for dim, value in dims.items():
        if dim == "hw":
            continue
        if dim in CELL_DIMENSIONS:
            if cell.get(dim) != value:
                return False
        else:
            if (cell.get("match") or {}).get(dim) != value:
                return False
    return True


def _public_job(job: Mapping[str, Any], entry: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "suite": job["suite"],
        "workflow": job["workflow"],
        "run_id": job.get("run_id"),
        "job_id": job.get("job_id"),
        "status": job["verdict"],
        "verdict": job["verdict"],
        "hardware": job.get("hardware"),
        "case": job.get("case"),
        "partition": job.get("partition"),
        "group": job.get("group"),
        "scope": entry.get("scope"),
        "html_url": job.get("html_url"),
        "created_at": job.get("created_at"),
        "completed_at": job.get("completed_at"),
    }


def _matrix_from_cells(
    required: Sequence[Mapping[str, Any]], mapping_pending: bool
) -> dict[str, dict[str, str]]:
    """Aggregate required-cell coverage into ``{A3: {quant: status}}``."""
    priority = {"pending": 4, "unknown": 3, "missing": 2, "covered": 1}
    matrix: dict[str, dict[str, str]] = {}
    for cell in required:
        hw = str(cell.get("hw") or "unknown").upper()
        quant = str(cell.get("quant") or "unknown")
        status = "pending" if mapping_pending else cell.get("status", "unknown")
        column = matrix.setdefault(hw, {})
        current = column.get(quant)
        if current is None or priority.get(status, 0) > priority.get(current, 0):
            column[quant] = status
    return matrix


def _status_detail(
    status: str,
    *,
    dedicated: Sequence[Mapping[str, Any]],
    shared: Sequence[Mapping[str, Any]],
    config: Day0Config,
    mapping_exists: bool,
) -> str:
    if status == "pending":
        return "CI status pending model list/CI data"
    if status == "untested":
        return "no CI suite mapping configured for this model"
    if status == "none":
        return "CI data source is not available"
    if status == "not_scheduled":
        return f"mapped CI suites have no job in the {config.window_days}-day window"
    if status == "shared_only":
        return (
            f"only shared/generic CI coverage ({len(shared)} suite"
            f"{'s' if len(shared) != 1 else ''}); no model-dedicated job"
        )
    if status == "failing":
        hws = sorted({str(job.get("hardware") or "").upper() for _, job in dedicated if job.get("hardware")})
        hw_text = f" ({', '.join(hws)})" if hws else ""
        failing = sum(1 for _, job in dedicated if job["verdict"] == "failing")
        return (
            f"{failing} of {len(dedicated)} model CI job"
            f"{'s' if len(dedicated) != 1 else ''} failing{hw_text}"
        )
    if status == "in_progress":
        return "model CI job in progress"
    if status == "passing":
        hws = sorted({str(job.get("hardware") or "").upper() for _, job in dedicated if job.get("hardware")})
        hw_text = f" ({', '.join(hws)})" if hws else ""
        return (
            f"{len(dedicated)} model CI job{'s' if len(dedicated) != 1 else ''} passing{hw_text}"
        )
    if status == "no_result":
        passing = sum(1 for _, job in dedicated if job["verdict"] == "passing")
        no_result = sum(
            1 for _, job in dedicated if job["verdict"] in ("no_result", "in_progress")
        )
        return (
            f"{passing} passing, {no_result} with no result; not all model CI jobs pass"
        )
    return "model status unknown"


def _checkpoint_block(
    model: Mapping[str, Any], config: Day0Config
) -> tuple[list[dict[str, Any]], str]:
    if config.checkpoint_source_pending:
        return [], "pending"
    raw_items = model.get("checkpoints") or []
    checkpoints: list[dict[str, Any]] = []
    if not isinstance(raw_items, list):
        return [], "pending"
    for raw in raw_items:
        if isinstance(raw, str):
            text = raw.strip()
            if not text:
                continue
            source = "unknown"
            if "huggingface.co" in text:
                source = "huggingface"
            elif "modelscope" in text:
                source = "modelscope"
            is_url = text.startswith(("http://", "https://"))
            checkpoints.append(
                {
                    "source": source,
                    "id": None if is_url else text,
                    "url": text if is_url else None,
                    "status": "unverified",
                }
            )
        elif isinstance(raw, Mapping):
            source = raw.get("source") if raw.get("source") in CHECKPOINT_SOURCES else "unknown"
            status = raw.get("status") if raw.get("status") in CHECKPOINT_STATUSES else "unverified"
            item = {
                "source": source,
                "id": raw.get("id") if isinstance(raw.get("id"), str) else None,
                "url": raw.get("url") if isinstance(raw.get("url"), str) else None,
                "status": status,
            }
            if item["id"] or item["url"]:
                checkpoints.append(item)
    if not checkpoints:
        return [], "missing"
    if all(item["status"] == "confirmed" for item in checkpoints):
        return checkpoints, "confirmed"
    return checkpoints, "partial"


P11_TEST_HW_RE = re.compile(r"(?<![0-9a-z])(a2|a3|a5)(?![0-9a-z])")


def _test_hardware(item: Mapping[str, Any], config: Day0Config) -> list[str]:
    """Hardware attribution for one registered test item (for matrix test counts).

    Multi-node matrix cases follow the multi-node workflow image (A3 by default;
    override via tests_policy.multi_node_hardware). Registered suites are parsed
    for an A2/A3/A5 token (e.g. ``nightly-acc-test-4-npu-a5``); tests with an
    empty/unknown suite are not attributed to a hardware cell.
    """
    if item.get("multi_node"):
        hw = str(config.tests_policy.get("multi_node_hardware") or "a3").lower()
        return [hw] if hw in P11_HARDWARE else []
    suites = list(item.get("suites") or []) or [str(item.get("suite") or "")]
    hws: set[str] = set()
    for suite in suites:
        for match in P11_TEST_HW_RE.finditer(str(suite).lower()):
            hws.add(match.group(1))
    return sorted(hws)


def _recipe_cell_meta(cell: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "key": cell.get("key"),
        "hw": str(cell.get("hw") or "").lower() or None,
        "quant": cell.get("quant"),
        "strategy": cell.get("strategy"),
        "nodes": cell.get("nodes"),
        "variant": cell.get("variant"),
        "verified": cell.get("verified"),
        "verification_status": cell.get("verification_status"),
        "extra": dict(cell.get("extra") or {}),
        "recipe_path": cell.get("recipe_path"),
    }


def _build_p11_ci_block(
    model: Mapping[str, Any],
    recipe: Mapping[str, Any],
    config: Day0Config,
    now: datetime,
    ci_jobs: Sequence[Mapping[str, Any]] | None,
    ci_available: bool,
    tests_block: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], str, str, str, list[dict[str, Any]]]:
    """Temporary P-11 CI block: required units are model+hardware (A2/A3/A5).

    Cell status: dedicated jobs decide pass/fail; shared jobs are coverage only
    (required + shared but no dedicated => ``shared_only``); required with no
    dedicated/shared coverage => ``missing``; no recipe/static cells =>
    ``not_required``. A2 is included when the matched recipe declares A2 cells.
    """
    mapping_entries = _mapping_entries(model)
    mapping_exists = bool(mapping_entries)
    filtered_jobs: list[dict[str, Any]] = []
    matched: list[tuple[dict[str, Any], dict[str, Any]]] = []
    if mapping_exists and ci_available:
        filtered_jobs, _manual_count = _filter_ci_jobs(ci_jobs or [], config, now)
        for entry in mapping_entries:
            candidates = [
                job
                for job in filtered_jobs
                if job["suite"] == entry["suite"] and _entry_matches_job(entry, job)
            ]
            if not candidates:
                continue
            latest = max(
                candidates,
                key=lambda job: (
                    job["time"],
                    job.get("job_id") if isinstance(job.get("job_id"), int) else 0,
                ),
            )
            matched.append((entry, latest))
    dedicated = [(entry, job) for entry, job in matched if entry["scope"] == "model"]
    shared = [(entry, job) for entry, job in matched if entry["scope"] == "shared"]
    jobs_out = [_public_job(job, entry) for entry, job in matched]

    verdicts = [job["verdict"] for _entry, job in dedicated]
    failing = sum(1 for verdict in verdicts if verdict == "failing")
    in_progress = sum(1 for verdict in verdicts if verdict == "in_progress")
    passing = sum(1 for verdict in verdicts if verdict == "passing")
    no_result = sum(1 for verdict in verdicts if verdict == "no_result")
    if not mapping_exists:
        status = "untested"
    elif not ci_available:
        status = "none"
    elif not dedicated:
        status = "shared_only" if shared else "not_scheduled"
    elif failing:
        status = "failing"
    elif in_progress:
        status = "in_progress"
    elif passing == len(dedicated):
        status = "passing"
    else:
        status = "no_result"
    rated = passing + failing
    if not mapping_exists or not ci_available or not dedicated:
        pass_rate = None
    else:
        pass_rate = round(100.0 * passing / rated, 1) if rated else None

    # Model test counts per hardware (None when tests are pending/unavailable).
    test_hw_paths: dict[str, list[str]] = {hw: [] for hw in P11_HARDWARE}
    tests_known = (
        isinstance(tests_block, Mapping)
        and tests_block.get("available") is True
        and tests_block.get("pending") is not True
        and tests_block.get("total") is not None
    )
    if tests_known:
        for item in tests_block.get("items") or []:
            if not isinstance(item, Mapping):
                continue
            for hw in _test_hardware(item, config):
                if hw in test_hw_paths:
                    test_hw_paths[hw].append(str(item.get("path") or ""))
    for hw in test_hw_paths:
        test_hw_paths[hw].sort()

    recipe_cells_by_hw: dict[str, list[dict[str, Any]]] = {hw: [] for hw in P11_HARDWARE}
    raw_recipe_cells_by_hw: dict[str, list[dict[str, Any]]] = {hw: [] for hw in P11_HARDWARE}
    for raw in recipe.get("ascend_cells") or []:
        if not isinstance(raw, Mapping):
            continue
        meta = _recipe_cell_meta(raw)
        hw = meta.get("hw")
        if hw in recipe_cells_by_hw:
            recipe_cells_by_hw[hw].append(meta)
    # Unfiltered A2/A3/A5 cells explain filtered-out hardware per submodel (P-11
    # recipe_variants filter, e.g. DeepSeek-V4 Pro A5 is flash-official only).
    for raw in recipe.get("ascend_cells_all") or recipe.get("ascend_cells") or []:
        if not isinstance(raw, Mapping):
            continue
        meta = _recipe_cell_meta(raw)
        hw = meta.get("hw")
        if hw in raw_recipe_cells_by_hw:
            raw_recipe_cells_by_hw[hw].append(meta)
    variant_filter = list(recipe.get("required_variant_filter") or [])
    recipe_status = str(recipe.get("status") or "missing")
    excluded_reason = recipe.get("required_excluded_reason")

    # All matched jobs per hardware cell (dedicated + shared); jobs with unknown
    # hardware stay out of A2/A3/A5 cells and are reported separately.
    cell_jobs: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {
        hw: [] for hw in P11_HARDWARE
    }
    unknown_jobs: list[dict[str, Any]] = []
    for entry, job in matched:
        hw = job.get("hardware")
        if hw in cell_jobs:
            cell_jobs[hw].append((entry, job))
        else:
            unknown_jobs.append(_public_job(job, entry))
    for hw in P11_HARDWARE:
        cell_jobs[hw].sort(
            key=lambda pair: (
                str(pair[1].get("suite") or ""),
                str(pair[1].get("case") or ""),
                int(pair[1].get("job_id") or 0),
            )
        )

    matrix: list[dict[str, Any]] = []
    required_units: list[dict[str, Any]] = []
    for hw in P11_HARDWARE:
        recipe_cells = recipe_cells_by_hw[hw]
        required = bool(recipe_cells)
        pairs = cell_jobs[hw]
        ded = [(entry, job) for entry, job in pairs if entry["scope"] == "model"]
        shd = [(entry, job) for entry, job in pairs if entry["scope"] == "shared"]
        jobs_hw = [_public_job(job, entry) for entry, job in pairs]
        raw_cells_hw = raw_recipe_cells_by_hw[hw]
        if recipe_status == "missing":
            cell_recipe_status = "missing"
        elif recipe_status == "pending":
            cell_recipe_status = "pending"
        elif required:
            cell_recipe_status = "matched"
        elif recipe.get("required_status") == "excluded":
            cell_recipe_status = "excluded"
        elif variant_filter and raw_cells_hw and not recipe_cells:
            cell_recipe_status = "filtered_out"
        elif not raw_cells_hw:
            cell_recipe_status = "no_cells"
        else:
            cell_recipe_status = "no_static_cells"
        if not required:
            cell_status = "not_required"
        elif not mapping_exists:
            cell_status = "missing"
        elif not ci_available:
            cell_status = "unknown"
        elif ded:
            hw_verdicts = [job["verdict"] for _entry, job in ded]
            if any(verdict == "failing" for verdict in hw_verdicts):
                cell_status = "failing"
            elif all(verdict == "passing" for verdict in hw_verdicts):
                cell_status = "passing"
            else:
                cell_status = "unknown"
        elif shd:
            cell_status = "shared_only"
        else:
            cell_status = "missing"
        unverified_cells = sum(1 for cell in recipe_cells if cell.get("verified") is not True)
        tests_paths = list(test_hw_paths[hw]) if tests_known else []
        cell = {
            "hardware": hw,
            "recipe_cells": recipe_cells,
            "recipe": recipe_cells,
            "recipe_status": cell_recipe_status,
            "recipe_excluded_reason": (
                excluded_reason
                if cell_recipe_status == "excluded"
                else ("variant_filter" if cell_recipe_status == "filtered_out" else None)
            ),
            "recipe_cells_all": raw_cells_hw,
            "recipe_cells_filtered_out": max(0, len(raw_cells_hw) - len(recipe_cells)),
            "recipe_variant_filter": variant_filter,
            "required": required,
            "status": cell_status,
            "covered": bool(required and (ded or shd)),
            "dedicated": len(ded),
            "shared": len(shd),
            "tests": len(tests_paths) if tests_known else None,
            "test_paths": tests_paths,
            "jobs": jobs_hw,
            "verified": (
                (unverified_cells == 0) if required else None
            ),
            "unverified_cells": unverified_cells if required else 0,
        }
        matrix.append(cell)
        if required:
            required_units.append(cell)

    covered_units = sum(1 for cell in required_units if cell["covered"])
    missing_units = sum(1 for cell in required_units if cell["status"] == "missing")
    shared_only_units = sum(1 for cell in required_units if cell["status"] == "shared_only")
    failing_units = sum(1 for cell in required_units if cell["status"] == "failing")
    passing_units = sum(1 for cell in required_units if cell["status"] == "passing")
    not_required_cells = sum(1 for cell in matrix if not cell["required"])

    group_set = {job.get("group") for _entry, job in dedicated if job.get("group")}
    groups = [group for group in _GROUP_ORDER if group in group_set]
    groups.extend(sorted(group_set - set(groups)))

    ci: dict[str, Any] = {
        "pass_rate": pass_rate,
        "jobs_passed": passing if (mapping_exists and ci_available) else None,
        "jobs_total": rated if (mapping_exists and ci_available) else None,
        "jobs_observed": len(dedicated) if (mapping_exists and ci_available) else None,
        "jobs_failed": failing if (mapping_exists and ci_available) else None,
        "jobs_no_result": no_result if (mapping_exists and ci_available) else None,
        "jobs_in_progress": in_progress if (mapping_exists and ci_available) else None,
        "groups": groups,
        "jobs": jobs_out,
        "coverage_matrix": matrix,
        "hardware_matrix": matrix,
        "mapping_status": "configured" if mapping_exists else "missing",
        "required_rule": "model_hw_p11",
        "required_cells_pending": False,
        "required_cells_provisional": True,
        "required_cells_formal_pending": bool(config.required_cells_pending),
        "required_cells": required_units,
        "required_total": len(required_units),
        "required_covered": covered_units,
        "required_missing": missing_units,
        "required_shared_only": shared_only_units,
        "required_passing": passing_units,
        "required_failing": failing_units,
        "required_not_required": not_required_cells,
        "unknown_hardware_jobs": unknown_jobs,
        "coverage_basis": "model_hw_p11",
        "window_days": config.window_days,
        "include_workflows": list(config.include_workflows),
        "manual_workflows": list(config.manual_workflows),
        "manual_policy": config.manual_policy,
        "shared_only_definition": config.shared_only_definition,
    }
    if not mapping_exists:
        detail = _status_detail(
            "untested", dedicated=[], shared=[], config=config, mapping_exists=False
        )
        field_status = "missing"
    elif not ci_available:
        detail = _status_detail(
            "none", dedicated=[], shared=[], config=config, mapping_exists=True
        )
        field_status = "pending"
    else:
        detail = _status_detail(
            status,
            dedicated=dedicated,
            shared=shared,
            config=config,
            mapping_exists=True,
        )
        field_status = "partial" if not dedicated else "confirmed"
    return ci, status, detail, field_status, required_units


def _build_ci_block(
    model: Mapping[str, Any],
    recipe: Mapping[str, Any],
    config: Day0Config,
    now: datetime,
    ci_jobs: Sequence[Mapping[str, Any]] | None,
    ci_available: bool,
    tests_block: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], str, str, str, list[dict[str, Any]]]:
    """Build the ``ci`` block.

    Returns ``(ci, status, status_detail, fields_status.ci, required_cells)``
    where ``required_cells`` carries the final covered/missing/pending status.

    The shipped/temporary P-11 rule (model+hardware) delegates to
    :func:`_build_p11_ci_block`; the legacy P-09 quant-cell provisional rule is
    retained for explicit ``required_rule: quant_cell_p09`` configs/tests.
    """
    if config.required_rule == "model_hw_p11":
        return _build_p11_ci_block(
            model, recipe, config, now, ci_jobs, ci_available, tests_block
        )
    mapping_entries = _mapping_entries(model)
    mapping_exists = bool(mapping_entries)
    # P-02 workflows are confirmed; CI status no longer waits on P-02. P-09
    # required-cell rules are pending by default, so cell coverage stays pending
    # while the pass rate/status can still be computed from mapped CI jobs.
    required_cells_pending = config.required_cells_pending
    required_cells = [dict(cell) for cell in recipe.get("required_cells", [])]

    def base_ci(
        *,
        mapping_status: str,
        jobs: list[dict[str, Any]],
        cells: list[dict[str, Any]],
        groups: list[str],
    ) -> dict[str, Any]:
        return {
            "pass_rate": None,
            "jobs_passed": None,
            "jobs_total": None,
            "jobs_observed": None,
            "jobs_failed": None,
            "jobs_no_result": None,
            "jobs_in_progress": None,
            "groups": groups,
            "jobs": jobs,
            "coverage_matrix": _matrix_from_cells(
                cells,
                required_cells_pending or not mapping_exists or not ci_available,
            ),
            "mapping_status": mapping_status,
            "required_cells_pending": required_cells_pending,
            "coverage_basis": "mapping_dims_or_hardware",
            "window_days": config.window_days,
            "include_workflows": list(config.include_workflows),
            "manual_workflows": list(config.manual_workflows),
            "manual_policy": config.manual_policy,
            "shared_only_definition": config.shared_only_definition,
        }

    def pending_or_unavailable_cells(default: str = "pending") -> list[dict[str, Any]]:
        cells: list[dict[str, Any]] = []
        for cell in required_cells:
            item = dict(cell)
            item["status"] = default
            item["suites"] = []
            cells.append(item)
        return cells

    if not mapping_exists:
        cells = pending_or_unavailable_cells("pending")
        ci = base_ci(mapping_status="missing", jobs=[], cells=cells, groups=[])
        return (
            ci,
            "untested",
            _status_detail("untested", dedicated=[], shared=[], config=config, mapping_exists=False),
            "missing",
            cells,
        )

    if not ci_available:
        cells = pending_or_unavailable_cells("pending")
        ci = base_ci(mapping_status="configured", jobs=[], cells=cells, groups=[])
        return (
            ci,
            "none",
            _status_detail("none", dedicated=[], shared=[], config=config, mapping_exists=True),
            "pending",
            cells,
        )

    filtered_jobs, _manual_count = _filter_ci_jobs(ci_jobs or [], config, now)
    matched: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for entry in mapping_entries:
        candidates = [
            job
            for job in filtered_jobs
            if job["suite"] == entry["suite"] and _entry_matches_job(entry, job)
        ]
        if not candidates:
            continue
        latest = max(
            candidates,
            key=lambda job: (
                job["time"],
                job.get("job_id") if isinstance(job.get("job_id"), int) else 0,
            ),
        )
        matched.append((entry, latest))

    dedicated = [(entry, job) for entry, job in matched if entry["scope"] == "model"]
    shared = [(entry, job) for entry, job in matched if entry["scope"] == "shared"]
    jobs_out = [_public_job(job, entry) for entry, job in matched]
    group_set = {job.get("group") for _, job in dedicated if job.get("group")}
    groups = [group for group in _GROUP_ORDER if group in group_set]
    groups.extend(sorted(group_set - set(groups)))

    # Evaluate coverage for every required cell, unless P-09 required-cell rules
    # are still pending: then all cells stay pending and coverage is not claimed.
    if required_cells_pending:
        cells = pending_or_unavailable_cells("pending")
    else:
        cells = []
        for cell in required_cells:
            covering = [
                (entry, job)
                for entry, job in matched
                if _mapping_covers_cell(entry, job, cell)
            ]
            item = dict(cell)
            item["status"] = "covered" if covering else "missing"
            item["suites"] = sorted({entry["suite"] for entry, _job in covering})
            cells.append(item)

    # Status from the dedicated jobs (shared jobs count as coverage only).
    verdicts = [job["verdict"] for _entry, job in dedicated]
    failing = sum(1 for verdict in verdicts if verdict == "failing")
    in_progress = sum(1 for verdict in verdicts if verdict == "in_progress")
    passing = sum(1 for verdict in verdicts if verdict == "passing")
    no_result = sum(1 for verdict in verdicts if verdict == "no_result")
    if not dedicated:
        status = "shared_only" if shared else "not_scheduled"
    elif failing:
        status = "failing"
    elif in_progress:
        status = "in_progress"
    elif passing == len(dedicated):
        status = "passing"
    else:
        status = "no_result"

    rated = passing + failing
    ci = base_ci(
        mapping_status="configured",
        jobs=jobs_out,
        cells=cells,
        groups=groups,
    )
    ci.update(
        {
            "jobs_passed": passing,
            "jobs_total": rated,
            "jobs_observed": len(dedicated),
            "jobs_failed": failing,
            "jobs_no_result": no_result,
            "jobs_in_progress": in_progress,
            "pass_rate": round(100.0 * passing / rated, 1) if rated else None,
        }
    )
    ci["coverage_matrix"] = _matrix_from_cells(cells, required_cells_pending)

    if not dedicated:
        field_status = "partial"
    else:
        field_status = "confirmed"
    detail = _status_detail(
        status,
        dedicated=dedicated,
        shared=shared,
        config=config,
        mapping_exists=True,
    )
    return ci, status, detail, field_status, cells


# ---------------------------------------------------------------------------
# Signals and model records
# ---------------------------------------------------------------------------


def _model_signals(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    signals: list[dict[str, Any]] = []
    recipe = record.get("recipe") or {}
    key = record["key"]
    required = recipe.get("required_cells") or []
    image = recipe.get("image") or {}
    missing_hws: list[str] = []
    for hw in ("a3", "a5"):
        if not any((cell.get("hw") or cell.get("hardware")) == hw for cell in required):
            continue
        image_state = image.get(hw) or {}
        if image_state.get("status") == "missing":
            missing_hws.append(hw.upper())
    if missing_hws:
        signals.append(
            {
                "type": "missing_image",
                "severity": "info",
                "message": (
                    f"Recipe does not declare an {', '.join(missing_hws)} image; "
                    "missing images are non-blocking (NQ-07 A)."
                ),
                "url": recipe.get("cookbook_url"),
                "model": key,
                "count": len(missing_hws),
            }
        )
    ci = record.get("ci") or {}
    if record.get("status") == "failing":
        failing_jobs = [
            job
            for job in ci.get("jobs", [])
            if job.get("scope") == "model" and job.get("verdict") == "failing"
        ]
        signals.append(
            {
                "type": "ci_failing",
                "severity": "warning",
                "message": record.get("status_detail") or "model CI job is failing",
                "url": failing_jobs[0].get("html_url") if failing_jobs else recipe.get("cookbook_url"),
                "model": key,
                "count": len(failing_jobs) or 1,
            }
        )
    if ci.get("mapping_status") == "configured":
        missing_cells = [cell for cell in required if cell.get("status") == "missing"]
        if missing_cells:
            if ci.get("required_rule") == "model_hw_p11":
                missing_label = "required model+hardware unit"
                missing_tail = "have no mapped CI coverage (dedicated or shared)"
            else:
                missing_label = "required recipe cell"
                missing_tail = "have no mapped CI coverage"
            signals.append(
                {
                    "type": "coverage_gap",
                    "severity": "warning",
                    "message": (
                        f"{len(missing_cells)} {missing_label}"
                        f"{'s' if len(missing_cells) != 1 else ''} {missing_tail}"
                    ),
                    "url": recipe.get("cookbook_url"),
                    "model": key,
                    "count": len(missing_cells),
                }
            )
    return signals


def _build_model_record(
    model: Mapping[str, Any],
    recipe_entries: Sequence[Mapping[str, Any]],
    *,
    recipe_available: bool,
    config: Day0Config,
    now: datetime,
    ci_jobs: Sequence[Mapping[str, Any]] | None,
    ci_available: bool,
    prs_snapshot: Mapping[str, Any] | None = None,
    tests_snapshot: Mapping[str, Any] | None = None,
    recipe_commit: str | None = None,
) -> dict[str, Any]:
    key = str(model["key"]).strip()
    name = str(model["name"]).strip()
    family = str(model["family"]).strip()
    raw_variants = model.get("variants")
    if isinstance(raw_variants, list):
        variants: str | None = ", ".join(str(item) for item in raw_variants if str(item).strip()) or None
    elif isinstance(raw_variants, str) and raw_variants.strip():
        variants = raw_variants.strip()
    else:
        variants = None
    aliases = [str(item) for item in model.get("aliases") or [] if str(item).strip()]

    matched, match_info = _match_recipes(model, recipe_entries)
    recipe, recipe_field = _build_recipe_block(
        model, matched, match_info, recipe_available=recipe_available
    )
    tests_block = build_tests_block(
        model,
        tests_snapshot,
        source_commit=(
            tests_snapshot.get("source_commit") if isinstance(tests_snapshot, Mapping) else None
        )
        or recipe_commit,
    )
    ci, status, status_detail, ci_field, cells = _build_ci_block(
        model, recipe, config, now, ci_jobs, ci_available, tests_block=tests_block
    )
    recipe["required_cells"] = cells
    if ci.get("required_rule") == "model_hw_p11":
        # P-11: required cells are model+hardware units; matrix already carries
        # all A2/A3/A5 hardware cells (including empty/not_required rows).
        recipe["required_rule"] = ci["required_rule"]
        recipe["hardware_matrix"] = ci.get("hardware_matrix") or []
    checkpoints, checkpoint_field = _checkpoint_block(model, config)
    prs_block, prs_field = build_prs_block(
        model,
        prs_snapshot,
        source=str(config.prs_policy.get("source", "npu-prs")),
        revert_badge=bool(config.prs_policy.get("revert_badge", True)),
    )

    record: dict[str, Any] = {
        "key": key,
        "family": family,
        "name": name,
        "variants": variants,
        "aliases": aliases,
        "status": status,
        "status_detail": status_detail,
        "fields_status": {
            "ci": ci_field,
            "recipe": recipe_field,
            "checkpoints": checkpoint_field,
            "deployment": "pending",
            "prs": prs_field,
        },
        "ci": ci,
        "checkpoints": checkpoints,
        "recipe": recipe,
        "deployment": {"kinds": [], "status": "pending", "pending": True},
        "prs": prs_block,
        "tests": tests_block,
    }
    record["signals"] = _model_signals(record)
    return record


def _build_summary(
    records: Sequence[Mapping[str, Any]],
    config: Day0Config,
    *,
    ci_available: bool,
) -> dict[str, Any]:
    by_status = {status: 0 for status in STATUS_ENUM}
    for record in records:
        status = record.get("status", "unknown")
        by_status[status] = by_status.get(status, 0) + 1
    with_recipe = sum(
        1
        for record in records
        if record["fields_status"].get("recipe") in ("confirmed", "partial")
    )
    if not ci_available:
        with_ci: int | None = None
        ci_summary = {"jobs_passing": None, "jobs_rated": None, "pass_rate": None}
    else:
        with_ci = sum(
            1
            for record in records
            if len((record.get("ci") or {}).get("jobs") or []) > 0
        )
        jobs_passed = sum(
            int((record.get("ci") or {}).get("jobs_passed") or 0) for record in records
        )
        jobs_rated = sum(
            int((record.get("ci") or {}).get("jobs_total") or 0) for record in records
        )
        ci_summary = {
            "jobs_passing": jobs_passed,
            "jobs_rated": jobs_rated,
            "pass_rate": round(100.0 * jobs_passed / jobs_rated, 1)
            if jobs_rated
            else None,
        }
    if config.checkpoint_source_pending:
        with_checkpoint: int | None = None
    else:
        with_checkpoint = sum(1 for record in records if record.get("checkpoints"))

    base_summary = {
        "models": len(records),
        "by_status": by_status,
        "with_ci": with_ci,
        "with_recipe": with_recipe,
        "with_checkpoint": with_checkpoint,
        "deployable": None,
        "ci": ci_summary,
    }
    if config.required_rule == "model_hw_p11":
        # Temporary P-11: summary.required_cells is the INTEGER count of required
        # model+hardware units (provisional); details/counts live alongside.
        # Formal P-09 remains pending and is still listed in `pending`.
        required_units = [
            cell
            for record in records
            for cell in (record.get("recipe") or {}).get("required_cells") or []
        ]
        matrix_cells = [
            cell
            for record in records
            for cell in ((record.get("ci") or {}).get("hardware_matrix") or [])
        ]
        total_units = len(required_units)
        covered_units = sum(1 for cell in required_units if cell.get("covered") is True)
        missing_units = sum(1 for cell in required_units if cell.get("status") == "missing")
        shared_only_units = sum(1 for cell in required_units if cell.get("status") == "shared_only")
        passing_units = sum(1 for cell in required_units if cell.get("status") == "passing")
        failing_units = sum(1 for cell in required_units if cell.get("status") == "failing")
        not_required_cells = sum(1 for cell in matrix_cells if cell.get("required") is not True)
        base_summary.update(
            {
                "required_cells": total_units,
                "required_cells_detail": {
                    "covered": covered_units,
                    "missing": missing_units,
                    "total": total_units,
                    "shared_only": shared_only_units,
                    "passing": passing_units,
                    "failing": failing_units,
                    "not_required": not_required_cells,
                    "provisional": bool(config.required_cells_provisional),
                    "rule": "model_hw_p11",
                },
                "required_rule": "model_hw_p11",
                "required_cells_provisional": bool(config.required_cells_provisional),
            }
        )
        return base_summary

    total_cells = sum(
        len((record.get("recipe") or {}).get("required_cells") or [])
        for record in records
    )
    has_mapping = any(_mapping_entries(model) for model in config.models)
    if config.required_cells_pending:
        # P-09 pending: no final required-cell coverage or total is claimed, even
        # though CI pass rate/status above can be computed.
        covered: int | None = None
        missing: int | None = None
        total: int | None = None
    elif not has_mapping or not ci_available:
        covered = None
        missing = None
        total = total_cells if records else None
    else:
        covered = sum(
            1
            for record in records
            for cell in (record.get("recipe") or {}).get("required_cells") or []
            if cell.get("status") == "covered"
        )
        missing = sum(
            1
            for record in records
            for cell in (record.get("recipe") or {}).get("required_cells") or []
            if cell.get("status") == "missing"
        )
        total = total_cells
    base_summary["required_cells"] = {
        "covered": covered,
        "missing": missing,
        "total": total,
    }
    return base_summary


# ---------------------------------------------------------------------------
# Document assembly
# ---------------------------------------------------------------------------


def _ci_images_block(
    records: Sequence[Mapping[str, Any]],
    stats: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Build the AMD-shaped CI-image selector payload from recipe images.

    AMD's Day-0 image selector chooses which ROCm image's CI runs count. NPU
    CI job records do not carry the Docker image they ran (the Nightly snapshot
    only has workflow/hardware labels), so the selector is filled from the
    cookbook recipes' parsed ``dockerImages`` for A3/A5 instead: each distinct
    ``A3 · <tag>`` / ``A5 · <tag>`` recipe image is an option, and selecting it
    filters the model rows that declare that image. CI results/status/summary
    are NOT recomputed per image (there is no CI-image mapping); the page and
    this payload state that explicitly. Missing recipe images are shown as
    ``recipe 未声明`` in the model's Recipe image column and add no option.
    """
    grouped: dict[str, dict[str, Any]] = {}
    models_with_image = 0
    for record in records:
        recipe = record.get("recipe") if isinstance(record.get("recipe"), Mapping) else {}
        images = recipe.get("image") if isinstance(recipe.get("image"), Mapping) else {}
        has_image = False
        for hw in ("a3", "a5"):
            image = images.get(hw) if isinstance(images.get(hw), Mapping) else {}
            value = image.get("value")
            if not isinstance(value, str) or not value.strip():
                continue
            value = value.strip()
            has_image = True
            key = f"{hw}:{value}"
            entry = grouped.setdefault(
                key,
                {
                    "key": key,
                    "hardware": hw,
                    "tag": value,
                    "label": f"{hw.upper()} · {value}",
                    "source": "recipe",
                    "models": [],
                },
            )
            model_key = str(record.get("key") or "")
            if model_key and model_key not in entry["models"]:
                entry["models"].append(model_key)
        if has_image:
            models_with_image += 1
    images_list = sorted(
        grouped.values(),
        key=lambda item: (item["hardware"], item["tag"].casefold(), item["key"]),
    )
    readiness: dict[str, dict[str, Any]] = {}
    for hw in ("a3", "a5"):
        if stats is None:
            readiness[hw] = {
                "recipes_with_cells": None,
                "recipes_with_image": None,
                "recipes_missing_image": None,
            }
        else:
            readiness[hw] = {
                "recipes_with_cells": stats.get(f"recipes_with_{hw}_cells"),
                "recipes_with_image": stats.get(f"npu_recipes_with_{hw}_image"),
                "recipes_missing_image": stats.get(f"npu_recipes_missing_{hw}_image"),
            }
    pending = not images_list
    if images_list:
        note = (
            "Recipe-declared A3/A5 images only. CI jobs in the Nightly snapshot do not carry "
            "the Docker image they ran, so selecting an image filters the model rows that "
            "declare it; CI results, statuses and summary cards are not recomputed per image. "
            "Images are documentation claims, not registry checks."
        )
    elif stats is None:
        note = "Recipe parser unavailable; no recipe image is claimed (pending)."
    elif records:
        note = "No matched model recipe declares an A3/A5 image (recipe 未声明); the selector stays pending."
    else:
        note = "Model list pending (P-01); no recipe image is claimed."
    return {
        "source": "recipe",
        "selector_mode": "recipe_image_model_filter",
        "images": images_list,
        "default_image": "",
        "pending": pending,
        "models_with_image": models_with_image,
        "models_without_image": max(0, len(records) - models_with_image),
        "readiness": readiness,
        "ci_image_mapping": "unavailable",
        "note": note,
    }


def _recipe_parser_block(
    stats: Mapping[str, Any] | None,
    *,
    config: Day0Config,
    recipe_commit: str | None,
    limitations: Sequence[str],
    error: str | None,
) -> dict[str, Any]:
    if stats is None:
        return {
            "status": "unavailable",
            "recipes_root": config.recipe_root,
            "recipe_commit": recipe_commit,
            "files_scanned": None,
            "recipes_parsed": None,
            "recipe_configs": None,
            "benchmark_files": None,
            "index_files": None,
            "parse_failures": None,
            "parse_ok": None,
            "parse_partial": None,
            "recipes_with_npu_cells": None,
            "npu_cells": None,
            "npu_cells_verified": None,
            "npu_cells_unverified": None,
            "npu_cells_verification_unknown": None,
            "recipes_with_a3_cells": None,
            "recipes_with_a5_cells": None,
            "npu_recipes_with_a3_image": None,
            "npu_recipes_with_a5_image": None,
            "npu_recipes_missing_a3_image": None,
            "npu_recipes_missing_a5_image": None,
            "npu_hardware_without_static_cells": None,
            "npu_benchmark_matches": None,
            "recipes_with_checkpoint_candidates": None,
            "checkpoint_candidates": None,
            "recipes_with_explicit_checkpoints": None,
            "recipes_with_hf_links": None,
            "hf_links": None,
            "limitations": list(limitations),
            "limitation_counts": None,
            "error": error,
            "note": (
                "Readiness only: recipe parsing is unavailable, so no recipe "
                "readiness counts are reported. Recipe data is not model coverage."
            ),
        }
    failures = int(stats.get("parse_failures") or 0)
    return {
        "status": "ready" if failures == 0 else "partial",
        "recipes_root": config.recipe_root,
        "recipe_commit": recipe_commit,
        "files_scanned": stats.get("files_scanned"),
        "recipes_parsed": stats.get("recipes_parsed"),
        "recipe_configs": stats.get("recipe_configs"),
        "benchmark_files": stats.get("benchmark_files"),
        "index_files": stats.get("index_files"),
        "parse_failures": stats.get("parse_failures"),
        "parse_ok": stats.get("parse_ok"),
        "parse_partial": stats.get("parse_partial"),
        "recipes_with_npu_cells": stats.get("recipes_with_npu_cells"),
        "npu_cells": stats.get("npu_cells"),
        "npu_cells_verified": stats.get("npu_cells_verified"),
        "npu_cells_unverified": stats.get("npu_cells_unverified"),
        "npu_cells_verification_unknown": stats.get("npu_cells_verification_unknown"),
        "recipes_with_a3_cells": stats.get("recipes_with_a3_cells"),
        "recipes_with_a5_cells": stats.get("recipes_with_a5_cells"),
        "npu_recipes_with_a3_image": stats.get("npu_recipes_with_a3_image"),
        "npu_recipes_with_a5_image": stats.get("npu_recipes_with_a5_image"),
        "npu_recipes_missing_a3_image": stats.get("npu_recipes_missing_a3_image"),
        "npu_recipes_missing_a5_image": stats.get("npu_recipes_missing_a5_image"),
        "npu_hardware_without_static_cells": stats.get("npu_hardware_without_static_cells"),
        "npu_benchmark_matches": stats.get("npu_benchmark_matches"),
        "recipes_with_checkpoint_candidates": stats.get("recipes_with_checkpoint_candidates"),
        "checkpoint_candidates": stats.get("checkpoint_candidates"),
        "recipes_with_explicit_checkpoints": stats.get("recipes_with_explicit_checkpoints"),
        "recipes_with_hf_links": stats.get("recipes_with_hf_links"),
        "hf_links": stats.get("hf_links"),
        "limitations": list(limitations),
        "limitation_counts": dict(stats.get("limitation_counts") or {}),
        "error": None,
        "note": (
            "Readiness only: parsed recipe files/cells are not model coverage and "
            "are never added to the model list. "
            + (
                "The model list is provisional (P-01 final / P-10 pending); the final list still needs business confirmation."
                if config.models and config.models_provisional
                else (
                    "The model list is pending (P-01)."
                    if config.model_list_pending
                    else "The model list comes from config/day0_models.yml."
                )
            )
            + (
                " Required-cell rules: formal P-09 business confirmation is pending; "
                "matrix/required are computed provisionally under the temporary P-11 "
                "model+hardware rule (A2/A3/A5; A2 not excluded; dynamic/no-static-cell recipes excluded)."
                if config.required_rule == "model_hw_p11"
                else (
                    " Required-cell rules are pending (P-09); all static A3/A5 cells are provisional"
                    " (A2 and dynamic/no-static-cell recipes excluded)."
                    if config.required_cells_pending
                    else ""
                )
            )
        ),
    }


def _modules_block(
    config: Day0Config,
    *,
    recipe_status: str,
    ci_available: bool,
    prs_available: bool,
    tests_available: bool,
) -> dict[str, Any]:
    pending_ids = {item["key"]: item.get("id") for item in config.pending_details()}

    def state(status: str, key: str | None = None) -> dict[str, Any]:
        return {
            "status": status,
            "pending": [pending_ids[key]] if key and key in pending_ids else [],
        }

    model_pending = config.model_list_pending
    has_models = bool(config.models)
    required_pending = config.required_cells_pending
    required_provisional = (
        config.required_rule == "model_hw_p11" and config.required_cells_provisional
    )
    signals_status = (
        "pending"
        if not has_models
        else (
            "partial"
            if (required_pending or model_pending or not ci_available or not prs_available)
            else "ready"
        )
    )
    required_state = {
        "status": (
            "provisional"
            if required_provisional
            else ("pending" if required_pending else "ready")
        ),
        "pending": [pending_ids["required_cells"]] if required_pending and "required_cells" in pending_ids else [],
    }
    if required_provisional:
        required_state["rule"] = "model_hw_p11"
        required_state["formal_pending"] = True
    return {
        "models": state("pending" if model_pending else "ready", "model_list" if model_pending else None),
        # Provisional models still compute CI from the confirmed workflows; CI is
        # only pending while there is no model list at all (P-01).
        "ci": state(
            "pending" if not has_models else ("ready" if ci_available else "unavailable"),
            "model_list" if not has_models else None,
        ),
        "recipes": {
            "status": recipe_status,
            "pending": [pending_ids["required_cells"]] if required_pending and "required_cells" in pending_ids else [],
        },
        "required_cells": required_state,
        "checkpoints": state(
            "pending" if config.checkpoint_source_pending else "ready",
            "checkpoint_source" if config.checkpoint_source_pending else None,
        ),
        "signals": {"status": signals_status, "pending": []},
        "deployment": {"status": "pending", "pending": []},
        # Confirmed PR attribution is main-repo label:npu + title aliases; it is
        # ready when the NPU PR snapshot is loaded, pending while the snapshot is
        # missing (or there is no model list). P-04/P-05 (other repos/sections)
        # remain separate NPU PRs page inputs, not Day-0 attribution inputs.
        "prs": {"status": "ready" if (has_models and prs_available) else "pending", "pending": []},
        # Registered NPU test attribution: ready when the local test inventory +
        # multi-node workflow are loaded; pending on missing/parser failure.
        "tests": {"status": "ready" if (has_models and tests_available) else "pending", "pending": []},
    }


def _source_block(
    config: Day0Config,
    *,
    recipe_commit: str | None,
    stats: Mapping[str, Any] | None,
    ci_available: bool,
    prs_snapshot: Mapping[str, Any] | None = None,
    tests_snapshot: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    tree_ref = recipe_commit or "main"
    has_models = bool(config.models)
    prs_available = prs_snapshot is not None
    tests_available = tests_snapshot is not None
    return {
        "models_config_version": config.version,
        "models_config_path": (
            str(config.source_path).replace("\\", "/")
            if config.source_path is not None
            else None
        ),
        "recipe_commit": recipe_commit,
        "recipe_repo": config.repo,
        "recipes_dir": config.recipe_root,
        "recipe_tree_url": f"https://github.com/{config.repo}/tree/{tree_ref}/{config.recipe_root}",
        "recipes_parsed": stats.get("recipes_parsed") if stats else None,
        "recipe_configs": stats.get("recipe_configs") if stats else None,
        "npu_cells": stats.get("npu_cells") if stats else None,
        "prs_source": (
            str(config.prs_policy.get("source", "npu-prs")) if has_models else "pending"
        ),
        "prs_source_pending": (not prs_available) if has_models else True,
        "prs_data_loaded": prs_available,
        "prs_identity": "label:npu",
        "prs_attribution": "title_aliases",
        "prs_window_start": prs_snapshot.get("window_start") if prs_snapshot else None,
        "prs_window_end": prs_snapshot.get("window_end") if prs_snapshot else None,
        "prs_snapshot_generated_at": prs_snapshot.get("generated_at") if prs_snapshot else None,
        "tests_source": "registered-npu-tests" if has_models else "pending",
        "tests_source_pending": (not tests_available) if has_models else True,
        "tests_data_loaded": tests_available,
        "tests_root": config.tests_policy.get("root"),
        "tests_multi_node_workflow": config.tests_policy.get("multi_node_workflow"),
        "tests_source_commit": recipe_commit,
        "tests_multi_node_cases": (
            tests_snapshot.get("multi_node_cases") if tests_snapshot else None
        ),
        "ci_source": config.ci_source,
        "ci_source_pending": False,
        "ci_data_loaded": bool(ci_available),
        "required_cells_pending": config.required_cells_pending,
        "required_cells_formal_pending": config.required_cells_pending,
        "required_rule": config.required_rule,
        "required_cells_provisional": bool(config.required_cells_provisional),
        "required_cells_computation_pending": (
            config.required_rule == "quant_cell_p09" and config.required_cells_pending
        ),
        "cookbook_base_url": config.cookbook_base_url,
    }


def _coerce_config(
    config: Day0Config | str | os.PathLike[str] | Mapping[str, Any] | None,
    *,
    at: str,
) -> tuple[Day0Config, list[dict[str, str]], bool]:
    warnings: list[dict[str, str]] = []
    degraded = False
    if isinstance(config, Day0Config):
        return config, warnings, False
    source_path: str | None = None
    try:
        if config is None:
            default = Path("config/day0_models.yml")
            if default.is_file():
                return load_config(default), warnings, False
            raise Day0ConfigError(f"no Day-0 config provided and {default} was not found")
        if isinstance(config, (str, os.PathLike)):
            source_path = str(config)
            return load_config(config), warnings, False
        if isinstance(config, Mapping):
            return parse_config_dict(config, source="<inline config>"), warnings, False
        raise Day0ConfigError(
            f"unsupported config type: {type(config).__name__}"
        )
    except (Day0ConfigError, OSError, ValueError) as exc:
        warnings.append(
            _warning(
                "CONFIG_LOAD_FAILED",
                (
                    f"Day-0 config could not be loaded: {exc}. "
                    "Continuing with an empty model list; pending inputs remain pending."
                ),
                source_path or "<config>",
                at,
            )
        )
        degraded = True
        return _fallback_config(source_path), warnings, degraded


def collect_day0(
    client: Any,
    config: Day0Config | str | os.PathLike[str] | Mapping[str, Any] | None,
    site_dir: str | os.PathLike[str],
    data_dir: str | os.PathLike[str],
    now: datetime | None = None,
    *,
    ci_jobs: Sequence[Mapping[str, Any]] | None = None,
    ai_reports_dir: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Collect Day-0 recipe readiness, apply pending status rules and publish.

    ``now`` must be timezone-aware (or ``None`` for the current UTC instant).
    ``config`` may be a :class:`Day0Config`, a path to ``day0_models.yml``, or a
    raw mapping; an unreadable config becomes an actionable warning and an
    empty-model status document rather than an invalid/partial JSON file.

    ``ci_jobs`` lets a caller (or a test) supply normalized CI observations;
    when omitted and a model list is configured, jobs are read from the
    published Nightly run details under ``site_dir/api/nightly-ci/runs``
    (P-02 workflows are confirmed). With no model list, no CI data is loaded and
    no CI-source warning is raised. When a model list is configured, NPU PR
    attribution reads ``site_dir/api/npu-prs/merged-trend.json`` and ``open.json``;
    a missing snapshot yields ``PRS_SOURCE_MISSING`` and pending PR blocks
    (null counts, never 0). ``required_cells_pending`` (P-09) keeps
    required-cell coverage/statuses and the summary required-cell block pending
    even when CI pass-rate/status is computed. ``client`` is accepted for
    interface symmetry and is unused.

    The CI-image selector is filled from the parsed cookbook recipe images
    (A3/A5 tags + recipe-image readiness); CI jobs carry no image metadata, so
    the selector filters models declaring a recipe image and does not recompute
    CI results. Cause/Fix PRs and problems come from the CI Monitor AI reports
    (``site_dir/api/nightly-ci/ai-report/`` or tracked ``ai-reports/``), mapped
    to models by exact job id, multi-node case name, or registered test file
    path; ``ai_reports_dir`` overrides the source directory for tests/operations.

    The document is written atomically to ``site_dir/api/day0/status.json`` and
    returned.
    """
    _ = client  # No network access is needed in v1; kept for CLI symmetry.
    if now is None:
        now = datetime.now(UTC)
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ValueError("now must be a timezone-aware datetime")
    now = now.astimezone(UTC)
    generated_at = _iso_utc(now)

    site_path = Path(site_dir)
    data_path = Path(data_dir)
    warnings: list[dict[str, str]] = []
    degraded = False

    resolved_config, config_warnings, config_degraded = _coerce_config(
        config, at=generated_at
    )
    warnings.extend(config_warnings)
    degraded = degraded or config_degraded

    repo_dir = Path(resolved_config.recipe_cache_dir)
    if not repo_dir.is_absolute():
        repo_dir = data_path / repo_dir
    recipe_root = Path(resolved_config.recipe_root)
    if not recipe_root.is_absolute():
        recipe_root = repo_dir / recipe_root

    recipe_commit, commit_error = _resolve_recipe_commit(
        repo_dir, resolved_config.recipe_commit
    )

    catalog: dict[str, Any] | None = None
    recipe_error: str | None = None
    try:
        catalog = build_catalog(
            recipe_root, repo=resolved_config.repo, commit=recipe_commit
        )
    except FileNotFoundError as exc:
        recipe_error = str(exc)
        degraded = True
        warnings.append(
            _warning(
                "RECIPE_SOURCE_MISSING",
                (
                    f"Recipe source not found at {recipe_root}: {exc}. "
                    "Day-0 recipe readiness is unavailable; populate the local sglang "
                    "cache (data/cache/sglang) to parse the cookbook configs."
                ),
                str(recipe_root),
                generated_at,
            )
        )
    except Exception as exc:  # Root-level failure: report, keep JSON valid.
        recipe_error = f"{type(exc).__name__}: {exc}"
        degraded = True
        warnings.append(
            _warning(
                "RECIPE_PARSE_FAILED",
                f"Recipe catalog could not be built from {recipe_root}: {recipe_error}",
                str(recipe_root),
                generated_at,
            )
        )

    if catalog is not None:
        failed_entries = [
            entry
            for entry in catalog.get("recipes", [])
            if entry.get("parse_status") == "failed"
        ]
        for entry in failed_entries:
            warnings.append(
                _warning(
                    "RECIPE_PARSE_FAILED",
                    f"{entry.get('path')}: {entry.get('error', 'parse failed')}",
                    str(entry.get("path")),
                    generated_at,
                )
            )
        if failed_entries:
            degraded = True

    if recipe_commit is None and catalog is not None:
        degraded = True
        warnings.append(
            _warning(
                "RECIPE_COMMIT_UNKNOWN",
                (
                    "Could not resolve the recipe source commit from the local sglang "
                    f"checkout ({commit_error or 'unknown reason'}). Recipe source links "
                    "fall back to main; set sources.recipe_commit in config/day0_models.yml "
                    "to pin it."
                ),
                str(repo_dir),
                generated_at,
            )
        )

    stats = catalog.get("stats") if catalog is not None else None
    recipe_limitations = (
        list(catalog.get("limitations", [])) if catalog is not None else []
    )
    if recipe_error is not None:
        recipe_limitations.append(recipe_error)
    recipe_parser = _recipe_parser_block(
        stats,
        config=resolved_config,
        recipe_commit=recipe_commit,
        limitations=recipe_limitations,
        error=recipe_error,
    )

    # P-02 workflows are confirmed. CI observations are loaded only once a model
    # list exists (P-01); with no models there is nothing to map, so no CI-source
    # warning/degraded state is raised for the pending page.
    ci_available = False
    ci_loaded = False
    ci_observations: list[Mapping[str, Any]] | None = None
    if ci_jobs is not None:
        ci_observations = list(ci_jobs)
        ci_available = True
        ci_loaded = True
    elif resolved_config.models:
        ci_observations, ci_available, ci_warnings = _load_ci_jobs(
            site_path, resolved_config, at=generated_at
        )
        ci_loaded = True
        warnings.extend(ci_warnings)
        if ci_warnings:
            degraded = True
        if not ci_available:
            degraded = True

    # NPU PR attribution (label:npu + title aliases) is loaded once a model list
    # exists. A missing/invalid snapshot leaves every model's prs block pending
    # (counts null, never 0) with a warning.
    prs_snapshot: dict[str, Any] | None = None
    prs_warnings: list[dict[str, str]] = []
    if resolved_config.models:
        prs_snapshot, prs_warnings = load_prs_snapshot(
            site_path, resolved_config.prs_policy, at=generated_at
        )
        warnings.extend(prs_warnings)
        if prs_warnings:
            degraded = True
    prs_available = prs_snapshot is not None

    # Registered NPU tests (local clone registry + nightly multi-node matrix) are
    # loaded once a model list exists. Missing/parser failure => pending + warning.
    tests_snapshot: dict[str, Any] | None = None
    tests_warnings: list[dict[str, str]] = []
    if resolved_config.models:
        tests_snapshot, tests_warnings = load_npu_tests(
            repo_dir,
            resolved_config.tests_policy,
            at=generated_at,
            source_commit=recipe_commit,
        )
        warnings.extend(tests_warnings)
        if tests_warnings:
            degraded = True
    tests_available = tests_snapshot is not None

    recipe_entries: list[Mapping[str, Any]] = (
        list(catalog.get("recipes", [])) if catalog is not None else []
    )
    recipe_available = catalog is not None
    records: list[dict[str, Any]] = []
    signals: list[dict[str, Any]] = []
    if resolved_config.models:
        for model in resolved_config.models:
            record = _build_model_record(
                model,
                recipe_entries,
                recipe_available=recipe_available,
                config=resolved_config,
                now=now,
                ci_jobs=ci_observations,
                ci_available=ci_available,
                prs_snapshot=prs_snapshot,
                tests_snapshot=tests_snapshot,
                recipe_commit=recipe_commit,
            )
            records.append(record)
            signals.extend(record["signals"])
        summary = _build_summary(
            records, resolved_config, ci_available=ci_available
        )
        available = True
    else:
        summary = _empty_summary()
        available = False

    # CI Monitor AI reports -> Cause/Fix PRs/problems per model (exact job
    # id/case/test-file joins; no free-text model-name guessing).
    if resolved_config.models:
        ai_source, ai_warnings = load_ai_reports(
            site_path,
            at=generated_at,
            ai_reports_dir=ai_reports_dir,
        )
        warnings.extend(ai_warnings)
        if ai_warnings:
            degraded = True
    else:
        ai_source = {
            "source": AI_REPORTS_SOURCE,
            "available": False,
            "pending": True,
            "source_dir": None,
            "reports": [],
            "dates": [],
            "note": "Model list pending (P-01); Cause/Fix is not evaluated.",
        }
    cause_fix_summary, cause_fix_warnings = attach_cause_fix(
        records, ai_source, at=generated_at
    )
    warnings.extend(cause_fix_warnings)
    if cause_fix_warnings:
        degraded = True

    # CI image selector filled from parsed recipe A3/A5 images.
    ci_images = _ci_images_block(records, stats)

    families: list[str] = []
    for record in records:
        if record["family"] not in families:
            families.append(record["family"])

    models_provisional = bool(resolved_config.models) and resolved_config.models_provisional
    pending = list(resolved_config.pending_keys())
    pending_details = resolved_config.pending_details()
    sources = _source_block(
        resolved_config,
        recipe_commit=recipe_commit,
        stats=stats,
        ci_available=ci_available,
        prs_snapshot=prs_snapshot,
        tests_snapshot=tests_snapshot,
    )
    sources.update(
        {
            "ci_images_source": ci_images["source"],
            "ci_images_count": len(ci_images["images"]),
            "ci_images_selector_mode": ci_images["selector_mode"],
            "ci_image_mapping": ci_images["ci_image_mapping"],
            "models_with_recipe_image": ci_images["models_with_image"],
            "models_without_recipe_image": ci_images["models_without_image"],
            "ai_reports_source": cause_fix_summary["source"],
            "ai_reports_available": cause_fix_summary["available"],
            "ai_reports_pending": cause_fix_summary["pending"],
            "ai_reports_dir": cause_fix_summary["source_dir"],
            "ai_reports_dates": [
                report["date"] for report in cause_fix_summary["reports"]
            ],
            "ai_reports_problems": cause_fix_summary["problems_total"],
            "ai_reports_mapped_problems": cause_fix_summary["problems_mapped"],
            "ai_reports_unmapped_problems": cause_fix_summary["problems_unmapped"],
        }
    )
    p11_rule = resolved_config.required_rule == "model_hw_p11"
    if p11_rule:
        required_rules: dict[str, Any] = {
            "pending": resolved_config.required_cells_pending,
            "pending_id": "P-09",
            "formal_pending": True,
            "rule": "model_hw_p11",
            "required_cells_provisional": bool(resolved_config.required_cells_provisional),
            "granularity": "model_hw",
            "hardware_scope": ["a2", "a3", "a5"],
            "a2": "included_not_excluded",
            "collapse": "multiple quant/strategy/nodes cells for the same model+hardware collapse into one required unit",
            "metadata": ["quant", "strategy", "nodes", "variant", "verified"],
            "unverified": "counted_with_verified_false",
            "no_recipe": "allowed_not_required",
            "dynamic_no_static": "excluded",
            "variant_filter": "model recipe_variants; only recipe cells exposing variant are filtered (DeepSeek-V4 Flash flash-official, Pro pro-official; cells without variant and other models unchanged)",
            "excludes": ["dynamic_no_static_cells"],
            "ci_semantics": "dedicated decides pass/fail; shared coverage only; no dedicated+shared => shared_only; required with no CI coverage => missing",
            "pending_note": "P-09 formal business confirmation remains pending; matrix/required are provisional under P-11",
        }
    else:
        required_rules = {
            "pending": resolved_config.required_cells_pending,
            "provisional_basis": "all_static_a3_a5_cells_from_all_matched_recipes",
            "excludes": ["a2", "dynamic_no_static_cells"],
            "pending_id": "P-09",
        }
    rules = {
        "status": {
            "window_days": resolved_config.window_days,
            "include_workflows": list(resolved_config.include_workflows),
            "manual_workflows": list(resolved_config.manual_workflows),
            "manual_policy": resolved_config.manual_policy,
            "shared_only_definition": resolved_config.shared_only_definition,
            # P-02 answered: workflows are confirmed; mapping is per-model config.
            "workflows_pending": False,
            "mapping": "configured",
            "coverage_basis": "model_hw_p11" if p11_rule else "mapping_dims_or_hardware",
            "ci_source": "nightly-ci run details",
        },
        "required_cells": required_rules,
        "model_list": {
            "pending": resolved_config.model_list_pending,
            "provisional": models_provisional,
            "pending_ids": (
                ["P-01", "P-10"]
                if models_provisional
                else (["P-01"] if resolved_config.model_list_pending else [])
            ),
            "provisional_pending_id": "P-10",
        },
        "prs": {
            "source": resolved_config.prs_policy.get("source", "npu-prs"),
            "identity": "label:npu",
            "attribution": "title_aliases",
            "window": {
                "start": prs_snapshot.get("window_start") if prs_snapshot else None,
                "end": prs_snapshot.get("window_end") if prs_snapshot else None,
                "days": resolved_config.prs_policy.get("window_days", 365),
            },
            "states": ["merged", "open"],
            "denominator": None,
            "all_pr_denominator": False,
            "title_tag_identity": False,
            "author_matching": False,
            "labels_for_identity": ["npu"],
            "deepseek_label_used": False,
            "sections": False,
            "day0_flag": resolved_config.prs_policy.get("day0_flag", "skip"),
            "revert": "badge_only",
            "missing_snapshot": "pending_with_warning",
            "base_only_rule": True,
            "multi_model_titles": True,
        },
        "tests": {
            "definition": "unique registered NPU test files attributable to the model",
            "sources": [
                "test/registered/npu/**/*.py register_npu_ci(...) registrations",
                "nightly-test-npu.yml multi-node matrix test_config cases",
            ],
            "root": resolved_config.tests_policy.get("root"),
            "multi_node_workflow": resolved_config.tests_policy.get("multi_node_workflow"),
            "scheduled": "suite in nightly-*/extra-* (Day-0 workflows) or nightly multi-node matrix",
            "kind": "multi-node for matrix cases; otherwise suite-derived accuracy/perf/test (path fallback for empty-suite non-matrix)",
            "scheduled_prefixes": list(resolved_config.tests_policy.get("scheduled_prefixes", [])),
            "manual_prefixes": list(resolved_config.tests_policy.get("manual_prefixes", [])),
            "include_full_manual": bool(
                resolved_config.tests_policy.get("include_full_manual", True)
            ),
            "disabled": "register_npu_ci marker only; multi-node matrix cases still scheduled",
            "attribution": "model test path aliases (basename tokens, base-only/sibling/variant)",
            "excluded": ["diffusion (Qwen-Image/Wan/FLUX)", "generic/infra", "other models"],
            "missing_source": "pending_with_warning",
            "source_commit": recipe_commit,
        },
        "image": dict(resolved_config.image_policy),
        "checkpoint": dict(resolved_config.checkpoint_policy),
        "ci_images": {
            "source": ci_images["source"],
            "selector_mode": ci_images["selector_mode"],
            "ci_image_mapping": ci_images["ci_image_mapping"],
            "model_filter": True,
            "note": (
                "Recipe-declared A3/A5 images fill AMD's CI image slot. CI jobs do not carry "
                "image metadata; selecting an image filters model rows declaring it and does not "
                "recompute CI results/status/summary. No CI image mapping is claimed."
            ),
        },
        "cause_fix": cause_fix_summary["rules"],
    }

    modules_block = _modules_block(
        resolved_config,
        recipe_status=recipe_parser["status"],
        ci_available=ci_available,
        prs_available=prs_available,
        tests_available=tests_available,
    )
    modules_block["ci_images"] = {
        "status": (
            "ready"
            if ci_images["images"]
            else (
                "pending"
                if (not resolved_config.models or recipe_parser["status"] == "unavailable")
                else "unavailable"
            )
        ),
        "pending": [],
    }
    modules_block["cause_fix"] = {
        "status": (
            "ready"
            if (resolved_config.models and cause_fix_summary["available"])
            else ("pending" if not resolved_config.models else "unavailable")
        ),
        "pending": [],
    }

    document: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "timezone": resolved_config.timezone,
        "source": {
            "repo": resolved_config.repo,
            "commit": recipe_commit or "",
            "collected_by": "collector-cli",
        },
        "degraded": bool(degraded),
        "warnings": warnings,
        "available": available,
        "models_provisional": models_provisional,
        "required_rule": resolved_config.required_rule,
        "required_cells_provisional": bool(resolved_config.required_cells_provisional),
        "families": families,
        "statuses": list(STATUS_ENUM),
        "models": records,
        "summary": summary,
        "signals": signals,
        "sources": sources,
        "pending": pending,
        "pending_details": pending_details,
        "modules": modules_block,
        "rules": rules,
        "recipe_parser": recipe_parser,
        "ci": ci_images,
        "cause_fix": cause_fix_summary,
    }
    write_status(site_path, document)
    return document


__all__ = [
    "STATUS_ENUM",
    "collect_day0",
]
