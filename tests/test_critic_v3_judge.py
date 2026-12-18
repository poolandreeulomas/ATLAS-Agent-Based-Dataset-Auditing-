"""Tests for Critic v3 (LLM-as-a-Judge): Phases 1, 2, and 3."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from atlas.components.critic.contracts import SCHEMA_VERSION
from atlas.components.critic.input_resolver import build_critic_context
from atlas.components.critic.runner import run_critic
from atlas.components.critic.runtime_artifacts import load_critic_bundle
from atlas.components.critic.validator import validate_critic_v3_payload
from atlas.components.hypothesis_ranking.parser import parse_hypothesis_ranking_response
from atlas.components.planner.parser import parse_planner_response
from atlas.components.reporting.prompt_builder import build_final_batch_report_prompt
from atlas.components.reporting.round_input_resolver import resolve_round_report_context
from atlas.components.router.parser import parse_router_response
from atlas.components.router.prompt_builder import build_router_prompt
from atlas.components.state_manager.prompt_builder import build_state_manager_prompt
from atlas.runtime.partition import round_executor
from atlas.runtime.partition.batch_evidence_store import BatchEvidenceStore
from atlas.runtime.partition.context_builder import build_critic_guidance_context
from atlas.runtime.state.store import init_canonical_batch_state


def _sample_v3_inter_round(
    *,
    batch_id: str = "batch-1",
    round_id: str = "round-002",
    round_verdict: str = "CONTINUE",
    directives: list[dict[str, Any]] | None = None,
    prior_assessments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "batch_id": batch_id,
        "round_id": round_id,
        "mode": "inter_round",
        "rubric": {
            "substantive_progress": {"verdict": "CONCERN", "rationale": "h1 added findings but reworded gap."},
            "epistemic_calibration": {"verdict": "PASS", "rationale": "Claims match digest numbers."},
            "inquiry_and_routing": {"verdict": "FAIL", "rationale": "Router omitted conditional_contribution_verification."},
            "coverage_and_opportunity_cost": {"verdict": "CONCERN", "rationale": "h3 still unselected."},
            "closure_discipline": {"verdict": "PASS", "rationale": "h2 properly supported."},
        },
        "round_verdict": round_verdict,
        "round_verdict_rationale": "One untested hypothesis remains with discriminating checks available.",
        "directives": directives if directives is not None else [
            {
                "directive_id": "d_001",
                "target_module": "hypothesis_ranking",
                "action": "rotate_in",
                "priority": "high",
                "hypothesis_ids": ["h3"],
                "tool_names": [],
                "feature_names": [],
                "cited_refs": ["h3"],
                "rationale": "h3 has never been selected after 2 rounds.",
                "instruction": "Select h3 in the next round to evaluate row-order leakage.",
            },
            {
                "directive_id": "d_002",
                "target_module": "planner",
                "action": "sharpen_discriminator",
                "priority": "medium",
                "hypothesis_ids": ["h1"],
                "tool_names": ["conditional_feature_analysis"],
                "feature_names": ["Destination Port"],
                "cited_refs": ["call_1"],
                "rationale": "Minor wording improvement.",
                "instruction": "Use conditional_feature_analysis on Destination Port.",
            },
            {
                "directive_id": "d_003",
                "target_module": "router",
                "action": "broaden_allowed_actions",
                "priority": "high",
                "hypothesis_ids": ["h1"],
                "tool_names": ["conditional_feature_analysis"],
                "feature_names": ["Destination Port"],
                "cited_refs": ["call_1"],
                "rationale": "Router dropped conditional check requested by router_constraints.",
                "instruction": "Include conditional_contribution_verification in allowed_actions for h1.",
            },
        ],
        "prior_directive_assessments": prior_assessments or [],
    }


def _sample_state_and_bundle(tmp_path: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], BatchEvidenceStore]:
    substrate = {
        "substrate_id": "sub-1",
        "batch_id": "batch-1",
        "compressed_regions": [
            {"region_id": "reg_port", "region_kind": "concentration_region", "status": "broad_unvalidated"},
            {"region_id": "reg_order", "region_kind": "topology_motif_region", "status": "broad_unvalidated"},
        ],
    }
    prior_state = {
        "batch_id": "batch-1",
        "state_version": 1,
        "structural_substrate": substrate,
        "interpretive_hypotheses": [
            {
                "hypothesis_id": "h1",
                "summary": "Port concentration hypothesis (initial).",
                "status": "active",
                "evidence_refs": ["reg_port"],
                "open_gaps": ["Check whether Destination Port still dominates after conditioning on Flow Duration."],
                "preserved_contradictions": [],
                "merged_findings": ["Destination Port has high cardinality skew."],
                "update_focus": "",
                "last_updated_round": "round-001",
                "revision_count": 1,
            },
            {
                "hypothesis_id": "h2",
                "summary": "Duplicate rows already confirmed.",
                "status": "supported",
                "evidence_refs": ["reg_port"],
                "open_gaps": ["Residual gap that should be ignored because status is terminal."],
                "preserved_contradictions": [],
                "merged_findings": ["11.8% exact duplicate rows."],
                "update_focus": "",
                "last_updated_round": "round-001",
                "revision_count": 1,
            },
            {
                "hypothesis_id": "h3",
                "summary": "Potential row-order leakage across capture windows.",
                "status": "unresolved",
                "evidence_refs": ["reg_order"],
                "open_gaps": ["Run Wald-Wolfowitz test."],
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
        **prior_state,
        "state_version": 2,
        "interpretive_hypotheses": [
            {
                **prior_state["interpretive_hypotheses"][0],
                "summary": "Port concentration hypothesis (updated).",
                "evidence_refs": ["reg_port", "call_1"],
                "open_gaps": ["Verify whether Destination Port stays dominant when conditioning on Flow Duration."],
                "preserved_contradictions": ["Heartbleed class has only n=11 samples."],
                "merged_findings": [
                    "Destination Port has high cardinality skew.",
                    "Destination Port shortcut balanced accuracy is 0.94 on raw rows.",
                ],
                "last_updated_round": "round-002",
                "revision_count": 2,
            },
            prior_state["interpretive_hypotheses"][1],
            prior_state["interpretive_hypotheses"][2],
        ],
    }
    sm_path = tmp_path / "sm" / "component_run.json"
    sm_bundle = {
        "component_run": {
            "component": "state_manager",
            "batch_id": "batch-1",
            "round_id": "round-002",
            "hypothesis_id": "h1",
            "status": "ok",
            "validation_ok": True,
            "state_committed": True,
            "previous_state_version": 1,
            "new_state_version": 2,
            "component_run_path": str(sm_path),
        },
        "state_manager_context": {"target_hypothesis": updated_state["interpretive_hypotheses"][0]},
        "aggregation_handoff": {"batch_id": "batch-1", "round_id": "round-002", "hypothesis_id": "h1"},
        "state_update_result": {
            "applied_updates": [{"field": "merged_findings", "reason": "Added shortcut result."}],
            "remaining_open_gaps": updated_state["interpretive_hypotheses"][0]["open_gaps"],
        },
        "updated_batch_state": updated_state,
        "artifact_paths": {"component_run_path": str(sm_path)},
    }
    store = BatchEvidenceStore()
    store.put(
        tool_name="shortcut_analysis",
        action_class="shortcut_verification",
        feature_name="Destination Port",
        related_feature_name=None,
        call_id="call_1",
        tool_result={
            "status": "ok",
            "observations": {
                "metrics": {"cv_balanced_acc": 0.94, "dedup_cv_balanced_acc": 0.91},
                "signals": ["strong_shortcut"],
                "support": {"n_per_class": {"BENIGN": 1000, "Heartbleed": 11}},
            },
        },
    )
    # Simulate a cache hit
    store.get("shortcut_analysis", "Destination Port")
    return prior_state, updated_state, sm_bundle, store


def test_batch_evidence_store_cumulative_coverage():
    store = BatchEvidenceStore()
    store.put(
        tool_name="shortcut_analysis",
        action_class="shortcut_verification",
        feature_name="sttl",
        related_feature_name=None,
        call_id="c1",
        tool_result={"status": "ok", "observations": {"metrics": {"cv_balanced_acc": 0.87}}},
    )
    store.get("shortcut_analysis", "sttl")
    store.put(
        tool_name="duplication_analysis",
        action_class="duplication_verification",
        feature_name="__dataset__",
        related_feature_name=None,
        call_id="c2",
        tool_result={"status": "ok", "observations": {"metrics": {"duplicate_ratio": 0.42}}},
    )
    cov = store.cumulative_coverage_summary()
    assert cov["unique_stored_facts"] == 2
    assert cov["tool_counts_by_name"]["shortcut_analysis"] == 2
    assert cov["unique_counts_by_tool"]["shortcut_analysis"] == 1
    assert cov["tool_counts_by_name"]["duplication_analysis"] == 1
    assert cov["touched_features"] == ["sttl"]
    assert cov["dataset_tools_status"] == {
        "duplication_analysis": True,
        "row_order_leakage_analysis": False,
    }
    assert store.known_call_ids() == {"c1", "c2"}


def test_critic_v3_dossier_includes_plan_routing_execution_and_terminal_status(tmp_path: Path):
    prior_state, _, sm_bundle, store = _sample_state_and_bundle(tmp_path)
    round_bundles = {
        "hypothesis_ranking": {
            "candidate_hypotheses": {"candidate_hypotheses": [{"hypothesis_id": "h1"}, {"hypothesis_id": "h3"}]},
            "parsed_output": {
                "selected_hypothesis_ids": ["h1"],
                "selection_rationales": [
                    {"hypothesis_id": "h1", "reason": "High shortcut salience."},
                    {"hypothesis_id": "h3", "reason": "Deferred due to budget."},
                ],
            },
        },
        "planner": {
            "parsed_output": {
                "planner_strategies": [
                    {
                        "strategy_id": "s1",
                        "hypothesis_id": "h1",
                        "strategic_objective": "Test conditional dominance of Destination Port.",
                        "key_checks": ["Run conditional_feature_analysis vs Flow Duration"],
                        "success_criteria": ["delta_acc < 0.05"],
                        "router_constraints": ["Must include conditional_contribution_verification"],
                    }
                ]
            }
        },
        "router": [
            {
                "component_run": {"hypothesis_id": "h1"},
                "parsed_output": {
                    "hypothesis_id": "h1",
                    "worker_tasks": [
                        {
                            "task_id": "t1",
                            "hypothesis_id": "h1",
                            "task_scope": "Check Destination Port shortcut.",
                            "allowed_actions": ["shortcut_verification"],
                            "local_context_refs": ["reg_port"],
                            "stop_conditions": ["Single shortcut score obtained"],
                        }
                    ],
                },
            }
        ],
        "worker": [
            {
                "component_run": {"task_id": "t1", "hypothesis_id": "h1", "status": "ok", "result_committed": True},
                "runtime_metrics": {"tool_event_count": 1, "failure_event_count": 0, "termination_cause": "model_finish"},
                "tool_events": [
                    {
                        "tool_name": "shortcut_analysis",
                        "call_id": "call_1",
                        "status": "ok",
                        "action": {"feature_name": "Destination Port"},
                    }
                ],
            }
        ],
    }

    ctx = build_critic_context(
        sm_bundle,
        round_component_bundles=round_bundles,
        prior_state=prior_state,
        round_index=2,
        max_rounds=3,
        selection_budget=1,
        batch_evidence_store=store,
        all_state_manager_bundles=[sm_bundle],
        global_aggregation_summary={"hypothesis_count": 3, "preserved_contradiction_count": 1},
        dataset_metadata={
            "is_single_class": False,
            "n_rows": 1011,
            "class_support": {"BENIGN": 1000, "Heartbleed": 11},
            "total_columns": 78,
            "overview_columns": 40,
            "valid_numeric_features": ["Destination Port", "Flow Duration"],
        },
    )

    # h2 is status="supported" (terminal) -> excluded from active_hypothesis_gaps
    active_ids = [item["hypothesis_id"] for item in ctx["active_hypothesis_gaps"]]
    assert "h2" not in active_ids
    assert "h1" in active_ids

    dossier = ctx["critic_dossier"]
    assert dossier["mode"] == "inter_round"
    assert dossier["world_and_budget"]["rounds_remaining"] == 1
    assert dossier["world_and_budget"]["class_support"]["Heartbleed"] == 11
    assert dossier["world_and_budget"]["columns"]["total"] == 78

    h1 = dossier["selected_hypothesis_dossiers"][0]
    assert h1["hypothesis_id"] == "h1"
    assert h1["ranking_reason"] == "High shortcut salience."
    assert h1["plan"]["router_constraints"] == ["Must include conditional_contribution_verification"]
    assert h1["routing"]["task_count"] == 1
    assert h1["routing"]["worker_tasks"][0]["allowed_actions"] == ["shortcut_verification"]
    assert "shortcut_analysis(Destination Port) -> ok [call_1]" in h1["execution_trace"][0]["tool_calls"][0]
    assert len(h1["state_delta"]["open_gaps"]["prior"]) == 1
    assert len(h1["state_delta"]["open_gaps"]["current"]) == 1
    assert "Heartbleed class has only n=11 samples." in h1["state_delta"]["preserved_contradictions"]
    assert len(h1["state_delta"]["new_findings"]) == 1
    assert h1["state_delta"]["applied_updates"][0]["field"] == "merged_findings"

    unselected = {u["hypothesis_id"]: u for u in dossier["unselected_and_closed_universe"]["hypotheses"]}
    assert unselected["h2"]["is_terminal"] is True
    assert unselected["h3"]["is_terminal"] is False
    assert unselected["h3"]["ranking_reason"] == "Deferred due to budget."
    assert dossier["cumulative_coverage_and_memory"]["source"] == "batch_evidence_store_cumulative"
    assert dossier["cumulative_coverage_and_memory"]["tool_counts_by_name"]["shortcut_analysis"] == 2
    assert "verified_feature_metrics" in dossier["verified_metrics_digest"] or "class_support" in dossier["verified_metrics_digest"]


def test_validate_v3_existence_only_and_grounding():
    payload = _sample_v3_inter_round(
        directives=[
            {
                "directive_id": "d_rt_bad",
                "target_module": "runtime",
                "action": "cooldown_hypothesis",
                "priority": "high",
                "hypothesis_ids": ["h1"],
                "tool_names": [],
                "feature_names": [],
                "cited_refs": [],
                "rationale": "Ungrounded cooldown.",
                "instruction": "Cooldown h1.",
            },
            {
                "directive_id": "d_rt_ok",
                "target_module": "runtime",
                "action": "reserve_rotation_slot",
                "priority": "high",
                "hypothesis_ids": ["h3"],
                "tool_names": ["neighborhood_consistency_analysis", "row_order_leakage_analysis"],
                "feature_names": [],
                "cited_refs": ["call_1"],
                "rationale": "Grounded rotation.",
                "instruction": "Use row_order_leakage_analysis and reserve slot for h3.",
            },
        ]
    )
    report, sanitized = validate_critic_v3_payload(
        payload,
        expected_batch_id="batch-1",
        expected_round_id="round-002",
        expected_mode="inter_round",
        known_hypothesis_ids={"h1", "h2", "h3"},
        known_refs={"call_1", "reg_port"},
        known_tool_names={"neighborhood_consistency_analysis", "row_order_leakage_analysis"},
        disabled_tools={"neighborhood_consistency_analysis"},
    )
    assert report["ok"] is True
    assert report["stats"]["dropped_ungrounded_runtime"] == 1
    assert len(sanitized["directives"]) == 1
    assert sanitized["directives"][0]["directive_id"] == "d_rt_ok"
    assert sanitized["directives"][0]["tool_names"] == ["row_order_leakage_analysis"]
    # Naming a tool should NOT trigger forbidden language hits in v3
    assert report["forbidden_language_hits"] == []


def test_run_critic_v3_retry_and_final_audit(tmp_path: Path):
    prior_state, _, sm_bundle, store = _sample_state_and_bundle(tmp_path)

    # Inter-round: first response invalid JSON, second valid v3
    responses = iter(["not json at all", json.dumps(_sample_v3_inter_round())])
    bundle = run_critic(
        sm_bundle,
        llm_callable=lambda _p: next(responses),
        log_dir=str(tmp_path / "critic_runs"),
        prior_state=prior_state,
        batch_evidence_store=store,
        max_retries=1,
    )
    assert bundle["component_run"]["status"] == "ok"
    assert bundle["component_run"]["schema_version"] == SCHEMA_VERSION
    assert bundle["runtime_metrics"]["retries_used"] == 1
    assert bundle["runtime_metrics"]["directive_count"] == 3
    assert len(bundle["critic_observations_payload"]["critic_observations"]) == 3
    assert Path(bundle["artifact_paths"]["critic_dossier_path"]).is_file()

    # Check critical-only filter via build_critic_guidance_context
    guidance = build_critic_guidance_context({
        "round_id": "round-002",
        "critic_run_path": bundle["artifact_paths"]["component_run_path"],
    })
    assert len(guidance["per_module"]["hypothesis_ranking"]["active_directives"]) == 1
    # Planner directive d_002 is priority="medium" -> filtered out!
    assert len(guidance["per_module"]["planner"]["active_directives"]) == 0
    assert len(guidance["per_module"]["planner"]["filtered_out_directives"]) == 1
    # Router directive d_003 is priority="high" -> active!
    assert len(guidance["per_module"]["router"]["active_directives"]) == 1

    # Final-round audit runs automatically when is_final_round=True
    final_payload = {
        "batch_id": "batch-1",
        "round_id": "round-002",
        "mode": "final_audit",
        "overall_audit_verdict": "NEEDS_CAVEATS",
        "overall_rationale": "Strong port shortcut but Heartbleed n=11 requires caveat.",
        "claim_verification_ledger": [
            {
                "claim_id": "c_001",
                "hypothesis_id": "h1",
                "finding_excerpt": "Destination Port shortcut balanced accuracy is 0.94 on raw rows.",
                "status": "QUALIFIED",
                "cited_refs": ["call_1"],
                "caveat_or_reason": "Drops to 0.91 after deduplication; Heartbleed n=11.",
                "report_action": "include_with_caveat",
            }
        ],
        "unaddressed_blind_spots": ["row_order_leakage_analysis was never executed."],
    }
    fa_bundle = run_critic(
        sm_bundle,
        llm_callable=lambda _p: json.dumps(final_payload),
        log_dir=str(tmp_path / "critic_runs"),
        is_final_round=True,
        batch_evidence_store=store,
    )
    assert fa_bundle["component_run"]["status"] == "ok"
    assert fa_bundle["component_run"]["mode"] == "final_audit"
    assert fa_bundle["runtime_metrics"]["claim_counts"]["QUALIFIED"] == 1
    assert "ALL_HYPOTHESES (final state):" in fa_bundle["prompt_text"]

    # Final batch report prompt includes Claim Verification Ledger
    report_prompt = build_final_batch_report_prompt(
        partition_name="test.csv",
        partition_audit_context={},
        intended_behavioral_scenario="scenario",
        researcher_audit_context={},
        investigated_findings=[],
        additional_findings=[],
        critic_final_audit=fa_bundle["critic_observations_payload"],
    )
    assert "PRE-REPORT CLAIM VERIFICATION LEDGER" in report_prompt
    assert "include_with_caveat" in report_prompt
    assert "row_order_leakage_analysis was never executed." in report_prompt

    # Round input resolver reads both v3 inter_round and final_audit cleanly
    loaded = load_critic_bundle(Path(bundle["artifact_paths"]["component_run_path"]).parent)
    assert loaded["critic_observations"]["mode"] == "inter_round"


def test_parsers_accept_optional_critic_override_justifications():
    ranking_json = json.dumps({
        "batch_id": "b1",
        "round_id": "r2",
        "selected_hypothesis_ids": ["h1"],
        "deferred_hypothesis_ids": ["h2"],
        "selection_rationales": [{"hypothesis_id": "h1", "reason": "ok"}],
        "critic_override_justifications": [{"directive_id": "d1", "reason": "evidence stronger"}],
    })
    assert parse_hypothesis_ranking_response(ranking_json)["critic_override_justifications"][0]["directive_id"] == "d1"

    planner_json = json.dumps({
        "batch_id": "b1",
        "round_id": "r2",
        "planner_strategies": [],
        "critic_override_justifications": [{"directive_id": "d2", "reason": "already covered"}],
    })
    assert parse_planner_response(planner_json)["critic_override_justifications"][0]["directive_id"] == "d2"

    router_json = json.dumps({
        "batch_id": "b1",
        "round_id": "r2",
        "hypothesis_id": "h1",
        "planner_strategy_id": "s1",
        "worker_tasks": [],
        "critic_override_justifications": [{"directive_id": "d3", "reason": "budget"}],
    })
    assert parse_router_response(router_json)["critic_override_justifications"][0]["directive_id"] == "d3"

    # Unknown extra key still rejected
    with pytest.raises(ValueError):
        parse_planner_response(json.dumps({
            "batch_id": "b1", "round_id": "r2", "planner_strategies": [], "bogus": 1,
        }))


def test_router_and_state_manager_prompts_include_critic_notes():
    rp = build_router_prompt(
        batch_id="b1",
        round_id="r2",
        projected_planner_strategy={"hypothesis_id": "h1"},
        projected_router_context={"execution_budget": {"max_tasks": 2}},
        critic_directives=[{
            "directive_id": "d_003",
            "action": "broaden_allowed_actions",
            "instruction": "Include conditional_contribution_verification.",
            "rationale": "Missing discriminator.",
        }],
    )
    assert "CRITICAL ROUTING DIRECTIVES" in rp
    assert "d_003" in rp

    sp = build_state_manager_prompt(
        batch_id="b1",
        round_id="r2",
        hypothesis_id="h1",
        state_manager_context={
            "closure_and_calibration_notes": ["[review_closure] Check whether h1 is supported."]
        },
    )
    assert "CLOSURE_AND_CALIBRATION_REVIEW_NOTES" in sp


def test_round_input_resolver_reads_v3_and_legacy_critic(tmp_path: Path):
    _, updated_state, sm_bundle, store = _sample_state_and_bundle(tmp_path)

    # Create a real saved v3 inter_round critic run
    v3_bundle = run_critic(
        sm_bundle,
        llm_callable=lambda _p: json.dumps(_sample_v3_inter_round()),
        log_dir=str(tmp_path / "critic_v3"),
        batch_evidence_store=store,
    )
    manifest = {
        "batch_id": "batch-1",
        "round_id": "round-002",
        "round_index": 2,
        "selected_hypothesis_ids": ["h1"],
        "deferred_hypothesis_ids": ["h3"],
        "critic_run_path": v3_bundle["artifact_paths"]["component_run_path"],
        "hypothesis_runs": [],
    }
    ctx = resolve_round_report_context(
        round_manifest=manifest,
        canonical_state=updated_state,
    )
    cf = ctx["round_evidence"]["critic_feedback"]
    assert cf["mode"] == "inter_round"
    assert cf["round_verdict"] == "CONTINUE"
    assert len(cf["directives"]) == 3
    assert cf["next_round_guidance"]

    # Create a real saved legacy v2 critic run
    v2_bundle = run_critic(
        sm_bundle,
        llm_callable=lambda _p: json.dumps({
            "batch_id": "batch-1",
            "round_id": "round-002",
            "critic_observations": [{
                "observation_id": "o1",
                "observation_type": "investigation_focus",
                "target_module": "planner",
                "priority": "high",
                "hypothesis_ids": ["h1"],
                "rationale": "Legacy rationale text.",
                "guidance": "Legacy guidance text.",
                "prompt_snippet": "Legacy snippet.",
            }],
        }),
        log_dir=str(tmp_path / "critic_v2"),
    )
    manifest_v2 = {**manifest, "critic_run_path": v2_bundle["artifact_paths"]["component_run_path"]}
    ctx_v2 = resolve_round_report_context(round_manifest=manifest_v2, canonical_state=updated_state)
    assert "Legacy rationale text." in ctx_v2["round_evidence"]["critic_feedback"]["critique"]
    assert "Legacy guidance text." in ctx_v2["round_evidence"]["critic_feedback"]["next_round_guidance"]


@pytest.mark.parametrize("allow_early_stop,expected_enforced", [(False, False), (True, True)])
def test_execute_round_runtime_actuators_and_early_stop_flag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_early_stop: bool,
    expected_enforced: bool,
):
    dataset_csv = tmp_path / "tiny.csv"
    dataset_csv.write_text("f1,Label\n1,BENIGN\n2,ATTACK\n", encoding="utf-8")

    # 3 open hypotheses so cooldown of h1 still leaves 2 >= selection_budget(1)
    canonical_state = {
        "batch_id": "b1",
        "state_version": 1,
        "structural_substrate": {"substrate_id": "s1", "batch_id": "b1", "compressed_regions": []},
        "interpretive_hypotheses": [
            {"hypothesis_id": f"h{i}", "summary": f"s{i}", "status": "active", "evidence_refs": ["e1"],
             "open_gaps": ["g1"], "preserved_contradictions": [], "merged_findings": [],
             "update_focus": "", "last_updated_round": "", "revision_count": 0}
            for i in (1, 2, 3)
        ],
        "revision_log": [],
    }
    initial_hyp_bundle = {
        "parsed_output": {
            "analysis_id": "a1",
            "batch_id": "b1",
            "hypotheses": [
                {"hypothesis_id": f"h{i}", "summary": f"s{i}", "evidence_refs": ["e1"], "open_questions": ["g1"]}
                for i in (1, 2, 3)
            ],
        },
        "artifact_paths": {"component_run_path": str(tmp_path / "ia.json")},
    }
    seen_candidates: list[str] = []
    seen_constraints: list[str] = []
    seen_critic_kwargs: dict[str, Any] = {}

    monkeypatch.setattr(
        round_executor,
        "build_critic_guidance_context",
        lambda _m: {
            "source_round_id": "round-001",
            "directives": [{"directive_id": "d_rt", "target_module": "runtime", "action": "cooldown_hypothesis"}],
            "runtime_directives": [
                {"directive_id": "d_cd", "target_module": "runtime", "action": "cooldown_hypothesis", "hypothesis_ids": ["h1"]},
                {"directive_id": "d_rot", "target_module": "runtime", "action": "reserve_rotation_slot", "hypothesis_ids": ["h3"]},
            ],
            "per_module": {},
        },
    )
    monkeypatch.setattr(
        round_executor,
        "run_hypothesis_ranking",
        lambda cand, rstate, **kw: (
            seen_candidates.extend(h["hypothesis_id"] for h in cand["hypotheses"]),
            seen_constraints.extend(rstate.get("round_constraints") or []),
            {
                "component_run": {"status": "ok", "validation_ok": True},
                "parsed_output": {
                    "batch_id": "b1",
                    "round_id": "round-001",
                    "selected_hypothesis_ids": ["h3"],
                    "deferred_hypothesis_ids": ["h2"],
                    "selection_rationales": [{"hypothesis_id": "h3", "reason": "rotated"}],
                    "critic_override_justifications": [{"directive_id": "d_x", "reason": "noted"}],
                },
                "artifact_paths": {"component_run_path": str(tmp_path / "rk.json")},
            },
        )[2],
    )
    monkeypatch.setattr(
        round_executor,
        "run_planner",
        lambda *a, **kw: {
            "component_run": {"status": "ok", "validation_ok": True},
            "parsed_output": {
                "batch_id": "b1",
                "round_id": "round-001",
                "planner_strategies": [{
                    "strategy_id": "st1",
                    "hypothesis_id": "h3",
                    "strategic_objective": "obj",
                    "key_checks": ["c1"],
                    "success_criteria": ["sc1"],
                    "router_constraints": [],
                }],
            },
            "artifact_paths": {"component_run_path": str(tmp_path / "pl.json")},
        },
    )
    monkeypatch.setattr(
        round_executor,
        "run_router",
        lambda *a, **kw: {
            "component_run": {"status": "ok", "validation_ok": True},
            "parsed_output": {
                "batch_id": "b1",
                "round_id": "round-001",
                "hypothesis_id": "h3",
                "planner_strategy_id": "st1",
                "worker_tasks": [{
                    "task_id": "t1",
                    "hypothesis_id": "h3",
                    "task_scope": "scope",
                    "allowed_actions": ["structural_summary"],
                    "local_context_refs": ["e1"],
                    "stop_conditions": ["done"],
                }],
            },
            "artifact_paths": {"component_run_path": str(tmp_path / "rt.json")},
        },
    )
    monkeypatch.setattr(
        round_executor,
        "run_worker",
        lambda *a, **kw: {
            "component_run": {"status": "ok", "validation_ok": True, "result_committed": True, "task_id": "t1", "hypothesis_id": "h3"},
            "runtime_metrics": {"tool_event_count": 0, "failure_event_count": 0, "termination_cause": "model_finish"},
            "worker_result": {"task_id": "t1", "findings": [], "evidence_refs": []},
            "tool_events": [],
            "artifact_paths": {"component_run_path": str(tmp_path / "wk.json")},
        },
    )
    monkeypatch.setattr(
        round_executor,
        "run_aggregation",
        lambda *a, **kw: {
            "component_run": {"status": "ok", "validation_ok": True, "handoff_committed": True, "hypothesis_id": "h3"},
            "aggregation_handoff": {"batch_id": "b1", "round_id": "round-001", "hypothesis_id": "h3",
                                    "merged_findings": [], "evidence_refs": ["e1"],
                                    "preserved_contradictions": [], "open_gaps": ["g1"], "update_focus": ""},
            "artifact_paths": {"component_run_path": str(tmp_path / "ag.json")},
        },
    )
    monkeypatch.setattr(
        round_executor,
        "run_inter_hypothesis_aggregation",
        lambda *a, **kw: {
            "component_run": {"status": "ok", "validation_ok": True},
            "parsed_output": {"hypothesis_count": 3},
            "summary": {"hypothesis_count": 3},
            "artifact_paths": {"component_run_path": str(tmp_path / "iha.json")},
        },
    )
    monkeypatch.setattr(
        round_executor,
        "run_state_manager",
        lambda *a, **kw: {
            "component_run": {"status": "ok", "validation_ok": True, "state_committed": True, "hypothesis_id": "h3"},
            "updated_batch_state": {**canonical_state, "state_version": 2},
            "state_update_result": {"applied_updates": []},
            "artifact_paths": {"component_run_path": str(tmp_path / "sm.json")},
        },
    )
    monkeypatch.setattr(
        round_executor,
        "run_critic",
        lambda *a, **kw: (
            seen_critic_kwargs.update(kw),
            {
                "component_run": {"status": "ok", "validation_ok": True, "mode": "inter_round"},
                "critic_observations_payload": _sample_v3_inter_round(
                    batch_id="b1", round_id="round-001", round_verdict="CONVERGED", directives=[],
                ),
                "artifact_paths": {"component_run_path": str(tmp_path / "cr.json")},
            },
        )[1],
    )

    result = round_executor.execute_round(
        batch_id="b1",
        round_id="round-001",
        round_index=1,
        dataset_path=dataset_csv,
        semantic_bundle={"parsed_output": canonical_state["structural_substrate"]},
        initial_hypothesis_bundle=initial_hyp_bundle,
        analysis_context_min={"batch_id": "b1"},
        canonical_batch_state=canonical_state,
        model_name="gpt-4.1-mini",
        critic_model_name="gpt-5-judge",
        temperature=0.0,
        selection_budget=1,
        max_rounds=3,
        enable_critic=True,
        is_final_round=False,
        allow_critic_early_stop=allow_early_stop,
    )

    # h1 cooled down (2 open remain >= 1), h3 rotation slot reserved
    assert "h1" not in seen_candidates
    assert "h3" in seen_candidates
    assert "reserve_rotation_slot=h3" in seen_constraints
    assert seen_critic_kwargs["model_name"] == "gpt-5-judge"
    assert seen_critic_kwargs["prior_critic_ledger"]["module_override_justifications"][0]["directive_id"] == "d_x"
    assert result["critic_stop_recommendation"]["round_verdict"] == "CONVERGED"
    assert result["critic_stop_recommendation"]["enforced"] is expected_enforced
    if expected_enforced:
        assert result["terminal_reason"] == "critic_converged"
    else:
        assert not result["terminal_reason"]


def test_digest_prioritizes_discriminating_tools_and_compacts_global_agg(tmp_path: Path):
    store = BatchEvidenceStore()
    # Add many high-correlation descriptive feature_relation entries
    for i in range(20):
        store.put(
            tool_name="feature_relation",
            action_class="relation_verification",
            feature_name=f"feat_{i}",
            related_feature_name=f"feat_{i+1}",
            call_id=f"c_rel_{i}",
            tool_result={"status": "ok", "observations": {"metrics": {"pearson_corr": 0.999, "row_equal_ratio": 0.9}}},
        )
    # Add one discriminating conditional_feature_analysis entry with smaller raw delta_acc
    store.put(
        tool_name="conditional_feature_analysis",
        action_class="conditional_contribution_verification",
        feature_name="Fwd IAT Mean",
        related_feature_name="Flow IAT Mean",
        call_id="c_cond_1",
        tool_result={"status": "ok", "observations": {"metrics": {"delta_acc": 0.1608, "dedup_delta_acc": 0.15}}},
    )
    digest = store.build_verified_metrics_digest(max_chars=1200)
    assert "Fwd IAT Mean|Flow IAT Mean" in (digest.get("verified_feature_metrics") or {})

    # Global aggregation summary in final_audit must be strictly bounded
    _, _, sm_bundle, _ = _sample_state_and_bundle(tmp_path)
    huge_ga = {"hypothesis_count": 7, "summary": "x" * 20000, "extra_blob": "y" * 20000}
    ctx = build_critic_context(
        sm_bundle,
        is_final_round=True,
        batch_evidence_store=store,
        global_aggregation_summary=huge_ga,
    )
    ga_out = ctx["critic_dossier"].get("global_aggregation_summary") or {}
    assert len(json.dumps(ga_out)) <= 3000
