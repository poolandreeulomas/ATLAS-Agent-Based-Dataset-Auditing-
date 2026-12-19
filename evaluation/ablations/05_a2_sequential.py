"""Ablation A2 — Sequential Execution (`full_batch`, 1 worker / 1 hypothesis at a time).

Retains the full cognitive layer, 3 rounds, critic, and reporting, while forcing
strictly sequential execution (`max_concurrent_workers=1`, `max_concurrent_hypotheses=1`)
to isolate parallel worker execution and measure wall-clock speedup.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import run_ablation_variant  # noqa: E402


def main() -> int:
    return run_ablation_variant(
        variant_id="05_a2_sequential",
        variant_label="A2: Full ATLAS Sequential (max_concurrent_workers=1, max_concurrent_hypotheses=1)",
        description=__doc__ or "",
        execution_mode="full_batch",
        max_rounds=3,
        enable_critic=True,
        max_concurrent_workers=1,
        max_concurrent_hypotheses=1,
    )


if __name__ == "__main__":
    raise SystemExit(main())
