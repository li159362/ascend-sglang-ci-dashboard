# 设计评审记录（Review Log）

> 日期：2026-12-23
> 范围：设计草案 v0.1（`docs/sdd/constitution.md`、`docs/design/00`–`03`、`docs/specs/000`–`004`）
> 结论：**设计未冻结，暂不进入 plan/实现**；以下问题已回写文档，仍待用户/业务答复。
>
> **历史记录说明（2026-12-24 后续修订）**：按用户当日新标准（根 `AGENTS.md`），NPU 看板只展示 NPU 线路，NVIDIA 对比线已从配置、采集、契约与页面移除（现仅 `npu_nightly`、`npu_nightly_pr`、`npu_image`）。本文件是历史评审与验收证据，下文出现的 NVIDIA 线路、6 线路计数与 NV 截图均指移除前状态，保留不改写；当前线路/快照以 `README.md`、`HANDOFF.md`、`docs/specs/002-nightly-ci/spec.md` 为准。

## 1. 评审活动

### 1.1 独立事实核验（data-verifier）

- 产物：[data-verification.md](data-verification.md)（260 行，含复现命令）。
- 关键发现与处理：

| # | 发现 | 处理 |
|---|---|---|
| 1 | Coverage 最新为 362/341/21/137/204/33；与 HANDOFF 358/337/21/135/202/32 的差异不能归因为「HANDOFF 不含 mm_gen」：旧 backend 358 与明细 354 不同源，新增 8 条（含 mm_gen 4 条、2 nightly、2 per-commit） | 已重写 `00 §4.1`、`Q-B7`、`04 数据契约`、`AGENTS` 已知坑；新增 `Q-B23`（total/breakdown 权威与一致性） |
| 2 | 303 个含 `register_npu_ci` 的文件中仅 1 个同时含 `register_cuda_ci`（约 302 个 NPU 独有文件）；按文件路径匹配不可行 | 重写 `Q-B8`（匹配键为阻塞项），更新 `00 §4.1`、Coverage spec、契约；未定前不出 gap/% |
| 3 | `full-*` 仅 `full-test-npu.yml`（手动 dispatch）；空 suite 22 条中 17 个文件被 nightly matrix 引用、18 disabled 中 14 仍实际执行 | 更新 `Q-B7`、`Q-B8`、Coverage spec、契约与 AGENTS；新增 `Q-B7` 子问题（是否本期做 workflow 执行映射） |
| 4 | Nightly：最近 14 天 28 条 PR 试跑 vs 12 条 schedule；最近 12 次 scheduled 全部 failure；`nightly-pr-test-npu` latest 因 event 不同而结论不同 | 更新 `00 §4.2`、`Q-B1`/`Q-B24`/`Q-B25`、Nightly spec、契约、AGENTS |
| 5 | 日志实测：单 job 1.8–3.9MB、下载可约 4 分钟；整 run zip 下载中断且非合法 zip；匿名 403 | 新增 `Q-E13`；架构改用 job 级为主 + 缓存；契约/AGENTS 记录 |
| 6 | 日志解析：`Begin (i/n)` 分母为文件数−1；`Test Summary` 为文件数；`✗ FAILED`/`✗ TIMEOUT`/`CI Retry`/`exit 137` 语义 | 更新 Nightly spec/架构/契约/AGENTS；失败 fixture 已在核验中取得 |
| 7 | Day-0：19 个 a3/a5 recipe、11 个有 a3 镜像、仅 2 个有 a5 镜像；DeepSeek V4.1 有 4 个 verified cell 但无 image 且 python-only；`list_stage_models --backend npu` 32 suites/5 models/0 labels/32 unmapped/331 unresolved（含 `FP16/BF16` 误识别、漏 mm_gen、含空 suite） | 更新 `00 §4.3`、`Q-B15`、`Q-B22`（新增）、`Q-B26`（新增）；`Q-B13`/`Q-B12` 补充 |
| 8 | NPU PRs：`label:npu` ≈3383（merged 1600/open 603）、`run-ci-npu-extra` 208、无 `ascend` label；Search page=11 返回 422；`merged_at` 可直接读 | 更新 `00 §4.4`、`Q-B18`、`Q-B20`、NPU PR spec、契约、AGENTS |
| 9 | Workflow API 返回 217 条（含已删旧 workflow），仓库 main 只有 140 个 yml；reusable 模板可能标 `disabled_manually` 却仍执行 | 更新 `00 §4.2`、架构 §4.3、AGENTS 已知坑 |
| 10 | `ci-coverage-overview.yml`（每日 06:00 UTC）产 `ci_coverage.json`；`coverage-collection-npu` 是 precision-test 代码覆盖率基线，不是本页数据源 | 更新 `00 §4.1/§4.2`、新增 `Q-E12` |

- 局限（未把推断写成结论）：12-22 版 `ci_coverage_report.py` 历史逐行比对未完成；整 run logs zip 完整体积未测；`failure-analysis-report` artifact 未二次 API 列目录；14 天全量日志精确体积未测。
- `NVIDIA` workflow 的 job 名/日志结构未实证（只核了存在与 cron）；已写入 `Q-B1` 待补核验（若 Q-S3 纳入 NV 线）。

### 1.2 Builder Check（独立 subagent，仅读文档 + 只读核对数据）

Builder check 结论：**不足以直接进入 plan**，除阻塞 Q 外，需先明确以下（已并入 `03-open-questions.md`）：

| Builder 问题 | 处理 |
|---|---|
| Coverage 匹配键按文件不可行；需定义可比集合/匹配键 | 重写 `Q-B8`，更新 `Q-B6`（headline 公式/单位/未定前不出 %）、Coverage spec、契约 |
| Headline 分子/分母/可比集合公式不闭合 | 重写 `Q-B6`（选项 A/B/C、单位、registered/enabled）；契约中加入公式字段与 null 语义 |
| Nightly 期望日程模型（多 run/日、条件 job、missed 宽限、跨天 running） | 新增 `Q-B28`，更新 Nightly spec/契约/架构；采用 run 槽位 + 条件 job 不判 missing + 跨天 running |
| PR 回填不完整时未覆盖日期表示与 spec 冲突 | 更新契约：`by_day` 只含已覆盖日期，未覆盖日期缺键/`null`，新增 `coverage`；更新 PR spec 与 Q-B20 |
| Coverage 三个规则能否分批确认（单一 status 冲突） | 契约改为按模块 `rules.mapping/excluded/tiers/headline` 独立 status；Coverage spec FR/AC 更新 |
| Test Tiers 的 CUDA 侧映射来源未定 | 更新 `Q-B5`（CUDA 沿用命名分层需确认；`cuda_rules` 独立） |
| Day-0 状态判定规则未定义 | 新增 `Q-B27`（枚举语义/窗口/纳入 workflow/默认建议），Day-0 spec 引用 |
| Q-B7 的 workflow 实际执行映射是否本期做 | 在 `Q-B7` 增加子问题（建议本期不做，单列 unknown；+0.5–1+ 人日） |
| Q-B4 候选 excluded 工具是否本期交付、输入来源 | 更新 `Q-B4`（可选非页面工具；A/B/C 选项；不依赖生产访问本地 mirror） |
| Day-0 required cells 维度与 schema 不一致 | 更新 `Q-B12`（键维度、CI 映射粒度），Day-0 spec/契约注明待 Q-B12 扩展 |
| 「Upstream PRs」模块定义不清 | 更新 `Q-B20`（A 背景线/B 其他口径/C 去掉；不重复主列表）与 PR spec FR-PR-09 |
| Q-B9 建议多选不明确 | 改为单选 A/B/C/D；建议 B（只存快照，不上趋势 UI） |
| `data-verification.md` 缺失（builder 阅读时） | 文件已生成（见上）；README/研究文档更新 |

