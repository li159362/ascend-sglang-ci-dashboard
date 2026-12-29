/* Day-0 page controller — AMD Day-0 parity (Option A, 2026-12-25).
 *
 * Mirrors the AMD Day-0 Models page: header + actions (CI image select,
 * Copy as image, Cookbook, Hugging Face, Day-0 PRs), collapsible Signals,
 * five summary cards, the Models table (family/status filters, model rows,
 * expandable details) and the methodology footnote.
 *
 * NPU data only. The API contract is unchanged: `available: false` with
 * With `models: []`, P-01 (model list) / P-09 (required recipe cells) / P-03
 * (checkpoints) pending renders the AMD table skeleton with an honest pending
 * row. With the P-10 provisional list (`models_provisional: true`) rows render
 * and CI is computed while P-01 final/P-10, P-09 and P-03 remain pending (no
 * fake 0s, no final required-cell coverage). Multi-node jobs are labelled with
 * their exact case; P-02 workflows are confirmed and CI is not pending for it.
 * AMD's CI image selector is filled from the parsed cookbook recipe images
 * (A3/A5 tags); CI jobs carry no image metadata, so selecting an image filters
 * the model rows that declare it and never recomputes CI results/status.
 * Cause/Fix PRs and problems come from the published CI Monitor AI reports
 * (exact job id / multi-node case / registered test file joins; honest
 * pending/empty when no report or mapping exists). NPU PRs, registered NPU
 * tests, Hugging Face org link and AI Review stay in their AMD slots; NPU
 * checkpoints stay pending (P-03). Recipe-parser readiness and pending business
 * inputs are surfaced as Signals notes and footnote notes, not a custom card.
 *
 * Copy as image uses a locally vendored html2canvas (loaded on first click);
 * no external scripts or network calls. All data comes from the published
 * `api/day0/status.json` via window.AppShell.appUrl (base-path aware).
 */

import {
  causeFixFootnote,
  filterModelsByRecipeImage,
  imageFilterNote,
  jobCauseFixCells,
  modelCauseFixHtml,
  recipeImageOptions,
} from "./day0-render.js";

const config = (typeof window !== "undefined" && window.APP_CONFIG) || {};
const COOKBOOK_URL = "https://docs.sglang.io/cookbook/autoregressive/";
const IMAGE_MISSING_NOTE = "recipe 未声明";
const JOBS_INLINE = 3;

const state = {
  data: null,
  family: "",
  status: "",
  image: "",
  opened: new Set(),
  request: 0,
};

const STATUS_META = {
  passing: { badge: "bg-success", icon: "bi-check-circle-fill", label: "CI passing", filter: "CI passing", title: "All model-dedicated CI results pass" },
  failing: { badge: "bg-danger", icon: "bi-x-circle-fill", label: "CI failing", filter: "CI failing", title: "At least one model-dedicated CI job fails" },
  no_result: { badge: "bg-secondary", icon: "bi-hourglass", label: "No result", filter: "No result", title: "Jobs exist but none produced a pass/fail result" },
  shared_only: { badge: "bg-info text-dark", icon: "bi-diagram-3", label: "Shared suites only", filter: "Shared suites only", title: "Only shared/generic CI coverage; no model-dedicated job" },
  not_scheduled: { badge: "bg-warning text-dark", icon: "bi-pause-circle", label: "Not scheduled", filter: "Not scheduled", title: "Mapped CI suites have no job in the window" },
  untested: { badge: "bg-warning text-dark", icon: "bi-exclamation-circle", label: "No CI mapping", filter: "No CI mapping", title: "No CI suite mapping configured for this model" },
  in_progress: { badge: "bg-primary", icon: "bi-hourglass-split", label: "In progress", filter: "In progress", title: "A model CI job is running" },
  none: { badge: "bg-light text-dark border", icon: "bi-dash-circle", label: "No CI evidence", filter: "No CI evidence", title: "CI data source is unavailable" },
  unknown: { badge: "bg-secondary", icon: "bi-question-circle", label: "Unknown", filter: "Unknown", title: "Status could not be determined" },
  pending: { badge: "bg-light text-dark border", icon: "bi-hourglass", label: "Pending", filter: "Pending", title: "Waiting for business confirmation (P-01/P-09)" },
};

const JOB_VERDICT = {
  passing: { cls: "text-success", label: "passing" },
  failing: { cls: "text-danger", label: "failing" },
  no_result: { cls: "text-muted", label: "no result" },
  in_progress: { cls: "text-primary", label: "in progress" },
};

const MATRIX_META = {
  covered: { badge: "bg-success", label: "Covered" },
  missing: { badge: "bg-danger", label: "Missing" },
  pending: { badge: "bg-light text-dark border", label: "Pending" },
  unknown: { badge: "bg-secondary", label: "Unknown" },
  not_scheduled: { badge: "bg-warning text-dark", label: "Not scheduled" },
  passing: { badge: "bg-success", label: "Passing" },
  failing: { badge: "bg-danger", label: "Failing" },
  shared_only: { badge: "bg-info text-dark", label: "Shared only" },
  not_required: { badge: "bg-light text-dark border", label: "Not required" },
};

const SIGNAL_GROUPS = [
  ["ci_failing", "alert-warning", "bi-x-circle-fill", "Model CI jobs failing"],
  ["coverage_gap", "alert-warning", "bi-grid-3x3-gap", "Recipe combinations without CI coverage"],
  ["missing_image", "alert-light border", "bi-image", "Recipe image missing (non-blocking, NQ-07 A)"],
  ["missing_recipe_cell", "alert-light border", "bi-grid-3x3-gap", "Missing recipe cell"],
  ["checkpoint_pending", "alert-light border", "bi-box", "Checkpoint pending"],
  ["stale_data", "alert-warning", "bi-clock-history", "Stale data"],
  ["other", "alert-light border", "bi-info-circle", "Other"],
];

const PENDING_FALLBACK = {
  model_list: {
    id: "P-01",
    label: "Model list",
    description: "Which models, families, variants and aliases should Day-0 show? No recipe model is added automatically.",
  },
  required_cells: {
    id: "P-09",
    label: "Required recipe cells",
    description: "When a model has multiple recipe options, which recipe/cells must be covered? Do all static A3/A5 cells count as required? Do the 4 unverified cells count? How are runModes=python and dynamic cells handled?",
    current_handling: "Formal P-09 pending; temporary P-11 rule (2026-12-26): required = model/submodel + hardware when the matched recipe has that hardware (A2/A3/A5; A2 not excluded). Multiple quant/strategy/nodes cells collapse into one required unit; unverified cells count (verified=false); dynamic/no-static-cell recipes excluded; no-recipe models allowed. Matrix/required are provisional (P-11), not final.",
  },
  checkpoint_source: {
    id: "P-03",
    label: "Checkpoint list/source",
    description: "Fixed checkpoint list/source; links only, with no download or availability verification.",
  },
};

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

function linkHtml(url, innerHtml, extra) {
  const safe = safeUrl(url);
  if (!safe) return innerHtml;
  return `<a href="${escapeHtml(safe)}" target="_blank" rel="noopener"${extra ? " " + extra : ""}>${innerHtml}</a>`;
}

function link(url, text) {
  return linkHtml(url, escapeHtml(text));
}

