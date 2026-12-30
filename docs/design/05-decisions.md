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

## 6. 2026-12-24 UI 1:1 克隆 AMD Nightly CI（Nightly 页面）

- 用户新标准（根 `AGENTS.md`）：NPU 看板在功能、展示、布局、控件与视觉风格上**完整镜像 AMD SGLang CI 看板**，只有数据/管线是 NPU；用户明确表示「直接照抄 AMD 这个页面都行，不需要发挥」。
- 落地：本地化 AMD 的 UI 栈——Bootstrap 5.3.0 CSS/JS、Bootstrap Icons 1.11.0 CSS + 字体、AMD `style.css`（`web/static/css/amd-style.css`，light-only 适配、移除未用 flatpickr）、本地 Chart.js 4.6.3；页面专属样式 `web/static/css/nightly-ci.css` 取自 AMD Nightly 页内联样式；所有资源本地，无 CDN/外链。
- 公共壳：AMD 同款蓝色 navbar（NPU 等价页签，未来页 disabled + Coming soon）、static-banner、Last Updated（Asia/Shanghai 绝对时间）+ 固定时区徽章、footer、Bootstrap 404；GitHub 下拉与 workflow Actions 链接由快照动态填充（静态 HTML 无外链）。
- 页面结构：`Nightly CI Health` header + 7d/14d + refresh + 3 个 NPU workflow Actions；左 `col-lg-6` Daily Run Overview（line filter / Hide trend / selected-run 徽章 / 6 KPI / 行点击选择 / 槽位 missed-pending / Scheduled 占位）+ Pass Rate Trend（Pass Rate/Duration 切换、Last N days、本地 Chart.js、仅测试线）；右 `col-lg-6` Test Results（run-select / Hardware / Only failed / job 表 / 可展开文件详情 / 日志提示）；全宽 Job Status Matrix（Show passing jobs 与 Only failed 联动、Hardware、线路按钮、符号 + 图例、tooltip、测试数、持续失败徽章、slot coverage）。
- **Daily Run Overview 以「每条 scheduled run 一行」呈现**（日期 rowspan 分组；多槽位线路同一天可有多行），使选中行与「selected-run KPI」描述同一 run；行 Pass Rate 保留 run-based 口径（完成有效 scheduled run 的 `passed/(passed+failed)`；单 run 即 100.0%/0.0%，running 显示 running，cancelled/invalid 显示 `—`）；趋势仍按日聚合 run，Duration = 当日完成有效 run 的 duration 合计（小时）。不修改后端/数据契约。
- 保留的 NPU 数据能力：槽位覆盖（行/占位/矩阵底部，missed 本地时间）、持续失败标记、`log_available`/`log_parsed` 提示、排除 job（采集侧）、测试数 `—` 规则、构建线无测试数且不进趋势、run 详情 404 + Retry、loading/error/empty/degraded、`base_path` 构建。
- 按 AMD 结构移除：旧 line-health cards、旧 warning strip、底部 `How to read this page` 说明区；口径改写入 README、矩阵图例、tooltip 与 warning 文案。AI 报告区（Cause & Fix PRs / CI Monitor Daily Report / CI Failures by PR Author）因上游报告未采集而整体缺省，不伪造。
- 时区切换、Copy as image、Copy/CSV、run 搜索/状态筛选、30d、live GitHub 状态点仍后置；固定展示 Asia/Shanghai。
- 验证：pytest `673 passed, 2 skipped`；Node JS 渲染测试 `42 passed`；真实 3 线路快照 headless Chrome 冒烟 `80/80` 通过，截图 `ui-clone-amd-*.png`、报告 `ui-clone-amd-report.md`（`.superpowers/sdd/2026-12-24-nightly-ci/`，gitignored）。


## 7. 2026-12-24 补充确认（补充确认事项 NQ-01~NQ-21）

