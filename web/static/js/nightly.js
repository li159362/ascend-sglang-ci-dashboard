/* Nightly CI page controller.
 *
 * Reads window.APP_CONFIG (injected by base.html), fetches the published
 * static snapshot from `/api/nightly-ci/status-days-<days>.json`, renders the
 * AMD-style modules through the pure helpers in nightly-render.js, and loads
 * `/api/nightly-ci/runs/<run_id>.json` on demand.
 *
 * State handled here:
 *   - 7d/14d window switch and refresh (all modules re-render from the
 *     selected snapshot file);
 *   - line filter (All NPU lines + 3 lines) shared by the Daily Run Overview,
 *     the trend and the Job Status Matrix (matrix buttons are synced);
 *   - run selection: overview row click, and auto-selection of the first run
 *     row (newest date, line order) for the active line filter;
 *   - matrix Hardware / Show passing jobs filters (AMD's Image / Show-passing
 *     controls equivalents); NPU's tests/files data lives in the Job Name cell;
 *   - Pass Rate / Duration trend toggle and Hide trend (localStorage);
 *   - AMD's page-local time zone select (Local / Beijing / Pacific / UTC) and
 *     "Copy as image" (local html2canvas), plus the pending AMD-only report
 *     modules (Cause & Fix PRs / CI Monitor Daily Report / CI Failures by PR
 *     Author) which stay empty placeholders because NPU does not collect them;
 *   - loading, error (including a missing run detail file), empty, degraded /
 *     warning, and static-snapshot states;
 *   - local Chart.js trend for test lines only (image build excluded).
 *
 * No external scripts or network calls: only same-origin static assets and
 * JSON under the configured base path. Snapshot and run JSON are fetched with
 * cache: "no-store" so window switches, refresh and Retry read the latest
 * published files.
 */

import {
  applyFilters,
  escapeHtml,
  formatDuration,
  githubMenuLinks,
  hasAnyRuns,
  jobsBadge,
  lineOrder,
  lineSelectOptions,
  matrixPassTotals,
  medianDurations,
  passRateColor,
  pickDefaultRun,
  renderDailyOverviewRows,
  renderErrorAlert,
  renderJobRows,
  renderMatrixHead,
  renderMatrixRows,
  renderMatrixSlotCoverage,
  renderRunKpis,
  renderWarnings,
  runMetaTitle,
  runsForSelection,
  safeUrl,
  setActiveTimeZone,
  shortLineLabel,
  slowFactor,
  trendColorFor,
  trendSeries,
  workflowActionLinks,
} from "./nightly-render.js";

const config = (typeof window !== "undefined" && window.APP_CONFIG) || {};
const WINDOW_OPTIONS = normalizeWindowOptions(config.window_options);
const DEFAULT_WINDOW = pickDefaultWindow(config.default_window_days, WINDOW_OPTIONS);
const TREND_HIDDEN_KEY = "nightly_trend_hidden";

const state = {
  days: DEFAULT_WINDOW,
  status: null,
  selectedLine: "",
  selectedRunId: "",
  hardware: "",
  onlyFailed: false,
  runDetail: null,
  runError: "",
  loadingRunId: "",
  trendMetric: "pass_rate",
  trendHidden: false,
  medians: {},
  generatedAt: "",
  statusRequest: 0,
  runRequest: 0,
};

let trendChart = null;
let html2canvasLoad = null;

function normalizeWindowOptions(raw) {
  const list = Array.isArray(raw)
    ? raw.map((value) => Number(value)).filter((value) => Number.isInteger(value) && value > 0)
    : [];
  return list.length > 0 ? Array.from(new Set(list)) : [7, 14];
}

function pickDefaultWindow(raw, options) {
  const value = Number(raw);
  return options.includes(value) ? value : options[0];
}

function el(id) {
  return document.getElementById(id);
}

function apiUrl(path) {
  if (window.AppShell && typeof window.AppShell.appUrl === "function") {
    return window.AppShell.appUrl(path);
  }
  const base = String(config.base_path || "").replace(/\/+$/, "");
  return base + (path.charAt(0) === "/" ? path : "/" + path);
}

function setHtml(id, html) {
  const node = el(id);
  if (node) node.innerHTML = html;
  return node;
}

function errorMessage(error) {
  return error && error.message ? error.message : "request failed";
}

/* --- status lookup ---------------------------------------------------------- */

function workflowsOf(doc) {
  return doc && doc.workflows && typeof doc.workflows === "object" ? doc.workflows : {};
}

function summaryOf(doc) {
  return doc && doc.health && doc.health.summary && typeof doc.health.summary === "object"
    ? doc.health.summary
    : {};
}

function lineLabelFor(lineId) {
  const doc = state.status;
  if (!doc) return lineId || "";
  const workflow = workflowsOf(doc)[lineId] || {};
  const summary = summaryOf(doc)[lineId] || {};
  return workflow.label || summary.label || lineId || "";
}

function isBuildLine(lineId) {
  const doc = state.status;
  if (!doc || !lineId) return false;
  const workflow = workflowsOf(doc)[lineId] || {};
  const summary = summaryOf(doc)[lineId] || {};
  return (workflow.kind || summary.kind || "") === "image_build";
}

