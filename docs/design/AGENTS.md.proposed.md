# AGENTS.md — 昇腾 SGLang CI 看板

> 给在本仓库工作的 AI coding agent 的“地图 + 红线”，不是项目手册。
> 工作目录（WSL）：`/home/lxb/project/ascend-sglang-ci-dashboard`（Windows：`\\wsl.localhost\Ubuntu-22.04\home\lxb\project\ascend-sglang-ci-dashboard`）。
> 开工顺序：本文件 → `docs/sdd/constitution.md` → `HANDOFF.md` → 当前任务相关的 spec / design / plan。**未读不写。**

## 1. 项目是什么 / 当前阶段

- 目标：为上游 `sgl-project/sglang` 的**昇腾 NPU CI** 做一个可长期维护的静态看板，并用 **NVIDIA 线**做对照；参考 AMD 看板（<https://rocm.github.io/sglang-ci/>）的信息架构与数据口径，不照搬 AMD 数字/规则。
- 本期 4 页：**Nightly CI、Day-0、NPU PRs（原 AMD PRs）、Coverage**；**先做 Nightly CI**（2026-12-24 用户确认），其他三页等业务问题确认后再做。Nightly 已确认线路：NPU `nightly-test-npu`/`nightly-pr-test-npu`/`release-docker-npu-nightly`（独立构建线）+ NV `pr-test`/`nightly-test-nvidia`/`weekly-test-nvidia`。
- 当前阶段：**SDD 设计/澄清阶段**。宪法、项目分析、架构、数据契约、问题清单、4 页 spec（000–004）已有草案；plan、ADR 待补齐并经用户确认。**设计未批准前不写产品代码、不建脚手架、不装依赖**（读文件/核验不算实现）。
- 现状：尚无产品代码/无 git 仓库；技术栈已确认：**A1 静态快照**（Python 采集 + 静态 JSON + 原生多页 + 本地 Chart.js）；代码放当前目录并 `git init`；先本机跑通（当前 `gh` token），生产部署/定时/专用 token 上线前再定；UI 英文。
- 规则继承：不重做 AMD 看板调研；不重开已确认决策（见 `HANDOFF.md` 与宪法 §7）。

## 2. 范围与非目标

**范围**
- 只采上游 `sgl-project/sglang` 的 NPU CI + NVIDIA 对照线；不包含 `Ascend/sglang` fork、PyTorch/vLLM 等其他仓库。
- 4 页 + 全站公共能力（导航、静态快照/更新时间提示、时区、空/错/降级状态、404、本地化静态资源等，按 `docs/specs/000-platform/spec.md`）。
- 数据来源：GitHub Actions runs/jobs、job 日志、artifact、上游仓库文件（测试登记、recipe、workflow 配置）。

**非目标（本期不做，不要“顺手”加）**
- AI/失败分析：AI Analysis/Fix、AI Review、失败根因聚类、cause/fix、suspect PR comments、CI Monitor Daily Report、CI Failures by PR Author、`Analyze failure report` 等**全部本期不做**（`Q-B2`）；只留最小扩展位，不实现（`Q-E11`）。
- 其他 AMD 页面：Summary、Benchmarks、Docker Images、Runner Health、AITER、Mono、MILES、AMD Bot、SGLang Info、ROCm Versions、Upstream CI 等，除非用户明确纳入（`Q-S1`）。
- 功能清单是调研交付物：**主表保持 12 列，不新增列/表/链接**（宪法 §1/§7、`HANDOFF.md` §4）；不修改已交付清单，除非用户确认。
- 不修改上游仓库、AMD 本地镜像、三个参考项目（只读）。

## 3. SDD 工作流门禁（硬性）

完整流程与退出条件见 `docs/sdd/constitution.md` §2，不得跳步：

```text
0 现状核验 → 1 需求规格 → 2 澄清冻结 → 3 技术方案 → 4 任务拆解 → 5 TDD 实现 → 6 测试评审 → 7 验收交接
```

