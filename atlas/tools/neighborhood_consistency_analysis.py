"""Phase 3A tool: local neighborhood consistency over one numeric feature."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedShuffleSplit
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler

from atlas.data_io.dataset_config import DatasetConfig
from atlas.data_io.validation import (
    DatasetValidationError,
    InvalidDatasetConfigError,
    InvalidFeatureNameError,
    MissingLabelColumnError,
    validate_feature_name,
)
from atlas.data_io.validation import build_attack_mask
from atlas.tools.common import (
    build_error_result,
    build_success_result,
    build_support,
    get_or_cache,
    resolve_tool_inputs,
)


_ENABLE_ENV_VAR = "PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS"


def _neighborhood_analysis_enabled() -> bool:
    raw_value = os.environ.get(_ENABLE_ENV_VAR)
    if raw_value is None:
        return True
    return raw_value.strip().lower() not in {"0", "false", "no", "off"}


def _compute_neighborhood_metrics(
    df: pd.DataFrame,
    *,
    feature_names: list[str],
    label_column: str,
    normal_labels: list[str],
    attack_labels: list[str],
    attack_label_mode: str,
) -> dict[str, Any]:
    cols = [str(f) for f in feature_names]
    numeric_cols = [
        pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
        for col in cols
    ]
    mat = np.column_stack(numeric_cols)
    label_series = df[label_column]
    valid_mask = np.all(np.isfinite(mat), axis=1) & label_series.notna().to_numpy(dtype=bool)

    retained_rows = int(valid_mask.sum())
    if retained_rows < 6:
        raise DatasetValidationError(
            "Neighborhood consistency analysis requires at least 6 finite labeled rows."
        )

    x_raw = mat[valid_mask]
    y = build_attack_mask(
        label_series[valid_mask],
        normal_labels,
        attack_labels,
        attack_label_mode,
    ).astype(int)

    # Deterministic stratified subsampling on large partitions to avoid O(N^2) bottlenecks
    max_analyzed_rows = 10000
    sampled = False
    if retained_rows > 20000:
        sampled = True
        counts = np.bincount(y, minlength=2)
        if counts.min() >= 2 and len(np.unique(y)) >= 2:
            splitter = StratifiedShuffleSplit(
                n_splits=1, train_size=max_analyzed_rows, random_state=42
            )
            sample_idx, _ = next(splitter.split(x_raw, y))
        else:
            rng_sample = np.random.default_rng(42)
            sample_idx = rng_sample.choice(retained_rows, size=max_analyzed_rows, replace=False)
        x_raw = x_raw[sample_idx]
        y = y[sample_idx]

    # Deterministic permutation to break row-order bias on identical feature value ties
    rng_perm = np.random.default_rng(42)
    perm = rng_perm.permutation(len(x_raw))
    x_raw = x_raw[perm]
    y = y[perm]

    analyzed_rows = int(len(x_raw))
    neighbor_count = min(5, analyzed_rows - 1)
    if neighbor_count < 1:
        raise DatasetValidationError(
            "Neighborhood consistency analysis requires at least one neighbor per row."
        )

    # Standardize when multivariate so scales are comparable; keep 1D unchanged
    if x_raw.shape[1] > 1:
        x_knn = StandardScaler().fit_transform(x_raw)
        mode = "multivariate"
    else:
        x_knn = x_raw
        mode = "univariate"

    model = NearestNeighbors(n_neighbors=neighbor_count + 1)
    model.fit(x_knn)
    _, indices = model.kneighbors(x_knn)
    neighbor_indices = indices[:, 1:]

    agreement = (y[neighbor_indices] == y[:, None]).mean(axis=1)
    local_consistency_rate = float(np.mean(agreement))
    inconsistency_rate = float(1.0 - local_consistency_rate)

    attack_mask = y == 1
    benign_mask = y == 0
    attack_consistency_rate = float(
        np.mean(agreement[attack_mask])) if attack_mask.any() else None
    benign_consistency_rate = float(
        np.mean(agreement[benign_mask])) if benign_mask.any() else None

    boundary_instability_rate = float(
        np.mean((agreement > 0.2) & (agreement < 0.8)))

    duplicate_conflict_rows = 0
    duplicate_rows = 0
    dup_df = pd.DataFrame(x_raw, columns=[f"v{i}" for i in range(x_raw.shape[1])])
    dup_df["_label"] = y
    key_hashes = pd.util.hash_pandas_object(dup_df.iloc[:, :-1], index=False)
    dup_grouped = pd.DataFrame({"_h": key_hashes.to_numpy(), "_lbl": y}).groupby("_h", sort=False)["_lbl"].agg(["size", "nunique"])
    dup_only = dup_grouped[dup_grouped["size"] >= 2]
    if not dup_only.empty:
        duplicate_rows = int(dup_only["size"].sum())
        conflicting = dup_only[dup_only["nunique"] > 1]
        if not conflicting.empty:
            duplicate_conflict_rows = int(conflicting["size"].sum())

    duplicate_conflict_rate = float(
        duplicate_conflict_rows / analyzed_rows) if analyzed_rows else 0.0
    duplicate_cluster_rate = float(
        duplicate_rows / analyzed_rows) if analyzed_rows else 0.0

    return {
        "mode": mode,
        "feature_space_dim": int(x_raw.shape[1]),
        "features_used": cols,
        "neighbor_count": neighbor_count,
        "retained_rows": retained_rows,
        "analyzed_rows": analyzed_rows,
        "sampled": sampled,
        "coverage_ratio": float(retained_rows / len(df)) if len(df) else 0.0,
        "local_consistency_rate": local_consistency_rate,
        "inconsistency_rate": inconsistency_rate,
        "attack_consistency_rate": attack_consistency_rate,
        "benign_consistency_rate": benign_consistency_rate,
        "boundary_instability_rate": boundary_instability_rate,
        "duplicate_conflict_rate": duplicate_conflict_rate,
        "duplicate_cluster_rate": duplicate_cluster_rate,
    }


def neighborhood_consistency_analysis(
    feature_name: str,
    dataset_path: str | Path,
    config: DatasetConfig | None = None,
    dataset_frame: pd.DataFrame | None = None,
    valid_numeric_features: list[str] | None = None,
    step: Any | None = None,
    related_feature_name: str | None = None,
) -> dict[str, Any]:
    """Measure local label-topology consistency along one feature or a standardized multivariate subspace."""
    if not _neighborhood_analysis_enabled():
        return {
            "ok": True,
            "tool": "neighborhood_consistency_analysis",
            "feature_name": feature_name,
            "value": None,
            "skipped": True,
            "reason": "disabled_by_runtime_config",
            "meta": {
                "runtime_config_env_var": _ENABLE_ENV_VAR,
                "runtime_config_value": os.environ.get(_ENABLE_ENV_VAR),
            },
        }

    try:
        cfg, df, resolved_valid_features = resolve_tool_inputs(
            dataset_path, config, dataset_frame, valid_numeric_features
        )
        feature_name = validate_feature_name(
            feature_name, resolved_valid_features)

        feature_list = [feature_name]
        display_name = feature_name
        if related_feature_name is not None:
            rel_str = str(related_feature_name).strip()
            if rel_str == "__multivariate__":
                corr_matrix = get_or_cache(
                    df,
                    "feature_relation::corr_matrix",
                    lambda: df[resolved_valid_features].corr(numeric_only=True),
                )
                partners: list[tuple[float, str]] = []
                for other in resolved_valid_features:
                    if other == feature_name:
                        continue
                    v = corr_matrix.loc[feature_name, other]
                    if pd.notna(v) and np.isfinite(float(v)):
                        partners.append((abs(float(v)), other))
                partners.sort(key=lambda item: (-item[0], item[1]))
                feature_list.extend([name for _, name in partners[:4]])
                display_name = f"{feature_name}|__multivariate__"
            elif rel_str:
                partner = validate_feature_name(rel_str, resolved_valid_features)
                if partner != feature_name:
                    feature_list.append(partner)
                    display_name = f"{feature_name}|{partner}"

        cache_key = f"neighborhood_consistency_analysis::{'|'.join(feature_list)}"
        metrics = get_or_cache(
            df,
            cache_key,
            lambda: _compute_neighborhood_metrics(
                df,
                feature_names=feature_list,
                label_column=cfg.label_column,
                normal_labels=cfg.normal_labels,
                attack_labels=cfg.attack_labels,
                attack_label_mode=cfg.attack_label_mode,
            ),
        )

        inconsistency_rate = float(metrics.get("inconsistency_rate", 0.0))
        local_consistency_rate = float(
            metrics.get("local_consistency_rate", 0.0))
        duplicate_conflict_rate = float(
            metrics.get("duplicate_conflict_rate", 0.0))
        boundary_instability_rate = float(
            metrics.get("boundary_instability_rate", 0.0))

        signals: list[str] = []
        if inconsistency_rate >= 0.35:
            signals.append("high_label_neighborhood_conflict")
        elif inconsistency_rate >= 0.2:
            signals.append("moderate_label_neighborhood_conflict")
        if duplicate_conflict_rate >= 0.05:
            signals.append("duplicate_label_conflict")
        if boundary_instability_rate >= 0.25:
            signals.append("unstable_local_topology")
        if local_consistency_rate >= 0.9:
            signals.append("stable_local_topology")

        return build_success_result(
            tool_name="neighborhood_consistency_analysis",
            feature_name=display_name,
            value=inconsistency_rate,
            signals=signals,
            metrics=metrics,
            support=build_support(df, cfg.label_column),
            step=step,
            meta={
                "dataset_path": str(dataset_path),
                "label_column": cfg.label_column,
                "features_used": feature_list,
            },
        )
    except InvalidFeatureNameError as exc:
        return build_error_result(
            tool_name="neighborhood_consistency_analysis",
            feature_name=feature_name,
            error_code="INVALID_FEATURE",
            error_message=str(exc),
            step=step,
        )
    except InvalidDatasetConfigError as exc:
        return build_error_result(
            tool_name="neighborhood_consistency_analysis",
            feature_name=feature_name,
            error_code="INVALID_CONFIG",
            error_message=str(exc),
            step=step,
        )
    except MissingLabelColumnError as exc:
        return build_error_result(
            tool_name="neighborhood_consistency_analysis",
            feature_name=feature_name,
            error_code="MISSING_LABEL_COLUMN",
            error_message=str(exc),
            step=step,
        )
    except DatasetValidationError as exc:
        return build_error_result(
            tool_name="neighborhood_consistency_analysis",
            feature_name=feature_name,
            error_code="DATASET_VALIDATION_ERROR",
            error_message=str(exc),
            step=step,
        )
    except Exception as exc:  # noqa: BLE001
        return build_error_result(
            tool_name="neighborhood_consistency_analysis",
            feature_name=feature_name,
            error_code="RUNTIME_ERROR",
            error_message=str(exc),
            step=step,
        )
