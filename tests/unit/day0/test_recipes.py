"""Recipe parser tests: real recipes, static-only extraction, limitations."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from collector.day0.recipes import (
    build_catalog,
    derive_npu_cells,
    derive_required_cells,
    parse_recipe_file,
    parse_recipe_text,
)
from tests.unit.day0.support import (
    DEEPSEEK_CELL_KEYS,
    DEEPSEEK_PATH,
    FIXTURE_COMMIT,
    FIXTURE_CONFIGS,
    GLM_PATH,
    QWEN3_PATH,
    REAL_RECIPE_ROOT,
)


def _fixture_catalog() -> dict:
    return build_catalog(FIXTURE_CONFIGS, commit=FIXTURE_COMMIT)


def _entry(catalog: dict, path: str) -> dict:
    return next(entry for entry in catalog["recipes"] if entry["path"] == path)


# ---------------------------------------------------------------------------
# Real recipes (three copied from docs/src/snippets/configs at fixture commit)
# ---------------------------------------------------------------------------


def test_deepseek_v41_real_recipe_cells_images_and_limitations():
    catalog = _fixture_catalog()
    entry = _entry(catalog, DEEPSEEK_PATH)

    assert entry["kind"] == "recipe"
    assert entry["parse_status"] == "ok"
    assert entry["shape"] == "literal"
    assert entry["model_name"] == "DeepSeek-V4.1"
    assert entry["supported_hardware"] == [
        "h200",
        "b200",
        "b300",
        "gb300",
        "vera-rubin",
        "mi355x",
        "rtxpro6000",
        "a3",
        "a5",
    ]
    assert entry["supported_hardware_status"] == "declared"
    assert len(entry["cells"]) == 36
    assert len(entry["npu_cells"]) == 4
    assert {cell["key"] for cell in entry["npu_cells"]} == DEEPSEEK_CELL_KEYS
    assert all(cell["verified"] is True for cell in entry["npu_cells"])
    assert all(cell["verification_status"] == "verified" for cell in entry["npu_cells"])
    # The four A3/A5 cells are all present, but the recipe declares no NPU image.
    assert entry["docker_images"] == {}
    for hw in ("a3", "a5"):
        image = entry["npu_images"][hw]
        assert image == {
            "value": None,
            "source": "unknown",
            "status": "missing",
            "note": "recipe 未声明",
        }
    assert "ci_default" not in str(entry["npu_images"])
    # runModes is a function in this recipe: never guessed.
    assert entry["run_modes"] is None
    assert entry["run_modes_status"] == "dynamic"
    assert entry["limitations"] == ["dynamic_run_modes"]
    assert entry["cookbook_path"] == "deepseek-ai/deepseek-v4.1"
    assert entry["source_url"] == (
        "https://github.com/sgl-project/sglang/blob/"
        f"{FIXTURE_COMMIT}/{DEEPSEEK_PATH}"
    )
    # Static checkpoint/HF data: no explicit checkpoints, candidates from modelNames.
    assert entry["checkpoints"] == []
    assert entry["hf_links"] == []
    candidate_ids = {candidate["id"] for candidate in entry["checkpoint_candidates"]}
    assert "deepseek-ai/DeepSeek-V4.1-Flash" in candidate_ids
    assert "deepseek-ai/DeepSeek-V4.1-Flash-1214" in candidate_ids
    assert "Eco-Tech/DeepSeek-V4.1-Flash-1214-w4a8" in candidate_ids
    assert len(entry["checkpoint_candidates"]) == 5
    assert all(c["status"] == "unverified" for c in entry["checkpoint_candidates"])
    assert all(c["url"] is None for c in entry["checkpoint_candidates"])

    required = derive_required_cells(entry)
    assert len(required) == 4
    assert {cell["key"] for cell in required} == DEEPSEEK_CELL_KEYS
    assert [cell["key"] for cell in required] == [cell["key"] for cell in entry["npu_cells"]]


def test_glm51_ascend_real_recipe_cells_pd_mode_and_a3_image():
    catalog = _fixture_catalog()
    entry = _entry(catalog, GLM_PATH)

    assert entry["model_name"] == "GLM-5.1"
    assert entry["supported_hardware"] == ["a3"]
    assert entry["supported_hardware_status"] == "declared"
    assert len(entry["cells"]) == 3
    assert len(entry["npu_cells"]) == 3
    assert {cell["hw"] for cell in entry["npu_cells"]} == {"a3"}
    assert {cell["quant"] for cell in entry["npu_cells"]} == {"w4a8"}
    # pdMode is an extra match dimension carried into the required cell identity.
    pd_modes = {(cell["extra"] or {}).get("pdMode") for cell in entry["npu_cells"]}
    assert pd_modes == {"unified", "prefill", "decode"}
    assert all("pdMode=" in cell["key"] for cell in entry["npu_cells"])
    assert all(cell["verified"] is True for cell in entry["npu_cells"])
    assert entry["docker_images"] == {"a3": "quay.io/ascend/sglang:main-cann9.2.0-a3"}
    assert entry["npu_images"]["a3"] == {
        "value": "quay.io/ascend/sglang:main-cann9.2.0-a3",
        "source": "recipe",
        "status": "confirmed",
        "note": None,
    }
    assert entry["npu_images"]["a5"]["status"] == "missing"
    assert entry["npu_images"]["a5"]["source"] == "unknown"
    assert entry["npu_images"]["a5"]["note"] == "recipe 未声明"
    assert entry["run_modes"] is None
    assert entry["run_modes_status"] == "missing"
    assert entry["cookbook_path"] == "zai-org/glm-5.1"
    assert entry["limitations"] == []
    candidate_ids = {candidate["id"] for candidate in entry["checkpoint_candidates"]}
    assert "Eco-Tech/GLM-5.1-w4a8" in candidate_ids


def test_qwen3_ascend_real_recipe_excludes_a2_from_npu_cells():
    catalog = _fixture_catalog()
    entry = _entry(catalog, QWEN3_PATH)

    assert entry["model_name"] == "Qwen3 on Ascend"
    assert entry["supported_hardware"] == ["a3", "a2"]
    assert len(entry["cells"]) == 10
    assert len(entry["npu_cells"]) == 7
    assert {cell["hw"] for cell in entry["npu_cells"]} == {"a3"}
    a2_cells = [cell for cell in entry["cells"] if cell["hw"] == "a2"]
    assert len(a2_cells) == 3
    assert all(cell["hw"] not in ("a3", "a5") for cell in a2_cells)
    assert {cell["key"] for cell in derive_npu_cells(entry["cells"])} == {
        cell["key"] for cell in entry["npu_cells"]
    }
    assert all(cell["verified"] is True for cell in entry["npu_cells"])
    assert entry["docker_images"] == {}
    assert entry["npu_images"]["a3"]["note"] == "recipe 未声明"
    assert entry["run_modes"] == ["python"]
    assert entry["run_modes_status"] == "declared"
    assert entry["cookbook_path"] == "Qwen/Qwen3"
    assert entry["limitations"] == []
    assert entry["checkpoint_candidates"]


def test_fixture_catalog_stats_and_paths():
    catalog = _fixture_catalog()
    stats = catalog["stats"]
    assert stats["files_scanned"] == 3
    assert stats["files_parsed"] == 3
    assert stats["recipes_parsed"] == 3
    assert stats["recipe_configs"] == 3
    assert stats["benchmark_files"] == 0
    assert stats["index_files"] == 0
    assert stats["parse_failures"] == 0
    assert stats["recipes_with_npu_cells"] == 3
    assert stats["npu_cells"] == 14
    assert stats["npu_cells_verified"] == 14
    assert stats["npu_cells_unverified"] == 0
    assert stats["recipes_with_a3_cells"] == 3
    assert stats["recipes_with_a5_cells"] == 1
    assert stats["npu_recipes_with_a3_image"] == 1
    assert stats["npu_recipes_with_a5_image"] == 0
    assert stats["npu_recipes_missing_a3_image"] == 2
    assert stats["npu_recipes_missing_a5_image"] == 1
    assert stats["checkpoint_candidates"] == 15
    assert stats["recipes_with_checkpoint_candidates"] == 3
    assert stats["limitation_counts"] == {"dynamic_run_modes": 1}
    assert catalog["recipe_commit"] == FIXTURE_COMMIT
    assert catalog["repo"] == "sgl-project/sglang"
    assert catalog["recipe_root"] == "docs/src/snippets/configs"
    assert [entry["recipe_path"] for entry in catalog["recipes"]] == [
        "Qwen/qwen3-ascend.jsx",
        "deepseek-ai/deepseek-v4_1.jsx",
        "zai-org/glm-5.1-ascend.jsx",
    ]
    assert any(
        "No recipe in the current corpus declares an explicit checkpoints" in note
        for note in catalog["limitations"]
    )


def test_parse_recipe_file_accepts_explicit_root_and_no_root():
    by_root = parse_recipe_file(
        FIXTURE_CONFIGS / "deepseek-ai" / "deepseek-v4_1.jsx",
        recipe_root=FIXTURE_CONFIGS,
        commit=FIXTURE_COMMIT,
    )
    assert by_root["recipe_path"] == "deepseek-ai/deepseek-v4_1.jsx"
    assert by_root["path"] == "docs/src/snippets/configs/deepseek-ai/deepseek-v4_1.jsx"
    bare = parse_recipe_file(FIXTURE_CONFIGS / "Qwen" / "qwen3-ascend.jsx")
    assert bare["recipe_path"].endswith("qwen3-ascend.jsx")
    assert bare["npu_cells"]


# ---------------------------------------------------------------------------
# Real 240-file corpus (requires the prepared local sglang cache)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not REAL_RECIPE_ROOT.is_dir(),
    reason="local sglang recipe cache is not present (data/cache/sglang)",
)
def test_real_corpus_240_recipes_parse_with_expected_npu_coverage_stats():
    catalog = build_catalog(REAL_RECIPE_ROOT, commit="85f2e2f5552ac1785e808153ae9009f10fe47f7c")
    stats = catalog["stats"]
    assert stats["files_scanned"] == 240
    assert stats["files_parsed"] == 240
    assert stats["recipes_parsed"] == 240
    assert stats["recipe_configs"] == 185
    assert stats["benchmark_files"] == 54
    assert stats["index_files"] == 1
    assert stats["other_files"] == 0
    assert stats["parse_failures"] == 0
    assert stats["recipes_with_npu_cells"] == 14
    assert stats["npu_cells"] == 40
    assert stats["npu_cells_verified"] == 36
    assert stats["npu_cells_unverified"] == 4
    assert stats["npu_cells_verification_unknown"] == 0
    assert stats["recipes_with_a3_cells"] == 14
    assert stats["recipes_with_a5_cells"] == 7
    assert stats["npu_recipes_with_a3_image"] == 11
    assert stats["npu_recipes_with_a5_image"] == 2
    assert stats["npu_recipes_missing_a3_image"] == 3
    assert stats["npu_recipes_missing_a5_image"] == 5
    assert stats["npu_hardware_without_static_cells"] == 6
    assert stats["npu_benchmark_matches"] == 6
    assert stats["recipes_with_checkpoint_candidates"] == 87
    assert stats["checkpoint_candidates"] == 219
    assert stats["recipes_with_explicit_checkpoints"] == 0
    assert stats["recipes_with_hf_links"] == 0
    assert stats["limitation_counts"]["dynamic_supported_hardware"] == 66
    assert stats["limitation_counts"]["dynamic_cells"] == 4
    assert all(entry["parse_status"] in ("ok", "partial") for entry in catalog["recipes"])
    deepseek = next(
        entry for entry in catalog["recipes"] if entry["path"].endswith("deepseek-v4_1.jsx")
    )
    assert len(deepseek["npu_cells"]) == 4
    assert deepseek["npu_images"]["a3"]["note"] == "recipe 未声明"


# ---------------------------------------------------------------------------
# Static parser edge cases (no code execution)
# ---------------------------------------------------------------------------


def test_static_reader_handles_comments_strings_templates_regex_methods_and_getters():
    text = r'''
export const config = {
  modelName: "Demo",
  // cells: [{ match: { hw: "a2" } }]  <- comment must not become data
  note: `a } ${"b"} \`} template`,
  checker: (s) => /}/.test(s),
  get rules() {
    return { cells: [{ match: { hw: "a2" } }] };
  },
  method(s) {
    return "cells: [ { match: { hw: \"a2\" } } ]";
  },
  supportedHardware: ["a3", "a5"],
  cells: [
    // comment between cells
    { match: { hw: "a3", variant: "v1", quant: "fp8", strategy: "balanced", nodes: "single" }, verified: true },
    { match: { hw: "a5", quant: "w8a8" }, verified: false, verificationStatus: "in-progress" },
  ],
  dockerImages: { a3: "registry/a3:tag", a5: "registry/a5:tag", h200: "ignored" },
  github: { cookbookModel: "demo/demo" },
};
'''
    entry = parse_recipe_text(text, recipe_path="docs/src/snippets/configs/demo/demo.jsx")
    assert entry["parse_status"] == "ok"
    assert entry["model_name"] == "Demo"
    assert entry["supported_hardware"] == ["a3", "a5"]
    assert [cell["key"] for cell in entry["npu_cells"]] == [
        "hw=a3|nodes=single|quant=fp8|strategy=balanced|variant=v1",
        "hw=a5|quant=w8a8",
    ]
    assert entry["npu_cells"][0]["verified"] is True
    assert entry["npu_cells"][1]["verified"] is False
    assert entry["npu_cells"][1]["verification_status"] == "in-progress"
    # Getters/methods were skipped, not merged into cells/supportedHardware.
    assert len(entry["cells"]) == 2
    assert entry["docker_images"] == {"a3": "registry/a3:tag", "a5": "registry/a5:tag"}
    assert entry["npu_images"]["a3"]["source"] == "recipe"
    assert entry["cookbook_path"] == "demo/demo"
    assert entry["limitations"] == []


@pytest.mark.parametrize("shape", ["iife-return-variable", "iife-return-object"])
def test_iife_configs_are_read_without_execution(shape: str):
    if shape == "iife-return-variable":
        text = '''
export const config = (() => {
  globalThis.__must_not_execute = true;
  const cfg = {
    modelName: "IIFE Var",
    supportedHardware: ["a3"],
    cells: [{ match: { hw: "a3", quant: "fp8" }, verified: true }],
    dockerImages: { a3: "registry/iife:var" },
  };
  return cfg;
})();
'''
    else:
        text = '''
export const config = (() => {
  const helper = () => { throw new Error("must not execute"); };
  return {
    modelName: "IIFE Object",
    supportedHardware: ["a5"],
    cells: [{ match: { hw: "a5", quant: "bf16" }, verified: false }],
    dockerImages: { a5: "registry/iife:object" },
  };
})();
'''
    entry = parse_recipe_text(text, recipe_path="docs/src/snippets/configs/demo/iife.jsx")
    assert entry["parse_status"] == "ok"
    assert entry["shape"] == shape
    assert entry["model_name"] in ("IIFE Var", "IIFE Object")
    assert len(entry["npu_cells"]) == 1
    assert entry["docker_images"]
    assert entry["run_modes_status"] == "missing"


def test_computed_values_become_limitations_instead_of_guesses():
    text = '''
export const config = {
  modelName: "Dynamic",
  supportedHardware: hw.map((item) => item.id),
  cells: (() => [{ match: { hw: "a3" } }])(),
  dockerImages: images,
  runModes: (s) => ["python"],
  github: { cookbookModel: model },
};
'''
    entry = parse_recipe_text(text)
    assert entry["parse_status"] == "ok"
    assert entry["model_name"] == "Dynamic"
    assert entry["supported_hardware"] == []
    assert entry["supported_hardware_status"] == "dynamic"
    assert entry["cells"] == []
    assert entry["npu_cells"] == []
    assert entry["docker_images"] == {}
    assert entry["npu_images"]["a3"] == {
        "value": None,
        "source": "unknown",
        "status": "missing",
        "note": "recipe 未声明",
    }
    assert entry["run_modes"] is None
    assert entry["run_modes_status"] == "dynamic"
    assert entry["cookbook_path"] is None
    assert entry["limitations"] == [
        "dynamic_supported_hardware",
        "dynamic_cells",
        "dynamic_docker_images",
        "dynamic_cookbook_path",
        "dynamic_run_modes",
    ]


def test_explicit_checkpoints_and_hf_links_are_extracted_statically():
    text = '''
export const config = {
  modelName: "Checkpoint Demo",
  supportedHardware: ["a3"],
  modelNames: {
    default: "org/model-a",
    local: "/models/local-path",
    mirror: "https://huggingface.co/org/model-b",
  },
  checkpoints: [
    "https://huggingface.co/org/model-a",
    { source: "huggingface", id: "org/model-c", url: "https://huggingface.co/org/model-c", status: "confirmed" },
    "Eco-Tech/model-d",
  ],
  cells: [],
};
'''
    entry = parse_recipe_text(text)
    assert [c["id"] for c in entry["checkpoint_candidates"]] == ["org/model-a"]
    assert entry["checkpoint_candidates"][0]["url"] is None
    assert entry["checkpoint_candidates"][0]["platform"] == "unknown"
    assert entry["checkpoint_candidates"][0]["status"] == "unverified"
    assert len(entry["checkpoints"]) == 3
    assert entry["checkpoints"][0]["url"] == "https://huggingface.co/org/model-a"
    assert entry["checkpoints"][1]["id"] == "org/model-c"
    assert entry["checkpoints"][1]["status"] == "confirmed"
    assert entry["checkpoints"][2]["id"] == "Eco-Tech/model-d"
    assert entry["checkpoints"][2]["url"] is None
    assert set(entry["hf_links"]) == {
        "https://huggingface.co/org/model-a",
        "https://huggingface.co/org/model-b",
        "https://huggingface.co/org/model-c",
    }


def test_cell_match_unresolved_and_non_cell_entries_are_reported():
    text = '''
export const config = {
  modelName: "Partial Match",
  supportedHardware: ["a3"],
  cells: [
    { match: { hw: "a3", variant: someVar, quant: "fp8" }, verified: true },
    { match: "not-an-object" },
    "not-a-cell",
  ],
};
'''
    entry = parse_recipe_text(text)
    assert entry["parse_status"] == "ok"
    assert len(entry["cells"]) == 1
    assert entry["cells"][0]["match"] == {"hw": "a3", "quant": "fp8"}
    assert entry["cell_stats"]["cells_unresolved_match"] == 2
    assert entry["cell_stats"]["cells_skipped"] == 2
    assert "cells_match_unresolved" in entry["limitations"]
    assert "cells_skipped" in entry["limitations"]


def test_benchmarks_and_index_exports_are_classified_not_counted_as_cells():
    benchmarks = '''
export const benchmarks = [
  { match: { hw: "a3", variant: "v" }, speed: 1 },
  { match: { hw: "a2", variant: "v" } },
  { match: { hw: "h200" } },
];
'''
    entry = parse_recipe_text(benchmarks)
    assert entry["kind"] == "benchmarks"
    assert entry["parse_status"] == "ok"
    assert entry["benchmark_count"] == 3
    assert entry["npu_benchmark_count"] == 1
    assert entry["cells"] == []
    assert entry["npu_cells"] == []

    index = 'export const popularModels = [{ name: "A" }, { name: "B" }];'
    index_entry = parse_recipe_text(index)
    assert index_entry["kind"] == "index"
    assert index_entry["entries_count"] == 2
    assert index_entry["npu_cells"] == []


def test_unknown_export_and_malformed_config_fail_without_crashing():
    unknown = parse_recipe_text("export const something = 1;")
    assert unknown["kind"] == "unknown"
    assert unknown["parse_status"] == "failed"
    assert unknown["error"]
    assert "unknown_export" in unknown["limitations"]

    broken = parse_recipe_text('export const config = { modelName: "Broken", cells: [')
    assert broken["kind"] == "recipe"
    assert broken["parse_status"] == "failed"
    assert broken["error"]
    assert "config_parse_failed" in broken["limitations"]


def test_derive_required_cells_dedupes_and_ignores_a2():
    recipe = {
        "npu_cells": [
            {"key": "hw=a3|quant=fp8", "hw": "a3", "quant": "fp8", "verified": True},
            {"key": "hw=a3|quant=fp8", "hw": "a3", "quant": "fp8", "verified": True},
            {"key": "hw=a5|quant=w8a8", "hw": "a5", "quant": "w8a8", "verified": False},
            {"key": "hw=a2|quant=fp8", "hw": "a2", "quant": "fp8", "verified": True},
        ]
    }
    required = derive_required_cells(recipe)
    assert [cell["key"] for cell in required] == ["hw=a3|quant=fp8", "hw=a5|quant=w8a8"]
    assert derive_npu_cells(recipe["npu_cells"])[0]["key"] == "hw=a3|quant=fp8"


def test_build_catalog_isolates_a_bad_file(tmp_path: Path):
    root = tmp_path / "configs"
    shutil.copytree(FIXTURE_CONFIGS, root)
    (root / "broken.jsx").write_text(
        'export const config = { modelName: "Broken", cells: [',
        encoding="utf-8",
    )
    catalog = build_catalog(root, commit="abc123")
    assert catalog["stats"]["files_scanned"] == 4
    assert catalog["stats"]["parse_failures"] == 1
    assert catalog["stats"]["recipes_with_npu_cells"] == 3
    broken = next(entry for entry in catalog["recipes"] if entry["path"].endswith("broken.jsx"))
    assert broken["parse_status"] == "failed"
    assert broken["kind"] == "recipe"
    assert "config_parse_failed" in broken["limitations"]
    assert any("broken.jsx" in entry["path"] for entry in catalog["recipes"])
