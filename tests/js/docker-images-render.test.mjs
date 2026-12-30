import test from "node:test";
import assert from "node:assert/strict";

import {
  CHANNEL_BADGES,
  STATUS_LABELS,
  VERDICT_BADGES,
  dayName,
  daySummaryHtml,
  escapeHtml,
  formatCompactIso,
  formatDateStr,
  gridHeadHtml,
  manifestCellHtml,
  releaseCellHtml,
  releaseCountHtml,
  releaseDetailId,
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
  renderSignals,
  renderWorkflows,
  runIsComplete,
  workflowRunIcon,
} from "../../web/static/js/docker-images-render.js";

const FMT = {
  timestamp: (value) => (value == null || value === "" ? "—" : `T:${value}`),
  shortTime: (value) => (value == null || value === "" ? "" : `S:${value}`),
  isoDate: (value) => (value == null || value === "" ? "—" : String(value).slice(0, 10)),
  date: (value) => (value == null || value === "" ? "—" : String(value).slice(0, 10)),
};

const COLUMNS = [
  { key: "a3-cann9.2.0", label: "A3", device: "a3", cann: "9.2.0", tag: "main-cann9.2.0-a3", platform_tags: { amd64: "main-cann9.2.0-a3-amd64", arm64: "main-cann9.2.0-a3-arm64" } },
  { key: "950-cann9.2.0", label: "950", device: "950", cann: "9.2.0", tag: "main-cann9.2.0-950", platform_tags: { amd64: "main-cann9.2.0-950-amd64", arm64: "main-cann9.2.0-950-arm64" } },
];

function failedDay() {
  return {
    date: "20261229",
    local_date: "2026-12-29",
    status: "failed",
    checked: 2,
    available: 0,
    failed: 2,
    missing: 0,
    pending: 0,
    not_run: 0,
    unknown: 0,
    run: { run_number: 1524, status: "completed", conclusion: "failure", event: "schedule", created_at: "2026-12-29T14:10:24Z", html_url: "https://github.com/sgl-project/sglang/actions/runs/52538155702" },
    runs: [{ run_number: 1524, status: "completed", conclusion: "failure", event: "schedule", created_at: "2026-12-29T14:10:24Z", html_url: "https://github.com/sgl-project/sglang/actions/runs/52538155702" }],
    snapshot_at: "2026-12-30T09:40:00Z",
    merge_jobs: {
      a3: { name: "merge multi-arch manifest", status: "completed", conclusion: "skipped", html_url: "https://github.com/sgl-project/sglang/actions/runs/52538155702/job/1" },
      950: { name: "merge multi-arch manifest", status: "completed", conclusion: "skipped", html_url: "https://github.com/sgl-project/sglang/actions/runs/52538155702/job/2" },
    },
    images: {
      "a3-cann9.2.0": { key: "a3-cann9.2.0", tag: "main-cann9.2.0-a3", status: "failed", provenance: "snapshot", inferred: false, reason: "snapshot captured after the run shows the tag stale; run failed", tag_last_updated: "2026-12-28T14:34:50Z", tag_updated_day: "20261228", job: { name: "merge multi-arch manifest", conclusion: "skipped", html_url: "https://github.com/sgl-project/sglang/actions/runs/52538155702/job/1" }, platform_jobs: {} },
      "950-cann9.2.0": { key: "950-cann9.2.0", tag: "main-cann9.2.0-950", status: "failed", provenance: "snapshot", inferred: false, reason: "snapshot captured after the run shows the tag stale; run failed", tag_last_updated: "2026-12-28T14:34:49Z", tag_updated_day: "20261228", job: null },
    },
    platforms: {
      "a3-amd64": { device: "a3", platform: "amd64", tag: "main-cann9.2.0-a3-amd64", status: "available", provenance: "snapshot", inferred: false, tag_updated_day: "20261229", tag_last_updated: "2026-12-29T14:27:04Z", job: { name: "build amd64-a3", conclusion: "success", html_url: "https://github.com/sgl-project/sglang/actions/runs/52538155702/job/3" } },
      "a3-arm64": { device: "a3", platform: "arm64", tag: "main-cann9.2.0-a3-arm64", status: "failed", provenance: "snapshot+run", inferred: false, tag_updated_day: "20261228", tag_last_updated: "2026-12-28T14:28:24Z", job: { name: "build arm64-a3", conclusion: "failure", html_url: "https://github.com/sgl-project/sglang/actions/runs/52538155702/job/4" } },
      "950-amd64": { device: "950", platform: "amd64", tag: "main-cann9.2.0-950-amd64", status: "failed", provenance: "snapshot+run", inferred: false, tag_updated_day: "20261228", tag_last_updated: "2026-12-28T14:33:58Z", job: { name: "build amd64-950", conclusion: "failure", html_url: "https://github.com/sgl-project/sglang/actions/runs/52538155702/job/5" } },
      "950-arm64": { device: "950", platform: "arm64", tag: "main-cann9.2.0-950-arm64", status: "failed", provenance: "snapshot+run", inferred: false, tag_updated_day: "20261228", tag_last_updated: "2026-12-28T14:25:34Z", job: { name: "build arm64-950", conclusion: "failure", html_url: "https://github.com/sgl-project/sglang/actions/runs/52538155702/job/6" } },
    },
  };
}

