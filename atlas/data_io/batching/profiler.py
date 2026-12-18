"""Streaming dataset profiler (Capa 0 — zero LLM calls, bounded RAM)."""

from __future__ import annotations

from collections import Counter
import hashlib
import math
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import pandas as pd

from atlas.data_io.batching.models import (
    BatchingConfig,
    ChunkFingerprint,
    GlobalDatasetProfile,
)
from atlas.data_io.dataset_config import DatasetConfig, infer_dataset_config
from atlas.data_io.loader import (
    _is_temporal_column,
    _resolve_delimiter,
    is_parquet_available,
)
from atlas.data_io.validation import validate_label_column


def compute_dataset_hash(file_path: str | Path) -> str:
    """Compute a fast, deterministic fingerprint of a dataset file without reading it all."""
    path = Path(file_path).resolve()
    stat = path.stat()
    h = hashlib.sha256()
    h.update(str(stat.st_size).encode("utf-8"))
    h.update(str(stat.st_mtime_ns).encode("utf-8"))
    sample_bytes = 65_536
    with path.open("rb") as fh:
        head = fh.read(sample_bytes)
        h.update(head)
        if stat.st_size > sample_bytes:
            fh.seek(max(0, stat.st_size - sample_bytes))
            h.update(fh.read(sample_bytes))
    return h.hexdigest()


def iter_tabular_chunks(
    file_path: str | Path,
    *,
    delimiter: str | None = None,
    chunksize: int = 100_000,
) -> Iterator[pd.DataFrame]:
    """Yield DataFrame chunks from CSV/TSV or Parquet files with bounded memory."""
    path = Path(file_path)
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        if not is_parquet_available():
            raise ImportError(
                "Reading Parquet files requires 'pyarrow'. "
                "Install it with: pip install pyarrow"
            )
        import pyarrow.parquet as pq

        pf = pq.ParquetFile(path)
        for batch in pf.iter_batches(batch_size=chunksize):
            yield batch.to_pandas()
        return

    sep = _resolve_delimiter(path, delimiter)
    reader = pd.read_csv(path, sep=sep, chunksize=chunksize, low_memory=False)
    for chunk in reader:
        yield chunk


def _normalize_chunk_columns(chunk: pd.DataFrame, strip: bool) -> pd.DataFrame:
    if not strip:
        return chunk
    renamed = [c.strip() if isinstance(c, str) else c for c in chunk.columns]
    if renamed != list(chunk.columns):
        chunk = chunk.copy()
        chunk.columns = renamed
    return chunk


def _count_empty_rows(chunk: pd.DataFrame) -> int:
    if chunk.empty:
        return 0
    empty_mask = np.ones(len(chunk), dtype=bool)
    for col in chunk.columns:
        series = chunk[col]
        if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
            col_empty = series.isna() | series.fillna("").astype(str).str.strip().eq("")
        else:
            col_empty = series.isna()
        empty_mask &= col_empty.to_numpy(dtype=bool, na_value=True)
        if not empty_mask.any():
            return 0
    return int(empty_mask.sum())


def _is_normal_label(value: str, normal_set: set[str]) -> bool:
    return value.strip().lower() in normal_set


def _cosine_or_l2_distance(a: np.ndarray, b: np.ndarray) -> float:
    diff = a - b
    return float(np.linalg.norm(diff))


def recommend_strategy(profile: GlobalDatasetProfile) -> tuple[str, str]:
    """Deterministically recommend the best partitioning strategy for a dataset profile."""
    normal_set = {lbl.strip().lower() for lbl in profile.normal_labels}
    attack_labels = [
        lbl for lbl in profile.stratify_counts if not _is_normal_label(lbl, normal_set)
    ]

    if profile.label_transition_rate < 0.05 and len(profile.label_counts) >= 2:
        return (
            "sequential",
            f"Strongly block-ordered labels (transition_rate={profile.label_transition_rate:.4f} < 0.05); "
            "contiguous blocks preserve row-order leakage and capture-window drift.",
        )

    if profile.temporal_columns and profile.max_chunk_drift >= 1.5:
        return (
            "sequential",
            f"Temporal column(s) {profile.temporal_columns[:3]} with substantial cross-chunk drift "
            f"(max_drift={profile.max_chunk_drift:.3f}); contiguous blocks preserve temporal structure.",
        )

    if len(attack_labels) >= 2 and profile.normal_count > 0:
        return (
            "by_class",
            f"Monolithic dataset with {len(attack_labels)} distinct attack classes; "
            "by_class isolates each attack family against a normal reference pool (thesis §3.9.2).",
        )

    return (
        "stratified",
        f"Homogeneous/mixed distribution (transition_rate={profile.label_transition_rate:.4f}, "
        f"max_drift={profile.max_chunk_drift:.3f}); stratified preserves class balance with rare-class protection.",
    )


