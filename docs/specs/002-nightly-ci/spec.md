# Spec 002 — Nightly CI 页

> 状态：**Frozen v1.0（2026-12-24）；同日修订：仅 NPU 3 条线路** · 页面 ID：`nightly-ci` · 路由：`/nightly-ci/`
> 决策依据：[05-decisions.md](../../design/05-decisions.md)（2026-12-24 用户确认）
> 相关：[项目分析](../../design/00-project-analysis.md) · [数据契约](../../design/02-data-contracts.md) · [待确认事项](../../design/03-open-questions.md)
> 变更规则：本 spec 已冻结；任何范围/口径变更需用户确认并记录新决策，不得静默偏离。
> **2026-12-24 范围修订**：按用户当日新标准（见根 `AGENTS.md`），NPU 看板只展示 NPU 线路；NVIDIA 对比线已从配置、采集、契约与页面移除。本文已同步为 3 条线路（`npu_nightly`、`npu_nightly_pr`、`npu_image`）；历史 6 线路验收证据保留在 [04-review-log.md](../../design/04-review-log.md) 并已加注。

## 1. 目的（为什么做）

回答四个问题：
1. NPU 夜间测试（及各线路）今天/最近是否健康？通过率趋势如何？
2. 哪些 job/suite 最近反复失败？哪些应跑却没跑？
3. 某次 run 每个 job 的结果、耗时、测试文件结果如何？如何跳到原始 Actions？
4. NPU 各线路是否都在按日程正常运行、有没有漏跑？

> 本期**不做**任何 AI 分析/失败根因/CI Monitor 日报；只做原始结果与统计（`Q-B2` 已确认全部不做）。

## 2. 目标与非目标

**目标**
- 基于 GitHub Actions 的 runs/jobs/日志，给出 3 条 NPU 线路的每日健康、通过率趋势、job 状态矩阵、run 详情：
  - NPU 测试线：`npu_nightly`（Nightly Test (NPU)）、`npu_nightly_pr`（Nightly PR Test (NPU)）；
  - NPU 镜像构建线：`npu_image`（Release Docker Images Nightly (NPU)），作为独立构建线路。
- 正确区分「今天正在跑」「今天没排期」「应跑漏跑」「失败」「跳过」「无日志」。
- 支持 7d/14d 窗口；英文界面；静态快照/降级/空态清晰可见。
- 本机先跑通（当前 `gh` token），生产部署/定时器/专用 token 上线前再定。

**非目标**
- AI 分析 / 失败聚类 / cause-fix / 失败日报 / suspect PR comments / PR 作者失败排行 / `Analyze failure report` / `failure_report.md`（`Q-B2`：全部不做）。
- PR Test 页（`pr-test-npu` 的 PR 门禁页面）不属于本期；`pr-test-npu` 不作为 Nightly 线路。
- `full-test-npu`、`coverage-collection-npu`、`release-docker-npu.yml`（非 nightly 发布）、`ci-failure-monitor-*` 不纳入。
- Runner Health、Benchmarks、Docker Images 页（镜像构建只作为本页独立线路展示）。
- 30d 窗口、Copy/CSV/截图导出、时区切换、GitHub Status、localStorage（后置）。
- 不解析/不展示代码覆盖率、不分析日志根因、不修改上游 workflow、不触发重跑。

## 3. 用户与场景

- **CI 维护者**：早上看各线路是否绿、哪些 suite 挂了、有没有漏跑；点进某 run 看 job/test。
- **值班/工程师**：看某个 job 最近是否一直失败、失败的文件/测试是什么、跳到 Actions 日志。
- **管理者**：看通过率趋势与各线路健康；看 nightly 镜像构建是否正常。

## 4. 范围（模块）

