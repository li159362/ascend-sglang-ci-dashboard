/* Pure helpers for the NPU PRs page (AMD PR Tracker mirror).
 *
 * No DOM or network access: every function returns a string or plain data so
 * the same code runs under Node tests and in npu-prs.js. Shapes come from
 * docs/design/02-data-contracts.md §5 + §8.2; the layout, controls and labels
 * mirror AMD's PR Tracker (https://rocm.github.io/sglang-ci/amd-pr-tracker/).
 *
 * Option A (2026-12-25): the page mirrors AMD's structure 1:1 with NPU data.
 *   - Two independent windows like AMD: the chart + PRs-by-Author range is
 *     7d/30d/90d/1y/2y/YTD (default 30d); the By Section tiles + merged list
 *     range is 7d/14d (default 14d). Windows are inclusive local days in
 *     Asia/Shanghai (AMD uses a now-N cutoff; the confirmed NPU window rule is
 *     kept). A 2y request is clamped to the available 1y coverage.
 *   - By Section mirrors AMD's 14 slots: All NPU PRs (real counts) + AMD's 12
 *     section names as Pending placeholders (no counts, never 0; P-05/NQ-13)
 *     + Unassigned (real counts; every PR is unassigned while rules are
 *     pending). The data keeps `uncategorized`; the page uses AMD's
 *     "Unassigned" slot name and `#section=none`.
 *   - Merged PRs: label:npu only, merged_at != null (closed-unmerged excluded),
 *     Shanghai merged date, one PR per (repo, number).
 *   - Open PRs: current snapshot, open + draft + bot, label:npu, not windowed.
 *   - Upstream background line: all upstream merged PRs re-bucketed to
 *     Asia/Shanghai days; NPU red stacked on grey "Other upstream".
 *   - By Author mirrors AMD's columns: Total, Author, Co-auth, Review, Merged.
 *     Total is the unique authored-or-co-authored PR count; Author is authored
 *     PRs, Co-auth is PRs listing the person as a commit author / GitHub
 *     Co-authored-by trailer, Review is PRs they reviewed (not their own, bots
 *     excluded) and Merged is PRs they pressed merge on. A role the collector
 *     could not fetch for any PR is an honest "—" (never 0); when only some PRs
 *     lack roles the counts are shown with an explicit unavailable-PR count.
 *     Open PRs do not count in the author table.
 *   - Row labels: AMD highlights labels containing AMD/ROCm; the NPU analogue
 *     highlights labels containing "npu" or "ascend" (incl. run-ci-npu-extra).
 *   - All upstream strings are escaped; only http(s) URLs become links.
 */

export const DISPLAY_TIMEZONE = "Asia/Shanghai";
export const DAY_MS = 86400000;
export const DEFAULT_TREND_WINDOW = "30d";
export const DEFAULT_MERGED_WINDOW = "14d";
export const PAGE_SIZE = 50;
export const TREND_WINDOW_KEYS = ["7d", "30d", "90d", "1y", "2y", "ytd"];
export const MERGED_WINDOW_KEYS = ["7d", "14d"];
export const WINDOW_LABELS = {
  "7d": "7d",
  "14d": "14d",
  "30d": "30d",
  "90d": "90d",
  "1y": "1y",
  "2y": "2y",
  ytd: "YTD",
};
export const WINDOW_SPANS = { "7d": 7, "14d": 14, "30d": 30, "90d": 90, "1y": 365, "2y": 730 };
export const NPU_COLOR = "#dc3545";
export const OTHER_UPSTREAM_COLOR = "#ced4da";
export const AUTHOR_COLUMNS = ["total", "authored", "coauthored", "reviewed", "merger"];
export const AUTHOR_SUPPORTED_RANKS = ["total", "authored", "coauthored", "reviewed", "merger"];
export const AUTHOR_ROLE_HEADINGS = {
  authored: "Authored, merged",
  coauthored: "Co-authored",
  reviewed: "Reviewed",
  merger: "Merged by them",
};
export const AUTHOR_ROLE_LABELS = {
  coauthored: "Co-auth",
  reviewed: "Review",
  merger: "Merged",
};
export const AUTHOR_SUMMARY = {
  total: (people, total, mergedTotal) =>
    `<strong>${people}</strong> people &middot; <strong>${total}</strong> author and co-author credits on <strong>${mergedTotal}</strong> merged PRs`,
  authored: (people, total) =>
    `<strong>${people}</strong> people authored <strong>${total}</strong> merged PRs`,
  coauthored: (people, total, mergedTotal) =>
    `<strong>${people}</strong> people &middot; <strong>${total}</strong> co-author credits on <strong>${mergedTotal}</strong> merged PRs`,
  reviewed: (people, total, mergedTotal) =>
    `<strong>${people}</strong> people &middot; <strong>${total}</strong> reviews of <strong>${mergedTotal}</strong> merged PRs`,
  merger: (people, total) =>
    `<strong>${people}</strong> people merged <strong>${total}</strong> PRs`,
};

