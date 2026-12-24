/* Unit tests for the pure NPU PRs render module.
 *
 * Run with: node --test tests/js/npu-prs-render.test.mjs
 * The fixtures model docs/design/02-data-contracts.md §5 + §8.2 (label:npu,
 * Asia/Shanghai merged days, upstream background line, sections pending).
 */

import test from "node:test";
import assert from "node:assert/strict";

import {
  AUTHOR_RANKS,
  DAY_MS,
  DEFAULT_WINDOW,
  PAGE_SIZE,
  WINDOW_KEYS,
  addDays,
  authorSearchUrl,
  authorSummary,
  buildAuthorRows,
  buildTrendSeries,
  bucketTitle,
  coverageNote,
  dayWindow,
  draftBadge,
  eachDay,
  escapeHtml,
  filterPrs,
  formatCount,
  formatDate,
  formatDateTime,
  formatDay,
  formatFixed,
  githubPullUrl,
  inSection,
  labelBadges,
  localDateOf,
  mergedInWindow,
  pageNumbers,
  paginate,
  parseDay,
  prSearchText,
  prSectionIds,
  resolveWindow,
  safeUrl,
  sectionBadges,
  sectionLabel,
  sectionTiles,
  uncategorizedLabel,
  wantsWeekly,
  weekKey,
  windowStats,
  windowTitle,
} from "../../web/static/js/npu-prs-render.js";

/* --- fixtures -------------------------------------------------------------- */

const END = "2026-12-24";
const START = "2025-12-25";

function everyDay(from, to) {
  return eachDay(from, to);
}

function fullByDay(from = START, to = END, value = 0) {
  const map = {};
  for (const day of everyDay(from, to)) {
    map[day] = value;
  }
  return map;
}

function mergedPr(number, mergedAt, overrides = {}) {
  return {
    number,
    repo: "sgl-project/sglang",
    title: `NPU PR #${number}`,
    author: "alice",
    url: githubPullUrl("sgl-project/sglang", number),
    state: "merged",
    draft: false,
    created_at: "2026-12-01T00:00:00Z",
    merged_at: mergedAt,
    closed_at: mergedAt,
    labels: ["npu"],
    criteria: ["label:npu"],
    sections: [],
    ...overrides,
  };
}

function openPr(number, createdAt, overrides = {}) {
  return {
    number,
    repo: "sgl-project/sglang",
    title: `NPU open #${number}`,
    author: "alice",
    url: githubPullUrl("sgl-project/sglang", number),
    state: "open",
    draft: false,
    created_at: createdAt,
    merged_at: null,
    closed_at: null,
    labels: ["npu"],
    criteria: ["label:npu"],
    sections: [],
    ...overrides,
  };
}

function makeTrend(overrides = {}) {
  return {
    schema_version: "0.1",
    generated_at: "2026-12-24T13:00:00Z",
    timezone: "Asia/Shanghai",
    days: 365,
    base: "main",
    start: START,
    end: END,
    covered_from: START,
    coverage: { complete: true, gap_dates: [], covered_days: 365, total_days: 365 },
    config: {
      repos: ["sgl-project/sglang"],
      inclusion: { labels: ["npu"], title_regex: [], authors: [], mode: "label" },
      sections_version: "pending",
      window_definition: "merged_at date in timezone",
      timezone: "Asia/Shanghai",
      bucket: "month",
      upstream_enabled: true,
    },
    rules: {
      sections: {
        status: "pending",
        version: null,
        pending_reason: "NQ-13: PR section rules are pending business confirmation.",
      },
    },
    sections: [],
    pending: [
      { id: "repo_scope", status: "pending", note: "Only sgl-project/sglang is tracked in v1." },
      { id: "sections", status: "pending", note: "PR section classification is pending." },
      { id: "run_ci_npu_extra", status: "pending", note: "run-ci-npu-extra is not included." },
    ],
    npu_prs: [],
    stats: {
      by_day: fullByDay(END, END, 0),
      by_author: [],
      by_section: [{ id: "uncategorized", label: "Uncategorized", count: 0 }],
      by_repo: {},
      total: 0,
      contributors: 0,
      covered_days: 1,
    },
    npu_authors: [],
    ...overrides,
  };
}

/* --- escaping / formatting ------------------------------------------------- */

test("escapeHtml escapes every HTML-significant character", () => {
  assert.equal(
    escapeHtml(`<img src=x onerror="alert('x')">&`),
    "&lt;img src=x onerror=&quot;alert(&#39;x&#39;)&quot;&gt;&amp;"
  );
  assert.equal(escapeHtml(null), "");
  assert.equal(escapeHtml(42), "42");
});

test("formatCount / formatFixed use em dash for missing values and commas for counts", () => {
  assert.equal(formatCount(1541), "1,541");
  assert.equal(formatCount(0), "0");
  assert.equal(formatCount(null), "\u2014");
  assert.equal(formatCount(undefined), "\u2014");
  assert.equal(formatCount("abc"), "\u2014");
  assert.equal(formatFixed(3.14159, 1), "3.1");
  assert.equal(formatFixed(0, 1), "0.0");
  assert.equal(formatFixed(null), "\u2014");
  assert.equal(formatFixed(NaN), "\u2014");
});

