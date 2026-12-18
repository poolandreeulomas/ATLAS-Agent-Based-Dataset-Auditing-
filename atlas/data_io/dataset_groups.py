"""Curated dataset group definitions and folder-based discovery under `data/`.

Groups multi-partition benchmark datasets (e.g. CICIDS2017's 8 day/attack CSVs
and UNSW-NB15's 2 official splits) so users can launch sequential full-dataset
audits in one click without accidentally pulling in metadata tables or raw
headerless shards.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from atlas.paths import get_data_dir

_TABULAR_SUFFIXES = {".csv", ".tsv", ".tab", ".parquet"}


@dataclass(frozen=True)
class DatasetGroupSpec:
    """Static definition of a curated multi-partition dataset under `data/`."""

    group_id: str
    display_name: str
    description: str
    subdir: str
    dataset_config_name: str | None
    ordered_filenames: tuple[str, ...]
    excluded_filenames: tuple[str, ...] = ()


CURATED_DATASET_SPECS: tuple[DatasetGroupSpec, ...] = (
    DatasetGroupSpec(
        group_id="cicids2017",
        display_name="CICIDS2017",
        description="8 chronological capture partitions (Mon benign through Fri DDoS & PortScan).",
        subdir="cic_ids_2017",
        dataset_config_name="cic_ids_2017",
        ordered_filenames=(
            "Monday-WorkingHours.pcap_ISCX.csv",
            "Tuesday-WorkingHours.pcap_ISCX.csv",
            "Wednesday-workingHours.pcap_ISCX.csv",
            "Thursday-WorkingHours-Morning-WebAttacks.pcap_ISCX.csv",
            "Thursday-WorkingHours-Afternoon-Infilteration.pcap_ISCX.csv",
            "Friday-WorkingHours-Morning.pcap_ISCX.csv",
            "Friday-WorkingHours-Afternoon-DDos.pcap_ISCX.csv",
            "Friday-WorkingHours-Afternoon-PortScan.pcap_ISCX.csv",
        ),
    ),
    DatasetGroupSpec(
        group_id="unsw_nb15",
        display_name="UNSW-NB15 (Official Splits)",
        description="2 official labeled splits (training-set & testing-set); excludes raw headerless shards.",
        subdir="UNSW_NB15",
        dataset_config_name="unsw_nb15",
        ordered_filenames=(
            "UNSW_NB15_training-set.csv",
            "UNSW_NB15_testing-set.csv",
        ),
        excluded_filenames=(
            "UNSW-NB15_1.csv",
            "UNSW-NB15_2.csv",
            "UNSW-NB15_3.csv",
            "UNSW-NB15_4.csv",
            "UNSW-NB15_LIST_EVENTS.csv",
        ),
    ),
    DatasetGroupSpec(
        group_id="examples",
        display_name="Examples (Network Dataset)",
        description="Sample network dataset partitions stored under data/examples/.",
        subdir="examples",
        dataset_config_name=None,
        ordered_filenames=(
            "Network_dataset_10.csv",
            "Network_dataset_11.csv",
            "Network_dataset_12.csv",
            "Network_dataset_13.csv",
        ),
    ),
)


@dataclass
class DatasetGroup:
    """Resolved dataset group ready for sequential execution in CLI or TUI."""

    group_id: str
    display_name: str
    description: str
    dataset_config_name: str | None
    partitions: list[Path] = field(default_factory=list)
    missing_partitions: list[str] = field(default_factory=list)
    total_size_bytes: int = 0
    is_curated: bool = True

    @property
    def partition_count(self) -> int:
        return len(self.partitions)

    @property
    def total_size_mb(self) -> float:
        return self.total_size_bytes / (1024.0 * 1024.0)


def _is_tabular_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in _TABULAR_SUFFIXES


def discover_dataset_groups(data_dir: str | Path | None = None) -> list[DatasetGroup]:
    """Return all curated dataset groups present on disk plus custom subfolders."""
    root = Path(data_dir) if data_dir is not None else get_data_dir()
    groups: list[DatasetGroup] = []
    curated_subdirs: set[str] = set()

    for spec in CURATED_DATASET_SPECS:
        curated_subdirs.add(spec.subdir.lower())
        folder = root / spec.subdir
        if not folder.is_dir():
            continue

        present: list[Path] = []
        missing: list[str] = []
        seen_names: set[str] = set()
        excluded = {name.lower() for name in spec.excluded_filenames}

        for fname in spec.ordered_filenames:
            candidate = folder / fname
            if _is_tabular_file(candidate):
                present.append(candidate.resolve())
                seen_names.add(fname.lower())
            else:
                missing.append(fname)

        # Include any extra tabular files dropped into the curated folder (unless excluded)
        for extra in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if not _is_tabular_file(extra):
                continue
            low = extra.name.lower()
            if low in seen_names or low in excluded:
                continue
            present.append(extra.resolve())

        if present:
            total_bytes = sum(p.stat().st_size for p in present)
            groups.append(
                DatasetGroup(
                    group_id=spec.group_id,
                    display_name=spec.display_name,
                    description=spec.description,
                    dataset_config_name=spec.dataset_config_name,
                    partitions=present,
                    missing_partitions=missing,
                    total_size_bytes=total_bytes,
                    is_curated=True,
                )
            )

    # Auto-discover any custom subfolders containing tabular files
    if root.is_dir():
        for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            if entry.name.lower() in curated_subdirs:
                continue
            files = [p.resolve() for p in sorted(entry.iterdir()) if _is_tabular_file(p)]
            if not files:
                continue
            groups.append(
                DatasetGroup(
                    group_id=f"custom_{entry.name.lower()}",
                    display_name=entry.name,
                    description=f"Custom dataset folder ({len(files)} partition(s) under data/{entry.name}/).",
                    dataset_config_name=None,
                    partitions=files,
                    missing_partitions=[],
                    total_size_bytes=sum(p.stat().st_size for p in files),
                    is_curated=False,
                )
            )

    return groups


def get_dataset_group(group_id: str, data_dir: str | Path | None = None) -> DatasetGroup | None:
    """Look up a dataset group by its `group_id` (case-insensitive)."""
    target = str(group_id or "").strip().lower()
    for group in discover_dataset_groups(data_dir=data_dir):
        if group.group_id.lower() == target:
            return group
    return None
