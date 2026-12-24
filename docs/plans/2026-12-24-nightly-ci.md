# Nightly CI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the NPU/NVIDIA Nightly CI page end-to-end with a local-first static pipeline: collect six overnight lines from GitHub Actions (NPU nightly, NPU nightly-PR, NPU image build, NVIDIA PR/nightly/weekly), normalize jobs and logs, emit 7d/14d JSON snapshots, and render an English static page.

**Architecture:** Python collectors (`collector/`) fetch scheduled runs/jobs/logs with cache, normalize nested/partitioned/multi-node/build jobs, parse Test Summary/TIMINGS/FAILED, compute health/daily/matrix with a run-slot schedule model, and write schema-checked JSON to `site/api/nightly-ci/`. Jinja2 renders `web/` into `site/`; vanilla ES modules + local Chart.js read the JSON. No backend, no Node build, no AI/failure-analysis features.

**Tech Stack:** Python 3.12, `requests`, `PyYAML`, `croniter`, `Jinja2`, `pytest`; vanilla ES modules + vendored Chart.js 4.6.3; GitHub REST API via `gh`/token.

**Spec:** [docs/specs/002-nightly-ci/spec.md](../specs/002-nightly-ci/spec.md) · Decisions: [05-decisions.md](../design/05-decisions.md) · Contract: [02-data-contracts.md](../design/02-data-contracts.md) · Design: [01-architecture.md](../design/01-architecture.md)

> **实施状态（2026-12-24）：** Tasks 1–14 已实现并评审通过（提交 `e1ce100..5666ad2`；进度见 SDD ledger）；Task 15 真机冒烟、文档与验收证据已完成（真机发现并修复 3 个缺陷：`8619881`、`a1b6222`、`a9373f0`）；随后完成最终全分支评审批次修复（`fb055e5` + 文档提交：slot coverage、排除分析/推荐 job、持续失败标记、`log_available`/`log_parsed`、解析隔离、job 计数未知态、0644、打包/`pythonpath`；更正后的真实数字见 [docs/design/04-review-log.md](../design/04-review-log.md) §3.9 与 `.superpowers/sdd/2026-12-24-nightly-ci/final-fix-report.md`）。下方复选框保留为原计划步骤记录，Task 15 已勾选；完整 14 天**全量日志**回填与生产部署后置（见 review log §3.7/§3.9）。
>
> **历史计划说明（2026-12-24 后续修订）**：本计划编写时 Nightly CI 包含 NPU 3 条 + NVIDIA 3 条线路（6 条）。用户当日新标准（根 `AGENTS.md`）要求 NPU 看板只展示 NPU 线路；NVIDIA 对比线已从配置、采集、契约与页面移除，当前为 NPU 3 条（`npu_nightly`、`npu_nightly_pr`、`npu_image`）。下文出现的 6 线路/`nv_*`/NVIDIA 内容均为原计划历史记录，保留不改写；当前状态见 `README.md`、`HANDOFF.md` 与 spec。

## Global Constraints

- Repo root = current workspace; `git init` here; keep existing docs/research files untouched.
- Python 3.12; dependencies limited to `requests`, `PyYAML`, `croniter`, `Jinja2`, `pytest` (dev). No Node runtime dependency for the site; Node may be used only for the optional JS render tests.
- Static JSON is the only page input; never fabricate missing values (`null`/`—`), never coerce missing to `0`.
- UTC storage; `Asia/Shanghai` date grouping and default display; all run/job timestamps ISO 8601 with UTC.
- Nightly lines: `npu_nightly` (nightly-test-npu), `npu_nightly_pr` (nightly-pr-test-npu), `npu_image` (release-docker-npu-nightly, `image_build`), `nv_pr` (pr-test), `nv_nightly` (nightly-test-nvidia), `nv_weekly` (weekly-test-nvidia).
- Only `event=schedule` counts for health/trend/latest; `pull_request` and `workflow_dispatch` excluded; `latest` = latest scheduled valid run.
- Run-slot model: expected slots from cron + tz; grace default 240 min; multi-run/day per-run pass-rate + daily aggregate; `slot_coverage` surfaces expected/met/missed/pending slots (a multi-slot line can be missed on a day that has a run) without overwriting matrix run outcomes; conditional jobs are `conditional` when absent on a valid-run day, while a missed line slot still shows `missing`; cross-day run = running, daily attributed to start date.
- `image_build` line: build/merge jobs only; no tests; not part of test pass-rate/trend; independent line.
- Windows 7/14; backfill 14 days; file-level TIMINGS covers recent 7 days + all failed jobs; job-level logs cached (no large logs in git), concurrency ≤3, timeouts/retries, partial failures become warnings.
- English UI; static snapshot / Updated / empty / error / degraded / 404 / local assets; Copy/CSV/GitHub Status/timezone switch/30d deferred.
- No AI/failure analysis/CI Monitor/`Analyze failure report`/`failure_report`; no changes to upstream repo or AMD mirror.
- `data/` and `site/` are gitignored generated output; commit sources, config, tests, vendor and docs.
- Each task: tests first → run fail → implement → run pass → commit. Do not claim completion without command output.

