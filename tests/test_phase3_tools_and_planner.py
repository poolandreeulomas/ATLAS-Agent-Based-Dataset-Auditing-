"""Unit tests for Phase 3 (PR-3A) analytical tool upgrades and Planner/IA alignment."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from atlas.data_io.dataset_config import create_custom_dataset_config
from atlas.components.investigation_analysis.prompt_builder import build_investigation_analysis_prompt
from atlas.components.planner.prompt_builder import build_planner_prompt
from atlas.tools.contracts import extract_compact_tool_summary
from atlas.tools.execution import execute_tool_call
from atlas.tools.registry import get_tool_capability_records, run_tool


def test_duplication_analysis_reports_per_class_rates_groups_and_label_conflicts(tmp_path: Path) -> None:
    csv_path = tmp_path / "dup_conflicts.csv"
    df = pd.DataFrame(
        {
            "f1": [1.0, 1.0, 1.0, 2.0, 2.0, 3.0, 4.0, 5.0],
            "f2": [10.0, 10.0, 10.0, 20.0, 20.0, 30.0, 40.0, 50.0],
            # Row 0,1 exact BENIGN dup; Row 2 has SAME features (1,10) with ATTACK label -> feature-only label conflict!
            # Row 3,4 exact ATTACK dup
            "Label": ["BENIGN", "BENIGN", "ATTACK", "ATTACK", "ATTACK", "BENIGN", "BENIGN", "ATTACK"],
        }
    )
    df.to_csv(csv_path, index=False)
    cfg = create_custom_dataset_config(csv_path.name, "Label", ["BENIGN"])

    res = run_tool("duplication_analysis", None, csv_path, config=cfg)
    assert res["ok"] is True
    metrics = res["evidence"]["metrics"]
    signals = res["evidence"]["signals"]

    assert metrics["duplicate_count"] == 2
    assert metrics["class_totals"] == {"BENIGN": 4, "ATTACK": 4}
    assert metrics["duplicate_rate_per_class"]["BENIGN"] == 0.25
    assert metrics["duplicate_rate_per_class"]["ATTACK"] == 0.25
    assert metrics["duplicate_group_count"] == 2
    assert metrics["max_group_size"] == 2
    assert metrics["feature_only_label_conflict_groups"] == 1
    assert metrics["feature_only_label_conflict_rows"] == 3
    assert "label_conflicting_duplicates" in signals

    compact = extract_compact_tool_summary("duplication_analysis", {"metrics": metrics})
    assert compact["label_conflict_rows"] == 3
    assert compact["dup_groups"] == 2


def test_feature_relation_reports_per_class_and_dedup_correlation(tmp_path: Path) -> None:
    csv_path = tmp_path / "rel_class.csv"
    rng = np.random.default_rng(7)
    # Class BENIGN: positive correlation; Class ATTACK: negative correlation
    b_x = rng.normal(0.0, 1.0, 40)
    b_y = b_x + rng.normal(0.0, 0.05, 40)
    a_x = rng.normal(0.0, 1.0, 40)
    a_y = -a_x + rng.normal(0.0, 0.05, 40)
    df = pd.DataFrame(
        {
            "x": np.concatenate([b_x, a_x, np.full(20, 5.0)]),
            "y": np.concatenate([b_y, a_y, np.full(20, 5.0)]),
            "Label": ["BENIGN"] * 40 + ["ATTACK"] * 40 + ["BENIGN"] * 20,
        }
    )
    df.to_csv(csv_path, index=False)
    cfg = create_custom_dataset_config(csv_path.name, "Label", ["BENIGN"])

    res = run_tool("feature_relation", "x", csv_path, config=cfg, related_feature_name="y")
    assert res["ok"] is True
    metrics = res["evidence"]["metrics"]
    signals = res["evidence"]["signals"]

    assert "per_class_correlation" in metrics
    assert metrics["per_class_correlation"]["BENIGN"] > 0.9
    assert metrics["per_class_correlation"]["ATTACK"] < -0.9
    assert "class_specific_dependency" in signals
    assert metrics["dedup_correlation"] is not None
    assert abs(metrics["correlation"] - metrics["dedup_correlation"]) > 0.2
    assert "duplication_inflated_correlation" in signals


def test_conditional_feature_analysis_distinguishes_redundant_vs_independent_signal(tmp_path: Path) -> None:
    csv_path = tmp_path / "cond.csv"
    n = 200
    y_lbl = ["BENIGN"] * (n // 2) + ["ATTACK"] * (n // 2)
    rng = np.random.default_rng(42)
    # Primary strong shortcut feature
    primary = np.concatenate([rng.normal(0.0, 0.2, n // 2), rng.normal(5.0, 0.2, n // 2)])
    # Redundant clone of primary
    redundant = primary * 2.0 + 0.01
    # Orthogonal weak conditioning feature
    noise = rng.normal(0.0, 1.0, n)
    df = pd.DataFrame({"primary": primary, "redundant": redundant, "noise": noise, "Label": y_lbl})
    df.to_csv(csv_path, index=False)
    cfg = create_custom_dataset_config(csv_path.name, "Label", ["BENIGN"])

    # Redundant conditioned on primary -> delta near 0
    res_red = run_tool(
        "conditional_feature_analysis",
        "redundant",
        csv_path,
        config=cfg,
        related_feature_name="primary",
    )
    assert res_red["ok"] is True
    m_red = res_red["evidence"]["metrics"]
    assert m_red["solo_balanced_accuracy"] > 0.95
    assert abs(m_red["delta_balanced_accuracy"]) < 0.02
    assert "redundant_conditional_signal" in res_red["evidence"]["signals"]

    # Primary conditioned on noise -> large positive delta
    res_ind = run_tool(
        "conditional_feature_analysis",
        "primary",
        csv_path,
        config=cfg,
        related_feature_name="noise",
    )
    assert res_ind["ok"] is True
    m_ind = res_ind["evidence"]["metrics"]
    assert m_ind["delta_balanced_accuracy"] > 0.35
    assert "independent_conditional_signal" in res_ind["evidence"]["signals"]


def test_neighborhood_consistency_multivariate_mode_works_via_execute_tool_call(tmp_path: Path) -> None:
    csv_path = tmp_path / "knn_multi.csv"
    # Feature f1 alone overlaps across classes, but (f1, f2) separates cleanly in 2D
    df = pd.DataFrame(
        {
            "f1": [0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0] * 3,
            "f2": [0.0, 0.1, 0.2, 0.0, 0.1, 0.2, 100.0, 100.1, 100.2, 100.0, 100.1, 100.2] * 3,
            "Label": (["BENIGN"] * 6 + ["ATTACK"] * 6) * 3,
        }
    )
    df.to_csv(csv_path, index=False)
    cfg = create_custom_dataset_config(csv_path.name, "Label", ["BENIGN"])

    res_1d = execute_tool_call(
        {
            "call_id": "c1",
            "tool_name": "neighborhood_consistency_analysis",
            "target_scope": "feature",
            "input_refs": {"feature_name": "f1"},
            "preprocessing_profile_ref": "default",
            "execution_constraints": {},
        },
        dataset_path=csv_path,
        config=cfg,
    )
    res_2d = execute_tool_call(
        {
            "call_id": "c2",
            "tool_name": "neighborhood_consistency_analysis",
            "target_scope": "feature_pair",
            "input_refs": {"feature_name": "f1", "related_feature_name": "f2"},
            "preprocessing_profile_ref": "default",
            "execution_constraints": {},
        },
        dataset_path=csv_path,
        config=cfg,
    )
    r1 = res_1d["tool_result"]
    r2 = res_2d["tool_result"]
    assert r1["status"] == "ok"
    assert r2["status"] == "ok"
    assert r1["observations"]["metrics"]["mode"] == "univariate"
    assert r2["observations"]["metrics"]["mode"] == "multivariate"
    assert r2["observations"]["metrics"]["feature_space_dim"] == 2
    assert r2["observations"]["metrics"]["local_consistency_rate"] > r1["observations"]["metrics"]["local_consistency_rate"]


def test_row_order_leakage_detects_block_ordered_vs_shuffled_partitions(tmp_path: Path) -> None:
    # Block-ordered partition (2 contiguous blocks)
    ordered_csv = tmp_path / "ordered.csv"
    pd.DataFrame(
        {
            "f1": np.arange(200, dtype=float),
            "Label": ["BENIGN"] * 100 + ["ATTACK"] * 100,
        }
    ).to_csv(ordered_csv, index=False)
    cfg = create_custom_dataset_config(ordered_csv.name, "Label", ["BENIGN"])
    res_ord = run_tool("row_order_leakage_analysis", None, ordered_csv, config=cfg)
    assert res_ord["ok"] is True
    m_ord = res_ord["evidence"]["metrics"]
    assert m_ord["runs_count"] == 2
    assert m_ord["runs_z_score"] < -10.0
    assert m_ord["row_position_cv_balanced_accuracy"] >= 0.95
    assert "severe_row_order_clustering" in res_ord["evidence"]["signals"]

    # Randomly shuffled partition
    shuffled_csv = tmp_path / "shuffled.csv"
    rng = np.random.default_rng(123)
    labels = np.array(["BENIGN"] * 100 + ["ATTACK"] * 100)
    rng.shuffle(labels)
    pd.DataFrame({"f1": np.arange(200, dtype=float), "Label": labels}).to_csv(shuffled_csv, index=False)
    res_shuf = run_tool("row_order_leakage_analysis", None, shuffled_csv, config=cfg)
    assert res_shuf["ok"] is True
    m_shuf = res_shuf["evidence"]["metrics"]
    assert m_shuf["row_position_cv_balanced_accuracy"] < 0.65
    assert "severe_row_order_clustering" not in res_shuf["evidence"]["signals"]


def test_registry_has_13_admitted_tools_and_planner_ia_prompts_align() -> None:
    records = get_tool_capability_records(include_disabled=True)
    assert len(records) == 13
    assert "conditional_feature_analysis" in records
    assert "subgroup_stratified_analysis" in records
    assert "row_order_leakage_analysis" in records
    assert records["conditional_feature_analysis"]["epistemic_role"] == "conditional_contribution_verification"
    assert records["subgroup_stratified_analysis"]["epistemic_role"] == "subgroup_stratification_verification"
    assert records["row_order_leakage_analysis"]["epistemic_role"] == "order_structure_verification"

    planner_prompt = build_planner_prompt(
        batch_id="b1",
        round_id="r1",
        projected_selected_context={"selected_count": 1, "selected_hypotheses": []},
        projected_planner_round_context={},
    )
    assert "OBSERVABLE VS UNOBSERVABLE BOUNDARY" in planner_prompt
    assert "PCAP" in planner_prompt

    ia_prompt = build_investigation_analysis_prompt(
        batch_id="b1",
        projected_substrate={},
        projected_analysis_context={},
        projected_iteration_context={
            "initial_hypothesis_set_ref": {
                "analysis_id": "a1",
                "hypothesis_refs": [{"hypothesis_id": "h1", "summary": "S1"}],
            }
        },
    )
    assert "single coherent structural mechanism" in ia_prompt
