# Ascend SGLang CI Dashboard

A local-first static dashboard for upstream `sgl-project/sglang` CI. The shared multi-page shell
mirrors the AMD SGLang CI navbar and serves six routes: **Summary** (`/summary/`), **Coverage**
(`/coverage/`), **Nightly CI** (`/nightly-ci/`), **Day-0** (`/day0/`), **Docker Images**
(`/docker-images/`) and **NPU PRs** (`/npu-prs/`). It collects GitHub Actions runs,
jobs, and job logs, writes schema-checked JSON snapshots, and renders English static pages (vanilla ES
modules + local Chart.js) that answer: are the overnight NPU lines healthy, what failed, what did not
run, and what do the job logs say?

The Nightly CI page **mirrors the AMD SGLang CI Nightly CI page** 1:1 (layout, cards, tables, controls,
visual style; NPU data and the three NPU pipelines only). **Coverage** and **NPU PRs** are implemented with
real 2026-12-24 data (`Coverage` from the cached sglang clone; `NPU PRs` from GitHub Search). **Day-0** is a
pending-aware page plus a static cookbook-recipe parser; it shows empty/pending states until the business
confirms the model list, workflow list and checkpoint source. Coverage's NPU-Excluded rules and NPU tier
mapping, and NPU PRs' section rules/other repos, are likewise pending and rendered as pending/empty — no
fake data. Bootstrap 5.3.0, Bootstrap Icons 1.11.0, AMD's `style.css` and Chart.js 4.6.3 are vendored
locally; nothing is fetched from a CDN. **Docker Images** (added 2026-12-30, Phase A) mirrors the AMD
Docker Image Status layout with NPU data; **Summary** stays a four-card view of the existing pages (it does
not include Docker). Benchmarks and Runner Health are not in this release (their navbar tabs are removed).
The upstream `Ascend/sglang` fork is out of scope. The 10-item `待业务确认` sheet (`P-01`..`P-10`; `P-02` answered, `P-10` is the temporary provisional model basis) is in
the local-only `昇腾SGLang-CI看板-需业务确认事项.xlsx` (not committed; internal business/research files are gitignored and stay local).

### 2026-12-25 AMD full parity (Option A)

All four pages + the shared shell now mirror their AMD counterparts 1:1 under **Option A**: AMD's structure,
modules, controls, interactions and visual style; NPU data only; AMD slots with no NPU data show honest
empty/pending states (never fake 0); AMD-only modules (extra repos/sections, Day-0 models/CI/checkpoints)
remain as AMD-style pending placeholders. Nightly's three AI report cards are now filled from the bot-published
static reports (see the Phase 3 section below), keeping honest pending/empty states where data is missing. No
NVIDIA pipelines were added; Coverage's NVIDIA test comparison and real PR/commit text remain.

- **Shared shell**: AMD static-snapshot banner, Last Updated in AMD locale, Local/UTC/Asia-Shanghai timezone
  switch, live GitHub Status dot/text, AMD footer (`— visitors` placeholder), per-page `<title>`, NPU 3-line
  workflow dropdown prefilled on every page.
- **Nightly CI**: Copy as image (local html2canvas), AMD 9-column overview with Run column, AMD Test Results
  columns + gate/Daily report slots, Pass/Total footer, AI report cards (`Cause & Fix`, `CI Monitor Daily
  Report`, `Board`) filled from the bot-published reports when present (pending/empty otherwise); NPU 3 lines
  and run-based semantics unchanged.
- **Coverage**: AMD header/actions (Copy as image, `ci_coverage_report.py`, Daily workflow, test/registered),
  4 AMD-role cards, Backend Summary default columns + chart, Tiers table, folder roles, Excluded/Gap pending
  slots, disabled, day detail + PRs, Recently Added, Roadmap placeholder. NQ-15 keeps card 4 as Disabled Tests
  instead of All Registrations; NPU Excluded/Gap/Tier remain pending; 0.05% caveat stays in the Backend footer.
- **NPU PRs**: full AMD repo row (SGLang active; Mono/Miles/AITER/MORI/InferenceX/Internal as P-04 pending),
  14 AMD By Section slots (All + 12 pending + Unassigned), AMD By Author columns, 7d/14d merged list with
  50/page, 8-column open list, criteria Tag active. Co-auth/Review/Merged/Updated show `—` (not collected);
  chart By Section + merged list now follow AMD's separate controls (7d/30d/90d/1y/2y/YTD for chart/author;
  7d/14d for merged list).
- **Day-0**: custom pending grid and custom recipe-parser card removed; AMD header/actions (CI image filter
  pending, Copy as image, Cookbook, NPU on Hugging Face pending, Day-0 PRs), Signals, five AMD summary cards,
  AMD models table, six-column footnote. **Provisional model list (P-10)** shows 13 models with dedicated CI in
  the 3 workflows (11 passing / 2 failing at 2026-12-25; CI 33/36 = 91.7%); `available:true`, `models_provisional:true`,
  `pending:[model_list, required_cells, checkpoint_source]` (final P-01/P-09/P-03 still pending).
- **Verification**: `pytest` **1046 passed, 4 skipped**; Node **68 passed**; page smokes Coverage 164/164,
  Nightly 60/60, NPU PRs 128/0, Day-0 90/90 + fixture 33/33; 1440/500 screenshots in
  `.superpowers/sdd/{2026-12-25-amd-parity,2026-12-24-nightly-ci}/`.

### 2026-12-28 Phase 3 AI report modules (dashboard side)

The bot repo (`li159362/ascend-sglang-ci-bot`) publishes one CI Monitor daily issue per Beijing day
(`Asia/Shanghai`, UTC+8) and exports report JSON; the dashboard only reads those files and never generates AI
text, comments on PRs, reruns or dispatches anything. Source files are tracked in `ai-reports/`;
`scripts/build_site.py` copies them to `site/api/nightly-ci/ai-report/` on local build and deploy (`site/`
itself stays untracked):

- `index.json` — published dates (newest first), `latest`, `source_issue_repo` and each date's bot issue
  metadata (`number`, `url`, `status`, `updated_at`).
- `ai-report-<date>.json` (real export name) or `<date>.json` (contract/sample name) — one `ai-report-v1`
  report: `status`, `tldr`, `ask`, `summary`, `problems` (`tests`, `jobs`, `evidence`, hypothesis /
  disconfirming / triage / fix note), `prs` (`problem_id`, `kind` cause|exposed|fix|fix_candidate, repo,
  number, URL, author, state), `board` (`window`, `authors[].causes/fixes`) and `issue_comments`.
- `python scripts/build_ai_report_index.py [--check]` derives/validates `index.json` from the dated reports
  (fails closed on malformed data; prefers `ai-report-<date>.json` when both names exist).

Each report aggregates all configured NPU workflows for its Beijing day (`workflows[]`, `runs[]`), and the Daily Report lists them. The page fetches `index.json` and the selected report (tries `ai-report-<date>.json`, falls back to
`<date>.json`):

- **Cause & Fix PRs** — dates from the index, `prGroup` filters by PR kind (`All PRs`, `Cause / Exposed`,
  `Fix / Fix?`, `Merged fixes`; ai-report-v1 has no workflow field), `prImage` filters by failed-job
  hardware, rows link jobs/tests/problem → cause PRs and in-flight fixes, closed fixes are hidden, copy as
  image; `prs: []` renders `No cause/fix PRs identified in this report.`
- **CI Monitor Daily Report** — status badge + summary, TL;DR, Today's ask, expandable problems with test /
  error table, job and evidence links, issue comments (toggled from the PR card) and the issue link. Markdown
  is limited to inline code, bold and http(s) links; everything is escaped first.
- **CI Failures by PR Author** — two-column board built from `board.authors`; empty authors keep the honest
  empty state. No per-author job/day counts are invented (the contract has none).
