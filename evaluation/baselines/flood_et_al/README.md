# Baseline E3a — Flood et al. (EuroS&P 2024)

Reference implementation from **Flood, Engelen, Aspinall, & Desmet (2024)**, *Bad Design Smells in Benchmark NIDS Datasets* (IEEE EuroS&P 2024):
- Upstream repo: <https://github.com/DataBadSmells/DataBadSmells>
- Pinned commit: `88f3278a30ff3be33a49d072e53463ba2f800a09` (2024-03-25)

## What is extracted (CSV-only, no PCAP)

The upstream repo is **~1 GB** because of compressed archives in `data/` and `nb/data/per_packet_data.tar.gz`. However, the entire heuristic auditing tool in `src/` is **~59 KB** and operates **strictly on tabular CSV files** (zero PCAP libraries or packet-level code).

Use `fetch_upstream.py` to pull only `src/`, `metadata/`, `scripts/`, `requirements.txt`, and `README.md` into `upstream/` (**do not commit `upstream/`** — the upstream repository has no `LICENSE` file, so `upstream/` is gitignored):

```bash
python evaluation/baselines/flood_et_al/fetch_upstream.py
```

## Paper-used tests (from upstream `scripts/*_calculations.sh`)

Run only the **4 heuristic tests** actually used in the paper (skip the 3 unused/untested ones noted in upstream's README: `RollingImportancesTest`, `BackwardsPacketsTest`, `SiameseNetwork`):

1. `CosineTest` — cluster-based cosine similarity & identical-flow ratio (`[0, 1]`).
2. `PortTest` — percentage of flows on `ignore_ports` background destination ports (`[0, 1]`).
3. `SingleFeatureEfficacyTest` — single-feature Random Forest F1 score per column (JSON).
4. `NearestNeighboursTest` — Edited Nearest Neighbours misclassification ratio (`[0, 1]`).

Optional distribution metrics/divergences in `upstream/src/metrics.py` (`GiniImpurity`, `InfoGain`, `Entropy`, `NormalisedEntropy`, `KLDivergence`, `JSDivergence`, `KSTest`, `KSTestKDE`, `EMDistance`) can also be invoked via `--metric`.

## Python environment & compatibility notes

Upstream `requirements.txt` pins older packages (`numpy==1.25.2`, `pandas==2.1.4`, `scikit-learn==1.3.2`, `scipy==1.11.4`, `seaborn==0.13.1`, `yellowbrick==1.4`). Running directly inside ATLAS's Python 3.13 `.venv` (`scipy 1.17`, `pandas 3.0`, `sklearn 1.8`) hits three incompatibilities:

1. `upstream/src/utils.py:7` imports `yellowbrick.cluster.KElbowVisualizer` (used by `CosineTest`; not installed in ATLAS `.venv`).
2. `upstream/src/tests.py:8` imports `seaborn` at module top level (not installed in ATLAS `.venv`).
3. `upstream/src/metrics.py:4` imports `from scipy.stats import kde` (removed in modern SciPy; replaced by `gaussian_kde`).

**Recommended reproduction option:** Create a dedicated Python 3.10/3.11 virtual environment inside `evaluation/baselines/flood_et_al/.venv` (gitignored) and run `pip install -r upstream/requirements.txt`. If using a newer Python with compatibility shims instead, log it as an **adaptation** in `reproduction_log.md`.

## Upstream `data_manip.py` quirks (keep `upstream/` verbatim)

- **Mandatory `dst_port` on load:** `readFile()` (`data_manip.py:14-18`) requires `metadata["dst_port"]` to exist and be numeric even for non-port tests. `D01` (`UNSW_NB15_training-set.csv`) has no `dstport` column, so a thin wrapper must allow `dst_port: null` and skip `PortTest` as `not_applicable`.
- **Silent deduplication:** `readFile()` (`data_manip.py:21`) calls `df.drop_duplicates()` unconditionally before running any test (including `CosineTest`).
- **No whitespace stripping on headers:** Raw `CICIDS2017` CSVs (`D02`) have leading spaces in column names (e.g., `" Destination Port"`, `" Label"`).
- **Strict `drop_fields`:** `_reformatForML()` (`data_manip.py:58`) calls `df.drop(drop_fields, axis=1)` without `errors="ignore"`.

Adapted metadata JSONs for `D01` and `D02` are stored in `metadata_adapted/` and documented in [reproduction_log.md](./reproduction_log.md).

## Running with `run_flood.py` (from `nids-smell-audit/`)

```powershell
# D01 — UNSW-NB15 175,341-row split (UNSW's swapped filename is testing-set.csv; PortTest auto-skipped because dst_port is null)
.\evaluation\baselines\flood_et_al\.venv\Scripts\python.exe `
    .\evaluation\baselines\flood_et_al\run_flood.py `
    --dataset-id D01 `
    --csv .\data\UNSW_NB15\UNSW_NB15_testing-set.csv `
    --metadata .\evaluation\baselines\flood_et_al\metadata_adapted\d01_unsw_nb15_train.json

# D02 — CICIDS2017 Wednesday raw
.\evaluation\baselines\flood_et_al\.venv\Scripts\python.exe `
    .\evaluation\baselines\flood_et_al\run_flood.py `
    --dataset-id D02 `
    --csv .\data\cic_ids_2017\Wednesday-workingHours.pcap_ISCX.csv `
    --metadata .\evaluation\baselines\flood_et_al\metadata_adapted\d02_cicids2017_wed_raw.json
```

Use `--targets Worms` and/or `--tests CosineTest` to run a quick subset. Outputs are written to `evaluation/outputs/baselines/flood_et_al/<dataset-id>/` (timestamped JSON + `latest.json`).
