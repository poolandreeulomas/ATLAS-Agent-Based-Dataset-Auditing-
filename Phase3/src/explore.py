"""Partition-level overview builder (batch-style).

This script generates a per-partition deterministic overview summary (`analysis_summary.json`)
using `src.feature_index` helpers. Treat it as the current Overview Builder precursor
that should be adapted and refactored into the Phase3a Overview Builder module.
"""

from __future__ import annotations

from dataclasses import replace as dataclass_replace
from itertools import combinations
import json
import os
from pathlib import Path
import sys

if __package__ in {None, ""}:
    phase3_root = Path(__file__).resolve().parent.parent
    phase3_root_str = str(phase3_root)
    if phase3_root_str not in sys.path:
        sys.path.insert(0, phase3_root_str)

import numpy as np
import pandas as pd
from scipy.spatial.distance import jensenshannon
from scipy.stats import entropy

from data.dataset_config import DatasetConfig, infer_dataset_config
from data.loader import _encode_non_numeric_columns
from src.feature_index import (
    build_compact_feature_index,
    detect_feature_redundancy,
    feature_cardinality,
    get_candidate_features,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


# ============================================================
# Intra-class structural analysis
# ============================================================

def analyze_feature_by_class(df, feature, label_col="Label"):
    """
    Computes intra-class descriptive statistics for a given feature.
    """

    results = {}
    numeric_series = pd.to_numeric(df[feature], errors="coerce").replace([np.inf, -np.inf], np.nan)

    for label in df[label_col].unique():
        label_key = str(label)
        subset = numeric_series[df[label_col] == label].dropna()
        if subset.empty:
            results[label_key] = {
                "count": 0,
                "mean": None,
                "std": None,
                "variance": None,
                "unique_values": 0,
                "coef_variation": None,
            }
            continue

        mean_val = float(subset.mean())
        std_val = float(subset.std()) if len(subset) > 1 else 0.0
        var_val = float(subset.var()) if len(subset) > 1 else 0.0
        results[label_key] = {
            "count": int(len(subset)),
            "mean": mean_val,
            "std": std_val,
            "variance": var_val,
            "unique_values": int(subset.nunique()),
            "coef_variation": float(std_val / mean_val) if mean_val != 0 else None,
        }

    variances = [
        v["variance"]
        for v in results.values()
        if isinstance(v.get("variance"), (int, float)) and v["variance"] > 0
    ]

    if len(variances) >= 2:
        results["variance_ratio"] = float(max(variances) / min(variances))
    else:
        results["variance_ratio"] = None

    return results


# ============================================================
# Distribution-based analysis (discrete features)
# ============================================================

def distribution_metrics(df, feature, label_col="Label"):
    """Computes class-conditioned distribution metrics.

    Supports discrete features directly, applies 20-quantile global binning for
    high-cardinality continuous float features, and computes JS divergence for
    single-class (0.0), binary, and multi-class (max pairwise JSD) partitions.
    """

    results = {}
    distributions = {}

    series_all = df[feature]
    is_continuous = (
        pd.api.types.is_float_dtype(series_all)
        and int(series_all.nunique(dropna=True)) > 50
    )

    bin_edges = None
    if is_continuous:
        finite_vals = pd.to_numeric(series_all, errors="coerce").to_numpy(dtype=float)
        finite_vals = finite_vals[np.isfinite(finite_vals)]
        if finite_vals.size > 0:
            edges = np.unique(np.nanquantile(finite_vals, np.linspace(0.0, 1.0, 21)))
            if len(edges) >= 2:
                bin_edges = edges

    for label in df[label_col].unique():
        label_key = str(label)
        subset = df[df[label_col] == label][feature].dropna()
        if bin_edges is not None and not subset.empty:
            numeric_sub = pd.to_numeric(subset, errors="coerce")
            binned = pd.cut(numeric_sub, bins=bin_edges, include_lowest=True)
            value_counts = binned.value_counts(normalize=True)
            value_counts = value_counts[value_counts > 0]
        else:
            value_counts = subset.value_counts(normalize=True)

        distributions[label_key] = value_counts

        if value_counts.empty:
            results[label_key] = {"dominant_ratio": 0.0, "entropy": 0.0}
        else:
            results[label_key] = {
                "dominant_ratio": float(value_counts.max()),
                "entropy": float(entropy(value_counts)),
            }

    # Align non-empty distributions to shared support
    valid_labels = [lbl for lbl, dist in distributions.items() if not dist.empty]
    all_values = set().union(*[distributions[lbl].index for lbl in valid_labels]) if valid_labels else set()

    aligned = []
    for label in valid_labels:
        dist = distributions[label]
        aligned_dist = [float(dist.get(v, 0.0)) for v in all_values]
        if sum(aligned_dist) > 0:
            aligned.append(aligned_dist)

    if len(aligned) == 1:
        results["js_divergence"] = 0.0
    elif len(aligned) == 2:
        jsd = jensenshannon(aligned[0], aligned[1])
        results["js_divergence"] = float(jsd) if np.isfinite(jsd) else 0.0
    elif len(aligned) > 2:
        pairwise_jsds = []
        for idx_a, idx_b in combinations(range(len(aligned)), 2):
            jsd = jensenshannon(aligned[idx_a], aligned[idx_b])
            if np.isfinite(jsd):
                pairwise_jsds.append(float(jsd))
        results["js_divergence"] = max(pairwise_jsds) if pairwise_jsds else None
    else:
        results["js_divergence"] = None

    return results

# ============================================================
# Partition-level analysis
# ============================================================


def _resolve_label_column(df: pd.DataFrame) -> str:
    """Resolve the label column name, preferring common NIDS conventions."""
    candidates = ["Label", "label"]
    for candidate in candidates:
        if candidate in df.columns:
            return candidate
    # Fallback: any column whose name contains "label" (case-insensitive)
    for col in df.columns:
        if "label" in col.lower():
            return col
    raise KeyError(
        "No label column found in dataset. "
        "Expected one of: 'Label', 'label', or a column containing 'label' (case-insensitive). "
        f"Available columns: {sorted(df.columns)}"
    )


def _fast_nonlinear_shortcut_scores(
    df: pd.DataFrame,
    *,
    target_col: str = "Label_bin",
    exclude_cols: set[str],
    max_rows: int = 20000,
) -> dict[str, float]:
    """Screen all numeric features for non-linear/threshold shortcuts via fast depth-2 trees."""
    from sklearn.metrics import balanced_accuracy_score
    from sklearn.model_selection import StratifiedKFold
    from sklearn.tree import DecisionTreeClassifier

    y_all = df[target_col].to_numpy(dtype=int)
    pos_idx = np.flatnonzero(y_all == 1)
    neg_idx = np.flatnonzero(y_all == 0)
    if len(pos_idx) < 2 or len(neg_idx) < 2:
        return {}

    if len(df) > max_rows:
        rng = np.random.default_rng(0)
        keep_pos = pos_idx if len(pos_idx) <= max_rows // 2 else rng.choice(pos_idx, size=max_rows // 2, replace=False)
        neg_quota = max(2, max_rows - len(keep_pos))
        keep_neg = neg_idx if len(neg_idx) <= neg_quota else rng.choice(neg_idx, size=neg_quota, replace=False)
        sample_idx = np.sort(np.concatenate([keep_pos, keep_neg]))
        sub_df = df.iloc[sample_idx]
    else:
        sub_df = df

    y_sub = sub_df[target_col].to_numpy(dtype=int)
    numeric_cols = [
        c for c in sub_df.select_dtypes(include="number").columns.tolist()
        if c not in exclude_cols
    ]

    scores: dict[str, float] = {}
    for col in numeric_cols:
        vals = pd.to_numeric(sub_df[col], errors="coerce").to_numpy(dtype=float)
        mask = np.isfinite(vals)
        if int(mask.sum()) < 4:
            continue
        x_col = vals[mask]
        if np.unique(x_col).size <= 1:
            continue
        y_col = y_sub[mask]
        counts = np.bincount(y_col, minlength=2)
        min_cls = int(counts.min())
        if min_cls < 2:
            continue
        n_splits = min(3, min_cls)
        splitter = StratifiedKFold(n_splits=n_splits, shuffle=False)
        x_mat = x_col.reshape(-1, 1)
        fold_scores: list[float] = []
        for tr, te in splitter.split(x_mat, y_col):
            clf = DecisionTreeClassifier(max_depth=2, class_weight="balanced", random_state=0)
            clf.fit(x_mat[tr], y_col[tr])
            fold_scores.append(float(balanced_accuracy_score(y_col[te], clf.predict(x_mat[te]))))
        mean_acc = float(np.mean(fold_scores))
        if mean_acc > 0.52:
            scores[col] = round(mean_acc, 4)

    return dict(sorted(scores.items(), key=lambda item: (-item[1], item[0])))


def analyze_partition(
    file_path: str | Path,
    dataset_config: DatasetConfig | None = None,
    max_rows: int | None = None,
):
    partition_name = os.path.basename(str(file_path))
    partition_results = {}

    cfg = dataset_config or infer_dataset_config(file_path)
    suffix = Path(file_path).suffix.lower()
    sep = cfg.delimiter or ("\t" if suffix in {".tsv", ".tab"} else ",")

    df = pd.read_csv(file_path, sep=sep, nrows=max_rows, low_memory=False)
    df.columns = df.columns.str.strip()

    # Resolve the label column: check config first, then heuristic
    if cfg and cfg.label_column in df.columns:
        label_col = cfg.label_column
    else:
        label_col = _resolve_label_column(df)

    # Drop configured ignored columns and encode non-numeric metadata if enabled
    ignored_cols = [c for c in (cfg.ignored_columns if cfg else []) if c in df.columns and c != label_col]
    if ignored_cols:
        df = df.drop(columns=ignored_cols)
    if cfg and cfg.non_numeric_policy == "encode_metadata":
        effective_cfg = dataclass_replace(cfg, label_column=label_col) if cfg.label_column != label_col else cfg
        df, _ = _encode_non_numeric_columns(df, effective_cfg)

    # ---- Basic metadata ----
    partition_results["basic_info"] = {
        "shape": df.shape,
        "class_distribution": {str(k): int(v) for k, v in df[label_col].value_counts().items()},
        "duplicates": int(df.duplicated().sum())
    }

    # ---- Class imbalance ----
    class_counts = df[label_col].value_counts()

    if len(class_counts) > 1:
        imbalance_ratio = float(class_counts.max() / class_counts.min())
    else:
        imbalance_ratio = None

    partition_results["class_imbalance_ratio"] = imbalance_ratio

    # ---- Correlation screening ----
    # Determine attack encoding dynamically from label values and config.
    if cfg and cfg.normal_labels:
        normal_set = {str(v).strip() for v in cfg.normal_labels if str(v).strip()}
        df["Label_bin"] = df[label_col].apply(lambda x: 0 if str(x).strip() in normal_set else 1).astype(int)
    elif df[label_col].dtype in (int, float):
        # Numeric labels (UNSW-NB15): 0 = normal
        df["Label_bin"] = (df[label_col] != 0).astype(int)
    else:
        # String labels (CICIDS2017): "BENIGN" = normal
        df["Label_bin"] = (df[label_col] != "BENIGN").astype(int)

    binary_counts = {str(int(k)): int(v) for k, v in df["Label_bin"].value_counts().items()}
    partition_results["basic_info"]["n_classes"] = int(df[label_col].nunique(dropna=True))
    partition_results["basic_info"]["binary_class_counts"] = binary_counts

    # If all rows have the same class, correlation and binary screening cannot run
    if df["Label_bin"].nunique() > 1:
        corr_series = df.corr(numeric_only=True)["Label_bin"].abs()
        corr_series = corr_series.drop(labels=[c for c in ("Label_bin", label_col) if c in corr_series.index])
        corr_series = corr_series.sort_values(ascending=False)
        linear_top = corr_series.dropna().head(5).index.tolist()

        nonlinear_scores = _fast_nonlinear_shortcut_scores(
            df,
            target_col="Label_bin",
            exclude_cols={"Label_bin", label_col},
        )
        nonlinear_top = list(nonlinear_scores.keys())[:5]
        partition_results["shortcut_screening"] = dict(list(nonlinear_scores.items())[:8])

        merged_top: list[str] = []
        for feat in nonlinear_top[:4] + linear_top[:4] + nonlinear_top[4:] + linear_top[4:]:
            if feat not in merged_top:
                merged_top.append(feat)
            if len(merged_top) >= 8:
                break
        top_features = merged_top
    else:
        top_features = []
        partition_results["shortcut_screening"] = {}

    # Fallback to valid numeric features if correlation didn't yield features
    if not top_features:
        numeric_candidates = [
            c for c in df.select_dtypes(include="number").columns.tolist()
            if c not in {"Label_bin", label_col}
        ]
        top_features = numeric_candidates[:5]

    partition_results["top_features"] = top_features
    partition_results["feature_analysis"] = {}

    # ---- Intra-class structural metrics ----
    for feature in top_features:
        analysis = analyze_feature_by_class(df, feature, label_col=label_col)
        partition_results["feature_analysis"][feature] = analysis

    # ---- Feature redundancy and cardinality (exclude target columns to prevent leakage) ----
    feature_only_df = df.drop(columns=[c for c in ("Label_bin", label_col) if c in df.columns])
    partition_results["feature_redundancy"] = detect_feature_redundancy(feature_only_df)
    partition_results["feature_cardinality"] = feature_cardinality(feature_only_df)

    # ---- Distribution metrics (profile top hybrid features uniformly) ----
    dist_candidates = [feat for feat in top_features[:4] if feat in df.columns]
    if dist_candidates:
        partition_results["distribution_metrics"] = {
            feat: distribution_metrics(df, feat, label_col=label_col)
            for feat in dist_candidates
        }

    return partition_name, partition_results


def update_cross_segment_stats(cross_stats, partition_results):

    # --- top features recurrence ---
    for feature in partition_results["top_features"]:
        cross_stats["top_feature_counts"][feature] = (
            cross_stats["top_feature_counts"].get(feature, 0) + 1
        )

    # --- redundant feature pairs recurrence ---
    for pair in partition_results["feature_redundancy"]:

        f1 = pair["feature_1"]
        f2 = pair["feature_2"]

        key = " | ".join(sorted([f1, f2]))

        cross_stats["redundant_feature_pairs"][key] = (
            cross_stats["redundant_feature_pairs"].get(key, 0) + 1
        )


def update_global_stats(global_stats, partition_results):

    n_samples = partition_results["basic_info"]["shape"][0]
    class_dist = partition_results["basic_info"]["class_distribution"]

    global_stats["total_samples"] += n_samples
    global_stats["segments_analyzed"] += 1

    for label, count in class_dist.items():
        global_stats["class_distribution"][label] = (
            global_stats["class_distribution"].get(label, 0) + count
        )


# ============================================================
# Main execution
# ============================================================

def main():

    DATA_DIR = os.path.join(BASE_DIR, "..", "data")

    segment_results = {}

    cross_segment_stats = {
        "top_feature_counts": {},
        "redundant_feature_pairs": {},
    }

    global_dataset_stats = {
        "total_samples": 0,
        "class_distribution": {},
        "segments_analyzed": 0
    }

    partitions = [
        f for f in os.listdir(DATA_DIR)
        if f.endswith(".csv")
    ]

    for file_name in partitions:

        file_path = os.path.join(DATA_DIR, file_name)

        partition_name, results = analyze_partition(file_path)

        segment_results[partition_name] = results

        update_cross_segment_stats(cross_segment_stats, results)

        update_global_stats(global_dataset_stats, results)

    def _sanitize_for_json(obj):
        if isinstance(obj, dict):
            return {str(k): _sanitize_for_json(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [_sanitize_for_json(v) for v in obj]
        if hasattr(obj, "item"):
            return obj.item()
        return obj

    # Save JSON summary
    with open("analysis_summary.json", "w", encoding="utf-8") as f:
        final_results = {
            "segments": segment_results,
            "cross_segment_analysis": cross_segment_stats,
            "dataset_summary": global_dataset_stats
        }

        json.dump(_sanitize_for_json(final_results), f, indent=4)

    print("\nAnalysis saved to analysis_summary.json")
    print("\n=== PARTITION SUMMARY TABLE ===")

    # Clean and correct summary printing
    for partition, results in segment_results.items():

        print(f"\nPartition: {partition}")
        print("  Classes:", results["basic_info"]["class_distribution"])
        print("  Duplicates:", results["basic_info"]["duplicates"])
        print("  Top features:", results["top_features"])

        dist = results.get("distribution_metrics", {}).get("Destination Port")

        if dist:
            print("  Destination Port metrics:")
            for label, metrics in dist.items():
                if label == "js_divergence":
                    print("    JSD:", metrics)
                else:
                    print(f"    {label} dominant_ratio:",
                          metrics["dominant_ratio"])
                    print(f"    {label} entropy:", metrics["entropy"])

    print("\nSegments analyzed:", len(segment_results))
    print("Total samples:", global_dataset_stats["total_samples"])


if __name__ == "__main__":
    main()
