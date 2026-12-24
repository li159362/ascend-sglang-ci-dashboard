# Spec 003 — Day-0 页

> 状态：Draft v0.1（2026-12-23）· 页面 ID：`day0` · 路由：`/day0/`
> 相关：[项目分析](../../design/00-project-analysis.md) · [数据契约](../../design/02-data-contracts.md) · [问题 Q-B11~Q-B16](../../design/03-open-questions.md)

## 1. 目的（为什么做）

回答：**新模型在 NPU 上是否已经准备好对外展示/使用？** 具体包括：
- 模型名单与所属家族；
- 相关 CI（pr/nightly/full）是否通过、覆盖了哪些硬件/精度组合；
- recipe/cookbook 是否就绪，镜像是否明确；
- 权重 checkpoint 是否就绪；
- 部署形态与相关 PR 是否到位；
- 哪些模型掉队/缺结果/缺资产（signals）。

> Day-0 是所有页面里业务输入依赖最重的页面；**未确认的字段不展示、不推断**。

## 2. 目标与非目标

**目标**
- 业务确认的模型名单驱动页面；每个模型的状态、CI、recipe、资产、风险一目了然。
- 所有「就绪」结论可追溯到证据（CI job、recipe cell、checkpoint 链接、PR）；缺失/未确认明确显示。
- 支持按家族/状态筛选，按模型展开详情。

**非目标**
- 不做 AMD 专属模型/资产/规则；不照搬 AMD Day-0 名单。
- 不做 InferenceX/第三方评测（本期不做 Benchmarks）。
- 不做 AI 分析/自动归因。
- 不把 recipe 文档层就绪当成 CI 实际就绪；不保证 recipe image/checkpoint 与 CI 实际使用一致。
- 不展示未确认的模型名单（不用「所有 recipe 模型」自动扩名单，除非用户确认）。

## 3. 用户与场景

- **模型/推理团队**：新模型上线前检查 NPU 上 CI、recipe、权重、部署是否就绪。
- **CI 维护者**：看哪些模型缺 CI 覆盖/掉队。
- **管理者**：看整体 Day-0 就绪度。

## 4. 范围（模块）

| 模块 | 本期 | 说明 |
|---|---|---|
| Models（名单） | Must（业务给名单后） | 配置驱动；未给名单 → 空状态 |
| Models（状态/家族筛选/汇总） | Must | 状态徽章 + 家族/状态筛选 + 汇总 |
| CI pass rate | 映射确认后 Must | 模型相关 job 通过率 |
| CI coverage | 映射/cells 确认后 Must | 模型 × 硬件/精度组合覆盖矩阵 |
| Checkpoints | 可选（Q-B14） | 权重是否就绪 + 来源链接 |
| Cookbook / Recipe image / Recipe GPUs | Must（可解析部分） | recipe cells/images/硬件；缺失可见 |
| Deployment / NPU PRs | 可选（Q-B16） | 部署形态、模型相关 PR |
| Signals | Should | 掉队/无结果/缺资产等基础规则；不做 AI |

## 5. 数据来源

- **模型名单/required cells/映射**：业务配置（`config/day0_models.yml`，待 Q-B11/Q-B12/Q-B13）。
- **recipe**：`docs/src/snippets/configs/**/*.jsx`（静态 AST 提取；`supportedHardware`、`dockerImages`、`checkpoints`、cells 的 `match.hw`/`verified` 等）；`source.commit` 记录。
- **CI**：`nightly-test-npu.yml`、`nightly-pr-test-npu.yml`、`pr-test-npu.yml` 等（按 Q-B13 确认）；复用 Nightly CI 采集的 run/job/结果（避免重复取数）；映射由配置提供。
- **事实提醒**：`list_stage_models.py --backend npu` 只得 32 suites/5 models/0 runner labels/32 unmapped/331 unresolved；`ci-model-inventory.yml` 只跑 cuda；HANDOFF 的「runner 已有权重缓存、Model Inventory 不是 Day-0 卡点」无法从仓库验证（`Q-B22`）。19 个 a3/a5 recipe 中 11 个有 a3 镜像、仅 2 个有 a5 镜像；`deepseek-v4_1.jsx` 有 4 个 verified a3/a5 cell 但无镜像且 python-only（`Q-B26`）。
- **checkpoint**：业务配置清单（HF/ModelScope/内部）；不使用 recipe 中的本地路径推断已发布权重。
- **PRs**：`api/npu-prs` 采集结果 + 模型匹配规则（Q-B16/Q-B18）。
- **signals**：规则生成（无 AI/根因）。
- 数据契约：`api/day0/status.json`（`02-data-contracts.md` §4）。

## 6. 功能需求