- **Beijing/Asia/Shanghai run-day grouping + report auto-follow** — all user-facing dates and times are
  Beijing time (`Asia/Shanghai`, UTC+8). The Daily Run Overview groups run rows by each run's Beijing local
  day from `created_at` (e.g. `12/28 Mon CST` = run 52134850847, 2026-12-27T16:05Z; `12/29 Tue CST` = run
  52332886488, 2026-12-28T16:06Z); placeholder rows use their slot's `local_date` (else `scheduled_at` in
  UTC+8). Selecting a run (or the default latest run) auto-selects and loads that run's local-day
  report/issue and moves both date pickers; a manual picker choice is kept until the run changes. The
  `Daily report` link and job-table Cause PR / In-flight fix mapping use the same local day (the report plus
  the next day's report for jobs finishing after local midnight). A local day without a report keeps an
  honest pending/empty state (selector shows `YYYY-MM-DD · Asia/Shanghai (UTC+8) — no report`) instead of
  another day's report.
- **Time zone lock** — the Nightly page always renders Beijing time: the shared timezone selector is locked
  to a single `Beijing time (UTC+8)` option on this page (the viewer's saved preference is restored so the
  other pages keep their zone). Last Updated, run/job tooltips, report snapshot/updated stamps and issue
  comment timestamps all show `GMT+8`.
- **Selectors / labels** — Daily Report and PR date selectors are labelled `Asia/Shanghai (UTC+8)`; the PR
  filter label, issue link title, selected-run badge (`YYYY-MM-DD CST`) and overview date cells (`12/29 Tue
  CST`, title `YYYY-MM-DD (Asia/Shanghai, UTC+8)`) name Beijing time.
- **Job table** — failed jobs map to report problems by GitHub job id; cause/exposed and fix/fix-candidate PRs
  render as AMD-style badges (closed fixes hidden, gates kept as `gate`), otherwise an em dash with an honest
  tooltip. Overview date cells link to their local-day report when published (placeholder-only dates stay
  pending).
- Dates without a report, an absent/unreadable index, `prs: []` and `board.authors: []` stay honest
  pending/empty; no PR, issue, count or date is fabricated.

**Files/data**: committed test data is `tests/fixtures/ai-report/{2026-12-27.json,index.json}` (the
contract-shaped sample built from the bot dry-run: 4 problems, `prs: []`, `board.authors: []`); the real
source export lives in tracked `ai-reports/` (copied to `site/api/nightly-ci/ai-report/` by build_site) as `ai-report-<date>.json` + `index.json`
(a leftover `<date>.json` sample never shadows it). `site/` is untracked/ignored, so local sample files are
not committed. The builder is `scripts/build_ai_report_index.py` (accepts both names, prefers
`ai-report-<date>.json`); tests are `tests/js/nightly-ai-report.test.mjs`,
`tests/unit/test_ai_report_index.py` and `tests/contract/test_ai_report_contract.py` (the last also validates
the live `site/` export when present).


**Live data**: root republishes the bot issues/exports on the final Beijing-date scheme: issue #1
`[CI Monitor] NPU Daily Report - 2026-12-28` (4 problems, cause PR #59149 by `xiedeyantu`) =
`ai-reports/ai-report-2026-12-28.json`; issue #2 `[CI Monitor] NPU Daily Report - 2026-12-29` (3 partial
problems, fix PR #62322 by `EdwardXuy`) = `ai-reports/ai-report-2026-12-29.json`; `index.json` dates
`2026-12-29, 2026-12-28`. **Model note**: user asked to test DeepSeek-V4.1-Flash via 火山AI网关; the local
OpenCode config currently has no Volcano provider and the free/flash runs hung, so issue #1 used the
existing `deepseek/deepseek-v4-pro` notes. Rerun `draft`/`publish` with the Volcano model once the user
provides the provider config; issue #1 is idempotently PATCHed and `ai-reports/` refreshed.

**Verification (2026-12-29 Beijing-time fix)**: `pytest` **1082 passed, 4 skipped**; Node **88 passed**
(`nightly-render` 47, `nightly-ai-report` 17, `npu-prs-render` 24);
`scripts/build_ai_report_index.py --check` passes on the tracked export (`ai-reports/`; currently still the
pre-republish 12/27 + 12/28 pair until root republishes 12/28 + 12/29 — the check is date-agnostic).
Regression coverage: `overviewRows` groups run 52134850847 (2026-12-27T16:05Z) under Beijing 12/28 and run
52332886488 (2026-12-28T16:06Z) under Beijing 12/29; `followedReportForRun`/`runReportTarget` map
52134850847 → 2026-12-28/issue #1 and 52332886488 → 2026-12-29/issue #2 (and keep an unpublished Beijing day
pending); a headless-Chrome smoke **23/23** drives the real report contents remapped to the final
12/28(#1)/12/29(#2) exports through the UI: default run auto-follows 12/29/issue #2, selecting run
52134850847 auto-follows 12/28/issue #1, selecting 52332886488 returns to 12/29, job badges map (#59149 /
#62322), selectors/date cells label `Asia/Shanghai (UTC+8)`/`CST`, the timezone selector is locked to
Beijing with a saved `utc` preference restored, Last Updated/report stamps show `GMT+8`, manual date
switch works, and a pending Beijing 12/27 run stays pending. Evidence (screenshots/logs) is under
`.superpowers/phase3/` (gitignored).

## Scope

### In scope (Nightly CI, three NPU workflow lines)

| Line id | Workflow | Kind | Schedule (UTC) |
|---|---|---|---|
| `npu_nightly` | `nightly-test-npu.yml` | test | `0 16 * * *` |
| `npu_nightly_pr` | `nightly-pr-test-npu.yml` | test | `0 8,20 * * *` |
| `npu_image` | `release-docker-npu-nightly.yml` | **image_build** | `0 14 * * *` |

The NPU dashboard shows NPU pipelines only (user standard, 2026-12-24; see `AGENTS.md`): no other
vendor's pipelines are configured, collected, or rendered.

- `event=schedule` only: `pull_request` and `workflow_dispatch` runs never affect health, pass rates, the
  trend, `latest`, or the matrix.
- **AMD Nightly CI clone (UI)**: blue `navbar navbar-expand-lg navbar-dark bg-primary` with
  `SGLang Dashboard` + `NPU` badge; NPU equivalent tabs in AMD order (Summary, Coverage, Nightly CI,
  Day-0, Docker Images, NPU PRs; Benchmarks and Runner Health were removed and their tabs are gone)
  rendered from `config/app.yml` with icons:
  enabled pages are links (the current page carries `aria-current="page"`), while disabled future
  pages render as `nav-link disabled` "Coming soon" spans; GitHub dropdown (three NPU workflow Actions
  + SGLang Repo + GitHub Status) filled from the snapshot;
  AMD's static-snapshot banner; right-aligned `Last Updated: YYYY-MM-DD HH:MM:SS (Asia/Shanghai)` plus a
  fixed timezone badge; `Nightly CI Health` header with moon icon, subtitle, window range, refresh,
  7d/14d toggle and three NPU workflow Actions (`PR Test`, `Nightly`, `Release Docker Images`).
- **Daily Run Overview** (left `col-lg-6`): AMD header with line filter (`All NPU lines` + the 3 lines),
  `Hide trend`, selected-run badge (`date · line · #run`) and six KPI cards for the **selected run**
  (Jobs Passed, Failed, Skip/Cncl, Tests Passed, Pass Rate/Build Rate, Total Duration). The overview
  table (`table table-hover table-sm overview-table`, max-height 550px) has AMD's columns — Date,
  Workflow, Jobs Passed, Failed, Skip/Cncl, Tests Passed, Pass Rate, Duration — with **one row per
  scheduled run**, grouped by date (rowspan). Rows carry a run status icon + `#run_number` GitHub link,
  the `Image build` tag (no test counts) and missed/pending-slot badges; dates with no run show a
  `Scheduled` placeholder (next slot time) or a missed placeholder when slot coverage has one. Clicking
  a row (or Enter/Space on it) selects that run and updates the KPIs, Test Results, highlight and run
  select. Unknown values are `—`. The column's Pass Rate keeps the run-based definition (one run is
  100.0% / 0.0%, running shows `running`, cancelled/invalid shows `—`); the trend aggregates runs per day.
- **Pass Rate Trend** (left, below): AMD header with `Pass Rate` / `Duration` toggle and `Last N days`;
  180px local Chart.js chart for **test lines only** (build line excluded). Pass Rate is the day's
  `passed / (passed + failed)` over completed valid scheduled runs; Duration is the day's total duration
  of completed valid runs in hours. Days without completed valid runs are gaps (never 0). Hide trend
  persists in localStorage; the Test Results card follows the left column's height like AMD.
- **Test Results** (right `col-lg-6`): `Test Results` header with selected-run Actions link and
  `passed/total passed` badge; run select (grouped by line), Hardware and Only failed filters; AMD-style
  job table (`Job Name / Status / Duration / Tests / Files / Log`) sorted worst-first. File-level
  TIMINGS, failed files + exit code/timeout and parse warnings are inside expandable `<details>`. Never
  fetched logs show `log unavailable`; fetched-but-unparsed logs show
  `log fetched; no Test Summary/TIMINGS`. The run's created time, head SHA, attempt and duration sit in
  a compact meta line. A missing run detail file (404) shows an error + Retry while keeping the
  run-record KPI/badge facts.
- **Job Status Matrix** (full width): AMD header/controls — `Show passing jobs` switch (the inverse of
  `Only failed`, synced both ways), Hardware filter, line buttons (`All NPU lines`, Nightly Test, PR
  Test, Docker Images) synced with the overview line filter. Sticky `Task` column, group header per
  line, dates newest-first, compact symbols + legend + tooltips for pass / fail / skip / missing /
  not_scheduled / conditional / running / unknown, parsed test counts under the symbol when known,
  `Persistent failure (N fails)` badge + highlighted row, fail cells linking to the job log, and a
  footer with the legend plus per-line slot coverage (met/expected, missed badges with local times,
  pending + next slot).
- **Slot coverage** is surfaced on the affected run row, on placeholder rows for dates with no run, and
  in the matrix footer strip: expected/met/missed/pending plus the Asia/Shanghai times of missed/pending
  slots. A multi-run day can carry a missed slot next to its runs.
- `npu_image` is an independent **image build line**: build/merge jobs only, no test counts, excluded
  from test pass rates and the trend, visually tagged `Image build`.
- **Excluded failure-analysis/recommendation jobs**: `Analyze failure report`, its
  `cross-reference failures with recommendations` child, and `Recommend tests from coverage` /
  `recommend-tests-from-coverage` are filtered out after normalization. They never appear in run detail,
  daily job/test counts, `jobs_total`, log selection, or the matrix. Gate/build/config jobs
  (`check-all-jobs`, `pr-gate`, `build`, `merge`, `check-changes`, `set-image-config`) remain.
- Log parsing: `Test Summary`, `TIMINGS` JSONL, `FAILED`/`TIMEOUT` lines, `exit code N` (shown as fact only).
  A job whose log was never fetched is `log_available: false`; a fetched log with no `Test Summary`/
  `TIMINGS` markers is `log_available: true`, `log_parsed: false` and renders
  `log fetched; no Test Summary/TIMINGS` (never `0`). A parser exception on one job is isolated as a
  `LOG_PARSE_FAILED` warning; other jobs/lines continue.
- **States**: one collapsed Bootstrap `alert-warning` for degraded snapshots/warnings (code, message,
  source, local time on expand); centered spinner while a snapshot is loading; Bootstrap danger alert +
  Retry for a missing/invalid snapshot; info notice + empty tables/KPIs/trend for an empty snapshot;
  Bootstrap 404 page. A missing 14d file shows the same error + Retry.
- **Removed per AMD**: old custom line-health cards, old warning strip and the bottom
  `How to read this page` explanation section. Definitions live in this README, the matrix legend,
  tooltips and warning copy.
- Job logs are cached locally under `data/` (files chmod `0644`); cache hits are reused on every run.

### Other implemented pages (framework v1, 2026-12-24)

- **Coverage** (`/coverage/`): AMD-Coverage-shaped page with Overview cards, Backend Summary (table +
  chart), Coverage Trends 30/90 days, Coverage detail by day, Test Tiers (CUDA vs NPU), Tests by Folder,
  Disabled Tests, NPU-Excluded, NVIDIA Tests Not Run on NPU, Recently Added Tests and methodology.
  Confirmed rules: file-path matching (NQ-14 A), headline **enabled only** (NQ-15), `multimodal_gen`
  included and separate, `full-*` included as manual, empty-suite multi-node separate/unknown and not in
  headline/gap, no workflow-matrix parsing (NQ-16), history backfill 30/90 days and Recently Added (NQ-17 D).
  Real data: sglang `85f2e2f…`; NPU **272 enabled files** (297 registered/352 registrations, 21 disabled),
  NVIDIA **2,030 enabled files**, comparable **1** → **0.05%**; NPU-only 271; CUDA unmatched 2,029 shown as
  audit (gap is pending); tiers CUDA core 554 / extra 280 / kernel 704 / unknown 492. `site/api/coverage/`:
  `overview.json`, `trends-days-30.json`, `trends-days-90.json`, `recently-added.json`.
  **Pending**: NPU-Excluded rules (P-06) → `npu_excluded=null`, `npu_gap=null`; NPU tier mapping (P-07) →
  `tiers.npu_status="pending"`; the headline is shown with a caveat that excluded rules are not deducted.
- **NPU PRs** (`/npu-prs/`): AMD-PR-Tracker-shaped page (summary cards, By Section pending/Uncategorized,
  Merged per Day with upstream grey + NPU red, PRs by Author, merged/open lists with search/pagination,
  7d/30d/90d/1y/2y/YTD; 2y is clamped to available 1y coverage and labelled). Confirmed rules: main repo
  `sgl-project/sglang` only, `label:npu`, 1 year, `merged_at` in Asia/Shanghai, open snapshot includes
  draft/bot, closed-unmerged excluded, `run-ci-npu-extra` not included, Upstream = all upstream merged
  background line (NQ-11 A). Real data: **1,541 merged** PRs (331 contributors, 365/365 days),
  **616 open**, **18,572 upstream** merged PRs across 365 days; initial cold run 415 Search requests, 2227 s; incremental warm run (2026-12-25) **14 requests / 64.5 s**.
  `site/api/npu-prs/`: `merged-trend.json`, `open.json`, `upstream.json`. **Pending**: other repos (P-04) and
  PR sections (P-05, multi-select confirmed, rules still need business) → every PR is `Uncategorized`.
- **Day-0** (`/day0/`): AMD Day-0 layout (Option A). **Provisional model list (P-10)**: 13 models with dedicated CI
  in the 3 Day-0 workflows — DeepSeek-V4 Flash/Pro/V4.1 Flash; GLM-5.3/5.3 Flash/5 Top64/5.2; Kimi-K3;
  Qwen3.6-27B/35B-A3B, Qwen3.5-397B, Qwen3-8B; MoonshotAI Moonlight-16B-A3B. `available:true`,
  `models_provisional:true`; 11 passing / 2 failing, CI 33/36 = 91.7% (2026-12-25 real snapshot; nightly +
  nightly-pr data; `pr-test-npu` per-PR data is not in the Nightly snapshot). Pending remains
  `[model_list, required_cells, checkpoint_source]`: final P-01 model list + P-09 required-cell rules + P-03
  checkpoints still need business confirmation (P-10 is temporary). 7/13 models have exact recipe mappings;
  6 have no exact recipe (GLM-5 Top64, Qwen3.6-27B/35B-A3B, Qwen3.5-397B, Qwen3-8B, Moonlight) and show
  recipe missing honestly. Required cells are provisional (all static A3/A5 cells from matched recipes:
  14 recipes / 40 NPU cells, 36 verified / 4 unverified; 6 dynamic/no-static-cell recipes and A2 excluded);
  `summary.required_cells` stays null. P-02 workflows answered = `nightly-test-npu.yml` +
  `nightly-pr-test-npu.yml` + `pr-test-npu.yml` (full-test-npu manual separate/not counted). CI multi-node
  cases are matched by exact `suite+case`; `pr-test-npu` per-PR runs are not in Nightly snapshot;
  no NPU Model Inventory gate; checkpoint links only; missing image is non-blocking (`recipe 未声明`);
  `site/api/day0/status.json`. Rule/owner pending (P-08).
- **Docker Images** (`/docker-images/`): AMD Docker Image Status layout (header + Docker Hub/workflow
  buttons + Copy as image; Nightly Image Availability 14-day grid; Recent Workflow Runs; Signals;
  Release Images (NPU); CANN Versions; loading/error/empty states). **Availability columns are the final
  multi-arch manifests only**: `a3-cann9.2.0` (`main-cann9.2.0-a3`) and `950-cann9.2.0`
  (`main-cann9.2.0-950`); the four platform tags are secondary detail in the expandable row. Real
  2026-12-30 data: Docker Hub nightly **6 tags** (a3/950 manifests last updated 12/28; a3-amd64 12/29;
  a3-arm64/950-* 12/28) and release **6 tags** (all `v1.0.1-cann9.2.0-*`). **12/29 nightly run #1524
  failed** (build arm64-a3, arm64-950, amd64-950 failed; amd64-a3 passed; merge skipped) → both manifests
  `failed` (stale from 12/28), a3-amd64 available, other platform tags failed; 12/28 all available; 12/30
  not yet run. Release Images: `v1.0.1` available 2/2; earlier releases are **unknown**, not missing,
  because their tag's workflow built to `lmsysorg/sglang` (the NPU-specific repo starts at v1.0.1);
  v0.5.21's release run failed (technical signal). CANN: newest stable **9.2.5** (2026-12-15), CI tests
  **9.2.0** (kernel tag `2026.12.0.post11`), 3 stable releases newer than CI (**9.2.1, 9.2.2, 9.2.5**;
  CI lag **59 days**); beta 9.3.0-beta.2 / 9.3.0-beta.1 / 9.2.0-beta.2 are listed separately and excluded
  from newest/CI lag/not-in-CI. **Required image sets are pending**: `rules.required_images` and
  `rules.required_release_images` are `pending`, expectations are the workflow matrix, and no
  "missing required" rule is computed. Past nights are inferred from current tags, after-run snapshots and
  run jobs (`inferred` cells are dotted + tooltip); `unknown` where inference is impossible.
  `site/api/docker-images/{status,releases,cann}.json`; caches/snapshots in
  `data/cache/docker-images/{snapshots,jobs,workflows,cann-snapshot.json}`. Sources: GitHub Actions
  read-only, Docker Hub public tags, official Ascend product bulletins + download-history markdown
  (the 9.2.0 release-notes page is anti-bot blocked and recorded as `blocked`).

### Out of scope

- **No AI generation or auto-rerun in this repo**: the dashboard does not call an LLM, comment on PRs,
  approve/merge, rerun or dispatch workflows, or modify `sgl-project/sglang`. It only renders the report JSON
  published by the bot repo under `site/api/nightly-ci/ai-report/` (Cause & Fix PRs, CI Monitor Daily Report,
  CI Failures by PR Author, run link, job-table Cause PR / In-flight fix, overview report badges). When a
  report is missing the cards keep honest pending/empty states; no PR, issue, count or date is fabricated.
  Failure-analysis / test-recommendation jobs (`Analyze failure report`, `Recommend tests from coverage`) stay
  filtered out of collection and rendering; failure facts remain job status, links, failed files, exit codes
  and parse warnings.
- Other pages (Benchmarks, Runner Health, PR Test page) and excluded Nightly CI workflows
  (`full-test-npu`, `pr-test-npu`, `coverage-collection-npu`, `ci-failure-monitor-*`;
  `release-docker-npu` is collected only by the Docker Images page, not as a Nightly line). Benchmarks
  and Runner Health navbar tabs are removed (no Coming-soon spans). Coverage, Day-0, Docker Images and
  NPU PRs are implemented as described above; their remaining pending business items are listed in the
  `待业务确认` sheet and shown as pending/empty states (never guessed).
- Non-goals for the new pages: AMD PR sections rules (pending P-05), other NPU PR repos (pending P-04),
  NPU-Excluded rules (pending P-06), NPU tier mapping (pending P-07), Day-0 model/required-cell/checkpoint
  inputs (pending P-01/P-09/P-03; workflows P-02 answered), Docker required image sets (pending; only
  workflow-matrix technical expectations), Model Inventory gate, AI analysis.
- 30-day window, Copy/CSV/export, run-number/date search and status filter, trend tooltip links,
  AI report generation/export (owned by the bot repo/root; the dashboard only renders copied reports and can
  rebuild `index.json` with `scripts/build_ai_report_index.py`),
  PR/issue creation, re-running workflows, or modifying upstream workflows.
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

### Other page collectors

```bash
# Coverage: reads the cached sglang clone at data/cache/sglang (parse + 30/90-day history)
python -m collector.cli collect coverage --site site --data data [--history-days 90]

# NPU PRs: 1-year label:npu merged + current open + all-upstream daily background (Search API)
python -m collector.cli collect npu-prs --site site --data data [--history-days 365] [--no-upstream]

# Day-0: static cookbook-recipe parser; pending model list gives an empty/pending status
python -m collector.cli collect day0 --site site --data data

# Docker Images: 14-day nightly grid + release images + CANN versions
# (works without a token: public GitHub API; no new secrets required)
python -m collector.cli collect docker-images --site site --data data [--days 14] [--releases-limit 10]
```

- **Coverage** needs a sglang clone: `git clone --filter=blob:none --sparse --shallow-since=... <sglang>
  data/cache/sglang` + `git sparse-checkout set test/registered python/sglang/test/ci scripts/ci
  python/sglang/multimodal_gen/test docs/src/snippets/configs .github/workflows`. A fresh partial clone
  batch-fetches historical blobs on first history run (~268 s cold / ~68 s warm in acceptance; current
  clone has 4,980 commits since 2026-09-01). The collector reuses the clone and never invents missing
  history; a failed blob fetch degrades honestly. `--history-days` overrides the history window.
- **NPU PRs** uses `GITHUB_TOKEN`/`GH_TOKEN`/`gh auth token`; Search is rate-limited (authenticated
  30/min). The initial cold backfill (merged 1y + open + 366 upstream daily counts) took ~37 min and 415 Search
  requests. After the first run, collection is incremental: upstream historical UTC days are cached permanently
  (only the two most recent UTC days are refreshed), and merged PRs are cached in
  `data/cache/npu-prs/merged-cache.json` with a 30-day recheck window (config `recheck_days`); a warm run on
  2026-12-25 took **14 requests / 64.5 s** (4 merged recheck pages + 7 open + 3 upstream). `--no-upstream` skips
  the upstream background for a faster merged/open-only run; missing day buckets become warnings/gaps,
  never zero-filled.
- **Day-0** needs no token; it parses `data/cache/sglang/docs/src/snippets/configs/**/*.jsx` statically
  (no recipe code executed) and writes the pending status. When the model list is confirmed, it will read
  `config/day0_models.yml` and map jobs via job→suite→model; workflows are P-02-confirmed, CI pending on
  P-01/P-09.
- **Docker Images** needs no new secret: it uses `GITHUB_TOKEN`/`GH_TOKEN`/`gh auth token` when present
  and otherwise the public GitHub API; Docker Hub is read unauthenticated, and CANN comes from official
  public Ascend pages (cached). Run/`release` calls are bounded and cached under
  `data/cache/docker-images/` (daily Docker Hub snapshots, per-run job cache, workflow-at-ref cache, CANN
  snapshot with a 6 h TTL). A cold run is ~26 GitHub calls; warm runs stay within the 60/h unauthenticated
  limit. Network failures degrade to warnings + `unknown`/pending/`snapshot` states, never fabricated tags.
  `config/docker_images.yml` holds the fixed Phase A matrix, Docker Hub repos, CANN sources and the pending
  rules; it requires no `--config` override in normal use.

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
- `site/api/coverage/overview.json`, `trends-days-30.json`, `trends-days-90.json`,
  `recently-added.json` — Coverage counts/rules/tiers/tests/disabled/history (pending excluded/NPU tiers).
- `site/api/npu-prs/merged-trend.json`, `open.json`, `upstream.json` — 1-year NPU merged PRs + 1-year
  upstream daily counts + current open snapshot (sections pending/Uncategorized).
- `site/api/day0/status.json` — provisional 13-model list (`available:true`, `models_provisional:true`),
  pending `[model_list, required_cells, checkpoint_source]` (P-01/P-09/P-03), parser readiness; required-cell
  summary null until P-09.
- `site/api/docker-images/status.json` — 14-day nightly availability grid (A3/950 manifest columns +
  platform detail), recent runs, signals, workflow matrix, provenance and pending required rules;
  `releases.json` — recent releases compared with their own tag's workflow matrix (v1.0.1 available;
  pre-v1.0.1 unknown); `cann.json` — stable/pre-release CANN rows, CI track (CANN 9.2.0, kernel
  `2026.12.0.post11`), latest/CI-lag and official sources/cache.