function intOrNull(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function statusMeta(status) {
  return STATUS_META[status] || { badge: "bg-secondary", icon: "bi-question-circle", label: String(status || "unknown"), filter: String(status || "unknown"), title: "" };
}

function statusBadge(status, title) {
  const meta = statusMeta(status);
  return `<span class="badge ${meta.badge}" title="${escapeHtml(title || meta.title || meta.label)}"><i class="bi ${meta.icon}"></i> ${escapeHtml(meta.label)}</span>`;
}

function verdictHtml(verdict) {
  const meta = JOB_VERDICT[verdict] || JOB_VERDICT.no_result;
  return `<span class="${meta.cls}"><span aria-hidden="true">●</span> ${escapeHtml(meta.label)}</span>`;
}

function imageNote(image) {
  if (!image || typeof image !== "object") return IMAGE_MISSING_NOTE;
  if (typeof image.note === "string" && image.note.trim()) return image.note.trim();
  return image.status === "pending" ? "pending" : IMAGE_MISSING_NOTE;
}

function modelName(key) {
  const models = (state.data && state.data.models) || [];
  const found = models.find((item) => item && item.key === key);
  return found ? found.name || key : key;
}

function pendingItems(doc) {
  const details = Array.isArray(doc.pending_details) ? doc.pending_details : [];
  const keys = Array.isArray(doc.pending) ? doc.pending : [];
  if (details.length) {
    return details.map((item) => {
      const fallback = PENDING_FALLBACK[item.key] || {};
      return {
        id: item.id || fallback.id || "",
        key: item.key || "",
        label: item.label || item.title || fallback.label || item.key || "Pending",
        description: item.description || fallback.description || "Pending business confirmation.",
        current_handling: item.current_handling || "",
      };
    });
  }
  return keys.map((key) => {
    const fallback = PENDING_FALLBACK[key] || {};
    return {
      id: fallback.id || "",
      key,
      label: fallback.label || String(key),
      description: fallback.description || "Pending business confirmation.",
      current_handling: "",
    };
  });
}

function parserReady(doc) {
  const status = (doc.recipe_parser || {}).status;
  return status === "ready" || status === "partial";
}

function pendingKeys(doc) {
  return Array.isArray(doc.pending) ? doc.pending : [];
}

function p11Required(doc) {
  if (!doc) return false;
  const rules = (doc.rules || {}).required_cells || {};
  return doc.required_rule === "model_hw_p11" || rules.rule === "model_hw_p11";
}

function requiredCellsPending(doc) {
  if (!doc) return false;
  // P-11: coverage/matrix is computed provisionally even though formal P-09
  // remains in the pending list; only the legacy quant-cell rule stays pending.
  if (p11Required(doc)) return false;
  if (pendingKeys(doc).includes("required_cells")) return true;
  const rules = doc.rules || {};
  return Boolean(rules.required_cells && rules.required_cells.pending === true);
}

function parserNoteText(doc) {
  const p = doc.recipe_parser || {};
  if (!parserReady(doc)) {
    const error = p.error ? ` (${p.error})` : "";
    return `Recipe parser unavailable${error}; readiness counts are not reported.`;
  }
  const n = (value) => (intOrNull(value) != null ? String(value) : "—");
  return [
    `Recipe parser ${p.status === "partial" ? "partial" : "ready"}:`,
    `${n(p.files_scanned)} cookbook files parsed (${n(p.recipe_configs)} recipe configs, ${n(p.benchmark_files)} benchmark tables, ${n(p.index_files)} index; ${n(p.parse_failures)} parse failures);`,
    `${n(p.recipes_with_npu_cells)} recipes with A3/A5 cells; ${n(p.npu_cells)} NPU cells (${n(p.npu_cells_verified)} verified, ${n(p.npu_cells_unverified)} unverified);`,
    `A3 recipe images ${n(p.npu_recipes_with_a3_image)}/${n(p.recipes_with_a3_cells)}, A5 ${n(p.npu_recipes_with_a5_image)}/${n(p.recipes_with_a5_cells)};`,
    `${n(p.checkpoint_candidates)} unverified checkpoint candidates.`,
    "Readiness only — not model coverage; recipe candidates are never added to the model list.",
    p11Required(doc)
      ? "Recipe readiness only; formal P-09 business confirmation is pending and matrix/required are provisional under the temporary P-11 model+hardware rule (A2/A3/A5; A2 not excluded; unverified cells count; dynamic/no-static-cell recipes excluded; no-recipe models allowed)."
      : (requiredCellsPending(doc)
          ? "Required-cell rules are pending (P-09): all static A3/A5 cells are provisional; A2 and dynamic/no-static-cell recipes are excluded, so required-cell coverage is not final."
          : ""),
  ].filter(Boolean).join(" ");
}

function parserFootnoteText(doc) {
  const p = doc.recipe_parser || {};
  if (!parserReady(doc)) {
    return "Recipe parser readiness: unavailable; no readiness counts are reported. Recipe data is not model coverage.";
  }
  const n = (value) => (intOrNull(value) != null ? String(value) : "—");
  const counts = p.limitation_counts || {};
  const limits = [];
  if (counts.dynamic_supported_hardware) limits.push(`${counts.dynamic_supported_hardware} configs compute supportedHardware dynamically`);
  if (counts.dynamic_cells) limits.push(`${counts.dynamic_cells} configs build cells dynamically`);
  if (counts.npu_hardware_without_static_cells) limits.push(`${counts.npu_hardware_without_static_cells} A3/A5 recipes have no static cells`);
  if (counts.dynamic_run_modes) limits.push(`${counts.dynamic_run_modes} dynamic runModes`);
  if (counts.dynamic_cookbook_path) limits.push(`${counts.dynamic_cookbook_path} dynamic cookbook paths`);
  const limitText = limits.length ? ` Limitations: ${limits.join("; ")}.` : "";
  const pendingNote = p11Required(doc)
    ? " Formal P-09 business confirmation is pending; matrix/required are provisional under the temporary P-11 model+hardware rule (A2/A3/A5; A2 not excluded; unverified cells count; dynamic/no-static-cell recipes excluded; no-recipe models allowed), so required-cell coverage is not final."
    : (requiredCellsPending(doc)
        ? " Required-cell rules are pending (P-09); all static A3/A5 cells are provisional and required-cell coverage is not final."
        : "");
  return (
    `Recipe parser readiness (not model coverage): ${n(p.files_scanned)} files scanned (${n(p.recipe_configs)} recipe configs, ${n(p.benchmark_files)} benchmark tables, ${n(p.index_files)} index), ${n(p.parse_failures)} parse failures; ` +
    `${n(p.recipes_with_npu_cells)} recipes with A3/A5 cells; ${n(p.npu_cells)} NPU cells (${n(p.npu_cells_verified)} verified, ${n(p.npu_cells_unverified)} unverified); ` +
    `A3 recipe images ${n(p.npu_recipes_with_a3_image)}/${n(p.recipes_with_a3_cells)}, A5 ${n(p.npu_recipes_with_a5_image)}/${n(p.recipes_with_a5_cells)}; ` +
    `${n(p.checkpoint_candidates)} unverified checkpoint candidates (${n(p.recipes_with_explicit_checkpoints)} explicit, ${n(p.recipes_with_hf_links)} HF links).${limitText} ` +
    "Recipe code is never executed; computed values are left unknown. Readiness only — not model coverage." + pendingNote
  );
}

/* --- fetch / loading / error (AMD states) --------------------------------- */

async function loadStatus() {
  const request = ++state.request;
  try {
    const response = await fetch(apiUrl("/api/day0/status.json"), { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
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
    const message = error && error.message === "HTTP 404"
      ? "Not published yet: the next data refresh writes this page's data."
      : `Could not load the day-0 models: ${error && error.message ? error.message : "request failed"}`;
    showError(message);
  }
}

function showError(message) {
  const loading = el("day0-loading");
  const errorBox = el("day0-error");
  const content = el("day0-content");
  if (loading) loading.classList.add("d-none");
  if (content) content.classList.add("d-none");
  if (!errorBox) return;
  errorBox.classList.remove("d-none");
  errorBox.innerHTML = `<i class="bi bi-exclamation-triangle"></i> ${escapeHtml(message)}`;
}

/* --- header / actions ----------------------------------------------------- */

function renderHeader(doc) {
  const rules = (doc.rules && doc.rules.status) || {};
  const windowDays = intOrNull(rules.window_days) || 14;
  document.querySelectorAll("[data-window-days]").forEach((node) => {
    node.textContent = String(windowDays);
  });

  // Cookbook is a real external link; keep the static HTML free of external
  // URLs and fill it here (base-path/local-asset tests stay green).
  const cookbook = el("day0-cookbook");
  if (cookbook) {
    const url = safeUrl(COOKBOOK_URL);
    if (url) cookbook.href = url;
  }

  // CI image selector: AMD's slot, filled from the recipe-declared A3/A5
  // images. CI jobs carry no image metadata, so selecting an image filters the
  // model rows that declare it; CI results/status/summary are not recomputed.
  const imageSelect = el("day0-image");
  const imageOptions = recipeImageOptions(doc);
  if (imageSelect) {
    if (imageOptions.images.length) {
      imageSelect.innerHTML =
        '<option value="">All NPU (recipe images)</option>' +
        imageOptions.images
          .map((item) => `<option value="${escapeHtml(item.key)}">${escapeHtml(item.label)}</option>`)
          .join("");
      if (!imageOptions.images.some((item) => item.key === state.image)) state.image = "";
      imageSelect.value = state.image;
      imageSelect.disabled = false;
      imageSelect.title = "Filter models by the recipe-declared A3/A5 Docker image. CI jobs do not carry image metadata, so CI results, statuses and summary are not filtered by image.";
    } else {
      state.image = "";
      imageSelect.innerHTML = '<option value="">No recipe image declared (pending)</option>';
      imageSelect.title = imageOptions.note || "No recipe image metadata is available in this payload.";
      imageSelect.disabled = true;
    }
  }
  renderImageNote(doc);

  // NPU on Hugging Face stays an AMD-style empty placeholder until P-03 gives
  // a checkpoint source; Day-0 PRs links to the NPU PR Tracker (sections pending).
  const hf = el("day0-hf");
  if (hf) {
    hf.disabled = true;
    hf.title = "Checkpoint list/source is pending business confirmation (P-03)";
  }
  const prs = el("day0-prs");
  if (prs) {
    prs.href = apiUrl("/npu-prs/");
    prs.title = "Open the NPU PR Tracker; Day-0 PR section mapping is pending";
  }

  if (window.AppShell) {
    if (typeof window.AppShell.setPageLastUpdated === "function") window.AppShell.setPageLastUpdated(doc.generated_at);
    else if (typeof window.AppShell.setUpdatedAt === "function") window.AppShell.setUpdatedAt(doc.generated_at);
  }
}

function renderImageNote(doc) {
  const note = el("day0-image-note");
  if (note) note.textContent = imageFilterNote(doc, state.image);
}

/* --- Copy as image (AMD header action; local html2canvas) ----------------- */

let html2canvasLoad = null;

function loadHtml2canvas() {
  if (window.html2canvas) return Promise.resolve(window.html2canvas);
  if (!html2canvasLoad) {
    html2canvasLoad = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = apiUrl("/static/vendor/html2canvas/html2canvas.min.js");
      script.onload = () => {
        if (window.html2canvas) resolve(window.html2canvas);
        else {
          html2canvasLoad = null;
          reject(new Error("html2canvas unavailable"));
        }
      };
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

/* Capture header → Models (i.e. title, signals, summary and table), without
 * the footnote; mirrors AMD's copyDay0Image/copyScreenshot. */
function copyDay0Image() {
  const btn = el("day0-shot");
  if (!btn) return;
  const first = el("day0-header");
  const last = el("day0-models");
  if (!first || !last) return;
  const label = btn.querySelector("span") || btn;
  const idle = label.textContent;
  btn.disabled = true;
  label.textContent = "Rendering…";

  let target = first;
  while (target && !target.contains(last)) target = target.parentElement;
  if (!target) {
    btn.disabled = false;
    label.textContent = idle;
    return;
  }
  const opts = {
    backgroundColor: "#ffffff",
    scale: Math.min(2, window.devicePixelRatio || 1),
    windowWidth: document.documentElement.scrollWidth,
    ignoreElements: (node) => {
      if (!node || !node.hasAttribute) return false;
      if (node.hasAttribute("data-no-capture")) return true;
      if (node.id === "day0-footnote" || node.id === "day0-loading" || node.id === "day0-error") return true;
      if (node.parentElement && node.parentElement.tagName === "DETAILS" && !node.parentElement.open && node.tagName !== "SUMMARY") return true;
      return false;
    },
    onclone: (doc, clonedTarget) => {
      const f = doc.querySelector("[data-day0-shot-first]");
      const l = doc.querySelector("[data-day0-shot-last]");
      if (!f || !l) return;
      const top = f.getBoundingClientRect().top;
      opts.y = top - clonedTarget.getBoundingClientRect().top;
      // A hidden Models card (error/loading state) means header-only capture, as AMD does.
      opts.height = (l.getClientRects().length ? l : f).getBoundingClientRect().bottom - top;
    },
  };
  first.setAttribute("data-day0-shot-first", "");
  last.setAttribute("data-day0-shot-last", "");
  const png = loadHtml2canvas()
    .then((h2c) => h2c(target, opts))
    .then((canvas) => new Promise((resolve, reject) => {
      canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("empty image"))), "image/png");
    }))
    .finally(() => {
      first.removeAttribute("data-day0-shot-first");
      last.removeAttribute("data-day0-shot-last");
    });

  const download = () => png.then((blob) => {
    downloadBlob(blob, `day0-${new Date().toISOString().slice(0, 10)}.png`);
    return "Downloaded PNG";
  });
  let done;
  try {
    if (!(window.isSecureContext && navigator.clipboard && window.ClipboardItem)) throw new Error("clipboard unavailable");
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
      btn.disabled = false;
      setTimeout(() => {
        label.textContent = idle;
      }, 2500);
    });
}

/* --- Signals (AMD: collapsed group line before summary) ------------------- */

function renderSignals(doc) {
  const box = el("day0-signals");
  if (!box) return;
  const warnings = Array.isArray(doc.warnings) ? doc.warnings : [];
  const signals = Array.isArray(doc.signals) ? doc.signals : [];
  const pending = pendingItems(doc);
  const parserText = parserNoteText(doc);
  const provisional = doc.models_provisional === true;
  const lines = [];

  if (provisional) {
    const modelCount = Array.isArray(doc.models) ? doc.models.length : 0;
    lines.push(
      `<div class="alert alert-warning py-1 px-2 mb-1"><i class="bi bi-hourglass-split"></i> <strong>Provisional model list (P-01 final + P-10 pending)</strong> — "${escapeHtml(String(modelCount))} models with dedicated tests in the 3 Day-0 workflows are shown temporarily; the final list still needs business confirmation. ${p11Required(doc) ? "Required/matrix data is provisional under the temporary P-11 model+hardware rule; formal P-09 business confirmation remains pending." : "Required-cell rules remain provisional (P-09)."}"</div>`
    );
  }
  for (const warning of warnings) {
    lines.push(
      `<div class="alert alert-warning py-1 px-2 mb-1"><i class="bi bi-exclamation-triangle-fill"></i> <strong>${escapeHtml(warning.code || "WARNING")}</strong>: ${escapeHtml(warning.message || "")}</div>`
    );
  }
  for (const item of pending) {
    const handling = item.current_handling
      ? ` <span class="text-muted">Current handling: ${escapeHtml(item.current_handling)}</span>`
      : "";
    lines.push(
      `<div class="alert alert-light border py-1 px-2 mb-1"><i class="bi bi-hourglass-split"></i> <span class="badge bg-warning text-dark">${escapeHtml(item.id)}</span> <strong>${escapeHtml(item.label)}</strong> — ${escapeHtml(item.description)}${handling}</div>`
    );
  }
  if (parserText) {
    lines.push(
      `<div class="alert alert-light border py-1 px-2 mb-1"><i class="bi bi-code-slash"></i> <strong>Recipe parser</strong> — ${escapeHtml(parserText)}</div>`
    );
  }

  const modelSignals = signals.filter((signal) => signal && signal.model);
  for (const [type, cls, icon, label] of SIGNAL_GROUPS) {
    const members = modelSignals.filter((signal) => (signal.type || "other") === type);
    if (!members.length) continue;
    const byModel = new Map();
    for (const signal of members) {
      const key = signal.model || "__global__";
      if (!byModel.has(key)) byModel.set(key, []);
      byModel.get(key).push(signal);
    }
    const chips = Array.from(byModel.entries())
      .map(([key, group]) => {
        const count = intOrNull(group[0] && group[0].count) != null ? group[0].count : group.length;
        const title = group.map((signal) => signal.message || "").join("\n");
        return `<a href="#day0-row-${escapeHtml(key)}" class="badge bg-white text-dark border text-decoration-none fw-normal day0-signal-chip" data-focus-model="${escapeHtml(key)}" title="${escapeHtml(title)}">${escapeHtml(modelName(key))}${count ? ` (${escapeHtml(count)})` : ""}</a>`;
      })
      .join(" ");
    lines.push(
      `<div class="alert ${cls} py-1 px-2 mb-1"><i class="bi ${icon}"></i> <strong>${escapeHtml(label)}:</strong> ${chips}</div>`
    );
  }
  for (const signal of signals.filter((item) => !item || !item.model)) {
    if (!signal) continue;
    const meta = SIGNAL_GROUPS.find((group) => group[0] === (signal.type || "other")) || SIGNAL_GROUPS[SIGNAL_GROUPS.length - 1];
    lines.push(
      `<div class="alert ${meta[1]} py-1 px-2 mb-1"><i class="bi ${meta[2]}"></i> ${escapeHtml(signal.message || meta[3])}</div>`
    );
  }

  const warningCount = warnings.length + signals.filter((signal) => signal && (signal.severity === "warning" || signal.severity === "error")).length;
  const pendingCount = pending.length;
  const noteCount = (parserText ? 1 : 0) + signals.filter((signal) => signal && signal.severity === "info").length + (provisional ? 1 : 0);
  const counts = [
    warningCount ? `${warningCount} warning${warningCount === 1 ? "" : "s"}` : "",
    pendingCount ? `${pendingCount} pending input${pendingCount === 1 ? "" : "s"}` : "",
    noteCount ? `${noteCount} note${noteCount === 1 ? "" : "s"}` : "",
  ].filter(Boolean).join(", ");

  if (!lines.length && !pendingCount) {
    box.innerHTML = "";
    return;
  }
  box.innerHTML = `<details class="day0-signals"><summary class="small text-muted mb-1" style="cursor: pointer;"><strong>Signals</strong> <span class="text-muted">${escapeHtml(counts || "none")}</span></summary>${lines.join("")}</details>`;
}

/* --- summary cards (AMD labels, NPU mapping) ------------------------------ */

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
  const provisional = doc.models_provisional === true;
  if (intOrNull(s.models) != null) {
    modelsValue = escapeHtml(String(s.models));
    if (provisional) {
      modelsDetail = "Provisional list &middot; P-01 final &amp; P-10 pending";
    } else {
      modelsDetail = families.length
        ? families.map((family) => `${escapeHtml(family)} ${escapeHtml(String(models.filter((m) => m && m.family === family).length))}`).join(" &middot; ")
        : "no families configured";
    }
  }

  const modelsEmpty = intOrNull(s.models) === null;
  let ciValue = "&mdash;";
  let ciDetail = modelsEmpty
    ? "Pending model list (P-01)"
    : (modules.ci && modules.ci.status === "unavailable" ? "CI data source unavailable" : "CI results pending");
  let ciCls = "";
  const ci = s.ci || {};
  if (intOrNull(ci.jobs_passing) != null && intOrNull(ci.jobs_rated) != null) {
    if (ci.jobs_rated > 0) {
      ciValue = `${escapeHtml(String(ci.jobs_passing))}/${escapeHtml(String(ci.jobs_rated))}`;
      const rate = intOrNull(ci.pass_rate);
      const failing = models.reduce((total, m) => total + (intOrNull((m.ci || {}).jobs_failed) || 0), 0);
      ciDetail = `${escapeHtml(rate == null ? "—" : String(rate))}% pass rate; ${failing ? `<span class="text-danger">${escapeHtml(String(failing))} failing</span>` : "all current results pass"}`;
      ciCls = rate === 100 ? "text-success" : rate === 0 ? "text-danger" : "text-warning";
    } else {
      ciDetail = "no model CI job results in the window";
    }
  }

  let deployValue = "&mdash;";
  let deployDetail = "Pending deployment mapping";
  if (intOrNull(s.deployable) != null) {
    deployValue = escapeHtml(String(s.deployable));
    deployDetail = "deployable on NPU";
  }

  let checkpointValue = "&mdash;";
  let checkpointDetail = "Pending checkpoint list/source (P-03)";
  if (intOrNull(s.with_checkpoint) != null) {
    checkpointValue = escapeHtml(String(s.with_checkpoint));
    checkpointDetail = "with configured checkpoint links (not download-verified)";
  }

  let cellsValue = "&mdash;";
  let cellsDetail = "Pending model list (P-01)";
  let cellsCls = "";
  const rc = s.required_cells || {};
  const reqPending = requiredCellsPending(doc);
  const p11 = p11Required(doc);
  if (modelsEmpty) {
    cellsDetail = p11
      ? "Pending model list (P-01); P-11 required/matrix provisional; P-09 formal pending"
      : "Pending model list (P-01) &amp; required-cell rules (P-09)";
  } else if (p11) {
    // P-11 provisional: summary.required_cells is the integer count of required
    // model+hardware units; covered/missing/shared-only live in the detail block.
    const detail = s.required_cells_detail || {};
    const total = intOrNull(detail.total) != null ? intOrNull(detail.total) : intOrNull(rc);
    const covered = intOrNull(detail.covered) || 0;
    const missing = intOrNull(detail.missing) || 0;
    const sharedOnly = intOrNull(detail.shared_only) || 0;
    if (total == null) {
      cellsDetail = "P-11 required/matrix provisional; formal P-09 pending";
    } else if (total === 0) {
      cellsValue = "0/0";
      cellsDetail = "No required model+hardware units in matched recipes (P-11 provisional)";
    } else {
      cellsValue = `${escapeHtml(String(covered))}/${escapeHtml(String(total))}`;
      cellsDetail = `${escapeHtml(String(missing))} gap${missing === 1 ? "" : "s"} in required model+hardware units${sharedOnly ? ` &middot; ${escapeHtml(String(sharedOnly))} shared-only` : ""} <span class="fw-normal">(P-11 provisional; P-09 formal pending)</span>`;
      cellsCls = missing || sharedOnly ? "text-warning" : "text-success";
    }
  } else if (reqPending) {
    // Legacy P-09 pending: never claim required-cell coverage/total.
    cellsDetail = "Pending required-cell rules (P-09)";
  } else if (intOrNull(rc.covered) != null && intOrNull(rc.total) != null) {
    cellsValue = `${escapeHtml(String(rc.covered))}/${escapeHtml(String(rc.total))}`;
    const missing = intOrNull(rc.missing) || 0;
    cellsDetail = `${escapeHtml(String(missing))} gap${missing === 1 ? "" : "s"} in mapped CI coverage`;
    cellsCls = missing === 0 ? "text-success" : "text-warning";
  } else if (intOrNull(rc.total) != null) {
    cellsDetail = `${escapeHtml(String(rc.total))} required recipe cell${rc.total === 1 ? "" : "s"}; CI coverage pending`;
  }

  box.innerHTML = [
    statCard(modelsValue, "models tracked", modelsDetail),
    statCard(ciValue, "model CI jobs passing", ciDetail, ciCls),
    statCard(deployValue, "deployable on NPU", deployDetail),
    statCard(checkpointValue, "models with checkpoint", checkpointDetail),
    statCard(cellsValue, "recipe cells with CI", cellsDetail, cellsCls),
  ].join("");
}