test("safeUrl only accepts http(s) and authorSearchUrl encodes the login", () => {
  assert.equal(safeUrl("https://github.com/sgl-project/sglang/pull/1"), "https://github.com/sgl-project/sglang/pull/1");
  assert.equal(safeUrl("javascript:alert(1)"), "");
  assert.equal(safeUrl("not a url"), "");
  assert.equal(githubPullUrl("sgl-project/sglang", 60924), "https://github.com/sgl-project/sglang/pull/60924");
  assert.equal(
    authorSearchUrl("sgl-project/sglang", "dependabot[bot]"),
    "https://github.com/sgl-project/sglang/pulls?q=is%3Apr%20author%3Adependabot%5Bbot%5D%20label%3Anpu"
  );
});

/* --- dates ----------------------------------------------------------------- */

test("localDateOf uses Asia/Shanghai calendar days", () => {
  // 17:00 UTC is already the next day in Shanghai (UTC+8).
  assert.equal(localDateOf("2026-12-23T17:00:00Z"), "2026-12-24");
  assert.equal(localDateOf("2026-12-23T15:59:59Z"), "2026-12-23");
  assert.equal(localDateOf("2026-12-24T16:00:00Z"), "2026-12-25");
  assert.equal(localDateOf("bad"), "");
  assert.equal(localDateOf(null), "");
  assert.equal(formatDate("2026-12-23T17:00:00Z"), "2026-12-24");
  assert.equal(formatDate("bad"), "\u2014");
});

test("formatDateTime renders Asia/Shanghai wall time and a dash for bad input", () => {
  assert.equal(formatDateTime("2026-12-24T13:00:00Z"), "2026-12-24 21:00:00");
  assert.equal(formatDateTime("2026-12-24T16:30:05Z"), "2026-12-25 00:30:05");
  assert.equal(formatDateTime("nope"), "\u2014");
  assert.equal(formatDateTime(""), "\u2014");
});

test("parseDay/addDays/eachDay are inclusive and validate real calendar dates", () => {
  assert.equal(formatDay(parseDay("2026-12-24")), "2026-12-24");
  assert.ok(Number.isNaN(parseDay("2026-02-30")));
  assert.ok(Number.isNaN(parseDay("2026-13-01")));
  assert.equal(addDays("2026-12-24", 1), "2026-12-25");
  assert.equal(addDays("2026-12-24", -364), "2025-12-25");
  assert.equal(addDays("bad", 1), null);
  assert.deepEqual(eachDay("2026-12-22", "2026-12-24"), [
    "2026-12-22",
    "2026-12-23",
    "2026-12-24",
  ]);
  assert.equal(eachDay("2026-12-22", "2026-12-22").length, 1);
  assert.deepEqual(eachDay("2026-12-24", "2026-12-22"), []);
  assert.deepEqual(eachDay("bad", "2026-12-22"), []);
  assert.equal(DAY_MS, 86400000);
});

test("weekKey groups days by Monday", () => {
  assert.equal(weekKey("2026-12-21"), "2026-12-21"); // Monday
  assert.equal(weekKey("2026-12-24"), "2026-12-21"); // Thursday
  assert.equal(weekKey("2026-12-27"), "2026-12-21"); // Sunday
  assert.equal(weekKey("2026-12-28"), "2026-12-28"); // next Monday
  assert.equal(weekKey("bad"), "");
});

/* --- windows --------------------------------------------------------------- */

test("dayWindow covers 7d/30d/90d/1y/2y/YTD ending at the data end", () => {
  assert.equal(DEFAULT_WINDOW, "30d");
  assert.deepEqual(WINDOW_KEYS, ["7d", "30d", "90d", "1y", "2y", "ytd"]);
  assert.deepEqual(dayWindow(END, "7d"), {
    key: "7d",
    label: "7d",
    from: "2026-12-18",
    to: END,
    days: 7,
    ytd: false,
  });
  assert.equal(dayWindow(END, "30d").from, "2026-11-25");
  assert.equal(dayWindow(END, "30d").days, 30);
  assert.equal(dayWindow(END, "90d").from, "2026-09-26");
  assert.equal(dayWindow(END, "90d").days, 90);
  assert.equal(dayWindow(END, "1y").from, "2025-12-25");
  assert.equal(dayWindow(END, "1y").days, 365);
  assert.equal(dayWindow(END, "2y").from, "2024-12-25");
  assert.equal(dayWindow(END, "2y").days, 730);
  const ytd = dayWindow(END, "ytd");
  assert.equal(ytd.from, "2026-01-01");
  assert.equal(ytd.to, END);
  assert.equal(ytd.days, 358);
  assert.equal(ytd.ytd, true);
  // January 1 is a one-day YTD window.
  assert.equal(dayWindow("2026-01-01", "ytd").days, 1);
  assert.equal(dayWindow(END, "nope"), null);
  assert.equal(dayWindow("bad", "30d"), null);
});

