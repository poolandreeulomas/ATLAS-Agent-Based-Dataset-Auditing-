"""E4 Model Comparison Runner — Fixed ATLAS Harness Across 3 Model Slots (M1, M2, M3).

Keeps the entire ATLAS architecture (`full_batch`, `max_rounds=3`, `enable_critic=True`),
shared hyperparameters (`evaluation/configs/ablation_common.json`), prompts, tools,
and dataset partitions constant while varying only the underlying LLM.

Supports two transport modes (without modifying `atlas/`):
  - `openai_responses`: native ATLAS OpenAI Responses API (`build_phase3a_llm_callables`)
  - `openai_compatible_chat`: OpenAI-compatible Chat Completions endpoint (`base_url` +
    `api_key_env`), enabling Gemini, OpenRouter, Together, Groq, vLLM, Ollama, etc.

Records exact token usage, retries/errors, wall-clock duration, and estimated USD
cost (when pricing is populated in `models_matrix.json`) inside `eval_manifest.json`.

Usage (from nids-smell-audit/):
    ..\\.venv\\Scripts\\python.exe .\\evaluation\\models\\run_model_comparison.py `
        --slot M2 `
        --dataset-id D01 `
        --csv .\\data\\UNSW_NB15\\UNSW_NB15_testing-set.csv `
        --config-name unsw_nb15 `
        --seed-label s1 `
        --dry-run
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
EVAL_ROOT = HERE.parent
REPO_ROOT = EVAL_ROOT.parent
DEFAULT_MATRIX_PATH = HERE / "models_matrix.json"
DEFAULT_RUN_CONFIG_PATH = EVAL_ROOT / "configs" / "ablation_common.json"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from atlas.batch import PHASE3A_RUNTIME_COMPONENTS, build_phase3a_llm_callables
from atlas.data_io.dataset_config import (
    DatasetConfig,
    get_dataset_config,
    infer_dataset_config,
    resolve_dataset_config,
    serialize_dataset_config,
)
from atlas.runtime.partition.orchestrator import run_phase3a_batch
from atlas.utils.openai_response import register_usage_listener, unregister_usage_listener


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_commit() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:
        return None


def _resolve_dataset_cfg(args: argparse.Namespace) -> DatasetConfig:
    if args.dataset_config:
        raw = json.loads(args.dataset_config.read_text(encoding="utf-8"))
        cleaned = {k: v for k, v in raw.items() if not k.startswith("_")}
        cfg = resolve_dataset_config(cleaned)
        assert cfg is not None
        return cfg
    if args.config_name:
        return get_dataset_config(args.config_name)
    return infer_dataset_config(args.csv)


def _estimate_cost_usd(usage: dict[str, Any], pricing: dict[str, Any]) -> float | None:
    p_in = pricing.get("input")
    p_out = pricing.get("output")
    if p_in is None or p_out is None:
        return None
    p_cached = pricing.get("cached_input")
    inp = int(usage.get("input_tokens") or 0)
    cached = int(usage.get("cached_tokens") or 0)
    out = int(usage.get("output_tokens") or 0)
    non_cached_inp = max(0, inp - cached) if p_cached is not None else inp
    cost = (non_cached_inp * float(p_in) + out * float(p_out)) / 1_000_000.0
    if p_cached is not None and cached > 0:
        cost += (cached * float(p_cached)) / 1_000_000.0
    return round(cost, 6)


class _UsageAndRetryTracker:
    """Thread-safe tracker capturing token usage and transport retries/errors."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.total_calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.cached_tokens = 0
        self.total_tokens = 0
        self.retries = 0
        self.errors = 0
        self.by_component: dict[str, dict[str, int]] = {}

    def record_usage(self, event: dict[str, Any]) -> None:
        comp = str(event.get("component") or "unknown")
        inp = int(event.get("input_tokens") or 0)
        out = int(event.get("output_tokens") or 0)
        cached = int(event.get("cached_tokens") or 0)
        tot = int(event.get("total_tokens") or (inp + out))
        with self._lock:
            self.total_calls += 1
            self.input_tokens += inp
            self.output_tokens += out
            self.cached_tokens += cached
            self.total_tokens += tot
            b = self.by_component.setdefault(
                comp,
                {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0, "total_tokens": 0},
            )
            b["calls"] += 1
            b["input_tokens"] += inp
            b["output_tokens"] += out
            b["cached_tokens"] += cached
            b["total_tokens"] += tot

    def record_retry(self) -> None:
        with self._lock:
            self.retries += 1

    def record_error(self) -> None:
        with self._lock:
            self.errors += 1

    def summary(self) -> dict[str, Any]:
        with self._lock:
            return {
                "total_calls": self.total_calls,
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "cached_tokens": self.cached_tokens,
                "total_tokens": self.total_tokens,
                "retries": self.retries,
                "errors": self.errors,
                "by_component": dict(self.by_component),
            }


