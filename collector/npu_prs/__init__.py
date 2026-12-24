"""NPU PRs collector package.

Public entry point: :func:`collector.npu_prs.service.collect_npu_prs`, also
re-exported here. See ``docs/specs/004-npu-prs/spec.md`` and
``docs/design/02-data-contracts.md`` §5 + §8.2 for the confirmed rules.
"""

from __future__ import annotations

from .config import NpuPrsConfig, load_config, parse_config
from .service import collect_npu_prs

__all__ = ["NpuPrsConfig", "collect_npu_prs", "load_config", "parse_config"]
