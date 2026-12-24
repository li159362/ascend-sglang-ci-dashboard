# Spec 004 — NPU PRs 页（原 AMD PRs）

> 状态：Draft v0.1（2026-12-23）· 页面 ID：`npu-prs` · 路由：`/npu-prs/`
> 相关：[项目分析](../../design/00-project-analysis.md) · [数据契约](../../design/02-data-contracts.md) · [问题 Q-B17~Q-B20](../../design/03-open-questions.md)

## 1. 目的（为什么做）

回答：
1. 最近（7d/30d/90d/1y/2y/YTD）有多少 NPU 相关 PR 合并？趋势如何？
2. 哪些作者贡献最多？PR 分布在哪些工作板块（section，规则就绪后）？
3. 当前有哪些 open 的 NPU 相关 PR？上游/其他 NPU 仓库情况如何？
4. 数据覆盖的时间范围与口径是否清晰可信？

> 本页为「NPU PR 贡献/活动统计」，不是代码评审工具；**不做 AI Review**（Q-B2）。

## 2. 目标与非目标

**目标**
- 用 GitHub Search/PR 元数据，按业务确认的过滤规则统计 NPU 相关 PR 的 merged/open、趋势、作者、section（规则就绪后）。
- 支持多仓库（确认后）、多时间窗、搜索/分页、来源链接。
- 每条纳入的 PR 可追溯到命中的规则（criteria）；数据覆盖范围/缺口可见。

**非目标**
- AI Review / AI 评审结果（Q-B2）。
- 默认跟踪 AMD 专属仓库（Mono/Miles/AITER/MORI/InferenceX/sglang-ci-bot）——仅当业务列入 Q-B17。
- 不包含 `Ascend/sglang` fork。
- 不做代码行数/文件改动等代码统计（本期）。
- 不重复统计同一 PR（多 label/多规则命中只计一次）。

## 3. 用户与场景

- **团队负责人**：看 NPU 贡献趋势、活跃作者、板块投入。
- **CI 维护者**：看与 NPU 相关的 open PR / 上游 PR，跟踪进展。
- **贡献者**：发现自己/团队的 PR 与趋势。

## 4. 范围（模块）

| 模块 | 本期 | 说明 |
|---|---|---|
| Merged per Day | Must | 按日 merged 趋势（窗口切换） |
| 多仓库 merged/open | 依 Q-B17 | 主仓默认；其他仓库待确认 |
| By Section | 规则就绪后 Must；否则未分类/隐藏 | 配置化分类 |
| PRs by Author | Must | 作者排行/表格 |
| Upstream PRs | 依 Q-B20（可选） | 定义待明确：建议作为未过滤的上游全量 merged 每日背景线（可选）；**不重复主 NPU PR 列表**；若 Q-B20 选不做则去掉该模块 |
| AI Review | **不做** | 无服务 |
| 时间窗 7d/30d/90d/1y/2y/YTD | Must | 时间窗切换与分页 |
| Open PRs 列表 | Must | 当前 open 快照 |
| Recent merged 列表 | Must | 窗口内最近合并 PR |

## 5. 数据来源与口径

- **来源**：GitHub Search Issues/PR API（`repo:... is:pr ...`）+ 分桶；结果含 `labels/user/created_at/closed_at/pull_request.merged_at`。
- **当前基线（2026-12-23，供参考，不是页面固定值）**：`repo:sgl-project/sglang is:pr label:npu` = 约 3383（merged 1600、open 603）；`NPU in:title` 2177；`Ascend in:title` 642；`label:run-ci-npu-extra` 208（PR 自动跑 NPU 的触发条件之一，与 `label:npu` 不同）。
- **纳入规则**（待 Q-B18）：建议 label `npu` 为主，标题/作者为可选；每条 PR 记录 `criteria`。
- **时间口径**：merged 趋势按 `merged_at` 的日期（Q-E6 时区）；窗口定义、YTD 起点明确；open 为采集时快照。
- **去重**：PR 号 + 仓库唯一；多 label/多规则命中只计一次。
- **覆盖范围**：记录 `start/end/covered_from`；若回填未完成，页面显示数据覆盖范围与缺口（不把未回填显示成 0）。
- **分桶/配额**：Search API 单查询 1000 条上限；按月/周分桶；限流退避；桶内超限自动细分；记录每桶计数以便对账。
- 数据契约：`api/npu-prs/merged-trend.json`、`api/npu-prs/open.json`（`02-data-contracts.md` §5）。

## 6. 功能需求

