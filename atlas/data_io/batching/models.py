"""Typed data models for streaming dataset profiling and batch staging."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

BATCH_MANIFEST_VERSION = "1.0"
VALID_STRATEGIES = ("auto", "sequential", "by_class", "stratified")
VALID_OUTPUT_FORMATS = ("csv", "parquet")


@dataclass
class BatchingConfig:
    """Configuration controlling streaming profiling, splitting, and staging."""

    max_rows_per_batch: int = 200_000
    min_rows_to_split: int = 250_000
    chunksize: int = 100_000
    strategy: str = "auto"
    output_format: str = "csv"
    seed: int = 42
    rare_class_min_rows: int = 500
    rare_class_max_ratio: float = 0.005
    normal_pool_cap: int = 50_000
    max_unique_hashes: int = 2_000_000
    max_codebook_categories: int = 10_000
    stratify_column: str | None = None

    def __post_init__(self) -> None:
        self.strategy = str(self.strategy or "auto").strip().lower()
        if self.strategy not in VALID_STRATEGIES:
            raise ValueError(
                f"Invalid batching strategy '{self.strategy}'. "
                f"Expected one of {VALID_STRATEGIES}."
            )
        self.output_format = str(self.output_format or "csv").strip().lower()
        if self.output_format not in VALID_OUTPUT_FORMATS:
            raise ValueError(
                f"Invalid output_format '{self.output_format}'. "
                f"Expected one of {VALID_OUTPUT_FORMATS}."
            )
        self.max_rows_per_batch = max(1, int(self.max_rows_per_batch))
        self.min_rows_to_split = max(1, int(self.min_rows_to_split))
        self.chunksize = max(1, int(self.chunksize))
        self.rare_class_min_rows = max(0, int(self.rare_class_min_rows))
        self.rare_class_max_ratio = max(0.0, float(self.rare_class_max_ratio))
        self.normal_pool_cap = max(1, int(self.normal_pool_cap))
        self.max_unique_hashes = max(1_000, int(self.max_unique_hashes))
        self.max_codebook_categories = max(10, int(self.max_codebook_categories))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> BatchingConfig:
        valid_keys = {f for f in cls.__dataclass_fields__}
        filtered = {k: v for k, v in (payload or {}).items() if k in valid_keys}
        return cls(**filtered)


@dataclass
class ChunkFingerprint:
    """Compact statistical summary of one streamed chunk."""

    chunk_index: int
    row_start: int
    row_end: int
    row_count: int
    label_counts: dict[str, int] = field(default_factory=dict)
    label_transition_rate: float = 0.0
    nan_rate: float = 0.0
    inf_rate: float = 0.0
    numeric_means: dict[str, float] = field(default_factory=dict)
    numeric_stds: dict[str, float] = field(default_factory=dict)
    fingerprint_vector: list[float] = field(default_factory=list)
    intra_chunk_duplicates: int = 0
    drift_from_centroid: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> ChunkFingerprint:
        valid_keys = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in (payload or {}).items() if k in valid_keys})


@dataclass
class GlobalDatasetProfile:
    """Full-dataset profile collected in streaming with zero LLM calls."""

    source_path: str
    file_size_bytes: int
    dataset_hash: str
    total_rows: int
    label_column: str
    stratify_column: str
    label_counts: dict[str, int] = field(default_factory=dict)
    stratify_counts: dict[str, int] = field(default_factory=dict)
    normal_labels: list[str] = field(default_factory=list)
    normal_count: int = 0
    attack_count: int = 0
    inverted_imbalance: bool = False
    rare_classes: list[str] = field(default_factory=list)
    empty_row_count: int = 0
    global_duplicate_rows: int = 0
    intra_chunk_duplicate_rows: int = 0
    cross_chunk_duplicate_rows: int = 0
    duplication_exact: bool = True
    global_constant_columns: list[str] = field(default_factory=list)
    global_nan_inf_rates: dict[str, dict[str, float]] = field(default_factory=dict)
    numeric_columns: list[str] = field(default_factory=list)
    temporal_columns: list[str] = field(default_factory=list)
    min_timestamps: dict[str, str] = field(default_factory=dict)
    label_transition_rate: float = 0.0
    mean_chunk_drift: float = 0.0
    max_chunk_drift: float = 0.0
    recommended_strategy: str = "sequential"
    recommendation_reason: str = ""
    codebooks: dict[str, dict[str, int]] = field(default_factory=dict)
    inverse_codebooks: dict[str, dict[str, str]] = field(default_factory=dict)
    encoded_metadata_columns: dict[str, dict[str, Any]] = field(default_factory=dict)
    chunk_fingerprints: list[ChunkFingerprint] = field(default_factory=list)

    @property
    def global_duplicate_rate(self) -> float:
        return round(float(self.global_duplicate_rows) / float(self.total_rows), 6) if self.total_rows > 0 else 0.0

    @property
    def cross_chunk_duplicate_rate(self) -> float:
        return round(float(self.cross_chunk_duplicate_rows) / float(self.total_rows), 6) if self.total_rows > 0 else 0.0

    def to_compact_summary(self) -> dict[str, Any]:
        """Return a JSON-friendly summary omitting heavy codebooks and chunk arrays."""
        top_nan_inf = sorted(
            (
                (col, stats)
                for col, stats in self.global_nan_inf_rates.items()
                if (stats.get("nan_rate", 0.0) > 0.0 or stats.get("inf_rate", 0.0) > 0.0)
            ),
            key=lambda kv: -(kv[1].get("nan_rate", 0.0) + kv[1].get("inf_rate", 0.0)),
        )[:15]
        return {
            "source_path": self.source_path,
            "file_size_bytes": self.file_size_bytes,
            "dataset_hash": self.dataset_hash,
            "total_rows": self.total_rows,
            "label_column": self.label_column,
            "stratify_column": self.stratify_column,
            "label_counts": dict(self.label_counts),
            "normal_count": self.normal_count,
            "attack_count": self.attack_count,
            "inverted_imbalance": self.inverted_imbalance,
            "rare_classes": list(self.rare_classes),
            "empty_row_count": self.empty_row_count,
            "global_duplicate_rows": self.global_duplicate_rows,
            "global_duplicate_rate": self.global_duplicate_rate,
            "intra_chunk_duplicate_rows": self.intra_chunk_duplicate_rows,
            "cross_chunk_duplicate_rows": self.cross_chunk_duplicate_rows,
            "cross_chunk_duplicate_rate": self.cross_chunk_duplicate_rate,
            "duplication_exact": self.duplication_exact,
            "global_constant_columns": list(self.global_constant_columns),
            "global_constant_columns_count": len(self.global_constant_columns),
            "top_nan_inf_columns": {col: stats for col, stats in top_nan_inf},
            "temporal_columns": list(self.temporal_columns),
            "label_transition_rate": round(self.label_transition_rate, 6),
            "mean_chunk_drift": round(self.mean_chunk_drift, 6),
            "max_chunk_drift": round(self.max_chunk_drift, 6),
            "recommended_strategy": self.recommended_strategy,
            "recommendation_reason": self.recommendation_reason,
            "chunk_count": len(self.chunk_fingerprints),
        }

    def to_codebooks_payload(self) -> dict[str, Any]:
        """Return the frozen global encoding payload persisted for staged batches."""
        return {
            "dataset_hash": self.dataset_hash,
            "codebooks": self.codebooks,
            "inverse_codebooks": self.inverse_codebooks,
            "encoded_metadata_columns": self.encoded_metadata_columns,
            "min_timestamps": self.min_timestamps,
        }

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["chunk_fingerprints"] = [fp.to_dict() for fp in self.chunk_fingerprints]
        return data

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> GlobalDatasetProfile:
        valid_keys = {f for f in cls.__dataclass_fields__}
        filtered = {k: v for k, v in (payload or {}).items() if k in valid_keys}
        fps = filtered.get("chunk_fingerprints")
        if isinstance(fps, list):
            filtered["chunk_fingerprints"] = [
                ChunkFingerprint.from_dict(item) if isinstance(item, dict) else item
                for item in fps
            ]
        return cls(**filtered)


@dataclass
class StagedBatchEntry:
    """Metadata describing a single staged batch file on disk."""

    batch_id: str
    file_path: str
    file_format: str
    strategy: str
    row_count: int
    row_ranges: list[list[int]] = field(default_factory=list)
    label_counts: dict[str, int] = field(default_factory=dict)
    stratify_counts: dict[str, int] = field(default_factory=dict)
    is_monoclass: bool = False
    monoclass_role: str | None = None
    is_rare_spotlight: bool = False
    shared_reference_pool: bool = False
    oversampled_rare_classes: list[str] = field(default_factory=list)
    target_class: str | None = None
    fingerprint_vector: list[float] = field(default_factory=list)
    drift_from_centroid: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> StagedBatchEntry:
        valid_keys = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in (payload or {}).items() if k in valid_keys})


@dataclass
class BatchManifest:
    """Manifest persisted alongside staged batch files."""

    manifest_version: str
    dataset_name: str
    dataset_hash: str
    source_path: str
    staging_dir: str
    resolved_strategy: str
    output_format: str
    codebooks_path: str
    profile_path: str
    config: BatchingConfig
    global_profile_summary: dict[str, Any] = field(default_factory=dict)
    batches: list[StagedBatchEntry] = field(default_factory=list)
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "manifest_version": self.manifest_version,
            "dataset_name": self.dataset_name,
            "dataset_hash": self.dataset_hash,
            "source_path": self.source_path,
            "staging_dir": self.staging_dir,
            "resolved_strategy": self.resolved_strategy,
            "output_format": self.output_format,
            "codebooks_path": self.codebooks_path,
            "profile_path": self.profile_path,
            "config": self.config.to_dict(),
            "global_profile_summary": dict(self.global_profile_summary),
            "batches": [b.to_dict() for b in self.batches],
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> BatchManifest:
        return cls(
            manifest_version=str(payload.get("manifest_version", BATCH_MANIFEST_VERSION)),
            dataset_name=str(payload.get("dataset_name", "")),
            dataset_hash=str(payload.get("dataset_hash", "")),
            source_path=str(payload.get("source_path", "")),
            staging_dir=str(payload.get("staging_dir", "")),
            resolved_strategy=str(payload.get("resolved_strategy", "sequential")),
            output_format=str(payload.get("output_format", "csv")),
            codebooks_path=str(payload.get("codebooks_path", "")),
            profile_path=str(payload.get("profile_path", "")),
            config=BatchingConfig.from_dict(payload.get("config") or {}),
            global_profile_summary=dict(payload.get("global_profile_summary") or {}),
            batches=[
                StagedBatchEntry.from_dict(item)
                for item in (payload.get("batches") or [])
                if isinstance(item, dict)
            ],
            created_at=str(payload.get("created_at", "")),
        )
