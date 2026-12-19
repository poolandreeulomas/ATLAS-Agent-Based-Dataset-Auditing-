"""Progressive ablation 03 — Added Critic / A4 Single Round (`execution_mode="full_round"`).

Extends `02_added_workers` with state manager, critic feedback, and round report,
running exactly 1 round (`max_rounds=1`, `enable_critic=True`). Also serves as
SIGMETRICS ablation A4 (single round vs. 3 rounds in `04_added_3_rounds.py`).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import run_ablation_variant  # noqa: E402


def main() -> int:
    return run_ablation_variant(
        variant_id="03_added_critic",
        variant_label="Progressive Step 3: 1 Full Round + State Manager + Critic + Round Report",
        description=__doc__ or "",
        execution_mode="full_round",
        max_rounds=1,
        enable_critic=True,
    )


if __name__ == "__main__":
    raise SystemExit(main())