function lineLabelsMap(doc) {
  const labels = {};
  const workflows = workflowsOf(doc);
  const summary = summaryOf(doc);
  for (const lineId of lineOrder(doc)) {
    labels[lineId] = (workflows[lineId] && workflows[lineId].label) || (summary[lineId] && summary[lineId].label) || lineId;
  }
  return labels;
}

function repoOf(doc) {
  const raw = doc && doc.source && typeof doc.source.repo === "string" ? doc.source.repo.trim() : "";
  return /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(raw) ? raw : "";
}

function selectedRun() {
  if (!state.status || !state.selectedRunId) return null;
  const runs = runsForSelection(state.status, "");
  return runs.find((run) => String(run.run_id) === String(state.selectedRunId)) || null;
}

function blockForRun(run) {
  if (!state.status || !run) return null;
  const daily =
    state.status.health && Array.isArray(state.status.health.daily)
      ? state.status.health.daily
      : [];
  const entry = daily.find((item) => item && item.date === run.date);
  return entry && entry.workflows && entry.workflows[run.lineId]
    ? entry.workflows[run.lineId]
    : null;
}

function runNumber(run) {
  if (!run) return "";
  const number = Number(run.run_number);
  if (Number.isFinite(number) && number > 0) return String(number);
  return run.run_id === null || run.run_id === undefined ? "" : String(run.run_id);
}

/* --- header and controls ---------------------------------------------------- */

function syncWindowButtons(days) {
  for (const button of document.querySelectorAll("#window-switch [data-window-days]")) {
    const active = Number(button.getAttribute("data-window-days")) === days;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", active ? "true" : "false");
  }
}

function syncTrendMetricButtons() {
  for (const button of document.querySelectorAll("#trend-metric [data-metric]")) {
    const active = button.getAttribute("data-metric") === state.trendMetric;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", active ? "true" : "false");
  }
  const title = el("trend-title");
  if (title) {
    title.textContent =
      state.trendMetric === "duration" ? "Total Duration Trend" : "Pass Rate Trend";
  }
}

function syncFilterControls() {
  const matrixHardware = el("matrix-hardware-filter");
  if (matrixHardware) matrixHardware.value = state.hardware;
  const showPassing = el("show-passing-jobs");
  if (showPassing) showPassing.checked = !state.onlyFailed;
}

/* --- time zone hooks (the shared shell owns #timeZoneSelect + Last Updated) -- */

/**
 * The shell (base.html + app.js) provides AMD's time zone select, the
 * `display_time_zone` localStorage key, `displayTimeZoneId()` and
 * `onTimeZoneChange()`. The pure render helpers keep their own compact
 * formatters; point them at the shell's chosen zone and redraw every timestamp
 * in place when it changes (AMD re-renders rather than reloading).
 */
function setupTimeZone() {
  const readZone = () => {
    if (typeof window.displayTimeZoneId === "function") {
      const id = window.displayTimeZoneId();
      return id === undefined ? undefined : id;
    }
    if (window.AppShell && typeof window.AppShell.getDisplayTimeZone === "function") {
      const choice = window.AppShell.getDisplayTimeZone();
      return {
        beijing: "Asia/Shanghai",
        pt: "America/Los_Angeles",
        utc: "UTC",
      }[choice];
    }
    return undefined;
  };
  setActiveTimeZone(readZone());
  if (typeof window.onTimeZoneChange === "function") {
    window.onTimeZoneChange(() => {
      setActiveTimeZone(readZone());
      if (state.status) renderStatus(state.status, { refetchRun: false });
    });
  }
}

function setStamp(value) {
  if (window.AppShell && typeof window.AppShell.setUpdatedAt === "function") {
    window.AppShell.setUpdatedAt(value || "");
  } else if (typeof window.setPageLastUpdated === "function" && value) {
    window.setPageLastUpdated(value);
  }
}

function updateHeader(doc) {
  state.generatedAt = doc.generated_at || "";
  setStamp(state.generatedAt);
  const cache = el("cache-status");
  if (cache) {
    cache.innerHTML = '<i class="bi bi-database"></i> static snapshot';
    cache.title = "Static snapshot: refresh reloads the latest published NPU snapshot";
  }
  const links = githubMenuLinks(doc);
  if (window.AppShell && typeof window.AppShell.setGithubLinks === "function") {
    window.AppShell.setGithubLinks(links);
  }
  const actionLinks = workflowActionLinks(doc);
  for (const anchor of document.querySelectorAll("[data-workflow-action]")) {
    const key = anchor.getAttribute("data-workflow-action") || "";
    const url = safeUrl(actionLinks[key]);
    if (url) {
      anchor.href = url;
      anchor.hidden = false;
      anchor.removeAttribute("aria-disabled");
      anchor.removeAttribute("tabindex");
    } else {
      anchor.removeAttribute("href");
      anchor.hidden = true;
      anchor.setAttribute("aria-disabled", "true");
      anchor.setAttribute("tabindex", "-1");
    }
  }
  const rangeLabel = el("range-label");
  if (rangeLabel) rangeLabel.textContent = String(doc.days || state.days);
  syncWindowButtons(state.days);
  syncTrendMetricButtons();
}

