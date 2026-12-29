/* Pure rendering helpers for the Nightly CI AI-report modules.
 *
 * The dashboard consumes a static API published by the bot/exporter (root
 * owned) under ``/api/nightly-ci/ai-report/``:
 *   - ``index.json``  — published dates, latest date, bot issue metadata.
 *   - ``<date>.json`` — one CI Monitor daily report (schema ai-report-v1):
 *     status, tldr, summary, problems (tests/jobs/evidence), cause/fix ``prs``
 *     keyed by ``problem_id``, the PR-author board and issue comments.
 *
 * Like nightly-render.js this module has no DOM or network access: every
 * function returns a string or plain data so it can be unit-tested under Node
 * and used by nightly.js in the browser. Contract rules:
 *   - AMD's card layout/classes are kept (Cause & Fix PRs table, report
 *     clusters, two-column PR-author board, job-table Cause PR / In-flight fix
 *     cells); only the data is NPU's.
 *   - Every bot-written string is escaped first. Markdown is limited to
 *     inline code, http(s) links and bold (same fixed subset as AMD); only
 *     http(s) URLs ever become anchors.
 *   - Missing data renders an honest pending/empty state or an em dash — never
 *     an invented PR, count, date or issue.
 *   - ``prs: []`` / ``board.authors: []`` render the explicit empty state
 *     "No cause/fix PRs identified in this report.", not placeholders.
 *   - Closed fix PRs are hidden (matching AMD's legend: fixes closed without
 *     merging are hidden). A PR can be linked to a problem in another report;
 *     such orphans are still listed, marked "not in problems", never dropped.
 *   - The Cause & Fix PRs workflow filter (All workflows / Nightly Test /
 *     PR Test / Workflow unknown) reads each PR's ``workflow`` / ``workflows``
 *     fields (canonical api_name, e.g. nightly-test-npu.yml). A PR with no
 *     workflow (or an unrecognised one) stays visible under All workflows and
 *     the Workflow unknown filter, marked honestly as unknown; it is never
 *     assigned to a workflow the report did not name. The PR-kind filter
 *     (Cause / Exposed, Fix / Fix?, merged fixes) and the hardware selector
 *     are kept; rows with only unknown hardware stay visible.
 */

import {
  escapeHtml,
  formatHardware,
  formatTimestamp,
  runLocalDate,
  safeUrl,
  utcDateOf,
} from "./nightly-render.js";

const DASH = "\u2014";
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const CAUSE_KINDS = new Set(["cause", "exposed"]);
const FIX_KINDS = new Set(["fix", "fix_candidate"]);
const PR_KIND_LABELS = {
  cause: "Cause",
  exposed: "Exposed",
  fix: "Fix",
  fix_candidate: "Fix?",
};
const PR_STATE_TITLES = {
  draft: "Draft PR — not ready for review yet",
  open: "Open, waiting on review or CI",
  merged: "Merged — the next run on main should pick it up",
  closed: "Closed without merging",
};
const PR_GROUPS = [
  { key: "all", label: "All PRs", filter: "all PRs" },
  { key: "cause", label: "Cause / Exposed", filter: "cause / exposed" },
  { key: "fix", label: "Fix / Fix?", filter: "fix / fix?" },
  { key: "fixed", label: "Merged fixes", filter: "merged fixes" },
];
/* NPU workflows the CI Monitor report aggregates. A PR names one or more of
 * these in `workflow` / `workflows`; unknown values are never guessed. */
const WORKFLOW_LABELS = {
  "nightly-test-npu": "Nightly Test",
  "nightly-pr-test-npu": "PR Test",
};
const WORKFLOW_API_NAMES = {
  "nightly-test-npu": "nightly-test-npu.yml",
  "nightly-pr-test-npu": "nightly-pr-test-npu.yml",
};
const KNOWN_WORKFLOWS = new Set(Object.keys(WORKFLOW_LABELS));
const PR_WORKFLOW_FILTERS = [
  { key: "all", label: "All workflows", filter: "all workflows" },
  {
    key: "nightly-test-npu",
    label: "Nightly Test (nightly-test-npu)",
    filter: "Nightly Test (nightly-test-npu)",
  },
  {
    key: "nightly-pr-test-npu",
    label: "PR Test (nightly-pr-test-npu)",
    filter: "PR Test (nightly-pr-test-npu)",
  },
  { key: "unknown", label: "Workflow unknown", filter: "workflow unknown" },
];

/* --- primitives ------------------------------------------------------------- */

function isDate(value) {
  return typeof value === "string" && DATE_RE.test(value);
}

function asString(value) {
  return typeof value === "string" ? value : "";
}

function asObject(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : null;
}

function asArray(value) {
  return Array.isArray(value) ? value : [];
}

function asCount(value) {
  const number = Number(value);
  return Number.isFinite(number) && number >= 0 ? number : null;
}

function countWord(count, singular, plural) {
  const value = Number(count) || 0;
  return `${value} ${value === 1 ? singular : plural || `${singular}s`}`;
}

function authorLink(author) {
  const name = asString(author).trim();
  if (!name) return '<span class="text-muted">unknown</span>';
  // GitHub usernames (and bot names such as "dependabot[bot]") are only linked
  // when they are plain GitHub-shaped names; anything else stays escaped text.
  if (/^[A-Za-z0-9](?:[A-Za-z0-9_.-]{0,38})$/.test(name)) {
    return `<a href="https://github.com/${encodeURIComponent(name)}" target="_blank" rel="noopener">@${escapeHtml(name)}</a>`;
  }
  return `@${escapeHtml(name)}`;
}

/* --- safe markdown-ish text ------------------------------------------------- */

const TOKEN_RE = /\u0000(\d+)\u0000/g;

/**
 * Render the fixed markdown subset the bot writes: inline code, http(s) links
 * in ``[label](url)`` form, bare http(s) URLs and **bold**. Everything is
 * escaped before any markup is re-introduced; only http(s) URLs become
 * anchors, so ``javascript:``/HTML never reaches the DOM.
 */
