# Baseline E3b — Fixed Deterministic Tool Pipeline (Rubric Baseline C)

Non-adaptive baseline that runs **ATLAS's exact deterministic tool suite** (`atlas.tools.registry.run_tool` + `atlas.tools.contracts.normalize_legacy_tool_result`) and data loader (`atlas.tools.common.resolve_tool_inputs`) with **zero LLM calls**, **zero hypothesis generation**, **zero routing**, and **zero critic feedback**, using pre-registered thresholds in [thresholds.json](./thresholds.json).

## Purpose

Directly tests *"What does ATLAS's adaptive LLM investigation loop add over running its own statistical tools in a fixed script with fixed thresholds?"* (Section 4.3 of [plan_de_evaluacion.md](../../../paper/plan_de_evaluacion.md)).

## Pipeline stages

1. **Stage 0 — Raw CSV hygiene:** Duplicate column headers, surrounding header whitespace, empty (all-`NaN`) rows, `NaN`/`Inf` counts per column, and multi-class imbalance (including `auxiliary_stratification_columns` such as `attack_cat`).
2. **Stage 1 — Dataset-scope ATLAS tools:** `duplication_analysis`, `row_order_leakage_analysis`, and `subgroup_stratified_analysis("__auxiliary__")` (when auxiliary columns are configured).
3. **Stage 2 — Per-feature ATLAS tools (all valid numeric features):**
   - *Fast set (always run):* `cardinality_analysis`, `feature_summary`, `distribution_analysis`, `correlation`, `wasserstein`, `feature_relation`, `dependency_concentration_analysis`, `shortcut_analysis`.
   - *Slow set (`--mode full`, default):* `conditional_feature_analysis`, `neighborhood_consistency_analysis` (respecting `is_tool_enabled()`).
4. **Stage 3 — Pre-registered rule engine:** Emits structured alerts in `latest_alerts.json` (plus full normalized tool outputs in `*_tool_runs.json`), deduplicating symmetric pairwise alerts (`A|B` == `B|A`).

## Usage (from `nids-smell-audit/`)

```powershell
# D01 — UNSW-NB15 175,341-row split (full sweep)
..\.venv\Scripts\python.exe .\evaluation\baselines\deterministic_pipeline\run_deterministic.py `
    --dataset-id D01 `
    --csv .\data\UNSW_NB15\UNSW_NB15_testing-set.csv `
    --config-name unsw_nb15

# D02 — CICIDS2017 Wednesday raw (full sweep)
..\.venv\Scripts\python.exe .\evaluation\baselines\deterministic_pipeline\run_deterministic.py `
    --dataset-id D02 `
    --csv .\data\cic_ids_2017\Wednesday-workingHours.pcap_ISCX.csv `
    --config-name cic_ids_2017
```

For external datasets (`D04–D06`), pass `--dataset-config path/to/config.json` (or omit to use ATLAS's `infer_dataset_config()`). Use `--mode fast` or `--max-features 5` for quick smoke tests (flagged as `is_partial_sweep: true` in the output JSON).

Outputs are written to `evaluation/outputs/baselines/deterministic_pipeline/<dataset-id>/` (gitignored).
