import json
from pathlib import Path

from atlas.components.aggregation.contracts import build_aggregation_handoff
from atlas.components.critic.runner import run_critic
from atlas.components.critic.runtime_artifacts import load_critic_bundle
from atlas.components.investigation_analysis.contracts import build_hypothesis, build_hypothesis_set
from atlas.components.semantic_extraction.contracts import (
    build_feature_scope,
    build_locality_descriptor,
    build_region,
    build_semantic_substrate,
)
from atlas.runtime.state.store import init_canonical_batch_state
from atlas.components.state_manager.runner import run_state_manager


def _build_initial_state() -> dict[str, object]:
    semantic_substrate = build_semantic_substrate(
        substrate_id="substrate-001",
        batch_id="batch-001",
        compressed_regions=[
            build_region(
                region_id="region-1",
                region_kind="dependency_region",
                status="broad_unvalidated",
                summary="src_bytes and dst_bytes move together in the global slice.",
                feature_scope=build_feature_scope(
                    features=["src_bytes", "dst_bytes"],
                    feature_groups=["flow_size"],
                    locality=build_locality_descriptor(
                        scope_type="partition_global",
                        scope_value="batch-001",
                        localized=False,
                        notes=["Global dependency signal."],
                    ),
                ),
                evidence_refs=["region-e1"],
            )
        ],
        preserved_weak_signals=[],
        contradictions=[],
        unresolved_tensions=[],
    )
    hypothesis_set = build_hypothesis_set(
        analysis_id="analysis-001",
        batch_id="batch-001",
        hypotheses=[
            build_hypothesis(
                hypothesis_id="hyp-1",
                summary="The dependency may reflect a shortcut-compatible framing.",
                evidence_refs=["region-e1"],
                open_questions=[
                    "Need to verify whether the dependency stays local."],
            )
        ],
    )
    return init_canonical_batch_state(
        batch_id="batch-001",
        structural_substrate=semantic_substrate,
        hypothesis_set=hypothesis_set,
    ).to_dict()


def _build_aggregation_handoff() -> dict[str, object]:
    return build_aggregation_handoff(
        batch_id="batch-001",
        round_id="round-001",
        hypothesis_id="hyp-1",
        merged_findings=[
            "The dependency signal remained visible in the targeted local slice."],
        evidence_refs=["task-hyp-1-1_step_01"],
        preserved_contradiction_ids=["contr_0"],
        contradiction_lookup={
            "contr_0": "Current local evidence still conflicts with the broader dependency framing.",
        },
        open_gaps=["Need one more counter-check before closing the framing."],
        update_focus="Carry forward the dependency framing without collapsing the remaining contradiction.",
    )


def _build_state_manager_bundle(tmp_path: Path) -> dict[str, object]:
    state_manager_responses = iter(
        [
            json.dumps(
                {
                    "state_delta_record": {
                        "batch_id": "batch-001",
                        "round_id": "round-001",
                        "hypothesis_id": "hyp-1",
                        "summary": "The dependency framing remains active after local verification, but the contradiction is still unresolved.",
                        "status": "active",
                        "evidence_refs": ["region-e1", "task-hyp-1-1_step_01"],
                        "preserved_contradictions": [
                            "Current local evidence still conflicts with the broader dependency framing."
                        ],
                        "open_gaps": [
                            "Need to verify whether the dependency stays local.",
                            "Need one more counter-check before closing the framing.",
                        ],
                        "merged_findings": [
                            "The dependency signal remained visible in the targeted local slice."
                        ],
                        "update_focus": "Carry forward the dependency framing without collapsing the remaining contradiction.",
                        "applied_updates": [
                            {
                                "field": "summary",
                                "reason": "The aggregation handoff strengthened the current framing without resolving the contradiction."
                            }
                        ],
                    }
                }
            )
        ]
    )
    return run_state_manager(
        _build_initial_state(),
        _build_aggregation_handoff(),
        llm_callable=lambda prompt_text: next(state_manager_responses),
        model_name="gpt-4.1-mini",
        log_dir=str(tmp_path / "state_manager_runs"),
    )


