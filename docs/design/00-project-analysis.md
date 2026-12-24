# 项目分析：昇腾 SGLang CI 看板（本期 4 页）

> 状态：草案 v0.2（2026-12-24）— Nightly CI 相关决策已确认（见 [05-decisions.md](05-decisions.md)）；其他页面仍待确认
> **2026-12-24 后续修订**：用户新标准（根 `AGENTS.md`）要求 NPU 看板只展示 NPU 线路；NVIDIA 对照线已移除。本文中 Nightly 的 NVIDIA 对照线分析（如线路表与「NV PR / NV Nightly / NV Weekly」行）为修订前调研记录，保留作历史背景。
> 作者：设计阶段（待用户确认）
> 相关文档：[项目宪法](../sdd/constitution.md) · [架构设计](01-architecture.md) · [数据契约](02-data-contracts.md) · [待确认事项](03-open-questions.md) · [事实核验](data-verification.md) · [需求规格](../specs/README.md)

## 1. 摘要

- 本期要做 NPU 看板的 **4 个页面**：**Coverage、Nightly CI、Day-0、NPU PRs（原 AMD PRs）**。这是根据 `昇腾SGLang-CI看板-需业务确认事项.xlsx` 的 4 个页面推断的，需用户确认（`Q-S1`）。
- 本期**不做 AI 分析**（含失败分析 / 聚类 / cause-fix / suspect comments / AI Review）。Nightly CI 的 AI 能力后续研究清楚后再加（`Q-B2`）。
- 数据基础总体可行，但**业务规则缺口明显**：
  - Coverage 的 NPU-Excluded 规则、tier 映射、headline 口径、gap 计数口径未定；
  - Day-0 的模型名单、required cells、对接流水线、checkpoint 来源、recipe 镜像来源未定；
  - NPU PRs 的跟踪仓库、纳入规则、section 分类规则未定；
  - Nightly CI 的线路清单、时间/日期口径、PR 触发 run 处理方式未定。
- 技术路线推荐 **静态快照站**（Python 采集器 → 静态 JSON → 静态页面），与 AMD 看板架构一致；最终选型待 `Q-E1` 确认。
- 建议先冻结「平台 + 页面范围 + 技术方案」，同时**尽早启动数据采集**（GitHub 日志只保留约 90 天），页面可以按 Coverage → Nightly CI → NPU PRs → Day-0 的顺序交付。
- 当前最需要用户拍板的事：确认 4 页、技术架构、每页 MVP 范围、**Coverage 匹配键（Q-B8）**、**Nightly 期望日程模型（Q-B28）**、以及业务规则由谁/何时给（详见 `03-open-questions.md`）。

## 2. 当前工作区状态

截至 2026-12-23：

- 目录内只有调研/设计类文件，**没有产品代码、没有测试、没有 git 仓库**：
  - `昇腾SGLang-CI看板-功能清单-全页面.xlsx`（18 个页面 sheet + 3 个附加表，最新全量功能清单）
  - `昇腾SGLang-CI看板-需业务确认事项.xlsx`（本期 4 页的待业务确认项）
  - `昇腾SGLang-CI看板-Coverage页样例.xlsx`、`昇腾SGLang-CI看板调研报告-*.md`、`AMD-Day0-昇腾缺口-流程图.png`、v1–v9 历史清单
  - `HANDOFF.md`、`NEXT_SESSION_PROMPT.md`、`AGENTS.md`
- 可用参考与基础设施：
  - AMD 看板本地镜像：`D:\project\dashboard-mirror\sglang-ci`（静态页面 + `api/` JSON）
  - 本地 AMD 看板服务：`http://127.0.0.1:8899/sglang-ci/`（200 可访问）
  - GitHub CLI 已登录（账号 `li159362`，scopes：`repo`、`workflow`、`read:org`、`gist`）
  - 已有本地 sglang 稀疏克隆（本次核验用，位于 `C:\Users\lxb\.dsh\tmp\sglang-src`，不应作为项目依赖路径）
- 相关但**不在本期范围**的本地资产：
  - `D:\project\NPU-Dashboard`：NPU 卡占用/排队/资源报告（Python 可执行版）
  - `ascend-ci-analyzer`、`gitcode-ci-analyzer`：其他 CI 分析工具，可参考工程实践，不复用其数据/页面
- 其他未决：新项目代码放哪里、是否建 git 仓库/远程、如何部署（`Q-E2`、`Q-E3`）。

## 3. 范围与页面拆解

### 3.1 本期范围（推断，待 `Q-S1` 确认）