- **设计未批准，不写产品代码**（含脚手架、依赖安装）；**spec 未冻结，不写实现细节**；技术选型等阻塞决策先问用户。
- **不臆造业务规则**：不确定的规则/口径/名单/来源一律进 `docs/design/03-open-questions.md`，由用户/业务确认后才能实现。未确认前，页面/JSON 用 `pending`/`null`/「待确认」，不显示猜测值。
- 顺序：spec（目标/非目标、FR、AC、数据来源、边界情况）→ plan/tasks（可独立验收、带 FR/AC 追踪与写入范围）→ TDD（测试先于实现）。
- **偏离规格即缺陷**：发现规格不可行或需改口径，先停下更新 spec 并取得确认，不得“先写了再说”。
- 评审：作者与评审者分离；独立评审 0 Critical、High 有方案；评审记录归档。具体评审方式/强度按 `Q-P2`。
- 一次只做一个范围；跨范围/跨目录改动先更新 spec/plan 并获确认。

## 4. 文档索引与权威顺序

| 文档 | 用途 |
|---|---|
| `docs/sdd/constitution.md` | 项目宪法：SDD 门禁、数据红线、DoD（工程规则最高） |
| `docs/design/README.md` | 设计文档索引、阅读顺序与当前阶段 |
| `docs/design/00-project-analysis.md` | 现状、4 页范围、数据源核验、风险、实施顺序 |
| `docs/design/01-architecture.md` | 方案对比、推荐架构 A1、目录、采集/页面/测试/里程碑、ADR |
| `docs/design/02-data-contracts.md` | **数据字段唯一权威**（JSON schema、值语义、状态枚举） |
| `docs/design/03-open-questions.md` | **开放决策唯一入口**（Q 编号、选项、建议、影响） |
| `docs/specs/**/spec.md` | 「做什么/验收什么」：FR/AC（Draft → Frozen v1.0） |
| `docs/plans/**/plan.md`、`tasks.md` | plan 与任务拆分（spec 冻结后建） |
| `docs/adr/` | 架构决策记录（选型后建） |
| `docs/design/data-verification.md` | 数据/源码核验证据（独立核验；未落盘时以 `00` §4 为准） |
| `docs/design/agents-md-research.md` | 本 AGENTS 的调研与取舍 |
| `HANDOFF.md` / `NEXT_SESSION_PROMPT.md` | 当前状态与已确认决策 / 新 session 启动提示 |
| 根目录调研材料 | 功能清单 xlsx/md、需业务确认事项 xlsx、调研报告、Coverage 样例；历史版本仅参考 |
| AMD 参考 | 线上 <https://rocm.github.io/sglang-ci/>；本地镜像 `/mnt/d/project/dashboard-mirror/sglang-ci`；本地站 `http://127.0.0.1:8899/sglang-ci/` |

- 冲突时：**用户最新明确指令 > `AGENTS.md` > 已批准 spec > design 文档 > 代码/注释**（宪法 §3）；无法判断时停下提问，不自行取舍。
- 本文件只放稳定规则；状态/数字放 `HANDOFF.md`；口径细节放 `02-data-contracts.md` 与 spec；不互相复制。

## 5. 技术栈与命令（A1 已确认，2026-12-24）

- **已确认**：A1 静态快照站——Python 采集器（本地缓存/历史工作库）→ 静态 JSON（`site/api/**`）→ 静态多页 HTML + 原生 ES Modules + 自托管 Chart.js（无后端、无 Node 构建）。代码放当前目录并 `git init`；先本机跑通；UI 英文（文档中文）。
- 若未来改选 A2/B：目录/命令与架构文档需同步重写；数据契约与口径红线不变。
- 当前设计约束（未确认部分以 Q 为准）：前端资源本地化、不依赖外网 CDN（`Q-E8`）；规则放 `config/` 配置化；数据契约/schema 校验；测试先于实现；token 不入库。

```bash
# 方案 A1 示例（命令以 plan 为准；仓库尚无这些文件/命令，不要假设可直接运行）
python3 -m venv .venv && source .venv/bin/activate
pip install -e .                                  # 依赖/包管理待定（Q-E9）
python3 -m collector.cli collect coverage --help  # 入口/子命令见 plan
python3 -m pytest -q                              # 测试框架/目录见 plan
python3 -m http.server 8000 --directory site       # 本地预览构建产物
```

- plan/tasks 完成后，把本节替换为**真实可执行的精确命令**（安装、采集、测试、契约校验、预览/发布）；不要编造或声称未运行的命令通过。
- 当前无构建/lint/测试配置；文档阶段不得声称有测试/构建结果。

## 6. 目录地图与写入边界

