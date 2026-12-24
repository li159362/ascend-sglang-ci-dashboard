"""Coverage rules: matching, headline, excluded/gap, tiers and detail breakdowns.

Confirmed rules implemented here (``docs/design/02-data-contracts.md`` §8.1,
decisions NQ-14..NQ-19):

* Matching key = **file path**. Enabled NPU files whose path matches an enabled
  CUDA file are "comparable"; the rest are NPU-only. The headline is
  ``npu_comparable_enabled_files / cuda_enabled_files * 100`` counted in unique
  enabled files. Registered counts stay in the JSON for audit only.
* ``multimodal_gen`` records are included (virtual ``mm_gen/...`` folders);
  ``full-*`` suites are included and marked ``manual``; empty-suite multi-node
  records are a separate ``unknown`` bucket that is **not** in the headline or
  gap (NQ-16).
* ``NPU-Excluded`` rules are pending (NQ-18): ``npu_excluded = null``,
  ``npu_gap = null`` and the coverage denominator is *not* reduced. The
  headline is still published with that caveat. When excluded rules become
  configured, the same code applies first-match exclusions, removes them from
  the comparable CUDA denominator, and computes gap records from the remaining
  CUDA enabled files.
* Tiers: CUDA naming rules are configured (NQ-19); NPU mapping is pending, so
  ``tiers.npu = null`` and ``tiers.npu_status = "pending"``.

The module is pure (no I/O, no clock): callers pass registrations/config/
timestamps so unit tests can pin every number.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from collector.coverage.config import (
    CoverageConfig,
    ExcludedRule,
    ExcludedRules,
    TierRules,
)
from collector.coverage.parser import (
    BACKEND_DISPLAY_ORDER,
    Registration,
    folder_for_path,
)

UNITS = {
    "files": "unique test files",
    "registrations": "registry records",
}
FULL_SUITE_PREFIX = "full-"
_MM_GEN_MARKER = "multimodal_gen"


# --------------------------------------------------------------------------- #
# Backend/file sets
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class BackendFileStats:
    """File and registration sets for one backend."""

    registered_files: frozenset[str]
    registered_registrations: int
    enabled_files: frozenset[str]  # headline-eligible (non-empty suite)
    enabled_registrations: int
    enabled_all_files: frozenset[str]  # any enabled reg, incl. empty suite
    enabled_all_registrations: int
    disabled_files: frozenset[str]
    disabled_registrations: int
    unknown_suite_enabled_files: frozenset[str]  # enabled empty-suite only
    unknown_suite_enabled_registrations: int
    empty_suite_registrations: int
    empty_suite_disabled_registrations: int


def backend_file_stats(registrations: Iterable[Registration], backend: str) -> BackendFileStats:
    """Compute the file/registration sets for ``backend`` from its records."""
    regs = [reg for reg in registrations if reg.backend == backend]
    registered_files: set[str] = set()
    enabled_files: set[str] = set()
    enabled_all_files: set[str] = set()
    disabled_files: set[str] = set()
    unknown_files: set[str] = set()
    enabled_regs = 0
    enabled_all_regs = 0
    disabled_regs = 0
    unknown_enabled_regs = 0
    empty_suite_regs = 0
    empty_suite_disabled = 0
    for reg in regs:
        registered_files.add(reg.path)
        if reg.enabled:
            enabled_all_files.add(reg.path)
            enabled_all_regs += 1
            if reg.empty_suite:
                unknown_files.add(reg.path)
                unknown_enabled_regs += 1
            else:
                enabled_files.add(reg.path)
                enabled_regs += 1
        else:
            disabled_files.add(reg.path)
            disabled_regs += 1
        if reg.empty_suite:
            empty_suite_regs += 1
            if not reg.enabled:
                empty_suite_disabled += 1
    return BackendFileStats(
        registered_files=frozenset(registered_files),
        registered_registrations=len(regs),
        enabled_files=frozenset(enabled_files),
        enabled_registrations=enabled_regs,
        enabled_all_files=frozenset(enabled_all_files),
        enabled_all_registrations=enabled_all_regs,
        disabled_files=frozenset(disabled_files),
        disabled_registrations=disabled_regs,
        unknown_suite_enabled_files=frozenset(unknown_files - enabled_files),
        unknown_suite_enabled_registrations=unknown_enabled_regs,
        empty_suite_registrations=empty_suite_regs,
        empty_suite_disabled_registrations=empty_suite_disabled,
    )


# --------------------------------------------------------------------------- #
# NPU-Excluded rules
# --------------------------------------------------------------------------- #


def _regex_matches(pattern: str, value: str) -> bool:
    try:
        return re.search(pattern, value) is not None
    except re.error:
        return False


def match_excluded_rule(reg: Registration, rules: Sequence[ExcludedRule]) -> ExcludedRule | None:
    """Return the first excluded rule matching ``reg`` (first match wins)."""
    folder = folder_for_path(reg.path)
    filename = PurePosixPath(reg.path).name
    for rule in rules:
        match = rule.match
        if "backend" in match and reg.backend != match["backend"]:
            continue
        if "suite_regex" in match and not _regex_matches(match["suite_regex"], reg.suite):
            continue
        if "filename_regex" in match and not _regex_matches(match["filename_regex"], filename):
            continue
        if "folder_regex" in match and not _regex_matches(match["folder_regex"], folder):
            continue
        if match.get("folder") and folder not in match["folder"]:
            continue
        if "nightly" in match and bool(reg.nightly) != bool(match["nightly"]):
            continue
        return rule
    return None


@dataclass(frozen=True)
class ExcludedComputation:
    """Result of applying NPU-Excluded rules (or the pending state)."""

    status: str
    records: list[dict[str, Any]] | None
    files: frozenset[str]
    registrations: int | None
    rule_source: str


def compute_excluded(
    registrations: Iterable[Registration], excluded: ExcludedRules
) -> ExcludedComputation:
    """Apply excluded rules to CUDA enabled (headline-eligible) records.

    Pending rules return ``records = None``, an empty file set and
    ``registrations = None``; nothing is deducted from the CUDA denominator.
    """
    if excluded.status != "configured":
        return ExcludedComputation(
            status=excluded.status,
            records=None,
            files=frozenset(),
            registrations=None,
            rule_source="pending",
        )
    matched_by_path: dict[str, tuple[Registration, ExcludedRule]] = {}
    matched_regs = 0
    for reg in registrations:
        if reg.backend != "CUDA" or not reg.headline_eligible:
            continue
        rule = match_excluded_rule(reg, excluded.rules)
        if rule is None:
            continue
        matched_regs += 1
        current = matched_by_path.get(reg.path)
        if current is None or (rule.id, reg.suite) < (current[1].id, current[0].suite):
            matched_by_path[reg.path] = (reg, rule)
    records: list[dict[str, Any]] = []
    for path in sorted(matched_by_path):
        reg, rule = matched_by_path[path]
        records.append(
            {
                "filename": PurePosixPath(path).name,
                "path": path,
                "folder": folder_for_path(path),
                "suite": reg.suite,
                "reason": rule.reason,
                "est_time": reg.est_time,
                "nightly": reg.nightly,
                "rule_id": rule.id,
                "rule_source": "business-confirmed",
            }
        )
    return ExcludedComputation(
        status="configured",
        records=records,
        files=frozenset(matched_by_path),
        registrations=matched_regs,
        rule_source=excluded.source,
    )


# --------------------------------------------------------------------------- #
# Headline (file-path matching, enabled-only)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class HeadlineComputation:
    """Headline numbers with the file sets kept for downstream detail builders."""

    summary: dict[str, Any]
    npu_files: frozenset[str]
    cuda_files: frozenset[str]
    comparable_cuda_files: frozenset[str]
    npu_comparable_files: frozenset[str]
    npu_only_files: frozenset[str]
    cuda_unmatched_files: frozenset[str]


def _round_pct(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator * 100.0 / denominator, 2)


def compute_headline(
    registrations: Iterable[Registration],
    config: CoverageConfig,
    *,
    excluded_files: frozenset[str] = frozenset(),
) -> HeadlineComputation:
    """Compute the enabled-only, file-path headline and audit counts.

    ``excluded_files`` are CUDA enabled files removed from the comparable set
    by configured NPU-Excluded rules (empty while the rules are pending).
    """
    regs = list(registrations)
    mapping_configured = config.rule_states["mapping"].status == "configured"
    headline_state = config.rule_states["headline"]
    npu = backend_file_stats(regs, "NPU")
    cuda = backend_file_stats(regs, "CUDA")
    mm_marker = config.source.multimodal_gen_dir
    npu_full_files = {
        reg.path
        for reg in regs
        if reg.backend == "NPU" and reg.headline_eligible and reg.manual
    }
    npu_full_regs = sum(
        1 for reg in regs if reg.backend == "NPU" and reg.headline_eligible and reg.manual
    )
    npu_mm_files = {
        reg.path
        for reg in regs
        if reg.backend == "NPU" and reg.headline_eligible and mm_marker in reg.path
    }
    npu_mm_regs = sum(
        1
        for reg in regs
        if reg.backend == "NPU" and reg.headline_eligible and mm_marker in reg.path
    )
    cuda_mm_files = {
        reg.path
        for reg in regs
        if reg.backend == "CUDA" and reg.headline_eligible and mm_marker in reg.path
    }
    cuda_mm_regs = sum(
        1
        for reg in regs
        if reg.backend == "CUDA" and reg.headline_eligible and mm_marker in reg.path
    )

    summary: dict[str, Any] = {
        "npu_registered_files": len(npu.registered_files),
        "npu_registered_registrations": npu.registered_registrations,
        "npu_enabled_files": len(npu.enabled_files),
        "npu_enabled_registrations": npu.enabled_registrations,
        "npu_disabled_files": len(npu.disabled_files),
        "npu_disabled_registrations": npu.disabled_registrations,
        "cuda_registered_files": len(cuda.registered_files),
        "cuda_registered_registrations": cuda.registered_registrations,
        "cuda_enabled_files": len(cuda.enabled_files),
        "cuda_enabled_registrations": cuda.enabled_registrations,
        "cuda_disabled_files": len(cuda.disabled_files),
        "cuda_disabled_registrations": cuda.disabled_registrations,
        # Overwritten by analyze_coverage when excluded/gap are configured.
        "npu_excluded_files": None,
        "npu_excluded_registrations": None,
        "npu_gap_files": None,
        "npu_gap_registrations": None,
    }

    if not mapping_configured:
        # Until the matching key is confirmed nothing is matched or counted as a
        # gap; only raw enabled/disabled counts are published.
        summary.update(
            {
                "comparable_cuda_files": None,
                "comparable_cuda_registrations": None,
                "npu_comparable_enabled_files": None,
                "npu_comparable_enabled_registrations": None,
                "npu_only_enabled_files": None,
                "npu_only_enabled_registrations": None,
                "cuda_unmatched_enabled_files": None,
                "coverage_pct_enabled": None,
                "coverage_pct_registered": None,
                "headline_metric": None,
                "headline_unit": None,
                "headline_pct": None,
            }
        )
        return HeadlineComputation(
            summary=summary,
            npu_files=npu.enabled_files,
            cuda_files=cuda.enabled_files,
            comparable_cuda_files=frozenset(),
            npu_comparable_files=frozenset(),
            npu_only_files=frozenset(),
            cuda_unmatched_files=frozenset(),
        )

    comparable_cuda = cuda.enabled_files - excluded_files
    npu_comparable = npu.enabled_files & comparable_cuda
    # NPU-only = NPU enabled files outside the comparable (post-exclusion) CUDA
    # set. While excluded rules are pending this is exactly the rows whose path
    # has no enabled CUDA file; it keeps enabled = comparable + NPU-only.
    npu_only = npu.enabled_files - comparable_cuda
    cuda_unmatched = comparable_cuda - npu.enabled_files

    comparable_cuda_regs = sum(
        1
        for reg in regs
        if reg.backend == "CUDA"
        and reg.headline_eligible
        and reg.path in comparable_cuda
    )
    npu_comparable_regs = sum(
        1
        for reg in regs
        if reg.backend == "NPU"
        and reg.headline_eligible
        and reg.path in comparable_cuda
    )
    npu_only_regs = sum(
        1
        for reg in regs
        if reg.backend == "NPU"
        and reg.headline_eligible
        and reg.path not in comparable_cuda
    )
    npu_registered_comparable = npu.registered_files & cuda.registered_files

    coverage_enabled = _round_pct(len(npu_comparable), len(comparable_cuda))
    coverage_registered = _round_pct(
        len(npu_registered_comparable), len(cuda.registered_files)
    )
    headline_configured = headline_state.status == "configured"
    summary.update(
        {
            "comparable_cuda_files": len(comparable_cuda),
            "comparable_cuda_registrations": comparable_cuda_regs,
            "npu_comparable_enabled_files": len(npu_comparable),
            "npu_comparable_enabled_registrations": npu_comparable_regs,
            "npu_only_enabled_files": len(npu_only),
            "npu_only_enabled_registrations": npu_only_regs,
            "cuda_unmatched_enabled_files": len(cuda_unmatched),
            "coverage_pct_enabled": coverage_enabled if headline_configured else None,
            "coverage_pct_registered": coverage_registered if headline_configured else None,
            "headline_metric": "enabled" if headline_configured else None,
            "headline_unit": "files" if headline_configured else None,
            "headline_pct": coverage_enabled if headline_configured else None,
            # Audit-only extras for the caveat / special-item panels.
            "npu_unknown_suite_enabled_files": len(npu.unknown_suite_enabled_files),
            "npu_unknown_suite_enabled_registrations": npu.unknown_suite_enabled_registrations,
            "npu_full_suite_enabled_files": len(npu_full_files),
            "npu_full_suite_enabled_registrations": npu_full_regs,
            "npu_mm_gen_enabled_files": len(npu_mm_files),
            "npu_mm_gen_enabled_registrations": npu_mm_regs,
            "cuda_mm_gen_enabled_files": len(cuda_mm_files),
            "cuda_mm_gen_enabled_registrations": cuda_mm_regs,
            "units": dict(UNITS),
        }
    )
    return HeadlineComputation(
        summary=summary,
        npu_files=npu.enabled_files,
        cuda_files=cuda.enabled_files,
        comparable_cuda_files=frozenset(comparable_cuda),
        npu_comparable_files=frozenset(npu_comparable),
        npu_only_files=frozenset(npu_only),
        cuda_unmatched_files=frozenset(cuda_unmatched),
    )


# --------------------------------------------------------------------------- #
# Tiers
# --------------------------------------------------------------------------- #


def match_tier_rule(
    reg: Registration, rules: Sequence[Any], unknown_tier: str = "unknown"
) -> tuple[str, str | None]:
    """Return ``(tier, rule_id)`` for one registration (first match wins)."""
    folder = folder_for_path(reg.path)
    filename = PurePosixPath(reg.path).name
    for rule in rules:
        match = rule.match
        if "folder_regex" in match and not _regex_matches(match["folder_regex"], folder):
            continue
        if "suite_regex" in match and not _regex_matches(match["suite_regex"], reg.suite):
            continue
        if "filename_regex" in match and not _regex_matches(
            match["filename_regex"], filename
        ):
            continue
        return rule.tier, rule.id
    return unknown_tier, None


def _cadence(reg: Registration, nightly_regex: str) -> str:
    return "nightly" if _regex_matches(nightly_regex, reg.suite) else "per_commit"


def _tier_counts(
    regs: Sequence[Registration], rules: Sequence[Any], tiers: TierRules
) -> dict[str, Any]:
    """Aggregate enabled registrations into tier buckets."""
    file_tiers: dict[str, set[str]] = defaultdict(set)
    per_tier_regs: dict[str, list[tuple[Registration, str | None]]] = defaultdict(list)
    for reg in regs:
        tier, rule_id = match_tier_rule(reg, rules, tiers.unknown_tier)
        per_tier_regs[tier].append((reg, rule_id))
        file_tiers[reg.path].add(tier)
    assigned: dict[str, set[str]] = defaultdict(set)
    for path, found in file_tiers.items():
        chosen = next((tier for tier in tiers.file_priority if tier in found), tiers.unknown_tier)
        assigned[chosen].add(path)

    buckets: dict[str, Any] = {}
    all_files: set[str] = set()
    all_regs = 0
    all_pc_regs = 0
    all_nightly_regs = 0
    for tier in ("core", "extra", "kernel", "unknown"):
        regs_in = [reg for reg, _ in per_tier_regs.get(tier, [])]
        rule_ids = sorted(
            {rule_id for _, rule_id in per_tier_regs.get(tier, []) if rule_id}
        )
        pc_files: set[str] = set()
        nightly_files: set[str] = set()
        pc_regs = 0
        nightly_regs = 0
        for reg in regs_in:
            if _cadence(reg, tiers.nightly_suite_regex) == "nightly":
                nightly_regs += 1
                nightly_files.add(reg.path)
            else:
                pc_regs += 1
                pc_files.add(reg.path)
        files_in = assigned.get(tier, set())
        all_files |= files_in
        all_regs += len(regs_in)
        all_pc_regs += pc_regs
        all_nightly_regs += nightly_regs
        buckets[tier] = {
            "enabled_files": len(files_in),
            "enabled_registrations": len(regs_in),
            "per_commit_registrations": pc_regs,
            "nightly_registrations": nightly_regs,
            "per_commit_files": len(pc_files),
            "nightly_files": len(nightly_files),
            "rule_ids": rule_ids,
            # Cross-side coverage / gap need the pending NPU mapping and
            # NPU-Excluded rules; pending until both are configured.
            "coverage_pct": None,
            "gap_files": None,
        }
    buckets["total"] = {
        "enabled_files": len(all_files),
        "enabled_registrations": all_regs,
        "per_commit_registrations": all_pc_regs,
        "nightly_registrations": all_nightly_regs,
        "per_commit_files": len(
            {
                reg.path
                for tier in ("core", "extra", "kernel", "unknown")
                for reg, _ in per_tier_regs.get(tier, [])
                if _cadence(reg, tiers.nightly_suite_regex) == "per_commit"
            }
        ),
        "nightly_files": len(
            {
                reg.path
                for tier in ("core", "extra", "kernel", "unknown")
                for reg, _ in per_tier_regs.get(tier, [])
                if _cadence(reg, tiers.nightly_suite_regex) == "nightly"
            }
        ),
        "rule_ids": [],
        "coverage_pct": None,
        "gap_files": None,
    }
    return buckets


def file_tier(regs: Sequence[Registration], tiers: TierRules) -> str:
    """Return the highest-priority tier among a file's enabled records."""
    found = {
        match_tier_rule(reg, tiers.cuda_rules, tiers.unknown_tier)[0] for reg in regs
    }
    return next((tier for tier in tiers.file_priority if tier in found), tiers.unknown_tier)