test("resolveWindow clamps 2y to available 1y coverage", () => {
  const trend = makeTrend({
    covered_from: START,
    stats: {
      by_day: fullByDay(START, END, 0),
      by_section: [{ id: "uncategorized", label: "Uncategorized", count: 0 }],
    },
  });
  const w1y = resolveWindow(trend, "1y");
  assert.equal(w1y.from, "2025-12-25");
  assert.equal(w1y.days, 365);
  assert.equal(w1y.requestedDays, 365);
  assert.equal(w1y.coveredDays, 365);
  assert.equal(w1y.limited, false);
  assert.equal(w1y.coverageLimited, false);
  assert.deepEqual(w1y.gapDays, []);

  const w2y = resolveWindow(trend, "2y");
  assert.equal(w2y.requestedFrom, "2024-12-25");
  assert.equal(w2y.from, "2025-12-25");
  assert.equal(w2y.to, END);
  assert.equal(w2y.days, 365);
  assert.equal(w2y.requestedDays, 730);
  assert.equal(w2y.coveredDays, 365);
  assert.equal(w2y.limited, true);
  assert.equal(w2y.coverageLimited, true);
  assert.equal(w2y.covered_from, START);

  const wYtd = resolveWindow(trend, "ytd");
  assert.equal(wYtd.from, "2026-01-01");
  assert.equal(wYtd.days, 358);
  assert.equal(wYtd.limited, false);
  assert.equal(wYtd.coveredDays, 358);

  const w30 = resolveWindow(trend, "30d");
  assert.equal(w30.from, "2026-11-25");
  assert.equal(w30.days, 30);
});

test("resolveWindow reports gaps without turning them into covered days", () => {
  const byDay = fullByDay(START, END, 0);
  delete byDay["2026-12-10"];
  delete byDay["2026-12-11"];
  const trend = makeTrend({ covered_from: START, stats: { by_day: byDay } });
  const window = resolveWindow(trend, "30d");
  assert.equal(window.days, 30);
  assert.equal(window.coveredDays, 28);
  assert.deepEqual(window.gapDays, ["2026-12-10", "2026-12-11"]);
  assert.equal(window.limited, false);
  assert.equal(window.coverageLimited, true);
  assert.equal(window.from, "2026-11-25");
});

test("resolveWindow falls back to by_day keys and handles an empty dataset", () => {
  const byDay = fullByDay("2026-12-01", END, 0);
  const trend = makeTrend({ covered_from: null, stats: { by_day: byDay } });
  const window = resolveWindow(trend, "1y");
  assert.equal(window.from, "2026-12-01");
  assert.equal(window.days, 24);
  assert.equal(window.requestedDays, 365);
  assert.equal(window.coveredDays, 24);
  assert.equal(window.limited, true);
  assert.equal(window.coverageLimited, true);

  const empty = resolveWindow(makeTrend({ covered_from: null, stats: { by_day: {} } }), "30d");
  assert.equal(empty.from, "2026-11-25");
  assert.equal(empty.days, 30);
  assert.equal(empty.coveredDays, 0);
  assert.equal(empty.gapDays.length, 30);
  assert.equal(empty.limited, false);
  assert.equal(empty.coverageLimited, true);
  assert.equal(resolveWindow(makeTrend(), "bogus"), null);
});

test("windowTitle names the effective range and YTD", () => {
  const window = resolveWindow(
    makeTrend({ stats: { by_day: fullByDay(START, END, 0) } }),
    "30d"
  );
  assert.equal(windowTitle(window), "Last 30 days (2026-11-25 \u2192 2026-12-24 Asia/Shanghai)");
  const ytd = resolveWindow(
    makeTrend({ stats: { by_day: fullByDay(START, END, 0) } }),
    "ytd"
  );
  assert.equal(ytd.days, 358);
  assert.match(windowTitle(ytd), /^Year to date, 358 days \(2026-01-01 \u2192 2026-12-24 Asia\/Shanghai\)$/);
  assert.equal(windowTitle(null), "");
});

test("coverageNote explains 2y clamping, gaps and upstream gaps/unavailability", () => {
  const trend = makeTrend({ covered_from: START, stats: { by_day: fullByDay(START, END, 0) } });
  const w2y = resolveWindow(trend, "2y");
  const note = coverageNote(trend, w2y, { coverage: { gap_dates: [] } });
  assert.match(note, /Coverage-limited: 2y requests 730 days/);
  assert.match(note, /data starts 2025-12-25/);
  assert.match(note, /showing 365 covered days from 2025-12-25/);
  // Complete 1y window has no note.
  const w1y = resolveWindow(trend, "1y");
  assert.equal(coverageNote(trend, w1y, { coverage: { gap_dates: [] } }), "");
  // Gaps inside the window are named.
  const gapByDay = fullByDay(START, END, 0);
  delete gapByDay["2026-12-10"];
  const gapTrend = makeTrend({ covered_from: START, stats: { by_day: gapByDay } });
  const gapWindow = resolveWindow(gapTrend, "30d");
  const gapNote = coverageNote(gapTrend, gapWindow, { coverage: { gap_dates: [] } });
  assert.match(gapNote, /missing 1 day/);
  assert.match(gapNote, /2026-12-10/);
  assert.match(gapNote, /gaps, not zeros/);
  // Upstream gaps within the window are called out.
  const upNote = coverageNote(gapTrend, w1y, {
    coverage: { gap_dates: ["2026-12-10", "2024-01-01"] },
  });
  assert.match(upNote, /Upstream background coverage is missing 1 local day/);
  assert.match(upNote, /2026-12-10/);
  assert.doesNotMatch(upNote, /2024-01-01/);
  // Missing upstream file is noted when the snapshot expects it.
  const missing = coverageNote(trend, w1y, null);
  assert.match(missing, /Upstream background data is unavailable/);
});

