import test from "node:test";
import assert from "node:assert/strict";

import {
  AUTHOR_COLUMNS,
  AUTHOR_SUPPORTED_RANKS,
  DAY_MS,
  DEFAULT_MERGED_WINDOW,
  DEFAULT_TREND_WINDOW,
  DISPLAY_TIMEZONE,
  MERGED_WINDOW_KEYS,
  NPU_COLOR,
  OTHER_UPSTREAM_COLOR,
  PAGE_SIZE,
  PENDING_SECTION_SLOTS,
  TREND_WINDOW_KEYS,
  addDays,
  authorSearchUrl,
  authorSummary,
  buildAuthorRows,
  buildTrendSeries,
  bucketTitle,
  dayWindow,
  eachDay,
  escapeHtml,
  formatClock,
  formatCount,
  formatDate,
  formatDateTime,
  formatDay,
  formatFixed,
  githubPullUrl,
  inSection,
  isNpuRelatedLabel,
  labelBadges,
  localDateOf,
  mergedInWindow,
  pageNumbers,
  paginate,
  parseDay,
  prSectionIds,
  rangeLabel,
  resolveWindow,
  safeUrl,
  sectionBadges,
  sectionLabel,
  sectionTiles,
  wantsWeekly,
  weekKey,
  windowTitle,
} from "../../web/static/js/npu-prs-render.js";

/* Helpers ------------------------------------------------------------------ */

function pr(number, extra = {}) {
  return {
    number,
    repo: "sgl-project/sglang",
    title: `PR ${number}`,
    author: "alice",
    url: `https://github.com/sgl-project/sglang/pull/${number}`,
    state: "merged",
    draft: false,
    created_at: "2026-12-01T00:00:00Z",
    merged_at: "2026-12-25T04:00:00Z",
    closed_at: "2026-12-25T04:00:00Z",
    labels: ["npu"],
    criteria: ["label:npu"],
    sections: [],
    ...extra,
  };
}

function coverage(from, to) {
  return eachDay(from, to).map((day, index) => [day, index]);
}

function fixtureTrend({ from = "2025-12-26", to = "2026-12-25", npu = () => 1, sections = [] } = {}) {
  const days = eachDay(from, to);
  const byDay = {};
  days.forEach((day, index) => {
    byDay[day] = npu(day, index);
  });
  return {
    start: from,
    end: to,
    days: days.length,
    covered_from: from,
    generated_at: "2026-12-25T02:51:28Z",
    sections,
    npu_prs: [],
    stats: { total: 0, by_day: byDay },
  };
}

function smallTrend(byDay, extra = {}) {
  const days = Object.keys(byDay).sort();
  return {
    start: days[0],
    end: days[days.length - 1],
    days: days.length,
    covered_from: days[0],
    sections: [],
    npu_prs: [],
    stats: { total: 0, by_day: byDay },
    ...extra,
  };
}

const SUM = (map, from, to) => eachDay(from, to).reduce((total, day) => total + (map[day] || 0), 0);

/* Constants and defaults ---------------------------------------------------- */

test("AMD window constants: chart 7d/30d/90d/1y/2y/YTD; merged list 7d/14d; 50/page", () => {
  assert.deepEqual(TREND_WINDOW_KEYS, ["7d", "30d", "90d", "1y", "2y", "ytd"]);
  assert.deepEqual(MERGED_WINDOW_KEYS, ["7d", "14d"]);
  assert.equal(DEFAULT_TREND_WINDOW, "30d");
  assert.equal(DEFAULT_MERGED_WINDOW, "14d");
  assert.equal(PAGE_SIZE, 50);
  assert.equal(DISPLAY_TIMEZONE, "Asia/Shanghai");
  assert.equal(DAY_MS, 86400000);
  assert.equal(NPU_COLOR, "#dc3545");
  assert.equal(OTHER_UPSTREAM_COLOR, "#ced4da");
  assert.deepEqual(AUTHOR_COLUMNS, ["total", "authored", "coauthored", "reviewed", "merger"]);
  assert.deepEqual(AUTHOR_SUPPORTED_RANKS, ["total", "authored"]);
  assert.equal(PENDING_SECTION_SLOTS.length, 12);
  assert.deepEqual(
    PENDING_SECTION_SLOTS.map((slot) => slot.name),
    [
      "NPI",
      "DI | Rack Scaling",
      "Performance",
      "CI/CD",
      "Kernels",
      "Comm | Parallelism",
      "Models | Day-0",
      "Quantization",
      "Speculative Decoding",
      "KV Cache | HiCache",
      "Miles | RL",
      "Diffusion",
    ]
  );
});

/* Escaping / formatting ----------------------------------------------------- */

