"""Minimal Phase 3A tool contracts.

These helpers keep the coordination surface small while remaining JSON-friendly
for artifact persistence and CLI inspection.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any


SCHEMA_VERSION = "phase3a.tools.v1"


def _clone_json_like(value: Any) -> Any:
    try:
        return deepcopy(value)
    except Exception:
        return value


def build_tool_capability_record(
    *,
    tool_name: str,
    epistemic_role: str,
    supported_scopes: list[str],
    required_inputs: list[str],
    result_shape: str,
    boundedness_notes: str,
) -> dict[str, Any]:
    return {
        "tool_name": tool_name,
        "epistemic_role": epistemic_role,
        "supported_scopes": list(supported_scopes),
        "required_inputs": list(required_inputs),
        "result_shape": result_shape,
        "boundedness_notes": boundedness_notes,
    }


def build_tool_call_request(
    *,
    call_id: str,
    tool_name: str,
    target_scope: str,
    input_refs: dict[str, Any],
    preprocessing_profile_ref: str,
    execution_constraints: dict[str, Any],
) -> dict[str, Any]:
    return {
        "call_id": call_id,
        "tool_name": tool_name,
        "target_scope": target_scope,
        "input_refs": _clone_json_like(input_refs),
        "preprocessing_profile_ref": preprocessing_profile_ref,
        "execution_constraints": _clone_json_like(execution_constraints),
    }


def build_tool_result(
    *,
    call_id: str,
    tool_name: str,
    status: str,
    observations: dict[str, Any],
    evidence_refs: list[dict[str, Any]],
    limitations: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "call_id": call_id,
        "tool_name": tool_name,
        "status": status,
        "observations": _clone_json_like(observations),
        "evidence_refs": _clone_json_like(evidence_refs),
        "limitations": _clone_json_like(limitations),
    }


def normalize_legacy_tool_result(
    *,
    call_id: str,
    tool_name: str,
    legacy_result: dict[str, Any],
    evidence_refs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    evidence = dict(legacy_result.get("evidence") or {})
    observations: dict[str, Any] = {
        "feature_name": legacy_result.get("feature_name"),
        "value": legacy_result.get("value"),
        "signals": list(evidence.get("signals", []) or []),
        "metrics": dict(evidence.get("metrics", {}) or {}),
        "support": dict(evidence.get("support", {}) or {}),
        "provenance": dict(evidence.get("provenance", {}) or {}),
    }
    if evidence.get("feature"):
        observations["feature"] = evidence["feature"]
    if "skipped" in legacy_result:
        observations["skipped"] = bool(legacy_result.get("skipped"))
    if legacy_result.get("reason") is not None:
        observations["reason"] = legacy_result.get("reason")

    limitations: list[dict[str, Any]] = []
    if not legacy_result.get("ok", False):
        limitations.append(
            {
                "code": legacy_result.get("error_code") or "RUNTIME_ERROR",
                "message": legacy_result.get("error_message") or "Tool execution failed.",
            }
        )

    return build_tool_result(
        call_id=call_id,
        tool_name=tool_name,
        status="ok" if legacy_result.get("ok", False) else "error",
        observations=observations,
        evidence_refs=list(evidence_refs or []),
        limitations=limitations,
    )


def build_request_failure_result(
    *,
    call_id: str,
    tool_name: str,
    code: str,
    message: str,
    evidence_refs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return build_tool_result(
        call_id=call_id,
        tool_name=tool_name,
        status="error",
        observations={},
        evidence_refs=list(evidence_refs or []),
        limitations=[{"code": code, "message": message}],
    )


def extract_compact_tool_summary(
    tool_name: str,
    observations: dict[str, Any] | None,
) -> dict[str, Any]:
    """Extract a concise scalar summary of numeric metrics from tool observations.

    Keeps prompt snapshot token overhead low while providing LLM agents with
    exact quantitative grounding.
    """
    if not isinstance(observations, dict) or not observations:
        return {}

    metrics = observations.get("metrics") or {}
    support = observations.get("support") or {}
    val = observations.get("value")

    summary: dict[str, Any] = {}

    def _round(num: Any, digits: int = 4) -> Any:
        if isinstance(num, float):
            return round(num, digits)
        return num

    name = (tool_name or "").lower().replace("-", "_")

    if "shortcut" in name:
        if "cv_balanced_accuracy" in metrics:
            summary["cv_balanced_acc"] = _round(metrics["cv_balanced_accuracy"])
        elif "cv_balanced_accuracy_mean" in metrics:
            summary["cv_balanced_acc"] = _round(metrics["cv_balanced_accuracy_mean"])
        if "train_balanced_accuracy" in metrics:
            summary["train_balanced_acc"] = _round(metrics["train_balanced_accuracy"])
        if "generalization_gap" in metrics:
            summary["acc_gap"] = _round(metrics["generalization_gap"])
        if metrics.get("threshold") is not None:
            summary["threshold"] = _round(metrics["threshold"])
        if metrics.get("attack_rate") is not None:
            summary["attack_rate"] = _round(metrics["attack_rate"])
        if metrics.get("minority_support") is not None:
            summary["minority_support"] = int(metrics["minority_support"])
        if metrics.get("dedup_cv_balanced_accuracy") is not None:
            summary["dedup_cv_balanced_acc"] = _round(metrics["dedup_cv_balanced_accuracy"])
        if metrics.get("dedup_delta") is not None:
            summary["dedup_delta"] = _round(metrics["dedup_delta"])

    elif "feature_relation" in name or name == "relation_verification":
        if "correlation" in metrics:
            summary["pearson_corr"] = _round(metrics["correlation"])
        elif isinstance(val, (int, float)):
            summary["pearson_corr"] = _round(val)
        if metrics.get("row_equal_ratio") is not None:
            summary["row_equal_ratio"] = _round(metrics["row_equal_ratio"])
        if metrics.get("row_identical") is not None:
            summary["row_identical"] = bool(metrics["row_identical"])
        obs_pair = str(observations.get("feature_name") or "")
        if "|" in obs_pair:
            summary["pair"] = obs_pair
        elif "related_feature_name" in support:
            summary["partner"] = support["related_feature_name"]

    elif "distribution_analysis" in name or name == "distribution_verification":
        if metrics.get("js_divergence") is not None:
            summary["js_divergence"] = _round(metrics["js_divergence"])
        dom = metrics.get("dominant_ratio") or metrics.get("dominant_ratio_by_class")
        if isinstance(dom, dict):
            summary["dominant_ratio"] = {str(k): _round(v) for k, v in dom.items()}
        ent = metrics.get("entropy") or metrics.get("entropy_by_class")
        if isinstance(ent, dict):
            summary["entropy"] = {str(k): _round(v) for k, v in ent.items()}

    elif "cardinality" in name:
        if "unique_values" in metrics:
            summary["unique_values"] = metrics["unique_values"]
        if "cardinality_ratio" in metrics:
            summary["cardinality_ratio"] = _round(metrics["cardinality_ratio"])

    elif "duplication" in name:
        if "duplicate_ratio" in metrics:
            summary["duplicate_ratio"] = _round(metrics["duplicate_ratio"])
        if "duplicate_count" in metrics:
            summary["duplicate_rows"] = metrics["duplicate_count"]
        if isinstance(metrics.get("duplicate_count_per_class"), dict):
            summary["duplicate_count_per_class"] = {
                str(k): int(v) for k, v in metrics["duplicate_count_per_class"].items()
            }

    elif "neighborhood" in name or name == "local_consistency_verification":
        if "inconsistency_rate" in metrics:
            summary["inconsistency_rate"] = _round(metrics["inconsistency_rate"])
        if "duplicate_conflict_rate" in metrics:
            summary["duplicate_conflict_rate"] = _round(metrics["duplicate_conflict_rate"])
        if "boundary_instability_rate" in metrics:
            summary["boundary_instability_rate"] = _round(metrics["boundary_instability_rate"])

    elif "dependency_concentration" in name or name == "dependency_contextualization":
        if "concentration_index" in metrics:
            summary["concentration_index"] = _round(metrics["concentration_index"])
        if "top_partner_correlation" in metrics:
            summary["top_partner_corr"] = _round(metrics["top_partner_correlation"])
        top_partner = metrics.get("top_partner") or support.get("top_partner")
        if top_partner:
            summary["top_partner"] = top_partner
        if "top3_share" in metrics:
            summary["top3_share"] = _round(metrics["top3_share"])

    elif "wasserstein" in name or name == "distribution_distance_verification":
        if "normalized" in metrics:
            summary["norm_wasserstein"] = _round(metrics["normalized"])
        elif "normalized_distance" in metrics:
            summary["norm_wasserstein"] = _round(metrics["normalized_distance"])
        elif isinstance(val, (int, float)):
            summary["norm_wasserstein"] = _round(val)
        if "raw_distance" in metrics:
            summary["raw_distance"] = _round(metrics["raw_distance"])

    elif "label_correlation" in name or name == "label_association_verification" or name == "correlation":
        if "correlation" in metrics:
            summary["label_corr"] = _round(metrics["correlation"])
        elif isinstance(val, (int, float)):
            summary["label_corr"] = _round(val)
        if metrics.get("attack_rate") is not None:
            summary["attack_rate"] = _round(metrics["attack_rate"])
        if metrics.get("minority_support") is not None:
            summary["minority_support"] = int(metrics["minority_support"])

    elif "summary" in name or name == "structural_summary":
        if metrics.get("variance_ratio") is not None:
            summary["variance_ratio"] = _round(metrics["variance_ratio"])
        if isinstance(metrics.get("mean"), dict):
            summary["class_means"] = {
                str(cls): _round(m) for cls, m in metrics["mean"].items()
            }
        if isinstance(metrics.get("std"), dict):
            summary["class_stds"] = {
                str(cls): _round(s) for cls, s in metrics["std"].items()
            }
        if isinstance(metrics.get("unique_values"), dict):
            summary["class_unique"] = dict(metrics["unique_values"])

    # Generic fallback: if summary is empty, include top 3 numeric metrics
    if not summary and isinstance(metrics, dict):
        for k, v in list(metrics.items())[:3]:
            if isinstance(v, (int, float)):
                summary[str(k)] = _round(v)
            elif isinstance(v, dict):
                summary[str(k)] = {
                    str(ik): _round(iv)
                    for ik, iv in v.items()
                    if isinstance(iv, (int, float))
                }

    return summary