## Review Focus

1. **Event contamination / late slots**: a `pull_request` or `workflow_dispatch` run must never affect health/trend/latest; a late schedule run outside grace is not `met` but still appears in daily counts. Tests: Task 4 (event/source), Task 8 (slot_state), Task 9 (summary), Task 10 (matrix).
2. **Multi-run days & cross-midnight**: two runs on one Shanghai date, and a run starting 16:00 UTC (next local day) must aggregate and attribute correctly; cross-day running must show `running`. Tests: Task 8 (slots/local dates), Task 9 (daily/summary), Task 10 (matrix).
3. **Conditional/multi-node jobs**: odd/even-day, dataset rotation, `job_filter` jobs must not become `missing`; multi-node case names and partition jobs must aggregate without duplicate counts. Tests: Task 5 (normalize), Task 10 (matrix).
4. **Log heterogeneity**: missing/truncated logs, Test Summary vs TIMINGS mismatch, `exit code 137`, malformed TIMINGS lines, build/gate jobs with no logs — all must degrade to `null`/warning, never 0 or fabricated pass. Tests: Task 6 (logparse), Task 7 (selection/cache), Task 12 (service).
5. **Build line and NV lines**: `release-docker-npu-nightly` PR-path runs are excluded; build/merge failures count for the build line only; NV lines with unseen job/log shapes must not break the page. Tests: Task 4/5 (source/normalize), Task 9/10 (summary/matrix), Task 12 (service), Task 14 (real smoke).
6. **Review-fix invariants**: excluded failure-analysis/recommendation jobs never enter any output; real missed slots surface via `slot_coverage` (card/daily/matrix top-level) without overwriting matrix cells; persistent-failure rows are computed from fail cells; `log_available` and `log_parsed` are distinct; one pathological log cannot abort collection; a failed job-list fetch renders `—` job counts, never 0. Tests: Tasks 5/6/9/10/11/12/13/14 + final-fix unit/contract/JS/e2e tests.

---

## File Map

| Path | Responsibility |
|---|---|
| `pyproject.toml`, `.gitignore` | Project metadata, dependencies, pytest config, generated-output ignores |
| `config/nightly_ci.yml`, `config/app.yml` | Lines/slots/events/grace/windows; site title/nav/base path |
| `collector/common/timeutil.py` | UTC parse, Asia/Shanghai local date, window dates |
| `collector/common/github.py` | Token resolve, paginated GET, retries/rate-limit, job-log download |
| `collector/nightly_ci/models.py` | `RunMeta`, `JobMeta`, `NormalizedJob`, log result dataclasses |
| `collector/nightly_ci/config.py` | YAML load + validation (`LineConfig`, `NightlyConfig`) |
| `collector/nightly_ci/source.py` | Fetch scheduled runs/jobs for a line |
| `collector/nightly_ci/normalize.py` | Job name → suite/partition/case/kind/hardware/conditional |
| `collector/nightly_ci/logparse.py` | Test Summary/TIMINGS/FAILED parser |
| `collector/nightly_ci/logs.py` | Log selection, fetch with cache + thread pool, errors |
| `collector/nightly_ci/schedule.py` | Expected slots, slot state, expected local dates |
| `collector/nightly_ci/aggregate.py` | Run outcome/validity, line summary, daily entries |
| `collector/nightly_ci/matrix.py` | Suite/build job × date status matrix |
| `collector/nightly_ci/export.py` | Run detail/status documents, atomic JSON writes |
| `collector/nightly_ci/service.py` | Orchestrates collection, caching, parsing, export |
| `collector/cli.py` | `python -m collector.cli collect nightly-ci` |
| `web/templates/`, `web/static/`, `scripts/build_site.py` | Static site shell + Nightly page + local Chart.js |
| `tests/` | Unit, contract, JS, e2e fixtures/tests |
| `README.md` | Setup/run/backfill/preview/test commands |

---

### Task 1: Scaffold and time utilities

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `collector/__init__.py`, `collector/common/__init__.py`, `collector/common/timeutil.py`
- Test: `tests/unit/common/test_timeutil.py`

**Interfaces:**
- Produces: `UTC`, `SHANGHAI`; `parse_utc(value: str) -> datetime`; `local_date(dt: datetime, tz: ZoneInfo) -> date`; `window_dates(end_date: date, days: int) -> list[date]` (ascending, inclusive); `date_str(d: date) -> str`.

