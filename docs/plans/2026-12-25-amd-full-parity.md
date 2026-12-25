# AMD 前端完全对齐（Option A）实施计划

> 状态：**已实施并上线（2026-12-25）**。提交 `361f1e8`/`89b5ddc`/`480cd51`/`0b978e8`/`b62e79b`；pytest 992 passed/4 skipped；Node 68；20 分钟 cron 已跑通（warm ~3m11s）。
>
> 2026-12-25。用户决定：**前端页面完全参照 AMD 前端页面，选 A**。
> A 的定义：结构/布局/模块/控件/交互/视觉风格 1:1 对齐 AMD 对应页面；只使用 NPU 真实数据；NPU 没数据的地方保留 AMD 的位置并显示空态/pending（不伪造 0）；业务 pending（P-01~P-08）等答案后填数据。
> 问题 2（AMD 有、NPU 不采集的模块）用户只回了 A；按 lead 建议**默认保留 AMD 的空位/空态**（含 Nightly 的 AI 报告区），若用户后续明确要省略，再移除对应占位；不展示任何假数据。
> 这会把 NQ-01 的“AI/报告区暂不加”调整为“保留 AMD 空位、无数据”；NQ-01 的“不造数据”仍成立。

## 页面映射

| NPU 页面 | AMD 对应页面 | 负责人 | 范围 |
|---|---|---|---|
| Nightly CI | `/nightly-ci/` | clone-amd-nightly | `nightly-ci.html`、`nightly.js`、`nightly-render.js`、`nightly-ci.css`、相关测试 |
| Coverage | `/coverage/` | coverage-page | `coverage.html`、`coverage.js`、`coverage.css`、coverage 测试 |
| NPU PRs | `/amd-pr-tracker/` | npu-prs-page | `npu-prs.html`、`npu-prs.js`、`npu-prs-render.js`、`npu-prs.css`、相关测试 |
| Day-0 | `/day0/` | day0-page | `day0.html`、`day0.js`、`day0.css`、day0 测试 |
| 共享壳 | 四页共用 | shell-multipage | `base.html`、`404.html`、`app.js`、`app.css`、shell/构建测试 |

所有 agent 在共享 worktree 的 `main` 分支提交，不切分支、不 push、不部署；lead 汇总后统一验证/推送/部署。

## 基线（2026-12-25 抓取，存在 `.superpowers/sdd/2026-12-25-amd-parity/`，gitignored）

AMD live 页面与 NPU 部署页的 HTML/title/heading/button 基线已抓取。已知的主要差距：

- **共享壳**：AMD nav 有 AITER/Mono/MILES/AMD PRs/AMD Bot 等标签；NPU 仅映射为四个已启用页 + 未来 disabled tabs；需对齐品牌、静态提示条、Last Updated、GitHub 下拉、footer、响应式。AMD 页面普遍有 **Copy as image** 按钮，NPU 暂无。
- **Nightly**：结构已 1:1；缺 Copy as image、时区切换、趋势 hover 链接、run 搜索/状态筛选、AI 报告区空位（Cause & Fix / CI Monitor Daily Report / CI Failures by PR Author）；line filter/多线按钮需按 NPU 3 线路映射。
- **Coverage**：缺 Copy as image、`ci_coverage_report.py` / Daily workflow / test-registered 等 AMD 链接/控件、部分 backend 视图与控件；自定义 pending banner/低可比性提示需要改成 AMD 形状的 slot/pending 说明；NPU excluded/gap、NPU tiers 仍 pending；Headline 0.05% 及 caveat 必须保留。
- **NPU PRs**：AMD 有 SGLang/Mono/Miles/AITER/MORI/InferenceX/sglang-ci 等 repo 按钮、12 个 By Section 卡片、7d/30d/90d/1y/2y/YTD；NPU 目前仅 SGLang + Other repos pending、Uncategorized、2y 截断。按 A 保留 AMD 槽位/形状，但其他 repo/section 显示 pending/empty，不造数；2y 仅 1y 数据需明确标注。
- **Day-0**：AMD 有汇总卡、Signals、模型表（约 9 个模型行）、Cookbook/HF/Day-0 PRs 链接、Copy as image；NPU 因 P-01/P-02/P-03 未确认是 pending 空态，并有一个 AMD 没有的自定义 recipe-parser 卡。按 A：移除/收起非 AMD 自定义卡，改为 AMD 形状的空态/占位；recipe 数据继续留在 API/报告，不伪造模型行。

## 验收标准

1. 四页 + 共享壳按对应 AMD 页面的模块顺序、布局、控件、文案风格对齐；无自创大模块。
2. 无假数据：pending/未知显示 `—`/Pending/空态；Coverage 的 excluded/gap/tier、NPU PRs 的 repo/section、Day0 的模型/CI/checkpoint 不造数；不加入 NVIDIA 流水线。
3. 原有已确认口径不变（Coverage file-path A/0.05% caveat、NPU PRs label:npu/1y/upstream、Day0 pending contract、Nightly 3 NPU lines）。
4. 每个页面：相关 pytest + contract + e2e + JS（如有）通过；1440/500 截图对比；无控制台错误、无横向溢出。
5. 共享壳/构建：所有 shell/build/e2e 测试通过；`base_path=/ascend-sglang-ci-dashboard` 构建路径完整。
6. 证据：`.superpowers/sdd/2026-12-25-amd-parity/` 下保存基线、前后截图、对比图和验证输出（gitignored）。

## 执行顺序

1. 五个 agent 并行：各自审计 AMD vs NPU，实施 P0/P1，更新测试，截图，提交 `main`。
2. Lead 汇总：检查各 agent commit/测试，解决共享壳与页面的交叉问题，补全差异审计，更新 AGENTS/decisions/docs。
3. 本地全量测试 + 构建 + 1440/500 浏览器验证。
4. 推送 `main`，触发 workflow 部署 Pages；抓取线上页面复核（含 base_path）。
5. 记录仍待业务/数据依赖的差异（P-01~P-08），以及尚未覆盖的 AMD 功能（如有）。

## 本轮不改变

- 采集器/数据口径（Coverage/NPU PRs/Nightly/Day0）与增量缓存。
- 业务 pending 清单 P-01~P-08；不会因为对齐 AMD 而编造模型/section/excluded/tier 数据。
- 部署架构（公开单仓 + Actions + Pages + 外部 20 分钟触发）。