def _run_critic(tmp_path: Path, response_payload: dict[str, object], *, is_final_round: bool = False) -> dict[str, object]:
    state_manager_bundle = _build_state_manager_bundle(tmp_path)
    responses = iter([json.dumps(response_payload)])
    return run_critic(
        state_manager_bundle,
        llm_callable=lambda prompt_text: next(responses),
        model_name="gpt-4.1-mini",
        log_dir=str(tmp_path / "critic_runs"),
        round_component_bundles={"planner": {}, "hypothesis_ranking": {}},
        is_final_round=is_final_round,
    )


def test_run_critic_persists_observations_payload(tmp_path: Path):
    bundle = _run_critic(
        tmp_path,
        {
            "batch_id": "batch-001",
            "round_id": "round-001",
            "critic_observations": [
                {
                    "observation_id": "obs_001",
                    "observation_type": "productive_active_line",
                    "target_module": "planner",
                    "priority": "high",
                    "hypothesis_ids": ["hyp-1"],
                    "rationale": "The current line is still producing useful state change.",
                    "guidance": "Human-readable note for review.",
                    "prompt_snippet": "Consider continuing the productive line before widening scope.",
                }
            ],
        },
    )

    assert bundle["component_run"]["status"] == "ok"
    assert bundle["component_run"]["observation_count"] == 1
    assert bundle["component_run"]["observations_committed"] is True
    assert bundle["runtime_metrics"]["observation_count"] == 1
    assert bundle["runtime_metrics"]["observations_committed"] is True
    assert bundle["validation_report"]["critic_observations_validation"]["ok"] is True
    assert "SEMANTIC_LANDSCAPE:" in bundle["prompt_text"]
    assert "INVESTIGATION_HISTORY (PRIMARY):" in bundle["prompt_text"]
    assert Path(bundle["artifact_paths"]["critic_observations_path"]).exists()
    assert Path(bundle["artifact_paths"]["critic_observations_path"]).exists()

    loaded = load_critic_bundle(
        Path(bundle["artifact_paths"]["component_run_path"]).parent)
    assert loaded["critic_observations"]["batch_id"] == "batch-001"
    assert loaded["critic_observations"]["critic_observations"][0]["target_module"] == "planner"
    assert loaded["critic_observations"]["critic_observations"][0]["observation_id"] == "obs_001"


def test_run_critic_skips_final_round_before_calling_llm(tmp_path: Path):
    llm_called = {"value": False}

    def _unexpected_call(prompt_text: str) -> str:
        llm_called["value"] = True
        return "{}"

    state_manager_bundle = _build_state_manager_bundle(tmp_path)
    bundle = run_critic(
        state_manager_bundle,
        llm_callable=_unexpected_call,
        model_name="gpt-4.1-mini",
        log_dir=str(tmp_path / "critic_runs"),
        is_final_round=True,
        skip_final_round=True,
    )

    assert bundle["component_run"]["status"] == "skipped"
    assert bundle["component_run"]["observation_count"] == 0
    assert bundle["validation_report"]["ok"] is True
    assert bundle["validation_report"]["final_round_gate"]["status"] == "skipped_final_round"
    assert bundle["prompt_text"] == ""
    assert bundle["critic_observations_payload"] == {}
    assert llm_called["value"] is False


def test_run_critic_rejects_unknown_hypothesis_id(tmp_path: Path):
    bundle = _run_critic(
        tmp_path,
        {
            "batch_id": "batch-001",
            "round_id": "round-001",
            "critic_observations": [
                {
                    "observation_id": "obs_001",
                    "observation_type": "productive_active_line",
                    "target_module": "planner",
                    "priority": "high",
                    "hypothesis_ids": ["missing-hypothesis"],
                    "rationale": "The line still seems productive.",
                    "guidance": "Review the active line.",
                    "prompt_snippet": "Consider the active line again.",
                }
            ],
        },
    )

    assert bundle["component_run"]["status"] == "error"
    assert bundle["validation_report"]["critic_observations_validation"]["ok"] is False
    assert any(
        "Unknown hypothesis_id" in error["message"]
        for error in bundle["validation_report"]["critic_observations_validation"]["errors"]
    )


