"""Unit tests for Phase 3 (PR-3B): Hypothesis closure lifecycle & verified_metrics_digest."""

from __future__ import annotations

import json
from pathlib import Path

from atlas.components.reporting.input_resolver import resolve_report_context
from atlas.components.reporting.prompt_builder import build_final_batch_report_prompt
from atlas.components.reporting.runner import run_final_batch_report
from atlas.runtime.partition.batch_evidence_store import BatchEvidenceStore
from atlas.runtime.partition.context_builder import build_round_ranking_state
from atlas.runtime.state.schema import CanonicalBatchState, InterpretiveHypothesis
from atlas.runtime.state.store import apply_interpretive_hypothesis_patch
from atlas.components.state_manager.contracts import TERMINAL_HYPOTHESIS_STATUSES, VALID_HYPOTHESIS_STATUSES
from atlas.components.state_manager.prompt_builder import build_state_manager_prompt
from atlas.components.state_manager.validator import (
    validate_canonical_batch_state,
    validate_state_delta_record,
)


def _sample_state() -> CanonicalBatchState:
    return CanonicalBatchState(
        batch_id="batch-closure-1",
        state_version=2,
        structural_substrate={"batch_id": "batch-closure-1", "compressed_regions": []},
        interpretive_hypotheses=[
            InterpretiveHypothesis(
                hypothesis_id="h1",
                summary="dst_port acts as a deterministic shortcut.",
                status="active",
                evidence_refs=["e1"],
                open_gaps=["Verify dst_port shortcut after deduplication."],
                preserved_contradictions=[],
                merged_findings=["dst_port shows strong separation on raw rows."],
            ),
            InterpretiveHypothesis(
                hypothesis_id="h2",
                summary="External split leakage check.",
                status="uncertain_unobservable",
                evidence_refs=["e2"],
                open_gaps=[],
                preserved_contradictions=[],
                merged_findings=["Cannot inspect external test split from this CSV."],
            ),
        ],
        verified_metrics_digest={
            "duplication_analysis": {
                "metrics": {"duplicate_ratio": 0.42, "duplicate_rows": 4200, "label_conflict_rows": 12},
                "signals": ["high_duplication", "label_conflicting_duplicates"],
            }
        },
    )


def test_closure_statuses_and_validator_guards() -> None:
    for st in ("supported", "refuted", "closed_partial", "uncertain_unobservable"):
        assert st in VALID_HYPOTHESIS_STATUSES
        assert st in TERMINAL_HYPOTHESIS_STATUSES

    state = _sample_state()
    state_dict = state.to_dict()
    val_state = validate_canonical_batch_state(
        state_dict,
        expected_batch_id="batch-closure-1",
        expected_hypothesis_id="h1",
    )
    assert val_state["ok"] is True

    current_hyp = state_dict["interpretive_hypotheses"][0]
    handoff = {
        "batch_id": "batch-closure-1",
        "round_id": "round-002",
        "hypothesis_id": "h1",
        "merged_findings": ["dst_port maintains 0.99 balanced accuracy after deduplication."],
        "evidence_refs": ["w1_step_01"],
        "preserved_contradictions": [],
        "open_gaps": [],
        "update_focus": "dst_port shortcut verified.",
    }
    known_refs = {"e1", "w1_step_01"}

    # Missing field="status" in applied_updates must fail closure guard
    bad_delta = {
        "batch_id": "batch-closure-1",
        "round_id": "round-002",
        "hypothesis_id": "h1",
        "summary": "dst_port shortcut confirmed.",
        "status": "supported",
        "evidence_refs": ["e1", "w1_step_01"],
        "preserved_contradictions": [],
        "open_gaps": [],
        "merged_findings": [
            "dst_port shows strong separation on raw rows.",
            "dst_port maintains 0.99 balanced accuracy after deduplication.",
        ],
        "update_focus": "Closed as supported.",
        "applied_updates": [
            {"field": "open_gaps", "reason": "Dedup shortcut check answered the remaining gap."}
        ],
    }
    res_bad = validate_state_delta_record(
        bad_delta,
        current_hypothesis=current_hyp,
        aggregation_handoff=handoff,
        known_evidence_refs=known_refs,
    )
    assert res_bad["ok"] is False
    assert any("field='status'" in e["message"] for e in res_bad["errors"])

    # Documenting both status and open_gaps allows clean closure & gap resolution
    good_delta = dict(bad_delta)
    good_delta["applied_updates"] = [
        {"field": "status", "reason": "Directly verified by raw and deduplicated shortcut evidence."},
        {"field": "open_gaps", "reason": "Dedup shortcut check resolved the open gap."},
    ]
    res_good = validate_state_delta_record(
        good_delta,
        current_hypothesis=current_hyp,
        aggregation_handoff=handoff,
        known_evidence_refs=known_refs,
    )
    assert res_good["ok"] is True


