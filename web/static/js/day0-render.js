/* Pure helpers for the Day-0 page: CI-image (recipe image) selector and
 * CI Monitor Cause/Fix attribution.
 *
 * No DOM or network access: every function returns strings or plain data so it
 * runs under Node tests and in day0.js. All upstream strings are escaped and
 * only http(s) URLs become links.
 *
 * Data sources (published in api/day0/status.json):
 *   - `ci.images` / `models[].recipe.image` — cookbook recipe images for A3/A5
 *     parsed by collector.day0.recipes. NPU CI jobs do not carry the Docker
 *     image they ran, so the AMD CI-image selector is filled with the recipe
 *     images and filters the model rows that declare the selected image. CI
 *     results, statuses and summary cards are NOT recomputed per image.
 *   - `models[].cause_fix` / `ci.jobs[].cause_fix` / top-level `cause_fix` —
 *     problems and cause/fix PRs from the CI Monitor AI reports, mapped to a
 *     model by exact GitHub job id, a model multi-node case in the job name, or
 *     an exact registered NPU test file path. A cause is the bot's hypothesis,
 *     not a verified bisect. No mapping => an explicit empty/pending state,
 *     never an invented PR.
 */

const DASH = "\u2014";
const DEFAULT_REPO = "sgl-project/sglang";
const CAUSE_KINDS = new Set(["cause", "exposed"]);
const FIX_KINDS = new Set(["fix", "fix_candidate"]);

export function escapeHtml(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (character) => {
    switch (character) {
      case "&":
        return "&amp;";
      case "<":
        return "&lt;";
      case ">":
        return "&gt;";
      case '"':
        return "&quot;";
      default:
        return "&#39;";
    }
  });
}

export function safeUrl(value) {
  const text = typeof value === "string" ? value.trim() : "";
  return /^https?:\/\//i.test(text) ? text : "";
}

function asObject(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : null;
}

function asArray(value) {
  return Array.isArray(value) ? value : [];
}

/* --- CI image selector (filled from parsed recipe images) ------------------ */

export function recipeImageKey(hardware, tag) {
  return `${String(hardware || "").toLowerCase()}:${String(tag || "")}`;
}

export function modelRecipeImageKeys(model) {
  const recipe = asObject(model && model.recipe) || {};
  const images = asObject(recipe.image) || {};
  const keys = [];
  for (const hw of ["a3", "a5"]) {
    const image = asObject(images[hw]) || {};
    if (typeof image.value === "string" && image.value.trim()) {
      keys.push(recipeImageKey(hw, image.value.trim()));
    }
  }
  return keys;
}

/* Ordered selector options from `doc.ci.images` (preferred) or, for older
 * payloads, derived from each model's recipe images. `pending` is true when no
 * recipe image exists anywhere; no fake "latest" image is ever invented. */
export function recipeImageOptions(doc) {
  const data = asObject(doc) || {};
  const ci = asObject(data.ci) || {};
  const listed = asArray(ci.images);
  const options = [];
  const seen = new Set();
  const add = (hardware, tag, label, models) => {
    const hw = String(hardware || "").toLowerCase();
    const cleanTag = String(tag || "").trim();
    if (!["a3", "a5"].includes(hw) || !cleanTag) return;
    const key = recipeImageKey(hw, cleanTag);
    if (seen.has(key)) return;
    seen.add(key);
    options.push({
      key,
      hardware: hw,
      tag: cleanTag,
      label: label || `${hw.toUpperCase()} \u00b7 ${cleanTag}`,
      models: asArray(models).filter((item) => typeof item === "string"),
    });
  };
  for (const item of listed) {
    const entry = asObject(item);
    if (!entry) continue;
    add(entry.hardware, entry.tag, entry.label, entry.models);
  }
  if (!options.length) {
    const byKey = new Map();
    for (const model of asArray(data.models)) {
      const m = asObject(model);
      if (!m) continue;
      const recipe = asObject(m.recipe) || {};
      const images = asObject(recipe.image) || {};
      for (const hw of ["a3", "a5"]) {
        const image = asObject(images[hw]) || {};
        const tag = typeof image.value === "string" ? image.value.trim() : "";
        if (!tag) continue;
        const key = recipeImageKey(hw, tag);
        if (!byKey.has(key)) {
          byKey.set(key, {
            key,
            hardware: hw,
            tag,
            label: `${hw.toUpperCase()} \u00b7 ${tag}`,
            models: [],
          });
        }
        if (m.key && !byKey.get(key).models.includes(m.key)) byKey.get(key).models.push(m.key);
      }
    }
    options.push(...byKey.values());
  }
  options.sort((a, b) => a.hardware.localeCompare(b.hardware) || a.tag.localeCompare(b.tag));
  return {
    images: options,
    pending: options.length === 0,
    note: typeof ci.note === "string" ? ci.note : "",
    selectorMode: typeof ci.selector_mode === "string" ? ci.selector_mode : "",
    source: typeof ci.source === "string" ? ci.source : "recipe",
  };
}