> 来源：用户在 `昇腾SGLang-CI看板-需业务确认事项.xlsx` 的「补充确认事项」sheet 填写，并回复了 NQ-05/06 的 required cells 解释、NQ-14 的 A 选择及剩余澄清。编号对应关系：1=NQ-05/06，2=NQ-08/09，3=NQ-14，4=NQ-16，5=NQ-10，6=NQ-12，7=NQ-15。

| 编号 | 确认结论 |
|---|---|
| NQ-01 | AI/报告区（Cause & Fix PRs、CI Monitor Daily Report、CI Failures by PR Author）**暂时不加**；相关页签先不展示，后续等用户方案。 |
| NQ-02 | `npu_image`（release-docker-npu-nightly 构建线）**保留**为 Nightly 第 3 条 NPU 线路。 |
| NQ-03 | Day-0 先把页面做出来；暂时取不到的数据显示为空/待确认，后续业务确认后再补。 |
| NQ-04 | Day-0 状态按建议 v1：14 天窗口；nightly + nightly-pr + pr-test 计入；full 手动单独标注或不计；`shared_only` 指只有共享/通用测试覆盖。 |
| NQ-05/06 | **required cells 直接来自 cookbook recipe 配置**（不再单独向业务要清单）；CI 映射用 job → suite → 模型（recipe cell 的 hw/variant/quant/strategy 作为 cell 维度）；映射不到的显示 `unknown`。 |
| NQ-07 | recipe 缺 A3/A5 镜像**不阻断**就绪判定；显示“recipe 未声明”。 |
| NQ-08/09 | 不做 NPU Model Inventory 卡点；Day-0 只展示 checkpoint 链接（Hugging Face）；不验证下载/可用性；runner 权重缓存不展示；CANN/镜像版本无来源显示 `—`/未接入。 |
| NQ-10 | NPU PR 纳入规则：先用 `label:npu`；open 列表含 draft/bot（带 label npu）；merged 只算已合并；closed 未合并不算 merged；`run-ci-npu-extra` 暂不纳入。 |
| NQ-11 | Upstream PRs 选 A：作为 Merged per Day 的“全部 upstream merge 背景线”，NPU PR 高亮；不另做重复模块。 |
| NQ-12 | NPU PR 历史回填 1 年；merged 按 `merged_at`；open 为当前快照；YTD 按 Asia/Shanghai 1 月 1 日。 |
| NQ-13 | 一个 PR 可属于多个 section；分类规则仍需业务确认，页面先按未分类/pending 展示。 |
| NQ-14 | Coverage 匹配键选 **A（文件路径）**。已知 NPU 303 个注册文件中仅 1 个与 CUDA 同名；页面需同时展示原始 counts/NPU 独有测试并明确标注低可比性，避免误读。 |
| NQ-15 | Coverage headline 主口径 **enabled**；页面只展示 enabled（不展示 registered）；公式按 `NPU 可比 enabled / NVIDIA 可比 enabled`；单位随匹配键。 |
| NQ-16 | Coverage 特殊项：`multimodal_gen` 计入并单列；`full-*` 计入但标 manual；空 suite 多机测试单列 `unknown`，暂不进 headline/gap；v1 不解析 workflow matrix 的实际执行映射。 |
| NQ-17 | Coverage Trends (Last 30 Days)/detail by day 与 Recently Added Tests **本期做**；回填 30/90 天历史并展示。 |
| NQ-18 | NPU-Excluded 规则/清单仍需业务确认；规则未定前页面对应模块显示 pending/空状态，不猜。 |
| NQ-19 | Tier：CUDA/NVIDIA 侧沿用 `base-*`/`stage-*` → core、`extra-*` → extra、JIT/`sgl-kernel` → kernel；NPU 映射表待业务提供，未定前显示 pending。 |
| NQ-20 | 规则长期维护按建议：由 CI/业务 owner 提 PR 修改 `config/*.yml`，记录 version/source，至少一位 owner（具体 owner 待指定）。 |
| NQ-21 | 目标用户是业务；当前目标是把 NPU 看板做成对标 AMD 的看板。 |

### 7.1 仍待业务确认（不阻塞先做页面/空态）

