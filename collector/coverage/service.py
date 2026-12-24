"""Coverage collection orchestration.

``collect_coverage(client, config, site_dir, data_dir, now, history_days=None)``
is the single entry point used by the collector CLI and tests:

1. validate the local sglang clone (:mod:`collector.coverage.source`),
2. parse the current registrations with the clone's upstream AST visitor and
   synthesize multimodal_gen records (:mod:`collector.coverage.parser`),
3. compute the file-path enabled headline, breakdowns, CUDA tiers, pending
   NPU-Excluded/Gap/tier states and NQ-16 special items
   (:mod:`collector.coverage.rules`),
4. backfill daily history + recently-added changes from git
   (:mod:`collector.coverage.history`),
5. atomically publish ``overview.json`` + trends/recently-added under
   ``<site>/api/coverage/`` (:mod:`collector.coverage.export`).

``client`` is accepted for interface symmetry with the other page collectors
and is unused: Coverage reads only the local clone (no GitHub API/token).
"""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from collector.common.timeutil import UTC
from collector.coverage.config import CoverageConfig, load_coverage_config
from collector.coverage.export import iso_utc, write_coverage_files
from collector.coverage.history import collect_history
from collector.coverage.parser import RegistrationParser
from collector.coverage.rules import analyze_coverage
from collector.coverage.source import open_source

SCHEMA_VERSION = "0.1"
COLLECTED_BY = "collector-cli"


