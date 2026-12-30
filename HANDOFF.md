# Ascend SGLang CI Dashboard · Handoff

> 2026-12-25：为移除内部业务/调研资料，main 与 
eat/nightly-ci 的历史已重写并 force-push；文档中提到的旧 commit SHA 均为重写前引用。
> 最后更新：2026-12-24（Nightly CI 实现、验收与全分支评审修复完成；同日按用户新标准移除 NVIDIA 线路，NPU 3 线路快照已重采；同日按用户「1:1 照抄 AMD」标准完成 Nightly CI 页面 AMD 克隆并通过真实快照浏览器冒烟；当前状态见 §3.1）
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
> **同日 UI 克隆**：按用户新标准（根 `AGENTS.md`；用户原话「直接照抄 AMD 这个页面都行，不需要你发挥」），Nightly CI 页面已 1:1 克隆 AMD Nightly CI 页面：
> 本地化 Bootstrap 5.3.0 / Bootstrap Icons 1.11.0 / AMD `style.css` / Chart.js 4.6.3；旧 line cards、旧 warning strip、底部 `How to read this page` 说明区已移除；AI 报告区（Cause & Fix / CI Monitor Daily Report / CI Failures by PR Author）因上游未采集而缺省；NPU 3 线路，无 NVIDIA。
> 验证：pytest **673 passed, 2 skipped**；Node **42 passed**；真实快照 headless Chrome 冒烟 **80/80**；证据见 `.superpowers/sdd/2026-12-24-nightly-ci/ui-clone-amd-report.md`、`ui-clone-smoke.txt` 与 `ui-clone-amd-*.png`（gitignored）。
> 新 session 请先读 `README.md`（安装/采集/构建/预览/测试命令 + UI 说明）、本文件 §3.1（当前状态、真机结果、限制与下一步）以及
> `docs/design/04-review-log.md` 的 §3 验收记录（6 线路历史证据，已加注含 §3.9 更正）。`NEXT_SESSION_PROMPT.md` 是调研阶段的启动提示，仅作历史参考。

当前阶段：**四页框架 v1 已搭建（分支 `feat/nightly-ci`）：Nightly CI 完整实现并 1:1 克隆 AMD；Coverage、NPU PRs 已接真实数据并完成页面；Day-0 为 pending 页面 + cookbook recipe 解析器；业务确认表现有 10 项（P-01~P-10；P-02 流水线已答复；P-10 为 2026-12-25 临时模型口径；P-01/P-03/P-04~P-10 待确认）。Day0 当前按 P-10 显示 13 个有专属 CI 的临时模型。**

## 2. 项目范围

- 参考对象：AMD SGLang CI 看板（`https://rocm.github.io/sglang-ci/`）
- 目标：做一个昇腾 NPU 对应的 CI 看板
- 范围：只看上游 `sgl-project/sglang` 的 NPU CI；按 2026-12-24 用户新标准，NPU 看板只展示 NPU 线路，NVIDIA 对比线已移除
- 不包含：`Ascend/sglang` fork

## 3. 当前主要产出

在 `/home/lxb/project/ascend-sglang-ci-dashboard/` 下：

> 以下业务/调研文件（`昇腾SGLang-CI看板*`、`AMD-Day0-*`）**仅本地保留**：已加入 `.gitignore`，从 `main`/历史中清除并 force-push，不在公开仓库。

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
- 测试基线（2026-12-24，AMD UI 克隆后）：`python -m pytest -q` → **673 passed, 2 skipped**（2 个 skip 为 Windows 上跳过的
  POSIX 文件权限测试）；`node --test tests/js/nightly-render.test.mjs` → **42 passed**（Node 为 dev-only）；真实快照 headless Chrome
  冒烟 **80/80**（本地证据 `ui-clone-smoke.txt`）。e2e 用 fixture + loopback HTTP，不访问外网。干净副本 + 新 venv 已验证
  `pip install -e ".[dev]"`、`import collector`、裸 `pytest`。
- UI 克隆提交：`style: clone AMD Nightly CI page for NPU dashboard`（`feat/nightly-ci`）；文档更新：README（UI/口径/构建/限制）、
  `docs/specs/002-nightly-ci/spec.md` §7（界面线框）、`docs/design/01-architecture.md`（Nightly 线框）、`docs/design/05-decisions.md` §6。

**已实现范围**

- 3 条 NPU 线路：`npu_nightly`（test）、`npu_nightly_pr`（test）、`npu_image`（独立 `image_build` 线，仅 build/merge job，
  无测试数，不进测试通过率/趋势）；只统计 `event=schedule`；配置/状态/矩阵/run 详情均不含 NVIDIA 线路。
