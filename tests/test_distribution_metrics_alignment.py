"""Regression tests for PR-1A (distribution metrics alignment) and PR-1B (codebooks, attack_cat, partition context)."""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

from atlas.data_io.dataset_config import get_dataset_config
from atlas.data_io.loader import load_dataset
from atlas.data_io.partition_context import get_partition_context, resolve_partition_phenomenon
from atlas.data_io.explore import distribution_metrics
from atlas.tools.distribution_analysis import distribution_analysis


def test_distribution_metrics_small_class_exact_not_collapsed():
    """Reproduce Heartbleed (n=11 distinct tail values in large partition): must NOT collapse to dominant_ratio=1.0."""
    rng = np.random.default_rng(42)
    benign_vals = rng.uniform(40.0, 900.0, size=5000)
    heartbleed_vals = np.linspace(1603.6, 1713.9, num=11)
    df = pd.DataFrame(
        {
            "Average Packet Size": np.concatenate([benign_vals, heartbleed_vals]),
            "Label": ["BENIGN"] * len(benign_vals) + ["Heartbleed"] * len(heartbleed_vals),
        }
    )

    metrics = distribution_metrics(df, "Average Packet Size", label_col="Label")
    hb = metrics["Heartbleed"]
    assert hb["discretization_mode"] == "exact"
    assert hb["n_samples"] == 11
    assert hb["unique_values"] == 11
    assert hb["dominant_ratio"] == pytest.approx(1.0 / 11.0, rel=1e-4)
    assert hb["entropy"] > 2.3
    assert metrics["js_divergence_base"] == 2
    assert 0.0 <= metrics["js_divergence"] <= 1.0


def test_distribution_metrics_disjoint_classes_saturate_cleanly_at_one():
    """Disjoint class supports should yield base-2 JSD == 1.0 and explicit saturation flag."""
    df = pd.DataFrame(
        {
            "Destination Port": [80] * 100 + [444] * 11,
            "Label": ["DoS Hulk"] * 100 + ["Heartbleed"] * 11,
        }
    )
    metrics = distribution_metrics(df, "Destination Port", label_col="Label")
    assert metrics["js_divergence"] == pytest.approx(1.0, rel=1e-4)
    assert metrics["js_divergence_saturated"] is True
    assert metrics["disjoint_class_pair_count"] == 1
    assert metrics["support_overlap_ratio"] == 0.0


def test_loader_preserves_attack_cat_aux_and_inverse_codebooks(tmp_path: Path):
    """UNSW-NB15 loader must keep attack_cat out of features/duplicates while preserving it in df.attrs + codebooks."""
    csv_path = tmp_path / "UNSW_NB15_sample.csv"
    rows = [
        {"id": 1, "proto": "udp", "service": "dns", "sttl": 254, "attack_cat": "Generic", "label": 1},
        {"id": 2, "proto": "udp", "service": "dns", "sttl": 254, "attack_cat": "Generic", "label": 1},
        {"id": 3, "proto": "tcp", "service": "http", "sttl": 31, "attack_cat": "Normal", "label": 0},
        {"id": 4, "proto": "tcp", "service": "-", "sttl": 31, "attack_cat": "Normal", "label": 0},
        {"id": 5, "proto": "tcp", "service": "http", "sttl": 254, "attack_cat": "Exploits", "label": 1},
        {"id": 6, "proto": "udp", "service": "dns", "sttl": 254, "attack_cat": "Generic", "label": 1},
    ]
    pd.DataFrame(rows).to_csv(csv_path, index=False)

    cfg = get_dataset_config("unsw_nb15")
    df, valid_features = load_dataset(csv_path, cfg)

    assert "attack_cat" not in df.columns
    assert "attack_cat" not in valid_features
    assert "id" not in df.columns
    assert "proto" in valid_features and "service" in valid_features
    assert "attack_cat" in df.attrs.get("auxiliary_columns", {})
    assert len(df.attrs["auxiliary_columns"]["attack_cat"]) == len(df)
    inv = df.attrs.get("categorical_inverse_codebooks", {})
    assert "service" in inv and "dns" in inv["service"].values()

    res = distribution_analysis("service", csv_path, config=cfg, dataset_frame=df, valid_numeric_features=valid_features)
    assert res["ok"] is True
    top_vals = res["evidence"]["metrics"]["top_values_per_class"]
    assert any("dns" in str(item["value"]) for item in top_vals["1"])
    aux_top = res["evidence"]["metrics"].get("auxiliary_top_values", {}).get("attack_cat", {})
    assert "Generic" in aux_top
    assert "dns" in str(aux_top["Generic"]["top_value"])


def test_partition_context_resolves_wednesday_and_unsw():
    assert resolve_partition_phenomenon("Wednesday-workingHours.pcap_ISCX.csv") == "ddos"
    wed_ctx = get_partition_context("Wednesday-workingHours.pcap_ISCX.csv")
    assert "saturation, spikes, and load" in wed_ctx
    assert "without a reliable phenomenon label" not in wed_ctx

    unsw_cfg = get_dataset_config("unsw_nb15")
    unsw_ctx = get_partition_context("UNSW_NB15_testing-set.csv", dataset_config=unsw_cfg)
    assert "UNSW-NB15" in unsw_ctx
    assert "without a reliable phenomenon label" not in unsw_ctx


import pytest
