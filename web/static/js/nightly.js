/* Nightly CI page controller (Task 14).
 *
 * Reads window.APP_CONFIG (injected by base.html), fetches the published
 * static snapshot from `/api/nightly-ci/status-days-<days>.json`, renders the
 * modules through the pure helpers in nightly-render.js, and loads
 * `/api/nightly-ci/runs/<run_id>.json` on demand.
 *
 * State handled here:
 *   - 7d/14d window switch (all modules re-render from the selected file);
 *   - line selector, hardware filter, and only-failed toggle (filters apply to
 *     the job table and the matrix; the matrix is scoped to the selected line);
 *   - auto-selection of the latest valid scheduled run for the selected line;
 *   - loading, error (including a missing run detail file), empty, degraded /
 *     warning, and static-snapshot states;
 *   - local Chart.js pass-rate trend for test lines only (image build
 *     excluded).
 *
 * No external scripts or network calls: only same-origin static assets and
 * JSON under the configured base path. Snapshot and run JSON are fetched with
 * cache: "no-store" so window switches and Retry read the latest published files.
 */

import {
  applyFilters,
  escapeHtml,
  formatConclusion,
  formatDateTime,
  lineRuns,
  pickLatestValidRun,
  renderBanner,
  renderDailyOverview,
  renderExplanationLines,
  renderLineChips,
  renderMatrix,
  renderOverviewKpis,
  renderRunJobs,
  renderRunSummary,
  renderWarningStrip,
  safeUrl,
  trendColor,
  trendSeries,
} from "./nightly-render.js";

const config = (typeof window !== "undefined" && window.APP_CONFIG) || {};
const WINDOW_OPTIONS = normalizeWindowOptions(config.window_options);
const DEFAULT_WINDOW = pickDefaultWindow(config.default_window_days, WINDOW_OPTIONS);
const DISPLAY_TIMEZONE = "Asia/Shanghai";

const state = {
  days: DEFAULT_WINDOW,
  status: null,
  selectedLine: "",
  selectedRunId: "",
  hardware: "",
  onlyFailed: false,
  runDetail: null,
  runError: "",
  statusRequest: 0,
  runRequest: 0,
};

let trendChart = null;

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

function setBanner(kind, title, message, extraHtml) {
  const node = el("page-state");
  if (!node) return;
  node.hidden = false;
  node.className = "page-state";
  node.innerHTML = renderBanner(kind, title, message, extraHtml || "");
}

function hideBanner() {
  const node = el("page-state");
  if (!node) return;
  node.hidden = true;
  node.innerHTML = "";
  node.className = "page-state";
}

function syncWindowButtons(days) {
  const buttons = document.querySelectorAll("#window-switch [data-window-days]");
  for (const button of buttons) {
    const active = Number(button.getAttribute("data-window-days")) === days;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", active ? "true" : "false");
  }
}

function updateWindowRange(doc) {
  const node = el("window-range");
  if (!node) return;
  const daily = doc && doc.health && Array.isArray(doc.health.daily) ? doc.health.daily : [];
  if (daily.length === 0) {
    node.hidden = true;
    node.textContent = "";
    return;
  }
  const timezone = doc.timezone || DISPLAY_TIMEZONE;
  const first = daily[0] && daily[0].date ? daily[0].date : "";
  const last = daily[daily.length - 1] && daily[daily.length - 1].date ? daily[daily.length - 1].date : "";
  const generated = formatDateTime(doc.generated_at || "", timezone);
  node.hidden = false;
  node.textContent = `Window: ${daily.length} day${daily.length === 1 ? "" : "s"} · ${first} to ${last} (${timezone}) · Snapshot generated ${generated} (${timezone})`;
}

function lineOptionLabel(lineId, workflows, summary) {
  const workflow = workflows[lineId] || {};
  const info = summary[lineId] || {};
  const label = workflow.label || info.label || lineId;
  const kind = workflow.kind || info.kind || "";
  return label + (kind === "image_build" ? " · Image build" : "");
}

function currentLineLabel() {
  const doc = state.status;
  if (!doc) return "";
  const workflows = doc.workflows && typeof doc.workflows === "object" ? doc.workflows : {};
  const summary = doc.health && doc.health.summary && typeof doc.health.summary === "object" ? doc.health.summary : {};
  const workflow = workflows[state.selectedLine] || {};
  const info = summary[state.selectedLine] || {};
  return workflow.label || info.label || state.selectedLine;
}

