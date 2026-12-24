# 设计评审记录（Review Log）

> 日期：2026-12-23
> 范围：设计草案 v0.1（`docs/sdd/constitution.md`、`docs/design/00`–`03`、`docs/specs/000`–`004`）
> 结论：**设计未冻结，暂不进入 plan/实现**；以下问题已回写文档，仍待用户/业务答复。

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
> 实现提交：`5666ad2`、`8619881`、`a9373f0`、`a1b6222`；文档与验收证据见随后的文档提交（`git log`）。
> 完整报告与本地产物（截图、CDP 脚本、采集 stdout）：`.superpowers/sdd/2026-12-24-nightly-ci/task-15-report.md`。

### 3.1 自动化测试

```text
$ python -m pytest -q
635 passed in 9.59s

$ node --test tests/js/nightly-render.test.mjs
17 passed, 0 failed
```

- pytest 覆盖 unit / contract / loopback e2e（fixture + `http.server`，无外网）；相对 Task 14 基线 `612` 新增 23 个测试：
  真实冒烟驱动的 3 个修复（run 查询收窄 2、网络重试 7、`--max-log-jobs` 14）+ 1 个模型/日志相关调整。
- JS 单测为 dev-only；站点运行不依赖 Node。

### 3.2 真实采集（非 fixture）

命令统一为 `python -m collector.cli collect nightly-ci --site site --data data ...`（`GITHUB_TOKEN` 来自 `gh auth token`）。

| 运行 | 参数 | 耗时 | runs / jobs | 日志 fetched / cached / errors | warnings | 输出 |
|---|---|---:|---:|---|---|---|
| A 2 天有界 | `--days 2 --max-log-jobs 6` | 113.3s | 10 / 660 | 23 / 1 / 0 | 7（4×cap + 3×unparsed） | 先写入 `site/`（后续被 C 覆盖） |
| B 缓存复跑 | `--days 2 --max-log-jobs 6`，同 `data/`，输出到临时 site | 36.1s | 10 / 660 | **0** / 24 / 0 | 7（同上） | 临时目录（不覆盖 `site/`） |
| C 14 天有界（当前 `site/`） | `--days 14 --max-log-jobs 6` | **342.2s** | **88 / 5301** | **6** / 24 / 0 | **8**（5×cap + 3×unparsed） | `site/api/nightly-ci/`（7d/14d + 88 个 run 详情） |

- A 的 `logs_cached=1` 来自 A 之前一次网络抖动失败的首次尝试（已缓存 1 个日志）；那次尝试同时暴露了网络重试缺陷（§3.5）。
- C 复用 A 的 24 个缓存日志，只为 `nv_weekly` 新下载 6 个（`logs_fetched=6`）；B 证明相同选择下缓存命中 24、下载 0。
- 日志缓存：`data/cache/nightly-ci/logs/` 共 30 个文件、105.2 MB（单文件 0.3–10.8 MB）；`site/api/` 共 14.5 MB。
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
- **job / 矩阵**：`jobs_detail_coverage = {with_jobs: 88, completed: 88, failed_fetches: 0, missing_logs: 0, unparsed_logs: 3, logs_fetched: 6, logs_cached: 24, jobs_total: 5301}`；
  矩阵 98 行（`npu_nightly` 29、`npu_nightly_pr` 13、`npu_image` 6、`nv_pr` 33、`nv_nightly` 10、`nv_weekly` 7）。
  14d 矩阵单元状态：pass 857、fail 204、skip 75、conditional 26、not_scheduled 210，`missing` 0（窗口内所有期望槽位都在宽限内被满足；
  `missing` 由 unit/e2e 测试覆盖）。条件 job 实测出现 skip/fail/conditional（如 `multi-node-poc-accuracy-odd-day/even-day`）。
- **真实日志解析**（取每线最新 run 的缓存日志；共 30 个日志）：27 个 job 解析出 Test Summary/TIMINGS；3 个 NV 日志无任何可解析标记
  （`simulator-test-gpu`、`simulator-test-cpu`、`nightly-test-diffusion`）→ `LOG_UNPARSED`，测试数保持 `null`/`—`，job 结论与链接保留。
  3071 个 test-like job 因 `--max-log-jobs 6` 未取日志，测试数保持未知（`null`/`—`，不是 0）。
  - `npu_nightly` 最新 run `51377200404`：`nightly-test-2-npu-a3` 14/14；`nightly-test-1-npu-a3` **29/30**，失败文件
    `test/registered/npu/.../speculative_inference/test_npu_ngram_mla.py`，`exit code 1`；`set-image-config` 为 gate（无测试数）；
    `multi-node-poc-accuracy-even-day` 失败、`multi-node-poc-accuracy-odd-day` skipped（条件 job）。
  - `nv_nightly` run `51351345919`：`nightly-test-1-gpu-large` **19/22**，3 个失败文件、`exit code 1`；总 Tests 91/94。
  - `nv_weekly` run `50557636736`：40/44、3 个 job 无计数；失败文件 exit code 实测 `1`、`-9`、`5`（只作事实展示）。
  - `npu_nightly_pr` run `51427093950`：122/122，4 个 job 出现 `Test Summary` 与 `TIMINGS` 数量不一致的 parse warning（如 6/6 vs 8/8），
    两者均保留；`nv_pr` run `51459873654`：24/24 等。
  - `nv_pr` run `51459873654` 共 156 个 job，`base-a-test-cpu` 等大量 NV job 正常归一化入矩阵（33 行）；`call-pr-test-extra` 等前缀 job 归一化正确。