/* AMD's 12 section slots, kept only as pending layout placeholders. NPU
 * section rules are pending business confirmation (P-05 / NQ-13); no NPU PR is
 * classified into these slots and their counts are never rendered. */
export const PENDING_SECTION_SLOTS = [
  { id: "npi", name: "NPI" },
  { id: "di", name: "DI | Rack Scaling" },
  { id: "perf", name: "Performance" },
  { id: "ci", name: "CI/CD" },
  { id: "kernels", name: "Kernels" },
  { id: "comm", name: "Comm | Parallelism" },
  { id: "models", name: "Models | Day-0" },
  { id: "quant", name: "Quantization" },
  { id: "spec", name: "Speculative Decoding" },
  { id: "kv-cache", name: "KV Cache | HiCache" },
  { id: "miles", name: "Miles | RL" },
  { id: "diffusion", name: "Diffusion" },
];

const DASH = "\u2014";

/* --- escaping / formatting ------------------------------------------------ */

export function escapeHtml(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (character) => {
    switch (character) {
      case "&":
        return "&amp;";
      case "<":
        return "&lt;";
      case ">":
        return "&gt;";
      case '"':
        return "&quot;";
      default:
        return "&#39;";
    }
  });
}

export function safeUrl(value) {
  const text = typeof value === "string" ? value.trim() : "";
  return /^https?:\/\//i.test(text) ? text : "";
}

export function githubPullUrl(repo, number) {
  return `https://github.com/${repo}/pull/${number}`;
}

/* AMD's person link searches merged PRs by the role's qualifier (author for
 * authored/co-authored/merged, reviewed-by for reviews); NPU adds label:npu so
 * the search matches the PRs counted in the table. */
export function authorSearchUrl(repo, login, rank = "total") {
  const role = AUTHOR_SUPPORTED_RANKS.includes(rank) ? rank : "total";
  const qualifier = role === "reviewed" ? `reviewed-by:${login}` : `author:${login}`;
  const query = encodeURIComponent(`is:pr is:merged ${qualifier} label:npu`);
  return `https://github.com/${repo}/pulls?q=${query}`;
}

export function formatCount(value) {
  if (value === null || value === undefined || value === "" || Number.isNaN(Number(value))) {
    return DASH;
  }
  const number = Math.round(Number(value));
  return String(number).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

export function formatFixed(value, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return DASH;
  }
  return Number(value).toFixed(digits);
}

/* --- date helpers (calendar dates are handled as UTC midnights) ----------- */

export function parseDay(day) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(typeof day === "string" ? day : "");
  if (!match) {
    return NaN;
  }
  const year = Number(match[1]);
  const month = Number(match[2]);
  const date = Number(match[3]);
  const ms = Date.UTC(year, month - 1, date);
  const check = new Date(ms);
  if (
    check.getUTCFullYear() !== year ||
    check.getUTCMonth() !== month - 1 ||
    check.getUTCDate() !== date
  ) {
    return NaN;
  }
  return ms;
}

