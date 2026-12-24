# 架构设计（草案）

> 状态：草案 v0.2（2026-12-24）— **A1 静态快照方案已由用户确认**（见 [05-decisions.md](05-decisions.md)）；其他页面规则仍待确认
> 相关：[项目分析](00-project-analysis.md) · [数据契约](02-data-contracts.md) · [待确认事项](03-open-questions.md) · [项目宪法](../sdd/constitution.md)

## 1. 设计原则

1. **数据先于页面**：先把采集、口径、数据契约做对；页面只是契约的展示。
2. **规则配置化**：excluded / tier / PR sections / PR 过滤 / Day-0 模型与 cells / 线路清单全部来自配置文件，不写死在代码里。
3. **口径单一**：一个指标只在采集/聚合层计算一次；前端不做二次口径换算。字段名自带单位。
4. **缺失可见**：缺数据、规则未定、采集降级必须有明确 UI 状态，不用 0 或旧值伪装。
5. **最小依赖、可离线**：静态站点不依赖外网 CDN；采集器尽量少依赖；不引入无必要的服务端。
6. **可测试**：解析器、规则引擎、聚合、契约 schema 都有自动化测试；能用真实数据 fixture 的不用 mock。
7. **为后续留口不提前实现**：AI 分析、多页面只留数据/路由扩展位置，本期不做。

## 2. 架构方案对比

### 方案 A：静态快照站（推荐）

```text
GitHub（Actions / 仓库 / 日志） ──采集器（Python，定时运行）──> 规范化历史/缓存
                                                        │
                                                        └─> 静态 JSON（site/api/**）
                                                                 │
                                                        静态页面（HTML/CSS/JS）
                                                                 │
                                                        静态托管 / 本地 HTTP 服务
```

- 优点：与 AMD 看板一致（静态 JSON + 页面 fetch）；零后端、部署便宜、易镜像/离线；故障隔离好；数据是可版本化/可 diff 的快照；SDD 下测试对象清晰（采集器 + 页面 + JSON）。
- 缺点：没有动态查询/实时交互；历史需主动持久化；日志解析必须在采集时完成；数据更新依赖定时任务。
- 适合：只读看板、公开/内网静态托管、4 页范围、后续再加 AI 服务的场景。

### 方案 B：动态服务（Go + SQLite + Vue，类似 `ascend-ci-analyzer`）

- 优点：增量同步、真实历史库、即时筛选/查询、后续接 AI 分析与任务更顺；工程基建已有可参考实现。
- 缺点：需要服务器/常驻进程与数据库运维；部署不再是一个静态目录；开发量与测试面更大；对 4 个只读页面收益有限。
- 适合：后续要做 AI 分析/写操作/复杂实时查询，或团队已有固定服务器托管时。

### 方案 C：静态页面 + 本地采集/导出（折中）

- 采集器用 SQLite/JSONL 保存历史，按需导出静态站点；页面仍是静态。等于方案 A 的采集层用一个本地存储增强，**不是独立架构**。
- 可以作为方案 A 的实现细节（`data/` 下 SQLite 作为工作库，导出 `site/api/` 快照），无需单独选型。

**已确认 A1（2026-12-24 用户选择）**：静态快照站 + 原生多页前端 + 本地 Chart.js；本期先做 Nightly CI。若后续 AI 分析/写操作成为硬需求，再把采集/数据层升级为动态服务（JSON 契约可复用，减少返工）。

> 若用户更倾向方案 B，架构的采集/聚合/测试设计仍可复用；需要新增服务端 API、数据库 schema、鉴权与部署方案，工期增加。

### 2.1 前端形态（方案 A 下）

| 选项 | 描述 | 优点 | 缺点 |
|---|---|---|---|
| A1 多页静态 HTML + 原生 ES Modules + Chart.js（自托管） | Python 构建脚本把页面模板/资源复制到 `site/`；页面各自加载 JSON | 零 Node 构建、最接近 AMD、调试简单、内网友好 | 复杂交互需自己写组件/状态 |
| A2 Vue 3 + Vite SPA（静态构建产物） | 单页应用，组件化；`site/` 放构建产物 + JSON | 组件复用、状态管理、交互体验好 | 需 Node 构建链、依赖与构建步骤 |

**已确认 A1**（2026-12-24）：4 页数据交互以表格/图表/筛选为主，原生 JS 足够；后续若页面复杂再迁 Vue。

## 3. 推荐架构详设（方案 A1，已确认）

### 3.1 逻辑分层

```text
┌──────────────── 展示层（web/ → site/）────────────────┐
│ 共享布局/导航/状态/时区   Coverage  Nightly  Day-0  PRs │
│ 只读 site/api/**（fetch JSON）；不重算口径               │
└───────────────────────────▲───────────────────────────┘
                            │ 静态 JSON（发布快照）
┌─────────────────────── 数据契约层 ─────────────────────┐
│ 02-data-contracts.md 定义的 JSON；schema 校验；脱敏     │
└───────────────────────────▲───────────────────────────┘
                            │ 聚合输出
┌─────────────────────── 领域层（collector/）────────────┐
│ coverage / nightly_ci / day0 / npu_prs                  │
│ 规则引擎（excluded/tier/sections/model mapping）         │
│ 解析器（AST/日志/JSX/搜索分页）                          │
│ 公共：GitHub 客户端、缓存、时间、限流、日志、schema      │
└───────────────────────────▲───────────────────────────┘
                            │ 来源
GitHub REST API / Actions 日志 / sglang 仓库文件（稀疏克隆）
```

