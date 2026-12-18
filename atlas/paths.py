"""Canonical filesystem paths and backwards-compatible artifact path resolution.

All ATLAS runtime and component artifact loaders resolve directories through
this module rather than brittle ``Path(__file__).parent.parent`` chains.
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parent.parent
PACKAGE_ROOT: Path = Path(__file__).resolve().parent


def get_repo_root() -> Path:
    """Return the repository root containing ``atlas/``, ``data/``, and ``runs/``."""
    return REPO_ROOT


def get_data_dir() -> Path:
    """Return the directory holding raw dataset partitions (CSV/TSV)."""
    override = os.environ.get("ATLAS_DATA_DIR", "").strip()
    if override:
        return Path(override)
    return REPO_ROOT / "data"


def get_runs_dir() -> Path:
    """Return the root directory for persisted audit runs (gitignored)."""
    override = os.environ.get("ATLAS_RUNS_DIR", "").strip()
    if override:
        return Path(override)
    return REPO_ROOT / "runs"


def get_partition_runs_dir() -> Path:
    """Return the directory storing full partition audit runs."""
    return get_runs_dir() / "partition_audits"


def get_dataset_runs_dir() -> Path:
    """Return the directory storing multi-partition dataset audit runs."""
    return get_runs_dir() / "dataset_audits"


def get_staged_batches_dir() -> Path:
    """Return the directory storing streamed staged batches for large datasets."""
    return get_runs_dir() / "staged_batches"


def get_component_runs_dir(subdir_name: str) -> Path:
    """Return the directory storing isolated component or tool debug runs."""
    return get_runs_dir() / "components" / subdir_name


def get_legacy_runs_dir() -> Path:
    """Return the directory storing legacy single-run logs."""
    return get_runs_dir() / "legacy"


def get_batch_reports_dir() -> Path:
    """Return the directory storing Markdown batch reports."""
    return REPO_ROOT / "docs" / "batch_reports"


def resolve_saved_artifact_path(raw_path: str | Path) -> Path:
    """Resolve a persisted artifact path, remapping legacy ``Phase3/logs/`` paths.

    Historical runs saved before the repository reorganization stored absolute
    or relative paths pointing under ``Phase3/logs/...``. When the original
    path no longer exists, this helper checks the corresponding migrated path
    under ``runs/`` transparently.
    """
    text = str(raw_path or "").strip()
    if not text:
        return Path("")
    candidate = Path(text)
    if candidate.exists():
        return candidate

    normalized = text.replace("\\", "/")
    marker = None
    for token in ("Phase3/logs/", "phase3/logs/", "/logs/"):
        idx = normalized.rfind(token)
        if idx != -1:
            marker = normalized[idx + len(token):]
            break
    if marker is None and normalized.startswith("logs/"):
        marker = normalized[len("logs/"):]

    if marker:
        rel = marker.lstrip("/")
        parts = rel.split("/", 1)
        head = parts[0]
        tail = parts[1] if len(parts) > 1 else ""
        if head == "phase3a_runtime_runs":
            remapped = get_partition_runs_dir() / tail if tail else get_partition_runs_dir()
        elif head == "dataset_runtime_runs":
            remapped = get_dataset_runs_dir() / tail if tail else get_dataset_runs_dir()
        elif head == "runs":
            remapped = get_legacy_runs_dir() / tail if tail else get_legacy_runs_dir()
        else:
            remapped = get_component_runs_dir(head) / tail if tail else get_component_runs_dir(head)
        if remapped.exists():
            return remapped

    return candidate