function currentRun() {
  if (!state.status || !state.selectedLine || !state.selectedRunId) return null;
  const runs = lineRuns(state.status, state.selectedLine);
  return runs.find((run) => String(run.run_id) === String(state.selectedRunId)) || null;
}

function hasAnyRuns(status) {
  const summary = status && status.health && status.health.summary ? status.health.summary : {};
  if (Object.values(summary).some((entry) => entry && Number(entry.total_runs) > 0)) return true;
  const daily = status && status.health && Array.isArray(status.health.daily) ? status.health.daily : [];
  return daily.some((entry) => {
    const blocks = entry && entry.workflows ? Object.values(entry.workflows) : [];
    return blocks.some((block) => block && Number(block.run_count) > 0);
  });
}

/* --- presentation helpers ---------------------------------------------------- */

function setActionLink(node, url, label) {
  if (!node) return;
  if (url) {
    node.href = url;
    node.hidden = false;
    node.setAttribute("aria-label", label);
    node.title = label;
  } else {
    node.hidden = true;
    node.removeAttribute("href");
    node.removeAttribute("aria-label");
    node.removeAttribute("title");
  }
}

/** Point the page/overview Actions at the selected workflow and the Test
 * Results Actions at the selected run (falling back to the workflow). */
function updateActionLinks() {
  const doc = state.status;
  const headerActions = el("header-actions");
  const overviewActions = el("overview-actions");
  const runActions = el("run-actions");
  if (!doc) {
    setActionLink(headerActions, "", "");
    setActionLink(overviewActions, "", "");
    setActionLink(runActions, "", "");
    return;
  }
  const workflows = doc.workflows && typeof doc.workflows === "object" ? doc.workflows : {};
  const summary = doc.health && doc.health.summary && typeof doc.health.summary === "object" ? doc.health.summary : {};
  const workflow = workflows[state.selectedLine] || {};
  const info = summary[state.selectedLine] || {};
  const lineLabel = currentLineLabel() || state.selectedLine;
  const workflowUrl = safeUrl(workflow.html_url || info.url);
  const workflowLabel = `Open ${lineLabel || "the selected workflow"} on GitHub (opens in a new tab)`;
  setActionLink(headerActions, workflowUrl, workflowLabel);
  setActionLink(overviewActions, workflowUrl, workflowLabel);
  const run = currentRun();
  const runUrl = safeUrl(run && run.html_url);
  if (runUrl && run) {
    setActionLink(runActions, runUrl, `Open run ${run.run_id} on GitHub (opens in a new tab)`);
  } else {
    setActionLink(runActions, workflowUrl, workflowLabel);
  }
}

function renderLineHealthSection() {
  if (!state.status) return;
  const doc = state.status;
  const workflows = doc.workflows && typeof doc.workflows === "object" ? doc.workflows : {};
  const summary = doc.health && doc.health.summary && typeof doc.health.summary === "object" ? doc.health.summary : {};
  const matrix = doc.job_status_matrix && typeof doc.job_status_matrix === "object"
    ? doc.job_status_matrix
    : { window_days: 0, columns: [], rows: [] };
  setHtml(
    "line-cards",
    renderLineChips(summary, { workflows, matrix, selectedLine: state.selectedLine }),
  );
}

function renderKpiSection() {
  if (!state.status) return;
  setHtml("overview-kpis", renderOverviewKpis(state.status, state.selectedLine));
}

function renderDailySection() {
  if (!state.status) return;
  setHtml("daily-table", renderDailyOverview(state.status, { selectedLine: state.selectedLine }));
}

/** Keep the selected chip and daily rows visually in sync without
 * re-rendering the tables (so scroll positions survive a selection). */
function syncLineSelection() {
  for (const chip of document.querySelectorAll("#line-cards [data-line-chip]")) {
    const active = chip.getAttribute("data-line-id") === state.selectedLine;
    chip.classList.toggle("is-selected", active);
    chip.setAttribute("aria-pressed", active ? "true" : "false");
  }
  for (const row of document.querySelectorAll("#daily-table [data-daily-line]")) {
    row.classList.toggle("is-selected", row.getAttribute("data-daily-line") === state.selectedLine);
  }
  updateActionLinks();
}

/* --- trend chart ------------------------------------------------------------ */