function renderLineControls(doc) {
  const ids = lineOrder(doc);
  const select = el("line-select");
  if (select) {
    select.innerHTML = lineSelectOptions(doc);
    select.value = ids.includes(state.selectedLine) ? state.selectedLine : "";
    select.disabled = ids.length === 0;
  }
  const buttons = el("matrix-line-filter");
  if (buttons) {
    const items = [
      `<button type="button" class="btn btn-outline-secondary${state.selectedLine === "" ? " active" : ""}" data-matrix-line="" aria-pressed="${state.selectedLine === "" ? "true" : "false"}">All NPU lines</button>`,
    ];
    for (const lineId of ids) {
      const active = state.selectedLine === lineId;
      items.push(
        `<button type="button" class="btn btn-outline-secondary${active ? " active" : ""}" data-matrix-line="${escapeHtml(lineId)}" aria-pressed="${active ? "true" : "false"}">${escapeHtml(shortLineLabel(lineId, doc))}</button>`,
      );
    }
    buttons.innerHTML = items.join("");
  }
}

/* --- section renderers ------------------------------------------------------ */

function renderDailySection() {
  if (!state.status) return;
  setHtml(
    "daily-rows",
    renderDailyOverviewRows(state.status, {
      selectedLine: state.selectedLine,
      selectedRunId: state.selectedRunId,
      medians: state.medians,
      now: Date.now(),
    }),
  );
}

function renderKpiSection() {
  if (!state.status) return;
  const run = selectedRun();
  const label = el("selected-run-label");
  if (!run) {
    if (label) {
      label.textContent = "\u2014";
      label.removeAttribute("title");
    }
    setHtml("selected-run-summary", renderRunKpis(null));
    return;
  }
  const runs = runsForSelection(state.status, "");
  const record = runs.find((item) => String(item.run_id) === String(run.run_id)) || run;
  const name = runNumber(record);
  if (label) {
    label.textContent = `${record.date || "\u2014"} \u00b7 ${lineLabelFor(record.lineId)} \u00b7 #${name}`;
    label.title = `Selected run ${record.run_id}${record.valid === false ? " (no valid jobs)" : ""}`;
  }
  setHtml(
    "selected-run-summary",
    renderRunKpis(record, {
      block: blockForRun(record),
      isBuild: isBuildLine(record.lineId),
      lineId: record.lineId,
      lineLabel: lineLabelFor(record.lineId),
      median: state.medians[record.lineId],
      now: Date.now(),
    }),
  );
}

function renderTestResults() {
  const run = selectedRun();
  const placeholder = el("jobs-placeholder");
  const content = el("jobs-content");
  const label = el("selected-jobs-label");

  if (!run) {
    let message = "Click a row in Daily Run Overview to see job details";
    if (state.status && !hasAnyRuns(state.status)) {
      message = "No scheduled runs in this window.";
    } else if (
      state.status &&
      state.selectedLine &&
      runsForSelection(state.status, state.selectedLine).length === 0
    ) {
      message = "No scheduled runs for the selected line in this window.";
    }
    if (placeholder) {
      placeholder.classList.remove("d-none");
      placeholder.innerHTML = `<i class="bi bi-arrow-left-circle" style="font-size: 2rem;"></i><p class="mt-2 mb-0">${escapeHtml(message)}</p>`;
    }
    if (content) content.classList.add("d-none");
    if (label) {
      label.textContent = "Select a run";
      label.removeAttribute("title");
    }
    return;
  }

  const block = blockForRun(run);
  if (label) {
    label.textContent = jobsBadge(run, state.runDetail, {
      block,
      isBuild: isBuildLine(run.lineId),
    });
    // AMD has no run-meta line; keep the run's created/head/attempt facts in
    // the badge tooltip instead of dropping them.
    label.title = runMetaTitle(run, state.runDetail, { now: Date.now() });
  }

  if (state.runError) {
    if (placeholder) {
      placeholder.classList.remove("d-none");
      placeholder.innerHTML = renderErrorAlert(
        `Run ${run.run_id} detail unavailable`,
        state.runError,
        { retryAttr: "data-retry-run", retryLabel: "Retry run detail" },
      );
    }
    if (content) content.classList.add("d-none");
    return;
  }

  if (!state.runDetail) {
    if (placeholder) {
      placeholder.classList.remove("d-none");
      placeholder.innerHTML = `<div class="spinner-border spinner-border-sm text-primary" role="status" aria-hidden="true"></div><p class="mt-2 mb-0">Loading run ${escapeHtml(String(run.run_id))} details\u2026</p>`;
    }
    if (content) content.classList.add("d-none");
    return;
  }

  const detail = state.runDetail;
  if (placeholder) placeholder.classList.add("d-none");
  if (content) content.classList.remove("d-none");
  setHtml("job-rows", renderJobRows(detail));
}

