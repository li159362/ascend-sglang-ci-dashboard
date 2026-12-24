"""Coverage collector package.

Public entry point: :func:`collector.coverage.service.collect_coverage`, which
parses the upstream sglang clone, computes the NPU-vs-NVIDIA enabled file-path
coverage headline, and atomically publishes

* ``<site>/api/coverage/overview.json``
* ``<site>/api/coverage/trends-days-<N>.json`` (NQ-17 D history backfill)
* ``<site>/api/coverage/recently-added.json``

The collector is rule-driven (``config/coverage*.yml``) and pending-aware:
NPU-Excluded and NPU tier mapping are pending business confirmations, so their
outputs are ``null``/pending rather than guessed (contract section 8.1).
"""

from collector.coverage.config import CoverageConfig, load_coverage_config
from collector.coverage.service import collect_coverage

__all__ = ["CoverageConfig", "collect_coverage", "load_coverage_config"]
