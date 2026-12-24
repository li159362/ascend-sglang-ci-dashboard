/* Day-0 page controller.
 *
 * Mirrors the AMD Day-0 Models page structure (header, collapsible Signals,
 * summary cards, dark Models table header with family/status filters, and a
 * methodology footnote) while staying NPU-only and pending-aware.
 *
 * Data: `api/day0/status.json` (fetched through window.AppShell.appUrl so the
 * configured base path is respected). The page never invents a model list:
 * `available: false` plus P-01..P-03 pending inputs renders the empty/pending
 * state and the recipe-parser readiness card. No external scripts or network
 * calls; all assets are local.
 */

const config = (typeof window !== "undefined" && window.APP_CONFIG) || {};
const state = {
  data: null,
  family: "",
  status: "",
  opened: new Set(),
  request: 0,
};

const STATUS_META = {
  passing: { label: "passing", cls: "day0-status--passing", icon: "bi-check-circle-fill", title: "All model-dedicated CI results pass" },
  failing: { label: "failing", cls: "day0-status--failing", icon: "bi-x-circle-fill", title: "At least one model-dedicated CI job fails" },
  no_result: { label: "no result", cls: "day0-status--no-result", icon: "bi-dash-circle", title: "Jobs exist but none produced a pass/fail result" },
  shared_only: { label: "shared only", cls: "day0-status--shared-only", icon: "bi-people", title: "Only shared/generic CI coverage; no model-dedicated job" },
  not_scheduled: { label: "not scheduled", cls: "day0-status--not-scheduled", icon: "bi-pause-circle", title: "Mapped CI suites have no job in the window" },
  untested: { label: "untested", cls: "day0-status--untested", icon: "bi-question-circle", title: "No CI suite mapping configured for this model" },
  in_progress: { label: "in progress", cls: "day0-status--in-progress", icon: "bi-hourglass-split", title: "A model CI job is running" },
  none: { label: "none", cls: "day0-status--none", icon: "bi-slash-circle", title: "CI data source is unavailable" },
  unknown: { label: "unknown", cls: "day0-status--unknown", icon: "bi-question-circle", title: "Status could not be determined" },
  pending: { label: "pending", cls: "day0-status--pending", icon: "bi-hourglass", title: "Waiting for business confirmation (P-01/P-02)" },
};

const SIGNAL_META = {
  missing_image: { cls: "alert-info", icon: "bi-image", label: "Recipe image not declared (non-blocking)" },
  ci_failing: { cls: "alert-warning", icon: "bi-x-circle-fill", label: "Model CI jobs failing" },
  coverage_gap: { cls: "alert-warning", icon: "bi-grid-3x3-gap", label: "Recipe cells without CI coverage" },
  missing_recipe_cell: { cls: "alert-warning", icon: "bi-grid-3x3-gap", label: "Missing recipe cell" },
  checkpoint_pending: { cls: "alert-light border", icon: "bi-box", label: "Checkpoint pending" },
  stale_data: { cls: "alert-warning", icon: "bi-clock-history", label: "Stale data" },
  other: { cls: "alert-light border", icon: "bi-info-circle", label: "Other" },
};

const PENDING_FALLBACK = {
  model_list: {
    id: "P-01",
    label: "Model list",
    description: "Which models, families, variants and aliases should Day-0 show? No recipe model is added automatically.",
  },
  workflows: {
    id: "P-02",
    label: "Workflows",
    description: "Which workflows feed Day-0, and how do jobs map through suites to models? Model CI statuses stay pending.",
  },
  checkpoint_source: {
    id: "P-03",
    label: "Checkpoint list/source",
    description: "Fixed checkpoint list/source; links only, with no download or availability verification.",
  },
};

const IMAGE_MISSING_NOTE = "recipe 未声明";

/* --- small helpers -------------------------------------------------------- */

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

