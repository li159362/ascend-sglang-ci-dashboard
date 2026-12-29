import test from "node:test";
import assert from "node:assert/strict";

import {
  SUMMARY_SOURCES,
  SUMMARY_WINDOW_DAYS,
  WF_ORDER,
  escapeHtml,
  passRateLevel,
  renderCoverage,
  renderDay0,
  renderNightly,
  renderNpuPrs,
  summarizeLatest,
  testsOf,
  workflowRows,
} from "../../web/static/js/summary-render.js";

/* --- fixtures (shaped like the published snapshots) ------------------------ */

function coverageFixture(overrides = {}) {
  return {
    generated_at: "2026-12-26T09:16:07Z",
    degraded: false,
    warnings: [],
    rules: {
      headline: { status: "configured", version: 1 },
      excluded: { status: "pending", version: null },
      tiers: { status: "pending", version: 1 },
    },
    summary: {
      npu_registered_files: 300,
      npu_registered_registrations: 354,
      npu_enabled_files: 275,
      npu_enabled_registrations: 329,
      npu_disabled_files: 21,
      npu_disabled_registrations: 21,
      cuda_registered_files: 2062,
      cuda_registered_registrations: 2210,
      cuda_enabled_files: 2039,
      cuda_enabled_registrations: 2187,
      cuda_disabled_files: 23,
      cuda_disabled_registrations: 23,
      npu_excluded_files: null,
      npu_excluded_registrations: null,
      npu_gap_files: null,
      npu_gap_registrations: null,
      npu_comparable_enabled_files: 1,
      npu_only_enabled_files: 274,
      headline_metric: "enabled",
      headline_unit: "files",
      headline_pct: 0.05,
    },
    backend_summary: {
      CUDA: { total: 2210, enabled: 2187, disabled: 23, per_commit: 2012, nightly: 175 },
      NPU: { total: 354, enabled: 333, disabled: 21, per_commit: 129, nightly: 204 },
      AMD: { total: 1378, enabled: 1300, disabled: 78, per_commit: 1189, nightly: 111 },
      CPU: { total: 1485, enabled: 1479, disabled: 6, per_commit: 1468, nightly: 11 },
      XPU: { total: 130, enabled: 127, disabled: 3, per_commit: 80, nightly: 47 },
      MUSA: { total: 7, enabled: 7, disabled: 0, per_commit: 4, nightly: 3 },
      MLX: { total: 30, enabled: 30, disabled: 0, per_commit: 30, nightly: 0 },
      MPS: { total: 6, enabled: 6, disabled: 0, per_commit: 6, nightly: 0 },
      PPU: { total: 29, enabled: 29, disabled: 0, per_commit: 27, nightly: 2 },
      MLU: { total: 24, enabled: 24, disabled: 0, per_commit: 23, nightly: 1 },
    },
    tiers: {
      cuda: {
        core: { enabled_files: 556, enabled_registrations: 597 },
        extra: { enabled_files: 282, enabled_registrations: 284 },
        kernel: { enabled_files: 709, enabled_registrations: 814 },
      },
      npu: null,
      npu_status: "pending",
      npu_pending_reason: "NQ-19: NPU tier mapping pending business confirmation",
    },
    ...overrides,
  };
}

function nightlyBlock(overrides = {}) {
  return {
    run_count: 1,
    ongoing: false,
    has_ongoing: false,
    jobs_passed: 28,
    jobs_failed: 5,
    jobs_skipped: 2,
    jobs_total: 35,
    tests_passed: 0,
    tests_total: 0,
    tests_known_jobs: 0,
    tests_unknown_jobs: 31,
    runs: [
      {
        run_id: 51377200404,
        event: "schedule",
        status: "completed",
        conclusion: "failure",
        created_at: "2026-12-23T16:06:38Z",
        html_url: "https://github.com/sgl-project/sglang/actions/runs/51377200404",
        jobs: [
          { name: "nightly-test-1-npu-a3 / case", suite: "nightly-test-1-npu-a3", conclusion: "failure" },
          { name: "multi-node-poc / case", suite: "multi-node-poc", conclusion: "failure" },
          { name: "multi-node-mix-poc / case1", suite: "multi-node-mix-poc", conclusion: "failure" },
          { name: "multi-node-mix-poc / case2", suite: "multi-node-mix-poc", conclusion: "failure" },
          { name: "check-all-jobs", suite: "check-all-jobs", conclusion: "failure" },
        ],
      },
    ],
    ...overrides,
  };
}

