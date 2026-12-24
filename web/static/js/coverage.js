/* Coverage page controller.
 *
 * Loads the published snapshot (`api/coverage/overview.json`) plus the optional
 * history files (`trends-days-30.json`, `trends-days-90.json`,
 * `recently-added.json`) and renders the AMD-Coverage-shaped NPU page:
 * summary cards -> Backend Summary (table + chart) -> Coverage Trends ->
 * Test Tiers -> Tests by Folder -> NPU-only -> pending NPU-Excluded/Gap ->
 * Disabled Tests -> Coverage detail by day -> Recently Added -> Methodology.
 *
 * Everything is local: API JSON + the vendored Chart.js (loaded on demand so
 * the template keeps the shared shell's exact local script list). No external
 * requests are made by this module; GitHub links are built from the recorded
 * `source.repo` / `source.commit` in the JSON. Null/pending values render as
 * "—"/"pending" (never a fabricated 0), and missing history files show pending
 * states instead of breaking the page.
 */
const Shell = window.AppShell || {
  appUrl: (path) => path,
  basePath: "",
  displayTimezone: "Asia/Shanghai",
  formatUpdatedAt: (value) => value || "—",
  setUpdatedAt: () => "—",
};
const REPO_FALLBACK = "sgl-project/sglang";
const CARD_ORDER = ["CUDA", "AMD", "NPU", "CPU"];

const state = {
  overview: null,
  charts: { backend: null, trends: null, folder: null },
  trends: {}, // days -> document | null (null = fetch failed/unavailable)
  recent: undefined, // undefined = loading, null = unavailable, document otherwise
  trendsDays: 30,
  recentDays: 7,
  detailDays: 7,
  backendDetails: false,
  tierDetails: false,
  dayOpen: {},
  chartPromise: null,
  chartUnavailable: false,
};

const TREND_REQUESTS = {};
let recentRequested = false;

// --- small DOM/format helpers ------------------------------------------------

function byId(id) {
  return document.getElementById(id);
}

function setText(id, text) {
  const node = byId(id);
  if (node) node.textContent = text;
}

function setHtml(id, html) {
  const node = byId(id);
  if (node) node.innerHTML = html;
}

function setVisible(id, visible) {
  const node = byId(id);
  if (node) node.classList.toggle("d-none", !visible);
}

function escHtml(value) {
  return String(value === null || value === undefined ? "" : value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmtInt(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return Number(value).toLocaleString("en-US");
}

function fmtPct(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return Number(value).toFixed(2) + "%";
}

function signed(value, digits) {
  const number = Number(value);
  const text = digits ? number.toFixed(digits) : String(number);
  return (number > 0 ? "+" : "") + text;
}

function deltaSpan(value, options) {
  const opts = options || {};
  const suffix = opts.suffix || "";
  const digits = opts.digits || 0;
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return '<span class="text-muted">—</span>';
  }
  const number = Number(value);
  if (number === 0) return `<span class="text-muted">±0${suffix}</span>`;
  const cls = number > 0 ? "text-success" : "text-danger";
  return `<span class="${cls} fw-semibold">(${signed(number.toFixed(digits))}${suffix})</span>`;
}

function addDays(dateText, delta) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(dateText || ""));
  if (!match) return "";
  const moment = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
  moment.setUTCDate(moment.getUTCDate() + delta);
  return moment.toISOString().slice(0, 10);
}

function formatStamp(value) {
  if (!value) return "—";
  const formatted = Shell.formatUpdatedAt ? Shell.formatUpdatedAt(value) : "";
  return formatted && formatted !== "—" ? formatted : String(value);
}

function apiUrl(path) {
  return Shell.appUrl(path);
}

function sourceRepo() {
  const repo = state.overview && state.overview.source && state.overview.source.repo;
  return typeof repo === "string" && /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo)
    ? repo
    : REPO_FALLBACK;
}

function sourceCommit() {
  const commit = state.overview && state.overview.source && state.overview.source.commit;
  return typeof commit === "string" ? commit : "";
}

function githubBlobUrl(path, ref) {
  const cleanRef = /^[0-9a-f]{7,40}$/.test(String(ref || "")) ? ref : "main";
  const segments = String(path || "")
    .split("/")
    .map(encodeURIComponent)
    .join("/");
  return `https://github.com/${sourceRepo()}/blob/${cleanRef}/${segments}`;
}

function safeHttpUrl(value) {
  return typeof value === "string" && /^https?:\/\//i.test(value) ? value : "";
}

function fileLink(path, ref, label) {
  const url = githubBlobUrl(path, ref || sourceCommit());
  const text = label || path;
  return `<a href="${escHtml(url)}" target="_blank" rel="noopener"><code>${escHtml(text)}</code></a>`;
}

// --- shared badges -----------------------------------------------------------

function backendBadge(name) {
  const cls =
    name === "CUDA"
      ? "bg-success"
      : name === "AMD"
        ? "bg-danger"
        : name === "NPU"
          ? "bg-info text-dark"
          : "bg-secondary";
  return `<span class="badge ${cls}">${escHtml(name)}</span>`;
}

function testStatusBadge(status) {
  if (status === "disabled") return '<span class="badge bg-secondary">disabled</span>';
  if (status === "nightly") return '<span class="badge bg-info text-dark">nightly</span>';
  return '<span class="badge bg-primary">per-commit</span>';
}

function changeStatusBadge(status, hasNewRegistration) {
  if (status === "added") return '<span class="badge bg-success">added</span>';
  if (status === "removed") return '<span class="badge bg-danger">removed</span>';
  if (status === "modified" && hasNewRegistration) {
    return '<span class="badge bg-primary">+registered</span>';
  }
  if (status === "modified") return '<span class="badge bg-warning text-dark">modified</span>';
  return `<span class="badge bg-secondary">${escHtml(status)}</span>`;
}

function platformBadge(platform) {
  if (platform === "npu") return '<span class="badge bg-info text-dark">NPU</span>';
  if (platform === "nvidia") return '<span class="badge bg-success">NVIDIA</span>';
  if (platform === "both") {
    return '<span class="badge bg-info text-dark">NPU</span><span class="badge bg-success ms-1">NVIDIA</span>';
  }
  return '<span class="badge bg-secondary">Shared</span>';
}

function suiteCell(suite, manual, emptySuite) {
  const value = suite === null || suite === undefined ? "" : String(suite);
  if (emptySuite || value === "") {
    return '<span class="badge bg-warning text-dark">empty suite · unknown</span>';
  }
  let html = `<span class="text-muted small">${escHtml(value)}</span>`;
  if (manual) html += ' <span class="badge bg-secondary ms-1">manual</span>';
  return html;
}

const IMPACT_LABELS = {
  npu_enabled_files: { label: "NPU enabled file", short: "NPU file" },
  cuda_enabled_files: { label: "NVIDIA enabled file", short: "NVIDIA file" },
  npu_enabled_registrations: { label: "NPU registration", short: "NPU reg" },
  cuda_enabled_registrations: { label: "NVIDIA registration", short: "NVIDIA reg" },
};

function impactBadges(impact) {
  const parts = [];
  const source = impact || {};
  for (const key of Object.keys(IMPACT_LABELS)) {
    const value = source[key];
    if (!value) continue;
    const tone = value > 0 ? "bg-success" : "bg-warning text-dark";
    parts.push(
      `<span class="badge ${tone} me-1" style="font-size:0.7rem" title="${escHtml(IMPACT_LABELS[key].label)}">${signed(value)} ${escHtml(IMPACT_LABELS[key].short)}</span>`
    );
  }
  if (!parts.length) return '<span class="text-muted small">no count change</span>';
  return parts.join("");
}

function impactSummary(impact) {
  const source = impact || {};
  const parts = [];
  for (const key of Object.keys(IMPACT_LABELS)) {
    const value = source[key];
    if (!value) continue;
    parts.push(`${signed(value)} ${IMPACT_LABELS[key].short}`);
  }
  return parts.join(", ");
}

// --- Chart.js on demand ------------------------------------------------------

function ensureChart() {
  if (window.Chart) return Promise.resolve(window.Chart);
  if (state.chartUnavailable) return Promise.reject(new Error("Chart unavailable"));
  if (!state.chartPromise) {
    state.chartPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = apiUrl("/static/vendor/chart.umd.min.js");
      script.async = true;
      script.onload = () => {
        if (window.Chart) resolve(window.Chart);
        else reject(new Error("Chart unavailable"));
      };
      script.onerror = () => reject(new Error("Chart unavailable"));
      document.head.appendChild(script);
    });
  }
  return state.chartPromise;
}

function chartFailed() {
  state.chartUnavailable = true;
  return Promise.reject(new Error("Chart unavailable"));
}

// --- overview ----------------------------------------------------------------

async function loadOverview() {
  setVisible("coverage-loading", true);
  setVisible("coverage-error", false);
  setVisible("coverage-content", false);
  state.trends = {};
  state.recent = undefined;
  recentRequested = false;
  Object.keys(TREND_REQUESTS).forEach((key) => delete TREND_REQUESTS[key]);
  try {
    const response = await fetch(apiUrl("/api/coverage/overview.json"), { cache: "no-store" });
    if (!response.ok) throw new Error("HTTP " + response.status);
    const data = await response.json();
    if (!data || typeof data !== "object" || !data.summary) {
      throw new Error("overview payload is missing its summary");
    }
    state.overview = data;
    renderOverview(data);
    setVisible("coverage-loading", false);
    setVisible("coverage-error", false);
    setVisible("coverage-content", true);
    if (Shell.setUpdatedAt) Shell.setUpdatedAt(data.generated_at);
    loadTrends(state.trendsDays);
    loadRecent();
  } catch (error) {
    state.overview = null;
    setVisible("coverage-loading", false);
    setVisible("coverage-content", false);
    setVisible("coverage-error", true);
    setText(
      "coverage-error-msg",
      "Failed to load coverage data: " + (error && error.message ? error.message : String(error))
    );
  }
}