export function formatDay(ms) {
  return new Date(ms).toISOString().slice(0, 10);
}

export function addDays(day, offset) {
  const ms = parseDay(day);
  if (Number.isNaN(ms)) {
    return null;
  }
  return formatDay(ms + offset * DAY_MS);
}

export function eachDay(from, to) {
  const start = parseDay(from);
  const end = parseDay(to);
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) {
    return [];
  }
  const days = [];
  for (let ms = start; ms <= end; ms += DAY_MS) {
    days.push(formatDay(ms));
  }
  return days;
}

/* Monday-based week key for a calendar day. */
export function weekKey(day) {
  const ms = parseDay(day);
  if (Number.isNaN(ms)) {
    return "";
  }
  const weekday = new Date(ms).getUTCDay(); // 0 = Sunday
  const offset = (weekday + 6) % 7;
  return formatDay(ms - offset * DAY_MS);
}

/* Asia/Shanghai calendar date of an ISO timestamp ("YYYY-MM-DD"), or "". */
export function localDateOf(iso) {
  if (typeof iso !== "string" || iso.trim() === "") {
    return "";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  try {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: DISPLAY_TIMEZONE,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).formatToParts(date);
    const lookup = (type) => {
      const part = parts.find((item) => item.type === type);
      return part ? part.value : "";
    };
    const year = lookup("year");
    const month = lookup("month");
    const day = lookup("day");
    if (year && month && day) {
      return `${year}-${month}-${day}`;
    }
  } catch (error) {
    /* fall through to the UTC slice below */
  }
  return date.toISOString().slice(0, 10);
}

/* AMD table/date-range format: YYYY/MM/DD in Asia/Shanghai. */
export function formatDate(iso) {
  const day = localDateOf(iso);
  return day ? day.replaceAll("-", "/") : DASH;
}

export function formatDateTime(iso) {
  if (typeof iso !== "string" || iso.trim() === "") {
    return DASH;
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return DASH;
  }
  try {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: DISPLAY_TIMEZONE,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23",
    }).formatToParts(date);
    const lookup = (type) => {
      const part = parts.find((item) => item.type === type);
      return part ? part.value : "";
    };
    const year = lookup("year");
    const month = lookup("month");
    const day = lookup("day");
    const hour = lookup("hour");
    const minute = lookup("minute");
    const second = lookup("second");
    if (!year || !month || !day || !hour || !minute || !second) {
      return DASH;
    }
    return `${year}-${month}-${day} ${hour}:${minute}:${second}`;
  } catch (error) {
    return DASH;
  }
}

/* AMD's PR-card timestamp: "GMT+8 HH:MM" (fixed Asia/Shanghai, UTC+8). */
export function formatClock(iso) {
  const text = formatDateTime(iso);
  if (text === DASH) {
    return DASH;
  }
  return `GMT+8 ${text.slice(11, 16)}`;
}

/* Earliest/latest Asia/Shanghai calendar day of ``field`` across ``prs``.
 * Returns null when no row carries a usable timestamp (never a fake date). */
export function dateRange(prs, field = "updated_at") {
  const days = (Array.isArray(prs) ? prs : [])
    .map((pr) => localDateOf(pr && pr[field]))
    .filter(Boolean)
    .sort();
  return days.length ? { from: days[0], to: days[days.length - 1] } : null;
}

/* --- windows --------------------------------------------------------------- */

export function dayWindow(endDay, key) {
  const endMs = parseDay(endDay);
  if (Number.isNaN(endMs) || (key !== "ytd" && !(key in WINDOW_SPANS))) {
    return null;
  }
  if (key === "ytd") {
    const year = new Date(endMs).getUTCFullYear();
    const jan1 = Date.UTC(year, 0, 1);
    return {
      key,
      label: WINDOW_LABELS[key],
      from: formatDay(jan1),
      to: formatDay(endMs),
      days: Math.round((endMs - jan1) / DAY_MS) + 1,
      ytd: true,
    };
  }
  const span = WINDOW_SPANS[key];
  return {
    key,
    label: WINDOW_LABELS[key],
    from: formatDay(endMs - (span - 1) * DAY_MS),
    to: formatDay(endMs),
    days: span,
    ytd: false,
  };
}

