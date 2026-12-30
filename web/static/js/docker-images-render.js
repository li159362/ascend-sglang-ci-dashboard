/* Pure render helpers for the Docker Images page (AMD Docker Image Status
 * layout with NPU data).
 *
 * No DOM or network access: every function returns a string or plain data so
 * the same code runs under Node tests and in docker-images.js. Shapes come
 * from docs/design/02-data-contracts.md §9:
 *   - status.json   — 14-day nightly grid (two final multi-arch manifests
 *                     A3/950 as primary columns), platform detail, recent
 *                     runs, signals;
 *   - releases.json — recent releases compared with their own tag's workflow
 *                     matrix;
 *   - cann.json     — stable vs pre-release CANN versions and the CI track.
 *
 * Expectations are the workflow matrix, not a business-required image set
 * (required rules stay pending). Docker Hub only exposes current tags and the
 * nightly tag is mutable: inferred availability is marked with a dotted
 * check and a tooltip. Statuses are technical: available / failed / missing /
 * pending / not_run / unknown (+ not_built for a release device the tag's own
 * workflow did not build).
 */

export const STATUS_LABELS = {
  available: "Available",
  failed: "Failed",
  missing: "Missing",
  pending: "Building",
  not_run: "Not run",
  unknown: "Unknown",
  not_built: "Not built",
};

export const VERDICT_BADGES = {
  in_ci: ["bg-success", "in CI"],
  not_in_ci: ["bg-danger", "not in CI"],
  superseded: ["bg-light text-dark border", "superseded"],
  preview: ["bg-info text-dark", "pre-release"],
  unknown: ["bg-secondary", "unknown"],
};

export const CHANNEL_BADGES = {
  stable: ["bg-light text-dark border", "stable"],
  beta: ["bg-info text-dark", "beta"],
  alpha: ["bg-warning text-dark", "alpha"],
  rc: ["bg-info text-dark", "rc"],
};

const DEFAULT_FMT = {
  timestamp: (value) => (value == null || value === "" ? "—" : String(value)),
  shortTime: (value) => (value == null || value === "" ? "" : String(value)),
  date: (value) => (value == null || value === "" ? "—" : String(value).slice(0, 10)),
  isoDate: (value) => (value == null || value === "" ? "—" : String(value).slice(0, 10)),
};

function withFmt(fmt) {
  return { ...DEFAULT_FMT, ...(fmt || {}) };
}

export function escapeHtml(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (ch) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch])
  );
}

export function safeUrl(url) {
  return /^https:\/\//.test(String(url || "")) ? String(url) : "";
}

export function externalLink(url, html, cls = "text-decoration-none") {
  const href = safeUrl(url);
  if (!href) return html;
  return `<a href="${escapeHtml(href)}" target="_blank" rel="noopener" class="${cls}">${html}</a>`;
}

export function formatDateStr(compact) {
  const text = String(compact || "");
  if (text.length !== 8) return escapeHtml(text);
  return `${text.slice(4, 6)}/${text.slice(6, 8)}`;
}

export function dayName(compact) {
  const text = String(compact || "");
  if (text.length !== 8) return "";
  const year = Number(text.slice(0, 4));
  const month = Number(text.slice(4, 6)) - 1;
  const day = Number(text.slice(6, 8));
  return ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][new Date(Date.UTC(year, month, day)).getUTCDay()];
}

export function formatCompactIso(compact) {
  const text = String(compact || "");
  if (text.length !== 8) return escapeHtml(text);
  return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`;
}

export function runIsComplete(run) {
  if (!run) return false;
  if (run.status) return run.status === "completed";
  return run.conclusion !== null && run.conclusion !== undefined;
}

export function runHasNoVerdict(run) {
  return ["cancelled", "skipped", "neutral"].includes(String((run && run.conclusion) || ""));
}

export function statusIcon(status, title) {
  const label = STATUS_LABELS[status] || status || "Unknown";
  const tip = title || label;
  if (status === "available") return `<span class="text-success fw-bold" title="${escapeHtml(tip)}">&#10003;</span>`;
  if (status === "failed") return `<span class="text-danger fw-bold" title="${escapeHtml(tip)}">&#10007;</span>`;
  if (status === "missing") return `<span class="text-danger fw-semibold" title="${escapeHtml(tip)}">?</span>`;
  if (status === "pending") return `<i class="bi bi-hourglass-split text-warning" title="${escapeHtml(tip)}"></i>`;
  if (status === "not_run") return `<i class="bi bi-calendar-event text-secondary" title="${escapeHtml(tip)}"></i>`;
  if (status === "not_built") return `<span class="text-muted" title="${escapeHtml(tip)}">&#8212;</span>`;
  return `<span class="text-muted" title="${escapeHtml(tip)}">&#8212;</span>`;
}

export function workflowRunIcon(run) {
  if (!run) return "";
  if (!runIsComplete(run)) {
    return `<i class="bi bi-hourglass-split text-warning" title="Run ${escapeHtml(run.status || "in progress")}"></i>`;
  }
  if (run.conclusion === "success") return '<i class="bi bi-check-circle-fill text-success" title="Run passed"></i>';
  if (runHasNoVerdict(run)) {
    return `<i class="bi bi-slash-circle text-warning" title="Run ${escapeHtml(run.conclusion || "completed without a verdict")}"></i>`;
  }
  return `<i class="bi bi-x-circle-fill text-danger" title="Run ${escapeHtml(run.conclusion || "failed")}"></i>`;
}