### 3.2 目录结构（建议）

```text
.
├── AGENTS.md                      # 最终版（等 Q-E1/E2 确认后落盘）
├── HANDOFF.md                     # 保留；阶段变化时更新
├── README.md                      # 运行/部署/数据说明（后续）
├── docs/
│   ├── sdd/constitution.md
│   ├── specs/                     # 各页 spec（需求/验收）
│   ├── design/                    # 本设计文档、问题清单、调研/核验
│   ├── plans/                     # plan + tasks（spec 冻结后）
│   └── adr/                       # 架构决策记录（选型后）
├── config/
│   ├── coverage_excluded.yml      # NPU-Excluded 规则（业务维护）
│   ├── coverage_tiers.yml         # NPU tier 映射（业务维护）
│   ├── nightly_ci.yml             # 线路/事件/日程/过滤
│   ├── day0_models.yml            # Day-0 模型、required cells、映射
│   ├── npu_prs.yml                # 仓库、过滤、sections、回填范围
│   └── app.yml                    # 展示时区/保留期/开关等
├── collector/
│   ├── cli.py                     # 统一入口：collect coverage|nightly-ci|day0|npu-prs|all
│   ├── common/
│   │   ├── github.py              # REST/搜索/日志下载/限流重试/缓存
│   │   ├── timeutil.py            # UTC/Asia-Shanghai、日期口径
│   │   ├── schema.py              # 输出 schema 校验
│   │   ├── store.py               # data/ 缓存与历史工作库
│   │   └── logging.py
│   ├── coverage/
│   │   ├── source.py              # sglang 稀疏克隆/fetch + commit 记录
│   │   ├── parser.py              # 复用上游 ci_register/ci_coverage_report 解析
│   │   ├── rules.py               # excluded/tier/gap/口径计算
│   │   ├── history.py             # 快照/趋势（可选）
│   │   └── export.py
│   ├── nightly_ci/
│   │   ├── runs.py                # 拉 runs/jobs、选 run、事件过滤
│   │   ├── logs.py                # 日志下载/缓存/压缩
│   │   ├── parse_logs.py          # Test Summary/TIMINGS/FAILED 解析
│   │   ├── normalize.py           # job 命名归并/分区/多机
│   │   ├── aggregate.py           # 日/窗口/状态矩阵/趋势
│   │   └── export.py
│   ├── day0/
│   │   ├── recipes.py             # JSX 静态提取（AST 优先）
│   │   ├── ci.py                  # 模型→CI 映射/结果汇总
│   │   ├── assets.py              # checkpoint/image/PR/signals
│   │   └── export.py
│   └── npu_prs/
│       ├── search.py              # 分桶 Search 拉取与分页
│       ├── filters.py             # 纳入规则/sections
│       ├── aggregate.py           # 日趋势/作者/open/upstream
│       └── export.py
├── web/                           # 页面源（模板/CSS/JS/静态资源）
│   ├── templates/                 # 基础布局 + 4 页（Jinja2 或纯 HTML）
│   ├── static/                    # css/js/vendor/chart 等（本地化）
│   └── pages/
├── site/                          # 构建输出（发布物）：html + static + api/*.json
├── data/                          # 运行缓存/历史工作库（gitignore；不直接把大日志入库）
├── tests/
│   ├── fixtures/                  # 日志片段/JSON/小型仓库片段
│   ├── unit/
│   ├── contract/
│   └── e2e/
├── scripts/                       # 构建/发布/本地预览/校验脚本
├── pyproject.toml                 # Python 依赖/测试配置（选 A1 时）
└── .github/workflows/             # 采集定时 + 发布（若用 GitHub Actions）
```

> 目录名与配置文件格式可在 plan 阶段细化；核心原则是**采集/规则/页面/契约分离**，配置文件由业务维护、代码只读规则。

### 3.3 运行方式与调度（已确认：当前目录+git init；先本机跑通，生产部署/定时/token 上线前再定）

- 采集器是可重复运行的 CLI，既能在本机运行，也能在 GitHub Actions 定时任务运行：
  - `nightly-ci`：每小时（或每 2 小时）增量；缓存已解析 job，避免重复下载日志；Nightly 长期运行（跨天）需要多次采集。
  - `coverage`：每天 1 次（上游测试登记/提交变化时）；快照写入历史。
  - `npu-prs`：每 6 小时增量；首次需回填（按月分桶）。
  - `day0`：每天 1 次；依赖 coverage/nightly/prs 数据时复用它们的缓存/输出。