- UI（AMD Nightly CI 1:1 克隆，2026-12-24）：本地化 Bootstrap 5.3.0 CSS/JS + Bootstrap Icons 1.11.0 CSS/字体 + AMD `style.css`
  （light-only 适配）+ 本地 Chart.js 4.6.3；蓝色 navbar（NPU 等价页签，未来页 disabled + Coming soon；GitHub 下拉动态链接）、
  static-banner、Last Updated（Asia/Shanghai 绝对时间）+ 固定时区徽章、`Nightly CI Health` header + 7d/14d + refresh + 3 个
  NPU workflow Actions（PR Test / Nightly / Release Docker Images）。左 `col-lg-6`：Daily Run Overview（line filter / Hide trend /
  selected-run 徽章 / 选中 run 的 6 KPI / 每条 scheduled run 一行并按日期 rowspan 分组 / run 链接 / Image build 标签 /
  missed-pending 徽章 / Scheduled 占位行 / 行点击与键盘选中）+ Pass Rate Trend（Pass Rate/Duration 切换、Last N days、180px、
  仅测试线）；右 `col-lg-6`：Test Results（run-select / Hardware / Only failed / job 表 Job Name-Status-Duration-Tests-Files-Log /
  可展开文件详情 / 日志状态提示 / run meta / run 404 + Retry）。全宽 Job Status Matrix（Show passing jobs 与 Only failed 互逆
  联动、Hardware、线路按钮、sticky Task、分组头、8 种符号 + 图例 + tooltip、测试数、`Persistent failure (N fails)` 高亮、
  fail 格链 job 日志、底部 slot coverage 条）。警告为一个折叠 Bootstrap `alert-warning`；loading/error/empty/degraded/404；
  英文界面；无外部 CDN/外链资源。旧 line cards、旧 warning strip、底部说明区与 AI 报告区均已移除/缺省。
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
  因为两个 missed 槽位所在日期另有另一槽位的 run（矩阵 cell 表示 run/job 结果，不覆盖）；missed 由矩阵底部 slot coverage
  （`Missed slots: 2` + 本地时间）与 overview 行（12-11/12-12 `Missed slots: 1`）暴露。当天 16:00 本地槽位已被新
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
- 浏览器冒烟：AMD 克隆后用真实 3 线路 7d/14d 快照跑 headless Chrome 冒烟 **80/80** 通过（`ui_clone_smoke.py`，本地证据
  `ui-clone-smoke.txt`、`ui-clone-amd-*.png`）：行点击/键盘选择 + KPI、line filter、run select、trend Pass Rate/Duration、
  Hide trend（localStorage 跨刷新）、矩阵 Show passing/Only failed/Hardware/线路按钮、警告展开、14d missed slots（行徽章 +
  slot coverage 26/28 + 2026-12-11/12 04:00）、500px 无横向溢出、loading/error/empty/404、无 console error、DOM 无 NVIDIA/NV。
  移除 NVIDIA 线路前的最终评审修复 smoke 23/23 为历史证据（review log §3.9）。
- **未做 / 后置**：完整 14 天**全量日志**回填（本次 11 个已取日志：5 新下载 + 6 缓存 + 1 失败；默认无 cap 回填预计数小时）。
  其余限制见 README「Known limitations and deferred work」与 review log §3.7/§3.9。

**已知限制 / 待决**

- 1 个 `npu_nightly_pr` 日志获取失败（blob 存储读超时，重试 4 次后仍失败）：保持未知并记 `LOG_FETCH_FAILED`，不写 0；
  再次运行会复用已有缓存并只重试该日志。
- 线路状态：旧 line-chip 状态（Good/Warn/Failed/Missed/Not scheduled）随 AMD 克隆移除；槽位 `slot_coverage` 由 overview 行 /
  `Scheduled` 或 missed 占位行 / 矩阵底部 slot coverage 条呈现；矩阵仍只为观察到 job 的线路建行；无 cell/日程证据时矩阵 cell 才显示
  `unknown`。
- 矩阵中尚未到期的槽位仍显示 `not_scheduled`（矩阵无 `pending` cell 状态）；overview 显示 `Scheduled` 占位行（下一槽位时间 /
  `N slot(s) pending` 徽章），矩阵底部计入 pending。
- 真实 job 列表获取失败未在本次采集出现；`run_count > 0 && jobs_total == 0` 时 run 行/KPI 的 job 计数显示 `—`、
  `JOB_FETCH_FAILED` warning 保留，由 JS/unit 测试覆盖。
- 真实 running 仍未命中（采集时刻无 in_progress run）；missed 槽位已真实命中（`npu_nightly_pr` 2 个）；`missing` 矩阵单元仍为 0
  （missed 槽位所在日期另有 run，覆盖对象见上）。
- `site/api/nightly-ci/runs/` 不会自动清理旧快照遗留的 run 文件：移除线路后本次手动删除了 36 个 NVIDIA run 文件；后续可考虑在
  exporter 增加按当前 snapshot 清理/裁剪旧 run 文件（未在本次范围）。
- 后置 UI/范围：Copy as image、30d、Copy/CSV、时区切换（页面固定 Asia/Shanghai）、趋势 hover 链接、run 搜索/状态筛选、
  AI 报告区（Cause & Fix PRs / CI Monitor Daily Report / CI Failures by PR Author，上游未采集）；GitHub 下拉/页脚链接已加（由快照
  动态填充）、Hide trend 已用 localStorage；`base_path` 非空仅 builder 单测、未做浏览器冒烟；仅本地预览，未做部署/定时/专用 token/
  CI workflow。
- 浏览器冒烟为本地未提交证据（`.superpowers/` gitignored）；提交内的覆盖是 pytest + JS 单测 + loopback e2e。AMD 克隆冒烟与截图
  在 `.superpowers/sdd/2026-12-24-nightly-ci/`（`ui-clone-amd-report.md`、`ui-clone-smoke.txt`、`ui-clone-amd-*.png`）。







