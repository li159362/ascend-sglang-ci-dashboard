/* Unit tests for the pure AI-report render module.
 *
 * Run with: node --test tests/js/nightly-ai-report.test.mjs
 *
 * The sample fixture (tests/fixtures/ai-report/2026-12-27.json) mirrors the
 * bot dry-run data (4 problems, no cause/fix PRs, no board authors); the rich
 * fixture exercises PRs, filters, board authors, comments and job mapping.
 */

import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import {
  aiReportFileNames,
  followedReportForRun,
  jobCauseFixCells,
  normalizeReport,
  normalizeReportIndex,
  PR_WORKFLOW_FILTERS,
  prFilterLabel,
  renderBoard,
  renderMarkdown,
  renderMarkdownBlock,
  renderPrCardBody,
  renderReportBody,
  renderReportEmpty,
  renderReportStatus,
  reportDateOptions,
  reportDatesFromIndex,
  runReportTarget,
  runLocalDate,
  selectReportDate,
} from "../../web/static/js/nightly-ai-report.js";
import {
  renderDailyOverviewRows,
  renderJobRows,
  shanghaiDateOf,
  utcDateOf,
} from "../../web/static/js/nightly-render.js";

const SAMPLE_RAW = JSON.parse(
  readFileSync(new URL("../fixtures/ai-report/2026-12-27.json", import.meta.url), "utf8"),
);
const INDEX_RAW = JSON.parse(
  readFileSync(new URL("../fixtures/ai-report/index.json", import.meta.url), "utf8"),
);
const SAMPLE = normalizeReport(SAMPLE_RAW, "2026-12-27");
const INDEX = normalizeReportIndex(INDEX_RAW);

function richRaw() {
  return {
    schema_version: "ai-report-v1",
    date: "2026-12-28",
    generated_at: "2026-12-29T00:00:00Z",
    issue: {
      number: 2,
      url: "https://github.com/li159362/ascend-sglang-ci-bot/issues/2",
      state: "open",
      updated_at: "2026-12-29T00:10:00Z",
    },
    status: "AMBER",
    tldr: ["Two problems; one has a cause PR and a fix candidate."],
    ask: ["Check the EPLB threshold.", "Confirm the decode prefix latency."],
    summary: { problems: 2, covered: 2, test_problems: 2, failed_jobs: 2 },
    problems: [
      {
        id: "R11111111",
        title: "eplb <b>accuracy</b> drop",
        kind: "test",
        status: "new",
        confidence: "MEDIUM",
        hypothesis:
          "Likely **EPLB** change; see [PR](https://github.com/sgl-project/sglang/pull/123).",
        disconfirming: "No EPLB commit found.",
        triage: "Bisect the range.",
        fix_note: "Fix #130 is a candidate.",
        tests: [
          {
            file: "test/a.py",
            function: "test_a",
            error: "AssertionError: 0.82 < 0.86",
          },
        ],
        jobs: [
          {
            id: 9001,
            name: "job-a",
            url: "https://github.com/sgl-project/sglang/actions/runs/1/job/9001",
            hardware: "a3",
          },
        ],
        evidence: [
          "https://github.com/sgl-project/sglang/actions/runs/1/job/9001",
        ],
      },
      {
        id: "R22222222",
        title: "kimi_k3 latency",
        kind: "test",
        status: "carry-over",
        confidence: "LOW",
        hypothesis: "Slow decode.",
        disconfirming: "",
        triage: "Check the log.",
        fix_note: "",
        tests: [
          {
            file: "test/b.py",
            function: "",
            error: "AssertionError: 74.2 <= 31.0",
          },
        ],
        jobs: [
          {
            id: 9002,
            name: "job-b",
            url: "https://github.com/sgl-project/sglang/actions/runs/1/job/9002",
            hardware: "a5",
          },
        ],
        evidence: [],
      },
    ],
    prs: [
      {
        problem_id: "R11111111",
        kind: "cause",
        repo: "sgl-project/sglang",
        number: 123,
        url: "https://github.com/sgl-project/sglang/pull/123",
        title: "Change EPLB rebalancing",
        author: "alice",
        state: "merged",
      },
      {
        problem_id: "R11111111",
        kind: "fix_candidate",
        repo: "sgl-project/sglang",
        number: 130,
        url: "https://github.com/sgl-project/sglang/pull/130",
        title: "Fix EPLB threshold",
        author: "bob",
        state: "open",
      },
      {
        problem_id: "R22222222",
        kind: "exposed",
        repo: "other/repo",
        number: 7,
        url: "https://github.com/other/repo/pull/7",
        title: "New perf test",
        author: "carol",
        state: "draft",
      },
      {
        problem_id: "R22222222",
        kind: "fix",
        repo: "sgl-project/sglang",
        number: 131,
        url: "https://github.com/sgl-project/sglang/pull/131",
        title: "Fix decode prefix",
        author: "dave",
        state: "merged",
      },
      {
        problem_id: "R22222222",
        kind: "fix_candidate",
        repo: "sgl-project/sglang",
        number: 132,
        url: "https://github.com/sgl-project/sglang/pull/132",
        title: "Closed attempt",
        author: "erin",
        state: "closed",
      },
      {
        problem_id: "R99999999",
        kind: "cause",
        repo: "sgl-project/sglang",
        number: 140,
        url: "https://github.com/sgl-project/sglang/pull/140",
        title: "Orphan cause",
        author: "frank",
        state: "open",
      },
    ],
    board: {
      window: "latest report",
      authors: [
        {
          author: "alice",
          causes: [
            {
              number: 123,
              title: "Change EPLB rebalancing",
              url: "https://github.com/sgl-project/sglang/pull/123",
            },
          ],
          fixes: [],
        },
        {
          author: "bob",
          causes: [],
          fixes: [
            {
              number: 130,
              title: "Fix EPLB threshold",
              url: "https://github.com/sgl-project/sglang/pull/130",
            },
          ],
        },
      ],
    },
    issue_comments: [
      {
        author: "maintainer",
        url: "https://github.com/li159362/ascend-sglang-ci-bot/issues/2#issuecomment-1",
        body: "Thanks — see **R11111111**.\n\nSecond paragraph with [link](https://example.test/x).",
      },
    ],
  };
}

function richReport() {
  return normalizeReport(richRaw(), "2026-12-28");
}

function emptyReport(extra = {}) {
  return normalizeReport(
    {
      schema_version: "ai-report-v1",
      date: "2026-12-29",
      generated_at: "2026-12-30T00:00:00Z",
      issue: {
        number: 3,
        url: "https://github.com/li159362/ascend-sglang-ci-bot/issues/3",
        state: "open",
        updated_at: "2026-12-30T00:01:00Z",
      },
      status: "GREEN",
      tldr: [],
      summary: { problems: 0, covered: 0, test_problems: 0, failing: 0 },
      problems: [],
      prs: [],
      board: { window: "latest report", authors: [] },
      issue_comments: [],
      ...extra,
    },
    "2026-12-29",
  );
}

/* --- sample dry-run report --------------------------------------------------- */

