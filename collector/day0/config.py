"""Day-0 model/workflow configuration loading and validation.

``config/day0_models.yml`` is the business-owned input for the Day-0 page. As of
2026-12-25 P-02 (workflows) is answered: the Day-0 workflow list is the three
confirmed NPU pipelines (``nightly-test-npu.yml``, ``nightly-pr-test-npu.yml``,
``pr-test-npu.yml``; manual ``full-test-npu.yml`` stays separate/not counted).
The model list (P-01), the required-recipe-cell rules (P-09) and the checkpoint
list/source (P-03) are still pending. From 2026-12-25 the shipped config shows a
**provisional** model list (``models_provisional: true``, 13 models with
dedicated tests in the three Day-0 workflows; workbook P-10) so the page can
render honest rows while P-01/P-10 remain pending. ``required_cells_pending``
stays true, so required-cell coverage is still null/pending. The ``models``
schema is implemented and tested so the page can be populated as soon as
business answers arrive (see the comments in the YAML file).

The loader validates structure and produces a :class:`Day0Config`; pending
output (`pending` / `pending_details`) is derived from the state of the inputs
rather than copied blindly from the YAML, so a stale pending entry cannot
survive after the corresponding input is configured. ``pending`` items in the
YAML only supply page copy (ID, title, description) for the three current
contract keys (P-01, P-09, P-03).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

DEFAULT_TIMEZONE = "Asia/Shanghai"
DEFAULT_WINDOW_DAYS = 14
DEFAULT_INCLUDE_WORKFLOWS = (
    "nightly-test-npu.yml",
    "nightly-pr-test-npu.yml",
    "pr-test-npu.yml",
)
DEFAULT_MANUAL_WORKFLOWS = ("full-test-npu.yml",)
DEFAULT_MANUAL_POLICY = "separate_not_counted"
DEFAULT_SHARED_ONLY_DEFINITION = (
    "only shared/generic tests cover the model; no model-dedicated job"
)
DEFAULT_RECIPE_CACHE_DIR = "cache/sglang"
DEFAULT_RECIPE_ROOT = "docs/src/snippets/configs"
DEFAULT_REPO = "sgl-project/sglang"
DEFAULT_WORKFLOW_GROUPS: dict[str, str] = {
    "nightly-test-npu.yml": "nightly",
    "nightly-pr-test-npu.yml": "nightly",
    "pr-test-npu.yml": "pr",
}
DEFAULT_WORKFLOW_ALIASES: dict[str, str] = {
    "npu_nightly": "nightly-test-npu.yml",
    "npu_nightly_pr": "nightly-pr-test-npu.yml",
}

# Confirmed Day-0 NPU PR attribution policy (2026-12-26): identity is label:npu
# only; attribution is by PR title aliases stored per model under
# ``models[].prs``; no all-PR denominator, no title-tag/author/deepseek-label
# identity, no sections, no day0 metric; revert is a badge only.
DEFAULT_PRS_POLICY: dict[str, Any] = {
    "source": "npu-prs",
    "identity": "label:npu",
    "merged_snapshot": "api/npu-prs/merged-trend.json",
    "open_snapshot": "api/npu-prs/open.json",
    "window_days": 365,
    "day0_flag": "skip",
    "revert_badge": True,
}

# Registered NPU tests definition (approved 2026-12-26): unique registered test
# files under the local clone's test/registered/npu, plus nightly multi-node
# matrix test cases; scheduled = suite in nightly-*/extra-* (Day-0 workflows) or
# the nightly multi-node matrix; full-* suites are kept but scheduled=false.
DEFAULT_TESTS_POLICY: dict[str, Any] = {
    "root": "test/registered/npu",
    "multi_node_workflow": ".github/workflows/nightly-test-npu.yml",
    "scheduled_prefixes": ["nightly-", "extra-"],
    "manual_prefixes": ["full-"],
    "include_full_manual": True,
}

# Current Day-0 pending keys, in stable contract order: P-01 model list,
# P-09 required recipe cells, P-03 checkpoint list/source. P-02 (workflows) is
# answered (2026-12-25) and is no longer a pending key.
PENDING_KEYS: tuple[str, ...] = ("model_list", "required_cells", "checkpoint_source")
PENDING_LABELS: dict[str, str] = {
    "model_list": "Model list",
    "required_cells": "Required recipe cells",
    "checkpoint_source": "Checkpoint list/source",
}
PENDING_DEFAULT_IDS: dict[str, str] = {
    "model_list": "P-01",
    "required_cells": "P-09",
    "checkpoint_source": "P-03",
}
REQUIRED_RULES: tuple[str, ...] = ("model_hw_p11", "quant_cell_p09")
DEFAULT_REQUIRED_RULE = "model_hw_p11"

PENDING_DEFAULT_DESCRIPTIONS: dict[str, str] = {
    "model_list": "Which models, families, variants and aliases should Day-0 show? The current provisional list (if configured) is temporary; final P-01 and P-10 are pending. No recipe model is added automatically.",
    "required_cells": (
        "When a model has multiple recipe options, which recipe/cells must be covered? "
        "Do all static A3/A5 cells count as required? Do the 4 unverified cells count? "
        "How should runModes=python / dynamic cells be handled? Formal business confirmation "
        "(P-09) is still pending; a temporary user rule (P-11) is in effect."
    ),
    "checkpoint_source": "Fixed checkpoint list/source; links only, with no download or availability verification.",
}
PENDING_DEFAULT_CURRENT_HANDLING: dict[str, str] = {
    "model_list": "Model list is pending (P-01 final / P-10 provisional list). Any configured provisional list is shown for information only; no recipe model is added automatically. The recipe parser runs for readiness statistics only.",
    "required_cells": (
        "Formal P-09 business confirmation is pending; temporary P-11 rule (2026-12-26): required "
        "is model/submodel + hardware when the matched recipe has that hardware (hardware scope "
        "A2/A3/A5; A2 is not excluded; current 13 provisional models fall on A3/A5). Multiple "
        "quant/strategy/nodes cells for the same model+hardware collapse into one required unit; "
        "unverified cells count with verified=false; dynamic/no-static-cell recipes are excluded; "
        "no-recipe models are allowed. The recipe parser readiness stats (14 recipes / 40 NPU "
        "cells, 36 verified / 4 unverified) are readiness only. Matrix/required are provisional "
        "(P-11), not final."
    ),
    "checkpoint_source": "Checkpoint module pending; recipe modelNames candidates are recorded by the parser as unverified and are not used as model checkpoints.",
}


class Day0ConfigError(ValueError):
    """Raised when ``day0_models.yml`` is missing required fields or invalid."""


@dataclass(frozen=True)
class Day0Config:
    """Validated Day-0 configuration."""

    version: int
    timezone: str
    models: tuple[dict[str, Any], ...] = ()
    window_days: int = DEFAULT_WINDOW_DAYS
    include_workflows: tuple[str, ...] = DEFAULT_INCLUDE_WORKFLOWS
    manual_workflows: tuple[str, ...] = DEFAULT_MANUAL_WORKFLOWS
    manual_policy: str = DEFAULT_MANUAL_POLICY
    shared_only_definition: str = DEFAULT_SHARED_ONLY_DEFINITION
    # P-02 answered: workflows are confirmed. Kept as metadata for compatibility;
    # it no longer creates a pending key or keeps CI statuses pending.
    workflows_pending: bool = False
    # P-09 formal business confirmation pending by default: keeps P-09 in the
    # pending list/notes. ``required_rule`` decides whether coverage is computed
    # provisionally under the temporary P-11 model+hardware rule (default) or
    # under the legacy P-09 quant-cell provisional rule.
    required_cells_pending: bool = True
    required_rule: str = DEFAULT_REQUIRED_RULE
    required_cells_provisional: bool = False
    # P-10 provisional model list: models are shown as a temporary list while the
    # final P-01 list stays pending. ``model_list_pending`` is true for either an
    # empty or a provisional model list; ``available`` can still be true.
    models_provisional: bool = False
    workflow_groups: dict[str, str] = field(
        default_factory=lambda: dict(DEFAULT_WORKFLOW_GROUPS)
    )
    workflow_aliases: dict[str, str] = field(
        default_factory=lambda: dict(DEFAULT_WORKFLOW_ALIASES)
    )
    checkpoint_source_pending: bool = True
    repo: str = DEFAULT_REPO
    recipe_cache_dir: str = DEFAULT_RECIPE_CACHE_DIR
    recipe_root: str = DEFAULT_RECIPE_ROOT
    recipe_commit: str | None = None
    cookbook_base_url: str | None = None
    ci_source: str = "nightly-ci"
    prs_source: str = "npu-prs"
    image_policy: dict[str, Any] = field(default_factory=dict)
    checkpoint_policy: dict[str, Any] = field(default_factory=dict)
    prs_policy: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_PRS_POLICY))
    tests_policy: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_TESTS_POLICY))
    pending_items: tuple[dict[str, Any], ...] = ()
    source_path: str | None = None

    @property
    def model_list_pending(self) -> bool:
        """Final P-01 list is pending when the list is empty or provisional."""
        return (not self.models) or self.models_provisional

    def pending_keys(self) -> tuple[str, ...]:
        """Return pending contract keys in stable contract order."""
        keys: list[str] = []
        if self.model_list_pending:
            keys.append("model_list")
        if self.required_cells_pending:
            keys.append("required_cells")
        if self.checkpoint_source_pending:
            keys.append("checkpoint_source")
        return tuple(keys)

    def pending_details(self) -> list[dict[str, Any]]:
        """Return page-ready pending entries (one per pending key)."""
        configured = {item["key"]: item for item in self.pending_items}
        details: list[dict[str, Any]] = []
        for key in self.pending_keys():
            item = dict(configured.get(key, {}))
            item.setdefault("id", PENDING_DEFAULT_IDS.get(key, ""))
            item.setdefault("key", key)
            item.setdefault("label", PENDING_LABELS.get(key, key))
            item.setdefault("title", PENDING_LABELS.get(key, key))
            item.setdefault("description", PENDING_DEFAULT_DESCRIPTIONS.get(key, "Pending business confirmation."))
            item.setdefault("current_handling", PENDING_DEFAULT_CURRENT_HANDLING.get(key, ""))
            item.setdefault("status", "pending")
            item.setdefault("priority", "P0")
            details.append(item)
        return details


def _config_error(source: str, message: str) -> Day0ConfigError:
    return Day0ConfigError(f"{source}: {message}")


def _require_mapping(value: Any, source: str, field_name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _config_error(source, f"{field_name!r} must be a mapping")
    return value


def _require_list(value: Any, source: str, field_name: str) -> list[Any]:
    if not isinstance(value, list):
        raise _config_error(source, f"{field_name!r} must be a list")
    return value


def _positive_int(value: Any, source: str, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise _config_error(source, f"{field_name!r} must be a positive integer")
    return value


def _bool(value: Any, source: str, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise _config_error(source, f"{field_name!r} must be a boolean")
    return value


def _string(value: Any, source: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _config_error(source, f"{field_name!r} must be a non-empty string")
    return value.strip()


def _string_mapping(value: Any, source: str, field_name: str) -> dict[str, str]:
    mapping = _require_mapping(value, source, field_name)
    out: dict[str, str] = {}
    for key, item in mapping.items():
        if not isinstance(key, str) or not key.strip():
            raise _config_error(source, f"{field_name} keys must be non-empty strings")
        if not isinstance(item, str) or not item.strip():
            raise _config_error(
                source, f"{field_name}[{key!r}] must be a non-empty string"
            )
        out[key.strip()] = item.strip()
    return out


def _string_list(value: Any, source: str, field_name: str) -> tuple[str, ...]:
    values = _require_list(value, source, field_name)
    out: list[str] = []
    for index, item in enumerate(values):
        if not isinstance(item, str) or not item.strip():
            raise _config_error(
                source, f"{field_name}[{index}] must be a non-empty string"
            )
        out.append(item.strip())
    return tuple(out)


def _validate_alias_fields(mapping: dict[str, Any], source: str, where: str) -> None:
    """Validate shared PR/test title/path alias fields."""
    for alias_field in (
        "aliases",
        "variant_aliases",
        "base_aliases",
        "variant_tokens",
        "sibling_tokens",
        "exclude_after",
    ):
        if alias_field in mapping:
            _string_list(mapping[alias_field], source, f"{where}.{alias_field}")
    if "context_aliases" in mapping:
        contexts = _require_list(mapping["context_aliases"], source, f"{where}.context_aliases")
        for context_index, context in enumerate(contexts):
            context_where = f"{where}.context_aliases[{context_index}]"
            context_map = _require_mapping(context, source, context_where)
            _string(context_map.get("alias"), source, f"{context_where}.alias")
            if "requires" in context_map:
                _string_list(context_map["requires"], source, f"{context_where}.requires")


def _parse_models(raw: Any, source: str) -> tuple[dict[str, Any], ...]:
    values = _require_list(raw, source, "models")
    models: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(values):
        where = f"models[{index}]"
        model = _require_mapping(item, source, where)
        for required in ("key", "name", "family"):
            if required not in model:
                raise _config_error(source, f"{where}: missing required field {required!r}")
        key = _string(model["key"], source, f"{where}.key")
        _string(model["name"], source, f"{where}.name")
        _string(model["family"], source, f"{where}.family")
        if key in seen:
            raise _config_error(source, f"duplicate model key {key!r}")
        seen.add(key)
        for list_field in ("aliases", "recipes"):
            if list_field in model:
                _string_list(model[list_field], source, f"{where}.{list_field}")
        if "ci" in model:
            ci = _require_mapping(model["ci"], source, f"{where}.ci")
            for suite_field in ("suites", "shared_suites"):
                if suite_field in ci:
                    _require_list(ci[suite_field], source, f"{where}.ci.{suite_field}")
                    for suite_index, suite in enumerate(ci[suite_field]):
                        if isinstance(suite, str):
                            if not suite.strip():
                                raise _config_error(
                                    source,
                                    f"{where}.ci.{suite_field}[{suite_index}] must be non-empty",
                                )
                        elif isinstance(suite, dict):
                            if not isinstance(suite.get("suite"), str) or not suite["suite"].strip():
                                raise _config_error(
                                    source,
                                    f"{where}.ci.{suite_field}[{suite_index}] needs a non-empty 'suite'",
                                )
                        else:
                            raise _config_error(
                                source,
                                f"{where}.ci.{suite_field}[{suite_index}] must be a string or mapping",
                            )
        if "checkpoints" in model:
            _require_list(model["checkpoints"], source, f"{where}.checkpoints")
        if "recipe_variants" in model:
            _string_list(model["recipe_variants"], source, f"{where}.recipe_variants")
        if "cookbook_url" in model and model["cookbook_url"] is not None:
            cookbook_url = _string(model["cookbook_url"], source, f"{where}.cookbook_url")
            if not cookbook_url.startswith("https://"):
                raise _config_error(source, f"{where}.cookbook_url must be an https URL or null")
        for alias_key in ("prs", "tests"):
            if alias_key in model:
                alias_map = _require_mapping(model[alias_key], source, f"{where}.{alias_key}")
                _validate_alias_fields(alias_map, source, f"{where}.{alias_key}")
        models.append(dict(model))
    return tuple(models)


def _parse_pending_items(
    raw: Any, source: str
) -> tuple[dict[str, Any], ...]:
    if raw is None:
        return ()
    values = _require_list(raw, source, "pending")
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, value in enumerate(values):
        where = f"pending[{index}]"
        item = _require_mapping(value, source, where)
        key = _string(item.get("key"), source, f"{where}.key")
        if key in seen:
            raise _config_error(source, f"duplicate pending key {key!r}")
        seen.add(key)
        entry = {str(k): v for k, v in item.items()}
        entry["key"] = key
        items.append(entry)
    return tuple(items)


def _parse_prs_policy(raw: Any, source: str) -> dict[str, Any]:
    mapping = _require_mapping(raw, source, "prs") if raw is not None else {}
    policy = dict(DEFAULT_PRS_POLICY)
    policy.update(mapping)
    policy["source"] = _string(policy.get("source"), source, "prs.source")
    identity = _string(policy.get("identity"), source, "prs.identity")
    if identity != "label:npu":
        raise _config_error(
            source,
            "prs.identity must be 'label:npu' (confirmed: no title-tag/author/deepseek-label identity)",
        )
    policy["identity"] = identity
    policy["merged_snapshot"] = _string(
        policy.get("merged_snapshot"), source, "prs.merged_snapshot"
    )
    policy["open_snapshot"] = _string(policy.get("open_snapshot"), source, "prs.open_snapshot")
    policy["window_days"] = _positive_int(
        policy.get("window_days"), source, "prs.window_days"
    )
    day0_flag = _string(policy.get("day0_flag"), source, "prs.day0_flag")
    if day0_flag != "skip":
        raise _config_error(source, "prs.day0_flag must be 'skip' (day0 flag is not used)")
    policy["day0_flag"] = day0_flag
    policy["revert_badge"] = _bool(policy.get("revert_badge"), source, "prs.revert_badge")
    return policy


def _parse_tests_policy(raw: Any, source: str) -> dict[str, Any]:
    mapping = _require_mapping(raw, source, "tests") if raw is not None else {}
    policy = dict(DEFAULT_TESTS_POLICY)
    policy.update(mapping)
    policy["root"] = _string(policy.get("root"), source, "tests.root")
    policy["multi_node_workflow"] = _string(
        policy.get("multi_node_workflow"), source, "tests.multi_node_workflow"
    )
    policy["scheduled_prefixes"] = list(
        _string_list(policy.get("scheduled_prefixes"), source, "tests.scheduled_prefixes")
    )
    policy["manual_prefixes"] = list(
        _string_list(policy.get("manual_prefixes"), source, "tests.manual_prefixes")
    )
    policy["include_full_manual"] = _bool(
        policy.get("include_full_manual"), source, "tests.include_full_manual"
    )
    return policy


def parse_config_dict(raw: Any, *, source: str = "<config>") -> Day0Config:
    """Validate a raw Day-0 configuration mapping."""
    root = _require_mapping(raw, source, "top-level YAML")
    if "version" not in root:
        raise _config_error(source, "missing required top-level field 'version'")
    version = _positive_int(root["version"], source, "version")
    timezone = _string(root.get("timezone", DEFAULT_TIMEZONE), source, "timezone")
    models = _parse_models(root.get("models", []), source)

    status = root.get("status", {})
    status_map = _require_mapping(status, source, "status") if status is not None else {}
    window_days = _positive_int(
        status_map.get("window_days", DEFAULT_WINDOW_DAYS), source, "status.window_days"
    )
    if "include_workflows" in status_map:
        include_workflows = _string_list(
            status_map["include_workflows"], source, "status.include_workflows"
        )
    else:
        include_workflows = DEFAULT_INCLUDE_WORKFLOWS
    if "manual_workflows" in status_map:
        manual_workflows = _string_list(
            status_map["manual_workflows"], source, "status.manual_workflows"
        )
    else:
        manual_workflows = DEFAULT_MANUAL_WORKFLOWS
    manual_policy = _string(
        status_map.get("manual_policy", DEFAULT_MANUAL_POLICY),
        source,
        "status.manual_policy",
    )
    shared_only_definition = _string(
        status_map.get("shared_only_definition", DEFAULT_SHARED_ONLY_DEFINITION),
        source,
        "status.shared_only_definition",
    )
    workflows_pending = _bool(
        status_map.get("workflows_pending", False),
        source,
        "status.workflows_pending",
    )
    required_cells_pending = _bool(
        root.get("required_cells_pending", True),
        source,
        "required_cells_pending",
    )
    required_rule = root.get("required_rule", DEFAULT_REQUIRED_RULE)
    if not isinstance(required_rule, str) or required_rule not in REQUIRED_RULES:
        raise _config_error(
            source,
            f"required_rule must be one of {', '.join(REQUIRED_RULES)}",
        )
    required_cells_provisional = _bool(
        root.get("required_cells_provisional", required_rule == "model_hw_p11"),
        source,
        "required_cells_provisional",
    )
    models_provisional = _bool(
        root.get("models_provisional", False),
        source,
        "models_provisional",
    )
    if "workflow_groups" in status_map:
        workflow_groups = _string_mapping(
            status_map["workflow_groups"], source, "status.workflow_groups"
        )
    else:
        workflow_groups = dict(DEFAULT_WORKFLOW_GROUPS)
    if "workflow_aliases" in status_map:
        workflow_aliases = _string_mapping(
            status_map["workflow_aliases"], source, "status.workflow_aliases"
        )
    else:
        workflow_aliases = dict(DEFAULT_WORKFLOW_ALIASES)

    sources = root.get("sources", {})
    sources_map = _require_mapping(sources, source, "sources") if sources is not None else {}
    repo = _string(sources_map.get("repo", DEFAULT_REPO), source, "sources.repo")
    recipe_cache_dir = _string(
        sources_map.get("recipe_cache_dir", DEFAULT_RECIPE_CACHE_DIR),
        source,
        "sources.recipe_cache_dir",
    )
    recipe_root = _string(
        sources_map.get("recipe_root", DEFAULT_RECIPE_ROOT),
        source,
        "sources.recipe_root",
    )
    recipe_commit_raw = sources_map.get("recipe_commit")
    recipe_commit: str | None
    if recipe_commit_raw in (None, "", "auto"):
        recipe_commit = None
    else:
        recipe_commit = _string(recipe_commit_raw, source, "sources.recipe_commit")
    cookbook_base_raw = sources_map.get("cookbook_base_url")
    cookbook_base_url = (
        _string(cookbook_base_raw, source, "sources.cookbook_base_url")
        if cookbook_base_raw not in (None, "")
        else None
    )
    ci_source = _string(
        sources_map.get("ci_source", "nightly-ci"), source, "sources.ci_source"
    )
    prs_source = _string(
        sources_map.get("prs_source", "npu-prs"), source, "sources.prs_source"
    )

    image_raw = root.get("image_policy", {})
    image_policy = (
        _require_mapping(image_raw, source, "image_policy")
        if image_raw is not None
        else {}
    )
    checkpoint_raw = root.get("checkpoint_policy", {})
    checkpoint_policy = (
        _require_mapping(checkpoint_raw, source, "checkpoint_policy")
        if checkpoint_raw is not None
        else {}
    )
    checkpoint_source_pending = _bool(
        checkpoint_policy.get("source_pending", True),
        source,
        "checkpoint_policy.source_pending",
    )
    prs_policy = _parse_prs_policy(root.get("prs"), source)
    tests_policy = _parse_tests_policy(root.get("tests"), source)
    pending_items = _parse_pending_items(root.get("pending"), source)

    return Day0Config(
        version=version,
        timezone=timezone,
        models=models,
        window_days=window_days,
        include_workflows=include_workflows,
        manual_workflows=manual_workflows,
        manual_policy=manual_policy,
        shared_only_definition=shared_only_definition,
        workflows_pending=workflows_pending,
        required_cells_pending=required_cells_pending,
        required_rule=required_rule,
        required_cells_provisional=required_cells_provisional,
        models_provisional=models_provisional,
        workflow_groups=workflow_groups,
        workflow_aliases=workflow_aliases,
        checkpoint_source_pending=checkpoint_source_pending,
        repo=repo,
        recipe_cache_dir=recipe_cache_dir,
        recipe_root=recipe_root,
        recipe_commit=recipe_commit,
        cookbook_base_url=cookbook_base_url,
        ci_source=ci_source,
        prs_source=prs_source,
        image_policy=dict(image_policy),
        checkpoint_policy=dict(checkpoint_policy),
        prs_policy=prs_policy,
        tests_policy=tests_policy,
        pending_items=pending_items,
        source_path=source,
    )


def load_config(path: str | Path) -> Day0Config:
    """Load and validate ``config/day0_models.yml``."""
    config_path = Path(path)
    if not config_path.is_file():
        raise Day0ConfigError(f"Day-0 config not found: {config_path}")
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise Day0ConfigError(f"{config_path}: invalid YAML: {exc}") from exc
    if raw is None:
        raise Day0ConfigError(f"{config_path}: config is empty")
    config = parse_config_dict(raw, source=str(config_path))
    return replace(config, source_path=str(config_path))


__all__ = [
    "Day0Config",
    "Day0ConfigError",
    "PENDING_DEFAULT_CURRENT_HANDLING",
    "PENDING_DEFAULT_DESCRIPTIONS",
    "PENDING_DEFAULT_IDS",
    "DEFAULT_PRS_POLICY",
    "DEFAULT_REQUIRED_RULE",
    "DEFAULT_TESTS_POLICY",
    "PENDING_KEYS",
    "REQUIRED_RULES",
    "PENDING_LABELS",
    "load_config",
    "parse_config_dict",
]
