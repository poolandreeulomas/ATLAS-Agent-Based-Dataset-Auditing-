"""Authoritative Phase 3A batch orchestrator."""

from __future__ import annotations

import json
from datetime import UTC, datetime
import inspect
from pathlib import Path
from time import perf_counter
import threading
from typing import Any, Callable

from atlas.data_io.dataset_config import DatasetConfig, infer_dataset_config
from atlas.components.reporting.runner import run_final_batch_report
from atlas.components.reporting.round_runner import run_round_report
from atlas.runtime.instrumentation import (
    exception,
    phase_end,
    phase_message,
    phase_start,
    register_listener,
    unregister_listener,
)
from atlas.components.investigation_analysis.runner import run_investigation_analysis
from atlas.runtime.partition.batch_evidence_store import BatchEvidenceStore
from atlas.runtime.partition.context_builder import (
    DEFAULT_SELECTION_BUDGET,
    build_initial_analysis_context,
    build_initial_semantic_inputs,
    build_phase3a_batch_id,
)
from atlas.runtime.partition.contracts import SCHEMA_VERSION
from atlas.runtime.partition.ledger import BatchLedger, FinalizationRecord, RoundManifest
from atlas.runtime.partition.round_executor import execute_round
from atlas.runtime.partition.runtime_artifacts import (
    build_phase3a_runtime_artifact_paths,
    save_phase3a_runtime_artifacts,
)
from atlas.components.semantic_extraction.runner import run_semantic_extraction
from atlas.runtime.state.schema import CanonicalBatchState
from atlas.runtime.state.store import init_canonical_batch_state
from atlas.utils.openai_response import (
    register_usage_listener,
    unregister_usage_listener,
    usage_component_scope,
)
from atlas.utils.run_logging import load_json
from atlas.utils.run_logging import write_json
from atlas.components.worker.contracts import DEFAULT_MAX_WORKER_STEPS
from atlas.components.worker.execution_adapter import prepare_worker_dataset


ComponentCallableMap = dict[str, Callable[[str], str]]
VALID_EXECUTION_MODES = {
    "full_batch",
    "full_round",
    "cognitive_only",
    "cognitive_workers",
}


def _accepts_kwarg(fn: Callable[..., Any], kwarg_name: str) -> bool:
    """Return True if *fn* accepts *kwarg_name* explicitly or via **kwargs."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind == inspect.Parameter.VAR_KEYWORD or param.name == kwarg_name:
            return True
    return False


def _artifact_path(bundle: dict[str, Any], key: str = "component_run_path") -> str:
    artifact_paths = dict(bundle.get("artifact_paths", {}) or {})
    return str(artifact_paths.get(key, "") or "").strip()


def _require_component_ok(
    component_name: str,
    bundle: dict[str, Any],
    *,
    predicate: Callable[[dict[str, Any]], bool] | None = None,
) -> None:
    component_run = dict(bundle.get("component_run", {}) or {})
    if not bool(component_run.get("validation_ok", False)):
        raise RuntimeError(
            f"{component_name} returned a non-authoritative bundle.")
    if predicate is not None and not predicate(bundle):
        raise RuntimeError(
            f"{component_name} did not commit the expected runtime artifact.")


def _llm_callable_for(
    llm_callables: ComponentCallableMap | None,
    component_name: str,
) -> Callable[[str], str] | None:
    if not isinstance(llm_callables, dict):
        return None
    candidate = llm_callables.get(component_name)
    if callable(candidate):
        def _scoped(prompt_text: str) -> str:
            with usage_component_scope(component_name):
                return candidate(prompt_text)

        return _scoped
    return None


class _UsageCollector:
    """Thread-safe accumulator for OpenAI Responses API token usage during one batch."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._total_calls = 0
        self._input_tokens = 0
        self._output_tokens = 0
        self._cached_tokens = 0
        self._total_tokens = 0
        self._by_model: dict[str, dict[str, int]] = {}
        self._by_component: dict[str, dict[str, int]] = {}

    def record(self, event: dict[str, Any]) -> None:
        model = str(event.get("model") or "unknown")
        component = str(event.get("component") or "unknown")
        inp = int(event.get("input_tokens") or 0)
        out = int(event.get("output_tokens") or 0)
        cached = int(event.get("cached_tokens") or 0)
        tot = int(event.get("total_tokens") or (inp + out))
        with self._lock:
            self._total_calls += 1
            self._input_tokens += inp
            self._output_tokens += out
            self._cached_tokens += cached
            self._total_tokens += tot
            for store, key in ((self._by_model, model), (self._by_component, component)):
                bucket = store.setdefault(
                    key,
                    {
                        "calls": 0,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "cached_tokens": 0,
                        "total_tokens": 0,
                    },
                )
                bucket["calls"] += 1
                bucket["input_tokens"] += inp
                bucket["output_tokens"] += out
                bucket["cached_tokens"] += cached
                bucket["total_tokens"] += tot

    def summary(self) -> dict[str, Any]:
        with self._lock:
            return {
                "total_calls": self._total_calls,
                "input_tokens": self._input_tokens,
                "output_tokens": self._output_tokens,
                "cached_tokens": self._cached_tokens,
                "total_tokens": self._total_tokens,
                "by_model": {k: dict(v) for k, v in self._by_model.items()},
                "by_component": {k: dict(v) for k, v in self._by_component.items()},
            }