**Day-0 PR 归属 / Cookbook / NPU tests（2026-12-26）**
- PR 归属（`f0bf340`）：身份只认 `label:npu`；标题模型别名归属；base-only→该 base 全部变体；多模型命中；不用 `deepseek` label；不做 day0 指标；`revert*` 仅 badge；1 年 merged+open；无 all-PR 分母。真实 1,547 merged + 619 open；81 PR 多模型；行 `X merged · Y open / N NPU PRs naming it`；detail 列 PR。规则见 `docs/design/05-decisions.md` §9、`07-day0-pipeline-models.md` §7。
- Cookbook（`6b22e28`）：12/13 模型 `cookbook_url` 指向 docs.sglang.io cookbook 页；`Recipe source` 单独保留 GitHub recipe；Moonlight 无 cookbook 页（`no cookbook page`）。
- NPU tests（`6b22e28`）：从本地 clone `test/registered/npu` 的 `register_npu_ci`（181 files/226 regs）+ nightly 多机 matrix 16 cases；按 basename 别名归属；47 unique files / 49 model-file attributions（43 scheduled / 6 not）；`model.tests` 含 path/kind/suite/scheduled/disabled；Qwen3-8B 含 `qwen3_ffn_prefetch`；Kimi-K2.6/VL、Qwen3.5-9B、Qwen3-32B/VL、GLM-4.x/5.1/5.4、DeepSeek-V3.2、Wan/Qwen-Image、generic 排除。
- 测试：Day-0 **101 passed, 1 skipped**；全量 **1032 passed, 4 skipped**；Node 68；真实 provisional smoke **122/122**，fixture 33/33，P-09 22/22；报告 `.superpowers/sdd/2026-12-25-amd-parity/day0-cookbook-tests-report.md`。
- 仍未变：P-01/P-10（最终名单）、P-09（required cells）、P-03（checkpoint）pending；6/13 无精确 recipe；Cause/Fix、deployment、CI image、HF 仍占位；`pr-test-npu` per-PR 数据不在 Nightly 快照（已注明）。

**Day-0 P-10 临时模型（2026-12-25，`2583f91`）**
- 用户指示：先按“有专属 CI 的模型”展示 Day-0，暂时如此，后续仍要业务确认；已写入 `待业务确认` **P-10**。
- 13 个临时模型：DeepSeek-V4 Flash / V4 Pro / V4.1 Flash；GLM-5.3 / GLM-5.3 Flash / GLM-5 Top64 pruned / GLM-5.2；Kimi-K3；Qwen3.6-27B / Qwen3.6-35B-A3B / Qwen3.5-397B / Qwen3-8B；MoonshotAI Moonlight-16B-A3B。
- 真实快照（2026-12-25T12:46Z，sglang `bc1feb5`）：13 models · 11 passing / 2 failing · CI **33/36 = 91.7%** · 7/13 有精确 recipe · 6/13 recipe missing · `required_cells=null`；pending `[model_list, required_cells, checkpoint_source]`（P-01/P-09/P-03）；`models_provisional:true`、`available:true`。
- CI 映射：直接 suite + 多机 `suite+case` 精确匹配（16 个 case，覆盖 V4 Pro / GLM-5.3 / 5.3 Flash / Kimi-K3 / Qwen3.5-397B 等）；`extra-*` 来自 nightly-pr；`pr-test-npu` per-PR 数据不在 Nightly 快照（已在页面注明，不伪造）；`full-*` 手动排除。
- 测试：pytest **1001 passed, 4 skipped**（PR 归属后）；Node 68；Day-0 smoke 74/74（provisional real）+ P-09 fixtures 22/22/33/33；截图/证据 `.superpowers/sdd/2026-12-25-amd-parity/day0-provisional-*`。

**Day-0 P-02 / P-09（2026-12-25）**
- P-02 已答复：Day0 先对接 `nightly-test-npu.yml`、`nightly-pr-test-npu.yml`、`pr-test-npu.yml`；full-test-npu 手动单独/不计（NQ-04）。`config/day0_models.yml` 已设 `workflows_pending:false`；Day0 pending 不再包含 workflows。
- 新增 **P-09 Required recipe cells**（原表 Day-0 B4）：模型有多个 recipe 方案时，哪些 recipe/cell 必须覆盖？当前实现暂按匹配 recipe 的全部静态 A3/A5 cells（14 recipes/40 NPU cells，36 verified/4 unverified；6 个动态/无静态 cells recipe 和 A2 不计）作为 required，**属临时口径**；API `pending=[model_list, required_cells, checkpoint_source]`，`summary.required_cells` 全 null；已写进 `待业务确认` P-09 并提交 `9f878e0`。
- 测试：pytest **996 passed, 4 skipped**；Node 68；Day0 smoke 104/104（真实 pending/error/copy）、P-09-resolved fixture 33/33、P-09-pending fixture 22/22。