def _build_compat_chat_callables(
    *,
    model_id: str,
    base_url: str,
    api_key: str,
    temperature: float,
    max_retries: int,
    timeout_s: float,
    tracker: _UsageAndRetryTracker,
) -> dict[str, Callable[[str], str]]:
    from openai import OpenAI

    client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_s, max_retries=0)
    callables: dict[str, Callable[[str], str]] = {}

    for comp in PHASE3A_RUNTIME_COMPONENTS:
        def _call(prompt_text: str, *, _comp: str = comp) -> str:
            last_exc: Exception | None = None
            for attempt in range(max_retries + 1):
                try:
                    kwargs: dict[str, Any] = {
                        "model": model_id,
                        "messages": [{"role": "user", "content": prompt_text}],
                    }
                    if temperature is not None:
                        kwargs["temperature"] = temperature
                    resp = client.chat.completions.create(**kwargs)
                    usage = getattr(resp, "usage", None)
                    if usage is not None:
                        pt = int(getattr(usage, "prompt_tokens", 0) or 0)
                        ct = int(getattr(usage, "completion_tokens", 0) or 0)
                        tt = int(getattr(usage, "total_tokens", pt + ct) or 0)
                        p_details = getattr(usage, "prompt_tokens_details", None)
                        cached = int(getattr(p_details, "cached_tokens", 0) or 0) if p_details is not None else 0
                        tracker.record_usage(
                            {
                                "component": _comp,
                                "model": model_id,
                                "input_tokens": pt,
                                "output_tokens": ct,
                                "cached_tokens": cached,
                                "total_tokens": tt,
                            }
                        )
                    choices = list(getattr(resp, "choices", []) or [])
                    if not choices:
                        return ""
                    content = getattr(choices[0].message, "content", "")
                    return content if isinstance(content, str) else str(content or "")
                except Exception as exc:
                    last_exc = exc
                    if attempt < max_retries:
                        tracker.record_retry()
                        time.sleep(min(2.0 ** attempt, 8.0))
                    else:
                        tracker.record_error()
            assert last_exc is not None
            raise last_exc

        callables[comp] = _call

    return callables


