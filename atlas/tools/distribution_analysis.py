"""Phase 2 tool: compact distribution analysis."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from atlas.data_io.dataset_config import DatasetConfig
from atlas.data_io.validation import (
    DatasetValidationError,
    InvalidDatasetConfigError,
    InvalidFeatureNameError,
    MissingLabelColumnError,
    validate_feature_name,
)
from atlas.data_io.explore import distribution_metrics
from atlas.tools.common import (
    build_error_result,
    build_success_result,
    build_support,
    get_or_cache,
    resolve_tool_inputs,
)


def distribution_analysis(
    feature_name: str,
    dataset_path: str | Path,
    config: DatasetConfig | None = None,
    dataset_frame: pd.DataFrame | None = None,
    valid_numeric_features: list[str] | None = None,
    step: Any | None = None,
) -> dict[str, Any]:
    """Analyze class-conditioned value distributions for one feature."""
    try:
        cfg, df, resolved_valid_features = resolve_tool_inputs(
            dataset_path, config, dataset_frame, valid_numeric_features
        )
        feature_name = validate_feature_name(
            feature_name, resolved_valid_features)

        summary = get_or_cache(
            df,
            f"distribution_analysis::{feature_name}",
            lambda: distribution_metrics(
                df, feature_name, label_col=cfg.label_column),
        )

        labels = [
            label
            for label, val in summary.items()
            if isinstance(val, dict) and "dominant_ratio" in val
        ]
        metrics: dict[str, Any] = {
            "entropy": {str(label): summary[label].get("entropy") for label in labels},
            "dominant_ratio": {
                str(label): summary[label].get("dominant_ratio") for label in labels
            },
            "n_samples_per_class": {
                str(label): int(summary[label].get("n_samples", 0)) for label in labels
            },
            "unique_values_per_class": {
                str(label): int(summary[label].get("unique_values", 0)) for label in labels
            },
            "discretization_mode": {
                str(label): summary[label].get("discretization_mode", "exact") for label in labels
            },
            "top_values_per_class": {
                str(label): list(summary[label].get("top_values") or []) for label in labels
            },
            "js_divergence": summary.get("js_divergence"),
            "js_divergence_base": summary.get("js_divergence_base", 2),
            "js_divergence_saturated": bool(summary.get("js_divergence_saturated", False)),
            "disjoint_class_pair_count": int(summary.get("disjoint_class_pair_count", 0)),
            "total_class_pair_count": int(summary.get("total_class_pair_count", 0)),
            "support_overlap_ratio": summary.get("support_overlap_ratio"),
        }

        # Auxiliary stratification breakdown (e.g., UNSW-NB15 attack_cat) if attached
        aux_cols = (
            df.attrs.get("auxiliary_columns")
            if hasattr(df, "attrs") and isinstance(df.attrs, dict)
            else None
        )
        inv_cb = (
            (df.attrs.get("categorical_inverse_codebooks") or {}).get(str(feature_name), {})
            if hasattr(df, "attrs") and isinstance(df.attrs, dict)
            else {}
        )
        if isinstance(aux_cols, dict) and aux_cols:
            aux_summary: dict[str, Any] = {}
            feat_series = pd.to_numeric(df[feature_name], errors="coerce")
            for aux_name, aux_vals in aux_cols.items():
                if len(aux_vals) != len(df):
                    continue
                aux_series = pd.Series(aux_vals, index=df.index)
                per_cat: dict[str, Any] = {}
                for cat_val, cat_count in aux_series.value_counts().head(10).items():
                    sub = feat_series[aux_series == cat_val].dropna()
                    if sub.empty:
                        continue
                    vc = sub.value_counts()
                    top_val = vc.index[0]
                    top_cnt = int(vc.iloc[0])
                    decoded = str(top_val)
                    if inv_cb:
                        try:
                            ik = str(int(top_val))
                            if ik in inv_cb:
                                decoded = f"{inv_cb[ik]} (code={ik})"
                        except (TypeError, ValueError):
                            pass
                    elif isinstance(top_val, (int, np.integer)):
                        decoded = str(int(top_val))
                    elif isinstance(top_val, (float, np.floating)):
                        decoded = str(round(float(top_val), 4))
                    per_cat[str(cat_val)] = {
                        "n": int(cat_count),
                        "top_value": decoded,
                        "top_count": top_cnt,
                        "top_share": round(float(top_cnt / len(sub)), 4),
                        "nunique": int(len(vc)),
                    }
                if per_cat:
                    aux_summary[str(aux_name)] = per_cat
            if aux_summary:
                metrics["auxiliary_top_values"] = aux_summary

        signals: list[str] = []
        entropies = [summary[label].get("entropy") for label in labels]
        finite_entropies = [
            float(value) for value in entropies if isinstance(value, (int, float))]
        if finite_entropies and min(finite_entropies) <= 1.0:
            signals.append("low_entropy")

        dominant_ratios = [
            summary[label].get("dominant_ratio")
            for label in labels
            if int(summary[label].get("n_samples", 0)) >= 5
        ]
        finite_dominant = [
            float(value) for value in dominant_ratios if isinstance(value, (int, float))]
        if finite_dominant and max(finite_dominant) >= 0.8:
            signals.append("dominant_value")

        if any(0 < int(summary[label].get("n_samples", 0)) < 30 for label in labels):
            signals.append("low_sample_class")

        js_divergence = summary.get("js_divergence")
        if isinstance(js_divergence, (int, float)) and float(js_divergence) >= 0.5:
            signals.append("high_class_separation")
        if metrics["js_divergence_saturated"]:
            signals.append("disjoint_class_support")

        representative_value: float | None
        if isinstance(js_divergence, (int, float)):
            representative_value = float(js_divergence)
        elif finite_dominant:
            representative_value = float(max(finite_dominant))
        else:
            representative_value = None

        return build_success_result(
            tool_name="distribution_analysis",
            feature_name=feature_name,
            value=representative_value,
            signals=signals,
            metrics=metrics,
            support=build_support(df, cfg.label_column),
            step=step,
            meta={"dataset_path": str(dataset_path),
                  "label_column": cfg.label_column},
        )
    except InvalidFeatureNameError as exc:
        return build_error_result(
            tool_name="distribution_analysis",
            feature_name=feature_name,
            error_code="INVALID_FEATURE",
            error_message=str(exc),
            step=step,
        )
    except InvalidDatasetConfigError as exc:
        return build_error_result(
            tool_name="distribution_analysis",
            feature_name=feature_name,
            error_code="INVALID_CONFIG",
            error_message=str(exc),
            step=step,
        )
    except MissingLabelColumnError as exc:
        return build_error_result(
            tool_name="distribution_analysis",
            feature_name=feature_name,
            error_code="MISSING_LABEL_COLUMN",
            error_message=str(exc),
            step=step,
        )
    except DatasetValidationError as exc:
        return build_error_result(
            tool_name="distribution_analysis",
            feature_name=feature_name,
            error_code="DATASET_VALIDATION_ERROR",
            error_message=str(exc),
            step=step,
        )
    except Exception as exc:  # noqa: BLE001
        return build_error_result(
            tool_name="distribution_analysis",
            feature_name=feature_name,
            error_code="RUNTIME_ERROR",
            error_message=str(exc),
            step=step,
        )
