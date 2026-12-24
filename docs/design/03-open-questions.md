# 待确认事项（Open Questions）

> 状态：v0.1（2026-12-23）
> 用法：按编号回答即可；每项给出建议默认值，若同意可回复「按建议」。
> 阻塞级别：`D` = 阻塞设计冻结；`I` = 阻塞该页实现；`N` = 不阻塞（可后补）。
> 本表是开放决策的唯一入口；回答后更新本表并同步 spec/design。
>
> **2026-12-24 更新**：Nightly CI 与工程基础决策已由用户逐项确认，见 [05-decisions.md](05-decisions.md)。下方 Q-B1/B2/B3/B24/B25/B28、Q-S3、Q-E1/E2/E4/E5/E6/E10/E13、Q-S5 等已确认；其余（尤其 Coverage Q-B8、Day-0、NPU PRs）仍未决，继续以本表为入口。已确认项保留作背景/选项记录，不再需要回答。
> **2026-12-24 后续修订**：用户新标准（根 `AGENTS.md`）要求 NPU 看板只展示 NPU 线路；NVIDIA 对照线已从 NPU 看板移除。Q-S3 与 Q-B1 中关于 NVIDIA 对照线的建议不再有效，保留作修订前背景。

> **2026-12-24 补充确认**：`补充确认事项` sheet 的 NQ-01~NQ-21 已由用户回答，结论见 [05-decisions.md §7](05-decisions.md#7-2026-12-24-补充确认补充确认事项-nq-01nq-21)。要点：required cells 直接用 cookbook recipe；Coverage 匹配键选文件路径、headline 只展示 enabled、特殊项按建议、Trends/Recently Added 回填 30/90 天并做；NPU PRs 用 label `npu`、回填 1 年、Upstream 用背景线；Day-0 先做空态/骨架、不做 Model Inventory；AI/报告区暂不做。仍待业务：Day-0 模型名单/流水线清单/checkpoint 清单、NPU PRs 仓库范围、PR sections、NPU-Excluded、NPU tier 映射。


## 0. 快速答复模板

```text
Q-S1: 确认（四页 = Coverage / Nightly CI / Day-0 / NPU PRs）
Q-S0: 主要使用者是…，最想回答…，成功标准是…
Q-E1: 选 A1（或 B / A2）
Q-E2: 代码放当前目录 / 新仓库…；先不建 git / 创建…
Q-E3: 内部静态 / 公网 Pages / 本机 …
Q-E4: GitHub Actions / 本机定时 …
Q-B1: 线路…；dispatch…；PR 触发…
Q-B2: AI 全部延期（具体范围确认）
…
```

## 1. 产品与范围（Q-S）

### Q-S0 目标用户、使用场景与成功标准（N，但强烈建议回答）

- **问题**：谁会用这 4 个页面？他们每天/每周最想回答的 3 个问题是什么？上线后怎样算成功？
- **为什么问**：决定信息优先级、默认窗口、是否需要告警/导出；也决定 Day-0 的模型范围与 PR 页的统计视角。
- **建议默认（如不特别指定）**：面向昇腾 SGLang CI 维护者、模型/推理工程师；核心问题为「NPU CI 今天/最近是否健康」「NPU 测试覆盖到哪、缺什么」「新模型在 NPU 上准备好没有」「NPU 相关 PR 活跃度」；成功标准为团队日常使用并据此排缺口/处理失败。
- **选项**：开放回答。

### Q-S1 确认本期四个页面（D）

- **问题**：本期四页是否就是 `需业务确认事项.xlsx` 中出现的 4 页：**Nightly CI、Day-0、NPU PRs（原 AMD PRs）、Coverage**？Summary/其余页面不在本期？
- **建议**：确认，四页即上述 4 页；Summary 等不纳入本期。
- **影响**：全部设计范围。

### Q-S2 每页功能范围：MVP 还是全模块（D/I）

- **问题**：本文 `00-project-analysis.md` §6 给出的 MVP 是否接受？还是希望「除 AI 外全模块」？
- **建议 MVP**：
  - Coverage：Overview（原始统计）+ Backend Summary + Tests by Folder + Disabled Tests + Show details；规则到位后加 Excluded/Gap/Tiers；Trends/Recently Added 视 Q-B9/Q-B10。
  - Nightly CI：Health + Daily Run Overview + Pass Rate Trend + Test Results + Job Status Matrix + 7d/14d；NV 对照线按 Q-S3；**不做 AI/失败分析**。
  - NPU PRs：主仓 + merged 趋势 + open + 作者 + 时间窗；repos/sections/upstream 按 Q-B17~Q-B20。
  - Day-0：确认模型名单 + recipe/cells/images + CI（映射确认后）+ 基础 signals；checkpoint/deployment/PR 视 Q-B14/Q-B16。
- **选项**：A) 接受 MVP（推荐）；B) 每页全模块（除 AI）；C) 其他（请逐页说明）。
- **影响**：工期、验收范围。

### Q-S3 NVIDIA 对照线保留在哪些页面（D）— 已决议：移除（2026-12-24 后续修订）

> **决议**：NPU 看板只展示 NPU 线路，Nightly CI 已移除 NVIDIA 对照线；下方问题/建议为修订前记录。

- **问题**：Coverage（CUDA vs NPU）、Nightly CI（NV PR / NV Nightly / NV Weekly）之外，Day-0、NPU PRs 是否也要 NVIDIA 对比？
- **建议**：Coverage + Nightly CI 保留 NVIDIA 对照；Day-0 只展示 NPU 就绪（不强制 NV 侧）；NPU PRs 的「upstream」指未过滤的上游 PR 背景，不是 NVIDIA 对比（可选）。
- **影响**：Nightly 采集工作量（NV 日志）、页面模块。

### Q-S4 页面命名、导航与 AMD 参考（N）