| 页面 | 做 | 不做 / 延后 |
|---|---|---|
| Coverage | NPU 测试登记覆盖率、备份/分层/缺口/禁用/详情；NPU-Excluded 与 NPU Gap（**匹配键 Q-B8 + 规则确认后**；未定前只出原始 counts） | AMD 页面照搬；验证列/表；历史趋势可选 |
| Nightly CI | 已确认：NPU `nightly-test-npu`、`nightly-pr-test-npu` + 独立构建线 `release-docker-npu-nightly`；NV 对照 `pr-test`/`nightly-test-nvidia`/`weekly-test-nvidia`；run/job/测试结果、通过率、趋势、状态矩阵（见 `05-decisions.md`） | **AI 分析、CI Monitor Daily Report、失败聚类、cause/fix、suspect comments、failure_report**；PR Test 页、full-test、coverage-collection 等不纳入 |
| Day-0 | NPU 模型列表、CI、recipe、checkpoint、部署/PR、signals（范围待 `Q-B11`~`Q-B16`） | AMD 专属模型/资产；未确认字段不展示 |
| NPU PRs | NPU 相关 merged/open PR、趋势、作者、section（规则确认后）、时间窗 | AI Review；AMD 专属仓库默认不纳入 |

### 3.2 功能模块清单（来源：`功能清单-全页面` 对应 sheet）

#### Coverage（11+1 个模块）

| 模块 | AMD 行为 | NPU 现状 | 本期建议 |
|---|---|---|---|
| Coverage Overview | 4 张卡：登记/启用/覆盖率/缺口 | 原始登记/启用/禁用有；excluded/gap/tier 规则未定 | 做（口径待 `Q-B4`~`Q-B8`） |
| Test Tiers (CUDA vs AMD) | core/extra/kernel 三层对比 | NPU suite 命名不同，映射未定 | 规则确认后做；否则显示「待确认」 |
| Backend Summary | 按后端登记/启用/禁用/per-commit/nightly | 上游解析器直接输出 NPU | 做 |
| Tests by Folder | 按目录统计 | 可做（含 `mm_gen/*`） | 做 |
| NPU-Excluded NVIDIA Tests | 主动不比的 NVIDIA 测试 + 原因 + est_time | 规则未定 | 做规则引擎 + 配置；规则内容待确认 |
| NVIDIA Tests Not Run on NPU（NPU Gap） | 可比但未启用/登记 | 公式已确认；excluded/可比集合/计数单位待定 | 规则就绪后做；否则不展示猜测数字 |
| Disabled Tests | 登记中被禁用的用例及原因 | 可做（NPU 21 条） | 做 |
| Coverage Trends (Last 30 Days) | 历史快照趋势 | 无历史快照；可用 git 历史回填注册数据 | 可选，见 `Q-B9` |
| Coverage detail by day | HANDOFF 指出 AMD 页面有、原清单漏掉 | 同上，依赖历史快照 | 可选，与 Trends 一起 |
| Recently Added Tests | 上游新增/修改测试及 gap 影响 | 需 git 历史 + PR 关联 | 可选，见 `Q-B10` |
| Show details | 表格筛选/展开/详情 | 纯前端 | 做 |

#### Nightly CI（合并重复后的能力）

| 模块 | AMD 行为 | NPU 现状 | 本期建议 |
|---|---|---|---|
| 7d / 14d | 切换观察窗口 | 可做（日志/API 拉取） | 做 |
| Nightly CI Health | 各线路最新状态 + 一键跳原始 Actions | 可做；需确认线路清单与 schedule | 做 |
| 缓存提示 | 提示 job 明细可能来自缓存 | 静态快照下改为「数据更新时间/降级提示」 | 做（语义适配） |
| Daily Run Overview | 按天看各线路 job 通过/失败/跳过、测试项通过数 | 可做（需日志解析） | 做 |
| Pass Rate Trend | 各线路趋势 | 可做（历史 7/14 天） | 做 |
| Test Results | 选中 run 的逐 job 结果、日志、耗时 | 可做；注意 job 嵌套/分区/multi-node | 做 |
| 自动选最新有效 run | 选最新真正跑过东西的 run | 可做；需定义「有效」 | 做 |
| Job Status Matrix | 最近持续失败 job；按厂商/版本筛选；区分未排期/漏跑 | 可做；硬件维度 A3/A5，镜像/CANN 版本待确认 | 做（规则见 `Q-B1`/`Q-B3`） |
| NV PR / NV Nightly / NV Weekly | 与 NVIDIA 测试线对照 | 可做（NVIDIA workflow） | 待 `Q-S3` 确认 |
| CI Monitor Daily Report | 失败按根因归类，列 cause/fix PR | 无 Nightly failure monitor；PR 侧仅有 failure_report（非 AI/无 cluster） | **本期不做**（`Q-B2`） |
| CI Failures by PR Author | 谁引入失败多、谁在修 | 依赖失败聚类/cause-fix | **本期不做** |
| Suspect PR comments | bot 标记的可疑评论 | 无对应 | 不做 |
| AI Analysis | 对失败 job/测试做分析/生成修复草稿 | 无服务 | **本期不做**，预留扩展点 |

#### Day-0（9 个模块）

