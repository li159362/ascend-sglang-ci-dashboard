#!/usr/bin/env python3
"""Fetch AI report exports from the public bot repo into ``ai-reports/``.

The bot workflows commit ``phase3/export/ai-report-<date>.json`` + ``index.json``
to the personal bot repo; the dashboard deploy workflow runs this script before
``build_site.py`` so new daily/deep reports reach the live site automatically.
Only public, read-only GitHub raw URLs are used; a network failure leaves the
tracked ``ai-reports/`` files untouched and exits non-zero (the workflow step is
``continue-on-error``).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

DEFAULT_BASE = "https://raw.githubusercontent.com/li159362/ascend-sglang-ci-bot/main/phase3/export"
DEFAULT_OUT = Path("ai-reports")


def _get_json(url: str, timeout: float):
    req = urllib.request.Request(url, headers={"User-Agent": "ascend-npu-dashboard"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-url", default=DEFAULT_BASE)
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--timeout", type=float, default=25.0)
    args = ap.parse_args(argv)
    base = args.base_url.rstrip("/")
    out = Path(args.out_dir)
    try:
        index = _get_json(base + "/index.json", args.timeout)
    except Exception as exc:
        print(f"warning: could not fetch AI report index: {exc}", file=sys.stderr)
        return 1
    dates = index.get("dates") if isinstance(index, dict) else None
    if not isinstance(dates, list) or not all(isinstance(d, str) and len(d) == 10 for d in dates):
        print("warning: bot AI report index has invalid dates; keeping existing ai-reports/", file=sys.stderr)
        return 1
    fetched = 0
    for date in dates:
        try:
            report = _get_json(f"{base}/ai-report-{date}.json", args.timeout)
        except Exception as exc:
            print(f"warning: could not fetch AI report {date}: {exc}", file=sys.stderr)
            continue
        if not isinstance(report, dict) or report.get("date") != date or report.get("schema_version") != "ai-report-v1":
            print(f"warning: skipping malformed AI report {date}", file=sys.stderr)
            continue
        _write_atomic(out / f"ai-report-{date}.json", json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        fetched += 1
    if not fetched:
        print("warning: no AI reports fetched; keeping existing ai-reports/", file=sys.stderr)
        return 1
    _write_atomic(out / "index.json", json.dumps(index, ensure_ascii=False, indent=2) + "\n")
    print(f"Synced {fetched} AI report(s) into {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