def build_tiers(
    registrations: Iterable[Registration], config: CoverageConfig
) -> dict[str, Any]:
    """Return the ``tiers`` object: CUDA configured, NPU pending (NQ-19)."""
    regs = list(registrations)
    tiers = config.tiers
    cuda_regs = [
        reg for reg in regs if reg.backend == "CUDA" and reg.headline_eligible
    ]
    npu_regs = [reg for reg in regs if reg.backend == "NPU" and reg.headline_eligible]
    cuda_tiers = _tier_counts(cuda_regs, tiers.cuda_rules, tiers)
    cuda_tiers.update(
        {
            "status": tiers.cuda_status,
            "version": tiers.version,
            "source": tiers.source,
            "rules": [
                {
                    "id": rule.id,
                    "tier": rule.tier,
                    "description": rule.description,
                    "match": dict(rule.match),
                }
                for rule in tiers.cuda_rules
            ],
            "file_priority": list(tiers.file_priority),
            "cadence_nightly_suite_regex": tiers.nightly_suite_regex,
            "unmapped": {
                "files": cuda_tiers["unknown"]["enabled_files"],
                "registrations": cuda_tiers["unknown"]["enabled_registrations"],
                "note": (
                    "CUDA enabled files whose suite/folder matched no tier rule "
                    "(currently mm-gen-cuda and stress); counted in unknown, never "
                    "forced into a tier."
                ),
            },
        }
    )
    if tiers.npu_status == "configured":
        npu_tiers: dict[str, Any] | None = _tier_counts(npu_regs, tiers.npu_rules, tiers)
        if npu_tiers is not None:
            npu_tiers.update(
                {
                    "status": "configured",
                    "version": tiers.version,
                    "source": tiers.source,
                    "rules": [
                        {
                            "id": rule.id,
                            "tier": rule.tier,
                            "description": rule.description,
                            "match": dict(rule.match),
                        }
                        for rule in tiers.npu_rules
                    ],
                }
            )
    else:
        npu_tiers = None
    unknown = cuda_tiers["unknown"]
    return {
        "cuda": cuda_tiers,
        "npu": npu_tiers,
        "npu_status": tiers.npu_status,
        "npu_pending_reason": tiers.npu_pending_reason,
        "unmapped": {
            "npu_registrations": len(npu_regs),
            "cuda_enabled_files": unknown["enabled_files"],
            "cuda_enabled_registrations": unknown["enabled_registrations"],
            "note": (
                "NPU tier mapping pending business input (NQ-19); all NPU enabled "
                "registrations are unmapped for now. CUDA unknowns are listed under "
                "tiers.cuda.unknown."
            ),
        },
    }