| 模块 | 本期 | 说明 |
|---|---|---|
| 线路健康卡（Nightly CI Health） | Must | 3 条 NPU 线路（2 条测试线 + 1 条镜像构建线）最新状态/通过率/streak/最新 run 链接/是否 running |
| 7d / 14d 窗口 | Must | 切换；默认 7d；30d 不做 |
| Daily Run Overview | Must | 日期 × 线路的 run 数、job 通过/失败/跳过、测试项通过/总数（测试线）；构建线只显示 job 状态，不显示测试数 |
| Pass Rate Trend | Must | 测试线按 run/按日通过率；构建线不进入“测试通过率”趋势（卡片/日视图展示构建成败） |
| Test Results | Must | 选择线路/run，默认自动选最新 scheduled 有效 run；job 表 + 文件级 TIMINGS 结果 + Actions/日志链接；构建线仅 job 表 |
| Job Status Matrix | Must | 测试线 suite/job × 最近 run/天；构建线 build/merge job；区分 missing/not_scheduled/conditional |
| 缓存/降级提示 | Must | 数据时间、静态快照说明、日志缺失/部分失败提示 |
| 失败展示（文件级失败 + exit code） | Must | 失败状态、失败 job 名/链接、文件级失败、exit code/日志链接；不做根因/分类/AI |
| CI Monitor Daily Report / CI Failures by PR Author / Suspect PR comments | **不做** | 失败分析/AI，后续版本 |
| AI Analysis / Fix / AI Review | **不做** | 只保留最小扩展位（`Q-E11`），不显示空壳功能 |
| 30d / Copy / CSV / 时区切换 / GitHub Status / localStorage | **后置** | 不在本 spec 范围 |
| 硬件筛选（A3/A5/950）、无 job 链接记录 | Should | 无 job 链接的记录明确标出；构建线 hardware 如可得则显示 |

## 5. 数据来源与口径（已确认）

- **来源**：GitHub Actions workflows / runs / jobs / job logs / run artifacts（按需）。
- **线路与日程**（cron 为 UTC；宽限默认 4h，可配）：

| 线路 ID | workflow | 展示名 | 类型 | schedule | 事件/槽位 |
|---|---|---|---|---|---|
| `npu_nightly` | `nightly-test-npu.yml` | Nightly Test (NPU) | test | `0 16 * * *`（北京次日 00:00） | schedule，1 槽位/日 |
| `npu_nightly_pr` | `nightly-pr-test-npu.yml` | Nightly PR Test (NPU) | test | `0 8,20 * * *`（北京 16:00/04:00） | schedule，2 槽位/日 |
| `npu_image` | `release-docker-npu-nightly.yml` | Release Docker Images Nightly (NPU) | image_build | `0 14 * * *`（北京 22:00） | schedule，1 槽位/日 |

  - **排除**：`full-test-npu.yml`、`pr-test-npu.yml`、`coverage-collection-npu.yml`、`release-docker-npu.yml`、`ci-failure-monitor-diffusion-npu.yml`、`diffusion-ci-gt-gen-npu.yml`。
- **事件**：只计 `event = schedule`；`latest` = 最新 scheduled 有效 run；`workflow_dispatch` 标 `manual`，默认不计入通过率/趋势；**`pull_request` 触发的 nightly workflow run 一律排除出健康度/趋势**（已实测 PR 分支可临时加 `pull_request` 触发器）；`release-docker-npu-nightly` 的 PR paths 触发也不计入。
- **期望日程模型（run 槽位）**：
  - 每条线路按上表 cron + 时区计算期望槽位；宽限默认 4h（配置项）；`missed` = 应跑槽位超过宽限仍无有效 run；`not_scheduled` = 该日/槽位本就不应跑；无法判断 → `unknown`。
  - 多条 run/日：`LineSummary` 通过率按 run 计；Daily Run Overview 按天汇总 runs；日状态 = 任一有效 run 失败则 fail、全部成功则 pass、无有效 run 则 skip/missed；`streak` 按 run 计（连续成功/失败 run 数）。
  - 条件 job（奇偶日多机 accuracy、gsm8k/gpqa 星期轮换、`job_filter`）**不判 missing**：在矩阵中标 `conditional`，只按实际出现的结果展示；配置中维护 `conditional_jobs` 模式。
  - Job Status Matrix：对配置/实际观察到的 job 判定；required job 缺失才标 `missing`；条件 job 不误报。
  - 跨天 run：健康卡若存在 queued/in_progress 的 run（含昨日开始今日未完）→ `running`；日报归**开始日期**（Asia/Shanghai）并标注 ongoing。
