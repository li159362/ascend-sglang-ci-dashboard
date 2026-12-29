/* Coverage page controller (AMD Coverage 1:1 parity, NPU data only).
 *
 * Mirrors https://rocm.github.io/sglang-ci/coverage/ structure, controls and
 * visual language:
 *   header (breadcrumb, Copy as image, ci_coverage_report.py / Daily workflow /
 *   test/registered) -> 4 cards (Coverage, NPU, NVIDIA, All Registrations) ->
 *   Backend Summary table + chart -> Coverage Trends (30/90) -> Test Tiers ->
 *   Tests by Folder -> NPU-Excluded -> Gap -> NPU-only -> Disabled ->
 *   Coverage detail by day -> Recently Added -> Roadmap.
 *
 * NPU data only. Pending business rules keep AMD's slots with pending/empty
 * states (never a fabricated 0): NPU-Excluded (NQ-18), NPU Gap and NPU tier
 * mapping (NQ-19). The low-comparability caveat and rule/source audit live in
 * the AMD-shaped Backend Summary footer instead of custom banners.
 *
 * Everything is local: API JSON + vendored Chart.js and html2canvas (both loaded
 * on demand so the template keeps the shared shell's exact local script list).
 * GitHub links are built from the recorded source repo; the static HTML carries
 * no external URL.
 */
import { allDisabledRegistrations, allRegistrations } from "./coverage-render.js";

const Shell = window.AppShell || {
  appUrl: (path) => path,
  basePath: "",
  displayTimezone: "Asia/Shanghai",
  formatUpdatedAt: (value) => value || "—",
  setUpdatedAt: () => "—",
};
const REPO_FALLBACK = "sgl-project/sglang";
const TABLE_BACKENDS = ["CUDA", "NPU", "AMD", "CPU"];
const CHART_BACKENDS = ["NPU", "CUDA", "AMD", "CPU"];
const FOLDER_BACKENDS = ["CUDA", "NPU", "AMD", "CPU"];
const UPSTREAM_WORKFLOW = "ci-coverage-overview.yml";

const state = {
  overview: null,
  charts: { backend: null, trends: null, folder: null },
  trends: {}, // days -> document | null (null = unavailable)
  trendRequests: {},
  recent: undefined, // undefined = loading, null = unavailable
  recentRequested: false,
  trendsDays: 30,
  recentDays: 7,
  detailDays: 7,
  backendDetails: false,
  tierDetails: false,
  dayOpen: {},
  chartPromise: null,
  chartUnavailable: false,
  h2cPromise: null,
};

// --- DOM/format helpers ------------------------------------------------------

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
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "";
  const number = Number(value);
  if (number === 0) return `<span class="text-muted">(±0${suffix})</span>`;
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

function githubUrl(ref, path) {
  const cleanRef = /^[0-9a-f]{7,40}$/.test(String(ref || "")) ? ref : "main";
  const cleanPath = String(path || "")
    .split("/")
    .map(encodeURIComponent)
    .join("/");
  return `https://github.com/${sourceRepo()}/${cleanPath ? "blob/" + cleanRef + "/" + cleanPath : "tree/" + cleanRef}`;
}

function fileLink(path, ref, label) {
  const url = githubUrl(ref || sourceCommit(), path);
  return `<a href="${escHtml(url)}" target="_blank" rel="noopener"><code>${escHtml(label || path)}</code></a>`;
}

function safeHttpUrl(value) {
  return typeof value === "string" && /^https?:\/\//i.test(value) ? value : "";
}

// --- badges ------------------------------------------------------------------

function backendBadge(name) {
  const cls =
    name === "NPU"
      ? "bg-danger"
      : name === "CUDA"
        ? "bg-success"
        : name === "AMD"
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
  if (status === "modified" && hasNewRegistration) return '<span class="badge bg-primary">+registered</span>';
  if (status === "modified") return '<span class="badge bg-warning text-dark">modified</span>';
  return `<span class="badge bg-secondary">${escHtml(status)}</span>`;
}

function platformBadge(platform) {
  if (platform === "npu") return '<span class="badge bg-danger" style="font-size:0.7rem">NPU</span>';
  if (platform === "nvidia") return '<span class="badge bg-success" style="font-size:0.7rem">NVIDIA</span>';
  if (platform === "both") {
    return '<span class="badge bg-danger" style="font-size:0.7rem">NPU</span><span class="badge bg-success ms-1" style="font-size:0.7rem">NVIDIA</span>';
  }
  return '<span class="badge bg-info text-dark" style="font-size:0.7rem">Shared</span>';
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
  npu_enabled_files: { label: "NPU enabled file", short: "NPU file", cls: "bg-danger" },
  cuda_enabled_files: { label: "NVIDIA enabled file", short: "NVIDIA file", cls: "bg-success" },
  npu_enabled_registrations: { label: "NPU registration", short: "NPU reg", cls: "bg-danger" },
  cuda_enabled_registrations: { label: "NVIDIA registration", short: "NVIDIA reg", cls: "bg-success" },
};

function impactBadges(impact) {
  const parts = [];
  const source = impact || {};
  for (const key of Object.keys(IMPACT_LABELS)) {
    const value = source[key];
    if (!value) continue;
    const meta = IMPACT_LABELS[key];
    const tone = value > 0 ? meta.cls : "bg-warning text-dark";
    parts.push(
      `<span class="badge ${tone} me-1" style="font-size:0.7rem" title="${escHtml(meta.label)}">${signed(value)} ${escHtml(meta.short)}</span>`
    );
  }
  return parts;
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

// --- lazy local libraries ----------------------------------------------------

function ensureChart() {
  if (window.Chart) return Promise.resolve(window.Chart);
  if (state.chartUnavailable) return Promise.reject(new Error("Chart unavailable"));
  if (!state.chartPromise) {
    state.chartPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = apiUrl("/static/vendor/chart.umd.min.js");
      script.async = true;
      script.onload = () => (window.Chart ? resolve(window.Chart) : reject(new Error("Chart unavailable")));
      script.onerror = () => {
        state.chartUnavailable = true;
        reject(new Error("Chart unavailable"));
      };
      document.head.appendChild(script);
    });
  }
  return state.chartPromise;
}

function loadHtml2canvas() {
  if (window.html2canvas) return Promise.resolve(window.html2canvas);
  if (!state.h2cPromise) {
    state.h2cPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = apiUrl("/static/vendor/html2canvas/html2canvas.min.js");
      script.async = true;
      script.onload = () => (window.html2canvas ? resolve(window.html2canvas) : reject(new Error("html2canvas unavailable")));
      script.onerror = () => {
        state.h2cPromise = null;
        reject(new Error("html2canvas unavailable"));
      };
      document.head.appendChild(script);
    });
  }
  return state.h2cPromise;
}

// --- Copy as image (AMD copyScreenshot shape, vendored html2canvas) -----------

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

