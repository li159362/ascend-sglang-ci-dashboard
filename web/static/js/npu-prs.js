/* NPU PRs page controller — mirrors AMD's PR Tracker (option A, 2026-12-25).
 *
 * AMD structure 1:1 with NPU data only:
 *   header H1 + breadcrumb + repo row (SGLang active; other repo/Internal
 *   buttons are disabled P-04 placeholders) + quick links;
 *   By Section (All NPU PRs + AMD's 12 section names as Pending P-05 slots +
 *   Unassigned; merged counts over the merged-list window 7d/14d);
 *   Merged per Day (criteria People/Tag/Title/Related with Tag active; chart
 *   range 7d/30d/90d/1y/2y/YTD, default 30d; upstream grey + NPU red);
 *   PRs by Author (AMD columns Total/Author/Co-auth/Review/Merged; roles are
 *   collected from PR commits/reviews/merged_by for merged PRs and an
 *   unavailable role renders —, never 0; default rank Total; expandable rows
 *   grouped by role; GitHub search links);
 *   NPU PRs card: Merged (range 7d/14d default 14d, 50/page, AMD table) and
 *   Open (snapshot, 50/page, AMD columns incl. Updated from the Search item's
 *   updated_at, and an AI Review disabled Review placeholder).
 *
 * Loading/error states are per module like AMD: the page skeleton renders
 * immediately; each source (merged-trend.json, open.json, upstream.json) settles
 * independently. A merged-trend failure leaves the open tab usable and shows
 * "Data unavailable: …" in the chart/author/list; an open failure shows its
 * alert; an upstream failure leaves the NPU-only chart with a note. Missing
 * data is never shown as 0: loading is "…" and unavailable is "—".
 *
 * No external scripts or network calls: only same-origin assets and JSON under
 * the configured base path. Snapshot reads use cache: "no-store" so Refresh
 * re-reads the latest published files. All upstream strings are escaped.
 */

import {
  AUTHOR_COLUMNS,
  AUTHOR_ROLE_HEADINGS,
  AUTHOR_ROLE_LABELS,
  AUTHOR_SUPPORTED_RANKS,
  DEFAULT_MERGED_WINDOW,
  DEFAULT_TREND_WINDOW,
  MERGED_WINDOW_KEYS,
  NPU_COLOR,
  OTHER_UPSTREAM_COLOR,
  PAGE_SIZE,
  TREND_WINDOW_KEYS,
  authorSearchUrl,
  authorSummary,
  buildAuthorRows,
  buildTrendSeries,
  bucketTitle,
  dateRange,
  escapeHtml,
  formatClock,
  formatCount,
  formatDate,
  formatDateTime,
  formatFixed,
  githubPullUrl,
  inSection,
  labelBadges,
  mergedInWindow,
  pageNumbers,
  paginate,
  rangeLabel,
  resolveWindow,
  safeUrl,
  sectionBadges,
  sectionLabel,
  sectionTiles,
  wantsWeekly,
  windowTitle,
} from "./npu-prs-render.js";

const DASH = "\u2014";
const DEFAULT_REPO = "sgl-project/sglang";
const shell = window.AppShell || {};
const appUrl = typeof shell.appUrl === "function" ? shell.appUrl : (path) => path || "/";

const state = {
  trend: null,
  open: null,
  upstream: null,
  mergedStatus: "loading", // "loading" | "ok" | "error"
  openStatus: "loading",
  upstreamStatus: "loading",
  mergedError: "",
  openError: "",
  upstreamError: "",
  trendWindowKey: DEFAULT_TREND_WINDOW,
  mergedWindowKey: DEFAULT_MERGED_WINDOW,
  section: "all", // "all" | "none" | configured section id
  authorRank: "total", // "total" | "authored"
  expandedAuthors: new Set(),
  mergedPage: 1,
  openPage: 1,
  requestId: 0,
  chart: null,
  chartWeekly: null,
  resizeTimer: null,
};

/* --- small DOM helpers ----------------------------------------------------- */

function el(id) {
  return document.getElementById(id);
}

function setText(node, text) {
  if (node) {
    node.textContent = text;
  }
}

function show(node, display = "") {
  if (node) {
    node.style.display = display;
  }
}

function hide(node) {
  if (node) {
    node.style.display = "none";
  }
}

function loadingHtml(text, tone) {
  return `<div class="d-flex align-items-center mb-2"><div class="spinner-border spinner-border-sm text-${tone} me-2" role="status"></div><span>${escapeHtml(
    text
  )}</span></div><div class="progress" style="height: 6px;"><div class="progress-bar progress-bar-striped progress-bar-animated bg-${tone}" role="progressbar" style="width: 100%"></div></div>`;
}

/* --- snapshot loading ------------------------------------------------------ */

async function fetchJson(file) {
  const url = appUrl(`/api/npu-prs/${file}`);
  let response;
  try {
    response = await fetch(url, { cache: "no-store" });
  } catch (error) {
    throw new Error(`${file}: network error (${error && error.message ? error.message : "fetch failed"})`);
  }
  if (!response.ok) {
    if (response.status === 404) {
      throw new Error(`${file} is not published yet (HTTP 404)`);
    }
    throw new Error(`${file} failed with HTTP ${response.status}`);
  }
  let payload;
  try {
    payload = await response.json();
  } catch (error) {
    throw new Error(`${file} is not valid JSON`);
  }
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new Error(`${file} is not a JSON object`);
  }
  return payload;
}

