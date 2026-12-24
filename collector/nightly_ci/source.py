"""Fetch scheduled workflow runs and their jobs from GitHub Actions."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from collector.common.github import GitHubClient
from collector.common.timeutil import UTC, parse_utc
from collector.nightly_ci.config import LineConfig
from collector.nightly_ci.models import JobMeta, RunMeta

_SCHEDULE_EVENT = "schedule"


def fetch_line_runs(
    client: GitHubClient,
    line: LineConfig,
    since: datetime,
    until: datetime,
) -> list[RunMeta]:
    """Fetch scheduled runs for ``line`` created within ``[since, until]``.

    The runs endpoint is addressed with ``line.workflow_file`` (the bare
    workflow filename, which the Actions API accepts as ``workflow_id``) and
    every page is read through ``client.get_paginated``. The query is narrowed
    server-side to ``event=schedule`` runs created at/after ``since`` so real
    workflows with large PR histories (``pr-test.yml`` had 40,000 runs at
    smoke time) are not paged in full; the same event and the inclusive
    ``[since, until]`` window are re-checked locally. Only runs whose ``event``
    is ``"schedule"`` are kept; a run with a missing/invalid ``created_at`` or
    outside the window is dropped. Results are sorted by ``created_at``
    ascending. Client and timestamp-parse errors are not caught here; the
    caller handles them.
    """
    path = f"/repos/{line.repo}/actions/workflows/{line.workflow_file}/runs"
    records = client.get_paginated(
        path,
        params={"event": _SCHEDULE_EVENT, "created": f">={_iso_utc(since)}"},
    )

    selected: list[tuple[datetime, RunMeta]] = []
    for record in records:
        if record.get("event") != _SCHEDULE_EVENT:
            continue
        created_at = _optional_datetime(record.get("created_at"))
        if created_at is None or not (since <= created_at <= until):
            continue
        selected.append((created_at, _run_meta(line, record)))

    selected.sort(key=lambda item: item[0])
    return [run for _, run in selected]


def fetch_run_jobs(client: GitHubClient, line: LineConfig, run_id: int) -> list[JobMeta]:
    """Fetch latest-attempt jobs for ``run_id``, preserving the API order.

    ``filter=latest`` asks GitHub for the jobs of the run's latest attempt;
    every page is read through ``client.get_paginated``. Missing JSON fields
    map to ``None`` (and a missing ``labels`` list to ``()``). Client errors
    are not caught here.
    """
    path = f"/repos/{line.repo}/actions/runs/{run_id}/jobs"
    records = client.get_paginated(path, params={"filter": "latest"})
    return [_job_meta(line, run_id, record) for record in records]


def _run_meta(line: LineConfig, record: dict[str, Any]) -> RunMeta:
    return RunMeta(
        line_id=line.id,
        run_id=_optional_int(record.get("id")),
        run_number=_optional_int(record.get("run_number")),
        workflow_file=line.workflow_file,
        status=_optional_str(record.get("status")),
        conclusion=_optional_str(record.get("conclusion")),
        event=_optional_str(record.get("event")),
        created_at=_optional_datetime(record.get("created_at")),
        run_started_at=_optional_datetime(record.get("run_started_at")),
        updated_at=_optional_datetime(record.get("updated_at")),
        html_url=_optional_str(record.get("html_url")),
        head_sha=_optional_str(record.get("head_sha")),
        display_title=_optional_str(record.get("display_title")),
        run_attempt=_optional_int(record.get("run_attempt")),
    )


def _job_meta(line: LineConfig, run_id: int, record: dict[str, Any]) -> JobMeta:
    return JobMeta(
        line_id=line.id,
        run_id=run_id,
        job_id=_optional_int(record.get("id")),
        name=_optional_str(record.get("name")),
        status=_optional_str(record.get("status")),
        conclusion=_optional_str(record.get("conclusion")),
        created_at=_optional_datetime(record.get("created_at")),
        started_at=_optional_datetime(record.get("started_at")),
        completed_at=_optional_datetime(record.get("completed_at")),
        labels=_labels(record.get("labels")),
        runner_name=_optional_str(record.get("runner_name")),
        html_url=_optional_str(record.get("html_url")),
    )


def _optional_str(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _optional_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _optional_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return parse_utc(value)


def _labels(value: Any) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(label for label in value if isinstance(label, str))


def _iso_utc(value: datetime) -> str:
    """Format an aware datetime as an ISO 8601 UTC timestamp ending in ``Z``."""
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