function copyScreenshot(btn, region, name) {
  if (!btn || !region) return;
  const opts = {
    backgroundColor: "#ffffff",
    scale: Math.min(2, window.devicePixelRatio || 1),
    ignoreElements: (el) => el.hasAttribute && el.hasAttribute("data-no-capture"),
    windowWidth: document.documentElement.scrollWidth,
  };
  const label = btn.querySelector("span") || btn;
  const idle = label.textContent;
  btn.disabled = true;
  label.textContent = "Rendering…";
  const png = loadHtml2canvas()
    .then((h2c) => h2c(region, opts))
    .then((canvas) => new Promise((resolve, reject) => canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("empty image"))), "image/png")));
  const download = () => png.then((blob) => { downloadBlob(blob, `${name}.png`); return "Downloaded PNG"; });
  let done;
  try {
    if (!(window.isSecureContext && navigator.clipboard && window.ClipboardItem)) throw 0;
    done = navigator.clipboard.write([new ClipboardItem({ "image/png": png })]).then(() => "Copied image", download);
  } catch (error) {
    done = download();
  }
  done
    .then((text) => text, () => "Image failed")
    .then((text) => {
      label.textContent = text;
      btn.disabled = false;
      setTimeout(() => {
        label.textContent = idle;
      }, 2500);
    });
}

function copyOverviewImage() {
  copyScreenshot(
    byId("overview-shot"),
    byId("coverage-overview"),
    `coverage-overview-${new Date().toISOString().slice(0, 10)}`
  );
}

// --- overview ----------------------------------------------------------------

async function loadOverview() {
  setVisible("coverage-loading", true);
  setVisible("coverage-error", false);
  setVisible("coverage-content", false);
  state.trends = {};
  state.trendRequests = {};
  state.recent = undefined;
  state.recentRequested = false;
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
    const shot = byId("overview-shot");
    if (shot) shot.disabled = false;
    loadTrends(state.trendsDays);
    loadRecent();
  } catch (error) {
    state.overview = null;
    setVisible("coverage-loading", false);
    setVisible("coverage-content", false);
    setVisible("coverage-error", true);
    setText("coverage-error-msg", "Failed to load coverage data: " + (error && error.message ? error.message : String(error)));
  }
}

function renderOverview(data) {
  renderHeaderLinks(data);
  renderWarnings(data);
  renderCards(data);
  renderBackendSummary(data);
  renderBackendChart(data);
  renderTiers(data);
  renderFolders(data);
  renderExcluded(data);
  renderGap(data);
  renderNpuOnly(data);
  renderDisabled(data);
  renderRoadmap(data);
  setText("generated-at", "Generated " + formatStamp(data.generated_at));
}

function renderHeaderLinks(data) {
  const repo = sourceRepo();
  const links = {
    report: `https://github.com/${repo}/blob/main/scripts/ci/utils/ci_coverage_report.py`,
    workflow: `https://github.com/${repo}/actions/workflows/${UPSTREAM_WORKFLOW}?query=branch%3Amain`,
    registered: `https://github.com/${repo}/tree/main/test/registered`,
  };
  document.querySelectorAll("[data-coverage-link]").forEach((node) => {
    const key = node.getAttribute("data-coverage-link");
    if (key && links[key]) node.href = links[key];
  });
}

function renderWarnings(data) {
  const warnings = Array.isArray(data.warnings) ? data.warnings : [];
  const node = byId("coverage-warnings");
  if (!node) return;
  if (!warnings.length && !data.degraded) {
    node.classList.add("d-none");
    node.innerHTML = "";
    return;
  }
  const items = warnings
    .map((warning) => `<li><code>${escHtml(warning.code)}</code> ${escHtml(warning.message)}</li>`)
    .join("");
  node.classList.remove("d-none");
  node.innerHTML = `<div class="alert alert-warning" role="status">
      <strong><i class="bi bi-exclamation-triangle"></i> Snapshot degraded.</strong>
      Some sources were partial; existing data is still shown.
      <ul class="mb-0 mt-1 small">${items || "<li>No warnings recorded.</li>"}</ul>
    </div>`;
}