function nightlyFixture() {
  const days = [];
  for (let day = 18; day <= 24; day += 1) {
    const last = day === 24;
    days.push({
      date: `2026-12-${day}`,
      timezone: "Asia/Shanghai",
      workflows: {
        npu_nightly: nightlyBlock(
          last
            ? {
                tests_passed: 59,
                tests_total: 60,
                tests_known_jobs: 6,
                tests_unknown_jobs: 25,
              }
            : {}
        ),
        npu_nightly_pr: {
          run_count: 2,
          ongoing: false,
          jobs_passed: 44,
          jobs_failed: 4,
          jobs_skipped: 6,
          jobs_total: 54,
          tests_passed: last ? 104 : 0,
          tests_total: last ? 104 : 0,
          tests_known_jobs: last ? 5 : 0,
          tests_unknown_jobs: last ? 33 : 38,
          runs: [
            {
              run_id: 51542955395,
              event: "schedule",
              status: "completed",
              conclusion: "failure",
              created_at: "2026-12-24T08:11:43Z",
              html_url: "https://github.com/sgl-project/sglang/actions/runs/51542955395",
              jobs: [
                { name: "extra-b-test-2-npu-a3 / case", suite: "extra-b-test-2-npu-a3", conclusion: "failure" },
                { name: "extra-b-test-4-npu-a3 / case", suite: "extra-b-test-4-npu-a3", conclusion: "failure" },
                { name: "extra-c-test-npu / case", suite: "extra-c-test-npu", conclusion: "failure" },
                { name: "check-all-jobs", suite: "check-all-jobs", conclusion: "failure" },
              ],
            },
            {
              run_id: 51427093950,
              event: "schedule",
              status: "completed",
              conclusion: "success",
              created_at: "2026-12-23T20:08:59Z",
              html_url: "https://github.com/sgl-project/sglang/actions/runs/51427093950",
            },
          ],
        },
        npu_image: {
          run_count: last ? 0 : 1,
          ongoing: false,
          jobs_passed: last ? 0 : 6,
          jobs_failed: 0,
          jobs_skipped: 0,
          jobs_total: last ? 0 : 6,
          tests_passed: null,
          tests_total: null,
          tests_known_jobs: null,
          tests_unknown_jobs: null,
          runs: last
            ? []
            : [
                {
                  run_id: 51352399681,
                  event: "schedule",
                  status: "completed",
                  conclusion: "success",
                  created_at: "2026-12-23T14:10:24Z",
                  html_url: "https://github.com/sgl-project/sglang/actions/runs/51352399681",
                },
              ],
        },
      },
    });
  }
  return {
    generated_at: "2026-12-24T09:09:09Z",
    degraded: true,
    warnings: [
      {
        code: "LOG_FETCH_CAPPED",
        source: "npu_nightly",
        message: "Log fetching was capped at 6 job(s) per line for 'npu_nightly': ...",
      },
      {
        code: "LOG_FETCH_FAILED",
        source: "npu_nightly_pr",
        message: "Failed to fetch log for job 159296283838 on line 'npu_nightly_pr': ...",
      },
    ],
    workflows: {
      npu_nightly: { label: "Nightly Test (NPU)", kind: "test" },
      npu_nightly_pr: { label: "Nightly PR Test (NPU)", kind: "test" },
      npu_image: { label: "Release Docker Images Nightly (NPU)", kind: "image_build" },
    },
    health: { summary: {}, daily: days },
  };
}