- **时间口径**：存储 UTC；按天下分组与默认显示用 **Asia/Shanghai**；`today`/running 判断同此；跨天 run 归开始日期；时区切换后置。
- **通过率**：只统计窗口内已完成的、纳入范围的 scheduled run；通过 = success；失败 = failure/timed_out/startup_failure；cancelled 不计入分母（在页面/契约注明）；in_progress/queued 不计入分母但显示 running；每个数字的分子/分母可见。**构建线**通过率 = build/merge 成功 run / 完成 run，不参与“测试通过率”，没有测试数。
- **有效 run**：测试线 = 至少一个测试类 job 终态且有结论/测试结果，排除全 skipped/仅 gate/config 的空跑；构建线 = build/merge job 终态（成功/失败），排除仅 skipped/取消的空跑。`latest` 按此定义。
- **窗口与回填**：7d/14d；首次回填 **14 天**；job 级结果全部解析；文件级 TIMINGS 先覆盖**最近 7 天 + 全部失败 job**（后续可扩到 14 天）；缺失显示 `—`/`null`，不写 0。
- **日志解析**（已验证；fixture 来自真实日志）：
  - `Test Summary: P/T passed` → `tests_passed/tests_total`（分母为文件数）；
  - `Begin (i/n)` 分母是**文件数−1**，不能推总数；
  - `TIMINGS` JSONL → 文件级 `{file, passed, elapsed}`（仓库相对路径）；
  - `✗ FAILED: <path> returned exit code N` + 汇总块 `✗ FAILED:` → 失败文件/exit code；`exit code 137` 通常是 SIGKILL（超时/OOM），只作事实展示；另有 `✗ TIMEOUT:`、`[CI Retry]`、`↻ RETRIED:`；
  - 日志需 token（匿名 403）；单 job 1.8–3.9MB、下载可能需数分钟；整 run zip 当前不可靠；**job 级日志 + 缓存 + 限并发 + 超时重试**；不实时拉日志。
- **job 归一化**：嵌套/前缀/分区/多机 case 归一为 `suite/partition/case/kind/hardware`；分区聚合 fail 优先、测试数按文件去重；多机无 Test Summary 时测试数 `—`。
- **数据契约**：`api/nightly-ci/status-days-7/14.json` + `api/nightly-ci/runs/<run_id>.json`（`02-data-contracts.md` §3；已加入 `line_kind`/`expected_slots`/`jobs` 约定）。
- **当前事实**：最近 40 条 `nightly-test-npu` run 中 12 次 schedule 全部 failure；最新 scheduled run 35 jobs（26 success/7 failure/2 skipped）。页面必须清晰展示失败状态/job/链接/文件级失败；不做根因。

## 6. 功能需求