/* Filter model rows to those declaring the selected recipe image key. An
 * empty/unknown key selects all models (the caller resets stale choices). */
export function filterModelsByRecipeImage(models, key) {
  const list = asArray(models).filter((model) => model && typeof model === "object");
  if (!key) return list;
  return list.filter((model) => modelRecipeImageKeys(model).includes(key));
}

export function imageFilterNote(doc, key) {
  const data = asObject(doc) || {};
  const options = recipeImageOptions(data);
  const modelCount = asArray(data.models).length;
  if (!options.images.length) {
    return "Recipe image metadata unavailable; the recipe-image selector stays pending.";
  }
  if (!key) {
    return `${options.images.length} recipe image option${options.images.length === 1 ? "" : "s"} from cookbook metadata (${modelCount} models); CI image mapping unavailable, so the selector filters model rows only.`;
  }
  const chosen = options.images.find((item) => item.key === key);
  if (!chosen) {
    return "Recipe image selection is not in this snapshot; showing all models.";
  }
  const matched = filterModelsByRecipeImage(data.models, key).length;
  return `Filtering models declaring recipe image ${chosen.label} (${matched} of ${modelCount}); CI results, statuses and summary are not filtered because CI jobs carry no image metadata.`;
}

/* --- Cause / Fix PRs and problems ----------------------------------------- */

export function causeFixPrs(problems) {
  const cause = [];
  const fix = [];
  const seen = new Set();
  const add = (list, pr, defaultProblemId) => {
    if (!pr || typeof pr !== "object") return;
    const kind = String(pr.kind || "").toLowerCase();
    const target = FIX_KINDS.has(kind) ? fix : CAUSE_KINDS.has(kind) ? cause : null;
    if (!target) return;
    const entry = {
      problem_id: String(pr.problem_id || defaultProblemId || ""),
      kind,
      repo: String(pr.repo || DEFAULT_REPO),
      number: typeof pr.number === "number" ? pr.number : null,
      url: safeUrl(pr.url),
      title: String(pr.title || ""),
      author: String(pr.author || ""),
      state: String(pr.state || "").toLowerCase(),
      confidence: String(pr.confidence || ""),
    };
    const key = `${entry.kind}|${entry.repo}|${entry.number}|${entry.url}`;
    if (seen.has(key)) return;
    seen.add(key);
    target.push(entry);
  };
  for (const problem of asArray(problems)) {
    const p = asObject(problem);
    if (!p) continue;
    for (const pr of asArray(p.cause_prs)) add(cause, pr, p.id);
    for (const pr of asArray(p.fix_prs)) add(fix, pr, p.id);
  }
  return { cause, fix };
}

function repoNumber(pr) {
  const repo = String(pr.repo || DEFAULT_REPO);
  const number = pr.number != null ? `#${pr.number}` : "";
  if (!number) return "";
  return repo && repo !== DEFAULT_REPO ? `${repo.split("/").pop()}${number}` : number;
}

export function prBadgeHtml(pr) {
  const item = asObject(pr);
  if (!item) return "";
  const kind = String(item.kind || "").toLowerCase();
  const fix = FIX_KINDS.has(kind);
  const exposed = kind === "exposed";
  const label = fix ? (kind === "fix_candidate" ? "Fix?" : "Fix") : exposed ? "Exposed" : "Cause";
  const cls = fix ? (kind === "fix_candidate" ? "fix-candidate" : "fix") : "cause";
  const num = repoNumber(item);
  const text = [label, num].filter(Boolean).join(" ");
  const bits = [];
  if (fix) {
    bits.push(
      kind === "fix_candidate"
        ? "Candidate fix — the bot has not confirmed it covers this problem"
        : "In-flight fix"
    );
  } else {
    bits.push(
      exposed
        ? "CI first saw the failure when this PR landed — it added the test that reaches the broken code"
        : "Likely introduced by this PR (the bot's hypothesis, not a verified bisect)"
    );
  }
  if (item.title) bits.push(`"${item.title}"`);
  if (item.author) bits.push(`by @${item.author}`);
  if (item.state) bits.push(`state: ${item.state}`);
  if (item.problem_id) bits.push(`problem ${item.problem_id}`);
  if (item.confidence) bits.push(`${String(item.confidence).toUpperCase()} confidence`);
  const title = escapeHtml(bits.join(" \u00b7 "));
  const url = safeUrl(item.url);
  if (url) {
    return `<a class="badge pr-badge ${cls}" href="${escapeHtml(url)}" target="_blank" rel="noopener" title="${title}">${escapeHtml(text)}</a>`;
  }
  return `<span class="badge pr-badge ${cls}" title="${title}">${escapeHtml(text)}</span>`;
}

