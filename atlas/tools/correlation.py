"""Correlation tool for MVP tools layer.

This module is fully decoupled from agent logic and relies on the
dataset abstraction layer for loading and validation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from pandas.api.types import is_numeric_dtype

from atlas.data_io.dataset_config import DatasetConfig
from atlas.data_io.validation import (
    build_attack_mask,
    DatasetValidationError,
    InvalidFeatureNameError,
    InvalidDatasetConfigError,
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


def _compute_label_correlation_stats(
    df: pd.DataFrame,
    *,
    feature_name: str,
    label_column: str,
    normal_labels: list[str],
    attack_labels: list[str],
    attack_label_mode: str,
) -> dict[str, Any]:
    if not is_numeric_dtype(df[feature_name]):
        raise DatasetValidationError(
            f"Feature '{feature_name}' is not numeric (dtype={df[feature_name].dtype})."
        )

    attack_mask = build_attack_mask(
        label_series=df[label_column],
        normal_labels=normal_labels,
        attack_labels=attack_labels,
        attack_label_mode=attack_label_mode,
    )
    binary_label = pd.Series(attack_mask.astype(int), index=df.index)
    pair = pd.concat([df[feature_name], binary_label], axis=1).dropna()
    pair.columns = [feature_name, "_binary_label"]

    if pair.empty:
        raise DatasetValidationError(
            f"No valid rows remain after dropping missing values for '{feature_name}'."
        )

    feature_series = pair[feature_name]
    label_series = pair["_binary_label"]
    value = feature_series.corr(label_series)
    if pd.isna(value):
        raise DatasetValidationError(
            f"Correlation is undefined for '{feature_name}' due to zero variance."
        )

    n_valid_rows = int(len(pair))
    n_attack = int(label_series.sum())
    n_normal = int(n_valid_rows - n_attack)

    return {
        "correlation": float(value),
        "feature_variance": float(feature_series.var()),
        "label_variance": float(label_series.var()),
        "n_unique_feature_values": int(feature_series.nunique(dropna=True)),
        "feature_std": float(feature_series.std(ddof=0)),
        "label_std": float(label_series.std(ddof=0)),
        "attack_rate": float(label_series.mean()),
        "n_rows_total": int(len(df)),
        "n_valid_rows": n_valid_rows,
        "n_attack": n_attack,
        "n_normal": n_normal,
    }


def correlation(
    feature_name: str,
    dataset_path: str | Path,
    config: DatasetConfig | None = None,
    dataset_frame: pd.DataFrame | None = None,
    valid_numeric_features: list[str] | None = None,
    step: Any | None = None,
) -> dict[str, Any]:
    """Compute Pearson correlation(feature, binary_label) with calibrated signals."""
    try:
        cfg, df, resolved_valid_features = resolve_tool_inputs(
            dataset_path, config, dataset_frame, valid_numeric_features
        )
        feature_name = validate_feature_name(feature_name, resolved_valid_features)

        stats = get_or_cache(
            df,
            f"correlation::{feature_name}",
            lambda: _compute_label_correlation_stats(
                df,
                feature_name=feature_name,
                label_column=cfg.label_column,
                normal_labels=cfg.normal_labels,
                attack_labels=cfg.attack_labels,
                attack_label_mode=cfg.attack_label_mode,
            ),
        )

        corr_value = float(stats["correlation"])
        abs_corr = abs(corr_value)
        signals = ["pearson_correlation"]
        if abs_corr >= 0.70:
            signals.append("high_linear_label_correlation")
        elif abs_corr >= 0.40:
            signals.append("moderate_label_correlation")
        elif abs_corr < 0.10:
            signals.append("uncorrelated_with_label")

        metrics = {
            "correlation": corr_value,
            "feature_variance": stats["feature_variance"],
            "label_variance": stats["label_variance"],
            "n_unique_feature_values": stats["n_unique_feature_values"],
            "feature_std": stats["feature_std"],
            "label_std": stats["label_std"],
            "attack_rate": stats["attack_rate"],
        }

        support = build_support(df, cfg.label_column)
        support["n_valid_rows"] = stats["n_valid_rows"]
        support["per_class"] = {"normal": stats["n_normal"], "attack": stats["n_attack"]}

        return build_success_result(
            tool_name="correlation",
            feature_name=feature_name,
            value=corr_value,
            signals=signals,
            metrics=metrics,
            support=support,
            step=step,
            meta={
                "dataset_path": str(dataset_path),
                "label_column": cfg.label_column,
                "n_rows": stats["n_rows_total"],
                "n_valid_rows": stats["n_valid_rows"],
                "normal_labels": list(cfg.normal_labels),
                "attack_labels": list(cfg.attack_labels),
                "attack_label_mode": cfg.attack_label_mode,
            },
        )
    except InvalidFeatureNameError as exc:
        return build_error_result(
            tool_name="correlation",
            feature_name=feature_name,
            error_code="INVALID_FEATURE",
            error_message=str(exc),
            step=step,
        )
    except InvalidDatasetConfigError as exc:
        return build_error_result(
            tool_name="correlation",
            feature_name=feature_name,
            error_code="INVALID_CONFIG",
            error_message=str(exc),
            step=step,
        )
    except MissingLabelColumnError as exc:
        return build_error_result(
            tool_name="correlation",
            feature_name=feature_name,
            error_code="MISSING_LABEL_COLUMN",
            error_message=str(exc),
            step=step,
        )
    except DatasetValidationError as exc:
        return build_error_result(
            tool_name="correlation",
            feature_name=feature_name,
            error_code="DATASET_VALIDATION_ERROR",
            error_message=str(exc),
            step=step,
        )
    except Exception as exc:  # noqa: BLE001
        return build_error_result(
            tool_name="correlation",
            feature_name=feature_name,
            error_code="RUNTIME_ERROR",
            error_message=str(exc),
            step=step,
        )