- **问题**：`AMD PRs` 页面是否改名 `NPU PRs`？`AMD-Excluded` 是否改 `NPU-Excluded`？导航是否保留 AMD 看板外链作参考？
- **建议**：统一改名（NPU PRs / NPU-Excluded / NPU Gap）；导航只列本期 4 页 + 可选 AMD 参考外链。
- **影响**：文案/路由；不影响数据结构。

### Q-S5 全站公共功能范围（N）

- **问题**：以下全站功能本期要哪些：静态快照提示、Updated X ago、时区切换（Local/Beijing/UTC）、Copy as image/CSV、GitHub Status、localStorage 缓存、404 页？
- **建议**：必做——静态快照提示、Updated X ago、时区切换（若 Q-E6 选可切换）、空/错误/降级状态、404；暂不做——Copy as image、GitHub Status、localStorage（浏览器缓存收益小，静态 JSON 已带 `generated_at`）。
- **影响**：前端工作量。

## 2. 业务规则（Q-B）

### Q-B1 Nightly CI 线路、事件与 run 处理（D/I）

- **问题**：Nightly CI 页面对接哪些 workflow/线路？`workflow_dispatch`/PR 临时触发的 run 怎么处理？
- **建议**：
  - 线路：`npu_nightly`（`nightly-test-npu.yml`）、`npu_nightly_pr`（`nightly-pr-test-npu.yml`）；NVIDIA 对照线 `nv_pr`（`pr-test.yml`）、`nv_nightly`（`nightly-test-nvidia.yml`）、`nv_weekly`（`weekly-test-nvidia.yml`）。
  - 默认排除：`full-test-npu`（手动全量）、`coverage-collection-npu`（代码覆盖率基线）、`release-docker-npu-nightly`、`pr-test-npu` 作为独立线路（除非业务要求把 PR 门禁也作为一条线）。
  - 事件：`schedule` 计入健康和趋势；`workflow_dispatch` 单独标 `manual`，默认不计入通过率/streak（可开关）；`pull_request` 触发的夜间 workflow run 一律排除出健康度（可保留为 `ad_hoc_pr` 审计，不在页面主导航展示）。
- **选项**：按建议 / 其他线路组合（请列出）。
- **影响**：采集配置、页面卡片数量、日志量。**这是 Nightly 页的主要业务决策。**
- **待补核验**：NVIDIA workflow 的 job 名与日志格式尚未实证（只验证了 workflow 存在与 cron）；如 Q-S3 纳入 NV 线，plan 前置「采 NV 样 run 核验 job/日志结构」，否则 NV 适配工期只能估算。

### Q-B2 「Nightly CI 的 AI 分析」范围确认（D）

- **问题**：您说 AI 分析先不做、后续调研清楚再加。请确认本期排除的范围是否包括：
  1. CI Monitor Daily Report / 失败根因聚类 / cause-fix PR；
  2. CI Failures by PR Author；
  3. Suspect PR comments；
  4. `pr-test-npu` 的 `Analyze failure report`（现有 `failure_report.md`，非 AI 但属失败分析）；
  5. PR Test 的 AI Analysis/Fix、AMD PRs 的 AI Review。
- **建议**：以上**全部本期不做**，也不采集其报告数据；只做原始 job/test 失败展示与 job 链接。后续扩展点仅预留 UI/数据字段位置（见 Q-E12）。
- **影响**：Nightly 页是否包含失败分析区、是否接 failure monitor。若您只指其中某几项，请指出其余是否需要。

### Q-B3 Nightly 窗口、历史回填与测试级解析深度（I）

- **问题**：需要 7d/14d 之外加 30d 吗？首次回填多少天？测试级（TIMINGS 文件级）结果是否对所有 job 解析？
- **现状/成本**：日志 API 较慢（本地实测单 job 日志约 3.9MB、整 run zip 约 3.5MB/约 5 分钟；GitHub 网络环境下可能不同）；14 天 × 多线路日志量较大，需要缓存与限流。
- **建议**：窗口 7d/14d（先不加 30d）；首次回填 14 天；job 级结果全覆盖，文件级（TIMINGS）优先覆盖最近 7 天及所有失败 job；缓存解析结果，原始日志按体积/时长清理。
- **选项**：A) 按建议；B) 只回填 7 天；C) 全量 14 天文件级；D) 其他。
- **影响**：采集耗时、数据完整度、页面「Test Results」粒度。

### Q-B4 Coverage：NPU-Excluded 规则与候选工具（D/I）

- **问题**：哪些 NVIDIA 测试 NPU 肯定不跑（不参与 gap 对比）？规则由谁定、何时给？是否本期交付「候选 excluded 规则生成工具/清单」？
- **建议**：
  - 规则由 CI 维护者/业务确认；在规则确认前：页面 `rules.excluded.status = pending`、`npu_excluded = null`、`npu_gap = null`，显示「规则待业务确认，暂不计算」；不做「推断版」正式数字。
  - 候选工具：**可选、非页面**。输入用本地 AMD mirror `api/coverage/overview.json` 的 702 条 `amd_excluded`（或线上 AMD 页）；输出候选清单供 CI 维护者复核，不把推断规则当正式口径；若不需要则只做规则引擎 + 空规则。
- **选项**：A) 严格待确认 + 本期交付候选清单工具（推荐，若需推动业务给规则）；B) 严格待确认，不做候选工具（只做规则引擎，等业务直接给）；C) 允许页面临时显示「推断版·待确认」数字；D) 其他。
- **影响**：Coverage 的 gap/excluded 是否能出数；候选工具约 +0.5–1 人日；不要依赖本地 AMD mirror 作为生产输入。

### Q-B5 Coverage：NPU 与 CUDA 的 tier 映射（I）

