# Cloudflare Worker: 20-minute dashboard + hourly bot trigger

GitHub's own `schedule` trigger is best-effort (AMD's public mirror saw a
`*/15` cron actually fire about five times a day). To refresh the dashboard
every 20 minutes, deploy this Worker and let its **Cron Trigger** call the
workflow's `workflow_dispatch` endpoint. The workflow keeps its own
`schedule` as a fallback.

## Cost

Cloudflare Workers **free plan** is sufficient: one invocation every 20
minutes is 72/day (well below the free 100,000 requests/day allowance). The
Worker only makes one outbound `fetch`; there is no server to pay for. No
credit card is required for the free plan.

## GitHub token for the Worker

Create a **fine-grained PAT** (not a classic `repo` PAT):

1. GitHub → Settings → Developer settings → Personal access tokens →
   Fine-grained tokens → Generate new token.
2. Resource owner: `li159362`.
3. Repository access: **Only select repositories** → `ascend-sglang-ci-dashboard`.
4. Permissions: **Actions: Read and write** only. Leave Contents at No access;
   Metadata: Read-only is added automatically. (Actions: write can start a run
   but cannot change repository content.)
5. Generate and copy the token. It is used only as the Cloudflare Worker secret
   `GH_DISPATCH_TOKEN`; do not put it in the repository or GitHub Actions.

## Deploy (free Cloudflare account)

```bash
# from the repo root; Node 20+ / npx available
cd deploy/cloudflare-worker
npx wrangler login                     # opens the browser; creates a free account if needed
npx wrangler secret put GH_DISPATCH_TOKEN   # paste the fine-grained PAT
npx wrangler deploy
```

After deploy, verify:

- Cloudflare dashboard → Workers & Pages → `ascend-dashboard-cron` → Triggers:
  Cron `*/20 * * * *` is listed.
- `wrangler tail ascend-dashboard-cron` shows one `dispatched ...` log per
  20-minute tick.
- GitHub repo → Actions: a `Collect and deploy dashboard` run is queued within
  a minute of each tick.
- Pages: `https://li159362.github.io/ascend-sglang-ci-dashboard/` shows a new
  `Last Updated` time after the run completes.

The Worker's `OWNER` / `REPO` vars are in `wrangler.toml`; change them if the
repository is renamed or moved.

## Alternative triggers

Any always-on cron can call the same endpoint every 20 minutes:

```bash
curl -fsS -X POST \
  -H "Authorization: Bearer $GH_DISPATCH_TOKEN" \
  -H "Accept: application/vnd.github+json" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  https://api.github.com/repos/li159362/ascend-sglang-ci-dashboard/actions/workflows/collect-deploy.yml/dispatches \
  -d '{"ref":"main"}'
```

Expect `204 No Content`. Do not put the token in a cron URL or logs.