export function renderMarkdown(value) {
  if (value === null || value === undefined) return "";
  let text = escapeHtml(String(value)).replace(/\u0000/g, "");
  const stash = [];
  const put = (html) => {
    stash.push(html);
    return `\u0000${stash.length - 1}\u0000`;
  };
  text = text.replace(/`([^`\n]+)`/g, (_, code) => put(`<code>${code}</code>`));
  text = text.replace(
    /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
    (_, label, url) =>
      put(`<a href="${url}" target="_blank" rel="noopener">${label}</a>`),
  );
  text = text.replace(/\bhttps?:\/\/[A-Za-z0-9\-._~:/?#\[\]@!$&()*+;=%]+/g, (url) => {
      let clean = url;
      let trailing = "";
      while (/(?:[),.;:!?]|&quot;|&#39;|&lt;|&gt;|&amp;)$/.test(clean)) {
        trailing = clean.slice(-1) + trailing;
        clean = clean.slice(0, -1);
      }
      if (!clean) return url;
      return (
        put(
          `<a href="${clean}" target="_blank" rel="noopener">${clean}</a>`,
        ) + trailing
      );
    });
  text = text.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  return text.replace(TOKEN_RE, (_, index) => stash[Number(index)] || "");
}

/** Render a multi-line comment body as paragraphs with inline markdown. */
export function renderMarkdownBlock(value) {
  if (value === null || value === undefined) return "";
  const text = String(value).replace(/\r\n?/g, "\n").trim();
  if (!text) return "";
  return text
    .split(/\n{2,}/)
    .map(
      (block) =>
        `<p class="mb-2">${block
          .split("\n")
          .map((line) => renderMarkdown(line))
          .join("<br>")}</p>`,
    )
    .join("");
}

/* --- contract normalization ------------------------------------------------- */

function normalizeIssue(raw) {
  const obj = asObject(raw);
  if (!obj) return null;
  const number = Number(obj.number);
  return {
    number: Number.isFinite(number) && number > 0 ? number : null,
    url: asString(obj.url).trim(),
    state: asString(obj.state !== undefined ? obj.state : obj.status).trim(),
    updated_at: asString(obj.updated_at).trim(),
  };
}

function normalizeTests(raw) {
  return asArray(raw)
    .map((item) => {
      const test = asObject(item);
      if (!test) return null;
      return {
        file: asString(test.file),
        function: asString(test.function),
        error: asString(test.error),
      };
    })
    .filter(Boolean);
}

function normalizeJobs(raw) {
  return asArray(raw)
    .map((item) => {
      const job = asObject(item);
      if (!job) return null;
      if (job.id === null || job.id === undefined || job.id === "") return null;
      return {
        id: job.id,
        name: asString(job.name),
        url: asString(job.url),
        hardware: asString(job.hardware),
      };
    })
    .filter(Boolean);
}

function normalizeProblem(raw) {
  const obj = asObject(raw);
  if (!obj) return null;
  const id = asString(obj.id).trim();
  if (!id) return null;
  return {
    id,
    title: asString(obj.title),
    kind: asString(obj.kind),
    status: asString(obj.status),
    confidence: asString(obj.confidence).trim(),
    hypothesis: asString(obj.hypothesis),
    disconfirming: asString(obj.disconfirming),
    triage: asString(obj.triage),
    fix_note: asString(obj.fix_note),
    tests: normalizeTests(obj.tests),
    jobs: normalizeJobs(obj.jobs),
    evidence: asArray(obj.evidence).map(asString).filter(Boolean),
  };
}

function cleanWorkflowName(value) {
  let name = asString(value).trim().toLowerCase();
  if (!name) return "";
  name = name.replace(/\\/g, "/");
  const parts = name.split("/");
  name = parts[parts.length - 1] || name;
  return name.replace(/\.ya?ml$/, "");
}

function workflowValues(value) {
  if (typeof value === "string") return [value];
  if (Array.isArray(value)) return value.flatMap((item) => workflowValues(item));
  const obj = asObject(value);
  if (!obj) return [];
  return [obj.api_name, obj.workflow, obj.name, obj.path, obj.file]
    .flatMap((item) => workflowValues(item))
    .filter(Boolean);
}

/**
 * Read a PR's `workflow` / `workflows` fields (string, array, or api-name
 * objects) and canonicalise them to nightly-test-npu / nightly-pr-test-npu.
 * Missing or unrecognised values stay unknown: a PR is never assigned to a
 * workflow the report did not name.
 */
function workflowInfoFromRaw(raw) {
  const obj = asObject(raw) || {};
  const rawNames = [];
  for (const field of ["workflow", "workflows"]) {
    for (const item of workflowValues(obj[field])) {
      const name = cleanWorkflowName(item);
      if (name && !rawNames.includes(name)) rawNames.push(name);
    }
  }
  const keys = [...new Set(rawNames.filter((name) => KNOWN_WORKFLOWS.has(name)))];
  return { workflows: keys, workflow_unknown: keys.length === 0, workflow_raw: rawNames };
}

/** Workflow view of a normalised (or raw) PR, used by filters and badges. */
function prWorkflowInfo(pr) {
  const obj = asObject(pr) || {};
  let keys = asArray(obj.workflows)
    .map((item) => cleanWorkflowName(item))
    .filter((name) => KNOWN_WORKFLOWS.has(name));
  let rawNames = asArray(obj.workflow_raw)
    .map((item) => cleanWorkflowName(item))
    .filter(Boolean);
  if (keys.length === 0 && rawNames.length === 0) {
    const derived = workflowInfoFromRaw(obj);
    keys = derived.workflows;
    rawNames = derived.workflow_raw;
  }
  keys = [...new Set(keys)];
  rawNames = [...new Set(rawNames)];
  return { keys, raw: rawNames, unknown: keys.length === 0 };
}

function normalizePr(raw) {
  const obj = asObject(raw);
  if (!obj) return null;
  const number = Number(obj.number);
  const wf = workflowInfoFromRaw(obj);
  return {
    problem_id: asString(obj.problem_id).trim(),
    kind: asString(obj.kind).trim().toLowerCase(),
    repo: asString(obj.repo).trim(),
    number: Number.isFinite(number) && number > 0 ? number : null,
    url: asString(obj.url).trim(),
    title: asString(obj.title),
    author: asString(obj.author).trim(),
    state: asString(obj.state).trim().toLowerCase(),
    workflow: wf.workflows[0] || "",
    workflows: wf.workflows,
    workflow_unknown: wf.workflow_unknown,
    workflow_raw: wf.workflow_raw,
  };
}

function normalizeRef(raw) {
  const obj = asObject(raw);
  if (!obj) return null;
  const number = Number(obj.number);
  return {
    number: Number.isFinite(number) && number > 0 ? number : null,
    title: asString(obj.title),
    url: asString(obj.url).trim(),
  };
}

function normalizeAuthor(raw) {
  const obj = asObject(raw);
  if (!obj) return null;
  return {
    author: asString(obj.author).trim(),
    causes: asArray(obj.causes).map(normalizeRef).filter(Boolean),
    fixes: asArray(obj.fixes).map(normalizeRef).filter(Boolean),
  };
}

function normalizeComment(raw) {
  const obj = asObject(raw);
  if (!obj) return null;
  return {
    author: asString(obj.author).trim(),
    url: asString(obj.url).trim(),
    body: asString(obj.body),
  };
}

/**
 * Normalize ``index.json``. ``published`` records whether the API answered
 * with ``available: true``; ``available`` is only true when at least one dated
 * report exists. Dates are newest first, derived from ``dates`` plus
 * ``issues[].date`` so either list can carry the date.
 */
export function normalizeReportIndex(raw) {
  const src = asObject(raw) || {};
  const issues = asArray(src.issues)
    .map((item) => {
      const issue = normalizeIssue(item);
      const date = asObject(item) && isDate(item.date) ? item.date : "";
      return issue && date ? { date, ...issue } : null;
    })
    .filter(Boolean);
  const dates = [
    ...new Set([
      ...asArray(src.dates).filter(isDate),
      ...issues.map((issue) => issue.date),
    ]),
  ].sort().reverse();
  const latest =
    isDate(src.latest) && dates.includes(src.latest)
      ? src.latest
      : dates[0] || "";
  return {
    published: src.available === true,
    available: src.available === true && dates.length > 0,
    generated_at: asString(src.generated_at),
    dates,
    latest,
    issues,
    source_issue_repo: asString(src.source_issue_repo),
  };
}

/** Normalize one per-date report document; returns null for a non-object. */
export function normalizeReport(raw, date = "") {
  const src = asObject(raw);
  if (!src) return null;
  if (src.available === false) return null;
  const reportDate = isDate(src.date) ? src.date : isDate(date) ? date : "";
  const summary = asObject(src.summary) || {};
  const board = asObject(src.board) || {};
  // The contract calls the count `failing`; the first real export (and the
  // bot's summary) calls it `failed_jobs`. Accept either, never invent one.
  const failingRaw =
    summary.failing !== undefined && summary.failing !== null
      ? summary.failing
      : summary.failed_jobs;
  return {
    schema_version: asString(src.schema_version),
    date: reportDate,
    generated_at: asString(src.generated_at),
    issue: normalizeIssue(src.issue),
    status: asString(src.status).trim(),
    tldr: asArray(src.tldr).map(asString).filter(Boolean),
    ask: asArray(src.ask).map(asString).filter(Boolean),
    summary: {
      problems: asCount(summary.problems),
      covered: asCount(summary.covered),
      test_problems: asCount(summary.test_problems),
      failing: asCount(failingRaw),
    },
    workflows: asArray(src.workflows)
      .map((w) => {
        const o = asObject(w);
        if (!o) return null;
        const runs = asArray(o.runs)
          .map((r) => {
            const ro = asObject(r);
            if (!ro) return null;
            return {
              id: asString(ro.id),
              conclusion: asString(ro.conclusion),
              created_at: asString(ro.created_at),
              html_url: asString(ro.html_url),
              failed_jobs: asCount(ro.failed_jobs),
            };
          })
          .filter(Boolean);
        return {
          api_name: asString(o.api_name) || asString(o.name),
          name: asString(o.name),
          kind: asString(o.kind),
          failed_jobs: asCount(o.failed_jobs),
          runs,
        };
      })
      .filter(Boolean),
    problems: asArray(src.problems).map(normalizeProblem).filter(Boolean),
    prs: asArray(src.prs).map(normalizePr).filter(Boolean),
    board: {
      window: asString(board.window),
      authors: asArray(board.authors).map(normalizeAuthor).filter(Boolean),
    },
    issue_comments: asArray(src.issue_comments)
      .map(normalizeComment)
      .filter((comment) => comment && (comment.author || comment.url || comment.body.trim())),
  };
}

/* --- dates and pickers ------------------------------------------------------ */

/** All valid report dates in an index (normalized or raw), newest first. */
export function reportDatesFromIndex(index) {
  const raw = asObject(index) || {};
  const issueDates = asArray(raw.issues)
    .map((item) => (asObject(item) && isDate(item.date) ? item.date : ""))
    .filter(Boolean);
  return [
    ...new Set([...asArray(raw.dates).filter(isDate), ...issueDates]),
  ].sort().reverse();
}

/**
 * Resolve the report date to show. A valid requested date wins (date
 * switching); otherwise the index's latest valid date; otherwise the newest
 * date. An unknown requested date never selects a report that does not exist.
 */
export function selectReportDate(dates, requested, latest) {
  const list = asArray(dates).filter(isDate);
  if (!list.length) return "";
  if (isDate(requested) && list.includes(requested)) return requested;
  if (isDate(latest) && list.includes(latest)) return latest;
  return [...list].sort().reverse()[0];
}

/**
 * `<option>` markup for the linked report / PR date selectors. Dates are
 * Beijing / Asia/Shanghai (UTC+8) and are labelled `Asia/Shanghai (UTC+8)`. A
 * valid selected date that is not in the published index (a run whose Beijing
 * day has no report yet) is kept as a selected pending option so the selector
 * never shows a different day's report.
 */
export function reportDateOptions(dates, selected) {
  const list = [...new Set(asArray(dates).filter(isDate))].sort().reverse();
  const chosen = isDate(selected) ? selected : selectReportDate(list, "", "");
  const optionDates =
    isDate(selected) && !list.includes(selected) ? [selected, ...list] : list;
  return optionDates
    .map(
      (date) =>
        `<option value="${escapeHtml(date)}"${date === chosen ? " selected" : ""}>${escapeHtml(date)} \u00b7 Asia/Shanghai (UTC+8)${list.includes(date) ? "" : " \u2014 no report"}</option>`,
    )
    .join("");
}

/** The UTC day after ``date`` (for a job that finished after midnight). */
export function nextDate(date) {
  if (!isDate(date)) return "";
  const parsed = new Date(`${date}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return "";
  parsed.setUTCDate(parsed.getUTCDate() + 1);
  return parsed.toISOString().slice(0, 10);
}

