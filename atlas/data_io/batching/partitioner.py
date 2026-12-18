"""Streaming dataset partitioner (Capa 1 — sequential, by_class, stratified)."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, datetime
import json
import math
from pathlib import Path
import re
from typing import Any

import numpy as np
import pandas as pd

from atlas.data_io.batching.models import (
    BATCH_MANIFEST_VERSION,
    BatchingConfig,
    BatchManifest,
    GlobalDatasetProfile,
    StagedBatchEntry,
)
from atlas.data_io.batching.profiler import (
    _normalize_chunk_columns,
    iter_tabular_chunks,
)
from atlas.data_io.dataset_config import DatasetConfig
from atlas.data_io.loader import is_parquet_available
from atlas.paths import get_staged_batches_dir

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_tag(text: str, max_len: int = 40) -> str:
    cleaned = _SAFE_NAME_RE.sub("_", str(text or "").strip()).strip("._-")
    return (cleaned or "item")[:max_len]


def _is_normal_label(value: str, normal_set: set[str]) -> bool:
    return value.strip().lower() in normal_set


class _StreamingBatchWriter:
    """Writes DataFrame slices sequentially to CSV (default) or Parquet."""

    def __init__(self, path: Path, output_format: str) -> None:
        self.path = path
        self.output_format = output_format
        self.rows_written = 0
        self._header_written = False
        self._parquet_writer: Any = None
        self._parquet_schema: Any = None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self.path.unlink()

    def write(self, df: pd.DataFrame) -> None:
        if df.empty:
            return
        if self.output_format == "parquet":
            import pyarrow as pa
            import pyarrow.parquet as pq

            if self._parquet_schema is None:
                table = pa.Table.from_pandas(df, preserve_index=False)
                self._parquet_schema = table.schema
                self._parquet_writer = pq.ParquetWriter(self.path, self._parquet_schema)
            else:
                table = pa.Table.from_pandas(
                    df, schema=self._parquet_schema, preserve_index=False, safe=False
                )
            self._parquet_writer.write_table(table)
        else:
            df.to_csv(
                self.path,
                mode="a",
                header=not self._header_written,
                index=False,
            )
            self._header_written = True
        self.rows_written += len(df)

    def close(self) -> None:
        if self._parquet_writer is not None:
            self._parquet_writer.close()
            self._parquet_writer = None


class _BatchAccumulator:
    """Tracks metadata & lightweight numeric fingerprint while writing one batch."""

    def __init__(
        self,
        batch_id: str,
        file_path: Path,
        output_format: str,
        strategy: str,
        *,
        is_rare_spotlight: bool = False,
        shared_reference_pool: bool = False,
        oversampled_rare_classes: list[str] | None = None,
        target_class: str | None = None,
    ) -> None:
        self.batch_id = batch_id
        self.file_path = file_path
        self.output_format = output_format
        self.strategy = strategy
        self.writer = _StreamingBatchWriter(file_path, output_format)
        self.label_counts: Counter[str] = Counter()
        self.stratify_counts: Counter[str] = Counter()
        self.row_ranges: list[list[int]] = []
        self.is_rare_spotlight = is_rare_spotlight
        self.shared_reference_pool = shared_reference_pool
        self.oversampled_rare_classes = list(oversampled_rare_classes or [])
        self.target_class = target_class

        self._num_count: dict[str, int] = defaultdict(int)
        self._num_sum: dict[str, float] = defaultdict(float)
        self._nan_cells: int = 0
        self._inf_cells: int = 0
        self._total_cells: int = 0

    def append(
        self,
        df: pd.DataFrame,
        *,
        label_col: str,
        stratify_col: str,
        fp_cols: list[str],
        row_range: tuple[int, int] | None = None,
    ) -> None:
        if df.empty:
            return
        self.writer.write(df)
        lbls = df[label_col].fillna("__MISSING__").astype(str).str.strip()
        self.label_counts.update({str(k): int(v) for k, v in lbls.value_counts().items()})
        if stratify_col == label_col:
            self.stratify_counts.update({str(k): int(v) for k, v in lbls.value_counts().items()})
        else:
            s_vals = df[stratify_col].fillna("__MISSING__").astype(str).str.strip()
            self.stratify_counts.update({str(k): int(v) for k, v in s_vals.value_counts().items()})

        if row_range is not None:
            start, end = row_range
            if self.row_ranges and self.row_ranges[-1][1] == start:
                self.row_ranges[-1][1] = end
            elif len(self.row_ranges) < 64:
                self.row_ranges.append([start, end])

        for col in fp_cols:
            if col not in df.columns:
                continue
            vals = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=np.float64)
            is_nan = np.isnan(vals)
            is_inf = np.isinf(vals)
            self._nan_cells += int(is_nan.sum())
            self._inf_cells += int(is_inf.sum())
            self._total_cells += int(vals.size)
            finite = vals[~(is_nan | is_inf)]
            if finite.size > 0:
                self._num_count[col] += int(finite.size)
                self._num_sum[col] += float(finite.sum())

    def close_and_build(
        self,
        *,
        sorted_labels: list[str],
        normal_set: set[str],
        fp_cols: list[str],
    ) -> StagedBatchEntry:
        self.writer.close()
        n = self.writer.rows_written
        present_labels = [lbl for lbl, cnt in self.label_counts.items() if cnt > 0]
        is_monoclass = len(present_labels) <= 1
        monoclass_role: str | None = None
        if is_monoclass and present_labels:
            monoclass_role = (
                "benign" if _is_normal_label(present_labels[0], normal_set) else "attack"
            )

        denom = max(1, n)
        vec: list[float] = [self.label_counts.get(lbl, 0) / denom for lbl in sorted_labels]
        cell_denom = max(1, self._total_cells)
        vec.append(self._nan_cells / cell_denom)
        vec.append(self._inf_cells / cell_denom)
        for col in fp_cols:
            cnt = self._num_count.get(col, 0)
            vec.append((self._num_sum[col] / cnt) if cnt > 0 else 0.0)

        return StagedBatchEntry(
            batch_id=self.batch_id,
            file_path=str(self.file_path),
            file_format=self.output_format,
            strategy=self.strategy,
            row_count=n,
            row_ranges=self.row_ranges,
            label_counts=dict(sorted(self.label_counts.items())),
            stratify_counts=dict(sorted(self.stratify_counts.items())),
            is_monoclass=is_monoclass,
            monoclass_role=monoclass_role,
            is_rare_spotlight=self.is_rare_spotlight,
            shared_reference_pool=self.shared_reference_pool,
            oversampled_rare_classes=self.oversampled_rare_classes,
            target_class=self.target_class,
            fingerprint_vector=vec,
        )


def _standardize_batch_fingerprints(entries: list[StagedBatchEntry]) -> None:
    """Standardize fingerprint vectors across staged batches and compute drift from centroid."""
    if not entries:
        return
    mat = np.asarray([e.fingerprint_vector for e in entries], dtype=np.float64)
    if mat.ndim != 2 or mat.shape[1] == 0:
        return
    col_mean = np.mean(mat, axis=0)
    col_std = np.std(mat, axis=0)
    col_std = np.where(col_std > 1e-12, col_std, 1.0)
    normed = np.clip((mat - col_mean) / col_std, -10.0, 10.0)
    centroid = np.mean(normed, axis=0)
    for entry, row in zip(entries, normed):
        entry.fingerprint_vector = [round(float(x), 6) for x in row.tolist()]
        entry.drift_from_centroid = round(float(np.linalg.norm(row - centroid)), 6)


def _collect_normal_reference_pool(
    file_path: Path,
    dataset_config: DatasetConfig,
    profile: GlobalDatasetProfile,
    *,
    cap: int,
    chunksize: int,
    seed: int,
) -> pd.DataFrame:
    """Collect up to `cap` normal rows deterministically in streaming."""
    if profile.normal_count <= 0 or cap <= 0:
        return pd.DataFrame()
    normal_set = {lbl.lower() for lbl in profile.normal_labels}
    label_col = profile.label_column
    take_all = profile.normal_count <= cap
    rng = np.random.default_rng(seed)

    # Deterministic strided sampling when normal_count > cap
    stride = max(1, profile.normal_count // cap) if not take_all else 1
    seen_normal = 0
    collected: list[pd.DataFrame] = []
    collected_rows = 0

    for raw_chunk in iter_tabular_chunks(
        file_path, delimiter=dataset_config.delimiter, chunksize=chunksize
    ):
        chunk = _normalize_chunk_columns(raw_chunk, dataset_config.strip_column_names)
        lbls = chunk[label_col].fillna("__MISSING__").astype(str).str.strip().str.lower()
        norm_df = chunk.loc[lbls.isin(normal_set)]
        if norm_df.empty:
            continue
        if take_all:
            collected.append(norm_df.copy())
            collected_rows += len(norm_df)
        else:
            idx_local = np.arange(len(norm_df))
            keep_mask = ((seen_normal + idx_local) % stride) == 0
            picked = norm_df.iloc[keep_mask]
            if not picked.empty:
                collected.append(picked.copy())
                collected_rows += len(picked)
            seen_normal += len(norm_df)
        if take_all and collected_rows >= cap:
            break

    if not collected:
        return pd.DataFrame()
    pool = pd.concat(collected, ignore_index=True)
    if len(pool) > cap:
        chosen = np.sort(rng.choice(len(pool), size=cap, replace=False))
        pool = pool.iloc[chosen].reset_index(drop=True)
    return pool


def load_batch_manifest(manifest_path: str | Path) -> BatchManifest:
    """Load a persisted BatchManifest from disk."""
    path = Path(manifest_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    return BatchManifest.from_dict(payload)


def stage_dataset_batches(
    file_path: str | Path,
    dataset_config: DatasetConfig,
    profile: GlobalDatasetProfile,
    *,
    config: BatchingConfig | None = None,
    staging_root: str | Path | None = None,
    force_rebuild: bool = False,
) -> BatchManifest:
    """Split and persist a dataset into staged batches using streaming I/O.

    Reuses a cached manifest if all referenced staged files already exist and
    `force_rebuild` is False.
    """
    path = Path(file_path).resolve()
    bcfg = config or BatchingConfig()
    output_format = bcfg.output_format
    if output_format == "parquet" and not is_parquet_available():
        raise ImportError(
            "Parquet staging requires 'pyarrow'. "
            "Install it with `pip install pyarrow` or use output_format='csv' (default)."
        )

    resolved_strategy = (
        profile.recommended_strategy if bcfg.strategy == "auto" else bcfg.strategy
    )
    ext = ".parquet" if output_format == "parquet" else ".csv"

    root = Path(staging_root) if staging_root else get_staged_batches_dir()
    dir_name = (
        f"{_safe_tag(path.stem, 32)}_{profile.dataset_hash[:12]}"
        f"_{resolved_strategy}_{bcfg.max_rows_per_batch}_{output_format}"
    )
    staging_dir = root / dir_name
    manifest_path = staging_dir / "batch_manifest.json"
    codebooks_path = staging_dir / "global_codebooks.json"
    profile_path = staging_dir / "global_profile.json"

    if not force_rebuild and manifest_path.is_file() and codebooks_path.is_file():
        try:
            cached = load_batch_manifest(manifest_path)
            if (
                cached.dataset_hash == profile.dataset_hash
                and cached.batches
                and all(Path(b.file_path).is_file() for b in cached.batches)
            ):
                return cached
        except Exception:
            pass

    staging_dir.mkdir(parents=True, exist_ok=True)
    codebooks_path.write_text(
        json.dumps(profile.to_codebooks_payload(), indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    profile_path.write_text(
        json.dumps(profile.to_compact_summary(), indent=2, ensure_ascii=True),
        encoding="utf-8",
    )

    label_col = profile.label_column
    stratify_col = profile.stratify_column
    normal_set = {lbl.lower() for lbl in profile.normal_labels}
    sorted_labels = sorted(profile.label_counts.keys())
    fp_cols = [c for c in profile.numeric_columns if c not in profile.global_constant_columns][:32]

    accumulators: list[_BatchAccumulator] = []

    if resolved_strategy == "sequential":
        accumulators = _stage_sequential(
            path,
            dataset_config,
            bcfg,
            staging_dir,
            ext,
            label_col=label_col,
            stratify_col=stratify_col,
            fp_cols=fp_cols,
        )
    elif resolved_strategy == "by_class":
        accumulators = _stage_by_class(
            path,
            dataset_config,
            profile,
            bcfg,
            staging_dir,
            ext,
            label_col=label_col,
            stratify_col=stratify_col,
            normal_set=normal_set,
            fp_cols=fp_cols,
        )
    elif resolved_strategy == "stratified":
        accumulators = _stage_stratified(
            path,
            dataset_config,
            profile,
            bcfg,
            staging_dir,
            ext,
            label_col=label_col,
            stratify_col=stratify_col,
            normal_set=normal_set,
            fp_cols=fp_cols,
        )
    else:
        raise ValueError(f"Unsupported resolved strategy: {resolved_strategy}")

    entries = [
        acc.close_and_build(
            sorted_labels=sorted_labels,
            normal_set=normal_set,
            fp_cols=fp_cols,
        )
        for acc in accumulators
        if acc.writer.rows_written > 0
    ]
    # Ensure any zero-row writers are closed and removed
    for acc in accumulators:
        if acc.writer.rows_written == 0:
            acc.writer.close()
            if acc.file_path.exists():
                acc.file_path.unlink()

    _standardize_batch_fingerprints(entries)

    manifest = BatchManifest(
        manifest_version=BATCH_MANIFEST_VERSION,
        dataset_name=dataset_config.dataset_display_name or dataset_config.dataset_name,
        dataset_hash=profile.dataset_hash,
        source_path=str(path),
        staging_dir=str(staging_dir),
        resolved_strategy=resolved_strategy,
        output_format=output_format,
        codebooks_path=str(codebooks_path),
        profile_path=str(profile_path),
        config=bcfg,
        global_profile_summary=profile.to_compact_summary(),
        batches=entries,
        created_at=datetime.now(UTC).isoformat(),
    )
    manifest_path.write_text(
        json.dumps(manifest.to_dict(), indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    return manifest


def _stage_sequential(
    file_path: Path,
    dataset_config: DatasetConfig,
    bcfg: BatchingConfig,
    staging_dir: Path,
    ext: str,
    *,
    label_col: str,
    stratify_col: str,
    fp_cols: list[str],
) -> list[_BatchAccumulator]:
    accumulators: list[_BatchAccumulator] = []
    current: _BatchAccumulator | None = None
    batch_idx = 0
    global_row = 0

    for raw_chunk in iter_tabular_chunks(
        file_path, delimiter=dataset_config.delimiter, chunksize=bcfg.chunksize
    ):
        chunk = _normalize_chunk_columns(raw_chunk, dataset_config.strip_column_names)
        offset = 0
        n = len(chunk)
        while offset < n:
            if current is None or current.writer.rows_written >= bcfg.max_rows_per_batch:
                if current is not None:
                    current.writer.close()
                batch_id = f"batch_{batch_idx:03d}_seq"
                current = _BatchAccumulator(
                    batch_id,
                    staging_dir / f"{batch_id}{ext}",
                    bcfg.output_format,
                    "sequential",
                )
                accumulators.append(current)
                batch_idx += 1

            space = bcfg.max_rows_per_batch - current.writer.rows_written
            take = min(space, n - offset)
            sub = chunk.iloc[offset : offset + take]
            current.append(
                sub,
                label_col=label_col,
                stratify_col=stratify_col,
                fp_cols=fp_cols,
                row_range=(global_row + offset, global_row + offset + take),
            )
            offset += take
        global_row += n

    return accumulators


def _stage_by_class(
    file_path: Path,
    dataset_config: DatasetConfig,
    profile: GlobalDatasetProfile,
    bcfg: BatchingConfig,
    staging_dir: Path,
    ext: str,
    *,
    label_col: str,
    stratify_col: str,
    normal_set: set[str],
    fp_cols: list[str],
) -> list[_BatchAccumulator]:
    # Identify attack classes vs normal classes
    attack_classes = sorted(
        cls for cls in profile.stratify_counts if not _is_normal_label(cls, normal_set)
    )
    # If dataset is pure-normal or has only 1 label overall, fall back to sequential
    if not attack_classes:
        return _stage_sequential(
            file_path,
            dataset_config,
            bcfg,
            staging_dir,
            ext,
            label_col=label_col,
            stratify_col=stratify_col,
            fp_cols=fp_cols,
        )

    if profile.inverted_imbalance:
        # Preserve the entire rare normal pool (e.g. BoT-IoT 477 benign rows)
        pool_cap = min(bcfg.normal_pool_cap, max(1, bcfg.max_rows_per_batch // 2))
    else:
        pool_cap = min(bcfg.normal_pool_cap, max(1, bcfg.max_rows_per_batch // 2))

    normal_pool = _collect_normal_reference_pool(
        file_path,
        dataset_config,
        profile,
        cap=pool_cap,
        chunksize=bcfg.chunksize,
        seed=bcfg.seed,
    )
    pool_size = len(normal_pool)
    use_shared_pool = pool_size > 0
    attack_capacity = max(1, bcfg.max_rows_per_batch - pool_size)

    all_accumulators: list[_BatchAccumulator] = []
    active_by_class: dict[str, _BatchAccumulator] = {}
    part_counter: Counter[str] = Counter()
    attack_rows_written: Counter[str] = Counter()

    def _open_next_part(cls_name: str) -> _BatchAccumulator:
        prev = active_by_class.get(cls_name)
        if prev is not None:
            prev.writer.close()
        part_idx = part_counter[cls_name]
        part_counter[cls_name] += 1
        batch_id = f"batch_cls_{_safe_tag(cls_name, 28)}_p{part_idx:02d}"
        acc = _BatchAccumulator(
            batch_id,
            staging_dir / f"{batch_id}{ext}",
            bcfg.output_format,
            "by_class",
            shared_reference_pool=use_shared_pool,
            oversampled_rare_classes=(
                [cls_name] if cls_name in profile.rare_classes else []
            ),
            target_class=cls_name,
        )
        if use_shared_pool:
            acc.append(
                normal_pool,
                label_col=label_col,
                stratify_col=stratify_col,
                fp_cols=fp_cols,
            )
        active_by_class[cls_name] = acc
        attack_rows_written[cls_name] = 0
        all_accumulators.append(acc)
        return acc

    for raw_chunk in iter_tabular_chunks(
        file_path, delimiter=dataset_config.delimiter, chunksize=bcfg.chunksize
    ):
        chunk = _normalize_chunk_columns(raw_chunk, dataset_config.strip_column_names)
        lbls_lower = chunk[label_col].fillna("__MISSING__").astype(str).str.strip().str.lower()
        attack_mask = ~lbls_lower.isin(normal_set)
        attack_df = chunk.loc[attack_mask]
        if attack_df.empty:
            continue

        strat_vals = attack_df[stratify_col].fillna("__MISSING__").astype(str).str.strip()
        for cls_name, group_idx in strat_vals.groupby(strat_vals).groups.items():
            cls_key = str(cls_name)
            grp = attack_df.loc[group_idx]
            offset = 0
            n_grp = len(grp)
            while offset < n_grp:
                acc = active_by_class.get(cls_key)
                if acc is None or attack_rows_written[cls_key] >= attack_capacity:
                    acc = _open_next_part(cls_key)
                space = attack_capacity - attack_rows_written[cls_key]
                take = min(space, n_grp - offset)
                acc.append(
                    grp.iloc[offset : offset + take],
                    label_col=label_col,
                    stratify_col=stratify_col,
                    fp_cols=fp_cols,
                )
                attack_rows_written[cls_key] += take
                offset += take

    return all_accumulators


def _stage_stratified(
    file_path: Path,
    dataset_config: DatasetConfig,
    profile: GlobalDatasetProfile,
    bcfg: BatchingConfig,
    staging_dir: Path,
    ext: str,
    *,
    label_col: str,
    stratify_col: str,
    normal_set: set[str],
    fp_cols: list[str],
) -> list[_BatchAccumulator]:
    rare_set = set(profile.rare_classes)
    # Exclude normal from rare spotlight if inverted imbalance — instead handle normal pool cleanly
    normal_is_rare = profile.inverted_imbalance
    spotlight_rare = sorted(
        cls for cls in rare_set if not (normal_is_rare and _is_normal_label(cls, normal_set))
    )
    spotlight_set = set(spotlight_rare)

    rare_rows_total = sum(profile.stratify_counts.get(cls, 0) for cls in spotlight_rare)
    non_rare_total = max(0, profile.total_rows - rare_rows_total)

    all_accumulators: list[_BatchAccumulator] = []
    spotlight_acc: _BatchAccumulator | None = None

    if spotlight_rare:
        batch_id = "batch_rare_spotlight"
        spotlight_acc = _BatchAccumulator(
            batch_id,
            staging_dir / f"{batch_id}{ext}",
            bcfg.output_format,
            "stratified",
            is_rare_spotlight=True,
            shared_reference_pool=profile.normal_count > 0,
            oversampled_rare_classes=spotlight_rare,
        )
        # Pair rare classes with a deterministic normal reference sample (up to remaining capacity)
        if profile.normal_count > 0:
            bg_cap = min(
                bcfg.normal_pool_cap,
                max(100, bcfg.max_rows_per_batch - rare_rows_total),
            )
            bg_pool = _collect_normal_reference_pool(
                file_path,
                dataset_config,
                profile,
                cap=bg_cap,
                chunksize=bcfg.chunksize,
                seed=bcfg.seed,
            )
            if not bg_pool.empty:
                spotlight_acc.append(
                    bg_pool,
                    label_col=label_col,
                    stratify_col=stratify_col,
                    fp_cols=fp_cols,
                )
        all_accumulators.append(spotlight_acc)

    num_buckets = math.ceil(non_rare_total / bcfg.max_rows_per_batch) if non_rare_total > 0 else 0
    buckets: list[_BatchAccumulator] = []

    shared_normal_pool = pd.DataFrame()
    if normal_is_rare and num_buckets > 1:
        shared_normal_pool = _collect_normal_reference_pool(
            file_path,
            dataset_config,
            profile,
            cap=min(bcfg.normal_pool_cap, max(1, bcfg.max_rows_per_batch // 2)),
            chunksize=bcfg.chunksize,
            seed=bcfg.seed,
        )

    for idx in range(num_buckets):
        batch_id = f"batch_{idx:03d}_strat"
        acc = _BatchAccumulator(
            batch_id,
            staging_dir / f"{batch_id}{ext}",
            bcfg.output_format,
            "stratified",
            shared_reference_pool=not shared_normal_pool.empty,
        )
        if not shared_normal_pool.empty:
            acc.append(
                shared_normal_pool,
                label_col=label_col,
                stratify_col=stratify_col,
                fp_cols=fp_cols,
            )
        buckets.append(acc)
        all_accumulators.append(acc)

    # Seeded per-class starting offsets for deterministic round-robin assignment
    rng = np.random.default_rng(bcfg.seed)
    class_cursors: dict[str, int] = {}
    class_perms: dict[str, np.ndarray] = {}
    if num_buckets > 0:
        for cls in sorted(profile.stratify_counts.keys()):
            if cls not in spotlight_set:
                class_perms[cls] = rng.permutation(num_buckets)
                class_cursors[cls] = 0

    for raw_chunk in iter_tabular_chunks(
        file_path, delimiter=dataset_config.delimiter, chunksize=bcfg.chunksize
    ):
        chunk = _normalize_chunk_columns(raw_chunk, dataset_config.strip_column_names)
        strat_vals = chunk[stratify_col].fillna("__MISSING__").astype(str).str.strip()

        if spotlight_acc is not None:
            rare_mask = strat_vals.isin(spotlight_set)
            if rare_mask.any():
                spotlight_acc.append(
                    chunk.loc[rare_mask],
                    label_col=label_col,
                    stratify_col=stratify_col,
                    fp_cols=fp_cols,
                )
            non_rare_chunk = chunk.loc[~rare_mask]
            non_rare_strat = strat_vals.loc[~rare_mask]
        else:
            non_rare_chunk = chunk
            non_rare_strat = strat_vals

        if num_buckets == 0 or non_rare_chunk.empty:
            continue

        # If normal pool is already replicated into every bucket, skip normal rows here
        if not shared_normal_pool.empty:
            lbl_lower = (
                non_rare_chunk[label_col].fillna("__MISSING__").astype(str).str.strip().str.lower()
            )
            keep_mask = ~lbl_lower.isin(normal_set)
            non_rare_chunk = non_rare_chunk.loc[keep_mask]
            non_rare_strat = non_rare_strat.loc[keep_mask]
            if non_rare_chunk.empty:
                continue

        bucket_indices: dict[int, list[Any]] = defaultdict(list)
        for cls_name, group_idx in non_rare_strat.groupby(non_rare_strat).groups.items():
            cls_key = str(cls_name)
            if cls_key not in class_perms:
                class_perms[cls_key] = rng.permutation(num_buckets)
                class_cursors[cls_key] = 0
            perm = class_perms[cls_key]
            cursor = class_cursors[cls_key]
            idx_list = list(group_idx)
            for pos, row_idx in enumerate(idx_list):
                b_idx = int(perm[(cursor + pos) % num_buckets])
                bucket_indices[b_idx].append(row_idx)
            class_cursors[cls_key] = (cursor + len(idx_list)) % num_buckets

        for b_idx, idx_list in bucket_indices.items():
            buckets[b_idx].append(
                non_rare_chunk.loc[idx_list],
                label_col=label_col,
                stratify_col=stratify_col,
                fp_cols=fp_cols,
            )

    return all_accumulators