| ID | 优先级 | 需求 |
|---|---|---|
| FR-NC-01 | Must | 顶部提供 7d/14d 切换（默认 7d）；切换后所有模块同步；窗口长度/日期范围可见。 |
| FR-NC-02 | Must | 页面头部：`Nightly CI Health` + 说明、7d/14d、刷新、3 个 NPU workflow Actions（PR Test / Nightly / Release Docker Images）；Daily Run Overview 头部展示选中 run 的 6 张 KPI 卡（Jobs Passed / Failed / Skip/Cncl / Tests Passed / Pass Rate 或 Build Rate / Total Duration），随选中 run 更新；构建线不显示测试数。线路槽位覆盖、missed/pending 与状态由日报行、矩阵底部 slot coverage 与 warning 暴露（2026-12-24 起不再有独立 line cards）。 |
| FR-NC-03 | Must | Daily Run Overview：按日期分组（rowspan）、每条 scheduled run 一行（Date / Workflow / Jobs Passed / Failed / Skip/Cncl / Tests Passed / Pass Rate / Duration）；构建线标注 Image build 且无测试数；槽位 missed/pending 徽章与无 run 日的 `Scheduled` 占位行可见；点击行选中该 run（键盘 Enter/Space 同样可选中）；无数据 `—`。 |
| FR-NC-04 | Must | Pass Rate Trend：测试线路按日 run 通过率折线，支持 Pass Rate / Duration 切换（Duration = 当日完成有效 run 的 duration 合计，单位小时）；hover 显示数值、run 数与时长；无数据日为断点不伪造 0；构建线不进入趋势；支持隐藏趋势（localStorage 记忆）。 |
| FR-NC-05 | Must | Test Results：run 选择器（按线路分组）+ Hardware / Only failed 筛选；默认自动选当前线路过滤下的首条 run；job 表列 Job Name / Status / Duration / Tests / Files / Log；失败优先排序；文件级 TIMINGS 与失败文件/exit code/timeout/parse warnings 收在可展开 `<details>`；`log_available`/`log_parsed` 提示保留；构建线 build/merge job 的 tests 显示 `—`。 |
| FR-NC-06 | Must | Job Status Matrix：按 suite/job × 日期（新→旧）展示 pass/fail/skip/missing/not_scheduled/conditional/running/unknown 符号 + 图例 + tooltip；行按线路分组；支持 Show passing jobs（与 Only failed 互逆联动）、Hardware、线路按钮筛选；持续失败行 `Persistent failure (N fails)` 徽章 + 高亮；条件 job 不判 missing；已解析测试数显示在单元格符号下（未知在 tooltip 为 `—`）；底部展示矩阵顶层 slot coverage。 |
| FR-NC-07 | Must | 严格区分 `not_scheduled`（该日/槽位本就不应跑）、`missed`（应跑超过宽限仍无有效 run）、`conditional`（条件 job 本轮不应跑/未出现）；无法判断 → `unknown`；口径写入 README、矩阵图例与 tooltip（2026-12-24 起不再保留旧底部说明区）。 |
| FR-NC-08 | Must | running：有 queued/in_progress 的 scheduled run（含昨日开始今日未完）时显示 running，不得用昨天结果误标；跨天 run 按开始日期归属并标注 ongoing。 |
| FR-NC-09 | Must | 所有 job/run 提供 Actions 链接（及可用时日志链接）；无链接记录明确显示（如已删除/无权访问），不空白。 |
| FR-NC-10 | Must | 数据降级：日志缺失/获取失败/部分 job 未解析时显示 warning，测试数显示 `—`，不按 0 计；保留可用的 job 级结论。 |
| FR-NC-11 | Must | 缓存/静态快照提示：显示数据生成时间与「job 明细可能来自缓存/静态快照」说明。 |
| FR-NC-12 | Should | 过滤：线路、硬件（A3/A5/950）、状态、仅失败；run 选择器可按日期/run 号搜索。 |
| FR-NC-13 | Must | 仅 NPU 线路：配置、数据与页面只包含 NPU 线路（当前 `npu_nightly`、`npu_nightly_pr`、`npu_image`）；`npu_image` 保持独立构建线；新线路须先改配置/契约/文档再展示。 |
| FR-NC-14 | Must | 失败展示：失败状态 + 失败 job 名/链接 + 文件级失败（TIMINGS passed=false / FAILED 行）+ exit code/日志链接；`exit code 137` 只作事实；不做根因/分类/AI/人工备注。 |
| FR-NC-15 | Must | 口径说明写入 README（UI 与 How the numbers are computed）、矩阵图例、tooltip 与 warning 文案；页面按 AMD Nightly CI 克隆，不再保留旧的底部 `How to read this page` 说明区。 |
| FR-NC-16 | Must | 构建线 `npu_image`：作为独立线路展示 build/merge job 状态/耗时/链接；不参与测试通过率/测试数；与测试线视觉上区分（如 “Image build” 标签）。 |
| FR-NC-17 | Must | UI 英文（对齐 AMD 术语）；公共壳含静态快照提示、Last Updated（Asia/Shanghai 绝对时间）、固定时区徽章、GitHub 下拉链接、loading/空/错/降级、404、资源全部本地化（Bootstrap 5.3.0 / Bootstrap Icons 1.11.0 / AMD style.css / Chart.js 4.6.3）；Copy/CSV、时区切换、live GitHub 状态点、AI 报告区后置。 |