class _RuntimeTraceRecorder:
    def __init__(
        self,
        *,
        batch_id: str,
        event_stream_path: Path,
        terminal_log_path: Path,
    ) -> None:
        self._batch_id = batch_id
        self._event_stream_path = event_stream_path
        self._terminal_log_path = terminal_log_path
        self._lock = threading.Lock()

    def _append_event(self, event: dict[str, Any]) -> None:
        self._event_stream_path.parent.mkdir(parents=True, exist_ok=True)
        with self._event_stream_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True))
            handle.write("\n")

    def _append_terminal_lines(self, lines: list[str]) -> None:
        if not lines:
            return
        self._terminal_log_path.parent.mkdir(parents=True, exist_ok=True)
        with self._terminal_log_path.open("a", encoding="utf-8") as handle:
            for line in lines:
                handle.write(f"{line}\n")

    def record(self, event_type: str, **payload: Any) -> None:
        event = {
            "timestamp": datetime.now(UTC).isoformat(),
            "source": "runtime",
            "event_type": event_type,
            "batch_id": self._batch_id,
            **payload,
        }
        with self._lock:
            self._append_event(event)

    def handle_instrumentation_event(self, event: dict[str, Any]) -> None:
        payload = dict(event.get("payload", {}) or {})
        terminal_lines = [
            str(line)
            for line in list(event.get("terminal_lines", []) or [])
            if str(line)
        ]
        persisted_event = {
            "timestamp": datetime.now(UTC).isoformat(),
            "source": "instrumentation",
            "batch_id": self._batch_id,
            "event_type": str(event.get("event_type") or "UNKNOWN"),
            "component": str(event.get("component") or "unknown"),
            "payload": payload,
            "terminal_lines": terminal_lines,
        }
        with self._lock:
            self._append_event(persisted_event)
            self._append_terminal_lines(terminal_lines)


