"""Progressive ablation 02 — Added Workers (`execution_mode="cognitive_workers"`).

Extends `01_only_cognitive` by executing parallel worker agents and per-hypothesis
aggregation, then stops before state manager, critic, and reporting
(`stop_after_phase="aggregation"`, `max_rounds=1`, `enable_critic=False`).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import run_ablation_variant  # noqa: E402


def main() -> int:
    return run_ablation_variant(
        variant_id="02_added_workers",
        variant_label="Cognitive + Parallel Workers + Aggregation (stops before state/critic)",
        description=__doc__ or "",
        execution_mode="cognitive_workers",
        max_rounds=1,
        enable_critic=False,
    )


if __name__ == "__main__":
    raise SystemExit(main())
