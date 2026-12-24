# AGENTS.md 调研与本项目草案说明

> 日期：2026-12-23  
> 交付物：本报告 + 根 `AGENTS.md` 草案 [`AGENTS.md.proposed.md`](./AGENTS.md.proposed.md)（163 行，建议即用稿；采纳见 `Q-P1`）。  
> 约束：遵守项目 SDD（[项目宪法](../sdd/constitution.md)）；本报告只读参考外部资料与本地样例，不修改它们；**未覆盖现有根 [`AGENTS.md`](../../AGENTS.md)**，采纳前现有根文件继续有效。  
> 说明：本报告写作期间项目设计文档并行落盘；以最终落盘文件为准（写作时 `00`–`04`、`constitution`、4 页 spec 已存在，`plans`/`adr`/核验文档待落盘）。

---

## 0. 结论摘要（TL;DR）

**好的 AGENTS.md 不是项目手册，而是“路由 + 红线 + 不可推断信息”。** 它回答 6 个问题：这是什么项目/现在到哪一步、做什么与不做什么、开工必须走什么门禁、数据怎么才算对、哪里会踩坑、不确定时去哪里问。

本项目建议：

1. **尺寸**：根 `AGENTS.md` 目标 **100–180 行**（本草案 163 行）。Anthropic 文档建议单文件 <200 行；Codex 合并上限 32 KiB；我们远低于上限。超过 180 行先删过期项或拆到 `docs/`，不要把 `HANDOFF.md`、调研报告、业务规则复制进来。
2. **定位**：根文件只放“无法从仓库推断、且每次会话都需要知道”的内容：范围红线、SDD 门禁、文档地图、精确命令、目录写入边界、数据口径红线、已知坑、待确认事项、完成证据要求。目录树科普、技术栈介绍、业务功能清单、历史数字、字段级 schema 都留在 `docs/` 或 `HANDOFF.md`。
3. **结构**（11 个分节，已落在草案；10 个核心 + 维护）：项目/阶段 → 范围与非目标 → SDD 门禁 → 文档索引与权威顺序 → 技术栈与命令 → 目录与写入边界 → 数据契约与红线 → 已知坑 → 待确认事项 → 完成声明与验证证据（+ 维护规则）。
4. **技术栈未定**：草案按推荐方案 A1（Python 采集 + 静态 JSON + 静态页面）给命令示例，并明确标 **待 Q-E1 确认**（代码位置/运行见 `Q-E2`、`Q-E4`）。全部设计决策统一使用 `Q-S/Q-B/Q-E/Q-P` 编号，不另设别名。
5. **权威分层**：`AGENTS.md`（长期规则） / `docs/sdd/constitution.md`（工程最高规则） / `docs/specs/`（做什么、AC） / `docs/design/01-architecture.md` + `02-data-contracts.md`（怎么做、字段唯一权威） / `docs/design/03-open-questions.md`（开放决策唯一入口） / `HANDOFF.md`（当前状态与已确认决策）。**冲突时：用户最新明确指令 > AGENTS.md > 已批准 spec > design 文档 > 代码/注释**（宪法 §3）。
6. **SDD 门禁直接对齐宪法**：草案采用宪法的 8 阶段（0 现状核验 → 7 验收交接），写死“设计未批准不写产品代码（含脚手架/依赖）”“spec 未冻结不写实现细节”“不臆造业务规则”“偏离规格即缺陷”“完成必须有证据”。不再另起一套 6 阶段流程。
7. **嵌套 AGENTS.md**：现在**只维护根文件**；等 `collector/`、`web/` 有真实代码且出现“只有本目录才需要的命令/坑”后，各建一份 <100 行的追加规则（`docs/`、`tests/` 暂不需要）。与 `Q-P1` 的建议一致；不要现在造空文件。
8. **关键红线**：JSON 不是数据源、不造假/缺数据显 `—`/未知、规则未定 `pending` 不算 0、唯一计算方、计数单位不混用、UTC 存储 + 时区待 `Q-E6`、NPU Gap 公式已定但 excluded/tier/计数待 `Q-B4`~`Q-B8`、Coverage 是测试登记覆盖不是代码覆盖、NPU≠AMD、Day-0 关键事实（recipe 已有、权重缓存已有）、AI/失败分析本期不做、功能清单保持 12 列不新增列/表/链接。
9. **AGENTS 是上下文，不是强制配置**：Claude/Codex 文档都强调它只是上下文。真正的硬约束要落到测试、schema 校验、fixture/golden、CI 和用户验收上；AGENTS 只负责让 agent 不猜、不越界、不重复踩坑。
10. **已知坑**：草案收录 11 类，包含 GitHub 日志需 token 且只留约 90 天、nightly 可被 PR 临时触发、job 嵌套/分区/多节点/空 suite、日志格式漂移、workflow 按 path 识别、Search API 1000 条上限、`coverage_mode`/`coverage-collection-npu` 特殊 run、AMD headline/footnote 不一致、recipe 镜像缺失等。

**一句话**：根文件让人（和 agent）先看“边界与口径”，再看“代码”；能自动发现的不要写，会反复踩的才写，细节一律链接。

---

## 1. 调研方法与来源选择

- **公开来源**：选官方规范/官方文档（agents.md、OpenAI Codex、Anthropic Claude Code）、一项大样本实践分析（GitHub 2,500+ 仓库）、一篇实证论文（ETH Zurich，arXiv:2602.11988）及一篇实践者综述（Addy Osmani），另看一个真实开源项目（Apache Airflow）的 `AGENTS.md` 作为落地样例。
- **本地样例**：只读分析三个参考项目：
  - `/home/lxb/project/gitcode-ci-analyzer/docs/AGENTS.md`
  - `/home/lxb/project/ci-analysis-skills/AGENTS.md`
  - `/home/lxb/project/ascend-ci-analyzer/CLAUDE.md`
- **项目材料**：现有根 `AGENTS.md`、`HANDOFF.md`、`NEXT_SESSION_PROMPT.md`、功能清单（xlsx/md）、需业务确认事项 xlsx、技术详版/需求评审版调研报告，以及本轮并行落盘的 `docs/sdd/constitution.md`、`docs/design/00`–`03`、`docs/specs/000`–`004`。
- **来源局限（避免误读）**：
  - GitHub 的 2,500+ 样本分析主要针对 `.github/agents/*.md` **自定义 agent persona**（带 frontmatter），不是根 `AGENTS.md`；可借鉴“命令前置、边界、具体技术栈”，**不要照搬 persona/frontmatter**。
  - ETH Zurich 论文测的是“上下文文件”对任务成功率/成本的影响；结论是“通常不提升成功率、平均增加 >20% 成本；概览类内容无用；对非标准做法有用”，不是“AGENTS.md 无用论”。它支持“只写不可推断信息”，不支持“不写”。
  - 厂商文档（OpenAI/Anthropic）同时适用其自家工具与 `AGENTS.md` 兼容场景；本项目使用的 DSH 也按 `AGENTS.md` 读取，规则可迁移。具体嵌套加载顺序因工具而异（见 §2.1）。

---

## 2. 公开来源要点

### 2.1 AGENTS.md 官方（[agents.md](https://agents.md/)）

- 定位：**“README for agents”**——给 coding agent 的专用、可预测入口；与 README 互补，而不是替代 README。
- 无必填字段、无 schema，就是普通 Markdown；流行章节：项目概览、构建/测试命令、代码风格、测试说明、安全考虑。
- **嵌套**：子目录放 `AGENTS.md`，agent 自动读取目录树中最近的一份；**closest wins**；用户聊天指令覆盖一切。
- 生态：60k+ 公开项目；OpenAI Codex、Google Jules、Cursor、Aider、Amp、Copilot、Zed、Warp 等均支持。
- **对本项目的启示**：
  - 根文件负责跨目录的“硬规则”和文档索引；子目录文件只追加本地命令/坑。
  - “closest wins”意味着**嵌套文件可能覆盖根规则**；关键红线（范围、不造假、安全）应留在根文件，并明确嵌套只补充、不削弱；避免在子目录出现与根冲突的指令。
  - 不要把 README 内容搬进来；已有 `HANDOFF.md`、设计文档等继续作为细节来源。

