import test from "node:test";
import assert from "node:assert/strict";

import {
  causeFixBadges,
  causeFixFootnote,
  causeFixPrs,
  escapeHtml,
  filterModelsByRecipeImage,
  imageFilterNote,
  jobCauseFixCells,
  modelCauseFixHtml,
  modelRecipeImageKeys,
  prBadgeHtml,
  problemBadgeHtml,
  recipeImageKey,
  recipeImageOptions,
  safeUrl,
} from "../../web/static/js/day0-render.js";

/* --- fixtures -------------------------------------------------------------- */

const A3_TAG = "quay.io/ascend/sglang:main-cann9.2.0-a3";
const A5_TAG = "swr.cn-southwest-2.myhuaweicloud.com/base_image/dockerhub/lmsysorg/sglang:cann9.2.0-950-B060";

function model(key, name, images = {}) {
  return {
    key,
    name,
    recipe: {
      status: "matched",
      image: {
        a3: images.a3 || { value: null, source: "unknown", status: "missing", note: "recipe 未声明" },
        a5: images.a5 || { value: null, source: "unknown", status: "missing", note: "recipe 未声明" },
      },
    },
  };
}

function pr(number, extra = {}) {
  return {
    number,
    repo: "sgl-project/sglang",
    title: `PR ${number}`,
    url: `https://github.com/sgl-project/sglang/pull/${number}`,
    kind: "cause",
    author: "alice",
    state: "merged",
    problem_id: "R1",
    ...extra,
  };
}

function problem(id, extra = {}) {
  return {
    id,
    title: `Problem ${id}`,
    status: "new",
    confidence: "LOW",
    report_dates: ["2026-12-24"],
    report_url: "https://github.com/li159362/ascend-sglang-ci-bot/issues/9",
    mapped_by: ["job_id"],
    job_ids: ["5"],
    test_files: [],
    cause_prs: [],
    fix_prs: [],
    ...extra,
  };
}

function item(number, extra = {}) {
  return {
    number,
    title: `PR ${number}`,
    repo: "sgl-project/sglang",
    url: `https://github.com/sgl-project/sglang/pull/${number}`,
    kind: "cause",
    author: "alice",
    state: "merged",
    problem_id: "R1",
    confidence: "LOW",
    ...extra,
  };
}

/* --- recipe image selector -------------------------------------------------- */

test("recipe image helpers build keys and options from recipe metadata", () => {
  assert.equal(recipeImageKey("A3", A3_TAG), `a3:${A3_TAG}`);
  assert.equal(recipeImageKey("a5", A5_TAG), `a5:${A5_TAG}`);
  const m1 = model("m1", "Model One", { a3: { value: A3_TAG }, a5: { value: A5_TAG } });
  const m2 = model("m2", "Model Two", { a3: { value: A3_TAG } });
  const m3 = model("m3", "Model Three");
  assert.deepEqual(modelRecipeImageKeys(m1), [`a3:${A3_TAG}`, `a5:${A5_TAG}`]);
  assert.deepEqual(modelRecipeImageKeys(m2), [`a3:${A3_TAG}`]);
  assert.deepEqual(modelRecipeImageKeys(m3), []);
  assert.deepEqual(modelRecipeImageKeys(null), []);

  // Payload `ci.images` is preferred and keeps its labels/models.
  const doc = {
    ci: {
      source: "recipe",
      selector_mode: "recipe_image_model_filter",
      images: [
        { key: `a3:${A3_TAG}`, hardware: "a3", tag: A3_TAG, label: "A3 · custom label", models: ["m1", "m2"] },
        { key: `a5:${A5_TAG}`, hardware: "a5", tag: A5_TAG, label: "", models: ["m1"] },
      ],
      pending: false,
      note: "note",
    },
    models: [m1, m2, m3],
  };
  const options = recipeImageOptions(doc);
  assert.equal(options.pending, false);
  assert.equal(options.source, "recipe");
  assert.equal(options.selectorMode, "recipe_image_model_filter");
  assert.deepEqual(options.images.map((o) => [o.key, o.label, o.models]), [
    [`a3:${A3_TAG}`, "A3 · custom label", ["m1", "m2"]],
    [`a5:${A5_TAG}`, `A5 · ${A5_TAG}`, ["m1"]],
  ]);

  // Older payloads without ci.images derive the same keyed options from models.
  const derived = recipeImageOptions({ models: [m1, m2, m3] });
  assert.deepEqual(derived.images.map((o) => [o.key, o.label, o.models]), [
    [`a3:${A3_TAG}`, `A3 · ${A3_TAG}`, ["m1", "m2"]],
    [`a5:${A5_TAG}`, `A5 · ${A5_TAG}`, ["m1"]],
  ]);

  // No recipe images -> honest pending, never an invented image.
  for (const doc of [{}, { models: [m3] }, { ci: { images: [] }, models: [m3] }, null]) {
    const empty = recipeImageOptions(doc);
    assert.equal(empty.pending, true);
    assert.deepEqual(empty.images, []);
  }
});

