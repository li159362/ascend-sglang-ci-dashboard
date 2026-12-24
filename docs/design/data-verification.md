# 数据事实核验记录（Nightly CI / Day-0 / NPU PRs / Coverage）

> 采集时间：2026-12-23 21:40–22:05（Asia/Shanghai）。  
> 用途：为 4 页设计提供可复查的事实依据，不替业务做决定。文中「已核验」= 本轮用数据/命令/源码直接确认；「待确认」= 需业务或数据提供方决定。  
> 本轮未完成项与网络限制已显式标注，未把推断写成结论。

## 0. 采集基线与复现入口

- 本地 sglang 稀疏克隆：`C:\Users\lxb\.dsh\tmp\sglang-src`，HEAD `4f72fe1cb4bb90901efab60d61f0c83cf0f775b4`（2026-12-23 21:20:06 +0800）。
- 采集时 GitHub 线上 main：`7a3c46d4566cd54c8239396414777eed194df1db`（2026-12-23T13:42:49Z）。`compare/4f72fe1...7a3c46d` 显示 ahead 3；变更文件**不含** `.github/workflows`、`test/registered/npu`（但包含 `docs/src/snippets/configs`、mm_gen 单元测试、MLU 测试等）。**结论均以克隆 SHA 为准，并记录采集时刻。**
- AMD 镜像：`D:\project\dashboard-mirror\sglang-ci`；Coverage overview 的 `generated_at=2026-12-22T01:31:18+00:00`（09:31 CST），文件 mtime 2026-12-22 09:54。
- Python：`C:\Users\lxb\.dsh\dsh-runtimes\dsh-next-primary-runtime\dependencies\python\python.exe`（`PYTHONUTF8=1`）。
- 本轮临时产物目录：`C:\Users\lxb\.dsh\tmp\data-verifier\`（`coverage-utf8.json`、`jobs-*.tsv`、`job-*.log`、`recipe_scan2.out`、`npu-models-new.json` 等）。

复现命令（关键）：

```powershell
cd C:\Users\lxb\.dsh\tmp\sglang-src
& $py scripts/ci/utils/ci_coverage_report.py --output-format json > coverage.json   # 约 15.7s；PS 重定向为 UTF-16LE，需转 UTF-8
& $py scripts/ci/list_stage_models.py --backend npu --commit 4f72fe1 --output npu-models.json --markdown npu-models.md
gh api repos/sgl-project/sglang/actions/runs/51104596975/jobs?per_page=100 --paginate
gh api "search/issues?q=repo:sgl-project/sglang+label:npu+is:pr&per_page=1" --jq .total_count
```

## 1. Coverage

### 1.1 最新上游汇总 vs HANDOFF（已核验）

`ci_coverage_report.py --output-format json` 本轮重跑结果（克隆 4f72fe1）：

| 指标 | HANDOFF / 旧 overview | 本轮（2026-12-23） | 变化 |
|---|---:|---:|---:|
| NPU total | 358 | **362** | +4 |
| NPU enabled | 337 | **341** | +4 |
| NPU disabled | 21 | **21** | 0 |
| per_commit | 135 | **137** | +2 |
| nightly | 202 | **204** | +2 |
| NPU suite 数 | 32 | **33** | +1 |

全局 summary（上游）：`total=5643, enabled=5512, disabled=131`；`backend_summary` 含 10 个 backend：CUDA、AMD、NPU、CPU、XPU、MUSA、MLX、MPS、PPU、MLU。

差异拆解（逐条 diff 旧 `api/coverage/overview.json` 与本轮 `tests_by_suite.NPU`，新增 8 条、删除 0 条）：

- `mm-gen-npu` 4 条：`test_diffusion_bcg_npu.py`、`test_glm_image_distributed.py`、`test_server_1_npu.py`、`test_server_2_npu.py`（均 per-commit）。
- `test_npu_eager_swa_decode.py` 同时注册 `nightly-acc-test-4-npu-a5` 和 `nightly-test-1-npu-a3`（2 条 nightly）。
- `test_npu_glm53_flash_layer_split.py`（`extra-a-test-npu`，per-commit）。
- `test_npu_moe_activation.py`（`extra-b-test-1-npu-a3`，per-commit）。

成因判断：

- 旧 mirror 的 **backend 358 vs suite/folder 354** 差 4，且旧 per_commit 135 vs 旧 suite 明细 131 也差 4，与 4 条 mm_gen NPU 测试吻合（旧快照后端已计、suite 明细未计）。当前报告 `tests_by_suite`/`folder_summary` 均含 mm_gen（`mm_gen/unit`、`mm_gen/server/ascend`），所以 suite 明细 354→362（+8），suite 数 32→33。
- 当前 backend 362 = 旧 backend 358 + 4（eager_swa 2 条 nightly + glm53/moe_activation 2 条 per-commit），mm_gen 4 条旧 backend 已计，并非本轮新增总量。
- 因而：**HANDOFF 的 358/337/21/135/202/32 是旧口径（旧 backend + 旧 suite 32）；当前为 362/341/21/137/204/33。**「时间变化」（新增测试）+「multimodal_gen 进入 breakdown」两者共同造成数字变化。
- 口径校验（重要）：**不能表述为「HANDOFF 不含 mm_gen，去掉 mm_gen 即 358」**。当前去掉 mm_gen 恰好是 358/337/21，是因为新增 4 条非 mm_gen 测试（2 nightly + 2 per-commit）与 mm_gen 4 条相互抵消；按 per-commit/nightly 去掉 mm_gen 后是 **133/204**，与 HANDOFF 的 135/202 不一致。旧 backend per_commit 135 = 旧 suite 非 mm_gen per-commit 131 + mm_gen 4，说明 HANDOFF 的 backend 计数**已含** mm_gen；其 suite 32 则是未含 `mm-gen-npu` 的旧 breakdown。即 HANDOFF 自身混用了两个来源。
- 未取到 2026-12-22 的 `ci_coverage_report.py` 版本逐行比对（GitHub 历史 API 在 22:00 左右网络 EOF）；「旧 breakdown 不含 mm_gen」为基于差值的推断，非源码级复核。

### 1.2 NPU 按 suite 前缀拆分（已核验）

| suite 前缀 | suite 数 | total | enabled | disabled | per-commit | nightly |
|---|---:|---:|---:|---:|---:|---:|
| `extra-` | 10 | 164 | 164 | 0 | 133 | 31 |
| `nightly-` | 11 | 82 | 81 | 1 | 0 | 81 |
| `full-` | 10 | 90 | 88 | 2 | 0 | 88 |
| `mm-gen-npu` | 1 | 4 | 4 | 0 | 4 | 0 |
| 空 suite `""` | 1 | 22 | 4 | 18 | 0 | 4 |
| 合计 | 33 | 362 | 341 | 21 | 137 | 204 |

- **空 suite 22 条（4 enabled / 18 disabled）**：multi-node 测试不走 `run_suite.py`，由 `nightly-test-npu.yml` 的 matrix `test_case` 直接运行（`nightly-test-npu-e2e-multi-node.yml` 只做 `workflow_call`）。22 个文件名中 17 个出现在 `nightly-test-npu.yml` 的 `test_case` 里；18 条 disabled 中 **14 条仍被 nightly matrix 引用**（`performance testcase` / `accuracy testcase` / `mooncake testcase` / `Prefill CP deprecated` 等 disabled_reason）。未被引用的 5 条：`test_npu_glm4_6v_flash_1p_mmmu.py`、`test_npu_glm5_1_w4a8_1p1d_32p_in64k_out1k_50ms_aime26.py`、`test_npu_qwen3_omni_30b_a3b_thinking_1p_mmmu.py`、`test_npu_glm5_1_w4a8_1p1d_32p_in64k_out1k_50ms.py`（均 disabled），以及 enabled 的 `test_npu_deepseek_v4_pro_w4a8_16p_in128k_out1k_prefix90_20ms.py`（只在 `full-test-npu.yml`）。
  - 含义：Coverage 的 enabled/disabled **不能直接等同于「是否实际在跑」**；若把多节点算入 enabled，则 18 条中至少 14 条是实际执行却被统计为 disabled。
- **`full-*`**：10 个 suite / 90 条（88 enabled），只在 `full-test-npu.yml` 中出现；该 workflow 仅 `workflow_dispatch`（`pull_request` 被注释、无 schedule），且内部还有一个 `nightly-test-npu` 调用 job。`full-*` 不是每天跑，是否计入「NPU enabled / 可比测试 / gap」会直接改变分母（最多 ±90）。
- **计数单位**：362 是「注册条数」；唯一文件数 **306**（52 个文件重复注册、共多 56 条）；唯一且至少一条 enabled 的文件 285。按文件计 enabled=285，按注册计=341。21 个 disabled 文件均唯一。
- 源码佐证：`scripts/ci/utils/ci_coverage_report.py` 中 `collect_multimodal_gen_tests()` 合成 `mm-gen-<backend>` suite；`_MM_GEN_SUBDIR_BACKENDS` 有规则缺失告警（本轮 stderr 有 `cpu/test_lora_hub_coverage.py`、`cpu/test_performance_failure_policy.py` 2 条 warning）。

### 1.3 上游 JSON 字段 vs AMD overview 字段（已核验）

上游 `--output-format json` 顶层：`summary`（仅 total/enabled/disabled）、`backend_summary`、`folder_summary`、`tests_by_folder`、`tests_by_suite`、`gpu_count_summary`（1/2/4/8/16-GPU、Unsized）、`disabled_tests`。**没有** `generated_at`、`source`、`tiers`、`amd_excluded`、`amd_gap`、`cache`。`tests_by_suite[backend].suites[suite].tests[]` 字段为 `filename/folder/est_time/status/disabled_reason`（无 `path`）。

AMD `api/coverage/overview.json` 额外字段：

- `generated_at`、`source`（"Replicated locally from sgl-project/sglang main using the same AST parser…"）；
- `summary` 扩展：`amd_excluded_count=702`、`amd_excluded_registrations=765`、`amd_gap_count=436`、`amd_gap_registrations=443`、`cuda_registered_total_enabled=2098`、`cuda_enabled=1333`、`amd_enabled=1232`、`cuda_registered=1342`、`amd_registered=1309`、`amd_vs_cuda_coverage_pct=97.5`、`overall_coverage_pct=97.5`、`core_coverage_pct=138.9`；
- `tiers`：`core/extra/kernel/total`，含 `cuda/amd/cuda_enabled/amd_enabled/nv_only/gap/coverage_pct`（kernel/total 另有 `amd_registered/coverage_registered_pct`）；**无 NPU 字段**；
- `amd_excluded`（702 条，含 filename/folder/suite/reason/est_time/nightly）、`amd_gap`（436 条，含 tier 等）；
- `cache`：`tree_sha=ee1efcc6747468cdcf751f581ce00112bca09c0d`、`hit=miss`、`blobs_reused=0`、`blobs_fetched=3781`、`regs_cache_size=3781`、`stale_files=0`、`degraded=false`。
- `tests_by_suite`/`tests_by_folder` 的测试项比上游多 `path`、`suite` 字段；`folder_summary` 含 `NPU` 列。

**AMD overview 已包含 NPU**（已核验）：`backend_summary.NPU` = 358/337/21，per_commit 135 / nightly 202；`folder_summary` 有 8 个 folder 的 NPU 计数（合计 354）；`tests_by_suite.NPU` 32 suites / 354；`tests_by_folder` 8 folders / 354；`disabled_tests` 含 21 条 NPU。**但 `tiers`、`amd_excluded`、`amd_gap` 完全没有 NPU**；NPU 只是作为 `backend_summary` 被动带入。

### 1.4 Coverage 口径问题（用于设计，不替业务定）

- `summary` 是 AMD 中混合口径：registered 1309/1342=97.5%，enabled 1232/1333=92.4%（HANDOFF 数字已复核）；页面 headline 用 registered、footnote 写 enabled 的不一致仍在。
- 上游 NPU 当前 total/enabled 是注册条数且含 `full-*`、`mm-gen-npu`、`extra-*`，不是「可直接与 NVIDIA 对比的测试数」；在定义 NPU-Excluded / NPU 可比集合前，362 不能当作「NPU 覆盖分母」。
- 后端 358 与明细 354 的旧差异说明：**同一份数据里 total 与 breakdown 可能不同源**，实现时必须固定取数字段并做一致性校验（本轮新发现）。

## 2. Nightly CI

### 2.1 NPU 相关 workflow 清单、触发与状态（已核验，采集于 2026-12-23 21:45–21:55）

| workflow 文件 | 展示名 | 触发（cron 为 UTC） | GitHub state | 备注 |
|---|---|---|---|---|
| `nightly-test-npu.yml` | Nightly Test (NPU) | `0 16 * * *`（北京 00:00）、dispatch、workflow_call | active | 主力 nightly；当前 main 无 pull_request，PR 分支可自行加 |
| `nightly-pr-test-npu.yml` | Nightly PR Test (NPU) | `0 8,20 * * *`（北京 16:00/04:00）、dispatch | active | 只是 `uses: pr-test-npu.yml` + `run_all_tests: true`；不是 nightly-* 测试 |
| `nightly-test-npu-e2e-multi-node.yml` | Nightly Test (NPU) Multi Node Template | 仅 workflow_call | active | 无 schedule，被 nightly/full 调用 |
| `pr-test-npu.yml` | PR Test (NPU) | pull_request（main、`npu/**`、`npu-*`）、workflow_call | active | PR 主流程；含 `Analyze failure report` |
| `full-test-npu.yml` | Full Test (NPU) | 仅 workflow_dispatch | active | `pull_request` 被注释；无 schedule；含 `nightly-test-npu` job |
| `coverage-collection-npu.yml` | Coverage Collection (NPU) | dispatch、`0 20 */2 * *` | active | 调 `pr-test-npu` + `coverage_mode: true`；是 precision-test 覆盖率基线（OBS），**不是** coverage overview 数据源 |
| `release-docker-npu-nightly.yml` | Release Docker Images Nightly (NPU) | `0 14 * * *`、PR(paths)、dispatch | active | 镜像发布 |
| `release-docker-npu.yml` | Release Docker Images (NPU) | tag push、dispatch | active | 版本发布 |
| `ci-failure-monitor-diffusion-npu.yml` | CI Failure Monitor (Diffusion NPU) | 仅 workflow_call | active | 产 `failure_report.md` |
| `diffusion-ci-gt-gen-npu.yml` | Diffusion CI Ground Truth Generation (NPU) | 仅 dispatch | active | 不在 4 页范围 |
| `ci-model-inventory.yml` | CI Model Inventory | `0 9 * * *`、push/PR(paths) | active | 只跑 `--backend cuda` |
| `ci-coverage-overview.yml` | CI Coverage Overview | `0 6 * * *`、dispatch | active | 跑 `ci_coverage_report.py --section *`；`json-export` 产 `ci_coverage.json` |
| `_npu-pr-test-stage.yml` / `_npu-single-node-test-stage.yml` | PR Test Stage for NPU / Single Node Template | 仅 workflow_call | **disabled_manually** | API 状态为 disabled，但作为 reusable workflow 仍被调用执行（35 个 job 的父/子 job 可证） |

风险/注意（已核验）：GitHub `actions/workflows` API 返回 **217 条**（174 active / 43 disabled_manually），而本地克隆 `.github/workflows` 只有 **140 个 yml**；`single-test-npu.yml`（API active）、`release-model-data-npu.yml`（active）、`coverage-rate-test-npu.yml`（disabled）在仓库内容 API 返回 404，属于历史/已删 workflow。**不能用 API 列表当当前 workflow 清单**；应以仓库文件 + runs 为准。

### 2.2 最近一次 scheduled `nightly-test-npu` 的 job 结构（已核验）

Run `51104596975`：event=schedule，head `main@c23de43b`，created `2026-12-22T16:06:06Z`（北京 12-23 00:06），updated `2026-12-23T04:21:19Z`，conclusion=**failure**。共 **35 个 job**：26 success / 7 failure / 2 skipped。

- 失败 job：`nightly-perf-test-2-npu-a3 (0)`、`nightly-acc-test-2-npu-a3 (1)`、`multi-node-poc (glm_5_3_flash_w8a8_1p1d_16p_in128k_out1k_prefix100_20ms…)`、`multi-node-poc (glm_5_3_flash_w8a8_1p1d_16p_gpqa…)`、`multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix…)`、`multi-node-poc-hicache (test_npu_glm_5_3_flash_w8a8_1p1d_16p_mooncake…)`、`check-all-jobs`。
- 命名结构：父 job / 子 job 形如 `nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)`；`nightly-test-4-npu-a3` 分 2 个 partition `(0)`、`(1)`；multi-node 形如 `multi-node-poc (case, 1, 1, 1, test/registered/... / case)`，如 `multi-node-poc (deepseek_v4_flash_w8a8_1p1d_16p_in128k_out1k_prefix90_20ms, 1, 1, 1, ...)`。
- 顶层 job 名（`nightly-test-npu.yml`）：`set-image-config`、`nightly-test-1/2/4/8/16-npu-a3`、`nightly-perf-test-2/4/16-npu-a3`、`nightly-acc-test-2/16-npu-a3`、`nightly-acc-test-4-npu-a5`、`sgl-router-build-aarch64`、`multi-node-poc`、`multi-node-poc-accuracy-odd-day`、`multi-node-poc-accuracy-even-day`、`multi-node-mix-poc`、`multi-node-poc-hicache`、`check-all-jobs`。
- 最近 40 条 run（2026-12-09 起）中 **12 次 schedule 全部 failure**（12-11 至 12-22 每天一次）。这是当前 nightly 健康度事实，不是设计推断。

### 2.3 `nightly-pr-test-npu` 与失败分析链路（已核验）

- 最新 scheduled：run `51283705614`（2026-12-23T08:11:41Z）success；最新任意 event：run `51307607216`（workflow_dispatch，2026-12-23T10:18:20Z）failure。页面/接口若说「latest」，需明确按 event 过滤。
- job 结构：`pr-test-npu / set-image-config`、`check-changes`、`extra-a-test-npu`、`extra-a-test-npu-cov`（nightly 下 skipped）、`extra-b-test-1/2/4/8/16-npu-a3`（每 job 带 `(0)/(1)` partition）、`extra-c-acc-test-2/16`、`extra-c-perf-test-2/16`、`multimodal-gen-test-1/4-npu-a3`、`recommend-tests-from-coverage`（nightly skipped）、`Analyze failure report / cross-reference failures with recommendations`、`pr-test-npu-finish`、`setup-covstub`（skipped）。成功 run 的 `Analyze failure report` 也 success；失败 run 中它 success、`pr-test-npu-finish` failure。
- 链路：`nightly-pr-test-npu.yml` → `pr-test-npu.yml`（`run_all_tests: true`）；`pr-test-npu.yml` 的 `analyze-failure-report`（name `Analyze failure report`）→ `ci-failure-monitor-diffusion-npu.yml`（`if: !cancelled() && inputs.coverage_mode != true`，`log_artifact_pattern: selected-test-logs-*`）；后者写 `./test-logs/failure_report.md` 并上传 artifact **`failure-analysis-report`**。`coverage-collection-npu.yml`（coverage_mode=true）会跳过该 job。
- 归属：`failure_report.md`、推荐测试、失败归因属于 **AI/失败分析**，本期不做；但 `pr-test-npu-finish`、`check-all-jobs` 等 gate 结果仍影响 run conclusion。
- 未独立完成：22:00 左右查 `51307607216`/`51283705614` artifacts 时 GitHub API EOF；`failure-analysis-report` artifact 的存在性由 workflow 源码 + job success 佐证，未再次 API 列目录确认。

### 2.4 日志可解析标记（已核验，基于 2 份真实 job log + 源码）

- `Test Summary: {passed}/{files} passed`（`python/sglang/test/ci/ci_utils.py:476`）：
  - 通过 job `157808625318`（nightly-test-1，30 个测试）：`2026-12-22T17:18:00.7359581Z Test Summary: 30/30 passed`。
  - 失败 job `157808627779`（nightly-perf-test-2）：`Test Summary: 9/10 passed`。
- `Begin ({i}/{len(files)-1}):`（`ci_utils.py:293`）：分母是 **文件数−1**，不是总数。通过日志 30 行：`Begin (0/29)`…`Begin (29/29)`；失败日志 10 行：`Begin (0/9)`…`Begin (9/9)`。解析时不要用 `i/n` 推总数。
- TIMINGS JSONL：`========== TIMINGS BEGIN ==========` 与 `========== TIMINGS END ==========` 之间，每执行一个文件一行 JSON；去掉 GitHub 时间戳前缀后可 `json.loads`。字段：`file`（仓库相对路径）、`passed`（bool）、`elapsed`（整数秒）。两份日志分别 30/30、10/10 行全部解析成功；失败日志有 1 条 `{"file":"test/registered/npu/performance/qwen3_6_35b_a3b/test_npu_qwen3_6_35b_a3b_1p_in3k5_out1k5_50ms.py","passed":false,"elapsed":131}`。
- FAILED 形式（`ci_utils.py:401,485`）：
  - 单文件：`✗ FAILED: /__w/sglang/sglang/test/registered/npu/performance/qwen3_6_35b_a3b/test_npu_qwen3_6_35b_a3b_1p_in3k5_out1k5_50ms.py returned exit code 137`（日志中是绝对路径）。
  - 汇总块：`✗ FAILED:` 后跟缩进 `  <file> (exit code N)`。
  - 另有 `✗ TIMEOUT: <file> after N seconds`、`[CI Retry] Attempt n/m for <file>`、`↻ RETRIED:` 等标记（源码有；样本日志未触发重试）。
  - `exit code 137` 通常表示进程被 SIGKILL（超时或 OOM）；页面若展示原因，不要把 137 直接说成断言失败。
- 失败日志时长：job 157808627779 从 16:07:02Z 到 17:04:52Z（约 58 分钟），1.82MB；通过的 nightly-test-1 约 1h12m、3.88MB。

### 2.5 PR 分支临时触发 nightly 的现象（已核验）

- 实例：run `51296256365`，`event=pull_request`、`run_attempt=2`、`head_branch=npu/glm5-3-flash-perf-16p`、`head_sha=3eead4132ea0e801266bf644bbbb22f16eae4c2a`、created `2026-12-23T09:19:06Z`、conclusion=failure。
- 该 PR 分支的 `.github/workflows/nightly-test-npu.yml`（`contents?ref=3eead413`）在 `on:` 下**新增了 `pull_request: branches: [main]`**，并写入临时逻辑：`if [ -z "$JOB_FILTER" ] && github.event_name == "pull_request"` 时把 job_filter 固定为 `nightly-test-1/2/8/16-npu-a3, nightly-acc-test-2-npu-a3`，并注释掉 multi-node-hicache 的恢复条件。当前 main 的该文件没有 `pull_request` 触发器。
- 后果：按 workflow 拉 runs 时，最近 14 天 40 条 run 中 **28 条 pull_request**（11 action_required、8 failure、7 success、2 cancelled）vs **12 条 schedule（全 failure）**。若不过滤 event，nightly 页会被 PR 试跑淹没，且结论错误。必须 `event=schedule` 过滤，或在数据中标注 event/origin。

### 2.6 日志下载成本与 artifacts（已核验；整 run 未完整成功）

- 单 job：`GET /actions/jobs/157808627779/logs`（token）→ 1,821,643 bytes，**254.5s**（约 7.2 KB/s）；`curl -L` 最终 HTTP 200。未带 token → **403**，即 `actions/jobs/{id}/logs` 必须带 token。另一份 3.88MB（job 157808625318，23,130 行）由既有临时文件提供，未记录下载耗时。
- 整 run：`GET /actions/runs/51104596975/logs` 303 重定向到签名 URL；本轮下载 **4,272,520 bytes / 83.8s 后 curl error 18（transfer closed）**，zip 校验失败（`BadZipFile`）。旧临时 `run-logs.zip` 3.5MB 也非合法 zip。因此「整 run logs zip 完整大小」未实测，仅知 ≥4.27MB。
- 14 天日志规模（粗估，非完整实测）：14 天内 `nightly-test-npu` 有 12 次 scheduled run，最近一次 35 个 job、单 job 日志 1.8–3.9MB（仅两个大 job 样本）；仅按整 run zip ≥4.27MB 估，12 次 scheduled ≥约 51MB 压缩日志，另有 28 次 PR 试跑与 9+ 次 nightly-pr 运行。**本轮未测全部 job 体积，不能给出精确 GB 数；建议页面不实时下载日志，改为预计算元数据/按需单 job 拉取。**
- artifacts（run 51104596975，均未过期）：16 个，共 29,120,381 bytes；其中 15 个 `npu-metrics-*`（合计 12,206,768 bytes，如 `npu-metrics-deepseek_v4_flash_0731_w8a8_1p1d_16p_gpqa-attempt-1` 1.5MB、`npu-metrics-kimi_k3_w4a8_32p_gpqa-attempt-1` 4.0MB）+ `sgl-router-aarch64-nightly-npu` 16,913,613 bytes。本期 Nightly CI 不一定用，但后续 Benchmark 页若需历史，应尽早落库（artifacts 有保留期）。

## 3. Day-0

### 3.1 recipe 中 a3/a5 声明、镜像与 verified cells（已核验）

扫描 `docs/src/snippets/configs/**/*.jsx`（232 个文件；114 个含 `supportedHardware`）：

- 声明支持 a3/a5 的 recipe：**19** 个。
- 其中声明了 a3/a5 `dockerImages` 的：**11** 个（均含 a3；同时含 a5 的只有 `deepseek-ai/deepseek-v4.jsx`、`moonshotai/kimi-k3.jsx` 2 个）：`MiniMaxAI/minimax-m3.jsx`、`Qwen/qwen3.8.jsx`、`deepseek-ai/deepseek-v4.jsx`、`moonshotai/kimi-k3.1-pro.jsx`、`moonshotai/kimi-k3.jsx`、`tencent/hy3-preview.jsx`、`tencent/hy3.jsx`、`zai-org/glm-5.1-ascend.jsx`、`zai-org/glm-5.2.jsx`、`zai-org/glm-5.3-flash.jsx`、`zai-org/glm-5.3.jsx`。
- 声明了 a3/a5 但**没有** a3/a5 `dockerImages` 的 8 个：`deepseek-ai/deepseek-v4_1.jsx`、`Qwen/qwen4.jsx`、`Wan/wan22.jsx`、`BlackForestLabs/flux.jsx`、`Qwen/qwen-image.jsx`、`Qwen/qwen-image-2.1.jsx`、`TongyiMAI/z-image-turbo.jsx`、`Wan/wan21.jsx`（后 5 个本身没有 `dockerImages` 块或只覆盖非 NPU 平台）。
- cells：13 个 recipe 含 a3/a5 cell，共 **33** 个（a3 22 / a5 11），**29 verified**（a3 20 / a5 9），**4 in-progress**（`Qwen/qwen4.jsx` 的 2 个 a3 + 2 个 a5）。另有 3 个 benchmark 文件含 6 个未 verified 的 a3/a5 cell，不计入 recipe：`Qwen/qwen3-ascend-benchmarks.jsx`（4）、`moonshotai/kimi-k3.1-pro-benchmarks.jsx`（1）、`tencent/hy3-benchmarks.jsx`（1）。
- **DeepSeek V4.1（`deepseek-ai/deepseek-v4_1.jsx`）确认缺 a3/a5 image**：`supportedHardware` 含 a3、a5；`dockerImages` 仅 `h200/b200/b300/gb300/vera-rubin/mi355x/rtxpro6000`；但有 4 个 a3/a5 cell（2 a3 + 2 a5）且全部 `verified: true`、`verificationStatus: "verified"`。该 recipe 在 a3/a5 下 `runModes` 返回 `["python"]`（不走 docker），所以「缺 image」是否影响页面/是否必须补，需要业务判断（功能清单/需业务确认表已列此问题，本轮确认并补全了 4 个 verified cell 的事实）。
- 仅 **2/7** 个声明 a5 的 recipe 有 a5 镜像（DeepSeek-V4、Kimi-K3）；19 个声明 a3 的 recipe 中 11 个有 a3 镜像，a5 镜像缺口更集中；`Qwen/qwen4.jsx` 有 6 个 a5/a3 cell 但无 a3/a5 镜像且 4 个 in-progress。

### 3.2 `list_stage_models.py --backend npu`（已核验，克隆 4f72fe1，16.4s）

- 输出：`32 suites, 0 runner labels, 5 distinct models, 0 parse failures, 32 unmapped suites`。
- `suite_count=32`、`model_count=5`、`runner_label_count=0`、`all_models=["FP16/BF16","LxzGordon/URM-LLaMa-3.1-8B","Qwen/Qwen3.6-35B-A3B-FP8","meta-llama/Llama-3.1-8B-Instruct","meta-llama/Llama-3.2-1B-Instruct"]`；`parse_failures={}`；`runner_labels={}`；`unmapped_suites` = 全部 32 个。
- `suite=""` **没有被排除**：它作为 32 个 suite 之一出现在 `suites` 和 `unmapped_suites` 中（4 个 unresolved 文件、0 models）。mm_gen 的 4 个 `mm-gen-npu` 测试**不在**该 inventory 中（工具扫描 `test/registered`，不含 `python/sglang/multimodal_gen/test`），所以 32 与 Coverage 的 33 差 1 个 suite。
- 有模型的 suite 仅 3 个：`extra-a-test-npu`（1，`FP16/BF16` 明显是误识别）、`full-test-1-npu-a3`（3 个 Llama/URM）、`nightly-acc-test-4-npu-a5`（1 个 Qwen3.6-35B）；其余 29 个 suite 0 模型。未解析文件合计 **331** 个。
- 原因：所有 NPU suite 的 `runner_config` 都是 `None`；`scripts/ci/runner_configs.yml` 里没有 NPU 条目（只有 CUDA 配置），`_npu-pr-test-stage.yml` 直接把 `runner_config` 当 `runs-on` label 用（如 `linux-aarch64-a3-2-`）。因此 0 runner labels / 32 unmapped。
- 对 HANDOFF 判断的影响：「NPU runner 已有权重缓存，Model Inventory 不是 Day0 卡点」**在仓库里无法验证**（inventory 未生成、无 runner label、解析覆盖率低）；是否需要 NPU Model Inventory、缓存由谁维护，是新增待确认项，不在本轮替业务定。

### 3.3 `ci-model-inventory.yml`（已核验）

- 唯一生成步骤：`python3 scripts/ci/list_stage_models.py --backend cuda --commit "${{ github.sha }}" --output models-per-stage.json --markdown inventory.md`（L51–57）。**只跑 cuda**，workflow 内没有任何 npu 参数；NPU 模型/权重/recipe 的 inventory 目前未在 CI 产出。
- 触发：push main（`test/registered/**`、`scripts/ci/...` 等 paths）、PR（仅工具自身 paths）、`0 9 * * *`（北京 17:00）。

### 3.4 `test/registered/npu` 候选（仅列事实，不替业务定名单）

- 8 个一级目录、180 个 `.py` 文件：`accuracy`、`basic_function`、`interface`、`llm_models`、`performance`、`reward_models`、`rl`、`vlm_models`。
- `accuracy` 下 24 个模型目录：deepseek_v3_2、deepseek_v4_flash、deepseek_v4_pro、glm4_6v_flash、glm4_7_flash、glm5_1、glm5_3、glm5_top64_pruned、kimi_k2_6、kimi_k3、minimax_m2_5、moonshotai_moonlight_16b_a3b、qwen3-8b、qwen3_30b_a3b、qwen3_32b、qwen3_5_9b、qwen3_6_27b、qwen3_6_35b_a3b、qwen3_next_80b_a3b_instruct、qwen3_omni_30b_a3b_thinking、qwen3_vl_30b_a3b、qwen3_vl_30b_a3b_thinking、qwen3_vl_8b、qwen3_vl_8b_thinking。
- `performance` 下 8 个：deepseek_v4_flash、deepseek_v4_pro、glm5_1、glm5_3、kimi_k3、qwen3_5_397b、qwen3_6_27b、qwen3_6_35b_a3b。
- `basic_function` 下 15 个功能域（HiCache、api_related、backends、dllm、dp_attn、memory_and_scheduling、moe、offloading、optimization_debug、parallel_strategy、parameter、pd_disaggregation、quant、runtime_opts、speculative_inference）；`rl` 下 5 个；`interface`/`llm_models`/`reward_models`/`vlm_models` 无子目录。

## 4. NPU PRs

### 4.1 GitHub Search 计数与限制（已核验，2026-12-23 21:55 CST 左右）

| 查询 | total_count |
|---|---:|
| `repo:sgl-project/sglang label:npu is:pr` | 3383 |
| 同上 `is:merged` | 1600 |
| 同上 `is:open` | 603 |
| `repo:sgl-project/sglang is:pr NPU in:title` | 2177 |
| `repo:sgl-project/sglang is:pr Ascend in:title` | 642 |
| `repo:sgl-project/sglang is:pr label:run-ci-npu-extra` | 208 |
| `label:npu is:merged merged:>=2026-11-23`（近 30 天） | 305 |
| `label:npu created:>=2026-12-09`（近 14 天） | 333 |

- Search item 字段：`number/title/state/created_at/closed_at/user.login/labels[]/pull_request.merged_at/html_url`（已用 merged 与 open 样本确认 `merged_at` 可读；open 为 null）。**不包含** additions/deletions/reviewers/merged_by；若只需要 merged trend、作者、时间窗、标题/label 分段，字段已足够；需要代码量/评审人时再查 PR 详情。
- 限流：Search 30 次/分钟（本轮 9 次调用后 remaining 30→21）；实测 `page=11&per_page=100` 返回 **422 "Only the first 1000 search results are available"**。`label:npu`（3383）与 `is:merged`（1600）都超过 1000，**必须按 `created:`/`merged:` 时间窗分片**（或 GraphQL/本地归档），否则只能拿到前 1000 条。`total_count` 本身不受 1000 限制。
- 30 天 305、14 天 333 说明 NPU PR 量级不小；与 AMD tracker 的 3443 条（730 天，多条件规则）不是同一口径，不能直接对比或照搬。

### 4.2 仓库 NPU 相关 label（已核验，labels 共 102 个）

- `npu`（无描述）、`run-ci-npu-extra`（"CI: opt in to the Ascend NPU PR test workflow (requires run-ci)"）；相关的通用 label：`run-ci`、`run-ci-extra`、`run-ci-amd-extra` 等；**没有 `ascend` label**。
- PR 自动运行 NPU 的触发是 `label:run-ci-npu-extra`（还需 `run-ci`），与 `label:npu` 不是一一对应（`label:npu` 3383 vs `run-ci-npu-extra` 208）。
- 分段（NPI/Performance/CI-CD/Models 等）在仓库 label 中没有现成分类；需要业务确认标题/作者/label 规则（需业务确认表已列 PR 提交规范问题）。

### 4.3 AMD PR tracker JSON 结构（供 NPU 映射，已核验）

- 目录 `api/amd-pr-tracker/`：`merged-trend.json`、`aiter-prs.json`、`cibot-prs.json`、`inferencex-prs.json`、`miles-prs.json`、`mono-prs.json`、`mori-prs.json`、`files.json`（`{"files":[]}`）。
- `merged-trend.json`：`version=3`、`days=730`、`base="main"`、`start=2024-12-23`、`end=2026-12-22`、`covered_from=2024-12-23`、`upstream`（730 个 `YYYY-MM-DD -> 当日合并 PR 数`）、`amd_prs`（3443 条，字段 `number/title/author/merged_at/criteria/coauthors/reviewers/merged_by`）、`amd_authors`（83 个登录名）、`recheck_date=2026-12-22`、`generated_at=2026-12-22T01:32:01+00:00`。
- `criteria` 组合（命中规则）示例：`related` 969、`people+tag+title+related` 698、`people+title+related` 561、`title+related` 284、`tag` 262 等，说明 AMD 的分段/归属是多条件规则而非单一 label。
- 近 7/14/30 天：`upstream` 526/1151/2485，`amd_prs` 100/243/529。其他仓库 JSON（miles/cibot 等）结构为 `key/repo/name/match/days/earlier_repos/merged/open/generated_at`，`merged/open` 条目含 `number/title/url/author/created_at/updated_at/label...`。
- 对 NPU 的映射建议（仅数据视角，规则待业务定）：`upstream` 对应 sglang 全部 PR 每日合并数；`amd_prs` 对应 `label:npu`（或业务确认的 title/author 规则）合并 PR；`amd_authors` 对应 NPU PR 作者集合；多仓库是否纳入需业务确认（需业务确认表已列，不在本轮定）。

## 5. 新增待确认问题 / 风险（HANDOFF、功能清单、需业务确认表未覆盖或需补充）

> 功能清单/需业务确认表已覆盖的（NPU-Excluded、Tier 映射、Day0 模型名单/required cells/流水线/checkpoint、PR 分段规范、PR 仓库范围、NPU image 缺失）不重复列；以下是本轮新发现。

1. **Coverage total 与 breakdown 可能不同源**：旧 mirror `backend_summary.NPU=358`，但 `tests_by_suite/folder_summary` 合计 354（差 4 条 per-commit，对应 mm_gen）。Coverage 页的「NPU 总登记/已启用」以哪个字段为准？是否需要一致性校验/以明细重算？[待业务/数据确认]
2. **`mm-gen-npu` 4 条是否纳入 NPU Coverage headline/可比/gap？** 当前已进入 suite/folder 明细；HANDOFF 的 358 未含该 suite 数。多模态生成测试与 LLM 测试是否同一口径？[待业务确认]
3. **多节点空 suite 的 enabled/disabled 口径**：22 条空 suite 中 14 条 disabled 仍被 nightly matrix 实际执行；1 条 enabled 只在 full-test 跑。Coverage 的「enabled」是否应改按「实际执行工作流」判定？还是仍按 `register_npu_ci`？[待业务确认]
4. **`full-*` 90 条是否计入「NPU enabled / 可比 / gap」**：`full-test-npu.yml` 仅手动触发、含 88 enabled 全量测试；若计入会显著抬高 enabled 与 gap 分母。HANDOFF 未区分。[待业务确认]
5. **计数单位**：NPU 362 注册条数 vs 306 唯一文件（285 个有 enabled 注册）；headline、by-suite、by-folder、disabled 是否统一单位？[待业务确认]
6. **Nightly 数据必须按 event 过滤**：最近 14 天 `nightly-test-npu` 28 条 PR 试跑 vs 12 条 schedule；PR 分支可改 workflow 新增 `pull_request` 触发（run 51296256365 已证）。是否只展示 `event=schedule`，PR 试跑另列/丢弃？[待业务确认]
7. **Nightly 当前 12/12 次 scheduled 全部 failure**：失败集中在 perf/acc/多节点/check-all-jobs；本期不做失败分析，Nightly 页要展示「失败状态 + 失败 job 名 + 日志链接」还是仅状态？失败是否包含基础设施问题需人工判断。[待业务确认]
8. **`nightly-pr-test-npu` 与 `nightly-test-npu` 是两个不同流水线**：前者是每晚 2 次重跑 PR 套件（extra-*），后者是 00:00 跑 nightly-*；两者若混在一个「Nightly CI」页，会混淆测试集合与成败。需确认页面范围包含哪条。[待业务确认]
9. **`coverage-collection-npu.yml` 不是 Coverage 看板数据源**：它每 2 天生成 precision-test 覆盖率基线到 OBS；看板 JSON 来自 `ci-coverage-overview.yml`（每日 06:00 UTC，全 backend）。数据源选型需明确，避免接错。[待数据确认]
10. **日志获取成本与稳定性**：单 job 1.8MB 下载约 254s，整 run zip 4.27MB 下载 84s 后中断且不合法；未带 token 403。页面应展示日志链接/预计算结果而非在线拉全量；14 天日志规模需另做一次受控采集才能精确估算。[待数据/工程确认]
11. **workflow 清单的「active/disabled」不能直接用 GitHub API**：API 返回 217 条（含仓库已删的 `single-test-npu`/`release-model-data-npu` 等），且复用的 `_npu-pr-test-stage`/`_npu-single-node-test-stage` 标成 `disabled_manually` 却仍被执行。清单应以仓库 yml + runs 统计为准。[待工程确认]
12. **list_stage_models NPU 结果不可直接作为模型清单**：0 runner labels、32/32 unmapped、5 个模型中含 `FP16/BF16` 误识别、331 个未解析文件、漏 mm_gen；`ci-model-inventory.yml` 只跑 cuda。「runner 已有权重缓存、Model Inventory 不是卡点」的结论需要缓存维护方确认，不能由本工具证明。[待业务/工程确认]
13. **NPU PR 的 Search 取数上限**：`label:npu` 3383、merged 1600 均 >1000，必须按时间窗分片；30 次/分钟限流。是否需要预归档（如每日落盘）而非页面实时 Search？[待工程确认]
14. **a5 镜像/recipe 缺口**：19 个声明 a3/a5 的 recipe 中只有 2 个有 a5 image（DeepSeek-V4、Kimi-K3）；DeepSeek-V4.1 有 4 个 verified a3/a5 cell 但无 a3/a5 image（a3/a5 下走 python 模式）。页面「Recipe image」字段对无 image 的 NPU recipe 如何展示/是否必须补，需业务定。[待业务确认]
15. **latest 的定义**：`nightly-pr-test-npu` 最新 scheduled 是 success，最新任意 event 是 workflow_dispatch failure；`nightly-test-npu` 最新 scheduled 是 failure。接口/页面需明确 event 过滤与「最新」口径。[待业务确认]

### 已验证 vs 待业务确认（速览）

- **已核验**：Coverage 当前 362/341/21/137/204/33 及拆分、旧 358/354 差异与 8 条新增、AMD overview 含 NPU 且 tiers/gap 无 NPU、summary 97.5% vs 92.4%、workflow 清单/触发/状态、最近 scheduled run 35 job 与 7 失败、nightly-pr 链路与 failure_report.md、日志 4 类标记与样例、PR 触发 nightly 实例与 28:12 污染、日志下载 403/254s/4.27MB 中断、16 个 artifacts、recipe 19/11/8 与 33 cell、list_stage_models 32/0/5/331、Search 8 组计数与 422 上限、label 清单、AMD tracker 结构。
- **待业务确认**：上列 1–15（尤其 2/3/4/5 的 Coverage 口径、6/8 的 Nightly 范围、12 的 Model Inventory、14 的 a5 recipe/image 展示）。
- **本轮未完成/受网络限制**：12-22 版 `ci_coverage_report.py` 历史比对（GitHub API EOF，旧差异原因部分为推断）；整 run logs zip 完整体积（下载中断）；`failure-analysis-report` artifact 的二次 API 列目录（源码+job success 佐证）；14 天全量日志精确体积（仅按 12 次 run × ≥4.27MB 粗估）。

### 关键数据文件与命令

- Coverage：`C:\Users\lxb\.dsh\tmp\data-verifier\coverage-utf8.json`（本轮）、`coverage.json`（原始 UTF-16LE）；脚本 `cov_npu.py`、`npu_diff2.py`、`amd_npu.py`。
- Nightly：`runs-nightly-test-npu.utf8.json`、`jobs-51104596975.tsv`、`jobs-51296256365.tsv`、`runs-nightly-pr-test-npu.json`、`jobs-51283705614.tsv`、`jobs-51307607216.tsv`、`artifacts-51104596975.tsv`、`nightly-test-npu-3eead413.yml`。
- 日志：`C:\Users\lxb\.dsh\tmp\job-log.txt`（job 157808625318）、`data-verifier\job-157808627779.log`、`log_parse.py`。
- Day-0：`data-verifier\recipe_scan2.py` / `recipe_scan2.out`、`recipe_split.py`、`npu-models-new.json`。
- PR：`labels-all.json`、`search-npu-sample.json`、`search-npu-merged-sample.json`；AMD `D:\project\dashboard-mirror\sglang-ci\api\amd-pr-tracker\merged-trend.json`。