### 2.2 OpenAI Codex 文档（[AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md)、[Customization](https://learn.chatgpt.com/docs/customization/overview)）

- **“Keep it small.”** 只放每次都要遵守的规则：构建/测试命令、评审期望、仓库约定、目录级说明。
- 发现机制：全局 `~/.codex/AGENTS.md` + 项目从根走到当前目录；每层最多取一个文件；从根到当前目录合并（后者覆盖前者）；默认合并上限 **32 KiB**。
- 与其他层分工：`AGENTS.md` = 持久项目指导；memories = 本地经验；skills = 可复用流程；MCP = 外部系统；subagents = 分工。
- 更新触发：重复犯错、读太多文档（需要路由指引）、重复的 PR 反馈；应当让 agent 在纠正后更新文件；并配对 hooks/linter/typechecker 等基础设施。
- **启示**：
  - 根文件应包含“文档路由”（先读哪个、细节在哪），减少 agent 乱翻；我们的 §4 文档索引即此作用。
  - 多步流程（如整页 SDD 设计模板）放 `docs/`/spec，不塞根文件；根文件只给门禁与入口。
  - 32 KiB 上限提醒：不要把 xlsx 内容、数据字段、历史全部搬进来。

### 2.3 Anthropic Claude Code 文档（[Memory](https://code.claude.com/docs/en/memory)）

- **目标 <200 行/文件**；更长会占用上下文、降低遵循度；多步流程/只对部分代码有用的规则，移到 skills 或 path-scoped rules。
- 指令要**具体、可验证**：“用 2 空格缩进”优于“格式要规范”；“提交前跑 `npm test`”优于“测试你的改动”。
- 结构：按 markdown 标题分组、列表化；定期审计过期/冲突指令（`/doctor prompt-audit` 可查旧模型指令、失效引用、互相矛盾）。
- 明确“**CLAUDE.md/AGENTS.md 是上下文，不是强制配置**”；必须阻止的动作要用 hook/测试等机制。Claude 也支持读取仓库 `AGENTS.md`（有 `CLAUDE.md` 时的优先级见文档）。
- **启示**：
  - 本草案控制到 163 行；把“必须永不发生”的事（造假、改上游、提交 token、未批准写产品代码）既写进 AGENTS，也落到测试/评审/CI 与用户确认。
  - 命令必须精确可跑；Q-E1 未定前明确标注“示例、不可假设可运行”，不制造假精确。
  - 定期做一次 AGENTS/HANDOFF/契约的一致性审计，删除过期项。

### 2.4 GitHub 博客：2,500+ 仓库分析（[How to write a great agents.md](https://github.blog/ai-and-ml/github-copilot/how-to-write-a-great-agents-md-lessons-from-over-2500-repositories/)）

- 最大失败模式是**模糊**：“You are a helpful coding assistant” 无效；要具体角色/任务/边界。
- 有效做法：
  - **命令前置**，带 flags，不只写工具名；
  - 用真实代码示例展示风格，胜过大段解释；
  - **三层边界**：Always do / Ask first / Never do；
  - 写清技术栈与版本；
  - 覆盖 6 个核心区域：commands、testing、project structure、code style、git workflow、boundaries。
- **注意**：该文分析的是 Copilot custom agents（`.github/agents/*.md`），强调 persona/frontmatter；根 `AGENTS.md` 不需要 persona，也不一定有 frontmatter。
- **启示**：
  - 草案把命令放 §5、把边界写成“范围/非目标/写入边界/红线”、把“待确认”单列，符合“可执行 + 边界清晰”的有效模式。
  - 不写“你是一个乐于助人的助手”；写“不要做 AI 分析、不要改上游、不要新增列/表/链接”。

### 2.5 实证研究与实践者综述（[arXiv:2602.11988](https://arxiv.org/abs/2602.11988)、[Addy Osmani: Stop Using /init for AGENTS.md](https://addyosmani.com/blog/agents-md/)）

- 论文结论（v3 摘要）：提供上下文文件**通常不提升任务成功率**，平均**增加 >20% 推理成本**；该现象跨模型、跨 agent、对 LLM 生成与开发者提交的文件都成立；指令本身会被遵循，但**仓库概览类内容没有帮助**；上下文文件对“说明非标准编码实践”有用。建议部署前严格评估。
- Addy 的实践解读：
  - `/init` 自动生成的文件主要复述 agent 自己能发现的目录/技术栈/概览，冗余且可能增加成本；
  - 应写“**不可发现的信息**”：非默认工具（`uv` vs `pip`）、反直觉陷阱、不能删的遗留目录、必须遵守的非标准约定；
  - 把 AGENTS.md 当作“**尚未修复的代码库摩擦清单**”，而不是永久配置；上层是路由，下层是按需加载的 skill/persona；
  - 层级化：根文件是协议/路由，目录级文件按需提供局部上下文；
  - 维护/腐烂：文件会过期；需要 owner 与维护机制；先修代码/加测试/lint，再考虑加规则。
- **启示**：
  - 不写“项目使用 Python/静态站”这类可由仓库发现的事实；把“**数据口径**（JSON 不是源、Gap 公式、计数单位、时区待定、缺失语义）”和“**已知坑**（90 天、PR 触发 nightly、空 suite、recipe 镜像缺失）”写进去，这些正是不可推断且反复咬人的信息。
  - 不把 4 页功能清单、字段 schema、业务规则细节塞进根文件；它们已有权威文档。
  - 把 AGENTS 当作“反馈回路”：每次重复解释/重复评审意见，先判断是代码/测试/文档问题还是 AGENTS 缺失。
  - 成本视角：本项目 4 页、团队小，维护一个 160 行左右的根文件是值得的；但不应再复制出第二本“业务手册”。

### 2.6 开源示例：Apache Airflow `AGENTS.md`（[apache/airflow/AGENTS.md](https://github.com/apache/airflow/blob/main/AGENTS.md)）

- 结构清晰：`Naming` → `Environment Setup` → `Commands`（命令前置、含 flags、部分自动生成）→ `Repository Structure` → `Architecture Boundaries` → `Security Model` → `Coding Standards` → `Testing Standards` → `Boundaries`（Ask first / Never）→ `References`。
- 可借鉴：
  - 命令与“禁止直接跑 pytest”等硬规则放在前面；
  - 明确“Ask first / Never”三层边界（大型跨包重构、新依赖、破坏性迁移、提交 secrets、手改生成文件、破坏性 git 操作）；
  - 用“权威引用链接”代替复制细节（安全模型、贡献文档）。
- 不适合照搬：
  - Airflow 是大型 monorepo，文件很长；本项目 4 页、尚无代码，不能照抄其规模与工具链（`breeze`/`uv`/prek/Helm 等）。
  - 它的“persona/角色”不是必需；根文件保持“规则+路由”即可。

### 2.7 共性总结：写什么、不写什么、推荐结构、常见反模式

**应该写（本项目对应）**

1. 项目一句话与当前阶段（含“设计/澄清阶段、不写产品代码”）。
2. 范围与非目标（4 页、只上游、无 fork、AI/失败分析不做、其他页不做）。
3. 开工门禁与用户确认点（SDD 8 阶段、设计未批准不写代码、不确定先问）。
4. 文档地图与权威顺序（宪法/spec/design/contracts/questions/HANDOFF 各管什么）。
5. 精确命令与“当前没有哪些命令”（Q-E1 未定则明确标示例）。
6. 目录所有权与写入边界（谁生成数据、谁能重算、什么不能手改）。
7. 不可推断的数据口径与红线（JSON 不是源、缺失语义、计数单位、时区、Gap 公式、NPU≠AMD）。
8. 已知坑（真实踩过/核验过的，不写泛泛而谈的“注意质量”）。
9. 待确认事项入口（Q 清单/唯一入口；未确认时不猜）。
10. 完成定义与验证证据要求（命令输出、测试、schema、页面访问、评审）。

