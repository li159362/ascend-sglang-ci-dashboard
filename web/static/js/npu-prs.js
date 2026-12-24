/* NPU PRs page controller.
 *
 * Mirrors the upstream PR tracker layout for NPU data only: summary cards,
 * section tiles beside the merged-per-day chart (upstream grey + NPU red),
 * a sticky PRs-by-Author card, and merged/open PR tables with search and
 * pagination. Data comes from the published static snapshot:
 *
 *   /api/npu-prs/merged-trend.json   (required: window, PRs, stats, rules)
 *   /api/npu-prs/open.json           (open snapshot; unavailable-safe)
 *   /api/npu-prs/upstream.json       (unfiltered upstream background line)
 *
 * Confirmed rules are encoded in npu-prs-render.js: label:npu only, Shanghai
 * merged days, 7d/30d/90d/1y/2y/YTD with 2y clamped to available coverage,
 * open snapshot including draft/bot, closed-unmerged excluded, sections
 * pending/Uncategorized. One window drives the cards, chart, authors and the
 * merged list; open PRs are a current snapshot and are not windowed.
 *
 * No external scripts or network calls: only same-origin assets and JSON under
 * the configured base path. All snapshot reads use cache: "no-store" so the
 * refresh button and Retry fetch the latest published files.
 */

import {
  DEFAULT_WINDOW,
  NPU_COLOR,
  OTHER_UPSTREAM_COLOR,
  PAGE_SIZE,
  WINDOW_KEYS,
  authorSearchUrl,
  authorSummary,
  buildAuthorRows,
  buildTrendSeries,
  bucketTitle,
  coverageNote,
  draftBadge,
  escapeHtml,
  filterPrs,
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
  resolveWindow,
  safeUrl,
  sectionBadges,
  sectionLabel,
  sectionTiles,
  wantsWeekly,
  windowStats,
  windowTitle,
} from "./npu-prs-render.js";

const DASH = "\u2014";
const DEFAULT_REPO = "sgl-project/sglang";
const shell = window.AppShell || {};
const appUrl =
  typeof shell.appUrl === "function"
    ? shell.appUrl
    : (path) => path || "/";

