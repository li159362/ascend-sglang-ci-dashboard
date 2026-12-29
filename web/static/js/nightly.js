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
 *   - Daily Run Overview run search (id / #number / Beijing date / commit /
 *     status / workflow) and status filter (Failed / Passed / Running / Skipped
 *     / Cancelled). Filtering keeps the selected run when it is still visible,
 *     otherwise selects the first visible run; a no-match view clears the
 *     selection and shows honest empty states. Row click and Enter/Space
 *     selection and the #reportCard date anchors are unchanged;
 *   - Pass Rate / Duration trend toggle and Hide trend (localStorage);
 *   - Beijing time locked for this page (Asia/Shanghai, UTC+8): the shared
 *     timezone select shows only Beijing and every run/job/report/stamp time
 *     renders in Beijing time; "Copy as image" (local html2canvas);
 *   - the CI Monitor AI report modules fed by the static
 *     `/api/nightly-ci/ai-report/index.json` + `<date>.json` API: Cause & Fix
 *     PRs (workflow filter All / Nightly Test / PR Test / Workflow unknown plus
 *     the kept kind filter and hardware selector), CI Monitor Daily Report
 *     (with the issue-comments show/hide toggle), CI Failures by PR Author, the
 *     shared report date selectors, the selected run's Daily report link and
 *     the job table's Cause PR / In-flight fix cells. Missing data keeps honest
 *     pending/empty states; nothing is fabricated;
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
  aiReportFileNames,
  followedReportForRun,
  jobCauseFixCells,
  nextDate,
  normalizeReport,
  normalizeReportIndex,
  renderBoard,
  renderPrCardBody,
  renderReportBody,
  renderReportEmpty,
  renderReportStatus,
  reportDateOptions,
  runReportTarget,
  runLocalDate,
  selectReportDate,
} from "./nightly-ai-report.js";
import {
  applyFilters,
  escapeHtml,
  formatDuration,
  formatTimestamp,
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
  runFiltersActive,
  runMatchesFilters,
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
const BEIJING_CHOICE = "beijing";
const BEIJING_ZONE = "Asia/Shanghai";

const state = {
  days: DEFAULT_WINDOW,
  status: null,
  selectedLine: "",
  selectedRunId: "",
  runSearch: "",
  runStatus: "all",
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
  /* CI Monitor AI reports (index + selected report + the run's job mapping). */
  reportIndex: null,
  reportIndexLoaded: false,
  reportIndexError: "",
  reportDates: [],
  selectedReportDate: "",
  reportDetail: null,
  reportDetailDate: "",
  reportError: "",
  reportUnpublished: false,
  reportLoading: false,
  reportCache: {},
  reportRequests: {},
  reportRequestSeq: 0,
  reportIndexSeq: 0,
  reportFollowRunKey: "",
  reportFollowDate: "",
  prWorkflow: "all",
  prKind: "all",
  prImage: "all",
  commentsShown: true,
  jobReportKey: "",
  jobReportDate: "",
  jobReportCandidates: [],
  jobReports: [],
  jobReportPending: false,
  jobReportChecked: false,
  jobReportSeq: 0,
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
  // run.date is the Beijing day used for overview/report mapping; the daily
  // block is keyed by the snapshot's day (`sourceDate`).
  const entry = daily.find((item) => item && item.date === (run.sourceDate || run.date));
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
  const search = el("run-search");
  if (search && search.value !== state.runSearch) search.value = state.runSearch;
  const runStatus = el("run-status-filter");
  if (runStatus) runStatus.value = state.runStatus || "all";
  const clear = el("run-filters-clear");
  if (clear) {
    clear.classList.toggle(
      "d-none",
      !runFiltersActive({ search: state.runSearch, status: state.runStatus }),
    );
  }
}

function runFiltersNowActive() {
  return runFiltersActive({ search: state.runSearch, status: state.runStatus });
}

/** True when `run` still belongs to the selected line and the run search/status filters. */
function runVisibleForFilters(run) {
  if (!run) return false;
  if (state.selectedLine && run.lineId !== state.selectedLine) return false;
  return runMatchesFilters(state.status, run, {
    search: state.runSearch,
    status: state.runStatus,
  });
}

/* --- time zone hooks (the shared shell owns #timeZoneSelect + Last Updated) -- */

/**
 * The shell (base.html + app.js) provides AMD's time zone select, the
 * `display_time_zone` localStorage key, `displayTimeZoneId()` and
 * `onTimeZoneChange()`. Nightly CI is a Beijing-time page: every run/job time,
 * report/issue timestamp, Last Updated stamp and selector date is shown in
 * Asia/Shanghai (UTC+8), so this page ignores the viewer's zone choice and
 * locks the selector to Beijing. The saved preference is restored afterwards so
 * the other pages keep their own zone.
 */
function setupTimeZone() {
  setActiveTimeZone(BEIJING_ZONE);
  if (typeof window.onTimeZoneChange === "function") {
    window.onTimeZoneChange(() => {
      setActiveTimeZone(BEIJING_ZONE);
      if (state.status) renderStatus(state.status, { refetchRun: false });
    });
  }
}

function lockBeijingTime() {
  let saved = null;
  try {
    saved = window.localStorage ? window.localStorage.getItem("display_time_zone") : null;
  } catch (error) {
    saved = null;
  }
  // Switch the shell's own zone (Last Updated / stamp formatter) to Beijing for
  // this page. Registering our handler first keeps setDisplayTimeZone from
  // reloading the page; the saved choice is restored right after.
  try {
    if (
      typeof window.setDisplayTimeZone === "function" &&
      typeof window.getDisplayTimeZone === "function" &&
      window.getDisplayTimeZone() !== BEIJING_CHOICE
    ) {
      window.setDisplayTimeZone(BEIJING_CHOICE);
    }
  } catch (error) {
    /* shell unavailable: our own formatters still use Beijing time */
  }
  try {
    if (window.localStorage) {
      if (saved === null) window.localStorage.removeItem("display_time_zone");
      else window.localStorage.setItem("display_time_zone", saved);
    }
  } catch (error) {
    /* private mode */
  }
  setActiveTimeZone(BEIJING_ZONE);
  const select = el("timeZoneSelect");
  if (select) {
    select.innerHTML = '<option value="beijing" selected>Beijing time (UTC+8)</option>';
    select.value = BEIJING_CHOICE;
    select.disabled = true;
    select.title = "Nightly CI always shows Beijing time (Asia/Shanghai, UTC+8)";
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
      search: state.runSearch,
      status: state.runStatus,
      medians: state.medians,
      reportDates: state.reportDates,
      now: Date.now(),
    }),
  );
  const count = el("run-filter-count");
  if (count) {
    if (!runFiltersNowActive()) {
      count.textContent = "";
      count.classList.add("d-none");
    } else {
      const scoped = runsForSelection(state.status, state.selectedLine);
      const visible = scoped.filter((run) =>
        runMatchesFilters(state.status, run, {
          search: state.runSearch,
          status: state.runStatus,
        }),
      ).length;
      count.textContent = `${visible} of ${scoped.length} run${scoped.length === 1 ? "" : "s"}`;
      count.classList.remove("d-none");
    }
  }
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
    const dateLabel = record.date ? `${record.date} CST` : "\u2014";
    label.textContent = `${dateLabel} \u00b7 ${lineLabelFor(record.lineId)} \u00b7 #${name}`;
    label.title = `Selected run ${record.run_id} \u00b7 dates: Asia/Shanghai (UTC+8)${record.valid === false ? " \u00b7 no valid jobs" : ""}`;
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
  updateRunReportLink();
  const run = selectedRun();
  const placeholder = el("jobs-placeholder");
  const content = el("jobs-content");
  const label = el("selected-jobs-label");

  if (!run) {
    let message = "Click a row in Daily Run Overview to see job details";
    const scopedRuns = state.status ? runsForSelection(state.status, state.selectedLine) : [];
    if (state.status && !hasAnyRuns(state.status)) {
      message = "No scheduled runs in this window.";
    } else if (state.status && state.selectedLine && scopedRuns.length === 0) {
      message = "No scheduled runs for the selected line in this window.";
    } else if (state.status && runFiltersNowActive() && scopedRuns.length > 0) {
      message = "No runs match the current search / status filters.";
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
  // Cause PR / In-flight fix cells come from the report's problem/job map,
  // matched by GitHub job id across the run's Beijing-date report and the next
  // day's report (for jobs that finished after local midnight). Anything unmapped
  // stays an em dash with an honest tooltip.
  const key = jobReportKey(run);
  const synced = state.jobReportKey === key;
  setHtml(
    "job-rows",
    renderJobRows(detail, {
      causeFix: (job) =>
        jobCauseFixCells(job, {
          reports: synced ? state.jobReports : [],
          reportDate: synced ? state.jobReportDate : runLocalDate(run),
          candidates: synced ? state.jobReportCandidates : [],
          checked: synced && state.jobReportChecked && !state.jobReportPending,
        }),
    }),
  );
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
  updateRunReportLink();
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
  updateRunReportLink();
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
  if (target && !runVisibleForFilters(target)) {
    target = null;
  }
  if (!target) {
    target = pickDefaultRun(doc, state.selectedLine, {
      search: state.runSearch,
      status: state.runStatus,
    });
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
  syncRunReports(selectedRun());
  followRunReport();
  renderWarningsSection(doc);
  renderDailySection();
  renderKpiSection();
  renderMatrixSection();
  renderTestResults();
  renderTrend();
  hideStatusLoading();
  renderAiReportSection();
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
  syncRunReports(selectedRun());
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
  syncRunReports(selectedRun());
  followRunReport();
  renderKpiSection();
  renderDailySection();
  renderTestResults();
  if (!value) return;
  loadRun(value);
}

function applyRunFilters() {
  if (!state.status) return;
  syncFilterControls();
  const current = selectedRun();
  let targetRunId = runVisibleForFilters(current) ? String(current.run_id) : "";
  if (!targetRunId) {
    const fallback = pickDefaultRun(state.status, state.selectedLine, {
      search: state.runSearch,
      status: state.runStatus,
    });
    targetRunId = fallback ? String(fallback.run_id) : "";
  }
  const changed = targetRunId !== String(state.selectedRunId || "");
  if (changed) {
    state.selectedRunId = targetRunId;
    state.runDetail = null;
    state.runError = "";
    state.loadingRunId = "";
    syncRunReports(selectedRun());
    followRunReport();
  }
  renderDailySection();
  renderKpiSection();
  renderTestResults();
  if (changed && targetRunId) loadRun(targetRunId);
}

function selectLine(lineId) {
  if (!state.status) return;
  const next = lineId ? String(lineId) : "";
  if (state.selectedLine === next) return;
  state.selectedLine = next;
  const current = selectedRun();
  let targetRunId = current ? String(current.run_id) : "";
  if (current && !runVisibleForFilters(current)) {
    targetRunId = "";
  }
  if (!targetRunId) {
    const fallback = pickDefaultRun(state.status, next, {
      search: state.runSearch,
      status: state.runStatus,
    });
    targetRunId = fallback ? String(fallback.run_id) : "";
  }
  const changed = targetRunId !== String(state.selectedRunId || "");
  state.selectedRunId = targetRunId;
  if (changed) {
    state.runDetail = null;
    state.runError = "";
    state.loadingRunId = "";
  }
  syncRunReports(selectedRun());
  followRunReport();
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
  // AMD enables this button only when a report with visible PR rows is loaded.
  const card = el("prCard");
  const button = el("prShot");
  if (!card || !button || button.disabled) return;
  const day = state.selectedReportDate || new Date().toISOString().slice(0, 10);
  copyScreenshot(
    button,
    card,
    `nightly-ci-cause-fix-prs-${day}-${state.prWorkflow}-${state.prKind}-${state.prImage}`,
    Promise.resolve(),
  );
}


/* --- CI Monitor AI reports (Cause & Fix PRs, Daily Report, PR-author board) - */

function reportApiUrls(date) {
  return aiReportFileNames(date).map((name) =>
    apiUrl(`/api/nightly-ci/ai-report/${name}`),
  );
}

function indexIssueForDate(date) {
  const issues =
    state.reportIndex && Array.isArray(state.reportIndex.issues)
      ? state.reportIndex.issues
      : [];
  return issues.find((issue) => issue && issue.date === date) || null;
}

function jobReportKey(run) {
  if (!run) return "";
  return `${run.run_id}|${runLocalDate(run)}`;
}

function cachedReportForRun(run) {
  if (!run) return null;
  const date = runLocalDate(run);
  return date && state.reportCache[date] ? state.reportCache[date] : null;
}

// One fetch per date however it is asked for: the report picker, the PR card,
// the run's report link and the job table all share the same document. A 404
// (or available:false) is an unpublished date, not an error the page should
// pretend to have PR data for.
function loadReport(date, options = {}) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(date))) {
    return Promise.resolve({ ok: false, error: "Invalid CI Monitor report date." });
  }
  if (!options.refresh && state.reportCache[date]) {
    return Promise.resolve({ ok: true, report: state.reportCache[date] });
  }
  if (!options.refresh && state.reportRequests[date]) {
    return state.reportRequests[date];
  }
  const request = (async () => {
    // The real export names files ai-report-<date>.json; the contract sample
    // uses <date>.json. Try the real name first and fall back on 404 so both
    // layouts work without guessing from index.json.
    let response = null;
    let lastStatus = 0;
    let networkError = null;
    for (const url of reportApiUrls(date)) {
      try {
        const candidate = await fetch(url, {
          cache: "no-store",
          headers: { Accept: "application/json" },
        });
        lastStatus = candidate.status;
        if (candidate.ok || candidate.status !== 404) {
          response = candidate;
          break;
        }
      } catch (error) {
        networkError = error;
        break;
      }
    }
    if (!response) {
      if (networkError) {
        return {
          ok: false,
          error: `Network error while loading the ${date} CI Monitor report: ${errorMessage(networkError)}.`,
        };
      }
      return {
        ok: false,
        unpublished: true,
        error: `No CI Monitor report is published for ${date} yet.`,
      };
    }
    if (!response.ok) {
      return {
        ok: false,
        unpublished: false,
        error: `The ${date} CI Monitor report could not be loaded (HTTP ${lastStatus}).`,
      };
    }
    let raw;
    try {
      raw = await response.json();
    } catch (error) {
      return { ok: false, error: `The ${date} CI Monitor report is not valid JSON.` };
    }
    if (raw && typeof raw === "object" && raw.available === false) {
      return {
        ok: false,
        unpublished: true,
        error: `No CI Monitor report is published for ${date} yet.`,
      };
    }
    if (
      !raw ||
      typeof raw !== "object" ||
      !Array.isArray(raw.problems) ||
      !Array.isArray(raw.prs) ||
      !raw.board ||
      typeof raw.board !== "object"
    ) {
      return {
        ok: false,
        error: `The ${date} CI Monitor report has an unexpected shape (missing problems/prs/board).`,
      };
    }
    const report = normalizeReport(raw, date);
    if (!report) {
      return {
        ok: false,
        unpublished: true,
        error: `No CI Monitor report is published for ${date} yet.`,
      };
    }
    state.reportCache[date] = report;
    return { ok: true, report };
  })();
  state.reportRequests[date] = request;
  const clear = () => {
    if (state.reportRequests[date] === request) delete state.reportRequests[date];
  };
  request.then(clear, clear);
  return request;
}

