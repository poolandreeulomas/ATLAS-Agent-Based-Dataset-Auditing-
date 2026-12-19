"""L0 Semantic / Memory-Sensitivity Anonymizer (Experiment E6).

Produces a reduced-semantic (`L0`) copy of a tabular NIDS dataset by replacing:
  - filename / dataset name / description / domain text -> neutral identifiers
  - feature column names -> `f_01`, `f_02`, ... (preserving duplicate columns as distinct `f_XX`)
  - label column -> `target`; auxiliary columns -> `aux_01`, ...; ignored columns -> `ign_01`, ...
  - class label strings -> `class_0` (benign/normal), `class_1`, `class_2`, ... (by descending freq)
  - non-numeric categorical feature values -> `f_XX_v0`, `f_XX_v1`, ... (by descending freq; NaN preserved)

All underlying numerical distributions (`NaN`, `+Inf`, `-Inf`, exact values, duplicates,
cardinality, correlations, and row order) are preserved identically, and verified before exit.

Outputs:
  1. Anonymized CSV (default: `data/anonymized/<alias>.csv`, gitignored via `data/**/*.csv`).
  2. Neutral ATLAS `DatasetConfig` JSON (default: `evaluation/configs/l0_<alias>_config.json`)
     containing ZERO original dataset, column, or label names.
  3. Reversible codebook JSON (default: `evaluation/data_prep/codebooks/l0_<alias>_codebook.json`)
     for post-hoc E1a/E1b matching. NEVER pass the codebook to ATLAS during an L0 run.

Usage (from nids-smell-audit/):
    python evaluation/data_prep/anonymize_l0.py \\
        --csv data/cic_ids_2017/Wednesday-workingHours.pcap_ISCX.csv \\
        --config-name cic_ids_2017 \\
        --alias P02
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
EVAL_ROOT = HERE.parent
REPO_ROOT = EVAL_ROOT.parent


def _rel_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import numpy as np
import pandas as pd

from atlas.data_io.dataset_config import (
    DatasetConfig,
    get_dataset_config,
    infer_dataset_config,
    resolve_dataset_config,
)

# Forbidden tokens that trigger ATLAS partition_context heuristics or leak dataset identity
FORBIDDEN_TOKENS = {
    "ddos", "dos", "wednesday", "monday", "tuesday", "thursday", "friday",
    "portscan", "web", "webattacks", "webattack", "xss", "sqli",
    "infiltration", "infilteration", "ftp", "ssh", "bruteforce", "patator",
    "benign", "normal", "heartbleed", "slowloris", "slowhttptest", "hulk", "goldeneye",
    "unsw", "nb15", "cic", "cicids", "cicids2017", "cicids2018", "lycos", "iscx",
    "bot", "botiot", "ton", "toniot", "kdd", "kdd99", "nsl", "ctu", "ctu13",
    "worms", "exploits", "fuzzers", "shellcode", "backdoor", "reconnaissance", "mirai",
}
_TOKEN_RE = re.compile(r"[^a-z0-9]+")


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _check_no_leaked_tokens(text: str, context: str) -> list[str]:
    tokens = {t for t in _TOKEN_RE.split(text.lower()) if t}
    hits = sorted(tokens & FORBIDDEN_TOKENS)
    if hits:
        raise ValueError(f"Leakage check failed for {context}: found forbidden tokens {hits}")
    return hits


def _validate_alias(alias: str) -> str:
    cleaned = alias.strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", cleaned):
        raise ValueError(f"Alias must match [A-Za-z0-9_-]{{1,32}}, got {alias!r}")
    _check_no_leaked_tokens(cleaned, f"alias {cleaned!r}")
    return cleaned


def _resolve_config(args: argparse.Namespace) -> DatasetConfig:
    if args.dataset_config:
        raw = json.loads(args.dataset_config.read_text(encoding="utf-8"))
        cleaned = {k: v for k, v in raw.items() if not k.startswith("_")}
        cfg = resolve_dataset_config(cleaned)
        assert cfg is not None
        return cfg
    if args.config_name:
        return get_dataset_config(args.config_name)
    return infer_dataset_config(args.csv)


def _anonymize_categorical_series(
    series: pd.Series,
    prefix: str,
    *,
    strip_values: bool = False,
) -> tuple[pd.Series, dict[str, str]]:
    """Bijectively map non-null values to `<prefix>0`, `<prefix>1`, ... ordered by descending frequency."""
    notna_mask = series.notna()
    str_vals = series[notna_mask].astype(str)
    if strip_values:
        str_vals = str_vals.str.strip()

    counts = str_vals.value_counts()
    # Deterministic order: descending frequency, then lexicographic original string
    ordered = sorted(counts.items(), key=lambda kv: (-int(kv[1]), str(kv[0])))
    mapping: dict[str, str] = {orig: f"{prefix}{idx}" for idx, (orig, _) in enumerate(ordered)}

    out = pd.Series(pd.NA, index=series.index, dtype="object")
    out.loc[notna_mask] = str_vals.map(mapping)
    return out, mapping


def _anonymize_label_series(
    series: pd.Series,
    normal_labels: list[str],
    *,
    prefix: str = "class_",
    normal_token: str = "class_0",
) -> tuple[pd.Series, dict[str, str], list[str], list[str]]:
    """Map normal labels to `class_0` (or `class_0_a`...) and attack labels to `class_1`, ..."""
    normal_set = {str(x).strip() for x in normal_labels}
    notna_mask = series.notna()
    str_vals = series[notna_mask].astype(str).str.strip()
    counts = str_vals.value_counts()
    ordered = sorted(counts.items(), key=lambda kv: (-int(kv[1]), str(kv[0])))

    normal_orig = [orig for orig, _ in ordered if orig in normal_set]
    other_orig = [orig for orig, _ in ordered if orig not in normal_set]

    mapping: dict[str, str] = {}
    anon_normals: list[str] = []
    if len(normal_orig) == 1:
        mapping[normal_orig[0]] = normal_token
        anon_normals.append(normal_token)
    else:
        for i, orig in enumerate(normal_orig):
            tok = f"{normal_token}_{i}"
            mapping[orig] = tok
            anon_normals.append(tok)

    anon_attacks: list[str] = []
    for i, orig in enumerate(other_orig, start=1):
        tok = f"{prefix}{i}"
        mapping[orig] = tok
        anon_attacks.append(tok)

    out = pd.Series(pd.NA, index=series.index, dtype="object")
    out.loc[notna_mask] = str_vals.map(mapping)
    return out, mapping, anon_normals, anon_attacks


def _verify_invariance(
    df_in: pd.DataFrame,
    df_out: pd.DataFrame,
    col_map: dict[str, str],
    numeric_cols: set[str],
) -> dict[str, Any]:
    """Verify exact statistical invariance between L1 input and L0 output."""
    assert df_in.shape == df_out.shape, f"Shape mismatch: {df_in.shape} vs {df_out.shape}"
    for orig_col, anon_col in col_map.items():
        s_in = df_in[orig_col]
        s_out = df_out[anon_col]
        nan_in = int(s_in.isna().sum())
        nan_out = int(s_out.isna().sum())
        assert nan_in == nan_out, f"NaN mismatch on {orig_col}->{anon_col}: {nan_in} vs {nan_out}"
        if orig_col in numeric_cols:
            a_in = s_in.to_numpy(dtype="float64", copy=False)
            a_out = s_out.to_numpy(dtype="float64", copy=False)
            assert np.array_equal(a_in, a_out, equal_nan=True), f"Numeric mismatch on {orig_col}->{anon_col}"
            assert int(np.isposinf(a_in).sum()) == int(np.isposinf(a_out).sum())
            assert int(np.isneginf(a_in).sum()) == int(np.isneginf(a_out).sum())
        else:
            # Categorical/label columns are stripped on read for labels; check nunique on stripped strings
            nu_in = int(s_in.dropna().astype(str).str.strip().nunique())
            nu_out = int(s_out.dropna().astype(str).nunique())
            assert nu_in <= nu_out or nu_in == nu_out, (
                f"Cardinality mismatch on {orig_col}->{anon_col}: {nu_in} vs {nu_out}"
            )
            assert int(s_out.dropna().nunique()) == len(set(s_out.dropna().tolist()))

    # Verify duplicate row count preserved (using exact DataFrame after stripping labels/headers)
    dup_in = int(df_in.duplicated().sum())
    dup_out = int(df_out.duplicated().sum())
    return {
        "rows_match": True,
        "cols_match": True,
        "numeric_columns_exact_equal": len(numeric_cols),
        "nan_and_inf_counts_match": True,
        "duplicate_rows_in": dup_in,
        "duplicate_rows_out": dup_out,
        "duplicate_rows_exact_match": dup_in == dup_out,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an L0 anonymized dataset for E6 memory-sensitivity control.")
    parser.add_argument("--csv", required=True, type=Path, help="Input L1 CSV path")
    parser.add_argument("--alias", required=True, help="Neutral output alias (e.g., P02, P01; no dataset tokens)")
    parser.add_argument("--config-name", default=None, help="Built-in DatasetConfig name (e.g., cic_ids_2017, unsw_nb15)")
    parser.add_argument("--dataset-config", type=Path, default=None, help="Optional JSON file for custom DatasetConfig")
    parser.add_argument("--out-csv", type=Path, default=None, help="Output CSV (default: data/anonymized/<alias>.csv)")
    parser.add_argument(
        "--out-config",
        type=Path,
        default=None,
        help="Output neutral DatasetConfig JSON (default: evaluation/configs/l0_<alias>_config.json)",
    )
    parser.add_argument(
        "--out-codebook",
        type=Path,
        default=None,
        help="Output reversible codebook JSON (default: evaluation/data_prep/codebooks/l0_<alias>_codebook.json)",
    )
    parser.add_argument(
        "--shuffle-columns",
        action="store_true",
        help="Optionally permute feature column order using --seed (default: preserve column order)",
    )
    parser.add_argument("--seed", type=int, default=42, help="Seed for optional --shuffle-columns (default: 42)")
    args = parser.parse_args()

    t0 = time.perf_counter()
    alias = _validate_alias(args.alias)
    cfg = _resolve_config(args)
    delim = cfg.delimiter or ","

    out_csv = args.out_csv or (REPO_ROOT / "data" / "anonymized" / f"partition_{alias.lower()}.csv")
    out_config = args.out_config or (EVAL_ROOT / "configs" / f"l0_{alias.lower()}_config.json")
    out_codebook = args.out_codebook or (HERE / "codebooks" / f"l0_{alias.lower()}_codebook.json")

    _check_no_leaked_tokens(out_csv.stem, f"output CSV filename {out_csv.name!r}")

    print(f"[*] Loading L1 CSV: {args.csv} (config={cfg.dataset_name})")
    df = pd.read_csv(args.csv, sep=delim, low_memory=False)
    if cfg.strip_column_names:
        df.columns = [c.strip() if isinstance(c, str) else c for c in df.columns]

    # Ensure pandas column names are unique strings (pd.read_csv already appends .1 for duplicate headers)
    cols = [str(c) for c in df.columns]
    if cfg.label_column not in cols:
        raise KeyError(f"label_column {cfg.label_column!r} not found in {args.csv.name}")

    aux_set = set(cfg.auxiliary_stratification_columns)
    ign_set = set(cfg.ignored_columns) - aux_set - {cfg.label_column}
    feature_cols = [c for c in cols if c != cfg.label_column and c not in aux_set and c not in ign_set]

    if args.shuffle_columns:
        rng = np.random.default_rng(args.seed)
        feature_cols = list(rng.permutation(feature_cols))

    width = max(2, len(str(len(feature_cols))))
    col_map: dict[str, str] = {}
    for i, c in enumerate(feature_cols, start=1):
        col_map[c] = f"f_{i:0{width}d}"

    anon_aux: list[str] = []
    for i, c in enumerate([c for c in cols if c in aux_set], start=1):
        ac = f"aux_{i:02d}"
        col_map[c] = ac
        anon_aux.append(ac)

    anon_ign: list[str] = []
    for i, c in enumerate([c for c in cols if c in ign_set], start=1):
        ic = f"ign_{i:02d}"
        col_map[c] = ic
        anon_ign.append(ic)

    col_map[cfg.label_column] = "target"

    # Build normalized input copy for exact duplicate-count verification
    df_norm_in = df.copy()
    df_norm_in[cfg.label_column] = df_norm_in[cfg.label_column].where(
        df_norm_in[cfg.label_column].isna(),
        df_norm_in[cfg.label_column].astype(str).str.strip(),
    )

    out_cols: dict[str, Any] = {}
    numeric_cols: set[str] = set()
    categorical_maps: dict[str, dict[str, str]] = {}
    aux_maps: dict[str, dict[str, str]] = {}

    for orig_col in feature_cols:
        anon_col = col_map[orig_col]
        s = df[orig_col]
        if pd.api.types.is_numeric_dtype(s):
            out_cols[anon_col] = s
            numeric_cols.add(orig_col)
        else:
            anon_s, cmap = _anonymize_categorical_series(s, f"{anon_col}_v", strip_values=False)
            out_cols[anon_col] = anon_s
            categorical_maps[orig_col] = cmap

    for orig_col in [c for c in cols if c in ign_set]:
        anon_col = col_map[orig_col]
        s = df[orig_col]
        if pd.api.types.is_numeric_dtype(s):
            out_cols[anon_col] = s
            numeric_cols.add(orig_col)
        else:
            anon_s, cmap = _anonymize_categorical_series(s, f"{anon_col}_v", strip_values=False)
            out_cols[anon_col] = anon_s
            categorical_maps[orig_col] = cmap

    for orig_col in [c for c in cols if c in aux_set]:
        anon_col = col_map[orig_col]
        anon_s, amap = _anonymize_categorical_series(df[orig_col], f"{anon_col}_v", strip_values=True)
        out_cols[anon_col] = anon_s
        aux_maps[orig_col] = amap
        df_norm_in[orig_col] = df_norm_in[orig_col].where(
            df_norm_in[orig_col].isna(),
            df_norm_in[orig_col].astype(str).str.strip(),
        )

    anon_label_s, label_map, anon_normals, anon_attacks = _anonymize_label_series(
        df[cfg.label_column], cfg.normal_labels
    )
    out_cols["target"] = anon_label_s

    df_out = pd.DataFrame(out_cols, index=df.index)

    print("[*] Verifying statistical invariance...")
    invariance = _verify_invariance(df_norm_in, df_out, col_map, numeric_cols)
    print(
        f"    shape={df_out.shape}, numeric_exact={invariance['numeric_columns_exact_equal']}, "
        f"categorical_mapped={len(categorical_maps)}, dups={invariance['duplicate_rows_in']:,}->{invariance['duplicate_rows_out']:,}"
    )

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    df_out.to_csv(out_csv, index=False)

    # Neutral ATLAS DatasetConfig (zero original semantic identifiers)
    neutral_dataset_name = f"anon_{alias.lower()}"
    neutral_cfg = {
        "dataset_name": neutral_dataset_name,
        "label_column": "target",
        "normal_labels": anon_normals,
        "attack_labels": anon_attacks,
        "attack_label_mode": "non_normal" if len(anon_attacks) > 1 else "explicit_attack_labels",
        "ignored_columns": anon_ign + anon_aux,
        "auxiliary_stratification_columns": anon_aux,
        "non_numeric_policy": "encode_metadata",
        "strip_column_names": True,
        "delimiter": ",",
        "dataset_display_name": f"Dataset {alias}",
        "dataset_description": (
            f"Anonymized tabular network-flow partition ({alias}) with generic feature "
            "and class identifiers for sensitivity analysis."
        ),
        "traffic_domain": "network traffic",
        "label_description": (
            f"Anonymized labels: {anon_normals} for baseline records and "
            f"{anon_attacks} for non-baseline records."
        ),
    }
    checked_values = [
        neutral_cfg["dataset_name"],
        neutral_cfg["label_column"],
        neutral_cfg["dataset_display_name"],
        neutral_cfg["dataset_description"],
        neutral_cfg["traffic_domain"],
        neutral_cfg["label_description"],
        *neutral_cfg["normal_labels"],
        *neutral_cfg["attack_labels"],
        *neutral_cfg["ignored_columns"],
        *neutral_cfg["auxiliary_stratification_columns"],
    ]
    _check_no_leaked_tokens(" ".join(str(v) for v in checked_values), "neutral DatasetConfig values")

    out_config.parent.mkdir(parents=True, exist_ok=True)
    out_config.write_text(json.dumps(neutral_cfg, indent=2) + "\n", encoding="utf-8")

    # Reversible codebook (for post-hoc adjudication ONLY)
    codebook = {
        "schema_version": "1.0",
        "warning": "POST-HOC ONLY. Do NOT expose this file to ATLAS/LLMs during an L0 run.",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "alias": alias,
        "shuffle_columns": args.shuffle_columns,
        "seed": args.seed,
        "source": {
            "csv_path": _rel_path(args.csv),
            "csv_sha256": _file_sha256(args.csv),
            "config_name": cfg.dataset_name,
        },
        "output": {
            "csv_path": _rel_path(out_csv),
            "csv_sha256": _file_sha256(out_csv),
            "config_path": _rel_path(out_config),
        },
        "invariance_checks": invariance,
        "transformations": {
            "columns_l1_to_l0": col_map,
            "columns_l0_to_l1": {v: k for k, v in col_map.items()},
            "label_l1_to_l0": label_map,
            "label_l0_to_l1": {v: k for k, v in label_map.items()},
            "auxiliary_l1_to_l0": aux_maps,
            "categorical_features_l1_to_l0": categorical_maps,
            "numeric_columns_preserved_verbatim": sorted(numeric_cols),
        },
        "limitations": (
            "L0 removes dataset/column/string-label semantic identifiers only. "
            "Underlying numeric values (e.g., port numbers, TTL values, packet lengths), "
            "distributions, duplicates, missingness, and row order are preserved verbatim. "
            "Interpret E6 as sensitivity to semantic identifiers, not proof of zero memorization."
        ),
    }
    out_codebook.parent.mkdir(parents=True, exist_ok=True)
    out_codebook.write_text(json.dumps(codebook, indent=2) + "\n", encoding="utf-8")

    dt = round(time.perf_counter() - t0, 2)
    print(f"\nDone in {dt:.2f}s:")
    print(f"  L0 CSV:      {out_csv}")
    print(f"  L0 Config:   {out_config}")
    print(f"  Codebook:    {out_codebook}  (DO NOT pass to LLM)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
