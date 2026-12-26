"""AST registration parser and multimodal_gen synthesis for Coverage.

Registrations under ``test/registered/**/*.py`` are parsed with the **clone's
own upstream parser** (``python/sglang/test/ci/ci_register.py``): its
``RegistryVisitor`` is loaded dynamically from the recorded sglang checkout, so
suite/est_time/nightly/disabled semantics and validation stay identical to
upstream ``scripts/ci/utils/ci_coverage_report.py``. Parsing the raw text here
(not via ``ut_parse_one_file``) lets the history collector parse historical git
blobs without checking them out.

``multimodal_gen`` tests do not use ``register_*_ci``; upstream synthesizes
records from file paths + name tokens. Those rules are copied below from the
upstream report at parser version 1.0 (see ``_MM_GEN_*`` tables). Files that
match no rule are counted/returned as unmatched (e.g. upstream's ``cpu`` and
new ``unit/<subdir>`` trees) and never invented into a backend.

Every registration is normalized into :class:`Registration`, a small immutable
record independent of upstream classes so the rest of the collector, the blob
cache and the tests do not depend on the clone's dataclasses.
"""

from __future__ import annotations

import ast
import importlib.util
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from types import ModuleType
from typing import Any

from collector.coverage.source import (
    CoverageSourceError,
    SourceRepo,
    list_mm_gen_files,
    list_registered_files,
    read_source_file,
)

# Display order for backend tables/sections (matches upstream
# ci_coverage_report.BACKEND_DISPLAY_ORDER at parser version 1.0).
BACKEND_DISPLAY_ORDER: tuple[str, ...] = (
    "CUDA",
    "AMD",
    "NPU",
    "CPU",
    "XPU",
    "MUSA",
    "MLX",
    "MPS",
    "PPU",
    "MLU",
)

# --------------------------------------------------------------------------- #
# multimodal_gen rules, copied from upstream scripts/ci/utils/ci_coverage_report.py
# at the recorded parser version (see config/coverage.yml parser.version).
# --------------------------------------------------------------------------- #

MM_GEN_SUBDIR_BACKENDS: dict[str, tuple[str, ...]] = {
    "": ("CUDA",),
    "server": ("CUDA", "AMD"),
    "server/musa": ("MUSA",),
    "server/ascend": ("NPU",),
    "layers": ("CUDA",),
    "unit": ("CUDA", "AMD"),
    "cli": ("CUDA",),
    "manual": ("CUDA",),
    "single_test_file": ("CUDA",),
    "single_test_file/component_accuracy": ("CUDA",),
    "unit/realtime": ("CUDA",),
    "unit/sana_wm": ("CUDA",),
    "unit/progressive_resolution": ("CUDA",),
    "unit/musa/layers": ("MUSA",),
}

MM_GEN_FILE_BACKENDS: dict[str, tuple[str, ...]] = {
    "unit/realtime/test_causal_denoising.py": ("AMD",),
    "unit/realtime/test_output_materialization.py": ("AMD",),
    "unit/realtime/test_realtime_consistency_harness.py": ("AMD",),
    "unit/realtime/test_realtime_control_signals.py": ("AMD",),
    "unit/realtime/test_realtime_output_transport.py": ("AMD",),
    "unit/realtime/test_realtime_vae.py": ("AMD",),
    "unit/sana_wm/test_streaming_cached.py": ("AMD",),
    "unit/sana_wm/test_streaming_stage.py": ("AMD",),
    "unit/sana_wm/test_streaming_vae.py": ("AMD",),
    "unit/progressive_resolution/test_progressive.py": ("AMD",),
    "unit/sana_wm/test_streaming_realtime_path.py": ("AMD",),
    "unit/realtime/test_lingbot_causal_denoising.py": ("AMD",),
}

MM_GEN_HELPER_FILENAMES: frozenset[str] = frozenset({"test_utils.py"})

MM_GEN_FILENAME_BACKEND_TOKENS: dict[str, tuple[str, ...]] = {
    "musa": ("MUSA",),
    "npu": ("NPU",),
}


def folder_for_path(rel_path: str) -> str:
    """Return the upstream virtual folder for a repo-relative test path.

    ``test/registered/<folder>/...`` maps to ``<folder>``; multimodal_gen files
    map to ``mm_gen`` or ``mm_gen/<subdir>``; anything else is ``root``. Kept
    byte-for-byte compatible with upstream ``get_folder_name`` so folder counts
    match the upstream report.
    """
    parts = PurePosixPath(rel_path).parts
    if "multimodal_gen" in parts:
        try:
            mg_idx = parts.index("multimodal_gen")
            test_idx = parts.index("test", mg_idx)
            sub_parts = parts[test_idx + 1 : -1]
            if sub_parts:
                return "mm_gen/" + "/".join(sub_parts)
            return "mm_gen"
        except ValueError:
            pass
    if "registered" in parts:
        idx = parts.index("registered")
        if idx + 1 < len(parts) - 1:
            return parts[idx + 1]
    return "root"