export function runLink(run) {
  if (!run) return '<i class="bi bi-calendar-event text-secondary" title="No run for this date"></i>';
  const icon = workflowRunIcon(run);
  const manual =
    run.event === "workflow_dispatch"
      ? ' <i class="bi bi-person-fill text-warning" title="manual"></i>'
      : "";
  const href = safeUrl(run.html_url);
  const label = `<span class="small">#${escapeHtml(run.run_number)}</span>`;
  if (!href) return `${icon}${manual} ${label}`;
  const title = `#${run.run_number} ${run.created_at || ""} ${run.conclusion || run.status || ""}`.trim();
  return `<a href="${escapeHtml(href)}" target="_blank" rel="noopener" class="text-decoration-none" title="${escapeHtml(title)}">${icon}</a>${manual} <a href="${escapeHtml(href)}" target="_blank" rel="noopener" class="text-decoration-none">${label}</a>`;
}

export function eventIcon(severity) {
  if (severity === "error") return "bi-x-circle-fill text-danger";
  if (severity === "success") return "bi-check-circle-fill text-success";
  if (severity === "info") return "bi-info-circle-fill text-info";
  return "bi-exclamation-triangle-fill text-warning";
}

function cellTitle(cell, day, fmt) {
  const pieces = [];
  if (cell.tag) pieces.push(`tag ${cell.tag}`);
  pieces.push(STATUS_LABELS[cell.status] || cell.status || "Unknown");
  if (cell.reason) pieces.push(cell.reason);
  if (cell.inferred) pieces.push("inferred from workflow jobs; no direct tag/snapshot evidence for this day");
  if (cell.tag_last_updated) pieces.push(`tag last updated ${fmt.timestamp(cell.tag_last_updated)}`);
  if (cell.snapshot_at) pieces.push(`snapshot ${fmt.timestamp(cell.snapshot_at)}`);
  if (cell.provenance) pieces.push(`evidence: ${cell.provenance}`);
  if (day && day.run) pieces.push(`run #${day.run.run_number} ${day.run.conclusion || day.run.status || ""}`.trim());
  return pieces.join(" · ");
}

export function manifestCellHtml(cell, column, day, fmt) {
  const f = withFmt(fmt);
  const c = cell || { status: "unknown", tag: column && column.tag, reason: "no data for this column" };
  const title = cellTitle(c, day, f);
  if (c.status === "available") {
    const inferred = c.inferred ? " cell-inferred" : "";
    const mark = `<span class="text-success fw-bold${inferred}" title="${escapeHtml(title)}">&#10003;</span>`;
    const jobUrl = safeUrl(c.job && c.job.html_url);
    return jobUrl
      ? `<a href="${escapeHtml(jobUrl)}" target="_blank" rel="noopener" class="text-decoration-none">${mark}</a>`
      : mark;
  }
  if (c.status === "failed") {
    const mark = `<span class="text-danger fw-bold" title="${escapeHtml(title)}">&#10007;</span>`;
    const jobUrl = safeUrl((c.job && c.job.html_url) || (day && day.run && day.run.html_url));
    return jobUrl
      ? `<a href="${escapeHtml(jobUrl)}" target="_blank" rel="noopener" class="text-decoration-none">${mark}</a>`
      : mark;
  }
  if (c.status === "missing") {
    const mark = `<span class="text-danger fw-semibold" title="${escapeHtml(title)}">?</span>`;
    const jobUrl = safeUrl((c.job && c.job.html_url) || (day && day.run && day.run.html_url));
    return jobUrl
      ? `<a href="${escapeHtml(jobUrl)}" target="_blank" rel="noopener" class="text-decoration-none">${mark}</a>`
      : mark;
  }
  return statusIcon(c.status, title);
}

export function daySummaryHtml(day) {
  const total = Number(day.checked || 0);
  const available = Number(day.available || 0);
  const failed = Number(day.failed || 0);
  const missing = Number(day.missing || 0);
  const pending = Number(day.pending || 0);
  const notRun = Number(day.not_run || 0);
  const unknown = Number(day.unknown || 0);
  const counts = `available ${available}, failed ${failed}, missing ${missing}, pending ${pending}, not run ${notRun}, unknown ${unknown}`;
  if (day.status === "not_run") {
    return `<span class="text-muted" title="${escapeHtml(`Workflow did not run for this date (${counts})`)}">&#8212;</span>`;
  }
  if (day.status === "all_available") {
    return `<span class="text-success fw-bold" title="${escapeHtml(`Both manifests available (${counts})`)}">${available}/${total}</span>`;
  }
  if (day.status === "failed") {
    return `<span class="text-danger fw-bold" title="${escapeHtml(`Nightly run failed (${counts})`)}">${available}/${total}</span>`;
  }
  if (day.status === "missing") {
    return `<span class="text-danger fw-bold" title="${escapeHtml(`Image(s) missing though the workflow expected them (${counts})`)}">${available}/${total}</span>`;
  }
  if (day.status === "pending") {
    return `<span class="text-warning fw-bold" title="${escapeHtml(`Build queued or in progress (${counts})`)}">${available}/${total} <i class="bi bi-hourglass-split"></i></span>`;
  }
  if (day.status === "unknown") {
    return `<span class="text-muted fw-bold" title="${escapeHtml(`Could not determine image status (${counts})`)}">&#8212;</span>`;
  }
  return `<span class="text-muted fw-bold" title="${escapeHtml(counts)}">${available}/${total}</span>`;
}

