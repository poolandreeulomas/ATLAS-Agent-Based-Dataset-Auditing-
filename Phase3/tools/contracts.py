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
    is_skipped = bool(legacy_result.get("skipped", False))
    if not legacy_result.get("ok", False):
        limitations.append(
            {
                "code": legacy_result.get("error_code") or "RUNTIME_ERROR",
                "message": legacy_result.get("error_message") or "Tool execution failed.",
            }
        )
    elif is_skipped:
        limitations.append(
            {
                "code": "TOOL_DISABLED",
                "message": str(legacy_result.get("reason") or "Tool was skipped by runtime configuration."),
            }
        )

    resolved_status = "skipped" if (legacy_result.get("ok", False) and is_skipped) else (
        "ok" if legacy_result.get("ok", False) else "error"
    )

    return build_tool_result(
        call_id=call_id,
        tool_name=tool_name,
        status=resolved_status,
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
        if metrics.get("dedup_correlation") is not None:
            summary["dedup_corr"] = _round(metrics["dedup_correlation"])
        if isinstance(metrics.get("per_class_correlation"), dict) and metrics["per_class_correlation"]:
            summary["per_class_corr"] = {
                str(k): _round(v, 3) for k, v in list(metrics["per_class_correlation"].items())[:4]
            }
        obs_pair = str(observations.get("feature_name") or "")
        if "|" in obs_pair:
            summary["pair"] = obs_pair
        elif "related_feature_name" in support:
            summary["partner"] = support["related_feature_name"]

    elif "distribution_analysis" in name or name == "distribution_verification":
        if metrics.get("js_divergence") is not None:
            summary["js_divergence"] = _round(metrics["js_divergence"])
        disjoint_cnt = metrics.get("disjoint_class_pair_count")
        total_cnt = metrics.get("total_class_pair_count")
        if isinstance(disjoint_cnt, int) and isinstance(total_cnt, int) and total_cnt > 0:
            summary["disjoint_pairs"] = f"{disjoint_cnt}/{total_cnt}"
            if disjoint_cnt == total_cnt:
                summary["all_pairs_disjoint"] = True
            elif disjoint_cnt > 0 or metrics.get("js_divergence_saturated"):
                summary["any_disjoint_pair"] = True
        elif metrics.get("js_divergence_saturated"):
            summary["any_disjoint_pair"] = True
        if metrics.get("support_overlap_ratio") is not None:
            summary["mean_pair_overlap"] = _round(metrics["support_overlap_ratio"])
        dom = metrics.get("dominant_ratio") or metrics.get("dominant_ratio_by_class")
        if isinstance(dom, dict):
            summary["dominant_ratio"] = {str(k): _round(v) for k, v in dom.items()}
        ent = metrics.get("entropy") or metrics.get("entropy_by_class")
        if isinstance(ent, dict):
            summary["entropy"] = {str(k): _round(v) for k, v in ent.items()}
        top_vals = metrics.get("top_values_per_class")
        if isinstance(top_vals, dict):
            compact_tops: dict[str, str] = {}
            for cls_name, entries in top_vals.items():
                if isinstance(entries, list) and entries:
                    parts = [
                        f"{e.get('value')}({round(float(e.get('share', 0))*100, 1)}%)"
                        for e in entries[:2]
                        if isinstance(e, dict)
                    ]
                    if parts:
                        compact_tops[str(cls_name)] = ", ".join(parts)
            if compact_tops:
                summary["top_values"] = compact_tops
        n_per_cls = metrics.get("n_samples_per_class")
        if isinstance(n_per_cls, dict) and n_per_cls:
            summary["n_per_class"] = {str(k): int(v) for k, v in n_per_cls.items()}

    elif "cardinality" in name:
        if "unique_values" in metrics:
            summary["unique_values"] = metrics["unique_values"]
        if "cardinality_ratio" in metrics:
            summary["cardinality_ratio"] = _round(metrics["cardinality_ratio"])

    elif "duplication" in name:
        summary["match_scope"] = "exact_full_row_plus_feature_only_conflicts"
        if "duplicate_ratio" in metrics:
            summary["duplicate_ratio"] = _round(metrics["duplicate_ratio"])
        if "duplicate_count" in metrics:
            summary["duplicate_rows"] = metrics["duplicate_count"]
        if metrics.get("duplicate_group_count") is not None:
            summary["dup_groups"] = int(metrics["duplicate_group_count"])
        if metrics.get("max_group_size") is not None:
            summary["max_group"] = int(metrics["max_group_size"])
        if metrics.get("feature_only_label_conflict_rows") is not None:
            summary["label_conflict_rows"] = int(metrics["feature_only_label_conflict_rows"])
        if metrics.get("feature_only_label_conflict_groups") is not None:
            summary["conflict_groups"] = int(metrics["feature_only_label_conflict_groups"])
        if isinstance(metrics.get("top_duplicate_groups"), list) and metrics["top_duplicate_groups"]:
            top_g = metrics["top_duplicate_groups"][0]
            summary["top_dup_group"] = f"n={top_g.get('count')} lbl={top_g.get('label')}"
        if isinstance(metrics.get("top_conflict_groups"), list) and metrics["top_conflict_groups"]:
            top_c = metrics["top_conflict_groups"][0]
            summary["top_conflict_group"] = f"n={top_c.get('rows')} lbls={top_c.get('label_counts')}"
        if isinstance(metrics.get("duplicate_rate_per_class"), dict) and metrics["duplicate_rate_per_class"]:
            summary["dup_rate_per_class"] = {
                str(k): _round(v, 4) for k, v in list(metrics["duplicate_rate_per_class"].items())[:5]
            }
        elif isinstance(metrics.get("duplicate_count_per_class"), dict):
            summary["duplicate_count_per_class"] = {
                str(k): int(v) for k, v in metrics["duplicate_count_per_class"].items()
            }

    elif "conditional" in name:
        target_feat = metrics.get("target_feature")
        if not target_feat:
            raw_fn = str(observations.get("feature_name") or "")
            if "|" in raw_fn:
                target_feat = raw_fn.split("|", 1)[0]
        if target_feat:
            summary["target"] = str(target_feat)
        if metrics.get("solo_balanced_accuracy") is not None:
            summary["solo_acc"] = _round(metrics["solo_balanced_accuracy"])
        if metrics.get("conditioning_balanced_accuracy") is not None:
            summary["cond_acc"] = _round(metrics["conditioning_balanced_accuracy"])
        if metrics.get("joint_balanced_accuracy") is not None:
            summary["joint_acc"] = _round(metrics["joint_balanced_accuracy"])
        if metrics.get("delta_balanced_accuracy") is not None:
            summary["delta_acc"] = _round(metrics["delta_balanced_accuracy"])
        if metrics.get("dedup_delta_balanced_accuracy") is not None:
            summary["dedup_delta_acc"] = _round(metrics["dedup_delta_balanced_accuracy"])
        if isinstance(metrics.get("conditioning_features"), list):
            summary["cond_on"] = ",".join(str(x) for x in metrics["conditioning_features"][:5])

    elif "subgroup" in name:
        if metrics.get("rate_spread") is not None:
            summary["rate_spread"] = _round(metrics["rate_spread"])
        if metrics.get("unique_strata_count") is not None:
            summary["unique_strata"] = int(metrics["unique_strata_count"])
        subgroups = metrics.get("subgroups") or []
        if isinstance(subgroups, list) and subgroups:
            compact_subs = [
                f"{s.get('value')}:n={s.get('n')},atk={round(float(s.get('attack_rate', 0))*100, 1)}%"
                for s in subgroups[:3]
                if isinstance(s, dict)
            ]
            if compact_subs:
                summary["top_strata"] = " | ".join(compact_subs)
            partner_accs = [
                f"{s.get('value')}={s.get('within_stratum_partner_cv_acc')}"
                for s in subgroups[:3]
                if isinstance(s, dict) and s.get("within_stratum_partner_cv_acc") is not None
            ]
            if partner_accs:
                summary["within_stratum_acc"] = ", ".join(partner_accs)
        top_exact = metrics.get("top_exact_values") or []
        if isinstance(top_exact, list) and top_exact:
            exact_strs = [
                f"{e.get('value')}:n={e.get('n')},atk={round(float(e.get('attack_rate', 0))*100, 1)}%"
                for e in top_exact[:4]
                if isinstance(e, dict)
            ]
            if exact_strs:
                summary["top_exact"] = " | ".join(exact_strs)

    elif "row_order" in name or name == "order_structure_verification":
        if metrics.get("row_position_cv_balanced_accuracy") is not None:
            summary["pos_cv_acc"] = _round(metrics["row_position_cv_balanced_accuracy"])
        if metrics.get("runs_z_score") is not None:
            summary["runs_z"] = _round(metrics["runs_z_score"], 2)
        if metrics.get("runs_count") is not None:
            summary["runs"] = int(metrics["runs_count"])
        if metrics.get("mean_block_length") is not None:
            summary["mean_block"] = _round(metrics["mean_block_length"], 1)
        if metrics.get("max_block_length") is not None:
            summary["max_block"] = int(metrics["max_block_length"])

    elif "neighborhood" in name or name == "local_consistency_verification":
        if "inconsistency_rate" in metrics:
            summary["inconsistency_rate"] = _round(metrics["inconsistency_rate"])
        if "duplicate_conflict_rate" in metrics:
            summary["duplicate_conflict_rate"] = _round(metrics["duplicate_conflict_rate"])
        if "boundary_instability_rate" in metrics:
            summary["boundary_instability_rate"] = _round(metrics["boundary_instability_rate"])
        if metrics.get("mode"):
            summary["mode"] = str(metrics["mode"])
        if metrics.get("feature_space_dim") is not None:
            summary["dim"] = int(metrics["feature_space_dim"])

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