> 目标布局见 `docs/design/01-architecture.md` §3.2（草案；待 Q-E1/E2 确认）。当前可能尚未创建；不要为“看起来完整”先造空文件。

| 路径 | 放什么 | 写入规则 |
|---|---|---|
| `docs/sdd/` | 宪法、工程规则 | 改宪法需用户确认；不塞业务细节 |
| `docs/specs/` | 各页 spec（做什么/FR/AC） | 实现前冻结；实现不偏离 |
| `docs/design/` | 分析、架构、契约、问题清单、调研/核验 | 数据字段以 `02-data-contracts.md` 为准；问题进 03 |
| `docs/plans/`、`docs/adr/` | plan/tasks、架构决策 | spec 冻结后写；决策变更回写 |
| `config/` | excluded/tier、Nightly 线路/事件、Day-0 模型/cells、PR 规则、app 配置 | **业务规则只在此配置，不硬编码**；未配置则 `pending`，不猜 |
| `collector/` | 采集、解析、规则、聚合，产出 JSON | 数据只在此生成；不写页面展示逻辑 |
| `web/` | 页面源（模板/CSS/JS/自托管 vendor） | 只读 `site/api/**`；不重算指标、不硬编码数据/规则 |
| `site/` | 构建/发布物（HTML + static + api/*.json） | 生成物，不手改；发布前 schema 校验/原子替换 |
| `data/` | 运行缓存、历史工作库、日志缓存（gitignore） | 不提交大日志/缓存；失败不清空已有成功快照 |
| `tests/` | fixtures、unit、contract、e2e | 解析/契约/规则测试；fixture 真实脱敏；单测不访问真 GitHub |
| `scripts/` | 构建、发布、本地预览、校验脚本 | 不替代正式采集路径 |
| `.github/workflows/` | 采集定时、发布 | 按 Q-E2/Q-E4/Q-E7 确认；密钥用 secrets/env |

**边界**
- 数据只从上游 GitHub Actions / 日志 / artifact / 仓库文件采集；不修改上游、AMD 本地镜像、参考项目（`gitcode-ci-analyzer`、`ci-analysis-skills`、`ascend-ci-analyzer`，只读）。
- 生成物与源码分离；不手工编辑 `site/api/**` 或 `data/` 快照；不把 JSON 当原始数据源。
- 不提交 token、cookie、私有地址、个人凭据；`.env`/secrets 不入库、不入日志/JSON。
- 多 agent 并行：按任务写入范围工作，不碰他人正在写的文件；共享文件（`AGENTS.md`、`HANDOFF.md`、契约/spec）改动前先确认。
- 需要越界 → 先更新 spec/plan 并获用户确认。

## 7. 数据契约与红线

- **JSON 不是数据源**：源是 GitHub Actions runs/jobs、job 日志、artifact、上游仓库文件；采集器按“源 → 解析 → JSON”生成，页面只读 JSON；数据必须可追溯到原始来源。字段唯一权威是 `docs/design/02-data-contracts.md`。
- **不造假、不填空**：缺数据显示 `—` / `未知` / `待接入` / `待确认`（JSON `null` + warning），不用 0、旧值、AMD 值或估算值顶替；推断值必须显式标「推断版·待确认」且默认不参与正式口径。缺失≠失败；404/未发布/采集失败/真实失败要分开显示。
- **规则未定不计算**：excluded/tier/headline/模型名单/PR sections 等未确认时输出 `pending`/`null`（Coverage 按模块 `rules.<module>.status=pending`），页面显示「规则待业务确认，暂不计算」，不显示 0 或猜测数字。
- **唯一计算方**：派生指标（通过率、gap、覆盖率、计数）只在采集/聚合层算一次并写入 JSON；页面不重算、不各自定义公式；一个事实只有一个权威来源。
- **计数单位**：字段名自带单位：`_files`（唯一文件数）、`_registrations`（登记条数）、`_runs`、`_jobs`、`_tests`；不能混用。Coverage headline 用 registered 还是 enabled 待 `Q-B6`；页面写明分子/分母/单位/是否含 excluded。
- **时间**：存储统一 UTC ISO 8601（带 `Z`/时区）；页面按显示时区格式化；**按天聚合时区待 `Q-E6` 确认**（建议 `Asia/Shanghai`），JSON 标明 `timezone`；跨天 run 归属/「今天是否在跑」按此口径；不默认本地时区。
- **Coverage 口径**：默认指**测试登记覆盖**（`register_*_ci` 与 NVIDIA 对比），不是代码覆盖率；`coverage-collection-npu`/OBS 是代码覆盖，不能与登记覆盖混用。`disabled`（登记自身禁用）≠ `excluded`（NPU 主动不比，不算缺口）≠ `gap`（可比但未启用）；`AMD-Excluded` 不算 gap。
- **NPU Gap**：`NPU Gap = NPU 可比 NVIDIA 测试 − 有 enabled register_npu_ci 的测试`（已确认，不再讨论公式）；“可比”依赖 `Q-B4`~`Q-B8` 的规则/计数；未确认前不出正式 gap。
- **NPU ≠ AMD**：AMD 的 excluded/tier/PR section/数字只能作候选或对照，必须标来源；不能直接当 NPU 结论（宪法 §4.3）。
- **Day-0**：Recipe 已存在（Cookbook JSX，`hw=a3/a5`），不是从零开始；NPU runner 已有模型权重缓存，**模型下载/预热不是 Day-0 卡点**（HANDOFF）。但模型名单/映射仍缺：`ci-model-inventory` 当前只做 CUDA，`list_stage_models.py --backend npu` 仅 5 个 model id，NPU inventory 不能直接支撑 Day-0（`Q-B11`~`Q-B13`）。Recipe image/checkpoint 是文档/产物就绪信息，不等于 CI 实际镜像/权重或 CI 通过（`Q-B15`）。
- **AI**：本期不生成、不展示任何 AI 分析结论；只做最小扩展位，不实现（`Q-B2`、`Q-E11`）；不要接入模型/分析服务。
- **静态快照**：页面标明「静态快照」与更新时间；`degraded`/warnings 显示提示条并保留已有数据；徽章 good/warn/bad/running/unknown/not_scheduled/missed 按契约，今天在跑不得用昨日结果误判。

## 8. 已知坑（动手前先看）

| # | 坑 | 正确处理 |
|---|---|---|
| 1 | GitHub job 日志需 token（匿名 403）；日志下载慢（单 job 可达数 MB） | 只读 token 走环境变量/secrets；不入库/入日志/入页面；本地开发可用 `gh auth token`，生产用专用只读 token（`Q-E5`）；按 run/job 缓存，只拉需要解析的 job |
| 2 | 日志/artifact 只保留约 90 天，过期补不回来（runs/jobs 元数据更久） | 尽早启动采集与持久化；缺历史标「未知/未开始」，不编趋势；回填范围按 plan/Q-B3/Q-B20 |
| 3 | nightly 工作流可被 PR 临时触发（PR 分支可给 `nightly-test-npu.yml` 加 `pull_request` 触发器），也可被手动触发 | 不能只按 workflow 名当定时 nightly；`pull_request` 触发的 run 排除出健康度/趋势（或标 `ad_hoc_pr` 审计）；`workflow_dispatch` 按 `Q-B1`；按 `event` 过滤 |
| 4 | job 名有嵌套/前缀、矩阵后缀与分区（如 `nightly-test-2-npu-a3 (0)`），多机还有 case；job 显示名≠suite | 按设计中的 `collector/nightly_ci/normalize.py` 规则（架构 §4.3）归一：去前缀、拆分区/多机 case；分区聚合 fail 优先、测试数去重；父子/重复 job 不重复计数 |
| 5 | 空 suite / 多机测试：空 suite 里含 multi-node 用例，文件自身 `disabled`，但 nightly matrix 会按路径直接执行；registry 视角会误判 | 区分「registry 视角」与「workflow 实际执行」；不能直接按 disabled/未覆盖算；单独处理并标注（`Q-B7`/`Q-B8`、R10） |
| 6 | job 未执行/日志缺 Test Summary/TIMINGS/空日志/截断；失败日志格式未完全核验 | `tests_passed/tests_total` 置 `null`，页面 `—`，不记 0%；不除零；解析失败记 `warnings`/`log_missing`；用真实失败日志补 fixture |
| 7 | Test Summary/TIMINGS 是上游当前日志行为，会变；无 junit | 复用上游 `ci_utils` 格式做 golden/回归；`schema_version` + 解析告警；上游变更先补样本再改解析器；不硬编码数字/文件列表 |
| 8 | workflow 显示名会改、state 会变；日程/漏跑不能靠猜 | 以 workflow **path** 识别并过滤 `state=active`；cron 从配置/YAML 解析；区分 `not_scheduled`（本就不跑）/`missed`（应跑未跑）/`unknown`（无日程）；`coverage_mode`/`full-test-npu`/`coverage-collection-npu` 等特殊 run 默认排除（`Q-B1`） |
| 9 | NPU PRs：Search API 单查询 ≤1000 条、约 30 req/min；`NPU` 标题模糊匹配不是最终口径 | 按月/周分桶分页、退避重试；只把纳入规则命中的 PR 写入；默认只主仓，多仓/规则待 `Q-B17`~`Q-B20`；`merged_at` 非空才算 merged |
| 10 | AMD 规则与页面不可照抄 | NPU 需要自己的 excluded/tier/job 分类/PR sections；AMD Coverage headline=registered 与 footnote=enabled 不一致，不要复刻（`Q-B4`~`Q-B7`） |
| 11 | 凭据与上游内容安全 | token 不入库/日志/JSON；日志原文只作文本转义展示，不渲染 HTML；外链 `rel=noopener`；不引入第三方脚本/外网 CDN |
| 12 | GitHub `actions/workflows` API 列表不等于当前 workflow：返回 217 条（含已删旧 workflow），仓库 main 只有 140 个 yml；reusable 模板 `_npu-pr-test-stage`/`_npu-single-node-test-stage` 显示 `disabled_manually` 却仍被执行 | 以**仓库文件 + runs** 为准；不按 API 列表/state 过滤掉实际执行的 workflow；workflow 以 path 识别 |
| 13 | 日志解析陷阱：`Begin (i/n)` 分母是文件数−1（30 个测试为 `0/29`…`29/29`）；`Test Summary` 分母是文件数；TIMINGS 与 Test Summary 数量可能不一致；`exit code 137` 多为 SIGKILL（超时/OOM） | 用 Test Summary 取 `tests_passed/total`，用 TIMINGS 取文件级；两者不一致保留并记 warning；`Begin` 只作辅助；137 只作事实展示，不称断言失败、不做 AI 归因 |
| 14 | Nightly 当前近期 12 次 scheduled 全部 failure；`nightly-pr-test-npu` 最新 scheduled 与最新任意 event 结论不同；PR 试跑 28 条 vs schedule 12 条（14 天内）；`nightly-pr`/`nv_pr` 每天 2 次 run；奇偶日/星期轮换/`job_filter` 条件 job；跨天 run | 健康度/趋势默认只用 `event=schedule`；`latest` 默认最新 scheduled 有效 run（`Q-B24`）；PR 试跑默认排除；失败页清晰展示 job/文件级失败与链接，不做根因（`Q-B25`）；按 run 槽位模型，条件 job 不判 missing、跨天 run 算 running（`Q-B28`） |
| 15 | Day-0 的「NPU runner 已有权重缓存、Model Inventory 不是卡点」无法从仓库验证：`list_stage_models --backend npu` = 32 suites / 5 models（含 `FP16/BF16` 误识别）/ 0 runner labels / 32 unmapped / 331 未解析；`ci-model-inventory` 只跑 cuda | 不把缓存/inventory 当已验证事实；页面不宣称「权重缓存已就绪」；需缓存维护方确认（`Q-B22`）；model inventory 不能直接当 Day-0 名单 |
| 16 | Coverage 同一份 JSON 的 total 与 breakdown 可能不同源：旧 mirror backend 358 vs suite/folder 354；当前 362 注册条数 vs 306 唯一文件（285 个有 enabled）；**约 303 个含 `register_npu_ci` 的文件中仅 1 个同时含 `register_cuda_ci`**，按文件路径算 gap 会严重失真 | 以明细重算为准、与 backend_summary 交叉校验；不一致标 `degraded` 不发布（`Q-B23`）；注册条数/唯一文件数按 `Q-B6`/`Q-B7` 单位展示；匹配键未定（`Q-B8`）前不出 gap/%，不按文件路径硬算 |
| 17 | 日志成本/稳定性实测：单 job 1.8–3.9MB、下载可约 4 分钟；整 run zip 4.27MB/84s 中断且非合法 zip；匿名 403 | 默认 job 级日志 + 缓存 + 限并发/退避；run zip 仅作实验并校验完整性；回填限制天数分批（`Q-B3`/`Q-E13`）；页面只展示预计算/链接，不实时拉日志 |

## 9. 需要向用户确认的事项

**开放决策唯一入口：`docs/design/03-open-questions.md`**（含选项、建议、影响；按编号回复即可）。未确认前按“不做/不写死/pending”处理。

- `Q-S1` 四页范围；`Q-S2` 每页 MVP 还是全模块；`Q-S3` NVIDIA 对照线保留在哪些页；`Q-S4` 命名（NPU PRs / NPU-Excluded）；`Q-S5` 全站公共功能。
- `Q-E1` 技术栈/前端形态（A1/A2/B）；`Q-E2` 代码位置与是否 `git init`/远程；`Q-E3` 部署与访问范围；`Q-E4` 采集运行方式与刷新 SLA；`Q-E5` GitHub token；`Q-E6` 时区；`Q-E7` 历史/快照持久化；`Q-E8` 离线/浏览器；`Q-E9` 采集依赖（Python/Node）；`Q-E10` UI 语言；`Q-E11` AI 扩展点。
- `Q-B1` Nightly 线路与事件；`Q-B2` AI/失败分析范围（当前全部不做）；`Q-B3` 窗口/回填/解析深度；`Q-B24` event/latest；`Q-B25` 失败展示深度；`Q-B28` 期望日程模型；`Q-E13` 日志策略。
- `Q-B4`~`Q-B8` Coverage：excluded、tier、headline/单位、特殊项（multimodal_gen/full-*/空 suite）、**Q-B8 可比匹配键**；`Q-B9`/`Q-B10` 趋势与 Recently Added（可选，Q-B9 单选）；`Q-B23` total/明细权威与一致性；`Q-E12` 取数方式。
- `Q-B11`~`Q-B16` Day-0：模型名单、required cells（含维度/CI 映射）、CI 映射、checkpoint、recipe 镜像、模块范围；`Q-B22` 缓存/inventory；`Q-B26` a5/recipe 镜像就绪判定；`Q-B27` 状态判定规则。
- `Q-B17`~`Q-B20` NPU PRs：仓库、纳入规则、sections、口径/回填（含 Q-B20 的「Upstream PRs」模块定义）；`Q-B21` 规则维护责任。
- **与本文件直接相关**：`Q-P1` 是否采纳本草案作为根 `AGENTS.md`（建议 Q-E1 确定后落盘替换）及是否加嵌套；`Q-P2` SDD/评审方式（独立 subagent + 用户验收）；`Q-P3` 首个页面与验收形式。