| 模块 | AMD 行为 | NPU 现状 | 本期建议 |
|---|---|---|---|
| Models（名单） | 主流模型 + InferenceX 新模型（9 个） | 需业务给名单（`Q-B11`）；recipe 中可发现候选 | 业务确认后做 |
| Models（状态/厂商筛选/整体统计） | 按模型展示就绪状态 | 依赖名单 + 数据 | 名单确认后做 |
| CI pass rate | 模型相关 CI 是否通过 | 需模型→workflow/suite/test 映射（`Q-B13`） | 规则确认后做 |
| CI coverage | 模型硬件/精度组合覆盖 | 同上；inventory 当前缺 NPU | 部分可行，待确认 |
| Checkpoints（原 AMD checkpoints） | 权重是否就绪 | 来源待确认（HF/ModelScope/内部） | 待 `Q-B14` |
| Cookbook / Recipe image / Recipe GPUs | 复现步骤、镜像、GPU | recipe 可解析；A3/A5 镜像大量缺失 | 部分做（标注缺失/来源） |
| Deployment / AMD PRs | 部署形态 + 模型相关 PR | 需部署规则 + PR 规则 | 待 `Q-B16` |
| Signals | 掉队/无结果等风险提示 | 需规则；本期不做 AI | 基本规则可做，范围待确认 |

#### NPU PRs（原 AMD PRs，6 个模块）

| 模块 | AMD 行为 | NPU 现状 | 本期建议 |
|---|---|---|---|
| Merged per Day | PR API 拉 730 天，按日统计 | 可做（Search API + 日期分桶） | 做 |
| 多仓库 merged/open | SGLang + Mono/Miles/AITER/MORI/InferenceX/sglang-ci/bot | 跟踪哪些仓库待确认（`Q-B17`） | 先主仓，其他待确认 |
| By Section / PRs by Author | 作者/标签/section 分组 | section 规则未定；作者可做 | 作者做；section 待 `Q-B19` |
| Upstream PRs | 上游 open/recent 中与 AMD 相关 | 需规则；可按 `Q-B18` 推导 | 做（规则确认后） |
| AI Review | AI 评审结果 | 无服务 | **不做** |
| 时间窗与分页 | 7d/30d/90d/1y/2y/YTD | 可做（数据量/API 限制见 §4.4） | 做 |

### 3.3 非目标（本期明确不做）

- `Ascend/sglang` fork；其他 AMD 看板页面；Benchmarks、Runner Health、Docker Images、AITER、Mono、MILES、AMD Bot、SGLang Info、ROCm Versions、Upstream CI、Summary（除非用户另行纳入）。
- AI 分析、失败根因聚类、AI Review、自动修复草稿。
- 功能清单增加验证列/表/链接。
- 重做 AMD 调研或重新讨论已确认的 Gap 公式。

## 4. 数据源核验结论

> 详细命令与复现见 [data-verification.md](data-verification.md)。以下为截至 2026-12-23 的结论；上游仓库/工作流变化很快，采集器必须做动态容错而不是硬编码快照。

### 4.1 Coverage

- 上游 `scripts/ci/utils/ci_coverage_report.py` 支持 `--output-format json`，解析 `test/registered/**/*.py` 的 `register_*_ci`，并按规则收集 `python/sglang/multimodal_gen/test`；输出 `summary / backend_summary / folder_summary / tests_by_folder / tests_by_suite / disabled_tests / gpu_count_summary`。
- 在本地克隆（`4f72fe1`，2026-12-23；`PYTHONUTF8=1`）上重跑 `--output-format json`（约 16s）：
  - **NPU：362 注册条数 / 341 enabled / 21 disabled**；per_commit 137 / nightly 204 / 33 suites；
  - **唯一文件数 306**（至少一条 enabled 的文件 285；52 个文件重复注册、共多 56 条注册）——与 362 注册条数不是同一单位；
  - 拆分（total/enabled/disabled；per-commit/nightly）：`extra-*` 10 suites 164/164/0（133/31）、`nightly-*` 11 suites 82/81/1（0/81）、`full-*` 10 suites 90/88/2（0/88）、`mm-gen-npu` 1 suite 4/4/0（4/0）、空 suite 1 个 22/4/18（0/4）；
  - **与 HANDOFF 的 358/337/21/135/202/32 的关系**：后者是 2026-12-22 旧快照；旧 mirror 的 `backend_summary.NPU=358` 与明细 `tests_by_suite/folder_summary` 合计 354 差 4（旧 backend 已计 mm-gen、旧 breakdown 未计）。本轮明细新增 8 条注册（4 条 `mm-gen-npu`、`test_npu_eager_swa_decode.py`×2、`test_npu_glm53_flash_layer_split.py`、`test_npu_moe_activation.py`）。**不能把 HANDOFF 的 358 当作「不含 multimodal_gen」口径**：当前去掉 mm-gen 恰为 358/337/21，是新增 4 条非 mm-gen 测试与 4 条 mm-gen 相互抵消；按 per_commit/nightly 去掉 mm-gen 后为 133/204，与 HANDOFF 的 135/202 不一致。结论：旧数据自身混用了来源/快照。
