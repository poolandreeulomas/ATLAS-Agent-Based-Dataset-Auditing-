"""Tests for Part 1 tool & execution enhancements (Phases 1-4)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from aggregation.input_resolver import load_worker_result_set
from aggregation.prompt_builder import build_aggregation_prompt
from data.dataset_config import DatasetConfig, create_custom_dataset_config
from data.loader import load_dataset
from src.explore import analyze_partition, distribution_metrics
from tools.contracts import build_tool_call_request, extract_compact_tool_summary
from tools.execution import execute_tool_call
from tools.neighborhood_consistency_analysis import neighborhood_consistency_analysis
from tools.registry import get_tool_capability_records, get_tool_registry
from worker.prompt_builder import _history_snapshot, _render_action_contract
from worker.runner import _collect_discovered_partner_features, run_worker


def test_compact_summary_and_history_snapshot_expose_numbers():
    """Phase 1: Worker history snapshot preserves compact numeric metrics."""
    summary = extract_compact_tool_summary(
        "shortcut_analysis",
        {
            "value": 0.9625,
            "metrics": {
                "cv_balanced_accuracy": 0.9625432,
                "train_balanced_accuracy": 0.97,
                "generalization_gap": 0.00745,
                "threshold": 42.5,
            },
        },
    )
    assert summary["cv_balanced_acc"] == 0.9625
    assert summary["train_balanced_acc"] == 0.97
    assert summary["threshold"] == 42.5

    snapshot = _history_snapshot(
        [
            {
                "step_index": 3,
                "action_index": 1,
                "call_id": "task_1_step_03",
                "tool_name": "shortcut_analysis",
                "action": {
                    "action_class": "shortcut_verification",
                    "context_ref": "e1",
                    "feature_name": "dst_port",
                },
                "tool_result": {
                    "status": "ok",
                    "observations": {
                        "signals": ["strong_shortcut_signal"],
                        "metrics": {"cv_balanced_accuracy": 0.9625, "train_balanced_accuracy": 0.97},
                    },
                },
            }
        ]
    )
    assert len(snapshot) == 1
    assert snapshot[0]["summary_metrics"]["cv_balanced_acc"] == 0.9625
    assert "related_feature_name" in _render_action_contract()


def test_aggregation_receives_verified_tool_metrics_from_worker_logs(tmp_path: Path):
    """Phase 1: Aggregation extracts numeric tool metrics from cited worker call_ids."""
    dataset_path = tmp_path / "agg_fixture.csv"
    pd.DataFrame(
        {
            "src_bytes": [10, 12, 100, 105],
            "dst_bytes": [11, 13, 101, 106],
            "Label": ["BENIGN", "BENIGN", "ATTACK", "ATTACK"],
        }
    ).to_csv(dataset_path, index=False)

    worker_log_dir = tmp_path / "worker_runs"
    responses = iter(
        [
            json.dumps({"decision": "continue", "reasoning": "Reviewing local slice."}),
            json.dumps({"decision": "continue", "reasoning": "Preparing relation check."}),
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Measure relation between src_bytes and dst_bytes.",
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
                    "reasoning": "Relation verified.",
                    "worker_result": {
                        "task_id": "task-hyp-1-1",
                        "hypothesis_id": "hyp-1",
                        "status": "completed",
                        "findings": ["Strong linear coupling observed."],
                        "evidence_refs": ["task-hyp-1-1_step_03"],
                        "contradictions": [],
                        "limitations": [],
                    },
                }
            ),
        ]
    )

    run_worker(
        {
            "task_id": "task-hyp-1-1",
            "hypothesis_id": "hyp-1",
            "task_scope": "Check local dependency.",
            "allowed_actions": ["relation_verification"],
            "local_context_refs": ["e1"],
            "stop_conditions": ["Stop after check."],
        },
        {
            "tool_handles": {},
            "dataset_handles": {
                "dataset_path": str(dataset_path),
                "semantic_substrate": {
                    "compressed_regions": [
                        {
                            "region_id": "region-1",
                            "summary": "Byte counts pair.",
                            "feature_scope": {
                                "features": ["src_bytes", "dst_bytes"],
                                "feature_groups": ["bytes"],
                                "locality": {"scope_type": "partition_global", "scope_value": "b1", "localized": False, "notes": []},
                            },
                            "evidence_refs": ["e1"],
                        }
                    ],
                    "preserved_weak_signals": [],
                    "contradictions": [],
                    "unresolved_tensions": [],
                },
            },
            "budget_rules": {"max_steps": 4, "max_retries": 1},
        },
        batch_id="batch-agg-1",
        round_id="round-001",
        llm_callable=lambda _: next(responses),
        model_name="gpt-4.1-mini",
        log_dir=str(worker_log_dir),
    )

    loaded = load_worker_result_set(
        batch_id="batch-agg-1",
        round_id="round-001",
        hypothesis_id="hyp-1",
        expected_task_ids=["task-hyp-1-1"],
        log_dir=worker_log_dir,
    )
    verified = loaded["normalized_inputs"]["verified_tool_metrics"]
    assert "task-hyp-1-1_step_03" in verified
    assert verified["task-hyp-1-1_step_03"]["metrics"]["pearson_corr"] == 1.0

    prompt = build_aggregation_prompt(
        batch_id="batch-agg-1",
        round_id="round-001",
        hypothesis_id="hyp-1",
        normalized_inputs=loaded["normalized_inputs"],
    )
    assert "VERIFIED_TOOL_METRICS:" in prompt
    assert '"pearson_corr": 1.0' in prompt


def test_non_numeric_metadata_encoding_and_full_partition_loading(tmp_path: Path):
    """Phase 2: Non-numeric columns are encoded deterministically and late rows aren't truncated."""
    csv_path = tmp_path / "late_attack.csv"
    n_benign = 60
    n_attack = 20
    df_raw = pd.DataFrame(
        {
            "proto": ["tcp"] * n_benign + ["udp"] * (n_attack - 2) + ["arp", "icmp"],
            "timestamp": pd.date_range("2026-01-01", periods=n_benign + n_attack, freq="s").astype(str),
            "pkt_len": [64] * n_benign + [1500] * n_attack,
            "attack_cat": ["Normal"] * n_benign + ["Exploits"] * n_attack,
            "label": [0] * n_benign + [1] * n_attack,
        }
    )
    df_raw.to_csv(csv_path, index=False)

    cfg = DatasetConfig(
        dataset_name="test_unsw_like",
        label_column="label",
        normal_labels=["0"],
        attack_labels=["1"],
        attack_label_mode="explicit_attack_labels",
        ignored_columns=["attack_cat"],
        non_numeric_policy="encode_metadata",
    )

    df_loaded, valid_features = load_dataset(csv_path, cfg)
    assert "proto" in valid_features
    assert "timestamp" in valid_features
    assert "attack_cat" not in df_loaded.columns
    # tcp=0 (most frequent), udp=1, arp=2, icmp=3 (alpha tie-break on count=1 -> collision-free)
    assert df_loaded["proto"].nunique() == 4
    assert df_loaded.attrs["categorical_codebooks"]["proto"]["tcp"] == 0
    assert df_loaded.attrs["encoded_metadata_columns"]["timestamp"]["encoding"] == "relative_epoch_seconds"

    # When max_rows=None (default), late attack rows after row 60 are visible; max_rows=50 misses them
    _, truncated_summary = analyze_partition(csv_path, dataset_config=cfg, max_rows=50)
    _, full_summary = analyze_partition(csv_path, dataset_config=cfg)
    assert len(truncated_summary["basic_info"]["class_distribution"]) == 1
    assert len(full_summary["basic_info"]["class_distribution"]) == 2


