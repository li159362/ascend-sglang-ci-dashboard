"""Shared fixtures for Coverage tests.

Builds a tiny hermetic sglang-like git clone (with the upstream-compatible
``ci_register.py`` AST visitor) and Coverage configs whose rules/status flags can
be flipped per test. Nothing here touches the real ``data/cache/sglang`` clone or
the network, so the unit/contract/e2e suites stay fast and deterministic.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from collector.coverage.config import CoverageConfig, load_coverage_config
from collector.coverage.parser import Registration

UTC = timezone.utc
# 2026-12-24 12:00 Asia/Shanghai.
DEFAULT_NOW = datetime(2026, 12, 24, 4, 0, tzinfo=UTC)

# Minimal upstream-compatible ci_register.py: same public surface the Coverage
# parser consumes (HWBackend, CIRegistry.effective_suite, RegistryVisitor,
# REGISTER_MAPPING). Written into each fixture clone's python/sglang/test/ci/.
CI_REGISTER_STUB = '''\
import ast
from dataclasses import dataclass
from enum import Enum, auto
from typing import List, Optional, Tuple

_UNSET = object()
_PARAM_ORDER = ("est_time", "suite", "nightly", "disabled")
_KWARG_ONLY = ("stage", "runner_config")
_ALL_PARAMS = _PARAM_ORDER + _KWARG_ONLY


class HWBackend(Enum):
    CPU = auto()
    CUDA = auto()
    AMD = auto()
    NPU = auto()
    XPU = auto()
    MUSA = auto()
    MLX = auto()
    MPS = auto()
    PPU = auto()
    MLU = auto()


@dataclass
class CIRegistry:
    backend: HWBackend
    filename: str
    est_time: float
    stage: Optional[str] = None
    runner_config: Optional[str] = None
    suite: Optional[str] = None
    nightly: bool = False
    disabled: Optional[str] = None

    @property
    def effective_suite(self) -> Optional[str]:
        if self.stage is not None and self.runner_config is not None:
            return f"{self.stage}-test-{self.runner_config}"
        return self.suite


REGISTER_MAPPING = {
    "register_cpu_ci": HWBackend.CPU,
    "register_cuda_ci": HWBackend.CUDA,
    "register_amd_ci": HWBackend.AMD,
    "register_npu_ci": HWBackend.NPU,
    "register_xpu_ci": HWBackend.XPU,
    "register_musa_ci": HWBackend.MUSA,
    "register_mlx_ci": HWBackend.MLX,
    "register_mps_ci": HWBackend.MPS,
    "register_ppu_ci": HWBackend.PPU,
    "register_mlu_ci": HWBackend.MLU,
}


class RegistryVisitor(ast.NodeVisitor):
    def __init__(self, filename: str):
        self.filename = filename
        self.registries: List[CIRegistry] = []
        self.has_main_entry = False

    def _const(self, node):
        return node.value if isinstance(node, ast.Constant) else _UNSET

    def _parse_call(self, call):
        args = {name: _UNSET for name in _ALL_PARAMS}
        seen = set()
        if len(call.args) > len(_PARAM_ORDER):
            raise ValueError(f"{self.filename}: too many positional arguments")
        for name, arg in zip(_PARAM_ORDER, call.args):
            seen.add(name)
            args[name] = self._const(arg)
        for kw in call.keywords:
            if kw.arg is None or kw.arg not in args:
                raise ValueError(f"{self.filename}: unsupported keyword {kw.arg!r}")
            if kw.arg in seen:
                raise ValueError(f"{self.filename}: duplicated argument {kw.arg!r}")
            seen.add(kw.arg)
            args[kw.arg] = self._const(kw.value)
        if args["est_time"] is _UNSET:
            raise ValueError(f"{self.filename}: est_time is required")
        stage_set = args["stage"] is not _UNSET
        runner_set = args["runner_config"] is not _UNSET
        suite_set = args["suite"] is not _UNSET
        if not ((stage_set and runner_set and not suite_set) or
                (not stage_set and not runner_set and suite_set)):
            raise ValueError(f"{self.filename}: suite or (stage, runner_config) required")
        if not isinstance(args["est_time"], (int, float)):
            raise ValueError(f"{self.filename}: est_time must be a number")
        nightly = args["nightly"]
        if nightly is _UNSET:
            nightly = False
        if not isinstance(nightly, bool):
            raise ValueError(f"{self.filename}: nightly must be a boolean")
        disabled = args["disabled"] if args["disabled"] is not _UNSET else None
        if disabled is not None and not isinstance(disabled, str):
            raise ValueError(f"{self.filename}: disabled must be a string")
        return {
            "est_time": float(args["est_time"]),
            "stage": args["stage"] if stage_set else None,
            "runner_config": args["runner_config"] if runner_set else None,
            "suite": args["suite"] if suite_set else None,
            "nightly": nightly,
            "disabled": disabled,
        }

    def _collect(self, call):
        if not isinstance(call.func, ast.Name):
            return None
        backend = REGISTER_MAPPING.get(call.func.id)
        if backend is None:
            return None
        parsed = self._parse_call(call)
        return CIRegistry(backend=backend, filename=self.filename, **parsed)

    @staticmethod
    def _is_main_block(stmt):
        test = stmt.test
        if not isinstance(test, ast.Compare):
            return False
        if not (isinstance(test.left, ast.Name) and test.left.id == "__name__"):
            return False
        if len(test.ops) != 1 or not isinstance(test.ops[0], ast.Eq):
            return False
        if len(test.comparators) != 1:
            return False
        rhs = test.comparators[0]
        if not (isinstance(rhs, ast.Constant) and rhs.value == "__main__"):
            return False
        return any(isinstance(c, ast.Call) for c in ast.walk(ast.Module(body=stmt.body, type_ignores=[])))

    def visit_Module(self, node):
        for stmt in node.body:
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                record = self._collect(stmt.value)
                if record is not None:
                    self.registries.append(record)
            elif isinstance(stmt, ast.If) and self._is_main_block(stmt):
                self.has_main_entry = True
        self.generic_visit(node)


def ut_parse_one_file(filename: str) -> Tuple[List[CIRegistry], bool]:
    with open(filename, "r") as handle:
        content = handle.read()
    tree = ast.parse(content, filename=filename)
    visitor = RegistryVisitor(filename=filename)
    visitor.visit(tree)
    return visitor.registries, visitor.has_main_entry
'''

DEFAULT_TIER_RULES: list[dict[str, Any]] = [
    {
        "id": "TIER-CUDA-001",
        "tier": "kernel",
        "description": "JIT / sgl-kernel tests: files under test/registered/kernels/",
        "match": {"folder_regex": "^kernels$"},
    },
    {
        "id": "TIER-CUDA-002",
        "tier": "kernel",
        "description": "JIT / sgl-kernel tests: suite carries a kernel token",
        "match": {"suite_regex": "(?:^|-)kernel(?:-|$)"},
    },
    {
        "id": "TIER-CUDA-003",
        "tier": "extra",
        "description": "extra-* suites",
        "match": {"suite_regex": "^extra-"},
    },
    {
        "id": "TIER-CUDA-004",
        "tier": "core",
        "description": "base-* / stage-* / nightly-* / weekly-* suites",
        "match": {"suite_regex": "^(base|stage|nightly|weekly)-"},
    },
]

SUPPORT_PATHS = {
    "python/sglang/test/ci/ci_register.py": CI_REGISTER_STUB,
    "test/registered/README.md": "# registered tests\n",
    "python/sglang/multimodal_gen/test/README.md": "# multimodal_gen tests\n",
    "README.md": "# sglang fixture\n",
}


@dataclass(frozen=True)
class CommitSpec:
    when: datetime
    files: dict[str, str | None]  # path -> content, or None to delete
    message: str | None = None


def npu_reg(suite: str = "extra-a-test-npu", est_time: float = 10.0, nightly: bool = False, disabled: str | None = None, extra: str = "") -> str:
    """Return the source text of a test file with one register_npu_ci call."""
    args = [f"est_time={est_time!r}", f"suite={suite!r}"]
    if nightly:
        args.append("nightly=True")
    if disabled is not None:
        args.append(f"disabled={disabled!r}")
    return (
        "from sglang.test.ci.ci_register import register_npu_ci\n\n"
        f"register_npu_ci({', '.join(args)})\n"
        f"{extra}"
    )


def cuda_reg(suite: str = "base-b-test-1-gpu-small", est_time: float = 20.0, nightly: bool = False, disabled: str | None = None) -> str:
    args = [f"est_time={est_time!r}", f"suite={suite!r}"]
    if nightly:
        args.append("nightly=True")
    if disabled is not None:
        args.append(f"disabled={disabled!r}")
    return (
        "from sglang.test.ci.ci_register import register_cuda_ci\n\n"
        f"register_cuda_ci({', '.join(args)})\n"
    )


def shared_reg(source: str) -> str:
    """Return the text of a file registering both CUDA and NPU."""
    return (
        "from sglang.test.ci.ci_register import register_cuda_ci, register_npu_ci\n\n"
        f"register_cuda_ci(est_time=5, suite='extra-a-test-1-gpu-small')\n"
        f"register_npu_ci(est_time=5, suite='extra-a-test-npu')\n"
        f"{source}"
    )


def init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    env = {
        "GIT_AUTHOR_NAME": "Coverage Test",
        "GIT_AUTHOR_EMAIL": "coverage@example.test",
        "GIT_COMMITTER_NAME": "Coverage Test",
        "GIT_COMMITTER_EMAIL": "coverage@example.test",
    }
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True, env={**os.environ, **env})
    subprocess.run(["git", "config", "user.name", "Coverage Test"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "coverage@example.test"], cwd=repo, check=True)


def commit_files(repo: Path, when: datetime, files: dict[str, str | None], message: str) -> str:
    """Apply file writes/deletes and create one commit dated ``when``."""
    for rel_path, content in files.items():
        target = repo / rel_path
        if content is None:
            if target.exists():
                target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8", newline="\n")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Coverage Test",
        "GIT_AUTHOR_EMAIL": "coverage@example.test",
        "GIT_COMMITTER_NAME": "Coverage Test",
        "GIT_COMMITTER_EMAIL": "coverage@example.test",
        "GIT_AUTHOR_DATE": when.isoformat(),
        "GIT_COMMITTER_DATE": when.isoformat(),
    }
    subprocess.run(["git", "commit", "-q", "-m", message], cwd=repo, check=True, env=env)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


def make_clone(tmp_path: Path, commits: list[CommitSpec] | None = None) -> Path:
    """Create a hermetic sglang-like git clone with the given commits."""
    repo = tmp_path / "sglang"
    init_git_repo(repo)
    for rel_path, content in SUPPORT_PATHS.items():
        target = repo / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")
    specs = commits if commits is not None else default_commits()
    for spec in specs:
        message = spec.message or f"fixture commit {spec.when.date().isoformat()}"
        commit_files(repo, spec.when, spec.files, message)
    return repo


def default_commits() -> list[CommitSpec]:
    """Five days of test changes ending 2026-12-24 (Asia/Shanghai)."""
    return [
        CommitSpec(
            when=datetime(2026, 12, 20, 2, 0, tzinfo=UTC),
            files={
                "test/registered/npu/test_npu_a.py": npu_reg("extra-a-test-npu"),
                "test/registered/npu/llm/test_npu_full.py": npu_reg(
                    "full-test-1-npu-a3", nightly=True
                ),
                "test/registered/attention/test_cuda_only.py": cuda_reg(
                    "base-b-test-1-gpu-small"
                ),
                "test/registered/kernels/test_kernel_cuda.py": cuda_reg(
                    "base-b-kernel-unit-test-1-gpu-small"
                ),
                "test/registered/npu/test_disabled_npu.py": npu_reg(
                    "nightly-test-1-npu-a3", nightly=True, disabled="flaky on A3"
                ),
                "test/registered/npu/test_empty.py": npu_reg("", nightly=True),
                "python/sglang/multimodal_gen/test/server/ascend/test_server_1_npu.py": "# mm gen npu\n",
                "python/sglang/multimodal_gen/test/server/test_server_1_gpu.py": "# mm gen cuda\n",
            },
        ),
        CommitSpec(
            when=datetime(2026, 12, 21, 2, 0, tzinfo=UTC),
            files={
                "test/registered/openai_server/test_shared.py": shared_reg(""),
            },
        ),
        CommitSpec(
            when=datetime(2026, 12, 22, 2, 0, tzinfo=UTC),
            files={
                "test/registered/npu/test_npu_a.py": npu_reg(
                    "extra-a-test-npu", disabled="temporarily disabled"
                ),
                "test/registered/npu/test_npu_c.py": npu_reg("extra-a-test-npu"),
            },
        ),
        CommitSpec(
            when=datetime(2026, 12, 23, 2, 0, tzinfo=UTC),
            files={
                "test/registered/attention/test_cuda_only.py": None,
                "python/sglang/multimodal_gen/test/server/ascend/test_server_2_npu.py": "# mm gen npu 2\n",
            },
        ),
        CommitSpec(
            when=datetime(2026, 12, 24, 2, 0, tzinfo=UTC),
            files={
                "test/registered/npu/test_npu_d.py": npu_reg(
                    "nightly-test-1-npu-a3", nightly=True
                ),
            },
        ),
    ]


def write_coverage_config(
    tmp_path: Path,
    clone: Path,
    *,
    days: tuple[int, ...] = (2, 3),
    recently_added_days: int = 2,
    history_enabled: bool = True,
    fetch_missing_blobs: bool = False,
    excluded: dict[str, Any] | None = None,
    tier_rules: list[dict[str, Any]] | None = None,
    npu_tier_rules: list[dict[str, Any]] | None = None,
    npu_tiers_status: str = "pending",
    headline_status: str = "configured",
    mapping_status: str = "configured",
) -> CoverageConfig:
    """Write coverage.yml + tier/excluded rule files and return the loaded config."""
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    tiers_config = {
        "version": 1,
        "source": "fixture tier rules",
        "cuda": {
            "status": "configured",
            "rules": tier_rules if tier_rules is not None else DEFAULT_TIER_RULES,
            "unknown_tier": "unknown",
            "file_priority": ["kernel", "extra", "core", "unknown"],
            "cadence": {"nightly_suite_regex": "^(nightly|weekly)-"},
        },
        "npu": {
            "status": npu_tiers_status,
            "pending_reason": "fixture NPU tier mapping pending",
            "rules": npu_tier_rules or [],
        },
    }
    (config_dir / "coverage_tiers.yml").write_text(
        yaml.safe_dump(tiers_config, sort_keys=False), encoding="utf-8"
    )
    excluded_config = excluded or {
        "version": None,
        "status": "pending",
        "source": "fixture NPU-Excluded pending",
        "pending_reason": "fixture excluded pending",
        "rules": [],
    }
    (config_dir / "coverage_excluded.yml").write_text(
        yaml.safe_dump(excluded_config, sort_keys=False), encoding="utf-8"
    )
    rules: dict[str, Any] = {
        "mapping": {
            "status": mapping_status,
            "version": 1 if mapping_status == "configured" else None,
            "key": "file_path",
            "source": "fixture",
            **({"pending_reason": "fixture mapping pending"} if mapping_status == "pending" else {}),
        },
        "headline": {
            "status": headline_status,
            "version": 1 if headline_status == "configured" else None,
            "metric": "enabled",
            "unit": "files",
            "formula": "npu_comparable_enabled_files / cuda_enabled_files * 100",
            "source": "fixture",
            **({"pending_reason": "fixture headline pending"} if headline_status == "pending" else {}),
        },
        "excluded": {
            "status": excluded_config["status"],
            "version": excluded_config.get("version"),
            "config": "coverage_excluded.yml",
            "source": "fixture",
            **({"pending_reason": "fixture excluded pending"} if excluded_config["status"] == "pending" else {}),
        },
        "tiers": {
            "status": "pending" if npu_tiers_status == "pending" else "configured",
            "version": 1,
            "config": "coverage_tiers.yml",
            "source": "fixture",
            "pending_reason": "fixture NPU tier mapping pending",
        },
    }
    coverage: dict[str, Any] = {
        "version": 1,
        "summary_source": "recomputed_from_registrations",
        "timezone": "Asia/Shanghai",
        "source": {
            "repo": "sgl-project/sglang",
            "cache_path": str(clone),
            "remote": "origin",
            "registered_dir": "test/registered",
            "multimodal_gen_dir": "python/sglang/multimodal_gen/test",
            "ci_register_path": "python/sglang/test/ci/ci_register.py",
        },
        "parser": {"version": "1.0"},
        "rules": rules,
        "special_items": {
            "multimodal_gen_included": True,
            "full_suite_included": True,
            "full_suite_label": "manual",
            "empty_suite_handling": "unknown",
            "workflow_matrix_parsing": False,
        },
        "history": {
            "enabled": history_enabled,
            "days": list(days),
            "recently_added_days": recently_added_days,
            "fetch_missing_blobs": fetch_missing_blobs,
            "fetch_batch_size": 10,
            "fetch_timeout_seconds": 30,
            "cache_dir": "cache/coverage",
        },
        "output": {
            "overview": "overview.json",
            "trends_pattern": "trends-days-{days}.json",
            "recently_added": "recently-added.json",
        },
    }
    config_path = config_dir / "coverage.yml"
    config_path.write_text(yaml.safe_dump(coverage, sort_keys=False), encoding="utf-8")
    return load_coverage_config(config_path)


def reg(
    path: str,
    *,
    backend: str = "NPU",
    suite: str = "extra-a-test-npu",
    est_time: float = 10.0,
    nightly: bool = False,
    disabled: str | None = None,
) -> Registration:
    """Build a Registration directly for pure rules tests."""
    return Registration(
        path=path,
        backend=backend,
        suite=suite,
        est_time=est_time,
        nightly=nightly,
        disabled=disabled,
    )


def excluded_rules_config(rules: list[dict[str, Any]]) -> dict[str, Any]:
    """Return a configured coverage_excluded.yml mapping with ``rules``."""
    return {
        "version": 1,
        "status": "configured",
        "source": "fixture business-confirmed exclusions",
        "rules": rules,
    }