- **重要口径问题**：
  1. `full-*` 属于 `Full Test (NPU)`（仅 `workflow_dispatch`，非 nightly 定时）——90 条（88 enabled）是否算「已启用/已覆盖/可比」？
  2. 空 suite 22 条（4 enabled / 18 disabled）是 multi-node 测试：22 个文件中 17 个出现在 `nightly-test-npu.yml` 的 matrix `test_case`；**18 条 disabled 中 14 条仍被 nightly 实际执行**；4 条 enabled 中 1 条只在 full-test 跑。直接按 registry 的 enabled/disabled 会把实际在跑的用例误判。
  3. `mm-gen-npu` 4 条（多模态生成测试）：是否与 LLM 测试同一口径、是否纳入 headline/可比/gap？
  4. `extra-a-test-npu`（98 条）是 PR per-commit 门禁；`extra-b/c` 与 nightly 相关；tier（core/extra/kernel）需业务映射。
  5. 计数单位：362 注册条数 vs 306 唯一文件（285 有 enabled）；页面 headline/by-suite/by-folder/disabled 必须统一单位并说明。
  6. **匹配键（最关键）**：含 `register_npu_ci` 的文件约 303 个，其中只有 1 个同时含 `register_cuda_ci`（约 302 个 NPU 独有文件；180 个在 `test/registered/npu/`，多为 `test_npu_*` 与 CUDA 无同名文件）。**按文件路径匹配会让覆盖≈1 个文件、gap≈全部 CUDA 文件，严重失真。** 必须由业务定义「可比」匹配键：文件/函数/模型×场景映射/集合计数（`Q-B8`）；未定义前不出 gap/headline %。
- AMD 现有 `api/coverage/overview.json` 已包含 NPU 的 `backend_summary`/`folder_summary`/`tests_by_suite`/`tests_by_folder`/`disabled_tests`（旧快照：backend 358/337/21，明细 354/32 suites；21 条 NPU disabled），但 `tiers`、`amd_excluded`、`amd_gap`、扩展 `summary` **完全没有 NPU**（它们是按 AMD 规则算的，不能直接当 NPU 结论）。
- AMD 页面存在已记录的 headline 不一致：registered 97.5% vs enabled 92.4%；NPU 页不能重复这个问题（`Q-B6`）。
- 数据源补充：上游现在已有 `ci-coverage-overview.yml`（每日 06:00 UTC 跑 `ci_coverage_report.py`，`json-export` 产 `ci_coverage.json`）；我们的采集器可复用该产物或自跑 parser 并对账（`Q-E12`）。`coverage-collection-npu.yml` 生成的是 precision-test 代码覆盖率基线，**不是**本页数据源。
- 结论：Coverage 数据采集**可行**；NPU 页核心难点是 **业务规则与口径**（以及 total/breakdown 的一致性校验，`Q-B23`），不是取数。

### 4.2 Nightly CI

- 相关 workflow 与触发（截至 2026-12-23）：

| 文件 | 名称 | 触发 / 节奏 | 备注 |
|---|---|---|---|
| `nightly-test-npu.yml` | Nightly Test (NPU) | schedule `0 16 * * *`（北京时间次日 00:00）+ dispatch + workflow_call | 主力 nightly；16 个测试/性能/精度/多机 job 组（另有 config/router/gate） |
| `nightly-pr-test-npu.yml` | Nightly PR Test (NPU) | schedule `0 8,20 * * *`（北京 16:00/04:00）+ dispatch | 调 `pr-test-npu.yml` 且 `run_all_tests=true` |
| `pr-test-npu.yml` | PR Test (NPU) | `pull_request`（main/npu/**/npu-*）+ workflow_call | PR 门禁；也被 nightly-pr 和 coverage-collection 复用 |
| `full-test-npu.yml` | Full Test (NPU) | workflow_dispatch | 调 nightly-test-npu + full-* suites；非定时 |
| `nightly-test-npu-e2e-multi-node.yml` | Nightly Test (NPU) Multi Node Template | workflow_call | 被 nightly-test-npu 的 multi-node-poc 系列调用 |
| `coverage-collection-npu.yml` | Coverage Collection (NPU) | schedule 每 2 天 + dispatch | 调 pr-test-npu 的 **coverage 模式**（代码覆盖率/精准测试基线），**不是**登记覆盖率 |
| `release-docker-npu-nightly.yml` | Release Docker Images Nightly (NPU) | schedule `0 14 * * *` + PR + dispatch | **已确认纳入 Nightly CI 作为独立构建线路**（build/merge 状态；不参与测试通过率/测试数；PR 触发不计入） |
| `ci-failure-monitor-diffusion-npu.yml` | CI Failure Monitor (Diffusion NPU) | workflow_call | 被 `pr-test-npu` 的 `analyze-failure-report` 调用，产 `failure_report.md`；属待延后的失败分析/AI 能力 |
| `ci-coverage-overview.yml` | CI Coverage Overview | schedule `0 6 * * *` + dispatch | 跑 `ci_coverage_report.py --section *`；`json-export` 产 `ci_coverage.json`；Coverage 页可选数据源（`Q-E12`） |
| `coverage-rate-test-npu.yml` | PR Test (NPU) | disabled_manually | 工作流 API 中存在但文件已不在 main；不可作为数据源 |