/**
 * Candidate report file names for a date, in fetch order: the real export's
 * ``ai-report-<date>.json`` first, then the contract/legacy ``<date>.json``.
 * The controller tries each and treats only all-404 as an unpublished date.
 */
export function aiReportFileNames(date) {
  if (!isDate(date)) return [];
  return [`ai-report-${date}.json`, `${date}.json`];
}

/**
 * Which report date follows a selected run: the run's Beijing/Asia/Shanghai
 * day from ``created_at`` (UTC+8), the same local day the run row uses.
 * ``published`` says whether that day is in the index; an unpublished run day
 * still becomes the selected date so the cards show an honest pending/empty
 * state instead of another day's report.
 */
export function followedReportForRun(run, dates) {
  const date = runLocalDate(run);
  if (!date) return { date: "", published: false };
  return { date, published: asArray(dates).filter(isDate).includes(date) };
}

/**
 * Where the selected run's "Daily report" link points. Reports/issues are dated
 * in Beijing/Asia/Shanghai time (UTC+8), so the run's local day from
 * ``created_at`` decides the target. With a bot issue URL the link opens the
 * issue; with a report but no issue URL it targets the on-page report card;
 * with neither it stays a pending placeholder.
 */
export function runReportTarget(run, options = {}) {
  const opts = asObject(options) || {};
  const runObj = asObject(run);
  const dates = new Set(asArray(opts.dates).filter(isDate));
  const issues = asArray(opts.issues)
    .map((item) => {
      const obj = asObject(item);
      if (!obj || !isDate(obj.date)) return null;
      const issue = normalizeIssue(obj);
      return issue ? { date: obj.date, ...issue } : null;
    })
    .filter(Boolean);
  const cached = asObject(opts.cachedReport);
  const date = runObj ? runLocalDate(runObj) : "";
  if (!date) {
    return {
      date: "",
      available: false,
      href: "",
      external: false,
      label: "Daily report (pending)",
      title: "Select a run to open its Beijing/Asia/Shanghai date's CI Monitor daily report",
      issueNumber: null,
      issueUrl: "",
    };
  }
  const available = dates.has(date) || Boolean(cached);
  if (!available) {
    return {
      date,
      available: false,
      href: "",
      external: false,
      label: "Daily report (pending)",
      title: `Pending — no CI Monitor daily report for ${date} \u00b7 Asia/Shanghai (UTC+8) yet`,
      issueNumber: null,
      issueUrl: "",
    };
  }
  const cachedIssue = cached ? normalizeIssue(cached.issue) : null;
  const indexIssue = issues.find((issue) => issue.date === date) || null;
  const issue = cachedIssue || indexIssue || null;
  const issueUrl = safeUrl(issue && issue.url);
  const issueNumber = issue ? issue.number : null;
  const status = cached ? asString(cached.status).trim() : "";
  const failing = cached ? asCount((cached.summary || {}).failing) : null;
  const bits = [`CI Monitor daily report for ${date} \u00b7 Asia/Shanghai (UTC+8)`];
  if (status) bits.push(status.toUpperCase());
  if (failing !== null && failing > 0) bits.push(`${failing} failing`);
  return {
    date,
    available: true,
    href: issueUrl || "#reportCard",
    external: Boolean(issueUrl),
    label: issueNumber ? `Daily report #${issueNumber}` : `Daily report ${date}`,
    title: bits.join(" \u00b7 "),
    issueNumber,
    issueUrl,
  };
}