/* --- filters / Models table ---------------------------------------------- */

function renderFamilyButtons(doc) {
  const box = el("day0-families");
  if (!box) return;
  const families = ["", ...((doc && doc.families) || [])];
  box.innerHTML = families
    .map((family) => {
      const active = family === state.family;
      return `<button type="button" class="btn ${active ? "btn-light" : "btn-outline-light"}" data-family="${escapeHtml(family)}" aria-pressed="${active ? "true" : "false"}">${escapeHtml(family || "All")}</button>`;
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
        return { value: status, label: `${meta.filter} (${counts[status]})` };
      });
    select.innerHTML = '<option value="">All statuses</option>' + options
      .map((option) => `<option value="${escapeHtml(option.value)}">${escapeHtml(option.label)}</option>`)
      .join("");
    select.disabled = false;
    select.value = options.some((option) => option.value === state.status) ? state.status : "";
    if (select.value !== state.status) state.status = select.value;
  }
  renderFamilyButtons(doc);
}

function visibleModels() {
  const models = (state.data && state.data.models) || [];
  const filtered = models.filter((m) => {
    if (!m || typeof m !== "object") return false;
    if (state.family && m.family !== state.family) return false;
    if (state.status && m.status !== state.status) return false;
    return true;
  });
  // Recipe-image filter: only models declaring the selected A3/A5 recipe image.
  // CI results/status/summary stay global (CI jobs carry no image metadata).
  return state.image ? filterModelsByRecipeImage(filtered, state.image) : filtered;
}

