# 数据契约（草案 v0.1）

> 状态：草案（2026-12-23）— 字段/口径随 `03-open-questions.md` 答复更新；冻结前可调整。
> 唯一权威：页面、采集器、测试都以此文档为准；其他文档只引用，不重复定义字段。
> 通用规则见 [项目宪法](../sdd/constitution.md)、[架构设计](01-architecture.md)。

## 1. 通用约定

### 1.1 文件与路径

| 页面 | 发布文件（`site/api/` 下） | 说明 |
|---|---|---|
| Coverage | `coverage/overview.json`；可选 `coverage/trends-days-30.json`、`coverage/recently-added.json` | 单页主数据 |
| Nightly CI | `nightly-ci/status-days-7.json`、`nightly-ci/status-days-14.json`；`nightly-ci/runs/<run_id>.json` | 窗口数据 + 按 run 详情 |
| Day-0 | `day0/status.json` | 单页主数据 |
| NPU PRs | `npu-prs/merged-trend.json`、`npu-prs/open.json`（可选 `npu-prs/upstream.json`） | 主趋势 + 当前 open |
| Docker Images | `docker-images/status.json`、`docker-images/releases.json`、`docker-images/cann.json` | 夜间镜像 14 天网格、Release 镜像、CANN 版本（§9） |
| 公共 | `build-info.json` | 构建版本、schema 版本、更新时间、git sha |

- 发布 JSON 的原子写：先写同目录临时文件、`chmod 0644` 后再 `os.replace`，静态服务器以其他用户运行时仍可读。`data/` 下的日志缓存文件同样在替换前 `chmod 0644`（`export.py`、`logs.py`）。

### 1.2 公共信封（所有发布 JSON 必带）

```json
{
  "schema_version": "0.1",
  "generated_at": "2026-12-23T12:00:00Z",
  "timezone": "Asia/Shanghai",
  "source": {"repo": "sgl-project/sglang", "commit": "<sha>", "collected_by": "collector-cli"},
  "degraded": false,
  "warnings": [
    {"code": "SOURCE_FETCH_FAILED", "message": "…", "source": "…", "at": "2026-12-23T12:00:00Z"}
  ]
}
```

- `generated_at` / `at`：UTC，ISO 8601，带 `Z`；页面负责按显示时区格式化。
- `timezone`：本数据中「日期聚合」所用时区（`Q-E6` 确认；建议 `Asia/Shanghai`）；同时可带 `display_timezone` 默认值。
- `degraded`：任一关键来源失败/部分缺失时为 `true`；页面显示提示条，**不隐藏已有数据**。
- `warnings`：可展示给用户的降级/口径提示；每条有稳定 `code`。Nightly CI 当前使用的 `code`：`LINE_FETCH_FAILED`、`JOB_FETCH_FAILED`、`LOG_FETCH_FAILED`、`LOG_PARSE_FAILED`（单 job 日志解析抛异常，已隔离，不中断其他 job）、`LOG_UNPARSED`、`LOG_FETCH_CAPPED`（有界冒烟选项 `--max-log-jobs` 截断日志时触发）、`RUN_ID_MISSING`；出现任一 warning 时 `degraded=true`。
- `source.commit`：用于 Coverage/Day-0 的 sglang main commit；Nightly CI 覆盖多条 workflow、多个 commit，不存在单一 main commit，固定发布空字符串 `""`（不写 `null`）；每个 run 的 commit 记录在 run 记录的 `head_sha` / run 详情的 `head_sha`。

### 1.3 值语义

- 缺失：`null`（明确未知/未取到）；**禁止**用 `0`、`""`、旧值、AMD 值代替。
- 未配置规则：`null` + 对应模块 `rules.<module>.status = "pending"`；页面显示「规则待确认」，不计算（各模块独立，见 §2.1）。
- 计数单位：字段名显式：`_files`（唯一文件数）、`_registrations`（登记条数）、`_runs`、`_jobs`、`_tests`；无后缀的计数在字段 `description`/文档中定义。**禁止**把文件数和登记条数混在同一字段。
- 枚举值：所有 `status`/`conclusion` 映射到固定枚举（见 §6），未知值不得静默映射为 success。

---

## 2. Coverage — `api/coverage/overview.json`

### 2.1 顶层

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| 公共信封 | — | 是 | 见 §1.2；`source.commit` 为 sglang SHA |
| `source_config` | object | 是 | `multimodal_gen_included`（bool，待 `Q-B7` 定默认）、`parser`、`parser_version`、`excluded_rules_version`、`tier_rules_version`、`summary_source`（建议 `recomputed_from_registrations`）、`consistency`（`{ok, backend_vs_breakdown, checked_at}`） |
| `rules` | object | 是 | 分模块规则状态，可分批确认：`excluded` / `tiers` / `headline` / `mapping` 各自 `{status: "pending"|"configured", version, form?, pending_reason?}`；`pending_reasons` 为汇总数组；`mapping` 指 Q-B8 的可比匹配键 |
| `summary` | object | 是 | 见 §2.2 |
| `backend_summary` | object | 是 | `{backend: {total, enabled, disabled, per_commit, nightly}}`（来自上游 parser；字段含义以 parser 为准并在页面解释） |
| `folder_summary` | object | 是 | `{folder: {CUDA, AMD, NPU, CPU, ..., total}}` |
| `tiers` | object \| null | `rules.tiers` 就绪后必填 | 见 §2.3；`rules.tiers.status != configured` 时为 `null` |
| `tests_by_folder` | object | 是 | `{folder: {total, backends: {backend: [TestRecord]}}}` |
| `tests_by_suite` | object | 是 | `{backend: {total, enabled, disabled, suites: {suite: {total, enabled, disabled, est_time, type, tests: [SuiteTest]}}}}` |
| `disabled_tests` | array | 是 | `[DisabledRecord]` |
| `npu_excluded` | array \| null | 规则就绪后必填 | `[ExcludedRecord]`；未配置规则为 `null` |
| `npu_gap` | array \| null | 规则就绪后必填 | `[GapRecord]`；未配置规则为 `null` |
| `npu_gap_summary` | object \| null | 同上 | `{files, registrations, by_tier: {...}, by_folder: {...}}` |

> **Q-B8 说明**：`npu_gap`/`ExcludedRecord` 当前按「文件」建模是暂定；若业务选择模型×场景映射或集合计数，记录/汇总单位可能改为映射单元并升级契约（v0.2）。匹配键未定前 `npu_gap=null`，不得按文件路径硬算。
| `history` | object | 否 | 预留；本期可无 |

规则状态示例（分模块独立，不要求同时就绪）：

```json
"rules": {
  "mapping": {"status": "pending", "pending_reason": "Q-B8 可比匹配键未定义"},
  "excluded": {"status": "pending", "version": null, "pending_reason": "Q-B4 规则待业务确认"},
  "tiers": {"status": "pending", "version": null, "pending_reason": "Q-B5 映射待确认"},
  "headline": {"status": "pending", "metric": null, "unit": null, "formula": null},
  "pending_reasons": ["MAPPING", "EXCLUDED", "TIERS", "HEADLINE"]
}
```

- 各模块独立：例如 tier 规则先到位可先出 tiers，不必等 excluded/headline；`tiers`/`npu_excluded`/`npu_gap` 的 null 语义见各自字段。
- 上游 `ci_coverage_report.py --output-format json` 的 tests 记录不含 `path`；本契约的 `path` 由采集器通过 AST/仓库文件补全，无法补全时为 `null`（不得编造）。
- **Q-B8 匹配键未定前**：`mapping.status = pending`，`npu_gap = null`、`comparable_cuda_* = null`、`headline_pct = null`；不得按文件路径擅自计算 gap。

### 2.2 `summary` 字段

> 计数单位与 headline 口径待 `Q-B6` 确认；以下字段名先固定，页面按配置显示，**不允许同名不同口径**。
> 一致性（`Q-B23`）：`summary`/`backend_summary`/`folder_summary` 必须由同一批明细重算并校验；旧 mirror 曾出现 `backend_summary.NPU=358` 与明细 354 不一致。当前（2026-12-23）NPU 362 注册条数对应 306 唯一文件（285 个有 enabled 注册）、52 个重复注册文件；页面按单位说明展示。

| 字段 | 类型 | 说明 |
|---|---|---|
| `npu_registered_files` / `npu_registered_registrations` | int | NPU 登记（唯一文件数 / 登记条数） |
| `npu_enabled_files` / `npu_enabled_registrations` | int | NPU 启用（不含 disabled；是否含 full-*/multimodal/空 suite 由口径配置决定） |
| `npu_disabled_files` / `npu_disabled_registrations` | int | NPU 禁用 |
| `cuda_registered_files` / `cuda_registered_registrations` | int | NVIDIA/CUDA 登记 |
| `cuda_enabled_files` / `cuda_enabled_registrations` | int | NVIDIA/CUDA 启用 |
| `comparable_cuda_files` / `comparable_cuda_registrations` | int \| null | 扣除 NPU-Excluded 后的可比 NVIDIA 集合（`mapping` + `excluded` 就绪后）；单位为 files/registrations 或映射单元（Q-B8） |
| `npu_excluded_files` / `npu_excluded_registrations` | int \| null | NPU-Excluded（规则就绪后） |
| `npu_gap_files` / `npu_gap_registrations` | int \| null | NPU Gap（规则就绪后）；公式见宪法 §4.6 |
| `coverage_pct_registered` | number \| null | 按 registered 口径的覆盖率；公式写入 `rules.headline.formula`，Q-B6/Q-B8 未定前为 null |
| `coverage_pct_enabled` | number \| null | 按 enabled 口径的覆盖率；公式同上 |
| `headline_metric` | string \| null | `registered` / `enabled`（页面主指标口径） |
| `headline_unit` | string \| null | `files` / `registrations` / `mapping_units`（Q-B6/Q-B8） |
| `headline_pct` | number \| null | 与 `headline_metric` 对应；mapping/headline 未就绪时为 null |
| `units` | object | `{"files": "unique test files", "registrations": "registry records"}` |

