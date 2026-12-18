"""Tests for curated dataset groups, dataset run listing, formatters, and Modern TUI screens."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import json
from pathlib import Path
import time

import pytest

from atlas.data_io.dataset_groups import discover_dataset_groups, get_dataset_group
from atlas.runtime.dataset.runtime_artifacts import (
    DatasetRuntimeArtifacts,
    SinglePartitionResult,
    list_dataset_run_dirs,
    load_dataset_run_record,
    save_dataset_run_record,
)
from atlas.ui.tui.dataset_formatters import (
    render_coverage_and_impact_md,
    render_dataset_overview_md,
    render_final_report_md,
    render_partition_detail_md,
    render_recurring_families_md,
    render_recurring_findings_md,
    render_synthesis_and_contradictions_md,
)


def _create_sample_dataset_run(base_dir: Path, run_id: str = "dataset_run_test_001") -> Path:
    run_dir = base_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    # Create a fake partition trace dir so drill-down link resolves
    part_run_dir = base_dir / "part_trace_mon"
    part_run_dir.mkdir(parents=True, exist_ok=True)
    (part_run_dir / "component_run.json").write_text("{}", encoding="utf-8")

    # Create a fake partition markdown report
    md_dir = run_dir / "batch_reports"
    md_dir.mkdir(parents=True, exist_ok=True)
    mon_md = md_dir / "Monday.csv.md"
    mon_md.write_text("# Monday Report\nBenign traffic overview.", encoding="utf-8")

    # Create final dataset report markdown
    fin_dir = run_dir / "final_report"
    fin_dir.mkdir(parents=True, exist_ok=True)
    (fin_dir / "final_dataset_report.md").write_text(
        "# CICIDS2017 Final Dataset Report\n\n## Overview\nAll 2 partitions analyzed.",
        encoding="utf-8",
    )

    artifacts = DatasetRuntimeArtifacts(
        run_id=run_id,
        dataset_name="CICIDS2017",
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        total_partitions=2,
        completed_partitions=2,
        failed_partitions=0,
        skipped_partitions=0,
        overall_status="completed",
        stop_reason="all_completed",
        novelty_curve=[2, 1],
        final_report_output_dir=str(fin_dir),
        partition_results=[
            SinglePartitionResult(
                partition_name="Monday.csv",
                status="completed",
                duration_seconds=125.4,
                partition_run_dir=str(part_run_dir),
                report_markdown_path=str(mon_md),
                partition_memory={
                    "partition_id": "Monday.csv",
                    "overall_assessment": {"risk_level": "medium", "confidence_level": "high"},
                    "recommendation": "Drop constant Bulk columns.",
                    "artifact_families": ["constant_features", "duplication"],
                    "major_findings": ["bulk_zero_variance"],
                    "open_risks": ["Benign-only capture; no attack contrast."],
                },
            ),
            SinglePartitionResult(
                partition_name="Friday-DDoS.csv",
                status="completed",
                duration_seconds=310.0,
                partition_memory={
                    "partition_id": "Friday-DDoS.csv",
                    "overall_assessment": {"risk_level": "high", "confidence_level": "high"},
                    "recommendation": "Mask Destination Port and Init_Win shortcuts.",
                    "artifact_families": ["constant_features", "shortcut"],
                    "major_findings": ["bulk_zero_variance", "dst_port_80_shortcut"],
                    "open_risks": [],
                },
            ),
        ],
        dataset_memory={
            "execution_metadata": {
                "partitions_available": 2,
                "partitions_completed": 2,
                "partitions_failed": 0,
                "batches_total": 2,
            },
            "artifact_family_coverage": [
                {"family": "constant_features", "coverage": "2/2"},
                {"family": "shortcut", "coverage": "1/2"},
            ],
            "finding_coverage": [
                {"finding": "bulk_zero_variance", "coverage": "2/2"},
                {"finding": "dst_port_80_shortcut", "coverage": "1/2"},
            ],
            "partition_summaries": [
                {
                    "partition_id": "Monday.csv",
                    "risk_level": "medium",
                    "confidence_level": "high",
                    "major_findings_count": 1,
                    "artifact_families_count": 2,
                    "open_risks_count": 1,
                    "recommendation": "Drop constant Bulk columns.",
                },
                {
                    "partition_id": "Friday-DDoS.csv",
                    "risk_level": "high",
                    "confidence_level": "high",
                    "major_findings_count": 2,
                    "artifact_families_count": 2,
                    "open_risks_count": 0,
                    "recommendation": "Mask Destination Port and Init_Win shortcuts.",
                },
            ],
            "global_signals": [],
        },
        final_dataset_report={
            "title": "CICIDS2017 Unified Audit",
            "dataset_overview": "Cross-partition synthesis across Monday and Friday.",
            "coverage_interpretation": "Constant columns appear in 100% of audited partitions.",
            "cross_partition_synthesis": "Extractor bugs persist globally; port shortcuts are attack-specific.",
            "final_recommendation": "Use corrected extractor and drop constant columns.",
            "recurring_artifact_families": [
                {
                    "pattern_name": "Zero-Variance Bulk Columns",
                    "severity": "medium",
                    "description": "8 Bulk columns stay identically zero.",
                    "observed_in_batches": ["Monday.csv", "Friday-DDoS.csv"],
                }
            ],
            "recurring_findings": [
                {
                    "finding_id": "bulk_zero_variance",
                    "finding_type": "structural",
                    "description": "All Bulk columns have zero variance.",
                    "batch_ids": ["Monday.csv", "Friday-DDoS.csv"],
                    "consistency_note": "Exact match across both days.",
                }
            ],
            "contradictions": [
                {
                    "contradiction_id": "C1",
                    "batch_a": "Monday.csv",
                    "finding_a": "No port shortcut",
                    "batch_b": "Friday-DDoS.csv",
                    "finding_b": "Port 80 dominates attack traffic",
                    "description": "Expected because Monday is benign-only.",
                    "resolution_status": "explained",
                }
            ],
        },
    )
    save_dataset_run_record(run_dir, artifacts)
    return run_dir


def test_discover_dataset_groups_synthetic(tmp_path: Path) -> None:
    cic = tmp_path / "cic_ids_2017"
    cic.mkdir()
    (cic / "Friday-WorkingHours-Afternoon-DDos.pcap_ISCX.csv").write_text("a,Label\n1,BENIGN\n")
    (cic / "Monday-WorkingHours.pcap_ISCX.csv").write_text("a,Label\n1,BENIGN\n")

    unsw = tmp_path / "UNSW_NB15"
    unsw.mkdir()
    (unsw / "UNSW_NB15_training-set.csv").write_text("a,label\n1,0\n")
    (unsw / "UNSW_NB15_testing-set.csv").write_text("a,label\n1,1\n")
    # Excluded raw shards & metadata table must NOT appear
    (unsw / "UNSW-NB15_1.csv").write_text("1,2,3\n")
    (unsw / "UNSW-NB15_LIST_EVENTS.csv").write_text("a,b\n")

    custom = tmp_path / "my_iot"
    custom.mkdir()
    (custom / "part1.csv").write_text("a,Label\n1,0\n")

    groups = discover_dataset_groups(data_dir=tmp_path)
    by_id = {g.group_id: g for g in groups}

    assert "cicids2017" in by_id
    # Chronological order: Monday before Friday
    assert [p.name for p in by_id["cicids2017"].partitions] == [
        "Monday-WorkingHours.pcap_ISCX.csv",
        "Friday-WorkingHours-Afternoon-DDos.pcap_ISCX.csv",
    ]
    assert len(by_id["cicids2017"].missing_partitions) == 6

    assert "unsw_nb15" in by_id
    assert [p.name for p in by_id["unsw_nb15"].partitions] == [
        "UNSW_NB15_training-set.csv",
        "UNSW_NB15_testing-set.csv",
    ]

    assert "custom_my_iot" in by_id
    assert get_dataset_group("CICIDS2017", data_dir=tmp_path) is not None


def test_list_dataset_run_dirs_and_partition_run_dir_roundtrip(tmp_path: Path) -> None:
    r1 = _create_sample_dataset_run(tmp_path, "dataset_run_001")
    time.sleep(0.02)
    r2 = _create_sample_dataset_run(tmp_path, "dataset_run_002")

    listed = list_dataset_run_dirs(log_dir=tmp_path)
    assert [p.name for p in listed] == ["dataset_run_002", "dataset_run_001"]

    loaded = load_dataset_run_record(r1)
    assert loaded.partition_results[0].partition_run_dir is not None
    assert Path(loaded.partition_results[0].partition_run_dir).is_dir()


def test_dataset_inspector_markdown_formatters(tmp_path: Path) -> None:
    run_dir = _create_sample_dataset_run(tmp_path)
    artifacts = load_dataset_run_record(run_dir)

    ov = render_dataset_overview_md(artifacts, run_dir)
    assert "CICIDS2017 Unified Audit" in ov
    assert "2 / 2" in ov
    assert "+2 → +1" in ov

    cov = render_coverage_and_impact_md(artifacts)
    assert "constant_features" in cov
    assert "100%" in cov
    assert "50%" in cov
    assert "Per-Partition Risk & Impact" in cov

    assert "Zero-Variance Bulk Columns" in render_recurring_families_md(artifacts)
    assert "bulk_zero_variance" in render_recurring_findings_md(artifacts)
    assert "C1" in render_synthesis_and_contradictions_md(artifacts)
    assert "All 2 partitions analyzed." in render_final_report_md(artifacts, run_dir)

    p_md = render_partition_detail_md(artifacts.partition_results[0], run_dir)
    assert "Monday.csv" in p_md
    assert "press `I` to open Run Inspector" in p_md
    assert "Benign traffic overview." in p_md


def test_real_partition_memory_schema_and_impact_aggregation(tmp_path: Path) -> None:
    from atlas.components.coverage_builder.aggregator import build_dataset_memory

    pm_mon = {
        "partition_id": "Monday.csv",
        "recommendation": "Additional Auditing Recommended.",
        "overall_assessment": {
            "risk_level": "Moderate to high; unsuitable on its own for attack-detection evaluation.",
            "confidence_level": "High for measured in-partition findings.",
        },
        "artifact_families": [
            {
                "family": "Shortcut / Highly Dependent Features",
                "impact": 64,
                "support": "Strong evidence of exact feature-pair relationships.",
                "evidence": ["exact_row_identical_feature_pairs"],
            }
        ],
        "major_findings": [
            {
                "canonical_name": "exact_row_identical_feature_pairs",
                "display_name": "Three feature pairs are exactly row-identical",
                "impact": 64,
                "confidence": 89,
            }
        ],
        "open_risks": [],
    }
    pm_tue = {
        "partition_id": "Tuesday.csv",
        "recommendation": "Additional Auditing Recommended",
        "overall_assessment": {
            "risk_level": "High: substantial shortcut-learning risks.",
            "confidence_level": "Strong for reported measurements.",
        },
        "artifact_families": [
            {
                "family": "Shortcut / Highly Dependent Features",
                "impact": 88,
                "support": "Destination Port near-perfect screening.",
                "evidence": ["destination_port_class_association"],
            }
        ],
        "major_findings": [],
        "open_risks": [],
    }

    dm = build_dataset_memory([pm_mon, pm_tue], partitions_available=2)
    fam_entry = dm["artifact_family_coverage"][0]
    assert fam_entry["coverage"] == "2/2"
    assert fam_entry["mean_impact"] == 76.0
    assert fam_entry["max_impact"] == 88.0

    pr = SinglePartitionResult(partition_name="Monday.csv", status="completed", partition_memory=pm_mon)
    md = render_partition_detail_md(pr, tmp_path, include_full_report=False)
    assert "(impact: 64/100)" in md
    assert "Strong evidence of exact feature-pair relationships." in md
    assert "`exact_row_identical_feature_pairs`" in md
    assert "['exact_row_identical_feature_pairs']" not in md  # no raw Python list
    assert "Three feature pairs are exactly row-identical" in md
    assert "confidence: 89%" in md

    art = DatasetRuntimeArtifacts(
        run_id="r1",
        dataset_name="CICIDS2017",
        started_at=datetime.now(UTC),
        dataset_memory=dm,
    )
    cov_md = render_coverage_and_impact_md(art)
    assert "`76 / 88`" in cov_md
    assert "**Moderate–High**" in cov_md
    assert "Detailed Partition Assessments" in cov_md


def test_modern_tui_dataset_screens_mount_smoke(tmp_path: Path) -> None:
    pytest.importorskip("textual")
    from atlas.ui.tui.app import AtlasTuiApp

    run_dir = _create_sample_dataset_run(tmp_path)
    sample_csv = tmp_path / "p1.csv"
    sample_csv.write_text("a,Label\n1,BENIGN\n", encoding="utf-8")

    async def _run() -> None:
        app = AtlasTuiApp(initial_screen="welcome", theme="day")
        async with app.run_test(size=(140, 42)) as pilot:
            # 1. Dataset Hub
            app.open_dataset_hub()
            await pilot.pause()
            assert app.screen.__class__.__name__ == "DatasetHubScreen"

            # 2. Live Dataset Run (ready state + toggle max parts / rounds)
            app.open_live_dataset_run(
                dataset_name="CICIDS2017",
                source_paths=[sample_csv, sample_csv],
                max_rounds=2,
            )
            await pilot.pause()
            assert app.screen.__class__.__name__ == "LiveDatasetRunScreen"
            await pilot.press("d")  # cycle rounds 2 -> 3
            await pilot.press("k")  # cycle max parts ALL -> 1
            await pilot.pause()
            assert app.screen._max_rounds == 3
            assert app.screen._max_batches == 1

            # 3. Saved Dataset Runs
            app.open_saved_dataset_runs(log_dir=tmp_path)
            await pilot.pause()
            assert app.screen.__class__.__name__ == "SavedDatasetRunsScreen"

            # 4. Dataset Inspector (global + partition view)
            app.open_dataset_inspector(run_dir)
            await pilot.pause()
            assert app.screen.__class__.__name__ == "DatasetInspectorScreen"
            app.screen._show_node("global:coverage")
            await pilot.pause()
            app.screen._show_node("part:0")
            await pilot.pause()
            assert app.screen._selected_partition_run_dir is not None

            # 5. Completed LiveDatasetRunScreen hides config buttons and reveals Inspect/Report first
            app.open_live_dataset_run(
                dataset_name="CICIDS2017",
                source_paths=[sample_csv],
            )
            await pilot.pause()
            app.screen._on_run_finished(run_dir, None)
            await pilot.pause()
            assert app.screen.query_one("#btn-ds-inspect").display is True
            assert app.screen.query_one("#btn-ds-report").display is True
            assert app.screen.query_one("#btn-ds-rounds").display is False
            await pilot.press("r")
            await pilot.pause()
            assert app.screen.__class__.__name__ == "DatasetInspectorScreen"

    asyncio.run(_run())
