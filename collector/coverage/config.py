"""Configuration loading and validation for the Coverage collector.

The collector is driven by four YAML files:

* ``config/coverage.yml`` — timezone, sglang source clone paths, per-module
  rule states (mapping/headline/excluded/tiers), NQ-16 special-item flags,
  history settings and output file names.
* ``config/coverage_tiers.yml`` — CUDA tier naming rules (configured, NQ-19)
  and the NPU tier mapping (pending, NQ-19).
* ``config/coverage_excluded.yml`` — NPU-Excluded rules (pending, NQ-18).

Every rule block carries a ``status`` (``pending`` or ``configured``), a
``version`` and a ``source`` so the published JSON can be audited. Pending
rules are never guessed: the collector emits ``null``/empty states and the page
shows "pending" instead of a fake zero.

The loader validates everything up front (types, enum values, regexes, rule
ids, required fields) so a bad rule file fails loudly before any file is
written. It deliberately does not read the upstream sglang clone; that is
``collector.coverage.source``'s job.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

RULE_STATUSES = ("pending", "configured")
RULE_MODULES = ("mapping", "excluded", "tiers", "headline")
TIERS = ("core", "extra", "kernel", "unknown")
DEFAULT_CONFIG_PATH = "config/coverage.yml"

_TOP_LEVEL_FIELDS = (
    "version",
    "timezone",
    "source",
    "parser",
    "rules",
    "special_items",
    "history",
    "output",
)
_TOP_LEVEL_RULES = ("mapping", "headline", "excluded", "tiers")


@dataclass(frozen=True)
class RuleState:
    """State of one independently-confirmable rule module."""

    status: str
    version: int | None
    source: str | None = None
    pending_reason: str | None = None
    form: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SourceConfig:
    """Where the upstream sglang source and its AST registry live."""

    repo: str
    cache_path: Path
    remote: str
    registered_dir: str
    multimodal_gen_dir: str
    ci_register_path: str


@dataclass(frozen=True)
class SpecialItemsConfig:
    """NQ-16 special-item handling flags."""

    multimodal_gen_included: bool
    full_suite_included: bool
    full_suite_label: str
    empty_suite_handling: str
    workflow_matrix_parsing: bool


@dataclass(frozen=True)
class HistoryConfig:
    """Git-history backfill settings for trends + recently-added tests."""

    enabled: bool
    days: tuple[int, ...]
    recently_added_days: int
    fetch_missing_blobs: bool
    fetch_batch_size: int
    fetch_timeout_seconds: int
    cache_dir: Path


@dataclass(frozen=True)
class OutputConfig:
    """Published file names under ``<site>/api/coverage/``."""

    overview: str
    trends_pattern: str
    recently_added: str


@dataclass(frozen=True)
class TierRule:
    """One ordered CUDA tier rule (first match wins)."""

    id: str
    tier: str
    match: dict[str, Any]
    description: str | None = None


@dataclass(frozen=True)
class TierRules:
    """CUDA tier rules plus the pending NPU tier mapping state."""

    version: int | None
    source: str
    cuda_status: str
    cuda_rules: tuple[TierRule, ...]
    unknown_tier: str
    file_priority: tuple[str, ...]
    nightly_suite_regex: str
    npu_status: str
    npu_pending_reason: str | None
    npu_rules: tuple[TierRule, ...] = ()


@dataclass(frozen=True)
class ExcludedRule:
    """One ordered NPU-Excluded rule (first match wins)."""

    id: str
    reason: str
    match: dict[str, Any]


@dataclass(frozen=True)
class ExcludedRules:
    """NPU-Excluded rule state (pending in v1, NQ-18)."""

    status: str
    version: int | None
    source: str
    pending_reason: str | None
    rules: tuple[ExcludedRule, ...]


@dataclass(frozen=True)
class CoverageConfig:
    """Validated Coverage configuration."""

    version: int
    summary_source: str
    timezone: str
    source: SourceConfig
    parser_version: str
    rule_states: dict[str, RuleState]
    special: SpecialItemsConfig
    history: HistoryConfig
    tiers: TierRules
    excluded: ExcludedRules
    output: OutputConfig


def load_coverage_config(path: str | Path = DEFAULT_CONFIG_PATH) -> CoverageConfig:
    """Load and validate ``coverage.yml`` plus its rule files.

    Relative paths in the YAML are resolved relative to the current working
    directory (the repository root when run through ``collector.cli``); the
    sibling ``coverage_tiers.yml`` / ``coverage_excluded.yml`` references are
    resolved relative to the config file's directory (or the repository root)
    so the default ``config/coverage.yml`` works from anywhere.
    """
    config_path = Path(path)
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read coverage config {config_path}: {exc}") from exc
    root = _require_mapping(raw, f"{config_path}: top-level YAML")
    _require_fields(root, _TOP_LEVEL_FIELDS, str(config_path))

    version = _require_int(root["version"], "version", str(config_path), minimum=1)
    summary_source = _optional_string(
        root.get("summary_source", "recomputed_from_registrations"),
        "summary_source",
        str(config_path),
    )
    timezone = _require_string(root["timezone"], "timezone", str(config_path))
    source = _load_source(root["source"], str(config_path))
    parser_version = _load_parser_version(root["parser"], str(config_path))
    rule_states = _load_rule_states(root["rules"], str(config_path))
    special = _load_special_items(root["special_items"], str(config_path))
    history = _load_history(root["history"], str(config_path))
    output = _load_output(root["output"], str(config_path))

    tiers_path = _resolve_reference(
        config_path, rule_states["tiers"].form.get("config", "config/coverage_tiers.yml")
    )
    tiers = load_tiers_config(tiers_path, rule_states["tiers"])
    excluded_path = _resolve_reference(
        config_path,
        rule_states["excluded"].form.get("config", "config/coverage_excluded.yml"),
    )
    excluded = load_excluded_config(excluded_path, rule_states["excluded"])

    return CoverageConfig(
        version=version,
        summary_source=summary_source,
        timezone=timezone,
        source=source,
        parser_version=parser_version,
        rule_states=rule_states,
        special=special,
        history=history,
        tiers=tiers,
        excluded=excluded,
        output=output,
    )


# --- individual sections -----------------------------------------------------


def _load_source(raw: Any, where: str) -> SourceConfig:
    mapping = _require_mapping(raw, f"{where}: source")
    required = (
        "repo",
        "cache_path",
        "registered_dir",
        "multimodal_gen_dir",
        "ci_register_path",
    )
    _require_fields(mapping, required, f"{where}: source")
    repo = _require_string(mapping["repo"], "source.repo", where)
    cache_path = Path(_require_string(mapping["cache_path"], "source.cache_path", where))
    if not cache_path.is_absolute():
        cache_path = (Path.cwd() / cache_path).resolve()
    remote = _optional_string(mapping.get("remote", "origin"), "source.remote", where)
    registered_dir = _relative_dir(mapping["registered_dir"], "source.registered_dir", where)
    mm_dir = _relative_dir(
        mapping["multimodal_gen_dir"], "source.multimodal_gen_dir", where
    )
    ci_register_path = _relative_path(
        mapping["ci_register_path"], "source.ci_register_path", where
    )
    return SourceConfig(
        repo=repo,
        cache_path=cache_path,
        remote=remote,
        registered_dir=registered_dir,
        multimodal_gen_dir=mm_dir,
        ci_register_path=ci_register_path,
    )


def _load_parser_version(raw: Any, where: str) -> str:
    mapping = _require_mapping(raw, f"{where}: parser")
    return _require_string(mapping.get("version"), "parser.version", where)


def _load_rule_states(raw: Any, where: str) -> dict[str, RuleState]:
    mapping = _require_mapping(raw, f"{where}: rules")
    _require_fields(mapping, _TOP_LEVEL_RULES, f"{where}: rules")
    states: dict[str, RuleState] = {}
    for module in _TOP_LEVEL_RULES:
        block = _require_mapping(mapping[module], f"{where}: rules.{module}")
        status = _require_enum(
            block.get("status"), RULE_STATUSES, f"rules.{module}.status", where
        )
        version_raw = block.get("version")
        version = (
            None
            if version_raw is None
            else _require_int(version_raw, f"rules.{module}.version", where, minimum=1)
        )
        source = _optional_string(block.get("source"), f"rules.{module}.source", where)
        pending_reason = _optional_string(
            block.get("pending_reason"), f"rules.{module}.pending_reason", where
        )
        if status == "pending" and not pending_reason:
            raise ValueError(
                f"{where}: rules.{module}.pending_reason is required when status is pending"
            )
        form: dict[str, Any] = {}
        if module == "mapping":
            if status == "configured":
                key = _require_string(block.get("key"), "rules.mapping.key", where)
                if key != "file_path":
                    raise ValueError(
                        f"{where}: rules.mapping.key must be 'file_path' (NQ-14 A); "
                        f"got {key!r}"
                    )
                form["key"] = key
        elif module == "headline":
            if status == "configured":
                metric = _require_enum(
                    block.get("metric"), ("enabled", "registered"), "rules.headline.metric", where
                )
                unit = _require_enum(
                    block.get("unit"),
                    ("files", "registrations"),
                    "rules.headline.unit",
                    where,
                )
                if metric != "enabled" or unit != "files":
                    raise ValueError(
                        f"{where}: NQ-15 fixes the headline to metric='enabled', "
                        f"unit='files'; got metric={metric!r}, unit={unit!r}"
                    )
                formula = _require_string(
                    block.get("formula"), "rules.headline.formula", where
                )
                form.update({"metric": metric, "unit": unit, "formula": formula})
        elif module == "tiers":
            reference = block.get("config")
            if reference is not None and not isinstance(reference, str):
                raise ValueError(f"{where}: rules.tiers.config must be a string path")
            form["config"] = reference or "config/coverage_tiers.yml"
        elif module == "excluded":
            reference = block.get("config")
            if reference is not None and not isinstance(reference, str):
                raise ValueError(f"{where}: rules.excluded.config must be a string path")
            form["config"] = reference or "config/coverage_excluded.yml"
        states[module] = RuleState(
            status=status,
            version=version,
            source=source,
            pending_reason=pending_reason,
            form=form,
        )
    return states


def _load_special_items(raw: Any, where: str) -> SpecialItemsConfig:
    mapping = _require_mapping(raw, f"{where}: special_items")
    required = (
        "multimodal_gen_included",
        "full_suite_included",
        "full_suite_label",
        "empty_suite_handling",
        "workflow_matrix_parsing",
    )
    _require_fields(mapping, required, f"{where}: special_items")
    mm_included = _require_bool(
        mapping["multimodal_gen_included"], "special_items.multimodal_gen_included", where
    )
    full_included = _require_bool(
        mapping["full_suite_included"], "special_items.full_suite_included", where
    )
    if not full_included:
        raise ValueError(
            f"{where}: NQ-16 includes full-* suites (marked manual); "
            "special_items.full_suite_included must be true"
        )
    label = _require_string(
        mapping["full_suite_label"], "special_items.full_suite_label", where
    )
    empty_handling = _require_enum(
        mapping["empty_suite_handling"],
        ("unknown",),
        "special_items.empty_suite_handling",
        where,
    )
    matrix = _require_bool(
        mapping["workflow_matrix_parsing"], "special_items.workflow_matrix_parsing", where
    )
    if matrix:
        raise ValueError(
            f"{where}: v1 does not parse workflow matrices (NQ-16); "
            "special_items.workflow_matrix_parsing must be false"
        )
    return SpecialItemsConfig(
        multimodal_gen_included=mm_included,
        full_suite_included=full_included,
        full_suite_label=label,
        empty_suite_handling=empty_handling,
        workflow_matrix_parsing=matrix,
    )


def _load_history(raw: Any, where: str) -> HistoryConfig:
    mapping = _require_mapping(raw, f"{where}: history")
    required = (
        "enabled",
        "days",
        "recently_added_days",
        "fetch_missing_blobs",
        "fetch_batch_size",
        "cache_dir",
    )
    _require_fields(mapping, required, f"{where}: history")
    enabled = _require_bool(mapping["enabled"], "history.enabled", where)
    raw_days = mapping["days"]
    if not isinstance(raw_days, (list, tuple)) or not raw_days:
        raise ValueError(f"{where}: history.days must be a non-empty list of ints")
    days: list[int] = []
    for index, value in enumerate(raw_days):
        day = _require_int(value, f"history.days[{index}]", where, minimum=1)
        if day in days:
            raise ValueError(f"{where}: history.days contains duplicate {day}")
        days.append(day)
    recent_days = _require_int(
        mapping["recently_added_days"], "history.recently_added_days", where, minimum=1
    )
    fetch_missing = _require_bool(
        mapping["fetch_missing_blobs"], "history.fetch_missing_blobs", where
    )
    batch_size = _require_int(
        mapping["fetch_batch_size"], "history.fetch_batch_size", where, minimum=1
    )
    timeout = _require_int(
        mapping.get("fetch_timeout_seconds", 300),
        "history.fetch_timeout_seconds",
        where,
        minimum=1,
    )
    # Relative cache dirs are resolved against the collector's --data directory
    # by the service; an absolute path is used as-is.
    cache_dir = Path(_require_string(mapping["cache_dir"], "history.cache_dir", where))
    return HistoryConfig(
        enabled=enabled,
        days=tuple(sorted(days)),
        recently_added_days=recent_days,
        fetch_missing_blobs=fetch_missing,
        fetch_batch_size=batch_size,
        fetch_timeout_seconds=timeout,
        cache_dir=cache_dir,
    )


def _load_output(raw: Any, where: str) -> OutputConfig:
    mapping = _require_mapping(raw, f"{where}: output")
    _require_fields(mapping, ("overview", "trends_pattern", "recently_added"), f"{where}: output")
    overview = _require_string(mapping["overview"], "output.overview", where)
    pattern = _require_string(mapping["trends_pattern"], "output.trends_pattern", where)
    if "{days}" not in pattern:
        raise ValueError(f"{where}: output.trends_pattern must contain '{{days}}'")
    recently = _require_string(mapping["recently_added"], "output.recently_added", where)
    for name in (overview, recently):
        if "/" in name or "\\" in name or name in (".", ".."):
            raise ValueError(f"{where}: output file names must be plain file names: {name!r}")
    return OutputConfig(overview=overview, trends_pattern=pattern, recently_added=recently)


# --- tier rules --------------------------------------------------------------


def load_tiers_config(path: Path, state: RuleState) -> TierRules:
    """Load and validate ``coverage_tiers.yml``."""
    raw = _read_yaml(path)
    mapping = _require_mapping(raw, f"{path}: top-level YAML")
    _require_fields(mapping, ("version", "source", "cuda", "npu"), str(path))
    version_raw = mapping["version"]
    version = (
        None
        if version_raw is None
        else _require_int(version_raw, "version", str(path), minimum=1)
    )
    source = _require_string(mapping["source"], "source", str(path))

    cuda = _require_mapping(mapping["cuda"], f"{path}: cuda")
    _require_fields(cuda, ("status", "rules"), f"{path}: cuda")
    cuda_status = _require_enum(cuda["status"], RULE_STATUSES, "cuda.status", str(path))
    cuda_rules = _parse_tier_rules(cuda["rules"], "cuda.rules", str(path), allow_empty=cuda_status == "pending")
    unknown_tier = _optional_string(cuda.get("unknown_tier", "unknown"), "cuda.unknown_tier", str(path))
    if unknown_tier != "unknown":
        raise ValueError(f"{path}: cuda.unknown_tier must be 'unknown'")
    raw_priority = cuda.get("file_priority")
    if raw_priority is None:
        priority = ("kernel", "extra", "core", "unknown")
    else:
        if not isinstance(raw_priority, (list, tuple)) or not raw_priority:
            raise ValueError(f"{path}: cuda.file_priority must be a non-empty list")
        priority = tuple(str(item) for item in raw_priority)
        if "unknown" not in priority or len(set(priority)) != len(priority):
            raise ValueError(f"{path}: cuda.file_priority must be unique and include 'unknown'")
        for tier in priority:
            if tier not in TIERS:
                raise ValueError(f"{path}: cuda.file_priority has unknown tier {tier!r}")
    cadence = _require_mapping(cuda.get("cadence", {}), f"{path}: cuda.cadence")
    nightly_regex = _require_string(
        cadence.get("nightly_suite_regex", "^(nightly|weekly)-"),
        "cuda.cadence.nightly_suite_regex",
        str(path),
    )
    _compile_regex(nightly_regex, "cuda.cadence.nightly_suite_regex", str(path))

    npu = _require_mapping(mapping["npu"], f"{path}: npu")
    _require_fields(npu, ("status",), f"{path}: npu")
    npu_status = _require_enum(npu["status"], RULE_STATUSES, "npu.status", str(path))
    npu_pending_reason = _optional_string(
        npu.get("pending_reason"), "npu.pending_reason", str(path)
    )
    if npu_status == "pending" and not npu_pending_reason:
        raise ValueError(f"{path}: npu.pending_reason is required when npu.status is pending")
    npu_rules = _parse_tier_rules(
        npu.get("rules", []), "npu.rules", str(path), allow_empty=npu_status == "pending"
    )

    if state.status == "configured" and (
        cuda_status != "configured" or npu_status != "configured"
    ):
        raise ValueError(
            f"{path}: cuda.status {cuda_status!r} / npu.status {npu_status!r} does not "
            "match rules.tiers.status 'configured' (both sides must be configured)"
        )
    if state.version is not None and version is not None and state.version != version:
        raise ValueError(
            f"{path}: version {version} does not match rules.tiers.version {state.version}"
        )
    return TierRules(
        version=version,
        source=source,
        cuda_status=cuda_status,
        cuda_rules=tuple(cuda_rules),
        unknown_tier=unknown_tier,
        file_priority=priority,
        nightly_suite_regex=nightly_regex,
        npu_status=npu_status,
        npu_pending_reason=npu_pending_reason,
        npu_rules=tuple(npu_rules),
    )


def _parse_tier_rules(
    raw: Any, where: str, file_path: str, *, allow_empty: bool
) -> list[TierRule]:
    if raw is None:
        raw = []
    if not isinstance(raw, (list, tuple)):
        raise ValueError(f"{file_path}: {where} must be a list")
    if not raw and not allow_empty:
        raise ValueError(f"{file_path}: {where} must not be empty when status is configured")
    rules: list[TierRule] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(raw):
        label = f"{where}[{index}]"
        mapping = _require_mapping(item, f"{file_path}: {label}")
        _require_fields(mapping, ("id", "tier", "match"), f"{file_path}: {label}")
        rule_id = _require_string(mapping["id"], f"{label}.id", file_path)
        if rule_id in seen_ids:
            raise ValueError(f"{file_path}: duplicate tier rule id {rule_id!r}")
        seen_ids.add(rule_id)
        tier = _require_enum(mapping["tier"], TIERS, f"{label}.tier", file_path)
        match = _validate_match(mapping["match"], f"{label}.match", file_path, tier=True)
        description = _optional_string(mapping.get("description"), f"{label}.description", file_path)
        rules.append(TierRule(id=rule_id, tier=tier, match=match, description=description))
    return rules


# --- excluded rules ----------------------------------------------------------


def load_excluded_config(path: Path, state: RuleState) -> ExcludedRules:
    """Load and validate ``coverage_excluded.yml``."""
    raw = _read_yaml(path)
    mapping = _require_mapping(raw, f"{path}: top-level YAML")
    _require_fields(mapping, ("status", "source", "rules"), str(path))
    status = _require_enum(mapping["status"], RULE_STATUSES, "status", str(path))
    version_raw = mapping.get("version")
    version = (
        None
        if version_raw is None
        else _require_int(version_raw, "version", str(path), minimum=1)
    )
    source = _require_string(mapping["source"], "source", str(path))
    pending_reason = _optional_string(
        mapping.get("pending_reason"), "pending_reason", str(path)
    )
    if status == "pending" and not pending_reason:
        raise ValueError(f"{path}: pending_reason is required when status is pending")
    if status == "configured" and version is None:
        raise ValueError(f"{path}: version is required when status is configured")
    rules = _parse_excluded_rules(mapping["rules"], str(path), allow_empty=status == "pending")
    if state.status != status:
        raise ValueError(
            f"{path}: excluded config status {status!r} does not match "
            f"rules.excluded.status {state.status!r} in coverage.yml"
        )
    if state.status == "configured" and state.version is not None and version != state.version:
        raise ValueError(
            f"{path}: version {version} does not match rules.excluded.version {state.version}"
        )
    return ExcludedRules(
        status=status,
        version=version,
        source=source,
        pending_reason=pending_reason,
        rules=tuple(rules),
    )


def _parse_excluded_rules(raw: Any, file_path: str, *, allow_empty: bool) -> list[ExcludedRule]:
    if raw is None:
        raw = []
    if not isinstance(raw, (list, tuple)):
        raise ValueError(f"{file_path}: rules must be a list")
    if not raw and not allow_empty:
        raise ValueError(f"{file_path}: rules must not be empty when status is configured")
    rules: list[ExcludedRule] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(raw):
        label = f"rules[{index}]"
        mapping = _require_mapping(item, f"{file_path}: {label}")
        _require_fields(mapping, ("id", "reason", "match"), f"{file_path}: {label}")
        rule_id = _require_string(mapping["id"], f"{label}.id", file_path)
        if rule_id in seen_ids:
            raise ValueError(f"{file_path}: duplicate excluded rule id {rule_id!r}")
        seen_ids.add(rule_id)
        reason = _require_string(mapping["reason"], f"{label}.reason", file_path)
        match = _validate_match(mapping["match"], f"{label}.match", file_path, tier=False)
        backend = match.get("backend")
        if backend is not None and backend != "CUDA":
            raise ValueError(
                f"{file_path}: {label}.match.backend must be 'CUDA' (NPU-Excluded only "
                f"applies to NVIDIA/CUDA tests); got {backend!r}"
            )
        rules.append(ExcludedRule(id=rule_id, reason=reason, match=match))
    return rules


# --- shared validation helpers ----------------------------------------------


def _validate_match(raw: Any, where: str, file_path: str, *, tier: bool) -> dict[str, Any]:
    mapping = _require_mapping(raw, f"{file_path}: {where}")
    if not mapping:
        raise ValueError(f"{file_path}: {where} must not be empty")
    allowed = {"suite_regex", "filename_regex", "folder_regex"}
    if not tier:
        allowed |= {"backend", "folder", "nightly"}
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        raise ValueError(f"{file_path}: {where} has unknown key(s): {', '.join(unknown)}")
    match: dict[str, Any] = {}
    for key in ("suite_regex", "filename_regex", "folder_regex"):
        if key in mapping:
            value = mapping[key]
            if not isinstance(value, str) or not value:
                raise ValueError(f"{file_path}: {where}.{key} must be a non-empty regex string")
            _compile_regex(value, f"{where}.{key}", file_path)
            match[key] = value
    if "backend" in mapping:
        backend = mapping["backend"]
        if not isinstance(backend, str) or not backend:
            raise ValueError(f"{file_path}: {where}.backend must be a backend name string")
        match["backend"] = backend
    if "folder" in mapping:
        folders = mapping["folder"]
        if not isinstance(folders, (list, tuple)) or not all(
            isinstance(folder, str) and folder for folder in folders
        ):
            raise ValueError(f"{file_path}: {where}.folder must be a list of folder names")
        match["folder"] = list(folders)
    if "nightly" in mapping:
        match["nightly"] = _require_bool(mapping["nightly"], f"{where}.nightly", file_path)
    return match


def _compile_regex(pattern: str, where: str, file_path: str) -> re.Pattern[str]:
    try:
        return re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"{file_path}: invalid regex in {where}: {exc}") from exc


def _resolve_reference(config_path: Path, value: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        return candidate
    searches = (
        Path.cwd() / candidate,
        config_path.parent / candidate,
        config_path.parent.parent / candidate,
    )
    for option in searches:
        if option.is_file():
            return option
    return Path.cwd() / candidate


def _read_yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read coverage rule file {path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {path}: {exc}") from exc


def _require_mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{where} must be a mapping")
    return dict(value)


def _require_fields(mapping: Mapping[str, Any], fields: tuple[str, ...], where: str) -> None:
    missing = [field for field in fields if field not in mapping]
    if missing:
        raise ValueError(f"{where}: missing required field(s): {', '.join(missing)}")


def _require_string(value: Any, where: str, file_path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{file_path}: {where} must be a non-empty string")
    return value.strip()


def _optional_string(value: Any, where: str, file_path: str) -> str | None:
    if value is None:
        return None
    return _require_string(value, where, file_path)


def _require_relative_path(value: Any, where: str, file_path: str) -> str:
    text = _require_string(value, where, file_path)
    if text.startswith("/") or "\\" in text or ".." in text.split("/"):
        raise ValueError(f"{file_path}: {where} must be a repo-relative POSIX path")
    return text


def _relative_path(value: Any, where: str, file_path: str) -> str:
    return _require_relative_path(value, where, file_path)


def _relative_dir(value: Any, where: str, file_path: str) -> str:
    text = _require_relative_path(value, where, file_path)
    return text.rstrip("/")


def _require_enum(value: Any, allowed: tuple[str, ...], where: str, file_path: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(
            f"{file_path}: {where} must be one of {list(allowed)}; got {value!r}"
        )
    return value


def _require_int(value: Any, where: str, file_path: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{file_path}: {where} must be an integer; got {value!r}")
    if minimum is not None and value < minimum:
        raise ValueError(f"{file_path}: {where} must be >= {minimum}; got {value}")
    return value


def _require_bool(value: Any, where: str, file_path: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{file_path}: {where} must be a boolean; got {value!r}")
    return value