test("filterModelsByRecipeImage filters only models declaring the selected image", () => {
  const m1 = model("m1", "Model One", { a3: { value: A3_TAG }, a5: { value: A5_TAG } });
  const m2 = model("m2", "Model Two", { a3: { value: A3_TAG } });
  const m3 = model("m3", "Model Three");
  const list = [m1, m2, m3, null, "bad"];
  assert.deepEqual(filterModelsByRecipeImage(list, "").map((m) => m.key), ["m1", "m2", "m3"]);
  assert.deepEqual(filterModelsByRecipeImage(list, `a3:${A3_TAG}`).map((m) => m.key), ["m1", "m2"]);
  assert.deepEqual(filterModelsByRecipeImage(list, `a5:${A5_TAG}`).map((m) => m.key), ["m1"]);
  assert.deepEqual(filterModelsByRecipeImage(list, "a3:missing"), []);
  assert.deepEqual(filterModelsByRecipeImage(null, ""), []);
});

test("imageFilterNote explains the recipe-image (not CI-image) filter semantics", () => {
  const m1 = model("m1", "Model One", { a3: { value: A3_TAG } });
  const m2 = model("m2", "Model Two");
  const doc = {
    ci: {
      images: [{ key: `a3:${A3_TAG}`, hardware: "a3", tag: A3_TAG, label: `A3 · ${A3_TAG}`, models: ["m1"] }],
    },
    models: [m1, m2],
  };
  const all = imageFilterNote(doc, "");
  assert.match(all, /1 recipe image option from cookbook metadata \(2 models\)/);
  assert.match(all, /CI image mapping unavailable, so the selector filters model rows only/);
  const selected = imageFilterNote(doc, `a3:${A3_TAG}`);
  assert.match(selected, /Filtering models declaring recipe image A3/);
  assert.match(selected, /\(1 of 2\)/);
  assert.match(selected, /CI results, statuses and summary are not filtered because CI jobs carry no image metadata/);
  assert.match(imageFilterNote(doc, "stale"), /not in this snapshot; showing all models/);
  assert.match(imageFilterNote({ models: [model("x", "X")] }, ""), /Recipe image metadata unavailable/);
});

/* --- Cause/Fix badges and cells --------------------------------------------- */

