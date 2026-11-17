import json
from pathlib import Path

import pandas as pd

from worker.runner import run_worker


def _write_dataset(tmp_path: Path) -> Path:
    dataset_path = tmp_path / "worker_bug_004.csv"
    pd.DataFrame(
        {
            "src_bytes": [10, 12, 100, 105],
            "dst_bytes": [11, 13, 101, 106],
            "dst_port": [80, 80, 443, 443],
            "Label": ["BENIGN", "BENIGN", "ATTACK", "ATTACK"],
        }
    ).to_csv(dataset_path, index=False)
    return dataset_path


def _worker_task() -> dict[str, object]:
    return {
        "task_id": "task_001_dependency_source_analysis",
        "hypothesis_id": "hyp_002_strong_dependency_pairs",
        "task_scope": "Determine whether correlated pairs stem from duplication.",
        "allowed_actions": ["relation_verification", "shortcut_verification"],
        "local_context_refs": ["e13"],
        "stop_conditions": [
            "Stop when local dependency evidence resolves the question.",
        ],
    }


def _worker_runtime_refs(dataset_path: Path) -> dict[str, object]:
    return {
        "tool_handles": {},
        "dataset_handles": {
            "dataset_path": str(dataset_path),
            "semantic_substrate": {
                "compressed_regions": [
                    {
                        "region_id": "region-1",
                        "summary": "Correlated pair src_bytes and dst_bytes.",
                        "feature_scope": {
                            "features": ["src_bytes", "dst_bytes"],
                            "feature_groups": ["flow_size"],
                            "locality": {
                                "scope_type": "partition_global",
                                "scope_value": "batch-001",
                                "localized": False,
                                "notes": ["Dependency evidence."],
                            },
                        },
                        "evidence_refs": ["e13"],
                    }
                ],
                "preserved_weak_signals": [],
                "contradictions": [],
                "unresolved_tensions": [],
            },
        },
        "budget_rules": {"max_steps": 4, "max_retries": 1},
    }


def test_bug_004_result_repair_prompt_includes_prior_response_and_valid_evidence_refs(
    tmp_path: Path,
):
    dataset_path = _write_dataset(tmp_path)
    seen_prompts: list[str] = []
    bad_ref = "task_001_dependency_source_analysis_step_04_call_01"
    valid_ref = "task_001_dependency_source_analysis_step_03"
    responses = iter(
        [
            json.dumps({"decision": "continue", "reasoning": "Initial pass."}),
            json.dumps({"decision": "continue", "reasoning": "Plan relation check."}),
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Run direct relation verification.",
                    "actions": [
                        {
                            "action_class": "relation_verification",
                            "context_ref": "e13",
                            "feature_name": "src_bytes",
                            "related_feature_name": "dst_bytes",
                        }
                    ],
                }
            ),
            # Attempt 0 at step 4 (final_synthesis): hallucinates non-existent ref
            json.dumps(
                {
                    "decision": "finish",
                    "reasoning": "Attempt 0 synthesis.",
                    "worker_result": {
                        "task_id": "task_001_dependency_source_analysis",
                        "hypothesis_id": "hyp_002_strong_dependency_pairs",
                        "status": "completed",
                        "findings": ["src_bytes and dst_bytes show strong correlation."],
                        "evidence_refs": [valid_ref, bad_ref],
                        "contradictions": [],
                        "limitations": ["Single feature pair tested."],
                    },
                }
            ),
            # Attempt 1 (result_repair): repairs cleanly once valid refs & prior response are visible
            json.dumps(
                {
                    "decision": "finish",
                    "reasoning": "Attempt 1 repaired synthesis.",
                    "worker_result": {
                        "task_id": "task_001_dependency_source_analysis",
                        "hypothesis_id": "hyp_002_strong_dependency_pairs",
                        "status": "completed",
                        "findings": ["src_bytes and dst_bytes show strong correlation."],
                        "evidence_refs": [valid_ref],
                        "contradictions": [],
                        "limitations": ["Single feature pair tested."],
                    },
                }
            ),
        ]
    )

    def _mock_llm(prompt_text: str) -> str:
        seen_prompts.append(prompt_text)
        return next(responses)

    bundle = run_worker(
        _worker_task(),
        _worker_runtime_refs(dataset_path),
        batch_id="batch-bug-004",
        round_id="round-001",
        llm_callable=_mock_llm,
        model_name="gpt-4.1-mini",
        log_dir=str(tmp_path / "worker_runs"),
    )

    assert bundle["component_run"]["status"] == "ok"
    assert len(seen_prompts) == 5

    attempt_0_prompt = seen_prompts[3]
    attempt_1_prompt = seen_prompts[4]

    # First-attempt prompt remains free of repair sections
    assert "REPAIR_NOTE:" not in attempt_0_prompt
    assert "PREVIOUS_INVALID_RESPONSE:" not in attempt_0_prompt
    assert "VALID_EVIDENCE_REFS:" not in attempt_0_prompt

    # Retry prompt exposes both the exact allowlist and the offending Attempt 0 JSON
    assert "REPAIR_NOTE:" in attempt_1_prompt
    assert bad_ref in attempt_1_prompt
    assert "VALID_EVIDENCE_REFS:" in attempt_1_prompt
    assert valid_ref in attempt_1_prompt.split("VALID_EVIDENCE_REFS:", 1)[1]
    assert "PREVIOUS_INVALID_RESPONSE:" in attempt_1_prompt
    assert "Attempt 0 synthesis." in attempt_1_prompt.split(
        "PREVIOUS_INVALID_RESPONSE:", 1
    )[1]