# --------------------------------------------------------------------------- #
# Detail breakdowns
# --------------------------------------------------------------------------- #


def _status_for(reg: Registration) -> str:
    if not reg.enabled:
        return "disabled"
    return "nightly" if reg.nightly else "per-commit"


def _test_record(reg: Registration) -> dict[str, Any]:
    return {
        "filename": PurePosixPath(reg.path).name,
        "path": reg.path,
        "folder": folder_for_path(reg.path),
        "suite": reg.suite,
        "est_time": reg.est_time,
        "status": _status_for(reg),
        "disabled_reason": reg.disabled,
        "manual": reg.manual,
    }


def _backend_order(regs: Iterable[Registration]) -> list[str]:
    present = {reg.backend for reg in regs}
    ordered = [backend for backend in BACKEND_DISPLAY_ORDER if backend in present]
    extras = sorted(present - set(ordered))
    return ordered + extras


def build_backend_summary(registrations: Sequence[Registration]) -> dict[str, Any]:
    """Return upstream-style per-backend registration counts."""
    by_backend: dict[str, list[Registration]] = defaultdict(list)
    for reg in registrations:
        by_backend[reg.backend].append(reg)
    summary: dict[str, Any] = {}
    for backend in _backend_order(registrations):
        regs = by_backend[backend]
        enabled = [reg for reg in regs if reg.enabled]
        summary[backend] = {
            "total": len(regs),
            "enabled": len(enabled),
            "disabled": len(regs) - len(enabled),
            "per_commit": sum(1 for reg in enabled if not reg.nightly),
            "nightly": sum(1 for reg in enabled if reg.nightly),
        }
    return summary


