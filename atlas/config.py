"""Global configuration for ATLAS."""

from __future__ import annotations

from atlas.paths import get_data_dir, get_legacy_runs_dir, get_repo_root, get_runs_dir

REPO_ROOT = get_repo_root()
MAX_STEPS = 10

# DATA_DIR is the directory containing dataset subdirectories (e.g. cic_ids_2017, UNSW_NB15).
# Discovery is filesystem-based: any .csv/.tsv/.tab file under DATA_DIR is selectable.
DATA_DIR = get_data_dir()
RUNS_DIR = get_runs_dir()
LOG_DIR = get_legacy_runs_dir()
