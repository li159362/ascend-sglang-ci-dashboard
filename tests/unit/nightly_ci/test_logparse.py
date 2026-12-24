"""Unit tests for Nightly CI job log parsing."""

from __future__ import annotations

from pathlib import Path

import pytest

from collector.nightly_ci.logparse import parse_log, repo_relative_path
from collector.nightly_ci.models import FailedFile, LogParseResult, TestFileResult

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "logs"
SUCCESS_FIXTURE = FIXTURES / "npu_success.txt"
FAILED_FIXTURE = FIXTURES / "npu_failed.txt"
FAILED_TEST_FILE = (
    "test/registered/npu/performance/qwen3_6_35b_a3b/"
    "test_npu_qwen3_6_35b_a3b_1p_in3k5_out1k5_50ms.py"
)


def _log(*lines: str) -> str:
    """Join log lines with LF endings and a trailing newline."""
    return "\n".join(lines) + "\n"


def test_success_fixture_parses_summary_tests_and_records_mismatch() -> None:
    result = parse_log(SUCCESS_FIXTURE.read_text(encoding="utf-8"))

    assert isinstance(result, LogParseResult)
    assert result.tests_summary == (30, 30)
    # The fixture has 30 Begin lines and a 30/30 Test Summary, but only 29
    # TIMINGS entries (the brief's mismatch sample).  Both sides are kept and
    # the mismatch is reported, never reconciled.
    assert len(result.tests) == 29
    assert all(isinstance(test, TestFileResult) for test in result.tests)
    assert all(test.passed for test in result.tests)
    assert all(not test.file.startswith("/") for test in result.tests)
    assert result.tests[0] == TestFileResult(
        "test/registered/npu/rl/state_transitions/test_npu_weight_version_spans.py",
        True,
        120.0,
    )
    assert result.tests[-1] == TestFileResult(
        "test/registered/unit/layers/attention/test_vision_backend_selection.py",
        True,
        15.0,
    )
    assert result.failed_files == ()
    assert result.warnings == ("Test Summary 30/30 does not match TIMINGS 29/29",)


def test_failed_fixture_parses_summary_and_failed_file_without_classification() -> None:
    result = parse_log(FAILED_FIXTURE.read_text(encoding="utf-8"))

    assert result.tests_summary == (9, 10)
    # The runner repeats the summary block and TIMINGS block in its error
    # output; entries are deduplicated by file path.
    assert len(result.tests) == 10
    assert all(not test.file.startswith("/") for test in result.tests)
    passed = [test for test in result.tests if test.passed]
    failed = [test for test in result.tests if not test.passed]
    assert len(passed) == 9
    assert failed == [TestFileResult(FAILED_TEST_FILE, False, 131.0)]
    assert result.failed_files == (
        FailedFile(FAILED_TEST_FILE, exit_code=137, timeout_seconds=None),
    )
    assert result.warnings == ()
    # Exit code 137 is reported as a fact; the parser does not classify it as
    # a timeout, OOM, SIGKILL, or assertion failure.
    (failed_file,) = result.failed_files
    assert failed_file.exit_code == 137
    assert failed_file.timeout_seconds is None


def test_log_without_markers_returns_empty_result() -> None:
    result = parse_log(
        "2026-12-22T16:06:49.9874785Z Current runner version: '2.339.0'\n"
        "2026-12-22T16:06:49.9881791Z Runner name: 'linux-aarch64-a3-2-runner-01'\n"
        "2026-12-22T16:09:20.0000000Z nothing to parse here\n"
    )

    assert result == LogParseResult()
    assert parse_log("") == LogParseResult()


def test_malformed_timings_entries_warn_and_other_lines_still_parse() -> None:
    text = _log(
        "2026-12-22T17:18:00.7359224Z ============================================================",
        "2026-12-22T17:18:00.7359581Z Test Summary: 2/2 passed",
        "2026-12-22T17:18:00.7359876Z ============================================================",
        "2026-12-22T17:18:00.7382529Z ========== TIMINGS BEGIN ==========",
        '2026-12-22T17:18:00.7383131Z {"file": "test/a.py", "passed": true, "elapsed": 120}',
        '2026-12-22T17:18:00.7384049Z {"file": "test/broken.py", "passed": true',
        '2026-12-22T17:18:00.7384954Z {"file": "test/missing_passed.py"}',
        '2026-12-22T17:18:00.7385813Z {"file": "test/b.py", "passed": true, "elapsed": 5}',
        "2026-12-22T17:18:00.7408462Z ========== TIMINGS END ==========",
        "2026-12-22T17:18:00.7409000Z ✗ FAILED: "
        "/__w/sglang/sglang/test/broken.py returned exit code 1",
    )

    result = parse_log(text)

    assert result.tests_summary == (2, 2)
    assert result.tests == (
        TestFileResult("test/a.py", True, 120.0),
        TestFileResult("test/b.py", True, 5.0),
    )
    assert result.failed_files == (FailedFile("test/broken.py", exit_code=1),)
    assert result.warnings == (
        "TIMINGS line 6: malformed JSON",
        "TIMINGS line 7: malformed TIMINGS entry",
    )


