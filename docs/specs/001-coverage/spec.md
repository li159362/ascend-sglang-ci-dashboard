# Spec 001 — Coverage 页

> 状态：Draft v0.1（2026-12-23）· 页面 ID：`coverage` · 路由：`/coverage/`
> 相关：[项目分析](../../design/00-project-analysis.md) · [数据契约](../../design/02-data-contracts.md) · [问题 Q-B4~Q-B10](../../design/03-open-questions.md)

## 1. 目的（为什么做）

回答四个问题：
1. NPU 当前登记/启用了多少测试？与 NVIDIA 可比测试相比覆盖到多少？
2. 哪些 NVIDIA 测试 NPU 肯定不跑（NPU-Excluded）？哪些是真正的缺口（NPU Gap）？
3. 按后端、目录、tier 看，覆盖差距在哪里？
4. 哪些测试被禁用？每个测试的 suite/耗时/来源是什么？

> 说明：Coverage 是**测试登记覆盖率**，不是代码执行覆盖率；`coverage-collection-npu.yml` 的代码覆盖率基线不属于本页数据源。

## 2. 目标与非目标

**目标**
- 基于 `sgl-project/sglang` 的 `register_*_ci` + `multimodal_gen` 规则，给出 NPU 与 NVIDIA 的登记/启用/禁用/覆盖率/缺口对比。
- 规则（excluded/tier/headline）配置化、可审计；未确认的规则明确显示「待确认」，不猜测。
- 表格可筛选、展开、跳转源文件；口径一眼可懂。

**非目标**
- 不做 Coverage Roadmap（另一页，本期不纳入）。
- 不做代码覆盖率 / 精准测试推荐。
- 不包含 `Ascend/sglang` fork。
- 不做验证列/验证表/验证链接。
- 不展示推断版 excluded/gap 作为正式数字（Q-B4 确认前）。

## 3. 用户与场景

- **CI 维护者**：查看哪些测试未覆盖，排补测/排除规则。
- **模型/推理工程师**：看某目录/模型测试是否启用、是否 disabled、缺口在哪。
- **管理者**：看整体覆盖率与趋势（如启用趋势）。

## 4. 范围（模块）

| 模块 | 本期 | 说明 |
|---|---|---|
| Coverage Overview | Must | 4 张核心卡 + 口径说明 |
| Test Tiers (CUDA vs NPU) | 规则就绪后 Must；否则空状态 | core/extra/kernel/unknown |
| Backend Summary | Must | 按后端总览 |
| Tests by Folder | Must | 目录 × 后端 |
| NPU-Excluded NVIDIA Tests | 规则就绪后 Must；否则待确认 | 主动不比清单 |
| NVIDIA Tests Not Run on NPU（NPU Gap） | 规则就绪后 Must；否则待确认 | 可比缺口 |
| Disabled Tests | Must | 登记禁用 + 原因 |
| Show details | Must | 展开/筛选/源链接 |
| Coverage Trends (Last 30 Days) / detail by day | 可选（Q-B9） | 依赖历史快照 |
| Recently Added Tests | 可选（Q-B10） | 依赖 git 历史/PR |

## 5. 数据来源与口径

- **来源**：`sgl-project/sglang` main 的 `test/registered/**/*.py`（`register_cuda_ci`/`register_amd_ci`/`register_npu_ci` 等）+ `python/sglang/multimodal_gen/test`（上游规则合成）；复用上游 `ci_register`/`ci_coverage_report.py` AST 解析（见架构 §4.2）。
- **匹配键警告（Q-B8）**：本地约 303 个含 `register_npu_ci` 的文件中只有 1 个同时含 `register_cuda_ci`（约 302 个 NPU 独有文件）；**不能默认按文件路径算「可比/gap」**，否则覆盖≈0、gap≈全部 CUDA。匹配键（文件/函数/模型×场景映射/集合计数）由业务确认前，`npu_gap=null`、`headline_pct=null`，页面只展示原始 counts。
- **快照**：记录 `source.commit`（sglang main SHA）与解析器版本；页面显示更新时间。
- **统计口径**（待 Q-B6/Q-B7/Q-B8 最终确认）：
  - registered / enabled / disabled 均区分**唯一文件数**与**登记条数**；
  - headline 建议 enabled 口径（同时展示 registered）；
  - `multimodal_gen` 是否计入、`full-*` 是否计入、空 suite（多机）如何处理：见 Q-B7；
  - Gap 公式：`NPU 可比 NVIDIA 测试 − 有 enabled register_npu_ci 的测试`；excluded 规则先扣（见 Q-B4/Q-B8）；
  - `NPU-Excluded` 与 `NPU Gap` 严格区分：excluded 不算 gap。
