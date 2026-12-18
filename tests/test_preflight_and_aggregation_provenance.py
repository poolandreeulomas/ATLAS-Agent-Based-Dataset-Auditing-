"""Regression tests for automatic pre-flight detection and deterministic per-finding provenance."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from atlas.components.aggregation.input_resolver import load_worker_result_set
from atlas.components.aggregation.runner import run_aggregation
from atlas.data_io.dataset_config import infer_dataset_config, unregister_custom_dataset_config
from atlas.data_io.validation import inspect_custom_dataset_preflight
from atlas.ui.cli import NidsAgentCli
from atlas.components.state_manager.validator import validate_aggregation_handoff_input
from tests.test_aggregation_runtime import _run_saved_worker_bundle


def _prepare_two_worker_inputs(tmp_path: Path, *, with_contradiction: bool = False) -> dict[str, object]:
    _run_saved_worker_bundle(
        tmp_path,
        task_id="task-hyp-1-1",
        action={
            "action_class": "relation_verification",
            "context_ref": "e1",
            "feature_name": "src_bytes",
            "related_feature_name": "dst_bytes",
        },
        findings=["The broad dependency pair remained strong in the local slice."],
        contradictions=["Broad dependency conflicts with local port signal."] if with_contradiction else [],
        limitations=[],
    )
    _run_saved_worker_bundle(
        tmp_path,
        task_id="task-hyp-1-2",
        action={
            "action_class": "shortcut_verification",
            "context_ref": "e3",
            "feature_name": "dst_port",
        },
        findings=["The localized port shortcut stayed narrow and incomplete."],
        contradictions=[],
        limitations=["Local port evidence remains narrow."] if with_contradiction else [],
    )
    return load_worker_result_set(
        batch_id="batch-001",
        round_id="round-001",
        hypothesis_id="hyp-1",
        expected_task_ids=["task-hyp-1-1", "task-hyp-1-2"],
        log_dir=tmp_path / "worker_runs",
    )


def _run_mocked_aggregation(tmp_path: Path, resolved: dict[str, object], handoff_payload: dict[str, object]) -> dict[str, object]:
    responses = iter([json.dumps({"aggregation_handoff": handoff_payload})])
    return run_aggregation(
        resolved["worker_result_set"],
        expected_task_ids=["task-hyp-1-1", "task-hyp-1-2"],
        llm_callable=lambda prompt_text: next(responses),
        model_name="gpt-4.1-mini",
        log_dir=str(tmp_path / "aggregation_runs"),
        source_run_dirs=resolved["selected_run_dirs"],
    )


def test_preflight_and_infer_config_detect_minority_normal_and_sibling_label(tmp_path: Path):
    """Block-sorted labels (first 150 rows all '1') must still find '0' and auto-ignore 'type'."""
    unregister_custom_dataset_config()
    csv_path = tmp_path / "ton_like_block_sorted.csv"
    pd.DataFrame(
        {
            "src_ip": ["192.168.1.30"] * 150 + ["192.168.1.10"] * 20,
            "dst_port": [3050] * 150 + [443] * 20,
            "duration": [0.0001] * 150 + [1.25] * 20,
            "label": [1] * 150 + [0] * 20,
            "type": ["dos"] * 150 + ["normal"] * 20,
        }
    ).to_csv(csv_path, index=False)

    report = inspect_custom_dataset_preflight(csv_path)
    assert report.ok is True
    assert report.selected_label_column == "label"
    assert report.selected_normal_value == "0"
    assert report.label_value_counts == {"1": 150, "0": 20}
    assert report.suggested_ignored_columns == ["type"]
    assert "src_ip" not in report.suggested_ignored_columns

    cfg = infer_dataset_config(csv_path)
    assert cfg.label_column == "label"
    assert cfg.normal_labels == ["0"]
    assert cfg.ignored_columns == ["type"]
    # Second call hits cache without re-scanning
    with patch("atlas.data_io.validation.inspect_custom_dataset_preflight", side_effect=AssertionError("should use cache")):
        assert infer_dataset_config(csv_path) == cfg


def test_cli_custom_dataset_confirmation_propagates_and_toggles_ignored_columns(tmp_path: Path):
    unregister_custom_dataset_config()
    csv_path = tmp_path / "custom_with_sibling.csv"
    pd.DataFrame(
        {
            "duration": [1.0, 2.0, 3.0, 4.0],
            "src_bytes": [10, 20, 30, 40],
            "label": [1, 1, 0, 0],
            "type": ["dos", "dos", "normal", "normal"],
        }
    ).to_csv(csv_path, index=False)

    cli = NidsAgentCli()
    with patch.object(cli, "_read_menu_choice", side_effect=["3", "1"]), \
         patch("builtins.input", return_value=str(csv_path)):
        cli._change_dataset_partition()
    assert cli.session_config.custom_dataset_config.normal_labels == ["0"]
    assert cli.session_config.custom_dataset_config.ignored_columns == ["type"]

    cli2 = NidsAgentCli()
    with patch.object(cli2, "_read_menu_choice", side_effect=["3", "4", "1", "D", "1"]), \
         patch("builtins.input", return_value=str(csv_path)):
        cli2._change_dataset_partition()
    assert cli2.session_config.custom_dataset_config.ignored_columns == ["type", "duration"]


def test_aggregation_scope1_expands_per_finding_evidence_ids_deterministically(tmp_path: Path):
    resolved = _prepare_two_worker_inputs(tmp_path, with_contradiction=True)
    lookup = resolved["normalized_inputs"]["source_evidence_lookup"]
    assert set(lookup.keys()) == {"ev_0", "ev_1"}

    bundle = _run_mocked_aggregation(
        tmp_path,
        resolved,
        {
            "batch_id": "batch-001",
            "round_id": "round-001",
            "hypothesis_id": "hyp-1",
            "merged_findings": [
                {"text": "Broad src_bytes|dst_bytes dependency remained strong.", "evidence_ids": ["ev_0"]},
                {"text": "Localized dst_port shortcut remained narrow.", "evidence_ids": ["ev_1"]},
            ],
            "preserved_contradiction_ids": ["contr_0"],
            "open_gaps": ["Local port evidence remains narrow."],
            "update_focus": "Test stability across subsets.",
        },
    )

    assert "SOURCE_EVIDENCE_IDS:" in bundle["prompt_text"]
    assert bundle["component_run"]["status"] == "ok"
    handoff = bundle["aggregation_handoff"]
    assert handoff["evidence_refs"] == resolved["normalized_inputs"]["source_evidence_refs"]
    assert handoff["merged_finding_records"] == [
        {"text": "Broad src_bytes|dst_bytes dependency remained strong.", "evidence_refs": [lookup["ev_0"]]},
        {"text": "Localized dst_port shortcut remained narrow.", "evidence_refs": [lookup["ev_1"]]},
    ]
    assert validate_aggregation_handoff_input(
        handoff, expected_batch_id="batch-001", expected_round_id="round-001", expected_hypothesis_id="hyp-1"
    )["ok"] is True


def test_aggregation_prunes_partial_overshoot_and_fails_closed_on_total_hallucination(tmp_path: Path):
    resolved = _prepare_two_worker_inputs(tmp_path, with_contradiction=False)
    lookup = resolved["normalized_inputs"]["source_evidence_lookup"]

    repaired = _run_mocked_aggregation(
        tmp_path,
        resolved,
        {
            "batch_id": "batch-001",
            "round_id": "round-001",
            "hypothesis_id": "hyp-1",
            "merged_findings": [{"text": "Both findings remain bounded.", "evidence_ids": ["ev_0", "ev_1", "ev_99"]}],
            "preserved_contradiction_ids": [],
            "open_gaps": [],
            "update_focus": "Check broader partitions.",
        },
    )
    assert repaired["component_run"]["status"] == "ok"
    assert len(repaired["validation_report"]["repair_attempts"]) == 1
    assert repaired["aggregation_handoff"]["merged_finding_records"][0]["evidence_refs"] == [
        lookup["ev_0"],
        lookup["ev_1"],
    ]

    failed = _run_mocked_aggregation(
        tmp_path,
        resolved,
        {
            "batch_id": "batch-001",
            "round_id": "round-001",
            "hypothesis_id": "hyp-1",
            "merged_findings": [{"text": "Only invented ID.", "evidence_ids": ["ev_99"]}],
            "preserved_contradiction_ids": [],
            "open_gaps": [],
            "update_focus": "Check broader partitions.",
        },
    )
    assert failed["component_run"]["status"] == "error"
    assert failed["component_run"]["handoff_committed"] is False
    assert failed["aggregation_handoff"] == {}