def test_multiclass_jsd_and_binned_continuous_entropy():
    """Phase 3: Multi-class JSD, single-class JSD=0.0, and quantile-binned continuous entropy."""
    # Single-class
    df_single = pd.DataFrame({"f": [1, 2, 3, 4], "Label": ["BENIGN"] * 4})
    res_single = distribution_metrics(df_single, "f")
    assert res_single["js_divergence"] == 0.0

    # Three-class with distinct distributions
    df_multi = pd.DataFrame(
        {
            "f": [0] * 20 + [5] * 20 + [10] * 20,
            "Label": ["BENIGN"] * 20 + ["PortScan"] * 20 + ["DDoS"] * 20,
        }
    )
    res_multi = distribution_metrics(df_multi, "f")
    assert res_multi["js_divergence"] is not None
    assert res_multi["js_divergence"] > 0.5

    # Continuous float (>50 unique values) should use 20 quantile bins (entropy <= ln(20) ~ 3.0)
    rng = np.random.default_rng(7)
    df_cont = pd.DataFrame(
        {
            "flow_dur": np.concatenate([rng.normal(0.0, 1.0, 100), rng.normal(10.0, 1.0, 100)]),
            "Label": ["BENIGN"] * 100 + ["ATTACK"] * 100,
        }
    )
    res_cont = distribution_metrics(df_cont, "flow_dur")
    assert res_cont["BENIGN"]["entropy"] <= np.log(20) + 1e-6
    assert res_cont["js_divergence"] > 0.5


