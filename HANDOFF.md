# Ascend SGLang CI Dashboard · Handoff

> 最后更新：2026-12-24（Nightly CI 实现、验收与全分支评审修复完成；同日按用户新标准移除 NVIDIA 线路，NPU 3 线路快照已重采；当前状态见 §3.1）
> 目的：切换 DSH 工作区后，新 session 不依赖旧聊天历史，也能按当前状态继续。

## 1. 先做什么

新 session 开始后，先读本文件：

```text
/home/lxb/project/ascend-sglang-ci-dashboard/HANDOFF.md
```

然后读 `NEXT_SESSION_PROMPT.md` 的启动提示。

> 2026-12-24 更新：Nightly CI 已实现并在 `feat/nightly-ci` 分支，真机冒烟与验收证据已完成；最终全分支评审发现的问题已修复
> （`fb055e5` + 后续文档提交；见 `docs/design/04-review-log.md` §3.9 与 `.superpowers/sdd/2026-12-24-nightly-ci/final-fix-report.md`）。
> **同日后续修订**：按用户新标准（根 `AGENTS.md`），NPU 看板只展示 NPU 线路；NVIDIA 对照线已从配置、采集、契约、测试与页面移除，
> 当前线路为 `npu_nightly`、`npu_nightly_pr`、`npu_image`，真实快照已按 3 线路重采（见 §3.1）。
> 新 session 请先读 `README.md`（安装/采集/构建/预览/测试命令）、本文件 §3.1（当前状态、真机结果、限制与下一步）以及
> `docs/design/04-review-log.md` 的 §3 验收记录（6 线路历史证据，已加注含 §3.9 更正）。`NEXT_SESSION_PROMPT.md` 是调研阶段的启动提示，仅作历史参考。

当前阶段：**Nightly CI 已实现、验收并完成最终全分支评审修复（分支 `feat/nightly-ci`）；其他页面（Coverage / Day-0 / NPU PRs）仍待业务确认。**

## 2. 项目范围

- 参考对象：AMD SGLang CI 看板（`https://rocm.github.io/sglang-ci/`）
- 目标：做一个昇腾 NPU 对应的 CI 看板
- 范围：只看上游 `sgl-project/sglang` 的 NPU CI；按 2026-12-24 用户新标准，NPU 看板只展示 NPU 线路，NVIDIA 对比线已移除
- 不包含：`Ascend/sglang` fork

## 3. 当前主要产出

在 `/home/lxb/project/ascend-sglang-ci-dashboard/` 下：

- `昇腾SGLang-CI看板-功能清单-全页面.xlsx`
  - 18 个页面 sheet，139 行功能
  - 每个页面 1 个 sheet
  - 另有 `先看这页`、`数据源细节`、`源头链接`
- `昇腾SGLang-CI看板-Coverage页样例.xlsx`
  - Coverage 单页样例
- `AMD-Day0-昇腾缺口-流程图.png`
  - Day0 流程图 + 昇腾缺口
- `昇腾SGLang-CI看板-需业务确认事项.xlsx`
- `昇腾SGLang-CI看板调研报告-最终版-技术详版.md`
- 其他 v1-v9 清单为历史版本，不是最新。

本地 AMD 镜像源在：

```text
/mnt/d/project/dashboard-mirror/sglang-ci
```

如果 WSL 路径不同，对应 Windows 路径是：

```text
D:\project\dashboard-mirror\sglang-ci
```

本地看板服务器：

```text
http://127.0.0.1:8899/sglang-ci/
```

### 3.1 Nightly CI 实现状态（2026-12-24，最新）

> **2026-12-24 后续范围修订**：按用户新标准（根 `AGENTS.md`），NPU 看板只展示 NPU 线路；NVIDIA 对照线已从配置、采集、契约、测试与页面移除。
> 当前线路为 `npu_nightly`、`npu_nightly_pr`、`npu_image`；旧 6 线路实现/验收记录保留在 `docs/design/04-review-log.md`（已加历史说明）。

**代码与文档位置**