**内部资料仅本地（2026-12-25）**
- 用户要求 `昇腾SGLang-CI看板*`（含需业务确认事项.xlsx、调研报告、样例/功能清单）与 `AMD-Day0-昇腾缺口-流程图.png` 只保留本地、不提交远程。
- 已加 `.gitignore`（`昇腾SGLang-CI看板*`、`AMD-Day0-*`）；`git rm --cached` 并从所有历史提交中重写（filter-branch --index-filter），force-push `main` 与 `feat/nightly-ci`；本地文件保留并另备份于 `C:/Users/lxb/.dsh/tmp/internal-docs-backup`。
- 验证：远程 root 无这些文件；`main` 历史无这些路径；当前分支/历史干净。**注意**：GitHub 对旧的无引用 commit 可能仍按 SHA 短暂/缓存可访问（如旧 `b1e09a1`），如要求彻底不可访问需删除重建仓库或联系 GitHub Support 清理缓存。

### 3.3 AMD 前端完全对齐（Option A，2026-12-25）与上线

- 用户选择 A：结构/布局/模块/控件/交互/视觉 1:1 对 AMD；NPU 真实数据；缺数据保留 AMD 槽位空态/pending；AMD-only 模块默认保留空位（含 Nightly AI 报告），不造数。方案/验收：`docs/plans/2026-12-25-amd-full-parity.md`。决策：`docs/design/05-decisions.md` §8；`AGENTS.md` addendum。
- 提交（main）：`361f1e8` 共享壳；`89b5ddc` Coverage；`480cd51` Nightly；`0b978e8` NPU PRs；`b62e79b` Day-0；`html2canvas@1.4.1` 本地 vendor 随 Coverage 提交。
- 验证：pytest **992 passed, 4 skipped**；Node **68 passed**；页面 smoke Coverage 164/164、Nightly 60/60、NPU PRs 128/0、Day-0 90/90 + fixture 33/33；1440/500 无溢出（证据 `.superpowers/sdd/2026-12-25-amd-parity/` 与 `2026-12-24-nightly-ci/`）。
- 上线状态：公开仓 `https://github.com/li159362/ascend-sglang-ci-dashboard`；Pages `https://li159362.github.io/ascend-sglang-ci-dashboard/`；`SGLANG_READ_TOKEN` 已设；首次 seed run `51720110450` 成功（~28min）；Cloudflare Worker `ascend-dashboard-cron` 已配置（`*/20`），warm run 约 **3m11s–3m13s**，2026-12-25 06:40/07:00/07:20 UTC 连续成功。20 分钟节奏已实际跑通。
- 主要 P2/仍待业务：Coverage card 4 因 NQ-15 仍为 Disabled Tests（AMD 为 All Registrations）、NPU Excluded/Gap/Tier pending；NPU PRs 其他 repo（P-04）、sections（P-05）为 AMD 形状 pending 槽位，Co-auth/Review/Merged/Updated 为 `—`（未采集）；Day-0 模型/CI/checkpoint（P-01..P-03）为 pending；Nightly AI 报告/Cause PR/In-flight fix 为空位；共享壳保留 8 个 NPU tab（不复制 AITER/Mono/MILES/AMD Bot）；visitor `—`。

**部署进展（2026-12-25）**
- 公开仓已创建：`https://github.com/li159362/ascend-sglang-ci-dashboard`；`main` 已推送（含 `feat/nightly-ci`）；Pages 已按 workflow 模式启用，目标 `https://li159362.github.io/ascend-sglang-ci-dashboard/`。
- `.github/workflows/collect-deploy.yml` + `deploy/cloudflare-worker/` 已提交；`build_site.py --base-path` 支持项目 Pages 路径；导航链接为 `/ascend-sglang-ci-dashboard/...`。
- 当前 workflow 为 `disabled_manually`：等用户创建 `SGLANG_READ_TOKEN`（repo secret）后先手动 seed 一次（NPU 冷 ~37min），再启用并部署 Cloudflare Worker（免费 Cron `*/20`）+ `GH_DISPATCH_TOKEN`（Actions: write）。
- 尚未完成：secret/Worker 部署、首次全量 seed、连续 3 个 20min 周期验收。方案见 `docs/design/06-deployment-plan.md`。

**下一步建议**

1. 在网络允许时分批跑完整 14 天全量日志回填（或提高 `--max-log-jobs`/按线路分批，利用缓存续跑），核对 `jobs_detail_coverage`。
2. ~~按 `AGENTS.md` 的 UI/功能标准完成 Nightly CI 页面 AMD 克隆~~ **已完成（2026-12-24）**；剩余后置项：Copy as image、时区切换、
   趋势 hover 链接、AI 报告区（上游未采集）、run 搜索/状态筛选、非空 `base_path` 浏览器冒烟。
3. 决定生产部署/定时刷新/专用 token 方案，并验证非空 `base_path` 托管。
4. 等待 `待业务确认` sheet 的 P-01/P-03/P-04~P-10 业务答案（P-02 已答；P-10 为临时口径）：最终模型名单和 P-09 required cells 到位后替换临时模型数据；其他仓库/PR sections 到位后补 NPU PRs；Excluded/NPU tier 到位后补 Coverage gap/tiers；之后按同一配置化入口快速补齐。
5. 可选改进：矩阵 `pending` cell 状态、`source.commit` 如未来需要可按 run 汇总、exporter 清理旧 run 文件；矩阵 slot coverage 已暴露
   线路级 missed/pending。

### 3.2 多页框架 v1（2026-12-24）