> 2026-12-25 更新：`待业务确认` 现为 P-01~P-10。P-02 已答复（三条 workflow）；新增 P-09 required recipe cells（原表 Day-0 B4）；**P-10 为临时口径：先按有专属 CI 的 13 个模型展示 Day-0，后续仍要业务确认**；P-01/P-03/P-04~P-10 仍待确认。

1. **Day-0 模型名单**（要展示哪些模型/家族/别名）。
2. **Day-0 对接流水线清单**（具体哪几条 workflow；`full-test-npu` 手动是否计入）。
3. **Day-0 checkpoint 清单/来源**（按 NQ-09 可先展示 HF 链接；若有固定清单请业务给）。
4. **NPU PRs 跟踪仓库**（主仓之外是否含 `sgl-kernel-npu` 等）。
5. **PR sections 分类规则**（NQ-13；先未分类/pending）。
6. **NPU-Excluded 清单**（NQ-18；先 pending）。
7. **NPU tier 映射表**（NQ-19；先 pending）。
8. **Day-0 required recipe cells**（P-09 / 原表 Day-0 B4）：模型有多个 recipe 方案时，哪些 recipe/cell 是必须覆盖的（required cell）？是否所有匹配 recipe 的静态 A3/A5 cells 都算 required？4 个未验证 cell 是否计入？`runModes=python` / 动态 cells / 无静态 cells 的 recipe 怎么处理？NQ-05/06 只确认了 required cells 来自 recipe、维度与 job→suite→模型映射，未确认“多个 recipe 时选哪些 cell”。当前实现临时按所有匹配 recipe 的静态 A3/A5 cells 合并（40 个，36 verified），等待 P-09 确认。
9. **Day-0 临时模型名单**（P-10）：用户 2026-12-25 指示先按“有专属 CI 的模型”展示，暂时如此，后续仍要业务确认。临时 13 个模型：DeepSeek-V4 Flash/V4 Pro/V4.1 Flash；GLM-5.3/5.3 Flash/GLM-5 Top64/GLM-5.2；Kimi-K3；Qwen3.6-27B/35B-A3B；Qwen3.5-397B；Qwen3-8B；MoonshotAI Moonlight-16B-A3B。最终以 P-01/P-09 为准。

## 8. 2026-12-25 前端完全对齐 AMD（Option A）

- 用户要求前端页面完全参照 AMD，并选择 **A**：结构/布局/模块/控件/交互/视觉风格 1:1 对齐 AMD 对应页面；只使用 NPU 真实数据；NPU 没数据的位置保留 AMD 槽位并显示空态/pending，不伪造 0。
- 业务待确认（P-01~P-10；P-02 已答；P-10 为临时口径）继续 pending；等答案后填数据。
- 对“AMD 有、NPU 不采集的模块”（含 Nightly AI 报告区、其他 repo/section 占位等）：用户只回复 A；按 lead 建议默认保留 AMD 样式空位/空态，不造数；若用户后续要求省略，再移除。NQ-01 的“不造数据”不变，展示形态从“不展示页签”调整为“保留 AMD 空位”。
- 仍不加入 NVIDIA 流水线；Coverage 的 NVIDIA 对比数据、真实 PR/commit 文本保留。
- 方案与验收：docs/plans/2026-12-25-amd-full-parity.md。

## 9. 2026-12-26 Day-0 NPU PR 归属规则（用户确认）

用户 2026-12-26 确认按推荐方案实现；身份判定保持 `label:npu`：