class _WelfordStats:
    """Vectorized Chan/Welford running statistics for one numeric column."""

    __slots__ = ("count", "mean", "m2", "min_val", "max_val", "nan_count", "inf_count", "total_seen")

    def __init__(self) -> None:
        self.count: int = 0
        self.mean: float = 0.0
        self.m2: float = 0.0
        self.min_val: float = math.inf
        self.max_val: float = -math.inf
        self.nan_count: int = 0
        self.inf_count: int = 0
        self.total_seen: int = 0

    def update(self, arr: np.ndarray) -> tuple[float | None, float | None, int, int]:
        n_total = int(arr.size)
        if n_total == 0:
            return None, None, 0, 0
        self.total_seen += n_total
        is_nan = np.isnan(arr)
        is_inf = np.isinf(arr)
        n_nan = int(is_nan.sum())
        n_inf = int(is_inf.sum())
        self.nan_count += n_nan
        self.inf_count += n_inf

        finite = arr[~(is_nan | is_inf)]
        n_b = int(finite.size)
        if n_b == 0:
            return None, None, n_nan, n_inf

        mean_b = float(finite.mean())
        m2_b = float(np.sum((finite - mean_b) ** 2)) if n_b > 1 else 0.0
        std_b = math.sqrt(m2_b / n_b) if n_b > 0 else 0.0
        min_b = float(finite.min())
        max_b = float(finite.max())

        if self.count == 0:
            self.count = n_b
            self.mean = mean_b
            self.m2 = m2_b
            self.min_val = min_b
            self.max_val = max_b
        else:
            delta = mean_b - self.mean
            new_count = self.count + n_b
            self.mean += delta * (n_b / new_count)
            self.m2 += m2_b + (delta ** 2) * (self.count * n_b / new_count)
            self.count = new_count
            if min_b < self.min_val:
                self.min_val = min_b
            if max_b > self.max_val:
                self.max_val = max_b

        return mean_b, std_b, n_nan, n_inf

    @property
    def std(self) -> float:
        return math.sqrt(self.m2 / self.count) if self.count > 0 else 0.0

    @property
    def is_constant(self) -> bool:
        return self.count > 0 and self.min_val == self.max_val


def _select_stratify_column(
    columns: list[str],
    label_col: str,
    dataset_config: DatasetConfig,
    batching_config: BatchingConfig,
) -> str:
    if batching_config.stratify_column:
        candidate = batching_config.stratify_column.strip()
        if candidate in columns:
            return candidate
    for aux in dataset_config.auxiliary_stratification_columns:
        candidate = aux.strip() if dataset_config.strip_column_names else aux
        if candidate in columns and candidate != label_col:
            return candidate
    return label_col


