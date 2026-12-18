"""Tests verifying relaxed artificial validation gates while preserving epistemic guardrails."""

from __future__ import annotations

import json
from pathlib import Path
import pandas as pd

from atlas.runtime.partition.batch_evidence_store import BatchEvidenceStore
from atlas.components.semantic_extraction.validator import validate_semantic_substrate
from tests.test_semantic_extraction_runtime import _build_valid_response_payload
from atlas.components.worker.execution_adapter import execute_worker_action, prepare_worker_dataset
from atlas.components.worker.runner import run_worker
from atlas.components.worker.validator import validate_worker_step_decision


def _write_fixture(tmp_path: Path) -> Path:
    path = tmp_path / "relaxed_fixture.csv"
    pd.DataFrame(
        {
            "src_bytes": [10, 10, 100, 105, 10, 100],
            "dst_bytes": [11, 11, 101, 106, 11, 101],
            "dst_port": [80, 80, 443, 443, 80, 443],
            "Label": ["BENIGN", "BENIGN", "ATTACK", "ATTACK", "BENIGN", "ATTACK"],
        }
    ).to_csv(path, index=False)
    return path


def _runtime_refs(dataset_path: Path, max_steps: int = 10) -> dict:
    return {
        "tool_handles": {},
        "dataset_handles": {
            "dataset_path": str(dataset_path),
            "semantic_substrate": {
                "compressed_regions": [
                    {
                        "region_id": "r1",
                        "summary": "Narrow local context region.",
                        "feature_scope": {"features": ["src_bytes"]},
                        "evidence_refs": ["e1"],
                    }
                ],
                "preserved_weak_signals": [],
                "contradictions": [],
                "unresolved_tensions": [],
            },
        },
        "budget_rules": {"max_steps": max_steps, "max_retries": 0},
    }


