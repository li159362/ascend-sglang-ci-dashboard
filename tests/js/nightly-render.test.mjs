/* Unit tests for the pure Nightly CI render module (Task 14).
 *
 * Run with: node --test tests/js/nightly-render.test.mjs
 * The fixture models the contract shapes in docs/design/02-data-contracts.md
 * section 3: health summary/daily, job_status_matrix, and run detail jobs.
 */

import test from "node:test";
import assert from "node:assert/strict";

import {
  applyFilters,
  escapeHtml,
  formatDateTime,
  formatDuration,
  formatElapsed,
  formatPercent,
  lineRuns,
  overviewKpis,
  pickLatestValidRun,
  renderBanner,
  renderDailyOverview,
  renderDailyTable,
  renderExplanationLines,
  renderLineCards,
  renderLineChips,
  renderMatrix,
  renderOverviewKpis,
  renderRunJobs,
  renderRunSummary,
  renderWarningStrip,
  renderWarnings,
  safeUrl,
  statusBadge,
  trendSeries,
} from "../../web/static/js/nightly-render.js";

const DATES = [
  "2026-12-18",
  "2026-12-19",
  "2026-12-20",
  "2026-12-21",
  "2026-12-22",
  "2026-12-23",
  "2026-12-24",
];
const FAIL_RUN = 51104596975;
const PASS_RUN = 51104596976;
const INVALID_RUN = 51104596990;
const IMAGE_RUN = 51104597000;
const PR_RUN = 51104597001;
const RUNNING_RUN = 51104597010;
const WEEKLY_FAIL_RUN = 51104597020;
const WEEKLY_PASS_A = 51104597021;
const WEEKLY_PASS_B = 51104597022;
const LINE_KINDS = {
  npu_nightly: "test",
  npu_nightly_pr: "test",
  npu_image: "image_build",
  nv_pr: "test",
  nv_nightly: "test",
  nv_weekly: "test",
};
const LINE_ORDER = [
  "npu_nightly",
  "npu_nightly_pr",
  "npu_image",
  "nv_pr",
  "nv_nightly",
  "nv_weekly",
];
const WORKFLOW_URLS = {
  npu_nightly:
    "https://github.com/sgl-project/sglang/actions/workflows/nightly-test-npu.yml",
  npu_nightly_pr:
    "https://github.com/sgl-project/sglang/actions/workflows/nightly-pr-test-npu.yml",
  npu_image:
    "https://github.com/sgl-project/sglang/actions/workflows/release-docker-npu-nightly.yml",
  nv_pr: "https://github.com/sgl-project/sglang/actions/workflows/pr-test.yml",
  nv_nightly:
    "https://github.com/sgl-project/sglang/actions/workflows/nightly-test-nvidia.yml",
  nv_weekly:
    "https://github.com/sgl-project/sglang/actions/workflows/weekly-test-nvidia.yml",
};
const WORKFLOW_LABELS = {
  npu_nightly: "Nightly Test (NPU)",
  npu_nightly_pr: "Nightly PR Test (NPU)",
  npu_image: "Release Docker Images Nightly (NPU)",
  nv_pr: "PR Test Base",
  nv_nightly: "Nightly Test (Nvidia)",
  nv_weekly: "Weekly Test (Nvidia)",
};
const WORKFLOW_VENDORS = {
  npu_nightly: "npu",
  npu_nightly_pr: "npu",
  npu_image: "npu",
  nv_pr: "nvidia",
  nv_nightly: "nvidia",
  nv_weekly: "nvidia",
};
const HEAD_SHA = "c23de43b2f8a4c6d9e1a7b3c5d8e0f2a4b6c8d1e";

function makeRun(runId, overrides = {}) {
  return {
    run_id: runId,
    run_number: 2200,
    status: "completed",
    conclusion: "success",
    event: "schedule",
    run_attempt: 1,
    head_sha: HEAD_SHA,
    display_title: "Nightly Test (NPU)",
    created_at: "2026-12-22T16:05:00Z",
    run_started_at: "2026-12-22T16:06:00Z",
    updated_at: "2026-12-23T04:21:19Z",
    html_url: `https://github.com/sgl-project/sglang/actions/runs/${runId}`,
    duration_minutes: 420.5,
    ongoing: false,
    valid: true,
    jobs: [],
    ...overrides,
  };
}

function emptyBlock(kind) {
  const isBuild = kind === "image_build";
  return {
    runs: [],
    run_count: 0,
    ongoing: false,
    has_ongoing: false,
    jobs_passed: 0,
    jobs_failed: 0,
    jobs_skipped: 0,
    jobs_total: 0,
    tests_passed: isBuild ? null : 0,
    tests_total: isBuild ? null : 0,
    tests_known_jobs: isBuild ? null : 0,
    tests_unknown_jobs: isBuild ? null : 0,
  };
}

function dailyOverrides() {
  return {
    "2026-12-21": {
      npu_nightly: {
        runs: [
          makeRun(INVALID_RUN, {
            created_at: "2026-12-20T16:05:00Z",
            conclusion: "skipped",
            valid: false,
            duration_minutes: 2.0,
          }),
        ],
      },
    },
    "2026-12-22": {
      nv_weekly: {
        runs: [
          makeRun(WEEKLY_FAIL_RUN, {
            created_at: "2026-12-21T16:00:00Z",
            conclusion: "failure",
          }),
        ],
        jobs_passed: 0,
        jobs_failed: 1,
        jobs_total: 1,
        tests_passed: 0,
        tests_total: 10,
        tests_known_jobs: 1,
      },
    },
    "2026-12-23": {
      npu_nightly: {
        runs: [
          makeRun(PASS_RUN, {
            created_at: "2026-12-22T16:05:00Z",
            duration_minutes: 98.0,
          }),
        ],
        jobs_passed: 2,
        jobs_total: 2,
        tests_passed: 30,
        tests_total: 30,
        tests_known_jobs: 1,
      },
      npu_image: {
        runs: [
          makeRun(IMAGE_RUN, {
            created_at: "2026-12-23T14:04:00Z",
            duration_minutes: 30.0,
          }),
        ],
        jobs_passed: 2,
        jobs_total: 2,
      },
      nv_weekly: {
        runs: [
          makeRun(WEEKLY_PASS_A, { created_at: "2026-12-22T16:00:00Z" }),
        ],
        jobs_passed: 1,
        jobs_total: 1,
        tests_passed: 10,
        tests_total: 10,
        tests_known_jobs: 1,
      },
    },
    "2026-12-24": {
      npu_nightly: {
        runs: [
          makeRun(FAIL_RUN, {
            created_at: "2026-12-23T16:05:00Z",
            conclusion: "failure",
          }),
        ],
        jobs_passed: 3,
        jobs_failed: 1,
        jobs_total: 4,
        tests_passed: 59,
        tests_total: 60,
        tests_known_jobs: 2,
        tests_unknown_jobs: 1,
      },
      npu_nightly_pr: {
        runs: [
          makeRun(PR_RUN, { created_at: "2026-12-23T20:05:00Z" }),
        ],
        jobs_passed: 1,
        jobs_total: 1,
        tests_passed: 25,
        tests_total: 25,
        tests_known_jobs: 1,
      },
      nv_nightly: {
        runs: [
          makeRun(RUNNING_RUN, {
            created_at: "2026-12-24T02:00:00Z",
            status: "in_progress",
            conclusion: null,
            ongoing: true,
            duration_minutes: null,
          }),
        ],
        ongoing: true,
        has_ongoing: true,
        jobs_total: 1,
        tests_passed: 0,
        tests_total: 0,
        tests_known_jobs: 0,
        tests_unknown_jobs: 1,
      },
      nv_weekly: {
        runs: [
          makeRun(WEEKLY_PASS_B, { created_at: "2026-12-23T16:00:00Z" }),
        ],
        jobs_passed: 1,
        jobs_total: 1,
        tests_passed: 10,
        tests_total: 10,
        tests_known_jobs: 1,
      },
    },
  };
}

function latestRecord(runId, overrides = {}) {
  return {
    run_id: runId,
    run_number: 2200,
    status: "completed",
    conclusion: "success",
    event: "schedule",
    created_at: "2026-12-22T16:05:00Z",
    updated_at: "2026-12-23T04:21:19Z",
    html_url: `https://github.com/sgl-project/sglang/actions/runs/${runId}`,
    head_sha: HEAD_SHA,
    display_title: "Nightly Test (NPU)",
    run_attempt: 1,
    ...overrides,
  };
}