function renderMatrixSection() {
  const doc = state.status;
  if (!doc) return;
  const matrix =
    doc.job_status_matrix && typeof doc.job_status_matrix === "object"
      ? doc.job_status_matrix
      : { window_days: 0, columns: [], rows: [], slot_coverage: {} };
  const headNode = el("matrix-head");
  if (headNode) headNode.innerHTML = renderMatrixHead(matrix);
  const allRows = Array.isArray(matrix.rows) ? matrix.rows.filter(Boolean) : [];
  const filters = {
    line: state.selectedLine,
    hardware: state.hardware,
    onlyFailed: state.onlyFailed,
  };
  const shownRows = applyFilters(allRows, filters);
  let emptyMessage = "No job rows are available for this window yet.";
  if (state.selectedLine && !allRows.some((row) => row.line_id === state.selectedLine)) {
    emptyMessage = "No job rows for the selected line in this window yet.";
  } else if (allRows.length > 0 && shownRows.length === 0) {
    emptyMessage = "No job rows match the current line / hardware / Show passing jobs filters.";
  }
  const bodyNode = el("matrix-body");
  if (bodyNode) {
    bodyNode.innerHTML = renderMatrixRows(matrix, {
      filters,
      lineOrder: lineOrder(doc),
      lineLabels: lineLabelsMap(doc),
      repo: repoOf(doc),
      emptyMessage,
      // AMD's Pass / Total footer: visible lines + Hardware, all jobs, no
      // Show-passing filter, exactly like AMD's footer.
      passTotals: matrixPassTotals(doc, {
        line: state.selectedLine,
        hardware: state.hardware,
      }),
    });
  }
  const coverageNode = el("matrix-slot-coverage");
  if (coverageNode) {
    coverageNode.innerHTML = renderMatrixSlotCoverage(matrix, doc, {
      selectedLine: state.selectedLine,
    });
  }
}

/* --- trend chart ------------------------------------------------------------ */

function readChartColors() {
  try {
    const styles = getComputedStyle(document.documentElement);
    const read = (name, fallback) => (styles.getPropertyValue(name) || "").trim() || fallback;
    return {
      text: read("--bs-body-color", "#212529"),
      muted: read("--bs-secondary-color", "#6c757d"),
      grid: read("--bs-border-color", "#dee2e6"),
    };
  } catch (error) {
    return { text: "#212529", muted: "#6c757d", grid: "#dee2e6" };
  }
}

function destroyTrendChart() {
  if (trendChart && typeof trendChart.destroy === "function") {
    try {
      trendChart.destroy();
    } catch (error) {
      /* A chart that failed to construct cannot hold the canvas. */
    }
  }
  trendChart = null;
}

function setTrendPlaceholder(message) {
  destroyTrendChart();
  const placeholder = el("trend-placeholder");
  if (placeholder) {
    placeholder.hidden = false;
    placeholder.textContent = message;
  }
  const canvas = el("trend-chart");
  if (canvas) {
    canvas.hidden = true;
    canvas.setAttribute("aria-label", message);
  }
}

function renderTrend() {
  if (!state.status || state.trendHidden) return;
  destroyTrendChart();
  const canvas = el("trend-chart");
  const placeholder = el("trend-placeholder");
  if (state.selectedLine && isBuildLine(state.selectedLine)) {
    setTrendPlaceholder(
      "The image build line has no test pass-rate trend. Select All NPU lines or a test line to see it.",
    );
    return;
  }
  if (!canvas || typeof window.Chart !== "function") {
    setTrendPlaceholder("Trend chart unavailable \u2014 the local Chart.js bundle did not load.");
    return;
  }
  const trend = trendSeries(state.status, {
    metric: state.trendMetric,
    lineId: state.selectedLine,
  });
  const hasData = trend.series.some((item) => item.data.some((value) => value !== null));
  if (!hasData) {
    setTrendPlaceholder(
      state.trendMetric === "duration"
        ? "No test-line duration data in this window yet."
        : "No pass-rate data for test lines in this window yet.",
    );
    return;
  }
  const colors = readChartColors();
  const duration = state.trendMetric === "duration";
  const datasets = trend.series.map((item, index) => {
    const baseColor = trendColorFor(item.line_id, index);
    const pointColors = item.data.map((value, pointIndex) => {
      if (value === null || value === undefined) return "#adb5bd";
      if (duration) {
        const counts = item.counts[pointIndex] || {};
        return slowFactor(state.medians[item.line_id], Number(counts.minutes) || 0)
          ? "#fd7e14"
          : baseColor;
      }
      return passRateColor(value);
    });
    return {
      label: item.label,
      lineId: item.line_id,
      data: item.data,
      borderColor: baseColor,
      backgroundColor: baseColor,
      pointBackgroundColor: pointColors,
      pointBorderColor: pointColors,
      borderWidth: 2,
      pointRadius: 4,
      pointHoverRadius: 6,
      fill: false,
      tension: 0.2,
      spanGaps: true,
      runCounts: item.counts,
      durationMode: duration,
    };
  });
  try {
    trendChart = new window.Chart(canvas.getContext("2d"), {
      type: "line",
      data: { labels: trend.labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        scales: {
          y: duration
            ? {
                min: 0,
                ticks: { color: colors.muted, callback: (value) => `${value}h` },
                grid: { color: colors.grid },
                border: { color: colors.grid },
                title: { display: true, text: "Total Duration (hours)", color: colors.muted },
              }
            : {
                min: 0,
                max: 105,
                ticks: {
                  stepSize: 20,
                  color: colors.muted,
                  callback: (value) => `${value}%`,
                },
                grid: { color: colors.grid },
                border: { color: colors.grid },
                title: { display: true, text: "Test Pass Rate %", color: colors.muted },
              },
          x: {
            ticks: { color: colors.muted, maxRotation: 0, autoSkip: true, autoSkipPadding: 14 },
            grid: { display: false },
          },
        },
        plugins: {
          legend: {
            labels: {
              usePointStyle: true,
              pointStyle: "circle",
              font: { size: 11 },
              color: colors.text,
            },
          },
          tooltip: {
            callbacks: {
              label(context) {
                const raw = context.parsed ? context.parsed.y : null;
                const dataset = context.dataset;
                const counts = dataset.runCounts
                  ? dataset.runCounts[context.dataIndex]
                  : null;
                if (raw === null || raw === undefined) {
                  return `${dataset.label}: N/A`;
                }
                if (dataset.durationMode) {
                  const minutes = counts && counts.minutes !== undefined ? Number(counts.minutes) : raw * 60;
                  const factor = slowFactor(state.medians[dataset.lineId], minutes);
                  return `${dataset.label}: ${formatDuration(minutes)}${factor ? ` (${factor.toFixed(1)}\u00d7 median)` : ""}`;
                }
                const total = counts ? counts.total : 0;
                if (!counts || total === 0) return `${dataset.label}: ${raw}%`;
                return `${dataset.label}: ${raw}% (${counts.passed}/${total} runs passed)`;
              },
            },
          },
        },
      },
    });
  } catch (error) {
    setTrendPlaceholder("Trend chart could not be rendered in this browser.");
    return;
  }
  if (placeholder) placeholder.hidden = true;
  canvas.hidden = false;
  canvas.setAttribute(
    "aria-label",
    duration
      ? `Total duration trend for test lines: ${trend.series.map((item) => item.label).join(", ")}. Days without completed valid runs are gaps, not zero.`
      : `Pass rate trend for test lines: ${trend.series.map((item) => item.label).join(", ")}. Days without completed valid runs are gaps, not zero.`,
  );
}