- **身份**：只认 `label:npu`；`[NPU]`/`[Ascend]` 标题 tag、作者、`deepseek` label、sections 均不用于 NPU PR 身份或模型归属。
- **模型归属**：按 PR 标题的模型名/别名匹配；大小写不敏感，`-`/`_`/空格/点等分隔符归一；允许一个 PR 命中多个模型。
- **base-only 规则**：标题只写 base（如 `deepseek-v4`、`dsv4`、`qwen3.6`）时计入该 base 的全部变体（V4 Flash+Pro；Qwen3.6-27B+35B-A3B），item 标 `match=base`；变体明确时只归对应变体；GLM-5.3 的 `-flash` 只归 Flash（同时点名两者才两边都算）。
- **不做**：`deepseek` 宽 label（636 条中 517 条标题无 DeepSeek，噪音大）；`day0` 指标（2,166 条 NPU PR 标题仅 2 条含 Day 0）；AMD 式 all-PR 分母（当前只抓 `label:npu`，不额外抓非 NPU naming PR）。
- **窗口/范围**：与 NPU PRs 页一致的 1 年（2025-12-26..2026-12-25），merged + open；closed-unmerged 按 NQ-10 排除；`revert` 仅标题 `Revert*` 的 badge，不影响计数。
- **展示**：行显示 `X merged · Y open`，副标题 `N NPU PRs naming it`；detail 列出 PR（标题链接、state、author、日期、base/variant、matched alias、revert）。
- **别名表**：随 13 个临时模型写在 `config/day0_models.yml`（`prs` block）；P-01/P-10 最终确认后由业务/P-08 owner 维护；GLM-5 Top64 标题命中为 0（honest 0）；扩散/未纳入模型（Qwen-Image、Wan、GLM-5.4、Qwen3.8、Qwen4、MiniMax 等）不配置别名、不误归属。
- **真实结果**（2026-12-25 NPU PR 快照；1,547 merged + 619 open）：13 模型计数见 `docs/design/07-day0-pipeline-models.md` §7；81 个 PR 命中多模型；DeepSeek-V4 Flash 66/23、Pro 54/19、V4.1 Flash 30/40，GLM-5.3 12/1、Flash 10/6、Top64 0/0、5.2 14/6，Kimi-K3 39/16，Qwen3.6-27B 11/2、35B 7/2，Qwen3.5 14/2，Qwen3-8B 2/0，Moonlight 3/0（merged/open）。
- 实现：`f0bf340`（`collector/day0/prs.py` + config + page/tests）；P-01/P-10/P-09/P-03 仍 pending。

## 10. 2026-12-26 Day-0 Cookbook 链接与 NPU tests 口径

- **Cookbook 链接**：`recipe.cookbook_url`/`cookbook_urls` 改为 docs.sglang.io cookbook 页面（12/13 模型；Moonlight 无页面显示 `no cookbook page`）；GitHub recipe 文件改放到 `recipe.source_url`/`source_urls`，页面显示为 `Recipe source`（仅匹配到 recipe 的 7 个模型）；顶部通用 Cookbook 按钮保持 `https://docs.sglang.io/cookbook/autoregressive/`。
- **NPU tests 定义**：统计本地 sglang clone `test/registered/npu` 中 `register_npu_ci` 注册的唯一测试文件（181 files/226 regs）加上 `nightly-test-npu.yml` 多机 matrix test_case（16），按测试文件 basename 的模型别名归属（base-only/variant/sibling 规则；扩散/通用/未纳入模型排除）；`scheduled` = 在 3 条 Day0 workflow 的 suite 或多机 matrix 中运行；full/manual 计 `scheduled=false`；已禁用的多机 matrix 用例仍按 matrix 标记 scheduled（页面注明禁用原因）。结果 47 unique files / 49 model-file attributions（43 scheduled / 6 not）；Qwen3-8B 含 `qwen3_ffn_prefetch`；Kimi-K2.6/VL、Qwen3.5-9B、Qwen3-32B/VL、GLM-4.x/5.1/5.4、DeepSeek-V3.2、Wan/Qwen-Image、generic 排除。
- **页面/API**：`model.tests={total,scheduled,not_scheduled,items,available,pending,note,source_commit,root,multi_node_workflow}`；`modules.tests`；`rules.tests`；缺失 clone/tests → `TESTS_SOURCE_MISSING` + pending/null，不造假 0；模型 0 个匹配测试显示真实 0。
- 实现：`6b22e28`（`collector/day0/npu_tests.py` + config/page/tests）；P-01/P-10/P-09/P-03 仍 pending。