function renderCards(data) {
  const summary = data.summary || {};
  const headlinePending = data.rules && data.rules.headline && data.rules.headline.status === "pending";
  const coverage = summary.headline_pct;
  const coverageNode = byId("card-coverage");
  if (coverageNode) {
    coverageNode.textContent = coverage === null || coverage === undefined ? (headlinePending ? "Pending" : "N/A") : fmtPct(coverage);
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
  setHtml("card-npu-detail", `enabled files · ${fmtInt(summary.npu_disabled_files)} disabled files`);
  setHtml(
    "card-npu-only",
    summary.npu_only_enabled_files === null || summary.npu_only_enabled_files === undefined
      ? ""
      : `${fmtInt(summary.npu_only_enabled_files)} NPU-only (not comparable by path)`
  );

  setText("card-cuda", fmtInt(summary.cuda_enabled_files));
  setHtml("card-cuda-detail", `comparable enabled files · ${fmtInt(summary.cuda_disabled_files)} disabled files`);
  setHtml(
    "card-cuda-note",
    summary.cuda_enabled_files === null || summary.cuda_enabled_files === undefined
      ? ""
      : `${fmtInt(summary.npu_comparable_enabled_files)} matched by NPU path · ${fmtInt(summary.cuda_unmatched_enabled_files)} unmatched`
  );

  // Card 4 mirrors AMD's "All Registrations": the total of every backend's
  // registered tests, with the disabled count kept in the caption. Both are
  // summed from backend_summary (the same counts the Backend Summary table
  // shows) so the card reconciles with the table; disabled_tests is only a
  // fallback for the disabled caption when backend rows are absent.
  const registrations = allRegistrations(data);
  const disabledCount = allDisabledRegistrations(data);
  setText("card-total", fmtInt(registrations));
  setText("card-disabled", fmtInt(disabledCount));
  setHtml(
    "card-disabled-detail",
    `across all backends · NPU ${fmtInt(summary.npu_disabled_registrations)} · NVIDIA ${fmtInt(summary.cuda_disabled_registrations)}`
  );
}

// --- Backend Summary ---------------------------------------------------------

function ruleVersion(rules, module) {
  const block = (rules && rules[module]) || {};
  const version = block.version === null || block.version === undefined ? "—" : block.version;
  return `${block.status || "pending"} v${escHtml(version)}`;
}

function renderBackendSummary(data) {
  document.querySelectorAll("[data-backend-title]").forEach((node) => {
    node.textContent = "Backend Summary";
  });
  const bs = data.backend_summary || {};
  const summary = data.summary || {};
  const rules = data.rules || {};
  const history = data.history || {};
  const order = TABLE_BACKENDS.filter((backend) => bs[backend]).concat(
    Object.keys(bs)
      .filter((backend) => !TABLE_BACKENDS.includes(backend))
      .sort()
  );
  const cudaRow = bs.CUDA || {};
  const coverage = summary.headline_pct;
  const na = '<span class="text-muted">—</span>';
  const covClass = (cov) => (cov == null ? "text-muted" : cov >= 80 ? "text-success" : cov >= 40 ? "text-warning" : "text-danger");

  const pctCell = (num, denom, title) => {
    if (!denom) return `<span class="text-muted" title="${escHtml(title || "denominator is 0; ratio undefined")}">—</span>`;
    const ratio = (Number(num || 0) / Number(denom)) * 100;
    return `<span class="${covClass(ratio)} fw-semibold" title="${escHtml(`${num} ÷ ${denom} = ${ratio.toFixed(1)}%`)}">${ratio.toFixed(1)}%</span>`;
  };

  const rows = order
    .map((backend) => {
      const row = bs[backend] || {};
      const isNpu = backend === "NPU";
      const isCuda = backend === "CUDA";
      const enabledFiles = isNpu ? summary.npu_enabled_files : isCuda ? summary.cuda_enabled_files : null;
      const disabledFiles = isNpu ? summary.npu_disabled_files : isCuda ? summary.cuda_disabled_files : null;
      const matched = isNpu || isCuda ? summary.npu_comparable_enabled_files : null;
      const unknown = isNpu ? summary.npu_unknown_suite_enabled_files : null;

      const headlineCell = isNpu
        ? coverage === null || coverage === undefined
          ? '<span class="badge bg-secondary">pending</span>'
          : `<span class="fw-semibold" title="${escHtml(`${fmtInt(summary.npu_comparable_enabled_files)} comparable ÷ ${fmtInt(summary.cuda_enabled_files)} NVIDIA enabled files (${summary.headline_unit || "files"})`)}">${escHtml(fmtPct(coverage))}</span>`
        : na;
      const prCovCell = isNpu ? pctCell(row.per_commit, cudaRow.per_commit) : na;
      const nightlyCovCell = isNpu
        ? pctCell(
            row.nightly,
            cudaRow.nightly,
            cudaRow.nightly ? "" : "NVIDIA nightly target is 0; nightly ratio is undefined"
          )
        : na;
      const nvOnlyCell = isCuda
        ? summary.npu_excluded_registrations === null || summary.npu_excluded_registrations === undefined
          ? '<span class="badge bg-secondary" title="NPU-Excluded rules pending (NQ-18); NV-only files are not known yet">pending</span>'
          : `${fmtInt(summary.npu_excluded_registrations)} <span class="text-muted small">(${fmtInt(summary.npu_excluded_files)} files)</span>`
        : na;

      return `<tr class="${isNpu ? "table-danger" : ""}">
        <td>${backendBadge(backend)}</td>
        <td class="text-end backend-detail-col d-none" title="Unique enabled files (headline unit)">${enabledFiles === null ? na : fmtInt(enabledFiles)}</td>
        <td class="text-end fw-bold" title="Enabled registrations">${fmtInt(row.enabled)}</td>
        <td class="text-end text-muted backend-detail-col d-none">${nvOnlyCell}</td>
        <td class="text-end text-muted backend-detail-col d-none" title="Disabled registrations">${row.disabled ? fmtInt(row.disabled) : ""}</td>
        <td class="text-end text-muted backend-detail-col d-none" title="Unique files with at least one disabled registration">${disabledFiles === null ? na : fmtInt(disabledFiles)}</td>
        <td class="text-end backend-detail-col d-none" title="NPU enabled files sharing a path with an NVIDIA enabled file">${matched === null ? na : fmtInt(matched)}</td>
        <td class="text-end backend-detail-col d-none" title="Enabled empty-suite (multi-node) registrations, unknown bucket">${unknown === null ? na : fmtInt(unknown)}</td>
        <td class="text-end" title="Enabled registrations in per-commit suites">${fmtInt(row.per_commit)}</td>
        <td class="text-end" title="Enabled registrations in nightly suites">${fmtInt(row.nightly)}</td>
        <td class="text-end backend-pct-col">${prCovCell}</td>
        <td class="text-end backend-pct-col">${nightlyCovCell}</td>
        <td class="text-end">${headlineCell}</td>
      </tr>`;
    })
    .join("");
  setHtml("backend-summary-rows", rows);
  setBackendDetailsVisible(state.backendDetails);

  const npu = bs.NPU || {};
  const comparable = summary.npu_comparable_enabled_files;
  const npuEnabled = summary.npu_enabled_files;
  const npuOnly = summary.npu_only_enabled_files;
  const cudaEnabled = summary.cuda_enabled_files;
  const sharePct =
    comparable !== null && comparable !== undefined && npuEnabled ? ((comparable * 100) / npuEnabled).toFixed(2) : null;
  const excludedPending = !rules.excluded || rules.excluded.status === "pending";
  const tiersPending = !rules.tiers || rules.tiers.status === "pending" || rules.tiers.npu_status === "pending";
  const snapshot = `${sourceRepo()} @ <code>${escHtml(sourceCommit().slice(0, 12) || "—")}</code>`;
  const ruleLine =
    `mapping ${ruleVersion(rules, "mapping")} · headline ${ruleVersion(rules, "headline")} · ` +
    `excluded ${ruleVersion(rules, "excluded")} · tiers ${ruleVersion(rules, "tiers")}` +
    (rules.tiers ? ` (CUDA ${escHtml(rules.tiers.cuda_status || "—")}, NPU ${escHtml(rules.tiers.npu_status || "—")})` : "");
  let historyLine = "history pending";
  if (history.enabled === false) {
    historyLine = "history pending/disabled";
  } else if (history.error) {
    historyLine = "history backfill failed";
  } else if (history.window) {
    const blobs = history.blobs || {};
    historyLine = `daily git snapshots ${history.complete ? "complete" : "incomplete"} ${escHtml(history.window.start)} → ${escHtml(history.window.end)} (${fmtInt(history.commits_in_window)} commits, ${fmtInt(blobs.parsed)} blobs parsed)`;
  }

  const footer = `
    <b>Test registration coverage, not code coverage.</b> &nbsp;
    <b>NPU vs NVIDIA Coverage</b> = <code>NPU comparable enabled files ÷ NVIDIA enabled files</code> (enabled-only, unique files, matching key = file path). &nbsp;
    <b>PR %</b> / <b>Nightly %</b> split the <em>registration</em> ratio by cadence, taking the NVIDIA row's counts as the target
    (<code>NPU Per-Commit ÷ NVIDIA Per-Commit</code>, same for Nightly);${cudaRow.nightly ? "" : " the NPU nightly ratio shows <code>—</code> because the NVIDIA nightly target is 0."} &nbsp;
    The file-path headline on the NPU row is <b>Coverage vs NVIDIA</b> = ${fmtInt(comparable)} ÷ ${fmtInt(cudaEnabled)} = <b>${escHtml(fmtPct(coverage))}</b>.
    <b>Low comparability:</b> only ${fmtInt(comparable)} of ${fmtInt(npuEnabled)} NPU enabled files${sharePct ? ` (${sharePct}%)` : ""} share a path with an NVIDIA enabled file; ${fmtInt(npuOnly)} are NPU-only
    (listed under <a href="#npu-only">NPU-only Tests</a>), so the headline is <em>not</em> an overall measure of NPU test coverage. &nbsp;
    <b>Pending rules:</b> NPU-Excluded (NQ-18) is pending — the NVIDIA denominator is <b>not</b> reduced and NPU Gap is not computed${excludedPending ? "" : ""}; NPU tier mapping (NQ-19) is pending${tiersPending ? "" : ""}. &nbsp;
    <span class="backend-detail-hint">Click <b>Show details</b> for how each column is derived.</span>
    <span class="backend-detail-note d-none">
      <b>Enabled files</b> = unique headline-eligible enabled files (excluding empty-suite records); <b>NV-only</b> (NVIDIA-only tests excluded from the comparison) is pending the NPU-Excluded rules and will link to <a href="#npu-excluded">NPU-Excluded NVIDIA Tests</a>;
      <b>Disabled</b> tests count toward the backend total but are never counted as enabled; <b>Matched by path</b> = NPU enabled files sharing an NVIDIA enabled path; <b>Unknown suite</b> = enabled empty-suite (multi-node) registrations, not in the headline/gap.
      Registered counts are retained in the JSON for audit only. &nbsp;
      Snapshot: ${snapshot} · parser v${escHtml((data.source_config || {}).parser_version || "—")} · rules ${ruleLine} · generated ${escHtml(formatStamp(data.generated_at))} · history: ${historyLine}.
    </span>`;
  setHtml("backend-footer", footer);
  void npu;
}

function setBackendDetailsVisible(visible) {
  state.backendDetails = visible;
  document
    .querySelectorAll(".backend-detail-col, .backend-detail-inline, .backend-detail-note")
    .forEach((node) => node.classList.toggle("d-none", !visible));
  document.querySelectorAll(".backend-detail-hint").forEach((node) => node.classList.toggle("d-none", visible));
  const button = byId("backend-toggle-details");
  if (button) {
    button.textContent = visible ? "Hide details" : "Show details";
    button.setAttribute("aria-expanded", visible ? "true" : "false");
  }
}

function renderBackendChart(data) {
  const bs = data.backend_summary || {};
  const summary = data.summary || {};
  const present = CHART_BACKENDS.filter((backend) => bs[backend]);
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
      const excludedPending = summary.npu_excluded_registrations === null || summary.npu_excluded_registrations === undefined;
      const excludedValue = excludedPending ? null : summary.npu_excluded_registrations;
      state.charts.backend = new Chart(canvas.getContext("2d"), {
        type: "bar",
        data: {
          labels: present.map((backend) => (backend === "CUDA" ? "NVIDIA" : backend)),
          datasets: [
            {
              label: "Per-Commit",
              data: present.map((backend) => (bs[backend] || {}).per_commit || 0),
              backgroundColor: "rgba(13, 110, 253, 0.8)",
              borderColor: "rgba(13, 110, 253, 1)",
              borderWidth: 1,
              stack: "tests",
            },
            {
              label: "Nightly",
              data: present.map((backend) => (bs[backend] || {}).nightly || 0),
              backgroundColor: "rgba(13, 202, 240, 0.7)",
              borderColor: "rgba(13, 202, 240, 1)",
              borderWidth: 1,
              stack: "tests",
            },
            {
              label: excludedPending ? "NPU-Excluded NVIDIA (pending)" : "NPU-Excluded NVIDIA",
              data: present.map((backend) => (backend === "CUDA" ? excludedValue : 0)),
              backgroundColor: "rgba(255, 193, 7, 0.45)",
              borderColor: "rgba(255, 193, 7, 1)",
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
                  if (label.startsWith("NPU-Excluded NVIDIA")) {
                    return "Pending business confirmation (NQ-18)\nnot deducted from the denominator";
                  }
                  return "";
                },
              },
            },
          },
          scales: {
            x: { stacked: true },
            y: { stacked: true, beginAtZero: true, title: { display: true, text: "Registrations" } },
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

// --- Coverage Trends ---------------------------------------------------------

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
  if (!state.trendRequests[days]) {
    state.trendRequests[days] = fetch(apiUrl(`/api/coverage/trends-days-${days}.json`), { cache: "no-store" })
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
  state.trendRequests[days].then(() => {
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
          ? "History is disabled in this snapshot, so there are no daily snapshots for trends yet."
          : history.error
            ? "History backfill failed for this snapshot."
            : "Not enough historical data for trends. More daily snapshots needed.";
      empty.innerHTML = `<div class="alert alert-info mb-0"><i class="bi bi-info-circle"></i> ${escHtml(reason)}</div>`;
    }
    renderCoverageByDay();
    return;
  }
  const first = points[0];
  const last = points[points.length - 1];
  const dNpu = (last.npu_enabled_files || 0) - (first.npu_enabled_files || 0);
  const dCuda = (last.cuda_enabled_files || 0) - (first.cuda_enabled_files || 0);
  if (summary) {
    summary.innerHTML =
      `<i class="bi bi-plus-circle"></i> <strong>NPU tests added, last ${days} days:</strong> ` +
      `<span class="fs-5 fw-bold ${dNpu > 0 ? "text-success" : dNpu < 0 ? "text-danger" : "text-muted"}">${signed(dNpu)}</span> ` +
      `<span class="text-muted">(${fmtInt(first.npu_enabled_files)} → ${fmtInt(last.npu_enabled_files)} enabled files, ${escHtml(first.date)} → ${escHtml(last.date)})</span>` +
      `<span class="text-muted ms-3">NVIDIA: ${signed(dCuda)} (${fmtInt(first.cuda_enabled_files)} → ${fmtInt(last.cuda_enabled_files)})</span>` +
      `<span class="text-muted ms-3">Coverage: ${escHtml(fmtPct(first.coverage_pct))} → ${escHtml(fmtPct(last.coverage_pct))}</span>`;
    summary.classList.remove("d-none");
  }
  if (empty) empty.classList.add("d-none");
  if (points.length < 2) {
    if (wrap) wrap.classList.add("d-none");
    if (empty) {
      empty.classList.remove("d-none");
      empty.innerHTML =
        '<div class="alert alert-info mb-0"><i class="bi bi-info-circle"></i> Not enough historical data for trends. More daily snapshots needed.</div>';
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
    const coverageData = points.map((point) => (point.coverage_pct === null || point.coverage_pct === undefined ? null : Number(point.coverage_pct)));
    const npuData = points.map((point) => Number(point.npu_enabled_files || 0));
    const cudaData = points.map((point) => Number(point.cuda_enabled_files || 0));
    const onlyData = points.map((point) => (point.npu_only_enabled_files === null || point.npu_only_enabled_files === undefined ? null : Number(point.npu_only_enabled_files)));
    const excludedData = points.map((point) => (point.npu_excluded_files === null || point.npu_excluded_files === undefined ? null : Number(point.npu_excluded_files)));
    const gapData = points.map((point) => (point.npu_gap_files === null || point.npu_gap_files === undefined ? null : Number(point.npu_gap_files)));
    const excludedPending = excludedData.every((value) => value === null);
    const gapPending = gapData.every((value) => value === null);
    const deltas = (series) => series.map((value, index) => (index === 0 ? null : value - series[index - 1]));
    const npuDelta = deltas(npuData);
    const cudaDelta = deltas(cudaData);
    const maxCov = Math.max(0, ...coverageData.filter((value) => value !== null));
    const yMax = maxCov <= 10 ? Math.max(0.1, Math.ceil(maxCov * 1.2 * 10) / 10) : Math.max(100, Math.ceil(maxCov / 10) * 10);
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
          {
            label: excludedPending ? "NPU-Excluded NVIDIA (pending)" : "NPU-Excluded NVIDIA",
            data: excludedData,
            borderColor: "rgba(255, 193, 7, 1)",
            backgroundColor: "rgba(255, 193, 7, 0.15)",
            borderDash: [4, 4],
            spanGaps: false,
            fill: false,
            tension: 0.3,
            yAxisID: "y1",
            borderWidth: 1.5,
          },
          {
            label: gapPending ? "Not Run on NPU (pending)" : "Not Run on NPU",
            data: gapData,
            borderColor: "rgba(108, 117, 125, 1)",
            backgroundColor: "rgba(108, 117, 125, 0.15)",
            borderDash: [2, 3],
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

// --- Test Tiers --------------------------------------------------------------

const TIER_META = {
  core: { label: "Core", cadence: "base/stage + nightly bucket" },
  extra: { label: "Extra", cadence: "daily + opt-in (run-ci-extra)" },
  kernel: { label: "Kernel", cadence: "JIT kernels — separate NPU path" },
  unknown: { label: "Unknown", cadence: "no tier rule (mm-gen, stress)" },
  total: { label: "Total", cadence: "all tiers" },
};

function renderTiers(data) {
  const tiers = data.tiers || {};
  const cuda = tiers.cuda || {};
  const npu = tiers.npu;
  const npuPending = tiers.npu_status !== "configured" || !npu;
  const pendingBadge = '<span class="badge bg-secondary">pending</span>';
  const pendingSmall = '<span class="text-muted">pending</span>';
  const rows = [];
  for (const key of ["core", "extra", "kernel", "unknown", "total"]) {
    const info = cuda[key];
    if (!info) continue;
    const meta = TIER_META[key] || { label: key, cadence: "" };
    const rowClass = key === "total" ? "fw-bold border-top" : key === "core" ? "table-light fw-bold" : "";
    const npuCell = npuPending ? pendingBadge : fmtInt((npu[key] || {}).enabled_registrations);
    const nvOnlyCell = pendingBadge;
    const gapCell = pendingBadge;
    const coverageCell = pendingBadge;
    rows.push(`<tr class="${rowClass}">
      <td>${escHtml(meta.label)}</td>
      <td class="small text-muted">${escHtml(meta.cadence)}</td>
      <td class="text-end">${fmtInt(info.enabled_registrations)}</td>
      <td class="text-end">${nvOnlyCell}</td>
      <td class="text-end">${npuCell}</td>
      <td class="text-end">${gapCell}</td>
      <td class="text-end">${coverageCell}</td>
    </tr>`);
    for (const split of [
      { kind: "per_commit", field: "per_commit_registrations", label: "PR" },
      { kind: "nightly", field: "nightly_registrations", label: "nightly" },
    ]) {
      rows.push(`<tr class="small text-muted tier-detail-row d-none">
        <td></td>
        <td class="ps-4">${split.label}</td>
        <td class="text-end">${fmtInt(info[split.field])}</td>
        <td class="text-end">${pendingSmall}</td>
        <td class="text-end">${pendingSmall}</td>
        <td class="text-end">${pendingSmall}</td>
        <td class="text-end">${pendingSmall}</td>
      </tr>`);
    }
  }
  setHtml("tiers-body", rows.join(""));

  const why = byId("tiers-why");
  if (why) {
    const coverage = data.summary ? data.summary.headline_pct : null;
    why.textContent = npuPending
      ? `headline ${coverage === null || coverage === undefined ? "pending" : fmtPct(coverage)} counts enabled files; tier coverage is pending the NPU tier mapping`
      : `headline ${coverage === null || coverage === undefined ? "pending" : fmtPct(coverage)} counts enabled files`;
  }
  const pendingNote = byId("tiers-pending-note");
  if (pendingNote) {
    if (npuPending) {
      const files = ["core", "extra", "kernel", "unknown"]
        .map((key) => `${TIER_META[key].label} ${fmtInt((cuda[key] || {}).enabled_files)}`)
        .join(" · ");
      pendingNote.classList.remove("d-none");
      pendingNote.innerHTML = `<i class="bi bi-hourglass-split"></i> <b>NPU tier mapping is pending (NQ-19):</b> ${escHtml(
        String(tiers.npu_pending_reason || "NPU tier mapping pending business confirmation").replace(/^NQ-\d+:\s*/, "")
      )}. NVIDIA tiers use the confirmed CUDA naming rules; the NV-only, NPU, Not on NPU and Coverage columns are pending (not 0). Tier counts are enabled registrations (AMD-parity); CUDA enabled files per tier: ${files} (total ${fmtInt((cuda.total || {}).enabled_files)}).`;
    } else {
      pendingNote.classList.add("d-none");
      pendingNote.innerHTML = "";
    }
  }
  const notes = byId("tiers-notes");
  if (notes) {
    const rules = Array.isArray(cuda.rules) ? cuda.rules : [];
    const ruleItems = rules
      .map((rule) => `<li><code>${escHtml(rule.id)}</code> → <strong>${escHtml(rule.tier)}</strong>${rule.description ? ` — ${escHtml(rule.description)}` : ""}</li>`)
      .join("");
    const priority = Array.isArray(cuda.file_priority) ? cuda.file_priority.join(" > ") : "";
    notes.innerHTML = `<b>Not on NPU</b> counts this tier's comparable NVIDIA registrations whose file has no enabled <code>register_npu_ci(...)</code>; it is pending the NPU-Excluded rules (NQ-18) and will be listed under <a href="#npu-gap">NVIDIA Tests Not Run on NPU</a>. <b>NV-only</b> is the pending NPU-Excluded slice of NVIDIA tests. &nbsp;
      <b>core</b> = base-* / stage-* suites plus nightly / weekly core suites; use Backend Summary's <b>Nightly</b> column to split cadence. <b>extra</b> = <code>extra-*</code> suites (incl. extra-b/c) — daily + opt-in (run-ci-extra), not every PR. <b>kernel</b> = JIT/sgl-kernel tests (kernels/ folder or a kernel token); <b>unknown</b> = no tier rule matched (currently mm-gen-cuda and stress). &nbsp;
      <b>CUDA tier rules (v${escHtml(cuda.version === null || cuda.version === undefined ? "—" : cuda.version)}, ${escHtml(cuda.source || "")}):</b>
      <ul class="mb-1 mt-1">${ruleItems || "<li>No rules configured.</li>"}</ul>
      A file registered in several tiers is assigned to the highest-priority tier (${escHtml(priority) || "—"}) so tier file counts reconcile with the CUDA enabled total; registration splits follow each suite. Cadence is derived from suite names (nightly-* / weekly-* = nightly). Unmapped: ${fmtInt(cuda.unmapped ? cuda.unmapped.files : null)} files (${escHtml((cuda.unmapped || {}).note || "")}). NPU tier mapping: ${npuPending ? "pending (NQ-19)" : "configured"}.`;
  }
  setTierDetailsVisible(state.tierDetails);
}

function setTierDetailsVisible(visible) {
  state.tierDetails = visible;
  document.querySelectorAll(".tier-detail-row").forEach((row) => row.classList.toggle("d-none", !visible));
  const notes = byId("tiers-notes");
  if (notes) notes.classList.toggle("d-none", !visible);
  const button = byId("tiers-toggle-details");
  if (button) {
    button.textContent = visible ? "Hide details" : "Show details";
    button.setAttribute("aria-expanded", visible ? "true" : "false");
  }
}

// --- Tests by Folder ---------------------------------------------------------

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
          <td class="text-end">${cell(row.NPU)}</td>
          <td class="text-end">${cell(row.AMD)}</td>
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
            { label: "CUDA", data: folders.map((folder) => folder.row.CUDA || 0), backgroundColor: "rgba(40, 167, 69, 0.85)" },
            { label: "NPU", data: folders.map((folder) => folder.row.NPU || 0), backgroundColor: "rgba(220, 53, 69, 0.85)" },
            { label: "AMD", data: folders.map((folder) => folder.row.AMD || 0), backgroundColor: "rgba(13, 202, 240, 0.85)" },
            { label: "CPU", data: folders.map((folder) => folder.row.CPU || 0), backgroundColor: "rgba(108, 117, 125, 0.85)" },
          ],
        },
        options: {
          indexAxis: "y",
          responsive: true,
          plugins: { legend: { position: "top" }, tooltip: { mode: "index", intersect: false } },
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
  const html = folders
    .map((folder, index) => {
      const entry = tbf[folder] || {};
      const backends = entry.backends || {};
      const present = FOLDER_BACKENDS.filter((backend) => backends[backend]).concat(
        Object.keys(backends)
          .filter((backend) => !FOLDER_BACKENDS.includes(backend))
          .sort()
      );
      const collapseId = `folder-${index}`;
      const chips = present
        .map((backend) => `${backendBadge(backend)}<small class="text-muted ms-1">${(backends[backend] || []).length}</small>`)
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
              const mmBadge = test.path && test.path.includes("multimodal_gen") ? ' <span class="badge bg-info text-dark">mm_gen</span>' : "";
              return `<tr>
                <td>${fileLink(test.path, commit)}${mmBadge}</td>
                <td>${suiteCell(test.suite, test.manual, test.suite === "")}</td>
                <td class="text-end small">${escHtml(est)}</td>
                <td>${testStatusBadge(test.status)}</td>
              </tr>`;
            })
            .join("");
          return `<div class="ms-4 mt-2">
            <strong>${backendBadge(backend)} <span class="text-muted small">${tests.length} tests</span></strong>
            <div class="table-responsive">
              <table class="table table-sm table-borderless mb-0 mt-1" style="font-size: 0.8rem;">
                <thead class="table-light"><tr><th>File</th><th>Suite</th><th class="text-end">Est.</th><th>Status</th></tr></thead>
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

// --- NPU-only / Excluded / Gap panels ---------------------------------------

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

function pendingPanel(message) {
  return `<div class="text-center text-muted py-3"><i class="bi bi-hourglass-split"></i> ${message}</div>`;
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
          if (item.registrations > 1) notes.push(`<span class="badge bg-light text-dark border">${fmtInt(item.registrations)} registrations</span>`);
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
  const rules = data.rules || {};
  const excluded = rules.excluded || {};
  const records = data.npu_excluded;
  const count = byId("npu-excluded-count");
  const intro = byId("npu-excluded-intro");
  const groups = byId("npu-excluded-groups");
  const pendingReason = String(excluded.pending_reason || "NPU-Excluded rules/list pending business confirmation").replace(/^NQ-\d+:\s*/, "");
  if (intro) {
    intro.innerHTML = `NVIDIA registrations that the dashboard's NPU-coverage view rules out before comparing NPU vs NVIDIA totals. The NPU-Excluded list is <b>pending business confirmation (NQ-18)</b>: ${escHtml(pendingReason)}. Nothing is excluded yet, so the headline denominator is not reduced. Contrast with <a href="#npu-gap">NVIDIA Tests Not Run on NPU</a>, which NPU could run <em>and</em> should. Grouped by category — click a group to expand.`;
  }
  if (!Array.isArray(records)) {
    if (count) count.textContent = "pending";
    if (groups) {
      groups.innerHTML = pendingPanel(
        `Pending business confirmation (NQ-18). No exclusion rules are configured yet, so this list is empty and the headline denominator is not reduced; nothing is guessed.`
      );
    }
    return;
  }
  if (count) count.textContent = fmtInt(records.length);
  if (!records.length) {
    if (groups) groups.innerHTML = '<div class="alert alert-light border mb-0 small">NPU-Excluded is configured, but no NVIDIA enabled file matched a rule in this snapshot.</div>';
    return;
  }
  const commit = sourceCommit();
  const buckets = new Map();
  for (const record of records) {
    const key = record.rule_id || "rule";
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push(record);
  }
  const html = [...buckets.entries()]
    .map(([ruleId, entries], index) => {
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
      const label = `${ruleId} — ${entries[0].reason || ""}`;
      const table = `<table class="table table-sm table-striped mb-0" style="font-size:0.8rem;">
        <thead class="table-warning"><tr><th>File</th><th>Folder</th><th>Suite</th><th>Reason</th><th>Rule</th></tr></thead>
        <tbody>${rows}</tbody></table>`;
      return collapsibleGroup(`excl-grp-${index}`, label, entries.length, table);
    })
    .join("");
  if (groups) groups.innerHTML = html;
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
  const intro = byId("npu-gap-intro");
  const groups = byId("npu-gap-groups");
  if (intro) {
    intro.innerHTML = `NVIDIA registrations the dashboard counts as <b>NPU-comparable</b> (so they are in the headline denominator) whose file has no enabled <code>register_npu_ci(...)</code>. Unlike <a href="#npu-excluded">NPU-Excluded NVIDIA Tests</a>, nothing about the hardware or libraries blocks these — a registration would close each one. The NPU Gap is <b>pending the NPU-Excluded rules (NQ-18)</b>: until exclusions are confirmed the gap cannot be separated from the not-yet-deducted denominator, so it is not computed here. Once available it will be grouped by tier, then folder.`;
  }
  if (!Array.isArray(records)) {
    if (count) count.textContent = "pending";
    if (groups) {
      groups.innerHTML = pendingPanel(
        "Pending the NPU-Excluded rules (NQ-18). The gap list is not guessed; the headline denominator currently includes every NVIDIA enabled file, and the low-comparability note explains how few NPU files share a CUDA path."
      );
    }
    return;
  }
  if (count) count.textContent = fmtInt(records.length);
  if (!records.length) {
    if (groups) groups.innerHTML = '<div class="alert alert-light border mb-0 small">No unmatched comparable NVIDIA enabled tests in this snapshot.</div>';
    return;
  }
  const commit = sourceCommit();
  const buckets = new Map();
  for (const record of records) {
    const key = record.tier || "unknown";
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push(record);
  }
  const html = ["core", "extra", "kernel", "unknown"]
    .filter((tier) => buckets.has(tier))
    .map((tier, index) => {
      const entries = buckets.get(tier).slice().sort((a, b) => a.path.localeCompare(b.path));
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
  if (groups) groups.innerHTML = html;
}

// --- Disabled tests ----------------------------------------------------------

function renderDisabled(data) {
  const records = Array.isArray(data.disabled_tests) ? data.disabled_tests : [];
  const commit = sourceCommit();
  setText("disabled-count", fmtInt(records.length));
  const rows = records.map(
    (record) => `<tr>
      <td>${fileLink(record.path, commit)}</td>
      <td class="text-muted small">${escHtml(record.folder)}</td>
      <td>${backendBadge(record.backend)}</td>
      <td class="text-muted small">${escHtml(record.suite === "" ? "(empty suite)" : record.suite)}</td>
      <td><small>${escHtml(record.reason)}</small></td>
    </tr>`
  );
  setHtml("disabled-rows", rows.join(""));
}

// --- Coverage detail by day --------------------------------------------------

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

function currentTrendDoc() {
  const current = state.trends[state.trendsDays];
  return current || state.trends[30] || null;
}

function trendWindowEnd() {
  const history = (state.overview && state.overview.history) || {};
  if (history.window && history.window.end) return history.window.end;
  const points = trendPoints(currentTrendDoc());
  return points.length ? points[points.length - 1].date : "";
}

function renderCoverageByDay() {
  const loading = byId("coverage-by-day-loading");
  const content = byId("coverage-by-day-content");
  if (!content) return;
  if (state.trends[state.trendsDays] === undefined || state.recent === undefined) return;
  if (loading) loading.classList.add("d-none");
  content.classList.remove("d-none");
  const doc = currentTrendDoc();
  const points = trendPoints(doc);
  if (!doc || !points.length) {
    content.innerHTML =
      '<div class="alert alert-info m-3 mb-0"><i class="bi bi-hourglass-split"></i> Coverage history is not available in this snapshot yet. The per-day detail appears once trends are published.</div>';
    return;
  }
  const end = trendWindowEnd();
  const cutoff = addDays(end, -(state.detailDays - 1));
  const sorted = points.slice().sort((a, b) => a.date.localeCompare(b.date));
  const info = {};
  sorted.forEach((point, index) => {
    const previous = index > 0 ? sorted[index - 1] : null;
    const cov = point.coverage_pct === null || point.coverage_pct === undefined ? null : Number(point.coverage_pct);
    const prevCov = previous && previous.coverage_pct !== null && previous.coverage_pct !== undefined ? Number(previous.coverage_pct) : null;
    info[point.date] = {
      cov,
      npu: Number(point.npu_enabled_files || 0),
      cuda: Number(point.cuda_enabled_files || 0),
      dCov: previous && cov !== null && prevCov !== null ? Math.round((cov - prevCov) * 100) / 100 : null,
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
  let firstWithChanges = null;
  let html = '<div class="table-responsive"><table class="table table-sm table-wrap mb-0 align-middle coverage-day-table" style="font-size:0.85rem;">';
  html += `<thead class="table-light sticky-top"><tr>
    <th style="width: 9rem;">Day</th>
    <th class="text-end">Coverage</th>
    <th class="text-end">NPU enabled</th>
    <th class="text-end">NVIDIA enabled</th>
    <th>Net enabled change</th>
    <th style="width: 9rem;">PRs</th>
  </tr></thead><tbody>`;
  for (const day of dayList) {
    const ti = info[day];
    const dayChanges = changesByDay[day] || [];
    const hasChanges = dayChanges.length > 0;
    if (hasChanges && firstWithChanges === null) firstWithChanges = day;
    const aggregate = {};
    for (const change of dayChanges) {
      const impact = change.coverage_impact || {};
      for (const key of Object.keys(impact)) aggregate[key] = (aggregate[key] || 0) + Number(impact[key] || 0);
    }
    const badges = impactBadges(aggregate);
    let netCell;
    if (hasChanges) {
      netCell = badges.length ? badges.join("") : '<span class="text-muted small">enabled files unchanged</span>';
    } else if (state.recent === null) {
      netCell = '<span class="text-muted small">—</span>';
    } else {
      netCell = '<span class="text-muted small">no enabled-file change</span>';
    }
    const prKeys = new Set(dayChanges.map((change) => (change.pr !== null && change.pr !== undefined ? `PR#${change.pr}` : change.commit || change.commit_msg || "?")));
    const prCount = prKeys.size;
    const prCell = hasChanges ? `${prCount} PR${prCount !== 1 ? "s" : ""}, ${dayChanges.length} file${dayChanges.length !== 1 ? "s" : ""}` : '<span class="text-muted">—</span>';
    const covCell = ti ? `${escHtml(fmtPct(ti.cov))} ${deltaSpan(ti.dCov, { suffix: "%", digits: 2 })}` : '<span class="text-muted">—</span>';
    const npuCell = ti ? `${fmtInt(ti.npu)} ${deltaSpan(ti.dNpu)}` : '<span class="text-muted">—</span>';
    const cudaCell = ti ? `${fmtInt(ti.cuda)} ${deltaSpan(ti.dCuda)}` : '<span class="text-muted">—</span>';
    const chevron = hasChanges ? '<i class="bi bi-chevron-right cbd-chevron"></i> ' : "";
    const rowAttrs = hasChanges ? ` class="cbd-day" style="cursor:pointer;" data-day="${escHtml(day)}"` : ' class="text-muted"';
    html += `<tr${rowAttrs}>
      <td>${chevron}${escHtml(day)}</td>
      <td class="text-end">${covCell}</td>
      <td class="text-end">${npuCell}</td>
      <td class="text-end">${cudaCell}</td>
      <td>${netCell}</td>
      <td>${prCell}</td>
    </tr>`;
    if (hasChanges) {
      html += `<tr class="cbd-detail" id="cbd-detail-${escHtml(day)}" data-day-detail="${escHtml(day)}" style="display:none;"><td colspan="6" class="bg-light">${renderDayDetail(dayChanges)}</td></tr>`;
    }
  }
  html += "</tbody></table></div>";
  content.innerHTML = html;
  if (firstWithChanges && state.dayOpen[firstWithChanges] === undefined) {
    state.dayOpen[firstWithChanges] = true;
  }
  Object.keys(state.dayOpen).forEach((day) => {
    if (state.dayOpen[day]) setCoverageDayOpen(day, true);
  });
}

function setCoverageDayOpen(day, open) {
  const detail = byId("cbd-detail-" + day);
  if (!detail) return;
  detail.style.display = open ? "" : "none";
  const row = document.querySelector(`.cbd-day[data-day="${day}"]`);
  if (row) {
    const chev = row.querySelector(".cbd-chevron");
    if (chev) chev.className = "bi cbd-chevron " + (open ? "bi-chevron-down" : "bi-chevron-right");
  }
  state.dayOpen[day] = open;
}

function toggleCoverageDay(day) {
  setCoverageDayOpen(day, !state.dayOpen[day]);
}

function renderDayDetail(changes) {
  const groups = new Map();
  for (const change of changes) {
    const key = change.commit || (change.pr !== null && change.pr !== undefined ? `PR#${change.pr}` : change.commit_msg || "?");
    if (!groups.has(key)) {
      groups.set(key, {
        pr: change.pr,
        pr_url: change.pr_url,
        commit: change.commit,
        commit_msg: change.commit_msg || "",
        author: change.author,
        files: [],
      });
    }
    groups.get(key).files.push(change);
  }
  let html = '<div class="p-2 day-detail-scroll"><table class="table table-sm table-wrap mb-0" style="font-size:0.82rem;">';
  for (const group of groups.values()) {
    const prUrl = safeHttpUrl(group.pr_url);
    const prLink = group.pr !== null && group.pr !== undefined ? (prUrl ? `<a href="${escHtml(prUrl)}" target="_blank" rel="noopener" class="fw-bold">#${escHtml(group.pr)}</a>` : `<span class="fw-bold">#${escHtml(group.pr)}</span>`) : "";
    const title = String(group.commit_msg || "").replace(/\s*\(#\d+\)\s*$/, "").trim();
    const author = String(group.author || "");
    const authorLink = /^[A-Za-z0-9-]+$/.test(author) ? `<span class="text-muted ms-2">by <a href="https://github.com/${encodeURIComponent(author)}" target="_blank" rel="noopener">${escHtml(author)}</a></span>` : `<span class="text-muted ms-2">by ${escHtml(author)}</span>`;
    const aggregate = {};
    for (const change of group.files) {
      const impact = change.coverage_impact || {};
      for (const key of Object.keys(impact)) aggregate[key] = (aggregate[key] || 0) + Number(impact[key] || 0);
    }
    const groupBadges = impactBadges(aggregate);
    html += `<tr class="table-light"><td colspan="3">${prLink} <span class="ms-1">${escHtml(title)}</span>${authorLink}${groupBadges.length ? `<span class="ms-2">${groupBadges.join("")}</span>` : ""}</td></tr>`;
    for (const change of group.files) {
      const ref = change.status === "removed" && change.parent_sha ? change.parent_sha : change.commit || sourceCommit();
      const shortFile = String(change.path || "").replace(/^test\/registered\//, "");
      const badges = impactBadges(change.coverage_impact || {});
      const mmBadge = change.kind === "mm_gen" ? ' <span class="badge bg-info text-dark">mm_gen</span>' : "";
      html += `<tr>
        <td class="ps-4">${fileLink(change.path, ref, shortFile)}${mmBadge}</td>
        <td>${changeStatusBadge(change.status, change.has_new_registration)} ${platformBadge(change.platform)}</td>
        <td>${badges.length ? badges.join("") : '<span class="text-muted small">no count change</span>'}</td>
      </tr>`;
    }
  }
  html += "</table></div>";
  return html;
}

// --- Recently Added Tests ----------------------------------------------------

function loadRecent() {
  if (state.recentRequested) return;
  state.recentRequested = true;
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
  if (state.recent === undefined) return;
  if (loading) loading.classList.add("d-none");
  content.classList.remove("d-none");
  const doc = state.recent;
  if (!doc) {
    setText("recent-test-count", "pending");
    content.innerHTML =
      '<div class="alert alert-info m-3 mb-0"><i class="bi bi-hourglass-split"></i> Recently Added Tests is pending: the recent-changes history file is not available in this snapshot yet. No synthetic changes are shown.</div>';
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
  const ordered = [...groups.values()].sort((a, b) => b.date.localeCompare(a.date) || String(b.commit).localeCompare(String(a.commit)));
  let html = '<div class="table-responsive" style="max-height: 500px;"><table class="table table-sm table-wrap mb-0 recent-table" style="font-size:0.85rem;">';
  html += `<thead class="table-light sticky-top"><tr>
    <th>File</th>
    <th>Status</th>
    <th>Platform</th>
    <th>Test Category</th>
    <th title="Per-file ± delta this commit applied to dashboard counts.">Coverage Impact</th>
  </tr></thead><tbody>`;
  for (const group of ordered) {
    const prUrl = safeHttpUrl(group.pr_url);
    const prLink = group.pr !== null && group.pr !== undefined ? (prUrl ? `<a href="${escHtml(prUrl)}" target="_blank" rel="noopener" class="fw-bold">#${escHtml(group.pr)}</a>` : `<span class="fw-bold">#${escHtml(group.pr)}</span>`) : "";
    const title = String(group.commit_msg || "").replace(/\s*\(#\d+\)\s*$/, "").trim();
    const author = String(group.author || "");
    const authorLink = /^[A-Za-z0-9-]+$/.test(author) ? `<a href="https://github.com/${encodeURIComponent(author)}" target="_blank" rel="noopener">${escHtml(author)}</a>` : escHtml(author);
    const aggregate = {};
    for (const file of group.files) {
      const impact = file.coverage_impact || {};
      for (const key of Object.keys(impact)) aggregate[key] = (aggregate[key] || 0) + Number(impact[key] || 0);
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
      const mmBadge = file.kind === "mm_gen" ? ' <span class="badge bg-info text-dark">mm_gen</span>' : "";
      html += `<tr>
        <td class="ps-3">${fileLink(file.path, ref)}${mmBadge}</td>
        <td>${changeStatusBadge(file.status, file.has_new_registration)}</td>
        <td>${platformBadge(file.platform)}</td>
        <td><span class="text-muted small" title="Test category is not collected in this Coverage snapshot">—</span></td>
        <td>${impactBadges(file.coverage_impact || {}).join("") || '<span class="text-muted small">no count change</span>'}</td>
      </tr>`;
    }
  }
  html += "</tbody></table></div>";
  content.innerHTML = html;
}

// --- Roadmap -----------------------------------------------------------------

function renderRoadmap(data) {
  const gap = data.npu_gap;
  setText("roadmap-gap-count", Array.isArray(gap) ? String(gap.length) : "pending");
}

// --- events + boot -----------------------------------------------------------

function bindEvents() {
  const shot = byId("overview-shot");
  if (shot) {
    shot.disabled = true;
    shot.addEventListener("click", copyOverviewImage);
  }
  const backendToggle = byId("backend-toggle-details");
  if (backendToggle) backendToggle.addEventListener("click", () => setBackendDetailsVisible(!state.backendDetails));
  const tiersToggle = byId("tiers-toggle-details");
  if (tiersToggle) tiersToggle.addEventListener("click", () => setTierDetailsVisible(!state.tierDetails));
  const folderFilter = byId("folder-filter");
  if (folderFilter) folderFilter.addEventListener("input", applyFolderFilter);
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
      const row = target.closest("tr.cbd-day");
      if (row) toggleCoverageDay(row.getAttribute("data-day"));
    });
  }
}

bindEvents();
loadOverview();
