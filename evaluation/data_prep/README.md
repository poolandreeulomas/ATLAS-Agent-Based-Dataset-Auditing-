# Dataset Preparation Scripts (`evaluation/data_prep/`)

Scripts for preparing evaluation partitions, synthetic controls, and `L0` anonymized inputs (raw and generated CSVs are written under `data/` and gitignored via `data/**/*.csv`).

## 1. `L0` Semantic Anonymizer (`anonymize_l0.py`, Experiment E6)

Produces a reduced-semantic (`L0`) copy of a dataset while preserving all numerical distributions, `NaN`/`Inf`, exact duplicates, cardinality, correlations, and row order (verified automatically before exit):

- Feature columns → `f_01`, `f_02`, …
- Label column → `target` (`class_0` = benign/normal; `class_1`, `class_2`, … = attacks ordered by descending frequency)
- Auxiliary stratification columns → `aux_01`, … (`aux_01_v0`, …)
- Ignored columns → `ign_01`, …
- Non-numeric categorical features → `f_XX_v0`, … (`NaN` preserved)
- Emits a neutral ATLAS `DatasetConfig` JSON (`evaluation/configs/l0_<alias>_config.json`) with **leakage checks** against ATLAS's `partition_context.py` keyword list and dataset names.
- Emits a reversible codebook (`evaluation/data_prep/codebooks/l0_<alias>_codebook.json`) for **post-hoc E1a/E1b matching only** — never pass it to ATLAS during an `L0` run.

### Usage (from `nids-smell-audit/`)

```powershell
# D02 — CICIDS2017 Wednesday raw (primary E6 target)
..\.venv\Scripts\python.exe .\evaluation\data_prep\anonymize_l0.py `
    --csv .\data\cic_ids_2017\Wednesday-workingHours.pcap_ISCX.csv `
    --config-name cic_ids_2017 `
    --alias P02

# D01 — UNSW-NB15 175k split (optional second E6 target)
..\.venv\Scripts\python.exe .\evaluation\data_prep\anonymize_l0.py `
    --csv .\data\UNSW_NB15\UNSW_NB15_testing-set.csv `
    --config-name unsw_nb15 `
    --alias P01
```

Pass `--shuffle-columns --seed 42` if you also want to permute feature column order.

> **Scope note:** `L0` removes semantic identifiers only; numeric values (e.g., port 80, TTL 254) stay verbatim. Treat E6 as a sensitivity analysis to semantic identifiers, not proof of zero memorization.

---

## 2. Synthetic Controls `D06` & `D06b` (`generate_synth_nids.py`, E1 / E1c)

- **`D06` (`Clean-Synth-NIDS`):** `100,000 × 35` numeric features (`f_01..f_35`), 4 balanced classes (`BENIGN`, `Attack_A`, `Attack_B`, `Attack_C`, 25k each), mild correlations (`|r| < 0.6`), subtle distributed multivariate shifts (no univariate shortcuts), shuffled rows, zero duplicates/`NaN`/`Inf`/constants. Used to measure pure FPR.
- **`D06b` (`Synth-Injected-NIDS`, `--with-injected`):** Copy of `D06` with 5 ground-truth injected smells (`INJ-01` 20% exact duplicates, `INJ-02` constants `f_34`/`f_35`, `INJ-03` shortcut `f_33`, `INJ-04` exact redundant pair `f_32 == f_01`, `INJ-05` `Attack_C` downsampled to 200 rows).

### Usage (from `nids-smell-audit/`)

```powershell
..\.venv\Scripts\python.exe .\evaluation\data_prep\generate_synth_nids.py --with-injected
```

Outputs `data/synthetic/*.csv` (gitignored), `evaluation/configs/d06_clean_synth_config.json`, and `evaluation/data_prep/manifests/d06_synth_manifest.json` (SHA-256 + ground-truth injection spec).

