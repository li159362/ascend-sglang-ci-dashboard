/* Summary page controller (AMD Summary layout, NPU data only).
 *
 * One card per existing NPU page; each card is built from the JSON that page
 * already loads (SUMMARY_SOURCES in summary-render.js lists the endpoints).
 * There is no Summary collector/API of its own. A card whose data fails to
 * load says so and leaves the others alone.
 *
 * Mirrors AMD's summary: 4 cards in a responsive row, "Needs attention"
 * collapsible panel aggregating card signals, per-card "Updated X ago", and
 * "Copy as image" using the vendored html2canvas (loaded on first click).
 */
import {
  SUMMARY_SOURCES,
  SUMMARY_WINDOW_DAYS,
  escapeHtml,
  renderCoverage,
  renderDay0,
  renderNightly,
  renderNpuPrs,
} from "./summary-render.js";

const Shell = window.AppShell || {
  appUrl: (path) => path,
  formatTimestamp: (value) => value || "",
  setUpdatedAt: () => "",
};

function apiUrl(path) {
  return typeof Shell.appUrl === "function" ? Shell.appUrl(path) : path;
}

const RENDERERS = {
  coverage: (data) => renderCoverage(data, { href: apiUrl }),
  nightly: (data) => renderNightly(data, { windowDays: SUMMARY_WINDOW_DAYS }),
  day0: (data) => renderDay0(data),
  "npu-prs": (open, merged, upstream) => renderNpuPrs(open, merged, upstream),
};

const SECTIONS = SUMMARY_SOURCES.map((section) => ({
  ...section,
  urls: section.urls.map(apiUrl),
  optional: (section.optional || []).map(apiUrl),
  render: RENDERERS[section.key],
}));

const LEVEL_BADGE = {
  good: ["bg-success", "OK"],
  warn: ["bg-warning text-dark", "Check"],
  bad: ["bg-danger", "Failing"],
  running: ["bg-primary", "Running"],
  unknown: ["bg-secondary", "No data"],
};
const SEVERITY_RANK = { error: 3, warning: 2, info: 1 };

const attention = {};
let pending = SECTIONS.length;
let lastAsOf = "";
let attentionAutoOpened = false;
let allLoaded;
const loaded = new Promise((resolve) => {
  allLoaded = resolve;
});

/* --- helpers ---------------------------------------------------------------- */

function fetchJson(url) {
  return fetch(url, { cache: "no-store" }).then((response) => {
    if (!response.ok) {
      throw new Error(response.status === 404 ? "not published yet" : `HTTP ${response.status}`);
    }
    return response.json();
  });
}

function ago(value) {
  const time = new Date(value).getTime();
  if (Number.isNaN(time)) return "";
  const mins = Math.max(0, Math.round((Date.now() - time) / 60000));
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}