- [ ] **Step 1: Create metadata and git repo**
  - `pyproject.toml`: `requires-python = ">=3.12"`, dependencies `requests>=2.32,<3`, `PyYAML>=6.0,<7`, `croniter>=2.0,<7`, `Jinja2>=3.1,<4`; dev `pytest>=8`; pytest `testpaths=["tests"]`.
  - `.gitignore`: `data/`, `site/`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `*.pyc`.
  - Run: `git init && git add pyproject.toml .gitignore`.
- [ ] **Step 2: Write failing tests** in `tests/unit/common/test_timeutil.py`:
  - `parse_utc("2026-12-23T16:05:00Z") == datetime(2026,12,23,16,5,tzinfo=timezone.utc)`.
  - `local_date(parse_utc("2026-12-23T16:05:00Z"), SHANGHAI) == date(2026,12,24)`; `...15:59:00Z... == date(2026,12,23)`.
  - `window_dates(date(2026,12,24), 7)[0] == date(2026,12,18)` and `[-1] == date(2026,12,24)`; length 14 for 14.
  - `date_str(date(2026,12,24)) == "2026-12-24"`.
- [ ] **Step 3: Run** `python3 -m pytest tests/unit/common/test_timeutil.py -q` → FAIL (`ModuleNotFoundError`).
- [ ] **Step 4: Implement** `collector/common/timeutil.py` with the exact signatures above; parse `Z` as UTC; use `zoneinfo.ZoneInfo`.
- [ ] **Step 5: Run** same test → PASS; run `python3 -m pytest -q`.
- [ ] **Step 6: Commit** `git add ... && git commit -m "chore: bootstrap project and time utilities"`.

### Task 2: Nightly config

**Files:**
- Create: `config/nightly_ci.yml`, `collector/nightly_ci/__init__.py`, `collector/nightly_ci/config.py`
- Test: `tests/unit/nightly_ci/test_config.py`

**Interfaces:**
- Produces: `SlotConfig(cron: str, tz: str, grace_minutes: int)`; `LineConfig(id, label, vendor, kind, repo, workflow_file, expected_slots: tuple[SlotConfig,...], conditional_jobs: tuple[str,...], enabled: bool=True)`; `NightlyConfig(timezone, windows, backfill_days, file_level_recent_days, log_max_workers, lines)`; `NightlyConfig.line(id) -> LineConfig`; `load_config(path: Path) -> NightlyConfig`.

- [ ] **Step 1: Write YAML** with exact values: `timezone: Asia/Shanghai`; `grace_minutes: 240`; `windows: [7, 14]`; `backfill_days: 14`; `file_level_recent_days: 7`; `log_max_workers: 3`; six lines: `npu_nightly` (`0 16 * * *` UTC, test), `npu_nightly_pr` (`0 8,20 * * *` UTC, test), `npu_image` (`0 14 * * *` UTC, image_build), `nv_pr` (`0 11,23 * * *` UTC, test), `nv_nightly` (`0 14 */2 * *` UTC, test), `nv_weekly` (`0 0 * * 0` UTC, test). `conditional_jobs` for odd/even multi-node suites.
- [ ] **Step 2: Write failing tests**: loading repo config yields 6 line ids, kinds/labels/slots, `npu_image.kind == "image_build"`, `windows == (7,14)`, `backfill_days == 14`, `file_level_recent_days == 7`; unknown kind/duplicate id/missing lines raise `ValueError`.
- [ ] **Step 3: Run** `python3 -m pytest tests/unit/nightly_ci/test_config.py -q` → FAIL.
- [ ] **Step 4: Implement** dataclasses + `load_config` with validation; missing `expected_slots` or non-test/build line raises.
- [ ] **Step 5: Run** tests → PASS; commit.

### Task 3: GitHub client

**Files:**
- Create: `collector/common/github.py`
- Test: `tests/unit/common/test_github.py`

**Interfaces:**
- Produces: `GitHubAuthError`, `GitHubApiError`; `resolve_token(env=None) -> str`; `GitHubClient(token, session=None, base_url="https://api.github.com", timeout=30.0, max_retries=3, sleep=time.sleep)` with `get_json(path, params=None)`, `get_paginated(path, params=None, per_page=100) -> list[dict]`, `download_job_log(repo, job_id) -> str`.

- [ ] **Step 1: Write failing tests** with a fake `requests.Session`:
  - auth header `Authorization: Bearer <token>`; `get_json("/repos/x/y/actions/runs")` returns parsed JSON.
  - `resolve_token` prefers `GITHUB_TOKEN`, then `GH_TOKEN`, then `gh auth token`; missing → `GitHubAuthError`.
  - pagination follows `Link: <...>; rel="next"` (or increments page when no Link) and concatenates `items`; does not duplicate.
  - retry on 502 then 200 (sleep called once), 403 with `Retry-After`, and 429; after max retries raises `GitHubApiError`; 404 raises immediately without retry.
  - `download_job_log("sgl-project/sglang", 123)` hits `/repos/sgl-project/sglang/actions/jobs/123/logs`, follows redirects, returns UTF-8 text; 403 raises.