- 推荐流程（如 GitHub Actions）：
  1. checkout 看板仓库 + 恢复 `data/` 缓存（actions/cache 或持久化目录）；
  2. 用只读 token 运行采集；
  3. 校验 `site/api/**.json` schema；
  4. 发布：提交 JSON 到发布分支 / 上传 Pages artifact / 部署到内网静态目录（按 `Q-E2`）。
- 失败策略：
  - 单个来源失败 → 该页或该模块 `degraded/warnings`，保留上一次成功快照；**不清空**；
  - 采集进程异常 → 不发布半成品（先写临时目录，成功后原子替换/发布）；
  - 记录每次采集的 `generated_at`、`source_commit`、耗时、警告。
- 本地开发：`python -m collector.cli ...` + `python -m http.server` 预览 `site/`；不要求先有 GitHub Actions。

## 4. 采集器设计要点

### 4.1 公共 GitHub 客户端

- 认证：`GITHUB_TOKEN` / `GH_TOKEN` 环境变量，本地可回退 `gh auth token`（仅开发便利；生产显式注入）；不打印/不写盘 token。
- 能力：REST GET/分页（Link header）、Search API、日志下载、条件请求（ETag/If-None-Match，可选）、限流处理（`X-RateLimit-*`、`Retry-After`、指数退避）、超时、User-Agent。
- 预算：记录每次运行的 API 调用数与剩余额度；接近限额时降级（只更新关键线路、跳过回填/日志）。
- 缓存：按资源类型存 `data/cache/...`；`job_id`/`run_id`/`sha` 作为 key；TTL 区分（runs/jobs 短期、日志不可变可长期、PR 数据可短缓存）。
- 可观测：结构化日志（run_id、workflow、耗时、警告）；失败可定位到具体 API/资源。

### 4.2 Coverage 采集器

1. **获取上游源代码**
   - 维护一个 sglang 工作副本（`data/cache/sglang/`），使用 sparse checkout + `--depth 1`，只拉：
     `test/registered`、`python/sglang/test/ci`、`scripts/ci`、`python/sglang/multimodal_gen/test`（Day-0 复用时可加 `docs/src/snippets/configs`、`.github/workflows`）。
   - 每次先 `git fetch` 更新到 `main`，记录 `source_commit`（SHA）；clone/fetch 失败时重试，仍失败则保留上一次快照并标 `degraded`。
   - 备选：GitHub API 按树拉文件（适合网络无法 git clone 的环境）；实现时二选一，需测试。
2. **解析**
   - 复用上游 `ci_register` + `ci_coverage_report` 的 AST 解析（同源，避免自己重写注册语法）；输出规范记录：
     `path / filename / folder / backend / suite / nightly / disabled / disabled_reason / est_time`。
   - 同时调用/对照上游 `ci_coverage_report.py --output-format json` 的汇总，测试中校验计数一致（允许我们扩展字段）。
   - 运行环境强制 UTF-8（`PYTHONUTF8=1`），避免跨平台编码问题。
3. **一致性校验**：以明细（测试登记记录）重算 `summary`/`backend_summary`/`folder_summary`；若与上游 parser 的 `backend_summary` 不一致（旧 mirror 曾出现 358 vs 354），标 `degraded` 并保留可追溯说明，不发布互相矛盾的数字（`Q-B23`）。上游 `ci-coverage-overview.yml` 的 `ci_coverage.json` 可作交叉校验（`Q-E12`），不作为唯一来源。
4. **规则计算**（配置驱动，对应规则未给时输出 `rules.<module>.status = pending`，不产出猜测的 gap/tier）
   - `backend_summary` / `folder_summary` / `disabled_tests`：直接来自解析。
   - `npu_excluded`：按 `config/coverage_excluded.yml` 的规则匹配 NVIDIA/CUDA 登记；输出命中规则 id、reason、est_time、文件名等；规则引擎先匹配先得或全部命中需在配置中约定（推荐 ordered first-match）。候选规则工具如 FQ-B4 选 A 可作为独立脚本/报告，不依赖生产环境访问本地 AMD mirror。
   - `npu_gap`：`可比 NVIDIA 测试 −（NPU enabled 且未 excluded）`。**匹配键是关键未决项（Q-B8）**：约 303 个含 `register_npu_ci` 的文件中仅 1 个同时含 `register_cuda_ci`，按文件路径匹配会让覆盖≈0、gap≈全部 CUDA；必须由业务确认（文件/函数/模型×场景映射/集合计数）后再实现。未定义前 `mapping.status=pending`、`npu_gap=null`、`headline_pct=null`，只出原始 counts；匹配键变化时 `npu_gap` 记录 schema 可能从文件改为映射单元（契约升版）。
   - `tiers`：按 `config/coverage_tiers.yml` 映射（core/extra/kernel/unknown）；分 `npu_rules`/`cuda_rules`（CUDA 是否沿用 naming 待 Q-B5 确认）；未命中 → `unknown`，页面显示「未映射」；`excluded/tiers/headline/mapping` **各自独立 status，可分批启用**。
   - `summary`：同时保留 registered 与 enabled 口径，字段名显式；页面 headline 使用配置的 `headline_metric`，并展示构成。
   - `history`（可选）：按日/按 commit 快照；若做趋势，可回填 git 历史（需确认范围）。
