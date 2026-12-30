/* Docker Images page controller.
 *
 * Fetches the three published snapshots under site/api/docker-images/
 * (status.json, releases.json, cann.json) through AppShell.appUrl and renders
 * the AMD Docker Image Status layout with NPU data (A3/950, CANN, NPU release
 * images). Pure rendering lives in docker-images-render.js and is Node-tested.
 * Copy as image uses the locally vendored html2canvas (loaded on first click);
 * no external assets or network calls are made by the page.
 */
import {
  escapeHtml,
  formatDateStr,
  gridHeadHtml,
  releaseHeadHtml,
  renderCannCiProvenance,
  renderCannGaps,
  renderCannNewest,
  renderCannPending,
  renderCannPrereleases,
  renderCannRows,
  renderCannSignals,
  renderCannSourcesNote,
  renderCannTracks,
  renderGridRows,
  renderReleaseRows,
  renderReleaseSignals,
  releaseDetailId,
  renderSignals,
  renderWorkflows,
} from "./docker-images-render.js";

const Shell = window.AppShell || {};
const state = { status: null, releases: null, cann: null };

const EXTERNAL = {
  hubNightly: "https://hub.docker.com/r/lmsysorg/sglang-npu-nightly/tags",
  hubRelease: "https://hub.docker.com/r/lmsysorg/sglang-npu/tags",
  nightlyWorkflow:
    "https://github.com/sgl-project/sglang/actions/workflows/release-docker-npu-nightly.yml",
  releaseWorkflow:
    "https://github.com/sgl-project/sglang/actions/workflows/release-docker-npu.yml",
  cannBulletins: "https://www.hiascend.com/productbulletins",
  cannDownload: "https://www.hiascend.com/developer/download/community/result?module=cann",
  cannNotes:
    "https://www.hiascend.com/document/detail/zh/CANNCommunityEdition/920/softwareinst/releasenote/9.2.0/release-notes.md",
  cannCompat: "https://www.hiascend.com/developer/download/compatibility",
};

function el(id) {
  return document.getElementById(id);
}

function apiUrl(path) {
  if (typeof Shell.appUrl === "function") return Shell.appUrl(path);
  if (typeof window.appUrl === "function") return window.appUrl(path);
  return path;
}

function formatter() {
  return {
    timestamp: (value) =>
      typeof window.formatTimestamp === "function"
        ? window.formatTimestamp(value)
        : value == null || value === ""
          ? "—"
          : String(value),
    shortTime: (value) =>
      typeof window.formatShortTime === "function" ? window.formatShortTime(value) : "",
    isoDate: (value) =>
      typeof window.formatIsoDate === "function"
        ? window.formatIsoDate(value)
        : value == null || value === ""
          ? "—"
          : String(value).slice(0, 10),
    date: (value) =>
      typeof window.formatDate === "function"
        ? window.formatDate(value)
        : value == null || value === ""
          ? "—"
          : String(value).slice(0, 10),
  };
}

function setLink(id, url) {
  const node = el(id);
  if (!node) return;
  if (/^https:\/\//.test(String(url || ""))) {
    node.href = url;
  } else {
    node.removeAttribute("href");
  }
}

function fillLinks() {
  const cannLinks = state.cann && state.cann.links ? state.cann.links : {};
  setLink("link-hub-nightly", EXTERNAL.hubNightly);
  setLink("link-hub-nightly-2", EXTERNAL.hubNightly);
  setLink("link-nightly-workflow", EXTERNAL.nightlyWorkflow);
  setLink("link-nightly-workflow-2", EXTERNAL.nightlyWorkflow);
  setLink("link-release-workflow", EXTERNAL.releaseWorkflow);
  setLink("link-release-workflow-2", EXTERNAL.releaseWorkflow);
  setLink("link-release-hub", EXTERNAL.hubRelease);
  setLink("link-cann-bulletins", cannLinks.bulletins || EXTERNAL.cannBulletins);
  setLink("link-cann-download", cannLinks.download || EXTERNAL.cannDownload);
  setLink("link-cann-notes", cannLinks.release_notes || EXTERNAL.cannNotes);
  setLink("link-cann-compat", cannLinks.compatibility || EXTERNAL.cannCompat);
}

function alertHtml(kind, message) {
  const cls = kind === "danger" ? "alert-danger" : "alert-warning";
  const icon = kind === "danger" ? "bi-exclamation-triangle-fill" : "bi-exclamation-triangle";
  return `<div class="alert ${cls} py-2 mb-2 small"><i class="bi ${icon}"></i> ${escapeHtml(message)}</div>`;
}

function renderWarnings(containerId, warnings) {
  const node = el(containerId);
  if (!node) return;
  if (!warnings || !warnings.length) {
    node.innerHTML = "";
    return;
  }
  node.innerHTML = warnings
    .map((warning) => alertHtml("warning", `${warning.code}: ${warning.message}`))
    .join("");
}

