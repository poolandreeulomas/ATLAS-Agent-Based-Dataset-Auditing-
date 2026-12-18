"""Phase 3A tool: dataset-level row-order / capture-window leakage analysis."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import balanced_accuracy_score
from sklearn.model_selection import StratifiedKFold, StratifiedShuffleSplit
from sklearn.tree import DecisionTreeClassifier

from atlas.data_io.dataset_config import DatasetConfig
from atlas.data_io.validation import (
    DatasetValidationError,
    InvalidDatasetConfigError,
    MissingLabelColumnError,
    build_attack_mask,
)
from atlas.tools.common import (
    build_error_result,
    build_success_result,
    build_support,
    get_or_cache,
    resolve_tool_inputs,
)


def _compute_row_order_metrics(
    df: pd.DataFrame,
    *,
    label_column: str,
    normal_labels: list[str],
    attack_labels: list[str],
    attack_label_mode: str,
) -> dict[str, Any]:
    label_series = df[label_column]
    valid_mask = label_series.notna().to_numpy(dtype=bool)
    n_rows = int(valid_mask.sum())
    if n_rows < 6:
        raise DatasetValidationError(
            "Row-order leakage analysis requires at least 6 labeled rows."
        )

    y = build_attack_mask(
        label_series[valid_mask],
        normal_labels,
        attack_labels,
        attack_label_mode,
    ).astype(int)

    n1 = int(np.sum(y == 1))
    n0 = int(np.sum(y == 0))
    if n0 == 0 or n1 == 0:
        return {
            "n_rows": n_rows,
            "single_class": True,
            "runs_count": 1,
            "expected_runs": 1.0,
            "runs_z_score": 0.0,
            "block_count": 1,
            "mean_block_length": float(n_rows),
            "median_block_length": float(n_rows),
            "max_block_length": n_rows,
            "row_position_cv_balanced_accuracy": 0.5,
        }

    # Contiguous label blocks and Wald-Wolfowitz runs test
    changes = np.flatnonzero(y[1:] != y[:-1]) + 1
    boundaries = np.concatenate(([0], changes, [n_rows]))
    block_lengths = np.diff(boundaries)
    runs_count = int(len(block_lengths))

    denom = float(n_rows)
    expected_runs = 1.0 + (2.0 * n0 * n1) / denom
    var_num = 2.0 * n0 * n1 * (2.0 * n0 * n1 - denom)
    var_den = (denom * denom) * (denom - 1.0)
    runs_var = var_num / var_den if var_den > 0 else 0.0
    runs_z = (
        float((runs_count - expected_runs) / math.sqrt(runs_var))
        if runs_var > 0.0
        else 0.0
    )

    # Row-position CV balanced accuracy (preserving original row indices)
    positions = np.arange(n_rows, dtype=float) / float(max(1, n_rows - 1))
    x_pos = positions.reshape(-1, 1)
    y_cv = y
    sampled = False
    if n_rows > 50000:
        sampled = True
        min_cls = min(n0, n1)
        if min_cls >= 2:
            splitter = StratifiedShuffleSplit(
                n_splits=1, train_size=50000, random_state=42
            )
            idx, _ = next(splitter.split(x_pos, y_cv))
            x_pos = x_pos[idx]
            y_cv = y_cv[idx]

    counts = np.bincount(y_cv, minlength=2)
    min_class = int(counts.min())
    n_splits = 3 if min_class >= 3 else (2 if min_class >= 2 else 0)
    if n_splits >= 2:
        skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
        fold_scores: list[float] = []
        for train_idx, test_idx in skf.split(x_pos, y_cv):
            clf = DecisionTreeClassifier(
                max_depth=3, class_weight="balanced", random_state=42
            )
            clf.fit(x_pos[train_idx], y_cv[train_idx])
            fold_scores.append(
                float(balanced_accuracy_score(y_cv[test_idx], clf.predict(x_pos[test_idx])))
            )
        pos_cv_acc = float(np.mean(fold_scores))
    else:
        pos_cv_acc = 0.5

    return {
        "n_rows": n_rows,
        "single_class": False,
        "sampled_for_cv": sampled,
        "runs_count": runs_count,
        "expected_runs": round(float(expected_runs), 2),
        "runs_z_score": round(float(runs_z), 4),
        "block_count": runs_count,
        "mean_block_length": round(float(np.mean(block_lengths)), 2),
        "median_block_length": round(float(np.median(block_lengths)), 2),
        "max_block_length": int(np.max(block_lengths)),
        "row_position_cv_balanced_accuracy": round(pos_cv_acc, 6),
    }


def row_order_leakage_analysis(
    feature_name: str | None,
    dataset_path: str | Path,
    config: DatasetConfig | None = None,
    dataset_frame: pd.DataFrame | None = None,
    valid_numeric_features: list[str] | None = None,
    step: Any | None = None,
) -> dict[str, Any]:
    """Detect contiguous class-block / capture-window ordering leakage from row order."""
    dataset_feature_name = "__dataset__"
    try:
        cfg, df, _ = resolve_tool_inputs(
            dataset_path, config, dataset_frame, valid_numeric_features
        )
        metrics = get_or_cache(
            df,
            f"row_order_leakage_analysis::{cfg.label_column}",
            lambda: _compute_row_order_metrics(
                df,
                label_column=cfg.label_column,
                normal_labels=cfg.normal_labels,
                attack_labels=cfg.attack_labels,
                attack_label_mode=cfg.attack_label_mode,
            ),
        )
        pos_acc = float(metrics.get("row_position_cv_balanced_accuracy", 0.5))
        runs_z = float(metrics.get("runs_z_score", 0.0))
        mean_block = float(metrics.get("mean_block_length", 1.0))

        signals: list[str] = []
        if metrics.get("single_class"):
            signals.append("single_class_partition")
        elif pos_acc >= 0.85 or (runs_z <= -10.0 and mean_block >= 20.0):
            signals.append("severe_row_order_clustering")
        elif pos_acc >= 0.65 or runs_z <= -3.0:
            signals.append("moderate_row_order_clustering")
        elif pos_acc < 0.55 and abs(runs_z) < 2.0:
            signals.append("random_row_order")

        return build_success_result(
            tool_name="row_order_leakage_analysis",
            feature_name=dataset_feature_name,
            value=pos_acc,
            signals=signals,
            metrics=metrics,
            support=build_support(df, cfg.label_column),
            step=step,
            meta={
                "dataset_path": str(dataset_path),
                "label_column": cfg.label_column,
            },
        )
    except InvalidDatasetConfigError as exc:
        return build_error_result(
            tool_name="row_order_leakage_analysis",
            feature_name=dataset_feature_name,
            error_code="INVALID_CONFIG",
            error_message=str(exc),
            step=step,
        )
    except MissingLabelColumnError as exc:
        return build_error_result(
            tool_name="row_order_leakage_analysis",
            feature_name=dataset_feature_name,
            error_code="MISSING_LABEL_COLUMN",
            error_message=str(exc),
            step=step,
        )
    except DatasetValidationError as exc:
        return build_error_result(
            tool_name="row_order_leakage_analysis",
            feature_name=dataset_feature_name,
            error_code="DATASET_VALIDATION_ERROR",
            error_message=str(exc),
            step=step,
        )
    except Exception as exc:  # noqa: BLE001
        return build_error_result(
            tool_name="row_order_leakage_analysis",
            feature_name=dataset_feature_name,
            error_code="RUNTIME_ERROR",
            error_message=str(exc),
            step=step,
        )