function emptyRowHtml(doc) {
  const pending = pendingItems(doc);
  const pendingText = pending.length
    ? pending.map((item) => `${item.label}${item.id ? ` (${item.id})` : ""}`).join(", ")
    : "model list (P-01)";
  const p = doc.recipe_parser || {};
  let parserText;
  if (parserReady(doc)) {
    parserText = `Recipe parser ${p.status === "partial" ? "partial" : "ready"}: ${p.files_scanned} cookbook files parsed, ${p.recipes_with_npu_cells} recipes with A3/A5 cells, ${p.npu_cells} NPU cells (${p.npu_cells_verified} verified). Readiness only — not model coverage; recipe candidates are never added as model rows.`;
  } else {
    parserText = "Recipe parser unavailable; readiness counts are not reported.";
  }
  const requiredNote = requiredCellsPending(doc)
    ? '<div class="small text-muted mt-1">Required-cell rules are pending (P-09): all static A3/A5 cells are provisional (14 recipes / 40 NPU cells, 36 verified / 4 unverified); dynamic/no-static-cell A3/A5 recipes (6) and A2 are excluded. Required-cell coverage is not claimed as final.</div>'
    : "";
  return `<tr id="day0-empty-row"><td colspan="7" class="day0-empty-cell"><div class="day0-empty-copy">
    <div class="fw-bold mb-1"><i class="bi bi-hourglass-split"></i> Model list not confirmed yet (P-01)</div>
    <div class="small text-muted">No model readiness or required-cell coverage is claimed. Pending business inputs: ${escapeHtml(pendingText)}.</div>
    ${requiredNote}
    <div class="small text-muted mt-1">${escapeHtml(parserText)}</div>
  </div></td></tr>`;
}

function renderTable() {
  const tbody = el("day0-rows");
  if (!tbody || !state.data) return;
  const doc = state.data;
  if (!doc.available || !(doc.models || []).length) {
    tbody.innerHTML = emptyRowHtml(doc);
    return;
  }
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
        `<tr id="day0-row-${escapeHtml(m.key)}" class="day0-model-row" data-key="${escapeHtml(m.key)}" data-status="${escapeHtml(m.status || "")}" tabindex="0" role="button" aria-expanded="${open ? "true" : "false"}">
          <td>${modelCell(m)}</td>
          <td>${statusCell(m)}</td>
          <td>${ciCell(m)}</td>
          <td>${deployCell(m)}</td>
          <td>${recipeNpuCell(m)}</td>
          <td>${prCell(m)}</td>
          <td><i class="bi ${open ? "bi-chevron-up" : "bi-chevron-down"} text-muted"></i></td>
        </tr>`
      );
      if (open) rows.push(`<tr class="day0-detail"><td colspan="7" class="bg-light">${detailHtml(m)}</td></tr>`);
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
  const checkpoint = (m.checkpoints || []).find((item) => item && item.url);
  const name = checkpoint
    ? linkHtml(checkpoint.url, escapeHtml(m.name || m.key), 'class="fw-bold text-decoration-none"')
    : `<span class="fw-bold">${escapeHtml(m.name || m.key)}</span>`;
  const variants = m.variants ? ` <span class="text-muted small">${escapeHtml(m.variants)}</span>` : "";
  return `${name}${variants}`;
}

function statusCell(m) {
  const ci = m.ci || {};
  const field = (m.fields_status || {}).ci;
  const detail = m.status_detail || "";
  if (field === "pending" || m.status === "pending") {
    return `<span class="badge bg-light text-dark border" title="${escapeHtml(detail)}"><i class="bi bi-hourglass"></i> Pending</span><div class="small text-muted mt-1">${escapeHtml(detail || "Pass rate pending (P-02)")}</div>`;
  }
  const rated = intOrNull(ci.jobs_total) || 0;
  const observed = intOrNull(ci.jobs_observed) || 0;
  const passing = intOrNull(ci.jobs_passed) || 0;
  const failing = intOrNull(ci.jobs_failed) || 0;
  const inprog = intOrNull(ci.jobs_in_progress) || 0;
  if (rated > 0) {
    const percent = Math.round((100 * passing) / rated);
    const cls = passing === rated ? "bg-success" : passing ? "bg-warning text-dark" : "bg-danger";
    const unrated = Math.max(0, observed - rated);
    const extra = unrated ? ` &middot; ${escapeHtml(String(unrated))} with no result` : "";
    // Cause/Fix badges come from the CI Monitor AI report (direct failing-job
    // mappings first, then model-level test-file mappings); unavailable or
    // unmapped states render an explicit sentence.
    const causeFix = failing > 0 ? modelCauseFixHtml(m) : "";
    return `<span class="badge ${cls}" title="${escapeHtml(detail)}">${escapeHtml(String(percent))}% pass</span><div class="small text-muted mt-1">${escapeHtml(String(passing))} of ${escapeHtml(String(rated))} model job${rated === 1 ? "" : "s"} pass${extra}</div>${causeFix}`;
  }
  if (inprog > 0) {
    return `${statusBadge("in_progress", detail)}<div class="small text-muted mt-1">${escapeHtml(detail || "model CI job in progress")}</div>`;
  }
  // Shared-only models (and not-scheduled/untested/no-evidence states) must show
  // their honest status, never a 100% / pass-rate badge and never "No model CI jobs"
  // when shared coverage exists.
  if (["shared_only", "not_scheduled", "untested", "no_result", "none"].includes(m.status)) {
    const fallbackText = {
      shared_only: "Only shared/generic CI coverage; no model-dedicated job (no pass rate).",
      not_scheduled: "Mapped CI suites have no job in the window.",
      untested: "No CI suite mapping configured.",
      no_result: "Jobs exist but none produced a pass/fail result.",
      none: "CI data source is unavailable.",
    }[m.status];
    return `${statusBadge(m.status, detail)}<div class="small text-muted mt-1">${escapeHtml(detail || fallbackText || "Pass rate unavailable")}</div>`;
  }
  if (observed > 0) {
    return `${statusBadge("no_result", detail)}<div class="small text-muted mt-1">${escapeHtml(detail || "Pass rate unavailable")}</div>`;
  }
  return `<span class="badge bg-light text-dark border" title="${escapeHtml(detail || "Pass rate unavailable")}"><i class="bi bi-dash-circle"></i> No model CI jobs</span><div class="small text-muted mt-1">${escapeHtml(detail || "Pass rate unavailable")}</div>`;
}

function jobLabel(job) {
  const suite = job.suite || "job";
  return job.case ? `${suite} · ${job.case}` : suite;
}

function testsCellLine(m) {
  const tests = m.tests || {};
  if (tests.available !== true || tests.pending === true || intOrNull(tests.total) == null) {
    return '<div class="small text-muted">NPU tests: pending</div>';
  }
  const total = intOrNull(tests.total) || 0;
  const scheduled = intOrNull(tests.scheduled) || 0;
  return `<div class="small text-muted">NPU tests: ${escapeHtml(String(total))} registered &middot; ${escapeHtml(String(scheduled))} scheduled</div>`;
}

function p11JobLinesHtml(modelJobs, sharedJobs, unknownJobs) {
  const parts = [];
  const verdicts = ["passing", "failing", "no_result", "in_progress"];
  if (modelJobs.length <= JOBS_INLINE) {
    for (const job of modelJobs) {
      const meta = JOB_VERDICT[job.verdict] || JOB_VERDICT.no_result;
      const label = jobLabel(job);
      const hw = String(job.hardware || "").toUpperCase();
      parts.push(`<div class="d-flex justify-content-between gap-2"><span class="text-truncate" title="${escapeHtml(`${label} (${meta.label})`)}"><span class="${meta.cls}">●</span> <span class="${meta.cls}">${escapeHtml(label)}</span></span><span class="text-nowrap small text-muted">${escapeHtml(hw || "unknown HW")}</span></div>`);
    }
  } else if (modelJobs.length) {
    const tally = verdicts
      .map((verdict) => [verdict, modelJobs.filter((job) => job.verdict === verdict).length])
      .filter(([, count]) => count)
      .map(([verdict, count]) => `<span class="${JOB_VERDICT[verdict].cls}">${count} ${JOB_VERDICT[verdict].label}</span>`)
      .join(", ");
    parts.push(`<div class="small">${escapeHtml(String(modelJobs.length))} model job${modelJobs.length === 1 ? "" : "s"}: ${tally}</div>`);
  }
  if (sharedJobs.length) {
    parts.push(`<div class="small text-muted" title="${escapeHtml(sharedJobs.map((job) => jobLabel(job)).join(", "))}">${escapeHtml(String(sharedJobs.length))} shared suite job${sharedJobs.length === 1 ? "" : "s"} (coverage only)</div>`);
  }
  if (unknownJobs.length) {
    parts.push(`<div class="small text-muted" title="${escapeHtml(unknownJobs.map((job) => jobLabel(job)).join(", "))}">${escapeHtml(String(unknownJobs.length))} job${unknownJobs.length === 1 ? "" : "s"} with unknown hardware (not counted in A2/A3/A5 cells)</div>`);
  }
  return parts.join("");
}

