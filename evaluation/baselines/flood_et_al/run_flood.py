"""Thin, reproducible runner for Flood et al. (EuroS&P 2024) CSV-only heuristics (E3a).

Keeps `upstream/` 100% verbatim and loads each CSV once (instead of reloading per
class/test as in the upstream shell scripts). Uses a headless matplotlib backend
(`Agg`) so `KElbowVisualizer` inside `CosineTest` never opens GUI windows.

Default behavior matches upstream `data_manip.readFile()` (including `drop_duplicates()`
on load and `dst_port` integer coercion when `dst_port` is configured). When `dst_port`
is `null` (e.g., D01 `UNSW_NB15_training-set.csv`), `PortTest` is skipped and logged as
`not_applicable`.

Recommended invocation (using the dedicated Python 3.11 venv):
    evaluation/baselines/flood_et_al/.venv/Scripts/python.exe \\
        evaluation/baselines/flood_et_al/run_flood.py \\
        --dataset-id D01 \\
        --csv data/UNSW_NB15/UNSW_NB15_training-set.csv \\
        --metadata evaluation/baselines/flood_et_al/metadata_adapted/d01_unsw_nb15_train.json
"""

from __future__ import annotations

import argparse
import glob
import importlib.metadata
import json
import math
import os
import random
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
UPSTREAM_SRC = HERE / "upstream" / "src"
DEFAULT_TESTS = [
    "CosineTest",
    "PortTest",
    "SingleFeatureEfficacyTest",
    "NearestNeighboursTest",
]
UPSTREAM_COMMIT = "88f3278a30ff3be33a49d072e53463ba2f800a09"


def _to_jsonable(obj: Any) -> Any:
    """Recursively convert numpy scalars/arrays and non-finite floats for JSON."""
    import numpy as np

    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [_to_jsonable(v) for v in obj.tolist()]
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        val = float(obj)
        return val if math.isfinite(val) else None
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    return obj


def _pkg_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "not_installed"


def _load_single_csv(
    csv_path: Path,
    metadata: dict[str, Any],
    *,
    deduplicate: bool,
) -> tuple[Any, dict[str, Any]]:
    import pandas as pd

    label_field = metadata["label_field"]
    port_field = metadata.get("dst_port")

    df = pd.read_csv(csv_path, low_memory=False)
    rows_raw = int(len(df))
    if label_field not in df.columns:
        raise KeyError(f"label_field {label_field!r} not found in {csv_path.name}")

    df[label_field] = df[label_field].astype(str).str.strip()
    class_counts_raw = {str(k): int(v) for k, v in df[label_field].value_counts().items()}

    rows_dropped_port = 0
    if port_field:
        if port_field not in df.columns:
            raise KeyError(f"dst_port {port_field!r} not found in {csv_path.name}")
        before = len(df)
        df[port_field] = pd.to_numeric(df[port_field], errors="coerce")
        df = df.dropna(subset=[port_field])
        df[port_field] = df[port_field].astype(int)
        rows_dropped_port = int(before - len(df))

    rows_dropped_dup = 0
    if deduplicate:
        before = len(df)
        df = df.drop_duplicates()
        rows_dropped_dup = int(before - len(df))

    stats = {
        "rows_raw": rows_raw,
        "rows_dropped_invalid_dst_port": rows_dropped_port,
        "rows_dropped_exact_duplicates": rows_dropped_dup,
        "rows_after_load": int(len(df)),
        "num_columns": int(df.shape[1]),
        "class_counts_raw": class_counts_raw,
    }
    return df, stats