function renderOverview(data) {
  renderHeader(data);
  renderWarnings(data);
  renderPending(data);
  renderCaveats(data);
  renderCards(data);
  renderBackendSummary(data);
  renderBackendChart(data);
  renderTiers(data);
  renderFolders(data);
  renderNpuOnly(data);
  renderExcluded(data);
  renderGap(data);
  renderDisabled(data);
  renderMethodology(data);
  setText("generated-at", "Generated " + formatStamp(data.generated_at));
}

function renderHeader(data) {
  const commit = data.source && data.source.commit ? String(data.source.commit) : "";
  const badge = byId("header-commit");
  if (badge) {
    badge.innerHTML = commit
      ? `<i class="bi bi-git"></i> <code>${escHtml(commit.slice(0, 12))}</code>`
      : '<i class="bi bi-git"></i> —';
    badge.title = commit ? `sgl-project/sglang @ ${commit}` : "source commit unavailable";
  }
  const pending = Array.isArray(data.pending) ? data.pending : [];
  const labels = {
    mapping: "Mapping pending",
    headline: "Headline pending",
    excluded: "NPU-Excluded pending",
    tiers: "Tiers pending",
    npu_tiers: "NPU tiers pending",
  };
  setHtml(
    "header-status",
    pending
      .map((item) => {
        const label = labels[item.module] || `${item.module} pending`;
        return `<span class="badge bg-warning text-dark" title="${escHtml(item.reason || "pending business confirmation")}">${escHtml(label)}</span>`;
      })
      .join("")
  );
}

function renderWarnings(data) {
  const warnings = Array.isArray(data.warnings) ? data.warnings : [];
  if (!warnings.length && !data.degraded) {
    const node = byId("coverage-warnings");
    if (node) node.classList.add("d-none");
    setHtml("coverage-warnings", "");
    return;
  }
  const node = byId("coverage-warnings");
  if (node) node.classList.remove("d-none");
  const items = warnings
    .map(
      (warning) =>
        `<li><code>${escHtml(warning.code)}</code> ${escHtml(warning.message)}</li>`
    )
    .join("");
  setHtml(
    "coverage-warnings",
    `<div class="alert alert-warning" role="status">
       <strong><i class="bi bi-exclamation-triangle"></i> Snapshot degraded.</strong>
       Some sources were partial; existing data is still shown.
       <ul class="mb-0 mt-1 small">${items || "<li>No warnings recorded.</li>"}</ul>
     </div>`
  );
}

function renderPending(data) {
  const pending = Array.isArray(data.pending) ? data.pending : [];
  const node = byId("coverage-pending");
  if (!node) return;
  if (!pending.length) {
    node.classList.add("d-none");
    node.innerHTML = "";
    return;
  }
  const labels = {
    mapping: "Matching key",
    headline: "Headline",
    excluded: "NPU-Excluded rules (NQ-18)",
    tiers: "Test tiers (NQ-19)",
    npu_tiers: "NPU tier mapping (NQ-19)",
  };
  const items = pending
    .map(
      (item) =>
        `<li><strong>${escHtml(labels[item.module] || item.module)}</strong> — ${escHtml(item.reason || "pending business confirmation")}</li>`
    )
    .join("");
  node.innerHTML = `<i class="bi bi-hourglass-split"></i>
    <strong>Pending business confirmations.</strong> Pending modules are not guessed and are shown as pending/empty, never as 0.
    <ul class="mb-0 mt-1 small">${items}</ul>`;
  node.classList.remove("d-none");
}

function renderCaveats(data) {
  const caveats = Array.isArray(data.caveats) ? data.caveats : [];
  const warnings = caveats.filter((item) => item.severity === "warning");
  const infos = caveats.filter((item) => item.severity !== "warning");
  let html = "";
  for (const item of warnings) {
    html += `<div class="alert alert-warning d-flex align-items-start gap-2 py-2 mb-2" role="note">
      <i class="bi bi-exclamation-triangle mt-1"></i>
      <div><strong>Low comparability.</strong> ${escHtml(item.message)}</div>
    </div>`;
  }
  if (infos.length) {
    html += `<div class="alert alert-light border py-2 px-3 small mb-3"><i class="bi bi-info-circle"></i> ${infos
      .map((item) => escHtml(item.message))
      .join(" ")}</div>`;
  }
  setHtml("coverage-caveats", html);
}

function renderCards(data) {
  const summary = data.summary || {};
  const headlinePending = data.rules && data.rules.headline && data.rules.headline.status === "pending";
  const coverage = summary.headline_pct;
  const coverageNode = byId("card-coverage");
  if (coverageNode) {
    coverageNode.textContent = coverage === null || coverage === undefined ? (headlinePending ? "Pending" : "—") : fmtPct(coverage);
  }
  const bar = byId("card-coverage-bar");
  if (bar) bar.style.width = (coverage === null || coverage === undefined ? 0 : Math.max(0, Math.min(100, Number(coverage)))) + "%";
  const progress = byId("card-coverage-progress");
  if (progress) {
    progress.setAttribute("aria-valuenow", coverage === null || coverage === undefined ? "0" : String(coverage));
    if (headlinePending) progress.setAttribute("aria-valuetext", "pending");
  }
  setHtml(
    "card-coverage-detail",
    `${fmtInt(summary.npu_comparable_enabled_files)} comparable / ${fmtInt(summary.cuda_enabled_files)} NVIDIA enabled files`
  );

  setText("card-npu", fmtInt(summary.npu_enabled_files));
  setHtml(
    "card-npu-detail",
    `enabled files · ${fmtInt(summary.npu_disabled_files)} disabled files`
  );
  const only = summary.npu_only_enabled_files;
  setHtml(
    "card-npu-only",
    only === null || only === undefined
      ? ""
      : `<span class="badge bg-info text-dark" title="Enabled NPU files with no enabled NVIDIA file at the same path; shown separately and counted in NPU Tests">NPU-only: ${fmtInt(only)}</span>`
  );

  setText("card-cuda", fmtInt(summary.cuda_enabled_files));
  setHtml(
    "card-cuda-detail",
    `enabled files · ${fmtInt(summary.cuda_disabled_files)} disabled files`
  );
  setHtml(
    "card-cuda-note",
    summary.cuda_enabled_files === null || summary.cuda_enabled_files === undefined
      ? ""
      : `${fmtInt(summary.npu_comparable_enabled_files)} matched by NPU path · ${fmtInt(summary.cuda_unmatched_enabled_files)} unmatched`
  );

  const disabled = Array.isArray(data.disabled_tests) ? data.disabled_tests.length : null;
  setText("card-disabled", fmtInt(disabled));
  setHtml(
    "card-disabled-note",
    `NPU ${fmtInt(summary.npu_disabled_registrations)} · NVIDIA ${fmtInt(summary.cuda_disabled_registrations)}`
  );
}

