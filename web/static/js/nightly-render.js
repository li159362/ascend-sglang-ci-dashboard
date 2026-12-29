/* Pure rendering helpers for the Nightly CI page.
 *
 * This module has no DOM or network access: every function returns a string
 * or plain data so the same code can be unit-tested under Node and used by
 * nightly.js in the browser. Contract shapes come from
 * docs/design/02-data-contracts.md section 3.
 *
 * The markup follows the AMD Nightly CI page (Bootstrap 5.3.0 cards, tables,
 * badges and controls) with NPU data only. Rendering rules:
 *   - The Daily Run Overview lists one row per scheduled run, grouped by date
 *     (rowspan), so the selected row and the selected-run KPIs describe the
 *     same run. A row's Pass Rate is that run's success (run-based contract:
 *     completed valid scheduled runs, passed / (passed + failed)); it shows
 *     `running` while the run is in progress and `—` when the run is excluded
 *     (invalid run or cancelled/other). The trend aggregates runs per day with
 *     the same run-based definition.
 *   - Missing values are shown as an em dash (never 0): unknown job counts,
 *     unparsed test counts, missing links and absent timestamps all render as
 *     "—". Build-line rows never show test counts.
 *   - All upstream strings (labels, job names, paths, warnings, URLs) are
 *     escaped with escapeHtml; only http(s) URLs become anchors.
 *   - Slot coverage (expected/met/missed/pending, with missed-slot local
 *     times) is surfaced on the affected run row, on placeholder rows for
 *     dates with no run, and in the matrix footer strip. Multi-run days can
 *     carry a missed slot next to a run.
 *   - Matrix cells are compact AMD-style symbols: pass/fail/skip/missing/
 *     not_scheduled/conditional/running/unknown. Persisted-failure rows keep
 *     the `Persistent failure (N fails)` badge and highlight. Parsed test
 *     counts sit under the symbol when known; unknown counts are `—` in the
 *     cell tooltip.
 *   - Job log state is explicit: log_available=false means never fetched
 *     ("log unavailable"), while log_available=true + log_parsed=false means
 *     the raw log was fetched but yielded no Test Summary/TIMINGS.
 */

const DASH = "\u2014";
const DISPLAY_TIMEZONE = "Asia/Shanghai";

/* Wall-clock display zone for every helper below. Pure imports/tests default to
 * Asia/Shanghai (the snapshot's grouping zone); the page controller calls
 * setActiveTimeZone() with the viewer's choice (undefined/"local" = the
 * viewer's own zone, like AMD's timezone select). */
let activeTimeZone = DISPLAY_TIMEZONE;
const FAIL_CONCLUSIONS = new Set(["failure", "timed_out", "startup_failure"]);
const RUN_STATUS_FILTERS = new Set(["failed", "passed", "running", "skipped", "cancelled"]);
const ABNORMAL_MATRIX_STATES = new Set(["fail", "missing", "running"]);
const TEST_JOB_KINDS = new Set(["test", "perf", "accuracy", "multi-node"]);
const BUILD_JOB_KINDS = new Set(["build", "merge"]);

const SHORT_LINE_LABELS = {
  npu_nightly: "Nightly Test",
  npu_nightly_pr: "PR Test",
  npu_image: "Docker Images",
};

/* Line colours: AMD uses purple for the Nightly test line and orange for the
 * PR test line; those two anchors are kept for the NPU test lines. */
const TREND_LINE_COLORS = {
  npu_nightly: "#6f42c1",
  npu_nightly_pr: "#fd7e14",
  npu_image: "#20c997",
};
const TREND_FALLBACK_COLORS = [
  "#6f42c1",
  "#fd7e14",
  "#20c997",
  "#0d6efd",
  "#d63384",
  "#b02a37",
];

/* AMD's chart colours pass-rate points by band (>90 green, >=70 amber). */
const PASS_RATE_POINT_COLORS = {
  good: "#198754",
  warn: "#ffc107",
  bad: "#dc3545",
  unknown: "#adb5bd",
};
const PASS_RATE_TEXT_CLASSES = {
  good: "text-success",
  warn: "pass-rate-warn",
  bad: "text-danger",
};

const MATRIX_ALIASES = {
  "not-scheduled": "not_scheduled",
  missed: "missing",
  good: "pass",
  bad: "fail",
};
const MATRIX_INFO = {
  pass: { symbol: "\u2713", label: "Pass" },
  fail: { symbol: "\u2717", label: "Fail" },
  skip: { symbol: "\u25cb", label: "Skip" },
  missing: { symbol: "\u2298", label: "Missing" },
  not_scheduled: { symbol: "\u00b7", label: "Not scheduled" },
  conditional: { symbol: "\u25d0", label: "Conditional" },
  running: { symbol: "\u29d6", label: "Running" },
  unknown: { symbol: "?", label: "Unknown" },
};

const CONCLUSION_LABELS = {
  success: "Success",
  failure: "Failure",
  timed_out: "Timed out",
  startup_failure: "Startup failure",
  cancelled: "Cancelled",
  skipped: "Skipped",
  neutral: "Neutral",
  action_required: "Action required",
};

const HARDWARE_LABELS = { a3: "A3", a5: "A5", 950: "950", cpu: "CPU" };

/* --- escaping and primitives ------------------------------------------------ */

/** Escape text for safe insertion into HTML (including attribute values). */
export function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value).replace(/[&<>"']/g, (character) => {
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

/** Return the URL only when it is an absolute http(s) URL; otherwise "". */
export function safeUrl(value) {
  if (typeof value !== "string") return "";
  const trimmed = value.trim();
  if (!/^https?:\/\//i.test(trimmed)) return "";
  return trimmed;
}

function toCount(value) {
  const number = Number(value);
  return Number.isFinite(number) && number > 0 ? number : 0;
}

function toNumberOrNull(value) {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function formatCountWord(count, singular, plural) {
  const value = Number(count) || 0;
  return `${value} ${value === 1 ? singular : plural || `${singular}s`}`;
}

/** Format a duration in minutes: "42m", "1h 38m", "2h", "30s", or "—". */
export function formatDuration(minutes) {
  if (minutes === null || minutes === undefined || minutes === "") return DASH;
  const value = Number(minutes);
  if (!Number.isFinite(value) || value < 0) return DASH;
  if (value === 0) return "0m";
  if (value < 1) return `${Math.max(1, Math.round(value * 60))}s`;
  const total = Math.round(value);
  if (total < 60) return `${total}m`;
  const hours = Math.floor(total / 60);
  const rest = total % 60;
  return rest === 0 ? `${hours}h` : `${hours}h ${rest}m`;
}

/** Format elapsed seconds (TIMINGS): "46s", "2m", or "—". */
export function formatElapsed(seconds) {
  if (seconds === null || seconds === undefined || seconds === "") return DASH;
  const value = Number(seconds);
  if (!Number.isFinite(value) || value < 0) return DASH;
  if (value < 1) return "<1s";
  if (value < 60) return `${Math.round(value)}s`;
  return formatDuration(value / 60);
}

/**
 * Format a pass rate. With one argument, the value is a percentage as stored
 * in the contract (50.0 -> "50.0%"). With two arguments, the first is the
 * numerator and the second the denominator (1, 3 -> "33.3%"). Missing or
 * non-finite input returns "—".
 */
export function formatPercent(value, total) {
  if (total !== undefined && total !== null) {
    const numerator = toNumberOrNull(value);
    const denominator = toNumberOrNull(total);
    if (numerator === null || denominator === null || denominator <= 0) return DASH;
    return `${((numerator / denominator) * 100).toFixed(1)}%`;
  }
  const number = toNumberOrNull(value);
  if (number === null) return DASH;
  return `${number.toFixed(1)}%`;
}

/**
 * Set the zone used by every wall-clock helper in this module.
 * `undefined`, null, "", or "local" means the viewer's own zone (AMD's
 * default); any IANA id (e.g. "Asia/Shanghai") fixes the display zone.
 */
export function setActiveTimeZone(timeZone) {
  if (timeZone === null || timeZone === undefined || timeZone === "" || timeZone === "local") {
    activeTimeZone = undefined;
  } else {
    activeTimeZone = String(timeZone);
  }
}

/** The active IANA zone, or "local" when the viewer's own zone is used. */
export function getActiveTimeZone() {
  return activeTimeZone === undefined ? "local" : activeTimeZone;
}

function resolveTimeZone(timeZone) {
  if (timeZone === undefined) return activeTimeZone;
  if (timeZone === null || timeZone === "" || timeZone === "local") return undefined;
  return String(timeZone);
}

/** Render an ISO timestamp as "YYYY-MM-DD HH:MM" in the active display zone. */
export function formatDateTime(value, timeZone = activeTimeZone) {
  if (typeof value !== "string" || value.trim() === "") return DASH;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return DASH;
  try {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: resolveTimeZone(timeZone),
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).formatToParts(date);
    const lookup = (type) => {
      const part = parts.find((item) => item.type === type);
      return part ? part.value : "";
    };
    const year = lookup("year");
    const month = lookup("month");
    const day = lookup("day");
    const hour = lookup("hour");
    const minute = lookup("minute");
    if (!year || !month || !day || !hour || !minute) return DASH;
    return `${year}-${month}-${day} ${hour}:${minute}`;
  } catch (error) {
    return DASH;
  }
}

/**
 * Format an absolute moment the way AMD's `formatTimestamp` does in this
 * locale: "2026/12/25 GMT+8 13:52:03" (date, short zone name, 24h clock).
 * Every absolute time shown on the Nightly page goes through this in Beijing
 * time (Asia/Shanghai, UTC+8); the formatter is kept local (not delegated to
 * the shell's viewer-selected zone) so the page always names GMT+8. Returns
 * "—" for missing/invalid input.
 */
export function formatTimestamp(value, timeZone = activeTimeZone) {
  if (typeof value !== "string" || value.trim() === "") return DASH;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return DASH;
  try {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: resolveTimeZone(timeZone),
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23",
      timeZoneName: "short",
    }).formatToParts(date);
    const lookup = (type) => {
      const part = parts.find((item) => item.type === type);
      return part ? part.value : "";
    };
    const year = lookup("year");
    const month = lookup("month");
    const day = lookup("day");
    const hour = lookup("hour");
    const minute = lookup("minute");
    const second = lookup("second");
    const zone = lookup("timeZoneName");
    if (!year || !month || !day || !hour || !minute || !second || !zone) return DASH;
    return `${year}/${month}/${day} ${zone} ${hour}:${minute}:${second}`;
  } catch (error) {
    return DASH;
  }
}

/** "2026-12-24" -> "12/24"; anything else -> "—". */
export function formatDateShort(value) {
  if (typeof value !== "string") return DASH;
  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) return DASH;
  return `${match[2]}/${match[3]}`;
}