function makeSummary() {
  const summary = {};
  for (const lineId of LINE_ORDER) {
    summary[lineId] = {
      label: WORKFLOW_LABELS[lineId],
      url: WORKFLOW_URLS[lineId],
      kind: LINE_KINDS[lineId],
      total_runs: 0,
      passed: 0,
      failed: 0,
      other: 0,
      in_progress: 0,
      pass_rate: null,
      latest: null,
      streak: { type: "none", count: 0 },
    };
  }
  Object.assign(summary.npu_nightly, {
    total_runs: 2,
    passed: 1,
    failed: 1,
    pass_rate: 50.0,
    latest: latestRecord(FAIL_RUN, {
      conclusion: "failure",
      created_at: "2026-12-23T16:05:00Z",
    }),
    streak: { type: "fail", count: 1 },
  });
  Object.assign(summary.npu_nightly_pr, {
    total_runs: 1,
    passed: 1,
    pass_rate: 100.0,
    latest: latestRecord(PR_RUN, { created_at: "2026-12-23T20:05:00Z" }),
    streak: { type: "pass", count: 1 },
  });
  Object.assign(summary.npu_image, {
    total_runs: 1,
    passed: 1,
    pass_rate: 100.0,
    latest: latestRecord(IMAGE_RUN, { created_at: "2026-12-23T14:04:00Z" }),
    streak: { type: "pass", count: 1 },
  });
  Object.assign(summary.nv_nightly, {
    total_runs: 1,
    in_progress: 1,
    latest: latestRecord(RUNNING_RUN, {
      status: "in_progress",
      conclusion: null,
      created_at: "2026-12-24T02:00:00Z",
    }),
  });
  Object.assign(summary.nv_weekly, {
    total_runs: 3,
    passed: 2,
    failed: 1,
    pass_rate: 66.7,
    latest: latestRecord(WEEKLY_PASS_B, {
      created_at: "2026-12-23T16:00:00Z",
    }),
    streak: { type: "pass", count: 2 },
  });
  return summary;
}

function matrixCell(date, state, extra = {}) {
  return {
    date,
    state,
    run_ids: extra.runIds || [],
    job_ids: extra.jobIds || [],
    tests_passed: extra.testsPassed ?? null,
    tests_total: extra.testsTotal ?? null,
  };
}

function matrixRow(lineId, suite, options = {}) {
  const cells = DATES.map((date) => {
    const spec = options.overrides && options.overrides[date];
    if (!spec) return matrixCell(date, "not_scheduled");
    return matrixCell(date, spec.state, spec);
  });
  return {
    line_id: lineId,
    suite,
    case: options.case || null,
    kind: options.kind || "test",
    hardware: options.hardware ?? null,
    conditional: Boolean(options.conditional),
    cells,
  };
}

function makeMatrix() {
  return {
    window_days: DATES.length,
    columns: DATES,
    rows: [
      matrixRow("npu_nightly", "nightly-test-1-npu-a3", {
        hardware: "a3",
        overrides: {
          "2026-12-23": {
            state: "pass",
            runIds: [PASS_RUN],
            jobIds: [2101],
            testsPassed: 30,
            testsTotal: 30,
          },
          "2026-12-24": {
            state: "fail",
            runIds: [FAIL_RUN],
            jobIds: [2002, 2003],
            testsPassed: 59,
            testsTotal: 60,
          },
        },
      }),
      matrixRow("npu_nightly", "multi-node-poc-accuracy-odd-day", {
        case: "deepseek_v4_flash_w8a8",
        kind: "multi-node",
        hardware: "a5",
        conditional: true,
        overrides: {
          "2026-12-23": { state: "conditional", runIds: [PASS_RUN] },
          "2026-12-24": {
            state: "pass",
            runIds: [FAIL_RUN],
            jobIds: [2004],
          },
        },
      }),
      matrixRow("npu_image", "build amd64-a3", {
        kind: "build",
        hardware: "a3",
        overrides: {
          "2026-12-23": {
            state: "pass",
            runIds: [IMAGE_RUN],
            jobIds: [3001],
          },
          "2026-12-24": { state: "missing" },
        },
      }),
      matrixRow("npu_image", "merge multi-arch manifest", {
        kind: "merge",
        overrides: {
          "2026-12-23": {
            state: "pass",
            runIds: [IMAGE_RUN],
            jobIds: [3002],
          },
          "2026-12-24": { state: "missing" },
        },
      }),
      matrixRow("npu_nightly_pr", "nightly-test-1-npu-a3", {
        hardware: "a3",
        overrides: {
          "2026-12-24": {
            state: "pass",
            runIds: [PR_RUN],
            jobIds: [3101],
            testsPassed: 25,
            testsTotal: 25,
          },
        },
      }),
    ],
  };
}

function makeStatus() {
  const workflows = {};
  for (const lineId of LINE_ORDER) {
    workflows[lineId] = {
      label: WORKFLOW_LABELS[lineId],
      vendor: WORKFLOW_VENDORS[lineId],
      kind: LINE_KINDS[lineId],
      html_url: WORKFLOW_URLS[lineId],
    };
  }
  const overrides = dailyOverrides();
  const daily = DATES.map((date) => {
    const dayWorkflows = {};
    for (const lineId of LINE_ORDER) {
      const block = emptyBlock(LINE_KINDS[lineId]);
      const override = overrides[date] && overrides[date][lineId];
      if (override) Object.assign(block, override);
      block.runs = block.runs || [];
      block.run_count = block.runs.length;
      block.has_ongoing = Boolean(
        block.has_ongoing ||
          block.ongoing ||
          block.runs.some((run) => run.status !== "completed"),
      );
      dayWorkflows[lineId] = block;
    }
    return { date, timezone: "Asia/Shanghai", workflows: dayWorkflows };
  });
  return {
    schema_version: "0.1",
    generated_at: "2026-12-25T00:00:00Z",
    timezone: "Asia/Shanghai",
    source: {
      repo: "sgl-project/sglang",
      commit: "",
      collected_by: "collector-cli",
    },
    degraded: true,
    warnings: [
      {
        code: "LOG_FETCH_FAILED",
        message: "job 2004: log fetch failed",
        source: "npu_nightly",
        at: "2026-12-25T00:00:00Z",
      },
    ],
    days: 7,
    workflows,
    health: { summary: makeSummary(), daily },
    job_status_matrix: makeMatrix(),
    jobs_detail_coverage: { with_jobs: 4, completed: 4 },
    config: { windows: [7, 14], events: ["schedule"] },
  };
}

function jobUrl(runId, jobId) {
  return `https://github.com/sgl-project/sglang/actions/runs/${runId}/job/${jobId}`;
}

function makeJob(overrides = {}) {
  return {
    id: 0,
    run_id: FAIL_RUN,
    line_id: "npu_nightly",
    name: null,
    suite: "suite",
    partition: null,
    case: null,
    kind: "test",
    hardware: "a3",
    conditional: false,
    status: "completed",
    conclusion: "success",
    created_at: "2026-12-23T16:06:00Z",
    started_at: "2026-12-23T16:07:00Z",
    completed_at: "2026-12-23T16:50:00Z",
    duration_minutes: 42.0,
    labels: ["self-hosted"],
    runner_name: "runner",
    html_url: null,
    log_url: null,
    tests_passed: null,
    tests_total: null,
    tests_summary: null,
    tests: [],
    tests_source: null,
    failed_files: [],
    parse_warnings: [],
    log_available: false,
    log_parsed: false,
    ...overrides,
  };
}

function makeFailRunDetail() {
  const gate = makeJob({
    id: 2001,
    name: "pr-test-npu / pr-gate",
    suite: "pr-gate",
    kind: "gate",
    hardware: null,
    duration_minutes: 1.0,
    html_url: jobUrl(FAIL_RUN, 2001),
  });
  const p0 = makeJob({
    id: 2002,
    name: "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
    suite: "nightly-test-1-npu-a3",
    partition: 0,
    duration_minutes: 98.0,
    html_url: jobUrl(FAIL_RUN, 2002),
    tests_passed: 30,
    tests_total: 30,
    tests_summary: { passed: 30, total: 30, raw: null },
    tests: [
      { file: "test/registered/npu/test_ok_a.py", passed: true, elapsed: 120 },
      {
        file: "test/registered/npu/test_ok_b.py",
        passed: true,
        elapsed: 45.5,
      },
    ],
    tests_source: "timings",
    log_available: true,
  });
  const p1 = makeJob({
    id: 2003,
    name: "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (1)",
    suite: "nightly-test-1-npu-a3",
    partition: 1,
    conclusion: "failure",
    duration_minutes: 103.0,
    html_url: jobUrl(FAIL_RUN, 2003),
    tests_passed: 29,
    tests_total: 30,
    tests_summary: { passed: 29, total: 30, raw: null },
    tests: [
      { file: "test/registered/npu/test_ok_c.py", passed: true, elapsed: 60 },
      { file: "test/registered/npu/test_fail.py", passed: false, elapsed: 42 },
    ],
    tests_source: "timings",
    failed_files: [
      {
        file: "test/registered/npu/test_fail.py",
        exit_code: 137,
        timeout_seconds: null,
      },
      {
        file: "test/registered/npu/test_timeout.py",
        exit_code: null,
        timeout_seconds: 1800,
      },
    ],
    parse_warnings: ["Test Summary 29/30 does not match TIMINGS 1/2"],
    log_available: true,
  });
  const multi = makeJob({
    id: 2004,
    name: "multi-node-poc-accuracy-odd-day (deepseek_v4_flash_w8a8, 1, 1, 1, test/registered/npu/test_multi.py / case)",
    suite: "multi-node-poc-accuracy-odd-day",
    case: "deepseek_v4_flash_w8a8",
    kind: "multi-node",
    hardware: "a5",
    conditional: true,
    duration_minutes: 120.0,
    html_url: null,
  });
  return {
    schema_version: "0.1",
    generated_at: "2026-12-25T00:00:00Z",
    run_id: FAIL_RUN,
    run_attempt: 1,
    workflow_id: "npu_nightly",
    head_sha: HEAD_SHA,
    jobs: [gate, p0, p1, multi],
    warnings: [],
  };
}

