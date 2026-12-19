"""Ablation A3 — No Critic (`full_batch`, `max_rounds=3`, `enable_critic=False`).

Retains the full cognitive layer, parallel workers, aggregation, state manager,
3 rounds, and final batch report, with the critic and final-audit stages disabled.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import run_ablation_variant  # noqa: E402


def main() -> int:
    return run_ablation_variant(
        variant_id="06_a3_no_critic",
        variant_label="A3: Full ATLAS without Critic (3 rounds, enable_critic=False)",
        description=__doc__ or "",
        execution_mode="full_batch",
        max_rounds=3,
        enable_critic=False,
    )


if __name__ == "__main__":
    raise SystemExit(main())