test("escapeHtml escapes all five characters and keeps plain text", () => {
  assert.equal(escapeHtml(`<a href="x" title='y'>&</a>`), "&lt;a href=&quot;x&quot; title=&#39;y&#39;&gt;&amp;&lt;/a&gt;");
  assert.equal(escapeHtml("plain text"), "plain text");
  assert.equal(escapeHtml(null), "");
  assert.equal(escapeHtml(undefined), "");
});

test("safeUrl allows only http(s) and rejects other schemes/relative values", () => {
  assert.equal(safeUrl("https://github.com/a/b/pull/1"), "https://github.com/a/b/pull/1");
  assert.equal(safeUrl("http://example.com/x"), "http://example.com/x");
  assert.equal(safeUrl("javascript:alert(1)"), "");
  assert.equal(safeUrl("data:text/html,x"), "");
  assert.equal(safeUrl("/pull/1"), "");
  assert.equal(safeUrl(""), "");
  assert.equal(safeUrl(null), "");
});

test("githubPullUrl and authorSearchUrl build AMD-style GitHub links", () => {
  assert.equal(githubPullUrl("sgl-project/sglang", 60692), "https://github.com/sgl-project/sglang/pull/60692");
  const url = authorSearchUrl("sgl-project/sglang", "hnyls2002");
  assert.equal(
    url,
    "https://github.com/sgl-project/sglang/pulls?q=is%3Apr%20is%3Amerged%20author%3Ahnyls2002%20label%3Anpu"
  );
});

test("formatCount / formatFixed / formatDate / formatDateTime / formatClock", () => {
  assert.equal(formatCount(1547), "1,547");
  assert.equal(formatCount(0), "0");
  assert.equal(formatCount(null), "\u2014");
  assert.equal(formatCount(undefined), "\u2014");
  assert.equal(formatFixed(10.3), "10.3");
  assert.equal(formatFixed(10.34, 2), "10.34");
  assert.equal(formatFixed(null), "\u2014");

  // AMD uses YYYY/MM/DD in tables; Asia/Shanghai calendar date.
  assert.equal(formatDate("2025-12-25T16:00:00Z"), "2025/12/26");
  assert.equal(formatDate("2025-12-25T15:59:59Z"), "2025/12/25");
  assert.equal(formatDate(""), "\u2014");
  assert.equal(formatDate("not a date"), "\u2014");

  assert.equal(formatDateTime("2025-12-25T16:00:00Z"), "2025-12-26 00:00:00");
  assert.equal(formatDateTime("2026-12-25T02:51:28Z"), "2026-12-25 10:51:28");
  assert.equal(formatDateTime(""), "\u2014");

  // AMD's PR card shows GMT+8 HH:MM.
  assert.equal(formatClock("2026-12-25T02:51:28Z"), "GMT+8 10:51");
  assert.equal(formatClock(""), "\u2014");
});

test("date helpers: parseDay validation, addDays, eachDay, weekKey (Monday), localDateOf", () => {
  assert.equal(parseDay("2026-12-25"), Date.UTC(2026, 11, 25));
  assert.ok(Number.isNaN(parseDay("2026-02-30")));
  assert.ok(Number.isNaN(parseDay("2026-12-25T00:00:00Z")));
  assert.equal(formatDay(Date.UTC(2026, 11, 25)), "2026-12-25");
  assert.equal(addDays("2026-12-25", 1), "2026-12-26");
  assert.equal(addDays("2026-12-31", 1), "2027-01-01");
  assert.equal(addDays("bad", 1), null);
  assert.deepEqual(eachDay("2026-12-24", "2026-12-26"), ["2026-12-24", "2026-12-25", "2026-12-26"]);
  assert.deepEqual(eachDay("2026-12-26", "2026-12-24"), []);
  // 2026-12-21 is a Monday; 12-25 Friday and 12-27 Sunday share that week.
  assert.equal(weekKey("2026-12-21"), "2026-12-21");
  assert.equal(weekKey("2026-12-25"), "2026-12-21");
  assert.equal(weekKey("2026-12-27"), "2026-12-21");
  assert.equal(weekKey("2026-12-28"), "2026-12-28");
  assert.equal(weekKey("bad"), "");
  // Asia/Shanghai boundary: 16:00Z is midnight next day.
  assert.equal(localDateOf("2025-12-25T16:00:00Z"), "2025-12-26");
  assert.equal(localDateOf("2025-12-25T15:59:59Z"), "2025-12-25");
  assert.equal(localDateOf(""), "");
  assert.equal(localDateOf("bad"), "");
});

/* Windows ------------------------------------------------------------------- */