- 分支：`feat/nightly-ci`。实现提交：`5666ad2`（Nightly 页面渲染）、`8619881`（run 查询按事件/时间窗收窄）、
  `a9373f0`（有界日志选项 `--max-log-jobs`）、`a1b6222`（网络异常重试）、`fb055e5`（最终全分支评审修复：`slot_coverage`、
  排除分析/推荐 job、持续失败标记、`log_available`/`log_parsed`、解析隔离、每日 job 计数未知态、0644 权限、打包修复）；
  移除 NVIDIA 线路的提交见 `git log`（`refactor: remove NVIDIA lines from NPU dashboard`）。
- 运行/采集/构建/预览/测试的准确命令见 [README.md](README.md)；spec 见
  [docs/specs/002-nightly-ci/spec.md](docs/specs/002-nightly-ci/spec.md)，决策见
  [docs/design/05-decisions.md](docs/design/05-decisions.md)，数据契约见
  [docs/design/02-data-contracts.md](docs/design/02-data-contracts.md)，计划见
  [docs/plans/2026-12-24-nightly-ci.md](docs/plans/2026-12-24-nightly-ci.md)。
- 验收证据：`docs/design/04-review-log.md` §3（6 线路历史验收，已加注）；3 线路快照验证记录在
  `.superpowers/sdd/2026-12-24-nightly-ci/remove-nvidia-report.md`（gitignored）。
- 测试基线（2026-12-24，移除 NVIDIA 线路后）：`python -m pytest -q` → **665 passed, 2 skipped**（2 个 skip 为 Windows 上跳过的
  POSIX 文件权限测试）；`node --test tests/js/nightly-render.test.mjs` → **26 passed**（Node 为 dev-only）。e2e 用 fixture + loopback HTTP，
  不访问外网。干净副本 + 新 venv 已验证 `pip install -e ".[dev]"`、`import collector`、裸 `pytest`。

**已实现范围**

- 3 条 NPU 线路：`npu_nightly`（test）、`npu_nightly_pr`（test）、`npu_image`（独立 `image_build` 线，仅 build/merge job，
  无测试数，不进测试通过率/趋势）；只统计 `event=schedule`；配置/状态/矩阵/run 详情均不含 NVIDIA 线路。
- 7d/14d 窗口；线路健康卡（含 `slot_coverage` expected/met/missed/pending 与 missed 槽位本地时间；有 missed 槽位时徽章至少
  `warn`，无有效 run 且 missed → `missed`，仅 pending/无期望槽位 → `not_scheduled`）；Daily Run Overview（含每日 missed
  slots；job 列表获取失败时 job 计数显示 `—` 而非 0）；Pass Rate Trend（测试线）；Test Results（自动选最新 scheduled
  有效 run、job 表、文件级 TIMINGS、失败文件 + exit code、Actions 链接、`log_available`/`log_parsed`）；Job Status Matrix
  （pass/fail/skip/missing/not_scheduled/conditional/running，行级 `Persistent failure (N fails)` 标记/高亮：≥3 个 fail 日
  或最新连续 ≥2 fail）；说明区（含条件 job 与 missed 优先级、slot 覆盖、持续失败、排除 job、日志状态）；loading / error /
  empty / degraded / static-snapshot 状态；英文界面；资源本地化（Chart.js 4.6.3）。
- 采集：run 列表服务端按 `event=schedule` + `created>=窗口起点` 过滤；job 级结果与日志解析（Test Summary、TIMINGS、FAILED、
  exit code 仅作事实）；日志缓存 `data/cache/nightly-ci/logs/`（发布 JSON 与日志缓存替换前 `chmod 0644`）；限并发 + 重试；
  单 job 解析异常隔离为 `LOG_PARSE_FAILED`；失败写 warning，不写 0；未知用 `null`/`—`；`log_available`（已取到原始日志）
  与 `log_parsed`（解析出至少一个发现）分离，取到但未解析显示 `log fetched; no Test Summary/TIMINGS`。
