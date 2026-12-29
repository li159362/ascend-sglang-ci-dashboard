/* Pure render helpers for the Summary page.
 *
 * The Summary page mirrors AMD's /summary/ cards and "Needs attention" panel,
 * but reads only the JSON the four existing NPU pages already publish:
 *   Coverage   /api/coverage/overview.json
 *   Nightly CI /api/nightly-ci/status-days-7.json
 *   Day-0      /api/day0/status.json
 *   NPU PRs    /api/npu-prs/open.json, merged-trend.json, upstream.json
 * There is no summary collector and no summary API payload.
 *
 * Every value is derived from those payloads; missing or pending inputs show
 * an honest pending / "—" state, never a fabricated 0. The DOM controller
 * lives in summary.js so this module can be unit-tested under Node.
 */
import { allDisabledRegistrations, allRegistrations } from "./coverage-render.js";

export const SUMMARY_WINDOW_DAYS = 7;
export const SUMMARY_SOURCES = [
  {
    key: "coverage",
    urls: ["/api/coverage/overview.json"],
  },
  {
    key: "nightly",
    urls: ["/api/nightly-ci/status-days-7.json"],
  },
  {
    key: "day0",
    urls: ["/api/day0/status.json"],
  },
  {
    key: "npu-prs",
    urls: ["/api/npu-prs/open.json", "/api/npu-prs/merged-trend.json"],
    optional: ["/api/npu-prs/upstream.json"],
  },
];

export const WF_ORDER = ["npu_nightly", "npu_nightly_pr", "npu_image"];
export const NIGHTLY_HEADLINE = "npu_nightly";

const LEVEL_RANK = { unknown: 0, good: 1, running: 1.5, warn: 2, bad: 3 };

export function escapeHtml(value) {
  return String(value === null || value === undefined ? "" : value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[char]);
}

