# Day-0 对接流水线里的模型清单（2026-12-25）

> 研究范围：上游 `sgl-project/sglang` `main`（本地 checkout `bc1feb596`，2026-12-25 更新）的 3 条 Day-0 流水线：
> `nightly-test-npu.yml`（Nightly Test NPU）、`nightly-pr-test-npu.yml`（Nightly PR Test NPU）、`pr-test-npu.yml`（PR Test NPU）。
> 流水线 **job 都是 suite/NPU 数命名，没有 model 字段**；下表的模型是从实际被这些 workflow 调用的 suite 注册的测试文件、多机 matrix test_case 和 multimodal NPU case 反推出来的，不是官方模型清单。
> 因此 P-01（模型名单）仍要业务确认；本清单只用于说明“这些流水线里实际出现哪些模型”。

## 1. 每条流水线跑哪些 suite

| 流水线 | 触发的 suite | 模型侧覆盖 |
|---|---|---|
| `nightly-test-npu.yml` | `nightly-test-{1,2,4,8,16}-npu-a3`、`nightly-perf-test-{2,4,16}-npu-a3`、`nightly-acc-test-{2,16}-npu-a3`、`nightly-acc-test-4-npu-a5`、多机 POC（`nightly-poc-multi-node-*`） | 专属 perf/acc/多机/HiCache 模型 + 基础/RL 测试 |
| `nightly-pr-test-npu.yml` | 调 `pr-test-npu.yml`，`run_all_tests: true`：`extra-a-test-npu`、`extra-b-test-{1,2,4,8,16}-npu-a3`、`extra-c-acc/perf-test-*`、`multimodal-gen-test-{1,4}-npu-a3` | PR 套件里的专属模型 + 基础/RL + diffusion |
| `pr-test-npu.yml` | PR 触发；按改动文件选择 `extra-a/b/c`、multimodal 的子集（不跑 nightly 多机/perf 套件） | 每次 PR 覆盖的模型是子集，不固定 |

## 2. 模型清单（在 3 条流水线中有专属测试的）

### DeepSeek
- **DeepSeek-V4 Flash**：nightly-perf/acc、nightly multi-node、extra-c-acc-16
- **DeepSeek-V4 Pro**：nightly multi-node accuracy
- **DeepSeek-V4.1 Flash**：nightly multi-node HiCache；PR extra-a 的 SWA 配置测试
- **DeepSeek-V4**：nightly/extra-b 的 RL indexer、HiCache L2 pool 测试

### Qwen
- **Qwen3.6-27B**：nightly-perf-2/4、nightly-acc-2、extra-c-perf-2
- **Qwen3.6-35B-A3B**：nightly-perf-2、nightly-acc-2、extra-c-perf-2
- **Qwen3.5-397B**：nightly-perf-16、nightly multi-node HiCache、extra-c-perf-16
- **Qwen3-8B**：nightly-test-8 / extra-b-8 的 FFN prefetch 测试

### GLM
- **GLM-5.3**：nightly-perf-2、nightly multi-node、nightly HiCache（多机/16P）
- **GLM-5.3 Flash**：nightly-perf/multi-node/HiCache
- **GLM-5 Top64 pruned**：nightly-acc-16、extra-c-acc-16
- **GLM-5.2**：nightly-test-2 / extra-b-2 的 RL indexer 测试

### Kimi / Moonshot
- **Kimi-K3**：nightly multi-node accuracy/perf、nightly HiCache
- **MoonshotAI Moonlight-16B-A3B**：nightly-acc-2、extra-c-acc-2

> 以上模型在 nightly 和 nightly-pr 的覆盖不完全对称：
> - nightly 多机专属的 **DeepSeek-V4 Pro、GLM-5.3、GLM-5.3 Flash、Kimi-K3** 不在 PR 套件里；
> - PR 套件额外包含 **DeepSeek-V4.1 SWA 配置、Qwen3-8B FFN、GLM-5 Top64** 等。
> - `nightly-pr-test-npu` 覆盖的是 PR 套件全集；`pr-test-npu` 每次 PR 只跑与改动相关的子集。

