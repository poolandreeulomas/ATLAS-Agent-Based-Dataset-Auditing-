"""Phase 3A tool: per-value / auxiliary subgroup stratification and within-stratum separation."""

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


def _decode_stratum_label(raw_val: Any, inv_cb: dict[Any, str]) -> str:
    if isinstance(raw_val, (np.integer, int)):
        key = int(raw_val)
        if key in inv_cb:
            return f"{inv_cb[key]} (code={key})"
        if str(key) in inv_cb:
            return f"{inv_cb[str(key)]} (code={key})"
        return str(key)
    if isinstance(raw_val, (np.floating, float)):
        if np.isfinite(raw_val) and float(raw_val).is_integer():
            key = int(raw_val)
            if key in inv_cb:
                return f"{inv_cb[key]} (code={key})"
            if str(key) in inv_cb:
                return f"{inv_cb[str(key)]} (code={key})"
            return str(key)
        return str(round(float(raw_val), 4)) if np.isfinite(raw_val) else str(raw_val)
    return str(raw_val)


def _within_stratum_stump_acc(x: np.ndarray, y: np.ndarray) -> float | None:
    if len(y) < 10 or len(np.unique(y)) < 2:
        return None
    if len(y) > 15000:
        counts = np.bincount(y, minlength=2)
        if counts.min() >= 2:
            splitter = StratifiedShuffleSplit(n_splits=1, train_size=15000, random_state=42)
            idx, _ = next(splitter.split(x, y))
            x = x[idx]
            y = y[idx]
    counts = np.bincount(y, minlength=2)
    min_cls = int(counts.min())
    n_splits = 3 if min_cls >= 3 else (2 if min_cls >= 2 else 0)
    if n_splits < 2:
        return None
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
    scores: list[float] = []
    for tr, te in skf.split(x, y):
        clf = DecisionTreeClassifier(max_depth=1, class_weight="balanced", random_state=42)
        clf.fit(x[tr], y[tr])
        scores.append(float(balanced_accuracy_score(y[te], clf.predict(x[te]))))
    return round(float(np.mean(scores)), 4) if scores else None