function ciCoverageCellP11(m) {
  const recipe = m.recipe || {};
  const ci = m.ci || {};
  const matrix = Array.isArray(ci.hardware_matrix) ? ci.hardware_matrix : [];
  const required = matrix.filter((cell) => cell && cell.required === true);
  const modelJobs = (Array.isArray(ci.jobs) ? ci.jobs : []).filter((job) => job && job.scope === "model");
  const sharedJobs = (Array.isArray(ci.jobs) ? ci.jobs : []).filter((job) => job && job.scope === "shared");
  const unknownJobs = Array.isArray(ci.unknown_hardware_jobs) ? ci.unknown_hardware_jobs : [];
  const parts = [];
  const sharedOnlyNote = () => {
    if (m.status === "shared_only" || (!modelJobs.length && sharedJobs.length)) {
      parts.push(`<div class="small text-info">Shared suites only — ${escapeHtml(String(sharedJobs.length))} shared job${sharedJobs.length === 1 ? "" : "s"}; no dedicated job (no pass rate). Shared jobs count as coverage only.</div>`);
    }
  };
  if (recipe.status === "pending") {
    parts.push('<div class="small fw-bold text-muted">Recipe parser unavailable</div><div class="small text-muted">No required model+hardware units claimed (P-11)</div>');
    sharedOnlyNote();
    parts.push(p11JobLinesHtml(modelJobs, sharedJobs, unknownJobs));
    return parts.join("");
  }
  if (recipe.status === "missing") {
    parts.push('<div class="small fw-bold text-muted">No recipe matched</div><div class="small text-muted">No required model+hardware units (P-11); no recipe cells are guessed.</div>');
    sharedOnlyNote();
    parts.push(p11JobLinesHtml(modelJobs, sharedJobs, unknownJobs));
    return parts.join("");
  }
  if (!required.length) {
    const reason = recipe.required_excluded_reason || "no_static_cells";
    parts.push(`<div class="small fw-bold text-muted">Recipe has no static A2/A3/A5 cells — excluded</div><div class="small text-muted">Dynamic/no-static-cell recipe (${escapeHtml(reason)}); no required model+hardware units (P-11).</div>`);
    sharedOnlyNote();
    parts.push(p11JobLinesHtml(modelJobs, sharedJobs, unknownJobs));
    return parts.join("");
  }
  const total = required.length;
  const covered = required.filter((cell) => cell.covered === true).length;
  const missing = required.filter((cell) => cell.status === "missing").length;
  const sharedOnly = required.filter((cell) => cell.status === "shared_only").length;
  const failing = required.filter((cell) => cell.status === "failing").length;
  const passing = required.filter((cell) => cell.status === "passing").length;
  const cls = failing ? "text-danger" : (missing || sharedOnly) ? "text-warning" : "text-success";
  const counts = `${modelJobs.length} model job${modelJobs.length === 1 ? "" : "s"}${sharedJobs.length ? `, ${sharedJobs.length} shared` : ""}`;
  parts.push(`<div class="small fw-bold ${cls}">${escapeHtml(String(covered))}/${escapeHtml(String(total))} required model+hardware units covered <span class="fw-normal">(${escapeHtml(counts)})</span>${missing ? ` &middot; ${escapeHtml(String(missing))} gap${missing === 1 ? "" : "s"}` : ""}${sharedOnly ? ` &middot; ${escapeHtml(String(sharedOnly))} shared-only` : ""}</div>`);
  if (failing) {
    parts.push(`<div class="small text-danger">${escapeHtml(String(failing))} required unit${failing === 1 ? "" : "s"} failing — dedicated jobs decide pass/fail; shared jobs are coverage only.</div>`);
  } else if (passing) {
    parts.push(`<div class="small text-success">${escapeHtml(String(passing))} required unit${passing === 1 ? "" : "s"} passing — dedicated jobs decide pass/fail.</div>`);
  }
  sharedOnlyNote();
  parts.push(p11JobLinesHtml(modelJobs, sharedJobs, unknownJobs));
  return parts.join("");
}

function ciCell(m) {
  return ciCoverageCell(m) + testsCellLine(m);
}

function ciCoverageCell(m) {
  if (p11Required(state.data)) return ciCoverageCellP11(m);
  const recipe = m.recipe || {};
  const cells = Array.isArray(recipe.required_cells) ? recipe.required_cells : [];
  const ci = m.ci || {};
  const field = (m.fields_status || {}).ci;
  const mapping = ci.mapping_status || "missing";
  if (ci.required_cells_pending === true || requiredCellsPending(state.data)) {
    const count = cells.length
      ? `<div class="small text-muted">${escapeHtml(String(cells.length))} static A3/A5 cell${cells.length === 1 ? "" : "s"} provisional (readiness only)</div>`
      : (recipe.status === "missing" ? '<div class="small text-muted">No recipe matched (recipe missing)</div>' : "");
    return `<div class="small fw-bold text-muted">Required-cell coverage pending (P-09)</div>${count}`;
  }
  if (field === "pending" || mapping === "pending") {
    const count = cells.length
      ? `<div class="small text-muted">${escapeHtml(String(cells.length))} required recipe cell${cells.length === 1 ? "" : "s"}</div>`
      : "";
    return `<div class="small fw-bold text-muted">CI coverage pending</div>${count}`;
  }
  if (recipe.status === "pending") return '<div class="small text-muted">Recipe parser unavailable</div>';
  if (recipe.status === "missing") return '<div class="small text-muted">No recipe matched</div>';
  if (mapping === "missing") {
    return `<div class="small fw-bold text-muted">No CI suite mapping</div><div class="small text-muted">${escapeHtml(String(cells.length))} required recipe cell${cells.length === 1 ? "" : "s"}; coverage pending</div>`;
  }
  const total = cells.length;
  const covered = cells.filter((cell) => cell.status === "covered").length;
  const missing = cells.filter((cell) => cell.status === "missing").length;
  const pending = cells.filter((cell) => cell.status === "pending").length;
  const modelJobs = (Array.isArray(ci.jobs) ? ci.jobs : []).filter((job) => job && job.scope === "model");
  const sharedJobs = (Array.isArray(ci.jobs) ? ci.jobs : []).filter((job) => job && job.scope === "shared");
  const parts = [];
  if (total > 0) {
    const cls = missing ? "text-warning" : pending ? "text-muted" : "text-success";
    const counts = `${modelJobs.length} model${sharedJobs.length ? `, ${sharedJobs.length} shared` : ""}`;
    parts.push(`<div class="small fw-bold ${cls}">${escapeHtml(String(covered))}/${escapeHtml(String(total))} required cells covered <span class="fw-normal">(${escapeHtml(counts)})</span>${missing ? ` &middot; ${escapeHtml(String(missing))} gap${missing === 1 ? "" : "s"}` : ""}${pending ? ` &middot; ${escapeHtml(String(pending))} pending` : ""}</div>`);
  } else {
    parts.push('<div class="small text-muted">No A3/A5 required cells in the matched recipe</div>');
  }
  if (modelJobs.length <= JOBS_INLINE) {
    for (const job of modelJobs) {
      const meta = JOB_VERDICT[job.verdict] || JOB_VERDICT.no_result;
      const label = jobLabel(job);
      parts.push(`<div class="d-flex justify-content-between gap-2"><span class="text-truncate" title="${escapeHtml(`${label} (${meta.label})`)}"><span class="${meta.cls}">●</span> <span class="${meta.cls}">${escapeHtml(label)}</span></span><span class="text-nowrap small text-muted">${escapeHtml(String(job.hardware || "").toUpperCase())}</span></div>`);
    }
  } else if (modelJobs.length) {
    const count = (verdict) => modelJobs.filter((job) => job.verdict === verdict).length;
    const tally = ["passing", "failing", "no_result", "in_progress"]
      .filter((verdict) => count(verdict))
      .map((verdict) => `<span class="${JOB_VERDICT[verdict].cls}">${count(verdict)} ${JOB_VERDICT[verdict].label}</span>`)
      .join(", ");
    parts.push(`<div class="small">${escapeHtml(String(modelJobs.length))} model jobs: ${tally}</div>`);
  }
  if (sharedJobs.length) {
    parts.push(`<div class="small text-muted" title="${escapeHtml(sharedJobs.map((job) => jobLabel(job)).join(", "))}">${escapeHtml(String(sharedJobs.length))} shared suite job${sharedJobs.length === 1 ? "" : "s"}</div>`);
  }
  return parts.join("");
}

function deployCell(m) {
  const recipe = m.recipe || {};
  if (recipe.status === "missing") return '<span class="text-muted small">No recipe</span>';
  if (recipe.status === "pending") return `${statusBadge("pending")}<div class="small text-muted mt-1">Recipe parser unavailable</div>`;
  const images = recipe.image || {};
  return ["a3", "a5"]
    .map((hw) => {
      const image = images[hw] || {};
      const label = hw.toUpperCase();
      if (typeof image.value === "string" && image.value) {
        return `<div class="mb-1"><span class="badge bg-info text-dark" title="${escapeHtml(image.value)}"><i class="bi bi-box"></i> ${label}</span> <code class="day0-image" title="${escapeHtml(image.value)}">${escapeHtml(image.value)}</code></div>`;
      }
      return `<div class="mb-1"><span class="badge bg-light text-dark border" title="Missing recipe image is non-blocking (NQ-07 A)"><i class="bi bi-dash-circle"></i> ${label} ${escapeHtml(imageNote(image))}</span></div>`;
    })
    .join("");
}

function recipeNpuCell(m) {
  const recipe = m.recipe || {};
  if (recipe.status === "missing") return '<span class="text-muted small">No recipe</span>';
  if (recipe.status === "pending") return `${statusBadge("pending")}<div class="small text-muted mt-1">Recipe parser unavailable</div>`;
  const hws = new Set();
  if (p11Required(state.data)) {
    // P-11 hardware scope A2/A3/A5 (A2 not excluded). Recipe NPUs = hardware with
    // required recipe cells for this submodel (after variant filter); recipe-wide
    // images stay in the Recipe image column.
    for (const cell of recipe.hardware_matrix || []) {
      if (cell && cell.required === true && ["a2", "a3", "a5"].includes(cell.hardware)) hws.add(cell.hardware);
    }
  } else {
    for (const cell of recipe.required_cells || []) {
      if (cell && (cell.hw === "a3" || cell.hw === "a5")) hws.add(cell.hw);
    }
    for (const hw of ["a3", "a5"]) {
      const image = (recipe.image || {})[hw];
      if (image && image.value) hws.add(hw);
    }
  }
  if (!hws.size) return '<span class="text-warning small">No NPU listed</span>';
  const badges = ["a2", "a3", "a5"]
    .filter((hw) => hws.has(hw))
    .map((hw) => `<span class="badge bg-danger-subtle text-danger-emphasis border me-1" title="Listed by the recipe; not a CI runner">${hw.toUpperCase()}</span>`)
    .join("");
  const href = recipe.cookbook_url || recipe.source_url;
  return href ? linkHtml(href, badges, 'title="Open the cookbook page"') : badges;
}

