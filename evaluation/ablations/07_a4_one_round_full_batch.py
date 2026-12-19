"""Ablation A4 (Strict Parity) — Single Round via `full_batch` (`max_rounds=1`).

Uses `execution_mode="full_batch"` with `max_rounds=1` and `enable_critic=True` so
that `final_audit` and `final_batch_report` match `04_added_3_rounds.py` identically.
This cleanly isolates 1 round vs. 3 rounds without the `full_round` report asymmetry.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import run_ablation_variant  # noqa: E402


def main() -> int:
    return run_ablation_variant(
        variant_id="07_a4_one_round_full_batch",
        variant_label="A4 (Strict): Full ATLAS Pipeline with max_rounds=1 (final_audit + final_batch_report)",
        description=__doc__ or "",
        execution_mode="full_batch",
        max_rounds=1,
        enable_critic=True,
    )


if __name__ == "__main__":
    raise SystemExit(main())
