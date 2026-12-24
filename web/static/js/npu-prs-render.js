/* Pure data/rendering helpers for the NPU PRs page.
 *
 * No DOM or network access: every function returns a string or plain data so
 * the same code runs under Node tests and in npu-prs.js. Contract shapes come
 * from docs/design/02-data-contracts.md §5 + §8.2.
 *
 * Confirmed rules encoded here:
 *   - Merged PRs are counted on the Asia/Shanghai date of merged_at; windows
 *     are 7d/30d/90d/1y/2y/YTD where YTD starts on January 1 (Asia/Shanghai)
 *     and 1y/2y request 365/730 days. The window is clamped to the published
 *     coverage (`covered_from` / by_day keys); uncovered days are gaps, never
 *     zeros. A 2y request therefore shows the available 1y coverage and says
 *     so explicitly.
 *   - The merged list, cards, chart and author table share one window; open
 *     PRs are a current snapshot and are not windowed.
 *   - By Section is pending (NQ-13): every PR is Uncategorized and the page
 *     never invents AMD-style sections.
 *   - The chart stacks NPU (red) over all other upstream merges (grey); both
 *     series are per Asia/Shanghai day (or per Monday-based week when a day
 *     bar would be too narrow). Days without data are null, not 0.
 *   - All upstream strings (titles, authors, labels, warnings) are escaped;
 *     only http(s) URLs become links.
 */

export const DISPLAY_TIMEZONE = "Asia/Shanghai";
export const DAY_MS = 86400000;
export const DEFAULT_WINDOW = "30d";
export const PAGE_SIZE = 20;
export const WINDOW_KEYS = ["7d", "30d", "90d", "1y", "2y", "ytd"];
export const WINDOW_LABELS = {
  "7d": "7d",
  "30d": "30d",
  "90d": "90d",
  "1y": "1y",
  "2y": "2y",
  ytd: "YTD",
};
export const WINDOW_SPANS = { "7d": 7, "30d": 30, "90d": 90, "1y": 365, "2y": 730 };
export const AUTHOR_RANKS = ["merged", "open", "total"];
export const NPU_COLOR = "#dc3545";
export const OTHER_UPSTREAM_COLOR = "#ced4da";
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

