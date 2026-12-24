"""Pure parser for Nightly CI job logs.

The upstream NPU test harness (``ci_utils.py``) emits a small set of
machine-readable markers around the test output:

* ``Test Summary: <passed>/<total> passed`` - ``total`` is the number of test
  files;
* ``Begin (i/n)`` progress lines - ``n`` is ``files - 1`` and must never be
  used as a test total;
* ``========== TIMINGS BEGIN/END ==========`` wrapping one JSON object per
  file: ``{"file": ..., "passed": ..., "elapsed": ...}``;
* ``✗ FAILED: <file> returned exit code <n>`` plus a ``✗ FAILED:`` summary
  block whose entries look like ``<file> (exit code <n>)``;
* ``✗ TIMEOUT: <file> after <n> seconds`` (the summary block may repeat a
  timeout as ``<file> (timeout after <n>s)``).

GitHub Actions prefixes every emitted line with an RFC 3339 timestamp and may
deliver CRLF endings or a UTF-8 BOM.  Runner error output repeats the summary
and TIMINGS blocks without timestamps and with indentation.

The parser is pure and factual: it never derives a total from ``Begin`` and
never classifies an exit code as a cause (exit code 137 is reported only as
``exit_code=137``).  Inconsistencies are surfaced as warnings while both the
Test Summary and the parsed TIMINGS entries are preserved verbatim.
"""

from __future__ import annotations

import json
import re

from collector.nightly_ci.models import FailedFile, LogParseResult, TestFileResult

_BOM = "\ufeff"
_TIMESTAMP_PREFIX_RE = re.compile(
    r"^\ufeff?\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z[ \t]?"
)
_TEST_SUMMARY_RE = re.compile(r"^Test Summary:\s*(\d+)\s*/\s*(\d+)\s+passed\s*$")
_TIMINGS_BEGIN_RE = re.compile(r"^=+\s*TIMINGS BEGIN\s*=+$")
_TIMINGS_END_RE = re.compile(r"^=+\s*TIMINGS END\s*=+$")
_FAILED_MARKER_RE = re.compile(
    r"^✗ FAILED:\s+(?P<file>\S.*?)\s+returned exit code\s+(?P<exit_code>-?\d+)\s*$"
)
_FAILED_HEADER = "✗ FAILED:"
_FAILED_ENTRY_RE = re.compile(
    r"^(?P<file>\S.*?)\s+\((?:exit code (?P<exit_code>-?\d+)"
    r"|timeout after (?P<timeout_seconds>\d+(?:\.\d+)?)s)\)\s*$"
)
_TIMEOUT_MARKER_RE = re.compile(
    r"^✗ TIMEOUT:\s+(?P<file>\S.*?)\s+after\s+"
    r"(?P<timeout_seconds>\d+(?:\.\d+)?)\s+seconds?\s*$"
)
_SGLANG_MARKER = "/sglang/"


def repo_relative_path(path: str) -> str:
    """Return ``path`` relative to the ``sglang`` repository checkout.

    Logs report absolute paths below the runner checkout (for example
    ``/__w/sglang/sglang/test/a.py``) while TIMINGS normally already carries
    repo-relative paths.  Absolute paths are cut after the checkout marker,
    preferring ``/sglang/sglang/`` over a bare ``/sglang/``; paths that are
    already relative are left in place apart from surrounding whitespace and a
    leading ``./``.
    """
    relative = path.strip()
    if relative.startswith("/"):
        for marker in ("/sglang/sglang/", _SGLANG_MARKER):
            marker_index = relative.rfind(marker)
            if marker_index >= 0:
                relative = relative[marker_index + len(marker) :]
                break
    while relative.startswith("./"):
        relative = relative[2:]
    return relative


