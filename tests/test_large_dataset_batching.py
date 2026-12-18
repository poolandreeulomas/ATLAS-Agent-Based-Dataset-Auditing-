"""Tests for intelligent large-dataset streaming profiling, batching, scheduling, and pipeline."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from atlas.data_io.batching import (
    BatchingConfig,
    BatchScheduler,
    StagedBatchEntry,
    load_batch_manifest,
    profile_dataset_streaming,
    stage_dataset_batches,
)
from atlas.data_io.dataset_config import DatasetConfig
from atlas.data_io.explore import analyze_partition
from atlas.data_io.loader import is_parquet_available, load_dataset, read_tabular_file
from atlas.runtime.dataset.pipeline import build_batch_context_note, run_adaptive_dataset_audit
from atlas.runtime.dataset.runtime_artifacts import load_dataset_run_record


def _make_cfg(**overrides) -> DatasetConfig:
    defaults = dict(
        dataset_name="synth_test",
        dataset_display_name="SynthTest",
        label_column="Label",
        normal_labels=["BENIGN"],
        non_numeric_policy="encode_metadata",
    )
    defaults.update(overrides)
    return DatasetConfig(**defaults)


def _write_csv(path: Path, df: pd.DataFrame) -> Path:
    df.to_csv(path, index=False)
    return path


class TestStreamingProfiler:
    def test_exact_counts_duplicates_constants_and_codebooks(self, tmp_path: Path) -> None:
        rng = np.random.default_rng(7)
        # 60 unique rows + 10 intra-chunk dups (chunk 0) + 10 cross-chunk dups (chunk 1)
        base = pd.DataFrame({
            "f_num": np.arange(60, dtype=float),
            "f_const": np.full(60, 42.0),
            "f_nan": [np.nan if i < 6 else (np.inf if i == 6 else float(i)) for i in range(60)],
            "service": ["http"] * 40 + ["dns"] * 15 + ["ssh"] * 5,
            "Label": ["BENIGN" if i % 2 == 0 else "DDoS" for i in range(60)],
        })
        intra_dup = base.iloc[:10].copy()
        cross_dup = base.iloc[10:20].copy()
        chunk1_unique = pd.DataFrame({
            "f_num": np.arange(100, 120, dtype=float),
            "f_const": np.full(20, 42.0),
            "f_nan": np.arange(20, dtype=float),
            # Flip local frequency so chunk 1 has more dns than http, proving global codebook wins
            "service": ["dns"] * 18 + ["http"] * 2,
            "Label": rng.choice(["BENIGN", "DDoS"], size=20).tolist(),
        })
        df = pd.concat([base.iloc[:30], intra_dup, base.iloc[30:], cross_dup, chunk1_unique], ignore_index=True)
        csv_path = _write_csv(tmp_path / "mixed.csv", df)

        cfg = _make_cfg()
        bcfg = BatchingConfig(chunksize=40, rare_class_min_rows=2, rare_class_max_ratio=0.01)
        profile = profile_dataset_streaming(csv_path, cfg, config=bcfg)

        assert profile.total_rows == 100
        assert profile.duplication_exact is True
        assert profile.intra_chunk_duplicate_rows == 10
        assert profile.cross_chunk_duplicate_rows == 10
        assert profile.global_duplicate_rows == 20
        assert "f_const" in profile.global_constant_columns
        assert "f_num" not in profile.global_constant_columns
        assert profile.global_nan_inf_rates["f_nan"]["nan_rate"] > 0.0
        assert profile.global_nan_inf_rates["f_nan"]["inf_rate"] > 0.0
        # Globally: http (40+10+10+2=62) > dns (15+18=33) > ssh (5)
        assert profile.codebooks["service"]["http"] == 0
        assert profile.codebooks["service"]["dns"] == 1
        assert profile.codebooks["service"]["ssh"] == 2
        assert profile.inverted_imbalance is False

    def test_inverted_imbalance_and_rare_classes(self, tmp_path: Path) -> None:
        # BoT-IoT-like: 10 benign vs 500 DDoS + 3 Heartbleed
        df = pd.DataFrame({
            "x": np.arange(513, dtype=float),
            "Label": ["BENIGN"] * 10 + ["DDoS"] * 500 + ["Heartbleed"] * 3,
        })
        csv_path = _write_csv(tmp_path / "botiot_like.csv", df)
        profile = profile_dataset_streaming(
            csv_path,
            _make_cfg(),
            config=BatchingConfig(chunksize=100, rare_class_min_rows=20, rare_class_max_ratio=0.01),
        )
        assert profile.inverted_imbalance is True
        assert profile.normal_count == 10
        assert profile.attack_count == 503
        assert "Heartbleed" in profile.rare_classes
        assert profile.recommended_strategy == "sequential"  # block-ordered labels

    def test_recommend_strategy_all_three_regimes(self, tmp_path: Path) -> None:
        cfg = _make_cfg()
        bcfg = BatchingConfig(chunksize=50, rare_class_min_rows=2, rare_class_max_ratio=0.0)

        # 1. Strongly block-ordered -> sequential
        seq_df = pd.DataFrame({
            "x": np.arange(200, dtype=float),
            "Label": ["BENIGN"] * 100 + ["DDoS"] * 100,
        })
        assert profile_dataset_streaming(_write_csv(tmp_path / "seq.csv", seq_df), cfg, config=bcfg).recommended_strategy == "sequential"

        # 2. Mixed multi-attack -> by_class
        labels = ["BENIGN", "DDoS", "PortScan", "Bot"] * 50
        multi_df = pd.DataFrame({"x": np.arange(200, dtype=float), "Label": labels})
        assert profile_dataset_streaming(_write_csv(tmp_path / "multi.csv", multi_df), cfg, config=bcfg).recommended_strategy == "by_class"

        # 3. Mixed binary homogeneous -> stratified
        bin_df = pd.DataFrame({"x": np.arange(200, dtype=float), "Label": ["BENIGN", "DDoS"] * 100})
        assert profile_dataset_streaming(_write_csv(tmp_path / "bin.csv", bin_df), cfg, config=bcfg).recommended_strategy == "stratified"

    def test_bounded_hash_fallback(self, tmp_path: Path) -> None:
        df = pd.DataFrame({
            "x": np.arange(1500, dtype=float),
            "Label": ["BENIGN", "DDoS"] * 750,
        })
        csv_path = _write_csv(tmp_path / "many.csv", df)
        profile = profile_dataset_streaming(
            csv_path,
            _make_cfg(),
            config=BatchingConfig(chunksize=500, max_unique_hashes=1000),
        )
        assert profile.duplication_exact is False
        assert profile.total_rows == 1500


class TestStreamingPartitioner:
    def test_sequential_preserves_order_and_monoclass_flags(self, tmp_path: Path) -> None:
        df = pd.DataFrame({
            "x": np.arange(120, dtype=float),
            "Label": ["BENIGN"] * 40 + ["DDoS"] * 40 + ["BENIGN", "DDoS"] * 20,
        })
        csv_path = _write_csv(tmp_path / "seq.csv", df)
        cfg = _make_cfg()
        bcfg = BatchingConfig(max_rows_per_batch=40, min_rows_to_split=1, chunksize=25, strategy="sequential")
        profile = profile_dataset_streaming(csv_path, cfg, config=bcfg)
        manifest = stage_dataset_batches(csv_path, cfg, profile, config=bcfg, staging_root=tmp_path / "stage")

        assert manifest.resolved_strategy == "sequential"
        assert manifest.output_format == "csv"
        assert len(manifest.batches) == 3
        assert manifest.batches[0].is_monoclass is True
        assert manifest.batches[0].monoclass_role == "benign"
        assert manifest.batches[1].is_monoclass is True
        assert manifest.batches[1].monoclass_role == "attack"
        assert manifest.batches[2].is_monoclass is False

        # Verify order preservation across batches
        rebuilt = pd.concat([read_tabular_file(b.file_path) for b in manifest.batches], ignore_index=True)
        assert rebuilt["x"].tolist() == list(range(120))

        # Cache reuse
        cached = stage_dataset_batches(csv_path, cfg, profile, config=bcfg, staging_root=tmp_path / "stage")
        assert cached.created_at == manifest.created_at

    def test_by_class_inverted_imbalance_shares_full_normal_pool(self, tmp_path: Path) -> None:
        df = pd.DataFrame({
            "x": np.arange(408, dtype=float),
            "Label": ["BENIGN"] * 8 + ["DDoS"] * 200 + ["DoS"] * 200,
        })
        csv_path = _write_csv(tmp_path / "inv.csv", df)
        cfg = _make_cfg()
        bcfg = BatchingConfig(
            max_rows_per_batch=150,
            min_rows_to_split=1,
            chunksize=60,
            strategy="by_class",
            normal_pool_cap=50,
        )
        profile = profile_dataset_streaming(csv_path, cfg, config=bcfg)
        assert profile.inverted_imbalance is True
        manifest = stage_dataset_batches(csv_path, cfg, profile, config=bcfg, staging_root=tmp_path / "stage")

        # Each attack class (200 rows) > capacity (150 - 8 = 142) -> 2 parts each = 4 batches
        assert len(manifest.batches) == 4
        for b in manifest.batches:
            assert b.shared_reference_pool is True
            assert b.label_counts["BENIGN"] == 8  # Full benign pool preserved intact
            assert b.is_monoclass is False

    def test_stratified_preserves_rare_spotlight_and_proportions(self, tmp_path: Path) -> None:
        df = pd.DataFrame({
            "x": np.arange(405, dtype=float),
            "Label": ["BENIGN"] * 200 + ["DDoS"] * 200 + ["Heartbleed"] * 5,
        })
        csv_path = _write_csv(tmp_path / "strat.csv", df)
        cfg = _make_cfg()
        bcfg = BatchingConfig(
            max_rows_per_batch=100,
            min_rows_to_split=1,
            chunksize=80,
            strategy="stratified",
            rare_class_min_rows=10,
            rare_class_max_ratio=0.02,
            normal_pool_cap=40,
            seed=123,
        )
        profile = profile_dataset_streaming(csv_path, cfg, config=bcfg)
        assert profile.rare_classes == ["Heartbleed"]
        manifest = stage_dataset_batches(csv_path, cfg, profile, config=bcfg, staging_root=tmp_path / "stage")

        spotlights = [b for b in manifest.batches if b.is_rare_spotlight]
        regular = [b for b in manifest.batches if not b.is_rare_spotlight]
        assert len(spotlights) == 1
        assert spotlights[0].label_counts["Heartbleed"] == 5
        assert "Heartbleed" in spotlights[0].oversampled_rare_classes
        assert len(regular) == 4
        for b in regular:
            assert "Heartbleed" not in b.label_counts
            assert b.label_counts["BENIGN"] == 50
            assert b.label_counts["DDoS"] == 50

        # Manifest reloads cleanly from disk
        reloaded = load_batch_manifest(Path(manifest.staging_dir) / "batch_manifest.json")
        assert len(reloaded.batches) == len(manifest.batches)

    def test_global_codebook_consistency_across_batches(self, tmp_path: Path) -> None:
        # Batch 0 has mostly http; Batch 1 has mostly dns; globally http > dns
        df = pd.DataFrame({
            "f1": np.arange(80, dtype=float),
            "service": ["http"] * 35 + ["dns"] * 5 + ["dns"] * 20 + ["http"] * 20,
            "Label": ["BENIGN", "DDoS"] * 40,
        })
        csv_path = _write_csv(tmp_path / "cb.csv", df)
        cfg = _make_cfg()
        bcfg = BatchingConfig(max_rows_per_batch=40, min_rows_to_split=1, chunksize=40, strategy="sequential")
        profile = profile_dataset_streaming(csv_path, cfg, config=bcfg)
        manifest = stage_dataset_batches(csv_path, cfg, profile, config=bcfg, staging_root=tmp_path / "stage")

        shared_cfg = replace(cfg, global_codebooks_path=manifest.codebooks_path)
        df0, _ = load_dataset(manifest.batches[0].file_path, shared_cfg)
        df1, _ = load_dataset(manifest.batches[1].file_path, shared_cfg)
        assert df0.attrs["categorical_codebooks"]["service"]["http"] == 0
        assert df1.attrs["categorical_codebooks"]["service"]["http"] == 0
        assert df0.attrs["categorical_codebooks"]["service"]["dns"] == 1
        assert df1.attrs["categorical_codebooks"]["service"]["dns"] == 1

        # analyze_partition also reads cleanly with global codebook
        _, res = analyze_partition(manifest.batches[1].file_path, dataset_config=shared_cfg)
        assert "basic_info" in res

    def test_parquet_missing_raises_clear_error(self, tmp_path: Path) -> None:
        df = pd.DataFrame({"x": [1.0, 2.0, 3.0, 4.0], "Label": ["BENIGN", "DDoS", "BENIGN", "DDoS"]})
        csv_path = _write_csv(tmp_path / "small.csv", df)
        cfg = _make_cfg()
        profile = profile_dataset_streaming(csv_path, cfg)
        bcfg = BatchingConfig(max_rows_per_batch=2, strategy="sequential", output_format="parquet")
        with patch("atlas.data_io.batching.partitioner.is_parquet_available", return_value=False):
            with pytest.raises(ImportError, match="pyarrow"):
                stage_dataset_batches(csv_path, cfg, profile, config=bcfg, staging_root=tmp_path / "stage")

    def test_parquet_roundtrip_when_installed(self, tmp_path: Path) -> None:
        pytest.importorskip("pyarrow")
        assert is_parquet_available() is True
        df = pd.DataFrame({
            "x": np.arange(40, dtype=float),
            "service": ["http", "dns"] * 20,
            "Label": ["BENIGN", "DDoS"] * 20,
        })
        csv_path = _write_csv(tmp_path / "pq_src.csv", df)
        cfg = _make_cfg()
        bcfg = BatchingConfig(max_rows_per_batch=20, strategy="sequential", output_format="parquet")
        profile = profile_dataset_streaming(csv_path, cfg, config=bcfg)
        manifest = stage_dataset_batches(csv_path, cfg, profile, config=bcfg, staging_root=tmp_path / "stage")
        assert all(Path(b.file_path).suffix == ".parquet" for b in manifest.batches)
        loaded, feats = load_dataset(manifest.batches[0].file_path, cfg)
        assert len(loaded) == 20
        assert "x" in feats


class TestBatchScheduler:
    def test_rank_prioritizes_spotlight_coverage_centroid_and_diversity(self) -> None:
        batches = [
            StagedBatchEntry("b_mono_benign", "p1", "csv", "sequential", 100, label_counts={"BENIGN": 100}, stratify_counts={"BENIGN": 100}, is_monoclass=True, monoclass_role="benign", fingerprint_vector=[0.1, 0.0], drift_from_centroid=0.1),
            StagedBatchEntry("b_centroid", "p2", "csv", "sequential", 100, label_counts={"BENIGN": 50, "DDoS": 50}, stratify_counts={"BENIGN": 50, "DDoS": 50}, is_monoclass=False, fingerprint_vector=[0.0, 0.0], drift_from_centroid=0.05),
            StagedBatchEntry("b_extreme", "p3", "csv", "sequential", 100, label_counts={"BENIGN": 80, "DDoS": 20}, stratify_counts={"BENIGN": 80, "DDoS": 20}, is_monoclass=False, fingerprint_vector=[5.0, 5.0], drift_from_centroid=4.0),
            StagedBatchEntry("b_rare", "p4", "csv", "stratified", 20, label_counts={"BENIGN": 15, "Heartbleed": 5}, stratify_counts={"BENIGN": 15, "Heartbleed": 5}, is_monoclass=False, is_rare_spotlight=True, fingerprint_vector=[-1.0, 0.0], drift_from_centroid=1.0),
        ]
        ranked = BatchScheduler.rank_batches(batches)
        assert ranked[0] == "b_rare"
        assert ranked[1] == "b_centroid"
        assert ranked[2] == "b_extreme"
        assert ranked[3] == "b_mono_benign"

    def test_early_stop_saturation_gated_on_required_labels(self) -> None:
        pm1 = {"partition_id": "b1", "artifact_families": ["shortcut"], "major_findings": ["port_80"]}
        pm2 = {"partition_id": "b2", "artifact_families": ["shortcut"], "major_findings": ["port_80"]}
        pm3 = {"partition_id": "b3", "artifact_families": ["shortcut"], "major_findings": ["port_80"]}

        # Missing required label -> must NOT stop
        stop, curve = BatchScheduler.should_stop_early(
            [pm1, pm2, pm3],
            covered_labels={"BENIGN", "DDoS"},
            required_labels={"BENIGN", "DDoS", "Heartbleed"},
            patience=2,
            min_batches=2,
        )
        assert stop is False
        assert curve == [2, 0, 0]

        # All required labels covered + 2 consecutive zero-novelty batches -> stop
        stop2, curve2 = BatchScheduler.should_stop_early(
            [pm1, pm2, pm3],
            covered_labels={"BENIGN", "DDoS", "Heartbleed"},
            required_labels={"BENIGN", "DDoS", "Heartbleed"},
            patience=2,
            min_batches=2,
        )
        assert stop2 is True
        assert curve2 == [2, 0, 0]


class TestAdaptiveDatasetPipeline:
    def test_end_to_end_mocked_pipeline_with_saturation_stop(self, tmp_path: Path) -> None:
        df = pd.DataFrame({
            "x": np.arange(300, dtype=float),
            "Label": ["BENIGN", "DDoS"] * 150,
        })
        csv_path = _write_csv(tmp_path / "big.csv", df)
        cfg = _make_cfg()
        bcfg = BatchingConfig(
            max_rows_per_batch=50,
            min_rows_to_split=100,
            chunksize=50,
            strategy="stratified",
        )

        seen_notes: list[str] = []
        seen_codebooks: list[str | None] = []

        def fake_phase3a(target_path, **kwargs):
            seen_notes.append(kwargs.get("batch_context_note") or "")
            seen_codebooks.append(kwargs["dataset_config"].global_codebooks_path)
            rdir = tmp_path / "reports" / Path(target_path).stem
            rdir.mkdir(parents=True, exist_ok=True)
            md_path = rdir / "final_report.md"
            md_path.write_text(f"# Report for {Path(target_path).stem}\nShortcut found.", encoding="utf-8")
            return {
                "artifact_paths": {
                    "final_batch_report_run_dir": str(rdir),
                    "final_report_path": str(md_path),
                }
            }

        def fake_pm(report_dir, *, partition_id, **kwargs):
            pm_dir = tmp_path / "pms" / partition_id
            pm_dir.mkdir(parents=True, exist_ok=True)
            pm_file = pm_dir / "partition_memory.json"
            pm = {
                "partition_id": partition_id,
                "artifact_families": ["shortcut"],
                "major_findings": ["x_shortcut"],
                "recommendation": "drop_feature",
            }
            pm_file.write_text(json.dumps(pm), encoding="utf-8")
            return {"partition_memory": pm, "artifact_paths": {"partition_memory_path": str(pm_file)}}

        cov_calls: list[dict] = []

        def fake_cov(pm_dirs, dataset_id, **kwargs):
            cov_calls.append({"pm_dirs": pm_dirs, "kwargs": kwargs})
            cov_file = tmp_path / "cov" / "dataset_memory.json"
            cov_file.parent.mkdir(parents=True, exist_ok=True)
            dm = {
                "execution_metadata": {
                    "partitions_available": len(pm_dirs),
                    "partitions_completed": len(pm_dirs),
                    "batches_total": kwargs.get("batches_total"),
                },
                "global_signals": [kwargs.get("global_profile_summary")],
            }
            cov_file.write_text(json.dumps(dm), encoding="utf-8")
            return {"dataset_memory": dm, "artifact_paths": {"dataset_memory_path": str(cov_file)}}

        merger_calls: list[dict] = []

        def fake_merger(*, batch_reports_dir, coverage_file, output_dir, llm_callable):
            md_count = len(list(Path(batch_reports_dir).glob("*.md")))
            merger_calls.append({"md_count": md_count, "coverage_file": coverage_file})
            Path(output_dir).mkdir(parents=True, exist_ok=True)
            return SimpleNamespace(
                success=True,
                parsed_report={"summary": "Merged!", "batches": md_count},
            )

        artifacts = run_adaptive_dataset_audit(
            csv_path,
            dataset_config=cfg,
            batching_config=bcfg,
            staging_root=tmp_path / "stage",
            log_dir=tmp_path / "runs",
            max_batches=6,
            early_stop_patience=2,
            min_batches_before_stop=2,
            synthesis_llm_callable=lambda p: "{}",
            phase3a_runner=fake_phase3a,
            partition_memory_runner=fake_pm,
            coverage_builder_runner=fake_cov,
            dataset_merger_runner=fake_merger,
        )

        # 6 batches staged; batch 0 adds 1 novel family, batches 1 & 2 add 0 -> stops after 3!
        assert artifacts.total_batches_staged == 6
        assert artifacts.completed_partitions == 3
        assert artifacts.stop_reason == "saturation"
        assert artifacts.novelty_curve == [1, 0, 0]
        assert all("STAGED BATCH CONTEXT" in note for note in seen_notes)
        assert all(cb is not None and Path(cb).is_file() for cb in seen_codebooks)
        assert len(cov_calls) == 1
        assert cov_calls[0]["kwargs"]["batches_total"] == 6
        assert len(merger_calls) == 1
        assert merger_calls[0]["md_count"] == 3
        assert artifacts.final_dataset_report == {"summary": "Merged!", "batches": 3}

        # Verify persisted run record reloads cleanly
        run_dir = tmp_path / "runs" / artifacts.run_id
        reloaded = load_dataset_run_record(run_dir)
        assert reloaded.stop_reason == "saturation"
        assert reloaded.total_batches_staged == 6