- 排除 job：`Analyze failure report`、其 `cross-reference failures with recommendations` 子 job、`Recommend tests from
  coverage`/`recommend-tests-from-coverage` 在归一化后过滤，不进入 run 详情、daily 计数、`jobs_total`、日志选择或矩阵；
  gate/build/config（`check-all-jobs`、`pr-gate`、`build`、`merge`、`check-changes`、`set-image-config`）保留。
- 有界冒烟/调试选项 `--max-log-jobs N`（每线路最多选 N 个日志、最新 run 优先、缓存命中计入 cap、`0` 关闭日志；
  被截断的线路写 `LOG_FETCH_CAPPED` warning 并置 `degraded=true`，被截断 job 保留结论/链接、测试数未知）。
- 真实数据冒烟后修复的三个缺陷（均有测试）：
  1. run 列表原本会翻完整个 workflow 历史（某测试 workflow 实测 40,000 条 run，约 400 页）；改为 API 侧按 `event=schedule`
     与 `created>=since` 收窄，本地仍复核 event 与 `[since, until]`。
  2. 瞬时网络错误（TLS/连接 EOF、超时、截断响应）原本不重试，一次抖动导致多条线路/日志同时失败；现按指数退避重试 3 次，
     耗尽后抛 `GitHubApiError` 并进入 warning。
  3. 2 天窗口全量日志会选中数百个日志（旧 6 线路实测 358 个），全量 14 天更慢；因此新增有界 `--max-log-jobs` 选项
     （非完整采集，会显式标 degraded）。
- 最终全分支评审修复（`fb055e5`，均有测试）：多槽位 missed 槽位通过 `slot_coverage` 暴露（`npu_nightly_pr` 真实 28 期望 /
  26 met / 2 missed / 0 pending，missed 为本地 2026-12-11 04:00 与 2026-12-12 04:00）；排除分析与推荐 job（当前 3 线路快照发布
  1,239 jobs，`site/api` 中无这些 job 名）；矩阵行持续失败标记（14 天 48 行中 13 行，7 天 9 行）；`log_available`/`log_parsed`
  分离（当前快照 11 个已取日志全部解析；1 个获取失败为 unavailable）；单 job 解析异常隔离；job 列表获取失败时每日计数显示 `—`；
  发布文件 0644；`pyproject.toml` 打包与 `pythonpath` 修复（干净副本 + 新 venv 验证）。

**真机冒烟摘要（2026-12-24，真实 GitHub 数据，非 fixture；移除 NVIDIA 线路后重采）**

- 当前 `site/` 快照 = `--days 14 --max-log-jobs 6`（`generated_at=2026-12-24T09:09:09.950224Z`，耗时 **856.2s**，exit 0）：
  **53 runs / 1,239 jobs**（仅 NPU 3 线路）；日志 fetched **5** / cached **6** / errors **1**；
  3 条 warnings（2× `LOG_FETCH_CAPPED` + 1× `LOG_FETCH_FAILED`）；`config.backfill_days=14`；`runs/` 下 53 个 run 详情文件
  （已清理 36 个旧快照遗留的 NVIDIA run 文件）；`jobs_detail_coverage = {with_jobs: 53, completed: 53, failed_fetches: 0,
  missing_logs: 1, unparsed_logs: 0, logs_fetched: 5, logs_cached: 6, jobs_total: 1239}`。
- 窗口 counts（7d / 14d）：`npu_nightly` 7/14、`npu_nightly_pr` 14/26、`npu_image` 6/13。通过率（14d）：
  `npu_nightly` 0/14=0.0%；`npu_nightly_pr` 16/25=64.0%（1 other）；`npu_image` 13/13 builds=100.0%。
  7d 通过率：0.0% / 53.8%（7/13，1 other）/ 100.0%。