- **workflow 清单注意**：GitHub `actions/workflows` API 返回 217 条（含已从仓库删除的旧 workflow，如 `coverage-rate-test-npu.yml`/`single-test-npu.yml`），本地主分支只有 140 个 yml；reusable 模板 `_npu-pr-test-stage.yml`/`_npu-single-node-test-stage.yml` 的 state 显示 `disabled_manually` 但仍被调用执行。**以仓库文件 + runs 为准**，不要把 API 列表当现状。
- NVIDIA 对照 workflow（已验证存在）：`pr-test.yml`（PR Test Base；schedule `0 11,23 * * *` + pull_request_target + dispatch）、`nightly-test-nvidia.yml`（Nightly Test (Nvidia)；schedule `0 14 */2 * *` + dispatch）、`weekly-test-nvidia.yml`（Weekly Test (Nvidia)；schedule `0 0 * * 0` + dispatch）。
- 作业结构：
  - `Nightly Test (NPU)` 一次 run 约 30+ jobs（含 `set-image-config`、`sgl-router-build`、`check-all-jobs`、16 个测试/性能/精度/多机组），部分组有分区（`nightly-test-2-npu-a3 / nightly-test-2-npu-a3 (0)`），多机组按配置逐个 matrix job。
  - `Nightly PR Test (NPU)` 一次 run 约 29 jobs（`pr-test-npu / ...` 前缀，包含 gate、extra-a/b/c、multimodal-gen、`Analyze failure report`、`pr-test-npu-finish` 等）。
- 日志中已验证的解析标记（2 份真实 job 日志 + `python/sglang/test/ci/ci_utils.py` 源码）：
  - `Test Summary: 30/30 passed`（成功）/ `Test Summary: 9/10 passed`（失败）；`P/T` 的分母为文件数；
  - `Begin (i/n):` 的分母是**文件数−1**（如 30 个测试为 `0/29`…`29/29`），不能用它推总数；
  - `========== TIMINGS BEGIN ==========` / `========== TIMINGS END ==========`，中间为 JSONL：`{"file": "<repo-rel-path>", "passed": true, "elapsed": 120}`；两份日志 30/30、10/10 行可解析；
  - `✗ FAILED: <path> returned exit code N`、汇总块 `✗ FAILED:` 后 `<file> (exit code N)`；另有 `✗ TIMEOUT:`、`[CI Retry]`、`↻ RETRIED:` 等标记；`exit code 137` 通常表示 SIGKILL（超时/OOM），不能直接当断言失败；
  - 日志需 token（匿名 403）；单 job 1.8–3.9MB，实测下载 254.5s（另一份 3.88MB 约 2 分钟）；整 run zip 下载到 4.27MB/84s 后中断、不是合法 zip（**run 级 zip 策略需在 plan 阶段重测/验证**）；14 天 × 多线路日志量必须预算、缓存与限流（见风险 R4、`Q-B3`）。
- **当前健康度事实**：截至 2026-12-23，最近 40 条 `nightly-test-npu` run 中 12 次 schedule **全部 failure**（12-11 至 12-22），最近一次 run 35 jobs（26 success/7 failure/2 skipped）；本期不做失败分析，但页面必须清晰展示失败 job/链接/文件级失败。
- **PR 临时触发 nightly workflow 的坑**：PR 分支可修改 `nightly-test-npu.yml` 增加 `pull_request` 触发器（例：run `51296256365`，head `3eead413`），因此按 workflow 拉 runs 时必须按 `event` 过滤/标注；否则 `Nightly Test (NPU)` 的 PR 试跑会污染每日健康度。
- **未编排/手动 run**：`workflow_dispatch`、`full-test-npu`、多机 job 的完成时间可能跨天（样例 run 从 16:00 UTC 一直跑到次日 00:00+ UTC）；按天聚合与「今天是否在跑」必须考虑。
- **日程/聚合复杂度**：`nightly-pr-test-npu`/`nv_pr` 每天 2 次 run；`nightly-test-npu` 有奇偶日（多机 accuracy）、星期轮换（gsm8k 周一至周六/gpqa 周日）与 `job_filter` 条件；按 workflow 级 cron 会把不该跑的 job 判成 missing；需 run 槽位 + 条件 job 不判 missing 的统一模型（`Q-B28`）。
- **AI / 失败分析现状**：`nightly-test-npu` 本身没有接 failure monitor；`nightly-pr-test-npu` 复用 `pr-test-npu` 的 `analyze-failure-report`（cross-reference failure report，输出 `failure_report.md` artifact），不是 AMD 式 cluster/cause/fix，也不是本期要做的 AI 分析。本期跳过整块；后续可在采集/页面加扩展点。
- 结论：Nightly CI 数据采集**可行**；核心难点是日志解析成本、job 命名/分区聚合、run 过滤与时间口径。

