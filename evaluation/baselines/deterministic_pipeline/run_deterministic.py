"""Baseline E3b — Fixed Deterministic Tool Pipeline (Rubric Baseline C).

Runs ATLAS's exact deterministic tool suite (`atlas.tools.registry.run_tool` +
`atlas.tools.contracts.normalize_legacy_tool_result`) and data loader
(`atlas.tools.common.resolve_tool_inputs`) in a fixed, non-adaptive sweep using
pre-registered thresholds from `thresholds.json`. Zero LLM calls, zero hypothesis
generation, zero routing, and zero critic feedback.

This isolates the value of ATLAS's deterministic statistical calculations from the
value of its adaptive agentic investigation loop.

Usage (from workspace root or nids-smell-audit/):
    python evaluation/baselines/deterministic_pipeline/run_deterministic.py \\
        --dataset-id D01 \\
        --csv data/UNSW_NB15/UNSW_NB15_testing-set.csv \\
        --config-name unsw_nb15
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import subprocess
import sys
import time
import traceback
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
EVAL_ROOT = HERE.parent.parent
REPO_ROOT = EVAL_ROOT.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import numpy as np
import pandas as pd

from atlas.data_io.dataset_config import (
    DatasetConfig,
    get_dataset_config,
    infer_dataset_config,
    resolve_dataset_config,
    serialize_dataset_config,
)
from atlas.tools.common import get_or_cache, resolve_tool_inputs
from atlas.tools.contracts import normalize_legacy_tool_result
from atlas.tools.registry import is_tool_enabled, run_tool

DATASET_SCOPE_TOOLS = [
    "duplication_analysis",
    "row_order_leakage_analysis",
]

FAST_FEATURE_TOOLS = [
    "cardinality_analysis",
    "feature_summary",
    "distribution_analysis",
    "correlation",
    "wasserstein",
    "feature_relation",
    "dependency_concentration_analysis",
    "shortcut_analysis",
]

SLOW_FEATURE_TOOLS = [
    "conditional_feature_analysis",
    "neighborhood_consistency_analysis",
]


def _to_jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_to_jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [_to_jsonable(v) for v in obj.tolist()]
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        val = float(obj)
        return val if math.isfinite(val) else None
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, float):
        return obj if math.isfinite(val := obj) else None
    return obj


def _as_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _as_int(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _git_commit() -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip()
    except Exception:
        return None


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class AlertBuilder:
    def __init__(self, dataset_id: str) -> None:
        self.dataset_id = dataset_id
        self.alerts: list[dict[str, Any]] = []
        self._seen_keys: set[str] = set()

    def add(
        self,
        *,
        rule_id: str,
        smell_family: str,
        severity: str,
        scope: str,
        features: list[str],
        metric_name: str,
        metric_value: Any,
        threshold: Any,
        tool_name: str,
        tool_call_id: str | None,
        summary: str,
        evidence: dict[str, Any],
        classes: list[str] | None = None,
        tool_signals: list[str] | None = None,
        dedup_key: str | None = None,
    ) -> None:
        key = dedup_key or f"{rule_id}::{','.join(sorted(features))}::{','.join(sorted(classes or []))}"
        if key in self._seen_keys:
            return
        self._seen_keys.add(key)
        alert_id = f"E3B-{self.dataset_id}-{len(self.alerts) + 1:04d}"
        self.alerts.append(
            {
                "alert_id": alert_id,
                "dataset_id": self.dataset_id,
                "rule_id": rule_id,
                "smell_family": smell_family,
                "severity": severity,
                "scope": scope,
                "features": features,
                "classes": classes or [],
                "metric_name": metric_name,
                "metric_value": _to_jsonable(metric_value),
                "threshold": _to_jsonable(threshold),
                "tool_name": tool_name,
                "tool_call_id": tool_call_id,
                "tool_signals": list(tool_signals or []),
                "summary": summary,
                "evidence": _to_jsonable(evidence),
            }
        )


def _run_raw_hygiene(
    csv_path: Path,
    cfg: DatasetConfig,
    th: dict[str, Any],
    alerts: AlertBuilder,
) -> dict[str, Any]:
    """Deterministic raw-CSV checks before ATLAS cleaning (NaN/Inf, empty rows, dup headers, imbalance)."""
    t0 = time.perf_counter()
    delim = cfg.delimiter or ","
    with csv_path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f, delimiter=delim)
        raw_header = next(reader, [])

    stripped_header = [c.strip() if cfg.strip_column_names else c for c in raw_header]
    header_counts = Counter(stripped_header)
    dup_headers = {col: cnt for col, cnt in header_counts.items() if cnt > 1}
    leading_space_cols = [c for c in raw_header if c != c.strip()]

    for col, cnt in sorted(dup_headers.items()):
        alerts.add(
            rule_id="RAW_DUPLICATE_COLUMN_HEADER",
            smell_family="redundant_features",
            severity="high",
            scope="dataset",
            features=[col],
            metric_name="header_occurrence_count",
            metric_value=cnt,
            threshold="> 1",
            tool_name="raw_hygiene",
            tool_call_id="raw_hygiene_0",
            summary=f"Duplicate column header {col!r} appears {cnt} times in raw CSV.",
            evidence={"column": col, "occurrences": cnt},
        )

    raw_df = pd.read_csv(csv_path, sep=delim, low_memory=False)
    n_rows = int(len(raw_df))
    if cfg.strip_column_names:
        raw_df.columns = [c.strip() if isinstance(c, str) else c for c in raw_df.columns]

    empty_rows = int(raw_df.isna().all(axis=1).sum())
    if empty_rows >= th["empty_row_count_min"]:
        alerts.add(
            rule_id="RAW_EMPTY_ROWS",
            smell_family="data_hygiene",
            severity="high",
            scope="dataset",
            features=[],
            metric_name="empty_row_count",
            metric_value=empty_rows,
            threshold=f">= {th['empty_row_count_min']}",
            tool_name="raw_hygiene",
            tool_call_id="raw_hygiene_0",
            summary=f"Raw CSV contains {empty_rows:,} completely empty (all-NaN) rows.",
            evidence={"empty_rows": empty_rows, "total_rows": n_rows},
        )

    nan_cols: dict[str, dict[str, Any]] = {}
    inf_cols: dict[str, dict[str, Any]] = {}
    for col in raw_df.columns:
        s = raw_df[col]
        nan_cnt = int(s.isna().sum())
        if nan_cnt >= th["nan_count_min"]:
            ratio = nan_cnt / max(n_rows, 1)
            nan_cols[str(col)] = {"count": nan_cnt, "ratio": ratio}
            alerts.add(
                rule_id="RAW_NAN_VALUES",
                smell_family="data_hygiene",
                severity="high" if ratio >= th["nan_ratio_high"] else "medium",
                scope="feature",
                features=[str(col)],
                metric_name="nan_count",
                metric_value=nan_cnt,
                threshold=f">= {th['nan_count_min']}",
                tool_name="raw_hygiene",
                tool_call_id="raw_hygiene_0",
                summary=f"Column {col!r} has {nan_cnt:,} NaN values ({ratio:.4%}).",
                evidence={"nan_count": nan_cnt, "nan_ratio": ratio, "total_rows": n_rows},
            )
        if pd.api.types.is_numeric_dtype(s):
            inf_cnt = int(np.isinf(s.to_numpy(dtype="float64", copy=False)).sum())
            if inf_cnt >= th["inf_count_min"]:
                ratio = inf_cnt / max(n_rows, 1)
                inf_cols[str(col)] = {"count": inf_cnt, "ratio": ratio}
                alerts.add(
                    rule_id="RAW_INF_VALUES",
                    smell_family="data_hygiene",
                    severity="high",
                    scope="feature",
                    features=[str(col)],
                    metric_name="inf_count",
                    metric_value=inf_cnt,
                    threshold=f">= {th['inf_count_min']}",
                    tool_name="raw_hygiene",
                    tool_call_id="raw_hygiene_0",
                    summary=f"Column {col!r} has {inf_cnt:,} infinite values ({ratio:.4%}).",
                    evidence={"inf_count": inf_cnt, "inf_ratio": ratio, "total_rows": n_rows},
                )

    # Class imbalance on primary label_column + auxiliary stratification columns
    imbalance_report: dict[str, Any] = {}
    label_cols_to_check = [cfg.label_column] + [
        c for c in cfg.auxiliary_stratification_columns if c != cfg.label_column
    ]
    for lcol in label_cols_to_check:
        if lcol not in raw_df.columns:
            continue
        vc = raw_df[lcol].dropna().astype(str).str.strip().value_counts()
        counts = {str(k): int(v) for k, v in vc.items()}
        if len(counts) < 2:
            imbalance_report[lcol] = {"counts": counts, "imbalance_ratio": None}
            continue
        max_lbl, max_cnt = max(counts.items(), key=lambda kv: kv[1])
        min_lbl, min_cnt = min(counts.items(), key=lambda kv: kv[1])
        ratio = max_cnt / max(min_cnt, 1)
        imbalance_report[lcol] = {
            "num_classes": len(counts),
            "counts": counts,
            "majority_class": [max_lbl, max_cnt],
            "minority_class": [min_lbl, min_cnt],
            "imbalance_ratio": ratio,
        }
        if ratio >= th["class_imbalance_ratio_min"]:
            alerts.add(
                rule_id="RAW_CLASS_IMBALANCE",
                smell_family="class_imbalance",
                severity="high" if ratio >= th["class_imbalance_ratio_high"] else "medium",
                scope="dataset",
                features=[lcol],
                classes=[max_lbl, min_lbl],
                metric_name="imbalance_ratio",
                metric_value=round(ratio, 2),
                threshold=f">= {th['class_imbalance_ratio_min']}",
                tool_name="raw_hygiene",
                tool_call_id="raw_hygiene_0",
                summary=(
                    f"Column {lcol!r} has {ratio:,.1f}:1 class imbalance "
                    f"({max_lbl!r}={max_cnt:,} vs {min_lbl!r}={min_cnt:,})."
                ),
                evidence=imbalance_report[lcol],
            )
        if n_rows >= th["minority_class_min_total_rows"]:
            for lbl, cnt in counts.items():
                if cnt < th["minority_class_count_max"]:
                    alerts.add(
                        rule_id="RAW_EXTREME_MINORITY_CLASS",
                        smell_family="class_imbalance",
                        severity="high" if cnt < 50 else "medium",
                        scope="dataset",
                        features=[lcol],
                        classes=[lbl],
                        metric_name="class_count",
                        metric_value=cnt,
                        threshold=f"< {th['minority_class_count_max']}",
                        tool_name="raw_hygiene",
                        tool_call_id="raw_hygiene_0",
                        summary=f"Rare class {lbl!r} in {lcol!r} has only {cnt} rows ({cnt / n_rows:.4%}).",
                        evidence={"label_column": lcol, "class": lbl, "count": cnt, "total_rows": n_rows},
                    )

    return {
        "duration_s": round(time.perf_counter() - t0, 3),
        "rows_raw": n_rows,
        "columns_raw": len(raw_header),
        "duplicate_headers": dup_headers,
        "columns_with_surrounding_whitespace": len(leading_space_cols),
        "empty_rows": empty_rows,
        "nan_columns": nan_cols,
        "inf_columns": inf_cols,
        "class_imbalance": imbalance_report,
    }


def _evaluate_tool_alerts(
    tool_name: str,
    call_id: str,
    feature_name: str | None,
    raw_output: dict[str, Any],
    norm_output: dict[str, Any],
    thresholds: dict[str, Any],
    alerts: AlertBuilder,
) -> None:
    if norm_output.get("status") != "ok":
        return
    obs = norm_output.get("observations") or {}
    metrics = obs.get("metrics") or {}
    signals = obs.get("signals") or []
    if isinstance(signals, dict):
        signals = [k for k, v in signals.items() if v]
    th = thresholds.get(tool_name, {})

    if tool_name == "duplication_analysis":
        dup_ratio = _as_float(metrics.get("duplicate_ratio"))
        dup_cnt = _as_int(metrics.get("duplicate_count"))
        if dup_ratio is not None and dup_ratio >= th["duplicate_ratio_min"]:
            alerts.add(
                rule_id="ATLAS_HIGH_DUPLICATION",
                smell_family="poor_data_diversity",
                severity="high" if dup_ratio >= th["duplicate_ratio_high"] else "medium",
                scope="dataset",
                features=[],
                metric_name="duplicate_ratio",
                metric_value=round(dup_ratio, 6),
                threshold=f">= {th['duplicate_ratio_min']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=f"Exact duplicate ratio is {dup_ratio:.2%} ({dup_cnt:,} duplicate rows).",
                evidence={
                    "duplicate_count": dup_cnt,
                    "duplicate_ratio": dup_ratio,
                    "duplicate_group_count": metrics.get("duplicate_group_count"),
                    "duplicate_rate_per_class": metrics.get("duplicate_rate_per_class"),
                },
            )
        conf_ratio = _as_float(metrics.get("feature_only_label_conflict_ratio"))
        conf_rows = _as_int(metrics.get("feature_only_label_conflict_rows"))
        if (
            conf_ratio is not None
            and conf_rows is not None
            and conf_ratio >= th["label_conflict_ratio_min"]
            and conf_rows >= th["label_conflict_rows_min"]
        ):
            alerts.add(
                rule_id="ATLAS_LABEL_CONFLICT_DUPLICATES",
                smell_family="wrong_labels",
                severity="high",
                scope="dataset",
                features=[],
                metric_name="feature_only_label_conflict_ratio",
                metric_value=round(conf_ratio, 6),
                threshold=f">= {th['label_conflict_ratio_min']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=(
                    f"{conf_rows:,} rows ({conf_ratio:.4%}) share identical feature vectors "
                    "with conflicting labels."
                ),
                evidence={
                    "conflict_rows": conf_rows,
                    "conflict_ratio": conf_ratio,
                    "conflict_groups": metrics.get("feature_only_label_conflict_groups"),
                },
            )

    elif tool_name == "row_order_leakage_analysis":
        z = _as_float(metrics.get("runs_z_score"))
        pos_ba = _as_float(metrics.get("row_position_cv_balanced_accuracy"))
        if (z is not None and z <= th["runs_z_score_max"]) or (
            pos_ba is not None and pos_ba >= th["row_position_cv_balanced_accuracy_min"]
        ):
            sev = (
                "high"
                if (pos_ba is not None and pos_ba >= th["row_position_cv_balanced_accuracy_high"])
                or (z is not None and z <= -50.0)
                else "medium"
            )
            alerts.add(
                rule_id="ATLAS_ROW_ORDER_LEAKAGE",
                smell_family="order_or_temporal_leakage",
                severity=sev,
                scope="dataset",
                features=[],
                metric_name="row_position_cv_balanced_accuracy",
                metric_value=pos_ba,
                threshold=(
                    f"runs_z <= {th['runs_z_score_max']} or "
                    f"pos_cv_ba >= {th['row_position_cv_balanced_accuracy_min']}"
                ),
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=(
                    f"Row-order class clustering detected (runs_z={z}, "
                    f"blocks={metrics.get('block_count')}, pos_cv_ba={pos_ba})."
                ),
                evidence={
                    "runs_count": metrics.get("runs_count"),
                    "expected_runs": metrics.get("expected_runs"),
                    "runs_z_score": z,
                    "block_count": metrics.get("block_count"),
                    "max_block_length": metrics.get("max_block_length"),
                    "row_position_cv_balanced_accuracy": pos_ba,
                },
            )

    elif tool_name == "cardinality_analysis" and feature_name:
        uniq = _as_int(metrics.get("unique_values"))
        ratio = _as_float(metrics.get("cardinality_ratio"))
        if uniq is not None and uniq <= th["constant_unique_max"]:
            alerts.add(
                rule_id="ATLAS_CONSTANT_FEATURE",
                smell_family="poor_data_diversity",
                severity="medium",
                scope="feature",
                features=[feature_name],
                metric_name="unique_values",
                metric_value=uniq,
                threshold=f"<= {th['constant_unique_max']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=f"Feature {feature_name!r} is constant (unique_values={uniq}).",
                evidence={"unique_values": uniq, "cardinality_ratio": ratio},
            )
        elif (
            uniq is not None
            and ratio is not None
            and uniq <= th["low_cardinality_unique_max"]
            and ratio <= th["low_cardinality_ratio_max"]
        ):
            alerts.add(
                rule_id="ATLAS_LOW_CARDINALITY",
                smell_family="poor_data_diversity",
                severity="low",
                scope="feature",
                features=[feature_name],
                metric_name="unique_values",
                metric_value=uniq,
                threshold=f"<= {th['low_cardinality_unique_max']} and ratio <= {th['low_cardinality_ratio_max']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=f"Feature {feature_name!r} has very low cardinality ({uniq} unique, ratio={ratio:.6f}).",
                evidence={"unique_values": uniq, "cardinality_ratio": ratio},
            )

    elif tool_name == "distribution_analysis" and feature_name:
        dom = metrics.get("dominant_ratio") or {}
        uniq_per_cls = metrics.get("unique_values_per_class") or {}
        if isinstance(dom, dict):
            max_dom_cls = None
            max_dom_val = -1.0
            for cls_k, val in dom.items():
                fv = _as_float(val)
                if fv is not None and fv > max_dom_val:
                    max_dom_val = fv
                    max_dom_cls = str(cls_k)
            # Avoid duplicating constant-column alerts when feature has <=1 unique value overall
            total_uniqs = [(_as_int(v) or 0) for v in uniq_per_cls.values()] if isinstance(uniq_per_cls, dict) else []
            if max_dom_val >= th["dominant_ratio_min"] and (not total_uniqs or max(total_uniqs) > 1):
                alerts.add(
                    rule_id="ATLAS_DOMINANT_VALUE_COLLAPSE",
                    smell_family="traffic_collapse",
                    severity="medium",
                    scope="feature",
                    features=[feature_name],
                    classes=[max_dom_cls] if max_dom_cls is not None else [],
                    metric_name="dominant_ratio",
                    metric_value=round(max_dom_val, 6),
                    threshold=f">= {th['dominant_ratio_min']}",
                    tool_name=tool_name,
                    tool_call_id=call_id,
                    tool_signals=signals,
                    summary=f"Feature {feature_name!r} has dominant-value share {max_dom_val:.2%} in class {max_dom_cls!r}.",
                    evidence={
                        "dominant_ratio": dom,
                        "unique_values_per_class": uniq_per_cls,
                        "top_values_per_class": metrics.get("top_values_per_class"),
                    },
                )
        js = _as_float(metrics.get("js_divergence"))
        if js is not None and js >= th["js_divergence_min"]:
            alerts.add(
                rule_id="ATLAS_HIGH_JS_DIVERGENCE",
                smell_family="highly_dependent_features",
                severity="high" if js >= th["js_divergence_high"] else "medium",
                scope="feature",
                features=[feature_name],
                metric_name="js_divergence",
                metric_value=round(js, 6),
                threshold=f">= {th['js_divergence_min']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=f"Feature {feature_name!r} has high class-conditioned JS divergence ({js:.4f}).",
                evidence={
                    "js_divergence": js,
                    "support_overlap_ratio": metrics.get("support_overlap_ratio"),
                    "entropy": metrics.get("entropy"),
                },
            )

    elif tool_name == "shortcut_analysis" and feature_name:
        ba = _as_float(metrics.get("cv_balanced_accuracy"))
        dedup_ba = _as_float(metrics.get("dedup_cv_balanced_accuracy"))
        if ba is not None and ba >= th["cv_balanced_accuracy_min"]:
            alerts.add(
                rule_id="ATLAS_SINGLE_FEATURE_SHORTCUT",
                smell_family="highly_dependent_features",
                severity="high" if ba >= th["cv_balanced_accuracy_high"] else "medium",
                scope="feature",
                features=[feature_name],
                metric_name="cv_balanced_accuracy",
                metric_value=round(ba, 6),
                threshold=f">= {th['cv_balanced_accuracy_min']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=(
                    f"Single-feature stump on {feature_name!r} reaches CV balanced accuracy "
                    f"{ba:.4f} (dedup={dedup_ba})."
                ),
                evidence={
                    "cv_balanced_accuracy": ba,
                    "cv_balanced_accuracy_std": metrics.get("cv_balanced_accuracy_std"),
                    "dedup_cv_balanced_accuracy": dedup_ba,
                    "dedup_delta": metrics.get("dedup_delta"),
                    "threshold": metrics.get("threshold"),
                    "tree_depth": metrics.get("tree_depth"),
                },
            )
        if ba is not None and dedup_ba is not None and (ba - dedup_ba) >= th["dedup_drop_min"]:
            drop = ba - dedup_ba
            alerts.add(
                rule_id="ATLAS_DUPLICATE_INFLATED_SHORTCUT",
                smell_family="poor_data_diversity",
                severity="medium",
                scope="feature",
                features=[feature_name],
                metric_name="dedup_balanced_accuracy_drop",
                metric_value=round(drop, 6),
                threshold=f">= {th['dedup_drop_min']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=(
                    f"Shortcut score for {feature_name!r} drops by {drop:.4f} after deduplication "
                    f"({ba:.4f} -> {dedup_ba:.4f})."
                ),
                evidence={"cv_balanced_accuracy": ba, "dedup_cv_balanced_accuracy": dedup_ba, "drop": drop},
            )

    elif tool_name == "correlation" and feature_name:
        corr = _as_float(metrics.get("correlation"))
        if corr is not None and abs(corr) >= th["abs_correlation_min"]:
            alerts.add(
                rule_id="ATLAS_HIGH_LABEL_CORRELATION",
                smell_family="highly_dependent_features",
                severity="high" if abs(corr) >= th["abs_correlation_high"] else "medium",
                scope="feature",
                features=[feature_name],
                metric_name="correlation",
                metric_value=round(corr, 6),
                threshold=f"|r| >= {th['abs_correlation_min']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=f"Feature {feature_name!r} has Pearson correlation r={corr:.4f} with label.",
                evidence={"correlation": corr},
            )

    elif tool_name == "wasserstein" and feature_name:
        w = _as_float(metrics.get("normalized"))
        if w is not None and w >= th["normalized_distance_min"]:
            alerts.add(
                rule_id="ATLAS_HIGH_WASSERSTEIN",
                smell_family="highly_dependent_features",
                severity="high" if w >= th["normalized_distance_high"] else "medium",
                scope="feature",
                features=[feature_name],
                metric_name="normalized_wasserstein",
                metric_value=round(w, 6),
                threshold=f">= {th['normalized_distance_min']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=f"Feature {feature_name!r} has normalized Wasserstein distance {w:.4f}.",
                evidence={"normalized": w, "raw_distance": metrics.get("raw_distance")},
            )

    elif tool_name == "feature_relation" and feature_name:
        meta = raw_output.get("meta") or {}
        partner = meta.get("feature_2") or metrics.get("feature_2")
        if not partner:
            fn = str(raw_output.get("feature_name") or "")
            if "|" in fn:
                parts = [p for p in fn.split("|") if p and p != feature_name]
                partner = parts[0] if parts else None
        pair = sorted([feature_name, str(partner)]) if partner else [feature_name]
        eq_ratio = _as_float(metrics.get("row_equal_ratio"))
        pcorr = _as_float(metrics.get("correlation"))
        if eq_ratio is not None and eq_ratio >= th["row_equal_ratio_min"] and partner:
            alerts.add(
                rule_id="ATLAS_NEAR_IDENTICAL_PAIR",
                smell_family="redundant_features",
                severity="high",
                scope="feature_pair",
                features=pair,
                metric_name="row_equal_ratio",
                metric_value=round(eq_ratio, 6),
                threshold=f">= {th['row_equal_ratio_min']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=f"Features {pair[0]!r} and {pair[1]!r} are equal on {eq_ratio:.2%} of rows.",
                evidence={
                    "row_equal_ratio": eq_ratio,
                    "row_identical": metrics.get("row_identical"),
                    "correlation": pcorr,
                    "max_abs_diff": metrics.get("max_abs_diff"),
                },
                dedup_key=f"ATLAS_NEAR_IDENTICAL_PAIR::{pair[0]}::{pair[1]}",
            )
        elif pcorr is not None and abs(pcorr) >= th["abs_pair_correlation_min"] and partner:
            alerts.add(
                rule_id="ATLAS_HIGH_PAIR_CORRELATION",
                smell_family="redundant_features",
                severity="medium",
                scope="feature_pair",
                features=pair,
                metric_name="pair_correlation",
                metric_value=round(pcorr, 6),
                threshold=f"|r| >= {th['abs_pair_correlation_min']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=f"Features {pair[0]!r} and {pair[1]!r} are strongly collinear (r={pcorr:.4f}).",
                evidence={
                    "correlation": pcorr,
                    "dedup_correlation": metrics.get("dedup_correlation"),
                    "row_equal_ratio": eq_ratio,
                },
                dedup_key=f"ATLAS_HIGH_PAIR_CORRELATION::{pair[0]}::{pair[1]}",
            )

    elif tool_name == "dependency_concentration_analysis" and feature_name:
        spc = _as_int(metrics.get("strong_partner_count"))
        top3 = _as_float(metrics.get("top3_share"))
        mean_abs = _as_float(metrics.get("mean_abs_correlation"))
        if (spc is not None and spc >= th["strong_partner_count_min"]) or (
            top3 is not None
            and mean_abs is not None
            and top3 >= th["top3_share_min"]
            and mean_abs >= th["min_mean_abs_correlation"]
        ):
            alerts.add(
                rule_id="ATLAS_DEPENDENCY_CONCENTRATION",
                smell_family="redundant_features",
                severity="low",
                scope="feature",
                features=[feature_name],
                metric_name="strong_partner_count",
                metric_value=spc,
                threshold=(
                    f"strong_partners >= {th['strong_partner_count_min']} or "
                    f"(top3_share >= {th['top3_share_min']} & mean_|r| >= {th['min_mean_abs_correlation']})"
                ),
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=(
                    f"Feature {feature_name!r} sits in a tight dependency cluster "
                    f"(strong_partners={spc}, top_partner={metrics.get('top_partner')!r})."
                ),
                evidence={
                    "strong_partner_count": spc,
                    "top_partner": metrics.get("top_partner"),
                    "top_partner_correlation": metrics.get("top_partner_correlation"),
                    "top3_share": top3,
                    "mean_abs_correlation": mean_abs,
                },
            )

    elif tool_name == "conditional_feature_analysis" and feature_name:
        delta = _as_float(metrics.get("delta_balanced_accuracy"))
        if delta is not None and delta >= th["delta_balanced_accuracy_min"]:
            alerts.add(
                rule_id="ATLAS_HIGH_CONDITIONAL_LIFT",
                smell_family="highly_dependent_features",
                severity="medium",
                scope="feature",
                features=[feature_name],
                metric_name="delta_balanced_accuracy",
                metric_value=round(delta, 6),
                threshold=f">= {th['delta_balanced_accuracy_min']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=(
                    f"Feature {feature_name!r} adds +{delta:.4f} marginal balanced accuracy "
                    f"beyond {metrics.get('conditioning_features')}."
                ),
                evidence={
                    "conditioning_features": metrics.get("conditioning_features"),
                    "solo_balanced_accuracy": metrics.get("solo_balanced_accuracy"),
                    "conditioning_balanced_accuracy": metrics.get("conditioning_balanced_accuracy"),
                    "joint_balanced_accuracy": metrics.get("joint_balanced_accuracy"),
                    "delta_balanced_accuracy": delta,
                    "dedup_delta_balanced_accuracy": metrics.get("dedup_delta_balanced_accuracy"),
                },
            )

    elif tool_name == "neighborhood_consistency_analysis" and feature_name:
        inc = _as_float(metrics.get("inconsistency_rate"))
        dconf = _as_float(metrics.get("duplicate_conflict_rate"))
        if inc is not None and inc >= th["inconsistency_rate_min"]:
            alerts.add(
                rule_id="ATLAS_NEIGHBORHOOD_INCONSISTENCY",
                smell_family="wrong_labels",
                severity="medium",
                scope="feature",
                features=[feature_name],
                metric_name="inconsistency_rate",
                metric_value=round(inc, 6),
                threshold=f">= {th['inconsistency_rate_min']}",
                tool_name=tool_name,
                tool_call_id=call_id,
                tool_signals=signals,
                summary=f"Feature {feature_name!r} has high 5-NN label inconsistency ({inc:.2%}).",
                evidence={
                    "inconsistency_rate": inc,
                    "local_consistency_rate": metrics.get("local_consistency_rate"),
                    "duplicate_conflict_rate": dconf,
                },
            )


def _resolve_config(args: argparse.Namespace) -> DatasetConfig:
    if args.dataset_config:
        raw = json.loads(args.dataset_config.read_text(encoding="utf-8"))
        cleaned = {k: v for k, v in raw.items() if not k.startswith("_")}
        cfg = resolve_dataset_config(cleaned)
        assert cfg is not None
        return cfg
    if args.config_name:
        return get_dataset_config(args.config_name)
    return infer_dataset_config(args.csv)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run E3b fixed deterministic tool pipeline (no LLM).")
    parser.add_argument("--dataset-id", required=True, help="Dataset ID (e.g., D01, D02)")
    parser.add_argument("--csv", required=True, type=Path, help="Path to CSV dataset file")
    parser.add_argument("--config-name", default=None, help="Built-in DatasetConfig name (e.g., unsw_nb15, cic_ids_2017)")
    parser.add_argument("--dataset-config", type=Path, default=None, help="Optional JSON file for custom DatasetConfig")
    parser.add_argument(
        "--thresholds",
        type=Path,
        default=HERE / "thresholds.json",
        help="Path to pre-registered thresholds JSON (default: ./thresholds.json)",
    )
    parser.add_argument(
        "--mode",
        choices=["full", "fast"],
        default="full",
        help="'full' runs all enabled per-feature tools; 'fast' skips conditional & neighborhood tools",
    )
    parser.add_argument(
        "--results",
        type=Path,
        default=None,
        help="Output directory (default: evaluation/outputs/baselines/deterministic_pipeline/<dataset-id>)",
    )
    parser.add_argument(
        "--features",
        nargs="+",
        default=None,
        help="Optional subset of features (for smoke tests; omit for full non-adaptive sweep)",
    )
    parser.add_argument(
        "--max-features",
        type=int,
        default=None,
        help="Optional cap on number of features (for smoke tests; omit for full sweep)",
    )
    args = parser.parse_args()

    t_start = time.perf_counter()
    thresholds_raw = json.loads(args.thresholds.read_text(encoding="utf-8"))
    thresholds = {k: v for k, v in thresholds_raw.items() if not k.startswith("_")}
    cfg = _resolve_config(args)

    alerts = AlertBuilder(args.dataset_id)

    print(f"[*] E3b Deterministic Pipeline | dataset={args.dataset_id} | mode={args.mode}")
    print(f"[*] CSV: {args.csv} | config={cfg.dataset_name} (label={cfg.label_column!r})")

    # Stage 0: Raw CSV hygiene
    print("[*] Stage 0: Running raw CSV hygiene & class-imbalance checks...")
    raw_hygiene = _run_raw_hygiene(args.csv, cfg, thresholds["raw_hygiene"], alerts)
    print(
        f"    rows={raw_hygiene['rows_raw']:,} cols={raw_hygiene['columns_raw']} "
        f"dup_headers={len(raw_hygiene['duplicate_headers'])} "
        f"nan_cols={len(raw_hygiene['nan_columns'])} inf_cols={len(raw_hygiene['inf_columns'])} "
        f"({raw_hygiene['duration_s']:.2f}s)"
    )

    # Load dataset using ATLAS's exact resolver
    t_load = time.perf_counter()
    resolved_cfg, df, valid_features = resolve_tool_inputs(args.csv, cfg, None, None)
    load_s = round(time.perf_counter() - t_load, 3)
    print(f"[*] Resolved ATLAS frame: shape={df.shape}, valid_numeric_features={len(valid_features)} ({load_s:.2f}s)")

    if args.features:
        missing = [f for f in args.features if f not in valid_features]
        if missing:
            raise ValueError(f"Requested feature(s) not in valid_numeric_features: {missing}")
        sweep_features = list(args.features)
    else:
        sweep_features = list(valid_features)
        if args.max_features is not None:
            sweep_features = sweep_features[: args.max_features]

    feature_tools = list(FAST_FEATURE_TOOLS)
    if args.mode == "full":
        feature_tools.extend(SLOW_FEATURE_TOOLS)

    call_counter = 0
    tool_durations: dict[str, list[float]] = {}
    tool_status_counts: dict[str, dict[str, int]] = {}
    tool_runs: list[dict[str, Any]] = []

    def invoke(tool_name: str, feature_name: str | None) -> None:
        nonlocal call_counter
        call_counter += 1
        call_id = f"e3b_{args.dataset_id}_{call_counter:04d}"

        if not is_tool_enabled(tool_name):
            tool_status_counts.setdefault(tool_name, {})["disabled"] = (
                tool_status_counts.setdefault(tool_name, {}).get("disabled", 0) + 1
            )
            tool_runs.append(
                {
                    "call_id": call_id,
                    "tool_name": tool_name,
                    "feature_name": feature_name,
                    "status": "skipped",
                    "reason": "TOOL_DISABLED",
                    "duration_ms": 0.0,
                }
            )
            return

        cache_key = f"exec::{tool_name}::{json.dumps({'feature_name': feature_name}, sort_keys=True)}"
        t0 = time.perf_counter()
        try:
            raw_out = deepcopy(
                get_or_cache(
                    df,
                    cache_key,
                    lambda: run_tool(
                        tool_name=tool_name,
                        feature_name=feature_name,
                        dataset_path=args.csv,
                        config=resolved_cfg,
                        dataset_frame=df,
                        valid_numeric_features=valid_features,
                    ),
                )
            )
            norm_out = normalize_legacy_tool_result(
                call_id=call_id,
                tool_name=tool_name,
                legacy_result=raw_out,
                evidence_refs=[],
            )
            dur_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            status = str(norm_out.get("status", "unknown"))
            tool_durations.setdefault(tool_name, []).append(dur_ms)
            tool_status_counts.setdefault(tool_name, {})[status] = (
                tool_status_counts.setdefault(tool_name, {}).get(status, 0) + 1
            )
            _evaluate_tool_alerts(tool_name, call_id, feature_name, raw_out, norm_out, thresholds, alerts)
            tool_runs.append(
                {
                    "call_id": call_id,
                    "tool_name": tool_name,
                    "feature_name": feature_name,
                    "status": status,
                    "duration_ms": dur_ms,
                    "observations": _to_jsonable(norm_out.get("observations")),
                }
            )
        except Exception as exc:
            dur_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            tool_durations.setdefault(tool_name, []).append(dur_ms)
            tool_status_counts.setdefault(tool_name, {})["error"] = (
                tool_status_counts.setdefault(tool_name, {}).get("error", 0) + 1
            )
            print(f"  [!] {tool_name}({feature_name!r}) ERROR: {exc}", file=sys.stderr)
            tool_runs.append(
                {
                    "call_id": call_id,
                    "tool_name": tool_name,
                    "feature_name": feature_name,
                    "status": "error",
                    "duration_ms": dur_ms,
                    "error": repr(exc),
                    "traceback": traceback.format_exc(),
                }
            )

    # Stage 1: Dataset-scope tools
    print(f"[*] Stage 1: Running {len(DATASET_SCOPE_TOOLS)} dataset-scope ATLAS tools...")
    for tname in DATASET_SCOPE_TOOLS:
        invoke(tname, None)
    if resolved_cfg.auxiliary_stratification_columns:
        invoke("subgroup_stratified_analysis", "__auxiliary__")

    # Stage 2: Per-feature fixed sweep
    print(
        f"[*] Stage 2: Running {len(feature_tools)} tools × {len(sweep_features)} features "
        f"= {len(feature_tools) * len(sweep_features)} calls..."
    )
    for idx, feat in enumerate(sweep_features, start=1):
        for tname in feature_tools:
            invoke(tname, feat)
        if idx % 10 == 0 or idx == len(sweep_features):
            print(f"    progress: {idx}/{len(sweep_features)} features ({len(alerts.alerts)} alerts so far)")

    total_s = round(time.perf_counter() - t_start, 3)
    per_tool_timing = {
        t: {
            "calls": len(durs),
            "total_ms": round(sum(durs), 2),
            "mean_ms": round(sum(durs) / max(len(durs), 1), 2),
            "max_ms": round(max(durs), 2),
        }
        for t, durs in sorted(tool_durations.items())
    }
    severity_counts = dict(Counter(a["severity"] for a in alerts.alerts))
    rule_counts = dict(Counter(a["rule_id"] for a in alerts.alerts))

    out_dir = (
        args.results
        if args.results is not None
        else EVAL_ROOT / "outputs" / "baselines" / "deterministic_pipeline" / args.dataset_id
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    summary_payload = {
        "schema_version": "1.0",
        "baseline": "deterministic_pipeline_e3b",
        "atlas_git_commit": _git_commit(),
        "dataset_id": args.dataset_id,
        "csv_path": str(args.csv.resolve()),
        "csv_sha256": _file_sha256(args.csv),
        "dataset_config": _to_jsonable(serialize_dataset_config(resolved_cfg)),
        "thresholds_path": str(args.thresholds.resolve()),
        "thresholds": thresholds,
        "mode": args.mode,
        "is_partial_sweep": bool(args.features or args.max_features is not None),
        "features_swept": sweep_features,
        "started_at_utc": ts,
        "llm_calls": 0,
        "tokens_used": 0,
        "estimated_cost_usd": 0.0,
        "total_tool_calls": call_counter,
        "load_duration_s": load_s,
        "total_duration_s": total_s,
        "tool_status_counts": tool_status_counts,
        "per_tool_timing_ms": per_tool_timing,
        "raw_hygiene": _to_jsonable(raw_hygiene),
        "alert_summary": {
            "total_alerts": len(alerts.alerts),
            "by_severity": severity_counts,
            "by_rule": rule_counts,
        },
        "alerts": alerts.alerts,
    }

    alerts_file = out_dir / f"e3b_{args.dataset_id}_{ts}_alerts.json"
    raw_file = out_dir / f"e3b_{args.dataset_id}_{ts}_tool_runs.json"
    latest_alerts = out_dir / "latest_alerts.json"

    alerts_text = json.dumps(summary_payload, indent=2) + "\n"
    alerts_file.write_text(alerts_text, encoding="utf-8")
    latest_alerts.write_text(alerts_text, encoding="utf-8")
    raw_file.write_text(json.dumps({"tool_runs": tool_runs}, indent=2) + "\n", encoding="utf-8")

    print(
        f"\nDone in {total_s:.2f}s | tool_calls={call_counter} | alerts={len(alerts.alerts)} "
        f"(severity={severity_counts})\n  {alerts_file}\n  {raw_file}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