/** "2026-12-24" -> "Thu" (the calendar weekday of the date string). */
export function formatWeekday(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}/.test(value)) return "";
  const date = new Date(`${value.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(date.getTime())) return "";
  return ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][date.getDay()];
}

/**
 * UTC calendar date of an ISO timestamp (or a valid date string), else "".
 * Kept as a generic conversion helper; Nightly page/report dates use Beijing
 * time (``shanghaiDateOf`` / ``runLocalDate``) because all user-facing times
 * are Asia/Shanghai (UTC+8).
 */
export function utcDateOf(value) {
  if (typeof value !== "string" || !value.trim()) return "";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    const head = value.trim().slice(0, 10);
    return /^\d{4}-\d{2}-\d{2}$/.test(head) &&
      !Number.isNaN(new Date(`${head}T00:00:00Z`).getTime())
      ? head
      : "";
  }
  return parsed.toISOString().slice(0, 10);
}

/**
 * Beijing / Asia/Shanghai calendar date (UTC+8) of an ISO timestamp (or valid
 * date string), else "". Asia/Shanghai has no DST, so a fixed +8h shift is
 * exact and independent of the viewer's or server's timezone.
 */
export function shanghaiDateOf(value) {
  if (typeof value !== "string" || !value.trim()) return "";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    const head = value.trim().slice(0, 10);
    return /^\d{4}-\d{2}-\d{2}$/.test(head) &&
      !Number.isNaN(new Date(`${head}T00:00:00Z`).getTime())
      ? head
      : "";
  }
  return new Date(parsed.getTime() + 8 * 60 * 60 * 1000).toISOString().slice(0, 10);
}

/**
 * Beijing / Asia/Shanghai day a run belongs to (``created_at`` shifted to
 * UTC+8, falling back to a valid date field). All Nightly page dates, report
 * dates, auto-follow and job mapping use this local day — no UTC/local mixing.
 */
export function runLocalDate(run) {
  const obj = run && typeof run === "object" ? run : {};
  const fromCreated = shanghaiDateOf(obj.created_at);
  if (fromCreated) return fromCreated;
  return /^\d{4}-\d{2}-\d{2}$/.test(String(obj.date || "")) ? String(obj.date) : "";
}

/** Human label for a hardware value: "A3", "A5", "950", "CPU", or "—". */
export function formatHardware(value) {
  if (value === null || value === undefined) return DASH;
  const text = String(value).trim();
  if (!text) return DASH;
  return HARDWARE_LABELS[text.toLowerCase()] || text;
}

/** Human label for a GitHub conclusion: "Success", "Failure", etc. */
export function formatConclusion(value) {
  if (value === null || value === undefined || value === "") return DASH;
  const key = String(value);
  return CONCLUSION_LABELS[key] || key;
}

/* --- status and run primitives ---------------------------------------------- */

function jobStateInfo(job) {
  const record = job && typeof job === "object" ? job : {};
  if (record.status && record.status !== "completed") {
    if (record.status === "queued") {
      return { cls: "queued", label: "Queued", state: "running" };
    }
    return { cls: "in_progress", label: "In progress", state: "running" };
  }
  switch (record.conclusion) {
    case "success":
      return { cls: "pass", label: "Pass", state: "pass" };
    case "failure":
      return { cls: "fail", label: "Fail", state: "fail" };
    case "timed_out":
      return { cls: "timed_out", label: "Timed out", state: "fail" };
    case "startup_failure":
      return { cls: "startup_failure", label: "Startup failure", state: "fail" };
    case "cancelled":
      return { cls: "cancelled", label: "Cancelled", state: "cancel" };
    case "skipped":
      return { cls: "skipped", label: "Skipped", state: "skip" };
    case "neutral":
      return { cls: "neutral", label: "Neutral", state: "other" };
    case "action_required":
      return { cls: "action_required", label: "Action required", state: "other" };
    default:
      return { cls: "unknown", label: "Unknown", state: "unknown" };
  }
}

/** AMD-style pastel status badge for one job ("Pass", "Fail", "In progress"...). */
export function conclusionBadge(job) {
  const record = job && typeof job === "object" ? job : {};
  const info = jobStateInfo(record);
  const titleBits = [`Status: ${info.label}`];
  if (record.conclusion) titleBits.push(`Conclusion: ${record.conclusion}`);
  if (record.status) titleBits.push(`Status: ${record.status}`);
  return `<span class="badge status-badge ${info.cls}" data-state="${info.state}" title="${escapeHtml(titleBits.join(" \u00b7 "))}">${escapeHtml(info.label)}</span>`;
}

function isScheduleRun(run) {
  return !run || run.event === undefined || run.event === "schedule";
}

function runTimestamp(run) {
  if (!run || typeof run.created_at !== "string") return 0;
  const parsed = Date.parse(run.created_at);
  return Number.isFinite(parsed) ? parsed : 0;
}

function compareRunsDesc(left, right) {
  const timeDiff = runTimestamp(right) - runTimestamp(left);
  if (timeDiff !== 0) return timeDiff;
  return (Number(right && right.run_id) || 0) - (Number(left && left.run_id) || 0);
}

function runNumberText(run) {
  if (!run) return "";
  const number = Number(run.run_number);
  if (Number.isFinite(number) && number > 0) return String(number);
  return run.run_id === null || run.run_id === undefined ? "" : String(run.run_id);
}

function runStatusText(run) {
  if (!run || typeof run !== "object") return DASH;
  if (run.status && run.status !== "completed") return "Running";
  return formatConclusion(run.conclusion);
}

function runStatusIcon(run) {
  if (!run || typeof run !== "object") return "";
  if (run.status && run.status !== "completed") {
    return '<i class="bi bi-hourglass-split text-warning" title="Still running"></i>';
  }
  if (run.conclusion === "success") {
    return '<i class="bi bi-check-circle-fill text-success" title="Success"></i>';
  }
  if (FAIL_CONCLUSIONS.has(run.conclusion)) {
    return '<i class="bi bi-x-circle-fill text-danger" title="Failure"></i>';
  }
  if (run.conclusion === "cancelled") {
    return '<i class="bi bi-slash-circle text-warning" title="Cancelled"></i>';
  }
  if (run.conclusion === "skipped") {
    return '<i class="bi bi-skip-forward-fill text-secondary" title="Skipped"></i>';
  }
  return '<i class="bi bi-dash-circle text-secondary" title="Unknown"></i>';
}

/* --- run search and status filter ------------------------------------------ */

/** Map a run to the status filter bucket: failed, passed, running, skipped or cancelled. */
export function runStatusBucket(run) {
  const record = run && typeof run === "object" ? run : {};
  if (record.ongoing || (record.status && record.status !== "completed")) return "running";
  switch (record.conclusion) {
    case "success":
      return "passed";
    case "failure":
    case "timed_out":
    case "startup_failure":
      return "failed";
    case "skipped":
      return "skipped";
    case "cancelled":
      return "cancelled";
    default:
      return "other";
  }
}

/** Lower-cased haystack of the run facts the run search matches. */
function runSearchText(status, run) {
  const record = run && typeof run === "object" ? run : {};
  const lineId = record.lineId || record.workflow_id || "";
  const meta = lineId ? workflowMeta(lineId, status) : null;
  const workflow = meta && meta.workflow ? meta.workflow : {};
  const workflowUrlName =
    typeof workflow.html_url === "string"
      ? (workflow.html_url.split("/").filter(Boolean).pop() || "")
      : "";
  const date = /^\d{4}-\d{2}-\d{2}$/.test(String(record.date || ""))
    ? String(record.date)
    : runLocalDate(record);
  const bucket = runStatusBucket(record);
  const bits = [
    record.run_id,
    record.run_number,
    record.run_number !== null && record.run_number !== undefined ? `#${record.run_number}` : "",
    record.run_id !== null && record.run_id !== undefined ? `#${record.run_id}` : "",
    date,
    date ? `${date.slice(5)} ${formatDateShort(date)}` : "",
    record.sourceDate,
    record.created_at,
    record.run_started_at,
    record.updated_at,
    record.head_sha,
    typeof record.head_sha === "string" ? record.head_sha.slice(0, 7) : "",
    record.display_title,
    record.status,
    record.conclusion,
    record.valid === true ? "valid" : record.valid === false ? "invalid" : "",
    bucket,
    bucket === "passed" ? "passed pass" : "",
    bucket === "failed" ? "failed fail" : "",
    bucket === "running" ? "running" : "",
    bucket === "skipped" ? "skipped skip" : "",
    bucket === "cancelled" ? "cancelled cancel" : "",
    lineId,
    meta ? meta.label : "",
    workflow.label,
    workflow.api_name,
    workflow.name,
    workflow.workflow_file,
    workflow.path,
    workflowUrlName,
  ];
  return bits
    .filter((value) => value !== null && value !== undefined && value !== "")
    .join(" ")
    .toLowerCase();
}

/**
 * True when every whitespace-separated token of `search` appears in the run's
 * id, number, Beijing date, commit, status/conclusion, workflow or title.
 * An empty search matches every run.
 */
export function runMatchesSearch(status, run, search) {
  const tokens = String(search === null || search === undefined ? "" : search)
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean);
  if (tokens.length === 0) return true;
  const haystack = runSearchText(status, run);
  return tokens.every((token) => haystack.includes(token));
}

/**
 * True when the run passes the Daily Run Overview search and status filters.
 * `filters.status` is one of failed/passed/running/skipped/cancelled (or
 * "all"/empty); unknown values are ignored like "all".
 */
export function runMatchesFilters(status, run, filters = {}) {
  const opts = filters && typeof filters === "object" ? filters : {};
  const search = typeof opts.search === "string" ? opts.search : "";
  const rawStatus = opts.status ? String(opts.status).trim().toLowerCase() : "all";
  if (RUN_STATUS_FILTERS.has(rawStatus) && runStatusBucket(run) !== rawStatus) return false;
  return runMatchesSearch(status, run, search);
}

/** True when a run search or status filter is active (not the default view). */
export function runFiltersActive(filters = {}) {
  const opts = filters && typeof filters === "object" ? filters : {};
  const search = typeof opts.search === "string" ? opts.search.trim() : "";
  const rawStatus = opts.status ? String(opts.status).trim().toLowerCase() : "all";
  return search !== "" || RUN_STATUS_FILTERS.has(rawStatus);
}

/* --- line and run lookup ---------------------------------------------------- */

function workflowsOf(status) {
  return status && status.workflows && typeof status.workflows === "object"
    ? status.workflows
    : {};
}

function summaryOf(status) {
  return status && status.health && status.health.summary && typeof status.health.summary === "object"
    ? status.health.summary
    : {};
}

function dailyOf(status) {
  return status && status.health && Array.isArray(status.health.daily)
    ? status.health.daily.filter(Boolean)
    : [];
}

function orderedDailyDesc(status) {
  return [...dailyOf(status)].sort((left, right) =>
    String((right && right.date) || "").localeCompare(String((left && left.date) || "")),
  );
}

function orderedDailyAsc(status) {
  return [...dailyOf(status)].sort((left, right) =>
    String((left && left.date) || "").localeCompare(String((right && right.date) || "")),
  );
}

/** Configured line ids in display order (workflows, then summary, then daily). */
export function lineOrder(status) {
  const ids = [];
  const add = (id) => {
    if (id && !ids.includes(id)) ids.push(id);
  };
  Object.keys(workflowsOf(status)).forEach(add);
  Object.keys(summaryOf(status)).forEach(add);
  for (const entry of dailyOf(status)) {
    if (entry && entry.workflows && typeof entry.workflows === "object") {
      Object.keys(entry.workflows).forEach(add);
    }
  }
  return ids;
}

function workflowMeta(lineId, status) {
  const workflow = workflowsOf(status)[lineId] || {};
  const summary = summaryOf(status)[lineId] || {};
  const kind = workflow.kind || summary.kind || "";
  return {
    lineId,
    workflow,
    summary,
    label: workflow.label || summary.label || lineId,
    kind,
    isBuild: kind === "image_build",
  };
}

/** Short AMD-style workflow-filter label for the matrix buttons. */
export function shortLineLabel(lineId, status) {
  const meta = workflowMeta(lineId, status);
  return SHORT_LINE_LABELS[lineId] || meta.label;
}

/** `<option>` list for the overview line filter: All NPU lines + each line. */
export function lineSelectOptions(status) {
  const options = ['<option value="">All NPU lines</option>'];
  for (const lineId of lineOrder(status)) {
    const meta = workflowMeta(lineId, status);
    const label = meta.isBuild ? `${meta.label} \u00b7 Image build` : meta.label;
    options.push(`<option value="${escapeHtml(lineId)}">${escapeHtml(label)}</option>`);
  }
  return options.join("");
}

/**
 * Flatten the scheduled runs of one line from `health.daily`, newest first.
 * Each returned run carries its Beijing/Asia/Shanghai day (`created_at` in
 * UTC+8, falling back to the DailyEntry date) and its `lineId`; the overview
 * groups runs by this local day so rows match the Asia/Shanghai dates of the
 * AI reports/issues.
 */
export function lineRuns(status, lineId) {
  const runs = [];
  for (const entry of dailyOf(status)) {
    const block = entry && entry.workflows && lineId ? entry.workflows[lineId] : null;
    const blockRuns = block && Array.isArray(block.runs) ? block.runs : [];
    for (const run of blockRuns) {
      if (!run || !isScheduleRun(run)) continue;
      // `date` is the Beijing day used for overview rows/report mapping;
      // `sourceDate` keeps the snapshot's day so the run can still find its
      // health.daily block (metrics fallback / slot coverage).
      runs.push({
        ...run,
        date: runLocalDate(run) || entry.date,
        sourceDate: entry.date,
        lineId,
      });
    }
  }
  runs.sort(compareRunsDesc);
  return runs;
}

/**
 * All scheduled runs in the window, newest first. With `selectedLine`, only
 * that line's runs; otherwise every configured line (used by the run select
 * and by default-run selection).
 */
export function runsForSelection(status, selectedLine) {
  const ids = selectedLine ? [selectedLine] : lineOrder(status);
  const runs = [];
  for (const lineId of ids) {
    for (const run of lineRuns(status, lineId)) runs.push(run);
  }
  runs.sort(compareRunsDesc);
  return runs;
}

/**
 * Pick the latest valid scheduled run (the auto-selected run for a line).
 * In-progress valid runs qualify; a run with `valid: false` never qualifies.
 */