**不应该写**

1. agent 能通过 `ls`/读 README 自动发现的目录树、技术栈科普、模块逐个介绍。
2. 大段业务功能清单/逐页 UI 描述/字段级 schema（放 `docs/`、`HANDOFF.md`、契约）。
3. 易变的数字、日期、run id、快照统计（放 `HANDOFF.md` 或数据文件；AGENTS 只写口径与例子）。
4. 与现有权威文档重复且可能漂移的规则（重复定义字段、重复 Q 选项、重复设计模板）。
5. 泛泛的“写好代码/注意质量/遵循最佳实践”、无地址的“相关文档”、无法执行的命令。
6. 把“验证证据”与产品功能混在一起，或给功能清单新增列/表/链接（本项目明确禁止，见宪法 §1/§7）。
7. 密钥/私有地址/个人 token；把 AGENTS 当作安全边界（它只是上下文）。

**推荐结构（与草案一致）**

`项目/阶段 → 范围与非目标 → SDD 门禁 → 文档索引 → 技术栈与命令 → 目录与写入边界 → 数据契约/红线 → 已知坑 → 待确认事项 → 完成与证据 → 维护`。

**常见反模式**

| 反模式 | 后果 | 本项目对策 |
|---|---|---|
| 用 `/init` 生成一大篇概览 | 冗余、成本升、锚定旧结构 | 手写不可推断信息；概览留在 README/HANDOFF |
| 模糊指令（“注意质量”） | 不可执行、不可验证 | 写具体命令/路径/枚举/门禁；红线可测试 |
| 项目手册化（业务规则、目录树、字段全搬） | 过长、漂移、降低遵循度 | 根文件 <180 行；细节链接到 docs/契约 |
| 重复维护（AGENTS/HANDOFF/设计三份口径） | 冲突、过时 | 每类事实只放一个权威处；AGENTS 只链接 |
| 嵌套文件覆盖根红线 | 局部“合理”但违反全局 | 红线留根；嵌套只追加；不建空文件 |
| 规则不落地（只写不做） | 每次仍靠人提醒 | 测试/schema/fixture/评审/CI 承载硬约束 |
| 一次任务写一条规则 | 文件膨胀 | 只沉淀“会重复、非可发现、跨会话”的规则 |
| 包含 secrets / 私有地址 | 泄露 | 只写环境变量名/机制，不写值 |
| 用 AGENTS 当安全/审批装置 | 无法阻止越界 | 用户确认、评审、hook/CI、权限分离 |
| 命令不精确/不可运行 | agent 执行失败或产生假证据 | Q-E1 前标注示例；可运行后才写“精确命令” |

---

## 3. 本地样例分析（只读参考）

> 以下文件均未修改；路径为 WSL 绝对路径。行号为阅读时定位。

### 3.1 `gitcode-ci-analyzer/docs/AGENTS.md`（181 行）

**最值得借鉴**

- **“不可变架构契约”**：技术栈、分层、唯一计算方（`collector` 只落原始字段、`metrics` 唯一算账方、`detect`/`diagnose` 分工），并写明“违反 = 同一数字出现两个值，阻塞级缺陷”（§1，L15–24）。本项目的对应版本是“唯一计算方 + 规则未定不计算 + 数据契约唯一权威”。
- **数据契约铁律**（§2，L31–46）：时间单位/时区、缺数据显 `-`、采集失败不推进游标、对账、任务分类规则由表驱动、路由父作业不计入统计、范围过滤条件统一函数等——都是不可推断、需要每次知道的真规则。
- **目录所有权与单一写者**（§3，L50–75；§6.1，L107–112）：明确“哪个包做什么、禁止做什么、跨包=越界”；多 agent 并行按目录分权。本项目可缩放为“目录→职责/写入规则表 + 并行不碰他人文件”。
- **已知坑表**（§8，L168–181）：每条“坑 → 必须怎么做”，而不是泛泛提醒。这是 AGENTS 最值钱的部分之一。
- **收工回写**（§5，L89–99）：新坑写 DEV-LOG、契约/口径变更更新 AGENTS+蓝图，解决“跨会话丢上下文”。
- **安全红线**（§7，L158–165）：PAT 不入库/日志；302 剥离 token；401 即停等。本项目对应 token 不入库/日志/JSON、secrets、日志文本转义。
- **角色分工/交接协议**（§6）：适合“全 agent 开发、多角色并行”的较大项目；本项目可只保留“作者/评审分离 + 文件写入边界”。

**不要照搬**

- **9 角色矩阵 + 交接协议表**（L114–154）对 4 页看板过重；本项目尚未进入多角色并行开发，先按 `Q-P2`（独立 subagent + 用户验收）即可。
- **Go/SQLite/PTY/302/CDN 签名/PAT 权限等实现细节**，与当前技术栈（待 `Q-E1`）无关；写进 AGENTS 会造成锚定与噪声。
- **181 行里大量业务 DDL/配置/规则细节**（如 `job_kind_rules`、`collector` 配置位）依赖蓝图；本项目已有 `docs/design/02-data-contracts.md`，根 AGENTS 不应复制字段。
- 它把“契约/分工/口径/安全/流程”全放在 AGENTS；本项目已有 **宪法 + 设计 + spec** 分层，AGENTS 应只做入口与红线摘要，不重复全文。

### 3.2 `ci-analysis-skills/AGENTS.md`（146 行）

**最值得借鉴**

- **诚实说明“本仓库没有构建/lint/类型检查/包管理”**，然后给**真实使用**的校验命令（L27–44）——避免 agent 假装跑不存在的命令；这正是我们“Q-E1 前标注示例、不产生假证据”的先例。
- **可操作的测试/冒烟命令**：统一 unittest 套件、单测文件、`--limit N` 冒烟产出 `.smoke-N` 后缀且不污染正式数据（L46–63）。本项目应在 `plan` 里定义等价的 fixture/冒烟与“不污染正式快照”规则。
- **单一数据源 + 手工修改回流权威源 + 废弃数据源清理**（L112–115）；本项目对应“JSON 是派生、不是源；配置/字段唯一权威”。
- **异常处理铁律**（L135–136）：异常必须停下、告知用户、给修复方式，绝不静默跳过/用旧数据伪装成功。本项目采集器要求“部分失败降级、不写空快照、可观测”，AGENTS 可写“失败不得静默/不得伪装”。
- **数据口径改动前先与用户确认**（L112）——与项目 SDD/`Q` 流程一致。
- **DEV-LOG**（L137–139）：坑记倒序、可复用的进 SKILL/AGENTS；可作为本项目“踩坑沉淀”的参考（见 §7）。
- **报告后数据筛查**（L140–144）：明确列出 12 个必需文件与缺失时如何告知；本项目有契约测试/数据审计，可借鉴其“缺什么、怎么补”的显式检查。

**不要照搬**

- **大段 Python 代码风格/日志格式/Playwright/多线程规范**（L75–108）适合“脚本集合”项目；本项目是看板，代码规范应等待 `plan`/linter，根文件不展开。
- **7 个 skill 的清单/认证/CodeArts/OBS/Playwright 细节**（L11–25、L121–134）与昇腾 CI 看板无关；只借鉴单源、异常、验证、DEV-LOG 的**模式**。
- **具体脚本路径/12 个文件清单**是该项目事实，不能复制到本项目。
- 其 AGENTS 较长（146 行）且没有 `docs/` 分层入口；本项目有宪法/设计文档，根文件不应承担代码风格手册。

### 3.3 `ascend-ci-analyzer/CLAUDE.md`（240 行）

**最值得借鉴**

