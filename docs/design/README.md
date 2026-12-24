# 设计文档索引（Design Docs）

> 状态：设计草案 v0.1（2026-12-23）— **待用户确认后冻结**
> 当前优先级（2026-12-24 用户决定）：**先做 Nightly CI**；Coverage / Day-0 / NPU PRs 等其他页面待业务问题确认后再做。
> 已确认决策：[05-decisions.md](05-decisions.md)；Nightly CI spec 已冻结 v1.0（2026-12-24）。
> 阶段：SDD「1 需求规格 / 2 澄清冻结」进行中；**尚未进入实现**（无产品代码/脚手架）。

## 先读哪几份

1. [项目分析](00-project-analysis.md) — 本期 4 页是什么、现在有什么数据、可行性/风险/工作量/建议顺序（详细分析）。
2. [待确认事项](03-open-questions.md) — 需要你拍板/业务确认的问题（附建议默认值）；**这是当前最需要你阅读并回复的文件**。
3. [架构设计](01-architecture.md) — 方案对比、推荐架构、目录、采集/前端/调度/测试/里程碑。
4. [数据契约](02-data-contracts.md) — 4 页 JSON 字段、状态枚举、口径与缺省值规则（唯一权威）。

## 文档地图

| 文档 | 作用 | 状态 |
|---|---|---|
| [../sdd/constitution.md](../sdd/constitution.md) | 项目宪法 / SDD 流程与门禁 / 数据红线 / DoD | 草案 v0.1 |
| [00-project-analysis.md](00-project-analysis.md) | 详细项目分析（范围、数据源核验、业务缺口、风险、排期、顺序） | 草案 v0.1 |
| [01-architecture.md](01-architecture.md) | 技术架构与实现设计（方案 A1/A2/B、目录、采集器、前端、测试、里程碑） | 草案 v0.1 |
| [02-data-contracts.md](02-data-contracts.md) | 4 页数据契约 + 公共约定 + 状态/缺失值/版本规则 | 草案 v0.1 |
| [03-open-questions.md](03-open-questions.md) | 全部待确认事项（Q-S / Q-B / Q-E / Q-P） | 待答复 |
| [data-verification.md](data-verification.md) | 数据/源码事实核验与复现证据（独立核验，2026-12-23） | 已生成 |
| [agents-md-research.md](agents-md-research.md) | AGENTS.md 最佳实践调研（含参考来源与本地样例分析） | 已生成 |
| [AGENTS.md.proposed.md](AGENTS.md.proposed.md) | 本项目根 AGENTS.md 草案（待技术栈确认后落盘） | 已生成（草案） |
| [04-review-log.md](04-review-log.md) | 独立评审记录（builder check + 事实核验）与处理闭环 | 已生成 |
| [05-decisions.md](05-decisions.md) | 2026-12-24 用户决策记录（Nightly CI 范围/行为 + 工程基础） | 已确认 |
| [../plans/2026-12-24-nightly-ci.md](../plans/2026-12-24-nightly-ci.md) | Nightly CI 实现计划（任务/测试/文件级设计） | 待评审 |

需求规格（每页「做什么/验收什么」）：

- [Specs 索引](../specs/README.md)
- [000 平台公共](../specs/000-platform/spec.md)
- [001 Coverage](../specs/001-coverage/spec.md)
- [002 Nightly CI](../specs/002-nightly-ci/spec.md)
- [003 Day-0](../specs/003-day0/spec.md)
- [004 NPU PRs](../specs/004-npu-prs/spec.md)

后续阶段（未开始）：

- `docs/plans/<page>/plan.md`、`tasks.md` — spec 冻结后编写。
- `docs/adr/` — 架构决策记录（Q-E1 等确定后）。
- `docs/design/` 与 `docs/specs/` — 随问题答复更新，版本号记录。

## 当前状态与下一步

- **已完成**：现状核验、范围拆解、数据源核验（`data-verification.md`）、可行性/风险分析、架构方案、数据契约草案、4 页 spec 草案、问题清单（50 项）、AGENTS.md 调研与草案、builder check 评审及回写。
- **Nightly CI 已确认**：范围/线路/事件/日程/回填/时区/失败展示/技术栈等见 [05-decisions.md](05-decisions.md)；Nightly spec 冻结 v1.0。
- **待用户（其他页面）**：Coverage（匹配键 `Q-B8` 等）、Day-0、NPU PRs 的业务规则；`Q-P1` AGENTS 落盘、验收形式等非阻塞项。
- **确认后**：
  1. 更新 spec/architecture/contracts/open-questions，冻结 spec v1.0；
  2. 编写 plan + tasks（含文件级设计、测试设计、里程碑）；
  3. 用户批准后按 TDD 开始实现；
  4. 尽早启动 Nightly CI 数据采集（90 天日志保留限制）。

## 回答方式

在会话中按编号回答即可（可部分回答、可「按建议」）；确认项会写回本目录与 `HANDOFF.md`。未回答的项不会被当作默认已确认。

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v0.1 | 2026-12-23 | 初版设计（4 页分析、架构、契约、spec、问题清单）；待用户确认 |