export function pickLatestValidRun(runs) {
  if (!Array.isArray(runs)) return null;
  const valid = runs.filter((run) => run && run.valid === true && isScheduleRun(run));
  if (valid.length === 0) return null;
  valid.sort(compareRunsDesc);
  return valid[0];
}

/**
 * Pick the default selected run for a line filter: the first run row in the
 * rendered overview order (newest date, line order, newest run), preferring
 * valid runs. `selectedLine` may be "" for All NPU lines.
 */
export function pickDefaultRun(status, selectedLine, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const rows = overviewRows(status, {
    selectedLine: selectedLine || "",
    search: opts.search,
    status: opts.status,
  });
  const runRows = rows.filter((row) => row.kind === "run");
  const preferred = runRows.find((row) => row.run.valid !== false) || runRows[0];
  if (!preferred) return null;
  return { ...preferred.run, date: preferred.date, lineId: preferred.lineId };
}

/* --- job and run metrics ---------------------------------------------------- */

/** Count job conclusions and parsed tests for a job list. */
export function summarizeJobs(jobs) {
  const list = Array.isArray(jobs) ? jobs.filter(Boolean) : [];
  let passed = 0;
  let failed = 0;
  let skipped = 0;
  let cancelled = 0;
  let other = 0;
  let running = 0;
  let testsPassed = 0;
  let testsTotal = 0;
  let testsKnownJobs = 0;
  let testsUnknownJobs = 0;
  for (const job of list) {
    if (!job || typeof job !== "object") continue;
    if (job.status && job.status !== "completed") {
      running += 1;
    } else if (job.conclusion === "success") {
      passed += 1;
    } else if (FAIL_CONCLUSIONS.has(job.conclusion)) {
      failed += 1;
    } else if (job.conclusion === "skipped") {
      skipped += 1;
    } else if (job.conclusion === "cancelled") {
      cancelled += 1;
    } else {
      other += 1;
    }
    const hasTests =
      job.tests_passed !== null &&
      job.tests_passed !== undefined &&
      job.tests_total !== null &&
      job.tests_total !== undefined &&
      Number.isFinite(Number(job.tests_passed)) &&
      Number.isFinite(Number(job.tests_total));
    if (hasTests) {
      testsPassed += Number(job.tests_passed);
      testsTotal += Number(job.tests_total);
      testsKnownJobs += 1;
    } else if (TEST_JOB_KINDS.has(job.kind)) {
      testsUnknownJobs += 1;
    }
  }
  return {
    total: list.length,
    passed,
    failed,
    skipped,
    cancelled,
    skipCncl: skipped + cancelled,
    other,
    running,
    testsPassed,
    testsTotal,
    testsKnown: testsKnownJobs > 0,
    testsKnownJobs,
    testsUnknownJobs,
  };
}

function blockSingleRun(block, run) {
  if (!block || typeof block !== "object") return false;
  const blockRuns = Array.isArray(block.runs)
    ? block.runs.filter(Boolean).filter(isScheduleRun)
    : [];
  const count =
    blockRuns.length ||
    (Number.isFinite(Number(block.run_count)) ? Number(block.run_count) : 0);
  if (count !== 1) return false;
  if (blockRuns.length === 0) return true;
  return blockRuns.some((item) => String(item.run_id) === String(run.run_id));
}

/**
 * Metrics for one RunRecord: job counts and parsed test counts from its
 * embedded jobs. When a RunRecord carries no jobs (older/partial payloads) but
 * the day/line block covers exactly this one run, the block's daily totals are
 * used as a fallback; otherwise job/test counts stay unknown (`—`), never 0.
 */
export function runMetrics(run, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const record = run && typeof run === "object" ? run : {};
  const isBuild = Boolean(opts.isBuild);
  const block = opts.block && typeof opts.block === "object" ? opts.block : null;
  const jobs = Array.isArray(record.jobs) ? record.jobs.filter(Boolean) : [];
  let jobsKnown = false;
  let jobsPassed = 0;
  let jobsFailed = 0;
  let jobsSkipCncl = 0;
  let jobsOther = 0;
  let jobsTotal = 0;
  let testsKnown = false;
  let testsPassed = null;
  let testsTotal = null;
  let testsKnownJobs = 0;
  let testsUnknownJobs = 0;
  let fromFallback = false;

  if (jobs.length > 0) {
    const counts = summarizeJobs(jobs);
    jobsKnown = counts.total > 0;
    jobsPassed = counts.passed;
    jobsFailed = counts.failed;
    jobsSkipCncl = counts.skipCncl;
    jobsOther = counts.other + counts.running;
    jobsTotal = counts.total;
    if (!isBuild) {
      testsKnownJobs = counts.testsKnownJobs;
      testsUnknownJobs = counts.testsUnknownJobs;
      if (counts.testsKnown) {
        testsKnown = true;
        testsPassed = counts.testsPassed;
        testsTotal = counts.testsTotal;
      }
    }
  } else if (block && blockSingleRun(block, record)) {
    fromFallback = true;
    const total = toCount(block.jobs_total);
    jobsKnown = total > 0;
    jobsTotal = total;
    jobsPassed = toCount(block.jobs_passed);
    jobsFailed = toCount(block.jobs_failed);
    jobsSkipCncl = toCount(block.jobs_skipped);
    jobsOther = Math.max(0, total - jobsPassed - jobsFailed - jobsSkipCncl);
    if (!isBuild) {
      testsUnknownJobs = toCount(block.tests_unknown_jobs);
      const knownJobs = toNumberOrNull(block.tests_known_jobs);
      const passed = toNumberOrNull(block.tests_passed);
      const tests = toNumberOrNull(block.tests_total);
      if (knownJobs !== null && knownJobs > 0 && passed !== null && tests !== null) {
        testsKnown = true;
        testsPassed = passed;
        testsTotal = tests;
        testsKnownJobs = knownJobs;
      }
    }
  }

  if (isBuild) {
    testsKnown = false;
    testsPassed = null;
    testsTotal = null;
    testsKnownJobs = 0;
    testsUnknownJobs = 0;
  }

  return {
    isBuild,
    fromFallback,
    jobsKnown,
    jobsPassed,
    jobsFailed,
    jobsSkipCncl,
    jobsOther,
    jobsTotal,
    testsKnown,
    testsPassed,
    testsTotal,
    testsKnownJobs,
    testsUnknownJobs,
  };
}

/**
 * Pass-rate state for one run, using the contract's run-based definition:
 * completed valid scheduled runs, passed / (passed + failed). A single run is
 * therefore 100.0% when it succeeded and 0.0% when it failed; in-progress runs
 * show `running`, invalid runs and cancelled/other runs show `—` (excluded).
 */
export function runPass(run) {
  const record = run && typeof run === "object" ? run : {};
  const ongoing = Boolean(
    record.ongoing || (record.status && record.status !== "completed"),
  );
  if (ongoing) {
    return {
      state: "running",
      value: "running",
      tone: "running",
      strongClass: "",
      textClass: "text-warning",
      sub: "still running",
      title: "Run is still in progress; its pass rate is shown once it finishes.",
    };
  }
  if (record.valid === false) {
    return {
      state: "invalid",
      value: DASH,
      tone: "",
      strongClass: "text-muted",
      textClass: "text-muted",
      sub: "not a valid run",
      title:
        "This scheduled run is not a valid run (it did not really run tests/builds), so it is excluded from pass rates.",
    };
  }
  if (record.conclusion === "success") {
    return {
      state: "good",
      value: "100.0%",
      tone: "good",
      strongClass: "text-success",
      textClass: "text-success",
      sub: "1/1 run",
      title: "Run success rate: completed valid scheduled runs, passed / (passed + failed).",
    };
  }
  if (FAIL_CONCLUSIONS.has(record.conclusion)) {
    return {
      state: "bad",
      value: "0.0%",
      tone: "bad",
      strongClass: "text-danger",
      textClass: "text-danger",
      sub: "0/1 run",
      title: "Run success rate: completed valid scheduled runs, passed / (passed + failed).",
    };
  }
  return {
    state: "excluded",
    value: DASH,
    tone: "",
    strongClass: "text-muted",
    textClass: "text-muted",
    sub: "excluded run",
    title: "Cancelled/other runs are excluded from the pass-rate denominator.",
  };
}

/**
 * Duration for one run. Completed runs use `duration_minutes`; in-progress
 * runs are timed against the clock from `run_started_at` (like AMD); invalid
 * runs have no duration (`—`).
 */
export function runDurationMinutes(run, now) {
  const record = run && typeof run === "object" ? run : {};
  const current = typeof now === "number" && Number.isFinite(now) ? now : Date.now();
  const ongoing = Boolean(
    record.ongoing || (record.status && record.status !== "completed"),
  );
  if (ongoing) {
    const startedRaw = record.run_started_at || record.created_at || "";
    const started = Date.parse(startedRaw);
    const minutes = Number.isFinite(started)
      ? Math.max(0, (current - started) / 60000)
      : null;
    return {
      running: true,
      known: minutes !== null,
      minutes,
      title:
        minutes !== null
          ? `Started ${formatTimestamp(startedRaw)}; elapsed, still running as of the last refresh.`
          : "Still running; elapsed time is unknown.",
    };
  }
  if (record.valid === false) {
    return {
      running: false,
      known: false,
      minutes: null,
      title: "Not a valid run; its duration is excluded.",
    };
  }
  const minutes = toNumberOrNull(record.duration_minutes);
  const known = minutes !== null && minutes >= 0;
  const bits = [];
  if (known) bits.push(`Total duration ${formatDuration(minutes)}`);
  const startedRaw = record.started_at || record.run_started_at;
  if (startedRaw) bits.push(`Started ${formatTimestamp(startedRaw)}`);
  const finishedRaw = record.completed_at || record.updated_at;
  if (finishedRaw) bits.push(`Finished ${formatTimestamp(finishedRaw)}`);
  return {
    running: false,
    known,
    minutes: known ? minutes : null,
    title: bits.join("\n") || "Run duration is unknown.",
  };
}

/**
 * Median completed run duration per line over the window (>=3 runs), the
 * baseline a slow run is called slow against. Mirrors AMD's `slowFactor`.
 */
export function medianDurations(status) {
  const byLine = {};
  for (const run of runsForSelection(status, "")) {
    if (!run || !isScheduleRun(run)) continue;
    if (run.valid !== true) continue;
    if (run.status && run.status !== "completed") continue;
    const minutes = toNumberOrNull(run.duration_minutes);
    if (minutes === null || minutes < 0) continue;
    (byLine[run.lineId] = byLine[run.lineId] || []).push(minutes);
  }
  const medians = {};
  for (const [lineId, values] of Object.entries(byLine)) {
    if (values.length < 3) continue;
    values.sort((a, b) => a - b);
    const mid = Math.floor(values.length / 2);
    medians[lineId] =
      values.length % 2 ? values[mid] : (values[mid - 1] + values[mid]) / 2;
  }
  return medians;
}

/** A run is "slow" at 2x the line's median duration or more (AMD's factor). */
export function slowFactor(median, minutes) {
  if (!Number.isFinite(median) || median <= 0) return null;
  if (!Number.isFinite(minutes) || minutes < median * 2) return null;
  return minutes / median;
}

/* --- overview rows ---------------------------------------------------------- */

function coverageOf(block) {
  return block && block.slot_coverage && typeof block.slot_coverage === "object"
    ? block.slot_coverage
    : null;
}

function slotTimeText(slot) {
  if (!slot || typeof slot !== "object") return "";
  const when = formatTimestamp(slot.scheduled_at);
  if (when !== DASH) return when;
  return slot.local_date ? String(slot.local_date) : "";
}

function slotsText(coverage, key) {
  const slots = coverage && Array.isArray(coverage[key]) ? coverage[key].filter(Boolean) : [];
  return slots.map(slotTimeText).filter(Boolean).join(", ");
}

/**
 * Plain overview row descriptors for the Daily Run Overview, in display order
 * (Beijing/Asia/Shanghai date descending, then line order, then newest run
 * first). One descriptor per scheduled run; the row date is the run's local
 * day from `created_at` (UTC+8), matching the Asia/Shanghai report/issue dates.
 * Dates with no run get a placeholder row when slot coverage says a slot was
 * missed or is still pending; a placeholder's date is its slot's local date
 * (`local_date`, else scheduled_at in UTC+8, else the entry date). Slot
 * coverage from the day/line block is attached to the first row of that
 * date/line.
 */
