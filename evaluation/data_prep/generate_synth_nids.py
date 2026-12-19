"""Generate D06 (Clean-Synth-NIDS) and optional D06b (Synth-Injected-NIDS).

D06 (Clean-Synth-NIDS):
    Strict negative control for measuring pure false-positive rate (FPR) of ATLAS,
    Flood et al. (E3a), and the fixed deterministic pipeline (E3b).
    - 100,000 rows x 35 continuous numeric features (f_01..f_35) + Label
    - 4 balanced classes (25,000 each): BENIGN, Attack_A, Attack_B, Attack_C
    - Moderate, realistic background correlations (all |r| < 0.6, no redundancy)
    - Subtle distributed class shifts (multivariate signal without univariate shortcuts)
    - Randomly shuffled rows (no row-order leakage)
    - Zero exact duplicates, zero NaN/Inf, zero constant columns

D06b (Synth-Injected-NIDS, optional --with-injected, Experiment E1c):
    Derived from D06 with 5 documented, ground-truth injected smells at known prevalence
    (zero LLM pretraining memorization):
    - INJ-01: 20% exact duplicate rows (re-shuffled after injection)
    - INJ-02: 2 constant (zero-variance) columns (f_34=0.0, f_35=1.0)
    - INJ-03: 1 single-feature shortcut (f_33: N(0,1) BENIGN vs N(4.5,1) attack)
    - INJ-04: 1 exact redundant feature pair (f_32 == f_01 on 100% of rows)
    - INJ-05: Severe class imbalance (Attack_C downsampled to 200 rows; ~125:1 ratio)

Usage (from nids-smell-audit/):
    python evaluation/data_prep/generate_synth_nids.py --with-injected
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
EVAL_ROOT = HERE.parent
REPO_ROOT = EVAL_ROOT.parent


def _rel_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _build_clean_covariance(n_features: int, rng: np.random.Generator, max_corr: float = 0.35) -> np.ndarray:
    """Create a well-conditioned symmetric correlation matrix with |r_ij| <= max_corr."""
    # Draw low-rank + diagonal factor structure so correlations are mild and realistic
    latent = rng.normal(0.0, 1.0, size=(n_features, 5))
    latent /= np.linalg.norm(latent, axis=1, keepdims=True)
    raw_corr = latent @ latent.T
    np.fill_diagonal(raw_corr, 0.0)
    peak = float(np.max(np.abs(raw_corr)))
    if peak > 0:
        raw_corr *= max_corr / peak
    corr = raw_corr + np.eye(n_features)
    # Guarantee strict positive-definiteness
    eigvals = np.linalg.eigvalsh(corr)
    if eigvals.min() < 0.05:
        corr += (0.05 - eigvals.min()) * np.eye(n_features)
        d = np.sqrt(np.diag(corr))
        corr = corr / np.outer(d, d)
    return corr


def generate_d06(
    *,
    n_rows: int = 100_000,
    n_features: int = 35,
    seed: int = 2027,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    if n_rows % 4 != 0:
        raise ValueError(f"n_rows must be divisible by 4 for balanced classes, got {n_rows}")

    rng = np.random.default_rng(seed)
    classes = ["BENIGN", "Attack_A", "Attack_B", "Attack_C"]
    per_class = n_rows // 4
    feat_names = [f"f_{i:02d}" for i in range(1, n_features + 1)]

    cov = _build_clean_covariance(n_features, rng, max_corr=0.35)
    chol = np.linalg.cholesky(cov)

    # Subtle distributed shifts so classes are genuinely separable in R^35 without any univariate shortcut
    class_means = {
        "BENIGN": np.zeros(n_features, dtype=np.float64),
        "Attack_A": np.zeros(n_features, dtype=np.float64),
        "Attack_B": np.zeros(n_features, dtype=np.float64),
        "Attack_C": np.zeros(n_features, dtype=np.float64),
    }
    # Assign disjoint 8-feature blocks per attack class with small magnitude (0.35)
    class_means["Attack_A"][0:8] = 0.35
    class_means["Attack_B"][8:16] = -0.35
    class_means["Attack_C"][16:24] = 0.35
    # Slight shared offset on 4 features so binary benign-vs-attack stays weak per single feature
    for atk in ("Attack_A", "Attack_B", "Attack_C"):
        class_means[atk][24:28] = 0.25

    blocks = []
    labels = []
    for cls in classes:
        z = rng.standard_normal(size=(per_class, n_features))
        x = z @ chol.T + class_means[cls]
        blocks.append(x)
        labels.extend([cls] * per_class)

    X = np.vstack(blocks)
    # Round to 6 decimals for clean CSV size while keeping 0 exact duplicates
    X = np.round(X, 6)
    y = np.array(labels, dtype=object)

    # Randomly shuffle rows to eliminate row-order leakage
    perm = rng.permutation(n_rows)
    X = X[perm]
    y = y[perm]

    df = pd.DataFrame(X, columns=feat_names)
    df["Label"] = y

    # Verify zero-smell invariants
    corr_mat = np.corrcoef(X, rowvar=False)
    np.fill_diagonal(corr_mat, 0.0)
    max_abs_pair_corr = float(np.max(np.abs(corr_mat)))

    y_bin = (y != "BENIGN").astype(np.float64)
    label_corrs = [abs(float(np.corrcoef(X[:, j], y_bin)[0, 1])) for j in range(n_features)]
    max_abs_label_corr = float(max(label_corrs))

    nan_total = int(df.isna().sum().sum())
    inf_total = int(np.isinf(X).sum())
    dup_total = int(df.duplicated().sum())
    min_unique = int(min(df[c].nunique() for c in feat_names))
    counts = {str(k): int(v) for k, v in df["Label"].value_counts().sort_index().items()}

    # Runs count sanity check on binary label
    runs = int(1 + np.sum(y_bin[1:] != y_bin[:-1]))
    n0 = int(np.sum(y_bin == 0))
    n1 = int(np.sum(y_bin == 1))
    exp_runs = 1.0 + (2.0 * n0 * n1) / (n0 + n1)
    var_runs = (2.0 * n0 * n1 * (2.0 * n0 * n1 - n0 - n1)) / (((n0 + n1) ** 2) * (n0 + n1 - 1))
    runs_z = float((runs - exp_runs) / np.sqrt(var_runs))

    assert nan_total == 0, f"Expected 0 NaNs, got {nan_total}"
    assert inf_total == 0, f"Expected 0 Infs, got {inf_total}"
    assert dup_total == 0, f"Expected 0 duplicates, got {dup_total}"
    assert min_unique > 50_000, f"Unexpected low cardinality: {min_unique}"
    assert max_abs_pair_corr < 0.6, f"Pairwise correlation too high: {max_abs_pair_corr}"
    assert max_abs_label_corr < 0.4, f"Label correlation too high: {max_abs_label_corr}"
    assert abs(runs_z) < 4.0, f"Unexpected row-order clustering: runs_z={runs_z}"

    checks = {
        "rows": int(len(df)),
        "features": n_features,
        "class_counts": counts,
        "nan_total": nan_total,
        "inf_total": inf_total,
        "exact_duplicate_rows": dup_total,
        "min_feature_unique_values": min_unique,
        "max_abs_pairwise_correlation": round(max_abs_pair_corr, 6),
        "max_abs_binary_label_correlation": round(max_abs_label_corr, 6),
        "binary_runs_z_score": round(runs_z, 4),
    }
    return df, checks


def generate_d06b(df_clean: pd.DataFrame, *, seed: int = 2028) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Inject 5 known, ground-truth design smells into a copy of D06."""
    rng = np.random.default_rng(seed)
    df = df_clean.copy()

    # INJ-05: Severe class imbalance — downsample Attack_C to 200 rows first
    atk_c_idx = df.index[df["Label"] == "Attack_C"].to_numpy()
    keep_c = set(rng.choice(atk_c_idx, size=200, replace=False).tolist())
    keep_mask = (df["Label"] != "Attack_C") | df.index.isin(keep_c)
    df = df.loc[keep_mask].reset_index(drop=True)

    # INJ-04: Exact redundant feature pair (f_32 == f_01 on 100% of rows)
    df["f_32"] = df["f_01"]

    # INJ-03: Single-feature shortcut (f_33 separates BENIGN vs all attacks)
    is_attack = (df["Label"] != "BENIGN").to_numpy()
    shortcut_vals = rng.normal(loc=0.0, scale=1.0, size=len(df))
    shortcut_vals[is_attack] = rng.normal(loc=4.5, scale=1.0, size=int(is_attack.sum()))
    df["f_33"] = np.round(shortcut_vals, 6)

    # INJ-02: 2 constant (zero-variance) columns
    df["f_34"] = 0.0
    df["f_35"] = 1.0

    # INJ-01: 20% exact duplicate rows (replace 20% of non-Attack_C rows with exact copies, preserve Attack_C=200)
    non_c_idx = df.index[df["Label"] != "Attack_C"].to_numpy()
    n_dup = int(round(0.20 * len(df)))
    target_idx = rng.choice(non_c_idx, size=n_dup, replace=False)
    pool_idx = np.setdiff1d(non_c_idx, target_idx)
    src_idx = rng.choice(pool_idx, size=n_dup, replace=True)
    df.iloc[target_idx] = df.iloc[src_idx].to_numpy()

    # Re-shuffle rows so row-order leakage is not accidentally introduced
    df = df.iloc[rng.permutation(len(df))].reset_index(drop=True)

    counts = {str(k): int(v) for k, v in df["Label"].value_counts().sort_index().items()}
    dup_total = int(df.duplicated().sum())
    dup_ratio = dup_total / len(df)
    max_cnt = max(counts.values())
    min_cnt = min(counts.values())

    injections = [
        {
            "injection_id": "INJ-01",
            "smell_family": "poor_data_diversity",
            "description": "Exact duplicate rows (~20% of rows copied from existing non-Attack_C rows).",
            "target_columns": [],
            "duplicate_count": dup_total,
            "duplicate_ratio": round(dup_ratio, 6),
        },
        {
            "injection_id": "INJ-02",
            "smell_family": "poor_data_diversity",
            "description": "Two constant (zero-variance) columns: f_34=0.0, f_35=1.0.",
            "target_columns": ["f_34", "f_35"],
        },
        {
            "injection_id": "INJ-03",
            "smell_family": "highly_dependent_features",
            "description": "Single-feature shortcut on f_33: N(0,1) for BENIGN vs N(4.5,1) for all attack classes.",
            "target_columns": ["f_33"],
        },
        {
            "injection_id": "INJ-04",
            "smell_family": "redundant_features",
            "description": "Exact redundant column pair: f_32 == f_01 on 100% of rows.",
            "target_columns": ["f_01", "f_32"],
        },
        {
            "injection_id": "INJ-05",
            "smell_family": "class_imbalance",
            "description": f"Severe class imbalance: Attack_C downsampled to 200 rows ({max_cnt / min_cnt:.1f}:1 ratio).",
            "target_columns": ["Label"],
            "class_counts": counts,
        },
    ]

    info = {
        "rows": int(len(df)),
        "features": df.shape[1] - 1,
        "class_counts": counts,
        "exact_duplicate_rows": dup_total,
        "row_order_shuffled": True,
        "seed": seed,
        "injections": injections,
    }
    return df, info


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate D06 (Clean-Synth-NIDS) and optional D06b.")
    parser.add_argument("--rows", type=int, default=100_000, help="Number of rows for D06 (default: 100000)")
    parser.add_argument("--features", type=int, default=35, help="Number of features (default: 35)")
    parser.add_argument("--seed", type=int, default=2027, help="Random seed for D06 (default: 2027)")
    parser.add_argument(
        "--with-injected",
        action="store_true",
        help="Also generate D06b (Synth-Injected-NIDS) with 5 ground-truth injected smells",
    )
    parser.add_argument("--injected-seed", type=int, default=2028, help="Random seed for D06b (default: 2028)")
    args = parser.parse_args()

    t0 = time.perf_counter()
    print(f"[*] Generating D06 Clean-Synth-NIDS ({args.rows:,} x {args.features}, seed={args.seed})...")
    df_clean, clean_checks = generate_d06(n_rows=args.rows, n_features=args.features, seed=args.seed)
    print(f"    checks: {json.dumps(clean_checks)}")

    synth_dir = REPO_ROOT / "data" / "synthetic"
    synth_dir.mkdir(parents=True, exist_ok=True)
    d06_csv = synth_dir / "clean_synth_nids.csv"
    df_clean.to_csv(d06_csv, index=False)

    cfg_path = EVAL_ROOT / "configs" / "d06_clean_synth_config.json"
    cfg_payload = {
        "dataset_name": "clean_synth_nids",
        "label_column": "Label",
        "normal_labels": ["BENIGN"],
        "attack_labels": ["Attack_A", "Attack_B", "Attack_C"],
        "attack_label_mode": "non_normal",
        "ignored_columns": [],
        "auxiliary_stratification_columns": [],
        "non_numeric_policy": "encode_metadata",
        "strip_column_names": True,
        "delimiter": ",",
        "dataset_display_name": "Synthetic Tabular Flow Dataset",
        "dataset_description": (
            "Synthetic tabular network-flow benchmark partition with 35 numeric features "
            "and 4 traffic classes (BENIGN and three attack classes)."
        ),
        "traffic_domain": "network traffic",
        "label_description": "Multi-class labels: 'BENIGN' for normal traffic and Attack_A/B/C for attack classes.",
    }
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(cfg_payload, indent=2) + "\n", encoding="utf-8")

    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "seed": args.seed,
        "d06_clean": {
            "csv_path": _rel_path(d06_csv),
            "csv_sha256": _file_sha256(d06_csv),
            "config_path": _rel_path(cfg_path),
            "verification": clean_checks,
        },
    }

    if args.with_injected:
        print(f"[*] Generating D06b Synth-Injected-NIDS (seed={args.injected_seed})...")
        df_inj, inj_info = generate_d06b(df_clean, seed=args.injected_seed)
        d06b_csv = synth_dir / "synth_injected_nids.csv"
        df_inj.to_csv(d06b_csv, index=False)
        manifest["d06b_injected"] = {
            "csv_path": _rel_path(d06b_csv),
            "csv_sha256": _file_sha256(d06b_csv),
            "config_path": _rel_path(cfg_path),
            "info": inj_info,
        }
        print(
            f"    rows={inj_info['rows']:,}, dups={inj_info['exact_duplicate_rows']:,}, "
            f"classes={inj_info['class_counts']}"
        )

    manifest_path = HERE / "manifests" / "d06_synth_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    dt = round(time.perf_counter() - t0, 2)
    print(f"\nDone in {dt:.2f}s:")
    print(f"  D06 CSV:  {d06_csv}")
    if args.with_injected:
        print(f"  D06b CSV: {d06b_csv}")
    print(f"  Config:   {cfg_path}")
    print(f"  Manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
