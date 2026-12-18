"""Phase 2 tool: dataset-level duplication analysis."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from atlas.data_io.dataset_config import DatasetConfig
from atlas.data_io.validation import DatasetValidationError, InvalidDatasetConfigError, MissingLabelColumnError
from atlas.tools.common import (
    build_error_result,
    build_success_result,
    build_support,
    get_or_cache,
    resolve_tool_inputs,
)


def _decode_row_signature(
    row: pd.Series,
    cols: list[str],
    inv_codebooks: dict[str, dict[Any, str]],
) -> dict[str, Any]:
    sig: dict[str, Any] = {}
    for col in cols:
        val = row.get(col)
        cb = inv_codebooks.get(str(col)) or {}
        if cb:
            try:
                key = int(val)
                if key in cb:
                    sig[str(col)] = f"{cb[key]} (code={key})"
                    continue
                if str(key) in cb:
                    sig[str(col)] = f"{cb[str(key)]} (code={key})"
                    continue
            except Exception:
                pass
        if isinstance(val, (np.integer,)):
            sig[str(col)] = int(val)
        elif isinstance(val, (np.floating, float)):
            sig[str(col)] = round(float(val), 4) if np.isfinite(val) else str(val)
        else:
            sig[str(col)] = val
    return sig


def _compute_duplication_details(df: pd.DataFrame, label_column: str) -> dict[str, Any]:
    """Compute exact-row duplication, group sizes, per-class rates, and feature-only label conflicts."""
    duplicate_mask = get_or_cache(
        df, "duplication_analysis::mask", lambda: df.duplicated()
    )
    duplicate_count = int(duplicate_mask.sum())
    n_total = int(len(df))
    duplicate_ratio = float(duplicate_count / n_total) if n_total > 0 else 0.0
    inv_codebooks = (
        dict(df.attrs.get("categorical_inverse_codebooks") or {})
        if hasattr(df, "attrs") and isinstance(df.attrs, dict)
        else {}
    )
    feature_cols = [c for c in df.columns if c != label_column]
    # Prefer encoded categorical columns + lowest-cardinality informative numeric columns for concise signatures
    sig_cols = [c for c in inv_codebooks if c in feature_cols][:3]
    for c in feature_cols:
        if c not in sig_cols:
            sig_cols.append(c)
        if len(sig_cols) >= 6:
            break

    # Exact-row group sizes (O(N) via 64-bit row hashing)
    top_duplicate_groups: list[dict[str, Any]] = []
    if n_total > 0:
        row_hashes = pd.util.hash_pandas_object(df, index=False)
        group_sizes = row_hashes.value_counts()
        dup_groups = group_sizes[group_sizes >= 2]
        duplicate_group_count = int(len(dup_groups))
        if duplicate_group_count > 0:
            sizes_arr = dup_groups.to_numpy(dtype=float)
            max_group_size = int(np.max(sizes_arr))
            group_size_quantiles = {
                "p50": float(np.percentile(sizes_arr, 50)),
                "p90": float(np.percentile(sizes_arr, 90)),
                "max": float(max_group_size),
            }
            for h_val, cnt in dup_groups.head(3).items():
                first_idx = int(np.flatnonzero(row_hashes.to_numpy() == h_val)[0])
                row_obj = df.iloc[first_idx]
                top_duplicate_groups.append(
                    {
                        "count": int(cnt),
                        "label": str(row_obj[label_column]) if label_column in df.columns else None,
                        "sample_values": _decode_row_signature(row_obj, sig_cols, inv_codebooks),
                    }
                )
        else:
            max_group_size = 1
            group_size_quantiles = {"p50": 0.0, "p90": 0.0, "max": 0.0}
    else:
        duplicate_group_count = 0
        max_group_size = 0
        group_size_quantiles = {"p50": 0.0, "p90": 0.0, "max": 0.0}

    metrics: dict[str, Any] = {
        "duplicate_count": duplicate_count,
        "duplicate_ratio": duplicate_ratio,
        "duplicate_group_count": duplicate_group_count,
        "max_group_size": max_group_size,
        "group_size_quantiles": group_size_quantiles,
    }
    if top_duplicate_groups:
        metrics["top_duplicate_groups"] = top_duplicate_groups

    if label_column in df.columns and n_total > 0:
        class_totals_raw = df[label_column].value_counts(dropna=False).to_dict()
        class_totals = {str(label): int(count) for label, count in class_totals_raw.items()}
        dup_counts_raw = df.loc[duplicate_mask, label_column].value_counts(dropna=False).to_dict()
        dup_counts = {str(label): int(count) for label, count in dup_counts_raw.items()}
        dup_rates = {
            cls: float(round(dup_counts.get(cls, 0) / total, 6)) if total > 0 else 0.0
            for cls, total in class_totals.items()
        }
        metrics["duplicate_count_per_class"] = dup_counts
        metrics["class_totals"] = class_totals
        metrics["duplicate_rate_per_class"] = dup_rates

        # Post-dedup class share shift
        dedup_totals = {cls: max(0, total - dup_counts.get(cls, 0)) for cls, total in class_totals.items()}
        dedup_sum = sum(dedup_totals.values())
        if dedup_sum > 0:
            metrics["dedup_class_shares"] = {
                cls: round(float(cnt / dedup_sum), 4) for cls, cnt in dedup_totals.items()
            }

        # Feature-only label conflict detection (identical feature vector, differing labels)
        top_conflict_groups: list[dict[str, Any]] = []
        if feature_cols:
            feat_hashes = pd.util.hash_pandas_object(df[feature_cols], index=False)
            fh_arr = feat_hashes.to_numpy()
            lbl_arr = df[label_column].astype(str).to_numpy()
            hash_df = pd.DataFrame({"_fh": fh_arr, "_lbl": lbl_arr})
            grouped = hash_df.groupby("_fh", sort=False)["_lbl"].agg(["size", "nunique"])
            conflicting = grouped[grouped["nunique"] > 1].sort_values("size", ascending=False)
            conflict_groups = int(len(conflicting))
            conflict_rows = int(conflicting["size"].sum()) if conflict_groups > 0 else 0
            for fh_val, row_meta in conflicting.head(3).iterrows():
                match_pos = np.flatnonzero(fh_arr == fh_val)
                lbl_dist = pd.Series(lbl_arr[match_pos]).value_counts().to_dict()
                top_conflict_groups.append(
                    {
                        "rows": int(row_meta["size"]),
                        "label_counts": {str(k): int(v) for k, v in lbl_dist.items()},
                        "sample_values": _decode_row_signature(df.iloc[int(match_pos[0])], sig_cols, inv_codebooks),
                    }
                )
        else:
            conflict_groups = 0
            conflict_rows = 0
        metrics["feature_only_label_conflict_groups"] = conflict_groups
        metrics["feature_only_label_conflict_rows"] = conflict_rows
        metrics["feature_only_label_conflict_ratio"] = (
            float(conflict_rows / n_total) if n_total > 0 else 0.0
        )
        if top_conflict_groups:
            metrics["top_conflict_groups"] = top_conflict_groups

    return metrics


def duplication_analysis(
    feature_name: str | None,
    dataset_path: str | Path,
    config: DatasetConfig | None = None,
    dataset_frame: pd.DataFrame | None = None,
    valid_numeric_features: list[str] | None = None,
    step: Any | None = None,
) -> dict[str, Any]:
    """Return exact-duplicate, per-class rate, group-size, and label-conflict evidence."""
    dataset_feature_name = "__dataset__"
    try:
        cfg, df, _ = resolve_tool_inputs(
            dataset_path, config, dataset_frame, valid_numeric_features)

        metrics = get_or_cache(
            df,
            f"duplication_analysis::details::{cfg.label_column}",
            lambda: _compute_duplication_details(df, cfg.label_column),
        )
        duplicate_ratio = float(metrics.get("duplicate_ratio", 0.0))
        duplicate_count = int(metrics.get("duplicate_count", 0))
        max_group_size = int(metrics.get("max_group_size", 0))
        conflict_rows = int(metrics.get("feature_only_label_conflict_rows", 0))

        signals: list[str] = []
        if duplicate_ratio >= 0.2:
            signals.append("high_duplication")
        elif duplicate_ratio >= 0.05:
            signals.append("moderate_duplication")
        if conflict_rows > 0:
            signals.append("label_conflicting_duplicates")
        if duplicate_count > 0 and (
            max_group_size >= 100 or (max_group_size / max(1, duplicate_count)) >= 0.25
        ):
            signals.append("concentrated_duplicate_groups")

        return build_success_result(
            tool_name="duplication_analysis",
            feature_name=dataset_feature_name,
            value=duplicate_ratio,
            signals=signals,
            metrics=metrics,
            support=build_support(df, cfg.label_column),
            step=step,
            meta={"dataset_path": str(dataset_path),
                  "label_column": cfg.label_column},
        )
    except InvalidDatasetConfigError as exc:
        return build_error_result(
            tool_name="duplication_analysis",
            feature_name=dataset_feature_name,
            error_code="INVALID_CONFIG",
            error_message=str(exc),
            step=step,
        )
    except MissingLabelColumnError as exc:
        return build_error_result(
            tool_name="duplication_analysis",
            feature_name=dataset_feature_name,
            error_code="MISSING_LABEL_COLUMN",
            error_message=str(exc),
            step=step,
        )
    except DatasetValidationError as exc:
        return build_error_result(
            tool_name="duplication_analysis",
            feature_name=dataset_feature_name,
            error_code="DATASET_VALIDATION_ERROR",
            error_message=str(exc),
            step=step,
        )
    except Exception as exc:  # noqa: BLE001
        return build_error_result(
            tool_name="duplication_analysis",
            feature_name=dataset_feature_name,
            error_code="RUNTIME_ERROR",
            error_message=str(exc),
            step=step,
        )
