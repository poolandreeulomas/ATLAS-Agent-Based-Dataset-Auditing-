"""Ablation A1 — Direct ReAct Single-Agent Baseline (E2).

Gives a SINGLE ReAct agent the EXACT same initial perception layer as full ATLAS
(`build_initial_semantic_inputs` + `run_semantic_extraction` + the 2 deterministic
precheck tools `duplication_analysis` and `row_order_leakage_analysis`) and access
to the EXACT same 13 deterministic tools (`atlas.tools.registry.run_tool`), while
removing the entire multi-stage cognitive & multi-agent architecture:
  - NO hypothesis generation / ranking / planning
  - NO router / parallel workers
  - NO aggregation / state manager
  - NO critic / final audit
  - NO multi-round orchestration

Reads shared hyperparameters from `evaluation/configs/ablation_common.json`
(matching `01`–`07`), tracks exact API token usage via ATLAS's usage listener, and
writes `eval_manifest.json`, `audit_findings.json`, and `react_trace.json` under
`evaluation/outputs/ablations/00_a1_direct_react/<dataset-id>/<seed-label>/`.

Usage (from nids-smell-audit/):
    ..\\.venv\\Scripts\\python.exe .\\evaluation\\ablations\\00_a1_direct_react.py `
        --dataset-id D01 `
        --csv .\\data\\UNSW_NB15\\UNSW_NB15_testing-set.csv `
        --config-name unsw_nb15 `
        --seed-label s1 `
        --dry-run
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import threading
import time
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
EVAL_ROOT = HERE.parent
REPO_ROOT = EVAL_ROOT.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(HERE))

from _common import (  # noqa: E402
    DEFAULT_RUN_CONFIG_PATH,
    _file_sha256,
    _git_commit,
    _load_shared_run_config,
    _parse_component_models,
    _resolve_config,
    _resolve_shared_settings,
)

from atlas.batch import build_phase3a_llm_callables  # noqa: E402
from atlas.components.semantic_extraction.runner import run_semantic_extraction  # noqa: E402
from atlas.components.worker.execution_adapter import prepare_worker_dataset  # noqa: E402
from atlas.data_io.dataset_config import serialize_dataset_config  # noqa: E402
from atlas.runtime.partition.context_builder import build_initial_semantic_inputs  # noqa: E402
from atlas.tools.common import get_or_cache  # noqa: E402
from atlas.tools.contracts import normalize_legacy_tool_result  # noqa: E402
from atlas.tools.registry import get_tool_capability_records, is_tool_enabled, run_tool  # noqa: E402
from atlas.utils.openai_response import (  # noqa: E402
    register_usage_listener,
    unregister_usage_listener,
    usage_component_scope,
)

DEFAULT_MAX_REACT_STEPS = 40
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL)


def _to_jsonable(obj: Any) -> Any:
    import numpy as np

    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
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


class _UsageCollector:
    """Thread-safe OpenAI token usage accumulator (mirrors orchestrator.py)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.total_calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.cached_tokens = 0
        self.total_tokens = 0
        self.by_component: dict[str, dict[str, int]] = {}

    def record(self, event: dict[str, Any]) -> None:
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

    def summary(self) -> dict[str, Any]:
        with self._lock:
            return {
                "total_calls": self.total_calls,
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "cached_tokens": self.cached_tokens,
                "total_tokens": self.total_tokens,
                "by_component": deepcopy(self.by_component),
            }


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Empty LLM response")
    m = _JSON_FENCE_RE.search(text)
    if m:
        text = m.group(1).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError(f"No JSON object found in response: {text[:200]!r}")
        data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object, got {type(data).__name__}")
    return data


def _compact_observation(norm_result: dict[str, Any], max_chars: int = 3500) -> str:
    """Keep tool output compact enough for a multi-step ReAct history while preserving metrics."""
    obs = norm_result.get("observations") or {}
    payload = {
        "call_id": norm_result.get("call_id"),
        "tool_name": norm_result.get("tool_name"),
        "status": norm_result.get("status"),
        "signals": obs.get("signals"),
        "metrics": obs.get("metrics"),
        "limitations": norm_result.get("limitations"),
    }
    text = json.dumps(_to_jsonable(payload), ensure_ascii=False)
    if len(text) > max_chars:
        text = text[:max_chars] + "... [TRUNCATED]"
    return text