5. **输出**
   - `site/api/coverage/overview.json`（见数据契约）；
   - 规则未确认时：对应模块 `rules.<module>.status = pending` + 空/隐藏 excluded/gap/tiers，页面明确提示；各模块可分批就绪。
   - 规则审计：每条 excluded/gap 记录都可追溯到规则 id 与源文件；便于 CI 维护者复核。

### 4.3 Nightly CI 采集器

1. **线路配置**（`config/nightly_ci.yml`）
   - 每条线路：`id / label / vendor(npu) / repo / workflow file / events / schedule（cron + tz）/ hardware labels / enabled`；
   - **以仓库 workflow 文件 + runs 为准**：GitHub `actions/workflows` API 列表不可靠（217 条 vs 当前 140 个 yml，含已删除的旧 workflow；reusable 模板可能显示 `disabled_manually` 却仍被执行）；workflow id 可由文件名/runs 解析，不硬编码 job 名单；
   - **已确认线路（2026-12-24；同日修订为仅 NPU 3 条）**：
     - `npu_nightly` = `nightly-test-npu.yml`（test）
     - `npu_nightly_pr` = `nightly-pr-test-npu.yml`（test）
     - `npu_image` = `release-docker-npu-nightly.yml`（**image_build**，独立构建线路，不参与测试通过率/测试数）
   - 按用户 2026-12-24 新标准（根 `AGENTS.md`），NPU 看板只展示 NPU 线路；NVIDIA 对照线已从配置/采集/页面移除，不再有 `vendor=nvidia` 线路。
   - 排除：`full-test-npu.yml`、`pr-test-npu.yml`、`coverage-collection-npu.yml`、`release-docker-npu.yml`、`ci-failure-monitor-*`。
   - 构建线：取 `build`/`merge` job 状态；`valid` = build/merge 终态；`pass_rate` 为构建成功 run 占比；无测试数；页面单独标 `Image build`。
2. **拉 runs**
   - 按 workflow 文件拉最近 N 天 runs（N = max window + buffer），分页；
   - 记录 `event`（schedule / workflow_dispatch / pull_request / workflow_call 等）、`run_attempt`、`head_sha`、`created_at`、`run_started_at`；
   - **过滤（已确认）**：只计 `event=schedule`；`pull_request` 触发（含 release-docker 的 PR paths 触发）不进健康度/趋势；`workflow_dispatch` 标 `manual`、默认不计入通过率/趋势；`latest` = 最新 scheduled 有效 run。
   - 去重/重跑：同一 run 的多次 attempt 以最新 attempt 为准，或保留 attempt 审计；状态统计不重复计数。
3. **拉 jobs**
   - 分页拉 `actions/runs/{run_id}/jobs?filter=latest`；记录 job id、name、status、conclusion、created/started/completed、labels、runner_name、html_url、steps（可选）；
   - 计算 job 耗时、排队时间（可选，本期不用于 Runner Health）。
4. **日志获取与缓存**（性能关键，计划阶段先做小规模基准；`Q-E13`）
   - 实测：单 job 日志 1.8–3.9MB、下载可需约 4 分钟；整 run zip 下载 4.27MB/84s 后中断且不是合法 zip；匿名 403。**默认以 job 级日志为主**（只拉需要解析的测试 job，限并发 + 退避 + 超时 + 重试）；run 级 zip 仅作可选实验，需校验 zip 完整性。
   - 只对需要测试结果的 job 拉日志；跳过 gate/build/config 等无测试摘要 job（或允许其结果为空）；仍保留 job 结论与 Actions 链接。
   - 缓存键 `(repo, job_id, run_attempt)`；已解析/已下载不重复；原始日志可 gzip 存 `data/`，不提交仓库；保留期可配（建议 7–14 天或按体积上限）。
   - 失败重试 + 超时；单 job 失败不影响其他 job，标 `log_missing`；首次回填按 `Q-B3`/`Q-E13` 限制天数并分批。
5. **日志解析**（已验证）
   - `Test Summary: <passed>/<total> passed` → job 的 `tests_passed/tests_total`（成功例 30/30、失败例 9/10）；兼容失败/跳过/超时格式（真实失败 fixture 已具备）。
   - `Begin (i/n):` 的**分母是文件数−1**（`0/29`…`29/29`），不能用于推测试总数，只作辅助/校验。
   - `TIMINGS` JSONL → 逐文件 `{file, passed, elapsed}`（文件级结果/耗时；`file` 为仓库相对路径）；处理日志前缀时间戳与 CRLF；与 Test Summary 数量不一致时保留两者并记 warning（不擅自修正）。
   - `✗ FAILED: <path> returned exit code N` + 汇总块 `✗ FAILED:` → 失败文件/exit code（只作事实展示，不做 AI 归因）；另有 `✗ TIMEOUT:`、`[CI Retry]`、`↻ RETRIED:`；`exit code 137` 通常为 SIGKILL（超时/OOM），不能直接当断言失败。
   - 处理：空/截断日志、测试被跳过、超时、重试；解析不到 → `null`，不按 0 计。