function availableDay() {
  return {
    date: "20261228",
    local_date: "2026-12-28",
    status: "all_available",
    checked: 2,
    available: 2,
    failed: 0,
    missing: 0,
    pending: 0,
    not_run: 0,
    unknown: 0,
    run: { run_number: 1518, status: "completed", conclusion: "success", event: "schedule", created_at: "2026-12-28T14:11:48Z", html_url: "https://github.com/sgl-project/sglang/actions/runs/52312351362" },
    runs: [{ run_number: 1518, status: "completed", conclusion: "success", event: "schedule", created_at: "2026-12-28T14:11:48Z", html_url: "https://github.com/sgl-project/sglang/actions/runs/52312351362" }],
    snapshot_at: null,
    merge_jobs: { a3: { name: "merge multi-arch manifest (9.2.0, a3)", conclusion: "success", html_url: "https://github.com/sgl-project/sglang/actions/runs/52312351362/job/7" } },
    images: {
      "a3-cann9.2.0": { key: "a3-cann9.2.0", tag: "main-cann9.2.0-a3", status: "available", provenance: "inferred_run", inferred: true, reason: "build/merge succeeded; the current tag now points to a later update", tag_last_updated: "2026-12-28T14:34:50Z", tag_updated_day: "20261228", job: { conclusion: "success", html_url: "https://github.com/sgl-project/sglang/actions/runs/52312351362/job/7" } },
      "950-cann9.2.0": { key: "950-cann9.2.0", tag: "main-cann9.2.0-950", status: "available", provenance: "tag", inferred: false, reason: "Docker Hub tag last updated 2026-12-28", tag_last_updated: "2026-12-28T14:34:49Z", tag_updated_day: "20261228", job: null },
    },
    platforms: {
      "a3-amd64": { device: "a3", platform: "amd64", tag: "main-cann9.2.0-a3-amd64", status: "available", provenance: "inferred_run", inferred: true, tag_updated_day: "20261229", job: { name: "build amd64-a3", conclusion: "success", html_url: "https://github.com/sgl-project/sglang/actions/runs/52312351362/job/8" } },
    },
  };
}

function notRunDay() {
  return {
    date: "20261230",
    local_date: "2026-12-30",
    status: "not_run",
    checked: 2,
    available: 0,
    failed: 0,
    missing: 0,
    pending: 0,
    not_run: 2,
    unknown: 0,
    run: null,
    runs: [],
    snapshot_at: null,
    merge_jobs: {},
    images: {
      "a3-cann9.2.0": { key: "a3-cann9.2.0", tag: "main-cann9.2.0-a3", status: "not_run", provenance: "none", inferred: false, reason: "workflow did not run for this day", tag_last_updated: "2026-12-28T14:34:50Z", job: null },
      "950-cann9.2.0": { key: "950-cann9.2.0", tag: "main-cann9.2.0-950", status: "not_run", provenance: "none", inferred: false, reason: "workflow did not run for this day", job: null },
    },
    platforms: {},
  };
}