function live1229Fixture() {
  const block = (overrides) => ({
    run_count: 1,
    ongoing: false,
    jobs_passed: 0,
    jobs_failed: 0,
    jobs_skipped: 0,
    jobs_total: 0,
    tests_passed: 0,
    tests_total: 0,
    tests_known_jobs: 0,
    tests_unknown_jobs: 0,
    runs: [],
    ...overrides,
  });
  const days = [];
  for (let day = 23; day <= 28; day += 1) {
    days.push({
      date: `2026-12-${day}`,
      timezone: "Asia/Shanghai",
      workflows: {
        npu_nightly: block({
          jobs_passed: 27,
          jobs_failed: 6,
          jobs_skipped: 2,
          jobs_total: 35,
          runs: [
            {
              run_id: 52000000000 + day,
              event: "schedule",
              status: "completed",
              conclusion: "failure",
              created_at: `2026-12-${day - 1}T16:05:00Z`,
              html_url: `https://github.com/sgl-project/sglang/actions/runs/5200000000${day}`,
            },
          ],
        }),
        npu_nightly_pr: block({
          run_count: 2,
          jobs_passed: 48,
          jobs_failed: 0,
          jobs_skipped: 6,
          jobs_total: 54,
          runs: [
            {
              run_id: 53000000000 + day,
              event: "schedule",
              status: "completed",
              conclusion: "success",
              created_at: `2026-12-${day}T08:10:00Z`,
              html_url: `https://github.com/sgl-project/sglang/actions/runs/5300000000${day}`,
            },
            {
              run_id: 54000000000 + day,
              event: "schedule",
              status: "completed",
              conclusion: "success",
              created_at: `2026-12-${day - 1}T20:10:00Z`,
              html_url: `https://github.com/sgl-project/sglang/actions/runs/5400000000${day}`,
            },
          ],
        }),
        npu_image: block({
          jobs_passed: 6,
          jobs_total: 6,
          runs: [
            {
              run_id: 55000000000 + day,
              event: "schedule",
              status: "completed",
              conclusion: "success",
              created_at: `2026-12-${day}T14:10:00Z`,
              html_url: `https://github.com/sgl-project/sglang/actions/runs/5500000000${day}`,
            },
          ],
        }),
      },
    });
  }
  // 2026-12-29: real live shape — Nightly Test failed with 6 failed jobs while
  // its 69 parsed tests all passed; Nightly PR Test passed; image run pending.
  days.push({
    date: "2026-12-29",
    timezone: "Asia/Shanghai",
    workflows: {
      npu_nightly: block({
        jobs_passed: 27,
        jobs_failed: 6,
        jobs_skipped: 2,
        jobs_total: 35,
        tests_passed: 69,
        tests_total: 69,
        tests_known_jobs: 6,
        tests_unknown_jobs: 25,
        runs: [
          {
            run_id: 52332886488,
            event: "schedule",
            status: "completed",
            conclusion: "failure",
            created_at: "2026-12-28T16:06:03Z",
            html_url: "https://github.com/sgl-project/sglang/actions/runs/52332886488",
            jobs: [
              { name: "multi-node-poc / case1", suite: "multi-node-poc", conclusion: "failure" },
              {
                name: "multi-node-poc-accuracy-odd-day / case2",
                suite: "multi-node-poc-accuracy-odd-day",
                conclusion: "failure",
              },
              { name: "multi-node-mix-poc / case3", suite: "multi-node-mix-poc", conclusion: "failure" },
              { name: "multi-node-mix-poc / case4", suite: "multi-node-mix-poc", conclusion: "failure" },
              {
                name: "multi-node-poc-hicache / case5",
                suite: "multi-node-poc-hicache",
                conclusion: "failure",
              },
              { name: "check-all-jobs", suite: "check-all-jobs", conclusion: "failure" },
              { name: "nightly-test-1-npu-a3 / case", suite: "nightly-test-1-npu-a3", conclusion: "success" },
            ],
          },
        ],
      }),
      npu_nightly_pr: block({
        run_count: 2,
        jobs_passed: 48,
        jobs_failed: 0,
        jobs_skipped: 6,
        jobs_total: 54,
        tests_passed: 115,
        tests_total: 115,
        tests_known_jobs: 6,
        tests_unknown_jobs: 32,
        runs: [
          {
            run_id: 52479327093,
            event: "schedule",
            status: "completed",
            conclusion: "success",
            created_at: "2026-12-29T08:12:02Z",
            html_url: "https://github.com/sgl-project/sglang/actions/runs/52479327093",
          },
          {
            run_id: 52375616178,
            event: "schedule",
            status: "completed",
            conclusion: "success",
            created_at: "2026-12-28T20:07:55Z",
            html_url: "https://github.com/sgl-project/sglang/actions/runs/52375616178",
          },
        ],
      }),
      npu_image: block({
        run_count: 0,
        tests_passed: null,
        tests_total: null,
        tests_known_jobs: null,
        tests_unknown_jobs: null,
      }),
    },
  });
  return {
    generated_at: "2026-12-29T11:42:18Z",
    degraded: true,
    warnings: [
      {
        code: "LOG_FETCH_CAPPED",
        source: "npu_nightly",
        message: "Log fetching was capped at 6 job(s) per line for 'npu_nightly': ...",
      },
      {
        code: "LOG_FETCH_CAPPED",
        source: "npu_nightly_pr",
        message: "Log fetching was capped at 6 job(s) per line for 'npu_nightly_pr': ...",
      },
    ],
    workflows: {
      npu_nightly: { label: "Nightly Test (NPU)", kind: "test" },
      npu_nightly_pr: { label: "Nightly PR Test (NPU)", kind: "test" },
      npu_image: { label: "Release Docker Images Nightly (NPU)", kind: "image_build" },
    },
    health: { summary: {}, daily: days },
  };
}

const DAY0_MODELS = [
  ["DeepSeek-V4 Flash", "failing", 1],
  ["DeepSeek-V4 Pro", "passing", 0],
  ["DeepSeek-V4.1 Flash", "passing", 0],
  ["GLM-5.3", "failing", 1],
  ["GLM-5.3 Flash", "passing", 0],
  ["GLM-5 Top64 pruned", "passing", 0],
  ["GLM-5.2", "shared_only", 0],
  ["Kimi-K3", "passing", 0],
  ["Qwen3.6-27B", "passing", 0],
  ["Qwen3.6-35B-A3B", "shared_only", 0],
  ["Qwen3.5-397B", "passing", 0],
  ["Qwen3-8B", "shared_only", 0],
  ["MoonshotAI Moonlight-16B-A3B", "passing", 0],
];

function day0Fixture(overrides = {}) {
  return {
    generated_at: "2026-12-26T09:13:54Z",
    available: true,
    models_provisional: true,
    models: DAY0_MODELS.map(([name, status, failed]) => ({
      name,
      status,
      ci: { jobs_failed: failed },
    })),
    summary: {
      models: 13,
      by_status: { passing: 8, failing: 2, shared_only: 3 },
      ci: { jobs_passing: 20, jobs_rated: 22, pass_rate: 90.9 },
      required_cells: 13,
      required_cells_detail: {
        covered: 8,
        missing: 5,
        total: 13,
        shared_only: 2,
        provisional: true,
      },
    },
    pending: ["model_list", "required_cells", "checkpoint_source"],
    signals: [
      {
        severity: "warning",
        message: "1 of 2 model CI jobs failing (A3)",
        url: "https://github.com/sgl-project/sglang/actions/runs/51377200404/job/159149782230",
      },
    ],
    ...overrides,
  };
}

