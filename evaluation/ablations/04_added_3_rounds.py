"""Progressive ablation 04 — Added 3 Rounds / Full ATLAS (`execution_mode="full_batch"`).

Reference full ATLAS configuration: 3 iterative rounds, parallel workers,
aggregation, state manager, critic + final audit, and final batch report.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import run_ablation_variant  # noqa: E402


def main() -> int:
    return run_ablation_variant(
        variant_id="04_added_3_rounds",
        variant_label="Full ATLAS (3 rounds + critic + final audit + report)",
        description=__doc__ or "",
        execution_mode="full_batch",
        max_rounds=3,
        enable_critic=True,
    )


if __name__ == "__main__":
    raise SystemExit(main())