- **问题**：
  1. NPU 的 suite/测试如何映射到 core/extra/kernel？请给映射表（或确认由谁给）。
  2. CUDA/NVIDIA 侧是否直接沿用既有命名分层：`base-*`/`stage-*` → core、`extra-*` → extra、JIT/`sgl-kernel` → kernel（调研称 NVIDIA 也遵守该命名）？是否仍需业务另给 CUDA 映射？
- **现状**：AMD 用上述规则；NPU suite 命名是 `extra-a-test-npu`、`extra-b-*`、`extra-c-*`、`nightly-*`、`full-*`、空 suite，不能直接套用。
- **建议**：配置 `coverage_tiers.yml` 分 `npu_rules` / `cuda_rules` 两段；CUDA 侧若确认按命名分层，在配置中固化并标来源；NPU 规则未给时 `tiers.status = pending`、`tiers=null`，不自行分类。tier 规则可与 excluded/headline **分批确认**（各自独立 status）。
- **影响**：Test Tiers 模块（CUDA vs NPU）、按层 gap 统计。

### Q-B6 Coverage：headline 公式、口径与计数单位（D/I）

- **背景**：HANDOFF 指出 AMD 页面 headline 与 footnote 不一致（registered 97.5% vs enabled 92.4%）；当前 NPU 362 注册条数 / 306 唯一文件（285 个有 enabled 注册），单位不同；且 Q-B8 的「可比集合」匹配键未定。
- **问题**：
  1. 主指标用 **enabled** 还是 **registered**？
  2. 公式具体是哪种：
     - A) `NPU 可比 enabled / CUDA 可比 enabled`（分子只含可比集合内 NPU；NPU 专属另列；推荐，但依赖 Q-B8 映射）；
     - B) `NPU 全部 enabled / CUDA enabled`（NPU 专属也进分子，可能 >100% / 误导；不推荐）；
     - C) 在 Q-B8 未定前**不出百分比**，只显示原始 counts + 口径说明（推荐作为当前阶段行为）。
  3. 计数单位：唯一文件数 / 登记条数 / 映射单元（若 Q-B8 采用 model×scenario 映射）；
  4. 是否同时展示 registered 与 enabled？
- **建议**：在 Q-B8 未定前采用 **C（不出 %）**；Q-B8 确定后采用 A（enabled 为主口径）+ 同时展示 registered/enabled 与单位；若 Q-B8 选映射表，则单位为「映射单元」而非文件/登记。公式必须写进 `summary.coverage_pct_*` 定义，页面与 JSON 一致。
- **影响**：Coverage 四张卡、tiers/gap 的百分比、页面文案、契约字段定义。

### Q-B7 Coverage：统计范围中的特殊项（D/I）

- **问题**：以下是否计入 NPU registered/enabled/可比集合？
  1. **`multimodal_gen` 的 NPU 测试**（当前 4 条；上游 parser 默认计入 suite/folder 明细；HANDOFF 的 358/337/21 是旧快照且来源混用——旧 backend 358 已含 mm-gen、旧 breakdown 354 未含；**不能**把 358 当“不含 mm-gen”口径）；
  2. **`full-*` suites**（90 条，88 enabled；属于 `full-test-npu.yml`，仅手动 workflow_dispatch，不是 nightly）；
  3. **空 suite 的多机测试**（22 条：18 disabled、4 enabled；实际上由 `nightly-test-npu.yml` matrix 直接执行）；
  4. 空 suite 中已 disabled 但实际被 workflow 执行的用例（如 accuracy/perf 测试文件标 `disabled="accuracy testcase"` 但多机 workflow 会跑）。
- **建议**：
  - `multimodal_gen`：建议**计入**并单列 `mm-gen-npu`，页面注明；是否与 LLM 测试同一口径由业务定。
  - `full-*`：计入 registered/enabled，但在页面上标为 `full (manual)`，并提供「排除 full」的口径开关/说明；是否计入可比/gap 由 Q-B8 定。
  - 空 suite 多机：22 条中 17 个文件被 nightly matrix 引用、18 条 disabled 中 14 条仍实际执行；不能直接按 disabled 算覆盖；建议单独列出/说明，待「workflow 实际执行 ↔ 注册」映射确认后再决定是否计入 headline 分母。
- **补充问题**：是否本期解析 `nightly-test-npu.yml` / `nightly-test-npu-e2e-multi-node.yml` 的 matrix `test_case`（可借 `scripts/npu_suites.py`）建立「测试文件 ↔ job/实际执行」映射？
  - 选项：A) 本期不做，仅把空 suite/多机用例单列并标 `unknown`、不纳入 headline/gap（推荐，省 0.5–1+ 人日）；B) 本期做映射，用于覆盖/缺口；C) 不做映射但把这些用例按「实际执行」人工配置进覆盖。
- **选项**：按建议 / 逐项指定；并回答补充问题。
- **影响**：Coverage 所有数字与 gap 计算；采集器是否新增 workflow YAML 解析（+0.5–1+ 人日）；必须先定。

### Q-B8 Coverage：Gap 的「可比集合」与匹配键（D/I，关键）

- **关键发现（builder check）**：本地 main 克隆中，含 `register_npu_ci` 的文件约 303 个，其中**只有 1 个同时含 `register_cuda_ci`**（约 302 个 NPU 独有文件；180 个在 `test/registered/npu/`，多为 `test_npu_*`，与 CUDA 侧无同名文件）。**若按文件路径匹配，NPU 覆盖分子≈1 个文件、gap≈全部 CUDA 文件，页面会严重失真。** 因此 Q-B8 的匹配键必须先定义。
- **问题**：
  1. 「NPU 可比 NVIDIA 测试」如何定义/匹配？选项：
     - A) 按文件路径（仅共享文件算覆盖；对 NPU 独有测试无效，单独使用不可行）；
     - B) 按测试函数/用例名跨文件匹配（需分析重名/命名规律，可能仍覆盖不足）；
     - C) 按**模型 × 场景/能力映射表**（业务维护 NPU 测试 ↔ NVIDIA 测试/场景；最贴合 NPU 独立测试集，但需持续维护）；
     - D) 只做**集合计数**（按目录/类型/模型族分层统计，不做逐文件 gap；或 gap 只作参考清单）；
     - E) 其他（业务给定义）。
  2. NPU 专属测试（CUDA 没有对应项）如何展示：作为 NPU 额外覆盖（不进分子/分母）、单独列表、还是忽略？
  3. 可比集合的基线是 CUDA enabled/registered、是否扣 excluded；计数单位（文件/登记/映射单元）？
  4. `full-*` 覆盖的、空 suite matrix 执行的用例是否算已覆盖（与 Q-B7 联动）？
  5. 若需要映射表，由谁维护/频率？