def test_wasserstein_signals_correlation_registration_and_bivariate_shortcut(tmp_path: Path):
    """Phase 3 & 4: Calibrated wasserstein, registered correlation, bivariate shortcut, and caching."""
    # XOR pattern across x1 and x2 (neither single feature separates well; pair separates cleanly)
    n_per_quad = 25
    x1 = np.array([0.0] * n_per_quad + [1.0] * n_per_quad + [0.0] * n_per_quad + [1.0] * n_per_quad)
    x2 = np.array([0.0] * n_per_quad + [1.0] * n_per_quad + [1.0] * n_per_quad + [0.0] * n_per_quad)
    labels = ["BENIGN"] * (2 * n_per_quad) + ["ATTACK"] * (2 * n_per_quad)

    df = pd.DataFrame(
        {
            "x1": x1,
            "x2": x2,
            "drift_strong": np.concatenate([np.zeros(2 * n_per_quad), np.ones(2 * n_per_quad) * 10.0]),
            "Label": labels,
        }
    )
    valid_features = ["x1", "x2", "drift_strong"]
    cfg = create_custom_dataset_config("xor.csv", "Label", ["BENIGN"])

    assert "correlation" in get_tool_registry()
    assert "feature_pair" in get_tool_capability_records()["shortcut_analysis"]["supported_scopes"]

    # Calibrated Wasserstein signals + execution-level caching
    w_req = build_tool_call_request(
        call_id="w-1",
        tool_name="wasserstein",
        target_scope="feature",
        input_refs={"feature_name": "drift_strong"},
        preprocessing_profile_ref="default",
        execution_constraints={"cache_policy": "reuse", "validation_mode": "strict"},
    )
    w1 = execute_tool_call(w_req, dataset_path="xor.csv", config=cfg, dataset_frame=df, valid_numeric_features=valid_features, log_dir=tmp_path)
    w2 = execute_tool_call({**w_req, "call_id": "w-2"}, dataset_path="xor.csv", config=cfg, dataset_frame=df, valid_numeric_features=valid_features, log_dir=tmp_path)
    assert "wasserstein_distance" in w1["tool_result"]["observations"]["signals"]
    assert "strong_distributional_drift" in w1["tool_result"]["observations"]["signals"] or "extreme_distributional_drift" in w1["tool_result"]["observations"]["signals"]
    assert any(e["status"] == "hit" for e in w2["cache_record"]["events"])

    # Registered label correlation
    c_req = build_tool_call_request(
        call_id="c-1",
        tool_name="correlation",
        target_scope="feature",
        input_refs={"feature_name": "drift_strong"},
        preprocessing_profile_ref="default",
        execution_constraints={"cache_policy": "reuse", "validation_mode": "strict"},
    )
    c1 = execute_tool_call(c_req, dataset_path="xor.csv", config=cfg, dataset_frame=df, valid_numeric_features=valid_features, log_dir=tmp_path)
    assert c1["tool_result"]["status"] == "ok"
    assert "high_linear_label_correlation" in c1["tool_result"]["observations"]["signals"]

    # Bivariate shortcut outperforms single feature on XOR
    s_uni = execute_tool_call(
        build_tool_call_request(
            call_id="s-uni",
            tool_name="shortcut_analysis",
            target_scope="feature",
            input_refs={"feature_name": "x1"},
            preprocessing_profile_ref="default",
            execution_constraints={"cache_policy": "reuse", "validation_mode": "strict"},
        ),
        dataset_path="xor.csv",
        config=cfg,
        dataset_frame=df,
        valid_numeric_features=valid_features,
        log_dir=tmp_path,
    )
    s_bi = execute_tool_call(
        build_tool_call_request(
            call_id="s-bi",
            tool_name="shortcut_analysis",
            target_scope="feature_pair",
            input_refs={"feature_name": "x1", "related_feature_name": "x2"},
            preprocessing_profile_ref="default",
            execution_constraints={"cache_policy": "reuse", "validation_mode": "strict"},
        ),
        dataset_path="xor.csv",
        config=cfg,
        dataset_frame=df,
        valid_numeric_features=valid_features,
        log_dir=tmp_path,
    )
    assert s_uni["tool_result"]["observations"]["metrics"]["cv_balanced_accuracy"] < 0.7
    assert s_bi["tool_result"]["observations"]["metrics"]["cv_balanced_accuracy"] >= 0.99
    assert "bivariate_shortcut_check" in s_bi["tool_result"]["observations"]["signals"]