def build_folder_summary(registrations: Sequence[Registration]) -> dict[str, Any]:
    """Return ``{folder: {backend: registrations, total}}`` for all folders."""
    by_folder: dict[str, list[Registration]] = defaultdict(list)
    for reg in registrations:
        by_folder[folder_for_path(reg.path)].append(reg)
    folders: dict[str, Any] = {}
    for folder in sorted(by_folder):
        regs = by_folder[folder]
        counts = {backend: 0 for backend in BACKEND_DISPLAY_ORDER}
        for reg in regs:
            counts[reg.backend] = counts.get(reg.backend, 0) + 1
        counts["total"] = len(regs)
        folders[folder] = counts
    return folders


def build_tests_by_folder(registrations: Sequence[Registration]) -> dict[str, Any]:
    """Return ``{folder: {total, backends: {backend: [TestRecord]}}}``."""
    by_folder: dict[str, list[Registration]] = defaultdict(list)
    for reg in registrations:
        by_folder[folder_for_path(reg.path)].append(reg)
    result: dict[str, Any] = {}
    for folder in sorted(by_folder):
        regs = by_folder[folder]
        backends: dict[str, list[dict[str, Any]]] = {}
        for backend in _backend_order(regs):
            backend_regs = sorted(
                (reg for reg in regs if reg.backend == backend),
                key=lambda reg: (reg.path, reg.suite),
            )
            backends[backend] = [_test_record(reg) for reg in backend_regs]
        result[folder] = {"total": len(regs), "backends": backends}
    return result


