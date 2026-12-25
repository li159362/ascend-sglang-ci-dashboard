// Cloudflare Worker: dispatch the dashboard collector every 20 minutes.
//
// The GitHub Actions workflow also has a `schedule: */20 * * * *` fallback,
// but GitHub's schedule trigger is best-effort and can be delayed or skipped.
// This Worker's Cron Trigger calls workflow_dispatch, which is not subject to
// that scheduler throttling (the same pattern AMD uses for its mirror).
//
// Required Worker secrets/vars:
//   OWNER, REPO             plain vars (wrangler.toml [vars])
//   GH_DISPATCH_TOKEN       secret: fine-grained PAT with Actions: write only
//                           on OWNER/REPO (do not use a broad repo PAT).
//
// Cron: "*/20 * * * *" — see wrangler.toml.

const workflowFile = "collect-deploy.yml";

async function dispatch(env) {
  if (!env.GH_DISPATCH_TOKEN) {
    throw new Error("GH_DISPATCH_TOKEN secret is not configured");
  }
  const owner = env.OWNER;
  const repo = env.REPO;
  if (!owner || !repo) {
    throw new Error("OWNER and REPO vars are not configured");
  }
  const url = `https://api.github.com/repos/${owner}/${repo}/actions/workflows/${workflowFile}/dispatches`;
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
  console.log(`dispatched ${owner}/${repo} ${workflowFile} at ${new Date().toISOString()}`);
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(
      dispatch(env).catch((error) => {
        // Throwing/logging is enough for Cloudflare cron observability; the
        // GitHub Actions schedule remains as a fallback trigger.
        console.error(String(error && error.stack ? error.stack : error));
        throw error;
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
        mode: "scheduled dispatch only",
      }),
      { headers: { "content-type": "application/json; charset=utf-8" } }
    );
  },
};
