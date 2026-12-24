# 决策记录（2026-12-24）

> 来源：用户在 2026-12-24 通过逐项选择确认；覆盖 `03-open-questions.md` 中与 **Nightly CI** 及工程基础相关的条目。
> 状态：**Nightly CI 范围与行为已确认**；其他页面（Coverage / Day-0 / NPU PRs）仍待确认，不在本次冻结范围内。
> **2026-12-24 后续变更**：用户当日新标准（见根 `AGENTS.md`）要求 NPU 看板只保留 NPU 线路；下方「线路」行已更新为 NPU 3 条，NVIDIA 对照线已移除（见 §5）。
> 影响文档：`docs/specs/002-nightly-ci/spec.md`、`docs/design/01-architecture.md`、`docs/design/02-data-contracts.md`、`docs/design/00-project-analysis.md`；实现计划见 [docs/plans/2026-12-24-nightly-ci.md](../plans/2026-12-24-nightly-ci.md)。

## 1. Nightly CI 页面决策

| 决策项 | 用户选择 | 落地含义 |
|---|---|---|
| 本期顺序 | **先做 Nightly CI**；其他三页后置 | 平台/采集基础 + Nightly CI 优先；其他页面等业务确认后再做（`Q-P3`） |
| 线路（`Q-B1`/`Q-S3`） | **仅 NPU 3 条**：`nightly-test-npu.yml`、`nightly-pr-test-npu.yml`、`release-docker-npu-nightly.yml`；不再包含 NVIDIA 对照线（2026-12-24 后续用户指令，取代当日早先的「NPU 3 + NVIDIA 3」决定，见 §5） | 排除 `full-test-npu.yml`、`pr-test-npu.yml`、`coverage-collection-npu.yml`、`release-docker-npu.yml`、`ci-failure-monitor-*` 等 |
| `release-docker-npu-nightly` 展示（追加确认） | **作为独立构建线路** | 展示 build/merge job 成功/失败/耗时/链接；**不参与测试通过率、测试数**；`line_kind = image_build` |
| 事件过滤（`Q-B24`） | **只计 `schedule`**；`latest` = 最新 scheduled 有效 run | PR 分支临时触发的 nightly run 排除；`workflow_dispatch` 标 `manual`、默认不计入通过率/趋势 |
| 日程/聚合模型（`Q-B28`） | **run 槽位模型** | 每条线路配置 cron 槽位 + 时区 + 宽限（默认 **4h**，可配）；多条 run/日按 run 计通过率、按天汇总；日状态任一有效 run 失败即 fail；条件 job（奇偶日/星期轮换/`job_filter`）不判 missing、标 `conditional`；跨天 run 在健康卡算 running、日报归开始日期 |
| 首版模块（`Q-S2` Nightly 部分） | **按推荐 MVP** | 线路健康卡、7d/14d、Daily Run Overview、Pass Rate Trend、Test Results（job + 文件级 TIMINGS）、Job Status Matrix、自动选 latest、Actions/日志链接、降级/空态；30d/Copy/导出后置 |
| AI/失败分析（`Q-B2`） | **全部不做** | AI Analysis/Fix、AI Review、CI Monitor Daily Report、失败聚类/cause-fix、Failures by PR Author、Suspect PR comments、`Analyze failure report`、其 `cross-reference failures with recommendations` 子 job、`Recommend tests from coverage`/`recommend-tests-from-coverage`、`failure_report.md` 采集/展示全部本期不做（最终评审后过滤规则落地；gate/build/config job 保留） |
| 窗口/回填/解析深度（`Q-B3`/`Q-E13`） | **7d/14d；回填 14 天；文件级最近 7 天 + 全部失败 job** | job 级结果全量；文件级 TIMINGS 先覆盖最近 7 天与所有失败 job；job 级日志缓存、限并发、失败不写 0；不把未解析当 0 |
| 时间/日期口径（`Q-E6`） | **UTC 存储 + Asia/Shanghai 归日/默认显示** | 时区切换后置；跨天 run 归开始日期并标注 ongoing |
| 失败展示深度（`Q-B25`） | **状态 + 失败 job/链接 + 文件级失败 + exit code** | 不做根因/分类/AI/人工备注；`exit code 137` 仅作事实展示 |
| 范围 | Nightly CI 不含其他页面（Coverage/Day-0/NPU PRs/Benchmarks 等） | 其他页面继续 `Draft`，问题保留 |

## 2. 工程基础决策