test("mergedInWindow filters by Asia/Shanghai merged date and ignores open PRs", () => {
  const prs = [
    mergedPr(1, "2026-12-23T17:00:00Z"), // local Dec 24
    mergedPr(2, "2026-12-24T15:59:59Z"), // local Dec 24
    mergedPr(3, "2026-12-24T16:00:00Z"), // local Dec 25
    mergedPr(4, "2026-12-20T16:00:00Z"), // local Dec 21
    openPr(5, "2026-12-23T00:00:00Z"),
  ];
  const inWindow = mergedInWindow(prs, "2026-12-24", "2026-12-24");
  assert.deepEqual(inWindow.map((pr) => pr.number), [1, 2]);
  const twoDays = mergedInWindow(prs, "2026-12-24", "2026-12-25");
  assert.deepEqual(twoDays.map((pr) => pr.number), [1, 2, 3]);
  const from21 = mergedInWindow(prs, "2026-12-21", "2026-12-24");
  assert.deepEqual(from21.map((pr) => pr.number), [1, 2, 4]);
  assert.deepEqual(mergedInWindow(prs, "", END), []);
  assert.deepEqual(mergedInWindow(null, START, END), []);
});

/* --- sections -------------------------------------------------------------- */

test("sections are pending: every PR is Uncategorized unless configured", () => {
  const trend = makeTrend();
  assert.equal(uncategorizedLabel(trend), "Uncategorized");
  assert.equal(sectionLabel(trend, "all"), "All NPU PRs");
  assert.equal(sectionLabel(trend, "uncategorized"), "Uncategorized");

  const pr = mergedPr(1, "2026-12-24T01:00:00Z");
  assert.deepEqual(prSectionIds(pr), []);
  assert.equal(inSection(pr, "all"), true);
  assert.equal(inSection(pr, "uncategorized"), true);
  assert.equal(inSection(pr, "kernel"), false);

  // Future multi-select sections: a PR can be in several.
  const multi = mergedPr(2, "2026-12-24T01:00:00Z", {
    sections: ["kernel", "models"],
  });
  assert.deepEqual(prSectionIds(multi), ["kernel", "models"]);
  assert.equal(inSection(multi, "kernel"), true);
  assert.equal(inSection(multi, "models"), true);
  assert.equal(inSection(multi, "uncategorized"), false);
  const configured = makeTrend({
    sections: [
      { id: "kernel", label: "Kernels" },
      { id: "models", label: "Models" },
    ],
  });
  // A future configured rule set (not pending) so the fallback note is "no
  // section matched"; the pending note is covered separately below.
  configured.config = { ...configured.config, sections_version: "configured" };
  configured.rules = {
    sections: { status: "configured", version: 1, pending_reason: "" },
  };
  assert.equal(sectionLabel(configured, "kernel"), "Kernels");
  assert.equal(sectionLabel(configured, "unknown"), "unknown");

  const tileTrend = makeTrend({
    sections: configured.sections,
    npu_prs: [multi, mergedPr(3, "2026-12-24T01:00:00Z")],
    stats: { by_day: fullByDay(START, END, 0) },
  });
  tileTrend.config = configured.config;
  tileTrend.rules = configured.rules;
  const tiles = sectionTiles(
    tileTrend,
    {
      available: true,
      open_prs: [
        openPr(10, "2026-12-20T00:00:00Z", { sections: ["kernel"] }),
        openPr(11, "2026-12-20T00:00:00Z"),
      ],
    },
    resolveWindow(tileTrend, "30d"),
    "kernel"
  );
  assert.deepEqual(
    tiles.map((tile) => ({ id: tile.id, merged: tile.merged, open: tile.open, active: tile.active })),
    [
      { id: "all", merged: 2, open: 2, active: false },
      { id: "kernel", merged: 1, open: 1, active: true },
      { id: "models", merged: 1, open: 0, active: false },
      { id: "uncategorized", merged: 1, open: 1, active: false },
    ]
  );
  assert.match(tiles[3].note, /no section matched/);
});

test("sectionTiles marks pending rules and uses null open counts when unavailable", () => {
  const trend = makeTrend({
    npu_prs: [
      mergedPr(1, "2026-12-24T01:00:00Z", { author: "alice" }),
      mergedPr(2, "2026-12-24T02:00:00Z", { author: "bob" }),
    ],
    stats: { by_day: fullByDay(START, END, 0) },
  });
  const window = resolveWindow(trend, "30d");
  const tiles = sectionTiles(trend, null, window, "all");
  assert.deepEqual(
    tiles.map((tile) => ({ id: tile.id, name: tile.name, merged: tile.merged, open: tile.open })),
    [
      { id: "all", name: "All NPU PRs", merged: 2, open: null },
      { id: "uncategorized", name: "Uncategorized", merged: 2, open: null },
    ]
  );
  assert.equal(tiles[0].active, true);
  assert.match(tiles[1].note, /pending/);
  assert.match(tiles[1].tooltip, /NQ-13/);
  const available = sectionTiles(
    trend,
    { available: true, open_prs: [openPr(9, "2026-12-20T00:00:00Z")] },
    window,
    "uncategorized"
  );
  assert.equal(available[0].open, 1);
  assert.equal(available[1].open, 1);
  assert.equal(available[1].active, true);
});

/* --- chart series ---------------------------------------------------------- */