@dataclass(frozen=True)
class Registration:
    """One normalized CI registration record."""

    path: str
    backend: str
    suite: str
    est_time: float
    nightly: bool
    disabled: str | None
    has_main_entry: bool = False

    @property
    def enabled(self) -> bool:
        return self.disabled is None

    @property
    def empty_suite(self) -> bool:
        """True for the empty-suite multi-node records (NQ-16 unknown bucket)."""
        return not self.suite.strip()

    @property
    def manual(self) -> bool:
        """``full-*`` suites are included but marked manual (NQ-16)."""
        return self.suite.startswith("full-")

    @property
    def headline_eligible(self) -> bool:
        """Enabled, non-empty-suite registration eligible for the headline."""
        return self.enabled and not self.empty_suite

    @property
    def folder(self) -> str:
        return folder_for_path(self.path)

    def compact(self) -> list[Any]:
        """Return the JSON-safe tuple stored in the parsed-blob cache."""
        return [
            self.backend,
            self.suite,
            self.est_time,
            bool(self.nightly),
            self.disabled,
            bool(self.has_main_entry),
        ]

    @classmethod
    def from_compact(cls, path: str, data: Sequence[Any]) -> "Registration":
        backend, suite, est_time, nightly, disabled, has_main = data
        return cls(
            path=path,
            backend=str(backend),
            suite=str(suite),
            est_time=float(est_time),
            nightly=bool(nightly),
            disabled=None if disabled is None else str(disabled),
            has_main_entry=bool(has_main),
        )


@dataclass(frozen=True)
class ParseError:
    """A test file that upstream AST parsing rejected."""

    path: str
    message: str


@dataclass
class SnapshotParseResult:
    """Result of parsing the current worktree snapshot."""

    registrations: list[Registration] = field(default_factory=list)
    registered_files: int = 0
    mm_gen_files: int = 0
    unmatched_mm_gen: list[str] = field(default_factory=list)
    errors: list[ParseError] = field(default_factory=list)
    registered_files_with_registrations: int = 0


@dataclass
class CurrentState:
    """Per-path state of the HEAD snapshot, shared by overview + history.

    ``registered`` maps every ``test/registered/**.py`` path to its parsed
    registrations (an empty tuple when the file declares none). ``mm_gen`` lists
    every ``multimodal_gen/test/**/test_*.py`` path; their registrations are
    synthesized on demand from the upstream path/name rules, so history only
    needs to track which paths exist at each commit.
    """

    registered: dict[str, tuple[Registration, ...]] = field(default_factory=dict)
    mm_gen: list[str] = field(default_factory=list)
    registered_files: int = 0
    unmatched_mm_gen: list[str] = field(default_factory=list)
    errors: list[ParseError] = field(default_factory=list)


class _UnsupportedParserLayout(CoverageSourceError):
    pass


def load_upstream_registry(source: SourceRepo) -> ModuleType:
    """Load the clone's ``ci_register.py`` and return the module.

    Raises:
        CoverageSourceError: if the module cannot be loaded or does not expose
            ``RegistryVisitor``; Coverage will not fall back to a divergent
            hand-written AST visitor.
    """
    path = source.root / source.ci_register_path
    if not path.is_file():
        raise CoverageSourceError(
            f"upstream AST registry module not found: {path}; Coverage parses "
            "test registrations with the sglang clone's own ci_register.py"
        )
    spec = importlib.util.spec_from_file_location(
        "_coverage_upstream_ci_register", path
    )
    if spec is None or spec.loader is None:
        raise CoverageSourceError(f"cannot load upstream parser module: {path}")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # pragma: no cover - defensive; upstream import error
        raise CoverageSourceError(
            f"failed to load upstream parser {path}: {type(exc).__name__}: {exc}"
        ) from exc
    if not hasattr(module, "RegistryVisitor"):
        raise _UnsupportedParserLayout(
            f"{path} no longer exposes RegistryVisitor; update the Coverage "
            "parser (parser.version) for the new upstream AST layout"
        )
    return module


