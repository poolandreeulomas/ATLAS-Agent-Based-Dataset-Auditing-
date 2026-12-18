# Flood et al. (EuroS&P 2024) — Reproduction & Adaptation Log

Per Section 4.2 of [plan_de_evaluacion.md](../../../paper/plan_de_evaluacion.md), every deviation from upstream `DataBadSmells/DataBadSmells` (commit `88f3278a30ff3be33a49d072e53463ba2f800a09`) is recorded below.

## Excluded upstream components (out of tabular scope / downstream)

- `data/CIC18_trunc/*.tar.gz` — upstream sample archives (~hundreds of MB); we use our own frozen dataset partitions.
- `nb/` (including `nb/data/per_packet_data.tar.gz`, `AJSMA.ipynb`, `DomainAdaptation.ipynb`, `cade/`, `lucid.ipynb`, `ctu13_*.ipynb`) — downstream ML impact experiments and per-packet data, not the CSV heuristic auditor.
- Manual PCAP inspection steps from Flood et al. (e.g., *artificial diversity* packet-level checks) — outside tabular scope (`Tier 3`).
- `RollingImportancesTest`, `BackwardsPacketsTest`, `SiameseNetwork` — marked *Unused/Untested* in upstream `README.md`.

## Per-dataset status & adaptations

| Dataset | Metadata file | Reproduction / Adaptation | Deviations & notes |
|---|---|---|---|
| `D01` (`UNSW_NB15_testing-set.csv`, 175,341 rows) | `metadata_adapted/d01_unsw_nb15_train.json` | **Adaptation** | Upstream `metadata/unsw/metadata.json` targets raw `UNSW-NB15_1..4` CSVs (`srcip`, `dstport`, `benign_label="Benign"`, typo `"is_sm)ips_ports"`). Official 175k split (named `UNSW_NB15_testing-set.csv` in UNSW's release; `training-set.csv` is 82,332 rows) uses `id`, `benign_label="Normal"`, `"is_sm_ips_ports"`, and lacks `dstport` → **`PortTest` is not applicable**; `run_flood.py` bypasses `readFile()`'s unconditional `dst_port` coercion. Also note `id` makes every row unique, so `df.drop_duplicates()` drops 0 rows on load (unlike `D02`). |
| `D02` (`CICIDS2017` Wednesday raw) | `metadata_adapted/d02_cicids2017_wed_raw.json` | **Adaptation** | Upstream `metadata/cic/metadata.json` uses Improved CICIDS2017 column names (`Dst Port`, `Label`, `Flow ID`, `Src IP`, `Dst IP`, `Src Port`, `Timestamp`). Raw MachineLearningCVE CSV omits those 5 metadata columns and includes leading whitespace (e.g., `" Destination Port"`, `" Label"`). |
| `D03` (`CICIDS2017` Wednesday repaired) | *Pending* | TBD | If Engelen's Improved CICIDS2017 is used, check exact match against `upstream/metadata/cic/metadata.json`. |
| `D04` (`BoT-IoT` 200k sample) | *Pending* | TBD | Compare against `upstream/metadata/bot/metadata.json` once downloaded. |
| `D05` (`ToN-IoT` `Train_Test_Network.csv`) | *Pending* | TBD | Compare against `upstream/metadata/ton/metadata.json` once downloaded. |
| `D06` (`Clean-Synth-NIDS`) | *Pending* | **Adaptation** | Synthetic negative control (not in Flood et al.); `PortTest` N/A unless a synthetic port column is defined. |

## Environment log

- **Upstream pinned requirements:** `numpy==1.25.2`, `pandas==2.1.4`, `scikit-learn==1.3.2`, `scipy==1.11.4`, `matplotlib==3.8.0`, `seaborn==0.13.1`, `yellowbrick==1.4`.
- **Actual execution environment:** CPython `3.11.15` in dedicated venv `evaluation/baselines/flood_et_al/.venv` (gitignored), created via `uv venv --python 3.11 --seed` on 2026-12-18 with exact upstream pinned dependencies (`numpy==1.25.2`, `pandas==2.1.4`, `scikit-learn==1.3.2`, `scipy==1.11.4`, `matplotlib==3.8.0`, `seaborn==0.13.1`, `yellowbrick==1.4`). **No compatibility shims required.**
- **Notable upstream behaviour:** `upstream/src/data_manip.py:21` unconditionally drops exact duplicate rows (`df.drop_duplicates()`) on CSV load before running any test.