const state = {
  trend: null,
  open: null,
  openError: "",
  openLoading: true,
  upstream: null,
  upstreamError: "",
  upstreamLoading: true,
  windowKey: DEFAULT_WINDOW,
  section: "all",
  authorRank: "merged",
  expandedAuthors: new Set(),
  mergedQuery: "",
  openQuery: "",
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

function show(node) {
  if (node) {
    node.style.display = "";
  }
}

function hide(node) {
  if (node) {
    node.style.display = "none";
  }
}

function setText(node, text) {
  if (node) {
    node.textContent = text;
  }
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

function showLoading() {
  const loading = el("main-loading");
  const dashboard = el("dashboard");
  const mainError = el("main-error");
  if (dashboard) {
    dashboard.classList.add("d-none");
  }
  if (mainError) {
    mainError.classList.add("d-none");
  }
  if (loading) {
    loading.classList.remove("d-none");
  }
  const refresh = el("npu-prs-refresh");
  if (refresh) {
    refresh.disabled = true;
  }
}

function showFatalError(error) {
  const message = error && error.message ? error.message : String(error);
  const loading = el("main-loading");
  const dashboard = el("dashboard");
  const mainError = el("main-error");
  if (loading) {
    loading.classList.add("d-none");
  }
  if (dashboard) {
    dashboard.classList.add("d-none");
  }
  if (mainError) {
    mainError.classList.remove("d-none");
    mainError.innerHTML = `<div class="alert alert-danger d-flex align-items-start gap-2" role="alert">
      <i class="bi bi-exclamation-triangle mt-1"></i>
      <div>
        <strong>NPU PR data is not available yet.</strong>
        <div class="small mt-1">Could not load the published snapshot: ${escapeHtml(message)}</div>
        <div class="small text-muted mt-1">Run the NPU PRs collector to publish <code>api/npu-prs/merged-trend.json</code>, then reload this page.</div>
        <button type="button" class="btn btn-sm btn-outline-danger mt-2" data-retry-merged><i class="bi bi-arrow-clockwise"></i> Retry</button>
      </div>
    </div>`;
  }
  if (shell.setUpdatedAt) {
    shell.setUpdatedAt("");
  }
  const refresh = el("npu-prs-refresh");
  if (refresh) {
    refresh.disabled = false;
  }
}

function showDashboard() {
  const loading = el("main-loading");
  const mainError = el("main-error");
  const dashboard = el("dashboard");
  if (loading) {
    loading.classList.add("d-none");
  }
  if (mainError) {
    mainError.classList.add("d-none");
  }
  if (dashboard) {
    dashboard.classList.remove("d-none");
  }
}

async function loadAll() {
  const requestId = ++state.requestId;
  showLoading();
  const mergedPromise = fetchJson("merged-trend.json");
  const openPromise = fetchJson("open.json").then(
    (data) => ({ ok: true, data }),
    (error) => ({ ok: false, error })
  );
  const upstreamPromise = fetchJson("upstream.json").then(
    (data) => ({ ok: true, data }),
    (error) => ({ ok: false, error })
  );

  let merged;
  try {
    merged = await mergedPromise;
  } catch (error) {
    if (requestId === state.requestId) {
      showFatalError(error);
    }
    return;
  }
  if (requestId !== state.requestId) {
    return;
  }
  state.trend = merged;
  state.open = null;
  state.openError = "";
  state.openLoading = true;
  state.upstream = null;
  state.upstreamError = "";
  state.upstreamLoading = true;
  state.expandedAuthors = new Set();
  state.mergedPage = 1;
  state.openPage = 1;
  state.windowKey = WINDOW_KEYS.includes(state.windowKey) ? state.windowKey : DEFAULT_WINDOW;
  state.section = normalizeSection(state.section);
  showDashboard();
  renderAll();

  const [openResult, upstreamResult] = await Promise.all([openPromise, upstreamPromise]);
  if (requestId !== state.requestId) {
    return;
  }
  state.openLoading = false;
  state.upstreamLoading = false;
  if (openResult.ok) {
    state.open = openResult.data;
    state.openError = "";
  } else {
    state.open = null;
    state.openError = openResult.error && openResult.error.message ? openResult.error.message : "open.json could not be loaded";
  }
  if (upstreamResult.ok) {
    state.upstream = upstreamResult.data;
    state.upstreamError = "";
  } else {
    state.upstream = null;
    state.upstreamError = upstreamResult.error && upstreamResult.error.message ? upstreamResult.error.message : "upstream.json could not be loaded";
  }
  state.mergedPage = 1;
  state.openPage = 1;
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

function currentWindow() {
  if (!state.trend) {
    return null;
  }
  return resolveWindow(state.trend, state.windowKey) || resolveWindow(state.trend, DEFAULT_WINDOW);
}

function openDocOrNull() {
  return state.open && state.open.available !== false ? state.open : null;
}

/* Label for PR-list sentences ("merged NPU PRs", "open Uncategorized PRs")
 * so the default section does not read "merged All NPU PRs PRs". */
function sectionPrLabel(section) {
  if (!section || section === "all") {
    return "NPU";
  }
  const label = sectionLabel(state.trend, section);
  return label === "All NPU PRs" ? "NPU" : label;
}

function normalizeSection(section) {
  const wanted = typeof section === "string" && section ? section : "all";
  if (wanted === "all" || wanted === "uncategorized") {
    return wanted;
  }
  const sections = state.trend && Array.isArray(state.trend.sections) ? state.trend.sections : [];
  return sections.some((entry) => entry && entry.id === wanted) ? wanted : "all";
}

function sectionFromHash() {
  const match = /^#section=([\w-]+)$/.exec(window.location.hash || "");
  return match ? match[1] : "all";
}

function windowLabelForWindow(window) {
  if (!window) {
    return "";
  }
  if (window.limited) {
    return `${window.label} requested, ${window.days} covered days`;
  }
  if (window.ytd) {
    return `YTD (${window.days} days)`;
  }
  return `the last ${window.days} days`;
}

/* Short label for card notes and headers, e.g. "last 30 days", "YTD · 358
 * days" or "2y requested · 365 covered days". */
function windowLabelShort(window) {
  if (!window) {
    return "";
  }
  if (window.limited) {
    return `${window.label} requested \u00b7 ${window.days} covered days`;
  }
  if (window.ytd) {
    return `YTD \u00b7 ${window.days} days`;
  }
  return `last ${window.days} days`;
}

function windowShortTag(window) {
  if (!window) {
    return "";
  }
  if (window.limited) {
    return `${window.label} (${window.days} covered days)`;
  }
  if (window.ytd) {
    return "YTD";
  }
  return window.label;
}

/* --- render orchestration -------------------------------------------------- */

function renderAll() {
  if (!state.trend) {
    return;
  }
  const window = currentWindow();
  if (!window) {
    return;
  }
  state.windowKey = window.key;
  renderWindowButtons();
  renderLinksAndNotes();
  renderWarnings();
  renderCoverage(window);
  renderSummary(window);
  renderSectionTiles(window);
  renderAuthors(window);
  renderTrend(window);
  renderMergedList(window);
  renderOpenList();
  updateUpdatedTime();
}

function renderWindowButtons() {
  document.querySelectorAll("#trend-ranges [data-window]").forEach((button) => {
    const active = button.getAttribute("data-window") === state.windowKey;
    button.className = active ? "btn btn-danger btn-sm" : "btn btn-outline-danger btn-sm";
    button.setAttribute("aria-pressed", active ? "true" : "false");
  });
}

function renderLinksAndNotes() {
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
  const repoButton = document.querySelector("#repo-buttons [data-repo]");
  if (repoButton) {
    repoButton.setAttribute("data-repo", repo);
    repoButton.textContent = repo === "sgl-project/sglang" ? "SGLang" : repo;
  }
  const rules = state.trend.rules && state.trend.rules.sections ? state.trend.rules.sections : null;
  const note = el("section-note");
  if (note && rules && rules.status === "pending") {
    const reason = typeof rules.pending_reason === "string" && rules.pending_reason
      ? rules.pending_reason
      : "Section rules are pending business confirmation (NQ-13).";
    note.textContent = `${reason} Until rules are configured, every PR is shown as Uncategorized; a PR may belong to several sections once rules land.`;
  }
}

function warningEntries() {
  const entries = [];
  for (const warning of state.trend && Array.isArray(state.trend.warnings) ? state.trend.warnings : []) {
    entries.push(warning);
  }
  if (!state.openLoading) {
    const openWarnings = state.open && Array.isArray(state.open.warnings) ? state.open.warnings : [];
    if (openWarnings.length) {
      entries.push(...openWarnings);
    } else if (state.openError) {
      entries.push({
        code: "OPEN_SNAPSHOT_UNAVAILABLE",
        message: state.openError,
        source: "open",
      });
    } else if (state.open && state.open.available === false) {
      entries.push({
        code: "OPEN_SNAPSHOT_UNAVAILABLE",
        message: "The collector could not complete the open PR snapshot; open PR counts are unavailable.",
        source: "open",
      });
    }
  }
  if (!state.upstreamLoading && state.upstream && Array.isArray(state.upstream.warnings)) {
    entries.push(...state.upstream.warnings);
  }
  return entries.filter((entry) => entry && typeof entry === "object");
}

function renderWarnings() {
  const container = el("npu-prs-warnings");
  if (!container) {
    return;
  }
  const entries = warningEntries();
  if (!entries.length) {
    container.innerHTML = "";
    return;
  }
  const items = entries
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

function renderCoverage(window) {
  const container = el("npu-prs-coverage");
  if (!container) {
    return;
  }
  const upstreamForNote = state.upstreamLoading ? { coverage: { gap_dates: [] } } : state.upstream;
  const note = coverageNote(state.trend, window, upstreamForNote);
  if (!note) {
    container.classList.add("d-none");
    container.innerHTML = "";
    return;
  }
  container.classList.remove("d-none");
  container.innerHTML = `<i class="bi bi-info-circle"></i> ${escapeHtml(note)}`;
}

/* --- summary cards --------------------------------------------------------- */

function renderSummary(window) {
  const stats = windowStats(state.trend, openDocOrNull(), window, state.section);
  const coverageText = window.coverageLimited
    ? ` (${window.coveredDays}/${window.days} covered days)`
    : "";

  setText(el("summary-merged-value"), formatCount(stats.merged));
  setText(el("summary-merged-note"), `${windowLabelShort(window)} · Asia/Shanghai`);
  const mergedCard = el("summary-merged");
  if (mergedCard) {
    mergedCard.title = `${windowTitle(window)}${coverageText}`;
  }

  const openAvailable = stats.openAvailable;
  setText(el("summary-open-value"), state.openLoading ? "\u2026" : openAvailable ? formatCount(stats.open) : DASH);
  setText(
    el("summary-open-note"),
    state.openLoading
      ? "loading open snapshot…"
      : openAvailable
        ? "current snapshot · includes draft & bot"
        : "snapshot unavailable"
  );

  setText(el("summary-contributors-value"), formatCount(stats.contributors));
  setText(el("summary-contributors-note"), `authors of merged PRs · ${windowLabelShort(window)}`);

  setText(
    el("summary-avg-value"),
    stats.avgPerDay === null ? DASH : formatFixed(stats.avgPerDay, 1)
  );
  setText(
    el("summary-avg-note"),
    stats.avgPerDay === null
      ? "no covered days in window"
      : `per covered day · ${stats.mergedCoveredDays} covered day${stats.mergedCoveredDays === 1 ? "" : "s"}`
  );
}

/* --- sections -------------------------------------------------------------- */

function renderSectionTiles(window) {
  const container = el("section-tiles");
  if (!container) {
    return;
  }
  const tiles = sectionTiles(state.trend, openDocOrNull(), window, state.section);
  container.innerHTML = tiles
    .map((tile) => {
      const openText = state.openLoading
        ? "&hellip;"
        : tile.open === null
          ? DASH
          : formatCount(tile.open);
      return `<button type="button" class="section-tile${tile.active ? " active" : ""}" data-section="${escapeHtml(tile.id)}" title="${escapeHtml(tile.tooltip)}" aria-pressed="${tile.active ? "true" : "false"}">
        <div class="section-name">${escapeHtml(tile.name)}</div>
        <div class="section-counts"><strong>${formatCount(tile.merged)}</strong> merged &middot; <strong>${openText}</strong> open</div>
        <div class="section-members">${escapeHtml(tile.note)}</div>
      </button>`;
    })
    .join("");
  setText(el("section-window"), `Merged in ${windowLabelForWindow(window)} \u00b7 open now`);
}

/* --- authors --------------------------------------------------------------- */

function renderAuthors(window) {
  const status = el("author-status");
  const table = el("author-table");
  if (!status || !table) {
    return;
  }
  const trend = state.trend;
  const mergedPrs = mergedInWindow(trend.npu_prs, window.from, window.to).filter((pr) =>
    inSection(pr, state.section)
  );
  const openAvailable = !!(!state.openLoading && state.open && state.open.available);
  const openPrs = openAvailable
    ? (Array.isArray(state.open.open_prs) ? state.open.open_prs : []).filter((pr) =>
        inSection(pr, state.section)
      )
    : [];
  const built = buildAuthorRows({ mergedPrs, openPrs, rank: state.authorRank });
  state.authorRank = built.rank;
  const rows = built.rows;
  const repo = repoName();

  hide(status);
  table.style.display = "flex";
  setText(
    el("author-window"),
    `${windowShortTag(window)} \u00b7 ${sectionLabel(trend, state.section)}`
  );
  const authorWindow = el("author-window");
  if (authorWindow) {
    authorWindow.title = `${window.from} \u2192 ${window.to} Asia/Shanghai`;
  }
  document.querySelectorAll("#author-card th.rank-col").forEach((th) => {
    const active = th.getAttribute("data-rank") === state.authorRank;
    th.classList.toggle("active", active);
    th.setAttribute("aria-sort", active ? "descending" : "none");
  });

  const notes = [];
  if (state.openLoading) {
    notes.push("open snapshot loading");
  } else if (!openAvailable) {
    notes.push("open snapshot unavailable");
  }
  if (window.limited) {
    notes.push(`coverage starts ${window.covered_from || window.from}`);
  }
  const summary = authorSummary(
    rows,
    state.authorRank,
    mergedPrs.length,
    openAvailable ? openPrs.length : 0,
    openAvailable
  );
  setText(el("author-summary"), "");
  const summaryNode = el("author-summary");
  if (summaryNode) {
    summaryNode.innerHTML = `${summary}${notes.length ? ` <span class="text-muted">(${escapeHtml(notes.join("; "))})</span>` : ""}`;
  }

  const rank = state.authorRank;
  const top = Math.max(1, ...rows.map((row) => row[rank]));
  const cell = (row, key) => {
    if ((key === "open" || key === "total") && state.openLoading) {
      return '<td class="rank-col"><span class="text-muted">&hellip;</span></td>';
    }
    if ((key === "open" || key === "total") && !openAvailable) {
      // Open is unknown, so merged + open is unknown too: never show a total
      // that silently equals merged only.
      return '<td class="rank-col"><span class="text-muted">\u2014</span></td>';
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

  const detailRow = (row) => {
    const groups = [];
    if (row.mergedPrs.length) {
      const lines = row.mergedPrs
        .map((pr) => {
          const url = safeUrl(pr.url) || githubPullUrl(repo, pr.number);
          return `<li class="text-truncate" title="${escapeHtml(pr.title)}"><a href="${escapeHtml(url)}" target="_blank" rel="noopener">#${pr.number}</a> ${escapeHtml(pr.title)} <span class="text-muted">${escapeHtml(formatDate(pr.merged_at))}</span></li>`;
        })
        .join("");
      groups.push(`<div class="author-detail-group"><div class="fw-semibold">Merged in range (${row.mergedPrs.length})</div><ul class="list-unstyled mb-1">${lines}</ul></div>`);
    }
    if (row.openPrs.length) {
      const lines = row.openPrs
        .map((pr) => {
          const url = safeUrl(pr.url) || githubPullUrl(repo, pr.number);
          return `<li class="text-truncate" title="${escapeHtml(pr.title)}"><a href="${escapeHtml(url)}" target="_blank" rel="noopener">#${pr.number}</a> ${escapeHtml(pr.title)}${pr.draft ? ' <span class="badge bg-info bg-opacity-75 pr-draft-badge">Draft</span>' : ""} <span class="text-muted">${escapeHtml(formatDate(pr.created_at))}</span></li>`;
        })
        .join("");
      groups.push(`<div class="author-detail-group"><div class="fw-semibold">Open now (${row.openPrs.length})</div><ul class="list-unstyled mb-1">${lines}</ul></div>`);
    }
    if (!groups.length) {
      return "";
    }
    return `<tr class="author-detail"><td></td><td colspan="4"><div class="author-detail-body">${groups.join("")}</div></td></tr>`;
  };

  const tbody = el("author-rows");
  if (!tbody) {
    return;
  }
  if (!rows.length) {
    const message = mergedPrs.length
      ? "No author has a PR in this ranking."
      : `No NPU PRs in ${windowLabelForWindow(window)}${openAvailable && openPrs.length ? " for this section" : ""}.`;
    tbody.innerHTML = `<tr><td colspan="5" class="text-muted">${escapeHtml(message)}</td></tr>`;
    return;
  }
  tbody.innerHTML = rows
    .map((row, index) => {
      const key = row.login.toLowerCase();
      const expanded = state.expandedAuthors.has(key);
      const others = (row.logins || []).filter((login) => login.toLowerCase() !== key);
      const title = others.length ? `${row.login} (also ${others.join(", ")})` : row.login;
      const url = authorSearchUrl(repo, row.login);
      const detail = expanded ? detailRow(row) : "";
      return `<tr class="author-row${expanded ? " expanded" : ""}" data-login="${escapeHtml(key)}" tabindex="0" aria-expanded="${expanded ? "true" : "false"}" title="Show ${escapeHtml(row.login)}'s PRs">
        <td class="text-muted text-nowrap"><i class="bi bi-chevron-${expanded ? "down" : "right"}"></i>${index + 1}</td>
        <td class="text-truncate" style="max-width: 8rem;"><a href="${escapeHtml(url)}" target="_blank" rel="noopener" title="${escapeHtml(title)}">${escapeHtml(row.login)}</a></td>
        ${cell(row, "merged")}${cell(row, "open")}${cell(row, "total")}
      </tr>${detail}`;
    })
    .join("");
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
  const window = currentWindow();
  if (window) {
    renderAuthors(window);
  }
}

/* --- merged per day chart -------------------------------------------------- */

function renderTrend(window) {
  const box = el("trend-chart-box");
  const status = el("trend-status");
  const title = el("trend-title");
  const summary = el("trend-summary");
  if (!box || !status || !title || !summary) {
    return;
  }
  box.style.display = "block";
  // NOTE: this function's `window` argument is the resolved date window, which
  // shadows the global window object; use globalThis for browser globals.
  const chartWidth = box.clientWidth || globalThis.innerWidth || 800;
  const weekly = wantsWeekly(window, chartWidth);
  state.chartWeekly = weekly;
  const series = buildTrendSeries({
    trend: state.trend,
    upstream: state.upstream,
    window,
    weekly,
  });
  title.textContent = weekly ? "Merged per Week" : "Merged per Day";

  if (!series.labels.length) {
    hide(box);
    show(status);
    status.innerHTML = '<span class="text-muted">No covered days in this window; see the coverage note above.</span>';
    return;
  }

  const totals = series.totals;
  const perDay = (value, days) => (days > 0 ? formatFixed(value / days, 1) : DASH);
  const parts = [];
  if (window.limited) {
    parts.push(
      `Coverage-limited: <strong>${escapeHtml(window.label)}</strong> requests ${window.requestedDays} days; showing <strong>${window.days}</strong> covered days from ${escapeHtml(window.from)}`
    );
  } else {
    parts.push(escapeHtml(windowTitle(window)));
  }
  if (series.hasUpstream) {
    parts.push(
      `<strong>${formatCount(totals.upstream)}</strong> merged into upstream main (${perDay(totals.upstream, totals.upDays)}/day)`
    );
  }
  let npuPart = `<strong>${formatCount(totals.npu)}</strong> NPU PRs (${perDay(totals.npu, totals.npuDays)}/day`;
  if (series.hasUpstream && totals.bothDays > 0 && totals.ratioPct !== null) {
    npuPart += `, ${formatFixed(totals.ratioPct, 1)}% of upstream`;
  }
  npuPart += ")";
  parts.push(npuPart);
  if (!series.hasUpstream && state.upstreamLoading) {
    parts.push('<span class="text-muted">upstream background loading\u2026</span>');
  } else if (!series.hasUpstream) {
    const noCoveredUpstream =
      state.upstream &&
      state.upstream.coverage &&
      Array.isArray(state.upstream.coverage.gap_dates) &&
      state.upstream.coverage.gap_dates.length > 0;
    parts.push(
      noCoveredUpstream
        ? '<span class="text-muted">upstream background has no covered days in this window; showing NPU only</span>'
        : '<span class="text-muted">upstream background unavailable; showing NPU only</span>'
    );
  } else if (totals.bothDays < Math.max(totals.npuDays, totals.upDays)) {
    parts.push(`<span class="text-muted">share over ${totals.bothDays} day${totals.bothDays === 1 ? "" : "s"} with both series</span>`);
  }
  summary.innerHTML = parts.join(" &middot; ");

  const ChartCtor = globalThis.Chart;
  if (typeof ChartCtor !== "function") {
    hide(box);
    show(status);
    status.innerHTML = '<span class="text-muted">Chart.js is not available in this snapshot; the summary above is still complete.</span>';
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
  if (state.chart) {
    try {
      state.chart.destroy();
    } catch (error) {
      state.chart = null;
    }
  }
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
            ticks: {
              autoSkip: true,
              maxRotation: 0,
              maxTicksLimit: chartWidth < 600 ? 8 : 16,
            },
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
                return bucket ? bucketTitle(bucket, window) : "";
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
              footer: (items) => {
                const index = items[0].dataIndex;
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
              },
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

/* --- merged PR list -------------------------------------------------------- */

function paginationHtml(page, pages, kind) {
  if (pages <= 1) {
    return "";
  }
  const outline = kind === "open" ? "btn-outline-warning" : "btn-outline-danger";
  const fill = kind === "open" ? "btn-warning" : "btn-danger";
  const icon = kind === "open" ? "text-dark" : "";
  const button = (target, label, disabled, extra = "") =>
    `<button type="button" class="btn ${extra || outline} btn-sm" data-page="${target}" ${disabled ? "disabled" : ""} aria-label="${label}">${label === "previous" ? '<i class="bi bi-chevron-left"></i>' : label === "next" ? '<i class="bi bi-chevron-right"></i>' : label}</button>`;
  const parts = [button(page - 1, "previous", page <= 1)];
  for (const item of pageNumbers(page, pages)) {
    if (item === "ellipsis") {
      parts.push('<span class="btn btn-outline-secondary btn-sm disabled">\u2026</span>');
    } else if (item === page) {
      parts.push(`<button type="button" class="btn ${fill} ${icon} btn-sm" aria-current="page">${item}</button>`);
    } else {
      parts.push(button(item, `page ${item}`, false));
    }
  }
  parts.push(button(page + 1, "next", page >= pages));
  return parts.join("");
}

function mergedBase(window) {
  return mergedInWindow(state.trend.npu_prs, window.from, window.to).filter((pr) =>
    inSection(pr, state.section)
  );
}

function renderMergedList(window) {
  const loading = el("prs-loading");
  const empty = el("prs-empty");
  const table = el("prs-table");
  const pagination = el("prs-pagination");
  const info = el("prs-filter-info");
  const rows = el("prs-rows");
  const badge = el("merged-count");
  if (!loading || !empty || !table || !pagination || !info || !rows || !badge) {
    return;
  }
  hide(loading);
  const base = mergedBase(window);
  const filtered = filterPrs(base, state.mergedQuery);
  const page = paginate(filtered, state.mergedPage, PAGE_SIZE);
  state.mergedPage = page.page;
  badge.textContent = formatCount(base.length);
  const range = `${window.from} \u2192 ${window.to} Asia/Shanghai`;
  const label = sectionPrLabel(state.section);
  const query = state.mergedQuery.trim();

  if (!base.length) {
    hide(table);
    pagination.innerHTML = "";
    show(empty);
    const extra = window.limited
      ? ` (coverage-limited: ${window.days} of ${window.requestedDays} days available)`
      : window.gapDays.length
        ? ` (${window.gapDays.length} day${window.gapDays.length === 1 ? "" : "s"} not collected)`
        : "";
    empty.innerHTML = `<div class="alert alert-info mb-0"><i class="bi bi-info-circle"></i> No NPU PRs merged in ${escapeHtml(windowLabelForWindow(window))} (${escapeHtml(range)})${escapeHtml(extra)}.</div>`;
    info.innerHTML = `<small><i class="bi bi-funnel"></i> <strong>0</strong> merged ${escapeHtml(label)} PRs in ${escapeHtml(windowLabelForWindow(window))} <span class="text-muted">| <i class="bi bi-calendar-range"></i> ${escapeHtml(range)}</span></small>`;
    return;
  }
  if (!filtered.length) {
    hide(table);
    pagination.innerHTML = "";
    show(empty);
    empty.innerHTML = `<div class="alert alert-info mb-0 d-flex align-items-center justify-content-between gap-2 flex-wrap"><span><i class="bi bi-search"></i> No merged PRs match \u201c${escapeHtml(query)}\u201d in this window.</span><button type="button" class="btn btn-sm btn-outline-danger" data-clear-merged>Clear search</button></div>`;
    info.innerHTML = `<small><i class="bi bi-funnel"></i> <strong>0</strong> of ${formatCount(base.length)} merged ${escapeHtml(label)} PRs match \u201c${escapeHtml(query)}\u201d in ${escapeHtml(windowLabelForWindow(window))}</small>`;
    return;
  }

  hide(empty);
  show(table);
  pagination.innerHTML = paginationHtml(page.page, page.pages, "merged");
  const showing = page.total > PAGE_SIZE ? `${page.showingFrom}\u2013${page.showingTo} of ${formatCount(page.total)}` : formatCount(page.total);
  const searched = query ? ` matching \u201c${escapeHtml(query)}\u201d` : "";
  const coverage = window.coverageLimited
    ? ` \u00b7 coverage ${window.coveredDays}/${window.days} days`
    : "";
  info.innerHTML = `<small><i class="bi bi-funnel"></i> <strong>${showing}</strong> merged ${escapeHtml(label)} PRs in ${escapeHtml(windowLabelForWindow(window))}${searched}${coverage} <span class="text-muted">| <i class="bi bi-calendar-range"></i> ${escapeHtml(range)}</span></small>`;

  rows.innerHTML = page.items
    .map((pr) => {
      const url = safeUrl(pr.url) || githubPullUrl(repoName(), pr.number);
      return `<tr>
        <td class="pr-number-cell"><a href="${escapeHtml(url)}" target="_blank" rel="noopener">#${pr.number}</a></td>
        <td class="pr-title-cell"><a href="${escapeHtml(url)}" target="_blank" rel="noopener" class="pr-title-link">${escapeHtml(pr.title)}</a></td>
        <td class="pr-section-cell">${sectionBadges(pr, state.trend)}</td>
        <td><span class="pr-author-cell d-inline-block" title="${escapeHtml(pr.author)}">${escapeHtml(pr.author)}</span></td>
        <td><small>${escapeHtml(formatDate(pr.merged_at))}</small></td>
        <td><div class="pr-labels">${labelBadges(pr.labels)}</div></td>
      </tr>`;
    })
    .join("");
}

/* --- open PR list ---------------------------------------------------------- */

function renderOpenList() {
  const loading = el("open-prs-loading");
  const empty = el("open-prs-empty");
  const table = el("open-prs-table");
  const pagination = el("open-prs-pagination");
  const info = el("open-prs-filter-info");
  const rows = el("open-prs-rows");
  const badge = el("open-count");
  if (!loading || !empty || !table || !pagination || !info || !rows || !badge) {
    return;
  }
  if (state.openLoading) {
    show(loading);
    hide(empty);
    hide(table);
    pagination.innerHTML = "";
    badge.textContent = "\u2026";
    info.innerHTML = '<small><i class="bi bi-funnel"></i> Loading open PRs\u2026</small>';
    return;
  }
  hide(loading);
  const errorMessage = state.openError
    ? state.openError
    : state.open && state.open.available === false
      ? (state.open.warnings && state.open.warnings[0] && state.open.warnings[0].message) ||
        "The collector could not complete the open PR snapshot."
      : "";
  if (errorMessage) {
    badge.textContent = DASH;
    hide(table);
    pagination.innerHTML = "";
    show(empty);
    empty.innerHTML = `<div class="alert alert-danger mb-0 d-flex align-items-start justify-content-between gap-2 flex-wrap">
      <span><i class="bi bi-exclamation-triangle"></i> <strong>Open PR snapshot unavailable.</strong> ${escapeHtml(errorMessage)} Open PR counts are shown as \u2014, not 0.</span>
      <button type="button" class="btn btn-sm btn-outline-danger" data-retry-open><i class="bi bi-arrow-clockwise"></i> Retry</button>
    </div>`;
    info.innerHTML = '<small><i class="bi bi-funnel"></i> Open PR snapshot unavailable</small>';
    return;
  }

  const openDoc = state.open;
  const base = (Array.isArray(openDoc.open_prs) ? openDoc.open_prs : []).filter((pr) =>
    inSection(pr, state.section)
  );
  const label = sectionPrLabel(state.section);
  badge.textContent = formatCount(base.length);
  const snapshot = `${formatDateTime(openDoc.generated_at)} Asia/Shanghai`;
  const query = state.openQuery.trim();
  const filtered = filterPrs(base, state.openQuery);
  const page = paginate(filtered, state.openPage, PAGE_SIZE);
  state.openPage = page.page;

  if (!base.length) {
    hide(table);
    pagination.innerHTML = "";
    show(empty);
    empty.innerHTML = `<div class="alert alert-info mb-0"><i class="bi bi-info-circle"></i> No open ${escapeHtml(label)} PRs in the current snapshot.</div>`;
    info.innerHTML = `<small><i class="bi bi-funnel"></i> <strong>0</strong> open ${escapeHtml(label)} PRs <span class="text-muted">| snapshot ${escapeHtml(snapshot)}</span></small>`;
    return;
  }
  if (!filtered.length) {
    hide(table);
    pagination.innerHTML = "";
    show(empty);
    empty.innerHTML = `<div class="alert alert-info mb-0 d-flex align-items-center justify-content-between gap-2 flex-wrap"><span><i class="bi bi-search"></i> No open PRs match \u201c${escapeHtml(query)}\u201d.</span><button type="button" class="btn btn-sm btn-outline-danger" data-clear-open>Clear search</button></div>`;
    info.innerHTML = `<small><i class="bi bi-funnel"></i> <strong>0</strong> of ${formatCount(base.length)} open ${escapeHtml(label)} PRs match \u201c${escapeHtml(query)}\u201d</small>`;
    return;
  }

  hide(empty);
  show(table);
  pagination.innerHTML = paginationHtml(page.page, page.pages, "open");
  const showing = page.total > PAGE_SIZE ? `${page.showingFrom}\u2013${page.showingTo} of ${formatCount(page.total)}` : formatCount(page.total);
  const searched = query ? ` matching \u201c${escapeHtml(query)}\u201d` : "";
  info.innerHTML = `<small><i class="bi bi-funnel"></i> <strong>${showing}</strong> open ${escapeHtml(label)} PRs${searched} <span class="text-muted">| <i class="bi bi-calendar-range"></i> snapshot ${escapeHtml(snapshot)}</span></small>`;

  rows.innerHTML = page.items
    .map((pr) => {
      const url = safeUrl(pr.url) || githubPullUrl(repoName(), pr.number);
      return `<tr>
        <td class="pr-number-cell"><a href="${escapeHtml(url)}" target="_blank" rel="noopener">#${pr.number}</a></td>
        <td class="pr-title-cell">${draftBadge(pr)}<a href="${escapeHtml(url)}" target="_blank" rel="noopener" class="pr-title-link">${escapeHtml(pr.title)}</a></td>
        <td class="pr-section-cell">${sectionBadges(pr, state.trend)}</td>
        <td><span class="pr-author-cell d-inline-block" title="${escapeHtml(pr.author)}">${escapeHtml(pr.author)}</span></td>
        <td><small>${escapeHtml(formatDate(pr.created_at))}</small></td>
        <td><div class="pr-labels">${labelBadges(pr.labels)}</div></td>
      </tr>`;
    })
    .join("");
}

/* --- timestamps ------------------------------------------------------------ */

function updateUpdatedTime() {
  const generated = state.trend && typeof state.trend.generated_at === "string" ? state.trend.generated_at : "";
  if (shell.setUpdatedAt) {
    shell.setUpdatedAt(generated);
  }
  const label = el("prs-updated-time");
  if (label) {
    const text = generated ? formatDateTime(generated) : DASH;
    label.innerHTML = `<i class="bi bi-cloud-check"></i> Snapshot: ${escapeHtml(text)}`;
    label.title = generated
      ? `Published snapshot generated at ${generated} (shown in Asia/Shanghai)`
      : "Snapshot timestamp unavailable";
  }
}

/* --- interactions ---------------------------------------------------------- */

function setWindow(key) {
  if (!WINDOW_KEYS.includes(key) || key === state.windowKey) {
    return;
  }
  state.windowKey = key;
  state.mergedPage = 1;
  renderAll();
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
  renderAll();
}

function goToPage(kind, page) {
  const window = currentWindow();
  if (kind === "merged") {
    if (!window) {
      return;
    }
    state.mergedPage = Math.max(1, page);
    renderMergedList(window);
  } else {
    state.openPage = Math.max(1, page);
    renderOpenList();
  }
}

function setRank(rank) {
  if (!["merged", "open", "total"].includes(rank) || rank === state.authorRank) {
    return;
  }
  state.authorRank = rank;
  const window = currentWindow();
  if (window) {
    renderAuthors(window);
  }
}

function bindEvents() {
  const ranges = el("trend-ranges");
  if (ranges) {
    ranges.addEventListener("click", (event) => {
      const button = event.target.closest("[data-window]");
      if (button) {
        setWindow(button.getAttribute("data-window"));
      }
    });
  }
  const tiles = el("section-tiles");
  if (tiles) {
    tiles.addEventListener("click", (event) => {
      const button = event.target.closest("[data-section]");
      if (button) {
        selectSection(button.getAttribute("data-section"));
      }
    });
  }
  const mergedSearch = el("merged-search");
  if (mergedSearch) {
    mergedSearch.addEventListener("input", () => {
      state.mergedQuery = mergedSearch.value || "";
      state.mergedPage = 1;
      const window = currentWindow();
      if (window) {
        renderMergedList(window);
      }
    });
  }
  const openSearch = el("open-search");
  if (openSearch) {
    openSearch.addEventListener("input", () => {
      state.openQuery = openSearch.value || "";
      state.openPage = 1;
      renderOpenList();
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
        setRank(rankHeader.getAttribute("data-rank"));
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
  document.addEventListener("click", (event) => {
    const retry = event.target.closest("[data-retry-merged],[data-retry-open]");
    if (retry) {
      loadAll();
      return;
    }
    const clearMerged = event.target.closest("[data-clear-merged]");
    if (clearMerged) {
      state.mergedQuery = "";
      state.mergedPage = 1;
      if (mergedSearch) {
        mergedSearch.value = "";
      }
      const window = currentWindow();
      if (window) {
        renderMergedList(window);
      }
      return;
    }
    const clearOpen = event.target.closest("[data-clear-open]");
    if (clearOpen) {
      state.openQuery = "";
      state.openPage = 1;
      if (openSearch) {
        openSearch.value = "";
      }
      renderOpenList();
    }
  });
  window.addEventListener("hashchange", () => {
    const wanted = normalizeSection(sectionFromHash());
    if (wanted !== state.section) {
      state.section = wanted;
      state.mergedPage = 1;
      state.openPage = 1;
      renderAll();
    }
  });
  window.addEventListener("resize", () => {
    window.clearTimeout(state.resizeTimer);
    state.resizeTimer = window.setTimeout(() => {
      if (!state.trend) {
        return;
      }
      const window = currentWindow();
      const box = el("trend-chart-box");
      if (!window || !box) {
        return;
      }
      const weekly = wantsWeekly(window, box.clientWidth || window.innerWidth);
      if (weekly !== state.chartWeekly) {
        renderTrend(window);
      }
    }, 200);
  });
}

function init() {
  state.windowKey = DEFAULT_WINDOW;
  state.section = normalizeSection(sectionFromHash());
  bindEvents();
  loadAll();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