- [ ] **Step 2: Run** `python3 -m pytest tests/unit/common/test_github.py -q` → FAIL.
- [ ] **Step 3: Implement** `requests.Session` injection, timeout, retry/backoff, rate-limit headers, token resolution (never log token). `download_job_log` uses `Accept: application/vnd.github+json` and `allow_redirects=True`.
- [ ] **Step 4: Run** tests → PASS; commit `feat: add GitHub API client`.

### Task 4: Run/job source and models

**Files:**
- Create: `collector/nightly_ci/models.py`, `collector/nightly_ci/source.py`
- Test: `tests/unit/nightly_ci/test_source.py`, `tests/fixtures/github/runs_npu_nightly.json`, `jobs_npu_nightly.json`, `tests/conftest.py` (factory helpers if useful)

**Interfaces:**
- Produces: `RunMeta(line_id, run_id, run_number, workflow_file, status, conclusion, event, created_at, run_started_at, updated_at, html_url, head_sha, display_title, run_attempt)`; `JobMeta(line_id, run_id, job_id, name, status, conclusion, created_at, started_at, completed_at, labels, runner_name, html_url)`; `fetch_line_runs(client, line, since, until) -> list[RunMeta]`; `fetch_run_jobs(client, line, run_id) -> list[JobMeta]`.

- [ ] **Step 1: Write fixture JSON** with minimal GitHub-shaped objects for runs (one schedule in range, one schedule old, one `pull_request`, one `workflow_dispatch`) and jobs (nested/partitioned/multi-node/build/gate names; all required fields).
- [ ] **Step 2: Write failing tests**: only `event=="schedule"` and `since <= created_at <= until` returned, sorted ascending; API path uses workflow filename from `line.workflow_file`; jobs endpoint uses `filter=latest`; pagination; timestamp parsing; labels list → tuple.
- [ ] **Step 3: Run** `python3 -m pytest tests/unit/nightly_ci/test_source.py -q` → FAIL.
- [ ] **Step 4: Implement** dataclasses and fetch functions; catch no exceptions here (service handles); map missing fields to `None`.
- [ ] **Step 5: Run** tests → PASS; commit.

### Task 5: Job normalization

**Files:**
- Create: `collector/nightly_ci/normalize.py`
- Test: `tests/unit/nightly_ci/test_normalize.py` (fixtures use `JobMeta` + `LineConfig`)

**Interfaces:**
- Produces: `NormalizedJob` (in `models.py`; fields: `raw_name`, `suite`, `partition`, `case`, `kind`, `hardware`, `conditional`, plus `JobMeta` fields and default parse fields `tests_passed=None`, `tests_total=None`, `tests=()`, `failed_files=()`, `parse_warnings=()`); `normalize_job(job, line) -> NormalizedJob`; `normalize_jobs(jobs, line) -> list[NormalizedJob]`; `is_matrix_kind(kind) -> bool`; `duration_minutes(started_at, completed_at) -> float|None`.

- [ ] **Step 1: Write failing tests**:
  - `nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)` → suite `nightly-test-1-npu-a3`, partition 0, kind test, hardware a3.
  - `pr-test-npu / extra-b-test-1-npu-a3 / extra-b-test-1-npu-a3 (1)` → suite `extra-b-test-1-npu-a3`, partition 1.
  - `multi-node-poc (deepseek_v4_flash_..., 1, 1, 1, test/... / case)` → suite `multi-node-poc`, case first arg, kind multi-node.
  - `multi-node-poc-accuracy-odd-day` with/without args → kind multi-node, conditional true; `even-day` conditional true.
  - `build amd64-a3` / `build arm64-950` / `merge multi-arch manifest` → build/merge, hardware a3/950/None.
  - `set-image-config`, `check-all-jobs`, `sgl-router-build-aarch64 / Restore sgl-router`, `pr-test-npu / pr-gate`, `Analyze failure report` → gate/config/other; `is_matrix_kind` false.
  - Unknown name → `kind="other"`, original `raw_name` preserved; duration calculation; None timestamps.
- [ ] **Step 2: Run** `python3 -m pytest tests/unit/nightly_ci/test_normalize.py -q` → FAIL.
- [ ] **Step 3: Implement** pure normalization; suite = last `/` segment stripped of partition; multi-node prefix parsed before ` (`; kind by patterns; hardware regex; conditional via `fnmatch` against `line.conditional_jobs`.
- [ ] **Step 4: Run** tests → PASS; commit `feat: normalize nightly jobs`.

