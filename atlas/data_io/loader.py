"""Dataset loading and cleaning helpers for MVP.

Loads CSV/TSV files, validates label column, removes ignored columns,
and returns a cleaned dataframe with valid numeric features.
"""

import importlib.util
import json
from pathlib import Path
from typing import Any

import pandas as pd

from atlas.data_io.dataset_config import DatasetConfig
from atlas.data_io.validation import DatasetValidationError, validate_label_column


def _is_temporal_column(col_name: str, series: pd.Series) -> pd.Series | None:
    """Attempt to parse temporal columns into datetime; return Series if >=80% parse."""
    lowered = col_name.lower()
    hints = ("time", "timestamp", "date")
    if not any(hint in lowered for hint in hints):
        return None
    non_null = series.dropna()
    if non_null.empty:
        return None
    try:
        parsed = pd.to_datetime(series, errors="coerce", format="mixed")
    except TypeError:
        parsed = pd.to_datetime(series, errors="coerce")
    valid_ratio = float(parsed.notna().sum()) / float(len(non_null))
    if valid_ratio >= 0.8:
        return parsed
    return None


def is_parquet_available() -> bool:
    """Return True when the optional `pyarrow` dependency is installed."""
    return importlib.util.find_spec("pyarrow") is not None


def read_tabular_file(
    file_path: str | Path,
    *,
    delimiter: str | None = None,
    nrows: int | None = None,
    low_memory: bool = True,
) -> pd.DataFrame:
    """Read a CSV/TSV/Parquet file into a DataFrame."""
    path = Path(file_path)
    if path.suffix.lower() == ".parquet":
        if not is_parquet_available():
            raise ImportError(
                "Reading Parquet files requires the optional 'pyarrow' package. "
                "Install it with: pip install pyarrow"
            )
        if nrows is not None:
            import pyarrow.parquet as pq

            pf = pq.ParquetFile(path)
            frames: list[pd.DataFrame] = []
            remaining = int(nrows)
            for batch in pf.iter_batches(batch_size=max(1, min(remaining, 100_000))):
                df_part = batch.to_pandas()
                if len(df_part) >= remaining:
                    frames.append(df_part.iloc[:remaining])
                    break
                frames.append(df_part)
                remaining -= len(df_part)
            return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        return pd.read_parquet(path)

    sep = _resolve_delimiter(path, delimiter)
    return pd.read_csv(path, sep=sep, nrows=nrows, low_memory=low_memory)