function readChartColors() {
  try {
    const styles = getComputedStyle(document.documentElement);
    const read = (name, fallback) => (styles.getPropertyValue(name) || "").trim() || fallback;
    return {
      text: read("--text", "#212529"),
      muted: read("--text-muted", "#6c757d"),
      grid: read("--border", "#dee2e6"),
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

function setTrendPlaceholder(message, tone) {
  const placeholder = el("trend-placeholder");
  if (placeholder) {
    placeholder.hidden = false;
    placeholder.className = `chart-placeholder state state--${tone || "empty"}`;
    placeholder.textContent = message;
  }
  const canvas = el("trend-chart");
  if (canvas) canvas.setAttribute("aria-label", message);
}

function renderTrend(doc) {
  destroyTrendChart();
  const placeholder = el("trend-placeholder");
  const canvas = el("trend-chart");
  if (typeof window.Chart !== "function") {
    setTrendPlaceholder("Trend chart unavailable — the local Chart.js bundle did not load.", "error");
    return;
  }
  const trend = trendSeries(doc);
  const hasData = trend.series.some((item) => item.data.some((value) => value !== null));
  if (!canvas || !hasData) {
    setTrendPlaceholder("No pass-rate data for test lines in this window yet.", "empty");
    return;
  }
  const colors = readChartColors();
  const datasets = trend.series.map((item, index) => ({
    label: item.label,
    data: item.data,
    borderColor: trendColor(index),
    backgroundColor: trendColor(index),
    pointBackgroundColor: trendColor(index),
    borderWidth: 2,
    pointRadius: 3,
    pointHoverRadius: 5,
    spanGaps: false,
    tension: 0.25,
    runCounts: item.counts,
  }));
  try {
    trendChart = new window.Chart(canvas.getContext("2d"), {
      type: "line",
      data: { labels: trend.labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        scales: {
          y: {
            min: 0,
            max: 100,
            ticks: {
              stepSize: 25,
              color: colors.muted,
              callback: (value) => `${value}%`,
            },
            grid: { color: colors.grid },
            border: { color: colors.grid },
          },
          x: {
            ticks: { color: colors.muted, maxRotation: 0, autoSkip: true, autoSkipPadding: 14 },
            grid: { display: false },
          },
        },
        plugins: {
          legend: {
            position: "bottom",
            labels: { color: colors.text, usePointStyle: true, boxWidth: 8, padding: 14 },
          },
          tooltip: {
            callbacks: {
              label(context) {
                const value = context.parsed ? context.parsed.y : null;
                const counts = context.dataset.runCounts
                  ? context.dataset.runCounts[context.dataIndex]
                  : null;
                if (value === null || value === undefined) {
                  return `${context.dataset.label}: no completed valid runs`;
                }
                const percent = Number(value).toFixed(1);
                const total = counts ? counts.passed + counts.failed : 0;
                if (!counts || total === 0) return `${context.dataset.label}: ${percent}%`;
                return `${context.dataset.label}: ${percent}% (${counts.passed}/${total} runs passed)`;
              },
            },
          },
        },
      },
    });
  } catch (error) {
    destroyTrendChart();
    setTrendPlaceholder("Trend chart could not be rendered in this browser.", "error");
    return;
  }
  if (placeholder) placeholder.hidden = true;
  canvas.setAttribute(
    "aria-label",
    `Pass rate trend for test lines: ${trend.series.map((item) => item.label).join(", ")}. Days without completed valid runs are gaps, not zero.`,
  );
}

/* --- page sections ---------------------------------------------------------- */

function renderWarningsSection(doc) {
  const warnings = Array.isArray(doc.warnings) ? doc.warnings : [];
  const degraded = Boolean(doc.degraded || warnings.length > 0);
  const generated = formatDateTime(doc.generated_at || "");
  const warningNode = el("warnings");
  if (warningNode) {
    const html = degraded
      ? renderWarningStrip(warnings, {
          degraded: true,
          generatedAt: generated,
          timezone: DISPLAY_TIMEZONE,
        })
      : "";
    warningNode.innerHTML = html;
    warningNode.hidden = !html;
  }
  if (degraded) {
    // Single compact warning strip above carries the degraded messaging.
    hideBanner();
  } else if (!hasAnyRuns(doc)) {
    setBanner(
      "info",
      "No runs in this window",
      `The ${doc.days ?? state.days}-day snapshot was generated at ${generated} ${DISPLAY_TIMEZONE}, but it contains no scheduled runs. This page is a static snapshot; run the collector to publish data.`,
    );
  } else {
    hideBanner();
  }
}

function renderMatrixSection() {
  const container = el("matrix-table");
  if (!container || !state.status) return;
  const doc = state.status;
  const matrix = doc.job_status_matrix && typeof doc.job_status_matrix === "object"
    ? doc.job_status_matrix
    : { window_days: 0, columns: [], rows: [] };
  const allRows = Array.isArray(matrix.rows) ? matrix.rows.filter(Boolean) : [];
  const scopedRows = state.selectedLine
    ? allRows.filter((row) => row.line_id === state.selectedLine)
    : allRows;
  const rows = applyFilters(scopedRows, {
    hardware: state.hardware,
    onlyFailed: state.onlyFailed,
  });
  const workflows = doc.workflows && typeof doc.workflows === "object" ? doc.workflows : {};
  const lineLabels = {};
  for (const [lineId, workflow] of Object.entries(workflows)) {
    lineLabels[lineId] = (workflow && workflow.label) || lineId;
  }
  let emptyMessage = "No job rows for the selected line in this window yet.";
  if (scopedRows.length > 0 && rows.length === 0) {
    emptyMessage = "No job rows match the current hardware / only-failed filters.";
  }
  container.innerHTML = renderMatrix(
    { ...matrix, rows },
    { lineLabels, emptyMessage },
  );
}

function renderRunSection() {
  if (!state.status) return;
  const detail = state.runDetail;
  const run = currentRun();
  const lineLabel = currentLineLabel();
  const summaryNode = el("run-summary");
  const jobsNode = el("run-jobs");
  if (summaryNode) {
    if (state.runError) {
      summaryNode.innerHTML = run
        ? renderRunSummary(null, run, { lineLabel })
        : `<p class="state state--empty">Run ${escapeHtml(state.selectedRunId || "")} is unavailable.</p>`;
    } else if (detail) {
      summaryNode.innerHTML = renderRunSummary(detail, run, { lineLabel });
    } else if (run) {
      summaryNode.innerHTML = renderRunSummary(null, run, { lineLabel });
    } else {
      summaryNode.innerHTML = `<p class="state state--empty">Select a run to view its jobs.</p>`;
    }
  }
  if (jobsNode) {
    if (state.runError) {
      jobsNode.innerHTML = `<p class="state state--error">${escapeHtml(state.runError)} <button type="button" class="button" data-retry-run>Retry run detail</button></p>`;
    } else if (detail) {
      jobsNode.innerHTML = renderRunJobs(detail, {
        hardware: state.hardware,
        onlyFailed: state.onlyFailed,
      });
    } else if (run) {
      jobsNode.innerHTML = `<p class="state state--empty">Run detail has not been loaded yet.</p>`;
    } else {
      jobsNode.innerHTML = `<p class="state state--empty">No run selected.</p>`;
    }
  }
  updateActionLinks();
}

function setRunEmpty(message) {
  state.runDetail = null;
  state.runError = "";
  const summaryNode = el("run-summary");
  if (summaryNode) summaryNode.innerHTML = `<p class="state state--empty">${escapeHtml(message)}</p>`;
  const jobsNode = el("run-jobs");
  if (jobsNode) jobsNode.innerHTML = `<p class="state state--empty">${escapeHtml(message)}</p>`;
}

function runOptionLabel(run) {
  const bits = [
    formatDateTime(run.created_at),
    `run ${run.run_id}`,
    run.status === "completed" ? formatConclusion(run.conclusion) : "running",
  ];
  if (run.valid === false) bits.push("no valid jobs");
  return bits.join(" · ");
}

function populateRunSelect() {
  const doc = state.status;
  if (!doc) return;
  const runSelect = el("run-select");
  const runs = lineRuns(doc, state.selectedLine);
  if (runs.length === 0) {
    if (runSelect) {
      runSelect.disabled = true;
      runSelect.innerHTML = '<option value="">No runs in window</option>';
    }
    state.selectedRunId = "";
    setRunEmpty(`No scheduled runs for this line in the ${doc.days ?? state.days}-day window.`);
    updateActionLinks();
    return;
  }
  if (runSelect) {
    runSelect.disabled = false;
    runSelect.innerHTML = runs
      .map((run) => `<option value="${escapeHtml(String(run.run_id ?? ""))}">${escapeHtml(runOptionLabel(run))}</option>`)
      .join("");
  }
  const latestValid = pickLatestValidRun(runs);
  let target = "";
  if (state.selectedRunId && runs.some((run) => String(run.run_id) === String(state.selectedRunId))) {
    target = state.selectedRunId;
  } else if (latestValid) {
    target = String(latestValid.run_id);
  }
  state.selectedRunId = target;
  if (runSelect) runSelect.value = target;
  updateActionLinks();
  if (target) {
    loadRun(target);
    return;
  }
  setRunEmpty(
    "No valid scheduled run for this line in the current window. Pick a run from the list to inspect its jobs.",
  );
}

function selectLine(lineId, preferredRunId) {
  if (!state.status || !lineId) return;
  const desiredRun = preferredRunId === null || preferredRunId === undefined ? "" : String(preferredRunId);
  if (state.selectedLine === lineId && !desiredRun) {
    syncLineSelection();
    renderMatrixSection();
    return;
  }
  state.selectedLine = lineId;
  state.selectedRunId = desiredRun;
  state.runDetail = null;
  state.runError = "";
  const lineSelect = el("line-select");
  if (lineSelect && lineSelect.value !== lineId) lineSelect.value = lineId;
  syncLineSelection();
  renderKpiSection();
  renderMatrixSection();
  populateRunSelect();
}

function selectRun(runId) {
  const value = runId === null || runId === undefined ? "" : String(runId);
  state.selectedRunId = value;
  const runSelect = el("run-select");
  if (runSelect && runSelect.value !== value) runSelect.value = value;
  updateActionLinks();
  if (!value) {
    setRunEmpty("Select a run to view its jobs.");
    return;
  }
  loadRun(value);
}

async function loadRun(runId) {
  state.runRequest += 1;
  const requestId = state.runRequest;
  state.runDetail = null;
  state.runError = "";
  setHtml("run-summary", `<p class="state state--loading">Loading run ${escapeHtml(runId)} details…</p>`);
  setHtml("run-jobs", `<p class="state state--loading">Loading job results…</p>`);
  updateActionLinks();
  const url = apiUrl(`/api/nightly-ci/runs/${encodeURIComponent(runId)}.json`);
  let response;
  try {
    response = await fetch(url, { cache: "no-store", headers: { Accept: "application/json" } });
  } catch (error) {
    if (requestId !== state.runRequest) return;
    showRunError(
      `Network error while loading run ${runId} detail: ${error && error.message ? error.message : "request failed"}`,
    );
    return;
  }
  if (requestId !== state.runRequest) return;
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
    if (requestId !== state.runRequest) return;
    showRunError(`Run detail for run ${runId} is not valid JSON.`);
    return;
  }
  if (requestId !== state.runRequest) return;
  if (!detail || typeof detail !== "object" || !Array.isArray(detail.jobs)) {
    showRunError(`Run detail for run ${runId} has an unexpected shape (missing jobs list).`);
    return;
  }
  state.runDetail = detail;
  state.runError = "";
  renderRunSection();
}

function showRunError(message) {
  state.runDetail = null;
  state.runError = message;
  renderRunSection();
}

/* --- top-level status loading ----------------------------------------------- */

function setRunControlsDisabled(disabled) {
  for (const id of ["hardware-filter", "only-failed"]) {
    const node = el(id);
    if (node) node.disabled = disabled;
  }
}

function setStatusLoading(days) {
  state.selectedRunId = "";
  state.runDetail = null;
  state.runError = "";
  syncWindowButtons(days);
  setBanner(
    "loading",
    `Loading ${days}-day snapshot`,
    "Fetching the published static snapshot and rendering its modules…",
  );
  const warningNode = el("warnings");
  if (warningNode) {
    warningNode.hidden = true;
    warningNode.innerHTML = "";
  }
  setHtml("line-cards", `<p class="state state--loading">Loading line health…</p>`);
  setHtml("overview-kpis", `<p class="state state--loading">Loading KPIs…</p>`);
  setHtml("daily-table", `<p class="state state--loading">Loading daily overview…</p>`);
  setHtml("matrix-table", `<p class="state state--loading">Loading status matrix…</p>`);
  setTrendPlaceholder("Loading trend data…", "loading");
  setHtml("run-summary", `<p class="state state--loading">Loading run…</p>`);
  setHtml("run-jobs", `<p class="state state--loading">Loading job results…</p>`);
  updateActionLinks();
  setRunControlsDisabled(true);
  const lineSelect = el("line-select");
  if (lineSelect) {
    lineSelect.disabled = true;
    lineSelect.innerHTML = '<option value="">Loading lines…</option>';
  }
  const runSelect = el("run-select");
  if (runSelect) {
    runSelect.disabled = true;
    runSelect.innerHTML = '<option value="">Loading runs…</option>';
  }
  const range = el("window-range");
  if (range) {
    range.hidden = true;
    range.textContent = "";
  }
  const explanation = el("explanation-lines");
  if (explanation) {
    explanation.hidden = true;
    explanation.innerHTML = "";
  }
}

function showStatusError(days, message) {
  state.status = null;
  state.runDetail = null;
  state.runError = message;
  state.selectedRunId = "";
  syncWindowButtons(days);
  setBanner(
    "error",
    `${days}-day snapshot unavailable`,
    message,
    `<span class="banner__actions"><button type="button" class="button" data-retry-status>Retry</button></span>`,
  );
  const warningNode = el("warnings");
  if (warningNode) {
    warningNode.hidden = true;
    warningNode.innerHTML = "";
  }
  setHtml("line-cards", `<p class="state state--error">Line health is unavailable because the snapshot could not be loaded.</p>`);
  setHtml("overview-kpis", `<p class="state state--error">KPIs are unavailable because the snapshot could not be loaded.</p>`);
  setHtml("daily-table", `<p class="state state--error">Daily overview is unavailable because the snapshot could not be loaded.</p>`);
  setHtml("matrix-table", `<p class="state state--error">Status matrix is unavailable because the snapshot could not be loaded.</p>`);
  setHtml("run-summary", `<p class="state state--error">Run details are unavailable.</p>`);
  setHtml("run-jobs", `<p class="state state--error">Job results are unavailable.</p>`);
  updateActionLinks();
  setRunControlsDisabled(true);
  const lineSelect = el("line-select");
  if (lineSelect) {
    lineSelect.disabled = true;
    lineSelect.innerHTML = '<option value="">Unavailable</option>';
  }
  const runSelect = el("run-select");
  if (runSelect) {
    runSelect.disabled = true;
    runSelect.innerHTML = '<option value="">Unavailable</option>';
  }
  const range = el("window-range");
  if (range) {
    range.hidden = true;
    range.textContent = "";
  }
  const explanation = el("explanation-lines");
  if (explanation) {
    explanation.hidden = true;
    explanation.innerHTML = "";
  }
  destroyTrendChart();
  setTrendPlaceholder(
    "Trend chart is unavailable because the snapshot could not be loaded.",
    "error",
  );
}

function renderStatus(doc) {
  const workflows = doc.workflows && typeof doc.workflows === "object" ? doc.workflows : {};
  const summary = doc.health && doc.health.summary && typeof doc.health.summary === "object"
    ? doc.health.summary
    : {};

  if (window.AppShell && typeof window.AppShell.setUpdatedAt === "function") {
    window.AppShell.setUpdatedAt(doc.generated_at || "");
  }
  const explanation = el("explanation-lines");
  if (explanation) {
    const html = renderExplanationLines(workflows);
    explanation.innerHTML = html;
    explanation.hidden = !html;
  }
  updateWindowRange(doc);
  renderWarningsSection(doc);
  setRunControlsDisabled(false);
  const onlyFailed = el("only-failed");
  if (onlyFailed) onlyFailed.checked = state.onlyFailed;

  const lineIds = Object.keys(workflows).length > 0 ? Object.keys(workflows) : Object.keys(summary);
  const lineSelect = el("line-select");
  if (lineIds.length === 0) {
    state.selectedLine = "";
    state.selectedRunId = "";
    if (lineSelect) {
      lineSelect.disabled = true;
      lineSelect.innerHTML = '<option value="">No lines configured</option>';
    }
    const runSelect = el("run-select");
    if (runSelect) {
      runSelect.disabled = true;
      runSelect.innerHTML = '<option value="">No runs</option>';
    }
    if (explanation) {
      explanation.hidden = true;
      explanation.innerHTML = "";
    }
    renderLineHealthSection();
    renderKpiSection();
    renderDailySection();
    setRunEmpty("No configured workflow lines are present in this snapshot.");
    renderMatrixSection();
    renderTrend(doc);
    updateActionLinks();
    return;
  }

  const selected = lineIds.includes(state.selectedLine) ? state.selectedLine : lineIds[0];
  state.selectedLine = selected;
  if (lineSelect) {
    lineSelect.disabled = false;
    lineSelect.innerHTML = lineIds
      .map((lineId) => `<option value="${escapeHtml(lineId)}">${escapeHtml(lineOptionLabel(lineId, workflows, summary))}</option>`)
      .join("");
    lineSelect.value = selected;
  }
  renderLineHealthSection();
  renderKpiSection();
  renderDailySection();
  renderTrend(doc);
  renderMatrixSection();
  populateRunSelect();
  syncLineSelection();
}

async function loadStatus(days) {
  state.days = days;
  state.status = null;
  state.selectedRunId = "";
  state.runDetail = null;
  state.runError = "";
  state.statusRequest += 1;
  state.runRequest += 1;
  const requestId = state.statusRequest;
  setStatusLoading(days);
  const url = apiUrl(`/api/nightly-ci/status-days-${days}.json`);
  let response;
  try {
    response = await fetch(url, { cache: "no-store", headers: { Accept: "application/json" } });
  } catch (error) {
    if (requestId !== state.statusRequest) return;
    showStatusError(
      days,
      `Network error while loading the ${days}-day snapshot: ${error && error.message ? error.message : "request failed"}. Check that the site is served and the snapshot exists, then retry.`,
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
  state.status = doc;
  try {
    renderStatus(doc);
  } catch (error) {
    showStatusError(
      days,
      `The ${days}-day snapshot could not be rendered: ${error && error.message ? error.message : "unexpected error"}.`,
    );
  }
}

/* --- events and boot -------------------------------------------------------- */

function handleDocumentClick(event) {
  const target = event.target;
  if (!(target instanceof Element)) return;
  const retryStatus = target.closest("[data-retry-status]");
  if (retryStatus) {
    loadStatus(state.days);
    return;
  }
  const retryRun = target.closest("[data-retry-run]");
  if (retryRun) {
    if (state.selectedRunId) loadRun(state.selectedRunId);
    return;
  }
  const chip = target.closest("[data-line-chip]");
  if (chip) {
    const lineId = chip.getAttribute("data-line-id") || "";
    if (lineId) selectLine(lineId);
    return;
  }
  const runButton = target.closest("[data-select-run]");
  if (runButton) {
    const lineId = runButton.getAttribute("data-select-line") || state.selectedLine;
    const runId = runButton.getAttribute("data-select-run") || "";
    if (lineId) selectLine(lineId, runId);
    else selectRun(runId);
    const section = el("test-results");
    if (section && typeof section.scrollIntoView === "function") {
      section.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    return;
  }
  const lineButton = target.closest("[data-select-line]");
  if (lineButton) {
    const lineId = lineButton.getAttribute("data-select-line") || "";
    if (lineId) selectLine(lineId);
  }
}

function bindEvents() {
  const windowSwitch = el("window-switch");
  if (windowSwitch) {
    windowSwitch.addEventListener("click", (event) => {
      const target = event.target;
      if (!(target instanceof Element)) return;
      const button = target.closest("[data-window-days]");
      if (!button || button.disabled) return;
      const days = Number(button.getAttribute("data-window-days"));
      if (!Number.isFinite(days) || days === state.days) return;
      loadStatus(days);
    });
  }
  const lineSelect = el("line-select");
  if (lineSelect) {
    lineSelect.addEventListener("change", (event) => {
      selectLine(event.target.value);
    });
  }
  const runSelect = el("run-select");
  if (runSelect) {
    runSelect.addEventListener("change", (event) => {
      selectRun(event.target.value);
    });
  }
  const hardware = el("hardware-filter");
  if (hardware) {
    hardware.addEventListener("change", (event) => {
      state.hardware = event.target.value || "";
      renderMatrixSection();
      renderRunSection();
    });
  }
  const onlyFailed = el("only-failed");
  if (onlyFailed) {
    onlyFailed.addEventListener("change", (event) => {
      state.onlyFailed = Boolean(event.target.checked);
      renderMatrixSection();
      renderRunSection();
    });
  }
  document.addEventListener("click", handleDocumentClick);
}

function init() {
  syncWindowButtons(state.days);
  bindEvents();
  loadStatus(state.days);
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
}
