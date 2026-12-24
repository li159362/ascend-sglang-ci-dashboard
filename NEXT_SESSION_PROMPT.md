# 新 Session 启动提示

把下面这段直接复制到新 workspace 的第一个消息中：

---

你正在接手一个已经在推进的项目，不要重新做 AMD 看板调研，也不要重复问已经确认过的问题。

项目路径：

```text
/home/lxb/project/ascend-sglang-ci-dashboard
```

开始前先读：

```text
HANDOFF.md
```

其中包含：

- 项目目标和范围
- 已经完成的产出
- 已确认的结构和判断口径
- Day0、Coverage、Benchmark 的关键结论
- 当前已知需要修正的地方
- 下一步实现建议

读完 `HANDOFF.md` 后再开始工作。先向我汇报你读到的当前状态，然后按“现在准备做什么”继续。

已知规则：

- 不做验证列、验证表
- 主表 12 列，4 档状态：能 / 部分能 / 不能 / 待确认
- 缺口拆成：缺什么 / 为什么缺 / 怎么处理 / 找谁
- NPU recipe 已有，不需要从零写
- NPU runner 已有权重缓存，Model Inventory 不是 Day0 卡点
- NPU 需要自己的 NPU-Excluded 规则
- NPU Gap 规则在 excluded 后是明确的：NPU 可比但无 enabled register_npu_ci
- CI Monitor / failure analysis 第一阶段可以不做
- Benchmark 当前只有 AMD/NVIDIA；NPU perf artifact 有但未接入
- Coverage 页面还有 headline registered/enabled 不一致、缺 detail by day、Test Tiers 重复等问题

不要急于改文件。先确认当前工作区文件和 `HANDOFF.md` 一致，再按我指定的第一个页面开始实现。