export function overviewRows(status, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const selectedLine = opts.selectedLine ? String(opts.selectedLine) : "";
  const selectedRunId =
    opts.selectedRunId === null || opts.selectedRunId === undefined
      ? ""
      : String(opts.selectedRunId);
  const medians = opts.medians && typeof opts.medians === "object" ? opts.medians : {};
  const now = typeof opts.now === "number" && Number.isFinite(opts.now) ? opts.now : Date.now();
  const search = typeof opts.search === "string" ? opts.search : "";
  const runStatus = opts.status ? String(opts.status) : "all";
  const filtering = runFiltersActive({ search, status: runStatus });
  const configured = lineOrder(status);
  const selectedLines = selectedLine
    ? configured.includes(selectedLine)
      ? [selectedLine]
      : [selectedLine]
    : configured;
  const rows = [];
  for (const day of orderedDailyDesc(status)) {
    const date = day && day.date ? String(day.date) : "";
    if (!date) continue;
    const blocks = day && day.workflows && typeof day.workflows === "object" ? day.workflows : {};
    for (const lineId of selectedLines) {
      const block = blocks[lineId] && typeof blocks[lineId] === "object" ? blocks[lineId] : null;
      if (!block) continue;
      const meta = workflowMeta(lineId, status);
      const workflowUrl = safeUrl(meta.workflow && meta.workflow.html_url);
      const runs = (Array.isArray(block.runs) ? block.runs.filter(Boolean) : [])
        .filter(isScheduleRun)
        .map((run) => ({
          ...run,
          date: runLocalDate(run) || date,
          sourceDate: date,
          lineId,
        }))
        .filter((run) => runMatchesFilters(status, run, { search, status: runStatus }))
        .sort(compareRunsDesc);
      const coverage = coverageOf(block);
      const missed = coverage ? toCount(coverage.missed) : 0;
      const pending = coverage ? toCount(coverage.pending) : 0;
      const missedDetails = coverage ? slotsText(coverage, "missed_slots") : "";
      const pendingDetails = coverage ? slotsText(coverage, "pending_slots") : "";
      const pendingSlotAt =
        coverage && Array.isArray(coverage.pending_slots) && coverage.pending_slots[0]
          ? coverage.pending_slots[0]
          : null;
      const missedSlotAt =
        coverage && Array.isArray(coverage.missed_slots) && coverage.missed_slots[0]
          ? coverage.missed_slots[0]
          : null;
      const slotLocalDay = (slot) => {
        if (!slot) return "";
        if (/^\d{4}-\d{2}-\d{2}$/.test(String(slot.local_date || ""))) {
          return String(slot.local_date);
        }
        return slot.scheduled_at ? shanghaiDateOf(slot.scheduled_at) : "";
      };
      const missedLocalDay = missedSlotAt ? slotLocalDay(missedSlotAt) : "";
      const pendingLocalDay = pendingSlotAt ? slotLocalDay(pendingSlotAt) : "";
      if (runs.length > 0) {
        runs.forEach((run, index) => {
          rows.push({
            kind: "run",
            date: runLocalDate(run) || date,
            sourceDate: date,
            lineId,
            label: meta.label,
            isBuild: meta.isBuild,
            workflowUrl,
            run,
            block,
            metrics: runMetrics(run, { block, isBuild: meta.isBuild }),
            pass: runPass(run),
            duration: runDurationMinutes(run, now),
            median: Number.isFinite(medians[lineId]) ? medians[lineId] : null,
            selected: selectedRunId !== "" && String(run.run_id) === selectedRunId,
            missed: index === 0 ? missed : 0,
            missedDetails: index === 0 ? missedDetails : "",
            pending: index === 0 ? pending : 0,
            pendingDetails: index === 0 ? pendingDetails : "",
            pendingSlotAt: index === 0 ? pendingSlotAt : null,
          });
        });
      } else if (!filtering && missed > 0) {
        rows.push({
          kind: "placeholder",
          reason: "missed",
          date: missedLocalDay || date,
          lineId,
          label: meta.label,
          isBuild: meta.isBuild,
          workflowUrl,
          block,
          missed,
          missedDetails,
          pending,
          pendingDetails,
          pendingSlotAt,
        });
      } else if (!filtering && pending > 0) {
        rows.push({
          kind: "placeholder",
          reason: "scheduled",
          date: pendingLocalDay || date,
          lineId,
          label: meta.label,
          isBuild: meta.isBuild,
          workflowUrl,
          block,
          missed: 0,
          missedDetails: "",
          pending,
          pendingDetails,
          pendingSlotAt,
        });
      }
    }
  }
  const lineRank = (lineId) => {
    const index = configured.indexOf(lineId);
    return index === -1 ? configured.length : index;
  };
  rows.sort((left, right) => {
    const dateDiff = String(right.date || "").localeCompare(String(left.date || ""));
    if (dateDiff !== 0) return dateDiff;
    const lineDiff = lineRank(left.lineId) - lineRank(right.lineId);
    if (lineDiff !== 0) return lineDiff;
    if (left.kind === "run" && right.kind === "run") return compareRunsDesc(left.run, right.run);
    if (left.kind === "run") return -1;
    if (right.kind === "run") return 1;
    return 0;
  });
  return rows;
}

function missedBadgeHtml(count, details) {
  if (!(count > 0)) return "";
  const title = `Missed slots: ${count}${details ? ` (${details})` : ""}`;
  return `<span class="badge badge--missed" title="${escapeHtml(title)}">Missed slots: ${count}</span>`;
}

function pendingBadgeHtml(count, details) {
  if (!(count > 0)) return "";
  const title = `Pending slots: ${count}${details ? ` (${details})` : ""}`;
  return `<span class="badge badge--pending" title="${escapeHtml(title)}">${escapeHtml(formatCountWord(count, "slot"))} pending</span>`;
}

function jobsCellTitle(metrics) {
  if (metrics.jobsKnown) {
    const bits = [
      `${metrics.jobsPassed} passed`,
      `${metrics.jobsFailed} failed`,
      `${metrics.jobsSkipCncl} skipped/cancelled`,
    ];
    if (metrics.jobsOther > 0) bits.push(`${metrics.jobsOther} other`);
    return `${bits.join(", ")} of ${metrics.jobsTotal} jobs in this run.`;
  }
  return "Job list was not fetched; job counts are unknown and shown as —.";
}

function testsCellTitle(metrics) {
  if (metrics.isBuild) return "Build line: build and merge jobs have no test counts.";
  if (metrics.testsKnown) {
    const unknown =
      metrics.testsUnknownJobs > 0
        ? ` ${formatCountWord(metrics.testsUnknownJobs, "test job")} without parsed counts.`
        : "";
    return `Sum of parsed Test Summary counts across test jobs in this run.${unknown}`;
  }
  return "Test counts are unavailable (log missing or unparsed) and are never shown as 0.";
}

function renderRunRowCells(row, dateCell) {
  const run = row.run;
  const runId = run && run.run_id !== null && run.run_id !== undefined ? String(run.run_id) : "";
  const number = runNumberText(run);
  const label = row.label;
  const runUrl = safeUrl(run && run.html_url);
  const link = runUrl
    ? `<a class="run-link" href="${escapeHtml(runUrl)}" target="_blank" rel="noopener" data-no-select title="Open run on GitHub">#${escapeHtml(number)}</a>`
    : `#${escapeHtml(number)}`;
  const runStatus = `<span class="run-status" title="${escapeHtml(`Run ${runStatusText(run)} \u00b7 created ${formatTimestamp(run && run.created_at)}`)}">${runStatusIcon(run)} ${link}</span>`;
  const buildTag = row.isBuild
    ? ' <span class="badge bg-info-subtle text-info-emphasis fw-normal image-build-tag">Image build</span>'
    : "";
  const missedBadge = missedBadgeHtml(row.missed, row.missedDetails);
  const pendingBadge = pendingBadgeHtml(row.pending, row.pendingDetails);

  const metrics = row.metrics;
  const jobsText = metrics.jobsKnown
    ? `<span class="text-success">${metrics.jobsPassed}</span><span class="text-muted">/${metrics.jobsTotal}</span>`
    : DASH;
  const failedText = metrics.jobsKnown
    ? metrics.jobsFailed > 0
      ? `<span class="text-danger fw-bold">${metrics.jobsFailed}</span>`
      : '<span class="text-muted">0</span>'
    : DASH;
  const skipText = metrics.jobsKnown
    ? `<span class="text-muted">${metrics.jobsSkipCncl}</span>`
    : DASH;
  const testsText = metrics.testsKnown
    ? `<span class="text-success">${metrics.testsPassed}</span><span class="text-muted">/${metrics.testsTotal}</span>`
    : DASH;

  let passText;
  if (row.pass.state === "running") {
    passText = '<span class="badge status-badge running">running</span>';
  } else if (row.pass.state === "good" || row.pass.state === "bad") {
    passText = `<strong class="${PASS_RATE_TEXT_CLASSES[row.pass.state]}">${escapeHtml(row.pass.value)}</strong>`;
  } else {
    passText = `<span class="text-muted">${DASH}</span>`;
  }

  let durationText = DASH;
  if (row.duration.known) {
    const factor = row.duration.running
      ? null
      : slowFactor(row.median, row.duration.minutes);
    const durationClass = row.duration.running
      ? "text-primary"
      : factor
        ? "text-warning-emphasis fw-semibold"
        : "text-muted";
    const icon = row.duration.running
      ? ' <i class="bi bi-hourglass-split"></i>'
      : factor
        ? ' <i class="bi bi-clock-history"></i>'
        : "";
    const titleBits = [row.duration.title];
    if (factor) {
      titleBits.push(
        `${factor.toFixed(1)}\u00d7 the ${formatDuration(row.median)} median of this window`,
      );
    }
    durationText = `<span class="${durationClass}" title="${escapeHtml(titleBits.join("\n"))}">${escapeHtml(formatDuration(row.duration.minutes))}${icon}</span>`;
  }

  const rowClasses = ["run-row"];
  if (row.selected) rowClasses.push("selected");
  if (run && run.valid === false) rowClasses.push("run-row--invalid");
  const runTitle = `${label} \u00b7 run #${number} \u00b7 ${runStatusText(run)} \u00b7 ${row.date}`;
  return `<tr class="${rowClasses.join(" ")}" data-run-id="${escapeHtml(runId)}" data-run-number="${escapeHtml(number)}" data-line-id="${escapeHtml(row.lineId)}" data-date="${escapeHtml(row.date)}" data-valid="${run && run.valid === false ? "false" : "true"}" tabindex="0" title="${escapeHtml(runTitle)}">
        ${dateCell}
        <td class="overview-workflow">${escapeHtml(label)}${buildTag} ${missedBadge} ${pendingBadge}</td>
        <td class="text-center" title="${escapeHtml(jobsCellTitle(metrics))}">${jobsText}</td>
        <td class="text-center" title="${escapeHtml(jobsCellTitle(metrics))}">${failedText}</td>
        <td class="text-center" title="${escapeHtml(jobsCellTitle(metrics))}">${skipText}</td>
        <td class="text-center" title="${escapeHtml(testsCellTitle(metrics))}">${testsText}</td>
        <td class="text-center" title="${escapeHtml(row.pass.title)}">${passText}</td>
        <td class="text-center duration-cell">${durationText}</td>
        <td class="text-center run-cell">${runStatus}</td>
      </tr>`;
}

function renderPlaceholderRow(row, dateCell) {
  const buildTag = row.isBuild
    ? ' <span class="badge bg-info-subtle text-info-emphasis fw-normal image-build-tag">Image build</span>'
    : "";
  let statusHtml;
  if (row.reason === "missed") {
    const details = row.missedDetails
      ? ` <span class="text-muted small">(${escapeHtml(row.missedDetails)})</span>`
      : "";
    statusHtml = `${missedBadgeHtml(row.missed, row.missedDetails)}${details}`;
  } else {
    const next =
      row.pendingSlotAt && row.pendingSlotAt.scheduled_at
        ? `next slot ${formatTimestamp(row.pendingSlotAt.scheduled_at)}`
        : row.pendingDetails
          ? `pending ${row.pendingDetails}`
          : "";
    statusHtml = `<span class="badge status-badge scheduled">Scheduled</span>${next ? ` <span class="text-muted small">${escapeHtml(next)}</span>` : ""}`;
  }
  const pendingExtra =
    row.reason === "missed" && row.pending > 0
      ? ` ${pendingBadgeHtml(row.pending, row.pendingDetails)}`
      : "";
  const dashes = `<td class="text-center"><span class="text-muted">${DASH}</span></td>`;
  let runCell = `<span class="text-muted">${DASH}</span>`;
  if (row.reason === "scheduled" && row.workflowUrl) {
    runCell = `<a class="run-link" href="${escapeHtml(row.workflowUrl)}" target="_blank" rel="noopener" title="Open this workflow's runs on GitHub"><small>runs</small></a>`;
  }
  return `<tr class="run-row run-row--placeholder" data-line-id="${escapeHtml(row.lineId)}" data-date="${escapeHtml(row.date)}" data-placeholder="${escapeHtml(row.reason)}">
        ${dateCell}
        <td class="overview-workflow">${escapeHtml(row.label)}${buildTag} ${statusHtml}${pendingExtra}</td>
        ${dashes}
        ${dashes}
        ${dashes}
        ${dashes}
        ${dashes}
        ${dashes}
        <td class="text-center run-cell">${runCell}</td>
      </tr>`;
}