- **槽位覆盖（14d，真实）**：`npu_nightly` 14/14/0/0；`npu_nightly_pr` **28 期望 / 26 met / 2 missed / 0 pending**
  （missed 本地 2026-12-11 04:00、2026-12-12 04:00）；`npu_image` 14/13/0/1（pending 本地 2026-12-24 22:00）。
  7d：`npu_nightly` 7/7/0/0；`npu_nightly_pr` 14/14/0/0；`npu_image` 7/6/0/1。矩阵 14d `missing` 单元为 0，
  因为两个 missed 槽位所在日期另有另一槽位的 run（矩阵 cell 表示 run/job 结果，不覆盖）；missed 由线路卡
  （`Missed slots: 2`）、日报（12-11/12-12 `Missed slots: 1`）和矩阵顶层 `slot_coverage` 暴露。当天 16:00 本地槽位已被新
  `npu_nightly_pr` run `51542955395` 满足，故不再有 pending。
- **矩阵/持续失败**：48 行（`npu_nightly` 29、`npu_nightly_pr` 13、`npu_image` 6）；14d 单元 pass 485 / fail 87 / skip 41 /
  conditional 26 / not_scheduled 33；7d pass 235 / fail 60 / skip 21 / conditional 14 / not_scheduled 6；
  `persistent_failure` 14d 13 行（7d 9 行），示例：`npu_nightly/multi-node-mix-poc`（8 fails）、
  `npu_nightly/nightly-acc-test-2-npu-a3`（8 fails）、`npu_nightly/nightly-test-1-npu-a3`（5 fails，trailing 1）、
  `npu_nightly_pr/multimodal-gen-test-4-npu-a3`（3 fails，trailing 1）。
- **排除 job**：当前 53 个 run 详情与 `status-days-*.json` 均无 `Analyze failure report` /
  `cross-reference failures with recommendations` / `Recommend tests from coverage` / `recommend-tests-from-coverage`；
  `pr-test-npu / check-changes`、`set-image-config`、`pr-gate`、`Build sgl-router` 保留；
  `npu_nightly` run `48588954126` 的 `check-all-jobs`、`set-image-config`、`Build sgl-router` 保留。
- **真实日志解析**：已取 11 个日志（6 个缓存 + 5 个新下载）全部解析出 Test Summary/TIMINGS（`unparsed_logs: 0`）；
  1 个 `npu_nightly_pr` 日志（`extra-b-test-16-npu-a3`，job `159296283838`）在 4 次尝试后仍超时失败，保持
  `log_available: false` / `log_parsed: false`、测试数 `null`，记 `LOG_FETCH_FAILED`；其 job 结论为 success、链接保留。
  其余 test-like job 因 `--max-log-jobs 6` 未取日志，测试数保持未知（`null`/`—`）。
  - `npu_nightly` 最新 run `51377200404`：35 jobs（28 success / 5 failure / 2 skipped）；6 个已解析（`nightly-test-1-npu-a3`
    29/30、失败文件 `test/registered/npu/.../speculative_inference/test_npu_ngram_mla.py`、`exit code 1`；`nightly-test-2-npu-a3`
    14/14；`nightly-perf-test-2-npu-a3` 10/10；`nightly-perf-test-16-npu-a3` 1/1；`nightly-perf-test-4-npu-a3` 2/2；
    `nightly-test-8-npu-a3` 3/3）；Tests 合计 59/60。
  - `npu_nightly_pr` 最新 run `51542955395`：27 jobs（22 success / 2 failure / 3 skipped）；5 个已解析（`extra-a-test-npu`
    89/89、`extra-b-test-2-npu-a3` 6/6、`extra-b-test-8-npu-a3` 2/2、`extra-b-test-1-npu-a3` 4/4 与 3/3），Tests 合计
    104/104；3 个 Summary/TIMINGS mismatch warnings（6/6 vs 8/8、4/4 vs 17/17、3/3 vs 16/16）；1 个日志获取失败（见上）。
  - `npu_image` 最新 run `51352399681`：6 个 build/merge job（4 build + 2 merge），14d 13/13 builds success；无测试数。
- 浏览器冒烟：移除 NVIDIA 线路**之前**的最终评审修复 smoke 为 **23/23** 通过（详见 review log §3.9，历史证据）；当前 3 线路快照由
  采集、pytest/JS 测试与快照一致性检查验证。页面 Bootstrap 布局对齐 AMD 的 UI 任务将另行执行并补新浏览器冒烟。