test("dayWindow supports AMD's trend 7d/30d/90d/1y/2y/YTD and merged-list 7d/14d", () => {
  const end = "2026-12-25";
  assert.deepEqual(dayWindow(end, "7d"), { key: "7d", label: "7d", from: "2026-12-19", to: end, days: 7, ytd: false });
  assert.deepEqual(dayWindow(end, "14d"), { key: "14d", label: "14d", from: "2026-12-12", to: end, days: 14, ytd: false });
  assert.deepEqual(dayWindow(end, "30d"), { key: "30d", label: "30d", from: "2026-11-26", to: end, days: 30, ytd: false });
  assert.deepEqual(dayWindow(end, "90d"), { key: "90d", label: "90d", from: "2026-09-27", to: end, days: 90, ytd: false });
  assert.deepEqual(dayWindow(end, "1y"), { key: "1y", label: "1y", from: "2025-12-26", to: end, days: 365, ytd: false });
  assert.deepEqual(dayWindow(end, "2y"), { key: "2y", label: "2y", from: "2024-12-26", to: end, days: 730, ytd: false });
  assert.deepEqual(dayWindow(end, "ytd"), {
    key: "ytd",
    label: "YTD",
    from: "2026-01-01",
    to: end,
    days: 359,
    ytd: true,
  });
  assert.equal(dayWindow("2026-03-01", "30d").from, "2026-01-31");
  assert.equal(dayWindow("2026-03-01", "30d").days, 30);
  assert.equal(dayWindow(end, "bogus"), null);
  assert.equal(dayWindow("bad", "30d"), null);
});

test("resolveWindow clamps to coverage, flags limited/gaps, and never fills uncovered days", () => {
  const full = fixtureTrend();
  const win30 = resolveWindow(full, "30d");
  assert.equal(win30.from, "2026-11-26");
  assert.equal(win30.to, "2026-12-25");
  assert.equal(win30.days, 30);
  assert.equal(win30.coveredDays, 30);
  assert.deepEqual(win30.gapDays, []);
  assert.equal(win30.limited, false);
  assert.equal(win30.coverageLimited, false);
  assert.equal(win30.covered_from, "2025-12-26");

  // 2y requested on 1y coverage: limited to the covered 365 days.
  const win2y = resolveWindow(full, "2y");
  assert.equal(win2y.requestedFrom, "2024-12-26");
  assert.equal(win2y.requestedDays, 730);
  assert.equal(win2y.from, "2025-12-26");
  assert.equal(win2y.to, "2026-12-25");
  assert.equal(win2y.days, 365);
  assert.equal(win2y.coveredDays, 365);
  assert.deepEqual(win2y.gapDays, []);
  assert.equal(win2y.limited, true);
  assert.equal(win2y.coverageLimited, true);

  // YTD is Jan 1 .. end (359 days in 2026) and is not clamped by a 1y window.
  const winYtd = resolveWindow(full, "ytd");
  assert.equal(winYtd.from, "2026-01-01");
  assert.equal(winYtd.days, 359);
  assert.equal(winYtd.limited, false);
  assert.equal(winYtd.ytd, true);

  // Coverage starts later: 1y request clamps to covered_from and is limited.
  const late = fixtureTrend({ from: "2026-06-01", to: "2026-12-25" });
  const winLate = resolveWindow(late, "1y");
  assert.equal(winLate.requestedFrom, "2025-12-26");
  assert.equal(winLate.from, "2026-06-01");
  assert.equal(winLate.limited, true);
  assert.equal(winLate.days, eachDay("2026-06-01", "2026-12-25").length);
  assert.deepEqual(winLate.gapDays, []);

  // A missing day inside coverage is a gap, not a zero.
  const map = full.stats.by_day;
  delete map["2026-12-10"];
  const gapped = resolveWindow(full, "30d");
  assert.deepEqual(gapped.gapDays, ["2026-12-10"]);
  assert.equal(gapped.coveredDays, 29);
  assert.equal(gapped.limited, false);
  assert.equal(gapped.coverageLimited, true);

  // No coverage at all: requested window, every day a gap, covered_from null.
  const empty = { end: "2026-12-25", covered_from: "", stats: { by_day: {} } };
  const winEmpty = resolveWindow(empty, "30d");
  assert.equal(winEmpty.from, "2026-11-26");
  assert.equal(winEmpty.days, 30);
  assert.equal(winEmpty.coveredDays, 0);
  assert.equal(winEmpty.gapDays.length, 30);
  assert.equal(winEmpty.limited, false);
  assert.equal(winEmpty.coverageLimited, true);
  assert.equal(winEmpty.covered_from, null);
  assert.equal(resolveWindow({}, "30d"), null);
  assert.equal(resolveWindow(full, "bogus"), null);
});

test("rangeLabel and windowTitle use AMD's range labels", () => {
  const full = fixtureTrend();
  assert.equal(rangeLabel(resolveWindow(full, "30d")), "30d");
  assert.equal(rangeLabel(resolveWindow(full, "14d")), "14d");
  assert.equal(rangeLabel(resolveWindow(full, "ytd")), "YTD");
  assert.equal(rangeLabel(null), "");
  assert.equal(windowTitle(resolveWindow(full, "30d")), "Last 30 days (2026-11-26 \u2192 2026-12-25 Asia/Shanghai)");
  assert.equal(windowTitle(resolveWindow(full, "ytd")), "Year to date, 359 days (2026-01-01 \u2192 2026-12-25 Asia/Shanghai)");
  assert.equal(windowTitle(null), "");
});

