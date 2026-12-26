"""Nightly CI line configuration loading and validation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ALLOWED_KINDS: tuple[str, ...] = ("test", "image_build")

_TOP_LEVEL_FIELDS: tuple[str, ...] = (
    "timezone",
    "grace_minutes",
    "windows",
    "backfill_days",
    "file_level_recent_days",
    "log_max_workers",
    "lines",
)
_LINE_FIELDS: tuple[str, ...] = (
    "id",
    "label",
    "vendor",
    "kind",
    "repo",
    "workflow_file",
    "expected_slots",
)
_SLOT_FIELDS: tuple[str, ...] = ("cron", "tz")
_LINE_STRING_FIELDS: tuple[str, ...] = ("id", "label", "vendor", "repo", "workflow_file")


@dataclass(frozen=True)
class SlotConfig:
    cron: str
    tz: str
    grace_minutes: int


@dataclass(frozen=True)
class LineConfig:
    id: str
    label: str
    vendor: str
    kind: str
    repo: str
    workflow_file: str
    expected_slots: tuple[SlotConfig, ...]
    conditional_jobs: tuple[str, ...]
    # Optional per-line attribution for multi-node jobs: they run on a CPU
    # controller, so runner labels cannot identify the NPU nodes; the workflow
    # image/test-case resource mapping is the source of truth (current NPU
    # multi-node workflow passes image_a3). None keeps unknown (never default).
    multi_node_hardware: str | None = None
    enabled: bool = True


@dataclass(frozen=True)
class NightlyConfig:
    timezone: str
    windows: tuple[int, ...]
    backfill_days: int
    file_level_recent_days: int
    log_max_workers: int
    lines: tuple[LineConfig, ...]

    def line(self, line_id: str) -> LineConfig:
        """Return the configured line with ``line_id``."""
        for line in self.lines:
            if line.id == line_id:
                return line
        raise KeyError(f"unknown nightly line: {line_id!r}")


def load_config(path: Path) -> NightlyConfig:
    """Load and validate a Nightly CI YAML configuration file."""
    path = Path(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    root = _require_mapping(raw, f"{path}: top-level YAML")

    missing = _missing_fields(root, _TOP_LEVEL_FIELDS)
    if missing:
        raise ValueError(f"{path}: missing required top-level field(s): {', '.join(missing)}")

    where = str(path)
    timezone = _require_string(root["timezone"], "timezone", where)
    default_grace = _require_positive_int(root["grace_minutes"], "grace_minutes", where)
    windows = _parse_windows(root["windows"], where)
    backfill_days = _require_positive_int(root["backfill_days"], "backfill_days", where)
    file_level_recent_days = _require_positive_int(
        root["file_level_recent_days"], "file_level_recent_days", where
    )
    log_max_workers = _require_positive_int(
        root["log_max_workers"], "log_max_workers", where
    )

    lines_raw = root["lines"]
    if not isinstance(lines_raw, (list, tuple)) or not lines_raw:
        raise ValueError(f"{where}: 'lines' must be a non-empty list")

    lines: list[LineConfig] = []
    seen_ids: set[str] = set()
    for index, line_raw in enumerate(lines_raw):
        line = _parse_line(line_raw, default_grace, index)
        if line.id in seen_ids:
            raise ValueError(f"{where}: duplicate line id {line.id!r}")
        seen_ids.add(line.id)
        lines.append(line)

    return NightlyConfig(
        timezone=timezone,
        windows=windows,
        backfill_days=backfill_days,
        file_level_recent_days=file_level_recent_days,
        log_max_workers=log_max_workers,
        lines=tuple(lines),
    )


def _missing_fields(mapping: dict[str, Any], fields: tuple[str, ...]) -> list[str]:
    return [field for field in fields if field not in mapping]


def _require_mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{where} must be a mapping")
    return value


def _require_string(value: Any, field: str, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}: {field!r} must be a non-empty string")
    return value


def _require_positive_int(value: Any, field: str, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{where}: {field!r} must be a positive integer")
    return value


def _parse_windows(value: Any, where: str) -> tuple[int, ...]:
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(f"{where}: 'windows' must be a non-empty list of positive integers")
    return tuple(_require_positive_int(item, "windows", where) for item in value)


def _parse_slots(
    value: Any,
    default_grace: int,
    line_id: str,
) -> tuple[SlotConfig, ...]:
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(f"line {line_id!r}: 'expected_slots' must be a non-empty list")

    slots: list[SlotConfig] = []
    for index, slot_raw in enumerate(value):
        where = f"line {line_id!r} expected_slots[{index}]"
        slot = _require_mapping(slot_raw, where)
        missing = _missing_fields(slot, _SLOT_FIELDS)
        if missing:
            raise ValueError(f"{where}: missing required field(s): {', '.join(missing)}")
        cron = _require_string(slot["cron"], "cron", where)
        tz = _require_string(slot["tz"], "tz", where)
        grace = _require_positive_int(
            slot.get("grace_minutes", default_grace), "grace_minutes", where
        )
        slots.append(SlotConfig(cron=cron, tz=tz, grace_minutes=grace))
    return tuple(slots)


def _parse_line(raw: Any, default_grace: int, index: int) -> LineConfig:
    where = f"lines[{index}]"
    line = _require_mapping(raw, where)

    missing = _missing_fields(line, _LINE_FIELDS)
    if missing:
        raise ValueError(f"{where}: missing required field(s): {', '.join(missing)}")

    for field in _LINE_STRING_FIELDS:
        _require_string(line[field], field, where)

    line_id = line["id"]
    where = f"line {line_id!r}"
    kind = line["kind"]
    if not isinstance(kind, str) or kind not in ALLOWED_KINDS:
        raise ValueError(
            f"{where}: unsupported kind {kind!r}; expected one of {', '.join(ALLOWED_KINDS)}"
        )

    expected_slots = _parse_slots(line["expected_slots"], default_grace, line_id)

    conditional_raw = line.get("conditional_jobs", ())
    if not isinstance(conditional_raw, (list, tuple)) or not all(
        isinstance(item, str) for item in conditional_raw
    ):
        raise ValueError(f"{where}: 'conditional_jobs' must be a list of strings")

    enabled = line.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ValueError(f"{where}: 'enabled' must be a boolean")

    multi_node_raw = line.get("multi_node_hardware")
    multi_node_hardware: str | None = None
    if multi_node_raw is not None:
        if not isinstance(multi_node_raw, str) or multi_node_raw.strip().lower() not in {
            "a2",
            "a3",
            "a5",
            "950",
        }:
            raise ValueError(
                f"{where}: 'multi_node_hardware' must be one of a2/a3/a5/950 or null"
            )
        multi_node_hardware = multi_node_raw.strip().lower()

    return LineConfig(
        id=line_id,
        label=line["label"],
        vendor=line["vendor"],
        kind=kind,
        repo=line["repo"],
        workflow_file=line["workflow_file"],
        expected_slots=expected_slots,
        conditional_jobs=tuple(conditional_raw),
        multi_node_hardware=multi_node_hardware,
        enabled=enabled,
    )