function reportDateBadges(date, rows, reportDates) {
  // Rows are already grouped by Beijing/Asia/Shanghai day, so the overview date
  // cell and the report date are the same local day. Only a date with a run
  // can link to its report; placeholder-only dates keep the pending icon.
  const hasRun = rows.some((row) => row.date === date && row.kind === "run");
  if (hasRun && reportDates.has(date)) {
    return `<a class="report-date-badge has-report" href="#reportCard" data-report-date="${escapeHtml(date)}" title="${escapeHtml(`Open the ${date} (Asia/Shanghai, UTC+8) CI Monitor daily report`)}" aria-label="${escapeHtml(`Open the ${date} (Asia/Shanghai, UTC+8) CI Monitor daily report`)}"><i class="bi bi-journal-text"></i></a>`;
  }
  return '<span class="report-date-badge is-pending" title="CI Monitor daily report pending — no published report for this date" aria-label="CI Monitor daily report pending"><i class="bi bi-journal-text"></i></span>';
}

/**
 * Render the tbody rows of the Daily Run Overview (AMD columns: Date,
 * Workflow, Jobs Passed, Failed, Skip/Cncl, Tests Passed, Pass Rate,
 * Duration, Run). Rows are grouped by each run's Beijing/Asia/Shanghai day
 * (from `created_at`, UTC+8) with a rowspan date cell labelled CST; each run
 * row carries `data-run-id`/`data-line-id`/`data-date`/`data-valid` and
 * `tabindex="0"` for row selection. Selected runs get the `selected` class.
 * The Run column holds the status icon + `#run_number` link (AMD's ninth
 * column); Scheduled rows link `runs` to the workflow. Date cells carry a CI
 * Monitor report icon: `options.reportDates` links a local date cell with runs
 * to its published report (`data-report-date`), while dates without a run or
 * report keep the honest pending icon.
 */
export function renderDailyOverviewRows(status, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const rows = overviewRows(status, opts);
  if (rows.length === 0) {
    const selectedLine = opts.selectedLine ? String(opts.selectedLine) : "";
    const scopedRuns = runsForSelection(status, selectedLine).length;
    const filtering = runFiltersActive({ search: opts.search, status: opts.status });
    let message = "No scheduled runs found.";
    if (scopedRuns === 0) {
      message = selectedLine
        ? "No scheduled runs for the selected line in this window yet."
        : "No scheduled runs found.";
    } else if (filtering) {
      message = "No runs match the current search / status filters.";
    }
    return `<tr><td colspan="9" class="text-center text-muted py-3">${escapeHtml(message)}</td></tr>`;
  }
  const reportDates = new Set(
    Array.isArray(opts.reportDates)
      ? opts.reportDates.filter((date) => /^\d{4}-\d{2}-\d{2}$/.test(String(date)))
      : [],
  );
  const perDate = new Map();
  for (const row of rows) perDate.set(row.date, (perDate.get(row.date) || 0) + 1);
  const seenDates = new Set();
  const html = rows.map((row) => {
    let dateCell = "";
    if (!seenDates.has(row.date)) {
      seenDates.add(row.date);
      const span = perDate.get(row.date) || 1;
      const dateReportBadges = reportDateBadges(row.date, rows, reportDates);
      dateCell = `<td rowspan="${span}" class="overview-date"><time datetime="${escapeHtml(row.date)}" title="${escapeHtml(`${row.date} (Asia/Shanghai, UTC+8)`)}"><strong>${escapeHtml(formatDateShort(row.date))}</strong> <span class="text-muted">${escapeHtml(formatWeekday(row.date))}</span> <span class="text-muted small">CST</span></time> ${dateReportBadges}</td>`;
    }
    if (row.kind === "run") return renderRunRowCells(row, dateCell);
    return renderPlaceholderRow(row, dateCell);
  });
  return html.join("\n");
}

/* --- selected-run KPIs ------------------------------------------------------ */

function kpiEmptyCells() {
  const labels = ["Jobs Passed", "Failed", "Skip/Cncl", "Tests Passed", "Pass Rate", "Total Duration"];
  const keys = ["jobs-passed", "failed", "skip-cncl", "tests-passed", "pass-rate", "duration"];
  return keys.map((key, index) => ({
    key,
    label: labels[index],
    value: DASH,
    valueHtml: `<span class="text-muted">${DASH}</span>`,
    strongClass: "",
    sub: "",
    tone: "",
    title: "",
  }));
}

/**
 * Plain KPI data for the selected run (six cards): Jobs Passed, Failed,
 * Skip/Cncl, Tests Passed, Pass Rate/Build Rate, Total Duration. Returns the
 * six `—` cards when no run is selected.
 */
export function runKpiData(run, options = {}) {
  if (!run || typeof run !== "object") return kpiEmptyCells();
  const opts = options && typeof options === "object" ? options : {};
  const isBuild = Boolean(opts.isBuild);
  const metrics = runMetrics(run, { block: opts.block, isBuild });
  const pass = runPass(run);
  const duration = runDurationMinutes(run, opts.now);
  const median = Number.isFinite(opts.median) ? opts.median : null;

  const jobsKnown = metrics.jobsKnown;
  const jobsTitle = jobsCellTitle(metrics);
  const jobsPassed = {
    key: "jobs-passed",
    label: "Jobs Passed",
    value: jobsKnown ? `${metrics.jobsPassed}/${metrics.jobsTotal}` : DASH,
    valueHtml: jobsKnown
      ? `<span class="text-success">${metrics.jobsPassed}</span><span class="text-muted fs-6">/${metrics.jobsTotal}</span>`
      : `<span class="text-muted">${DASH}</span>`,
    strongClass: "",
    sub: jobsKnown ? formatCountWord(metrics.jobsTotal, "job") : "job list unavailable",
    tone: "",
    title: jobsTitle,
  };
  const failed = {
    key: "failed",
    label: "Failed",
    value: jobsKnown ? String(metrics.jobsFailed) : DASH,
    valueHtml: jobsKnown ? String(metrics.jobsFailed) : DASH,
    strongClass: jobsKnown ? "text-danger" : "text-muted",
    sub: jobsKnown ? (metrics.jobsFailed === 0 ? "none" : "failed") : "job list unavailable",
    tone: jobsKnown ? "bad" : "muted",
    title: jobsTitle,
  };
  const skipCncl = {
    key: "skip-cncl",
    label: "Skip/Cncl",
    value: jobsKnown ? String(metrics.jobsSkipCncl) : DASH,
    valueHtml: jobsKnown ? String(metrics.jobsSkipCncl) : DASH,
    strongClass: jobsKnown ? "text-secondary" : "text-muted",
    sub: jobsKnown ? "skipped/cancelled" : "job list unavailable",
    tone: "",
    title: jobsKnown
      ? `${metrics.jobsSkipCncl} skipped or cancelled job${metrics.jobsSkipCncl === 1 ? "" : "s"} in this run.`
      : jobsTitle,
  };
  const testsSub = isBuild
    ? "build line \u2014 no tests"
    : metrics.testsKnown
      ? metrics.testsUnknownJobs > 0
        ? `${formatCountWord(metrics.testsUnknownJobs, "job")} unknown`
        : "parsed from logs"
      : "no parsed counts";
  const testsPassed = {
    key: "tests-passed",
    label: "Tests Passed",
    value: metrics.testsKnown ? `${metrics.testsPassed}/${metrics.testsTotal}` : DASH,
    valueHtml: metrics.testsKnown
      ? `<span class="text-success">${metrics.testsPassed}</span><span class="text-muted fs-6">/${metrics.testsTotal}</span>`
      : `<span class="text-muted">${DASH}</span>`,
    strongClass: "",
    sub: testsSub,
    tone: "",
    title: testsCellTitle(metrics),
  };
  const passRate = {
    key: "pass-rate",
    label: isBuild ? "Build Rate" : "Pass Rate",
    value: pass.value,
    valueHtml:
      pass.state === "running"
        ? `<span class="text-warning">running</span>`
        : pass.state === "good" || pass.state === "bad"
          ? escapeHtml(pass.value)
          : `<span class="text-muted">${DASH}</span>`,
    strongClass: pass.state === "running" ? "" : pass.strongClass,
    sub: pass.sub,
    tone: pass.tone,
    title: pass.title,
  };
  const factor = duration.running ? null : slowFactor(median, duration.minutes);
  let durationSub = "no run duration";
  if (duration.running) durationSub = "elapsed, still running";
  else if (duration.known && factor) durationSub = `${factor.toFixed(1)}\u00d7 the ${formatDuration(median)} median`;
  else if (duration.known) durationSub = "run duration";
  let durationStrong = duration.known ? "" : "text-muted";
  if (duration.running) durationStrong = "text-warning";
  else if (factor) durationStrong = "text-warning-emphasis";
  const durationCard = {
    key: "duration",
    label: "Total Duration",
    value: duration.known ? formatDuration(duration.minutes) : DASH,
    valueHtml: duration.known ? escapeHtml(formatDuration(duration.minutes)) : DASH,
    strongClass: durationStrong,
    sub: durationSub,
    tone: duration.running ? "running" : factor ? "warn" : duration.known ? "" : "muted",
    title: duration.title,
  };
  return [jobsPassed, failed, skipCncl, testsPassed, passRate, durationCard];
}

/** Render the six KPI cards for the selected run into the overview header. */
export function renderRunKpis(run, options = {}) {
  const cards = runKpiData(run, options);
  return cards
    .map((card) => {
      const strongClass = card.strongClass ? ` ${card.strongClass}` : "";
      const title = card.title ? ` title="${escapeHtml(card.title)}"` : "";
      const sub = card.sub
        ? `<div class="text-muted kpi-sub">${escapeHtml(card.sub)}</div>`
        : "";
      return `<div class="col"><div class="border rounded p-2 bg-light h-100 text-center" data-kpi="${escapeHtml(card.key)}"${title}><div class="text-muted small">${escapeHtml(card.label)}</div><strong class="fs-4${strongClass}">${card.valueHtml}</strong>${sub}</div></div>`;
    })
    .join("");
}

/* --- job table -------------------------------------------------------------- */

const GATE_JOB_RE = /finish|wait-for-|check-all/i;

/** AMD treats failed gate-ish jobs as "gate" in Cause PR; the CI monitor skips them. */
function isGateJob(job) {
  return job.kind === "gate" || GATE_JOB_RE.test(String(job.name || ""));
}

