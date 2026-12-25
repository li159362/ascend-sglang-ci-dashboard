# GitHub 部署与 20 分钟刷新方案（提案）

> 状态：**部分执行（2026-12-25）**。用户已确认：仓库可以公开；希望数据每 20 分钟更新；方案按本文执行。
>
> 已执行：公开仓 `li159362/ascend-sglang-ci-dashboard` 已创建并推送 `main`；Pages 已启用（workflow build type，`https://li159362.github.io/ascend-sglang-ci-dashboard/`）；`.github/workflows/collect-deploy.yml` 和 `deploy/cloudflare-worker/` 已提交；`scripts/build_site.py --base-path` 已加并通过测试。
> 已执行完成（2026-12-25）：`SGLANG_READ_TOKEN` 已设置；首次 seed `51720110450` 成功（约 28 分钟）；Cloudflare Worker `ascend-dashboard-cron` 已部署，Cron `*/20 * * * *`；warm runs 06:40/07:00/07:20 UTC 连续成功，运行约 **3m11s–3m13s**；Pages 每 20 分钟自动更新。Worker health: `https://ascend-dashboard-cron.bo1823696.workers.dev/`。

## 1. 结论：单公开仓 + GitHub Actions + GitHub Pages + 外部 20 分钟触发器

AMD 的做法是 **私有源仓（采集+构建）→ 公开 relay → 公开镜像仓 → Pages**；它拆仓是因为源数据和内部文档不能公开。现在本仓库可以公开，因此可以把 AMD 的多层镜像简化成一层：

```text
Cloudflare Worker Cron（每 20 分钟，主触发器）
        │  workflow_dispatch
        ▼
GitHub Actions（公开仓库 li159362/ascend-sglang-ci-dashboard）
  ├─ 恢复 data/cache（Actions cache）
  ├─ 更新 data/cache/sglang（sglang clone）
  ├─ collect npu-prs（增量，warm ~65s）
  ├─ collect coverage（warm ~68s）
  ├─ collect nightly-ci（bounded 日志 + 日志缓存）
  ├─ collect day0
  ├─ python scripts/build_site.py（base_path=/<repo>）
  ├─ upload-pages-artifact + deploy-pages
  └─ 保存 data/cache
        │
        ▼
GitHub Pages: https://li159362.github.io/<repo>/
```

同时 workflow 保留 `schedule: '*/20 * * * *'` 作为兜底，但**不把它当保证**：AMD 自己的注释已经证明 GitHub cron 会被限流（`*/15` 实际约一天 5 次）。要保证 20 分钟节奏，必须由不受 GitHub cron 限流的外部触发器调用 `workflow_dispatch`（AMD 的源仓也是这么做的）。

## 2. 为什么需要外部触发器

- GitHub 的 `schedule` 是 best-effort：高峰期延迟、跳过很常见；AMD 的镜像注释明确写了 `*/15` 实际约 5 次/天。
- `workflow_dispatch` 不经过 schedule 限流，触发后很快入队。
- **推荐**：Cloudflare Worker Cron Trigger（免费，无需服务器），每 20 分钟调用 GitHub API dispatch。
- 备选：已有常开机器/VM 的 cron，或 cron-job.org 等外部定时服务；原则相同——外部发 `workflow_dispatch`。
- 绝对保证的边界：Cloudflare/GitHub 故障、Actions 排队超过 20 分钟、运行本身超过 20 分钟时无法保证；所以要求 warm run 明显短于 20 分钟（见 §4）。

## 3. 仓库与部署设计

- 仓库：`li159362/ascend-sglang-ci-dashboard`（public）；`main` 为默认分支；把 `feat/nightly-ci` 合并进 `main` 后推送。
- 单仓包含：全部源码、采集器、测试、技术文档；**internal 业务/调研资料（`昇腾SGLang-CI看板*`、`AMD-Day0-*`）只保留本地、已 gitignore 并从历史清除**，不进公开仓。若以后要收回更多内部资料，再拆私有源仓 + 公开站点仓（AMD 模式）。
- 构建产物不提交：`site/` 仍 gitignore；Actions 每次构建后用 Pages artifact 部署，不把 12MB+ 的 `api/` 写进 git 历史。
- `base_path`：项目 Pages 地址是 `https://li159362.github.io/<repo>/`，需把 `config/app.yml` 的 `base_path` 改为 `/<repo>`，并同步测试/导航/API 路径；如果绑自定义域名或用户站根路径，则保持空。
- Pages：Settings → Pages → Source = GitHub Actions；workflow 权限 `contents: read`、`pages: write`、`id-token: write`；environment `github-pages`。
- 公开仓库只有代码/技术文档/构建产物；业务确认表与调研报告本地保留、不提交；token/secret 永远不进仓库。

## 4. 20 分钟刷新下的运行时预算