def load_global_codebooks(
    codebooks_path: str | Path | None,
) -> tuple[dict[str, dict[str, int]], dict[str, str]]:
    """Load frozen global categorical codebooks and min_timestamps if configured."""
    if not codebooks_path:
        return {}, {}
    path = Path(codebooks_path)
    if not path.is_file():
        return {}, {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    raw_cb = payload.get("codebooks") or {}
    codebooks: dict[str, dict[str, int]] = {
        str(col): {str(k): int(v) for k, v in mapping.items()}
        for col, mapping in raw_cb.items()
        if isinstance(mapping, dict)
    }
    raw_ts = payload.get("min_timestamps") or {}
    min_timestamps: dict[str, str] = {
        str(col): str(val) for col, val in raw_ts.items() if val
    }
    return codebooks, min_timestamps


def _encode_non_numeric_columns(
    df: pd.DataFrame,
    config: DatasetConfig,
    *,
    precomputed_codebooks: dict[str, dict[str, int]] | None = None,
    precomputed_min_timestamps: dict[str, str] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Encode non-numeric feature columns (timestamps, IPs, categoricals) deterministically.

    Preserves bijective frequency-ordered rank codes so cardinality, duplication,
    and distribution tools remain exact without collisions.
    """
    encoded_df = df.copy()
    ignored = set(config.ignored_columns)
    codebooks: dict[str, dict[str, int]] = {}
    inverse_codebooks: dict[str, dict[str, str]] = {}
    encoding_meta: dict[str, dict[str, Any]] = {}

    non_numeric_cols = [
        col
        for col in encoded_df.select_dtypes(exclude="number").columns.tolist()
        if col != config.label_column and col not in ignored
    ]

    for col in non_numeric_cols:
        series = encoded_df[col]
        if pd.api.types.is_bool_dtype(series):
            encoded_df[col] = series.astype(int)
            encoding_meta[col] = {"encoding": "boolean_int"}
            continue

        parsed_dt = _is_temporal_column(str(col), series)
        if parsed_dt is not None:
            pre_ts = (precomputed_min_timestamps or {}).get(str(col))
            min_ts = pd.to_datetime(pre_ts) if pre_ts else parsed_dt.min()
            encoded_df[col] = (parsed_dt - min_ts).dt.total_seconds()
            encoding_meta[col] = {
                "encoding": "relative_epoch_seconds",
                "min_timestamp": str(min_ts),
                "global_reference": bool(pre_ts),
            }
            continue

        normalized = series.fillna("__MISSING__").astype(str).str.strip()
        counts = normalized.value_counts(dropna=False)
        pre_map = (precomputed_codebooks or {}).get(str(col))
        if pre_map:
            mapping = dict(pre_map)
            next_code = (max(mapping.values()) + 1) if mapping else 0
            unseen = sorted(
                (str(cat) for cat in counts.index.tolist() if str(cat) not in mapping),
                key=lambda cat: (-int(counts[cat]), cat),
            )
            for cat in unseen:
                mapping[cat] = next_code
                next_code += 1
        else:
            ordered_categories = sorted(
                counts.index.tolist(),
                key=lambda cat: (-int(counts[cat]), str(cat)),
            )
            mapping = {cat: idx for idx, cat in enumerate(ordered_categories)}
        encoded_df[col] = normalized.map(mapping).astype("int64")
        sorted_items = sorted(mapping.items(), key=lambda kv: kv[1])
        codebooks[str(col)] = {str(k): int(v) for k, v in sorted_items[:50]}
        inverse_codebooks[str(col)] = {str(int(v)): str(k) for k, v in sorted_items[:50]}
        encoding_meta[str(col)] = {
            "encoding": "frequency_rank_int",
            "unique_categories": len(mapping),
            "global_codebook": bool(pre_map),
        }

    return encoded_df, {
        "categorical_codebooks": codebooks,
        "categorical_inverse_codebooks": inverse_codebooks,
        "encoded_metadata_columns": encoding_meta,
    }


def _resolve_delimiter(file_path: str | Path, configured_delimiter: str | None) -> str:
    """Resolve delimiter from config or file extension."""
    if configured_delimiter:
        return configured_delimiter

    suffix = Path(file_path).suffix.lower()
    if suffix in {".tsv", ".tab"}:
        return "\t"
    return ","


def _build_clean_columns(df: pd.DataFrame, config: DatasetConfig) -> list[str]:
    """Build the list of columns to keep in the cleaned dataframe."""
    if config.label_column in config.ignored_columns:
        raise DatasetValidationError(
            "Configuration error: label column cannot be in ignored_columns."
        )

    numeric_columns = df.select_dtypes(include="number").columns.tolist()
    valid_numeric_features = [
        col
        for col in numeric_columns
        if col != config.label_column and col not in config.ignored_columns
    ]

    if config.non_numeric_policy == "drop":
        keep_columns = [config.label_column] + valid_numeric_features
    elif config.non_numeric_policy in {"keep", "encode_metadata"}:
        keep_columns = [
            col for col in df.columns if col not in set(config.ignored_columns)
        ]
    else:
        raise DatasetValidationError(
            "Configuration error: non_numeric_policy must be 'drop', 'keep', or 'encode_metadata'."
        )

    return keep_columns


def _normalize_columns(df: pd.DataFrame, config: DatasetConfig) -> pd.DataFrame:
    """Normalize dataframe column names according to config policy."""
    if not config.strip_column_names:
        return df

    normalized_df = df.copy()
    normalized_df.columns = [
        col.strip() if isinstance(col, str) else col for col in normalized_df.columns
    ]
    return normalized_df


def load_dataset(file_path: str | Path, config: DatasetConfig) -> tuple[pd.DataFrame, list[str]]:
    """Load dataset and return (cleaned_dataframe, valid_numeric_features).

    Steps:
    1. Read CSV/TSV according to delimiter rules.
    2. Validate label column.
    3. Remove ignored columns.
    4. Return cleaned dataframe and numeric feature names.
    """
    delimiter = _resolve_delimiter(file_path, config.delimiter)
    df = read_tabular_file(file_path, delimiter=delimiter)

    df = _normalize_columns(df, config)

    effective_label_column = (
        config.label_column.strip() if config.strip_column_names else config.label_column
    )
    effective_ignored_columns = [
        col.strip() if config.strip_column_names else col
        for col in config.ignored_columns
    ]

    effective_aux_columns = [
        col.strip() if config.strip_column_names else col
        for col in config.auxiliary_stratification_columns
    ]

    effective_config = DatasetConfig(
        dataset_name=config.dataset_name,
        label_column=effective_label_column,
        normal_labels=config.normal_labels,
        attack_labels=config.attack_labels,
        attack_label_mode=config.attack_label_mode,
        ignored_columns=effective_ignored_columns,
        auxiliary_stratification_columns=effective_aux_columns,
        non_numeric_policy=config.non_numeric_policy,
        strip_column_names=config.strip_column_names,
        delimiter=config.delimiter,
        global_codebooks_path=config.global_codebooks_path,
    )

    validate_label_column(df.columns.tolist(), effective_config.label_column)

    auxiliary_columns: dict[str, Any] = {}
    for aux_col in effective_aux_columns:
        if aux_col in df.columns and aux_col != effective_config.label_column:
            auxiliary_columns[aux_col] = (
                df[aux_col].fillna("__MISSING__").astype(str).str.strip().to_numpy()
            )

    keep_columns = _build_clean_columns(df, effective_config)
    cleaned_df = df[keep_columns].copy()
    if auxiliary_columns:
        cleaned_df.attrs["auxiliary_columns"] = auxiliary_columns

    if effective_config.non_numeric_policy == "encode_metadata":
        pre_cb, pre_ts = load_global_codebooks(effective_config.global_codebooks_path)
        cleaned_df, meta_info = _encode_non_numeric_columns(
            cleaned_df,
            effective_config,
            precomputed_codebooks=pre_cb or None,
            precomputed_min_timestamps=pre_ts or None,
        )
        cleaned_df.attrs["categorical_codebooks"] = meta_info["categorical_codebooks"]
        cleaned_df.attrs["categorical_inverse_codebooks"] = meta_info["categorical_inverse_codebooks"]
        cleaned_df.attrs["encoded_metadata_columns"] = meta_info["encoded_metadata_columns"]

    if effective_config.label_column != config.label_column:
        cleaned_df = cleaned_df.rename(
            columns={effective_config.label_column: config.label_column}
        )

    valid_numeric_features = [
        col
        for col in cleaned_df.select_dtypes(include="number").columns.tolist()
        if col != config.label_column
    ]

    return cleaned_df, valid_numeric_features
