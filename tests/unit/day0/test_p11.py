"""P-11 temporary required rule: model+hardware units, A2, unverified, exclusions, CI semantics."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from collector.day0.service import collect_day0
from tests.unit.day0.support import (
    NOW,
    base_config,
    ci_job,
    model,
    write_fixture_data,
    write_prs_snapshot,
)

A2_RECIPE = "docs/src/snippets/configs/demo/a2-unverified.jsx"
VARIANT_RECIPE = "docs/src/snippets/configs/demo/variant.jsx"
VARIANT_ONLY_RECIPE = "docs/src/snippets/configs/demo/variant-only.jsx"
A3_ONLY_RECIPE = "docs/src/snippets/configs/demo/a3-only.jsx"
A3_A5_RECIPE = "docs/src/snippets/configs/demo/a3-a5.jsx"
DYNAMIC_RECIPE = "docs/src/snippets/configs/demo/dynamic.jsx"
NO_STATIC_RECIPE = "docs/src/snippets/configs/demo/nostatic.jsx"

RECIPES = {
    "a2-unverified.jsx": '''export const config = {
  modelName: "Demo A2",
  supportedHardware: ["a2", "a3"],
  cells: [
    { match: { hw: "a2", quant: "w8a8", strategy: "balanced", nodes: "single" }, verified: false },
    { match: { hw: "a2", quant: "fp8", strategy: "low-latency", nodes: "single" }, verified: true },
    { match: { hw: "a3", quant: "w8a8", strategy: "balanced", nodes: "single" }, verified: false },
  ],
};
''',
    "a3-only.jsx": '''export const config = {
  modelName: "Demo A3 only",
  supportedHardware: ["a3"],
  cells: [
    { match: { hw: "a3", quant: "w8a8", strategy: "balanced", nodes: "single" }, verified: true },
    { match: { hw: "a3", quant: "w8a8", strategy: "low-latency", nodes: "multi-2" }, verified: true },
  ],
};
''',
    "a3-a5.jsx": '''export const config = {
  modelName: "Demo A3 A5",
  supportedHardware: ["a3", "a5"],
  cells: [
    { match: { hw: "a3", quant: "w8a8", strategy: "balanced", nodes: "single" }, verified: true },
    { match: { hw: "a5", quant: "w8a8", strategy: "balanced", nodes: "single" }, verified: false },
  ],
};
''',
    "dynamic.jsx": '''export const config = {
  modelName: "Demo Dynamic",
  supportedHardware: ["a3"],
  cells: (() => [{ match: { hw: "a3", quant: "w8a8" }, verified: true }])(),
};
''',
    "nostatic.jsx": '''export const config = {
  modelName: "Demo NoStatic",
  supportedHardware: ["a3"],
  cells: [],
};
''',
    "variant.jsx": '''export const config = {
  modelName: "Demo Variant",
  supportedHardware: ["a3", "a5"],
  cells: [
    { match: { hw: "a3", variant: "flash-official", quant: "w8a8", strategy: "balanced", nodes: "single" }, verified: true },
    { match: { hw: "a3", variant: "pro-official", quant: "w8a8", strategy: "balanced", nodes: "single" }, verified: true },
    { match: { hw: "a3", quant: "fp8", strategy: "balanced", nodes: "single" }, verified: true },
    { match: { hw: "a5", variant: "flash-official", quant: "fp8", strategy: "balanced", nodes: "single" }, verified: true },
  ],
};
''',
    "variant-only.jsx": '''export const config = {
  modelName: "Demo Variant Only",
  supportedHardware: ["a3", "a5"],
  cells: [
    { match: { hw: "a3", variant: "flash-official", quant: "w8a8", strategy: "balanced", nodes: "single" }, verified: true },
    { match: { hw: "a5", variant: "flash-official", quant: "fp8", strategy: "balanced", nodes: "single" }, verified: true },
  ],
};
''',
}

TEST_FILES = {
    "accuracy/demo_a2/test_npu_demo_a2_a3.py": 'register_npu_ci(est_time=1, suite="nightly-acc-test-4-npu-a3", nightly=True)\n',
    "accuracy/demo_a2/test_npu_demo_a2_a5.py": 'register_npu_ci(est_time=1, suite="extra-c-acc-test-2-npu-a5", nightly=True)\n',
    "performance/demo_shared/test_npu_demo_shared_a3.py": 'register_npu_ci(est_time=1, suite="nightly-perf-test-2-npu-a3", nightly=True)\n',
    "performance/demo_missing/test_npu_demo_missing_a5.py": 'register_npu_ci(est_time=1, suite="full-perf-test-16-npu-a5", nightly=True)\n',
    "performance/demo_norecipe/test_npu_demo_norecipe_a3.py": 'register_npu_ci(est_time=1, suite="nightly-test-2-npu-a3", nightly=True)\n',
}


def _prepare(tmp_path: Path) -> tuple[Path, Path]:
    data = write_fixture_data(tmp_path)
    clone = data / "cache" / "sglang"
    recipes_dir = clone / "docs" / "src" / "snippets" / "configs" / "demo"
    recipes_dir.mkdir(parents=True, exist_ok=True)
    for name, content in RECIPES.items():
        (recipes_dir / name).write_text(content, encoding="utf-8")
    tests_dir = clone / "test" / "registered" / "npu"
    for rel, content in TEST_FILES.items():
        target = tests_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    site = tmp_path / "site"
    write_prs_snapshot(site)
    return data, site


def _models() -> list[dict[str, Any]]:
    return [
        model(
            "demo-a2",
            "Demo A2",
            recipes=[A2_RECIPE],
            ci={"suites": ["demo-a3"], "shared_suites": ["demo-shared-a5"]},
            tests={"aliases": ["demo-a2"]},
        ),
        model(
            "demo-shared",
            "Demo Shared",
            recipes=[A3_ONLY_RECIPE],
            ci={"shared_suites": ["demo-shared"]},
            tests={"aliases": ["demo-shared"]},
        ),
        model(
            "demo-missing",
            "Demo Missing",
            recipes=[A3_A5_RECIPE],
            ci={"suites": ["demo-a3"]},
            tests={"aliases": ["demo-missing"]},
        ),
        model(
            "demo-failing",
            "Demo Failing",
            recipes=[A3_ONLY_RECIPE],
            ci={"suites": ["demo-fail"], "shared_suites": ["demo-shared"]},
            tests={"aliases": ["demo-failing"]},
        ),
        model(
            "demo-unknown",
            "Demo Unknown",
            recipes=[A3_ONLY_RECIPE],
            ci={"suites": ["extra-a"]},
            tests={"aliases": ["demo-unknown"]},
        ),
        model(
            "demo-dynamic",
            "Demo Dynamic",
            recipes=[DYNAMIC_RECIPE],
            ci={"shared_suites": ["demo-shared"]},
        ),
        model(
            "demo-nostatic",
            "Demo NoStatic",
            recipes=[NO_STATIC_RECIPE],
            ci={"suites": ["demo-a3"]},
        ),
        model(
            "demo-norecipe",
            "Demo NoRecipe",
            ci={"shared_suites": ["demo-shared"]},
            tests={"aliases": ["demo-norecipe"]},
        ),
    ]


def _jobs() -> list[dict[str, Any]]:
    return [
        ci_job("demo-a3", hardware="a3", job_id=1, conclusion="success"),
        ci_job("demo-shared-a5", hardware="a5", job_id=2, conclusion="success"),
        ci_job("demo-shared", hardware="a3", job_id=3, conclusion="success"),
        ci_job("demo-fail", hardware="a3", job_id=4, conclusion="failure"),
        ci_job("extra-a", hardware=None, job_id=5, conclusion="success"),
    ]


def _collect(tmp_path: Path) -> dict[str, Any]:
    data, site = _prepare(tmp_path)
    config = base_config(
        _models(),
        required_rule="model_hw_p11",
        required_cells_pending=True,
        checkpoint_source_pending=True,
        models_provisional=True,
    )
    return collect_day0(None, config, site, data, NOW, ci_jobs=_jobs())


def _by_key(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {record["key"]: record for record in document["models"]}


def _cells(record: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {cell["hardware"]: cell for cell in record["ci"]["hardware_matrix"]}


def test_p11_model_hardware_units_a2_unverified_and_collapse(tmp_path: Path):
    document = _collect(tmp_path)
    assert document["required_rule"] == "model_hw_p11"
    assert document["required_cells_provisional"] is True
    assert document["pending"] == ["model_list", "required_cells", "checkpoint_source"]
    # Formal P-09 stays pending, but computation is done provisionally.
    assert document["rules"]["required_cells"]["formal_pending"] is True
    assert document["rules"]["required_cells"]["a2"] == "included_not_excluded"
    assert document["modules"]["required_cells"] == {
        "status": "provisional",
        "pending": ["P-09"],
        "rule": "model_hw_p11",
        "formal_pending": True,
    }

    by_key = _by_key(document)
    a2 = by_key["demo-a2"]
    assert [cell["hardware"] for cell in a2["ci"]["hardware_matrix"]] == ["a2", "a3", "a5"]
    a2_cells = _cells(a2)
    # A2 is not excluded: two A2 cells (w8a8 unverified + fp8 verified) collapse
    # into one required A2 unit; A2 has no CI => missing, not skipped.
    a2_unit = a2_cells["a2"]
    assert a2_unit["required"] is True and a2_unit["status"] == "missing"
    assert a2_unit["covered"] is False
    assert (a2_unit["dedicated"], a2_unit["shared"]) == (0, 0)
    assert len(a2_unit["recipe_cells"]) == 2
    assert {cell["quant"] for cell in a2_unit["recipe_cells"]} == {"w8a8", "fp8"}
    assert {cell["verified"] for cell in a2_unit["recipe_cells"]} == {False, True}
    assert a2_unit["verified"] is False and a2_unit["unverified_cells"] == 1
    # A3: unverified cell still counts as required; dedicated job passing.
    a3_unit = a2_cells["a3"]
    assert a3_unit["required"] is True and a3_unit["status"] == "passing" and a3_unit["covered"] is True
    assert a3_unit["verified"] is False and a3_unit["unverified_cells"] == 1
    assert (a3_unit["dedicated"], a3_unit["shared"], a3_unit["tests"]) == (1, 0, 1)
    assert a3_unit["test_paths"] == [
        "test/registered/npu/accuracy/demo_a2/test_npu_demo_a2_a3.py"
    ]
    # A5 is not in the recipe: not_required, but shared A5 job/tests are visible.
    a5_unit = a2_cells["a5"]
    assert a5_unit["required"] is False and a5_unit["status"] == "not_required"
    assert a5_unit["recipe_cells"] == []
    assert (a5_unit["dedicated"], a5_unit["shared"], a5_unit["tests"]) == (0, 1, 1)
    assert a2["recipe"]["required_status"] == "required"
    assert [cell["hardware"] for cell in a2["recipe"]["required_cells"]] == ["a2", "a3"]
    assert a2["ci"]["required_total"] == 2
    assert (a2["ci"]["required_covered"], a2["ci"]["required_missing"]) == (1, 1)
    assert a2["status"] == "passing" and a2["ci"]["jobs_total"] == 1

    # Two A3 cells collapse into one required A3 unit (quant/nodes stay metadata).
    shared = by_key["demo-shared"]
    shared_a3 = _cells(shared)["a3"]
    assert shared_a3["required"] is True
    assert shared_a3["status"] == "shared_only" and shared_a3["covered"] is True
    assert len(shared_a3["recipe_cells"]) == 2
    assert {cell["nodes"] for cell in shared_a3["recipe_cells"]} == {"single", "multi-2"}
    assert (shared_a3["dedicated"], shared_a3["shared"], shared_a3["tests"]) == (0, 1, 1)
    assert shared["ci"]["required_total"] == 1
    assert shared["ci"]["required_shared_only"] == 1
    assert shared["status"] == "shared_only"
    assert shared["ci"]["pass_rate"] is None and shared["ci"]["jobs_total"] == 0
    assert shared["ci"]["jobs_observed"] == 0
    assert shared["ci"]["required_cells_pending"] is False


def test_p11_dedicated_decides_shared_coverage_only_missing_and_unknown_hw(tmp_path: Path):
    by_key = _by_key(_collect(tmp_path))

    # Required A3 + A5: dedicated A3 passes, A5 has no dedicated/shared => missing.
    missing = by_key["demo-missing"]
    cells = _cells(missing)
    assert (cells["a3"]["status"], cells["a5"]["status"]) == ("passing", "missing")
    assert cells["a5"]["required"] is True and cells["a5"]["covered"] is False
    assert cells["a5"]["verified"] is False and cells["a5"]["unverified_cells"] == 1
    assert (cells["a5"]["dedicated"], cells["a5"]["shared"], cells["a5"]["tests"]) == (0, 0, 1)
    assert (missing["ci"]["required_total"], missing["ci"]["required_covered"], missing["ci"]["required_missing"]) == (2, 1, 1)
    assert missing["status"] == "passing"

    # Dedicated failing + shared passing => dedicated decides failing; no gap.
    failing = by_key["demo-failing"]
    fail_a3 = _cells(failing)["a3"]
    assert fail_a3["required"] is True
    assert (fail_a3["dedicated"], fail_a3["shared"]) == (1, 1)
    assert fail_a3["status"] == "failing" and fail_a3["covered"] is True
    assert failing["status"] == "failing"
    assert (failing["ci"]["jobs_passed"], failing["ci"]["jobs_total"]) == (0, 1)

    # Dedicated job with unknown hardware (CPU aggregator): counts for model
    # pass/fail, but is NOT counted in A3/A5 cells; required A3 stays missing.
    unknown = by_key["demo-unknown"]
    unknown_a3 = _cells(unknown)["a3"]
    assert unknown_a3["required"] is True and unknown_a3["status"] == "missing"
    assert (unknown_a3["dedicated"], unknown_a3["shared"]) == (0, 0)
    assert unknown["ci"]["required_total"] == 1
    assert unknown["ci"]["required_covered"] == 0 and unknown["ci"]["required_missing"] == 1
    assert unknown["status"] == "passing"
    assert [job["suite"] for job in unknown["ci"]["unknown_hardware_jobs"]] == ["extra-a"]
    assert unknown["ci"]["jobs_observed"] == 1 and unknown["ci"]["jobs_total"] == 1


def test_p11_excluded_dynamic_no_static_and_no_recipe_not_required(tmp_path: Path):
    by_key = _by_key(_collect(tmp_path))

    dynamic = by_key["demo-dynamic"]
    assert dynamic["recipe"]["status"] == "matched"
    assert dynamic["recipe"]["required_status"] == "excluded"
    assert dynamic["recipe"]["required_excluded_reason"] == "dynamic_cells"
    assert dynamic["ci"]["required_total"] == 0
    assert dynamic["recipe"]["required_cells"] == []
    assert all(cell["status"] == "not_required" for cell in dynamic["ci"]["hardware_matrix"])
    assert dynamic["status"] == "shared_only"
    dynamic_a3 = _cells(dynamic)["a3"]
    assert dynamic_a3["recipe_status"] == "excluded"
    assert (dynamic_a3["dedicated"], dynamic_a3["shared"]) == (0, 1)

    nostatic = by_key["demo-nostatic"]
    assert nostatic["recipe"]["status"] == "matched"
    assert nostatic["recipe"]["required_status"] == "excluded"
    assert nostatic["recipe"]["required_excluded_reason"] == "no_static_cells"
    assert nostatic["ci"]["required_total"] == 0
    assert all(cell["required"] is False for cell in nostatic["ci"]["hardware_matrix"])
    assert nostatic["status"] == "passing"

    norecipe = by_key["demo-norecipe"]
    assert norecipe["recipe"]["status"] == "missing"
    assert norecipe["recipe"]["required_status"] == "no_recipe"
    assert norecipe["ci"]["required_total"] == 0
    assert all(cell["status"] == "not_required" for cell in norecipe["ci"]["hardware_matrix"])
    norecipe_a3 = _cells(norecipe)["a3"]
    assert (norecipe_a3["dedicated"], norecipe_a3["shared"], norecipe_a3["tests"]) == (0, 1, 1)
    assert norecipe["status"] == "shared_only"
    assert norecipe["ci"]["pass_rate"] is None
    assert norecipe["ci"]["jobs_total"] == 0
    assert "No required model+hardware units" not in str(norecipe["status_detail"])

    # No required unit is pending; excluded/no-recipe cells are not_required.
    for record in by_key.values():
        assert record["ci"]["required_cells_pending"] is False
        assert record["ci"]["required_cells_provisional"] is True
        for cell in record["ci"]["hardware_matrix"]:
            assert cell["status"] != "pending"
            assert cell["status"] in {
                "passing", "failing", "missing", "shared_only", "not_required", "unknown"
            }
            assert {"hardware", "recipe_cells", "required", "status", "covered", "dedicated", "shared", "tests", "jobs"} <= set(cell)


def test_p11_summary_counts_are_integer_and_consistent(tmp_path: Path):
    document = _collect(tmp_path)
    summary = document["summary"]
    # required units: a2(A2,A3)=2, shared(A3)=1, missing(A3,A5)=2, failing(A3)=1, unknown(A3)=1 => 7
    assert summary["required_cells"] == 7
    assert isinstance(summary["required_cells"], int)
    assert summary["required_rule"] == "model_hw_p11"
    assert summary["required_cells_provisional"] is True
    assert summary["required_cells_detail"] == {
        "covered": 4,
        "missing": 3,
        "total": 7,
        "shared_only": 1,
        "passing": 2,
        "failing": 1,
        "not_required": 17,
        "provisional": True,
        "rule": "model_hw_p11",
    }
    assert summary["by_status"]["passing"] == 4  # a2, missing, nostatic, unknown
    assert summary["by_status"]["failing"] == 1  # failing
    assert summary["by_status"]["shared_only"] == 3  # shared, dynamic, norecipe
    assert summary["with_ci"] == 8
    assert summary["with_recipe"] == 7  # norecipe only missing
    # Dedicated jobs decide the pass rate: a2 1/1, missing 1/1, failing 0/1,
    # unknown 1/1, nostatic 1/1 => 4/5 = 80%; shared-only/dynamic jobs excluded.
    assert summary["ci"] == {"jobs_passing": 4, "jobs_rated": 5, "pass_rate": 80.0}


def test_p11_recipe_variant_filter_per_model(tmp_path: Path):
    """P-11 submodel filter: only variant-exposed cells are filtered; other models unchanged."""
    data, site = _prepare(tmp_path)
    models = [
        model(
            "demo-flash",
            "Demo Flash",
            recipes=[VARIANT_RECIPE],
            recipe_variants=["flash-official"],
            ci={"suites": ["demo-a3"]},
        ),
        model(
            "demo-pro",
            "Demo Pro",
            recipes=[VARIANT_RECIPE],
            recipe_variants=["pro-official"],
            ci={"suites": ["demo-a3"]},
        ),
        model(
            "demo-all",
            "Demo All",
            recipes=[VARIANT_RECIPE],
            ci={"suites": ["demo-a3"]},
        ),
        model(
            "demo-other",
            "Demo Other",
            recipes=[VARIANT_ONLY_RECIPE],
            recipe_variants=["other-variant"],
            ci={"suites": ["demo-a3"]},
        ),
    ]
    config = base_config(
        models,
        required_rule="model_hw_p11",
        required_cells_pending=True,
        checkpoint_source_pending=True,
        models_provisional=True,
    )
    document = collect_day0(
        None,
        config,
        site,
        data,
        NOW,
        ci_jobs=[ci_job("demo-a3", hardware="a3", job_id=1, conclusion="success")],
    )
    by_key = _by_key(document)

    # Flash: flash-official cells + the variant-less A3 cell are kept; pro-official
    # A3 and all A5 flash cells? A5 flash-official is kept; pro-official A3 dropped.
    flash = by_key["demo-flash"]
    assert flash["recipe"]["required_variant_filter"] == ["flash-official"]
    flash_a3 = _cells(flash)["a3"]
    flash_a5 = _cells(flash)["a5"]
    assert flash_a3["required"] is True
    assert {cell["variant"] for cell in flash_a3["recipe_cells"]} == {"flash-official", None}
    assert flash_a5["required"] is True
    assert [cell["variant"] for cell in flash_a5["recipe_cells"]] == ["flash-official"]
    assert [cell["hardware"] for cell in flash["recipe"]["required_cells"]] == ["a3", "a5"]
    assert flash["ci"]["required_total"] == 2
    assert [(c["hw"], c["variant"]) for c in flash["recipe"]["cells"]] == [
        ("a3", "flash-official"),
        ("a3", None),
        ("a5", "flash-official"),
    ]
    # Unfiltered cell list still records all A2/A3/A5 recipe cells.
    assert len(flash["recipe"]["ascend_cells_all"]) == 4
    assert len(flash["recipe"]["ascend_cells"]) == 3

    # Pro: only pro-official A3 (+ variant-less A3) -> required A3 only, no A5.
    # The A5 flash-official cell is filtered out and the cell is not_required.
    pro = by_key["demo-pro"]
    pro_a3 = _cells(pro)["a3"]
    pro_a5 = _cells(pro)["a5"]
    assert pro["recipe"]["required_variant_filter"] == ["pro-official"]
    assert pro_a3["required"] is True and pro_a3["status"] == "passing"
    assert {cell["variant"] for cell in pro_a3["recipe_cells"]} == {"pro-official", None}
    assert len(pro_a3["recipe_cells"]) == 2
    assert pro_a5["required"] is False and pro_a5["status"] == "not_required"
    assert pro_a5["recipe_cells"] == []
    assert pro_a5["recipe_status"] == "filtered_out"
    assert pro_a5["recipe_cells_filtered_out"] == 1
    assert pro_a5["recipe_excluded_reason"] == "variant_filter"
    assert pro["ci"]["required_total"] == 1
    assert [cell["hardware"] for cell in pro["recipe"]["required_cells"]] == ["a3"]
    assert [c["variant"] for c in pro["recipe"]["cells"]] == ["pro-official", None]
    assert pro["recipe"]["required_status"] == "required"

    # Unconfigured model keeps every variant (A3 flash + pro + variant-less, A5 flash).
    all_model = by_key["demo-all"]
    assert all_model["recipe"]["required_variant_filter"] == []
    all_a3 = _cells(all_model)["a3"]
    assert len(all_a3["recipe_cells"]) == 3
    assert {cell["variant"] for cell in all_a3["recipe_cells"]} == {"flash-official", "pro-official", None}
    assert all_model["ci"]["required_total"] == 2
    assert all_model["recipe"]["required_status"] == "required"

    # Filter matching no exposed variant excludes every variant-exposed cell and
    # explains the exclusion (no required units, no guessed cells).
    other = by_key["demo-other"]
    assert other["recipe"]["required_status"] == "excluded"
    assert other["recipe"]["required_excluded_reason"] == "variant_filter"
    assert other["ci"]["required_total"] == 0
    assert other["recipe"]["required_cells"] == []
    assert all(cell["status"] == "not_required" for cell in other["ci"]["hardware_matrix"])
    assert [cell["recipe_status"] for cell in other["ci"]["hardware_matrix"]] == [
        "excluded", "excluded", "excluded"
    ]

    # Summary counts track the filtered required units: flash 2 + pro 1 + all 2 = 5.
    summary = document["summary"]
    assert summary["required_cells"] == 5
    assert summary["required_cells_detail"]["total"] == 5
    assert summary["required_cells_detail"]["covered"] == 3
    assert summary["required_cells_detail"]["missing"] == 2
    assert summary["required_cells_detail"]["not_required"] == 7


def test_p11_legacy_quant_cell_rule_still_available(tmp_path: Path):
    """Explicit required_rule=quant_cell_p09 keeps the previous P-09 regression mode."""
    data, site = _prepare(tmp_path)
    config = base_config(
        [model("demo-missing", "Demo Missing", recipes=[A3_A5_RECIPE], ci={"suites": ["demo-a3"]})],
        required_rule="quant_cell_p09",
        required_cells_pending=True,
        models_provisional=True,
    )
    document = collect_day0(None, config, site, data, NOW, ci_jobs=_jobs())
    record = _by_key(document)["demo-missing"]
    assert document["required_rule"] == "quant_cell_p09"
    assert document["required_cells_provisional"] is False
    assert summary_required_is_pending(document)
    assert record["ci"]["required_cells_pending"] is True
    assert all(cell["status"] == "pending" for cell in record["recipe"]["required_cells"])
    assert "hardware_matrix" not in record["ci"]
    assert isinstance(record["ci"]["coverage_matrix"], dict)


def summary_required_is_pending(document: dict[str, Any]) -> bool:
    return document["summary"]["required_cells"] == {
        "covered": None,
        "missing": None,
        "total": None,
    }