6. **job 归一化**
   - 去前缀：`workflow / ... /`；拆分区 `(... (n))`；拆多机 matrix 的 case 名；
   - 计算 `suite`、`partition`、`case`、`kind`（test/perf/accuracy/multi-node/gate/build/config）、`hardware`（从 suite/runner label 推断 A3/A5/950 等）；
   - 分区聚合：`suite` 结果 = 所有分区结果聚合（fail 优先）；测试数按分区求和并去重（如 TIMINGS 有重复文件需按 job 内去重，口径写进契约）。
   - 多机 job：以 case/job 为粒度展示；无 Test Summary 时不伪造测试数。
7. **聚合**（期望日程模型见 `Q-B28`）
   - **run 槽位模型（已确认，Q-B28）**：每条线路配置 `expected_slots`（cron + 时区 + 宽限，默认 4h/240min，可配）；`missed` 按槽位判定；多 run/日（如 `npu_nightly_pr` 2 次/日）按 run 计通过率、按天汇总；日状态 = 任一有效 run 失败则 fail，全部成功则 pass，无有效 run 则 skip/missed；
   - 日视图（`Q-E6` 确认时区）：各线路每日 run 数、job 通过/失败/跳过、测试项通过/总数、进行中标记；跨天 run 归开始日期并标注 ongoing；
   - 窗口视图 7d/14d（扩展 30d 可选）：`health.summary`（pass rate、latest、streak）、`health.daily`；`latest` 默认 = 该线路最新 `schedule` 的有效 run（`Q-B24`）；排除全 skipped/仅 gate/config 的空跑；`workflow_dispatch` 标 manual 默认不计通过率；PR 试跑不进健康度；
   - Job Status Matrix：按 suite×最近 N 个 run/日；状态 = pass/fail/skip/missing/not_scheduled；**条件 job（奇偶日/星期数据集/`job_filter`）标 `conditional`、只按实际出现结果判定，不判 missing**；「未排期」由日程配置判断，「漏跑」= 应跑槽位超过宽限仍无有效 run；
   - 状态徽章：good/warn/bad/running/unknown/not_scheduled/missed；今日有 queued/in_progress（含昨日开始未完）→ running；见契约状态规则。
### 4.4 Day-0 采集器

1. **模型配置**（`config/day0_models.yml`，业务维护）
   - 每个模型：`key / family / name / variants / aliases / recipe_files`、`required_cells`、`workflow_mappings`、`checkpoint`（是否展示、来源）、`pr_patterns`、`deployment` 规则等；业务未确认的字段显式留空并标 `pending`。
2. **recipe 提取**
   - 推荐 **静态 AST 提取**（Node 侧用 Babel/esbuild，或 Python tree-sitter），**不执行** recipe 代码（避免函数/副作用/安全风险）；
   - 提取：`supportedHardware`、`dockerImages`（a3/a5）、`checkpoints`（HF/ModelScope 等）、`cells` 的 `match.hw` 与 `verified`、模型名/别名/链接；
   - 限制：JSX 的条件逻辑（`showWhen` 等）可能影响可解析性；只抽取可静态确定的字段，拿不到就 `unknown`；实现需覆盖 232 个现有 recipe 的回归测试；若 Node 依赖不可接受，再评估正则降级方案（`Q-E9`）。
3. **CI 状态**
   - 需要模型→workflow/suite/test 的映射（业务确认）；可从 `test/registered/npu` 目录/文件名、workflow matrix 的 `test_case` 与 recipe 别名推导候选，但最终映射以配置为准；
   - 可复用 Nightly CI/PR 采集的 job 结果缓存（避免重复拉日志）；
   - `ci pass rate`：模型关联的 CI job 通过率；`ci coverage`：模型 × 硬件/精度组合覆盖矩阵；数据不足时 `unknown`，不估算。
4. **资产**
   - checkpoint：按配置来源（HF/ModelScope/内部）展示存在/缺失/未验证；不自行推断「已就绪」；
   - recipe image：优先 recipe `dockerImages.a3/a5`；缺失时按 `Q-B14` 处理（显示「recipe 未声明」+ 可选的 CI 实际镜像，必须标注来源差异）；
   - deployment / PRs：用 NPU PR 采集结果 + 规则筛模型相关 PR；规则未定时不展示或显示「未接入」。
5. **Signals**
   - 基础规则（可配置）：无 CI 结果、近期失败、recipe 缺 required cell、镜像缺失、checkpoint 未确认、数据过期等；
   - 不做根因/AI；每条 signal 带 severity、来源与跳转链接。
6. **输出** `site/api/day0/status.json`。

### 4.5 NPU PRs 采集器