## 11. 2026-12-26 看板内容与 AMD 保持一致（用户新增规则）

- 用户要求：现在的看板**内容**（模块、区块、列/行/单元格、标签、badge、计数、明细、空态、数据口径与交互）必须与 AMD 对应页面保持一致，不只是外观/壳层。
- AMD 有的模块/结构必须照搬其内容结构与数据语义；不能因为 NPU 实现更简单而简化/省略/替换（例如 Day-0 的 Submodel × Quant × GPU 矩阵、recipe badge、cell 级 CI/测试数）。
- AMD 更新后需重新审计 NPU 对应页并跟进。
- 允许的 NPU-only 差异：NPU 数据/流水线/硬件命名（A3/A5 对应 MI30x/MI35x）、以及因业务/数据未就绪的诚实 pending/空态；不造假、不加入 NVIDIA 流水线。
- 已知当前内容差距：Day-0 A3/A5 quantization coverage 仍是 Hardware × Quant（Pending 单元格），AMD 为 Submodel × Quant × GPU（Recipe badge + cell 级 CI/测试数）；需要补齐矩阵结构、cell 级 CI 映射/测试数；P-09 只是业务前提，不是唯一缺口。
- 规则已写入根 AGENTS.md（2026-12-26 addendum）。

## 12. 2026-12-26 Day-0 required 临时口径（P-11，用户临时指示）

业务暂无法确认 P-09；用户 2026-12-26 临时指示（已记录到待业务确认表 P-11；正式业务确认仍待 P-09）：

1. **required 先按 模型/子模型 + 硬件规格** 算，不按 AMD 的 `Submodel × Quant × GPU` cell 粒度逐 quant 对齐；同模型同硬件的多个 quant/strategy/nodes cells 合并为一个 required 单元，quant 等作为 recipe 元数据。
2. **A2 不排除**：硬件范围为 A2/A3/A5；当前 13 个临时模型没有 A2 recipe cells，所以当前实际 required 落在 A3/A5；后续模型/recipe 含 A2 时按同规则纳入。
3. **未验证 cells 计入** required，并标 `verified=false`。
4. **允许 No recipe**：6 个无精确 recipe 的模型显示 `No recipe`，不猜 required。
5. **动态 cells / 无静态 cells 的 recipe 排除**，不贡献 required。
6. **前提**：补 multi-node job 的 hardware 归属。Nightly 里多机 job 跑在 CPU controller（`linux-amd64-cpu-4`），`hardware` 目前为 `null`；实际 NPU 节点由 test case 资源映射与 workflow image 决定，当前多机 workflow 全部传 `image_a3`，因此应归为 **A3**；无法归属则显示 `unknown`，不能默认 A3 或计入覆盖。
7. **CI 语义（按 AMD）**：model-dedicated job 决定 pass/fail；shared job 只算 coverage；无 dedicated 的模型显示 `shared_only`（当前 GLM-5.2、Qwen3.6-35B-A3B、Qwen3-8B 属于此类）；required 但无 dedicated → `missing`。
8. 该口径是对 §11 内容一致规则的 **NPU-specific exception**：矩阵仍用 AMD 风格布局/字段，但 Day-0 required/CI 匹配按 `模型 + 硬件`；业务正式确认 P-09 后替换。

### 12.1 实现结果（2026-12-26，P-11；`cca5bda` + `cb06699`）

