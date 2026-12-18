"""Tests for PR-2B: Adaptive 10-step Structured ReAct worker, 3-level capped memory, and canonical dedup."""

from __future__ import annotations

import json
from pathlib import Path
import pandas as pd

from atlas.runtime.partition.batch_evidence_store import BatchEvidenceStore
from atlas.components.worker.runner import run_worker
from atlas.components.worker.validator import validate_worker_step_decision


def _write_fixture(tmp_path: Path) -> Path:
    path = tmp_path / "adaptive_fixture.csv"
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
                        "summary": "Dataset duplication and feature dependency.",
                        "feature_scope": {"features": ["src_bytes", "dst_bytes", "dst_port"]},
                        "evidence_refs": ["e1", "e2"],
                    }
                ],
                "preserved_weak_signals": [],
                "contradictions": [],
                "unresolved_tensions": [],
            },
        },
        "budget_rules": {"max_steps": max_steps, "max_retries": 1},
    }


def test_adaptive_worker_auto_finishes_step2_when_novel_actions_exhausted(tmp_path: Path):
    """Single-tool duplication task must run Step 1 action and auto-force Step 2 finish (2 LLM calls, not 10)."""
    dataset_path = _write_fixture(tmp_path)
    store = BatchEvidenceStore()
    task = {
        "task_id": "h1-dup",
        "hypothesis_id": "h1",
        "task_scope": "Measure dataset-level exact duplication.",
        "allowed_actions": ["duplication_verification"],
        "local_context_refs": ["e1"],
        "stop_conditions": ["Stop once exact duplicate count and ratio are verified."],
    }

    calls = iter(
        [
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Run dataset duplication verification as the primary check.",
                    "actions": [{"action_class": "duplication_verification", "context_ref": "e1"}],
                }
            ),
            json.dumps(
                {
                    "decision": "finish",
                    "reasoning": "Stop condition satisfied by h1-dup_step_01.",
                    "worker_result": {
                        "task_id": "h1-dup",
                        "hypothesis_id": "h1",
                        "status": "completed",
                        "findings": ["Exact duplicate rows verified."],
                        "evidence_refs": ["h1-dup_step_01"],
                        "contradictions": [],
                        "limitations": [],
                    },
                }
            ),
        ]
    )

    bundle = run_worker(
        task,
        _runtime_refs(dataset_path, max_steps=10),
        batch_id="b1",
        round_id="round-001",
        llm_callable=lambda p: next(calls),
        log_dir=str(tmp_path / "wlogs"),
        step_protocol="adaptive",
        batch_evidence_store=store,
    )

    assert bundle["validation_report"]["ok"] is True
    assert bundle["runtime_metrics"]["steps_used"] == 2
    assert bundle["prompt_snapshots"][0]["step_mode"] == "initial_plan_and_acquire"
    assert bundle["prompt_snapshots"][1]["step_mode"] == "final_synthesis"
    assert len(bundle["prompt_snapshots"][0]["prompt_text"]) < 12000
    assert store.telemetry_summary()["worker_early_finishes"] == 1
    assert store.telemetry_summary()["stored_facts"] == 1


def test_canonical_dedup_rejects_same_feature_across_different_context_refs():
    """Intra-step duplicate check must reject same (action_class, feature_name) even with different context_ref."""
    step = {
        "decision": "action",
        "reasoning": "Test duplicate bypass.",
        "actions": [
            {"action_class": "distribution_verification", "context_ref": "e1", "feature_name": "dst_port"},
            {"action_class": "distribution_verification", "context_ref": "e2", "feature_name": "dst_port"},
        ],
    }
    report = validate_worker_step_decision(
        step,
        allowed_actions={"distribution_verification"},
        known_context_refs={"e1", "e2"},
        allowed_decisions={"action"},
    )
    assert report["ok"] is False
    assert any("Duplicate action within the same step" in err["message"] for err in report["errors"])


def test_cross_worker_batch_memory_allows_legal_citation_and_enforces_caps(tmp_path: Path):
    """Second worker seeing BATCH_PRIOR_FACTS can legally cite origin_call_id without re-running the tool."""
    dataset_path = _write_fixture(tmp_path)
    store = BatchEvidenceStore()
    refs = _runtime_refs(dataset_path, max_steps=10)

    # Worker 1 verifies dst_port shortcut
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
                    "reasoning": "Direct shortcut verification for dst_port.",
                    "actions": [
                        {"action_class": "shortcut_verification", "context_ref": "e1", "feature_name": "dst_port"}
                    ],
                }
            ),
            json.dumps(
                {
                    "decision": "finish",
                    "reasoning": "Verified dst_port via w1_step_01.",
                    "worker_result": {
                        "task_id": "w1",
                        "hypothesis_id": "h4",
                        "status": "completed",
                        "findings": ["dst_port has strong shortcut signal."],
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

    # Worker 2 targets dst_port with shortcut + distribution; cites w1_step_01 directly!
    t2 = {
        "task_id": "w2",
        "hypothesis_id": "h4",
        "task_scope": "Cross-check dst_port distribution alongside prior shortcut.",
        "allowed_actions": ["shortcut_verification", "distribution_verification"],
        "local_context_refs": ["e1"],
        "stop_conditions": ["Check distribution and cite shortcut."],
    }
    w2_calls = iter(
        [
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Shortcut already verified in BATCH_PRIOR_FACTS; run distribution only.",
                    "actions": [
                        {"action_class": "distribution_verification", "context_ref": "e1", "feature_name": "dst_port"}
                    ],
                }
            ),
            json.dumps(
                {
                    "decision": "finish",
                    "reasoning": "Both shortcut (w1_step_01) and distribution (w2_step_01) verified.",
                    "worker_result": {
                        "task_id": "w2",
                        "hypothesis_id": "h4",
                        "status": "completed",
                        "findings": ["dst_port shortcut confirmed with class concentration."],
                        "evidence_refs": ["w1_step_01", "w2_step_01"],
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
    assert "BATCH_PRIOR_FACTS" in b2["prompt_snapshots"][0]["prompt_text"]
    assert "w1_step_01" in b2["prompt_snapshots"][0]["prompt_text"]
    assert store.telemetry_summary()["batch_memory_citations"] == 1

    # Verify Router projection stays within hard cap
    router_proj = store.project_for_router(target_features={"dst_port"}, max_chars=800)
    assert "dst_port" in router_proj
    assert "shortcut_verification" in router_proj["dst_port"]
    assert len(json.dumps(router_proj)) <= 800
