"""Phase 3A tool: conditional/residual predictive contribution of a feature."""

from __future__ import annotations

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
    InvalidFeatureNameError,
    MissingLabelColumnError,
    build_attack_mask,
    validate_feature_name,
)
from atlas.tools.common import (
    build_error_result,
    build_success_result,
    build_support,
    get_or_cache,
    resolve_tool_inputs,
)


def _cv_balanced_acc(x: np.ndarray, y: np.ndarray, *, max_depth: int = 3) -> float:
    counts = np.bincount(y, minlength=2)
    min_class = int(counts.min())
    n_splits = 3 if min_class >= 3 else (2 if min_class >= 2 else 0)
    if n_splits < 2:
        raise DatasetValidationError(
            "Conditional feature analysis requires at least 2 samples per binary class."
        )
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
    scores: list[float] = []
    for train_idx, test_idx in skf.split(x, y):
        clf = DecisionTreeClassifier(
            max_depth=max_depth,
            class_weight="balanced",
            random_state=42,
        )
        clf.fit(x[train_idx], y[train_idx])
        preds = clf.predict(x[test_idx])
        scores.append(float(balanced_accuracy_score(y[test_idx], preds)))
    return float(np.mean(scores))


def _evaluate_conditional_block(
    x_feat: np.ndarray,
    x_cond: np.ndarray,
    y: np.ndarray,
    *,
    max_rows: int = 20000,
) -> tuple[float, float, float, float, bool]:
    n_rows = len(y)
    sampled = False
    if n_rows > max_rows:
        sampled = True
        counts = np.bincount(y, minlength=2)
        if counts.min() >= 2 and len(np.unique(y)) >= 2:
            splitter = StratifiedShuffleSplit(
                n_splits=1, train_size=max_rows, random_state=42
            )
            idx, _ = next(splitter.split(x_feat, y))
        else:
            rng = np.random.default_rng(42)
            idx = rng.choice(n_rows, size=max_rows, replace=False)
        x_feat = x_feat[idx]
        x_cond = x_cond[idx]
        y = y[idx]

    solo = _cv_balanced_acc(x_feat, y, max_depth=3)
    cond = _cv_balanced_acc(x_cond, y, max_depth=3)
    joint = _cv_balanced_acc(np.column_stack([x_feat, x_cond]), y, max_depth=3)
    delta = float(joint - cond)
    return solo, cond, joint, delta, sampled