## 7. 界面线框（英文 UI）

> **2026-12-24 更新（用户标准见根 `AGENTS.md`）**：Nightly CI 页面按 AMD Nightly CI 1:1 克隆——Bootstrap 5.3.0 + Bootstrap Icons 1.11.0 + AMD `style.css`（light-only 适配）与本地 Chart.js 4.6.3；NPU 数据与 3 条 NPU 线路。旧的自定义 Line cards、底部 `How to read this page` 说明区与旧 warning strip 已移除；AI 报告区（Cause & Fix PRs / CI Monitor Daily Report / CI Failures by PR Author）因上游报告未采集而整体缺省，不伪造。以下为当前线框。

- 公共壳（AMD 同款）：蓝色 `navbar navbar-expand-lg navbar-dark bg-primary`（`SGLang Dashboard` + `NPU` 徽章；Summary / Coverage / Benchmarks / Nightly CI[active] / Day-0 / Docker Images / Runner Health / NPU PRs，未来页 disabled + Coming soon；右侧 GitHub 下拉：3 个 NPU workflow + SGLang Repo + GitHub Status，链接由快照动态填充）；`static-banner`；右侧 `Last Updated: YYYY-MM-DD HH:MM:SS (Asia/Shanghai)` + 固定时区徽章；footer；404 卡片。
- Header：`Nightly CI Health`（moon icon）+ `Upstream nightly test pass/fail tracking — scheduled runs on main, Ascend NPU workflows`；window range；refresh；`7d / 14d`；workflow Actions `PR Test`（info）/ `Nightly` / `Release Docker Images`；无 NV/AMD 专用按钮。
- Daily Run Overview（左 `col-lg-6`）：头部 `line-select`（`All NPU lines` + 3 条线路）、`Hide trend`、selected-run 徽章（`date · line · #run`）与选中 run 的 6 张 KPI 卡（Jobs Passed / Failed / Skip/Cncl / Tests Passed / Pass Rate 或 Build Rate / Total Duration）；表格 `table table-hover table-sm overview-table`（max-height 550px）：Date / Workflow / Jobs Passed / Failed / Skip/Cncl / Tests Passed / Pass Rate / Duration；日期 rowspan 分组、每条 scheduled run 一行；行内 run 状态图标 + `#run_number` GitHub 链接；`Image build` 标签且无测试数；missed/pending 徽章；无 run 日按 slot coverage 显示 `Scheduled`（下一槽位时间）或 missed 占位行；`—` 表示未知；点击行/键盘选中该 run，选中行高亮；行 Pass Rate 为该 run 的 run-based 成败（100.0% / 0.0% / running / `—`）。
- Pass Rate Trend（左下方）：`Pass Rate` / `Duration` 切换、`Last N days`、180px Chart.js；仅测试线（构建线排除）；无完成有效 run 的日期为断点（null，不画 0）；Pass Rate 为当日 `passed / (passed + failed)`（valid scheduled completed runs）；Duration 为当日完成有效 run 的 duration 合计（小时）；点按线色 + 通过率区间/慢 run 点色。
- Test Results（右 `col-lg-6 results-col`）：头部 `Test Results` + run Actions + 选中 jobs 徽章（`passed/total passed`）+ `run-select`（按线路分组）+ Hardware + Only failed；job 表 `results-table`（固定布局）：Job Name / Status / Duration / Tests / Files / Log；失败优先排序；Files 内为可展开 `<details>`（失败文件 + exit code/timeout、测试文件 + 耗时、parse warnings）；从未取日志显示 `log unavailable`，取到未解析显示 `log fetched; no Test Summary/TIMINGS`；构建线 tests `—`；`run-meta` 行显示 run id / created / head / attempt / duration。
- Job Status Matrix（全宽）：`Show passing jobs` 开关（与 Only failed 互逆联动）、Hardware、线路按钮组（All NPU lines / Nightly Test / PR Test / Docker Images，与 Overview line filter 同步）；`Task` 列 sticky；每线路分组标题；日期列新→旧；单元格符号 ✓ / ✗ / ○ / ⊘ / · / ◐ / ⧖ / ? + tooltip（run/job id、tests `—` 或数值）；已知测试数显示在符号下；失败格链到 job 日志；持续失败 `Persistent failure (N fails)` 徽章 + 行高亮；底部图例 + 每线路 slot coverage（met/expected、missed 徽章 + 本地时间、pending 徽章 + 下一槽位）。
- 警告/状态：`warnings` 为一个折叠的 Bootstrap `alert alert-warning`（degraded 摘要 + 展开后逐条 code/message/source/time）；`main-loading` 居中 spinner；`main-error` Bootstrap danger alert + Retry；运行详情 404 在 Test Results 内给出 error + Retry，同时保留 run-record 的 KPI/徽章；空快照显示 `empty-state` alert-info、KPI `—`、空表/空矩阵/趋势占位、禁用选择器；404 页面使用公共 Bootstrap 壳。
- 状态双编码：颜色 + 文字/图标/符号；KPI 与表格 tooltip 给出分子/分母/未知原因；口径详见 README。

