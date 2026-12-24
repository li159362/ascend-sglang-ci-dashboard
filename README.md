# Ascend SGLang CI Dashboard

A local-first static dashboard for upstream `sgl-project/sglang` CI, starting with the **Nightly CI** page.
It collects GitHub Actions runs, jobs, and job logs, writes schema-checked JSON snapshots, and renders an
English static page (vanilla ES modules + local Chart.js) that answers: are the overnight NPU lines
healthy, what failed, what did not run, and what do the job logs say?

The Nightly CI page is implemented; Coverage, Day-0, NPU PRs, Benchmarks, and Runner Health are not in
this release. The upstream `Ascend/sglang` fork is out of scope.

## Scope

### In scope (Nightly CI, three NPU workflow lines)

| Line id | Workflow | Kind | Schedule (UTC) |
|---|---|---|---|
| `npu_nightly` | `nightly-test-npu.yml` | test | `0 16 * * *` |
| `npu_nightly_pr` | `nightly-pr-test-npu.yml` | test | `0 8,20 * * *` |
| `npu_image` | `release-docker-npu-nightly.yml` | **image_build** | `0 14 * * *` |

The NPU dashboard shows NPU pipelines only (user standard, 2026-12-24; see `AGENTS.md`): NVIDIA
comparison pipelines are not configured, collected, or rendered.

- `event=schedule` only: `pull_request` and `workflow_dispatch` runs never affect health, pass rates, the
  trend, `latest`, or the matrix.
- Light Bootstrap-like presentation aligned with the AMD Nightly CI dashboard: blue top navigation
  (`SGLang Dashboard` + `NPU` tag; Coverage / Day-0 / NPU PRs shown as disabled), static-snapshot bar
  (`Static snapshot`, last updated, `Asia/Shanghai`), a `Nightly CI Health` page header with dynamic
  Actions and the 7d/14d switch, and a two-column dashboard (Daily Run Overview + Pass Rate Trend on the
  left; Test Results on the right; stacked under ~992px).
- Compact **line-health chips** (label, status dot/badge, pass/build rate, expected-slot coverage;
  clicking a chip selects that line) replacing the old oversized cards. Each chip surfaces
  `slot_coverage` (expected/met/missed/pending with the local times of missed slots; a line with missed
  slots is at least `warn`, and a line with no valid run but missed slots is `missed`, not `Unknown`).
- Daily Run Overview: a date-descending, date-grouped table with one row per workflow line per date
  (Date, Workflow, Jobs Passed, Failed, Skip/Cncl, Tests Passed, Pass Rate, Duration), per-day missed-slot
  badges, run buttons that select that line/run, and six compact KPI cards (Jobs Passed, Failed, Skip/Cncl,
  Tests Passed, Pass Rate, Duration) for the selected line's latest day. Job counts show `—` when
  `jobs_total` is 0 / the job list was not fetched, and test counts show `—` for the build line or when
  unparsed (never `0`).
- Pass Rate Trend (test lines only, local Chart.js), Test Results (auto-selected latest valid run, job
  table with Job Name / Status / Duration / Tests / Files / Links, file-level TIMINGS, failed files + exit
  codes, Actions links, compact Hardware and Only failed filters), Job Status Matrix (full-width, sticky
  header, pass/fail/skip/missing/not_scheduled/conditional/running, plus a `Persistent failure (N fails)`
  row badge when a row has 3+ failed days or 2+ consecutive latest failures), a single collapsed warning
  strip (`Data warnings (N)` with degraded messaging and warning details), and a collapsed `How to read
  this page` explanation section.
- `npu_image` is an independent **image build line**: build/merge jobs only, no test counts, excluded from
  test pass rates and the trend, visually tagged `Image build`.