function showError(id, message) {
  const node = el(id);
  if (!node) return;
  node.innerHTML = `<div class="alert alert-danger py-2 mb-0"><i class="bi bi-exclamation-triangle"></i> ${escapeHtml(message)}</div>`;
  node.style.display = "block";
}

function hideError(id) {
  const node = el(id);
  if (!node) return;
  node.style.display = "none";
  node.innerHTML = "";
}

async function fetchJson(path) {
  const response = await fetch(apiUrl(path), { cache: "no-store" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

/* --- Status (nightly grid + runs + signals) -------------------------------- */

function renderStatus() {
  const data = state.status;
  if (!data) return;
  fillLinks();
  if (el("days-shown")) {
    const dayCount = data.days_count || (data.window && data.window.days) || (Array.isArray(data.days) ? data.days.length : data.days) || 14;
    el("days-shown").textContent = String(dayCount);
  }
  const source = el("data-source");
  if (source) {
    const kind = data.source_kind || (data.dockerhub && data.dockerhub.nightly && data.dockerhub.nightly.source);
    if (kind === "live") {
      source.innerHTML = '<i class="bi bi-cloud-check"></i> live from Docker Hub';
    } else if (kind === "snapshot") {
      source.innerHTML = `<i class="bi bi-database"></i> from snapshot${data.snapshot_captured_at ? ` ${escapeHtml(formatter().timestamp(data.snapshot_captured_at))}` : ""}`;
    } else {
      source.innerHTML = '<i class="bi bi-database-exclamation"></i> Docker Hub unavailable';
    }
  }
  renderWarnings("docker-warnings", data.warnings || []);

  const days = data.days || [];
  el("grid-loading").style.display = "none";
  hideError("grid-error");
  if (!days.length) {
    el("grid-table").style.display = "none";
    const empty = el("grid-empty");
    empty.style.display = "block";
    empty.innerHTML =
      data.available === false
        ? '<i class="bi bi-exclamation-triangle"></i> Docker image data is unavailable (GitHub runs and Docker Hub both failed; see the warnings above).'
        : '<i class="bi bi-inbox"></i> No nightly availability data for this window.';
  } else {
    el("grid-empty").style.display = "none";
    el("grid-head-row").innerHTML = gridHeadHtml(data.columns || []);
    el("grid-rows").innerHTML = renderGridRows(data, formatter());
    el("grid-table").style.display = "block";
  }
  const snap = el("snapshot-note");
  if (snap) {
    snap.textContent = data.snapshot_captured_at
      ? `Snapshot captured ${formatter().timestamp(data.snapshot_captured_at)}.`
      : "No Docker Hub snapshot captured yet.";
  }

  const events = data.events || [];
  el("signals-loading").style.display = "none";
  if (events.length) {
    el("signals-empty").style.display = "none";
    el("signals-list").innerHTML = renderSignals(events, formatter());
    el("signals-list").style.display = "block";
  } else {
    el("signals-list").style.display = "none";
    el("signals-empty").style.display = "block";
  }

  const recent = data.recent_runs || {};
  const hasRuns = Object.values(recent).some((runs) => Array.isArray(runs) && runs.length);
  el("workflows-loading").style.display = "none";
  const workflows = el("workflows-content");
  if (hasRuns || !(data.warnings || []).length) {
    workflows.innerHTML = hasRuns
      ? renderWorkflows(recent, formatter())
      : '<small class="text-muted">No recent scheduled or manual workflow runs found.</small>';
  } else {
    workflows.innerHTML = '<small class="text-muted">Workflow runs unavailable (see warnings above).</small>';
  }
  workflows.style.display = "block";

  if (typeof Shell.setPageLastUpdated === "function") {
    Shell.setPageLastUpdated(data.generated_at);
  } else if (typeof window.setPageLastUpdated === "function") {
    window.setPageLastUpdated(data.generated_at);
  }
}

async function loadStatus() {
  el("grid-loading").style.display = "block";
  el("grid-table").style.display = "none";
  el("grid-empty").style.display = "none";
  hideError("grid-error");
  el("workflows-loading").style.display = "block";
  el("workflows-content").style.display = "none";
  el("signals-loading").style.display = "block";
  el("signals-list").style.display = "none";
  el("signals-empty").style.display = "none";
  try {
    state.status = await fetchJson("/api/docker-images/status.json");
    renderStatus();
  } catch (error) {
    el("grid-loading").style.display = "none";
    el("workflows-loading").style.display = "none";
    el("signals-loading").style.display = "none";
    showError("grid-error", `Could not load Docker image status: ${error.message}`);
    const empty = el("signals-empty");
    empty.style.display = "block";
    empty.innerHTML = '<div class="alert alert-warning mb-0 py-2"><small><i class="bi bi-exclamation-triangle"></i> Signals unavailable.</small></div>';
  }
}

/* --- Release images -------------------------------------------------------- */

function renderReleases() {
  const doc = state.releases;
  if (!doc) return;
  fillLinks();
  el("release-loading").style.display = "none";
  const warnings = doc.warnings || [];
  if (warnings.length) {
    el("release-error").innerHTML = warnings
      .map((warning) => alertHtml("warning", `${warning.code}: ${warning.message}`))
      .join("");
    el("release-error").style.display = "block";
  } else {
    hideError("release-error");
  }
  const releases = doc.releases || [];
  if (!releases.length) {
    el("release-table").style.display = "none";
    el("release-empty").style.display = "block";
    el("release-empty").innerHTML =
      doc.available === false
        ? '<i class="bi bi-exclamation-triangle"></i> Release image data is unavailable (GitHub releases could not be fetched).'
        : '<i class="bi bi-inbox"></i> No SGLang releases found in the fetched history.';
  } else {
    el("release-empty").style.display = "none";
    el("release-head-row").innerHTML = releaseHeadHtml(doc.columns || []);
    el("release-rows").innerHTML = renderReleaseRows(doc, formatter());
    el("release-table").style.display = "block";
  }
  const strip = el("release-signals");
  const events = doc.events || [];
  if (events.length) {
    strip.innerHTML = renderReleaseSignals(events, formatter());
    strip.style.display = "block";
  } else {
    strip.style.display = "none";
    strip.innerHTML = "";
  }
}

async function loadReleases() {
  el("release-loading").style.display = "block";
  el("release-table").style.display = "none";
  el("release-empty").style.display = "none";
  hideError("release-error");
  try {
    state.releases = await fetchJson("/api/docker-images/releases.json");
    renderReleases();
  } catch (error) {
    el("release-loading").style.display = "none";
    showError("release-error", `Could not load release images: ${error.message}`);
  }
}

/* --- CANN versions --------------------------------------------------------- */

function updateCannRows() {
  const cann = state.cann;
  if (!cann) return;
  const toggle = el("cann-show-superseded");
  const show = Boolean(toggle && toggle.checked);
  const superseded = (cann.stable || []).filter((row) => row.verdict === "superseded").length;
  const label = el("cann-show-superseded-label");
  if (label) label.textContent = `Show superseded releases (${superseded})`;
  el("cann-rows").innerHTML = renderCannRows(cann, show, formatter());
}

function renderCann() {
  const cann = state.cann;
  if (!cann) return;
  fillLinks();
  el("cann-loading").style.display = "none";
  el("cann-content").style.display = "block";
  const warnings = cann.warnings || [];
  if (warnings.length) {
    el("cann-error").innerHTML = warnings
      .map((warning) => alertHtml("warning", `${warning.code}: ${warning.message}`))
      .join("");
    el("cann-error").style.display = "block";
  } else {
    hideError("cann-error");
  }
  const updated = el("cann-updated");
  if (updated) updated.textContent = cann.generated_at ? ` · as of ${formatter().timestamp(cann.generated_at)}` : "";
  const available = !(cann.release_list && cann.release_list.available === false);
  const f = formatter();
  if (!available) {
    const reason = (cann.release_list && cann.release_list.reason) || "official CANN pages unavailable";
    el("cann-newest").innerHTML = `<div class="text-warning"><i class="bi bi-hourglass-split"></i> CANN release list unavailable: ${escapeHtml(reason)}</div>`;
    el("cann-tracks").innerHTML = renderCannTracks(cann);
    el("cann-gaps").innerHTML = `<div class="text-warning"><i class="bi bi-hourglass-split"></i> Release list unavailable; not-in-CI cannot be determined.</div>`;
    el("cann-rows").innerHTML = '<tr><td colspan="6" class="text-muted text-center py-3">CANN release list unavailable (pending).</td></tr>';
    el("cann-prerelease-rows").innerHTML = '<tr><td colspan="4" class="text-muted text-center py-3">CANN release list unavailable (pending).</td></tr>';
  } else {
    el("cann-newest").innerHTML = renderCannNewest(cann, f);
    el("cann-tracks").innerHTML = renderCannTracks(cann);
    el("cann-gaps").innerHTML = renderCannGaps(cann);
    updateCannRows();
    el("cann-prerelease-rows").innerHTML = renderCannPrereleases(cann);
  }
  const pending = renderCannPending(cann);
  const pendingNode = el("cann-pending");
  if (pendingNode) {
    pendingNode.innerHTML = pending;
    pendingNode.style.display = pending ? "block" : "none";
  }
  const signals = renderCannSignals(cann);
  const details = el("cann-signals");
  if (signals.html) {
    el("cann-signals-summary").innerHTML = signals.summary;
    el("cann-signals-list").innerHTML = signals.html;
    details.style.display = "block";
  } else {
    details.style.display = "none";
  }
  el("cann-sources-note").textContent = renderCannSourcesNote(cann, f);
  el("cann-ci-provenance").textContent = renderCannCiProvenance(cann);
}

async function loadCann() {
  el("cann-loading").style.display = "block";
  el("cann-content").style.display = "none";
  hideError("cann-error");
  try {
    state.cann = await fetchJson("/api/docker-images/cann.json");
    renderCann();
  } catch (error) {
    el("cann-loading").style.display = "none";
    showError("cann-error", `Could not load CANN versions: ${error.message}`);
  }
}

function loadAll() {
  fillLinks();
  loadStatus();
  loadReleases();
  loadCann();
}

/* --- Copy as image (AMD copyScreenshot shape; vendored html2canvas) --------- */

let html2canvasLoad = null;

function loadHtml2canvas() {
  if (window.html2canvas) return Promise.resolve(window.html2canvas);
  if (!html2canvasLoad) {
    html2canvasLoad = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = apiUrl("/static/vendor/html2canvas/html2canvas.min.js");
      script.async = true;
      script.onload = () => (window.html2canvas ? resolve(window.html2canvas) : reject(new Error("html2canvas unavailable")));
      script.onerror = () => {
        html2canvasLoad = null;
        reject(new Error("html2canvas unavailable"));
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
// `first` to the bottom of `last`. Anything tagged data-no-capture is left out.
function copyScreenshot(button, region, name, ready) {
  if (!button) return;
  const [first, last] = Array.isArray(region) ? region : [region, region];
  if (!first || !last) return;
  const opts = {
    backgroundColor: "#ffffff",
    scale: Math.min(2, window.devicePixelRatio || 1),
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
    while (!target.contains(last)) target = target.parentElement;
    opts.onclone = (doc, clonedTarget) => {
      const clonedFirst = doc.querySelector("[data-shot-first]");
      const clonedLast = doc.querySelector("[data-shot-last]");
      if (!clonedFirst) return;
      const top = clonedFirst.getBoundingClientRect().top;
      opts.y = top - clonedTarget.getBoundingClientRect().top;
      opts.height =
        (clonedLast && clonedLast.getClientRects().length ? clonedLast : clonedFirst).getBoundingClientRect().bottom - top;
    };
  }
  const label = button.querySelector("span") || button;
  const idle = label.textContent;
  button.disabled = true;
  label.textContent = "Rendering…";
  const png = Promise.all([loadHtml2canvas(), ready])
    .then(([h2c]) => {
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
          canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("empty image"))), "image/png")
        )
    );
  const download = () =>
    png.then((blob) => {
      downloadBlob(blob, `${name}.png`);
      return "Downloaded PNG";
    });
  let done;
  try {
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

function todayStamp() {
  return new Date().toISOString().slice(0, 10);
}

/* --- Wiring ---------------------------------------------------------------- */

function init() {
  fillLinks();
  const refresh = el("grid-refresh");
  if (refresh) refresh.addEventListener("click", loadAll);
  const shot = el("docker-shot");
  if (shot) {
    shot.addEventListener("click", () =>
      copyScreenshot(shot, el("docker-capture"), `sglang-npu-docker-images-${todayStamp()}`, Promise.resolve())
    );
  }
  const cannShot = el("cann-shot");
  if (cannShot) {
    cannShot.addEventListener("click", () => {
      const first = el("cann-header");
      const last = el("cann-summary-cards");
      if (!first || !last) return;
      copyScreenshot(cannShot, [first, last], `sglang-npu-cann-versions-${todayStamp()}`, Promise.resolve());
    });
  }
  const superseded = el("cann-show-superseded");
  if (superseded) superseded.addEventListener("change", updateCannRows);

  document.addEventListener("click", (event) => {
    const button = event.target && event.target.closest ? event.target.closest(".detail-toggle") : null;
    if (!button) return;
    event.preventDefault();
    const targetId = button.dataset.release
      ? releaseDetailId(button.dataset.release)
      : `detail-${button.dataset.day}`;
    const row = el(targetId);
    if (!row) return;
    const opening = row.hidden;
    row.hidden = !opening;
    button.setAttribute("aria-expanded", String(opening));
    const icon = button.querySelector("i");
    if (icon) {
      icon.classList.toggle("bi-chevron-down", !opening);
      icon.classList.toggle("bi-chevron-up", opening);
    }
  });

  if (typeof window.onTimeZoneChange === "function") {
    window.onTimeZoneChange(() => {
      if (state.status) renderStatus();
      if (state.releases) renderReleases();
      if (state.cann) renderCann();
    });
  }
  loadAll();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}

export { formatDateStr, fetchJson };