### Task 6: Log parsing

**Files:**
- Create: `collector/nightly_ci/logparse.py`, `tests/fixtures/logs/npu_success.txt`, `npu_failed.txt`
- Test: `tests/unit/nightly_ci/test_logparse.py`

**Interfaces:**
- Produces: `TestFileResult(file, passed, elapsed)`, `FailedFile(file, exit_code, timeout_seconds)` (in `models.py`); `LogParseResult(tests_summary, tests, failed_files, warnings)`; `parse_log(text: str) -> LogParseResult`; `repo_relative_path(path: str) -> str`.

- [ ] **Step 1: Create small real-derived fixtures** (trim to representative lines; never commit full multi-MB logs): success (`Test Summary: 30/30 passed`, `Begin (0/29)`…`(29/29)`, TIMINGS with 30 lines/29 lines mismatch sample), failed (`Test Summary: 9/10 passed`, one `passed=false` TIMINGS line, `✗ FAILED: /__w/sglang/sglang/test/... returned exit code 137`, summary block).
- [ ] **Step 2: Write failing tests**:
  - success → `tests_summary==(30,30)`, tests parsed with relative paths; mismatch remains, warning recorded.
  - failed → `tests_summary==(9,10)`, failed file exit code 137, no classification.
  - no markers → `None`, empty lists; malformed TIMINGS JSON → warning + other lines parsed; CRLF/timestamp prefix handled; `Begin` never used as total; duplicate failed entries deduped.
  - timeout marker `✗ TIMEOUT: <file> after 1800 seconds` → `timeout_seconds=1800`; `repo_relative_path("/__w/sglang/sglang/test/a.py") == "test/a.py"`.
- [ ] **Step 3: Run** `python3 -m pytest tests/unit/nightly_ci/test_logparse.py -q` → FAIL.
- [ ] **Step 4: Implement** prefix stripping, regexes, block parsing, last summary wins, warnings.
- [ ] **Step 5: Run** tests → PASS; commit.

### Task 7: Log selection, fetching, caching

**Files:**
- Create: `collector/nightly_ci/logs.py`
- Test: `tests/unit/nightly_ci/test_logs.py`

**Interfaces:**
- Produces: `LogStore(root: Path)` with `path(job_id)`, `read(job_id) -> str|None`, `write(job_id, text) -> Path`; `should_fetch_log(job, run, now, recent_days, tz) -> bool`; `fetch_logs(client, line, jobs, runs_by_id, store, now, recent_days, tz, max_workers=3) -> LogFetchResult(logs: dict[int,str], errors: dict[int,str], fetched: list[int], cached: list[int])`.

- [ ] **Step 1: Write failing tests**:
  - recent success test job → True; old success → False; old failed (`failure`/`timed_out`) → True; gate/build/merge → False; skipped/cancelled → False; recent boundary 7 days inclusive.
  - `fetch_logs` with fake client: downloads only selected jobs; writes/reads cache; cached job not re-downloaded; exception becomes `errors[job_id]` and other jobs continue; max_workers=1 deterministic; `fetched`/`cached` lists correct.
- [ ] **Step 2: Run** `python3 -m pytest tests/unit/nightly_ci/test_logs.py -q` → FAIL.
- [ ] **Step 3: Implement** `ThreadPoolExecutor` with `max_workers`; errors captured; repo from `line.repo`; job id as cache key; paths under `store.root`.
- [ ] **Step 4: Run** tests → PASS; commit.

### Task 8: Schedule slots and states

**Files:**
- Create: `collector/nightly_ci/schedule.py`
- Test: `tests/unit/nightly_ci/test_schedule.py`

**Interfaces:**
- Produces: `Slot(line_id, scheduled_at, local_date, grace_minutes)`; `iter_slots(line, since, until, tz) -> list[Slot]`; `slot_state(slot, valid_runs, now) -> "met"|"missed"|"pending"`; `expected_local_dates(line, start_date, end_date, tz) -> list[date]`; `SLOT_EARLY_TOLERANCE_MINUTES = 5`.

- [ ] **Step 1: Write failing tests** (fixed clocks):
  - `npu_nightly` over 2026-12-22T00:00Z..2026-12-25T00:00Z → slots 16:00Z on 22/23/24; local dates 23/24/25.
  - `npu_nightly_pr` → 08:00Z/20:00Z; `nv_nightly` → every 2nd day 14:00Z; `nv_weekly` → Sunday 00:00Z; `npu_image` → 14:00Z local 22:00 same day.
  - slot met when run created within `[slot-5m, slot+grace]`; missed after `now > slot+grace` with no run; pending before due; a run 5h late does not count as met.
  - `expected_local_dates` for weekly/nightly line.