// Match the selected run's jobs against its Beijing/Asia/Shanghai-date report
// and (like AMD) the next day's report: a run that starts late in the local day
// has jobs that finish after local midnight and the bot files those in the next
// day's report.
function syncRunReports(run) {
  const key = jobReportKey(run);
  if (!run || !key) {
    state.jobReportKey = "";
    state.jobReportDate = "";
    state.jobReportCandidates = [];
    state.jobReports = [];
    state.jobReportPending = false;
    state.jobReportChecked = false;
    state.jobReportSeq += 1;
    return;
  }
  const date = runLocalDate(run);
  const candidates = [date, nextDate(date)].filter(
    (item) => item && state.reportDates.includes(item),
  );
  const cached = candidates
    .map((item) => state.reportCache[item])
    .filter(Boolean);
  const missing = candidates.filter((item) => !state.reportCache[item]);
  state.jobReportKey = key;
  state.jobReportDate = date;
  state.jobReportCandidates = candidates;
  state.jobReports = cached;
  state.jobReportPending = missing.length > 0;
  state.jobReportChecked = state.reportIndexLoaded;
  const seq = ++state.jobReportSeq;
  if (missing.length === 0) return;
  Promise.all(
    missing.map((item) =>
      loadReport(item).then(
        (result) => result,
        () => null,
      ),
    ),
  ).then(() => {
    if (seq !== state.jobReportSeq || state.jobReportKey !== key) return;
    state.jobReports = candidates
      .map((item) => state.reportCache[item])
      .filter(Boolean);
    state.jobReportPending = false;
    state.jobReportChecked = true;
    if (state.selectedRunId) renderTestResults();
  });
}