- **未做 / 后置**：完整 14 天**全量日志**回填（本次 11 个已取日志：5 新下载 + 6 缓存 + 1 失败；默认无 cap 回填预计数小时）。
  其余限制见 README「Known limitations and deferred work」与 review log §3.7/§3.9。

**已知限制 / 待决**

- 1 个 `npu_nightly_pr` 日志获取失败（blob 存储读超时，重试 4 次后仍失败）：保持未知并记 `LOG_FETCH_FAILED`，不写 0；
  再次运行会复用已有缓存并只重试该日志。
- 线路状态：有 `slot_coverage` 时，missed → `Missed`、仅 pending/无期望槽位 → `Not scheduled`，不再显示 `Unknown`；矩阵仍只为观察到
  job 的线路建行；无 `slot_coverage` 且无矩阵行的旧/残缺快照才显示 `Unknown`。
- 矩阵中尚未到期的槽位仍显示 `not_scheduled`（矩阵无 `pending` cell 状态）；卡片显示 `N slot(s) pending`，矩阵顶层 `slot_coverage`
  计入 pending。
- 真实 job 列表获取失败未在本次采集出现；`run_count > 0 && jobs_total == 0` 时每日计数显示 `—`、`JOB_FETCH_FAILED` warning 保留，
  由 JS/unit 测试覆盖。
- 真实 running 仍未命中（采集时刻无 in_progress run）；missed 槽位已真实命中（`npu_nightly_pr` 2 个）；`missing` 矩阵单元仍为 0
  （missed 槽位所在日期另有 run，覆盖对象见上）。
- `site/api/nightly-ci/runs/` 不会自动清理旧快照遗留的 run 文件：移除线路后本次手动删除了 36 个 NVIDIA run 文件；后续可考虑在
  exporter 增加按当前 snapshot 清理/裁剪旧 run 文件（未在本次范围）。
- 后置 UI/范围：run 搜索/状态筛选、趋势图 hover 链接、30d、Copy/CSV、时区切换、GitHub Status、localStorage；`base_path` 非空
  仅 builder 单测、未做浏览器冒烟；仅本地预览，未做部署/定时/专用 token/CI workflow。
- 浏览器冒烟为本地未提交证据（`.superpowers/` gitignored）；提交内的覆盖是 pytest + JS 单测 + loopback e2e。

**下一步建议**

1. 在网络允许时分批跑完整 14 天全量日志回填（或提高 `--max-log-jobs`/按线路分批，利用缓存续跑），核对 `jobs_detail_coverage`。
2. 按 `AGENTS.md` 的 UI/功能标准完成页面 Bootstrap 布局对齐 AMD Nightly CI 的任务（含新 3 线路快照的浏览器冒烟/截图）；本文件/README
   只记录数据与配置现状。
3. 决定生产部署/定时刷新/专用 token 方案，并验证非空 `base_path` 托管。
4. 其他页面（Coverage / Day-0 / NPU PRs）等业务规则确认后按同一采集/静态页模式推进。
5. 可选改进：矩阵 `pending` cell 状态、run 搜索/状态筛选、`source.commit` 如未来需要可按 run 汇总、exporter 清理旧 run 文件；
   线路级日程状态已由 `slot_coverage` 实现。

## 4. 已确认的表结构和判断口径

### 4.1 功能清单结构

每个页面一个 sheet，主表 12 列：

1. 页面
2. 功能模块（页面原文）
3. 页面上的效果
4. AMD 最初数据源
5. AMD 怎么处理成 JSON
6. 昇腾能否做
7. 缺什么
8. 为什么缺
9. 怎么处理
10. 找谁
11. 工作量
12. 建议第几期

“昇腾能否做”只用 4 档：

```text
能 / 部分能 / 不能 / 待确认
```

其他规则：