function applyTrendVisibility(hidden) {
  state.trendHidden = Boolean(hidden);
  const card = el("trend-card");
  if (card) card.classList.toggle("d-none", state.trendHidden);
  const overview = el("overview-card");
  if (overview) overview.classList.toggle("mb-3", !state.trendHidden);
  const button = el("trend-toggle");
  if (button) {
    const span = button.querySelector("span");
    if (span) span.textContent = state.trendHidden ? "Show trend" : "Hide trend";
    button.setAttribute("aria-expanded", state.trendHidden ? "false" : "true");
  }
  if (state.trendHidden) destroyTrendChart();
  else renderTrend();
}

function toggleTrend() {
  const next = !state.trendHidden;
  try {
    localStorage.setItem(TREND_HIDDEN_KEY, next ? "1" : "");
  } catch (error) {
    /* private mode: the preference just does not persist */
  }
  applyTrendVisibility(next);
}

function changeTrendMetric(metric) {
  if (metric !== "pass_rate" && metric !== "duration") return;
  state.trendMetric = metric;
  syncTrendMetricButtons();
  renderTrend();
}

/* --- status loading --------------------------------------------------------- */

function renderWarningsSection(doc) {
  const warnings = Array.isArray(doc.warnings) ? doc.warnings : [];
  const degraded = Boolean(doc.degraded || warnings.length > 0);
  const html = renderWarnings(warnings, { degraded });
  const node = el("warnings");
  if (node) {
    node.innerHTML = html;
    node.hidden = !html;
  }
  const empty = el("empty-state");
  if (empty) {
    if (!hasAnyRuns(doc)) {
      empty.classList.remove("d-none");
      empty.innerHTML = `<i class="bi bi-info-circle me-1"></i> No scheduled runs in this ${doc.days || state.days}-day window. This page is a static snapshot; run the collector to publish data.`;
    } else {
      empty.classList.add("d-none");
      empty.innerHTML = "";
    }
  }
}

function showStatusLoading(days) {
  syncWindowButtons(days);
  syncTrendMetricButtons();
  const loading = el("main-loading");
  if (loading) loading.classList.remove("d-none");
  const error = el("main-error");
  if (error) {
    error.classList.add("d-none");
    error.innerHTML = "";
  }
  const dashboard = el("dashboard");
  if (dashboard) dashboard.classList.add("d-none");
  state.generatedAt = "";
  const cache = el("cache-status");
  if (cache) {
    cache.innerHTML = "";
    cache.removeAttribute("title");
  }
  const rangeLabel = el("range-label");
  if (rangeLabel) rangeLabel.textContent = String(days);
  const warnings = el("warnings");
  if (warnings) {
    warnings.hidden = true;
    warnings.innerHTML = "";
  }
  const empty = el("empty-state");
  if (empty) empty.classList.add("d-none");
  const placeholder = el("jobs-placeholder");
  if (placeholder) {
    placeholder.classList.remove("d-none");
    placeholder.innerHTML = '<div class="spinner-border spinner-border-sm text-primary" role="status" aria-hidden="true"></div><p class="mt-2 mb-0">Loading run details\u2026</p>';
  }
  const content = el("jobs-content");
  if (content) content.classList.add("d-none");
  destroyTrendChart();
}

function hideStatusLoading() {
  const loading = el("main-loading");
  if (loading) loading.classList.add("d-none");
  const error = el("main-error");
  if (error) {
    error.classList.add("d-none");
    error.innerHTML = "";
  }
  const dashboard = el("dashboard");
  if (dashboard) dashboard.classList.remove("d-none");
}