**已完成**
- 共享壳与路由（`a89d3c1`）：`/coverage/`、`/nightly-ci/`、`/day0/`、`/npu-prs/`；AMD 顺序导航（4 个 enabled 链接 + 4 个 disabled tab）；`home_page=nightly-ci`；Bootstrap/图标/AMD 样式本地化。
- 业务确认（`7ff9f18`、`2beea0c`）：`补充确认事项` 21 项已回答并记录到 `docs/design/05-decisions.md` §7；`待业务确认` sheet 8 项（P-01~P-08）列明「当前先行处理 / 确认后落地」。
- Coverage（`abbd5df`）：collector + 页面 + 30/90 天历史 + Recently Added。真实 sglang `85f2e2f…`：NPU 272 enabled（297 registered/352 regs/21 disabled），NVIDIA 2,030 enabled，文件路径可比 1 → headline 0.05%，NPU-only 271；CUDA tiers core 554 / extra 280 / kernel 704 / unknown 492；90 天 91 点、30 天 31 点，Recently Added 1,369 changes。`npu_excluded`/`npu_gap` 与 NPU tiers pending，headline 带「excluded 未扣」说明。
- NPU PRs（`c01e02c`、`94ae006`、`e5d2f27`）：1 年 `label:npu` merged、open、upstream 背景线；初始冷跑 415 Search requests / 2227 s；**增量改造后（`e5d2f27`）**：upstream 历史 UTC 日缓存永久（仅最近 2 天刷新），merged 缓存 `data/cache/npu-prs/merged-cache.json`（30 天 recheck）；真实 warm run **14 requests / 64.5 s**（4 merged recheck + 7 open + 3 upstream），冷跑（upstream 已缓存、merged 首次）148 s / 35 requests；页面按 AMD PR Tracker 布局（By Section 为 Uncategorized/pending；2y 截断到 1y 并标注）。
- Day-0（`c533526`）：cookbook recipe 静态解析器（240/240 文件 → 185 configs、14 recipes/40 NPU cells、36 verified；A3 image 11/14、A5 2/7；219 unverified checkpoint candidates；动态字段不猜）+ AMD Day0 形状 pending 页面；API `available:false`、`models:[]`、`pending:[model_list, workflows, checkpoint_source]`，无假 0。
- CLI（`f5ee26e`）：`collect coverage|npu-prs|day0` 已接入；保留 nightly；`--history-days`/`--no-upstream`；`pyproject` 用 `--import-mode=importlib` 解决同名测试文件。
- 测试：`pytest -q` → **945 passed, 4 skipped**（页面实现提交时；CLI 新增 6 项后见最新）；Node 两套 → **73 passed**。页面冒烟：Coverage 111/111、NPU PRs 123/123、Day-0 pending 77/77 + fixture 22/22；截图与报告在 `.superpowers/sdd/2026-12-24-nightly-ci/`（`coverage-*.png`、`npu-prs-*.png`、`day0-*.png`、`*-report.md`）。

**仍待业务（页面已按 pending/空态处理；见 `待业务确认` sheet）**
- P-01 Day-0 模型名单；P-02 Day-0 对接 workflows（**已答复：Nightly Test / Nightly PR Test / PR Test；full-test-npu 手动单独/不计**）；P-03 Day-0 checkpoint 固定清单/来源；P-04 NPU PRs 其他仓库；P-05 PR sections 规则；P-06 Coverage NPU-Excluded 清单/工具；P-07 Coverage NPU tier 映射；P-08 规则 owner（可后补）；P-09 Day-0 required recipe cells 选择；P-10 **临时口径：先按有专属 CI 的 13 个模型展示（后续仍需业务确认）**。

**已知限制 / 下一步**
- Coverage 按文件路径匹配导致 headline 0.05%（1/2,030）仅代表文件交集，不是整体 NPU 覆盖率；NPU-Excluded 未扣、NPU tiers pending；cold 历史回填约 268 s，首次会批量拉 ~18k blob；`recently-added.json` 为带 `changes` 的 envelope。
- NPU PRs 仅主仓 `label:npu`；其他仓库/PR sections 待 P-04/P-05；首次全量回填约 37 min（366 个 upstream 日查询），之后历史 upstream 永久缓存、merged 只回看 30 天，warm run 约 65 s；`--no-upstream` 可更快；真实 PR 标题/labels 中原有的 NVIDIA/AMD/ROCm 文本按 label 规则原样保留。
- Day-0 已按 P-10 临时展示 13 个有专属 CI 的模型（11 passing / 2 failing，CI 33/36=91.7%）；P-01/P-09/P-03 仍待业务最终确认；7/13 模型有精确 recipe，6/13 无精确 recipe；required cells 仍按临时全部静态 A3/A5 cells（40 个，36 verified，4 unverified；6 个动态/无静态 cells recipe 和 A2 不计），`summary.required_cells` 保持 null。
- Nightly 仍为 3 NPU 线路、bounded 14 天日志快照（11 parsed、1 fetch failed）；完整 14 天全量日志回填、部署/定时/专用 token 后置。
- 未做：AI/报告区、Summary/Benchmarks/Docker Images/Runner Health、Copy/CSV、时区切换、run 搜索/状态筛选等（见 README）。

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