def build_tests_by_suite(registrations: Sequence[Registration]) -> dict[str, Any]:
    """Return ``{backend: {total, enabled, disabled, suites: {...}}}``."""
    by_backend: dict[str, list[Registration]] = defaultdict(list)
    for reg in registrations:
        by_backend[reg.backend].append(reg)
    result: dict[str, Any] = {}
    for backend in _backend_order(registrations):
        regs = by_backend[backend]
        by_suite: dict[str, list[Registration]] = defaultdict(list)
        for reg in regs:
            by_suite[reg.suite].append(reg)
        suites: dict[str, Any] = {}
        for suite in sorted(by_suite):
            suite_regs = sorted(by_suite[suite], key=lambda reg: (reg.path, reg.suite))
            enabled = [reg for reg in suite_regs if reg.enabled]
            is_nightly = any(reg.nightly for reg in enabled)
            suites[suite] = {
                "total": len(suite_regs),
                "enabled": len(enabled),
                "disabled": len(suite_regs) - len(enabled),
                "est_time": sum(reg.est_time for reg in enabled),
                "type": "nightly" if is_nightly else "per-commit",
                "manual": suite.startswith(FULL_SUITE_PREFIX),
                "empty_suite": not suite.strip(),
                "tests": [
                    {
                        "filename": PurePosixPath(reg.path).name,
                        "path": reg.path,
                        "folder": folder_for_path(reg.path),
                        "est_time": reg.est_time,
                        "status": _status_for(reg),
                        "disabled_reason": reg.disabled,
                        "manual": reg.manual,
                    }
                    for reg in suite_regs
                ],
            }
        result[backend] = {
            "total": len(regs),
            "enabled": sum(1 for reg in regs if reg.enabled),
            "disabled": sum(1 for reg in regs if not reg.enabled),
            "suites": suites,
        }
    return result


def build_disabled_tests(registrations: Sequence[Registration]) -> list[dict[str, Any]]:
    """Return all disabled registration records (not excluded/gap)."""
    order = {backend: index for index, backend in enumerate(BACKEND_DISPLAY_ORDER)}
    disabled = [reg for reg in registrations if not reg.enabled]
    disabled.sort(
        key=lambda reg: (
            order.get(reg.backend, len(order)),
            reg.path,
            reg.suite,
            reg.disabled or "",
        )
    )
    return [
        {
            "filename": PurePosixPath(reg.path).name,
            "path": reg.path,
            "backend": reg.backend,
            "suite": reg.suite,
            "folder": folder_for_path(reg.path),
            "nightly": reg.nightly,
            "reason": reg.disabled,
        }
        for reg in disabled
    ]