test("buildTrendSeries builds stacked daily NPU + other-upstream bars", () => {
  const trend = makeTrend({
    start: "2026-12-22",
    end: "2026-12-24",
    covered_from: "2026-12-22",
    stats: {
      by_day: { "2026-12-22": 2, "2026-12-23": 0, "2026-12-24": 1 },
      by_section: [{ id: "uncategorized", label: "Uncategorized", count: 3 }],
    },
  });
  const upstream = {
    by_day: { "2026-12-22": 10, "2026-12-23": 5, "2026-12-24": 4 },
  };
  const window = resolveWindow(trend, "7d");
  const series = buildTrendSeries({ trend, upstream, window, weekly: false });
  assert.deepEqual(series.labels, ["12-22", "12-23", "12-24"]);
  assert.deepEqual(series.npu, [2, 0, 1]);
  assert.deepEqual(series.other, [8, 5, 3]);
  assert.deepEqual(series.upstream, [10, 5, 4]);
  assert.deepEqual(series.buckets.map((bucket) => bucket.key), ["2026-12-22", "2026-12-23", "2026-12-24"]);
  assert.equal(series.weekly, false);
  assert.equal(series.hasUpstream, true);
  assert.equal(series.dense, false);
  assert.equal(series.useFullKey, false);
  assert.equal(series.totals.npu, 3);
  assert.equal(series.totals.upstream, 19);
  assert.equal(series.totals.npuBoth, 3);
  assert.equal(series.totals.upBoth, 19);
  assert.equal(series.totals.npuDays, 3);
  assert.equal(series.totals.upDays, 3);
  assert.equal(series.totals.bothDays, 3);
  assert.ok(Math.abs(series.totals.ratioPct - (100 * 3) / 19) < 1e-9);
});

test("buildTrendSeries keeps gaps as null and never subtracts across gaps", () => {
  const trend = makeTrend({
    start: "2026-12-22",
    end: "2026-12-24",
    covered_from: "2026-12-22",
    stats: {
      by_day: { "2026-12-22": 2, "2026-12-24": 1 }, // Dec 23 gap
      by_section: [{ id: "uncategorized", label: "Uncategorized", count: 3 }],
    },
  });
  const upstream = { by_day: { "2026-12-22": 10, "2026-12-24": 4 } };
  const window = resolveWindow(trend, "7d");
  const series = buildTrendSeries({ trend, upstream, window, weekly: false });
  assert.deepEqual(series.npu, [2, null, 1]);
  assert.deepEqual(series.other, [8, null, 3]);
  assert.deepEqual(series.upstream, [10, null, 4]);
  assert.equal(series.totals.npu, 3);
  assert.equal(series.totals.upstream, 14);
  assert.equal(series.totals.npuBoth, 3);
  assert.equal(series.totals.upBoth, 14);
  assert.equal(series.totals.npuDays, 2);
  assert.equal(series.totals.upDays, 2);
  assert.equal(series.totals.bothDays, 2);
});

test("buildTrendSeries handles an unavailable upstream line", () => {
  const trend = makeTrend({
    start: "2026-12-23",
    end: "2026-12-24",
    covered_from: "2026-12-23",
    stats: { by_day: { "2026-12-23": 1, "2026-12-24": 2 } },
  });
  const upstream = {
    by_day: { "2026-12-23": 9, "2026-12-24": 6 },
  };
  const window = resolveWindow(trend, "7d");
  const series = buildTrendSeries({ trend, upstream, window, weekly: false });
  assert.deepEqual(series.upstream, [9, 6]);
  assert.deepEqual(series.other, [8, 4]);

  const noUpstream = buildTrendSeries({ trend, upstream: null, window, weekly: false });
  assert.deepEqual(noUpstream.npu, [1, 2]);
  assert.deepEqual(noUpstream.other, [null, null]);
  assert.deepEqual(noUpstream.upstream, [null, null]);
  assert.equal(noUpstream.hasUpstream, false);
  assert.equal(noUpstream.totals.upstream, 0);
  assert.equal(noUpstream.totals.ratioPct, null);
  assert.equal(noUpstream.totals.npu, 3);
});

test("buildTrendSeries aggregates weekly Monday buckets with partial weeks", () => {
  const byDay = {};
  const upByDay = {};
  for (const day of everyDay("2026-12-24", "2026-12-31")) {
    byDay[day] = 1;
    upByDay[day] = 3;
  }
  const trend = makeTrend({
    start: "2026-12-24",
    end: "2026-12-31",
    covered_from: "2026-12-24",
    stats: { by_day: byDay },
  });
  // A 90d request is clamped to the available coverage Dec 24..31 (8 days).
  const window = resolveWindow(trend, "90d");
  assert.equal(window.from, "2026-12-24");
  assert.equal(window.to, "2026-12-31");
  assert.equal(window.days, 8);
  assert.equal(window.limited, true);
  const series = buildTrendSeries({
    trend,
    upstream: { by_day: upByDay },
    window,
    weekly: true,
  });
  assert.equal(series.weekly, true);
  assert.deepEqual(
    series.buckets.map((bucket) => ({
      key: bucket.key,
      first: bucket.first,
      last: bucket.last,
      n: bucket.n,
      npu: bucket.npu,
      upstream: bucket.upstream,
      other: bucket.other,
    })),
    [
      { key: "2026-12-21", first: "2026-12-24", last: "2026-12-27", n: 4, npu: 4, upstream: 12, other: 8 },
      { key: "2026-12-28", first: "2026-12-28", last: "2026-12-31", n: 4, npu: 4, upstream: 12, other: 8 },
    ]
  );
  assert.deepEqual(series.labels, ["12-21", "12-28"]);
  assert.deepEqual(series.npu, [4, 4]);
  assert.deepEqual(series.other, [8, 8]);
  assert.equal(series.totals.npu, 8);
  assert.equal(series.totals.upstream, 24);
  // Weekly bucket titles describe partial weeks and the current week.
  assert.equal(bucketTitle(series.buckets[0], window), "Week of 2026-12-21 (4 of its days in range)");
  assert.equal(bucketTitle(series.buckets[1], window), "Week of 2026-12-28 (this week, so far)");
});