async function loadAll() {
  const requestId = ++state.requestId;
  state.mergedStatus = "loading";
  state.openStatus = "loading";
  state.upstreamStatus = "loading";
  state.mergedError = "";
  state.openError = "";
  state.upstreamError = "";
  state.trend = null;
  state.open = null;
  state.upstream = null;
  state.expandedAuthors = new Set();
  state.mergedPage = 1;
  state.openPage = 1;
  state.section = normalizeSection(state.section);
  const refresh = el("npu-prs-refresh");
  if (refresh) {
    refresh.disabled = true;
  }
  renderAll();

  const settle = (file) =>
    fetchJson(file).then(
      (data) => ({ ok: true, data }),
      (error) => ({ ok: false, error })
    );
  const [merged, open, upstream] = await Promise.all([
    settle("merged-trend.json"),
    settle("open.json"),
    settle("upstream.json"),
  ]);
  if (requestId !== state.requestId) {
    return;
  }
  if (merged.ok) {
    state.trend = merged.data;
    state.mergedStatus = "ok";
  } else {
    state.mergedError = (merged.error && merged.error.message) || "merged-trend.json could not be loaded";
    state.mergedStatus = "error";
  }
  if (open.ok) {
    state.open = open.data;
    state.openStatus = "ok";
  } else {
    state.openError = (open.error && open.error.message) || "open.json could not be loaded";
    state.openStatus = "error";
  }
  if (upstream.ok) {
    state.upstream = upstream.data;
    state.upstreamStatus = "ok";
  } else {
    state.upstreamError = (upstream.error && upstream.error.message) || "upstream.json could not be loaded";
    state.upstreamStatus = "error";
  }
  state.section = normalizeSection(state.section);
  if (refresh) {
    refresh.disabled = false;
  }
  renderAll();
}

/* --- derived state --------------------------------------------------------- */

function repoName() {
  const trend = state.trend || {};
  const repos = trend.config && Array.isArray(trend.config.repos) ? trend.config.repos : [];
  if (repos.length && typeof repos[0] === "string" && repos[0]) {
    return repos[0];
  }
  if (trend.source && typeof trend.source.repo === "string" && trend.source.repo) {
    return trend.source.repo;
  }
  return DEFAULT_REPO;
}

function normalizeSection(section) {
  const wanted = typeof section === "string" && section ? section : "all";
  if (wanted === "all") {
    return "all";
  }
  if (wanted === "none" || wanted === "uncategorized") {
    return "none";
  }
  const sections = state.trend && Array.isArray(state.trend.sections) ? state.trend.sections : [];
  return sections.some((entry) => entry && entry.id === wanted) ? wanted : "all";
}

function sectionFromHash() {
  const match = /^#section=([\w-]+)$/.exec(window.location.hash || "");
  return match ? match[1] : "all";
}

function currentTrendWindow() {
  if (state.mergedStatus !== "ok" || !state.trend) {
    return null;
  }
  const key = TREND_WINDOW_KEYS.includes(state.trendWindowKey) ? state.trendWindowKey : DEFAULT_TREND_WINDOW;
  return resolveWindow(state.trend, key) || resolveWindow(state.trend, DEFAULT_TREND_WINDOW);
}

function currentMergedWindow() {
  if (state.mergedStatus !== "ok" || !state.trend) {
    return null;
  }
  const key = MERGED_WINDOW_KEYS.includes(state.mergedWindowKey) ? state.mergedWindowKey : DEFAULT_MERGED_WINDOW;
  return resolveWindow(state.trend, key) || resolveWindow(state.trend, DEFAULT_MERGED_WINDOW);
}

function openAvailable() {
  return state.openStatus === "ok" && !!state.open && state.open.available !== false;
}

function destroyChart() {
  if (state.chart) {
    try {
      state.chart.destroy();
    } catch (error) {
      /* a disposed canvas must not stop the page */
    }
    state.chart = null;
  }
}

/* --- render orchestration -------------------------------------------------- */

function renderAll() {
  renderLinks();
  renderTrendButtons();
  renderMergedRangeButtons();
  renderWarnings();
  renderTiles();
  renderTrend();
  renderAuthors();
  renderMergedList();
  renderOpenList();
  renderUpdatedTime();
}

function renderLinks() {
  const repo = repoName();
  const upstreamLink = el("link-upstream");
  if (upstreamLink) {
    upstreamLink.href = `https://github.com/${repo}`;
    upstreamLink.hidden = false;
  }
  const searchLink = el("link-npu-search");
  if (searchLink) {
    searchLink.href = `https://github.com/${repo}/pulls?q=${encodeURIComponent("is:pr label:npu")}`;
    searchLink.hidden = false;
  }
}

function renderTrendButtons() {
  document.querySelectorAll("#trend-ranges [data-window]").forEach((button) => {
    const active = button.getAttribute("data-window") === state.trendWindowKey;
    button.className = active ? "btn btn-danger btn-sm" : "btn btn-outline-danger btn-sm";
    button.setAttribute("aria-pressed", active ? "true" : "false");
  });
}

function renderMergedRangeButtons() {
  document.querySelectorAll("#merged-ranges [data-window]").forEach((button) => {
    const active = button.getAttribute("data-window") === state.mergedWindowKey;
    button.className = active ? "btn btn-danger btn-sm" : "btn btn-outline-danger btn-sm";
    button.setAttribute("aria-pressed", active ? "true" : "false");
  });
}

function renderUpdatedTime() {
  const generated = state.mergedStatus === "ok" && state.trend && typeof state.trend.generated_at === "string" ? state.trend.generated_at : "";
  if (shell.setUpdatedAt) {
    shell.setUpdatedAt(generated);
  }
  const label = el("prs-updated-time");
  if (!label) {
    return;
  }
  if (generated) {
    label.innerHTML = `<i class="bi bi-cloud-check"></i> ${escapeHtml(formatClock(generated))}`;
    label.title = `Snapshot generated at ${formatDateTime(generated)} (Asia/Shanghai)`;
  } else {
    label.innerHTML = `<i class="bi bi-cloud-check"></i> ${DASH}`;
    label.title = "Snapshot timestamp unavailable";
  }
}