test("prBadgeHtml / causeFixBadges: cause/exposed/fix/fix-candidate, closed fixes hidden, safe escaping", () => {
  const cause = pr(9002, { kind: "cause", title: "cause <script>", confidence: "LOW" });
  const exposed = pr(9004, { kind: "exposed", title: "exposed" });
  const fix = pr(9001, { kind: "fix", state: "open" });
  const closedFix = pr(9003, { kind: "fix", state: "closed" });
  const candidate = pr(9005, { kind: "fix_candidate", state: "open" });
  const causeHtml = causeFixBadges([cause, exposed, fix, closedFix, candidate], "cause");
  assert.match(causeHtml, /pr-badge cause[^>]*>Cause #9002</);
  assert.match(causeHtml, /pr-badge cause[^>]*>Exposed #9004</);
  assert.match(causeHtml, /problem R1/);
  assert.doesNotMatch(causeHtml, /#9001|#9003|#9005/);
  assert.doesNotMatch(causeHtml, /<script>/);
  assert.match(causeHtml, /&lt;script&gt;/);
  // Cause badges are inside the title attribute (escaped), never raw HTML.
  assert.doesNotMatch(causeHtml, /title="[^"]*<script>/);

  const fixHtml = causeFixBadges([cause, fix, closedFix, candidate], "fix");
  assert.match(fixHtml, /pr-badge fix[^>]*>Fix #9001</);
  assert.match(fixHtml, /pr-badge fix-candidate[^>]*>Fix\? #9005</);
  assert.doesNotMatch(fixHtml, /#9002|#9003/);
  assert.equal(causeFixBadges([], "fix"), "");
  assert.equal(causeFixBadges(null, "cause"), "");

  // Only http(s) URLs become links; unsafe URLs stay plain text.
  const unsafe = causeFixBadges([pr(1, { url: "javascript:alert(1)" })], "cause");
  assert.match(unsafe, /<span class="badge pr-badge cause"/);
  assert.doesNotMatch(unsafe, /href=/);
  assert.equal(safeUrl("javascript:alert(1)"), "");
  assert.equal(escapeHtml("<b>"), "&lt;b&gt;");
});

test("causeFixPrs dedupes across problems and keeps cause/fix separated", () => {
  const problems = [
    problem("R1", {
      cause_prs: [item(9002, { kind: "cause" }), item(9002, { kind: "cause" })],
      fix_prs: [item(9001, { kind: "fix", state: "open" })],
    }),
    problem("R2", {
      cause_prs: [item(9002, { kind: "cause", problem_id: "R2" }), item(9006, { kind: "exposed", problem_id: "R2" })],
      fix_prs: [item(9001, { kind: "fix", state: "open", problem_id: "R2" }), item(9007, { kind: "fix_candidate", state: "open", problem_id: "R2" })],
    }),
  ];
  const { cause, fix } = causeFixPrs(problems);
  assert.deepEqual(cause.map((p) => p.number), [9002, 9006]);
  assert.deepEqual(fix.map((p) => p.number), [9001, 9007]);
  assert.equal(cause[0].problem_id, "R1");
  assert.equal(cause[1].problem_id, "R2");
  assert.deepEqual(causeFixPrs(null), { cause: [], fix: [] });
});

test("problemBadgeHtml links the report and exposes mapping evidence", () => {
  const html = problemBadgeHtml(
    problem("R78b74b3a", {
      title: "kimi_k3 prefill failed",
      mapped_by: ["job_id", "test_file"],
      job_ids: ["162134269286"],
      test_files: ["test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1_prefill.py"],
    })
  );
  assert.match(html, /<a class="badge bg-dark/);
  assert.match(html, /href="https:\/\/github.com\/li159362\/ascend-sglang-ci-bot\/issues\/9"/);
  assert.match(html, />R78b74b3a</);
  assert.match(html, /kimi_k3 prefill failed/);
  assert.match(html, /mapped by: job_id, test_file/);
  assert.match(html, /job ids: 162134269286/);
  assert.doesNotMatch(html, /<script>/);
  assert.match(problemBadgeHtml(problem("R2", { report_url: "javascript:x" })), /<span class="badge bg-dark"/);
  assert.equal(problemBadgeHtml(null), "");
});

test("modelCauseFixHtml shows direct failing-job badges, test-file fallback and honest empty/pending", () => {
  const failingJob = { job_id: 5, scope: "model", verdict: "failing", cause_fix: null };
  const passingJob = { job_id: 6, scope: "model", verdict: "passing", cause_fix: null };
  const base = model("m1", "Model One");
  base.ci = { jobs: [failingJob, passingJob] };

  // Unavailable source -> explicit pending sentence.
  base.cause_fix = {
    available: false,
    pending: true,
    note: "CI Monitor AI report source unavailable; Cause/Fix pending.",
    problems: [],
  };
  assert.match(modelCauseFixHtml(base), /Cause\/Fix pending/);
  assert.doesNotMatch(modelCauseFixHtml(base), /pr-badge/);

  // Available but unmapped -> explicit no-mapping sentence (never a fake badge).
  base.cause_fix = {
    available: true,
    pending: false,
    note: "No CI Monitor report problem maps to this model's CI jobs (job id/case) or registered NPU tests (reports: 2026-12-24).",
    problems: [],
  };
  assert.match(modelCauseFixHtml(base), /Cause\/Fix: no CI Monitor mapping/);
  assert.match(modelCauseFixHtml(base), /No CI Monitor report problem maps/);

  // Direct failing-job mapping: cause + open fix badges; closed fix hidden.
  const p1 = problem("Rtest0001", {
    cause_prs: [item(9002, { kind: "cause", state: "merged" })],
    fix_prs: [item(9001, { kind: "fix", state: "open" }), item(9003, { kind: "fix", state: "closed" })],
  });
  failingJob.cause_fix = { problems: [p1], cause_prs: p1.cause_prs, fix_prs: p1.fix_prs };
  base.cause_fix = {
    available: true,
    pending: false,
    problems: [p1, problem("Rtest0002", { mapped_by: ["test_file"] })],
    cause_prs: p1.cause_prs,
    fix_prs: p1.fix_prs,
  };
  const direct = modelCauseFixHtml(base);
  assert.match(direct, /pr-badge cause[^>]*>Cause #9002</);
  assert.match(direct, /pr-badge fix[^>]*>Fix #9001</);
  assert.doesNotMatch(direct, /#9003/);

  // Test-file fallback: no direct failing-job mapping, model-level problem.
  failingJob.cause_fix = null;
  const testProblem = problem("Rtest0002", {
    mapped_by: ["test_file"],
    job_ids: [],
    test_files: ["test/registered/npu/accuracy/deepseek_v4_flash/test_npu_deepseek_v4_flash_sample.py"],
    cause_prs: [item(9010, { kind: "cause", problem_id: "Rtest0002" })],
    fix_prs: [],
  });
  base.cause_fix = {
    available: true,
    pending: false,
    problems: [testProblem],
    cause_prs: testProblem.cause_prs,
    fix_prs: [],
  };
  const fallback = modelCauseFixHtml(base);
  assert.match(fallback, /pr-badge cause[^>]*>Cause #9010</);
  assert.doesNotMatch(fallback, /pr-badge fix/);

  // Mapped problem without any PR: problem badge + explicit empty sentence.
  base.cause_fix = { available: true, pending: false, problems: [problem("Rtest0003")] };
  const noPr = modelCauseFixHtml(base);
  assert.match(noPr, />Rtest0003</);
  assert.match(noPr, /No cause or fix PR named yet/);

  // An older payload without a cause_fix block is honest pending, not "none".
  base.ci = { jobs: [failingJob, passingJob] };
  base.cause_fix = undefined;
  assert.match(modelCauseFixHtml(base), /Cause\/Fix pending/);

  // A non-failing model never shows Cause/Fix badges, even if mapped.
  base.ci = { jobs: [passingJob] };
  base.cause_fix = { available: true, pending: false, problems: [p1] };
  assert.equal(modelCauseFixHtml(base), "");
});

test("jobCauseFixCells returns direct mappings, explains missing entries, and leaves non-failing rows empty", () => {
  const modelBlock = {
    available: true,
    pending: false,
    problems: [problem("Rtest0002", { mapped_by: ["test_file"], job_ids: [], test_files: ["t.py"] })],
  };
  const modelDoc = { key: "m1", ci: { jobs: [] }, cause_fix: modelBlock };

  // Passing job / shared job: empty cells.
  assert.deepEqual(jobCauseFixCells({ job_id: 1, scope: "model", verdict: "passing" }, modelDoc), { cause: "", fix: "" });
  assert.deepEqual(jobCauseFixCells({ job_id: 2, scope: "shared", verdict: "failing" }, modelDoc), { cause: "", fix: "" });

  // Failing dedicated job with a direct report entry.
  const directJob = {
    job_id: 5,
    scope: "model",
    verdict: "failing",
    cause_fix: {
      problems: [
        problem("Rtest0001", {
          cause_prs: [item(9002, { kind: "cause" })],
          fix_prs: [item(9001, { kind: "fix", state: "open" }), item(9003, { kind: "fix", state: "closed" })],
        }),
      ],
    },
  };
  const direct = jobCauseFixCells(directJob, modelDoc);
  assert.match(direct.cause, /Cause #9002/);
  assert.match(direct.cause, />Rtest0001</); // cluster/problem link
  assert.match(direct.cause, /issues\/9/); // report link
  assert.match(direct.fix, /Fix #9001/);
  assert.doesNotMatch(direct.fix, /#9003/);
  assert.doesNotMatch(direct.cause, /Cause\/Fix pending/);

  // Entry with a problem but no cause/fix PR: dash with an explicit tooltip.
  const noPrJob = {
    job_id: 7,
    scope: "model",
    verdict: "failing",
    cause_fix: { problems: [problem("Rtest0009")] },
  };
  const noPr = jobCauseFixCells(noPrJob, modelDoc);
  assert.match(noPr.cause, /Problem Rtest0009 in the CI Monitor report — no cause PR identified/);
  assert.match(noPr.fix, /Problem Rtest0009 in the CI Monitor report — no fix PR identified/);
  assert.doesNotMatch(noPr.cause, /pr-badge/);

  // No direct report entry: explain the job id and mention the model-level
  // test-file mapping when one exists.
  const missingJob = { job_id: 42, scope: "model", verdict: "failing", cause_fix: null };
  const missing = jobCauseFixCells(missingJob, modelDoc);
  assert.match(missing.cause, /No CI Monitor report entry for job 42/);
  assert.match(missing.cause, /Rtest0002 matched by registered test file/);
  assert.equal(missing.cause, missing.fix);

  // No model-level mapping either.
  const missingPlain = jobCauseFixCells(missingJob, { cause_fix: { available: true, problems: [] } });
  assert.match(missingPlain.cause, /No CI Monitor report entry for job 42/);
  assert.doesNotMatch(missingPlain.cause, /registered test file/);

  // Pending/unavailable source: pending tooltip, never a fake badge.
  const pending = jobCauseFixCells(missingJob, { cause_fix: { available: false, pending: true, problems: [] } });
  assert.match(pending.cause, /No CI Monitor AI report is published yet; Cause\/Fix stays pending/);
  assert.match(pending.cause, /&mdash;|\u2014/);
});

test("causeFixFootnote describes real report dates, mapping rules and empty state", () => {
  const available = causeFixFootnote({
    cause_fix: {
      available: true,
      reports: [{ date: "2026-12-29" }, { date: "2026-12-28" }],
      problems_total: 3,
      problems_mapped: 2,
      problems_unmapped: 1,
    },
  });
  assert.match(available, /CI Monitor AI report/);
  assert.match(available, /\(2026-12-29, 2026-12-28\)/);
  assert.match(available, /exact only: GitHub job id, a model multi-node case in the report job name, or an exact registered NPU test file path/);
  assert.match(available, /2 of 3 reported problems mapped to models, 1 unmapped/);
  assert.match(available, /not a verified bisect/);
  assert.match(available, /closed fix PRs are hidden/);
  const empty = causeFixFootnote({ cause_fix: { available: false, pending: true } });
  assert.match(empty, /no CI Monitor AI report is published yet/);
  assert.match(empty, /never an invented PR|no PR or problem is invented/);
});