记录结构：

```json
TestRecord = {
  "filename": "test_npu_qwen3_8b.py",
  "path": "test/registered/npu/llm_models/test_npu_qwen3_8b.py",
  "folder": "npu",
  "suite": "extra-a-test-npu",
  "est_time": 120,
  "status": "per-commit" | "nightly" | "disabled",
  "disabled_reason": null | "…"
}
SuiteTest = {
  "filename": "…", "path": "…", "folder": "…", "est_time": 120,
  "status": "per-commit" | "nightly" | "disabled", "disabled_reason": null | "…"
}
DisabledRecord = {
  "filename": "…", "path": "…", "backend": "NPU" | "CUDA" | "AMD" | "CPU" | "…",
  "suite": "…", "folder": "…", "nightly": true, "reason": "…"
}
ExcludedRecord = {
  "filename": "…", "path": "…", "folder": "…", "suite": "…",
  "reason": "…", "est_time": 36, "nightly": false,
  "rule_id": "EX-001", "rule_source": "business-confirmed" | "inferred"
}
GapRecord = {
  "filename": "…", "path": "…", "folder": "…", "tier": "core"|"extra"|"kernel"|"unknown",
  "suite": "…", "est_time": 120, "nightly": true
}
```

### 2.3 `tiers`

```json
{
  "core": {"cuda": {"per_commit": 295, "nightly": 98}, "npu": {"per_commit": 0, "nightly": 0},
           "cuda_enabled": 393, "npu_enabled": 0, "nv_only": {...}, "gap": {...},
           "coverage_pct": 0.0},
  "extra": {...}, "kernel": {...}, "total": {...},
  "unmapped": {"npu_registrations": 0, "note": "…"}
}
```
- 规则未配置：`tiers = null`；页面显示「NPU tier 映射待业务确认」。tier 规则与 excluded/headline 可分批确认（`rules.tiers`/`rules.excluded` 各自 status）。
- `cuda_rules` 若确认沿用 NVIDIA 命名分层，须在 `config/coverage_tiers.yml` 固化并标来源（Q-B5）；未确认时 CUDA 列同样 `unknown`，不擅自套 AMD 规则。
- 每条映射规则与版本记录在 `rules`；未命中 tier 的记录进入 `unknown`/`unmapped`，不得强行归类。

### 2.4 规则配置文件（示意）

`config/coverage_excluded.yml`：

```yaml
version: 1
source: "待业务确认"
rules:
  - id: EX-001
    reason: "Hardware-specific suite (…)"
    match:
      backend: CUDA
      suite_regex: "^base-b-test-4-gpu-b200$"
      filename_regex: ".*"
      folder: []
      nightly: false
```

`config/coverage_tiers.yml`：

```yaml
version: 1
source: "待业务确认"
rules:
  - id: TIER-001
    tier: core
    match: {suite_regex: "^extra-a-test-npu$"}
  - id: TIER-002
    tier: kernel
    match: {folder_regex: "^(kernels|unit)$"}
```

- 匹配顺序：按文件顺序、首条命中（first-match），未命中 → `unknown`；规则默认不写（等业务确认）。
- 规则需带 `source`/`version`，输出到 JSON；便于审计与复核。

### 2.5 可选文件

- `coverage/trends-days-30.json`：`{dates: [{date, npu_enabled_files, npu_registered_files, coverage_pct, ...}]}`；仅在 `Q-B8` 确认后生成。
- `coverage/recently-added.json`：`[{path, change_type, author, pr, date, registered_backends, coverage_impact}]`；仅在 `Q-B9` 确认后生成。

---

## 3. Nightly CI

### 3.1 文件

> **已确认线路（2026-12-24；同日修订）**：`npu_nightly`（nightly-test-npu，test）、`npu_nightly_pr`（nightly-pr-test-npu，test）、`npu_image`（release-docker-npu-nightly，**image_build**）。按用户 2026-12-24 新标准（根 `AGENTS.md`），NPU 看板只展示 NPU 线路，NVIDIA 对照线已移除；`workflows`、`health`、`job_status_matrix`、`runs/*.json` 均只含这 3 条线路。仅统计 `event=schedule`；`pull_request`/`workflow_dispatch` 不计入健康度/趋势（`latest` = 最新 scheduled 有效 run）；宽限默认 4h（`grace_minutes: 240`）。

- `api/nightly-ci/status-days-7.json`、`status-days-14.json`（扩展 30 天可选，窗口由 `Q-B3` 确认）；
- `api/nightly-ci/runs/<run_id>.json`：最近窗口内 run 的详细 job/测试结果（页面按需加载）；
- 注意：`status-days-*.json` 不内嵌大体积逐文件 TIMINGS；仅含 job 级 `tests_passed/tests_total` 与状态，逐文件结果放 run 文件。
- **排除 job（no-AI）**：`Analyze failure report`、其子 job `cross-reference failures with recommendations`、`Recommend tests from coverage` / `recommend-tests-from-coverage` 在归一化后被过滤（大小写不敏感，见 `normalize.is_excluded_job`）：不进入 run 详情、daily job/test 计数、`jobs_total`、日志选择与矩阵。`check-all-jobs`、`pr-gate`、`build`、`merge`、`check-changes`、`set-image-config` 等 gate/build/config job 保留。
- 发布 JSON 在替换前 `chmod 0644`（见 §1.1）。

### 3.2 顶层

| 字段 | 类型 | 说明 |
|---|---|---|
| 公共信封 | — | 见 §1.2；`timezone` = 按天聚合时区 |
| `days` | int | 7/14 |
| `workflows` | object | `{line_id: WorkflowMeta}` |
| `health` | object | `{summary: {line_id: LineSummary}, daily: [DailyEntry]}` |
| `job_status_matrix` | object | 见 §3.5（可由同一数据预计算） |
| `jobs_detail_coverage` | object | `{with_jobs, completed, failed_fetches, missing_logs, unparsed_logs, logs_fetched, logs_cached, jobs_total}` 采集质量统计；被 `LOG_FETCH_CAPPED` 截断的 job 不计入 `missing_logs`/`unparsed_logs`（测试数保持 `null`） |
| `config` | object | 生效的线路/事件/日程配置版本 |

```json
WorkflowMeta = {
  "label": "Nightly Test (NPU)",
  "vendor": "npu",
  "kind": "test" | "image_build",
  "repo": "sgl-project/sglang",
  "workflow_file": ".github/workflows/nightly-test-npu.yml",
  "html_url": "https://github.com/…/actions/workflows/nightly-test-npu.yml",
  "schedule": {"cron": "0 16 * * *", "tz": "UTC", "display": "Daily 00:00 Asia/Shanghai"},
  "expected_slots": [{"cron": "0 16 * * *", "tz": "UTC", "grace_minutes": 240}],
  "job_expectations": {"mode": "observed_only", "conditional_jobs": ["multi-node-poc-accuracy-odd-day", "multi-node-poc-accuracy-even-day"]},
  "expected": true,
  "events": {"scheduled": ["schedule"], "manual": ["workflow_dispatch"], "excluded": ["pull_request"]},
  "enabled": true
}
SlotCoverage = {
  "expected": 28,                       // = met + missed + pending；含未到期/未来槽位
  "met": 25,                            // 有有效 scheduled run 在 [slot-5m, slot+grace] 内创建
  "missed": 2,                          // 超过 grace 仍无有效 run
  "pending": 1,                         // 尚未到 grace 截止（含未来槽位）
  "missed_slots": [{"scheduled_at": "2026-12-10T20:00:00Z", "local_date": "2026-12-11"}],
  "pending_slots": [{"scheduled_at": "2026-12-24T08:00:00Z", "local_date": "2026-12-24"}]
}
LineSummary = {
  "label": "…", "url": "…",
  "kind": "test" | "image_build",
  "total_runs": 8, "passed": 5, "failed": 2, "other": 0, "in_progress": 1,
  "pass_rate": 71.4,                    // test: 测试 run 通过率；image_build: build/merge 成功 run 占比；均只含 scheduled 完成 run
  "latest": {
    "run_id": 0, "run_number": 0, "status": "completed", "conclusion": "success",
    "event": "schedule", "created_at": "…", "updated_at": "…",
    "html_url": "…", "head_sha": "…", "display_title": "…", "run_attempt": 1
  },
  "streak": {"type": "pass"|"fail"|"none", "count": 3},
  "slot_coverage": SlotCoverage   // 窗口内该线路全部期望槽位（含 pending/missed）
}
DailyEntry = {
  "date": "2026-12-23",                  // 按 timezone 聚合的日期
  "timezone": "Asia/Shanghai",
  "workflows": {
    "<line_id>": {
      "runs": [RunRecord],
      "run_count": 1,
      "ongoing": false,
      "has_ongoing": false,
      "jobs_passed": 28, "jobs_failed": 2, "jobs_skipped": 5, "jobs_total": 35,
      "tests_passed": 123, "tests_total": 130,
      "tests_known_jobs": 20, "tests_unknown_jobs": 8,
      "slot_coverage": SlotCoverage    // 仅该本地日期；多槽位线路即使有 run 也可有 missed
    }
  }
}
RunRecord = {
  "run_id": 51104596975, "run_number": 0, "status": "completed", "conclusion": "failure",
  "event": "schedule", "run_attempt": 1, "head_sha": "c23de43b",
  "display_title": "Nightly Test (NPU)",
  "created_at": "…", "run_started_at": "…", "updated_at": "…",
  "html_url": "…", "duration_minutes": 420.5, "ongoing": false,
  "valid": true,                          // 是否「真正跑过东西」的有效 run
  "jobs": [JobRecord]
}
JobRecord = {
  "id": 0, "name": "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
  "suite": "nightly-test-1-npu-a3", "partition": 0,
  "case": null,                           // multi-node matrix 的 case 名（若有）
  "kind": "test"|"perf"|"accuracy"|"multi-node"|"gate"|"build"|"merge"|"config"|"other",
  "hardware": "a3"|"a5"|"950"|"cpu"|null,
  "status": "queued"|"in_progress"|"completed",
  "conclusion": "success"|"failure"|"cancelled"|"skipped"|"neutral"|"timed_out"|"action_required"|null,
  "created_at": "…", "started_at": "…", "completed_at": "…",
  "duration_minutes": 42.0,
  "labels": ["…"], "runner_name": "…",
  "html_url": "…",
  "tests_passed": 30, "tests_total": 30,   // 来自 Test Summary；null = 未解析
  "tests_source": "test_summary"|null,
  "log_available": true,              // 已取到/缓存原始日志（或直接调用方提供了解析产物）
  "log_parsed": true                  // 解析出至少一个结构化发现；取到但空/未解析为 false
}
```

