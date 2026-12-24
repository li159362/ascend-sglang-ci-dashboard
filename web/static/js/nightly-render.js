/* Pure rendering helpers for the Nightly CI page (Task 14).
 *
 * This module has no DOM or network access: every function returns a string
 * or plain data so the same code can be unit-tested under Node and used by
 * nightly.js in the browser. Contract shapes come from
 * docs/design/02-data-contracts.md section 3.
 *
 * Rendering rules:
 *   - Missing values are shown as an em dash (never 0): null tests, unknown
 *     counts, missing links, and absent timestamps all render as "—".
 *   - All upstream strings (labels, job names, paths, warnings, URLs) are
 *     escaped with escapeHtml; only http(s) URLs become anchors.
 *   - The image build line (kind "image_build") is rendered as a distinct
 *     build line: it gets the "Image build" tag, a "Build success rate" stat,
 *     and is excluded from trend series.
 *   - Badge states follow docs/design/02-data-contracts.md section 6.2:
 *     good / warn / bad / running / unknown / not_scheduled / missed, plus
 *     conditional for matrix rows and badges. Line cards prefer the
 *     `slot_coverage` object (expected/met/missed/pending slots) so a line
 *     with missed slots is never reported as healthy or unknown; older
 *     snapshots without slot_coverage fall back to matrix cells.
 *   - Matrix rows carry a persistent-failure marker (failure_count,
 *     trailing_fail_streak, persistent_failure); when those fields are absent
 *     the renderer derives them from the fail cells for compatibility.
 *   - Job log state is explicit: log_available=false means never fetched
 *     ("log unavailable"), while log_available=true + log_parsed=false means
 *     the raw log was fetched but yielded no Test Summary/TIMINGS.
 */

const DASH = "\u2014";
const FAIL_CONCLUSIONS = new Set(["failure", "timed_out", "startup_failure"]);
const ABNORMAL_MATRIX_STATES = new Set(["fail", "missing", "running"]);
const TEST_JOB_KINDS = new Set(["test", "perf", "accuracy", "multi-node"]);
const BUILD_JOB_KINDS = new Set(["build", "merge"]);
const BADGE_ALIASES = {
  good: "good",
  pass: "good",
  warn: "warn",
  warning: "warn",
  bad: "bad",
  fail: "bad",
  running: "running",
  unknown: "unknown",
  skip: "unknown",
  not_scheduled: "not_scheduled",
  "not-scheduled": "not_scheduled",
  missed: "missed",
  missing: "missed",
  conditional: "conditional",
  build: "build",
};
const BADGE_CLASSES = {
  good: "badge--good",
  warn: "badge--warn",
  bad: "badge--bad",
  running: "badge--running",
  unknown: "badge--unknown",
  not_scheduled: "badge--not-scheduled",
  missed: "badge--missed",
  conditional: "badge--conditional",
  build: "badge--build",
};
const BADGE_LABELS = {
  good: "Good",
  warn: "Warning",
  bad: "Failed",
  running: "Running",
  unknown: "Unknown",
  not_scheduled: "Not scheduled",
  missed: "Missed",
  conditional: "Conditional",
  build: "Image build",
};
const CARD_STATE_CLASSES = {
  good: "good",
  warn: "warn",
  bad: "bad",
  running: "running",
  unknown: "unknown",
  not_scheduled: "not-scheduled",
  missed: "missed",
  conditional: "conditional",
};
const MATRIX_LABELS = {
  pass: "Pass",
  fail: "Fail",
  skip: "Skip",
  missing: "Missing",
  not_scheduled: "Not scheduled",
  conditional: "Conditional",
  running: "Running",
  unknown: "Unknown",
};
const MATRIX_CLASSES = {
  pass: "cell--pass",
  fail: "cell--fail",
  skip: "cell--skip",
  missing: "cell--missing",
  not_scheduled: "cell--not-scheduled",
  conditional: "cell--conditional",
  running: "cell--running",
  unknown: "cell--unknown",
};
const MATRIX_ALIASES = {
  "not-scheduled": "not_scheduled",
  missed: "missing",
  good: "pass",
  bad: "fail",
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
const TREND_COLORS = [
  "#2456c7",
  "#0f7b6c",
  "#b26a00",
  "#7a4fc4",
  "#b23a6a",
  "#3a7d44",
  "#586a86",
  "#a05a2c",
];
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
  return `${count} ${count === 1 ? singular : plural || `${singular}s`}`;
}