function renderBackendSummary(data) {
  // The section title is completed here (the template carries the neutral
  // "Backend" label so a shell-only config never embeds a nav-page name).
  document.querySelectorAll("[data-backend-title]").forEach((node) => {
    node.textContent = "Backend Summary";
  });
  const bs = data.backend_summary || {};
  const summary = data.summary || {};
  const order = CARD_ORDER.filter((backend) => bs[backend]).concat(
    Object.keys(bs)
      .filter((backend) => !CARD_ORDER.includes(backend))
      .sort()
  );
  const tableOrder = ["CUDA", "AMD", "NPU", "CPU"].filter((backend) => bs[backend]).concat(
    Object.keys(bs)
      .filter((backend) => !["CUDA", "AMD", "NPU", "CPU"].includes(backend))
      .sort()
  );
  const coverage = summary.headline_pct;
  const rows = tableOrder.map((backend) => {
    const row = bs[backend] || {};
    const isNpu = backend === "NPU";
    const isCuda = backend === "CUDA";
    const enabledFiles = isNpu
      ? summary.npu_enabled_files
      : isCuda
        ? summary.cuda_enabled_files
        : null;
    const disabledFiles = isNpu
      ? summary.npu_disabled_files
      : isCuda
        ? summary.cuda_disabled_files
        : null;
    const matched = isNpu || isCuda ? summary.npu_comparable_enabled_files : null;
    const unknown = isNpu ? summary.npu_unknown_suite_enabled_files : null;
    const coverageCell = isNpu
      ? coverage === null || coverage === undefined
        ? '<span class="badge bg-secondary">pending</span>'
        : `<span class="fw-semibold" title="${escHtml(`${fmtInt(summary.npu_comparable_enabled_files)} comparable / ${fmtInt(summary.cuda_enabled_files)} NVIDIA enabled files (${summary.headline_unit || "files"})`)}">${escHtml(fmtPct(coverage))}</span>`
      : '<span class="text-muted">—</span>';
    const dash = '<span class="text-muted">—</span>';
    const disabledCell = row.disabled ? fmtInt(row.disabled) : "";
    return `<tr class="${isNpu ? "table-info" : ""}">
      <td>${backendBadge(backend)}</td>
      <td class="text-end fw-bold" title="Enabled registrations">${fmtInt(row.enabled)}</td>
      <td class="text-end" title="Enabled registrations in per-commit suites">${fmtInt(row.per_commit)}</td>
      <td class="text-end" title="Enabled registrations in nightly suites">${fmtInt(row.nightly)}</td>
      <td class="text-end text-muted backend-detail-col d-none" title="Disabled registrations">${disabledCell}</td>
      <td class="text-end backend-detail-col d-none" title="Unique enabled files (headline unit)">${enabledFiles === null ? dash : fmtInt(enabledFiles)}</td>
      <td class="text-end text-muted backend-detail-col d-none" title="Unique files with at least one disabled registration">${disabledFiles === null ? dash : fmtInt(disabledFiles)}</td>
      <td class="text-end backend-detail-col d-none" title="NPU enabled files sharing a path with an NVIDIA enabled file">${matched === null ? dash : fmtInt(matched)}</td>
      <td class="text-end backend-detail-col d-none" title="Enabled empty-suite (multi-node) registrations, unknown bucket">${unknown === null ? dash : fmtInt(unknown)}</td>
      <td class="text-end">${coverageCell}</td>
    </tr>`;
  });
  setHtml("backend-summary-rows", rows.join(""));
  setBackendDetailsVisible(state.backendDetails);

  const npu = bs.NPU || {};
  const cuda = bs.CUDA || {};
  const excludedPending = data.rules && data.rules.excluded && data.rules.excluded.status === "pending";
  const pairs = [];
  if (npu.per_commit !== undefined) {
    pairs.push(`NPU Per-Commit ${fmtInt(npu.per_commit)}, Nightly ${fmtInt(npu.nightly)}`);
  }
  setHtml(
    "backend-note",
    `<strong>Why NPU Nightly &gt; Per-Commit?</strong> Backend Summary counts enabled
     <em>registrations</em> from the upstream parser, not unique files. NPU tests mostly register in
     nightly suites (${escHtml(pairs.join(" · ") || "per-commit / nightly split")}), so the two cadence
     columns differ; the same file can register for both cadences and is counted once in each column.
     The headline counts unique enabled files: NPU ${fmtInt(summary.npu_enabled_files)} vs NVIDIA
     ${fmtInt(summary.cuda_enabled_files)}. <strong>Coverage vs NVIDIA</strong> =
     NPU comparable enabled files ÷ NVIDIA enabled files
     = ${fmtInt(summary.npu_comparable_enabled_files)} ÷ ${fmtInt(summary.cuda_enabled_files)}
     = ${headlineText(summary)}${excludedPending ? ". NPU-Excluded rules are pending, so the NVIDIA denominator is <strong>not</strong> reduced and NPU Gap is not computed" : ""}.`
  );
  setHtml(
    "backend-footer",
    `<strong>Coverage vs NVIDIA</strong> = <code>NPU comparable enabled files ÷ NVIDIA enabled files × 100</code>
     (enabled-only, unique files, matching key = file path). <strong>Enabled</strong> /
     <strong>Per-Commit</strong> / <strong>Nightly</strong> are enabled registrations; <strong>Disabled</strong>
     registers are never counted as enabled. <strong>Show details</strong> adds unique enabled/disabled files,
     matched-by-path and the empty-suite unknown count. Registered counts are retained in the JSON for audit only.`
  );
}

function headlineText(summary) {
  const coverage = summary.headline_pct;
  if (coverage === null || coverage === undefined) return "pending";
  return fmtPct(coverage);
}

function setBackendDetailsVisible(visible) {
  state.backendDetails = visible;
  document.querySelectorAll(".backend-detail-col").forEach((node) => {
    node.classList.toggle("d-none", !visible);
  });
  const button = byId("backend-toggle-details");
  if (button) {
    button.textContent = visible ? "Hide details" : "Show details";
    button.setAttribute("aria-expanded", visible ? "true" : "false");
  }
}

function renderBackendChart(data) {
  const bs = data.backend_summary || {};
  const order = ["AMD", "CUDA", "NPU", "CPU"].filter((backend) => bs[backend]).concat(
    Object.keys(bs)
      .filter((backend) => !["AMD", "CUDA", "NPU", "CPU"].includes(backend))
      .sort()
  );
  renderBackendChartFromData(data, order);
}

function renderBackendChartFromData(data, order) {
  const bs = data.backend_summary || {};
  const present = order.filter((backend) => bs[backend]);
  const loading = byId("backend-chart-loading");
  const wrap = byId("backend-chart-wrap");
  const fallback = byId("backend-chart-fallback");
  if (!present.length) {
    if (loading) loading.classList.add("d-none");
    if (fallback) fallback.classList.remove("d-none");
    return;
  }
  ensureChart()
    .then((Chart) => {
      const canvas = byId("backendChart");
      if (!canvas) throw new Error("Chart unavailable");
      if (state.charts.backend) state.charts.backend.destroy();
      const labels = present.map((backend) => (backend === "CUDA" ? "NVIDIA" : backend));
      state.charts.backend = new Chart(canvas.getContext("2d"), {
        type: "bar",
        data: {
          labels,
          datasets: [
            {
              label: "Per-Commit (enabled)",
              data: present.map((backend) => (bs[backend] || {}).per_commit || 0),
              backgroundColor: "rgba(13, 110, 253, 0.8)",
              borderColor: "rgba(13, 110, 253, 1)",
              borderWidth: 1,
              stack: "tests",
            },
            {
              label: "Nightly (enabled)",
              data: present.map((backend) => (bs[backend] || {}).nightly || 0),
              backgroundColor: "rgba(13, 202, 240, 0.7)",
              borderColor: "rgba(13, 202, 240, 1)",
              borderWidth: 1,
              stack: "tests",
            },
            {
              label: "Disabled",
              data: present.map((backend) => (bs[backend] || {}).disabled || 0),
              backgroundColor: "rgba(108, 117, 125, 0.35)",
              borderColor: "rgba(108, 117, 125, 0.8)",
              borderWidth: 1,
              stack: "tests",
            },
          ],
        },
        options: {
          responsive: true,
          plugins: {
            legend: { position: "top" },
            title: { display: false },
            tooltip: {
              callbacks: {
                afterBody(items) {
                  const label = items[0] && items[0].dataset ? items[0].dataset.label : "";
                  if (label === "Disabled") return "Disabled registrations (not enabled)";
                  return "";
                },
              },
            },
          },
          scales: {
            x: { stacked: true },
            y: {
              stacked: true,
              beginAtZero: true,
              title: { display: true, text: "Registrations" },
            },
          },
        },
      });
      if (loading) loading.classList.add("d-none");
      if (wrap) wrap.classList.remove("d-none");
      if (fallback) fallback.classList.add("d-none");
    })
    .catch(() => {
      if (loading) loading.classList.add("d-none");
      if (wrap) wrap.classList.add("d-none");
      if (fallback) fallback.classList.remove("d-none");
    });
}

// --- trends ------------------------------------------------------------------

function setTrendButtons(days) {
  const btn30 = byId("cov-btn-30-days");
  const btn90 = byId("cov-btn-90-days");
  if (btn30) btn30.className = days === 30 ? "btn btn-light active" : "btn btn-outline-light";
  if (btn90) btn90.className = days === 90 ? "btn btn-light active" : "btn btn-outline-light";
  setText("coverage-trends-days-label", "Last " + days + " Days");
}

function loadTrends(days) {
  state.trendsDays = days;
  setTrendButtons(days);
  const loading = byId("coverage-trends-loading");
  const empty = byId("coverage-trends-empty");
  const wrap = byId("coverage-trends-chart-wrap");
  const summary = byId("coverage-trends-summary");
  if (state.trends[days] !== undefined) {
    if (state.trendsDays === days) renderTrends(days);
    return;
  }
  if (loading) loading.classList.remove("d-none");
  if (empty) empty.classList.add("d-none");
  if (wrap) wrap.classList.add("d-none");
  if (summary) summary.classList.add("d-none");
  if (!TREND_REQUESTS[days]) {
    TREND_REQUESTS[days] = fetch(apiUrl(`/api/coverage/trends-days-${days}.json`), { cache: "no-store" })
      .then((response) => {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      })
      .then((doc) => {
        state.trends[days] = doc && Array.isArray(doc.dates) ? doc : null;
      })
      .catch(() => {
        state.trends[days] = null;
      });
  }
  TREND_REQUESTS[days].then(() => {
    if (state.trendsDays === days) renderTrends(days);
  });
}

function trendPoints(doc) {
  if (!doc) return [];
  if (Array.isArray(doc.dates)) return doc.dates;
  if (Array.isArray(doc.trends)) return doc.trends;
  return [];
}