- **slot coverage 口径**：`slot_coverage` 由 `iter_slots`（cron + 槽位时区 + 窗口/单日本地日期）与 `slot_state`（有效 scheduled run 的 `created_at`）计算；`expected` 含未到期/未来槽位；`missed_slots`/`pending_slots` 按 `scheduled_at` 升序，`scheduled_at` 为 ISO UTC（`Z`），`local_date` 为 `Asia/Shanghai` 日期。多槽位/日线路（如 `npu_nightly_pr` 28 槽/14 天）可在有 run 的日期仍有 missed 槽位；missed 槽位不会被 run 结果覆盖，在线路卡与日报（及矩阵顶层 `slot_coverage`）暴露。窗口内有效 run 仍以 `valid` 与 `RunRecord` 为准。
- **日志状态**：`log_available` 表示原始日志已下载或命中缓存（直接构造 `NormalizedJob` 的调用方若带解析产物也视为 true）；`log_parsed` 表示解析出至少一个结构化发现（Test Summary / TIMINGS / failed files / parse warnings）。取到但空或未解析的日志为 `log_available: true` + `log_parsed: false`，页面显示 `log fetched; no Test Summary/TIMINGS`；从未取日志（gate/config/capped/失败）为 `false/false`，显示 `log unavailable`；build/merge 恒为 `false/false`。
- **排除 job**：见 §3.1；`jobs`、daily job/test 计数、`jobs_total` 均不含被排除的失败分析/推荐类 job。job 列表获取失败时 run 仍保留且 `jobs: []`、`jobs_total: 0`；页面在 `run_count > 0 && jobs_total == 0` 时 job 计数显示 `—`（不显示 0），并保留 `JOB_FETCH_FAILED` warning。
- `jobs` 仅包含该 run 的 job；`RunRecord` 的 `valid` 定义：
  - `test` 线路：至少一个 `kind in {test, perf, accuracy, multi-node}` 的 job 达到终态且（有测试结果或成功/失败结论），排除仅 gate/config/skipped 的空跑；
  - `image_build` 线路：至少一个 `kind in {build, merge}` 的 job 达到终态（成功/失败），排除仅 skipped/取消的空跑。
- `event` 为 `pull_request` 的 run：**不进入 `daily/health`**；如保留审计，需带 `excluded_from_health: true` 与原因（当前 14 天内 28 条 PR 试跑 vs 12 条 schedule，`Q-B24`）。
- `workflow_dispatch`：标 `manual`，**默认不计入** `LineSummary`/通过率/趋势（`Q-B24` 已确认）；不作为 `latest`；是否在 run 选择器中可见由 plan 定。
- `latest` = 该线路最新 `schedule` 的有效 run；`LineSummary.total_runs = passed + failed + other + in_progress`（窗口内全部有效 scheduled run，含未完成）；`pass_rate = passed/(passed+failed)` 只统计已完成有效 run；`image_build` 线路的 `pass_rate` 为 build/merge 成功 run 占比，不参与测试通过率。
- 多 attempt：`RunRecord` 记录 `run_attempt`；同一 run 以最新 attempt 进入统计，attempt 历史可保留在 run 文件。
- `image_build` 线路（`npu_image`）：`tests_passed/tests_total` 为 `null`，`DailyEntry`/`JobRecord` 中无测试数；`kind` 为 `build`/`merge`；展示为独立构建线路，与测试线视觉区分（`Q-B1` 追加确认）。
- 有界冒烟/调试（`--max-log-jobs N`，非默认）：每线路最多选 N 个日志（最新 run 优先），缓存命中计入 cap；被截断线路发 `LOG_FETCH_CAPPED` warning 并置 `degraded=true`；被截断 job 保留结论与链接、测试数为 `null`（不写 0），不计入 `missing_logs`/`unparsed_logs`。恢复默认（不传该参数）才会取全量日志。

### 3.3 逐 run 详情文件 `api/nightly-ci/runs/<run_id>.json`

```json
{
  "schema_version": "0.1", "generated_at": "…", "run_id": 0, "run_attempt": 1,
  "workflow_id": "npu_nightly",
  "jobs": [
    {
      "id": 0, "name": "…", "suite": "…", "partition": 0, "case": null, "kind": "test",
      "status": "completed", "conclusion": "success",
      "html_url": "…", "log_url": null,
      "tests_summary": {"passed": 30, "total": 30, "raw": "Test Summary: 30/30 passed"},
      "tests": [
        {"file": "test/registered/npu/…py", "passed": true, "elapsed": 120}
      ],
      "tests_source": "timings",
      "failed_files": [{"file": "test/registered/npu/…py", "exit_code": 137, "timeout_seconds": null}],
      "parse_warnings": [],
      "log_available": true,
      "log_parsed": true
    }
  ],
  "warnings": []
}
```

- `tests` 来自 TIMINGS JSONL（字段 `file/passed/elapsed`；`file` 为仓库相对路径）；若与 `Test Summary` 数量不一致，保留两者并在 `parse_warnings` 说明，不擅自取一个“修正”另一个。`Begin (i/n)` 的分母是文件数−1，不能用于推总数。
- 多机/无 TIMINGS 的 job：`tests` 为 `[]` 或 `null`，`tests_summary` 可为 `null`；页面显示 `—`。
- 失败文件：从 `✗ FAILED: <path> returned exit code N` / 汇总块另存 `failed_files` 与 `exit_code`（可选）；`exit code 137` 等只作事实展示；本期不做根因/AI。
- run 详情不包含被排除的失败分析/推荐类 job（§3.1）；`log_available`/`log_parsed` 语义与日视图 `JobRecord` 一致（见 §3.2）：取到但未解析为 `true/false`，从未取到为 `false/false`，build/merge 为 `false/false`。单 job 解析异常会隔离为 `LOG_PARSE_FAILED` warning（`source` 为 `<line_id>/run/<run_id>`），该 job 的 `log_available: true`、`log_parsed: false`、测试数保持 `null`，其余 job 正常解析。

### 3.4 状态与日程

- `status`（页面徽章）取值建议：`good` / `warn` / `bad` / `running` / `unknown` / `not_scheduled` / `missed`；
  - 映射规则由 `LineSummary` + 最新 run + 日程配置计算，前端只渲染（规则写进契约/说明）。
  - **今天正在跑（queued/in_progress）→ `running`**，不得用昨天结果误判；`today` 按 `timezone`。
- 日程（`expected`/`missed`/`not_scheduled`）：由 `WorkflowMeta.expected_slots`（cron + 时区 + **宽限默认 240 分钟**）与 `Q-E6` 时区计算；`not_scheduled` = 当天/该槽位本就不应跑；`missed` = 应跑但超过宽限仍无有效 run；无日程信息 → `unknown`，不猜测。
- **多 run/日**（如 `npu_nightly_pr` 每天 2 次）：以 **run 槽位** 为期望单位；`LineSummary` 通过率按 run 计；Daily Run Overview 按天汇总 runs；日状态 = 任一有效 run 失败则 fail，全部成功则 pass，无有效 run 则 skip/missed（`Q-B28` 已确认）。
- **条件 job 与 missed 的优先级**：`job_expectations.mode = observed_only` 时，Job Status Matrix 只对配置/实际观察到的 job 判定；奇偶日/星期数据集/`job_filter` 等条件 job 在 **valid-run 日缺席** 标 `conditional`（可配置进 `conditional_jobs`），避免误报（`Q-B28` 已确认）。若该日线路槽位本身 `missed`（没有有效 run），行/日期单元格按 `missing` 处理（线路空槽优先于条件 job），并在 `slot_coverage` 中列出 missed 槽位；二者不矛盾。
- **槽位覆盖（slot coverage）**：`LineSummary.slot_coverage` 覆盖窗口内全部期望槽位，daily 块 `slot_coverage` 覆盖单个本地日期；`expected` 含 pending/未来槽位，`missed` 仅在 grace 过期且无有效 run 时计数；多槽位/日线路（`npu_nightly_pr` 14 天 28 槽）允许“当天有 run 但另一槽位 missed”，该 missed 槽位不会被 run 结果覆盖，必须在线路卡与日报暴露。矩阵顶层 `slot_coverage` 按线路提供同一覆盖对象（§3.5）。
- **跨天 running**：健康卡若存在 queued/in_progress 的 run（含昨天开始、今日未完）→ `running`；日报按开始日期（Asia/Shanghai）归属并标注 ongoing（`Q-B28` 已确认）。

