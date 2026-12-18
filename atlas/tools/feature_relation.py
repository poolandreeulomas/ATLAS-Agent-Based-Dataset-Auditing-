"""Phase 2 tool: relation between two numeric features."""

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
from atlas.tools.common import (
    build_error_result,
    build_success_result,
    build_support,
    get_or_cache,
    resolve_tool_inputs,
)


def feature_relation(
    feature_name: str,
    dataset_path: str | Path,
    config: DatasetConfig | None = None,
    dataset_frame: pd.DataFrame | None = None,
    valid_numeric_features: list[str] | None = None,
    step: Any | None = None,
    related_feature_name: str | None = None,
) -> dict[str, Any]:
    """Return pairwise correlation evidence for two numeric features.

    If `related_feature_name` is omitted, the strongest correlated partner for
    `feature_name` is selected deterministically from the correlation matrix.
    """
    try:
        cfg, df, resolved_valid_features = resolve_tool_inputs(
            dataset_path, config, dataset_frame, valid_numeric_features
        )
        feature_name = validate_feature_name(
            feature_name, resolved_valid_features)

        corr_matrix = get_or_cache(
            df,
            "feature_relation::corr_matrix",
            lambda: df[resolved_valid_features].corr(numeric_only=True),
        )

        partner = related_feature_name
        if partner is not None:
            partner = validate_feature_name(partner, resolved_valid_features)
        else:
            candidates = []
            for other_feature in resolved_valid_features:
                if other_feature == feature_name:
                    continue
                value = corr_matrix.loc[feature_name, other_feature]
                if pd.isna(value):
                    continue
                candidates.append(
                    (abs(float(value)), other_feature, float(value)))
            if not candidates:
                return build_error_result(
                    tool_name="feature_relation",
                    feature_name=feature_name,
                    error_code="INSUFFICIENT_RELATION_DATA",
                    error_message="No valid partner feature found for relation analysis.",
                    step=step,
                )
            candidates.sort(key=lambda item: (-item[0], item[1]))
            partner = candidates[0][1]

        corr_value = corr_matrix.loc[feature_name, partner]
        if pd.isna(corr_value):
            return build_error_result(
                tool_name="feature_relation",
                feature_name=f"{feature_name}|{partner}",
                error_code="INSUFFICIENT_VARIANCE",
                error_message="Correlation between selected features is undefined.",
                step=step,
            )

        corr_value = float(corr_value)
        s1 = pd.to_numeric(df[feature_name], errors="coerce")
        s2 = pd.to_numeric(df[partner], errors="coerce")
        valid_mask = s1.notna() & s2.notna() & np.isfinite(s1) & np.isfinite(s2)
        row_equal_ratio: float | None = None
        row_identical: bool | None = None
        max_abs_diff: float | None = None
        if bool(valid_mask.any()):
            v1 = s1.loc[valid_mask].to_numpy(dtype=float)
            v2 = s2.loc[valid_mask].to_numpy(dtype=float)
            eq_mask = np.isclose(v1, v2, rtol=1e-9, atol=1e-12)
            row_equal_ratio = float(np.mean(eq_mask))
            row_identical = bool(np.all(eq_mask))
            max_abs_diff = float(np.max(np.abs(v1 - v2)))

        # Per-class correlation (classes with >= 20 valid pairs, top 10 classes by frequency)
        per_class_correlation: dict[str, float] = {}
        if cfg.label_column in df.columns:
            top_classes = (
                df[cfg.label_column].value_counts(dropna=True).head(10).index.tolist()
            )
            for cls_val in top_classes:
                cls_mask = valid_mask & (df[cfg.label_column] == cls_val)
                if int(cls_mask.sum()) < 20:
                    continue
                c1 = s1.loc[cls_mask].to_numpy(dtype=float)
                c2 = s2.loc[cls_mask].to_numpy(dtype=float)
                if float(np.std(c1)) > 0.0 and float(np.std(c2)) > 0.0:
                    r_cls = float(np.corrcoef(c1, c2)[0, 1])
                    if np.isfinite(r_cls):
                        per_class_correlation[str(cls_val)] = round(r_cls, 6)

        # Deduplicated correlation (on unique exact rows)
        dedup_correlation: float | None = None
        duplicate_mask = get_or_cache(
            df, "duplication_analysis::mask", lambda: df.duplicated()
        )
        if bool(duplicate_mask.any()):
            dedup_mask = valid_mask & (~duplicate_mask)
            if int(dedup_mask.sum()) >= 3:
                d1 = s1.loc[dedup_mask].to_numpy(dtype=float)
                d2 = s2.loc[dedup_mask].to_numpy(dtype=float)
                if float(np.std(d1)) > 0.0 and float(np.std(d2)) > 0.0:
                    r_dedup = float(np.corrcoef(d1, d2)[0, 1])
                    if np.isfinite(r_dedup):
                        dedup_correlation = round(r_dedup, 6)

        signals: list[str] = []
        if abs(corr_value) >= 0.95:
            signals.append("high_redundancy")
        if row_identical is True:
            signals.append("row_identical_pair")
        elif abs(corr_value) >= 0.999 and row_identical is False:
            signals.append("exact_linear_non_identical")
        if len(per_class_correlation) >= 2:
            cls_vals = list(per_class_correlation.values())
            if (max(cls_vals) - min(cls_vals)) >= 0.4:
                signals.append("class_specific_dependency")
        if dedup_correlation is not None and abs(corr_value - dedup_correlation) >= 0.15:
            signals.append("duplication_inflated_correlation")

        metrics: dict[str, Any] = {"correlation": corr_value}
        if row_equal_ratio is not None:
            metrics["row_equal_ratio"] = row_equal_ratio
        if row_identical is not None:
            metrics["row_identical"] = row_identical
        if max_abs_diff is not None:
            metrics["max_abs_diff"] = max_abs_diff
        if per_class_correlation:
            metrics["per_class_correlation"] = per_class_correlation
        if dedup_correlation is not None:
            metrics["dedup_correlation"] = dedup_correlation

        pair_name = "|".join(sorted([feature_name, partner]))
        return build_success_result(
            tool_name="feature_relation",
            feature_name=pair_name,
            value=corr_value,
            signals=signals,
            metrics=metrics,
            support=build_support(df, cfg.label_column),
            step=step,
            meta={
                "dataset_path": str(dataset_path),
                "label_column": cfg.label_column,
                "feature_1": feature_name,
                "feature_2": partner,
            },
        )
    except InvalidFeatureNameError as exc:
        return build_error_result(
            tool_name="feature_relation",
            feature_name=feature_name,
            error_code="INVALID_FEATURE",
            error_message=str(exc),
            step=step,
        )
    except InvalidDatasetConfigError as exc:
        return build_error_result(
            tool_name="feature_relation",
            feature_name=feature_name,
            error_code="INVALID_CONFIG",
            error_message=str(exc),
            step=step,
        )
    except MissingLabelColumnError as exc:
        return build_error_result(
            tool_name="feature_relation",
            feature_name=feature_name,
            error_code="MISSING_LABEL_COLUMN",
            error_message=str(exc),
            step=step,
        )
    except DatasetValidationError as exc:
        return build_error_result(
            tool_name="feature_relation",
            feature_name=feature_name,
            error_code="DATASET_VALIDATION_ERROR",
            error_message=str(exc),
            step=step,
        )
    except Exception as exc:  # noqa: BLE001
        return build_error_result(
            tool_name="feature_relation",
            feature_name=feature_name,
            error_code="RUNTIME_ERROR",
            error_message=str(exc),
            step=step,
        )