- **建议**：**不要仅按文件路径**；请业务先选 C/D（或确认一组映射规则）。在定义前：Coverage 页面不出 gap/%（`rules.gap.status = pending`），只展示原始 counts、backend/folder/tier/disabled；NPU 专属测试单列，不混入可比分子。
- **影响**：Coverage 的 summary/headline、npu_gap 记录 schema（可能从「文件」变成「映射单元」）、tiers gap、采集算法与测试；**这是 Coverage 页能否出数的最大前置项**。

### Q-B9 Coverage：Trends / detail by day 是否本期做（N）

- **问题**：是否需要 Coverage Trends（Last 30 Days）与 `Coverage detail by day`？
- **选项（请单选）**：
  - A) 本期不做（不保存快照，后续再加）；
  - B) 采集侧每日保存快照，**本期不上趋势 UI**（低成本、为后续积累）；
  - C) 采集 + 本期上趋势/detail by day（从今天起，初期曲线很短）；
  - D) 采集 + 用 git 历史回填最近 30/90 天注册数据 + 本期上趋势（成本最高）。
- **建议**：**B**（保存快照、页面延后）；若希望首版就看到趋势，选 C（从今天起）或 D（回填）；不要只存不定义保留策略。
- **影响**：Coverage 页面模块、采集器历史模块/存储、工期（约 0.5–1.5 人日）。

### Q-B10 Coverage：Recently Added Tests 是否本期做（N）

- **问题**：是否需要「上游最近新增/修改的测试及 gap 影响」？
- **建议**：Phase 2；本期可暂不做（依赖 git 历史 + PR 关联 + registered 判断）。需要的话请确认时间窗口（7/30 天）与展示字段。
- **影响**：Coverage 页面模块、采集器。

### Q-B11 Day-0：模型名单（D/I）

- **问题**：纳入 Day-0 的模型名单（模型名称/家族/变体/别名/是否 InferenceX 等）。页面要展示哪些模型？
- **候选线索**（仅供讨论，不等于名单）：recipe 中声明支持 A3/A5 的 19 个 recipe；`test/registered/npu` 下的模型测试目录；AMD 的 9 个模型家族（DeepSeek/Kimi/GLM/Qwen/MiniMax/Meta/Amazon）。
- **建议**：由业务提供明确名单（建议先 8–12 个主流模型）；名单未定前 Day-0 页面 `available=false`，仅显示空状态与所需输入说明。
- **影响**：Day-0 全部模块。

### Q-B12 Day-0：required cells（D/I）

- **问题**：每个模型有哪些必须覆盖的 recipe cells？**以什么为键**（`hw + variant + quant + nodes/strategy` 四元组？还是 hw×quant 两维？）？cells 如何与 CI job/test 对应（映射粒度：job / test file / 测试函数）？
- **建议**：业务给结构化 required cells，并明确键维度与 CI 映射；建议用 `hw + variant + quant + nodes/strategy`（若业务只用 hw+quant 则简化为两维）；未给前页面显示「required cells 待确认」，不自行认定；契约 `cells`/`required_cells`/`coverage_matrix` 按确认后的维度扩展。
- **影响**：配置 schema、CI coverage 矩阵/状态/缺口计算、契约与验收；按四元组实现会增加 UI/测试工作量。

### Q-B13 Day-0：对接流水线与模型→CI 映射（D/I）

- **问题**：Day-0 的 CI pass rate/coverage 对接哪些流水线（`nightly-test-npu`、`nightly-pr-test-npu`、`pr-test-npu`、`full-test-npu`、multi-node 部分）？模型与 suite/job/test 的映射由谁给？
- **现状**：`list_stage_models.py --backend npu` 只产出 5 个 model id、32 个 suite 几乎都为空；`ci-model-inventory.yml` 只跑 CUDA；不能直接支撑 Day-0。
- **建议**：先接入 `nightly-test-npu` + `nightly-pr-test-npu` 的模型相关 job/test；映射用配置（模型 → suite/job/test 路径模式）+ 候选自动推导供复核；无映射的模型状态 `pending/unknown`。
- **影响**：Day-0 CI 模块与工作量。

### Q-B14 Day-0：checkpoint 是否展示及来源（I）

- **问题**：checkpoint 是否展示？官方权重下载链接/来源是什么（Hugging Face / ModelScope / 内部仓库）？如何判定「就绪」？
- **建议**：展示由业务提供的 checkpoint 清单与链接；不在清单内显示「待确认/未接入」；不用 recipe 中的本地路径当已发布权重。
- **影响**：Day-0 checkpoint 模块。

### Q-B15 Day-0：recipe 镜像缺失时的来源（I）

- **问题**：DeepSeek V4.1 等 recipe 的 A3/A5 cell 没有 `dockerImages`；页面怎么展示 recipe 对应镜像？来源选项：
  1. 业务/模型团队补全 recipe 配置中的 A3/A5 镜像；
  2. 从其他说明文档/清单获取；
  3. 先显示「recipe 未声明」，同时展示 CI 实际使用的默认镜像（标注来源为 CI default，不是 recipe image）；
  4. 其他。