def conditional_feature_analysis(
    feature_name: str,
    dataset_path: str | Path,
    config: DatasetConfig | None = None,
    dataset_frame: pd.DataFrame | None = None,
    valid_numeric_features: list[str] | None = None,
    step: Any | None = None,
    related_feature_name: str | None = None,
) -> dict[str, Any]:
    """Evaluate whether a feature provides marginal predictive signal beyond conditioning features."""
    try:
        cfg, df, resolved_valid_features = resolve_tool_inputs(
            dataset_path, config, dataset_frame, valid_numeric_features
        )
        feature_name = validate_feature_name(feature_name, resolved_valid_features)

        if related_feature_name is not None:
            raw_parts = [
                part.strip()
                for part in str(related_feature_name).split(",")
                if part.strip()
            ]
            conditioning_features: list[str] = []
            seen_parts: set[str] = set()
            for raw_part in raw_parts:
                validated_part = validate_feature_name(raw_part, resolved_valid_features)
                if validated_part == feature_name:
                    raise DatasetValidationError(
                        "related_feature_name must differ from feature_name for conditional analysis."
                    )
                if validated_part not in seen_parts:
                    seen_parts.add(validated_part)
                    conditioning_features.append(validated_part)
                if len(conditioning_features) >= 6:
                    break
            if not conditioning_features:
                raise DatasetValidationError(
                    "related_feature_name must specify at least one valid conditioning feature."
                )
            conditioning_features_sorted = (
                conditioning_features
                if len(conditioning_features) == 1
                else sorted(conditioning_features)
            )
            conditioning_features = conditioning_features_sorted
            display_name = f"{feature_name}|{','.join(conditioning_features)}"
        else:
            corr_matrix = get_or_cache(
                df,
                "feature_relation::corr_matrix",
                lambda: df[resolved_valid_features].corr(numeric_only=True),
            )
            candidates: list[tuple[float, str]] = []
            for other in resolved_valid_features:
                if other == feature_name:
                    continue
                val = corr_matrix.loc[feature_name, other]
                if pd.notna(val) and np.isfinite(float(val)):
                    candidates.append((abs(float(val)), other))
            candidates.sort(key=lambda item: (-item[0], item[1]))
            conditioning_features = [name for _, name in candidates[:3]]
            if not conditioning_features:
                conditioning_features = [
                    f for f in resolved_valid_features if f != feature_name
                ][:3]
            if not conditioning_features:
                return build_error_result(
                    tool_name="conditional_feature_analysis",
                    feature_name=feature_name,
                    error_code="INSUFFICIENT_CONDITIONING_FEATURES",
                    error_message="No valid conditioning features available.",
                    step=step,
                )
            display_name = feature_name

        cache_key = (
            f"conditional_feature_analysis::{feature_name}::"
            f"{'|'.join(conditioning_features)}"
        )

        def _compute() -> dict[str, Any]:
            feat_vec = pd.to_numeric(df[feature_name], errors="coerce").to_numpy(dtype=float)
            cond_cols = [
                pd.to_numeric(df[c], errors="coerce").to_numpy(dtype=float)
                for c in conditioning_features
            ]
            cond_mat = np.column_stack(cond_cols)
            label_series = df[cfg.label_column]
            valid_mask = (
                np.isfinite(feat_vec)
                & np.all(np.isfinite(cond_mat), axis=1)
                & label_series.notna().to_numpy(dtype=bool)
            )
            retained = int(valid_mask.sum())
            if retained < 6:
                raise DatasetValidationError(
                    "Conditional feature analysis requires at least 6 finite labeled rows."
                )

            y = build_attack_mask(
                label_series[valid_mask],
                cfg.normal_labels,
                cfg.attack_labels,
                cfg.attack_label_mode,
            ).astype(int)
            if len(np.unique(y)) < 2:
                raise DatasetValidationError(
                    "Conditional feature analysis requires both benign and attack classes."
                )

            x_feat = feat_vec[valid_mask].reshape(-1, 1)
            x_cond = cond_mat[valid_mask]

            solo, cond_acc, joint, delta, sampled = _evaluate_conditional_block(
                x_feat, x_cond, y
            )

            out: dict[str, Any] = {
                "target_feature": feature_name,
                "conditioning_features": list(conditioning_features),
                "conditioning_count": len(conditioning_features),
                "direction": f"{feature_name} | {','.join(conditioning_features)}",
                "retained_rows": retained,
                "sampled": sampled,
                "solo_balanced_accuracy": round(solo, 6),
                "conditioning_balanced_accuracy": round(cond_acc, 6),
                "joint_balanced_accuracy": round(joint, 6),
                "delta_balanced_accuracy": round(delta, 6),
            }

            dup_mask = get_or_cache(
                df, "duplication_analysis::mask", lambda: df.duplicated()
            )
            if bool(dup_mask.any()):
                dedup_valid = valid_mask & (~dup_mask.to_numpy(dtype=bool))
                if int(dedup_valid.sum()) >= 6:
                    y_dedup = build_attack_mask(
                        label_series[dedup_valid],
                        cfg.normal_labels,
                        cfg.attack_labels,
                        cfg.attack_label_mode,
                    ).astype(int)
                    counts_d = np.bincount(y_dedup, minlength=2)
                    if len(np.unique(y_dedup)) >= 2 and int(counts_d.min()) >= 2:
                        d_solo, d_cond, d_joint, d_delta, _ = _evaluate_conditional_block(
                            feat_vec[dedup_valid].reshape(-1, 1),
                            cond_mat[dedup_valid],
                            y_dedup,
                        )
                        out["dedup_solo_balanced_accuracy"] = round(d_solo, 6)
                        out["dedup_conditioning_balanced_accuracy"] = round(d_cond, 6)
                        out["dedup_joint_balanced_accuracy"] = round(d_joint, 6)
                        out["dedup_delta_balanced_accuracy"] = round(d_delta, 6)

            return out

        metrics = get_or_cache(df, cache_key, _compute)
        solo_acc = float(metrics["solo_balanced_accuracy"])
        delta_acc = float(metrics["delta_balanced_accuracy"])

        signals: list[str] = []
        if solo_acc >= 0.65 and delta_acc < 0.01:
            signals.append("redundant_conditional_signal")
        elif delta_acc >= 0.03:
            signals.append("independent_conditional_signal")
        elif delta_acc >= 0.01:
            signals.append("weak_marginal_gain")
        else:
            signals.append("negligible_marginal_gain")

        return build_success_result(
            tool_name="conditional_feature_analysis",
            feature_name=display_name,
            value=delta_acc,
            signals=signals,
            metrics=metrics,
            support=build_support(df, cfg.label_column),
            step=step,
            meta={
                "dataset_path": str(dataset_path),
                "label_column": cfg.label_column,
                "conditioning_features": conditioning_features,
            },
        )
    except InvalidFeatureNameError as exc:
        return build_error_result(
            tool_name="conditional_feature_analysis",
            feature_name=feature_name,
            error_code="INVALID_FEATURE",
            error_message=str(exc),
            step=step,
        )
    except InvalidDatasetConfigError as exc:
        return build_error_result(
            tool_name="conditional_feature_analysis",
            feature_name=feature_name,
            error_code="INVALID_CONFIG",
            error_message=str(exc),
            step=step,
        )
    except MissingLabelColumnError as exc:
        return build_error_result(
            tool_name="conditional_feature_analysis",
            feature_name=feature_name,
            error_code="MISSING_LABEL_COLUMN",
            error_message=str(exc),
            step=step,
        )
    except DatasetValidationError as exc:
        return build_error_result(
            tool_name="conditional_feature_analysis",
            feature_name=feature_name,
            error_code="DATASET_VALIDATION_ERROR",
            error_message=str(exc),
            step=step,
        )
    except Exception as exc:  # noqa: BLE001
        return build_error_result(
            tool_name="conditional_feature_analysis",
            feature_name=feature_name,
            error_code="RUNTIME_ERROR",
            error_message=str(exc),
            step=step,
        )