def collect_coverage(
    client: Any,
    config: CoverageConfig | str | Path,
    site_dir: str | Path,
    data_dir: str | Path,
    now: datetime | str | None = None,
    history_days: int | None = None,
) -> dict[str, Any]:
    """Collect and publish the Coverage page data; return the overview document.

    Args:
        client: unused (kept for a uniform collector call signature); Coverage
            reads the cached sglang clone only.
        config: a loaded :class:`CoverageConfig` or a path to
            ``config/coverage.yml``.
        site_dir: static site root; files go to ``<site_dir>/api/coverage/``.
        data_dir: data root; the parsed-blob cache goes to
            ``<data_dir>/<history.cache_dir>`` unless the config path is
            absolute.
        now: collection time as an aware datetime or ISO 8601 string (naive
            timestamps are rejected); ``None`` uses the current UTC time.
        history_days: optional override of the configured trend windows with a
            single window (CLI debug flag); the recent-changes window is capped
            at that window.

    Raises:
        ValueError: invalid config/arguments or an unparseable ``now``.
        collector.coverage.source.CoverageSourceError: the sglang clone or its
            AST registry is missing/unusable.
        OSError: a published file could not be written.
    """
    started = time.monotonic()
    config_obj = (
        config if isinstance(config, CoverageConfig) else load_coverage_config(config)
    )
    moment = _parse_now(now)
    generated_at = iso_utc(moment)
    data_root = Path(data_dir)
    site_root = Path(site_dir)

    cache_dir = config_obj.history.cache_dir
    if not cache_dir.is_absolute():
        cache_dir = data_root / cache_dir
    effective_config = replace(
        config_obj,
        history=replace(config_obj.history, cache_dir=cache_dir),
    )

    source = open_source(effective_config.source)
    warnings: list[dict[str, Any]] = []
    if source.dirty:
        warnings.append(
            _warning(
                "SOURCE_DIRTY",
                f"test files under {source.registered_dir} or "
                f"{source.multimodal_gen_dir} have uncommitted changes in "
                f"{source.root}; the snapshot is parsed from the worktree and "
                f"recorded as commit {source.commit[:12]}",
                source.repo,
                generated_at,
            )
        )

    parser = RegistrationParser(source)
    current = parser.parse_current_state(
        include_mm_gen=effective_config.special.multimodal_gen_included
    )
    registrations = parser.flatten_state(current)
    if current.errors:
        warnings.append(
            _warning(
                "PARSE_FAILED",
                f"{len(current.errors)} test file(s) failed upstream AST parsing and "
                "were left out of the counts: "
                + "; ".join(f"{err.path}: {err.message}" for err in current.errors[:3]),
                source.repo,
                generated_at,
            )
        )

    analysis = analyze_coverage(registrations, effective_config, checked_at=generated_at)
    consistency = analysis["consistency"]
    if not consistency["ok"]:
        warnings.append(
            _warning(
                "CONSISTENCY_MISMATCH",
                "Recomputed breakdowns disagree: " + "; ".join(consistency["issues"][:5]),
                source.repo,
                generated_at,
            )
        )

    history = collect_history(
        source,
        effective_config,
        parser,
        current,
        moment,
        history_days=history_days,
    )
    warnings.extend(history.warnings)
    degraded = bool(warnings) or history.degraded

    elapsed = round(time.monotonic() - started, 2)
    rules_block = _rules_block(effective_config)
    overview: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "timezone": effective_config.timezone,
        "source": {
            "repo": source.repo,
            "commit": source.commit,
            "collected_by": COLLECTED_BY,
        },
        "degraded": degraded,
        "warnings": warnings,
        "source_config": {
            "multimodal_gen_included": effective_config.special.multimodal_gen_included,
            "parser": (
                f"{effective_config.source.ci_register_path} "
                "(upstream RegistryVisitor) + upstream multimodal_gen rules"
            ),
            "parser_version": effective_config.parser_version,
            "parser_engine": "upstream-ast",
            "excluded_rules_version": effective_config.excluded.version,
            "tier_rules_version": effective_config.tiers.version,
            "summary_source": effective_config.summary_source,
            "source_repo": effective_config.source.repo,
            "source_commit": source.commit,
            "source_cache_path": str(effective_config.source.cache_path),
            "workflow_matrix_parsing": effective_config.special.workflow_matrix_parsing,
            "full_suite_label": effective_config.special.full_suite_label,
            "empty_suite_handling": effective_config.special.empty_suite_handling,
            "registered_files_parsed": current.registered_files,
            "multimodal_gen_files_seen": len(current.mm_gen),
            "multimodal_gen_unmatched_files": len(current.unmatched_mm_gen),
            "parser_errors": len(current.errors),
            "consistency": consistency,
        },
        "rules": rules_block,
        "pending": _pending_block(effective_config),
        "caveats": _caveats(analysis["summary"], effective_config),
        "summary": analysis["summary"],
        "backend_summary": analysis["backend_summary"],
        "folder_summary": analysis["folder_summary"],
        "tiers": analysis["tiers"],
        "tests_by_folder": analysis["tests_by_folder"],
        "tests_by_suite": analysis["tests_by_suite"],
        "disabled_tests": analysis["disabled_tests"],
        "npu_excluded": analysis["npu_excluded"],
        "npu_gap": analysis["npu_gap"],
        "npu_gap_summary": analysis["npu_gap_summary"],
        "npu_only": analysis["npu_only"],
        "special_items": analysis["special_items"],
        "history": history.meta,
        "collection": {
            "elapsed_seconds": elapsed,
            "history_days": [
                days for days, doc in sorted(history.trends.items()) if doc is not None
            ],
            "history_available": {
                str(days): doc is not None
                for days, doc in sorted(history.trends.items())
            },
            "recently_added_available": history.recently_added is not None,
        },
    }
    write_coverage_files(
        site_root,
        effective_config,
        overview,
        history.trends,
        history.recently_added,
    )
    return overview


# --------------------------------------------------------------------------- #
# Document sections
# --------------------------------------------------------------------------- #


def _parse_now(value: datetime | str | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("now must be a non-empty ISO 8601 timestamp or None")
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"now must be an ISO 8601 timestamp; got {value!r}") from exc
    elif isinstance(value, datetime):
        parsed = value
    else:
        raise TypeError(f"now must be an aware datetime or ISO string; got {type(value).__name__}")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"now must be timezone-aware; got {value!r}")
    return parsed.astimezone(UTC)