function renderJobDetails(job, isFailed) {
  if (BUILD_JOB_KINDS.has(job.kind)) return "";
  const failedFiles = Array.isArray(job.failed_files) ? job.failed_files.filter(Boolean) : [];
  const tests = Array.isArray(job.tests) ? job.tests.filter(Boolean) : [];
  const warnings = Array.isArray(job.parse_warnings)
    ? job.parse_warnings.filter(Boolean)
    : [];
  const testsKnown =
    job.tests_passed !== null &&
    job.tests_passed !== undefined &&
    job.tests_total !== null &&
    job.tests_total !== undefined;
  if (failedFiles.length === 0 && tests.length === 0 && warnings.length === 0) {
    // NPU's tests/files data has no AMD column; fold the counts and log status
    // into the Job Name cell so nothing is lost while the table keeps AMD's columns.
    if (testsKnown) {
      return `<span class="job-name__tests"><span class="text-success">${escapeHtml(job.tests_passed)}</span><span class="text-muted">/${escapeHtml(job.tests_total)}</span> tests</span>`;
    }
    if (job.log_available === false) {
      return '<span class="job-files__hint">log unavailable</span>';
    }
    if (job.log_available === true && job.log_parsed === false) {
      return '<span class="job-files__hint">log fetched; no Test Summary/TIMINGS</span>';
    }
    return "";
  }

  const sections = [];
  if (failedFiles.length > 0) {
    const items = failedFiles
      .map((failed) => {
        const flags = [];
        if (failed.exit_code !== null && failed.exit_code !== undefined) {
          flags.push(`<span class="exit-code">exit code ${escapeHtml(failed.exit_code)}</span>`);
        }
        if (failed.timeout_seconds !== null && failed.timeout_seconds !== undefined) {
          flags.push(`<span class="exit-code">timeout ${escapeHtml(failed.timeout_seconds)}s</span>`);
        }
        return `<li><span class="failed-file">${escapeHtml(failed.file)}</span><span class="job-files__flags">${flags.join(" ") || '<span class="text-muted">no exit code</span>'}</span></li>`;
      })
      .join("");
    sections.push(
      `<div class="job-files__section"><span class="job-files__heading">Failed files (${failedFiles.length})</span><ul class="file-list file-list--failed">${items}</ul></div>`,
    );
  }
  if (tests.length > 0) {
    const items = tests
      .map((test) => {
        const elapsed =
          test.elapsed !== null && test.elapsed !== undefined
            ? ` \u00b7 ${escapeHtml(formatElapsed(test.elapsed))}`
            : "";
        return `<li><span class="${test.passed ? "" : "failed-file"}">${escapeHtml(test.file)}</span><span class="job-files__flags"><span class="text-muted">${test.passed ? "passed" : "failed"}</span>${elapsed}</span></li>`;
      })
      .join("");
    sections.push(
      `<div class="job-files__section"><span class="job-files__heading">Test files (${tests.length})</span><ul class="file-list">${items}</ul></div>`,
    );
  }
  if (warnings.length > 0) {
    const items = warnings.map((warning) => `<li>${escapeHtml(warning)}</li>`).join("");
    sections.push(
      `<div class="job-files__section"><span class="job-files__heading">Parse warnings (${warnings.length})</span><ul class="parse-warnings">${items}</ul></div>`,
    );
  }
  const summaryBits = [];
  summaryBits.push(testsKnown ? `${job.tests_passed}/${job.tests_total} tests` : `tests ${DASH}`);
  if (failedFiles.length > 0) summaryBits.push(formatCountWord(failedFiles.length, "failed file"));
  if (tests.length > 0) summaryBits.push(formatCountWord(tests.length, "test file"));
  if (warnings.length > 0) summaryBits.push(formatCountWord(warnings.length, "warning"));
  const failedClass = failedFiles.length > 0 || isFailed ? " job-files__details--failed" : "";
  return `<div class="job-files"><details class="job-files__details${failedClass}"><summary>${escapeHtml(summaryBits.join(" \u00b7 "))}</summary>${sections.join("")}</details></div>`;
}

function renderJobLinks(job) {
  const links = [];
  const htmlUrl = safeUrl(job.html_url);
  if (htmlUrl) {
    links.push(
      `<a class="run-link" href="${escapeHtml(htmlUrl)}" target="_blank" rel="noopener" title="Open job log on GitHub"><i class="bi bi-box-arrow-up-right"></i></a>`,
    );
  }
  const logUrl = safeUrl(job.log_url);
  if (logUrl && logUrl !== htmlUrl) {
    links.push(
      `<a class="run-link" href="${escapeHtml(logUrl)}" target="_blank" rel="noopener" title="Open raw log"><i class="bi bi-box-arrow-up-right"></i></a>`,
    );
  }
  if (links.length === 0) return `<span class="text-muted">${DASH}</span>`;
  return links.join(" ");
}

function jobMetaHtml(job, name) {
  const bits = [];
  if (job.hardware !== null && job.hardware !== undefined && job.hardware !== "") {
    bits.push(
      `<span class="meta-badge meta-badge--hw">${escapeHtml(formatHardware(job.hardware))}</span>`,
    );
  }
  if (job.conditional) {
    bits.push(
      '<span class="meta-badge meta-badge--conditional" title="Conditional job: only runs on some days">Conditional</span>',
    );
  }
  if (job.kind && job.kind !== "test") {
    bits.push(`<span class="meta-badge meta-badge--kind">${escapeHtml(job.kind)}</span>`);
  }
  const text = [];
  if (job.suite && !String(name).includes(String(job.suite))) {
    text.push(`Suite: ${job.suite}`);
  }
  if (
    job.partition !== null &&
    job.partition !== undefined &&
    !String(name).includes(`(${job.partition})`)
  ) {
    text.push(`Partition ${job.partition}`);
  }
  if (job.case) text.push(`Case: ${job.case}`);
  for (const bit of text) bits.push(`<span>${escapeHtml(bit)}</span>`);
  return bits.join(" ");
}

function jobSortOrder(job) {
  if (job.status && job.status !== "completed") return 2;
  if (FAIL_CONCLUSIONS.has(job.conclusion)) return 0;
  if (job.conclusion === "cancelled") return 1;
  if (job.conclusion === "success") return 3;
  if (job.conclusion === "skipped") return 4;
  return 5;
}

const PENDING_CAUSE_TITLE =
  "Pending — the CI Monitor report for this run's Beijing date has not loaded yet";
const PENDING_FIX_TITLE =
  "Pending — the CI Monitor report for this run's Beijing date has not loaded yet";
const NO_CAUSE_TITLE =
  "No cause PR identified for this job in the CI Monitor report";
const NO_FIX_TITLE =
  "No fix PR identified for this job in the CI Monitor report";

function renderJobRow(job, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const causeFix = typeof opts.causeFix === "function" ? opts.causeFix : null;
  const name = job.name || job.suite || `job ${job.id === null || job.id === undefined ? DASH : job.id}`;
  const isFailed = FAIL_CONCLUSIONS.has(job.conclusion);
  const info = jobStateInfo(job);
  const jobId = job.id === null || job.id === undefined ? "" : String(job.id);
  const hardware =
    job.hardware === null || job.hardware === undefined ? "" : String(job.hardware);
  const meta = jobMetaHtml(job, name);
  const details = renderJobDetails(job, isFailed);
  // The tests count / log-status hint has no AMD column; keep it inline with
  // the hardware/kind meta badges so rows stay compact. Only the expandable
  // tests/files detail block gets its own line.
  const inlineDetail =
    details && !details.startsWith('<div class="job-files">') ? details : "";
  const blockDetail = inlineDetail ? "" : details;
  const metaLine = [meta, inlineDetail].filter(Boolean).join(" ");
  const gate = isFailed && isGateJob(job);
  // AMD's Cause PR / In-flight fix are CI Monitor columns. Failed gate jobs
  // mirror AMD's "gate"; other failed jobs get cells from the AI-report
  // callback (problem/job mapping) when one is supplied; without it the cells
  // stay an honest pending dash (report index/date not loaded yet). Passing
  // rows keep the cells empty like AMD.
  let causeCell = "";
  let fixCell = "";
  if (gate) {
    causeCell =
      '<span class="text-muted small" title="Fails when a job it waits on failed; the CI monitor does not analyse it">gate</span>';
  } else if (isFailed) {
    if (causeFix) {
      const cells = causeFix(job) || {};
      causeCell =
        typeof cells.cause === "string"
          ? cells.cause
          : `<span class="text-muted" title="${escapeHtml(NO_CAUSE_TITLE)}">${DASH}</span>`;
      fixCell =
        typeof cells.fix === "string"
          ? cells.fix
          : `<span class="text-muted" title="${escapeHtml(NO_FIX_TITLE)}">${DASH}</span>`;
    } else {
      causeCell = `<span class="text-muted" title="${PENDING_CAUSE_TITLE}">${DASH}</span>`;
      fixCell = `<span class="text-muted" title="${PENDING_FIX_TITLE}">${DASH}</span>`;
    }
  }
  return `<tr class="job-row${isFailed ? " job-row-fail" : ""}" data-job-id="${escapeHtml(jobId)}" data-hardware="${escapeHtml(hardware)}" data-state="${escapeHtml(info.state)}">
        <td class="job-name"><span class="job-name__main">${escapeHtml(name)}</span>${metaLine ? `<span class="job-name__meta">${metaLine}</span>` : ""}${blockDetail}</td>
        <td class="text-center">${conclusionBadge(job)}</td>
        <td class="text-center duration-cell">${escapeHtml(formatDuration(job.duration_minutes))}</td>
        <td class="text-center">${renderJobLinks(job)}</td>
        <td>${causeCell}</td>
        <td>${fixCell}</td>
      </tr>`;
}

/**
 * Render the rows of the Test Results job table for one run detail document.
 * Columns mirror AMD: Job Name (NPU test/file details folded in), Status,
 * Duration, Log, Cause PR, In-flight fix. Rows are worst-first (failed/timed
 * out, cancelled, running, success, skipped) then by suite/partition. An
 * empty run returns a colspan=6 table row. `options.causeFix(job)` (supplied
 * by the AI-report controller) returns `{cause, fix}` HTML for failed non-gate
 * jobs; without it those cells are an honest pending dash.
 */
export function renderJobRows(runDetail, options = {}) {
  const detail = runDetail && typeof runDetail === "object" ? runDetail : {};
  const opts = options && typeof options === "object" ? options : {};
  const allJobs = Array.isArray(detail.jobs) ? detail.jobs.filter(Boolean) : [];
  if (allJobs.length === 0) {
    return '<tr class="table-empty-row"><td colspan="6" class="text-center text-muted py-4">No jobs were recorded for this run. The job list may have failed to fetch.</td></tr>';
  }
  const sorted = [...allJobs].sort((left, right) => {
    const orderDiff = jobSortOrder(left) - jobSortOrder(right);
    if (orderDiff !== 0) return orderDiff;
    const leftName = String(left.suite || left.name || "");
    const rightName = String(right.suite || right.name || "");
    const nameDiff = leftName.localeCompare(rightName);
    if (nameDiff !== 0) return nameDiff;
    return (Number(left.partition) || 0) - (Number(right.partition) || 0);
  });
  return sorted.map((job) => renderJobRow(job, opts)).join("\n      ");
}

/* --- run filters and notes -------------------------------------------------- */

function isAbnormalRow(row) {
  if (Array.isArray(row.cells)) {
    return row.cells.some((cell) => cell && ABNORMAL_MATRIX_STATES.has(cell.state));
  }
  if (row.status !== undefined || row.conclusion !== undefined) {
    return !(row.status === "completed" && row.conclusion === "success");
  }
  return Boolean(row.failed) || Boolean(row.abnormal);
}

/**
 * Filter matrix rows (the Job Status Matrix controls). `filters` may contain:
 *   - `line`: keep rows whose `line_id` equals the value (rows without a
 *     `line_id` are unaffected);
 *   - `hardware`: keep rows whose `hardware` matches (case-insensitive; null
 *     hardware rows are dropped while a hardware filter is active);
 *   - `onlyFailed`: keep abnormal rows — any fail, missing, or running cell
 *     (AMD's "Show passing jobs" off).
 */
export function applyFilters(rows, filters = {}) {
  if (!Array.isArray(rows)) return [];
  const safeFilters = filters && typeof filters === "object" ? filters : {};
  const line = safeFilters.line ? String(safeFilters.line) : "";
  const hardware = safeFilters.hardware
    ? String(safeFilters.hardware).trim().toLowerCase()
    : "";
  const onlyFailed = Boolean(safeFilters.onlyFailed);
  return rows.filter((row) => {
    if (!row || typeof row !== "object") return false;
    if (line && row.line_id !== undefined && row.line_id !== line) return false;
    if (hardware) {
      const rowHardware =
        row.hardware === null || row.hardware === undefined
          ? ""
          : String(row.hardware).trim().toLowerCase();
      if (rowHardware !== hardware) return false;
    }
    if (onlyFailed && !isAbnormalRow(row)) return false;
    return true;
  });
}

/**
 * Plain-text tooltip for the selected-jobs badge: run id, created (named
 * zone), head SHA, attempt and duration. AMD has no run-meta line, so these
 * snapshot facts ride on the badge's title instead.
 */
export function runMetaTitle(run, detail, options = {}) {
  if (!run || typeof run !== "object") return "";
  const opts = options && typeof options === "object" ? options : {};
  const bits = [];
  const runId = run.run_id === null || run.run_id === undefined ? DASH : String(run.run_id);
  bits.push(`Run ${runId}`);
  bits.push(`Created ${formatTimestamp(run.created_at)}`);
  const sha = (detail && detail.head_sha) || run.head_sha;
  if (sha) bits.push(`Head ${String(sha).slice(0, 7)}`);
  const attempt =
    detail && detail.run_attempt !== null && detail.run_attempt !== undefined
      ? detail.run_attempt
      : run.run_attempt;
  if (attempt !== null && attempt !== undefined) bits.push(`Attempt ${attempt}`);
  const duration = runDurationMinutes(run, opts.now);
  if (duration.known) bits.push(`Duration ${formatDuration(duration.minutes)}`);
  return bits.join(" \u00b7 ");
}

