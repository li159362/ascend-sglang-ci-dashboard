// Cloudflare Worker: dispatch the dashboard collector every 20 minutes.
//
// The GitHub Actions workflow also has a `schedule: */20 * * * *` fallback,
// but GitHub's schedule trigger is best-effort and can be delayed or skipped.
// This Worker's Cron Trigger calls workflow_dispatch, which is not subject to
// that scheduler throttling (the same pattern AMD uses for its mirror).
//
// Required Worker secrets/vars:
//   OWNER, REPO             plain vars (wrangler.toml [vars])
//   GH_DISPATCH_TOKEN       secret: fine-grained PAT with Actions: write on
//                           OWNER/REPO and BOT_OWNER/BOT_REPO (no Contents write).
//
// Cron: "*/20 * * * *" — see wrangler.toml.

const workflowFile = "collect-deploy.yml";
const botWorkflowFile = "npu-ci-ai-automation.yml";

async function dispatchWorkflow(env, owner, repo, workflow) {
  if (!env.GH_DISPATCH_TOKEN) {
    throw new Error("GH_DISPATCH_TOKEN secret is not configured");
  }
  if (!owner || !repo || !workflow) {
    throw new Error("dispatch target is not configured");
  }
  const url = `https://api.github.com/repos/${owner}/${repo}/actions/workflows/${workflow}/dispatches`;
  const response = await fetch(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "ascend-dashboard-cron",
    },
    body: JSON.stringify({ ref: "main" }),
  });
  // GitHub returns 204 No Content for an accepted workflow_dispatch.
  if (response.status !== 204) {
    const body = await response.text();
    throw new Error(`GitHub dispatch failed: HTTP ${response.status} ${body.slice(0, 300)}`);
  }
  console.log(`dispatched ${owner}/${repo} ${workflow} at ${new Date().toISOString()}`);
}

async function dispatch(env) {
  return dispatchWorkflow(env, env.OWNER, env.REPO, workflowFile);
}

// At the top of each hour (UTC; same minute in Beijing), also dispatch the bot
// fast workflow. The bot fast run is idempotent and change-triggered, so it is
// safe if a GitHub-native schedule also fires; it never calls deep itself.
async function dispatchBot(env) {
  const owner = env.BOT_OWNER || "li159362";
  const repo = env.BOT_REPO || "ascend-sglang-ci-bot";
  const workflow = env.BOT_WORKFLOW || botWorkflowFile;
  return dispatchWorkflow(env, owner, repo, workflow);
}

export default {
  async scheduled(event, env, ctx) {
    const jobs = [dispatch(env)];
    const minute = new Date(event.scheduledTime).getUTCMinutes();
    if (minute === 0) jobs.push(dispatchBot(env));
    ctx.waitUntil(
      Promise.allSettled(jobs).then((results) => {
        for (const result of results) {
          if (result.status === "rejected") {
            // Log errors (e.g. token lacks bot repo Actions write) without
            // breaking the dashboard dispatch or the Worker.
            console.error(String(result.reason && result.reason.stack ? result.reason.stack : result.reason));
          }
        }
      })
    );
  },

  async fetch(request, env) {
    // Health endpoint for the dashboard owner; does not trigger a collection.
    return new Response(
      JSON.stringify({
        service: "ascend-dashboard-cron",
        schedule: "*/20 * * * *",
        workflow: `${env.OWNER || "?"}/${env.REPO || "?"} ${workflowFile}`,
        bot_workflow: `${env.BOT_OWNER || "li159362"}/${env.BOT_REPO || "ascend-sglang-ci-bot"} ${env.BOT_WORKFLOW || botWorkflowFile}`,
        mode: "scheduled dispatch only (dashboard every 20m; bot fast hourly at :00)",
      }),
      { headers: { "content-type": "application/json; charset=utf-8" } }
    );
  },
};