- 不包含任何验证列、验证表、验证链接
- 附加表：`先看这页`、`数据源细节`、`源头链接`
- 主表只写到“源头 → 怎么解析 → JSON”，函数名/字段名放到 `数据源细节`
- AMD 专用页面写“不能”，原因里说明；MILES 等未确认写“待确认”
- 缺口拆成“缺什么 / 为什么缺 / 怎么处理 / 找谁”

### 4.2 Day0 关键结论

- NPU recipe **已经存在**，不是从零开始
  - 在 SGLang Cookbook JSX 中，通过 `hw=a3` / `a5` 选择
  - 例：`docs/src/snippets/configs/deepseek-ai/deepseek-v4_1.jsx`
  - DeepSeek-V4.1 的 A3/A5 cells 已有，部分 `verified: true`
- NPU 还需要自己的 **NPU-Excluded** 规则
  - 可参考 AMD 的 NVIDIA-only/CUDA-only/control-plane 分类
  - 不能照抄，需要 NPU 确认
- 排除之后，**NPU Gap 规则很明确**：
  ```text
  NPU Gap = NPU 可比 NVIDIA 测试 - 有 enabled register_npu_ci 的测试
  ```
- 不需要再讨论新 Gap 公式；需要定义的是 excluded 规则和计数口径
- NPU runner **已经有模型权重缓存**
  - 所以 Model Inventory 不是 NPU Day0 卡点
  - 不需要为了下载/预热模型再单独卡这个
- CI Monitor / failure analysis 第一阶段可以先不做
- AMD Day0 中 recipe image / checkpoint 是文档/产物层面的就绪信息，不保证与 CI 实际使用的镜像/权重一致
- Day0 还需要业务确认：
  - 模型名单
  - required recipe cells
  - NPU workflow 清单和 job 分类
  - NPU image/CANN/checkpoint 来源
  - NPU-Excluded 规则

### 4.3 Coverage 关键结论

NPU 当前已有基础数据：

```text
NPU 总登记：358
NPU 已启用：337
NPU 已禁用：21
per-commit：135
nightly：202
suite：32
```

已可做：

- Backend Summary
- Tests by Folder
- Disabled Tests
- Recently Added Tests
- Show details / 筛选

NPU 仍缺：

- NPU 自己的 Coverage 头条
- NPU Tier 映射（core/extra/kernel）
- NPU-Excluded 规则
- NPU Gap 计算
- NPU 历史快照 → Trends / detail by day
- NPU 页面文案（AMD → NPU）

页面本身的问题：

- Headline 实际是 registered，但页面 footnote 写 enabled
  - 当前 1309/1342 = 97.5%（registered）
  - enabled 口径应为 1232/1333 = 92.4%
- 页面有 `Coverage detail by day`，当前功能清单 11 行没有
- 当前清单里 `Test Tiers` 重复两行，应合并
- `AMD-Excluded` / `Not on AMD` 要区分：
  - AMD-Excluded = 主动不比，不算 gap
  - Not on AMD / NVIDIA Gap = 可比但没启用，算 gap
- 计数单位：
  - 唯一文件数
  - 登记条数
  - 两者不能混用

### 4.4 Benchmark 关键结论

页面有 7 个 Tab：

1. AgentX
2. MI355X vs NVIDIA（`GenAI Inference Progress`）
3. Fixed-Length
4. Performance
5. Trends
6. AMD vs NVIDIA
7. Data

另有：

- 7d/14d/30d
- Summary cards
- Copy / CSV / 图表导出

数据文件：

- `api/benchmark/agentx.json`
  - AgentX 曲线、run、points、InferenceX 参考
- `api/benchmark/inference-progress.json`
  - MI355X vs B200/B300、GenAI Gaps
- `api/benchmark/perf-data-days-7/14/30.json`
  - Performance、Trends、Compare、Data、Fixed-Length
  - 当前 platform 只有 AMD / NVIDIA

AMD 当前 7 天 perf-data：

```text
478 条 run
83 个模型
AMD 427
NVIDIA 51
fixed-length 45
```

AgentX 当前：

```text
6 条曲线
37 个 run
```