## 8. 边界情况

1. **PR 触发 nightly workflow**：按事件过滤排除出健康度/趋势（已实测）；不得计入。
2. **workflow_dispatch/manual run**：标 manual，默认不计入通过率/趋势；不与 missed 混淆。
3. **同 run 多次 attempt**：以最新 attempt 为准进入统计，保留 attempt 信息，不重复计 run。
4. **run 跨天**：归开始日期（Asia/Shanghai）；显示起止时间；进行中显示 running。
5. **分区 job 部分失败**：suite 聚合为 fail（worst）；分区明细可展开；测试数求和前按文件去重。
6. **多机 matrix job**：每个 case 独立展示；无 Test Summary 时测试数 `—`；不把 job 失败数当测试失败数；条件 job 标 `conditional`，不判 missing。
7. **日志缺失/超时/截断**：`null` + warning；不影响 job 结论；AI/根因不做。
8. **Test Summary 与 TIMINGS 文件数不一致**：保留两者并记 warning；不擅自修正；页面展示口径写清。
9. **job 命名变化/新 job 出现**：无法归一化归 `other` 并保留原名，不丢弃；warnings 可见；新 job 可能在 window 后期出现，不追溯判 missing。
10. **特殊 conclusion**：cancelled/skipped/neutral/action_required 按契约映射；不计 pass；`action_required` 不当成功。
11. **构建线**：`release-docker-npu-nightly` 的 PR paths 触发排除；schedule 的 build/merge 作为有效 run；无测试数；构建耗时可能长，宽限 4h 对启动判定、不限制运行时长；merge 失败则构建线失败；matrix build 任一失败 → line fail。
12. **无任何数据**：空状态 + 来源说明，不报错。
13. **回填不足**：窗口日期无数据时显示 `—`/覆盖说明，不画假 0 趋势。

## 9. 非功能需求

- 数据更新：建议每小时增量（可手动触发）；Nightly 长跑期间持续更新 running 状态。
- 性能：首屏不等待全部 run 详情；run 详情按需加载；14 天窗口 JSON 体积受控。
- 采集成本：job 级日志缓存、限并发、超时重试；首次回填 14 天分批；单 job 失败不影响全局；不实时拉日志。
- 运行：先本机跑通（当前 `gh` token）；生产部署/定时/专用 token 上线前定；token 不入库/日志/页面。
- 隐私/安全：日志文本转义；外链 `rel=noopener`；不渲染上游内容为 HTML。
- UI 语言：英文；文档中文。