function renderWarnings() {
  const container = el("npu-prs-warnings");
  if (!container) {
    return;
  }
  const entries = [];
  for (const [status, doc] of [
    [state.mergedStatus, state.trend],
    [state.openStatus, state.open],
    [state.upstreamStatus, state.upstream],
  ]) {
    if (status === "ok" && doc && Array.isArray(doc.warnings)) {
      entries.push(...doc.warnings);
    }
  }
  const usable = entries.filter((entry) => entry && typeof entry === "object");
  if (!usable.length) {
    container.innerHTML = "";
    return;
  }
  const items = usable
    .map((entry) => {
      const code = entry.code ? `<code>${escapeHtml(entry.code)}</code> ` : "";
      const source = entry.source ? ` <span class="text-muted">(${escapeHtml(entry.source)})</span>` : "";
      return `<li>${code}${escapeHtml(entry.message || "")}${source}</li>`;
    })
    .join("");
  container.innerHTML = `<div class="alert alert-warning d-flex align-items-start gap-2" role="status">
    <i class="bi bi-exclamation-triangle mt-1"></i>
    <div>
      <strong>Data warnings.</strong> Some data could not be collected; available data is still shown and missing days are gaps, never zeros.
      <ul class="pr-warning-list small mt-1">${items}</ul>
    </div>
  </div>`;
}

/* --- By Section ------------------------------------------------------------ */

function renderTiles() {
  const container = el("section-tiles");
  if (!container) {
    return;
  }
  const mergedWindow = currentMergedWindow();
  if (mergedWindow) {
    state.mergedWindowKey = mergedWindow.key;
  }
  const tiles = sectionTiles(
    state.mergedStatus === "ok" ? state.trend : null,
    mergedWindow,
    openAvailable() ? state.open : null,
    state.section,
    { mergedKnown: state.mergedStatus === "ok", openKnown: openAvailable() }
  );
  const mergedText = (tile) => {
    if (state.mergedStatus === "loading") {
      return "&hellip;";
    }
    if (state.mergedStatus === "error") {
      return DASH;
    }
    return tile.merged === null ? "&hellip;" : formatCount(tile.merged);
  };
  const openText = (tile) => {
    if (state.openStatus === "loading") {
      return "&hellip;";
    }
    if (state.openStatus === "error" || (state.openStatus === "ok" && state.open && state.open.available === false)) {
      return DASH;
    }
    return tile.open === null ? "&hellip;" : formatCount(tile.open);
  };
  container.innerHTML = tiles
    .map((tile) => {
      const active = tile.active ? " active" : "";
      const counts = tile.pending
        ? '<span class="badge bg-secondary bg-opacity-75">Pending</span>'
        : `<strong>${mergedText(tile)}</strong> merged &middot; <strong>${openText(tile)}</strong> open`;
      const inner = `<div class="section-name">${escapeHtml(tile.name)}</div><div class="section-counts">${counts}</div><div class="section-members">${escapeHtml(
        tile.note
      )}</div>`;
      if (tile.link) {
        return `<a class="section-tile${active}" href="#section=${tile.id}" title="${escapeHtml(tile.tooltip)}">${inner}</a>`;
      }
      return `<span class="section-tile pending" aria-disabled="true" title="${escapeHtml(tile.tooltip)}">${inner}</span>`;
    })
    .join("");
  const days = mergedWindow ? mergedWindow.days : state.mergedWindowKey === "7d" ? 7 : 14;
  setText(el("section-window"), `Merged in the last ${days} days \u00b7 open now`);
}

/* --- merged per day chart -------------------------------------------------- */

function chartTooltipFooter(series, buckets, weekly, index) {
  const bucket = buckets[index];
  if (!bucket) {
    return "";
  }
  const notes = [];
  if (series.hasUpstream) {
    if (series.upstream[index] === null) {
      notes.push("Upstream not collected");
    } else {
      notes.push(`Upstream total: ${series.upstream[index]}`);
    }
    if (series.npu[index] === null) {
      notes.push("NPU not collected");
    }
  } else if (series.npu[index] === null) {
    notes.push("Not collected");
  }
  if (weekly) {
    if (bucket.npuDays < bucket.n) {
      notes.push(`${bucket.npuDays}/${bucket.n} days have NPU data`);
    }
    if (series.hasUpstream && bucket.upDays < bucket.n) {
      notes.push(`${bucket.upDays}/${bucket.n} days have upstream data`);
    }
  }
  return notes.join(" \u00b7 ");
}

