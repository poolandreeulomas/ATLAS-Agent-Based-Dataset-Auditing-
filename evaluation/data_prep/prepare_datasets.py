"""Unified Dataset Preparation & Manifest Generator (D01-D12 + D06b).

Leaves all raw downloaded files untouched and writes derived evaluation CSVs to
`data/prepared/` (gitignored). Generates:
  - `evaluation/data_prep/manifests/datasets_manifest.json` (SHA-256, shapes, class counts)
  - Stratified/uniform 200k samples for large multi-GB datasets (`D04`, `D07`, `D08`, `D09`, `D10`)
  - Headered CSV conversions for `D11` (KDD99 10%) and `D12` (NSL-KDD KDDTrain+)

Usage (from workspace root or nids-smell-audit/):
    python evaluation/data_prep/prepare_datasets.py
    python evaluation/data_prep/prepare_datasets.py --datasets D07 D10 D11 D12
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
EVAL_ROOT = HERE.parent
REPO_ROOT = EVAL_ROOT.parent


def _rel_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()
DATA_DIR = REPO_ROOT / "data"
PREPARED_DIR = DATA_DIR / "prepared"
MANIFEST_PATH = HERE / "manifests" / "datasets_manifest.json"
DEFAULT_SEED = 2027


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_kdd_headers(names_path: Path) -> list[str]:
    cols: list[str] = []
    for i, line in enumerate(names_path.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if i == 0 or not line:
            continue
        cols.append(line.split(":")[0].strip())
    cols.append("label")
    return cols


def _stratified_sample_df(
    df: pd.DataFrame,
    label_col: str,
    target_n: int,
    seed: int,
    *,
    preserve_all_labels: set[str] | None = None,
    min_per_class: int = 0,
) -> pd.DataFrame:
    """Proportional stratified sample keeping 100% of specified rare classes."""
    rng = np.random.default_rng(seed)
    n_total = len(df)
    if n_total <= target_n:
        return df.iloc[rng.permutation(n_total)].reset_index(drop=True)

    labels_norm = df[label_col].astype(str).str.strip()
    vc = labels_norm.value_counts()
    preserve = preserve_all_labels or set()

    quotas: dict[str, int] = {}
    remaining_budget = target_n
    remaining_classes: list[tuple[str, int]] = []

    for cls, cnt in vc.items():
        cls_s = str(cls)
        cnt_i = int(cnt)
        if cls_s in preserve or (min_per_class > 0 and cnt_i <= min_per_class):
            quotas[cls_s] = cnt_i
            remaining_budget -= cnt_i
        else:
            remaining_classes.append((cls_s, cnt_i))

    if remaining_budget < 0:
        raise ValueError(f"Preserved classes exceed target_n={target_n}")

    rem_total = sum(cnt for _, cnt in remaining_classes)
    if rem_total > 0 and remaining_budget > 0:
        allocated = 0
        raw_shares = []
        for cls_s, cnt_i in remaining_classes:
            share = remaining_budget * (cnt_i / rem_total)
            base = min(cnt_i, max(min_per_class, int(share)))
            quotas[cls_s] = base
            allocated += base
            raw_shares.append((share - int(share), cls_s, cnt_i))
        diff = remaining_budget - allocated
        if diff > 0:
            for _, cls_s, cnt_i in sorted(raw_shares, reverse=True):
                if diff <= 0:
                    break
                if quotas[cls_s] < cnt_i:
                    quotas[cls_s] += 1
                    diff -= 1
        elif diff < 0:
            for _, cls_s, cnt_i in sorted(raw_shares):
                if diff >= 0:
                    break
                if quotas[cls_s] > min(cnt_i, min_per_class):
                    quotas[cls_s] -= 1
                    diff += 1

    chosen_indices: list[np.ndarray] = []
    for cls_s, q in quotas.items():
        idx = np.flatnonzero((labels_norm == cls_s).to_numpy())
        if len(idx) <= q:
            chosen_indices.append(idx)
        else:
            chosen_indices.append(rng.choice(idx, size=q, replace=False))

    all_idx = np.concatenate(chosen_indices)
    all_idx = rng.permutation(all_idx)
    return df.iloc[all_idx].reset_index(drop=True)


def _record_existing(ds_id: str, rel_path: str, label_col: str, note: str) -> dict[str, Any]:
    path = DATA_DIR / rel_path
    df = pd.read_csv(path, low_memory=False)
    df.columns = [c.strip() if isinstance(c, str) else c for c in df.columns]
    vc = {str(k): int(v) for k, v in df[label_col].astype(str).str.strip().value_counts().items()}
    return {
        "dataset_id": ds_id,
        "csv_path": _rel_path(path),
        "csv_sha256": _sha256(path),
        "rows": int(len(df)),
        "columns": int(df.shape[1]),
        "label_column": label_col,
        "class_counts": vc,
        "sampling": "none (full split)",
        "notes": note,
    }


def _prep_d04_bot_iot(target_n: int = 200_000, seed: int = DEFAULT_SEED) -> dict[str, Any]:
    """Single-pass streaming stratified sample of BoT-IoT preserving ALL Normal & Theft rows."""
    t0 = time.perf_counter()
    files = sorted(glob.glob(str(DATA_DIR / "bot_iot" / "data_*.csv")))
    files = [f for f in files if Path(f).name != "data_names.csv"]
    if not files:
        raise FileNotFoundError("No BoT-IoT data_*.csv files found in data/bot_iot/")

    rng = np.random.default_rng(seed)
    cap_per_major = target_n  # Worst-case single major class dominates (~52% DDoS)
    keep_all_classes = {"Normal", "Theft"}
    total_counts: Counter[str] = Counter()
    # Keep a fixed-size random sample per major class via priority sampling (keep lowest random key)
    kept_frames: dict[str, list[pd.DataFrame]] = {}
    kept_keys: dict[str, np.ndarray] = {}
    # Assign a small deterministic keep fraction per major class (BoT-IoT is ~73M rows; 1/120 yields ~600k candidates -> exact proportional 200k)
    expected_keep_per_major = 220_000
    approx_prob = 0.01  # ~1% kept for major classes (~730k rows? trim per-chunk via random keys!)
    max_pool_per_class = 220_000

    for idx_f, fp in enumerate(files, start=1):
        for chunk in pd.read_csv(fp, low_memory=False, chunksize=250_000):
            chunk.columns = [c.strip() for c in chunk.columns]
            cats = chunk["category"].astype(str).str.strip()
            vc = cats.value_counts()
            for cls_s, cnt in vc.items():
                total_counts[str(cls_s)] += int(cnt)

            for cls_s in vc.index:
                cls_str = str(cls_s)
                sub = chunk.loc[cats == cls_str]
                if cls_str in keep_all_classes:
                    kept_frames.setdefault(cls_str, []).append(sub)
                else:
                    # Bernoulli thinning (~1.5%) keeps memory tiny across 74 files while giving >>200k candidates
                    mask = rng.random(len(sub)) < 0.015
                    if mask.any():
                        kept_frames.setdefault(cls_str, []).append(sub.loc[mask])
        if idx_f % 15 == 0 or idx_f == len(files):
            print(f"    [D04] scanned {idx_f}/{len(files)} files ({sum(total_counts.values()):,} rows)")

    # Build exact proportional quotas matching full dataset totals (keeping 100% Normal & Theft)
    rem_budget = target_n
    quotas: dict[str, int] = {}
    majors: list[tuple[str, int]] = []
    for cls_str, cnt in total_counts.items():
        if cls_str in keep_all_classes:
            quotas[cls_str] = cnt
            rem_budget -= cnt
        else:
            majors.append((cls_str, cnt))

    major_total = sum(cnt for _, cnt in majors)
    allocated = 0
    fracs = []
    for cls_str, cnt in majors:
        share = rem_budget * (cnt / major_total)
        q = int(share)
        quotas[cls_str] = q
        allocated += q
        fracs.append((share - q, cls_str))
    for _, cls_str in sorted(fracs, reverse=True)[: max(0, rem_budget - allocated)]:
        quotas[cls_str] += 1

    parts = []
    for cls_str, q in quotas.items():
        pool = pd.concat(kept_frames.get(cls_str, []), ignore_index=True)
        if len(pool) > q:
            pick = rng.choice(len(pool), size=q, replace=False)
            pool = pool.iloc[pick]
        elif cls_str not in keep_all_classes and len(pool) < q:
            raise RuntimeError(f"BoT-IoT pool for {cls_str} too small: {len(pool)} < {q}")
        parts.append(pool)

    out_df = pd.concat(parts, ignore_index=True)
    out_df = out_df.iloc[rng.permutation(len(out_df))].reset_index(drop=True)
    # Strip string whitespace in category/subcategory
    out_df["category"] = out_df["category"].astype(str).str.strip()
    if "subcategory" in out_df.columns:
        out_df["subcategory"] = out_df["subcategory"].astype(str).str.strip()

    out_csv = PREPARED_DIR / "d04_bot_iot_200k.csv"
    out_df.to_csv(out_csv, index=False)
    sample_vc = {str(k): int(v) for k, v in out_df["category"].value_counts().items()}
    return {
        "dataset_id": "D04",
        "csv_path": _rel_path(out_csv),
        "csv_sha256": _sha256(out_csv),
        "rows": int(len(out_df)),
        "columns": int(out_df.shape[1]),
        "raw_total_rows": int(sum(total_counts.values())),
        "raw_class_counts": {k: int(v) for k, v in total_counts.items()},
        "label_column": "category",
        "class_counts": sample_vc,
        "sampling": f"stratified proportional ({target_n:,} rows, seed={seed}); 100% Normal & Theft preserved; keeps seq/pkSeqID/stime/ltime",
        "duration_s": round(time.perf_counter() - t0, 2),
    }


def _prep_d07_cicids2018(target_n: int = 200_000, seed: int = DEFAULT_SEED) -> dict[str, Any]:
    t0 = time.perf_counter()
    files = sorted(glob.glob(str(DATA_DIR / "cic_ids_2018" / "*.parquet")))
    if not files:
        raise FileNotFoundError("No parquet files found in data/cic_ids_2018/")

    # Pass 1: exact total class counts via parquet Label column only
    total_counts: Counter[str] = Counter()
    for fp in files:
        tbl = pq.read_table(fp, columns=["Label"])
        vc = pd.Series(tbl.column("Label").to_pylist()).astype(str).str.strip().value_counts()
        for k, v in vc.items():
            total_counts[str(k)] += int(v)

    rng = np.random.default_rng(seed)
    n_total = sum(total_counts.values())
    # Keep all tiny classes (<= 500 rows) + proportional rest
    rem_budget = target_n
    quotas: dict[str, int] = {}
    majors: list[tuple[str, int]] = []
    for k, cnt in total_counts.items():
        if cnt <= 500:
            quotas[k] = cnt
            rem_budget -= cnt
        else:
            majors.append((k, cnt))
    maj_total = sum(cnt for _, cnt in majors)
    allocated = 0
    fracs = []
    for k, cnt in majors:
        share = rem_budget * (cnt / maj_total)
        q = int(share)
        quotas[k] = q
        allocated += q
        fracs.append((share - q, k))
    for _, k in sorted(fracs, reverse=True)[: max(0, rem_budget - allocated)]:
        quotas[k] += 1

    # Pass 2: sample proportionally from each parquet file (using global thinning prob * 1.4, then trim exactly)
    pool_parts: dict[str, list[pd.DataFrame]] = {}
    for fp in files:
        df = pq.read_table(fp).to_pandas()
        lbl = df["Label"].astype(str).str.strip()
        df["Label"] = lbl
        for k in lbl.unique():
            ks = str(k)
            sub = df.loc[lbl == ks]
            if total_counts[ks] <= 500:
                pool_parts.setdefault(ks, []).append(sub)
            else:
                p = min(1.0, (quotas[ks] / total_counts[ks]) * 1.4 + 1e-4)
                mask = rng.random(len(sub)) < p
                if mask.any():
                    pool_parts.setdefault(ks, []).append(sub.loc[mask])

    parts = []
    for k, q in quotas.items():
        pool = pd.concat(pool_parts.get(k, []), ignore_index=True)
        if len(pool) > q:
            pool = pool.iloc[rng.choice(len(pool), size=q, replace=False)]
        parts.append(pool)

    out_df = pd.concat(parts, ignore_index=True)
    out_df = out_df.iloc[rng.permutation(len(out_df))].reset_index(drop=True)
    out_csv = PREPARED_DIR / "d07_cicids2018_200k.csv"
    out_df.to_csv(out_csv, index=False)
    sample_vc = {str(k): int(v) for k, v in out_df["Label"].value_counts().items()}
    return {
        "dataset_id": "D07",
        "csv_path": _rel_path(out_csv),
        "csv_sha256": _sha256(out_csv),
        "rows": int(len(out_df)),
        "columns": int(out_df.shape[1]),
        "raw_total_rows": int(n_total),
        "raw_class_counts": dict(total_counts),
        "label_column": "Label",
        "class_counts": sample_vc,
        "sampling": f"stratified ({target_n:,} rows, seed={seed}); preserves 100% of classes <=500 rows",
        "notes": "Source parquets are the cleaned ML variant (Timestamp and Dst Port are absent; temporal-leakage finding is Tier 3 / not present in this file).",
        "duration_s": round(time.perf_counter() - t0, 2),
    }


def _prep_d08_ciciot2023(target_n: int = 200_000, seed: int = DEFAULT_SEED) -> dict[str, Any]:
    """Uniform random sample (seed=2027) from CIC-IoT-2023 train.csv using Algorithm R / key thinning."""
    t0 = time.perf_counter()
    src = DATA_DIR / "CICIOT23" / "train" / "train.csv"
    rng = np.random.default_rng(seed)
    total_rows = 0
    # Two-phase safe uniform sampling: thin at ~4% (train.csv is ~5.5M rows -> ~220k?), fallback exact trim
    chunks_kept = []
    for chunk in pd.read_csv(src, low_memory=False, chunksize=250_000):
        total_rows += len(chunk)
        # Keep 6% (~330k rows for 5.5M; always > 200k even down to 3.4M)
        mask = rng.random(len(chunk)) < 0.06
        if mask.any():
            chunks_kept.append(chunk.loc[mask])

    pool = pd.concat(chunks_kept, ignore_index=True)
    if len(pool) < target_n:
        raise RuntimeError(f"CIC-IoT-2023 thinned pool too small: {len(pool)} < {target_n}")
    pick = rng.choice(len(pool), size=target_n, replace=False)
    out_df = pool.iloc[rng.permutation(pick)].reset_index(drop=True)
    out_df["label"] = out_df["label"].astype(str).str.strip()

    out_csv = PREPARED_DIR / "d08_ciciot2023_200k.csv"
    out_df.to_csv(out_csv, index=False)
    sample_vc = {str(k): int(v) for k, v in out_df["label"].value_counts().items()}
    return {
        "dataset_id": "D08",
        "csv_path": _rel_path(out_csv),
        "csv_sha256": _sha256(out_csv),
        "rows": int(len(out_df)),
        "columns": int(out_df.shape[1]),
        "raw_total_rows": int(total_rows),
        "label_column": "label",
        "class_counts": sample_vc,
        "sampling": f"uniform random sample ({target_n:,} rows from train.csv, seed={seed})",
        "duration_s": round(time.perf_counter() - t0, 2),
    }


def _prep_d09_ctu13(target_n: int = 200_000, seed: int = DEFAULT_SEED) -> dict[str, Any]:
    """Stratified 200k sample from CTU-13 Scenario 1 (Neris) preserving coarse class proportions."""
    t0 = time.perf_counter()
    src = DATA_DIR / "ctu_13" / "capture20110810.binetflow"
    df = pd.read_csv(src, low_memory=False)
    raw_rows = len(df)
    # Derive binary-friendly coarse label from official CTU-13 Label prefix (keep original Label untouched as auxiliary)
    lbl = df["Label"].astype(str).str.strip()
    coarse = np.where(
        lbl.str.contains("Botnet", case=False, na=False),
        "Botnet",
        np.where(lbl.str.contains("Normal", case=False, na=False), "Normal", "Background"),
    )
    df["_coarse"] = coarse
    sampled = _stratified_sample_df(df, "_coarse", target_n, seed)
    coarse_counts = {str(k): int(v) for k, v in sampled["_coarse"].value_counts().items()}
    raw_coarse_counts = {str(k): int(v) for k, v in pd.Series(coarse).value_counts().items()}
    sampled["Label_coarse"] = sampled.pop("_coarse")

    out_csv = PREPARED_DIR / "d09_ctu13_neris1_200k.csv"
    sampled.to_csv(out_csv, index=False)
    return {
        "dataset_id": "D09",
        "csv_path": _rel_path(out_csv),
        "csv_sha256": _sha256(out_csv),
        "rows": int(len(sampled)),
        "columns": int(sampled.shape[1]),
        "raw_total_rows": int(raw_rows),
        "raw_coarse_class_counts": raw_coarse_counts,
        "label_column": "Label_coarse",
        "class_counts": coarse_counts,
        "sampling": f"stratified proportional ({target_n:,} rows from Neris Scenario 1, seed={seed}); original fine-grained Label retained as auxiliary column",
        "duration_s": round(time.perf_counter() - t0, 2),
    }


def _prep_d10_nf_bot_iot_v2(target_n: int = 200_000, seed: int = DEFAULT_SEED) -> dict[str, Any]:
    t0 = time.perf_counter()
    src = DATA_DIR / "nf_datasets" / "NF-BoT-IoT-V2.parquet"
    pf = pq.ParquetFile(src)
    n_total = pf.metadata.num_rows
    # Read Attack column only first to get exact indices per class (30M strings fits comfortably in pandas/numpy)
    atk_series = pf.read(columns=["Attack"]).column("Attack").to_pandas().astype(str).str.strip()
    vc = atk_series.value_counts()
    rng = np.random.default_rng(seed)

    # Keep 100% of Theft (2,316) + proportional rest
    preserve = {"Theft"}
    rem_budget = target_n
    quotas: dict[str, int] = {}
    majors: list[tuple[str, int]] = []
    for k, cnt in vc.items():
        ks = str(k)
        ci = int(cnt)
        if ks in preserve:
            quotas[ks] = ci
            rem_budget -= ci
        else:
            majors.append((ks, ci))
    maj_total = sum(ci for _, ci in majors)
    allocated = 0
    fracs = []
    for ks, ci in majors:
        share = rem_budget * (ci / maj_total)
        q = int(share)
        quotas[ks] = q
        allocated += q
        fracs.append((share - q, ks))
    for _, ks in sorted(fracs, reverse=True)[: max(0, rem_budget - allocated)]:
        quotas[ks] += 1

    # Select exact global row indices
    selected_idx = []
    for ks, q in quotas.items():
        idx = np.flatnonzero((atk_series == ks).to_numpy())
        if len(idx) > q:
            idx = rng.choice(idx, size=q, replace=False)
        selected_idx.append(idx)
    take_idx = np.sort(np.concatenate(selected_idx))

    # Materialize selected rows via pyarrow table.take (fast, exact, single read)
    table = pf.read()
    sub_df = table.take(take_idx).to_pandas()
    sub_df = sub_df.iloc[rng.permutation(len(sub_df))].reset_index(drop=True)
    sub_df["Attack"] = sub_df["Attack"].astype(str).str.strip()

    out_csv = PREPARED_DIR / "d10_nf_bot_iot_v2_200k.csv"
    sub_df.to_csv(out_csv, index=False)
    sample_vc = {str(k): int(v) for k, v in sub_df["Attack"].value_counts().items()}
    return {
        "dataset_id": "D10",
        "csv_path": _rel_path(out_csv),
        "csv_sha256": _sha256(out_csv),
        "rows": int(len(sub_df)),
        "columns": int(sub_df.shape[1]),
        "raw_total_rows": int(n_total),
        "raw_class_counts": {str(k): int(v) for k, v in vc.items()},
        "label_column": "Attack",
        "class_counts": sample_vc,
        "sampling": f"stratified proportional ({target_n:,} rows from NF-BoT-IoT-V2.parquet, seed={seed}); 100% Theft preserved",
        "duration_s": round(time.perf_counter() - t0, 2),
    }


def _prep_d11_kdd99() -> dict[str, Any]:
    t0 = time.perf_counter()
    names_path = DATA_DIR / "kdd99" / "kddcup.names"
    src = DATA_DIR / "kdd99" / "kddcup.data_10_percent" / "kddcup.data_10_percent"
    cols = _parse_kdd_headers(names_path)
    df = pd.read_csv(src, header=None, names=cols, low_memory=False)
    df["label"] = df["label"].astype(str).str.strip().str.rstrip(".")
    out_csv = PREPARED_DIR / "d11_kdd99_10pct.csv"
    df.to_csv(out_csv, index=False)
    vc = {str(k): int(v) for k, v in df["label"].value_counts().items()}
    return {
        "dataset_id": "D11",
        "csv_path": _rel_path(out_csv),
        "csv_sha256": _sha256(out_csv),
        "rows": int(len(df)),
        "columns": int(df.shape[1]),
        "label_column": "label",
        "class_counts": vc,
        "sampling": "none (full kddcup.data_10_percent with official headers from kddcup.names)",
        "duration_s": round(time.perf_counter() - t0, 2),
    }


def _prep_d12_nsl_kdd() -> dict[str, Any]:
    t0 = time.perf_counter()
    names_path = DATA_DIR / "kdd99" / "kddcup.names"
    src = DATA_DIR / "nsl-kdd" / "KDDTrain+.txt"
    cols = _parse_kdd_headers(names_path) + ["difficulty"]
    df = pd.read_csv(src, header=None, names=cols, low_memory=False)
    df["label"] = df["label"].astype(str).str.strip().str.rstrip(".")
    out_csv = PREPARED_DIR / "d12_nsl_kdd_train.csv"
    df.to_csv(out_csv, index=False)
    vc = {str(k): int(v) for k, v in df["label"].value_counts().items()}
    return {
        "dataset_id": "D12",
        "csv_path": _rel_path(out_csv),
        "csv_sha256": _sha256(out_csv),
        "rows": int(len(df)),
        "columns": int(df.shape[1]),
        "label_column": "label",
        "class_counts": vc,
        "sampling": "none (full KDDTrain+ with official headers + difficulty column)",
        "duration_s": round(time.perf_counter() - t0, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--datasets",
        nargs="+",
        default=["D01", "D02", "D03", "D04", "D05", "D06", "D06b", "D07", "D08", "D09", "D10", "D11", "D12"],
        help="Subset of dataset IDs to prepare/record",
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()

    PREPARED_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)

    existing: dict[str, Any] = {}
    if MANIFEST_PATH.is_file():
        existing = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")).get("datasets", {})

    builders = {
        "D01": lambda: _record_existing("D01", "UNSW_NB15/UNSW_NB15_testing-set.csv", "label", "Official 175,341-row split (filename swapped in UNSW release)."),
        "D02": lambda: _record_existing("D02", "cic_ids_2017/Wednesday-workingHours.pcap_ISCX.csv", "Label", "Raw MachineLearningCVE Wednesday CSV (Differential Pair A — Raw)."),
        "D03": lambda: _record_existing("D03", "cic_ids_2017_repaired/Wednesday-WorkingHours.csv", "Label", "Improved CICIDS2017 Wednesday CSV (Differential Pair A — Repaired)."),
        "D04": lambda: _prep_d04_bot_iot(seed=args.seed),
        "D05": lambda: _record_existing("D05", "ton_iot/train_test_network.csv", "type", "ToN-IoT Train_Test_Network.csv (10-class type + binary label)."),
        "D06": lambda: _record_existing("D06", "synthetic/clean_synth_nids.csv", "Label", "Clean-Synth-NIDS negative control (0 injected smells)."),
        "D06b": lambda: _record_existing("D06b", "synthetic/synth_injected_nids.csv", "Label", "Synth-Injected-NIDS (5 ground-truth injected smells)."),
        "D07": lambda: _prep_d07_cicids2018(seed=args.seed),
        "D08": lambda: _prep_d08_ciciot2023(seed=args.seed),
        "D09": lambda: _prep_d09_ctu13(seed=args.seed),
        "D10": lambda: _prep_d10_nf_bot_iot_v2(seed=args.seed),
        "D11": _prep_d11_kdd99,
        "D12": _prep_d12_nsl_kdd,
    }

    for ds_id in args.datasets:
        if ds_id not in builders:
            raise ValueError(f"Unknown dataset ID: {ds_id}")
        print(f"\n[*] Preparing {ds_id}...")
        rec = builders[ds_id]()
        existing[ds_id] = rec
        print(f"[OK] {ds_id}: rows={rec['rows']:,}, cols={rec['columns']}, classes={len(rec['class_counts'])}, sha256={rec['csv_sha256'][:10]}")

    payload = {
        "schema_version": "1.0",
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "seed": args.seed,
        "datasets": dict(sorted(existing.items())),
    }
    MANIFEST_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"\nManifest saved to {MANIFEST_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