### 3.5 `job_status_matrix`

```json
{
  "window_days": 7,
  "columns": ["2026-12-17", "…", "2026-12-23"],
  "slot_coverage": {"<line_id>": SlotCoverage},
  "rows": [
    {"line_id": "npu_nightly", "suite": "nightly-test-1-npu-a3", "case": null,
     "kind": "test", "hardware": "a3", "conditional": false,
     "failure_count": 3, "trailing_fail_streak": 2, "persistent_failure": true,
     "cells": [{"date": "2026-12-23", "state": "pass"|"fail"|"skip"|"missing"|"not_scheduled"|"conditional"|"running",
                "run_ids": [0], "job_ids": [0], "tests_passed": 30, "tests_total": 30}]}
  ]
}
```
- 分区 job 在 suite 行聚合（`job_ids` 保留）；多机 matrix 可按 case 行或独立区域展示；`image_build` 线路 row 为 build/merge job，cells 无测试数。
- 列由窗口与线路决定；`missing`、`not_scheduled`、`conditional` 必须区分；条件 job 在 valid-run 日缺席标 `conditional`，但线路槽位 missed 时 `missing` 优先（`Q-B28`，见 §3.4）。
- **持续失败标记（FR-NC-06）**：每行给出 `failure_count`（窗口内 `state == fail` 的单元格数）、`trailing_fail_streak`（从最新一列向前连续 `fail` 单元格数）、`persistent_failure`（`failure_count >= 3 or trailing_fail_streak >= 2`）；`missing`/`conditional`/`not_scheduled` 不计为 fail，也中断 trailing streak。页面在行上显示 `Persistent failure (N fails)` 徽章并高亮整行。
- **顶层 `slot_coverage`**：按 `line_id` 映射到与 `LineSummary.slot_coverage` 相同的对象，用于在矩阵区域暴露线路级 missed 槽位；矩阵 cell 仍严格表示 run/job 结果，不被槽位覆盖。

### 3.6 AI report — `api/nightly-ci/ai-report/`（2026-12-28，Phase 3）

由 bot repo（`li159362/ascend-sglang-ci-bot`）生成/发布，root 复制到 `site/api/nightly-ci/ai-report/`；dashboard
只读并渲染，不生成 AI 文本、不评论 PR、不重跑/派发。`site/` 不入库。

文件：

- `index.json`：`available`（bool）、`generated_at`、`dates`（已发布日期，新→旧）、`latest`、
  `source_issue_repo`、`issues[]`（`date`、`number`、`url`、`status`、`updated_at`）。仅含日期与 issue 元数据，
  不重复 PR/计数数据。空目录时 `available:false`、`dates:[]`、`latest:""`、`issues:[]`（不伪造日期）。
- `ai-report-<date>.json`（真实导出命名）或 `<date>.json`（契约/样例命名）：单日 `ai-report-v1` 报告：

```json
{
  "schema_version": "ai-report-v1", "date": "2026-12-27", "generated_at": "…",
  "issue": {"number": 1, "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/1",
            "state": "open", "updated_at": "…"},
  "status": "RED", "tldr": ["…"], "ask": ["…（可选；真实导出有，样例可无）"],
  "summary": {"problems": 4, "covered": 4, "test_problems": 4, "failing": 4},
  "problems": [{"id": "R6b87cc72", "title": "…", "kind": "test", "status": "new", "confidence": "LOW",
    "hypothesis": "…", "disconfirming": "…", "triage": "…", "fix_note": null,
    "tests": [{"file": "…", "function": "…", "error": "…"}],
    "jobs": [{"id": 161209963211, "name": "…", "url": "https://github.com/…/job/…", "hardware": "a3"}],
    "evidence": ["https://github.com/…"]}],
  "prs": [{"problem_id": "R…", "kind": "cause|exposed|fix|fix_candidate", "repo": "sgl-project/sglang",
           "number": 123, "url": "https://github.com/sgl-project/sglang/pull/123", "title": "…",
           "author": "…", "state": "open"}],
  "board": {"window": "latest report", "authors": [{"author": "…", "causes": [{"number": 123, "title": "…", "url": "…"}], "fixes": []}]},
  "issue_comments": [{"author": "…", "url": "…", "body": "…"}]
}
```

- 真实导出另有可选/扩展字段：`model`、`ask`、`summary.failed_jobs`（等价于契约的 `failing`）、
  `summary.target_run`/`workflow`、`problems[].notes_status`/`history`、`validation`、`generated_by`；页面容忍并
  渲染 `ask`，`failing` 缺失时用 `failed_jobs`；`tests[].function` 可为 `null`（泛化失败），`fix_note` 可为
  `null`。校验器（`scripts/build_ai_report_index.py`）同样接受这些可选字段。
- 两种命名同时存在时，导出器与页面都优先 `ai-report-<date>.json`；页面先取真实命名，404 再回退
  `<date>.json`；两者都 404 → 该日期视为未发布（pending/empty）。`index.json` 由
  `python scripts/build_ai_report_index.py` 生成，`--check` 校验报告契约并对比现有 index（忽略
  `generated_at`）；格式错误 fail closed（非 0 退出）。
- 渲染口径：`status` → `RED`/`AMBER`/`GREEN` 徽章 + 摘要计数；`tldr`/`ask`/problem 文本按固定 Markdown 子集
  渲染（先转义，仅允许行内 code、`**bold**`、`http(s)` 链接；裸 http(s) URL 自动成链）；`problems[]` 对应
  Cause & Fix PRs 卡的行与 Daily Report 的折叠块；`prs[]` 按 `problem_id` 关联 problem（`problem_id` 不在
  problems 中的孤儿 PR 仍展示并标 `not in problems`，不丢弃）；`kind: fix|fix_candidate` 且 `state: closed`
  的 fix 隐藏（与 AMD 图例一致）；`board.authors[]` 只展示作者与其 causes/fixes，不伪造 Jobs/Days 计数。
- 诚实空态：`prs: []` → `No cause/fix PRs identified in this report.`；`board.authors: []` → 同样空态；无
  report/日期未发布/index 不可读 → pending/空态，不显示假 PR/issue/计数/日期。`issue` 为可选对象（缺失时
  页面 issue 链接保持 pending）。issue 链接仅在 URL 为 http(s) 时启用。
- **日期口径（2026-12-29 最终规则：北京时间 Asia/Shanghai, UTC+8）**：所有用户可见时间/日期统一为北京时间
  （UTC+8）。Daily Run Overview 的 run 行按 `created_at` 换算到 **Asia/Shanghai 本地日**（UTC+8）分组/
  排序/显示（如 `12/28 Mon CST`、`12/29 Tue CST`）：run 52134850847（2026-12-27T16:05Z）→ 2026-12-28；
  run 52332886488（2026-12-28T16:06Z）→ 2026-12-29。占位行按其 slot `local_date`（无则 `scheduled_at`
  的 UTC+8 日）。run→report 链接、job 表映射、报告/PR 日期选择器（选项文本
  `YYYY-MM-DD · Asia/Shanghai (UTC+8)`）、`prFilterLabel`、选中 run 徽章（`YYYY-MM-DD CST`）与日期单元格
  标题（`YYYY-MM-DD (Asia/Shanghai, UTC+8)`）均使用本地日并标明北京时间。选中 run（含默认最新 run）时
  自动将 Daily Report / Cause & Fix 切到该 run 的北京日并加载对应 report/issue（`[CI Monitor] NPU Daily
  Report - <北京日>`）；手动切换日期后保持到 run 改变。该北京日无 report 时保持选中该日期并显示
  pending/empty（选择器保留 `YYYY-MM-DD · Asia/Shanghai (UTC+8) — no report`），不回退到别的日期；无
  index 时同样以选中 run 的北京日作为 pending。Nightly 页面的共享时区选择器被锁定为单一
  `Beijing time (UTC+8)`（禁用其它选项），Last Updated / run 与 job tooltip / report snapshot·updated /
  issue comment 时间全部按 Asia/Shanghai 显示 GMT+8；页面只读/恢复其它页面保存的时区偏好，不影响其它页面。
  本次修复范围是 overview 行、报告映射、运行链接、选择器与 Nightly 时区；Job Status Matrix 列与 Pass
  Rate Trend 仍按快照 `health.daily` 日期（同属 Asia/Shanghai）。
