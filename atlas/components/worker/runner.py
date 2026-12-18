"""Execution wrapper for the Phase 3A Worker component."""

from __future__ import annotations

from datetime import UTC, datetime
import re
from time import perf_counter
from typing import Any, Callable

from atlas.data_io.dataset_config import resolve_dataset_config
from atlas.components.worker.contracts import canonical_action_signature
from atlas.tools.registry import get_tool_capability_records
from atlas.utils.openai_response import build_responses_create_kwargs, extract_response_text
from atlas.components.worker.contracts import SCHEMA_VERSION, build_worker_output
from atlas.components.worker.context_resolver import build_local_context_records
from atlas.components.worker.execution_adapter import build_action_tool_map, execute_worker_action, prepare_worker_dataset
from atlas.components.worker.prompt_builder import build_worker_prompt
from atlas.components.worker.parser import parse_worker_step_response
from atlas.components.worker.runtime_artifacts import build_worker_artifact_paths, save_worker_artifacts
from atlas.components.worker.validator import (
    validate_worker_output,
    validate_worker_result,
    validate_worker_runtime_refs,
    validate_worker_step_decision,
    validate_worker_task,
)
from atlas.runtime.instrumentation import phase_start, phase_end, validation_result, worker_step, exception, phase_message


WorkerCallable = Callable[[str], str]
_CALL_SUFFIX_PATTERN = re.compile(r"(\d+_call_\d+)$")


def _reconcile_worker_evidence_refs(
    candidate_worker_result: dict[str, Any],
    known_evidence_refs: set[str],
) -> tuple[dict[str, Any], list[str]]:
    """Deterministically resolve unambiguous call-suffix typos or prune stray refs when valid refs remain."""
    raw_refs = candidate_worker_result.get("evidence_refs")
    if not isinstance(raw_refs, list) or not known_evidence_refs:
        return candidate_worker_result, []
    valid_emitted = [r for r in raw_refs if isinstance(r, str) and r.strip() in known_evidence_refs]
    if not valid_emitted:
        return candidate_worker_result, []

    reconciled: list[str] = []
    notes: list[str] = []
    for ref in raw_refs:
        if not isinstance(ref, str) or not ref.strip():
            continue
        cleaned = ref.strip()
        if cleaned in known_evidence_refs:
            reconciled.append(cleaned)
            continue
        match = _CALL_SUFFIX_PATTERN.search(cleaned)
        if match:
            matches = [k for k in known_evidence_refs if k.endswith(f"_{match.group(1)}")]
            if len(matches) == 1:
                reconciled.append(matches[0])
                notes.append(f"{cleaned}->{matches[0]}")
                continue
        notes.append(f"dropped:{cleaned}")

    reconciled = list(dict.fromkeys(reconciled))
    if not notes or not reconciled:
        return candidate_worker_result, []
    updated = dict(candidate_worker_result)
    updated["evidence_refs"] = reconciled
    return updated, notes


def _collect_discovered_partner_features(
    tool_events: list[dict[str, Any]],
    *,
    max_count: int = 2,
) -> list[str]:
    """Extract up to `max_count` partner features surfaced by prior tool calls."""
    discovered: list[str] = []
    seen: set[str] = set()
    for event in tool_events:
        if not isinstance(event, dict) or not event.get("execution_ok"):
            continue
        raw_out = event.get("raw_tool_output") if isinstance(event.get("raw_tool_output"), dict) else {}
        meta = raw_out.get("meta") if isinstance(raw_out.get("meta"), dict) else {}
        tool_result = event.get("tool_result") if isinstance(event.get("tool_result"), dict) else {}
        observations = tool_result.get("observations") if isinstance(tool_result.get("observations"), dict) else {}
        metrics = observations.get("metrics") if isinstance(observations.get("metrics"), dict) else {}

        candidates = [
            meta.get("feature_2"),
            metrics.get("top_partner"),
        ]
        for cand in candidates:
            if isinstance(cand, str) and cand.strip() and cand.strip() not in seen:
                seen.add(cand.strip())
                discovered.append(cand.strip())
                if len(discovered) >= max_count:
                    return discovered
    return discovered


def _step_mode(current_step: int, max_steps: int) -> str:
    if current_step >= max_steps:
        return "final_synthesis"
    if current_step in {1, 2}:
        return "reasoning_only"
    if current_step % 2 == 1:
        return "action_window"
    return "reasoning_only"


def _allowed_decisions_for_step(current_step: int, max_steps: int) -> set[str]:
    step_mode = _step_mode(current_step, max_steps)
    if step_mode == "reasoning_only":
        return {"continue"}
    if step_mode == "action_window":
        return {"continue", "action"}
    return {"finish"}