- **构建线**：`npu_image` 14d 13 个 scheduled run 全部 success；矩阵 6 行（4×build + 2×merge），无测试数；PR 触发的
  `release-docker-npu-nightly` run 未进入；`npu_image` 不进入测试通过率/趋势（页面测试通过）。
- **unknown 不为 0**：页面实测 capped/未解析 job 显示 `—`；真实快照内未出现 `0/0`；`set-image-config` 等非测试 job 不贡献测试数。

### 3.4 构建、预览与浏览器冒烟

```text
$ python scripts/build_site.py
Built site in site

$ python -m http.server 8000 --bind 127.0.0.1 --directory site
# HTTP 验证：/nightly-ci/、status-days-7/14.json、runs/<id>.json、nightly.js、nightly-render.js、chart.umd.min.js、app.css、404.html、/ 全部 200
```

- 真实快照 headless Chrome（CDP）冒烟：
  - 2 天快照（`nv_weekly` 无 run）：**34/34** 通过；`nv_weekly` 显示 `Unknown` 卡、禁用 run 选择器、矩阵空态。
  - 14 天快照（当前 `site/`）：**38/38** 通过；6 张卡、7d/14d 切换、默认 `npu_nightly` 自动选 `51377200404`、
    35 个真实 job、失败文件/exit code、capped 警告（8 条）、图表、日视图、29 行矩阵、6 条解释、构建线（`npu_image` 6 job/6 行、Tests `—`）、
    `nv_weekly`（18 job、40/44、exit code 1/-9/5、7 行矩阵）、`nv_nightly`（27 job、19/22、10 行）、`nv_pr`（156 job、33 行）、
    `npu_nightly_pr`（29 job、122/122、mismatch warnings）均通过。
  - 无意外 console/page 错误（仅忽略 favicon）；页面资源全部同源本地文件（含本地 Chart.js）；页面文本无
    AI Analysis / AI Review / Analyze failure report / failure_report / Suspect PR / cause-fix / CI Monitor / Failures by PR Author。
  - 静态快照提示、`Updated …`、`Snapshot generated 2026-12-24 14:39`、`7 days`/`14 days` 范围可见；无残留 loading/error 占位。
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

### 3.6 验收标准对照（AC-NC-01..14）