/** Render a status badge with the CSS classes documented in app.css. */
export function statusBadge(state, label) {
  const alias = BADGE_ALIASES[String(state === null || state === undefined ? "" : state).toLowerCase()];
  const key = alias || "unknown";
  const text = label === null || label === undefined || label === "" ? BADGE_LABELS[key] : String(label);
  return `<span class="badge ${BADGE_CLASSES[key]}" data-state="${key}">${escapeHtml(text)}</span>`;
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

/** Render an ISO timestamp as "YYYY-MM-DD HH:MM" in Asia/Shanghai. */
export function formatDateTime(value, timeZone = "Asia/Shanghai") {
  if (typeof value !== "string" || value.trim() === "") return DASH;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return DASH;
  try {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone,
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

function runConclusionText(run) {
  if (!run) return DASH;
  if (run.status && run.status !== "completed") return "in progress";
  return formatConclusion(run.conclusion);
}

/* --- line health cards ------------------------------------------------------ */

/**
 * Derive the badge state for a line from its LineSummary plus optional matrix
 * context. `running` wins when an in-progress run exists; a failed latest run
 * is `bad`; a successful latest run with earlier failures or other outcomes is
 * `warn`; an all-success window is `good`. When no valid run exists, matrix
 * cells decide `missed` (an expected date was missed) versus `not_scheduled`;
 * with no schedule evidence at all the state stays `unknown`.
 */
function slotCoverageOf(entry) {
  if (!entry || typeof entry !== "object") return null;
  const coverage = entry.slot_coverage;
  if (!coverage || typeof coverage !== "object") return null;
  return coverage;
}

function slotTimeText(slot) {
  if (!slot || typeof slot !== "object") return "";
  const when = formatDateTime(slot.scheduled_at);
  if (when !== DASH) return when;
  return slot.local_date ? String(slot.local_date) : "";
}

function slotsText(coverage, key) {
  const slots = coverage && Array.isArray(coverage[key]) ? coverage[key].filter(Boolean) : [];
  return slots.map(slotTimeText).filter(Boolean).join(", ");
}

export function lineState(lineId, entry, context = {}) {
  if (!entry || typeof entry !== "object") return "unknown";
  const latest = entry.latest;
  const inProgress = toCount(entry.in_progress) > 0;
  if (inProgress || (latest && latest.status && latest.status !== "completed")) {
    return "running";
  }
  const coverage = slotCoverageOf(entry);
  const missed = coverage ? toCount(coverage.missed) : 0;
  if (latest) {
    if (FAIL_CONCLUSIONS.has(latest.conclusion)) return "bad";
    if (latest.conclusion === "success") {
      const clean =
        toCount(entry.failed) === 0 && toCount(entry.other) === 0 && missed === 0;
      return clean ? "good" : "warn";
    }
    // A latest run with a non-pass/other conclusion is unknown unless missed
    // slots raise the card to at least warn.
    return missed > 0 ? "warn" : "unknown";
  }
  if (coverage) {
    // Expected slots exist (or none are due in this window): a missed slot is
    // "missed"; pending-only or no expected slots are "not scheduled", never
    // "unknown".
    return missed > 0 ? "missed" : "not_scheduled";
  }
  const rows = context && context.matrix && Array.isArray(context.matrix.rows) ? context.matrix.rows : null;
  if (rows) {
    const cells = rows
      .filter((row) => row && row.line_id === lineId)
      .flatMap((row) => (Array.isArray(row.cells) ? row.cells : []));
    if (cells.length > 0) {
      if (cells.some((cell) => cell && cell.state === "missing")) return "missed";
      return "not_scheduled";
    }
  }
  return "unknown";
}

function renderLineCard(lineId, entry, context) {
  const workflows = context.workflows || {};
  const workflow = workflows[lineId] || {};
  const kind = workflow.kind || entry.kind || "";
  const isBuild = kind === "image_build";
  const state = lineState(lineId, entry, { matrix: context.matrix });
  const cardStateClass = CARD_STATE_CLASSES[state] || "unknown";
  const label = entry.label || workflow.label || lineId;
  const passed = toCount(entry.passed);
  const failed = toCount(entry.failed);
  const inProgress = toCount(entry.in_progress);
  const totalRuns = toCount(entry.total_runs);
  const completed = passed + failed;
  const rate = entry.pass_rate;
  const rateLabel = isBuild ? "Build success rate" : "Pass rate";
  const rateNote =
    completed > 0
      ? `${passed} / ${completed} ${isBuild ? "builds" : "runs"}`
      : "No completed runs";
  const streak = entry.streak && typeof entry.streak === "object" ? entry.streak : {};
  let streakValue = DASH;
  let streakNote = "No completed runs";
  if (streak.type === "pass" && toCount(streak.count) > 0) {
    streakValue = `${toCount(streak.count)} ${toCount(streak.count) === 1 ? "pass" : "passes"}`;
    streakNote = "consecutive runs";
  } else if (streak.type === "fail" && toCount(streak.count) > 0) {
    streakValue = `${toCount(streak.count)} ${toCount(streak.count) === 1 ? "fail" : "fails"}`;
    streakNote = "consecutive runs";
  }

  const coverage = slotCoverageOf(entry);
  const expectedSlots = coverage ? toCount(coverage.expected) : 0;
  const metSlots = coverage ? toCount(coverage.met) : 0;
  const missedSlots = coverage ? toCount(coverage.missed) : 0;
  const pendingSlots = coverage ? toCount(coverage.pending) : 0;

  const metaBits = [];
  if (workflow.vendor) {
    const vendor = String(workflow.vendor);
    metaBits.push(vendor.toLowerCase() === "npu" ? "NPU" : vendor.toLowerCase() === "nvidia" ? "NVIDIA" : vendor);
  }
  metaBits.push(isBuild ? "Image build line" : "Test line");
  metaBits.push(`${formatCountWord(totalRuns, "valid run")} in window`);
  if (inProgress > 0) metaBits.push(`${inProgress} in progress`);
  if (coverage) {
    if (expectedSlots > 0) metaBits.push(`Slots met: ${metSlots} / ${expectedSlots}`);
    else metaBits.push("No expected slots in window");
    if (pendingSlots > 0) metaBits.push(`${formatCountWord(pendingSlots, "slot")} pending`);
  }

  let latestHtml;
  if (entry.latest && typeof entry.latest === "object") {
    const latest = entry.latest;
    const url = safeUrl(latest.html_url);
    const runId = latest.run_id === null || latest.run_id === undefined ? DASH : String(latest.run_id);
    const runLink = url
      ? `<a class="run-link" href="${escapeHtml(url)}" target="_blank" rel="noopener">run ${escapeHtml(runId)}</a>`
      : `run ${escapeHtml(runId)} <span class="muted">(no link)</span>`;
    latestHtml = `<span class="line-card__latest">Latest scheduled run: ${runLink} · ${escapeHtml(formatDateTime(latest.created_at))} · ${escapeHtml(runConclusionText(latest))}</span>`;
  } else {
    latestHtml = `<span class="line-card__latest muted">No valid scheduled run in this window.</span>`;
  }

  const workflowUrl = safeUrl(workflow.html_url || entry.url);
  const actionsHtml = workflowUrl
    ? `<a class="button" href="${escapeHtml(workflowUrl)}" target="_blank" rel="noopener">Actions</a>`
    : `<span class="muted">No link</span>`;
  const buildTag = isBuild ? `<span class="line-card__label">Image build</span>` : "";
  let missedHtml = "";
  if (missedSlots > 0) {
    const details = slotsText(coverage, "missed_slots");
    const reserved = `Missed slots: ${missedSlots}${details ? ` (${details})` : ""}`;
    missedHtml = `<div class="line-card__missed" data-missed-slots="${escapeHtml(missedSlots)}"><span class="badge badge--missed">Missed slots: ${escapeHtml(missedSlots)}</span>${details ? `<span class="line-card__missed-detail" title="${escapeHtml(reserved)}">${escapeHtml(details)}</span>` : ""}</div>`;
  }

  return `<article class="line-card line-card--${cardStateClass}${isBuild ? " line-card--build" : ""}" data-line-id="${escapeHtml(lineId)}" data-state="${escapeHtml(state)}">
  <div class="line-card__head">
    <h3 class="line-card__title">${escapeHtml(label)}</h3>
    <span class="line-card__tags">${buildTag}${statusBadge(state)}</span>
  </div>
  <div class="line-card__meta">${metaBits.map((bit) => `<span>${escapeHtml(bit)}</span>`).join("")}</div>
  <div class="line-card__stats">
    <div class="stat"><span class="stat__label">${escapeHtml(rateLabel)}</span><span class="stat__value">${escapeHtml(formatPercent(rate))}</span><span class="stat__sub">${escapeHtml(rateNote)}</span></div>
    <div class="stat"><span class="stat__label">Streak</span><span class="stat__value">${escapeHtml(streakValue)}</span><span class="stat__sub">${escapeHtml(streakNote)}</span></div>
  </div>
  ${missedHtml}
  <div class="line-card__footer">${latestHtml}${actionsHtml}</div>
</article>`;
}

/**
 * Render the six line health cards from `status.health.summary`. Optional
 * `context` carries `{workflows, matrix}` so build tags and missed /
 * not-scheduled states can be derived from workflow metadata and matrix cells.
 */
export function renderLineCards(summary, context = {}) {
  const entries = summary && typeof summary === "object" ? Object.entries(summary) : [];
  if (entries.length === 0) {
    return `<p class="state state--empty">No workflow lines are configured in this snapshot.</p>`;
  }
  const safeContext = {
    workflows: context && context.workflows && typeof context.workflows === "object" ? context.workflows : {},
    matrix: context && context.matrix ? context.matrix : null,
  };
  return entries.map(([lineId, entry]) => renderLineCard(lineId, entry || {}, safeContext)).join("\n");
}

/* --- daily overview --------------------------------------------------------- */

function dailyLineIds(status) {
  const workflows = status && status.workflows && typeof status.workflows === "object" ? status.workflows : {};
  const workflowIds = Object.keys(workflows);
  if (workflowIds.length > 0) return workflowIds;
  const daily = status && status.health && Array.isArray(status.health.daily) ? status.health.daily : [];
  const first = daily.find((entry) => entry && entry.workflows && typeof entry.workflows === "object");
  return first ? Object.keys(first.workflows) : [];
}

function renderDailyRunButtons(lineId, runs) {
  return runs
    .map((run, index) => {
      const runId = run && run.run_id !== null && run.run_id !== undefined ? String(run.run_id) : "";
      const label = runs.length === 1 ? "1 run" : `run ${index + 1}`;
      const title = `Open run ${runId || DASH} · ${formatDateTime(run && run.created_at)} · ${runConclusionText(run)}`;
      return `<button type="button" class="run-chip" data-select-line="${escapeHtml(lineId)}" data-select-run="${escapeHtml(runId)}" title="${escapeHtml(title)}" aria-label="${escapeHtml(`Open run ${runId || "unknown"} from ${formatDateTime(run && run.created_at)}`)}">${escapeHtml(label)}</button>`;
    })
    .join(" ");
}

function renderDailyCell(lineId, date, block, workflow) {
  const safeBlock = block && typeof block === "object" ? block : {};
  const runs = Array.isArray(safeBlock.runs) ? safeBlock.runs.filter(Boolean) : [];
  const runCount =
    safeBlock.run_count !== null && safeBlock.run_count !== undefined && Number.isFinite(Number(safeBlock.run_count))
      ? Number(safeBlock.run_count)
      : runs.length;
  const coverage = slotCoverageOf(safeBlock);
  const missedSlots = coverage ? toCount(coverage.missed) : 0;
  let missedHtml = "";
  if (missedSlots > 0) {
    const details = slotsText(coverage, "missed_slots");
    const title = `Missed slots: ${missedSlots}${details ? ` (${details})` : ""}`;
    missedHtml = `<span class="daily-cell__missed" title="${escapeHtml(title)}">Missed slots: ${escapeHtml(missedSlots)}</span>`;
  }
  const attrs = `class="daily-cell" data-date="${escapeHtml(date)}" data-line-id="${escapeHtml(lineId)}"`;
  if (runCount <= 0) {
    return `<td class="daily-cell is-empty" data-date="${escapeHtml(date)}" data-line-id="${escapeHtml(lineId)}">${missedHtml || `<span class="muted">${DASH}</span>`}</td>`;
  }

  const isBuild = (workflow && workflow.kind === "image_build") ||
    (safeBlock.tests_known_jobs === null &&
      safeBlock.tests_unknown_jobs === null &&
      safeBlock.tests_passed === null &&
      safeBlock.tests_total === null);
  const ongoing = Boolean(
    safeBlock.ongoing ||
      safeBlock.has_ongoing ||
      runs.some((run) => run.status && run.status !== "completed"),
  );
  const jobsPassed = toCount(safeBlock.jobs_passed);
  const jobsFailed = toCount(safeBlock.jobs_failed);
  const jobsSkipped = toCount(safeBlock.jobs_skipped);
  const jobsTotal = toCount(safeBlock.jobs_total);
  const jobsOther = Math.max(0, jobsTotal - jobsPassed - jobsFailed - jobsSkipped);
  const jobBits = [`${jobsPassed} passed`, `${jobsFailed} failed`, `${jobsSkipped} skipped`];
  if (jobsOther > 0) jobBits.push(`${jobsOther} other`);
  const jobsKnown = jobsTotal > 0;
  const jobsHtml = jobsKnown
    ? `<span class="daily-cell__jobs">Jobs: ${escapeHtml(jobBits.join(" · "))}</span>`
    : `<span class="daily-cell__jobs" title="Job counts are unavailable (the job list was not fetched or no jobs were recorded) and are never shown as 0.">Jobs: ${DASH}</span>`;

  const knownJobs = safeBlock.tests_known_jobs;
  const hasKnownTests =
    knownJobs !== null &&
    knownJobs !== undefined &&
    Number(knownJobs) > 0 &&
    safeBlock.tests_passed !== null &&
    safeBlock.tests_passed !== undefined &&
    safeBlock.tests_total !== null &&
    safeBlock.tests_total !== undefined;
  let testsText = "Tests: —";
  if (hasKnownTests) testsText = `Tests: ${safeBlock.tests_passed}/${safeBlock.tests_total}`;
  const unknownJobs = toCount(safeBlock.tests_unknown_jobs);
  if (unknownJobs > 0) {
    testsText += ` · ${formatCountWord(unknownJobs, "job")} without counts`;
  }
  const testsTitle = isBuild
    ? "Build line: build and merge jobs have no test counts."
    : hasKnownTests
      ? "Sum of parsed Test Summary counts across test jobs in this day's runs."
      : "Test counts are unavailable (logs missing or unparsed) and are never shown as 0.";

  const runsHtml = runs.length > 0
    ? renderDailyRunButtons(lineId, runs)
    : `<span class="daily-cell__runs">${formatCountWord(runCount, "run")}</span>`;
  const ongoingHtml = ongoing ? ` ${statusBadge("running")}` : "";

  return `<td ${attrs}>
    <span class="daily-cell__runs">${runsHtml}${ongoingHtml}</span>
    ${missedHtml}
    ${jobsHtml}
    <span class="daily-cell__tests" title="${escapeHtml(testsTitle)}">${escapeHtml(testsText)}</span>
  </td>`;
}

/**
 * Render the Daily Run Overview table: one row per date (Asia/Shanghai) and
 * one column per configured line. Build-line cells show job pass/fail only;
 * test cells show parsed test counts or "—" when none are known. Runs with a
 * run id become buttons that select that line and run in Test Results.
 */
export function renderDailyTable(status) {
  const daily =
    status && status.health && Array.isArray(status.health.daily) ? status.health.daily : [];
  if (daily.length === 0) {
    return `<p class="state state--empty">No daily overview data is available for this window yet. Run the collector and rebuild the snapshot.</p>`;
  }
  const workflows = status.workflows && typeof status.workflows === "object" ? status.workflows : {};
  const lineIds = dailyLineIds(status);
  if (lineIds.length === 0) {
    return `<p class="state state--empty">The daily overview has no configured workflow lines.</p>`;
  }
  const timezone = status.timezone || (daily[0] && daily[0].timezone) || "Asia/Shanghai";
  const headers = lineIds.map((lineId) => {
    const workflow = workflows[lineId] || {};
    const label = workflow.label || lineId;
    const buildTag = workflow.kind === "image_build" ? ` <span class="line-card__label">Image build</span>` : "";
    return `<th scope="col" data-line-id="${escapeHtml(lineId)}">${escapeHtml(label)}${buildTag}</th>`;
  }).join("");
  const rows = daily.map((entry) => {
    const date = entry && entry.date ? String(entry.date) : "";
    const blocks = entry && entry.workflows && typeof entry.workflows === "object" ? entry.workflows : {};
    const cells = lineIds
      .map((lineId) => renderDailyCell(lineId, date, blocks[lineId], workflows[lineId] || {}))
      .join("\n      ");
    return `<tr>
      <th scope="row"><time datetime="${escapeHtml(date)}">${escapeHtml(date)}</time></th>
      ${cells}
    </tr>`;
  }).join("\n    ");

  return `<table class="data-table daily-table">
  <caption>Daily run overview · ${daily.length}-day window · dates grouped by start date in ${escapeHtml(timezone)}</caption>
  <thead><tr><th scope="col">Date</th>${headers}</tr></thead>
  <tbody>
    ${rows}
  </tbody>
</table>`;
}

/* --- run jobs and run summary ----------------------------------------------- */

function jobBadgeState(job) {
  if (!job || typeof job !== "object") return "unknown";
  if (job.status && job.status !== "completed") return "running";
  if (job.status === "queued") return "running";
  if (job.conclusion === "success") return "good";
  if (FAIL_CONCLUSIONS.has(job.conclusion)) return "bad";
  if (job.conclusion === "cancelled") return "warn";
  return "unknown";
}

function jobBadgeLabel(job, state) {
  if (state === "running") return "Running";
  if (job && (job.conclusion === null || job.conclusion === undefined)) {
    return state === "unknown" ? "Unknown" : BADGE_LABELS[state] || "Unknown";
  }
  return formatConclusion(job.conclusion);
}

function describeActiveFilters(filters) {
  const bits = [];
  if (filters && filters.hardware) bits.push(`Hardware: ${formatHardware(filters.hardware)}`);
  if (filters && filters.onlyFailed) bits.push("only failed / abnormal");
  return bits.join(" · ");
}

function renderJobFiles(job, isFailed) {
  const failedFiles = Array.isArray(job.failed_files) ? job.failed_files.filter(Boolean) : [];
  const tests = Array.isArray(job.tests) ? job.tests : null;
  const warnings = Array.isArray(job.parse_warnings) ? job.parse_warnings.filter(Boolean) : [];
  const isBuild = job.kind === "build" || job.kind === "merge" || BUILD_JOB_KINDS.has(job.kind);
  if (failedFiles.length === 0 && (!tests || tests.length === 0) && warnings.length === 0) {
    if (isBuild || tests === null) return `<span class="muted">${DASH}</span>`;
    if (job.log_available === false) {
      return `<span class="muted">${DASH} <span class="job-files__hint">log unavailable</span></span>`;
    }
    if (job.log_available === true && job.log_parsed === false) {
      return `<span class="muted">${DASH} <span class="job-files__hint">log fetched; no Test Summary/TIMINGS</span></span>`;
    }
    return `<span class="muted">${DASH}</span>`;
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
        return `<li><span class="failed-file">${escapeHtml(failed.file)}</span><span class="job-files__flags">${flags.join(" ") || `<span class="muted">no exit code</span>`}</span></li>`;
      })
      .join("");
    sections.push(`<div class="job-files__section"><span class="job-files__heading">Failed files (${failedFiles.length})</span><ul class="file-list file-list--failed">${items}</ul></div>`);
  }
  if (tests && tests.length > 0) {
    const items = tests
      .map((test) => {
        const elapsed = test.elapsed !== null && test.elapsed !== undefined
          ? ` · ${escapeHtml(formatElapsed(test.elapsed))}`
          : "";
        return `<li><span class="${test.passed ? "" : "failed-file"}">${escapeHtml(test.file)}</span><span class="job-files__flags"><span class="muted">${test.passed ? "passed" : "failed"}</span>${elapsed}</span></li>`;
      })
      .join("");
    sections.push(`<div class="job-files__section"><span class="job-files__heading">Test files (${tests.length})</span><ul class="file-list">${items}</ul></div>`);
  }
  if (warnings.length > 0) {
    const items = warnings.map((warning) => `<li>${escapeHtml(warning)}</li>`).join("");
    sections.push(`<div class="job-files__section"><span class="job-files__heading">Parse warnings (${warnings.length})</span><ul class="parse-warnings">${items}</ul></div>`);
  }
  const summaryBits = [];
  if (failedFiles.length > 0) summaryBits.push(formatCountWord(failedFiles.length, "failed file"));
  if (tests && tests.length > 0) summaryBits.push(formatCountWord(tests.length, "test file"));
  if (warnings.length > 0) summaryBits.push(formatCountWord(warnings.length, "warning"));
  const open = isFailed || failedFiles.length > 0 || warnings.length > 0 ? " open" : "";
  return `<details class="job-files__details"${open}><summary>${escapeHtml(summaryBits.join(" · "))}</summary>${sections.join("")}</details>`;
}

function renderJobLinks(job) {
  const links = [];
  const actionsUrl = safeUrl(job.html_url);
  if (actionsUrl) {
    links.push(`<a class="run-link" href="${escapeHtml(actionsUrl)}" target="_blank" rel="noopener">Actions</a>`);
  }
  const logUrl = safeUrl(job.log_url);
  if (logUrl) {
    links.push(`<a class="run-link" href="${escapeHtml(logUrl)}" target="_blank" rel="noopener">Log</a>`);
  }
  if (links.length === 0) return `<span class="muted">No link</span>`;
  return links.join(" ");
}

function renderJobRow(job) {
  const isFailed = FAIL_CONCLUSIONS.has(job.conclusion);
  const state = jobBadgeState(job);
  const badgeLabel = jobBadgeLabel(job, state);
  const name = job.name || job.suite || `job ${job.id === null || job.id === undefined ? DASH : job.id}`;
  const metaBits = [];
  if (job.suite) metaBits.push(`Suite: ${job.suite}`);
  if (job.partition !== null && job.partition !== undefined) metaBits.push(`Partition ${job.partition}`);
  if (job.case) metaBits.push(`Case: ${job.case}`);
  if (job.hardware !== null && job.hardware !== undefined && job.hardware !== "") {
    metaBits.push(`Hardware: ${formatHardware(job.hardware)}`);
  }
  if (job.kind) metaBits.push(`Kind: ${job.kind}`);
  const metaHtml = metaBits.map((bit) => `<span>${escapeHtml(bit)}</span>`).join("");
  const conditionalHtml = job.conditional ? ` ${statusBadge("conditional")}` : "";
  const hasKnownTests =
    job.tests_passed !== null &&
    job.tests_passed !== undefined &&
    job.tests_total !== null &&
    job.tests_total !== undefined;
  const testsText = hasKnownTests ? `${job.tests_passed}/${job.tests_total}` : DASH;
  const jobId = job.id === null || job.id === undefined ? "" : String(job.id);
  const hardware = job.hardware === null || job.hardware === undefined ? "" : String(job.hardware);
  return `<tr class="job-row${isFailed ? " job-row--failed" : ""}" data-job-id="${escapeHtml(jobId)}" data-hardware="${escapeHtml(hardware)}" data-state="${escapeHtml(state)}">
        <th scope="row" class="job-name"><span class="job-name__raw">${escapeHtml(name)}</span><span class="job-name__meta">${metaHtml}${conditionalHtml}</span></th>
        <td>${statusBadge(state, badgeLabel)}</td>
        <td class="num">${escapeHtml(formatDuration(job.duration_minutes))}</td>
        <td class="num">${escapeHtml(testsText)}</td>
        <td class="job-files">${renderJobFiles(job, isFailed)}</td>
        <td class="job-links">${renderJobLinks(job)}</td>
      </tr>`;
}

/**
 * Render the job table for one run detail document. Optional `filters`
 * (`{hardware, onlyFailed}`) narrows the rows the same way as the matrix; when
 * filters are active a "Showing X of Y jobs" note is included. A run with no
 * jobs or no matching jobs renders an empty state instead of an empty table.
 */
export function renderRunJobs(runDetail, filters = {}) {
  const detail = runDetail && typeof runDetail === "object" ? runDetail : {};
  const allJobs = Array.isArray(detail.jobs) ? detail.jobs.filter(Boolean) : [];
  if (allJobs.length === 0) {
    return `<p class="state state--empty">No jobs were recorded for this run. The job list may have failed to fetch.</p>`;
  }
  const jobs = applyFilters(allJobs, filters || {});
  if (jobs.length === 0) {
    return `<p class="state state--empty">No jobs match the current filters (${allJobs.length} jobs in this run).</p>`;
  }
  const active = describeActiveFilters(filters);
  const noteHtml = active
    ? `<p class="run-jobs__note muted">Showing ${jobs.length} of ${allJobs.length} jobs · ${escapeHtml(active)}</p>`
    : "";
  const runId = detail.run_id === null || detail.run_id === undefined ? DASH : String(detail.run_id);
  const rows = jobs.map((job) => renderJobRow(job)).join("\n      ");
  return `${noteHtml}<table class="data-table run-jobs-table">
  <caption>Job results for run ${escapeHtml(runId)} · ${formatCountWord(allJobs.length, "job")}. File-level data comes from parsed job logs (TIMINGS, FAILED, Test Summary).</caption>
  <thead><tr><th scope="col">Job Name</th><th scope="col">Status</th><th scope="col">Duration</th><th scope="col">Tests</th><th scope="col">Files</th><th scope="col">Links</th></tr></thead>
  <tbody>
      ${rows}
  </tbody>
</table>`;
}

function summarizeTests(jobs) {
  let passed = 0;
  let total = 0;
  let knownJobs = 0;
  let unknownJobs = 0;
  for (const job of jobs) {
    if (!job || typeof job !== "object") continue;
    const known =
      job.tests_passed !== null &&
      job.tests_passed !== undefined &&
      job.tests_total !== null &&
      job.tests_total !== undefined;
    if (known) {
      passed += Number(job.tests_passed);
      total += Number(job.tests_total);
      knownJobs += 1;
    } else if (TEST_JOB_KINDS.has(job.kind)) {
      unknownJobs += 1;
    }
  }
  return { passed, total, knownJobs, unknownJobs };
}

function runSummaryState(record, jobs) {
  const hasRecordState =
    (record && record.status !== undefined) || (record && record.conclusion !== undefined);
  if (hasRecordState) {
    if (record.status && record.status !== "completed") return { state: "running", label: "Running" };
    if (record.conclusion === "success") return { state: "good", label: "Success" };
    if (FAIL_CONCLUSIONS.has(record.conclusion)) {
      return { state: "bad", label: formatConclusion(record.conclusion) };
    }
    if (record.conclusion === "cancelled") return { state: "warn", label: "Cancelled" };
    if (record.conclusion) return { state: "unknown", label: formatConclusion(record.conclusion) };
    return { state: "unknown", label: "Unknown" };
  }
  if (jobs.length > 0) {
    if (jobs.some((job) => job && job.status && job.status !== "completed")) {
      return { state: "running", label: "Running" };
    }
    if (jobs.some((job) => job && FAIL_CONCLUSIONS.has(job.conclusion))) {
      return { state: "bad", label: "Failure" };
    }
    if (jobs.every((job) => job && job.conclusion === "success")) {
      return { state: "good", label: "Success" };
    }
  }
  return { state: "unknown", label: "Unknown" };
}

/**
 * Render the Test Results summary for the selected run. `runDetail` may be
 * null when the run file is missing; `runRecord` is the Daily RunRecord (or
 * summary.latest) and carries created time, duration, and the Actions link.
 * Job counts and test totals fall back to the run record's embedded jobs.
 */
export function renderRunSummary(runDetail, runRecord, options = {}) {
  const detail = runDetail && typeof runDetail === "object" ? runDetail : null;
  const record = runRecord && typeof runRecord === "object" ? runRecord : {};
  const runIdValue = detail && detail.run_id !== undefined ? detail.run_id : record.run_id;
  if (runIdValue === null || runIdValue === undefined || runIdValue === "") {
    return `<p class="state state--empty">Select a run to view its job details.</p>`;
  }
  const runId = String(runIdValue);
  const lineLabel = options && options.lineLabel ? String(options.lineLabel) : "";
  const detailJobs = detail && Array.isArray(detail.jobs) ? detail.jobs.filter(Boolean) : null;
  const recordJobs = Array.isArray(record.jobs) ? record.jobs.filter(Boolean) : [];
  const jobs = detailJobs && detailJobs.length > 0 ? detailJobs : recordJobs;

  let passedJobs = 0;
  let failedJobs = 0;
  let runningJobs = 0;
  let otherJobs = 0;
  for (const job of jobs) {
    if (!job || typeof job !== "object") continue;
    if (job.status && job.status !== "completed") {
      runningJobs += 1;
    } else if (job.conclusion === "success") {
      passedJobs += 1;
    } else if (FAIL_CONCLUSIONS.has(job.conclusion)) {
      failedJobs += 1;
    } else {
      otherJobs += 1;
    }
  }
  let jobsText = "Jobs: —";
  if (jobs.length > 0) {
    const bits = [`${passedJobs} succeeded`, `${failedJobs} failed`];
    if (runningJobs > 0) bits.push(`${runningJobs} running`);
    if (otherJobs > 0) bits.push(`${otherJobs} other`);
    jobsText = `Jobs: ${bits.join(" · ")}`;
  }
  const tests = summarizeTests(jobs);
  let testsText = "Tests: —";
  if (tests.knownJobs > 0) {
    testsText = `Tests: ${tests.passed}/${tests.total}`;
    if (tests.unknownJobs > 0) {
      testsText += ` · ${formatCountWord(tests.unknownJobs, "job")} without counts`;
    }
  }
  const state = runSummaryState(record, jobs);
  const badge = statusBadge(state.state, state.label);
  const invalidBadge = record.valid === false ? ` ${statusBadge("unknown", "No valid jobs")}` : "";
  const runUrl = safeUrl(record.html_url);
  const actionsHtml = runUrl
    ? `<a class="run-link" href="${escapeHtml(runUrl)}" target="_blank" rel="noopener">Actions run</a>`
    : `<span class="muted">No link</span>`;
  const metaBits = [];
  metaBits.push(record.created_at ? `Created ${formatDateTime(record.created_at)} Asia/Shanghai` : "Created —");
  metaBits.push(`Duration ${formatDuration(record.duration_minutes)}`);
  metaBits.push(jobsText);
  metaBits.push(testsText);
  const headSha = (detail && detail.head_sha) || record.head_sha;
  if (headSha) {
    const shortSha = String(headSha).slice(0, 7);
    metaBits.push(`Head ${shortSha}`);
  }
  const attempt = detail && detail.run_attempt !== undefined ? detail.run_attempt : record.run_attempt;
  if (attempt !== null && attempt !== undefined) metaBits.push(`Attempt ${attempt}`);

  return `<div class="run-summary__head">
    <span class="run-summary__title">Run ${escapeHtml(runId)}${lineLabel ? ` <span class="muted">· ${escapeHtml(lineLabel)}</span>` : ""}</span>
    <span class="run-summary__tags">${badge}${invalidBadge}${actionsHtml}</span>
  </div>
  <p class="run-summary__meta">${metaBits.map((bit) => `<span>${escapeHtml(bit)}</span>`).join("")}</p>`;
}

/* --- matrix ----------------------------------------------------------------- */

function rowFailureInfo(row, cells) {
  const states = cells.map((cell) => (cell && cell.state !== null && cell.state !== undefined ? String(cell.state) : "unknown"));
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

function renderMatrixCell(cell, date) {
  if (!cell || typeof cell !== "object") {
    return `<td class="matrix-cell-wrap" data-date="${escapeHtml(date)}"><span class="matrix-cell cell--unknown" data-state="unknown" title="${escapeHtml(`${date}: Unknown`)}">Unknown</span></td>`;
  }
  const rawState = cell.state === null || cell.state === undefined ? "unknown" : String(cell.state);
  const aliased = MATRIX_ALIASES[rawState] || rawState;
  const key = MATRIX_CLASSES[aliased] ? aliased : "unknown";
  const label = MATRIX_LABELS[key] || "Unknown";
  const cellDate = cell.date ? String(cell.date) : date;
  const titleBits = [`${cellDate}: ${label}`];
  if (Array.isArray(cell.run_ids) && cell.run_ids.length > 0) {
    titleBits.push(`${formatCountWord(cell.run_ids.length, "run")} ${cell.run_ids.join(", ")}`);
  }
  if (Array.isArray(cell.job_ids) && cell.job_ids.length > 0) {
    titleBits.push(`${formatCountWord(cell.job_ids.length, "job")} ${cell.job_ids.join(", ")}`);
  }
  const hasTests =
    cell.tests_passed !== null &&
    cell.tests_passed !== undefined &&
    cell.tests_total !== null &&
    cell.tests_total !== undefined;
  if (hasTests) titleBits.push(`tests ${cell.tests_passed}/${cell.tests_total}`);
  const testsHtml = hasTests
    ? `<span class="matrix-cell__tests">${escapeHtml(`${cell.tests_passed}/${cell.tests_total}`)}</span>`
    : "";
  return `<td class="matrix-cell-wrap" data-date="${escapeHtml(cellDate)}" data-state="${escapeHtml(key)}"><span class="matrix-cell ${MATRIX_CLASSES[key]}" data-state="${escapeHtml(key)}" title="${escapeHtml(titleBits.join(" · "))}">${escapeHtml(label)}</span>${testsHtml}</td>`;
}

/**
 * Render the Job Status Matrix: rows are suite/case rows and columns are the
 * window dates. Each cell is state-coded (pass/fail/skip/missing/
 * not_scheduled/conditional/running) and shows its test counts when known.
 * Optional `options.lineLabels` maps line ids to human labels and
 * `options.emptyMessage` customizes the empty state.
 */
export function renderMatrix(matrix, options = {}) {
  const columns = matrix && Array.isArray(matrix.columns) ? matrix.columns : [];
  const rows = matrix && Array.isArray(matrix.rows) ? matrix.rows.filter(Boolean) : [];
  if (rows.length === 0) {
    const message = options && options.emptyMessage ? String(options.emptyMessage) : "No job rows are available for this window yet.";
    return `<p class="state state--empty">${escapeHtml(message)}</p>`;
  }
  if (columns.length === 0) {
    return `<p class="state state--empty">No dates are available for this matrix.</p>`;
  }
  const lineLabels = options && options.lineLabels && typeof options.lineLabels === "object" ? options.lineLabels : {};
  const headers = columns
    .map((date) => `<th scope="col"><time datetime="${escapeHtml(date)}">${escapeHtml(date)}</time></th>`)
    .join("");
  const body = rows
    .map((row) => {
      const cells = Array.isArray(row.cells) ? row.cells : [];
      const cellHtml = columns
        .map((date, index) => {
          const cell = cells.find((item) => item && item.date === date) || cells[index] || null;
          return renderMatrixCell(cell, date);
        })
        .join("");
      const failure = rowFailureInfo(row, cells);
      const metaBits = [];
      if (row.line_id) metaBits.push(lineLabels[row.line_id] || row.line_id);
      if (row.hardware !== null && row.hardware !== undefined && row.hardware !== "") {
        metaBits.push(formatHardware(row.hardware));
      }
      if (row.kind) metaBits.push(row.kind);
      const persistentBadge = failure.persistent
        ? ` <span class="badge badge--persistent" title="${escapeHtml(`Persistent failure: ${failure.failureCount} failed day(s) and ${failure.trailingFailStreak} consecutive failure(s) at the latest date in this window`)}">Persistent failure (${escapeHtml(failure.failureCount)} ${failure.failureCount === 1 ? "fail" : "fails"})</span>`
        : "";
      const conditionalBadge = row.conditional ? ` ${statusBadge("conditional")}` : "";
      const caseHtml = row.case ? `<span class="matrix-row__case">${escapeHtml(row.case)}</span>` : "";
      return `<tr class="matrix-row${failure.persistent ? " matrix-row--persistent" : ""}" data-line-id="${escapeHtml(row.line_id || "")}" data-hardware="${escapeHtml(row.hardware === null || row.hardware === undefined ? "" : row.hardware)}" data-conditional="${row.conditional ? "true" : "false"}" data-persistent="${failure.persistent ? "true" : "false"}">
      <th scope="row"><span class="matrix-row__suite">${escapeHtml(row.suite || DASH)}</span>${caseHtml}<span class="matrix-row__meta">${metaBits.map((bit) => escapeHtml(bit)).join(" · ")}</span>${persistentBadge}${conditionalBadge}</th>
      ${cellHtml}
    </tr>`;
    })
    .join("\n    ");
  return `<table class="matrix-table">
  <caption>Suite and job status by day for the selected window (${columns.length} days).</caption>
  <thead><tr><th scope="col">Suite / job</th>${headers}</tr></thead>
  <tbody>
    ${body}
  </tbody>
</table>`;
}

/* --- trend ------------------------------------------------------------------ */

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

function isScheduleRun(run) {
  return !run || run.event === undefined || run.event === "schedule";
}

/**
 * Build the pass-rate trend for test lines only. Each point is the run-based
 * pass rate for completed valid scheduled runs on that local date
 * (passed / (passed + failed) * 100), matching the line-card pass-rate
 * definition. Days without completed valid runs are null, never 0. The
 * image_build line is excluded. Returns `{labels, series}` where each series
 * item is `{line_id, label, kind, data, counts}` and `counts[i]` is
 * `{passed, failed}` for tooltips.
 */
export function trendSeries(status) {
  const daily =
    status && status.health && Array.isArray(status.health.daily) ? status.health.daily : [];
  const workflows =
    status && status.workflows && typeof status.workflows === "object" ? status.workflows : {};
  const summary =
    status && status.health && status.health.summary && typeof status.health.summary === "object"
      ? status.health.summary
      : {};
  const labels = daily.map((entry) => (entry && entry.date ? String(entry.date) : ""));
  const lineIds = [];
  const seen = new Set();
  const consider = (lineId) => {
    if (!lineId || seen.has(lineId)) return;
    seen.add(lineId);
    const workflow = workflows[lineId] || {};
    const info = summary[lineId] || {};
    const kind = workflow.kind || info.kind || "";
    if (kind === "image_build") return;
    lineIds.push(lineId);
  };
  Object.keys(workflows).forEach(consider);
  Object.keys(summary).forEach(consider);
  for (const entry of daily) {
    if (entry && entry.workflows && typeof entry.workflows === "object") {
      Object.keys(entry.workflows).forEach(consider);
    }
  }
  const series = lineIds.map((lineId) => {
    const workflow = workflows[lineId] || {};
    const info = summary[lineId] || {};
    const data = [];
    const counts = [];
    for (const entry of daily) {
      const block = entry && entry.workflows ? entry.workflows[lineId] : null;
      const runs = block && Array.isArray(block.runs) ? block.runs : [];
      let passed = 0;
      let failed = 0;
      for (const run of runs) {
        if (!run || !isScheduleRun(run) || run.valid !== true) continue;
        if (run.status !== "completed") continue;
        if (run.conclusion === "success") passed += 1;
        else if (FAIL_CONCLUSIONS.has(run.conclusion)) failed += 1;
      }
      const total = passed + failed;
      data.push(total > 0 ? Math.round((passed / total) * 1000) / 10 : null);
      counts.push({ passed, failed });
    }
    return {
      line_id: lineId,
      label: workflow.label || info.label || lineId,
      kind: "test",
      data,
      counts,
    };
  });
  return { labels, series };
}

/* --- run selection and filtering -------------------------------------------- */

/**
 * Flatten the scheduled runs of one line from `health.daily`, newest first.
 * Each returned run carries the DailyEntry `date` it was attributed to.
 */
export function lineRuns(status, lineId) {
  const daily =
    status && status.health && Array.isArray(status.health.daily) ? status.health.daily : [];
  const runs = [];
  for (const entry of daily) {
    const block = entry && entry.workflows && lineId ? entry.workflows[lineId] : null;
    const blockRuns = block && Array.isArray(block.runs) ? block.runs : [];
    for (const run of blockRuns) {
      if (!run || !isScheduleRun(run)) continue;
      runs.push({ ...run, date: entry.date });
    }
  }
  runs.sort(compareRunsDesc);
  return runs;
}

/**
 * Pick the latest valid scheduled run (the auto-selected run for a line).
 * In-progress valid runs qualify, matching the LineSummary.latest rule; a run
 * with `valid: false` never qualifies.
 */
export function pickLatestValidRun(runs) {
  if (!Array.isArray(runs)) return null;
  const valid = runs.filter((run) => run && run.valid === true && isScheduleRun(run));
  if (valid.length === 0) return null;
  valid.sort(compareRunsDesc);
  return valid[0];
}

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
 * Filter matrix rows or job rows. `filters` may contain:
 *   - `line`: keep rows whose `line_id` equals the value (rows without a
 *     `line_id` are unaffected);
 *   - `hardware`: keep rows whose `hardware` matches (case-insensitive; null
 *     hardware rows are dropped while a hardware filter is active);
 *   - `onlyFailed`: keep abnormal rows — a matrix row with any fail, missing,
 *     or running cell, or a job that is not a completed success.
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

/* --- warnings, explanation, banners ----------------------------------------- */

/**
 * Render the contract warnings list as warning banners (code, message, source,
 * timestamp). Returns "" when there is nothing to show.
 */
export function renderWarnings(warnings) {
  const list = Array.isArray(warnings) ? warnings.filter((warning) => warning && (warning.message || warning.code)) : [];
  if (list.length === 0) return "";
  return list
    .map((warning) => {
      const title = warning.code ? escapeHtml(warning.code) : "Warning";
      const source = warning.source ? escapeHtml(warning.source) : DASH;
      return `<div class="banner banner--warning" role="note"><span class="banner__title">${title}</span><span>${escapeHtml(warning.message || "")}</span><span class="banner__meta">Source: ${source} · ${escapeHtml(formatDateTime(warning.at))} Asia/Shanghai</span></div>`;
    })
    .join("\n");
}

/**
 * Render the dynamic line list for the explanation section from
 * `status.workflows`: each line's label, id, and whether it is the image
 * build line. Returns "" when no workflows are configured.
 */
export function renderExplanationLines(workflows) {
  const entries = workflows && typeof workflows === "object" ? Object.entries(workflows) : [];
  if (entries.length === 0) return "";
  return entries
    .map(([lineId, workflow]) => {
      const info = workflow && typeof workflow === "object" ? workflow : {};
      const label = info.label || lineId;
      const kind = info.kind === "image_build" ? "image build line" : "test line";
      return `<li><span class="explanation-lines__label">${escapeHtml(label)}</span> <code>${escapeHtml(lineId)}</code> <span class="muted">— ${escapeHtml(kind)}</span></li>`;
    })
    .join("");
}

/**
 * Render a banner for loading / info / warning / error states. `extraHtml` is
 * appended verbatim so callers can add action buttons; all text arguments are
 * escaped.
 */
export function renderBanner(kind, title, message, extraHtml = "") {
  const allowed = ["info", "loading", "warning", "error"];
  const tone = allowed.includes(kind) ? kind : "info";
  const parts = [`<div class="banner banner--${tone}">`];
  if (title) parts.push(`<span class="banner__title">${escapeHtml(title)}</span>`);
  if (message) parts.push(`<span>${escapeHtml(message)}</span>`);
  if (extraHtml) parts.push(extraHtml);
  parts.push("</div>");
  return parts.join("");
}

/** Line colors for the local Chart.js trend (index-matched to test lines). */
export function trendColor(index) {
  const position = Number(index) || 0;
  return TREND_COLORS[((position % TREND_COLORS.length) + TREND_COLORS.length) % TREND_COLORS.length];
}

/* --- AMD-style dashboard helpers -------------------------------------------- */

function lineWorkflowMeta(lineId, workflows, summary) {
  const workflow = workflows && typeof workflows === "object" ? workflows[lineId] || {} : {};
  const info = summary && typeof summary === "object" ? summary[lineId] || {} : {};
  return {
    workflow,
    info,
    label: info.label || workflow.label || lineId,
    kind: workflow.kind || info.kind || "",
  };
}

function rateTone(passed, completed) {
  if (!completed || completed <= 0) return "";
  const share = passed / completed;
  if (share >= 0.9) return "good";
  if (share < 0.5) return "bad";
  return "warn";
}

function runPassStats(runs) {
  let passed = 0;
  let failed = 0;
  let running = 0;
  for (const run of runs) {
    if (!run || typeof run !== "object") continue;
    if (run.status && run.status !== "completed") {
      running += 1;
      continue;
    }
    if (run.conclusion === "success") passed += 1;
    else if (FAIL_CONCLUSIONS.has(run.conclusion)) failed += 1;
  }
  return { passed, failed, running, completed: passed + failed };
}

function runsDuration(runs) {
  let total = 0;
  let known = false;
  for (const run of runs) {
    const minutes = toNumberOrNull(run && run.duration_minutes);
    if (minutes !== null && minutes >= 0) {
      total += minutes;
      known = true;
    }
  }
  return { total, known };
}

function orderedDailyEntries(status) {
  const daily =
    status && status.health && Array.isArray(status.health.daily)
      ? status.health.daily.filter(Boolean)
      : [];
  return [...daily].sort((left, right) =>
    String((right && right.date) || "").localeCompare(String((left && left.date) || "")),
  );
}

function blockFor(dailyEntry, lineId) {
  if (!dailyEntry || !dailyEntry.workflows || typeof dailyEntry.workflows !== "object") return null;
  const block = dailyEntry.workflows[lineId];
  return block && typeof block === "object" ? block : null;
}

function blockHasRuns(block) {
  if (!block || typeof block !== "object") return false;
  const runs = Array.isArray(block.runs) ? block.runs.filter(Boolean) : [];
  return toCount(block.run_count) > 0 || runs.length > 0;
}

/**
 * Return the six compact overview KPIs for the selected line's latest day with
 * data (newest date first). Job counts are `—` when `jobs_total` is 0 or the
 * job list was not fetched; test counts are `—` for the image build line and
 * when no parsed test counts exist. Pass rate follows the contract:
 * completed valid scheduled runs, passed / (passed + failed).
 */
export function overviewKpis(status, lineId) {
  const doc = status && typeof status === "object" ? status : null;
  const id = lineId === null || lineId === undefined ? "" : String(lineId);
  const workflows =
    doc && doc.workflows && typeof doc.workflows === "object" ? doc.workflows : {};
  const summary =
    doc && doc.health && doc.health.summary && typeof doc.health.summary === "object"
      ? doc.health.summary
      : {};
  const meta = lineWorkflowMeta(id, workflows, summary);
  const isBuild = meta.kind === "image_build";
  const timezone = (doc && doc.timezone) || "Asia/Shanghai";
  const ordered = orderedDailyEntries(doc);
  if (!doc || !id || ordered.length === 0) {
    return {
      lineId: id,
      label: meta.label,
      kind: meta.kind,
      isBuild,
      date: "",
      timezone,
      hasRuns: false,
      passRate: DASH,
      completedRuns: 0,
      kpis: [],
    };
  }
  const dayEntry =
    ordered.find((entry) => blockHasRuns(blockFor(entry, id))) ||
    ordered.find((entry) => blockFor(entry, id) !== null) ||
    ordered[0] ||
    null;
  const block = (dayEntry && blockFor(dayEntry, id)) || {};
  const allRuns = Array.isArray(block.runs)
    ? block.runs.filter(Boolean).filter(isScheduleRun)
    : [];
  const validRuns = allRuns.filter((run) => run.valid === true);
  const runCount =
    block.run_count !== null &&
    block.run_count !== undefined &&
    Number.isFinite(Number(block.run_count))
      ? Number(block.run_count)
      : allRuns.length;
  const hasRuns = runCount > 0 || allRuns.length > 0;
  const jobsTotal = toCount(block.jobs_total);
  const jobsKnown = jobsTotal > 0;
  const jobsPassed = toCount(block.jobs_passed);
  const jobsFailed = toCount(block.jobs_failed);
  const jobsSkipped = toCount(block.jobs_skipped);
  const knownTestJobs = toNumberOrNull(block.tests_known_jobs);
  const unknownTestJobs = toCount(block.tests_unknown_jobs);
  const testsPassedRaw = toNumberOrNull(block.tests_passed);
  const testsTotalRaw = toNumberOrNull(block.tests_total);
  const hasKnownTests =
    !isBuild &&
    knownTestJobs !== null &&
    knownTestJobs > 0 &&
    testsPassedRaw !== null &&
    testsTotalRaw !== null;
  const stats = runPassStats(validRuns);
  const duration = runsDuration(validRuns);
  const rate = stats.completed > 0 ? formatPercent(stats.passed, stats.completed) : DASH;
  const tone = rateTone(stats.passed, stats.completed);
  const date = dayEntry && dayEntry.date ? String(dayEntry.date) : "";
  const jobsUnknownTitle = hasRuns
    ? "Job list was not fetched; job counts are unknown and shown as —."
    : "No jobs recorded for this day.";
  const jobsTitle = jobsKnown
    ? `${jobsPassed} passed, ${jobsFailed} failed, ${jobsSkipped} skipped of ${jobsTotal} jobs.`
    : jobsUnknownTitle;
  const testsTitle = isBuild
    ? "Image build line: build and merge jobs have no test counts."
    : hasKnownTests
      ? "Sum of parsed Test Summary counts across test jobs in this day's runs."
      : "No parsed test counts (logs missing, unparsed, or not fetched); shown as —, never 0.";
  const rateTitle = isBuild
    ? "Build success rate: completed valid image build runs, passed / (passed + failed)."
    : "Pass rate: completed valid scheduled runs, passed / (passed + failed).";
  const testSub = isBuild
    ? "build line — no tests"
    : unknownTestJobs > 0
      ? `${formatCountWord(unknownTestJobs, "job")} unknown`
      : hasKnownTests
        ? "parsed from logs"
        : "no parsed counts";
  const kpis = [
    {
      key: "jobs-passed",
      label: "Jobs Passed",
      value: jobsKnown ? `${jobsPassed}/${jobsTotal}` : DASH,
      sub: jobsKnown ? `of ${jobsTotal} jobs` : hasRuns ? "job list unavailable" : "no jobs",
      tone: "",
      title: jobsTitle,
    },
    {
      key: "failed",
      label: "Failed",
      value: jobsKnown ? String(jobsFailed) : DASH,
      sub: jobsKnown ? (jobsFailed === 0 ? "none" : "failed") : "job list unavailable",
      tone: jobsKnown && jobsFailed > 0 ? "bad" : "",
      title: jobsTitle,
    },
    {
      key: "skip-cncl",
      label: "Skip/Cncl",
      value: jobsKnown ? String(jobsSkipped) : DASH,
      sub: jobsKnown ? "skipped" : "job list unavailable",
      tone: "",
      title: jobsKnown
        ? `${jobsSkipped} skipped job${jobsSkipped === 1 ? "" : "s"}; cancelled/other conclusions count in the job total, not here.`
        : jobsUnknownTitle,
    },
    {
      key: "tests-passed",
      label: "Tests Passed",
      value: hasKnownTests ? `${testsPassedRaw}/${testsTotalRaw}` : DASH,
      sub: testSub,
      tone: "",
      title: testsTitle,
    },
    {
      key: "pass-rate",
      label: isBuild ? "Build Rate" : "Pass Rate",
      value: rate,
      sub: stats.completed > 0 ? `${stats.passed}/${stats.completed} runs` : "no completed runs",
      tone,
      title: rateTitle,
    },
    {
      key: "duration",
      label: "Duration",
      value: duration.known ? formatDuration(duration.total) : DASH,
      sub: duration.known
        ? `${formatCountWord(validRuns.length, "run")} total`
        : "no run duration",
      tone: "",
      title: duration.known
        ? `Total duration of the ${formatCountWord(validRuns.length, "valid run")} on this day.`
        : "Run duration is unknown (no run duration recorded).",
    },
  ];
  return {
    lineId: id,
    label: meta.label,
    kind: meta.kind,
    isBuild,
    date,
    timezone,
    hasRuns,
    passRate: rate,
    completedRuns: stats.completed,
    kpis,
  };
}

/** Render the selected line's latest-day KPI cards (caption + six cards). */
export function renderOverviewKpis(status, lineId) {
  const data = overviewKpis(status, lineId);
  if (!data || !Array.isArray(data.kpis) || data.kpis.length === 0) {
    return `<p class="state state--empty">Select a workflow line to see its latest-day KPIs.</p>`;
  }
  const dayText = data.hasRuns
    ? `latest day <strong>${escapeHtml(data.date || DASH)}</strong>`
    : "no runs in this window";
  const caption = `<p class="kpi-caption"><strong>${escapeHtml(data.label || DASH)}</strong> · ${dayText} <span class="muted">(${escapeHtml(data.timezone || "Asia/Shanghai")})</span></p>`;
  const cards = data.kpis
    .map((kpi) => {
      const toneClass = kpi.tone ? ` kpi--${kpi.tone}` : "";
      const title = kpi.title ? ` title="${escapeHtml(kpi.title)}"` : "";
      const sub = kpi.sub ? `<span class="kpi__sub">${escapeHtml(kpi.sub)}</span>` : "";
      return `<div class="kpi${toneClass}" data-kpi="${escapeHtml(kpi.key)}"${title}><span class="kpi__label">${escapeHtml(kpi.label)}</span><span class="kpi__value">${escapeHtml(kpi.value)}</span>${sub}</div>`;
    })
    .join("");
  return `${caption}<div class="kpi-grid">${cards}</div>`;
}

/**
 * Render the compact line-health chip row: label, status dot + badge, pass
 * (or build) rate, and slot-coverage details. Each chip is a button carrying
 * `data-line-chip` / `data-line-id` so the controller can select that line.
 * `context` accepts `{workflows, matrix, selectedLine}`.
 */
export function renderLineChips(summary, context = {}) {
  const entries = summary && typeof summary === "object" ? Object.entries(summary) : [];
  if (entries.length === 0) {
    return `<p class="state state--empty">No workflow lines are configured in this snapshot.</p>`;
  }
  const workflows =
    context && context.workflows && typeof context.workflows === "object" ? context.workflows : {};
  const matrix = context && context.matrix ? context.matrix : null;
  const selectedLine = context && context.selectedLine ? String(context.selectedLine) : "";
  return entries
    .map(([lineId, rawEntry]) => {
      const entry = rawEntry && typeof rawEntry === "object" ? rawEntry : {};
      const meta = lineWorkflowMeta(lineId, workflows, summary);
      const isBuild = meta.kind === "image_build";
      const state = lineState(lineId, entry, { matrix });
      const stateClass = CARD_STATE_CLASSES[state] || "unknown";
      const coverage = slotCoverageOf(entry);
      const expected = coverage ? toCount(coverage.expected) : 0;
      const met = coverage ? toCount(coverage.met) : 0;
      const missed = coverage ? toCount(coverage.missed) : 0;
      const pending = coverage ? toCount(coverage.pending) : 0;
      const missedDetails = coverage ? slotsText(coverage, "missed_slots") : "";
      const rateLabel = isBuild ? "Build rate" : "Pass rate";
      const rateValue = formatPercent(entry.pass_rate);
      const titleBits = [meta.label, `${rateLabel} ${rateValue}`];
      let slotBits = "";
      if (coverage) {
        const parts = [];
        if (missed > 0) {
          parts.push(
            `<span class="badge badge--missed line-chip__missed" title="${escapeHtml(`Missed slots: ${missed}${missedDetails ? ` (${missedDetails})` : ""}`)}">Missed slots: ${missed}</span>`,
          );
          titleBits.push(`Missed slots: ${missed}${missedDetails ? ` (${missedDetails})` : ""}`);
        }
        if (expected > 0) {
          parts.push(`<span class="line-chip__slots">Slots met: ${met}/${expected}</span>`);
          titleBits.push(`Slots met: ${met}/${expected}`);
        } else {
          parts.push(`<span class="line-chip__slots">No expected slots</span>`);
          titleBits.push("No expected slots in window");
        }
        if (pending > 0) {
          parts.push(`<span class="line-chip__slots">${formatCountWord(pending, "slot")} pending</span>`);
          titleBits.push(`${formatCountWord(pending, "slot")} pending`);
        }
        slotBits = parts.join(" ");
      } else {
        slotBits = `<span class="line-chip__slots">Slot coverage: ${DASH}</span>`;
        titleBits.push("Slot coverage unavailable");
      }
      titleBits.push(`Status: ${BADGE_LABELS[state] || state}`);
      const selected = selectedLine === lineId;
      const buildTag = isBuild ? ` <span class="tag tag--build">Image build</span>` : "";
      return `<button type="button" class="line-chip line-chip--${stateClass}${selected ? " is-selected" : ""}${isBuild ? " line-chip--build" : ""}" data-line-chip data-line-id="${escapeHtml(lineId)}" data-state="${escapeHtml(state)}" aria-pressed="${selected ? "true" : "false"}" title="${escapeHtml(titleBits.join(" · "))}">
  <span class="line-chip__top"><span class="line-chip__dot" aria-hidden="true"></span><span class="line-chip__label">${escapeHtml(meta.label)}${buildTag}</span>${statusBadge(state)}</span>
  <span class="line-chip__stats"><span class="line-chip__rate"><span class="line-chip__k">${escapeHtml(rateLabel)}</span> <strong>${escapeHtml(rateValue)}</strong></span> ${slotBits}</span>
</button>`;
    })
    .join("\n");
}

function dailyRunChip(lineId, run) {
  const runId = run && run.run_id !== null && run.run_id !== undefined ? String(run.run_id) : "";
  const runNumber =
    run && run.run_number !== null && run.run_number !== undefined ? String(run.run_number) : "";
  const when = formatDateTime(run && run.created_at);
  const ongoing = Boolean(run && run.status && run.status !== "completed");
  const conclusion = ongoing ? "Running" : formatConclusion(run && run.conclusion);
  const tone = ongoing
    ? "running"
    : run && run.conclusion === "success"
      ? "good"
      : run && FAIL_CONCLUSIONS.has(run.conclusion)
        ? "bad"
        : "unknown";
  const label = runNumber ? `run #${runNumber}` : `run ${runId || DASH}`;
  const title = `Open run ${runId || DASH} · ${when} · ${conclusion}`;
  const aria = `Open run ${runId || "unknown"} from ${when}`;
  return `<button type="button" class="run-chip run-chip--${tone}" data-select-line="${escapeHtml(lineId)}" data-select-run="${escapeHtml(runId)}" title="${escapeHtml(title)}" aria-label="${escapeHtml(aria)}">${escapeHtml(label)}</button>`;
}

/**
 * Render the AMD-style Daily Run Overview: dates descending, one row per
 * workflow line per date, with Date / Workflow / Jobs Passed / Failed /
 * Skip/Cncl / Tests Passed / Pass Rate / Duration columns. Each row carries
 * `slot_coverage` (missed-slot badges with local times) and run buttons that
 * select that line/run. Job counts are `—` when `jobs_total` is 0 (including
 * a day with runs whose job list was not fetched); test counts are `—` for
 * the build line and when no parsed counts exist.
 */
export function renderDailyOverview(status, options = {}) {
  const daily = orderedDailyEntries(status);
  if (daily.length === 0) {
    return `<p class="state state--empty">No daily overview data is available for this window yet. Run the collector and rebuild the snapshot.</p>`;
  }
  const workflows =
    status && status.workflows && typeof status.workflows === "object" ? status.workflows : {};
  const summary =
    status && status.health && status.health.summary && typeof status.health.summary === "object"
      ? status.health.summary
      : {};
  const lineIds = dailyLineIds(status);
  if (lineIds.length === 0) {
    return `<p class="state state--empty">The daily overview has no configured workflow lines.</p>`;
  }
  const selectedLine = options && options.selectedLine ? String(options.selectedLine) : "";
  const timezone = (status && status.timezone) || (daily[0] && daily[0].timezone) || "Asia/Shanghai";
  const rowsHtml = daily
    .map((entry) => {
      const date = entry && entry.date ? String(entry.date) : "";
      const blocks =
        entry && entry.workflows && typeof entry.workflows === "object" ? entry.workflows : {};
      return lineIds
        .map((lineId, index) => {
          const workflow = workflows[lineId] || {};
          const info = summary[lineId] || {};
          const label = workflow.label || info.label || lineId;
          const kind = workflow.kind || info.kind || "";
          const isBuild = kind === "image_build";
          const block =
            blocks[lineId] && typeof blocks[lineId] === "object" ? blocks[lineId] : {};
          const allRuns = Array.isArray(block.runs)
            ? block.runs.filter(Boolean).filter(isScheduleRun)
            : [];
          const validRuns = allRuns.filter((run) => run.valid === true);
          const runCount =
            block.run_count !== null &&
            block.run_count !== undefined &&
            Number.isFinite(Number(block.run_count))
              ? Number(block.run_count)
              : allRuns.length;
          const hasRuns = runCount > 0 || allRuns.length > 0;
          const coverage = slotCoverageOf(block);
          const missed = coverage ? toCount(coverage.missed) : 0;
          const missedDetails = coverage ? slotsText(coverage, "missed_slots") : "";
          const jobsTotal = toCount(block.jobs_total);
          const jobsKnown = jobsTotal > 0;
          const jobsPassed = toCount(block.jobs_passed);
          const jobsFailed = toCount(block.jobs_failed);
          const jobsSkipped = toCount(block.jobs_skipped);
          const jobsOther = Math.max(0, jobsTotal - jobsPassed - jobsFailed - jobsSkipped);
          const jobsTitle = jobsKnown
            ? `${jobsPassed} passed, ${jobsFailed} failed, ${jobsSkipped} skipped${jobsOther > 0 ? `, ${jobsOther} other` : ""} of ${jobsTotal} jobs.`
            : hasRuns
              ? "Job list was not fetched; job counts are unknown and shown as —."
              : "No jobs recorded for this day.";
          const knownTestJobs = toNumberOrNull(block.tests_known_jobs);
          const unknownTestJobs = toCount(block.tests_unknown_jobs);
          const testsPassedRaw = toNumberOrNull(block.tests_passed);
          const testsTotalRaw = toNumberOrNull(block.tests_total);
          const hasKnownTests =
            !isBuild &&
            knownTestJobs !== null &&
            knownTestJobs > 0 &&
            testsPassedRaw !== null &&
            testsTotalRaw !== null;
          const testsValue = hasKnownTests ? `${testsPassedRaw}/${testsTotalRaw}` : DASH;
          const testsTitle = isBuild
            ? "Build line: build and merge jobs have no test counts."
            : hasKnownTests
              ? "Sum of parsed Test Summary counts across test jobs in this day's runs."
              : "Test counts are unavailable (logs missing or unparsed) and are never shown as 0.";
          const testsSub =
            !isBuild && unknownTestJobs > 0
              ? `<span class="cell-sub">${escapeHtml(formatCountWord(unknownTestJobs, "job"))} unknown</span>`
              : "";
          const stats = runPassStats(validRuns);
          const duration = runsDuration(validRuns);
          const rate = stats.completed > 0 ? formatPercent(stats.passed, stats.completed) : DASH;
          const rateToneClass = rateTone(stats.passed, stats.completed);
          const rateTitle = isBuild
            ? "Build success rate: completed valid image build runs, passed / (passed + failed)."
            : "Pass rate: completed valid scheduled runs, passed / (passed + failed).";
          const durationValue = duration.known ? formatDuration(duration.total) : DASH;
          const durationTitle = duration.known
            ? `Total duration of the ${formatCountWord(validRuns.length, "valid run")} on this day.`
            : "Run duration is unknown (no run duration recorded).";
          const runsSorted = [...allRuns].sort(compareRunsDesc);
          const runButtons =
            runsSorted.length > 0
              ? `<span class="daily-runs">${runsSorted.map((run) => dailyRunChip(lineId, run)).join(" ")}</span>`
              : "";
          const missedBadge =
            missed > 0
              ? `<span class="badge badge--missed daily-missed" title="${escapeHtml(`Missed slots: ${missed}${missedDetails ? ` (${missedDetails})` : ""}`)}">Missed slots: ${missed}</span>`
              : "";
          const ongoing = Boolean(
            block.ongoing ||
              block.has_ongoing ||
              allRuns.some((run) => run.status && run.status !== "completed"),
          );
          const runningBadge = ongoing ? ` ${statusBadge("running")}` : "";
          const selectedClass = selectedLine === lineId ? " is-selected" : "";
          const emptyClass = hasRuns ? "" : " daily-row--empty";
          const dateCell =
            index === 0
              ? `<th scope="rowgroup" class="daily-date" rowspan="${lineIds.length}"><time datetime="${escapeHtml(date)}">${escapeHtml(date)}</time></th>`
              : "";
          return `<tr class="daily-row${selectedClass}${emptyClass}" data-daily-line="${escapeHtml(lineId)}" data-date="${escapeHtml(date)}" data-line-id="${escapeHtml(lineId)}">
        ${dateCell}
        <td class="daily-workflow"><button type="button" class="link-button daily-workflow__label" data-select-line="${escapeHtml(lineId)}" title="Select ${escapeHtml(label)}">${escapeHtml(label)}</button>${isBuild ? ` <span class="tag tag--build">Image build</span>` : ""}${runButtons}${runningBadge}${missedBadge}</td>
        <td class="num" title="${escapeHtml(jobsTitle)}">${escapeHtml(jobsKnown ? String(jobsPassed) : DASH)}</td>
        <td class="num" title="${escapeHtml(jobsTitle)}">${escapeHtml(jobsKnown ? String(jobsFailed) : DASH)}</td>
        <td class="num" title="${escapeHtml(jobsTitle)}">${escapeHtml(jobsKnown ? String(jobsSkipped) : DASH)}</td>
        <td class="num" title="${escapeHtml(testsTitle)}">${escapeHtml(testsValue)}${testsSub}</td>
        <td class="num"><span class="rate${rateToneClass ? ` rate--${rateToneClass}` : ""}" title="${escapeHtml(rateTitle)}">${escapeHtml(rate)}</span></td>
        <td class="num" title="${escapeHtml(durationTitle)}">${escapeHtml(durationValue)}</td>
      </tr>`;
        })
        .join("\n      ");
    })
    .join("\n      ");
  return `<table class="data-table daily-overview-table">
  <caption>Daily run overview · ${daily.length}-day window · newest first, grouped by start date in ${escapeHtml(timezone)} · one row per workflow line per date</caption>
  <thead><tr><th scope="col">Date</th><th scope="col">Workflow</th><th scope="col" class="num">Jobs Passed</th><th scope="col" class="num">Failed</th><th scope="col" class="num" title="Jobs skipped or cancelled">Skip/<wbr>Cncl</th><th scope="col" class="num" title="Tests passed / total, from parsed job logs">Tests Passed</th><th scope="col" class="num">Pass Rate</th><th scope="col" class="num">Duration</th></tr></thead>
  <tbody>
      ${rowsHtml}
  </tbody>
</table>`;
}

/**
 * Render the single compact, collapsed warning strip used in place of stacked
 * warning banners. Shows the count, a degraded-snapshot tag/hint, and every
 * warning's code, message, source, and local time. Returns "" when there are
 * no warnings and the snapshot is not degraded.
 */
export function renderWarningStrip(warnings, options = {}) {
  const list = Array.isArray(warnings)
    ? warnings.filter((warning) => warning && (warning.message || warning.code))
    : [];
  const degraded = Boolean(options && options.degraded);
  if (list.length === 0 && !degraded) return "";
  const generated = options && options.generatedAt ? String(options.generatedAt) : "";
  const timezone = (options && options.timezone) || "Asia/Shanghai";
  const generatedBit =
    generated && generated !== DASH ? ` (${escapeHtml(generated)} ${escapeHtml(timezone)})` : "";
  const title = list.length > 0 ? `Data warnings (${list.length})` : "Degraded snapshot";
  const tag = degraded && list.length > 0 ? `<span class="warning-strip__tag">Degraded snapshot</span>` : "";
  const hint = degraded
    ? list.length > 0
      ? "Some logs or job details were unavailable; test counts may show —."
      : "Some logs or job details were unavailable."
    : "Some data was unavailable for this snapshot.";
  const items = list
    .map((warning) => {
      const code = warning.code ? escapeHtml(warning.code) : "Warning";
      const source = warning.source ? escapeHtml(warning.source) : DASH;
      return `<li class="warning-strip__item"><span class="badge badge--warn">${code}</span><span class="warning-strip__message">${escapeHtml(warning.message || "")}</span><span class="warning-strip__meta">Source: ${source} · ${escapeHtml(formatDateTime(warning.at))} ${escapeHtml(timezone)}</span></li>`;
    })
    .join("");
  const degradedHtml = degraded
    ? `<p class="warning-strip__degraded">Some logs or job details were unavailable when this static snapshot was generated${generatedBit}. Test counts and file-level results may be missing and are shown as —; job conclusions and links are kept.</p>`
    : "";
  const listHtml = items ? `<ul class="warning-strip__list">${items}</ul>` : "";
  return `<details class="warning-strip"${degraded ? ' data-degraded="true"' : ""}>
  <summary class="warning-strip__summary"><span class="warning-strip__icon" aria-hidden="true">!</span><span class="warning-strip__title">${escapeHtml(title)}</span>${tag}<span class="warning-strip__hint">${escapeHtml(hint)}</span></summary>
  <div class="warning-strip__body">${degradedHtml}${listHtml}</div>
</details>`;
}