const STATUS = {
  columns: COLUMNS,
  days: [notRunDay(), failedDay(), availableDay()],
  events: [
    { date: "20261229", local_date: "2026-12-29", type: "build_failed", severity: "error", message: "Nightly run #1524 failed: build arm64-a3 failed; merge skipped.", url: "https://github.com/sgl-project/sglang/actions/runs/52538155702" },
    { date: "20261229", local_date: "2026-12-29", type: "stale_tag", severity: "warning", message: "a3-cann9.2.0 manifest is stale", url: "https://github.com/sgl-project/sglang/actions/runs/52538155702" },
  ],
  recent_runs: {
    nightly: [
      { run_number: 1524, conclusion: "failure", event: "schedule", created_at: "2026-12-29T14:10:24Z", html_url: "https://github.com/sgl-project/sglang/actions/runs/52538155702" },
      { run_number: 1518, conclusion: "success", event: "workflow_dispatch", created_at: "2026-12-28T14:11:48Z", html_url: "https://github.com/sgl-project/sglang/actions/runs/52312351362" },
    ],
    release: [{ run_number: 949, conclusion: "success", event: "push", created_at: "2026-12-19T00:27:03Z", head_branch: "v1.0.1", html_url: "https://github.com/sgl-project/sglang/actions/runs/50418105604" }],
  },
};

const RELEASES = {
  columns: [
    { key: "a3", label: "A3", device: "a3" },
    { key: "950", label: "950", device: "950" },
  ],
  releases: [
    {
      tag: "v1.0.1",
      released_at: "2026-12-22T05:08:06Z",
      release_url: "https://github.com/sgl-project/sglang/releases/tag/v1.0.1",
      prerelease: false,
      status: "available",
      comparable: true,
      expected: 2,
      published: 2,
      missing: 0,
      pending: 0,
      unknown: 0,
      not_run: 0,
      expected_cann: "9.2.0",
      expected_tags: { a3: "v1.0.1-cann9.2.0-a3", "950": "v1.0.1-cann9.2.0-950" },
      workflow: { ref: "v1.0.1", image_repo: "lmsysorg/sglang-npu", cann_version: "9.2.0", devices: ["a3", "950"], source: "actual_tags" },
      notes: ["Expected tags were read from the manifest tags present for this release; this is a technical expectation, not a business-required rule."],
      runs: [{ run_number: 949, conclusion: "success", event: "push", html_url: "https://github.com/sgl-project/sglang/actions/runs/50418105604" }],
      images: {
        a3: { device: "a3", status: "available", tag: "v1.0.1-cann9.2.0-a3", expected_tag: "v1.0.1-cann9.2.0-a3", tag_last_updated: "2026-12-19T00:50:40Z", reason: "Docker Hub tag present", platforms: { amd64: { tag: "v1.0.1-cann9.2.0-a3-amd64", status: "available", reason: "Docker Hub tag present" }, arm64: { tag: "v1.0.1-cann9.2.0-a3-arm64", status: "available", reason: "Docker Hub tag present" } } },
        "950": { device: "950", status: "available", tag: "v1.0.1-cann9.2.0-950", expected_tag: "v1.0.1-cann9.2.0-950", reason: "Docker Hub tag present", platforms: { amd64: { tag: "v1.0.1-cann9.2.0-950-amd64", status: "available", reason: "ok" }, arm64: { tag: "v1.0.1-cann9.2.0-950-arm64", status: "available", reason: "ok" } } },
      },
    },
    {
      tag: "v1.0.0",
      released_at: "2026-12-04T22:25:32Z",
      release_url: "https://github.com/sgl-project/sglang/releases/tag/v1.0.0",
      prerelease: false,
      status: "unknown",
      comparable: false,
      expected: null,
      published: null,
      missing: null,
      pending: null,
      unknown: null,
      not_run: null,
      expected_cann: "9.1.0",
      expected_tags: { a3: "v1.0.0-cann9.1.0-a3", "950": "v1.0.0-cann9.1.0-950" },
      workflow: { ref: "v1.0.0", image_repo: "lmsysorg/sglang", cann_version: "9.1.0", devices: ["a3", "950"], source: "github" },
      notes: ["Not compared with lmsysorg/sglang-npu: the workflow at v1.0.0 built to lmsysorg/sglang."],
      runs: [{ run_number: 948, conclusion: "success", event: "push", html_url: "https://github.com/sgl-project/sglang/actions/runs/46547654371" }],
      images: {
        a3: { device: "a3", status: "unknown", tag: null, expected_tag: "v1.0.0-cann9.1.0-a3", reason: "not compared with lmsysorg/sglang-npu: the workflow at v1.0.0 built to lmsysorg/sglang", platforms: {} },
        "950": { device: "950", status: "unknown", tag: null, expected_tag: "v1.0.0-cann9.1.0-950", reason: "not compared with lmsysorg/sglang-npu", platforms: {} },
      },
    },
    {
      tag: "v0.5.21",
      released_at: "2026-10-02T01:09:04Z",
      release_url: "https://github.com/sgl-project/sglang/releases/tag/v0.5.21",
      prerelease: false,
      status: "unknown",
      comparable: false,
      expected: null,
      published: null,
      missing: null,
      pending: null,
      unknown: null,
      not_run: null,
      expected_cann: "9.1.0",
      expected_tags: {},
      workflow: { ref: "v0.5.21", image_repo: "lmsysorg/sglang", source: "github" },
      notes: [],
      runs: [{ run_number: 945, conclusion: "failure", event: "push", html_url: "https://github.com/sgl-project/sglang/actions/runs/36824466530" }],
      images: {
        a3: { device: "a3", status: "unknown", tag: null, expected_tag: "v0.5.21-cann9.1.0-a3", reason: "not compared", platforms: {} },
        "950": { device: "950", status: "unknown", tag: null, expected_tag: "v0.5.21-cann9.1.0-950", reason: "not compared", platforms: {} },
      },
    },
  ],
  events: [
    { date: "20261001", local_date: "2026-10-01", type: "release_failed", severity: "error", message: "v0.5.21: release-docker-npu.yml run #945 failed. (Built to lmsysorg/sglang, not lmsysorg/sglang-npu; not compared.)", url: "https://github.com/sgl-project/sglang/actions/runs/36824466530" },
  ],
};