| ID | 优先级 | 需求 |
|---|---|---|
| FR-PR-01 | Must | 时间窗切换：7d/30d/90d/1y/2y/YTD；所有卡片/图表/列表同步；当前窗口边界日期可见。 |
| FR-PR-02 | Must | 指标卡：窗口内 merged 数、当前 open 数（快照）、贡献人数、日均 merged（口径说明）；数据覆盖不足时标记。 |
| FR-PR-03 | Must | Merged per Day 趋势图：按日 merged 数量；支持 hover 显示日期/数量；缺数据日不伪造（可见覆盖范围）。 |
| FR-PR-04 | Must | PRs by Author：窗口内按作者统计（表格/条形），可排序；点击作者可筛选该作者的 PR 列表；作者链接到 GitHub。 |
| FR-PR-05 | 规则就绪后 Must | By Section：按业务配置的 sections 统计/展示；未配置时显示「分类规则待确认」或按 `uncategorized` 展示（按 Q-B19 确认），不照搬 AMD 规则。 |
| FR-PR-06 | 依 Q-B17 | 多仓库：仓库筛选/分仓库统计；主仓默认开启；未启用仓库不显示。 |
| FR-PR-07 | Must | Open PRs 列表：编号/标题/作者/仓库/labels/创建时间/链接；支持搜索/分页/排序。 |
| FR-PR-08 | Must | Recent merged 列表：窗口内最近合并 PR（编号/标题/作者/合并时间/链接）；可搜索/分页。 |
| FR-PR-09 | 依 Q-B20 | Upstream PRs：若 Q-B20 选 A，提供未过滤上游全量 PR 的每日 merged 背景线（`upstream.json`，获取成本高可延后）；选 C 则不做该模块；**不重复主列表**（主列表已是上游 NPU PR）。 |
| FR-PR-10 | Must | 过滤规则/口径说明：纳入规则、时间窗口径、是否含 draft/bot、多仓范围、数据覆盖；页面可读。 |
| FR-PR-11 | Must | 每条 PR 可点击跳转 GitHub；criteria/sections（如展示）与 JSON 一致。 |
| FR-PR-12 | Must | 数据降级/覆盖缺口提示：分桶失败、限流/部分回填时显示 warning 与覆盖范围，不把缺失当 0。 |
| FR-PR-13 | Must | 数据时间/更新时间可见；静态快照提示。 |
| FR-PR-14 | Could | 分页/搜索（客户端或按需加载）；复制/导出（若 Q-S5 确认）。 |

## 7. 界面线框

见 [架构 §5.2 NPU PRs](../../design/01-architecture.md#52-页面线框文字版)。要求：
- 顶部窗口切换 + 仓库筛选 + 更新时间；
- 卡片 → 趋势 → 作者/板块 → 列表；
- 空窗口/无数据有明确说明（例如时间窗内无 merged PR，不是错误）。

## 8. 边界情况

1. **Search 1000 条上限**：分桶后仍超限 → 再细分（周/日）；记录并告警；不截断导致漏计。
2. **API 限流/失败**：退避重试；部分桶失败 → `degraded` + 覆盖范围提示；保留上次成功快照。
3. **回填未完成**：`start`/`end` 为实际覆盖范围，`covered_from` 明确；`by_day` 只含已覆盖日期（已覆盖无 PR 为 0，未覆盖日期缺键/`null`）；窗口超出覆盖范围时只对已覆盖日期计算并提示「数据从 X 起」，不把未覆盖日期当 0。
4. **closed 但未合并**：不算 merged；可计入 closed? 本期只要求 merged/open；不混入 merged 趋势。
5. **draft PR**：是否计入 open/merged？按 Q-B18 规则；建议 open 列表可显示但 merged 以实际合并为准；页面口径写明。
6. **bot/自动化 PR**：是否排除（如依赖更新/同步 bot）？按 Q-B18 确认；默认按纳入规则（若命中 label 则纳入），页脚说明。
7. **PR 标题/标签变更**：Search 基于当前状态；历史 section/纳入基于当前 label/title；数据快照口径需注明（不是历史时点标签）。
8. **跨仓库/同名 PR 号**：以 `(repo, number)` 唯一；页面显示仓库。
9. **YTD 跨年**：按 Q-E6 时区，从 1 月 1 日 00:00 起算。
10. **机器人/合并者/评审者**：本期页面不需要 coauthors/reviewers/merged_by（AMD 有，但需额外 API 调用）；如需请提出（Q-B20）。

## 9. 非功能需求

- 刷新：建议每 6 小时（Q-E4）；首次回填按分批；页面显示更新时间。
- 性能：JSON 体积可控（730 天 PR 列表 + 聚合）；列表分页/虚拟滚动；图表按窗口聚合。
- API 配额：Search 30 req/min；记录调用量；避免每次页面加载调用 API（静态 JSON）。
- 安全：仅公开数据；不展示 token。

## 10. 验收标准

| ID | 验收 |
|---|---|
| AC-PR-01 | 时间窗切换（7d/30d/90d/1y/2y/YTD）的 merged 数与按日聚合可复算，边界（时区/起止日）正确。 |
| AC-PR-02 | 纳入规则（按 Q-B18 配置）下，抽查 PR 的 criteria 与实际命中条件一致；多 label 不重复计数。 |
| AC-PR-03 | 分桶查询覆盖完整（对比 API 计数/抽样）；无 1000 条截断漏计；分桶失败可降级提示。 |
| AC-PR-04 | open 快照、recent merged 列表、作者统计与原始数据一致；链接可跳转。 |
| AC-PR-05 | sections 未配置时显示待确认/未分类，不照搬 AMD 分类（按 Q-B19）。 |
| AC-PR-06 | 回填未完成/覆盖不足时页面明确显示覆盖范围，不把缺失显示为 0。 |
| AC-PR-07 | 页面无 AI Review 内容；规则/口径说明与 JSON 一致。 |
| AC-PR-08 | 空窗口/无数据、API 失败、部分桶缺失场景下有明确提示且不崩溃。 |

## 11. 依赖与未决

- 阻塞：Q-B17（仓库）、Q-B18（纳入规则）、Q-B19（sections）、Q-B20（口径/回填）；Q-E5 token（配额）。
- 非阻塞：Q-E4、Q-E6、Q-S5。
- 技术：Search API 分桶/限流（架构 §4.5）；AMD PR tracker JSON 仅作结构参考。

## 12. 明确不做

AI Review；AMD 专属仓库默认纳入；`Ascend/sglang` fork；代码行/文件级统计；历史时点标签回溯；自动提交/评论 PR。