**Day-0 required 临时口径（2026-12-26，P-11；待业务确认表）**
- 业务暂无法确认 P-09；用户临时指示：required 先按 **模型/子模型 + 硬件规格**（当前 A3/A5；**A2 不排除**，范围 A2/A3/A5；当前 13 模型无 A2 recipe cells）；同模型同硬件多 quant/strategy/nodes 合并，quant 等作 metadata；未验证 cells 计入并标 verified=false；允许 No recipe；动态/无静态 cells 排除。
- 前提：补 multi-node hardware 归属——Nightly 多机 job 在 CPU controller 上运行，hardware 现为 null；当前多机 workflow 用 `image_a3`，应归 A3；否则 unknown、不计覆盖。
- 同时需按 AMD 语义拆 dedicated/shared：dedicated 决定 pass/fail；shared 只 coverage；当前 GLM-5.2、Qwen3.6-35B-A3B、Qwen3-8B 无 dedicated，应 shared_only。
- 记录位置：待业务确认表 P-11（工作表当前被 Excel 占用时，更新已备在 `C:/Users/lxb/.dsh/tmp/昇腾SGLang-CI看板-需业务确认事项-p11.xlsx`）；`docs/design/05-decisions.md` §12；`AGENTS.md` NPU-specific exception。

**P-11 实现（2026-12-26，`cca5bda` + `cb06699`；本地 commit，未 push）**
- required 临时按 模型/子模型 + 硬件（A3/A5 当前；A2 不排除；DeepSeek-V4 Flash/Pro 按 flash-official/pro-official 过滤；未验证计入；无 recipe 允许；动态/无静态排除）；P-09 formal pending。
- Nightly：per-line `multi_node_hardware: a3`（199 runs jobs + 36 matrix rows → A3；extra-a unknown）。
- Day0：dedicated/shared 拆分 → 22 dedicated / 14 shared；20/22=90.9%；8 passing / 2 failing（Flash、GLM-5.3）/ 3 shared_only（GLM-5.2、Qwen3.6-35B、Qwen3-8B）；矩阵 A2/A3/A5；required 13（covered 8 / missing 5 / shared_only 2 / passing 4 / failing 2 / not_required 26）；`summary.required_cells=13` provisional；P-01/P-09/P-03 pending。
- 验证：全量 **1046 passed, 4 skipped**（含并发 Coverage 未提交编辑的 1 个测试）；Node 68；Day0 110/1；Nightly 576/2；smoke 146/146；fixture 33/33；P-09 22/22。
- 本地**未 push**；并发未提交 Coverage 编辑（`collector/coverage/parser.py`、`tests/unit/coverage/test_parser.py`、`web/static/js/coverage.js`）未纳入 P-11 commit。
- **确认粒度列表**：`昇腾SGLang-CI看板-确认粒度列表.xlsx`（仓库根目录，本地保留/不 push；每个页面一个 sheet + 跨页通用/待业务确认/已知差距）。P-11 待业务确认表更新因 Excel 占用暂存 `C:/Users/lxb/.dsh/tmp/昇腾SGLang-CI看板-需业务确认事项-p11.xlsx`。

**NPU AI 分析（2026-12-28，A/B/C/D + Phase 0）**
- 新 bot 仓库：<https://github.com/li159362/ascend-sglang-ci-bot>（public）；v1 workflow = nightly-test-npu + nightly-pr-test-npu；agent 暂定 OpenCode；临时 owner 用户（业务/规则）+ 实现侧（工程），P-08 仍待正式 owner。
- Phase 0 完成：真实 scheduled-main 失败 run 52134850847/job 161209963211（nightly-test-8 Qwen3-30B-A3B GSM8K 0.85/0.82 < 0.86）→ OpenCode + deepseek-v4-pro → 合规 notes JSON（LOW、无 suspect/fix、6 证据链接、triage）；无 issue 发布、无重跑、无流水线改动。报告 bot repo docs/phase0-poc.md / phase0/。
- 用户要求：**暂时去掉 auto-rerun 能力**；NPU v1 不调用 rerun API、不 dispatch workflow；AMD 图已注明 AMD 有、NPU v1 不启用；bot README/decisions/ground-rules 已明确禁止。
- 下一步 Phase 1：自动采集两 workflow 的 facts/ledger（test file+function+error、history、stable IDs）；再 Phase 2 notes+校验+issue。
- 看板仓库改动（docs/图/本记录）本地 commit，**未 push**；bot 仓库已 push。

**NPU AI Phase 1（2026-12-28，bot repo 
5e6401/4ce8214，已 push）**
- 只读 facts/ledger：
pu_ci_bot 解析两个 v1 workflow 的 failed job 日志到 test file+function+error；历史 last pass/first fail+compare；tests 8 passed；无 AI/issue/rerun/dispatch/流水线改动。
- 真实：run 52134850847 → 4 test problems（test-8 GSM8K 0.82<0.86 attempts2，last pass 51972598113，first fail 52134850847，101 commits；Kimi/DeepSeek Pro 多机）；run 52254540360 → 1 test problem（R645ef31d）。产物 bot repo phase1/、docs/phase1-facts.md。
- 限制：history 以同 job success 视 test pass（新测试待 Phase 2 校验）；部分 script 失败只有 generic error；无 step:line anchor；compare 仅前 20 commits；仅 scheduled/main。
- 下一步 Phase 2：OpenCode notes（用 facts/evidence）+ JSON 校验 + daily issue dry-run；仍不 auto-rerun、不评论 PR、不改流水线。