def _format_tool_catalog(cap_records: dict[str, dict[str, Any]]) -> str:
    lines = []
    for name, rec in sorted(cap_records.items()):
        scopes = ",".join(rec.get("supported_scopes") or [])
        req = ",".join(rec.get("required_inputs") or []) or "none"
        note = str(rec.get("boundedness_notes") or "").strip()
        lines.append(f"- `{name}` (scopes: {scopes}; required: {req}): {note}")
    return "\n".join(lines)


def _build_turn_prompt(
    *,
    dataset_label: str,
    semantic_substrate: dict[str, Any],
    valid_features: list[str],
    auxiliary_cols: list[str],
    tool_catalog_text: str,
    prechecks_text: str,
    history: list[dict[str, Any]],
    step: int,
    max_steps: int,
    force_finish: bool,
) -> str:
    # Keep last 18 detailed steps verbatim; summarize earlier call_ids so context stays bounded
    if len(history) > 18:
        older = [
            f"  - [{h['call_id']}] {h.get('tool_name')}({h.get('feature_name')}, rel={h.get('related_feature_name')}) -> status={h.get('status')}"
            for h in history[:-18]
        ]
        recent = [
            f"Step {h['step']} ({h['call_id']}):\n  Thought: {h['thought']}\n  Action: {h.get('tool_name')}({h.get('feature_name')}, rel={h.get('related_feature_name')})\n  Observation: {h['observation_compact']}"
            for h in history[-18:]
        ]
        hist_block = "Earlier tool calls (summarized):\n" + "\n".join(older) + "\n\nRecent steps:\n" + "\n\n".join(recent)
    elif history:
        hist_block = "\n\n".join(
            f"Step {h['step']} ({h['call_id']}):\n  Thought: {h['thought']}\n  Action: {h.get('tool_name')}({h.get('feature_name')}, rel={h.get('related_feature_name')})\n  Observation: {h['observation_compact']}"
            for h in history
        )
    else:
        hist_block = "(No tool calls executed yet.)"

    aux_line = f"Auxiliary stratification columns (use feature_name='__auxiliary__' in subgroup_stratified_analysis): {auxiliary_cols}" if auxiliary_cols else "Auxiliary stratification columns: none"

    if force_finish:
        instruction = (
            "BUDGET EXHAUSTED: You MUST return `action: \"finish\"` now with all evidence-grounded "
            "findings supported by the prechecks and tool calls above. Do NOT invent numbers or cite "
            "unexecuted call_ids."
        )
    else:
        instruction = (
            f"Current step: {step} / {max_steps}. Choose ONE action and respond with ONLY a valid JSON object:\n"
            "Option A (run a deterministic tool):\n"
            '{"action": "call_tool", "thought": "concise rationale", "tool_name": "<exact tool name>", '
            '"feature_name": "<column name or __auxiliary__ or null>", "related_feature_name": "<optional partner or null>"}\n'
            "Option B (conclude the audit and emit final findings):\n"
            '{"action": "finish", "thought": "why investigation is sufficient", "findings": [\n'
            '  {"finding_id": "F01", "title": "...", "smell_family": "...", "severity": "high|medium|low", '
            '"description": "concise, evidence-grounded issue statement", "affected_features": ["..."], '
            '"affected_classes": ["..."], "evidence_refs": ["<exact call_id>"], '
            '"key_metrics": {"metric": "value"}, "limitations": "..."}\n'
            "]}\n"
            "Rules: Use only exact numbers from observations. Do NOT invent PCAP-only claims. "
            "Consolidate symptoms into distinct, non-redundant findings. Avoid calling the exact same tool+feature twice."
        )

    substrate_json = json.dumps(_to_jsonable(semantic_substrate), ensure_ascii=False)
    if len(substrate_json) > 12000:
        substrate_json = substrate_json[:12000] + "... [TRUNCATED]"

    return (
        f"You are a single ReAct agent auditing a tabular NIDS benchmark dataset: {dataset_label}.\n"
        "Your goal is to identify structural design flaws (data quality, leakage, shortcuts, redundancy, "
        "imbalance, low diversity, label conflicts, semantic/identifier leakage, subgroup artifacts) "
        "supported strictly by deterministic tool outputs.\n\n"
        f"Valid numeric/encoded features ({len(valid_features)}): {valid_features}\n"
        f"{aux_line}\n\n"
        f"### Available Deterministic Tools\n{tool_catalog_text}\n\n"
        f"### Initial Semantic Substrate (same perception layer as ATLAS)\n{substrate_json}\n\n"
        f"### Initial Deterministic Prechecks\n{prechecks_text}\n\n"
        f"### Investigation History\n{hist_block}\n\n"
        f"### Next Action\n{instruction}\n"
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="A1: Direct ReAct single-agent baseline (E2).")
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
    parser.add_argument("--no-run-config", action="store_true", help="Ignore default ablation_common.json")
    parser.add_argument("--model", default=None, help="Override default LLM model from run-config")
    parser.add_argument("--temperature", type=float, default=None, help="Override LLM temperature from run-config")
    parser.add_argument("--max-steps", type=int, default=DEFAULT_MAX_REACT_STEPS, help=f"Max ReAct tool-call steps (default: {DEFAULT_MAX_REACT_STEPS})")
    parser.add_argument("--seed-label", default="s1", help="Replicate identifier (e.g., s1, s2, s3)")
    parser.add_argument("--representation", choices=["L0", "L1"], default="L1", help="Semantic representation tag")
    parser.add_argument("--selection-budget", type=int, default=None, help="(Accepted for CLI parity; unused in A1)")
    parser.add_argument("--max-worker-steps", type=int, default=None, help="(Accepted for CLI parity; unused in A1)")
    parser.add_argument("--max-worker-retries", type=int, default=None, help="(Accepted for CLI parity; unused in A1)")
    parser.add_argument("--max-tasks-per-hypothesis", type=int, default=None, help="(Accepted for CLI parity; unused in A1)")
    parser.add_argument("--planning-model", default=None, help="(Accepted for CLI parity)")
    parser.add_argument("--worker-model", default=None, help="Override model for ReAct agent")
    parser.add_argument("--synthesis-model", default=None, help="(Accepted for CLI parity)")
    parser.add_argument("--disable-neighborhood", action="store_true", default=None, help="Disable neighborhood_consistency_analysis")
    parser.add_argument("--allow-critic-early-stop", action="store_true", default=None, help="(Accepted for CLI parity; no critic in A1)")
    parser.add_argument("--log-dir", type=Path, default=None, help="Optional output directory override")
    parser.add_argument("--batch-id", default=None, help="Optional explicit batch_id")
    parser.add_argument("--dry-run", action="store_true", help="Validate config, tools, and schema without calling any LLM")
    return parser