当前实测（2026-12-25，真实数据）：

| 任务 | 首次/冷启动 | 之后增量 |
|---|---|---|
| NPU PRs | 全量回填约 37 min（415 Search 请求，仅一次） | **warm 14 请求 / 64.5 s**（merged 30 天 recheck 4 页 + open 7 页 + upstream 3 页） |
| Coverage | 冷跑约 268 s（90 天历史 + 首次 blob 拉取） | warm 约 68 s |
| Nightly CI | 首次日志回填较慢；当前建议 `--days 14 --max-log-jobs 6` | run/job 元数据 + 新日志；日志缓存命中后明显更快 |
| Day-0 | 秒级（recipe parser，pending 空态） | 秒级 |
| 构建 + Pages 部署 | 秒级 | 秒级 |

- **warm 总预算估算**：NPU 65s + Coverage 68s + Nightly/其他约 1–3min + 构建部署 ≈ **3–5 分钟**，足够放进 20 分钟节奏。
- **首次冷启动**：NPU 37min + Coverage 4.5min + sglang clone / Nightly 日志，建议先**手动 `workflow_dispatch` 跑一次**（job timeout 设 90–120 分钟）把 Actions cache 预热；之后启用 20 分钟外部触发。
- Nightly 全量 14 天日志回填不放进 20 分钟高频任务；高频任务保持 `--max-log-jobs 6`（有界、显式 degraded），全量回填另设手动/低频 workflow。若要更高完整性，可后续单独加 `nightly-backfill` workflow。

## 5. workflow 设计

`.github/workflows/collect-deploy.yml`：

```yaml
name: Collect and deploy dashboard
on:
  workflow_dispatch:
  schedule:
    - cron: '*/20 * * * *'   # 兜底；真正及时性靠外部 workflow_dispatch
permissions:
  contents: read
  pages: write
  id-token: write
concurrency:
  group: collect-deploy
  cancel-in-progress: false
jobs:
  collect-deploy:
    runs-on: ubuntu-latest
    timeout-minutes: 120
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.12' }
      - run: python -m pip install -e ".[dev]"
      - uses: actions/cache@v4
        with:
          path: |
            data/cache/sglang
            data/cache/coverage
            data/cache/npu-prs
            data/cache/nightly-ci
          key: npu-data-${{ github.run_id }}
          restore-keys: |
            npu-data-
      - name: Prepare sglang clone
        run: |
          if [ ! -d data/cache/sglang/.git ]; then
            git clone --filter=blob:none --sparse --shallow-since=2026-09-01 \
              https://github.com/sgl-project/sglang.git data/cache/sglang
          else
            git -C data/cache/sglang fetch origin main
            git -C data/cache/sglang reset --hard FETCH_HEAD
          fi
          git -C data/cache/sglang sparse-checkout set \
            test/registered python/sglang/test/ci scripts/ci \
            python/sglang/multimodal_gen/test docs/src/snippets/configs .github/workflows
      - name: Collect all pages
        env:
          GITHUB_TOKEN: ${{ secrets.SGLANG_READ_TOKEN }}
        run: |
          python -m collector.cli collect npu-prs --site site --data data
          python -m collector.cli collect coverage --site site --data data
          python -m collector.cli collect nightly-ci --site site --data data --days 14 --max-log-jobs 6
          python -m collector.cli collect day0 --site site --data data
      - run: python scripts/build_site.py
      - uses: actions/configure-pages@v5
      - uses: actions/upload-pages-artifact@v4
        with: { path: site }
      - id: deployment
        uses: actions/deploy-pages@v4
```

说明：

- `actions/cache` 用 `key: npu-data-${{ github.run_id }}` + `restore-keys: npu-data-`，每次运行保存新 cache，避免固定 key 不更新；旧 cache 由 GitHub 按 10GB 上限/7 天未用策略淘汰。当前 NPU merged cache 约 13.9MB、upstream 日缓存小、sglang/coverage/nightly 缓存后续实测确认总量；若超 10GB，把 sglang clone 单独缓存或改为按需重建。
- 每个 collector 建议分别 `continue-on-error: true`（或用一个收集脚本汇总失败），保证某一页采集失败时其余页仍构建/部署，页面显示旧数据/空态；工作流最终可标失败便于告警。绝对不要让失败产生半截/假数据。
- 首次全量 NPU（37min）只在 cache 为空时发生；之后 warm run 不再跑 366 天 upstream 查询，也不再重拉整年 merged。
- `nightly-ci` 的日志回填较重；20 分钟任务用 `--max-log-jobs 6`；全量回填另设手动 workflow（可选）。
- 部署前若改了 `base_path`，需要同步更新 `tests/unit/test_build_site.py` 等测试；构建产物每个页面/API 都带 `base_path` 前缀。