/**
 * Selected-jobs badge text ("28/35 passed"), using the run detail's jobs when
 * loaded, else the RunRecord's embedded jobs, else the single-run block
 * fallback; "running" while in progress and "—" when jobs are unknown.
 */
export function jobsBadge(run, detail, options = {}) {
  if (!run || typeof run !== "object") return "Select a run";
  const opts = options && typeof options === "object" ? options : {};
  const detailJobs = detail && Array.isArray(detail.jobs) ? detail.jobs.filter(Boolean) : [];
  const recordJobs = Array.isArray(run.jobs) ? run.jobs.filter(Boolean) : [];
  const jobs = detailJobs.length > 0 ? detailJobs : recordJobs;
  if (jobs.length > 0) {
    const counts = summarizeJobs(jobs);
    return `${counts.passed}/${counts.total} passed`;
  }
  const metrics = runMetrics(run, { block: opts.block, isBuild: opts.isBuild });
  if (metrics.jobsKnown) {
    return `${metrics.jobsPassed}/${metrics.jobsTotal} passed`;
  }
  const running = Boolean(
    run.ongoing || (run.status && run.status !== "completed"),
  );
  return running ? "running" : DASH;
}

/** True when any line in the snapshot has at least one run. */
export function hasAnyRuns(status) {
  if (Object.values(summaryOf(status)).some((entry) => entry && Number(entry.total_runs) > 0)) {
    return true;
  }
  return dailyOf(status).some((entry) => {
    const blocks = entry && entry.workflows ? Object.values(entry.workflows) : [];
    return blocks.some((block) => block && Number(block.run_count) > 0);
  });
}

/* --- matrix ----------------------------------------------------------------- */

function matrixColumns(matrix) {
  const columns =
    matrix && Array.isArray(matrix.columns) ? matrix.columns.filter(Boolean) : [];
  return [...columns].reverse();
}

function matrixCellInfo(cell) {
  if (!cell || typeof cell !== "object") {
    return { key: "unknown", ...MATRIX_INFO.unknown };
  }
  const raw = cell.state === null || cell.state === undefined ? "unknown" : String(cell.state);
  const aliased = MATRIX_ALIASES[raw] || raw;
  const key = MATRIX_INFO[aliased] ? aliased : "unknown";
  return { key, ...MATRIX_INFO[key] };
}

function rowFailureInfo(row, cells) {
  const states = cells.map((cell) =>
    cell && cell.state !== null && cell.state !== undefined ? String(cell.state) : "unknown",
  );
  const computedCount = states.filter((state) => state === "fail").length;
  let computedTrailing = 0;
  for (let index = states.length - 1; index >= 0; index -= 1) {
    if (states[index] === "fail") computedTrailing += 1;
    else break;
  }
  const toNumberOr = (value, fallback) => {
    if (value === null || value === undefined || value === "") return fallback;
    const number = Number(value);
    return Number.isFinite(number) ? number : fallback;
  };
  const failureCount = toNumberOr(row.failure_count, computedCount);
  const trailingFailStreak = toNumberOr(row.trailing_fail_streak, computedTrailing);
  const rawPersistent = row.persistent_failure;
  const persistent =
    rawPersistent === true ||
    ((rawPersistent === undefined || rawPersistent === null) &&
      (failureCount >= 3 || trailingFailStreak >= 2));
  return { failureCount, trailingFailStreak, persistent };
}

function renderMatrixCell(row, cell, date, options) {
  const info = matrixCellInfo(cell);
  const cellDate = cell && cell.date ? String(cell.date) : date;
  const titleBits = [`${cellDate}: ${info.label}`];
  if (info.key === "missing") {
    titleBits.push("Expected slot with no valid run");
  } else if (info.key === "conditional") {
    titleBits.push("Conditional job absent on this valid-run day");
  } else if (info.key === "not_scheduled") {
    titleBits.push("No expected slot on this day");
  } else if (info.key === "running") {
    titleBits.push("Still running");
  }
  if (cell && Array.isArray(cell.run_ids) && cell.run_ids.length > 0) {
    titleBits.push(`${formatCountWord(cell.run_ids.length, "run")} ${cell.run_ids.join(", ")}`);
  }
  if (cell && Array.isArray(cell.job_ids) && cell.job_ids.length > 0) {
    titleBits.push(`${formatCountWord(cell.job_ids.length, "job")} ${cell.job_ids.join(", ")}`);
  }
  const hasTests =
    cell &&
    cell.tests_passed !== null &&
    cell.tests_passed !== undefined &&
    cell.tests_total !== null &&
    cell.tests_total !== undefined;
  titleBits.push(hasTests ? `tests ${cell.tests_passed}/${cell.tests_total}` : `tests ${DASH}`);
  const testsHtml = hasTests
    ? `<span class="matrix-cell__tests" title="Parsed Test Summary: ${escapeHtml(`${cell.tests_passed}/${cell.tests_total}`)}">${escapeHtml(`${cell.tests_passed}/${cell.tests_total}`)}</span>`
    : "";
  const title = escapeHtml(titleBits.join(" \u00b7 "));
  const repo =
    options && typeof options.repo === "string" ? options.repo.trim() : "";
  const repoValid = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo);
  let symbol;
  if (
    info.key === "fail" &&
    repoValid &&
    cell &&
    Array.isArray(cell.run_ids) &&
    cell.run_ids.length > 0 &&
    Array.isArray(cell.job_ids) &&
    cell.job_ids.length > 0
  ) {
    const url = `https://github.com/${repo}/actions/runs/${cell.run_ids[0]}/job/${cell.job_ids[0]}`;
    const safe = safeUrl(url);
    if (safe) {
      symbol = `<a class="matrix-cell matrix-fail-link cell--fail" data-state="fail" href="${escapeHtml(safe)}" target="_blank" rel="noopener" title="${title}">${info.symbol}</a>`;
    }
  }
  if (!symbol) {
    symbol = `<span class="matrix-cell cell--${info.key}" data-state="${info.key}" title="${title}">${info.symbol}</span>`;
  }
  return `<td class="matrix-cell-wrap" data-date="${escapeHtml(cellDate)}" data-state="${info.key}">${symbol}${testsHtml}</td>`;
}

/** `<tr>` for the matrix's sticky Task + date header (newest date first). */
export function renderMatrixHead(matrix) {
  const columns = matrixColumns(matrix);
  const dateCells = columns
    .map((date) => {
      const value = String(date);
      return `<th class="text-center" style="min-width: 50px; font-size: 0.75rem; padding: 4px 2px;"><div><time datetime="${escapeHtml(value)}">${escapeHtml(formatDateShort(value))}</time></div><div class="text-muted fw-normal">${escapeHtml(formatWeekday(value))}</div></th>`;
    })
    .join("");
  return `<tr><th class="matrix-task" style="min-width: 220px;">Task</th>${dateCells}</tr>`;
}

/**
 * Render the Job Status Matrix body rows. Rows are filtered by
 * `options.filters` (`{line, hardware, onlyFailed}`), grouped under a header
 * per line in `options.lineOrder`, and sorted by suite/case. Columns display
 * newest date first (like AMD). Cells show a symbol, state class, tooltip
 * (run/job ids and tests when known) and parsed test counts when available.
 */
export function renderMatrixRows(matrix, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const columns = matrixColumns(matrix);
  const allRows = matrix && Array.isArray(matrix.rows) ? matrix.rows.filter(Boolean) : [];
  const filtered = applyFilters(allRows, opts.filters || {});
  if (filtered.length === 0) {
    const message = opts.emptyMessage
      ? String(opts.emptyMessage)
      : "No job rows match the current filters.";
    return `<tr><td colspan="${columns.length + 1}" class="text-center text-muted py-3">${escapeHtml(message)}</td></tr>`;
  }
  const lineLabels =
    opts.lineLabels && typeof opts.lineLabels === "object" ? opts.lineLabels : {};
  const knownOrder = Array.isArray(opts.lineOrder) ? opts.lineOrder.filter(Boolean) : [];
  const lineRank = (lineId) => {
    const index = knownOrder.indexOf(lineId);
    return index === -1 ? knownOrder.length + 1 : index;
  };
  const sorted = [...filtered].sort((left, right) => {
    const lineDiff = lineRank(left.line_id || "") - lineRank(right.line_id || "");
    if (lineDiff !== 0) return lineDiff;
    const leftName = `${left.suite || ""}\u0000${left.case || ""}\u0000${left.hardware || ""}`;
    const rightName = `${right.suite || ""}\u0000${right.case || ""}\u0000${right.hardware || ""}`;
    return leftName.localeCompare(rightName);
  });

  let html = "";
  let previousLine = null;
  let groupRows = [];
  const flushGroup = () => {
    if (!previousLine || groupRows.length === 0) return;
    const label = lineLabels[previousLine] || previousLine;
    html += `<tr class="wf-section-header"><td colspan="${columns.length + 1}">${escapeHtml(label)} <span class="text-muted fw-normal small">\u00b7 ${groupRows.length} job row${groupRows.length === 1 ? "" : "s"}</span></td></tr>`;
    for (const rowHtml of groupRows) html += rowHtml;
    groupRows = [];
  };
  for (const row of sorted) {
    const lineId = row.line_id || "";
    if (lineId !== previousLine) {
      flushGroup();
      previousLine = lineId;
    }
    const cells = Array.isArray(row.cells) ? row.cells : [];
    const cellByDate = new Map();
    for (const cell of cells) {
      if (cell && cell.date !== undefined && cell.date !== null) {
        cellByDate.set(String(cell.date), cell);
      }
    }
    const failure = rowFailureInfo(row, cells);
    const metaBits = [];
    if (row.hardware !== null && row.hardware !== undefined && row.hardware !== "") {
      metaBits.push(formatHardware(row.hardware));
    }
    if (row.kind) metaBits.push(row.kind);
    const persistentBadge = failure.persistent
      ? ` <span class="badge badge--persistent" title="${escapeHtml(`Persistent failure: ${failure.failureCount} failed day(s) and ${failure.trailingFailStreak} consecutive failure(s) at the latest date in this window`)}">Persistent failure (${escapeHtml(failure.failureCount)} ${failure.failureCount === 1 ? "fail" : "fails"})</span>`
      : "";
    const conditionalBadge = row.conditional
      ? ' <span class="meta-badge meta-badge--conditional" title="Conditional job: runs only on some days">Conditional</span>'
      : "";
    const metaText = metaBits.length
      ? `<span class="matrix-row__meta-text">${metaBits.map((bit) => escapeHtml(bit)).join(" \u00b7 ")}</span>`
      : "";
    const cellHtml = columns
      .map((date) => renderMatrixCell(row, cellByDate.get(String(date)) || null, String(date), opts))
      .join("");
    groupRows.push(`<tr class="matrix-row${failure.persistent ? " matrix-row--persistent" : ""}" data-line-id="${escapeHtml(lineId)}" data-suite="${escapeHtml(row.suite || "")}" data-hardware="${escapeHtml(row.hardware === null || row.hardware === undefined ? "" : row.hardware)}" data-conditional="${row.conditional ? "true" : "false"}" data-persistent="${failure.persistent ? "true" : "false"}">
      <td class="matrix-task"><span class="matrix-row__suite">${escapeHtml(row.suite || DASH)}</span>${row.case ? `<span class="matrix-row__case">${escapeHtml(row.case)}</span>` : ""}<span class="matrix-row__meta">${metaText}${conditionalBadge}${persistentBadge}</span></td>
      ${cellHtml}
    </tr>`);
  }
  flushGroup();
  const passTotals =
    opts.passTotals && typeof opts.passTotals === "object" ? opts.passTotals : null;
  if (passTotals) {
    const cells = columns
      .map((date) => {
        const total = passTotals[String(date)];
        if (!total || !total.known) {
          return `<td class="text-center text-muted">${DASH}</td>`;
        }
        const cls = total.passed === total.total ? "text-success" : "text-danger";
        return `<td class="text-center ${cls}">${total.passed}/${total.total}</td>`;
      })
      .join("");
    html += `<tr class="matrix-total-row"><td class="matrix-task" style="background: #f8f9fa;">Pass / Total</td>${cells}</tr>`;
  }
  return html;
}

/**
 * "Pass / Total" footer values for AMD's matrix row: per date, the number of
 * successful jobs over successful + failed jobs across the visible lines (and
 * the Hardware filter, AMD's Image filter equivalent). Runs with no embedded
 * jobs fall back to the day/line block totals when no Hardware filter is
 * active; dates without any known pass/fail jobs are `known: false` → `—`
 * (never a fabricated 0/0). Skipped/cancelled/running jobs are not counted,
 * matching AMD's footer.
 */