/* --- report status and body ------------------------------------------------- */

/** AMD-style report status badge (RED / AMBER / GREEN) plus summary counts. */
export function renderReportStatus(report) {
  const r = asObject(report);
  if (!r) return "";
  const raw = asString(r.status).trim();
  if (!raw) return "";
  const key = raw.toLowerCase();
  const cls =
    key === "red"
      ? "bg-danger"
      : key === "amber" || key === "yellow"
        ? "bg-warning text-dark"
        : key === "green"
          ? "bg-success"
          : "bg-secondary";
  const badges = [`<span class="badge ${cls}">${escapeHtml(raw.toUpperCase())}</span>`];
  const summary = asObject(r.summary) || {};
  const problems = asCount(summary.problems);
  const failing = asCount(summary.failing);
  const bits = [];
  if (problems !== null) bits.push(countWord(problems, "problem"));
  if (failing !== null) bits.push(`${failing} failing`);
  if (bits.length) {
    badges.push(
      `<span class="badge bg-light text-dark border">${escapeHtml(bits.join(" \u00b7 "))}</span>`,
    );
  }
  return badges.join(" ");
}

function renderSummaryLine(report) {
  const summary = asObject(report.summary) || {};
  const entries = [
    ["problems", "Problems"],
    ["covered", "Covered"],
    ["test_problems", "Test problems"],
    ["failing", "Failing"],
  ];
  const bits = [];
  for (const [key, label] of entries) {
    const value = asCount(summary[key]);
    if (value !== null) {
      bits.push(
        `<span class="me-3">${escapeHtml(label)} <strong>${escapeHtml(String(value))}</strong></span>`,
      );
    }
  }
  return bits.length
    ? `<div class="report-summary small text-muted mb-2" data-report-summary>${bits.join("")}</div>`
    : "";
}

function evidenceLinks(evidence) {
  return asArray(evidence)
    .map((item) => {
      if (typeof item !== "string" || !item.trim()) return "";
      const url = safeUrl(item);
      return url
        ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener">${escapeHtml(url)}</a>`
        : escapeHtml(item);
    })
    .filter(Boolean)
    .join(" \u00b7 ");
}

function renderTestsTable(tests) {
  const list = asArray(tests);
  if (!list.length) return "";
  const rows = list
    .map(
      (test) =>
        `<tr><td><code>${escapeHtml(test.file || DASH)}</code></td><td><code>${escapeHtml(test.function || DASH)}</code></td><td>${escapeHtml(test.error || DASH)}</td></tr>`,
    )
    .join("");
  return `<div class="table-responsive mt-2"><table class="table table-sm table-bordered report-table mb-1"><thead class="table-light"><tr><th>Test file</th><th>Test function</th><th>Error</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

function renderJobsList(jobs) {
  const list = asArray(jobs);
  if (!list.length) return "";
  const items = list
    .map((job) => {
      const name = job.name || `job ${job.id}`;
      const url = safeUrl(job.url);
      const link = url
        ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener">${escapeHtml(name)}</a>`
        : escapeHtml(name);
      const hw = job.hardware
        ? ` <span class="meta-badge meta-badge--hw">${escapeHtml(formatHardware(job.hardware))}</span>`
        : "";
      return `<div class="pr-job">${link}${hw}</div>`;
    })
    .join("");
  return `<div class="report-detail"><strong>Failed jobs:</strong> ${items}</div>`;
}

function isFixPr(pr) {
  return FIX_KINDS.has(asString(pr.kind));
}

function isClosedPr(pr) {
  return asString(pr.state).toLowerCase() === "closed";
}

/** Closed fixes without merging are hidden; causes and other PRs stay. */
function livePr(pr) {
  return !(isFixPr(pr) && isClosedPr(pr));
}

function problemFixClass(problem, prs) {
  const fixes = asArray(prs).filter(isFixPr);
  if (fixes.some((pr) => asString(pr.state).toLowerCase() === "merged")) {
    return "fix-merged";
  }
  if (fixes.length) return "fix-in_flight";
  return "fix-none";
}

function confidenceBadge(confidence) {
  const raw = asString(confidence).trim();
  if (!raw) return "";
  const key = raw.toLowerCase();
  const cls =
    key === "high"
      ? "bg-success"
      : key === "medium"
        ? "bg-info text-dark"
        : key === "low"
          ? "bg-warning text-dark"
          : "bg-light text-dark border";
  return `<span class="badge ${cls}" title="Hypothesis confidence — the bot's own assessment, not a verified bisect">${escapeHtml(raw.toUpperCase())} confidence</span>`;
}

function renderProblem(problem, prs) {
  const badges = [`<span class="badge bg-dark">${escapeHtml(problem.id)}</span>`];
  if (problem.status) {
    badges.push(
      `<span class="badge bg-light text-dark border">${escapeHtml(problem.status)}</span>`,
    );
  }
  const confidence = confidenceBadge(problem.confidence);
  if (confidence) badges.push(confidence);
  if (problem.kind) {
    badges.push(
      `<span class="badge bg-light text-dark border">${escapeHtml(problem.kind)}</span>`,
    );
  }
  const details = [];
  if (problem.hypothesis) {
    details.push(
      `<div class="report-detail"><strong>Hypothesis${problem.confidence ? ` (${escapeHtml(problem.confidence.toUpperCase())})` : ""}:</strong> ${renderMarkdown(problem.hypothesis)}</div>`,
    );
  }
  if (problem.disconfirming) {
    details.push(
      `<div class="report-detail"><strong>Disconfirming:</strong> ${renderMarkdown(problem.disconfirming)}</div>`,
    );
  }
  if (problem.triage) {
    details.push(
      `<div class="report-detail"><strong>Suggested triage:</strong> ${renderMarkdown(problem.triage)}</div>`,
    );
  }
  if (problem.fix_note) {
    details.push(
      `<div class="report-detail"><strong>Fix note:</strong> ${renderMarkdown(problem.fix_note)}</div>`,
    );
  }
  const evidence = evidenceLinks(problem.evidence);
  if (evidence) {
    details.push(
      `<div class="report-detail"><strong>AI evidence:</strong> ${evidence}</div>`,
    );
  }
  const jobs = renderJobsList(problem.jobs);
  const tests = renderTestsTable(problem.tests);
  const isNew = /new|first seen/i.test(problem.status);
  const jobNote = problem.jobs.length
    ? ` <span class="text-muted">\u00b7 ${escapeHtml(countWord(problem.jobs.length, "job"))}</span>`
    : "";
  return `<details class="report-cluster ${problemFixClass(problem, prs)}"${isNew ? " open" : ""}>
    <summary>${badges.join(" ")} ${renderMarkdown(problem.title)}${jobNote}</summary>
    <div>${jobs}${tests}${details.join("")}</div>
  </details>`;
}