def subgroup_stratified_analysis(
    feature_name: str | None,
    dataset_path: str | Path,
    config: DatasetConfig | None = None,
    dataset_frame: pd.DataFrame | None = None,
    valid_numeric_features: list[str] | None = None,
    step: Any | None = None,
    related_feature_name: str | None = None,
) -> dict[str, Any]:
    """Inspect per-value or auxiliary-category class rates, supports, and optional within-stratum partner leverage."""
    req_feat = str(feature_name or "").strip() or "__auxiliary__"
    try:
        cfg, df, resolved_valid_features = resolve_tool_inputs(
            dataset_path, config, dataset_frame, valid_numeric_features
        )
        aux_cols = (
            dict(df.attrs.get("auxiliary_columns") or {})
            if hasattr(df, "attrs") and isinstance(df.attrs, dict)
            else {}
        )
        inv_codebooks = (
            dict(df.attrs.get("categorical_inverse_codebooks") or {})
            if hasattr(df, "attrs") and isinstance(df.attrs, dict)
            else {}
        )

        use_aux = req_feat == "__auxiliary__"
        if use_aux:
            if not aux_cols:
                return build_error_result(
                    tool_name="subgroup_stratified_analysis",
                    feature_name=req_feat,
                    error_code="DATASET_VALIDATION_ERROR",
                    error_message="No auxiliary stratification columns (e.g. attack_cat) are available on this partition.",
                    step=step,
                )
            aux_name = next(iter(aux_cols.keys()))
            stratum_series = pd.Series(aux_cols[aux_name], index=df.index)
            inv_cb: dict[Any, str] = {}
            stratum_label = aux_name
        else:
            req_feat = validate_feature_name(req_feat, resolved_valid_features)
            stratum_series = df[req_feat]
            inv_cb = dict(inv_codebooks.get(req_feat) or {})
            stratum_label = req_feat

        partner_feat: str | None = None
        if related_feature_name is not None:
            partner_feat = validate_feature_name(related_feature_name, resolved_valid_features)
            if not use_aux and partner_feat == req_feat:
                raise DatasetValidationError(
                    "related_feature_name must differ from feature_name for subgroup stratification."
                )

        display_name = f"{stratum_label}|{partner_feat}" if partner_feat else stratum_label
        cache_key = f"subgroup_stratified_analysis::{stratum_label}::{partner_feat or ''}"

        def _compute() -> dict[str, Any]:
            label_series = df[cfg.label_column]
            valid_mask = stratum_series.notna().to_numpy(dtype=bool) & label_series.notna().to_numpy(dtype=bool)
            if int(valid_mask.sum()) < 6:
                raise DatasetValidationError(
                    "Subgroup stratified analysis requires at least 6 valid labeled rows."
                )

            y_all = build_attack_mask(
                label_series,
                cfg.normal_labels,
                cfg.attack_labels,
                cfg.attack_label_mode,
            ).astype(int)

            # Quantile-bin if continuous numeric with > 20 unique values and not decoded categorical
            s_valid = stratum_series.iloc[valid_mask] if hasattr(stratum_series, "iloc") else stratum_series[valid_mask]
            if not use_aux and not inv_cb and pd.api.types.is_numeric_dtype(s_valid) and int(s_valid.nunique(dropna=True)) > 20:
                discretization_mode = "quantile_bins"
                try:
                    binned = pd.qcut(pd.to_numeric(stratum_series, errors="coerce"), q=8, duplicates="drop")
                    group_keys = binned.astype(str)
                except Exception:
                    group_keys = stratum_series.astype(str)
            else:
                discretization_mode = "exact_values"
                group_keys = stratum_series

            top_keys = group_keys[valid_mask].value_counts(dropna=True).head(8)
            subgroups: list[dict[str, Any]] = []
            rates: list[float] = []

            partner_vals = (
                pd.to_numeric(df[partner_feat], errors="coerce").to_numpy(dtype=float)
                if partner_feat is not None
                else None
            )

            # Auxiliary category dominant value inside each stratum when stratifying a non-aux feature
            first_aux_arr = (
                np.asarray(next(iter(aux_cols.values())))
                if (not use_aux and aux_cols)
                else None
            )

            gk_arr = group_keys.to_numpy()
            for rank_idx, (raw_key, total_cnt) in enumerate(top_keys.items()):
                mask = valid_mask & (gk_arr == raw_key)
                cnt = int(mask.sum())
                if cnt == 0:
                    continue
                y_sub = y_all[mask]
                atk_n = int(np.sum(y_sub == 1))
                ben_n = int(np.sum(y_sub == 0))
                atk_rate = round(float(atk_n / cnt), 4)
                rates.append(atk_rate)

                decoded = (
                    str(raw_key)
                    if discretization_mode == "quantile_bins"
                    else _decode_stratum_label(raw_key, inv_cb)
                )
                entry: dict[str, Any] = {
                    "value": decoded,
                    "n": cnt,
                    "benign_n": ben_n,
                    "attack_n": atk_n,
                    "attack_rate": atk_rate,
                }
                if first_aux_arr is not None and len(first_aux_arr) == len(df):
                    aux_top = pd.Series(first_aux_arr[mask]).value_counts().head(2)
                    entry["top_aux"] = {
                        str(k): int(v) for k, v in aux_top.items()
                    }
                if partner_vals is not None and rank_idx < 3 and cnt >= 20:
                    p_mask = mask & np.isfinite(partner_vals)
                    if int(p_mask.sum()) >= 10:
                        acc = _within_stratum_stump_acc(
                            partner_vals[p_mask].reshape(-1, 1), y_all[p_mask]
                        )
                        if acc is not None:
                            entry["within_stratum_partner_cv_acc"] = acc
                subgroups.append(entry)

            top_exact_values: list[dict[str, Any]] = []
            if discretization_mode == "quantile_bins":
                raw_arr = stratum_series.to_numpy()
                exact_counts = s_valid.value_counts(dropna=True).head(6)
                for e_idx, (raw_val, raw_cnt) in enumerate(exact_counts.items()):
                    cnt_i = int(raw_cnt)
                    if cnt_i < 20:
                        continue
                    emask = valid_mask & (raw_arr == raw_val)
                    ey_sub = y_all[emask]
                    e_atk_n = int(np.sum(ey_sub == 1))
                    e_ben_n = int(np.sum(ey_sub == 0))
                    e_entry: dict[str, Any] = {
                        "value": _decode_stratum_label(raw_val, inv_cb),
                        "n": cnt_i,
                        "benign_n": e_ben_n,
                        "attack_n": e_atk_n,
                        "attack_rate": round(float(e_atk_n / cnt_i), 4),
                    }
                    if partner_vals is not None and e_idx < 3:
                        ep_mask = emask & np.isfinite(partner_vals)
                        if int(ep_mask.sum()) >= 10:
                            e_acc = _within_stratum_stump_acc(
                                partner_vals[ep_mask].reshape(-1, 1), y_all[ep_mask]
                            )
                            if e_acc is not None:
                                e_entry["within_stratum_partner_cv_acc"] = e_acc
                    top_exact_values.append(e_entry)

            spread = round(float(max(rates) - min(rates)), 4) if len(rates) >= 2 else 0.0
            n_unique_total = int(s_valid.nunique(dropna=True))
            out_metrics: dict[str, Any] = {
                "stratum_feature": stratum_label,
                "partner_feature": partner_feat,
                "discretization_mode": discretization_mode,
                "unique_strata_count": n_unique_total,
                "top_subgroups_count": len(subgroups),
                "subgroups": subgroups,
                "max_attack_rate": max(rates) if rates else 0.0,
                "min_attack_rate": min(rates) if rates else 0.0,
                "rate_spread": spread,
            }
            if top_exact_values:
                out_metrics["top_exact_values"] = top_exact_values
            return out_metrics

        metrics = get_or_cache(df, cache_key, _compute)
        spread = float(metrics.get("rate_spread", 0.0))
        subgroups = list(metrics.get("subgroups") or [])

        signals: list[str] = []
        if spread >= 0.4:
            signals.append("strong_subgroup_rate_separation")
        elif spread >= 0.15:
            signals.append("moderate_subgroup_rate_variation")
        if any(
            s.get("n", 0) >= 50 and (s.get("attack_rate", 0.5) >= 0.95 or s.get("attack_rate", 0.5) <= 0.05)
            for s in subgroups
        ):
            signals.append("pure_high_support_stratum")
        if partner_feat is not None and any(
            isinstance(s.get("within_stratum_partner_cv_acc"), float)
            and s["within_stratum_partner_cv_acc"] >= 0.8
            for s in subgroups
        ):
            signals.append("within_stratum_partner_predictive")

        return build_success_result(
            tool_name="subgroup_stratified_analysis",
            feature_name=display_name,
            value=spread,
            signals=signals,
            metrics=metrics,
            support=build_support(df, cfg.label_column),
            step=step,
            meta={
                "dataset_path": str(dataset_path),
                "label_column": cfg.label_column,
                "stratum_feature": stratum_label,
                "partner_feature": partner_feat,
            },
        )
    except InvalidFeatureNameError as exc:
        return build_error_result(
            tool_name="subgroup_stratified_analysis",
            feature_name=req_feat,
            error_code="INVALID_FEATURE",
            error_message=str(exc),
            step=step,
        )
    except InvalidDatasetConfigError as exc:
        return build_error_result(
            tool_name="subgroup_stratified_analysis",
            feature_name=req_feat,
            error_code="INVALID_CONFIG",
            error_message=str(exc),
            step=step,
        )
    except MissingLabelColumnError as exc:
        return build_error_result(
            tool_name="subgroup_stratified_analysis",
            feature_name=req_feat,
            error_code="MISSING_LABEL_COLUMN",
            error_message=str(exc),
            step=step,
        )
    except DatasetValidationError as exc:
        return build_error_result(
            tool_name="subgroup_stratified_analysis",
            feature_name=req_feat,
            error_code="DATASET_VALIDATION_ERROR",
            error_message=str(exc),
            step=step,
        )
    except Exception as exc:  # noqa: BLE001
        return build_error_result(
            tool_name="subgroup_stratified_analysis",
            feature_name=req_feat,
            error_code="RUNTIME_ERROR",
            error_message=str(exc),
            step=step,
        )
