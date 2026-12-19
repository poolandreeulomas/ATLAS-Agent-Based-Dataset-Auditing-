"""Shared launcher utilities for ATLAS ablation & progressive-mode runners (E2).

All scripts in `evaluation/ablations/` are thin, zero-drift wrappers around the
authoritative `atlas.runtime.partition.orchestrator.run_phase3a_batch()` so every
ablation executes the exact same runtime code as full ATLAS.

Shared hyperparameters are loaded from a single frozen JSON file
(`evaluation/configs/ablation_common.json` by default, or `--run-config <path>`)
so changing `.env` between runs cannot silently alter any variant. Explicit CLI
flags override individual config values and are logged under `cli_overrides` in
`eval_manifest.json` for full auditability.

Supports `--dry-run` to validate dataset config, resolved kwargs, git commit,
checksums, and output manifest without making any LLM API calls.
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
EVAL_ROOT = HERE.parent
REPO_ROOT = EVAL_ROOT.parent
DEFAULT_RUN_CONFIG_PATH = EVAL_ROOT / "configs" / "ablation_common.json"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from atlas.batch import build_phase3a_llm_callables
from atlas.components.worker.contracts import DEFAULT_MAX_WORKER_STEPS
from atlas.data_io.dataset_config import (
    DatasetConfig,
    get_dataset_config,
    infer_dataset_config,
    resolve_dataset_config,
    serialize_dataset_config,
)
from atlas.runtime.partition.context_builder import DEFAULT_SELECTION_BUDGET
from atlas.runtime.partition.orchestrator import run_phase3a_batch

SHARED_CONFIG_KEYS = (
    "model",
    "temperature",
    "selection_budget",
    "max_worker_steps",
    "max_worker_retries",
    "max_tasks_per_hypothesis",
    "allow_critic_early_stop",
    "disable_neighborhood",
    "planning_model",
    "worker_model",
    "synthesis_model",
)


def _git_commit() -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip()
    except Exception:
        return None


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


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


def _load_shared_run_config(path: Path | None) -> tuple[dict[str, Any], Path | None, str | None]:
    if path is None:
        return {}, None, None
    resolved = path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Shared run config not found: {resolved}")
    raw = json.loads(resolved.read_text(encoding="utf-8"))
    cleaned = {k: v for k, v in raw.items() if not k.startswith("_") and k != "schema_version"}
    unknown = sorted(set(cleaned.keys()) - set(SHARED_CONFIG_KEYS))
    if unknown:
        raise ValueError(f"Unknown keys in shared run config {resolved}: {unknown}")
    return cleaned, resolved, _file_sha256(resolved)


def _resolve_shared_settings(
    args: argparse.Namespace,
    shared_cfg: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Merge frozen shared config with explicit CLI overrides (CLI wins when provided)."""
    fallback_defaults: dict[str, Any] = {
        "model": os.environ.get("OPENAI_MODEL", "gpt-4.1-mini"),
        "temperature": 0.0,
        "selection_budget": DEFAULT_SELECTION_BUDGET,
        "max_worker_steps": DEFAULT_MAX_WORKER_STEPS,
        "max_worker_retries": 1,
        "max_tasks_per_hypothesis": 4,
        "allow_critic_early_stop": False,
        "disable_neighborhood": False,
        "planning_model": None,
        "worker_model": None,
        "synthesis_model": None,
    }
    resolved: dict[str, Any] = {}
    cli_overrides: dict[str, Any] = {}
    for key in SHARED_CONFIG_KEYS:
        cli_val = getattr(args, key)
        if cli_val is not None:
            resolved[key] = cli_val
            if key in shared_cfg and shared_cfg[key] != cli_val:
                cli_overrides[key] = {"config": shared_cfg[key], "cli": cli_val}
            elif key not in shared_cfg:
                cli_overrides[key] = {"config": None, "cli": cli_val}
        elif key in shared_cfg:
            resolved[key] = shared_cfg[key]
        else:
            resolved[key] = fallback_defaults[key]
    return resolved, cli_overrides