def build_npu_only(
    registrations: Sequence[Registration], headline: HeadlineComputation
) -> dict[str, Any] | None:
    """Return NPU enabled files that share no path with an enabled CUDA file."""
    if headline.summary.get("npu_only_enabled_files") is None:
        return None
    paths = headline.npu_only_files
    by_path: dict[str, list[Registration]] = defaultdict(list)
    for reg in registrations:
        if (
            reg.backend == "NPU"
            and reg.headline_eligible
            and reg.path in paths
        ):
            by_path[reg.path].append(reg)
    by_folder: dict[str, int] = defaultdict(int)
    items: list[dict[str, Any]] = []
    for path in sorted(by_path):
        regs = sorted(by_path[path], key=lambda reg: (reg.suite, reg.est_time))
        representative = regs[0]
        folder = folder_for_path(path)
        by_folder[folder] += 1
        items.append(
            {
                "filename": PurePosixPath(path).name,
                "path": path,
                "folder": folder,
                "suite": representative.suite,
                "est_time": representative.est_time,
                "status": _status_for(representative),
                "manual": representative.manual,
                "mm_gen": _MM_GEN_MARKER in path,
                "registrations": len(regs),
            }
        )
    return {
        "enabled_files": len(by_path),
        "enabled_registrations": sum(len(regs) for regs in by_path.values()),
        "by_folder": dict(sorted(by_folder.items())),
        "items": items,
        "note": (
            "NPU enabled files whose path matches no enabled NVIDIA/CUDA file; "
            "shown separately from the comparable set and counted in the caveat."
        ),
    }


def build_special_items(
    registrations: Sequence[Registration],
    config: CoverageConfig,
    headline: HeadlineComputation,
) -> dict[str, Any]:
    """Return the NQ-16 special-item breakdowns (mm_gen, full-*, empty suite)."""
    regs = list(registrations)
    mm_marker = config.source.multimodal_gen_dir

    def mm_files(backend: str) -> tuple[int, int, list[str]]:
        selected = [
            reg
            for reg in regs
            if reg.backend == backend and reg.headline_eligible and mm_marker in reg.path
        ]
        return (
            len({reg.path for reg in selected}),
            len(selected),
            sorted({folder_for_path(reg.path) for reg in selected}),
        )

    mm_npu_files, mm_npu_regs, mm_npu_folders = mm_files("NPU")
    mm_cuda_files, mm_cuda_regs, mm_cuda_folders = mm_files("CUDA")
    full_regs = [
        reg
        for reg in regs
        if reg.backend == "NPU" and reg.headline_eligible and reg.manual
    ]
    full_suites = sorted({reg.suite for reg in full_regs})
    empty_regs = sorted(
        (reg for reg in regs if reg.empty_suite),
        key=lambda reg: (reg.backend, reg.path, reg.suite),
    )
    empty_by_backend: dict[str, dict[str, int]] = {}
    for reg in empty_regs:
        entry = empty_by_backend.setdefault(
            reg.backend,
            {"registrations": 0, "enabled_registrations": 0, "disabled_registrations": 0},
        )
        entry["registrations"] += 1
        if reg.enabled:
            entry["enabled_registrations"] += 1
        else:
            entry["disabled_registrations"] += 1
    npu_empty_enabled_files = [
        reg.path for reg in empty_regs if reg.backend == "NPU" and reg.enabled
    ]
    npu_unknown_files = len(set(npu_empty_enabled_files) - set(headline.npu_files))
    return {
        "multimodal_gen": {
            "included": config.special.multimodal_gen_included,
            "npu_enabled_files": mm_npu_files,
            "npu_enabled_registrations": mm_npu_regs,
            "cuda_enabled_files": mm_cuda_files,
            "cuda_enabled_registrations": mm_cuda_regs,
            "npu_folders": mm_npu_folders,
            "cuda_folders": mm_cuda_folders,
            "note": (
                "multimodal_gen tests are synthesized from upstream path/name rules "
                "and included under virtual mm_gen/<subdir> folders (NQ-16)."
            ),
        },
        "full_suites": {
            "included": config.special.full_suite_included,
            "label": config.special.full_suite_label,
            "npu_suites": full_suites,
            "npu_enabled_files": len({reg.path for reg in full_regs}),
            "npu_enabled_registrations": len(full_regs),
            "note": (
                "full-* suites are included in the headline and marked manual "
                "(NQ-16); they are not parsed from workflow matrices."
            ),
        },
        "empty_suite": {
            "handling": config.special.empty_suite_handling,
            "in_headline": False,
            "in_gap": False,
            "by_backend": empty_by_backend,
            "npu_enabled_files_not_in_headline": npu_unknown_files,
            "tests": [
                {
                    "filename": PurePosixPath(reg.path).name,
                    "path": reg.path,
                    "backend": reg.backend,
                    "folder": folder_for_path(reg.path),
                    "suite": reg.suite,
                    "status": _status_for(reg),
                    "disabled_reason": reg.disabled,
                    "nightly": reg.nightly,
                    "est_time": reg.est_time,
                    "manual": reg.manual,
                }
                for reg in empty_regs
            ],
            "note": (
                "Empty-suite (multi-node) records are shown separately as unknown "
                "and are not counted in the headline or gap (NQ-16)."
            ),
        },
        "workflow_matrix_parsing": config.special.workflow_matrix_parsing,
    }


# --------------------------------------------------------------------------- #
# Gap (only when excluded rules are configured)
# --------------------------------------------------------------------------- #