## 6. 外部 20 分钟触发器（推荐 Cloudflare Worker）

Cloudflare Worker + Cron Trigger（免费套餐够用）：

```js
// worker.js — Cron: */20 * * * *
export default {
  async scheduled(event, env, ctx) {
    const url = `https://api.github.com/repos/${env.OWNER}/${env.REPO}/actions/workflows/collect-deploy.yml/dispatches`;
    const r = await fetch(url, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`,
        Accept: "application/vnd.github+json",
        "User-Agent": "ascend-dashboard-cron",
      },
      body: JSON.stringify({ ref: "main" }),
    });
    if (r.status !== 204) {
      console.error("dispatch failed", r.status, await r.text());
    }
  },
};
```

`wrangler.toml`：

```toml
name = "ascend-dashboard-cron"
main = "worker.js"
compatibility_date = "2026-12-01"
[triggers]
crons = ["*/20 * * * *"]
```

- Cloudflare 环境变量：`OWNER=li159362`、`REPO=ascend-sglang-ci-dashboard`、`GH_DISPATCH_TOKEN=<fine-grained PAT>`。
- `GH_DISPATCH_TOKEN`：**fine-grained PAT，只对本仓库授予 Actions: write**（不需要 Contents write；参照 AMD 的权限最小化原则）。存 Cloudflare Secret，不进仓库。
- 外部触发器的失败不影响页面；Actions 里的 `schedule` 兜底；页面显示最后成功采集时间。
- 如果不想用 Cloudflare：用已有常开服务器/VM 的 cron 执行同一条 `curl`，或 cron-job.org；关键是把 `workflow_dispatch` 放在 GitHub 之外定时。

## 7. Secret 清单

| Secret | 位置 | 权限 | 用途 |
|---|---|---|---|
| `SGLANG_READ_TOKEN` | GitHub repo Actions secrets | 只读 `sgl-project/sglang`（classic `public_repo` 或 fine-grained read：Actions/Contents/Pull requests） | Nightly metrics/logs、NPU PRs Search、Nightly CI |
| `GH_DISPATCH_TOKEN` | Cloudflare Worker secret | 本仓库 fine-grained **Actions: write** | 20 分钟触发 `workflow_dispatch` |
| `GITHUB_TOKEN` | Actions 自动注入 | 由 workflow permissions 控制 | Pages 部署；不需要用来跨仓访问 |

- token 只放 secret；采集器不打印 token；仓库里不提交 `.env`/token。
- 公开仓库的 Actions logs 会公开显示，注意 collector 只打印 counts/warnings，不打印 token。

## 8. 保证与验收

- **触发**：Cloudflare Cron 每 20 分钟调用 `workflow_dispatch`；workflow 内 `schedule` 作为兜底。
- **执行**：warm run 目标 ≤ 5–8 分钟，job `timeout-minutes` 建议 15–20（首次 seed 用单独手动 run，允许更长）。`concurrency.start` 不取消正在进行的页面部署。
- **可见性**：Pages 部署成功即更新；注意 Pages CDN 生效可能延迟数秒到数分钟（AMD 也遇到，靠 manifest/poll 处理）。页面 `Last Updated` 显示 `generated_at`；建议在页面显示“若超过 30 分钟未更新，请检查 Actions”——目前已有静态快照提示，可加一个 freshness banner。
- **验收**：连续观察至少 3 个 20 分钟周期：Cloudflare 调用成功、Actions 正常运行、Pages 的 `api/build-info`/`Last Updated` 更新；再检查四页数据与之前一致（除时间/新数据）。
- **不能保证的情况**：Cloudflare/GitHub 故障、Actions 排队、冷启动/首次全量、sglang 上游大变更导致覆盖采集变慢；这些应显式告警，不伪装成新鲜数据。

## 9. 后续实施清单（待用户确认后执行）

1. 确认公开仓库名/owner、是否用自定义域名；合并 `feat/nightly-ci` → `main`，推送公开仓库。
2. 改 `config/app.yml` 的 `base_path`（项目 Pages 用 `/<repo>`）并更新测试/构建。
3. 添加 `.github/workflows/collect-deploy.yml`；启用 Pages（Source = GitHub Actions）；自定义域名可选。
4. 创建两个 PAT：`SGLANG_READ_TOKEN`（repo secret）、`GH_DISPATCH_TOKEN`（Cloudflare secret）；不要发到聊天/仓库。
5. 首次手动 `workflow_dispatch` 跑全量（NPU 冷 37min），预热 caches；验证四页/JSON。
6. 部署 Cloudflare Worker Cron（`*/20 * * * *`）；连续观察 3 个周期；必要时加告警/freshness banner。
7. 更新 README/HANDOFF 部署与运行手册；记录首次全量时间、warm 时间、cache 大小和失败策略。