function escapeHtml(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeUrl(value) {
  if (typeof value !== "string" || !value.trim()) return null;
  try {
    const url = new URL(value.trim(), window.location.href);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    return url.href;
  } catch (error) {
    return null;
  }
}

function link(url, text, extra) {
  const safe = safeUrl(url);
  if (!safe) return escapeHtml(text);
  return `<a href="${escapeHtml(safe)}" target="_blank" rel="noopener"${extra ? " " + extra : ""}>${escapeHtml(text)}</a>`;
}

function bool(value) {
  return value === true;
}

function intOrNull(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function statusMeta(status) {
  return STATUS_META[status] || { label: String(status || "unknown"), cls: "day0-status--unknown", icon: "bi-question-circle", title: "" };
}

function statusBadge(status, title) {
  const meta = statusMeta(status);
  const label = escapeHtml(meta.label);
  return `<span class="badge day0-status ${meta.cls}" title="${escapeHtml(title || meta.title || meta.label)}"><i class="bi ${meta.icon}"></i> ${label}</span>`;
}

function imageNote(image) {
  if (!image || typeof image !== "object") return IMAGE_MISSING_NOTE;
  if (typeof image.note === "string" && image.note.trim()) return image.note.trim();
  return image.status === "pending" ? "pending" : IMAGE_MISSING_NOTE;
}

function recipeUrl(file) {
  if (typeof file !== "string" || !file) return null;
  const sources = (state.data && state.data.sources) || {};
  const repo = sources.recipe_repo || "sgl-project/sglang";
  const commit = (state.data && state.data.source && state.data.source.commit) || "main";
  return `https://github.com/${repo}/blob/${commit}/${file}`;
}

function modelName(key) {
  const models = (state.data && state.data.models) || [];
  const found = models.find((item) => item && item.key === key);
  return found ? found.name || key : key;
}

/* --- fetch / states ------------------------------------------------------- */

async function loadStatus() {
  const request = ++state.request;
  showLoading();
  try {
    const response = await fetch(apiUrl("/api/day0/status.json"), { cache: "no-store" });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}${response.status === 404 ? " (status.json has not been published yet)" : ""}`);
    }
    let data;
    try {
      data = await response.json();
    } catch (error) {
      throw new Error("the published status.json is not valid JSON");
    }
    if (request !== state.request) return;
    render(data);
  } catch (error) {
    if (request !== state.request) return;
    showError(error && error.message ? error.message : "request failed");
  }
}

function showLoading() {
  const loading = el("day0-loading");
  const errorBox = el("day0-error");
  const content = el("day0-content");
  if (loading) loading.classList.remove("d-none");
  if (errorBox) {
    errorBox.classList.add("d-none");
    errorBox.innerHTML = "";
  }
  if (content) content.classList.add("d-none");
}

function showError(message) {
  const loading = el("day0-loading");
  const errorBox = el("day0-error");
  const content = el("day0-content");
  if (loading) loading.classList.add("d-none");
  if (content) content.classList.add("d-none");
  if (!errorBox) return;
  errorBox.classList.remove("d-none");
  errorBox.innerHTML = `
    <div class="d-flex align-items-start gap-2">
      <i class="bi bi-exclamation-triangle mt-1"></i>
      <div>
        <strong>Could not load the Day-0 readiness data.</strong>
        <span>${escapeHtml(message)}</span>
        <div class="small text-muted mt-1">The model list (P-01), workflows (P-02) and checkpoint source (P-03) are still pending business confirmation, so no model readiness is claimed.</div>
        <button type="button" class="btn btn-outline-secondary btn-sm mt-2" id="day0-retry"><i class="bi bi-arrow-clockwise"></i> Retry</button>
      </div>
    </div>`;
  const retry = el("day0-retry");
  if (retry) retry.addEventListener("click", loadStatus);
}

/* --- pending panel / header ---------------------------------------------- */

function renderPending(doc) {
  const panel = el("day0-pending");
  if (!panel) return;
  const details = Array.isArray(doc.pending_details) ? doc.pending_details : [];
  const pendingKeys = Array.isArray(doc.pending) ? doc.pending : [];
  const items = details.length
    ? details
    : pendingKeys.map((key) => {
        const fallback = PENDING_FALLBACK[key] || { id: "", label: String(key) };
        return { ...fallback, key };
      });
  const pendingSentence = el("day0-pending-inputs");
  if (pendingSentence) {
    pendingSentence.textContent = items.length
      ? `Pending inputs: ${items
          .map((item) => {
            const fallback = PENDING_FALLBACK[item.key] || {};
            const id = item.id || fallback.id || "";
            const title = item.label || item.title || fallback.label || item.key || "Pending";
            return id ? `${String(title).toLowerCase()} (${id})` : String(title).toLowerCase();
          })
          .join(", ")}.`
      : "No pending business inputs remain.";
  }
  if (!items.length) {
    panel.classList.add("d-none");
    return;
  }
  panel.classList.remove("d-none");
  const intro = el("day0-pending-intro");
  if (intro) {
    const onlyCheckpointPending = items.length === 1 && items[0].key === "checkpoint_source";
    intro.textContent = onlyCheckpointPending
      ? "Checkpoint list/source is still awaiting business confirmation. Until it is confirmed, checkpoint coverage is not claimed; the model list and CI statuses shown on this page use the confirmed configuration."
      : "These inputs are required before model readiness can be computed. Until they are confirmed, no model list, CI status or checkpoint coverage is claimed on this page.";
  }
  const badge = el("day0-pending-badge");
  if (badge) {
    badge.textContent = items.map((item) => item.id || (PENDING_FALLBACK[item.key] || {}).id || "").filter(Boolean).join(" · ");
  }
  const box = el("day0-pending-items");
  if (box) {
    box.innerHTML = items
      .map((item) => {
        const fallback = PENDING_FALLBACK[item.key] || {};
        const id = item.id || fallback.id || "";
        const title = item.label || item.title || fallback.label || item.key || "Pending";
        const desc = item.description || fallback.description || "Pending business confirmation.";
        const handling = item.current_handling
          ? `<p class="small text-muted mb-0 mt-1"><span class="fw-semibold">Current handling:</span> ${escapeHtml(item.current_handling)}</p>`
          : "";
        return `<div class="col-md-4"><div class="day0-pending-item h-100">
          <div class="d-flex align-items-center gap-2 mb-1"><span class="badge bg-warning text-dark">${escapeHtml(id)}</span><strong>${escapeHtml(title)}</strong></div>
          <p class="small text-muted mb-0">${escapeHtml(desc)}</p>${handling}
        </div></div>`;
      })
      .join("");
  }
}

function renderHeader(doc) {
  const rules = (doc.rules && doc.rules.status) || {};
  const windowDays = intOrNull(rules.window_days) || 14;
  document.querySelectorAll("[data-window-days]").forEach((node) => {
    node.textContent = String(windowDays);
  });
  const badge = el("day0-window-badge");
  if (badge) badge.hidden = false;
  const recipeLink = el("day0-recipe-source");
  if (recipeLink) {
    const url = safeUrl((doc.sources && doc.sources.recipe_tree_url) || "");
    if (url) {
      recipeLink.href = url;
      recipeLink.hidden = false;
    } else {
      recipeLink.hidden = true;
    }
  }
  const statusLink = el("day0-status-link");
  if (statusLink) {
    statusLink.href = apiUrl("/api/day0/status.json");
    statusLink.hidden = false;
  }
  if (window.AppShell && typeof window.AppShell.setUpdatedAt === "function") {
    window.AppShell.setUpdatedAt(doc.generated_at);
  }
}

/* --- signals -------------------------------------------------------------- */

function renderSignals(doc) {
  const box = el("day0-signals");
  if (!box) return;
  const warnings = Array.isArray(doc.warnings) ? doc.warnings : [];
  const signals = Array.isArray(doc.signals) ? doc.signals : [];
  const modules = doc.modules || {};
  const pending = (modules.signals && modules.signals.status === "pending") || false;

  const warningHtml = warnings
    .map(
      (warning) =>
        `<div class="alert alert-warning py-1 px-2 mb-1"><i class="bi bi-exclamation-triangle-fill"></i> <strong>${escapeHtml(warning.code || "WARNING")}</strong>: ${escapeHtml(warning.message || "")}</div>`
    )
    .join("");

  if (!signals.length) {
    const body = pending
      ? `<div class="alert alert-info py-1 px-2 mb-1"><i class="bi bi-hourglass-split"></i> Signals are rule-based and stay pending until the model list and CI workflow mapping are confirmed (P-01/P-02). No signal is inferred from empty data.</div>`
      : `<div class="alert alert-light border py-1 px-2 mb-1"><i class="bi bi-check2-circle"></i> No rule-based signals for the configured models.</div>`;
    box.innerHTML = `${warningHtml}<details class="day0-signals"><summary class="small text-muted mb-1" style="cursor: pointer;"><strong>Signals</strong> <span class="badge bg-light text-dark border fw-normal">${pending ? "pending" : "none"}</span></summary>${body}</details>`;
    return;
  }

  const typeOrder = [
    "ci_failing",
    "coverage_gap",
    "missing_image",
    "missing_recipe_cell",
    "checkpoint_pending",
    "stale_data",
    "other",
  ];
  const types = Array.from(new Set(signals.map((signal) => signal.type || "other"))).sort(
    (a, b) => {
      const ia = typeOrder.indexOf(a);
      const ib = typeOrder.indexOf(b);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    }
  );
  const lines = [];
  for (const type of types) {
    const meta = SIGNAL_META[type] || SIGNAL_META.other;
    const members = signals.filter((signal) => (signal.type || "other") === type);
    const byModel = new Map();
    for (const signal of members) {
      const key = signal.model || "__global__";
      if (!byModel.has(key)) byModel.set(key, []);
      byModel.get(key).push(signal);
    }
    if (byModel.has("__global__")) {
      for (const signal of byModel.get("__global__")) {
        lines.push(
          `<div class="alert ${meta.cls} py-1 px-2 mb-1"><i class="bi ${meta.icon}"></i> ${escapeHtml(signal.message || meta.label)}</div>`
        );
      }
      byModel.delete("__global__");
    }
    if (!byModel.size) continue;
    const chips = Array.from(byModel.entries())
      .map(([key, group]) => {
        const count = group[0] && intOrNull(group[0].count) != null ? group[0].count : group.length;
        const title = group.map((signal) => signal.message || "").join("\n");
        return `<a href="#day0-row-${escapeHtml(key)}" class="badge bg-white text-dark border text-decoration-none fw-normal day0-signal-chip" data-focus-model="${escapeHtml(key)}" title="${escapeHtml(title)}">${escapeHtml(modelName(key))}${count ? ` (${escapeHtml(count)})` : ""}</a>`;
      })
      .join(" ");
    lines.push(
      `<div class="alert ${meta.cls} py-1 px-2 mb-1"><i class="bi ${meta.icon}"></i> <strong>${escapeHtml(meta.label)}:</strong> ${chips}</div>`
    );
  }
  const warningCount = signals.filter((signal) => signal.severity === "warning" || signal.severity === "error").length;
  const noteCount = signals.length - warningCount;
  const counts = [
    warningCount ? `${warningCount} warning${warningCount === 1 ? "" : "s"}` : "",
    noteCount ? `${noteCount} note${noteCount === 1 ? "" : "s"}` : "",
  ]
    .filter(Boolean)
    .join(", ");
  box.innerHTML = `${warningHtml}<details class="day0-signals"><summary class="small text-muted mb-1" style="cursor: pointer;"><strong>Signals</strong> <span class="text-muted">${escapeHtml(counts)}</span></summary>${lines.join("")}</details>`;
}

/* --- summary cards -------------------------------------------------------- */

function statCard(valueHtml, label, detailHtml, cls) {
  return `<div class="col-6 col-md-4 col-xl"><div class="card h-100 day0-stat-card"><div class="card-body py-2">
    <div class="fs-4 fw-bold ${cls || ""}">${valueHtml}</div>
    <div class="small fw-bold">${escapeHtml(label)}</div>
    <div class="small text-muted">${detailHtml}</div>
  </div></div></div>`;
}

function renderSummary(doc) {
  const box = el("day0-summary");
  if (!box) return;
  const s = doc.summary || {};
  const modules = doc.modules || {};
  const families = Array.isArray(doc.families) ? doc.families : [];
  const models = Array.isArray(doc.models) ? doc.models : [];

  let modelsValue = "&mdash;";
  let modelsDetail = "Pending model list (P-01)";
  if (intOrNull(s.models) != null) {
    modelsValue = escapeHtml(String(s.models));
    if (families.length) {
      modelsDetail = families
        .map((family) => `${escapeHtml(family)} ${escapeHtml(String(models.filter((m) => m && m.family === family).length))}`)
        .join(" &middot; ");
    } else {
      modelsDetail = "no families configured";
    }
  }

  let ciValue = "&mdash;";
  let ciDetail = modules.ci && modules.ci.status === "unavailable"
    ? "CI data source unavailable"
    : "Pending workflows (P-02)";
  let ciCls = "";
  const ci = s.ci || {};
  if (intOrNull(ci.jobs_passing) != null && intOrNull(ci.jobs_rated) != null) {
    if (ci.jobs_rated > 0) {
      ciValue = `${escapeHtml(String(ci.jobs_passing))}/${escapeHtml(String(ci.jobs_rated))}`;
      const rate = intOrNull(ci.pass_rate);
      ciDetail = `${escapeHtml(rate == null ? "—" : String(rate))}% pass rate on model CI jobs`;
      ciCls = rate === 100 ? "text-success" : rate === 0 ? "text-danger" : "text-warning";
    } else {
      ciDetail = "no model CI job results in the window";
    }
  }

  let deployValue = "&mdash;";
  let deployDetail = "Deployment mapping pending";
  if (intOrNull(s.deployable) != null) {
    deployValue = escapeHtml(String(s.deployable));
    deployDetail = "deployable on NPU";
  }

  let checkpointValue = "&mdash;";
  let checkpointDetail = "Pending checkpoint list/source (P-03)";
  if (intOrNull(s.with_checkpoint) != null) {
    checkpointValue = escapeHtml(String(s.with_checkpoint));
    checkpointDetail = "models with configured checkpoint links (not download-verified)";
  }

  let cellsValue = "&mdash;";
  let cellsDetail = "Pending model list (P-01)";
  let cellsCls = "";
  const rc = s.required_cells || {};
  if (intOrNull(rc.covered) != null && intOrNull(rc.total) != null) {
    cellsValue = `${escapeHtml(String(rc.covered))}/${escapeHtml(String(rc.total))}`;
    const missing = intOrNull(rc.missing) || 0;
    cellsDetail = `${escapeHtml(String(missing))} gap${missing === 1 ? "" : "s"} in mapped CI coverage`;
    cellsCls = missing === 0 ? "text-success" : "text-warning";
  } else if (intOrNull(rc.total) != null) {
    cellsDetail = `${escapeHtml(String(rc.total))} required recipe cell${rc.total === 1 ? "" : "s"}; CI coverage pending (P-02)`;
  }

  box.innerHTML = [
    statCard(modelsValue, "models tracked", modelsDetail),
    statCard(ciValue, "CI passing", ciDetail, ciCls),
    statCard(deployValue, "deployable", deployDetail),
    statCard(checkpointValue, "checkpoints", checkpointDetail),
    statCard(cellsValue, "recipe cells", cellsDetail, cellsCls),
  ].join("");
}

/* --- filters and model table --------------------------------------------- */

function renderFamilyButtons(doc) {
  const box = el("day0-families");
  if (!box) return;
  const families = ["", ...((doc && doc.families) || [])];
  const disabled = !(doc && doc.available);
  box.innerHTML = families
    .map((family) => {
      const active = family === state.family;
      const label = family || "All";
      return `<button type="button" class="btn ${active ? "btn-light" : "btn-outline-light"}" data-family="${escapeHtml(family)}" aria-pressed="${active ? "true" : "false"}"${disabled ? " disabled" : ""}>${escapeHtml(label)}</button>`;
    })
    .join("");
}

function renderFilters(doc) {
  const select = el("day0-status");
  if (select) {
    const counts = (doc.summary && doc.summary.by_status) || {};
    const statuses = Array.isArray(doc.statuses) ? doc.statuses : Object.keys(STATUS_META);
    const options = statuses
      .filter((status) => intOrNull(counts[status]) != null && counts[status] > 0)
      .map((status) => {
        const meta = statusMeta(status);
        return `<option value="${escapeHtml(status)}">${escapeHtml(meta.label)} (${escapeHtml(String(counts[status]))})</option>`;
      });
    select.innerHTML = '<option value="">All statuses</option>' + options.join("");
    if (bool(doc.available)) {
      select.disabled = false;
      select.value = options.some((option) => option.includes(`value="${state.status}"`)) ? state.status : "";
      if (select.value !== state.status) state.status = select.value;
    } else {
      select.disabled = true;
      select.value = "";
      state.status = "";
    }
  }
  renderFamilyButtons(doc);
}

function visibleModels() {
  const models = (state.data && state.data.models) || [];
  return models.filter((m) => {
    if (!m || typeof m !== "object") return false;
    if (state.family && m.family !== state.family) return false;
    if (state.status && m.status !== state.status) return false;
    return true;
  });
}

function setModelsEmpty(empty) {
  const emptyBox = el("day0-empty-state");
  const tableWrap = el("day0-table-wrap");
  if (emptyBox) emptyBox.classList.toggle("d-none", !empty);
  if (tableWrap) tableWrap.classList.toggle("d-none", empty);
}

function renderTable() {
  const tbody = el("day0-rows");
  if (!tbody || !state.data) return;
  const doc = state.data;
  if (!bool(doc.available) || !(doc.models || []).length) {
    tbody.innerHTML = "";
    setModelsEmpty(true);
    return;
  }
  setModelsEmpty(false);
  const models = visibleModels();
  if (!models.length) {
    tbody.innerHTML = '<tr><td colspan="7" class="text-muted py-4 text-center">No model matches the filters.</td></tr>';
    return;
  }
  const families = Array.isArray(doc.families) && doc.families.length
    ? doc.families
    : Array.from(new Set(models.map((m) => m.family).filter(Boolean)));
  const rows = [];
  for (const family of families) {
    const members = models.filter((m) => m.family === family);
    if (!members.length) continue;
    rows.push(
      `<tr class="table-light"><td colspan="7" class="fw-bold">${escapeHtml(family)} <span class="text-muted fw-normal small">${escapeHtml(String(members.length))} model${members.length === 1 ? "" : "s"}</span></td></tr>`
    );
    for (const m of members) {
      const open = state.opened.has(m.key);
      rows.push(
        `<tr id="day0-row-${escapeHtml(m.key)}" class="day0-model-row" data-key="${escapeHtml(m.key)}" tabindex="0" role="button" aria-expanded="${open ? "true" : "false"}">
          <td>${modelCell(m)}</td>
          <td>${ciPassCell(m)}</td>
          <td>${ciCoverageCell(m)}</td>
          <td>${recipeImageCell(m)}</td>
          <td>${recipeNpuCell(m)}</td>
          <td>${checkpointsCell(m)}</td>
          <td><i class="bi ${open ? "bi-chevron-up" : "bi-chevron-down"} text-muted"></i></td>
        </tr>`
      );
      if (open) {
        rows.push(
          `<tr class="day0-detail"><td colspan="7" class="bg-light">${detailHtml(m)}</td></tr>`
        );
      }
    }
  }
  tbody.innerHTML = rows.join("");
}

function toggleModel(key) {
  if (state.opened.has(key)) state.opened.delete(key);
  else state.opened.add(key);
  renderTable();
}

function focusModel(key) {
  state.family = "";
  state.status = "";
  state.opened.add(key);
  renderFilters(state.data);
  renderTable();
  const row = el(`day0-row-${key}`);
  if (row && row.scrollIntoView) row.scrollIntoView({ block: "start", behavior: "smooth" });
  if (row && row.focus) row.focus({ preventScroll: true });
}

function modelCell(m) {
  const variants = m.variants ? ` <span class="text-muted fw-normal">${escapeHtml(m.variants)}</span>` : "";
  const aliases = Array.isArray(m.aliases) && m.aliases.length
    ? `<div class="small text-muted">aliases: ${escapeHtml(m.aliases.join(", "))}</div>`
    : "";
  return `<div><span class="fw-bold">${escapeHtml(m.name || m.key)}</span>${variants}</div>
    <div class="small text-muted">${escapeHtml(m.key || "")}</div>${aliases}
    <div class="mt-1">${statusBadge(m.status, m.status_detail)}</div>`;
}

function ciPassCell(m) {
  const ci = m.ci || {};
  const field = (m.fields_status || {}).ci;
  if (field === "pending" || m.status === "pending") {
    return `${statusBadge("pending")}<div class="small text-muted mt-1">Workflow mapping pending (P-02)</div>`;
  }
  const rate = intOrNull(ci.pass_rate);
  const rated = intOrNull(ci.jobs_total);
  if (rate != null && rated != null && rated > 0) {
    const cls = rate === 100 ? "day0-pass--ok" : rate === 0 ? "day0-pass--bad" : "day0-pass--warn";
    const shown = Number.isInteger(rate) ? String(rate) : rate.toFixed(1);
    const observed = intOrNull(ci.jobs_observed);
    const extra = observed != null && observed > rated ? `; ${observed - rated} with no result` : "";
    return `<span class="badge day0-pass ${cls}">${escapeHtml(shown)}% pass</span>
      <div class="small text-muted mt-1">${escapeHtml(String(ci.jobs_passed == null ? "—" : ci.jobs_passed))} of ${escapeHtml(String(rated))} model job${rated === 1 ? "" : "s"} pass${escapeHtml(extra)}</div>`;
  }
  return `${statusBadge(m.status, m.status_detail)}<div class="small text-muted mt-1">${escapeHtml(m.status_detail || "")}</div>`;
}

function ciCoverageCell(m) {
  const recipe = m.recipe || {};
  const cells = Array.isArray(recipe.required_cells) ? recipe.required_cells : [];
  if (!cells.length) {
    if (recipe.status === "missing") return '<span class="text-muted small">No recipe matched</span>';
    if (recipe.status === "pending") return `${statusBadge("pending")}<div class="small text-muted mt-1">Recipe parser unavailable</div>`;
    return '<span class="text-muted">—</span>';
  }
  const total = cells.length;
  const covered = cells.filter((cell) => cell.status === "covered").length;
  const missing = cells.filter((cell) => cell.status === "missing").length;
  const pending = cells.filter((cell) => cell.status === "pending").length;
  const field = (m.fields_status || {}).ci;
  let head;
  let detail = [];
  if (field === "pending" || pending === total) {
    head = `${statusBadge("pending")} <span class="small text-muted">${escapeHtml(String(total))} required recipe cell${total === 1 ? "" : "s"}</span>`;
    detail.push(m.status === "pending" ? "CI workflow mapping pending (P-02)" : "CI coverage pending");
  } else if (!covered && !missing) {
    head = `<span class="text-muted">—</span>`;
    detail.push(`${total} required recipe cell${total === 1 ? "" : "s"}`);
  } else {
    head = `<span class="fw-bold ${missing ? "text-warning" : "text-success"}">${covered}/${total} required cells covered</span>`;
    if (missing) detail.push(`${missing} gap${missing === 1 ? "" : "s"}`);
    if (pending) detail.push(`${pending} pending`);
  }
  const groups = Array.isArray((m.ci || {}).groups) ? m.ci.groups : [];
  if (groups.length) detail.push(`CI groups: ${groups.join(", ")}`);
  const coverageNote = pending && pending !== total ? " Some coverage is pending." : "";
  return `${head}${detail.length ? `<div class="small text-muted mt-1">${escapeHtml(detail.join(" · "))}${escapeHtml(coverageNote)}</div>` : ""}`;
}

function recipeImageCell(m) {
  const recipe = m.recipe || {};
  if (recipe.status === "missing") return '<span class="text-muted">—</span>';
  if (recipe.status === "pending") return `${statusBadge("pending")}<div class="small text-muted mt-1">Recipe parser unavailable</div>`;
  const images = recipe.image || {};
  const lines = [];
  for (const hw of ["a3", "a5"]) {
    const image = images[hw] || {};
    const label = hw.toUpperCase();
    if (typeof image.value === "string" && image.value) {
      lines.push(`<div class="day0-image-line"><span class="badge bg-light text-dark border fw-normal">${label}</span> <code class="day0-image" title="${escapeHtml(image.value)}">${escapeHtml(image.value)}</code></div>`);
    } else {
      lines.push(`<div class="small text-muted"><span class="badge bg-light text-dark border fw-normal">${label}</span> ${escapeHtml(imageNote(image))}</div>`);
    }
  }
  return lines.join("");
}

function recipeNpuCell(m) {
  const recipe = m.recipe || {};
  const hws = new Set();
  for (const cell of recipe.required_cells || []) {
    if (cell && (cell.hw === "a3" || cell.hw === "a5")) hws.add(cell.hw);
  }
  for (const hw of ["a3", "a5"]) {
    const image = (recipe.image || {})[hw];
    if (image && image.value) hws.add(hw);
  }
  if (!hws.size) return '<span class="text-muted">—</span>';
  return ["a3", "a5"]
    .filter((hw) => hws.has(hw))
    .map((hw) => `<span class="badge bg-light text-dark border fw-normal me-1">${hw.toUpperCase()}</span>`)
    .join("");
}

function checkpointsCell(m) {
  const field = (m.fields_status || {}).checkpoints;
  if (field === "pending") {
    return `${statusBadge("pending")}<div class="small text-muted mt-1">Checkpoint list/source pending (P-03)</div>`;
  }
  const items = Array.isArray(m.checkpoints) ? m.checkpoints : [];
  if (!items.length) return '<span class="text-muted">—</span>';
  return items
    .slice(0, 3)
    .map((item) => {
      const label = item.id || item.url || "checkpoint";
      return `<div class="small">${item.url ? link(item.url, label) : escapeHtml(label)}</div>`;
    })
    .join("") + (items.length > 3 ? `<div class="small text-muted">+${items.length - 3} more</div>` : "");
}

/* --- expanded model detail ------------------------------------------------ */

function coverageMatrixHtml(m) {
  const matrix = (m.ci || {}).coverage_matrix || {};
  const hws = Object.keys(matrix);
  if (!hws.length) return '<div class="text-muted small">No required recipe cells to map.</div>';
  const quants = Array.from(new Set(hws.flatMap((hw) => Object.keys(matrix[hw] || {}))));
  const head = quants.map((quant) => `<th class="text-nowrap">${escapeHtml(quant)}</th>`).join("");
  const rows = hws
    .map((hw) => {
      const cells = quants
        .map((quant) => {
          const status = (matrix[hw] || {})[quant];
          if (!status) return '<td class="text-muted">—</td>';
          return `<td>${statusBadge(status, `Required cell coverage: ${status}`)}</td>`;
        })
        .join("");
      return `<tr><th class="text-nowrap">${escapeHtml(hw)}</th>${cells}</tr>`;
    })
    .join("");
  return `<div class="table-responsive"><table class="table table-sm table-bordered mb-0 day0-matrix"><thead class="table-light"><tr><th>HW</th>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
}

function requiredCellsTable(m) {
  const cells = (m.recipe || {}).required_cells || [];
  if (!cells.length) return '<div class="text-muted small">No required recipe cells matched.</div>';
  const rows = cells
    .map((cell) => {
      const extra = cell.extra && Object.keys(cell.extra).length
        ? Object.entries(cell.extra).map(([key, value]) => `${key}=${value}`).join(", ")
        : "";
      const verified = cell.verified === true ? "yes" : cell.verified === false ? "no" : "—";
      const suites = Array.isArray(cell.suites) && cell.suites.length ? cell.suites.join(", ") : "—";
      return `<tr>
        <td>${escapeHtml(String(cell.hw || "—").toUpperCase())}</td>
        <td>${escapeHtml(cell.variant || "—")}</td>
        <td>${escapeHtml(cell.quant || "—")}</td>
        <td>${escapeHtml(cell.strategy || "—")}</td>
        <td>${escapeHtml(cell.nodes || "—")}</td>
        <td class="small">${escapeHtml(extra || "—")}</td>
        <td>${escapeHtml(verified)}</td>
        <td>${statusBadge(cell.status || "unknown")}</td>
        <td class="small">${escapeHtml(suites)}</td>
      </tr>`;
    })
    .join("");
  return `<div class="table-responsive"><table class="table table-sm mb-0 day0-detail-table"><thead class="table-light"><tr><th>HW</th><th>Variant</th><th>Quant</th><th>Strategy</th><th>Nodes</th><th>Extra</th><th>Verified</th><th>CI</th><th>Suites</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

function ciJobsTable(m) {
  const jobs = (m.ci || {}).jobs || [];
  if (!jobs.length) {
    if ((m.ci || {}).mapping_status === "pending") return '<div class="text-muted small">CI jobs are not loaded while workflows are pending (P-02).</div>';
    return '<div class="text-muted small">No mapped CI job result in the window.</div>';
  }
  const rows = jobs
    .map(
      (job) => `<tr>
        <td>${job.html_url ? link(job.html_url, job.suite || "job") : escapeHtml(job.suite || "job")}<div class="small text-muted">${escapeHtml(job.workflow || "")}${job.scope === "shared" ? " · shared" : ""}</div></td>
        <td>${escapeHtml(String(job.hardware || "—").toUpperCase())}</td>
        <td>${statusBadge(job.verdict || job.status || "unknown")}</td>
        <td class="small">${escapeHtml(job.scope === "shared" ? "coverage only" : "model CI")}</td>
        <td class="small text-nowrap">${escapeHtml(job.completed_at || job.created_at || "—")}</td>
      </tr>`
    )
    .join("");
  return `<div class="table-responsive"><table class="table table-sm mb-0 day0-detail-table"><thead class="table-light"><tr><th>Job / workflow</th><th>HW</th><th>Result</th><th>Scope</th><th>Completed</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

function recipeInfoHtml(m) {
  const recipe = m.recipe || {};
  const files = Array.isArray(recipe.files) ? recipe.files : [];
  const fileLinks = files.length
    ? files.map((file) => link(recipeUrl(file), file)).join("<br>")
    : '<span class="text-muted">none</span>';
  const hardware = Array.isArray(recipe.supported_hardware) && recipe.supported_hardware.length
    ? recipe.supported_hardware.map((hw) => `<span class="badge bg-light text-dark border fw-normal me-1">${escapeHtml(String(hw).toUpperCase())}</span>`).join("")
    : '<span class="text-muted">—</span>';
  const images = recipe.image || {};
  const imageLines = ["a3", "a5"]
    .map((hw) => {
      const image = images[hw] || {};
      if (image.value) {
        return `<div><span class="badge bg-light text-dark border fw-normal">${hw.toUpperCase()}</span> <code class="day0-image" title="${escapeHtml(image.value)}">${escapeHtml(image.value)}</code> <span class="small text-muted">source: ${escapeHtml(image.source || "recipe")}</span></div>`;
      }
      return `<div><span class="badge bg-light text-dark border fw-normal">${hw.toUpperCase()}</span> <span class="small text-muted">${escapeHtml(imageNote(image))} (source: ${escapeHtml(image.source || "unknown")})</span></div>`;
    })
    .join("");
  const runMode = recipe.run_mode && recipe.run_mode !== "unknown"
    ? escapeHtml(recipe.run_mode)
    : '<span class="text-muted">unknown</span>';
  const cookbook = recipe.cookbook_url ? link(recipe.cookbook_url, "cookbook recipe source") : '<span class="text-muted">—</span>';
  return `<div class="small">
    <div><strong>Recipe files:</strong><br>${fileLinks}</div>
    <div class="mt-2"><strong>Cookbook:</strong> ${cookbook}</div>
    <div class="mt-2"><strong>Supported hardware (recipe):</strong> ${hardware}</div>
    <div class="mt-2"><strong>Run mode (recipe):</strong> ${runMode}</div>
    <div class="mt-2"><strong>Recipe image:</strong>${imageLines}</div>
  </div>`;
}

function checkpointsDetailHtml(m) {
  const field = (m.fields_status || {}).checkpoints;
  if (field === "pending") return '<div class="text-muted small">Checkpoint list/source is pending business confirmation (P-03). Recipe <code>modelNames</code> candidates are parser readiness info only and are not used here.</div>';
  const items = Array.isArray(m.checkpoints) ? m.checkpoints : [];
  if (!items.length) return '<div class="text-muted small">No checkpoint links configured for this model.</div>';
  return `<ul class="list-unstyled mb-0 small">${items
    .map((item) => {
      const label = item.id || item.url || "checkpoint";
      return `<li>${item.url ? link(item.url, label) : escapeHtml(label)} <span class="small text-muted">${escapeHtml(item.source || "unknown")} · ${escapeHtml(item.status || "pending")}</span></li>`;
    })
    .join("")}</ul>`;
}

function modelSignalsHtml(m) {
  const signals = Array.isArray(m.signals) ? m.signals : [];
  if (!signals.length) return '<span class="text-muted">none</span>';
  return signals
    .map((signal) => {
      const meta = SIGNAL_META[signal.type] || SIGNAL_META.other;
      return `<div class="small"><i class="bi ${meta.icon}"></i> ${escapeHtml(signal.message || meta.label)}</div>`;
    })
    .join("");
}

function detailHtml(m) {
  return `<div class="row g-3 py-2" style="font-size: 0.83rem;">
    <div class="col-12">
      <div class="fw-bold mb-1">Status detail</div>
      <div class="small">${statusBadge(m.status, m.status_detail)} ${escapeHtml(m.status_detail || "")}</div>
      ${Array.isArray(m.aliases) && m.aliases.length ? `<div class="small text-muted mt-1">Aliases: ${escapeHtml(m.aliases.join(", "))}</div>` : ""}
    </div>
    <div class="col-12">
      <div class="fw-bold mb-1">Required-cell CI coverage</div>
      ${coverageMatrixHtml(m)}
      <div class="mt-2">${requiredCellsTable(m)}</div>
    </div>
    <div class="col-xl-4">
      <div class="fw-bold mb-1">Recipe</div>${recipeInfoHtml(m)}
      <div class="fw-bold mt-3 mb-1">Checkpoints</div>${checkpointsDetailHtml(m)}
      <div class="fw-bold mt-3 mb-1">Model signals</div>${modelSignalsHtml(m)}
    </div>
    <div class="col-xl-8">
      <div class="fw-bold mb-1">CI jobs <span class="text-muted fw-normal">(newest mapped suite result in the window)</span></div>
      ${ciJobsTable(m)}
      <div class="small text-muted mt-1">Pass rate counts model-dedicated jobs only; shared/generic jobs count as coverage only. Manual full-test runs are kept separate (not counted).</div>
    </div>
  </div>`;
}

/* --- recipe parser readiness card ---------------------------------------- */

function parserStat(value, label, detail) {
  return `<div class="col-6 col-md-4 col-xl"><div class="border rounded p-2 h-100 day0-parser-stat">
    <div class="fs-5 fw-bold">${value}</div>
    <div class="small fw-bold">${escapeHtml(label)}</div>
    <div class="small text-muted">${detail}</div>
  </div></div>`;
}

function renderRecipeParser(doc) {
  const parser = doc.recipe_parser || {};
  const status = parser.status || "unavailable";
  const metrics = (doc.modules && doc.modules.recipes) || {};
  const statusEl = el("day0-recipe-status");
  if (statusEl) {
    if (status === "ready") statusEl.innerHTML = '<span class="badge bg-success">ready</span>';
    else if (status === "partial") statusEl.innerHTML = '<span class="badge bg-warning text-dark">partial</span>';
    else statusEl.innerHTML = '<span class="badge bg-danger">unavailable</span>';
  }
  const box = el("day0-recipe-stats");
  if (box) {
    const n = (value) => (intOrNull(value) != null ? escapeHtml(String(value)) : "&mdash;");
    const hasCounts = intOrNull(parser.files_scanned) != null;
    const stats = [];
    stats.push(
      parserStat(
        n(parser.files_scanned),
        "cookbook files scanned",
        hasCounts
          ? `${n(parser.recipe_configs)} recipe configs &middot; ${n(parser.benchmark_files)} benchmark tables &middot; ${n(parser.index_files)} index`
          : "parser unavailable"
      )
    );
    stats.push(
      parserStat(
        n(parser.recipes_with_npu_cells),
        "recipes with NPU cells",
        "A3/A5 cells found in static <code>cells</code>"
      )
    );
    stats.push(
      parserStat(
        n(parser.npu_cells),
        "NPU cells (A3/A5)",
        hasCounts
          ? `${n(parser.npu_cells_verified)} verified &middot; ${n(parser.npu_cells_unverified)} unverified${intOrNull(parser.npu_cells_verification_unknown) ? ` &middot; ${n(parser.npu_cells_verification_unknown)} unknown` : ""}`
          : "parser unavailable"
      )
    );
    stats.push(
      parserStat(
        hasCounts
          ? `A3 ${n(parser.npu_recipes_with_a3_image)}/${n(parser.recipes_with_a3_cells)} &middot; A5 ${n(parser.npu_recipes_with_a5_image)}/${n(parser.recipes_with_a5_cells)}`
          : "&mdash;",
        "NPU-cell recipes with an image",
        hasCounts
          ? `${n(parser.npu_recipes_missing_a3_image)} A3 / ${n(parser.npu_recipes_missing_a5_image)} A5 missing (non-blocking, NQ-07 A) &middot; ${n(parser.npu_hardware_without_static_cells)} dynamic-cell recipe(s)`
          : "parser unavailable"
      )
    );
    stats.push(
      parserStat(
        n(parser.checkpoint_candidates),
        "checkpoint candidates (unverified)",
        hasCounts
          ? `${n(parser.recipes_with_checkpoint_candidates)} recipes &middot; modelNames ids, platform unknown &middot; ${n(parser.recipes_with_explicit_checkpoints)} explicit checkpoints, ${n(parser.recipes_with_hf_links)} HF links`
          : "parser unavailable"
      )
    );
    stats.push(
      parserStat(
        n(parser.parse_failures),
        "parse failures",
        hasCounts
          ? `${n(parser.parse_ok)} ok &middot; ${n(parser.parse_partial)} partial`
          : "parser unavailable"
      )
    );
    box.innerHTML = stats.join("");
  }
  const note = el("day0-recipe-note");
  if (note) note.textContent = parser.note || "Recipe parser readiness only; recipe candidates are never added to the model list.";
  const list = el("day0-recipe-limitations");
  if (list) {
    const limitations = Array.isArray(parser.limitations) ? parser.limitations : [];
    const items = limitations.length
      ? limitations.map((item) => `<li>${escapeHtml(item)}</li>`).join("")
      : "<li>No parser limitations recorded.</li>";
    list.innerHTML = items;
  }
  if (status === "unavailable") {
    const details = el("day0-recipe-details");
    if (details) details.open = true;
  }
}

function renderLegend(doc) {
  const box = el("day0-legend");
  if (!box) return;
  const statuses = Array.isArray(doc.statuses) ? doc.statuses : Object.keys(STATUS_META);
  box.innerHTML = `<span class="text-muted">Status legend:</span> ${statuses
    .map((status) => statusBadge(status))
    .join(" ")}`;
}

/* --- top-level render / init --------------------------------------------- */

function render(data) {
  const doc = data && typeof data === "object" ? data : {};
  state.data = doc;
  state.family = "";
  state.status = "";
  state.opened.clear();
  renderHeader(doc);
  renderPending(doc);
  renderSignals(doc);
  renderSummary(doc);
  renderFilters(doc);
  renderTable();
  renderRecipeParser(doc);
  renderLegend(doc);
  const loading = el("day0-loading");
  const errorBox = el("day0-error");
  const content = el("day0-content");
  if (loading) loading.classList.add("d-none");
  if (errorBox) {
    errorBox.classList.add("d-none");
    errorBox.innerHTML = "";
  }
  if (content) content.classList.remove("d-none");
}

function bindEvents() {
  const families = el("day0-families");
  if (families) {
    families.addEventListener("click", (event) => {
      const button = event.target && event.target.closest ? event.target.closest("button[data-family]") : null;
      if (!button || button.disabled || !state.data) return;
      state.family = button.getAttribute("data-family") || "";
      renderFamilyButtons(state.data);
      renderTable();
    });
  }
  const statusSelect = el("day0-status");
  if (statusSelect) {
    statusSelect.addEventListener("change", () => {
      state.status = statusSelect.value || "";
      renderTable();
    });
  }
  const rows = el("day0-rows");
  if (rows) {
    rows.addEventListener("click", (event) => {
      const target = event.target;
      if (target && target.closest && target.closest("a,button,summary,select,input,label")) return;
      const row = target && target.closest ? target.closest("tr[data-key]") : null;
      if (!row) return;
      toggleModel(row.getAttribute("data-key"));
    });
    rows.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      const row = event.target && event.target.closest ? event.target.closest("tr[data-key]") : null;
      if (!row) return;
      event.preventDefault();
      toggleModel(row.getAttribute("data-key"));
    });
  }
  const signals = el("day0-signals");
  if (signals) {
    signals.addEventListener("click", (event) => {
      const chip = event.target && event.target.closest ? event.target.closest("[data-focus-model]") : null;
      if (!chip) return;
      event.preventDefault();
      focusModel(chip.getAttribute("data-focus-model"));
    });
  }
}

function init() {
  bindEvents();
  loadStatus();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
