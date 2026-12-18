"""Execution wrapper for the Phase 3A Aggregation component."""

from __future__ import annotations

from datetime import UTC, datetime
from time import perf_counter
from typing import Any, Callable

from atlas.components.aggregation.contracts import SCHEMA_VERSION
from atlas.components.aggregation.input_resolver import build_normalized_inputs
from atlas.components.aggregation.parser import parse_aggregation_response
from atlas.components.aggregation.prompt_builder import build_aggregation_prompt
from atlas.components.aggregation.runtime_artifacts import build_aggregation_artifact_paths, save_aggregation_artifacts
from atlas.components.aggregation.validator import repair_aggregation_handoff, validate_aggregation_handoff, validate_worker_result_set
from atlas.utils.openai_response import build_responses_create_kwargs, extract_response_text
from atlas.runtime.instrumentation import phase_start, phase_end, validation_result, barrier_status, exception


AggregationCallable = Callable[[str], str]


def _report_error(field: str, message: str) -> dict[str, Any]:
    return {"ok": False, "errors": [{"field": field, "message": message}], "warnings": []}


def _build_committed_handoff(
    source_output: dict[str, Any],
    *,
    source_evidence_refs: list[str],
    source_evidence_lookup: dict[str, str],
    source_contradiction_lookup: dict[str, str],
) -> dict[str, Any]:
    handoff = dict(source_output)
    handoff["preserved_contradictions"] = [
        source_contradiction_lookup[cid]
        for cid in source_output.get("preserved_contradiction_ids", [])
        if cid in source_contradiction_lookup
    ]
    raw_findings = source_output.get("merged_findings", [])
    merged_finding_records: list[dict[str, Any]] = []
    if isinstance(raw_findings, list):
        for item in raw_findings:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "").strip()
            resolved_refs = list(
                dict.fromkeys(
                    source_evidence_lookup[eid]
                    for eid in item.get("evidence_ids", [])
                    if isinstance(eid, str) and eid.strip() in source_evidence_lookup
                )
            )
            merged_finding_records.append({"text": text, "evidence_refs": resolved_refs})
    handoff["merged_finding_records"] = merged_finding_records
    handoff["merged_findings"] = [rec["text"] for rec in merged_finding_records]
    handoff["evidence_refs"] = list(source_evidence_refs)
    return handoff


def _build_openai_aggregation_callable(
    model_name: str,
    temperature: float = 0.0,
) -> AggregationCallable:
    def _call_llm(prompt_text: str) -> str:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "OpenAI package is not installed. Install 'openai' to run aggregation."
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