- **Nightly multi-node hardware 归属**：`config/nightly_ci.yml` 增加 per-line `multi_node_hardware: a3`（仅 `npu_nightly`）；只对无 suite/label 硬件线索的 multi-node job 生效；当前本地快照 199 run jobs + 36 matrix rows → A3；`extra-a-test-npu` 是 CPU aggregator，保持 unknown。
- **dedicated / shared**：`suites` = dedicated，`shared_suites` = coverage only。真实 36 jobs → **22 dedicated / 14 shared**；dedicated pass **20/22 = 90.9%**；**8 passing / 2 failing（DeepSeek-V4 Flash、GLM-5.3）/ 3 shared_only（GLM-5.2、Qwen3.6-35B-A3B、Qwen3-8B）**；shared-only 不再显示 pass rate。
- **矩阵/required（P-11）**：矩阵改为模型/A2-A5 硬件 cells（A2 空、A3/A5；recipe metadata 保留 quant/strategy/nodes/variant/verified）；required = 模型/子模型 + 硬件（DeepSeek-V4 Flash 只取 `flash-official`，Pro 只取 `pro-official`；Pro A5 为 `not_required`/filtered_out）；未验证计入；无 recipe `No recipe`；动态/无静态排除。
- **真实结果**：required units **13**（covered 8 / missing 5 / shared_only 2 / passing 4 / failing 2 / not_required 26）；`summary.required_cells = 13`（provisional，P-09 formal pending）；`required_rule: model_hw_p11`、`required_cells_provisional: true`；P-01/P-09/P-03 仍 pending。
- **状态语义**：required 无 dedicated 且有 shared 覆盖 → `shared_only`（如 GLM-5.2 A3、DeepSeek-V4 Flash A5）；required 且无任何覆盖 → `missing`（5 个 A5/Pro 无覆盖）；有 dedicated + shared → dedicated 决定 pass/fail。此语义替换 §12 第 7 条“required 但无 dedicated → missing”的简单表述。
- **页面**：行显示 required units covered/gaps/shared-only、model job/shared job 计数、failing 提示；detail 改为 A2/A3/A5 hardware matrix（recipe metadata、required、dedicated/shared jobs、cell tests、status）；footnote 记录 P-11/P-09；PRs、NPU tests、cookbook 不变。
- **验证**：全量 **1046 passed, 4 skipped**（含并发 Coverage 未提交编辑的 1 个测试）；Node 68；Day-0 110 passed/1 skipped；Nightly 576 passed/2 skipped；真实 smoke 146/146；fixture 33/33；P-09 22/22。

## 13. 2026-12-28 NPU AI 分析启动（A/B/C/D + Phase 0）

用户确认按 AMD 当前模式（ledger facts + Daily Summary Notes）启动 NPU AI 分析：

- **A**：新建独立 public bot 仓库 li159362/ascend-sglang-ci-bot（<https://github.com/li159362/ascend-sglang-ci-bot>）；issue 与 bot 状态独立，看板仓库保持静态发布。
- **B**：v1 仅覆盖 
ightly-test-npu.yml + 
ightly-pr-test-npu.yml；
elease-docker-npu-nightly.yml、pr-test-npu.yml 后置。
- **C**：agent 暂定 **OpenCode**（headless、只读、prompt 文件驱动；不依赖 Claude Code skill）；保持可替换。
- **D**：临时 owner：**用户 = 业务/规则 owner**；**实现侧 = 工程 owner**；P-08 正式 owner 仍待业务指定。
- **边界**：v1 不做 auto-rerun、不调用 GitHub rerun API、不 dispatch workflow、不给 sglang PR 评论、不 auto-merge；分析器只读日志；只写 bot 自己的 issue（Phase 2）；不修改任何 NPU 流水线。
- **Phase 0 完成**（2026-12-28）：选取真实 scheduled-main 失败（run 52134850847 / job 161209963211，
ightly-test-8-npu-a3 Qwen3-30B-A3B GSM8K 0.85/0.82 < 0.86）；手工 facts/evidence → OpenCode 1.18.30 + deepseek/deepseek-v4-pro 输出合规 JSON（P1、LOW confidence、无 suspect/fix、6 条证据链接、triage）；无发布、无重跑、无流水线改动。报告见 bot repo docs/phase0-poc.md 与 phase0/。
- **Phase 0 缺口**：事实层/历史/证据包需 Phase 1 自动化；需定义 day status 规则；evidence 加 log line anchor；agent stdout 统一 UTF-8；可选文件 previous-summary.md 需空文件/缺省处理。
- **下一步**：Phase 1 做两 workflow 的 facts/ledger 自动采集与测试级解析；Phase 2 接 OpenCode notes + 代码校验 + daily issue（dry-run/manual）；Phase 3 看板填 AMD 三个空位；Phase 4 扩 workflow/可选能力。
- 流程图：docs/design/amd-analysis-flow.png（已注明 AMD 有 auto-rerun，NPU v1 不启用）。