1. **配置**（`config/npu_prs.yml`）：`repos`（含主仓与可选仓库）、`inclusion`（labels / title regex / authors，多条件为 AND/OR 需明确）、`sections`（有序规则：label/title regex/author → section）、`history_days`、`upstream` 开关、分桶大小。
2. **Search 分桶**
   - 用 Search Issues/PR API：`repo:... is:pr <filter> created:YYYY-MM-DD..YYYY-MM-DD`（或 `merged:`）按月/周分桶；
   - 每个分桶分页取全（`per_page=100`，最多 1000 条）；若单桶 >1000 则自动再细分日期；记录桶边界与请求数；
   - 过滤/去重：PR 号唯一；`merged_at` 非空才算 merged；`state`、`draft`、labels、author、created/merged 时间；
   - 增量：按上次水位（`covered_to`）拉新桶；回填按 `Q-B20`（默认 730 天）进行，受配额限制可分批。
3. **规则与聚合**
   - inclusion 与 sections 均走配置；未配置 sections 时只按「未分类」展示（或隐藏 sections）；
   - 按日（`Q-E6` 时区）聚合 merged 数；按作者、section、仓库统计；open 列表；`by_day` 只覆盖已覆盖日期，未覆盖日期缺键/`null`；窗口跨覆盖范围时只对已覆盖日期计算并标覆盖不足；
   - 可选 `upstream` 每日总数：可用每月 total_count 或不拉（避免 730 次日查询），若需要每日背景线，需评估配额/采用全量 PR 分页；在契约中把 `upstream` 标为可选。
   - 注意：Search API 结果可能在大量结果时排序/统计有抖动；关键总数以分桶求和为准并记录桶日志。
4. **输出** `site/api/npu-prs/*.json`（见契约）。

## 5. 前端设计

### 5.1 共享体验（4 页一致）

- 顶栏：站点名「SGLang CI · Ascend NPU」+ 4 页导航（Coverage / Nightly CI / Day-0 / NPU PRs）+ 数据更新时间/「静态快照」提示；可选链接到 AMD 参考站（待确认）。
- 时区：默认按 `Q-E6`；可提供 Local / Beijing / UTC 切换（如果确认要做）；所有时间显示标注时区。
- 数据状态：
  - 页面顶部展示 `generated_at` 与 `Updated X ago`；
  - `degraded`/`warnings` 显示黄色提示条（例如上游仓库拉取失败、部分日志缺失、规则未配置）；
  - 规则未配置的模块显示「规则待业务确认，暂不计算」空状态，不显示 0 或猜测值；
  - 404/加载失败显示明确错误 + 重试/刷新提示。
- 语言（已确认）：**英文界面（对齐 AMD）**；文档仍中文；技术术语保留英文。
- 视觉：浅色为主（参考 AMD 的 Bootstrap 风格但自写轻量 CSS），状态色 good/warn/bad/running/unknown；响应式（桌面优先，窄屏可滚动表格）；可访问性（对比度、键盘、表格语义）。
- 外部资源全部本地化（Chart.js 等放 `web/static/vendor/`），不依赖 CDN。
- 通用筛选/表格：搜索、按状态/硬件/类别筛选、排序、展开详情、复制链接（deep link）——按各页需求配置。
- 明确「静态快照，不是实时系统」提示；数据时间与 Actions 链接始终可见。

### 5.2 页面线框（文字版）

#### Coverage

```text
[Header] Coverage — NPU test registration coverage        Updated X ago  [时区]
[规则未配置提示条：NPU-Excluded / tier 规则待确认；headline 口径待确认]

行1：4 张指标卡
  [Headline coverage % 或「待确认」/ 口径说明] [NPU registered/enabled/disabled] [Comparable NVIDIA] [NPU Gap / Excluded]
行2：Test Tiers（core / extra / kernel / unmapped）
  CUDA vs NPU: registered / enabled / coverage / gap；点击展开测试列表
行3：Backend Summary 表（CUDA / AMD / NPU / CPU ...）
行4：Tests by Folder（可搜索/展开）
行5：NPU-Excluded NVIDIA Tests / NVIDIA Tests Not Run on NPU（两个 tab 或两块，可筛选/展开/搜索）
行6：Disabled Tests
（可选）行7：Coverage Trends / detail by day
（可选）行8：Recently Added Tests
```

- 交互：模块标题可点击锚点；表格支持搜索框、状态筛选、展开详情；每个文件行给出 GitHub 源链接；规则/口径说明通过 tooltip 或「说明」区展示。
- 口径展示：headline 附近必须写清「分子/分母/单位/是否含 excluded」；若使用 enabled，则显示 registered 作为辅助；避免 AMD 的 footnote 不一致。

#### Nightly CI

> **2026-12-24 UI 更新**：按 AMD Nightly CI 1:1 克隆（Bootstrap 5.3.0 / Bootstrap Icons 1.11.0 / AMD `style.css` / 本地 Chart.js 4.6.3），NPU 数据与 3 条 NPU 线路；旧 line cards 与底部说明区已移除。详见 `docs/specs/002-nightly-ci/spec.md` §7 与 `docs/design/05-decisions.md` §6。