- **Excluded failure-analysis/recommendation jobs**: `Analyze failure report`, its
  `cross-reference failures with recommendations` child, and `Recommend tests from coverage` /
  `recommend-tests-from-coverage` are filtered out after normalization. They never appear in run detail,
  daily job/test counts, `jobs_total`, log selection, or the matrix. Gate/build/config jobs
  (`check-all-jobs`, `pr-gate`, `build`, `merge`, `check-changes`, `set-image-config`) remain.
- Log parsing: `Test Summary`, `TIMINGS` JSONL, `FAILED`/`TIMEOUT` lines, `exit code N` (shown as fact only).
  A job whose log was never fetched is `log_available: false` (`log unavailable`); a fetched log with no
  `Test Summary`/`TIMINGS` markers is `log_available: true`, `log_parsed: false` and renders
  `log fetched; no Test Summary/TIMINGS` (never `0`). A parser exception on one job is isolated as a
  `LOG_PARSE_FAILED` warning; other jobs/lines continue.
- Degraded/static-snapshot states, one compact collapsible warning strip, empty/error states, local assets,
  404 page.
- Job logs are cached locally under `data/` (files chmod `0644`); cache hits are reused on every run.

### Out of scope

- **No AI or failure analysis**: no AI Analysis/Fix/Review, CI Monitor Daily Report, failure clustering,
  cause-fix, Suspect PR comments, `Analyze failure report`, `failure_report.md`, or PR-author failure
  rankings. Failure-analysis and test-recommendation jobs are filtered out of collection and rendering.
  Failure information is limited to job status, links, failed files, and exit codes.
- Other pages (Coverage, Day-0, NPU PRs, Benchmarks, Runner Health, Docker Images, PR Test page) and
  excluded workflows (`full-test-npu`, `pr-test-npu`, `coverage-collection-npu`, `release-docker-npu`,
  `ci-failure-monitor-*`).
- 30-day window, Copy/CSV/export, timezone switching, GitHub Status, localStorage, PR/issue creation,
  re-running workflows, or modifying upstream workflows.
- Production deployment, scheduling, dedicated tokens, and GitHub Pages/static hosting automation.

## Requirements

- Python **3.12+** (developed and tested on 3.12.14).
- A GitHub token that can read Actions runs/jobs/logs for `sgl-project/sglang` (classic `repo` scope is
  sufficient; the `gh` CLI token used during acceptance had `repo`/`workflow`/`read:org`/`gist`).
- `gh` CLI only if you rely on `gh auth token` for token resolution.
- Node.js 20+ is **dev-only**, for the optional JS render tests. The site itself has no Node build step.

## Install

```bash
python -m venv .venv
# POSIX:          . .venv/bin/activate
# Windows:        .venv\Scripts\activate
python -m pip install -e ".[dev]"
```

Dependencies: `requests`, `PyYAML`, `croniter`, `Jinja2`; dev: `pytest`. Commands below use `python` from
the activated venv (on machines where only `python3` exists, use `python3`).