function own(map, key) {
  return map && Object.prototype.hasOwnProperty.call(map, key);
}

function numeric(map, key) {
  if (!own(map, key)) {
    return null;
  }
  const value = Number(map[key]);
  return Number.isFinite(value) ? value : null;
}

/* Resolve a requested window against the published coverage.
 *
 * Requested window: `dayWindow(trend.end, key)` (inclusive N local days).
 * Available coverage starts at `trend.covered_from` (or the earliest by_day
 * key); the effective window is [max(requested.from, coverage start),
 * requested.to]. `gapDays` are days inside the effective window without a
 * by_day key. `limited` means the requested window began before coverage (the
 * 2y case); uncovered days are never zero-filled.
 */
export function resolveWindow(trend, key) {
  const end = trend && typeof trend.end === "string" ? trend.end : "";
  const requested = dayWindow(end, key);
  if (!requested) {
    return null;
  }
  const byDay = (trend && trend.stats && trend.stats.by_day) || {};
  const coveredKeys = Object.keys(byDay)
    .filter((day) => /^\d{4}-\d{2}-\d{2}$/.test(day))
    .sort();
  let firstCovered = "";
  if (trend && typeof trend.covered_from === "string" && trend.covered_from) {
    firstCovered = trend.covered_from;
  } else if (coveredKeys.length) {
    firstCovered = coveredKeys[0];
  }
  let from = requested.from;
  if (firstCovered && firstCovered > from) {
    from = firstCovered;
  }
  const dates = eachDay(from, requested.to);
  const coveredDays = dates.filter((day) => own(byDay, day)).length;
  const gapDays = dates.filter((day) => !own(byDay, day));
  const limited = from > requested.from;
  return {
    key,
    label: requested.label,
    ytd: requested.ytd,
    end,
    requestedFrom: requested.from,
    from,
    to: requested.to,
    days: dates.length,
    requestedDays: requested.days,
    coveredDays,
    gapDays,
    limited,
    coverageLimited: limited || gapDays.length > 0,
    covered_from: firstCovered || null,
  };
}

/* AMD's range label: "7d", "14d", "30d", "1y", "2y", "YTD". */
export function rangeLabel(window) {
  if (!window) {
    return "";
  }
  return window.ytd ? "YTD" : window.label;
}

export function windowTitle(window) {
  if (!window) {
    return "";
  }
  const range = `${window.from} \u2192 ${window.to} Asia/Shanghai`;
  if (window.ytd) {
    return `Year to date, ${window.days} days (${range})`;
  }
  return `Last ${window.days} days (${range})`;
}

/* --- PR selection / sections ----------------------------------------------- */

export function mergedInWindow(prs, from, to) {
  const list = Array.isArray(prs) ? prs : [];
  if (!from || !to) {
    return [];
  }
  return list.filter((pr) => {
    if (!pr || typeof pr.merged_at !== "string") {
      return false;
    }
    const day = localDateOf(pr.merged_at);
    return day !== "" && day >= from && day <= to;
  });
}

export function prSectionIds(pr) {
  if (!pr || !Array.isArray(pr.sections)) {
    return [];
  }
  return pr.sections
    .map((section) => (typeof section === "string" ? section : section && section.id))
    .filter((id) => typeof id === "string" && id !== "");
}

/* Section ids mirror AMD: "all" (every PR), "none" (unassigned; legacy
 * "uncategorized" is accepted), or a configured section id. While section
 * rules are pending every PR is unassigned, so "all" and "none" select the
 * same PRs; both remain distinct AMD slots/links. */
export function inSection(pr, section) {
  if (!section || section === "all") {
    return true;
  }
  const ids = prSectionIds(pr);
  if (section === "none" || section === "uncategorized") {
    return ids.length === 0;
  }
  return ids.includes(section);
}