def test_run_critic_normalizes_legacy_payloads(tmp_path: Path):
    bundle = _run_critic(
        tmp_path,
        {
            "batch_id": "batch-001",
            "round_id": "round-001",
            "critic_observations": [
                {
                    "observation_id": "obs_legacy_001",
                    "observation_type": "productive_active_line",
                    "target_module": "planner",
                    "priority": "high",
                    "hypothesis_ids": ["hyp-1"],
                    "rationale": "Aggregation is carrying contradiction pressure forward without narrowing the next check enough.",
                    "guidance": "Keep the next round focused on one explicit contradiction-closing check before widening scope again.",
                    "prompt_snippet": "Keep the next round focused on one explicit contradiction-closing check before widening scope again.",
                }
            ],
        },
    )

    assert bundle["component_run"]["status"] == "ok"
    assert bundle["validation_report"]["critic_observations_validation"]["ok"] is True
    assert bundle["critic_observations_payload"]["critic_observations"][0]["target_module"] == "planner"
    assert bundle["critic_observations_payload"]["critic_observations"][0]["prompt_snippet"].startswith(
        "Keep the next round")


def test_run_critic_warns_on_long_fields_and_extra_observations(tmp_path: Path):
    obs_template = {
        "observation_type": "productive_active_line",
        "target_module": "planner",
        "priority": "high",
        "hypothesis_ids": ["hyp-1"],
        "rationale": "r" * 280,
        "guidance": "Keep the next round focused on one check.",
        "prompt_snippet": "p" * 210,
    }
    observations = [
        {**obs_template, "observation_id": f"obs_warn_{idx}"}
        for idx in range(4)
    ]
    bundle = _run_critic(
        tmp_path,
        {
            "batch_id": "batch-001",
            "round_id": "round-001",
            "critic_observations": observations,
        },
    )

    assert bundle["component_run"]["status"] == "ok"
    val = bundle["validation_report"]["critic_observations_validation"]
    assert val["ok"] is True
    messages = [w["message"] for w in val["warnings"]]
    assert any("exceeds recommended 3 items" in m for m in messages)
    assert any("rationale exceeds recommended" in m for m in messages)
    assert any("prompt_snippet exceeds recommended" in m for m in messages)


