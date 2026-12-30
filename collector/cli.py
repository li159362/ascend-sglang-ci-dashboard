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
from collector.coverage import collect_coverage, load_coverage_config
from collector.day0.config import load_config as load_day0_config
from collector.day0.service import collect_day0
from collector.docker_images import collect_docker_images
from collector.docker_images.config import load_config as load_docker_images_config
from collector.nightly_ci.config import load_config
from collector.nightly_ci.service import CollectSummary, collect_nightly
from collector.npu_prs import collect_npu_prs, load_config as load_npu_prs_config

_DEFAULT_SITE = "site"
_DEFAULT_DATA = "data"
_DEFAULT_CONFIG = "config/nightly_ci.yml"
_DEFAULT_COVERAGE_CONFIG = "config/coverage.yml"
_DEFAULT_DAY0_CONFIG = "config/day0_models.yml"
_DEFAULT_DOCKER_IMAGES_CONFIG = "config/docker_images.yml"
_DEFAULT_NPU_PRS_CONFIG = "config/npu_prs.yml"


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

    def add_common(target: argparse.ArgumentParser) -> None:
        target.add_argument("--site", default=_DEFAULT_SITE, help="static site output directory (default: site)")
        target.add_argument("--data", default=_DEFAULT_DATA, help="data/cache directory (default: data)")
        target.add_argument(
            "--now",
            default=None,
            help=(
                "override collection time as ISO 8601 "
                "(e.g. 2026-12-24T12:00:00Z; default: current UTC)"
            ),
        )

    coverage = targets.add_parser(
        "coverage",
        help="Collect Coverage page data from the cached sglang clone.",
    )
    add_common(coverage)
    coverage.add_argument(
        "--config",
        default=_DEFAULT_COVERAGE_CONFIG,
        help="Coverage config YAML (default: config/coverage.yml)",
    )
    coverage.add_argument(
        "--history-days",
        type=int,
        default=None,
        help="history backfill window override in days (default: config history window)",
    )

    day0 = targets.add_parser(
        "day0",
        help="Collect Day-0 recipe readiness/pending status.",
    )
    add_common(day0)
    day0.add_argument(
        "--config",
        default=_DEFAULT_DAY0_CONFIG,
        help="Day-0 config YAML (default: config/day0_models.yml)",
    )

    docker_images = targets.add_parser(
        "docker-images",
        help="Collect Docker Images data (nightly grid, release images, CANN).",
    )
    add_common(docker_images)
    docker_images.add_argument(
        "--config",
        default=_DEFAULT_DOCKER_IMAGES_CONFIG,
        help="Docker Images config YAML (default: config/docker_images.yml)",
    )
    docker_images.add_argument(
        "--days",
        type=int,
        default=None,
        help="nightly grid window override in days (default: config history_days)",
    )
    docker_images.add_argument(
        "--releases-limit",
        type=int,
        default=None,
        help="maximum releases to compare (default: config releases_limit)",
    )

    npu_prs = targets.add_parser(
        "npu-prs",
        help="Collect NPU PRs (label:npu merged/open + upstream background).",
    )
    add_common(npu_prs)
    npu_prs.add_argument(
        "--config",
        default=_DEFAULT_NPU_PRS_CONFIG,
        help="NPU PRs config YAML (default: config/npu_prs.yml)",
    )
    npu_prs.add_argument(
        "--history-days",
        type=int,
        default=None,
        help="history window override in days (default: config history_days)",
    )
    npu_prs.add_argument(
        "--no-upstream",
        action="store_true",
        help="skip the upstream all-merged background collection for a faster run",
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
    if args.command != "collect":
        raise AssertionError(f"unhandled command: {args.command!r}")

    now = _parse_now(args.now)
    if args.target == "nightly-ci":
        token = resolve_token()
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

    if args.target == "coverage":
        config = load_coverage_config(Path(args.config))
        document = collect_coverage(
            None,
            config,
            Path(args.site),
            Path(args.data),
            now,
            history_days=args.history_days,
        )
        print(
            json.dumps(
                {
                    "target": "coverage",
                    "generated_at": document.get("generated_at"),
                    "summary": document.get("summary"),
                    "rules": {
                        key: (value or {}).get("status")
                        for key, value in (document.get("rules") or {}).items()
                        if isinstance(value, dict)
                    },
                    "pending": document.get("pending"),
                    "degraded": document.get("degraded"),
                    "warnings": document.get("warnings"),
                },
                ensure_ascii=False,
            )
        )
        return 0

    if args.target == "day0":
        config = load_day0_config(Path(args.config))
        document = collect_day0(None, config, Path(args.site), Path(args.data), now)
        print(
            json.dumps(
                {
                    "target": "day0",
                    "generated_at": document.get("generated_at"),
                    "available": document.get("available"),
                    "pending": document.get("pending"),
                    "models": len(document.get("models") or []),
                    "degraded": document.get("degraded"),
                    "warnings": document.get("warnings"),
                },
                ensure_ascii=False,
            )
        )
        return 0

    if args.target == "docker-images":
        config = load_docker_images_config(Path(args.config))
        summary = collect_docker_images(
            None,
            config,
            Path(args.site),
            Path(args.data),
            now,
            history_days=args.days,
            releases_limit=args.releases_limit,
        )
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    if args.target == "npu-prs":
        token = resolve_token()
        config = load_npu_prs_config(Path(args.config))
        client = GitHubClient(token, timeout=60, max_retries=0)
        summary = collect_npu_prs(
            client,
            config,
            Path(args.site),
            Path(args.data),
            now,
            history_days=args.history_days,
            include_upstream=False if args.no_upstream else None,
        )
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    raise AssertionError(f"unhandled target: {args.target!r}")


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