- 运行链接与 job 表映射：选中 run 的 `Daily report` 链接按 run 的 **北京日**（`created_at` 的 UTC+8 日）
  指向当天 report：有 issue URL → 打开 issue；有 report 无 issue → 指向页内 `#reportCard`；都没有 →
  pending。job 表 Cause PR / In-flight fix 用 report `problems[].jobs[].id` 按 GitHub job id 映射（先查
  该 run 的北京日 report，再查次日 report，覆盖跨本地午夜完成的 job）；映射到 problem 但无 cause/fix PR
  → `—` + tooltip 说明；无 report / job 未出现在 report → `—` + 对应诚实 tooltip；gate job 维持 `gate`；
  非失败行保持空白。overview 日期单元格按该北京日链接已发布 report（占位行不链接），无发布 report
  保留 pending 图标。job 表 tooltip 的日期同样使用 report 的北京日期。

---

## 4. Day-0 — `api/day0/status.json`

### 4.1 顶层

| 字段 | 类型 | 说明 |
|---|---|---|
| 公共信封 | — | `source.commit` 可选 |
| `available` | bool | 模型名单/配置是否已就绪；未就绪时 `false` + 页面空状态 |
| `families` | array[string] | 家族列表（按配置） |
| `statuses` | array[string] | 合法状态枚举 |
| `models` | array[ModelRecord] | 见 §4.2 |
| `summary` | object | 模型总数、by_status、CI/recipe/checkpoint 覆盖等 |
| `signals` | array[Signal] | 见 §4.4 |
| `sources` | object | `{models_config_version, recipe_commit, prs_source, ci_source}` |
| `pending` | array[string] | 尚未确认/未接入的字段或模块（供页面提示） |

### 4.2 `ModelRecord`

```json
{
  "key": "deepseek-v4.1",
  "family": "DeepSeek",
  "name": "DeepSeek-V4.1",
  "variants": "Flash",
  "aliases": ["DeepSeek-V4.1-Flash"],
  "status": "passing"|"failing"|"no_result"|"shared_only"|"not_scheduled"|"untested"|"in_progress"|"none"|"unknown"|"pending",
  "status_detail": "1 model CI job passing (A3)",
  "fields_status": {
    "ci": "confirmed"|"partial"|"pending"|"missing",
    "recipe": "…", "checkpoints": "…", "deployment": "…", "prs": "…"
  },
  "ci": {
    "pass_rate": 100.0, "jobs_passed": 3, "jobs_total": 3,
    "groups": ["nightly", "pr"],
    "jobs": [{"workflow": "npu_nightly", "run_id": 0, "job_id": 0, "suite": "nightly-acc-test-2-npu-a3", "status": "passing", "hardware": "a3", "html_url": "…"}],
    "coverage_matrix": {"A3": {"fp8": "covered", "w4a8": "unknown"}, "A5": {"fp8": "not_scheduled"}}
  },
  "checkpoints": [
    {"source": "modelscope"|"huggingface"|"internal"|"unknown", "id": "…", "url": "…", "status": "confirmed"|"unverified"|"missing"|"pending"}
  ],
  "recipe": {
    "files": ["docs/src/snippets/configs/…/deepseek-v4_1.jsx"],
    "supported_hardware": ["h200", "…", "a3", "a5"],
    "cells": [{"hw": "a3", "variant": "flash-1017", "verified": true}],
    "required_cells": [{"hw": "a3", "variant": "flash-1017", "status": "covered"|"missing"|"pending"}],
    "image": {
      "a3": {"value": "…", "source": "recipe"|"ci_default"|"unknown", "status": "confirmed"|"missing"|"pending"},
      "a5": {"…"},
      "run_mode": "docker"|"python"|"unknown"   // 如 DeepSeek-V4.1 的 a3/a5 runModes 为 python
    },
    "cookbook_url": "…"
  },
  "deployment": {"kinds": ["release","nightly","preview"], "status": "…", "pending": true},
  "prs": {"total": 0, "merged": 0, "items": [{"number": 0, "title": "…", "url": "…", "state": "open"|"closed", "merged_at": null}]},
  "signals": [Signal]
}
```

- `status` 映射与判定规则：沿用 AMD 的状态名但必须由配置/规则明确（Q-B27）；在确定前只用 `unknown`/`pending`，不要用 `none` 掩盖。建议默认定义见 Q-B27；统计窗口（建议 14 天）、纳入 workflow、`full-test` 是否计入均由 Q-B13/Q-B27 确认。
- `required_cells` 的键维度与 `coverage_matrix` 轴已按 NQ-05/06 定为 recipe cell 维度（hw/variant/quant/strategy/nodes 等）；**多个 recipe 时哪些 cell 必须覆盖仍待 P-09 确认**。当前实现临时取匹配 recipe 的全部静态 A3/A5 cells（40 个，36 verified/4 unverified；动态/无静态 cells recipe 和 A2 不计），P-09 确认前 `required_cells` 覆盖不得视为最终口径。
- `required_cells`、`checkpoints`、`deployment`、`prs` 均为可选模块；未确认/未接入时 `pending`/`null`，页面显示「待确认/未接入」。
- `image.source` 必须标注：`recipe`（来自 recipe `dockerImages`）、`ci_default`（workflow 默认镜像，仅作参考）、`unknown`；不得把 CI 默认镜像写成 recipe 镜像。

### 4.3 `summary`

```json
{
  "models": 9,
  "by_status": {"passing": 0, "failing": 0, "no_result": 0, "shared_only": 0, "not_scheduled": 0, "untested": 0, "in_progress": 0, "none": 0, "unknown": 0, "pending": 0},
  "with_ci": 0, "with_recipe": 0, "with_checkpoint": 0,
  "required_cells": {"covered": 0, "missing": 0, "total": 0}
}
```

### 4.4 `Signal`

```json
{"type": "coverage_gap"|"ci_failing"|"missing_recipe_cell"|"missing_image"|"checkpoint_pending"|"stale_data"|"other",
 "severity": "info"|"warning"|"error",
 "message": "…", "url": "…", "model": "deepseek-v4.1", "count": 1}
```

- Signals 为规则产出（信号文案不得声称 AI/根因结论）；规则未定则输出少量确定类型或为空并标记 `pending`。

---

## 5. NPU PRs

### 5.1 文件

- `api/npu-prs/merged-trend.json`：主数据（含历史窗口内的 NPU PR 列表 + 聚合）；
- `api/npu-prs/open.json`：当前 open 快照；
- `api/npu-prs/upstream.json`（可选）：无过滤的上游每日 merged 背景计数。

### 5.2 `merged-trend.json`

```json
{
  "schema_version": "0.1", "generated_at": "…", "timezone": "Asia/Shanghai",
  "version": 1,
  "days": 730, "base": "main", "start": "2024-12-24", "end": "2026-12-23",
  "covered_from": "2024-12-24",
  "config": {
    "repos": ["sgl-project/sglang"],
    "inclusion": {"labels": ["npu"], "title_regex": [], "authors": [], "mode": "label_or_title"},
    "sections_version": "pending",
    "window_definition": "merged_at date in timezone"
  },
  "sections": [{"id": "kernel", "label": "Kernels", "enabled": true}],
  "npu_prs": [NpuPR],
  "stats": {
    "by_day": {"YYYY-MM-DD": 3},
    "by_author": [{"login": "…", "count": 10}],
    "by_section": [{"id": "uncategorized", "count": 100}],
    "by_repo": {"sgl-project/sglang": 3383}
  },
  "npu_authors": ["login1", "login2"]
}
```

```json
NpuPR = {
  "number": 60924, "repo": "sgl-project/sglang", "title": "…",
  "author": "login", "url": "https://github.com/…/pull/60924",
  "state": "merged"|"closed"|"open",
  "draft": false,
  "created_at": "…", "merged_at": "…"|null, "closed_at": "…"|null,
  "labels": ["npu"],
  "criteria": ["label:npu"|"title:[NPU]"|"author:…"],
  "sections": ["kernel"]   // 规则就绪后；否则 []
}
```

- `npu_prs` 只记录纳入范围的 PR；`merged_at != null` 才能进 merged 趋势；`stats.by_day` 以 `Q-E6` 时区取 `merged_at` 日期。
- **覆盖范围与缺失日期**：`start`/`end` 为实际覆盖范围，`covered_from` 为首个完整覆盖日；`by_day` **只包含已覆盖日期**（已覆盖但无 PR 的日期为 0）；**未覆盖日期不填 0**（缺键/`null`）。增加 `coverage: {"complete": true, "gap_dates": []}` 或等价字段；窗口跨覆盖范围时，卡片/日均只对已覆盖日期计算并显示覆盖不足；前端不得把未覆盖显示为 0（Q-B20）。
- 窗口 7d/30d/90d/1y/2y/YTD 由前端按 `merged_at`/日期过滤或由 `stats` 派生；**口径（窗口边界/时区/覆盖不足）在页面说明中统一**。
- `criteria` 记录命中的纳入规则，用于审计；若业务认为不应展示，可只在 JSON 中保留。
- 多仓库时 `by_repo`/每条 PR 的 `repo` 区分；窗口 `days` 是否多仓共用由 `Q-B16` 决定。
- `upstream`（若提供）为 `{date: count}`（全仓库 merged PR 数，无过滤）；与 `by_day` 同口径；数据获取成本高，默认可能不提供。

### 5.3 `open.json`

```json
{"schema_version": "0.1", "generated_at": "…", "timezone": "…",
 "repos": [...], "open_prs": [NpuPR], "stats": {"by_author": [...], "by_section": [...], "total": 602}}
```