/* Closed fixes without merging are hidden (AMD's legend); causes stay. */
export function causeFixBadges(prs, kind) {
  const list = asArray(prs).filter((pr) => pr && typeof pr === "object");
  const filtered = list.filter((pr) => {
    const isFix = FIX_KINDS.has(String(pr.kind || "").toLowerCase());
    if (kind === "fix" && !isFix) return false;
    if (kind === "cause" && isFix) return false;
    if (isFix && String(pr.state || "").toLowerCase() === "closed") return false;
    return true;
  });
  return filtered.map(prBadgeHtml).join(" ");
}

export function problemBadgeHtml(problem) {
  const item = asObject(problem);
  if (!item || !item.id) return "";
  const bits = [];
  if (item.title) bits.push(item.title);
  if (item.status) bits.push(`status: ${item.status}`);
  if (item.confidence) bits.push(`${String(item.confidence).toUpperCase()} confidence`);
  if (asArray(item.report_dates).length) bits.push(`reports: ${item.report_dates.join(", ")}`);
  if (asArray(item.mapped_by).length) bits.push(`mapped by: ${item.mapped_by.join(", ")}`);
  if (asArray(item.job_ids).length) bits.push(`job ids: ${item.job_ids.join(", ")}`);
  if (asArray(item.test_files).length) bits.push(`test files: ${item.test_files.join(", ")}`);
  const title = escapeHtml(bits.join(" \u00b7 ") || "CI Monitor report problem");
  const url = safeUrl(item.report_url);
  const inner = escapeHtml(item.id);
  if (url) {
    return `<a class="badge bg-dark text-decoration-none" href="${escapeHtml(url)}" target="_blank" rel="noopener" title="${title}">${inner}</a>`;
  }
  return `<span class="badge bg-dark" title="${title}">${inner}</span>`;
}

function problemsForModel(model) {
  const m = asObject(model) || {};
  const jobs = asArray(asObject(m.ci) && m.ci.jobs);
  const failing = jobs.filter(
    (job) => job && job.scope === "model" && job.verdict === "failing"
  );
  const direct = [];
  const seen = new Set();
  for (const job of failing) {
    const entry = asObject(job.cause_fix) || {};
    for (const problem of asArray(entry.problems)) {
      const p = asObject(problem);
      if (p && p.id && !seen.has(p.id)) {
        seen.add(p.id);
        direct.push(p);
      }
    }
  }
  const block = asObject(m.cause_fix) || {};
  const modelProblems = asArray(block.problems).map(asObject).filter(Boolean);
  return {
    failing,
    block,
    direct,
    problems: direct.length ? direct : modelProblems,
    modelProblems,
  };
}

/* Row-level Cause/Fix badges under a failing model (AMD's placement). Pool
 * direct failing-job mappings first; fall back to model-level test-file
 * mappings. An unavailable report or unmapped failure renders an explicit
 * sentence, never an invented badge or a fake "0". */
export function modelCauseFixHtml(model) {
  const view = problemsForModel(model);
  if (!view.failing.length) return "";
  const block = view.block;
  if (block.pending === true || block.available !== true) {
    const note = block.note || "CI Monitor AI report source unavailable; Cause/Fix pending.";
    return `<div class="small text-muted mt-1" title="${escapeHtml(note)}">Cause/Fix pending &mdash; CI Monitor report unavailable</div>`;
  }
  const problems = view.problems;
  if (!problems.length) {
    const note =
      block.note ||
      "No CI Monitor report problem maps to this model's CI jobs or registered NPU tests.";
    return `<div class="small text-muted mt-1" title="${escapeHtml(note)}">Cause/Fix: no CI Monitor mapping</div>`;
  }
  const { cause, fix } = causeFixPrs(problems);
  const causeHtml = causeFixBadges(cause, "cause");
  const fixHtml = causeFixBadges(fix, "fix");
  if (!causeHtml && !fixHtml) {
    const ids = problems.map(problemBadgeHtml).filter(Boolean).join(" ");
    return `<div class="small text-muted mt-1 d-flex flex-wrap gap-1 align-items-center">${ids}<span title="The CI Monitor report names this failure but no cause or fix PR">No cause or fix PR named yet</span></div>`;
  }
  return `<div class="mt-1 d-flex flex-wrap gap-1 align-items-center">${[causeHtml, fixHtml].filter(Boolean).join(" ")}</div>`;
}