- **SDD 式阶段流程**（L49–78）：理解现状 → 设计文档 → 多 Agent 评审 → 测试设计 → 开发实现 → 验收；每阶段有准入/退出证据，状态机 + “完成声明必须有证据”（L78）。
- **设计文档模板**（L95–125）：需求/现有实现/方案/影响分析/测试策略；并要求同步 `database-schema.md`、`design.md` API 表、`frontend-design.md`——对应本项目“spec/architecture/data-contracts 同步”，且“不得在多个文档重复定义表/API”。
- **测试先于实现 + 测试分层 + 完备性清单**（L154–175）：正常/边界/错误/幂等/级联/并发；本项目架构 §7 也有对应分层（unit/contract/integration/e2e/真实冒烟/数据审计）。
- **评审：作者与评审分离、≥3 独立 agent、0 Critical + High 有方案、评审记录归档、主 agent 汇总判定**（L133–152）。本项目 `Q-P2` 已建议“独立 subagent + 用户验收”；可把“作者/评审分离、0 Critical、High 有方案、记录归档”保留，数量按变更分级（不建议 240 行项目照抄 ≥3 的硬性要求）。
- **验收检查清单**（L209–225）与“本地启动验证/healthz”证据；本项目 DoD 对应 spec/AC/测试/schema/页面/评审/文档/HANDOFF。
- **“改前端必须 `make restart`”**（L47）是典型“不可推断的本地坑”，值得在本项目 `web/` 嵌套 AGENTS 出现后记录类似命令（如“改 `web/` 后必须重建 `site/` 才能预览”）。
- **技术栈/命令块放在前面**（L27–47）：可执行、具体；本项目 `Q-E1` 确定后照此格式补精确命令。

**不要照搬**

- **Go/Vue/Pinia/PTY/opencode/AI analysis/单二进制/systemd** 等实现细节与当前项目无关（尤其 AI 分析本期明确不做）。
- **240 行 + 5 个治理文档**规模过大；本项目用宪法（107 行）+ 3 份设计 + spec 已足够，根 AGENTS 必须短。
- **“≥3 独立 Agent 评审”对所有改动硬性**：本项目体量小、文档/调研多，应按 `Q-P2` 分级；强制 3 个会拖慢 docs-only 任务。
- **`CLAUDE.md` 命名/`docs/designs/`、`docs/specs/` 结构**：本项目已采用 `AGENTS.md` + `docs/design/`、`docs/specs/`、`docs/plans/`、`docs/adr/`，不要改回 CLAUDE.md。
- 其“AI 原生治理/会话/PTY”相关规则属于该产品能力；本项目 AI 只留最小扩展位。

### 3.4 三个样例的共性

- 都把“**不可推断的契约/口径/坑**”放在最显眼处，而不是目录树或功能列表；
- 都强调**单一数据源/唯一计算方**与“缺数据不猜”；
- 都有**收工回写**机制（AGENTS/DEV-LOG/HANDOFF），承认跨会话会丢上下文；
- 都要求**完成有证据**；
- 但都不同程度地“长”：大项目可以把业务细节写进 AGENTS，本项目应把细节留在 docs/契约，根文件只留“入口 + 红线 + 坑”。

---

## 4. 本项目应写入的「不可推断信息」清单

> 判断标准：**能否仅靠读仓库自行发现？** 能 → 不写；跨会话每次都需要且无法推断 → 写；只对某目录/多步流程有用 → 放 docs/或嵌套 AGENTS。

### 4.1 范围红线（已确认/待确认）