function prsByProblem(report) {
  const map = new Map();
  for (const pr of asArray(report.prs)) {
    if (!livePr(pr)) continue;
    const key = asString(pr.problem_id);
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(pr);
  }
  return map;
}

/**
 * Render the CI Monitor Daily Report body: summary counts, TL;DR, one
 * expandable block per problem (tests, failed jobs, hypothesis, disconfirming
 * evidence, triage, fix note, evidence), issue comments and the edit stamp.
 */
export function renderReportBody(report, options = {}) {
  const r = asObject(report);
  if (!r) return "";
  const opts = asObject(options) || {};
  const parts = [];
  const summary = renderSummaryLine(r);
  if (summary) parts.push(summary);
  if (r.workflows && r.workflows.length) {
    parts.push(
      `<div class="report-workflows small mb-2"><span class="fw-semibold">Workflows</span> <span class="text-muted fw-normal">(${r.workflows.length})</span><ul class="mb-1 ps-3">${r.workflows
        .map(
          (w) =>
            `<li><code>${escapeHtml(w.api_name)}</code> — ${w.failed_jobs} failed job${w.failed_jobs === 1 ? "" : "s"}, ${w.runs.length} run${w.runs.length === 1 ? "" : "s"}${w.runs.some((x) => x.conclusion === "failure") ? "" : " (all passed)"}</li>`,
        )
        .join("")}</ul></div>`,
    );
  }
  if (r.tldr.length) {
    parts.push(
      `<div class="report-tldr"><div class="fw-semibold small mb-1">TL;DR</div>${r.tldr
        .map((line) => `<p class="mb-1">${renderMarkdown(line)}</p>`)
        .join("")}</div>`,
    );
  }
  if (r.ask.length) {
    parts.push(
      `<div class="report-ask"><div class="fw-semibold small mb-1">Today's ask</div><ol class="mb-2 ps-3">${r.ask
        .map((line) => `<li>${renderMarkdown(line)}</li>`)
        .join("")}</ol></div>`,
    );
  }
  parts.push(
    `<h6 class="mt-3">Problems <span class="text-muted fw-normal">(${r.problems.length})</span></h6>`,
  );
  if (!r.problems.length) {
    parts.push('<div class="text-muted">This report lists no problems.</div>');
  } else {
    const byProblem = prsByProblem(r);
    for (const problem of r.problems) {
      parts.push(renderProblem(problem, byProblem.get(problem.id) || []));
    }
  }
  if (opts.showComments !== false && r.issue_comments.length) {
    parts.push(
      `<h6 class="mt-3">Issue comments <span class="text-muted fw-normal">(${r.issue_comments.length})</span></h6>`,
    );
    for (const comment of r.issue_comments) {
      const url = safeUrl(comment.url);
      const link = url
        ? ` <a href="${escapeHtml(url)}" target="_blank" rel="noopener">view comment <i class="bi bi-box-arrow-up-right"></i></a>`
        : "";
      parts.push(
        `<div class="report-comment card card-body p-2 mb-2"><div class="d-flex justify-content-between gap-2 small mb-1"><span class="fw-semibold">${authorLink(comment.author)}</span><span>${link}</span></div><div class="report-comment__body">${renderMarkdownBlock(comment.body)}</div></div>`,
      );
    }
  }
  if (r.issue && r.issue.updated_at) {
    parts.push(
      `<div class="text-muted small mt-3">Issue last edited ${escapeHtml(formatTimestamp(r.issue.updated_at))}.</div>`,
    );
  }
  if (r.generated_at) {
    parts.push(
      `<div class="text-muted small">Report generated ${escapeHtml(formatTimestamp(r.generated_at))}.</div>`,
    );
  }
  return parts.join("");
}

/**
 * Honest report-card state when no report is showing: loading spinner,
 * unpublished/unavailable date, error (with optional Retry), or pending before
 * the API answered. A known bot issue URL stays clickable when available.
 */
export function renderReportEmpty(options = {}) {
  const opts = asObject(options) || {};
  const date = isDate(opts.date) ? opts.date : "";
  const issue = asObject(opts.issue);
  const issueUrl = safeUrl(issue && issue.url);
  const link = issueUrl
    ? ` <a href="${escapeHtml(issueUrl)}" target="_blank" rel="noopener">Read the bot issue on GitHub</a>.`
    : "";
  const reason = asString(opts.reason);
  if (reason === "loading") {
    return `<div class="text-center text-muted py-3"><span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span> Loading CI Monitor report${date ? ` for ${escapeHtml(date)}` : ""}\u2026</div>`;
  }
  let text;
  if (reason === "error") {
    const error = asString(opts.error) || "This report could not be loaded.";
    const retry = opts.retryable
      ? ' <button type="button" class="btn btn-sm btn-outline-secondary" data-retry-report>Retry</button>'
      : "";
    text = `${escapeHtml(error)}${link}${retry}`;
  } else if (reason === "unavailable") {
    text = `No CI Monitor report is available for ${escapeHtml(date || "this date")} yet.${link}`;
  } else {
    text = `CI Monitor report data is not loaded yet (pending).${link}`;
  }
  return `<div class="text-muted p-3">${text}</div>`;
}

/* --- Cause & Fix PRs card --------------------------------------------------- */

function workflowBadgeTitle(info) {
  if (info.unknown) {
    if (info.raw.length) {
      return `Workflow unknown \u2014 the report names "${info.raw.join(", ")}", which this page does not map to an NPU workflow`;
    }
    return "Workflow unknown \u2014 pending: the report does not say which workflow this PR's failure came from";
  }
  return `Workflow named by the report: ${info.keys
    .map((key) => `${WORKFLOW_LABELS[key]} (${WORKFLOW_API_NAMES[key]})`)
    .join(", ")}`;
}

function workflowBadgesHtml(pr) {
  const info = prWorkflowInfo(pr);
  const title = escapeHtml(workflowBadgeTitle(info));
  if (info.unknown) {
    return `<span class="workflow-badge workflow-badge--unknown" title="${title}">Workflow unknown</span>`;
  }
  return info.keys
    .map((key) => {
      const cls = key === "nightly-pr-test-npu" ? "pr" : "nightly";
      return `<span class="workflow-badge workflow-badge--${cls}" title="${title}">${escapeHtml(WORKFLOW_LABELS[key])}</span>`;
    })
    .join(" ");
}

