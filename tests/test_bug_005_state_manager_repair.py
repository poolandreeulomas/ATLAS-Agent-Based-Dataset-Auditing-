import json
from pathlib import Path

from atlas.components.aggregation.contracts import build_aggregation_handoff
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
    substrate = build_semantic_substrate(
        substrate_id="substrate-001",
        batch_id="batch-bug-005",
        compressed_regions=[
            build_region(
                region_id="region-1",
                region_kind="dependency_region",
                status="broad_unvalidated",
                summary="src_bytes and dst_bytes move together.",
                feature_scope=build_feature_scope(
                    features=["src_bytes", "dst_bytes"],
                    feature_groups=["flow_size"],
                    locality=build_locality_descriptor(
                        scope_type="partition_global",
                        scope_value="batch-bug-005",
                        localized=False,
                        notes=["Global dependency."],
                    ),
                ),
                evidence_refs=["e8"],
            )
        ],
        preserved_weak_signals=[],
        contradictions=[],
        unresolved_tensions=[],
    )
    hyp_set = build_hypothesis_set(
        analysis_id="analysis-001",
        batch_id="batch-bug-005",
        hypotheses=[
            build_hypothesis(
                hypothesis_id="h5",
                summary="Duplicated rows may alter class separation.",
                evidence_refs=["e8"],
                open_questions=["Need check on duplicates."],
            )
        ],
    )
    return init_canonical_batch_state(
        batch_id="batch-bug-005",
        structural_substrate=substrate,
        hypothesis_set=hyp_set,
    ).to_dict()


def _build_handoff() -> dict[str, object]:
    return build_aggregation_handoff(
        batch_id="batch-bug-005",
        round_id="round-001",
        hypothesis_id="h5",
        merged_findings=["Duplicated rows represent 42.24% of the dataset."],
        evidence_refs=["h5_t1_step_03_call_01", "h5_t1_step_03_call_02"],
        preserved_contradiction_ids=["contr_0"],
        contradiction_lookup={"contr_0": "Subset distribution remains unknown."},
        open_gaps=["Assess whether duplicates affect separation."],
        update_focus="Preserve duplication statistics and unresolved subset distribution.",
    )


def _delta_payload(evidence_refs: list[str], *, note: str) -> str:
    return json.dumps(
        {
            "state_delta_record": {
                "batch_id": "batch-bug-005",
                "round_id": "round-001",
                "hypothesis_id": "h5",
                "summary": f"Updated h5 summary ({note}).",
                "status": "unresolved",
                "evidence_refs": evidence_refs,
                "preserved_contradictions": ["Subset distribution remains unknown."],
                "open_gaps": [
                    "Need check on duplicates.",
                    "Assess whether duplicates affect separation.",
                ],
                "merged_findings": ["Duplicated rows represent 42.24% of the dataset."],
                "update_focus": "Preserve duplication statistics and unresolved subset distribution.",
                "applied_updates": [
                    {"field": "merged_findings", "reason": "Added round findings."}
                ],
            }
        }
    )


def test_bug_005_state_manager_retries_with_repair_context_on_unknown_evidence_ref(
    tmp_path: Path,
):
    seen_prompts: list[str] = []
    bad_ref = "h5_t1_step_03_call_03"
    responses = iter(
        [
            # Attempt 0: hallucinates h5_t1_step_03_call_03
            _delta_payload(
                ["e8", "h5_t1_step_03_call_01", "h5_t1_step_03_call_02", bad_ref],
                note="attempt0",
            ),
            # Attempt 1: drops bad_ref once VALID_EVIDENCE_REFS & prior response are shown
            _delta_payload(
                ["e8", "h5_t1_step_03_call_01", "h5_t1_step_03_call_02"],
                note="attempt1",
            ),
        ]
    )

    def _mock_llm(prompt_text: str) -> str:
        seen_prompts.append(prompt_text)
        return next(responses)

    bundle = run_state_manager(
        _build_initial_state(),
        _build_handoff(),
        llm_callable=_mock_llm,
        model_name="gpt-5.4-mini",
        max_retries=1,
        log_dir=str(tmp_path / "state_manager_runs"),
    )

    assert bundle["component_run"]["status"] == "ok"
    assert bundle["component_run"]["state_committed"] is True
    assert len(seen_prompts) == 2

    assert "REPAIR_NOTE:" not in seen_prompts[0]
    assert "PREVIOUS_INVALID_RESPONSE:" not in seen_prompts[0]
    assert "VALID_EVIDENCE_REFS:" not in seen_prompts[0]

    retry_prompt = seen_prompts[1]
    assert "REPAIR_NOTE:" in retry_prompt
    assert bad_ref in retry_prompt
    assert "VALID_EVIDENCE_REFS:" in retry_prompt
    assert "h5_t1_step_03_call_01" in retry_prompt.split("VALID_EVIDENCE_REFS:", 1)[1]
    assert "PREVIOUS_INVALID_RESPONSE:" in retry_prompt
    assert "attempt0" in retry_prompt.split("PREVIOUS_INVALID_RESPONSE:", 1)[1]
    assert bundle["runtime_metrics"]["retries_used"] == 1