function renderTrends(days) {
  const loading = byId("coverage-trends-loading");
  const empty = byId("coverage-trends-empty");
  const wrap = byId("coverage-trends-chart-wrap");
  const summary = byId("coverage-trends-summary");
  if (loading) loading.classList.add("d-none");
  const doc = state.trends[days];
  const points = trendPoints(doc);
  if (!doc || !points.length) {
    if (wrap) wrap.classList.add("d-none");
    if (summary) summary.classList.add("d-none");
    if (empty) {
      empty.classList.remove("d-none");
      const history = (state.overview && state.overview.history) || {};
      const reason =
        history.enabled === false
          ? "History is disabled in this snapshot."
          : history.error
            ? "History backfill failed for this snapshot."
            : "History has not been published for this snapshot yet.";
      empty.innerHTML = `<div class="alert alert-info mb-0"><i class="bi bi-hourglass-split"></i> Coverage Trends (Last ${days} Days) is pending: ${escHtml(reason)}</div>`;
    }
    renderCoverageByDay();
    return;
  }
  const first = points[0];
  const last = points[points.length - 1];
  const dNpu = (last.npu_enabled_files || 0) - (first.npu_enabled_files || 0);
  const dCuda = (last.cuda_enabled_files || 0) - (first.cuda_enabled_files || 0);
  const covFirst = first.coverage_pct;
  const covLast = last.coverage_pct;
  if (summary) {
    summary.innerHTML =
      `<i class="bi bi-plus-circle"></i> <strong>NPU enabled files, last ${days} days:</strong> ` +
      `<span class="fs-5 fw-bold ${dNpu > 0 ? "text-success" : dNpu < 0 ? "text-danger" : "text-muted"}">${signed(dNpu)}</span> ` +
      `<span class="text-muted">(${fmtInt(first.npu_enabled_files)} → ${fmtInt(last.npu_enabled_files)} enabled, ${escHtml(first.date)} → ${escHtml(last.date)})</span>` +
      `<span class="text-muted ms-3">NVIDIA: ${signed(dCuda)} (${fmtInt(first.cuda_enabled_files)} → ${fmtInt(last.cuda_enabled_files)})</span>` +
      `<span class="text-muted ms-3">Coverage: ${escHtml(fmtPct(covFirst))} → ${escHtml(fmtPct(covLast))}</span>` +
      `<span class="text-muted ms-3 small">enabled files; registered counts are audit-only</span>`;
    summary.classList.remove("d-none");
  }
  if (empty) empty.classList.add("d-none");
  if (points.length < 2) {
    if (wrap) wrap.classList.add("d-none");
    if (empty) {
      empty.classList.remove("d-none");
      empty.innerHTML =
        '<div class="alert alert-info mb-0"><i class="bi bi-info-circle"></i> Not enough historical data for a trend line yet (at least two daily snapshots are needed).</div>';
    }
    renderCoverageByDay();
    return;
  }
  renderTrendsChart(points)
    .then(() => {
      if (wrap) wrap.classList.remove("d-none");
      if (empty) empty.classList.add("d-none");
    })
    .catch(() => {
      if (wrap) wrap.classList.add("d-none");
      if (empty) {
        empty.classList.remove("d-none");
        empty.innerHTML =
          '<div class="alert alert-light border mb-0 small"><i class="bi bi-info-circle"></i> Chart library unavailable; per-day values are listed under Coverage detail by day.</div>';
      }
    })
    .finally(() => renderCoverageByDay());
}

function renderTrendsChart(points) {
  return ensureChart().then((Chart) => {
    const canvas = byId("coverageTrendsChart");
    if (!canvas) throw new Error("Chart unavailable");
    if (state.charts.trends) state.charts.trends.destroy();
    const labels = points.map((point) => point.date);
    const coverageData = points.map((point) =>
      point.coverage_pct === null || point.coverage_pct === undefined ? null : Number(point.coverage_pct)
    );
    const npuData = points.map((point) => Number(point.npu_enabled_files || 0));
    const cudaData = points.map((point) => Number(point.cuda_enabled_files || 0));
    const onlyData = points.map((point) =>
      point.npu_only_enabled_files === null || point.npu_only_enabled_files === undefined
        ? null
        : Number(point.npu_only_enabled_files)
    );
    const deltas = (series) => series.map((value, index) => (index === 0 ? null : value - series[index - 1]));
    const npuDelta = deltas(npuData);
    const cudaDelta = deltas(cudaData);
    const maxCov = Math.max(0, ...coverageData.filter((value) => value !== null));
    const yMax =
      maxCov <= 10
        ? Math.max(0.1, Math.ceil(maxCov * 1.2 * 10) / 10)
        : Math.max(100, Math.ceil(maxCov / 10) * 10);
    state.charts.trends = new Chart(canvas.getContext("2d"), {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "NPU vs NVIDIA Coverage (%)",
            data: coverageData,
            borderColor: "rgba(0, 123, 255, 1)",
            backgroundColor: "rgba(0, 123, 255, 0.1)",
            fill: false,
            tension: 0.3,
            yAxisID: "y",
            borderWidth: 2,
            spanGaps: false,
          },
          {
            label: "NPU Enabled Files",
            data: npuData,
            borderColor: "rgba(220, 53, 69, 1)",
            backgroundColor: "rgba(220, 53, 69, 0.2)",
            fill: false,
            tension: 0.3,
            yAxisID: "y1",
            borderWidth: 2,
          },
          {
            label: "NVIDIA Enabled Files",
            data: cudaData,
            borderColor: "rgba(40, 167, 69, 1)",
            backgroundColor: "rgba(40, 167, 69, 0.2)",
            fill: false,
            tension: 0.3,
            yAxisID: "y1",
            borderWidth: 2,
          },
          {
            label: "NPU-only Enabled Files",
            data: onlyData,
            borderColor: "rgba(108, 117, 125, 1)",
            backgroundColor: "rgba(108, 117, 125, 0.15)",
            borderDash: [4, 4],
            spanGaps: false,
            fill: false,
            tension: 0.3,
            yAxisID: "y1",
            borderWidth: 1.5,
          },
        ],
      },
      options: {
        responsive: true,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { position: "top" },
          title: { display: false },
          tooltip: {
            callbacks: {
              label(context) {
                const label = context.dataset.label || "";
                const value = context.parsed.y;
                if (value === null || value === undefined) return null;
                if (context.dataset.yAxisID === "y") {
                  return `${label}: ${Number(value).toFixed(2)}%`;
                }
                const index = context.dataIndex;
                let delta = null;
                if (label === "NPU Enabled Files") delta = npuDelta[index];
                else if (label === "NVIDIA Enabled Files") delta = cudaDelta[index];
                if (delta === null || delta === undefined || delta === 0) {
                  return `${label}: ${value}`;
                }
                return `${label}: ${value} (${signed(delta)})`;
              },
            },
          },
        },
        scales: {
          y: {
            type: "linear",
            display: true,
            position: "left",
            beginAtZero: true,
            max: yMax,
            title: { display: true, text: "Coverage (%)" },
          },
          y1: {
            type: "linear",
            display: true,
            position: "right",
            beginAtZero: true,
            title: { display: true, text: "Enabled file count" },
            grid: { drawOnChartArea: false },
          },
        },
      },
    });
  });
}

// --- tiers -------------------------------------------------------------------

const TIER_META = {
  core: { label: "Core", rule: "base-* / stage-* / nightly-* / weekly-*" },
  extra: { label: "Extra", rule: "extra-* suites" },
  kernel: { label: "Kernel", rule: "kernels/ or a kernel suite token" },
  unknown: { label: "Unknown", rule: "no rule matched (e.g. mm-gen-cuda, stress)" },
  total: { label: "Total", rule: "all enabled CUDA files" },
};

function renderTiers(data) {
  const tiers = data.tiers || {};
  const cuda = tiers.cuda || {};
  const npu = tiers.npu;
  const npuPending = tiers.npu_status !== "configured" || !npu;
  const rows = [];
  for (const key of ["core", "extra", "kernel", "unknown", "total"]) {
    const info = cuda[key];
    if (!info) continue;
    const meta = TIER_META[key] || { label: key, rule: "" };
    const rowClass = key === "total" ? "fw-bold border-top" : key === "core" ? "table-light fw-bold" : "";
    const npuCell = npuPending
      ? '<span class="badge bg-secondary">pending</span>'
      : `<span title="NPU enabled files in this tier">${fmtInt((npu[key] || {}).enabled_files)}</span>`;
    const covCell =
      npuPending || info.coverage_pct === null || info.coverage_pct === undefined
        ? '<span class="badge bg-secondary">pending</span>'
        : escHtml(fmtPct(info.coverage_pct));
    rows.push(`<tr class="${rowClass}">
      <td>${escHtml(meta.label)}</td>
      <td class="small text-muted">${escHtml(meta.rule)}</td>
      <td class="text-end">${fmtInt(info.enabled_files)}</td>
      <td class="text-end">${fmtInt(info.per_commit_registrations)}</td>
      <td class="text-end">${fmtInt(info.nightly_registrations)}</td>
      <td class="text-end">${npuCell}</td>
      <td class="text-end">${covCell}</td>
    </tr>`);
  }
  setHtml("tiers-body", rows.join(""));

  const why = byId("tiers-why");
  if (why) {
    const coverage = data.summary ? data.summary.headline_pct : null;
    why.textContent = npuPending
      ? `headline ${coverage === null || coverage === undefined ? "pending" : fmtPct(coverage)} counts enabled files; per-tier coverage is pending the NPU tier mapping`
      : `headline ${coverage === null || coverage === undefined ? "pending" : fmtPct(coverage)} counts enabled files`;
  }
  const pendingNote = byId("tiers-pending-note");
  if (pendingNote) {
    if (npuPending) {
      pendingNote.classList.remove("d-none");
      pendingNote.innerHTML = `<i class="bi bi-hourglass-split"></i> <strong>NPU tier mapping is pending (NQ-19):</strong> ${escHtml(
        tiers.npu_pending_reason || "pending business confirmation"
      )}. NVIDIA/CUDA tiers use the confirmed naming rules; NPU counts and per-tier coverage are not computed (no guessed tiers).`;
    } else {
      pendingNote.classList.add("d-none");
      pendingNote.innerHTML = "";
    }
  }
  const notes = byId("tiers-notes");
  if (notes) {
    const rules = Array.isArray(cuda.rules) ? cuda.rules : [];
    const ruleItems = rules
      .map(
        (rule) =>
          `<li><code>${escHtml(rule.id)}</code> → <strong>${escHtml(rule.tier)}</strong>${rule.description ? ` — ${escHtml(rule.description)}` : ""}</li>`
      )
      .join("");
    const priority = Array.isArray(cuda.file_priority) ? cuda.file_priority.join(" > ") : "";
    notes.innerHTML = `<strong>CUDA tier rules (v${escHtml(cuda.version === null || cuda.version === undefined ? "—" : cuda.version)}, ${escHtml(cuda.source || "")}):</strong>
      <ul class="mb-1 mt-1">${ruleItems || "<li>No rules configured.</li>"}</ul>
      A file registered in several tiers is assigned to the highest-priority tier (${escHtml(priority) || "—"}) so tier file counts reconcile with the CUDA enabled total; registration splits follow each suite. Cadence is derived from suite names (nightly-* / weekly-* = nightly). Unmapped: ${fmtInt(
        cuda.unmapped ? cuda.unmapped.files : null
      )} files (${escHtml((cuda.unmapped || {}).note || "")}). NPU tier mapping: ${npuPending ? "pending" : "configured"}.`;
  }
  setTierDetailsVisible(state.tierDetails);
}