- **数据一致性与单位**（新发现）：旧 mirror 中 `backend_summary.NPU=358` 与 suite/folder 明细 354 不一致（旧 backend 已计 mm-gen、旧 breakdown 未计）；当前 362 注册条数对应 306 唯一文件（285 个有 enabled 注册）。采集必须固定来源、以明细重算并与 backend_summary 交叉校验，不一致时 `degraded` 告警（`Q-B23`）；注册条数 vs 唯一文件数由 `Q-B6`/`Q-B7` 定。
- 可选数据源对账：上游 `ci-coverage-overview.yml` 的 `ci_coverage.json` 可用于对照，但建议自跑 parser + 固定 commit（`Q-E12`）。
- 数据契约：`api/coverage/overview.json`（见 `02-data-contracts.md` §2）。

## 6. 功能需求

| ID | 优先级 | 需求 |
|---|---|---|
| FR-COV-01 | Must | 顶部卡片展示：headline 覆盖率（含口径/公式/单位）、NPU registered/enabled/disabled、可比 NVIDIA 数、NPU Gap / NPU-Excluded。主指标按 Q-B6；**Q-B8 匹配键未定或规则未配置时不显示误导性百分比**，显示「待确认」与原始计数（含注册条数/唯一文件数）。 |
| FR-COV-02 | Must | 页面显著位置说明「测试登记覆盖率，不是代码覆盖率」及数据来源/commit/更新时间。 |
| FR-COV-03 | Must | Test Tiers 展示 core/extra/kernel/unknown 的 CUDA vs NPU 数量、覆盖率、gap；NPU 与 CUDA 的 tier 规则分别独立（`rules.tiers`/`rules.cuda_tiers`）；任一未配置时该侧/整块显示空状态（不显示 0 误导）。重复的 Test Tiers 合并为一块。 |
| FR-COV-04 | Must | Backend Summary 展示 CUDA/AMD/NPU/CPU（及 parser 提供的其他后端）总登记/启用/禁用/per-commit/nightly；NPU 行高亮；数值与契约一致。 |
| FR-COV-05 | Must | Tests by Folder：目录 × 后端数量；支持搜索/筛选/排序；展开后列出测试文件、suite、est_time、状态（per-commit/nightly/disabled）、源文件链接。 |
| FR-COV-06 | Must | Disabled Tests：列出禁用测试（backend/suite/folder/reason/nightly）；支持搜索；只展示登记 disabled，不把 excluded 混入。 |
| FR-COV-07 | `rules.excluded` 就绪后 Must | NPU-Excluded 列表：文件名、路径、目录、suite、原因、est_time、nightly、命中规则 id/来源；支持筛选/搜索/展开；未就绪时显示待确认（不影响其他模块）。 |
| FR-COV-08 | `mapping`+`excluded` 就绪后 Must | NPU Gap 列表：记录字段按 Q-B8 匹配键确定（文件/映射单元；当前契约按文件暂定）；支持筛选/搜索；summary 提供对应单位；未就绪时 `npu_gap=null` 并显示待确认。 |
| FR-COV-09 | Must | Show details：每行可展开/跳转 GitHub 源文件；交互不卡顿；筛选条件变化后结果即时更新。 |
| FR-COV-10 | Must | 口径说明区：写清 headline 的分子/分母/单位/是否扣 excluded、registered vs enabled 差异、`multimodal_gen`/`full-*`/空 suite 处理（按 Q-B7 最终口径）；页面文案与实际 JSON 一致。 |
| FR-COV-11 | Should | 每个规则/口径版本显示在页面（`rules` 分模块状态 / `source_config`）；**excluded/tiers/headline/mapping 可分批就绪**，未配置的模块展示待确认原因与问题编号，已就绪模块先展示。 |
| FR-COV-12 | Could | Coverage Trends / detail by day（Q-B9）与 Recently Added（Q-B10）；确认后才实现，不在本期默认范围。 |