| 决策项 | 用户选择 | 落地含义 |
|---|---|---|
| 技术方案（`Q-E1`） | **A1 静态快照** | Python 采集器 + 静态 JSON + 原生多页 HTML/ES Modules + 本地 Chart.js；零后端、无 Node 构建（Nightly 不需要 Node） |
| 代码位置（`Q-E2`） | **当前目录作为项目根 + `git init`** | 在现有 `docs/` 旁建立 `collector/`、`web/`、`config/`、`site/`、`tests/` 等；保留原调研文件 |
| 运行/部署（`Q-E3`/`Q-E4`/`Q-E5`） | **先本机跑通（当前 gh token）；生产部署/定时/专用 token 上线前再定** | 先做本地 CLI + 本地静态预览；GitHub Actions/内网静态/Pages 与生产 token 后置；不把个人 token 入库 |
| UI 语言（`Q-E10`） | **英文界面（对齐 AMD）** | 页面文案、状态、空态、说明均为英文；文档仍中文；技术术语保留 |
| 公共壳（`Q-S5`/`Q-E8`） | **英文 + 公共壳按推荐** | 静态快照提示、Updated X ago、空/错/降级、404、资源本地化本期做；Copy/CSV、GitHub Status、localStorage、时区切换后置 |
| 目标用户/成功标准（`Q-S0`） | 未单独提问（沿用默认） | 面向 CI 维护者/工程师；核心问题为夜间健康与失败定位；暂不改 |
| 历史/存储（`Q-E7`） | 未单独提问（采用工程默认；plan Task 1/7/11 固化） | 解析结果/窗口 JSON 写 `site/api/`；原始日志与缓存放本地 `data/`（gitignore）；不提交大日志；原子写，可回滚上一版快照 |
| 依赖（`Q-E9`） | 未单独提问（采用工程默认；plan Task 1 固化） | Python 3.12 + `requests`/`PyYAML`/`croniter`/`Jinja2` + `pytest`；站点运行不依赖 Node；JS 渲染测试可用 Node（dev-only，可选） |

## 3. 仍未确认 / 后置

- **其他页面业务规则**：Coverage（尤其 `Q-B8` 匹配键）、Day-0、NPU PRs 全部保留；Nightly 实现不被它们阻塞。
- **AGENTS.md 落盘（`Q-P1`）**：草案已更新到当前决定；是否替换根 `AGENTS.md`/是否嵌套仍待确认（不阻塞 Nightly 先做）。
- **验收形式（`Q-P3`）**：默认本地运行 URL + 页面走查 + 数据核验记录；如需截图/录屏/部署地址请说明。
- **四页集合（`Q-S1`）**：本轮未单独重问；按此前 4 页推断，Nightly 优先；其他页后置。
- **Nightly 验收细节**：默认按 `002-nightly-ci/spec.md` 的 AC；如对某个模块/文案有特定要求，plan 前可调整。


## 4. 最终评审批次（2026-12-24，实现修正，无范围变更）

- 维持既有决策：不做 AI/失败分析；`Analyze failure report`、`cross-reference failures with recommendations`、`Recommend tests from coverage` / `recommend-tests-from-coverage` 从采集与展示中排除；gate/build/config job 保留。
- `Q-B28` run-slot 模型新增 `slot_coverage`，暴露多槽位线路的 missed/pending 槽位（如 `npu_nightly_pr` 14 天 28 期望 / 25 met / 2 missed / 1 pending），矩阵 cell 仍只表示 run/job 结果；条件 job 在 valid-run 日缺席标 `conditional`，线路槽位 missed 时 `missing` 优先。
- FR-NC-06 持续失败用矩阵行标记实现（`failure_count`/`trailing_fail_streak`/`persistent_failure`）；FR-NC-10 日志状态区分 `log_available`（已取原始日志）与 `log_parsed`（解析出结构化发现）；单 job 解析异常隔离为 `LOG_PARSE_FAILED`；job 列表获取失败时每日计数显示 `—`；发布文件 0644；打包/`pythonpath` 修复。
- 无新增页面/功能范围；完整 14 天全量日志回填与生产部署/定时/专用 token 仍后置。

## 5. 2026-12-24 后续范围变更（NVIDIA 对照线移除）

- 用户新标准（根 `AGENTS.md`）：NPU 看板的功能、布局与交互对齐 AMD 看板，但数据与线路只用 NPU；NVIDIA 对比线与 NVIDIA 对照线路已从 NPU 看板移除。
- 落地：`config/nightly_ci.yml` 只保留 `npu_nightly`、`npu_nightly_pr`、`npu_image`；采集输出、数据契约、测试、当前文档与真实快照同步为 3 条 NPU 线路；`npu_image` 仍为独立 `image_build` 线路。
- 历史 6 线路决策/验收记录保留在 §1 原决策背景与 `04-review-log.md`（均已加注），不作为当前范围。
- 定稿提交：`refactor: remove NVIDIA lines from NPU dashboard`（`feat/nightly-ci`）。