| ID | 优先级 | 需求 |
|---|---|---|
| FR-D0-01 | Must | 模型名单来自业务配置；配置未就绪时页面显示空状态与「需要业务提供名单」说明（`available=false`），不自动塞入猜测名单。 |
| FR-D0-02 | Must | 模型列表：名称/家族/变体/别名/状态徽章/状态说明；支持按家族、状态筛选；`status` 按 Q-B27 定义（窗口/纳入 workflow 待确认；未定用 unknown/pending），只使用契约枚举。 |
| FR-D0-03 | Must | 汇总：模型总数、各状态数量、CI/recipe/checkpoint 覆盖数（按可用数据）；不存在的数据不计算。 |
| FR-D0-04 | 映射就绪后 Must | CI pass rate：展示模型相关 job 通过率（含分子/分母、时间窗口、来源 workflow/run 链接）；无映射/无结果显示 `—`/待确认，不默认 0%。 |
| FR-D0-05 | 映射/cells 就绪后 Must | CI coverage：按 Q-B12 确认的键维度（如 hw+variant+quant+nodes/strategy 或 hw×quant）展示覆盖矩阵（covered/missing/unknown/not_scheduled）；未配置的 cell 显示待确认。 |
| FR-D0-06 | Must（可解析部分） | Recipe：展示 recipe 文件链接、supported hardware、cells（含 verified）、镜像（A3/A5）及其来源；缺失时显示「recipe 未声明」/待确认。 |
| FR-D0-07 | 可选（Q-B14） | Checkpoints：按配置展示 checkpoint 来源/ID/链接/状态（confirmed/unverified/missing/pending）；不把未知当就绪。 |
| FR-D0-08 | 可选（Q-B16） | Deployment / NPU PRs：按规则展示部署形态与模型相关 PR；规则未定显示未接入。 |
| FR-D0-09 | Should | Signals：列出规则产生的风险（无结果、近期失败、缺 recipe cell、缺镜像、checkpoint 待确认、数据过期等），带 severity/链接；不做根因判断/AI 归因。 |
| FR-D0-10 | Must | 字段级状态：每个模块/字段能看出 `confirmed/partial/pending/missing`；页面提供 `pending` 列表（哪些字段待确认/未接入），不把 pending 渲染成 0。 |
| FR-D0-11 | Must | 可追溯：recipe 文件、CI run/job、PR、checkpoint 链接可点击；数据时间/commit 可见。 |
| FR-D0-12 | Must | 「就绪」的定义与规则写入页面说明：recipe cell 存在 ≠ CI 通过 ≠ 权重就绪；image 来自 recipe vs CI default 明确标注。 |
| FR-D0-13 | Should | 模型详情可展开（别名、variants、cells、CI jobs、证据链接、未确认项）。 |

## 7. 界面线框

见 [架构 §5.2 Day-0](../../design/01-architecture.md#52-页面线框文字版)。要求：
- 模型表格可横向滚动/展开；关键状态用徽章 + 文案；
- 每个字段带来源 tooltip/链接；缺失字段灰显并标注原因；
- 页面顶部显示待确认事项提示（若配置不完整）。

## 8. 边界情况

1. **模型名单未给**：空状态；不阻塞其他三页。
2. **recipe 解析受限**：JSX 含条件/函数；只提取静态可确定字段；拿不到 → `unknown`/`pending`；解析失败记录 warning，不猜。
3. **recipe 镜像缺失**：显示「recipe 未声明」；如选择展示 CI 默认镜像，必须标 `source=ci_default` 且与 recipe 区分（Q-B15）。
4. **NPU inventory 缺失/不准**：不用 `list_stage_models.py` 的 5 个 model id 直接当名单；使用业务配置映射；inventory 仅作参考/候选。
5. **模型别名/改名/多版本**：配置 aliases；CI/PR 匹配要检查；无法唯一匹配时显示 unknown 并记录 warning。
6. **CI 数据缺失/部分失败**：pass rate 给分子/分母；无结果不显示 0%；日志未解析时测试级为空。
7. **checkpoint 未确认/不可访问**：`pending`/`missing`；不显示「就绪」。
8. **PR/部署规则未定**：模块显示「本期未接入」或不显示，不猜。
9. **recipe/CI 实际镜像不一致**：不自动判定；如页面同时展示两来源，明确标注来源与差异提示。
10. **新模型/手工 full-test 结果**：是否计入 CI 状态按 Q-B13；计入时标注 workflow/手动。

## 9. 非功能需求

- 数据更新：建议每日（依赖的 CI/PR 数据更新后）。
- 页面在配置不完整时仍可正常访问（显示空/待确认状态）。
- 不在浏览器端执行 recipe 代码；提取在采集侧完成。

## 10. 验收标准

| ID | 验收 |
|---|---|
| AC-D0-01 | 配置未提供时，页面显示空状态与所需输入说明；不出现自动猜测的模型名单。 |
| AC-D0-02 | 给定一组配置模型（fixture）：页面模型、家族、状态、筛选与汇总一致；每个状态可追溯到证据/配置。 |
| AC-D0-03 | recipe 提取在全部现有 recipe 上不崩溃；对指定样例（如 DeepSeek V4.1 缺 A3/A5 image）输出与事实一致。 |
| AC-D0-04 | 缺镜像/缺 checkpoint/无 CI 映射时显示 `—`/待确认/`pending`，不误判就绪。 |
| AC-D0-05 | 字段级状态与 `pending` 列表正确；点击来源链接可跳转 recipe 文件/CI run/PR。 |
| AC-D0-06 | Signals 只基于规则，无 AI/根因断言；空数据不产生虚假 signal。 |
| AC-D0-07 | 模型别名/多版本映射的边界测试通过；无法匹配时显示 unknown。 |

## 11. 依赖与未决

- 阻塞（全部业务输入）：Q-B11 模型名单、Q-B12 required cells（含维度/CI 映射）、Q-B13 流水线与映射、Q-B14 checkpoint、Q-B15 recipe 镜像来源、Q-B16 模块范围、Q-B22 缓存/Inventory、Q-B26 a5 镜像就绪判定、Q-B27 状态判定规则。
- 技术：Q-E9（recipe AST/依赖）、Q-E6（时间口径）、Q-S3（是否 NV 对比）。
- 建议：Day-0 最后实施；先做配置/解析/空状态骨架，等业务输入到位后启用。

## 12. 明确不做

AMD 专用列表/资产；InferenceX；AI 根因分析；自动把所有 recipe 模型纳入；验证列/表/链接；无来源的「已就绪」结论。