function prBadge(pr, options = {}) {
  const opts = asObject(options) || {};
  const kind = asString(pr.kind);
  const label =
    PR_KIND_LABELS[kind] ||
    (isFixPr(pr) ? "Fix" : CAUSE_KINDS.has(kind) ? "Cause" : "PR");
  const badgeClass = isFixPr(pr)
    ? kind === "fix_candidate"
      ? "fix-candidate"
      : "fix"
    : "cause";
  const repo = asString(pr.repo);
  const number = Number(pr.number);
  const numText = Number.isFinite(number) && number > 0 ? `#${number}` : "";
  const repoText =
    repo && repo !== "sgl-project/sglang" && numText
      ? `${repo}${numText}`
      : numText;
  const text = [label, repoText].filter(Boolean).join(" ");
  const url = safeUrl(pr.url);
  const why =
    kind === "exposed"
      ? "PR whose new test first caught an existing failure"
      : kind === "cause"
        ? "PR the bot thinks introduced the failure"
        : kind === "fix"
          ? "In-flight fix"
          : kind === "fix_candidate"
            ? "Candidate fix — the bot has not confirmed it covers this problem"
            : "PR named in the report";
  const titleBits = [why];
  if (pr.title) titleBits.push(`"${pr.title}"`);
  if (repoText) titleBits.push(repoText);
  if (pr.author) titleBits.push(`by @${pr.author}`);
  if (pr.state) titleBits.push(`state: ${pr.state}`);
  const wfInfo = prWorkflowInfo(pr);
  titleBits.push(
    wfInfo.unknown
      ? `workflow: unknown${wfInfo.raw.length ? ` (${wfInfo.raw.join(", ")})` : ""}`
      : `workflow: ${wfInfo.keys.map((key) => WORKFLOW_LABELS[key]).join(", ")}`,
  );
  const titleAttr = escapeHtml(titleBits.join(" \u00b7 "));
  const badge = url
    ? `<a class="badge pr-badge ${badgeClass}" href="${escapeHtml(url)}" target="_blank" rel="noopener" title="${titleAttr}">${escapeHtml(text)}</a>`
    : `<span class="badge pr-badge ${badgeClass}" title="${titleAttr}">${escapeHtml(text)}</span>`;
  const state = asString(pr.state);
  const pill = state
    ? ` <span class="pr-state ${escapeHtml(state)}" title="${escapeHtml(PR_STATE_TITLES[state] || `GitHub state: ${state}`)}">${escapeHtml(state)}</span>`
    : "";
  const author =
    opts.showAuthor && pr.author
      ? ` <span class="text-nowrap small">by ${authorLink(pr.author)}</span>`
      : "";
  const workflow =
    opts.showWorkflow === true ? ` ${workflowBadgesHtml(pr)}` : "";
  return badge + workflow + pill + author;
}

function prBadges(prs, options = {}) {
  return asArray(prs)
    .map((pr) => prBadge(pr, options))
    .filter(Boolean)
    .join(" ");
}

function groupProblemRows(report) {
  const problems = asArray(report.problems);
  const prs = asArray(report.prs).filter(livePr);
  const byProblem = new Map();
  for (const pr of prs) {
    const key = asString(pr.problem_id);
    if (!byProblem.has(key)) byProblem.set(key, []);
    byProblem.get(key).push(pr);
  }
  const rows = [];
  const known = new Set();
  for (const problem of problems) {
    known.add(problem.id);
    const list = byProblem.get(problem.id) || [];
    if (!list.length) continue;
    rows.push({
      problem,
      prs: list,
      causes: list.filter((pr) => !isFixPr(pr)),
      fixes: list.filter(isFixPr),
      orphan: false,
    });
  }
  // A PR naming a problem the report does not describe (or naming none) is
  // still shown rather than dropped; its row is marked as an orphan.
  const seenOrphans = new Set();
  for (const pr of prs) {
    const key = asString(pr.problem_id);
    if (known.has(key) || seenOrphans.has(key)) continue;
    seenOrphans.add(key);
    const list = byProblem.get(key) || [];
    rows.push({
      problem: {
        id: key,
        title: key
          ? "Problem not detailed in this report"
          : "PRs not tied to a problem",
        kind: "",
        status: "",
        confidence: "",
        hypothesis: "",
        disconfirming: "",
        triage: "",
        fix_note: "",
        tests: [],
        jobs: [],
        evidence: [],
      },
      prs: list,
      causes: list.filter((pr) => !isFixPr(pr)),
      fixes: list.filter(isFixPr),
      orphan: true,
    });
  }
  return rows;
}

function resolveWorkflowFilter(value) {
  const key = asString(value).trim().toLowerCase();
  return PR_WORKFLOW_FILTERS.some((item) => item.key === key) ? key : "all";
}

function workflowFilterInfo(value) {
  return (
    PR_WORKFLOW_FILTERS.find((item) => item.key === resolveWorkflowFilter(value)) ||
    PR_WORKFLOW_FILTERS[0]
  );
}

function prMatchesWorkflow(pr, workflowKey) {
  if (workflowKey === "all") return true;
  const info = prWorkflowInfo(pr);
  if (workflowKey === "unknown") return info.unknown;
  return info.keys.includes(workflowKey);
}

function filterProblemRows(rows, options = {}) {
  const opts = asObject(options) || {};
  const group = PR_GROUPS.some((item) => item.key === opts.group)
    ? opts.group
    : "all";
  const hardware = asString(opts.hardware).trim().toLowerCase();
  const workflow = resolveWorkflowFilter(opts.workflow);
  return asArray(rows)
    .map((row) => {
      // Workflow filter is applied to each PR (a row can carry PRs from
      // different workflows); only PRs matching the chosen workflow/unknown
      // stay in the row, and a row with none is dropped.
      const prs = asArray(row.prs).filter((pr) => prMatchesWorkflow(pr, workflow));
      if (!prs.length) return null;
      const causes = prs.filter((pr) => !isFixPr(pr));
      const fixes = prs.filter(isFixPr);
      let jobs = row.problem.jobs;
      if (hardware && hardware !== "all") {
        const known = jobs.filter((job) => asString(job.hardware).trim());
        if (known.length > 0) {
          jobs = known.filter(
            (job) => asString(job.hardware).trim().toLowerCase() === hardware,
          );
          if (!jobs.length) return null;
        }
      }
      if (group === "cause" && !causes.length) return null;
      if (group === "fix" && !fixes.length) return null;
      if (
        group === "fixed" &&
        !fixes.some((pr) => asString(pr.state).toLowerCase() === "merged")
      ) {
        return null;
      }
      return { ...row, prs, causes, fixes, jobs };
    })
    .filter(Boolean);
}

/**
 * Filter label shown on the PR card: date, workflow filter (only when one was
 * requested, so callers that omit it keep the old date/kind/hardware label),
 * kind filter and hardware.
 */
export function prFilterLabel(date, group = "all", hardware = "all", workflow) {
  const groupInfo =
    PR_GROUPS.find((item) => item.key === group) || PR_GROUPS[0];
  const hw =
    hardware && hardware !== "all"
      ? formatHardware(hardware)
      : "all hardware";
  const workflowInfo =
    workflow === undefined || workflow === null || workflow === ""
      ? null
      : workflowFilterInfo(workflow);
  return [
    isDate(date) ? `${date} \u00b7 Asia/Shanghai (UTC+8)` : "",
    workflowInfo ? workflowInfo.filter : "",
    groupInfo.filter,
    hw,
  ]
    .filter(Boolean)
    .join(" \u00b7 ");
}

function prJobLine(job) {
  const name = job.name || `job ${job.id}`;
  const url = safeUrl(job.url);
  const link = url
    ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener">${escapeHtml(name)}</a>`
    : escapeHtml(name);
  const hw = job.hardware
    ? ` <span class="meta-badge meta-badge--hw">${escapeHtml(formatHardware(job.hardware))}</span>`
    : "";
  return `<div class="pr-job">${link}${hw}</div>`;
}