test("buildTrendSeries uses full date labels for long weekly ranges", () => {
  const trend = makeTrend({
    covered_from: START,
    stats: { by_day: fullByDay(START, END, 0) },
  });
  const window = resolveWindow(trend, "1y");
  assert.equal(window.days, 365);
  const series = buildTrendSeries({
    trend,
    upstream: { by_day: fullByDay(START, END, 0) },
    window,
    weekly: true,
  });
  assert.equal(series.weekly, true);
  assert.equal(series.useFullKey, true);
  assert.ok(series.labels.length > 50);
  assert.match(series.labels[0], /^\d{4}-\d{2}-\d{2}$/);
  assert.equal(series.buckets[0].key, "2025-12-22"); // Monday of the week containing Dec 25
  assert.equal(series.buckets[series.buckets.length - 1].last, END);
  // Daily title for a single-day current bucket.
  const dailyWindow = resolveWindow(trend, "7d");
  const daily = buildTrendSeries({ trend, upstream: null, window: dailyWindow, weekly: false });
  assert.equal(daily.useFullKey, false);
  assert.equal(bucketTitle(daily.buckets[daily.buckets.length - 1], dailyWindow), "2026-12-24 (today, so far)");
  assert.equal(bucketTitle(daily.buckets[0], dailyWindow), "2026-12-18 Asia/Shanghai");
});

test("wantsWeekly switches to weekly bars when day bars get too narrow", () => {
  const window30 = resolveWindow(
    makeTrend({ stats: { by_day: fullByDay("2026-11-25", END, 0) } }),
    "30d"
  );
  const window365 = resolveWindow(
    makeTrend({ covered_from: START, stats: { by_day: fullByDay(START, END, 0) } }),
    "1y"
  );
  assert.equal(wantsWeekly(window365, 800), true);
  assert.equal(wantsWeekly(window30, 800), false);
  assert.equal(wantsWeekly(window30, 200), false);
  assert.equal(wantsWeekly(window30, 100), true);
  assert.equal(wantsWeekly(null, 800), false);
});

/* --- summary cards --------------------------------------------------------- */

test("windowStats computes merged, contributors, average and open snapshot counts", () => {
  const trend = makeTrend({
    npu_prs: [
      mergedPr(1, "2026-12-20T01:00:00Z", { author: "alice" }),
      mergedPr(2, "2026-12-23T17:00:00Z", { author: "bob" }), // local Dec 24
      mergedPr(3, "2026-12-24T02:00:00Z", { author: "alice" }),
      mergedPr(4, "2026-11-01T02:00:00Z", { author: "carol" }), // outside 30d
    ],
    stats: {
      by_day: {
        ...fullByDay(START, END, 0),
      },
    },
  });
  const window = resolveWindow(trend, "30d");
  const openDoc = {
    available: true,
    open_prs: [
      openPr(10, "2026-12-20T00:00:00Z", { author: "alice" }),
      openPr(11, "2026-12-20T00:00:00Z", { author: "dependabot[bot]" }),
    ],
  };
  const stats = windowStats(trend, openDoc, window, "all");
  assert.equal(stats.merged, 3);
  assert.equal(stats.contributors, 2);
  assert.equal(stats.mergedCoveredDays, 30);
  assert.equal(stats.avgPerDay, 0.1);
  assert.equal(stats.open, 2);
  assert.equal(stats.openAvailable, true);
  // Section filter: pending sections mean Uncategorized == all merged.
  const uncat = windowStats(trend, openDoc, window, "uncategorized");
  assert.equal(uncat.merged, 3);
  assert.equal(uncat.open, 2);
  // Unavailable open snapshot -> null, never 0.
  const noOpen = windowStats(trend, { available: false, open_prs: [] }, window, "all");
  assert.equal(noOpen.open, null);
  assert.equal(noOpen.openAvailable, false);
  // Gaps reduce the average denominator to covered days only.
  const byDay = fullByDay(START, END, 0);
  delete byDay["2026-12-10"];
  const gapTrend = makeTrend({ npu_prs: trend.npu_prs, stats: { by_day: byDay } });
  const gapWindow = resolveWindow(gapTrend, "30d");
  const gapStats = windowStats(gapTrend, openDoc, gapWindow, "all");
  assert.equal(gapStats.mergedCoveredDays, 29);
  assert.ok(Math.abs(gapStats.avgPerDay - 3 / 29) < 1e-9);
  // Empty window: average is null, not 0.
  const empty = windowStats(makeTrend({ stats: { by_day: {} } }), null, resolveWindow(makeTrend({ stats: { by_day: {} } }), "30d"), "all");
  assert.equal(empty.merged, 0);
  assert.equal(empty.avgPerDay, null);
  assert.equal(empty.open, null);
});