class RegistrationParser:
    """Parse registrations from files, blobs or the current worktree."""

    def __init__(self, source: SourceRepo) -> None:
        self.source = source
        self._module = load_upstream_registry(source)
        self._visitor_cls = self._module.RegistryVisitor

    def parse_registered_content(
        self, rel_path: str, content: str
    ) -> list[Registration]:
        """Parse one ``test/registered`` file's text into registrations.

        Raises:
            ValueError: if the upstream visitor rejects the file (syntax error,
                malformed register_* call, unsupported argument). Callers decide
                whether to record a warning (current snapshot) or cache the
                failure (history).
        """
        tree = ast.parse(content, filename=rel_path)
        visitor = self._visitor_cls(filename=rel_path)
        visitor.visit(tree)
        has_main = bool(getattr(visitor, "has_main_entry", False))
        records: list[Registration] = []
        for raw in visitor.registries:
            suite = raw.effective_suite
            records.append(
                Registration(
                    path=rel_path,
                    backend=raw.backend.name,
                    suite="" if suite is None else str(suite),
                    est_time=float(raw.est_time),
                    nightly=(
                        bool(raw.nightly)
                        or getattr(raw, "stage", None) == "nightly"
                        or str(suite or "").startswith("nightly-")
                    ),
                    disabled=None if raw.disabled is None else str(raw.disabled),
                    has_main_entry=has_main,
                )
            )
        return records

    def mm_gen_subdir(self, rel_path: str) -> str | None:
        """Return the subdir under multimodal_gen/test, or None if outside it."""
        mm_parts = PurePosixPath(self.source.multimodal_gen_dir).parts
        parts = PurePosixPath(rel_path).parts
        if len(parts) <= len(mm_parts) or parts[: len(mm_parts)] != mm_parts:
            return None
        return "/".join(parts[len(mm_parts) : -1])

    def mm_gen_backends(self, rel_path: str) -> tuple[str, ...] | None:
        """Return synthesized backends for one multimodal_gen file, or None."""
        if not rel_path.endswith(".py"):
            return None
        filename = PurePosixPath(rel_path).name
        if not filename.startswith("test_") or filename in MM_GEN_HELPER_FILENAMES:
            return None
        subdir = self.mm_gen_subdir(rel_path)
        if subdir is None:
            return None
        sub_rel = (
            f"{subdir}/{filename}" if subdir else filename
        )
        tokens = set(filename[:-3].split("_"))
        backends: tuple[str, ...] = MM_GEN_FILE_BACKENDS.get(sub_rel, ())
        if not backends:
            for token, override in MM_GEN_FILENAME_BACKEND_TOKENS.items():
                if token in tokens:
                    backends = override
                    break
        if not backends:
            backends = MM_GEN_SUBDIR_BACKENDS.get(subdir, ())
        return backends or None

    def synthesize_mm_gen(self, rel_path: str) -> list[Registration]:
        """Return the synthesized multimodal_gen registrations for one file."""
        backends = self.mm_gen_backends(rel_path)
        if not backends:
            return []
        filename = PurePosixPath(rel_path).name
        nightly = "nightly" in set(filename[:-3].split("_"))
        return [
            Registration(
                path=rel_path,
                backend=backend,
                suite=f"mm-gen-{backend.lower()}",
                est_time=0.0,
                nightly=nightly,
                disabled=None,
            )
            for backend in backends
        ]

    def parse_current_state(self, *, include_mm_gen: bool = True) -> CurrentState:
        """Parse the worktree into per-path state (registered + mm_gen paths)."""
        state = CurrentState()
        for rel_path in list_registered_files(self.source):
            state.registered_files += 1
            try:
                content = read_source_file(self.source, rel_path)
                records = self.parse_registered_content(rel_path, content)
            except Exception as exc:  # isolate one bad file, like upstream
                state.errors.append(
                    ParseError(path=rel_path, message=f"{type(exc).__name__}: {exc}")
                )
                state.registered[rel_path] = ()
                continue
            state.registered[rel_path] = tuple(records)
        if include_mm_gen:
            for rel_path in list_mm_gen_files(self.source):
                state.mm_gen.append(rel_path)
                if self.mm_gen_backends(rel_path) is None:
                    state.unmatched_mm_gen.append(rel_path)
        return state

    def flatten_state(self, state: CurrentState) -> list[Registration]:
        """Flatten per-path state into the registration list used by rules."""
        records: list[Registration] = []
        for path in sorted(state.registered):
            records.extend(state.registered[path])
        for path in sorted(state.mm_gen):
            records.extend(self.synthesize_mm_gen(path))
        return records

    def parse_snapshot(self, *, include_mm_gen: bool = True) -> SnapshotParseResult:
        """Parse every registered file and synthesize multimodal_gen records."""
        state = self.parse_current_state(include_mm_gen=include_mm_gen)
        return SnapshotParseResult(
            registrations=self.flatten_state(state),
            registered_files=state.registered_files,
            mm_gen_files=len(state.mm_gen),
            unmatched_mm_gen=list(state.unmatched_mm_gen),
            errors=list(state.errors),
            registered_files_with_registrations=sum(
                1 for regs in state.registered.values() if regs
            ),
        )


def registrations_for_paths(
    parser: RegistrationParser,
    registered_regs_by_path: dict[str, Sequence[Registration]],
    mm_gen_paths: Iterable[str],
) -> list[Registration]:
    """Combine per-path registered registrations with mm_gen synthesis.

    Used by the history walk: state keeps parsed registrations for
    ``test/registered`` paths and a path set for multimodal_gen files (whose
    records are path-derived), then flattens to the same list shape as the
    current snapshot.
    """
    records: list[Registration] = []
    for path in sorted(registered_regs_by_path):
        records.extend(registered_regs_by_path[path])
    for path in sorted(mm_gen_paths):
        records.extend(parser.synthesize_mm_gen(path))
    return records
