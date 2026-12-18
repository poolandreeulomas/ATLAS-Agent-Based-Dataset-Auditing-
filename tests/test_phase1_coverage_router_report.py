"""Regression tests for PR-1C (full-feature overview coverage) and PR-1D (disabled tools, router, final_batch_report)."""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd
import pytest

from atlas.data_io.dataset_config import get_dataset_config
from atlas.components.reporting.input_resolver import (
    build_researcher_audit_context,
    build_structural_context,
    resolve_report_context,
)
from atlas.components.reporting.prompt_builder import build_final_batch_report_prompt
from atlas.components.router.context_reducer import project_router_context_min
from atlas.components.semantic_extraction.input_builder import build_overview_summary_min
from atlas.runtime.state.schema import CanonicalBatchState, InterpretiveHypothesis, StateRevisionRecord
from atlas.tools.contracts import normalize_legacy_tool_result
from atlas.tools.neighborhood_consistency_analysis import neighborhood_consistency_analysis
from atlas.tools.registry import get_tool_capability_records, is_tool_enabled
from atlas.tools.validator import validate_tool_result


def test_overview_summary_min_covers_all_features_without_truncation(tmp_path: Path):
    """All numeric columns including high-asymmetry features must appear in feature_scope_refs."""
    rng = np.random.default_rng(7)
    n_benign, n_attack = 400, 200
    data: dict[str, object] = {}
    for i in range(25):
        data[f"feat_{i:02d}"] = rng.normal(loc=0.0, scale=1.0, size=n_benign + n_attack)
    # High-contrast diversity asymmetry feature (mimics Init_Win_bytes_forward)
    data["Init_Win_bytes_forward"] = np.concatenate(
        [rng.integers(1, 5000, size=n_benign), rng.choice([29200, 8192, 64240], size=n_attack)]
    )
    data["Label"] = ["BENIGN"] * n_benign + ["DoS Hulk"] * n_attack
    csv_path = tmp_path / "Wednesday-workingHours.pcap_ISCX.csv"
    pd.DataFrame(data).to_csv(csv_path, index=False)

    overview = build_overview_summary_min(csv_path, batch_id="b_cov_test")
    expected_features = {f"feat_{i:02d}" for i in range(25)} | {"Init_Win_bytes_forward"}
    assert expected_features.issubset(set(overview["feature_scope_refs"]))
    # Verify asymmetry feature surfaced with its own signal or in top features
    assert any("Init_Win_bytes_forward" in rec.get("feature_names", []) for rec in overview["evidence_records"])


def test_disabled_neighborhood_tool_filtered_from_registry_and_router(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS", "0")
    assert is_tool_enabled("neighborhood_consistency_analysis") is False
    records = get_tool_capability_records()
    assert "neighborhood_consistency_analysis" not in records

    projected = project_router_context_min(
        {"tool_capability_refs": sorted(records.keys()), "related_substrate_refs": ["e1"]},
        tool_capability_catalog=records,
    )
    assert "local_consistency_verification" not in projected["available_action_classes"]

    # Direct invocation should normalize to status="skipped" and pass validate_tool_result
    csv_path = tmp_path / "tiny.csv"
    pd.DataFrame({"f1": [1, 2, 3, 4, 5, 6], "Label": ["BENIGN", "BENIGN", "BENIGN", "DoS", "DoS", "DoS"]}).to_csv(
        csv_path, index=False
    )
    raw = neighborhood_consistency_analysis("f1", csv_path)
    norm = normalize_legacy_tool_result(call_id="t1", tool_name="neighborhood_consistency_analysis", legacy_result=raw)
    assert norm["status"] == "skipped"
    assert any(lim.get("code") == "TOOL_DISABLED" for lim in norm["limitations"])
    assert validate_tool_result(norm)["ok"] is True


def test_final_batch_report_prompt_and_input_resolver_fixes():
    state = CanonicalBatchState(
        batch_id="b_fbr",
        state_version=4,
        structural_substrate={
            "compressed_regions": [{"summary": "Region A"}],
            "preserved_weak_signals": [{"descriptor": "Weak signal X"}],
            "contradictions": [{"description": "Contradiction via description key"}],
            "unresolved_tensions": [{"description": "Tension via description key"}],
        },
        interpretive_hypotheses=[
            InterpretiveHypothesis(
                hypothesis_id="h1",
                summary="Test hyp",
                status="unresolved",
                merged_findings=["Finding 1"],
                revision_count=1,
            )
        ],
        revision_log=[
            StateRevisionRecord(
                round_id="round-001",
                hypothesis_id="h1",
                state_version=2,
                applied_updates=[{"field": "merged_findings", "reason": "Confirmed exact duplication"}],
            )
        ],
    )

    researcher_ctx = build_researcher_audit_context(state)
    assert researcher_ctx["major_updates"] == ["merged_findings: Confirmed exact duplication"]

    struct_ctx = build_structural_context(state)
    assert struct_ctx["contradictions"] == ["Contradiction via description key"]
    assert struct_ctx["unresolved_tensions"] == ["Tension via description key"]

    unsw_cfg = get_dataset_config("unsw_nb15")
    ctx = resolve_report_context(state, "UNSW_NB15_testing-set.csv", dataset_config=unsw_cfg)
    assert any("UNSW-NB15" in s for s in ctx["partition_audit_context"]["semantics"])

    prompt = build_final_batch_report_prompt(
        partition_name="UNSW_NB15_testing-set.csv",
        partition_audit_context=ctx["partition_audit_context"],
        intended_behavioral_scenario=ctx["intended_behavioral_scenario"],
        researcher_audit_context=ctx["researcher_audit_context"],
        investigated_findings=ctx["investigated_findings"],
        additional_findings=ctx["additional_findings"],
    )
    assert "DO NOT RETURN MARKDOWN" not in prompt
    assert "RETURN ONLY A FULLY VALID OUTPUT OBJECT" not in prompt
    assert "merged_findings: Confirmed exact duplication" in prompt
