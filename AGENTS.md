# Project Instructions

This workspace is the Ascend SGLang CI dashboard project.

Before starting any work, read:

```text
HANDOFF.md
NEXT_SESSION_PROMPT.md
```

## UI / feature standard (user directive, 2026-12-24)

The NPU dashboard **fully mirrors the AMD SGLang CI dashboard** (https://rocm.github.io/sglang-ci/):

- **Functionality, display, layout, sections, controls, interactions and visual style all benchmark the corresponding AMD page.** Do not invent a custom dashboard design or extra sections. When AMD has a counterpart, copy its structure and behavior as closely as possible.
- **Only the data and pipelines are NPU.** Use the NPU data already collected/stored by this project; do not fabricate NPU values.
- **NPU pipelines only.** The NPU dashboard shows NPU CI pipelines (`npu_nightly`, `npu_nightly_pr`, `npu_image`). NVIDIA pipelines and NVIDIA comparison lines are removed from the NPU dashboard (user confirmed 2026-12-24); do not add them back unless the user explicitly re-adds them.
- `benchmark-dashboard` (https://rocm.github.io/sglang-ci/benchmark-dashboard/) is a reference example of AMD's layout/presentation. Match the corresponding AMD page for the page being built; do not mix one AMD page's content into another page.
- Do not "improvise" a design when the user asks to align with AMD; inspect the live AMD page and copy its structure/style.

This standard supersedes older UI/scope decisions (including earlier custom line-health cards and NVIDIA comparison lines) where they conflict.

## Project rules

- Do not redo the AMD dashboard research unless the user asks.
- Treat `HANDOFF.md` as the current state and decisions; the UI/feature standard above takes precedence where it conflicts.
- Keep the scope on upstream `sgl-project/sglang` NPU CI; do not include the `Ascend/sglang` fork.
- Do not add verification columns, tables, or links to the feature checklist.
- Use the existing project terminology and decisions from `HANDOFF.md`.
- Before changing implementation scope, check HANDOFF.md and ask only if a new decision is genuinely required.

## 2026-12-25 addendum (user chose Option A)

- The user asked for the frontend to **fully mirror AMD** and chose **A**: structure, layout, modules, controls, interactions and visual style must match the corresponding AMD page 1:1. Use NPU data only.
- Where NPU has no data, keep AMD's slot/position and render an honest empty/pending state (never a fake 0). Business-pending inputs (P-01..P-08) stay pending until answered.
- AMD-only modules that NPU does not collect are kept as AMD-style empty placeholders by default (including the Nightly AI report areas), with no fabricated content. If the user explicitly asks to omit one, remove its placeholder.
- Do not add NVIDIA pipelines or NVIDIA comparison lines. Real PR/commit text and Coverage NVIDIA test-comparison tables are allowed.
- Full plan/acceptance: `docs/plans/2026-12-25-amd-full-parity.md`.

## 2026-12-26 addendum — content parity (user directive)

- **The dashboard content must stay consistent with the AMD dashboard, not just the shell/visual style.** This includes modules, sections, columns, rows, cells, labels, badges, counts, detail views, empty/pending states, data semantics and interaction behavior for the corresponding AMD page.
- When AMD has a module/section/cell (e.g. Day-0's Submodel × Quant × GPU coverage matrix with recipe badges and per-cell CI/test counts), replicate its content structure and data semantics; **do not simplify, omit or replace it with a different structure** just because NPU implementation is easier.
- When AMD changes its content, re-audit the NPU counterpart and update it to match.
- NPU-only differences are allowed only for data/pipelines/hardware naming (e.g. A3/A5 instead of MI30x/MI35x) and honest pending/empty states where NPU data or business confirmation is missing (never fake values). Do not add NVIDIA pipelines.
- If an AMD content element cannot yet be filled, keep its slot and render an explicit pending/empty state with a documented reason; do not substitute a custom module.
- Day-0 matrix status (2026-12-26, P-11 implemented cca5bda/cb06699): per user P-11 exception, the matrix is now **model/submodel + A2/A3/A5 hardware** with recipe metadata, required, CI status/dedicated/shared jobs and tests — not AMD Submodel × Quant × GPU; quant/strategy/nodes are metadata only. This is the approved NPU-specific exception, not an open gap. Do not force quant-cell matching unless the user changes P-11/P-09.

## 2026-12-26 addendum — Day-0 required matching (user temporary rule, P-11)

- User 2026-12-26 (business confirmation not yet available): Day-0 required cells are **temporarily** matched at **model/submodel + hardware** granularity, not AMD's quant cell granularity. Recorded as pending item **P-11** in `昇腾SGLang-CI看板-需业务确认事项.xlsx` (待业务确认 sheet); formal business confirmation remains P-09.
- Current rule: required = model/submodel + hardware when the matched recipe has that hardware; current 13 provisional models effectively A3/A5; **A2 is not excluded** (hardware scope A2/A3/A5; current 13 have no A2 recipe cells). Multiple quant/strategy/nodes cells for the same model+hardware collapse into one required unit; quant/strategy/nodes stay as recipe metadata.
- Unverified cells count (flag `verified=false`); models with no recipe are allowed (`No recipe`); recipes with dynamic cells or no static cells are excluded.
- This is a deliberate **NPU-specific exception** to the AMD `Submodel × Quant × GPU` matching rule in the 2026-12-26 content-parity addendum: keep AMD-style layout/fields, but Day-0 required/CI matching uses model + hardware; do not force quant-cell matching where NPU CI lacks specs. Record such deviations explicitly.
- Multi-node jobs must carry a hardware attribution (currently Nightly reports `hardware=null` for multi-node jobs because they run on a CPU controller; current multi-node workflow passes `image_a3`, so attribute them to A3; otherwise show unknown and do not count). Dedicated model jobs decide pass/fail; shared jobs count coverage only; models without dedicated jobs show `shared_only`.