- [ ] **Step 2: Run** `python3 -m pytest tests/unit/nightly_ci/test_schedule.py -q` → FAIL.
- [ ] **Step 3: Implement** croniter over UTC slots, convert to local date; avoid naive datetimes; cap iteration to range.
- [ ] **Step 4: Run** tests → PASS; commit.

### Task 9: Health and daily aggregation

**Files:**
- Create: `collector/nightly_ci/aggregate.py`
- Test: `tests/unit/nightly_ci/test_aggregate.py`

**Interfaces:**
- Produces: `run_outcome(run) -> "pass"|"fail"|"other"|"running"`; `is_valid_run(line, run, jobs) -> bool`; `line_summary(line, runs, jobs_by_run, dates, now, tz) -> dict`; `build_health(lines, runs_by_line, jobs_by_run, dates, now, tz) -> {"summary": {...}, "daily": [...]}`; `daily_entry(date, line, runs, jobs_by_run, now, tz) -> dict`.

- [ ] **Step 1: Write failing tests**:
  - `run_outcome`: success→pass; failure/timed_out/startup_failure→fail; cancelled/skipped/neutral/action_required→other; completed None→other; queued/in_progress→running.
  - validity: all-skipped test run invalid; test job success/failure valid; build/merge terminal valid for image_build; in-progress with test/build job valid (for running state); pure gate/config invalid.
  - summary: 3 completed (2 pass, 1 fail) + 1 in-progress → pass_rate 66.7, latest = in-progress run, streak from last completed; cancelled excluded from pass_rate denominator; build line pass_rate from build runs, no tests; window dates filter.
  - daily: two runs same local date aggregate counts; Shanghai 16:05Z run lands next day; tests_passed/total sums only jobs with parse values; `tests_known_jobs`/`tests_unknown_jobs`; build line test fields `None`; ongoing flags.
- [ ] **Step 2: Run** `python3 -m pytest tests/unit/nightly_ci/test_aggregate.py -q` → FAIL.
- [ ] **Step 3: Implement** pure functions; summary fields match contract names (`total_runs`, `passed`, `failed`, `other`, `in_progress`, `pass_rate`, `latest`, `streak`); daily entries include `runs`, counts.
- [ ] **Step 4: Run** tests → PASS; commit.

### Task 10: Job status matrix

**Files:**
- Create: `collector/nightly_ci/matrix.py`
- Test: `tests/unit/nightly_ci/test_matrix.py`

**Interfaces:**
- Produces: `build_job_status_matrix(lines, runs_by_line, jobs_by_run, dates, now, tz) -> dict` with `columns` (ISO date strings ascending), `window_days`, `rows` (`line_id`, `suite`, `case`, `kind`, `hardware`, `conditional`, `cells`: `date`, `state`, `run_ids`, `job_ids`, `tests_passed`, `tests_total`).

- [ ] **Step 1: Write failing tests**:
  - partitions aggregate to one suite row; multi-node case rows preserved; build/merge rows on `npu_image`.
  - states: `not_scheduled` on non-slot date (e.g., weekly Monday); `missing` on expected date with missed slot; `conditional` for odd/even job absent on run date; `pass`/`fail`/`skip`/`running`; two runs same day any fail → fail; `run_ids` all; `tests_passed/total` aggregate with unknowns null; gate/config rows excluded.
- [ ] **Step 2: Run** `python3 -m pytest tests/unit/nightly_ci/test_matrix.py -q` → FAIL.
- [ ] **Step 3: Implement** row grouping key `(line_id, suite, case)`, conditional via line patterns, slot expectations via Task 8, valid runs via Task 9; state priority documented in code.
- [ ] **Step 4: Run** tests → PASS; commit.

### Task 11: Run detail and JSON export

**Files:**
- Create: `collector/nightly_ci/export.py`
- Test: `tests/unit/nightly_ci/test_export.py`, `tests/contract/test_nightly_contract.py`

**Interfaces:**
- Produces: `workflow_meta(line, config) -> dict`; `run_detail_document(run, jobs, generated_at) -> dict`; `status_document(days, generated_at, config, workflows, health, matrix, coverage, warnings, degraded) -> dict`; `write_json(path, data)` (atomic temp+replace); `write_status_files(site_dir, generated_at, config, health_by_window, matrix_by_window, run_details, coverage, warnings, degraded)`.