function upstreamFixture() {
  return {
    generated_at: "2026-12-25T02:51:28Z",
    by_day: { "2026-01-01": 100, "2026-01-02": 18464 },
  };
}

function openFixture(overrides = {}) {
  return {
    generated_at: "2026-12-25T02:51:28Z",
    degraded: false,
    pending: [{ id: "repo_scope" }, { id: "sections" }, { id: "run_ci_npu_extra" }],
    coverage: { complete: true, gap_dates: [] },
    stats: { total: 619, by_author: new Array(319).fill({ login: "a" }) },
    ...overrides,
  };
}

function mergedFixture(overrides = {}) {
  return {
    generated_at: "2026-12-25T02:51:28Z",
    degraded: false,
    days: 365,
    pending: [{ id: "repo_scope" }, { id: "sections" }, { id: "run_ci_npu_extra" }],
    coverage: { complete: true, gap_dates: [] },
    stats: {
      total: 1547,
      contributors: 331,
      by_author: new Array(331).fill({ login: "a" }),
    },
    ...overrides,
  };
}

/* --- sources contract ------------------------------------------------------- */

test("Summary reads only the four existing pages' published JSON", () => {
  const urls = SUMMARY_SOURCES.flatMap((section) => [
    ...section.urls,
    ...(section.optional || []),
  ]);
  assert.deepEqual(urls, [
    "/api/coverage/overview.json",
    "/api/nightly-ci/status-days-7.json",
    "/api/day0/status.json",
    "/api/npu-prs/open.json",
    "/api/npu-prs/merged-trend.json",
    "/api/npu-prs/upstream.json",
  ]);
  assert.deepEqual(
    SUMMARY_SOURCES.map((section) => section.key),
    ["coverage", "nightly", "day0", "npu-prs"]
  );
  assert.equal(SUMMARY_WINDOW_DAYS, 7);
  assert.deepEqual(WF_ORDER, ["npu_nightly", "npu_nightly_pr", "npu_image"]);
});

/* --- Coverage card ---------------------------------------------------------- */

test("Coverage card mirrors AMD: headline %, enabled, all registrations, pending gap/excluded/tiers", () => {
  const out = renderCoverage(coverageFixture());
  assert.equal(out.level, "bad"); // 0.05% is below AMD's 70/85 thresholds
  assert.equal(out.status, "0.05%");
  assert.equal(out.asOf, "2026-12-26T09:16:07Z");
  assert.match(out.html, /0\.05%/);
  assert.match(out.html, /275 NPU \/ 2,039 NVIDIA/);
  // Fourth-card data, same semantics as the Coverage page: every backend.
  assert.match(out.html, /5,653/);
  assert.match(out.html, /354 NPU · 131 disabled/);
  // Pending business inputs stay pending, never 0.
  assert.match(out.html, /NVIDIA tests not run on NPU<\/a><\/span><span>.*pending/);
  assert.match(out.html, /Excluded \(NPU cannot run\)<\/a><\/span><span>.*pending/);
  assert.match(out.html, /Core tests/);
  assert.match(out.html, /NVIDIA 597 enabled/);
  assert.match(out.html, /Extra tests/);
  assert.match(out.html, /NVIDIA 284 enabled/);
  assert.match(out.html, /Kernel tests/);
  assert.match(out.html, /NVIDIA 814 enabled/);
  // Pending NQ-18/NQ-19 plus the comparability caveat are info notes.
  assert.equal(out.signals.filter((s) => s.severity === "warning").length, 0);
  assert.ok(out.signals.some((s) => s.message.includes("NQ-18")));
  assert.ok(out.signals.some((s) => s.message.includes("NQ-19")));
  assert.ok(out.signals.some((s) => s.message.includes("NPU-only")));
});

test("Coverage card links are base-path aware and pending headline is honest", () => {
  const withBase = renderCoverage(coverageFixture(), {
    href: (path) => `/ascend-sglang-ci-dashboard${path}`,
  });
  assert.ok(withBase.html.includes("/ascend-sglang-ci-dashboard/coverage/#npu-gap"));
  assert.ok(withBase.html.includes("/ascend-sglang-ci-dashboard/coverage/#npu-excluded"));

  const pending = coverageFixture({
    rules: {
      headline: { status: "pending" },
      excluded: { status: "pending" },
      tiers: { status: "pending" },
    },
    summary: { ...coverageFixture().summary, headline_pct: null, npu_excluded_files: null, npu_gap_files: null },
  });
  const out = renderCoverage(pending);
  assert.equal(out.level, "unknown");
  assert.equal(out.status, "Pending");
  assert.match(out.html, /Pending/);
});