def test_state_manager_prompt_fixed_equation_and_closure_policy() -> None:
    prompt = build_state_manager_prompt(
        batch_id="b1",
        round_id="r2",
        hypothesis_id="h1",
        state_manager_context={
            "state_version": 2,
            "target_hypothesis": {"hypothesis_id": "h1", "status": "active"},
            "structural_substrate_ref": {},
            "recent_revision_log": [],
            "aggregation_handoff": {},
        },
    )
    assert "HYPOTHESIS CLOSURE & LIFECYCLE POLICY" in prompt
    assert "- explicitly_resolved_open_gaps" in prompt
    assert "+ explicitly_resolved_open_gaps" not in prompt
    assert "ALWAYS CHOOSE (B)" not in prompt


def test_ranking_state_annotates_terminal_hypotheses_and_patch_preserves_digest() -> None:
    state = _sample_state()
    ranking_state = build_round_ranking_state(state, round_id="round-002", selection_budget=2)
    assert "prioritize_open_non_terminal_hypotheses" in ranking_state["round_constraints"]
    notes_by_id = {
        ref["hypothesis_id"]: ref["state_notes"]
        for ref in ranking_state["hypothesis_state_refs"]
    }
    assert "closure_state=open_for_investigation" in notes_by_id["h1"]
    assert "closure_state=terminal_deprioritize_unless_reopened" in notes_by_id["h2"]

    patched = apply_interpretive_hypothesis_patch(
        state,
        hypothesis_id="h1",
        round_id="round-002",
        status="supported",
        open_gaps=[],
        applied_updates=[{"field": "status", "reason": "Verified"}],
    )
    assert patched.verified_metrics_digest == state.verified_metrics_digest


def test_verified_metrics_digest_reaches_final_batch_report_prompt(tmp_path: Path) -> None:
    store = BatchEvidenceStore()
    store.put(
        tool_name="duplication_analysis",
        action_class="duplication_verification",
        feature_name="__dataset__",
        related_feature_name=None,
        call_id="w1_step_01",
        tool_result={
            "status": "ok",
            "observations": {
                "metrics": {
                    "duplicate_ratio": 0.3512,
                    "duplicate_count": 3512,
                    "feature_only_label_conflict_rows": 24,
                },
                "signals": ["high_duplication", "label_conflicting_duplicates"],
                "support": {"n_rows": 10000},
            },
        },
    )
    digest = store.build_verified_metrics_digest(max_chars=3500)
    assert len(json.dumps(digest)) <= 3500
    assert "duplication_summary" in digest
    assert digest["duplication_summary"]["label_conflict_rows"] == 24

    state = _sample_state()
    state.verified_metrics_digest = digest

    ctx = resolve_report_context(state, "Wednesday-workingHours.pcap_ISCX.csv")
    assert ctx["verified_metrics_digest"] == digest

    prompt = build_final_batch_report_prompt(
        partition_name="Wednesday-workingHours.pcap_ISCX.csv",
        partition_audit_context=ctx["partition_audit_context"],
        intended_behavioral_scenario=ctx["intended_behavioral_scenario"],
        researcher_audit_context=ctx["researcher_audit_context"],
        investigated_findings=ctx["investigated_findings"],
        additional_findings=ctx["additional_findings"],
        verified_metrics_digest=ctx["verified_metrics_digest"],
    )
    assert "VERIFIED QUANTITATIVE EVIDENCE DIGEST" in prompt
    assert "0.3512" in prompt
    assert "24" in prompt

    captured: list[str] = []

    def _mock_report(p: str) -> str:
        captured.append(p)
        return "# Audit Report\n\nDuplication ratio is 35.12%."

    out = run_final_batch_report(
        state,
        "Wednesday-workingHours.pcap_ISCX.csv",
        llm_callable=_mock_report,
        log_dir=str(tmp_path / "fbr"),
    )
    assert out["runtime_metrics"]["status"] == "ok"
    assert "VERIFIED QUANTITATIVE EVIDENCE DIGEST" in captured[0]