- [ ] **Step 1: Write failing tests**:
  - `workflow_meta` has label/vendor/kind/workflow_file/html_url/expected_slots/events; `npu_image.kind=="image_build"`.
  - `status_document` top-level keys match contract: `schema_version`, `generated_at`, `timezone`, `source`, `degraded`, `warnings`, `days`, `workflows`, `health`, `job_status_matrix`, `jobs_detail_coverage`, `config`.
  - `run_detail_document` includes all jobs with tests/failed_files/parse_warnings; build jobs tests null.
  - `write_json` writes valid UTF-8 JSON and leaves existing file intact if serialization fails; `write_status_files` writes `status-days-7.json`, `status-days-14.json`, `runs/<id>.json`.
- [ ] **Step 2: Run** `python3 -m pytest tests/unit/nightly_ci/test_export.py -q` → FAIL.
- [ ] **Step 3: Implement** serialization; use `json.dumps(..., ensure_ascii=False, indent=2)`; atomic write; contract test checks required keys/enums.
- [ ] **Step 4: Run** tests → PASS; commit.

### Task 12: Collection service and CLI

**Files:**
- Create: `collector/nightly_ci/service.py`, `collector/cli.py`
- Test: `tests/unit/nightly_ci/test_service.py`, `tests/unit/test_cli.py`

**Interfaces:**
- Produces: `collect_nightly(client, config, site_dir, data_dir, now, backfill_days=None, max_workers=None) -> CollectSummary`; `CollectSummary` fields (`lines`, `runs`, `jobs`, `logs_fetched`, `logs_cached`, `log_errors`, `warnings`, `degraded`, `windows`); CLI parser (`collect nightly-ci --site --data --config --days --now --max-workers`).

- [ ] **Step 1: Write failing service test** with fake client and fixture runs/jobs/logs:
  - collects only schedule runs; excludes PR/dispatch; parses logs; writes 7/14 status + run details; PR-triggered nightly run absent; build line has no tests and PR trigger excluded; `npu_nightly` run at 16:05Z is under next Shanghai date; cached log reused on second call (fake client call count unchanged); log failure recorded warning and `degraded=true` with job conclusion still present; `jobs_detail_coverage` counts.
- [ ] **Step 2: Run** `python3 -m pytest tests/unit/nightly_ci/test_service.py -q` → FAIL.
- [ ] **Step 3: Implement** service orchestration (since = local midnight of backfill-start converted to UTC; until = now; per-line try/except; logs selection; parse attach; matrix/health; export). Add CLI with token resolution and summary print; exit 0 on success with warnings, 1 on fatal.
- [ ] **Step 4: Write failing CLI test**: `build_parser` default/override args; monkeypatched `collect_nightly` returns summary; `main([...]) == 0`; missing token error path returns 1.
- [ ] **Step 5: Run** `python3 -m pytest tests/unit/nightly_ci/test_service.py tests/unit/test_cli.py -q` → PASS; full `pytest -q`.
- [ ] **Step 6: Commit** `feat: collect and export Nightly CI data`.

### Task 13: Static site shell and build script

**Files:**
- Create: `config/app.yml`, `scripts/build_site.py`, `web/templates/base.html`, `nightly-ci.html`, `404.html`, `web/static/css/app.css`, `web/static/js/app.js`, `web/static/js/nightly.js`（最小占位，Task 14 替换）, `web/static/vendor/chart.umd.min.js`, `web/static/vendor/Chart.js.LICENSE.md`
- Test: `tests/unit/test_build_site.py`

**Interfaces:**
- Produces: `build_site(web_dir, site_dir, config) -> None`; CLI `python3 scripts/build_site.py`; `config/app.yml` (`site_title`, `base_path`, `default_window_days`, `pages`).
- Vendor Chart.js 4.6.3: extract `package/dist/chart.umd.min.js` from `https://registry.npmjs.org/chart.js/-/chart.js-4.6.3.tgz`; record version/license; no CDN URLs in HTML.

- [ ] **Step 1: Write failing test**: build into tmp; assert `nightly-ci/index.html`, `index.html` redirect, `404.html`, `static/css/app.css`, `static/js/nightly.js`, `static/vendor/chart.umd.min.js`; HTML has `<title>SGLang CI · Ascend NPU</title>`, nav label `Nightly CI`, no `cdn.jsdelivr`/`unpkg`; `window.APP_CONFIG` contains base path/default window.
- [ ] **Step 2: Run** `python3 -m pytest tests/unit/test_build_site.py -q` → FAIL.
- [ ] **Step 3: Implement** templates + build script (Jinja2 StrictUndefined, copy `web/static` recursively, render 404, root redirect); vendor Chart.js; CSS shell (header/nav/cards/table/badge/empty/error states, responsive).
- [ ] **Step 4: Run** tests → PASS; commit `feat: static site shell`.

### Task 14: Nightly page rendering and interactivity

**Files:**
- Create: `web/static/js/nightly-render.js`; Modify: `web/static/js/nightly.js`（替换占位）; update `web/templates/nightly-ci.html`; `web/static/css/app.css`
- Test: `tests/js/nightly-render.test.mjs`; e2e `tests/e2e/test_site_and_data.py`