/* AMD-style label: All -> "NPU", Unassigned -> "unassigned", configured section
 * -> its label. Used in "merged NPU PRs", "30d · NPU", "NPU · unassigned". */
export function sectionLabel(trend, section) {
  if (!section || section === "all") {
    return "NPU";
  }
  if (section === "none" || section === "uncategorized") {
    return "unassigned";
  }
  const sections = (trend && Array.isArray(trend.sections) && trend.sections) || [];
  const match = sections.find((entry) => entry && entry.id === section);
  return match && match.label ? match.label : String(section);
}

/* Build AMD's 14-slot By Section grid for NPU data.
 *
 * Tiles: All NPU PRs (real merged/open counts), AMD's 12 section names as
 * Pending placeholders (pending: true, merged/open null -> the page renders a
 * Pending badge, never 0), Unassigned (real counts; every PR while rules are
 * pending). `mergedKnown`/`openKnown` let the page show "…" while loading and
 * "—" when a source failed; pending tiles never show counts.
 */
export function sectionTiles(
  trend,
  mergedWindow,
  openDoc,
  selectedSection,
  { mergedKnown = true, openKnown = true } = {}
) {
  const mergedPrs =
    mergedKnown && trend && mergedWindow
      ? mergedInWindow(trend.npu_prs, mergedWindow.from, mergedWindow.to)
      : null;
  const openPrs =
    openKnown && openDoc && openDoc.available && Array.isArray(openDoc.open_prs)
      ? openDoc.open_prs
      : null;
  const countMerged = (tileId) =>
    mergedPrs ? mergedPrs.filter((pr) => inSection(pr, tileId)).length : null;
  const countOpen = (tileId) =>
    openPrs ? openPrs.filter((pr) => inSection(pr, tileId)).length : null;
  const all = {
    id: "all",
    name: "All NPU PRs",
    note: "every PR on this page",
    tooltip: "Every NPU PR on this page (label:npu)",
    link: true,
    pending: false,
    merged: countMerged("all"),
    open: countOpen("all"),
    active: selectedSection === "all",
  };
  const pending = PENDING_SECTION_SLOTS.map((slot) => ({
    id: slot.id,
    name: slot.name,
    note: "section rules pending (P-05)",
    tooltip: `Pending business confirmation (P-05/NQ-13): the "${slot.name}" slot is an AMD-layout placeholder only; no NPU section rules are configured and no NPU PR is classified here.`,
    link: false,
    pending: true,
    merged: null,
    open: null,
    active: false,
  }));
  const unassigned = {
    id: "none",
    name: "Unassigned",
    note: "no section rules yet (P-05)",
    tooltip:
      "Every NPU PR is Unassigned while section rules are pending (P-05/NQ-13); no NPU PR is classified into a section yet.",
    link: true,
    pending: false,
    merged: countMerged("none"),
    open: countOpen("none"),
    active: selectedSection === "none",
  };
  return [all, ...pending, unassigned];
}

/* --- merged-per-day chart series ------------------------------------------ */

export function bucketTitle(bucket, window) {
  if (!bucket) {
    return "";
  }
  const isToday = bucket.last === window.to;
  if (bucket.n === 1 && bucket.first === bucket.last) {
    return isToday ? `${bucket.first} (today, so far)` : `${bucket.first} Asia/Shanghai`;
  }
  const span = `Week of ${bucket.key}`;
  if (isToday) {
    return `${span} (this week, so far)`;
  }
  if (bucket.n < 7) {
    return `${span} (${bucket.n} of its days in range)`;
  }
  return span;
}

/* Build the stacked series for the selected chart window.
 *
 * `weekly` buckets days by their Monday so long ranges stay readable. A
 * bucket's NPU/upstream totals sum only covered days; a bucket with no covered
 * NPU days (or no covered upstream days) gets null for that series so gaps
 * stay visible. `totals` sums known days; the share ratio uses days where both
 * series are known.
 */