function renderTrend() {
  const box = el("trend-chart-box");
  const status = el("trend-status");
  const title = el("trend-title");
  const summary = el("trend-summary");
  if (!box || !status || !title || !summary) {
    return;
  }
  if (state.mergedStatus === "loading") {
    destroyChart();
    hide(box);
    show(status);
    status.innerHTML = loadingHtml("Loading merged PRs per day...", "danger");
    summary.innerHTML = "";
    title.textContent = "Merged per Day";
    return;
  }
  if (state.mergedStatus === "error") {
    destroyChart();
    hide(box);
    show(status);
    status.innerHTML = `<i class="bi bi-exclamation-triangle"></i> Data unavailable: ${escapeHtml(state.mergedError)}`;
    summary.innerHTML = "";
    return;
  }
  const trendWin = currentTrendWindow();
  if (!trendWin) {
    return;
  }
  state.trendWindowKey = trendWin.key;
  box.style.display = "block";
  // NOTE: `trendWin` (not `window`) is the resolved date window; browser
  // globals are read via globalThis so nothing is shadowed.
  const chartWidth = box.clientWidth || globalThis.innerWidth || 800;
  const weekly = wantsWeekly(trendWin, chartWidth);
  state.chartWeekly = weekly;
  const upstreamDoc = state.upstreamStatus === "ok" ? state.upstream : null;
  const series = buildTrendSeries({
    trend: state.trend,
    upstream: upstreamDoc,
    window: trendWin,
    weekly,
  });
  title.textContent = weekly ? "Merged per Week" : "Merged per Day";

  const totals = series.totals;
  const perDay = (value, days) => (days > 0 ? formatFixed(value / days, 1) : DASH);
  const parts = [];
  if (trendWin.limited) {
    parts.push(
      `Coverage-limited: <strong>${escapeHtml(trendWin.label)}</strong> requests ${trendWin.requestedDays} days; showing <strong>${trendWin.days}</strong> covered days from ${escapeHtml(trendWin.from)}`
    );
  } else {
    parts.push(escapeHtml(windowTitle(trendWin)));
  }
  if (series.hasUpstream) {
    parts.push(
      `<strong>${formatCount(totals.upstream)}</strong> merged into upstream main (${perDay(totals.upstream, totals.upDays)}/day)`
    );
  }
  const npuLabel =
    state.section === "all"
      ? "NPU"
      : `NPU \u00b7 ${escapeHtml(sectionLabel(state.trend, state.section))}`;
  let npuPart = `<strong>${formatCount(totals.npu)}</strong> ${npuLabel} (${perDay(totals.npu, totals.npuDays)}/day`;
  if (series.hasUpstream && totals.bothDays > 0 && totals.ratioPct !== null) {
    npuPart += `, ${formatFixed(totals.ratioPct, 1)}% of upstream`;
  }
  npuPart += `; Tag ${formatCount(totals.npu)})`;
  parts.push(npuPart);
  if (!series.hasUpstream) {
    if (state.upstreamStatus === "loading") {
      parts.push('<span class="text-muted">upstream background loading\u2026</span>');
    } else if (state.upstreamStatus === "error") {
      parts.push('<span class="text-muted">upstream background unavailable; showing NPU only</span>');
    } else {
      const upstreamGaps =
        state.upstream && state.upstream.coverage && Array.isArray(state.upstream.coverage.gap_dates)
          ? state.upstream.coverage.gap_dates.length
          : 0;
      parts.push(
        upstreamGaps
          ? '<span class="text-muted">upstream background has no covered days in this window; showing NPU only</span>'
          : '<span class="text-muted">upstream background unavailable; showing NPU only</span>'
      );
    }
  } else if (totals.bothDays < Math.max(totals.npuDays, totals.upDays)) {
    parts.push(
      `<span class="text-muted">share over ${totals.bothDays} day${totals.bothDays === 1 ? "" : "s"} with both series</span>`
    );
  }
  if (trendWin.gapDays.length) {
    parts.push(
      `<span class="text-muted">${trendWin.gapDays.length} uncovered day${trendWin.gapDays.length === 1 ? "" : "s"} (coverage gap)</span>`
    );
  }
  summary.innerHTML = parts.join(" &middot; ");

  const ChartCtor = globalThis.Chart;
  if (typeof ChartCtor !== "function") {
    destroyChart();
    hide(box);
    show(status);
    status.innerHTML = '<span class="text-muted">Chart.js is not available in this snapshot; the summary above is still complete.</span>';
    return;
  }
  if (!series.labels.length) {
    destroyChart();
    hide(box);
    show(status);
    status.innerHTML = '<span class="text-muted">No covered days in this window.</span>';
    return;
  }
  hide(status);

  const buckets = series.buckets;
  const dense = series.dense;
  const datasets = [
    {
      label: "NPU",
      data: series.npu,
      backgroundColor: NPU_COLOR,
      stack: "merged",
      borderRadius: dense ? 0 : 2,
    },
  ];
  if (series.hasUpstream) {
    datasets.push({
      label: "Other upstream",
      data: series.other,
      backgroundColor: OTHER_UPSTREAM_COLOR,
      stack: "merged",
      borderRadius: dense ? 0 : 4,
    });
  }
  const barFill = dense ? 1.0 : 0.9;
  destroyChart();
  try {
    state.chart = new ChartCtor(el("trend-chart"), {
      type: "bar",
      data: { labels: series.labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        datasets: { bar: { categoryPercentage: barFill, barPercentage: barFill } },
        scales: {
          x: {
            stacked: true,
            grid: { display: false },
            ticks: { autoSkip: true, maxRotation: 0 },
          },
          y: {
            stacked: true,
            beginAtZero: true,
            ticks: { precision: 0 },
            title: { display: true, text: "PRs merged" },
          },
        },
        plugins: {
          legend: { position: "bottom", labels: { boxWidth: 12 } },
          tooltip: {
            callbacks: {
              title: (items) => {
                const bucket = buckets[items[0].dataIndex];
                return bucket ? bucketTitle(bucket, trendWin) : "";
              },
              label: (item) => {
                const index = item.dataIndex;
                const npu = series.npu[index];
                const upstream = series.upstream[index];
                if (item.datasetIndex === 1) {
                  return ` Other upstream: ${series.other[index] === null ? DASH : series.other[index]}`;
                }
                let label = ` NPU: ${npu === null ? DASH : npu}`;
                if (npu !== null && upstream !== null && upstream > 0) {
                  label += ` (${Math.round((100 * npu) / upstream)}%)`;
                }
                return label;
              },
              footer: (items) => chartTooltipFooter(series, buckets, weekly, items[0].dataIndex),
            },
          },
        },
      },
    });
  } catch (error) {
    state.chart = null;
    hide(box);
    show(status);
    status.innerHTML = '<span class="text-muted">The trend chart could not be rendered; the summary above is still complete.</span>';
  }
}