| AC | 证据 |
|---|---|
| AC-NC-01 7d/14d | 真机：日视图 7↔14 行、矩阵表头 8↔15 列、范围 `12-18..12-24`↔`12-11..12-24`、卡片计数 7↔14 天变化；`test_schedule.py`/`test_aggregate.py`/`test_matrix.py` 覆盖上海边界；JS 测试覆盖窗口数据 |
| AC-NC-02 真实 job 归一化/解析 | 真机核对 ≥3 个 job：`nightly-test-2-npu-a3` success 14/14、`nightly-test-1-npu-a3` failure 29/30 + 失败文件 + exit 1、`set-image-config` gate、`multi-node-poc-accuracy-odd-day` skipped、`nv_nightly` 19/22、`nv_weekly` 40/44；解析值与缓存原始日志一致（`logparse` 单测 + 真机抽查） |
| AC-NC-03 事件过滤 | 真机 88 条 run 全为 `schedule`；窗口内真实 PR/dispatch/构建 PR run 均未出现；`test_source.py`/`test_service.py` 覆盖 |
| AC-NC-04 running / 跨天 | `test_aggregate.py`/`test_matrix.py`/`test_schedule.py` 覆盖 in_progress、跨天 running 与日报归属；本次真机采集时刻无 queued/in_progress run（未产生 false running；真实 running 场景未命中，见 §3.7） |
| AC-NC-05 not_scheduled / missed / conditional | 真机矩阵：pass 857 / fail 204 / skip 75 / conditional 26 / not_scheduled 210；条件 job 实测 skip/fail/conditional；`missing` 真机 0（槽位均满足），由 `test_matrix.py`/`test_schedule.py`/e2e fixture 覆盖；宽限 240 分钟可配 |
| AC-NC-06 日志缺失/解析失败 | 真机 3 个 NV 日志 `LOG_UNPARSED` → 测试数 `—`/`null`、结论/链接保留、无 0；capped job 同样未知；`test_service.py` 覆盖日志获取失败/未解析/多机豁免 |
| AC-NC-07 自动选最新有效 run | 真机默认选 `npu_nightly/51377200404`、`nv_pr/51459873654`、`nv_weekly/50557636736` 等；cancelled run 计入 `other` 不进分母、不被选为 latest；`test_aggregate.py`/JS 测试覆盖 |
| AC-NC-08 链接 | 真机 job/run 均含 Actions 链接（`html_url`），页面 Links 列可跳转；“No link” 由 JS/unit/e2e fixture 覆盖；`log_url` 当前恒为 `null`（页面显示 Actions 链接 + log_available） |
| AC-NC-09 无 AI | 页面文本 + HTML + 交互后全页检查均无 AI/失败分析术语；无 AI 模块/假功能 |
| AC-NC-10 NV 三线 | 真机 `nv_pr` 156 job/33 行、`nv_nightly` 27 job/10 行、`nv_weekly` 18 job/7 行；结构同 NPU；未解析日志保持未知并说明 |
| AC-NC-11 口径可复算 | 解释区列出 6 条线路、事件过滤、槽位/宽限、窗口、时区、通过率、构建线、日志来源；§3.3 通过率/计数均按原始数据复算一致 |
| AC-NC-12 构建线 | 真机 13 个 builds 全 success（7d 6 个）；矩阵仅 build/merge 6 行；Tests `—`；不进测试通过率/趋势；PR 构建 run 未进入；单测/e2e 覆盖 |
| AC-NC-13 英文 UI / 公共壳 | 真机英文界面；静态快照 + Updated + generated time；404 页；本地资源（无 CDN）；无 Copy/CSV；loading/error/empty/degraded 由 Task 14 fixture CDP + 2 天真机 `nv_weekly` 空态覆盖 |
| AC-NC-14 失败展示 | 真机失败 job + Actions 链接 + 文件级失败 + exit code（1、-9、5；137 在 fixture/单测中验证）；无根因/分类/AI 文案 |

### 3.7 未覆盖、后置与限制

- **完整 14 天全量日志回填未执行**：默认 `--days 14` 会取最近 7 天全部测试 job + 全部失败 job；按 2 天窗口实测 358 个日志推算，
  全量需数千个日志、105 MB 仅 30 个日志，耗时以小时计。当前 14 天快照为 `--max-log-jobs 6` 有界采集（每线 6 个日志 + 24 缓存），
  已显式标 `LOG_FETCH_CAPPED`/`degraded`；`jobs_detail_coverage` 显示 27 个已解析 job、3071 个未知 test-like job。
- **真实 running / missed / 空态**：采集时刻无 in_progress run，故真实数据未命中 running；14 天窗口所有期望槽位均满足，故真机无 `missing` 单元；
  两者由 unit/e2e 覆盖。真实空态由 2 天窗口的 `nv_weekly`（无 run → `Unknown`/空矩阵/禁用选择器）覆盖；真实缺失快照/缺失 run 错误态未在真机快照上触发
  （Task 14 fixture CDP 已覆盖）。
- **NV 日志形状**：`simulator-test-gpu`、`simulator-test-cpu`、`nightly-test-diffusion` 无 Test Summary/TIMINGS → 保持未知；是否补解析/真实日志 fixture 待定。
- **Test Summary/TIMINGS 不一致**：真实 NPU PR 日志出现，保留两者并展示 parse warning；不自动修正。
- **v1 限制**：无 run 线路显示 `Unknown` 且无矩阵行（`LineSummary` 无日程状态字段）；矩阵未到期槽位显示 `not_scheduled`（无 `pending` 状态）；
  run 搜索/状态筛选、趋势 hover 链接、30d、Copy/CSV、时区切换、GitHub Status、localStorage 后置；`base_path` 非空仅 builder 测试。
- **部署**：仅本地预览；未做 GitHub Actions 定时、专用 token、静态托管。
- **浏览器证据**：CDP 脚本与截图在 `.superpowers/`（gitignored）；提交内由 pytest/JS/e2e 覆盖。

### 3.8 证据文件

- 报告：`.superpowers/sdd/2026-12-24-nightly-ci/task-15-report.md`
- 采集 stdout/耗时：`task-15-collect-*.json/.txt`、`task-15-collect14-*`、`task-15-cachecheck-*`
- 浏览器冒烟：`smoke_real.py`（14 天快照，38/38）、`smoke_real_2day.py`（2 天快照，34/34）、`task-15-smoke-real-14day.txt`、
  `task-15-smoke-real-2day.txt` 及 `task-15-real-*.png` 截图
- 文档：`README.md`、`HANDOFF.md` §3.1、`docs/design/02-data-contracts.md`（警告码/覆盖字段补充）、
  `docs/plans/2026-12-24-nightly-ci.md`（实施状态）