**NPU AI Phase 2 dry-run（2026-12-28，bot repo 0be996，已 push）**
- facts → .ci-context → OpenCode deepseek/deepseek-v4-pro → 代码校验 → 本地 issue.md；**未创建 issue、未评论 PR、未 rerun/dispatch、未改流水线**。
- 真实：phase1/facts-52134850847.json（4 test problems）→ notes 覆盖 4 个（R26166e8d/R6b87cc72/R9bfccee5/Rcd40d610）；validation errors=0/warnings=0/downgraded=0/dropped=0；全部 hypothesis LOW、无 suspect/fix；day RED。
- 产物：bot repo phase2/dry-run-2026-12-27/（context、opencode-output、notes、validation、issue.md）、docs/phase2-dry-run.md；tests 16 passed。
- 发现并修复：首轮 prompt 示例用 P1 导致 notes keys 不匹配被 drop；已改为 R1234abcd 并明确使用 problems.md 的 ID；重跑 0 dropped。
- 下一步 Phase 3：review dry-run → 发布 daily issue（bot 自己 issue）+ 看板 exporter + 填 AMD 三个空位；仍无 auto-rerun/PR 评论。

**NPU AI Phase 3（2026-12-28，bot repo `ea34e07` + dashboard `3abac2d`，已 push/deploy）**
- Bot 发布 issue #1：<https://github.com/li159362/ascend-sglang-ci-bot/issues/1>（`[CI Monitor] NPU Daily Report - 2026-12-27`，label `ci-monitor`）；仅个人仓 `li159362/*`；`sgl-project/*` 写入被代码硬拒绝；无 sglang 修改；无 rerun/dispatch/PR 评论。
- Dashboard：`ai-reports/` 为 tracked 源；`build_site.py` 构建时复制到 `site/api/nightly-ci/ai-report/`；page 填 3 个 AMD 卡（Cause & Fix / Daily Report / PR Author）+ issue 链接/日期切换/Job Cause/In-flight；首期 `prs:[]`、`board.authors:[]` 显示诚实空态。
- 模型说明：用户要求 DeepSeek-V4.1-Flash 火山AI网关；本地 OpenCode 无 Volcano provider，free/flash 运行卡住；issue #1 暂用 `deepseek/deepseek-v4-pro` 的 notes；用户给配置后 `draft`/`publish` 重跑并 PATCH #1 + 刷新 `ai-reports/`。
- 验证：pytest 1082/4；Node 86；真实 AI 卡浏览器 smoke 21/21；dashboard commit 3abac2d + root build/ai-reports commit；待 push/deploy 本 commit。

- **2026-12-29 fix**: validator accepted prose suspect evidence; read-only PR metadata fetch; PR #59149 (merged, author xiedeyantu, LOW confidence cause candidate) now in issue #1/export/Cause & Fix/PR Author; no fix PR yet; no sglang writes.

**2026-12-29 北京时间最终口径（`3fb2bdd`，已覆盖先前 UTC 方案）**
- 用户最终确认：**所有展示时间统一为北京时间 Asia/Shanghai (UTC+8)**；GitHub API/日志原始 UTC 仅在链接背后的日志里，不在页面/报告展示。
- 页面 run 行按 `created_at` 的北京日期分组并标 `CST`：run `52134850847`（UTC 12/27 16:05）→ **12/28**；run `52332886488`（UTC 12/28 16:06）→ **12/29**。Nightly 时区选择器锁定为 `Beijing time (UTC+8)`；Last Updated / run/job / report / issue 时间均显示 GMT+8。
- 自动跟随：默认跑最新 run → 12/29/#2；选 52134850847 → 12/28/#1；选 52332886488 → 12/29/#2；job Cause/In-flight、overview 徽标同北京日期。
- 报告/issue 同步北京日期：Issue #1 `[CI Monitor] NPU Daily Report - 2026-12-28`（4 problems, PR #59149）；Issue #2 `[CI Monitor] NPU Daily Report - 2026-12-29`（最终 5 problems, fix PR #62322；run #2521 已完成）；exports `ai-reports/ai-report-2026-12-28.json` + `ai-report-2026-12-29.json`，index 12/29,12/28。
- 测试：pytest 1082/4，Node 88，headless 23/23；no sglang writes/no auto-rerun。

**2026-12-29 多流水线按日汇总（回填 12/28、12/29）**
- 新增 `npu_ci_bot.day`：按北京日期收集**所有已配置 NPU 流水线**的 completed scheduled/main runs；`cli day --date YYYY-MM-DD` 输出 `day-facts-v1`（`workflows`、`runs`、合并 problems，job 带 `workflow/run_id`）；`render_issue`/`ai-report` 带 workflows 维度；页面 Daily Report 显示 Workflows 列表。
- 12/28（Issue #1）：2 workflows / 3 runs（nightly-test 52134850847 + nightly-pr 52164543901 success + nightly-pr 52254540360 failure）→ 5 problems（新增 `R645ef31d` nightly-pr）；**PR #59149 已撤回**：历史核对显示 `Rcd40d610`/`R26166e8d` 自 12/25 起就失败（此前 all-bases history bug 误标 new/pass），12/27 合入的 #59149 不能解释更早失败；现为 continuing，无 suspect/fix。
- 12/29（Issue #2）：2 workflows / 2 runs（nightly-test 52332886488 + nightly-pr 52375616178 success）→ 5 problems；fix PR #62322（EdwardXuy, open）保留。
- 两 issue 均按北京时间；exports `ai-report-2026-12-28.json`/`ai-report-2026-12-29.json`；index 12/29,12/28。
- 仍只读 sglang；无 auto-rerun/PR 评论；API key 不落库。