**Interfaces:**
- `nightly-render.js` pure functions (ES module): `escapeHtml`, `statusBadge(state)`, `formatDuration`, `formatPercent`, `renderLineCards(summary)`, `renderDailyTable(status)`, `renderRunJobs(runDetail)`, `renderMatrix(matrix)`, `trendSeries(status)`, `applyFilters(rows, filters)`.
- `nightly.js`: fetch `/api/nightly-ci/status-days-${days}.json` based on `window.APP_CONFIG`; render cards/daily/trend/test results/matrix; window switch; line selector; hardware filter; only-failed toggle; auto-select latest run; fetch `runs/<id>.json`; show failed files/exit codes; show explanation section (lines, event filter, slots/grace, windows, timezone, pass-rate definition, build-line rule, log source/missing); Chart.js local; loading/error/empty/degraded/static snapshot; no external scripts.

- [ ] **Step 1: Write failing JS tests** with fixture status doc: badges for good/warn/bad/running/unknown/not_scheduled/missed/conditional; line labels and `Image build` distinction; daily table dates; job row shows `—` for null tests and failed files/exit codes; matrix renders conditional/missing; trend series excludes image line; `applyFilters` filters hardware/only-failed; escapeHtml escapes `<>&`.
- [ ] **Step 2: Run** `node --test tests/js/nightly-render.test.mjs` → FAIL (Node is dev-only).
- [ ] **Step 3: Implement** pure render functions; page DOM wiring; Chart.js pass-rate chart for test lines; run detail loading; window switch; auto-select latest scheduled run; error states.
- [ ] **Step 4: Run** `node --test tests/js/nightly-render.test.mjs` → PASS; `python3 -m pytest -q`.
- [ ] **Step 5: Add e2e** `tests/e2e/test_site_and_data.py`: build site + write fixture status JSON under `site/api/nightly-ci/`; start `http.server` on port 0 in subprocess; GET `/nightly-ci/`, `/api/nightly-ci/status-days-7.json`, `/static/vendor/chart.umd.min.js` → 200; page contains expected scripts; stop server. Run → PASS.
- [ ] **Step 6: Commit** `feat: render Nightly CI dashboard`.

### Task 15: Real-data smoke, docs, acceptance evidence

**Files:**
- Create: `README.md`; update `HANDOFF.md` (current state + decisions link), `docs/design/04-review-log.md` or a new acceptance section; optionally `docs/plans/2026-12-24-nightly-ci.md` checkboxes.
- No product logic changes unless defects found (then fix with tests).

- [x] **Step 1:** `python3 -m collector.cli collect nightly-ci --site site --data data --days 2` using local `gh` token; confirm `site/api/nightly-ci/status-days-7.json` and `runs/*.json`; inspect 6 lines, event filter, build line, warnings.
- [x] **Step 2:** `python3 scripts/build_site.py`; `python3 -m http.server 8000 --directory site`; open `http://127.0.0.1:8000/nightly-ci/`; verify English UI, line cards, window toggle, run selector/detail, matrix, no console errors, static snapshot/Updated, empty/error states.
- [x] **Step 3:** Full 14-day backfill `python3 -m collector.cli collect nightly-ci --site site --data data` (cache reuses logs); verify 7/14 window counts and `jobs_detail_coverage`; record elapsed time/log warnings.
- [x] **Step 4:** NV real sample: verify NV three lines collect and render; if job/log shape differs, record unknown states (no crash) and add fixture/notes; do not fake NV results.
- [x] **Step 5:** `python3 -m pytest -q` and `node --test tests/js/nightly-render.test.mjs` all pass; update README with exact commands and `HANDOFF.md` with status; commit `docs: add Nightly CI runbook and acceptance evidence`.
- [x] **Step 6:** Acceptance checklist: all AC in `002-nightly-ci/spec.md` checked; no AI content (re-verified on `npu_nightly_pr` and all `site/api` after excluding analysis/recommendation jobs); no 0-for-missing; build line separated; evidence attached to final report and corrected in review log §3.9.

---

## Self-Review Notes

- Spec coverage: FR-NC-01..17 mapped to Tasks 8–14; AC-NC-01..14 covered by unit/contract/e2e/real smoke; build line covered Tasks 2/4/5/9/10/12/14; AI exclusion enforced by scope + tests, and tightened in the final review-fix wave (`normalize.is_excluded_job` filtering + real `site/api`/page verification).
- Type consistency: `RunMeta`/`JobMeta`/`NormalizedJob` names and fields fixed in Tasks 4/5; `Slot`/`slot_state` in Task 8; aggregate/matrix/export signatures match.
- Review Focus items each have assigned tests as listed above.