function platformChip(platform, cell, fmt) {
  const f = withFmt(fmt);
  const status = (cell && cell.status) || "unknown";
  const title = cellTitle(cell || { status }, null, f);
  const jobUrl = safeUrl(cell && cell.job && cell.job.html_url);
  const tag = cell && cell.tag ? `<code class="small">${escapeHtml(cell.tag)}</code>` : "";
  const updated = cell && cell.tag_last_updated
    ? `<span class="text-muted small">updated ${escapeHtml(f.shortTime(cell.tag_last_updated))}</span>`
    : "";
  const link = jobUrl
    ? ` <a href="${escapeHtml(jobUrl)}" target="_blank" rel="noopener" class="small text-decoration-none" title="${escapeHtml((cell.job && cell.job.name) || "job")}">job</a>`
    : "";
  return `<span class="platform-chip status-${escapeHtml(status)}" title="${escapeHtml(title)}"><span class="fw-semibold">${escapeHtml(platform)}</span> ${statusIcon(status, title)} ${tag} ${updated}${link}</span>`;
}

export function renderDetailRow(day, columns, fmt, colSpan) {
  const f = withFmt(fmt);
  const groups = (columns || []).map((column) => {
    const platforms = (day.platforms || {});
    const chips = [];
    const platformKeys = Object.keys(platforms).filter((key) => key.startsWith(`${column.device}-`));
    platformKeys.sort((a, b) => (a.endsWith("-amd64") ? -1 : 1) - (b.endsWith("-amd64") ? -1 : 1));
    for (const key of platformKeys) {
      const cell = platforms[key];
      chips.push(platformChip(cell.platform || key.slice(column.device.length + 1), cell, f));
    }
    const mergeJob = (day.merge_jobs || {})[column.device];
    let merge = "";
    if (mergeJob) {
      const state = mergeJob.conclusion || mergeJob.status || "unknown";
      const icon = state === "success"
        ? '<i class="bi bi-check-circle-fill text-success" title="merge succeeded"></i>'
        : state === "skipped"
          ? '<i class="bi bi-slash-circle text-warning" title="merge skipped"></i>'
          : state === "failure"
            ? '<i class="bi bi-x-circle-fill text-danger" title="merge failed"></i>'
            : '<i class="bi bi-hourglass-split text-warning" title="merge pending"></i>';
      const href = safeUrl(mergeJob.html_url);
      const name = escapeHtml(mergeJob.name || "merge multi-arch manifest");
      merge = `<span class="small text-muted">merge:</span> ${icon} ${href ? `<a href="${escapeHtml(href)}" target="_blank" rel="noopener" class="small text-decoration-none">${name}</a>` : name} <span class="small text-muted">(${escapeHtml(state)})</span>`;
    }
    return `<div class="detail-group"><div class="small fw-semibold mb-1">${escapeHtml(column.label || column.device)} <span class="text-muted fw-normal">(${escapeHtml(column.tag || "")})</span></div>
      <div class="d-flex flex-wrap gap-1">${chips.join("") || '<span class="text-muted small">no platform detail</span>'}</div>
      <div class="mt-1">${merge}</div></div>`;
  });
  const snapshot = day.snapshot_at
    ? `<div class="small text-muted mt-2">Snapshot captured ${escapeHtml(f.timestamp(day.snapshot_at))}</div>`
    : "";
  return `<tr class="detail-row" id="detail-${escapeHtml(day.date)}" data-detail-for="${escapeHtml(day.date)}" hidden><td colspan="${colSpan}"><div class="detail-grid">${groups.join("")}</div>${snapshot}</td></tr>`;
}

export function gridHeadHtml(columns) {
  const heads = (columns || []).map((column) => {
    const label = escapeHtml(column.label || column.device || column.key);
    const sub = escapeHtml(column.cann ? `cann${column.cann}` : column.tag || "");
    return `<th class="text-center" style="width: 96px;" title="${escapeHtml(column.tag || "")}">${label} <br><span class="text-muted fw-normal small">${sub}</span></th>`;
  });
  return `<th style="width: 92px;">Date</th>${heads.join("")}<th class="text-center" style="width: 62px;">Status</th><th class="text-center" style="width: 100px;">Run</th><th class="text-center" style="width: 44px;" title="Platform builds and merge jobs">Details</th>`;
}