export function authorSearchUrl(repo, login) {
  const query = encodeURIComponent(`is:pr author:${login} label:npu`);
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

export function formatDate(iso) {
  const day = localDateOf(iso);
  return day || DASH;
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

/* --- windows --------------------------------------------------------------- */

export function dayWindow(endDay, key) {
  const endMs = parseDay(endDay);
  if (Number.isNaN(endMs) || !WINDOW_KEYS.includes(key)) {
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
 * Requested window: `dayWindow(trend.end, key)`. Available coverage starts at
 * `trend.covered_from` (or the earliest by_day key). The effective window is
 * [max(requested.from, coverage start), requested.to]; `gapDays` are the
 * effective-window days without a by_day key. `limited` means the requested
 * window began before the available coverage (the 2y case); `coverageLimited`
 * also covers gaps inside the window. Uncovered days are never zeroed.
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

function summarizeDays(days, max = 3) {
  const list = Array.isArray(days) ? days : [];
  if (list.length <= max) {
    return list.join(", ");
  }
  return `${list.slice(0, max).join(", ")} \u2026 ${list[list.length - 1]}`;
}

/* Human-readable coverage note for the selected window, or "" when complete.
 * Mentions 2y/YTD clamping, merged-coverage gaps and upstream coverage gaps.
 */
export function coverageNote(trend, window, upstream) {
  const notes = [];
  if (!window) {
    return "";
  }
  if (window.limited) {
    notes.push(
      `Coverage-limited: ${window.label} requests ${window.requestedDays} days, but NPU PR data starts ${window.covered_from || window.from}; showing ${window.days} covered day${window.days === 1 ? "" : "s"} from ${window.from}.`
    );
  }
  if (window.gapDays.length) {
    notes.push(
      `NPU merged coverage is missing ${window.gapDays.length} day${window.gapDays.length === 1 ? "" : "s"} in this window (${summarizeDays(window.gapDays)}); those days are shown as gaps, not zeros.`
    );
  }
  const upCoverage = upstream && upstream.coverage ? upstream.coverage : null;
  if (upCoverage && Array.isArray(upCoverage.gap_dates) && upCoverage.gap_dates.length) {
    const inWindow = upCoverage.gap_dates.filter(
      (day) => day >= window.from && day <= window.to
    );
    if (inWindow.length) {
      notes.push(
        `Upstream background coverage is missing ${inWindow.length} local day${inWindow.length === 1 ? "" : "s"} in this window (${summarizeDays(inWindow)}); no upstream bar is drawn for those days.`
      );
    }
  }
  if (!upstream && trend && trend.config && trend.config.upstream_enabled) {
    notes.push(
      "Upstream background data is unavailable; the chart shows NPU merges only."
    );
  }
  return notes.join(" ");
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

export function inSection(pr, section) {
  if (!section || section === "all") {
    return true;
  }
  const ids = prSectionIds(pr);
  if (section === "uncategorized") {
    return ids.length === 0;
  }
  return ids.includes(section);
}

export function uncategorizedLabel(trend) {
  const buckets =
    (trend && trend.stats && Array.isArray(trend.stats.by_section) && trend.stats.by_section) ||
    [];
  const match = buckets.find((entry) => entry && entry.id === "uncategorized");
  return match && typeof match.label === "string" && match.label
    ? match.label
    : "Uncategorized";
}

export function sectionLabel(trend, section) {
  if (!section || section === "all") {
    return "All NPU PRs";
  }
  if (section === "uncategorized") {
    return uncategorizedLabel(trend);
  }
  const sections = (trend && Array.isArray(trend.sections) && trend.sections) || [];
  const match = sections.find((entry) => entry && entry.id === section);
  return match && match.label ? match.label : String(section);
}

export function sectionTiles(trend, openDoc, window, selectedSection) {
  const pending =
    !!(trend && trend.rules && trend.rules.sections && trend.rules.sections.status === "pending") ||
    !!(trend && trend.config && trend.config.sections_version === "pending");
  const configured =
    (trend && Array.isArray(trend.sections) && trend.sections) || [];
  const tiles = [
    {
      id: "all",
      name: "All NPU PRs",
      note: "every PR on this page",
      tooltip: "Every NPU PR on this page (label:npu)",
    },
    ...configured.map((section) => ({
      id: section.id,
      name: section.label || section.id,
      note: "section match",
      tooltip: section.pending_reason || `PRs in section ${section.label || section.id}`,
    })),
    {
      id: "uncategorized",
      name: uncategorizedLabel(trend),
      note: pending ? "section rules pending (NQ-13)" : "no section matched",
      tooltip:
        pending && trend.rules && trend.rules.sections && trend.rules.sections.pending_reason
          ? trend.rules.sections.pending_reason
          : "PRs no section claims",
    },
  ];
  const mergedPrs = window ? mergedInWindow(trend && trend.npu_prs, window.from, window.to) : [];
  const openPrs =
    openDoc && openDoc.available && Array.isArray(openDoc.open_prs) ? openDoc.open_prs : null;
  return tiles.map((tile) => ({
    ...tile,
    merged: mergedPrs.filter((pr) => inSection(pr, tile.id)).length,
    open: openPrs ? openPrs.filter((pr) => inSection(pr, tile.id)).length : null,
    active: tile.id === selectedSection,
  }));
}

/* --- summary cards --------------------------------------------------------- */

export function windowStats(trend, openDoc, window, section) {
  const mergedPrs = window
    ? mergedInWindow(trend && trend.npu_prs, window.from, window.to).filter((pr) =>
        inSection(pr, section)
      )
    : [];
  const openAvailable = !!(openDoc && openDoc.available);
  const openPrs =
    openAvailable && Array.isArray(openDoc.open_prs)
      ? openDoc.open_prs.filter((pr) => inSection(pr, section))
      : [];
  const byDay = (trend && trend.stats && trend.stats.by_day) || {};
  const mergedCoveredDays = window
    ? eachDay(window.from, window.to).filter((day) => own(byDay, day)).length
    : 0;
  const authors = new Set();
  mergedPrs.forEach((pr) => {
    const login = typeof pr.author === "string" ? pr.author.trim() : "";
    authors.add((login || "ghost").toLowerCase());
  });
  return {
    merged: mergedPrs.length,
    contributors: authors.size,
    avgPerDay: mergedCoveredDays > 0 ? mergedPrs.length / mergedCoveredDays : null,
    mergedCoveredDays,
    open: openAvailable ? openPrs.length : null,
    openAvailable,
    mergedPrs,
    openPrs,
  };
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

/* Build the stacked series for the selected window.
 *
 * `weekly` buckets days by their Monday (UTC calendar arithmetic on local
 * dates) so a year-range chart stays readable. A bucket's NPU/upstream totals
 * are sums over the covered days only; a bucket with no covered NPU days (or
 * no covered upstream days) gets null for that series so gaps stay visible.
 * `totals` sums only known days; the share ratio uses days where both series
 * are known.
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

/* --- authors --------------------------------------------------------------- */

export function buildAuthorRows({ mergedPrs, openPrs, rank = "merged" }) {
  const people = new Map();
  const person = (raw) => {
    const login = typeof raw === "string" && raw.trim() ? raw.trim() : "ghost";
    const key = login.toLowerCase();
    if (!people.has(key)) {
      people.set(key, {
        login,
        logins: new Set(),
        mergedPrs: [],
        openPrs: [],
        merged: 0,
        open: 0,
        total: 0,
      });
    }
    const entry = people.get(key);
    entry.logins.add(login);
    return entry;
  };
  for (const pr of Array.isArray(mergedPrs) ? mergedPrs : []) {
    const entry = person(pr && pr.author);
    entry.mergedPrs.push(pr);
    entry.merged += 1;
  }
  for (const pr of Array.isArray(openPrs) ? openPrs : []) {
    const entry = person(pr && pr.author);
    entry.openPrs.push(pr);
    entry.open += 1;
  }
  const rows = [...people.values()].map((entry) => ({
    login: entry.login,
    logins: [...entry.logins],
    mergedPrs: entry.mergedPrs,
    openPrs: entry.openPrs,
    merged: entry.merged,
    open: entry.open,
    total: entry.merged + entry.open,
  }));
  const sortRank = AUTHOR_RANKS.includes(rank) ? rank : "merged";
  const ordered = rows
    .filter((row) => row[sortRank] > 0)
    .sort(
      (a, b) =>
        b[sortRank] - a[sortRank] ||
        b.total - a.total ||
        b.merged - a.merged ||
        a.login.localeCompare(b.login, "en", { sensitivity: "base" })
    );
  return { rows: ordered, rank: sortRank };
}

export function authorSummary(rows, rank, mergedTotal, openTotal, openAvailable = true) {
  // Without the open snapshot the total ranking only knows merged PRs, and
  // "open now" is unknown: do not claim a merged + open total or a zero count.
  const effectiveRank = !openAvailable && rank === "total" ? "merged" : rank;
  const rankLabel =
    effectiveRank === "open" ? "open" : effectiveRank === "total" ? "merged + open" : "merged";
  const total = rows.reduce((sum, row) => sum + row[effectiveRank], 0);
  const parts = [
    `<strong>${formatCount(rows.length)}</strong> people`,
    `<strong>${formatCount(total)}</strong> ${rankLabel} PR${total === 1 ? "" : "s"}`,
  ];
  if (effectiveRank !== "merged" && mergedTotal > 0) {
    parts.push(`<strong>${formatCount(mergedTotal)}</strong> merged in range`);
  }
  if (effectiveRank !== "open" && openAvailable) {
    parts.push(`<strong>${formatCount(openTotal)}</strong> open now`);
  }
  return parts.join(" &middot; ");
}

/* --- PR list search / pagination ------------------------------------------ */

export function prSearchText(pr) {
  if (!pr) {
    return "";
  }
  const labels = Array.isArray(pr.labels) ? pr.labels.join(" ") : "";
  const criteria = Array.isArray(pr.criteria) ? pr.criteria.join(" ") : "";
  const sections = prSectionIds(pr).join(" ");
  return [
    `#${pr.number}`,
    pr.number,
    pr.title || "",
    pr.author || "",
    pr.repo || "",
    labels,
    criteria,
    sections,
    pr.state || "",
    pr.draft ? "draft" : "",
  ]
    .join(" ")
    .toLowerCase();
}

export function filterPrs(prs, query) {
  const list = Array.isArray(prs) ? prs : [];
  const tokens = String(query == null ? "" : query)
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean);
  if (!tokens.length) {
    return list.slice();
  }
  return list.filter((pr) => {
    const haystack = prSearchText(pr);
    return tokens.every((token) => haystack.includes(token));
  });
}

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

export function labelBadges(labels) {
  const list = Array.isArray(labels) ? labels : [];
  if (!list.length) {
    return '<span class="text-muted">\u2014</span>';
  }
  return list
    .map((label) => {
      const name = String(label);
      const lower = name.toLowerCase();
      const cls = lower === "npu" ? "bg-danger" : "bg-secondary";
      return `<span class="badge ${cls} bg-opacity-75 me-1 pr-label-badge">${escapeHtml(
        name
      )}</span>`;
    })
    .join("");
}

export function sectionBadges(pr, trend) {
  const ids = prSectionIds(pr);
  if (!ids.length) {
    const pending =
      !!(trend && trend.rules && trend.rules.sections && trend.rules.sections.status === "pending") ||
      !!(trend && trend.config && trend.config.sections_version === "pending");
    const reason =
      pending && trend.rules && trend.rules.sections && trend.rules.sections.pending_reason
        ? trend.rules.sections.pending_reason
        : "PR section rules are pending business confirmation";
    return `<span class="badge rounded-pill text-bg-light border section-badge" title="${escapeHtml(
      reason
    )}">${escapeHtml(uncategorizedLabel(trend))}</span>`;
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

export function draftBadge(pr) {
  return pr && pr.draft
    ? '<span class="badge bg-info bg-opacity-75 me-1 pr-draft-badge" title="Draft PR">Draft</span>'
    : "";
}