def run_phase3a_batch(
    dataset_path: str | Path,
    *,
    batch_id: str | None = None,
    dataset_config: DatasetConfig | None = None,
    model_name: str = "gpt-4.1-mini",
    temperature: float = 0.0,
    max_rounds: int = 3,
    selection_budget: int = DEFAULT_SELECTION_BUDGET,
    max_worker_steps: int = DEFAULT_MAX_WORKER_STEPS,
    max_worker_retries: int = 1,
    max_tasks_per_hypothesis: int = 4,
    max_concurrent_workers: int | None = None,
    max_concurrent_hypotheses: int | None = None,
    execution_mode: str = "full_batch",
    enable_critic: bool = False,
    allow_critic_early_stop: bool = False,
    log_dir: str | Path | None = None,
    caller_mode: str = "phase3a_runtime",
    llm_callables: ComponentCallableMap | None = None,
    component_model_names: dict[str, str] | None = None,
    batch_context_note: str | None = None,
) -> dict[str, Any]:
    normalized_dataset_path = Path(dataset_path)
    if not normalized_dataset_path.is_file():
        raise FileNotFoundError(
            f"Phase 3A dataset path does not exist: {normalized_dataset_path}")

    normalized_batch_id = str(batch_id or build_phase3a_batch_id(
        normalized_dataset_path)).strip()
    normalized_component_model_names = {
        str(component_name): str(target_model)
        for component_name, target_model in dict(component_model_names or {}).items()
        if str(component_name).strip() and str(target_model).strip()
    }
    normalized_execution_mode = str(
        execution_mode or "full_batch").strip().lower() or "full_batch"
    if normalized_execution_mode not in VALID_EXECUTION_MODES:
        raise ValueError(
            f"execution_mode must be one of {sorted(VALID_EXECUTION_MODES)}"
        )

    effective_max_rounds = 1 if normalized_execution_mode != "full_batch" else max_rounds
    stop_after_phase = {
        "cognitive_only": "router",
        "cognitive_workers": "aggregation",
    }.get(normalized_execution_mode)
    critic_enabled = bool(enable_critic and normalized_execution_mode in {
        "full_batch",
        "full_round",
    })
    artifact_paths = build_phase3a_runtime_artifact_paths(
        batch_id=normalized_batch_id,
        log_dir=log_dir,
    )
    trace_recorder = _RuntimeTraceRecorder(
        batch_id=normalized_batch_id,
        event_stream_path=artifact_paths["event_stream_path"],
        terminal_log_path=artifact_paths["terminal_log_path"],
    )
    usage_collector = _UsageCollector()
    batch_evidence_store = BatchEvidenceStore()
    register_listener(trace_recorder.handle_instrumentation_event)
    register_usage_listener(usage_collector.record)
    created_at = datetime.now(UTC).isoformat()
    batch_start_time = perf_counter()
    phase_start("batch", batch_id=normalized_batch_id)
    dataset_cfg = dataset_config or infer_dataset_config(normalized_dataset_path)
    shared_runtime_dataset: dict[str, Any] | None = None
    try:
        shared_runtime_dataset = prepare_worker_dataset(
            normalized_dataset_path, config=dataset_cfg
        )
    except Exception:
        shared_runtime_dataset = None

    if shared_runtime_dataset is not None and normalized_execution_mode in {
        "full_batch",
        "full_round",
        "cognitive_workers",
    }:
        try:
            from atlas.tools.contracts import normalize_legacy_tool_result
            from atlas.tools.registry import run_tool

            for precheck_tool, precheck_action, precheck_call_id in (
                ("duplication_analysis", "duplication_verification", "precheck_duplication_01"),
                ("row_order_leakage_analysis", "order_structure_verification", "precheck_row_order_01"),
            ):
                raw_out = run_tool(
                    precheck_tool,
                    None,
                    normalized_dataset_path,
                    config=shared_runtime_dataset.get("config"),
                    dataset_frame=shared_runtime_dataset.get("dataset_frame"),
                    valid_numeric_features=shared_runtime_dataset.get("valid_numeric_features"),
                )
                norm_res = normalize_legacy_tool_result(
                    call_id=precheck_call_id,
                    tool_name=precheck_tool,
                    legacy_result=raw_out,
                    evidence_refs=[],
                )
                if norm_res.get("status") == "ok":
                    batch_evidence_store.put(
                        tool_name=precheck_tool,
                        action_class=precheck_action,
                        feature_name="__dataset__",
                        related_feature_name=None,
                        call_id=precheck_call_id,
                        tool_result=norm_res,
                    )
        except Exception:
            pass
    initial_runtime_context = {
        "batch_id": normalized_batch_id,
        "dataset_path": str(normalized_dataset_path),
        "dataset_name": dataset_cfg.dataset_name,
        "dataset_display_name": dataset_cfg.dataset_display_name,
        "label_column": dataset_cfg.label_column,
        "normal_labels": dataset_cfg.normal_labels,
        "attack_labels": dataset_cfg.attack_labels,
        "delimiter": dataset_cfg.delimiter,
        "is_custom_dataset": dataset_cfg.dataset_name.startswith("custom"),
        "model_name": model_name,
        "temperature": temperature,
        "max_rounds": effective_max_rounds,
        "selection_budget": selection_budget,
        "max_worker_steps": max_worker_steps,
        "max_worker_retries": max_worker_retries,
        "max_tasks_per_hypothesis": max_tasks_per_hypothesis,
        "max_concurrent_workers": max_concurrent_workers,
        "max_concurrent_hypotheses": max_concurrent_hypotheses,
        "execution_mode": normalized_execution_mode,
        "critic_enabled": critic_enabled,
        "component_model_names": normalized_component_model_names,
        "schema_version": SCHEMA_VERSION,
    }

    start_time = perf_counter()
    initial_state: dict[str, Any] = {
        "batch_id": normalized_batch_id,
        "state_version": 0,
    }
    semantic_bundle: dict[str, Any] = {}
    initial_hypothesis_bundle: dict[str, Any] = {}
    round_results: list[dict[str, Any]] = []
    all_aggregation_bundles: list[dict[str, Any]] = []
    all_state_manager_bundles: list[dict[str, Any]] = []
    all_critic_bundles: list[dict[str, Any]] = []
    completed_components: list[str] = []
    failed_components: list[str] = []
    warnings: list[str] = []
    errors: list[dict[str, Any]] = []
    finalization_summary: dict[str, Any] = {}
    runtime_metrics: dict[str, Any] = {}
    runtime_summary: dict[str, Any] = {}
    replay_metadata: dict[str, Any] = {}
    final_state_manager_run_path = ""
    final_batch_report_run_path = ""
    final_state_version = 0
    final_status = "completed_without_state_commit"
    terminal_reason = (
        "max_rounds_reached"
        if normalized_execution_mode == "full_batch"
        else f"{normalized_execution_mode}_completed"
    )
    current_component = "bootstrap"
    dataset_metadata = {
        "source_type": "custom_path" if dataset_cfg.dataset_name.startswith("custom") else "predefined",
        "dataset_path": str(normalized_dataset_path.resolve()),
        "dataset_name": dataset_cfg.dataset_name,
        "dataset_display_name": dataset_cfg.dataset_display_name,
        "label_column": dataset_cfg.label_column,
        "normal_labels": dataset_cfg.normal_labels,
        "attack_labels": dataset_cfg.attack_labels,
        "delimiter": dataset_cfg.delimiter,
        "file_size_bytes": normalized_dataset_path.stat().st_size if normalized_dataset_path.is_file() else 0,
        "is_custom_dataset": dataset_cfg.dataset_name.startswith("custom"),
    }
    ledger = BatchLedger(
        batch_id=normalized_batch_id,
        dataset_path=str(normalized_dataset_path),
        model_name=model_name,
        max_rounds=effective_max_rounds,
        critic_enabled=critic_enabled,
        status="running",
        created_at=created_at,
        semantic_extraction_run_path="",
        initial_investigation_analysis_run_path="",
        initial_state_path=str(artifact_paths["initial_state_path"]),
        initial_state_version=0,
        dataset_metadata=dataset_metadata,
    )

    def _emit_event(event_type: str, **payload: Any) -> None:
        trace_recorder.record(event_type, **payload)

    _emit_event(
        "BATCH_START",
        execution_mode=normalized_execution_mode,
        dataset_path=str(normalized_dataset_path),
        status="running",
    )

    try:
        current_component = "semantic_extraction"
        if _accepts_kwarg(build_initial_semantic_inputs, "dataset_config"):
            semantic_inputs = build_initial_semantic_inputs(
                normalized_dataset_path, normalized_batch_id, dataset_config=dataset_cfg)
        else:
            semantic_inputs = build_initial_semantic_inputs(
                normalized_dataset_path, normalized_batch_id)
        if batch_context_note and isinstance(semantic_inputs.get("partition_context"), dict):
            warnings_list = list(semantic_inputs["partition_context"].get("epistemic_warnings") or [])
            warnings_list.insert(0, str(batch_context_note).strip())
            semantic_inputs["partition_context"]["epistemic_warnings"] = warnings_list
        semantic_bundle = run_semantic_extraction(
            semantic_inputs["overview_summary_min"],
            semantic_inputs["partition_context"],
            llm_callable=_llm_callable_for(
                llm_callables, "semantic_extraction"),
            model_name=model_name,
            temperature=temperature,
            caller_mode=caller_mode,
        )
        _require_component_ok("semantic_extraction", semantic_bundle)
        ledger.semantic_extraction_run_path = _artifact_path(semantic_bundle)
        completed_components.append(current_component)
        _emit_event(
            "SEMANTIC_EXTRACTION_COMPLETE",
            component_run_path=ledger.semantic_extraction_run_path,
            status="completed",
        )

        current_component = "investigation_analysis"
        if _accepts_kwarg(build_initial_analysis_context, "dataset_config"):
            analysis_context_min = build_initial_analysis_context(
                normalized_dataset_path, dataset_config=dataset_cfg)
        else:
            analysis_context_min = build_initial_analysis_context(
                normalized_dataset_path)
        initial_hypothesis_bundle = run_investigation_analysis(
            dict(semantic_bundle.get("parsed_output", {}) or {}),
            analysis_context_min,
            analysis_iteration_context_min={},
            llm_callable=_llm_callable_for(
                llm_callables, "investigation_analysis"),
            model_name=model_name,
            temperature=temperature,
            caller_mode=caller_mode,
        )
        _require_component_ok("investigation_analysis",
                              initial_hypothesis_bundle)
        ledger.initial_investigation_analysis_run_path = _artifact_path(
            initial_hypothesis_bundle)
        completed_components.append(current_component)
        _emit_event(
            "INVESTIGATION_ANALYSIS_COMPLETE",
            component_run_path=ledger.initial_investigation_analysis_run_path,
            status="completed",
        )

        initial_state = init_canonical_batch_state(
            batch_id=normalized_batch_id,
            structural_substrate=dict(
                semantic_bundle.get("parsed_output", {}) or {}),
            hypothesis_set=dict(initial_hypothesis_bundle.get(
                "parsed_output", {}) or {}),
        ).to_dict()
        write_json(artifact_paths["initial_state_path"], initial_state)
        ledger.initial_state_version = int(
            initial_state.get("state_version") or 0)

        current_state = dict(initial_state)
        previous_round_manifest = None
        prior_round_manifests: list[Any] = []
        critic_stop_recommendations: list[dict[str, Any]] = []
        critic_model_name = str(
            normalized_component_model_names.get("critic") or model_name
        )
        ov_summary_min = dict(semantic_inputs.get("overview_summary_min") or {})
        part_cls_meta = dict(ov_summary_min.get("partition_class_summary") or {}) if isinstance(ov_summary_min.get("partition_class_summary"), dict) else {}
        valid_num_feats = [
            str(c) for c in (shared_runtime_dataset or {}).get("valid_numeric_features", []) or []
            if str(c).strip()
        ]
        class_support_meta = dict(
            part_cls_meta.get("class_distribution")
            or part_cls_meta.get("class_counts")
            or {}
        )
        n_rows_meta = (
            part_cls_meta.get("n_rows")
            or part_cls_meta.get("total_rows")
            or (
                sum(int(v) for v in class_support_meta.values() if isinstance(v, (int, float)))
                if class_support_meta
                else None
            )
        )
        dataset_metadata_for_critic: dict[str, Any] = {
            "partition_class_summary": part_cls_meta,
            "is_single_class": bool(part_cls_meta.get("is_single_class", False)),
            "n_rows": n_rows_meta,
            "class_support": class_support_meta,
            "total_columns": len(valid_num_feats) if valid_num_feats else None,
            "overview_columns": len(ov_summary_min.get("features") or []) if isinstance(ov_summary_min.get("features"), list) else None,
            "valid_numeric_features": valid_num_feats,
        }
        terminal_reason = (
            "max_rounds_reached"
            if normalized_execution_mode == "full_batch"
            else f"{normalized_execution_mode}_completed"
        )

        for round_index in range(1, effective_max_rounds + 1):
            round_id = f"round-{round_index:03d}"
            analysis_mode = "initial" if round_index == 1 else "refresh"
            is_final_round = round_index == effective_max_rounds

            current_component = round_id
            round_kwargs: dict[str, Any] = {
                "batch_id": normalized_batch_id,
                "round_id": round_id,
                "round_index": round_index,
                "dataset_path": normalized_dataset_path,
                "semantic_bundle": semantic_bundle,
                "initial_hypothesis_bundle": initial_hypothesis_bundle,
                "analysis_context_min": analysis_context_min,
                "canonical_batch_state": current_state,
                "model_name": model_name,
                "temperature": temperature,
                "selection_budget": selection_budget,
                "max_worker_steps": max_worker_steps,
                "max_worker_retries": max_worker_retries,
                "max_tasks_per_hypothesis": max_tasks_per_hypothesis,
                "max_concurrent_workers": max_concurrent_workers,
                "max_concurrent_hypotheses": max_concurrent_hypotheses,
                "stop_after_phase": stop_after_phase,
                "enable_critic": critic_enabled,
                "is_final_round": is_final_round,
                "llm_callables": llm_callables,
                "caller_mode": caller_mode,
                "analysis_mode": analysis_mode,
                "previous_round_manifest": previous_round_manifest,
            }
            if _accepts_kwarg(execute_round, "dataset_config"):
                round_kwargs["dataset_config"] = dataset_cfg
            if _accepts_kwarg(execute_round, "prior_round_manifests"):
                round_kwargs["prior_round_manifests"] = list(prior_round_manifests)
            if _accepts_kwarg(execute_round, "shared_runtime_dataset"):
                round_kwargs["shared_runtime_dataset"] = shared_runtime_dataset
            if _accepts_kwarg(execute_round, "batch_evidence_store"):
                round_kwargs["batch_evidence_store"] = batch_evidence_store
            if _accepts_kwarg(execute_round, "max_rounds"):
                round_kwargs["max_rounds"] = effective_max_rounds
            if _accepts_kwarg(execute_round, "critic_model_name"):
                round_kwargs["critic_model_name"] = critic_model_name
            if _accepts_kwarg(execute_round, "dataset_metadata"):
                round_kwargs["dataset_metadata"] = dataset_metadata_for_critic
            if _accepts_kwarg(execute_round, "allow_critic_early_stop"):
                round_kwargs["allow_critic_early_stop"] = bool(allow_critic_early_stop)
            round_result = execute_round(**round_kwargs)
            round_manifest = round_result["round_manifest"]
            snapshot_path = artifact_paths["round_manifests_dir"] / \
                f"{round_id}_snapshot.json"
            write_json(snapshot_path, dict(
                round_result.get("frozen_snapshot", {}) or {}))
            round_manifest.frozen_snapshot_path = str(snapshot_path)

            global_aggregation_bundle = dict(
                round_result.get("global_aggregation_bundle", {}) or {})
            if not str(round_manifest.global_aggregation_path or "").strip() and global_aggregation_bundle:
                global_aggregation_artifact_paths = dict(
                    global_aggregation_bundle.get("artifact_paths", {}) or {})
                round_manifest.global_aggregation_path = str(
                    global_aggregation_artifact_paths.get(
                        "parsed_output_path", "") or ""
                )

            ledger.round_manifests.append(round_manifest)
            round_results.append(round_result)
            previous_round_manifest = round_manifest
            prior_round_manifests.append(round_manifest)

            all_aggregation_bundles.extend(
                round_result.get("aggregation_bundles", []))
            all_state_manager_bundles.extend(
                round_result.get("state_manager_bundles", []))
            critic_bundle = dict(round_result.get("critic_bundle", {}) or {})
            if critic_bundle:
                all_critic_bundles.append(critic_bundle)
            stop_rec = round_result.get("critic_stop_recommendation")
            if isinstance(stop_rec, dict):
                critic_stop_recommendations.append(stop_rec)

            if round_result.get("state_manager_bundles"):
                current_state = dict(round_result.get(
                    "updated_batch_state", {}) or current_state)

            if isinstance(current_state, dict):
                known_cols = [
                    str(c) for c in (shared_runtime_dataset or {}).get("valid_numeric_features", []) or []
                ]
                hyp_blob = json.dumps(
                    [
                        {
                            "summary": h.get("summary", ""),
                            "merged_findings": h.get("merged_findings", []),
                        }
                        for h in (current_state.get("interpretive_hypotheses") or [])
                        if isinstance(h, dict)
                    ],
                    ensure_ascii=False,
                )
                priority_feats = {col for col in known_cols if col and col in hyp_blob}
                ov_min = dict(semantic_inputs.get("overview_summary_min") or {})
                ov_records = ov_min.get("evidence_records") if isinstance(ov_min.get("evidence_records"), list) else []
                aux_dist_obs = {
                    str(r.get("evidence_id") or f"aux_{idx}"): str(r.get("observation_text") or "")
                    for idx, r in enumerate(ov_records)
                    if isinstance(r, dict) and r.get("source_name") == "auxiliary_class_distribution" and r.get("observation_text")
                }
                aux_cat_obs = [
                    str(r.get("observation_text") or "")
                    for r in ov_records
                    if isinstance(r, dict) and r.get("source_name") == "auxiliary_categorical_concentration" and r.get("observation_text")
                ]
                part_cls_summary = (
                    dict(ov_min.get("partition_class_summary") or {})
                    if isinstance(ov_min.get("partition_class_summary"), dict)
                    else None
                )
                digest = batch_evidence_store.build_verified_metrics_digest(
                    priority_features=priority_feats or None,
                    partition_class_summary=part_cls_summary or None,
                    auxiliary_class_distribution=aux_dist_obs or None,
                    auxiliary_categorical_concentration=aux_cat_obs or None,
                    max_chars=7500,
                )
                if digest:
                    current_state["verified_metrics_digest"] = digest

            round_terminal_reason = str(
                round_result.get("terminal_reason") or "").strip()
            if (
                not round_terminal_reason
                and normalized_execution_mode == "full_batch"
                and isinstance(current_state, dict)
            ):
                from atlas.components.state_manager.contracts import TERMINAL_HYPOTHESIS_STATUSES

                hyps_now = current_state.get("interpretive_hypotheses") or []
                if hyps_now and all(
                    isinstance(h, dict)
                    and str(h.get("status", "")).strip() in TERMINAL_HYPOTHESIS_STATUSES
                    for h in hyps_now
                ):
                    round_terminal_reason = "all_hypotheses_closed"
            completed_components.append(round_id)
            _emit_event(
                "ROUND_COMPLETE",
                round_id=round_id,
                round_index=round_index,
                status=str(round_manifest.status),
                terminal_reason=round_terminal_reason or "continue",
                hypothesis_count=len(round_manifest.hypothesis_runs),
                worker_count=sum(len(record.worker_run_paths)
                                 for record in round_manifest.hypothesis_runs),
            )
            if round_terminal_reason:
                terminal_reason = round_terminal_reason
                break

        final_state_version = int(current_state.get("state_version") or 0)
        final_status = "completed_without_state_commit"

        if all_state_manager_bundles:
            final_state_manager_bundle = all_state_manager_bundles[-1]
            final_state_manager_run_path = _artifact_path(
                final_state_manager_bundle)
            final_status = "completed"
        elif normalized_execution_mode in {"cognitive_only", "cognitive_workers"}:
            final_status = "completed_partial_runtime"

        completed_at = datetime.now(UTC).isoformat()
        ledger.status = "completed"
        ledger.completed_at = completed_at
        ledger.finalization = FinalizationRecord(
            terminal_reason=terminal_reason,
            final_state_manager_run_path=final_state_manager_run_path,
            final_batch_report_run_path=final_batch_report_run_path,
            final_state_version=final_state_version,
            final_status=final_status,
        )
        finalization_summary = ledger.finalization.to_dict()

        final_audit_critic_run_path = ""
        final_audit_payload: dict[str, Any] | None = None
        final_audit_claim_counts: dict[str, int] = {}
        if critic_enabled and all_state_manager_bundles and normalized_execution_mode == "full_batch":
            last_critic = all_critic_bundles[-1] if all_critic_bundles else {}
            last_critic_payload = dict(last_critic.get("critic_observations_payload") or {})
            if last_critic_payload.get("mode") == "final_audit":
                final_audit_payload = last_critic_payload
                final_audit_critic_run_path = _artifact_path(last_critic)
                final_audit_claim_counts = dict(
                    dict(last_critic.get("runtime_metrics") or {}).get("claim_counts") or {}
                )
            elif terminal_reason in {"all_hypotheses_closed", "critic_converged", "critic_plateau", "critic_stop_early"}:
                try:
                    from atlas.components.critic.runner import run_critic as _run_final_critic
                    final_sm = all_state_manager_bundles[-1]
                    fa_bundle = _run_final_critic(
                        final_sm,
                        llm_callable=_llm_callable_for(llm_callables, "critic"),
                        model_name=critic_model_name,
                        temperature=temperature,
                        caller_mode=caller_mode,
                        is_final_round=True,
                        critic_mode="final_audit",
                        batch_evidence_store=batch_evidence_store,
                        dataset_metadata=dataset_metadata_for_critic,
                    )
                    if dict(fa_bundle.get("component_run") or {}).get("validation_ok"):
                        all_critic_bundles.append(fa_bundle)
                        final_audit_payload = dict(fa_bundle.get("critic_observations_payload") or {})
                        final_audit_critic_run_path = _artifact_path(fa_bundle)
                        final_audit_claim_counts = dict(
                            dict(fa_bundle.get("runtime_metrics") or {}).get("claim_counts") or {}
                        )
                except Exception as exc:  # noqa: BLE001
                    warnings.append(f"Final-audit critic skipped after error: {exc}")

        runtime_metrics = {
            "batch_id": normalized_batch_id,
            "model_name": model_name,
            "critic_model_name": critic_model_name,
            "duration_ms": round((perf_counter() - start_time) * 1000.0, 3),
            "round_count": len(ledger.round_manifests),
            "analysis_refresh_count": len(
                [manifest for manifest in ledger.round_manifests if manifest.analysis_mode == "refresh"]
            ),
            "execution_mode": normalized_execution_mode,
            "final_state_version": final_state_version,
            "critic_run_count": len(all_critic_bundles),
            "allow_critic_early_stop": bool(allow_critic_early_stop),
            "critic_stop_recommendations": critic_stop_recommendations,
            "final_audit_critic_run_path": final_audit_critic_run_path,
            "final_audit_claim_counts": final_audit_claim_counts,
            "final_report_committed": False,
            "status": ledger.status,
            "terminal_reason": terminal_reason,
            "completed_component_count": len(completed_components),
            "failed_component_count": len(failed_components),
            "warning_count": len(warnings),
            "error_count": len(errors),
            "api_usage": usage_collector.summary(),
            "memory_telemetry": batch_evidence_store.telemetry_summary(),
            "schema_version": SCHEMA_VERSION,
        }
        component_run = {
            "component": "phase3a_runtime",
            "created_at": created_at,
            "completed_at": completed_at,
            "schema_version": SCHEMA_VERSION,
            "batch_id": normalized_batch_id,
            "status": ledger.status,
            "final_status": final_status,
            "terminal_reason": terminal_reason,
            "validation_ok": True,
            "execution_mode": normalized_execution_mode,
            "final_state_version": final_state_version,
            "round_count": len(ledger.round_manifests),
            "model_name": model_name,
            "critic_enabled": critic_enabled,
            "caller_mode": caller_mode,
            "completed_components": completed_components,
            "failed_components": failed_components,
            "warnings": warnings,
            "errors": errors,
        }
        replay_metadata = {
            "fresh_execution": True,
            "schema_version": SCHEMA_VERSION,
        }
        runtime_summary = {
            "run_id": Path(str(artifact_paths["run_dir"])).name,
            "batch_id": normalized_batch_id,
            "mode": normalized_execution_mode,
            "status": ledger.status,
            "final_status": final_status,
            "terminal_reason": terminal_reason,
            "completed_components": list(completed_components),
            "failed_components": list(failed_components),
            "warnings": list(warnings),
            "errors": list(errors),
            "round_count": len(ledger.round_manifests),
            "partial_round_manifest_ids": [
                m.round_id for m in ledger.round_manifests if m.status == "failed"
            ],
            "final_state_version": final_state_version,
        }
        run_manifest = {
            "run_id": Path(str(artifact_paths["run_dir"])).name,
            "batch_id": normalized_batch_id,
            "mode": normalized_execution_mode,
            "status": ledger.status,
            "start_time": created_at,
            "end_time": completed_at,
            "dataset": str(normalized_dataset_path),
            "completed_components": list(completed_components),
            "failed_components": list(failed_components),
            "warnings": list(warnings),
            "errors": list(errors),
        }
        persisted_paths = save_phase3a_runtime_artifacts(
            artifact_paths=artifact_paths,
            component_run=component_run,
            batch_ledger=ledger,
            initial_runtime_context=initial_runtime_context,
            finalization_summary=finalization_summary,
            runtime_metrics=runtime_metrics,
            replay_metadata=replay_metadata,
            runtime_summary=runtime_summary,
            run_manifest=run_manifest,
        )

        final_batch_report_bundle: dict[str, Any] | None = None
        if (
            normalized_execution_mode == "full_batch"
            and ledger.status == "completed"
            and final_status == "completed"
        ):
            try:
                final_canonical_state = (
                    current_state
                    if isinstance(current_state, CanonicalBatchState)
                    else CanonicalBatchState.from_dict(current_state)
                )
                partition_name = normalized_dataset_path.name
                dataset_cfg = dataset_config or infer_dataset_config(normalized_dataset_path)
                report_model = str(
                    (component_model_names or {}).get("final_batch_report") or model_name
                )
                report_llm_callable = _llm_callable_for(
                    llm_callables, "final_batch_report"
                )
                if caller_mode == "test" and report_llm_callable is None:
                    report_llm_callable = lambda prompt: "# Final Audit Report\n\nAutomated test report."

                report_kwargs: dict[str, Any] = {
                    "final_state": final_canonical_state,
                    "partition_name": partition_name,
                    "llm_callable": report_llm_callable,
                    "model_name": report_model,
                    "temperature": temperature,
                    "log_dir": log_dir,
                    "dataset_config": dataset_cfg,
                }
                if final_audit_payload is not None and _accepts_kwarg(run_final_batch_report, "critic_final_audit"):
                    report_kwargs["critic_final_audit"] = final_audit_payload
                final_batch_report_bundle = run_final_batch_report(**report_kwargs)
                report_path = (
                    final_batch_report_bundle.get("artifact_paths", {}).get(
                        "report_path"
                    )
                )
                if report_path:
                    final_batch_report_run_path = str(report_path)
                    ledger.finalization.final_batch_report_run_path = final_batch_report_run_path
                    finalization_summary = ledger.finalization.to_dict()
                    runtime_metrics["final_report_committed"] = True
                    runtime_metrics["api_usage"] = usage_collector.summary()
                    persisted_paths["final_report_path"] = str(report_path)
                    persisted_paths["final_batch_report_run_dir"] = str(
                        final_batch_report_bundle.get("artifact_paths", {}).get(
                            "run_dir", ""
                        )
                    )
                    component_run_file = Path(persisted_paths["component_run_path"])
                    if component_run_file.is_file():
                        comp_data = load_json(component_run_file)
                        comp_data.setdefault("artifact_paths", {})[
                            "final_report_path"
                        ] = str(report_path)
                        write_json(component_run_file, comp_data)
                    run_manifest_file = Path(persisted_paths["run_manifest_path"])
                    if run_manifest_file.is_file():
                        man_data = load_json(run_manifest_file)
                        man_data.setdefault("artifact_paths", {})[
                            "final_report_path"
                        ] = str(report_path)
                        write_json(run_manifest_file, man_data)
                    metrics_file = Path(persisted_paths.get("runtime_metrics_path", ""))
                    if metrics_file.is_file():
                        write_json(metrics_file, runtime_metrics)
                    finalization_file = Path(persisted_paths.get("finalization_summary_path", ""))
                    if finalization_file.is_file():
                        write_json(finalization_file, finalization_summary)
                    ledger_file = Path(persisted_paths.get("batch_ledger_path", ""))
                    if ledger_file.is_file():
                        write_json(ledger_file, ledger.to_dict())
                completed_components.append("final_batch_report")
            except Exception as report_exc:
                # Report failure must not abort a successful batch
                warnings.append({
                    "component": "final_batch_report",
                    "error": str(report_exc),
                })

        round_report_bundle: dict[str, Any] | None = None
        if (
            normalized_execution_mode == "full_round"
            and ledger.status == "completed"
            and final_status == "completed"
            and round_results
        ):
            try:
                latest_round_result = round_results[-1]
                latest_manifest = latest_round_result.get("round_manifest")
                latest_snapshot = latest_round_result.get("frozen_snapshot")
                final_canonical_state = (
                    current_state
                    if isinstance(current_state, CanonicalBatchState)
                    else CanonicalBatchState.from_dict(current_state)
                )
                partition_name = normalized_dataset_path.name
                dataset_cfg = dataset_config or infer_dataset_config(normalized_dataset_path)
                round_report_model = str(
                    (component_model_names or {}).get("round_report")
                    or (component_model_names or {}).get("final_batch_report")
                    or model_name
                )
                round_report_llm_callable = (
                    _llm_callable_for(llm_callables, "round_report")
                    or _llm_callable_for(llm_callables, "final_batch_report")
                )
                if caller_mode == "test" and round_report_llm_callable is None:
                    round_report_llm_callable = lambda prompt: "# Round Report\n\nAutomated test report."

                round_id = getattr(latest_manifest, "round_id", "round-001") if latest_manifest else "round-001"
                round_manifest_file = artifact_paths["round_manifests_dir"] / f"{round_id}.json"

                round_report_bundle = run_round_report(
                    round_manifest=latest_manifest,
                    frozen_snapshot=latest_snapshot,
                    canonical_state=final_canonical_state,
                    dataset_path=normalized_dataset_path,
                    dataset_config=dataset_cfg,
                    round_bundles=latest_round_result,
                    round_manifest_path=str(round_manifest_file) if round_manifest_file.is_file() else None,
                    batch_evidence_store=batch_evidence_store,
                    llm_callable=round_report_llm_callable,
                    model_name=round_report_model,
                    temperature=temperature,
                    log_dir=log_dir,
                )
                r_report_path = (
                    round_report_bundle.get("artifact_paths", {}).get("report_path")
                )
                if r_report_path:
                    persisted_paths["round_report_path"] = str(r_report_path)
                    persisted_paths["round_report_run_dir"] = str(
                        round_report_bundle.get("artifact_paths", {}).get("run_dir", "")
                    )
                    component_run_file = Path(persisted_paths["component_run_path"])
                    if component_run_file.is_file():
                        comp_data = load_json(component_run_file)
                        comp_data.setdefault("artifact_paths", {})[
                            "round_report_path"
                        ] = str(r_report_path)
                        write_json(component_run_file, comp_data)
                    run_manifest_file = Path(persisted_paths["run_manifest_path"])
                    if run_manifest_file.is_file():
                        man_data = load_json(run_manifest_file)
                        man_data.setdefault("artifact_paths", {})[
                            "round_report_path"
                        ] = str(r_report_path)
                        write_json(run_manifest_file, man_data)
                completed_components.append("round_report")
            except Exception as round_report_exc:
                # Report failure must not abort a successful round
                warnings.append({
                    "component": "round_report",
                    "error": str(round_report_exc),
                })

        _emit_event(
            "BATCH_COMPLETE",
            status=ledger.status,
            final_status=final_status,
            terminal_reason=terminal_reason,
        )
        final_api_usage = usage_collector.summary()
        memory_telemetry = batch_evidence_store.telemetry_summary()
        runtime_metrics["api_usage"] = final_api_usage
        runtime_metrics["memory_telemetry"] = memory_telemetry
        runtime_summary["api_usage"] = final_api_usage
        runtime_summary["memory_telemetry"] = memory_telemetry
        metrics_file = Path(persisted_paths["runtime_metrics_path"])
        if metrics_file.is_file():
            write_json(metrics_file, runtime_metrics)
        summary_file = Path(persisted_paths["runtime_summary_path"])
        if summary_file.is_file():
            write_json(summary_file, runtime_summary)
        phase_message("batch", "COMPLETE", batch_id=normalized_batch_id)
        phase_end("batch", elapsed_s=perf_counter() -
                  batch_start_time, batch_id=normalized_batch_id)

        return {
            "component_run": component_run,
            "artifact_paths": persisted_paths,
            "batch_ledger": ledger,
            "initial_runtime_context": initial_runtime_context,
            "initial_state": initial_state,
            "semantic_extraction_bundle": semantic_bundle,
            "initial_investigation_analysis_bundle": initial_hypothesis_bundle,
            "round_results": round_results,
            "final_batch_report_bundle": final_batch_report_bundle,
            "round_report_bundle": round_report_bundle,
            "finalization_summary": finalization_summary,
            "runtime_metrics": runtime_metrics,
            "runtime_summary": runtime_summary,
            "replay_metadata": replay_metadata,
        }
    except Exception as exc:  # noqa: BLE001
        partial_manifest = getattr(exc, "partial_round_manifest", None)
        if isinstance(partial_manifest, RoundManifest):
            if not any(m.round_id == partial_manifest.round_id for m in ledger.round_manifests):
                ledger.round_manifests.append(partial_manifest)
        error_payload = {
            "type": type(exc).__name__,
            "message": str(exc),
        }
        errors.append(error_payload)
        if current_component not in failed_components:
            failed_components.append(current_component)

        completed_at = datetime.now(UTC).isoformat()
        ledger.status = "failed"
        ledger.completed_at = completed_at
        ledger.finalization = FinalizationRecord(
            terminal_reason="runtime_error",
            final_state_manager_run_path=final_state_manager_run_path,
            final_batch_report_run_path=final_batch_report_run_path,
            final_state_version=final_state_version,
            final_status="failed",
        )
        finalization_summary = ledger.finalization.to_dict()

        runtime_metrics = {
            "batch_id": normalized_batch_id,
            "model_name": model_name,
            "duration_ms": round((perf_counter() - start_time) * 1000.0, 3),
            "round_count": len(ledger.round_manifests),
            "analysis_refresh_count": len(
                [manifest for manifest in ledger.round_manifests if manifest.analysis_mode == "refresh"]
            ),
            "execution_mode": normalized_execution_mode,
            "final_state_version": final_state_version,
            "critic_run_count": len(all_critic_bundles),
            "final_report_committed": False,
            "status": ledger.status,
            "terminal_reason": "runtime_error",
            "failed_component": current_component,
            "completed_component_count": len(completed_components),
            "failed_component_count": len(failed_components),
            "warning_count": len(warnings),
            "error_count": len(errors),
            "api_usage": usage_collector.summary(),
            "memory_telemetry": batch_evidence_store.telemetry_summary(),
            "schema_version": SCHEMA_VERSION,
        }
        component_run = {
            "component": "phase3a_runtime",
            "created_at": created_at,
            "completed_at": completed_at,
            "schema_version": SCHEMA_VERSION,
            "batch_id": normalized_batch_id,
            "status": ledger.status,
            "final_status": "failed",
            "terminal_reason": "runtime_error",
            "validation_ok": False,
            "execution_mode": normalized_execution_mode,
            "final_state_version": final_state_version,
            "round_count": len(ledger.round_manifests),
            "model_name": model_name,
            "critic_enabled": critic_enabled,
            "caller_mode": caller_mode,
            "completed_components": completed_components,
            "failed_components": failed_components,
            "warnings": warnings,
            "errors": errors,
            "error": error_payload,
        }
        replay_metadata = {
            "fresh_execution": True,
            "schema_version": SCHEMA_VERSION,
            "failure": True,
        }
        runtime_summary = {
            "run_id": Path(str(artifact_paths["run_dir"])).name,
            "batch_id": normalized_batch_id,
            "mode": normalized_execution_mode,
            "status": ledger.status,
            "final_status": "failed",
            "terminal_reason": "runtime_error",
            "completed_components": list(completed_components),
            "failed_components": list(failed_components),
            "warnings": list(warnings),
            "errors": list(errors),
            "round_count": len(ledger.round_manifests),
            "partial_round_manifest_ids": [
                m.round_id for m in ledger.round_manifests if m.status == "failed"
            ],
            "final_state_version": final_state_version,
            "error": error_payload,
        }
        run_manifest = {
            "run_id": Path(str(artifact_paths["run_dir"])).name,
            "batch_id": normalized_batch_id,
            "mode": normalized_execution_mode,
            "status": ledger.status,
            "start_time": created_at,
            "end_time": completed_at,
            "dataset": str(normalized_dataset_path),
            "completed_components": list(completed_components),
            "failed_components": list(failed_components),
            "warnings": list(warnings),
            "errors": list(errors),
        }
        persisted_paths = save_phase3a_runtime_artifacts(
            artifact_paths=artifact_paths,
            component_run=component_run,
            batch_ledger=ledger,
            initial_runtime_context=initial_runtime_context,
            finalization_summary=finalization_summary,
            runtime_metrics=runtime_metrics,
            replay_metadata=replay_metadata,
            runtime_summary=runtime_summary,
            run_manifest=run_manifest,
        )

        exception("batch", exc)
        _emit_event(
            "BATCH_FAILED",
            status=ledger.status,
            failed_component=current_component,
            error=error_payload,
        )
        phase_message(
            "batch",
            "FAILED",
            batch_id=normalized_batch_id,
            error=error_payload["message"],
        )
        phase_end("batch", elapsed_s=perf_counter() -
                  batch_start_time, batch_id=normalized_batch_id)

        return {
            "component_run": component_run,
            "artifact_paths": persisted_paths,
            "batch_ledger": ledger,
            "initial_runtime_context": initial_runtime_context,
            "initial_state": initial_state,
            "semantic_extraction_bundle": semantic_bundle,
            "initial_investigation_analysis_bundle": initial_hypothesis_bundle,
            "round_results": round_results,
            "finalization_summary": finalization_summary,
            "runtime_metrics": runtime_metrics,
            "runtime_summary": runtime_summary,
            "replay_metadata": replay_metadata,
        }
    finally:
        unregister_usage_listener(usage_collector.record)
        unregister_listener(trace_recorder.handle_instrumentation_event)
