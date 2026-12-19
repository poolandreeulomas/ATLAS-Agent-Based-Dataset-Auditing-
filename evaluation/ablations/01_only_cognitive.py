"""Progressive ablation 01 — Only Cognitive Chain (`execution_mode="cognitive_only"`).

Runs metadata extraction, semantic compression, hypothesis generation, ranking,
planning, and routing, then stops before workers, aggregation, state manager,
critic, and reporting (`stop_after_phase="router"`, `max_rounds=1`, `enable_critic=False`).

NOTE: This is ATLAS's existing cognitive-only mode (produces hypotheses/plans/routing,
not final audit findings). It is distinct from A1 (Direct ReAct single-agent baseline).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import run_ablation_variant  # noqa: E402


def main() -> int:
    return run_ablation_variant(
        variant_id="01_only_cognitive",
        variant_label="Only Cognitive Chain (stops after router)",
        description=__doc__ or "",
        execution_mode="cognitive_only",
        max_rounds=1,
        enable_critic=False,
    )


if __name__ == "__main__":
    raise SystemExit(main())