def compute_gap(
    registrations: Sequence[Registration],
    config: CoverageConfig,
    excluded_files: frozenset[str],
    npu_enabled_files: frozenset[str],
) -> tuple[list[dict[str, Any]] | None, dict[str, Any] | None]:
    """Return ``(npu_gap, npu_gap_summary)`` or ``(None, None)`` while pending."""
    if config.excluded.status != "configured":
        return None, None
    cuda_by_path: dict[str, list[Registration]] = defaultdict(list)
    for reg in registrations:
        if reg.backend == "CUDA" and reg.headline_eligible:
            cuda_by_path[reg.path].append(reg)
    gap_paths = sorted(
        set(cuda_by_path) - set(excluded_files) - set(npu_enabled_files)
    )
    records: list[dict[str, Any]] = []
    by_tier: dict[str, int] = defaultdict(int)
    by_folder: dict[str, int] = defaultdict(int)
    gap_registrations = 0
    for path in gap_paths:
        regs = sorted(cuda_by_path[path], key=lambda reg: (reg.suite, reg.est_time))
        representative = regs[0]
        tier = file_tier(regs, config.tiers)
        folder = folder_for_path(path)
        by_tier[tier] += 1
        by_folder[folder] += 1
        gap_registrations += len(regs)
        records.append(
            {
                "filename": PurePosixPath(path).name,
                "path": path,
                "folder": folder,
                "tier": tier,
                "suite": representative.suite,
                "est_time": representative.est_time,
                "nightly": representative.nightly,
            }
        )
    summary = {
        "files": len(gap_paths),
        "registrations": gap_registrations,
        "by_tier": {tier: by_tier.get(tier, 0) for tier in ("core", "extra", "kernel", "unknown")},
        "by_folder": dict(sorted(by_folder.items())),
    }
    return records, summary


# --------------------------------------------------------------------------- #
# Consistency
# --------------------------------------------------------------------------- #


def check_consistency(
    *,
    summary: dict[str, Any],
    backend_summary: dict[str, Any],
    folder_summary: dict[str, Any],
    tests_by_folder: dict[str, Any],
    tests_by_suite: dict[str, Any],
    registrations: Sequence[Registration],
    checked_at: str,
) -> dict[str, Any]:
    """Cross-check backend summary, folder/suite breakdowns and summary counts."""
    issues: list[str] = []
    folder_totals: dict[str, int] = defaultdict(int)
    folder_backend_totals: dict[str, int] = defaultdict(int)
    for folder, row in folder_summary.items():
        total = int(row.get("total", 0))
        for backend, count in row.items():
            if backend == "total":
                continue
            folder_backend_totals[backend] += int(count)
        folder_totals[folder] = total
    suite_totals: dict[str, int] = {}
    suite_enabled: dict[str, int] = {}
    suite_disabled: dict[str, int] = {}
    for backend, block in tests_by_suite.items():
        suite_totals[backend] = int(block["total"])
        suite_enabled[backend] = int(block["enabled"])
        suite_disabled[backend] = int(block["disabled"])
    for backend, block in backend_summary.items():
        total = int(block["total"])
        if suite_totals.get(backend) != total:
            issues.append(
                f"{backend}: backend_summary.total={total} != tests_by_suite.total="
                f"{suite_totals.get(backend)}"
            )
        if folder_backend_totals.get(backend, 0) != total:
            issues.append(
                f"{backend}: backend_summary.total={total} != folder_summary sum="
                f"{folder_backend_totals.get(backend, 0)}"
            )
        if suite_enabled.get(backend) != int(block["enabled"]):
            issues.append(f"{backend}: enabled mismatch between backend and suite summary")
        if suite_disabled.get(backend) != int(block["disabled"]):
            issues.append(f"{backend}: disabled mismatch between backend and suite summary")
    folder_counts: dict[str, int] = defaultdict(int)
    for folder, block in tests_by_folder.items():
        folder_counts[folder] = int(block["total"])
    for folder, total in folder_totals.items():
        if folder_counts.get(folder) != total:
            issues.append(
                f"folder {folder}: folder_summary.total={total} != tests_by_folder.total="
                f"{folder_counts.get(folder)}"
            )
    for backend in ("NPU", "CUDA"):
        registered = int(summary.get(f"{backend.lower()}_registered_registrations", 0))
        enabled = int(summary.get(f"{backend.lower()}_enabled_registrations", 0))
        disabled = int(summary.get(f"{backend.lower()}_disabled_registrations", 0))
        if enabled + disabled > registered:
            issues.append(
                f"{backend}: enabled({enabled}) + disabled({disabled}) > registered({registered})"
            )
    npu_enabled = summary.get("npu_enabled_files")
    npu_comparable = summary.get("npu_comparable_enabled_files")
    npu_only = summary.get("npu_only_enabled_files")
    if None not in (npu_enabled, npu_comparable, npu_only):
        if npu_enabled != npu_comparable + npu_only:
            issues.append(
                f"NPU enabled files ({npu_enabled}) != comparable ({npu_comparable}) "
                f"+ NPU-only ({npu_only})"
            )
    cuda_enabled = summary.get("cuda_enabled_files")
    comparable_cuda = summary.get("comparable_cuda_files")
    cuda_unmatched = summary.get("cuda_unmatched_enabled_files")
    if None not in (cuda_enabled, comparable_cuda, cuda_unmatched):
        if comparable_cuda != cuda_enabled:
            # With excluded rules configured the denominator is reduced by the
            # excluded files; pending excluded leaves it unchanged.
            excluded_files = summary.get("npu_excluded_files")
            if excluded_files is None or comparable_cuda != cuda_enabled - excluded_files:
                issues.append(
                    f"comparable CUDA files ({comparable_cuda}) != CUDA enabled ({cuda_enabled}) "
                    f"minus excluded ({excluded_files})"
                )
        if cuda_enabled == comparable_cuda and cuda_unmatched != comparable_cuda - (
            npu_comparable or 0
        ):
            issues.append(
                f"CUDA unmatched ({cuda_unmatched}) != comparable ({comparable_cuda}) "
                f"- matched ({npu_comparable})"
            )
    # Registration-level reconciliation including the empty-suite unknown bucket.
    npu_regs = int(summary.get("npu_registered_registrations", 0))
    npu_enabled_regs = int(summary.get("npu_enabled_registrations", 0))
    npu_unknown_regs = int(summary.get("npu_unknown_suite_enabled_registrations", 0))
    npu_disabled_regs = int(summary.get("npu_disabled_registrations", 0))
    if (
        summary.get("npu_unknown_suite_enabled_registrations") is not None
        and npu_enabled_regs + npu_unknown_regs + npu_disabled_regs != npu_regs
    ):
        issues.append(
            "NPU registrations do not reconcile: enabled "
            f"({npu_enabled_regs}) + unknown-suite enabled ({npu_unknown_regs}) + "
            f"disabled ({npu_disabled_regs}) != registered ({npu_regs})"
        )
    backends = {
        backend: {
            "backend_summary_total": int(backend_summary[backend]["total"]),
            "tests_by_suite_total": suite_totals.get(backend, 0),
            "folder_summary_total": folder_backend_totals.get(backend, 0),
            "tests_by_folder_total": sum(
                int(block["total"])
                for block in tests_by_folder.values()
                if backend in block["backends"]
            ),
        }
        for backend in backend_summary
    }
    return {
        "ok": not issues,
        "issues": issues,
        "backend_vs_breakdown": backends,
        "checked_at": checked_at,
        "registered_registrations": len(registrations),
    }