/* --- authors --------------------------------------------------------------- */

test("buildAuthorRows merges logins case-insensitively and ranks by the chosen column", () => {
  const mergedPrs = [
    mergedPr(1, "2026-12-20T01:00:00Z", { author: "Alice" }),
    mergedPr(2, "2026-12-21T01:00:00Z", { author: "alice" }),
    mergedPr(3, "2026-12-22T01:00:00Z", { author: "Bob" }),
  ];
  const openPrs = [
    openPr(10, "2026-12-20T00:00:00Z", { author: "alice" }),
    openPr(11, "2026-12-20T00:00:00Z", { author: "dependabot[bot]" }),
  ];
  const byMerged = buildAuthorRows({ mergedPrs, openPrs, rank: "merged" });
  assert.equal(byMerged.rank, "merged");
  assert.deepEqual(
    byMerged.rows.map((row) => ({ login: row.login, merged: row.merged, open: row.open, total: row.total })),
    [
      { login: "Alice", merged: 2, open: 1, total: 3 },
      { login: "Bob", merged: 1, open: 0, total: 1 },
    ]
  );
  assert.equal(byMerged.rows[0].logins.length, 2);
  assert.equal(byMerged.rows[0].mergedPrs.length, 2);
  assert.equal(byMerged.rows[0].openPrs.length, 1);

  const byOpen = buildAuthorRows({ mergedPrs, openPrs, rank: "open" });
  // Only people with open PRs appear; Alice and dependabot tie at 1 open, then
  // total desc puts Alice first.
  assert.deepEqual(byOpen.rows.map((row) => row.login), ["Alice", "dependabot[bot]"]);
  assert.equal(byOpen.rows[1].merged, 0);

  const byTotal = buildAuthorRows({ mergedPrs, openPrs, rank: "total" });
  assert.deepEqual(byTotal.rows.map((row) => row.login), ["Alice", "Bob", "dependabot[bot]"]);
  assert.deepEqual(byTotal.rows.map((row) => row.total), [3, 1, 1]);

  // Unknown rank falls back to merged; empty inputs produce no rows.
  assert.equal(buildAuthorRows({ mergedPrs, openPrs, rank: "bogus" }).rank, "merged");
  assert.deepEqual(buildAuthorRows({ mergedPrs: [], openPrs: [] }).rows, []);
  assert.deepEqual(AUTHOR_RANKS, ["merged", "open", "total"]);
});

test("authorSummary reports people, credits and PR totals", () => {
  const rows = [
    { login: "alice", merged: 2, open: 1, total: 3 },
    { login: "bob", merged: 1, open: 0, total: 1 },
  ];
  const summary = authorSummary(rows, "merged", 3, 2);
  assert.match(summary, /<strong>2<\/strong> people/);
  assert.match(summary, /<strong>3<\/strong> merged PRs/);
  // The merged ranking already counts the merged PRs; no repeated "merged in range".
  assert.doesNotMatch(summary, /merged in range/);
  assert.match(summary, /<strong>2<\/strong> open now/);
  const open = authorSummary(
    [{ login: "bob", merged: 0, open: 1, total: 1 }],
    "open",
    5,
    1
  );
  assert.match(open, /<strong>1<\/strong> open PR/);
  assert.match(open, /<strong>5<\/strong> merged in range/);
  assert.doesNotMatch(open, /open now/);
  const total = authorSummary(
    [{ login: "alice", merged: 2, open: 1, total: 3 }],
    "total",
    2,
    1
  );
  assert.match(total, /<strong>3<\/strong> merged \+ open PRs/);
  assert.match(total, /<strong>2<\/strong> merged in range/);
  assert.match(total, /<strong>1<\/strong> open now/);
  // Open snapshot unavailable: total falls back to merged and "open now" is omitted.
  const unavailableMerged = authorSummary(
    [{ login: "alice", merged: 2, open: 0, total: 2 }],
    "merged",
    2,
    0,
    false
  );
  assert.match(unavailableMerged, /<strong>2<\/strong> merged PRs/);
  assert.doesNotMatch(unavailableMerged, /open now/);
  const unavailableTotal = authorSummary(
    [{ login: "alice", merged: 2, open: 0, total: 2 }],
    "total",
    2,
    0,
    false
  );
  assert.match(unavailableTotal, /<strong>2<\/strong> merged PRs/);
  assert.doesNotMatch(unavailableTotal, /merged \+ open/);
  assert.doesNotMatch(unavailableTotal, /open now/);
});

/* --- lists ----------------------------------------------------------------- */