### 5.4 过滤/分节配置（示意）

`config/npu_prs.yml`：

```yaml
version: 1
repos:
  - {repo: "sgl-project/sglang", label: "SGLang", enabled: true}
# 其他仓库待 Q-B16 确认，默认只开主仓
inclusion:
  mode: "label_or_title_or_author"   # 待 Q-B17 确认
  labels: ["npu"]
  title_regex: ["\\[NPU\\]", "\\bAscend\\b"]
  authors: []                        # 业务维护
sections:
  # 待 Q-B18；规则按顺序 first-match，未命中 -> uncategorized
  - {id: "kernel", label: "Kernels", match: {labels: ["npu"], title_regex: ["\\[Kernel\\]"]}}
  - {id: "models", label: "Models / Day-0", match: {title_regex: ["\\[Model\\]", "\\[Day-?0\\]"]}}
history_days: 730
bucket: "month"
```

---

## 6. 状态枚举与映射

### 6.1 GitHub job/run conclusion

- `success` → pass；`failure` / `timed_out` / `startup_failure` → fail；`cancelled` → cancelled；`skipped` → skipped；`neutral` / `action_required` → unknown/other（不得当 pass）；`null` + status in_progress/queued → running。
- run conclusion 同样规则；run 的 pass_rate 只统计已完成的、纳入范围的 runs；具体是否含 cancelled/timed_out 写在聚合规则与页面说明中（建议：cancelled 不计入分母，timed_out 计失败；`Q-B3` 可确认）。

### 6.2 页面徽章

| 徽章 | 触发（建议，细则 plan 定） |
|---|---|
| `running` | 今日有 queued/in_progress 的有效 run |
| `good` | 最新有效 run 成功，且窗口内无失败/other run，且 `slot_coverage.missed == 0` |
| `warn` | 最新成功但窗口内有失败/other run，或存在 missed 槽位（最新 run 成功或 other）；部分日志缺失也以 warning/degraded 呈现 |
| `bad` | 最新有效 run 失败，或持续失败 |
| `unknown` | 无数据且无日程证据（无 `slot_coverage` 且矩阵无行） |
| `not_scheduled` | 无有效 run，但期望槽位仅 pending / 窗口内无期望槽位（有 `slot_coverage` 时不判 `unknown`） |
| `missed` | 无有效 run 且 `slot_coverage.missed > 0`（有 missed 槽位的多槽位线路即使另有 pending 也判 `missed`） |

- 所有徽章旁附「依据（时间/统计窗口）」，避免误读。

### 6.3 缺失值展示

| 数据状态 | JSON | 页面 |
|---|---|---|
| 未采集/未取到 | `null` + warning | `—`；tooltip 原因 |
| 规则未配置 | `null` + 对应 `rules.<module>.status=pending` | 「规则待业务确认，暂不计算」；不显示 0 |
| 未接入模块 | 字段缺省 + `pending` 列表 | 「本期未接入」 |
| 日志已取但未解析 | `log_available: true` + `log_parsed: false` + `LOG_UNPARSED` warning | `log fetched; no Test Summary/TIMINGS`；测试数 `—`，结论/链接保留 |
| 日志从未取到 | `log_available: false` + `log_parsed: false` | `log unavailable`；测试数 `—` |
| 采集降级 | `degraded=true` + warnings | 顶部黄色提示条 + 保留旧数据并标时间 |
| 推断值 | 必须带 `rule_source: inferred`/标签 | 「推断版·待确认」显式标注（默认不参与正式口径） |

---

## 7. 变更与版本

- `schema_version` 遵循：字段新增（向后兼容）升 minor；口径/字段语义/删除变更升 major，并同步页面与测试。
- 任何契约变更先更新本文档 + 版本号 + 影响说明，再改代码；spec/plan 引用本文档版本。
- 本文档 v0.1 的待定项见 `03-open-questions.md`；冻结时为 v1.0。
- **2026-12-24 全分支评审修复追加（向后兼容，`schema_version` 仍 0.1）**：新增 `slot_coverage`（LineSummary、daily 块、矩阵顶层）、矩阵行 `failure_count`/`trailing_fail_streak`/`persistent_failure`、`log_parsed`（JobRecord 与 run 详情）；明确 `log_available` 为“已取到原始日志”、条件 job 与 missed 的优先级、被排除 job 的过滤范围、`source.commit` 空字符串语义、发布 JSON 0644 权限；`LOG_PARSE_FAILED` 加入 warning code 列表。

---

## 8. 多页框架 v1 口径（2026-12-24 补充确认后）

