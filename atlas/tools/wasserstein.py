"""Wasserstein distance tool for MVP tools layer.

This module is fully decoupled from agent logic and relies on the
dataset abstraction layer for loading and validation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pandas.api.types import is_numeric_dtype
from scipy.stats import wasserstein_distance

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


def _compute_wasserstein_stats(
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

    feature_values = df[feature_name].to_numpy(dtype=float)
    label_values = df[label_column]

    finite_mask = np.isfinite(feature_values)
    feature_values = feature_values[finite_mask]
    label_values = label_values.iloc[finite_mask]

    attack_mask = build_attack_mask(
        label_series=label_values,
        normal_labels=normal_labels,
        attack_labels=attack_labels,
        attack_label_mode=attack_label_mode,
    )
    normal_mask = ~attack_mask

    attack_values = feature_values[attack_mask]
    normal_values = feature_values[normal_mask]

    if attack_values.size == 0 or normal_values.size == 0:
        raise DatasetValidationError(
            f"Feature '{feature_name}' has no valid values for one class after filtering "
            f"(n_normal={int(normal_values.size)}, n_attack={int(attack_values.size)})."
        )

    raw_distance = float(wasserstein_distance(normal_values, attack_values))
    combined_std = float(np.std(feature_values))
    normalized = 0.0 if combined_std <= 0.0 else float(raw_distance / combined_std)

    return {
        "raw_distance": raw_distance,
        "normalization_std": combined_std,
        "normalized": normalized,
        "n_rows_total": int(len(df)),
        "n_valid_rows": int(feature_values.size),
        "n_attack": int(attack_values.size),
        "n_normal": int(normal_values.size),
    }


def wasserstein(
    feature_name: str,
    dataset_path: str | Path,
    config: DatasetConfig | None = None,
    dataset_frame: pd.DataFrame | None = None,
    valid_numeric_features: list[str] | None = None,
    step: Any | None = None,
) -> dict[str, Any]:
    """Compute normalized 1D Wasserstein distance for one feature with calibrated signals."""
    try:
        cfg, df, resolved_valid_features = resolve_tool_inputs(
            dataset_path, config, dataset_frame, valid_numeric_features
        )
        feature_name = validate_feature_name(feature_name, resolved_valid_features)

        stats = get_or_cache(
            df,
            f"wasserstein::{feature_name}",
            lambda: _compute_wasserstein_stats(
                df,
                feature_name=feature_name,
                label_column=cfg.label_column,
                normal_labels=cfg.normal_labels,
                attack_labels=cfg.attack_labels,
                attack_label_mode=cfg.attack_label_mode,
            ),
        )

        normalized = float(stats["normalized"])
        raw_distance = float(stats["raw_distance"])
        combined_std = float(stats["normalization_std"])

        # Preserve "wasserstein_distance" for backward compatibility while emitting calibrated drift signals.
        signals = ["wasserstein_distance"]
        if normalized >= 2.0:
            signals.append("extreme_distributional_drift")
        elif normalized >= 1.0:
            signals.append("strong_distributional_drift")
        elif normalized >= 0.5:
            signals.append("moderate_distributional_drift")
        elif normalized < 0.2:
            signals.append("aligned_distributions")

        support = build_support(df, cfg.label_column)
        support["n_valid_rows"] = stats["n_valid_rows"]
        support["per_class"] = {"normal": stats["n_normal"], "attack": stats["n_attack"]}

        return build_success_result(
            tool_name="wasserstein",
            feature_name=feature_name,
            value=normalized,
            signals=signals,
            metrics={
                "raw_distance": raw_distance,
                "normalization_std": combined_std,
                "normalized": normalized,
            },
            support=support,
            step=step,
            meta={
                "dataset_path": str(dataset_path),
                "label_column": cfg.label_column,
                "raw_distance": raw_distance,
                "normalization_std": combined_std,
                "n_rows": stats["n_rows_total"],
                "n_valid_rows": stats["n_valid_rows"],
                "n_normal": stats["n_normal"],
                "n_attack": stats["n_attack"],
                "normal_labels": list(cfg.normal_labels),
                "attack_labels": list(cfg.attack_labels),
                "attack_label_mode": cfg.attack_label_mode,
            },
        )
    except InvalidFeatureNameError as exc:
        return build_error_result(
            tool_name="wasserstein",
            feature_name=feature_name,
            error_code="INVALID_FEATURE",
            error_message=str(exc),
            step=step,
        )
    except InvalidDatasetConfigError as exc:
        return build_error_result(
            tool_name="wasserstein",
            feature_name=feature_name,
            error_code="INVALID_CONFIG",
            error_message=str(exc),
            step=step,
        )
    except MissingLabelColumnError as exc:
        return build_error_result(
            tool_name="wasserstein",
            feature_name=feature_name,
            error_code="MISSING_LABEL_COLUMN",
            error_message=str(exc),
            step=step,
        )
    except DatasetValidationError as exc:
        return build_error_result(
            tool_name="wasserstein",
            feature_name=feature_name,
            error_code="DATASET_VALIDATION_ERROR",
            error_message=str(exc),
            step=step,
        )
    except Exception as exc:  # noqa: BLE001
        return build_error_result(
            tool_name="wasserstein",
            feature_name=feature_name,
            error_code="RUNTIME_ERROR",
            error_message=str(exc),
            step=step,
        )