export function renderGridRows(status, fmt) {
  const f = withFmt(fmt);
  const columns = status.columns || [];
  const colSpan = columns.length + 4;
  return (status.days || []).map((day) => {
    const images = day.images || {};
    const cells = columns.map((column) => {
      const cell = images[column.key];
      return `<td class="text-center" data-status="${escapeHtml((cell && cell.status) || "")}">${manifestCellHtml(cell, column, day, f)}</td>`;
    }).join("");
    const runs = day.runs && day.runs.length ? day.runs : day.run ? [day.run] : [];
    const runCell = runs.length
      ? `<span class="run-links">${runs.slice(0, 3).map((run) => runLink(run)).join(" ")}</span>${runs.length > 3 ? `<span class="small text-muted"> +${runs.length - 3}</span>` : ""}`
      : '<i class="bi bi-calendar-event text-secondary" title="No run for this date"></i>';
    const toggle = `<button type="button" class="btn btn-link btn-sm p-0 detail-toggle" data-day="${escapeHtml(day.date)}" aria-expanded="false" aria-controls="detail-${escapeHtml(day.date)}" aria-label="Show platform builds for ${escapeHtml(day.local_date || day.date)}" title="Show platform builds and merge jobs"><i class="bi bi-chevron-down"></i></button>`;
    const row = `<tr class="day-row status-${escapeHtml(day.status)}" data-date="${escapeHtml(day.date)}">
      <td><small><strong>${formatDateStr(day.date)}</strong> <span class="text-muted">${dayName(day.date)}</span></small></td>
      ${cells}
      <td class="text-center"><small>${daySummaryHtml(day)}</small></td>
      <td class="text-center"><small>${runCell}</small></td>
      <td class="text-center">${toggle}</td>
    </tr>`;
    return row + renderDetailRow(day, columns, f, colSpan);
  }).join("");
}

export function renderSignals(events, fmt) {
  const f = withFmt(fmt);
  return (events || []).map((event) => {
    const border = event.severity === "error" ? "border-danger" : event.severity === "success" ? "border-success" : event.severity === "info" ? "border-info" : "border-warning";
    const date = event.local_date ? formatCompactIso(event.date) : formatDateStr(event.date);
    const url = safeUrl(event.url);
    const link = url ? ` <a href="${escapeHtml(url)}" target="_blank" rel="noopener" class="text-decoration-none" title="Open run"><i class="bi bi-box-arrow-up-right"></i></a>` : "";
    return `<div class="border-start border-3 ${border} ps-2 py-1 mb-2">
      <div class="d-flex justify-content-between">
        <small class="fw-bold"><i class="bi ${eventIcon(event.severity)}"></i> ${escapeHtml(date)}</small>
        <small class="text-muted">${escapeHtml(dayName(event.date))}</small>
      </div>
      <small>${escapeHtml(event.message)}${link}</small>
    </div>`;
  }).join("");
}

export function renderWorkflows(recentRuns, fmt) {
  const f = withFmt(fmt);
  const groups = [
    ["nightly", "Nightly builds (schedule / manual)"],
    ["release", "Release builds (tag push / manual)"],
  ];
  let html = "";
  for (const [key, label] of groups) {
    const runs = (recentRuns && recentRuns[key]) || [];
    html += `<h6 class="mb-1 mt-2"><small class="text-uppercase text-muted">${escapeHtml(label)}</small></h6>`;
    if (!runs.length) {
      html += '<div class="small text-muted py-1">No runs found.</div>';
      continue;
    }
    html += runs.map((run) => {
      const icon = workflowRunIcon(run);
      const manual = run.event === "workflow_dispatch" ? ' <span class="badge bg-warning text-dark" style="font-size:0.65em;">manual</span>' : "";
      const href = safeUrl(run.html_url);
      const runLabel = href
        ? `<a href="${escapeHtml(href)}" target="_blank" rel="noopener" class="text-decoration-none">#${escapeHtml(run.run_number)}</a>`
        : `#${escapeHtml(run.run_number)}`;
      const date = run.created_at ? f.isoDate(run.created_at) : "";
      return `<div class="d-flex justify-content-between align-items-center py-1 border-bottom">
        <small>${icon} ${runLabel} ${manual}${run.head_branch && run.event === "push" ? ` <span class="text-muted">${escapeHtml(run.head_branch)}</span>` : ""}</small>
        <small class="text-muted" title="${escapeHtml(run.created_at || "")}">${escapeHtml(date)}</small>
      </div>`;
    }).join("");
  }
  html += '<div class="small text-muted mt-2">PR validation runs are excluded; schedule/manual nightly runs and tag-push/manual release runs are shown.</div>';
  return html;
}

/* --- Release images ------------------------------------------------------- */

export function releaseHeadHtml(columns) {
  const heads = (columns || []).map((column) =>
    `<th class="text-center" style="width: 86px;" title="${escapeHtml(column.label || column.device)} multi-arch manifest">${escapeHtml(column.label || column.device)} <br><span class="text-muted fw-normal small">manifest</span></th>`
  );
  return `<th style="width: 150px;">Release</th>${heads.join("")}<th class="text-center" style="width: 72px;">Images</th><th style="width: 150px;">Build</th><th class="text-center" style="width: 44px;">Details</th>`;
}

function releaseCellTitle(cell, release, fmt) {
  const f = withFmt(fmt);
  const pieces = [];
  if (cell.expected_tag) pieces.push(`expected tag ${cell.expected_tag}`);
  if (cell.tag) pieces.push(`tag ${cell.tag}`);
  pieces.push(STATUS_LABELS[cell.status] || cell.status || "Unknown");
  if (cell.reason) pieces.push(cell.reason);
  if (cell.tag_last_updated) pieces.push(`pushed ${f.timestamp(cell.tag_last_updated)}`);
  if (cell.workflow_image_repo) pieces.push(`workflow image repo ${cell.workflow_image_repo}`);
  if (release && release.workflow && release.workflow.image_repo) pieces.push(`workflow at ${release.tag}: ${release.workflow.image_repo}`);
  return pieces.join(" · ");
}