function showStatusError(days, message) {
  state.status = null;
  state.selectedRunId = "";
  state.runDetail = null;
  state.runError = message;
  state.loadingRunId = "";
  state.medians = {};
  state.generatedAt = "";
  syncWindowButtons(days);
  destroyTrendChart();
  setStamp("");
  const cache = el("cache-status");
  if (cache) {
    cache.innerHTML = "";
    cache.removeAttribute("title");
  }
  const loading = el("main-loading");
  if (loading) loading.classList.add("d-none");
  const dashboard = el("dashboard");
  if (dashboard) dashboard.classList.add("d-none");
  const errorNode = el("main-error");
  if (errorNode) {
    errorNode.classList.remove("d-none");
    errorNode.innerHTML = renderErrorAlert(
      `${days}-day snapshot unavailable`,
      message,
      { retryAttr: "data-retry-status", retryLabel: "Retry" },
    );
  }
}

async function loadStatus(days, options = {}) {
  state.days = days;
  state.statusRequest += 1;
  const requestId = state.statusRequest;
  state.runRequest += 1;
  state.status = null;
  state.runDetail = null;
  state.runError = "";
  state.loadingRunId = "";
  state.medians = {};
  showStatusLoading(days);

  const url = apiUrl(`/api/nightly-ci/status-days-${days}.json`);
  let response;
  try {
    response = await fetch(url, {
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
  } catch (error) {
    if (requestId !== state.statusRequest) return;
    showStatusError(
      days,
      `Network error while loading the ${days}-day snapshot: ${errorMessage(error)}. Check that the site is served and the snapshot exists, then retry.`,
    );
    return;
  }
  if (requestId !== state.statusRequest) return;
  if (!response.ok) {
    showStatusError(
      days,
      `The ${days}-day snapshot could not be loaded (HTTP ${response.status}). Run the collector and rebuild the site, then retry.`,
    );
    return;
  }
  let doc;
  try {
    doc = await response.json();
  } catch (error) {
    if (requestId !== state.statusRequest) return;
    showStatusError(
      days,
      `The ${days}-day snapshot is not valid JSON. Re-run the collector to republish it, then retry.`,
    );
    return;
  }
  if (requestId !== state.statusRequest) return;
  if (!doc || typeof doc !== "object" || !doc.health || typeof doc.health !== "object") {
    showStatusError(
      days,
      `The ${days}-day snapshot has an unexpected shape (missing health block). Re-run the collector, then retry.`,
    );
    return;
  }
  try {
    renderStatus(doc, { refetchRun: true });
  } catch (error) {
    showStatusError(
      days,
      `The ${days}-day snapshot could not be rendered: ${errorMessage(error)}.`,
    );
  }
}

function renderStatus(doc, options = {}) {
  state.status = doc;
  state.medians = medianDurations(doc);
  const ids = lineOrder(doc);
  if (state.selectedLine && !ids.includes(state.selectedLine)) {
    state.selectedLine = "";
  }
  updateHeader(doc);
  renderLineControls(doc);

  const allRuns = runsForSelection(doc, "");
  let target = state.selectedRunId
    ? allRuns.find((run) => String(run.run_id) === String(state.selectedRunId))
    : null;
  if (target && state.selectedLine && target.lineId !== state.selectedLine) {
    target = null;
  }
  if (!target) {
    target = pickDefaultRun(doc, state.selectedLine);
  }
  const nextRunId = target ? String(target.run_id) : "";
  const runChanged = nextRunId !== String(state.selectedRunId || "");
  state.selectedRunId = nextRunId;
  if (runChanged || options.refetchRun) {
    state.runDetail = null;
    state.runError = "";
    state.loadingRunId = "";
  }

  syncFilterControls();
  renderWarningsSection(doc);
  renderDailySection();
  renderKpiSection();
  renderMatrixSection();
  renderTestResults();
  renderTrend();
  hideStatusLoading();
  if (state.selectedRunId && (runChanged || options.refetchRun)) {
    loadRun(state.selectedRunId);
  }
}

/* --- run details ------------------------------------------------------------ */

function showRunError(message) {
  state.runDetail = null;
  state.runError = message;
  state.loadingRunId = "";
  renderTestResults();
}

async function loadRun(runId) {
  if (!state.status || !state.selectedRunId) {
    renderTestResults();
    return;
  }
  if (String(state.selectedRunId) !== String(runId)) return;
  state.runRequest += 1;
  const requestId = state.runRequest;
  state.runDetail = null;
  state.runError = "";
  state.loadingRunId = String(runId);
  renderTestResults();

  const url = apiUrl(`/api/nightly-ci/runs/${encodeURIComponent(runId)}.json`);
  let response;
  try {
    response = await fetch(url, {
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
  } catch (error) {
    if (requestId !== state.runRequest || String(state.selectedRunId) !== String(runId)) return;
    showRunError(
      `Network error while loading run ${runId} detail: ${errorMessage(error)}.`,
    );
    return;
  }
  if (requestId !== state.runRequest || String(state.selectedRunId) !== String(runId)) return;
  if (!response.ok) {
    showRunError(
      response.status === 404
        ? `Run detail for run ${runId} is not available in this snapshot (HTTP 404). The snapshot may have been published without this run file; pick another run or rebuild the snapshot.`
        : `Run detail for run ${runId} could not be loaded (HTTP ${response.status}).`,
    );
    return;
  }
  let detail;
  try {
    detail = await response.json();
  } catch (error) {
    if (requestId !== state.runRequest || String(state.selectedRunId) !== String(runId)) return;
    showRunError(`Run detail for run ${runId} is not valid JSON.`);
    return;
  }
  if (requestId !== state.runRequest || String(state.selectedRunId) !== String(runId)) return;
  if (!detail || typeof detail !== "object" || !Array.isArray(detail.jobs)) {
    showRunError(
      `Run detail for run ${runId} has an unexpected shape (missing jobs list).`,
    );
    return;
  }
  state.runDetail = detail;
  state.runError = "";
  state.loadingRunId = "";
  renderTestResults();
}

function selectRun(runId) {
  if (!state.status) return;
  const value = runId === null || runId === undefined ? "" : String(runId);
  const previous = String(state.selectedRunId || "");
  const sameLoaded =
    value !== "" &&
    value === previous &&
    (state.runDetail !== null || state.loadingRunId === value);
  if (sameLoaded) {
    renderKpiSection();
    renderDailySection();
    renderTestResults();
    return;
  }
  state.selectedRunId = value;
  state.runDetail = null;
  state.runError = "";
  state.loadingRunId = "";
  renderKpiSection();
  renderDailySection();
  renderTestResults();
  if (!value) return;
  loadRun(value);
}

function selectLine(lineId) {
  if (!state.status) return;
  const next = lineId ? String(lineId) : "";
  if (state.selectedLine === next) return;
  state.selectedLine = next;
  const current = selectedRun();
  let targetRunId = current ? String(current.run_id) : "";
  if (next && (!current || current.lineId !== next)) {
    const fallback = pickDefaultRun(state.status, next);
    targetRunId = fallback ? String(fallback.run_id) : "";
  } else if (!next && !current) {
    const fallback = pickDefaultRun(state.status, next);
    targetRunId = fallback ? String(fallback.run_id) : "";
  }
  const changed = targetRunId !== String(state.selectedRunId || "");
  state.selectedRunId = targetRunId;
  if (changed) {
    state.runDetail = null;
    state.runError = "";
    state.loadingRunId = "";
  }
  renderLineControls(state.status);
  syncFilterControls();
  renderDailySection();
  renderKpiSection();
  renderMatrixSection();
  renderTestResults();
  renderTrend();
  if (changed && targetRunId) loadRun(targetRunId);
}

function setHardware(value) {
  state.hardware = value || "";
  syncFilterControls();
  renderMatrixSection();
}

function setOnlyFailed(value) {
  state.onlyFailed = Boolean(value);
  syncFilterControls();
  renderMatrixSection();
}

/* --- Copy as image (AMD's copyScreenshot, html2canvas served locally) -------- */

function loadHtml2canvas() {
  if (window.html2canvas) return Promise.resolve(window.html2canvas);
  if (!html2canvasLoad) {
    html2canvasLoad = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      // Local copy (vendor/html2canvas@1.4.1); AMD lazily loads the same
      // library from a CDN, but this dashboard makes no external requests.
      script.src = apiUrl("/static/vendor/html2canvas/html2canvas.min.js");
      script.onload = () => resolve(window.html2canvas);
      script.onerror = () => {
        html2canvasLoad = null;
        reject(new Error("could not load html2canvas"));
      };
      document.head.appendChild(script);
    });
  }
  return html2canvasLoad;
}

function downloadBlob(blob, fileName) {
  const anchor = document.createElement("a");
  anchor.href = URL.createObjectURL(blob);
  anchor.download = fileName;
  document.body.appendChild(anchor);
  anchor.click();
  setTimeout(() => {
    URL.revokeObjectURL(anchor.href);
    anchor.remove();
  }, 1000);
}

// `region` is one element, or [first, last] for everything from the top of
// `first` to the bottom of `last`. `ready` lets a caller wait for data.
// Anything tagged data-no-capture (the button itself, selects, toggles) is
// left out of the picture. Mirrors AMD's copyScreenshot helper.
function copyScreenshot(button, region, name, ready) {
  if (!button) return;
  const [first, last] = Array.isArray(region) ? region : [region, region];
  if (!first || !last) return;
  const opts = {
    backgroundColor: "#ffffff",
    scale: Math.min(2, window.devicePixelRatio || 1),
    // A closed <details> shows only its <summary>; html2canvas draws the rest
    // of it anyway, over whatever follows.
    ignoreElements: (node) =>
      (node.hasAttribute && node.hasAttribute("data-no-capture")) ||
      (node.parentElement &&
        node.parentElement.tagName === "DETAILS" &&
        !node.parentElement.open &&
        node.tagName !== "SUMMARY"),
    windowWidth: document.documentElement.scrollWidth,
  };
  let target = first;
  if (last !== first) {
    // Their common parent, cropped to the span between them. The crop is
    // measured on the copy html2canvas renders, not at the click: anything
    // that finishes loading in between (the library itself on the first
    // click) grows the page, and a crop measured earlier cut off its bottom.
    while (!target.contains(last)) target = target.parentElement;
    opts.onclone = (doc, clonedTarget) => {
      const clonedFirst = doc.querySelector("[data-shot-first]");
      const clonedLast = doc.querySelector("[data-shot-last]");
      if (!clonedFirst) return;
      const top = clonedFirst.getBoundingClientRect().top;
      opts.y = top - clonedTarget.getBoundingClientRect().top;
      opts.height =
        (clonedLast && clonedLast.getClientRects().length ? clonedLast : clonedFirst).getBoundingClientRect().bottom -
        top;
    };
  }

  const label = button.querySelector("span") || button;
  const idle = label.textContent;
  button.disabled = true;
  label.textContent = "Rendering…";

  const png = Promise.all([loadHtml2canvas(), ready])
    .then(([h2c]) => {
      // The clone is taken when html2canvas starts, so the markers only need
      // to outlive that call.
      first.setAttribute("data-shot-first", "");
      last.setAttribute("data-shot-last", "");
      const shot = h2c(target, opts);
      first.removeAttribute("data-shot-first");
      last.removeAttribute("data-shot-last");
      return shot;
    })
    .then(
      (canvas) =>
        new Promise((resolve, reject) =>
          canvas.toBlob(
            (blob) => (blob ? resolve(blob) : reject(new Error("empty image"))),
            "image/png",
          ),
        ),
    );
  const download = () =>
    png.then((blob) => {
      downloadBlob(blob, `${name}.png`);
      return "Downloaded PNG";
    });
  let done;
  try {
    // The clipboard write starts now, inside the click, with the image still
    // rendering: a browser that only lets a page write the clipboard straight
    // after a click would refuse a write made later.
    if (!(window.isSecureContext && navigator.clipboard && window.ClipboardItem)) throw 0;
    done = navigator.clipboard
      .write([new ClipboardItem({ "image/png": png })])
      .then(() => "Copied image", download);
  } catch (error) {
    done = download();
  }
  done
    .then((text) => text, () => "Image failed")
    .then((text) => {
      label.textContent = text;
      button.disabled = false;
      setTimeout(() => {
        label.textContent = idle;
      }, 2500);
    });
}

function copyOverviewImage() {
  const first = el("nightly-header");
  const last = el("nightly-top");
  if (!first || !last) return;
  const day = new Date().toISOString().slice(0, 10);
  copyScreenshot(el("nightly-shot"), [first, last], `nightly-ci-${day}`, Promise.resolve());
}

function copyPrImage() {
  // AMD enables this button only when a CI Monitor report has loaded; NPU does
  // not collect the report yet, so the button stays disabled (no fake data).
  const card = el("prCard");
  if (!card) return;
  copyScreenshot(el("prShot"), card, "nightly-ci-cause-fix-prs", Promise.resolve());
}

/* --- events and boot -------------------------------------------------------- */

function handleDocumentClick(event) {
  const target = event.target;
  if (!(target instanceof Element)) return;
  if (target.closest("[data-retry-status]")) {
    loadStatus(state.days);
    return;
  }
  if (target.closest("[data-retry-run]")) {
    if (state.selectedRunId) loadRun(state.selectedRunId);
    return;
  }
  if (target.closest("#nightly-shot")) {
    copyOverviewImage();
    return;
  }
  if (target.closest("#prShot")) {
    copyPrImage();
    return;
  }
  if (target.closest("#refresh-button")) {
    loadStatus(state.days);
    return;
  }
  if (target.closest("#trend-toggle")) {
    toggleTrend();
    return;
  }
  const metricButton = target.closest("[data-metric]");
  if (metricButton) {
    changeTrendMetric(metricButton.getAttribute("data-metric") || "");
    return;
  }
  const windowButton = target.closest("#window-switch [data-window-days]");
  if (windowButton) {
    const days = Number(windowButton.getAttribute("data-window-days"));
    if (Number.isFinite(days) && (days !== state.days || !state.status)) {
      loadStatus(days);
    }
    return;
  }
  const matrixLine = target.closest("[data-matrix-line]");
  if (matrixLine) {
    selectLine(matrixLine.getAttribute("data-matrix-line") || "");
    return;
  }
  const row = target.closest("tr.run-row[data-run-id]");
  if (row) {
    if (target.closest("a")) return;
    const runId = row.getAttribute("data-run-id") || "";
    if (runId) selectRun(runId);
  }
}

function handleKeyDown(event) {
  if (event.key !== "Enter" && event.key !== " ") return;
  const target = event.target;
  if (!(target instanceof Element)) return;
  const row = target.closest("tr.run-row[data-run-id]");
  if (!row) return;
  if (target.closest("a, button, input, select, textarea")) return;
  event.preventDefault();
  const runId = row.getAttribute("data-run-id") || "";
  if (runId) selectRun(runId);
}

function bindEvents() {
  const lineSelect = el("line-select");
  if (lineSelect) {
    lineSelect.addEventListener("change", (event) => {
      selectLine(event.target.value);
    });
  }
  const matrixHardware = el("matrix-hardware-filter");
  if (matrixHardware) {
    matrixHardware.addEventListener("change", (event) => {
      setHardware(event.target.value);
    });
  }
  const showPassing = el("show-passing-jobs");
  if (showPassing) {
    showPassing.addEventListener("change", (event) => {
      setOnlyFailed(!event.target.checked);
    });
  }
  document.addEventListener("click", handleDocumentClick);
  document.addEventListener("keydown", handleKeyDown);
}

function init() {
  setupTimeZone();
  let hidden = false;
  try {
    hidden = localStorage.getItem(TREND_HIDDEN_KEY) === "1";
  } catch (error) {
    hidden = false;
  }
  syncWindowButtons(state.days);
  syncTrendMetricButtons();
  bindEvents();
  applyTrendVisibility(hidden);
  loadStatus(state.days);
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
}