export function buildTrendSeries({ trend, upstream, window, weekly = false }) {
  if (!window || !trend) {
    return {
      labels: [],
      npu: [],
      other: [],
      upstream: [],
      buckets: [],
      totals: {
        npu: 0,
        upstream: 0,
        npuBoth: 0,
        upBoth: 0,
        ratioPct: null,
        npuDays: 0,
        upDays: 0,
        bothDays: 0,
      },
      weekly: false,
      hasUpstream: false,
      dense: false,
    };
  }
  const byDay = (trend.stats && trend.stats.by_day) || {};
  // An upstream file whose every day failed has an empty by_day: treat it as
  // unavailable (not as zero upstream merges) so the chart shows NPU only.
  const upByDay =
    upstream &&
    upstream.by_day &&
    typeof upstream.by_day === "object" &&
    Object.keys(upstream.by_day).length > 0
      ? upstream.by_day
      : null;
  const totals = {
    npu: 0,
    upstream: 0,
    npuBoth: 0,
    upBoth: 0,
    npuDays: 0,
    upDays: 0,
    bothDays: 0,
  };
  const buckets = [];
  for (const day of eachDay(window.from, window.to)) {
    const npuValue = numeric(byDay, day);
    const upValue = upByDay ? numeric(upByDay, day) : null;
    if (npuValue !== null) {
      totals.npu += npuValue;
      totals.npuDays += 1;
    }
    if (upValue !== null) {
      totals.upstream += upValue;
      totals.upDays += 1;
    }
    if (npuValue !== null && upValue !== null) {
      totals.npuBoth += npuValue;
      totals.upBoth += upValue;
      totals.bothDays += 1;
    }
    const key = weekly ? weekKey(day) : day;
    let bucket = buckets[buckets.length - 1];
    if (!bucket || bucket.key !== key) {
      bucket = {
        key,
        first: day,
        last: day,
        n: 0,
        npu: null,
        upstream: null,
        other: null,
        npuDays: 0,
        upDays: 0,
      };
      buckets.push(bucket);
    }
    bucket.last = day;
    bucket.n += 1;
    if (npuValue !== null) {
      bucket.npu = (bucket.npu === null ? 0 : bucket.npu) + npuValue;
      bucket.npuDays += 1;
    }
    if (upValue !== null) {
      bucket.upstream = (bucket.upstream === null ? 0 : bucket.upstream) + upValue;
      bucket.upDays += 1;
    }
  }
  for (const bucket of buckets) {
    bucket.other =
      bucket.npu !== null && bucket.upstream !== null
        ? Math.max(bucket.upstream - bucket.npu, 0)
        : null;
  }
  const dense = buckets.length > 90;
  const useFullKey = (weekly || dense) && window.days > 90;
  const labels = buckets.map((bucket) => (useFullKey ? bucket.key : bucket.key.slice(5)));
  const ratioPct = totals.upBoth > 0 ? (100 * totals.npuBoth) / totals.upBoth : null;
  return {
    labels,
    npu: buckets.map((bucket) => bucket.npu),
    other: buckets.map((bucket) => bucket.other),
    upstream: buckets.map((bucket) => bucket.upstream),
    buckets,
    totals: { ...totals, ratioPct },
    weekly: !!weekly,
    hasUpstream: !!upByDay,
    dense,
    useFullKey,
  };
}

export function wantsWeekly(window, boxWidth) {
  if (!window || window.days <= 0) {
    return false;
  }
  const width = Number(boxWidth) > 0 ? Number(boxWidth) : 800;
  return window.days * 4 > width - 60;
}

/* --- authors (AMD columns) ------------------------------------------------- */

/* AMD's By Author table over the merged PRs in the chart range.
 *
 * Roles (same semantics as AMD's PR Tracker):
 *   - authored:  PRs whose author is the person;
 *   - coauthored: PRs that list the person in ``coauthors`` (commit authors /
 *     GitHub Co-authored-by trailers; the PR author is never their own
 *     co-author);
 *   - reviewed:  PRs that list the person in ``reviewers`` (not their own
 *     reviews; automated Bot accounts are excluded by the collector);
 *   - merger:    PRs whose ``merged_by`` is the person;
 *   - total:     unique PRs authored or co-authored (AMD's formula).
 *
 * A missing role list (``null``/absent, e.g. the role fetch failed for that
 * PR) is unknown, never zero: a role unknown for every PR is reported as
 * ``availability[role] === "unavailable"`` (the page draws "—" and does not
 * rank by it); partial coverage keeps the known counts and reports
 * ``unknown[role]`` so the page can note that roles for N PRs are unavailable.
 */
