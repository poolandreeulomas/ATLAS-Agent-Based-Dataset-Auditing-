# Architectural Ablations & Progressive Modes (`evaluation/ablations/`, E2)

Thin, **zero-drift** launcher wrappers around the authoritative `atlas.runtime.partition.orchestrator.run_phase3a_batch()`. Instead of copying ATLAS's orchestrator (which would drift out of sync), each script fixes **only** the runtime flags for one variant and reads every shared hyperparameter from a single frozen JSON file:

- **Frozen shared config:** [evaluation/configs/ablation_common.json](../configs/ablation_common.json) (auto-loaded by default; SHA-256 hash and any CLI overrides are recorded in every `eval_manifest.json`).
- **Outputs:** `evaluation/outputs/ablations/<variant>/<dataset-id>/<seed-label>/` (gitignored).

This guarantees all variants run with identical `model`, `temperature`, `selection_budget`, `max_worker_steps`, `max_worker_retries`, `max_tasks_per_hypothesis`, `allow_critic_early_stop`, and `disable_neighborhood` regardless of `.env` edits.

## Script Inventory

### Progressive build-up (existing ATLAS modes)

| Script | Underlying runtime flags | What runs | Maps to E2 |
|---|---|---|---|
| [01_only_cognitive.py](./01_only_cognitive.py) | `cognitive_only`, `max_rounds=1`, `enable_critic=False` | Metadata + semantic + hyp gen/rank/plan + router (stops before workers; **skips** initial prechecks) | Progressive step 1 *(not A1!)* |
| [02_added_workers.py](./02_added_workers.py) | `cognitive_workers`, `max_rounds=1`, `enable_critic=False` | + prechecks + parallel workers + per-hyp aggregation (stops before state/critic) | Progressive step 2 |
| [03_added_critic.py](./03_added_critic.py) | `full_round`, `max_rounds=1`, `enable_critic=True` | + state manager + critic + `round_report` (1 round; no `final_audit`) | Progressive step 3 |
| [04_added_3_rounds.py](./04_added_3_rounds.py) | `full_batch`, `max_rounds=3`, `enable_critic=True` | Full 3 rounds + critic + `final_audit` + `final_batch_report` | **Full ATLAS reference** |

### Controlled SIGMETRICS ablations (`A2`, `A3`, `A4`)

| Script | Underlying runtime flags | Isolates |
|---|---|---|
| [00_a1_direct_react.py](./00_a1_direct_react.py) | Standalone single ReAct loop (`--max-steps 40`, same perception + 2 prechecks + 13 tools) | **A1 / Single-agent baseline:** Cognitive layer & multi-agent architecture removed |
| [05_a2_sequential.py](./05_a2_sequential.py) | `full_batch`, `max_rounds=3`, `enable_critic=True`, `workers=1`, `hyps=1` | **A2:** Sequential vs. parallel worker execution (wall-clock speedup) |
| [06_a3_no_critic.py](./06_a3_no_critic.py) | `full_batch`, `max_rounds=3`, `enable_critic=False` | **A3:** Critic & `final_audit` stage removed |
| [07_a4_one_round_full_batch.py](./07_a4_one_round_full_batch.py) | `full_batch`, `max_rounds=1`, `enable_critic=True` | **A4 (strict parity):** 1 round vs. 3 rounds with identical `final_audit` + `final_batch_report` |

> **Known `orchestrator.py` asymmetries (document in paper):**
> 1. `01_only_cognitive.py` (`cognitive_only`) skips the 2 deterministic precheck tools (`duplication_analysis`, `row_order_leakage_analysis`); `00`, `02`–`07` run them.
> 2. `03_added_critic.py` (`full_round`) emits `round_report` without `final_audit`, whereas `04`–`07` (`full_batch`) emit `final_batch_report` (and `final_audit` when critic is enabled). Use **`07_a4_one_round_full_batch.py`** (not `03`) for a strict paired comparison against `04_added_3_rounds.py`.

## Usage (from `nids-smell-audit/`)

All scripts automatically load `evaluation/configs/ablation_common.json`. Validate any variant with `--dry-run` (0 LLM calls):

```powershell
..\.venv\Scripts\python.exe .\evaluation\ablations\07_a4_one_round_full_batch.py `
    --dataset-id D01 `
    --csv .\data\UNSW_NB15\UNSW_NB15_testing-set.csv `
    --config-name unsw_nb15 `
    --seed-label s1 `
    --dry-run
```

For `E4` (different model) or `E6` (anonymized `L0`), pass explicit overrides (logged automatically under `cli_overrides` in `eval_manifest.json`), e.g. `--model <name>` or `--dataset-config .\evaluation\configs\l0_p02_config.json --representation L0`.