| 事实 | 依据 | 在草案中的处理 |
|---|---|---|
| 只做上游 `sgl-project/sglang` NPU CI + NVIDIA 对照；不含 `Ascend/sglang` fork、PyTorch/vLLM 等 | [HANDOFF.md](../../HANDOFF.md#L18-L24)、[宪法 §1](../sdd/constitution.md#L7-L20)、[技术详版](../../昇腾SGLang-CI看板调研报告-最终版-技术详版.md#L6) | §2 范围/非目标 |
| 本期 4 页：Nightly CI、Day-0、NPU PRs（原 AMD PRs）、Coverage；`Q-S1` 待最终确认 | 任务输入、[00-project-analysis §3.1](./00-project-analysis.md#L41-L48)、[03 Q-S1](./03-open-questions.md#L31-L35) | §1/§2；`Q-S1` |
| 其他 AMD 页面（Summary/Benchmarks/Docker/Runner/AITER/Mono/MILES/AMD Bot 等）本期不做 | [宪法 §1](../sdd/constitution.md#L13-L16)、[00 §3.3](./00-project-analysis.md#L110-L115) | §2 非目标 |
| **AI/失败分析本期全部不做**（AI Analysis/Fix、AI Review、失败聚类、cause/fix、suspect comments、CI Monitor Daily Report、CI Failures by PR Author、`Analyze failure report`）；只留最小扩展位 | [宪法 §1/§4/§7](../sdd/constitution.md#L13-L16)、[03 Q-B2](./03-open-questions.md#L78-L87)、[00 §3.2](./00-project-analysis.md#L68-L84) | §2/§7；`Q-B2`、`Q-E11` |
| 功能清单是调研交付物：主表保持 12 列，**不新增列/表/链接**；已交付清单不修改；不重做 AMD 调研 | [HANDOFF §4.1](../../HANDOFF.md#L59-L90)、[宪法 §1/§7](../sdd/constitution.md#L17-L20)、[现有根 AGENTS](../../AGENTS.md#L14-L19) | §2/§10（按任务要求不在根文件展开该限制的细节，统一指向宪法） |
| 不修改上游、AMD 本地镜像、三个参考项目 | 任务输入、[00 §2](./00-project-analysis.md#L29-L36) | §6 边界 |

### 4.2 SDD 门禁（工程规则）

- 阶段：`0 现状核验 → 1 需求规格 → 2 澄清冻结 → 3 技术方案 → 4 任务拆解 → 5 TDD 实现 → 6 测试评审 → 7 验收交接`（[宪法 §2](../sdd/constitution.md#L22-L47)）。
- 硬规则：设计未批准不写产品代码（含脚手架、依赖安装）；spec 未冻结不写实现细节；业务规则不臆造；偏离规格即缺陷；完成声明必须有证据（[宪法 §2](../sdd/constitution.md#L41-L47)）。
- 评审：作者/评审分离，0 Critical、High 有方案，记录归档；具体方式按 `Q-P2`（独立 subagent + 用户验收，[03 Q-P2](./03-open-questions.md#L317-L321)）。
- 真相源/优先级：用户最新指令 > AGENTS.md > 已批准 spec > design 文档 > 代码/注释（[宪法 §3](../sdd/constitution.md#L49-L58)）。
- 这些属于“每次会话都要知道、无法从代码推断”的流程约束，必须进根 AGENTS；但设计模板、FR/AC 细则留在 spec，不复制。

### 4.3 数据口径与红线

| 口径/事实 | 依据 | 草案位置 |
|---|---|---|
| **JSON 不是数据源**；源是 GitHub Actions runs/jobs、日志、artifact、上游仓库文件；数据可追溯 | [宪法 §4.1](../sdd/constitution.md#L60-L63)、[02 §1.3](./02-data-contracts.md#L40-L45)、[根调研报告](../../昇腾SGLang-CI看板调研报告-最终版-技术详版.md#L53-L58) | §7 |
| 不造假/不填空：缺数据 `—`/未知/待接入/待确认（JSON `null`+warning）；不用 0/旧值/AMD 值/估算顶替；推断值标「推断版·待确认」 | [宪法 §4.2](../sdd/constitution.md#L63)、[02 §1.3/§6.3](./02-data-contracts.md#L40-L45) | §7 |
| 规则未定不计算：按模块 `rules.<module>.status=pending`、`null`，页面显示「规则待业务确认，暂不计算」 | [02 §1.3](./02-data-contracts.md#L42-L43)、[02 §6.3](./02-data-contracts.md#L508-L516) | §7 |
| 唯一计算方：派生指标只在采集/聚合层算一次；页面不重算/不另定公式（[架构原则 3](./01-architecture.md#L6-L14)） | 架构 §1、宪法 §4 | §7 |
| 计数单位：`_files` / `_registrations` / `_runs` / `_jobs` / `_tests`；不能混用；字段名含单位 | [宪法 §4.4](../sdd/constitution.md#L65)、[02 §1.3](./02-data-contracts.md#L44) | §7 |
| 时间：存储 UTC ISO 8601；按天聚合时区 `Q-E6`（建议 Asia/Shanghai）；页面显示时区按 `Q-E6`；JSON 标 `timezone` | [宪法 §4.5](../sdd/constitution.md#L66)、[02 §1.2](./02-data-contracts.md#L34-L38)、[03 Q-E6](./03-open-questions.md#L267-L274) | §7 |
| Coverage=测试登记覆盖；`coverage-collection-npu`/OBS 是代码覆盖，不能混用 | [00 §4.1](./00-project-analysis.md#L121-L135)、[03 Q-B7](./03-open-questions.md#L122-L134) | §7 |
| `disabled`（登记禁用）≠ `excluded`（NPU 主动不比，不算缺口）≠ `gap`（可比未启用）；`AMD-Excluded` 不算 gap | [宪法 §4.7](../sdd/constitution.md#L68-L71)、[HANDOFF §4.3](../../HANDOFF.md#L155-L161) | §7 |
| NPU Gap 公式：`NPU 可比 NVIDIA 测试 − 有 enabled register_npu_ci 的测试`（已确认）；可比集合/计数/excluded/tier 待 `Q-B4`~`Q-B8` | [HANDOFF §4.2](../../HANDOFF.md#L101-L105)、[宪法 §4.6](../sdd/constitution.md#L67)、[03 Q-B4~B8](./03-open-questions.md#L97-L144) | §7 |
| NPU≠AMD：AMD 的 excluded/tier/sections/数字不能当 NPU 结论；必须标来源 | [宪法 §4.3](../sdd/constitution.md#L64)、[00 §4.1/§4.4](./00-project-analysis.md#L133) | §7/§8 |
| Day-0：recipe 已存在（Cookbook JSX，`hw=a3/a5`），不是从零；NPU runner 已有权重缓存，**模型下载/预热**不是卡点；但模型名单/映射仍缺（`ci-model-inventory` 只做 CUDA、`list_stage_models.py --backend npu` 仅 5 个 model id，inventory 不能直接支撑 Day-0）；recipe image/checkpoint 是文档/产物就绪信息，不等于 CI 实际使用或通过 | [HANDOFF §4.2](../../HANDOFF.md#L94-L110)、[00 §4.3](./00-project-analysis.md#L167-L176)、[03 Q-B11~B16](./03-open-questions.md#L159-L199) | §7 |
| 静态快照：页面标「静态快照」/更新时间；degraded/warnings 提示并保留数据；徽章按契约 | [宪法 §4.8](../sdd/constitution.md#L72)、[02 §6.2/§6.3](./02-data-contracts.md#L494-L516)、[平台 spec FR-PLAT-02/04/05/06](../specs/000-platform/spec.md#L36-L41) | §7 |
| 前端资源本地化、不依赖外网 CDN；日志文本转义、外链安全属性 | [宪法 §5](../sdd/constitution.md#L80-L84)、[00 §4.5](./00-project-analysis.md#L196)、[平台 spec FR-PLAT-08/09](../specs/000-platform/spec.md#L42-L43) | §5/§7/§8 |
| 规则配置化：excluded/tier/线路/模型/PR 规则放 `config/`，不硬编码；未配置出 `pending` | [架构原则 2](./01-architecture.md#L9)、[架构 §3.2](./01-architecture.md#L95-L101)、[03 Q-B21](./03-open-questions.md#L226-L230) | §6/§7 |

### 4.4 已知坑（本次核验/调研得到，非泛泛提醒）

| 坑 | 证据/来源 | 草案处理 |
|---|---|---|
| GitHub job 日志需 token（匿名 403）；日志下载慢（单 job ~3.9MB），整 run 更大 | [技术详版 §3.1/附录 A](../../昇腾SGLang-CI看板调研报告-最终版-技术详版.md#L53-L58)、[00 §4.2/§4.5](./00-project-analysis.md#L156-L165)、[03 Q-B3](./03-open-questions.md#L89-L95) | §8-1/§8-2；`Q-E5` |
| 日志/artifact 只留约 90 天，过期不可回填；runs/jobs 元数据更久 | [技术详版 §6](../../昇腾SGLang-CI看板调研报告-最终版-技术详版.md#L120-L127)、[00 §4.5/§7 R4](./00-project-analysis.md#L192-L197) | §8-2 |
| nightly 可被 PR 临时触发：PR 分支可给 `nightly-test-npu.yml` 加 `pull_request` 触发器（实例 run `51296256365`，head `3eead413`） | [00 §4.2](./00-project-analysis.md#L162)、[03 Q-B1](./03-open-questions.md#L68-L76) | §8-3；`Q-B1` |
| job 名有嵌套/前缀、矩阵后缀、分区 `suite (n)`、多机 case；job 显示名≠suite | [00 §4.2](./00-project-analysis.md#L153-L155)、[架构 §4.3](./01-architecture.md#L232-L236)、[02 §3.2/§3.5](./02-data-contracts.md#L244-L259) | §8-4 |
| 空 suite 含 multi-node 测试：文件自身 `disabled`，但 nightly matrix 按路径执行；直接按 registry 会把实际在跑的用例算 disabled/未覆盖 | [00 §4.1](./00-project-analysis.md#L128-L131)、[03 Q-B7](./03-open-questions.md#L122-L134) | §8-5；`Q-B7`/`Q-B8` |
| 无 Test Summary/TIMINGS、空/截断日志；失败日志格式未完全核验 | [00 §4.2](./00-project-analysis.md#L156-L161)、[架构 §4.3](./01-architecture.md#L227-L236) | §8-6/§8-7 |
| Test Summary/TIMINGS 是上游当前行为，会变；无 junit；不硬编码数字/文件列表 | [技术详版 §6 R2](../../昇腾SGLang-CI看板调研报告-最终版-技术详版.md#L123)、[00 §7 R2](./00-project-analysis.md#L228) | §8-7 |
| workflow 显示名会改、state 会变；按 path 识别、过滤 active；cron 从配置/YAML；区分未排程/漏跑 | [技术详版 §6 R3](../../昇腾SGLang-CI看板调研报告-最终版-技术详版.md#L124)、[02 §3.4](./02-data-contracts.md#L294-L299) | §8-8 |
| `coverage_mode`、`coverage-collection-npu`、`full-test-npu`、`release-docker-*` 等特殊 run 不能混入健康度/登记覆盖 | [技术详版 §6](../../昇腾SGLang-CI看板调研报告-最终版-技术详版.md#L125)、[00 §4.1/§4.2](./00-project-analysis.md#L146-L149) | §8-8；`Q-B1` |
| NPU PRs：Search API 单查询 ≤1000 条、约 30 req/min；`NPU` 标题模糊匹配不是最终口径 | [00 §4.4](./00-project-analysis.md#L180-L190)、[03 Q-B18](./03-open-questions.md#L207-L213) | §8-9；`Q-B17`~`Q-B20` |
| AMD Coverage headline=registered 与 footnote=enabled 不一致，不能复刻 | [HANDOFF §4.3](../../HANDOFF.md#L148-L152)、[00 §4.1](./00-project-analysis.md#L134)、[03 Q-B6](./03-open-questions.md#L113-L120) | §8-10；`Q-B6` |
| recipe 镜像缺失（如 DeepSeek-V4.1 有 A3/A5 cells 但无镜像）；不能把 CI 默认镜像冒充 recipe 镜像 | [00 §4.3](./00-project-analysis.md#L169-L172)、[03 Q-B15](./03-open-questions.md#L185-L193)、[02 §4.2](./02-data-contracts.md#L364-L378) | §7/§8；`Q-B15` |
| 个人 `gh` token 仅开发核验，生产需专用只读 token；token 不入库/日志/JSON | [00 §4.5](./00-project-analysis.md#L194)、[宪法 §5](../sdd/constitution.md#L83-L84) | §6/§8-11；`Q-E5` |

> 说明：nightly 被 PR 触发、job 嵌套/分区/空 suite 三项，本次任务输入明确要求纳入；其中 PR 触发、空 suite 在 `00-project-analysis.md` 有实测依据。job 嵌套/分区的具体归一化规则还需在 `plan` 中固化（`Q-B1`/`Q-B7` 相关）。

### 4.5 环境与参考

- 工作目录：WSL `/home/lxb/project/ascend-sglang-ci-dashboard`（Windows UNC 路径见草案头）；当前无产品代码、无 git 仓库（[00 §2](./00-project-analysis.md#L20-L37)）。
- AMD 参考：线上 <https://rocm.github.io/sglang-ci/>；本地镜像 `/mnt/d/project/dashboard-mirror/sglang-ci`（Windows `D:\project\dashboard-mirror\sglang-ci`）；本地站 `http://127.0.0.1:8899/sglang-ci/`（[HANDOFF §3](../../HANDOFF.md#L41-L57)）。
- 三个本地样例只读；不修改 `gitcode-ci-analyzer`、`ci-analysis-skills`、`ascend-ci-analyzer`（本报告已遵守）。
- `gh` 已登录可用于开发核验，但生产 token 待 `Q-E5`；本地 sglang 稀疏克隆在 `C:\Users\lxb\.dsh\tmp\sglang-src`，不应作为项目依赖路径（[00 §2](./00-project-analysis.md#L33)）。

### 4.6 不应写进根 AGENTS 的内容（已拆到别处）

- 逐页功能清单、模块效果、AMD 做法（根目录 xlsx/md + [00 §3](./00-project-analysis.md#L50-L108)）。
- 字段级 JSON schema、枚举、缺失语义实现细节（[02-data-contracts](./02-data-contracts.md)）。
- 设计模板、架构方案对比、ADRs 全文（[01-architecture](./01-architecture.md)、[宪法](../sdd/constitution.md)）。
- Q 的完整选项/建议/影响（[03-open-questions](./03-open-questions.md)）；根文件只列编号与一句话。
- 历史数字/run id/快照统计（`HANDOFF.md` 或数据；AGENTS 最多写“例子”，不写易变统计）。
- 研究证据/命令记录（`docs/design/data-verification.md`，在编；本报告）。
- 多个参考项目的实现细节（仅本报告 §3 分析；不复制进根文件）。

---

## 5. 应拆到 `docs/` 的部分与嵌套 `AGENTS.md` 计划

### 5.1 文档权威分层（避免重复）

| 内容 | 归属 | 权威性/说明 |
|---|---|---|
| 长期规则、范围红线、SDD 摘要、文档路由、已知坑入口、Q 索引 | 根 `AGENTS.md` | 每次会话读；<180 行；不复制细节 |
| SDD 流程与门禁、数据红线、DoD、工程原则 | `docs/sdd/constitution.md` | 工程最高规则；修改需用户确认 |
| 现状核验、范围拆解、页面模块、风险、实施顺序 | `docs/design/00-project-analysis.md` | 分析与证据的入口；与 spec/design 联动 |
| 方案选型、目录、采集/页面/测试/里程碑、ADR 索引 | `docs/design/01-architecture.md` | “怎么做”的总体设计；选型后落 ADR |
| JSON schema、字段语义、单位、状态枚举、文件路径 | `docs/design/02-data-contracts.md` | **字段唯一权威**；其他文档只引用 |
| 开放问题、选项、建议、影响、阻塞级别 | `docs/design/03-open-questions.md` | **开放决策唯一入口**；回答后同步 spec/design |
| 需求（FR/AC、非目标、边界） | `docs/specs/**/spec.md` | “做什么/验收什么”；Draft → Frozen v1.0 |
| 任务拆解、写入范围、FR/AC 追踪 | `docs/plans/**/plan.md`、`tasks.md` | spec 冻结后建 |
| 架构决策记录 | `docs/adr/` | 选型/重大变更后建 |
| 数据/源码核验证据 | `docs/design/data-verification.md` | 可复现证据；在编 |
| 当前状态、已确认决策、下一步 | `HANDOFF.md` | 阶段变化/决策后更新；AGENTS 不复制 |
| 新 session 启动提示 | `NEXT_SESSION_PROMPT.md` | 指向 HANDOFF；不重复规则 |
| 踩坑记录 | 现已分散在 `HANDOFF.md` 与设计文档“已知坑”；**建议**后续可建 `docs/dev-log.md`（倒序：现象/根因/修复/教训） | 目前未建，不阻塞；是否建见 §8 |
| 调研/需求交付物 | 根目录 xlsx/md、调研报告、样例 | 只读参考；功能清单 12 列不变 |

**原则**：每个事实只在一个地方定义，其余地方链接；AGENTS 不做“第二份契约”。`docs/design/02-data-contracts.md` 是字段权威，`03-open-questions.md` 是开放问题权威，`docs/specs` 是“做什么”的权威，`constitution` 是工程规则权威。

### 5.2 嵌套 `AGENTS.md` 计划

| 位置 | 何时建 | 写什么 | 不写什么/约束 |
|---|---|---|---|
| 根 `AGENTS.md` | 现在（本草案；`Q-P1` 确认后落盘） | 上述 11 节（含维护）；全局范围/门禁/红线/坑/Q 入口 | 业务细节、字段、数字、完整目录树 |
| `collector/AGENTS.md` | `collector/` 有真实代码与稳定命令后（建议 M1 平台/采集基础后） | 本目录精确命令（如单模块采集/解析测试）、fixture/golden 约定、token/缓存/重试/降级规则、job 归一化/空 suite 边界、禁止写页面逻辑 | 不复述根红线；不写字段全表（引 02）；不写业务规则（引 config/）；<100 行 |
| `web/AGENTS.md` | `web/` 页面骨架与构建脚本稳定后 | 页面构建/预览/冒烟命令、只读 `site/api` 约定、empty/degraded/404/时区显示/本地资源/可访问性检查、禁止前端重算或硬编码 | 不复述根红线；不写 schema（引 02）；不写数据生成；<100 行 |
| `docs/AGENTS.md` | 不建议建 | 文档规则已在根 + 宪法 + 附录；文档写作模板/评审在宪法/plan | 避免重复与漂移 |
| `tests/AGENTS.md` | 不建议单独建；若 fixture 规则复杂，可并入 `collector/` 或 `tests/README` | fixture 来源、脱敏、命名、契约测试运行方式 | 不复制根红线；不写测试“为了过而改” |
| `scripts/AGENTS.md` | 不建议建（脚本少且规则在根/plan） | — | — |

**创建门槛**（满足才建）：

1. 该目录有**真实代码**与**只有在此目录才需要**的命令/坑（可从目录发现的不写）；
2. 内容超过根文件可承载且与根规则不冲突；
3. 根规则不能被削弱：嵌套只**追加**；关键红线（范围、不造假、安全、SDD 门禁）仍在根，嵌套不得写相反规则（`closest wins` 风险）；
4. 每份 <100 行，写清“本文件只补充，全局规则见根 `AGENTS.md`”；
5. 建后验证加载顺序/生效（用 agent 问“列出加载的指令文件”或检查仓库说明）；定期审计。

**当前决定**：只保留根文件；不建空文件；与 `Q-P1` 建议一致（等目录稳定后再按需加 `collector/`/`web/`）。本草案的 §11 已指向本报告作为嵌套计划入口。

---

## 6. 维护与更新建议

### 6.1 Owner 与变更流程

- **Owner**：用户/项目维护者最终确认；agent 只能提草案。修改根 `AGENTS.md`、`HANDOFF.md`、数据口径、`constitution` 需用户确认（`Q-P1`、宪法 §1；规则配置维护另见 `Q-B21`）。
- **流程**：小改可直接提 diff 说明原因/影响；涉及范围、口径、技术栈、评审方式 → 走 SDD 设计/问题清单（`03`）→ 用户确认后更新；重大变更记 ADR。
- **同步**：契约/口径变更先改 `02-data-contracts.md`（+ 版本）再改代码；spec 变更同步 plan/tasks；阶段完成更新 `HANDOFF.md`；**AGENTS 只在“长期规则变化”时改**。

### 6.2 更新触发（什么时候加/改）

1. **重复踩坑**：同类错误第二次出现，或一次就造成阻塞/返工；
2. **评审反复提同一意见**：把“always/never”写进 AGENTS，或更好：加测试/lint/校验；
3. **新决策**：`Q` 被回答、架构/技术栈/范围/时区/口径确定 → 替换“待确认”为精确规则/命令；
4. **阶段切换**：设计 → plan → 实现 → 验收；更新“当前阶段”与命令（如从“无代码”变为“可运行”）；
5. **上游行为变化**：日志格式、workflow、API 限制、90 天保留等变化 → 更新已知坑与 fixture；
6. **文档结构变化**：新增 docs/ 目录或嵌套 AGENTS → 更新索引；删除过期链接；
7. **周期性审计**：每个里程碑/`Q` 冻结后检查一次过期/冲突/失效链接；可借助 agent 审计 prompt。

### 6.3 加规则前的 4 个问题

1. agent 能否仅凭仓库/现有文档发现？**能 → 不加**；
2. 是否每次会话都需要？**否 → 放 docs/ 或嵌套**；
3. 是否已有权威文档？**有 → 链接，不复制**；
4. 能否用代码/测试/schema/CI 强制执行？**能 → 优先做机制，AGENTS 只写指引**。

### 6.4 防腐烂与长度控制

- 目标 100–180 行；每次新增至少删/合并一条过期项；超过 180 行先做拆分或迁 docs。
- 易变信息（数字、run id、状态、进度、统计、Q 选项）**不进根文件**；根文件只留口径、公式、指针、例子。
- 命令必须经过实际运行；Q-E1 前保持“示例”标记；确定后替换，避免“不可运行的精确命令”。
- 每次更新检查与宪法、spec、契约、HANDOFF 是否冲突；冲突时按权威顺序停止并提问。
- 若发现“AGENTS 规则”其实是在弥补代码结构/测试缺失，优先改代码/测试，再删规则（Addy 的“摩擦清单”思路）。
- 新坑记录：现在可放 `HANDOFF.md` 或设计文档“已知坑”；若坑数量增长，再建 `docs/dev-log.md`（待定，见 §8）。
- 每季度/每阶段把“重复解释过的话”回灌：只把非可发现、跨会话的信息写进 AGENTS，不把一次性任务指令写进去。

### 6.5 与现有根 AGENTS 的迁移映射（确保不丢规则）

现有根 [`AGENTS.md`](../../AGENTS.md) 只有 19 行，规则均已保留：

| 旧规则 | 旧行 | 草案位置 |
|---|---|---|
| 开工先读 `HANDOFF.md` / `NEXT_SESSION_PROMPT.md` | L5–10 | 头部开工顺序 + §4 文档索引 |
| 不重做 AMD 看板调研（除非用户要求） | L14 | §1 规则继承 |
| 视 `HANDOFF.md` 为当前状态与决策 | L15 | §1 现状 + §4 HANDOFF 说明 |
| 范围只含上游 NPU CI + NVIDIA 对比，不含 `Ascend/sglang` fork | L16 | §2 范围 |
| 功能清单不加既有禁止的列/表/链接 | L17 | §2/§10（改为“保持 12 列、不新增列/表/链接”并指向宪法 §1/§7，避免使用被任务要求回避的字眼） |
| 沿用 `HANDOFF.md` 术语与决策 | L18 | §1/§4；术语在 §7/§8 |
| 改实现范围前查 HANDOFF，确实需要新决策才问 | L19 | §1 + §3（spec/plan/用户确认） |

**采纳步骤（建议，待 `Q-P1`）**：

1. 等 `Q-E1`（技术栈）与 `Q-E2`（代码位置/git）确定；更新草案 §5/§6 为真实命令与目录（如选 A1，替换示例；选 A2/B，同步架构）。
2. 用户确认 `Q-P1`：是否采用本草案替换根 `AGENTS.md`、是否保留英文旧版（可存档到 `docs/design/` 或保留 git 历史）。
3. 落盘前检查草案中的链接（`data-verification`、specs、plans/adr 等）是否已存在；不存在则标“在编/待建”，不造死链。
4. 替换根 `AGENTS.md`；在 `HANDOFF.md` 记录采纳日期/变更；把本报告留在 `docs/design/agents-md-research.md` 作为依据；未来嵌套按 §5.2 逐步加。
5. 待 `Q-S1` 确认后同步 `HANDOFF.md` 的 4 页范围（见 §8 风险）。

---

## 7. 建议的核心做法（给决策者的 8 条）

1. **根文件只做“地图 + 红线”**：163 行，11 节（10 个核心 + 维护）；不把项目手册化；细节留在已有权威文档。
2. **先写“不可推断信息”**：范围、AI 不做、SDD 门禁、数据口径、已知坑、待确认入口；不写目录树/技术栈科普/业务清单。
3. **技术栈命令诚实标“待 Q-E1”**：方案 A1 示例 + 不可运行声明；确定后替换为精确命令。
4. **红线要有机制**：JSON 不是源、不造假/缺失、唯一计算方、计数单位、时区、Gap 公式、NPU≠AMD、安全；用契约测试/schema/评审/用户验收兜底，不只靠文字。
5. **已知坑要具体**：token/90 天、PR 触发 nightly、job 嵌套/分区/空 suite、日志格式漂移、workflow path、Search 限额、`coverage_mode`、AMD headline 不一致、recipe 镜像缺失。
6. **SDD 对齐宪法**：8 阶段 + “设计未批准不写产品代码/脚手架/依赖” + “不臆造规则/先问” + “完成有证据”；不另起流程。
7. **现在只保留根 AGENTS**：`collector/`、`web/` 等代码稳定后再建 <100 行嵌套，只追加、不削弱根；`docs/`/`tests/` 暂不建。
8. **维护是反馈回路**：重复解释/重复评审 → 判断是代码/测试/文档问题还是 AGENTS 缺失；根文件 100–180 行；易变信息进 HANDOFF/数据；每阶段审计；采纳/修改走 `Q-P1`/用户确认。

---

## 8. 待确认问题与本次调研发现

### 8.1 已在 `03-open-questions.md` 的问题（与本文件直接相关）

| 编号 | 问题 | 与本文件的关系 |
|---|---|---|
| `Q-P1` | 是否采纳 `AGENTS.md.proposed.md` 作为根 AGENTS.md 草案？Q-E1 后落盘替换？是否加嵌套？ | 直接决定本草案采纳方式与嵌套计划；建议：**采纳根草案，Q-E1 后落盘；嵌套等代码稳定后再加**（与 03 建议一致） |
| `Q-P2` | 是否接受 SDD 流程/评审方式（独立 subagent + 用户验收）？ | 决定草案 §3 的评审强度；建议接受；可补充“按变更分级”的具体数量（见 §8.2） |
| `Q-P3` | 首个实现页面是否 Coverage？验收形式？ | 决定阶段切换与 AGENTS 的“当前阶段/命令”更新时机 |
| `Q-E1` | 架构/前端形态（A1/A2/B） | 草案 §5/§6 的最终命令与目录 |
| `Q-E2` | 代码位置、是否 `git init`/远程 | 草案 §5/§6 与“当前无 git”规则 |
| `Q-E5` | GitHub token | 草案 §8-1/§8-11 与采集安全 |
| `Q-E6` | 时区/日期口径 | 草案 §7 时间红线 |
| `Q-B2` / `Q-E11` | AI/失败分析范围与扩展点 | 草案 §2/§7 的非目标与 AI 红线 |
| `Q-B1` / `Q-B6` / `Q-B7` / `Q-B11`~`Q-B13` / `Q-B17`~`Q-B18` | Nightly 线路、Coverage 口径、Day-0 输入、PR 规则 | 草案对应“待确认”标注与已知坑；这些未答会阻塞对应页面实现 |
| `Q-B21` | 规则维护责任 | 草案 §6/§7 的配置化规则与 owner 确认 |

> 未确认前，草案不写死数字/规则；对应位置标 `Qxx`，页面/JSON 用 `pending`/`null`。

### 8.2 本次调研新发现 / 建议补充的确认项

1. **Q 编号统一**：技术栈/前端形态用 `Q-E1`，代码位置/git 用 `Q-E2`，运行方式用 `Q-E4`，依赖用 `Q-E9`。本报告与草案统一使用 `Q-S/Q-B/Q-E/Q-P` 编号，不另设别名。
2. **`HANDOFF.md` 与当前 4 页范围不同步**：[`HANDOFF.md` §4.4/§5](../../HANDOFF.md#L163-L292) 仍包含 Benchmark/18 页与“准备开始实现”的描述；当前设计是 4 页 + SDD 草案。AGENTS 把 HANDOFF 当“当前状态”，若不同步，新 agent 可能读到旧范围。**建议**：`Q-S1` 确认后更新 HANDOFF（或在其头部加 scope 变更说明），并在 AGENTS 采纳时一并核对。
3. **Q 编号已对齐**：本报告写作时发现 `00-project-analysis.md` 的 Q 引用与 `03-open-questions.md` 有漂移（如 token、Day-0 编号）；已按 03 编号回扫修正 `00`（token=Q-E5、模型名单=Q-B11、required cells=Q-B12、CI 映射=Q-B13、Day-0 模块=Q-B16、仓库=Q-B17、纳入规则=Q-B18、sections=Q-B19、回填=Q-B20）。后续以 `03-open-questions.md` 为唯一权威，改问题编号需全局回扫。
4. **评审强度分级**：`Q-P2` 建议“独立 subagent + 用户验收”，但未给数量/分级。建议补充：docs-only 改动 1 名独立评审；涉及数据口径/页面结构/跨模块 2–3 个维度；作者与评审不同执行主体；评审记录归档设计文档。若不补充，按 03 的建议默认即可。
5. **踩坑记录位置**：现有设计文档没有 `docs/dev-log.md`；建议要么在 `Q-P1`/`Q-P2` 明确“新坑先记 `HANDOFF.md` 或设计文档已知坑”，要么新增 `docs/dev-log.md`（倒序：现象/根因/修复/教训）。本草案默认“先记 HANDOFF/设计文档”，不阻塞。
6. **AGENTS 语言与旧版**：现有根 `AGENTS.md` 为英文 19 行；本草案为中文（按本次要求“中文为主，英文术语保留”）。`Q-P1` 未单独问语言；**采纳时请确认**：中文根文件是否可接受、是否需要保留英文旧版/双语。本报告 §6.5 已逐条映射旧规则，确保不丢。
7. **文档落盘顺序**：4 页 spec（`000`–`004`）与 `03-open-questions` 已落盘；`docs/design/data-verification.md`、`04-review-log.md` 已生成；`docs/plans/`、`docs/adr/` 待 spec 冻结后建。**建议**在替换根 AGENTS 前确认这些链接已存在或已标“在编/待建”，避免死链；或先落盘根草案、后续随文档补齐更新链接（二选一，属 `Q-P1` 执行细节）。
8. **嵌套 AGENTS 的触发点**：建议在 `collector/`/`web/` 各自首次出现“仅本目录需要的命令/坑”时由该任务作者提案，经 `Q-P1` 的维护人确认后创建；不要提前铺开。若团队希望更早统一，可在 M1 平台/采集基础后先建 `collector/AGENTS.md`（等 Q-E1 确定目录后），`web/` 留到页面骨架稳定。
9. **是否需要 `docs/AGENTS.md` / `tests/AGENTS.md`**：本报告建议**不建**；根 + 宪法 + 契约已覆盖。若评审中认为 docs 写作规则复杂，再单独建。

### 8.3 对现有材料的“不要照搬”清单

- 不要照搬 `gitcode-ci-analyzer` 的 9 角色矩阵/完整业务契约/Go-SQLite 细节；
- 不要照搬 `ci-analysis-skills` 的 7 skill 表/Python 代码风格手册/Playwright 认证细节；
- 不要照搬 `ascend-ci-analyzer` 的 240 行治理全文/≥3 Agent 硬性要求/AI 会话与 PTY 设计；
- 不要照搬 GitHub 2,500 仓库分析的 custom-agent persona/frontmatter；
- 不要把 AMD 的 excluded/tier/section/headline 规则或数字当 NPU 结论；
- 不要把本报告或调研报告全文复制进根 AGENTS；根只需链接。

---

## 9. 参考来源

**公开来源（访问日期：2026-12-23）**

- AGENTS.md 官方规范与 FAQ：<https://agents.md/>（另见其 GitHub 仓库 <https://github.com/agentsmd/agents.md>）
- OpenAI Codex 文档：Custom instructions with AGENTS.md：<https://learn.chatgpt.com/docs/agent-configuration/agents-md>；Customization（AGENTS vs skills/memories/MCP/subagents）：<https://learn.chatgpt.com/docs/customization/overview>
- Anthropic Claude Code 文档：How Claude remembers your project（CLAUDE.md/AGENTS.md、大小、可验证指令、审计）：<https://code.claude.com/docs/en/memory>
- GitHub Blog：How to write a great agents.md: Lessons from over 2,500 repositories：<https://github.blog/ai-and-ml/github-copilot/how-to-write-a-great-agents-md-lessons-from-over-2500-repositories/>（原文访问存在跨域跳转；本次阅读了其存档副本 <https://gtcode.com/sources/harness-engineering/GitHubBlog_AGENTS_md_2500_Repos.html>）
- Addy Osmani：Stop Using /init for AGENTS.md：<https://addyosmani.com/blog/agents-md/>
- Gloaguen et al. (ETH Zurich)：Evaluating AGENTS.md: Are Repository-Level Context Files Helpful for Coding Agents? arXiv:2602.11988：<https://arxiv.org/abs/2602.11988>
- Apache Airflow `AGENTS.md`（真实开源项目样例）：<https://github.com/apache/airflow/blob/main/AGENTS.md>

**本地只读样例**

- `/home/lxb/project/gitcode-ci-analyzer/docs/AGENTS.md`
- `/home/lxb/project/ci-analysis-skills/AGENTS.md`
- `/home/lxb/project/ascend-ci-analyzer/CLAUDE.md`

**本项目材料**

- [现有根 AGENTS.md](../../AGENTS.md)、[HANDOFF.md](../../HANDOFF.md)、[NEXT_SESSION_PROMPT.md](../../NEXT_SESSION_PROMPT.md)
- [项目宪法](../sdd/constitution.md)、[项目分析](./00-project-analysis.md)、[架构设计](./01-architecture.md)、[数据契约](./02-data-contracts.md)、[待确认事项](./03-open-questions.md)
- [需求规格索引](../specs/README.md)、[设计文档索引](./README.md)、[平台 spec](../specs/000-platform/spec.md)、[Coverage spec](../specs/001-coverage/spec.md)、[Nightly CI spec](../specs/002-nightly-ci/spec.md)、[Day-0 spec](../specs/003-day0/spec.md)、[NPU PRs spec](../specs/004-npu-prs/spec.md)
- [功能清单（全页面 md）](../../昇腾SGLang-CI看板-功能清单-全页面.md)、[技术详版调研报告](../../昇腾SGLang-CI看板调研报告-最终版-技术详版.md)、[需求评审版调研报告](../../昇腾SGLang-CI看板调研报告-需求评审版.md)、`昇腾SGLang-CI看板-需业务确认事项.xlsx`、`昇腾SGLang-CI看板-功能清单-全页面.xlsx`
- 本报告与草案：[agents-md-research.md](./agents-md-research.md)、[AGENTS.md.proposed.md](./AGENTS.md.proposed.md)