## 3. PR / Nightly PR 的 diffusion（multimodal-gen）模型

只在 `pr-test-npu.yml` / `nightly-pr-test-npu.yml` 的 `multimodal-gen-test-*` 中运行，不属于 LLM Day0；如果 Day0 要包含 diffusion，再单独确认：

- Qwen-Image / Qwen-Image 2.1 / Qwen-Image Edit
- Wan2.1 T2V 1.3B、Wan2.2 T2V A14B
- FLUX.2 Klein 4B、FLUX.2 Dev
- Z-Image、GLM Image、ERNIE Image、JoyAI Image Edit
- MiniMax H3、LTX-2、MOVA 360

## 4. 和 Day-0 recipe（required cells 来源）的对照

当前 cookbook 中有 **14 个带 A3/A5 NPU cells 的 recipe**（40 个 NPU cells，36 verified / 4 unverified）：

- **DeepSeek**：DeepSeek-V4、DeepSeek-V4.1
- **GLM**：GLM-5.1、GLM-5.2、GLM-5.3、GLM-5.3-Flash
- **Kimi**：Kimi-K3、Kimi-K3.1-Pro
- **Qwen**：Qwen3 on Ascend、Qwen3.8、Qwen4-35B-A3B
- **MiniMax**：MiniMax-M3
- **Tencent**：Hy3、Hy3 preview

### 需要业务确认的错位

1. **有 recipe、但当前 3 条流水线没有专属测试的模型**：`Qwen3.8`、`Qwen4-35B-A3B`、`MiniMax-M3`、`Hy3`、`Hy3 preview`、`Kimi-K3.1-Pro`、`GLM-5.1`（以及 `Qwen3 on Ascend` 是否对应流水线里的 Qwen3-8B/3.5/3.6，需要映射）。
2. **有专属 CI、但没有同名 recipe 的模型/变体**：`Qwen3.6-27B`、`Qwen3.6-35B-A3B`、`Qwen3.5-397B`、`Moonshot Moonlight-16B-A3B`；`DeepSeek-V4 Flash/Pro`、`DeepSeek-V4.1 Flash`、`GLM-5 Top64` 属于 recipe 的变体，需确认归到哪个模型/recipe。
3. 这直接影响 **P-01 模型名单** 和 **P-09 required recipe cells**：
   - 选有 CI 无 recipe 的模型，required cells 会缺；
   - 选有 recipe 无 CI 的模型，CI pass rate 会没有专属 job；
   - 选变体模型，需要明确“一个模型对多个 recipe/多组 cells”的映射。

## 5. 建议

- 如果 Day0 先做 **有 CI 专属测试的 LLM 模型**：候选为  
  `DeepSeek-V4 Flash / V4 Pro / V4.1 Flash`、`GLM-5.3 / GLM-5.3 Flash / GLM-5 Top64 / GLM-5.2`、`Kimi-K3`、`Qwen3.6-27B / Qwen3.6-35B-A3B / Qwen3.5-397B / Qwen3-8B`、`Moonshot Moonlight-16B-A3B`。
- 如果 Day0 必须与 **cookbook recipe** 对齐：候选是上表 14 个 recipe 的模型；但其中多个当前在 3 条流水线没有专属 CI，需要补充 CI 或明确“无 CI = pending/no_result”。
- 最终 P-01/P-09 需要业务给出：纳入哪些模型、模型与 recipe 的映射、变体/多 recipe 的 required cell 选择。

> 数据来源：`nightly-test-npu.yml`、`nightly-pr-test-npu.yml`、`pr-test-npu.yml` 的 job/matrix 定义；`test/registered/npu/**` 的 `register_npu_ci` suite 注册；`test/registered/npu/accuracy|performance/**` 与多机 matrix test_case；`python/sglang/multimodal_gen/test/server/ascend/testcase_configs_npu.py`；`docs/src/snippets/configs/**` 的 NPU recipe cells。

## 6. 2026-12-25 用户决定（临时口径，P-10）

用户决定：**先按“有专属 CI 的模型”展示 Day-0**，同时写入 `待业务确认` P-10；这只是临时口径，最终仍以 P-01 模型名单 + P-09 required cells 为准。