def parse_log(text: str) -> LogParseResult:
    """Parse the structured markers from one GitHub Actions job log."""
    if not text:
        return LogParseResult()

    text = text.lstrip(_BOM)
    summary: tuple[int, int] | None = None
    tests_by_file: dict[str, TestFileResult] = {}
    failed_by_file: dict[str, FailedFile] = {}
    warnings: list[str] = []
    in_timings = False
    timings_begin_line = 0
    saw_timings = False
    in_failed_block = False

    def record_failed(
        file: str, exit_code: int | None, timeout_seconds: int | None
    ) -> None:
        key = repo_relative_path(file)
        if not key:
            return
        previous = failed_by_file.get(key)
        if previous is None:
            failed_by_file[key] = FailedFile(key, exit_code, timeout_seconds)
            return
        failed_by_file[key] = FailedFile(
            key,
            previous.exit_code if previous.exit_code is not None else exit_code,
            previous.timeout_seconds
            if previous.timeout_seconds is not None
            else timeout_seconds,
        )

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = _TIMESTAMP_PREFIX_RE.sub("", raw_line, count=1).strip()

        if in_timings:
            if _TIMINGS_END_RE.match(line):
                in_timings = False
                continue
            if not line:
                continue
            entry, malformed_json = _parse_timings_entry(line)
            if malformed_json:
                warnings.append(f"TIMINGS line {line_number}: malformed JSON")
                continue
            if entry is None:
                warnings.append(f"TIMINGS line {line_number}: malformed TIMINGS entry")
                continue
            file, passed, elapsed = entry
            key = repo_relative_path(file)
            if not key:
                warnings.append(f"TIMINGS line {line_number}: malformed TIMINGS entry")
                continue
            # The runner error output repeats the TIMINGS block; keying by file
            # keeps one result per test file (latest entry wins, first order).
            tests_by_file[key] = TestFileResult(key, passed, elapsed)
            continue

        if in_failed_block:
            entry_match = _FAILED_ENTRY_RE.match(line)
            if entry_match is not None:
                exit_code = entry_match.group("exit_code")
                timeout = entry_match.group("timeout_seconds")
                record_failed(
                    entry_match.group("file"),
                    int(exit_code) if exit_code is not None else None,
                    _as_seconds(timeout) if timeout is not None else None,
                )
                continue
            in_failed_block = False

        if not line:
            continue

        if _TIMINGS_BEGIN_RE.match(line):
            in_timings = True
            saw_timings = True
            timings_begin_line = line_number
            continue

        summary_match = _TEST_SUMMARY_RE.match(line)
        if summary_match is not None:
            summary = (int(summary_match.group(1)), int(summary_match.group(2)))
            continue

        failed_match = _FAILED_MARKER_RE.match(line)
        if failed_match is not None:
            record_failed(
                failed_match.group("file"),
                int(failed_match.group("exit_code")),
                None,
            )
            continue

        if line == _FAILED_HEADER:
            in_failed_block = True
            continue

        timeout_match = _TIMEOUT_MARKER_RE.match(line)
        if timeout_match is not None:
            record_failed(
                timeout_match.group("file"),
                None,
                _as_seconds(timeout_match.group("timeout_seconds")),
            )
            continue

        # Everything else is intentionally ignored: `Begin (i/n)` progress,
        # PASSED lists, retry notices, and non-test log output carry no fields
        # this parser owns.

    if in_timings:
        warnings.append(
            f"TIMINGS block starting at line {timings_begin_line} was not terminated"
        )

    if summary is not None and saw_timings:
        passed_count = sum(1 for test in tests_by_file.values() if test.passed)
        if (len(tests_by_file), passed_count) != (summary[1], summary[0]):
            warnings.append(
                f"Test Summary {summary[0]}/{summary[1]} does not match "
                f"TIMINGS {passed_count}/{len(tests_by_file)}"
            )

    return LogParseResult(
        tests_summary=summary,
        tests=tuple(tests_by_file.values()),
        failed_files=tuple(failed_by_file.values()),
        warnings=tuple(warnings),
    )


def _parse_timings_entry(line: str) -> tuple[tuple[str, bool, float | None] | None, bool]:
    """Return ``(entry, malformed_json)`` for one line inside a TIMINGS block.

    ``entry`` is ``(file, passed, elapsed)`` when the line matches the TIMINGS
    schema.  It is ``None`` when the JSON parsed but is not a valid entry (for
    example, a missing ``passed`` field); ``malformed_json`` distinguishes that
    case from a JSON syntax error.
    """
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None, True
    if not isinstance(data, dict):
        return None, False
    file = data.get("file")
    passed = data.get("passed")
    elapsed = data.get("elapsed")
    if not isinstance(file, str) or not file.strip():
        return None, False
    if not isinstance(passed, bool):
        return None, False
    if elapsed is not None and (
        isinstance(elapsed, bool) or not isinstance(elapsed, (int, float))
    ):
        return None, False
    return (file.strip(), passed, None if elapsed is None else float(elapsed)), False


def _as_seconds(value: str) -> int:
    """Convert a logged timeout duration to whole seconds."""
    return int(round(float(value)))