- **建议**：优先 1/2 由业务提供；在此之前采用 3 的降级展示（缺失可见，不把 CI 默认镜像冒充 recipe 镜像）。
- **影响**：Day-0 Recipe 模块、数据契约 `image.source`。

### Q-B16 Day-0：模块范围（I）

- **问题**：本期 Day-0 必须包含哪些：Models 名单/状态、CI pass rate、CI coverage、checkpoints、recipe/cookbook、deployment/PRs、signals？
- **建议**：本期做 Models + recipe/cells/images + CI（映射就绪时）+ 基础 signals；checkpoints/deployment/PRs 待 Q-B14/Q-B13 确认后再做；未确认模块显示「本期未接入」。
- **影响**：Day-0 工期与范围。

### Q-B17 NPU PRs：跟踪哪些仓库（D/I）

- **问题**：只跟踪 `sgl-project/sglang`，还是也包括 `sgl-kernel-npu`、其他 NPU 仓库？（不含 `Ascend/sglang` fork）
- **建议**：本期主仓 `sgl-project/sglang`；其他仓库待业务列出并确认后再接（因为过滤规则/分类规则可能不同）。
- **影响**：数据源、页面 repo 筛选、PR 页工作量。

### Q-B18 NPU PRs：纳入/过滤规则（D/I）

- **问题**：哪些 PR 算 NPU 相关？可用条件：label `npu`、标题含 `[NPU]`/`NPU`/`Ascend`、作者名单、文件路径（测试/代码）？多条件关系（OR/AND）？另请确认：draft PR、closed 未合并 PR、bot/自动化 PR 是否纳入 open/merged 统计？
- **现状**：`label:npu` 约 3383（merged 1600、open 603）；标题含 NPU 2177、Ascend 642；`run-ci-npu-extra` 208（PR 自动跑 NPU 的触发条件之一，与 `label:npu` 不同；无 `ascend` label）（2026-12-23，数字会波动）。
- **建议**：主规则 label `npu`；辅以标题 `[NPU]`/`Ascend` 与业务提供的作者名单（OR），并把命中条件写入每条 PR 的 `criteria` 以便审计；不要只用宽松的 `NPU in:title`（会混入非 NPU 变更）。
- **影响**：PR 统计口径、页面数字；需要业务确认。

### Q-B19 NPU PRs：sections/业务分类（I）

- **问题**：PR 按哪些工作板块分类（如 Kernel、Models/Day-0、Performance、CI/CD、Quantization、RL 等）？PR 提交规范/标签规范是什么？一个 PR 可否属于多个 section？规则由谁维护？
- **建议**：配置化有序规则（labels/title regex/author → section，first-match 或允许多选由业务定）；未确认前只展示「未分类」或隐藏 section 模块，不照搬 AMD `PR_SECTIONS`。
- **影响**：By Section 模块、页面分类图。

### Q-B20 NPU PRs：口径、回填与「Upstream PRs」模块定义（N/I）

- **问题**：
  1. 历史回填多少天（1y/2y/730 天）？时间窗按 merged_at 还是 closed_at？open 是快照还是时间序列？
  2. **「Upstream PRs」模块到底指什么**？主列表已经是上游 `sgl-project/sglang` 的 NPU PR。选项：
     - A) 上游全量 PR 的**每日 merged 背景线**（未过滤，用于对比 NPU 占比；即 Q-B20 的 `upstream`）；
     - B) 另一个筛选口径（如 NPU 作者提交的全部 PR）；
     - C) 不做，页面去掉 Upstream PRs 模块（主列表即上游 NPU PR）。
- **建议**：回填 2 年（配额不足先 1 年，分批）；窗口按 `merged_at` 的 `Q-E6` 日期；open 为当前快照；Upstream PRs 建议选 A 作为可选背景线（获取成本高，可后补），若不做则选 C；**不重复做一个与主列表相同的模块**。
- **未覆盖日期表示**（engineering，将按契约实现）：`by_day` 只覆盖 `covered_from..end`，未覆盖日期不填 0；窗口跨覆盖范围时只对已覆盖日期计算，并显示覆盖不足。
- **影响**：采集时间/配额、页面趋势线/模块、契约字段。

### Q-B21 规则维护责任（N，但影响长期）

- **问题**：Coverage excluded/tier、Day-0 模型/cells、PR sections/过滤、Nightly 线路 这些配置由谁维护、怎么更新（提 PR 到配置文件？页面/表单？）
- **建议**：由 CI 维护者/业务 owner 提 PR 修改 `config/*.yml`；每次修改记录 `version/source`；需指定至少一位 owner。
- **影响**：运维流程、配置设计。

### Q-B22 Day-0：Model Inventory / 权重缓存事实确认（I）

- **问题**：`HANDOFF.md` 记录「NPU runner 已有权重缓存，Model Inventory 不是 Day-0 卡点」，但本轮核验无法从仓库证明：`list_stage_models.py --backend npu` 只得 32 suites / 5 models（含 `FP16/BF16` 误识别）/ 0 runner labels / 32 unmapped / 331 个未解析文件；`ci-model-inventory.yml` 仍只跑 `--backend cuda`。请确认：缓存现状与维护方？是否还需要 NPU Model Inventory？Model Inventory 是否仍不算 Day-0 卡点？
- **建议**：请缓存/CI 维护方确认；在确认前，Day-0 页面**不展示**「权重缓存已就绪」之类的结论；Model Inventory 暂不阻塞 Day-0 页面，但不把它当已验证事实。
- **影响**：Day-0 是否要新增 Model Inventory 模块/是否阻塞上线。

### Q-B23 Coverage：total 与 breakdown 的权威来源（I）

