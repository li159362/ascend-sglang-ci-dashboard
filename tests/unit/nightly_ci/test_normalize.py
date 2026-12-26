from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from collector.common.timeutil import parse_utc
from collector.nightly_ci.config import LineConfig, SlotConfig, load_config
from collector.nightly_ci.models import JobMeta, NormalizedJob
from collector.nightly_ci.normalize import (
    duration_minutes,
    filter_excluded_jobs,
    is_excluded_job,
    is_matrix_kind,
    normalize_job,
    normalize_jobs,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
REPO_CONFIG = REPO_ROOT / "config" / "nightly_ci.yml"

DEFAULT_SLOT = SlotConfig("0 16 * * *", "UTC", 240)
CONDITIONAL_JOBS = (
    "multi-node-poc-accuracy-odd-day",
    "multi-node-poc-accuracy-even-day",
)
ALLOWED_KINDS = {
    "test",
    "perf",
    "accuracy",
    "multi-node",
    "gate",
    "build",
    "merge",
    "config",
    "other",
}
MULTI_NODE_LABELS = ("self-hosted", "linux-aarch64-a3-16-")
MULTI_NODE_POC = (
    "multi-node-poc (deepseek_v4_flash_w8a8, 1, 1, 1, "
    "test/registered/npu/test_v4_flash.py / case)"
)
MULTI_NODE_ODD = (
    "multi-node-poc-accuracy-odd-day (deepseek_v4_flash_w8a8, 1, 1, 1, "
    "test/registered/npu/test_accuracy.py / case)"
)
MULTI_NODE_EVEN = (
    "multi-node-poc-accuracy-even-day (deepseek_v4_flash_w8a8, 1, 1, 1, "
    "test/registered/npu/test_accuracy.py / case)"
)

JobFactory = Callable[..., JobMeta]


def make_line(**overrides: Any) -> LineConfig:
    values: dict[str, Any] = {
        "id": "npu_nightly",
        "label": "Nightly Test (NPU)",
        "vendor": "npu",
        "kind": "test",
        "repo": "sgl-project/sglang",
        "workflow_file": "nightly-test-npu.yml",
        "expected_slots": (DEFAULT_SLOT,),
        "conditional_jobs": CONDITIONAL_JOBS,
    }
    values.update(overrides)
    return LineConfig(**values)


def make_image_line() -> LineConfig:
    return make_line(
        id="npu_image",
        label="Release Docker Images Nightly (NPU)",
        kind="image_build",
        workflow_file="release-docker-npu-nightly.yml",
        conditional_jobs=(),
    )


def test_normalize_job_populates_all_core_fields(job_factory: JobFactory) -> None:
    job = job_factory(name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)")
    normalized = normalize_job(job, make_line())

    assert isinstance(normalized, NormalizedJob)
    assert normalized.line_id == job.line_id == "npu_nightly"
    assert normalized.run_id == job.run_id
    assert normalized.job_id == job.job_id
    assert normalized.raw_name == job.name
    assert normalized.suite == "nightly-test-1-npu-a3"
    assert normalized.partition == 0
    assert normalized.case is None
    assert normalized.kind == "test"
    assert normalized.hardware == "a3"
    assert normalized.conditional is False
    assert normalized.status == job.status
    assert normalized.conclusion == job.conclusion
    assert normalized.created_at == job.created_at
    assert normalized.started_at == job.started_at
    assert normalized.completed_at == job.completed_at
    assert normalized.labels == job.labels
    assert normalized.runner_name == job.runner_name
    assert normalized.html_url == job.html_url
    assert normalized.duration_minutes == 97.83
    assert normalized.tests_passed is None
    assert normalized.tests_total is None
    assert normalized.tests == ()
    assert normalized.failed_files == ()
    assert normalized.parse_warnings == ()


def test_suite_is_last_segment_with_partition(job_factory: JobFactory) -> None:
    job = job_factory(
        name="pr-test-npu / extra-b-test-1-npu-a3 / extra-b-test-1-npu-a3 (1)",
        labels=(),
    )
    normalized = normalize_job(job, make_line())

    assert normalized.raw_name == job.name
    assert normalized.suite == "extra-b-test-1-npu-a3"
    assert normalized.partition == 1
    assert normalized.case is None
    assert normalized.kind == "test"
    assert normalized.hardware == "a3"
    assert normalized.conditional is False


def test_suite_without_partition_leaves_partition_none(job_factory: JobFactory) -> None:
    job = job_factory(name="pr-test-npu / extra-a-test-npu", labels=())
    normalized = normalize_job(job, make_line())

    assert normalized.suite == "extra-a-test-npu"
    assert normalized.partition is None
    assert normalized.kind == "test"
    assert normalized.hardware is None


def test_raw_name_is_preserved_while_parsing_strips_whitespace(
    job_factory: JobFactory,
) -> None:
    raw = "  nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)  "
    job = job_factory(name=raw, labels=())
    normalized = normalize_job(job, make_line())

    assert normalized.raw_name == raw
    assert normalized.suite == "nightly-test-1-npu-a3"
    assert normalized.partition == 0
    assert normalized.hardware == "a3"


def test_multi_node_with_args_uses_prefix_and_first_arg(job_factory: JobFactory) -> None:
    job = job_factory(name=MULTI_NODE_POC, labels=MULTI_NODE_LABELS)
    normalized = normalize_job(job, make_line())

    assert normalized.raw_name == MULTI_NODE_POC
    assert normalized.suite == "multi-node-poc"
    assert normalized.case == "deepseek_v4_flash_w8a8"
    assert normalized.partition is None
    assert normalized.kind == "multi-node"
    assert normalized.hardware == "a3"
    assert normalized.conditional is False
    assert is_matrix_kind(normalized.kind) is True


@pytest.mark.parametrize(
    ("name", "suite", "case"),
    [
        ("multi-node-poc", "multi-node-poc", None),
        ("multi-node-mix-poc", "multi-node-mix-poc", None),
        ("multi-node-poc-accuracy-odd-day", "multi-node-poc-accuracy-odd-day", None),
        ("multi-node-poc-accuracy-even-day", "multi-node-poc-accuracy-even-day", None),
        (MULTI_NODE_ODD, "multi-node-poc-accuracy-odd-day", "deepseek_v4_flash_w8a8"),
        (MULTI_NODE_EVEN, "multi-node-poc-accuracy-even-day", "deepseek_v4_flash_w8a8"),
        (
            "multi-node-poc-hicache "
            "(test_npu_glm_5_3_flash_w8a8_1p1d_16p_mooncake, 1, 1)",
            "multi-node-poc-hicache",
            "test_npu_glm_5_3_flash_w8a8_1p1d_16p_mooncake",
        ),
        (
            "multi-node-poc (deepseek (v4), 1, 1, 1, test/x.py / case)",
            "multi-node-poc",
            "deepseek (v4)",
        ),
        ("multi-node-poc ()", "multi-node-poc", None),
    ],
    ids=[
        "no-args",
        "mix-no-args",
        "odd-no-args",
        "even-no-args",
        "odd-with-args",
        "even-with-args",
        "hicache",
        "nested-case-parens",
        "empty-args",
    ],
)
def test_multi_node_variants(
    job_factory: JobFactory, name: str, suite: str, case: str | None
) -> None:
    normalized = normalize_job(job_factory(name=name, labels=()), make_line())

    assert normalized.raw_name == name
    assert normalized.suite == suite
    assert normalized.case == case
    assert normalized.partition is None
    assert normalized.kind == "multi-node"
    assert normalized.hardware is None


@pytest.mark.parametrize(
    ("name", "suite", "case"),
    [
        ("multi-node-poc-accuracy-odd-day", "multi-node-poc-accuracy-odd-day", None),
        (MULTI_NODE_ODD, "multi-node-poc-accuracy-odd-day", "deepseek_v4_flash_w8a8"),
        ("multi-node-poc-accuracy-even-day", "multi-node-poc-accuracy-even-day", None),
        (MULTI_NODE_EVEN, "multi-node-poc-accuracy-even-day", "deepseek_v4_flash_w8a8"),
    ],
    ids=["odd-no-args", "odd-with-args", "even-no-args", "even-with-args"],
)
def test_odd_and_even_day_multi_node_jobs_are_conditional(
    job_factory: JobFactory, name: str, suite: str, case: str | None
) -> None:
    normalized = normalize_job(job_factory(name=name, labels=()), make_line())

    assert normalized.kind == "multi-node"
    assert normalized.suite == suite
    assert normalized.case == case
    assert normalized.conditional is True
    assert is_matrix_kind(normalized.kind) is True


def test_multi_node_hardware_line_attribution_applies_only_to_multi_node(
    job_factory: JobFactory,
) -> None:
    line = make_line(multi_node_hardware="a3")
    multi = normalize_job(job_factory(name=MULTI_NODE_POC, labels=()), line)
    assert multi.kind == "multi-node"
    assert multi.hardware == "a3"
    assert multi.labels == ()

    # Non-multi-node jobs on the same line do not inherit the attribution.
    non_multi = normalize_job(
        job_factory(name="pr-test-npu / extra-a-test-npu", labels=()), line
    )
    assert non_multi.kind == "test"
    assert non_multi.hardware is None

    # Unset line config keeps unknown (no global default to A3).
    unset = normalize_job(job_factory(name=MULTI_NODE_POC, labels=()), make_line())
    assert unset.kind == "multi-node"
    assert unset.hardware is None


def test_multi_node_explicit_hardware_wins_over_line_attribution(
    job_factory: JobFactory,
) -> None:
    line = make_line(multi_node_hardware="a3")
    # An explicit suite token wins; runner labels win over the line fallback.
    suite_a5 = normalize_job(
        job_factory(name="multi-node-poc-a5 (deepseek_v4_flash_w8a8, 1, 1, 1, test/x.py)", labels=()),
        line,
    )
    assert suite_a5.kind == "multi-node"
    assert suite_a5.hardware == "a5"
    labeled = normalize_job(
        job_factory(name=MULTI_NODE_POC, labels=("self-hosted", "linux-aarch64-a5-16-")),
        line,
    )
    assert labeled.kind == "multi-node"
    assert labeled.hardware == "a5"
    # A configured line for a different hardware (e.g. future A5 multi-node)
    # attributes its own multi-node jobs, not a global A3.
    a5_line = make_line(multi_node_hardware="a5")
    assert normalize_job(job_factory(name=MULTI_NODE_POC, labels=()), a5_line).hardware == "a5"


def test_conditional_supports_fnmatch_wildcards(job_factory: JobFactory) -> None:
    line = make_line(conditional_jobs=("multi-node-poc-accuracy-*-day",))

    odd = normalize_job(job_factory(name=MULTI_NODE_ODD, labels=()), line)
    plain = normalize_job(job_factory(name=MULTI_NODE_POC, labels=()), line)
    nightly = normalize_job(job_factory(name="nightly-test-1-npu-a3", labels=()), line)

    assert odd.conditional is True
    assert plain.conditional is False
    assert nightly.conditional is False


def test_conditional_matching_is_case_insensitive(job_factory: JobFactory) -> None:
    line = make_line(conditional_jobs=("MULTI-NODE-POC-ACCURACY-ODD-DAY",))
    normalized = normalize_job(
        job_factory(name="multi-node-poc-accuracy-odd-day", labels=()), line
    )

    assert normalized.conditional is True


@pytest.mark.parametrize(
    ("name", "patterns"),
    [
        (
            "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
            ("* / nightly-test-1-npu-a3 (0)",),
        ),
        ("pr-test-npu / pr-gate", ("pr-test-npu / pr-gate",)),
        (
            "pr-test-npu / extra-b-test-1-npu-a3 / extra-b-test-1-npu-a3 (1)",
            ("pr-test-npu / *",),
        ),
        (MULTI_NODE_ODD, ("multi-node-poc-accuracy-odd-day",)),
    ],
    ids=["partitioned-raw-name", "nested-full-name", "nested-wildcard", "multi-node-suite"],
)
def test_conditional_patterns_match_suite_and_full_job_names(
    job_factory: JobFactory, name: str, patterns: tuple[str, ...]
) -> None:
    normalized = normalize_job(
        job_factory(name=name, labels=()),
        make_line(conditional_jobs=patterns),
    )

    assert normalized.conditional is True


def test_conditional_is_false_without_matching_patterns(job_factory: JobFactory) -> None:
    line = make_line(conditional_jobs=("some-other-job",))
    normalized = normalize_job(job_factory(name=MULTI_NODE_POC, labels=()), line)

    assert normalized.conditional is False


def test_repo_config_conditional_jobs_drive_conditional_flag(
    job_factory: JobFactory,
) -> None:
    config = load_config(REPO_CONFIG)
    npu_nightly = config.line("npu_nightly")
    npu_nightly_pr = config.line("npu_nightly_pr")

    odd = normalize_job(job_factory(name=MULTI_NODE_ODD), npu_nightly)
    even = normalize_job(
        job_factory(name="multi-node-poc-accuracy-even-day"), npu_nightly
    )
    plain = normalize_job(job_factory(name=MULTI_NODE_POC), npu_nightly)
    odd_on_pr = normalize_job(
        job_factory(name=MULTI_NODE_ODD, line_id="npu_nightly_pr"), npu_nightly_pr
    )

    assert odd.conditional is True
    assert even.conditional is True
    assert plain.conditional is False
    assert odd_on_pr.conditional is False


@pytest.mark.parametrize(
    ("name", "suite", "kind", "hardware"),
    [
        ("build amd64-a3", "build amd64-a3", "build", "a3"),
        ("build arm64-950", "build arm64-950", "build", "950"),
        ("merge multi-arch manifest", "merge multi-arch manifest", "merge", None),
        ("release-docker / build amd64-a3", "build amd64-a3", "build", "a3"),
        ("build-image-a5", "build-image-a5", "build", "a5"),
        ("merge-manifests", "merge-manifests", "merge", None),
    ],
    ids=["build-a3", "build-950", "merge", "nested-build", "hyphen-build-a5", "hyphen-merge"],
)
def test_build_and_merge_jobs(
    job_factory: JobFactory, name: str, suite: str, kind: str, hardware: str | None
) -> None:
    job = job_factory(name=name, line_id="npu_image", labels=("ubuntu-24.04",))
    normalized = normalize_job(job, make_image_line())

    assert normalized.raw_name == name
    assert normalized.suite == suite
    assert normalized.kind == kind
    assert normalized.hardware == hardware
    assert normalized.partition is None
    assert normalized.case is None
    assert normalized.conditional is False
    assert is_matrix_kind(normalized.kind) is True


NON_MATRIX_CASES = [
    ("set-image-config", "set-image-config", "config"),
    ("pr-test-npu / set-image-config", "set-image-config", "config"),
    ("setup-covstub", "setup-covstub", "config"),
    ("check-all-jobs", "check-all-jobs", "gate"),
    ("check-changes", "check-changes", "gate"),
    ("pr-test-npu / pr-gate", "pr-gate", "gate"),
    ("pr-test-npu-finish", "pr-test-npu-finish", "gate"),
    ("sgl-router-build-aarch64 / Restore sgl-router", "Restore sgl-router", "other"),
    ("sgl-router-build-aarch64", "sgl-router-build-aarch64", "other"),
    ("Analyze failure report", "Analyze failure report", "other"),
    (
        "Analyze failure report / cross-reference failures with recommendations",
        "cross-reference failures with recommendations",
        "other",
    ),
    ("recommend-tests-from-coverage", "recommend-tests-from-coverage", "other"),
]


@pytest.mark.parametrize(
    ("name", "suite", "kind"),
    NON_MATRIX_CASES,
    ids=[
        "set-image-config",
        "nested-set-image-config",
        "setup-covstub",
        "check-all-jobs",
        "check-changes",
        "pr-gate",
        "pr-finish",
        "router-restore",
        "router-build",
        "analyze-failure",
        "analyze-failure-child",
        "recommend-tests",
    ],
)
def test_non_matrix_jobs_are_not_matrix_rows(
    job_factory: JobFactory, name: str, suite: str, kind: str
) -> None:
    normalized = normalize_job(job_factory(name=name, labels=()), make_line())

    assert normalized.raw_name == name
    assert normalized.suite == suite
    assert normalized.kind == kind
    assert normalized.partition is None
    assert normalized.case is None
    assert normalized.hardware is None
    assert normalized.conditional is False
    assert is_matrix_kind(normalized.kind) is False


@pytest.mark.parametrize(
    ("name", "suite", "kind", "hardware", "partition"),
    [
        ("nightly-test-1-npu-a3", "nightly-test-1-npu-a3", "test", "a3", None),
        (
            "nightly-test-4-npu-a3 / nightly-test-4-npu-a3 (0)",
            "nightly-test-4-npu-a3",
            "test",
            "a3",
            0,
        ),
        (
            "nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (1)",
            "nightly-test-8-npu-a3",
            "test",
            "a3",
            1,
        ),
        ("nightly-perf-test-2-npu-a3", "nightly-perf-test-2-npu-a3", "perf", "a3", None),
        (
            "nightly-perf-test-16-npu-a3 / nightly-perf-test-16-npu-a3 (0)",
            "nightly-perf-test-16-npu-a3",
            "perf",
            "a3",
            0,
        ),
        ("nightly-acc-test-2-npu-a3", "nightly-acc-test-2-npu-a3", "accuracy", "a3", None),
        ("nightly-acc-test-4-npu-a5", "nightly-acc-test-4-npu-a5", "accuracy", "a5", None),
        (
            "nightly-acc-test-2-npu-a3 / nightly-acc-test-2-npu-a3 (1)",
            "nightly-acc-test-2-npu-a3",
            "accuracy",
            "a3",
            1,
        ),
        ("pr-test-npu / extra-a-test-npu", "extra-a-test-npu", "test", None, None),
        ("pr-test-npu / extra-a-test-npu-cov", "extra-a-test-npu-cov", "test", None, None),
        ("pr-test-npu / extra-c-acc-test-2", "extra-c-acc-test-2", "accuracy", None, None),
        ("pr-test-npu / extra-c-perf-test-2", "extra-c-perf-test-2", "perf", None, None),
        (
            "pr-test-npu / extra-b-test-1-npu-a3 / extra-b-test-1-npu-a3 (0)",
            "extra-b-test-1-npu-a3",
            "test",
            "a3",
            0,
        ),
        ("multimodal-gen-test-1-npu-a3", "multimodal-gen-test-1-npu-a3", "test", "a3", None),
        (
            "pr-test-npu / multimodal-gen-test-4-npu-a3",
            "multimodal-gen-test-4-npu-a3",
            "test",
            "a3",
            None,
        ),
    ],
    ids=[
        "nightly-test-top-level",
        "nightly-test-4-p0",
        "nightly-test-8-p1",
        "nightly-perf",
        "nightly-perf-p0",
        "nightly-acc-a3",
        "nightly-acc-a5",
        "nightly-acc-p1",
        "extra-a-test",
        "extra-a-test-cov",
        "extra-c-acc",
        "extra-c-perf",
        "extra-b-test-p0",
        "multimodal-gen",
        "nested-multimodal-gen",
    ],
)
def test_test_perf_and_accuracy_jobs(
    job_factory: JobFactory,
    name: str,
    suite: str,
    kind: str,
    hardware: str | None,
    partition: int | None,
) -> None:
    normalized = normalize_job(job_factory(name=name, labels=()), make_line())

    assert normalized.raw_name == name
    assert normalized.suite == suite
    assert normalized.kind == kind
    assert normalized.hardware == hardware
    assert normalized.partition == partition
    assert normalized.case is None
    assert normalized.conditional is False
    assert is_matrix_kind(normalized.kind) is True


def test_runner_labels_supply_hardware_for_test_like_kinds(
    job_factory: JobFactory,
) -> None:
    labels = ("self-hosted", "linux-aarch64-a3-16-")
    multi = normalize_job(job_factory(name=MULTI_NODE_POC, labels=labels), make_line())
    test = normalize_job(
        job_factory(name="pr-test-npu / extra-a-test-npu", labels=labels), make_line()
    )

    assert multi.hardware == "a3"
    assert test.hardware == "a3"


def test_runner_labels_do_not_override_name_hardware(job_factory: JobFactory) -> None:
    labels = ("self-hosted", "linux-aarch64-a3-16-")
    job = job_factory(name="build arm64-950", line_id="npu_image", labels=labels)
    normalized = normalize_job(job, make_image_line())

    assert normalized.hardware == "950"


def test_runner_labels_are_not_used_for_build_merge_or_non_matrix_kinds(
    job_factory: JobFactory,
) -> None:
    labels = ("self-hosted", "linux-aarch64-a3-16-")
    merge = normalize_job(
        job_factory(name="merge multi-arch manifest", line_id="npu_image", labels=labels),
        make_image_line(),
    )
    gate = normalize_job(job_factory(name="check-all-jobs", labels=labels), make_line())
    config = normalize_job(job_factory(name="set-image-config", labels=labels), make_line())
    other = normalize_job(
        job_factory(name="sgl-router-build-aarch64 / Restore sgl-router", labels=labels),
        make_line(),
    )

    assert merge.hardware is None
    assert gate.hardware is None
    assert config.hardware is None
    assert other.hardware is None


@pytest.mark.parametrize("kind", ["test", "perf", "accuracy", "multi-node", "build", "merge"])
def test_is_matrix_kind_true_for_matrix_kinds(kind: str) -> None:
    assert is_matrix_kind(kind) is True


@pytest.mark.parametrize("kind", ["gate", "config", "other", "", "bogus"])
def test_is_matrix_kind_false_for_non_matrix_kinds(kind: str) -> None:
    assert is_matrix_kind(kind) is False


@pytest.mark.parametrize(
    ("name", "suite"),
    [
        ("brand-new-job", "brand-new-job"),
        ("another-new-job / unseen-suite", "unseen-suite"),
        ("unknown-parent (a, b)", "unknown-parent (a, b)"),
    ],
    ids=["plain", "nested", "parenthesized-unknown"],
)
def test_unknown_name_is_other_and_preserves_raw_name(
    job_factory: JobFactory, name: str, suite: str
) -> None:
    normalized = normalize_job(job_factory(name=name, labels=()), make_line())

    assert normalized.raw_name == name
    assert normalized.suite == suite
    assert normalized.partition is None
    assert normalized.case is None
    assert normalized.kind == "other"
    assert normalized.hardware is None
    assert normalized.conditional is False
    assert is_matrix_kind(normalized.kind) is False


@pytest.mark.parametrize(
    ("name", "expected_raw"),
    [(None, None), ("", ""), ("   ", "   ")],
    ids=["none", "empty", "whitespace"],
)
def test_missing_name_falls_back_to_other_with_non_empty_suite(
    job_factory: JobFactory, name: str | None, expected_raw: str | None
) -> None:
    job = job_factory(name=name, labels=())
    normalized = normalize_job(job, make_line())

    assert normalized.raw_name == expected_raw
    assert normalized.suite == "unknown"
    assert normalized.partition is None
    assert normalized.case is None
    assert normalized.kind == "other"
    assert normalized.hardware is None
    assert normalized.conditional is False
    assert job.job_id is not None
    assert normalized.job_id == job.job_id
    assert normalized.duration_minutes == 97.83


def test_line_id_falls_back_to_line_when_job_line_id_is_empty(
    job_factory: JobFactory,
) -> None:
    job = job_factory(name="nightly-test-1-npu-a3", line_id="")
    normalized = normalize_job(job, make_line(id="some_line"))

    assert normalized.line_id == "some_line"


def test_all_classified_kinds_are_in_contract_vocabulary(job_factory: JobFactory) -> None:
    names = [
        "nightly-test-1-npu-a3",
        "nightly-perf-test-2-npu-a3",
        "nightly-acc-test-4-npu-a5",
        MULTI_NODE_POC,
        MULTI_NODE_ODD,
        "build amd64-a3",
        "merge multi-arch manifest",
        "check-all-jobs",
        "set-image-config",
        "brand-new-job",
    ]
    jobs = [job_factory(name=name, labels=()) for name in names]
    normalized = normalize_jobs(jobs, make_line())

    assert {item.kind for item in normalized} <= ALLOWED_KINDS
    assert all(item.suite for item in normalized)
    assert [item.raw_name for item in normalized] == names


@pytest.mark.parametrize(
    ("started_at", "completed_at", "expected"),
    [
        (parse_utc("2026-12-22T16:00:00Z"), parse_utc("2026-12-22T17:30:00Z"), 90.0),
        (parse_utc("2026-12-22T16:07:10Z"), parse_utc("2026-12-22T17:45:00Z"), 97.83),
        (parse_utc("2026-12-22T16:00:00Z"), parse_utc("2026-12-22T16:00:20Z"), 0.33),
        (parse_utc("2026-12-22T16:00:00Z"), parse_utc("2026-12-22T16:00:00Z"), 0.0),
        (datetime(2026, 12, 22, 16, 0), datetime(2026, 12, 22, 17, 15), 75.0),
        (parse_utc("2026-12-22T16:00:00Z"), parse_utc("2026-12-22T15:00:00Z"), None),
        (parse_utc("2026-12-22T16:00:00Z"), None, None),
        (None, parse_utc("2026-12-22T17:00:00Z"), None),
        (None, None, None),
    ],
    ids=[
        "whole-hours",
        "rounded-to-two-decimals",
        "sub-minute",
        "zero",
        "naive-datetimes",
        "reversed",
        "no-completed",
        "no-started",
        "both-none",
    ],
)
def test_duration_minutes(
    started_at: datetime | None,
    completed_at: datetime | None,
    expected: float | None,
) -> None:
    assert duration_minutes(started_at, completed_at) == expected


@pytest.mark.parametrize(
    ("started_at", "completed_at"),
    [
        (None, None),
        (parse_utc("2026-12-22T16:07:10Z"), None),
        (None, parse_utc("2026-12-22T17:45:00Z")),
    ],
    ids=["skipped", "no-completed", "no-started"],
)
def test_normalize_job_duration_is_none_when_timestamps_are_missing(
    job_factory: JobFactory,
    started_at: datetime | None,
    completed_at: datetime | None,
) -> None:
    job = job_factory(
        name=MULTI_NODE_ODD,
        labels=(),
        started_at=started_at,
        completed_at=completed_at,
    )
    normalized = normalize_job(job, make_line())

    assert normalized.duration_minutes is None
    assert normalized.started_at == started_at
    assert normalized.completed_at == completed_at
    assert normalized.suite == "multi-node-poc-accuracy-odd-day"
    assert normalized.kind == "multi-node"
    assert normalized.conditional is True


def test_normalize_jobs_preserves_order_and_applies_line(
    job_factory: JobFactory,
) -> None:
    line = make_line(conditional_jobs=("multi-node-poc-accuracy-odd-day",))
    jobs = [
        job_factory(job_id=1, name="nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)"),
        job_factory(job_id=2, name="build amd64-a3", labels=("ubuntu-24.04",)),
        job_factory(job_id=3, name="merge multi-arch manifest", labels=("ubuntu-24.04",)),
        job_factory(job_id=4, name=MULTI_NODE_ODD, labels=MULTI_NODE_LABELS),
        job_factory(job_id=5, name="check-all-jobs", labels=("ubuntu-latest",)),
    ]
    normalized = normalize_jobs(jobs, line)

    assert all(isinstance(item, NormalizedJob) for item in normalized)
    assert [item.job_id for item in normalized] == [1, 2, 3, 4, 5]
    assert [item.raw_name for item in normalized] == [job.name for job in jobs]
    assert [item.kind for item in normalized] == [
        "test",
        "build",
        "merge",
        "multi-node",
        "gate",
    ]
    assert [item.conditional for item in normalized] == [False, False, False, True, False]


def test_normalize_jobs_empty_list_returns_empty_list() -> None:
    assert normalize_jobs([], make_line()) == []


# --- excluded failure-analysis / recommendation jobs ------------------------


@pytest.mark.parametrize(
    "name",
    [
        "Analyze failure report",
        "pr-test-npu / Analyze failure report",
        "pr-test-npu / Analyze failure report / cross-reference failures with recommendations",
        "cross-reference failures with recommendations",
        "Recommend tests from coverage",
        "pr-test-npu / recommend-tests-from-coverage",
        "ANALYZE FAILURE REPORT",
        "pr-test-npu / Cross-Reference Failures With Recommendations",
        "recommend_tests_from_coverage",
    ],
)
def test_is_excluded_job_matches_real_analysis_and_recommendation_names(name: str) -> None:
    assert is_excluded_job(name) is True


@pytest.mark.parametrize(
    "name",
    [
        None,
        "",
        "check-all-jobs",
        "pr-test-npu / check-all-jobs",
        "pr-test-npu / pr-gate",
        "pr-test-npu / check-changes",
        "set-image-config",
        "build amd64-a3",
        "merge multi-arch manifest",
        "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
        "pr-test-npu / extra-a-test-npu",
        "recommendation-model-test-npu-a3",
    ],
)
def test_is_excluded_job_keeps_gate_build_config_and_ordinary_tests(
    name: str | None,
) -> None:
    assert is_excluded_job(name) is False


def test_filter_excluded_jobs_removes_only_excluded_and_preserves_order(
    job_factory: JobFactory,
) -> None:
    jobs = [
        job_factory(job_id=1, name="nightly-test-1-npu-a3"),
        job_factory(job_id=2, name="pr-test-npu / Analyze failure report"),
        job_factory(job_id=3, name="Recommend tests from coverage"),
        job_factory(job_id=4, name="pr-test-npu / check-all-jobs"),
        job_factory(job_id=5, name="build amd64-a3", labels=("ubuntu-24.04",)),
    ]
    normalized = normalize_jobs(jobs, make_line())

    filtered = filter_excluded_jobs(normalized)

    assert [item.job_id for item in filtered] == [1, 4, 5]
    assert [item.raw_name for item in filtered] == [job.name for job in (jobs[0], jobs[3], jobs[4])]
    assert [item.job_id for item in normalized] == [1, 2, 3, 4, 5]