test("Coverage card surfaces degraded snapshots and configured excluded/tier counts", () => {
  const data = coverageFixture({ degraded: true });
  data.summary.npu_excluded_files = 5;
  data.summary.npu_excluded_registrations = 5;
  data.rules.excluded.status = "configured";
  data.tiers.npu_status = "configured";
  data.tiers.npu = {
    core: { enabled_registrations: 4, coverage_pct: 50.0, gap: { total: 2 } },
    extra: { enabled_registrations: 2, coverage_pct: 25.0 },
    kernel: { enabled_registrations: 3, coverage_pct: 10.0 },
  };
  const out = renderCoverage(data);
  assert.ok(out.signals.some((s) => s.severity === "warning" && s.message.includes("degraded")));
  assert.ok(!out.signals.some((s) => s.message.includes("NQ-18") && s.message.includes("nothing is excluded")));
  assert.match(out.html, /50% <span class="sum-sub">· 4 NPU \/ 597 NVIDIA · gap 2<\/span>/);
});

test("Coverage card never fabricates 0 for missing counts", () => {
  const out = renderCoverage({ generated_at: "2026-12-26T00:00:00Z", summary: {}, backend_summary: {}, tiers: {} });
  assert.equal(out.status, null);
  assert.equal(out.level, "unknown");
  assert.match(out.html, /—/);
  assert.doesNotMatch(out.html, /<strong>0<\/strong>/);
});

/* --- Nightly card ----------------------------------------------------------- */

test("Nightly headline aggregates all 3 workflows by job outcome and never shows 100% when a run failed", () => {
  const out = renderNightly(live1229Fixture());
  assert.equal(out.asOf, "2026-12-29T11:42:18Z");

  // Latest finished block of each workflow: Nightly Test 27/35 + Nightly PR
  // Test 48/54 + Release Docker Images 6/6 = 81/95 jobs. Even though every
  // parsed test passed (184/184), 6 failed jobs and 1 failed run force bad.
  assert.equal(out.level, "bad");
  assert.equal(out.status, "Run failed");
  assert.match(out.html, /81<span class="fs-5 text-muted">\/95<\/span>/);
  assert.match(out.html, /jobs passed/);
  assert.match(out.html, /6 failed jobs/);
  assert.match(out.html, /1 failed run/);
  assert.match(out.html, /8 skipped/);
  // Tests parsed are secondary and never the headline number.
  assert.match(out.html, /tests parsed 184\/184/);
  assert.doesNotMatch(out.html, /sum-headline[\s\S]*100%/);
  assert.doesNotMatch(out.html, /<\/span><\/span>\s*<span class="sum-sub">[^<]*100%/);
  assert.match(
    out.html,
    /failed: <a href="https:\/\/github\.com\/sgl-project\/sglang\/actions\/runs\/52332886488"[^>]*>Nightly Test \(NPU\)<\/a>/
  );

  // Per-workflow rows: jobs first, failed count, parsed tests second.
  assert.match(out.html, /27\/35 jobs/);
  assert.match(out.html, /6 failed/);
  assert.match(out.html, /69\/69 tests/);
  assert.match(out.html, /48\/54 jobs/);
  assert.match(out.html, /115\/115 tests/);
  assert.match(out.html, /6\/6 jobs/);
  assert.equal((out.html.match(/class="sum-dot[ "]/g) || []).length, 7 * 3);

  // Dots follow job/run outcome: 12-29 Nightly Test is bad despite 69/69 tests;
  // the pending image run is neutral, never green.
  assert.match(
    out.html,
    /class="sum-dot bad" title="2026-12-29, 27\/35 jobs, 6 failed, 2 skipped, 69\/69 tests"/
  );
  assert.match(out.html, /class="sum-dot" title="2026-12-29: no jobs in window"/);

  // Runs in the 7-day window: 7 + 14 + 6 = 27 (image had no run on 12-29).
  assert.match(out.html, /Runs in 7 days/);
  assert.match(out.html, /<strong>27<\/strong>/);
  assert.match(out.html, /Nightly 7 · PR 14 · Images 6/);

  const { latest, keys } = workflowRows(live1229Fixture());
  const agg = summarizeLatest(latest, keys);
  assert.equal(agg.passedJobs, 81);
  assert.equal(agg.totalJobs, 95);
  assert.equal(agg.failedJobs, 6);
  assert.equal(agg.skippedJobs, 8);
  assert.equal(agg.failedRuns, 1);
  assert.equal(agg.tests.passed, 184);
  assert.equal(agg.tests.total, 184);
  assert.deepEqual(
    agg.failedWorkflows.map((item) => item.key),
    ["npu_nightly"]
  );

  // Failed jobs are errors listing the workflow and the failing suites.
  const errors = out.signals.filter((signal) => signal.severity === "error");
  assert.equal(errors.length, 1);
  assert.match(
    errors[0].message,
    /Nightly Test \(NPU\): 6 failed jobs · 1 failed run on 2026-12-29 \(27\/35 jobs passed, 2 skipped\)/
  );
  assert.match(errors[0].message, /multi-node-poc/);
  assert.match(errors[0].message, /multi-node-poc-accuracy-odd-day/);
  assert.match(errors[0].message, /multi-node-mix-poc ×2/);
  assert.match(errors[0].message, /multi-node-poc-hicache/);
  assert.match(errors[0].message, /check-all-jobs/);
  assert.equal(errors[0].url, "https://github.com/sgl-project/sglang/actions/runs/52332886488");
  // Capped log fetch stays an info note; degraded stays info.
  assert.ok(out.signals.some((signal) => signal.severity === "info" && signal.message.includes("capped")));
  assert.ok(out.signals.some((signal) => signal.severity === "info" && signal.message.includes("degraded")));
});