/* Sections ------------------------------------------------------------------ */

test("sections: inSection/sectionLabel mirror AMD's all/none ids and keep pending rules honest", () => {
  const trend = { sections: [{ id: "perf", label: "Performance" }] };
  const unassigned = pr(1, { sections: [] });
  const perf = pr(2, { sections: [{ id: "perf", topic: "Perf" }] });
  const unknown = pr(3, { sections: [{ id: "old", topic: "Old" }] });

  assert.equal(inSection(unassigned, "all"), true);
  assert.equal(inSection(perf, "all"), true);
  assert.equal(inSection(unassigned, "none"), true);
  assert.equal(inSection(unassigned, "uncategorized"), true);
  assert.equal(inSection(perf, "none"), false);
  assert.equal(inSection(perf, "perf"), true);
  assert.equal(inSection(unassigned, "perf"), false);
  assert.equal(inSection(unknown, "perf"), false);

  assert.deepEqual(prSectionIds(unassigned), []);
  assert.deepEqual(prSectionIds(perf), ["perf"]);
  assert.deepEqual(prSectionIds(pr(4, { sections: ["comm"] })), ["comm"]);
  assert.deepEqual(prSectionIds(null), []);

  assert.equal(sectionLabel(trend, "all"), "NPU");
  assert.equal(sectionLabel(trend, "none"), "unassigned");
  assert.equal(sectionLabel(trend, "uncategorized"), "unassigned");
  assert.equal(sectionLabel(trend, "perf"), "Performance");
  assert.equal(sectionLabel(trend, "missing"), "missing");
  assert.equal(sectionLabel(null, "all"), "NPU");
  assert.equal(sectionLabel(null, "none"), "unassigned");
});

test("sectionTiles returns AMD's 14 slots: All, 12 pending section slots, Unassigned", () => {
  const merged = [
    pr(1, { merged_at: "2026-12-25T04:00:00Z", sections: [] }),
    pr(2, { merged_at: "2026-12-24T04:00:00Z", sections: [] }),
    pr(3, { merged_at: "2026-12-18T04:00:00Z", sections: [] }), // outside 7d (12-19..12-25), inside 14d
    pr(4, { merged_at: "2026-12-01T04:00:00Z", sections: [] }), // outside 14d
  ];
  const trend = fixtureTrend({ npu: () => 0 });
  trend.npu_prs = merged;
  const open = {
    available: true,
    open_prs: [
      { number: 10, sections: [] },
      { number: 11, sections: [] },
    ],
  };
  const win14 = resolveWindow(trend, "14d");
  const tiles = sectionTiles(trend, win14, open, "all", { mergedKnown: true, openKnown: true });
  assert.equal(tiles.length, 14);
  assert.equal(tiles[0].name, "All NPU PRs");
  assert.equal(tiles[0].merged, 3);
  assert.equal(tiles[0].open, 2);
  assert.equal(tiles[0].active, true);
  assert.equal(tiles[0].link, true);
  assert.equal(tiles[0].pending, false);

  const pending = tiles.slice(1, 13);
  assert.equal(pending.length, 12);
  for (const [index, tile] of pending.entries()) {
    assert.equal(tile.name, PENDING_SECTION_SLOTS[index].name);
    assert.equal(tile.pending, true);
    assert.equal(tile.link, false);
    assert.equal(tile.merged, null, "pending slots never carry counts");
    assert.equal(tile.open, null, "pending slots never carry counts");
    assert.equal(tile.active, false);
    assert.match(tile.note, /pending/i);
    assert.match(tile.tooltip, /P-05/);
    assert.match(tile.tooltip, /placeholder/i);
  }
  const unassigned = tiles[13];
  assert.equal(unassigned.name, "Unassigned");
  assert.equal(unassigned.id, "none");
  assert.equal(unassigned.merged, 3);
  assert.equal(unassigned.open, 2);
  assert.equal(unassigned.pending, false);
  assert.equal(unassigned.link, true);
  assert.equal(unassigned.active, false);
  assert.match(unassigned.note, /P-05/);

  // 7d merged window: Dec 20 and Dec 1 drop out.
  const tiles7 = sectionTiles(trend, resolveWindow(trend, "7d"), open, "none", {
    mergedKnown: true,
    openKnown: true,
  });
  assert.equal(tiles7[0].merged, 2);
  assert.equal(tiles7[13].merged, 2);
  assert.equal(tiles7[13].active, true);
  assert.equal(tiles7[0].active, false);

  // Unknown/loading sources: counts are null (the page renders … or —), never 0.
  const loading = sectionTiles(null, null, null, "all", { mergedKnown: false, openKnown: false });
  assert.equal(loading.length, 14);
  assert.equal(loading[0].merged, null);
  assert.equal(loading[0].open, null);
  assert.equal(loading[13].merged, null);
  assert.equal(loading[0].active, true);
  const mergedOnly = sectionTiles(trend, win14, null, "all", { mergedKnown: true, openKnown: false });
  assert.equal(mergedOnly[0].merged, 3);
  assert.equal(mergedOnly[0].open, null);
});

