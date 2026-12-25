"""NPU PRs configuration loading and validation.

The YAML file (``config/npu_prs.yml``) is business configuration; the confirmed
v1 rules live in ``docs/design/02-data-contracts.md`` §8.2 and
``docs/design/05-decisions.md`` §7:

* one enabled upstream main repository (``sgl-project/sglang``) — other
  repositories are pending P-04 and are rejected here rather than guessed;
* inclusion is ``label:npu`` only: ``mode`` must be ``label``, ``labels`` must
  be non-empty and every title/author inclusion rule must stay empty, because
  ``criteria`` is always ``["label:npu"]``;
* sections stay ``pending`` with no rules: every PR is ``Uncategorized`` and
  ``sections_version`` is ``pending``;
* merged history is 365 days (overridable per collection run), bucketed by
  month; ``recheck_days`` (default 30) is the incremental-collection recheck
  window (optional in YAML, defaults to 30 when omitted);
* upstream background collection is enabled for the same repository;
* ``pending`` notes carry the repository-scope, section and
  ``run-ci-npu-extra`` messages shown on the page and in the JSON.

Only the label inclusion rule is implemented in v1. A config that asks for a
title/author rule or a configured section rule is rejected instead of silently
ignored.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ALLOWED_INCLUSION_MODES: tuple[str, ...] = ("label",)
ALLOWED_BUCKETS: tuple[str, ...] = ("month", "day")
ALLOWED_SECTION_STATUSES: tuple[str, ...] = ("pending",)
ALLOWED_UPSTREAM_METHODS: tuple[str, ...] = ("daily_search",)
DEFAULT_HISTORY_DAYS = 365
DEFAULT_TIMEZONE = "Asia/Shanghai"
DEFAULT_BUCKET = "month"
DEFAULT_RECHECK_DAYS = 30

_TOP_LEVEL_FIELDS: tuple[str, ...] = (
    "version",
    "timezone",
    "history_days",
    "bucket",
    "repos",
    "inclusion",
    "sections",
    "upstream",
)
_INCLUSION_FIELDS: tuple[str, ...] = ("mode", "labels", "title_regex", "authors")
_SECTION_FIELDS: tuple[str, ...] = (
    "status",
    "pending_reason",
    "uncategorized_id",
    "uncategorized_label",
    "rules",
)
_UPSTREAM_FIELDS: tuple[str, ...] = ("enabled", "repo", "method")
_REPO_FIELDS: tuple[str, ...] = ("repo", "label", "enabled")


@dataclass(frozen=True)
class RepoConfig:
    """One tracked repository (v1 supports exactly one enabled repository)."""

    repo: str
    label: str
    enabled: bool = True


@dataclass(frozen=True)
class InclusionConfig:
    """Confirmed inclusion rule: ``label:npu`` only."""

    mode: str
    labels: tuple[str, ...]
    title_regex: tuple[str, ...]
    authors: tuple[str, ...]

    @property
    def criteria(self) -> tuple[str, ...]:
        """Return the audit criteria produced for every included PR."""
        return tuple(f"label:{label}" for label in self.labels)


@dataclass(frozen=True)
class SectionsConfig:
    """Section classification state (pending in v1)."""

    status: str
    pending_reason: str
    uncategorized_id: str
    uncategorized_label: str
    rules: tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class UpstreamConfig:
    """Unfiltered upstream merged-PR background line (NQ-11 A)."""

    enabled: bool
    repo: str
    method: str


@dataclass(frozen=True)
class PendingNote:
    """A business item that is still pending and shown on the page."""

    id: str
    note: str


@dataclass(frozen=True)
class NpuPrsConfig:
    """Validated NPU PRs configuration."""

    version: int
    timezone: str
    history_days: int
    bucket: str
    repos: tuple[RepoConfig, ...]
    inclusion: InclusionConfig
    sections: SectionsConfig
    upstream: UpstreamConfig
    authors: tuple[str, ...]
    pending: tuple[PendingNote, ...]
    recheck_days: int = DEFAULT_RECHECK_DAYS

    @property
    def enabled_repos(self) -> tuple[RepoConfig, ...]:
        """Return enabled repositories in config order."""
        return tuple(repo for repo in self.repos if repo.enabled)

    @property
    def main_repo(self) -> RepoConfig:
        """Return the single enabled repository tracked in v1."""
        enabled = self.enabled_repos
        if len(enabled) != 1:
            raise ValueError(
                "v1 tracks exactly one enabled repository; "
                f"found {[repo.repo for repo in enabled]!r}"
            )
        return enabled[0]


def load_config(path: str | Path) -> NpuPrsConfig:
    """Load and validate ``config/npu_prs.yml``."""
    config_path = Path(path)
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    try:
        return parse_config(raw, where=str(config_path))
    except ValueError as exc:
        raise ValueError(f"{config_path}: {exc}") from exc


def parse_config(raw: Any, *, where: str = "npu_prs config") -> NpuPrsConfig:
    """Validate an in-memory mapping and return :class:`NpuPrsConfig`."""
    root = _require_mapping(raw, f"{where}: top-level YAML")
    missing = [field for field in _TOP_LEVEL_FIELDS if field not in root]
    if missing:
        raise ValueError(f"missing required top-level field(s): {', '.join(missing)}")

    version = _require_positive_int(root["version"], "version", where)
    if version != 1:
        raise ValueError(f"unsupported config version {version}; expected 1")

    timezone = _require_string(root["timezone"], "timezone", where)
    history_days = _require_positive_int(root["history_days"], "history_days", where)
    bucket = _require_string(root["bucket"], "bucket", where)
    if bucket not in ALLOWED_BUCKETS:
        raise ValueError(
            f"bucket must be one of {list(ALLOWED_BUCKETS)}; got {bucket!r}"
        )

    repos = _parse_repos(root["repos"], where)
    inclusion = _parse_inclusion(root["inclusion"], where)
    sections = _parse_sections(root["sections"], where)
    upstream = _parse_upstream(root["upstream"], where, repos)
    authors = _parse_authors(root.get("authors"), where)
    pending = _parse_pending(root.get("pending"), where)
    recheck_days = _parse_recheck_days(root.get("recheck_days"), where)

    return NpuPrsConfig(
        version=version,
        timezone=timezone,
        history_days=history_days,
        bucket=bucket,
        repos=repos,
        inclusion=inclusion,
        sections=sections,
        upstream=upstream,
        authors=authors,
        pending=pending,
        recheck_days=recheck_days,
    )


def _parse_repos(raw: Any, where: str) -> tuple[RepoConfig, ...]:
    if not isinstance(raw, (list, tuple)) or not raw:
        raise ValueError("'repos' must be a non-empty list")
    repos: list[RepoConfig] = []
    seen: set[str] = set()
    for index, entry in enumerate(raw):
        label = f"repos[{index}]"
        repo = _require_mapping(entry, f"{where}: {label}")
        missing = [field for field in _REPO_FIELDS if field not in repo]
        if missing:
            raise ValueError(f"{label}: missing required field(s): {', '.join(missing)}")
        name = _require_string(repo["repo"], f"{where}: {label}.repo", where)
        if "/" not in name or name.count("/") != 1:
            raise ValueError(f"{label}.repo must be 'owner/name'; got {name!r}")
        if name.lower() in seen:
            raise ValueError(f"duplicate repository {name!r}")
        seen.add(name.lower())
        display = _require_string(repo["label"], f"{where}: {label}.label", where)
        enabled = repo["enabled"]
        if not isinstance(enabled, bool):
            raise ValueError(f"{label}.enabled must be a boolean; got {enabled!r}")
        repos.append(RepoConfig(repo=name, label=display, enabled=enabled))

    enabled = [repo for repo in repos if repo.enabled]
    if len(enabled) != 1:
        raise ValueError(
            "v1 supports exactly one enabled repository (other repositories are "
            f"pending P-04); found {len(enabled)}"
        )
    return tuple(repos)


def _parse_inclusion(raw: Any, where: str) -> InclusionConfig:
    inclusion = _require_mapping(raw, f"{where}: inclusion")
    missing = [field for field in _INCLUSION_FIELDS if field not in inclusion]
    if missing:
        raise ValueError(f"inclusion: missing required field(s): {', '.join(missing)}")
    mode = _require_string(inclusion["mode"], f"{where}: inclusion.mode", where)
    if mode not in ALLOWED_INCLUSION_MODES:
        raise ValueError(
            "inclusion.mode must be 'label' (confirmed NQ-10: label:npu only); "
            f"got {mode!r}"
        )
    labels = _require_string_list(
        inclusion["labels"], f"{where}: inclusion.labels", where
    )
    if not labels:
        raise ValueError("inclusion.labels must contain at least one label")
    title_regex = _require_string_list(
        inclusion["title_regex"], f"{where}: inclusion.title_regex", where
    )
    if title_regex:
        raise ValueError(
            "inclusion.title_regex must be empty: confirmed inclusion is label:npu only"
        )
    authors = _require_string_list(
        inclusion["authors"], f"{where}: inclusion.authors", where
    )
    if authors:
        raise ValueError(
            "inclusion.authors must be empty: confirmed inclusion is label:npu only"
        )
    return InclusionConfig(
        mode=mode,
        labels=tuple(labels),
        title_regex=(),
        authors=(),
    )


def _parse_sections(raw: Any, where: str) -> SectionsConfig:
    sections = _require_mapping(raw, f"{where}: sections")
    missing = [field for field in _SECTION_FIELDS if field not in sections]
    if missing:
        raise ValueError(f"sections: missing required field(s): {', '.join(missing)}")
    status = _require_string(sections["status"], f"{where}: sections.status", where)
    if status not in ALLOWED_SECTION_STATUSES:
        raise ValueError(
            "sections.status must be 'pending' in v1 (NQ-13 rules are pending); "
            f"got {status!r}"
        )
    reason = _require_string(
        sections["pending_reason"], f"{where}: sections.pending_reason", where
    )
    uncategorized_id = _require_string(
        sections["uncategorized_id"], f"{where}: sections.uncategorized_id", where
    )
    uncategorized_label = _require_string(
        sections["uncategorized_label"],
        f"{where}: sections.uncategorized_label",
        where,
    )
    rules = sections["rules"]
    if not isinstance(rules, (list, tuple)):
        raise ValueError("sections.rules must be a list")
    if rules:
        raise ValueError(
            "sections.rules must be empty while sections.status is 'pending'"
        )
    return SectionsConfig(
        status=status,
        pending_reason=reason,
        uncategorized_id=uncategorized_id,
        uncategorized_label=uncategorized_label,
        rules=tuple(rules),
    )


def _parse_upstream(raw: Any, where: str, repos: tuple[RepoConfig, ...]) -> UpstreamConfig:
    upstream = _require_mapping(raw, f"{where}: upstream")
    missing = [field for field in _UPSTREAM_FIELDS if field not in upstream]
    if missing:
        raise ValueError(f"upstream: missing required field(s): {', '.join(missing)}")
    enabled = upstream["enabled"]
    if not isinstance(enabled, bool):
        raise ValueError(f"upstream.enabled must be a boolean; got {enabled!r}")
    repo = _require_string(upstream["repo"], f"{where}: upstream.repo", where)
    repo_names = {entry.repo.lower() for entry in repos}
    if repo.lower() not in repo_names:
        raise ValueError(
            f"upstream.repo {repo!r} must be one of the configured repositories"
        )
    method = _require_string(upstream["method"], f"{where}: upstream.method", where)
    if method not in ALLOWED_UPSTREAM_METHODS:
        raise ValueError(
            f"upstream.method must be one of {list(ALLOWED_UPSTREAM_METHODS)}; "
            f"got {method!r}"
        )
    return UpstreamConfig(enabled=enabled, repo=repo, method=method)


def _parse_authors(raw: Any, where: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    authors = _require_string_list(raw, f"{where}: authors", where)
    if authors:
        raise ValueError(
            "authors must be empty: confirmed v1 inclusion is label:npu only"
        )
    return ()


def _parse_recheck_days(raw: Any, where: str) -> int:
    """Parse the optional incremental recheck window (default 30 local days)."""
    if raw is None:
        return DEFAULT_RECHECK_DAYS
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        raise ValueError(
            f"{where}: recheck_days must be a positive integer; got {raw!r}"
        )
    return raw


def _parse_pending(raw: Any, where: str) -> tuple[PendingNote, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, (list, tuple)):
        raise ValueError("pending must be a list")
    notes: list[PendingNote] = []
    seen: set[str] = set()
    for index, entry in enumerate(raw):
        label = f"pending[{index}]"
        note = _require_mapping(entry, f"{where}: {label}")
        note_id = _require_string(note.get("id"), f"{where}: {label}.id", where)
        text = _require_string(note.get("note"), f"{where}: {label}.note", where)
        if note_id in seen:
            raise ValueError(f"duplicate pending id {note_id!r}")
        seen.add(note_id)
        notes.append(PendingNote(id=note_id, note=text))
    return tuple(notes)


def _require_mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{where} must be a mapping; got {type(value).__name__}")
    return dict(value)


def _require_string(value: Any, name: str, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}: {name} must be a non-empty string; got {value!r}")
    return value.strip()


def _require_positive_int(value: Any, name: str, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{where}: {name} must be a positive integer; got {value!r}")
    return value


def _require_string_list(value: Any, name: str, where: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{where}: {name} must be a list of strings")
    items: list[str] = []
    for index, entry in enumerate(value):
        if not isinstance(entry, str) or not entry.strip():
            raise ValueError(
                f"{where}: {name}[{index}] must be a non-empty string; got {entry!r}"
            )
        items.append(entry.strip())
    return tuple(items)
