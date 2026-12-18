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
    repo_root = Path(__file__).resolve().parent.parent.parent
    repo_root_str = str(repo_root)
    if repo_root_str not in sys.path:
        sys.path.insert(0, repo_root_str)

import numpy as np
import pandas as pd
from scipy.spatial.distance import jensenshannon
from scipy.stats import entropy

from atlas.data_io.dataset_config import DatasetConfig, infer_dataset_config
from atlas.data_io.loader import (
    _encode_non_numeric_columns,
    load_global_codebooks,
    read_tabular_file,
)
from atlas.data_io.feature_index import (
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
    """Computes class-conditioned distribution metrics without global-binning distortion.

    Per-class concentration (dominant_ratio, entropy) uses exact values when a class
    has <= 50 distinct values (avoiding artificial collapse of small classes like
    Heartbleed) and adaptive per-class quantiles otherwise. Cross-class JS distance
    is computed on a shared support grid in base 2 (bounded in [0.0, 1.0]) alongside
    explicit support-overlap diagnostics.
    """

    results = {}
    shared_distributions = {}
    inverse_codebook = (
        (df.attrs.get("categorical_inverse_codebooks") or {}).get(str(feature), {})
        if hasattr(df, "attrs") and isinstance(df.attrs, dict)
        else {}
    )

    series_all = pd.to_numeric(df[feature], errors="coerce").replace([np.inf, -np.inf], np.nan)
    is_continuous = (
        pd.api.types.is_float_dtype(df[feature])
        and int(series_all.nunique(dropna=True)) > 50
    )

    shared_bin_edges = None
    if is_continuous:
        finite_vals = series_all.to_numpy(dtype=float)
        finite_vals = finite_vals[np.isfinite(finite_vals)]
        if finite_vals.size > 0:
            edges = np.unique(np.nanquantile(finite_vals, np.linspace(0.0, 1.0, 21)))
            if len(edges) >= 2:
                shared_bin_edges = edges

    def _decode_val(raw_val):
        if inverse_codebook:
            try:
                int_key = str(int(raw_val))
                if int_key in inverse_codebook:
                    return f"{inverse_codebook[int_key]} (code={int_key})"
            except (TypeError, ValueError):
                pass
        if isinstance(raw_val, (float, np.floating)):
            return round(float(raw_val), 4)
        if isinstance(raw_val, (int, np.integer)):
            return int(raw_val)
        return str(raw_val)

    for label in df[label_col].unique():
        label_key = str(label)
        subset = series_all[df[label_col] == label].dropna()
        n_samples = int(len(subset))

        if subset.empty:
            shared_distributions[label_key] = pd.Series(dtype=float)
            results[label_key] = {
                "dominant_ratio": 0.0,
                "entropy": 0.0,
                "n_samples": 0,
                "unique_values": 0,
                "discretization_mode": "empty",
                "top_values": [],
            }
            continue

        # Per-class exact vs adaptive local quantile concentration (aligned with nunique)
        raw_counts = subset.value_counts(dropna=True)
        raw_unique = int(len(raw_counts))
        top_values = [
            {
                "value": _decode_val(val),
                "count": int(cnt),
                "share": round(float(cnt / n_samples), 4),
            }
            for val, cnt in raw_counts.head(5).items()
        ]

        if raw_unique <= 50:
            local_dist = raw_counts / float(n_samples)
            discretization_mode = "exact"
        else:
            local_vals = subset.to_numpy(dtype=float)
            n_bins = min(20, max(2, int(np.sqrt(n_samples))))
            local_edges = np.unique(np.nanquantile(local_vals, np.linspace(0.0, 1.0, n_bins + 1)))
            if len(local_edges) >= 2:
                local_binned = pd.cut(subset, bins=local_edges, include_lowest=True)
                local_dist = local_binned.value_counts(normalize=True)
                local_dist = local_dist[local_dist > 0]
                discretization_mode = "per_class_quantile"
            else:
                local_dist = raw_counts / float(n_samples)
                discretization_mode = "exact"

        results[label_key] = {
            "dominant_ratio": float(local_dist.max()) if not local_dist.empty else 0.0,
            "entropy": float(entropy(local_dist)) if not local_dist.empty else 0.0,
            "n_samples": n_samples,
            "unique_values": raw_unique,
            "discretization_mode": discretization_mode,
            "top_values": top_values,
        }

        # Shared-support distribution for cross-class JS distance
        if shared_bin_edges is not None:
            binned = pd.cut(subset, bins=shared_bin_edges, include_lowest=True)
            shared_vc = binned.value_counts(normalize=True)
            shared_vc = shared_vc[shared_vc > 0]
        else:
            shared_vc = raw_counts / float(n_samples)
        shared_distributions[label_key] = shared_vc

    # Align non-empty distributions to shared support
    valid_labels = [lbl for lbl, dist in shared_distributions.items() if not dist.empty]
    all_values = (
        set().union(*[shared_distributions[lbl].index for lbl in valid_labels])
        if valid_labels
        else set()
    )

    aligned = []
    for label in valid_labels:
        dist = shared_distributions[label]
        aligned_dist = [float(dist.get(v, 0.0)) for v in all_values]
        if sum(aligned_dist) > 0:
            aligned.append(aligned_dist)

    disjoint_pairs = 0
    total_pairs = 0
    overlap_scores: list[float] = []
    if len(aligned) == 1:
        results["js_divergence"] = 0.0
    elif len(aligned) >= 2:
        pairwise_jsds = []
        for idx_a, idx_b in combinations(range(len(aligned)), 2):
            total_pairs += 1
            p_arr = np.asarray(aligned[idx_a], dtype=float)
            q_arr = np.asarray(aligned[idx_b], dtype=float)
            overlap = float(np.minimum(p_arr, q_arr).sum())
            overlap_scores.append(overlap)
            if overlap <= 1e-12:
                disjoint_pairs += 1
            jsd = jensenshannon(p_arr, q_arr, base=2.0)
            if np.isfinite(jsd):
                pairwise_jsds.append(float(jsd))
        results["js_divergence"] = max(pairwise_jsds) if pairwise_jsds else None
    else:
        results["js_divergence"] = None

    results["js_divergence_base"] = 2
    results["js_divergence_saturated"] = bool(
        isinstance(results.get("js_divergence"), (int, float))
        and float(results["js_divergence"]) >= 0.9999
    )
    results["disjoint_class_pair_count"] = int(disjoint_pairs)
    results["total_class_pair_count"] = int(total_pairs)
    results["support_overlap_ratio"] = (
        round(float(np.mean(overlap_scores)), 4) if overlap_scores else None
    )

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

    df = read_tabular_file(file_path, delimiter=sep, nrows=max_rows, low_memory=False)
    df.columns = df.columns.str.strip()

    # Resolve the label column: check config first, then heuristic
    if cfg and cfg.label_column in df.columns:
        label_col = cfg.label_column
    else:
        label_col = _resolve_label_column(df)

    # Capture auxiliary stratification columns (e.g., attack_cat) before dropping ignored columns
    aux_cols_data: dict[str, pd.Series] = {}
    for aux_col in (cfg.auxiliary_stratification_columns if cfg else []):
        if aux_col in df.columns and aux_col != label_col:
            aux_cols_data[aux_col] = df[aux_col].fillna("__MISSING__").astype(str).str.strip()

    # Drop configured ignored columns and encode non-numeric metadata if enabled
    ignored_cols = [c for c in (cfg.ignored_columns if cfg else []) if c in df.columns and c != label_col]
    if ignored_cols:
        df = df.drop(columns=ignored_cols)
    encoding_meta: dict[str, Any] = {}
    if cfg and cfg.non_numeric_policy == "encode_metadata":
        effective_cfg = dataclass_replace(cfg, label_column=label_col) if cfg.label_column != label_col else cfg
        pre_cb, pre_ts = load_global_codebooks(effective_cfg.global_codebooks_path)
        df, encoding_meta = _encode_non_numeric_columns(
            df,
            effective_cfg,
            precomputed_codebooks=pre_cb or None,
            precomputed_min_timestamps=pre_ts or None,
        )
        df.attrs["categorical_codebooks"] = encoding_meta.get("categorical_codebooks", {})
        df.attrs["categorical_inverse_codebooks"] = encoding_meta.get("categorical_inverse_codebooks", {})
        df.attrs["encoded_metadata_columns"] = encoding_meta.get("encoded_metadata_columns", {})
    if aux_cols_data:
        df.attrs["auxiliary_columns"] = {k: v.to_numpy() for k, v in aux_cols_data.items()}
        partition_results["auxiliary_class_distribution"] = {
            aux_name: {str(k): int(v) for k, v in aux_series.value_counts().items()}
            for aux_name, aux_series in aux_cols_data.items()
        }
        # Capture top decoded categorical associations per auxiliary class (e.g., Generic -> service=dns)
        inv_codebooks = encoding_meta.get("categorical_inverse_codebooks", {})
        aux_cat_profiles: dict[str, Any] = {}
        for aux_name, aux_series in aux_cols_data.items():
            for cat_col, inv_map in inv_codebooks.items():
                if cat_col not in df.columns:
                    continue
                col_profile: dict[str, Any] = {}
                for aux_label, aux_count in aux_series.value_counts().head(10).items():
                    sub_vals = df.loc[aux_series == aux_label, cat_col]
                    if sub_vals.empty:
                        continue
                    vc = sub_vals.value_counts()
                    top_code = str(int(vc.index[0]))
                    top_cnt = int(vc.iloc[0])
                    share = round(float(top_cnt / len(sub_vals)), 4)
                    if share >= 0.70 and int(aux_count) >= 50:
                        col_profile[str(aux_label)] = {
                            "n": int(aux_count),
                            "top_value": inv_map.get(top_code, top_code),
                            "count": top_cnt,
                            "share": share,
                        }
                if col_profile:
                    aux_cat_profiles[f"{aux_name}->{cat_col}"] = col_profile
        if aux_cat_profiles:
            partition_results["auxiliary_categorical_profiles"] = aux_cat_profiles
    if encoding_meta:
        partition_results["categorical_codebooks"] = encoding_meta.get("categorical_codebooks", {})
        partition_results["encoded_metadata_columns"] = encoding_meta.get("encoded_metadata_columns", {})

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

    # ---- Fast per-class diversity asymmetry scan across ALL numeric features ----
    all_numeric_cols = [
        c for c in df.select_dtypes(include="number").columns.tolist()
        if c not in {"Label_bin", label_col}
    ]
    class_diversity_contrast: dict[str, dict[str, Any]] = {}
    if df[label_col].nunique(dropna=True) > 1 and all_numeric_cols:
        class_counts = df[label_col].value_counts(dropna=True)
        well_supported = [cls for cls, cnt in class_counts.items() if int(cnt) >= 100]
        eval_classes = set(well_supported) if len(well_supported) >= 2 else set(class_counts.index.tolist())
        min_support_used = 100 if len(well_supported) >= 2 else 1
        grouped_nunique = df.groupby(label_col, observed=False)[all_numeric_cols].nunique(dropna=True)
        for col in all_numeric_cols:
            col_counts = grouped_nunique[col].to_dict()
            eval_vals = [
                int(v) for cls, v in col_counts.items()
                if cls in eval_classes and v is not None
            ]
            if not eval_vals:
                eval_vals = [int(v) for v in col_counts.values() if v is not None]
            if not eval_vals:
                continue
            min_u = min(eval_vals)
            max_u = max(eval_vals)
            contrast = round(float(max_u / max(1, min_u)), 2) if max_u > 1 else 1.0
            class_diversity_contrast[col] = {
                "min_class_unique": min_u,
                "max_class_unique": max_u,
                "contrast_ratio": contrast,
                "evaluated_min_class_support": min_support_used,
                "per_class_unique": {str(k): int(v) for k, v in col_counts.items()},
            }
    partition_results["class_diversity_contrast"] = class_diversity_contrast

    # If all rows have the same class, correlation and binary screening cannot run
    corr_map_all: dict[str, float] = {}
    nonlinear_scores: dict[str, float] = {}
    if df["Label_bin"].nunique() > 1:
        corr_series = df.corr(numeric_only=True)["Label_bin"].abs()
        corr_series = corr_series.drop(labels=[c for c in ("Label_bin", label_col) if c in corr_series.index])
        corr_series = corr_series.sort_values(ascending=False)
        corr_map_all = {str(k): round(float(v), 4) for k, v in corr_series.dropna().items()}
        linear_top = corr_series.dropna().head(6).index.tolist()

        nonlinear_scores = _fast_nonlinear_shortcut_scores(
            df,
            target_col="Label_bin",
            exclude_cols={"Label_bin", label_col},
        )
        nonlinear_top = list(nonlinear_scores.keys())[:8]
        partition_results["shortcut_screening"] = dict(list(nonlinear_scores.items())[:8])
        partition_results["shortcut_screening_all"] = dict(nonlinear_scores)

        # Stratified top_features (up to 16): shortcuts + linear + diversity asymmetry + encoded categoricals
        asymmetry_top = [
            col for col, info in sorted(
                class_diversity_contrast.items(),
                key=lambda item: (-float(item[1]["contrast_ratio"]), item[1]["min_class_unique"], item[0]),
            )
            if info["contrast_ratio"] >= 10.0 and info["min_class_unique"] <= 20
        ][:4]
        encoded_cat_top = [
            col for col in (encoding_meta.get("categorical_codebooks") or {}).keys()
            if col in all_numeric_cols
        ][:2]

        merged_top: list[str] = []
        for feat in (
            nonlinear_top[:6]
            + linear_top[:4]
            + asymmetry_top[:4]
            + encoded_cat_top[:2]
            + nonlinear_top[6:]
            + linear_top[4:]
        ):
            if feat not in merged_top:
                merged_top.append(feat)
            if len(merged_top) >= 16:
                break
        top_features = merged_top
    else:
        top_features = []
        partition_results["shortcut_screening"] = {}
        partition_results["shortcut_screening_all"] = {}

    # Fallback to valid numeric features if correlation didn't yield features
    if not top_features:
        top_features = all_numeric_cols[:8]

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

    # ---- Full-feature compact coverage table (100% of numeric/encoded features) ----
    card_map = partition_results["feature_cardinality"]
    coverage_table: dict[str, dict[str, Any]] = {}
    for col in all_numeric_cols:
        c_info = card_map.get(col, {}) if isinstance(card_map, dict) else {}
        d_info = class_diversity_contrast.get(col, {})
        coverage_table[col] = {
            "unique_values": c_info.get("unique_values"),
            "shortcut_acc": nonlinear_scores.get(col),
            "label_corr": corr_map_all.get(col),
            "min_class_unique": d_info.get("min_class_unique"),
            "max_class_unique": d_info.get("max_class_unique"),
        }
    partition_results["feature_coverage_table"] = coverage_table

    # ---- Distribution metrics (profile top hybrid features uniformly) ----
    dist_candidates = [feat for feat in top_features[:6] if feat in df.columns]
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