test("sample report renders status, TL;DR, four problems, tests, jobs and evidence", () => {
  assert.equal(INDEX.dates.length, 1);
  assert.equal(INDEX.latest, "2026-12-27");
  assert.equal(INDEX.issues[0].number, 1);
  assert.equal(INDEX.issues[0].url, "https://github.com/li159362/ascend-sglang-ci-bot/issues/1");
  assert.equal(SAMPLE.status, "RED");
  assert.equal(SAMPLE.problems.length, 4);
  assert.deepEqual(SAMPLE.prs, []);
  assert.deepEqual(SAMPLE.board.authors, []);
  assert.deepEqual(SAMPLE.issue_comments, []);

  const status = renderReportStatus(SAMPLE);
  assert.match(status, /badge bg-danger">RED</);
  assert.match(status, /4 problems · 4 failing/);

  const html = renderReportBody(SAMPLE);
  assert.match(html, /data-report-summary/);
  assert.match(html, /Problems <strong>4<\/strong>/);
  assert.match(html, /Covered <strong>4<\/strong>/);
  assert.match(html, /Test problems <strong>4<\/strong>/);
  assert.match(html, /Failing <strong>4<\/strong>/);
  assert.match(html, /First dry-run: 4 NPU failures in run 52134850847/);
  for (const id of ["R26166e8d", "R6b87cc72", "R9bfccee5", "Rcd40d610"]) {
    assert.ok(html.includes(id), `missing problem ${id}`);
  }
  assert.equal((html.match(/<details class="report-cluster fix-none" open>/g) || []).length, 4);
  assert.match(html, /kimi_k3 w4a8 decode prefix latency regressed to 74\.2 vs 31\.0 threshold/);
  assert.match(html, /AssertionError: 74\.2 not less than or equal to 31\.0/);
  assert.match(html, /test\/registered\/npu\/performance\/kimi_k3\/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix\.py/);
  assert.match(html, /test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix/);
  assert.match(html, /Failed jobs:/);
  assert.match(html, /actions\/runs\/52134850847\/job\/161365501311/);
  assert.match(html, /AI evidence:/);
  assert.match(html, /github\.com\/sgl-project\/sglang\/compare\/5e7e60ed1a/);
  assert.match(html, /Hypothesis \(LOW\):/);
  assert.match(html, /Disconfirming:/);
  assert.match(html, /Suggested triage:/);
  assert.match(html, /LOW confidence/);
  assert.match(html, /MEDIUM confidence/);
  assert.match(html, /Report generated 2026\/12\/28 GMT\+8 19:24:47\./);
  assert.match(html, /Issue last edited 2026\/12\/28 GMT\+8 19:30:00\./);
  assert.ok(!html.includes("<script"));
  assert.ok(!html.includes("<img"));
});

test("sample with no cause/fix PRs shows the explicit empty state in both cards", () => {
  const pr = renderPrCardBody(SAMPLE, {
    date: "2026-12-27",
    group: "all",
    hardware: "all",
  });
  assert.equal(pr.count, 0);
  assert.equal(pr.visibleRows, 0);
  assert.equal(pr.hasPrs, false);
  assert.match(pr.html, /No cause\/fix PRs identified in this report\./);
  assert.doesNotMatch(pr.html, /pr-badge/);
  assert.doesNotMatch(pr.html, /#\d+/);
  assert.equal(pr.filterLabel, "2026-12-27 · Asia/Shanghai (UTC+8) · all PRs · all hardware");

  const board = renderBoard(SAMPLE.board, { date: "2026-12-27" });
  assert.equal(board.authors, 0);
  assert.equal(board.range, "latest report · 2026-12-27");
  assert.equal(board.causesCount, "· 0 authors");
  assert.equal(board.fixesCount, "· 0 authors");
  assert.match(board.causesHtml, /No cause\/fix PRs identified in this report\./);
  assert.match(board.fixesHtml, /No cause\/fix PRs identified in this report\./);
  assert.doesNotMatch(board.causesHtml, /<table/);
  assert.doesNotMatch(board.fixesHtml, /<table/);
});

test("sample jobs map to their problem but keep an honest no-PR dash", () => {
  const mapped = jobCauseFixCells(
    { id: 161209963211 },
    {
      reports: [SAMPLE],
      reportDate: "2026-12-27",
      candidates: ["2026-12-27"],
      checked: true,
    },
  );
  assert.match(
    mapped.cause,
    /title="Problem R6b87cc72 in the 2026-12-27 report — no cause PR identified">—<\/span>/,
  );
  assert.match(
    mapped.fix,
    /title="Problem R6b87cc72 in the 2026-12-27 report — no fix PR identified">—<\/span>/,
  );
  assert.doesNotMatch(mapped.cause, /pr-badge/);

  // A failed job that the report does not mention (e.g. check-all-jobs is a
  // gate and is handled by renderJobRows, but any unmapped job behaves so).
  const unmapped = jobCauseFixCells(
    { id: 161419112344 },
    {
      reports: [SAMPLE],
      reportDate: "2026-12-27",
      candidates: ["2026-12-27"],
      checked: true,
    },
  );
  assert.match(
    unmapped.cause,
    /No CI Monitor report entry for job 161419112344 in the 2026-12-27 report/,
  );
});

/* --- rich report: PR card, board, job mapping -------------------------------- */

test("Cause & Fix PRs groups by problem and splits cause/exposed from fix/fix?", () => {
  const report = richReport();
  const result = renderPrCardBody(report, {
    date: "2026-12-28",
    group: "all",
    hardware: "all",
  });
  assert.equal(result.count, 3);
  assert.equal(result.visibleRows, 3);
  assert.equal(result.filterLabel, "2026-12-28 · Asia/Shanghai (UTC+8) · all PRs · all hardware");
  const html = result.html;
  assert.match(html, /<table class="table table-sm table-bordered table-wrap report-table pr-table mb-0">/);
  assert.match(
    html,
    /<th>Failed jobs<\/th><th>Test · Error<\/th><th>Problem<\/th><th>Cause PR<\/th><th>In-flight fix<\/th>/,
  );
  const rows = html.match(/<tr class="pr-row"[\s\S]*?<\/tr>/g) || [];
  assert.equal(rows.length, 3);

  const r1 = rows.find((row) => row.includes('data-problem-id="R11111111"'));
  assert.ok(r1);
  assert.match(r1, /job-a/);
  assert.match(r1, /actions\/runs\/1\/job\/9001/);
  assert.match(r1, /meta-badge--hw">A3/);
  assert.match(r1, /test\/a\.py/);
  assert.match(r1, /test_a/);
  assert.match(r1, /AssertionError: 0\.82 &lt; 0\.86/);
  assert.match(r1, /eplb &lt;b&gt;accuracy&lt;\/b&gt; drop/);
  assert.ok(!r1.includes("<b>accuracy</b>"));
  // Cause badge + merged pill + author; fix? badge + open pill + author.
  assert.match(r1, /pr-badge cause" href="https:\/\/github\.com\/sgl-project\/sglang\/pull\/123"[^>]*>Cause #123<\/a>/);
  assert.match(r1, /pr-state merged[^>]*>merged<\/span>/);
  assert.match(r1, /by <a href="https:\/\/github\.com\/alice"[^>]*>@alice<\/a>/);
  assert.match(r1, /pr-badge fix-candidate" href="https:\/\/github\.com\/sgl-project\/sglang\/pull\/130"[^>]*>Fix\? #130<\/a>/);
  assert.match(r1, /pr-state open[^>]*>open<\/span>/);
  assert.match(r1, /by <a href="https:\/\/github\.com\/bob"[^>]*>@bob<\/a>/);
  assert.match(r1, /Change EPLB rebalancing/);
  assert.match(r1, /Fix EPLB threshold/);

  const r2 = rows.find((row) => row.includes('data-problem-id="R22222222"'));
  assert.ok(r2);
  // Exposed PR from another repo shows owner/repo#number; closed fix is hidden.
  assert.match(r2, /pr-badge cause" href="https:\/\/github\.com\/other\/repo\/pull\/7"[^>]*>Exposed other\/repo#7<\/a>/);
  assert.match(r2, /pr-state draft[^>]*>draft<\/span>/);
  assert.match(r2, /pr-badge fix" href="https:\/\/github\.com\/sgl-project\/sglang\/pull\/131"[^>]*>Fix #131<\/a>/);
  assert.doesNotMatch(r2, /Closed attempt|#132|erin|Closed attempt/);
  // Empty fix_note is not rendered; a missing test function is a dash.
  assert.doesNotMatch(r2, /Fix note:/);
  assert.match(r2, /test\/b\.py/);
  assert.doesNotMatch(r2, /<code>—<\/code>/);

  const r3 = rows.find((row) => row.includes('data-problem-id="R99999999"'));
  assert.ok(r3);
  assert.match(r3, /not in problems/);
  assert.match(r3, /Problem not detailed in this report/);
  assert.match(r3, /no job links/);
  assert.match(r3, /pr-badge cause[^>]*>Cause #140<\/a>/);
  // No fix PR for the orphan: an honest dash with a tooltip, never invented.
  assert.match(r3, /No fix PR identified for R99999999 in the 2026-12-28 CI Monitor report/);
});

test("Cause & Fix PRs filters by kind group and hardware without inventing rows", () => {
  const report = richReport();
  const count = (options) =>
    renderPrCardBody(report, { date: "2026-12-28", ...options }).count;

  assert.equal(count({ group: "all", hardware: "all" }), 3);
  assert.equal(count({ group: "cause", hardware: "all" }), 3);
  assert.equal(count({ group: "fix", hardware: "all" }), 2);
  assert.equal(count({ group: "fixed", hardware: "all" }), 1);
  assert.match(
    renderPrCardBody(report, { group: "fixed", hardware: "all" }).html,
    /R22222222/,
  );
  assert.doesNotMatch(
    renderPrCardBody(report, { group: "fixed", hardware: "all" }).html,
    /R11111111/,
  );

  // a3 keeps R11111111 and the orphan (no jobs => cannot tell), drops R22222222.
  const a3 = renderPrCardBody(report, { group: "all", hardware: "a3" });
  assert.equal(a3.count, 2);
  assert.match(a3.filterLabel, /a3|A3/);
  assert.match(a3.html, /R11111111/);
  assert.match(a3.html, /R99999999/);
  assert.doesNotMatch(a3.html, /R22222222/);
  assert.doesNotMatch(a3.html, /job-b/);

  const a5 = renderPrCardBody(report, { group: "all", hardware: "a5" });
  assert.equal(a5.count, 2);
  assert.match(a5.html, /R22222222/);
  assert.match(a5.html, /R99999999/);
  assert.match(a5.html, /job-b/);
  assert.doesNotMatch(a5.html, /R11111111/);

  const none = renderPrCardBody(report, { group: "fix", hardware: "950" });
  assert.equal(none.count, 0);
  assert.equal(none.hasPrs, true);
  assert.match(none.html, /No PRs match the current filters\./);
  assert.doesNotMatch(none.html, /No cause\/fix PRs identified/);

  // Unknown kind is not hidden: it appears with a generic "PR" badge.
  const unknown = normalizeReport(
    { ...richRaw(), prs: [{ ...richRaw().prs[0], kind: "suspect", problem_id: "R11111111" }] },
    "2026-12-28",
  );
  const unknownResult = renderPrCardBody(unknown, { group: "all", hardware: "all" });
  assert.equal(unknownResult.count, 1);
  assert.match(unknownResult.html, /pr-badge cause[^>]*>PR #123<\/a>/);
});

test("PR filter labels follow the selected date, kind and hardware", () => {
  assert.equal(prFilterLabel("2026-12-27", "all", "all"), "2026-12-27 · Asia/Shanghai (UTC+8) · all PRs · all hardware");
  assert.equal(prFilterLabel("2026-12-27", "cause", "a3"), "2026-12-27 · Asia/Shanghai (UTC+8) · cause / exposed · A3");
  assert.equal(prFilterLabel("2026-12-27", "fix", "a5"), "2026-12-27 · Asia/Shanghai (UTC+8) · fix / fix? · A5");
  assert.equal(prFilterLabel("", "fixed", "950"), "merged fixes · 950");
  assert.equal(prFilterLabel("bad", "nope", "all"), "all PRs · all hardware");
});

test("PR-author board renders authors, causes and fixes with links", () => {
  const board = renderBoard(richReport().board, { date: "2026-12-28" });
  assert.equal(board.authors, 2);
  assert.equal(board.range, "latest report · 2026-12-28");
  assert.equal(board.causesCount, "· 1 author");
  assert.equal(board.fixesCount, "· 1 author");
  assert.match(board.causesHtml, /<th>Author<\/th><th class="text-end">PRs<\/th><th>PRs linked to CI failures<\/th>/);
  assert.match(board.causesHtml, /@alice/);
  assert.match(board.causesHtml, /PRs linked to CI failures/);
  assert.match(board.causesHtml, /pr-badge cause" href="https:\/\/github\.com\/sgl-project\/sglang\/pull\/123"[^>]*>Cause #123<\/a>/);
  assert.doesNotMatch(board.causesHtml, /@bob/);
  assert.match(board.fixesHtml, /<th>Author<\/th><th class="text-end">PRs<\/th><th>Fixes for CI failures<\/th>/);
  assert.match(board.fixesHtml, /@bob/);
  assert.match(board.fixesHtml, /pr-badge fix" href="https:\/\/github\.com\/sgl-project\/sglang\/pull\/130"[^>]*>Fix #130<\/a>/);
  assert.match(board.fixesHtml, /Change EPLB rebalancing|Fix EPLB threshold/);
  assert.doesNotMatch(board.fixesHtml, /@alice/);

  // Authors with only one side disappear from the other column; missing board
  // or empty authors stay an explicit empty state.
  const onlyCauses = renderBoard(
    { window: "", authors: [{ author: "alice", causes: [{ number: 1, title: "x", url: "https://github.com/a/b/pull/1" }], fixes: [] }] },
    { date: "2026-12-28" },
  );
  assert.equal(onlyCauses.causesCount, "· 1 author");
  assert.equal(onlyCauses.fixesCount, "· 0 authors");
  assert.match(onlyCauses.range, /^latest report · 2026-12-28$/);
  assert.match(onlyCauses.fixesHtml, /No cause\/fix PRs identified/);
  // The real export's window already names the date; it is not repeated.
  const realWindow = renderBoard(
    { window: "report 2026-12-27", authors: [] },
    { date: "2026-12-27" },
  );
  assert.equal(realWindow.range, "report 2026-12-27");
  const empty = renderBoard(null, {});
  assert.equal(empty.authors, 0);
  assert.match(empty.causesHtml, /No cause\/fix PRs identified/);
  assert.match(empty.fixesHtml, /No cause\/fix PRs identified/);
});

test("job Cause PR / In-flight fix cells map by job id and carry PR badges", () => {
  const report = richReport();
  const cells = jobCauseFixCells(
    { id: 9001 },
    {
      reports: [report],
      reportDate: "2026-12-28",
      candidates: ["2026-12-28"],
      checked: true,
    },
  );
  assert.match(cells.cause, /pr-badge cause"[^>]*>Cause #123<\/a>/);
  assert.match(cells.fix, /pr-badge fix-candidate"[^>]*>Fix\? #130<\/a>/);
  assert.doesNotMatch(cells.cause, /Cause #123<\/a>.*@alice/s, "job cells stay compact (no author)");

  const second = jobCauseFixCells(
    { id: 9002 },
    {
      reports: [report],
      reportDate: "2026-12-28",
      candidates: ["2026-12-28"],
      checked: true,
    },
  );
  assert.match(second.cause, /Exposed other\/repo#7/);
  assert.match(second.fix, /Fix #131/);
  assert.doesNotMatch(second.fix, /#132|Closed attempt/);

  // Unmapped job, no report yet, and report-not-loaded states are honest.
  const unmapped = jobCauseFixCells(
    { id: 123456 },
    { reports: [report], reportDate: "2026-12-28", candidates: ["2026-12-28", "2026-12-29"], checked: true },
  );
  assert.match(unmapped.cause, /No CI Monitor report entry for job 123456 in the 2026-12-28 report/);

  const noReport = jobCauseFixCells(
    { id: 9001 },
    { reports: [], reportDate: "2026-12-28", candidates: [], checked: true },
  );
  assert.match(noReport.cause, /No CI Monitor report is available for this run&#39;s Beijing date \(2026-12-28\)/);
  assert.match(noReport.cause, />—<\/span>/);

  const pending = jobCauseFixCells(
    { id: 9001 },
    { reports: [], reportDate: "2026-12-28", candidates: ["2026-12-28"], checked: false },
  );
  assert.match(pending.cause, /Pending — the CI Monitor report for this run&#39;s Beijing date has not loaded yet/);

  // The same job appearing in the primary and next-day report merges PRs and
  // keeps a single badge per PR.
  const sameJob = normalizeReport(
    {
      ...richRaw(),
      date: "2026-12-29",
      prs: [
        ...richRaw().prs,
        {
          problem_id: "R11111111",
          kind: "cause",
          repo: "sgl-project/sglang",
          number: 123,
          url: "https://github.com/sgl-project/sglang/pull/123",
          title: "Change EPLB rebalancing",
          author: "alice",
          state: "merged",
        },
      ],
    },
    "2026-12-29",
  );
  const merged = jobCauseFixCells(
    { id: 9001 },
    {
      reports: [report, sameJob],
      reportDate: "2026-12-28",
      candidates: ["2026-12-28", "2026-12-29"],
      checked: true,
    },
  );
  assert.equal((merged.cause.match(/Cause #123/g) || []).length, 1);
});

test("renderJobRows integrates with jobCauseFixCells for failed non-gate rows", () => {
  const report = richReport();
  const detail = {
    run_id: 1,
    jobs: [
      {
        id: 9001,
        name: "job-a",
        suite: "a",
        kind: "test",
        hardware: "a3",
        status: "completed",
        conclusion: "failure",
        duration_minutes: 10,
        html_url: "https://github.com/sgl-project/sglang/actions/runs/1/job/9001",
      },
      {
        id: 9002,
        name: "job-b",
        suite: "b",
        kind: "test",
        hardware: "a5",
        status: "completed",
        conclusion: "failure",
        duration_minutes: 10,
        html_url: "https://github.com/sgl-project/sglang/actions/runs/1/job/9002",
      },
      {
        id: 123456,
        name: "unmapped",
        suite: "c",
        kind: "test",
        hardware: "a3",
        status: "completed",
        conclusion: "failure",
        duration_minutes: 10,
        html_url: "https://github.com/sgl-project/sglang/actions/runs/1/job/123456",
      },
    ],
  };
  const html = renderJobRows(detail, {
    causeFix: (job) =>
      jobCauseFixCells(job, {
        reports: [report],
        reportDate: "2026-12-28",
        candidates: ["2026-12-28"],
        checked: true,
      }),
  });
  const row = (id) =>
    (html.match(/<tr[^>]*data-job-id="[^"]*"[^>]*>[\s\S]*?<\/tr>/g) || []).find((item) =>
      item.includes(`data-job-id="${id}"`),
    );
  assert.match(row(9001), /Cause #123/);
  assert.match(row(9001), /Fix\? #130/);
  assert.match(row(9002), /Exposed other\/repo#7/);
  assert.match(row(9002), /Fix #131/);
  assert.match(row(123456), /No CI Monitor report entry for job 123456/);
  assert.doesNotMatch(row(123456), /pr-badge/);
});

/* --- dates, run link, pending/empty states ----------------------------------- */

test("index dates and pickers switch dates and fall back honestly", () => {
  const twoDays = normalizeReportIndex({
    available: true,
    generated_at: "2026-12-29T00:00:00Z",
    dates: ["2026-12-26", "2026-12-27"],
    latest: "2026-12-27",
    source_issue_repo: "li159362/ascend-sglang-ci-bot",
    issues: [
      {
        date: "2026-12-27",
        number: 1,
        url: "https://github.com/li159362/ascend-sglang-ci-bot/issues/1",
        status: "open",
        updated_at: "2026-12-28T11:30:00Z",
      },
    ],
  });
  assert.deepEqual(twoDays.dates, ["2026-12-27", "2026-12-26"]);
  assert.equal(twoDays.latest, "2026-12-27");
  assert.equal(twoDays.available, true);
  assert.equal(twoDays.published, true);
  assert.equal(twoDays.issues.length, 1);
  assert.deepEqual(reportDatesFromIndex(twoDays), ["2026-12-27", "2026-12-26"]);

  assert.equal(selectReportDate(twoDays.dates, "", "2026-12-27"), "2026-12-27");
  assert.equal(selectReportDate(twoDays.dates, "2026-12-26", "2026-12-27"), "2026-12-26");
  assert.equal(selectReportDate(twoDays.dates, "2026-12-25", "2026-12-27"), "2026-12-27");
  assert.equal(selectReportDate(twoDays.dates, "bad", "bad"), "2026-12-27");
  assert.equal(selectReportDate([], "2026-12-27"), "");
  // Unknown/invalid dates are never invented as options.
  assert.equal(selectReportDate(["2026-12-27", "bad"], "bad", ""), "2026-12-27");
  assert.equal(
    reportDateOptions(twoDays.dates, "2026-12-26"),
    '<option value="2026-12-27">2026-12-27 · Asia/Shanghai (UTC+8)</option><option value="2026-12-26" selected>2026-12-26 · Asia/Shanghai (UTC+8)</option>',
  );
  // A valid selected date with no published report stays a selected pending
  // option; an empty selection with no dates has no options at all.
  assert.equal(
    reportDateOptions([], "2026-12-26"),
    '<option value="2026-12-26" selected>2026-12-26 · Asia/Shanghai (UTC+8) \u2014 no report</option>',
  );
  assert.equal(reportDateOptions([], ""), "");
  assert.equal(reportDateOptions(twoDays.dates, "2026-12-25"), '<option value="2026-12-25" selected>2026-12-25 · Asia/Shanghai (UTC+8) \u2014 no report</option><option value="2026-12-27">2026-12-27 · Asia/Shanghai (UTC+8)</option><option value="2026-12-26">2026-12-26 · Asia/Shanghai (UTC+8)</option>');

  // Dates can also be recovered from issues when `dates` is missing.
  const issuesOnly = normalizeReportIndex({
    available: true,
    issues: [{ date: "2026-12-27", number: 1, url: "https://github.com/a/b/issues/1" }],
    latest: "",
  });
  assert.deepEqual(issuesOnly.dates, ["2026-12-27"]);
  assert.equal(issuesOnly.latest, "2026-12-27");

  // The real export's ai-report-<date>.json is tried before <date>.json; an
  // invalid date yields no candidate URLs.
  assert.deepEqual(aiReportFileNames("2026-12-27"), [
    "ai-report-2026-12-27.json",
    "2026-12-27.json",
  ]);
  assert.deepEqual(aiReportFileNames("bad"), []);
  assert.deepEqual(aiReportFileNames(null), []);

  // An unpublished/unreadable index stays unavailable with no dates (pending).
  const unavailable = normalizeReportIndex({ available: false, dates: ["2026-12-27"] });
  assert.equal(unavailable.published, false);
  assert.equal(unavailable.available, false);
  assert.equal(normalizeReportIndex(null).published, false);
  assert.equal(normalizeReportIndex("nope").available, false);
});

test("runReportTarget points at the run Beijing date's issue, report card, or pending", () => {
  const run = {
    run_id: 52134850847,
    // Beijing local day of 2026-12-26T16:05Z is 2026-12-27 (matches INDEX).
    date: "2026-12-27",
    created_at: "2026-12-26T16:05:34Z",
  };
  const withIssue = runReportTarget(run, {
    dates: INDEX.dates,
    issues: INDEX.issues,
    cachedReport: SAMPLE,
  });
  assert.equal(withIssue.date, "2026-12-27");
  assert.equal(withIssue.available, true);
  assert.equal(withIssue.external, true);
  assert.equal(withIssue.href, "https://github.com/li159362/ascend-sglang-ci-bot/issues/1");
  assert.equal(withIssue.label, "Daily report #1");
  assert.equal(
    withIssue.title,
    "CI Monitor daily report for 2026-12-27 · Asia/Shanghai (UTC+8) · RED · 4 failing",
  );

  const indexOnly = runReportTarget(run, {
    dates: INDEX.dates,
    issues: INDEX.issues,
  });
  assert.equal(indexOnly.external, true);
  assert.equal(indexOnly.label, "Daily report #1");
  assert.equal(indexOnly.title, "CI Monitor daily report for 2026-12-27 · Asia/Shanghai (UTC+8)");

  // A published report without an issue URL targets the on-page report card.
  const reportOnly = runReportTarget(run, { dates: ["2026-12-27"], issues: [] });
  assert.equal(reportOnly.available, true);
  assert.equal(reportOnly.external, false);
  assert.equal(reportOnly.href, "#reportCard");
  assert.equal(reportOnly.label, "Daily report 2026-12-27");

  // A date without a report stays a disabled pending placeholder.
  const pending = runReportTarget(run, { dates: ["2026-12-26"], issues: [] });
  assert.equal(pending.available, false);
  assert.equal(pending.href, "");
  assert.equal(pending.label, "Daily report (pending)");
  assert.match(pending.title, /Pending — no CI Monitor daily report for 2026-12-27 · Asia\/Shanghai \(UTC\+8\) yet/);

  // No run selected -> pending; a run with no usable date -> pending.
  assert.equal(runReportTarget(null, { dates: INDEX.dates }).available, false);
  assert.equal(runReportTarget(null, {}).label, "Daily report (pending)");
  assert.match(runReportTarget(null, {}).title, /Select a run/);
  const undated = runReportTarget({ run_id: 1 }, { dates: INDEX.dates });
  assert.equal(undated.date, "");
  assert.equal(undated.available, false);

  // Beijing (UTC+8) date helpers: the late-evening UTC timestamps move to the
  // next Beijing day; a +08:00 local midnight keeps its local date. The generic
  // UTC helper is still available for raw timestamps.
  assert.equal(shanghaiDateOf("2026-12-27T16:05:34Z"), "2026-12-28");
  assert.equal(shanghaiDateOf("2026-12-28T16:06:00Z"), "2026-12-29");
  assert.equal(shanghaiDateOf("2026-12-27T15:59:59Z"), "2026-12-27");
  assert.equal(shanghaiDateOf("2026-12-28T00:05:00+08:00"), "2026-12-28");
  assert.equal(shanghaiDateOf("2026-12-27"), "2026-12-27");
  assert.equal(shanghaiDateOf("bad"), "");
  assert.equal(shanghaiDateOf(null), "");
  assert.equal(utcDateOf("2026-12-27T16:05:34Z"), "2026-12-27");
  assert.equal(utcDateOf("2026-12-28T00:05:00+08:00"), "2026-12-27");
  assert.equal(utcDateOf("bad"), "");
});

test("report states stay honest for loading, missing, error and pending data", () => {
  const unavailable = renderReportEmpty({
    reason: "unavailable",
    date: "2026-12-26",
    issue: { url: "https://github.com/li159362/ascend-sglang-ci-bot/issues/9" },
  });
  assert.match(unavailable, /No CI Monitor report is available for 2026-12-26 yet\./);
  assert.match(unavailable, /Read the bot issue on GitHub/);
  assert.match(unavailable, /href="https:\/\/github\.com\/li159362\/ascend-sglang-ci-bot\/issues\/9"/);
  assert.doesNotMatch(unavailable, /pr-badge|Cause #|Fix #/);

  const loading = renderReportEmpty({ reason: "loading", date: "2026-12-27" });
  assert.match(loading, /spinner-border/);
  assert.match(loading, /Loading CI Monitor report for 2026-12-27/);

  const error = renderReportEmpty({
    reason: "error",
    date: "2026-12-27",
    error: "HTTP 500 <broken>",
    retryable: true,
  });
  assert.match(error, /HTTP 500 &lt;broken&gt;/);
  assert.match(error, /data-retry-report/);
  assert.ok(!error.includes("<broken>"));
  const noRetry = renderReportEmpty({
    reason: "error",
    error: "bad",
    retryable: false,
  });
  assert.doesNotMatch(noRetry, /data-retry-report/);

  const pending = renderReportEmpty({ reason: "pending" });
  assert.match(pending, /not loaded yet \(pending\)/);
  assert.doesNotMatch(pending, /No CI Monitor report is available/);

  // A report for a date without data stays empty in the PR card and board.
  const emptyPr = renderPrCardBody(null, { date: "2026-12-26" });
  assert.equal(emptyPr.count, 0);
  assert.match(emptyPr.html, /No CI Monitor report is available for this date yet\./);
  assert.doesNotMatch(emptyPr.html, /No cause\/fix PRs identified/);
  assert.equal(emptyPr.filterLabel, "2026-12-26 · Asia/Shanghai (UTC+8) · all PRs · all hardware");
  const noAuthors = renderBoard(null, { date: "2026-12-26" });
  assert.match(noAuthors.causesHtml, /No cause\/fix PRs identified/);
  assert.equal(noAuthors.causesCount, "· 0 authors");
});

test("report body handles empty reports, carry-overs and hidden issue comments", () => {
  const empty = emptyReport();
  const html = renderReportBody(empty);
  assert.match(html, /Problems <span class="text-muted fw-normal">\(0\)<\/span>/);
  assert.match(html, /This report lists no problems\./);
  assert.doesNotMatch(html, /TL;DR/);
  assert.doesNotMatch(html, /Issue comments/);
  assert.match(html, /Report generated/);
  assert.equal(renderReportStatus(empty).includes("GREEN"), true);
  assert.equal(renderReportStatus(empty).includes("0 problems"), true);

  const rich = richReport();
  const withComments = renderReportBody(rich);
  assert.match(withComments, /TL;DR/);
  assert.match(withComments, /Two problems; one has a cause PR and a fix candidate\./);
  assert.match(
    withComments,
    /Today's ask<\/div><ol class="mb-2 ps-3"><li>Check the EPLB threshold\.<\/li><li>Confirm the decode prefix latency\.<\/li><\/ol>/,
  );
  // `failed_jobs` (real export) supplies the same count as `failing`.
  assert.match(renderReportStatus(rich), /2 problems · 2 failing/);
  assert.match(withComments, /Issue comments <span class="text-muted fw-normal">\(1\)<\/span>/);
  assert.match(withComments, /@maintainer/);
  assert.match(withComments, /Thanks — see <strong>R11111111<\/strong>\./);
  assert.match(withComments, /view comment/);
  assert.match(withComments, /Second paragraph with <a href="https:\/\/example\.test\/x"/);
  assert.match(withComments, /Hypothesis \(MEDIUM\):/);
  // new problems open with a fix_candidate border; carry-over problems fold
  // with a merged-fix border.
  assert.match(withComments, /<details class="report-cluster fix-in_flight" open>/);
  assert.match(withComments, /<details class="report-cluster fix-merged">/);
  assert.match(withComments, /Fix note:/);

  const hidden = renderReportBody(rich, { showComments: false });
  assert.doesNotMatch(hidden, /Issue comments/);
  assert.doesNotMatch(hidden, /@maintainer/);
  assert.match(hidden, /Problems <span/);
});

test("Beijing local-day mapping: run 52134850847 -> report 12/28/#1, run 52332886488 -> report 12/29/#2", () => {
  // Final date rule: all user-facing dates/times are Beijing time (UTC+8).
  // run 52134850847 (2026-12-27T16:05Z) is Beijing 2026-12-28 -> issue #1;
  // run 52332886488 (2026-12-28T16:06Z) is Beijing 2026-12-29 -> issue #2.
  const bjIndex = normalizeReportIndex({
    available: true,
    generated_at: "2026-12-29T04:00:00Z",
    dates: ["2026-12-29", "2026-12-28"],
    latest: "2026-12-29",
    source_issue_repo: "li159362/ascend-sglang-ci-bot",
    issues: [
      {
        date: "2026-12-29",
        number: 2,
        url: "https://github.com/li159362/ascend-sglang-ci-bot/issues/2",
        status: "open",
        updated_at: "2026-12-29T03:39:45Z",
      },
      {
        date: "2026-12-28",
        number: 1,
        url: "https://github.com/li159362/ascend-sglang-ci-bot/issues/1",
        status: "open",
        updated_at: "2026-12-29T03:08:45Z",
      },
    ],
  });
  assert.deepEqual(bjIndex.dates, ["2026-12-29", "2026-12-28"]);
  assert.equal(bjIndex.latest, "2026-12-29");

  const runA = {
    run_id: 52134850847,
    run_number: 2513,
    created_at: "2026-12-27T16:05:34Z",
    date: "2026-12-28", // snapshot's Beijing local day
  };
  const runB = {
    run_id: 52332886488,
    run_number: 2521,
    created_at: "2026-12-28T16:06:00Z",
    date: "2026-12-29", // snapshot's Beijing local day
  };
  assert.equal(runLocalDate(runA), "2026-12-28");
  assert.equal(runLocalDate(runB), "2026-12-29");
  assert.equal(runLocalDate(runA), runA.date, "run row and report use the same Beijing day");
  assert.equal(runLocalDate(runB), runB.date);
  assert.equal(runLocalDate(runA), shanghaiDateOf("2026-12-27T16:05:34Z"));
  // No UTC/local mixing: UTC 12/27 is NOT the report day for run A.
  assert.equal(runLocalDate(runA) === utcDateOf(runA.created_at), false);
  assert.equal(runLocalDate(runB) === utcDateOf(runB.created_at), false);

  // Auto-follow: each run selects its own Beijing-day report.
  assert.deepEqual(followedReportForRun(runA, bjIndex.dates), {
    date: "2026-12-28",
    published: true,
  });
  assert.deepEqual(followedReportForRun(runB, bjIndex.dates), {
    date: "2026-12-29",
    published: true,
  });

  // Daily report link: issue #1 for run A (12/28), issue #2 for run B (12/29).
  const targetA = runReportTarget(runA, {
    dates: bjIndex.dates,
    issues: bjIndex.issues,
  });
  assert.equal(targetA.date, "2026-12-28");
  assert.equal(targetA.href, "https://github.com/li159362/ascend-sglang-ci-bot/issues/1");
  assert.equal(targetA.label, "Daily report #1");
  assert.equal(
    targetA.title,
    "CI Monitor daily report for 2026-12-28 · Asia/Shanghai (UTC+8)",
  );
  const targetB = runReportTarget(runB, {
    dates: bjIndex.dates,
    issues: bjIndex.issues,
  });
  assert.equal(targetB.date, "2026-12-29");
  assert.equal(targetB.href, "https://github.com/li159362/ascend-sglang-ci-bot/issues/2");
  assert.equal(targetB.label, "Daily report #2");
  assert.equal(
    targetB.title,
    "CI Monitor daily report for 2026-12-29 · Asia/Shanghai (UTC+8)",
  );

  // Beijing days with no published report stay selected as pending (never
  // fall back to the latest report): 2026-12-26T16:05Z is Beijing 12/27.
  const runC = {
    run_id: 60000000001,
    created_at: "2026-12-26T16:05:00Z",
    date: "2026-12-27",
  };
  assert.equal(runLocalDate(runC), "2026-12-27");
  assert.deepEqual(followedReportForRun(runC, bjIndex.dates), {
    date: "2026-12-27",
    published: false,
  });
  const targetC = runReportTarget(runC, { dates: bjIndex.dates, issues: bjIndex.issues });
  assert.equal(targetC.date, "2026-12-27");
  assert.equal(targetC.available, false);
  assert.equal(targetC.href, "");
  assert.equal(targetC.label, "Daily report (pending)");
  assert.match(
    targetC.title,
    /Pending — no CI Monitor daily report for 2026-12-27 · Asia\/Shanghai \(UTC\+8\) yet/,
  );
  assert.match(
    reportDateOptions(bjIndex.dates, "2026-12-27"),
    /^<option value="2026-12-27" selected>2026-12-27 · Asia\/Shanghai \(UTC\+8\) \u2014 no report<\/option><option value="2026-12-29">2026-12-29 · Asia\/Shanghai \(UTC\+8\)<\/option><option value="2026-12-28">2026-12-28 · Asia\/Shanghai \(UTC\+8\)<\/option>/,
  );

  // The controller badge shows CST; title carries the full zone.
  assert.equal(runLocalDate({ created_at: "2026-12-27T16:05:34Z" }), "2026-12-28");
});

/* --- markdown and escaping --------------------------------------------------- */

test("renderMarkdown allows only inline code, bold and http(s) links", () => {
  const html = renderMarkdown(
    'Hi **bold** and `code`; [link](https://example.test/a?b=1&c=2) and <b>raw</b>; [bad](javascript:alert(1)) [bad2](https://ok.test/\" onmouseover=\"x)',
  );
  assert.match(html, /<strong>bold<\/strong>/);
  assert.match(html, /<code>code<\/code>/);
  assert.match(html, /<a href="https:\/\/example\.test\/a\?b=1&amp;c=2" target="_blank" rel="noopener">link<\/a>/);
  assert.ok(html.includes("&lt;b&gt;raw&lt;/b&gt;"));
  assert.ok(!html.includes("<b>raw</b>"));
  assert.ok(!html.includes('href="javascript:'));
  assert.ok(html.includes("[bad](javascript:alert(1))"));
  // Attribute-breaking quotes are escaped, so the anchor cannot gain attributes.
  assert.ok(!/<a [^>]*onmouseover=/.test(html));

  const bare = renderMarkdown("see https://github.com/a/b/pull/1, and https://x.test/q?a=1&b=2.");
  assert.match(bare, /<a href="https:\/\/github\.com\/a\/b\/pull\/1" target="_blank" rel="noopener">https:\/\/github\.com\/a\/b\/pull\/1<\/a>, and/);
  assert.match(bare, /https:\/\/x\.test\/q\?a=1&amp;b=2<\/a>\./);
  assert.equal(renderMarkdown(null), "");
  assert.equal(renderMarkdown(0), "0");

  const block = renderMarkdownBlock("line1 **b**\nline2\n\npara2 `c`");
  assert.match(block, /<p class="mb-2">line1 <strong>b<\/strong><br>line2<\/p>/);
  assert.match(block, /<p class="mb-2">para2 <code>c<\/code><\/p>/);
  assert.equal(renderMarkdownBlock(""), "");
  assert.equal(renderMarkdownBlock(null), "");
});

test("bot-written strings are escaped everywhere; bad URLs never become anchors", () => {
  const evil = normalizeReport(
    {
      schema_version: "ai-report-v1",
      date: "2026-12-30",
      generated_at: "2026-12-31T00:00:00Z",
      issue: {
        number: 4,
        url: "javascript:alert(1)",
        state: "open",
        updated_at: "2026-12-31T00:00:00Z",
      },
      status: "RED",
      tldr: [
        "<img src=x onerror=alert(1)> [click](javascript:alert(1))",
        "https://ok.test/x <script>alert(2)</script>",
      ],
      summary: { problems: 1, covered: 1, test_problems: 1, failing: 1 },
      problems: [
        {
          id: "R<img src=x>",
          title: "<script>alert('title')</script>",
          kind: "test",
          status: "new",
          confidence: "LOW",
          hypothesis: "<img src=x onerror=alert(1)> [bad](javascript:alert(1))",
          disconfirming: "<b>disconfirm</b>",
          triage: "<i>triage</i>",
          fix_note: "<u>fix</u>",
          tests: [
            {
              file: "<script>file</script>",
              function: "<img src=x>",
              error: "<svg onload=alert(1)>",
            },
          ],
          jobs: [
            {
              id: 1,
              name: "<script>job</script>",
              url: "javascript:alert(1)",
              hardware: "<x>",
            },
          ],
          evidence: ["javascript:alert(1)", "https://ok.test/evidence"],
        },
      ],
      prs: [
        {
          problem_id: "R<img src=x>",
          kind: "cause",
          repo: "evil/repo<script>",
          number: 5,
          url: "javascript:alert(1)",
          title: "<img src=x onerror=alert(1)>",
          author: "<script>author</script>",
          state: "open",
        },
        {
          problem_id: "R<img src=x>",
          kind: "fix",
          repo: "sgl-project/sglang",
          number: 6,
          url: "https://github.com/sgl-project/sglang/pull/6",
          title: "<script>fix</script>",
          author: "bob",
          state: "merged",
        },
      ],
      board: {
        window: "<script>window</script>",
        authors: [
          {
            author: "<script>board</script>",
            causes: [
              {
                number: 5,
                title: "<script>cause</script>",
                url: "javascript:alert(1)",
              },
              {
                number: 7,
                title: "<img src=x>",
                url: "https://github.com/sgl-project/sglang/pull/7",
              },
            ],
            fixes: [],
          },
        ],
      },
      issue_comments: [
        {
          author: "<script>commenter</script>",
          url: "javascript:alert(1)",
          body: "<script>comment</script> [x](javascript:alert(1)) https://ok.test/c",
        },
      ],
    },
    "2026-12-30",
  );
  assert.ok(evil);
  const reportHtml = renderReportBody(evil);
  const prResult = renderPrCardBody(evil, { group: "all", hardware: "all" });
  const board = renderBoard(evil.board, { date: "2026-12-30" });
  const target = runReportTarget(
    { created_at: "2026-12-30T04:00:00Z" },
    {
      dates: ["2026-12-30"],
      issues: [{ date: "2026-12-30", number: 4, url: "javascript:alert(1)" }],
    },
  );
  // board.range is plain text (the controller writes it with textContent), so
  // it is deliberately not part of the HTML-escape assertion.
  const all = [reportHtml, prResult.html, board.causesHtml, board.fixesHtml]
    .concat([target.href, target.label, target.title])
    .join("\n");
  assert.ok(!all.includes("<script"), "raw script tag leaked");
  assert.ok(!all.includes("<img"), "raw img tag leaked");
  assert.ok(!all.includes("<svg"), "raw svg tag leaked");
  assert.ok(!all.includes("<b>") && !all.includes("<i>") && !all.includes("<u>"));
  assert.ok(!/href="javascript:/i.test(all), "javascript URL became an href");
  assert.ok(!/href="[^"]*onerror/i.test(all));
  assert.ok(all.includes("&lt;script&gt;alert(1)&lt;/script&gt;") || all.includes("&lt;script&gt;"));
  // The valid PR/anchor links survive.
  assert.match(prResult.html, /https:\/\/github\.com\/sgl-project\/sglang\/pull\/6/);
  assert.match(board.causesHtml, /https:\/\/github\.com\/sgl-project\/sglang\/pull\/7/);
  // Invalid report issue URL does not become a link: the target has no href.
  assert.equal(target.href, "#reportCard");
  assert.equal(target.external, false);
  // The comment body's valid bare URL is still linked safely.
  assert.match(reportHtml, /https:\/\/ok\.test\/c/);
  assert.match(reportHtml, /https:\/\/ok\.test\/evidence/);
});

test("sample report still renders escaped date cells when no report date matches", () => {
  // End-to-end shape check with the same overview helper the controller uses:
  // run 52134850847 (12/27T16:05Z) is Beijing 12/28; its date cell links the
  // 12/28 report, while the placeholder-only 12/27 date keeps the pending icon.
  const status = {
    generated_at: "2026-12-28T00:00:00Z",
    timezone: "Asia/Shanghai",
    workflows: {
      npu_nightly: {
        label: "Nightly Test (NPU)",
        kind: "test",
        html_url: "https://github.com/sgl-project/sglang/actions/workflows/nightly-test-npu.yml",
      },
    },
    health: {
      summary: { npu_nightly: { label: "Nightly Test (NPU)", kind: "test", total_runs: 1 } },
      daily: [
        {
          date: "2026-12-28",
          workflows: {
            npu_nightly: {
              runs: [
                {
                  run_id: 52134850847,
                  run_number: 1,
                  status: "completed",
                  conclusion: "failure",
                  event: "schedule",
                  created_at: "2026-12-27T16:05:34Z",
                  valid: true,
                  jobs: [],
                },
              ],
              run_count: 1,
            },
          },
        },
        {
          date: "2026-12-27",
          workflows: {
            npu_nightly: {
              runs: [],
              run_count: 0,
              slot_coverage: {
                expected: 1,
                met: 0,
                missed: 1,
                pending: 0,
                missed_slots: [
                  { scheduled_at: "2026-12-26T16:00:00Z", local_date: "2026-12-27" },
                ],
                pending_slots: [],
              },
            },
          },
        },
      ],
    },
  };
  const html = renderDailyOverviewRows(status, {
    selectedRunId: 52134850847,
    reportDates: ["2026-12-28"],
  });
  const cell = html.match(/<td rowspan="1" class="overview-date">[\s\S]*?<\/td>/)[0];
  assert.match(cell, /data-report-date="2026-12-28"/);
  assert.match(cell, /CST/);
  assert.match(cell, /Open the 2026-12-28 \(Asia\/Shanghai, UTC\+8\) CI Monitor daily report/);
  // The date with no run/report keeps the pending icon.
  const cells = html.match(/<td rowspan="1" class="overview-date">[\s\S]*?<\/td>/g) || [];
  assert.equal(cells.length, 2);
  assert.match(cells[1], /report-date-badge is-pending/);
  assert.match(cells[1], /CI Monitor daily report pending/);
});

/* --- Cause & Fix PR workflow filter + issue comments ----------------------- */

function workflowRaw() {
  const base = richRaw();
  const pr = (overrides) => ({ ...base.prs[0], ...overrides });
  return {
    ...base,
    prs: [
      pr({
        problem_id: "R11111111",
        kind: "cause",
        number: 123,
        url: "https://github.com/sgl-project/sglang/pull/123",
        title: "Nightly cause",
        author: "alice",
        state: "merged",
        workflow: "nightly-test-npu.yml",
      }),
      pr({
        problem_id: "R11111111",
        kind: "fix_candidate",
        number: 130,
        url: "https://github.com/sgl-project/sglang/pull/130",
        title: "Nightly fix?",
        author: "bob",
        state: "open",
        workflow: "nightly-test-npu.yml",
      }),
      pr({
        problem_id: "R22222222",
        kind: "cause",
        number: 150,
        url: "https://github.com/sgl-project/sglang/pull/150",
        title: "Nightly cause two",
        author: "gina",
        state: "open",
        workflow: "nightly-test-npu.yml",
      }),
      pr({
        problem_id: "R22222222",
        kind: "exposed",
        number: 7,
        repo: "other/repo",
        url: "https://github.com/other/repo/pull/7",
        title: "PR test exposed",
        author: "carol",
        state: "draft",
        workflows: ["nightly-pr-test-npu.yml"],
      }),
      pr({
        problem_id: "R22222222",
        kind: "fix",
        number: 131,
        url: "https://github.com/sgl-project/sglang/pull/131",
        title: "PR test fix",
        author: "dave",
        state: "merged",
        workflow: ".github/workflows/nightly-pr-test-npu.yml",
      }),
      pr({
        problem_id: "R33333333",
        kind: "cause",
        number: 151,
        url: "https://github.com/sgl-project/sglang/pull/151",
        title: "No workflow",
        author: "henry",
        state: "open",
      }),
      pr({
        problem_id: "R33333333",
        kind: "cause",
        number: 152,
        url: "https://github.com/sgl-project/sglang/pull/152",
        title: "Other workflow",
        author: "iris",
        state: "open",
        workflow: "release-docker-npu-nightly.yml",
      }),
      pr({
        problem_id: "R44444444",
        kind: "cause",
        number: 153,
        url: "https://github.com/sgl-project/sglang/pull/153",
        title: "Both workflows",
        author: "jack",
        state: "open",
        workflows: ["nightly-test-npu.yml", "nightly-pr-test-npu.yml"],
      }),
    ],
  };
}

function workflowReport() {
  return normalizeReport(workflowRaw(), "2026-12-28");
}

function prRowHtml(html, problemId) {
  const rows = html.match(/<tr class="pr-row"[\s\S]*?<\/tr>/g) || [];
  const match = rows.find((row) => row.includes(`data-problem-id="${problemId}"`));
  assert.ok(match, `missing PR row ${problemId}`);
  return match;
}

test("PR workflow fields normalize string/array/path forms and keep unknown honest", () => {
  const raw = richRaw();
  raw.prs = [
    { ...raw.prs[0], number: 201, workflow: "nightly-test-npu.yml" },
    {
      ...raw.prs[0],
      number: 202,
      workflows: [".github/workflows/nightly-pr-test-npu.yml", "nightly-test-npu.yml"],
    },
    { ...raw.prs[0], number: 203, workflow: { api_name: "nightly-pr-test-npu.yml" } },
    { ...raw.prs[0], number: 204, workflow: "release-docker-npu-nightly.yml", workflows: [] },
    { ...raw.prs[0], number: 205 },
    { ...raw.prs[0], number: 206, workflow: "  " },
  ];
  const report = normalizeReport(raw, "2026-12-28");
  const byNumber = Object.fromEntries(report.prs.map((pr) => [pr.number, pr]));
  assert.equal(byNumber[201].workflow, "nightly-test-npu");
  assert.deepEqual(byNumber[201].workflows, ["nightly-test-npu"]);
  assert.equal(byNumber[201].workflow_unknown, false);
  assert.deepEqual(byNumber[202].workflows, ["nightly-pr-test-npu", "nightly-test-npu"]);
  assert.equal(byNumber[202].workflow, "nightly-pr-test-npu");
  assert.deepEqual(byNumber[203].workflows, ["nightly-pr-test-npu"]);
  assert.deepEqual(byNumber[204].workflows, []);
  assert.equal(byNumber[204].workflow_unknown, true);
  assert.deepEqual(byNumber[204].workflow_raw, ["release-docker-npu-nightly"]);
  assert.equal(byNumber[205].workflow_unknown, true);
  assert.deepEqual(byNumber[205].workflows, []);
  assert.equal(byNumber[205].workflow, "");
  assert.equal(byNumber[206].workflow_unknown, true);
  // Fixtures/reports without workflow fields stay unknown, never guessed.
  for (const pr of richReport().prs) {
    assert.equal(pr.workflow_unknown, true);
    assert.deepEqual(pr.workflows, []);
  }
  assert.deepEqual(
    PR_WORKFLOW_FILTERS.map((item) => item.key),
    ["all", "nightly-test-npu", "nightly-pr-test-npu", "unknown"],
  );
});

test("Cause & Fix PRs workflow filter splits PRs by workflow with honest unknown states", () => {
  const report = workflowReport();
  const card = (options) =>
    renderPrCardBody(report, {
      date: "2026-12-28",
      group: "all",
      hardware: "all",
      ...options,
    });

  // Without a workflow option the old label is kept; unknown badges/note are
  // still honest for reports whose PRs carry no workflow.
  const legacy = renderPrCardBody(report, {
    date: "2026-12-28",
    group: "all",
    hardware: "all",
  });
  assert.equal(
    legacy.filterLabel,
    "2026-12-28 · Asia/Shanghai (UTC+8) · all PRs · all hardware",
  );
  assert.match(legacy.html, /Workflow info is pending\/unknown for 2 PRs/);

  const all = card({ workflow: "all" });
  assert.equal(all.count, 4);
  assert.equal(all.unknownWorkflows, 2);
  assert.equal(
    all.filterLabel,
    "2026-12-28 · Asia/Shanghai (UTC+8) · all workflows · all PRs · all hardware",
  );
  const r1 = prRowHtml(all.html, "R11111111");
  assert.match(r1, /data-workflows="nightly-test-npu"/);
  assert.match(r1, /data-workflow-unknown="false"/);
  assert.match(r1, /workflow-badge--nightly[^>]*>Nightly Test<\/span>/);
  assert.match(r1, /Cause #123/);
  assert.match(r1, /Fix\? #130/);
  const r2 = prRowHtml(all.html, "R22222222");
  assert.match(r2, /data-workflows="nightly-test-npu nightly-pr-test-npu"/);
  assert.match(r2, /data-workflow-unknown="false"/);
  assert.match(r2, /Cause #150/);
  assert.match(r2, /Exposed other\/repo#7/);
  assert.match(r2, /Fix #131/);
  assert.match(r2, /workflow-badge--nightly/);
  assert.match(r2, /workflow-badge--pr/);
  const r3 = prRowHtml(all.html, "R33333333");
  assert.match(r3, /data-workflow-unknown="true"/);
  assert.match(r3, /data-workflows=""/);
  assert.equal((r3.match(/workflow-badge--unknown/g) || []).length, 2);
  assert.match(r3, /release-docker-npu-nightly/);
  const r4 = prRowHtml(all.html, "R44444444");
  assert.match(r4, /data-workflows="nightly-test-npu nightly-pr-test-npu"/);
  assert.equal((r4.match(/workflow-badge--/g) || []).length, 2);

  // Filtering by a specific workflow keeps only PRs that name it; a row that
  // spans two workflows shows only the matching PRs under each filter.
  const nightly = card({ workflow: "nightly-test-npu" });
  assert.equal(nightly.count, 3);
  assert.equal(nightly.unknownWorkflows, 2);
  assert.match(nightly.filterLabel, /Nightly Test \(nightly-test-npu\)/);
  const n2 = prRowHtml(nightly.html, "R22222222");
  assert.match(n2, /Cause #150/);
  assert.doesNotMatch(n2, /#7|#131/);
  assert.match(n2, /No fix PR identified for R22222222/);
  assert.ok(!nightly.html.includes('data-problem-id="R33333333"'));
  assert.match(nightly.html, /Workflow info is pending\/unknown for 2 PRs; they stay under Workflow unknown/);
  const n4 = prRowHtml(nightly.html, "R44444444");
  assert.match(n4, /Cause #153/);

  const prTest = card({ workflow: "nightly-pr-test-npu" });
  assert.equal(prTest.count, 2);
  assert.match(prTest.filterLabel, /PR Test \(nightly-pr-test-npu\)/);
  const p2 = prRowHtml(prTest.html, "R22222222");
  assert.match(p2, /Exposed other\/repo#7/);
  assert.match(p2, /Fix #131/);
  assert.doesNotMatch(p2, /#150/);
  assert.equal((p2.match(/workflow-badge--pr/g) || []).length, 2);
  assert.ok(!prTest.html.includes('data-problem-id="R11111111"'));
  const p4 = prRowHtml(prTest.html, "R44444444");
  assert.match(p4, /Cause #153/);

  const unknown = card({ workflow: "unknown" });
  assert.equal(unknown.count, 1);
  assert.match(unknown.filterLabel, /workflow unknown/);
  assert.match(unknown.html, /Showing PRs whose workflow the report does not identify \(2 PRs\)/);
  const u3 = prRowHtml(unknown.html, "R33333333");
  assert.equal((u3.match(/workflow-badge--unknown/g) || []).length, 2);
  assert.ok(!unknown.html.includes('data-problem-id="R11111111"'));
  assert.ok(!unknown.html.includes('data-problem-id="R44444444"'));

  // The kind filter combines with the workflow filter on the filtered PR list.
  const causeNightly = card({ workflow: "nightly-test-npu", group: "cause" });
  assert.equal(causeNightly.count, 3); // R1 cause #123, R2 cause #150, R4 cause #153
  const fixNightly = card({ workflow: "nightly-test-npu", group: "fix" });
  assert.equal(fixNightly.count, 1);
  assert.match(fixNightly.html, /R11111111/);
  assert.match(fixNightly.html, /Fix\? #130/);
  const mergedPr = card({ workflow: "nightly-pr-test-npu", group: "fixed" });
  assert.equal(mergedPr.count, 1);
  assert.match(mergedPr.html, /R22222222/);
  assert.match(mergedPr.html, /Fix #131/);
  assert.doesNotMatch(mergedPr.html, /R11111111|R44444444/);
  const fixUnknown = card({ workflow: "unknown", group: "fix" });
  assert.equal(fixUnknown.count, 0);
  assert.match(fixUnknown.html, /No PRs match the current filters\./);

  // Reports whose PRs all lack workflow stay visible under All / Workflow
  // unknown and tell the truth when a specific workflow is selected.
  const noWorkflow = renderPrCardBody(richReport(), {
    date: "2026-12-28",
    group: "all",
    hardware: "all",
    workflow: "nightly-test-npu",
  });
  assert.equal(noWorkflow.count, 0);
  assert.equal(noWorkflow.hasPrs, true);
  assert.match(noWorkflow.html, /No PRs match the current filters\./);
  assert.match(noWorkflow.html, /Workflow info is pending\/unknown for 5 PRs/);
  const allUnknown = renderPrCardBody(richReport(), {
    date: "2026-12-28",
    group: "all",
    hardware: "all",
    workflow: "unknown",
  });
  assert.equal(allUnknown.count, 3);
  assert.match(allUnknown.html, /Showing PRs whose workflow the report does not identify \(5 PRs\)/);
  assert.equal((allUnknown.html.match(/workflow-badge--unknown/g) || []).length, 5);

  // Every PR known -> the unknown filter says so instead of blaming filters.
  const knownOnly = normalizeReport(
    {
      ...workflowRaw(),
      prs: workflowRaw().prs.filter((pr) => ![151, 152].includes(pr.number)),
    },
    "2026-12-28",
  );
  const noUnknown = renderPrCardBody(knownOnly, {
    date: "2026-12-28",
    group: "all",
    hardware: "all",
    workflow: "unknown",
  });
  assert.equal(noUnknown.count, 0);
  assert.match(noUnknown.html, /No PRs match the current filters\./);
  assert.match(noUnknown.html, /Every PR in this report names a known workflow\./);
  assert.match(noUnknown.filterLabel, /workflow unknown/);
});

test("PR filter labels follow workflow plus kind and hardware", () => {
  assert.equal(
    prFilterLabel("2026-12-27", "all", "all"),
    "2026-12-27 · Asia/Shanghai (UTC+8) · all PRs · all hardware",
  );
  assert.equal(
    prFilterLabel("2026-12-27", "all", "all", "all"),
    "2026-12-27 · Asia/Shanghai (UTC+8) · all workflows · all PRs · all hardware",
  );
  assert.equal(
    prFilterLabel("2026-12-27", "cause", "a3", "nightly-test-npu"),
    "2026-12-27 · Asia/Shanghai (UTC+8) · Nightly Test (nightly-test-npu) · cause / exposed · A3",
  );
  assert.equal(
    prFilterLabel("", "fix", "all", "nightly-pr-test-npu"),
    "PR Test (nightly-pr-test-npu) · fix / fix? · all hardware",
  );
  assert.equal(
    prFilterLabel("2026-12-27", "all", "all", "unknown"),
    "2026-12-27 · Asia/Shanghai (UTC+8) · workflow unknown · all PRs · all hardware",
  );
  assert.equal(
    prFilterLabel("bad", "nope", "all", "bogus"),
    "all workflows · all PRs · all hardware",
  );
});

test("issue comments normalize author/url/body, drop empties and toggle with showComments", () => {
  const raw = richRaw();
  raw.issue_comments = [
    {
      author: "maintainer",
      url: "https://github.com/li159362/ascend-sglang-ci-bot/issues/2#issuecomment-1",
      body: "First **comment**.",
    },
    {
      author: "reviewer",
      url: "javascript:alert(1)",
      body: "<script>bad</script>",
    },
    {},
    null,
    { body: "   " },
    { author: "", url: "", body: "Body-only comment." },
  ];
  const report = normalizeReport(raw, "2026-12-28");
  assert.equal(report.issue_comments.length, 3);
  assert.deepEqual(report.issue_comments[0], {
    author: "maintainer",
    url: "https://github.com/li159362/ascend-sglang-ci-bot/issues/2#issuecomment-1",
    body: "First **comment**.",
  });
  assert.equal(report.issue_comments[1].url, "javascript:alert(1)");
  assert.equal(report.issue_comments[2].body, "Body-only comment.");

  const shown = renderReportBody(report);
  assert.match(shown, /Issue comments <span class="text-muted fw-normal">\(3\)<\/span>/);
  assert.equal((shown.match(/class="report-comment card/g) || []).length, 3);
  assert.match(shown, /First <strong>comment<\/strong>\./);
  assert.match(shown, /Body-only comment\./);
  assert.equal((shown.match(/view comment/g) || []).length, 1);
  assert.match(shown, /&lt;script&gt;bad&lt;\/script&gt;/);
  assert.ok(!shown.includes("<script>bad</script>"));
  assert.ok(!/href="javascript:/i.test(shown));
  // Toggle off hides every fetched comment (the controller's toggle button
  // passes showComments=false; no comments are invented either way).
  const hidden = renderReportBody(report, { showComments: false });
  assert.doesNotMatch(hidden, /Issue comments/);
  assert.doesNotMatch(hidden, /First <strong>comment<\/strong>/);
  assert.doesNotMatch(hidden, /Body-only comment/);
  assert.equal((hidden.match(/class="report-comment card/g) || []).length, 0);
  // A report with no comments keeps no comments section at all.
  assert.doesNotMatch(renderReportBody(emptyReport()), /Issue comments/);
});