def _parse_component_models(settings: dict[str, Any]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    if settings.get("planning_model"):
        for k in ("investigation_analysis", "hypothesis_ranking", "planner", "router"):
            mapping[k] = str(settings["planning_model"])
    if settings.get("worker_model"):
        mapping["worker"] = str(settings["worker_model"])
    if settings.get("synthesis_model"):
        for k in ("aggregation", "state_manager", "critic", "final_batch_report", "round_report"):
            mapping[k] = str(settings["synthesis_model"])
    return mapping


def _build_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--dataset-id", required=True, help="Dataset ID (e.g., D01, D02, D04)")
    parser.add_argument("--csv", required=True, type=Path, help="Path to dataset CSV file")
    parser.add_argument("--config-name", default=None, help="Built-in DatasetConfig name (e.g., unsw_nb15, cic_ids_2017)")
    parser.add_argument("--dataset-config", type=Path, default=None, help="Optional JSON file for custom DatasetConfig (e.g., L0 config)")
    parser.add_argument(
        "--run-config",
        type=Path,
        default=DEFAULT_RUN_CONFIG_PATH if DEFAULT_RUN_CONFIG_PATH.is_file() else None,
        help=f"Frozen shared run config JSON (default: {DEFAULT_RUN_CONFIG_PATH.name})",
    )
    parser.add_argument("--no-run-config", action="store_true", help="Ignore default ablation_common.json and use env/CLI defaults")
    parser.add_argument("--model", default=None, help="Override default LLM model from run-config")
    parser.add_argument("--temperature", type=float, default=None, help="Override LLM temperature from run-config")
    parser.add_argument("--seed-label", default="s1", help="Replicate identifier for batch_id & manifest (e.g., s1, s2, s3)")
    parser.add_argument("--representation", choices=["L0", "L1"], default="L1", help="Semantic representation tag for manifest")
    parser.add_argument("--selection-budget", type=int, default=None, help="Override hypotheses selected per round")
    parser.add_argument("--max-worker-steps", type=int, default=None, help="Override max ReAct steps per worker")
    parser.add_argument("--max-worker-retries", type=int, default=None, help="Override max retries per worker")
    parser.add_argument("--max-tasks-per-hypothesis", type=int, default=None, help="Override max tasks per hypothesis")
    parser.add_argument("--planning-model", default=None, help="Override model for planning/cognitive components")
    parser.add_argument("--worker-model", default=None, help="Override model for worker agents")
    parser.add_argument("--synthesis-model", default=None, help="Override model for aggregation/state/critic/report")
    parser.add_argument("--disable-neighborhood", action="store_true", default=None, help="Disable neighborhood_consistency_analysis tool")
    parser.add_argument("--allow-critic-early-stop", action="store_true", default=None, help="Allow critic to trigger early stop")
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=None,
        help="Optional ATLAS runtime log_dir (default: evaluation/outputs/ablations/<variant>/<dataset-id>/<seed-label>)",
    )
    parser.add_argument("--batch-id", default=None, help="Optional explicit batch_id")
    parser.add_argument("--dry-run", action="store_true", help="Validate config and write manifest without calling any LLM")
    return parser