- **问题**：旧 mirror 中 `backend_summary.NPU=358` 而 `tests_by_suite/folder_summary` 合计 354（差 4 条 mm-gen）；同一份 JSON 的 total 与明细可能不同源。Coverage 的总登记/已启用以哪个为准？是否要求 `total == breakdown` 一致性校验、不一致时不发布并告警？
- **建议**：**以明细（测试登记记录）重算为准**，`backend_summary` 只作交叉校验；采集时若 total 与 breakdown 不一致 → 标 `degraded`、页面提示，不发布错误快照；在契约/测试中强制一致性。
- **影响**：Coverage 数字可信度、契约校验、测试用例。

### Q-B24 Nightly：event 过滤与「latest」定义（I）

- **问题**：`nightly-test-npu` 最近 14 天有 28 条 `pull_request` 试跑 vs 12 条 `schedule`（且 PR 分支可新增触发器）；`nightly-pr-test-npu` 最新 scheduled 是 success、最新任意 event 是 workflow_dispatch failure。请确认：页面健康度/趋势是否只用 `event=schedule`？PR 试跑是丢弃、另列还是标注？「latest」是否明确为最新 scheduled 有效 run？是否需要把 `nightly-pr-test-npu`（重跑 PR 套件）与 `nightly-test-npu`（nightly-* 套件）作为两条线路并列？
- **建议**：健康度/趋势只用 `schedule`；PR 试跑默认排除（可保留 `ad_hoc_pr` 审计，不进主视图）；`workflow_dispatch` 标 manual，默认不计入通过率；`latest` = 该线路最新 scheduled 有效 run；两条 NPU 线路分开显示（不混测试集）。
- **影响**：Nightly 数据口径、卡片/趋势/矩阵数字；这是当前最容易算错的点之一。

### Q-B25 Nightly：本期失败展示深度（I）

- **问题**：当前 `nightly-test-npu` 最近 12 次 scheduled **全部 failure**（失败集中在 perf/acc/多节点/check-all-jobs）。本期不做失败分析/AI，Nightly 页展示到哪一层可接受：状态徽章、失败 job 名、日志链接、TIMINGS 文件级失败（passed=false）、exit code/简要原因？是否还需要人工填写的失败备注/分类（不在本期自动分析）？
- **建议**：展示失败状态 + 失败 job 名/链接 + 文件级失败（来自 TIMINGS）+ 日志链接；不生成根因/分类/建议；`exit code 137` 等只作事实展示，不推断原因。人工备注暂不做。
- **影响**：Test Results/Job Status Matrix 的字段与工作量；避免被误解为「分析能力」。

### Q-B26 Day-0：a5/recipe 镜像缺口是否影响就绪判定（I）

- **问题**：19 个声明 a3/a5 的 recipe 中仅 11 个有 a3 镜像、**2/7 个有 a5 镜像**（DeepSeek-V4、Kimi-K3）；`deepseek-v4_1.jsx` 有 4 个 verified a3/a5 cell 但无 a3/a5 image，且 a3/a5 下 `runModes` 为 python-only（不走 docker）。页面应把「缺 recipe image」显示为什么状态？是否影响 Day-0 就绪/CI 判定？是否必须补全？
- **建议**：无 image 时显示「recipe 未声明镜像」+ 若可确认 runModes=python 则标注「python 模式」；不自动判为不通过，也不自动判为就绪；是否作为 required/阻断由业务定（可与 `Q-B15` 一并答）。
- **影响**：Day-0 Recipe image/就绪状态、signals 规则。

### Q-B27 Day-0：模型状态判定规则（I）

- **问题**：`ModelRecord.status` 的枚举（passing/failing/no_result/shared_only/not_scheduled/untested/in_progress/none/unknown/pending）如何判定？各字段语义、统计窗口（最新 run？14 天？）、纳入哪些 workflow（pr/nightly/nightly-pr/full/manual？）、`shared_only` 指「仅共享/通用测试覆盖、无专属模型 job」吗？
- **建议（v1 默认，待确认）**：
  - `passing`：窗口内（建议 14 天）至少一个适用模型 job 且全部通过；
  - `failing`：窗口内至少一个适用模型 job 失败；
  - `in_progress`：有适用 run 正在跑；
  - `no_result`：有 job 但无结果/全跳过/日志缺失；
  - `shared_only`：只有共享/通用测试覆盖，无模型专属 job；
  - `not_scheduled`：没有适用的排期 job；`untested`：名单内但无 CI 映射；`none`：无任何 CI 数据；`unknown`/`pending`：无法判断/配置未定；
  - 手动 `full-test` 默认不计入状态（或单独标注）；窗口/纳入 workflow 由 Q-B13 决定。
- **影响**：Day-0 状态/汇总/signals/筛选/验收；规则不定则 Day-0 只能空骨架。

### Q-B28 Nightly：期望日程与多 run/条件 job 模型（I）

- **问题**：现有契约只按 workflow 级 cron + 按天聚合，但实际存在：
  1. `nightly-pr-test-npu`/`nv_pr` 每天 2 次 run；同日多条 run 时，日通过率/状态、Job Status Matrix 单元格、streak 如何聚合（任一 fail 算 fail？取最新？逐 run 计）？`missed` 按 cron 槽位还是按天？宽限多久（如 2h）？
  2. `nightly-test-npu` 有 job 级条件：多机 accuracy 按北京日期奇偶（odd/even-day）、数据集按星期轮换（gsm8k 周一至周六 / gpqa 周日）、`job_filter` 手动筛选。按 workflow 级 schedule 会把不该跑的 job 判成 missing。
  3. 跨天 run（昨天开始、今天仍在跑）今天是否算 `running`？
