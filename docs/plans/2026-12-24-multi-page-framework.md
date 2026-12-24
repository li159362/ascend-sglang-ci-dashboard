# Multi-page NPU Dashboard Framework Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the Nightly-only dashboard into the shared four-page NPU dashboard framework (Coverage, Nightly CI, Day-0, NPU PRs) with AMD-parity layout, pending-aware modules, and real non-blocked data so business answers can be plugged in quickly.

**Architecture:** Keep the A1 static-snapshot architecture: Python collectors write JSON under `site/api/<page>/`; Bootstrap 5.3 + local icons/Chart.js pages read those JSONs; all pages share the existing AMD-style shell. Rules are config-driven; pending rules/inputs produce `null`/`pending` states rather than guessed numbers.

**Tech Stack:** Python 3.12 (`requests`, `PyYAML`, `Jinja2`, `pytest`), static HTML + ES modules, local Bootstrap 5.3.0, Bootstrap Icons 1.11.0, Chart.js 4.6.3.

**Spec:** `docs/design/02-data-contracts.md` §8 (framework v1), `docs/design/05-decisions.md` §7, pending sheet `待业务确认` in `昇腾SGLang-CI看板-需业务确认事项.xlsx`, and existing per-page specs.

## Global Constraints

- AMD parity: every page mirrors its AMD counterpart's layout/controls/visual language; NPU-only data; no NVIDIA pipelines.
- Do not guess pending business items: model list, Day-0 workflows, checkpoint list/source, NPU PR repo scope, PR sections, NPU-Excluded, NPU tier mapping, rule owners. Use `pending`/empty states and list them on the page.
- Confirmed rules: Coverage file-path matching, enabled-only headline, `multimodal_gen` included/separate, `full-*` included manual, empty-suite separate/unknown, no workflow-matrix parsing, Trends/Recently Added with 30/90-day history; NPU PRs `label:npu`, 1 year, `merged_at`, open snapshot, upstream background line, main repo only, sections pending; Day-0 required cells from cookbook recipe, no Model Inventory gate, checkpoint links only, missing image non-blocking.
- No external CDN/fonts/images; local Chart.js + Bootstrap assets. Token never in repo/logs. Generated `site/`/`data/` are gitignored.
- TDD, frequent commits, no `site/`/`data/`/`.superpowers/` commits; no Zone.Identifier.

## Review Focus

- Empty/missing API file: page must show clear empty/error state, not crash or fabricate 0.
- Pending rule/module (excluded, NPU tiers, PR sections, Day-0 model list): page must show pending, not 0% or empty list pretending to be complete.
- Coverage file-path matching with near-empty intersection: page must surface raw counts + NPU-only count + caveat; headline must not be misread as overall NPU coverage.
- Home/missing/corrupt `day0_models.yml` or no sglang clone: collector reports actionable warning; no partial invalid JSON.
- NPU PRs Search API cap/rate limit: bucketed collection must be complete or explicitly mark coverage gaps/degraded.
- Base path and 500px: all new pages must work under non-empty `base_path` and narrow widths.

---

### Task 1: Pending business sheet (complete)

- [x] Added `待业务确认` sheet with P-01..P-08, current handling, post-confirmation landing, answer column. Committed `2beea0c`.

### Task 2: Shared multi-page shell + placeholder routes

**Files:** `config/app.yml`, `scripts/build_site.py`, `web/templates/base.html`, `web/templates/{coverage,day0,npu-prs}.html` placeholders, `web/static/js/{coverage,day0,npu-prs}.js` placeholders, `web/static/css/{coverage,day0,npu-prs}.css` placeholders, `tests/unit/test_build_site.py`, `tests/unit/test_multipage_shell.py`.

**Interfaces:** enabled pages in AMD order: `coverage`, `nightly-ci`, `day0`, `npu-prs`; disabled future tabs `summary`, `benchmarks`, `docker-images`, `runner-health`; `home_page: nightly-ci`. Build renders enabled pages and root redirect. Nav from config pages (icons, disabled spans).

- [ ] Config/build/nav/page placeholders + tests.
- [ ] Commit `feat: add multi-page shell and placeholder routes`.

### Task 3: Coverage collector + page

**Files:** `collector/coverage/{__init__,config,source,parser,rules,history,service,export}.py`, `config/coverage.yml`, `config/coverage_tiers.yml`, `config/coverage_excluded.yml` (pending rules), `web/templates/coverage.html`, `web/static/js/coverage.js`, `web/static/css/coverage.css`, tests.

**Interfaces:** `collect_coverage(client, config, site_dir, data_dir, now, history_days=None) -> dict`; config loader; source uses `data/cache/sglang`; outputs `site/api/coverage/overview.json`; history files `trends-days-30.json`, `trends-days-90.json`, `recently-added.json` when available; pending flags in `rules` + `pending`.

**Scope v1:** counts/backend/folder/suite/disabled, mm_gen/full/empty-suite handling, file-path matching (A), enabled-only headline, CUDA tiers by naming, NPU tiers/excluded/gap pending, history 30/90 + Recently Added if feasible (D); page mirrors AMD Coverage sections with pending states and caveats.

### Task 4: NPU PRs collector + page

**Files:** `collector/npu_prs/{__init__,config,search,filters,aggregate,service,export}.py`, `config/npu_prs.yml`, `web/templates/npu-prs.html`, `web/static/js/npu-prs.js`, `web/static/css/npu-prs.css`, tests.

**Interfaces:** `collect_npu_prs(client, config, site_dir, data_dir, now, history_days=None) -> dict`; outputs `site/api/npu-prs/merged-trend.json`, `open.json`, `upstream.json`; config main repo, label npu, 365d, upstream background, sections pending.

**Scope v1:** Search bucketing (month/day), merged 1y + open snapshot + upstream daily background; authors/day stats; sections uncategorized/pending; page mirrors AMD PR Tracker sections (cards, Merged per Day with upstream, authors, lists) with repo-scope/sections pending notes.

### Task 5: Day-0 recipe parser + pending page

**Files:** `collector/day0/{__init__,config,recipes,service,export}.py`, `config/day0_models.yml` (empty models + pending metadata), `web/templates/day0.html`, `web/static/js/day0.js`, `web/static/css/day0.css`, tests.

**Interfaces:** `collect_day0(client, config, site_dir, data_dir, now) -> dict`; output `site/api/day0/status.json` with `available`, `models`, `pending`, `summary`, `sources`; recipe parser extracts cells/images/checkpoints from `data/cache/sglang/docs/src/snippets/configs/**/*.jsx`; model list pending → empty page with pending cards; CI mapping pending.

### Task 6: CLI + integration + docs

**Files:** `collector/cli.py`, `tests/unit/test_cli.py`, `README.md`, `HANDOFF.md`, `docs/design/04-review-log.md` (acceptance section), `config/app.yml`, site build; maybe `tests/e2e/test_multipage_site.py`.

- [ ] CLI targets `coverage`, `npu-prs`, `day0` (and `all`); optional `--history-days`; preserve nightly behavior.
- [ ] Build all four pages; collect real Coverage + NPU PRs (current/1y), Day-0 empty pending; run tests/e2e; screenshots; update docs and pending list.
- [ ] Whole-branch review/fix; commit.

## Execution Order

1. Task 2 shared shell (in progress, subagent `shell-multipage`).
2. Tasks 3/4/5 in parallel after shell (disjoint collector/page files; shared CLI wired in Task 6).
3. Task 6 integration, tests, docs, review.