function setTierDetailsVisible(visible) {
  state.tierDetails = visible;
  const notes = byId("tiers-notes");
  if (notes) notes.classList.toggle("d-none", !visible);
  const button = byId("tiers-toggle-details");
  if (button) {
    button.textContent = visible ? "Hide details" : "Show details";
    button.setAttribute("aria-expanded", visible ? "true" : "false");
  }
}

// --- folders -----------------------------------------------------------------

function renderFolders(data) {
  const fs = data.folder_summary || {};
  const tbf = data.tests_by_folder || {};
  const folders = Object.keys(fs).sort();
  setHtml(
    "folder-summary-rows",
    folders
      .map((folder) => {
        const row = fs[folder] || {};
        const cell = (value) => (value ? fmtInt(value) : "");
        return `<tr data-folder-name="${escHtml(folder)}">
          <td><code>${escHtml(folder)}/</code></td>
          <td class="text-end">${cell(row.CUDA)}</td>
          <td class="text-end">${cell(row.AMD)}</td>
          <td class="text-end">${cell(row.NPU)}</td>
          <td class="text-end">${cell(row.CPU)}</td>
          <td class="text-end fw-bold">${fmtInt(row.total)}</td>
        </tr>`;
      })
      .join("")
  );
  renderFolderChart(fs);
  renderTestsByFolder(tbf);
}

function renderFolderChart(fs) {
  const wrap = byId("folder-chart-wrap");
  const fallback = byId("folder-chart-fallback");
  const folders = Object.keys(fs)
    .map((name) => ({ name, total: fs[name].total || 0, row: fs[name] }))
    .sort((a, b) => b.total - a.total || a.name.localeCompare(b.name))
    .slice(0, 12);
  if (!folders.length) {
    if (wrap) wrap.classList.add("d-none");
    if (fallback) {
      fallback.classList.remove("d-none");
      fallback.textContent = "No folder data.";
    }
    return;
  }
  ensureChart()
    .then((Chart) => {
      const canvas = byId("folderChart");
      if (!canvas) throw new Error("Chart unavailable");
      if (state.charts.folder) state.charts.folder.destroy();
      state.charts.folder = new Chart(canvas.getContext("2d"), {
        type: "bar",
        data: {
          labels: folders.map((folder) => folder.name),
          datasets: [
            {
              label: "CUDA",
              data: folders.map((folder) => folder.row.CUDA || 0),
              backgroundColor: "rgba(40, 167, 69, 0.85)",
            },
            {
              label: "AMD",
              data: folders.map((folder) => folder.row.AMD || 0),
              backgroundColor: "rgba(220, 53, 69, 0.85)",
            },
            {
              label: "NPU",
              data: folders.map((folder) => folder.row.NPU || 0),
              backgroundColor: "rgba(13, 202, 240, 0.85)",
            },
            {
              label: "CPU",
              data: folders.map((folder) => folder.row.CPU || 0),
              backgroundColor: "rgba(108, 117, 125, 0.85)",
            },
          ],
        },
        options: {
          indexAxis: "y",
          responsive: true,
          plugins: {
            legend: { position: "top" },
            tooltip: { mode: "index", intersect: false },
          },
          scales: { x: { stacked: true, beginAtZero: true }, y: { stacked: true } },
        },
      });
      if (wrap) wrap.classList.remove("d-none");
      if (fallback) fallback.classList.add("d-none");
    })
    .catch(() => {
      if (wrap) wrap.classList.add("d-none");
      if (fallback) fallback.classList.remove("d-none");
    });
}

function renderTestsByFolder(tbf) {
  const root = byId("tests-by-folder");
  if (!root) return;
  const commit = sourceCommit();
  const folders = Object.keys(tbf).sort();
  const backendOrder = ["CUDA", "AMD", "NPU", "CPU"];
  const html = folders
    .map((folder, index) => {
      const entry = tbf[folder] || {};
      const backends = entry.backends || {};
      const present = backendOrder
        .filter((backend) => backends[backend])
        .concat(
          Object.keys(backends)
            .filter((backend) => !backendOrder.includes(backend))
            .sort()
        );
      const collapseId = `folder-${index}`;
      const chips = present
        .map(
          (backend) =>
            `${backendBadge(backend)}<small class="text-muted ms-1">${(backends[backend] || []).length}</small>`
        )
        .join(" &nbsp; ");
      const sections = present
        .map((backend) => {
          const tests = backends[backend] || [];
          const rows = tests
            .map((test) => {
              const est =
                test.est_time === null || test.est_time === undefined
                  ? "—"
                  : Number(test.est_time) > 0
                    ? `${Number(test.est_time).toFixed(0)}s`
                    : "—";
              const notes = [];
              if (test.manual) notes.push('<span class="badge bg-secondary">manual</span>');
              if (test.path && test.path.includes("multimodal_gen")) {
                notes.push('<span class="badge bg-info text-dark">mm_gen</span>');
              }
              return `<tr>
                <td>${fileLink(test.path, commit)}</td>
                <td>${suiteCell(test.suite, test.manual, test.suite === "")}</td>
                <td class="text-end small">${escHtml(est)}</td>
                <td>${testStatusBadge(test.status)}</td>
                <td>${notes.join(" ") || '<span class="text-muted">—</span>'}</td>
              </tr>`;
            })
            .join("");
          return `<div class="ms-3 ms-md-4 mt-2">
            <strong>${backendBadge(backend)} <span class="text-muted small">${tests.length} tests</span></strong>
            <div class="table-responsive">
              <table class="table table-sm table-borderless mb-0 mt-1" style="font-size: 0.8rem;">
                <thead class="table-light"><tr><th>File</th><th>Suite</th><th class="text-end">Est.</th><th>Status</th><th>Notes</th></tr></thead>
                <tbody>${rows}</tbody>
              </table>
            </div>
          </div>`;
        })
        .join("");
      return `<div data-folder-name="${escHtml(folder)}" class="border-bottom folder-group">
        <a class="d-flex justify-content-between align-items-center px-3 py-2 text-decoration-none text-body flex-wrap gap-1" data-bs-toggle="collapse" href="#${collapseId}" role="button" aria-expanded="false" aria-controls="${collapseId}">
          <div>
            <strong><code>${escHtml(folder)}/</code></strong>
            <span class="text-muted small ms-2">${fmtInt(entry.total)} tests</span>
          </div>
          <div>${chips}</div>
        </a>
        <div class="collapse" id="${collapseId}">
          <div class="px-3 py-2 bg-light">${sections || '<span class="text-muted small">No tests.</span>'}</div>
        </div>
      </div>`;
    })
    .join("");
  root.innerHTML = html || '<div class="text-center text-muted py-3">No tests in this snapshot.</div>';
  applyFolderFilter();
}

function applyFolderFilter() {
  const input = byId("folder-filter");
  const query = input ? input.value.trim().toLowerCase() : "";
  let visible = 0;
  document.querySelectorAll("#tests-by-folder [data-folder-name]").forEach((node) => {
    const name = (node.getAttribute("data-folder-name") || "").toLowerCase();
    const show = !query || name.includes(query);
    node.classList.toggle("d-none", !show);
    if (show) visible += 1;
  });
  const empty = byId("folder-empty");
  if (empty) empty.classList.toggle("d-none", visible > 0);
}

// --- NPU-only / excluded / gap ----------------------------------------------

function collapsibleGroup(id, label, count, tableHtml) {
  return `<div class="border rounded mb-2">
    <button type="button" class="btn btn-sm w-100 text-start d-flex justify-content-between align-items-center px-2 py-1 fw-semibold collapsed" data-bs-toggle="collapse" data-bs-target="#${id}" aria-expanded="false" aria-controls="${id}">
      <span>${escHtml(label)} <span class="badge bg-secondary ms-1">${fmtInt(count)}</span></span>
      <i class="bi bi-chevron-down"></i>
    </button>
    <div id="${id}" class="collapse">
      <div class="table-responsive" style="max-height: 320px; overflow-y: auto;">${tableHtml}</div>
    </div>
  </div>`;
}