export function releaseCellHtml(cell, release, fmt) {
  const f = withFmt(fmt);
  const c = cell || { status: "unknown", reason: "no data for this device" };
  const title = releaseCellTitle(c, release, f);
  if (c.status === "available") {
    return `<span class="text-success fw-bold" title="${escapeHtml(title)}">&#10003;</span>`;
  }
  if (c.status === "failed") {
    const mark = `<span class="text-danger fw-bold" title="${escapeHtml(title)}">&#10007;</span>`;
    const url = safeUrl((release && release.run && release.run.html_url) || c.tag);
    return url && release && release.run && release.run.html_url
      ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener" class="text-decoration-none">${mark}</a>`
      : mark;
  }
  if (c.status === "missing") return `<span class="text-danger fw-semibold" title="${escapeHtml(title)}">?</span>`;
  if (c.status === "pending") return `<i class="bi bi-hourglass-split text-warning" title="${escapeHtml(title)}"></i>`;
  if (c.status === "not_run") return `<i class="bi bi-calendar-event text-secondary" title="${escapeHtml(title)}"></i>`;
  if (c.status === "not_built") return `<span class="text-muted" title="${escapeHtml(title)}">&#8212;</span>`;
  return `<span class="text-muted" title="${escapeHtml(title)}">&#8212;</span>`;
}

export function releaseCountHtml(row) {
  if (row.expected == null || row.published == null) {
    return `<span class="text-muted" title="${escapeHtml(row.comparable === false ? "Not compared with this image repo" : "Expected image count unknown")}">&#8212;</span>`;
  }
  let cls = "text-muted";
  if (row.expected === 0) cls = "text-muted";
  else if (row.published === row.expected) cls = "text-success";
  else if (row.status === "failed" || row.status === "missing") cls = "text-danger";
  else if (row.status === "pending") cls = "text-warning";
  const title = `published ${row.published} of ${row.expected} expected manifests; missing/failed ${row.missing ?? "—"}, pending ${row.pending ?? "—"}, unknown ${row.unknown ?? "—"}, not run ${row.not_run ?? "—"}`;
  return `<span class="${cls} fw-bold" title="${escapeHtml(title)}">${row.published}/${row.expected}</span>`;
}

export function releaseBuildHtml(row) {
  const runs = row.runs || (row.run ? [row.run] : []);
  if (!runs.length) return '<span class="text-muted small">no run found</span>';
  return runs.slice(0, 3).map((run) => {
    const icon = workflowRunIcon(run);
    const href = safeUrl(run.html_url);
    const label = href
      ? `<a href="${escapeHtml(href)}" target="_blank" rel="noopener" class="text-decoration-none" title="#${escapeHtml(run.run_number)}">#${escapeHtml(run.run_number)}</a>`
      : `#${escapeHtml(run.run_number)}`;
    const manual = run.event === "workflow_dispatch" ? ' <i class="bi bi-person-fill text-warning" title="manual"></i>' : "";
    return `<span class="me-2">${icon} ${label}${manual}</span>`;
  }).join("");
}

export function releaseDetailId(tag) {
  return `release-detail-${String(tag || "").replace(/[^A-Za-z0-9_-]/g, "-")}`;
}

function releaseDetailRow(row, columns, fmt, colSpan) {
  const f = withFmt(fmt);
  const workflow = row.workflow || {};
  const wfBits = [];
  wfBits.push(`workflow at ${escapeHtml(workflow.ref || row.tag)}: ${escapeHtml(workflow.image_repo || "unknown image repo")}`);
  if (workflow.cann_version) wfBits.push(`CANN ${escapeHtml(workflow.cann_version)}`);
  if (workflow.devices && workflow.devices.length) wfBits.push(`devices ${escapeHtml(workflow.devices.join(", "))}`);
  if (workflow.source) wfBits.push(`source ${escapeHtml(workflow.source)}`);
  if (workflow.error) wfBits.push(`error ${escapeHtml(workflow.error)}`);
  const platformGroups = (columns || []).map((column) => {
    const cell = (row.images || {})[column.key] || {};
    const details = cell.platforms || {};
    const chips = Object.keys(details).map((platform) => {
      const item = details[platform];
      const title = `${item.tag || "platform tag"} · ${STATUS_LABELS[item.status] || item.status}${item.reason ? ` · ${item.reason}` : ""}`;
      return `<span class="platform-chip status-${escapeHtml(item.status || "unknown")}" title="${escapeHtml(title)}"><span class="fw-semibold">${escapeHtml(platform)}</span> ${statusIcon(item.status || "unknown", title)} ${item.tag ? `<code class="small">${escapeHtml(item.tag)}</code>` : ""}</span>`;
    });
    return `<div class="detail-group"><div class="small fw-semibold mb-1">${escapeHtml(column.label || column.device)} <span class="text-muted fw-normal">${cell.expected_tag ? `expected <code>${escapeHtml(cell.expected_tag)}</code>` : ""}</span></div><div class="d-flex flex-wrap gap-1">${chips.join("") || '<span class="text-muted small">no platform detail</span>'}</div></div>`;
  });
  const notes = (row.notes || []).map((note) => `<li>${escapeHtml(note)}</li>`).join("");
  return `<tr class="detail-row" id="${escapeHtml(releaseDetailId(row.tag))}" data-detail-for="${escapeHtml(row.tag)}" hidden><td colspan="${colSpan}">
    <div class="detail-grid">${platformGroups.join("")}</div>
    <div class="small text-muted mt-2">${wfBits.join(" · ")}</div>
    ${notes ? `<ul class="small text-muted mb-0 mt-1">${notes}</ul>` : ""}
  </td></tr>`;
}