/* --- PRs by Author (AMD columns; NPU data) -------------------------------- */

function authorDetailRow(row, rank, availability) {
  const repo = repoName();
  const roles = ["authored", "coauthored", "reviewed", "merger"];
  const ranked = roles.includes(rank) ? rank : "authored";
  const ordered = [ranked, ...roles.filter((role) => role !== ranked)];
  const groups = ordered
    .filter((role) => (row.prs[role] || []).length)
    .map((role) => {
      const prs = row.prs[role] || [];
      const lines = prs
        .map((pr) => {
          const url = safeUrl(pr.url) || githubPullUrl(repo, pr.number);
          return `<li class="text-truncate" title="${escapeHtml(pr.title)}"><a href="${escapeHtml(url)}" target="_blank" rel="noopener">#${pr.number}</a> ${escapeHtml(pr.title)} <span class="text-muted">${escapeHtml(formatDate(pr.merged_at))}</span></li>`;
        })
        .join("");
      return `<div class="author-detail-group"><div class="fw-semibold">${escapeHtml(AUTHOR_ROLE_HEADINGS[role] || role)} (${prs.length})</div><ul class="list-unstyled mb-1">${lines}</ul></div>`;
    })
    .join("");
  const unavailable = ["coauthored", "reviewed", "merger"]
    .filter((role) => availability && availability[role] === "unavailable")
    .map((role) => AUTHOR_ROLE_LABELS[role] || role);
  const unavailableNote = unavailable.length
    ? `<div class="text-muted">Not available for NPU PRs in this snapshot: ${escapeHtml(unavailable.join(", "))} (role data was not collected; shown as ${DASH}, never 0).</div>`
    : "";
  return `<tr class="author-detail"><td></td><td colspan="6"><div class="author-detail-body">${
    groups || `<div class="text-muted">No PRs listed for this person's roles.</div>`
  }${unavailableNote}</div></td></tr>`;
}

function renderAuthors() {
  const status = el("author-status");
  const table = el("author-table");
  const tbody = el("author-rows");
  const summary = el("author-summary");
  const winLabel = el("author-window");
  if (!status || !table || !tbody || !summary || !winLabel) {
    return;
  }
  if (state.mergedStatus === "loading") {
    hide(table);
    show(status);
    status.innerHTML = loadingHtml("Loading PRs by author...", "danger");
    return;
  }
  if (state.mergedStatus === "error") {
    hide(table);
    show(status);
    status.innerHTML = `<i class="bi bi-exclamation-triangle"></i> Data unavailable: ${escapeHtml(state.mergedError)}`;
    return;
  }
  const trendWin = currentTrendWindow();
  if (!trendWin) {
    return;
  }
  state.trendWindowKey = trendWin.key;
  const trend = state.trend;
  const mergedPrs = mergedInWindow(trend.npu_prs, trendWin.from, trendWin.to).filter((pr) =>
    inSection(pr, state.section)
  );
  const built = buildAuthorRows({ mergedPrs, rank: state.authorRank });
  state.authorRank = built.rank;
  const rows = built.rows;
  const rank = state.authorRank;
  const availability = built.availability || {};

  hide(status);
  table.style.display = "flex";
  winLabel.textContent = `${rangeLabel(trendWin)} \u00b7 ${sectionLabel(trend, state.section)}`;
  winLabel.title = `${trendWin.from} \u2192 ${trendWin.to} Asia/Shanghai`;
  document.querySelectorAll("#author-table th.rank-col").forEach((th) => {
    const key = th.dataset.rank;
    const available = availability[key] !== "unavailable";
    if (!th.dataset.baseTitle) th.dataset.baseTitle = th.title || "";
    th.classList.toggle("rank-unavailable", !available);
    const active = key === rank && available;
    th.classList.toggle("active", active);
    th.setAttribute("aria-sort", active ? "descending" : "none");
    th.title = available
      ? th.dataset.baseTitle
      : `${th.dataset.baseTitle} (Unavailable in this snapshot: role data was not collected for these PRs.)`;
  });

  const notes = [];
  if (trendWin.limited) {
    notes.push(`coverage starts ${trendWin.covered_from || trendWin.from}`);
  }
  if (trendWin.gapDays.length) {
    notes.push(`${trendWin.gapDays.length} uncovered day${trendWin.gapDays.length === 1 ? "" : "s"}`);
  }
  if (built.unknown && built.unknown.any) {
    notes.push(`roles unavailable for ${built.unknown.any} PR${built.unknown.any === 1 ? "" : "s"}`);
  }
  for (const [key, label] of [["coauthored", "Co-auth"], ["reviewed", "Review"], ["merger", "Merged"]]) {
    if (availability[key] === "unavailable") notes.push(`${label} unavailable`);
  }
  summary.innerHTML =
    authorSummary(rows, state.authorRank, mergedPrs.length) +
    (notes.length ? ` <span class="text-muted">(${escapeHtml(notes.join("; "))})</span>` : "");

  const top = Math.max(1, ...rows.map((row) => row[rank] || 0));
  const cell = (row, key) => {
    if (!AUTHOR_SUPPORTED_RANKS.includes(key)) {
      return `<td class="rank-col"><span class="text-muted">${DASH}</span></td>`;
    }
    if (availability[key] === "unavailable") {
      const label = AUTHOR_ROLE_LABELS[key] || key;
      return `<td class="rank-col"><span class="text-muted" title="${escapeHtml(`${label} unavailable: role data was not collected for these PRs`)}">${DASH}</span></td>`;
    }
    const value = row[key];
    if (!value) {
      return '<td class="rank-col"><span class="text-muted">0</span></td>';
    }
    if (key !== rank) {
      return `<td class="rank-col">${formatCount(value)}</td>`;
    }
    const pct = ((100 * value) / top).toFixed(1);
    return `<td class="rank-col fw-semibold" style="background: linear-gradient(to left, rgba(220, 53, 69, 0.22) ${pct}%, transparent ${pct}%);">${formatCount(value)}</td>`;
  };

  const repo = repoName();
  if (!rows.length) {
    const emptyLabel = escapeHtml(sectionLabel(trend, state.section));
    tbody.innerHTML = `<tr><td colspan="7" class="text-muted">No ${emptyLabel} PRs in this range.</td></tr>`;
    return;
  }
  tbody.innerHTML = rows
    .map((row, index) => {
      const key = row.login.toLowerCase();
      const expanded = state.expandedAuthors.has(key);
      const others = (row.logins || []).filter((login) => login.toLowerCase() !== key);
      const title = others.length ? `${row.login} (includes ${others.join(", ")})` : row.login;
      const url = authorSearchUrl(repo, row.login, rank);
      const detail = expanded ? authorDetailRow(row, rank, availability) : "";
      return `<tr class="author-row${expanded ? " expanded" : ""}" data-login="${escapeHtml(key)}" tabindex="0" aria-expanded="${expanded ? "true" : "false"}" title="Show ${escapeHtml(row.login)}'s PRs">
        <td class="text-muted text-nowrap"><i class="bi bi-chevron-${expanded ? "down" : "right"}"></i>${index + 1}</td>
        <td class="text-truncate" style="max-width: 8rem;"><a href="${escapeHtml(url)}" target="_blank" rel="noopener" title="${escapeHtml(title)}">${escapeHtml(row.login)}</a></td>
        ${AUTHOR_COLUMNS.map((column) => cell(row, column)).join("")}
      </tr>${detail}`;
    })
    .join("");
}

/* --- pagination + PR lists -------------------------------------------------- */

function paginationHtml(page, kind) {
  if (page.pages <= 1) {
    return "";
  }
  const tone = kind === "open" ? "warning" : "danger";
  const parts = [
    `<button type="button" class="btn btn-outline-${tone} btn-sm" data-page="${page.page - 1}" ${page.hasPrev ? "" : "disabled"} aria-label="Previous page"><i class="bi bi-chevron-left"></i></button>`,
  ];
  for (const item of pageNumbers(page.page, page.pages)) {
    if (item === "ellipsis") {
      parts.push('<span class="btn btn-outline-secondary btn-sm disabled">...</span>');
    } else if (item === page.page) {
      parts.push(`<button type="button" class="btn btn-${tone} btn-sm" aria-current="page">${item}</button>`);
    } else {
      parts.push(`<button type="button" class="btn btn-outline-${tone} btn-sm" data-page="${item}" aria-label="Page ${item}">${item}</button>`);
    }
  }
  parts.push(
    `<button type="button" class="btn btn-outline-${tone} btn-sm" data-page="${page.page + 1}" ${page.hasNext ? "" : "disabled"} aria-label="Next page"><i class="bi bi-chevron-right"></i></button>`
  );
  return parts.join("");
}

function renderMergedList() {
  const loading = el("prs-loading");
  const empty = el("prs-empty");
  const table = el("prs-table");
  const pagination = el("prs-pagination");
  const info = el("prs-filter-info");
  const tbody = el("prs-rows");
  const badge = el("merged-count");
  if (!loading || !empty || !table || !pagination || !info || !tbody || !badge) {
    return;
  }
  if (state.mergedStatus === "loading") {
    show(loading);
    hide(empty);
    hide(table);
    pagination.innerHTML = "";
    badge.innerHTML = "&hellip;";
    info.innerHTML = '<small><i class="bi bi-funnel"></i> Showing PRs with <strong>label:npu</strong></small>';
    return;
  }
  if (state.mergedStatus === "error") {
    hide(loading);
    hide(table);
    pagination.innerHTML = "";
    badge.textContent = DASH;
    show(empty);
    empty.innerHTML = `<div class="alert alert-danger mb-0"><i class="bi bi-exclamation-triangle"></i> Data unavailable: ${escapeHtml(state.mergedError)}</div>`;
    info.innerHTML = '<small><i class="bi bi-funnel"></i> Showing PRs with <strong>label:npu</strong></small>';
    return;
  }
  hide(loading);
  const win = currentMergedWindow();
  if (!win) {
    return;
  }
  state.mergedWindowKey = win.key;
  const trend = state.trend;
  const base = mergedInWindow(trend.npu_prs, win.from, win.to).filter((pr) =>
    inSection(pr, state.section)
  );
  const page = paginate(base, state.mergedPage, PAGE_SIZE);
  state.mergedPage = page.page;
  const label = escapeHtml(sectionLabel(trend, state.section));
  badge.textContent = formatCount(base.length);

  if (!base.length) {
    hide(table);
    pagination.innerHTML = "";
    show(empty);
    empty.innerHTML = `<div class="alert alert-info mb-0"><i class="bi bi-info-circle"></i> No merged ${label} PRs in the last ${win.days} days.</div>`;
    info.innerHTML = `<small><i class="bi bi-funnel"></i> <strong>0</strong> merged ${label} PRs in the last ${win.days} days</small>`;
    return;
  }
  hide(empty);
  show(table, "block");
  pagination.innerHTML = paginationHtml(page, "merged");
  const showing = page.total > PAGE_SIZE ? `${page.showingFrom}-${page.showingTo} of ${page.total}` : `${page.total}`;
  const first = base[0];
  const last = base[base.length - 1];
  const dateRange = ` | <i class="bi bi-calendar-range"></i> ${escapeHtml(formatDate(last.merged_at))} - ${escapeHtml(formatDate(first.merged_at))}`;
  const coverage = win.coverageLimited ? ` \u00b7 coverage ${win.coveredDays}/${win.days} days` : "";
  info.innerHTML = `<small><i class="bi bi-funnel"></i> <strong>${showing}</strong> merged ${label} PRs in the last ${win.days} days${coverage}${dateRange}</small>`;

  const repo = repoName();
  tbody.innerHTML = page.items
    .map((pr) => {
      const url = safeUrl(pr.url) || githubPullUrl(repo, pr.number);
      return `<tr>
        <td><a href="${escapeHtml(url)}" target="_blank" rel="noopener">#${pr.number}</a></td>
        <td><a href="${escapeHtml(url)}" target="_blank" rel="noopener" class="text-decoration-none text-dark">${escapeHtml(pr.title)}</a></td>
        <td class="section-cell">${sectionBadges(pr, trend)}</td>
        <td><small>${escapeHtml(pr.author)}</small></td>
        <td><small>${escapeHtml(formatDate(pr.merged_at))}</small></td>
        <td><div class="label-scroll">${labelBadges(pr.labels)}</div></td>
      </tr>`;
    })
    .join("");
}

function renderOpenList() {
  const loading = el("open-prs-loading");
  const empty = el("open-prs-empty");
  const table = el("open-prs-table");
  const pagination = el("open-prs-pagination");
  const info = el("open-prs-filter-info");
  const tbody = el("open-prs-rows");
  const badge = el("open-count");
  if (!loading || !empty || !table || !pagination || !info || !tbody || !badge) {
    return;
  }
  if (state.openStatus === "loading") {
    show(loading);
    hide(empty);
    hide(table);
    pagination.innerHTML = "";
    badge.innerHTML = "&hellip;";
    info.innerHTML = '<small><i class="bi bi-funnel"></i> Showing open PRs with <strong>label:npu</strong></small>';
    return;
  }
  let errorMessage = "";
  if (state.openStatus === "error") {
    errorMessage = state.openError;
  } else if (state.open && state.open.available === false) {
    errorMessage =
      (state.open.warnings && state.open.warnings[0] && state.open.warnings[0].message) ||
      "The collector could not complete the open PR snapshot.";
  }
  if (errorMessage) {
    hide(loading);
    hide(table);
    pagination.innerHTML = "";
    badge.textContent = DASH;
    show(empty);
    empty.innerHTML = `<div class="alert alert-danger mb-0"><i class="bi bi-exclamation-triangle"></i> <strong>Open PR snapshot unavailable.</strong> ${escapeHtml(errorMessage)}</div>`;
    info.innerHTML = '<small><i class="bi bi-funnel"></i> Open PR snapshot unavailable</small>';
    return;
  }
  hide(loading);
  const openDoc = state.open;
  const base = (Array.isArray(openDoc.open_prs) ? openDoc.open_prs : []).filter((pr) =>
    inSection(pr, state.section)
  );
  const page = paginate(base, state.openPage, PAGE_SIZE);
  state.openPage = page.page;
  const label = escapeHtml(sectionLabel(state.trend, state.section));
  badge.textContent = formatCount(base.length);
  const updated = dateRange(base, "updated_at");
  const updatedText = updated
    ? `${escapeHtml(formatDate(updated.from))} - ${escapeHtml(formatDate(updated.to))}`
    : DASH;

  if (!base.length) {
    info.title = "";
    hide(table);
    pagination.innerHTML = "";
    show(empty);
    empty.innerHTML = `<div class="alert alert-info mb-0"><i class="bi bi-info-circle"></i> No open ${label} PRs.</div>`;
    info.innerHTML = `<small><i class="bi bi-funnel"></i> <strong>0</strong> open ${label} PRs | <i class="bi bi-calendar-range"></i> Updated: ${DASH}</small>`;
    return;
  }
  hide(empty);
  show(table, "block");
  pagination.innerHTML = paginationHtml(page, "open");
  const showing = page.total > PAGE_SIZE ? `${page.showingFrom}-${page.showingTo} of ${page.total}` : `${page.total}`;
  info.innerHTML = `<small><i class="bi bi-funnel"></i> <strong>${showing}</strong> open ${label} PRs | <i class="bi bi-calendar-range"></i> Updated: ${updatedText}</small>`;
  info.title = updated
    ? `Open PRs' updated_at range: ${updated.from} -> ${updated.to} Asia/Shanghai`
    : "No open PR in this snapshot has an updated_at timestamp";

  const repo = repoName();
  tbody.innerHTML = page.items
    .map((pr) => {
      const url = safeUrl(pr.url) || githubPullUrl(repo, pr.number);
      return `<tr>
        <td><a href="${escapeHtml(url)}" target="_blank" rel="noopener">#${pr.number}</a></td>
        <td><a href="${escapeHtml(url)}" target="_blank" rel="noopener" class="text-decoration-none text-dark">${escapeHtml(pr.title)}</a></td>
        <td class="section-cell">${sectionBadges(pr, state.trend)}</td>
        <td><small>${escapeHtml(pr.author)}</small></td>
        <td><small>${escapeHtml(formatDate(pr.created_at))}</small></td>
        <td>${pr.updated_at
          ? `<small>${escapeHtml(formatDate(pr.updated_at))}</small>`
          : `<small class="text-muted" title="updated_at unavailable in this snapshot">${DASH}</small>`}</td>
        <td><div class="label-scroll open-labels">${labelBadges(pr.labels)}</div></td>
        <td><button type="button" class="btn btn-outline-info btn-sm py-0 px-1 pr-review-btn" disabled title="AI Review is not available for NPU PRs (out of scope; Q-B2)"><i class="bi bi-robot"></i> Review</button></td>
      </tr>`;
    })
    .join("");
}