def profile_dataset_streaming(
    file_path: str | Path,
    dataset_config: DatasetConfig | None = None,
    *,
    config: BatchingConfig | None = None,
) -> GlobalDatasetProfile:
    """Profile a tabular dataset in streaming (0 LLM calls, bounded RAM).

    Measures exact global row/class counts, rare classes, inverted imbalance,
    global/intra/cross-chunk duplication, global constant columns, NaN/Inf rates,
    global frozen categorical codebooks, label ordering, and per-chunk drift.
    """
    path = Path(file_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Dataset file not found: {path}")

    cfg = dataset_config or infer_dataset_config(path)
    bcfg = config or BatchingConfig()
    dataset_hash = compute_dataset_hash(path)
    file_size = path.stat().st_size

    label_col = cfg.label_column.strip() if cfg.strip_column_names else cfg.label_column
    ignored_set = {
        (c.strip() if cfg.strip_column_names else c) for c in cfg.ignored_columns
    }
    normal_labels = [str(lbl).strip() for lbl in (cfg.normal_labels or ["BENIGN"])]
    normal_set = {lbl.lower() for lbl in normal_labels}

    total_rows = 0
    empty_row_count = 0
    label_counts: Counter[str] = Counter()
    stratify_counts: Counter[str] = Counter()
    stratify_col: str = label_col

    numeric_cols: list[str] = []
    temporal_cols: list[str] = []
    categorical_cols: list[str] = []
    welford: dict[str, _WelfordStats] = {}
    cat_counters: dict[str, Counter[str]] = {}
    min_timestamps: dict[str, pd.Timestamp] = {}
    schema_initialized = False

    # Exact + deterministic 1/16 sampled hash tracking for bounded-RAM deduplication
    duplication_exact = True
    seen_hashes: set[int] = set()
    intra_dups = 0
    cross_dups = 0
    sampled_seen: set[int] = set()
    sampled_total = 0
    sampled_intra = 0
    sampled_cross = 0
    sample_mask = np.uint64(0xF)  # 1/16 deterministic subsample

    total_transitions = 0
    total_adjacent_pairs = 0
    prev_last_label: str | None = None

    chunk_fingerprints: list[ChunkFingerprint] = []
    chunk_index = 0

    for raw_chunk in iter_tabular_chunks(
        path, delimiter=cfg.delimiter, chunksize=bcfg.chunksize
    ):
        chunk = _normalize_chunk_columns(raw_chunk, cfg.strip_column_names)
        if not schema_initialized:
            validate_label_column(chunk.columns.tolist(), label_col)
            stratify_col = _select_stratify_column(
                chunk.columns.tolist(), label_col, cfg, bcfg
            )
            for col in chunk.columns:
                if col == label_col or col in ignored_set:
                    continue
                if pd.api.types.is_numeric_dtype(chunk[col]):
                    numeric_cols.append(col)
                    welford[col] = _WelfordStats()
                elif pd.api.types.is_bool_dtype(chunk[col]):
                    numeric_cols.append(col)
                    welford[col] = _WelfordStats()
                else:
                    parsed_dt = _is_temporal_column(str(col), chunk[col])
                    if parsed_dt is not None:
                        temporal_cols.append(col)
                        welford[col] = _WelfordStats()
                    else:
                        categorical_cols.append(col)
                        cat_counters[col] = Counter()
            schema_initialized = True

        n_rows = len(chunk)
        if n_rows == 0:
            continue

        row_start = total_rows
        row_end = total_rows + n_rows
        total_rows += n_rows
        empty_row_count += _count_empty_rows(chunk)

        # Label and stratification counts + transition rate
        lbl_series = chunk[label_col].fillna("__MISSING__").astype(str).str.strip()
        lbl_vals = lbl_series.tolist()
        chunk_lbl_counts = {str(k): int(v) for k, v in Counter(lbl_vals).items()}
        label_counts.update(chunk_lbl_counts)

        if stratify_col == label_col:
            stratify_counts.update(chunk_lbl_counts)
        else:
            strat_series = chunk[stratify_col].fillna("__MISSING__").astype(str).str.strip()
            stratify_counts.update({str(k): int(v) for k, v in strat_series.value_counts().items()})

        chunk_transitions = 0
        chunk_pairs = max(0, n_rows - 1)
        if n_rows >= 2:
            arr_lbl = np.asarray(lbl_vals, dtype=object)
            chunk_transitions = int(np.sum(arr_lbl[1:] != arr_lbl[:-1]))
        if prev_last_label is not None and lbl_vals:
            if lbl_vals[0] != prev_last_label:
                total_transitions += 1
            total_adjacent_pairs += 1
        total_transitions += chunk_transitions
        total_adjacent_pairs += chunk_pairs
        prev_last_label = lbl_vals[-1] if lbl_vals else prev_last_label
        chunk_trans_rate = float(chunk_transitions / chunk_pairs) if chunk_pairs > 0 else 0.0

        # Numeric Welford + NaN/Inf rates
        chunk_means: dict[str, float] = {}
        chunk_stds: dict[str, float] = {}
        chunk_nan_cells = 0
        chunk_inf_cells = 0
        for col in numeric_cols:
            if col not in chunk.columns:
                continue
            vals = pd.to_numeric(chunk[col], errors="coerce").to_numpy(dtype=np.float64)
            m, s, n_nan, n_inf = welford[col].update(vals)
            chunk_nan_cells += n_nan
            chunk_inf_cells += n_inf
            if m is not None:
                chunk_means[col] = m
                chunk_stds[col] = s if s is not None else 0.0

        # Temporal columns
        for col in temporal_cols:
            if col not in chunk.columns:
                continue
            parsed_dt = pd.to_datetime(chunk[col], errors="coerce", format="mixed")
            valid_dt = parsed_dt.dropna()
            if not valid_dt.empty:
                cur_min = valid_dt.min()
                if col not in min_timestamps or cur_min < min_timestamps[col]:
                    min_timestamps[col] = cur_min
            ref_min = min_timestamps.get(col)
            if ref_min is not None:
                sec = (parsed_dt - ref_min).dt.total_seconds().to_numpy(dtype=np.float64)
                m, s, n_nan, n_inf = welford[col].update(sec)
                chunk_nan_cells += n_nan
                chunk_inf_cells += n_inf
                if m is not None:
                    chunk_means[col] = m
                    chunk_stds[col] = s if s is not None else 0.0

        # Categorical global codebook counts (bounded)
        for col in categorical_cols:
            if col not in chunk.columns:
                continue
            counter = cat_counters[col]
            if len(counter) >= bcfg.max_codebook_categories:
                continue
            norm = chunk[col].fillna("__MISSING__").astype(str).str.strip()
            for cat, cnt in norm.value_counts(dropna=False).items():
                key = str(cat)
                if key in counter or len(counter) < bcfg.max_codebook_categories:
                    counter[key] += int(cnt)

        # Row-level duplication (feature columns excluding ignored & label)
        dedup_cols = [c for c in chunk.columns if c not in ignored_set and c != label_col]
        if not dedup_cols:
            dedup_cols = [c for c in chunk.columns if c not in ignored_set]
        row_hashes = pd.util.hash_pandas_object(chunk[dedup_cols], index=False).to_numpy(dtype=np.uint64)

        # Unbiased 1/16 sampled tracking from chunk 0
        sampled_hashes = row_hashes[(row_hashes & sample_mask) == 0]
        if sampled_hashes.size > 0:
            sampled_total += int(sampled_hashes.size)
            s_uniq, s_counts = np.unique(sampled_hashes, return_counts=True)
            s_intra = int(np.sum(s_counts - 1))
            s_cross = 0
            for hv in s_uniq.tolist():
                if hv in sampled_seen:
                    s_cross += 1
                else:
                    sampled_seen.add(hv)
            sampled_intra += s_intra
            sampled_cross += s_cross

        chunk_intra_dups = 0
        if duplication_exact:
            uniq, counts = np.unique(row_hashes, return_counts=True)
            c_intra = int(np.sum(counts - 1))
            new_hashes: list[int] = []
            c_cross = 0
            for hv in uniq.tolist():
                if hv in seen_hashes:
                    c_cross += 1
                else:
                    new_hashes.append(hv)
            if len(seen_hashes) + len(new_hashes) > bcfg.max_unique_hashes:
                duplication_exact = False
                seen_hashes.clear()
                chunk_intra_dups = int(round((sampled_intra / max(1, sampled_total)) * n_rows))
            else:
                seen_hashes.update(new_hashes)
                intra_dups += c_intra
                cross_dups += c_cross
                chunk_intra_dups = c_intra
        else:
            chunk_intra_dups = int(round((sampled_intra / max(1, sampled_total)) * n_rows))

        num_denom = max(1, n_rows * max(1, len(numeric_cols) + len(temporal_cols)))
        chunk_fingerprints.append(
            ChunkFingerprint(
                chunk_index=chunk_index,
                row_start=row_start,
                row_end=row_end,
                row_count=n_rows,
                label_counts=chunk_lbl_counts,
                label_transition_rate=chunk_trans_rate,
                nan_rate=float(chunk_nan_cells / num_denom),
                inf_rate=float(chunk_inf_cells / num_denom),
                numeric_means=chunk_means,
                numeric_stds=chunk_stds,
                intra_chunk_duplicates=chunk_intra_dups,
            )
        )
        chunk_index += 1

    if not duplication_exact and sampled_total > 0:
        intra_dups = int(round((sampled_intra / sampled_total) * total_rows))
        cross_dups = int(round((sampled_cross / sampled_total) * total_rows))

    global_dups = intra_dups + cross_dups

    # Finalize constant columns & NaN/Inf rates
    all_stat_cols = numeric_cols + temporal_cols
    global_constant_cols = [col for col in all_stat_cols if col in welford and welford[col].is_constant]
    global_nan_inf_rates = {
        col: {
            "nan_rate": round(float(welford[col].nan_count / max(1, welford[col].total_seen)), 6),
            "inf_rate": round(float(welford[col].inf_count / max(1, welford[col].total_seen)), 6),
        }
        for col in all_stat_cols
        if col in welford
    }

    # Finalize frozen global categorical codebooks (frequency-ordered rank ints)
    codebooks: dict[str, dict[str, int]] = {}
    inverse_codebooks: dict[str, dict[str, str]] = {}
    encoded_meta: dict[str, dict[str, Any]] = {}
    for col in categorical_cols:
        counter = cat_counters.get(col)
        if not counter:
            continue
        ordered = sorted(counter.keys(), key=lambda cat: (-int(counter[cat]), str(cat)))
        mapping = {cat: idx for idx, cat in enumerate(ordered)}
        codebooks[col] = mapping
        inverse_codebooks[col] = {str(idx): cat for cat, idx in mapping.items()}
        encoded_meta[col] = {
            "encoding": "frequency_rank_int",
            "unique_categories": len(mapping),
            "capped": len(mapping) >= bcfg.max_codebook_categories,
        }
    for col, ts in min_timestamps.items():
        encoded_meta[col] = {
            "encoding": "relative_epoch_seconds",
            "min_timestamp": str(ts),
        }

    # Class balance, inverted imbalance, and rare classes
    normal_count = sum(cnt for lbl, cnt in label_counts.items() if _is_normal_label(lbl, normal_set))
    attack_count = total_rows - normal_count
    inverted_imbalance = (
        normal_count > 0
        and attack_count > 0
        and total_rows > 0
        and (normal_count / total_rows) < 0.05
    )

    rare_classes: list[str] = []
    if total_rows > 0:
        for lbl, cnt in sorted(stratify_counts.items()):
            ratio = cnt / total_rows
            if ratio < bcfg.rare_class_max_ratio or (cnt < bcfg.rare_class_min_rows and ratio < 0.05):
                rare_classes.append(lbl)

    # Build standardized chunk fingerprint vectors and compute drift from centroid
    sorted_labels = sorted(label_counts.keys())
    selected_num_cols = [c for c in all_stat_cols if c not in global_constant_cols][:32]
    vectors: list[np.ndarray] = []
    for fp in chunk_fingerprints:
        vec: list[float] = []
        denom = max(1, fp.row_count)
        for lbl in sorted_labels:
            vec.append(fp.label_counts.get(lbl, 0) / denom)
        vec.append(fp.nan_rate)
        vec.append(fp.inf_rate)
        vec.append(fp.label_transition_rate)
        for col in selected_num_cols:
            st = welford[col]
            g_std = st.std if st.std > 1e-12 else 1.0
            c_mean = fp.numeric_means.get(col, st.mean)
            c_std = fp.numeric_stds.get(col, st.std)
            vec.append(max(-10.0, min(10.0, (c_mean - st.mean) / g_std)))
            vec.append(max(-10.0, min(10.0, (c_std - st.std) / g_std)))
        arr = np.asarray(vec, dtype=np.float64)
        fp.fingerprint_vector = [round(float(x), 6) for x in arr.tolist()]
        vectors.append(arr)

    mean_drift = 0.0
    max_drift = 0.0
    if len(vectors) >= 2:
        centroid = np.mean(np.vstack(vectors), axis=0)
        drifts = [_cosine_or_l2_distance(v, centroid) for v in vectors]
        for fp, d in zip(chunk_fingerprints, drifts):
            fp.drift_from_centroid = round(float(d), 6)
        mean_drift = float(np.mean(drifts))
        max_drift = float(np.max(drifts))

    global_trans_rate = (
        float(total_transitions / total_adjacent_pairs) if total_adjacent_pairs > 0 else 0.0
    )

    profile = GlobalDatasetProfile(
        source_path=str(path),
        file_size_bytes=file_size,
        dataset_hash=dataset_hash,
        total_rows=total_rows,
        label_column=label_col,
        stratify_column=stratify_col,
        label_counts=dict(sorted(label_counts.items())),
        stratify_counts=dict(sorted(stratify_counts.items())),
        normal_labels=normal_labels,
        normal_count=normal_count,
        attack_count=attack_count,
        inverted_imbalance=inverted_imbalance,
        rare_classes=rare_classes,
        empty_row_count=empty_row_count,
        global_duplicate_rows=global_dups,
        intra_chunk_duplicate_rows=intra_dups,
        cross_chunk_duplicate_rows=cross_dups,
        duplication_exact=duplication_exact,
        global_constant_columns=global_constant_cols,
        global_nan_inf_rates=global_nan_inf_rates,
        numeric_columns=numeric_cols,
        temporal_columns=temporal_cols,
        min_timestamps={col: str(ts) for col, ts in min_timestamps.items()},
        label_transition_rate=global_trans_rate,
        mean_chunk_drift=mean_drift,
        max_chunk_drift=max_drift,
        codebooks=codebooks,
        inverse_codebooks=inverse_codebooks,
        encoded_metadata_columns=encoded_meta,
        chunk_fingerprints=chunk_fingerprints,
    )
    strategy, reason = recommend_strategy(profile)
    profile.recommended_strategy = strategy
    profile.recommendation_reason = reason
    return profile
