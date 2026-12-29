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

function dayLevel(wf) {
  const tests = testsOf(wf);
  const jobPct = pct(wf && wf.jobs_passed, wf && wf.jobs_total);
  const testPct = tests.kind === "tests" ? pct(tests.passed, tests.total) : null;
  const parts = [];
  if (jobPct !== null) parts.push(passRateLevel(jobPct));
  if (testPct !== null) parts.push(passRateLevel(testPct));
  return { tests, jobPct, testPct, level: worst(parts) };
}

/**
 * One row per workflow: the latest finished run's pass rate (test pass rate
 * when test counts are parsed, else job pass rate), the jobs line beside it,
 * and a strip of the last seven days. The row colour is the worse of the test
 * and job levels, so a partial test count can never hide failing jobs.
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
    const finished = blockRuns.filter(
      (item) => !item.wf.ongoing && (Number(item.wf.jobs_total) || 0) > 0
    );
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
        const noJobs =
          (Number(item.wf.jobs_total) || 0) === 0 && (Number(item.wf.tests_total) || 0) === 0;
        if (noJobs) {
          return `<span class="sum-dot" title="${escapeHtml(`${item.date}: no jobs in window`)}"></span>`;
        }
        const info = dayLevel(item.wf);
        const cls = info.level === "unknown" ? "" : info.level;
        const title = [`${item.date}: ${info.tests.passed}/${info.tests.total} ${info.tests.kind}`];
        if (info.tests.kind === "tests" && (Number(item.wf.jobs_total) || 0) > 0) {
          title.push(`${Number(item.wf.jobs_passed) || 0}/${Number(item.wf.jobs_total) || 0} jobs`);
        }
        return `<span class="sum-dot ${cls}" title="${escapeHtml(title.join(", "))}"></span>`;
      })
      .join("");

    const label =
      `<span title="${escapeHtml(labelOf(data, key))}">${escapeHtml(shortLabel(data, key))}</span>` +
      (busy ? ' <span class="badge bg-primary" style="font-size:0.65rem">running</span>' : "");

    if (!last) {
      return row(label, `<span class="text-muted">no run</span> <span class="sum-dots ms-1">${dots}</span>`);
    }

    const info = dayLevel(last.wf);
    const rate = info.tests.kind === "tests" ? info.testPct ?? info.jobPct : info.jobPct;
    const finishedLevel = info.level;
    const lvl = whileRunning(finishedLevel, busy);
    levels.push(lvl);
    const run = latestRunOf(last.wf);
    const item = {
      date: last.date,
      kind: info.tests.kind,
      passed: info.tests.passed,
      total: info.tests.total,
      passedJobs: Number(last.wf.jobs_passed) || 0,
      totalJobs: Number(last.wf.jobs_total) || 0,
      failedJobs: Number(last.wf.jobs_failed) || 0,
      knownJobs: info.tests.knownJobs,
      unknownJobs: info.tests.unknownJobs,
      rate,
      jobPct: info.jobPct,
      level: lvl,
      finishedLevel,
      running: busy,
      url: run && run.html_url ? run.html_url : "",
    };
    latest[key] = item;
    const pieces = [`${item.passed}/${item.total} ${item.kind}`];
    if (item.kind === "tests" && item.totalJobs > 0) {
      pieces.push(`${item.passedJobs}/${item.totalJobs} jobs`);
    }
    pieces.push(String(item.date || "").slice(5));
    const titleBits = [
      `Latest finished run in the window: ${item.date}`,
      item.kind === "tests"
        ? `${item.passed}/${item.total} tests passed (${item.knownJobs === null ? "?" : item.knownJobs} test jobs parsed${item.unknownJobs ? `, ${item.unknownJobs} unknown` : ""})`
        : `${item.passed}/${item.total} jobs passed`,
      `${item.passedJobs}/${item.totalJobs} jobs passed`,
      item.failedJobs ? `${item.failedJobs} failed` : "",
      item.url ? `run: ${item.url}` : "",
    ].filter(Boolean);
    const value =
      `${levelText(lvl, `<strong>${rate === null ? "—" : `${rate}%`}</strong>`)} ` +
      `<span class="sum-sub">${escapeHtml(pieces.join(" · "))}</span>`;
    return row(label, `${value} <span class="sum-dots ms-1">${dots}</span>`, titleBits.join("; "));
  }).join("");

  return { rows, levels, latest, running, runCounts, keys };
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
  const { rows, levels, latest, running, runCounts, keys } = workflowRows(data, WF_ORDER);
  const head = latest[NIGHTLY_HEADLINE];
  const headRunning = Boolean(running[NIGHTLY_HEADLINE]);
  const headName = labelOf(data, NIGHTLY_HEADLINE);
  const headline = head
    ? `<div class="d-flex align-items-baseline gap-2 mb-1 flex-wrap">
        <span class="sum-headline">${levelText(head.level, head.rate === null ? "—" : `${head.rate}%`)}</span>
        <span class="sum-sub">${link(head.url, `<strong>${escapeHtml(headName)}</strong>`)} · ${head.passed}/${head.total} ${escapeHtml(head.kind)} passed${head.kind === "tests" ? ` · ${head.passedJobs}/${head.totalJobs} jobs` : ""} · ${escapeHtml(String(head.date || "").slice(5))}${head.running ? " · today's run in progress" : ""}</span></div>`
    : headRunning
      ? `<div class="mb-1"><span class="sum-headline text-primary">running</span> <span class="sum-sub">${escapeHtml(headName)}, first run in the window</span></div>`
      : "";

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
  keys.forEach((key) => {
    const item = latest[key];
    if (!item || item.failedJobs <= 0) return;
    signals.push({
      severity: "warning",
      message: `${labelOf(data, key)}: ${item.failedJobs} failing job${item.failedJobs === 1 ? "" : "s"} on ${item.date}`,
      url: item.url,
    });
  });

  const level = head ? head.level : headRunning ? "running" : worst(levels);
  const status = head
    ? head.rate === null
      ? "Nightly —"
      : `Nightly ${head.rate}%`
    : headRunning
      ? "Nightly running"
      : null;

  return {
    level,
    status,
    asOf: data && data.generated_at,
    signals,
    html: `${headline}
      <div class="sum-sub mb-1">Latest finished run's pass rate: tests when parsed, else jobs · last 7 runs</div>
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