### 13.1 Phase 1 最小 facts/ledger 完成（2026-12-28，bot repo 5e6401/4ce8214）

- 范围：
ightly-test-npu.yml + 
ightly-pr-test-npu.yml；只读 GitHub GET + 日志；无 AI、无 issue、无 rerun/dispatch/流水线改动。
- 实现：
pu_ci_bot/{github,logs,facts,config,cli}.py；test-level parser（过滤 framework/helper 帧、assertion 优先、重试去重、script/infra 分流）；历史 last pass/first fail + compare；tests 8 passed。
- 真实结果：
  - run 52134850847（scheduled main）：4 failed jobs → 4 个 test problem；全部 
ew；R6b87cc72（test_npu_eplb...::test_gsm8k，attempts 2，0.82<0.86）last pass 51972598113（5e7e60ed1a）→ first fail 52134850847（699b344fc7），101 commits；check-all-jobs 排除。
  - run 52254540360（nightly-pr scheduled main）：1 failed job → 1 test problem R645ef31d（test_npu_ascend_backend.py::test_sliding_window...，AttributeError modelslim_cache_layout），new。
- 已知限制：history 以同 job success 视为 test pass（新测试需 Phase 2 校验 test 创建时间）；脚本失败部分只有 generic error（Kimi GPQA）；无 step:line anchor；compare 只列前 20/101 commits；v1 仅 scheduled/main，不含 PR event；无 issue/AI。
- 产物：bot repo phase1/、docs/phase1-facts.md；下一步 Phase 2（OpenCode notes + 代码校验 + daily issue dry-run）。
### 13.2 Phase 2 dry-run 完成（2026-12-28，bot repo 0be996）

- facts → evidence context → OpenCode deepseek/deepseek-v4-pro → 代码校验 → 本地 issue.md；未发布 issue/PR 评论/未 rerun/未改流水线。
- run 52134850847：4 problems；notes 覆盖 4；validation errors=0/warnings=0/downgraded=0/dropped=0；hypothesis 全 LOW；无 suspect/fix；day RED；prompt 首轮 P1 占位 key 已修（改 R ID）重跑 0 dropped。
- 产物 bot repo phase2/dry-run-2026-12-27/、docs/phase2-dry-run.md；tests 16 passed。
- 下一步 Phase 3：dry-run review → daily issue 发布（仅 bot 自己的 issue）→ 看板 exporter + AMD 三个空位；auto-rerun/PR 评论仍不做。
### 13.3 Phase 3 发布/导出/看板（2026-12-28）

- Bot：`publish` CLI + `IssueClient`；只允许写 `li159362/*`，拒绝 `sgl-project/*`；幂等 upsert；无 rerun/dispatch/PR 评论；发布 issue #1（`[CI Monitor] NPU Daily Report - 2026-12-27`）。
- 导出：`ai-report-v1` + `index.json`；dashboard tracked 源 `ai-reports/`；`build_site.py` 复制到 `site/api/nightly-ci/ai-report/`，保证 deploy 后页面有数据。
- Dashboard：`3abac2d` 填 Cause & Fix PRs、CI Monitor Daily Report、CI Failures by PR Author、issue 链接/日期切换、run→report 链接、job Cause/In-flight；`prs:[]`/`authors:[]` 诚实空态；主仓/其他页面未改。
- 模型：用户要求 DeepSeek-V4.1-Flash 火山AI网关；本地无 Volcano provider，free/flash 运行超时；首期 issue 用 `deepseek/deepseek-v4-pro` notes，待配置后替换并 PATCH issue #1。
- 验证：pytest 1082/4；Node 86；真实 AI 卡 smoke 21/21 + 合成 run 映射 21/21。