function prTestCell(test) {
  const file = test.file || DASH;
  const func = test.function || "";
  const error = test.error || "";
  return `<div class="pr-test-item"><div class="pr-clamp-1" title="${escapeHtml(file)}"><code>${escapeHtml(file)}</code></div>${
    func
      ? `<div class="small text-muted pr-clamp-1" title="${escapeHtml(func)}">${escapeHtml(func)}</div>`
      : ""
  }${
    error
      ? `<div class="small report-test-error pr-clamp-2" title="${escapeHtml(error)}">${escapeHtml(error)}</div>`
      : ""
  }</div>`;
}

/**
 * Render the Cause & Fix PRs card body for one report: one table row per
 * reported problem that names a cause/exposed/fix/fix-candidate PR, grouped by
 * problem and split into AMD's Cause PR / In-flight fix columns. Returns the
 * HTML plus the counts/labels the controller puts in the card header.
 *
 * Prs whose ``kind`` is unknown are shown in the cause column with a generic
 * "PR" badge (never hidden). The function never invents a PR: a problem with
 * no PR is not listed here, and ``prs: []`` yields the explicit empty state.
 */
export function renderPrCardBody(report, options = {}) {
  const r = asObject(report);
  const opts = asObject(options) || {};
  const workflowProvided =
    opts.workflow !== undefined && opts.workflow !== null && opts.workflow !== "";
  const workflow = workflowProvided ? resolveWorkflowFilter(opts.workflow) : "all";
  const filterLabel = prFilterLabel(
    (r && r.date) || opts.date,
    opts.group,
    opts.hardware,
    workflowProvided ? workflow : undefined,
  );
  if (!r) {
    return {
      html: '<div class="text-muted p-3">No CI Monitor report is available for this date yet.</div>',
      count: 0,
      visibleRows: 0,
      filterLabel,
      hasPrs: false,
      unknownWorkflows: 0,
    };
  }
  const allRows = groupProblemRows(r);
  const allPrs = allRows.flatMap((row) => asArray(row.prs));
  const unknownPrs = allPrs.filter((pr) => prWorkflowInfo(pr).unknown);
  const rows = filterProblemRows(allRows, {
    group: opts.group,
    hardware: opts.hardware,
    workflow,
  });
  if (!allRows.length) {
    return {
      html: '<div class="text-muted p-3">No cause/fix PRs identified in this report.</div>',
      count: 0,
      visibleRows: 0,
      filterLabel,
      hasPrs: false,
      unknownWorkflows: 0,
    };
  }
  if (!rows.length) {
    let message = "No PRs match the current filters.";
    if (workflow !== "all" && workflow !== "unknown" && unknownPrs.length > 0) {
      message += ` Workflow info is pending/unknown for ${countWord(unknownPrs.length, "PR")}; select Workflow unknown or All workflows to see them.`;
    } else if (workflow === "unknown" && allPrs.length > 0) {
      message += " Every PR in this report names a known workflow.";
    }
    return {
      html: `<div class="text-muted p-3">${escapeHtml(message)}</div>`,
      count: 0,
      visibleRows: 0,
      filterLabel,
      hasPrs: true,
      unknownWorkflows: unknownPrs.length,
    };
  }
  let workflowNote = "";
  if (workflow === "unknown") {
    const shownPrs = rows.reduce((total, row) => total + row.prs.length, 0);
    workflowNote = `<div class="text-muted small px-3 py-2 workflow-note">Showing PRs whose workflow the report does not identify (${countWord(shownPrs, "PR")}).</div>`;
  } else if (workflow !== "all") {
    if (unknownPrs.length > 0) {
      workflowNote = `<div class="text-muted small px-3 py-2 workflow-note">Workflow info is pending/unknown for ${countWord(unknownPrs.length, "PR")}; they stay under Workflow unknown, not under this workflow.</div>`;
    }
  } else if (unknownPrs.length > 0) {
    workflowNote = `<div class="text-muted small px-3 py-2 workflow-note">Workflow info is pending/unknown for ${countWord(unknownPrs.length, "PR")}; use the Workflow unknown filter to list only them.</div>`;
  }
  const reportDate = r.date || opts.date || "this";
  const body = rows
    .map((row) => {
      const problem = row.problem;
      const badges = [];
      if (problem.id) {
        badges.push(`<span class="badge bg-dark">${escapeHtml(problem.id)}</span>`);
      }
      if (row.orphan) {
        badges.push(
          '<span class="badge bg-secondary" title="This PR names a problem that is not described in the report">not in problems</span>',
        );
      }
      if (problem.status) {
        badges.push(
          `<span class="badge bg-light text-dark border">${escapeHtml(problem.status)}</span>`,
        );
      }
      const confidence = confidenceBadge(problem.confidence);
      if (confidence) badges.push(confidence);
      const title = problem.title
        ? `<div class="pr-clamp-2" title="${escapeHtml(problem.title)}">${renderMarkdown(problem.title)}</div>`
        : "";
      const jobsHtml = row.jobs.length
        ? row.jobs.map(prJobLine).join("")
        : '<span class="text-muted">no job links</span>';
      const testsHtml = problem.tests.length
        ? problem.tests.map(prTestCell).join("")
        : `<span class="text-muted">${DASH}</span>`;
      const causeTitle = `No cause PR identified for ${problem.id || "this problem"} in the ${reportDate} CI Monitor report`;
      const fixTitle = `No fix PR identified for ${problem.id || "this problem"} in the ${reportDate} CI Monitor report`;
      const causeHtml = row.causes.length
        ? prBadges(row.causes, { showAuthor: true, showWorkflow: true })
        : `<span class="text-muted" title="${escapeHtml(causeTitle)}">${DASH}</span>`;
      const fixHtml = row.fixes.length
        ? prBadges(row.fixes, { showAuthor: true, showWorkflow: true })
        : `<span class="text-muted" title="${escapeHtml(fixTitle)}">${DASH}</span>`;
      const rowWorkflows = [
        ...new Set(row.prs.flatMap((pr) => prWorkflowInfo(pr).keys)),
      ];
      const rowUnknown = row.prs.some((pr) => prWorkflowInfo(pr).unknown);
      return `<tr class="pr-row" data-problem-id="${escapeHtml(problem.id || "")}" data-workflows="${escapeHtml(rowWorkflows.join(" "))}" data-workflow-unknown="${rowUnknown ? "true" : "false"}">
        <td>${jobsHtml}</td>
        <td>${testsHtml}</td>
        <td>${badges.join(" ")}${title}</td>
        <td>${causeHtml}</td>
        <td>${fixHtml}</td>
      </tr>`;
    })
    .join("");
  const html = `${workflowNote}<div class="table-responsive" style="max-height: none;">
      <table class="table table-sm table-bordered table-wrap report-table pr-table mb-0">
        <colgroup><col style="width: 24%"><col style="width: 26%"><col style="width: 22%"><col style="width: 14%"><col style="width: 14%"></colgroup>
        <thead class="table-light"><tr><th>Failed jobs</th><th>Test \u00b7 Error</th><th>Problem</th><th>Cause PR</th><th>In-flight fix</th></tr></thead>
        <tbody>${body}</tbody>
      </table></div>`;
  return {
    html,
    count: rows.length,
    visibleRows: rows.length,
    filterLabel,
    hasPrs: true,
    unknownWorkflows: unknownPrs.length,
  };
}

