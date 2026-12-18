"""Verification tests for Ola 1 improvements (excluding Ola 2 features)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pandas as pd

from atlas.components.aggregation.input_resolver import build_normalized_inputs
from atlas.data_io.dataset_config import DatasetConfig, create_custom_dataset_config
from atlas.components.reporting.input_resolver import build_structural_context
from atlas.components.reporting.numeric_verifier import verify_report_numeric_fidelity
from atlas.components.reporting.runner import run_final_batch_report
from atlas.runtime.partition.batch_evidence_store import BatchEvidenceStore
from atlas.components.router.prompt_builder import build_router_prompt
from atlas.runtime.state.schema import CanonicalBatchState, InterpretiveHypothesis
from atlas.tools.contracts import extract_compact_tool_summary
from atlas.tools.registry import get_tool_capability_records, run_tool
from atlas.components.worker.contracts import canonical_action_signature, canonical_tool_key
from atlas.components.worker.execution_adapter import build_action_tool_map, execute_worker_action
from atlas.components.worker.validator import validate_worker_step_decision


def _make_unsw_like_dataset(tmp_path: Path, n: int = 240) -> tuple[Path, object, pd.DataFrame]:
    rng = np.random.default_rng(42)
    half = n // 2
    df = pd.DataFrame(
        {
            "state": np.array([1] * (half - 10) + [2] * 10 + [0] * (half - 20) + [2] * 20),
            "proto": np.array([0] * half + [1] * half),
            "sttl": np.concatenate([rng.normal(31.0, 1.0, half), rng.normal(254.0, 1.0, half)]),
            "dttl": np.concatenate([rng.normal(29.0, 1.0, half), rng.normal(252.0, 1.0, half)]),
            "dpkts": np.concatenate([rng.integers(5, 30, size=half), rng.integers(1, 5, size=half)]),
            "sbytes": np.concatenate([rng.integers(500, 1500, size=half), rng.integers(40, 200, size=half)]),
            "attack_cat": np.array(["Normal"] * half + ["Exploits"] * (half // 2) + ["Fuzzers"] * (half - half // 2)),
            "Label": np.array([0] * half + [1] * half),
        }
    )
    df.attrs["categorical_inverse_codebooks"] = {
        "state": {0: "INT", 1: "FIN", 2: "CON"},
        "proto": {0: "tcp", 1: "udp"},
    }
    df.attrs["auxiliary_columns"] = {"attack_cat": df["attack_cat"].tolist()}
    csv_path = tmp_path / "unsw_like.csv"
    df.to_csv(csv_path, index=False)
    cfg = DatasetConfig(
        dataset_name=csv_path.name,
        label_column="Label",
        normal_labels=["0", "BENIGN", "Normal"],
        ignored_columns=["attack_cat"],
        auxiliary_stratification_columns=["attack_cat"],
    )
    return csv_path, cfg, df


def test_joint_conditional_feature_analysis_and_canonical_direction(tmp_path: Path) -> None:
    """Ola 1.1: conditional_feature_analysis supports comma-separated multi-feature conditioning and preserves direction."""
    csv_path, cfg, df = _make_unsw_like_dataset(tmp_path)
    valid_feats = ["state", "proto", "sttl", "dttl", "dpkts", "sbytes"]

    res = run_tool(
        "conditional_feature_analysis",
        "dpkts",
        csv_path,
        config=cfg,
        dataset_frame=df,
        valid_numeric_features=valid_feats,
        related_feature_name="sttl,dttl,state",
    )
    assert res["ok"] is True
    metrics = res["evidence"]["metrics"]
    assert metrics["target_feature"] == "dpkts"
    assert metrics["conditioning_count"] == 3
    assert metrics["conditioning_features"] == ["dttl", "state", "sttl"]
    assert metrics["direction"] == "dpkts | dttl,state,sttl"

    compact = extract_compact_tool_summary("conditional_feature_analysis", res["evidence"])
    assert compact["target"] == "dpkts"
    assert compact["cond_on"] == "dttl,state,sttl"

    # Order of comma-separated conditioning list normalizes canonically, while target direction stays distinct
    sig_a = canonical_action_signature("conditional_contribution_verification", "dpkts", "sttl,dttl,state")
    sig_b = canonical_action_signature("conditional_contribution_verification", "dpkts", "state, sttl, dttl")
    sig_rev = canonical_action_signature("conditional_contribution_verification", "sttl", "dpkts")
    assert sig_a == sig_b
    assert sig_a != sig_rev
    assert canonical_tool_key("conditional_feature_analysis", "dpkts", "sttl,dttl") == canonical_tool_key(
        "conditional_feature_analysis", "dpkts", "dttl,sttl"
    )


def test_subgroup_stratified_analysis_tool_worker_and_registry(tmp_path: Path) -> None:
    """Ola 1.2a: subgroup_stratified_analysis works on decoded categoricals, __auxiliary__, and via worker adapter."""
    registry_tools = list(get_tool_capability_records(include_disabled=True).keys())
    assert len(registry_tools) == 13
    assert "subgroup_stratified_analysis" in registry_tools

    csv_path, cfg, df = _make_unsw_like_dataset(tmp_path)
    valid_feats = ["state", "proto", "sttl", "dttl", "dpkts", "sbytes"]

    # 1. Decoded categorical + within-stratum partner CV accuracy
    res = run_tool(
        "subgroup_stratified_analysis",
        "state",
        csv_path,
        config=cfg,
        dataset_frame=df,
        valid_numeric_features=valid_feats,
        related_feature_name="sbytes",
    )
    assert res["ok"] is True
    metrics = res["evidence"]["metrics"]
    assert metrics["stratum_feature"] == "state"
    assert metrics["partner_feature"] == "sbytes"
    assert metrics["discretization_mode"] == "exact_values"
    strata_values = {row["value"] for row in metrics["subgroups"]}
    assert strata_values == {"INT (code=0)", "FIN (code=1)", "CON (code=2)"}
    assert any("within_stratum_partner_cv_acc" in row for row in metrics["subgroups"])

    compact = extract_compact_tool_summary("subgroup_stratified_analysis", res["evidence"])
    assert "rate_spread" in compact
    assert compact["unique_strata"] == 3
    assert isinstance(compact["top_strata"], str) and "FIN (code=1)" in compact["top_strata"]

    # 2. Auxiliary attack_cat stratification without requiring a numeric feature name
    aux_res = run_tool(
        "subgroup_stratified_analysis",
        "__auxiliary__",
        csv_path,
        config=cfg,
        dataset_frame=df,
        valid_numeric_features=valid_feats,
    )
    assert aux_res["ok"] is True
    aux_vals = {row["value"] for row in aux_res["evidence"]["metrics"]["subgroups"]}
    assert {"Normal", "Exploits", "Fuzzers"}.issubset(aux_vals)

    # 3. Worker validator + execution_adapter allow omitting feature_name for subgroup_stratification_verification
    decision = {
        "decision": "action",
        "reasoning": "Inspect attack_cat subgroup stratification.",
        "actions": [
            {
                "action_class": "subgroup_stratification_verification",
                "context_ref": "sub-1",
            }
        ],
    }
    val = validate_worker_step_decision(
        decision,
        allowed_actions={"subgroup_stratification_verification"},
        known_context_refs={"sub-1"},
    )
    assert val["ok"] is True

    action_map_res = build_action_tool_map(["subgroup_stratification_verification"])
    assert action_map_res["ok"] is True
    exec_out = execute_worker_action(
        decision["actions"][0],
        task_id="t_sub",
        step_index=1,
        action_tool_map=action_map_res["action_tool_map"],
        capability_records=get_tool_capability_records(),
        runtime_dataset={
            "dataset_path": str(csv_path),
            "config": cfg,
            "dataset_frame": df,
            "valid_numeric_features": valid_feats,
        },
        local_context_index={"sub-1": {"feature_names": valid_feats}},
    )
    assert exec_out["execution_ok"] is True
    assert exec_out["tool_name"] == "subgroup_stratified_analysis"


def test_duplication_analysis_top_groups_and_dedup_shares(tmp_path: Path) -> None:
    """Ola 1.2b: duplication_analysis surfaces decoded top_duplicate_groups, dedup_class_shares, and top_conflict_groups."""
    csv_path = tmp_path / "dup_groups.csv"
    rows = []
    # 25 identical benign duplicates with state=1 (FIN), proto=0 (tcp)
    for _ in range(25):
        rows.append({"state": 1, "proto": 0, "sttl": 31.0, "Label": "BENIGN"})
    # Conflict group: 4 benign + 6 attack with identical features
    for _ in range(4):
        rows.append({"state": 0, "proto": 1, "sttl": 254.0, "Label": "BENIGN"})
    for _ in range(6):
        rows.append({"state": 0, "proto": 1, "sttl": 254.0, "Label": "ATTACK"})
    # Unique rows
    for i in range(10):
        rows.append({"state": 2, "proto": 0, "sttl": float(40 + i), "Label": "ATTACK"})

    df = pd.DataFrame(rows)
    df.attrs["categorical_inverse_codebooks"] = {
        "state": {0: "INT", 1: "FIN", 2: "CON"},
        "proto": {0: "tcp", 1: "udp"},
    }
    df.to_csv(csv_path, index=False)
    cfg = create_custom_dataset_config(csv_path.name, "Label", ["BENIGN"])

    res = run_tool(
        "duplication_analysis",
        "__dataset__",
        csv_path,
        config=cfg,
        dataset_frame=df,
        valid_numeric_features=["state", "proto", "sttl"],
    )
    assert res["ok"] is True
    m = res["evidence"]["metrics"]
    assert m["top_duplicate_groups"], "Expected decoded top_duplicate_groups"
    assert "FIN" in str(m["top_duplicate_groups"][0]["sample_values"]["state"])
    assert m["dedup_class_shares"]
    assert m["top_conflict_groups"]
    assert m["top_conflict_groups"][0]["rows"] == 10

    compact = extract_compact_tool_summary("duplication_analysis", res["evidence"])
    assert "top_dup_group" in compact
    assert "top_conflict_group" in compact


def test_digest_structural_substrate_and_numeric_verifier(tmp_path: Path) -> None:
    """Ola 1.3: supporting_patterns, auxiliary_categorical_concentration, and numeric_fidelity_report work end-to-end."""
    # 1. Structural substrate includes supporting_patterns
    substrate = {
        "compressed_regions": [
            {
                "region_id": "reg_01",
                "region_name": "TTL & State Block",
                "features": ["sttl", "dttl", "state"],
                "supporting_patterns": ["sttl=254 concentrates in Exploits", "state=INT dominates attacks"],
            }
        ]
    }
    # 1. BatchEvidenceStore digest propagates auxiliary_categorical_concentration & partition_class_summary
    store = BatchEvidenceStore()
    digest = store.build_verified_metrics_digest(
        partition_class_summary={"total_rows": 240, "benign_rows": 120, "attack_rows": 120},
        auxiliary_class_distribution={"Normal": 120, "Exploits": 60, "Fuzzers": 60},
        auxiliary_categorical_concentration=["state=INT: Exploits=50, Fuzzers=50"],
        max_chars=7500,
    )
    assert digest["partition_class_summary"]["total_rows"] == 240
    assert digest["auxiliary_class_distribution"]["Exploits"] == 60
    assert any("state=INT" in line for line in digest["auxiliary_categorical_concentration"])

    # 2. Structural substrate includes supporting_patterns via CanonicalBatchState
    state = CanonicalBatchState(
        batch_id="ola1-report-test",
        state_version=1,
        structural_substrate=substrate,
        interpretive_hypotheses=[
            InterpretiveHypothesis(
                hypothesis_id="h_sttl",
                summary="TTL shortcut in sttl.",
                status="supported",
                evidence_refs=["c1"],
                merged_findings=["sttl reaches 0.9850 CV balanced accuracy."],
                revision_count=1,
            )
        ],
        revision_log=[],
        verified_metrics_digest=digest,
    )
    sc = build_structural_context(state)
    assert any("Supporting patterns:" in r and "sttl=254 concentrates in Exploits" in r for r in sc["structural_regions"])
    # 3. Numeric fidelity verifier distinguishes verified decimals from ungrounded ones
    v_ok = verify_report_numeric_fidelity(
        "The feature `sttl` reached 0.985 CV balanced accuracy on 240 rows.",
        {"verified_feature_metrics": {"sttl": {"cv_balanced_acc": 0.985}}, "partition_class_summary": {"total_rows": 240}},
    )
    assert v_ok["checked"] is True
    assert v_ok["fidelity_ratio"] == 1.0
    assert v_ok["unmatched_decimal_count"] == 0

    v_bad = verify_report_numeric_fidelity(
        "The feature `sttl` reached 0.985 and also 0.4321 unverified.",
        {"verified_feature_metrics": {"sttl": {"cv_balanced_acc": 0.985}}},
    )
    assert v_bad["unmatched_decimal_count"] == 1
    assert "0.4321" in v_bad["unmatched_samples"]

    # 4. run_final_batch_report renders STRUCTURAL SUBSTRATE OVERVIEW + digest and persists numeric_fidelity_report.json
    captured_prompts: list[str] = []

    def _fake_llm(prompt_text: str) -> str:
        captured_prompts.append(prompt_text)
        return "# Audit Report\n\n## Findings\nFeature `sttl` shows 0.985 CV balanced accuracy on 240 rows.\n"

    bundle = run_final_batch_report(
        final_state=state,
        partition_name="unsw_like.csv",
        llm_callable=_fake_llm,
        model_name="gpt-5-mini",
        log_dir=str(tmp_path / "report_out"),
    )
    assert captured_prompts
    assert "STRUCTURAL SUBSTRATE OVERVIEW" in captured_prompts[0]
    assert "Supporting patterns:" in captured_prompts[0]
    assert "VERIFIED QUANTITATIVE EVIDENCE DIGEST" in captured_prompts[0]
    nf_path = Path(bundle["artifact_paths"]["numeric_fidelity_path"])
    assert nf_path.is_file()
    saved_nf = json.loads(nf_path.read_text(encoding="utf-8"))
    assert "checked" in saved_nf


def test_precheck_execution_aggregation_resolution_and_router_pairs(tmp_path: Path, monkeypatch) -> None:
    """Ola 1.4: orchestrator pre-checks duplication & row order, Aggregation resolves precheck_* IDs, and Router sees verified_pairs."""
    csv_path, _, _ = _make_unsw_like_dataset(tmp_path)

    # 1. BatchEvidenceStore: verified_pairs in project_for_router + lookup_metrics_for_call_ids
    store = BatchEvidenceStore()
    store.put(
        tool_name="duplication_analysis",
        action_class="duplication_verification",
        feature_name="__dataset__",
        related_feature_name=None,
        call_id="precheck_duplication_01",
        tool_result={
            "status": "ok",
            "observations": {
                "metrics": {"duplicate_ratio": 0.25, "feature_only_label_conflict_rows": 0},
                "signals": ["exact_duplicates_present"],
                "support": {"total_rows": 240},
            },
        },
    )
    store.put(
        tool_name="conditional_feature_analysis",
        action_class="conditional_contribution_verification",
        feature_name="dpkts",
        related_feature_name="dttl,sttl",
        call_id="c_cond_01",
        tool_result={
            "status": "ok",
            "observations": {
                "metrics": {
                    "target_feature": "dpkts",
                    "conditioning_features": ["dttl", "sttl"],
                    "delta_balanced_accuracy": -0.35,
                },
                "signals": ["redundant_given_conditioning"],
                "support": {"total_rows": 240},
            },
        },
    )
    resolved = store.lookup_metrics_for_call_ids(["precheck_duplication_01", "missing_id"])
    assert "precheck_duplication_01" in resolved
    assert resolved["precheck_duplication_01"]["metrics"]["duplicate_ratio"] == 0.25
    assert "missing_id" not in resolved

    router_proj = store.project_for_router(target_features={"dpkts"}, max_chars=1000)
    assert "verified_pairs" in router_proj
    assert any("dpkts|dttl,sttl" in tag for tag in router_proj["verified_pairs"])

    router_prompt = build_router_prompt(
        batch_id="b1",
        round_id="r1",
        projected_planner_strategy={
            "hypothesis_id": "h_ttl",
            "strategy_notes": "Verify subgroup and conditional contributions.",
        },
        projected_router_context={
            "execution_budget": {"max_tasks": 2},
            "allowed_actions": ["conditional_contribution_verification", "subgroup_stratification_verification"],
            "valid_features": ["dpkts", "sttl", "dttl", "state"],
        },
    )
    assert "CATEGORICAL & SUBGROUP RULE" in router_prompt
    assert "verified_pairs" in router_prompt

    # 2. Aggregation input_resolver picks up precheck_duplication_01 from batch_evidence_store when not in worker_runs
    worker_result_set = {
        "batch_id": "b1",
        "round_id": "r1",
        "hypothesis_id": "h_dup",
        "worker_results": [
            {
                "task_id": "t1",
                "hypothesis_id": "h_dup",
                "status": "completed",
                "findings": ["Duplicates reach 25%."],
                "evidence_refs": ["precheck_duplication_01"],
                "contradictions": [],
                "limitations": [],
                "confidence": "high",
            }
        ],
    }
    norm = build_normalized_inputs(
        worker_result_set,
        batch_evidence_store=store,
    )
    assert "precheck_duplication_01" in norm["verified_tool_metrics"]
    assert norm["verified_tool_metrics"]["precheck_duplication_01"]["metrics"]["duplicate_ratio"] == 0.25

    # 3. Orchestrator runs precheck_duplication_01 and precheck_row_order_01 before round 1
    import atlas.runtime.partition.orchestrator as orch

    captured_store: list[BatchEvidenceStore] = []
    dummy_state = CanonicalBatchState(
        batch_id="ola1-orch-precheck",
        state_version=2,
        structural_substrate={"compressed_regions": []},
        interpretive_hypotheses=[
            InterpretiveHypothesis(
                hypothesis_id="h_1",
                summary="Check dataset",
                status="active",
                evidence_refs=[],
                merged_findings=[],
                revision_count=1,
            )
        ],
        revision_log=[],
    )
    monkeypatch.setattr(orch, "build_initial_semantic_inputs", lambda *a, **k: {"overview_summary_min": {}, "partition_context": {}})
    monkeypatch.setattr(orch, "build_initial_analysis_context", lambda *a, **k: {"partition_context_ref": {}})
    monkeypatch.setattr(orch, "run_semantic_extraction", lambda *a, **k: {
        "component_run": {"validation_ok": True, "status": "ok"},
        "parsed_output": {},
        "artifact_paths": {"component_run_path": str(tmp_path / "se.json")},
    })
    monkeypatch.setattr(orch, "run_investigation_analysis", lambda *a, **k: {
        "component_run": {"validation_ok": True, "status": "ok"},
        "parsed_output": {},
        "artifact_paths": {"component_run_path": str(tmp_path / "ia.json")},
    })

    def fake_execute_round(*args, **kwargs):
        captured_store.append(kwargs["batch_evidence_store"])
        manifest = MagicMock()
        manifest.status = "completed"
        manifest.analysis_mode = "initial"
        manifest.round_id = "round-001"
        manifest.round_index = 1
        manifest.hypothesis_runs = []
        manifest.global_aggregation_path = ""
        manifest.to_dict.return_value = {"round_id": "round-001", "status": "completed"}
        return {
            "round_manifest": manifest,
            "updated_batch_state": dummy_state.to_dict(),
            "state_manager_bundles": [{"artifact_paths": {"component_run_path": str(tmp_path / "sm.json")}}],
            "aggregation_bundles": [],
            "critic_bundle": {},
            "terminal_reason": "max_rounds_reached",
        }

    monkeypatch.setattr(orch, "execute_round", fake_execute_round)
    monkeypatch.setattr(orch, "run_final_batch_report", lambda *a, **k: {
        "report_markdown": "# OK",
        "runtime_metrics": {"status": "ok"},
        "artifact_paths": {"run_dir": tmp_path / "r", "report_path": tmp_path / "r.md"},
    })

    res = orch.run_phase3a_batch(
        dataset_path=csv_path,
        dataset_config=create_custom_dataset_config(csv_path.name, "Label", ["0"]),
        batch_id="ola1-orch-precheck",
        execution_mode="full_batch",
        max_rounds=1,
        log_dir=str(tmp_path / "logs"),
        caller_mode="test",
    )
    assert len(captured_store) == 1
    prechecked = captured_store[0].lookup_metrics_for_call_ids(["precheck_duplication_01", "precheck_row_order_01"])
    assert "precheck_duplication_01" in prechecked
    assert "precheck_row_order_01" in prechecked
    assert res["runtime_metrics"]["memory_telemetry"]["stored_facts"] >= 2


def test_run128_fixes_duplication_projection_round_report_and_port_exact_values(tmp_path: Path) -> None:
    """Run 128 follow-up: dataset precheck line preserves conflict/group counts, round_report gets prechecks/digest, and ports expose top_exact_values."""
    from atlas.components.reporting.round_input_resolver import resolve_round_report_context
    from atlas.runtime.partition.ledger import RoundManifest
    from atlas.components.worker.prompt_builder import build_worker_prompt

    # 1. BatchEvidenceStore dataset precheck projection preserves group/conflict metrics without mid-dict cutoff
    store = BatchEvidenceStore()
    store.put(
        tool_name="duplication_analysis",
        action_class="duplication_verification",
        feature_name="__dataset__",
        related_feature_name=None,
        call_id="precheck_duplication_01",
        tool_result={
            "status": "ok",
            "observations": {
                "metrics": {
                    "duplicate_ratio": 0.0117,
                    "duplicate_count": 2633,
                    "duplicate_group_count": 1307,
                    "max_group_size": 118,
                    "feature_only_label_conflict_rows": 0,
                    "feature_only_label_conflict_groups": 0,
                    "top_duplicate_groups": [{"count": 118, "label": "BENIGN"}],
                    "duplicate_rate_per_class": {"DDoS": 0.0001, "BENIGN": 0.0268},
                },
                "signals": ["minor_duplication"],
                "support": {"total_rows": 225745},
            },
        },
    )
    prior_lines, prior_ids, _ = store.project_for_worker(
        target_features=set(),
        allowed_actions={"duplication_verification"},
    )
    assert "precheck_duplication_01" in prior_ids
    assert len(prior_lines) == 1
    assert "match_scope=exact_full_row_plus_feature_only_conflicts" in prior_lines[0]
    assert "dup_groups=1307" in prior_lines[0]
    assert "label_conflict_rows=0" in prior_lines[0]

    # 2. round_input_resolver includes precheck_duplication_01 and verified_metrics_digest
    state = CanonicalBatchState(
        batch_id="run128-fix-test",
        state_version=2,
        interpretive_hypotheses=[
            InterpretiveHypothesis(
                hypothesis_id="h1",
                summary="Duplication check",
                status="unresolved",
                evidence_refs=["precheck_duplication_01"],
                merged_findings=["2633 duplicates found."],
                last_updated_round="round-001",
                revision_count=1,
            )
        ],
        verified_metrics_digest={"duplication_summary": {"duplicate_rows": 2633}},
    )
    manifest = RoundManifest(
        round_id="round-001",
        round_index=1,
        analysis_mode="initial",
        status="completed",
        selected_hypothesis_ids=["h1"],
        start_state_version=1,
        end_state_version=2,
    )
    round_ctx = resolve_round_report_context(
        round_manifest=manifest,
        canonical_state=state,
        batch_evidence_store=store,
    )
    tool_cids = {t["call_id"] for t in round_ctx["round_evidence"]["tool_executions"]}
    assert "precheck_duplication_01" in tool_cids
    assert round_ctx["round_evidence"]["verified_metrics_digest"]["duplication_summary"]["duplicate_rows"] == 2633

    # 3. High-cardinality port column surfaces top_exact_values alongside quantile_bins
    ports = [80] * 120 + [53] * 40 + [443] * 30 + list(range(10000, 10030))
    urg = [0] * 120 + [1] * 40 + [0] * 30 + [i % 2 for i in range(30)]
    labels = ["DDoS"] * 110 + ["BENIGN"] * 10 + ["BENIGN"] * 40 + ["BENIGN"] * 30 + ["BENIGN"] * 30
    df_ports = pd.DataFrame({"Destination Port": ports, "URG Flag Count": urg, "Label": labels})
    csv_ports = tmp_path / "ports.csv"
    df_ports.to_csv(csv_ports, index=False)
    cfg_ports = create_custom_dataset_config(csv_ports.name, "Label", ["BENIGN"])

    sub_res = run_tool(
        "subgroup_stratified_analysis",
        "Destination Port",
        csv_ports,
        config=cfg_ports,
        dataset_frame=df_ports,
        valid_numeric_features=["Destination Port", "URG Flag Count"],
        related_feature_name="URG Flag Count",
    )
    assert sub_res["ok"] is True
    sub_m = sub_res["evidence"]["metrics"]
    assert sub_m["discretization_mode"] == "quantile_bins"
    assert "top_exact_values" in sub_m
    exact_ports = {item["value"] for item in sub_m["top_exact_values"]}
    assert {"80", "53", "443"}.issubset(exact_ports)
    compact_sub = extract_compact_tool_summary("subgroup_stratified_analysis", sub_res["evidence"])
    assert "top_exact" in compact_sub and "80:" in compact_sub["top_exact"]

    # 4. Registry & worker prompt reinforce subgroup directionality
    caps = get_tool_capability_records()
    assert "STRATIFYING feature" in caps["subgroup_stratified_analysis"]["boundedness_notes"]
    wp = build_worker_prompt(
        batch_id="b1",
        round_id="r1",
        worker_task={
            "task_id": "t1",
            "hypothesis_id": "h6",
            "task_scope": "Check URG across Destination Port strata.",
            "allowed_actions": ["subgroup_stratification_verification"],
            "local_context_refs": ["e1"],
            "stop_conditions": ["Stop when tested."],
        },
        local_context_records=[{"context_ref": "e1", "feature_names": ["Destination Port", "URG Flag Count"]}],
        action_guidance=[],
        tool_events=[],
        budget_rules={"max_steps": 10, "max_retries": 1},
        current_step=1,
        step_protocol="adaptive",
    )
    assert "STRATIFYING feature" in wp
