/* Unit tests for the pure Nightly CI render module.
 *
 * Run with: node --test tests/js/nightly-render.test.mjs
 * The fixture models the contract shapes in docs/design/02-data-contracts.md
 * section 3 (health summary/daily with embedded RunRecord jobs,
 * job_status_matrix, and run detail jobs) with NPU lines only.
 */

import test from "node:test";
import assert from "node:assert/strict";

import {
  applyFilters,
  conclusionBadge,
  escapeHtml,
  formatConclusion,
  formatDateShort,
  formatDateTime,
  formatDuration,
  formatElapsed,
  formatHardware,
  formatPercent,
  formatTimestamp,
  formatWeekday,
  getActiveTimeZone,
  githubMenuLinks,
  hasAnyRuns,
  jobsBadge,
  lineOrder,
  lineRuns,
  lineSelectOptions,
  matrixPassTotals,
  medianDurations,
  overviewRows,
  passRateColor,
  pickDefaultRun,
  pickLatestValidRun,
  renderDailyOverviewRows,
  renderErrorAlert,
  renderJobRows,
  renderMatrix,
  renderMatrixHead,
  renderMatrixRows,
  renderMatrixSlotCoverage,
  renderRunKpis,
  renderWarnings,
  runDurationMinutes,
  runFiltersActive,
  runKpiData,
  runMatchesFilters,
  runMatchesSearch,
  runMetaTitle,
  runMetrics,
  runPass,
  runStatusBucket,
  runsForSelection,
  safeUrl,
  setActiveTimeZone,
  shortLineLabel,
  slowFactor,
  summarizeJobs,
  trendColorFor,
  trendSeries,
  workflowActionLinks,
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
const PR_FAIL = 51104597001;
const PR_PASS = 51104597002;
const PR_RUNNING = 51104597003;
const PR_CANCELLED = 51104597004;
const HEAD_SHA = "c23de43b2f8a4c6d9e1a7b3c5d8e0f2a4b6c8d1e";
const LINE_ORDER = ["npu_nightly", "npu_nightly_pr", "npu_image"];
const WORKFLOW_LABELS = {
  npu_nightly: "Nightly Test (NPU)",
  npu_nightly_pr: "Nightly PR Test (NPU)",
  npu_image: "Release Docker Images Nightly (NPU)",
};
const WORKFLOW_URLS = {
  npu_nightly:
    "https://github.com/sgl-project/sglang/actions/workflows/nightly-test-npu.yml",
  npu_nightly_pr:
    "https://github.com/sgl-project/sglang/actions/workflows/nightly-pr-test-npu.yml",
  npu_image:
    "https://github.com/sgl-project/sglang/actions/workflows/release-docker-npu-nightly.yml",
};
const LINE_KINDS = {
  npu_nightly: "test",
  npu_nightly_pr: "test",
  npu_image: "image_build",
};
const NOW_RUNNING = Date.parse("2026-12-23T03:00:00Z");

/* --- fixture builders ------------------------------------------------------- */

function jobUrl(runId, jobId) {
  return `https://github.com/sgl-project/sglang/actions/runs/${runId}/job/${jobId}`;
}

function makeJob(overrides = {}) {
  const id = overrides.id ?? 0;
  const runId = overrides.run_id ?? FAIL_RUN;
  return {
    id,
    run_id: runId,
    line_id: "npu_nightly",
    name: "suite / suite (0)",
    suite: "suite",
    partition: 0,
    case: null,
    kind: "test",
    hardware: "a3",
    conditional: false,
    status: "completed",
    conclusion: "success",
    created_at: "2026-12-23T16:06:00Z",
    started_at: "2026-12-23T16:07:00Z",
    completed_at: "2026-12-23T16:50:00Z",
    duration_minutes: 10.0,
    labels: ["self-hosted"],
    runner_name: "runner",
    html_url: jobUrl(runId, id),
    log_url: null,
    tests_passed: null,
    tests_total: null,
    tests: [],
    tests_source: null,
    failed_files: [],
    parse_warnings: [],
    log_available: false,
    log_parsed: false,
    ...overrides,
  };
}

function makeRun(runId, runNumber, overrides = {}) {
  return {
    run_id: runId,
    run_number: runNumber,
    status: "completed",
    conclusion: "success",
    event: "schedule",
    run_attempt: 1,
    head_sha: HEAD_SHA,
    display_title: "Nightly Test (NPU)",
    created_at: "2026-12-22T16:05:00Z",
    run_started_at: "2026-12-22T16:06:00Z",
    updated_at: "2026-12-22T18:00:00Z",
    html_url: `https://github.com/sgl-project/sglang/actions/runs/${runId}`,
    duration_minutes: 60.0,
    ongoing: false,
    valid: true,
    jobs: [],
    ...overrides,
  };
}

function failRunJobs() {
  return [
    makeJob({
      id: 2001,
      name: "pr-test-npu / pr-gate",
      suite: "pr-gate",
      partition: null,
      kind: "gate",
      hardware: null,
      duration_minutes: 1.0,
    }),
    makeJob({
      id: 2002,
      name: "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
      suite: "nightly-test-1-npu-a3",
      partition: 0,
      duration_minutes: 98.0,
      tests_passed: 30,
      tests_total: 30,
      tests_source: "timings",
      log_available: true,
      log_parsed: true,
      tests: [
        { file: "test/registered/npu/test_ok_a.py", passed: true, elapsed: 120 },
        { file: "test/registered/npu/test_ok_b.py", passed: true, elapsed: 45.5 },
      ],
    }),
    makeJob({
      id: 2003,
      name: "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (1)",
      suite: "nightly-test-1-npu-a3",
      partition: 1,
      conclusion: "failure",
      duration_minutes: 103.0,
      tests_passed: 29,
      tests_total: 30,
      tests_source: "timings",
      log_available: true,
      log_parsed: true,
      tests: [
        { file: "test/registered/npu/test_ok_c.py", passed: true, elapsed: 60 },
        { file: "test/registered/npu/test_fail.py", passed: false, elapsed: 42 },
      ],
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
    }),
    makeJob({
      id: 2004,
      name: "multi-node-poc-accuracy-odd-day (deepseek_v4_flash_w8a8, 1, 1, 1, test/registered/npu/test_multi.py / case)",
      suite: "multi-node-poc-accuracy-odd-day",
      case: "deepseek_v4_flash_w8a8",
      partition: null,
      kind: "multi-node",
      hardware: "a5",
      conditional: true,
      duration_minutes: 120.0,
      html_url: null,
    }),
    makeJob({
      id: 2005,
      name: "extra-b-test-1-npu-a3 / extra-b-test-1-npu-a3 (0)",
      suite: "extra-b-test-1-npu-a3",
      partition: 0,
      duration_minutes: 20.0,
      log_available: true,
      log_parsed: false,
    }),
    makeJob({
      id: 2006,
      name: "extra-c-test-1-npu-a3 / extra-c-test-1-npu-a3 (0)",
      suite: "extra-c-test-1-npu-a3",
      partition: 0,
      conclusion: "cancelled",
      duration_minutes: 3.0,
    }),
  ];
}

function passRunJobs() {
  return [
    makeJob({
      id: 2007,
      run_id: PASS_RUN,
      name: "nightly-test-1-npu-a3 / nightly-test-1-npu-a3 (0)",
      suite: "nightly-test-1-npu-a3",
      partition: 0,
      duration_minutes: 90.0,
      tests_passed: 30,
      tests_total: 30,
      tests_source: "timings",
      log_available: true,
      log_parsed: true,
      tests: [
        { file: "test/registered/npu/test_ok_a.py", passed: true, elapsed: 120 },
      ],
    }),
    makeJob({
      id: 2008,
      run_id: PASS_RUN,
      name: "nightly-perf-test-2-npu-a3 / nightly-perf-test-2-npu-a3 (0)",
      suite: "nightly-perf-test-2-npu-a3",
      partition: 0,
      kind: "perf",
      hardware: "a3",
      duration_minutes: 8.0,
      tests_passed: 5,
      tests_total: 5,
      log_available: true,
      log_parsed: true,
      tests: [],
    }),
  ];
}

function prFailJobs() {
  return [
    makeJob({
      id: 3001,
      run_id: PR_FAIL,
      line_id: "npu_nightly_pr",
      name: "pr-test-npu / extra-a-test-npu",
      suite: "extra-a-test-npu",
      partition: null,
      hardware: "a3",
      duration_minutes: 40.0,
      tests_passed: 104,
      tests_total: 104,
      tests_source: "test_summary",
      log_available: true,
      log_parsed: true,
      tests: [
        { file: "test/registered/npu/test_a.py", passed: true, elapsed: 60 },
      ],
    }),
    makeJob({
      id: 3002,
      run_id: PR_FAIL,
      line_id: "npu_nightly_pr",
      name: "pr-test-npu / pr-test-npu-finish",
      suite: "pr-test-npu-finish",
      partition: null,
      kind: "gate",
      hardware: null,
      conclusion: "failure",
      duration_minutes: 2.0,
    }),
  ];
}

function prPassJobs() {
  return [
    makeJob({
      id: 3003,
      run_id: PR_PASS,
      line_id: "npu_nightly_pr",
      name: "pr-test-npu / extra-b-test-2-npu-a3",
      suite: "extra-b-test-2-npu-a3",
      partition: null,
      hardware: "a3",
      duration_minutes: 30.0,
      tests_passed: 25,
      tests_total: 25,
      tests_source: "test_summary",
      log_available: true,
      log_parsed: true,
      tests: [
        { file: "test/registered/npu/test_b.py", passed: true, elapsed: 30 },
      ],
    }),
  ];
}

function prRunningJobs() {
  return [
    makeJob({
      id: 3004,
      run_id: PR_RUNNING,
      line_id: "npu_nightly_pr",
      name: "pr-test-npu / extra-a-test-npu",
      suite: "extra-a-test-npu",
      partition: null,
      hardware: "a3",
      duration_minutes: 12.0,
      tests_passed: 10,
      tests_total: 10,
      tests_source: "test_summary",
      log_available: true,
      log_parsed: true,
      tests: [{ file: "test/registered/npu/test_a.py", passed: true, elapsed: 30 }],
    }),
    makeJob({
      id: 3005,
      run_id: PR_RUNNING,
      line_id: "npu_nightly_pr",
      name: "pr-test-npu / extra-b-test-2-npu-a3 (0)",
      suite: "extra-b-test-2-npu-a3",
      partition: 0,
      hardware: "a3",
      status: "in_progress",
      conclusion: null,
      duration_minutes: null,
      html_url: jobUrl(PR_RUNNING, 3005),
    }),
    makeJob({
      id: 3006,
      run_id: PR_RUNNING,
      line_id: "npu_nightly_pr",
      name: "pr-test-npu / extra-c-test-2-npu-a3 (0)",
      suite: "extra-c-test-2-npu-a3",
      partition: 0,
      hardware: "a3",
      status: "queued",
      conclusion: null,
      duration_minutes: null,
      html_url: jobUrl(PR_RUNNING, 3006),
    }),
  ];
}

function prCancelledJobs() {
  return [
    makeJob({
      id: 3007,
      run_id: PR_CANCELLED,
      line_id: "npu_nightly_pr",
      name: "pr-test-npu / extra-a-test-npu",
      suite: "extra-a-test-npu",
      partition: null,
      hardware: "a3",
      duration_minutes: 30.0,
      tests_passed: 3,
      tests_total: 3,
      tests_source: "test_summary",
      log_available: true,
      log_parsed: true,
      tests: [{ file: "test/registered/npu/test_a.py", passed: true, elapsed: 30 }],
    }),
    makeJob({
      id: 3008,
      run_id: PR_CANCELLED,
      line_id: "npu_nightly_pr",
      name: "pr-test-npu / extra-b-test-2-npu-a3 (0)",
      suite: "extra-b-test-2-npu-a3",
      partition: 0,
      hardware: "a3",
      conclusion: "skipped",
      duration_minutes: 1.0,
    }),
    makeJob({
      id: 3009,
      run_id: PR_CANCELLED,
      line_id: "npu_nightly_pr",
      name: "pr-test-npu / extra-c-test-2-npu-a3 (0)",
      suite: "extra-c-test-2-npu-a3",
      partition: 0,
      hardware: "a3",
      conclusion: "cancelled",
      duration_minutes: 1.0,
    }),
  ];
}

function imageRunJobs() {
  return [
    makeJob({
      id: 4001,
      run_id: IMAGE_RUN,
      line_id: "npu_image",
      name: "release-docker / build amd64-a3",
      suite: "build amd64-a3",
      partition: null,
      kind: "build",
      hardware: "a3",
      duration_minutes: 20.0,
      tests: null,
      html_url: jobUrl(IMAGE_RUN, 4001),
    }),
    makeJob({
      id: 4002,
      run_id: IMAGE_RUN,
      line_id: "npu_image",
      name: "release-docker / merge multi-arch manifest",
      suite: "merge multi-arch manifest",
      partition: null,
      kind: "merge",
      hardware: null,
      duration_minutes: 5.0,
      tests: null,
      html_url: null,
    }),
  ];
}

function slotCoverage(overrides = {}) {
  return {
    expected: 1,
    met: 1,
    missed: 0,
    pending: 0,
    missed_slots: [],
    pending_slots: [],
    ...overrides,
  };
}

function emptyBlock(overrides = {}) {
  return { runs: [], run_count: 0, ...overrides };
}

function buildDaily() {
  const byDate = {};
  for (const date of DATES) {
    byDate[date] = {
      date,
      timezone: "Asia/Shanghai",
      workflows: {
        npu_nightly: emptyBlock(),
        npu_nightly_pr: emptyBlock(),
        npu_image: emptyBlock(),
      },
    };
  }
  byDate["2026-12-20"].workflows.npu_nightly = {
    runs: [],
    run_count: 0,
    slot_coverage: slotCoverage({
      expected: 1,
      met: 0,
      missed: 1,
      missed_slots: [
        { scheduled_at: "2026-12-19T16:00:00Z", local_date: "2026-12-20" },
      ],
    }),
  };
  byDate["2026-12-21"].workflows.npu_nightly = {
    runs: [
      makeRun(INVALID_RUN, 2480, {
        created_at: "2026-12-20T16:05:00Z",
        conclusion: "skipped",
        valid: false,
        duration_minutes: 2.0,
        jobs: [],
      }),
    ],
    run_count: 1,
    jobs_passed: 0,
    jobs_failed: 0,
    jobs_skipped: 0,
    jobs_total: 0,
    tests_passed: null,
    tests_total: null,
    tests_known_jobs: null,
    tests_unknown_jobs: 0,
  };
  byDate["2026-12-22"].workflows.npu_nightly_pr = {
    runs: [
      makeRun(PR_CANCELLED, 40, {
        line_id: "npu_nightly_pr",
        created_at: "2026-12-21T20:05:00Z",
        conclusion: "cancelled",
        duration_minutes: 2.0,
        jobs: prCancelledJobs(),
      }),
    ],
    run_count: 1,
    slot_coverage: slotCoverage({
      expected: 2,
      met: 1,
      missed: 1,
      missed_slots: [
        { scheduled_at: "2026-12-21T20:00:00Z", local_date: "2026-12-22" },
      ],
    }),
  };
  byDate["2026-12-23"].workflows.npu_nightly = {
    runs: [
      makeRun(PASS_RUN, 2488, {
        created_at: "2026-12-22T16:05:00Z",
        duration_minutes: 98.0,
        jobs: passRunJobs(),
      }),
    ],
    run_count: 1,
  };
  byDate["2026-12-23"].workflows.npu_nightly_pr = {
    runs: [
      makeRun(PR_RUNNING, 42, {
        line_id: "npu_nightly_pr",
        created_at: "2026-12-23T02:05:00Z",
        run_started_at: "2026-12-23T02:00:00Z",
        status: "in_progress",
        conclusion: null,
        ongoing: true,
        duration_minutes: null,
        jobs: prRunningJobs(),
      }),
    ],
    run_count: 1,
  };
  byDate["2026-12-23"].workflows.npu_image = {
    runs: [
      makeRun(IMAGE_RUN, 1495, {
        line_id: "npu_image",
        created_at: "2026-12-23T14:05:00Z",
        duration_minutes: 30.0,
        jobs: imageRunJobs(),
      }),
    ],
    run_count: 1,
  };
  byDate["2026-12-24"].workflows.npu_nightly = {
    runs: [
      makeRun(FAIL_RUN, 2500, {
        created_at: "2026-12-23T16:05:00Z",
        conclusion: "failure",
        duration_minutes: 420.5,
        jobs: failRunJobs(),
      }),
    ],
    run_count: 1,
  };
  byDate["2026-12-24"].workflows.npu_nightly_pr = {
    runs: [
      makeRun(PR_FAIL, 44, {
        line_id: "npu_nightly_pr",
        created_at: "2026-12-24T08:05:00Z",
        conclusion: "failure",
        duration_minutes: 51.0,
        jobs: prFailJobs(),
      }),
      makeRun(PR_PASS, 43, {
        line_id: "npu_nightly_pr",
        created_at: "2026-12-23T20:05:00Z",
        duration_minutes: 36.0,
        jobs: prPassJobs(),
      }),
    ],
    run_count: 2,
  };
  byDate["2026-12-24"].workflows.npu_image = {
    runs: [],
    run_count: 0,
    slot_coverage: slotCoverage({
      expected: 1,
      met: 0,
      pending: 1,
      pending_slots: [
        { scheduled_at: "2026-12-24T14:00:00Z", local_date: "2026-12-24" },
      ],
    }),
  };
  return DATES.map((date) => byDate[date]);
}

function makeSummary() {
  return {
    npu_nightly: {
      label: WORKFLOW_LABELS.npu_nightly,
      url: WORKFLOW_URLS.npu_nightly,
      kind: "test",
      total_runs: 2,
      passed: 1,
      failed: 1,
      other: 0,
      in_progress: 0,
      pass_rate: 50.0,
      latest: runRecord(FAIL_RUN),
      streak: { type: "fail", count: 1 },
      slot_coverage: slotCoverage({
        expected: 7,
        met: 5,
        missed: 1,
        pending: 1,
        missed_slots: [
          { scheduled_at: "2026-12-19T16:00:00Z", local_date: "2026-12-20" },
        ],
        pending_slots: [
          { scheduled_at: "2026-12-24T14:00:00Z", local_date: "2026-12-24" },
        ],
      }),
    },
    npu_nightly_pr: {
      label: WORKFLOW_LABELS.npu_nightly_pr,
      url: WORKFLOW_URLS.npu_nightly_pr,
      kind: "test",
      total_runs: 4,
      passed: 1,
      failed: 1,
      other: 1,
      in_progress: 1,
      pass_rate: 50.0,
      latest: runRecord(PR_FAIL),
      streak: { type: "fail", count: 1 },
      slot_coverage: slotCoverage({
        expected: 14,
        met: 12,
        missed: 2,
        missed_slots: [
          { scheduled_at: "2026-12-10T20:00:00Z", local_date: "2026-12-11" },
          { scheduled_at: "2026-12-11T20:00:00Z", local_date: "2026-12-12" },
        ],
      }),
    },
    npu_image: {
      label: WORKFLOW_LABELS.npu_image,
      url: WORKFLOW_URLS.npu_image,
      kind: "image_build",
      total_runs: 1,
      passed: 1,
      failed: 0,
      other: 0,
      in_progress: 0,
      pass_rate: 100.0,
      latest: runRecord(IMAGE_RUN),
      streak: { type: "pass", count: 1 },
      slot_coverage: slotCoverage({
        expected: 7,
        met: 6,
        pending: 1,
        pending_slots: [
          { scheduled_at: "2026-12-24T14:00:00Z", local_date: "2026-12-24" },
        ],
      }),
    },
  };
}

function runRecord(runId) {
  const source = {
    [FAIL_RUN]: { run_number: 2500, conclusion: "failure", created_at: "2026-12-23T16:05:00Z" },
    [PR_FAIL]: { run_number: 44, conclusion: "failure", created_at: "2026-12-24T08:05:00Z" },
    [IMAGE_RUN]: { run_number: 1495, conclusion: "success", created_at: "2026-12-23T14:05:00Z" },
  }[runId] || { run_number: 1, conclusion: "success", created_at: "2026-12-23T16:05:00Z" };
  return {
    run_id: runId,
    run_number: source.run_number,
    status: "completed",
    conclusion: source.conclusion,
    event: "schedule",
    created_at: source.created_at,
    updated_at: source.created_at,
    html_url: `https://github.com/sgl-project/sglang/actions/runs/${runId}`,
    head_sha: HEAD_SHA,
    display_title: "Nightly Test (NPU)",
    run_attempt: 1,
  };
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
  const row = {
    line_id: lineId,
    suite,
    case: options.case || null,
    kind: options.kind || "test",
    hardware: options.hardware ?? null,
    conditional: Boolean(options.conditional),
    cells,
  };
  if (options.failureCount !== undefined) row.failure_count = options.failureCount;
  if (options.trailingFailStreak !== undefined) {
    row.trailing_fail_streak = options.trailingFailStreak;
  }
  if (options.persistentFailure !== undefined) row.persistent_failure = options.persistentFailure;
  return row;
}

function makeMatrix() {
  return {
    window_days: DATES.length,
    columns: DATES,
    slot_coverage: {
      npu_nightly: slotCoverage({
        expected: 7,
        met: 5,
        missed: 1,
        pending: 1,
        missed_slots: [
          { scheduled_at: "2026-12-19T16:00:00Z", local_date: "2026-12-20" },
        ],
        pending_slots: [
          { scheduled_at: "2026-12-24T14:00:00Z", local_date: "2026-12-24" },
        ],
      }),
      npu_nightly_pr: slotCoverage({
        expected: 14,
        met: 12,
        missed: 2,
        missed_slots: [
          { scheduled_at: "2026-12-10T20:00:00Z", local_date: "2026-12-11" },
          { scheduled_at: "2026-12-11T20:00:00Z", local_date: "2026-12-12" },
        ],
      }),
      npu_image: slotCoverage({
        expected: 7,
        met: 6,
        pending: 1,
        pending_slots: [
          { scheduled_at: "2026-12-24T14:00:00Z", local_date: "2026-12-24" },
        ],
      }),
    },
    rows: [
      matrixRow("npu_nightly", "nightly-test-1-npu-a3", {
        hardware: "a3",
        overrides: {
          "2026-12-24": {
            state: "fail",
            runIds: [FAIL_RUN],
            jobIds: [2003],
            testsPassed: 59,
            testsTotal: 60,
          },
          "2026-12-23": {
            state: "pass",
            runIds: [PASS_RUN],
            jobIds: [2101],
            testsPassed: 30,
            testsTotal: 30,
          },
          "2026-12-21": { state: "skip", runIds: [INVALID_RUN] },
          "2026-12-20": { state: "missing" },
        },
      }),
      matrixRow("npu_nightly", "multi-node-poc-accuracy-odd-day", {
        case: "deepseek_v4_flash_w8a8",
        kind: "multi-node",
        hardware: "a5",
        conditional: true,
        overrides: {
          "2026-12-24": { state: "pass", runIds: [FAIL_RUN], jobIds: [2004] },
          "2026-12-23": { state: "conditional", runIds: [PASS_RUN] },
          "2026-12-22": { state: "conditional", runIds: [PR_CANCELLED] },
        },
      }),
      matrixRow("npu_nightly", "nightly-test-2-npu-a3", {
        hardware: "a3",
        overrides: {
          "2026-12-24": { state: "fail", runIds: [FAIL_RUN], jobIds: [2201] },
          "2026-12-23": { state: "fail", runIds: [PASS_RUN], jobIds: [2202] },
          "2026-12-22": { state: "fail", runIds: [PASS_RUN], jobIds: [2203] },
          "2026-12-21": { state: "fail", runIds: [INVALID_RUN], jobIds: [2204] },
        },
      }),
      {
        line_id: "npu_nightly",
        suite: "unknown-job",
        case: null,
        kind: "test",
        hardware: null,
        conditional: false,
        cells: [
          matrixCell("2026-12-23", "pass", { runIds: [PASS_RUN], jobIds: [2301] }),
          matrixCell("2026-12-24", "unknown"),
        ],
      },
      matrixRow("npu_nightly_pr", "nightly-test-1-npu-a3", {
        hardware: "a3",
        overrides: {
          "2026-12-24": {
            state: "fail",
            runIds: [PR_FAIL],
            jobIds: [3002],
            testsPassed: 104,
            testsTotal: 104,
          },
          "2026-12-23": { state: "running", runIds: [PR_RUNNING] },
        },
      }),
      matrixRow("npu_nightly_pr", "persisted-pr-job", {
        hardware: "a3",
        failureCount: 5,
        trailingFailStreak: 1,
        persistentFailure: true,
        overrides: {
          "2026-12-24": { state: "fail", runIds: [PR_FAIL], jobIds: [3004] },
        },
      }),
      matrixRow("npu_image", "build amd64-a3", {
        kind: "build",
        hardware: "a3",
        overrides: {
          "2026-12-23": { state: "pass", runIds: [IMAGE_RUN], jobIds: [4001] },
          "2026-12-24": { state: "missing" },
        },
      }),
      matrixRow("npu_image", "merge multi-arch manifest", {
        kind: "merge",
        overrides: {
          "2026-12-23": { state: "pass", runIds: [IMAGE_RUN], jobIds: [4002] },
          "2026-12-24": { state: "missing" },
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
      vendor: "npu",
      kind: LINE_KINDS[lineId],
      repo: "sgl-project/sglang",
      html_url: WORKFLOW_URLS[lineId],
    };
  }
  return {
    schema_version: "0.1",
    generated_at: "2026-12-25T00:00:00Z",
    timezone: "Asia/Shanghai",
    source: { repo: "sgl-project/sglang", commit: "", collected_by: "collector-cli" },
    degraded: true,
    warnings: [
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
    ],
    days: 7,
    workflows,
    health: { summary: makeSummary(), daily: buildDaily() },
    job_status_matrix: makeMatrix(),
    jobs_detail_coverage: { with_jobs: 8, completed: 8, jobs_total: 32 },
    config: { windows: [7, 14], events: ["schedule"] },
  };
}

function makeFailDetail() {
  return {
    schema_version: "0.1",
    generated_at: "2026-12-25T00:00:00Z",
    run_id: FAIL_RUN,
    run_attempt: 2,
    workflow_id: "npu_nightly",
    head_sha: HEAD_SHA,
    jobs: failRunJobs(),
    warnings: [],
  };
}

function makeImageDetail() {
  return {
    schema_version: "0.1",
    generated_at: "2026-12-25T00:00:00Z",
    run_id: IMAGE_RUN,
    run_attempt: 1,
    workflow_id: "npu_image",
    head_sha: "c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3",
    jobs: imageRunJobs(),
    warnings: [],
  };
}

function makeRunningDetail() {
  return {
    schema_version: "0.1",
    generated_at: "2026-12-25T00:00:00Z",
    run_id: PR_RUNNING,
    run_attempt: 1,
    workflow_id: "npu_nightly_pr",
    head_sha: HEAD_SHA,
    jobs: prRunningJobs(),
    warnings: [],
  };
}

function jobRowHtml(html, jobId) {
  const rows = html.match(/<tr[^>]*data-job-id="[^"]*"[^>]*>[\s\S]*?<\/tr>/g) || [];
  const match = rows.find((row) => row.includes(`data-job-id="${jobId}"`));
  assert.ok(match, `missing job row ${jobId}`);
  return match;
}

function overviewRowHtml(html, runId) {
  const rows = html.match(/<tr class="run-row[^"]*"[^>]*>[\s\S]*?<\/tr>/g) || [];
  const match = rows.find((row) => row.includes(`data-run-id="${runId}"`));
  assert.ok(match, `missing overview row for run ${runId}`);
  return match;
}

function matrixRowHtml(html, suite, lineId) {
  const rows = html.match(/<tr class="matrix-row[^"]*"[^>]*>[\s\S]*?<\/tr>/g) || [];
  const match = rows.find(
    (row) =>
      row.includes(`data-suite="${suite}"`) &&
      (!lineId || row.includes(`data-line-id="${lineId}"`)),
  );
  assert.ok(match, `missing matrix row for ${suite}${lineId ? ` on ${lineId}` : ""}`);
  return match;
}

function kpiByKey(run, options) {
  return Object.fromEntries(runKpiData(run, options).map((card) => [card.key, card]));
}

/* --- primitives and formatting ---------------------------------------------- */

test("escapeHtml escapes markup and quotes; safeUrl accepts only http(s)", () => {
  assert.equal(
    escapeHtml(`<img src=x onerror="alert('x')"> & more`),
    "&lt;img src=x onerror=&quot;alert(&#39;x&#39;)&quot;&gt; &amp; more",
  );
  assert.equal(escapeHtml(null), "");
  assert.equal(escapeHtml(0), "0");
  assert.equal(safeUrl("https://github.com/x"), "https://github.com/x");
  assert.equal(safeUrl(" http://example.test/x "), "http://example.test/x");
  assert.equal(safeUrl("javascript:alert(1)"), "");
  assert.equal(safeUrl("//evil.test/x"), "");
  assert.equal(safeUrl(null), "");
});

test("formatting helpers handle values and missing data", () => {
  assert.equal(formatDuration(42.0), "42m");
  assert.equal(formatDuration(97.83), "1h 38m");
  assert.equal(formatDuration(120), "2h");
  assert.equal(formatDuration(0.5), "30s");
  assert.equal(formatDuration(0), "0m");
  assert.equal(formatDuration(null), "—");
  assert.equal(formatDuration("nope"), "—");
  assert.equal(formatPercent(50.0), "50.0%");
  assert.equal(formatPercent(1, 3), "33.3%");
  assert.equal(formatPercent(0, 0), "—");
  assert.equal(formatPercent(null), "—");
  assert.equal(formatElapsed(45.5), "46s");
  assert.equal(formatElapsed(120), "2m");
  assert.equal(formatElapsed(null), "—");
  assert.equal(formatDateShort("2026-12-24"), "12/24");
  assert.equal(formatDateShort("bad"), "—");
  assert.equal(formatWeekday("2026-12-24"), "Thu");
  assert.equal(formatWeekday("bad"), "");
  assert.equal(formatHardware("a3"), "A3");
  assert.equal(formatHardware("A5"), "A5");
  assert.equal(formatHardware(null), "—");
  assert.equal(formatConclusion("timed_out"), "Timed out");
  assert.equal(formatConclusion(null), "—");
});

test("formatDateTime renders compact wall time in the active zone", () => {
  assert.equal(formatDateTime("2026-12-23T16:05:00Z"), "2026-12-24 00:05");
  assert.equal(formatDateTime("2026-12-23T15:59:00Z"), "2026-12-23 23:59");
  assert.equal(formatDateTime("2026-12-23T16:05:00Z", "UTC"), "2026-12-23 16:05");
  assert.equal(formatDateTime("not-a-date"), "—");
  assert.equal(formatDateTime(null), "—");
});

test("formatTimestamp names the zone the way AMD does on every clock", () => {
  setActiveTimeZone("Asia/Shanghai");
  assert.equal(getActiveTimeZone(), "Asia/Shanghai");
  // AMD's Last Updated / warning style: YYYY/MM/DD <zone short> HH:MM:SS.
  assert.equal(formatTimestamp("2026-12-24T09:09:09Z"), "2026/12/24 GMT+8 17:09:09");
  assert.equal(formatTimestamp("2026-12-24T09:09:09Z", "UTC"), "2026/12/24 UTC 09:09:09");
  assert.equal(formatTimestamp("not-a-date"), "—");
  assert.equal(formatTimestamp(null), "—");

  setActiveTimeZone("UTC");
  assert.equal(getActiveTimeZone(), "UTC");
  assert.equal(formatTimestamp("2026-12-24T09:09:09Z"), "2026/12/24 UTC 09:09:09");
  assert.equal(formatDateTime("2026-12-24T09:09:09Z"), "2026-12-24 09:09");

  setActiveTimeZone("America/Los_Angeles");
  assert.equal(formatTimestamp("2026-12-24T09:09:09Z"), "2026/12/24 PST 01:09:09");

  setActiveTimeZone("local");
  assert.equal(getActiveTimeZone(), "local");
  setActiveTimeZone("Asia/Shanghai");
  assert.equal(getActiveTimeZone(), "Asia/Shanghai");
});

test("conclusionBadge renders AMD-style pastel statuses for every conclusion", () => {
  const cases = [
    [{ conclusion: "success" }, "pass", "Pass", "pass"],
    [{ conclusion: "failure" }, "fail", "Fail", "fail"],
    [{ conclusion: "timed_out" }, "timed_out", "Timed out", "fail"],
    [{ conclusion: "startup_failure" }, "startup_failure", "Startup failure", "fail"],
    [{ conclusion: "cancelled" }, "cancelled", "Cancelled", "cancel"],
    [{ conclusion: "skipped" }, "skipped", "Skipped", "skip"],
    [{ status: "in_progress", conclusion: null }, "in_progress", "In progress", "running"],
    [{ status: "queued", conclusion: null }, "queued", "Queued", "running"],
    [{ conclusion: null }, "unknown", "Unknown", "unknown"],
  ];
  for (const [job, cls, label, state] of cases) {
    const html = conclusionBadge(job);
    assert.ok(html.includes(`class="badge status-badge ${cls}"`), `${cls} class`);
    assert.ok(html.includes(`data-state="${state}"`), `${state} state`);
    assert.ok(html.includes(`>${label}</span>`), `${label} label`);
  }
  assert.ok(conclusionBadge({ name: "<b>" }).includes("Unknown"));
});

/* --- jobs and run metrics ---------------------------------------------------- */

test("summarizeJobs counts conclusions, skip/cancel and parsed tests", () => {
  const counts = summarizeJobs(failRunJobs());
  assert.equal(counts.total, 6);
  assert.equal(counts.passed, 4);
  assert.equal(counts.failed, 1);
  assert.equal(counts.skipped, 0);
  assert.equal(counts.cancelled, 1);
  assert.equal(counts.skipCncl, 1);
  assert.equal(counts.testsPassed, 59);
  assert.equal(counts.testsTotal, 60);
  assert.equal(counts.testsKnown, true);
  assert.equal(counts.testsKnownJobs, 2);
  assert.equal(counts.testsUnknownJobs, 3);
  assert.deepEqual(summarizeJobs(null), {
    total: 0,
    passed: 0,
    failed: 0,
    skipped: 0,
    cancelled: 0,
    skipCncl: 0,
    other: 0,
    running: 0,
    testsPassed: 0,
    testsTotal: 0,
    testsKnown: false,
    testsKnownJobs: 0,
    testsUnknownJobs: 0,
  });
});

test("runMetrics reads embedded RunRecord jobs and keeps unknown counts as zero/false", () => {
  const status = makeStatus();
  const failRun = lineRuns(status, "npu_nightly").find((run) => run.run_id === FAIL_RUN);
  const block = status.health.daily.find((entry) => entry.date === "2026-12-24").workflows.npu_nightly;
  const metrics = runMetrics(failRun, { block });
  assert.equal(metrics.jobsKnown, true);
  assert.equal(metrics.jobsPassed, 4);
  assert.equal(metrics.jobsFailed, 1);
  assert.equal(metrics.jobsSkipCncl, 1);
  assert.equal(metrics.jobsTotal, 6);
  assert.equal(metrics.testsKnown, true);
  assert.equal(metrics.testsPassed, 59);
  assert.equal(metrics.testsTotal, 60);
  assert.equal(metrics.testsUnknownJobs, 3);

  const invalidRun = lineRuns(status, "npu_nightly").find((run) => run.run_id === INVALID_RUN);
  const invalidBlock = status.health.daily.find((entry) => entry.date === "2026-12-21").workflows.npu_nightly;
  const invalid = runMetrics(invalidRun, { block: invalidBlock });
  assert.equal(invalid.jobsKnown, false);
  assert.equal(invalid.testsKnown, false);
  assert.equal(invalid.fromFallback, true);

  const imageRun = lineRuns(status, "npu_image")[0];
  const image = runMetrics(imageRun, { isBuild: true });
  assert.equal(image.isBuild, true);
  assert.equal(image.jobsKnown, true);
  assert.equal(image.jobsPassed, 2);
  assert.equal(image.testsKnown, false);
  assert.equal(image.testsPassed, null);
  assert.equal(image.testsUnknownJobs, 0);
});

test("runMetrics falls back to a single-run day block, but never for multi-run days", () => {
  const run = makeRun(9001, 7, {
    conclusion: "failure",
    duration_minutes: 120,
    jobs: [],
  });
  const block = {
    runs: [run],
    run_count: 1,
    jobs_passed: 2,
    jobs_failed: 1,
    jobs_skipped: 1,
    jobs_total: 4,
    tests_passed: 59,
    tests_total: 60,
    tests_known_jobs: 2,
    tests_unknown_jobs: 1,
  };
  const fallback = runMetrics(run, { block });
  assert.equal(fallback.fromFallback, true);
  assert.equal(fallback.jobsKnown, true);
  assert.equal(fallback.jobsPassed, 2);
  assert.equal(fallback.jobsFailed, 1);
  assert.equal(fallback.jobsSkipCncl, 1);
  assert.equal(fallback.jobsTotal, 4);
  assert.equal(fallback.testsKnown, true);
  assert.equal(fallback.testsPassed, 59);
  assert.equal(fallback.testsTotal, 60);

  const multiBlock = { ...block, runs: [run, makeRun(9002, 8, { jobs: [] })], run_count: 2 };
  const multi = runMetrics(run, { block: multiBlock });
  assert.equal(multi.fromFallback, false);
  assert.equal(multi.jobsKnown, false);
  assert.equal(multi.testsKnown, false);

  const build = runMetrics({ ...run, jobs: [] }, { block, isBuild: true });
  assert.equal(build.jobsKnown, true);
  assert.equal(build.testsKnown, false);
  assert.equal(build.testsTotal, null);
});

test("runPass keeps the run-based definition and running/invalid/excluded rules", () => {
  assert.equal(runPass(makeRun(1, 1, { conclusion: "success" })).value, "100.0%");
  assert.equal(runPass(makeRun(1, 1, { conclusion: "success" })).tone, "good");
  assert.equal(runPass(makeRun(1, 1, { conclusion: "failure" })).value, "0.0%");
  assert.equal(runPass(makeRun(1, 1, { conclusion: "failure" })).tone, "bad");
  assert.equal(runPass(makeRun(1, 1, { conclusion: "timed_out" })).value, "0.0%");
  const running = runPass(makeRun(1, 1, { status: "in_progress", conclusion: null, ongoing: true }));
  assert.equal(running.state, "running");
  assert.equal(running.value, "running");
  assert.equal(running.tone, "running");
  assert.match(running.title, /still in progress/);
  const cancelled = runPass(makeRun(1, 1, { conclusion: "cancelled" }));
  assert.equal(cancelled.state, "excluded");
  assert.equal(cancelled.value, "—");
  assert.match(cancelled.title, /excluded from the pass-rate denominator/);
  const invalid = runPass(makeRun(1, 1, { valid: false, conclusion: "skipped" }));
  assert.equal(invalid.state, "invalid");
  assert.equal(invalid.value, "—");
  assert.match(invalid.title, /not a valid run/);
});

test("runDurationMinutes and slowFactor mirror AMD's run duration rules", () => {
  const completed = runDurationMinutes(makeRun(1, 1, { duration_minutes: 420.5 }));
  assert.equal(completed.known, true);
  assert.equal(completed.minutes, 420.5);
  assert.match(completed.title, /Total duration 7h 1m/);

  const ongoing = runDurationMinutes(
    makeRun(PR_RUNNING, 42, {
      status: "in_progress",
      conclusion: null,
      ongoing: true,
      duration_minutes: null,
      run_started_at: "2026-12-23T02:00:00Z",
    }),
    NOW_RUNNING,
  );
  assert.equal(ongoing.running, true);
  assert.equal(ongoing.minutes, 60);
  assert.match(ongoing.title, /still running/);

  const invalid = runDurationMinutes(makeRun(INVALID_RUN, 1, { valid: false }));
  assert.equal(invalid.known, false);
  assert.match(invalid.title, /Not a valid run/);

  assert.equal(slowFactor(20, 40), 2);
  assert.equal(slowFactor(20, 39.9), null);
  assert.equal(slowFactor(null, 40), null);
  assert.equal(slowFactor(0, 40), null);
});

test("medianDurations uses completed valid runs from three or more samples", () => {
  // PR: 51m (failed), 36m (pass), 2m (cancelled) -> median 36; running/invalid ignored.
  const medians = medianDurations(makeStatus());
  assert.deepEqual(medians, { npu_nightly_pr: 36 });
  assert.equal(medianDurations(null).npu_nightly, undefined);
});

/* --- lines and run selection ------------------------------------------------- */

test("lineOrder, lineSelectOptions and shortLineLabel list NPU lines only", () => {
  const status = makeStatus();
  assert.deepEqual(lineOrder(status), LINE_ORDER);
  assert.equal(shortLineLabel("npu_nightly", status), "Nightly Test");
  assert.equal(shortLineLabel("npu_nightly_pr", status), "PR Test");
  assert.equal(shortLineLabel("npu_image", status), "Docker Images");
  assert.equal(shortLineLabel("other", status), "other");

  const options = lineSelectOptions(status);
  assert.equal(
    options,
    '<option value="">All NPU lines</option><option value="npu_nightly">Nightly Test (NPU)</option><option value="npu_nightly_pr">Nightly PR Test (NPU)</option><option value="npu_image">Release Docker Images Nightly (NPU) · Image build</option>',
  );
  assert.ok(!/NVIDIA|NV/.test(options));
  assert.equal(lineSelectOptions(null), '<option value="">All NPU lines</option>');
});

test("lineRuns, runsForSelection and pickLatestValidRun order scheduled runs newest first", () => {
  const status = makeStatus();
  const nightly = lineRuns(status, "npu_nightly");
  assert.deepEqual(
    nightly.map((run) => run.run_id),
    [FAIL_RUN, PASS_RUN, INVALID_RUN],
  );
  assert.ok(nightly.every((run) => run.lineId === "npu_nightly"));
  // run.date is the Beijing/Asia/Shanghai day (used for overview/report
  // mapping); sourceDate keeps the snapshot's day for the health.daily block.
  const failRun = nightly.find((run) => run.run_id === FAIL_RUN);
  assert.equal(failRun.date, "2026-12-24");
  assert.equal(failRun.sourceDate, "2026-12-24");
  // run 52134850847 is 2026-12-27T16:05Z -> Beijing 2026-12-28.
  assert.equal(
    lineRuns(
      {
        health: {
          daily: [
            {
              date: "2026-12-28",
              workflows: {
                npu_nightly: {
                  runs: [
                    makeRun(52134850847, 2513, { created_at: "2026-12-27T16:05:34Z" }),
                  ],
                },
              },
            },
          ],
        },
      },
      "npu_nightly",
    )[0].date,
    "2026-12-28",
  );
  assert.equal(pickLatestValidRun(nightly).run_id, FAIL_RUN);

  const pr = runsForSelection(status, "npu_nightly_pr");
  assert.deepEqual(
    pr.map((run) => run.run_id),
    [PR_FAIL, PR_PASS, PR_RUNNING, PR_CANCELLED],
  );
  assert.equal(pickLatestValidRun(pr).run_id, PR_FAIL);

  const all = runsForSelection(status, "");
  assert.equal(all.length, 8);
  assert.equal(all[0].run_id, PR_FAIL);
  assert.equal(all[0].date, "2026-12-24");
  assert.equal(all[0].lineId, "npu_nightly_pr");

  const runningOnly = runsForSelection(status, "npu_nightly_pr").filter(
    (run) => run.run_id === PR_RUNNING,
  );
  assert.equal(pickLatestValidRun(runningOnly).run_id, PR_RUNNING);
  assert.equal(pickLatestValidRun([]), null);
  assert.equal(
    pickLatestValidRun([{ run_id: 1, valid: false, event: "schedule" }]),
    null,
  );
  assert.deepEqual(lineRuns(status, "line_missing"), []);
  assert.deepEqual(lineRuns(null, "npu_nightly"), []);
});

test("pickDefaultRun follows the rendered overview order for the line filter", () => {
  const status = makeStatus();
  // Beijing/Asia/Shanghai grouping matches the snapshot's local days: the 12/24
  // row starts with the nightly FAIL_RUN (12/23T16:05Z -> local 12/28 style).
  assert.equal(pickDefaultRun(status, "").run_id, FAIL_RUN);
  assert.equal(pickDefaultRun(status, "npu_nightly").run_id, FAIL_RUN);
  assert.equal(pickDefaultRun(status, "npu_nightly_pr").run_id, PR_FAIL);
  assert.equal(pickDefaultRun(status, "npu_image").run_id, IMAGE_RUN);
  assert.equal(pickDefaultRun(status, "line_missing"), null);
  assert.equal(pickDefaultRun(null, ""), null);
});

/* --- Daily Run Overview ------------------------------------------------------ */

test("overviewRows lists one row per run plus scheduled/missed placeholders in date order", () => {
  const status = makeStatus();
  const rows = overviewRows(status, { selectedRunId: PR_FAIL });
  assert.equal(rows.length, 10);
  assert.deepEqual(
    rows.map((row) => `${row.date}:${row.lineId}:${row.kind === "run" ? row.run.run_id : row.reason}`),
    [
      // Rows are grouped by each run's Beijing/Asia/Shanghai day (created_at
      // in UTC+8), matching the snapshot's local entry date: FAIL_RUN
      // (12/23T16:05Z) is local 12/24; the missed 12/20 local slot
      // (12/19T16:00Z) sits under 12/20.
      "2026-12-24:npu_nightly:51104596975",
      "2026-12-24:npu_nightly_pr:51104597001",
      "2026-12-24:npu_nightly_pr:51104597002",
      "2026-12-24:npu_image:scheduled",
      "2026-12-23:npu_nightly:51104596976",
      "2026-12-23:npu_nightly_pr:51104597003",
      "2026-12-23:npu_image:51104597000",
      "2026-12-22:npu_nightly_pr:51104597004",
      "2026-12-21:npu_nightly:51104596990",
      "2026-12-20:npu_nightly:missed",
    ],
  );
  const selected = rows.filter((row) => row.selected);
  assert.deepEqual(selected.map((row) => row.run.run_id), [PR_FAIL]);

  const prRow = rows.find((row) => row.kind === "run" && row.run.run_id === PR_CANCELLED);
  assert.equal(prRow.missed, 1);
  // AMD-style absolute time: slot times now carry their zone name.
  assert.match(prRow.missedDetails, /2026\/12\/22 GMT\+8 04:00:00/);
  assert.equal(prRow.workflowUrl, WORKFLOW_URLS.npu_nightly_pr);
  assert.equal(prRow.block.slot_coverage.missed, 1);

  const imagePlaceholder = rows.find((row) => row.kind === "placeholder" && row.reason === "scheduled");
  assert.equal(imagePlaceholder.lineId, "npu_image");
  assert.equal(imagePlaceholder.pending, 1);
  assert.equal(imagePlaceholder.pendingSlotAt.scheduled_at, "2026-12-24T14:00:00Z");
  assert.equal(imagePlaceholder.workflowUrl, WORKFLOW_URLS.npu_image);

  const missedPlaceholder = rows.find((row) => row.kind === "placeholder" && row.reason === "missed");
  assert.equal(missedPlaceholder.lineId, "npu_nightly");
  assert.equal(missedPlaceholder.date, "2026-12-20");
  assert.equal(missedPlaceholder.missed, 1);
  assert.match(missedPlaceholder.missedDetails, /2026\/12\/20 GMT\+8 00:00:00/);
  assert.equal(missedPlaceholder.workflowUrl, WORKFLOW_URLS.npu_nightly);

  assert.deepEqual(
    overviewRows(status, { selectedLine: "npu_nightly_pr" }).map((row) => row.lineId),
    ["npu_nightly_pr", "npu_nightly_pr", "npu_nightly_pr", "npu_nightly_pr"],
  );
  assert.deepEqual(
    overviewRows(status, { selectedLine: "npu_image" }).map((row) => row.kind === "run" ? row.run.run_id : row.reason),
    ["scheduled", IMAGE_RUN],
  );
  assert.deepEqual(overviewRows(status, { selectedLine: "line_missing" }), []);
});

test("renderDailyOverviewRows renders AMD's nine columns, rowspan dates, Run column and selection", () => {
  const status = makeStatus();
  const html = renderDailyOverviewRows(status, {
    selectedRunId: PR_FAIL,
    now: NOW_RUNNING,
  });
  const dateCells = html.match(/<td rowspan="\d+" class="overview-date">[\s\S]*?<\/td>/g) || [];
  // Beijing/Asia/Shanghai grouping: 12/24 has FAIL_RUN + PR_FAIL + PR_PASS +
  // the image placeholder (rowspan 4); 12/23 has PASS_RUN + PR_RUNNING +
  // IMAGE_RUN (rowspan 3); then 12/22, 12/21 and the 12/20 missed placeholder.
  assert.equal(dateCells.length, 5);
  assert.match(dateCells[0], /rowspan="4"/);
  assert.match(dateCells[0], /datetime="2026-12-24"/);
  assert.match(dateCells[0], /12\/24/);
  assert.match(dateCells[0], /Thu/);
  assert.match(dateCells[0], /title="2026-12-24 \(Asia\/Shanghai, UTC\+8\)"/);
  assert.match(dateCells[0], /<span class="text-muted small">CST<\/span>/);
  // AMD's date cell carries the daily-report icon slot; no report -> pending icon.
  assert.match(dateCells[0], /report-date-badge is-pending/);
  assert.match(dateCells[0], /CI Monitor daily report pending/);
  assert.match(dateCells[0], /bi-journal-text/);
  assert.match(dateCells[1], /rowspan="3"/);
  assert.match(dateCells[1], /datetime="2026-12-23"/);
  assert.match(dateCells[1], /CST/);
  assert.equal((html.match(/<tr class="run-row/g) || []).length, 10);
  assert.equal((html.match(/data-run-id="/g) || []).length, 8);

  const failRow = overviewRowHtml(html, FAIL_RUN);
  assert.match(failRow, /class="run-row" data-run-id/);
  assert.doesNotMatch(failRow, / selected/);
  assert.match(failRow, /Nightly Test \(NPU\)/);
  assert.match(failRow, /data-line-id="npu_nightly"/);
  // FAIL_RUN was created 2026-12-23T16:05Z: Beijing local day is 12/24.
  assert.match(failRow, /data-date="2026-12-24"/);
  assert.match(failRow, /data-valid="true"/);
  assert.match(failRow, /tabindex="0"/);
  // The Run column is AMD's ninth column: status icon + #run_number link.
  assert.match(failRow, /<td class="text-center run-cell"><span class="run-status"[^>]*>[\s\S]*?#2500<\/a><\/span><\/td>/);
  assert.match(failRow, /actions\/runs\/51104596975/);
  assert.match(failRow, /title="Open run on GitHub"/);
  assert.match(failRow, /bi-x-circle-fill text-danger/);
  assert.match(failRow, /<span class="text-success">4<\/span><span class="text-muted">\/6<\/span>/);
  assert.match(failRow, /<span class="text-danger fw-bold">1<\/span>/);
  assert.match(failRow, /<span class="text-muted">1<\/span>/);
  assert.match(failRow, /59<\/span><span class="text-muted">\/60/);
  assert.match(failRow, /<strong class="text-danger">0\.0%<\/strong>/);
  assert.match(failRow, /7h 1m/);
  // Run link lives in the Run cell, not the Workflow cell.
  const failWorkflowCell = failRow.match(/<td class="overview-workflow">([\s\S]*?)<\/td>/)[1];
  assert.doesNotMatch(failWorkflowCell, /#2500|run-link|bi-x-circle/);

  const prFailRow = overviewRowHtml(html, PR_FAIL);
  assert.match(prFailRow, /class="run-row selected"/);
  assert.match(prFailRow, /Nightly PR Test \(NPU\)/);
  assert.match(prFailRow, /#44/);
  assert.match(prFailRow, /1<\/span><span class="text-muted">\/2/);
  assert.match(prFailRow, /104<\/span><span class="text-muted">\/104/);
  assert.match(prFailRow, /51m/);

  const prPassRow = overviewRowHtml(html, PR_PASS);
  assert.match(prPassRow, /#43/);
  assert.match(prPassRow, /<strong class="text-success">100\.0%<\/strong>/);
  assert.match(prPassRow, /36m/);

  const runningRow = overviewRowHtml(html, PR_RUNNING);
  assert.match(runningRow, /#42/);
  assert.match(runningRow, /<span class="badge status-badge running">running<\/span>/);
  assert.match(runningRow, /bi-hourglass-split/);
  assert.match(runningRow, />1h/);
  assert.match(runningRow, /10<\/span><span class="text-muted">\/10/);
  assert.match(runningRow, /1<\/span><span class="text-muted">\/3/);

  const cancelledRow = overviewRowHtml(html, PR_CANCELLED);
  assert.match(cancelledRow, /#40/);
  assert.match(cancelledRow, /Missed slots: 1/);
  assert.match(cancelledRow, /2026\/12\/22 GMT\+8 04:00:00/);
  assert.match(cancelledRow, /<span class="text-muted">—<\/span>/);
  assert.match(cancelledRow, /2m/);
  assert.match(cancelledRow, />1<\/span><span class="text-muted">\/3/);
  assert.match(cancelledRow, />2<\/span>/);
  assert.match(cancelledRow, /bi-slash-circle text-warning/);

  const invalidRow = overviewRowHtml(html, INVALID_RUN);
  assert.match(invalidRow, /run-row--invalid/);
  assert.match(invalidRow, /#2480/);
  assert.match(invalidRow, /data-valid="false"/);
  assert.match(invalidRow, /bi-skip-forward-fill text-secondary/);
  assert.doesNotMatch(invalidRow, /text-success|text-danger|text-warning/);
  assert.match(invalidRow, />—</);

  const imageRow = overviewRowHtml(html, IMAGE_RUN);
  assert.match(imageRow, /Image build/);
  assert.match(imageRow, /2<\/span><span class="text-muted">\/2/);
  assert.match(imageRow, /<strong class="text-success">100\.0%<\/strong>/);
  assert.match(imageRow, /30m/);
  assert.doesNotMatch(imageRow, /Tests Passed<\/span>|59\/60/);
  assert.equal((imageRow.match(/>—</g) || []).length, 1);

  const scheduledRow = html.match(/<tr class="run-row run-row--placeholder"[^>]*data-placeholder="scheduled"[\s\S]*?<\/tr>/)[0];
  assert.match(scheduledRow, /data-line-id="npu_image"/);
  assert.match(scheduledRow, /data-date="2026-12-24"/);
  assert.match(scheduledRow, /Image build/);
  assert.match(scheduledRow, /status-badge scheduled">Scheduled/);
  assert.match(scheduledRow, /next slot 2026\/12\/24 GMT\+8 22:00:00/);
  assert.match(scheduledRow, /<a class="run-link" href="https:\/\/github\.com\/sgl-project\/sglang\/actions\/workflows\/release-docker-npu-nightly\.yml"[^>]*>[\s\S]*?<small>runs<\/small><\/a>/);
  assert.doesNotMatch(scheduledRow, /data-run-id=/);
  assert.equal((scheduledRow.match(/<td class="text-center"><span class="text-muted">—<\/span><\/td>/g) || []).length, 6);

  const missedRow = html.match(/<tr class="run-row run-row--placeholder"[^>]*data-placeholder="missed"[\s\S]*?<\/tr>/)[0];
  assert.match(missedRow, /Nightly Test \(NPU\)/);
  assert.match(missedRow, /data-date="2026-12-20"/);
  assert.match(missedRow, /Missed slots: 1/);
  assert.match(missedRow, /2026\/12\/20 GMT\+8 00:00:00/);
  assert.doesNotMatch(missedRow, />runs</);
  assert.match(missedRow, /<td class="text-center run-cell"><span class="text-muted">—<\/span><\/td>/);
  assert.equal((missedRow.match(/<td class="text-center"><span class="text-muted">—<\/span><\/td>/g) || []).length, 6);
});

test("renderDailyOverviewRows applies the line filter, missing-job dashes and escaping", () => {
  const status = makeStatus();
  const prHtml = renderDailyOverviewRows(status, { selectedLine: "npu_nightly_pr" });
  assert.equal((prHtml.match(/data-run-id="/g) || []).length, 4);
  assert.doesNotMatch(prHtml, /Nightly Test \(NPU\)/);
  assert.match(prHtml, /Nightly PR Test \(NPU\)/);
  assert.match(prHtml, /Missed slots: 1/);
  const prDateCells = prHtml.match(/<td rowspan="\d+" class="overview-date">/g) || [];
  assert.equal(prDateCells.length, 3);

  const imageHtml = renderDailyOverviewRows(status, { selectedLine: "npu_image" });
  assert.equal((imageHtml.match(/data-run-id="/g) || []).length, 1);
  assert.match(imageHtml, /data-placeholder="scheduled"/);
  assert.match(imageHtml, /Image build/);
  assert.match(imageHtml, />runs</);
  assert.doesNotMatch(imageHtml, /Tests Passed<\/th>|59\/60/);

  const missingHtml = renderDailyOverviewRows(status, { selectedLine: "line_missing" });
  assert.match(missingHtml, /No scheduled runs for the selected line in this window yet\./);
  assert.match(missingHtml, /colspan="9"/);
  assert.match(renderDailyOverviewRows({ health: { daily: [] } }), /No scheduled runs found\./);
  assert.match(renderDailyOverviewRows({ health: { daily: [] } }), /colspan="9"/);
  assert.match(renderDailyOverviewRows(null), /No scheduled runs found\./);

  const evilStatus = makeStatus();
  evilStatus.workflows.npu_nightly.label = '<img src=x onerror="alert(1)">';
  evilStatus.health.daily.find((entry) => entry.date === "2026-12-24").workflows.npu_nightly.runs[0].html_url =
    "javascript:alert(1)";
  const evil = renderDailyOverviewRows(evilStatus, { selectedRunId: FAIL_RUN });
  assert.ok(!evil.includes("<img"));
  assert.ok(evil.includes("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;"));
  assert.ok(!evil.includes("javascript:alert"));
  assert.doesNotMatch(evil, /href="javascript:/);
});

test("renderDailyOverviewRows marks slow runs against the median duration", () => {
  const status = makeStatus();
  const html = renderDailyOverviewRows(status, {
    medians: { npu_nightly_pr: 20 },
    now: NOW_RUNNING,
  });
  const prFailRow = overviewRowHtml(html, PR_FAIL);
  assert.match(prFailRow, /text-warning-emphasis fw-semibold/);
  assert.match(prFailRow, /bi-clock-history/);
  assert.match(prFailRow, /median of this window/);
  assert.match(prFailRow, /2\.5× the 20m median|2\.6× the 20m median/);
  const prPassRow = overviewRowHtml(html, PR_PASS);
  assert.doesNotMatch(prPassRow, /text-warning-emphasis/);
});

test("renderDailyOverviewRows links Beijing date cells to published reports", () => {
  const status = makeStatus();
  // Beijing local grouping: 12/24 has FAIL_RUN (12/23T16:05Z) + PR_FAIL/PR_PASS
  // + the image placeholder; 12/23 has PASS_RUN + PR_RUNNING + IMAGE_RUN.
  const dateCells = (html) =>
    html.match(/<td rowspan="\d+" class="overview-date">[\s\S]*?<\/td>/g) || [];
  const one = renderDailyOverviewRows(status, {
    selectedRunId: PR_FAIL,
    reportDates: ["2026-12-24"],
  });
  const dec24 = dateCells(one).find((cell) => cell.includes('datetime="2026-12-24"'));
  assert.ok(dec24);
  assert.match(dec24, /12\/24/);
  assert.match(dec24, /CST/);
  assert.match(dec24, /class="report-date-badge has-report"/);
  assert.match(dec24, /data-report-date="2026-12-24"/);
  assert.match(dec24, /href="#reportCard"/);
  assert.match(dec24, /title="Open the 2026-12-24 \(Asia\/Shanghai, UTC\+8\) CI Monitor daily report"/);
  assert.doesNotMatch(dec24, /data-report-date="2026-12-23"/);
  const dec23 = dateCells(one).find((cell) => cell.includes('datetime="2026-12-23"'));
  // No 12/23 report published: pending icon, never linked to the 12/24 report.
  assert.match(dec23, /report-date-badge is-pending/);
  assert.match(dec23, /CI Monitor daily report pending/);
  assert.doesNotMatch(dec23, /data-report-date=/);
  const dec20 = dateCells(one).find((cell) => cell.includes('datetime="2026-12-20"'));
  assert.match(dec20, /report-date-badge is-pending/);

  const two = renderDailyOverviewRows(status, {
    selectedRunId: PR_FAIL,
    reportDates: ["2026-12-23", "2026-12-24"],
  });
  const dec24Two = dateCells(two).find((cell) => cell.includes('datetime="2026-12-24"'));
  const dec23Two = dateCells(two).find((cell) => cell.includes('datetime="2026-12-23"'));
  assert.match(dec24Two, /data-report-date="2026-12-24"/);
  assert.match(dec23Two, /data-report-date="2026-12-23"/);
  assert.equal((dec24Two.match(/data-report-date="/g) || []).length, 1);
  assert.equal((dec23Two.match(/data-report-date="/g) || []).length, 1);
  // The report link never opens a new tab; external issue links are not part
  // of the overview date badge.
  assert.doesNotMatch(dec24Two, /target="_blank"/);
  assert.doesNotMatch(dec23Two, /target="_blank"/);

  // A placeholder-only date (12/20, the missed local slot) never links to a
  // report even if its date is listed in the index.
  const placeholder = renderDailyOverviewRows(status, {
    selectedRunId: PR_FAIL,
    reportDates: ["2026-12-20", "2026-12-24"],
  });
  const dec20p = dateCells(placeholder).find((cell) => cell.includes('datetime="2026-12-20"'));
  assert.ok(dec20p);
  assert.match(dec20p, /report-date-badge is-pending/);
  assert.doesNotMatch(dec20p, /data-report-date=/);
  assert.match(
    dateCells(placeholder).find((cell) => cell.includes('datetime="2026-12-24"')),
    /data-report-date="2026-12-24"/,
  );

  // No report dates keeps every date cell on the honest pending icon.
  const none = renderDailyOverviewRows(status, { selectedRunId: PR_FAIL });
  assert.equal((none.match(/data-report-date="/g) || []).length, 0);
  assert.equal((none.match(/report-date-badge is-pending/g) || []).length, 5);
});

test("overview rows group runs by Beijing day: 52134850847 -> 12/28, 52332886488 -> 12/29", () => {
  // Final date rule: run 52134850847 (created 2026-12-27T16:05Z) is Beijing
  // 2026-12-28; run 52332886488 (created 2026-12-28T16:06Z) is Beijing
  // 2026-12-29. The snapshot files them under those local dates; the overview
  // must show/link the same local days (no UTC/local mixing).
  const status = {
    timezone: "Asia/Shanghai",
    workflows: {
      npu_nightly: {
        label: "Nightly Test (NPU)",
        kind: "test",
        html_url: "https://github.com/sgl-project/sglang/actions/workflows/nightly-test-npu.yml",
      },
    },
    health: {
      summary: {},
      daily: [
        {
          date: "2026-12-28",
          workflows: {
            npu_nightly: {
              runs: [
                makeRun(52134850847, 2513, {
                  created_at: "2026-12-27T16:05:34Z",
                  conclusion: "failure",
                }),
              ],
              run_count: 1,
            },
          },
        },
        {
          date: "2026-12-29",
          workflows: {
            npu_nightly: {
              runs: [
                makeRun(52332886488, 2521, {
                  created_at: "2026-12-28T16:06:00Z",
                  conclusion: "failure",
                }),
              ],
              run_count: 1,
            },
          },
        },
      ],
    },
  };
  const rows = overviewRows(status, {});
  assert.deepEqual(
    rows.map((row) => [row.date, row.run.run_id]),
    [
      ["2026-12-29", 52332886488],
      ["2026-12-28", 52134850847],
    ],
  );
  assert.equal(pickDefaultRun(status, "").run_id, 52332886488);
  assert.equal(pickDefaultRun(status, "").date, "2026-12-29");

  const html = renderDailyOverviewRows(status, {
    selectedRunId: 52134850847,
    reportDates: ["2026-12-28", "2026-12-29"],
    now: NOW_RUNNING,
  });
  const cell = (date) =>
    (html.match(/<td rowspan="\d+" class="overview-date">[\s\S]*?<\/td>/g) || []).find((item) =>
      item.includes(`datetime="${date}"`),
    );
  assert.match(cell("2026-12-29"), /data-report-date="2026-12-29"/);
  assert.match(cell("2026-12-29"), /CST/);
  assert.match(cell("2026-12-28"), /data-report-date="2026-12-28"/);
  assert.match(cell("2026-12-28"), /CST/);
  assert.match(cell("2026-12-29"), /12\/29/);
  assert.match(cell("2026-12-28"), /12\/28/);
  assert.doesNotMatch(cell("2026-12-29"), /data-report-date="2026-12-28"/);
  assert.doesNotMatch(cell("2026-12-28"), /data-report-date="2026-12-29"/);
  // No UTC-date rows (run 52332886488 must not sit under 12/28 UTC).
  assert.doesNotMatch(html, /datetime="2026-12-27"/);
  const run521 = overviewRowHtml(html, 52134850847);
  assert.match(run521, /data-date="2026-12-28"/);
  assert.match(run521, /data-run-number="2513"/);
  const run523 = overviewRowHtml(html, 52332886488);
  assert.match(run523, /data-date="2026-12-29"/);
  assert.match(run523, /data-run-number="2521"/);
});

/* --- selected-run KPIs ------------------------------------------------------- */

test("runKpiData computes the six KPIs for a failed run and keeps unknown rules", () => {
  const status = makeStatus();
  const failRun = lineRuns(status, "npu_nightly").find((run) => run.run_id === FAIL_RUN);
  const block = status.health.daily.find((entry) => entry.date === "2026-12-24").workflows.npu_nightly;
  const cards = kpiByKey(failRun, { block, isBuild: false });
  assert.deepEqual(Object.keys(cards), [
    "jobs-passed",
    "failed",
    "skip-cncl",
    "tests-passed",
    "pass-rate",
    "duration",
  ]);
  assert.equal(cards["jobs-passed"].label, "Jobs Passed");
  assert.equal(cards["jobs-passed"].value, "4/6");
  assert.equal(cards["jobs-passed"].sub, "6 jobs");
  assert.equal(cards["failed"].value, "1");
  assert.equal(cards["failed"].tone, "bad");
  assert.equal(cards["failed"].sub, "failed");
  assert.equal(cards["skip-cncl"].value, "1");
  assert.equal(cards["tests-passed"].value, "59/60");
  assert.equal(cards["tests-passed"].sub, "3 jobs unknown");
  assert.equal(cards["pass-rate"].label, "Pass Rate");
  assert.equal(cards["pass-rate"].value, "0.0%");
  assert.equal(cards["pass-rate"].tone, "bad");
  assert.equal(cards["pass-rate"].sub, "0/1 run");
  assert.equal(cards["duration"].label, "Total Duration");
  assert.equal(cards["duration"].value, "7h 1m");
  assert.equal(cards["duration"].sub, "run duration");

  const passing = lineRuns(status, "npu_nightly").find((run) => run.run_id === PASS_RUN);
  const passCards = kpiByKey(passing, { block: null });
  assert.equal(passCards["jobs-passed"].value, "2/2");
  assert.equal(passCards["failed"].value, "0");
  assert.equal(passCards["failed"].sub, "none");
  assert.equal(passCards["tests-passed"].value, "35/35");
  assert.equal(passCards["tests-passed"].sub, "parsed from logs");
  assert.equal(passCards["pass-rate"].value, "100.0%");
  assert.equal(passCards["pass-rate"].tone, "good");
  assert.equal(passCards["duration"].value, "1h 38m");
});

test("runKpiData handles the image build line, running runs, cancelled/invalid runs and no run", () => {
  const status = makeStatus();
  const imageRun = lineRuns(status, "npu_image")[0];
  const build = kpiByKey(imageRun, { isBuild: true });
  assert.equal(build["pass-rate"].label, "Build Rate");
  assert.equal(build["pass-rate"].value, "100.0%");
  assert.equal(build["jobs-passed"].value, "2/2");
  assert.equal(build["tests-passed"].value, "—");
  assert.equal(build["tests-passed"].sub, "build line — no tests");
  assert.equal(build["duration"].value, "30m");

  const runningRun = lineRuns(status, "npu_nightly_pr").find((run) => run.run_id === PR_RUNNING);
  const running = kpiByKey(runningRun, { now: NOW_RUNNING });
  assert.equal(running["jobs-passed"].value, "1/3");
  assert.equal(running["tests-passed"].value, "10/10");
  assert.equal(running["tests-passed"].sub, "2 jobs unknown");
  assert.equal(running["pass-rate"].value, "running");
  assert.equal(running["pass-rate"].tone, "running");
  assert.match(running["pass-rate"].valueHtml, /text-warning/);
  assert.equal(running["duration"].value, "1h");
  assert.equal(running["duration"].sub, "elapsed, still running");
  assert.equal(running["duration"].tone, "running");

  const cancelledRun = lineRuns(status, "npu_nightly_pr").find((run) => run.run_id === PR_CANCELLED);
  const cancelled = kpiByKey(cancelledRun, {});
  assert.equal(cancelled["pass-rate"].value, "—");
  assert.equal(cancelled["pass-rate"].sub, "excluded run");
  assert.equal(cancelled["jobs-passed"].value, "1/3");
  assert.equal(cancelled["skip-cncl"].value, "2");
  assert.equal(cancelled["duration"].value, "2m");

  const invalidRun = lineRuns(status, "npu_nightly").find((run) => run.run_id === INVALID_RUN);
  const invalidBlock = status.health.daily.find((entry) => entry.date === "2026-12-21").workflows.npu_nightly;
  const invalid = kpiByKey(invalidRun, { block: invalidBlock });
  assert.equal(invalid["jobs-passed"].value, "—");
  assert.equal(invalid["jobs-passed"].sub, "job list unavailable");
  assert.equal(invalid["failed"].value, "—");
  assert.equal(invalid["tests-passed"].value, "—");
  assert.equal(invalid["pass-rate"].value, "—");
  assert.equal(invalid["duration"].value, "—");

  const empty = runKpiData(null, {});
  assert.equal(empty.length, 6);
  assert.ok(empty.every((card) => card.value === "—"));
  assert.deepEqual(empty.map((card) => card.label), [
    "Jobs Passed",
    "Failed",
    "Skip/Cncl",
    "Tests Passed",
    "Pass Rate",
    "Total Duration",
  ]);
});

test("runKpiData uses single-run block fallback for legacy run records without jobs", () => {
  const run = makeRun(9001, 7, { conclusion: "failure", duration_minutes: 120, jobs: [] });
  const block = {
    runs: [run],
    run_count: 1,
    jobs_passed: 2,
    jobs_failed: 1,
    jobs_skipped: 1,
    jobs_total: 4,
    tests_passed: 59,
    tests_total: 60,
    tests_known_jobs: 2,
    tests_unknown_jobs: 1,
  };
  const cards = kpiByKey(run, { block });
  assert.equal(cards["jobs-passed"].value, "2/4");
  assert.equal(cards["failed"].value, "1");
  assert.equal(cards["skip-cncl"].value, "1");
  assert.equal(cards["tests-passed"].value, "59/60");
  assert.equal(cards["tests-passed"].sub, "1 job unknown");
  assert.equal(cards["pass-rate"].value, "0.0%");
  assert.equal(cards["duration"].value, "2h");
});

test("renderRunKpis renders six AMD-style cards with tone classes and tooltips", () => {
  const status = makeStatus();
  const failRun = lineRuns(status, "npu_nightly").find((run) => run.run_id === FAIL_RUN);
  const html = renderRunKpis(failRun, {
    median: 100,
    now: NOW_RUNNING,
  });
  assert.equal((html.match(/class="col"/g) || []).length, 6);
  assert.equal((html.match(/data-kpi="/g) || []).length, 6);
  for (const key of ["jobs-passed", "failed", "skip-cncl", "tests-passed", "pass-rate", "duration"]) {
    assert.ok(html.includes(`data-kpi="${key}"`), key);
  }
  assert.match(html, /class="fs-4 text-danger">1<\/strong>/);
  assert.match(html, /class="fs-4 text-danger">0\.0%<\/strong>/);
  assert.match(html, /<span class="text-success">4<\/span><span class="text-muted fs-6">\/6<\/span>/);
  assert.match(html, /<span class="text-success">59<\/span><span class="text-muted fs-6">\/60<\/span>/);
  assert.match(html, /kpi-sub">3 jobs unknown<\/div>/);
  assert.match(html, /title="4 passed, 1 failed, 1 skipped\/cancelled of 6 jobs in this run\."/);
  assert.match(html, /median/);
  assert.match(html, /text-warning-emphasis/);

  const imageRun = lineRuns(status, "npu_image")[0];
  const buildHtml = renderRunKpis(imageRun, { isBuild: true });
  assert.match(buildHtml, /Build Rate/);
  assert.match(buildHtml, /build line — no tests/);
  assert.doesNotMatch(buildHtml, />Pass Rate</);

  const runningRun = lineRuns(status, "npu_nightly_pr").find((run) => run.run_id === PR_RUNNING);
  const runningHtml = renderRunKpis(runningRun, { now: NOW_RUNNING });
  assert.match(runningHtml, /<span class="text-warning">running<\/span>/);
  assert.match(runningHtml, /elapsed, still running/);

  const emptyHtml = renderRunKpis(null);
  assert.equal((emptyHtml.match(/data-kpi="/g) || []).length, 6);
  assert.ok(emptyHtml.includes("—"));
});

/* --- Test Results job table -------------------------------------------------- */

test("renderJobRows mirrors AMD's columns and folds NPU tests/files into Job Name", () => {
  const html = renderJobRows(makeFailDetail());
  const ids = [...html.matchAll(/data-job-id="(\d+)"/g)].map((match) => match[1]);
  assert.deepEqual(ids, ["2003", "2006", "2005", "2004", "2002", "2001"]);

  const failRow = jobRowHtml(html, 2003);
  assert.match(failRow, /class="job-row job-row-fail"/);
  assert.match(failRow, /data-hardware="a3"/);
  assert.match(failRow, /data-state="fail"/);
  // AMD's six columns; NPU tests/files data sits in the Job Name cell.
  assert.equal((failRow.match(/<td\b/g) || []).length, 6);
  assert.match(failRow, /nightly-test-1-npu-a3 \/ nightly-test-1-npu-a3 \(1\)/);
  assert.match(failRow, /meta-badge--hw">A3/);
  assert.match(failRow, /badge status-badge fail/);
  assert.match(failRow, /1h 43m/);
  assert.match(failRow, /29\/30 tests · 2 failed files · 2 test files/);
  assert.match(failRow, /<details class="job-files__details job-files__details--failed">/);
  assert.doesNotMatch(failRow, /<details[^>]* open/);
  assert.match(failRow, /test\/registered\/npu\/test_fail\.py/);
  assert.match(failRow, /exit code 137/);
  assert.match(failRow, /test\/registered\/npu\/test_timeout\.py/);
  assert.match(failRow, /timeout 1800s/);
  assert.match(failRow, /Test Summary 29\/30 does not match TIMINGS 1\/2/);
  assert.match(failRow, /test\/registered\/npu\/test_ok_c\.py/);
  assert.match(failRow, /actions\/runs\/51104596975\/job\/2003/);
  assert.match(failRow, /rel="noopener"/);
  assert.match(failRow, /bi-box-arrow-up-right/);
  // Failed non-gate job without a report callback: an honest pending dash
  // until the AI-report index/date report has loaded.
  assert.match(failRow, /title="Pending — the CI Monitor report for this run's Beijing date has not loaded yet">—<\/span>/);
  assert.equal((failRow.match(/CI Monitor report for this run's Beijing date has not loaded yet/g) || []).length, 2);

  const cancelledRow = jobRowHtml(html, 2006);
  assert.match(cancelledRow, /class="badge status-badge cancelled"/);
  assert.match(cancelledRow, />Cancelled<\/span>/);
  assert.match(cancelledRow, /data-state="cancel"/);
  assert.match(cancelledRow, /log unavailable/);
  // Cause PR / In-flight fix stay empty for non-failed rows (as in AMD).
  assert.doesNotMatch(cancelledRow, /Pending — CI Monitor/);
  assert.match(cancelledRow, /<td><\/td>\s*<td><\/td>\s*<\/tr>/);

  const unparsedRow = jobRowHtml(html, 2005);
  assert.match(unparsedRow, /class="badge status-badge pass"/);
  assert.match(unparsedRow, />Pass<\/span>/);
  assert.match(unparsedRow, /log fetched; no Test Summary\/TIMINGS/);
  assert.match(unparsedRow, /data-state="pass"/);
  assert.match(unparsedRow, /<td><\/td>\s*<td><\/td>\s*<\/tr>/);

  const multiRow = jobRowHtml(html, 2004);
  assert.match(multiRow, /multi-node-poc-accuracy-odd-day/);
  assert.match(multiRow, /meta-badge--hw">A5/);
  assert.match(multiRow, /meta-badge--kind">multi-node/);
  assert.match(multiRow, /meta-badge--conditional[^>]*>Conditional/);
  assert.match(multiRow, /Case: deepseek_v4_flash_w8a8/);
  assert.match(multiRow, /log unavailable/);
  assert.match(multiRow, /data-hardware="a5"/);
  // No html_url: the Log column shows a dash, not a dead link.
  assert.match(multiRow, /<td class="text-center"><span class="text-muted">—<\/span><\/td>/);

  const passRow = jobRowHtml(html, 2002);
  assert.match(passRow, /30\/30 tests · 2 test files/);
  assert.match(passRow, /test\/registered\/npu\/test_ok_a\.py/);
  assert.match(passRow, /passed/);
  assert.match(passRow, />1h 38m</);

  const gateRow = jobRowHtml(html, 2001);
  assert.match(gateRow, /meta-badge--kind">gate/);
  assert.match(gateRow, /log unavailable/);
  assert.ok(!gateRow.includes("meta-badge--hw"));
  // This gate job passed: no Cause PR / In-flight fix cell, like AMD's passed rows.
  assert.match(gateRow, /<td><\/td>\s*<td><\/td>\s*<\/tr>/);
});

test("a failed gate-ish job shows AMD's gate cell and an empty In-flight fix", () => {
  const html = renderJobRows({
    run_id: 1,
    jobs: [
      makeJob({
        id: 50,
        name: "pr-test-npu / pr-test-npu-finish",
        suite: "pr-test-npu-finish",
        kind: "gate",
        hardware: null,
        conclusion: "failure",
      }),
      makeJob({
        id: 51,
        name: "pr-test-npu / extra-a-test-npu",
        suite: "extra-a-test-npu",
        kind: "test",
        hardware: "a3",
        conclusion: "failure",
      }),
    ],
  });
  const gateRow = jobRowHtml(html, 50);
  assert.match(gateRow, /<td><span class="text-muted small" title="Fails when a job it waits on failed; the CI monitor does not analyse it">gate<\/span><\/td>\s*<td><\/td>/);
  const testRow = jobRowHtml(html, 51);
  assert.match(testRow, /Pending — the CI Monitor report for this run's Beijing date has not loaded yet">—<\/span><\/td>/);
  assert.equal((testRow.match(/CI Monitor report for this run's Beijing date has not loaded yet/g) || []).length, 2);
});

test("renderJobRows maps failed jobs through the AI-report causeFix callback", () => {
  const html = renderJobRows(makeFailDetail(), {
    causeFix: (job) =>
      job.id === 2003
        ? {
            cause:
              '<a class="badge pr-badge cause" href="https://github.com/sgl-project/sglang/pull/1">Cause #1</a>',
            fix: '<span class="text-muted" title="Problem R1 in the 2026-12-27 report — no fix PR identified">—</span>',
          }
        : { cause: "—", fix: "—" },
  });
  const failRow = jobRowHtml(html, 2003);
  assert.match(failRow, /<td><a class="badge pr-badge cause" href="https:\/\/github\.com\/sgl-project\/sglang\/pull\/1">Cause #1<\/a><\/td>/);
  assert.match(failRow, /Problem R1 in the 2026-12-27 report — no fix PR identified/);
  // Passing/gate jobs never ask the callback: a failed gate keeps its gate
  // cell and an empty In-flight fix (a throwing callback proves it is not run).
  const gateHtml = renderJobRows(
    {
      run_id: 1,
      jobs: [
        makeJob({
          id: 50,
          name: "pr-test-npu / pr-test-npu-finish",
          suite: "pr-test-npu-finish",
          kind: "gate",
          hardware: null,
          conclusion: "failure",
        }),
      ],
    },
    {
      causeFix: () => {
        throw new Error("causeFix must not run for gate jobs");
      },
    },
  );
  const gateRow = jobRowHtml(gateHtml, 50);
  assert.match(gateRow, /<td><span class="text-muted small" title="Fails when a job it waits on failed; the CI monitor does not analyse it">gate<\/span><\/td>\s*<td><\/td>/);
  const passRow = jobRowHtml(html, 2002);
  assert.match(passRow, /<td><\/td>\s*<td><\/td>\s*<\/tr>/);
  // A callback result missing one cell falls back to an honest dash.
  const partial = renderJobRows(
    { run_id: 1, jobs: [makeJob({ id: 77, conclusion: "failure" })] },
    { causeFix: () => ({ cause: "cause-html" }) },
  );
  const partialRow = jobRowHtml(partial, 77);
  assert.match(partialRow, /<td>cause-html<\/td>/);
  assert.match(partialRow, /No cause PR identified|No fix PR identified/);
});

test("renderJobRows returns an empty-state row for a run without jobs", () => {
  assert.match(
    renderJobRows({ run_id: 1, jobs: [] }),
    /No jobs were recorded for this run\./,
  );
  assert.match(renderJobRows(null), /No jobs were recorded for this run\./);
  const emptyRow = renderJobRows(null);
  assert.match(emptyRow, /colspan="6"/);
  assert.match(emptyRow, /class="table-empty-row"/);
});

test("renderJobRows handles build jobs, running/queued jobs and escaping", () => {
  const build = renderJobRows(makeImageDetail());
  const buildRow = jobRowHtml(build, 4001);
  assert.match(buildRow, /meta-badge--kind">build/);
  assert.match(buildRow, /meta-badge--hw">A3/);
  assert.match(buildRow, /20m/);
  // Build/merge jobs have no tests/files details and no test counts.
  assert.doesNotMatch(buildRow, /<details/);
  assert.doesNotMatch(buildRow, /log unavailable/);
  assert.doesNotMatch(buildRow, /tests/);
  assert.match(buildRow, /actions\/runs\/51104597000\/job\/4001/);
  const mergeRow = jobRowHtml(build, 4002);
  assert.match(mergeRow, /meta-badge--kind">merge/);
  assert.match(mergeRow, /merge multi-arch manifest/);
  assert.match(mergeRow, /<td class="text-center"><span class="text-muted">—<\/span><\/td>/);

  const running = renderJobRows(makeRunningDetail());
  const inProgress = jobRowHtml(running, 3005);
  assert.match(inProgress, /class="badge status-badge in_progress"/);
  assert.match(inProgress, />In progress<\/span>/);
  assert.match(inProgress, /data-state="running"/);
  assert.match(inProgress, /—/);
  const queued = jobRowHtml(running, 3006);
  assert.match(queued, /class="badge status-badge queued"/);
  assert.match(queued, />Queued<\/span>/);
  assert.deepEqual(
    [...running.matchAll(/data-job-id="(\d+)"/g)].map((match) => match[1]),
    ["3005", "3006", "3004"],
  );

  // A job with parsed tests but no file details still shows its test count.
  const countsOnly = renderJobRows({
    run_id: 1,
    jobs: [
      makeJob({
        id: 10,
        tests_passed: 5,
        tests_total: 5,
        log_available: true,
        log_parsed: true,
        tests: [],
      }),
    ],
  });
  assert.match(countsOnly, /job-name__tests"><span class="text-success">5<\/span><span class="text-muted">\/5<\/span> tests/);

  const evil = renderJobRows({
    run_id: 1,
    jobs: [
      makeJob({
        id: 1,
        name: "<img src=x onerror=alert(1)>",
        suite: "<b>suite</b>",
        html_url: "javascript:alert(1)",
      }),
    ],
  });
  assert.ok(!evil.includes("<img"));
  assert.ok(!evil.includes("<b>"));
  assert.ok(evil.includes("&lt;img src=x onerror=alert(1)&gt;"));
  assert.ok(!evil.includes("javascript:"));
});

/* --- matrix Pass / Total, jobs badge and run-meta title ---------------------- */

test("matrixPassTotals computes AMD's Pass / Total per date from visible lines and hardware", () => {
  const status = makeStatus();
  const all = matrixPassTotals(status, {});
  assert.deepEqual(all["2026-12-24"], { passed: 6, total: 8, known: true });
  assert.deepEqual(all["2026-12-23"], { passed: 5, total: 5, known: true });
  assert.deepEqual(all["2026-12-22"], { passed: 1, total: 1, known: true });
  // Dates without any known pass/fail jobs are unknown (`—`), never a fake 0/0.
  for (const date of ["2026-12-21", "2026-12-20", "2026-12-19", "2026-12-18"]) {
    assert.deepEqual(all[date], { passed: 0, total: 0, known: false }, date);
  }
  assert.equal(all["2026-12-24"].total, 8);

  const a3 = matrixPassTotals(status, { hardware: "a3" });
  assert.deepEqual(a3["2026-12-24"], { passed: 4, total: 5, known: true });
  assert.deepEqual(a3["2026-12-23"], { passed: 4, total: 4, known: true });
  assert.deepEqual(a3["2026-12-22"], { passed: 1, total: 1, known: true });
  assert.deepEqual(a3["2026-12-21"], { passed: 0, total: 0, known: false });

  const pr = matrixPassTotals(status, { line: "npu_nightly_pr" });
  assert.deepEqual(pr["2026-12-24"], { passed: 2, total: 3, known: true });
  assert.deepEqual(pr["2026-12-23"], { passed: 1, total: 1, known: true });
  const image = matrixPassTotals(status, { line: "npu_image" });
  assert.deepEqual(image["2026-12-23"], { passed: 2, total: 2, known: true });
  assert.deepEqual(image["2026-12-24"], { passed: 0, total: 0, known: false });

  // Legacy runs with no embedded jobs fall back to block counts without hardware.
  const legacy = makeStatus();
  const run = legacy.health.daily.find((entry) => entry.date === "2026-12-23").workflows.npu_nightly.runs[0];
  run.jobs = [];
  const fallback = matrixPassTotals(legacy, { line: "npu_nightly" });
  assert.equal(fallback["2026-12-23"].known, false);
});

test("renderMatrixRows appends AMD's Pass / Total footer row", () => {
  const status = makeStatus();
  const html = renderMatrixRows(makeMatrix(), {
    lineOrder: LINE_ORDER,
    lineLabels: Object.fromEntries(LINE_ORDER.map((id) => [id, WORKFLOW_LABELS[id]])),
    passTotals: matrixPassTotals(status, {}),
  });
  assert.match(html, /<tr class="matrix-total-row"><td class="matrix-task" style="background: #f8f9fa;">Pass \/ Total<\/td>/);
  const footer = html.match(/<tr class="matrix-total-row">[\s\S]*?<\/tr>/)[0];
  const cells = [...footer.matchAll(/<td class="text-center([^"]*)">([^<]+)<\/td>/g)].map((match) => [match[1].trim(), match[2]]);
  assert.deepEqual(cells, [
    ["text-danger", "6/8"],
    ["text-success", "5/5"],
    ["text-success", "1/1"],
    ["text-muted", "—"],
    ["text-muted", "—"],
    ["text-muted", "—"],
    ["text-muted", "—"],
  ]);
  // Without passTotals the footer is omitted (default renderer stays reusable).
  assert.doesNotMatch(renderMatrix(makeMatrix(), {}), /matrix-total-row/);
});

test("jobsBadge and runMetaTitle report selected-run facts", () => {
  const status = makeStatus();
  const failRun = lineRuns(status, "npu_nightly").find((run) => run.run_id === FAIL_RUN);
  const detail = makeFailDetail();
  assert.equal(jobsBadge(failRun, detail), "4/6 passed");
  assert.equal(jobsBadge(failRun, null), "4/6 passed");
  assert.equal(jobsBadge(null, detail), "Select a run");

  const legacy = makeRun(9001, 7, { jobs: [], conclusion: "failure" });
  const block = {
    runs: [legacy],
    run_count: 1,
    jobs_passed: 2,
    jobs_failed: 1,
    jobs_skipped: 1,
    jobs_total: 4,
  };
  assert.equal(jobsBadge(legacy, null, { block }), "2/4 passed");
  assert.equal(jobsBadge(makeRun(1, 1, { jobs: [], status: "in_progress", conclusion: null }), null), "running");
  assert.equal(jobsBadge(makeRun(1, 1, { jobs: [] }), null), "—");

  // Plain-text tooltip (no HTML): run id, created with named zone, head, attempt, duration.
  const meta = runMetaTitle(failRun, detail, { now: NOW_RUNNING });
  assert.equal(
    meta,
    "Run 51104596975 · Created 2026/12/24 GMT+8 00:05:00 · Head c23de43 · Attempt 2 · Duration 7h 1m",
  );
  assert.equal(runMetaTitle(null, null), "");
  setActiveTimeZone("UTC");
  const utcMeta = runMetaTitle(failRun, detail, { now: NOW_RUNNING });
  assert.match(utcMeta, /Created 2026\/12\/23 UTC 16:05:00/);
  setActiveTimeZone("Asia/Shanghai");
  const evilMeta = runMetaTitle(
    { run_id: "<b>", head_sha: "<i>", created_at: "2026-12-24T00:00:00Z", jobs: [] },
    null,
  );
  // Plain text is safe in a title attribute (set via the DOM, never innerHTML).
  assert.ok(!evilMeta.includes("<span"));
  assert.ok(!evilMeta.includes("<div"));
  assert.match(evilMeta, /Run <b>/);
});

/* --- matrix ------------------------------------------------------------------ */

test("renderMatrixHead lists Task then dates newest-first with weekday", () => {
  const head = renderMatrixHead(makeMatrix());
  assert.match(head, /<th class="matrix-task"[^>]*>Task<\/th>/);
  const dates = [...head.matchAll(/<time datetime="([^"]+)">([^<]+)<\/time>/g)].map(
    (match) => [match[1], match[2]],
  );
  assert.deepEqual(dates, [
    ["2026-12-24", "12/24"],
    ["2026-12-23", "12/23"],
    ["2026-12-22", "12/22"],
    ["2026-12-21", "12/21"],
    ["2026-12-20", "12/20"],
    ["2026-12-19", "12/19"],
    ["2026-12-18", "12/18"],
  ]);
  assert.match(head, />Thu</);
});

test("renderMatrixRows groups by line and renders every cell state with symbols and tooltips", () => {
  const matrix = makeMatrix();
  const html = renderMatrixRows(matrix, {
    lineOrder: LINE_ORDER,
    lineLabels: Object.fromEntries(LINE_ORDER.map((id) => [id, WORKFLOW_LABELS[id]])),
    repo: "sgl-project/sglang",
  });
  const rows = html.match(/<tr class="matrix-row[^"]*"/g) || [];
  assert.equal(rows.length, 8);
  const groups = [...html.matchAll(/<tr class="wf-section-header"><td colspan="8">([\s\S]*?)<\/td><\/tr>/g)].map(
    (match) => match[1],
  );
  assert.equal(groups.length, 3);
  assert.match(groups[0], /Nightly Test \(NPU\)/);
  assert.match(groups[0], /4 job rows/);
  assert.match(groups[1], /Nightly PR Test \(NPU\)/);
  assert.match(groups[1], /2 job rows/);
  assert.match(groups[2], /Release Docker Images Nightly \(NPU\)/);
  assert.match(groups[2], /2 job rows/);

  const states = new Set([...html.matchAll(/class="matrix-cell[^"]*cell--([a-z_]+)"/g)].map((m) => m[1]));
  for (const state of [
    "pass",
    "fail",
    "skip",
    "missing",
    "not_scheduled",
    "conditional",
    "running",
    "unknown",
  ]) {
    assert.ok(states.has(state), `missing state ${state}`);
  }
  for (const symbol of ["✓", "✗", "○", "⊘", "·", "◐", "⧖", "?"]) {
    assert.ok(html.includes(`>${symbol}<`), `missing symbol ${symbol}`);
  }

  const row1 = matrixRowHtml(html, "nightly-test-1-npu-a3");
  assert.match(row1, /data-line-id="npu_nightly"/);
  assert.match(row1, /data-hardware="a3"/);
  assert.match(row1, /data-conditional="false"/);
  assert.match(row1, /data-persistent="false"/);
  assert.match(row1, /matrix-row__meta-text">A3 · test/);
  assert.match(row1, /title="2026-12-24: Fail · 1 run 51104596975 · 1 job 2003 · tests 59\/60"/);
  assert.match(row1, /class="matrix-cell__tests"[^>]*>59\/60</);
  assert.match(row1, /matrix-fail-link cell--fail" data-state="fail" href="https:\/\/github\.com\/sgl-project\/sglang\/actions\/runs\/51104596975\/job\/2003"/);
  assert.match(row1, /title="2026-12-20: Missing · Expected slot with no valid run · tests —"/);
  assert.match(row1, /title="2026-12-21: Skip · 1 run 51104596990 · tests —"/);
  assert.match(row1, /title="2026-12-22: Not scheduled · No expected slot on this day · tests —"/);
  assert.match(row1, /matrix-cell__tests"[^>]*>30\/30</);

  const multiRow = matrixRowHtml(html, "multi-node-poc-accuracy-odd-day");
  assert.match(multiRow, /data-hardware="a5"/);
  assert.match(multiRow, /data-conditional="true"/);
  assert.match(multiRow, /matrix-row__case">deepseek_v4_flash_w8a8/);
  assert.match(multiRow, /meta-badge--conditional[^>]*>Conditional/);
  assert.match(multiRow, /matrix-row__meta-text">A5 · multi-node/);
  assert.match(multiRow, /data-state="conditional"/);

  const persistentRow = matrixRowHtml(html, "nightly-test-2-npu-a3");
  assert.match(persistentRow, /matrix-row--persistent/);
  assert.match(persistentRow, /data-persistent="true"/);
  assert.match(persistentRow, /Persistent failure \(4 fails\)/);
  assert.match(persistentRow, /title="Persistent failure: 4 failed day\(s\) and 4 consecutive failure\(s\)/);

  const explicitRow = matrixRowHtml(html, "persisted-pr-job");
  assert.match(explicitRow, /matrix-row--persistent/);
  assert.match(explicitRow, /Persistent failure \(5 fails\)/);
  assert.match(explicitRow, /title="Persistent failure: 5 failed day\(s\) and 1 consecutive failure\(s\)/);

  const unknownRow = matrixRowHtml(html, "unknown-job");
  assert.match(unknownRow, /data-state="unknown"/);
  assert.match(unknownRow, />\?<\/span>/);
  assert.match(unknownRow, /title="2026-12-24: Unknown · tests —"/);

  const runningRow = matrixRowHtml(html, "nightly-test-1-npu-a3", "npu_nightly_pr");
  assert.match(runningRow, /data-state="running"/);
  assert.match(runningRow, />⧖<\/span>/);
  assert.match(runningRow, /title="2026-12-23: Running · Still running · 1 run 51104597003 · tests —"/);
});

test("renderMatrixRows applies line, hardware and only-failed filters", () => {
  const matrix = makeMatrix();
  const lineLabels = Object.fromEntries(LINE_ORDER.map((id) => [id, WORKFLOW_LABELS[id]]));
  const suiteCount = (html) => (html.match(/<tr class="matrix-row[^"]*"/g) || []).length;

  const onlyFailed = renderMatrixRows(matrix, { filters: { onlyFailed: true } });
  assert.equal(suiteCount(onlyFailed), 6);
  assert.match(onlyFailed, /nightly-test-1-npu-a3/);
  assert.match(onlyFailed, /nightly-test-2-npu-a3/);
  assert.match(onlyFailed, /persisted-pr-job/);
  assert.doesNotMatch(onlyFailed, /unknown-job/);
  assert.doesNotMatch(onlyFailed, /multi-node-poc-accuracy-odd-day/);

  const a3 = renderMatrixRows(matrix, { filters: { hardware: "a3" } });
  assert.equal(suiteCount(a3), 5);
  assert.doesNotMatch(a3, /data-hardware="a5"/);
  assert.match(a3, /build amd64-a3/);

  const pr = renderMatrixRows(matrix, {
    filters: { line: "npu_nightly_pr" },
    lineOrder: LINE_ORDER,
    lineLabels,
  });
  assert.equal(suiteCount(pr), 2);
  assert.match(pr, /Nightly PR Test \(NPU\)/);
  assert.doesNotMatch(pr, /Nightly Test \(NPU\)/);

  const image = renderMatrixRows(matrix, { filters: { line: "npu_image" } });
  assert.equal(suiteCount(image), 2);
  assert.match(image, /build amd64-a3/);
  assert.match(image, /merge multi-arch manifest/);

  const none = renderMatrixRows(matrix, { filters: { line: "npu_image", hardware: "a5" } });
  assert.match(none, /No job rows match the current filters\./);
  assert.match(
    renderMatrixRows(matrix, { filters: { hardware: "950" }, emptyMessage: "Nothing here." }),
    /Nothing here\./,
  );
  assert.match(
    renderMatrixRows({ columns: DATES, rows: [] }, { emptyMessage: "No rows match." }),
    /No rows match\./,
  );
});

test("renderMatrixRows omits fail links without a validated repo and escapes upstream strings", () => {
  const matrix = makeMatrix();
  const withoutRepo = renderMatrixRows(matrix, {});
  assert.doesNotMatch(withoutRepo, /matrix-fail-link/);
  assert.match(withoutRepo, /class="matrix-cell cell--fail"/);

  const evil = makeMatrix();
  evil.rows[0].suite = '<img src=x onerror="alert(1)">';
  evil.rows[0].case = "<b>case</b>";
  evil.rows[0].cells[6].job_ids = [2003];
  const html = renderMatrixRows(evil, { repo: "evil/../repo" });
  assert.ok(!html.includes("<img"));
  assert.ok(!html.includes("<b>case</b>"));
  assert.ok(html.includes("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;"));
  assert.doesNotMatch(html, /matrix-fail-link/);
});

test("renderMatrix wraps head and body with the page hooks", () => {
  const html = renderMatrix(makeMatrix(), { repo: "sgl-project/sglang" });
  assert.match(html, /^<table class="table table-sm table-striped mb-0 small" id="matrix-table">/);
  assert.match(html, /<thead class="table-light" id="matrix-head"><tr><th class="matrix-task"/);
  assert.match(html, /<tbody id="matrix-body">/);
  assert.equal((html.match(/<tr class="matrix-row[^"]*"/g) || []).length, 8);
});

test("renderMatrixSlotCoverage surfaces met, missed (with local times) and pending slots", () => {
  const status = makeStatus();
  const html = renderMatrixSlotCoverage(makeMatrix(), status, {});
  assert.match(html, /Nightly Test \(NPU\)/);
  assert.match(html, /Slots met: 5\/7/);
  assert.match(html, /Missed slots: 1/);
  assert.match(html, /\(2026\/12\/20 GMT\+8 00:00:00\)/);
  assert.match(html, /1 slot pending/);
  assert.match(html, /next: 2026\/12\/24 GMT\+8 22:00:00/);
  assert.match(html, /Nightly PR Test \(NPU\)/);
  assert.match(html, /Slots met: 12\/14/);
  assert.match(html, /Missed slots: 2/);
  assert.match(html, /\(2026\/12\/11 GMT\+8 04:00:00, 2026\/12\/12 GMT\+8 04:00:00\)/);
  assert.match(html, /Release Docker Images Nightly \(NPU\)/);
  assert.match(html, /Slots met: 6\/7/);

  const pr = renderMatrixSlotCoverage(makeMatrix(), status, { selectedLine: "npu_nightly_pr" });
  assert.match(pr, /Nightly PR Test \(NPU\)/);
  assert.doesNotMatch(pr, /Nightly Test \(NPU\)/);
  assert.doesNotMatch(pr, /Release Docker Images/);

  const fallback = renderMatrixSlotCoverage(
    { columns: DATES, rows: [] },
    status,
    { selectedLine: "npu_image" },
  );
  assert.match(fallback, /Slots met: 6\/7/);

  const none = renderMatrixSlotCoverage(
    { columns: DATES, rows: [], slot_coverage: {} },
    { workflows: { npu_nightly: { label: "Nightly Test (NPU)" } }, health: { summary: {} } },
    {},
  );
  assert.match(none, /Slot coverage: —/);
  assert.equal(renderMatrixSlotCoverage(null, null, {}), "");
});

/* --- trend ------------------------------------------------------------------- */

test("trendSeries uses run-based pass rate per day, gaps for missing days and test lines only", () => {
  const status = makeStatus();
  const trend = trendSeries(status);
  assert.equal(trend.metric, "pass_rate");
  assert.deepEqual(trend.dates, DATES);
  assert.deepEqual(trend.labels, ["12/18", "12/19", "12/20", "12/21", "12/22", "12/23", "12/24"]);
  assert.deepEqual(trend.series.map((item) => item.line_id), ["npu_nightly", "npu_nightly_pr"]);
  assert.ok(!trend.series.some((item) => item.line_id === "npu_image"));
  const byId = Object.fromEntries(trend.series.map((item) => [item.line_id, item]));
  // nightly: invalid run excluded; pass 12/23; fail 12/24.
  assert.deepEqual(byId.npu_nightly.data, [null, null, null, null, null, 100, 0]);
  // PR: cancelled run excluded from denominator; running excluded; 12/24 = 1 pass / 2 completed.
  assert.deepEqual(byId.npu_nightly_pr.data, [null, null, null, null, null, null, 50]);
  assert.deepEqual(byId.npu_nightly_pr.counts[6], {
    passed: 1,
    failed: 1,
    total: 2,
    runs: 2,
    minutes: 87,
    durationKnown: true,
  });
  assert.deepEqual(byId.npu_nightly_pr.counts[4], {
    passed: 0,
    failed: 0,
    total: 0,
    runs: 1,
    minutes: 2,
    durationKnown: true,
  });
  assert.deepEqual(byId.npu_nightly.counts[3], {
    passed: 0,
    failed: 0,
    total: 0,
    runs: 0,
    minutes: 0,
    durationKnown: false,
  });
  assert.deepEqual(trendSeries(null), {
    metric: "pass_rate",
    dates: [],
    labels: [],
    series: [],
  });
});

test("trendSeries duration mode sums completed valid run durations in hours", () => {
  const status = makeStatus();
  const trend = trendSeries(status, { metric: "duration" });
  assert.equal(trend.metric, "duration");
  const byId = Object.fromEntries(trend.series.map((item) => [item.line_id, item]));
  // nightly: 12/23 98m -> 1.6h; 12/24 420.5m -> 7.0h; invalid 12/21 excluded.
  assert.deepEqual(byId.npu_nightly.data, [null, null, null, null, null, 1.6, 7]);
  // PR: 12/22 cancelled 2m -> 0.0h; 12/23 running excluded; 12/24 51+36=87m -> 1.5h.
  assert.deepEqual(byId.npu_nightly_pr.data, [null, null, null, null, 0, null, 1.5]);
  assert.equal(byId.npu_nightly_pr.counts[6].minutes, 87);
  assert.equal(byId.npu_nightly_pr.counts[6].runs, 2);
});

test("trendSeries honours the line filter and never trends the image build line", () => {
  const status = makeStatus();
  const pr = trendSeries(status, { lineId: "npu_nightly_pr" });
  assert.deepEqual(pr.series.map((item) => item.line_id), ["npu_nightly_pr"]);
  const nightly = trendSeries(status, { lineId: "npu_nightly" });
  assert.deepEqual(nightly.series.map((item) => item.line_id), ["npu_nightly"]);
  assert.deepEqual(trendSeries(status, { lineId: "npu_image" }).series, []);
  assert.deepEqual(trendSeries(status, { lineId: "missing" }).series, []);
});

test("trend colours follow AMD's line palette and pass-rate bands", () => {
  assert.equal(trendColorFor("npu_nightly", 0), "#6f42c1");
  assert.equal(trendColorFor("npu_nightly_pr", 1), "#fd7e14");
  assert.equal(trendColorFor("unknown-line", 3), "#0d6efd");
  assert.equal(passRateColor(100), "#198754");
  assert.equal(passRateColor(91), "#198754");
  assert.equal(passRateColor(90), "#ffc107");
  assert.equal(passRateColor(70), "#ffc107");
  assert.equal(passRateColor(50), "#dc3545");
  assert.equal(passRateColor(null), "#adb5bd");
});

/* --- run selector and links -------------------------------------------------- */

test("githubMenuLinks and workflowActionLinks expose NPU GitHub links only", () => {
  const status = makeStatus();
  const links = githubMenuLinks(status);
  assert.deepEqual(links, {
    nightly: WORKFLOW_URLS.npu_nightly,
    pr_test: WORKFLOW_URLS.npu_nightly_pr,
    image: WORKFLOW_URLS.npu_image,
    repo: "https://github.com/sgl-project/sglang",
    status: "https://www.githubstatus.com/",
  });
  assert.ok(!("nvidia" in links));
  assert.ok(!JSON.stringify(links).match(/NVIDIA|\bNV\b/));
  assert.deepEqual(workflowActionLinks(status), {
    npu_nightly: WORKFLOW_URLS.npu_nightly,
    npu_nightly_pr: WORKFLOW_URLS.npu_nightly_pr,
    npu_image: WORKFLOW_URLS.npu_image,
  });

  const unsafe = makeStatus();
  unsafe.workflows.npu_nightly.html_url = "javascript:alert(1)";
  unsafe.workflows.npu_image.html_url = "";
  unsafe.source.repo = "not a repo";
  const safeLinks = githubMenuLinks(unsafe);
  assert.equal(safeLinks.nightly, "");
  assert.equal(safeLinks.image, "");
  assert.equal(safeLinks.repo, "https://github.com/sgl-project/sglang");
  assert.deepEqual(workflowActionLinks(unsafe), {
    npu_nightly_pr: WORKFLOW_URLS.npu_nightly_pr,
  });
});

/* --- warnings, errors, filters, helpers -------------------------------------- */

test("renderWarnings renders one collapsed Bootstrap warning alert and escapes content", () => {
  const status = makeStatus();
  const html = renderWarnings(status.warnings, { degraded: true });
  assert.match(html, /^<details class="alert alert-warning warning-alert py-2 px-3 mb-3" role="alert" data-degraded="true">/);
  assert.doesNotMatch(html, /<details[^>]*\bopen\b/);
  assert.equal((html.match(/<details/g) || []).length, 1);
  assert.match(html, /Degraded snapshot/);
  assert.match(html, /2 data warnings/);
  assert.match(html, /some logs or job details were unavailable; test counts may show —/);
  assert.match(html, /Click to expand\./);
  assert.match(html, /LOG_FETCH_FAILED/);
  assert.match(html, /LOG_FETCH_CAPPED/);
  assert.match(html, /Source: npu_nightly/);
  assert.match(html, /2026\/12\/25 GMT\+8 08:00:00/);
  assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
  assert.ok(!html.includes("<script>"));
  assert.equal((html.match(/class="warning-item"/g) || []).length, 2);

  const plain = renderWarnings(status.warnings, { degraded: false });
  assert.match(plain, /^<details class="alert alert-warning warning-alert py-2 px-3 mb-3" role="alert">/);
  assert.match(plain, /Data warnings/);
  assert.doesNotMatch(plain, /Degraded snapshot/);

  const degradedOnly = renderWarnings([], { degraded: true });
  assert.match(degradedOnly, /^<div class="alert alert-warning warning-alert py-2 px-3 mb-3" role="alert" data-degraded="true">/);
  assert.match(degradedOnly, /Degraded snapshot/);
  assert.doesNotMatch(degradedOnly, /<details/);

  assert.equal(renderWarnings([], { degraded: false }), "");
  assert.equal(renderWarnings(null, {}), "");
  assert.equal(renderWarnings([{}], {}), "");
});

test("renderErrorAlert renders a Bootstrap danger alert with optional Retry and escapes text", () => {
  const html = renderErrorAlert("Snapshot <missing>", "HTTP 404 <x>", {
    retryAttr: "data-retry-status",
    retryLabel: "Retry now",
  });
  assert.match(html, /class="alert alert-danger/);
  assert.match(html, /role="alert"/);
  assert.match(html, /Snapshot &lt;missing&gt;/);
  assert.match(html, /HTTP 404 &lt;x&gt;/);
  assert.match(html, /data-retry-status/);
  assert.match(html, /Retry now/);
  const plain = renderErrorAlert("Title", "Message");
  assert.match(plain, /Title/);
  assert.doesNotMatch(plain, /<button/);
});

test("applyFilters filters matrix rows and job rows by line, hardware and abnormal state", () => {
  const status = makeStatus();
  const rows = status.job_status_matrix.rows;
  const ids = (list) => list.map((row) => `${row.line_id}:${row.suite}`);
  assert.equal(applyFilters(rows, {}).length, 8);
  assert.deepEqual(ids(applyFilters(rows, { line: "npu_nightly_pr" })), [
    "npu_nightly_pr:nightly-test-1-npu-a3",
    "npu_nightly_pr:persisted-pr-job",
  ]);
  assert.equal(applyFilters(rows, { hardware: "a3" }).length, 5);
  assert.equal(applyFilters(rows, { onlyFailed: true }).length, 6);
  assert.deepEqual(
    ids(applyFilters(rows, { line: "npu_nightly", hardware: "a5" })),
    ["npu_nightly:multi-node-poc-accuracy-odd-day"],
  );
  assert.deepEqual(applyFilters(rows, { hardware: "950" }), []);
  assert.deepEqual(applyFilters(null, {}), []);

  const jobs = failRunJobs();
  const jobIds = (list) => list.map((job) => job.id);
  assert.deepEqual(jobIds(applyFilters(jobs, {})), [2001, 2002, 2003, 2004, 2005, 2006]);
  assert.deepEqual(jobIds(applyFilters(jobs, { hardware: "a3" })), [2002, 2003, 2005, 2006]);
  assert.deepEqual(jobIds(applyFilters(jobs, { onlyFailed: true })), [2003, 2006]);
  assert.deepEqual(jobIds(applyFilters(jobs, { hardware: "a5" })), [2004]);
  assert.deepEqual(jobIds(applyFilters(jobs, { hardware: "950" })), []);
});

test("hasAnyRuns checks summary runs and daily run counts", () => {
  assert.equal(hasAnyRuns(makeStatus()), true);
  assert.equal(
    hasAnyRuns({ workflows: {}, health: { summary: {}, daily: [{ workflows: {} }] } }),
    false,
  );
  assert.equal(
    hasAnyRuns({
      health: {
        summary: {},
        daily: [{ workflows: { npu_image: { run_count: 1 } } }],
      },
    }),
    true,
  );
  assert.equal(hasAnyRuns(null), false);
});

/* --- run search + status filter (FR-NC-12) -------------------------------- */

test("run status buckets and filters classify runs from the status JSON", () => {
  assert.equal(runStatusBucket(classifyRun({ conclusion: "success" })), "passed");
  assert.equal(runStatusBucket(classifyRun({ conclusion: "failure" })), "failed");
  assert.equal(runStatusBucket(classifyRun({ conclusion: "timed_out" })), "failed");
  assert.equal(runStatusBucket(classifyRun({ conclusion: "startup_failure" })), "failed");
  assert.equal(runStatusBucket(classifyRun({ conclusion: "skipped" })), "skipped");
  assert.equal(runStatusBucket(classifyRun({ conclusion: "cancelled" })), "cancelled");
  assert.equal(runStatusBucket(classifyRun({ status: "queued", conclusion: null })), "running");
  assert.equal(runStatusBucket(classifyRun({ status: "in_progress", conclusion: null })), "running");
  assert.equal(runStatusBucket(classifyRun({ ongoing: true, conclusion: "success" })), "running");
  assert.equal(runStatusBucket(classifyRun({ conclusion: "action_required" })), "other");

  const status = makeStatus();
  const all = runsForSelection(status, "");
  const ids = (filters) =>
    all
      .filter((run) => runMatchesFilters(status, run, filters))
      .map((run) => run.run_id)
      .sort((a, b) => a - b);
  assert.deepEqual(ids({ status: "failed" }), [PR_FAIL, FAIL_RUN].sort((a, b) => a - b));
  assert.deepEqual(ids({ status: "passed" }), [PASS_RUN, PR_PASS, IMAGE_RUN].sort((a, b) => a - b));
  assert.deepEqual(ids({ status: "running" }), [PR_RUNNING]);
  assert.deepEqual(ids({ status: "skipped" }), [INVALID_RUN]);
  assert.deepEqual(ids({ status: "cancelled" }), [PR_CANCELLED]);
  assert.equal(ids({ status: "all" }).length, all.length);
  assert.equal(ids({ status: "not-a-filter" }).length, all.length);
  assert.equal(ids({}).length, all.length);

  assert.equal(runFiltersActive({}), false);
  assert.equal(runFiltersActive({ search: "   " }), false);
  assert.equal(runFiltersActive({ status: "all" }), false);
  assert.equal(runFiltersActive({ status: "bogus" }), false);
  assert.equal(runFiltersActive({ search: "x" }), true);
  assert.equal(runFiltersActive({ status: "failed" }), true);
});

function classifyRun(overrides) {
  return { run_id: 1, status: "completed", conclusion: "success", ongoing: false, ...overrides };
}

test("run search matches id, number, date, commit, status, workflow and multiple tokens", () => {
  const status = makeStatus();
  const all = runsForSelection(status, "");
  const run = all.find((item) => item.run_id === PR_FAIL);
  assert.ok(run);
  run.head_sha = "abc1234def567890abc1234def567890abc1234d";
  const matches = (search) =>
    all.filter((item) => runMatchesSearch(status, item, search)).map((item) => item.run_id);

  assert.equal(matches("").length, all.length);
  assert.equal(matches("   ").length, all.length);
  assert.deepEqual(matches(String(PR_FAIL)).sort((a, b) => a - b), [PR_FAIL]);
  assert.deepEqual(matches("#44"), [PR_FAIL]);
  assert.deepEqual(matches("#51104597001"), [PR_FAIL]);
  assert.deepEqual(matches("abc1234"), [PR_FAIL]);
  assert.deepEqual(matches("ABC1234"), [PR_FAIL]);
  assert.deepEqual(matches("partial-sha"), []);
  for (const date of ["2026-12-24", "12/24", "12-24"]) {
    const found = matches(date);
    assert.ok(found.includes(PR_FAIL), date);
    assert.ok(found.includes(FAIL_RUN), date);
    assert.ok(found.includes(PR_PASS), date);
    assert.ok(!found.includes(PR_RUNNING), date);
  }
  assert.deepEqual(matches("failed").sort((a, b) => a - b), [PR_FAIL, FAIL_RUN].sort((a, b) => a - b));
  assert.deepEqual(matches("failure").sort((a, b) => a - b), [PR_FAIL, FAIL_RUN].sort((a, b) => a - b));
  assert.deepEqual(matches("passed").sort((a, b) => a - b), [PASS_RUN, PR_PASS, IMAGE_RUN].sort((a, b) => a - b));
  assert.deepEqual(matches("running"), [PR_RUNNING]);
  assert.deepEqual(matches("in_progress"), [PR_RUNNING]);
  assert.deepEqual(matches("skipped"), [INVALID_RUN]);
  assert.deepEqual(matches("cancelled"), [PR_CANCELLED]);
  // Workflow/line metadata comes from the snapshot's status JSON.
  assert.deepEqual(
    matches("nightly-test-npu").sort((a, b) => a - b),
    [PASS_RUN, FAIL_RUN, INVALID_RUN].sort((a, b) => a - b),
  );
  assert.deepEqual(
    matches("nightly-pr-test-npu").sort((a, b) => a - b),
    [PR_CANCELLED, PR_RUNNING, PR_FAIL, PR_PASS].sort((a, b) => a - b),
  );
  assert.deepEqual(
    matches("nightly pr test").sort((a, b) => a - b),
    [PR_CANCELLED, PR_RUNNING, PR_FAIL, PR_PASS].sort((a, b) => a - b),
  );
  assert.deepEqual(matches("pr").sort((a, b) => a - b), [PR_CANCELLED, PR_RUNNING, PR_FAIL, PR_PASS].sort((a, b) => a - b));
  // Multiple terms must all match (AND, not OR).
  assert.deepEqual(matches("failed nightly-pr"), [PR_FAIL]);
  assert.deepEqual(matches("failed nightly-test"), [FAIL_RUN]);
  assert.deepEqual(matches("no-such-run"), []);
});

test("overview rows, default selection and empty states honour run search/status filters", () => {
  const status = makeStatus();
  const failedRows = overviewRows(status, { status: "failed" });
  assert.deepEqual(
    failedRows.map((row) => row.run.run_id).sort((a, b) => a - b),
    [PR_FAIL, FAIL_RUN].sort((a, b) => a - b),
  );
  assert.ok(failedRows.every((row) => row.kind === "run"));
  // Placeholders for missed/pending slots are not runs, so a filter hides them.
  assert.ok(overviewRows(status, {}).some((row) => row.kind === "placeholder"));
  assert.ok(!overviewRows(status, { status: "passed" }).some((row) => row.kind === "placeholder"));
  assert.ok(!overviewRows(status, { search: "failed" }).some((row) => row.kind === "placeholder"));
  // Searches match runs only; a missed-slot date alone is not a result.
  assert.deepEqual(overviewRows(status, { search: "12/20" }), []);

  const searched = overviewRows(status, { search: "#2500" });
  assert.equal(searched.length, 1);
  assert.equal(searched[0].run.run_id, FAIL_RUN);
  assert.equal(searched[0].run.date, "2026-12-24");
  assert.equal(searched[0].run.lineId, "npu_nightly");
  assert.equal(searched[0].selected, false);
  // Searches over overview rows see the same Beijing date/workflow metadata
  // the row renders (raw status runs carry neither, so the helper enriches).
  const dateRows = overviewRows(status, { search: "12/24" });
  assert.deepEqual(
    dateRows.map((row) => row.run.run_id).sort((a, b) => a - b),
    [FAIL_RUN, PR_FAIL, PR_PASS].sort((a, b) => a - b),
  );
  const lineRows = overviewRows(status, { search: "nightly-test-npu" });
  assert.deepEqual(
    lineRows.map((row) => row.run.run_id).sort((a, b) => a - b),
    [INVALID_RUN, FAIL_RUN, PASS_RUN].sort((a, b) => a - b),
  );

  // Default selection follows the rendered (filtered) overview order.
  assert.equal(pickDefaultRun(status, "", { status: "failed" }).run_id, FAIL_RUN);
  assert.equal(pickDefaultRun(status, "", { status: "passed" }).run_id, PR_PASS);
  assert.equal(pickDefaultRun(status, "", { status: "cancelled" }).run_id, PR_CANCELLED);
  assert.equal(pickDefaultRun(status, "", { status: "skipped" }).run_id, INVALID_RUN);
  assert.equal(pickDefaultRun(status, "", { search: "51104597003" }).run_id, PR_RUNNING);
  assert.equal(pickDefaultRun(status, "npu_image", { status: "failed" }), null);
  assert.equal(pickDefaultRun(status, "", { search: "no-such-run" }), null);

  const html = renderDailyOverviewRows(status, { status: "failed", selectedRunId: FAIL_RUN });
  assert.match(html, /data-run-id="51104596975"/);
  assert.match(html, /data-run-id="51104597001"/);
  assert.doesNotMatch(html, /data-run-id="51104596976"/);
  assert.doesNotMatch(html, /data-run-id="51104597002"/);
  assert.doesNotMatch(html, /run-row--placeholder/);
  assert.match(html, /rowspan="2"/);
  assert.match(html, /class="run-row selected"/);

  const empty = renderDailyOverviewRows(status, { search: "no-such-run" });
  assert.match(empty, /No runs match the current search \/ status filters\./);
  assert.match(empty, /colspan="9"/);
  assert.doesNotMatch(empty, /data-run-id=/);
  // The query is never echoed into HTML; the empty state is static text.
  const evil = renderDailyOverviewRows(status, { search: "<script>alert(1)</script>" });
  assert.match(evil, /No runs match the current search \/ status filters\./);
  assert.ok(!evil.includes("<script>alert(1)</script>"));
  assert.ok(!evil.includes("<script>alert(1)</script>".replace("<", "&lt;")) || !evil.includes("<script>"));

  // Line + filter empties report the right reason.
  assert.match(
    renderDailyOverviewRows(status, { selectedLine: "npu_image", status: "failed" }),
    /No runs match the current search \/ status filters\./,
  );
  assert.match(
    renderDailyOverviewRows(status, { selectedLine: "line_missing", status: "failed" }),
    /No scheduled runs for the selected line in this window yet\./,
  );
  // An empty window still says there are no runs, not that a filter hid them.
  assert.match(
    renderDailyOverviewRows({ health: { daily: [] } }, { status: "failed" }),
    /No scheduled runs found\./,
  );
});