def test_crlf_timestamp_prefix_and_bom_are_handled() -> None:
    text = (
        "\ufeff2026-12-22T17:18:00.7359581Z Test Summary: 2/2 passed\r\n"
        "2026-12-22T17:18:00.7382529Z ========== TIMINGS BEGIN ==========\r\n"
        '2026-12-22T17:18:00.7383131Z {"file": "test/a.py", "passed": true, "elapsed": 7}\r\n'
        '  {"file": "test/b.py", "passed": true, "elapsed": 8}\r\n'
        "2026-12-22T17:18:00.7408462Z ========== TIMINGS END ==========\r\n"
    )

    result = parse_log(text)

    assert result.tests_summary == (2, 2)
    assert result.tests == (
        TestFileResult("test/a.py", True, 7.0),
        TestFileResult("test/b.py", True, 8.0),
    )
    assert result.warnings == ()


def test_begin_markers_are_never_used_as_test_totals() -> None:
    text = _log(
        "2026-12-22T16:10:25.5461448Z Begin (0/29):",
        "2026-12-22T16:12:25.0770760Z Begin (1/29):",
        "2026-12-22T17:17:42.3264508Z Begin (29/29):",
    )

    assert parse_log(text) == LogParseResult()


def test_last_test_summary_wins() -> None:
    text = _log(
        "2026-12-22T17:04:38.3141597Z Test Summary: 0/1 passed",
        "2026-12-22T17:18:00.7382529Z ========== TIMINGS BEGIN ==========",
        '2026-12-22T17:18:00.7383131Z {"file": "test/a.py", "passed": true, "elapsed": 4}',
        "2026-12-22T17:18:00.7408462Z ========== TIMINGS END ==========",
        "2026-12-22T17:18:00.7359581Z Test Summary: 1/1 passed",
    )

    result = parse_log(text)

    assert result.tests_summary == (1, 1)
    assert result.warnings == ()


def test_duplicate_failed_entries_are_deduped() -> None:
    failed_path = "/__w/sglang/sglang/test/registered/npu/test_dup.py"
    other_path = "/__w/sglang/sglang/test/registered/npu/test_other.py"
    text = _log(
        f"2026-12-22T16:17:42.1782509Z ✗ FAILED: {failed_path} returned exit code 2",
        f"2026-12-22T16:17:43.0000000Z ✗ FAILED: {other_path} returned exit code 1",
        "2026-12-22T17:04:38.3150669Z ✗ FAILED:",
        f"2026-12-22T17:04:38.3151218Z   {failed_path} (exit code 2)",
        f"2026-12-22T17:04:38.3151300Z   {other_path} (exit code 1)",
        "2026-12-22T17:04:38.3151889Z ============================================================",
        "Last output:",
        "  ✗ FAILED:",
        f"    {failed_path} (exit code 2)",
    )

    result = parse_log(text)

    assert result.failed_files == (
        FailedFile("test/registered/npu/test_dup.py", exit_code=2),
        FailedFile("test/registered/npu/test_other.py", exit_code=1),
    )


def test_timeout_marker_records_timeout_seconds() -> None:
    timeout_path = "/__w/sglang/sglang/test/registered/npu/test_hang.py"
    text = _log(
        f"2026-12-22T16:17:42.1782509Z ✗ TIMEOUT: {timeout_path} after 1800 seconds",
        "2026-12-22T17:04:38.3150669Z ✗ FAILED:",
        f"2026-12-22T17:04:38.3151218Z   {timeout_path} (timeout after 1800.0s)",
    )

    result = parse_log(text)

    assert result.failed_files == (
        FailedFile("test/registered/npu/test_hang.py", timeout_seconds=1800),
    )


def test_unterminated_timings_block_keeps_entries_and_warns() -> None:
    text = _log(
        "2026-12-22T17:18:00.7359581Z ========== TIMINGS BEGIN ==========",
        '2026-12-22T17:18:00.7383131Z {"file": "test/a.py", "passed": true, "elapsed": 12}',
    )

    result = parse_log(text)

    assert result.tests == (TestFileResult("test/a.py", True, 12.0),)
    assert result.warnings == ("TIMINGS block starting at line 1 was not terminated",)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/__w/sglang/sglang/test/a.py", "test/a.py"),
        (
            "/home/runner/work/sglang/sglang/test/registered/npu/test_b.py",
            "test/registered/npu/test_b.py",
        ),
        (
            "/__w/sglang/sglang/test/registered/sglang/test_d.py",
            "test/registered/sglang/test_d.py",
        ),
        ("test/registered/npu/test_c.py", "test/registered/npu/test_c.py"),
    ],
)
def test_repo_relative_path(path: str, expected: str) -> None:
    assert repo_relative_path(path) == expected