```text
[Shell]  blue navbar: SGLang Dashboard [NPU] | Summary Coverage Benchmarks Nightly CI* Day-0 Docker Images Runner Health NPU PRs | GitHub ▾
         static-banner · Last Updated: YYYY-MM-DD HH:MM:SS (Asia/Shanghai) · [Asia/Shanghai (UTC+8)]
[Header] Nightly CI Health (moon) + subtitle     [window range] [refresh] [7d][14d] [PR Test][Nightly][Release Docker Images]
[Alert]  one collapsed Bootstrap alert-warning (degraded/warnings), or loading spinner / error alert / empty notice
[Row]    left col-lg-6                                  | right col-lg-6 (absolute card, scrolls inside)
         Daily Run Overview                             | Test Results
           [line filter][Hide trend][date · line · #run] |  [Actions] [passed/total passed]
           KPI: Jobs Passed Failed Skip/Cncl Tests Passed|  [run select] [Hardware] [Only failed]
                Pass Rate/Build Rate Total Duration     |  Job table: Job Name Status Duration Tests Files Log
           table: Date Workflow Jobs Failed Skip/Cncl    |    Files -> expandable <details> (failed files/exit code,
                  Tests Passed Pass Rate Duration        |             test files/elapsed, parse warnings)
           rows: one per scheduled run (date rowspan)    |    log unavailable / fetched-unparsed hints
           missed/pending badges; Scheduled placeholder  |    run meta: run id · created · head · attempt · duration
         Pass Rate Trend                                |
           [Pass Rate][Duration] Last N days            |
           180px local Chart.js (test lines only)       |
[Row]    Job Status Matrix (full width)
           [Show passing jobs] [Hardware] [All NPU lines][Nightly Test][PR Test][Docker Images]
           Task (sticky) | dates newest-first; group header per line
           cells: ✓ ✗ ○ ⊘ · ◐ ⧖ ? + tests under cell when known + tooltip (run/job ids, tests — when unknown)
           Persistent failure (N fails) badge + highlighted row; fail cells link to the job log
           footer: legend + slot coverage per line (met/expected, missed + local times, pending + next slot)
[Omitted] AMD's Cause & Fix PRs / CI Monitor Daily Report / CI Failures by PR Author (upstream report not collected; never faked)
```

- 「进行中」run 必须显示 running（run 行、KPI、趋势均不显示误导性百分比）；跨天 run 按 `Q-E6` 口径归入日期并标注。
- 每个 job 的 Actions/日志链接可点击；静态数据提供 `html_url`。
- 明确「Test Results」的 tests 数来自 Test Summary/TIMINGS；缺失显示 `—`。
- 固定展示时区 Asia/Shanghai；时区切换仍后置。

#### Day-0

```text
[Header] Day-0 — NPU model readiness       [family filter] [status filter]  Updated X ago
行1：汇总卡（模型总数、各状态数量、CI 覆盖、recipe 覆盖、checkpoint 就绪）
行2：模型表格/卡片
   模型 | 家族 | 状态 | CI pass rate | CI coverage | Recipe cells | Image | Checkpoint | PR/Deployment | Signals
   展开：模型详情（family/aliases/recipe 文件链接/CI jobs/证据链接/未确认字段）
行3：Signals 列表（warning/info，跳转链接）
```

- 对每个字段标明数据来源/状态：`已确认/待确认/缺数据/未知`；不把「recipe 里有 cell」当成「CI 通过」。
- 模型名单由配置决定，未确认前页面可显示空状态；不自动把所有 recipe 模型塞进页面（除非用户确认候选范围）。

#### NPU PRs

```text
[Header] NPU PRs — SGLang NPU contributions     [7d][30d][90d][1y][2y][YTD] [repo filter]  Updated X ago
行1：指标卡（窗口内 merged、当前 open、contributors、日均 merged）
行2：Merged per Day（折线/柱状；可选 upstream 对比线）
行3：By Section（规则就绪时） + PRs by Author（表格/条形）
行4：Open PRs 列表（编号/标题/作者/标签/创建时间/链接；分页/搜索）
行5：Recent merged / Upstream PRs（tab；分页/搜索）
（AI Review：本期不提供）
```

- 时间窗按 `merged_at` 过滤（窗口定义/时区见契约与 `Q-B19`）；YTD 从 1 月 1 日起算（时区口径明确）。
- 分页/搜索在浏览器端完成（数据量控制在合理范围；必要时分文件/分页 JSON 加载）。

## 6. 数据契约

详见 [02-data-contracts.md](02-data-contracts.md)。要点：

- 所有输出带公共元数据：`schema_version`、`generated_at`（UTC）、`timezone`、`source`、`degraded`、`warnings`；可选 `source_commit`。
- 字段名显式单位：`*_files`、`*_registrations`、`*_runs`、`*_jobs`、`*_tests`；不产生歧义。
- 所有 schema 在 `tests/contract/` 校验；页面只读 schema 中字段。

## 7. 测试策略