function prCell(m) {
  const prs = m.prs || {};
  const total = intOrNull(prs.total);
  if (prs.available === true && prs.pending !== true && total != null) {
    const merged = intOrNull(prs.merged);
    const open = intOrNull(prs.open);
    return `<div><span class="text-success fw-bold">${escapeHtml(String(merged == null ? 0 : merged))} merged</span> &middot; <span class="text-primary fw-bold">${escapeHtml(String(open == null ? 0 : open))} open</span></div><div class="small text-muted">${escapeHtml(String(total))} NPU PRs naming it</div>`;
  }
  const note = prs.note || "NPU PR snapshot unavailable";
  return `<span class="badge bg-light text-dark border" title="${escapeHtml(note)}"><i class="bi bi-hourglass"></i> Pending</span><div class="small text-muted mt-1">${escapeHtml(note)}</div>`;
}

function prsDetailHtml(m) {
  const prs = m.prs || {};
  if (prs.available !== true || prs.pending === true || intOrNull(prs.total) == null) {
    const note = prs.note || "NPU PR snapshot unavailable";
    return `<div class="text-muted small">NPU PRs pending — ${escapeHtml(note)}. Counts are not shown as 0.</div>`;
  }
  const items = Array.isArray(prs.items) ? prs.items : [];
  const merged = intOrNull(prs.merged);
  const open = intOrNull(prs.open);
  const total = intOrNull(prs.total);
  const windowText = prs.window_start && prs.window_end ? `${prs.window_start}..${prs.window_end}` : "the 1-year window";
  const head = `<div class="small fw-bold mb-1">${escapeHtml(String(merged == null ? 0 : merged))} merged &middot; ${escapeHtml(String(open == null ? 0 : open))} open <span class="fw-normal text-muted">&middot; ${escapeHtml(String(total == null ? 0 : total))} NPU PRs naming it</span></div>`;
  if (!items.length) {
    return `${head}<div class="text-muted small">No merged/open <code>label:npu</code> PR titles name this model in ${escapeHtml(windowText)}.</div>`;
  }
  const rows = items.map((item) => {
    const state = item.state === "open" ? "open" : "merged";
    const stateBadge = `<span class="badge ${state === "open" ? "bg-primary" : "bg-success"}">${escapeHtml(state)}</span>`;
    const revertBadge = item.revert ? ' <span class="badge bg-warning text-dark" title="Title starts with Revert; badge only, no count impact">revert</span>' : "";
    const matchBadge = `<span class="badge bg-light text-dark border" title="Title alias match: ${escapeHtml(item.match || "base")}">${escapeHtml(item.match || "base")}</span>`;
    const alias = item.matched_alias ? ` <code class="small">${escapeHtml(item.matched_alias)}</code>` : "";
    const title = item.url ? linkHtml(item.url, escapeHtml(item.title || "PR")) : escapeHtml(item.title || "PR");
    const number = item.number != null ? `#${escapeHtml(String(item.number))} ` : "";
    const stamp = typeof (item.merged_at || item.created_at) === "string" ? (item.merged_at || item.created_at) : "";
    const date = stamp.length >= 10 ? stamp.slice(0, 10) : "";
    const meta = [item.author ? `@${item.author}` : "", state === "open" ? "opened" : "merged", date].filter(Boolean).join(" &middot; ");
    return `<li class="mb-1">${stateBadge} ${number}${title}${revertBadge} ${matchBadge}${alias}<div class="small text-muted">${meta}</div></li>`;
  }).join("");
  return `${head}<ul class="list-unstyled mb-1 small day0-pr-list">${rows}</ul><div class="small text-muted">Identity: <code>label:npu</code> only; title aliases (base-only counts for variants; multi-model titles count for each); <code>Revert</code> badge only; day0 flag not used; ${escapeHtml(windowText)} merged+open; no all-PR denominator.</div>`;
}

/* --- expanded detail (AMD section order) ---------------------------------- */

function coverageBadge(status) {
  const meta = MATRIX_META[status] || MATRIX_META.unknown;
  return `<span class="badge ${meta.badge}">${escapeHtml(meta.label)}</span>`;
}

function p11RecipeCellHtml(cell) {
  const hw = String(cell.hardware || "").toUpperCase();
  if (cell.recipe_status === "missing") return '<span class="badge bg-light text-dark border">No recipe</span>';
  if (cell.recipe_status === "pending") return '<span class="badge bg-light text-dark border">Recipe parser unavailable</span>';
  if (cell.recipe_status === "excluded") {
    return `<span class="badge bg-light text-dark border">Excluded</span> <span class="small text-muted">(${escapeHtml(cell.recipe_excluded_reason || "no static cells")})</span>`;
  }
  if (cell.recipe_status === "filtered_out") {
    const filter = Array.isArray(cell.recipe_variant_filter) && cell.recipe_variant_filter.length
      ? ` (variant filter: ${escapeHtml(cell.recipe_variant_filter.join(", "))})`
      : "";
    return `<span class="badge bg-light text-dark border">No ${escapeHtml(hw)} recipe cells for this submodel</span><div class="small text-muted">${escapeHtml(String(cell.recipe_cells_filtered_out || 0))} cell${(cell.recipe_cells_filtered_out || 0) === 1 ? "" : "s"} filtered out${filter}</div>`;
  }
  const cells = Array.isArray(cell.recipe_cells) ? cell.recipe_cells : [];
  if (!cells.length) return `<span class="text-muted small">No ${escapeHtml(hw)} recipe cells</span>`;
  return cells.map((recipeCell) => {
    const bits = [
      recipeCell.quant || "—",
      recipeCell.strategy || "—",
      recipeCell.nodes || "—",
      recipeCell.variant ? String(recipeCell.variant) : null,
    ].filter(Boolean).map((value) => escapeHtml(String(value))).join(" &middot; ");
    const verified = recipeCell.verified === true
      ? '<span class="text-success">verified</span>'
      : `<span class="text-warning" title="Unverified recipe cell; P-11 still counts it (verified=false)">${recipeCell.verified === false ? "UNVERIFIED" : "unverified?"}</span>`;
    return `<div class="small">${bits} &middot; ${verified}</div>`;
  }).join("");
}

function p11CellCiHtml(cell) {
  const jobs = Array.isArray(cell.jobs) ? cell.jobs : [];
  const parts = [`<div class="small"><strong>${escapeHtml(String(cell.dedicated || 0))}</strong> model &middot; <strong>${escapeHtml(String(cell.shared || 0))}</strong> shared</div>`];
  const shown = jobs.slice(0, 4);
  for (const job of shown) {
    const meta = JOB_VERDICT[job.verdict] || JOB_VERDICT.no_result;
    const scope = job.scope === "model" ? "dedicated" : "shared";
    parts.push(`<div class="small text-truncate" title="${escapeHtml(`${jobLabel(job)} (${meta.label}, ${scope})`)}"><span class="${meta.cls}">●</span> ${escapeHtml(jobLabel(job))} <span class="text-muted">${escapeHtml(scope)}</span></div>`);
  }
  if (jobs.length > shown.length) parts.push(`<div class="small text-muted">+${escapeHtml(String(jobs.length - shown.length))} more job${jobs.length - shown.length === 1 ? "" : "s"} (see jobs below)</div>`);
  if (!jobs.length) parts.push('<div class="small text-muted">No mapped job on this hardware</div>');
  return parts.join("");
}

function p11MatrixHtml(m) {
  const ci = m.ci || {};
  const cells = Array.isArray(ci.hardware_matrix) ? ci.hardware_matrix : [];
  const byHw = {};
  for (const cell of cells) if (cell && cell.hardware) byHw[cell.hardware] = cell;
  const rows = ["a2", "a3", "a5"].map((hw) => {
    const cell = byHw[hw] || {
      hardware: hw,
      required: false,
      status: "not_required",
      covered: false,
      dedicated: 0,
      shared: 0,
      tests: null,
      jobs: [],
      recipe_cells: [],
      recipe_status: "missing",
    };
    const required = cell.required === true
      ? '<span class="badge bg-primary-subtle text-primary-emphasis border">Required</span>'
      : '<span class="badge bg-light text-dark border">Not required</span>';
    const tests = intOrNull(cell.tests) == null
      ? '<span class="text-muted">pending</span>'
      : escapeHtml(String(cell.tests));
    const covered = cell.covered === true ? '<span class="text-success">covered</span>' : '<span class="text-muted">not covered</span>';
    return `<tr class="${cell.required ? "" : "text-muted"}">
      <th class="text-nowrap">${escapeHtml(hw.toUpperCase())}<div class="small fw-normal text-muted">${covered}</div></th>
      <td>${p11RecipeCellHtml(cell)}</td>
      <td>${required}</td>
      <td>${p11CellCiHtml(cell)}</td>
      <td>${tests}</td>
      <td>${coverageBadge(cell.status || "unknown")}</td>
    </tr>`;
  }).join("");
  return `<div class="table-responsive"><table class="table table-sm table-bordered align-middle mb-1 day0-matrix"><thead class="table-light"><tr><th>Hardware</th><th>Recipe cells (quant &middot; strategy &middot; nodes &middot; variant &middot; verified)</th><th>Required</th><th>CI coverage (model / shared)</th><th>Tests</th><th>Status</th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="small text-muted">P-11 provisional (formal P-09 pending): required units are <strong>model + hardware</strong> (A2/A3/A5; A2 not excluded; current 13 have no A2 cells); multiple quant/strategy/nodes cells collapse into one unit and stay as metadata; unverified cells count (verified=false); dynamic/no-static-cell recipes are excluded; no-recipe models are <code>not_required</code>. Dedicated jobs decide pass/fail; shared jobs are coverage only; required + shared without dedicated = <code>shared_only</code>; required with no CI = <code>missing</code>; dedicated+shared = dedicated decides. Where a model sets <code>recipe_variants</code> (DeepSeek-V4 Flash <code>flash-official</code>, Pro <code>pro-official</code>), recipe cells that expose a different <code>variant</code> are excluded from required units and shown as filtered out; cells without <code>variant</code> and other models are unchanged. Jobs with unknown hardware (e.g. CPU aggregator <code>extra-a-test-npu</code>) count for model pass/fail but are excluded from A2/A3/A5 cells. Tests = registered NPU tests attributed to that hardware via suite token/multi-node A3; tests are reported even when no recipe exists.</div>`;
}