export function renderReleaseRows(doc, fmt) {
  const f = withFmt(fmt);
  const columns = doc.columns || [];
  const colSpan = columns.length + 4;
  const rows = doc.releases || [];
  if (!rows.length) {
    return `<tr><td colspan="${colSpan}" class="text-muted text-center py-3">No releases found.</td></tr>`;
  }
  return rows.map((row) => {
    const cells = columns.map((column) =>
      `<td class="text-center" data-status="${escapeHtml(((row.images || {})[column.key] || {}).status || "")}">${releaseCellHtml((row.images || {})[column.key], row, f)}</td>`
    ).join("");
    const href = safeUrl(row.release_url);
    const title = href
      ? `<a href="${escapeHtml(href)}" target="_blank" rel="noopener" class="text-decoration-none fw-bold">${escapeHtml(row.tag)}</a>`
      : `<span class="fw-bold">${escapeHtml(row.tag)}</span>`;
    const pre = row.prerelease ? ' <span class="badge bg-info text-dark" style="font-size:0.65em;">pre-release</span>' : "";
    const date = row.released_at ? f.isoDate(row.released_at) : "";
    const toggle = `<button type="button" class="btn btn-link btn-sm p-0 detail-toggle" data-release="${escapeHtml(row.tag)}" aria-expanded="false" aria-controls="${escapeHtml(releaseDetailId(row.tag))}" aria-label="Show details for ${escapeHtml(row.tag)}" title="Show platform tags, workflow at tag and notes"><i class="bi bi-chevron-down"></i></button>`;
    return `<tr class="release-row status-${escapeHtml(row.status)}" data-release="${escapeHtml(row.tag)}">
      <td>${title}${pre}<div class="text-muted" style="font-size: 0.75rem;">${escapeHtml(date)}</div></td>
      ${cells}
      <td class="text-center"><small>${releaseCountHtml(row)}</small></td>
      <td><small>${releaseBuildHtml(row)}</small></td>
      <td class="text-center">${toggle}</td>
    </tr>${releaseDetailRow(row, columns, f, colSpan)}`;
  }).join("");
}

export function renderReleaseSignals(events, fmt) {
  const f = withFmt(fmt);
  return (events || []).map((event) => {
    const url = safeUrl(event.url);
    const link = url ? ` <a href="${escapeHtml(url)}" target="_blank" rel="noopener" class="text-decoration-none"><i class="bi bi-box-arrow-up-right"></i></a>` : "";
    return `<div><i class="bi ${eventIcon(event.severity)}"></i> ${escapeHtml(event.message)}${link}</div>`;
  }).join("");
}

/* --- CANN versions -------------------------------------------------------- */

export function verdictBadge(row) {
  const [cls, label] = VERDICT_BADGES[row && row.verdict] || ["bg-secondary", (row && row.verdict) || "unknown"];
  return `<span class="badge ${cls}" title="${escapeHtml(label)}">${escapeHtml(label)}</span>`;
}

export function channelBadge(channel) {
  const [cls, label] = CHANNEL_BADGES[channel] || ["bg-light text-dark border", channel || "stable"];
  return `<span class="badge ${cls}" title="CANN ${escapeHtml(label)} channel">${escapeHtml(label)}</span>`;
}

function daysLabel(days) {
  if (days == null) return "";
  return `${days} day${days === 1 ? "" : "s"} ago`;
}

function rowByVersion(cann, version) {
  return (cann.stable || []).find((row) => row.version === version) || null;
}

export function renderCannNewest(cann, fmt) {
  const f = withFmt(fmt);
  const version = cann.latest_stable;
  const row = version ? rowByVersion(cann, version) : null;
  if (!row) {
    return '<span class="text-muted">No stable CANN release list available.</span>';
  }
  const parts = [];
  parts.push(`<div class="d-flex align-items-baseline gap-2 flex-wrap"><span class="fs-3 fw-bold">CANN ${escapeHtml(row.version)}</span> ${verdictBadge(row)}</div>`);
  if (row.released_at) {
    const age = row.days_since_release != null ? `, ${daysLabel(row.days_since_release)}` : "";
    parts.push(`<div class="text-muted">Released ${escapeHtml(row.released_at)}${escapeHtml(age)}</div>`);
  }
  if (row.release_url) {
    parts.push(`<div class="mt-1">${externalLink(row.release_url, '<i class="bi bi-tag"></i> product announcement', "text-decoration-none small")}</div>`);
  }
  if (row.verdict === "in_ci") {
    parts.push(`<div class="mt-2 text-success"><i class="bi bi-check-circle-fill"></i> CI tests it on ${escapeHtml((row.ci_tracks || []).map((t) => `<code>${escapeHtml(t)}</code>`).join(", "))}</div>`);
  } else if (row.next_step) {
    parts.push(`<div class="mt-2"><i class="bi bi-arrow-right-circle"></i> ${escapeHtml(row.next_step)}</div>`);
  }
  const previews = cann.prereleases || [];
  if (previews.length) {
    parts.push(`<div class="small text-muted mt-2">Pre-releases listed separately and excluded from newest / CI lag: ${escapeHtml(previews.map((r) => r.version).join(", "))}.</div>`);
  }
  return parts.join("");
}