function stableRow(version, releasedAt, days, verdict, extra = {}) {
  return {
    version,
    channel: "stable",
    prerelease: false,
    released_at: releasedAt,
    days_since_release: days,
    release_url: `https://www.hiascend.com/productbulletins/detail/${version.replace(/\./g, "")}`,
    verdict,
    verdict_label: verdict.replace("_", " "),
    ci_tracks: verdict === "in_ci" ? ["nightly", "release"] : [],
    nightly_image: verdict === "in_ci",
    release_images: [],
    next_step: verdict === "not_in_ci" ? `Add CANN ${version} to the workflow matrix; CI currently tests CANN 9.2.0.` : verdict === "in_ci" ? "CI tests this version in: nightly, release." : `CI tests the newer CANN 9.2.0.`,
    ...extra,
  };
}

const CANN = {
  generated_at: "2026-12-30T09:40:00Z",
  available: true,
  release_list: { available: true, reason: null },
  cache: { mode: "live", captured_at: "2026-12-30T09:40:00Z", ttl_hours: 6, age_hours: 0 },
  ci: {
    cann_version: "9.2.0",
    kernel_tag: "2026.12.0.post11",
    kernel_tag_source: "workflow_snapshot",
    source: "workflow_snapshot",
    tracks: [
      { track: "nightly", cann_version: "9.2.0", kernel_tag: "2026.12.0.post11", image_repo: "lmsysorg/sglang-npu-nightly", manifest_tags: ["main-cann9.2.0-a3", "main-cann9.2.0-950"] },
      { track: "release", cann_version: "9.2.0", kernel_tag: "2026.12.0.post11", image_repo: "lmsysorg/sglang-npu", manifest_tags: [] },
    ],
  },
  links: {
    bulletins: "https://www.hiascend.com/productbulletins",
    download: "https://www.hiascend.com/developer/download/community/result?module=cann",
    release_notes: "https://www.hiascend.com/document/detail/zh/CANNCommunityEdition/920/softwareinst/releasenote/9.2.0/release-notes.md",
    compatibility: "https://www.hiascend.com/developer/download/compatibility",
  },
  latest_stable: "9.2.5",
  latest_stable_released_at: "2026-12-15",
  stable: [
    stableRow("9.2.5", "2026-12-15", 15, "not_in_ci"),
    stableRow("9.2.2", "2026-11-20", 40, "not_in_ci"),
    stableRow("9.2.1", "2026-10-28", 63, "not_in_ci"),
    stableRow("9.2.0", "2026-10-17", 74, "in_ci", {
      release_images: [
        { tag: "v1.0.1-cann9.2.0-a3", release: "v1.0.1", device: "a3" },
        { tag: "v1.0.1-cann9.2.0-950", release: "v1.0.1", device: "950" },
      ],
    }),
    stableRow("9.1.1", "2026-09-01", 120, "superseded"),
  ],
  prereleases: [
    { version: "9.3.0-beta.2", channel: "beta", prerelease: true, released_at: "2026-12-07", days_since_release: 23, release_url: "https://www.hiascend.com/productbulletins/detail/837", verdict: "preview", verdict_label: "pre-release", ci_tracks: [], nightly_image: false, release_images: [], next_step: "Pre-release; excluded from newest / CI lag / not-in-CI conclusions." },
    { version: "9.3.0-beta.1", channel: "beta", prerelease: true, released_at: "2026-11-13", days_since_release: 47, release_url: "https://www.hiascend.com/productbulletins/detail/835", verdict: "preview", verdict_label: "pre-release", ci_tracks: [], nightly_image: false, release_images: [], next_step: "Pre-release; excluded." },
    { version: "9.2.0-beta.2", channel: "beta", prerelease: true, released_at: "2026-09-01", days_since_release: 120, release_url: "https://www.hiascend.com/productbulletins/detail/823", verdict: "preview", verdict_label: "pre-release", ci_tracks: [], nightly_image: false, release_images: [], next_step: "Pre-release; excluded." },
  ],
  summary: {
    newest: "9.2.5",
    newest_stable: "9.2.5",
    newest_tested: "9.2.0",
    ci_version: "9.2.0",
    ci_lag_versions: ["9.2.5", "9.2.2", "9.2.1"],
    ci_lag_days: 59,
    days_since_latest_stable: 15,
    ci_version_age_days: 74,
    latest_stable_not_in_ci: true,
    not_in_ci: ["9.2.5", "9.2.2", "9.2.1"],
    superseded: ["9.1.1"],
    preview: ["9.3.0-beta.2", "9.3.0-beta.1", "9.2.0-beta.2"],
  },
  sources: [
    { name: "bulletins_md", status: "ok", note: null },
    { name: "download_md", status: "ok", note: null },
    { name: "release_notes", status: "blocked", note: "anti-bot challenge page (JS/cookie required)" },
    { name: "compatibility", status: "ok", note: null },
  ],
  signals: [
    { severity: "warning", type: "ci_lag", message: "CI tests CANN 9.2.0; the newest stable release is CANN 9.2.5 (released 15 days ago). 3 stable release(s) are newer than CI: 9.2.5, 9.2.2, 9.2.1.", url: "https://www.hiascend.com/productbulletins/detail/838" },
    { severity: "info", type: "preview", message: "Pre-releases excluded from newest / CI lag / not-in-CI: 9.3.0-beta.2, 9.3.0-beta.1, 9.2.0-beta.2" },
  ],
  pending: [],
};