/* --- interactions ---------------------------------------------------------- */

function setTrendWindow(key) {
  if (!TREND_WINDOW_KEYS.includes(key) || key === state.trendWindowKey) {
    return;
  }
  state.trendWindowKey = key;
  renderTrendButtons();
  renderTrend();
  renderAuthors();
}

function setMergedWindow(key) {
  if (!MERGED_WINDOW_KEYS.includes(key) || key === state.mergedWindowKey) {
    return;
  }
  state.mergedWindowKey = key;
  state.mergedPage = 1;
  renderMergedRangeButtons();
  renderTiles();
  renderMergedList();
}

function selectSection(section) {
  const next = normalizeSection(section);
  state.section = next;
  state.mergedPage = 1;
  state.openPage = 1;
  try {
    window.history.replaceState(null, "", `#section=${next}`);
  } catch (error) {
    /* history is optional; the selection still applies */
  }
  renderTiles();
  renderTrend();
  renderAuthors();
  renderMergedList();
  renderOpenList();
}

function setRank(rank) {
  if (!AUTHOR_SUPPORTED_RANKS.includes(rank) || rank === state.authorRank) {
    return;
  }
  state.authorRank = rank;
  renderAuthors();
}

function toggleAuthor(login) {
  if (!login) {
    return;
  }
  const key = login.toLowerCase();
  if (state.expandedAuthors.has(key)) {
    state.expandedAuthors.delete(key);
  } else {
    state.expandedAuthors.add(key);
  }
  renderAuthors();
}

