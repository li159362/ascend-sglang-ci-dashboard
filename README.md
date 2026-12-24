# Ascend SGLang CI Dashboard

A local-first static dashboard for upstream `sgl-project/sglang` CI, starting with the **Nightly CI** page.
It collects GitHub Actions runs, jobs, and job logs, writes schema-checked JSON snapshots, and renders an
English static page (vanilla ES modules + local Chart.js) that answers: are the overnight NPU/NVIDIA lines
healthy, what failed, what did not run, and what do the job logs say?

The Nightly CI page is implemented; Coverage, Day-0, NPU PRs, Benchmarks, and Runner Health are not in
this release. The upstream `Ascend/sglang` fork is out of scope.

## Scope

### In scope (Nightly CI, six workflow lines)

| Line id | Workflow | Kind | Schedule (UTC) |
|---|---|---|---|
| `npu_nightly` | `nightly-test-npu.yml` | test | `0 16 * * *` |
| `npu_nightly_pr` | `nightly-pr-test-npu.yml` | test | `0 8,20 * * *` |
| `npu_image` | `release-docker-npu-nightly.yml` | **image_build** | `0 14 * * *` |
| `nv_pr` | `pr-test.yml` | test | `0 11,23 * * *` |
| `nv_nightly` | `nightly-test-nvidia.yml` | test | `0 14 */2 * *` |
| `nv_weekly` | `weekly-test-nvidia.yml` | test | `0 0 * * 0` |

- `event=schedule` only: `pull_request` and `workflow_dispatch` runs never affect health, pass rates, the
  trend, `latest`, or the matrix.
- Line health cards (latest scheduled valid run, pass rate with numerator/denominator, streak, running),
  7d/14d windows, Daily Run Overview (Asia/Shanghai), Pass Rate Trend (test lines only), Test Results
  (auto-selected latest valid run, job table, file-level TIMINGS, failed files + exit codes, Actions links),
  Job Status Matrix (pass/fail/skip/missing/not_scheduled/conditional/running), and an explanation section.
- `npu_image` is an independent **image build line**: build/merge jobs only, no test counts, excluded from
  test pass rates and the trend, visually tagged `Image build`.
- Log parsing: `Test Summary`, `TIMINGS` JSONL, `FAILED`/`TIMEOUT` lines, `exit code N` (shown as fact only).
- Degraded/static-snapshot states, warnings, empty/error states, local assets, 404 page.
- Job logs are cached locally under `data/`; cache hits are reused on every run.

### Out of scope

- **No AI or failure analysis**: no AI Analysis/Fix/Review, CI Monitor Daily Report, failure clustering,
  cause-fix, Suspect PR comments, `Analyze failure report`, `failure_report.md`, or PR-author failure
  rankings. Failure information is limited to job status, links, failed files, and exit codes.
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
logs (the second 2-day smoke fetched 0 logs and read 24 from cache) and the selection is stable. A
bounded snapshot is intentionally marked degraded with `LOG_FETCH_CAPPED` warnings so it is not mistaken
for a full backfill.

### What the collector writes

- `site/api/nightly-ci/status-days-7.json`, `status-days-14.json` — window health, daily, trend/matrix
  inputs, `jobs_detail_coverage`, warnings, effective `config`.
- `site/api/nightly-ci/runs/<run_id>.json` — per-run job details (tests, TIMINGS, failed files, parse
  warnings, links).
- `data/cache/nightly-ci/logs/<job_id>.log` — raw job logs (cache only; never committed).

Notes from real runs:

- Runs are queried server-side with `event=schedule` and `created>=<window start>` so workflows with huge
  PR histories (`pr-test.yml` had 40,000 runs) are not paged in full.
- Transient network failures (TLS/connection resets, timeouts, truncated bodies) are retried with
  exponential backoff (3 retries by default); a failure after retries becomes a per-line or per-job warning
  and never stops the other lines. HTTP 404/permission 403 fail immediately.
- A failed log fetch leaves the job conclusion and Actions link intact and its test fields `null` (never `0`).
- Logs with no Test Summary, TIMINGS, failed files, or parse warnings for `test`/`perf`/`accuracy` jobs are
  reported as `LOG_UNPARSED` and counted in `unparsed_logs`.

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

