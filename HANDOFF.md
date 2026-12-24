# Ascend SGLang CI Dashboard · Handoff

> 最后更新：2026-12-23  
> 目的：切换 DSH 工作区后，新 session 不依赖旧聊天历史，也能按当前状态继续。

## 1. 先做什么

新 session 开始后，先读本文件：

```text
/home/lxb/project/ascend-sglang-ci-dashboard/HANDOFF.md
```

然后读 `NEXT_SESSION_PROMPT.md` 的启动提示。

当前阶段：**AMD 看板调研已完成，准备开始实现昇腾版看板。**

## 2. 项目范围

- 参考对象：AMD SGLang CI 看板（`https://rocm.github.io/sglang-ci/`）
- 目标：做一个昇腾 NPU 对应的 CI 看板
- 范围：只看上游 `sgl-project/sglang` 的 NPU CI，并保留 NVIDIA 对比线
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

用户准备开始实现看板，当前阶段不是继续调研，而是把已有设计转成实现。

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