function finite(value) {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function fmt(value) {
  const number = finite(value);
  return number === null ? "—" : Math.round(number).toLocaleString("en-US");
}

function pct(passed, total) {
  const p = finite(passed);
  const t = finite(total);
  return p !== null && t !== null && t > 0 ? Math.round((p / t) * 100) : null;
}

export function passRateLevel(rate) {
  if (rate === null || rate === undefined) return "unknown";
  return rate > 90 ? "good" : rate >= 70 ? "warn" : "bad";
}

function levelText(level, html) {
  const cls = {
    good: "text-success",
    warn: "text-warning-emphasis",
    bad: "text-danger",
    running: "text-primary",
  }[level] || "";
  return `<span class="${cls}">${html}</span>`;
}

export function worst(levels) {
  return levels.reduce((a, b) => (LEVEL_RANK[b] > LEVEL_RANK[a] ? b : a), "unknown");
}

export function whileRunning(level, running) {
  return running && level !== "good" ? "running" : level;
}

function link(url, html, cls) {
  if (!/^https:\/\//.test(url || "")) return html;
  return `<a href="${escapeHtml(url)}" target="_blank" rel="noopener" class="${cls || "text-decoration-none"}">${html}</a>`;
}

function row(label, value, title) {
  const attr = title ? ` title="${escapeHtml(title)}"` : "";
  return `<div class="sum-row"${attr}><span>${label}</span><span>${value}</span></div>`;
}

function cap(text) {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

function labelOf(data, key) {
  const names = (data && data.workflows) || {};
  const meta = names[key];
  return meta && meta.label ? meta.label : key;
}

function shortLabel(data, key) {
  return labelOf(data, key)
    .replace(/\s*\(NPU\)\s*$/, "")
    .replace(/\s+Nightly$/, "");
}

/* --- Coverage --------------------------------------------------------------- */

export function renderCoverage(data, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const href = typeof opts.href === "function" ? opts.href : (path) => path;
  const s = (data && data.summary) || {};
  const rules = (data && data.rules) || {};
  const tiers = (data && data.tiers) || {};
  const coverage = finite(s.headline_pct);
  const headlinePending = Boolean(rules.headline && rules.headline.status === "pending");
  // Same thresholds as AMD's Summary card.
  const level = coverage === null ? "unknown" : coverage > 85 ? "good" : coverage >= 70 ? "warn" : "bad";
  const total = allRegistrations(data);
  const disabled = allDisabledRegistrations(data);
  const gapPending = s.npu_gap_files === null || s.npu_gap_files === undefined;
  const excludedPending = s.npu_excluded_files === null || s.npu_excluded_files === undefined;
  const npuTierPending = tiers.npu_status !== "configured" || !tiers.npu;
  const pending = '<span class="text-muted">pending</span>';
  const cudaTiers = tiers.cuda || {};
  const npuTiers = tiers.npu || {};

  const tierRows = ["core", "extra", "kernel"].map((key) => {
    const nv = cudaTiers[key] || {};
    if (npuTierPending) {
      const nvText = finite(nv.enabled_registrations) === null ? "" : ` · NVIDIA ${fmt(nv.enabled_registrations)} enabled`;
      return row(
        `${cap(key)} tests`,
        `${pending} <span class="sum-sub">${nvText}</span>`,
        `NPU tier mapping is pending business confirmation (NQ-19); NVIDIA ${key} enabled registrations are shown as context only.`
      );
    }
    const npu = npuTiers[key] || {};
    const p = finite(npu.coverage_pct) ?? finite(npu.coverage_registered_pct);
    const gap = finite((npu.gap || {}).total);
    return row(
      `${cap(key)} tests`,
      `${p === null ? "—" : `${p}%`} <span class="sum-sub">· ${fmt(npu.enabled_registrations)} NPU / ${fmt(nv.enabled_registrations)} NVIDIA${gap ? ` · gap ${fmt(gap)}` : ""}</span>`,
      "NPU tier coverage uses the configured NPU tier mapping."
    );
  }).join("");

  const signals = [];
  if (data && data.degraded) {
    signals.push({ severity: "warning", message: "Coverage snapshot is degraded; some counts may be incomplete." });
  }
  if (headlinePending) {
    signals.push({ severity: "warning", message: "Coverage headline rule is pending." });
  }
  if (excludedPending) {
    signals.push({ severity: "info", message: "Coverage NPU-Excluded rules are pending (NQ-18); nothing is excluded yet." });
  }
  if (npuTierPending) {
    signals.push({ severity: "info", message: "Coverage NPU tier mapping is pending (NQ-19)." });
  }
  signals.push({
    severity: "info",
    message: "Coverage headline is file-path comparable (enabled files); NPU-only tests are not counted in the percentage.",
  });

  return {
    level,
    status: coverage === null ? (headlinePending ? "Pending" : null) : `${coverage}%`,
    asOf: data && data.generated_at,
    signals,
    html: `<div class="d-flex align-items-baseline gap-2 mb-1">
        <span class="sum-headline">${coverage !== null ? levelText(level, `${escapeHtml(String(coverage))}%`) : (headlinePending ? "Pending" : "—")}</span>
        <span class="sum-sub">NPU vs NVIDIA coverage · enabled files (file-path comparable)</span></div>
      ${row(
        "Enabled files",
        `${fmt(s.npu_enabled_files)} NPU / ${fmt(s.cuda_enabled_files)} NVIDIA`,
        "Unique enabled files (the headline unit): NPU enabled files and NVIDIA enabled files."
      )}
      ${row(
        "All registrations",
        `${total === null ? "—" : `<strong>${fmt(total)}</strong>`} <span class="sum-sub">· ${fmt(s.npu_registered_registrations)} NPU · ${fmt(disabled)} disabled</span>`,
        "All registrations across every backend (sum of backend totals). Disabled registrations are never counted as enabled."
      )}
      ${row(
        `<a href="${escapeHtml(href("/coverage/#npu-gap"))}" class="text-decoration-none">NVIDIA tests not run on NPU</a>`,
        gapPending ? pending : `<strong>${fmt(s.npu_gap_files)}</strong>`,
        gapPending ? "Pending NPU-Excluded rules (NQ-18); the gap is not guessed." : "NVIDIA-comparable registrations with no enabled NPU registration."
      )}
      ${row(
        `<a href="${escapeHtml(href("/coverage/#npu-excluded"))}" class="text-decoration-none">Excluded (NPU cannot run)</a>`,
        excludedPending ? pending : fmt(s.npu_excluded_files),
        excludedPending ? "Pending NPU-Excluded rules (NQ-18); nothing is excluded yet." : "NVIDIA tests excluded from the comparison by the NPU-Excluded rules."
      )}
      ${tierRows}`,
  };
}

/* --- Nightly CI ------------------------------------------------------------- */

export function testsOf(wf) {
  const block = wf && typeof wf === "object" ? wf : {};
  if ((Number(block.tests_total) || 0) > 0) {
    return {
      passed: Number(block.tests_passed) || 0,
      total: Number(block.tests_total),
      kind: "tests",
      knownJobs: finite(block.tests_known_jobs),
      unknownJobs: finite(block.tests_unknown_jobs),
    };
  }
  return {
    passed: Number(block.jobs_passed) || 0,
    total: Number(block.jobs_total) || 0,
    kind: "jobs",
    knownJobs: null,
    unknownJobs: null,
  };
}

function runCountOf(wf) {
  const count = finite(wf && wf.run_count);
  if (count !== null) return count;
  return wf && Array.isArray(wf.runs) ? wf.runs.length : 0;
}

function latestRunOf(wf) {
  const runs = (wf && Array.isArray(wf.runs) ? wf.runs : []).filter((run) => run && typeof run === "object");
  const scheduled = runs.filter((run) => !run.event || run.event === "schedule");
  const latest = (list) =>
    list.slice().sort((a, b) => String(b.created_at || "").localeCompare(String(a.created_at || "")))[0] || null;
  return latest(scheduled) || latest(runs);
}

const FAIL_RUN_CONCLUSIONS = new Set(["failure", "timed_out", "startup_failure"]);

function runsOf(wf) {
  return (wf && Array.isArray(wf.runs) ? wf.runs : [])
    .filter((run) => run && typeof run === "object")
    .filter((run) => !run.event || run.event === "schedule");
}

function blockHasData(wf) {
  return (
    (Number(wf && wf.jobs_total) || 0) > 0 ||
    runsOf(wf).length > 0 ||
    (Number(wf && wf.tests_total) || 0) > 0 ||
    (Number(wf && wf.run_count) || 0) > 0
  );
}

function blockFinished(wf) {
  if (!wf || typeof wf !== "object" || wf.ongoing || !blockHasData(wf)) return false;
  const runs = runsOf(wf);
  if (runs.length) return runs.every((run) => !run.status || run.status === "completed");
  return (Number(wf.jobs_total) || 0) > 0 || (Number(wf.tests_total) || 0) > 0;
}

/**
 * Facts for one daily workflow block. Jobs/run outcome is the primary signal;
 * parsed test counts are kept beside it and never stand in for job failures.
 */
function summarizeBlock(wf) {
  const block = wf && typeof wf === "object" ? wf : {};
  const runs = runsOf(block);
  const tests = testsOf(block);
  const totalJobs = Number(block.jobs_total) || 0;
  const passedJobs = Number(block.jobs_passed) || 0;
  const failedJobs = Number(block.jobs_failed) || 0;
  const skippedJobs = Number(block.jobs_skipped) || 0;
  const conclusions = runs.map((run) => run.conclusion || "").filter(Boolean);
  const failedRuns = runs.filter((run) => FAIL_RUN_CONCLUSIONS.has(run.conclusion)).length;
  const passedRuns = runs.filter((run) => run.conclusion === "success").length;
  const failedJobCounts = new Map();
  let failureUrl = "";
  runs.forEach((run) => {
    if (FAIL_RUN_CONCLUSIONS.has(run.conclusion) && !failureUrl && run.html_url) failureUrl = run.html_url;
    (Array.isArray(run.jobs) ? run.jobs : []).forEach((job) => {
      if (!job || !FAIL_RUN_CONCLUSIONS.has(job.conclusion)) return;
      // Suite names are short; fall back to the display name's first part.
      const short = String(job.suite || String(job.name || "job").split(" / ")[0] || "job").trim();
      if (short) failedJobCounts.set(short, (failedJobCounts.get(short) || 0) + 1);
    });
  });
  const failedJobNames = Array.from(failedJobCounts.entries())
    .slice(0, 8)
    .map(([name, count]) => (count > 1 ? `${name} ×${count}` : name));
  if (failedJobCounts.size > 8) failedJobNames.push(`+${failedJobCounts.size - 8} more`);
  const latestRun = latestRunOf(block);
  const url = latestRun && latestRun.html_url ? latestRun.html_url : "";
  return {
    tests,
    testPct: tests.kind === "tests" ? pct(tests.passed, tests.total) : null,
    jobPct: pct(passedJobs, totalJobs),
    jobsKnown: totalJobs > 0,
    passedJobs,
    totalJobs,
    failedJobs,
    skippedJobs,
    runTotal: runs.length,
    passedRuns,
    failedRuns,
    conclusions,
    failedJobNames,
    failureUrl: failureUrl || url,
    url,
  };
}

/** Job/run outcome level. A failed job or failed run is always bad. */
function outcomeLevel(info) {
  if (info.failedJobs > 0 || info.failedRuns > 0) return "bad";
  if (info.jobsKnown) {
    // A run that neither succeeded nor failed (e.g. cancelled) is a caution.
    if (info.conclusions.some((conclusion) => conclusion && conclusion !== "success")) return "warn";
    return "good";
  }
  if (info.runTotal > 0) {
    if (info.conclusions.length && info.conclusions.every((conclusion) => conclusion === "success")) return "good";
    return "warn";
  }
  // Only tests are available for this block: honest fallback, no failure data.
  if (info.tests.kind === "tests") return passRateLevel(info.testPct);
  return "unknown";
}

function displayLevel(finishedLevel, busy) {
  // A newer in-progress run must not hide a known failure; a good last result
  // stands until the in-progress run finishes (AMD's summary behaviour).
  if (busy && finishedLevel !== "bad" && finishedLevel !== "good") return "running";
  return finishedLevel;
}

function dayDotTitle(date, info) {
  const bits = [date];
  if (info.jobsKnown) {
    bits.push(`${info.passedJobs}/${info.totalJobs} jobs`);
    if (info.failedJobs) bits.push(`${info.failedJobs} failed`);
    if (info.skippedJobs) bits.push(`${info.skippedJobs} skipped`);
  } else if (info.runTotal > 0) {
    bits.push(`${info.passedRuns}/${info.runTotal} runs succeeded`);
    if (info.failedRuns) bits.push(`${info.failedRuns} failed`);
  } else {
    bits.push("jobs/runs unavailable");
  }
  if (info.tests.kind === "tests") bits.push(`${info.tests.passed}/${info.tests.total} tests`);
  return bits.join(", ");
}

/**
 * One row per workflow. Primary: latest finished run's job outcome
 * (`27/35 jobs · 6 failed`); secondary: parsed tests (`69/69 tests`). The
 * seven-day strip is coloured by job/run outcome only, so a partial parsed
 * test count can never hide a failed job. A newer running run is shown as a
 * badge without masking a known failure.
 */
export function workflowRows(data, order = WF_ORDER) {
  const health = (data && data.health) || {};
  const daily = (Array.isArray(health.daily) ? health.daily : [])
    .filter(Boolean)
    .slice()
    .sort((a, b) => String(a.date || "").localeCompare(String(b.date || "")));
  const names = (data && data.workflows) || {};
  const summary = health.summary || {};
  const keys = order
    .filter((key) => names[key] || summary[key])
    .concat(Object.keys(names).filter((key) => !order.includes(key)));
  const levels = [];
  const latest = {};
  const running = {};
  const runCounts = {};

  const rows = keys.map((key) => {
    const blockRuns = daily
      .map((day) => ({ date: day.date, wf: (day.workflows || {})[key] }))
      .filter((item) => item.wf && typeof item.wf === "object");
    const finished = blockRuns.filter((item) => blockFinished(item.wf));
    const last = finished[finished.length - 1];
    const busy = blockRuns.some((item) => item.wf.ongoing);
    running[key] = busy;
    runCounts[key] = blockRuns.reduce((total, item) => total + runCountOf(item.wf), 0);

    const dots = blockRuns
      .slice(-7)
      .map((item) => {
        if (item.wf.ongoing) {
          return `<span class="sum-dot run" title="${escapeHtml(`${item.date}: running`)}"></span>`;
        }
        if (!blockHasData(item.wf)) {
          return `<span class="sum-dot" title="${escapeHtml(`${item.date}: no jobs in window`)}"></span>`;
        }
        // Dots follow job/run outcome only; parsed tests never colour a day.
        const info = summarizeBlock(item.wf);
        const level = outcomeLevel(info);
        const cls = level === "bad" ? "bad" : level === "good" ? "good" : "";
        return `<span class="sum-dot ${cls}" title="${escapeHtml(dayDotTitle(item.date, info))}"></span>`;
      })
      .join("");

    const label =
      `<span title="${escapeHtml(labelOf(data, key))}">${escapeHtml(shortLabel(data, key))}</span>` +
      (busy ? ' <span class="badge bg-primary" style="font-size:0.65rem">running</span>' : "");

    if (!last) {
      return row(label, `<span class="text-muted">no run</span> <span class="sum-dots ms-1">${dots}</span>`);
    }

    const info = summarizeBlock(last.wf);
    const finishedLevel = outcomeLevel(info);
    const lvl = displayLevel(finishedLevel, busy);
    levels.push(lvl);
    const item = {
      key,
      date: last.date,
      ...info,
      level: lvl,
      finishedLevel,
      running: busy,
    };
    latest[key] = item;

    let primary;
    const parts = [];
    if (info.jobsKnown) {
      primary = levelText(lvl, `<strong>${fmt(info.passedJobs)}/${fmt(info.totalJobs)} jobs</strong>`);
      if (info.failedJobs) {
        parts.push(`<span class="text-danger fw-semibold">${fmt(info.failedJobs)} failed</span>`);
      } else if (info.failedRuns) {
        parts.push(
          `<span class="text-danger fw-semibold">${fmt(info.failedRuns)} failed run${info.failedRuns === 1 ? "" : "s"}</span>`
        );
      }
      if (info.tests.kind === "tests") {
        parts.push(`${fmt(info.tests.passed)}/${fmt(info.tests.total)} tests`);
      }
    } else if (info.runTotal > 0) {
      primary = levelText(lvl, `<strong>${fmt(info.passedRuns)}/${fmt(info.runTotal)} runs</strong>`);
      if (info.failedRuns) {
        parts.push(`<span class="text-danger fw-semibold">${fmt(info.failedRuns)} failed</span>`);
      }
      if (info.tests.kind === "tests") {
        parts.push(`${fmt(info.tests.passed)}/${fmt(info.tests.total)} tests`);
      }
    } else if (info.tests.kind === "tests") {
      // Neither jobs nor run records: tests are the only fallback, labelled so.
      primary = levelText(lvl, `<strong>${info.testPct === null ? "—" : `${info.testPct}%`}</strong>`);
      parts.push(`${fmt(info.tests.passed)}/${fmt(info.tests.total)} tests`, "jobs/runs unavailable");
    } else {
      primary = '<span class="text-muted">no job data</span>';
    }
    const value = `${primary}${parts.length ? ` <span class="sum-sub">· ${parts.join(" · ")}</span>` : ""}`;

    const titleBits = [
      `Latest finished run: ${item.date}`,
      info.jobsKnown
        ? `${info.passedJobs}/${info.totalJobs} jobs passed (${info.failedJobs} failed${info.skippedJobs ? `, ${info.skippedJobs} skipped` : ""})`
        : "",
      info.runTotal
        ? `${info.passedRuns}/${info.runTotal} runs succeeded${info.failedRuns ? `, ${info.failedRuns} failed` : ""}`
        : "",
      info.tests.kind === "tests"
        ? `${info.tests.passed}/${info.tests.total} tests parsed (${info.tests.knownJobs === null ? "?" : info.tests.knownJobs} test jobs parsed${info.tests.unknownJobs ? `, ${info.tests.unknownJobs} unknown` : ""})`
        : "tests not parsed",
      info.failedJobNames.length ? `failed jobs: ${info.failedJobNames.join(", ")}` : "",
      info.failedRuns ? `failed run: ${info.failureUrl}` : info.url ? `run: ${info.url}` : "",
    ].filter(Boolean);

    return row(label, `${value} <span class="sum-dots ms-1">${dots}</span>`, titleBits.join("; "));
  }).join("");

  return { rows, levels, latest, running, runCounts, keys };
}

/**
 * Aggregate the latest finished run/day block of every workflow. Jobs/run
 * outcome is the headline metric; parsed tests stay secondary.
 */
export function summarizeLatest(latest, keys = WF_ORDER) {
  const items = keys.map((key) => latest[key]).filter(Boolean);
  const sum = (field) => items.reduce((total, item) => total + (Number(item[field]) || 0), 0);
  const testItems = items.filter((item) => item.tests && item.tests.kind === "tests");
  const testsPassed = testItems.reduce((total, item) => total + item.tests.passed, 0);
  const testsTotal = testItems.reduce((total, item) => total + item.tests.total, 0);
  const testsKnownJobs = testItems.reduce((total, item) => total + (Number(item.tests.knownJobs) || 0), 0);
  const testsUnknownJobs = testItems.reduce((total, item) => total + (Number(item.tests.unknownJobs) || 0), 0);
  const jobsItems = items.filter((item) => item.jobsKnown);
  const failedWorkflows = items.filter((item) => item.failedJobs > 0 || item.failedRuns > 0);
  const levels = items.map((item) => item.finishedLevel || item.level);
  const worstLevel = worst(levels);
  const anyRunning = items.some((item) => item.running);
  const failedJobs = sum("failedJobs");
  const failedRuns = sum("failedRuns");
  let level;
  if (failedWorkflows.length) level = "bad";
  else if (worstLevel === "bad" || worstLevel === "warn") level = worstLevel;
  else if (worstLevel === "good") level = "good";
  else if (anyRunning) level = "running";
  else level = "unknown";
  return {
    items,
    count: items.length,
    jobsKnown: jobsItems.length > 0,
    jobsKnownCount: jobsItems.length,
    jobsMissing: items.length - jobsItems.length,
    passedJobs: sum("passedJobs"),
    totalJobs: sum("totalJobs"),
    failedJobs,
    skippedJobs: sum("skippedJobs"),
    runTotal: sum("runTotal"),
    passedRuns: sum("passedRuns"),
    failedRuns,
    tests: {
      passed: testsPassed,
      total: testsTotal,
      pct: pct(testsPassed, testsTotal),
      knownJobs: testsKnownJobs,
      unknownJobs: testsUnknownJobs,
    },
    failedWorkflows,
    anyRunning,
    level,
  };
}

function nightlyWarningMessage(warning) {
  const code = warning && warning.code;
  const source = warning && warning.source ? ` (${warning.source})` : "";
  if (code === "LOG_FETCH_CAPPED") return `Nightly CI log fetching was capped${source}; some test counts are unknown.`;
  if (code === "LOG_FETCH_FAILED") return `Nightly CI could not fetch a job log${source}; its test counts are unknown.`;
  if (code === "JOB_FETCH_FAILED") return `Nightly CI could not fetch the job list${source}; job counts are unknown.`;
  if (code === "LOG_PARSE_FAILED") return `Nightly CI could not parse a job log${source}; its test counts are unknown.`;
  return String((warning && (warning.message || warning.code)) || "Nightly CI warning");
}

export function renderNightly(data, options = {}) {
  const opts = options && typeof options === "object" ? options : {};
  const windowDays = finite(opts.windowDays) ?? SUMMARY_WINDOW_DAYS;
  const { rows, latest, running, runCounts, keys } = workflowRows(data, WF_ORDER);
  const agg = summarizeLatest(latest, keys);
  const anyRunning = keys.some((key) => running[key]);
  const failed = agg.failedWorkflows.length > 0;
  const jobsUsed = agg.jobsKnown;
  const runsUsed = !jobsUsed && agg.runTotal > 0;
  const testsUsed = !jobsUsed && !runsUsed && agg.tests.total > 0;

  // Headline: jobs first. Never show 100% (or a green/amber number) when any
  // latest finished run has failed jobs or a failed run conclusion.
  let main = "—";
  if (failed) {
    if (jobsUsed && agg.failedJobs > 0 && agg.passedJobs < agg.totalJobs) {
      main = `${fmt(agg.passedJobs)}<span class="fs-5 text-muted">/${fmt(agg.totalJobs)}</span>`;
    } else if (jobsUsed && agg.failedJobs === 0 && agg.failedRuns > 0) {
      main = "Run failed";
    } else if (!jobsUsed && agg.runTotal > 0 && agg.failedRuns > 0) {
      main = "Run failed";
    } else {
      main = "Run failed";
    }
  } else if (jobsUsed) {
    main = `${fmt(agg.passedJobs)}<span class="fs-5 text-muted">/${fmt(agg.totalJobs)}</span>`;
  } else if (runsUsed) {
    main = `${fmt(agg.passedRuns)}<span class="fs-5 text-muted">/${fmt(agg.runTotal)}</span>`;
  } else if (testsUsed) {
    main = agg.tests.pct === null ? "—" : `${agg.tests.pct}%`;
  }

  const subBits = [];
  if (failed && main === "Run failed") {
    if (jobsUsed) subBits.push(`${fmt(agg.passedJobs)}/${fmt(agg.totalJobs)} jobs passed`);
    else if (agg.runTotal > 0) subBits.push(`${fmt(agg.passedRuns)}/${fmt(agg.runTotal)} runs passed`);
  } else if (jobsUsed) {
    subBits.push("jobs passed");
  } else if (runsUsed) {
    subBits.push("runs passed");
  }
  if (testsUsed) subBits.push(`${fmt(agg.tests.passed)}/${fmt(agg.tests.total)} tests parsed`);
  if (failed) {
    if (agg.failedJobs) {
      subBits.push(
        `<span class="text-danger fw-semibold">${fmt(agg.failedJobs)} failed job${agg.failedJobs === 1 ? "" : "s"}</span>`
      );
    }
    if (agg.failedRuns) {
      subBits.push(
        `<span class="text-danger fw-semibold">${fmt(agg.failedRuns)} failed run${agg.failedRuns === 1 ? "" : "s"}</span>`
      );
    }
  } else if (jobsUsed || runsUsed) {
    subBits.push("no failed jobs or runs");
  }
  if (jobsUsed && agg.skippedJobs) subBits.push(`${fmt(agg.skippedJobs)} skipped`);
  if (jobsUsed && agg.jobsMissing) {
    subBits.push(`jobs missing for ${agg.jobsMissing} workflow${agg.jobsMissing === 1 ? "" : "s"}`);
  }
  if (testsUsed) subBits.push("jobs/runs unavailable");

  const testsBit =
    agg.tests.total > 0
      ? `tests parsed ${fmt(agg.tests.passed)}/${fmt(agg.tests.total)}`
      : "tests not parsed";
  const latestText = `Latest finished run of each workflow${agg.count < keys.length ? ` (${agg.count}/${keys.length})` : ""}`;
  const failedLinks = agg.failedWorkflows
    .map((item) => {
      const name = labelOf(data, item.key);
      return link(item.failureUrl || item.url, escapeHtml(name), "text-danger text-decoration-none fw-semibold");
    })
    .join(", ");
  const secondary = `${latestText}${failedLinks ? ` · failed: ${failedLinks}` : ""} · ${testsBit}`;
  const headline = agg.count
    ? `<div class="d-flex align-items-baseline gap-2 mb-1 flex-wrap">
        <span class="sum-headline">${levelText(agg.level, main)}</span>
        ${subBits.length ? `<span class="sum-sub">${subBits.join(" · ")}</span>` : ""}
      </div>
      <div class="sum-sub mb-1">${secondary}</div>`
    : anyRunning
      ? `<div class="mb-1"><span class="sum-headline text-primary">running</span> <span class="sum-sub">first run in the window</span></div>`
      : '<div class="sum-sub mb-1">No finished run in the window.</div>';

  const totalRuns = keys.reduce((total, key) => total + (runCounts[key] || 0), 0);
  // Compact row labels; the full workflow names live in the row's tooltip.
  const RUN_SHORT = { npu_nightly: "Nightly", npu_nightly_pr: "PR", npu_image: "Images" };
  const breakdown = keys
    .map((key) => `${escapeHtml(RUN_SHORT[key] || shortLabel(data, key))} ${runCounts[key] || 0}`)
    .join(" · ");
  const runsRow = row(
    `Runs in ${windowDays} days`,
    `<strong>${fmt(totalRuns)}</strong> <span class="sum-sub">· ${breakdown}</span>`,
    `Scheduled runs observed in the ${windowDays}-day window: ${keys.map((key) => `${labelOf(data, key)} ${runCounts[key] || 0}`).join(", ")}.`
  );

  const signals = [];
  const warnings = Array.isArray(data && data.warnings) ? data.warnings : [];
  warnings.forEach((warning) => {
    if (!warning || typeof warning !== "object") return;
    const severity = warning.code === "LOG_FETCH_CAPPED" ? "info" : "warning";
    signals.push({ severity, message: nightlyWarningMessage(warning), url: warning.url });
  });
  if (data && data.degraded) {
    signals.push({
      severity: "info",
      message: `Nightly CI snapshot is degraded${warnings.length ? ` (${warnings.length} warning${warnings.length === 1 ? "" : "s"})` : ""}; some test counts are unknown.`,
    });
  }
  // Failed jobs/runs are errors: they sort to the top of Needs attention and
  // auto-expand the panel, ahead of log-fetch and Day-0 warning noise.
  keys.forEach((key) => {
    const item = latest[key];
    if (!item || (item.failedJobs <= 0 && item.failedRuns <= 0)) return;
    const bits = [];
    if (item.failedJobs) bits.push(`${item.failedJobs} failed job${item.failedJobs === 1 ? "" : "s"}`);
    if (item.failedRuns) bits.push(`${item.failedRuns} failed run${item.failedRuns === 1 ? "" : "s"}`);
    const jobsBit = item.jobsKnown
      ? ` (${item.passedJobs}/${item.totalJobs} jobs passed${item.skippedJobs ? `, ${item.skippedJobs} skipped` : ""})`
      : "";
    const names = item.failedJobNames.length ? ` — ${item.failedJobNames.join(", ")}` : "";
    signals.push({
      severity: "error",
      message: `${labelOf(data, key)}: ${bits.join(" · ")} on ${item.date}${jobsBit}${names}`,
      url: item.failureUrl || item.url,
    });
  });

  const level = agg.count ? agg.level : anyRunning ? "running" : "unknown";
  let status = null;
  if (failed) status = "Run failed";
  else if (jobsUsed) status = `${fmt(agg.passedJobs)}/${fmt(agg.totalJobs)} jobs`;
  else if (runsUsed) status = `${fmt(agg.passedRuns)}/${fmt(agg.runTotal)} runs`;
  else if (testsUsed) status = `Tests ${agg.tests.pct === null ? "—" : `${agg.tests.pct}%`}`;
  else if (anyRunning) status = "Nightly running";

  return {
    level,
    status,
    asOf: data && data.generated_at,
    signals,
    html: `${headline}
      <div class="sum-sub mb-1">Per workflow: latest finished run's jobs · parsed tests · last 7 days</div>
      ${rows}${runsRow}`,
  };
}

/* --- Day-0 ------------------------------------------------------------------ */

export function renderDay0(data) {
  if (!data || !data.available) {
    return {
      level: "unknown",
      asOf: data && data.generated_at,
      signals: [],
      html: `<div class="text-muted">${escapeHtml((data && (data.reason || "Unavailable")) || "Unavailable")}</div>`,
    };
  }
  const s = data.summary || {};
  const by = s.by_status || {};
  const models = Array.isArray(data.models) ? data.models : [];
  const ci = s.ci || {};
  const jobsPassing = finite(ci.jobs_passing);
  const jobsRated = finite(ci.jobs_rated);
  const rate =
    finite(ci.pass_rate) ??
    (jobsPassing !== null && jobsRated !== null && jobsRated > 0
      ? Math.round((jobsPassing / jobsRated) * 100)
      : null);
  const level =
    rate === null
      ? "unknown"
      : jobsPassing === jobsRated
        ? "good"
        : jobsPassing
          ? "warn"
          : "bad";

  const namesFor = (statuses) =>
    models
      .filter((model) => model && statuses.includes(model.status))
      .map((model) => model.name || model.key)
      .filter(Boolean);
  const failing = namesFor(["failing"]);
  const sharedOnly = namesFor(["shared_only"]);
  const untested = namesFor(["untested", "not_scheduled", "no_result"]);
  const failingJobs = models.reduce(
    (total, model) => total + (Number((model.ci || {}).jobs_failed) || 0),
    0
  );

  const rc = s.required_cells_detail || {};
  const reqTotal =
    finite(rc.total) ?? (s.required_cells === null || s.required_cells === undefined ? null : finite(s.required_cells));
  const reqCovered = finite(rc.covered);
  const reqMissing = finite(rc.missing);
  const reqShared = finite(rc.shared_only);
  const provisional =
    s.required_cells_provisional === true || rc.provisional === true || data.required_cells_provisional === true;
  let reqValue = '<span class="text-muted">pending</span>';
  if (reqTotal !== null) {
    const extras = [];
    if (reqMissing !== null) extras.push(`${reqMissing} gap${reqMissing === 1 ? "" : "s"}`);
    if (reqShared) extras.push(`${reqShared} shared-only`);
    if (provisional) extras.push("P-11 provisional");
    reqValue = `<strong>${reqCovered === null ? 0 : reqCovered}/${reqTotal}</strong>${
      extras.length ? ` <span class="sum-sub">· ${escapeHtml(extras.join(" · "))}</span>` : ""
    }`;
  }

  const detailBits = [
    by.failing ? `${by.failing} failing model${by.failing === 1 ? "" : "s"}` : "",
    by.shared_only ? `${by.shared_only} shared coverage only` : "",
    untested.length ? `${untested.length} untested` : "",
  ].filter(Boolean);

  const signals = (Array.isArray(data.signals) ? data.signals : [])
    .filter((signal) => signal && typeof signal === "object")
    .map((signal) => ({
      severity:
        signal.severity === "error" ? "error" : signal.severity === "warning" ? "warning" : "info",
      message: String(signal.message || ""),
      url: signal.url,
    }));
  if (data.models_provisional || provisional) {
    signals.push({
      severity: "info",
      message:
        "Day-0 model list and required cells are provisional (P-01/P-10, P-11); formal P-09 business confirmation is pending.",
    });
  }
  const pending = Array.isArray(data.pending) ? data.pending : [];
  if (pending.length) {
    signals.push({
      severity: "info",
      message: `Day-0 pending business inputs: ${pending.join(", ")}.`,
    });
  }

  const listRow = (label, list, levelWhenPresent, title) =>
    row(
      label,
      list.length ? levelText(levelWhenPresent, escapeHtml(list.join(", "))) : '<span class="text-muted">none</span>',
      title
    );

  return {
    level,
    status: rate === null ? null : `${rate}% pass rate`,
    asOf: data.generated_at,
    signals,
    html: `<div class="d-flex align-items-baseline gap-2 mb-1">
        <span class="sum-headline">${jobsRated ? fmt(jobsPassing) : "—"}<span class="fs-5 text-muted">/${fmt(jobsRated || 0)}</span></span>
        <span class="sum-sub">model CI jobs passing</span></div>
      ${rate === null ? "" : `<div class="mb-1">${levelText(level, `<strong>${rate}% pass rate</strong>`)}${detailBits.length ? ` <span class="sum-sub">· ${escapeHtml(detailBits.join(" · "))}</span>` : ""}</div>`}
      ${row(
        "Models with all CI passing",
        `${fmt(by.passing || 0)}/${fmt(s.models === undefined ? models.length : s.models)}`,
        "Models whose model-dedicated CI jobs all pass; shared/generic jobs are coverage only."
      )}
      ${listRow("Failing", failing, "bad", "At least one model-dedicated CI job fails.")}
      ${listRow(
        "Shared coverage only",
        sharedOnly,
        "warn",
        "Only shared/generic CI coverage; no model-dedicated job, so there is no pass rate."
      )}
      ${listRow("Untested", untested, "warn", "Models with no CI result in the window.")}
      ${row(
        "Required cells covered",
        reqValue,
        `${provisional ? "P-11 temporary rule: required units are model/submodel + hardware (A2/A3/A5); formal P-09 pending. " : ""}Covered = required units with mapped CI coverage; gaps = required units with no mapped CI.`
      )}`
  };
}

/* --- NPU PRs ---------------------------------------------------------------- */

export function renderNpuPrs(openData, mergedData, upstreamData) {
  const openStats = openData && openData.stats && typeof openData.stats === "object" ? openData.stats : null;
  const mergedStats = mergedData && mergedData.stats && typeof mergedData.stats === "object" ? mergedData.stats : null;
  if (!openStats && !mergedStats) {
    return {
      level: "unknown",
      asOf: (mergedData && mergedData.generated_at) || (openData && openData.generated_at),
      signals: [],
      html: '<div class="text-muted"><i class="bi bi-exclamation-triangle"></i> NPU PR data is not available.</div>',
    };
  }
  const merged = finite(mergedStats && mergedStats.total);
  const open = finite(openStats && openStats.total);
  const days = finite(mergedData && mergedData.days) ?? 365;
  const contributors =
    finite(mergedStats && mergedStats.contributors) ??
    (mergedStats && Array.isArray(mergedStats.by_author) ? mergedStats.by_author.length : null);
  const openAuthors = openStats && Array.isArray(openStats.by_author) ? openStats.by_author.length : null;
  const upstream =
    upstreamData && upstreamData.by_day && typeof upstreamData.by_day === "object"
      ? Object.values(upstreamData.by_day).reduce((total, value) => total + (Number(value) || 0), 0)
      : null;
  const share = merged !== null && upstream ? Math.round((merged / upstream) * 1000) / 10 : null;

  const signals = [];
  if (openData && openData.degraded) {
    signals.push({ severity: "warning", message: "Open NPU PR snapshot was collected in a degraded state." });
  }
  if (mergedData && mergedData.degraded) {
    signals.push({ severity: "warning", message: "Merged NPU PR history was collected in a degraded state." });
  }
  const incomplete = (label, doc) => {
    const coverage = doc && doc.coverage;
    if (!coverage || coverage.complete !== false) return;
    const gaps = Array.isArray(coverage.gap_dates) ? coverage.gap_dates.length : null;
    signals.push({
      severity: "warning",
      message: `${label} is incomplete${gaps !== null ? ` (${gaps} day${gaps === 1 ? "" : "s"} missing)` : ""}.`,
    });
  };
  incomplete("Merged NPU PR history", mergedData);
  incomplete("Open NPU PR snapshot", openData);
  if (!openStats) {
    signals.push({ severity: "warning", message: "Open NPU PR snapshot is unavailable; the open count is unknown." });
  }
  if (!mergedStats) {
    signals.push({ severity: "warning", message: "Merged NPU PR history is unavailable; the merged count is unknown." });
  }
  if (!upstreamData) {
    signals.push({ severity: "info", message: "Upstream merged PR background is unavailable." });
  }
  const pending = Array.isArray(mergedData && mergedData.pending)
    ? mergedData.pending
    : Array.isArray(openData && openData.pending)
      ? openData.pending
      : [];
  signals.push({
    severity: "info",
    message: `NPU PRs: only sgl-project/sglang with label:npu is tracked; other repositories (P-04) and PR sections (P-05) are pending${
      pending.length ? ` (${pending.length} pending scope item${pending.length === 1 ? "" : "s"})` : ""
    }.`,
  });

  const degraded = Boolean((openData && openData.degraded) || (mergedData && mergedData.degraded));
  const level = degraded ? "warn" : "good";
  const rows = [
    row(
      `Merged NPU PRs (last ${days} days)`,
      `${merged === null ? "—" : `<strong>${fmt(merged)}</strong>`}${
        contributors !== null ? ` <span class="sum-sub">· ${fmt(contributors)} authors</span>` : ""
      }`,
      `PRs merged with label:npu in the tracked repositories over the last ${days} days (Asia/Shanghai merged date).`
    ),
    row(
      "Open NPU PRs",
      `${open === null ? "—" : `<strong>${fmt(open)}</strong>`}${
        openAuthors !== null ? ` <span class="sum-sub">· ${fmt(openAuthors)} authors</span>` : ""
      }`,
      "Open PRs with label:npu in the current snapshot."
    ),
    row(
      `Upstream merged PRs (last ${days} days)`,
      upstream === null
        ? '<span class="text-muted">—</span>'
        : `<strong>${fmt(upstream)}</strong>${
            share !== null ? ` <span class="sum-sub">· NPU share ${escapeHtml(String(share))}%</span>` : ""
          }`,
      "All PRs merged into upstream sgl-project/sglang (background line); NPU share = NPU merged / upstream merged."
    ),
  ].join("");

  return {
    level,
    status: merged === null ? null : `${fmt(merged)} merged`,
    asOf: (mergedData && mergedData.generated_at) || (openData && openData.generated_at),
    signals,
    html: `<div class="d-flex align-items-baseline gap-2 mb-1">
        <span class="sum-headline">${open === null ? "—" : levelText(level, fmt(open))}</span>
        <span class="sum-sub">open NPU PRs now · ${merged === null ? "—" : fmt(merged)} merged in the last ${days} days</span></div>
      ${rows}
      <div class="sum-sub mt-1">Only <code>sgl-project/sglang</code> is tracked (P-04); PR sections pending (P-05); counts use <code>label:npu</code>.</div>`,
  };
}