export function buildAuthorRows({ mergedPrs, rank = "total" } = {}) {
  const list = (Array.isArray(mergedPrs) ? mergedPrs : []).filter(
    (pr) => pr && typeof pr === "object"
  );
  const people = new Map();
  const person = (raw) => {
    const login = typeof raw === "string" && raw.trim() ? raw.trim() : "ghost";
    const key = login.toLowerCase();
    if (!people.has(key)) {
      people.set(key, {
        login,
        logins: new Set(),
        prs: { authored: [], coauthored: [], reviewed: [], merger: [] },
        total: 0,
        authored: 0,
        coauthored: 0,
        reviewed: 0,
        merger: 0,
      });
    }
    const entry = people.get(key);
    entry.logins.add(login);
    return entry;
  };
  const addPr = (target, pr) => {
    if (!target.includes(pr)) {
      target.push(pr);
    }
  };
  const unknown = { coauthored: 0, reviewed: 0, merger: 0, any: 0 };
  for (const pr of list) {
    const author = typeof pr.author === "string" && pr.author.trim() ? pr.author.trim() : "ghost";
    const authorKey = author.toLowerCase();
    addPr(person(author).prs.authored, pr);
    const coauthorsKnown = Array.isArray(pr.coauthors);
    const reviewersKnown = Array.isArray(pr.reviewers);
    const mergerKnown = typeof pr.merged_by === "string" && pr.merged_by.trim() !== "";
    if (!coauthorsKnown) unknown.coauthored += 1;
    if (!reviewersKnown) unknown.reviewed += 1;
    if (!mergerKnown) unknown.merger += 1;
    if (!coauthorsKnown || !reviewersKnown || !mergerKnown) unknown.any += 1;
    if (coauthorsKnown) {
      for (const raw of pr.coauthors) {
        if (typeof raw === "string" && raw.trim() && raw.trim().toLowerCase() !== authorKey) {
          addPr(person(raw).prs.coauthored, pr);
        }
      }
    }
    if (reviewersKnown) {
      for (const raw of pr.reviewers) {
        if (typeof raw === "string" && raw.trim() && raw.trim().toLowerCase() !== authorKey) {
          addPr(person(raw).prs.reviewed, pr);
        }
      }
    }
    if (mergerKnown) {
      addPr(person(pr.merged_by).prs.merger, pr);
    }
  }
  const count = list.length;
  const roleAvailability = (missing) =>
    missing === 0 ? "known" : missing < count ? "partial" : "unavailable";
  const availability = {
    total: "known",
    authored: "known",
    coauthored: count ? roleAvailability(unknown.coauthored) : "known",
    reviewed: count ? roleAvailability(unknown.reviewed) : "known",
    merger: count ? roleAvailability(unknown.merger) : "known",
  };
  for (const entry of people.values()) {
    entry.authored = entry.prs.authored.length;
    entry.coauthored = entry.prs.coauthored.length;
    entry.reviewed = entry.prs.reviewed.length;
    entry.merger = entry.prs.merger.length;
    entry.total = new Set([...entry.prs.authored, ...entry.prs.coauthored]).size;
    entry.logins = [...entry.logins];
  }
  let sortRank = AUTHOR_SUPPORTED_RANKS.includes(rank) ? rank : "total";
  if (availability[sortRank] === "unavailable") {
    sortRank = "total";
  }
  const rows = [...people.values()]
    .filter((row) => row[sortRank] > 0)
    .sort(
      (a, b) =>
        b[sortRank] - a[sortRank] ||
        b.total - a.total ||
        b.authored - a.authored ||
        a.login.localeCompare(b.login, "en", { sensitivity: "base" })
    );
  return { rows, rank: sortRank, availability, unknown };
}