### 4.3 Day-0

- recipe 配置位于 `docs/src/snippets/configs/**/*.jsx`（232 个文件）。静态扫描（本地 main）：
  - `supportedHardware` 声明含 `a3`/`a5` 的 recipe **19 个**（其中 19 含 a3、7 含 a5；如 DeepSeek-V4/V4.1、GLM-5.1-ascend/5.2/5.3/5.3-flash、Kimi-K3/K3.1-Pro、MiniMax-M3、Qwen3.8/Qwen4、Qwen-Image 系列、腾讯 HY3/HY3-preview、Wan2.1/2.2、Z-Image-Turbo、Flux 等）。
  - 其中 **11 个**声明了 a3/a5 `dockerImages`（均含 a3；同时含 a5 的只有 `deepseek-ai/deepseek-v4.jsx`、`moonshotai/kimi-k3.jsx` 2 个）；**8 个没有** NPU 镜像，包括 `deepseek-v4_1.jsx`（有 4 个 verified a3/a5 cell，`runModes` 为 python-only，无 a3/a5 image）。
  - 13 个 recipe 含 a3/a5 cell，共 **33 个 cell**（a3 22 / a5 11），**29 verified**、4 in-progress（`Qwen/qwen4.jsx`）；可作为「recipe/文档层就绪」参考，但不能保证与实际 CI 使用的镜像/权重一致（HANDOFF 已明确）。
- `scripts/ci/list_stage_models.py --backend npu` 可以运行，但当前结果：32 suites、**仅 5 个 distinct model id**、0 runner labels、32/32 unmapped suites、331 个未解析文件；多数 suite 模型为空，`suite=""` 被包含（0 models），漏掉 mm_gen，且含 `FP16/BF16` 误识别。说明 NPU 模型 inventory 目前**不能直接支撑 Day-0**。
- `ci-model-inventory.yml` 仍固定 `--backend cuda`；NPU 没有对应的模型清单。HANDOFF 所说「NPU runner 已有权重缓存、Model Inventory 不是 Day-0 卡点」**无法从仓库验证**，需缓存维护方确认（`Q-B22`）。
- 测试目录：`test/registered/npu` 下已有大量模型测试（8 个一级目录、约 180 个 .py；accuracy 24 个模型目录、performance 8 个模型目录等）；可作为模型/工作流映射的线索，但业务名单必须由业务确认（`Q-B11`）。
- 结论：Day-0 **部分可做**；是所有页面里业务依赖最重、最容易被阻塞的页面。建议作为最后一页，先把已确认的模型/recipe/CI 子集做出来，未确认字段显示「待确认/未接入」。

### 4.4 NPU PRs

- GitHub Search API 计数（2026-12-23）：
  - `repo:sgl-project/sglang is:pr label:npu` → **3383**（merged 1600，open 603；不同时刻会波动约 ±1）；
  - `NPU in:title` → 2177；`Ascend in:title` → 642；`label:run-ci-npu-extra` → 208（该 label 是 PR 自动跑 NPU 的触发条件之一，与 `label:npu` 不是一回事；无 `ascend` label）；
  - 近 30 天 merged 305、近 14 天 created 333（体量不小）。
  - Search 结果包含 `labels`、`user.login`、`created_at`、`closed_at`、`pull_request.merged_at`、`draft` 等，足以支持 merged/open 趋势、作者、时间窗、按标签/标题规则分组；**不需要**逐 PR 拉详情（除非未来要 coauthors/reviewers/merged_by，AMD 有，但本期页面不需要）。
- 限制与风险：
  - Search API 单查询最多返回 1000 条（`page=11` 返回 422）→ 需要按日期分桶（月/周）或按其他维度拆分；`label:npu` 3383、merged 1600 都超限；
  - Search API 限流（约 30 req/min，认证用户）；分页需退避；
  - 730 天回填需提前估算请求数与耗时；
  - 仓库/过滤规则未定：当前只有 `npu` label、`run-ci-npu-extra` 等明显线索；不要拿 `NPU` 标题模糊匹配当最终口径。
- AMD PR tracker 数据文件可参考结构（`merged-trend.json`：`version/days/base/start/end/covered_from/upstream/amd_prs/amd_authors/recheck_date/generated_at`；另有各仓库 `*-prs.json`），但 NPU 字段与规则要重新定义（`02-data-contracts.md`）。
- 结论：NPU PRs 取数**可行**，复杂度低于 Nightly CI；主要风险是业务规则（跟踪仓库、纳入规则、sections）与 API 配额。

