"""Reproducing regression tests for BUG-001 (DatasetConfig in worker_runtime_refs)
and BUG-002 (bare except TypeError re-executing execute_round in orchestrator).
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from data.dataset_config import create_custom_dataset_config
from phase3_runtime import orchestrator
from phase3_runtime.context_builder import build_worker_runtime_refs
from worker.runner import run_worker


def _write_custom_csv(tmp_path: Path) -> Path:
    csv_path = tmp_path / "custom_net.csv"
    pd.DataFrame(
        {
            "src_bytes": [10, 12, 100, 105],
            "dst_bytes": [11, 13, 101, 106],
            "attack_flag": ["clean", "clean", "bad", "bad"],
        }
    ).to_csv(csv_path, index=False)
    return csv_path


def _minimal_substrate() -> dict[str, object]:
    return {
        "compressed_regions": [
            {
                "region_id": "region-1",
                "summary": "Flow size coupling.",
                "feature_scope": {
                    "features": ["src_bytes", "dst_bytes"],
                    "feature_groups": ["flow_size"],
                    "locality": {
                        "scope_type": "partition_global",
                        "scope_value": "batch-001",
                        "localized": False,
                        "notes": ["Flow size coupling."],
                    },
                },
                "evidence_refs": ["e1"],
            }
        ],
        "preserved_weak_signals": [],
        "contradictions": [],
        "unresolved_tensions": [],
    }


def test_bug_001_worker_accepts_and_persists_runtime_refs_with_dataset_config(tmp_path: Path) -> None:
    """BUG-001: build_worker_runtime_refs(..., dataset_config=cfg) must pass worker validation and JSON persistence."""
    csv_path = _write_custom_csv(tmp_path)
    cfg = create_custom_dataset_config(
        csv_path,
        label_column="attack_flag",
        normal_labels=["clean"],
    )
    runtime_refs = build_worker_runtime_refs(
        router_context_min={"execution_budget": {"max_worker_steps": 4, "max_retries": 1}},
        semantic_substrate=_minimal_substrate(),
        dataset_path=csv_path,
        dataset_config=cfg,
    )
    worker_task = {
        "task_id": "task-1",
        "hypothesis_id": "hyp-1",
        "task_scope": "Check src_bytes and dst_bytes relation.",
        "allowed_actions": ["relation_verification"],
        "local_context_refs": ["e1"],
        "stop_conditions": ["Stop after verification."],
    }
    responses = iter(
        [
            json.dumps({"decision": "continue", "reasoning": "Bootstrap."}),
            json.dumps({"decision": "continue", "reasoning": "Strategy."}),
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Run relation check.",
                    "actions": [
                        {
                            "action_class": "relation_verification",
                            "context_ref": "e1",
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
                        "task_id": "task-1",
                        "hypothesis_id": "hyp-1",
                        "status": "completed",
                        "findings": ["Strong relation verified."],
                        "evidence_refs": ["task-1_step_03"],
                        "contradictions": [],
                        "limitations": [],
                    },
                }
            ),
        ]
    )

    bundle = run_worker(
        worker_task,
        runtime_refs,
        batch_id="batch-bug-001",
        round_id="round-001",
        llm_callable=lambda _prompt: next(responses),
        log_dir=str(tmp_path / "worker_runs"),
        caller_mode="test",
    )
    assert bundle["component_run"]["validation_ok"] is True
    assert bundle["validation_report"]["runtime_refs_validation"]["ok"] is True
    assert bundle["component_run"]["result_committed"] is True


def test_bug_002_orchestrator_does_not_reexecute_round_on_internal_type_error(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """BUG-002: Internal TypeError inside execute_round must fail once, not re-execute the entire round."""
    csv_path = _write_custom_csv(tmp_path)
    monkeypatch.setattr(
        orchestrator,
        "build_initial_semantic_inputs",
        lambda *a, **k: {"overview_summary_min": {}, "partition_context": {}},
    )
    monkeypatch.setattr(
        orchestrator,
        "build_initial_analysis_context",
        lambda *a, **k: {"partition_context_ref": {}},
    )
    monkeypatch.setattr(
        orchestrator,
        "run_semantic_extraction",
        lambda *a, **k: {
            "component_run": {"validation_ok": True},
            "parsed_output": _minimal_substrate(),
            "artifact_paths": {"component_run_path": str(tmp_path / "sem.json")},
        },
    )
    monkeypatch.setattr(
        orchestrator,
        "run_investigation_analysis",
        lambda *a, **k: {
            "component_run": {"validation_ok": True},
            "parsed_output": {"analysis_id": "a1", "hypotheses": []},
            "artifact_paths": {"component_run_path": str(tmp_path / "ia.json")},
        },
    )

    call_count = 0

    def failing_execute_round(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        raise TypeError("internal serialization TypeError")

    monkeypatch.setattr(orchestrator, "execute_round", failing_execute_round)

    result = orchestrator.run_phase3a_batch(
        csv_path,
        batch_id="batch-bug-002",
        execution_mode="full_round",
        log_dir=tmp_path / "runtime_runs",
        caller_mode="test",
    )

    assert result["component_run"]["status"] == "failed"
    assert call_count == 1