def test_neighborhood_subsampling_and_row_order_invariance():
    """Phase 3: Large datasets subsample deterministically and are invariant to row shuffling."""
    rng = np.random.default_rng(123)
    n = 21000
    # Many tied zeros mixed across BENIGN and ATTACK
    vals = np.where(rng.random(n) < 0.5, 0.0, rng.normal(5.0, 1.0, size=n))
    labels = np.where(rng.random(n) < 0.5, "BENIGN", "ATTACK")
    df1 = pd.DataFrame({"tied_f": vals, "Label": labels})
    df2 = df1.sample(frac=1.0, random_state=999).reset_index(drop=True)

    cfg = create_custom_dataset_config("large.csv", "Label", ["BENIGN"])
    r1 = neighborhood_consistency_analysis("tied_f", "large.csv", config=cfg, dataset_frame=df1, valid_numeric_features=["tied_f"])
    r2 = neighborhood_consistency_analysis("tied_f", "large.csv", config=cfg, dataset_frame=df2, valid_numeric_features=["tied_f"])

    assert r1["ok"] is True and r2["ok"] is True
    assert r1["evidence"]["metrics"]["sampled"] is True
    assert r1["evidence"]["metrics"]["analyzed_rows"] == 10000
    # Both shuffles produce balanced conflict rates around 0.5 rather than row-order sorted artifacts
    assert abs(r1["evidence"]["metrics"]["inconsistency_rate"] - 0.5) < 0.1
    assert abs(r2["evidence"]["metrics"]["inconsistency_rate"] - 0.5) < 0.1