As of 2026-12-24: `635 passed` (pytest) and `17 passed` (Node). Counts grow with new tests.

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
  `missed` = expected slot passed its grace with no valid run. Conditional jobs never become `missing`.
- **Dates**: stored in UTC; grouped and displayed in `Asia/Shanghai`; a cross-midnight run belongs to its
  start date.
- **Pass rate**: completed valid scheduled runs only, `passed / (passed + failed)`; in-progress and
  cancelled runs are excluded from the denominator. The build line's rate is build/merge run success and
  never enters test pass rates or the trend.
- **Missing data**: unknown values are `null`/`—`, never `0`. Build-line cells have no test counts.
- **Logs**: `Test Summary` gives tests passed/total; `TIMINGS` gives file-level results; failed files keep
  `exit_code`/`timeout_seconds` as facts. A Test Summary/TIMINGS count mismatch keeps both and records a
  parse warning. `Begin (i/n)` is never used as a total.

## Known limitations and deferred work

- **Full 14-day log backfill is deferred.** Acceptance used bounded runs (`--days 2` and `--days 14` with
  `--max-log-jobs 6` each). A full default `--days 14` run fetches every eligible log (recent 7 days + all
  failed jobs) and can take hours; run it incrementally or with a larger cap when the network allows. The
  bounded 14-day snapshot published during acceptance has complete run/job status data for 88 runs but only
  6 freshly fetched (plus 24 cached) logs; capped lines are flagged degraded.
- **NV log shapes**: most NVIDIA logs parse, but `simulator-test-gpu`, `simulator-test-cpu`, and
  `nightly-test-diffusion` logs contain no `Test Summary`/`TIMINGS` markers, so their tests stay unknown
  (`LOG_UNPARSED`; job conclusions kept). No parser guessing or fake zeros.
- **Test Summary/TIMINGS mismatch** appears in real NPU PR job logs (for example 6/6 vs 8/8). Both are kept
  and shown as a parse warning; the page does not silently pick one.
- **Lines with no observed runs** show an `Unknown` card and no matrix rows (`LineSummary` has no
  schedule-state field; a line that never ran in the backfill window cannot be called `missed` or
  `not_scheduled`). In the bounded 2-day smoke `nv_weekly` hit this; the 14-day snapshot observes it.
- **Pending slots in the matrix** (for example today's `npu_image` 22:00 slot before it is due) render as
  `not_scheduled`; the matrix has no `pending` state.
- **Deferred UI/scope**: run-number/date search and status filter (`FR-NC-12` Should), clickable trend
  tooltip links (tooltips show values and run counts), 30d, Copy/CSV, timezone switch, GitHub Status,
  localStorage; `base_path` is builder-tested but was browser-smoked only at the root path; the site is
  local preview only (no deployment/scheduling/CI workflow yet).
- **Browser evidence is local**: the CDP smoke scripts and screenshots live under `.superpowers/` (gitignored).
  Committed coverage is pytest + JS tests + the loopback e2e test.
- Logs are fetched on demand from GitHub, which retains Actions logs for a limited period; very old runs
  cannot be backfilled.

## Acceptance evidence

- `docs/design/04-review-log.md` §3 — real-data smoke commands, counts, warnings, cache reuse, browser
  checks, AC mapping, and deferred items (2026-12-24).
- `HANDOFF.md` — current project state, how to run, and next steps.
- Full Task 15 report and smoke artifacts: `.superpowers/sdd/2026-12-24-nightly-ci/` (local, gitignored).

## Documentation map

- Spec: `docs/specs/002-nightly-ci/spec.md` (frozen v1.0)
- Decisions: `docs/design/05-decisions.md`
- Data contract: `docs/design/02-data-contracts.md`
- Architecture: `docs/design/01-architecture.md`
- Implementation plan: `docs/plans/2026-12-24-nightly-ci.md`
- Review log / acceptance evidence: `docs/design/04-review-log.md`
- Handoff: `HANDOFF.md`