### 1.3 仍待确认的问题（影响 plan）

- **P0**：`Q-S1` 四页、`Q-S2` 页面范围、`Q-E1` 架构/前端、`Q-E2` 代码位置、`Q-E3` 部署、`Q-E4` 运行、`Q-E5` token；`Q-B1`/`Q-B24`/`Q-B28` Nightly 线路/事件/日程；`Q-B2` AI 范围；`Q-B4`/`Q-B5`/`Q-B6`/`Q-B7`/**`Q-B8`** Coverage 规则/匹配键；`Q-B11`/`Q-B12`/`Q-B13`/`Q-B27` Day-0 输入/状态；`Q-B17`/`Q-B18` PR 规则。
- **P1**：`Q-B3` 窗口/回填/解析深度、`Q-B9` 趋势、`Q-B10`、`Q-B14`/`Q-B15`/`Q-B16`/`Q-B22`/`Q-B26` Day-0 资产、`Q-B19` sections、`Q-B20` 回填/Upstream、`Q-B23` 一致性、`Q-B25` 失败深度、`Q-E6` 时区、`Q-E7` 存储、`Q-E12` 取数、`Q-E13` 日志策略、`Q-S3` NV 对照。
- **P2**：`Q-E8`–`Q-E11`、`Q-P1`–`Q-P3`、`Q-B21`。

## 2. 评审结论与门禁

- 设计文档已覆盖：范围/非目标、数据来源、架构选项与推荐、数据契约、4 页 FR/AC、风险、问题清单。
- **未通过**：阻塞问题未答复；Coverage 匹配键（Q-B8）与 Nightly 日程模型（Q-B28）是硬阻塞；Day-0 输入（Q-B11~B13/B27）全缺。
- 下一步：用户答复 P0 + `Q-B8`/`Q-B27`/`Q-B28` → 回写 spec/design → 冻结 spec v1.0 → 写 plan/tasks → 实施（TDD）。
- 记录原则：本文件只记录评审发现与处理/未处理项；不替代 `03-open-questions.md` 的决策入口，也不新增产品「验证列/表/链接」。

## 3. Nightly CI 实现验收记录（2026-12-24）

> 范围：`feat/nightly-ci` 上 Nightly CI（spec 002 Frozen v1.0）的真实数据采集、构建/预览与 headless 浏览器验收。
> 环境：Python 3.12.14（venv，`requests`/`PyYAML`/`croniter`/`Jinja2`/`pytest`）、Node v24.16.0（dev-only）、
> headless Chrome 158、`gh` 已登录 token（`repo`/`workflow`/`read:org`/`gist`）；真实网络仅用于本次采集与取证。
> 结论：**通过（有界真机冒烟）**；完整 14 天全量日志回填、生产部署/定时/专用 token 后置。
> 实现提交：`5666ad2`、`8619881`、`a9373f0`、`a1b6222`；最终全分支评审修复：`fb055e5` + 文档提交（`git log`）。
> **更正提示**：§3.1–§3.8 为 Task 15 初次验收记录；最终全分支评审发现并修复了“多槽位 missed 槽位被静默丢弃/证据误称全部满足”“排除的
> `Analyze failure report`/推荐 job 仍出现在 `npu_nightly_pr` Test Results 与计数”“条件 job 与 missed 文案矛盾”“`log_available` 对已取未解析
> 日志误报 false”“单 job 解析异常可中断整条采集”“job 列表失败时日报显示 0”“打包缺失 build-system”等问题。**§3.9 为更正后的最终事实与
> 复跑证据；与 §3.9 冲突的旧表述以 §3.9 为准。**
> 完整报告与本地产物：`.superpowers/sdd/2026-12-24-nightly-ci/task-15-report.md`（历史 + 更正）、`final-fix-report.md` 及 `final-fix-*`。
>
> **注（2026-12-24 后续修订）**：§3 记录的是移除 NVIDIA 对比线**之前**的 6 线路验收；NVIDIA 线路已按用户当日指令移除（现为 NPU 3 条）。本节中的 NV 计数、截图与 AC-NC-10 证据均保留为历史记录，不代表当前快照；当前 3 线路快照验证见 `.superpowers/sdd/2026-12-24-nightly-ci/remove-nvidia-report.md` 与 `README.md`。

### 3.1 自动化测试

```text
$ python -m pytest -q
675 passed, 2 skipped in 11.07s
# Windows 上 2 个 POSIX 文件权限测试被 skip；POSIX 下会实际校验 0644

$ node --test tests/js/nightly-render.test.mjs
21 passed, 0 failed
```

- pytest 覆盖 unit / contract / loopback e2e（fixture + `http.server`，无外网）；相对 Task 14 基线 `612` 新增 63 个测试：
  真实冒烟驱动的 3 个修复（run 查询收窄 2、网络重试 7、`--max-log-jobs` 14）+ 评审修复（slot coverage、排除 job、持续失败、
  log 状态、解析隔离、未知 job 计数、0644、打包/JS/contract 断言等）。
- JS 单测为 dev-only；站点运行不依赖 Node；评审修复后 21 项（+4 项：slot coverage 状态、missed/未知 job 计数、持续失败徽章、
  日志提示）。

### 3.2 真实采集（非 fixture）

命令统一为 `python -m collector.cli collect nightly-ci --site site --data data ...`（`GITHUB_TOKEN` 来自 `gh auth token`）。

| 运行 | 参数 | 耗时 | runs / jobs | 日志 fetched / cached / errors | warnings | 输出 |
|---|---|---:|---:|---|---|---|
| A 2 天有界（历史，排除 job 前） | `--days 2 --max-log-jobs 6` | 113.3s | 10 / 660 | 23 / 1 / 0 | 7（4×cap + 3×unparsed） | 先写入 `site/`（后续被 C 覆盖） |
| B 缓存复跑（历史，排除 job 前） | `--days 2 --max-log-jobs 6`，同 `data/`，输出到临时 site | 36.1s | 10 / 660 | **0** / 24 / 0 | 7（同上） | 临时目录（不覆盖 `site/`） |
| C 14 天有界（历史，排除 job 前） | `--days 14 --max-log-jobs 6` | **342.2s** | **88 / 5301** | **6** / 24 / 0 | **8**（5×cap + 3×unparsed） | 旧 `site/`；5301 含 50 个后已排除的 job |
| **D 14 天有界缓存复跑（当前 `site/`）** | `--days 14 --max-log-jobs 6` | **293.1s** | **88 / 5251** | **0** / **30** / 0 | **8**（5×cap + 3×unparsed） | `site/api/nightly-ci/`（7d/14d + 88 个 run 详情）；50 个分析/推荐 job 已排除 |

- A 的 `logs_cached=1` 来自 A 之前一次网络抖动失败的首次尝试（已缓存 1 个日志）；那次尝试同时暴露了网络重试缺陷（§3.5）。
- C 复用 A 的 24 个缓存日志，只为 `nv_weekly` 新下载 6 个（`logs_fetched=6`）；B 证明相同选择下缓存命中 24、下载 0。
- D 在评审修复后从缓存复跑：30 个日志全部命中缓存（fetched 0），未新下载；`generated_at=2026-12-24T07:25:44.477412Z`；
  `jobs` 由 5301 降为 5251（50 个排除 job）；runs/通过率/窗口计数不变。D 的耗时 293.1s 主要来自 run/job 列表拉取。
- 日志缓存：`data/cache/nightly-ci/logs/` 共 30 个文件、105.2 MB（单文件 0.3–10.8 MB）；`site/api/` 约 14.5 MB。
- 所有采集退出码均为 0（有 warnings 时 `degraded=true`，仍正常发布）；stderr 为空。

### 3.3 数据核对（14 天快照）

- **事件过滤**：88 条 run 记录全部 `event=schedule`；2 天窗口内真实存在的 PR/dispatch run（如 `51307607216`、`51296256365`、
  `51339324213`、构建线 PR `51368714019`/`51359050631`、`51071477793`）均未进入数据；`pull_request_target` 的 `pr-test.yml`
  PR run 也未进入。`workflows.<id>.events` 元数据中仍含 `pull_request`/`workflow_dispatch` 的说明字段。
- **窗口计数**（7d / 14d）：`npu_nightly` 7 / 14；`npu_nightly_pr` 13 / 25；`npu_image` 6 / 13；`nv_pr` 13 / 27；
  `nv_nightly` 3 / 7；`nv_weekly` 1 / 2；合计 14d = 88 runs。
- **通过率复算**（14d，`passed/(passed+failed)`，`other` 不计分母）：`npu_nightly` 0/14 = 0.0%；`npu_nightly_pr` 16/24 = 66.7%；
  `npu_image` 13/13 builds = 100.0%；`nv_pr` 1/23 = 4.3%；`nv_nightly` 0/7 = 0.0%；`nv_weekly` 0/2 = 0.0%。
  与页面卡片一致；`cancelled` 5 条计入 `other`、不进分母（例如 `npu_nightly_pr` 7d 共 13 条 = 7 pass + 5 fail + 1 other）。
- **槽位覆盖（评审修复新增；D 快照，14d）**：`npu_nightly` 14 expected / 14 met / 0 missed / 0 pending；**`npu_nightly_pr` 28 / 25 / 2 / 1**
  （missed 本地 2026-12-11 04:00、2026-12-12 04:00，scheduled 分别为 `2026-12-10T20:00:00Z`、`2026-12-11T20:00:00Z`；pending 本地
  2026-12-24 16:00）；`npu_image` 14 / 13 / 0 / 1（pending 本地 12-24 22:00）；`nv_pr` 28 / 27 / 0 / 1（pending 本地 12-24 19:00）；
  `nv_nightly` 7 / 7 / 0 / 0；`nv_weekly` 2 / 2 / 0 / 0。7d：`npu_nightly_pr` 14 / 13 / 0 / 1；`npu_image` 7 / 6 / 0 / 1；`nv_pr`
  14 / 13 / 0 / 1；其余全 met。矩阵顶层 `slot_coverage` 与 `LineSummary.slot_coverage` 逐项一致。
  - **旧结论更正**：旧文称“14 天窗口所有期望槽位都在宽限内被满足/矩阵 missing 0”，这是错误的；实际有 2 个 missed 槽位。矩阵 `missing`
    单元仍为 0，是因为两个 missed 槽位所在日期各有另一槽位的有效 run（矩阵 cell 表示 run/job 结果，不能被槽位覆盖）；missed 槽位通过
    线路卡（`Missed slots: 2`，列出 2026-12-11 04:00 / 2026-12-12 04:00）、日报 12-11/12-12（`Missed slots: 1`）与矩阵顶层
    `slot_coverage` 暴露。
- **job / 矩阵**：`jobs_detail_coverage = {with_jobs: 88, completed: 88, failed_fetches: 0, missing_logs: 0, unparsed_logs: 3, logs_fetched: 0, logs_cached: 30, jobs_total: 5251}`；
  矩阵 98 行（`npu_nightly` 29、`npu_nightly_pr` 13、`npu_image` 6、`nv_pr` 33、`nv_nightly` 10、`nv_weekly` 7）。
  14d 矩阵单元状态：pass 857、fail 204、skip 75、conditional 26、not_scheduled 210；7d：pass 417、fail 118、skip 46、conditional 14、
  not_scheduled 91。条件 job 实测出现 skip/fail/conditional（如 `multi-node-poc-accuracy-odd-day/even-day`）；条件 job 在 valid-run 日缺席
  标 `conditional`，线路槽位 missed 时 `missing` 优先。
- **持续失败（评审修复新增）**：14d 共 31 行 `persistent_failure=true`（`npu_nightly` 12、`npu_nightly_pr` 1、`nv_pr` 13、`nv_nightly` 5）；
  7d 共 17 行。示例：`npu_nightly/nightly-test-1-npu-a3` failure_count 5、`npu_nightly/nightly-acc-test-2-npu-a3` 8、
  `nv_pr/extra-b-test-8-gpu-b300` 5 且 trailing 5、`npu_nightly_pr/multimodal-gen-test-4-npu-a3` 3。
- **排除分析/推荐 job（评审修复新增）**：14 天窗口排除 50 个 job（5301 → 5251）；`npu_nightly_pr` 最新 run `51427093950` 由 29 →
  **27 jobs**（22 success / 2 failure / 3 skipped；Tests 122/122；6 个已解析 job；13 个 test-like 未知；4 个 Summary/TIMINGS mismatch warnings：
  6/6 vs 8/8、3/3 vs 15/15、4/4 vs 17/17、5/5 vs 7/7）。88 个 run 详情与 `status-days-*.json` 均不含 `Analyze failure report`、
  `cross-reference failures with recommendations`、`Recommend tests from coverage`、`recommend-tests-from-coverage`；`check-changes`、
  `set-image-config`、`pr-gate`、`Build sgl-router` 等保留；`npu_nightly` run `48588954126` 的 `check-all-jobs`、`set-image-config`、
  `Build sgl-router` 保留。旧验收把“整页无 AI 术语”当作 no-AI 证据、却未检查 `npu_nightly_pr` 的 job 行，已更正。
- **真实日志解析**（30 个缓存日志）：27 个 job 解析出 Test Summary/TIMINGS；3 个 NV 日志无任何可解析标记
  （`simulator-test-gpu`、`simulator-test-cpu`、`nightly-test-diffusion`）→ `LOG_UNPARSED`；三者为 `log_available: true` /
  `log_parsed: false`，测试数保持 `null`/`—`，job 结论与链接保留；页面显示 `log fetched; no Test Summary/TIMINGS`（旧验收误报为
  `log_available: false`/“unavailable”，已更正）。3,071 个 test-like job 因 `--max-log-jobs 6` 未取日志，测试数保持未知（`null`/`—`，不是 0）。
  - `npu_nightly` 最新 run `51377200404`：35 jobs；6 个已解析（`nightly-test-1-npu-a3` **29/30**，失败文件
    `test/registered/npu/.../speculative_inference/test_npu_ngram_mla.py`、`exit code 1`；`nightly-test-2-npu-a3` 14/14；
    `nightly-perf-test-2-npu-a3` 10/10；`nightly-perf-test-16` 1/1；`nightly-perf-test-4` 2/2；`nightly-test-8-npu-a3` 3/3）；
    `set-image-config` 为 config（无测试数）；`multi-node-poc-accuracy-even-day`/`odd-day` 条件 job 行为保留。
  - `nv_nightly` 最新 run `51351345919`：27 jobs；`nightly-test-1-gpu-large` **19/22**，3 个失败文件、`exit code 1`；总 Tests 91/94；
    `nightly-test-diffusion` 未解析（`log_available: true` / `log_parsed: false`）。
  - `nv_weekly` 最新 run `50557636736`：18 jobs；40/44、3 个 job 无计数；失败文件 exit code 实测 `1`、`-9`、`5`（只作事实展示）。
  - `npu_nightly_pr` 最新 run `51427093950`：27 jobs；122/122；4 个 job 出现 `Test Summary` 与 `TIMINGS` 数量不一致的 parse warning
    （6/6 vs 8/8、3/3 vs 15/15、4/4 vs 17/17、5/5 vs 7/7），两者均保留；13 个 test-like job 无计数。
  - `nv_pr` 最新 run `51459873654`：156 jobs、6 个缓存日志（4 解析 + 2 未解析）、33 矩阵行；`base-a-test-cpu` 等大量 NV job 正常归一化入矩阵；
    `call-pr-test-extra` 等前缀 job 归一化正确；`simulator-test-gpu`/`simulator-test-cpu` 为 fetched-but-unparsed。
- **构建线**：`npu_image` 14d 13 个 scheduled run 全部 success（7d 6/6）；槽位覆盖 14 / 13 / 0 / 1（pending 本地 12-24 22:00）；矩阵 6 行
  （4×build + 2×merge），无测试数；PR 触发的 `release-docker-npu-nightly` run 未进入；`npu_image` 不进入测试通过率/趋势（页面测试通过）。
- **unknown 不为 0**：页面实测 capped/未解析 job 显示 `—`；真实快照内未出现 `0/0`；`set-image-config` 等非测试 job 不贡献测试数。

### 3.4 构建、预览与浏览器冒烟

```text
$ python scripts/build_site.py
Built site in site

$ python -m http.server 8000 --bind 127.0.0.1 --directory site
# HTTP 验证：/nightly-ci/、status-days-7/14.json、runs/<id>.json、nightly.js、nightly-render.js、chart.umd.min.js、app.css、404.html、/ 全部 200
```

- 真实快照 headless Chrome（CDP）冒烟（Task 15 历史记录；评审修复后最终 smoke **23/23** 见 §3.9）：
  - 2 天快照（`nv_weekly` 无 run）：**34/34** 通过；`nv_weekly` 显示 `Unknown` 卡、禁用 run 选择器、矩阵空态（旧行为；
    修复后仅有日程证据时按 slot coverage 显示，见 §3.9）。
  - 14 天快照（Task 15 历史 `site/`）：**38/38** 通过；6 张卡、7d/14d 切换、默认 `npu_nightly` 自动选 `51377200404`、
    35 个真实 job、失败文件/exit code、capped 警告（8 条）、图表、日视图、29 行矩阵、6 条解释、构建线（`npu_image` 6 job/6 行、Tests `—`）、
    `nv_weekly`（18 job、40/44、exit code 1/-9/5、7 行矩阵）、`nv_nightly`（27 job、19/22、10 行）、`nv_pr`（156 job、33 行）、
    `npu_nightly_pr`（当时 29 job、122/122、mismatch warnings；修复后为 27 job，见 §3.9）均通过。
  - 无意外 console/page 错误（仅忽略 favicon）；页面资源全部同源本地文件（含本地 Chart.js）。
  - **旧“无 AI”证据更正**：当时只对整页文本扫描 AI 术语、且未在 `npu_nightly_pr` 上核对排除 job；实际 `npu_nightly_pr` 的
    Test Results 仍渲染了 `Analyze failure report` 等 job（它们不含上述 AI 术语）。修复后在 `npu_nightly_pr` 与全页数据区
    （cards/daily/run-summary/run-jobs/matrix/warnings）核对：无任何排除 job 名，也无 AI 术语（§3.9）。
  - 静态快照提示、`Updated …`、`Snapshot generated 2026-12-24 14:39`（历史；D 快照为 15:25）、`7 days`/`14 days` 范围可见；无残留 loading/error 占位。
- 截图（`.superpowers/sdd/2026-12-24-nightly-ci/`，gitignored）：`task-15-real-desktop.png`、`task-15-real-narrow.png`、
  `task-15-real-14d.png`、`task-15-real-image-build.png`、`task-15-real-nv-nightly.png`、`task-15-real-nv-weekly.png`（14 天快照）。
  2 天快照的截图与 14 天快照同名、已被后者覆盖；2 天快照的检查输出保留在 `task-15-smoke-real-2day.txt`，可用 `smoke_real_2day.py` 重跑复现。

### 3.5 真实数据发现并修复的缺陷

| # | 缺陷（真机发现） | 修复 | 测试 |
|---|---|---|---|
| 1 | `fetch_line_runs` 无服务端过滤，会翻完整个 workflow 历史：`pr-test.yml` 实测 40,000 条 run（约 400 页）、`nightly-test-npu.yml` 1,839 条；慢且有触发限流风险 | API 查询加 `event=schedule` + `created>=since`，本地仍复核 event 与 `[since, until]`（`8619881`） | `tests/unit/nightly_ci/test_source.py`（查询参数回归 + 分页测试更新） |
| 2 | 瞬时网络错误（TLS/连接 EOF、超时、截断响应）不重试：首次真机采集一次抖动造成 5 个日志 + 5 条线路同时 `SSLError` 失败 | `_request` 对 `ConnectionError`/`Timeout`/`ChunkedEncodingError` 指数退避重试 3 次；耗尽后抛 `GitHubApiError(status_code=None)`（`a1b6222`） | `tests/unit/common/test_github.py`（4 类瞬时错误、耗尽、0 重试、非瞬时不重试、日志下载重试） |
| 3 | 2 天窗口真实会选中 358 个日志（`npu_nightly` 60、`npu_nightly_pr` 54、`nv_pr` 230、`nv_nightly` 14），14 天全量更慢，无法在合理时间内完成冒烟 | 新增 `--max-log-jobs N`（每线、最新 run 优先、缓存命中计入、0 关闭）；被截断线路写 `LOG_FETCH_CAPPED` 且 `degraded=true`，被截断 job 测试数未知、不记 missing/unparsed（`a9373f0`） | `test_logs.py`（选择/上限/缓存/0）、`test_service.py`（cap 告警、0、满额不降级、校验）、`test_cli.py`（参数/透传/help） |

- 其余产品逻辑未改；页面在真实数据上未发现渲染缺陷。上述修复均先写失败测试再实现；`pytest` 612 → 635。
- 最终全分支评审另发现并修复 8 类问题（多槽位 missed、排除 job、持续失败标记、条件/missed 文案、log 状态、解析隔离、
  job 计数未知态、打包/权限）；修复与复测见 §3.9。

### 3.6 验收标准对照（AC-NC-01..14）

| AC | 证据 |
|---|---|
| AC-NC-01 7d/14d | 真机：日视图 7↔14 行、矩阵表头 8↔15 列、范围 `12-18..12-24`↔`12-11..12-24`、卡片计数 7↔14 天变化；`test_schedule.py`/`test_aggregate.py`/`test_matrix.py` 覆盖上海边界；JS 测试覆盖窗口数据 |
| AC-NC-02 真实 job 归一化/解析 | 真机核对 ≥3 个 job：`nightly-test-2-npu-a3` success 14/14、`nightly-test-1-npu-a3` failure 29/30 + 失败文件 + exit 1、`set-image-config` gate、`multi-node-poc-accuracy-odd-day` skipped、`nv_nightly` 19/22、`nv_weekly` 40/44；解析值与缓存原始日志一致（`logparse` 单测 + 真机抽查） |
| AC-NC-03 事件过滤 | 真机 88 条 run 全为 `schedule`；窗口内真实 PR/dispatch/构建 PR run 均未出现；`test_source.py`/`test_service.py` 覆盖 |
| AC-NC-04 running / 跨天 | `test_aggregate.py`/`test_matrix.py`/`test_schedule.py` 覆盖 in_progress、跨天 running 与日报归属；本次真机采集时刻无 queued/in_progress run（未产生 false running；真实 running 场景未命中，见 §3.7） |
| AC-NC-05 not_scheduled / missed / conditional | 真机 14d 槽位覆盖：`npu_nightly_pr` 28 期望 / 25 met / 2 missed（2026-12-11 04:00、2026-12-12 04:00 本地）/ 1 pending；其余线路无 missed；矩阵 pass 857 / fail 204 / skip 75 / conditional 26 / not_scheduled 210；`missing` 矩阵单元 0 是因 missed 槽位所在日期另有 run，由 `slot_coverage` 暴露；条件 job 实测 skip/fail/conditional；宽限 240 分钟可配 |
| AC-NC-06 日志缺失/解析失败 | 真机 3 个 NV 日志 `LOG_UNPARSED` 且 `log_available: true`/`log_parsed: false`（页面 `log fetched; no Test Summary/TIMINGS`），测试数 `—`/`null`、结论/链接保留、无 0；capped job 未知；`LOG_PARSE_FAILED` 单 job 隔离与 `JOB_FETCH_FAILED` 计数未知态由 unit/JS 覆盖 |
| AC-NC-07 自动选最新有效 run | 真机默认选 `npu_nightly/51377200404`、`nv_pr/51459873654`、`nv_weekly/50557636736` 等；cancelled run 计入 `other` 不进分母、不被选为 latest；`test_aggregate.py`/JS 测试覆盖 |
| AC-NC-08 链接 | 真机 job/run 均含 Actions 链接（`html_url`），页面 Links 列可跳转；“No link” 由 JS/unit/e2e fixture 覆盖；`log_url` 当前恒为 `null`（页面显示 Actions 链接 + log_available） |
| AC-NC-09 无 AI | 排除规则过滤 `Analyze failure report`/`cross-reference failures with recommendations`/`Recommend tests from coverage`/`recommend-tests-from-coverage`；真实 `site/api` 全量扫描与 `npu_nightly_pr` 页面数据区均无这些 job 名或 AI 术语；无 AI 模块/假功能 |
| AC-NC-10 NV 三线 | 真机 `nv_pr` 156 job/33 行、`nv_nightly` 27 job/10 行、`nv_weekly` 18 job/7 行；结构同 NPU；未解析日志保持未知并说明 |
| AC-NC-11 口径可复算 | 解释区列出 6 条线路、事件过滤、槽位/宽限（含 slot coverage 与条件/missed 优先级）、窗口、时区、通过率、持续失败、排除 job、构建线、日志状态；§3.3 通过率/槽位/计数均按原始数据复算一致 |
| AC-NC-12 构建线 | 真机 13 个 builds 全 success（7d 6 个）；矩阵仅 build/merge 6 行；Tests `—`；不进测试通过率/趋势；PR 构建 run 未进入；单测/e2e 覆盖 |
| AC-NC-13 英文 UI / 公共壳 | 真机英文界面；静态快照 + Updated + generated time；404 页；本地资源（无 CDN）；无 Copy/CSV；loading/error/empty/degraded 由 Task 14 fixture CDP + 2 天真机 `nv_weekly` 空态覆盖 |
| AC-NC-14 失败展示 | 真机失败 job + Actions 链接 + 文件级失败 + exit code（1、-9、5；137 在 fixture/单测中验证）；无根因/分类/AI 文案 |

### 3.7 未覆盖、后置与限制

- **完整 14 天全量日志回填未执行**：默认 `--days 14` 会取最近 7 天全部测试 job + 全部失败 job；按 2 天窗口实测 358 个日志推算，
  全量需数千个日志、105 MB 仅 30 个日志，耗时以小时计。当前 14 天快照为 `--max-log-jobs 6` 有界采集（30 个日志全部命中缓存，0 新下载；
  6 新取 + 24 缓存来自更早 Task 15 采集），已显式标 `LOG_FETCH_CAPPED`/`degraded`；`jobs_detail_coverage` 显示 27 个已解析 job、
  3 个 fetched-but-unparsed NV job、3,071 个未知 test-like job、总 jobs 5,251。
- **真实 running / missed / 空态**：采集时刻无 in_progress run，故真实数据未命中 running（unit 覆盖）；missed 槽位已真机命中：
  `npu_nightly_pr` 14 天 2 个（2026-12-11 04:00、2026-12-12 04:00 本地）；`missing` 矩阵单元 0 是因 missed 槽位所在日期另有 run，
  不能作为“槽位全部满足”的证据（旧结论错误，已更正）。真实空态由 2 天窗口的 `nv_weekly`（旧行为 `Unknown`/空矩阵/禁用选择器）覆盖；
  修复后有 `slot_coverage` 的线路按 missed/not_scheduled 显示（§3.9）。真实缺失快照/缺失 run 错误态未在真机快照上触发（Task 14 fixture CDP 已覆盖）。
- **NV 日志形状**：`simulator-test-gpu`、`simulator-test-cpu`、`nightly-test-diffusion` 无 Test Summary/TIMINGS → 保持未知；现在明确
  `log_available: true` / `log_parsed: false`（页面 fetched 提示）；是否补解析/真实日志 fixture 待定。
- **Test Summary/TIMINGS 不一致**：真实 NPU PR 日志出现，保留两者并展示 parse warning；不自动修正。
- **v1 限制**：无 run 线路在无 `slot_coverage` 的旧快照显示 `Unknown` 且无矩阵行；修复后按 coverage 显示 `missed`/`not_scheduled`；矩阵未到期
  槽位仍显示 `not_scheduled`（无 `pending` cell 状态，卡片显示 pending 计数）；run 搜索/状态筛选、趋势 hover 链接、30d、Copy/CSV、时区切换、
  GitHub Status、localStorage 后置；`base_path` 非空仅 builder 测试。
- **部署**：仅本地预览；未做 GitHub Actions 定时、专用 token、静态托管。
- **浏览器证据**：CDP 脚本与截图在 `.superpowers/`（gitignored）；提交内由 pytest/JS/e2e 覆盖。

### 3.8 证据文件

- 报告：`.superpowers/sdd/2026-12-24-nightly-ci/task-15-report.md`（历史记录 + 顶部/§13 更正）、`final-fix-report.md`（最终评审批次）
- 采集 stdout/耗时：`task-15-collect-*.json/.txt`、`task-15-collect14-*`、`task-15-cachecheck-*`；最终评审复跑：
  `final-fix-collect-stdout.json`/`final-fix-collect-stderr.txt`、`final-fix-real-analysis.txt`、`final-fix-real-stats.txt`
- 最终评审浏览器冒烟：`smoke_final_fix.py`（23/23）、`final-fix-smoke.txt`、`final-fix-npu-nightly-pr-14d.png`
- 浏览器冒烟：`smoke_real.py`（14 天快照，38/38）、`smoke_real_2day.py`（2 天快照，34/34）、`task-15-smoke-real-14day.txt`、
  `task-15-smoke-real-2day.txt` 及 `task-15-real-*.png` 截图
- 文档：`README.md`、`HANDOFF.md` §3.1、`docs/design/02-data-contracts.md`（警告码/覆盖字段补充）、
  `docs/plans/2026-12-24-nightly-ci.md`（实施状态）


### 3.9 最终全分支评审批次修复（2026-12-24）

> 触发：最终 whole-branch review 对 `feat/nightly-ci`（HEAD `9129b64`）提出 8 类问题 + 若干 pre-deployment 项。
> 代码/测试/契约提交：`fb055e5`；本文档等验收文档在随后的文档提交（`git log`）。
> 结论：全部修复；回归测试、干净安装、真机缓存复跑与 headless 冒烟通过；无范围扩张（仍无 AI/失败分析、无其他页面、无部署）。

#### 3.9.1 修复清单与验证

| # | 问题 | 修复 | 验证 |
|---|---|---|---|
| 1 | 干净 checkout `pip install -e ".[dev]"` 失败（无 build-system + flat-layout 多包）；裸 `pytest` 不可用 | `pyproject.toml` 增加 setuptools `build-system`、`[tool.setuptools.packages.find] include=["collector*"]`、`pythonpath=["."]`；`.gitignore` 加 `*.egg-info/` | 干净副本 + 全新 venv：`pip install -e ".[dev]"` 成功；从源码目录外 `import collector` 成功；裸 `pytest -q` 与 `python -m pytest -q` 均 675 passed, 2 skipped |
| 2 | 多槽位 missed 槽位被静默丢弃、旧证据称全部满足 | `aggregate.slot_coverage` 计算 expected/met/missed/pending + missed/pending slots（ISO UTC + local_date）；`LineSummary`、daily 块、矩阵顶层均输出；`lineState` 用 coverage（有 missed 至少 warn；无 run 时 missed/not_scheduled，不再 Unknown）；卡片显示 `Missed slots: N` + 本地时间；日报单元格显示 `Missed slots: N` + tooltip；矩阵 cell 不被覆盖；条件 job 与 missed 优先级文案更新 | 真实 14d：`npu_nightly_pr` 28/25/2/1；卡片、日报 12-11/12-12、矩阵顶层一致；unit/contract/JS/e2e 测试；旧“全部满足”表述已删改 |
| 3 | 排除的 `Analyze failure report`/推荐 job 出现在 `npu_nightly_pr` Test Results/计数；旧“无 AI”证据不充分 | `normalize.is_excluded_job`/`filter_excluded_jobs`（大小写不敏感，匹配 analyze failure report / cross-reference failures with recommendations / recommend tests from coverage / recommend-tests-from-coverage）；service 归一化后过滤；aggregate/matrix/export 直接调用也防御性过滤；保留 gate/build/config job | 真实 14 天 5301→5251 jobs；`npu_nightly_pr` 最新 run 29→27 jobs；全 `site/api` 扫描与页面 `npu_nightly_pr` 数据区均无排除 job 名；`check-all-jobs`/`set-image-config`/`pr-gate`/`Build sgl-router` 保留；unit/service/export/JS/contract 测试 |
| 4 | FR-NC-06 持续失败无行级标记 | 矩阵行新增 `failure_count`、`trailing_fail_streak`、`persistent_failure`（≥3 fail 日或最新连续 ≥2 fail）；`renderMatrix` 行徽章 `Persistent failure (N fails)`、`matrix-row--persistent` 高亮 + CSS | 真实 14d 31 行 / 7d 17 行；`npu_nightly`/`npu_nightly_pr` 页面徽章；unit/contract/JS 测试（3 次 fail、2 连续、单次 fail、稳定 pass、missing 不延长 streak） |
| 5 | 条件 job 与 missed 文案矛盾 | 说明区/README/契约统一为：条件 job 在 valid-run 日缺席标 `conditional`；线路槽位 missed 时 `missing` 优先，并显示 missed slot coverage | `test_build_site` 文案断言 + 契约/README 更新；矩阵既有优先级测试通过 |
| 6 | 已取但未解析日志 `log_available` 误报 false | 模型/服务显式 `log_fetched`/`log_parsed`；导出/日视图输出 `log_available`（=取到原始日志）与 `log_parsed`；页面区分 `log unavailable` 与 `log fetched; no Test Summary/TIMINGS`；未取日志保持 unavailable | 真实 3 个 NV 未解析日志均为 `log_available: true`/`log_parsed: false`，页面显示 fetched 提示；service/export/aggregate/JS/contract 测试 |
| 7 | 单 job 解析异常可中断整条采集 | `service._parse_logs` 逐 job try/except；异常 → `LOG_PARSE_FAILED` warning（source `<line_id>/run/<run_id>`）、degraded=true、该 job 测试数 null（raw log 仍记为 fetched/unparsed）、其余 job 继续 | unit 测试 monkeypatch parser 抛错：仅目标 job 未解析、其余 job 正常、run 详情仍发布、不重复计 LOG_UNPARSED |
| 8 | job 列表获取失败时日报显示 0 passed/0 failed/0 skipped | `renderDailyCell` 在 `run_count>0 && jobs_total==0` 时显示 `Jobs: —`（tooltip 说明），不显示 0；`JOB_FETCH_FAILED` warning 保留 | JS 测试；真实采集未出现 job fetch 失败（0），无假数据 |
| 9 | 发布文件权限/可读性 | `export.write_json` 与 `logs.LogStore.write` 在 `os.replace` 前 `os.chmod(tmp, 0o644)`；文档说明 | 单测 spy 验证 chmod 0o644 且临时文件在替换前；POSIX 权限测试（Windows skip）；真实文件 `chmod` 生效 |
| 10 | 文档/证据与契约不一致 | 更新 `02-data-contracts.md`（slot_coverage、持久失败字段、矩阵顶层 coverage、log_parsed、source.commit 空串语义、0644、排除 job、条件/missed 优先级、badge 映射）；README/HANDOFF/review log/plan/decisions/task-15-report 更正 | 见 §3.9.2 与提交 diff；`git diff --check`、LF 校验 |

#### 3.9.2 最终自动化与真机证据

- 自动化：`python -m pytest -q` → **675 passed, 2 skipped**（11.07s）；`node --test tests/js/nightly-render.test.mjs` → **21 passed**。
- 干净安装：干净副本 + 全新 venv，`python -m pip install -e ".[dev]"` 成功（含 requests/PyYAML/croniter/Jinja2/pytest）；
  在源码目录外 `import collector` 成功；裸 `pytest -q` 与 `python -m pytest -q` 均 675 passed, 2 skipped。
- 真机缓存复跑（D）：`--days 14 --max-log-jobs 6`，293.1s，exit 0，stderr 空；88 runs / 5251 jobs；logs fetched 0 / cached 30 / errors 0；
  8 warnings（5×cap + 3×unparsed）；generated_at `2026-12-24T07:25:44.477412Z`；`site/api` 重新生成。
- 数据核对：`npu_nightly_pr` 槽位 28/25/2/1；其余线路 14/14、14/13/0/1、28/27/0/1、7/7、2/2；矩阵 98 行、14d 状态 pass 857 / fail 204 /
  skip 75 / conditional 26 / not_scheduled 210；持续失败 31 行；排除 50 job（无排除 job 名出现在 site/api）；3 个 NV 日志 fetched-but-unparsed
  为 true/false；`check-all-jobs` 等保留。
- Headless 冒烟（`smoke_final_fix.py`，真实 `site/` + loopback + Chrome CDP）：**23/23** 通过；覆盖 `npu_nightly_pr` 卡与日报 missed slots
  （含真实时间）、14d 28/25/2/1、27 jobs 且无排除 job 名、gate/config 行、`check-all-jobs` run `48588954126`、矩阵 `Persistent failure`
  徽章、3 个 NV 未解析日志 fetched 提示、无 console/page 错误；页面数据区与全页文本无排除 job 名/AI 术语；截图
  `final-fix-npu-nightly-pr-14d.png`。
- 残留/后置：完整 14 天全量日志回填（仍只缓存 30 个日志；本次 0 新下载）；真实 running/job fetch 失败未出现（测试覆盖）；矩阵无
  `pending` cell 状态；`source.commit` 固定空字符串；部署/定时/专用 token 未做。详见 `final-fix-report.md`。

## 4. 多页框架 v1 验收记录（2026-12-24）

> 范围：共享四页壳/路由 + Coverage/NPU PRs/Day-0 页面与采集器 + CLI + 业务确认记录。基于确认答案的 `docs/design/05-decisions.md` §7 与 `docs/design/02-data-contracts.md` §8。CI 采集/页面实现由三个并行 implementer 完成；主线做了测试、CLI 接入、真实数据复核与构建冒烟。

### 4.1 提交与测试
- 提交：`a89d3c1`（共享壳）、`abbd5df`（Coverage）、`c01e02c`/`94ae006`（NPU PRs）、`c533526`（Day-0）、`f5ee26e`（CLI）；以及业务确认与契约提交（`7ff9f18`、`2beea0c`、`6f929d6`、`d913adc`）。
- `python -m pytest -q`：**945 passed, 4 skipped**（页面实现后；CLI 新测试 +6 后由主线复跑确认）；Node：`nightly-render` + `npu-prs-render` 共 **73 passed**。
- 独立页面冒烟：Coverage 111/111、NPU PRs 123/123、Day-0 pending 77/77 + fixture 22/22；均 1440/500 无溢出、无控制台错误（证据 `coverage-smoke.txt`、`npu-prs-*-smoke*`、`day0-smoke.txt`）。

### 4.2 真实数据
- **Coverage**：sglang `85f2e2f5552ac1785e808153ae9009f10fe47f7c`；NPU 272 enabled files / 297 registered / 352 registrations / 21 disabled；NVIDIA 2,030 enabled；file-path comparable 1；headline enabled 0.05%；NPU-only 271；CUDA unmatched 2,029（audit，gap pending）；tiers core 554 / extra 280 / kernel 704 / unknown 492；90 天 91 点、30 天 31 点、Recently Added 1,369；全量 5,674 registrations 与上游 parser 在 10 个后端上一致；excluded/NPU tiers pending，degraded=false。
- **NPU PRs**：1 年 `label:npu` merged 1,541（331 贡献者，365/365 天）、open 616（102 drafts + bots）、upstream 18,572 上海日（365 天）；415 Search 请求、0 retry、2227 s；merged/open 与 Search 计数一致；upstream 抽查一致；sections pending/Uncategorized；repo only `sgl-project/sglang`。
- **Day-0**：recipe parser 240/240 文件，185 configs、14 recipes / 40 NPU cells（36 verified）、A3 image 11/14、A5 2/7、219 unverified checkpoint candidates、0 explicit checkpoints/HF URLs；API `available:false`、`models:[]`、pending 三项；无假 0。
- **Nightly**：真实快照保持 3 NPU 线路（53 runs / 1,239 jobs、11 fetched/cached logs、1 failed log；详见 §3.1 与 HANDOFF）。

### 4.3 已知限制 / 待业务
- Coverage：按文件路径匹配导致 headline 0.05% 仅代表文件交集；NPU-Excluded（P-06）未扣、NPU tier（P-07）pending；`recently-added.json` 为 envelope（含 `changes`）；cold history ~268 s，首次批量拉 ~18k blob；历史快照以当前 parser/rules 回放并对照历史 `ci_register.py`。
- NPU PRs：其他仓库（P-04）、PR sections（P-05）pending；1 年 upstream 约 37 min，`--no-upstream` 可缩短；2y 截断到 1y 并标注；真实 PR 标题/labels 中的 NVIDIA/AMD/ROCm 文本按 `label:npu` 规则保留。
- Day-0：模型名单（P-01）、workflows（P-02）、checkpoint 清单/来源（P-03）pending；页面空态；recipe parser 仅 readiness 统计；动态字段不猜。
- 规则 owner（P-08）待指定；AI/报告区不做；Summary/Benchmarks/Docker Images/Runner Health 未做；Copy/CSV、时区切换、部署/定时/专用 token 后置。

### 4.4 NPU PRs 增量采集（2026-12-25，e5d2f27）

- upstream 历史 UTC 日缓存改为永久（最近 2 天仍每次刷新）；merged 增加原始 items 缓存 data/cache/npu-prs/merged-cache.json（covered_from/to/dates、complete、repo/labels/version），可用缓存时只回看最近 
echeck_days=30 天并合并/重新 normalize；缺失/损坏/更早历史回退全量；失败不覆盖缓存。
- 真实测量：首次（merged 冷、upstream 已缓存）**148.0s / 35 请求**；第二次 warm **64.5s / 14 请求**（4 merged recheck + 7 open + 3 upstream；upstream 364/366 命中、merged 复用 1,237 条）；相对最初冷跑 415 请求 / 2227s，约 34× 请求减少、约 34× 提速。
- 测试：NPU PRs 140 passed/1 skipped；全量 **980 passed, 4 skipped**；页面 smoke 124/0。
- 20 分钟部署方案见 docs/design/06-deployment-plan.md（Cloudflare Worker Cron → workflow_dispatch；公开单仓 + Actions + Pages；warm 目标 3–5min）。

## 5. AMD 前端完全对齐（Option A）验收（2026-12-25）

- 用户选择 A；默认保留 AMD-only 空位（含 Nightly AI 报告），不造数；P-01~P-08 仍 pending。方案：`docs/plans/2026-12-25-amd-full-parity.md`。
- 提交：`361f1e8`（壳）、`89b5ddc`（Coverage）、`480cd51`（Nightly）、`0b978e8`（NPU PRs）、`b62e79b`（Day-0）。
- 差异审计与报告：`.superpowers/sdd/2026-12-25-amd-parity/{coverage,day0}-parity-report.md`、`shell/shell-parity-report.md`；`.superpowers/sdd/2026-12-24-nightly-ci/npu-prs-option-a-gaps.md`、`npu-prs-report.md` §10；`.superpowers/sdd/2026-12-25-nightly-parity/nightly-parity-report.md`；实时 AMD 基线 `.superpowers/sdd/2026-12-25-amd-parity/amd_*.html` 与 1440 截图。
- 自动化：pytest **992 passed, 4 skipped**；Node **68 passed**；页面 smoke Coverage 164/164、Nightly 60/60、NPU PRs 128/0、Day-0 90/90 + fixture 33/33；1440/500 无溢出/无控制台错误（成功加载）。
- 上线：Pages `https://li159362.github.io/ascend-sglang-ci-dashboard/`；首次 seed 成功；Cloudflare Worker cron `*/20`；warm runs ~3m11s–3m13s（06:40/07:00/07:20 UTC 2026-12-25 连续成功）。
- P2/未覆盖：Coverage card 4 仍为 Disabled Tests（NQ-15；AMD 为 All Registrations）、NPU Excluded/Gap/Tier pending；NPU PRs 其他 repo/真实 sections（P-04/P-05）、co-author/reviewer/merger/updated_at 未采集；Day-0 模型/CI/checkpoint（P-01..P-03）；Nightly AI 报告数据；共享壳 8 个 NPU tab；visitor 占位；其他 AMD 页面（Summary/Benchmarks/Docker Images/Runner Health 等）不在本轮四页范围。

### 5.1 Day-0 P-02 / P-09 补记（2026-12-25，`9f878e0`）

- P-02：用户答复先接 `nightly-test-npu.yml`、`nightly-pr-test-npu.yml`、`pr-test-npu.yml`；`full-test-npu` 按 NQ-04 手动单独/不计。`workflows_pending=false`；Day0 pending 移除 workflows；CI 仍 pending 于 P-01。
- P-09：新增 required recipe cells 待确认项（原表 Day-0 B4）；当前 required cells 临时取匹配 recipe 的全部静态 A3/A5 cells（14 recipes/40 NPU cells，36 verified/4 unverified；6 个动态/无静态 cells recipe 和 A2 不计）；`summary.required_cells` 保持 null；`pending=[model_list, required_cells, checkpoint_source]`。
- 工作簿 `待业务确认` 增加 P-09（P-01~P-09 共 9 项；P-02 已答）；`workflows_pending=false` 后页面显示 P-01/P-09/P-03 三项 pending。
- 测试：pytest **996 passed, 4 skipped**；Node 68；Day0 smoke 104/104，P-09-resolved 33/33，P-09-pending 22/22。

### 5.2 Day-0 P-10 临时模型（2026-12-25，`2583f91`）

- 用户指示：先按有专属 CI 的 13 个模型展示 Day-0；写入 `待业务确认` P-10，明确为临时口径、后续仍需业务确认；P-01/P-09 保持 pending。
- 实现：13 models / `models_provisional:true` / `available:true`；7 精确 recipe、6 recipe missing；多机 `suite+case` 精确 CI 映射（16 cases）；`extra-*` 来自 nightly-pr；`pr-test-npu` per-PR 数据不在 Nightly 快照（注明不伪造）；`full-*` 排除。
- 真实快照 2026-12-25T12:46Z：11 passing / 2 failing，CI 33/36 = 91.7%，`with_ci=13`、`with_recipe=7`、`required_cells=null`；pending P-01/P-09/P-03；warnings []。
- 测试：pytest **1001 passed, 4 skipped**；Node 68；Day-0 smoke 74/74 + P-09 fixtures 22/22、33/33。
- 文件：`config/day0_models.yml`、`collector/day0/{config,service}.py`、`web/templates/day0.html`、`web/static/js/day0.js`、Day-0 tests；工作簿 `待业务确认` P-10 + P-01/P-02 说明。

### 5.3 Day-0 NPU PR 标题归属（2026-12-26，`f0bf340`）

- 用户确认推荐规则：身份 `label:npu`；标题模型别名归属；base-only→该 base 全部变体；多模型命中；不用 `deepseek` label；不做 day0 指标；`revert` 仅 badge；1 年 merged+open；无 all-PR 分母。
- 实现：`collector/day0/prs.py` + 13 模型 `prs` 别名 config；行显示 `X merged · Y open` / `N NPU PRs naming it`；detail 列表含 state/title/author/date/base|variant/alias/revert；缺 NPU PR 快照 → `PRS_SOURCE_MISSING` + pending，不造假 0。
- 真实结果：1,547 merged + 619 open；81 PR 命中多模型；13 模型计数见 `07-day0-pipeline-models.md` §7；GLM-5 Top64 = 0/0（honest）；扩散/未纳入模型不误归属。
- 测试：Day-0 90 passed/1 skipped；全量 **1021 passed, 4 skipped**；真实 provisional smoke 99/99，fixture 33/33，P-09 22/22。
- 报告：`.superpowers/sdd/2026-12-25-amd-parity/day0-prs-report.md`。

### 5.4 Day-0 Cookbook / NPU tests（2026-12-26，`6b22e28`）

- Cookbook 行详情改为 docs.sglang.io cookbook 页面（12/13；Moonlight no page）；GitHub recipe 改为独立 Recipe source（7 个匹配 recipe 的模型）。
- NPU tests：注册文件 181/226 regs + 多机 matrix 16；47 unique files / 49 model-file attributions（43 scheduled/6 not）；模型级计数见 `07-day0-pipeline-models.md` §8；缺失源 pending、真实 0 不造假。
- 测试：Day-0 101 passed/1 skipped；全量 **1032 passed, 4 skipped**；Node 68；真实 smoke 122/122，fixture 33/33，P-09 22/22。
- 报告：`.superpowers/sdd/2026-12-25-amd-parity/day0-cookbook-tests-report.md`。

### 5.5 P-11 Day-0 model+hardware required + multi-node A3（2026-12-26，`cca5bda`/`cb06699`）

- 用户临时指示：required = 模型/子模型 + 硬件（A3/A5 当前；A2 不排除）；未验证计入；无 recipe 允许；动态/无静态排除；P-09 formal pending；补 multi-node hardware。
- 实现：Nightly per-line `multi_node_hardware: a3`（199 jobs + 36 matrix rows → A3；extra-a unknown）；Day0 `suites`/`shared_suites` → 22 dedicated / 14 shared；8 passing / 2 failing / 3 shared_only；20/22=90.9%；矩阵 A2/A3/A5；required 13（covered 8 / missing 5 / shared_only 2 / passing 4 / failing 2 / not_required 26）；DeepSeek-V4 Flash/Pro variant filter（Pro A5 filtered_out）。
- 测试：全量 **1046 passed, 4 skipped**（含未提交 Coverage 编辑的 1 个测试）；Node 68；Day-0 110/1；Nightly 576/2；smoke 146/146；fixture 33/33；P-09 22/22。报告 `.superpowers/sdd/2026-12-25-amd-parity/day0-p11-report.md`。
- 本地 commit，**未 push**；并发未提交 Coverage 编辑未纳入。