test("filterPrs matches all whitespace-separated tokens across PR fields", () => {
  const prs = [
    mergedPr(1001, "2026-12-20T01:00:00Z", {
      title: "[NPU] Kernel tuning",
      author: "alice",
      labels: ["npu", "documentation"],
    }),
    mergedPr(1002, "2026-12-21T01:00:00Z", {
      title: "Docs update",
      author: "bob",
      labels: ["npu"],
    }),
    openPr(2001, "2026-12-22T00:00:00Z", {
      title: "Draft NPU model",
      author: "dependabot[bot]",
      draft: true,
      labels: ["npu", "run-ci-npu-extra"],
    }),
  ];
  assert.equal(filterPrs(prs, "").length, 3);
  assert.equal(filterPrs(prs, "   ").length, 3);
  assert.deepEqual(filterPrs(prs, "kernel").map((pr) => pr.number), [1001]);
  assert.deepEqual(filterPrs(prs, "KERNEL alice").map((pr) => pr.number), [1001]);
  assert.deepEqual(filterPrs(prs, "#1002").map((pr) => pr.number), [1002]);
  assert.deepEqual(filterPrs(prs, "1002").map((pr) => pr.number), [1002]);
  assert.deepEqual(filterPrs(prs, "documentation").map((pr) => pr.number), [1001]);
  assert.deepEqual(filterPrs(prs, "run-ci-npu-extra").map((pr) => pr.number), [2001]);
  assert.deepEqual(filterPrs(prs, "draft").map((pr) => pr.number), [2001]);
  assert.deepEqual(filterPrs(prs, "bob label:npu").map((pr) => pr.number), [1002]);
  assert.deepEqual(filterPrs(prs, "nomatch"), []);
  assert.equal(prSearchText(prs[0]).includes("alice"), true);
  assert.equal(prSearchText(null), "");
});

test("paginate clamps pages and reports showing ranges", () => {
  const items = Array.from({ length: 45 }, (_, index) => index + 1);
  const page2 = paginate(items, 2, 20);
  assert.deepEqual(page2.items, items.slice(20, 40));
  assert.equal(page2.total, 45);
  assert.equal(page2.pages, 3);
  assert.equal(page2.page, 2);
  assert.equal(page2.showingFrom, 21);
  assert.equal(page2.showingTo, 40);
  assert.equal(page2.hasPrev, true);
  assert.equal(page2.hasNext, true);
  assert.equal(PAGE_SIZE, 20);

  const clampedHigh = paginate(items, 99, 20);
  assert.equal(clampedHigh.page, 3);
  assert.equal(clampedHigh.hasNext, false);
  assert.equal(clampedHigh.showingFrom, 41);
  assert.equal(clampedHigh.showingTo, 45);
  const clampedLow = paginate(items, 0, 20);
  assert.equal(clampedLow.page, 1);
  assert.equal(clampedLow.hasPrev, false);
  assert.equal(clampedLow.showingFrom, 1);
  const bad = paginate(items, undefined, 20);
  assert.equal(bad.page, 1);

  const empty = paginate([], 1, 20);
  assert.deepEqual(empty.items, []);
  assert.equal(empty.total, 0);
  assert.equal(empty.pages, 1);
  assert.equal(empty.showingFrom, 0);
  assert.equal(empty.showingTo, 0);
  assert.equal(empty.hasPrev, false);
  assert.equal(empty.hasNext, false);
});

test("pageNumbers emits first/last/current neighbours and ellipsis", () => {
  assert.deepEqual(pageNumbers(1, 1), [1]);
  assert.deepEqual(pageNumbers(1, 2), [1, 2]);
  assert.deepEqual(pageNumbers(1, 5), [1, 2, "ellipsis", 5]);
  assert.deepEqual(pageNumbers(3, 5), [1, 2, 3, 4, 5]);
  assert.deepEqual(pageNumbers(5, 10), [1, "ellipsis", 4, 5, 6, "ellipsis", 10]);
  assert.deepEqual(pageNumbers(1, 10), [1, 2, "ellipsis", 10]);
  assert.deepEqual(pageNumbers(10, 10), [1, "ellipsis", 9, 10]);
  assert.deepEqual(pageNumbers(99, 3), [1, 2, 3]);
});

/* --- HTML fragments -------------------------------------------------------- */

test("labelBadges highlights npu and escapes every label", () => {
  const html = labelBadges(["npu", '"><script>alert(1)</script>', "documentation"]);
  assert.equal(html.includes("<script>"), false);
  assert.equal(html.includes("&lt;script&gt;"), true);
  assert.match(html, /badge bg-danger[^>]*>npu</);
  assert.match(html, /badge bg-secondary[^>]*>documentation</);
  assert.equal(labelBadges([]), '<span class="text-muted">\u2014</span>');
  assert.equal(labelBadges(null), '<span class="text-muted">\u2014</span>');
});

test("sectionBadges shows Uncategorized with the pending reason and escapes it", () => {
  const trend = makeTrend({
    rules: {
      sections: {
        status: "pending",
        version: null,
        pending_reason: 'Rules pending <NQ-13> "multi-select"',
      },
    },
  });
  const html = sectionBadges(mergedPr(1, "2026-12-24T01:00:00Z"), trend);
  assert.match(html, />Uncategorized</);
  assert.equal(html.includes("<NQ-13>"), false);
  assert.match(html, /title="Rules pending &lt;NQ-13&gt; &quot;multi-select&quot;"/);
  // Configured multi-select sections render each badge with its label.
  const configured = makeTrend({
    sections: [
      { id: "kernel", label: "Kernels" },
      { id: "models", label: "Models / Day-0" },
    ],
  });
  const multi = sectionBadges(
    mergedPr(2, "2026-12-24T01:00:00Z", { sections: ["kernel", "models"] }),
    configured
  );
  assert.match(multi, />Kernels</);
  assert.match(multi, />Models \/ Day-0</);
});

test("draftBadge marks draft PRs only", () => {
  assert.match(draftBadge({ draft: true }), /Draft/);
  assert.equal(draftBadge({ draft: false }), "");
  assert.equal(draftBadge(null), "");
});
