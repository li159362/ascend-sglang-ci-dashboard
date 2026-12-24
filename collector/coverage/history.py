"""Git-history backfill for Coverage Trends and Recently Added Tests (NQ-17 D).

The sglang clone is a shallow (since 2026-09-01) ``blob:none`` partial clone, so
daily snapshots are reconstructed from real git history:

1. ``git log --raw`` lists every commit touching ``test/registered`` or
   ``python/sglang/multimodal_gen/test`` since the window start, with the old and
   new blob ids for each changed file.
2. Starting from the parsed HEAD state, walk commits backwards. Each commit is
   undone by restoring the old blob (registered tests) or the old path set
   (multimodal_gen, whose registrations are synthesized from paths).
3. At the end of each local day (``timezone``) the current state is summarised
   with the same rules as the overview (enabled files, file-path matching,
   exclusion/tier readiness), giving one real snapshot per day.
4. Registration-affecting changes in the recent window become the
   ``recently-added.json`` feed (added/removed/registration-modified files with
   author, PR, date and enabled-file impact).

Historical blobs are backfilled from the configured remote in batches when
``history.fetch_missing_blobs`` is true, and parsed registrations are cached by
blob id under ``history.cache_dir`` so later runs only parse new blobs. Nothing
is synthesized: a missing blob/unparseable file/limited shallow history is
reported as a warning and reflected in ``coverage.complete`` /
``covered_from``, never filled with a fake value.

The day granularity matches the page's "Coverage Trends (Last 30 Days)" and
"detail by day": a snapshot is the state at the latest commit of that
Asia/Shanghai day, carried forward on days without test changes.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path, PurePosixPath
from typing import Any
from zoneinfo import ZoneInfo

from collector.common.timeutil import UTC
from collector.coverage.config import CoverageConfig
from collector.coverage.export import iso_utc, write_json
from collector.coverage.parser import (
    BACKEND_DISPLAY_ORDER,
    CurrentState,
    Registration,
    RegistrationParser,
)
from collector.coverage.rules import summarize_trend_point
from collector.coverage.source import (
    CoverageSourceError,
    SourceRepo,
    run_git,
)

SCHEMA_VERSION = "0.1"
COLLECTED_BY = "collector-cli"
_HEADER_MARKER = "\x01"
_FIELD_SEP = "\x1f"
_RAW_RE = re.compile(
    r"^:(\d+) (\d+) ([0-9a-f]+) ([0-9a-f]+) ([A-Z]\d*)\t(.+)$"
)
_PR_RE = re.compile(r"\(#(\d+)\)\s*$")
_ZERO_SHA = "0" * 40


class HistoryError(RuntimeError):
    """Fatal history-walk failure (turned into a degraded warning by caller)."""


@dataclass(frozen=True)
class CommitEntry:
    status: str
    path: str
    old_sha: str
    new_sha: str


@dataclass(frozen=True)
class CommitInfo:
    sha: str
    committed_at: datetime
    author: str
    subject: str
    parents: tuple[str, ...]
    entries: tuple[CommitEntry, ...]


@dataclass
class HistoryResult:
    """What the history walk produced for the service/exporter."""

    trends: dict[int, dict[str, Any] | None]
    recently_added: dict[str, Any] | None
    meta: dict[str, Any]
    warnings: list[dict[str, Any]] = field(default_factory=list)
    degraded: bool = False


# --------------------------------------------------------------------------- #
# git log parsing
# --------------------------------------------------------------------------- #


def _parse_commit_log(output: str) -> list[CommitInfo]:
    """Parse ``git log`` output produced by :func:`_log_arguments`."""
    commits: list[CommitInfo] = []
    current: dict[str, Any] | None = None
    entries: list[CommitEntry] = []
    for line in output.splitlines():
        if not line:
            continue
        if line.startswith(_HEADER_MARKER):
            if current is not None:
                commits.append(_build_commit(current, entries))
            parts = line[1:].split(_FIELD_SEP)
            if len(parts) != 5:
                raise HistoryError(f"unexpected commit header line: {line[:120]!r}")
            sha, committed, author, subject, parents = parts
            try:
                committed_at = datetime.fromisoformat(committed)
            except ValueError as exc:
                raise HistoryError(
                    f"unparseable commit date {committed!r} for {sha}"
                ) from exc
            if committed_at.tzinfo is None:
                committed_at = committed_at.replace(tzinfo=UTC)
            current = {
                "sha": sha,
                "committed_at": committed_at.astimezone(UTC),
                "author": author,
                "subject": subject,
                "parents": tuple(parents.split()) if parents.strip() else (),
            }
            entries = []
            continue
        if line.startswith(":"):
            match = _RAW_RE.match(line)
            if match is None or current is None:
                raise HistoryError(f"unexpected raw diff line: {line[:160]!r}")
            _old_mode, _new_mode, old_sha, new_sha, status, path = match.groups()
            entries.append(
                CommitEntry(
                    status=status,
                    path=path,
                    old_sha=old_sha,
                    new_sha=new_sha,
                )
            )
            continue
        # `git log` may print e.g. "warning:" lines on stdout? Treat as error so
        # a parser drift never silently drops history.
        raise HistoryError(f"unexpected git log line: {line[:160]!r}")
    if current is not None:
        commits.append(_build_commit(current, entries))
    return commits


def _build_commit(header: Mapping[str, Any], entries: Sequence[CommitEntry]) -> CommitInfo:
    return CommitInfo(
        sha=str(header["sha"]),
        committed_at=header["committed_at"],
        author=str(header["author"]),
        subject=str(header["subject"]),
        parents=tuple(header["parents"]),
        entries=tuple(entries),
    )


def _log_arguments(
    source: SourceRepo,
    *,
    since: datetime,
    registered_dir: str,
    mm_gen_dir: str,
) -> list[str]:
    """Arguments for ``git log`` that yield parseable commit+raw output.

    ``--no-renames`` keeps every event as an A/M/D on one path, matching the
    old-blob undo model (a rename would otherwise hide the old path from the
    raw diff). ``-c core.quotepath=false`` avoids quoted non-ASCII paths.
    """
    style = (
        f"{_HEADER_MARKER}%H{_FIELD_SEP}%cI{_FIELD_SEP}%an{_FIELD_SEP}%s"
        f"{_FIELD_SEP}%P"
    )
    return [
        "-c",
        "core.quotepath=false",
        "log",
        f"--since={since.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        f"--format={style}",
        "--raw",
        "--no-abbrev",
        "--no-renames",
        "--",
        registered_dir,
        mm_gen_dir,
    ]


# --------------------------------------------------------------------------- #
# Path classification
# --------------------------------------------------------------------------- #


def _is_registered_path(path: str, registered_dir: str) -> bool:
    prefix = registered_dir.rstrip("/") + "/"
    return path.startswith(prefix) and path.endswith(".py")


def _is_mm_gen_path(path: str, mm_gen_dir: str) -> bool:
    prefix = mm_gen_dir.rstrip("/") + "/"
    if not path.startswith(prefix) or not path.endswith(".py"):
        return False
    return PurePosixPath(path).name.startswith("test_")


def _local_date(moment: datetime, tz: ZoneInfo) -> date:
    return moment.astimezone(tz).date()


def _window_start(end_date: date, days: int) -> date:
    """Start of a ``days``-day window ending at ``end_date`` (AMD parity).

    The window includes the end date plus ``days`` prior days, so a 30-day
    trend has 31 points (matching the AMD dashboard's ``days=30`` series) and
    the 90-day window for 2026-12-24 starts on 2026-09-25.
    """
    return end_date - timedelta(days=days)


# --------------------------------------------------------------------------- #
# Blob cache + backfill
# --------------------------------------------------------------------------- #


def _cache_path(config: CoverageConfig) -> Path:
    safe_version = re.sub(r"[^A-Za-z0-9._-]", "_", config.parser_version)
    return config.history.cache_dir / f"blob-cache-v{safe_version}.json"


def _load_blob_cache(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    blobs = raw.get("blobs")
    if not isinstance(blobs, dict):
        return {}
    return {
        str(sha): entry
        for sha, entry in blobs.items()
        if isinstance(entry, dict) and isinstance(entry.get("registrations"), list)
    }


def _save_blob_cache(path: Path, parser_version: str, cache: Mapping[str, Any]) -> None:
    write_json(
        path,
        {
            "parser_version": parser_version,
            "blobs": dict(cache),
        },
    )


def _local_blob_presence(root: Path, shas: Sequence[str]) -> set[str]:
    """Return which ``shas`` exist locally, without triggering lazy fetches."""
    if not shas:
        return set()
    try:
        output = run_git(
            root,
            [
                "-c",
                "remote.origin.promisor=false",
                "cat-file",
                "--batch-check",
            ],
            stdin_text="\n".join(shas) + "\n",
            timeout=120,
            check=False,
            env={"GIT_NO_LAZY_FETCH": "1"},
        )
    except CoverageSourceError:
        return set()
    present: set[str] = set()
    for line in output.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "blob":
            present.add(parts[0])
    return present


def _fetch_blobs(
    source: SourceRepo,
    shas: Sequence[str],
    *,
    batch_size: int,
    timeout: int,
) -> tuple[set[str], list[str]]:
    """Fetch missing blob objects in batches; returns ``(ok_shas, errors)``."""
    ok: set[str] = set()
    errors: list[str] = []
    chunks = [list(shas[i : i + batch_size]) for i in range(0, len(shas), batch_size)]
    for index, chunk in enumerate(chunks, start=1):
        for attempt in (1, 2):
            try:
                run_git(
                    source.root,
                    ["fetch", "--no-tags", "--quiet", source.remote, *chunk],
                    timeout=timeout,
                )
                ok.update(chunk)
                break
            except CoverageSourceError as exc:
                if attempt == 2:
                    errors.append(f"chunk {index}/{len(chunks)}: {exc}")
    return ok, errors


def _read_blobs(root: Path, shas: Sequence[str]) -> dict[str, bytes | None]:
    """Read raw blob contents with one ``git cat-file --batch`` per chunk."""
    result: dict[str, bytes | None] = {}
    if not shas:
        return result
    chunk_size = 500
    for start in range(0, len(shas), chunk_size):
        chunk = list(shas[start : start + chunk_size])
        try:
            completed = subprocess.run(
                [
                    "git",
                    "-C",
                    str(root),
                    "-c",
                    "remote.origin.promisor=false",
                    "cat-file",
                    "--batch",
                ],
                input=("\n".join(chunk) + "\n").encode("utf-8"),
                capture_output=True,
                timeout=180,
                check=False,
                env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HistoryError(f"git cat-file --batch failed: {exc}") from exc
        if completed.returncode != 0:
            stderr = completed.stderr.decode("utf-8", errors="replace").strip()
            raise HistoryError(
                f"git cat-file --batch failed (exit {completed.returncode}): {stderr[:300]}"
            )
        _parse_batch_output(completed.stdout, result)
    return result


def _parse_batch_output(data: bytes, result: dict[str, bytes | None]) -> None:
    """Parse ``git cat-file --batch`` output into ``{sha: content|None}``."""
    position = 0
    length = len(data)
    while position < length:
        newline = data.find(b"\n", position)
        if newline < 0:
            raise HistoryError("truncated git cat-file --batch header")
        header = data[position:newline].decode("utf-8", errors="replace")
        position = newline + 1
        parts = header.split()
        if len(parts) < 2:
            raise HistoryError(f"unexpected git cat-file header: {header[:120]!r}")
        sha = parts[0]
        if parts[1] == "missing":
            result[sha] = None
            continue
        if len(parts) < 3 or parts[1] != "blob":
            raise HistoryError(f"unexpected git cat-file object type: {header[:120]!r}")
        try:
            size = int(parts[2])
        except ValueError as exc:
            raise HistoryError(f"bad git cat-file size: {header[:120]!r}") from exc
        content = data[position : position + size]
        if len(content) != size:
            raise HistoryError("truncated git cat-file blob content")
        result[sha] = content
        position += size
        if position < length and data[position : position + 1] == b"\n":
            position += 1


# --------------------------------------------------------------------------- #
# Main entry point
# --------------------------------------------------------------------------- #


def collect_history(
    source: SourceRepo,
    config: CoverageConfig,
    parser: RegistrationParser,
    current_state: CurrentState,
    now: datetime,
    *,
    history_days: int | None = None,
) -> HistoryResult:
    """Backfill daily Coverage snapshots + recently-added changes from git.

    ``history_days`` overrides the configured trend windows with a single
    window (used by the CLI ``--history-days`` debug flag). The recent-changes
    window is ``min(recently_added_days, max window)``.
    """
    generated_at = iso_utc(now)
    days_list = (
        (history_days,) if history_days is not None else tuple(config.history.days)
    )
    if not config.history.enabled:
        # Empty mapping: the exporter removes any stale trend files and the
        # page shows the pending/empty history state.
        return HistoryResult(
            trends={},
            recently_added=None,
            meta={
                "enabled": False,
                "days": list(days_list),
                "reason": "history.enabled is false in config/coverage.yml",
            },
            warnings=[],
            degraded=False,
        )
    if not days_list:
        return HistoryResult(
            trends={},
            recently_added=None,
            meta={"enabled": False, "days": [], "reason": "no history windows configured"},
            warnings=[],
            degraded=False,
        )
    try:
        return _collect_history_impl(
            source,
            config,
            parser,
            current_state,
            now,
            generated_at=generated_at,
            days_list=tuple(sorted(days_list)),
        )
    except Exception as exc:  # history is auxiliary: degrade, never fail the page
        warning = _warning(
            "HISTORY_FAILED",
            f"Coverage history backfill failed: {exc}",
            source.repo,
            generated_at,
        )
        return HistoryResult(
            trends={days: None for days in days_list},
            recently_added=None,
            meta={
                "enabled": True,
                "days": list(days_list),
                "error": str(exc),
                "trends": {
                    str(days): {"file": config.output.trends_pattern.format(days=days), "available": False}
                    for days in days_list
                },
                "recently_added": {
                    "file": config.output.recently_added,
                    "available": False,
                },
            },
            warnings=[warning],
            degraded=True,
        )


def _collect_history_impl(
    source: SourceRepo,
    config: CoverageConfig,
    parser: RegistrationParser,
    current_state: CurrentState,
    now: datetime,
    *,
    generated_at: str,
    days_list: tuple[int, ...],
) -> HistoryResult:
    tz = ZoneInfo(config.timezone)
    end_date = _local_date(now, tz)
    max_days = max(days_list)
    recent_days = min(config.history.recently_added_days, max_days)
    start_date = _window_start(end_date, max_days)
    recent_start = _window_start(end_date, recent_days)

    # Earliest commit available locally: shallow clones stop at their boundary.
    earliest = _earliest_commit_date(source, tz)
    covered_start = max(start_date, earliest)
    window_dates = [
        start_date + timedelta(days=offset) for offset in range(max_days + 1)
    ]
    available_dates = [day for day in window_dates if day >= covered_start]
    missing_dates = [day.isoformat() for day in window_dates if day < covered_start]
    complete = covered_start <= start_date
    recent_covered_from = max(covered_start, recent_start)

    commit_since = datetime.combine(
        start_date - timedelta(days=1), time.min, tzinfo=tz
    ).astimezone(UTC)
    log_args = _log_arguments(
        source,
        since=commit_since,
        registered_dir=source.registered_dir,
        mm_gen_dir=source.multimodal_gen_dir,
    )
    raw_log = run_git(source.root, log_args, timeout=300)
    commits = _parse_commit_log(raw_log)
    # Keep commits for undo + recent window; drop commits older than the start.
    commits = [
        commit
        for commit in commits
        if _local_date(commit.committed_at, tz) >= start_date
    ]
    commits.sort(key=lambda commit: commit.committed_at, reverse=True)

    # Dates whose commits must be undone to reach the window snapshots, plus any
    # start-date commits needed to describe recent changes.
    min_undo_date = min(covered_start + timedelta(days=1), recent_start)
    registered_dir = source.registered_dir
    mm_gen_dir = source.multimodal_gen_dir

    needed_shas: set[str] = set()
    old_sha_paths: dict[str, str] = {}
    test_file_events = 0
    for commit in commits:
        commit_date = _local_date(commit.committed_at, tz)
        if commit_date > end_date:
            continue
        for entry in commit.entries:
            if _is_registered_path(entry.path, registered_dir):
                test_file_events += 1
                if commit_date >= min_undo_date and entry.old_sha != _ZERO_SHA:
                    needed_shas.add(entry.old_sha)
                    old_sha_paths.setdefault(entry.old_sha, entry.path)
            elif _is_mm_gen_path(entry.path, mm_gen_dir):
                test_file_events += 1

    events: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    inconsistencies: list[str] = []

    # --- load/backfill/parse old blobs --------------------------------------
    cache_path = _cache_path(config)
    cache = _load_blob_cache(cache_path)
    cached_before = len(cache)
    missing_from_cache = sorted(sha for sha in needed_shas if sha not in cache)
    present_before = _local_blob_presence(source.root, missing_from_cache)
    to_fetch = sorted(set(missing_from_cache) - present_before)
    fetched_ok: set[str] = set()
    fetch_errors: list[str] = []
    if to_fetch and config.history.fetch_missing_blobs:
        fetched_ok, fetch_errors = _fetch_blobs(
            source,
            to_fetch,
            batch_size=config.history.fetch_batch_size,
            timeout=config.history.fetch_timeout_seconds,
        )
        if fetch_errors:
            warnings.append(
                _warning(
                    "HISTORY_BLOB_FETCH_FAILED",
                    "Could not backfill some historical test blobs: "
                    + "; ".join(fetch_errors[:3]),
                    source.repo,
                    generated_at,
                )
            )
        if fetched_ok:
            # Confirm what actually landed locally (a chunk may partially fail).
            fetched_ok |= _local_blob_presence(source.root, to_fetch)
    read_shas = sorted((present_before | fetched_ok) - set(cache))
    blobs = _read_blobs(source.root, read_shas)
    blob_parse_errors: list[str] = []
    parsed_now = 0
    for sha in read_shas:
        content = blobs.get(sha)
        if content is None:
            continue
        path = old_sha_paths.get(sha, f"blob:{sha}")
        try:
            text = content.decode("utf-8")
            records = parser.parse_registered_content(path, text)
            cache[sha] = {
                "registrations": [record.compact() for record in records],
                "error": None,
            }
        except Exception as exc:  # isolated: one bad blob must not abort history
            message = f"{type(exc).__name__}: {exc}"
            cache[sha] = {"registrations": [], "error": message}
            blob_parse_errors.append(f"{path}: {message}")
        parsed_now += 1
    if parsed_now or cached_before != len(cache):
        _save_blob_cache(cache_path, config.parser_version, cache)
    if blob_parse_errors:
        warnings.append(
            _warning(
                "HISTORY_BLOB_PARSE_FAILED",
                f"{len(blob_parse_errors)} historical test file(s) could not be parsed; "
                "they are treated as having no registrations: "
                + "; ".join(blob_parse_errors[:3]),
                source.repo,
                generated_at,
            )
        )
    unavailable_shas = sorted(
        sha for sha in needed_shas if sha not in cache
    )
    if unavailable_shas:
        warnings.append(
            _warning(
                "HISTORY_BLOB_UNAVAILABLE",
                f"{len(unavailable_shas)} historical test blob(s) are unavailable "
                "(not in the local clone and could not be fetched/read); their "
                "registrations are treated as unknown for older snapshots",
                source.repo,
                generated_at,
            )
        )

    # --- history walk ---------------------------------------------------------
    state_registered: dict[str, tuple[Registration, ...]] = {
        path: tuple(records) for path, records in current_state.registered.items()
    }
    state_mm_gen: set[str] = set(current_state.mm_gen)

    def regs_for_blob(sha: str, path: str) -> tuple[Registration, ...]:
        entry = cache.get(sha)
        if entry is None:
            return ()
        return tuple(
            Registration.from_compact(path, compact)
            for compact in entry.get("registrations", [])
        )

    def classify_path(path: str) -> str | None:
        if _is_registered_path(path, registered_dir):
            return "registered"
        if _is_mm_gen_path(path, mm_gen_dir):
            return "mm_gen"
        return None

    def undo_commit(commit: CommitInfo) -> None:
        commit_date = _local_date(commit.committed_at, tz)
        record_event = recent_covered_from <= commit_date <= end_date
        for entry in commit.entries:
            kind = classify_path(entry.path)
            if kind is None:
                continue
            if kind == "registered":
                new_regs = state_registered.get(entry.path, ())
                old_regs = (
                    ()
                    if entry.status.startswith("A") or entry.old_sha == _ZERO_SHA
                    else regs_for_blob(entry.old_sha, entry.path)
                )
                if entry.status.startswith("A"):
                    if entry.path in state_registered:
                        del state_registered[entry.path]
                    else:
                        inconsistencies.append(
                            f"{commit.sha}: undo add of missing path {entry.path}"
                        )
                else:
                    if entry.status.startswith("D") and entry.path in state_registered:
                        inconsistencies.append(
                            f"{commit.sha}: undo delete of still-present path {entry.path}"
                        )
                    state_registered[entry.path] = old_regs
                if record_event and old_regs != new_regs:
                    event = _change_event(
                        commit,
                        entry,
                        old_regs,
                        new_regs,
                        kind="registered",
                        status=_status_for_entry(entry, old_regs, new_regs),
                        date=commit_date,
                    )
                    if event is not None:
                        events.append(event)
            else:
                existed_before = not entry.status.startswith("A")
                existed_after = entry.path in state_mm_gen
                old_regs = (
                    tuple(parser.synthesize_mm_gen(entry.path)) if existed_before else ()
                )
                new_regs = (
                    tuple(parser.synthesize_mm_gen(entry.path)) if existed_after else ()
                )
                if entry.status.startswith("A"):
                    state_mm_gen.discard(entry.path)
                elif entry.status.startswith("D"):
                    state_mm_gen.add(entry.path)
                # M/T does not change a path-derived record.
                if record_event and old_regs != new_regs:
                    event = _change_event(
                        commit,
                        entry,
                        old_regs,
                        new_regs,
                        kind="mm_gen",
                        status="added" if entry.status.startswith("A") else "removed",
                        date=commit_date,
                    )
                    if event is not None:
                        events.append(event)

    snapshots: dict[date, dict[str, Any]] = {}
    commit_index = 0
    while commit_index < len(commits):
        commit = commits[commit_index]
        if _local_date(commit.committed_at, tz) > end_date:
            undo_commit(commit)
            commit_index += 1
        else:
            break
    for day in reversed(available_dates):
        snapshot = summarize_trend_point(
            parser.flatten_state(
                CurrentState(
                    registered=state_registered, mm_gen=sorted(state_mm_gen)
                )
            ),
            config,
        )
        snapshot = {"date": day.isoformat(), "date_formatted": day.isoformat(), **snapshot}
        snapshots[day] = snapshot
        if day > covered_start or recent_covered_from <= covered_start:
            while commit_index < len(commits):
                commit = commits[commit_index]
                commit_date = _local_date(commit.committed_at, tz)
                if commit_date != day:
                    break
                undo_commit(commit)
                commit_index += 1

    if inconsistencies:
        warnings.append(
            _warning(
                "HISTORY_WALK_INCONSISTENT",
                f"{len(inconsistencies)} history undo step(s) did not line up: "
                + "; ".join(inconsistencies[:3]),
                source.repo,
                generated_at,
            )
        )
    if not complete:
        warnings.append(
            _warning(
                "HISTORY_INCOMPLETE",
                f"Local clone history starts on {covered_start.isoformat()}; the "
                f"requested {max_days}-day window starts on {start_date.isoformat()}",
                source.repo,
                generated_at,
            )
        )

    degraded = bool(warnings)
    commit_meta = {
        "method": "git-history",
        "granularity": "daily",
        "timezone": config.timezone,
        "window": {
            "start": start_date.isoformat(),
            "end": end_date.isoformat(),
            "timezone": config.timezone,
        },
        "complete": complete,
        "covered_from": covered_start.isoformat(),
        "missing_dates": missing_dates,
        "source_commit": source.commit,
        "parser_version": config.parser_version,
        "commits_in_window": sum(
            1
            for commit in commits
            if start_date <= _local_date(commit.committed_at, tz) <= end_date
        ),
        "test_file_events": test_file_events,
        "blobs": {
            "needed": len(needed_shas),
            "from_cache": len(needed_shas) - len(missing_from_cache),
            "present_before_fetch": len(present_before),
            "fetched": len(fetched_ok),
            "parsed": parsed_now,
            "parse_errors": len(blob_parse_errors),
            "unavailable": len(unavailable_shas),
        },
        "inconsistencies": len(inconsistencies),
    }

    trends: dict[int, dict[str, Any] | None] = {}
    for days in days_list:
        days_start = _window_start(end_date, days)
        points = [
            snapshots[day]
            for day in available_dates
            if day >= days_start
        ]
        points.sort(key=lambda point: point["date"])
        missing = [day.isoformat() for day in window_dates if day < covered_start and day >= days_start]
        window_complete = covered_start <= days_start
        document = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": generated_at,
            "timezone": config.timezone,
            "source": _source_block(source),
            "degraded": degraded,
            "warnings": list(warnings),
            "days": days,
            "window": {
                "start": days_start.isoformat(),
                "end": end_date.isoformat(),
                "timezone": config.timezone,
            },
            "coverage": {
                "complete": window_complete,
                "covered_from": max(covered_start, days_start).isoformat(),
                "missing_dates": missing,
            },
            "source_commit": source.commit,
            "dates": points,
            # AMD-compatible alias: the page reads `dates`; `trends` mirrors it
            # so an AMD-shaped consumer keeps working.
            "trends": points,
            "notes": [
                "Daily snapshots at the last commit of each local day, recomputed "
                "from the sglang clone with the current parser and rules.",
                "Headline coverage_pct is enabled file-path coverage "
                "(npu_comparable_enabled_files / cuda_enabled_files * 100); "
                "npu_registered_* / cuda_registered_* are audit-only.",
                "NPU-Excluded rules are pending, so the denominator is not "
                "reduced in these snapshots; workflow execution is not parsed (v1).",
                "A day with no test-file commits carries the previous day's state "
                "forward; it is not a missing measurement.",
            ],
        }
        trends[days] = document

    recently_added: dict[str, Any] | None = None
    if recent_days > 0:
        events.sort(
            key=lambda event: (
                event["date"],
                event["commit"],
                event["path"],
                event["status"],
            ),
            reverse=True,
        )
        recent_missing = [
            day.isoformat()
            for day in window_dates
            if day < covered_start and day >= recent_start
        ]
        recent_complete = covered_start <= recent_start
        recently_added = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": generated_at,
            "timezone": config.timezone,
            "source": _source_block(source),
            "degraded": degraded,
            "warnings": list(warnings),
            "days": recent_days,
            "window": {
                "start": recent_start.isoformat(),
                "end": end_date.isoformat(),
                "timezone": config.timezone,
            },
            "coverage": {
                "complete": recent_complete,
                "covered_from": recent_covered_from.isoformat(),
                "missing_dates": recent_missing,
            },
            "changes": events,
            "notes": [
                "Registration-affecting test-file changes in the recent window, "
                "grouped by commit/PR on the page.",
                "status: added / removed / modified; modified means the file's "
                "registration set changed (has_new_registration is true when new "
                "registrations were added).",
                "coverage_impact lists non-zero deltas of enabled files and "
                "enabled registrations for NPU and NVIDIA/CUDA.",
                "Rename detection is disabled: a moved file appears as removed + added.",
            ],
        }

    meta = {
        "enabled": True,
        **commit_meta,
        "recently_added": {
            "file": config.output.recently_added,
            "days": recent_days,
            "items": len(events),
            "complete": covered_start <= recent_start,
            "covered_from": recent_covered_from.isoformat(),
        },
        "trends": {
            str(days): {
                "file": config.output.trends_pattern.format(days=days),
                "points": len(trends[days]["dates"]) if trends[days] else 0,
                "complete": bool(trends[days] and trends[days]["coverage"]["complete"]),
                "covered_from": (
                    trends[days]["coverage"]["covered_from"] if trends[days] else None
                ),
            }
            for days in days_list
        },
    }
    return HistoryResult(
        trends=trends,
        recently_added=recently_added,
        meta=meta,
        warnings=warnings,
        degraded=degraded,
    )


# --------------------------------------------------------------------------- #
# Events
# --------------------------------------------------------------------------- #


def _source_block(source: SourceRepo) -> dict[str, Any]:
    return {
        "repo": source.repo,
        "commit": source.commit,
        "collected_by": COLLECTED_BY,
    }


def _status_for_entry(
    entry: CommitEntry,
    old_regs: Sequence[Registration],
    new_regs: Sequence[Registration],
) -> str:
    if entry.status.startswith("A"):
        return "added"
    if entry.status.startswith("D"):
        return "removed"
    return "modified"


def _ordered_backends(regs: Sequence[Registration]) -> list[str]:
    present = {reg.backend for reg in regs}
    ordered = [backend for backend in BACKEND_DISPLAY_ORDER if backend in present]
    return ordered + sorted(present - set(ordered))


def _platform(backends: Sequence[str]) -> str:
    has_npu = "NPU" in backends
    has_cuda = "CUDA" in backends
    if has_npu and has_cuda:
        return "both"
    if has_npu:
        return "npu"
    if has_cuda:
        return "nvidia"
    return "shared"


def _enabled_impact(
    old_regs: Sequence[Registration], new_regs: Sequence[Registration]
) -> dict[str, int]:
    impact: dict[str, int] = {}
    for backend, prefix in (("NPU", "npu"), ("CUDA", "cuda")):
        old_eligible = [reg for reg in old_regs if reg.backend == backend and reg.headline_eligible]
        new_eligible = [reg for reg in new_regs if reg.backend == backend and reg.headline_eligible]
        file_delta = int(bool(new_eligible)) - int(bool(old_eligible))
        reg_delta = len(new_eligible) - len(old_eligible)
        if file_delta:
            impact[f"{prefix}_enabled_files"] = file_delta
        if reg_delta:
            impact[f"{prefix}_enabled_registrations"] = reg_delta
    return impact


def _pr_info(subject: str) -> tuple[int | None, str | None]:
    match = _PR_RE.search(subject)
    if match is None:
        return None, None
    number = int(match.group(1))
    return number, f"https://github.com/sgl-project/sglang/pull/{number}"


def _change_event(
    commit: CommitInfo,
    entry: CommitEntry,
    old_regs: Sequence[Registration],
    new_regs: Sequence[Registration],
    *,
    kind: str,
    status: str,
    date: date,
) -> dict[str, Any] | None:
    """Build one recently-added record; ``None`` when it is not CUDA/NPU work."""
    combined = list(old_regs) + list(new_regs)
    if not any(reg.backend in ("CUDA", "NPU") for reg in combined):
        return None
    primary = list(new_regs) if new_regs else list(old_regs)
    backends = _ordered_backends(primary)
    # A "new registration" is a new (backend, suite) pair, or a registration
    # that became enabled. Disabling a registration is a modified file without
    # a new registration (so the page does not badge it "+registered").
    old_pairs = {(reg.backend, reg.suite) for reg in old_regs}
    new_pairs = {(reg.backend, reg.suite) for reg in new_regs}
    old_enabled = {
        (reg.backend, reg.suite, reg.nightly) for reg in old_regs if reg.headline_eligible
    }
    new_enabled = {
        (reg.backend, reg.suite, reg.nightly) for reg in new_regs if reg.headline_eligible
    }
    has_new = bool(new_pairs - old_pairs) or bool(new_enabled - old_enabled)
    pr, pr_url = _pr_info(commit.subject)
    parent = commit.parents[0] if commit.parents else None
    return {
        "path": entry.path,
        "file": entry.path,
        "status": status,
        "change_type": status,
        "author": commit.author,
        "pr": pr,
        "pr_url": pr_url,
        "date": date.isoformat(),
        "commit": commit.sha,
        "parent_sha": parent,
        "commit_msg": commit.subject,
        "registered_backends": backends,
        "platform": _platform(backends),
        "has_new_registration": has_new,
        "coverage_impact": _enabled_impact(old_regs, new_regs),
        "previous_path": None,
        "kind": kind,
    }


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _warning(code: str, message: str, source: str, at: str) -> dict[str, Any]:
    return {"code": code, "message": message, "source": source, "at": at}


def _earliest_commit_date(source: SourceRepo, tz: ZoneInfo) -> date:
    """Return the local date of the oldest commit available in the clone."""
    output = run_git(source.root, ["rev-list", "--max-parents=0", "HEAD"], timeout=120)
    roots = [line.strip() for line in output.splitlines() if line.strip()]
    if not roots:
        raise HistoryError("git rev-list --max-parents=0 HEAD returned no root commit")
    dates: list[date] = []
    for sha in roots:
        shown = run_git(source.root, ["show", "-s", "--format=%cI", sha], timeout=60).strip()
        try:
            moment = datetime.fromisoformat(shown)
        except ValueError as exc:
            raise HistoryError(f"unparseable root commit date {shown!r} for {sha}") from exc
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        dates.append(_local_date(moment, tz))
    return min(dates)