> 依据：[05-decisions.md §7](05-decisions.md#7-2026-12-24-补充确认补充确认事项-nq-01nq-21) 与「待业务确认」sheet（8 项 pending）。本节覆盖前文与本次确认冲突的暂定口径；页面必须使用本节口径。

### 8.1 Coverage（`api/coverage/overview.json` + 可选历史文件）

- **匹配键**：`rules.mapping.status = configured`，`key = "file_path"`（NQ-14 用户确认 A）。`comparable_cuda_*`、`npu_gap_*`、`headline_pct` 均按**文件路径交集**计算；页面同时展示 `npu_only` 文件数并注明「按文件路径可比集合很小」，避免误读。
- **headline**：`headline_metric = "enabled"`，`headline_unit = "files"`；公式 `NPU 可比 enabled / NVIDIA 可比 enabled`；**页面只展示 enabled 口径**，不展示 registered 主指标（registered 可在 JSON 保留供审计，页面不显示）。
- **特殊项**：`multimodal_gen_included = true` 且单列；`full-*` 计入并标 `manual`；空 suite 多机测试单列 `unknown`，暂不进 headline/gap；`workflow_matrix_parsing = false`（v1 不解析 workflow matrix）。
- **规则状态**：`rules.excluded.status = "pending"`（NQ-18 待业务，`npu_excluded = null`、`npu_gap = null`）；`rules.tiers.status = "pending"`（CUDA 命名规则已确认，NPU 映射待业务 NQ-19；输出 `tiers.cuda` 可用，`tiers.npu` 为 pending/unknown，`tiers.npu_status = "pending"`）；`source_config` 记上述 flags、`parser`、source commit、consistency。
- **历史/趋势（NQ-17 选 D）**：回填 30/90 天并展示 `Coverage Trends (Last 30 Days)` / detail by day / Recently Added Tests；历史文件 `api/coverage/trends-days-30.json`、`api/coverage/trends-days-90.json`、`api/coverage/recently-added.json`；`recently-added.json` 实际为带 `changes` 数组的 envelope（非 §2.5 的裸数组），页面按 envelope 消费；历史不足/失败时对应模块显示 pending/degraded，不伪造。
- 采集器与页面必须能处理：`excluded`/`tiers` 仍 pending 的状态（显示空态/说明，不显示 0 误导；headline 可展示但注明 excluded 未扣）。
- 框架 v1 实现：collector 位于 `collector/coverage/`，输出 `overview.json`、`trends-days-30/90.json`、`recently-added.json`；页面 `coverage.html/js/css`；CLI `collect coverage`。

### 8.2 NPU PRs（`api/npu-prs/`）

- **仓库**：v1 只接 `sgl-project/sglang`；其他仓库待业务 P-04，不猜。
- **纳入规则**：`label:npu`（Q-B18/NQ-10 确认）；`criteria = ["label:npu"]`；`run-ci-npu-extra` 暂不纳入。
- **时间/口径**：回填 **1 年**（365 天）；merged 按 `merged_at`；open 为采集时快照；YTD 按 Asia/Shanghai 1 月 1 日；`covered_from`/`coverage.complete` 按实际覆盖写。
- **open/merged 边界**：open 列表包含 open + draft + bot（只要带 `label:npu`）；merged 只统计 `merged_at != null`；closed 未合并不算 merged；每个 PR 只计一次。
- **Upstream**：NQ-11 选 A。`Merged per Day` 展示全部 upstream merged 背景线（无过滤），NPU PR 高亮/叠加；`upstream` 可作为 `api/npu-prs/upstream.json` 的 `{by_day: {date: count}, covered_from, ...}`，或在 `merged-trend.json` 的 `upstream.by_day` 中提供，页面必须能区分「全部 upstream」与「NPU 命中」。
- **sections**：`rules.sections.status = "pending"`（NQ-13 确认多选但规则待业务）；`sections = []` / 页面显示 `uncategorized` 或 pending，不照搬 AMD 分类。
- **文件**：`merged-trend.json`、`open.json`、`upstream.json`（可选/若采集）；页面缺文件时显示空/错误态，不伪造。
- **增量缓存（2026-12-25，`e5d2f27`）**：upstream 历史 UTC 日缓存永久（最近 2 天不缓存、每次刷新）；merged 原始 items 缓存于 `data/cache/npu-prs/merged-cache.json`（含 `covered_from/to/dates`、`complete`、repo/labels/version），有可用完整缓存时只重拉最近 `recheck_days`（默认 30）至 `end`，再合并/按当前配置 normalize；`history_days` 扩大或缓存缺失/损坏时回退全量；只有 merged 完整时才重写缓存，失败保留旧缓存并保留 warnings/gaps。`use_cache=False` 同时禁用两类缓存。
- 页面指标卡/作者/趋势/列表按 7d/30d/90d/1y/2y/YTD 窗口；窗口口径与 `merged_at`/Asia-Shanghai 一致。
- **2026-12-25 AMD 对齐（Option A）页面语义**：按 AMD PR Tracker，`Merged per Day` + `PRs by Author` 使用 7d/30d/90d/1y/2y/YTD 范围控件；merged 列表使用 7d/14d（默认 14d）控件；open 列表为当前快照（独立分页）；By Section 的 12 个 AMD section 槽位在 P-05 前为 pending（不显示 0），`Unassigned` 显示未分类 PR；repo 按钮除 SGLang 外为 P-04 pending 占位；Co-auth/Review/Merged/Updated 等未采集字段显示 `—`。2y 仍截断到 1y 并标注。

### 8.3 Day-0（`api/day0/status.json`）

- **required cells = cookbook recipe 的 cells**（NQ-05/06）：从 recipe 静态提取 `supportedHardware`、`cells`（hw/variant/quant/strategy/verified）、`dockerImages`、`checkpoints`；CI 映射走 `job → suite → 模型`；映射不到 `unknown`；不另要业务 required cells 清单。
- **模型名单、required recipe cells、checkpoint 固定清单/来源** 仍待业务（P-01/P-09/P-03）。P-02 workflow 已答复（`nightly-test-npu`、`nightly-pr-test-npu`、`pr-test-npu`；`full-test-npu` 手动单独/不计）。**P-10 临时口径（2026-12-25）**：用户指示先按有专属 CI 的 13 个模型展示 Day-0；此时 `available = true`、`models_provisional = true`、`pending = ["model_list","required_cells","checkpoint_source"]`，`summary.required_cells = null`；P-01/P-09 确认后按正式名单/规则替换。CI mapping 支持 `ci.suites` 的 `suite + case`（多机 matrix）；`extra-*` 来自 `npu_nightly_pr`，`pr-test-npu` per-PR 数据不在 Nightly 快照时不得伪造；`full-*` 手动排除。
- **状态口径 v1（NQ-04 按建议）**：14 天窗口；nightly + nightly-pr + pr-test 计入；`full-test` 手动单独标注/不计；`shared_only` 仅共享/通用测试覆盖；其他状态按 spec 建议。CI 映射未就绪时状态为 `pending`/`unknown`。
- **资产**：不做 NPU Model Inventory 卡点；checkpoint 只展示链接（HF 等），不验证下载/可用性；runner 权重缓存不展示；recipe 缺 A3/A5 镜像不阻断（NQ-07 A），显示 `recipe 未声明`；`image.source = recipe|unknown`，不用 CI 默认镜像冒充 recipe 镜像。
- `pending` 数组与页面顶部 pending 提示必须列出当前未接入模块；规则/数据缺省用 pending/空态，不显示 0 或假结论。

### 8.4 待业务确认（不阻塞框架）

见 `待业务确认` sheet 的 P-01~P-08；框架先按「当前先行处理」列实现，答案回来后按「确认后落地」补齐并更新本契约。

- **2026-12-26 Cookbook/NPU tests/PRs 追加**：`recipe.cookbook_url`/`cookbook_urls` = docs.sglang.io cookbook 页面（12/13；Moonlight null），`recipe.source_url`/`source_urls` = GitHub recipe 文件（仅匹配到 recipe 时）；`model.tests` = 注册 NPU 测试文件列表 + `scheduled`（定义见 `05-decisions.md` §10）；`model.prs` = `{total, merged, open, items, available, pending}`，身份 `label:npu`、标题别名归属、base-only 多模型、1 年 merged+open（见 §9）；`modules.tests`/`modules.prs` ready/pending；缺失源 → warning + pending/null，不造假 0。

- **2026-12-26 P-11 追加**：`ci.hardware_matrix` / `coverage_matrix` 为硬件 cells（有序 A2/A3/A5），字段含 `hardware/recipe/recipe_cells/recipe_cells_filtered_out/required/status/covered/dedicated/shared/tests/jobs/verified`；`required_rule=model_hw_p11`、`required_cells_provisional=true`；`summary.required_cells` 为整数 + `required_cells_detail`（covered/missing/shared_only/passing/failing/not_required）；`rules.required_cells.variant_filter` 记录 DeepSeek-V4 Flash/Pro 的 variant 过滤；Nightly `config/nightly_ci.yml` per-line `multi_node_hardware` 用于多机硬件归属。

### 3.7 2026-12-29 字段扩展

- **AI report**：`prs[]` 增加 `workflow`（主 workflow api_name）与 `workflows[]`（来源 problem 的 workflows）；`issue_comments[]`（author/url/body；bot 评论排除）与 `issue_comments_meta`；`generated_by`/`validation` 保持。
- **NPU PRs**：`coauthors[]`、`reviewers[]`、`merged_by`、`updated_at`、`role_metadata`（requests/truncated/errors）；缓存 `data/cache/npu-prs/pr-roles.json`；缺失诚实 `—`。
- **Day-0**：`ci.images[]`（recipe image/readiness/model counts）；`cause_fix`/per-model cause/fix PR badges（由 `collector/day0/ai_reports.py` 从 tracked `ai-reports/` 读取；exact job id / multi-node case / exact test file 映射；未映射不猜）。
- **Summary**：只读既有 4 页 JSON，无新 API；新增 `/summary/`。

---

## 9. Docker Images（2026-12-30，Phase A）

> 页面：`/docker-images/`（AMD Docker Image Status 布局，NPU 数据）；采集器 `collector/docker_images/`，配置 `config/docker_images.yml`，CLI `collect docker-images`。**不定义业务 required 镜像集**：`rules.required_images` / `rules.required_release_images` 恒为 `pending`，网格中的"期望"仅是 workflow matrix（技术期望），不得输出 `missing_required` / `complete` / `incomplete` 等业务判定。

### 9.1 发布文件、缓存与来源

- 发布：`<site>/api/docker-images/status.json`、`releases.json`、`cann.json`（公共信封 §1.2；`source = {repo:"sgl-project/sglang", commit:"", collected_by:"collector-cli"}`；三者各自 `degraded`/`warnings`）。原子写、chmod 0644、UTF-8 无 BOM、严格 JSON（末尾换行）。
- 缓存/快照（`data/cache/docker-images/`，不发布）：`snapshots/<Asia/Shanghai YYYY-MM-DD>.json`（当日 Docker Hub 当前 tags，含 `captured_at`）、`jobs/<run_id>.json`（完成 run 的 jobs）、`workflows/<ref>--<file>.json`（`main` 可变、release tag 不可变）、`cann-snapshot.json`（CANN 发布列表 + sources，TTL 6h）。`use_cache=False` 时不读/写缓存与快照。
- 来源：GitHub Actions API 只读（`release-docker-npu-nightly.yml` 的 `schedule`/`workflow_dispatch` runs 与 jobs；`release-docker-npu.yml` 的 `push`/`workflow_dispatch` runs；`releases`；`.github/workflows/*.yml` contents）；Docker Hub 公开 tags API（`lmsysorg/sglang-npu-nightly`、`lmsysorg/sglang-npu`）；Ascend 官方公开页面（product bulletins markdown、download-history markdown；release-notes 页可能被反爬拦截，记为 `blocked`，不伪造）。无新增必需密钥；无 token 时用公开 GitHub API（60/h），必要时 `GITHUB_TOKEN`。
- warning 形状同 §1.2；Docker 新增 code：`RUNS_FETCH_FAILED`、`JOBS_FETCH_FAILED`、`WORKFLOW_SNAPSHOT_FAILED`、`WORKFLOW_MATRIX_MISMATCH`、`DOCKERHUB_FETCH_FAILED`、`RELEASES_FETCH_FAILED`、`RELEASE_WORKFLOW_FALLBACK`、`CANN_FETCH_FAILED`、`CANN_SOURCE_FAILED`、`CANN_RELEASE_LIST_UNAVAILABLE`、`SNAPSHOT_WRITE_FAILED`。任一 warning → 对应文件 `degraded=true`；`pending` 不置 `degraded`。

### 9.2 `status.json` — 夜间 14 天可用性

顶层：`schema_version`、`generated_at`、`timezone:"Asia/Shanghai"`、`source`、`available`、`degraded`、`warnings`、`days_count`、`window{start,end,days,timezone}`、`source_kind`（`live|snapshot|unavailable`）、`snapshot_captured_at`、`dockerhub{nightly,release}`（`repo/available/source/fetched_at/tag_count/tag_names`）、`workflows{nightly,release}`、`workflow_matrix`、`columns`、`days[]`、`events[]`、`recent_runs{nightly[],release[]}`、`rules.required_images{status,reason}`、`pending[]`、`provenance`、`notes[]`。

- **A 口径**：`columns` 仅 2 个最终多架构 manifest：`a3-cann9.2.0`（tag `main-cann9.2.0-a3`）与 `950-cann9.2.0`（`main-cann9.2.0-950`）；每个 column 带 `platform_tags{amd64,arm64}`（`<manifest>-amd64/arm64`）。4 个平台 tag **不是主列**，只出现在 `days[].platforms` 与 `days[].images[*].platforms` 明细。
- `window`：`days` 个 Asia/Shanghai 日（含今日），`days[]` 新→旧；`date=YYYYMMDD`、`local_date=YYYY-MM-DD`。14:00 UTC 调度 = 22:00 北京。
- `workflow_matrix`：`label="workflow matrix (technical expectation, not a business-required set)"`，含 nightly `cann_version/devices/platforms/manifests/expected_tags/schedule`、release `cann_version/devices/platforms/tag_pattern`。
- `days[]`：`date/local_date/status/run/runs/images/platforms/merge_jobs/snapshot_at/checked/available/failed/missing/pending/not_run/unknown/inferred`。
  - `status`：`all_available|failed|missing|pending|not_run|unknown`（优先级：failed > missing > pending > unknown > all_available > not_run）。
  - `images[<column.key>]`：`key/label/device/cann/tag/status/provenance/inferred/reason/tag_last_updated/tag_updated_day/snapshot_at/snapshot_name/job/merge_job/failed_jobs/platforms`。
  - `platforms[a3-amd64|a3-arm64|950-amd64|950-arm64]`：`key/device/platform/tag/status/provenance/inferred/reason/tag_last_updated/tag_updated_day/snapshot_at/job`。
  - 单元 `status`：`available|failed|missing|pending|not_run|unknown`。`missing` = 期望 tag 未被更新/未找到（run 成功或 merge/build 成功）；`failed` = build/merge/run 失败；`pending` = run 未完成；`not_run` = 当日无 run；`unknown` = 无足够证据。
  - `provenance`：`tag`（当前 tag `last_updated` 落在此日，或该 tag 已是当前值）、`snapshot`/`snapshot+run`（run 结束后采集的本地快照 + job/run 判定）、`inferred_run`（当前 tag 已被后续 run 覆盖，用当日 build/merge job 推断，`inferred=true`）、`jobs`、`run`、`none`。**推断规则优先级**：快照观测 > 当前 tag 更新日 > 当日 run/jobs > `unknown`；禁止把推断写成直接证据。
  - `run` 为代表性 run（优先最新成功，其次未完成，其次有结论，最后最新；`schedule`/`workflow_dispatch`；不含 PR 验证 run）；`runs` 为该日全部此类 run。`recent_runs` 每类取最近 `recent_runs`（默认 5）。
- `events[]`：`date/local_date/type/severity/message/url`；`type ∈ {build_failed, merge_failed, tag_missing, stale_tag, pending, recovered}`；`severity ∈ {error,warning,success,info}`；按日期新→旧、严重度。技术信号，不是业务 required 告警。真实 12/29：`build_failed`（#1524）+ `stale_tag`×2（a3/950 manifest 仍为 12/28）。
- `rules.required_images.status="pending"`；`pending[]` 含 `{id:"required_images", note}`；**不存在** `missing_required` 字段。

### 9.3 `releases.json` — Release 镜像

顶层：信封 + `available`、`repo:"lmsysorg/sglang-npu"`、`workflow{file,url,current}`、`columns[{key,label,device}](a3,950)`、`releases[]`、`events[]`、`rules.required_release_images{status,reason}`、`pending[]`、`notes[]`、`snapshot_captured_at`。

- `releases[]`：`version/tag/released_at/release_url/prerelease/status/comparable/expected/published/missing/pending/unknown/not_run/not_built/expected_cann/expected_cann_source/expected_tags{device:tag}/expected_devices/images{device}/run/runs/workflow/source/notes`。
  - 每 release 用**该 tag 自己的 workflow matrix**（`?ref=<tag>` 读取并缓存）或当前 Docker Hub 上该 release 的 manifest tags；`expected_cann_source ∈ {actual_tags, workflow_at_tag, config_fallback, null}`；`workflow{ref,file,url,source(image github|cache|actual_tags|not_fetched|unavailable),image_repo,cann_version,devices,platforms,error}`。
  - 图片单元：`device/label/tag/expected_tag/status/provenance/tag_last_updated/digest/reason/platforms{amd64,arm64}`；`status ∈ {available, failed, missing, pending, not_run, unknown, not_built}`。`available` 仅当期望 manifest tag 存在于当前 `lmsysorg/sglang-npu` tags；`missing` = 该 release 的 run 成功但期望 tag 不在当前 tags（Docker Hub 只列当前 tags）；`failed` = 对应 run 失败且 tag 缺失；`not_run` = 历史上无该 tag 的 run；`not_built` = 该 tag 的 workflow 不构建该 device；`unknown` = 不可比（repo 不一致/workflow 不可读/Docker Hub 不可用）。
  - **v1.0.1 起的 NPU 专用 repo**：v1.0.1 之前（v1.0.0 及更早）workflow 实际推送到 `lmsysorg/sglang`；这些 release 在 `lmsysorg/sglang-npu` 口径下为 `unknown`（`comparable=false`、`expected/published/missing=null`），**不是** `missing`；`notes` 说明 repo 差异。`workflow.image_repo` 记录该 tag 的实际 repo。v1.0.1 等新 release：`comparable=true`，`expected`=该 tag workflow 构建的 a3/950 device 数，`published`=当前存在 manifest 数；**不输出 `complete`/`incomplete`**。
  - `events[]`：`release_failed`（run 失败，error）与 `release_image_missing`（可比 release 的期望 manifest 缺失；run 成功时 warning 并注明 Docker Hub 仅当前 tags），字段同 status events + `tag`。
- `rules.required_release_images.status="pending"`；`pending[]` 含 reason；真实数据：v1.0.1 `available` 2/2；v1.0.0 及更早 `unknown`；v0.5.21 run #945 失败产生 `release_failed`。

### 9.4 `cann.json` — CANN 版本与 CI 跟踪

顶层：信封 + `available:true`、`release_list{available,reason}`、`cache{mode(live|fresh_cache|cache|none),captured_at,ttl_hours,age_hours}`、`ci`、`links`、`sources[]`、`latest_stable`、`latest_stable_released_at`、`stable[]`、`prereleases[]`、`rows[]`、`summary`、`signals[]`、`pending[]`、`notes[]`。

- `ci`：`cann_version`（nightly 列口径）、`release_cann`（release track）、`kernel_tag`、`kernel_tag_source(workflow_snapshot|config)`、`workflow_snapshot(live|fallback)`、`source(workflow_snapshot|config_fallback)`、`tracks[]`（nightly/release：`workflow/workflow_url/ref/cron/triggers/schedule_utc/cann_version/kernel_tag/devices/platforms/image_repo/manifest_tags/tag_prefix|tag_pattern/source`）。当前：CANN 9.2.0、kernel `2026.12.0.post11`。
- CANN 行：`version/channel(stable|alpha|beta|rc)/prerelease/released_at/days_since_release/title/release_url/sources/verdict/verdict_label/ci_tracks[]/nightly_image/release_images[{tag,release,device,cann}]/next_step`。
  - `verdict`：stable → `in_ci`（=CI 版本）/`not_in_ci`（版本 > CI 版本）/`superseded`（< CI 版本）/`unknown`；非 stable → `preview`。
  - **stable 决定 newest / CI lag / not-in-CI**；alpha/beta/RC 只进入 `prereleases`（`channel` badge），**不进入** `latest_stable`、`ci_lag_versions`、`not_in_ci`、`ci_lag_days`。
  - `summary`：`newest/newest_stable/newest_tested/ci_version/ci_tracks/latest_stable_not_in_ci/ci_lag_versions/ci_lag_days/days_since_latest_stable/ci_version_age_days/not_in_ci/superseded/preview/stable_count/prerelease_count`。`ci_lag_days` = 最新 stable 发布日期 − CI 版本发布日期（天；CI 已是最新 stable 时为 0；缺日期为 `null`）。当前：newest stable 9.2.5（2026-12-15），CI 9.2.0（2026-10-17），`ci_lag_versions=[9.2.5,9.2.2,9.2.1]`、`ci_lag_days=59`、`days_since_latest_stable=15`、`ci_version_age_days=74`。
  - `release_images`：仅当行版本 = release workflow 当前 CANN 时附上当前可用的 release manifest tags（当前 9.2.0 → `v1.0.1-cann9.2.0-a3/950`）。
  - `signals[]`：`ci_lag`（warning，带最新公告 URL）、`ci_current`（success）、`preview`（info）、`cache`（info）/`stale_cache`（warning）、`cann_unavailable`（warning）。
  - `sources[]`：`{name,url,status(ok|blocked|failed|empty|not_fetched),note}`（`bulletins_md`、`download_md`、`release_notes`、`compatibility`）；`release_list.available=false` 时 `stable/prereleases` 为空、`pending[{id:"cann_releases",note}]`、`newest_stable=null`，不伪造版本；`ci` 仍从 workflow/配置给出。
  - `cache.mode`：`live`（本次抓取）、`fresh_cache`（TTL 内直接复用）、`cache`（抓取失败回退旧缓存，`stale_cache` signal + `CANN_FETCH_FAILED`）、`none`。

### 9.5 业务规则与测试

- `rules.required_images` / `rules.required_release_images` = `pending`（原因写入 `reason` 与 `pending[]`）；Docker 契约测试断言不存在 `missing_required`、`complete`/`incomplete`。
- 采集器/页面测试：`tests/unit/docker_images/*`、`tests/unit/test_docker_images_build_hook.py`、`tests/contract/test_docker_images_contract.py`、`tests/e2e/test_docker_images_page.py`、`tests/js/docker-images-render.test.mjs`；nav/multipage 断言同步更新。
- 部署：不修改 `.github/workflows/collect-deploy.yml`；`scripts/build_site.py` 在 `GITHUB_ACTIONS=true` 时以子进程 best-effort 运行 `collect docker-images`（无 token 时用公开 GitHub API），失败/超时不影响构建。