function makeBuildRunDetail() {
  const build = makeJob({
    id: 3001,
    run_id: IMAGE_RUN,
    line_id: "npu_image",
    name: "release-docker / build amd64-a3",
    suite: "build amd64-a3",
    kind: "build",
    hardware: "a3",
    duration_minutes: 20.0,
    html_url: jobUrl(IMAGE_RUN, 3001),
    tests: null,
  });
  const merge = makeJob({
    id: 3002,
    run_id: IMAGE_RUN,
    line_id: "npu_image",
    name: "release-docker / merge multi-arch manifest",
    suite: "merge multi-arch manifest",
    kind: "merge",
    hardware: null,
    duration_minutes: 5.0,
    html_url: null,
    tests: null,
  });
  return {
    schema_version: "0.1",
    generated_at: "2026-12-25T00:00:00Z",
    run_id: IMAGE_RUN,
    run_attempt: 1,
    workflow_id: "npu_image",
    head_sha: "c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3",
    jobs: [build, merge],
    warnings: [],
  };
}

const FAIL_RUN_RECORD = {
  run_id: FAIL_RUN,
  run_number: 2276,
  status: "completed",
  conclusion: "failure",
  event: "schedule",
  run_attempt: 1,
  head_sha: HEAD_SHA,
  display_title: "Nightly Test (NPU)",
  created_at: "2026-12-23T16:05:00Z",
  run_started_at: "2026-12-23T16:06:00Z",
  updated_at: "2026-12-24T04:00:00Z",
  html_url: `https://github.com/sgl-project/sglang/actions/runs/${FAIL_RUN}`,
  duration_minutes: 420.5,
  ongoing: false,
  valid: true,
  jobs: [],
};

function cardHtml(html, lineId) {
  const pattern = new RegExp(
    `<article[^>]*data-line-id="${lineId}"[^>]*>[\\s\\S]*?</article>`,
  );
  const match = html.match(pattern);
  assert.ok(match, `missing line card for ${lineId}`);
  return match[0];
}

function dailyCell(html, date, lineId) {
  const pattern = new RegExp(
    `<td[^>]*data-date="${date}"[^>]*data-line-id="${lineId}"[^>]*>[\\s\\S]*?</td>`,
  );
  const match = html.match(pattern);
  assert.ok(match, `missing daily cell ${date} ${lineId}`);
  return match[0];
}

function jobRowHtml(html, jobId) {
  const pattern = new RegExp(
    `<tr[^>]*data-job-id="${jobId}"[^>]*>[\\s\\S]*?</tr>`,
  );
  const match = html.match(pattern);
  assert.ok(match, `missing job row ${jobId}`);
  return match[0];
}

function chipHtml(html, lineId) {
  const pattern = new RegExp(
    `<button[^>]*data-line-id="${lineId}"[^>]*>[\\s\\S]*?</button>`,
  );
  const match = html.match(pattern);
  assert.ok(match, `missing line chip ${lineId}`);
  return match[0];
}

function overviewRowHtml(html, date, lineId) {
  const pattern = new RegExp(
    `<tr[^>]*data-daily-line="${lineId}"[^>]*data-date="${date}"[^>]*>[\\s\\S]*?</tr>`,
  );
  const match = html.match(pattern);
  assert.ok(match, `missing daily overview row ${date} ${lineId}`);
  return match[0];
}

test("escapeHtml escapes markup and quotes; safeUrl rejects non-http links", () => {
  assert.equal(
    escapeHtml(`<img src=x onerror="alert('x')"> & more`),
    "&lt;img src=x onerror=&quot;alert(&#39;x&#39;)&quot;&gt; &amp; more",
  );
  assert.equal(escapeHtml(null), "");
  assert.equal(escapeHtml(0), "0");
  assert.equal(safeUrl("https://github.com/x"), "https://github.com/x");
  assert.equal(safeUrl("javascript:alert(1)"), "");
  assert.equal(safeUrl(null), "");
});

test("statusBadge renders every state with a class, data-state, and label", () => {
  const expected = [
    ["good", "badge--good", "Good"],
    ["warn", "badge--warn", "Warning"],
    ["bad", "badge--bad", "Failed"],
    ["running", "badge--running", "Running"],
    ["unknown", "badge--unknown", "Unknown"],
    ["not_scheduled", "badge--not-scheduled", "Not scheduled"],
    ["missed", "badge--missed", "Missed"],
    ["conditional", "badge--conditional", "Conditional"],
  ];
  for (const [state, badgeClass, label] of expected) {
    const html = statusBadge(state);
    assert.ok(
      html.includes(`class="badge ${badgeClass}"`),
      `${state} class`,
    );
    assert.ok(html.includes(`data-state="${state}"`), `${state} data-state`);
    assert.ok(html.includes(`>${label}</span>`), `${state} label`);
  }
  assert.match(statusBadge("pass"), /badge--good/);
  assert.match(statusBadge("weird"), /badge--unknown/);
  assert.match(statusBadge("good", "Success"), />Success<\/span>/);
  assert.ok(statusBadge("good", "<b>").includes("&lt;b&gt;"));
});

test("formatting helpers handle values and missing data", () => {
  assert.equal(formatDuration(42.0), "42m");
  assert.equal(formatDuration(97.83), "1h 38m");
  assert.equal(formatDuration(120), "2h");
  assert.equal(formatDuration(0.5), "30s");
  assert.equal(formatDuration(0), "0m");
  assert.equal(formatDuration(59.7), "1h");
  assert.equal(formatDuration(null), "—");
  assert.equal(formatDuration(undefined), "—");
  assert.equal(formatDuration("nope"), "—");
  assert.equal(formatPercent(50.0), "50.0%");
  assert.equal(formatPercent(71.4), "71.4%");
  assert.equal(formatPercent(100), "100.0%");
  assert.equal(formatPercent(null), "—");
  assert.equal(formatPercent(1, 3), "33.3%");
  assert.equal(formatPercent(0, 0), "—");
  assert.equal(formatElapsed(45.5), "46s");
  assert.equal(formatElapsed(120), "2m");
  assert.equal(formatElapsed(null), "—");
});

test("formatDateTime renders Asia/Shanghai wall time", () => {
  assert.equal(formatDateTime("2026-12-23T16:05:00Z"), "2026-12-24 00:05");
  assert.equal(formatDateTime("2026-12-23T15:59:00Z"), "2026-12-23 23:59");
  assert.equal(formatDateTime("not-a-date"), "—");
  assert.equal(formatDateTime(null), "—");
});