test("sectionTiles only counts configured sections when rules exist; pending slots stay count-free", () => {
  const trend = fixtureTrend({
    npu: () => 0,
    sections: [{ id: "perf", label: "Performance" }],
  });
  trend.npu_prs = [
    pr(1, { merged_at: "2026-12-25T04:00:00Z", sections: [{ id: "perf", topic: "Perf" }] }),
    pr(2, { merged_at: "2026-12-24T04:00:00Z", sections: [] }),
  ];
  const tiles = sectionTiles(trend, resolveWindow(trend, "14d"), null, "all", {
    mergedKnown: true,
    openKnown: false,
  });
  const perfSlot = tiles.find((tile) => tile.id === "perf");
  assert.equal(perfSlot.pending, true);
  assert.equal(perfSlot.merged, null);
  assert.equal(tiles[0].merged, 2, "All still counts every PR");
  assert.equal(tiles[13].merged, 1, "Unassigned excludes the configured section");
});

/* Labels and row section badges --------------------------------------------- */

test("isNpuRelatedLabel / labelBadges: NPU/Ascend labels red, others grey, never unescaped", () => {
  assert.equal(isNpuRelatedLabel("npu"), true);
  assert.equal(isNpuRelatedLabel("NPU"), true);
  assert.equal(isNpuRelatedLabel("run-ci-npu-extra"), true);
  assert.equal(isNpuRelatedLabel("Ascend-950"), true);
  assert.equal(isNpuRelatedLabel("documentation"), false);
  assert.equal(isNpuRelatedLabel("amd"), false);
  assert.equal(isNpuRelatedLabel("rocm"), false);

  const html = labelBadges(["npu", "run-ci-npu-extra", "documentation"]);
  assert.match(html, /bg-danger[^>]*>npu</);
  assert.match(html, /bg-danger[^>]*>run-ci-npu-extra</);
  assert.match(html, /bg-secondary[^>]*>documentation</);
  assert.equal(labelBadges([]), '<span class="text-muted">\u2014</span>');
  assert.match(labelBadges(["<script>"]), /&lt;script&gt;/);
  assert.doesNotMatch(labelBadges(["<script>"]), /<script>/);
});

test("sectionBadges: unassigned PRs show the pending Unassigned slot; configured sections show labels", () => {
  const unassigned = sectionBadges(pr(1, { sections: [] }), { sections: [] });
  assert.match(unassigned, />Unassigned</);
  assert.match(unassigned, /Section rules pending \(P-05\/NQ-13\)/);
  assert.doesNotMatch(unassigned, />-</);

  const trend = { sections: [{ id: "perf", label: "Performance" }] };
  const configured = sectionBadges(pr(2, { sections: [{ id: "perf" }] }), trend);
  assert.match(configured, />Performance</);
  assert.doesNotMatch(configured, />Unassigned</);

  const unknown = sectionBadges(pr(3, { sections: [{ id: "mystery" }] }), trend);
  assert.match(unknown, />mystery</);
  assert.equal(sectionBadges(null, null).includes("Unassigned"), true);
});

/* Trend series --------------------------------------------------------------- */

test("mergedInWindow uses Asia/Shanghai merged dates and excludes invalid rows", () => {
  const list = [
    pr(1, { merged_at: "2025-12-25T16:00:00Z" }), // 2025-12-26 local
    pr(2, { merged_at: "2025-12-25T15:59:59Z" }), // 2025-12-25 local
    pr(3, { merged_at: null }),
    pr(4, { merged_at: "bad" }),
    null,
  ];
  assert.deepEqual(
    mergedInWindow(list, "2025-12-26", "2025-12-26").map((item) => item.number),
    [1]
  );
  assert.deepEqual(
    mergedInWindow(list, "2025-12-25", "2025-12-25").map((item) => item.number),
    [2]
  );
  assert.deepEqual(mergedInWindow(list, "", "2026-01-01"), []);
  assert.deepEqual(mergedInWindow(null, "2026-01-01", "2026-01-02"), []);
});

