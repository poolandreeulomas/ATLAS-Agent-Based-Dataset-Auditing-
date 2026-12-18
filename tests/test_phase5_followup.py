"""Tests for post-Phase-V audit priorities (discovery recall, reporting, guardrails, and resilience)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from atlas.data_io.dataset_config import DatasetConfig
from atlas.components.reporting.round_input_resolver import resolve_round_report_context
from atlas.runtime.partition.inter_hypothesis_aggregation import (
    build_inter_hypothesis_prompt,
    run_inter_hypothesis_aggregation,
)
from atlas.components.router.prompt_builder import build_router_prompt
from atlas.components.semantic_extraction.input_builder import build_overview_summary_min
from atlas.data_io.explore import analyze_partition
from atlas.tools.contracts import extract_compact_tool_summary
from atlas.tools.feature_relation import feature_relation
from atlas.tools.shortcut_analysis import shortcut_analysis
from atlas.components.worker.prompt_builder import build_worker_prompt
from atlas.components.worker.validator import validate_worker_step_decision


def _make_hybrid_csv(path: Path) -> DatasetConfig:
    """Create a synthetic partition with:
    - an interior non-linear threshold band feature (near-zero Pearson r with Label)
    - linear features
    - 6 pairs of collinear features exceeding top-10 pairwise slots so connected clusters matter.
    """
    rng = np.random.default_rng(42)
    n = 400
    x_band = np.concatenate(
        [
            rng.uniform(-2.0, -0.8, size=100),
            rng.uniform(-0.4, 0.4, size=200),
            rng.uniform(0.8, 2.0, size=100),
        ]
    )
    y = np.concatenate(
        [
            np.zeros(100, dtype=int),
            np.ones(200, dtype=int),
            np.zeros(100, dtype=int),
        ]
    )
    lin_base = y.astype(float) + rng.normal(0.0, 0.05, size=n)

    data: dict[str, np.ndarray] = {
        "Init_Win_Band": x_band,
        "Lin_Base": lin_base,
    }
    cluster1_base = rng.normal(0.0, 1.0, size=n) + 0.3 * y
    for idx in range(6):
        data[f"c1_{idx}"] = cluster1_base + rng.normal(0.0, 1e-6, size=n)

    cluster2_base = rng.normal(5.0, 2.0, size=n) - 0.5 * y
    data["c2_a"] = cluster2_base
    data["c2_b"] = cluster2_base * 2.0 + 1.0 + rng.normal(0.0, 1e-2, size=n)
    data["Label"] = np.where(y == 1, "ATTACK", "BENIGN")

    df = pd.DataFrame(data)
    df.to_csv(path, index=False)
    return DatasetConfig(
        label_column="Label",
        normal_labels=("BENIGN",),
        attack_labels=("ATTACK",),
        attack_label_mode="explicit_attack_labels",
        non_numeric_policy="drop",
    )


def test_explore_hybrid_nonlinear_screening_and_redundancy_clusters(tmp_path: Path) -> None:
    csv_path = tmp_path / "hybrid_partition.csv"
    cfg = _make_hybrid_csv(csv_path)

    _, partition_results = analyze_partition(csv_path, dataset_config=cfg)
    assert "Init_Win_Band" in partition_results["shortcut_screening"]
    assert partition_results["shortcut_screening"]["Init_Win_Band"] >= 0.95
    assert "Init_Win_Band" in partition_results["top_features"]
    assert "Destination Port" not in partition_results["top_features"]
    assert set(partition_results["top_features"][:4]).issubset(
        set(partition_results["distribution_metrics"].keys())
    )

    overview = build_overview_summary_min(csv_path, batch_id="batch-1", dataset_config=cfg)
    records = overview["evidence_records"]
    nl_records = [r for r in records if r["source_name"] == "nonlinear_shortcut_screen"]
    assert nl_records
    assert any("Init_Win_Band" in r["feature_names"] for r in nl_records)

    cluster_records = [r for r in records if r["source_name"] == "redundancy_cluster"]
    assert len(cluster_records) >= 2
    cluster_sets = [set(r["feature_names"]) for r in cluster_records]
    assert any({"c1_0", "c1_1", "c1_2", "c1_3", "c1_4", "c1_5"}.issubset(cs) for cs in cluster_sets)
    assert any({"c2_a", "c2_b"}.issubset(cs) for cs in cluster_sets)


def test_contracts_and_round_resolver_preserve_dup_class_and_router_sibling(tmp_path: Path) -> None:
    dup_summary = extract_compact_tool_summary(
        "duplication_analysis",
        {
            "value": 0.25,
            "metrics": {
                "duplicate_ratio": 0.25,
                "duplicate_rows": 50,
                "unique_rows": 150,
                "duplicate_count_per_class": {"BENIGN": 10, "ATTACK": 40},
            },
        },
    )
    assert dup_summary["duplicate_count_per_class"] == {"BENIGN": 10, "ATTACK": 40}

    rel_summary = extract_compact_tool_summary(
        "feature_relation",
        {
            "feature_name": "F1|F2",
            "metrics": {
                "correlation": 1.0,
                "row_equal_ratio": 1.0,
                "row_identical": True,
            },
        },
    )
    assert rel_summary["row_equal_ratio"] == 1.0
    assert rel_summary["row_identical"] is True

    sc_summary = extract_compact_tool_summary(
        "shortcut_analysis",
        {
            "metrics": {
                "cv_balanced_accuracy": 0.92,
                "dedup_cv_balanced_accuracy": 0.71,
                "dedup_delta": -0.21,
            }
        },
    )
    assert sc_summary["dedup_cv_balanced_acc"] == 0.71
    assert sc_summary["dedup_delta"] == -0.21

    # Sibling parsed_output.json next to component_run.json
    router_dir = tmp_path / "router_run"
    router_dir.mkdir()
    comp_run_path = router_dir / "component_run.json"
    comp_run_path.write_text(
        json.dumps({"component": "router", "status": "ok"}),
        encoding="utf-8",
    )
    parsed_router_path = router_dir / "parsed_output.json"
    parsed_router_path.write_text(
        json.dumps(
            {
                "worker_tasks": [
                    {
                        "task_id": "t_1",
                        "hypothesis_id": "h1",
                        "local_context_refs": ["__dataset__"],
                        "allowed_actions": ["duplication_verification"],
                        "task_scope": "Audit exact duplicate distribution per class.",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    manifest = {
        "round_id": "round-001",
        "round_index": 0,
        "status": "completed",
        "hypothesis_runs": [
            {
                "hypothesis_id": "h1",
                "router_run_path": str(comp_run_path),
                "task_ids": ["t_1"],
            }
        ],
    }
    ctx = resolve_round_report_context(
        round_manifest=manifest,
        frozen_snapshot={"batch_id": "b1", "records": []},
        canonical_state={"batch_id": "b1", "interpretive_hypotheses": []},
    )
    planned = ctx["investigation_objectives"]["worker_tasks_planned"]
    assert len(planned) == 1
    assert planned[0]["allowed_actions"] == ["duplication_verification"]


def test_worker_validator_rejects_same_step_duplicate_actions_and_prompts_updated() -> None:
    dup_decision = {
        "decision": "action",
        "reasoning": "Inspect Destination Port distribution twice.",
        "actions": [
            {
                "action_class": "distribution_verification",
                "context_ref": "c1",
                "feature_name": "Destination Port",
            },
            {
                "action_class": "distribution_verification",
                "context_ref": "c1",
                "feature_name": "Destination Port",
            },
        ],
    }
    report = validate_worker_step_decision(
        dup_decision,
        allowed_actions={"distribution_verification", "shortcut_verification"},
        known_context_refs={"c1"},
        require_reasoning=True,
    )
    assert not report["ok"]
    assert any("Duplicate action within the same step" in err["message"] for err in report["errors"])

    # Different features in same step must still pass
    distinct_decision = {
        "decision": "action",
        "reasoning": "Inspect two distinct features.",
        "actions": [
            {
                "action_class": "distribution_verification",
                "context_ref": "c1",
                "feature_name": "Destination Port",
            },
            {
                "action_class": "distribution_verification",
                "context_ref": "c1",
                "feature_name": "Flow Duration",
            },
        ],
    }
    distinct_report = validate_worker_step_decision(
        distinct_decision,
        allowed_actions={"distribution_verification"},
        known_context_refs={"c1"},
        require_reasoning=True,
    )
    assert distinct_report["ok"]

    worker_prompt = build_worker_prompt(
        batch_id="b1",
        round_id="r1",
        worker_task={
            "task_id": "t1",
            "hypothesis_id": "h1",
            "task_scope": "Check distributions.",
            "allowed_actions": ["distribution_verification"],
        },
        local_context_records=[
            {"context_ref": "c1", "text": "ctx", "feature_names": ["F1"]}
        ],
        action_guidance=[],
        tool_events=[],
        budget_rules={"max_steps": 8, "max_retries": 1},
        current_step=3,
    )
    assert "never emit duplicate actions in the same step" in worker_prompt

    router_prompt = build_router_prompt(
        batch_id="b1",
        round_id="r1",
        projected_planner_strategy={"hypothesis_id": "h1"},
        projected_router_context={"execution_budget": {"max_tasks": 3}},
    )
    assert "EXCEPTION FOR DATASET-WIDE REFS" in router_prompt
    assert "['__dataset__']" in router_prompt


def test_feature_relation_row_identical_vs_exact_linear(tmp_path: Path) -> None:
    csv_path = tmp_path / "relations.csv"
    f1 = np.linspace(1.0, 50.0, 100)
    df = pd.DataFrame(
        {
            "F1": f1,
            "F2_identical": f1.copy(),
            "F3_scaled": f1 * 2.0 + 5.0,
            "Label": np.where(np.arange(100) % 2 == 0, "BENIGN", "ATTACK"),
        }
    )
    df.to_csv(csv_path, index=False)
    cfg = DatasetConfig(
        label_column="Label",
        normal_labels=("BENIGN",),
        attack_labels=("ATTACK",),
        attack_label_mode="explicit_attack_labels",
        non_numeric_policy="drop",
    )

    ident_res = feature_relation(
        "F1",
        csv_path,
        config=cfg,
        related_feature_name="F2_identical",
    )
    assert ident_res["ok"]
    ident_ev = ident_res["evidence"]
    assert ident_ev["metrics"]["row_equal_ratio"] == 1.0
    assert ident_ev["metrics"]["row_identical"] is True
    assert ident_ev["metrics"]["max_abs_diff"] == 0.0
    assert "row_identical_pair" in ident_ev["signals"]

    scaled_res = feature_relation(
        "F1",
        csv_path,
        config=cfg,
        related_feature_name="F3_scaled",
    )
    assert scaled_res["ok"]
    scaled_ev = scaled_res["evidence"]
    assert scaled_ev["metrics"]["correlation"] > 0.9999
    assert scaled_ev["metrics"]["row_identical"] is False
    assert scaled_ev["metrics"]["max_abs_diff"] > 10.0
    assert "exact_linear_non_identical" in scaled_ev["signals"]


def test_shortcut_analysis_dedup_sensitivity(tmp_path: Path) -> None:
    csv_path = tmp_path / "dup_shortcut.csv"
    rng = np.random.default_rng(7)
    unique_benign = pd.DataFrame({"F1": rng.normal(0.0, 1.0, 40), "Label": "BENIGN"})
    unique_attack = pd.DataFrame({"F1": rng.normal(0.0, 1.0, 40), "Label": "ATTACK"})
    dup_attack = pd.DataFrame({"F1": [10.0] * 120, "Label": "ATTACK"})
    dup_benign = pd.DataFrame({"F1": [-10.0] * 120, "Label": "BENIGN"})
    df = pd.concat([unique_benign, unique_attack, dup_attack, dup_benign], ignore_index=True)
    df.to_csv(csv_path, index=False)
    cfg = DatasetConfig(
        label_column="Label",
        normal_labels=("BENIGN",),
        attack_labels=("ATTACK",),
        attack_label_mode="explicit_attack_labels",
        non_numeric_policy="drop",
    )

    res = shortcut_analysis("F1", csv_path, config=cfg)
    assert res["ok"]
    ev = res["evidence"]
    assert "dedup_cv_balanced_accuracy" in ev["metrics"]
    assert "dedup_delta" in ev["metrics"]
    assert ev["metrics"]["dedup_cv_balanced_accuracy"] < ev["metrics"]["cv_balanced_accuracy"] - 0.15
    assert "duplication_sensitive_shortcut" in ev["signals"]


def test_inter_hypothesis_aggregation_repair_recovers(tmp_path: Path) -> None:
    source_agg_dir = tmp_path / "agg_h1"
    source_agg_dir.mkdir()
    comp_run = source_agg_dir / "component_run.json"
    worker_set = source_agg_dir / "worker_result_set.json"
    norm_inputs = source_agg_dir / "normalized_inputs.json"
    for p in (comp_run, worker_set, norm_inputs):
        p.write_text("{}", encoding="utf-8")

    bundles = [
        {
            "component_run": {"hypothesis_id": "h1", "status": "ok"},
            "validation_report": {"ok": True},
            "artifact_paths": {
                "component_run_path": str(comp_run),
                "worker_result_set_path": str(worker_set),
                "normalized_inputs_path": str(norm_inputs),
            },
            "normalized_inputs": {
                "source_limitations": [],
                "source_run_dirs": [str(tmp_path / "worker_1")],
            },
            "aggregation_handoff": {
                "hypothesis_id": "h1",
                "merged_findings": ["Exact finding A"],
                "evidence_refs": ["run_1::step_1"],
                "preserved_contradictions": [],
                "open_gaps": ["Open gap B"],
                "update_focus": "Inspect duplicate impact.",
            },
        }
    ]

    prompts_seen: list[str] = []

    def fake_llm(prompt: str) -> str:
        prompts_seen.append(prompt)
        if len(prompts_seen) == 1:
            return json.dumps(
                {
                    "batch_id": "b1",
                    "round_id": "r1",
                    "selected_hypothesis_ids": ["h1"],
                    "source_hypothesis_records": [
                        {
                            "hypothesis_id": "h1",
                            "aggregation_run_path": str(comp_run),
                            "merged_findings": ["Paraphrased finding"],
                            "evidence_refs": ["run_1::step_1"],
                            "preserved_contradictions": [],
                            "open_gaps": ["Open gap B"],
                            "limitations": [],
                            "update_focus": "Inspect duplicate impact.",
                            "provenance": {
                                "batch_id": "b1",
                                "round_id": "r1",
                                "source_order": 0,
                                "source_aggregation_component_run_path": str(comp_run),
                                "source_worker_result_set_path": str(worker_set),
                                "source_normalized_inputs_path": str(norm_inputs),
                                "source_run_dirs": [str(tmp_path / "worker_1")],
                                "source_validation_ok": True,
                                "source_status": "ok",
                            },
                        }
                    ],
                }
            )
        return json.dumps(
            {
                "batch_id": "b1",
                "round_id": "r1",
                "selected_hypothesis_ids": ["h1"],
                "source_hypothesis_records": [
                    {
                        "hypothesis_id": "h1",
                        "aggregation_run_path": str(comp_run),
                        "merged_findings": ["Exact finding A"],
                        "evidence_refs": ["run_1::step_1"],
                        "preserved_contradictions": [],
                        "open_gaps": ["Open gap B"],
                        "limitations": [],
                        "update_focus": "Inspect duplicate impact.",
                        "provenance": {
                            "batch_id": "b1",
                            "round_id": "r1",
                            "source_order": 0,
                            "source_aggregation_component_run_path": str(comp_run),
                            "source_worker_result_set_path": str(worker_set),
                            "source_normalized_inputs_path": str(norm_inputs),
                            "source_run_dirs": [str(tmp_path / "worker_1")],
                            "source_validation_ok": True,
                            "source_status": "ok",
                        },
                    }
                ],
            }
        )

    assert "VERBATIM" in build_inter_hypothesis_prompt(
        batch_id="b1",
        round_id="r1",
        selected_hypothesis_ids=["h1"],
        source_hypothesis_records=[],
    )

    result = run_inter_hypothesis_aggregation(
        batch_id="b1",
        round_id="r1",
        selected_hypothesis_ids=["h1"],
        source_aggregation_bundles=bundles,
        llm_callable=fake_llm,
        log_dir=str(tmp_path / "logs"),
        max_retries=1,
        use_llm=True,
    )
    assert len(prompts_seen) == 2
    assert "REPAIR_FEEDBACK_FROM_PREVIOUS_ATTEMPT" in prompts_seen[1]
    assert result["validation_report"]["ok"] is True
    assert result["runtime_metrics"]["retries_used"] == 1
