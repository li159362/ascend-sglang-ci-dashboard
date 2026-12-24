# 需求规格索引（Specs）

> 状态：草案 v0.1（2026-12-23）— 待问题确认后升 v1.0 冻结
> SDD 规则见 [项目宪法](../sdd/constitution.md)；待确认问题见 [03-open-questions.md](../design/03-open-questions.md)。
> 规格描述「做什么/为什么/验收什么」；「怎么做」见 `docs/design/01-architecture.md`、`02-data-contracts.md`。

## 本期规格列表

| Spec | 内容 | 状态 | 说明 |
|---|---|---|---|
| [000-platform](000-platform/spec.md) | 平台与全站公共需求（4 页共用） | Draft | 导航、时区、数据状态、静态快照、公共交互 |
| [001-coverage](001-coverage/spec.md) | Coverage 页 | Draft | 规则阻塞：Q-B4~Q-B10 |
| [002-nightly-ci](002-nightly-ci/spec.md) | Nightly CI 页 | **Frozen v1.0（2026-12-24）** | 决策见 `05-decisions.md`；AI 明确不做；其他页仍 Draft |
| [003-day0](003-day0/spec.md) | Day-0 页 | Draft | 业务输入阻塞：Q-B11~Q-B16 |
| [004-npu-prs](004-npu-prs/spec.md) | NPU PRs 页（原 AMD PRs） | Draft | 规则阻塞：Q-B17~Q-B20 |

## 规格状态图例

- `Draft`：设计草案，存在未决问题，不可作为实现依据；
- `Frozen v1.0`：用户确认、问题已答复/延期，可进入 plan；
- `Implemented`：按 spec 实现并验收（需证据）。

## 追踪约定

- 需求：`FR-<page>-NN`（Must/Should/Could）；
- 验收：`AC-<page>-NN`（可测试/可观察）；
- 问题：`Q-*`（见 open questions）；
- 每条 FR/AC 在 plan/tasks 与测试中有对应项；页面文案与字段以 `02-data-contracts.md` 为准。