/* --- CI Failures by PR Author board ----------------------------------------- */

function boardPrBadge(pr, kind) {
  const number = Number(pr.number);
  const numText = Number.isFinite(number) && number > 0 ? `#${number}` : "";
  const label = kind === "fix" ? "Fix" : "Cause";
  const text = [label, numText].filter(Boolean).join(" ");
  const url = safeUrl(pr.url);
  const titleBits = [
    kind === "fix"
      ? "Fix PR named in the report"
      : "Cause PR named in the report",
  ];
  if (pr.title) titleBits.push(`"${pr.title}"`);
  if (numText) titleBits.push(numText);
  const title = escapeHtml(titleBits.join(" \u00b7 "));
  const cls = kind === "fix" ? "fix" : "cause";
  return url
    ? `<a class="badge pr-badge ${cls}" href="${escapeHtml(url)}" target="_blank" rel="noopener" title="${title}">${escapeHtml(text)}</a>`
    : `<span class="badge pr-badge ${cls}" title="${title}">${escapeHtml(text)}</span>`;
}

function boardTable(kind, people) {
  const isFix = kind === "fix" || kind === "fixes";
  const head = isFix
    ? '<th>Author</th><th class="text-end">PRs</th><th>Fixes for CI failures</th>'
    : '<th>Author</th><th class="text-end">PRs</th><th>PRs linked to CI failures</th>';
  const rows = people
    .map((person) => {
      const refs = isFix ? person.fixes : person.causes;
      return `<tr><td class="text-nowrap">${authorLink(person.author)}</td><td class="text-end fw-semibold">${refs.length}</td><td>${refs.map((pr) => boardPrBadge(pr, isFix ? "fix" : "cause")).join(" ")}</td></tr>`;
    })
    .join("");
  return `<div class="table-responsive" style="max-height: none;"><table class="table table-sm table-wrap mb-0 report-table"><thead class="table-light"><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
}

/**
 * Render the CI Failures by PR Author card from ``report.board``: authors
 * grouped into "PRs linked to CI failures" (causes) and "Fixes for CI
 * failures". The contract carries no per-author job/day/merge counts, so none
 * are invented: only the author and the PRs it names are shown. An empty
 * authors list renders the explicit empty state in both columns.
 */
export function renderBoard(board, options = {}) {
  const b = asObject(board) || {};
  const opts = asObject(options) || {};
  const date = isDate(opts.date) ? opts.date : "";
  const windowLabel = asString(b.window).trim();
  const range =
    windowLabel && date && windowLabel.includes(date)
      ? windowLabel
      : [windowLabel || "latest report", date].filter(Boolean).join(" \u00b7 ");
  const authors = asArray(b.authors);
  const causes = authors.filter((author) => author.causes.length);
  const fixes = authors.filter((author) => author.fixes.length);
  const empty =
    '<div class="text-muted p-3 small">No cause/fix PRs identified in this report.</div>';
  return {
    range,
    causesHtml: causes.length ? boardTable("causes", causes) : empty,
    fixesHtml: fixes.length ? boardTable("fixes", fixes) : empty,
    causesCount: `\u00b7 ${countWord(causes.length, "author")}`,
    fixesCount: `\u00b7 ${countWord(fixes.length, "author")}`,
    authors: authors.length,
  };
}

/* --- Job table Cause PR / In-flight fix cells ------------------------------- */

/**
 * Cause PR / In-flight fix cell contents for one job row. Jobs are mapped to
 * the report's problems by the GitHub job id carried in ``problems[].jobs[]``
 * (across the run's Beijing/Asia/Shanghai-date report and, for jobs finishing
 * after local midnight, the next day's report — AMD's rule). A mapped job gets its problem's
 * cause/exposed and fix/fix-candidate PR badges; every other failed row stays
 * an em dash with a tooltip saying why:
 *   - pending before the report index/date report has loaded;
 *   - no report is published for the run's Beijing/Asia/Shanghai date;
 *   - the report has no entry for this job id;
 *   - the report maps the job to a problem but names no cause/fix PR.
 */
export function jobCauseFixCells(job, options = {}) {
  const opts = asObject(options) || {};
  const reports = asArray(opts.reports)
    .map((report) => asObject(report))
    .filter(Boolean);
  const jobObj = asObject(job) || {};
  const jobId =
    jobObj.id === null || jobObj.id === undefined ? "" : String(jobObj.id);
  const reportDate = asString(opts.reportDate);
  const checked = opts.checked !== false;
  const candidates = asArray(opts.candidates).filter(isDate);

  const matches = [];
  for (const report of reports) {
    const prs = asArray(report.prs).filter(livePr);
    for (const problem of asArray(report.problems)) {
      if (
        !asArray(problem.jobs).some((item) => String(item.id) === jobId)
      ) {
        continue;
      }
      matches.push({
        report,
        problem,
        prs: prs.filter((pr) => asString(pr.problem_id) === problem.id),
      });
    }
  }
  const cause = [];
  const fix = [];
  const addPr = (list, pr) => {
    const key = `${pr.kind}|${pr.number}|${pr.url}`;
    if (!list.some((item) => `${item.kind}|${item.number}|${item.url}` === key)) {
      list.push(pr);
    }
  };
  const problemIds = [];
  let matchDate = "";
  for (const match of matches) {
    if (!matchDate) matchDate = match.report.date;
    if (match.problem.id && !problemIds.includes(match.problem.id)) {
      problemIds.push(match.problem.id);
    }
    for (const pr of match.prs) {
      if (isFixPr(pr)) addPr(fix, pr);
      else addPr(cause, pr);
    }
  }
  const dashTitle = (what) => {
    if (!checked) {
      return "Pending — the CI Monitor report for this run's Beijing date has not loaded yet";
    }
    if (!reports.length) {
      return reportDate
        ? `No CI Monitor report is available for this run's Beijing date (${reportDate})`
        : "No CI Monitor report is available for this run";
    }
    if (!matches.length) {
      // Name the reports actually loaded for this run (the Beijing-date report
      // and, when published, the next day's report for jobs finishing after
      // local midnight).
      const checkedDates = [...new Set(reports.map((report) => report.date).filter(isDate))];
      const dates = checkedDates.length
        ? checkedDates.join(" / ")
        : candidates.join(" / ") || reportDate || "run date";
      return `No CI Monitor report entry for job ${jobId || "?"} in the ${dates} report${checkedDates.length > 1 ? "s" : ""}`;
    }
    return `Problem ${problemIds.join(", ")} in the ${matchDate || reportDate || "CI Monitor"} report — no ${what} PR identified`;
  };
  const causeHtml = cause.length
    ? prBadges(cause, { showAuthor: false })
    : `<span class="text-muted" title="${escapeHtml(dashTitle("cause"))}">${DASH}</span>`;
  const fixHtml = fix.length
    ? prBadges(fix, { showAuthor: false })
    : `<span class="text-muted" title="${escapeHtml(dashTitle("fix"))}">${DASH}</span>`;
  return { cause: causeHtml, fix: fixHtml };
}

export { PR_GROUPS, PR_WORKFLOW_FILTERS, runLocalDate, utcDateOf };