已落地（`2583f91`）的 13 个临时模型：DeepSeek-V4 Flash、DeepSeek-V4 Pro、DeepSeek-V4.1 Flash；GLM-5.3、GLM-5.3 Flash、GLM-5 Top64 pruned、GLM-5.2；Kimi-K3；Qwen3.6-27B、Qwen3.6-35B-A3B、Qwen3.5-397B、Qwen3-8B；MoonshotAI Moonlight-16B-A3B。

真实 Day-0 快照（2026-12-25T12:46Z，sglang `bc1feb5`）：13 models，11 passing / 2 failing，CI 33/36 = 91.7%；7/13 有精确 recipe，6/13 recipe missing；`required_cells` 仍 null（P-09 pending）；pending 仍为 P-01/P-09/P-03。

## 7. 2026-12-26 Day-0 NPU PR 归属落地（用户确认推荐规则）

实现提交 `f0bf340`；规则见 `docs/design/05-decisions.md` §9。

- 身份：`label:npu` only；标题别名归属；base-only 计入该 base 全部变体；多模型命中；不用 `deepseek` label；不做 day0；`revert*` 仅 badge；1 年 merged+open；无 all-PR 分母。
- 真实快照（`npu-prs` 2026-12-25T02:51:28Z；1,547 merged + 619 open）：13 模型 merged/open/naming 数：
  - DeepSeek-V4 Flash 66/23/89、V4 Pro 54/19/73、V4.1 Flash 30/40/70
  - GLM-5.3 12/1/13、GLM-5.3 Flash 10/6/16、GLM-5 Top64 0/0/0、GLM-5.2 14/6/20
  - Kimi-K3 39/16/55
  - Qwen3.6-27B 11/2/13、Qwen3.6-35B-A3B 7/2/9、Qwen3.5-397B 14/2/16、Qwen3-8B 2/0/2
  - Moonlight-16B-A3B 3/0/3
- 81 个 PR 命中多个模型；GLM-5 Top64 无标题命中（honest 0）；Qwen-Image/Wan/GLM-5.4 等不误归属。

## 8. 2026-12-26 Cookbook 链接与 NPU tests 落地（`6b22e28`）

- Cookbook：docs.sglang.io 页面（DeepSeek-V4/V4_1、GLM-5.3/5.3-Flash/5/5.2、Kimi-K3、Qwen3.6/Qwen3.5/Qwen3）；Moonlight 无页面；GitHub recipe 单独为 Recipe source。
- NPU tests：47 unique files / 49 model-file attributions，43 scheduled / 6 not；模型计数：Flash 7/6、Pro 4/3、V4.1 1/1、GLM-5.3 5/4、Flash 3/3、Top64 1/1、5.2 1/1、Kimi 4/4、Qwen3.6-27B 9/9、35B 7/7、Qwen3.5 2/2、Qwen3-8B 4/1、Moonlight 1/1（total/scheduled）。
- 定义/排除见 `05-decisions.md` §10；完整报告 `.superpowers/sdd/2026-12-25-amd-parity/day0-cookbook-tests-report.md`。

## 9. 2026-12-26 P-11 实现（`cca5bda` + `cb06699`，本地未 push）

- Nightly：per-line `multi_node_hardware: a3`；199 runs jobs + 36 matrix rows 归 A3；extra-a unknown；不全局默认。
- Day0 CI：22 dedicated / 14 shared；20/22=90.9%；8 passing / 2 failing（Flash、GLM-5.3）/ 3 shared_only（GLM-5.2、Qwen3.6-35B、Qwen3-8B）。
- 矩阵：A2/A3/A5 hardware cells；required 13（covered 8 / missing 5 / shared_only 2 / passing 4 / failing 2 / not_required 26）；DeepSeek-V4 Flash/Pro variant filter（Pro A5 filtered_out）；A2 empty；6 models No recipe；4 unverified cells not in current 13。
- 详细结果/语义见 `05-decisions.md` §12/§12.1；报告 `.superpowers/sdd/2026-12-25-amd-parity/day0-p11-report.md`。