export function matrixPassTotals(status, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const lineFilter = opts.line ? String(opts.line) : "";
  const hardware = opts.hardware
    ? String(opts.hardware).trim().toLowerCase()
    : "";
  const lineIds = lineFilter ? [lineFilter] : lineOrder(status);
  const totals = {};
  for (const entry of dailyOf(status)) {
    const date = entry && entry.date ? String(entry.date) : "";
    if (!date) continue;
    const blocks =
      entry && entry.workflows && typeof entry.workflows === "object" ? entry.workflows : {};
    let passed = 0;
    let total = 0;
    let known = false;
    for (const lineId of lineIds) {
      const block = blocks[lineId] && typeof blocks[lineId] === "object" ? blocks[lineId] : null;
      if (!block) continue;
      const runs = (Array.isArray(block.runs) ? block.runs.filter(Boolean) : []).filter(
        isScheduleRun,
      );
      let jobCount = 0;
      for (const run of runs) {
        const jobs = Array.isArray(run.jobs) ? run.jobs.filter(Boolean) : [];
        jobCount += jobs.length;
        for (const job of jobs) {
          if (hardware) {
            const rowHardware =
              job.hardware === null || job.hardware === undefined
                ? ""
                : String(job.hardware).trim().toLowerCase();
            if (rowHardware !== hardware) continue;
          }
          if (job.status && job.status !== "completed") continue;
          if (job.conclusion === "success") {
            passed += 1;
            total += 1;
            known = true;
          } else if (FAIL_CONCLUSIONS.has(job.conclusion)) {
            total += 1;
            known = true;
          }
        }
      }
      if (jobCount === 0 && !hardware && runs.length > 0) {
        const fallbackTotal = toCount(block.jobs_total);
        if (fallbackTotal > 0) {
          const fallbackPassed = toCount(block.jobs_passed);
          const fallbackFailed = toCount(block.jobs_failed);
          if (fallbackPassed > 0 || fallbackFailed > 0) {
            passed += fallbackPassed;
            total += fallbackPassed + fallbackFailed;
            known = true;
          }
        }
      }
    }
    totals[date] = { passed, total, known };
  }
  return totals;
}

/** Full Job Status Matrix table (head + rows); the page fills head/body itself. */
export function renderMatrix(matrix, options = {}) {
  const columns = matrixColumns(matrix);
  return `<table class="table table-sm table-striped mb-0 small" id="matrix-table">
  <thead class="table-light" id="matrix-head">${renderMatrixHead(matrix)}</thead>
  <tbody id="matrix-body">
${renderMatrixRows(matrix, options)}
  </tbody>
</table>`;
}

/**
 * Slot coverage strip under the matrix: for each line the slots met/expected,
 * plus visible missed-slot badges with local times and pending-slot counts.
 * Uses the matrix's top-level `slot_coverage` with a summary fallback.
 */
export function renderMatrixSlotCoverage(matrix, status, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const selectedLine = opts.selectedLine ? String(opts.selectedLine) : "";
  const coverageMap =
    matrix && matrix.slot_coverage && typeof matrix.slot_coverage === "object"
      ? matrix.slot_coverage
      : {};
  const summary = summaryOf(status);
  const lines = lineOrder(status).filter((lineId) => !selectedLine || lineId === selectedLine);
  const items = [];
  for (const lineId of lines) {
    const meta = workflowMeta(lineId, status);
    const coverage =
      coverageMap[lineId] ||
      (summary[lineId] && summary[lineId].slot_coverage) ||
      null;
    if (!coverage || typeof coverage !== "object") {
      items.push(
        `<span class="slot-coverage__item"><span class="slot-coverage__label">${escapeHtml(meta.label)}</span><span>Slot coverage: ${DASH}</span></span>`,
      );
      continue;
    }
    const expected = toCount(coverage.expected);
    const met = toCount(coverage.met);
    const missed = toCount(coverage.missed);
    const pending = toCount(coverage.pending);
    const parts = [];
    parts.push(expected > 0 ? `Slots met: ${met}/${expected}` : "No expected slots");
    if (missed > 0) {
      const details = slotsText(coverage, "missed_slots");
      parts.push(
        `${missedBadgeHtml(missed, details)}${details ? ` <span class="text-muted">(${escapeHtml(details)})</span>` : ""}`,
      );
    }
    if (pending > 0) {
      const details = slotsText(coverage, "pending_slots");
      parts.push(
        `${pendingBadgeHtml(pending, details)}${details ? ` <span class="text-muted">next: ${escapeHtml(details)}</span>` : ""}`,
      );
    }
    items.push(
      `<span class="slot-coverage__item"><span class="slot-coverage__label">${escapeHtml(meta.label)}</span><span>${parts.join(" ")}</span></span>`,
    );
  }
  return items.join("");
}

/* --- trend ------------------------------------------------------------------ */

/**
 * Pass-rate / duration trend for test lines only (image_build never enters).
 * Labels are dates ascending (oldest left, like AMD). For `metric:
 * "pass_rate"` a point is the day's run-based pass rate (completed valid
 * scheduled runs, passed / (passed + failed)); for `metric: "duration"` it is
 * the day's total duration of completed valid runs in hours. Days without
 * completed valid runs are null (gaps), never 0. `options.lineId` narrows the
 * series to one line (an image build line yields no series).
 */
export function trendSeries(status, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const metric = opts.metric === "duration" ? "duration" : "pass_rate";
  const lineFilter = opts.lineId ? String(opts.lineId) : "";
  const daily = orderedDailyAsc(status);
  const dates = daily.map((entry) => (entry && entry.date ? String(entry.date) : ""));
  const labels = dates.map((date) => formatDateShort(date));
  const selectedLineIds = lineOrder(status).filter((lineId) => {
    if (workflowMeta(lineId, status).isBuild) return false;
    if (lineFilter && lineId !== lineFilter) return false;
    return true;
  });
  const series = selectedLineIds.map((lineId) => {
    const meta = workflowMeta(lineId, status);
    const data = [];
    const counts = [];
    for (const entry of daily) {
      const block =
        entry && entry.workflows && entry.workflows[lineId] ? entry.workflows[lineId] : {};
      const runs = Array.isArray(block.runs)
        ? block.runs.filter(Boolean).filter(isScheduleRun)
        : [];
      let passed = 0;
      let failed = 0;
      let runsDone = 0;
      let minutes = 0;
      let durationKnown = false;
      for (const run of runs) {
        if (!run || run.valid !== true) continue;
        if (run.status && run.status !== "completed") continue;
        runsDone += 1;
        if (run.conclusion === "success") passed += 1;
        else if (FAIL_CONCLUSIONS.has(run.conclusion)) failed += 1;
        const value = toNumberOrNull(run.duration_minutes);
        if (value !== null && value >= 0) {
          minutes += value;
          durationKnown = true;
        }
      }
      const total = passed + failed;
      counts.push({ passed, failed, total, runs: runsDone, minutes, durationKnown });
      if (metric === "duration") {
        data.push(
          runsDone > 0 && durationKnown ? Math.round((minutes / 60) * 10) / 10 : null,
        );
      } else {
        data.push(total > 0 ? Math.round((passed / total) * 1000) / 10 : null);
      }
    }
    return { line_id: lineId, label: meta.label, kind: "test", data, counts };
  });
  return { metric, dates, labels, series };
}

/** Chart colour for a test line (AMD-anchored palette, fallback by index). */
export function trendColorFor(lineId, index = 0) {
  if (lineId && TREND_LINE_COLORS[lineId]) return TREND_LINE_COLORS[lineId];
  const position = Number(index) || 0;
  return TREND_FALLBACK_COLORS[
    ((position % TREND_FALLBACK_COLORS.length) + TREND_FALLBACK_COLORS.length) %
      TREND_FALLBACK_COLORS.length
  ];
}

/** AMD's trend point colour for a pass rate: >90 green, >=70 amber, else red. */
export function passRateColor(value) {
  const number = toNumberOrNull(value);
  if (number === null) return PASS_RATE_POINT_COLORS.unknown;
  if (number > 90) return PASS_RATE_POINT_COLORS.good;
  if (number >= 70) return PASS_RATE_POINT_COLORS.warn;
  return PASS_RATE_POINT_COLORS.bad;
}

/* --- external links --------------------------------------------------------- */

/**
 * GitHub links for the navbar dropdown and footer: only NPU workflow Actions
 * pages, the upstream SGLang repository and the GitHub status page. No other
 * vendor appears here.
 */
export function githubMenuLinks(status) {
  const workflows = workflowsOf(status);
  const rawRepo =
    status && status.source && typeof status.source.repo === "string"
      ? status.source.repo.trim()
      : "";
  const repo = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(rawRepo)
    ? rawRepo
    : "sgl-project/sglang";
  return {
    nightly: safeUrl(workflows.npu_nightly && workflows.npu_nightly.html_url),
    pr_test: safeUrl(workflows.npu_nightly_pr && workflows.npu_nightly_pr.html_url),
    image: safeUrl(workflows.npu_image && workflows.npu_image.html_url),
    repo: `https://github.com/${repo}`,
    status: "https://www.githubstatus.com/",
  };
}

/** Safe per-line workflow Actions URLs, keyed by line id (for header buttons). */
export function workflowActionLinks(status) {
  const links = {};
  for (const [lineId, workflow] of Object.entries(workflowsOf(status))) {
    const url = safeUrl(workflow && workflow.html_url);
    if (url) links[lineId] = url;
  }
  return links;
}

/* --- alerts ----------------------------------------------------------------- */

/**
 * Render the snapshot's warnings as one compact Bootstrap `alert-warning`.
 * With warnings it is a collapsed `<details>` (summary shows the degraded
 * state and count; the body lists code, message, source and local time);
 * degraded-without-warnings renders a plain alert. Escapes every string.
 * Returns "" when there is nothing to show.
 */
export function renderWarnings(warnings, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const list = Array.isArray(warnings)
    ? warnings.filter((warning) => warning && (warning.message || warning.code))
    : [];
  const degraded = Boolean(opts.degraded);
  if (list.length === 0 && !degraded) return "";
  if (list.length === 0) {
    return '<div class="alert alert-warning warning-alert py-2 px-3 mb-3" role="alert" data-degraded="true"><i class="bi bi-exclamation-triangle-fill me-2"></i><strong>Degraded snapshot.</strong> Some logs or job details were unavailable when this static snapshot was generated; test counts and file-level results may be missing and are shown as —. Job conclusions and links are kept.</div>';
  }
  const items = list
    .map((warning) => {
      const code = warning.code ? escapeHtml(warning.code) : "Warning";
      const source = warning.source ? escapeHtml(warning.source) : DASH;
      const when = formatTimestamp(warning.at);
      return `<li class="warning-item"><span class="badge bg-warning-subtle text-warning-emphasis border warning-code">${code}</span>${escapeHtml(warning.message || "")}<span class="warning-meta">Source: ${source} \u00b7 ${escapeHtml(when)}</span></li>`;
    })
    .join("");
  const title = degraded ? "Degraded snapshot" : "Data warnings";
  const hint = degraded
    ? " · some logs or job details were unavailable; test counts may show —."
    : " · some data was unavailable for this snapshot.";
  return `<details class="alert alert-warning warning-alert py-2 px-3 mb-3" role="alert"${degraded ? ' data-degraded="true"' : ""}>
  <summary><i class="bi bi-exclamation-triangle-fill me-2"></i><strong>${escapeHtml(title)}</strong> \u2014 ${list.length} data warning${list.length === 1 ? "" : "s"}${escapeHtml(hint)} Click to expand.</summary>
  <ul class="warning-list">${items}</ul>
</details>`;
}

/**
 * Render a Bootstrap error alert with an optional Retry button. `options.
 * retryAttr` is the data attribute the controller binds (for example
 * `data-retry-status` or `data-retry-run`); all text is escaped.
 */
export function renderErrorAlert(title, message, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const retryAttr = opts.retryAttr ? String(opts.retryAttr) : "";
  const retryLabel = opts.retryLabel ? String(opts.retryLabel) : "Retry";
  const button = retryAttr
    ? `<button type="button" class="btn btn-sm btn-outline-danger mt-2" ${escapeHtml(retryAttr)}><i class="bi bi-arrow-clockwise"></i> ${escapeHtml(retryLabel)}</button>`
    : "";
  return `<div class="alert alert-danger d-flex align-items-start gap-2" role="alert">
  <i class="bi bi-exclamation-triangle-fill fs-5"></i>
  <div><strong>${escapeHtml(title || "Error")}</strong><div>${escapeHtml(message || "")}</div>${button}</div>
</div>`;
}
