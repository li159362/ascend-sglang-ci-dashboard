"""Unit tests for the Coverage source/parser layer (hermetic fixture clone)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from collector.coverage.config import SourceConfig
from collector.coverage.parser import (
    RegistrationParser,
    folder_for_path,
)
from collector.coverage.source import (
    CoverageSourceError,
    list_mm_gen_files,
    list_registered_files,
    open_source,
)
from tests.unit.coverage.helpers import (
    DEFAULT_NOW,
    CommitSpec,
    cuda_reg,
    make_clone,
    npu_reg,
    write_coverage_config,
)

T0 = DEFAULT_NOW - timedelta(days=2)


def _clone_with(tmp_path: Path, files: dict[str, str | None]) -> Path:
    return make_clone(tmp_path, commits=[CommitSpec(when=T0, files=files)])


def _source(tmp_path: Path, clone: Path):
    config = write_coverage_config(tmp_path, clone)
    return open_source(config.source)


def test_open_source_records_commit_and_clean_state(tmp_path: Path) -> None:
    clone = _clone_with(
        tmp_path,
        {"test/registered/npu/test_a.py": npu_reg()},
    )
    source = _source(tmp_path, clone)
    assert len(source.commit) == 40
    assert source.dirty is False
    assert source.registered_dir == "test/registered"
    assert source.multimodal_gen_dir == "python/sglang/multimodal_gen/test"
    assert "test/registered/npu/test_a.py" in list_registered_files(source)

    # A modified test file marks the worktree dirty (the collector warns).
    (clone / "test/registered/npu/test_a.py").write_text(
        npu_reg(disabled="dirty edit"), encoding="utf-8", newline="\n"
    )
    assert _source(tmp_path, clone).dirty is True


def test_open_source_fails_clearly_when_clone_or_layout_missing(tmp_path: Path) -> None:
    missing = tmp_path / "nope"
    config = SourceConfig(
        repo="sgl-project/sglang",
        cache_path=missing,
        remote="origin",
        registered_dir="test/registered",
        multimodal_gen_dir="python/sglang/multimodal_gen/test",
        ci_register_path="python/sglang/test/ci/ci_register.py",
    )
    with pytest.raises(CoverageSourceError, match="sglang clone not found"):
        open_source(config)

    clone = _clone_with(tmp_path, {"test/registered/npu/test_a.py": npu_reg()})
    (clone / "python/sglang/test/ci/ci_register.py").unlink()
    broken = SourceConfig(
        repo="sgl-project/sglang",
        cache_path=clone,
        remote="origin",
        registered_dir="test/registered",
        multimodal_gen_dir="python/sglang/multimodal_gen/test",
        ci_register_path="python/sglang/test/ci/ci_register.py",
    )
    with pytest.raises(CoverageSourceError, match="upstream AST registry module not found"):
        open_source(broken)


def test_parser_uses_clone_visitor_and_normalizes_registrations(tmp_path: Path) -> None:
    clone = _clone_with(
        tmp_path,
        {
            "test/registered/npu/test_pos.py": (
                "from sglang.test.ci.ci_register import register_npu_ci\n"
                "register_npu_ci(12.5, 'extra-a-test-npu')\n"
                "if __name__ == '__main__':\n"
                "    run()\n"
            ),
            "test/registered/npu/test_kw.py": npu_reg(
                "nightly-test-1-npu-a3", nightly=True
            ),
            "test/registered/npu/test_disabled.py": npu_reg(disabled="flaky on A3"),
            "test/registered/npu/test_empty.py": npu_reg("", nightly=True),
            "test/registered/attention/test_cuda.py": cuda_reg("base-b-test-1-gpu-small"),
            "test/registered/npu/test_none.py": "print('no registration here')\n",
            "test/registered/npu/test_bad.py": (
                "from sglang.test.ci.ci_register import register_npu_ci\n"
                "register_npu_ci(est_time='not-a-number', suite='x')\n"
            ),
        },
    )
    config = write_coverage_config(tmp_path, clone)
    source = open_source(config.source)
    parser = RegistrationParser(source)
    state = parser.parse_current_state()

    assert state.registered_files == 7
    records = [reg for regs in state.registered.values() for reg in regs]
    by_path = {reg.path: reg for reg in records}
    assert len(records) == 5  # the unparseable file is isolated as an error
    assert by_path["test/registered/npu/test_pos.py"].suite == "extra-a-test-npu"
    assert by_path["test/registered/npu/test_pos.py"].est_time == 12.5
    assert by_path["test/registered/npu/test_pos.py"].has_main_entry is True
    assert by_path["test/registered/npu/test_pos.py"].enabled is True
    assert by_path["test/registered/npu/test_kw.py"].nightly is True
    assert by_path["test/registered/npu/test_disabled.py"].enabled is False
    assert by_path["test/registered/npu/test_disabled.py"].disabled == "flaky on A3"
    assert by_path["test/registered/npu/test_empty.py"].empty_suite is True
    assert by_path["test/registered/npu/test_empty.py"].headline_eligible is False
    assert by_path["test/registered/attention/test_cuda.py"].backend == "CUDA"
    assert state.registered["test/registered/npu/test_none.py"] == ()
    assert len(state.errors) == 1
    assert state.errors[0].path == "test/registered/npu/test_bad.py"
    assert "est_time must be a number" in state.errors[0].message

    # parse_snapshot stays equivalent to flattening state.
    snapshot = parser.parse_snapshot()
    assert len(snapshot.registrations) == len(parser.flatten_state(state))
    assert snapshot.registered_files_with_registrations == 5


def test_stage_and_runner_config_become_effective_suite(tmp_path: Path) -> None:
    clone = _clone_with(
        tmp_path,
        {
            "test/registered/npu/test_stage.py": (
                "from sglang.test.ci.ci_register import register_npu_ci\n"
                "register_npu_ci(est_time=9, stage='nightly', runner_config='1-npu-a3', nightly=True)\n"
            ),
        },
    )
    config = write_coverage_config(tmp_path, clone)
    parser = RegistrationParser(open_source(config.source))
    snapshot = parser.parse_snapshot()
    assert [reg.suite for reg in snapshot.registrations] == ["nightly-test-1-npu-a3"]


def test_mm_gen_synthesis_matches_upstream_path_rules(tmp_path: Path) -> None:
    clone = _clone_with(
        tmp_path,
        {
            "python/sglang/multimodal_gen/test/server/test_server_1_gpu.py": "# cuda\n",
            "python/sglang/multimodal_gen/test/server/ascend/test_server_1_npu.py": "# npu\n",
            "python/sglang/multimodal_gen/test/unit/test_portable.py": "# unit\n",
            "python/sglang/multimodal_gen/test/unit/test_override_npu.py": "# token npu\n",
            "python/sglang/multimodal_gen/test/unit/realtime/test_causal_denoising.py": "# amd override\n",
            "python/sglang/multimodal_gen/test/layers/test_layer.py": "# layers\n",
            "python/sglang/multimodal_gen/test/single_test_file/test_nightly_thing.py": "# nightly\n",
            "python/sglang/multimodal_gen/test/server/musa/test_musa_server.py": "# musa\n",
            "python/sglang/multimodal_gen/test/cpu/test_unmatched.py": "# no rule\n",
            "python/sglang/multimodal_gen/test/server/test_utils.py": "# helper\n",
        },
    )
    config = write_coverage_config(tmp_path, clone)
    source = open_source(config.source)
    parser = RegistrationParser(source)
    all_files = list_mm_gen_files(source)
    assert len(all_files) == 10
    state = parser.parse_current_state()
    assert len(state.mm_gen) == 10
    assert len(state.unmatched_mm_gen) == 2  # cpu + helper

    snapshot = parser.parse_snapshot()
    mm = [reg for reg in snapshot.registrations if "multimodal_gen" in reg.path]
    by_path: dict[str, list] = {}
    for reg in mm:
        by_path.setdefault(reg.path, []).append(reg)

    def backends(path: str) -> list[str]:
        return sorted(reg.backend for reg in by_path[path])

    server = "python/sglang/multimodal_gen/test/server/test_server_1_gpu.py"
    assert backends(server) == ["AMD", "CUDA"]
    assert {reg.suite for reg in by_path[server]} == {"mm-gen-amd", "mm-gen-cuda"}
    ascend = "python/sglang/multimodal_gen/test/server/ascend/test_server_1_npu.py"
    assert backends(ascend) == ["NPU"]
    assert by_path[ascend][0].suite == "mm-gen-npu"
    unit = "python/sglang/multimodal_gen/test/unit/test_portable.py"
    assert backends(unit) == ["AMD", "CUDA"]
    override = "python/sglang/multimodal_gen/test/unit/test_override_npu.py"
    assert backends(override) == ["NPU"]  # filename token beats the unit default
    realtime = "python/sglang/multimodal_gen/test/unit/realtime/test_causal_denoising.py"
    assert backends(realtime) == ["AMD"]  # per-file override
    layers = "python/sglang/multimodal_gen/test/layers/test_layer.py"
    assert backends(layers) == ["CUDA"]
    nightly = "python/sglang/multimodal_gen/test/single_test_file/test_nightly_thing.py"
    assert backends(nightly) == ["CUDA"]
    assert by_path[nightly][0].nightly is True
    musa = "python/sglang/multimodal_gen/test/server/musa/test_musa_server.py"
    assert backends(musa) == ["MUSA"]
    assert "python/sglang/multimodal_gen/test/cpu/test_unmatched.py" not in by_path
    assert "python/sglang/multimodal_gen/test/server/test_utils.py" not in by_path
    assert all(reg.est_time == 0.0 for reg in mm)
    assert all(reg.enabled for reg in mm)


def test_folder_mapping_matches_upstream_virtual_folders() -> None:
    assert folder_for_path("test/registered/npu/llm/test_a.py") == "npu"
    assert folder_for_path("test/registered/attention/test_b.py") == "attention"
    assert folder_for_path("test/registered/test_root.py") == "root"
    assert folder_for_path("python/sglang/multimodal_gen/test/server/ascend/test_x.py") == "mm_gen/server/ascend"
    assert folder_for_path("python/sglang/multimodal_gen/test/test_top.py") == "mm_gen"


def test_registration_helpers_flag_manual_and_headline_eligibility(tmp_path: Path) -> None:
    clone = _clone_with(
        tmp_path,
        {
            "test/registered/npu/test_full.py": npu_reg("full-test-1-npu-a3", nightly=True),
            "test/registered/npu/test_empty.py": npu_reg("", nightly=True),
        },
    )
    config = write_coverage_config(tmp_path, clone)
    parser = RegistrationParser(open_source(config.source))
    snapshot = parser.parse_snapshot()
    by_path = {reg.path: reg for reg in snapshot.registrations}
    full = by_path["test/registered/npu/test_full.py"]
    empty = by_path["test/registered/npu/test_empty.py"]
    assert full.manual is True
    assert full.headline_eligible is True
    assert empty.manual is False
    assert empty.empty_suite is True
    assert empty.headline_eligible is False
    # manual flag survives the blob-cache compact round trip.
    from collector.coverage.parser import Registration

    assert Registration.from_compact(full.path, full.compact()) == full

def test_stage_nightly_implies_nightly_without_legacy_flag(tmp_path: Path) -> None:
    clone = _clone_with(
        tmp_path,
        {
            "test/registered/attention/test_cuda_nightly.py": (
                "from sglang.test.ci.ci_register import register_cuda_ci\n"
                "register_cuda_ci(est_time=9, stage='nightly', runner_config='1-gpu-small')\n"
            ),
        },
    )
    config = write_coverage_config(tmp_path, clone)
    parser = RegistrationParser(open_source(config.source))
    snapshot = parser.parse_snapshot()
    reg = next(r for r in snapshot.registrations if r.path.endswith("test_cuda_nightly.py"))
    assert reg.suite == "nightly-test-1-gpu-small"
    assert reg.nightly is True