function goToPage(kind, page) {
  if (kind === "merged") {
    if (state.mergedStatus !== "ok") {
      return;
    }
    state.mergedPage = Math.max(1, page);
    renderMergedList();
  } else {
    if (state.openStatus !== "ok") {
      return;
    }
    state.openPage = Math.max(1, page);
    renderOpenList();
  }
}

function bindEvents() {
  const trendRanges = el("trend-ranges");
  if (trendRanges) {
    trendRanges.addEventListener("click", (event) => {
      const button = event.target.closest("[data-window]");
      if (button) {
        setTrendWindow(button.getAttribute("data-window"));
      }
    });
  }
  const mergedRanges = el("merged-ranges");
  if (mergedRanges) {
    mergedRanges.addEventListener("click", (event) => {
      const button = event.target.closest("[data-window]");
      if (button) {
        setMergedWindow(button.getAttribute("data-window"));
      }
    });
  }
  const tiles = el("section-tiles");
  if (tiles) {
    tiles.addEventListener("click", (event) => {
      const link = event.target.closest("a.section-tile");
      if (!link) {
        return;
      }
      const match = /^#section=([\w-]+)$/.exec(link.getAttribute("href") || "");
      event.preventDefault();
      if (match) {
        selectSection(match[1]);
      }
    });
  }
  const mergedPagination = el("prs-pagination");
  if (mergedPagination) {
    mergedPagination.addEventListener("click", (event) => {
      const button = event.target.closest("[data-page]");
      if (button && !button.disabled) {
        goToPage("merged", Number(button.getAttribute("data-page")) || 1);
      }
    });
  }
  const openPagination = el("open-prs-pagination");
  if (openPagination) {
    openPagination.addEventListener("click", (event) => {
      const button = event.target.closest("[data-page]");
      if (button && !button.disabled) {
        goToPage("open", Number(button.getAttribute("data-page")) || 1);
      }
    });
  }
  const authorCard = el("author-card");
  if (authorCard) {
    authorCard.addEventListener("click", (event) => {
      const rankHeader = event.target.closest("th.rank-col");
      if (rankHeader) {
        if (!rankHeader.classList.contains("rank-unavailable")) {
          setRank(rankHeader.getAttribute("data-rank"));
        }
        return;
      }
      const row = event.target.closest("tr.author-row");
      if (row) {
        if (event.target.closest("a")) {
          return;
        }
        toggleAuthor(row.getAttribute("data-login"));
      }
    });
    authorCard.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") {
        return;
      }
      const row = event.target.closest("tr.author-row");
      if (row) {
        event.preventDefault();
        toggleAuthor(row.getAttribute("data-login"));
      }
    });
  }
  const refresh = el("npu-prs-refresh");
  if (refresh) {
    refresh.addEventListener("click", () => {
      loadAll();
    });
  }
  window.addEventListener("hashchange", () => {
    const wanted = normalizeSection(sectionFromHash());
    if (wanted !== state.section) {
      state.section = wanted;
      state.mergedPage = 1;
      state.openPage = 1;
      renderTiles();
      renderTrend();
      renderAuthors();
      renderMergedList();
      renderOpenList();
    }
  });
  window.addEventListener("resize", () => {
    window.clearTimeout(state.resizeTimer);
    state.resizeTimer = window.setTimeout(() => {
      if (state.mergedStatus !== "ok") {
        return;
      }
      const trendWin = currentTrendWindow();
      const box = el("trend-chart-box");
      if (!trendWin || !box) {
        return;
      }
      const weekly = wantsWeekly(trendWin, box.clientWidth || globalThis.innerWidth);
      if (weekly !== state.chartWeekly) {
        renderTrend();
      }
    }, 200);
  });
}

function init() {
  state.trendWindowKey = DEFAULT_TREND_WINDOW;
  state.mergedWindowKey = DEFAULT_MERGED_WINDOW;
  state.section = normalizeSection(sectionFromHash());
  bindEvents();
  loadAll();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