### 4.5 基础设施与工程现实

- 本机 `gh` token 可用于开发期核验；生产采集需专用只读 token（`Q-E5`），不能把个人 token 写进仓库。
- 日志 API 需认证；匿名不可用。GitHub 日志保留期约 90 天，过期不可补（这是「越早开始采集越好」的主要原因）。
- AMD 镜像站点是纯静态 + `fetch` shim + JSON，页面依赖 CDN（bootstrap/chart.js/flatpickr）。如果 NPU 看板面向内网/离线环境，应**本地化静态资源**（`Q-E1`/`Q-E8`）。
- 当前 Windows 工具链的 Python 是 DSH bundled Python；项目正式运行时需明确 Python/Node 版本与可复现环境（`Q-E1`）。

## 5. 业务确认事项（来自 `需业务确认事项.xlsx`）

| 页面 | 业务待确认项 | 影响的模块 | 本设计中的问题编号 |
|---|---|---|---|
| Nightly CI | 暂无（表中写「暂无」）；但 AI 分析边界需确认 | AI/失败分析范围、线路清单 | `Q-B1`、`Q-B2` |
| Day-0 | 模型名单；必覆盖 recipe cells（required cells）；对接流水线；checkpoint 是否展示及来源；recipe 缺失 A3/A5 镜像的信息来源 | Models / CI / Checkpoints / Recipe | `Q-B11`~`Q-B16`、`Q-B22`、`Q-B26`、`Q-B27` |
| NPU PRs | PR 工作板块/业务分类（提交规范）；跟踪哪些仓库 | Sections / Repos / 过滤 | `Q-B17`~`Q-B20` |
| Coverage | 哪些 NVIDIA 用例 NPU 肯定不跑（excluded）；NPU tier（core/extra/kernel）划分 | Excluded / Gap / Tiers / Headline | `Q-B4`~`Q-B8` |

另有 HANDOFF 明确的覆盖口径问题：headline registered/enabled 不一致、缺 detail by day、Test Tiers 重复、excluded 与 gap 区分、计数单位不能混用。

## 6. 可行性、MVP 范围与依赖

| 页面 | 数据可行性 | 规则阻塞 | 建议 MVP（本期） | 可延后 | 粗估（人日） |
|---|---|---|---|---|---|
| Coverage | 高（上游 parser 可直接复用） | 高（**匹配键 Q-B8** + excluded/tier/口径） | Overview 原始统计 + Backend Summary + Tests by Folder + Disabled Tests + Show details；Q-B8 匹配键明确且规则就绪后加 Excluded/Gap/Tiers | Trends/detail by day、Recently Added | 4–6（含规则/映射则更高） |
| Nightly CI | 中高（需日志解析） | 已确认（见 05-decisions；NV 结构待采样核验） | Health、Daily Run Overview、Pass Rate Trend、Test Results、Job Status Matrix、7d/14d + 独立镜像构建线 + NV 三条对照 | AI/失败分析（明确不做）；30d/Copy/导出后置 | 6–8 |
| NPU PRs | 高（Search API） | 中（仓库/过滤/sections） | 主仓 NPU PR：merged 趋势、open 列表、作者、时间窗 | 多仓、sections、upstream 细分 | 3–5 |
| Day-0 | 中（recipe 可解析、CI 映射难） | 高（名单/cells/workflows/checkpoint/image） | 模型名单 + recipe cells/images（缺显示未知）+ CI 状态（映射确认后）+ 基本 signals | checkpoints、deployment/PRs、完整 coverage 矩阵 | 5–8 |
| 平台/公共 | — | 中（架构/部署） | 采集框架、数据契约、静态站壳/导航/状态、测试与调度、AGENTS.md/文档 | 权限、AI 扩展点 | 3–5 |
| **合计（粗估）** | | | | | **21–32 人日** |

> 粗估仅供排期参考，前提是业务规则按期给到；若 Day-0 的模型/cells/镜像来源不能尽快确认，Day-0 需拆成「骨架 + 确认子集」或后置。

## 7. 关键风险与对策