def test_batch_prior_facts_warns_and_serves_cache_without_failing_worker(tmp_path: Path):
    """A worker emitting a BATCH_PRIOR_FACTS action should get a warning + 0ms cache hit, not a fatal error."""
    dataset_path = _write_fixture(tmp_path)
    store = BatchEvidenceStore()
    refs = _runtime_refs(dataset_path, max_steps=10)
    refs["dataset_handles"]["semantic_substrate"]["compressed_regions"][0]["feature_scope"]["features"] = [
        "src_bytes",
        "dst_port",
    ]

    # Worker 1 populates BatchEvidenceStore with shortcut_verification(dst_port).
    t1 = {
        "task_id": "w1",
        "hypothesis_id": "h4",
        "task_scope": "Check dst_port shortcut.",
        "allowed_actions": ["shortcut_verification"],
        "local_context_refs": ["e1"],
        "stop_conditions": ["Verify dst_port shortcut."],
    }
    w1_calls = iter(
        [
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Run shortcut verification on dst_port.",
                    "actions": [
                        {"action_class": "shortcut_verification", "context_ref": "e1", "feature_name": "dst_port"}
                    ],
                }
            ),
            json.dumps(
                {
                    "decision": "finish",
                    "reasoning": "Done.",
                    "worker_result": {
                        "task_id": "w1",
                        "hypothesis_id": "h4",
                        "status": "completed",
                        "findings": ["dst_port shortcut measured."],
                        "evidence_refs": ["w1_step_01"],
                        "contradictions": [],
                        "limitations": [],
                    },
                }
            ),
        ]
    )
    b1 = run_worker(
        t1,
        refs,
        batch_id="b1",
        round_id="round-001",
        llm_callable=lambda p: next(w1_calls),
        log_dir=str(tmp_path / "w1"),
        step_protocol="adaptive",
        batch_evidence_store=store,
    )
    assert b1["validation_report"]["ok"] is True

    # Worker 2 repeats shortcut_verification(dst_port) + runs distribution_verification(dst_port), with max_retries=0.
    t2 = {
        "task_id": "w2",
        "hypothesis_id": "h4",
        "task_scope": "Check dst_port shortcut and distribution.",
        "allowed_actions": ["shortcut_verification", "distribution_verification"],
        "local_context_refs": ["e1"],
        "stop_conditions": ["Verify dst_port distribution and shortcut."],
    }
    w2_calls = iter(
        [
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Run both shortcut and distribution on dst_port.",
                    "actions": [
                        {"action_class": "shortcut_verification", "context_ref": "e1", "feature_name": "dst_port"},
                        {"action_class": "distribution_verification", "context_ref": "e1", "feature_name": "dst_port"},
                    ],
                }
            ),
            json.dumps(
                {
                    "decision": "finish",
                    "reasoning": "Finished with cached shortcut and fresh distribution.",
                    "worker_result": {
                        "task_id": "w2",
                        "hypothesis_id": "h4",
                        "status": "completed",
                        "findings": ["dst_port verified across shortcut and distribution."],
                        "evidence_refs": ["w2_step_01_call_01", "w2_step_01_call_02"],
                        "contradictions": [],
                        "limitations": [],
                    },
                }
            ),
        ]
    )
    b2 = run_worker(
        t2,
        refs,
        batch_id="b1",
        round_id="round-001",
        llm_callable=lambda p: next(w2_calls),
        log_dir=str(tmp_path / "w2"),
        step_protocol="adaptive",
        batch_evidence_store=store,
    )
    assert b2["validation_report"]["ok"] is True
    assert b2["runtime_metrics"]["steps_used"] == 2
    tool_events = b2["operational_trace"]["tool_events"]
    assert tool_events[0]["tool_metrics"]["cache_hit"] is True
    assert tool_events[1]["tool_metrics"].get("cache_hit") is not True

    # Intra-step duplicates of the same cached signature must still be blocked.
    dup_step = {
        "decision": "action",
        "reasoning": "Duplicate cached call in same step.",
        "actions": [
            {"action_class": "shortcut_verification", "context_ref": "e1", "feature_name": "dst_port"},
            {"action_class": "shortcut_verification", "context_ref": "e1", "feature_name": "dst_port"},
        ],
    }
    dup_report = validate_worker_step_decision(
        dup_step,
        allowed_actions={"shortcut_verification"},
        known_context_refs={"e1"},
        allowed_decisions={"action"},
        batch_prior_signatures={("shortcut_verification", "dst_port", "")},
    )
    assert dup_report["ok"] is False
    assert any("Duplicate action within the same step" in err["message"] for err in dup_report["errors"])


def test_execution_adapter_allows_valid_dataset_features_beyond_narrow_local_context_and_rejects_unknown(tmp_path: Path):
    """Real dataset columns outside local_context_refs should execute with context_expanded=True; unknown columns must fail."""
    dataset_path = _write_fixture(tmp_path)
    runtime_dataset = prepare_worker_dataset(dataset_path)
    local_context_index = {
        "e1": {
            "context_ref": "e1",
            "feature_names": ["src_bytes"],
            "feature_groups": [],
            "locality": {},
            "source_items": [],
        }
    }
    action_tool_map = {
        "distribution_verification": "distribution_analysis",
        "subgroup_stratification_verification": "subgroup_stratified_analysis",
    }

    ok_event = execute_worker_action(
        {"action_class": "distribution_verification", "context_ref": "e1", "feature_name": "dst_port"},
        task_id="w_ctx",
        step_index=1,
        action_tool_map=action_tool_map,
        capability_records={},
        runtime_dataset=runtime_dataset,
        local_context_index=local_context_index,
    )
    assert ok_event["ok"] is True
    assert ok_event["execution_ok"] is True
    assert ok_event["context_expanded"] is True

    aux_event = execute_worker_action(
        {
            "action_class": "subgroup_stratification_verification",
            "context_ref": "e1",
            "feature_name": "dst_port",
            "related_feature_name": "__auxiliary__",
        },
        task_id="w_aux",
        step_index=1,
        action_tool_map=action_tool_map,
        capability_records={},
        runtime_dataset=runtime_dataset,
        local_context_index=local_context_index,
    )
    assert aux_event["ok"] is True
    assert aux_event["request_validation"]["ok"] is True
    assert aux_event["raw_tool_output"].get("error_code") != "INVALID_ACTION"

    bad_event = execute_worker_action(
        {"action_class": "distribution_verification", "context_ref": "e1", "feature_name": "Label"},
        task_id="w_bad",
        step_index=1,
        action_tool_map=action_tool_map,
        capability_records={},
        runtime_dataset=runtime_dataset,
        local_context_index=local_context_index,
    )
    assert bad_event["ok"] is False
    assert bad_event["execution_ok"] is False