test("Nightly card shows each workflow's job outcome first, parsed tests second and a 7-day outcome strip", () => {
  const out = renderNightly(nightlyFixture());
  assert.equal(out.asOf, "2026-12-24T09:09:09Z");

  // Aggregate of 12-24 blocks: 28/35 + 44/54 + 6/6 = 78/95 jobs; 9 failed jobs
  // and 2 failed runs (Nightly Test + Nightly PR Test) keep the card bad.
  assert.equal(out.level, "bad");
  assert.equal(out.status, "Run failed");
  assert.match(out.html, /78<span class="fs-5 text-muted">\/95<\/span>/);
  assert.match(out.html, /9 failed jobs/);
  assert.match(out.html, /2 failed runs/);
  assert.match(out.html, /8 skipped/);
  assert.match(out.html, /tests parsed 163\/164/);
  assert.doesNotMatch(out.html, /sum-headline[\s\S]*100%/);

  // Three workflow rows with job counts, failed counts and parsed tests.
  assert.match(out.html, /Nightly Test \(NPU\)/);
  assert.match(out.html, /28\/35 jobs/);
  assert.match(out.html, /5 failed/);
  assert.match(out.html, /59\/60 tests/);
  assert.match(out.html, /Nightly PR Test \(NPU\)/);
  assert.match(out.html, /44\/54 jobs/);
  assert.match(out.html, /4 failed/);
  assert.match(out.html, /104\/104 tests/);
  assert.match(out.html, /Release Docker Images Nightly \(NPU\)/);
  assert.match(out.html, /6\/6 jobs/);
  assert.equal((out.html.match(/class="sum-dot[ "]/g) || []).length, 7 * 3);
  assert.match(out.html, /class="sum-dot bad" title="2026-12-24, 28\/35 jobs, 5 failed, 2 skipped, 59\/60 tests"/);
  assert.match(out.html, /class="sum-dot bad" title="2026-12-24, 44\/54 jobs, 4 failed, 6 skipped, 104\/104 tests"/);

  // Runs in the 7-day window: 7 + 14 + 6 = 27 (image had no run on the last day).
  assert.match(out.html, /Runs in 7 days/);
  assert.match(out.html, /<strong>27<\/strong>/);
  assert.match(out.html, /Nightly 7 · PR 14 · Images 6/);

  // Errors list both failed workflows; capped log fetch is info; failed fetch
  // stays a warning; degraded stays info.
  const errors = out.signals.filter((signal) => signal.severity === "error");
  assert.equal(errors.length, 2);
  assert.match(errors[0].message, /Nightly Test \(NPU\): 5 failed jobs · 1 failed run on 2026-12-24 \(28\/35 jobs passed, 2 skipped\)/);
  assert.match(errors[0].message, /nightly-test-1-npu-a3/);
  assert.match(errors[0].message, /multi-node-mix-poc ×2/);
  assert.match(errors[0].message, /check-all-jobs/);
  assert.match(errors[1].message, /Nightly PR Test \(NPU\): 4 failed jobs · 1 failed run on 2026-12-24 \(44\/54 jobs passed, 6 skipped\)/);
  assert.match(errors[1].message, /extra-b-test-2-npu-a3/);
  assert.ok(out.signals.some((signal) => signal.severity === "info" && signal.message.includes("capped")));
  assert.ok(out.signals.some((signal) => signal.severity === "warning" && signal.message.includes("could not fetch a job log")));
  assert.ok(out.signals.some((signal) => signal.severity === "info" && signal.message.includes("degraded")));
});

test("Nightly workflow rows use job outcome; parsed tests never decide the row level", () => {
  assert.deepEqual(testsOf({ tests_passed: 59, tests_total: 60, jobs_passed: 28, jobs_total: 35 }), {
    passed: 59,
    total: 60,
    kind: "tests",
    knownJobs: null,
    unknownJobs: null,
  });
  assert.deepEqual(testsOf({ tests_passed: 0, tests_total: 0, jobs_passed: 28, jobs_total: 35 }), {
    passed: 28,
    total: 35,
    kind: "jobs",
    knownJobs: null,
    unknownJobs: null,
  });
  const rows = workflowRows({
    workflows: { npu_nightly: { label: "Nightly Test (NPU)" } },
    health: {
      daily: [
        {
          date: "2026-12-24",
          workflows: {
            npu_nightly: {
              run_count: 1,
              jobs_passed: 28,
              jobs_failed: 5,
              jobs_skipped: 2,
              jobs_total: 35,
              tests_passed: 59,
              tests_total: 60,
              tests_known_jobs: 6,
              tests_unknown_jobs: 25,
              runs: [],
            },
          },
        },
      ],
    },
  });
  const item = rows.latest.npu_nightly;
  assert.equal(item.jobsKnown, true);
  assert.equal(item.jobPct, 80);
  assert.equal(item.testPct, 98);
  assert.equal(item.failedJobs, 5);
  assert.equal(item.skippedJobs, 2);
  assert.equal(item.failedRuns, 0);
  assert.equal(item.level, "bad");
  // Parsed tests are secondary data only.
  assert.equal(item.tests.passed, 59);
  assert.equal(item.tests.total, 60);
});