const NO_NVIDIA = /nvidia|rocm|cuda/i;

test("escapeHtml and date helpers", () => {
  assert.equal(escapeHtml('<b>"x" & \'y\'</b>'), "&lt;b&gt;&quot;x&quot; &amp; &#39;y&#39;&lt;/b&gt;");
  assert.equal(escapeHtml(null), "");
  assert.equal(formatDateStr("20261229"), "12/29");
  assert.equal(dayName("20261229"), "Tue");
  assert.equal(formatCompactIso("20261229"), "2026-12-29");
});

test("run helpers", () => {
  assert.equal(runIsComplete({ status: "completed", conclusion: "failure" }), true);
  assert.equal(runIsComplete({ status: "in_progress" }), false);
  assert.equal(runIsComplete({ conclusion: "success" }), true);
  assert.match(workflowRunIcon({ status: "completed", conclusion: "success" }), /check-circle-fill/);
  assert.match(workflowRunIcon({ status: "completed", conclusion: "failure" }), /x-circle-fill/);
  assert.match(workflowRunIcon({ status: "in_progress" }), /hourglass-split/);
  assert.match(workflowRunIcon({ status: "completed", conclusion: "cancelled" }), /slash-circle/);
});

test("grid head keeps exactly the two manifest columns plus Date/Status/Run/Details", () => {
  const head = gridHeadHtml(COLUMNS);
  assert.match(head, /Date/);
  assert.match(head, /A3 <br>/);
  assert.match(head, /950 <br>/);
  assert.match(head, /cann9\.2\.0/);
  assert.match(head, /Status/);
  assert.match(head, /Run/);
  assert.match(head, /Details/);
  assert.equal((head.match(/<th/g) || []).length, 6);
  assert.doesNotMatch(head, /amd64|arm64/);
});