`pyproject.toml` declares a setuptools build backend and packages only `collector*` (so a clean checkout no
longer fails with setuptools' flat-layout multiple-package error), and `pythonpath = ["."]` lets bare
`pytest` run from the repo root. The install command above was verified in a fresh repo copy and fresh
venv with the full `pip install -e ".[dev]"`; `import collector` then works from outside the source tree,
and both `pytest -q` and `python -m pytest -q` pass there. `*.egg-info/` is gitignored.

## Token

The collector resolves a token in this order:

1. `GITHUB_TOKEN`
2. `GH_TOKEN`
3. `gh auth token` (uses the local `gh` login)

```bash
# POSIX
export GITHUB_TOKEN="$(gh auth token)"
# PowerShell
$env:GITHUB_TOKEN = gh auth token
```

The token is never written to `site/`, logs, or failure output, and it must never be committed. `data/`
and `site/` are gitignored.

## Collect data

Default full collection (14-day backfill, all eligible job logs):

```bash
python -m collector.cli collect nightly-ci --site site --data data
```

The command prints one JSON summary to stdout (`lines`, `runs`, `jobs`, `logs_fetched`, `logs_cached`,
`log_errors`, `warnings`, `degraded`, `windows`). It exits `0` even when warnings make the snapshot
degraded, and `1` on fatal errors (missing token, bad config/arguments, export failure).

Useful options:

| Option | Meaning |
|---|---|
| `--days N` | Backfill window override (default: `config.backfill_days`, 14; capped at the largest window). Also reflected in the published `config.backfill_days`. |
| `--max-workers N` | Log-download concurrency override (default: `log_max_workers`, 3). |
| `--max-log-jobs N` | **Bounded smoke/debug option**: select at most N eligible job logs **per line**, newest runs first; cache hits count toward the cap, selection is deterministic, and `0` disables log fetching. Capped-away jobs are not errors and keep their job conclusions/links; their test counts stay unknown (`—`/`null`) and the line gets a `LOG_FETCH_CAPPED` warning (snapshot is `degraded`). |
| `--now ISO` | Override collection time (default: current UTC), useful for reproducible runs. |
| `--config PATH` | Nightly CI config YAML (default: `config/nightly_ci.yml`). |

### Bounded real-data smoke (recommended first run)

A full 14-day log backfill is expensive: one job log was 0.3–10.8 MB in real samples (105 MB for 30 logs),
and a 14-day window has hundreds to thousands of eligible job logs. Start bounded, then widen:

```bash
# 2-day window, at most 6 logs per line (about 2 minutes on the acceptance link)
python -m collector.cli collect nightly-ci --site site --data data --days 2 --max-log-jobs 6
```

Because the cap is per line and newest-run-first, re-running with the same options reuses the cached
logs and the selection is stable: the final 14-day cache rerun (`--days 14 --max-log-jobs 6`) fetched
0 logs and read 30 from cache in 293.1 s (run/job listing dominates). A bounded snapshot is
intentionally marked degraded with `LOG_FETCH_CAPPED` warnings so it is not mistaken for a full
backfill.

### What the collector writes

- `site/api/nightly-ci/status-days-7.json`, `status-days-14.json` — window health (with per-line
  `slot_coverage`), daily (with per-day `slot_coverage`), matrix (with persistent-failure row fields and
  top-level `slot_coverage`), `jobs_detail_coverage`, warnings, effective `config`.
- `site/api/nightly-ci/runs/<run_id>.json` — per-run job details (tests, TIMINGS, failed files, parse
  warnings, `log_available`/`log_parsed`, links); excluded failure-analysis/recommendation jobs are absent.
- `data/cache/nightly-ci/logs/<job_id>.log` — raw job logs (cache only; never committed; chmod `0644`).
- Published JSON files are written atomically and chmodded to `0644` before the replace, so a static server
  running as another user can read them.

Notes from real runs:

- Runs are queried server-side with `event=schedule` and `created>=<window start>` so workflows with huge
  PR histories (tens of thousands of runs in real samples) are not paged in full.
- Transient network failures (TLS/connection resets, timeouts, truncated bodies) are retried with
  exponential backoff (3 retries by default); a failure after retries becomes a per-line or per-job warning
  and never stops the other lines. HTTP 404/permission 403 fail immediately.
- A failed log fetch leaves the job conclusion and Actions link intact, `log_available: false`, and its
  test fields `null` (never `0`).
- Logs with no Test Summary, TIMINGS, failed files, or parse warnings for `test`/`perf`/`accuracy` jobs are
  reported as `LOG_UNPARSED` and counted in `unparsed_logs`; their raw log was fetched, so they publish
  `log_available: true`, `log_parsed: false` and the page shows `log fetched; no Test Summary/TIMINGS`.
- A parser exception on one job is isolated: it becomes a `LOG_PARSE_FAILED` warning (`source`
  `<line_id>/run/<run_id>`), sets `degraded=true`, keeps that job's test fields `null`, and lets the other
  jobs/lines continue.
- Excluded failure-analysis/recommendation jobs are filtered before log selection: none appear in any
  `site/api` JSON of the current 3-line snapshot (the earlier 6-line snapshot removed 50 such jobs,
  5,301 → 5,251).

## Build and preview

```bash
python scripts/build_site.py
python -m http.server 8000 --directory site
```

Open <http://127.0.0.1:8000/nightly-ci/> (`/` redirects there). The build renders `web/templates/` and
mirrors `web/static/` into `site/`; generated data under `site/api/` is preserved, `site/static/` is
replaced as a whole. `config/app.yml` holds the site title, default window (`7`), pages, and optional
`base_path` prefix. Nothing is fetched from a CDN; Chart.js 4.6.3 is vendored under `web/static/vendor/`.

## Tests

```bash
python -m pytest -q
node --test tests/js/nightly-render.test.mjs   # dev-only; optional
```

- `pytest` covers unit tests (time utilities, GitHub client, config, source, normalization, log parsing,
  log selection/cache, schedule slots, aggregation, matrix, export, CLI, build), contract tests, and an
  e2e HTTP smoke that builds the site with fixture JSON, serves it on loopback, and checks the page/API/
  assets. It does **not** touch the network.
- The JS suite exercises the pure render module (`web/static/js/nightly-render.js`) with a contract-shaped
  fixture; it needs Node 20+. The root `package.json` is dev-only (`"type": "module"`, no dependencies,
  `npm run test:js`) and exists so ESM imports resolve on UNC/Windows workspaces. The site has no Node
  runtime dependency.

As of 2026-12-24 (NVIDIA lines removed from the NPU dashboard): `665 passed, 2 skipped` (pytest; the two
skips are POSIX-only file-mode checks on Windows) and `26 passed` (Node). Counts grow with new tests.

## Repository layout

```text
collector/            Python collector (CLI, GitHub client, Nightly CI pipeline)
  common/             token resolution + retrying GitHub client, UTC/Asia-Shanghai time helpers
  nightly_ci/         source → normalize → logparse → logs → schedule → aggregate → matrix → export → service
config/               nightly_ci.yml (lines, slots, grace, windows, backfill) and app.yml (site shell)
web/                  Jinja2 templates, CSS, vanilla JS modules, vendored Chart.js
scripts/build_site.py Static site builder
tests/                unit, contract, JS, e2e, fixtures (no real network)
docs/                 specs, design decisions/contracts, plans, review log (acceptance evidence)
data/                 generated log cache (gitignored)
site/                 generated static site + API JSON (gitignored)
```

## How the numbers are computed

- **Event filter**: only `event=schedule`. `latest` is the newest valid scheduled run.
- **Validity**: a test run needs at least one terminal test-like job with a conclusion/test result (pure
  gate/config/skipped runs are not valid); an image build run needs a terminal build/merge job.
- **Run-slot schedule**: expected slots come from each line's cron + timezone; grace is 4 hours by default.
  Every line-health chip, daily row, and matrix reports `slot_coverage`
  (`expected`/`met`/`missed`/`pending`, plus missed and pending slot times). `missed` = expected slot
  passed its grace with no valid run; future/pending slots count in `expected`. Multi-slot lines can have a
  missed slot on a day that also has a run: matrix cells stay run/job outcomes, while the missed slot is
  surfaced on the chip, the daily row, and the matrix's top-level `slot_coverage`. Conditional jobs are
  marked `conditional` when absent on a valid-run day; a missed line slot still shows `missing` (line/date
  precedence).
- **Slot coverage (real 14-day snapshot, 2026-12-24 09:09 UTC)**: `npu_nightly` 14 expected / 14 met;
  `npu_nightly_pr` 28 expected / 26 met / 2 missed (local 2026-12-11 04:00 and 2026-12-12 04:00) / 0
  pending; `npu_image` 14 expected / 13 met / 0 missed / 1 pending (local 2026-12-24 22:00). 7-day:
  `npu_nightly` 7/7; `npu_nightly_pr` 14/14; `npu_image` 7 expected / 6 met / 0 missed / 1 pending.
- **Dates**: stored in UTC; grouped and displayed in `Asia/Shanghai`; a cross-midnight run belongs to its
  start date.
- **Pass rate**: completed valid scheduled runs only, `passed / (passed + failed)`; in-progress and
  cancelled runs are excluded from the denominator. The build line's rate is build/merge run success and
  never enters test pass rates or the trend.
- **Persistent failures**: a matrix row is tagged `Persistent failure (N fails)` and highlighted when it
  has at least 3 failed days in the window or at least 2 consecutive failed cells ending at the newest
  date. Current real 14-day matrix: 48 rows, 13 persistent rows (7-day: 9).
- **Excluded jobs**: failure-analysis/recommendation jobs are filtered out after normalization and never
  enter run detail, daily counts, `jobs_total`, logs, or the matrix; gate/build/config rows remain.
- **Missing data**: unknown values are `null`/`—`, never `0`. Build-line cells have no test counts. When a
  run exists but its job-list fetch failed (`jobs_total: 0`), the daily overview and KPI cards show `—` for
  job counts (never `0 passed / 0 failed / 0 skipped`) and keep the `JOB_FETCH_FAILED` warning.
- **Logs**: `Test Summary` gives tests passed/total; `TIMINGS` gives file-level results; failed files keep
  `exit_code`/`timeout_seconds` as facts. A Test Summary/TIMINGS count mismatch keeps both and records a
  parse warning. `Begin (i/n)` is never used as a total. `log_available` means the raw log was fetched or
  cached; `log_parsed` means at least one structured finding was parsed. Fetched-but-unparsed logs publish
  `true/false` and render `log fetched; no Test Summary/TIMINGS`; never-fetched jobs publish `false/false`
  and render `log unavailable`. In the current 3-line NPU snapshot all 11 retrieved logs parsed
  (`unparsed_logs: 0`); one selected `npu_nightly_pr` log (`extra-b-test-16-npu-a3`) failed to download
  after retries and stays `log_available: false`, `log_parsed: false`.

## Known limitations and deferred work

- **Full 14-day log backfill is deferred.** Acceptance uses bounded runs (`--days 2` and `--days 14` with
  `--max-log-jobs 6`). A full default `--days 14` run fetches every eligible log (recent 7 days + all
  failed jobs) and can take hours; run it incrementally or with a larger cap when the network allows. The
  current bounded 14-day snapshot (2026-12-24 09:09 UTC, 856.2 s) has complete run/job status for 53 runs
  and 1,239 jobs across the 3 NPU lines, 11 fetched-or-cached logs (5 fetched, 6 cache hits, 1 fetch
  failed after retries), 11 parsed jobs, and 1,228 jobs with unknown test counts; both capped test lines
  are flagged degraded (`LOG_FETCH_CAPPED`).
- **Failed log fetch (transient)**: one selected `npu_nightly_pr` log (`extra-b-test-16-npu-a3`, job
  `159296283838`) hit a blob-storage read timeout after 4 attempts and stayed `log_available: false` /
  `log_parsed: false` with a `LOG_FETCH_FAILED` warning; its job conclusion/link are kept and its test
  counts are `null`/`—`. A cache-backed rerun retries only that missing log.
- **Test Summary/TIMINGS mismatch** appears in real NPU PR job logs (for example 6/6 vs 8/8). Both are kept
  and shown as a parse warning; the page does not silently pick one. The latest `npu_nightly_pr` run
  (`51542955395`) has 3 such warnings (6/6 vs 8/8, 4/4 vs 17/17, 3/3 vs 16/16).
- **Lines with no observed runs**: line cards and daily cells now use `slot_coverage`, so a line with
  missed slots shows `Missed` and a line whose expected slots are only pending shows `Not scheduled`
  (never `Unknown` when schedule evidence exists). The matrix still creates rows only from observed jobs,
  so a line that never ran has no matrix rows. `Unknown` remains only when no schedule evidence exists
  (for example a partial/legacy snapshot without `slot_coverage` or matrix rows).
- **Pending slots**: matrix cells for a not-yet-due slot still render `not_scheduled` (the matrix has no
  `pending` cell state); the line card shows `N slot(s) pending` and the matrix's top-level
  `slot_coverage` counts pending slots. Real 14-day example: today's `npu_image` 22:00 slot was pending at
  collection time.
- **Missed slots vs matrix `missing` cells**: the real 14-day matrix has 0 `missing` cells because the two
  missed `npu_nightly_pr` slots (2026-12-11 04:00 and 2026-12-12 04:00 Asia/Shanghai) fell on dates where
  the other slot's run existed. Matrix cells express run/job results; the missed slots are reported by
  `slot_coverage` (card `Missed slots: 2`, daily `Missed slots: 1` on 12-11/12-12). This corrected an
  earlier acceptance claim that all slots were met.
- **Job-list fetch failure rendering**: real collection had 0 job-list fetch failures; the `Jobs: —` state
  for `run_count > 0 && jobs_total == 0` and the `JOB_FETCH_FAILED` warning are covered by JS/unit tests.
- **Deferred UI/scope**: run-number/date search and status filter (`FR-NC-12` Should), clickable trend
  tooltip links (tooltips show values and run counts), 30d, Copy/CSV, timezone switch, GitHub Status,
  localStorage; `base_path` is builder-tested but was browser-smoked only at the root path; the site is
  local preview only (no deployment/scheduling/CI workflow yet).
- **Browser evidence is local**: the CDP smoke scripts, check output, and screenshot live under
  `.superpowers/` (gitignored). The historical review-fix smoke passed 23/23 checks on the pre-removal
  6-line snapshot (`npu_nightly_pr`, missed-slot cards/daily, excluded jobs, persistent failures,
  unparsed-log hints, no console errors). The current 3-line NPU snapshot was verified by the collector
  run, pytest/JS tests, and the snapshot consistency checks; the next UI task adds fresh browser smoke.
- Logs are fetched on demand from GitHub, which retains Actions logs for a limited period; very old runs
  cannot be backfilled.

## Acceptance evidence

- `docs/design/04-review-log.md` §3 — historical real-data smoke commands, counts, warnings, cache reuse,
  browser checks, AC mapping, and deferred items (recorded before the NVIDIA comparison lines were removed;
  §3.9 corrects the final whole-branch review findings). Current 3-line NPU snapshot evidence is in
  `HANDOFF.md` §3.1 and `.superpowers/sdd/2026-12-24-nightly-ci/remove-nvidia-report.md` (local).
- `HANDOFF.md` — current project state, how to run, and next steps (updated with the review fix wave).
- Full Task 15 report and final review-fix report/artifacts:
  `.superpowers/sdd/2026-12-24-nightly-ci/` (local, gitignored): `task-15-report.md`,
  `final-fix-report.md`, `final-fix-collect-stdout.json`, `final-fix-real-analysis.txt`,
  `final-fix-smoke.txt`, `final-fix-npu-nightly-pr-14d.png`.

## Documentation map

- Spec: `docs/specs/002-nightly-ci/spec.md` (frozen v1.0)
- Decisions: `docs/design/05-decisions.md`
- Data contract: `docs/design/02-data-contracts.md`
- Architecture: `docs/design/01-architecture.md`
- Implementation plan: `docs/plans/2026-12-24-nightly-ci.md`
- Review log / acceptance evidence: `docs/design/04-review-log.md`
- Handoff: `HANDOFF.md`