- `data/cache/docker-images/` — daily Docker Hub snapshots (`snapshots/YYYY-MM-DD.json`), per-run job
  cache (`jobs/<run_id>.json`), workflow-at-ref cache (`workflows/<ref>--<file>.json`) and the CANN
  snapshot (`cann-snapshot.json`); never published as site assets.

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

Open <http://127.0.0.1:8000/nightly-ci/> (`/` redirects there). Routes: `/summary/`, `/coverage/`,
`/nightly-ci/`, `/day0/`, `/docker-images/`, `/npu-prs/` (Summary and Docker Images added after the
framework release; Day-0/Docker Images carry pending business inputs, and Summary remains four cards). The build
renders `web/templates/` and mirrors `web/static/` into `site/`; generated data under `site/api/` is
preserved, `site/static/` is replaced as a whole. `config/app.yml` holds the site title, default
window (`7`), `home_page`, optional `base_path` prefix, and the ordered `pages` list: each page has an
`id` (template = `<id>.html`), `label`, `path`, optional `icon` (Bootstrap Icons class) and optional
`enabled` flag (default `true`). Disabled pages stay in the navbar as "Coming soon" spans and are not
rendered; enabled pages must have a template. The root redirect uses `home_page` when configured (it
must be an enabled page) and otherwise falls back to the first enabled page. No CDN or external asset
is used; everything under `web/static/` is local:

- `vendor/bootstrap/` — Bootstrap 5.3.0 CSS + JS bundle + MIT license (+ `VERSION`; source-map comments
  stripped so no missing `.map` is requested).
- `vendor/bootstrap-icons/` — Bootstrap Icons 1.11.0 CSS + `fonts/bootstrap-icons.woff2/.woff` + MIT
  license (+ `VERSION`; upstream's 1.11.0 CSS header still says v1.10.5 — the content hash pinned in
  `VERSION` and the tests match the 1.11.0 npm package).
- `vendor/chart.umd.min.js` + `Chart.js.LICENSE.md` — Chart.js 4.6.3.
- `css/amd-style.css` — AMD's `static/css/style.css` (light-only adaptation; unused flatpickr rules
  removed); `css/app.css` — NPU shell additions (NPU badge, disabled nav, banner, updated bar, 404);
  `css/nightly-ci.css` — AMD Nightly CI page inline styles + NPU additions (matrix symbols, file
  details, warning alert, KPI phone wrapping).
- `js/app.js` (shell helpers: appUrl, absolute Last Updated, dynamic GitHub links), `js/nightly.js`
  (controller) and `js/nightly-render.js` (pure, Node-tested render helpers).
- `css/{coverage,day0,npu-prs}.css` and `js/{coverage,day0,npu-prs}.js` (+ `npu-prs-render.js`) — the
  three page implementations (Coverage charts/tables/history, NPU PRs charts/lists, Day-0 pending state
  + recipe readiness).
