"""Phase V offline verification tests covering Workstreams 1-5."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from aggregation.input_resolver import build_normalized_inputs
from data.dataset_config import create_custom_dataset_config, serialize_dataset_config
from final_batch_auditor.runner import run_final_batch_auditor
from final_batch_report.round_input_resolver import resolve_round_report_context
from investigation_analysis.contracts import build_hypothesis, build_hypothesis_set
from judge.context_loader import _resolve_phenomenon
from phase3_runtime.context_builder import build_planner_context, build_router_context
from planner.context_resolver import project_planner_round_context
from router.context_reducer import project_router_context_min
from semantic_extraction.contracts import (
    build_feature_scope,
    build_locality_descriptor,
    build_region,
    build_semantic_substrate,
)
from semantic_extraction.evidence_projector import project_overview_evidence
from semantic_extraction.input_builder import build_overview_summary_min
from src.explore import analyze_partition
from state.store import init_canonical_batch_state
from state_manager.runner import run_state_manager
from tools.contracts import build_tool_call_request, extract_compact_tool_summary
from tools.execution import execute_tool_call
from tools.registry import get_tool_capability_records
from worker.runner import run_worker


def test_explore_excludes_label_columns_and_exposes_class_counts(tmp_path: Path):
    """SOFT-008 & SOFT-004 & SOFT-006: Label columns must not enter redundancy/cardinality."""
    csv_path = tmp_path / "unsw_like.csv"
    df = pd.DataFrame(
        {
            "sttl": [254, 254, 254, 62, 62, 62, 31, 31],
            "ct_state_ttl": [2, 2, 2, 1, 1, 1, 0, 0],
            "dload": [10.0, 10.5, 11.0, 200.0, 210.0, 205.0, 300.0, 310.0],
            "label": [1, 1, 1, 0, 0, 0, 0, 0],
        }
    )
    df.to_csv(csv_path, index=False)
    cfg = create_custom_dataset_config(csv_path.name, "label", ["0"])

    _, results = analyze_partition(str(csv_path), dataset_config=cfg)

    redundancy_feats = {
        feat
        for pair in results["feature_redundancy"]
        for feat in (pair.get("feature_1"), pair.get("feature_2"))
    }
    cardinality_feats = set(results["feature_cardinality"].keys())

    assert "Label_bin" not in redundancy_feats
    assert "label" not in redundancy_feats
    assert "Label_bin" not in cardinality_feats
    assert "label" not in cardinality_feats

    assert results["basic_info"]["n_classes"] == 2
    assert results["basic_info"]["binary_class_counts"] == {"0": 5, "1": 3}

    # Destination Port is absent; distribution_metrics should cover top_features[:3]
    dist_metrics = results.get("distribution_metrics", {})
    assert dist_metrics
    assert any(f in dist_metrics for f in results["top_features"][:3])

    # BUG-007 regression: numeric int64 labels must serialize & sort cleanly in build_overview_summary_min
    overview = build_overview_summary_min(csv_path, batch_id="b-unsw", dataset_config=cfg)
    assert any(r.get("source_name") == "distribution_metrics" for r in overview["evidence_records"])


def test_overview_summary_single_class_detection_and_rep_features(tmp_path: Path):
    """SOFT-001 & SOFT-006: Single-class partitions emit an explicit warning and rep features."""
    csv_path = tmp_path / "monday_benign.csv"
    df = pd.DataFrame(
        {
            "Fwd Packet Length Mean": [10.0, 20.0, 30.0, 40.0],
            "Flow Duration": [100, 200, 300, 400],
            "Label": ["BENIGN", "BENIGN", "BENIGN", "BENIGN"],
        }
    )
    df.to_csv(csv_path, index=False)
    cfg = create_custom_dataset_config(csv_path.name, "Label", ["BENIGN"])

    overview = build_overview_summary_min(csv_path, batch_id="b-single", dataset_config=cfg)
    projected = project_overview_evidence(overview)

    assert overview["partition_class_summary"]["is_single_class"] is True
    assert overview["partition_class_summary"]["n_attack"] == 0
    assert overview["representative_features"]
    assert projected["representative_features"] == overview["representative_features"]
    assert projected["partition_class_summary"]["is_single_class"] is True

    class_records = [
        r for r in overview["evidence_records"] if r.get("source_name") == "class_distribution"
    ]
    assert class_records
    assert "SINGLE-CLASS PARTITION DETECTED" in class_records[0]["observation_text"]


def test_shortcut_analysis_imbalance_and_interval_separation(tmp_path: Path):
    """SOFT-005: Extreme imbalance + interior-band shortcut must be detected cleanly."""
    n_benign = 2000
    n_attack = 10  # 0.5% attack share
    benign_vals = np.concatenate([np.full(1000, 1.0), np.full(1000, 100.0)])
    attack_vals = np.full(n_attack, 50.0)  # interior band! Depth-1 unweighted fails here.
    df = pd.DataFrame(
        {
            "band_feature": np.concatenate([benign_vals, attack_vals]),
            "Label": ["BENIGN"] * n_benign + ["ATTACK"] * n_attack,
        }
    )
    cfg = create_custom_dataset_config("infilt.csv", "Label", ["BENIGN"])

    bundle = execute_tool_call(
        build_tool_call_request(
            call_id="sc-imb-1",
            tool_name="shortcut_analysis",
            target_scope="feature",
            input_refs={"feature_name": "band_feature"},
            preprocessing_profile_ref="default",
            execution_constraints={"cache_policy": "reuse", "validation_mode": "strict"},
        ),
        dataset_path="infilt.csv",
        config=cfg,
        dataset_frame=df,
        valid_numeric_features=["band_feature"],
        log_dir=tmp_path,
    )

    obs = bundle["tool_result"]["observations"]
    metrics = obs["metrics"]
    signals = obs["signals"]

    assert bundle["tool_result"]["status"] == "ok"
    assert metrics["cv_balanced_accuracy"] >= 0.95
    assert metrics["minority_support"] == n_attack
    assert "extreme_class_imbalance" in signals

    compact = extract_compact_tool_summary("shortcut_analysis", obs)
    assert compact["minority_support"] == n_attack
    assert "attack_rate" in compact


def test_planner_router_aggregation_report_context_handoffs(tmp_path: Path):
    """Workstream 3: Verify concrete feature & capability handoffs and resolver fixes."""
    semantic_substrate = {
        "compressed_regions": [
            {
                "region_id": "r1",
                "summary": "Duplication observation.",
                "feature_scope": {"features": ["__dataset__"]},
            },
            {
                "region_id": "r2",
                "summary": "Port concentration.",
                "feature_scope": {"features": ["Destination Port"]},
            },
        ],
        "preserved_weak_signals": [],
        "contradictions": [],
        "unresolved_tensions": [],
    }
    overview_summary_min = {
        "partition_class_summary": {
            "n_classes": 1,
            "n_normal": 100,
            "n_attack": 0,
            "is_single_class": True,
        }
    }
    selected_hypothesis_context = {
        "selected_hypotheses": [
            {
                "hypothesis_id": "h1",
                "summary": "Check global duplication and port profile.",
                "evidence_refs": ["r1", "r2"],
                "open_questions": ["Are duplicates present?"],
            }
        ]
    }
    planner_round_context = build_planner_context(
        selected_hypothesis_context,
        "round_001",
        semantic_substrate=semantic_substrate,
        overview_summary_min=overview_summary_min,
    )
    projected_planner = project_planner_round_context(planner_round_context)
    assert projected_planner["substrate_ref_features"]["r1"]["features"] == ["__dataset__"]
    assert projected_planner["partition_class_summary"]["is_single_class"] is True

    planner_strategy = {
        "strategy_id": "strat-h1",
        "hypothesis_id": "h1",
        "strategic_objective": "Check dataset duplication and port distribution.",
        "key_checks": ["Check duplicate ratio.", "Inspect Destination Port."],
        "success_criteria": ["Duplicate ratio quantified."],
        "router_constraints": ["Stay in scope."],
    }
    router_ctx = build_router_context(
        planner_round_context=planner_round_context,
        selected_hypothesis_context=selected_hypothesis_context,
        planner_strategy=planner_strategy,
        max_worker_steps=8,
        max_worker_retries=1,
        max_tasks_per_hypothesis=3,
    )
    projected_router = project_router_context_min(
        router_ctx,
        tool_capability_catalog=get_tool_capability_records(),
    )
    caps = projected_router["action_class_capabilities"]
    assert caps
    for entry in caps:
        assert "tool_name" not in entry
        assert "supported_scopes" in entry
        assert "required_inputs" in entry
    assert projected_router["partition_class_summary"]["is_single_class"] is True

    # Aggregation auto-extraction from source_run_dirs when verified_tool_metrics=None
    csv_path = tmp_path / "agg_data.csv"
    pd.DataFrame(
        {
            "src_bytes": [10, 10, 10, 12, 11, 13, 900, 910],
            "dst_port": [80, 80, 80, 80, 80, 80, 4444, 4444],
            "Label": ["BENIGN", "BENIGN", "BENIGN", "BENIGN", "BENIGN", "BENIGN", "ATTACK", "ATTACK"],
        }
    ).to_csv(csv_path, index=False)
    cfg = create_custom_dataset_config(csv_path.name, "Label", ["BENIGN"])
    agg_worker_logs = tmp_path / "worker_runs"
    scripted = iter(
        [
            json.dumps({"decision": "continue", "reasoning": "Reviewing duplication."}),
            json.dumps({"decision": "continue", "reasoning": "Preparing duplication check."}),
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Run duplication verification.",
                    "actions": [{"action_class": "duplication_verification", "context_ref": "e1"}],
                }
            ),
            json.dumps(
                {
                    "decision": "finish",
                    "worker_result": {
                        "task_id": "task-1",
                        "hypothesis_id": "h1",
                        "status": "completed",
                        "findings": ["Checked duplication."],
                        "evidence_refs": ["task-1_step_03"],
                        "contradictions": [],
                        "limitations": [],
                    },
                }
            ),
        ]
    )
    wb = run_worker(
        {
            "task_id": "task-1",
            "hypothesis_id": "h1",
            "task_scope": "Check dataset duplication.",
            "allowed_actions": ["duplication_verification"],
            "local_context_refs": ["e1"],
            "stop_conditions": ["Stop once duplicate_ratio observed."],
        },
        {
            "tool_handles": {},
            "dataset_handles": {
                "dataset_path": str(csv_path),
                "dataset_config": serialize_dataset_config(cfg),
                "semantic_substrate": {
                    "compressed_regions": [
                        {
                            "region_id": "r1",
                            "summary": "Duplication observation.",
                            "feature_scope": {"features": ["__dataset__"]},
                            "evidence_refs": ["e1"],
                        }
                    ],
                    "preserved_weak_signals": [],
                    "contradictions": [],
                    "unresolved_tensions": [],
                },
            },
            "budget_rules": {"max_steps": 4, "max_retries": 0},
        },
        batch_id="b1",
        round_id="round_001",
        llm_callable=lambda _: next(scripted),
        log_dir=str(agg_worker_logs),
    )
    worker_dir = Path(wb["artifact_paths"]["component_run_path"]).parent

    normalized = build_normalized_inputs(
        {"batch_id": "b1", "round_id": "round_001", "hypothesis_id": "h1", "worker_results": [wb["worker_result"]]},
        expected_task_ids=["task-1"],
        source_run_dirs=[str(worker_dir)],
        planner_strategy=planner_strategy,
        worker_tasks=[
            {
                "task_id": "task-1",
                "task_scope": "Check dataset duplication.",
                "allowed_actions": ["duplication_verification"],
                "local_context_refs": ["e1"],
                "stop_conditions": ["Stop once duplicate_ratio observed."],
            }
        ],
    )
    assert normalized["strategic_objective"] == planner_strategy["strategic_objective"]
    assert normalized["task_context"][0]["task_scope"] == "Check dataset duplication."
    assert "duplicate_ratio" in normalized["verified_tool_metrics"]["task-1_step_03"]["metrics"]

    # Final batch report round_input_resolver extracts task_scope & observation metrics/signals
    router_path = tmp_path / "router_run.json"
    router_path.write_text(
        json.dumps(
            {
                "parsed_output": {
                    "worker_tasks": [
                        {
                            "task_id": "task-1",
                            "task_scope": "Check dataset duplication.",
                            "allowed_actions": ["duplication_verification"],
                            "local_context_refs": ["e1"],
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    resolved = resolve_round_report_context(
        round_manifest={
            "batch_id": "b1",
            "round_id": "round_001",
            "round_index": 1,
            "selected_hypothesis_ids": ["h1"],
            "hypothesis_runs": [
                {"hypothesis_id": "h1", "router_run_path": str(router_path), "task_ids": ["task-1"]}
            ],
        },
        canonical_state={
            "batch_id": "b1",
            "state_version": 1,
            "structural_substrate": {},
            "interpretive_hypotheses": [],
            "revision_log": [],
        },
        round_bundles={"worker_bundles": [wb]},
    )
    planned = resolved["investigation_objectives"]["worker_tasks_planned"][0]
    assert planned["question"] == "Check dataset duplication."
    assert planned["feature_focus"] == ["e1"]
    assert planned["assigned_tools"] == ["duplication_verification"]

    tool_exec = resolved["round_evidence"]["tool_executions"][0]
    assert "duplicate_ratio" in tool_exec["metrics"]
    assert isinstance(tool_exec["signals"], list) and len(tool_exec["signals"]) > 0


def test_worker_dynamic_memory_and_feature_summaries_window(tmp_path: Path):
    """Workstream 4: Worker maintains dynamic memory and FEATURE_SUMMARIES through step 3."""
    csv_path = tmp_path / "worker_data.csv"
    df = pd.DataFrame(
        {
            "src_bytes": [10, 12, 11, 13, 900, 910, 920, 930],
            "dst_port": [80, 80, 80, 80, 4444, 4444, 4444, 4444],
            "Label": ["BENIGN"] * 4 + ["ATTACK"] * 4,
        }
    )
    df.to_csv(csv_path, index=False)
    cfg = create_custom_dataset_config(csv_path.name, "Label", ["BENIGN"])

    worker_task = {
        "task_id": "task-mem-1",
        "hypothesis_id": "h1",
        "task_scope": "Verify dst_port shortcut status.",
        "allowed_actions": ["shortcut_verification"],
        "local_context_refs": ["e1"],
        "stop_conditions": ["Stop when verified."],
    }
    runtime_refs = {
        "tool_handles": {},
        "dataset_handles": {
            "dataset_path": str(csv_path),
            "dataset_config": serialize_dataset_config(cfg),
            "semantic_substrate": {
                "compressed_regions": [
                    {
                        "region_id": "r-port",
                        "summary": "dst_port strongly separates classes.",
                        "feature_scope": {"features": ["dst_port", "src_bytes"]},
                        "evidence_refs": ["e1"],
                    }
                ],
                "preserved_weak_signals": [],
                "contradictions": [],
                "unresolved_tensions": [],
            },
        },
        "budget_rules": {"max_steps": 8, "max_retries": 0},
    }

    prompts_seen: list[str] = []

    def _scripted_llm(prompt: str) -> str:
        prompts_seen.append(prompt)
        step = len(prompts_seen)
        if step in {1, 2}:
            return json.dumps({"decision": "continue", "reasoning": f"Strategy note from step {step}."})
        if step == 3:
            return json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Verify dst_port directly.",
                    "actions": [
                        {
                            "action_class": "shortcut_verification",
                            "context_ref": "e1",
                            "feature_name": "dst_port",
                        }
                    ],
                }
            )
        if step < 8:
            return json.dumps({"decision": "continue", "reasoning": f"Review step {step}."})
        return json.dumps(
            {
                "decision": "finish",
                "worker_result": {
                    "task_id": "task-mem-1",
                    "hypothesis_id": "h1",
                    "status": "completed",
                    "findings": ["dst_port achieved high cv_balanced_acc."],
                    "evidence_refs": ["task-mem-1_step_03"],
                    "contradictions": [],
                    "limitations": [],
                },
            }
        )

    bundle = run_worker(
        worker_task,
        runtime_refs,
        batch_id="b-mem",
        round_id="r-mem",
        llm_callable=_scripted_llm,
        log_dir=str(tmp_path / "logs"),
    )

    assert bundle["component_run"]["validation_ok"] is True
    assert "FEATURE_SUMMARIES" in prompts_seen[0]
    assert "FEATURE_SUMMARIES" in prompts_seen[2]  # step 3 (evidence_acquisition_1) keeps FEATURE_SUMMARIES
    assert "FEATURE_SUMMARIES" not in prompts_seen[3]  # step 4 drops FEATURE_SUMMARIES
    assert "ACTION BUDGET UTILIZATION" not in prompts_seen[2]
    assert "Strategy note from step 2." in prompts_seen[2]  # dynamic current_strategy propagated!
    assert '"dst_port"' in prompts_seen[3].split('"verified_targets":')[1].split("]")[0]


def test_judge_infilteration_spelling_and_auditor_repair(tmp_path: Path):
    """Workstream 5: Judge matches Infilteration spelling & Final Batch Auditor repairs invalid ref."""
    assert _resolve_phenomenon("Thursday-WorkingHours-Afternoon-Infilteration.pcap_ISCX.csv") == "infiltration"

    batch_id = "audit-repair-batch"
    substrate = build_semantic_substrate(
        substrate_id="sub-1",
        batch_id=batch_id,
        compressed_regions=[
            build_region(
                region_id="region-1",
                region_kind="dependency_region",
                status="broad_unvalidated",
                summary="src_bytes and dst_bytes show strong coupling.",
                feature_scope=build_feature_scope(
                    features=["src_bytes", "dst_bytes"],
                    feature_groups=["flow_size"],
                    locality=build_locality_descriptor(
                        scope_type="partition_global",
                        scope_value=batch_id,
                        localized=False,
                        notes=["Global dependency."],
                    ),
                ),
                evidence_refs=["e1"],
            )
        ],
        preserved_weak_signals=[],
        contradictions=[],
        unresolved_tensions=[],
    )
    hyp_set = build_hypothesis_set(
        analysis_id="an-1",
        batch_id=batch_id,
        hypotheses=[
            build_hypothesis(
                hypothesis_id="h1",
                summary="Coupled features may act as a shortcut.",
                evidence_refs=["e1"],
                open_questions=["Is coupling local?"],
            )
        ],
    )
    state_dict = init_canonical_batch_state(
        batch_id=batch_id,
        structural_substrate=substrate,
        hypothesis_set=hyp_set,
    ).to_dict()
    sm_bundle = run_state_manager(
        state_dict,
        {
            "batch_id": batch_id,
            "round_id": "round_001",
            "hypothesis_id": "h1",
            "merged_findings": ["Observed coupling on src_bytes."],
            "evidence_refs": ["e1"],
            "preserved_contradictions": [],
            "open_gaps": ["Need partition transfer check."],
            "update_focus": "Preserve open gap.",
        },
        llm_callable=lambda _: json.dumps(
            {
                "state_delta_record": {
                    "batch_id": batch_id,
                    "round_id": "round_001",
                    "hypothesis_id": "h1",
                    "summary": "Coupled features show local dependence with open transfer uncertainty.",
                    "status": "active",
                    "evidence_refs": ["e1"],
                    "preserved_contradictions": [],
                    "open_gaps": ["Need partition transfer check."],
                    "merged_findings": ["Observed coupling on src_bytes."],
                    "update_focus": "Preserve open gap.",
                    "applied_updates": [
                        {"field": "summary", "reason": "Preserved observed coupling and open transfer gap."}
                    ],
                }
            }
        ),
        log_dir=str(tmp_path / "sm_logs"),
    )

    calls: list[str] = []

    def _repairing_auditor(prompt: str) -> str:
        calls.append(prompt)
        if len(calls) == 1:
            return json.dumps(
                {
                    "debugging_audit_report": {
                        "batch_id": batch_id,
                        "trajectory_summary": "Round 1 inspected h1.",
                        "hypothesis_summary": "h1 remained partially absorbed with open gap.",
                        "surviving_contradictions": [],
                        "open_pressures": ["Transfer gap remains open."],
                        "failure_summary": "Bounded run.",
                        "traceability_refs": [],
                    }
                }
            )
        return json.dumps(
            {
                "debugging_audit_report": {
                    "batch_id": batch_id,
                    "trajectory_summary": "Round 1 inspected h1.",
                    "hypothesis_summary": "h1 remained partially absorbed with open gap.",
                    "surviving_contradictions": [],
                    "open_pressures": ["Transfer gap remains open."],
                    "failure_summary": "Bounded run.",
                    "traceability_refs": ["e1"],
                }
            }
        )

    audit_bundle = run_final_batch_auditor(
        sm_bundle,
        is_final_batch=True,
        llm_callable=_repairing_auditor,
        log_dir=str(tmp_path / "audit_logs"),
        max_retries=1,
    )

    assert len(calls) == 2
    assert "REPAIR_NOTE:" in calls[1]
    assert "VALID_TRACEABILITY_REFS" in calls[1]
    assert audit_bundle["component_run"]["validation_ok"] is True
    assert audit_bundle["component_run"]["report_committed"] is True
    assert audit_bundle["runtime_metrics"]["retries_used"] == 1


def test_router_repair_recovers_from_bad_ref_and_long_scope(tmp_path: Path):
    """BUG-006: Router recovers on bounded retry when attempt 0 has __dataset__ ref or >280 chars."""
    from router.runner import run_router

    planner_strategy = {
        "strategy_id": "strat-h1",
        "hypothesis_id": "h1",
        "strategic_objective": "Check dataset duplication.",
        "key_checks": ["Check row duplication across dataset."],
        "success_criteria": ["Duplicate ratio quantified."],
        "router_constraints": ["Stay in scope."],
    }
    router_ctx = {
        "related_substrate_refs": ["e1"],
        "tool_capability_refs": ["duplication_analysis", "shortcut_analysis"],
        "execution_budget": {"max_worker_steps": 8, "max_tasks": 2, "max_retries": 1},
        "guardrails": ["bounded_local_scope", "no_exact_tool_calls"],
    }

    router_calls: list[str] = []

    def _repairing_router(prompt: str) -> str:
        router_calls.append(prompt)
        if len(router_calls) == 1:
            return json.dumps(
                {
                    "batch_id": "b-router",
                    "round_id": "round_001",
                    "hypothesis_id": "h1",
                    "planner_strategy_id": "strat-h1",
                    "worker_tasks": [
                        {
                            "task_id": "task_1",
                            "hypothesis_id": "h1",
                            "task_scope": "x" * 290,
                            "allowed_actions": ["duplication_verification"],
                            "local_context_refs": ["__dataset__"],
                            "stop_conditions": ["Stop once verified."],
                        }
                    ],
                }
            )
        return json.dumps(
            {
                "batch_id": "b-router",
                "round_id": "round_001",
                "hypothesis_id": "h1",
                "planner_strategy_id": "strat-h1",
                "worker_tasks": [
                    {
                        "task_id": "task_1",
                        "hypothesis_id": "h1",
                        "task_scope": "Measure dataset-wide exact row duplication ratio.",
                        "allowed_actions": ["duplication_verification"],
                        "local_context_refs": ["e1"],
                        "stop_conditions": ["Stop once duplicate_ratio observed."],
                    }
                ],
            }
        )

    bundle = run_router(
        planner_strategy,
        router_ctx,
        batch_id="b-router",
        round_id="round_001",
        llm_callable=_repairing_router,
        log_dir=str(tmp_path / "router_logs"),
        max_retries=1,
    )

    assert len(router_calls) == 2
    assert "REPAIR_NOTE:" in router_calls[1]
    assert "VALID_LOCAL_CONTEXT_REFS" in router_calls[1]
    assert bundle["component_run"]["validation_ok"] is True
    assert bundle["runtime_metrics"]["retries_used"] == 1


def test_planner_long_key_check_warns_without_failing(tmp_path: Path):
    """Planner accepts key_checks entries over 240 chars with a warning instead of failing."""
    from planner.runner import run_planner

    ranking_decision = {
        "batch_id": "b-plan",
        "round_id": "round_001",
        "selected_hypothesis_ids": ["h1"],
        "deferred_hypothesis_ids": [],
    }
    selected_ctx = {
        "selected_hypotheses": [
            {
                "hypothesis_id": "h1",
                "summary": "Check shortcut risk on Destination Port.",
                "evidence_refs": ["e1"],
                "open_questions": ["Is Destination Port a shortcut?"],
                "current_status": "unresolved",
            }
        ]
    }
    planner_round_ctx = {
        "round_id": "round_001",
        "related_substrate_refs": ["e1"],
        "tool_capability_refs": ["shortcut_analysis"],
        "round_constraints": ["strategic_only"],
    }

    planner_calls: list[str] = []

    def _verbose_planner(prompt: str) -> str:
        planner_calls.append(prompt)
        return json.dumps(
            {
                "batch_id": "b-plan",
                "round_id": "round_001",
                "planner_strategies": [
                    {
                        "strategy_id": "strat-h1",
                        "hypothesis_id": "h1",
                        "strategic_objective": "Check Destination Port shortcut risk.",
                        "key_checks": ["x" * 260],
                        "success_criteria": ["Shortcut score observed."],
                        "router_constraints": ["Stay in scope."],
                    }
                ],
            }
        )

    bundle = run_planner(
        ranking_decision,
        selected_ctx,
        planner_round_ctx,
        llm_callable=_verbose_planner,
        log_dir=str(tmp_path / "planner_logs"),
        max_retries=1,
    )

    assert len(planner_calls) == 1
    assert bundle["component_run"]["validation_ok"] is True
    assert bundle["runtime_metrics"]["retries_used"] == 0
    assert any(
        "exceeds recommended 240 characters" in w["message"]
        for w in bundle["validation_report"]["output_validation"]["warnings"]
    )


def test_planner_repair_recovers_from_empty_key_checks(tmp_path: Path):
    """Planner recovers on bounded retry when a required list field like key_checks is empty."""
    from planner.runner import run_planner

    ranking_decision = {
        "batch_id": "b-plan",
        "round_id": "round_001",
        "selected_hypothesis_ids": ["h1"],
        "deferred_hypothesis_ids": [],
    }
    selected_ctx = {
        "selected_hypotheses": [
            {
                "hypothesis_id": "h1",
                "summary": "Check shortcut risk on Destination Port.",
                "evidence_refs": ["e1"],
                "open_questions": ["Is Destination Port a shortcut?"],
                "current_status": "unresolved",
            }
        ]
    }
    planner_round_ctx = {
        "round_id": "round_001",
        "related_substrate_refs": ["e1"],
        "tool_capability_refs": ["shortcut_analysis"],
        "round_constraints": ["strategic_only"],
    }

    planner_calls: list[str] = []

    def _repairing_planner(prompt: str) -> str:
        planner_calls.append(prompt)
        if len(planner_calls) == 1:
            return json.dumps(
                {
                    "batch_id": "b-plan",
                    "round_id": "round_001",
                    "planner_strategies": [
                        {
                            "strategy_id": "strat-h1",
                            "hypothesis_id": "h1",
                            "strategic_objective": "Check Destination Port shortcut risk.",
                            "key_checks": [],
                            "success_criteria": ["Shortcut score observed."],
                            "router_constraints": ["Stay in scope."],
                        }
                    ],
                }
            )
        return json.dumps(
            {
                "batch_id": "b-plan",
                "round_id": "round_001",
                "planner_strategies": [
                    {
                        "strategy_id": "strat-h1",
                        "hypothesis_id": "h1",
                        "strategic_objective": "Check Destination Port shortcut risk.",
                        "key_checks": ["Assess Destination Port predictive leverage."],
                        "success_criteria": ["Shortcut score observed."],
                        "router_constraints": ["Stay in scope."],
                    }
                ],
            }
        )

    bundle = run_planner(
        ranking_decision,
        selected_ctx,
        planner_round_ctx,
        llm_callable=_repairing_planner,
        log_dir=str(tmp_path / "planner_logs_repair"),
        max_retries=1,
    )

    assert len(planner_calls) == 2
    assert "REPAIR_NOTE:" in planner_calls[1]
    assert "key_checks must be a non-empty list of strings" in planner_calls[1]
    assert bundle["component_run"]["validation_ok"] is True
    assert bundle["runtime_metrics"]["retries_used"] == 1