def test_semantic_extraction_allows_empty_or_weak_signal_related_region_ids():
    """Tensions with [] or weak_signal_id refs (Runs 131-132) should pass with warnings, while keeping schema & evidence checks."""
    payload = _build_valid_response_payload()
    payload["unresolved_tensions"] = payload["unresolved_tensions"] + [
        {
            "tension_id": "tension-empty",
            "description": "Standalone tension without a parent region.",
            "related_region_ids": [],
            "evidence_refs": ["e3"],
            "context_notes": [],
            "reason_unresolved": "Single-partition scope.",
        },
        {
            "tension_id": "tension-weak",
            "description": "Tension linked directly to weak-1 instead of a compressed region.",
            "related_region_ids": ["weak-1"],
            "evidence_refs": ["e3"],
            "context_notes": [],
            "reason_unresolved": "Needs follow-up.",
        },
    ]

    report = validate_semantic_substrate(payload, valid_evidence_ids={"e1", "e2", "e3", "e4"})
    assert report["ok"] is True
    assert any("weak_signal_id 'weak-1'" in w["message"] for w in report["warnings"])

    # Invalid evidence_refs and non-list related_region_ids must still fail.
    payload["unresolved_tensions"][1]["related_region_ids"] = "region-1"
    payload["unresolved_tensions"][1]["evidence_refs"] = ["missing_ev"]
    bad_report = validate_semantic_substrate(payload, valid_evidence_ids={"e1", "e2", "e3", "e4"})
    assert bad_report["ok"] is False
    assert any(err["field"] == "unresolved_tensions[1].related_region_ids" for err in bad_report["errors"])
    assert any(err["field"] == "unresolved_tensions[1].evidence_refs" for err in bad_report["errors"])


def test_batch_prior_facts_does_not_force_premature_final_synthesis_on_step1(tmp_path: Path):
    """Softened BATCH_PRIOR_FACTS must NOT force final_synthesis on step 1 when local tool_events is empty."""
    dataset_path = _write_fixture(tmp_path)
    store = BatchEvidenceStore()
    refs = _runtime_refs(dataset_path, max_steps=6)

    task = {
        "task_id": "w_prior_1",
        "hypothesis_id": "h1",
        "task_scope": "Check dataset duplication.",
        "allowed_actions": ["duplication_verification"],
        "local_context_refs": ["e1"],
        "stop_conditions": ["Verify duplication ratio."],
    }
    w1_calls = iter(
        [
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
                    "reasoning": "Done.",
                    "worker_result": {
                        "task_id": "w_prior_1",
                        "hypothesis_id": "h1",
                        "status": "completed",
                        "findings": ["Duplication verified."],
                        "evidence_refs": ["w_prior_1_step_01"],
                        "contradictions": [],
                        "limitations": [],
                    },
                }
            ),
        ]
    )
    b1 = run_worker(
        task,
        refs,
        batch_id="b_soft",
        round_id="round-001",
        llm_callable=lambda p: next(w1_calls),
        log_dir=str(tmp_path / "w_prior_1"),
        step_protocol="adaptive",
        batch_evidence_store=store,
    )
    assert b1["validation_report"]["ok"] is True

    # Second worker has the exact same single allowed_action already covered in BATCH_PRIOR_FACTS.
    # Step 1 must still be initial_plan_and_acquire (not forced final_synthesis) and prompt must use advisory wording.
    task2 = dict(task, task_id="w_prior_2")
    w2_calls = iter(
        [
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Inspect duplication locally despite cached hint.",
                    "actions": [{"action_class": "duplication_verification", "context_ref": "e1"}],
                }
            ),
            json.dumps(
                {
                    "decision": "finish",
                    "reasoning": "Finished.",
                    "worker_result": {
                        "task_id": "w_prior_2",
                        "hypothesis_id": "h1",
                        "status": "completed",
                        "findings": ["Duplication confirmed via cache."],
                        "evidence_refs": ["w_prior_2_step_01"],
                        "contradictions": [],
                        "limitations": [],
                    },
                }
            ),
        ]
    )
    b2 = run_worker(
        task2,
        refs,
        batch_id="b_soft",
        round_id="round-001",
        llm_callable=lambda p: next(w2_calls),
        log_dir=str(tmp_path / "w_prior_2"),
        step_protocol="adaptive",
        batch_evidence_store=store,
    )
    assert b2["validation_report"]["ok"] is True
    assert b2["prompt_snapshots"][0]["step_mode"] == "initial_plan_and_acquire"
    assert "DO NOT re-execute" not in b2["prompt_snapshots"][0]["prompt_text"]
    assert "optional cached hints" in b2["prompt_snapshots"][0]["prompt_text"]


