"""Load compact domain context for dataset partitions.

Dataset-specific context text files are stored in subdirectories named after
the dataset's config name (e.g. cicids2017/).
"""

from __future__ import annotations

from pathlib import Path
import re

from atlas.data_io.dataset_config import DatasetConfig, get_default_dataset_config

_CONTEXT_DIR = Path(__file__).resolve().parent / "partition_contexts"
_SECTION_SPLIT_RE = re.compile(r"\n\s*\n+")
_TOKEN_SPLIT_RE = re.compile(r"[^a-z0-9]+")
_DATASET_DIR_ALIASES: dict[str, str] = {
    "cic_ids_2017": "cicids2017",
    "cicids2017": "cicids2017",
    "unsw_nb15": "unsw_nb15",
}
_TOKEN_PRIORITY: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ddos", ("ddos", "dos", "wednesday")),
    ("portscan", ("portscan",)),
    ("web", ("webattacks", "webattack", "xss", "sqli")),
    ("infiltration", ("infiltration", "infilteration")),
    ("bruteforce", ("ftp", "ssh", "bruteforce")),
    ("benign", ("monday", "benign")),
    ("unsw_benchmark", ("unsw", "nb15")),
)


def _context_dir_for_dataset(dataset_config: DatasetConfig) -> Path:
    """Resolve the context directory for a dataset config, normalizing aliases."""
    normalized_name = _DATASET_DIR_ALIASES.get(
        str(dataset_config.dataset_name or "").strip().lower(),
        str(dataset_config.dataset_name or "").strip(),
    )
    candidate = _CONTEXT_DIR / normalized_name
    if candidate.is_dir():
        return candidate
    fallback = _CONTEXT_DIR / "cicids2017"
    if fallback.is_dir():
        return fallback
    return candidate


def _read_context_file(name: str, dataset_config: DatasetConfig | None = None) -> str:
    cfg = dataset_config or get_default_dataset_config()
    path = _context_dir_for_dataset(cfg) / f"{name}.txt"
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


def _resolve_phenomenon(text: str) -> str | None:
    """Infer partition phenomenon from text using token matching."""
    tokens = _TOKEN_SPLIT_RE.split(text.lower())
    for phenomenon, keywords in _TOKEN_PRIORITY:
        if any(kw in tokens for kw in keywords):
            return phenomenon
    return None


def resolve_partition_phenomenon(partition_name: str) -> str | None:
    """Map a partition name to a phenomenon identifier."""
    return _resolve_phenomenon(partition_name)


def get_partition_context(
    partition_name: str,
    dataset_config: DatasetConfig | None = None,
) -> str:
    """Return partition context text for the given partition name."""
    cfg = dataset_config or get_default_dataset_config()
    phenomenon = resolve_partition_phenomenon(partition_name)
    if not phenomenon:
        if str(cfg.dataset_name or "").strip().lower() == "unsw_nb15":
            unsw_ctx = _read_context_file("unsw_benchmark", cfg)
            if unsw_ctx:
                return unsw_ctx
        return _read_context_file("generic_network_traffic", cfg)

    scenario = _read_context_file(phenomenon, cfg)
    if scenario:
        return scenario

    global_context = _read_context_file("global", cfg)
    if global_context:
        return global_context

    return _read_context_file("generic_network_traffic", cfg)


def get_global_partition_context(
    dataset_config: DatasetConfig | None = None,
) -> str:
    """Return the global context text for the configured dataset."""
    cfg = dataset_config or get_default_dataset_config()
    return _read_context_file("global", cfg)


def get_partition_context_sections(
    partition_name: str,
    dataset_config: DatasetConfig | None = None,
) -> tuple[str, str, str]:
    """Split the partition context text into (phenomenon, expected_structure, evaluation_lens)."""
    phenomenon_name = resolve_partition_phenomenon(partition_name)
    if not phenomenon_name:
        return ("", "", "")

    text = _read_context_file(phenomenon_name, dataset_config)
    if not text:
        return ("", "", "")

    sections = _SECTION_SPLIT_RE.split(text)
    while len(sections) < 3:
        sections.append("")
    return tuple(sections[:3])