test("buildTrendSeries stacks NPU on Other upstream, sums only covered days, and keeps gaps null", () => {
  const byDay = {
    "2026-12-19": 2,
    "2026-12-20": 0,
    "2026-12-21": 4,
    "2026-12-22": 1,
    "2026-12-23": 0,
    "2026-12-24": 3,
    "2026-12-25": 5,
  };
  const upByDay = Object.fromEntries(eachDay("2026-12-19", "2026-12-25").map((day) => [day, 10]));
  const trend = smallTrend(byDay);
  const upstream = { by_day: upByDay };
  const window = resolveWindow(trend, "7d");
  assert.deepEqual(window.gapDays, []);

  const series = buildTrendSeries({ trend, upstream, window, weekly: false });
  assert.deepEqual(series.labels, ["12-19", "12-20", "12-21", "12-22", "12-23", "12-24", "12-25"]);
  assert.deepEqual(series.npu, [2, 0, 4, 1, 0, 3, 5]);
  assert.deepEqual(series.other, [8, 10, 6, 9, 10, 7, 5]);
  assert.deepEqual(series.upstream, [10, 10, 10, 10, 10, 10, 10]);
  assert.equal(series.hasUpstream, true);
  assert.equal(series.weekly, false);
  assert.equal(series.totals.npu, 15);
  assert.equal(series.totals.upstream, 70);
  assert.equal(series.totals.npuBoth, 15);
  assert.equal(series.totals.upBoth, 70);
  assert.equal(series.totals.npuDays, 7);
  assert.equal(series.totals.upDays, 7);
  assert.equal(series.totals.bothDays, 7);
  assert.equal(series.totals.ratioPct, (100 * 15) / 70);

  // Weekly buckets: Monday 12-14 holds 12-19/20; Monday 12-21 holds 12-21..25.
  const weekly = buildTrendSeries({ trend, upstream, window, weekly: true });
  assert.deepEqual(weekly.labels, ["12-14", "12-21"]);
  assert.deepEqual(weekly.buckets.map((bucket) => [bucket.key, bucket.n, bucket.npu, bucket.upstream, bucket.other]), [
    ["2026-12-14", 2, 2, 20, 18],
    ["2026-12-21", 5, 13, 50, 37],
  ]);
  assert.equal(weekly.totals.npu, 15);
  assert.equal(weekly.totals.upstream, 70);
  assert.equal(weekly.dense, false);
  assert.equal(weekly.useFullKey, false);
});

test("buildTrendSeries gap and missing-upstream handling: nulls are never zero-filled", () => {
  // 12-20 missing from NPU coverage, 12-22 missing from upstream coverage;
  // the window still ends at 2026-12-25 with coverage from 2026-12-19.
  const trend = smallTrend(
    { "2026-12-19": 2, "2026-12-21": 4, "2026-12-22": 1 },
    { end: "2026-12-25", covered_from: "2026-12-19", days: 7 }
  );
  const upstream = { by_day: { "2026-12-19": 10, "2026-12-20": 10, "2026-12-21": 10 } };
  const window = resolveWindow(trend, "7d");
  assert.deepEqual(window.gapDays, ["2026-12-20", "2026-12-23", "2026-12-24", "2026-12-25"]);

  const series = buildTrendSeries({ trend, upstream, window, weekly: false });
  assert.deepEqual(series.npu, [2, null, 4, 1, null, null, null]);
  assert.deepEqual(series.upstream, [10, 10, 10, null, null, null, null]);
  assert.deepEqual(series.other, [8, null, 6, null, null, null, null]);
  assert.equal(series.totals.npu, 7);
  assert.equal(series.totals.upstream, 30);
  assert.equal(series.totals.npuDays, 3);
  assert.equal(series.totals.upDays, 3);
  assert.equal(series.totals.bothDays, 2);
  assert.equal(series.totals.npuBoth, 6);
  assert.equal(series.totals.upBoth, 20);
  assert.equal(series.totals.ratioPct, 30);

  // Upstream file with no covered days at all: hasUpstream false, NPU only.
  for (const bad of [null, undefined, { by_day: {} }, { by_day: [] }, { by_day: "x" }]) {
    const npuOnly = buildTrendSeries({ trend, upstream: bad, window, weekly: false });
    assert.equal(npuOnly.hasUpstream, false);
    assert.deepEqual(npuOnly.other, [null, null, null, null, null, null, null]);
    assert.deepEqual(npuOnly.npu, [2, null, 4, 1, null, null, null]);
    assert.equal(npuOnly.totals.ratioPct, null);
  }

  // Weekly bucket with no NPU days gets null, not 0.
  const sparse = smallTrend({ "2026-12-19": 1, "2026-12-21": 2 });
  const weekly = buildTrendSeries({ trend: sparse, upstream: null, window: resolveWindow(sparse, "7d"), weekly: true });
  assert.deepEqual(weekly.buckets.map((bucket) => bucket.npu), [1, 2]);
  // Coverage starts 12-15 but the only covered NPU day is 12-21: the first
  // weekly bucket (12-15..12-20) has no NPU data and must be null, not 0.
  const sparse2 = smallTrend(
    { "2026-12-21": 2 },
    { end: "2026-12-21", covered_from: "2026-12-15", days: 7 }
  );
  const weekly2 = buildTrendSeries({ trend: sparse2, upstream: null, window: resolveWindow(sparse2, "7d"), weekly: true });
  assert.deepEqual(weekly2.buckets.map((bucket) => bucket.key), ["2026-12-14", "2026-12-21"]);
  assert.equal(weekly2.buckets[0].npu, null);
  assert.equal(weekly2.buckets[1].npu, 2);
});