function reportLinkHtml(problems) {
  for (const problem of asArray(problems)) {
    const p = asObject(problem);
    const url = safeUrl(p && p.report_url);
    if (url) {
      const dates = asArray(p.report_dates);
      const label = dates.length ? dates[0] : "report";
      return `<a href="${escapeHtml(url)}" target="_blank" rel="noopener" class="small text-muted">${escapeHtml(label)}</a>`;
    }
  }
  return "";
}

/* Cause PR / In-flight fix cells for one job row in the details table.
 * Only dedicated failing jobs get cells (AMD); other rows return empty strings
 * so the caller can render empty <td>s. Exact job mappings are shown; when a
 * job has no direct report entry, the dash tooltip explains why (including
 * model-level test-file mappings, which are reported at the model row). */
export function jobCauseFixCells(job, model) {
  const j = asObject(job) || {};
  if (!(j.scope === "model" && j.verdict === "failing")) {
    return { cause: "", fix: "" };
  }
  const block = asObject(model && model.cause_fix) || {};
  const entry = asObject(j.cause_fix) || {};
  const problems = asArray(entry.problems).map(asObject).filter(Boolean);
  if (problems.length) {
    const { cause, fix } = causeFixPrs(problems);
    const causeBadges = causeFixBadges(cause, "cause");
    const fixBadges = causeFixBadges(fix, "fix");
    const ids = problems.map((problem) => problem.id).filter(Boolean).join(", ");
    const report = reportLinkHtml(problems);
    const note = `<div class="small text-muted mt-1">${problems.map(problemBadgeHtml).filter(Boolean).join(" ")}${
      report ? ` <span>in ${report}</span>` : ""
    }</div>`;
    const causeTitle = `Problem ${ids || "?"} in the CI Monitor report — no cause PR identified`;
    const fixTitle = `Problem ${ids || "?"} in the CI Monitor report — no fix PR identified`;
    return {
      cause: `${causeBadges || `<span class="text-muted" title="${escapeHtml(causeTitle)}">${DASH}</span>`}${note}`,
      fix: fixBadges || `<span class="text-muted" title="${escapeHtml(fixTitle)}">${DASH}</span>`,
    };
  }
  let title;
  if (block.pending === true || block.available !== true) {
    title = "No CI Monitor AI report is published yet; Cause/Fix stays pending.";
  } else {
    const testMapped = asArray(block.problems)
      .map(asObject)
      .filter((problem) => problem && asArray(problem.mapped_by).includes("test_file"));
    if (testMapped.length) {
      title = `No CI Monitor report entry for job ${j.job_id != null ? j.job_id : "?"}; model-level problem(s) ${testMapped
        .map((problem) => problem.id)
        .join(", ")} matched by registered test file (see the model row).`;
    } else {
      title = `No CI Monitor report entry for job ${j.job_id != null ? j.job_id : "?"}.`;
    }
  }
  const dash = `<span class="text-muted" title="${escapeHtml(title)}">${DASH}</span>`;
  return { cause: dash, fix: dash };
}

/* Footnote sentence describing the real Cause/Fix source and mapping rules. */
export function causeFixFootnote(doc) {
  const data = asObject(doc) || {};
  const cf = asObject(data.cause_fix) || {};
  const reports = asArray(cf.reports).map(asObject).filter(Boolean);
  if (cf.available === true) {
    const dates = reports.map((report) => report.date).filter(Boolean);
    const when = dates.length ? ` (${dates.join(", ")})` : "";
    const mapped = Number.isFinite(Number(cf.problems_mapped)) ? Number(cf.problems_mapped) : 0;
    const total = Number.isFinite(Number(cf.problems_total)) ? Number(cf.problems_total) : 0;
    const unmapped = Number.isFinite(Number(cf.problems_unmapped)) ? Number(cf.problems_unmapped) : 0;
    return (
      `Cause/Fix PRs and problems come from the published CI Monitor AI reports${when}. ` +
      `Mapping is exact only: GitHub job id, a model multi-node case in the report job name, ` +
      `or an exact registered NPU test file path (no free-text model-name/title matching); ` +
      `${mapped} of ${total} reported problem${total === 1 ? "" : "s"} mapped to models` +
      `${unmapped ? `, ${unmapped} unmapped (kept out of model rows)` : ""}. ` +
      "A cause PR is the CI monitor bot's hypothesis, not a verified bisect; closed fix PRs are hidden."
    );
  }
  return (
    "Cause/Fix: no CI Monitor AI report is published yet; the slot stays pending/empty and no PR or problem is invented."
  );
}

export { DASH };