function renderNpuOnly(data) {
  const node = data.npu_only;
  const count = byId("npu-only-count");
  const note = byId("npu-only-note");
  const body = byId("npu-only-body");
  if (!node) {
    if (count) count.textContent = "pending";
    if (note) note.textContent = "NPU-only counts are pending the matching rule.";
    if (body) body.innerHTML = "";
    return;
  }
  const files = node.enabled_files;
  if (count) count.textContent = fmtInt(files);
  if (note) {
    note.textContent =
      `These ${fmtInt(files)} enabled NPU files (${fmtInt(node.enabled_registrations)} enabled registrations) ` +
      "are counted in NPU Tests but add nothing to the file-path headline, because no enabled NVIDIA/CUDA file exists at the same path. " +
      "They are shown separately so the low comparability of the file-path matching key is not misread as overall NPU coverage.";
  }
  const items = Array.isArray(node.items) ? node.items : [];
  if (!items.length) {
    if (body) body.innerHTML = '<div class="text-muted small py-2">No NPU-only enabled files.</div>';
    return;
  }
  const groups = new Map();
  for (const item of items) {
    const key = item.folder || "root";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(item);
  }
  const ordered = [...groups.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
  const commit = sourceCommit();
  const html = ordered
    .map(([folder, entries], index) => {
      const rows = entries
        .map((item) => {
          const notes = [];
          if (item.manual) notes.push('<span class="badge bg-secondary">manual</span>');
          if (item.mm_gen) notes.push('<span class="badge bg-info text-dark">mm_gen</span>');
          if (item.registrations > 1) {
            notes.push(`<span class="badge bg-light text-dark border">${fmtInt(item.registrations)} registrations</span>`);
          }
          return `<tr>
            <td>${fileLink(item.path, commit)}</td>
            <td>${suiteCell(item.suite, item.manual, item.suite === "")}</td>
            <td>${testStatusBadge(item.status)}</td>
            <td>${notes.join(" ") || '<span class="text-muted">—</span>'}</td>
          </tr>`;
        })
        .join("");
      const table = `<table class="table table-sm table-striped mb-0" style="font-size:0.8rem;">
        <thead class="table-info"><tr><th>File</th><th>Suite</th><th>Status</th><th>Notes</th></tr></thead>
        <tbody>${rows}</tbody></table>`;
      return collapsibleGroup(`npu-only-grp-${index}`, `${folder}/`, entries.length, table);
    })
    .join("");
  if (body) body.innerHTML = html;
}

function renderExcluded(data) {
  const records = data.npu_excluded;
  const count = byId("npu-excluded-count");
  const body = byId("npu-excluded-body");
  const pending = data.rules && data.rules.excluded ? data.rules.excluded.status === "pending" : false;
  if (!Array.isArray(records)) {
    if (count) count.textContent = "pending";
    if (body) {
      body.innerHTML = `<div class="alert alert-warning mb-0">
        <i class="bi bi-hourglass-split"></i> <strong>NPU-Excluded rules are pending business confirmation (NQ-18).</strong>
        The list is not guessed and this panel shows pending rather than 0.
        ${escHtml((data.rules && data.rules.excluded && data.rules.excluded.pending_reason) || "")}
        <div class="small mt-1">Because the excluded set is unknown, the headline NVIDIA denominator is <strong>not</strong> reduced and NPU Gap is not computed. When rules are configured, excluded NVIDIA files leave the comparable set and gap records are the remaining comparable NVIDIA enabled files without an NPU enabled file.</div>
      </div>`;
    }
    return;
  }
  if (count) count.textContent = fmtInt(records.length);
  if (!records.length) {
    if (body) body.innerHTML = '<div class="alert alert-light border mb-0 small">NPU-Excluded is configured, but no NVIDIA enabled file matched a rule in this snapshot.</div>';
    return;
  }
  const commit = sourceCommit();
  const groups = new Map();
  for (const record of records) {
    const key = `${record.rule_id || "rule"} — ${record.reason || ""}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(record);
  }
  const html = [...groups.entries()]
    .map(([label, entries], index) => {
      const rows = entries
        .map(
          (record) => `<tr>
            <td>${fileLink(record.path, commit)}</td>
            <td class="text-muted small">${escHtml(record.folder)}</td>
            <td class="text-muted small">${suiteCell(record.suite, false, record.suite === "")}</td>
            <td><small>${escHtml(record.reason)}</small></td>
            <td><small><code>${escHtml(record.rule_id)}</code> (${escHtml(record.rule_source)})</small></td>
          </tr>`
        )
        .join("");
      const table = `<table class="table table-sm table-striped mb-0" style="font-size:0.8rem;">
        <thead class="table-warning"><tr><th>File</th><th>Folder</th><th>Suite</th><th>Reason</th><th>Rule</th></tr></thead>
        <tbody>${rows}</tbody></table>`;
      return collapsibleGroup(`excl-grp-${index}`, label, entries.length, table);
    })
    .join("");
  if (body) body.innerHTML = html;
}

const GAP_TIER_LABELS = {
  core: "Core — base/stage/nightly",
  extra: "Extra — extra-* suites",
  kernel: "Kernel — JIT / sgl-kernel",
  unknown: "Unknown — no tier rule",
};

function renderGap(data) {
  const records = data.npu_gap;
  const count = byId("npu-gap-count");
  const body = byId("npu-gap-body");
  if (!Array.isArray(records)) {
    if (count) count.textContent = "pending";
    if (body) {
      body.innerHTML = `<div class="alert alert-warning mb-0">
        <i class="bi bi-hourglass-split"></i> <strong>NVIDIA Tests Not Run on NPU (NPU Gap) is pending.</strong>
        Gap records are the comparable NVIDIA enabled files with no NPU enabled file at the same path, computed only after NPU-Excluded rules are confirmed (NQ-18). This panel shows pending rather than 0, so the headline's unmatched count is not misread as a gap.
        <div class="small mt-1">While pending, the headline denominator includes every NVIDIA enabled file; see the low-comparability note above for how few NPU files share a CUDA path.</div>
      </div>`;
    }
    return;
  }
  if (count) count.textContent = fmtInt(records.length);
  if (!records.length) {
    if (body) body.innerHTML = '<div class="alert alert-light border mb-0 small">No unmatched comparable NVIDIA enabled tests in this snapshot.</div>';
    return;
  }
  const commit = sourceCommit();
  const groups = new Map();
  for (const record of records) {
    const key = record.tier || "unknown";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(record);
  }
  const html = ["core", "extra", "kernel", "unknown"]
    .filter((tier) => groups.has(tier))
    .map((tier, index) => {
      const entries = groups.get(tier).slice().sort((a, b) => a.path.localeCompare(b.path));
      const rows = entries
        .map(
          (record) => `<tr>
            <td>${fileLink(record.path, commit)}</td>
            <td class="text-muted small">${escHtml(record.folder)}</td>
            <td class="text-muted small">${suiteCell(record.suite, false, record.suite === "")}</td>
            <td class="small">${record.nightly ? "nightly" : "per-commit"}</td>
          </tr>`
        )
        .join("");
      const table = `<table class="table table-sm table-striped mb-0" style="font-size:0.8rem;">
        <thead class="table-danger"><tr><th>File</th><th>Folder</th><th>NVIDIA suite</th><th>Cadence</th></tr></thead>
        <tbody>${rows}</tbody></table>`;
      return collapsibleGroup(`gap-grp-${index}`, GAP_TIER_LABELS[tier] || tier, entries.length, table);
    })
    .join("");
  if (body) body.innerHTML = html;
}

// --- disabled tests ----------------------------------------------------------

function renderDisabled(data) {
  const records = Array.isArray(data.disabled_tests) ? data.disabled_tests : [];
  const commit = sourceCommit();
  setText("disabled-count", fmtInt(records.length));
  const rows = records.map((record) => {
    const search = [record.path, record.folder, record.backend, record.suite, record.reason]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    return `<tr data-disabled-search="${escHtml(search)}">
      <td>${fileLink(record.path, commit)}</td>
      <td class="text-muted small">${escHtml(record.folder)}</td>
      <td>${backendBadge(record.backend)}</td>
      <td class="text-muted small">${escHtml(record.suite === "" ? "(empty suite)" : record.suite)}</td>
      <td><small>${escHtml(record.reason)}</small></td>
    </tr>`;
  });
  setHtml("disabled-rows", rows.join(""));
  applyDisabledFilter();
}

function applyDisabledFilter() {
  const input = byId("disabled-filter");
  const query = input ? input.value.trim().toLowerCase() : "";
  let visible = 0;
  document.querySelectorAll("#disabled-rows tr").forEach((row) => {
    const haystack = (row.getAttribute("data-disabled-search") || "").toLowerCase();
    const show = !query || haystack.includes(query);
    row.classList.toggle("d-none", !show);
    if (show) visible += 1;
  });
  const empty = byId("disabled-empty");
  if (empty) empty.classList.toggle("d-none", visible > 0);
}

// --- coverage detail by day --------------------------------------------------

function setDetailButtons(days) {
  const btn7 = byId("cbd-btn-7");
  const btn30 = byId("cbd-btn-30");
  if (btn7) btn7.className = days === 7 ? "btn btn-light active" : "btn btn-outline-light";
  if (btn30) btn30.className = days === 30 ? "btn btn-light active" : "btn btn-outline-light";
  document.querySelectorAll("[data-test-days]").forEach((button) => {
    button.classList.toggle("active", Number(button.dataset.testDays) === days);
  });
}

function setDetailWindow(days) {
  state.detailDays = days;
  state.recentDays = days;
  setDetailButtons(days);
  renderRecent();
  renderCoverageByDay();
}

function trendWindowEnd() {
  const history = (state.overview && state.overview.history) || {};
  if (history.window && history.window.end) return history.window.end;
  const trend = state.trends[30];
  const points = trendPoints(trend);
  if (points.length) return points[points.length - 1].date;
  return "";
}

function renderCoverageByDay() {
  const loading = byId("coverage-by-day-loading");
  const content = byId("coverage-by-day-content");
  if (!content) return;
  if (state.trends[30] === undefined || state.recent === undefined) return;
  if (loading) loading.classList.add("d-none");
  content.classList.remove("d-none");
  const doc = state.trends[30];
  const points = trendPoints(doc);
  if (!doc || !points.length) {
    content.innerHTML =
      '<div class="alert alert-info m-3 mb-0"><i class="bi bi-hourglass-split"></i> Coverage history is not available in this snapshot yet. The per-day detail appears once 30-day trends are published.</div>';
    return;
  }
  const end = trendWindowEnd();
  const windowDays = state.detailDays;
  const cutoff = addDays(end, -(windowDays - 1));
  const sorted = points.slice().sort((a, b) => a.date.localeCompare(b.date));
  const info = {};
  sorted.forEach((point, index) => {
    const previous = index > 0 ? sorted[index - 1] : null;
    const coverage =
      point.coverage_pct === null || point.coverage_pct === undefined ? null : Number(point.coverage_pct);
    const prevCoverage =
      previous && previous.coverage_pct !== null && previous.coverage_pct !== undefined
        ? Number(previous.coverage_pct)
        : null;
    info[point.date] = {
      coverage,
      npu: Number(point.npu_enabled_files || 0),
      cuda: Number(point.cuda_enabled_files || 0),
      dCoverage: previous && coverage !== null && prevCoverage !== null ? Math.round((coverage - prevCoverage) * 100) / 100 : null,
      dNpu: previous ? Number(point.npu_enabled_files || 0) - Number(previous.npu_enabled_files || 0) : null,
      dCuda: previous ? Number(point.cuda_enabled_files || 0) - Number(previous.cuda_enabled_files || 0) : null,
    };
  });
  const recentDoc = state.recent;
  const changes = recentDoc && Array.isArray(recentDoc.changes) ? recentDoc.changes : [];
  const changesByDay = {};
  for (const change of changes) {
    (changesByDay[change.date] = changesByDay[change.date] || []).push(change);
  }
  const days = new Set();
  for (const point of sorted) {
    if (!cutoff || point.date >= cutoff) days.add(point.date);
  }
  for (const day of Object.keys(changesByDay)) {
    if ((!cutoff || day >= cutoff) && day <= end) days.add(day);
  }
  const dayList = [...days].sort().reverse();
  if (!dayList.length) {
    content.innerHTML = '<div class="text-center text-muted py-3">No data for this period yet.</div>';
    return;
  }
  const commit = sourceCommit();
  let html = '<div class="table-responsive"><table class="table table-sm mb-0 align-middle coverage-day-table" style="font-size:0.85rem;">';
  html += `<thead class="table-light"><tr>
    <th style="width: 8.5rem;">Day</th>
    <th class="text-end">Coverage</th>
    <th class="text-end">NPU enabled</th>
    <th class="text-end">NVIDIA enabled</th>
    <th class="text-end">Net enabled change</th>
    <th style="width: 9rem;">Changes</th>
  </tr></thead><tbody>`;
  for (const day of dayList) {
    const entry = info[day];
    const dayChanges = changesByDay[day] || [];
    let netEnabled = null;
    if (recentDoc && Array.isArray(recentDoc.changes)) {
      netEnabled = 0;
      for (const change of dayChanges) {
        const impact = change.coverage_impact || {};
        netEnabled += Number(impact.npu_enabled_files || 0) + Number(impact.cuda_enabled_files || 0);
      }
    }
    const coverageCell = entry
      ? `<span class="fw-semibold">${escHtml(fmtPct(entry.coverage))}</span> ${deltaSpan(entry.dCoverage, { suffix: "%", digits: 2 })}`
      : '<span class="text-muted">—</span>';
    const npuCell = entry
      ? `${fmtInt(entry.npu)} ${deltaSpan(entry.dNpu, {})}`
      : '<span class="text-muted">—</span>';
    const cudaCell = entry
      ? `${fmtInt(entry.cuda)} ${deltaSpan(entry.dCuda, {})}`
      : '<span class="text-muted">—</span>';
    const netCell =
      netEnabled === null
        ? '<span class="text-muted">—</span>'
        : netEnabled === 0
          ? '<span class="text-muted">±0</span>'
          : `<span class="${netEnabled > 0 ? "text-success" : "text-danger"} fw-semibold">${signed(netEnabled)}</span>`;
    const changeCount = dayChanges.length;
    const toggle =
      changeCount > 0
        ? `<button type="button" class="btn btn-sm btn-outline-secondary py-0" data-day-toggle="${escHtml(day)}" aria-expanded="${state.dayOpen[day] ? "true" : "false"}">${changeCount} change${changeCount === 1 ? "" : "s"} <i class="bi bi-chevron-${state.dayOpen[day] ? "up" : "down"}"></i></button>`
        : '<span class="text-muted small">0</span>';
    html += `<tr class="cbd-day" data-day="${escHtml(day)}">
      <td><span class="text-muted">${escHtml(day)}</span></td>
      <td class="text-end">${coverageCell}</td>
      <td class="text-end">${npuCell}</td>
      <td class="text-end">${cudaCell}</td>
      <td class="text-end">${netCell}</td>
      <td class="text-end">${toggle}</td>
    </tr>`;
    for (const change of dayChanges) {
      const ref = change.status === "removed" && change.parent_sha ? change.parent_sha : change.commit || commit;
      html += `<tr class="cbd-detail ${state.dayOpen[day] ? "" : "d-none"}" data-day-detail="${escHtml(day)}">
        <td colspan="6" class="ps-4 small">
          ${changeStatusBadge(change.status, change.has_new_registration)}
          ${platformBadge(change.platform)}
          ${fileLink(change.path, ref)}
          <span class="text-muted ms-1">${escHtml(change.commit_msg || "")}</span>
          <span class="ms-1">${impactBadges(change.coverage_impact)}</span>
        </td>
      </tr>`;
    }
  }
  html += "</tbody></table></div>";
  content.innerHTML = html;
}

function toggleDay(day) {
  state.dayOpen[day] = !state.dayOpen[day];
  const open = state.dayOpen[day];
  document.querySelectorAll(`[data-day-detail="${day}"]`).forEach((row) => {
    row.classList.toggle("d-none", !open);
  });
  const button = document.querySelector(`[data-day-toggle="${day}"]`);
  if (button) {
    button.setAttribute("aria-expanded", open ? "true" : "false");
    const icon = button.querySelector("i");
    if (icon) icon.className = `bi bi-chevron-${open ? "up" : "down"}`;
  }
}

// --- recently added ----------------------------------------------------------

function loadRecent() {
  if (recentRequested) return;
  recentRequested = true;
  state.recent = undefined;
  setVisible("recent-tests-loading", true);
  setVisible("recent-tests-content", false);
  fetch(apiUrl("/api/coverage/recently-added.json"), { cache: "no-store" })
    .then((response) => {
      if (!response.ok) throw new Error("HTTP " + response.status);
      return response.json();
    })
    .then((doc) => {
      state.recent = doc && Array.isArray(doc.changes) ? doc : null;
    })
    .catch(() => {
      state.recent = null;
    })
    .then(() => {
      renderRecent();
      renderCoverageByDay();
    });
}

function renderRecent() {
  const loading = byId("recent-tests-loading");
  const content = byId("recent-tests-content");
  if (!content) return;
  if (state.recent === undefined) return; // still loading
  if (loading) loading.classList.add("d-none");
  content.classList.remove("d-none");
  const doc = state.recent;
  if (!doc) {
    setText("recent-test-count", "pending");
    content.innerHTML =
      '<div class="alert alert-info m-3 mb-0"><i class="bi bi-hourglass-split"></i> Recently Added Tests is pending: the recent-changes history file is not available in this snapshot yet.</div>';
    return;
  }
  const end = (doc.window && doc.window.end) || trendWindowEnd();
  const cutoff = addDays(end, -(state.recentDays - 1));
  const toggle = byId("showModifiedToggle");
  const showModified = !!(toggle && toggle.checked);
  const allChanges = Array.isArray(doc.changes) ? doc.changes : [];
  const changes = allChanges.filter((change) => {
    if (cutoff && change.date < cutoff) return false;
    if (showModified) return true;
    return change.status !== "modified" || change.has_new_registration;
  });
  setText("recent-test-count", `${changes.length} file${changes.length === 1 ? "" : "s"}`);
  if (!changes.length) {
    content.innerHTML = `<div class="text-center text-muted py-3">No matching test file changes in the last ${state.recentDays} days.</div>`;
    return;
  }
  const groups = new Map();
  for (const change of changes) {
    const key = change.commit || change.pr || change.date;
    if (!groups.has(key)) {
      groups.set(key, {
        commit: change.commit,
        pr: change.pr,
        pr_url: change.pr_url,
        date: change.date,
        author: change.author,
        commit_msg: change.commit_msg || "",
        files: [],
      });
    }
    const group = groups.get(key);
    group.files.push(change);
    if (change.date > group.date) group.date = change.date;
  }
  const ordered = [...groups.values()].sort(
    (a, b) => b.date.localeCompare(a.date) || String(b.commit).localeCompare(String(a.commit))
  );
  let html = '<div class="table-responsive" style="max-height: 560px; overflow-y: auto;"><table class="table table-sm table-wrap mb-0 recent-table" style="font-size:0.85rem;">';
  html += `<thead class="table-light sticky-top"><tr>
    <th>File</th><th>Status</th><th>Platform</th><th>Coverage Impact</th><th>Kind</th>
  </tr></thead><tbody>`;
  for (const group of ordered) {
    const prUrl = safeHttpUrl(group.pr_url);
    const prLink =
      group.pr !== null && group.pr !== undefined
        ? prUrl
          ? `<a href="${escHtml(prUrl)}" target="_blank" rel="noopener" class="fw-bold">#${escHtml(group.pr)}</a>`
          : `<span class="fw-bold">#${escHtml(group.pr)}</span>`
        : "";
    const title = String(group.commit_msg || "").replace(/\s*\(#\d+\)\s*$/, "").trim();
    const author = String(group.author || "");
    const authorLink = /^[A-Za-z0-9-]+$/.test(author)
      ? `<a href="https://github.com/${encodeURIComponent(author)}" target="_blank" rel="noopener">${escHtml(author)}</a>`
      : escHtml(author);
    const aggregate = {};
    for (const file of group.files) {
      const impact = file.coverage_impact || {};
      for (const key of Object.keys(impact)) {
        aggregate[key] = (aggregate[key] || 0) + Number(impact[key] || 0);
      }
    }
    const net = impactSummary(aggregate);
    html += `<tr class="table-light">
      <td colspan="5">
        <span class="text-muted">${escHtml(group.date)}</span>
        ${prLink}
        <span class="ms-1">${escHtml(title)}</span>
        <span class="text-muted ms-2">by ${authorLink}</span>
        <span class="badge bg-secondary ms-1">${group.files.length} file${group.files.length === 1 ? "" : "s"}</span>
        ${net ? `<span class="ms-2 small text-muted" title="Net change to dashboard counts">net: ${escHtml(net)}</span>` : ""}
      </td>
    </tr>`;
    for (const file of group.files) {
      const ref = file.status === "removed" && file.parent_sha ? file.parent_sha : file.commit || sourceCommit();
      html += `<tr>
        <td class="ps-3">${fileLink(file.path, ref)}</td>
        <td>${changeStatusBadge(file.status, file.has_new_registration)}</td>
        <td>${platformBadge(file.platform)}</td>
        <td>${impactBadges(file.coverage_impact)}</td>
        <td>${file.kind === "mm_gen" ? '<span class="badge bg-info text-dark">mm_gen</span>' : '<span class="text-muted small">registered</span>'}</td>
      </tr>`;
    }
  }
  html += "</tbody></table></div>";
  content.innerHTML = html;
}

// --- methodology -------------------------------------------------------------

function renderMethodology(data) {
  const rules = data.rules || {};
  const sourceConfig = data.source_config || {};
  const commit = data.source && data.source.commit ? String(data.source.commit) : "—";
  setText("method-source-commit", commit);
  setText("method-parser-version", sourceConfig.parser_version || "—");
  setText("method-generated", formatStamp(data.generated_at));

  const statusBadge = (status) =>
    status === "configured"
      ? '<span class="badge bg-success">configured</span>'
      : '<span class="badge bg-warning text-dark">pending</span>';
  const mapping = rules.mapping || {};
  const headline = rules.headline || {};
  const excluded = rules.excluded || {};
  const tiers = rules.tiers || {};
  const items = [];
  items.push(
    `<li><strong>Matching key</strong> ${statusBadge(mapping.status)} — <code>${escHtml(mapping.key || "file_path")}</code> (v${escHtml(mapping.version === null || mapping.version === undefined ? "—" : mapping.version)}${mapping.source ? `; ${escHtml(mapping.source)}` : ""})</li>`
  );
  items.push(
    `<li><strong>Headline</strong> ${statusBadge(headline.status)} — metric <code>${escHtml(headline.metric || "enabled")}</code>, unit <code>${escHtml(headline.unit || "files")}</code>; formula <code>${escHtml(headline.formula || "npu_comparable_enabled_files / cuda_enabled_files * 100")}</code></li>`
  );
  items.push(
    `<li><strong>NPU-Excluded</strong> ${statusBadge(excluded.status)} — ${escHtml(excluded.pending_reason || "configured")}${excluded.version ? ` (v${escHtml(excluded.version)})` : ""}${excluded.config_source ? `; source: ${escHtml(excluded.config_source)}` : ""}</li>`
  );
  items.push(
    `<li><strong>Test tiers</strong> ${statusBadge(tiers.status)} — CUDA naming rules ${statusBadge(tiers.cuda_status)} (v${escHtml(tiers.version === null || tiers.version === undefined ? "—" : tiers.version)}); NPU mapping ${statusBadge(tiers.npu_status)}${tiers.pending_reason ? ` — ${escHtml(tiers.pending_reason)}` : ""}</li>`
  );
  const special = data.special_items || {};
  items.push(
    `<li><strong>Special items (NQ-16)</strong> — multimodal_gen ${special.multimodal_gen && special.multimodal_gen.included ? "included" : "excluded"}; full-* included and marked <code>${escHtml((special.full_suites && special.full_suites.label) || "manual")}</code>; empty-suite multi-node = <code>unknown</code> (not in headline/gap); workflow matrices ${special.workflow_matrix_parsing ? "parsed" : "not parsed (v1)"}</li>`
  );
  setHtml("methodology-rules", items.join(""));

  const history = data.history || {};
  const methodNode = byId("method-history");
  if (methodNode) {
    if (history.enabled === false) {
      methodNode.innerHTML = `History: <strong>disabled/pending</strong>${history.reason ? ` — ${escHtml(history.reason)}` : ""}. Trends, detail-by-day and Recently Added show pending states.`;
    } else if (history.error) {
      methodNode.innerHTML = `History: <strong>backfill failed</strong> — ${escHtml(history.error)}. No synthetic history is shown.`;
    } else if (history.window) {
      const blobs = history.blobs || {};
      const trendWindows = history.trends || {};
      const parts = Object.keys(trendWindows)
        .sort((a, b) => Number(a) - Number(b))
        .map((days) => `${days}d: ${trendWindows[days].points} points${trendWindows[days].complete ? "" : " (incomplete)"}`);
      methodNode.innerHTML =
        `History backfill: <strong>${history.complete ? "complete" : "incomplete"}</strong> for ` +
        `${escHtml(history.window.start)} → ${escHtml(history.window.end)} (${escHtml(history.timezone)}); ` +
        `${fmtInt(history.commits_in_window)} commits in window, ${fmtInt(history.test_file_events)} test-file events, ` +
        `${fmtInt(blobs.needed)} blobs (${fmtInt(blobs.parsed)} parsed, ${fmtInt(blobs.unavailable)} unavailable, ${fmtInt(blobs.parse_errors)} parse errors). ` +
        `Trend points — ${escHtml(parts.join(", ") || "none")}. Recently Added: ${fmtInt((history.recently_added || {}).items)} changes over ${escHtml((history.recently_added || {}).days)} days.`;
    } else {
      methodNode.textContent = "History metadata is not available in this snapshot.";
    }
  }
}

// --- events + boot -----------------------------------------------------------

function bindEvents() {
  const refresh = byId("coverage-refresh");
  if (refresh) refresh.addEventListener("click", () => window.location.reload());
  const retry = byId("coverage-retry");
  if (retry) retry.addEventListener("click", () => loadOverview());
  const backendToggle = byId("backend-toggle-details");
  if (backendToggle) {
    backendToggle.addEventListener("click", () => setBackendDetailsVisible(!state.backendDetails));
  }
  const tiersToggle = byId("tiers-toggle-details");
  if (tiersToggle) {
    tiersToggle.addEventListener("click", () => setTierDetailsVisible(!state.tierDetails));
  }
  const folderFilter = byId("folder-filter");
  if (folderFilter) folderFilter.addEventListener("input", applyFolderFilter);
  const disabledFilter = byId("disabled-filter");
  if (disabledFilter) disabledFilter.addEventListener("input", applyDisabledFilter);
  const btn30 = byId("cov-btn-30-days");
  if (btn30) btn30.addEventListener("click", () => loadTrends(30));
  const btn90 = byId("cov-btn-90-days");
  if (btn90) btn90.addEventListener("click", () => loadTrends(90));
  const cbd7 = byId("cbd-btn-7");
  if (cbd7) cbd7.addEventListener("click", () => setDetailWindow(7));
  const cbd30 = byId("cbd-btn-30");
  if (cbd30) cbd30.addEventListener("click", () => setDetailWindow(30));
  document.querySelectorAll("[data-test-days]").forEach((button) => {
    button.addEventListener("click", () => setDetailWindow(Number(button.dataset.testDays)));
  });
  const showModified = byId("showModifiedToggle");
  if (showModified) showModified.addEventListener("change", renderRecent);
  const dayContent = byId("coverage-by-day-content");
  if (dayContent) {
    dayContent.addEventListener("click", (event) => {
      const target = event.target;
      if (!(target instanceof Element)) return;
      const button = target.closest("[data-day-toggle]");
      if (button) toggleDay(button.getAttribute("data-day-toggle"));
    });
  }
}

bindEvents();
loadOverview();