export function renderCannTracks(cann) {
  const tracks = (cann.ci && cann.ci.tracks) || [];
  if (!tracks.length) return '<span class="text-muted">No CI CANN track found.</span>';
  const releaseImages = [];
  for (const row of cann.stable || []) {
    if (row.release_images && row.release_images.length) {
      for (const image of row.release_images) {
        if (!releaseImages.includes(image.tag)) releaseImages.push(image.tag);
      }
    }
  }
  const body = tracks.map((track) => {
    const isRelease = track.track === "release";
    let images;
    if (isRelease) {
      images = releaseImages.length
        ? releaseImages.map((tag) => `<code class="small">${escapeHtml(tag)}</code>`).join("<br>")
        : `<span class="text-muted small">${escapeHtml(track.image_repo || "lmsysorg/sglang-npu")}: no release image for this CANN yet</span>`;
    } else {
      const repo = track.image_repo || "lmsysorg/sglang-npu-nightly";
      const tags = track.manifest_tags && track.manifest_tags.length
        ? track.manifest_tags
        : [`main-cann${track.cann_version}-a3`, `main-cann${track.cann_version}-950`];
      images = `<div class="small text-muted">${escapeHtml(repo)}</div>` + tags.map((tag) => `<code class="small">${escapeHtml(tag)}</code>`).join("<br>");
    }
    return `<tr>
      <td><code>${escapeHtml(track.track)}</code></td>
      <td><b>${escapeHtml(track.cann_version || "unknown")}</b></td>
      <td><code class="small">${escapeHtml(track.kernel_tag || "—")}</code></td>
      <td>${images}</td>
    </tr>`;
  }).join("");
  const provenance = cann.ci ? (cann.ci.source === "workflow_snapshot" ? "workflow snapshot" : "config fallback") : "unknown";
  return `<table class="table table-sm mb-1"><thead><tr class="small text-muted"><th>Track</th><th>CANN</th><th>Kernel tag</th><th>Images</th></tr></thead><tbody>${body}</tbody></table>
    <div class="small text-muted">Read from the current workflow files (${escapeHtml(provenance)}); release images are the manifest tags present for the release workflow's CANN version.</div>`;
}

export function renderCannGaps(cann) {
  const rows = (cann.stable || []).filter((row) => row.verdict === "not_in_ci");
  if (!rows.length) {
    const tested = (cann.summary || {}).ci_version;
    return `<div class="text-success"><i class="bi bi-check-circle-fill"></i> Every stable CANN release newer than CI is in CI${tested ? ` (CI tests CANN ${escapeHtml(tested)})` : ""}.</div>`;
  }
  const html = rows.map((row) => {
    const age = row.days_since_release != null ? `<span class="text-muted">released ${daysLabel(row.days_since_release)}</span>` : "";
    return `<div class="mb-2"><div class="d-flex align-items-baseline gap-2 flex-wrap">
      <span class="fw-bold fs-5">CANN ${escapeHtml(row.version)}</span> ${verdictBadge(row)} ${age}</div>
      <div><i class="bi bi-arrow-right-circle"></i> ${escapeHtml(row.next_step || "")}</div>
      ${row.release_url ? `<div class="small">${externalLink(row.release_url, '<i class="bi bi-tag"></i> product announcement', "text-decoration-none")}</div>` : ""}
    </div>`;
  }).join("");
  return `${html}<div class="small text-muted">Stable releases only; beta/alpha/RC are excluded from this list.</div>`;
}

export function renderCannRows(cann, showSuperseded, fmt) {
  const f = withFmt(fmt);
  const all = cann.stable || [];
  const shown = all.filter((row) => showSuperseded || row.verdict !== "superseded");
  if (!shown.length) {
    return '<tr><td colspan="6" class="text-muted text-center py-3">No stable CANN releases in the window.</td></tr>';
  }
  const releaseCann = cann.ci && cann.ci.release_cann;
  return shown.map((row) => {
    const cls = row.verdict === "superseded" ? ' class="text-muted"' : "";
    const version = row.release_url
      ? externalLink(row.release_url, escapeHtml(row.version), "text-decoration-none fw-bold")
      : `<span class="fw-bold">${escapeHtml(row.version)}</span>`;
    const released = row.released_at
      ? `${escapeHtml(row.released_at)}<div class="text-muted small">${escapeHtml(daysLabel(row.days_since_release))}</div>`
      : '<span class="text-muted">—</span>';
    const nightlyCell = row.nightly_image
      ? `<span class="text-success fw-bold">&#10003;</span> <span class="small">main-cann${escapeHtml(row.version)}-a3 / -950</span>`
      : '<span class="text-muted" title="Not in the nightly workflow matrix">&#8212;</span>';
    let releaseCell;
    if (row.release_images && row.release_images.length) {
      const tags = row.release_images.map((item) => item.tag);
      releaseCell = `<span class="text-success fw-bold">&#10003;</span> <span class="small">${tags.map((tag) => escapeHtml(tag)).join(" / ")}</span>`;
    } else {
      releaseCell = `<span class="text-muted" title="${escapeHtml(`Not in the release workflow matrix${releaseCann ? ` (release workflow CANN ${releaseCann})` : ""}`)}">&#8212;</span>`;
    }
    return `<tr${cls}>
      <td>${version}</td>
      <td>${released}</td>
      <td>${channelBadge(row.channel)}</td>
      <td>${nightlyCell}</td>
      <td>${releaseCell}</td>
      <td>${verdictBadge(row)}<div class="small text-muted">${escapeHtml(row.next_step || "")}</div></td>
    </tr>`;
  }).join("");
}