- **建议（v1，待确认）**：
  - 以 **run 槽位** 为期望单位（每条线路配置 cron 槽位 + 时区 + 宽限，如 2h）；`missed` 按槽位判定；Daily Run Overview 按天汇总 runs；日状态 = 任一有效 run 失败则 fail，全部成功则 pass，无有效 run 则 skip/missed；`LineSummary` 通过率按 run 计；`latest` = 最新 schedule 有效 run。
  - Job Status Matrix：只对**配置/实际观察到的 job** 判定；日期性条件 job（奇偶日/星期数据集/job_filter）不按 missing 处理，只显示实际结果/skipped（条件规则如业务需要可配表，本期不自动解析 workflow 条件）。
  - 跨天 running：健康卡显示 running（含昨天开始今日未完的 run），日报归开始日期并标注；今日视图可见 ongoing。
  - 若你希望更精确（逐 job 期望），选 B；若接受简化，选 A（推荐 v1）。
- **影响**：`config/nightly_ci.yml`、`runs.py`/`aggregate.py`、DailyEntry/矩阵/LineSummary、FR-NC-03/04/06/07/08、测试（时区/槽位/宽限/多 run/奇偶日）；不建模会产生大量误报。

## 3. 工程与交付（Q-E）

### Q-E1 技术架构与前端形态（D）

- **问题**：选哪种架构？
  - A1：Python 采集器 + 静态 JSON + 多页静态 HTML/原生 JS + Chart.js（推荐，零后端、最接近 AMD）
  - A2：Python 采集器 + 静态 JSON + Vue 3/Vite SPA（静态构建；组件化）
  - B：动态服务（Go + SQLite + Vue，或 Python 后端）
- **建议**：A1（4 页交互以表格/图表/筛选为主；后续若变复杂再迁 A2/B）。若团队更看重前端组件化/后续 AI 交互，可选 A2/B。
- **影响**：目录结构、依赖、构建/部署、工期。

### Q-E2 代码位置与仓库（D）

- **问题**：新项目代码放当前工作区（`ascend-sglang-ci-dashboard`）还是新目录/新仓库？是否初始化 git 并建远程？
- **建议**：当前工作区作为项目根，初始化 git；保留现有调研文件；目录按架构设计；远程仓库信息由您提供。
- **影响**：仓库结构、协作/CI 接入。

### Q-E3 部署与访问范围（D）

- **问题**：看板部署在哪里：公网 GitHub Pages / 内网静态站点 / 本机（仅自己）/ 其他？是否需要访问控制？
- **建议**：先按静态站点设计（任何静态托管都适配）；具体托管待定；若内网，确认静态资源与数据可发布到内网、无需外网 CDN。
- **影响**：发布流程、资源本地化、是否可公开数据。

### Q-E4 采集运行方式与刷新 SLA（D）

- **问题**：采集器在哪运行：GitHub Actions 定时 / 本机计划任务 / 服务器 cron？可接受的更新延迟（如 Nightly 1 小时内、PR 6 小时、Coverage 1 天）？
- **建议**：GitHub Actions（如仓库可公开/可配 secret）或服务器 cron；Nightly 每小时增量、Coverage 每天、PR 每 6 小时、Day-0 每天；失败保留旧快照。
- **影响**：token 方案、缓存持久化、部署。

### Q-E5 GitHub Token（D）

- **问题**：生产采集用哪个 token（专用只读 PAT / GitHub App / 本机 gh）？谁提供？权限范围？
- **建议**：专用只读 PAT（public repo 读取 Actions/PR/Contents）或 GitHub App；不在仓库中存 token；当前 `gh` 账号仅开发核验用。
- **影响**：采集能否在 CI/服务器运行、限流额度。

### Q-E6 时间与日期口径（D/I）

- **问题**：
  1. 存储统一 UTC（建议）；按天聚合与页面默认显示按 **Asia/Shanghai** 还是 **UTC**？（Nightly 在北京时间 00:00 开始，按北京时间归日更直观；AMD 按 UTC 日）
  2. 是否需要 Local / Beijing / UTC 时区切换？
  3. `YTD`/窗口边界按哪个时区？
- **建议**：存储 UTC；**按 Asia/Shanghai 归日并默认显示**；提供时区切换（Local/Beijing/UTC）可选；所有口径在页面说明。若希望严格对齐 AMD，可选 UTC 归日。
- **影响**：日报/「今天」状态、趋势、PR 窗口、跨天 run 归档。

### Q-E7 历史/快照持久化（D）

- **问题**：Nightly 14 天/历史、Coverage 快照、PR 历史如何保存与发布？选项：
  - A) 生成 JSON 直接提交到发布分支/仓库（简单、可 diff；仓库会增长）；
  - B) GitHub Actions cache/artifact（不随仓库增长，但过期/不保证长期）；
  - C) 外部存储/对象存储/数据库（长期、灵活，需额外设施）。
- **建议**：本期 `site/api/` 快照与必要历史（Coverage 每日、Nightly 14 天、PR 730 天）作为发布产物提交/发布；原始日志和 `data/` 缓存不入库；若仓库增长敏感，用独立数据分支或对象存储。需您确认托管方式后定。
- **影响**：数据保留、发布流程、仓库体积。

### Q-E8 离线/静态资源与浏览器（N）

- **问题**：是否必须内网离线可用（不能用 CDN）？目标浏览器/设备（桌面优先？是否需支持移动端/旧浏览器）？
- **建议**：所有静态资源本地化（Chart.js 等）；桌面优先 + 窄屏可用；现代浏览器（Chrome/Edge/Firefox/Safari 近两年）。
- **影响**：前端依赖、样式/交互设计。

### Q-E9 采集环境依赖（N）

- **问题**：采集环境是否允许第三方 Python 包（如 `requests`/`PyYAML`/`Jinja2`/`pytest`）？是否允许 Node 仅用于 Day-0 recipe 的 AST 提取（不参与页面运行时）？Python 版本？
- **建议**：Python 3.12；允许少量成熟依赖（requests、PyYAML、Jinja2、pytest）；Day-0 优先用 Node AST（Babel/esbuild）提取，若不允许 Node 则改用 Python 正则/AST 混合并接受限制。
- **影响**：Day-0 提取器方案、环境搭建。