| 层 | 对象 | 要求 |
|---|---|---|
| 单元测试 | 日志解析、job 归一化、时间/日期、coverage 规则、PR 过滤/sections、JSX 提取、schema | 真实 fixture；覆盖边界/错误/空数据；解析器用真实日志片段（含嵌套 job、分区、失败、截断） |
| 契约测试 | 4 页 JSON | schema 校验；必填字段；类型/枚举；计数自洽（如 enabled+disabled=total）；无未标注缺失 |
| 集成测试 | collector CLI（用 mock GitHub/本地 fixture 仓库） | 幂等（重复跑同输入输出一致）；增量缓存；失败不清库；降级 warnings |
| 真实冒烟（非必跑/可手动） | 对真实 GitHub 少量 run/文件 | 验证上游字段/格式没有变化；差异报告；不把真实数据写进单测 |
| 端到端/UI | 静态站 | 本地起服务；4 页可打开；无控制台错误；关键交互（筛选/展开/窗口切换/时区）；空/降级状态；响应式抽查 |
| 数据审计 | 输出快照 | 关键数字可复算；与上游/API 对照；记录 `source_commit` 与生成时间 |

原则：测试先于实现；fixture 小而真实；不在测试中访问真实 GitHub（除显式标记的冒烟测试）；不把 token 带入测试。

## 8. 安全、运维与可观测性

- Token 最小权限（只读公开仓库所需）；生产环境用专用 token；轮换；不写进代码/日志/JSON。
- 所有外部链接使用 `rel=noopener`；避免把日志原文直接渲染为 HTML（纯文本转义）。
- 采集日志（结构化）记录耗时/调用数/警告；失败时给出可操作错误（哪个 API/哪个文件）。
- 数据发布：先写临时目录校验，成功后切换；保留上一版用于回滚。
- 页面不执行任何用户/上游内容（只渲染文本）；不引入第三方脚本。
- 保留期：`data/` 缓存与日志按配置清理；`site/api/` 历史按 `Q-E7`。

## 9. 里程碑（建议；用户 2026-12-24 决定先做 Nightly CI）

> 优先顺序调整为：M0/M1 平台与采集基础 → **M2 Nightly CI** → 其余页面（Coverage / NPU PRs / Day-0）待业务确认后按序；原表中 M2/M3/M4/M5 的内容作为后续队列。

| 阶段 | 内容 | 出口 |
|---|---|---|
| M0 规格冻结与脚手架 | 回答阻塞问题；spec v1.0；确定 Q-E1/E2；建目录/CI plan | spec 批准；plan/tasks 完成 |
| M1 平台 + 采集基础 | GitHub 客户端、缓存、schema、CLI、静态站壳；**启动 Nightly CI 日志采集** | 契约测试通过；能采集真实数据 |
| M2 Coverage | parser/规则引擎/页面；Q-B8 匹配键与规则到位时出 excluded/gap/tier；未到位先出原始统计+待确认 | Coverage 页验收；AC |
| M3 Nightly CI | runs/jobs/logs/聚合/页面（仅 NPU 3 线路） | Nightly 页验收；AC |
| M4 NPU PRs | 分桶采集/过滤/sections/页面 | PRs 页验收；AC |
| M5 Day-0 | 模型配置/recipe/CI/资产/signals/页面（按确认子集） | Day-0 页验收；AC |
| M6 硬化与验收 | 降级/空状态/性能/数据审计/文档/HANDOFF/部署 | DoD；用户验收 |
| 后续（不在本期） | AI 分析、其他页面、更多自动追踪 | 另行立项 |

> 实际排期以 M0 问题答复和资源投入为准；Day-0 可能因业务输入延后，不与 M2–M4 强绑定。

## 10. 关键设计决策（待确认/待记录）

| ADR | 决策 | 状态 |
|---|---|---|
| ADR-001 | 静态快照站 vs 动态服务 | **已确认 A1（2026-12-24）** |
| ADR-002 | 前端 A1 原生多页 vs A2 Vue SPA | **已确认 A1** |
| ADR-003 | Coverage 复用上游 parser（同源）而非自研 | 建议；spec 冻结时确认 |
| ADR-004 | NPU PRs 用 Search API 分桶 + 配置规则 | 建议；`Q-B16`~`Q-B20` |
| ADR-005 | 时间存储 UTC、按天聚合口径（UTC/北京） | **已确认：UTC 存储 + Asia/Shanghai 归日/显示** |
| ADR-006 | 历史/快照持久化方式（提交/分支/缓存/外部） | 待 `Q-E7` |
| ADR-007 | Day-0 recipe 提取用 AST（是否允许 Node 依赖） | 待 `Q-E9` |
| ADR-008 | Nightly 日志 run 级 vs job 级获取策略 | plan 阶段基准后决定 |
| ADR-009 | 本机/CI 运行与部署方式 | **已确认：当前目录 + 本机先跑通；部署后定** |
| ADR-010 | Coverage「可比/覆盖」匹配键（文件/函数/模型×场景/集合计数） | 待 `Q-B8` |
| ADR-011 | Nightly 期望日程模型（run 槽位 + 条件 job 不判 missing） | **已确认（Q-B28）** |