function coverageMatrixHtml(m) {
  if (p11Required(state.data)) return p11MatrixHtml(m);
  const matrix = (m.ci || {}).coverage_matrix || {};
  const hws = Object.keys(matrix);
  if (!hws.length) return '<div class="text-muted small">No A3 / A5 recipe cells in this payload.</div>';
  const quants = Array.from(new Set(hws.flatMap((hw) => Object.keys(matrix[hw] || {}))));
  const head = quants.map((quant) => `<th class="text-nowrap">${escapeHtml(quant.toUpperCase())}</th>`).join("");
  const rows = hws
    .map((hw) => {
      const cells = quants
        .map((quant) => {
          const status = (matrix[hw] || {})[quant];
          if (!status) return '<td class="text-muted">&mdash;</td>';
          return `<td>${coverageBadge(status)}</td>`;
        })
        .join("");
      return `<tr><th class="text-nowrap">${escapeHtml(hw)}</th>${cells}</tr>`;
    })
    .join("");
  return `<div class="table-responsive"><table class="table table-sm table-bordered align-middle mb-1 day0-matrix"><thead class="table-light"><tr><th>Hardware</th>${head}</tr></thead><tbody>${rows}</tbody></table></div>
    <div class="small text-muted">A cell is covered when a mapped CI job on that hardware ran in the window (model or shared); only model CI jobs decide pass rate. Suite mappings that carry cell dimensions narrow coverage.</div>`;
}

function requiredCellsTable(m) {
  if (p11Required(state.data)) return "";
  const cells = (m.recipe || {}).required_cells || [];
  if (!cells.length) return "";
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
        <td>${coverageBadge(cell.status || "unknown")}</td>
        <td class="small">${escapeHtml(suites)}</td>
      </tr>`;
    })
    .join("");
  return `<details class="mt-2"><summary class="small text-muted" style="cursor: pointer;">Required recipe cells (${escapeHtml(String(cells.length))})</summary><div class="table-responsive mt-2"><table class="table table-sm mb-0 day0-detail-table"><thead class="table-light"><tr><th>HW</th><th>Variant</th><th>Quant</th><th>Strategy</th><th>Nodes</th><th>Extra</th><th>Verified</th><th>CI</th><th>Suites</th></tr></thead><tbody>${rows}</tbody></table></div></details>`;
}

function ciJobsTable(m) {
  const jobs = (m.ci || {}).jobs || [];
  if (!jobs.length) {
    if ((m.ci || {}).mapping_status === "pending") return '<div class="text-muted small">CI jobs are not loaded for this model.</div>';
    return '<div class="text-muted small">No mapped CI job result in the window.</div>';
  }
  const failing = jobs.some((job) => job.scope === "model" && job.verdict === "failing");
  const rows = jobs
    .map((job) => {
      const suite = job.suite || "job";
      const meta = JOB_VERDICT[job.verdict] || JOB_VERDICT.no_result;
      const jobCell = job.html_url
        ? linkHtml(job.html_url, escapeHtml(suite))
        : escapeHtml(suite);
      const cellFix = failing ? jobCauseFixCells(job, m) : null;
      const causeCells = failing
        ? `<td class="small">${cellFix.cause}</td><td class="small">${cellFix.fix}</td>`
        : "";
      const caseCell = job.case
        ? `<code class="small" title="${escapeHtml(job.case)}">${escapeHtml(job.case)}</code>`
        : '<span class="text-muted">—</span>';
      return `<tr>
        <td>${jobCell}<div class="small text-muted">${escapeHtml(job.workflow || "")}${job.scope === "shared" ? " &middot; shared" : ""}</div></td>
        <td>${caseCell}</td>
        <td>${escapeHtml(String(job.hardware || "—").toUpperCase())}</td>
        <td>${verdictHtml(job.verdict || job.status || "no_result")}</td>
        <td class="small">${escapeHtml(job.scope === "shared" ? "coverage only" : "model CI")}</td>
        <td class="small text-nowrap">${escapeHtml(job.completed_at || job.created_at || "—")}</td>
        ${causeCells}
      </tr>`;
    })
    .join("");
  const prHead = failing ? "<th>Cause PR</th><th>In-flight fix</th>" : "";
  const cf = (state.data && state.data.cause_fix) || {};
  let prNote = "";
  if (failing) {
    if (cf.available === true) {
      const dates = (cf.reports || []).map((report) => report.date).filter(Boolean);
      prNote = `<div class="small text-muted">Cause PR / In-flight fix come from the CI Monitor AI report${
        dates.length ? ` (${escapeHtml(dates.join(", "))})` : ""
      }, mapped by exact job id, a model multi-node case in the job name, or an exact registered NPU test file path; a cause is the bot's hypothesis, not a verified bisect. Problems not mapped to a specific job are reported at the model row. The same report drives the Nightly CI page's Cause &amp; Fix PRs.</div>`;
    } else {
      prNote = '<div class="small text-muted">Cause/Fix: no CI Monitor AI report is published yet; the cells show &mdash; and no PR or problem is invented.</div>';
    }
  }
  return `<div class="table-responsive"><table class="table table-sm mb-0 day0-detail-table"><thead class="table-light"><tr><th>Job</th><th>Case</th><th>NPU</th><th>Result</th><th>Scope</th><th>Completed</th>${prHead}</tr></thead><tbody>${rows}</tbody></table></div>${prNote}`;
}

function recipeImageDetailHtml(m) {
  const recipe = m.recipe || {};
  if (recipe.status === "missing") return '<span class="text-muted">No recipe matched</span>';
  if (recipe.status === "pending") return '<span class="text-muted">Recipe parser unavailable</span>';
  const images = recipe.image || {};
  const rows = ["a3", "a5"]
    .map((hw) => {
      const image = images[hw] || {};
      const label = hw.toUpperCase();
      if (image.value) {
        return `<div class="mb-1"><span class="badge bg-info text-dark"><i class="bi bi-box"></i> ${label}</span> <code class="day0-image d-inline-block" title="${escapeHtml(image.value)}">${escapeHtml(image.value)}</code> <span class="small text-muted">source: ${escapeHtml(image.source || "recipe")}</span></div>`;
      }
      return `<div class="mb-1"><span class="badge bg-light text-dark border"><i class="bi bi-dash-circle"></i> ${label} ${escapeHtml(imageNote(image))}</span> <span class="small text-muted">source: ${escapeHtml(image.source || "unknown")} &middot; non-blocking (NQ-07 A)</span></div>`;
    })
    .join("");
  return `${rows}<div class="small text-muted mt-1">Deployment image / Docker Hub tag check: not collected; this AMD slot stays empty and deployable on NPU stays pending.</div>`;
}

function checkpointsDetailHtml(m) {
  const field = (m.fields_status || {}).checkpoints;
  if (field === "pending") {
    return '<div class="text-muted small">Checkpoint list/source is pending business confirmation (P-03). Recipe <code>modelNames</code> candidates are parser readiness info only and are not used here.</div>';
  }
  const items = Array.isArray(m.checkpoints) ? m.checkpoints : [];
  if (!items.length) return '<div class="text-muted small">No checkpoint links configured for this model.</div>';
  return `<ul class="list-unstyled mb-0 small">${items
    .map((item) => {
      const label = item.id || item.url || "checkpoint";
      return `<li>${item.url ? link(item.url, label) : escapeHtml(label)} <span class="small text-muted">${escapeHtml(item.source || "unknown")} &middot; ${escapeHtml(item.status || "pending")}</span></li>`;
    })
    .join("")}</ul>`;
}

function recipeDetailHtml(m) {
  const recipe = m.recipe || {};
  const files = Array.isArray(recipe.files) ? recipe.files : [];
  const sourceUrls = Array.isArray(recipe.source_urls) ? recipe.source_urls : [];
  const cookbook = recipe.cookbook_url
    ? linkHtml(recipe.cookbook_url, "cookbook page", 'title="Open the SGLang Cookbook page"')
    : '<span class="text-muted">no cookbook page</span>';
  const sourceLinks = (sourceUrls.length
    ? sourceUrls.map((url, index) => {
        const label = files[index] || url;
        return url ? link(url, label) : escapeHtml(label);
      })
    : files.map((file) => {
        const url = recipeUrl(file);
        return url ? link(url, file) : escapeHtml(file);
      })).join("<br>");
  const lines = [
    `<div><strong>Cookbook:</strong> ${cookbook}</div>`,
    `<div class="mt-1"><strong>Recipe source:</strong> ${sourceLinks || '<span class="text-muted">' + (recipe.status === "matched" ? "no source link" : (recipe.status === "pending" ? "recipe parser unavailable" : "no recipe matched")) + "</span>"}</div>`,
  ];
  if (recipe.status === "missing") {
    lines.push('<div class="mt-1 text-muted">No recipe matched; no recipe cells, NPUs or source listed.</div>');
  } else if (recipe.status === "pending") {
    lines.push('<div class="mt-1 text-muted">Recipe parser unavailable; recipe cells/NPUs are not claimed.</div>');
  } else {
    const hardware = Array.isArray(recipe.supported_hardware) && recipe.supported_hardware.length
      ? recipe.supported_hardware.map((hw) => `<span class="badge bg-light text-dark border fw-normal me-1">${escapeHtml(String(hw).toUpperCase())}</span>`).join("")
      : '<span class="text-muted">—</span>';
    const runMode = recipe.run_mode && recipe.run_mode !== "unknown" ? escapeHtml(recipe.run_mode) : '<span class="text-muted">unknown</span>';
    const npuList = Array.from(new Set([
      ...((recipe.required_cells || []).map((cell) => cell.hw || cell.hardware).filter((hw) => (p11Required(state.data) ? ["a2", "a3", "a5"] : ["a3", "a5"]).includes(hw))),
      ...(p11Required(state.data) ? [] : ["a3", "a5"].filter((hw) => (recipe.image || {})[hw] && (recipe.image || {})[hw].value)),
    ])).map((hw) => hw.toUpperCase());
    lines.push(`<div class="mt-1"><strong>Recipe lists:</strong> ${npuList.length ? escapeHtml(npuList.join(", ")) : "no NPU listed"} <span class="text-muted">&middot; supported hardware:</span> ${hardware}</div>`);
    lines.push(`<div class="mt-1"><strong>Run mode:</strong> ${runMode}</div>`);
  }
  return `<div class="small">${lines.join("")}</div>`;
}

function testsDetailHtml(m) {
  const tests = m.tests || {};
  if (tests.available !== true || tests.pending === true || intOrNull(tests.total) == null) {
    const note = tests.note || "registered NPU test data unavailable";
    return `<div class="text-muted small">NPU tests pending — ${escapeHtml(note)}. Counts are not shown as 0.</div>`;
  }
  const items = Array.isArray(tests.items) ? tests.items : [];
  const total = intOrNull(tests.total) || 0;
  const scheduled = intOrNull(tests.scheduled) || 0;
  const notScheduled = intOrNull(tests.not_scheduled) || 0;
  const head = `<div class="small fw-bold mb-1">${escapeHtml(String(total))} registered NPU test file${total === 1 ? "" : "s"} <span class="fw-normal text-muted">&middot; ${escapeHtml(String(scheduled))} scheduled &middot; ${escapeHtml(String(notScheduled))} not scheduled</span></div>`;
  if (!items.length) {
    return `${head}<div class="text-muted small">No registered NPU test file path matches this model in the local clone.</div>`;
  }
  const rows = items.map((item) => {
    const path = item.path || "";
    const url = recipeUrl(path);
    const pathHtml = url ? linkHtml(url, escapeHtml(path), `title="${escapeHtml(path)}"`) : `<code>${escapeHtml(path)}</code>`;
    const kindBadge = `<span class="badge bg-light text-dark border">${escapeHtml(item.kind || "test")}</span>`;
    const suite = item.suite ? `<span class="small text-muted">${escapeHtml(item.suite)}</span>` : '<span class="small text-muted">—</span>';
    const schedBadge = item.scheduled
      ? '<span class="badge bg-success">scheduled</span>'
      : '<span class="badge bg-light text-dark border">not scheduled</span>';
    const disabledBadge = item.disabled
      ? ` <span class="badge bg-warning text-dark" title="${escapeHtml(item.disabled_reason || "register_npu_ci disabled")}">disabled</span>`
      : "";
    const multiBadge = item.multi_node && item.case ? ` <span class="small text-muted">case: ${escapeHtml(item.case)}</span>` : "";
    return `<li class="mb-1">${kindBadge} ${schedBadge}${disabledBadge} ${pathHtml}<div class="small text-muted">${suite}${multiBadge}</div></li>`;
  }).join("");
  const commit = tests.source_commit ? ` at <code>${escapeHtml(String(tests.source_commit).slice(0, 12))}</code>` : "";
  return `${head}<ul class="list-unstyled mb-1 small day0-test-list">${rows}</ul><div class="small text-muted">Unique registered NPU test files: <code>test/registered/npu/**/*.py</code> <code>register_npu_ci(...)</code> + nightly multi-node matrix cases${commit}; scheduled = nightly-*/extra-* suites or multi-node matrix; full-* kept as not scheduled; disabled is the registration marker (matrix cases still scheduled).</div>`;
}

function detailHtml(m) {
  return `<div class="row g-3 py-2" style="font-size: 0.83rem;">
    <div class="col-12">
      <div class="fw-bold mb-1">${p11Required(state.data) ? "A2 / A3 / A5 hardware coverage (P-11)" : "A3 / A5 quantization coverage"}</div>
      ${coverageMatrixHtml(m)}
      ${requiredCellsTable(m)}
    </div>
    <div class="col-xl-4">
      <div class="fw-bold mb-1">Recipe image</div>${recipeImageDetailHtml(m)}
      <div class="fw-bold mt-3 mb-1">NPU checkpoints</div>${checkpointsDetailHtml(m)}
      <div class="fw-bold mt-3 mb-1">Recipe NPUs <span class="text-muted fw-normal">(not CI runners)</span></div>${recipeDetailHtml(m)}
    </div>
    <div class="col-xl-8">
      <div class="fw-bold mb-1">NPU CI jobs</div>
      ${ciJobsTable(m)}
      <div class="small text-muted mt-1">Pass rate counts model-dedicated jobs only; shared/generic jobs count as coverage only. Manual full-test runs are kept separate (not counted).</div>
    </div>
    <div class="col-xl-4">
      <div class="fw-bold mb-1">NPU tests <span class="text-muted fw-normal">registered files</span></div>
      ${testsDetailHtml(m)}
    </div>
    <div class="col-xl-8">
      <div class="fw-bold mb-1">NPU PRs <span class="text-muted fw-normal">label:npu &middot; title aliases</span></div>
      ${prsDetailHtml(m)}
    </div>
  </div>`;
}

function recipeUrl(file) {
  if (typeof file !== "string" || !file) return null;
  const sources = (state.data && state.data.sources) || {};
  const repo = sources.recipe_repo || "sgl-project/sglang";
  const commit = (state.data && state.data.source && state.data.source.commit) || "main";
  return `https://github.com/${repo}/blob/${commit}/${file}`;
}