def test_bug_004_step_repair_prompt_includes_prior_invalid_response(tmp_path: Path):
    dataset_path = _write_dataset(tmp_path)
    seen_prompts: list[str] = []
    responses = iter(
        [
            json.dumps({"decision": "continue", "reasoning": "Initial pass."}),
            json.dumps({"decision": "continue", "reasoning": "Plan check."}),
            # Invalid action_class triggers step_repair
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Invalid step_repair test action.",
                    "actions": [
                        {
                            "action_class": "distribution_verification",
                            "context_ref": "e13",
                            "feature_name": "src_bytes",
                        }
                    ],
                }
            ),
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Repaired action.",
                    "actions": [
                        {
                            "action_class": "relation_verification",
                            "context_ref": "e13",
                            "feature_name": "src_bytes",
                            "related_feature_name": "dst_bytes",
                        }
                    ],
                }
            ),
            json.dumps(
                {
                    "decision": "finish",
                    "reasoning": "Done.",
                    "worker_result": {
                        "task_id": "task_001_dependency_source_analysis",
                        "hypothesis_id": "hyp_002_strong_dependency_pairs",
                        "status": "completed",
                        "findings": ["Correlation confirmed."],
                        "evidence_refs": ["task_001_dependency_source_analysis_step_03"],
                        "contradictions": [],
                        "limitations": ["Single pair verified."],
                    },
                }
            ),
        ]
    )

    def _mock_llm(prompt_text: str) -> str:
        seen_prompts.append(prompt_text)
        return next(responses)

    bundle = run_worker(
        _worker_task(),
        _worker_runtime_refs(dataset_path),
        batch_id="batch-bug-004-step",
        round_id="round-001",
        llm_callable=_mock_llm,
        model_name="gpt-4.1-mini",
        log_dir=str(tmp_path / "worker_runs"),
    )

    assert bundle["component_run"]["status"] == "ok"
    repair_prompt = seen_prompts[3]
    assert "PREVIOUS_INVALID_RESPONSE:" in repair_prompt
    assert "Invalid step_repair test action." in repair_prompt.split(
        "PREVIOUS_INVALID_RESPONSE:", 1
    )[1]


def test_worker_reconciles_partial_call_suffix_typo_after_retry_exhausted(tmp_path: Path):
    """If LLM repeats a call-ID typo alongside valid refs after retry, resolve it deterministically."""
    dataset_path = _write_dataset(tmp_path)
    valid_ref_1 = "task_001_dependency_source_analysis_step_03_call_01"
    valid_ref_2 = "task_001_dependency_source_analysis_step_03_call_02"
    typo_ref = "task_001_03_call_02"  # dropped '_dependency_source_analysis_step_'
    bad_synth = json.dumps(
        {
            "decision": "finish",
            "reasoning": "Synthesis with call-ID typo.",
            "worker_result": {
                "task_id": "task_001_dependency_source_analysis",
                "hypothesis_id": "hyp_002_strong_dependency_pairs",
                "status": "completed",
                "findings": ["src_bytes and dst_bytes show strong correlation."],
                "evidence_refs": [valid_ref_1, typo_ref],
                "contradictions": [],
                "limitations": ["Single feature pair tested."],
            },
        }
    )
    responses = iter(
        [
            json.dumps({"decision": "continue", "reasoning": "Initial pass."}),
            json.dumps({"decision": "continue", "reasoning": "Plan relation check."}),
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Run two relation checks.",
                    "actions": [
                        {
                            "action_class": "relation_verification",
                            "context_ref": "e13",
                            "feature_name": "src_bytes",
                            "related_feature_name": "dst_bytes",
                        },
                        {
                            "action_class": "shortcut_verification",
                            "context_ref": "e13",
                            "feature_name": "src_bytes",
                        },
                    ],
                }
            ),
            bad_synth,
            bad_synth,
        ]
    )

    bundle = run_worker(
        {
            **_worker_task(),
            "allowed_actions": ["relation_verification", "shortcut_verification"],
        },
        _worker_runtime_refs(dataset_path),
        batch_id="batch-typo-reconcile",
        round_id="round-001",
        llm_callable=lambda _: next(responses),
        model_name="gpt-4.1-mini",
        log_dir=str(tmp_path / "worker_runs"),
    )

    assert bundle["component_run"]["status"] == "ok"
    assert bundle["worker_result"]["evidence_refs"] == [valid_ref_1, valid_ref_2]
    assert any(
        ev.get("retry_kind") == "deterministic_evidence_ref_reconciliation"
        for ev in bundle["retry_events"]
    )