def run_ablation_variant(
    *,
    variant_id: str,
    variant_label: str,
    description: str,
    execution_mode: str,
    max_rounds: int,
    enable_critic: bool,
    max_concurrent_workers: int | None = None,
    max_concurrent_hypotheses: int | None = None,
) -> int:
    parser = _build_parser(description)
    args = parser.parse_args()

    csv_path = args.csv.resolve()
    if not csv_path.is_file():
        print(f"ERROR: CSV file not found: {csv_path}", file=sys.stderr)
        return 1

    run_cfg_path = None if args.no_run_config else args.run_config
    shared_cfg, resolved_run_cfg_path, run_cfg_sha256 = _load_shared_run_config(run_cfg_path)
    settings, cli_overrides = _resolve_shared_settings(args, shared_cfg)

    dataset_cfg = _resolve_config(args)
    component_models = _parse_component_models(settings)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    batch_id = args.batch_id or f"eval_{variant_id}_{args.dataset_id}_{args.representation}_{args.seed_label}_{ts}"
    out_dir = (
        args.log_dir.resolve()
        if args.log_dir
        else EVAL_ROOT / "outputs" / "ablations" / variant_id / args.dataset_id / args.seed_label
    )

    runtime_kwargs: dict[str, Any] = {
        "batch_id": batch_id,
        "dataset_config": dataset_cfg,
        "model_name": str(settings["model"]),
        "temperature": float(settings["temperature"]),
        "max_rounds": max_rounds,
        "selection_budget": int(settings["selection_budget"]),
        "max_worker_steps": int(settings["max_worker_steps"]),
        "max_worker_retries": int(settings["max_worker_retries"]),
        "max_tasks_per_hypothesis": int(settings["max_tasks_per_hypothesis"]),
        "max_concurrent_workers": max_concurrent_workers,
        "max_concurrent_hypotheses": max_concurrent_hypotheses,
        "execution_mode": execution_mode,
        "enable_critic": enable_critic,
        "allow_critic_early_stop": bool(settings["allow_critic_early_stop"]),
        "log_dir": out_dir / "runtime_logs",
        "caller_mode": "eval_ablation",
        "component_model_names": component_models or None,
    }

    # Verify every kwarg matches the live signature of run_phase3a_batch()
    valid_params = set(inspect.signature(run_phase3a_batch).parameters.keys())
    unknown = sorted(set(runtime_kwargs.keys()) - valid_params)
    if unknown:
        raise RuntimeError(f"Wrapper kwargs do not match run_phase3a_batch signature: {unknown}")

    disable_nb = bool(settings["disable_neighborhood"])
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "experiment_id": "E2",
        "variant_id": variant_id,
        "variant_label": variant_label,
        "batch_id": batch_id,
        "dataset_id": args.dataset_id,
        "csv_path": str(csv_path),
        "csv_sha256": _file_sha256(csv_path),
        "representation": args.representation,
        "dataset_config": serialize_dataset_config(dataset_cfg),
        "run_config_path": str(resolved_run_cfg_path) if resolved_run_cfg_path else None,
        "run_config_sha256": run_cfg_sha256,
        "cli_overrides": cli_overrides,
        "atlas_git_commit": _git_commit(),
        "model_name": str(settings["model"]),
        "component_model_names": component_models,
        "temperature": float(settings["temperature"]),
        "seed_label": args.seed_label,
        "execution_mode": execution_mode,
        "max_rounds": max_rounds,
        "enable_critic": enable_critic,
        "allow_critic_early_stop": bool(settings["allow_critic_early_stop"]),
        "max_concurrent_workers": max_concurrent_workers,
        "max_concurrent_hypotheses": max_concurrent_hypotheses,
        "selection_budget": int(settings["selection_budget"]),
        "max_worker_steps": int(settings["max_worker_steps"]),
        "max_worker_retries": int(settings["max_worker_retries"]),
        "max_tasks_per_hypothesis": int(settings["max_tasks_per_hypothesis"]),
        "neighborhood_consistency_enabled": not disable_nb,
        "dry_run": bool(args.dry_run),
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "output_dir": str(out_dir),
        "status": "dry_run" if args.dry_run else "running",
    }

    cfg_tag = f"{resolved_run_cfg_path.name} ({run_cfg_sha256[:8]})" if resolved_run_cfg_path and run_cfg_sha256 else "none"
    print(f"[*] Variant: {variant_id} ({variant_label})")
    print(f"    mode={execution_mode} | max_rounds={max_rounds} | enable_critic={enable_critic} "
          f"| workers={max_concurrent_workers or 'parallel'} | hyps={max_concurrent_hypotheses or 'parallel'}")
    print(f"    dataset={args.dataset_id} ({csv_path.name}) | model={settings['model']} | temp={settings['temperature']} "
          f"| sel_budget={settings['selection_budget']} | worker_steps={settings['max_worker_steps']} | seed={args.seed_label}")
    print(f"    run_config={cfg_tag} | overrides={list(cli_overrides.keys()) or 'none'}")
    print(f"    output_dir={out_dir}")

    if args.dry_run:
        print("[OK] Dry-run validated (0 LLM calls).")
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "eval_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    prev_nb = os.environ.get("PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS")
    os.environ["PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS"] = "0" if disable_nb else "1"

    t0 = time.perf_counter()
    try:
        llm_callables = build_phase3a_llm_callables(
            model_name=str(settings["model"]),
            temperature=float(settings["temperature"]),
            component_model_names=component_models or None,
        )
        bundle = run_phase3a_batch(
            csv_path,
            llm_callables=llm_callables,
            **runtime_kwargs,
        )
        dt = round(time.perf_counter() - t0, 3)
        comp_run = dict(bundle.get("component_run") or {})
        manifest["status"] = str(comp_run.get("status") or "completed")
        manifest["duration_s"] = dt
        manifest["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        manifest["artifact_paths"] = dict(bundle.get("artifact_paths") or {})
        manifest["api_usage"] = dict(dict(bundle.get("runtime_metrics") or {}).get("api_usage") or {})
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"\n[OK] Completed in {dt:.2f}s | status={manifest['status']} | manifest={manifest_path}")
        return 0
    except Exception as exc:
        dt = round(time.perf_counter() - t0, 3)
        manifest["status"] = "failed"
        manifest["duration_s"] = dt
        manifest["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        manifest["error"] = repr(exc)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"\n[ERROR] Failed after {dt:.2f}s: {exc}", file=sys.stderr)
        return 1
    finally:
        if prev_nb is None:
            os.environ.pop("PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS", None)
        else:
            os.environ["PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS"] = prev_nb