def main() -> int:
    parser = argparse.ArgumentParser(description="E4: Compare models on fixed full ATLAS harness.")
    parser.add_argument("--slot", required=True, help="Model slot in models_matrix.json (e.g., M1, M2, M3)")
    parser.add_argument("--dataset-id", required=True, help="Dataset ID (e.g., D01, D04)")
    parser.add_argument("--csv", required=True, type=Path, help="Path to dataset CSV file")
    parser.add_argument("--config-name", default=None, help="Built-in DatasetConfig name (e.g., unsw_nb15)")
    parser.add_argument("--dataset-config", type=Path, default=None, help="Optional custom DatasetConfig JSON")
    parser.add_argument("--matrix", type=Path, default=DEFAULT_MATRIX_PATH, help="Path to models_matrix.json")
    parser.add_argument("--run-config", type=Path, default=DEFAULT_RUN_CONFIG_PATH, help="Frozen shared ablation_common.json")
    parser.add_argument("--seed-label", default="s1", help="Replicate ID (s1, s2, s3)")
    parser.add_argument("--model-id", default=None, help="Optional override of slot model_id")
    parser.add_argument("--force-m1", action="store_true", help="Run M1 even though models_matrix marks it reused_from_e1")
    parser.add_argument("--log-dir", type=Path, default=None, help="Optional output directory override")
    parser.add_argument("--dry-run", action="store_true", help="Validate config, matrix, API-key presence, and signature (0 LLM calls)")
    args = parser.parse_args()

    csv_path = args.csv.resolve()
    if not csv_path.is_file():
        print(f"ERROR: CSV not found: {csv_path}", file=sys.stderr)
        return 1

    matrix = json.loads(args.matrix.read_text(encoding="utf-8"))
    models = matrix.get("models") or {}
    if args.slot not in models:
        raise KeyError(f"Unknown slot {args.slot!r}. Available: {sorted(models.keys())}")
    slot_cfg = dict(models[args.slot])

    run_cfg_raw = json.loads(args.run_config.read_text(encoding="utf-8"))
    run_cfg = {k: v for k, v in run_cfg_raw.items() if not k.startswith("_") and k != "schema_version"}
    dataset_cfg = _resolve_dataset_cfg(args)

    model_id = str(args.model_id or slot_cfg["model_id"])
    provider_mode = str(slot_cfg["provider_mode"])
    api_key_env = str(slot_cfg.get("api_key_env") or "OPENAI_API_KEY")
    api_key_present = bool(os.environ.get(api_key_env))
    base_url = slot_cfg.get("base_url")
    is_placeholder = model_id.startswith("REPLACE_ME")

    out_dir = (
        args.log_dir.resolve()
        if args.log_dir
        else EVAL_ROOT / "outputs" / "models" / args.slot / args.dataset_id / args.seed_label
    )
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    batch_id = f"eval_E4_{args.slot}_{args.dataset_id}_{args.seed_label}_{ts}"

    runtime_kwargs: dict[str, Any] = {
        "batch_id": batch_id,
        "dataset_config": dataset_cfg,
        "model_name": model_id,
        "temperature": float(run_cfg["temperature"]),
        "max_rounds": 3,
        "selection_budget": int(run_cfg["selection_budget"]),
        "max_worker_steps": int(run_cfg["max_worker_steps"]),
        "max_worker_retries": int(run_cfg["max_worker_retries"]),
        "max_tasks_per_hypothesis": int(run_cfg["max_tasks_per_hypothesis"]),
        "execution_mode": "full_batch",
        "enable_critic": True,
        "allow_critic_early_stop": bool(run_cfg["allow_critic_early_stop"]),
        "log_dir": out_dir / "runtime_logs",
        "caller_mode": "eval_e4_models",
    }

    valid_params = set(inspect.signature(run_phase3a_batch).parameters.keys())
    unknown = sorted(set(runtime_kwargs.keys()) - valid_params)
    if unknown:
        raise RuntimeError(f"Runner kwargs do not match run_phase3a_batch signature: {unknown}")

    print(f"[*] E4 Model Comparison | slot={args.slot} ({slot_cfg.get('role')})")
    print(f"    provider={provider_mode} | model_id={model_id} | base_url={base_url or 'default'}")
    print(f"    api_key_env={api_key_env} (present={api_key_present}) | reused_from_e1={slot_cfg.get('reused_from_e1', False)}")
    print(f"    dataset={args.dataset_id} ({csv_path.name}) | seed={args.seed_label} | run_config={args.run_config.name} ({_sha256(args.run_config)[:8]})")
    print(f"    output_dir={out_dir}")

    if args.dry_run:
        if is_placeholder:
            print("    [NOTE] model_id is a placeholder — update models_matrix.json (or pass --model-id) before live run.")
        if not api_key_present:
            print(f"    [NOTE] Env var {api_key_env} is not set.")
        print("[OK] Dry-run validated (0 LLM calls).")
        return 0

    if slot_cfg.get("reused_from_e1") and not args.force_m1:
        print(f"[SKIP] Slot {args.slot} is marked reused_from_e1=true. Reuse E1 runs or pass --force-m1.")
        return 0
    if is_placeholder:
        print(f"ERROR: Replace placeholder model_id for slot {args.slot} in {args.matrix} (or pass --model-id).", file=sys.stderr)
        return 1
    if not api_key_present and not (base_url and "localhost" in str(base_url)):
        print(f"ERROR: Missing API key env var {api_key_env} for slot {args.slot}.", file=sys.stderr)
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "eval_manifest.json"
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "experiment_id": "E4",
        "experiment_group": slot_cfg.get("experiment_group"),
        "capability_tier": slot_cfg.get("capability_tier"),
        "slot": args.slot,
        "role": slot_cfg.get("role"),
        "provider_mode": provider_mode,
        "model_id": model_id,
        "base_url": base_url,
        "api_key_env": api_key_env,
        "pricing_usd_per_1m": slot_cfg.get("pricing_usd_per_1m") or {},
        "batch_id": batch_id,
        "dataset_id": args.dataset_id,
        "csv_path": str(csv_path),
        "csv_sha256": _sha256(csv_path),
        "dataset_config": serialize_dataset_config(dataset_cfg),
        "run_config_path": str(args.run_config.resolve()),
        "run_config_sha256": _sha256(args.run_config),
        "matrix_path": str(args.matrix.resolve()),
        "matrix_sha256": _sha256(args.matrix),
        "atlas_git_commit": _git_commit(),
        "seed_label": args.seed_label,
        "temperature": float(run_cfg["temperature"]),
        "max_rounds": 3,
        "execution_mode": "full_batch",
        "enable_critic": True,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "output_dir": str(out_dir),
        "status": "running",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    tracker = _UsageAndRetryTracker()
    prev_nb = os.environ.get("PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS")
    os.environ["PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS"] = "0" if run_cfg.get("disable_neighborhood") else "1"

    t0 = time.perf_counter()
    try:
        if provider_mode == "openai_responses":
            register_usage_listener(tracker.record_usage)
            llm_callables = build_phase3a_llm_callables(
                model_name=model_id,
                temperature=float(run_cfg["temperature"]),
            )
        elif provider_mode == "openai_compatible_chat":
            if not base_url:
                raise ValueError(f"Slot {args.slot} requires base_url for openai_compatible_chat mode.")
            llm_callables = _build_compat_chat_callables(
                model_id=model_id,
                base_url=str(base_url),
                api_key=os.environ.get(api_key_env, "local-no-key"),
                temperature=float(run_cfg["temperature"]),
                max_retries=int(slot_cfg.get("max_retries", 2)),
                timeout_s=float(slot_cfg.get("timeout_s", 180)),
                tracker=tracker,
            )
        else:
            raise ValueError(f"Unsupported provider_mode: {provider_mode!r}")

        bundle = run_phase3a_batch(csv_path, llm_callables=llm_callables, **runtime_kwargs)
        dt = round(time.perf_counter() - t0, 3)
        usage = tracker.summary()
        est_cost = _estimate_cost_usd(usage, slot_cfg.get("pricing_usd_per_1m") or {})
        comp_run = dict(bundle.get("component_run") or {})
        manifest.update(
            {
                "status": str(comp_run.get("status") or "completed"),
                "duration_s": dt,
                "finished_at_utc": datetime.now(timezone.utc).isoformat(),
                "api_usage": usage,
                "estimated_cost_usd": est_cost,
                "artifact_paths": dict(bundle.get("artifact_paths") or {}),
            }
        )
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"\n[OK] {args.slot} ({model_id}) finished in {dt:.2f}s | tokens={usage['total_tokens']} | est_cost_usd={est_cost}")
        return 0
    except Exception as exc:
        dt = round(time.perf_counter() - t0, 3)
        manifest.update(
            {
                "status": "failed",
                "duration_s": dt,
                "finished_at_utc": datetime.now(timezone.utc).isoformat(),
                "error": repr(exc),
                "api_usage": tracker.summary(),
            }
        )
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"\n[ERROR] {args.slot} failed after {dt:.2f}s: {exc}", file=sys.stderr)
        return 1
    finally:
        if provider_mode == "openai_responses":
            unregister_usage_listener(tracker.record_usage)
        if prev_nb is None:
            os.environ.pop("PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS", None)
        else:
            os.environ["PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS"] = prev_nb


if __name__ == "__main__":
    raise SystemExit(main())
