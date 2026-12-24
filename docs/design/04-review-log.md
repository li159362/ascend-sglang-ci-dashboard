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