## 7. 界面线框（文字）

见 [架构 §5.2 Coverage](../../design/01-architecture.md#52-页面线框文字版)。要求：
- 顶部：标题、更新时间、规则/数据状态提示；
- 指标卡：headline 口径可点击/悬浮查看说明；
- 各表格一致的分页/筛选风格（若数据量小可全量显示）；
- 规则未配置的模块用统一空状态组件，并写清「需要谁确认什么」。

## 8. 边界情况

1. **上游 parser 变化/失败**：保留上次成功快照 + `degraded/warnings`；页面显示提示；不发布空快照。**同一份数据 total 与 breakdown 不一致**（旧 mirror 358 vs 354）→ 以明细重算，标 `degraded` 并提示，不能发布互相矛盾的数字（`Q-B23`）。
2. **空 suite / multi-node**：`suite=""` 的 22 条记录（含 18 disabled/4 enabled）单独处理与说明；不得把它们简单归入未覆盖/已覆盖（Q-B7）。
3. **full-test 手动 suite**：与 nightly/PR 分开标识；是否计入 headline 按 Q-B7。
4. **multimodal_gen**：计入与否按 Q-B7；页面说明口径。
5. **同名文件/多后端登记**：唯一文件数按文件去重；登记条数按记录计；不要重复计同一文件多次（除非明确登记条数）。当前 NPU 362 注册条数 / 306 唯一文件 / 285 个有 enabled；52 个文件重复注册共多 56 条。
6. **规则未配置**：`npu_excluded`/`npu_gap`/`tiers` 为 `null`；页面显示待确认状态，不显示 0。
7. **规则命中冲突**：first-match 并记录 rule_id；规则无法解析时采集失败并提示，不静默用错规则。
8. **NaN/除零**：分母为 0 时显示 `—`，不显示 0%/Infinity。

## 9. 非功能需求

- 数据更新：跟随采集调度（建议每日；Q-E4）；页面显示数据时间。
- 性能：JSON 大小控制在合理范围；表格大数据可客户端分页/虚拟滚动（按实现）。
- 可访问性/响应式按平台 spec。

## 10. 验收标准

| ID | 验收 |
|---|---|
| AC-COV-01 | 在真实数据上，页面显示的 NPU/CUDA registered/enabled/disabled 与 JSON 和复算脚本一致（抽查至少 2 个数字 + 1 个文件明细）。 |
| AC-COV-02 | 规则未配置场景：Excluded/Gap/Tiers 显示「待确认」，页面无 0 误导数字；headline 不输出未定义百分比。 |
| AC-COV-03 | 配置 excluded/tier 测试规则后：输出与规则吻合（每条命中规则可追溯到 rule_id）；excluded 不计 gap；gap 公式可复算。 |
| AC-COV-04 | Headline 口径说明与 JSON `headline_metric`/`headline_unit`/公式一致；registered 与 enabled 两个数都能在页面找到（不发生 AMD 式的 footnote 不一致）；若 Q-B8 未定或规则未就绪，则显示「待确认」且无 %。 |
| AC-COV-05 | 搜索/筛选/展开/跳转源文件可用；空结果有提示；页面无控制台错误。 |
| AC-COV-06 | 删除/损坏 JSON 或模拟 upstream 失败：显示错误/降级提示，不整页崩溃。 |
| AC-COV-07 | `multimodal_gen`/`full-*`/空 suite 的处理与 Q-B7 最终答复一致，并在页面口径说明中写明。 |

## 11. 依赖与未决

- 阻塞：Q-B4、Q-B5、Q-B6、Q-B7、**Q-B8（匹配键，最关键）**、Q-B23；需业务确认的规则/口径。
- 非阻塞：Q-B9、Q-B10（可选模块）、Q-E6（日期聚合，仅 trends 用）、Q-E7、Q-E12。
- 技术依赖：[架构 §4.2](../../design/01-architecture.md#42-coverage-采集器)；[数据契约 §2](../../design/02-data-contracts.md#2-coverage--apicoverageoverviewjson)。

## 12. 明确不做

Coverage Roadmap；代码覆盖率/精准测试；AMD 专属 excluded 直接套用；验证列/表/链接；估算/推测的覆盖率数字。