def _load_dataset(
    csv_path: Path,
    is_folder: bool,
    metadata: dict[str, Any],
    *,
    deduplicate: bool,
) -> tuple[Any, dict[str, Any]]:
    import pandas as pd

    if not is_folder:
        return _load_single_csv(csv_path, metadata, deduplicate=deduplicate)

    files = sorted(glob.glob(os.path.join(str(csv_path), "*.csv")))
    if not files:
        raise FileNotFoundError(f"No CSV files found in folder: {csv_path}")

    dfs = []
    per_file = []
    for f in files:
        print(f"[*] Loading {f}")
        df_i, st_i = _load_single_csv(Path(f), metadata, deduplicate=deduplicate)
        dfs.append(df_i)
        per_file.append({"file": Path(f).name, **{k: v for k, v in st_i.items() if k != "class_counts_raw"}})

    combined = pd.concat(dfs, ignore_index=True)
    stats = {
        "rows_raw": sum(x["rows_raw"] for x in per_file),
        "rows_dropped_invalid_dst_port": sum(x["rows_dropped_invalid_dst_port"] for x in per_file),
        "rows_dropped_exact_duplicates": sum(x["rows_dropped_exact_duplicates"] for x in per_file),
        "rows_after_load": int(len(combined)),
        "num_columns": int(combined.shape[1]),
        "files": per_file,
    }
    return combined, stats