def test_same_worker_duplicate_warns_deduplicates_and_forces_final_synthesis(tmp_path: Path):
    """Run 134 regression: repeated same-worker duplicates warn/dedup first, then transition to forced final_synthesis instead of aborting."""
    dataset_path = _write_fixture(tmp_path)
    refs = _runtime_refs(dataset_path, max_steps=6)
    refs["dataset_handles"]["semantic_substrate"]["compressed_regions"][0]["feature_scope"]["features"] = [
        "src_bytes",
        "dst_port",
    ]
    task = {
        "task_id": "w_dup",
        "hypothesis_id": "h3",
        "task_scope": "Inspect src_bytes and dst_port distributions.",
        "allowed_actions": ["distribution_verification", "shortcut_verification"],
        "local_context_refs": ["e1"],
        "stop_conditions": ["Verify distribution."],
    }
    calls = iter(
        [
            # Step 1: intra-step duplicate of distribution_verification(src_bytes) -> warned & deduplicated to 1 execution
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Check src_bytes.",
                    "actions": [
                        {"action_class": "distribution_verification", "context_ref": "e1", "feature_name": "src_bytes"},
                        {"action_class": "distribution_verification", "context_ref": "e1", "feature_name": "src_bytes"},
                    ],
                }
            ),
            # Step 2: first all-prior duplicate -> warned & skipped (no extra tool execution)
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Re-check src_bytes.",
                    "actions": [
                        {"action_class": "distribution_verification", "context_ref": "e1", "feature_name": "src_bytes"},
                    ],
                }
            ),
            # Step 3: second consecutive all-prior duplicate -> rejected (invalid_step) -> triggers forced final_synthesis
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Re-check src_bytes again.",
                    "actions": [
                        {"action_class": "distribution_verification", "context_ref": "e1", "feature_name": "src_bytes"},
                    ],
                }
            ),
            # Step 4: forced final_synthesis recovery succeeds
            json.dumps(
                {
                    "decision": "finish",
                    "reasoning": "Synthesizing from collected evidence.",
                    "worker_result": {
                        "task_id": "w_dup",
                        "hypothesis_id": "h3",
                        "status": "partial",
                        "findings": ["src_bytes distribution was measured in step 1."],
                        "evidence_refs": ["w_dup_step_01"],
                        "contradictions": [],
                        "limitations": ["Repeated duplicate action triggered early synthesis."],
                    },
                }
            ),
        ]
    )
    bundle = run_worker(
        task,
        refs,
        batch_id="b_dup",
        round_id="round-001",
        llm_callable=lambda p: next(calls),
        log_dir=str(tmp_path / "w_dup"),
        step_protocol="adaptive",
    )
    assert bundle["component_run"]["status"] == "ok"
    assert bundle["component_run"]["result_committed"] is True
    assert len(bundle["tool_events"]) == 1
    assert any(ev.get("retry_kind") == "forced_final_synthesis" for ev in bundle["retry_events"])