test("buildTrendSeries weekly 1y uses full date labels and sums to the covered total", () => {
  const trend = fixtureTrend({ npu: () => 2 });
  const window = resolveWindow(trend, "1y");
  const series = buildTrendSeries({ trend, upstream: null, window, weekly: true });
  assert.equal(series.weekly, true);
  assert.equal(series.dense, false); // ~53 weekly buckets: AMD's density threshold is >90 bars
  assert.equal(series.useFullKey, true);
  assert.equal(series.labels[0], "2025-12-22"); // Monday of 2025-12-26 (Friday)
  assert.equal(series.labels[series.labels.length - 1], "2026-12-21");
  assert.equal(series.buckets[0].n, 3); // 12-26, 12-27, 12-28 (week 12-22)
  assert.equal(series.buckets[0].npu, 6);
  assert.equal(series.totals.npu, 730);
  assert.equal(series.totals.npuDays, 365);
  assert.equal(series.hasUpstream, false);

  // 90d at a narrow width: weekly buckets, dashed gap; 30d: daily.
  const win90 = resolveWindow(trend, "90d");
  const s90 = buildTrendSeries({ trend, upstream: null, window: win90, weekly: false });
  assert.equal(s90.dense, false);
  assert.equal(s90.useFullKey, false);
  assert.equal(s90.labels.length, 90);
  assert.equal(s90.buckets[0].n, 1);
});

test("wantsWeekly switches to weekly buckets when the range is too wide for the chart", () => {
  const trend = fixtureTrend();
  const w = (key) => resolveWindow(trend, key);
  assert.equal(wantsWeekly(w("7d"), 800), false);
  assert.equal(wantsWeekly(w("30d"), 800), false);
  assert.equal(wantsWeekly(w("30d"), 500), false);
  assert.equal(wantsWeekly(w("90d"), 800), false);
  assert.equal(wantsWeekly(w("90d"), 400), true);
  assert.equal(wantsWeekly(w("90d"), 320), true);
  assert.equal(wantsWeekly(w("1y"), 800), true);
  assert.equal(wantsWeekly(w("2y"), 800), true);
  assert.equal(wantsWeekly(null, 800), false);
  assert.equal(wantsWeekly(w("30d"), 0), false);
});

test("bucketTitle matches AMD's day/week/partial/today wording", () => {
  const window = { from: "2026-12-19", to: "2026-12-25", days: 7 };
  assert.equal(
    bucketTitle({ n: 1, key: "2026-12-24", first: "2026-12-24", last: "2026-12-24" }, window),
    "2026-12-24 Asia/Shanghai"
  );
  assert.equal(
    bucketTitle({ n: 1, key: "2026-12-25", first: "2026-12-25", last: "2026-12-25" }, window),
    "2026-12-25 (today, so far)"
  );
  assert.equal(
    bucketTitle({ n: 7, key: "2026-12-14", first: "2026-12-14", last: "2026-12-20" }, window),
    "Week of 2026-12-14"
  );
  assert.equal(
    bucketTitle({ n: 5, key: "2026-12-07", first: "2026-12-07", last: "2026-12-11" }, window),
    "Week of 2026-12-07 (5 of its days in range)"
  );
  assert.equal(
    bucketTitle({ n: 5, key: "2026-12-21", first: "2026-12-21", last: "2026-12-25" }, window),
    "Week of 2026-12-21 (this week, so far)"
  );
  assert.equal(bucketTitle(null, window), "");
});

/* Authors ------------------------------------------------------------------- */