function safeLink(url, html, cls) {
  if (!/^https:\/\//.test(url || "")) return html;
  return `<a href="${escapeHtml(url)}" target="_blank" rel="noopener" class="${cls || "text-decoration-none"}">${html}</a>`;
}

function noteAsOf(value) {
  const time = new Date(value).getTime();
  if (Number.isNaN(time)) return;
  if (!lastAsOf || time > new Date(lastAsOf).getTime()) lastAsOf = value;
}

/* --- card plumbing ---------------------------------------------------------- */

function setAttentionToggle(open) {
  const toggle = document.getElementById("sum-attention-toggle");
  if (!toggle) return;
  const icon = toggle.querySelector("i");
  const text = toggle.querySelector("span");
  if (icon) icon.className = `bi ${open ? "bi-chevron-up" : "bi-chevron-down"}`;
  if (text) text.textContent = open ? "Hide" : "Show";
  toggle.setAttribute("aria-expanded", open ? "true" : "false");
}

// Failed jobs are errors in the attention list; open the panel once on the
// first error so a failed Nightly run is visible without a click. The user can
// still collapse it afterwards and it will not reopen on the next poll/render.
function openAttentionIfFailure(hasFailure) {
  if (!hasFailure || attentionAutoOpened) return;
  attentionAutoOpened = true;
  const collapse = document.getElementById("sum-attention-collapse");
  if (!collapse || collapse.classList.contains("show")) return;
  const bootstrap = window.bootstrap;
  if (bootstrap && bootstrap.Collapse && typeof bootstrap.Collapse.getOrCreateInstance === "function") {
    bootstrap.Collapse.getOrCreateInstance(collapse, { toggle: false }).show();
  } else {
    collapse.classList.add("show");
    setAttentionToggle(true);
  }
}

function init() {
  SECTIONS.forEach((section) => {
    const card = document.getElementById(`sum-${section.key}`);
    if (!card) return;
    section.title = card.dataset.title || section.key;
    const open = card.querySelector(".sum-open");
    section.href = open ? open.getAttribute("href") : apiUrl("/");
    loadSection(section);
  });

  const collapse = document.getElementById("sum-attention-collapse");
  if (collapse) {
    collapse.addEventListener("show.bs.collapse", () => setAttentionToggle(true));
    collapse.addEventListener("hide.bs.collapse", () => setAttentionToggle(false));
  }
}

function loadSection(section) {
  if (typeof section.render !== "function") {
    fillCard(section, { level: "unknown", html: '<div class="text-muted">No renderer</div>' });
    settle();
    return;
  }
  const optional = section.optional.map((url) => fetchJson(url).catch(() => null));
  Promise.all(section.urls.map(fetchJson).concat(optional))
    .then((payloads) => {
      fillCard(section, section.render(...payloads));
    })
    .catch((error) => {
      fillCard(section, {
        level: "unknown",
        html: `<div class="text-muted"><i class="bi bi-exclamation-triangle"></i> Could not load: ${escapeHtml(
          error && error.message ? error.message : String(error)
        )}</div>`,
      });
    })
    .finally(settle);
}

function settle() {
  pending -= 1;
  renderAttention();
  if (!pending) {
    if (lastAsOf && typeof Shell.setUpdatedAt === "function") Shell.setUpdatedAt(lastAsOf);
    allLoaded();
  }
}

function fillCard(section, out) {
  const [cls, fallbackLabel] = LEVEL_BADGE[out.level] || LEVEL_BADGE.unknown;
  const badge = document.getElementById(`sum-${section.key}-status`);
  if (badge) {
    const parts =
      out.badges && out.badges.length ? out.badges : [{ text: out.status || fallbackLabel, level: out.level }];
    parts.forEach((part, index) => {
      const el = index === 0 ? badge : document.createElement("span");
      el.className = `badge sum-status ${(LEVEL_BADGE[part.level] || LEVEL_BADGE.unknown)[0]}${
        index ? " sum-status-extra ms-1" : ""
      }`;
      el.textContent = part.text;
      if (index) badge.parentElement.appendChild(el);
    });
  }
  const body = document.getElementById(`sum-${section.key}-body`);
  if (body) body.innerHTML = out.html || "";
  const age = document.getElementById(`sum-${section.key}-age`);
  if (age && out.asOf) {
    const rel = ago(out.asOf);
    age.textContent = rel ? `Updated ${rel}` : "";
    age.title = typeof Shell.formatTimestamp === "function" ? Shell.formatTimestamp(out.asOf) : String(out.asOf);
    noteAsOf(out.asOf);
  }
  attention[section.key] = (out.signals || []).map((signal) => Object.assign({ section }, signal));
}

function renderAttention() {
  const all = [].concat(...Object.values(attention));
  const shown = all
    .filter((item) => item.severity !== "info")
    .sort((a, b) => (SEVERITY_RANK[b.severity] || 0) - (SEVERITY_RANK[a.severity] || 0));
  const notes = all.length - shown.length;
  const box = document.getElementById("sum-attention");
  const count = document.getElementById("sum-attention-count");
  if (!box || !count) return;
  const loading =
    pending > 0
      ? '<div class="text-muted small mt-1"><span class="spinner-border spinner-border-sm"></span> Still loading&hellip;</div>'
      : "";
  if (!shown.length) {
    box.innerHTML =
      (pending > 0 ? "" : '<span class="text-success"><i class="bi bi-check-circle-fill"></i> Nothing flagged.</span>') + loading;
    count.textContent = notes ? `${notes} info note${notes === 1 ? "" : "s"} on the pages` : "";
    return;
  }
  count.textContent =
    `${shown.length} item${shown.length === 1 ? "" : "s"}` +
    (notes ? ` · ${notes} info note${notes === 1 ? "" : "s"} on the pages` : "");
  box.innerHTML =
    shown
      .map((item) => {
        const cls = item.severity === "error" ? "alert-danger" : "alert-warning";
        const icon = item.severity === "error" ? "bi-x-octagon-fill" : "bi-exclamation-triangle-fill";
        const more = item.url ? ` ${safeLink(item.url, '<i class="bi bi-box-arrow-up-right"></i>')}` : "";
        return `<div class="alert ${cls} py-1 px-2 mb-1"><i class="bi ${icon}"></i>
          <a href="${escapeHtml(item.section.href)}" class="badge bg-light text-dark border text-decoration-none me-1">${escapeHtml(
            item.section.title
          )}</a>
          ${escapeHtml(item.message)}${more}</div>`;
      })
      .join("") + loading;
  openAttentionIfFailure(shown.some((item) => item.severity === "error"));
}

/* --- Copy as image (local html2canvas) -------------------------------------- */

let html2canvasPromise = null;

function loadHtml2canvas() {
  if (window.html2canvas) return Promise.resolve(window.html2canvas);
  if (!html2canvasPromise) {
    html2canvasPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = apiUrl("/static/vendor/html2canvas/html2canvas.min.js");
      script.async = true;
      script.onload = () => (window.html2canvas ? resolve(window.html2canvas) : reject(new Error("html2canvas unavailable")));
      script.onerror = () => {
        html2canvasPromise = null;
        reject(new Error("html2canvas unavailable"));
      };
      document.head.appendChild(script);
    });
  }
  return html2canvasPromise;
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

function copyScreenshot(btn, region, name, ready) {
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
  const png = Promise.all([loadHtml2canvas(), ready])
    .then(([h2c]) => h2c(region, opts))
    .then((canvas) => new Promise((resolve, reject) => canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("empty image"))), "image/png")));
  const download = () =>
    png.then((blob) => {
      downloadBlob(blob, `${name}.png`);
      return "Downloaded PNG";
    });
  let done;
  try {
    // Start the clipboard write inside the click, as AMD does; the image
    // still renders while the browser accepts the promise.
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

function copySummaryImage() {
  copyScreenshot(
    document.getElementById("sum-shot"),
    document.getElementById("sum-capture"),
    `sglang-npu-ci-summary-${new Date().toISOString().slice(0, 10)}`,
    loaded
  );
}

window.copySummaryImage = copySummaryImage;

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