### Q-E10 UI 语言（N）

- **问题**：页面文案用中文、英文还是中英混合？
- **建议**：中文为主、保留技术术语英文（suite/job/PR/label 等）；与文档/团队沟通一致；若面向国际/上游，可英文或双语（增加文案工作量）。
- **影响**：所有页面文案。

### Q-E11 AI 扩展点预留（N）

- **问题**：本期只预留（UI 占位/数据字段/路由），还是连后端接口/服务骨架也预留？
- **建议**：只预留最小扩展位（数据契约可选字段、页面占位不实现），不建 AI 服务/接口骨架；后续研究清楚再设计。
- **影响**：范围控制。

### Q-E12 Coverage 取数方式：自跑 parser 还是用上游产物（I/N）

- **问题**：上游已有 `ci-coverage-overview.yml`（每日 06:00 UTC）产出 `ci_coverage.json`（`json-export`）；采集器是复用该产物，还是每次拉 sglang 源码自己跑 `ci_coverage_report.py`/AST parser 并对账？
- **建议**：**自跑 parser（固定 `source.commit`）+ 与上游产物/JSON 对照**；上游产物可用于交叉校验，但不作为唯一来源（可能缺字段/artifact 过期、无法保证含我们需要的 path/rule 字段）。
- **影响**：Coverage 采集稳定性、字段完整性、对账测试。

### Q-E13 日志获取策略与回填预算（I）

- **问题**：实测 GitHub 日志下载很慢且不稳定：单 job 1.8MB 用时约 254s；整 run zip 下载 4.27MB/84s 后中断且非合法 zip；匿名 403。回填 14 天 × 多线路日志可能耗时数小时。采集策略选哪种？
  - A) job 级日志：只拉测试 job，限并发 + 退避 + 永久缓存；
  - B) run 级 zip：一次请求，但需重试/完整性校验，当前实测不可靠；
  - C) 只拉失败 job 的日志，其余只用 jobs API（无测试级通过数）；
  - D) 与 CI 维护者协商让上游上传测试日志 artifact/结果 JSON（不在本期范围，需推动）。
- **建议**：以 A 为主（缓存 + 限并发），plan 阶段做小规模基准；首次回填限制在 7–14 天并可分批；不因日志失败阻塞 job 级结论；若成本过高再与 CI 维护者讨论 D。页面不实时拉日志，只做预计算/链接。
- **影响**：Test Results 的完整度、采集耗时、刷新 SLA、回填范围（与 `Q-B3` 联动）。

## 4. 流程与协作（Q-P）

### Q-P1 AGENTS.md 落盘与嵌套（N）

- **问题**：是否同意采用 `docs/design/AGENTS.md.proposed.md` 作为根 AGENTS.md 草案？在 Q-E1 确定技术栈后落盘替代现有根 `AGENTS.md`？是否要额外的嵌套 AGENTS.md（如 `collector/`、`web/`、`docs/`）？
- **建议**：Q-E1 确定后更新根 AGENTS.md；先只保留根文件 + 指向 docs 的索引，等目录稳定后再按需加 1 个 `collector/AGENTS.md`/`web/AGENTS.md`（避免过度分散）。
- **影响**：协作规范、agent 行为。

### Q-P2 SDD 流程与评审方式（N）

- **问题**：是否接受：本轮设计/问题确认后，先写 `plan.md` + `tasks.md` 再开始实现；实现前测试先行；每个页面/里程碑完成后做一次独立评审与用户验收？
- **建议**：接受；评审由独立 subagent + 用户验收；阻塞问题未答不进入实现。
- **影响**：交付节奏与质量门禁。

### Q-P3 本期首个实现页面与验收形式（N）

- **已由用户确认（2026-12-24）**：首个实现页面为 **Nightly CI**；其他页面后置。
- **待确认**：验收形式（本地 URL / 截图 / 录屏 / 部署地址）？
- **建议**：验收以本地运行 URL + 截图/页面走查 + 数据核验记录为准。
- **影响**：排期与验收安排。

---

## 5. 阻塞项汇总（建议优先回答）

若您想先推进，至少回答以下问题即可让设计冻结、进入 plan：

| 优先级 | 问题 | 原因 |
|---|---|---|
| P0 | Q-S1 四页确认、Q-S2 每页范围 | 决定总范围 |
| P0 | Q-E1 架构/前端形态、Q-E2 代码位置、Q-E3 部署、Q-E4 运行方式、Q-E5 token | 决定工程方案与可行性 |
| P0 | Q-B2 AI 范围、Q-B4/Q-B5/Q-B6/Q-B7/**Q-B8（匹配键）** Coverage 口径、Q-B11/Q-B12/Q-B13 Day-0 输入、Q-B17/Q-B18 PR 规则、Q-B1/Q-B24/Q-B28 Nightly 线路/事件/日程 | 决定每页数据产出 |
| P1 | Q-S3 NV 对照、Q-E6 时间口径、Q-B4/Q-B5 excluded/tier、Q-B14/Q-B15 Day-0 资产、Q-B19 sections、Q-E7 存储 | 影响模块与数据契约细节 |
| P1 | Q-B22 缓存/Inventory、Q-B23 Coverage 总/明细权威、Q-B25 失败展示深度、Q-B26 a5 镜像、Q-B27 Day-0 状态定义、Q-B20 Upstream 定义、Q-E12 取数方式、Q-E13 日志策略 | 来自事实核验/builder check 的补充确认；影响口径与采集设计 |
| P2 | Q-B3/Q-B8/Q-B9/Q-B10/Q-B20/Q-B21、Q-E8~Q-E11、Q-P1~Q-P3 | 可边做边定；未答按建议默认并标待确认 |

> 说明：未回答的问题不会由实现方擅自决定；若某项暂无法确认，请明确「按建议默认」或「延后到 Phase 2」，我会在 spec/页面中标注状态。