| 编号 | 风险 | 影响 | 对策 |
|---|---|---|---|
| R1 | 业务规则未定（Coverage excluded/tier/口径、Day-0 资产、PR sections/repos、Nightly 线路） | 相关模块无法实现或做出来不合口径 | 设计为**配置驱动**；无规则时显示「待确认/未计算」，不猜测；集中提问（`03-open-questions.md`） |
| R2 | 上游仓库/workflow 持续变化（本次核验已发现计数变化、新 workflow、PR 临时触发 nightly） | 解析/统计失效或数字漂移 | 不硬编码数字/文件列表；动态发现 + 配置基线；按 event 过滤；测试用 fixture；上线后监控 warnings/degraded |
| R3 | GitHub API/日志配额与延迟（日志下载慢、Search 限流、1000 条上限） | 采集超时/数据缺失 | 增量采集、缓存、退避、分桶查询、限制回填范围、失败不清库；必要时拆分采集任务 |
| R4 | 日志只保留约 90 天 | 历史无法回补；「今天不采，明天就没了」 | 尽早启动采集；先落原始/解析数据；面板与计划明确保留策略 |
| R5 | Day-0 recipe 是 JSX（含函数/条件逻辑） | 解析复杂、易误读 | 设计专门的提取器（AST/受控求值 + 测试）；不确定字段显示未知；不执行不可信代码 |
| R6 | 时间与时区口径（UTC vs 北京、run 跨天） | 日报/「今日」错位 | 存储 UTC + 页面按确认口径聚合；JSON 显式带时区与日期口径；边界测试 |
| R7 | 静态站点数据/历史存储与代码仓库耦合 | 仓库膨胀/历史丢失 | 明确 `Q-E7` 方案（数据分支/缓存/外部存储）；不把大日志入库 |
| R8 | 范围蔓延（顺手做其他页/AI/额外指标） | 交付延期 | 宪法约束；变更走 spec + 用户确认 |
| R9 | 页面重复 AMD 的 headline 不一致问题 | 误导 | 单一 metric 定义写入数据契约；页面同时显示构成；文案写清口径 |
| R10 | 多机/POC 测试与 registry 不一致 | Coverage 数字偏差 | 单独处理空 suite/matrix 测试；把「registry 视角」与「workflow 实际执行」区分开并标注（本期可单列 unknown，不做映射，`Q-B7`） |
| R11 | Coverage「可比」匹配键若按文件路径，NPU 覆盖≈0、gap 失真（303 个 NPU 文件中仅 1 个与 CUDA 重叠） | Coverage 核心数字不可用 | 业务先定匹配键（`Q-B8`）；未定前不出 gap/%，只出原始 counts；契约随机调整 |
| R12 | Nightly 多 run/日、条件 job、跨天 run 导致 missed/running 误判 | 页面报虚假漏跑/状态错误 | 采用 run 槽位模型 + 条件 job `conditional` 不判 missing + 跨天 running 规则（`Q-B28`）；测试覆盖边界 |

## 8. 推荐实施顺序

> **2026-12-24 用户决定：先做 Nightly CI；Coverage / Day-0 / NPU PRs 等其他页面的业务问题确认后再做。** 因此原“Coverage 先行”的推荐调整为 Nightly CI 优先；平台/采集基础仍需先行。

1. **平台先行 + 采集先行**：确定架构与目录；实现 GitHub 客户端、配置/缓存、JSON 契约、静态站壳；尽早把 Nightly CI 日志采集跑起来（避免 90 天丢失）。
2. **Nightly CI（当前第一页）**：先按本页确认后的范围实现健康卡、日视图、趋势、Test Results、Job Status Matrix；日志解析/job 归一化/日程模型是本页核心难点。
3. **Coverage**（后置）：等匹配键/规则确认后再做；未确认前只出原始统计。
4. **NPU PRs**（后置）：规则确定后交付。
5. **Day-0**（后置）：等业务名单/资产/状态规则。

> 若用户希望先看到「一个完整页面」：建议 Coverage（数据结构已验证、页面模块完整）；若希望先补数据资产：先做 Nightly CI 采集。

## 9. 本次交付的设计文档

| 文档 | 内容 |
|---|---|
| [项目宪法](../sdd/constitution.md) | SDD 流程、门禁、数据红线、DoD |
| [架构设计](01-architecture.md) | 方案对比、推荐架构、目录、采集/前端/调度/测试/里程碑 |
| [数据契约](02-data-contracts.md) | 4 页 JSON schema、公共字段、频次与保留 |
| [需求规格](../specs/README.md) | 平台 + 4 页：FR、AC、边界、非目标 |
| [待确认事项](03-open-questions.md) | 所有需用户/业务确认的问题、选项、建议、影响 |
| [事实核验](data-verification.md) | 数据与源码核验证据（可复现） |
| [AGENTS.md 调研](agents-md-research.md) / [草案](AGENTS.md.proposed.md) | 实用 AGENTS.md 参考与草案 |
| [评审记录](04-review-log.md) | 事实核验 + builder check 发现及处理闭环 |

## 10. 下一步

1. 用户回答 `03-open-questions.md` 中的阻塞问题（至少 `Q-S1`、`Q-S2`、`Q-E1`~`Q-E5`、`Q-B1`、`Q-B2`、`Q-B4`~`Q-B8`、`Q-B11`~`Q-B13`、`Q-B17`、`Q-B18`、`Q-B24`、`Q-B27`、`Q-B28`）。
2. 根据答复更新本分析、架构、spec 与问题清单，冻结 spec v1.0。
3. 编写 `docs/plans/**/plan.md` 与 `tasks.md`，之后才进入实现（TDD）。