def test_run_critic_computes_multi_round_history_deltas_and_coverage(tmp_path: Path):
    prior_state = {
        "batch_id": "batch-001",
        "state_version": 2,
        "structural_substrate": _build_initial_state()["structural_substrate"],
        "interpretive_hypotheses": [
            {
                "hypothesis_id": "hyp-1",
                "summary": "Initial hyp-1 summary.",
                "status": "active",
                "evidence_refs": ["region-e1"],
                "open_gaps": ["gap-a", "gap-b"],
                "preserved_contradictions": [],
                "merged_findings": ["finding-1"],
                "update_focus": "round 1 focus",
                "last_updated_round": "round-001",
                "revision_count": 1,
            },
            {
                "hypothesis_id": "hyp-2",
                "summary": "Untouched hyp-2 summary.",
                "status": "unresolved",
                "evidence_refs": ["region-e1"],
                "open_gaps": ["gap-c"],
                "preserved_contradictions": [],
                "merged_findings": [],
                "update_focus": "",
                "last_updated_round": "",
                "revision_count": 0,
            },
        ],
        "revision_log": [],
    }
    updated_state = {
        "batch_id": "batch-001",
        "state_version": 4,
        "structural_substrate": prior_state["structural_substrate"],
        "interpretive_hypotheses": [
            {
                **prior_state["interpretive_hypotheses"][0],
                "open_gaps": ["gap-b", "gap-new"],
                "merged_findings": ["finding-1", "finding-2", "finding-3"],
                "last_updated_round": "round-002",
                "revision_count": 2,
            },
            prior_state["interpretive_hypotheses"][1],
        ],
        "revision_log": [],
    }
    state_manager_bundle = {
        "component_run": {
            "component": "state_manager",
            "batch_id": "batch-001",
            "round_id": "round-002",
            "hypothesis_id": "hyp-1",
            "status": "ok",
            "validation_ok": True,
            "state_committed": True,
            "previous_state_version": 3,
            "new_state_version": 4,
            "component_run_path": str(tmp_path / "sm" / "component_run.json"),
        },
        "state_manager_context": {
            "target_hypothesis": updated_state["interpretive_hypotheses"][0],
        },
        "aggregation_handoff": {"batch_id": "batch-001", "round_id": "round-002", "hypothesis_id": "hyp-1"},
        "state_update_result": {"applied_updates": [{"field": "open_gaps", "reason": "Resolved gap-a."}], "remaining_open_gaps": ["gap-b", "gap-new"]},
        "updated_batch_state": updated_state,
        "artifact_paths": {"component_run_path": str(tmp_path / "sm" / "component_run.json")},
    }
    round_component_bundles = {
        "hypothesis_ranking": {
            "candidate_hypotheses": {"candidate_hypotheses": [{"hypothesis_id": "hyp-1"}, {"hypothesis_id": "hyp-2"}]},
            "parsed_output": {"selected_hypothesis_ids": ["hyp-1"]},
        },
        "planner": {},
        "worker": [
            {
                "component_run": {"task_id": "hyp-1-t1", "status": "ok", "result_committed": True},
                "runtime_metrics": {"tool_event_count": 2, "failure_event_count": 0, "termination_cause": "model_finish"},
                "tool_events": [
                    {"tool_name": "distribution_analysis", "action": {"feature_name": "src_bytes"}},
                    {"tool_name": "distribution_analysis", "action": {"feature_name": "src_bytes"}},
                ],
            }
        ],
    }
    response = {
        "batch_id": "batch-001",
        "round_id": "round-002",
        "critic_observations": [
            {
                "observation_id": "obs_rot_001",
                "observation_type": "underexplored_hypothesis",
                "target_module": "hypothesis_ranking",
                "priority": "high",
                "hypothesis_ids": ["hyp-2"],
                "rationale": "hyp-1 ran twice while hyp-2 stayed unselected across both rounds.",
                "guidance": "Rotate budget toward hyp-2 next round.",
                "prompt_snippet": "Allocate a slot to never-selected hyp-2 next round.",
            }
        ],
    }
    bundle = run_critic(
        state_manager_bundle,
        llm_callable=lambda prompt_text: json.dumps(response),
        model_name="gpt-4.1-mini",
        log_dir=str(tmp_path / "critic_runs"),
        round_component_bundles=round_component_bundles,
        prior_state=prior_state,
        prior_round_histories=[
            {
                "round_id": "round-001",
                "selected_hypothesis_ids": ["hyp-1"],
                "candidate_hypothesis_ids": ["hyp-1", "hyp-2"],
                "state_version_start": 1,
                "state_version_end": 2,
            }
        ],
    )

    assert bundle["component_run"]["status"] == "ok"
    assert bundle["validation_report"]["input_validation"]["ok"] is True
    assert [entry["round_id"] for entry in bundle["investigation_history"]] == ["round-001", "round-002"]
    assert bundle["investigation_history"][1]["state_version_start"] == 2
    assert bundle["investigation_history"][1]["state_version_end"] == 4
    assert [entry["round_id"] for entry in bundle["ranking_history"]] == ["round-001", "round-002"]

    outcome = bundle["investigation_outcomes"][0]
    assert outcome["revision_delta"] == 1
    assert outcome["new_findings_count"] == 2
    assert outcome["resolved_gaps_count"] == 1

    assert "ACTIVE_HYPOTHESIS_GAPS:" in bundle["prompt_text"]
    assert "gap-c" in bundle["prompt_text"]
    assert "CUMULATIVE_COVERAGE_AND_MEMORY:" in bundle["prompt_text"]
    assert '"hyp-2"' in bundle["prompt_text"]
    assert "unused_enabled_tools" in bundle["prompt_text"]
    assert "TARGET MODULE RESPONSIBILITIES" in bundle["prompt_text"]
