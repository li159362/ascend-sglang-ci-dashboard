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
- **NPU pipelines only.** The NPU dashboard shows NPU CI pipelines (`npu_nightly`, `npu_nightly_pr`, `npu_image`); NVIDIA pipelines are not lines of the NPU dashboard. An NVIDIA comparison may only appear as a separate comparison module where the corresponding AMD page has one and the user has confirmed it.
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