def _resolve_targets(df: Any, metadata: dict[str, Any], requested: list[str] | None) -> list[str]:
    label_field = metadata["label_field"]
    benign_label = metadata.get("benign_label")
    counts = df[label_field].value_counts()
    available = {str(k): int(v) for k, v in counts.items()}

    if requested:
        missing = [t for t in requested if t not in available]
        if missing:
            raise ValueError(
                f"Requested target(s) not found in dataset: {missing}. "
                f"Available labels: {list(available.keys())}"
            )
        return requested

    return [lbl for lbl in available.keys() if lbl != benign_label]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Flood et al. (2024) CSV-only heuristics.")
    parser.add_argument("--dataset-id", required=True, help="Dataset ID (e.g., D01, D02)")
    parser.add_argument("--csv", required=True, type=Path, help="Path to CSV file (or folder with --folder)")
    parser.add_argument("--folder", action="store_true", help="Treat --csv as a folder of CSV files")
    parser.add_argument("--metadata", required=True, type=Path, help="Path to metadata JSON file")
    parser.add_argument(
        "--results",
        type=Path,
        default=None,
        help="Output directory (default: evaluation/outputs/baselines/flood_et_al/<dataset-id>)",
    )
    parser.add_argument(
        "--tests",
        nargs="+",
        default=DEFAULT_TESTS,
        help=f"Upstream test class names to run (default: {' '.join(DEFAULT_TESTS)})",
    )
    parser.add_argument(
        "--targets",
        nargs="+",
        default=None,
        help="Optional subset of attack labels to run (default: all non-benign labels)",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed for upstream sampling (default: 42)")
    parser.add_argument(
        "--no-dedup",
        action="store_true",
        help="Skip upstream's unconditional df.drop_duplicates() on load (non-default adaptation)",
    )
    args = parser.parse_args()

    if not UPSTREAM_SRC.is_dir():
        print(
            f"ERROR: upstream source not found at {UPSTREAM_SRC}. "
            "Run fetch_upstream.py first.",
            file=sys.stderr,
        )
        return 1

    # Ensure headless rendering before importing upstream modules (yellowbrick/seaborn/pyplot)
    import matplotlib

    matplotlib.use("Agg")
    import numpy as np

    random.seed(args.seed)
    np.random.seed(args.seed)

    sys.path.insert(0, str(UPSTREAM_SRC))
    import tests as upstream_tests  # type: ignore[import-not-found]

    metadata_raw = json.loads(args.metadata.read_text(encoding="utf-8"))
    metadata = {k: v for k, v in metadata_raw.items() if not k.startswith("_")}

    deduplicate = not args.no_dedup
    t_load = time.perf_counter()
    print(f"[*] Loading {args.csv} (deduplicate={deduplicate})...")
    df, load_stats = _load_dataset(args.csv, args.folder, metadata, deduplicate=deduplicate)
    load_s = round(time.perf_counter() - t_load, 3)

    label_field = metadata["label_field"]
    class_counts_post = {str(k): int(v) for k, v in df[label_field].value_counts().items()}
    load_stats["class_counts_post_load"] = class_counts_post
    load_stats["load_duration_s"] = load_s
    print(
        f"[*] Loaded {load_stats['rows_raw']:,} raw -> {load_stats['rows_after_load']:,} rows "
        f"(dropped {load_stats['rows_dropped_exact_duplicates']:,} exact dups, "
        f"{load_stats['rows_dropped_invalid_dst_port']:,} invalid dst_port) in {load_s:.2f}s"
    )

    targets = _resolve_targets(df, metadata, args.targets)
    print(f"[*] Targets ({len(targets)}): {targets}")
    print(f"[*] Tests ({len(args.tests)}): {args.tests}")

    # Validate requested test classes exist in upstream
    test_classes: dict[str, Any] = {}
    for tname in args.tests:
        cls = getattr(upstream_tests, tname, None)
        if cls is None:
            raise ValueError(f"Unknown upstream test class: {tname!r}")
        test_classes[tname] = cls

    has_dst_port = bool(metadata.get("dst_port"))
    results: dict[str, dict[str, Any]] = {}
    t_total = time.perf_counter()

    for target in targets:
        n_target = class_counts_post.get(target, 0)
        print(f"\n=== Target: {target!r} (n={n_target:,} post-load) ===")
        results[target] = {}
        for tname in args.tests:
            if tname == "PortTest" and not has_dst_port:
                print(f"  [-] {tname}: not_applicable (dst_port is null)")
                results[target][tname] = {
                    "status": "not_applicable",
                    "reason": "dst_port is null in metadata",
                    "duration_s": 0.0,
                    "output": None,
                }
                continue

            # Reset RNG per (target, test) so ordering of tests does not shift sampling
            random.seed(args.seed)
            np.random.seed(args.seed)

            t0 = time.perf_counter()
            print(f"  [*] Running {tname}...")
            try:
                out = test_classes[tname]().pipeline(df, metadata, target)
                dt = round(time.perf_counter() - t0, 3)
                status = "empty" if out in (None, {}) else "ok"
                print(f"  [+] {tname}: {status} ({dt:.2f}s)")
                results[target][tname] = {
                    "status": status,
                    "duration_s": dt,
                    "output": _to_jsonable(out),
                }
            except Exception as exc:
                dt = round(time.perf_counter() - t0, 3)
                print(f"  [!] {tname}: ERROR ({dt:.2f}s): {exc}", file=sys.stderr)
                results[target][tname] = {
                    "status": "error",
                    "duration_s": dt,
                    "error": repr(exc),
                    "traceback": traceback.format_exc(),
                    "output": None,
                }

    total_s = round(time.perf_counter() - t_total, 3)

    if args.results is None:
        eval_root = HERE.parent.parent
        out_dir = eval_root / "outputs" / "baselines" / "flood_et_al" / args.dataset_id
    else:
        out_dir = args.results
    out_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    payload = {
        "schema_version": "1.0",
        "baseline": "flood_et_al_2024",
        "upstream_repo": "https://github.com/DataBadSmells/DataBadSmells",
        "upstream_commit": UPSTREAM_COMMIT,
        "dataset_id": args.dataset_id,
        "csv_path": str(args.csv.resolve()),
        "is_folder": args.folder,
        "metadata_path": str(args.metadata.resolve()),
        "metadata": _to_jsonable(metadata),
        "seed": args.seed,
        "deduplicate_on_load": deduplicate,
        "tests_requested": args.tests,
        "targets_run": targets,
        "started_at_utc": ts,
        "total_test_duration_s": total_s,
        "environment": {
            "python": sys.version,
            "executable": sys.executable,
            "packages": {
                pkg: _pkg_version(pkg)
                for pkg in [
                    "numpy",
                    "pandas",
                    "scipy",
                    "scikit-learn",
                    "matplotlib",
                    "seaborn",
                    "yellowbrick",
                ]
            },
        },
        "load_stats": _to_jsonable(load_stats),
        "results": results,
    }

    out_file = out_dir / f"flood_{args.dataset_id}_{ts}.json"
    latest_file = out_dir / "latest.json"
    serialized = json.dumps(payload, indent=2) + "\n"
    out_file.write_text(serialized, encoding="utf-8")
    latest_file.write_text(serialized, encoding="utf-8")

    print(f"\nDone in {total_s:.2f}s. Saved results to:\n  {out_file}\n  {latest_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