test("Nightly falls back to run conclusions and then tests when job data is missing", () => {
  const runFailed = renderNightly({
    generated_at: "2026-12-29T11:42:18Z",
    workflows: { npu_nightly: { label: "Nightly Test (NPU)" } },
    health: {
      summary: {},
      daily: [
        {
          date: "2026-12-29",
          workflows: {
            npu_nightly: {
              run_count: 1,
              jobs_total: 0,
              tests_passed: 69,
              tests_total: 69,
              tests_known_jobs: 6,
              tests_unknown_jobs: 25,
              runs: [
                {
                  run_id: 52332886488,
                  event: "schedule",
                  status: "completed",
                  conclusion: "failure",
                  html_url: "https://github.com/sgl-project/sglang/actions/runs/52332886488",
                },
              ],
            },
          },
        },
      ],
    },
  });
  assert.equal(runFailed.level, "bad");
  assert.equal(runFailed.status, "Run failed");
  assert.match(runFailed.html, /text-danger">Run failed<\/span>/);
  assert.match(runFailed.html, /0\/1 runs passed/);
  assert.match(runFailed.html, /1 failed run/);
  assert.match(runFailed.html, /tests parsed 69\/69/);
  assert.doesNotMatch(runFailed.html, /sum-headline[\s\S]*100%/);
  assert.equal(runFailed.signals.filter((signal) => signal.severity === "error").length, 1);

  const testsOnly = renderNightly({
    generated_at: "2026-12-29T11:42:18Z",
    workflows: { npu_nightly: { label: "Nightly Test (NPU)" } },
    health: {
      summary: {},
      daily: [
        {
          date: "2026-12-29",
          workflows: {
            npu_nightly: {
              run_count: 1,
              jobs_total: 0,
              tests_passed: 69,
              tests_total: 69,
              tests_known_jobs: 6,
              tests_unknown_jobs: 25,
              runs: [],
            },
          },
        },
      ],
    },
  });
  // No job/run data at all: tests are the only fallback, explicitly labelled.
  assert.equal(testsOnly.level, "good");
  assert.equal(testsOnly.status, "Tests 100%");
  assert.match(testsOnly.html, /69\/69 tests parsed/);
  assert.match(testsOnly.html, /jobs\/runs unavailable/);
  assert.equal(testsOnly.signals.filter((signal) => signal.severity === "error").length, 0);
});

test("Nightly never shows 100% when a run failed even if every job passed", () => {
  const out = renderNightly({
    generated_at: "2026-12-29T11:42:18Z",
    workflows: { npu_nightly: { label: "Nightly Test (NPU)" } },
    health: {
      summary: {},
      daily: [
        {
          date: "2026-12-29",
          workflows: {
            npu_nightly: {
              run_count: 1,
              jobs_passed: 35,
              jobs_failed: 0,
              jobs_skipped: 0,
              jobs_total: 35,
              tests_passed: 69,
              tests_total: 69,
              runs: [
                {
                  run_id: 1,
                  event: "schedule",
                  status: "completed",
                  conclusion: "failure",
                  html_url: "https://github.com/sgl-project/sglang/actions/runs/1",
                },
              ],
            },
          },
        },
      ],
    },
  });
  assert.equal(out.level, "bad");
  assert.equal(out.status, "Run failed");
  assert.match(out.html, /text-danger">Run failed<\/span>/);
  assert.match(out.html, /35\/35 jobs passed/);
  assert.match(out.html, /1 failed run/);
  assert.doesNotMatch(out.html, /sum-headline[\s\S]*100%/);
});

test("Nightly card shows honest no-run state when the window has no jobs", () => {
  const out = renderNightly({
    generated_at: "2026-12-24T09:09:09Z",
    workflows: { npu_nightly: { label: "Nightly Test (NPU)" } },
    health: { summary: {}, daily: [] },
  });
  assert.equal(out.level, "unknown");
  assert.equal(out.status, null);
  assert.match(out.html, /No finished run in the window/);
  assert.match(out.html, /no run/);
  assert.match(out.html, /Runs in 7 days/);
});

/* --- Day-0 card ------------------------------------------------------------- */

test("Day-0 card mirrors AMD: CI jobs, models, failing/shared names and required cells", () => {
  const out = renderDay0(day0Fixture());
  assert.equal(out.level, "warn"); // 20/22 jobs → 90.9%, not all passing
  assert.equal(out.status, "90.9% pass rate");
  assert.equal(out.asOf, "2026-12-26T09:13:54Z");
  assert.match(out.html, /20<\/span>|>20</);
  assert.match(out.html, /\/22/);
  assert.match(out.html, /90\.9% pass rate/);
  assert.match(out.html, /2 failing models · 3 shared coverage only/);
  assert.match(out.html, /Models with all CI passing/);
  assert.match(out.html, /<strong>8<\/strong>|8\/13/);
  assert.match(out.html, /DeepSeek-V4 Flash, GLM-5\.3/);
  assert.match(out.html, /Shared coverage only/);
  assert.match(out.html, /GLM-5\.2, Qwen3\.6-35B-A3B, Qwen3-8B/);
  assert.match(out.html, /Untested/);
  assert.match(out.html, /8\/13/);
  assert.match(out.html, /5 gaps · 2 shared-only · P-11 provisional/);
  assert.equal((out.html.match(/8\/13/g) || []).length, 2);

  // Card signals keep the day0 warnings and add provisional/pending notes.
  assert.ok(out.signals.some((s) => s.severity === "warning" && s.message.includes("model CI jobs failing")));
  assert.ok(out.signals.some((s) => s.severity === "info" && s.message.includes("P-11")));
  assert.ok(out.signals.some((s) => s.severity === "info" && s.message.includes("model_list")));
});

test("Day-0 card is honest when unavailable or before any CI result", () => {
  const unavailable = renderDay0({ available: false, reason: "NPU Day-0 data is not available yet", generated_at: "x" });
  assert.equal(unavailable.level, "unknown");
  assert.equal(unavailable.status, undefined);
  assert.match(unavailable.html, /NPU Day-0 data is not available yet/);

  const empty = renderDay0({
    available: true,
    generated_at: "2026-12-26T09:13:54Z",
    models: [],
    models_provisional: true,
    summary: { models: 0, by_status: {}, ci: { jobs_passing: 0, jobs_rated: 0, pass_rate: null } },
    signals: [],
    pending: ["model_list"],
  });
  assert.equal(empty.level, "unknown");
  assert.equal(empty.status, null);
  assert.match(empty.html, /—/);
  assert.doesNotMatch(empty.html, /0% pass rate/);
});

/* --- NPU PRs card ----------------------------------------------------------- */

test("NPU PRs card shows open/merged counts, authors and upstream share", () => {
  const out = renderNpuPrs(openFixture(), mergedFixture(), upstreamFixture());
  assert.equal(out.level, "good");
  assert.equal(out.status, "1,547 merged");
  assert.equal(out.asOf, "2026-12-25T02:51:28Z");
  assert.match(out.html, /<span class="sum-headline">.*619/);
  assert.match(out.html, /open NPU PRs now · 1,547 merged in the last 365 days/);
  assert.match(out.html, /Merged NPU PRs \(last 365 days\)/);
  assert.match(out.html, /1,547/);
  assert.match(out.html, /331 authors/);
  assert.match(out.html, /Open NPU PRs/);
  assert.match(out.html, /319 authors/);
  assert.match(out.html, /Upstream merged PRs \(last 365 days\)/);
  assert.match(out.html, /18,564/);
  assert.match(out.html, /NPU share 8\.3%/);
  assert.match(out.html, /sgl-project\/sglang/);
  // Pending P-04/P-05 scope is an info note; nothing is flagged as a warning.
  assert.ok(out.signals.every((s) => s.severity === "info"));
  assert.ok(out.signals.some((s) => s.message.includes("P-04") && s.message.includes("P-05")));
});

test("NPU PRs card shows honest unknown/degraded states", () => {
  const missingOpen = renderNpuPrs(
    null,
    mergedFixture({ degraded: true, coverage: { complete: false, gap_dates: ["2026-12-23", "2026-12-24"] } }),
    null
  );
  assert.equal(missingOpen.level, "warn");
  assert.equal(missingOpen.status, "1,547 merged");
  assert.match(missingOpen.html, /open NPU PRs now · 1,547 merged/);
  assert.ok(missingOpen.signals.some((s) => s.severity === "warning" && s.message.includes("degraded")));
  assert.ok(missingOpen.signals.some((s) => s.severity === "warning" && s.message.includes("2 days missing")));
  assert.ok(missingOpen.signals.some((s) => s.severity === "warning" && s.message.includes("open count is unknown")));
  assert.ok(missingOpen.signals.some((s) => s.severity === "info" && s.message.includes("Upstream merged PR background is unavailable")));

  const upstreamMissing = renderNpuPrs(openFixture(), mergedFixture(), null);
  assert.equal(upstreamMissing.level, "good");
  assert.match(upstreamMissing.html, /Upstream merged PRs \(last 365 days\)/);
  assert.doesNotMatch(upstreamMissing.html, /· NPU share/);
  assert.ok(upstreamMissing.signals.some((s) => s.severity === "info" && s.message.includes("Upstream merged PR background is unavailable")));

  const none = renderNpuPrs(null, null, null);
  assert.equal(none.level, "unknown");
  assert.equal(none.status, undefined);
  assert.match(none.html, /NPU PR data is not available/);
});

/* --- shared helpers --------------------------------------------------------- */

test("helpers: pass-rate thresholds match AMD and HTML is escaped", () => {
  assert.equal(passRateLevel(100), "good");
  assert.equal(passRateLevel(95), "good");
  assert.equal(passRateLevel(90), "warn");
  assert.equal(passRateLevel(70), "warn");
  assert.equal(passRateLevel(69), "bad");
  assert.equal(passRateLevel(null), "unknown");
  assert.equal(escapeHtml('<img src=x onerror="x">'), "&lt;img src=x onerror=&quot;x&quot;&gt;");
});