**2026-12-29 功能波（用户逐项确认后实现，提交待 push/deploy）**
- Summary 页（AMD 风格、仅现有 4 页数据）+ 移除 Benchmarks/Docker Images/Runner Health 导航；Coverage card4 → All Registrations；NPU PRs 补 Co-authors/Reviewers/Merged/Updated；Day-0 补 CI image + Cause/Fix；Nightly 补 run 搜索/状态筛选、Cause&Fix workflow 过滤、issue 评论展示；AI 报告补 `prs[].workflow(s)`/`issue_comments`。
- Bot：`npu-ci-ai-automation.yml`（定时**禁用**，仅手动 dispatch；每小时检查/有变化才分析；evidence 打底 + 按问题深度并行 + 合并 + 时间线 gate；secrets VOLC_API_KEY/VOLC_BASE_URL）；`automation.py`/`deep.py`/`timeline.py`/`opencode_runtime.py`；`docs/ai-automation.md`。当前 issue #1/#2 仍为 evidence 版；深度本地测试结果未发布（#53224 时间线不成立被 gate 拒绝；#54400 LOW 可过；#62653/#62487 候选；#62322 合并保留）。
- 测试：dashboard pytest 1115（1 次 transient e2e timeout 单跑通过）/ Node 125 / build+contracts；bot pytest 76；详见提交。
- 仍待：配置 GitHub Secret 后启用定时并做首次手动 workflow 验证；全量 NPU PRs role 回填；业务 P 项未动。

- **2026-12-29 Summary precision fix**: Nightly CI card headline now aggregates latest finished runs of all 3 workflows; primary = jobs/run outcome (live 12/29: **81/95 jobs, Run failed, 6 failed jobs, 1 failed run**), tests parsed (184/184) only secondary; rows use job/run outcome; failed dots bad; Needs attention auto-expands failed workflows/jobs; no more 100% with failing jobs.

**2026-12-30 Fast/Deep split + hourly schedule + bot→dashboard sync**
- Fast workflow `npu-ci-ai-automation.yml`: hourly `0 * * * *` (top of hour UTC/Beijing) + workflow_dispatch; prepare→evidence/publish→fast state→commit exports→dispatch deep; never waits for deep. Deep workflow `npu-ci-ai-deep.yml`: dispatch-only, one at a time, per-problem matrix, fresh facts/evidence merge + timeline gate + publish; writes `.ci-state/deep.json`.
- Full fast validated: run `52659507675` success; issue #3 `[CI Monitor] NPU Daily Report - 2026-12-30` created; fast state committed; deep dispatched. Fixed Ops issues: OpenCode CLI install in Actions; git identity for state commits.
- **Bot→dashboard sync**: bot exports committed to public `phase3/export/` (ai-report + index); `scripts/build_site.py` (when GITHUB_ACTIONS=true) runs `scripts/fetch_ai_reports.py` into `ai-reports/` before build; deploy run `52664706077` success; live API now shows 12/30 (#3), 12/29 (#2), 12/28 (#1). Dashboard workflow file was left untouched (OAuth token lacks workflow scope).
- Current deep run `52664622398` (12/30, R1376c7c3) async in progress; previous 12/30 deep attempt failed OpenCode → deep state failed, fast issue still evidence. Schedule active; 10:00 cron not observed (registration delay), next 11:00; verify.

**2026-12-30 Docker Images 页面 Phase A（用户确认 A=2 个总包 + CANN 稳定版口径）**
- 新增 collector/docker_images：Nightly 
elease-docker-npu-nightly.yml（每日 22:00 北京；a3/950 × amd64/arm64；CANN 9.2.0；Docker Hub lmsysorg/sglang-npu-nightly）+ Release 
elease-docker-npu.yml（v1.0.1；lmsysorg/sglang-npu）+ Docker Hub tags + 官方 CANN 版本页（稳定版参与 latest/lag，beta/alpha 单独标注；当前最新稳定 9.2.5，CI 9.2.0，落后 59 天）。
- 页面：AMD Docker Image Status 布局；Nightly Availability（14 天，2 个 manifest 列 a3/950，平台构建放展开详情）、Recent Workflow Runs、Signals、Release Images（按 workflow 期望，required/complete 仍 pending）、CANN Versions；导航恢复 Docker Images（Summary 仍 4 卡）。
- 真实数据：12/29 run #1524 failed（a3/950 manifests stale 12/28；a3-amd64 更新 12/29）；12/28 all available；12/30 not run；releases v1.0.1 available 2/2，旧版本 unknown（当时 workflow 发到 lmsysorg/sglang，非 sglang-npu，不误报 missing）；CANN 3 beta/alpha 单独。
- 部署集成：uild_site.py 仅在 GITHUB_ACTIONS=true 时 best-effort 调 collector.cli collect docker-images（不改 workflow 文件；无 token 走公开 API 60/h + 缓存）；每日快照从本次开始，历史为 inferred/unknown。
- 测试：pytest 1215/1 skipped（Windows path 测试已修）；Node 142；headless 50/50；build OK。