def test_worker_dynamic_partner_context_expansion(tmp_path: Path):
    """Phase 4: Worker can follow discovered partner features up to cap=2 while blocking arbitrary out-of-scope features."""
    events = [
        {
            "execution_ok": True,
            "raw_tool_output": {"meta": {"feature_2": "discovered_partner"}},
            "tool_result": {"observations": {"metrics": {}}},
        }
    ]
    assert _collect_discovered_partner_features(events, max_count=2) == ["discovered_partner"]

    dataset_path = tmp_path / "expand_fixture.csv"
    pd.DataFrame(
        {
            "src_bytes": [10, 12, 100, 105, 11, 13, 102, 108],
            "discovered_partner": [20, 24, 200, 210, 22, 26, 204, 216],
            "Label": ["BENIGN", "BENIGN", "ATTACK", "ATTACK", "BENIGN", "BENIGN", "ATTACK", "ATTACK"],
        }
    ).to_csv(dataset_path, index=False)

    # First action finds discovered_partner (outside context e1), second action runs shortcut_verification on discovered_partner!
    responses = iter(
        [
            json.dumps({"decision": "continue", "reasoning": "Inspecting src_bytes."}),
            json.dumps({"decision": "continue", "reasoning": "Checking relation first."}),
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Run relation check to discover partner.",
                    "actions": [
                        {
                            "action_class": "relation_verification",
                            "context_ref": "e1",
                            "feature_name": "src_bytes",
                        }
                    ],
                }
            ),
            json.dumps({"decision": "continue", "reasoning": "Now verify discovered partner shortcut."}),
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Follow discovered_partner outside initial e1 scope.",
                    "actions": [
                        {
                            "action_class": "shortcut_verification",
                            "context_ref": "e1",
                            "feature_name": "discovered_partner",
                        }
                    ],
                }
            ),
            json.dumps(
                {
                    "decision": "finish",
                    "reasoning": "Verified both src_bytes relation and discovered partner shortcut.",
                    "worker_result": {
                        "task_id": "task-exp-1",
                        "hypothesis_id": "hyp-1",
                        "status": "completed",
                        "findings": ["Discovered partner also acts as a strong shortcut."],
                        "evidence_refs": ["task-exp-1_step_03", "task-exp-1_step_05"],
                        "contradictions": [],
                        "limitations": [],
                    },
                }
            ),
        ]
    )

    bundle = run_worker(
        {
            "task_id": "task-exp-1",
            "hypothesis_id": "hyp-1",
            "task_scope": "Check src_bytes and follow strongest correlated partner.",
            "allowed_actions": ["relation_verification", "shortcut_verification"],
            "local_context_refs": ["e1"],
            "stop_conditions": ["Stop after verifying partner."],
        },
        {
            "tool_handles": {},
            "dataset_handles": {
                "dataset_path": str(dataset_path),
                "semantic_substrate": {
                    "compressed_regions": [
                        {
                            "region_id": "region-1",
                            "summary": "Only src_bytes initially in scope.",
                            "feature_scope": {
                                "features": ["src_bytes"],
                                "feature_groups": ["bytes"],
                                "locality": {"scope_type": "partition_global", "scope_value": "b1", "localized": False, "notes": []},
                            },
                            "evidence_refs": ["e1"],
                        }
                    ],
                    "preserved_weak_signals": [],
                    "contradictions": [],
                    "unresolved_tensions": [],
                },
            },
            "budget_rules": {"max_steps": 6, "max_retries": 1},
        },
        batch_id="batch-exp-1",
        round_id="round-001",
        llm_callable=lambda _: next(responses),
        model_name="gpt-4.1-mini",
        log_dir=str(tmp_path / "worker_runs"),
    )

    assert bundle["component_run"]["status"] == "ok"
    assert bundle["tool_events"][1]["execution_ok"] is True
    assert bundle["tool_events"][1]["context_expanded"] is True


def test_edge_case_inf_nan_handling_and_pair_validation(tmp_path: Path):
    """Robustness: inf/nan sanitization in feature stats, strict feature_pair request check, and consistent prompt contract."""
    from src.explore import analyze_feature_by_class

    df_inf = pd.DataFrame(
        {
            "flow_rate": [1.0, 2.0, np.inf, -np.inf, np.nan, np.nan],
            "Label": ["BENIGN", "BENIGN", "BENIGN", "ATTACK", "ATTACK", "ATTACK"],
        }
    )
    res = analyze_feature_by_class(df_inf, "flow_rate")
    assert res["BENIGN"]["count"] == 2
    assert res["BENIGN"]["mean"] == 1.5
    assert res["ATTACK"]["count"] == 0
    assert res["ATTACK"]["mean"] is None

    # feature_pair shortcut request without related_feature_name fails closed at validation
    bad_req = build_tool_call_request(
        call_id="bad-pair",
        tool_name="shortcut_analysis",
        target_scope="feature_pair",
        input_refs={"feature_name": "flow_rate"},
        preprocessing_profile_ref="default",
        execution_constraints={"cache_policy": "reuse", "validation_mode": "strict"},
    )
    bad_bundle = execute_tool_call(
        bad_req,
        dataset_path="inf.csv",
        config=create_custom_dataset_config("inf.csv", "Label", ["BENIGN"]),
        dataset_frame=df_inf,
        valid_numeric_features=["flow_rate"],
        log_dir=tmp_path,
    )
    assert bad_bundle["validation_report"]["request_validation"]["ok"] is False
    assert "string or null" not in _render_action_contract()
