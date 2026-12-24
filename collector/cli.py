"""Command-line entry point for the dashboard collector.

Usage::

    python -m collector.cli collect nightly-ci [--site site] [--data data] \
        [--config config/nightly_ci.yml] [--days N] [--now ISO] [--max-workers N] \
        [--max-log-jobs N]

``collect nightly-ci`` resolves a GitHub token (``GITHUB_TOKEN``, ``GH_TOKEN``,
or ``gh auth token``), loads the Nightly CI config, calls
:func:`collector.nightly_ci.service.collect_nightly`, and prints the resulting
:class:`~collector.nightly_ci.service.CollectSummary` as one JSON object on
stdout. Warnings are allowed: a degraded collection still exits ``0`` and the
warnings are included in the printed summary and published status files. A
missing token, invalid config/arguments, or any fatal collection/export error
prints an error to stderr and exits ``1`` without printing a summary.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from collector.common.github import GitHubAuthError, GitHubClient, resolve_token
from collector.common.timeutil import UTC
from collector.nightly_ci.config import load_config
from collector.nightly_ci.service import CollectSummary, collect_nightly

_DEFAULT_SITE = "site"
_DEFAULT_DATA = "data"
_DEFAULT_CONFIG = "config/nightly_ci.yml"


def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser for the collector CLI.

    The command tree is ``collector collect nightly-ci`` with the Nightly CI
    collection flags. Defaults point at the repository layout (``site``,
    ``data``, ``config/nightly_ci.yml``); ``--days``, ``--now``, and
    ``--max-workers`` are optional overrides left as ``None`` when omitted so
    the service applies the config defaults and the current UTC time.
    """
    parser = argparse.ArgumentParser(
        prog="collector",
        description="Collect GitHub Actions data for the CI dashboard.",
        epilog=(
            "Example: python -m collector.cli collect nightly-ci "
            "--site site --data data"
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser(
        "collect", help="Collect and export data for one dashboard page."
    )
    targets = collect.add_subparsers(dest="target", required=True)
    nightly = targets.add_parser(
        "nightly-ci",
        help="Collect and export Nightly CI status and run details.",
    )
    nightly.add_argument(
        "--site",
        default=_DEFAULT_SITE,
        help="static site output directory (default: site)",
    )
    nightly.add_argument(
        "--data",
        default=_DEFAULT_DATA,
        help="data and log-cache directory (default: data)",
    )
    nightly.add_argument(
        "--config",
        default=_DEFAULT_CONFIG,
        help="Nightly CI config YAML (default: config/nightly_ci.yml)",
    )
    nightly.add_argument(
        "--days",
        type=int,
        default=None,
        help="backfill window override in days (default: config backfill_days)",
    )
    nightly.add_argument(
        "--now",
        default=None,
        help=(
            "override collection time as ISO 8601 "
            "(e.g. 2026-12-24T12:00:00Z; default: current UTC)"
        ),
    )
    nightly.add_argument(
        "--max-workers",
        type=int,
        default=None,
        help="log download concurrency override (default: config log_max_workers)",
    )
    nightly.add_argument(
        "--max-log-jobs",
        type=int,
        default=None,
        help=(
            "bounded smoke/debug option: maximum selected job logs per line, "
            "newest runs first (0 disables log fetching; default: all eligible); "
            "lines with skipped logs are reported as degraded with a "
            "LOG_FETCH_CAPPED warning"
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the collector CLI and return the process exit code.

    ``0`` means the collection (and export) succeeded, including when warnings
    made the result degraded. ``1`` means a fatal error; the message is printed
    to stderr and no summary is printed to stdout.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return _run(args)
    except GitHubAuthError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"error: {_error_message(exc)}", file=sys.stderr)
        return 1


def _run(args: argparse.Namespace) -> int:
    if args.command != "collect" or args.target != "nightly-ci":
        raise AssertionError(
            f"unhandled command: {args.command!r} {args.target!r}"
        )

    token = resolve_token()
    now = _parse_now(args.now)
    config = load_config(Path(args.config))
    client = GitHubClient(token)
    summary = collect_nightly(
        client,
        config,
        Path(args.site),
        Path(args.data),
        now,
        backfill_days=args.days,
        max_workers=args.max_workers,
        max_log_jobs=args.max_log_jobs,
    )
    print(json.dumps(_summary_payload(summary), ensure_ascii=False))
    return 0


def _parse_now(value: str | None) -> datetime:
    """Parse ``--now`` as an aware UTC datetime; naive timestamps mean UTC.

    ``None`` returns the current UTC time. ``Z`` and numeric offsets are
    honored; a naive ISO 8601 timestamp is interpreted as UTC rather than
    host-local time, and any unparsable value raises ``ValueError``.
    """
    if value is None:
        return datetime.now(UTC)
    text = value.strip()
    if not text:
        raise ValueError(
            f"--now must be a non-empty ISO 8601 timestamp; got {value!r}"
        )
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(
            f"--now must be an ISO 8601 timestamp; got {value!r}"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _summary_payload(summary: CollectSummary) -> dict[str, Any]:
    """Return the printed JSON shape for ``summary`` (its field names)."""
    return {
        "lines": list(summary.lines),
        "runs": summary.runs,
        "jobs": summary.jobs,
        "logs_fetched": summary.logs_fetched,
        "logs_cached": summary.logs_cached,
        "log_errors": summary.log_errors,
        "warnings": list(summary.warnings),
        "degraded": bool(summary.degraded),
        "windows": list(summary.windows),
    }


def _error_message(exc: Exception) -> str:
    """Format a fatal exception type and message for stderr."""
    message = str(exc).strip()
    if message:
        return f"{type(exc).__name__}: {message}"
    return type(exc).__name__


if __name__ == "__main__":
    raise SystemExit(main())