- **2026-12-29**: 校验器改为允许 suspect evidence 为文字（要求问题 evidence 含 GitHub URL）；publish 只读 GET PR metadata 填 title/author/state；PR #59149（merged, xiedeyantu, LOW）进入 Cause & Fix/PR Author；仍无 fix PR、无 auto-rerun、无 sglang 写入。

- **2026-12-29**: 12/28 UTC report (issue #2) published as **partial** (run 52332886488 in_progress; 3 failed jobs → 3 test problems; fix PR #62322; no suspects; LOW); history bug fixed to use per-problem job bases; partial marker added. Later UTC fix `1fb11e1` was superseded by user final decision: **all display times Beijing (Asia/Shanghai, UTC+8)**, page/report/issue date = Beijing date; `3fb2bdd` implements it; issues re-dated #1=2026-12-28, #2=2026-12-29; run #2521 finished → #2 refreshed to 5 problems.

- **2026-12-29 multi-workflow**: AI analysis now covers both `nightly-test-npu.yml` and `nightly-pr-test-npu.yml` by Beijing day (`cli day`, `day-facts-v1`, `workflows[]`/`runs[]`); backfilled 12/28 (#1: 5 problems incl nightly-pr `R645ef31d`; #59149 withdrawn because Rcd40d610 was already failing from 12/25) and 12/29 (#2: 5 problems, fix #62322); page Daily Report lists workflows.

## 14. 2026-12-29 用户逐项确认的后续范围（非业务项）

- AI：只分析两条测试 workflow 的 scheduled/main；不分析 Docker 镜像线/PR 触发 run；不回填历史；做每小时检查、有变化才分析的自动化（微信/定时先禁用）；evidence-only 打底 + 深度按问题并行补充 + 合并 + 时间线 gate；深度不设硬上限（GitHub job 超时兜底）；AI 卡片补 workflow 过滤 + issue 评论，不补作者 Jobs/Days；本地深度结果先不发布。
- Coverage：card4 改 All Registrations；headline 保持现状（真实覆盖率等 P-06/P-07）。
- Day-0：补 CI image + Cause/Fix；其余业务槽位保持 pending。
- NPU PRs：补 Co-authors/Reviewers/Merged/Updated。
- Nightly：补 run 搜索+状态筛选；不做全量日志回填，不做 30d/Copy/CSV/实时 Status。
- 页面：新增 Summary（AMD 风格，仅现有 4 页数据）；移除 Benchmarks/Docker Images/Runner Health 页签。
- AI 自动化实现：bot `.github/workflows/npu-ci-ai-automation.yml`（schedule 注释禁用；手动 dispatch；secrets 不入库）；`npu_ci_bot/{automation,deep,timeline,opencode_runtime}.py`；详见 bot `docs/ai-automation.md`。

- **2026-12-29 Summary 更精准**：用户选择比 AMD 更准确；Nightly Summary 主数字按 3 条 workflow 最新完成 run 的 job/run 结果聚合（失败 run 不再显示 100%），tests parsed 仅作副指标；7 天点按 job/run 着色；Needs attention 自动展开失败 job。

- **2026-12-30**: Fast/deep split (hourly fast, dispatch-only async deep; separate states; timeline gate/merge; no fast blocking) + fast schedule enabled at `0 * * * *`; bot commits exports to `phase3/export/`; dashboard build fetches them into `ai-reports/` automatically. Live 12/30 report present; deep async run in progress.

- **2026-12-30 Docker Images Phase A**: 用户确认 A（只展示 a3/950 两个总包 manifest）+ CANN 稳定版口径（stable 参与 latest/lag；alpha/beta 单独、不参与）；新增 Docker Images collector/page/API + 快照；required/complete 规则仍 pending；build_site 在 Actions 中自动采集；导航恢复 Docker Images，Summary 保持 4 卡；真实数据见 HANDOFF。
