"""Docker Images configuration loading and validation.

``config/docker_images.yml`` fixes the Phase A scope:

* availability columns are the two final multi-arch manifests the nightly
  workflow builds (A3 + 950, CANN 9.2.0; tags ``main-cann9.2.0-a3`` and
  ``main-cann9.2.0-950``); the four platform tags are secondary detail;
* nightly is ``release-docker-npu-nightly.yml`` (daily 14:00 UTC = 22:00
  Asia/Shanghai) publishing to ``lmsysorg/sglang-npu-nightly``; nightly tags
  are mutable, so past days are inferred from workflow runs/jobs plus current
  tags and snapshots;
* release is ``release-docker-npu.yml`` publishing to ``lmsysorg/sglang-npu``
  (v1.0.1 onward; older tags built to ``lmsysorg/sglang``);
* CANN versions come from official public Ascend pages with a local cache;
  stable releases drive newest / CI lag / not-in-CI while alpha/beta/RC are
  listed separately and excluded from those conclusions;
* business-required image sets are pending; the collector never computes
  "missing required" judgements.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ALLOWED_RULE_STATUSES: tuple[str, ...] = ("pending",)
DEFAULT_RELEASE_WORKFLOW_REF = "main"
_RULE_IDS = ("required_images", "required_release_images")
_WORKFLOW_FILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.ya?ml$")
_CLOCK_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_URL_RE = re.compile(r"^https://[^\s]+$")


@dataclass(frozen=True)
class GithubConfig:
    repo: str
    nightly_workflow: str
    release_workflow: str


@dataclass(frozen=True)
class DockerHubConfig:
    nightly_repo: str
    release_repo: str
    page_size: int = 100


@dataclass(frozen=True)
class NightlyManifest:
    """One primary availability column (a final multi-arch manifest)."""

    key: str
    label: str
    device: str
    cann: str
    tag: str


@dataclass(frozen=True)
class NightlyConfig:
    schedule_utc: str
    kernel_tag: str
    cann_version: str
    devices: tuple[str, ...]
    platforms: tuple[str, ...]
    tag_prefix: str
    manifests: tuple[NightlyManifest, ...]


@dataclass(frozen=True)
class ReleaseConfig:
    cann_version: str
    devices: tuple[str, ...]
    platforms: tuple[str, ...]
    workflow_ref: str = DEFAULT_RELEASE_WORKFLOW_REF


@dataclass(frozen=True)
class CannSources:
    bulletins_md: str
    bulletins_html: str
    download_md: str
    download_html: str
    release_notes: str
    compatibility: str


@dataclass(frozen=True)
class CannConfig:
    history_days: int
    cache_ttl_hours: float
    sources: CannSources


@dataclass(frozen=True)
class RuleConfig:
    status: str
    reason: str


@dataclass(frozen=True)
class DockerImagesConfig:
    version: int
    timezone: str
    history_days: int
    releases_limit: int
    recent_runs: int
    github: GithubConfig
    dockerhub: DockerHubConfig
    nightly: NightlyConfig
    release: ReleaseConfig
    cann: CannConfig
    rules: dict[str, RuleConfig] = field(default_factory=dict)

    def manifest(self, key: str) -> NightlyManifest:
        for manifest in self.nightly.manifests:
            if manifest.key == key:
                return manifest
        raise KeyError(key)


def load_config(path: str | Path) -> DockerImagesConfig:
    """Load and validate ``config/docker_images.yml``."""
    config_path = Path(path)
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    try:
        return parse_config(raw, where=str(config_path))
    except ValueError as exc:
        raise ValueError(f"{config_path}: {exc}") from exc


def parse_config(raw: Any, *, where: str = "docker_images config") -> DockerImagesConfig:
    """Validate an in-memory mapping and return :class:`DockerImagesConfig`."""
    root = _mapping(raw, f"{where}: top-level YAML")
    _fields(
        root,
        (
            "version",
            "timezone",
            "history_days",
            "releases_limit",
            "recent_runs",
            "github",
            "dockerhub",
            "nightly",
            "release",
            "cann",
            "rules",
        ),
        "top-level",
    )
    version = _int(root["version"], "version", where)
    if version != 1:
        raise ValueError(f"unsupported config version {version}; expected 1")
    return DockerImagesConfig(
        version=version,
        timezone=_str(root["timezone"], "timezone", where),
        history_days=_positive_int(root["history_days"], "history_days", where),
        releases_limit=_positive_int(root["releases_limit"], "releases_limit", where),
        recent_runs=_positive_int(root["recent_runs"], "recent_runs", where),
        github=_parse_github(root["github"], where),
        dockerhub=_parse_dockerhub(root["dockerhub"], where),
        nightly=_parse_nightly(root["nightly"], where),
        release=_parse_release(root["release"], where),
        cann=_parse_cann(root["cann"], where),
        rules=_parse_rules(root["rules"], where),
    )


def _parse_github(raw: Any, where: str) -> GithubConfig:
    data = _mapping(raw, f"{where}: github")
    _fields(data, ("repo", "nightly_workflow", "release_workflow"), "github")
    repo = _str(data["repo"], "github.repo", where)
    if repo.count("/") != 1 or any(not part for part in repo.split("/")):
        raise ValueError(f"github.repo must be 'owner/name'; got {repo!r}")
    nightly = _str(data["nightly_workflow"], "github.nightly_workflow", where)
    release = _str(data["release_workflow"], "github.release_workflow", where)
    for label, value in (("nightly_workflow", nightly), ("release_workflow", release)):
        if not _WORKFLOW_FILE_RE.fullmatch(value):
            raise ValueError(f"github.{label} must be a workflow YAML filename; got {value!r}")
    if nightly == release:
        raise ValueError("github nightly_workflow and release_workflow must differ")
    return GithubConfig(repo=repo, nightly_workflow=nightly, release_workflow=release)


def _parse_dockerhub(raw: Any, where: str) -> DockerHubConfig:
    data = _mapping(raw, f"{where}: dockerhub")
    _fields(data, ("nightly_repo", "release_repo", "page_size"), "dockerhub")
    nightly = _str(data["nightly_repo"], "dockerhub.nightly_repo", where)
    release = _str(data["release_repo"], "dockerhub.release_repo", where)
    for label, value in (("nightly_repo", nightly), ("release_repo", release)):
        if value.count("/") != 1 or any(not part for part in value.split("/")):
            raise ValueError(f"dockerhub.{label} must be 'owner/name'; got {value!r}")
    if nightly == release:
        raise ValueError("dockerhub nightly_repo and release_repo must differ")
    page_size = _positive_int(data["page_size"], "dockerhub.page_size", where)
    if page_size > 100:
        raise ValueError(f"dockerhub.page_size must be <= 100; got {page_size}")
    return DockerHubConfig(nightly_repo=nightly, release_repo=release, page_size=page_size)


def _parse_nightly(raw: Any, where: str) -> NightlyConfig:
    data = _mapping(raw, f"{where}: nightly")
    _fields(
        data,
        ("schedule_utc", "kernel_tag", "cann_version", "devices", "platforms", "tag_prefix", "manifests"),
        "nightly",
    )
    schedule_utc = _str(data["schedule_utc"], "nightly.schedule_utc", where)
    if not _CLOCK_RE.fullmatch(schedule_utc):
        raise ValueError(f"nightly.schedule_utc must be HH:MM (UTC); got {schedule_utc!r}")
    cann_version = _str(data["cann_version"], "nightly.cann_version", where)
    devices = _string_list(data["devices"], "nightly.devices", where)
    platforms = _string_list(data["platforms"], "nightly.platforms", where)
    tag_prefix = _str(data["tag_prefix"], "nightly.tag_prefix", where)
    if not isinstance(data["manifests"], (list, tuple)) or not data["manifests"]:
        raise ValueError("nightly.manifests must be a non-empty list")
    manifests: list[NightlyManifest] = []
    seen: set[str] = set()
    for index, entry in enumerate(data["manifests"]):
        label = f"nightly.manifests[{index}]"
        manifest = _mapping(entry, f"{where}: {label}")
        _fields(manifest, ("key", "label", "device", "cann", "tag"), label)
        key = _str(manifest["key"], f"{label}.key", where)
        if key in seen:
            raise ValueError(f"duplicate nightly manifest key {key!r}")
        seen.add(key)
        device = _str(manifest["device"], f"{label}.device", where)
        if device not in devices:
            raise ValueError(f"{label}.device {device!r} is not in nightly.devices")
        cann = _str(manifest["cann"], f"{label}.cann", where)
        if cann != cann_version:
            raise ValueError(
                f"{label}.cann {cann!r} must equal nightly.cann_version {cann_version!r}"
            )
        tag = _str(manifest["tag"], f"{label}.tag", where)
        expected_tag = f"{tag_prefix}-cann{cann}-{device}"
        if tag != expected_tag:
            raise ValueError(
                f"{label}.tag must be {expected_tag!r} for this workflow matrix; got {tag!r}"
            )
        manifests.append(
            NightlyManifest(
                key=key,
                label=_str(manifest["label"], f"{label}.label", where),
                device=device,
                cann=cann,
                tag=tag,
            )
        )
    manifest_devices = [manifest.device for manifest in manifests]
    if len(set(manifest_devices)) != len(manifest_devices):
        raise ValueError("nightly.manifests must use distinct devices")
    missing = [device for device in devices if device not in manifest_devices]
    if missing:
        raise ValueError(f"nightly.manifests is missing device column(s): {missing}")
    return NightlyConfig(
        schedule_utc=schedule_utc,
        kernel_tag=_str(data["kernel_tag"], "nightly.kernel_tag", where),
        cann_version=cann_version,
        devices=tuple(devices),
        platforms=tuple(platforms),
        tag_prefix=tag_prefix,
        manifests=tuple(manifests),
    )


def _parse_release(raw: Any, where: str) -> ReleaseConfig:
    data = _mapping(raw, f"{where}: release")
    _fields(data, ("cann_version", "devices", "platforms", "workflow_ref"), "release")
    return ReleaseConfig(
        cann_version=_str(data["cann_version"], "release.cann_version", where),
        devices=tuple(_string_list(data["devices"], "release.devices", where)),
        platforms=tuple(_string_list(data["platforms"], "release.platforms", where)),
        workflow_ref=_str(
            data.get("workflow_ref", DEFAULT_RELEASE_WORKFLOW_REF),
            "release.workflow_ref",
            where,
        ),
    )


def _parse_cann(raw: Any, where: str) -> CannConfig:
    data = _mapping(raw, f"{where}: cann")
    _fields(data, ("history_days", "cache_ttl_hours", "sources"), "cann")
    history_days = _positive_int(data["history_days"], "cann.history_days", where)
    ttl = data["cache_ttl_hours"]
    if isinstance(ttl, bool) or not isinstance(ttl, (int, float)) or ttl <= 0:
        raise ValueError(f"cann.cache_ttl_hours must be a positive number; got {ttl!r}")
    source_names = (
        "bulletins_md",
        "bulletins_html",
        "download_md",
        "download_html",
        "release_notes",
        "compatibility",
    )
    sources_raw = _mapping(data["sources"], f"{where}: cann.sources")
    _fields(sources_raw, source_names, "cann.sources")
    sources: dict[str, str] = {}
    for name in source_names:
        value = _str(sources_raw[name], f"cann.sources.{name}", where)
        if not _URL_RE.fullmatch(value):
            raise ValueError(f"cann.sources.{name} must be an https URL; got {value!r}")
        sources[name] = value
    return CannConfig(
        history_days=history_days,
        cache_ttl_hours=float(ttl),
        sources=CannSources(**sources),
    )


def _parse_rules(raw: Any, where: str) -> dict[str, RuleConfig]:
    data = _mapping(raw, f"{where}: rules")
    _fields(data, _RULE_IDS, "rules")
    rules: dict[str, RuleConfig] = {}
    for rule_id in _RULE_IDS:
        entry = _mapping(data[rule_id], f"{where}: rules.{rule_id}")
        _fields(entry, ("status", "reason"), f"rules.{rule_id}")
        status = _str(entry["status"], f"rules.{rule_id}.status", where)
        if status not in ALLOWED_RULE_STATUSES:
            raise ValueError(
                f"rules.{rule_id}.status must be 'pending' in Phase A; got {status!r}"
            )
        rules[rule_id] = RuleConfig(
            status=status,
            reason=_str(entry["reason"], f"rules.{rule_id}.reason", where),
        )
    return rules


def _mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{where} must be a mapping; got {type(value).__name__}")
    return dict(value)


def _fields(data: Mapping[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [name for name in fields if name not in data]
    if missing:
        raise ValueError(f"{label}: missing required field(s): {', '.join(missing)}")


def _str(value: Any, name: str, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}: {name} must be a non-empty string; got {value!r}")
    return value.strip()


def _int(value: Any, name: str, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{where}: {name} must be an integer; got {value!r}")
    return value


def _positive_int(value: Any, name: str, where: str) -> int:
    number = _int(value, name, where)
    if number <= 0:
        raise ValueError(f"{where}: {name} must be a positive integer; got {value!r}")
    return number


def _string_list(value: Any, name: str, where: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(f"{where}: {name} must be a non-empty list of strings")
    items: list[str] = []
    for index, entry in enumerate(value):
        if not isinstance(entry, str) or not entry.strip():
            raise ValueError(
                f"{where}: {name}[{index}] must be a non-empty string; got {entry!r}"
            )
        items.append(entry.strip())
    if len(set(items)) != len(items):
        raise ValueError(f"{where}: {name} must not contain duplicates")
    return tuple(items)