def _rules_block(config: CoverageConfig) -> dict[str, Any]:
    rules: dict[str, Any] = {}
    for module in ("mapping", "excluded", "tiers", "headline"):
        state = config.rule_states[module]
        entry: dict[str, Any] = {
            "status": state.status,
            "version": state.version,
            "source": state.source,
        }
        if state.pending_reason:
            entry["pending_reason"] = state.pending_reason
        entry.update(state.form)
        rules[module] = entry
    rules["tiers"]["cuda_status"] = config.tiers.cuda_status
    rules["tiers"]["npu_status"] = config.tiers.npu_status
    rules["excluded"]["rules_version"] = config.excluded.version
    rules["excluded"]["config_source"] = config.excluded.source
    rules["pending_reasons"] = [
        module.upper()
        for module in ("mapping", "excluded", "tiers", "headline")
        if config.rule_states[module].status == "pending"
    ]
    return rules


def _pending_block(config: CoverageConfig) -> list[dict[str, Any]]:
    pending: list[dict[str, Any]] = []
    for module in ("mapping", "excluded", "tiers", "headline"):
        state = config.rule_states[module]
        if state.status == "pending":
            pending.append(
                {
                    "module": module,
                    "status": "pending",
                    "reason": state.pending_reason,
                }
            )
    if config.tiers.npu_status == "pending":
        pending.append(
            {
                "module": "npu_tiers",
                "status": "pending",
                "reason": config.tiers.npu_pending_reason,
            }
        )
    return pending


def _caveats(summary: dict[str, Any], config: CoverageConfig) -> list[dict[str, str]]:
    caveats: list[dict[str, str]] = []
    npu_enabled = summary.get("npu_enabled_files")
    comparable = summary.get("npu_comparable_enabled_files")
    npu_only = summary.get("npu_only_enabled_files")
    cuda_enabled = summary.get("cuda_enabled_files")
    if None not in (npu_enabled, comparable, npu_only, cuda_enabled):
        share = round(comparable * 100.0 / npu_enabled, 2) if npu_enabled else None
        caveats.append(
            {
                "code": "FILE_PATH_COMPARABILITY",
                "severity": "warning",
                "message": (
                    f"File-path matching is narrow: only {comparable} of {npu_enabled} "
                    f"NPU enabled files"
                    + (f" ({share}%)" if share is not None else "")
                    + f" share a path with an NVIDIA enabled file; {npu_only} NPU "
                    f"enabled files are NPU-only. The headline compares "
                    f"{comparable} / {cuda_enabled} enabled files and is not an "
                    "overall measure of NPU test coverage."
                ),
            }
        )
    if config.rule_states["excluded"].status == "pending":
        caveats.append(
            {
                "code": "NPU_EXCLUDED_PENDING",
                "severity": "info",
                "message": (
                    "NPU-Excluded rules are pending (NQ-18). The NVIDIA/CUDA "
                    "denominator is NOT reduced by exclusions, and NPU Gap is not "
                    "computed; the headline is shown with that caveat."
                ),
            }
        )
    if config.tiers.npu_status == "pending":
        caveats.append(
            {
                "code": "NPU_TIERS_PENDING",
                "severity": "info",
                "message": (
                    "NPU tier mapping is pending (NQ-19). Only NVIDIA/CUDA tiers are "
                    "published; the NPU tier column is pending."
                ),
            }
        )
    if config.special.multimodal_gen_included or config.special.full_suite_included:
        caveats.append(
            {
                "code": "SPECIAL_ITEMS",
                "severity": "info",
                "message": (
                    "multimodal_gen tests are included under virtual mm_gen/... "
                    "folders; full-* suites are included and marked manual; empty-suite "
                    "multi-node tests are a separate unknown bucket that is not in the "
                    "headline or gap; workflow matrices are not parsed (NQ-16)."
                ),
            }
        )
    return caveats


def _warning(code: str, message: str, source: str, at: str) -> dict[str, Any]:
    return {"code": code, "message": message, "source": source, "at": at}
