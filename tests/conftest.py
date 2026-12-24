"""Shared test fixtures and factory helpers."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from collector.common.timeutil import parse_utc
from collector.nightly_ci.models import JobMeta, NormalizedJob, RunMeta

DEFAULT_RUN_CREATED_AT = parse_utc("2026-12-22T16:06:06Z")
DEFAULT_RUN_STARTED_AT = parse_utc("2026-12-22T16:06:12Z")
DEFAULT_RUN_UPDATED_AT = parse_utc("2026-12-23T04:21:19Z")
DEFAULT_JOB_CREATED_AT = parse_utc("2026-12-22T16:06:09Z")
DEFAULT_JOB_STARTED_AT = parse_utc("2026-12-22T16:07:10Z")
DEFAULT_JOB_COMPLETED_AT = parse_utc("2026-12-22T17:45:00Z")
DEFAULT_RUN_ID = 51104596975
DEFAULT_JOB_ID = 14000000002
DEFAULT_JOB_NAME = "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)"
DEFAULT_RUN_URL = "https://github.com/sgl-project/sglang/actions/runs/51104596975"
DEFAULT_JOB_URL = (
    "https://github.com/sgl-project/sglang/actions/runs/51104596975/job/14000000002"
)


def make_run_meta(**overrides: Any) -> RunMeta:
    """Build a scheduled ``RunMeta`` with realistic defaults; override any field."""
    values: dict[str, Any] = {
        "line_id": "npu_nightly",
        "run_id": DEFAULT_RUN_ID,
        "run_number": 2276,
        "workflow_file": "nightly-test-npu.yml",
        "status": "completed",
        "conclusion": "success",
        "event": "schedule",
        "created_at": DEFAULT_RUN_CREATED_AT,
        "run_started_at": DEFAULT_RUN_STARTED_AT,
        "updated_at": DEFAULT_RUN_UPDATED_AT,
        "html_url": DEFAULT_RUN_URL,
        "head_sha": "c23de43b2f8a4c6d9e1a7b3c5d8e0f2a4b6c8d1e",
        "display_title": "Nightly Test (NPU)",
        "run_attempt": 1,
    }
    values.update(overrides)
    return RunMeta(**values)


def make_job_meta(**overrides: Any) -> JobMeta:
    """Build a completed test ``JobMeta`` with realistic defaults; override any field."""
    values: dict[str, Any] = {
        "line_id": "npu_nightly",
        "run_id": DEFAULT_RUN_ID,
        "job_id": DEFAULT_JOB_ID,
        "name": DEFAULT_JOB_NAME,
        "status": "completed",
        "conclusion": "success",
        "created_at": DEFAULT_JOB_CREATED_AT,
        "started_at": DEFAULT_JOB_STARTED_AT,
        "completed_at": DEFAULT_JOB_COMPLETED_AT,
        "labels": ("self-hosted", "linux-aarch64-a3-2-"),
        "runner_name": "linux-aarch64-a3-2-runner-01",
        "html_url": DEFAULT_JOB_URL,
    }
    values.update(overrides)
    return JobMeta(**values)


def make_normalized_job(**overrides: Any) -> NormalizedJob:
    """Build a normalized test job with realistic defaults; override any field."""
    values: dict[str, Any] = {
        "line_id": "npu_nightly",
        "run_id": DEFAULT_RUN_ID,
        "job_id": DEFAULT_JOB_ID,
        "raw_name": DEFAULT_JOB_NAME,
        "suite": "nightly-test-1-npu-a3",
        "partition": 0,
        "case": None,
        "kind": "test",
        "hardware": "a3",
        "conditional": False,
        "status": "completed",
        "conclusion": "success",
        "created_at": DEFAULT_JOB_CREATED_AT,
        "started_at": DEFAULT_JOB_STARTED_AT,
        "completed_at": DEFAULT_JOB_COMPLETED_AT,
        "labels": ("self-hosted", "linux-aarch64-a3-2-"),
        "runner_name": "linux-aarch64-a3-2-runner-01",
        "html_url": DEFAULT_JOB_URL,
        "duration_minutes": 97.83,
        "tests_passed": None,
        "tests_total": None,
        "tests": (),
        "failed_files": (),
        "parse_warnings": (),
    }
    values.update(overrides)
    return NormalizedJob(**values)


@pytest.fixture
def run_factory() -> Callable[..., RunMeta]:
    """Return a factory for scheduled ``RunMeta`` objects."""
    return make_run_meta


@pytest.fixture
def job_factory() -> Callable[..., JobMeta]:
    """Return a factory for ``JobMeta`` objects."""
    return make_job_meta


@pytest.fixture
def normalized_job_factory() -> Callable[..., NormalizedJob]:
    """Return a factory for ``NormalizedJob`` objects."""
    return make_normalized_job