GenAI Inference Progress 当前：

```text
48 行
B200/B300 两个 baseline
4 个场景：1k/1k、8k/1k、70k/300、agentx
```

NPU 现状：

- NPU 有性能测试和 `npu-metrics-*` artifact
- 有 `nightly-perf-test-2/4/16-npu-a3`
- 有 `nightly-test-npu.yml`、`nightly-test-npu-e2e-multi-node.yml`
- 但 Benchmark 的 `perf-data` 里没有 NPU 记录
- 没有 NPU AgentX / InferenceX 曲线
- 没有 NPU GenAI Progress baseline
- 没有 NPU fixed-length + GSM8K gate
- 没有 NPU perf 历史 → Trends

NPU Benchmark 能做/不能做：

- **接入 NPU perf 后可做：** Performance、Data、Summary、7d/14d/30d、Copy/导出、NPU vs NVIDIA
- **暂时不能做：** AgentX、GenAI Inference Progress、Fixed-Length、Trends（缺历史）

NPU 必须补：

- `npu-metrics-*` → 统一 `perf_runs`
- 字段：`platform=NPU`、`hardware=A3/A5`、`cann_version`、吞吐/延迟/ITL/TTFT 等
- 页面增加 NPU 平台和 `NPU vs NVIDIA`
- 之后再补 Fixed-Length / Trends / AgentX / GenAI Progress

### 4.5 当前清单中已知需要更新的地方

`昇腾SGLang-CI看板-功能清单-全页面.xlsx` 是最新全量表，但以下内容还要同步修正：

1. Day0 里仍按旧理解写了“NPU model inventory 未生成 / NPU recipe 不存在”的行，需要改成：
   - NPU recipe 已有，缺接入
   - runner 已有权重缓存，model inventory 不是 Day0 卡点
2. Benchmark 页 11 行存在重复/错位：
   - 两个 Fixed-Length
   - 两个 Performance（第二个实际是 AgentX 控制）
   - 两个 Raw Performance Data（第二个实际是数据采集与归一化）
   - 缺少 Trends Tab、AMD vs NVIDIA Tab、Summary cards、GenAI Gaps
   - 所有行的数据源写成 nightly-benchmark-amd 不准确
3. Coverage 页缺 `Coverage detail by day`，Test Tiers 重复

## 5. 现在准备做什么

> 历史记录（2026-12-23 调研阶段的实现建议）：Nightly CI 已按此实现并验收，当前状态见 §3.1 与 `README.md`；
> 其他页面仍待业务确认后再推进。以下内容保留作为当时的决策背景。

建议实现顺序：

### 第一步：锁定数据模型和页面范围

优先做 Coverage 或 Summary 其中一个页面：

- Summary：聚合现有各页数据，最快看到整体
- Coverage：数据结构已验证，已有 NPU backend 数据，最容易做闭环

如果先做 Coverage，需要先定：

1. NPU 的 tier 映射
2. NPU-Excluded 规则
3. Coverage headline 口径：enabled 还是 registered
4. NPU 历史快照和 Trends 决定做不做

### 第二步：做 NPU 数据采集

优先级：

1. Coverage：测试登记 → coverage JSON
2. Day0：recipe cell → required cells、NPU CI job 映射
3. Benchmark：npu-metrics → perf_runs
4. 其他页面后续

### 第三步：按页面做 UI

每个页面沿用 AMD 页面结构，但把 AMD 文案/平台换成 NPU：

- 页面标题和导航
- 数据源说明
- NPU 列/平台
- 缺口和状态
- 不保留 AMD 专用项

## 6. 旧 session 处理

- 不要删除旧工作区/旧 session，先保留
- 切换后以本文件 + 仓库文件为唯一交接源
- 新 session 不依赖旧聊天历史
- 如果旧聊天里有但本文件没写的内容，本文件视为当前决策

## 7. 新 session 启动提示

见同目录：

```text
NEXT_SESSION_PROMPT.md
```

把该文件中的提示复制到新 session 第一条消息即可。