def main() -> int:
    parser = _build_parser()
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
    agent_model = str(settings.get("worker_model") or settings["model"])
    disable_nb = bool(settings["disable_neighborhood"])

    prev_nb = os.environ.get("PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS")
    os.environ["PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS"] = "0" if disable_nb else "1"

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    batch_id = args.batch_id or f"eval_00_a1_direct_react_{args.dataset_id}_{args.representation}_{args.seed_label}_{ts}"
    out_dir = (
        args.log_dir.resolve()
        if args.log_dir
        else EVAL_ROOT / "outputs" / "ablations" / "00_a1_direct_react" / args.dataset_id / args.seed_label
    )

    cap_records = get_tool_capability_records()
    cfg_tag = f"{resolved_run_cfg_path.name} ({run_cfg_sha256[:8]})" if resolved_run_cfg_path and run_cfg_sha256 else "none"
    print("[*] Variant: 00_a1_direct_react (A1: Direct ReAct Single-Agent Baseline)")
    print(f"    perception=ATLAS semantic_extraction + 2 prechecks | tools={len(cap_records)} | max_steps={args.max_steps}")
    print(f"    dataset={args.dataset_id} ({csv_path.name}) | model={agent_model} | temp={settings['temperature']} | seed={args.seed_label}")
    print(f"    run_config={cfg_tag} | overrides={list(cli_overrides.keys()) or 'none'}")
    print(f"    output_dir={out_dir}")

    if args.dry_run:
        if prev_nb is None:
            os.environ.pop("PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS", None)
        else:
            os.environ["PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS"] = prev_nb
        print("[OK] Dry-run validated (0 LLM calls).")
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "eval_manifest.json"
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "experiment_id": "E2",
        "variant_id": "00_a1_direct_react",
        "variant_label": "A1: Direct ReAct Single-Agent (same perception + 13 tools, no cognitive/multi-agent layers)",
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
        "agent_model_name": agent_model,
        "temperature": float(settings["temperature"]),
        "seed_label": args.seed_label,
        "max_react_steps": args.max_steps,
        "tools_available": sorted(cap_records.keys()),
        "neighborhood_consistency_enabled": not disable_nb,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "output_dir": str(out_dir),
        "status": "running",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    usage_collector = _UsageCollector()
    register_usage_listener(usage_collector.record)
    t0 = time.perf_counter()
    trace: list[dict[str, Any]] = []
    valid_call_ids: set[str] = set()
    final_findings: list[dict[str, Any]] = []
    parse_errors = 0
    tool_errors = 0
    termination = "unknown"

    try:
        llm_callables = build_phase3a_llm_callables(
            model_name=str(settings["model"]),
            temperature=float(settings["temperature"]),
            component_model_names=component_models or None,
        )

        # 1. Exact same perception layer as full ATLAS
        print("[*] Step 1: Running ATLAS initial semantic inputs + semantic_extraction...")
        semantic_inputs = build_initial_semantic_inputs(csv_path, batch_id, dataset_config=dataset_cfg)
        with usage_component_scope("semantic_extraction"):
            semantic_bundle = run_semantic_extraction(
                semantic_inputs["overview_summary_min"],
                semantic_inputs["partition_context"],
                llm_callable=llm_callables["semantic_extraction"],
                model_name=str(settings["model"]),
                temperature=float(settings["temperature"]),
                caller_mode="eval_ablation_a1",
            )
        semantic_substrate = dict(semantic_bundle.get("parsed_output") or {})

        # 2. Load dataset & run the exact same 2 precheck tools as full ATLAS
        print("[*] Step 2: Loading dataset & running 2 deterministic precheck tools...")
        shared_ds = prepare_worker_dataset(csv_path, config=dataset_cfg)
        df = shared_ds["dataset_frame"]
        valid_features = list(shared_ds["valid_numeric_features"])
        resolved_cfg = shared_ds.get("config") or dataset_cfg

        precheck_blocks = []
        for tname, cid in (
            ("duplication_analysis", "precheck_duplication_01"),
            ("row_order_leakage_analysis", "precheck_row_order_01"),
        ):
            raw = run_tool(tname, None, csv_path, resolved_cfg, df, valid_features)
            norm = normalize_legacy_tool_result(call_id=cid, tool_name=tname, legacy_result=raw, evidence_refs=[])
            valid_call_ids.add(cid)
            precheck_blocks.append(_compact_observation(norm, max_chars=2500))
        prechecks_text = "\n\n".join(precheck_blocks)

        # 3. Single-agent ReAct loop
        tool_catalog_text = _format_tool_catalog(cap_records)
        agent_fn = llm_callables["worker"]
        history: list[dict[str, Any]] = []
        tool_calls_made = 0

        print(f"[*] Step 3: Starting ReAct loop (max_steps={args.max_steps})...")
        for step in range(1, args.max_steps + 2):
            force_finish = step > args.max_steps
            prompt = _build_turn_prompt(
                dataset_label=f"{resolved_cfg.dataset_display_name} ({csv_path.name})",
                semantic_substrate=semantic_substrate,
                valid_features=valid_features,
                auxiliary_cols=list(resolved_cfg.auxiliary_stratification_columns or []),
                tool_catalog_text=tool_catalog_text,
                prechecks_text=prechecks_text,
                history=history,
                step=min(step, args.max_steps),
                max_steps=args.max_steps,
                force_finish=force_finish,
            )

            decision: dict[str, Any] | None = None
            raw_reply = ""
            for attempt in range(3):
                with usage_component_scope("direct_react_agent"):
                    raw_reply = agent_fn(prompt if attempt == 0 else prompt + "\nREMINDER: Reply with ONLY a valid JSON object matching Option A or Option B.")
                try:
                    decision = _extract_json_object(raw_reply)
                    break
                except Exception as pexc:
                    parse_errors += 1
                    print(f"  [!] step {step} parse retry {attempt + 1}: {pexc}", file=sys.stderr)

            if decision is None:
                termination = "parse_failure"
                break

            action = str(decision.get("action") or "").strip().lower()
            thought = str(decision.get("thought") or "").strip()

            if action == "finish" or force_finish:
                raw_findings = decision.get("findings") or []
                if isinstance(raw_findings, list):
                    final_findings = [f for f in raw_findings if isinstance(f, dict)]
                trace.append({"step": step, "action": "finish", "thought": thought, "finding_count": len(final_findings)})
                termination = "forced_finish_budget" if force_finish and action != "finish" else "agent_finished"
                print(f"  [+] Finished at step {step} ({termination}) with {len(final_findings)} findings.")
                break

            if action != "call_tool":
                parse_errors += 1
                trace.append({"step": step, "action": action, "thought": thought, "error": "invalid_action"})
                continue

            tool_name = str(decision.get("tool_name") or "").strip()
            feat_name = decision.get("feature_name")
            rel_name = decision.get("related_feature_name")
            if feat_name in ("", "null", "None"):
                feat_name = None
            if rel_name in ("", "null", "None"):
                rel_name = None

            call_id = f"react_step_{step:02d}"
            tool_calls_made += 1
            if tool_name not in cap_records or not is_tool_enabled(tool_name):
                tool_errors += 1
                obs_text = json.dumps({"call_id": call_id, "status": "error", "error": f"Unknown or disabled tool: {tool_name!r}"})
                status = "error"
            else:
                try:
                    cache_key = f"exec::{tool_name}::{json.dumps({'feature_name': feat_name, 'related_feature_name': rel_name}, sort_keys=True)}"
                    raw_out = deepcopy(
                        get_or_cache(
                            df,
                            cache_key,
                            lambda: run_tool(
                                tool_name=tool_name,
                                feature_name=feat_name,
                                related_feature_name=rel_name,
                                dataset_path=csv_path,
                                config=resolved_cfg,
                                dataset_frame=df,
                                valid_numeric_features=valid_features,
                            ),
                        )
                    )
                    norm_out = normalize_legacy_tool_result(
                        call_id=call_id,
                        tool_name=tool_name,
                        legacy_result=raw_out,
                        evidence_refs=[],
                    )
                    status = str(norm_out.get("status") or "unknown")
                    obs_text = _compact_observation(norm_out)
                    valid_call_ids.add(call_id)
                    if status != "ok":
                        tool_errors += 1
                except Exception as texc:
                    tool_errors += 1
                    status = "error"
                    obs_text = json.dumps({"call_id": call_id, "tool_name": tool_name, "status": "error", "error": repr(texc)})

            entry = {
                "step": step,
                "call_id": call_id,
                "thought": thought,
                "tool_name": tool_name,
                "feature_name": feat_name,
                "related_feature_name": rel_name,
                "status": status,
                "observation_compact": obs_text,
            }
            history.append(entry)
            trace.append(entry)
            print(f"  [{step:02d}/{args.max_steps}] {tool_name}({feat_name}, rel={rel_name}) -> {status}")

        # Audit evidence_ref validity against actually executed call_ids
        invalid_refs_total = 0
        for f in final_findings:
            refs = [str(r) for r in (f.get("evidence_refs") or [])]
            bad = [r for r in refs if r not in valid_call_ids]
            f["invalid_evidence_refs"] = bad
            invalid_refs_total += len(bad)

        dt = round(time.perf_counter() - t0, 3)
        usage = usage_collector.summary()
        manifest.update(
            {
                "status": "completed",
                "termination_reason": termination,
                "duration_s": dt,
                "finished_at_utc": datetime.now(timezone.utc).isoformat(),
                "tool_calls_made": tool_calls_made,
                "valid_call_ids_count": len(valid_call_ids),
                "parse_errors": parse_errors,
                "tool_errors": tool_errors,
                "findings_count": len(final_findings),
                "invalid_evidence_refs_total": invalid_refs_total,
                "api_usage": usage,
            }
        )

        (out_dir / "audit_findings.json").write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "variant_id": "00_a1_direct_react",
                    "batch_id": batch_id,
                    "dataset_id": args.dataset_id,
                    "representation": args.representation,
                    "findings": final_findings,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (out_dir / "react_trace.json").write_text(
            json.dumps({"prechecks": precheck_blocks, "steps": trace}, indent=2) + "\n",
            encoding="utf-8",
        )
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(
            f"\n[OK] Completed in {dt:.2f}s | {termination} | tool_calls={tool_calls_made} "
            f"| findings={len(final_findings)} | invalid_refs={invalid_refs_total} | tokens={usage['total_tokens']}"
        )
        return 0
    except Exception as exc:
        dt = round(time.perf_counter() - t0, 3)
        manifest.update(
            {
                "status": "failed",
                "duration_s": dt,
                "finished_at_utc": datetime.now(timezone.utc).isoformat(),
                "error": repr(exc),
                "api_usage": usage_collector.summary(),
            }
        )
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"\n[ERROR] Failed after {dt:.2f}s: {exc}", file=sys.stderr)
        return 1
    finally:
        unregister_usage_listener(usage_collector.record)
        if prev_nb is None:
            os.environ.pop("PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS", None)
        else:
            os.environ["PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS"] = prev_nb


if __name__ == "__main__":
    raise SystemExit(main())