// The Daily Report / Cause & Fix cards follow the selected run's Beijing /
// Asia/Shanghai day (UTC+8), the same local day the overview row uses. Selecting
// a different run moves both pickers (and the loaded report) to that run's local
// day; a manual date-picker choice is kept until the run changes again. An
// unpublished run day still becomes the selected date so the cards show an
// honest pending/empty state instead of another day's report.
function followRunReport(force = false) {
  const run = selectedRun();
  if (!run) {
    if (force) {
      state.reportFollowRunKey = "";
      state.reportFollowDate = "";
    }
    return false;
  }
  const followed = followedReportForRun(run, state.reportDates);
  const key = `${run.run_id}|${followed.date}`;
  if (!force && key === state.reportFollowRunKey) return false;
  state.reportFollowRunKey = key;
  state.reportFollowDate = followed.date;
  if (!followed.date) return false;
  const changed = state.selectedReportDate !== followed.date;
  state.selectedReportDate = followed.date;
  syncReportPickers();
  if (!state.reportIndexLoaded) {
    renderAiReportSection();
    return true;
  }
  if (changed || state.reportDetailDate !== followed.date) {
    loadSelectedReport();
  } else {
    renderAiReportSection();
  }
  return true;
}

function applyReportIndexUnavailable(message) {
  state.reportIndex = {
    published: false,
    available: false,
    generated_at: "",
    dates: [],
    latest: "",
    issues: [],
    source_issue_repo: "",
  };
  state.reportDates = [];
  state.reportIndexLoaded = true;
  state.reportIndexError = message || "";
  const run = selectedRun();
  const runDate = run ? runLocalDate(run) : "";
  state.selectedReportDate = runDate;
  state.reportFollowDate = runDate;
  state.reportDetail = null;
  state.reportDetailDate = "";
  state.reportError = "";
  state.reportUnpublished = false;
  state.reportLoading = false;
  state.reportRequestSeq += 1;
  syncRunReports(selectedRun());
  renderReportPickers();
  renderAiReportSection();
  renderDailySection();
  if (state.runDetail) renderTestResults();
}