- `css/docker-images.css`, `js/docker-images.js` (controller) and `js/docker-images-render.js` (pure,
  Node-tested render helpers) — AMD Docker Image Status layout with NPU data (A3/950 manifests, platform
  detail, release images, CANN versions, signals, Copy as image).

## Deploy (GitHub Pages, 20-minute refresh)

- Public repo: <https://github.com/li159362/ascend-sglang-ci-dashboard>
- Internal business/research files (`昇腾SGLang-CI看板*`, `AMD-Day0-*`) are **local-only**, ignored by git, and were purged from the public git history (see HANDOFF); they are not in the remote tree.
- Pages URL: <https://li159362.github.io/ascend-sglang-ci-dashboard/>
  (project Pages; the workflow builds with `--base-path /ascend-sglang-ci-dashboard`).
- Workflow: `.github/workflows/collect-deploy.yml` (restores `data/cache`, updates the
  sglang clone, collects Coverage / NPU PRs / Nightly CI / Day-0, builds, deploys Pages).
  It is triggered by `workflow_dispatch` and by a `*/20` schedule fallback.
- **Docker Images in deploy**: the workflow file intentionally stays unchanged (the current OAuth push
  scope lacks `workflow`). `scripts/build_site.py` runs
  `collector.cli collect docker-images --site site --data data` best-effort when `GITHUB_ACTIONS=true`
  before rendering; the build step has no token env, so the collector falls back to the public GitHub API
  (optional `GITHUB_TOKEN` works if injected) and caches under `data/cache/docker-images/` (restored by the
  existing Actions cache). A collector failure/timeout never fails the build; `site/api/docker-images/` is
  preserved by the build.
- **20-minute guarantee**: GitHub's schedule trigger is best-effort, so the primary
  trigger is an external 20-minute call to `workflow_dispatch`; the Cloudflare Worker in
  `deploy/cloudflare-worker/` does this. Worker free plan: one invocation every 20 min
  (72/day), no server/credit card.
- Secrets (never commit them):
  - GitHub repo secret `SGLANG_READ_TOKEN`: read-only PAT for `sgl-project/sglang`
    (classic `public_repo`, or a fine-grained read token).
  - Cloudflare Worker secret `GH_DISPATCH_TOKEN`: fine-grained PAT on this repo with
    **Actions: Read and write** only.
  - `GITHUB_TOKEN` for Pages is injected by Actions; no setup needed.
- First run: the first collection is cold (NPU PRs ~37 min, Coverage ~4.5 min); run one
  manual `workflow_dispatch` to seed the Actions cache, then start the 20-minute external
  trigger. Warm runs are expected to take a few minutes.
- LIVE: `SGLANG_READ_TOKEN` and the Cloudflare Worker (`ascend-dashboard-cron`, Cron `*/20 * * * *`) are
  configured. Initial seed run completed in ~28 min; warm runs take **~3m11s–3m13s** (runs at 06:40,
  07:00, 07:20 UTC on 2026-12-25), and Pages updates automatically every 20 minutes. Worker health:
  `https://ascend-dashboard-cron.bo1823696.workers.dev/`.

## Tests

```bash
python -m pytest -q
node --test tests/js/nightly-render.test.mjs   # dev-only; optional
```

- `pytest` covers unit tests for all page collectors (time/GitHub/config/source/parser/normalize/log
  parsing/cache/schedule/aggregate/matrix/export), Coverage rules/history, Day-0 recipe parsing/status,
  NPU PRs search/filters/aggregate/upstream, Docker Images config/workflows/Docker Hub/CANN/inference/
  snapshots/export (plus a fixture-driven contract + e2e page + build-hook test), CLI, build, multi-page
  shell; contract tests; and e2e HTTP
  smokes that build/serve loopback pages with fixture or real snapshot files. It does **not** touch the
  network in committed tests. `pyproject.toml` sets `--import-mode=importlib` because `coverage/`,
  `day0/` and `nightly_ci/` each have a `test_*.py` with shared basenames.