## 10. 验收标准

| ID | 验收 |
|---|---|
| AC-NC-01 | 7d/14d 切换后，卡片/日视图/趋势/矩阵日期范围一致；窗口边界正确（含 Asia/Shanghai 边界测试）。 |
| AC-NC-02 | 以真实 run 为 fixture：job 名称归一化（嵌套/分区/多机）、suite 聚合、tests 解析与原始日志一致；抽查 ≥3 个 job（成功/失败/跳过）。 |
| AC-NC-03 | PR 临时触发的 nightly run 不出现在健康度/趋势；`workflow_dispatch` 标 manual 且默认不计入；测试覆盖。 |
| AC-NC-04 | running 判断正确（含跨天 run）；不显示为昨日结果；日报归属开始日期符合 Asia/Shanghai。 |
| AC-NC-05 | `not_scheduled`、`missed`、`conditional` 可区分并可验证（模拟无 run/有 run/非排期/条件 job）；未知不乱判；宽限可配。 |
| AC-NC-06 | 日志缺失/解析失败：页面 warning/`—`，job 结论仍可见；无 0 值误导。 |
| AC-NC-07 | 自动选「最新 scheduled 有效 run」符合定义：全 skipped/空跑/PR 试跑不被选中；有结果的 run 被选中；可手动切换。 |
| AC-NC-08 | 所有 run/job 链接可跳转 Actions；无链接记录显示明确标识。 |
| AC-NC-09 | 页面无 AI/失败聚类/cause-fix/suspect/failure_report 内容；扩展位不显示假功能。 |
| AC-NC-10 | 仅 NPU 线路：配置/status/workflows/matrix/runs 只含 `npu_nightly`、`npu_nightly_pr`、`npu_image`；`npu_image` 为 `image_build` 且不进入测试通过率/趋势。 |
| AC-NC-11 | 口径说明（线路/事件/槽位/窗口/时区/通过率/构建线/日志来源）与实际数据一致，抽查可复算。 |
| AC-NC-12 | 构建线：`release-docker-npu-nightly` 作为独立线路展示 build/merge 状态；不进入测试通过率/测试数；PR 触发与 dispatch 不计入；测试覆盖。 |
| AC-NC-13 | UI 为英文；公共壳（静态快照、Updated、空/错/降级、404、本地资源）可验证；Copy/CSV 等未出现。 |
| AC-NC-14 | 失败展示含失败 job/链接 + 文件级失败 + exit code；无根因/分类/AI 文案。 |

## 11. 依赖与未决

- **已确认（不再作为阻塞）**：`Q-B1` 线路/事件、`Q-B2` AI 全不做、`Q-B3` 窗口/回填、`Q-B24` latest、`Q-B25` 失败展示、`Q-B28` 日程模型、`Q-S3`（2026-12-24 修订：仅 NPU 线路）、`Q-E1` A1、`Q-E2` 当前目录+git init、`Q-E4`/`Q-E5` 本机先跑、`Q-E6` 时区、`Q-E10` 英文、`Q-E13` 日志策略、`Q-S5` 公共壳。
- **plan 阶段需完成的技术确认**（不阻塞 spec）：日志下载基准与并发/缓存实现；当前目录 git 初始化；Python 依赖确认。
- **非阻塞/后置**：`Q-E7` 存储默认、`Q-E9` 依赖默认、`Q-P1` AGENTS 落盘、`Q-P2` 评审方式、`Q-E11` AI 扩展位；其他页面问题见 `03-open-questions.md`。

## 12. 明确不做

AI 分析、CI Monitor Daily Report、失败根因聚类、cause-fix PR、CI Failures by PR Author、Suspect PR comments、`Analyze failure report`/`failure_report.md` 采集与展示、AI Review、PR Test 页、Runner Health、Benchmarks、代码覆盖率、30d 窗口、Copy/CSV、时区切换、GitHub Status；任何自动修复/建议草稿。