/* --- footnote / legend ---------------------------------------------------- */

function renderFootnote(doc) {
  const note = el("day0-parser-note");
  if (note) note.textContent = parserFootnoteText(doc);
  const testsNote = el("day0-tests-note");
  if (testsNote) {
    const src = doc.sources || {};
    const root = src.tests_root || "test/registered/npu";
    const workflow = src.tests_multi_node_workflow || ".github/workflows/nightly-test-npu.yml";
    const commit = src.tests_source_commit || (doc.source && doc.source.commit) || "";
    const loaded = src.tests_data_loaded === true;
    const cases = src.tests_multi_node_cases;
    testsNote.textContent = `NPU tests (registered files): unique files under test/registered/npu with register_npu_ci(...) (suite/nightly/disabled) attributable by model test-path aliases (base-only same-family rule; diffusion/generic/infra excluded), plus nightly-test-npu.yml multi-node test_config cases; ${loaded ? `${cases == null ? "" : `${cases} multi-node cases; `}source ${root} + ${workflow}${commit ? ` at ${String(commit).slice(0, 12)}` : ""}` : "source unavailable/pending"}. scheduled = suite in nightly-*/extra-* (the 3 Day-0 workflows) or nightly multi-node matrix; full-* tests are kept with scheduled=false; disabled is the register_npu_ci marker (matrix cases still scheduled); missing/parser failure stays pending with a warning, never 0.`;
  }
  const prsNote = el("day0-prs-note");
  if (prsNote) {
    const src = doc.sources || {};
    const start = src.prs_window_start || "2025-12-26";
    const end = src.prs_window_end || "2026-12-25";
    const loaded = src.prs_data_loaded === true;
    prsNote.textContent = `PR attribution (approved 2026-12-26): identity is label:npu only (no [NPU]/[Ascend] title-tag identity, no author matching, no deepseek label, no sections, no day0 metric). Titles are matched case-insensitively on normalized tokens (-/_/space/dot equivalent, word boundaries); base-only titles count for all variants, variant-specific titles only that variant, multi-model titles count for each; 1-year window ${start}..${end}, merged+open; no all-PR/non-NPU denominator; missing snapshot stays pending with a warning, never 0.${loaded ? "" : " Current snapshot: unavailable/pending."}`;
  }
  const provisional = doc.models_provisional === true;
  const provisionalNote = el("day0-provisional-note");
  if (provisionalNote) {
    provisionalNote.hidden = !provisional;
    if (provisional) {
      const count = Array.isArray(doc.models) ? doc.models.length : 0;
      const p11 = p11Required(doc);
      provisionalNote.textContent = `Provisional model list (P-01 final + P-10 pending): the ${count} models with dedicated tests in the 3 Day-0 workflows are shown temporarily; the final model list still needs business confirmation. ${p11 ? "Required/matrix data is provisional under the temporary P-11 model+hardware rule; formal P-09 business confirmation remains pending." : "Required-cell rules remain provisional (P-09)."}`;
    }
  }
  const requiredNote = el("day0-required-cells-note");
  if (requiredNote) {
    const req = pendingItems(doc).find((item) => item.key === "required_cells");
    requiredNote.hidden = !req;
    if (req) {
      const p11 = p11Required(doc);
      requiredNote.textContent = `${p11 ? "Required recipe cells (formal P-09 pending; temporary P-11 rule)" : `Required recipe cells (${req.id || "P-09"} pending)`}: ${req.description} Current handling: ${req.current_handling}`;
    }
  }
  const causeNote = el("day0-cause-fix-note");
  if (causeNote) causeNote.textContent = causeFixFootnote(doc);
  const legend = el("day0-legend");
  if (!legend) return;
  const sources = doc.sources || {};
  const modules = doc.modules || {};
  const pending = pendingItems(doc);
  let sourceText;
  if (modules.ci && modules.ci.status === "pending") sourceText = "Job results are pending model list (P-01); CI workflows are confirmed.";
  else if (sources.ci_data_loaded) sourceText = "Job results are from the published Nightly CI run details.";
  else if (modules.ci && modules.ci.status === "unavailable") sourceText = "Job results are unavailable (CI data source not loaded).";
  else sourceText = "No job results in the current snapshot.";
  const pendingText = pending.length ? ` ${pending.length} pending business input${pending.length === 1 ? "" : "s"}.` : "";
  legend.innerHTML = `<span class="text-success">&#9679;</span> passed <span class="text-danger">&#9679;</span> failed <span class="text-muted">&#9679;</span> no result <span class="text-primary">&#9679;</span> in progress. ${escapeHtml(sourceText)}${escapeHtml(pendingText)}`;
}

/* --- top-level render / init --------------------------------------------- */

function render(data) {
  const doc = data && typeof data === "object" ? data : {};
  state.data = doc;
  state.family = "";
  state.status = "";
  state.image = "";
  state.opened.clear();
  renderHeader(doc);
  renderSignals(doc);
  renderSummary(doc);
  renderFilters(doc);
  renderTable();
  renderFootnote(doc);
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
      if (!button || !state.data) return;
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
  const imageSelect = el("day0-image");
  if (imageSelect) {
    imageSelect.addEventListener("change", () => {
      state.image = imageSelect.value || "";
      if (state.data) {
        renderImageNote(state.data);
        renderTable();
      }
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
  const shot = el("day0-shot");
  if (shot) {
    shot.addEventListener("click", copyDay0Image);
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
