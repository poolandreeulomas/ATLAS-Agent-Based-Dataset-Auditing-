"""Tool registry for MVP tools layer.

This registry is independent from agent logic and can be consumed by any caller.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import pandas as pd

from atlas.data_io.dataset_config import DatasetConfig
from atlas.tools.contracts import build_tool_capability_record
from atlas.tools.cardinality_analysis import cardinality_analysis
from atlas.tools.conditional_feature_analysis import conditional_feature_analysis
from atlas.tools.correlation import correlation
from atlas.tools.dependency_concentration_analysis import dependency_concentration_analysis
from atlas.tools.distribution_analysis import distribution_analysis
from atlas.tools.duplication_analysis import duplication_analysis
from atlas.tools.feature_relation import feature_relation
from atlas.tools.feature_summary import feature_summary
from atlas.tools.neighborhood_consistency_analysis import (
    _neighborhood_analysis_enabled,
    neighborhood_consistency_analysis,
)
from atlas.tools.row_order_leakage_analysis import row_order_leakage_analysis
from atlas.tools.shortcut_analysis import shortcut_analysis
from atlas.tools.subgroup_stratified_analysis import subgroup_stratified_analysis
from atlas.tools.wasserstein import wasserstein

ToolFn = Callable[..., dict[str, Any]]


def is_tool_enabled(tool_name: str) -> bool:
    """Return False when a tool is disabled by runtime environment flags."""
    if tool_name == "neighborhood_consistency_analysis":
        return _neighborhood_analysis_enabled()
    return True


def get_tool_capability_records(*, include_disabled: bool = False) -> dict[str, dict[str, Any]]:
    """Return Phase 3A capability metadata for the admitted (enabled) tools."""
    all_records = {
        "feature_summary": build_tool_capability_record(
            tool_name="feature_summary",
            epistemic_role="structural_summary",
            supported_scopes=["feature"],
            required_inputs=["feature_name"],
            result_shape="feature_observation",
            boundedness_notes="Summarizes one numeric feature under class-conditioned evidence.",
        ),
        "distribution_analysis": build_tool_capability_record(
            tool_name="distribution_analysis",
            epistemic_role="distribution_verification",
            supported_scopes=["feature"],
            required_inputs=["feature_name"],
            result_shape="feature_observation",
            boundedness_notes="Analyzes one numeric feature's class-conditioned distribution profile.",
        ),
        "cardinality_analysis": build_tool_capability_record(
            tool_name="cardinality_analysis",
            epistemic_role="cardinality_verification",
            supported_scopes=["feature"],
            required_inputs=["feature_name"],
            result_shape="feature_observation",
            boundedness_notes="Checks low-cardinality and near-constant behavior for one feature.",
        ),
        "feature_relation": build_tool_capability_record(
            tool_name="feature_relation",
            epistemic_role="relation_verification",
            supported_scopes=["feature", "feature_pair"],
            required_inputs=["feature_name"],
            result_shape="pair_observation",
            boundedness_notes="Measures one bounded pairwise relation and never expands beyond two features.",
        ),
        "shortcut_analysis": build_tool_capability_record(
            tool_name="shortcut_analysis",
            epistemic_role="shortcut_verification",
            supported_scopes=["feature", "feature_pair"],
            required_inputs=["feature_name"],
            result_shape="feature_observation",
            boundedness_notes="Uses a deterministic one-feature stump (or optional two-feature depth-2 tree) to test shortcut-like predictive leverage.",
        ),
        "neighborhood_consistency_analysis": build_tool_capability_record(
            tool_name="neighborhood_consistency_analysis",
            epistemic_role="local_consistency_verification",
            supported_scopes=["feature", "feature_pair"],
            required_inputs=["feature_name"],
            result_shape="feature_observation",
            boundedness_notes="Measures local label-topology consistency along one feature or a standardized multivariate feature pair/subspace.",
        ),
        "conditional_feature_analysis": build_tool_capability_record(
            tool_name="conditional_feature_analysis",
            epistemic_role="conditional_contribution_verification",
            supported_scopes=["feature", "feature_pair"],
            required_inputs=["feature_name"],
            result_shape="feature_observation",
            boundedness_notes="Evaluates directional marginal predictive contribution delta(feature | conditioning_set) beyond one partner, a comma-separated list of up to 6 conditioning features, or top correlated partners, raw and deduplicated.",
        ),
        "subgroup_stratified_analysis": build_tool_capability_record(
            tool_name="subgroup_stratified_analysis",
            epistemic_role="subgroup_stratification_verification",
            supported_scopes=["feature", "feature_pair", "dataset"],
            required_inputs=[],
            result_shape="feature_observation",
            boundedness_notes="Direction matters: `feature_name` is the STRATIFYING feature defining the strata/groups (e.g. Destination Port, state, or '__auxiliary__' for attack_cat), and optional `related_feature_name` is the TARGET feature evaluated INSIDE each stratum (never swap them). Also surfaces exact top discrete values when quantile-binned.",
        ),
        "row_order_leakage_analysis": build_tool_capability_record(
            tool_name="row_order_leakage_analysis",
            epistemic_role="order_structure_verification",
            supported_scopes=["dataset"],
            required_inputs=[],
            result_shape="dataset_observation",
            boundedness_notes="Tests dataset row-order / capture-window class clustering via Wald-Wolfowitz runs test, contiguous block lengths, and row-position CV balanced accuracy.",
        ),
        "dependency_concentration_analysis": build_tool_capability_record(
            tool_name="dependency_concentration_analysis",
            epistemic_role="dependency_contextualization",
            supported_scopes=["feature"],
            required_inputs=["feature_name"],
            result_shape="feature_observation",
            boundedness_notes="Measures whether one feature's dependency profile is concentrated into a narrow structural cluster.",
        ),
        "duplication_analysis": build_tool_capability_record(
            tool_name="duplication_analysis",
            epistemic_role="duplication_verification",
            supported_scopes=["dataset"],
            required_inputs=[],
            result_shape="dataset_observation",
            boundedness_notes="Checks exact duplication at dataset scope without semantic interpretation.",
        ),
        "wasserstein": build_tool_capability_record(
            tool_name="wasserstein",
            epistemic_role="distribution_distance_verification",
            supported_scopes=["feature"],
            required_inputs=["feature_name"],
            result_shape="feature_observation",
            boundedness_notes="Measures class-conditioned distribution distance using normalized 1D Wasserstein metric.",
        ),
        "correlation": build_tool_capability_record(
            tool_name="correlation",
            epistemic_role="label_association_verification",
            supported_scopes=["feature"],
            required_inputs=["feature_name"],
            result_shape="feature_observation",
            boundedness_notes="Measures direct linear Pearson correlation between one numeric feature and the binary attack label.",
        ),
    }
    if include_disabled:
        return all_records
    return {
        name: record
        for name, record in all_records.items()
        if is_tool_enabled(name)
    }


def get_tool_capability_record(tool_name: str) -> dict[str, Any] | None:
    """Return one capability record when admitted, else None."""
    return get_tool_capability_records().get(tool_name)


def get_tool_registry() -> dict[str, ToolFn]:
    """Return ACTION name -> tool callable mapping."""
    return {
        "feature_summary": feature_summary,
        "distribution_analysis": distribution_analysis,
        "cardinality_analysis": cardinality_analysis,
        "feature_relation": feature_relation,
        "shortcut_analysis": shortcut_analysis,
        "conditional_feature_analysis": conditional_feature_analysis,
        "subgroup_stratified_analysis": subgroup_stratified_analysis,
        "neighborhood_consistency_analysis": neighborhood_consistency_analysis,
        "dependency_concentration_analysis": dependency_concentration_analysis,
        "duplication_analysis": duplication_analysis,
        "row_order_leakage_analysis": row_order_leakage_analysis,
        "wasserstein": wasserstein,
        "correlation": correlation,
    }


def run_tool(
    tool_name: str,
    feature_name: str | None,
    dataset_path: str | Path,
    config: DatasetConfig | None = None,
    dataset_frame: pd.DataFrame | None = None,
    valid_numeric_features: list[str] | None = None,
    related_feature_name: str | None = None,
) -> dict[str, Any]:
    """Dispatch one tool call with a uniform machine-readable output."""
    registry = get_tool_registry()
    tool = registry.get(tool_name)
    if tool is None:
        return {
            "ok": False,
            "tool": tool_name,
            "feature_name": feature_name,
            "value": None,
            "error_code": "INVALID_ACTION",
            "error_message": f"Unknown tool '{tool_name}'.",
            "meta": {"available_tools": sorted(registry.keys())},
        }

    tool_kwargs = {
        "feature_name": feature_name,
        "dataset_path": dataset_path,
        "config": config,
        "dataset_frame": dataset_frame,
        "valid_numeric_features": valid_numeric_features,
    }
    if tool_name in {
        "feature_relation",
        "shortcut_analysis",
        "conditional_feature_analysis",
        "neighborhood_consistency_analysis",
        "subgroup_stratified_analysis",
    } and related_feature_name is not None:
        tool_kwargs["related_feature_name"] = related_feature_name

    return tool(**tool_kwargs)
