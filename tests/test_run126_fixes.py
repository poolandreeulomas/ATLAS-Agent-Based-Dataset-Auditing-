"""Regression tests for the 6 defects discovered in Run 126."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import numpy as np
import pandas as pd

from atlas.data_io.dataset_config import create_custom_dataset_config
from atlas.runtime.partition.batch_evidence_store import BatchEvidenceStore
from atlas.data_io.explore import analyze_partition
from atlas.components.state_manager.prompt_builder import build_state_manager_prompt
from atlas.components.state_manager.validator import validate_state_delta_record
from atlas.tools.common import get_df_cache, get_or_cache
from atlas.tools.contracts import extract_compact_tool_summary
from atlas.tools.registry import run_tool
from atlas.components.worker.runner import run_worker


def test_a1_external_df_cache_is_thread_safe_under_concurrent_pandas_slicing(tmp_path: Path) -> None:
    """A1: Concurrent tool execution + pandas slicing on shared DataFrame never raises dict-size RuntimeError."""
    n = 400
    rng = np.random.default_rng(126)
    df = pd.DataFrame(
        {
            "f1": rng.normal(0.0, 1.0, n),
            "f2": rng.normal(5.0, 2.0, n),
            "f3": np.concatenate([np.full(n // 2, 80.0), np.full(n // 2, 443.0)]),
            "f4": rng.uniform(0.0, 100.0, n),
            "Label": ["BENIGN"] * (n // 2) + ["ATTACK"] * (n // 2),
        }
    )
    df.attrs["categorical_inverse_codebooks"] = {}
    csv_path = tmp_path / "shared_mt.csv"
    df.to_csv(csv_path, index=False)
    cfg = create_custom_dataset_config(csv_path.name, "Label", ["BENIGN"])
    valid_feats = ["f1", "f2", "f3", "f4"]

    # Confirm cache is NOT stored inside df.attrs
    get_or_cache(df, "probe_key", lambda: 123)
    assert "_phase2_tool_cache" not in df.attrs
    assert "_phase2_tool_cache_events" not in df.attrs
    assert get_df_cache(df)["probe_key"] == 123

    def _worker_job(idx: int) -> None:
        feat = valid_feats[idx % len(valid_feats)]
        partner = valid_feats[(idx + 1) % len(valid_feats)]
        # Interleave cache writes with pandas slicing that deep-copies df.attrs
        get_or_cache(df, f"dyn_key_{idx}", lambda: idx * 2)
        _ = df.loc[df["Label"] == "BENIGN", [feat, partner]].copy()
        r1 = run_tool("distribution_analysis", feat, csv_path, config=cfg, dataset_frame=df, valid_numeric_features=valid_feats)
        r2 = run_tool("neighborhood_consistency_analysis", feat, csv_path, config=cfg, dataset_frame=df, valid_numeric_features=valid_feats, related_feature_name=partner)
        assert r1["ok"] is True
        assert r2["ok"] is True

    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(_worker_job, i) for i in range(24)]
        for f in futs:
            f.result()


def test_a2_worker_blocks_retrying_deterministic_tool_errors(tmp_path: Path) -> None:
    """A2: Deterministic errors (e.g. INSUFFICIENT_VARIANCE) enter executed_signatures so workers cannot loop."""
    csv_path = tmp_path / "const_cols.csv"
    pd.DataFrame(
        {
            "const_a": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            "const_b": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            "Label": ["BENIGN", "BENIGN", "BENIGN", "ATTACK", "ATTACK", "ATTACK"],
        }
    ).to_csv(csv_path, index=False)
    cfg = create_custom_dataset_config(csv_path.name, "Label", ["BENIGN"])

    prompts_seen: list[str] = []
    # Step 1 calls relation on constant pair -> INSUFFICIENT_VARIANCE.
    # Step 2 tries repeating the exact same failing call -> validator MUST reject, then repair finishes cleanly.
    responses = iter(
        [
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Test relation on constant pair.",
                    "actions": [
                        {
                            "action_class": "relation_verification",
                            "context_ref": "e1",
                            "feature_name": "const_a",
                            "related_feature_name": "const_b",
                        }
                    ],
                }
            ),
            # Attempt 0 on step 2: tries repeating the same failing signature
            json.dumps(
                {
                    "decision": "action",
                    "reasoning": "Retry same constant relation.",
                    "actions": [
                        {
                            "action_class": "relation_verification",
                            "context_ref": "e1",
                            "feature_name": "const_a",
                            "related_feature_name": "const_b",
                        }
                    ],
                }
            ),
            # Attempt 1 on step 2 (repaired): finishes instead of looping
            json.dumps(
                {
                    "decision": "finish",
                    "reasoning": "Constant columns have undefined correlation; finishing.",
                    "worker_result": {
                        "task_id": "t_const",
                        "hypothesis_id": "h_const",
                        "status": "completed",
                        "findings": ["const_a and const_b have zero variance so correlation is undefined."],
                        "evidence_refs": ["t_const_step_01"],
                        "contradictions": [],
                        "limitations": ["Correlation undefined on constant features."],
                    },
                }
            ),
        ]
    )

    def _mock_llm(p: str) -> str:
        prompts_seen.append(p)
        return next(responses)

    bundle = run_worker(
        {
            "task_id": "t_const",
            "hypothesis_id": "h_const",
            "task_scope": "Verify constant columns.",
            "allowed_actions": ["relation_verification", "cardinality_verification"],
            "local_context_refs": ["e1"],
            "stop_conditions": ["Stop after verification."],
        },
        {
            "tool_handles": {},
            "dataset_handles": {
                "dataset_path": str(csv_path),
                "dataset_config": cfg.to_dict() if hasattr(cfg, "to_dict") else None,
                "semantic_substrate": {
                    "compressed_regions": [
                        {
                            "region_id": "r1",
                            "summary": "Constant features.",
                            "feature_scope": {"features": ["const_a", "const_b"]},
                            "evidence_refs": ["e1"],
                        }
                    ],
                    "preserved_weak_signals": [],
                    "contradictions": [],
                    "unresolved_tensions": [],
                },
            },
            "budget_rules": {"max_steps": 10, "max_retries": 1},
        },
        batch_id="b1",
        round_id="r1",
        llm_callable=_mock_llm,
        log_dir=str(tmp_path / "w_const"),
        step_protocol="adaptive",
    )
    assert bundle["validation_report"]["ok"] is True
    assert bundle["runtime_metrics"]["steps_used"] == 2
    assert len(bundle["tool_events"]) == 1  # Never re-executed the failing tool!
    assert "[DO NOT RETRY]" in prompts_seen[1]
    assert any(r.get("retry_kind") == "step_repair" for r in bundle["retry_events"])


def test_a3_verified_metrics_digest_prioritizes_salient_features_and_hoists_class_support() -> None:
    """A3: Destination Port is never starved by alphabetical Active* features; class_support appears once."""
    store = BatchEvidenceStore()
    n_cls = {"BENIGN": 440031, "DoS Hulk": 231073, "Heartbleed": 11}
    # Add 15 alphabetically earlier filler features 'A_feat_00'..'A_feat_14'
    for i in range(15):
        fname = f"A_feat_{i:02d}"
        store.put(
            tool_name="distribution_analysis",
            action_class="distribution_verification",
            feature_name=fname,
            related_feature_name=None,
            call_id=f"c_a_{i}",
            tool_result={
                "status": "ok",
                "observations": {
                    "metrics": {
                        "js_divergence": 0.4,
                        "support_overlap_ratio": 0.6,
                        "n_samples_per_class": n_cls,
                        "top_values_per_class": {"BENIGN": [{"value": "0", "share": 0.8}]},
                    },
                    "signals": [],
                },
            },
        )
    # Add Destination Port (alphabetically later, but higher salience and in priority_features)
    store.put(
        tool_name="shortcut_analysis",
        action_class="shortcut_verification",
        feature_name="Destination Port",
        related_feature_name=None,
        call_id="c_dp_1",
        tool_result={
            "status": "ok",
            "observations": {
                "metrics": {"cv_balanced_accuracy": 0.9446, "dedup_cv_balanced_accuracy": 0.9448},
                "signals": ["strong_shortcut"],
            },
        },
    )
    store.put(
        tool_name="distribution_analysis",
        action_class="distribution_verification",
        feature_name="Destination Port",
        related_feature_name=None,
        call_id="c_dp_2",
        tool_result={
            "status": "ok",
            "observations": {
                "metrics": {
                    "js_divergence": 1.0,
                    "js_divergence_saturated": True,
                    "disjoint_class_pair_count": 2,
                    "total_class_pair_count": 3,
                    "support_overlap_ratio": 0.4296,
                    "n_samples_per_class": n_cls,
                    "top_values_per_class": {
                        "BENIGN": [{"value": "53", "share": 0.444}],
                        "Heartbleed": [{"value": "444", "share": 1.0}],
                    },
                },
                "signals": ["disjoint_class_support"],
            },
        },
    )

    digest = store.build_verified_metrics_digest(
        priority_features={"Destination Port"},
        max_chars=2200,
    )
    assert len(json.dumps(digest)) <= 2200
    assert digest["class_support"] == n_cls
    vfm = digest["verified_feature_metrics"]
    assert "Destination Port" in vfm
    assert "n_per_class" not in vfm["Destination Port"]["distribution_analysis"]
    assert vfm["Destination Port"]["distribution_analysis"]["disjoint_pairs"] == "2/3"
    assert vfm["Destination Port"]["distribution_analysis"]["any_disjoint_pair"] is True
    assert vfm["Destination Port"]["distribution_analysis"]["mean_pair_overlap"] == 0.4296


def test_b1_distribution_and_duplication_compact_summaries_disambiguate_metrics(tmp_path: Path) -> None:
    """B1: Multiclass partial overlap emits disjoint_pairs='2/3' + any_disjoint_pair + mean_pair_overlap > 0."""
    csv_path = tmp_path / "partial_disjoint.csv"
    df = pd.DataFrame(
        {
            "dst_port": [80] * 30 + [80] * 30 + [444] * 10,
            "Label": ["BENIGN"] * 30 + ["DoS"] * 30 + ["Heartbleed"] * 10,
        }
    )
    df.to_csv(csv_path, index=False)
    cfg = create_custom_dataset_config(csv_path.name, "Label", ["BENIGN"])

    res = run_tool("distribution_analysis", "dst_port", csv_path, config=cfg)
    assert res["ok"] is True
    m = res["evidence"]["metrics"]
    assert m["disjoint_class_pair_count"] == 2
    assert m["total_class_pair_count"] == 3

    compact = extract_compact_tool_summary("distribution_analysis", {"metrics": m})
    assert compact["disjoint_pairs"] == "2/3"
    assert compact.get("any_disjoint_pair") is True
    assert "all_pairs_disjoint" not in compact
    assert compact["mean_pair_overlap"] > 0.0

    dup_compact = extract_compact_tool_summary(
        "duplication_analysis",
        {"metrics": {"duplicate_ratio": 0.12, "feature_only_label_conflict_rows": 1091, "feature_only_label_conflict_groups": 35}},
    )
    assert dup_compact["label_conflict_rows"] == 1091
    assert dup_compact["conflict_groups"] == 35


def test_b2_class_diversity_contrast_ignores_rare_classes_to_surface_init_win_collapse(tmp_path: Path) -> None:
    """B2: Rare class (n=11) does not drown out Init_Win_bytes_forward collapse in major classes (n=500)."""
    csv_path = tmp_path / "diversity_support.csv"
    rng = np.random.default_rng(7)
    n_maj = 500
    n_rare = 11
    # Continuous timing feature: unique in BOTH major classes (500 vs 500), only 11 in rare class
    timing = np.concatenate([rng.uniform(0, 1e6, n_maj), rng.uniform(0, 1e6, n_maj), rng.uniform(0, 1e6, n_rare)])
    # Init_Win_bytes_forward: 400+ unique in BENIGN, collapsed to 3 values in DoS Hulk!
    init_win = np.concatenate([
        rng.integers(100, 65000, size=n_maj),
        rng.choice([251, 235, -1], size=n_maj),
        rng.choice([235], size=n_rare),
    ])
    labels = ["BENIGN"] * n_maj + ["DoS Hulk"] * n_maj + ["Heartbleed"] * n_rare
    pd.DataFrame({"timing_continuous": timing, "Init_Win_bytes_forward": init_win, "Label": labels}).to_csv(
        csv_path, index=False
    )
    cfg = create_custom_dataset_config(csv_path.name, "Label", ["BENIGN"])

    _, part = analyze_partition(csv_path, dataset_config=cfg)
    cdc = part["class_diversity_contrast"]
    assert cdc["Init_Win_bytes_forward"]["evaluated_min_class_support"] == 100
    assert cdc["Init_Win_bytes_forward"]["contrast_ratio"] > cdc["timing_continuous"]["contrast_ratio"] * 10
    assert "Init_Win_bytes_forward" in part["top_features"]


def test_b3_state_manager_prompt_and_closure_for_external_limitations() -> None:
    """B3: State Manager prompt instructs moving permanent external limitations out of open_gaps for closed_partial."""
    prompt = build_state_manager_prompt(
        batch_id="b1",
        round_id="r2",
        hypothesis_id="h_destination_port",
        state_manager_context={
            "state_version": 4,
            "target_hypothesis": {"hypothesis_id": "h_destination_port", "status": "unresolved"},
            "structural_substrate_ref": {},
            "recent_revision_log": [],
            "aggregation_handoff": {},
        },
    )
    assert "Move permanent unobservable external limitations OUT of open_gaps" in prompt

    delta = {
        "batch_id": "b1",
        "round_id": "r2",
        "hypothesis_id": "h_destination_port",
        "summary": "Destination Port shows strong in-partition predictive leverage (0.9446 raw / 0.9448 dedup). Scope limitation: cross-capture persistence is unobservable in this single partition.",
        "status": "closed_partial",
        "evidence_refs": ["e1", "w1_step_01"],
        "preserved_contradictions": [],
        "open_gaps": [],
        "merged_findings": ["Destination Port achieves 0.9446 balanced accuracy raw and 0.9448 dedup."],
        "update_focus": "Core in-partition leverage verified; external capture persistence is unobservable.",
        "applied_updates": [
            {"field": "status", "reason": "Core observable checks complete; only external limitations remain."},
            {"field": "open_gaps", "reason": "Reclassified unobservable external limitation out of actionable open_gaps."},
        ],
    }
    res = validate_state_delta_record(
        delta,
        current_hypothesis={
            "hypothesis_id": "h_destination_port",
            "status": "unresolved",
            "evidence_refs": ["e1"],
            "open_gaps": ["Persistence across independent captures cannot be assessed from this single partition."],
            "preserved_contradictions": [],
            "merged_findings": ["Destination Port achieves 0.9446 balanced accuracy raw and 0.9448 dedup."],
        },
        aggregation_handoff={
            "batch_id": "b1",
            "round_id": "r2",
            "hypothesis_id": "h_destination_port",
            "evidence_refs": ["w1_step_01"],
            "open_gaps": [],
            "preserved_contradictions": [],
            "merged_findings": ["Destination Port achieves 0.9446 balanced accuracy raw and 0.9448 dedup."],
        },
        known_evidence_refs={"e1", "w1_step_01"},
    )
    assert res["ok"] is True