test("manifest cells cover every technical status and mark inferred checks", () => {
  const day = failedDay();
  const available = manifestCellHtml(day.images["a3-cann9.2.0"], COLUMNS[0], day, FMT);
  assert.match(available, /&#10007;/);
  assert.match(available, /Failed/);
  assert.match(available, /snapshot captured after the run shows the tag stale/);

  const inferred = manifestCellHtml(
    { status: "available", inferred: true, tag: "main-cann9.2.0-a3", provenance: "inferred_run", reason: "build/merge succeeded" },
    COLUMNS[0],
    availableDay(),
    FMT
  );
  assert.match(inferred, /cell-inferred/);
  assert.match(inferred, /inferred from workflow jobs/);

  const missing = manifestCellHtml({ status: "missing", tag: "x", reason: "tag not updated" }, COLUMNS[0], availableDay(), FMT);
  assert.match(missing, /text-danger fw-semibold/);
  assert.match(missing, />\?<\/span>/);
  const pending = manifestCellHtml({ status: "pending", reason: "running" }, COLUMNS[0], availableDay(), FMT);
  assert.match(pending, /hourglass-split/);
  const notRun = manifestCellHtml({ status: "not_run", reason: "workflow did not run" }, COLUMNS[0], availableDay(), FMT);
  assert.match(notRun, /calendar-event/);
  const unknown = manifestCellHtml({ status: "unknown", reason: "no hint" }, COLUMNS[0], availableDay(), FMT);
  assert.match(unknown, /&#8212;/);
  assert.match(manifestCellHtml(undefined, COLUMNS[0], availableDay(), FMT), /&#8212;/);
  for (const status of Object.keys(STATUS_LABELS)) {
    assert.ok(STATUS_LABELS[status]);
  }
});

test("day summary reflects the day status", () => {
  assert.match(daySummaryHtml(availableDay()), /text-success fw-bold[^>]*>2\/2</);
  assert.match(daySummaryHtml(failedDay()), /text-danger fw-bold[^>]*>0\/2</);
  assert.match(daySummaryHtml(notRunDay()), /&#8212;/);
  assert.match(daySummaryHtml({ status: "pending", checked: 2, available: 1, pending: 1 }), /hourglass-split/);
  assert.match(daySummaryHtml({ status: "missing", checked: 2, available: 1, missing: 1 }), /text-danger fw-bold/);
  assert.match(daySummaryHtml({ status: "unknown", checked: 2, available: 0, unknown: 2 }), /&#8212;/);
  // not_run summary is not a fake 0/2.
  assert.doesNotMatch(daySummaryHtml(notRunDay()), /0\/2/);
});

test("grid rows include details, run links and expandable platform builds", () => {
  const html = renderGridRows(STATUS, FMT);
  assert.match(html, /data-date="20261230"/);
  assert.match(html, /data-date="20261229"/);
  assert.match(html, /data-date="20261228"/);
  assert.match(html, /id="detail-20261229"/);
  assert.match(html, /data-detail-for="20261229" hidden/);
  assert.match(html, /build amd64-a3/);
  assert.match(html, /build arm64-a3/);
  assert.match(html, /merge multi-arch manifest/);
  assert.match(html, /\(skipped\)/);
  assert.match(html, /a3-amd64/);
  assert.match(html, /a3-arm64/);
  assert.match(html, /950-amd64/);
  assert.match(html, /950-arm64/);
  assert.match(html, /#1524/);
  assert.match(html, /#1518/);
  assert.match(html, /detail-toggle/);
  assert.match(html, /aria-controls="detail-20261229"/);
  // The a3-amd64 failure on 12/28 is marked inferred.
  assert.match(html, /cell-inferred/);
  assert.doesNotMatch(html, NO_NVIDIA);
  assert.doesNotMatch(html, /missing_required/);
});

test("signals and workflows render with manual badges and safe links", () => {
  const signals = renderSignals(STATUS.events, FMT);
  assert.match(signals, /border-danger/);
  assert.match(signals, /border-warning/);
  assert.match(signals, /Nightly run #1524 failed/);
  assert.match(signals, /bi-box-arrow-up-right/);
  assert.equal(renderSignals([], FMT), "");

  const workflows = renderWorkflows(STATUS.recent_runs, FMT);
  assert.match(workflows, /Nightly builds \(schedule \/ manual\)/);
  assert.match(workflows, /Release builds \(tag push \/ manual\)/);
  assert.match(workflows, /#1524/);
  assert.match(workflows, /#949/);
  assert.match(workflows, /manual/);
  assert.match(workflows, /v1\.0\.1/);
  assert.match(workflows, /PR validation runs are excluded/);
  assert.doesNotMatch(workflows, NO_NVIDIA);
});

test("release table renders availability, unknown old releases and counts", () => {
  const head = releaseHeadHtml(RELEASES.columns);
  assert.equal((head.match(/<th/g) || []).length, 6);
  assert.match(head, /A3 <br>/);
  assert.match(head, /950 <br>/);

  assert.match(releaseCellHtml(RELEASES.releases[0].images.a3, RELEASES.releases[0], FMT), /&#10003;/);
  const unknown = releaseCellHtml(RELEASES.releases[1].images.a3, RELEASES.releases[1], FMT);
  assert.match(unknown, /&#8212;/);
  assert.match(unknown, /lmsysorg\/sglang/);
  assert.match(releaseCellHtml({ status: "missing", expected_tag: "v1.2.3-cann9.2.0-a3", reason: "not found" }, RELEASES.releases[0], FMT), /\?/);
  assert.match(releaseCellHtml({ status: "failed", reason: "run failed" }, RELEASES.releases[0], FMT), /&#10007;/);
  assert.match(releaseCellHtml({ status: "not_built", reason: "not built" }, RELEASES.releases[0], FMT), /&#8212;/);

  assert.match(releaseCountHtml(RELEASES.releases[0]), /2\/2/);
  assert.match(releaseCountHtml(RELEASES.releases[0]), /text-success/);
  assert.match(releaseCountHtml(RELEASES.releases[1]), /&#8212;/);
  assert.match(releaseCountHtml({ expected: 2, published: 1, missing: 1, status: "missing" }), /1\/2/);
  assert.match(releaseCountHtml({ expected: 2, published: 0, missing: 2, status: "failed" }), /text-danger/);

  const html = renderReleaseRows(RELEASES, FMT);
  assert.match(html, /id="release-detail-v1-0-1"/);
  assert.match(html, /v1\.0\.1-cann9\.2\.0-a3-amd64/);
  assert.match(html, /v1\.0\.1-cann9\.2\.0-950-arm64/);
  assert.match(html, /expected <code>v1\.0\.1-cann9\.2\.0-a3<\/code>/);
  assert.match(html, /workflow at v1\.0\.0: lmsysorg\/sglang/);
  assert.match(html, /Not compared with lmsysorg\/sglang-npu/);
  assert.match(html, /#945/);
  assert.match(html, /data-release="v1\.0\.1"/);
  assert.match(html, /Show/); // no superseded toggle here; just ensure rendering did not throw
  assert.doesNotMatch(html, /status-complete|status-incomplete/);
  assert.doesNotMatch(html, NO_NVIDIA);

  assert.match(renderReleaseSignals(RELEASES.events, FMT), /v0\.5\.21: release-docker-npu\.yml run #945 failed/);
  assert.equal(renderReleaseSignals([], FMT), "");
  assert.equal(releaseDetailId("v1.0.1"), "release-detail-v1-0-1");
});

test("CANN newest/gaps use stable releases only and exclude pre-releases", () => {
  const newest = renderCannNewest(CANN, FMT);
  assert.match(newest, /CANN 9\.2\.5/);
  assert.match(newest, /not in CI/);
  assert.match(newest, /Released 2026-12-15, 15 days ago/);
  assert.match(newest, /product announcement/);
  assert.match(newest, /Pre-releases listed separately and excluded/);
  assert.match(newest, /9\.3\.0-beta\.2/);

  const gaps = renderCannGaps(CANN);
  assert.match(gaps, /CANN 9\.2\.5/);
  assert.match(gaps, /CANN 9\.2\.2/);
  assert.match(gaps, /CANN 9\.2\.1/);
  assert.match(gaps, /Stable releases only; beta\/alpha\/RC are excluded/);
  assert.doesNotMatch(gaps, /9\.3\.0-beta/);
  assert.doesNotMatch(gaps, /9\.2\.0-beta/);

  const current = renderCannGaps({ stable: [], summary: { ci_version: "9.2.5" } });
  assert.match(current, /Every stable CANN release newer than CI is in CI/);
  assert.match(current, /9\.2\.5/);

  const unavailable = renderCannGaps({ stable: [], summary: {} });
  assert.match(unavailable, /Every stable CANN release newer than CI/);
});

test("CANN tracks show both workflows, CANN 9.2.0 and the kernel tag", () => {
  const tracks = renderCannTracks(CANN);
  assert.match(tracks, /nightly/);
  assert.match(tracks, /release/);
  assert.match(tracks, /9\.2\.0/);
  assert.match(tracks, /2026\.12\.0\.post11/);
  assert.match(tracks, /lmsysorg\/sglang-npu-nightly/);
  assert.match(tracks, /main-cann9\.2\.0-a3/);
  assert.match(tracks, /main-cann9\.2\.0-950/);
  assert.match(tracks, /v1\.0\.1-cann9\.2\.0-a3/);
  assert.match(tracks, /workflow snapshot/);
  assert.match(renderCannTracks({ ci: { tracks: [] } }), /No CI CANN track found/);
});

test("CANN stable rows hide/show superseded and attach release images only to 9.2.0", () => {
  const shown = renderCannRows(CANN, false, FMT);
  assert.equal((shown.match(/<tr/g) || []).length, 4);
  assert.match(shown, /CANN|9\.2\.5/);
  assert.match(shown, /9\.2\.0/);
  assert.doesNotMatch(shown, /9\.1\.1/);
  assert.match(shown, /main-cann9\.2\.0-a3 \/ -950/);
  assert.match(shown, /v1\.0\.1-cann9\.2\.0-a3 \/ v1\.0\.1-cann9\.2\.0-950/);
  assert.match(shown, /in CI/);
  assert.match(shown, /not in CI/);
  assert.match(shown, /stable/);

  const all = renderCannRows(CANN, true, FMT);
  assert.equal((all.match(/<tr/g) || []).length, 5);
  assert.match(all, /9\.1\.1/);
  assert.match(all, /superseded/);
  assert.match(all, /text-muted/);
  assert.doesNotMatch(all, NO_NVIDIA);

  const empty = renderCannRows({ stable: [] }, false, FMT);
  assert.match(empty, /No stable CANN releases/);
});

test("CANN pre-releases render separately with channel badges and no CI-lag counts", () => {
  const html = renderCannPrereleases(CANN);
  assert.equal((html.match(/<tr/g) || []).length, 3);
  assert.match(html, /9\.3\.0-beta\.2/);
  assert.match(html, /9\.3\.0-beta\.1/);
  assert.match(html, /9\.2\.0-beta\.2/);
  assert.match(html, /beta/);
  assert.match(html, /excluded from newest \/ CI lag \/ not-in-CI/);
  assert.match(html, /2026-12-07/);
  assert.doesNotMatch(html, /not in CI/);
  assert.match(renderCannPrereleases({ prereleases: [] }), /No pre-release CANN versions/);
});

test("CANN signals, sources, pending and CI provenance are honest", () => {
  const signals = renderCannSignals(CANN);
  assert.match(signals.summary, /2 to check/);
  assert.match(signals.html, /CI tests CANN 9\.2\.0; the newest stable release is CANN 9\.2\.5/);
  assert.match(signals.html, /Pre-releases excluded/);
  assert.equal(renderCannSignals({ signals: [] }).html, "");

  const sources = renderCannSourcesNote(CANN, FMT);
  assert.match(sources, /live fetch/);
  assert.match(sources, /bulletins_md ok/);
  assert.match(sources, /release_notes blocked/);
  assert.match(sources, /anti-bot/);
  assert.match(sources, /current workflow snapshot/);
  assert.match(sources, /kernel tag source: workflow_snapshot/);

  const cached = renderCannSourcesNote({ ...CANN, cache: { mode: "cache", captured_at: "2026-12-30T03:00:00Z", age_hours: 6.5 }, release_list: { available: false, reason: "no cache" } }, FMT);
  assert.match(cached, /stale local cache/);
  assert.match(cached, /Release list unavailable: no cache/);

  assert.match(renderCannPending({ pending: [{ id: "cann_releases", note: "official pages unavailable" }] }), /official pages unavailable/);
  assert.equal(renderCannPending({ pending: [] }), "");
  assert.match(renderCannCiProvenance(CANN), /current workflow snapshot/);
  assert.match(renderCannCiProvenance(CANN), /2026\.12\.0\.post11/);
  assert.equal(renderCannCiProvenance({}), "");
});

test("badges cover the contract enums", () => {
  for (const verdict of Object.keys(VERDICT_BADGES)) {
    assert.ok(VERDICT_BADGES[verdict][1]);
    assert.match(renderCannRows({ stable: [stableRow("9.2.5", "2026-12-15", 15, verdict)] }, true, FMT), new RegExp(VERDICT_BADGES[verdict][1].replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
  }
  for (const channel of Object.keys(CHANNEL_BADGES)) {
    assert.ok(CHANNEL_BADGES[channel][1]);
  }
  assert.equal(VERDICT_BADGES.in_ci[1], "in CI");
  assert.equal(VERDICT_BADGES.not_in_ci[1], "not in CI");
  assert.equal(CHANNEL_BADGES.beta[1], "beta");
});