# --------------------------------------------------------------------------- #
# Orchestration + history compact summary
# --------------------------------------------------------------------------- #


def analyze_coverage(
    registrations: Sequence[Registration],
    config: CoverageConfig,
    *,
    checked_at: str,
) -> dict[str, Any]:
    """Compute every Coverage breakdown from one registration snapshot."""
    regs = list(registrations)
    excluded = compute_excluded(regs, config.excluded)
    headline = compute_headline(regs, config, excluded_files=excluded.files)
    gap, gap_summary = (
        compute_gap(regs, config, excluded.files, headline.npu_files)
        if config.excluded.status == "configured"
        else (None, None)
    )
    summary = dict(headline.summary)
    summary["npu_excluded_files"] = (
        len(excluded.files) if excluded.files is not None and excluded.status == "configured" else None
    )
    summary["npu_excluded_registrations"] = excluded.registrations
    summary["npu_gap_files"] = gap_summary["files"] if gap_summary else None
    summary["npu_gap_registrations"] = gap_summary["registrations"] if gap_summary else None
    summary.setdefault("units", dict(UNITS))

    backend_summary = build_backend_summary(regs)
    folder_summary = build_folder_summary(regs)
    tests_by_folder = build_tests_by_folder(regs)
    tests_by_suite = build_tests_by_suite(regs)
    disabled_tests = build_disabled_tests(regs)
    tiers = build_tiers(regs, config)
    npu_only = build_npu_only(regs, headline)
    special_items = build_special_items(regs, config, headline)
    consistency = check_consistency(
        summary=summary,
        backend_summary=backend_summary,
        folder_summary=folder_summary,
        tests_by_folder=tests_by_folder,
        tests_by_suite=tests_by_suite,
        registrations=regs,
        checked_at=checked_at,
    )
    return {
        "summary": summary,
        "backend_summary": backend_summary,
        "folder_summary": folder_summary,
        "tests_by_folder": tests_by_folder,
        "tests_by_suite": tests_by_suite,
        "disabled_tests": disabled_tests,
        "tiers": tiers,
        "npu_only": npu_only,
        "special_items": special_items,
        "npu_excluded": excluded.records,
        "npu_gap": gap,
        "npu_gap_summary": gap_summary,
        "consistency": consistency,
    }


def summarize_trend_point(
    registrations: Sequence[Registration], config: CoverageConfig
) -> dict[str, Any]:
    """Return the compact per-day metrics stored in trends files.

    Uses the same headline/excluded logic as the overview so the last trend
    point reconciles with ``overview.json``. Registered counts stay only in the
    trend file for audit (the page plots enabled/coverage).
    """
    regs = list(registrations)
    excluded = compute_excluded(regs, config.excluded)
    headline = compute_headline(regs, config, excluded_files=excluded.files)
    summary = headline.summary
    return {
        "npu_enabled_files": summary["npu_enabled_files"],
        "cuda_enabled_files": summary["cuda_enabled_files"],
        "npu_registered_files": summary["npu_registered_files"],
        "cuda_registered_files": summary["cuda_registered_files"],
        "npu_comparable_enabled_files": summary["npu_comparable_enabled_files"],
        "npu_only_enabled_files": summary["npu_only_enabled_files"],
        "coverage_pct": summary["headline_pct"],
        "npu_enabled_registrations": summary["npu_enabled_registrations"],
        "cuda_enabled_registrations": summary["cuda_enabled_registrations"],
        "npu_disabled_files": summary["npu_disabled_files"],
        "cuda_disabled_files": summary["cuda_disabled_files"],
        "npu_unknown_suite_enabled_files": summary.get(
            "npu_unknown_suite_enabled_files"
        ),
        "npu_full_suite_enabled_files": summary.get("npu_full_suite_enabled_files"),
        "npu_mm_gen_enabled_files": summary.get("npu_mm_gen_enabled_files"),
        "npu_excluded_files": (
            len(excluded.files) if excluded.status == "configured" else None
        ),
        "npu_gap_files": None,
    }