def _report_error(field: str, message: str) -> dict[str, Any]:
    return {"ok": False, "errors": [{"field": field, "message": message}], "warnings": []}


def _build_openai_worker_callable(
    model_name: str,
    temperature: float = 0.0,
) -> WorkerCallable:
    def _call_llm(prompt_text: str) -> str:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "OpenAI package is not installed. Install 'openai' to run worker."
            ) from exc

        client = OpenAI()
        response = client.responses.create(
            **build_responses_create_kwargs(
                model_name=model_name,
                prompt_text=prompt_text,
                temperature=temperature,
            )
        )
        return extract_response_text(response)

    return _call_llm


def _build_action_guidance(
    allowed_actions: list[str],
    capability_records: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    guidance: list[dict[str, Any]] = []
    for tool_name, record in capability_records.items():
        action_class = str(record.get("epistemic_role") or "").strip()
        if action_class not in allowed_actions:
            continue
        guidance.append(
            {
                "action_class": action_class,
                "supported_scopes": list(record.get("supported_scopes") or []),
                "required_inputs": list(record.get("required_inputs") or []),
                "boundedness_notes": str(record.get("boundedness_notes") or ""),
            }
        )
    guidance.sort(key=lambda item: item["action_class"])
    return guidance


def _build_runtime_local_context_index(local_context_records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        str(record.get("context_ref") or "").strip(): dict(record)
        for record in local_context_records
        if isinstance(record, dict) and str(record.get("context_ref") or "").strip()
    }


def _count_remaining_novel_actions(
    *,
    allowed_actions: list[str],
    scoped_features: set[str],
    executed_signatures: set[tuple[str, str, str]],
    batch_prior_signatures: set[tuple[str, str, str]],
) -> int:
    """Deterministically estimate remaining untried canonical actions in local task scope."""
    covered = executed_signatures | batch_prior_signatures
    covered_sym = {(sig[0], sig[1]) for sig in covered} | {
        (sig[0], sig[2]) for sig in covered if sig[0] == "relation_verification" and sig[2]
    }
    remaining = 0
    for ac in allowed_actions:
        if ac in {"duplication_verification", "order_structure_verification"}:
            sig = canonical_action_signature(ac, "__dataset__", None)
            if sig not in covered:
                remaining += 1
        elif ac == "subgroup_stratification_verification":
            targets = scoped_features or {"__auxiliary__"}
            for feat in targets:
                if (ac, feat) not in covered_sym:
                    remaining += 1
        elif ac in {"relation_verification", "conditional_contribution_verification"}:
            for feat in scoped_features:
                if (ac, feat) not in covered_sym:
                    remaining += 1
        else:
            for feat in scoped_features:
                sig = canonical_action_signature(ac, feat, None)
                if sig not in covered:
                    remaining += 1
    return remaining


def run_worker(
    worker_task: dict[str, Any],
    worker_runtime_refs: dict[str, Any],
    *,
    batch_id: str,
    round_id: str,
    llm_callable: WorkerCallable | None = None,
    model_name: str = "gpt-4.1-mini",
    temperature: float = 0.0,
    log_dir: str | None = None,
    replay_of: str | None = None,
    caller_mode: str = "cli",
    investigation_memory: dict[str, Any] | None = None,
    step_protocol: str = "adaptive",
    shared_runtime_dataset: dict[str, Any] | None = None,
    batch_evidence_store: Any | None = None,
) -> dict[str, Any]:
    raw_worker_task = worker_task if isinstance(worker_task, dict) else {}
    raw_worker_runtime_refs = worker_runtime_refs if isinstance(
        worker_runtime_refs, dict) else {}
    normalized_batch_id = str(
        batch_id or "unknown_batch").strip() or "unknown_batch"
    normalized_round_id = str(
        round_id or "unknown_round").strip() or "unknown_round"
    task_id = str(raw_worker_task.get("task_id")
                  or "unknown_task").strip() or "unknown_task"
    hypothesis_id = str(raw_worker_task.get("hypothesis_id")
                        or "unknown_hypothesis").strip() or "unknown_hypothesis"

    capability_records = get_tool_capability_records()
    known_action_classes = {
        str(record.get("epistemic_role") or "").strip()
        for record in capability_records.values()
        if str(record.get("epistemic_role") or "").strip()
    }
    task_validation = validate_worker_task(
        raw_worker_task, known_action_classes=known_action_classes)
    runtime_refs_validation = validate_worker_runtime_refs(
        raw_worker_runtime_refs,
        expected_local_context_refs=set(
            raw_worker_task.get("local_context_refs") or []),
    )
    action_map_validation = build_action_tool_map(
        list(raw_worker_task.get("allowed_actions") or []),
        capability_records,
    )

    prompt_snapshots: list[dict[str, Any]] = []
    raw_model_responses: list[dict[str, Any]] = []
    parsed_steps: list[dict[str, Any]] = []
    tool_events: list[dict[str, Any]] = []
    retry_events: list[dict[str, Any]] = []
    failure_events: list[dict[str, Any]] = []
    final_result_validation: dict[str, Any] = _report_error(
        "worker_result", "worker_result was not produced.")
    output_validation: dict[str, Any] = _report_error(
        "worker_output", "worker_output was not produced.")

    dataset_handles = raw_worker_runtime_refs.get(
        "dataset_handles") if isinstance(raw_worker_runtime_refs, dict) else {}
    semantic_substrate = {}
    if isinstance(dataset_handles, dict) and isinstance(dataset_handles.get("semantic_substrate"), dict):
        semantic_substrate = dict(
            dataset_handles.get("semantic_substrate") or {})
    local_context_records = build_local_context_records(
        semantic_substrate,
        list(raw_worker_task.get("local_context_refs") or []),
    )
    budget_rules = dict(raw_worker_runtime_refs.get("budget_rules") or {
    }) if isinstance(raw_worker_runtime_refs, dict) else {}
    local_context_index = _build_runtime_local_context_index(
        local_context_records)
    action_guidance = _build_action_guidance(
        list(raw_worker_task.get("allowed_actions") or []), capability_records)
    worker_result: dict[str, Any] = {}
    worker_output: dict[str, Any] = {}
    runtime_dataset: dict[str, Any] | None = None
    termination_cause = "validation_failed"
    steps_used = 0
    retries_used = 0

    start_time = perf_counter()
    phase_start("worker", batch_id=normalized_batch_id,
                round_id=normalized_round_id, task_id=task_id, hypothesis_id=hypothesis_id)
    if task_validation["ok"] and runtime_refs_validation["ok"] and action_map_validation["ok"]:
        dataset_path = str(raw_worker_runtime_refs.get(
            "dataset_handles", {}).get("dataset_path") or "")
        raw_dataset_config = raw_worker_runtime_refs.get(
            "dataset_handles", {}).get("dataset_config")
        try:
            dataset_config = resolve_dataset_config(raw_dataset_config)
            if shared_runtime_dataset is not None:
                runtime_dataset = shared_runtime_dataset
            else:
                runtime_dataset = prepare_worker_dataset(dataset_path, config=dataset_config)
            callable_to_use = llm_callable or _build_openai_worker_callable(
                model_name, temperature)
            max_steps = int(budget_rules.get("max_steps", 0) or 0)
            max_retries = int(budget_rules.get("max_retries", 0) or 0)
            final_result_ready = False

            active_memory: dict[str, Any] = dict(investigation_memory or {})
            candidate_targets: list[str] = []
            for rec in local_context_records:
                if not isinstance(rec, dict):
                    continue
                for fname in rec.get("feature_names") or []:
                    fname_str = str(fname or "").strip()
                    if fname_str and fname_str != "__dataset__" and fname_str not in candidate_targets:
                        candidate_targets.append(fname_str)
            if not active_memory.get("high_priority_targets") and candidate_targets:
                active_memory["high_priority_targets"] = candidate_targets[:5]
            if not active_memory.get("remaining_targets") and not active_memory.get("verified_targets") and candidate_targets:
                active_memory["remaining_targets"] = list(candidate_targets)
            active_memory.setdefault("verified_targets", [])
            prior_reasoning_notes: list[str] = []
            executed_signatures: set[tuple[str, str, str]] = set()
            failed_signature_attempts: dict[tuple[str, str, str], int] = {}
            terminal_error_codes = {
                "INSUFFICIENT_VARIANCE",
                "INSUFFICIENT_RELATION_DATA",
                "INSUFFICIENT_CONDITIONING_FEATURES",
                "INVALID_FEATURE",
                "INVALID_ACTION",
                "DATASET_VALIDATION_ERROR",
                "TOOL_DISABLED",
            }
            last_step_new_signals = 0
            allowed_action_list = list(raw_worker_task.get("allowed_actions") or [])
            allowed_action_set = set(allowed_action_list)
            use_adaptive = step_protocol == "adaptive"
            forced_synthesis_attempted = False
            force_final_synthesis_next = False
            consecutive_duplicate_only_steps = 0

            step_index = 0
            while True:
                step_index += 1
                is_forced_recovery = force_final_synthesis_next
                force_final_synthesis_next = False
                if not is_forced_recovery and step_index > max_steps:
                    break
                steps_used = step_index
                attempt_index = 0
                repair_note: str | None = None
                prior_response: str | None = None

                discovered_now = _collect_discovered_partner_features(tool_events, max_count=4)
                scoped_features = set(candidate_targets) | set(discovered_now)
                batch_prior_facts: list[str] = []
                batch_prior_call_ids: set[str] = set()
                batch_prior_signatures: set[tuple[str, str, str]] = set()
                local_call_ids_now = {
                    str(event.get("call_id", "")).strip()
                    for event in tool_events
                    if str(event.get("call_id", "")).strip()
                }
                if batch_evidence_store is not None:
                    (
                        batch_prior_facts,
                        batch_prior_call_ids,
                        batch_prior_signatures,
                    ) = batch_evidence_store.project_for_worker(
                        target_features=scoped_features,
                        allowed_actions=allowed_action_set,
                        high_priority_targets=list(active_memory.get("high_priority_targets") or []),
                        exclude_call_ids=local_call_ids_now,
                        max_lines=12,
                        max_chars=1500,
                    )

                remaining_novel = _count_remaining_novel_actions(
                    allowed_actions=allowed_action_list,
                    scoped_features=scoped_features,
                    executed_signatures=executed_signatures,
                    batch_prior_signatures=set(),
                )
                has_evidence = bool(tool_events) or bool(batch_prior_call_ids)

                if is_forced_recovery:
                    step_mode = "final_synthesis"
                    allowed_decisions = {"finish"}
                    known_refs_sorted = sorted(
                        {
                            str(event.get("call_id", "")).strip()
                            for event in tool_events
                            if str(event.get("call_id", "")).strip()
                        }
                        | set(batch_prior_call_ids)
                    )
                    repair_note = (
                        "Previous step could not execute additional actions. "
                        "Return decision='finish' now summarizing only the evidence already collected. "
                        f"Valid evidence_refs you may cite: {known_refs_sorted}."
                    )
                elif use_adaptive:
                    if step_index >= max_steps:
                        step_mode = "final_synthesis"
                        allowed_decisions = {"finish"}
                    elif remaining_novel == 0 and bool(tool_events):
                        step_mode = "final_synthesis"
                        allowed_decisions = {"finish"}
                    elif step_index == 1:
                        step_mode = "initial_plan_and_acquire"
                        allowed_decisions = {"action"}
                    else:
                        step_mode = "iterative_verification"
                        allowed_decisions = {"action", "finish"}
                else:
                    step_mode = _step_mode(step_index, max_steps)
                    allowed_decisions = _allowed_decisions_for_step(
                        step_index, max_steps)

                task_progress_state = {
                    "current_step": step_index,
                    "max_steps": max_steps,
                    "step_mode": step_mode,
                    "remaining_targets": list(active_memory.get("remaining_targets") or []),
                    "remaining_novel_actions": remaining_novel,
                    "local_tool_calls": len(tool_events),
                    "batch_prior_facts_count": len(batch_prior_facts),
                    "last_step_new_signals": last_step_new_signals,
                    "stop_conditions": list(raw_worker_task.get("stop_conditions") or []),
                }

                # Instrument worker step start
                worker_step("worker", task_id=task_id, step=step_index,
                            mode=step_mode, attempt=attempt_index)

                while True:
                    prompt_text = build_worker_prompt(
                        batch_id=normalized_batch_id,
                        round_id=normalized_round_id,
                        worker_task=raw_worker_task,
                        local_context_records=local_context_records,
                        action_guidance=action_guidance,
                        tool_events=tool_events,
                        budget_rules=budget_rules,
                        current_step=step_index,
                        repair_note=repair_note,
                        prior_response=prior_response,
                        investigation_memory=active_memory,
                        step_protocol=step_protocol,
                        step_mode_override=step_mode,
                        batch_prior_facts=batch_prior_facts,
                        batch_prior_call_ids=batch_prior_call_ids,
                        task_progress_state=task_progress_state,
                    )
                    if batch_evidence_store is not None:
                        batch_evidence_store.record_prompt_chars("worker", len(prompt_text))
                    prompt_snapshots.append(
                        {
                            "step_index": step_index,
                            "step_mode": step_mode,
                            "attempt_index": attempt_index,
                            "repair_note": repair_note,
                            "prompt_text": prompt_text,
                        }
                    )
                    raw_response_text = str(callable_to_use(prompt_text) or "")
                    raw_model_responses.append(
                        {
                            "step_index": step_index,
                            "step_mode": step_mode,
                            "attempt_index": attempt_index,
                            "raw_response_text": raw_response_text,
                        }
                    )

                    try:
                        parsed_step = parse_worker_step_response(
                            raw_response_text)
                    except ValueError as exc:
                        message = str(exc)
                        failure_events.append(
                            {
                                "step_index": step_index,
                                "attempt_index": attempt_index,
                                "failure_kind": "parse_error",
                                "message": message,
                            }
                        )
                        # Instrument parse validation failure
                        validation_result("worker", {"ok": False, "errors": [{"field": "raw_response", "message": message}]},
                                          batch_id=normalized_batch_id, round_id=normalized_round_id, task_id=task_id, hypothesis_id=hypothesis_id)
                        if attempt_index < max_retries:
                            attempt_index += 1
                            retries_used += 1
                            repair_note = message
                            prior_response = raw_response_text
                            retry_events.append(
                                {
                                    "step_index": step_index,
                                    "attempt_index": attempt_index,
                                    "reason": message,
                                    "retry_kind": "parse_repair",
                                }
                            )
                            continue
                        termination_cause = "parse_failure"
                        break

                    step_validation = validate_worker_step_decision(
                        parsed_step,
                        allowed_actions=allowed_action_set,
                        known_context_refs=set(local_context_index.keys()),
                        allowed_decisions=allowed_decisions,
                        require_reasoning=step_mode != "final_synthesis",
                        prior_action_signatures=executed_signatures if use_adaptive else None,
                        batch_prior_signatures=batch_prior_signatures if use_adaptive else None,
                        has_acquired_evidence=has_evidence,
                        remaining_novel_actions=remaining_novel if use_adaptive else None,
                        allow_intra_step_duplicate_warning=True,
                        reject_prior_duplicates=consecutive_duplicate_only_steps >= 1,
                    )
                    step_actions = [dict(item) for item in (
                        parsed_step.get("actions") or []) if isinstance(item, dict)]
                    worker_step(
                        "worker",
                        task_id=task_id,
                        step=step_index,
                        mode=step_mode,
                        attempt=attempt_index,
                        decision=str(parsed_step.get("decision") or "unknown"),
                        actions=len(step_actions),
                    )
                    parsed_steps.append(
                        {
                            "step_index": step_index,
                            "step_mode": step_mode,
                            "attempt_index": attempt_index,
                            "parsed_step": parsed_step,
                            "validation": step_validation,
                        }
                    )
                    # Instrument per-step validation
                    validation_result("worker", step_validation, batch_id=normalized_batch_id,
                                      round_id=normalized_round_id, task_id=task_id, hypothesis_id=hypothesis_id, step=step_index)
                    if not step_validation["ok"]:
                        message = step_validation["errors"][0]["message"]
                        if batch_evidence_store is not None and (
                            "Duplicate canonical action" in message or "BATCH_PRIOR_FACTS" in message
                        ):
                            batch_evidence_store.record_redundant_prevented(1)
                        failure_events.append(
                            {
                                "step_index": step_index,
                                "attempt_index": attempt_index,
                                "failure_kind": "step_validation_error",
                                "message": message,
                            }
                        )
                        if attempt_index < max_retries:
                            attempt_index += 1
                            retries_used += 1
                            repair_note = message
                            prior_response = raw_response_text
                            retry_events.append(
                                {
                                    "step_index": step_index,
                                    "attempt_index": attempt_index,
                                    "reason": message,
                                    "retry_kind": "step_repair",
                                }
                            )
                            continue
                        termination_cause = "invalid_step"
                        break

                    if parsed_step["decision"] == "continue":
                        reasoning_summary = str(parsed_step.get("reasoning") or "").strip()
                        if reasoning_summary:
                            active_memory["current_strategy"] = reasoning_summary[:400]
                            prior_reasoning_notes.append(f"step_{step_index} ({step_mode}): {reasoning_summary[:180]}")
                            active_memory["prior_step_reasoning"] = list(prior_reasoning_notes[-3:])
                        termination_cause = "reasoning_step_completed"
                        break

                    if parsed_step["decision"] == "action":
                        reasoning_summary = str(parsed_step.get("reasoning") or "").strip()
                        if reasoning_summary:
                            active_memory["current_strategy"] = reasoning_summary[:400]
                            prior_reasoning_notes.append(f"step_{step_index} ({step_mode}): {reasoning_summary[:180]}")
                            active_memory["prior_step_reasoning"] = list(prior_reasoning_notes[-3:])
                        pending_tool_events: list[dict[str, Any]] = []
                        repair_reason = ""
                        needs_repair = False
                        discovered_features = _collect_discovered_partner_features(tool_events, max_count=2)
                        deduped_actions: list[dict[str, Any]] = []
                        seen_step_sigs: set[tuple[str, str, str]] = set()
                        skipped_prior_count = 0
                        for action_payload in step_actions:
                            sig = canonical_action_signature(
                                str(action_payload.get("action_class") or "").strip(),
                                str(action_payload.get("feature_name") or "").strip() or None,
                                str(action_payload.get("related_feature_name") or "").strip() or None,
                            )
                            if sig in seen_step_sigs:
                                continue
                            seen_step_sigs.add(sig)
                            if use_adaptive and sig in executed_signatures:
                                skipped_prior_count += 1
                                continue
                            deduped_actions.append(action_payload)
                        if not deduped_actions and skipped_prior_count > 0:
                            consecutive_duplicate_only_steps += 1
                            if batch_evidence_store is not None:
                                batch_evidence_store.record_redundant_prevented(skipped_prior_count)
                            termination_cause = "action_window_completed"
                            break
                        if deduped_actions:
                            consecutive_duplicate_only_steps = 0
                        for action_index, action_payload in enumerate(deduped_actions, start=1):
                            tool_event = execute_worker_action(
                                action_payload,
                                task_id=task_id,
                                step_index=step_index,
                                action_index=action_index,
                                action_count=len(deduped_actions),
                                action_tool_map=action_map_validation["action_tool_map"],
                                capability_records=capability_records,
                                runtime_dataset=runtime_dataset,
                                local_context_index=local_context_index,
                                expanded_features=discovered_features,
                                batch_evidence_store=batch_evidence_store,
                            )
                            tool_event["step_index"] = step_index
                            tool_event["action_index"] = action_index
                            pending_tool_events.append(tool_event)
                            # Instrument action execution result
                            print(
                                f"[WORKER] ACTION_EXEC task_id={task_id} step={step_index} action_index={action_index} ok={tool_event.get('ok')} execution_ok={tool_event.get('execution_ok')} call_id={tool_event.get('call_id')}")
                            if not tool_event["ok"] or not tool_event["execution_ok"]:
                                failure_events.append(
                                    {
                                        "step_index": step_index,
                                        "attempt_index": attempt_index,
                                        "failure_kind": "tool_execution_error",
                                        "message": tool_event.get("error_message") or "Worker tool execution failed.",
                                        "call_id": tool_event.get("call_id"),
                                    }
                                )
                                invalid_request = not tool_event.get(
                                    "request_validation", {}).get("ok", False)
                                if invalid_request and attempt_index < max_retries:
                                    needs_repair = True
                                    repair_reason = tool_event.get(
                                        "error_message") or "Choose a valid in-scope action."
                                    break
                        if needs_repair:
                            attempt_index += 1
                            retries_used += 1
                            repair_note = repair_reason
                            prior_response = raw_response_text
                            retry_events.append(
                                {
                                    "step_index": step_index,
                                    "attempt_index": attempt_index,
                                    "reason": repair_reason,
                                    "retry_kind": "action_repair",
                                }
                            )
                            continue
                        tool_events.extend(pending_tool_events)
                        step_new_sig_count = 0
                        verified_list = list(active_memory.get("verified_targets") or [])
                        for ev in pending_tool_events:
                            act = ev.get("action") if isinstance(ev.get("action"), dict) else {}
                            sig = canonical_action_signature(
                                str(act.get("action_class") or "").strip(),
                                str(act.get("feature_name") or "").strip() or None,
                                str(act.get("related_feature_name") or "").strip() or None,
                            )
                            if not (ev.get("ok") and ev.get("execution_ok")):
                                lims = (ev.get("tool_result") or {}).get("limitations") or []
                                err_codes = {
                                    str(item.get("code") or "").strip()
                                    for item in lims
                                    if isinstance(item, dict) and item.get("code")
                                }
                                attempts = failed_signature_attempts.get(sig, 0) + 1
                                failed_signature_attempts[sig] = attempts
                                if (err_codes & terminal_error_codes) or attempts >= 2:
                                    executed_signatures.add(sig)
                                    ev["do_not_retry"] = True
                                continue
                            executed_signatures.add(sig)
                            tr_obs = (ev.get("tool_result") or {}).get("observations") or {}
                            if not (ev.get("tool_metrics") or {}).get("cache_hit"):
                                step_new_sig_count += len(tr_obs.get("signals") or [])
                            for key in ("feature_name", "related_feature_name"):
                                tgt = str(act.get(key) or "").strip()
                                if tgt and tgt != "__dataset__" and tgt not in verified_list:
                                    verified_list.append(tgt)
                        last_step_new_signals = step_new_sig_count
                        active_memory["verified_targets"] = verified_list
                        verified_set = set(verified_list)
                        remaining_list = [
                            t for t in (active_memory.get("remaining_targets") or [])
                            if str(t).strip() and str(t).strip() not in verified_set
                        ]
                        for partner_feat in _collect_discovered_partner_features(tool_events, max_count=4):
                            if partner_feat not in verified_set and partner_feat not in remaining_list:
                                remaining_list.append(partner_feat)
                        active_memory["remaining_targets"] = remaining_list
                        termination_cause = "action_window_completed"
                        break

                    candidate_worker_result = dict(
                        parsed_step.get("worker_result", {}))
                    known_refs = {event["call_id"] for event in tool_events} | set(batch_prior_call_ids)
                    final_result_validation = validate_worker_result(
                        candidate_worker_result,
                        expected_task_id=task_id,
                        expected_hypothesis_id=hypothesis_id,
                        known_evidence_refs=known_refs,
                    )
                    if (
                        not final_result_validation["ok"]
                        and attempt_index >= max_retries
                        and final_result_validation.get("errors")
                        and all(err.get("field") == "evidence_refs" for err in final_result_validation["errors"])
                    ):
                        reconciled_result, reconcile_notes = _reconcile_worker_evidence_refs(
                            candidate_worker_result,
                            known_refs,
                        )
                        if reconcile_notes:
                            candidate_worker_result = reconciled_result
                            final_result_validation = validate_worker_result(
                                candidate_worker_result,
                                expected_task_id=task_id,
                                expected_hypothesis_id=hypothesis_id,
                                known_evidence_refs=known_refs,
                            )
                            retry_events.append(
                                {
                                    "step_index": step_index,
                                    "attempt_index": attempt_index,
                                    "reason": "; ".join(reconcile_notes),
                                    "retry_kind": "deterministic_evidence_ref_reconciliation",
                                }
                            )
                    # Instrument final result validation
                    validation_result("worker", final_result_validation, batch_id=normalized_batch_id,
                                      round_id=normalized_round_id, task_id=task_id, hypothesis_id=hypothesis_id)
                    if final_result_validation["ok"]:
                        worker_result = candidate_worker_result
                        if batch_evidence_store is not None:
                            local_ids_final = {
                                str(event.get("call_id", "")).strip()
                                for event in tool_events
                                if str(event.get("call_id", "")).strip()
                            }
                            cited_prior = (
                                set(worker_result.get("evidence_refs") or []) - local_ids_final
                            ) & set(batch_prior_call_ids)
                            batch_evidence_store.record_memory_citations(len(cited_prior))
                            if step_index < max_steps:
                                batch_evidence_store.record_worker_early_finish()
                        worker_output = build_worker_output(
                            batch_id=normalized_batch_id,
                            round_id=normalized_round_id,
                            worker_result=worker_result,
                        )
                        output_validation = validate_worker_output(
                            worker_output,
                            expected_batch_id=normalized_batch_id,
                            expected_round_id=normalized_round_id,
                        )
                        if output_validation["ok"]:
                            termination_cause = "model_finish"
                            final_result_ready = True
                            break

                    message = final_result_validation["errors"][0]["message"] if final_result_validation[
                        "errors"] else "worker_result validation failed."
                    failure_events.append(
                        {
                            "step_index": step_index,
                            "attempt_index": attempt_index,
                            "failure_kind": "worker_result_validation_error",
                            "message": message,
                        }
                    )
                    if attempt_index < max_retries:
                        attempt_index += 1
                        retries_used += 1
                        repair_note = message
                        prior_response = raw_response_text
                        retry_events.append(
                            {
                                "step_index": step_index,
                                "attempt_index": attempt_index,
                                "reason": message,
                                "retry_kind": "result_repair",
                            }
                        )
                        continue
                    termination_cause = "invalid_result"
                    break

                if final_result_ready:
                    break
                if termination_cause in {"parse_failure", "invalid_step"}:
                    if has_evidence and not forced_synthesis_attempted and step_mode != "final_synthesis":
                        forced_synthesis_attempted = True
                        force_final_synthesis_next = True
                        retry_events.append(
                            {
                                "step_index": step_index,
                                "attempt_index": attempt_index,
                                "reason": f"Transitioning to forced final_synthesis after {termination_cause} with {len(tool_events)} local tool event(s).",
                                "retry_kind": "forced_final_synthesis",
                            }
                        )
                        continue
                    break
                if termination_cause == "invalid_result":
                    break
            if not worker_result and termination_cause in {"step_completed", "action_window_completed", "reasoning_step_completed"}:
                termination_cause = "budget_exhausted"
        except Exception as exc:  # pragma: no cover
            failure_events.append(
                {
                    "step_index": steps_used,
                    "attempt_index": 0,
                    "failure_kind": "runtime_error",
                    "message": str(exc),
                }
            )
            termination_cause = "runtime_error"
            exception("worker", exc, round_id=normalized_round_id,
                      hypothesis_id=hypothesis_id, task_id=task_id)

    duration_ms = round((perf_counter() - start_time) * 1000.0, 3)
    result_committed = bool(output_validation["ok"])

    operational_trace = {
        "task_id": task_id,
        "action_sequence": [
            {
                "step_index": event.get("step_index", index),
                "action_index": event.get("action_index", 1),
                "action_class": event.get("action", {}).get("action_class"),
                "context_ref": event.get("action", {}).get("context_ref"),
                "feature_name": event.get("action", {}).get("feature_name"),
                "related_feature_name": event.get("action", {}).get("related_feature_name"),
                "call_id": event.get("call_id"),
                "status": event.get("tool_result", {}).get("status"),
            }
            for index, event in enumerate(tool_events, start=1)
        ],
        "tool_events": tool_events,
        "retry_events": retry_events,
        "failure_events": failure_events,
        "budget_consumption": {
            "max_steps": budget_rules.get("max_steps"),
            "max_retries": budget_rules.get("max_retries"),
            "steps_used": steps_used,
            "retries_used": retries_used,
            "termination_cause": termination_cause,
            "result_committed": result_committed,
        },
    }

    validation_report = {
        "ok": (
            task_validation["ok"]
            and runtime_refs_validation["ok"]
            and action_map_validation["ok"]
            and final_result_validation["ok"]
            and output_validation["ok"]
        ),
        "schema_version": SCHEMA_VERSION,
        "task_validation": task_validation,
        "runtime_refs_validation": runtime_refs_validation,
        "action_map_validation": {
            "ok": action_map_validation["ok"],
            "errors": action_map_validation["errors"],
            "warnings": [],
        },
        "worker_result_validation": final_result_validation,
        "worker_output_validation": output_validation,
    }

    component_status = "ok" if validation_report["ok"] else "error"
    runtime_metrics = {
        "batch_id": normalized_batch_id,
        "round_id": normalized_round_id,
        "task_id": task_id,
        "hypothesis_id": hypothesis_id,
        "model_name": model_name,
        "duration_ms": duration_ms,
        "status": component_status,
        "worker_status": worker_result.get("status", "unavailable"),
        "steps_used": steps_used,
        "retries_used": retries_used,
        "prompt_count": len(prompt_snapshots),
        "tool_event_count": len(tool_events),
        "failure_event_count": len(failure_events),
        "termination_cause": termination_cause,
        "result_committed": result_committed,
        "fresh_execution": replay_of is None,
        "replay_of": replay_of,
        "caller_mode": caller_mode,
        "schema_version": SCHEMA_VERSION,
    }
    component_run = {
        "component": "worker",
        "created_at": datetime.now(UTC).isoformat(),
        "schema_version": SCHEMA_VERSION,
        "batch_id": normalized_batch_id,
        "round_id": normalized_round_id,
        "task_id": task_id,
        "hypothesis_id": hypothesis_id,
        "status": component_status,
        "worker_status": worker_result.get("status", "unavailable"),
        "validation_ok": validation_report["ok"],
        "result_committed": result_committed,
        "model_name": model_name,
        "caller_mode": caller_mode,
        "replay_of": replay_of,
    }
    replay_metadata = {
        "replay_of": replay_of,
        "fresh_execution": replay_of is None,
    }

    artifact_paths = build_worker_artifact_paths(
        task_id=task_id, log_dir=log_dir)
    persisted_paths = save_worker_artifacts(
        artifact_paths=artifact_paths,
        component_run=component_run,
        worker_task=raw_worker_task,
        worker_runtime_refs=raw_worker_runtime_refs,
        prompt_snapshots=prompt_snapshots,
        raw_model_responses=raw_model_responses,
        parsed_steps=parsed_steps,
        tool_events=tool_events,
        retry_events=retry_events,
        failure_events=failure_events,
        worker_result=worker_result,
        worker_output=worker_output,
        operational_trace=operational_trace,
        validation_report=validation_report,
        runtime_metrics=runtime_metrics,
        replay_metadata=replay_metadata,
    )

    # Instrument phase end and final validation
    validation_result("worker", validation_report, batch_id=normalized_batch_id,
                      round_id=normalized_round_id, task_id=task_id, hypothesis_id=hypothesis_id)
    phase_end("worker", elapsed_s=duration_ms / 1000.0, batch_id=normalized_batch_id,
              round_id=normalized_round_id, task_id=task_id, hypothesis_id=hypothesis_id)

    return {
        "component_run": component_run,
        "worker_task": raw_worker_task,
        "worker_runtime_refs": raw_worker_runtime_refs,
        "prompt_snapshots": prompt_snapshots,
        "raw_model_responses": raw_model_responses,
        "parsed_steps": parsed_steps,
        "tool_events": tool_events,
        "retry_events": retry_events,
        "failure_events": failure_events,
        "worker_result": worker_result,
        "worker_output": worker_output,
        "operational_trace": operational_trace,
        "validation_report": validation_report,
        "runtime_metrics": runtime_metrics,
        "artifact_paths": persisted_paths,
    }