test("buildAuthorRows mirrors AMD columns: Total = authored, roles null, case-insensitive logins", () => {
  const prs = [
    { number: 1, author: "Alice", merged_at: "2026-12-25T04:00:00Z" },
    { number: 2, author: "alice", merged_at: "2026-12-24T04:00:00Z" },
    { number: 3, author: "Bob", merged_at: "2026-12-23T04:00:00Z" },
    { number: 4, author: "Cara", merged_at: "2026-12-22T04:00:00Z" },
    { number: 5, author: "Bob", merged_at: "2026-12-21T04:00:00Z" },
  ];
  const { rows, rank } = buildAuthorRows({ mergedPrs: prs, rank: "total" });
  assert.equal(rank, "total");
  assert.deepEqual(rows.map((row) => [row.login, row.authored, row.total]), [
    ["Alice", 2, 2],
    ["Bob", 2, 2],
    ["Cara", 1, 1],
  ]);
  assert.deepEqual(rows[0].logins, ["Alice", "alice"]);
  for (const row of rows) {
    assert.equal(row.coauthored, null, "co-author role is not collected");
    assert.equal(row.reviewed, null, "reviewer role is not collected");
    assert.equal(row.merger, null, "merged-by role is not collected");
    assert.equal(row.total, row.authored);
    assert.equal(row.mergedPrs.length, row.authored);
  }
  assert.equal(rows.reduce((sum, row) => sum + row.authored, 0), prs.length);

  // Author ranking gives the same order and counts; Total is the default.
  const authored = buildAuthorRows({ mergedPrs: prs, rank: "authored" });
  assert.equal(authored.rank, "authored");
  assert.deepEqual(authored.rows.map((row) => row.login), ["Alice", "Bob", "Cara"]);
  // Unavailable roles are not rankable; fall back to Total.
  for (const unavailable of ["coauthored", "reviewed", "merger", "bogus"]) {
    const fallback = buildAuthorRows({ mergedPrs: prs, rank: unavailable });
    assert.equal(fallback.rank, "total");
    assert.deepEqual(fallback.rows.map((row) => row.login), ["Alice", "Bob", "Cara"]);
  }
  assert.deepEqual(buildAuthorRows({ mergedPrs: [], rank: "total" }).rows, []);
  assert.deepEqual(buildAuthorRows({ mergedPrs: null }).rows, []);
});

test("authorSummary uses AMD's shape with authored counts only", () => {
  const rows = [
    { authored: 23, total: 23 },
    { authored: 22, total: 22 },
    { authored: 1234, total: 1234 },
  ];
  assert.equal(authorSummary(rows, "total", 1279), "<strong>3</strong> people &middot; <strong>1,279</strong> authored merged PRs");
  assert.equal(authorSummary(rows, "authored", 1279), "<strong>3</strong> people &middot; <strong>1,279</strong> authored merged PRs");
  assert.equal(authorSummary([], "total", 0), "<strong>0</strong> people &middot; <strong>0</strong> authored merged PRs");
  // Unsupported ranks fall back to Total.
  assert.match(authorSummary(rows, "reviewed", 1279), /1,279/);
});

/* Pagination ---------------------------------------------------------------- */

test("paginate defaults to AMD's 50 per page and clamps pages", () => {
  const items = Array.from({ length: 134 }, (_, index) => index + 1);
  const first = paginate(items, 1);
  assert.equal(first.pageSize, 50);
  assert.equal(first.pages, 3);
  assert.equal(first.items.length, 50);
  assert.deepEqual([first.showingFrom, first.showingTo], [1, 50]);
  assert.equal(first.hasPrev, false);
  assert.equal(first.hasNext, true);
  const third = paginate(items, 3);
  assert.equal(third.items.length, 34);
  assert.deepEqual([third.showingFrom, third.showingTo], [101, 134]);
  assert.equal(third.hasPrev, true);
  assert.equal(third.hasNext, false);
  // Out-of-range pages clamp.
  assert.equal(paginate(items, 99).page, 3);
  assert.equal(paginate(items, 0).page, 1);
  assert.equal(paginate(items, "x").page, 1);
  // 50 or fewer -> one page, no pagination.
  const small = paginate(Array.from({ length: 50 }, (_, i) => i), 1);
  assert.equal(small.pages, 1);
  assert.equal(small.hasNext, false);
  assert.equal(small.showingTo, 50);
  // Empty list.
  const empty = paginate([], 1);
  assert.equal(empty.total, 0);
  assert.equal(empty.pages, 1);
  assert.deepEqual([empty.showingFrom, empty.showingTo], [0, 0]);
  assert.deepEqual(empty.items, []);
  // Custom page size.
  assert.equal(paginate(items, 2, 10).items[0], 11);
  assert.equal(paginate(items, 2, 0).pageSize, 50);
});

test("pageNumbers matches AMD's first/current±1/last/ellipsis layout", () => {
  assert.deepEqual(pageNumbers(1, 1), [1]);
  assert.deepEqual(pageNumbers(1, 2), [1, 2]);
  assert.deepEqual(pageNumbers(1, 3), [1, 2, 3]);
  assert.deepEqual(pageNumbers(5, 10), [1, "ellipsis", 4, 5, 6, "ellipsis", 10]);
  assert.deepEqual(pageNumbers(1, 13), [1, 2, "ellipsis", 13]);
  assert.deepEqual(pageNumbers(13, 13), [1, "ellipsis", 12, 13]);
  assert.deepEqual(pageNumbers(2, 4), [1, 2, 3, 4]);
  assert.deepEqual(pageNumbers(3, 5), [1, 2, 3, 4, 5]);
  assert.deepEqual(pageNumbers(99, 3), [1, 2, 3]);
  assert.deepEqual(pageNumbers(0, 0), [1]);
});