- The JS suites exercise the pure render modules (`web/static/js/nightly-render.js` and
  `web/static/js/npu-prs-render.js`) with contract-shaped fixtures; Node 20+ is dev-only. The root
  `package.json` is dev-only (`"type": "module"`, no dependencies, `npm run test:js`) and exists so ESM
  imports resolve on UNC/Windows workspaces. The site has no Node runtime dependency.
- Run all JS suites: `npm run test:js`, or
  `node --test tests/js/nightly-render.test.mjs tests/js/nightly-ai-report.test.mjs tests/js/npu-prs-render.test.mjs tests/js/docker-images-render.test.mjs tests/js/day0-render.test.mjs tests/js/coverage-render.test.mjs tests/js/summary-render.test.mjs`.

As of 2026-12-30 (Docker Images Phase A): `1215 passed, 1 skipped` (pytest; the skip is the optional
live-site Docker snapshot check when `site/api/docker-images/` is absent) and **142 passed** across 7 Node
suites (including 14 Docker Images render tests). Counts grow with new tests. Browser smoke evidence is
local-only (see Acceptance evidence).

## Repository layout

```text
collector/            Python collector (CLI, GitHub client, six page pipelines)
  docker_images/      nightly grid (A3/950 manifests) → Docker Hub + runs/jobs + CANN → export → service
  common/             token resolution + retrying GitHub client, UTC/Asia-Shanghai time helpers
  nightly_ci/         source → normalize → logparse → logs → schedule → aggregate → matrix → export → service
  coverage/           sglang clone → upstream registration parse → rules/tiers/headline → 30/90d history → export
  npu_prs/            GitHub Search buckets → filters → aggregate/upstream → export
  day0/               static recipe parser → required cells/readiness rules → pending status → export
config/               app.yml (shell/pages) + nightly_ci.yml, coverage*.yml, npu_prs.yml, day0_models.yml, docker_images.yml
web/                  Jinja2 templates for all six pages, CSS (AMD style + shell + page CSS), vanilla JS
                      modules, vendored Bootstrap 5.3.0, Bootstrap Icons 1.11.0 and Chart.js 4.6.3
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
  Every run row, the Scheduled/missed placeholder rows and the matrix footer report `slot_coverage`
  (`expected`/`met`/`missed`/`pending`, plus missed and pending slot times). `missed` = expected slot
  passed its grace with no valid run; future/pending slots count in `expected`. Multi-slot lines can have a
  missed slot on a day that also has a run: matrix cells stay run/job outcomes, while the missed slot is
  surfaced on the run row and the matrix's top-level `slot_coverage` strip. Conditional jobs are marked
  `conditional` when absent on a valid-run day; a missed line slot still shows `missing` (line/date
  precedence).
- **Slot coverage (real 14-day snapshot, 2026-12-24 09:09 UTC)**: `npu_nightly` 14 expected / 14 met;
  `npu_nightly_pr` 28 expected / 26 met / 2 missed (local 2026-12-11 04:00 and 2026-12-12 04:00) / 0
  pending; `npu_image` 14 expected / 13 met / 0 missed / 1 pending (local 2026-12-24 22:00). 7-day:
  `npu_nightly` 7/7; `npu_nightly_pr` 14/14; `npu_image` 7 expected / 6 met / 0 missed / 1 pending.
- **Dates**: **all user-facing times/dates are Beijing time (`Asia/Shanghai`, UTC+8)** — final rule
  (2026-12-29). Daily Run Overview rows/date cells, AI report/issue dates, report/PR selectors, the run report
  link and job Cause/In-flight mapping use each run's Beijing local day (`created_at` in UTC+8): run
  52134850847 (2026-12-27T16:05Z) → 12/28 / issue #1; run 52332886488 (2026-12-28T16:06Z) → 12/29 / issue #2.
  The Nightly page locks the shared timezone selector to Beijing (UTC+8) and renders every timestamp in
  Beijing time; the viewer's saved zone preference is restored for the other pages. A cross-midnight run
  belongs to its Beijing start date. Matrix/trend keep the snapshot's Asia/Shanghai days (same zone).
- **Pass rate**: completed valid scheduled runs only, `passed / (passed + failed)`; in-progress and
  cancelled runs are excluded from the denominator. A Daily Run Overview row is one run, so its Pass Rate
  is 100.0% / 0.0% (running while in progress, `—` when cancelled/invalid); the selected-run KPI uses the
  same rule; the trend aggregates runs per day with the same `passed / (passed + failed)`. The build
  line's rate is build/merge run success and never enters test pass rates or the trend.
- **Duration**: a run row/KPI uses `duration_minutes` for completed valid runs (in-progress runs use
  elapsed time from `run_started_at`, like AMD); invalid runs show `—`. The duration trend plots the
  day's total duration of completed valid runs in hours. Runs at 2× the line's window median are marked
  slow (AMD's `slowFactor`).
- **Persistent failures**: a matrix row is tagged `Persistent failure (N fails)` and highlighted when it
  has at least 3 failed days in the window or at least 2 consecutive failed cells ending at the newest
  date. Current real 14-day matrix: 48 rows, 13 persistent rows (7-day: 9).
- **Excluded jobs**: failure-analysis/recommendation jobs are filtered out after normalization and never
  enter run detail, daily counts, `jobs_total`, logs, or the matrix; gate/build/config rows remain.
- **Missing data**: unknown values are `null`/`—`, never `0`. Build-line cells have no test counts. When a
  run exists but its job-list fetch failed (`jobs_total: 0`), the run row and KPI cards show `—` for job
  counts (never `0 passed / 0 failed / 0 skipped`) and keep the `JOB_FETCH_FAILED` warning. When a
  RunRecord carries no jobs but the day/line block covers exactly that one run, the block's daily totals
  are the fallback; multi-run days without embedded jobs stay `—`.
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
- **Lines with no observed runs**: the overview uses `slot_coverage` to render a missed placeholder or a
  `Scheduled` placeholder (next slot time) for a date/line with no run, and the matrix footer reports
  met/missed/pending per line. The matrix still creates rows only from observed jobs, so a line that
  never ran has no matrix rows. `Unknown` remains only in a matrix cell when no cell/schedule evidence
  exists (for example a partial/legacy snapshot).
- **Pending slots**: matrix cells for a not-yet-due slot still render `not_scheduled` (the matrix has no
  `pending` cell state); the overview shows a `Scheduled` placeholder with the next slot time / a
  `N slot(s) pending` badge, and the matrix footer reports pending slots. Real 14-day example: today's
  `npu_image` 22:00 slot was pending at collection time.
- **Missed slots vs matrix `missing` cells**: the real 14-day matrix has 0 `missing` cells because the two
  missed `npu_nightly_pr` slots (2026-12-11 04:00 and 2026-12-12 04:00 Asia/Shanghai) fell on dates where
  the other slot's run existed. Matrix cells express run/job results; the missed slots are reported by
  `slot_coverage` (overview rows `Missed slots: 1` on 12-11/12-12; matrix footer `Missed slots: 2` with
  the local times). This corrected an earlier acceptance claim that all slots were met.
- **Job-list fetch failure rendering**: real collection had 0 job-list fetch failures; the `Jobs: —` state
  for `run_count > 0 && jobs_total == 0` and the `JOB_FETCH_FAILED` warning are covered by JS/unit tests.
- **Deferred UI/scope**: run-number/date search and status filter (`FR-NC-12` Should), clickable trend
  tooltip links (tooltips show values, run counts and durations), 30d, Copy/CSV, Copy as image, timezone
  switching (fixed Asia/Shanghai), live GitHub Status dot (the dropdown/footer link is static), AI
  report cards. `base_path` is builder-tested but was browser-smoked only at the root path; the site is
  local preview only (no deployment/scheduling/CI workflow yet).
- **Browser evidence is local**: the CDP smoke script (`ui_clone_smoke.py`), check output
  (`ui-clone-smoke.txt`), screenshots (`ui-clone-amd-*.png`) and report (`ui-clone-amd-report.md`) live
  under `.superpowers/sdd/2026-12-24-nightly-ci/` (gitignored). The AMD-clone smoke passed **80/80**
  checks on the real 3-line 14d/7d snapshot (line filter, row click + KPI, run select, trend metric,
  hide trend, matrix filters, warnings, 14d missed slots, 500px, loading/error/empty/404, no console
  errors, no NVIDIA/NV in the DOM). The build is also covered by pytest + Node render tests + loopback
  e2e.
- **Coverage pending/limits**: NPU-Excluded rules (P-06) and NPU tier mapping (P-07) are pending; excluded/gap are
  `null` and NPU tiers are pending while the CUDA tier rules are configured by naming. Because matching is
  by file path (NQ-14 A), only 1 NPU file overlaps NVIDIA, so the enabled headline is **0.05%** (1 / 2,030);
  this is not an overall NPU coverage measurement; raw counts and NPU-only 271 are shown alongside. The
  90-day history applies the current parser/rules to reconstructed past trees (validated against
  historical `ci_register.py`), and cold history runs batch-fetch ~18k blobs. `recently-added.json` is an
  envelope object with `changes` (not a bare array); the page consumes it.
- **NPU PRs pending/limits**: only the main repo and `label:npu` are active; other repos (P-04) and
  sections (P-05) are pending. Sections show Uncategorized until rules arrive; a PR may belong to
  multiple sections once configured. Real PR titles/labels mention NVIDIA/AMD/ROCm and are kept verbatim
  (label-only inclusion). The first full backfill needs 366 daily Search calls (~37 min); historical days are then
  cached permanently and only the last two UTC days refresh. Merged PRs use a cache with a 30-day recheck
  window; a warm run is 14 requests / 64.5 s. The open snapshot (7 pages) now dominates warm cost.
  `--no-upstream` runs faster with an explicit gap. 2y is clamped to the available 1y and labelled.
- **Day-0 pending**: model list (P-01), required recipe cells (P-09) and checkpoint list/source (P-03) are pending;
  workflows P-02 are confirmed (3 workflows; full manual separate); required cells currently provisional as all
  static A3/A5 cells of matched recipes;
  the page is an intentional pending/empty state (no models, summary `—`). Recipe parser stats are
  readiness-only; 66 dynamic `supportedHardware` configs, 4 dynamic `cells`, 6 A3/A5 recipes without static
  cells and 47 function `runModes` are not guessed. No Model Inventory gate; checkpoint links only;
  missing image is non-blocking.
- **Docker Images (Phase A) limits**: required image sets are pending, so the page shows the workflow
  matrix (A3/950 manifests) as a technical expectation and never a "missing required" verdict. Docker Hub
  only exposes current tags and the nightly `main-*` tag is mutable: past days are inferred from the tag's
  last-updated date, after-run daily snapshots (history starts with the first collection; there was no
  earlier snapshot) and the run's build/merge jobs; inferred cells are dotted and unknown stays unknown.
  Real 12/29 example: a3-amd64 updated, both manifests stale (12/28) → failed; 12/28 all available; 12/30
  not yet run. Release images compare each tag's own workflow; pre-v1.0.1 releases built to
  `lmsysorg/sglang` and are unknown here (not missing); v1.0.1 is available 2/2. CANN stable 9.2.5 is
  newest, CI tests 9.2.0 (59-day lag); beta 9.3.0-beta.2/9.3.0-beta.1/9.2.0-beta.2 are separate; the
  release-notes page is anti-bot blocked (product bulletins + download history are the parsed sources;
  cache TTL 6 h). The deploy workflow file is unchanged: collection runs from the `build_site.py` Actions
  hook using the public GitHub API (60/h) with job/workflow caches, so a cold first run is bounded (~26
  calls). Signals are technical (build/merge failed, stale/missing tag, pending, release failed), not
  business-required alerts.
- **Pending business items**: `待业务确认` sheet P-01..P-10 (P-02 workflows answered; P-10 temporary provisional
  model list; P-01/P-03/P-04..P-10 open) are the only remaining business inputs; the framework renders pending/empty states for them, and the
  corresponding config fields are placeholders ready to fill.
- **Nightly framework note**: current Nightly snapshot is from the 3-NPU-line data (53 runs / 1,239 jobs,
  11 fetched-or-cached logs, one failed log; see earlier bullets). Nightly's existing limitations above
  still apply.
- Logs are fetched on demand from GitHub, which retains Actions logs for a limited period; very old runs
  cannot be backfilled.

## Acceptance evidence

- Multi-page shell (2026-12-24): `.superpowers/sdd/2026-12-24-nightly-ci/shell-multipage-report.md`,
  smoke log `shell-smoke.txt`, screenshots `shell-{coverage,day0,npu-prs,nightly-ci}-{1440,500}.png`
  (local, gitignored).
- AMD Nightly CI clone (2026-12-24): `.superpowers/sdd/2026-12-24-nightly-ci/ui-clone-amd-report.md`,
  smoke log `ui-clone-smoke.txt`, screenshots `ui-clone-amd-1440.png`, `ui-clone-amd-full.png`,
  `ui-clone-amd-14d.png`, `ui-clone-amd-14d-full.png`, `ui-clone-amd-500.png`,
  `ui-clone-amd-500-full.png`, `ui-clone-amd-error.png`, `ui-clone-amd-empty.png`,
  `ui-clone-amd-404.png` (local, gitignored).
- `docs/design/04-review-log.md` §3 — historical real-data smoke commands, counts, warnings, cache reuse,
  browser checks, AC mapping, and deferred items (recorded before the NVIDIA comparison lines were removed;
  §3.9 corrects the final whole-branch review findings). Current 3-line NPU snapshot evidence is in
  `HANDOFF.md` §3.1 and `.superpowers/sdd/2026-12-24-nightly-ci/remove-nvidia-report.md` (local).
- `HANDOFF.md` — current project state, how to run, and next steps (updated with the review fix wave).
- Full Task 15 report and final review-fix report/artifacts:
  `.superpowers/sdd/2026-12-24-nightly-ci/` (local, gitignored): `task-15-report.md`,
  `final-fix-report.md`, `final-fix-collect-stdout.json`, `final-fix-real-analysis.txt`,
  `final-fix-smoke.txt`, `final-fix-npu-nightly-pr-14d.png`.

- Multi-page framework (2026-12-24): `docs/plans/2026-12-24-multi-page-framework.md`,
  `.superpowers/sdd/2026-12-24-nightly-ci/{coverage,npu-prs,day0}-report.md`, page screenshots
  `coverage-*.png`, `npu-prs-*.png`, `day0-*.png` and smoke logs (local, gitignored). Real data in
  `site/api/coverage/` (sglang `85f2e2f…`), `site/api/npu-prs/` (1,541 merged / 616 open / 18,572
  upstream) and `site/api/day0/status.json` (pending; 240 recipes parsed).
- Business confirmations: local-only `昇腾SGLang-CI看板-需业务确认事项.xlsx` — `补充确认事项` (21 answered) and
  `待业务确认` (8 pending), not committed; decisions are summarized in `docs/design/05-decisions.md` §7.
- Docker Images (2026-12-30, real 14-day collection): `.superpowers/docker-images/` (local, gitignored):
  `smoke.txt` (headless-Chrome smoke **50/50** on the real snapshot: grid 14 days, 12/29 failure +
  a3-amd64 available + stale manifests, signals, release v1.0.1/unknown old releases, CANN 9.2.5 vs CI
  9.2.0, superseded toggle, expandable platform rows, error state), `docker-images-1440.png`,
  `docker-images-500.png`, `docker-images-error.png`; collector output
  `/tmp/docker-images-site/api/docker-images/` (real Docker Hub 6+6 tags, GitHub runs/jobs/releases,
  official CANN pages). The live-site contract check validates `site/api/docker-images/` when present.

## Documentation map

- Spec: `docs/specs/002-nightly-ci/spec.md` (frozen v1.0)
- Decisions: `docs/design/05-decisions.md`
- Data contract: `docs/design/02-data-contracts.md`
- Architecture: `docs/design/01-architecture.md`
- Implementation plan: `docs/plans/2026-12-24-nightly-ci.md`, `docs/plans/2026-12-24-multi-page-framework.md`
- Review log / acceptance evidence: `docs/design/04-review-log.md`
- Other specs: `docs/specs/001-coverage/spec.md`, `003-day0/spec.md`, `004-npu-prs/spec.md`
- Business confirmations: local-only `昇腾SGLang-CI看板-需业务确认事项.xlsx` (not committed)
- Handoff: `HANDOFF.md`

- **P-11 临时 required（2026-12-26，未 push）**：Day-0 required 暂按 模型/子模型 + 硬件（A3/A5；A2 不排除）；Nightly 多机 job 归 A3；Day-0 CI 分 22 dedicated / 14 shared，20/22=90.9%，8 passing / 2 failing / 3 shared_only；矩阵 A2/A3/A5；required 13（covered 8 / missing 5 / shared_only 2 / passing 4 / failing 2 / not_required 26）；P-09 正式仍待。确认粒度列表见根目录 `昇腾SGLang-CI看板-确认粒度列表.xlsx`（本地、不 push）。

### 2026-12-29 feature wave (user-confirmed)

- **Nav/Summary**: added `/summary/` (AMD Summary layout; 4 cards using only existing Coverage/Nightly/Day-0/NPU PRs JSON; `home_page` remains Nightly); removed Benchmarks, Docker Images and Runner Health nav entries (not built). Nav was Summary, Coverage, Nightly CI, Day-0, NPU PRs; **2026-12-30: Docker Images restored** (see below), so nav is now Summary, Coverage, Nightly CI, Day-0, Docker Images, NPU PRs.
- **Coverage**: card 4 is now **All Registrations** (all registered tests, e.g. 5,653; disabled count kept in caption/tooltip — 131); P-06/P-07 remain pending.
- **NPU PRs**: collects/displays **Co-authors, Reviewers, Merged, Updated** via batched read-only GraphQL (REST fallback, persistent per-PR role cache); full-year role backfill not yet run; first-100 review/commit cap flagged; other repos/sections remain P-04/P-05 pending.
- **Day-0**: CI image selector uses cookbook recipe images (5 images / 7 models; CI results are not filtered by image because CI jobs carry no image metadata); **Cause/Fix** badges link AI-report problems/PRs via exact job id / multi-node case / exact test file (6/8 problems mapped; 2 unmapped honest); deployment/HF/business items stay pending.
- **Nightly**: added run search (id/date/commit/status/workflow, multi-token) + status filter; Cause & Fix now filters by **workflow** (`All workflows / Nightly Test / PR Test / Workflow unknown`) alongside kind; issue comments render with toggle; AI reports now carry `prs[].workflow(s)` and `issue_comments`.
- **AI automation (bot repo)**: `.github/workflows/npu-ci-ai-automation.yml` does hourly change-triggered flow (schedule **disabled**, manual `workflow_dispatch` only); `prepare` compares signatures and only changed days invoke OpenCode; evidence-first publish + per-problem deep matrix + merge + timeline gate; issue comments read-only; secrets `VOLC_API_KEY`/`VOLC_BASE_URL` (optional `SGLANG_READ_TOKEN`); see bot `docs/ai-automation.md`. Deep results are not published until the workflow is enabled/verified; current #1/#2 remain evidence-based.
- **Deep local test (12/29)**: ~22 min, 1.69 MB; found #54400 (timeline valid, LOW) and #53224 (invalid for first fail — rejected by gate); fix #62653/#62487 candidates; missed #62322, so evidence+deep merge is required.
- **Deliberately not done**: Docker/PR-triggered AI scope, AI history backfill, full 14-day logs, 30d/Copy/CSV/live status, and the other 3 nav pages.

**Summary Nightly headline precision (2026-12-29)**: the Nightly card no longer uses parsed-test pass rate as the primary number. It aggregates all 3 workflows' latest finished runs; primary is jobs/run outcome (e.g. 81/95 jobs, Run failed, 6 failed jobs), tests parsed are secondary; per-row and 7-day dots use job/run outcome; failed workflows/jobs are auto-expanded in Needs attention. (AMD's current Summary uses a single hardcoded headline workflow + test pass rate; this is a deliberate accuracy deviation.)


**2026-12-30 automation sync**: bot fast/deep workflows commit public exports to `li159362/ascend-sglang-ci-bot/phase3/export/`; dashboard `build_site.py` (in Actions) invokes `scripts/fetch_ai_reports.py` to update `ai-reports/` before the build/deploy. Live index now includes 2026-12-30 (issue #3). Fast is hourly at `0 * * * *`; deep is dispatch-only async; deep results gate/merge before publish. The dashboard deploy workflow file itself was not modified (OAuth push scope limitation).


### 2026-12-30 Docker Images page (Phase A)

- **Nav**: restored **Docker Images** (`/docker-images/`, `bi-box-seam`) in AMD order: Summary, Coverage,
  Nightly CI, Day-0, Docker Images, NPU PRs. Benchmarks and Runner Health stay removed; Summary content
  remains the four existing-page cards (Docker is not in Summary).
- **Collector**: new `collector/docker_images/` (config, workflows, Docker Hub, CANN, inference, releases,
  export, service, public GitHub client) + `config/docker_images.yml` + CLI
  `python -m collector.cli collect docker-images --site site --data data` (`--days`, `--releases-limit`,
  `--now`, `--config`). No new required secrets: token optional, public GitHub API fallback; Docker Hub
  unauthenticated; official CANN pages cached. Publishes `site/api/docker-images/{status,releases,cann}.json`
  and caches under `data/cache/docker-images/`.
- **Page**: `web/templates/docker-images.html`, `web/static/js/docker-images.js`,
  `web/static/js/docker-images-render.js`, `web/static/css/docker-images.css`; AMD Docker Image Status
  structure (header + Docker Hub/Nightly/Release workflow buttons + Copy as image + Last Updated/timezone;
  Nightly Image Availability 14-day grid with only the two manifest columns A3/950 + expandable platform
  builds; Recent Workflow Runs; Signals; Release Images (NPU); CANN Versions with stable vs pre-release,
  newest, CI track, not-in-CI and superseded toggle; loading/error/empty states).
- **Semantics**: statuses are technical (`available`/`failed`/`missing`/`pending`/`not_run`/`unknown`;
  release `not_built`); no complete/incomplete or missing-required business verdicts. Required image sets
  stay pending (`rules.required_images` / `required_release_images`), expectations are labelled workflow
  matrix. Old releases before v1.0.1 are unknown (workflow built to `lmsysorg/sglang`). Nightly past days
  are inferred from current tags, after-run snapshots and build/merge jobs; inferred cells are dotted and
  `unknown` where inference is impossible.
- **Deploy**: `.github/workflows/collect-deploy.yml` is unchanged; `scripts/build_site.py` runs the Docker
  collector best-effort only when `GITHUB_ACTIONS=true` (before rendering), using the public GitHub API
  (the build step has no token env) and the existing `data/cache` Actions cache.
- **Tests**: `tests/unit/docker_images/*` (config, workflows, Docker Hub, public GitHub client, CANN,
  inference, service, export), `tests/unit/test_docker_images_build_hook.py`,
  `tests/contract/test_docker_images_contract.py`, `tests/e2e/test_docker_images_page.py`,
  `tests/js/docker-images-render.test.mjs`; nav assertions updated in `test_multipage_shell`,
  `test_build_site`, `test_site_and_data`, `test_shell_parity`, `test_summary_page`. Verified:
  `pytest` **1215 passed, 1 skipped**; Node **142 passed**; headless-Chrome smoke **50/50** on the real
  2026-12-30 snapshot; local `build_site` OK. No deploy, no commit/push.