def run_aggregation(
    worker_result_set: dict[str, Any],
    *,
    expected_task_ids: list[str] | None = None,
    llm_callable: AggregationCallable | None = None,
    model_name: str = "gpt-4.1-mini",
    temperature: float = 0.0,
    log_dir: str | None = None,
    replay_of: str | None = None,
    caller_mode: str = "cli",
    source_run_dirs: list[str] | None = None,
    planner_strategy: dict[str, Any] | None = None,
    worker_tasks: list[dict[str, Any]] | None = None,
    batch_evidence_store: Any | None = None,
    max_retries: int = 1,
) -> dict[str, Any]:
    raw_worker_result_set = worker_result_set if isinstance(
        worker_result_set, dict) else {}
    normalized_batch_id = str(raw_worker_result_set.get(
        "batch_id") or "unknown_batch").strip() or "unknown_batch"
    normalized_round_id = str(raw_worker_result_set.get(
        "round_id") or "unknown_round").strip() or "unknown_round"
    normalized_hypothesis_id = str(raw_worker_result_set.get(
        "hypothesis_id") or "unknown_hypothesis").strip() or "unknown_hypothesis"
    expected_task_id_set = set(expected_task_ids or [])

    worker_result_set_validation = validate_worker_result_set(
        raw_worker_result_set,
        expected_task_ids=expected_task_id_set,
    )
    normalized_inputs = build_normalized_inputs(
        raw_worker_result_set,
        expected_task_ids=sorted(expected_task_id_set),
        source_run_dirs=source_run_dirs,
        planner_strategy=planner_strategy,
        worker_tasks=worker_tasks,
        batch_evidence_store=batch_evidence_store,
    )
    overlap_diagnostics = list(
        normalized_inputs.get("overlap_diagnostics", []))
    source_evidence_refs = list(normalized_inputs.get("source_evidence_refs", []))
    known_evidence_refs = set(source_evidence_refs)
    source_evidence_lookup = normalized_inputs.get("source_evidence_lookup", {})
    known_evidence_ids = set(source_evidence_lookup.keys())
    source_contradictions = normalized_inputs.get("source_contradictions", [])
    source_contradiction_ids = {
        c["id"] for c in source_contradictions if isinstance(c, dict) and "id" in c
    }
    source_contradiction_lookup = normalized_inputs.get("source_contradiction_lookup", {})
    source_limitations = [
        str(item)
        for item in (normalized_inputs.get("source_limitations", []) or [])
        if str(item).strip()
    ]
    source_gap_signal_count = len(source_limitations) + int(
        normalized_inputs.get("non_success_count", 0)
    )
    source_finding_count = int(
        normalized_inputs.get("source_finding_count", 0) or 0)

    prompt_text = ""
    raw_response_text = ""
    parsed_output: dict[str, Any] = {}
    aggregation_handoff: dict[str, Any] = {}
    repair_attempts: list[dict[str, Any]] = []
    retry_count = 0
    parse_validation: dict[str, Any] = _report_error(
        "raw_response", "Model response was not produced.")
    handoff_validation: dict[str, Any] = _report_error(
        "aggregation_handoff",
        "aggregation_handoff was not produced.",
    )
    initial_handoff_validation: dict[str, Any] = handoff_validation

    start_time = perf_counter()
    phase_start("aggregation", batch_id=normalized_batch_id,
                round_id=normalized_round_id, hypothesis_id=normalized_hypothesis_id)
    if worker_result_set_validation["ok"]:
        prompt_text = build_aggregation_prompt(
            batch_id=normalized_batch_id,
            round_id=normalized_round_id,
            hypothesis_id=normalized_hypothesis_id,
            normalized_inputs=normalized_inputs,
        )
        bounded_retries = max(0, int(max_retries or 0))
        feedback_lines: list[str] = []
        callable_to_use = llm_callable or _build_openai_aggregation_callable(
            model_name, temperature)
        for attempt_idx in range(bounded_retries + 1):
            attempt_prompt = prompt_text
            if attempt_idx > 0 and feedback_lines:
                feedback_block = "\n".join(f"- {line}" for line in feedback_lines)
                attempt_prompt = (
                    f"{prompt_text}\n\n"
                    f"VALIDATION FEEDBACK (attempt {attempt_idx} failed — fix every issue below and return valid JSON matching the exact schema):\n"
                    f"{feedback_block}"
                )
            try:
                raw_response_text = str(callable_to_use(attempt_prompt) or "")
                parsed_output = parse_aggregation_response(raw_response_text)
                parse_validation = {"ok": True, "errors": [], "warnings": []}
            except ValueError as exc:
                parse_validation = _report_error("raw_response", str(exc))
                validation_result("aggregation", parse_validation, batch_id=normalized_batch_id,
                                  round_id=normalized_round_id, hypothesis_id=normalized_hypothesis_id)
                if attempt_idx < bounded_retries:
                    feedback_lines = [f"raw_response: {exc}"]
                    retry_count += 1
                    repair_attempts.append(
                        {
                            "kind": "llm_validation_retry",
                            "attempt_index": attempt_idx + 1,
                            "errors": list(feedback_lines),
                        }
                    )
                    continue
                break
            except Exception as exc:  # pragma: no cover
                parse_validation = _report_error("runtime", str(exc))
                exception("aggregation", exc, round_id=normalized_round_id,
                          hypothesis_id=normalized_hypothesis_id)
                break

            try:
                initial_handoff_validation = validate_aggregation_handoff(
                    parsed_output,
                    expected_batch_id=normalized_batch_id,
                    expected_round_id=normalized_round_id,
                    expected_hypothesis_id=normalized_hypothesis_id,
                    known_evidence_refs=known_evidence_refs,
                    source_contradictions=source_contradictions,
                    source_contradiction_ids=source_contradiction_ids,
                    source_gap_signal_count=source_gap_signal_count,
                    source_finding_count=source_finding_count,
                    known_evidence_ids=known_evidence_ids,
                )
                handoff_validation = dict(initial_handoff_validation)
                if handoff_validation["ok"]:
                    aggregation_handoff = _build_committed_handoff(
                        parsed_output,
                        source_evidence_refs=source_evidence_refs,
                        source_evidence_lookup=source_evidence_lookup,
                        source_contradiction_lookup=source_contradiction_lookup,
                    )
                    break
                if handoff_validation.get("repairable"):
                    repair_result = repair_aggregation_handoff(
                        parsed_output,
                        known_evidence_refs=known_evidence_refs,
                        known_evidence_ids=known_evidence_ids,
                        source_limitations=source_limitations,
                        source_gap_signal_count=source_gap_signal_count,
                    )
                    repaired_output = dict(
                        repair_result.get("repaired_output", {}))
                    repaired_validation = validate_aggregation_handoff(
                        repaired_output,
                        expected_batch_id=normalized_batch_id,
                        expected_round_id=normalized_round_id,
                        expected_hypothesis_id=normalized_hypothesis_id,
                        known_evidence_refs=known_evidence_refs,
                        source_contradictions=source_contradictions,
                        source_contradiction_ids=source_contradiction_ids,
                        source_gap_signal_count=source_gap_signal_count,
                        source_finding_count=source_finding_count,
                        known_evidence_ids=known_evidence_ids,
                    )
                    repair_attempts.append(
                        {
                            "kind": "aggregation_handoff_repair",
                            "attempt_index": attempt_idx,
                            "original_validation_report": initial_handoff_validation,
                            "repair_action": {
                                "name": "deterministic_handoff_repair",
                                "fields": ["evidence_ids", "evidence_refs", "open_gaps", "update_focus"],
                            },
                            "repair_details": repair_result.get("repair_actions", []),
                            "repaired_output": repaired_output,
                            "post_repair_validation_result": repaired_validation,
                            "final_authoritative_status": bool(repaired_validation.get("ok", False)),
                        }
                    )
                    handoff_validation = {
                        **repaired_validation,
                        "original_validation_report": initial_handoff_validation,
                        "repair_actions": repair_result.get("repair_actions", []),
                        "repaired_output": repaired_output,
                    }
                    if repaired_validation["ok"]:
                        aggregation_handoff = _build_committed_handoff(
                            repaired_output,
                            source_evidence_refs=source_evidence_refs,
                            source_evidence_lookup=source_evidence_lookup,
                            source_contradiction_lookup=source_contradiction_lookup,
                        )
                        break
            except Exception as exc:  # pragma: no cover
                parse_validation = _report_error("runtime", str(exc))
                exception("aggregation", exc, round_id=normalized_round_id,
                          hypothesis_id=normalized_hypothesis_id)
                break

            if attempt_idx < bounded_retries:
                feedback_lines = [
                    f"{err.get('field', 'aggregation_handoff')}: {err.get('message', '')}"
                    for err in (handoff_validation.get("errors") or [])
                    if isinstance(err, dict)
                ]
                retry_count += 1
                repair_attempts.append(
                    {
                        "kind": "llm_validation_retry",
                        "attempt_index": attempt_idx + 1,
                        "errors": list(feedback_lines),
                    }
                )

    duration_ms = round((perf_counter() - start_time) * 1000.0, 3)
    validation_report = {
        "ok": worker_result_set_validation["ok"] and parse_validation["ok"] and handoff_validation["ok"],
        "schema_version": SCHEMA_VERSION,
        "worker_result_set_validation": worker_result_set_validation,
        "parse_validation": parse_validation,
        "aggregation_handoff_validation": handoff_validation,
        "initial_aggregation_handoff_validation": initial_handoff_validation,
        "repair_attempts": repair_attempts,
        "authoritative": worker_result_set_validation["ok"] and parse_validation["ok"] and handoff_validation["ok"],
    }
    status = "ok" if validation_report["ok"] else "error"
    handoff_committed = bool(aggregation_handoff)

    runtime_metrics = {
        "batch_id": normalized_batch_id,
        "round_id": normalized_round_id,
        "hypothesis_id": normalized_hypothesis_id,
        "model_name": model_name,
        "duration_ms": duration_ms,
        "status": status,
        "worker_result_count": normalized_inputs.get("worker_result_count", 0),
        "overlap_group_count": len(overlap_diagnostics),
        "source_contradiction_count": len(source_contradictions),
        "handoff_committed": handoff_committed,
        "retry_count": retry_count,
        "fresh_execution": replay_of is None,
        "replay_of": replay_of,
        "caller_mode": caller_mode,
        "schema_version": SCHEMA_VERSION,
    }
    component_run = {
        "component": "aggregation",
        "created_at": datetime.now(UTC).isoformat(),
        "schema_version": SCHEMA_VERSION,
        "batch_id": normalized_batch_id,
        "round_id": normalized_round_id,
        "hypothesis_id": normalized_hypothesis_id,
        "status": status,
        "validation_ok": validation_report["ok"],
        "handoff_committed": handoff_committed,
        "model_name": model_name,
        "caller_mode": caller_mode,
        "replay_of": replay_of,
    }
    replay_metadata = {
        "replay_of": replay_of,
        "fresh_execution": replay_of is None,
    }

    artifact_paths = build_aggregation_artifact_paths(
        hypothesis_id=normalized_hypothesis_id,
        log_dir=log_dir,
    )
    persisted_paths = save_aggregation_artifacts(
        artifact_paths=artifact_paths,
        component_run=component_run,
        worker_result_set=raw_worker_result_set,
        normalized_inputs=normalized_inputs,
        overlap_diagnostics=overlap_diagnostics,
        rendered_prompt=prompt_text,
        raw_response=raw_response_text,
        parsed_output=parsed_output,
        aggregation_handoff=aggregation_handoff,
        repair_attempts=repair_attempts,
        validation_report=validation_report,
        runtime_metrics=runtime_metrics,
        replay_metadata=replay_metadata,
    )

    # Barrier / synchronization visibility: expected vs found
    barrier_status("hypothesis", expected=len(expected_task_id_set) if expected_task_id_set else None, completed=normalized_inputs.get(
        "worker_result_count", 0), waiting_for=[], batch_id=normalized_batch_id, round_id=normalized_round_id, hypothesis_id=normalized_hypothesis_id)
    validation_result("aggregation", validation_report, batch_id=normalized_batch_id,
                      round_id=normalized_round_id, hypothesis_id=normalized_hypothesis_id)
    phase_end("aggregation", elapsed_s=duration_ms / 1000.0, batch_id=normalized_batch_id,
              round_id=normalized_round_id, hypothesis_id=normalized_hypothesis_id)

    return {
        "component_run": component_run,
        "worker_result_set": raw_worker_result_set,
        "normalized_inputs": normalized_inputs,
        "overlap_diagnostics": overlap_diagnostics,
        "prompt_text": prompt_text,
        "raw_response_text": raw_response_text,
        "parsed_output": parsed_output,
        "aggregation_handoff": aggregation_handoff,
        "validation_report": validation_report,
        "runtime_metrics": runtime_metrics,
        "artifact_paths": persisted_paths,
    }