export function authorSummary(rows, rank, mergedTotal) {
  const list = Array.isArray(rows) ? rows : [];
  const sortRank = AUTHOR_SUPPORTED_RANKS.includes(rank) ? rank : "total";
  const total = list.reduce((sum, row) => sum + Number(row[sortRank] || 0), 0);
  const builder = AUTHOR_SUMMARY[sortRank] || AUTHOR_SUMMARY.total;
  return builder(
    formatCount(list.length),
    formatCount(total),
    formatCount(mergedTotal == null ? total : mergedTotal)
  );
}

/* --- PR list pagination ---------------------------------------------------- */

export function paginate(items, page, pageSize = PAGE_SIZE) {
  const list = Array.isArray(items) ? items : [];
  const size = Number(pageSize) > 0 ? Math.floor(Number(pageSize)) : PAGE_SIZE;
  const total = list.length;
  const pages = Math.max(1, Math.ceil(total / size));
  let current = Math.floor(Number(page));
  if (!Number.isFinite(current)) {
    current = 1;
  }
  current = Math.min(Math.max(current, 1), pages);
  const start = (current - 1) * size;
  const end = Math.min(start + size, total);
  return {
    items: list.slice(start, end),
    total,
    pages,
    page: current,
    pageSize: size,
    start,
    end,
    hasPrev: current > 1,
    hasNext: current < pages,
    showingFrom: total ? start + 1 : 0,
    showingTo: end,
  };
}

export function pageNumbers(page, pages) {
  const totalPages = Math.max(1, Math.floor(Number(pages) || 1));
  const current = Math.min(Math.max(Math.floor(Number(page) || 1), 1), totalPages);
  const wanted = new Set([1, totalPages, current - 1, current, current + 1]);
  const sorted = [...wanted].filter((n) => n >= 1 && n <= totalPages).sort((a, b) => a - b);
  const output = [];
  let previous = 0;
  for (const number of sorted) {
    if (previous && number - previous > 1) {
      output.push("ellipsis");
    }
    output.push(number);
    previous = number;
  }
  return output;
}

/* --- small HTML fragments -------------------------------------------------- */

/* AMD highlights AMD/ROCm labels red; the NPU analogue highlights NPU/Ascend
 * labels (including run-ci-npu-extra) red and shows every other label grey. */
export function isNpuRelatedLabel(label) {
  return /(npu|ascend)/i.test(String(label));
}

export function labelBadges(labels) {
  const list = Array.isArray(labels) ? labels : [];
  if (!list.length) {
    return '<span class="text-muted">\u2014</span>';
  }
  return list
    .map((label) => {
      const name = String(label);
      const cls = isNpuRelatedLabel(name) ? "bg-danger" : "bg-secondary";
      return `<span class="badge ${cls} bg-opacity-75 me-1 pr-label-badge">${escapeHtml(
        name
      )}</span>`;
    })
    .join("");
}

/* AMD shows section badges on classified PRs and "-" when unassigned. For NPU
 * every PR is unassigned while rules are pending (P-05), so the slot is a
 * light "Unassigned" badge (the pending state stays visible per row) with the
 * pending explanation in its tooltip; configured sections render as badges. */
export function sectionBadges(pr, trend) {
  const ids = prSectionIds(pr);
  if (!ids.length) {
    return `<span class="badge rounded-pill text-bg-light border section-badge" title="Section rules pending (P-05/NQ-13); every NPU PR is Unassigned">Unassigned</span>`;
  }
  const configured = (trend && Array.isArray(trend.sections) && trend.sections) || [];
  return ids
    .map((id) => {
      const match = configured.find((entry) => entry && entry.id === id);
      const label = match && match.label ? match.label : id;
      return `<span class="badge rounded-pill text-bg-light border section-badge me-1">${escapeHtml(
        label
      )}</span>`;
    })
    .join("");
}