## 10. 完成声明与验证证据

- 一切完成声明必须有证据：命令 + 关键输出（或测试报告、构建产物、页面访问结果/截图、文件行号）；无证据即视为未完成。无法验证时写「未验证/阻塞原因」，不能只说“应该可以”。
- 按 DoD（宪法 §6）：spec 已冻结且 FR/AC 可追踪；阻塞问题已确认或明确延后；测试先写并通过（含边界/错误/空数据）；schema 校验通过、计数自洽；页面在真实数据上可运行且空/错/降级可验证；独立评审 0 Critical；变更/决策/已知问题写入文档与 `HANDOFF.md`。
- 这里的「验证证据」是**工程测试/验收证据**，不是产品功能；功能清单仍保持 12 列、不新增列/表/链接（宪法 §1/§7）。
- 收尾前：确认未越界改文件；更新 `HANDOFF.md` 当前状态；新坑记入 `HANDOFF.md` 或设计文档；稳定规则才改本文件。

## 11. 维护本文件

- 只写“无法从仓库推断、且每次会话都需要”的规则；业务细节、数字、进度放 `HANDOFF.md` 与 `docs/`，这里只链接。目标 100–180 行；超出先删过期项。
- 触发更新：重复踩同一坑、评审反复提同一意见、范围/口径/技术栈/阶段变化、上游关键行为变化。
- 本文件的采纳/修改与 `HANDOFF.md`、数据口径的修改需用户确认（`Q-P1`）；嵌套 `AGENTS.md` 待代码落地后按需创建（计划见 `docs/design/agents-md-research.md`）。