async function loadReportIndex(options = {}) {
  const refresh = Boolean(options.refresh);
  const seq = ++state.reportIndexSeq;
  if (refresh) {
    state.reportCache = {};
    state.reportRequests = {};
    state.reportDetail = null;
    state.reportDetailDate = "";
    state.reportLoading = false;
    state.reportError = "";
    state.reportUnpublished = false;
    state.jobReports = [];
    state.jobReportPending = false;
    state.jobReportChecked = false;
  }
  let response;
  try {
    response = await fetch(apiUrl("/api/nightly-ci/ai-report/index.json"), {
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
  } catch (error) {
    if (seq !== state.reportIndexSeq) return;
    applyReportIndexUnavailable(
      `Network error while loading CI Monitor reports: ${errorMessage(error)}.`,
    );
    return;
  }
  if (seq !== state.reportIndexSeq) return;
  if (!response.ok) {
    applyReportIndexUnavailable(
      response.status === 404
        ? "No CI Monitor reports have been published yet (index.json is not in the static snapshot)."
        : `CI Monitor reports could not be loaded (HTTP ${response.status}).`,
    );
    return;
  }
  let raw;
  try {
    raw = await response.json();
  } catch (error) {
    if (seq !== state.reportIndexSeq) return;
    applyReportIndexUnavailable("The CI Monitor report index is not valid JSON.");
    return;
  }
  if (seq !== state.reportIndexSeq) return;
  const index = normalizeReportIndex(raw);
  if (!index.published && index.dates.length === 0) {
    applyReportIndexUnavailable("No CI Monitor reports have been published yet.");
    return;
  }
  state.reportIndex = index;
  state.reportDates = index.available ? index.dates : [];
  state.reportIndexLoaded = true;
  state.reportIndexError = "";
  // Keep a manually picked published date, or the selected run's Beijing day
  // (published or not); only fall back to the latest report when no run/date
  // preference exists yet.
  const run = selectedRun();
  const runDate = run ? runLocalDate(run) : "";
  const requested = state.selectedReportDate || state.reportFollowDate || "";
  if (requested && (state.reportDates.includes(requested) || requested === runDate)) {
    state.selectedReportDate = requested;
  } else if (runDate) {
    state.selectedReportDate = runDate;
  } else {
    state.selectedReportDate = selectReportDate(
      state.reportDates,
      requested,
      index.latest,
    );
  }
  syncRunReports(selectedRun());
  renderReportPickers();
  renderAiReportSection();
  renderDailySection();
  if (state.runDetail) renderTestResults();
  if (state.selectedReportDate) {
    await loadSelectedReport({ refresh });
  } else {
    state.reportDetail = null;
    state.reportDetailDate = "";
    state.reportLoading = false;
    state.reportError = "";
    renderAiReportSection();
  }
}

async function loadSelectedReport(options = {}) {
  const date = state.selectedReportDate;
  const seq = ++state.reportRequestSeq;
  state.reportError = "";
  state.reportUnpublished = false;
  if (!date) {
    state.reportDetail = null;
    state.reportDetailDate = "";
    state.reportLoading = false;
    renderAiReportSection();
    return;
  }
  if (!state.reportDates.includes(date)) {
    // The selected run's Beijing day has no published report: keep that date
    // and show the honest pending/empty state rather than another day's report.
    state.reportDetail = null;
    state.reportDetailDate = date;
    state.reportLoading = false;
    state.reportError = "";
    state.reportUnpublished = true;
    renderAiReportSection();
    if (state.selectedRunId) {
      syncRunReports(selectedRun());
      if (state.runDetail) renderTestResults();
    }
    return;
  }
  if (!options.refresh && state.reportCache[date]) {
    state.reportDetail = state.reportCache[date];
    state.reportDetailDate = date;
    state.reportLoading = false;
    renderAiReportSection();
    if (state.selectedRunId) {
      syncRunReports(selectedRun());
      if (state.runDetail) renderTestResults();
    }
    return;
  }
  state.reportDetail = null;
  state.reportDetailDate = date;
  state.reportLoading = true;
  renderAiReportSection();
  let result;
  try {
    result = await loadReport(date, options);
  } catch (error) {
    result = { ok: false, error: errorMessage(error) };
  }
  if (seq !== state.reportRequestSeq || state.selectedReportDate !== date) return;
  state.reportLoading = false;
  if (result.ok) {
    state.reportDetail = result.report;
    state.reportError = "";
    state.reportUnpublished = false;
  } else {
    state.reportDetail = null;
    state.reportError =
      result.error || `No CI Monitor report is available for ${date} yet.`;
    state.reportUnpublished = Boolean(result.unpublished);
  }
  renderAiReportSection();
  if (state.selectedRunId) {
    syncRunReports(selectedRun());
    if (state.runDetail) renderTestResults();
  }
}

function selectReport(date) {
  const previous = state.selectedReportDate;
  const requested = typeof date === "string" ? date.trim() : "";
  const run = selectedRun();
  const runDate = run ? runLocalDate(run) : "";
  const allowed =
    /^\d{4}-\d{2}-\d{2}$/.test(requested) &&
    (state.reportDates.includes(requested) || requested === runDate);
  const next = allowed
    ? requested
    : selectReportDate(
        state.reportDates,
        requested,
        state.reportIndex ? state.reportIndex.latest : "",
      );
  if (!next) return;
  state.selectedReportDate = next;
  syncReportPickers();
  if (
    next === previous &&
    (state.reportDetail || state.reportUnpublished) &&
    state.reportDetailDate === next
  ) {
    renderAiReportSection();
    return;
  }
  loadSelectedReport();
}

function syncReportPickers() {
  const dates = state.reportDates;
  const published = Boolean(state.reportIndex && state.reportIndex.published);
  let optionsHtml = reportDateOptions(dates, state.selectedReportDate);
  if (!optionsHtml) {
    optionsHtml = `<option value="">${published ? "no reports" : "pending"}</option>`;
  }
  for (const id of ["reportDate", "prDate"]) {
    const select = el(id);
    if (!select) continue;
    select.innerHTML = optionsHtml;
    select.disabled = dates.length === 0;
    select.value = state.selectedReportDate || "";
  }
  const group = el("prGroup");
  if (group) {
    group.disabled = dates.length === 0;
    group.value = state.prWorkflow;
  }
  const kind = el("prKind");
  if (kind) {
    kind.disabled = dates.length === 0;
    kind.value = state.prKind;
  }
  const hardware = el("prImage");
  if (hardware) {
    hardware.disabled = dates.length === 0;
    hardware.value = state.prImage;
  }
}

function renderReportMeta() {
  const date = state.selectedReportDate;
  const index = state.reportIndex;
  const report = state.reportDetail;
  const issue =
    (report && report.issue) || (date ? indexIssueForDate(date) : null);
  const issueUrl = safeUrl(issue && issue.url);
  const issueNumber =
    issue && Number.isFinite(Number(issue.number)) && Number(issue.number) > 0
      ? Number(issue.number)
      : null;

  const issueLink = el("reportIssueLink");
  const issueLabel = el("reportIssueLabel");
  if (issueLink) {
    if (issueUrl) {
      issueLink.href = issueUrl;
      issueLink.target = "_blank";
      issueLink.rel = "noopener";
      issueLink.classList.remove("disabled");
      issueLink.removeAttribute("aria-disabled");
      issueLink.removeAttribute("tabindex");
      issueLink.removeAttribute("role");
      issueLink.title = `Open the CI Monitor report issue for ${date || "this date"} · Asia/Shanghai (UTC+8) on GitHub${issueNumber ? ` (issue #${issueNumber})` : ""}`;
    } else {
      issueLink.removeAttribute("href");
      issueLink.removeAttribute("target");
      issueLink.removeAttribute("rel");
      issueLink.classList.add("disabled");
      issueLink.setAttribute("aria-disabled", "true");
      issueLink.setAttribute("tabindex", "-1");
      issueLink.setAttribute("role", "link");
      issueLink.title = "No CI Monitor report issue is available for this date yet";
    }
  }
  if (issueLabel) {
    issueLabel.textContent = issueUrl
      ? issueNumber
        ? `issue #${issueNumber}`
        : "issue"
      : "issue (pending)";
  }
  const statusNode = el("reportStatus");
  if (statusNode) statusNode.innerHTML = report ? renderReportStatus(report) : "";
  const snapshotNode = el("reportSnapshot");
  if (snapshotNode) {
    if (report && report.generated_at) {
      snapshotNode.textContent = `generated ${formatTimestamp(report.generated_at)}`;
      snapshotNode.title = "When this CI Monitor report was generated";
    } else if (state.reportLoading) {
      snapshotNode.textContent = "loading\u2026";
      snapshotNode.removeAttribute("title");
    } else if (!date) {
      snapshotNode.textContent = "pending";
      snapshotNode.removeAttribute("title");
    } else {
      snapshotNode.textContent = "\u2014";
      snapshotNode.removeAttribute("title");
    }
  }
  const updatedNode = el("prUpdated");
  if (updatedNode) {
    const updated = issue && issue.updated_at ? issue.updated_at : "";
    if (updated) {
      updatedNode.textContent = `updated ${formatTimestamp(updated)}`;
      updatedNode.title = "When the bot last updated this day's CI Monitor report issue";
    } else {
      updatedNode.textContent = date && report ? "\u2014" : "pending";
      updatedNode.removeAttribute("title");
    }
  }
}

function renderReportBodySection() {
  const node = el("reportBody");
  if (!node) return;
  const date = state.selectedReportDate;
  const published = Boolean(state.reportIndex && state.reportIndex.published);
  if (!published) {
    node.innerHTML = state.reportIndexError
      ? renderReportEmpty({
          reason: "error",
          date: "",
          error: `CI Monitor report data is unavailable (${state.reportIndexError})`,
          retryable: false,
        })
      : renderReportEmpty({ reason: "pending", date: "", issue: null });
    return;
  }
  if (!state.reportDates.length) {
    node.innerHTML = renderReportEmpty({
      reason: "unavailable",
      date,
      issue: date ? indexIssueForDate(date) : null,
    });
    return;
  }
  if (state.reportLoading) {
    node.innerHTML = renderReportEmpty({ reason: "loading", date });
    return;
  }
  if (state.reportUnpublished) {
    node.innerHTML = renderReportEmpty({
      reason: "unavailable",
      date,
      issue: indexIssueForDate(date),
    });
    return;
  }
  if (state.reportError) {
    node.innerHTML = renderReportEmpty({
      reason: state.reportUnpublished ? "unavailable" : "error",
      date,
      issue: indexIssueForDate(date),
      error: state.reportError,
      retryable: !state.reportUnpublished,
    });
    return;
  }
  if (state.reportDetail) {
    node.innerHTML = renderReportBody(state.reportDetail, {
      showComments: state.commentsShown,
    });
    return;
  }
  node.innerHTML = renderReportEmpty({
    reason: "pending",
    date,
    issue: indexIssueForDate(date),
  });
}

function renderPrSection() {
  const body = el("prBody");
  const count = el("prCount");
  const filter = el("prFilterLabel");
  const shot = el("prShot");
  const commentsBtn = el("prBotComments");
  const date = state.selectedReportDate;
  const published = Boolean(state.reportIndex && state.reportIndex.published);
  if (count) count.textContent = "";
  if (filter) {
    filter.textContent = "";
    filter.classList.add("d-none");
  }
  if (shot) shot.disabled = true;
  if (commentsBtn) commentsBtn.classList.add("d-none");
  if (!body) return;
  if (!published) {
    body.innerHTML =
      '<div class="text-muted p-3">CI Monitor report data is not loaded yet (pending); no PR data is fabricated.</div>';
    return;
  }
  if (!state.reportDates.length) {
    body.innerHTML =
      '<div class="text-muted p-3">No CI Monitor reports have been published yet (pending); no PR data is fabricated.</div>';
    return;
  }
  if (state.reportLoading) {
    body.innerHTML =
      '<div class="text-center text-muted py-3"><span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span> Loading CI Monitor report\u2026</div>';
    return;
  }
  if (state.reportUnpublished) {
    body.innerHTML =
      '<div class="text-muted p-3">No CI Monitor report is available for this date yet.</div>';
    return;
  }
  if (state.reportError || !state.reportDetail) {
    body.innerHTML = state.reportError
      ? '<div class="text-muted p-3">No CI Monitor report is available for this date yet.</div>'
      : '<div class="text-center text-muted py-3"><span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span> Loading CI Monitor report\u2026</div>';
    return;
  }
  const report = state.reportDetail;
  const result = renderPrCardBody(report, {
    date,
    group: state.prKind,
    workflow: state.prWorkflow,
    hardware: state.prImage,
  });
  body.innerHTML = result.html;
  if (count) count.textContent = `(${result.count})`;
  if (filter) {
    filter.textContent = result.filterLabel;
    filter.classList.remove("d-none");
  }
  if (shot) shot.disabled = result.visibleRows === 0;
  if (commentsBtn) {
    const comments = report.issue_comments.length;
    commentsBtn.classList.toggle("d-none", comments === 0);
    if (comments > 0) {
      commentsBtn.innerHTML = `<i class="bi bi-${state.commentsShown ? "eye-slash" : "chat-left-text"}"></i> ${state.commentsShown ? "Hide" : "Show"} issue comments (${comments})`;
      commentsBtn.title = "Show or hide the comments on this report's bot issue";
      commentsBtn.setAttribute("aria-pressed", state.commentsShown ? "true" : "false");
    }
  }
}

function renderBoardSection() {
  const range = el("boardRange");
  const causes = el("boardCauses");
  const fixes = el("boardFixes");
  const causesCount = el("boardCausesCount");
  const fixesCount = el("boardFixesCount");
  const published = Boolean(state.reportIndex && state.reportIndex.published);
  if (causesCount) causesCount.textContent = "";
  if (fixesCount) fixesCount.textContent = "";
  const pendingText =
    '<div class="text-muted p-3 small">No CI Monitor report data is loaded yet (pending).</div>';
  if (!published || !state.reportDates.length) {
    if (range) range.textContent = "pending";
    if (causes) causes.innerHTML = pendingText;
    if (fixes) fixes.innerHTML = pendingText;
    return;
  }
  if (state.reportLoading && !state.reportDetail) {
    if (range) range.textContent = "loading\u2026";
    if (causes) {
      causes.innerHTML =
        '<div class="text-muted p-3 small">Loading CI Monitor report\u2026</div>';
    }
    if (fixes) {
      fixes.innerHTML =
        '<div class="text-muted p-3 small">Loading CI Monitor report\u2026</div>';
    }
    return;
  }
  if (state.reportError || !state.reportDetail) {
    if (range) range.textContent = state.selectedReportDate || "pending";
    const unavailable =
      '<div class="text-muted p-3 small">No CI Monitor report is available for this date yet.</div>';
    if (causes) causes.innerHTML = unavailable;
    if (fixes) fixes.innerHTML = unavailable;
    return;
  }
  const report = state.reportDetail;
  const board = renderBoard(report.board, {
    date: report.date || state.selectedReportDate,
  });
  if (range) range.textContent = board.range;
  if (causes) causes.innerHTML = board.causesHtml;
  if (fixes) fixes.innerHTML = board.fixesHtml;
  if (causesCount) causesCount.textContent = board.causesCount;
  if (fixesCount) fixesCount.textContent = board.fixesCount;
}

// The selected run's "Daily report" link follows the run's Beijing /
// Asia/Shanghai date (UTC+8). It opens the bot issue when one exists, targets
// the on-page report card when the report is published without an issue URL,
// and otherwise keeps the honest pending placeholder.
function updateRunReportLink() {
  const link = el("runReportLink");
  const label = el("runReportLabel");
  if (!link || !label) return;
  const run = selectedRun();
  const cached = cachedReportForRun(run);
  const target = runReportTarget(run, {
    dates: state.reportDates,
    issues: state.reportIndex ? state.reportIndex.issues : [],
    cachedReport: cached,
  });
  if (target.href) {
    link.href = target.href;
    link.classList.remove("disabled");
    link.removeAttribute("aria-disabled");
    link.removeAttribute("tabindex");
    link.removeAttribute("role");
    link.title = target.title;
    if (target.external) {
      link.target = "_blank";
      link.rel = "noopener";
      link.removeAttribute("data-report-date");
    } else {
      link.removeAttribute("target");
      link.removeAttribute("rel");
      link.setAttribute("data-report-date", target.date);
    }
    label.textContent = target.label;
  } else {
    link.removeAttribute("href");
    link.removeAttribute("target");
    link.removeAttribute("rel");
    link.removeAttribute("data-report-date");
    link.classList.add("disabled");
    link.setAttribute("aria-disabled", "true");
    link.setAttribute("tabindex", "-1");
    link.setAttribute("role", "link");
    link.title = run
      ? target.title
      : "Select a run to open its Beijing/Asia/Shanghai date's CI Monitor daily report";
    label.textContent = "Daily report (pending)";
  }
}

function renderReportPickers() {
  // Kept as a named entry point so the controller can refresh the pickers
  // without re-rendering a report body (used after an index refresh).
  syncReportPickers();
}

function renderAiReportSection() {
  renderReportPickers();
  renderReportMeta();
  renderReportBodySection();
  renderPrSection();
  renderBoardSection();
  updateRunReportLink();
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
  // A report-date icon/badge in the overview, or the selected run's report
  // link when it targets the on-page report card (no bot issue URL): select
  // that report and scroll to it. External issue links keep their default.
  const reportDateLink = target.closest("[data-report-date]");
  if (reportDateLink) {
    const date = reportDateLink.getAttribute("data-report-date") || "";
    const href = reportDateLink.getAttribute("href") || "";
    if (date && href.startsWith("#")) {
      event.preventDefault();
      selectReport(date);
      const card = el("reportCard");
      if (card && typeof card.scrollIntoView === "function") {
        card.scrollIntoView({ behavior: "smooth", block: "start" });
      }
      return;
    }
  }
  if (target.closest("[data-retry-report]")) {
    loadSelectedReport({ refresh: true });
    return;
  }
  if (target.closest("#prBotComments")) {
    state.commentsShown = !state.commentsShown;
    renderReportBodySection();
    renderPrSection();
    return;
  }
  if (target.closest("#refresh-button")) {
    loadStatus(state.days);
    loadReportIndex({ refresh: true });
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
  for (const id of ["reportDate", "prDate"]) {
    const select = el(id);
    if (select) {
      select.addEventListener("change", (event) => {
        selectReport(event.target.value);
      });
    }
  }
  const runSearch = el("run-search");
  if (runSearch) {
    runSearch.addEventListener("input", (event) => {
      const value = event.target.value || "";
      if (state.runSearch === value) return;
      state.runSearch = value;
      applyRunFilters();
    });
    runSearch.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && event.target.value) {
        event.preventDefault();
        event.target.value = "";
        state.runSearch = "";
        applyRunFilters();
      }
    });
  }
  const runStatus = el("run-status-filter");
  if (runStatus) {
    runStatus.addEventListener("change", (event) => {
      state.runStatus = event.target.value || "all";
      applyRunFilters();
    });
  }
  const runFiltersClear = el("run-filters-clear");
  if (runFiltersClear) {
    runFiltersClear.addEventListener("click", () => {
      state.runSearch = "";
      state.runStatus = "all";
      applyRunFilters();
    });
  }
  const prGroup = el("prGroup");
  if (prGroup) {
    prGroup.addEventListener("change", (event) => {
      state.prWorkflow = event.target.value || "all";
      renderPrSection();
    });
  }
  const prKind = el("prKind");
  if (prKind) {
    prKind.addEventListener("change", (event) => {
      state.prKind = event.target.value || "all";
      renderPrSection();
    });
  }
  const prImage = el("prImage");
  if (prImage) {
    prImage.addEventListener("change", (event) => {
      state.prImage = event.target.value || "all";
      renderPrSection();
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
  lockBeijingTime();
  loadReportIndex();
  loadStatus(state.days);
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
}