export function renderCannPrereleases(cann) {
  const rows = cann.prereleases || [];
  if (!rows.length) {
    return '<tr><td colspan="4" class="text-muted text-center py-3">No pre-release CANN versions listed.</td></tr>';
  }
  return rows.map((row) => {
    const version = row.release_url
      ? externalLink(row.release_url, escapeHtml(row.version), "text-decoration-none fw-bold")
      : `<span class="fw-bold">${escapeHtml(row.version)}</span>`;
    const released = row.released_at
      ? `${escapeHtml(row.released_at)}<div class="text-muted small">${escapeHtml(daysLabel(row.days_since_release))}</div>`
      : '<span class="text-muted">—</span>';
    return `<tr>
      <td>${version}</td>
      <td>${released}</td>
      <td>${channelBadge(row.channel)}</td>
      <td><span class="badge bg-info text-dark">pre-release</span> <span class="small text-muted">excluded from newest / CI lag / not-in-CI</span></td>
    </tr>`;
  }).join("");
}

export function renderCannSignals(cann) {
  const signals = cann.signals || [];
  if (!signals.length) return { summary: "", html: "" };
  const cls = { warning: "alert-warning", error: "alert-danger", info: "alert-info", success: "alert-success" };
  const html = signals.map((signal) => {
    const icon = signal.severity === "info" || signal.severity === "success" ? "bi-info-circle" : "bi-exclamation-triangle-fill";
    const more = safeUrl(signal.url) ? ` ${externalLink(signal.url, '<i class="bi bi-box-arrow-up-right"></i>')}` : "";
    return `<div class="alert ${cls[signal.severity] || "alert-secondary"} py-1 px-2 mb-1"><i class="bi ${icon}"></i> ${escapeHtml(signal.message)}${more}</div>`;
  }).join("");
  const warnings = signals.filter((signal) => signal.severity !== "info" && signal.severity !== "success").length;
  const summary = warnings
    ? `<i class="bi bi-exclamation-triangle-fill text-warning"></i> ${signals.length} to check`
    : `<i class="bi bi-info-circle text-info"></i> ${signals.length} note${signals.length === 1 ? "" : "s"}`;
  return { summary, html };
}

export function renderCannSourcesNote(cann, fmt) {
  const f = withFmt(fmt);
  const cache = cann.cache || {};
  const sources = cann.sources || [];
  const bits = [];
  const cacheText = cache.mode === "live"
    ? "live fetch"
    : cache.mode === "fresh_cache"
      ? `local cache within TTL (captured ${f.timestamp(cache.captured_at)})`
      : cache.mode === "cache"
        ? `stale local cache (captured ${f.timestamp(cache.captured_at)})`
        : "no cached snapshot";
  bits.push(`CANN release list: ${escapeHtml(cacheText)}.`);
  if (cache.age_hours != null && cache.mode !== "live") bits.push(`cache age ${escapeHtml(cache.age_hours)} h.`);
  if (sources.length) {
    bits.push(
      "Sources: " +
        sources
          .map((source) => `${escapeHtml(source.name)} ${escapeHtml(source.status)}${source.note ? ` (${escapeHtml(source.note)})` : ""}`)
          .join("; ") +
        "."
    );
  }
  if (cann.release_list && cann.release_list.available === false) {
    bits.push(`Release list unavailable: ${escapeHtml(cann.release_list.reason || "unknown reason")}.`);
  }
  if (cann.ci) {
    bits.push(
      `CI track read from ${escapeHtml(cann.ci.source === "workflow_snapshot" ? "current workflow snapshot" : "config fallback")}; kernel tag source: ${escapeHtml(cann.ci.kernel_tag_source || "config")}.`
    );
  }
  return bits.join(" ");
}

export function renderCannPending(cann) {
  const pending = cann.pending || [];
  if (!pending.length) return "";
  return pending.map((item) => `<i class="bi bi-hourglass-split"></i> ${escapeHtml(item.note || item.id)}`).join(" ");
}

export function renderCannCiProvenance(cann) {
  if (!cann.ci) return "";
  const source = cann.ci.source === "workflow_snapshot" ? "current workflow snapshot" : "config fallback";
  return `CI source: ${escapeHtml(source)}; kernel tag ${escapeHtml(cann.ci.kernel_tag || "—")} (${escapeHtml(cann.ci.kernel_tag_source || "config")}).`;
}

export const __test__ = {
  DEFAULT_FMT,
  withFmt,
  cellTitle,
  releaseCellTitle,
};