test("renderLineCards shows labels, latest runs, rates, and the build tag", () => {
  const status = makeStatus();
  const html = renderLineCards(status.health.summary, {
    workflows: status.workflows,
    matrix: status.job_status_matrix,
  });

  const npu = cardHtml(html, "npu_nightly");
  assert.match(npu, /line-card--bad/);
  assert.match(npu, /Nightly Test \(NPU\)/);
  assert.match(npu, /Pass rate/);
  assert.match(npu, /50\.0%/);
  assert.match(npu, /1 \/ 2 runs/);
  assert.match(npu, /1 fail/);
  assert.match(npu, /run 51104596975/);
  assert.match(npu, /actions\/runs\/51104596975/);
  assert.match(npu, /2026-12-24 00:05/);
  assert.match(npu, /rel="noopener"/);

  const image = cardHtml(html, "npu_image");
  assert.match(image, /line-card--build/);
  assert.match(image, /line-card__label">Image build/);
  assert.match(image, /Build success rate/);
  assert.doesNotMatch(image, /Pass rate/);
  assert.match(image, /100\.0%/);
  assert.match(image, /1 \/ 1 builds/);
  assert.match(image, /Release Docker Images Nightly \(NPU\)/);

  const pr = cardHtml(html, "npu_nightly_pr");
  assert.match(pr, /line-card--good/);
  assert.match(pr, /1 pass/);
  assert.match(pr, /100\.0%/);
});

test("renderLineCards derives states from summary and matrix context", () => {
  const status = makeStatus();
  const summary = status.health.summary;
  const full = renderLineCards(summary, {
    workflows: status.workflows,
    matrix: status.job_status_matrix,
  });
  assert.match(cardHtml(full, "nv_nightly"), /line-card--running/);
  assert.match(cardHtml(full, "nv_nightly"), /Running/);
  assert.match(cardHtml(full, "nv_weekly"), /line-card--warn/);
  assert.match(cardHtml(full, "nv_weekly"), /Warning/);
  assert.match(cardHtml(full, "nv_pr"), /line-card--unknown/);
  assert.match(
    cardHtml(full, "nv_pr"),
    /No valid scheduled run in this window/,
  );

  const missedMatrix = {
    columns: DATES,
    rows: [
      {
        line_id: "nv_pr",
        suite: "pr-test-nvidia",
        cells: [{ date: "2026-12-24", state: "missing" }],
      },
    ],
  };
  const missed = renderLineCards(summary, {
    workflows: status.workflows,
    matrix: missedMatrix,
  });
  assert.match(cardHtml(missed, "nv_pr"), /line-card--missed/);
  assert.match(cardHtml(missed, "nv_pr"), /Missed/);

  const notScheduledMatrix = {
    columns: DATES,
    rows: [
      {
        line_id: "nv_pr",
        suite: "pr-test-nvidia",
        cells: [{ date: "2026-12-24", state: "not_scheduled" }],
      },
    ],
  };
  const notScheduled = renderLineCards(summary, {
    workflows: status.workflows,
    matrix: notScheduledMatrix,
  });
  assert.match(
    cardHtml(notScheduled, "nv_pr"),
    /line-card--not-scheduled/,
  );
  assert.match(cardHtml(notScheduled, "nv_pr"), /Not scheduled/);

  const evil = renderLineCards({
    npu_nightly: {
      label: '<img src=x onerror="alert(1)">',
      kind: "test",
      total_runs: 0,
      passed: 0,
      failed: 0,
      other: 0,
      in_progress: 0,
      pass_rate: null,
      latest: null,
      streak: { type: "none", count: 0 },
    },
  });
  assert.ok(!evil.includes("<img"));
  assert.match(evil, /&lt;img src=x onerror=&quot;alert\(1\)&quot;&gt;/);
  assert.match(renderLineCards(null), /state--empty/);
});

test("renderDailyTable lists every date and keeps build / unknown tests as dashes", () => {
  const status = makeStatus();
  const html = renderDailyTable(status);

  for (const date of DATES) {
    assert.ok(html.includes(`datetime="${date}"`), `missing date ${date}`);
  }
  assert.match(html, /Nightly Test \(NPU\)/);
  assert.match(html, /Release Docker Images Nightly \(NPU\)/);
  assert.match(html, /data-line-id="npu_image"[^>]*>Release Docker Images/);
  assert.match(html, /Image build/);

  const failCell = dailyCell(html, "2026-12-24", "npu_nightly");
  assert.match(failCell, /3 passed/);
  assert.match(failCell, /1 failed/);
  assert.match(failCell, /0 skipped/);
  assert.match(failCell, /Tests: 59\/60/);
  assert.match(failCell, /1 job without counts/);
  assert.match(failCell, /data-select-run="51104596975"/);
  assert.match(failCell, /data-select-line="npu_nightly"/);

  const passCell = dailyCell(html, "2026-12-23", "npu_nightly");
  assert.match(passCell, /Tests: 30\/30/);

  const invalidCell = dailyCell(html, "2026-12-21", "npu_nightly");
  assert.match(invalidCell, /Tests: —/);

  const buildCell = dailyCell(html, "2026-12-23", "npu_image");
  assert.match(buildCell, /Tests: —/);
  assert.doesNotMatch(buildCell, /Tests: \d/);
  assert.match(buildCell, /2 passed/);

  const runningCell = dailyCell(html, "2026-12-24", "nv_nightly");
  assert.match(runningCell, /badge--running/);

  const emptyCell = dailyCell(html, "2026-12-18", "npu_nightly");
  assert.match(emptyCell, />—</);

  assert.match(renderDailyTable({ health: { daily: [] } }), /state--empty/);
  assert.match(renderDailyTable(null), /state--empty/);
});

test("renderRunJobs shows failed files, exit codes, links, and unknown-test dashes", () => {
  const html = renderRunJobs(makeFailRunDetail());

  assert.match(html, /pr-test-npu \/ pr-gate/);
  assert.match(html, /test\/registered\/npu\/test_fail\.py/);
  assert.match(html, /exit code 137/);
  assert.match(html, /test\/registered\/npu\/test_timeout\.py/);
  assert.match(html, /timeout 1800s/);
  assert.match(html, /Test Summary 29\/30 does not match TIMINGS 1\/2/);
  assert.match(html, /29\/30/);
  assert.match(html, /Failure/);
  assert.match(html, /1h 43m/);
  assert.match(html, /job-row--failed/);
  assert.match(html, /test\/registered\/npu\/test_ok_a\.py/);
  assert.match(html, /2 test files/);
  assert.match(html, /2 failed files/);
  assert.match(html, /Conditional/);
  assert.match(html, /rel="noopener"/);

  const failed = jobRowHtml(html, 2003);
  assert.match(failed, /actions\/runs\/51104596975\/job\/2003/);
  assert.match(failed, /data-hardware="a3"/);

  const multi = jobRowHtml(html, 2004);
  assert.match(multi, /multi-node-poc-accuracy-odd-day/);
  assert.match(multi, /deepseek_v4_flash_w8a8/);
  assert.match(multi, />—</);
  assert.match(multi, /No link/);

  const gate = jobRowHtml(html, 2001);
  assert.match(gate, /log unavailable/);
});

test("renderRunJobs marks build-line jobs and applies hardware / only-failed filters", () => {
  const detail = makeFailRunDetail();
  const filtered = renderRunJobs(detail, {
    hardware: "a3",
    onlyFailed: true,
  });
  assert.match(filtered, /Showing 1 of 4 jobs/);
  assert.match(filtered, /Hardware: A3/);
  assert.match(filtered, /only failed \/ abnormal/);
  assert.match(filtered, /data-job-id="2003"/);
  assert.doesNotMatch(filtered, /data-job-id="2002"/);
  assert.doesNotMatch(filtered, /data-job-id="2001"/);
  assert.doesNotMatch(filtered, /No jobs match the current filters/);

  const build = renderRunJobs(makeBuildRunDetail());
  assert.match(build, /release-docker \/ build amd64-a3/);
  assert.match(build, /merge multi-arch manifest/);
  assert.match(build, /2 jobs/);
  const buildRow = jobRowHtml(build, 3001);
  assert.match(buildRow, /20m/);
  assert.match(buildRow, />—</);
  assert.doesNotMatch(buildRow, /details/);
  assert.match(jobRowHtml(build, 3002), /No link/);

  assert.match(renderRunJobs({ run_id: 1, jobs: [] }), /state--empty/);
  assert.match(renderRunJobs(null), /state--empty/);
  const a5Jobs = renderRunJobs(detail, { hardware: "a5" });
  assert.match(a5Jobs, /Showing 1 of 4 jobs · Hardware: A5/);
  assert.match(jobRowHtml(a5Jobs, 2004), /No link/);
  assert.match(
    renderRunJobs(detail, { hardware: "950" }),
    /No jobs match the current filters/,
  );
});

test("applyFilters filters matrix rows by line, hardware, and abnormal cells", () => {
  const rows = makeStatus().job_status_matrix.rows;
  const ids = (list) =>
    list.map(
      (row) =>
        `${row.line_id}:${row.suite}${row.case ? `:${row.case}` : ""}`,
    );

  assert.equal(applyFilters(rows, {}).length, 5);
  assert.deepEqual(ids(applyFilters(rows, { hardware: "a3" })), [
    "npu_nightly:nightly-test-1-npu-a3",
    "npu_image:build amd64-a3",
    "npu_nightly_pr:nightly-test-1-npu-a3",
  ]);
  assert.deepEqual(ids(applyFilters(rows, { onlyFailed: true })), [
    "npu_nightly:nightly-test-1-npu-a3",
    "npu_image:build amd64-a3",
    "npu_image:merge multi-arch manifest",
  ]);
  assert.deepEqual(ids(applyFilters(rows, { line: "npu_nightly" })), [
    "npu_nightly:nightly-test-1-npu-a3",
    "npu_nightly:multi-node-poc-accuracy-odd-day:deepseek_v4_flash_w8a8",
  ]);
  assert.deepEqual(
    ids(applyFilters(rows, { line: "npu_image", hardware: "a3", onlyFailed: true })),
    ["npu_image:build amd64-a3"],
  );
  assert.deepEqual(
    ids(applyFilters(rows, { onlyFailed: true, hardware: "a3" })),
    ["npu_nightly:nightly-test-1-npu-a3", "npu_image:build amd64-a3"],
  );
  assert.deepEqual(
    applyFilters(rows, { hardware: "a5" }).map((row) => row.suite),
    ["multi-node-poc-accuracy-odd-day"],
  );
  assert.deepEqual(applyFilters(rows, { hardware: "950" }), []);
  assert.deepEqual(applyFilters(null, {}), []);
});

test("applyFilters filters job rows by hardware and only-failed", () => {
  const jobs = makeFailRunDetail().jobs;
  const ids = (list) => list.map((job) => job.id);
  assert.deepEqual(ids(applyFilters(jobs, {})), [2001, 2002, 2003, 2004]);
  assert.deepEqual(ids(applyFilters(jobs, { hardware: "a3" })), [2002, 2003]);
  assert.deepEqual(ids(applyFilters(jobs, { onlyFailed: true })), [2003]);
  assert.deepEqual(
    ids(applyFilters(jobs, { hardware: "a3", onlyFailed: true })),
    [2003],
  );
  assert.deepEqual(ids(applyFilters(jobs, { hardware: "a5" })), [2004]);
  assert.deepEqual(ids(applyFilters(jobs, { hardware: "950" })), []);
});

test("renderMatrix distinguishes conditional and missing cells with row metadata", () => {
  const status = makeStatus();
  const html = renderMatrix(status.job_status_matrix, {
    lineLabels: {
      npu_nightly: "Nightly Test (NPU)",
      npu_image: "Release Docker Images Nightly (NPU)",
    },
  });

  assert.match(html, /<table class="matrix-table">/);
  for (const date of DATES) {
    assert.ok(html.includes(`datetime="${date}"`), `missing matrix date ${date}`);
  }
  assert.match(html, /cell--pass/);
  assert.match(html, /cell--fail/);
  assert.match(html, /cell--conditional/);
  assert.match(html, /data-state="conditional"[^>]*>Conditional</);
  assert.match(html, /cell--missing/);
  assert.match(html, /data-state="missing"[^>]*>Missing</);
  assert.match(html, /cell--not-scheduled/);
  assert.match(html, /data-state="not_scheduled"[^>]*>Not scheduled</);
  assert.match(html, /multi-node-poc-accuracy-odd-day/);
  assert.match(html, /deepseek_v4_flash_w8a8/);
  assert.match(html, /build amd64-a3/);
  assert.match(html, /Nightly Test \(NPU\)/);
  assert.match(html, /badge--conditional/);
  assert.match(html, /data-hardware="a5"/);
  assert.match(html, /59\/60/);
  assert.match(html, /25\/25/);

  assert.match(
    renderMatrix({ columns: DATES, rows: [] }, { emptyMessage: "No rows match." }),
    /No rows match\./,
  );
  assert.match(renderMatrix(null), /state--empty/);
});

test("trendSeries excludes the build line and keeps gaps for missing days", () => {
  const trend = trendSeries(makeStatus());
  assert.deepEqual(trend.labels, DATES);
  assert.deepEqual(
    trend.series.map((item) => item.line_id),
    ["npu_nightly", "npu_nightly_pr", "nv_pr", "nv_nightly", "nv_weekly"],
  );
  for (const item of trend.series) {
    assert.equal(item.kind, "test");
    assert.equal(item.data.length, DATES.length);
    assert.equal(item.counts.length, DATES.length);
    assert.ok(
      item.data.every((value) => value === null || typeof value === "number"),
    );
  }
  const byId = Object.fromEntries(
    trend.series.map((item) => [item.line_id, item]),
  );
  assert.deepEqual(byId.npu_nightly.data, [
    null, null, null, null, null, 100, 0,
  ]);
  assert.deepEqual(byId.npu_nightly.counts[5], { passed: 1, failed: 0 });
  assert.deepEqual(byId.npu_nightly.counts[6], { passed: 0, failed: 1 });
  assert.deepEqual(byId.npu_nightly_pr.data, [
    null, null, null, null, null, null, 100,
  ]);
  assert.deepEqual(byId.nv_nightly.data, [
    null, null, null, null, null, null, null,
  ]);
  assert.deepEqual(byId.nv_weekly.data, [
    null, null, null, null, 0, 100, 100,
  ]);
  assert.ok(!trend.series.some((item) => item.line_id === "npu_image"));
  assert.deepEqual(trendSeries(null), { labels: [], series: [] });
});

test("lineRuns and pickLatestValidRun select the newest valid scheduled run", () => {
  const status = makeStatus();
  const runs = lineRuns(status, "npu_nightly");
  assert.deepEqual(
    runs.map((run) => run.run_id),
    [FAIL_RUN, PASS_RUN, INVALID_RUN],
  );
  assert.equal(pickLatestValidRun(runs).run_id, FAIL_RUN);

  const prRuns = lineRuns(status, "npu_nightly_pr");
  assert.equal(prRuns.length, 1);
  assert.equal(pickLatestValidRun(prRuns).run_id, PR_RUN);

  const runningRuns = lineRuns(status, "nv_nightly");
  assert.equal(pickLatestValidRun(runningRuns).run_id, RUNNING_RUN);

  assert.equal(pickLatestValidRun([]), null);
  assert.equal(
    pickLatestValidRun([{ run_id: 1, valid: false, event: "schedule" }]),
    null,
  );
  assert.deepEqual(lineRuns(status, "nv_pr"), []);
  assert.deepEqual(lineRuns(null, "npu_nightly"), []);
});

test("renderRunSummary reports run state, timing, counts, and links", () => {
  const html = renderRunSummary(makeFailRunDetail(), FAIL_RUN_RECORD, {
    lineLabel: "Nightly Test (NPU)",
  });
  assert.match(html, /Run 51104596975/);
  assert.match(html, /Nightly Test \(NPU\)/);
  assert.match(html, /badge--bad/);
  assert.match(html, /Failure/);
  assert.match(html, /Created 2026-12-24 00:05 Asia\/Shanghai/);
  assert.match(html, /Duration 7h 1m/);
  assert.match(html, /Jobs: 3 succeeded · 1 failed/);
  assert.match(html, /Tests: 59\/60 · 1 job without counts/);
  assert.match(html, /Head c23de43/);
  assert.match(html, /actions\/runs\/51104596975/);
  assert.match(html, /rel="noopener"/);
  assert.doesNotMatch(html, /No valid jobs/);

  assert.match(renderRunSummary(null, null), /state--empty/);

  const build = renderRunSummary(makeBuildRunDetail(), null, {
    lineLabel: "Release Docker Images Nightly (NPU)",
  });
  assert.match(build, /Run 51104597000/);
  assert.match(build, /Jobs: 2 succeeded · 0 failed/);
  assert.match(build, /Tests: —/);
  assert.match(build, /No link/);

  const invalidRecord = { ...FAIL_RUN_RECORD, valid: false };
  assert.match(renderRunSummary(null, invalidRecord, {}), /No valid jobs/);
});

test("renderWarnings, renderExplanationLines, and renderBanner escape content", () => {
  const warnings = renderWarnings([
    {
      code: "LOG_FETCH_FAILED",
      message: "job 2004: <script>alert(1)</script>",
      source: "npu_nightly",
      at: "2026-12-25T00:00:00Z",
    },
  ]);
  assert.match(warnings, /banner--warning/);
  assert.match(warnings, /LOG_FETCH_FAILED/);
  assert.ok(warnings.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
  assert.ok(!warnings.includes("<script>"));
  assert.match(warnings, /npu_nightly/);
  assert.match(warnings, /2026-12-25 08:00/);
  assert.equal(renderWarnings([]), "");
  assert.equal(renderWarnings(null), "");
  assert.equal(renderWarnings([{}]), "");

  const lines = renderExplanationLines(makeStatus().workflows);
  assert.match(lines, /Nightly Test \(NPU\)/);
  assert.match(lines, /<code>npu_image<\/code>/);
  assert.match(lines, /image build line/);
  assert.match(lines, /test line/);
  assert.equal(renderExplanationLines(null), "");
  const evil = renderExplanationLines({
    x: { label: "<b>bad</b>", kind: "test" },
  });
  assert.ok(!evil.includes("<b>"));

  const banner = renderBanner(
    "error",
    "Snapshot unavailable",
    "HTTP 404 <missing>",
    '<button type="button" data-retry-status>Retry</button>',
  );
  assert.match(banner, /banner--error/);
  assert.match(banner, /Snapshot unavailable/);
  assert.match(banner, /HTTP 404 &lt;missing&gt;/);
  assert.match(banner, /data-retry-status/);
  assert.match(renderBanner("bogus", "", ""), /banner--info/);
});

test("multi-run days aggregate by run count and keep both run buttons", () => {
  const status = makeStatus();
  const day24 = status.health.daily.find((entry) => entry.date === "2026-12-24");
  const extraPass = makeRun(51104596977, {
    created_at: "2026-12-23T20:05:00Z",
  });
  day24.workflows.npu_nightly.runs.push(extraPass);
  day24.workflows.npu_nightly.run_count = 2;

  const trend = trendSeries(status);
  const npu = trend.series.find((item) => item.line_id === "npu_nightly");
  assert.equal(npu.data[6], 50);
  assert.deepEqual(npu.counts[6], { passed: 1, failed: 1 });

  const html = renderDailyTable(status);
  const cell = dailyCell(html, "2026-12-24", "npu_nightly");
  assert.match(cell, /data-select-run="51104596975"/);
  assert.match(cell, /data-select-run="51104596977"/);
  assert.match(cell, />run 1</);
  assert.match(cell, />run 2</);

  const runs = lineRuns(status, "npu_nightly");
  assert.deepEqual(
    runs.slice(0, 2).map((run) => run.run_id),
    [51104596977, FAIL_RUN],
  );
  assert.equal(pickLatestValidRun(runs).run_id, 51104596977);
});


/* --- review-fix coverage ------------------------------------------------- */

function coverageEntry(overrides = {}) {
  return {
    label: "Line",
    url: "https://github.com/sgl-project/sglang/actions/workflows/line.yml",
    kind: "test",
    total_runs: 0,
    passed: 0,
    failed: 0,
    other: 0,
    in_progress: 0,
    pass_rate: null,
    latest: null,
    streak: { type: "none", count: 0 },
    ...overrides,
  };
}

function matrixRowHtml(html, suite) {
  const rows = html.match(/<tr class="matrix-row[^>]*>[\s\S]*?<\/tr>/g) || [];
  const match = rows.find((row) => row.includes(suite));
  assert.ok(match, `missing matrix row for ${suite}`);
  return match;
}

test("renderLineCards surfaces slot coverage and missed slots instead of Unknown", () => {
  const workflows = makeStatus().workflows;
  const summary = {
    npu_nightly: coverageEntry({
      label: "Nightly Test (NPU)",
      kind: "test",
      total_runs: 2,
      passed: 1,
      failed: 1,
      pass_rate: 50.0,
      latest: latestRecord(FAIL_RUN, {
        conclusion: "failure",
        created_at: "2026-12-23T16:05:00Z",
      }),
      streak: { type: "fail", count: 1 },
      slot_coverage: {
        expected: 14,
        met: 12,
        missed: 2,
        pending: 0,
        missed_slots: [
          { scheduled_at: "2026-12-17T16:00:00Z", local_date: "2026-12-18" },
          { scheduled_at: "2026-12-18T16:00:00Z", local_date: "2026-12-19" },
        ],
        pending_slots: [],
      },
    }),
    npu_nightly_pr: coverageEntry({
      label: "Nightly PR Test (NPU)",
      kind: "test",
      total_runs: 14,
      passed: 14,
      pass_rate: 100.0,
      latest: latestRecord(PR_RUN, { created_at: "2026-12-23T20:05:00Z" }),
      streak: { type: "pass", count: 14 },
      slot_coverage: {
        expected: 28,
        met: 25,
        missed: 2,
        pending: 1,
        missed_slots: [
          { scheduled_at: "2026-12-10T20:00:00Z", local_date: "2026-12-11" },
          { scheduled_at: "2026-12-11T20:00:00Z", local_date: "2026-12-12" },
        ],
        pending_slots: [
          { scheduled_at: "2026-12-24T08:00:00Z", local_date: "2026-12-24" },
        ],
      },
    }),
    nv_pr: coverageEntry({
      label: "PR Test Base",
      kind: "test",
      slot_coverage: {
        expected: 28,
        met: 27,
        missed: 1,
        pending: 0,
        missed_slots: [
          { scheduled_at: "2026-12-23T11:00:00Z", local_date: "2026-12-24" },
        ],
        pending_slots: [],
      },
    }),
    nv_nightly: coverageEntry({
      label: "Nightly Test (Nvidia)",
      kind: "test",
      slot_coverage: {
        expected: 7,
        met: 0,
        missed: 0,
        pending: 7,
        missed_slots: [],
        pending_slots: [{ scheduled_at: "2026-12-24T14:00:00Z", local_date: "2026-12-24" }],
      },
    }),
    nv_weekly: coverageEntry({
      label: "Weekly Test (Nvidia)",
      kind: "test",
      slot_coverage: {
        expected: 1,
        met: 0,
        missed: 0,
        pending: 1,
        missed_slots: [],
        pending_slots: [{ scheduled_at: "2026-12-27T00:00:00Z", local_date: "2026-12-27" }],
      },
    }),
  };

  const html = renderLineCards(summary, { workflows, matrix: { rows: [] } });

  // Latest failed run stays bad, and the missed slots are still visible.
  const npu = cardHtml(html, "npu_nightly");
  assert.match(npu, /line-card--bad/);
  assert.match(npu, /Slots met: 12 \/ 14/);
  assert.match(npu, /Missed slots: 2/);
  assert.match(npu, /2026-12-18 00:00/);
  assert.match(npu, /2026-12-19 00:00/);

  // A clean successful latest run with missed slots is at least warn, never good.
  const pr = cardHtml(html, "npu_nightly_pr");
  assert.match(pr, /line-card--warn/);
  assert.match(pr, /Slots met: 25 \/ 28/);
  assert.match(pr, /1 slot pending/);
  assert.match(pr, /Missed slots: 2/);
  assert.match(pr, /2026-12-11 04:00/);
  assert.match(pr, /2026-12-12 04:00/);

  // No latest run + missed slots -> missed, not Unknown.
  const nvPr = cardHtml(html, "nv_pr");
  assert.match(nvPr, /line-card--missed/);
  assert.match(nvPr, /data-state="missed"/);
  assert.match(nvPr, /Missed slots: 1/);
  assert.match(nvPr, /2026-12-23 19:00/);
  assert.doesNotMatch(nvPr, /line-card--unknown/);

  // Expected slots that are only pending (no missed) -> not scheduled, not Unknown.
  for (const lineId of ["nv_nightly", "nv_weekly"]) {
    const card = cardHtml(html, lineId);
    assert.match(card, /line-card--not-scheduled/);
    assert.match(card, /Not scheduled/);
    assert.doesNotMatch(card, /Unknown/);
  }
  assert.match(cardHtml(html, "nv_nightly"), /7 slots pending/);
});

test("renderDailyTable surfaces missed slots and hides zero job counts when jobs are missing", () => {
  const status = makeStatus();
  const day24 = status.health.daily.find((entry) => entry.date === "2026-12-24");
  const day18 = status.health.daily.find((entry) => entry.date === "2026-12-18");
  assert.ok(day24 && day18);

  // Job-list fetch failed for this run: run exists, but no jobs were recorded.
  Object.assign(day24.workflows.npu_nightly_pr, {
    jobs_passed: 0,
    jobs_failed: 0,
    jobs_skipped: 0,
    jobs_total: 0,
    slot_coverage: {
      expected: 2,
      met: 1,
      missed: 1,
      pending: 0,
      missed_slots: [
        { scheduled_at: "2026-12-24T08:00:00Z", local_date: "2026-12-24" },
      ],
      pending_slots: [],
    },
  });
  // A day with no run still reports its missed slot instead of only a dash.
  day18.workflows.npu_nightly.slot_coverage = {
    expected: 1,
    met: 0,
    missed: 1,
    pending: 0,
    missed_slots: [
      { scheduled_at: "2026-12-17T16:00:00Z", local_date: "2026-12-18" },
    ],
    pending_slots: [],
  };

  const html = renderDailyTable(status);

  const prCell = dailyCell(html, "2026-12-24", "npu_nightly_pr");
  assert.match(prCell, /Missed slots: 1/);
  assert.match(prCell, /2026-12-24 16:00/);
  assert.match(prCell, /Jobs: —/);
  assert.doesNotMatch(prCell, /0 passed/);
  assert.doesNotMatch(prCell, /0 failed/);
  assert.doesNotMatch(prCell, /0 skipped/);
  assert.doesNotMatch(prCell, /Jobs: 0/);

  const emptyCell = dailyCell(html, "2026-12-18", "npu_nightly");
  assert.match(emptyCell, /is-empty/);
  assert.match(emptyCell, /Missed slots: 1/);
  assert.match(emptyCell, /2026-12-18 00:00/);

  // A normal day keeps its job counts.
  const normalCell = dailyCell(html, "2026-12-24", "npu_nightly");
  assert.match(normalCell, /Jobs: 3 passed/);
  assert.doesNotMatch(normalCell, /Jobs: —/);

  // The JOB_FETCH_FAILED warning remains visible through the warnings renderer.
  const warnings = renderWarnings([
    {
      code: "JOB_FETCH_FAILED",
      message: "Failed to fetch jobs for run 51104597001 on line 'npu_nightly_pr': boom",
      source: "npu_nightly_pr",
      at: "2026-12-25T00:00:00Z",
    },
  ]);
  assert.match(warnings, /JOB_FETCH_FAILED/);
  assert.match(warnings, /Failed to fetch jobs for run 51104597001/);
});

test("renderMatrix flags persistent failures and leaves single or stable rows unmarked", () => {
  const dates = ["2026-12-18", "2026-12-19", "2026-12-20", "2026-12-21"];
  const pass = (date) => matrixCell(date, "pass");
  const fail = (date) => matrixCell(date, "fail");
  const row = (suite, cells, extra = {}) => ({
    line_id: "npu_nightly",
    suite,
    case: null,
    kind: "test",
    hardware: "a3",
    conditional: false,
    cells,
    ...extra,
  });
  const matrix = {
    window_days: 4,
    columns: dates,
    rows: [
      row("persistent-three", [fail(dates[0]), fail(dates[1]), fail(dates[2]), pass(dates[3])], {
        failure_count: 3,
        trailing_fail_streak: 0,
        persistent_failure: true,
      }),
      row("trailing-two", [pass(dates[0]), pass(dates[1]), fail(dates[2]), fail(dates[3])], {
        failure_count: 2,
        trailing_fail_streak: 2,
        persistent_failure: true,
      }),
      row("single-fail", [fail(dates[0]), pass(dates[1]), pass(dates[2]), pass(dates[3])], {
        failure_count: 1,
        trailing_fail_streak: 0,
        persistent_failure: false,
      }),
      row("stable-pass", [pass(dates[0]), pass(dates[1]), pass(dates[2]), pass(dates[3])], {
        failure_count: 0,
        trailing_fail_streak: 0,
        persistent_failure: false,
      }),
    ],
  };

  const html = renderMatrix(matrix);

  const persistent = matrixRowHtml(html, "persistent-three");
  assert.match(persistent, /matrix-row--persistent/);
  assert.match(persistent, /data-persistent="true"/);
  assert.match(persistent, /Persistent failure \(3 fails\)/);

  const trailing = matrixRowHtml(html, "trailing-two");
  assert.match(trailing, /matrix-row--persistent/);
  assert.match(trailing, /Persistent failure \(2 fails\)/);

  const single = matrixRowHtml(html, "single-fail");
  assert.doesNotMatch(single, /matrix-row--persistent/);
  assert.match(single, /data-persistent="false"/);
  assert.doesNotMatch(single, /Persistent failure/);

  const stable = matrixRowHtml(html, "stable-pass");
  assert.doesNotMatch(stable, /matrix-row--persistent/);
  assert.match(stable, /data-persistent="false"/);
  assert.doesNotMatch(stable, /Persistent failure/);

  // Older snapshots without the row fields derive the marker from fail cells.
  const legacy = {
    window_days: 4,
    columns: dates,
    rows: [
      row("derived-fails", [fail(dates[0]), fail(dates[1]), fail(dates[2]), fail(dates[3])]),
      row("derived-single", [fail(dates[0]), pass(dates[1]), pass(dates[2]), pass(dates[3])]),
    ],
  };
  const legacyHtml = renderMatrix(legacy);
  assert.match(matrixRowHtml(legacyHtml, "derived-fails"), /Persistent failure \(4 fails\)/);
  assert.match(matrixRowHtml(legacyHtml, "derived-fails"), /data-persistent="true"/);
  assert.match(matrixRowHtml(legacyHtml, "derived-single"), /data-persistent="false"/);
  assert.doesNotMatch(matrixRowHtml(legacyHtml, "derived-single"), /Persistent failure/);
});

test("renderRunJobs distinguishes never-fetched logs from fetched-but-unparsed logs", () => {
  const detail = makeFailRunDetail();
  detail.jobs.push(
    makeJob({
      id: 2005,
      run_id: FAIL_RUN,
      name: "nightly-test-9-npu-a3 / nightly-test-9-npu-a3 (0)",
      suite: "nightly-test-9-npu-a3",
      tests: [],
      log_available: true,
      log_parsed: false,
    }),
  );

  const html = renderRunJobs(detail);

  const gate = jobRowHtml(html, 2001);
  assert.match(gate, /log unavailable/);
  assert.doesNotMatch(gate, /log fetched/);

  const unparsed = jobRowHtml(html, 2005);
  assert.match(unparsed, /log fetched; no Test Summary\/TIMINGS/);
  assert.doesNotMatch(unparsed, /log unavailable/);
});


/* --- AMD-style presentation helpers --------------------------------------- */

function chipCoverage(overrides = {}) {
  return {
    expected: 14,
    met: 12,
    missed: 2,
    pending: 0,
    missed_slots: [
      { scheduled_at: "2026-12-17T16:00:00Z", local_date: "2026-12-18" },
      { scheduled_at: "2026-12-18T16:00:00Z", local_date: "2026-12-19" },
    ],
    pending_slots: [],
    ...overrides,
  };
}

test("renderLineChips renders compact chips with status, rate, slots, and selection", () => {
  const status = makeStatus();
  const summary = status.health.summary;
  Object.assign(summary.npu_nightly, { slot_coverage: chipCoverage() });
  Object.assign(summary.npu_nightly_pr, {
    slot_coverage: chipCoverage({
      expected: 28,
      met: 25,
      missed: 2,
      pending: 1,
      missed_slots: [
        { scheduled_at: "2026-12-10T20:00:00Z", local_date: "2026-12-11" },
        { scheduled_at: "2026-12-11T20:00:00Z", local_date: "2026-12-12" },
      ],
      pending_slots: [
        { scheduled_at: "2026-12-24T08:00:00Z", local_date: "2026-12-24" },
      ],
    }),
  });
  Object.assign(summary.npu_image, {
    slot_coverage: chipCoverage({
      expected: 7,
      met: 6,
      missed: 0,
      pending: 1,
      missed_slots: [],
      pending_slots: [
        { scheduled_at: "2026-12-24T14:00:00Z", local_date: "2026-12-24" },
      ],
    }),
  });

  const html = renderLineChips(summary, {
    workflows: status.workflows,
    matrix: status.job_status_matrix,
    selectedLine: "npu_nightly_pr",
  });

  assert.equal((html.match(/<button type="button" class="line-chip/g) || []).length, LINE_ORDER.length);
  assert.match(html, /data-line-chip/);

  const npu = chipHtml(html, "npu_nightly");
  assert.match(npu, /line-chip--bad/);
  assert.match(npu, /Pass rate/);
  assert.match(npu, /50\.0%/);
  assert.match(npu, /Slots met: 12\/14/);
  assert.match(npu, /Missed slots: 2/);
  assert.match(npu, /2026-12-18 00:00/);
  assert.match(npu, /aria-pressed="false"/);
  assert.match(npu, /badge--bad/);
  assert.match(npu, /Failed/);
  assert.doesNotMatch(npu, /is-selected/);

  const pr = chipHtml(html, "npu_nightly_pr");
  assert.match(pr, /is-selected/);
  assert.match(pr, /aria-pressed="true"/);
  assert.match(pr, /line-chip--warn/);
  assert.match(pr, /badge--warn/);
  assert.match(pr, /Warning/);
  assert.match(pr, /Slots met: 25\/28/);
  assert.match(pr, /1 slot pending/);
  assert.match(pr, /Missed slots: 2/);
  assert.match(pr, /2026-12-11 04:00/);

  const image = chipHtml(html, "npu_image");
  assert.match(image, /line-chip--build/);
  assert.match(image, /Build rate/);
  assert.match(image, /100\.0%/);
  assert.match(image, /Image build/);
  assert.match(image, /Slots met: 6\/7/);
  assert.match(image, /1 slot pending/);

  // A historical-only line with a clean latest run and missed slots is warn.
  const missedMatrix = {
    columns: DATES,
    rows: [
      {
        line_id: "nv_pr",
        suite: "pr-test-nvidia",
        cells: [{ date: "2026-12-24", state: "missing" }],
      },
    ],
  };
  const missedHtml = renderLineChips(summary, {
    workflows: status.workflows,
    matrix: missedMatrix,
  });
  const nvPr = chipHtml(missedHtml, "nv_pr");
  assert.match(nvPr, /line-chip--missed/);
  assert.match(nvPr, /Missed/);
  assert.match(nvPr, /Slot coverage: —/);
  assert.doesNotMatch(nvPr, /is-selected/);

  const evil = renderLineChips({
    npu_nightly: {
      label: '<img src=x onerror="alert(1)">',
      kind: "test",
      latest: null,
      slot_coverage: chipCoverage({
        missed_slots: [{ scheduled_at: '<b>x</b>', local_date: "" }],
      }),
    },
  });
  assert.ok(!evil.includes("<img"));
  assert.ok(!evil.includes("<b>x</b>"));
  assert.match(renderLineChips(null), /state--empty/);
});

test("overviewKpis computes latest-day KPIs and keeps unknown values as dashes", () => {
  const status = makeStatus();

  const npu = overviewKpis(status, "npu_nightly");
  assert.equal(npu.date, "2026-12-24");
  assert.equal(npu.hasRuns, true);
  assert.equal(npu.kpis.length, 6);
  const byKey = Object.fromEntries(npu.kpis.map((kpi) => [kpi.key, kpi]));
  assert.equal(byKey["jobs-passed"].value, "3/4");
  assert.equal(byKey["failed"].value, "1");
  assert.equal(byKey["failed"].tone, "bad");
  assert.equal(byKey["skip-cncl"].value, "0");
  assert.equal(byKey["tests-passed"].value, "59/60");
  assert.match(byKey["tests-passed"].sub, /1 job unknown/);
  assert.equal(byKey["pass-rate"].value, "0.0%");
  assert.equal(byKey["pass-rate"].tone, "bad");
  assert.equal(byKey["duration"].value, "7h 1m");

  const html = renderOverviewKpis(status, "npu_nightly");
  assert.match(html, /kpi-caption/);
  assert.match(html, /Nightly Test \(NPU\)/);
  assert.match(html, /latest day/);
  assert.match(html, /2026-12-24/);
  assert.match(html, /data-kpi="jobs-passed"/);
  assert.match(html, /data-kpi="pass-rate"/);
  assert.match(html, /kpi--bad/);

  // Image build line: no test counts, build rate instead of a test pass rate.
  const image = overviewKpis(status, "npu_image");
  const imageByKey = Object.fromEntries(image.kpis.map((kpi) => [kpi.key, kpi]));
  assert.equal(image.isBuild, true);
  assert.equal(imageByKey["tests-passed"].value, "—");
  assert.match(imageByKey["tests-passed"].sub, /build line/);
  assert.equal(imageByKey["pass-rate"].label, "Build Rate");
  assert.equal(imageByKey["pass-rate"].value, "100.0%");
  assert.equal(imageByKey["jobs-passed"].value, "2/2");
  assert.equal(imageByKey["duration"].value, "30m");
  assert.match(renderOverviewKpis(status, "npu_image"), /Build Rate/);

  // jobs_total == 0 with runs present: job counts are unknown, never 0.
  const unknownStatus = makeStatus();
  const day24 = unknownStatus.health.daily.find((entry) => entry.date === "2026-12-24");
  Object.assign(day24.workflows.npu_nightly, {
    jobs_passed: 0,
    jobs_failed: 0,
    jobs_skipped: 0,
    jobs_total: 0,
    tests_passed: 0,
    tests_total: 0,
    tests_known_jobs: 0,
    tests_unknown_jobs: 2,
  });
  const unknown = overviewKpis(unknownStatus, "npu_nightly");
  const unknownByKey = Object.fromEntries(unknown.kpis.map((kpi) => [kpi.key, kpi]));
  assert.equal(unknownByKey["jobs-passed"].value, "—");
  assert.equal(unknownByKey["failed"].value, "—");
  assert.equal(unknownByKey["skip-cncl"].value, "—");
  assert.equal(unknownByKey["tests-passed"].value, "—");
  assert.match(unknownByKey["jobs-passed"].title, /Job list was not fetched/);
  // Run-based pass rate and duration still come from the run records.
  assert.equal(unknownByKey["pass-rate"].value, "0.0%");
  assert.equal(unknownByKey["duration"].value, "7h 1m");

  // A line with no runs in the window shows dashes and a no-runs caption.
  const none = overviewKpis(status, "nv_pr");
  assert.equal(none.hasRuns, false);
  assert.ok(none.kpis.every((kpi) => kpi.value === "—"));
  assert.match(renderOverviewKpis(status, "nv_pr"), /no runs in this window/);
  assert.match(renderOverviewKpis(status, ""), /state--empty/);
  assert.match(renderOverviewKpis(null, "npu_nightly"), /state--empty/);
});

test("renderDailyOverview groups rows by date descending with run links and unknown rules", () => {
  const status = makeStatus();
  const html = renderDailyOverview(status, { selectedLine: "npu_nightly" });

  assert.equal((html.match(/<tr class="daily-row/g) || []).length, DATES.length * LINE_ORDER.length);
  const dateCells = html.match(/class="daily-date"[^>]*><time datetime="([^"]+)"/g) || [];
  assert.equal(dateCells.length, DATES.length);
  assert.deepEqual(
    dateCells.map((cell) => cell.match(/datetime="([^"]+)"/)[1]),
    [...DATES].reverse(),
  );
  for (const heading of [
    "Date",
    "Workflow",
    "Jobs Passed",
    "Failed",
    "Skip/<wbr>Cncl",
    "Tests Passed",
    "Pass Rate",
    "Duration",
  ]) {
    assert.ok(html.includes(heading), `missing daily column ${heading}`);
  }

  const failRow = overviewRowHtml(html, "2026-12-24", "npu_nightly");
  assert.match(failRow, /is-selected/);
  assert.match(failRow, />3</);
  assert.match(failRow, />1</);
  assert.match(failRow, />0</);
  assert.match(failRow, />59\/60</);
  assert.match(failRow, /1 job unknown/);
  assert.match(failRow, /rate--bad/);
  assert.match(failRow, />0\.0%</);
  assert.match(failRow, />7h 1m</);
  assert.match(failRow, /data-select-run="51104596975"/);
  assert.match(failRow, /data-select-line="npu_nightly"/);
  assert.match(failRow, /run #2200/);
  assert.match(failRow, /data-select-line="npu_nightly"[^>]*title="Select Nightly Test \(NPU\)"/);

  const passRow = overviewRowHtml(html, "2026-12-23", "npu_nightly");
  assert.match(passRow, />30\/30</);
  assert.match(passRow, /rate--good/);
  assert.match(passRow, />100\.0%</);
  assert.match(passRow, /run #2200/);

  const imageRow = overviewRowHtml(html, "2026-12-23", "npu_image");
  assert.match(imageRow, /Image build/);
  assert.match(imageRow, /data-select-line="npu_image"/);
  assert.match(imageRow, />2</);
  assert.match(imageRow, />—</);
  assert.doesNotMatch(imageRow, />Tests: \d/);
  assert.match(imageRow, /rate--good/);
  assert.match(imageRow, />100\.0%</);
  assert.match(imageRow, />30m</);

  // A date/line with no run renders a muted dash rather than a run chip.
  const emptyRow = overviewRowHtml(html, "2026-12-18", "npu_nightly");
  assert.match(emptyRow, /daily-row--empty/);
  assert.doesNotMatch(emptyRow, /data-select-run=/);
  assert.match(emptyRow, />—</);

  assert.match(renderDailyOverview({ health: { daily: [] } }), /state--empty/);
  assert.match(renderDailyOverview(null), /state--empty/);
});

test("renderDailyOverview surfaces missed slots, multi-run days, and invalid-run unknowns", () => {
  const status = makeStatus();
  const day24 = status.health.daily.find((entry) => entry.date === "2026-12-24");
  Object.assign(day24.workflows.npu_nightly_pr, {
    jobs_passed: 0,
    jobs_failed: 0,
    jobs_skipped: 0,
    jobs_total: 0,
    slot_coverage: {
      expected: 2,
      met: 1,
      missed: 1,
      pending: 0,
      missed_slots: [
        { scheduled_at: "2026-12-24T08:00:00Z", local_date: "2026-12-24" },
      ],
      pending_slots: [],
    },
  });

  // A second completed valid run on the same line/day changes the run-based rate.
  const extraPass = makeRun(51104596977, {
    created_at: "2026-12-23T20:05:00Z",
    duration_minutes: 60.0,
  });
  day24.workflows.npu_nightly.runs.push(extraPass);
  day24.workflows.npu_nightly.run_count = 2;

  const html = renderDailyOverview(status, { selectedLine: "npu_nightly" });

  const prRow = overviewRowHtml(html, "2026-12-24", "npu_nightly_pr");
  assert.match(prRow, /Missed slots: 1/);
  assert.match(prRow, /2026-12-24 16:00/);
  assert.match(prRow, /title="Job list was not fetched; job counts are unknown and shown as —\."/);
  assert.match(prRow, />—</);
  assert.doesNotMatch(prRow, />0</);

  const multiRow = overviewRowHtml(html, "2026-12-24", "npu_nightly");
  assert.match(multiRow, /data-select-run="51104596975"/);
  assert.match(multiRow, /data-select-run="51104596977"/);
  assert.match(multiRow, /rate--warn/);
  assert.match(multiRow, />50\.0%</);
  assert.match(multiRow, />8h 1m</);

  const invalidRow = overviewRowHtml(html, "2026-12-21", "npu_nightly");
  assert.match(invalidRow, /data-select-run="51104596990"/);
  assert.match(invalidRow, />—</);
  assert.doesNotMatch(invalidRow, /6h 42m/); // invalid run duration is not counted
  assert.doesNotMatch(invalidRow, /2m</);
  assert.doesNotMatch(invalidRow, /rate--/);

  // Missing jobs on a day with runs and the missed-slot badge share the row.
  const status14 = status;
  const day18 = status14.health.daily.find((entry) => entry.date === "2026-12-18");
  Object.assign(day18.workflows.npu_nightly, {
    runs: [],
    run_count: 0,
    slot_coverage: {
      expected: 1,
      met: 0,
      missed: 1,
      pending: 0,
      missed_slots: [
        { scheduled_at: "2026-12-17T16:00:00Z", local_date: "2026-12-18" },
      ],
      pending_slots: [],
    },
  });
  const missedRow = overviewRowHtml(
    renderDailyOverview(status14, { selectedLine: "npu_nightly" }),
    "2026-12-18",
    "npu_nightly",
  );
  assert.match(missedRow, /Missed slots: 1/);
  assert.match(missedRow, /2026-12-18 00:00/);
  assert.match(missedRow, /daily-row--empty/);
  assert.match(missedRow, />—</);
});

test("renderWarningStrip renders one collapsed degraded strip with escaped details", () => {
  const warnings = [
    {
      code: "LOG_FETCH_FAILED",
      message: "job 2004: <script>alert(1)</script>",
      source: "npu_nightly",
      at: "2026-12-25T00:00:00Z",
    },
    {
      code: "LOG_FETCH_CAPPED",
      message: "Log fetching was capped",
      source: "npu_nightly_pr",
      at: "2026-12-25T00:00:00Z",
    },
  ];
  const html = renderWarningStrip(warnings, {
    degraded: true,
    generatedAt: "2026-12-25 08:00",
    timezone: "Asia/Shanghai",
  });

  assert.match(html, /^<details class="warning-strip"/);
  assert.doesNotMatch(html, /^<details[^>]*\bopen\b/);
  assert.equal((html.match(/<details/g) || []).length, 1);
  assert.match(html, /Data warnings \(2\)/);
  assert.match(html, /Degraded snapshot/);
  assert.match(html, /LOG_FETCH_FAILED/);
  assert.match(html, /LOG_FETCH_CAPPED/);
  assert.match(html, /Source: npu_nightly/);
  assert.match(html, /2026-12-25 08:00/);
  assert.match(html, /Some logs or job details were unavailable/);
  assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
  assert.ok(!html.includes("<script>"));
  assert.doesNotMatch(html, /banner--warning/);

  assert.equal(renderWarningStrip([], { degraded: false }), "");
  assert.equal(renderWarningStrip(null, {}), "");

  const degradedOnly = renderWarningStrip([], {
    degraded: true,
    generatedAt: "2026-12-25 08:00",
  });
  assert.match(degradedOnly, /warning-strip/);
  assert.match(degradedOnly, /Degraded snapshot/);
  assert.doesNotMatch(degradedOnly, /warning-strip__list/);
  assert.match(degradedOnly, /Some logs or job details were unavailable/);

  const nonEmpty = renderWarningStrip(warnings.slice(0, 1), { degraded: false });
  assert.match(nonEmpty, /Data warnings \(1\)/);
  assert.doesNotMatch(nonEmpty, /warning-strip__tag/);
});
