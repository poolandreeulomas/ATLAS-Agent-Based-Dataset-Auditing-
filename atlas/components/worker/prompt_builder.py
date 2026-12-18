"""Prompt assembly for the Phase 3A Worker with investigation-stage reasoning."""

from __future__ import annotations

import json
from typing import Any

from atlas.components.worker.contracts import format_compact_fact_line
from atlas.tools.contracts import extract_compact_tool_summary


def _json_block(payload: Any) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=True)


def _compact_json(payload: Any) -> str:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=True)


def format_verified_facts_table(
    tool_events: list[dict[str, Any]],
    *,
    max_chars: int = 2500,
) -> list[str]:
    """Project ALL local tool events into a compact 1-line-per-fact table (<= max_chars).

    Avoids the [-10:] amnesia window while using ~60-70% fewer tokens than indented JSON.
    """
    lines: list[str] = []
    used = 0
    for event in tool_events:
        if not isinstance(event, dict):
            continue
        action = event.get("action") if isinstance(event.get("action"), dict) else {}
        tool_result = event.get("tool_result") if isinstance(event.get("tool_result"), dict) else {}
        observations = tool_result.get("observations") if isinstance(tool_result.get("observations"), dict) else {}
        action_class = str(action.get("action_class") or event.get("tool_name") or "")
        status = str(tool_result.get("status") or "error")
        call_id = str(event.get("call_id") or "")
        if status == "ok":
            compact = extract_compact_tool_summary(action_class, observations)
            signals = [str(s) for s in (observations.get("signals") or []) if str(s).strip()]
            line = format_compact_fact_line(
                call_id=call_id,
                action_class=action_class,
                feature_name=action.get("feature_name"),
                related_feature_name=action.get("related_feature_name"),
                compact_summary=compact,
                signals=signals,
                max_line_chars=155,
            )
        else:
            lims = tool_result.get("limitations") if isinstance(tool_result.get("limitations"), list) else []
            first_lim = lims[0] if lims and isinstance(lims[0], dict) else {}
            code = str(first_lim.get("code") or status).strip()
            msg = str(event.get("error_message") or first_lim.get("message") or status)[:80]
            f1 = str(action.get("feature_name") or "__dataset__")
            f2 = str(action.get("related_feature_name") or "").strip()
            target_str = f"{f1}|{f2}" if f2 else f1
            dnr = " [DO NOT RETRY]" if event.get("do_not_retry") else ""
            line = f"[{call_id}] {action_class}({target_str}): ERROR({code}) {msg}{dnr}"
        if used + len(line) + 1 > max_chars:
            lines.append(f"... ({len(tool_events) - len(lines)} additional tool events omitted by char budget)")
            break
        lines.append(line)
        used += len(line) + 1
    return lines


def _history_snapshot(tool_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build a compact execution history from tool events (last 10)."""
    snapshot: list[dict[str, Any]] = []
    for event in tool_events[-10:]:
        action = event.get("action", {}) if isinstance(
            event.get("action"), dict) else {}
        tool_result = event.get("tool_result", {}) if isinstance(
            event.get("tool_result"), dict) else {}
        observations = tool_result.get("observations", {}) if isinstance(
            tool_result.get("observations"), dict) else {}
        limitations = tool_result.get("limitations") if isinstance(
            tool_result.get("limitations"), list) else []
        error_message = event.get("error_message") if isinstance(
            event.get("error_message"), str) else ""
        if not error_message and limitations:
            first_limitation = limitations[0]
            if isinstance(first_limitation, dict):
                error_message = str(first_limitation.get("message") or "")
            elif isinstance(first_limitation, str):
                error_message = first_limitation
        action_name = str(action.get("action_class") or event.get("tool_name") or "")
        summary_metrics = extract_compact_tool_summary(action_name, observations)
        snapshot.append(
            {
                "step_index": event.get("step_index"),
                "action_index": event.get("action_index"),
                "call_id": event.get("call_id"),
                "action_class": action.get("action_class"),
                "context_ref": action.get("context_ref"),
                "feature_name": action.get("feature_name"),
                "related_feature_name": action.get("related_feature_name"),
                "status": tool_result.get("status"),
                "signals": observations.get("signals", []),
                "summary_metrics": summary_metrics,
                "error_message": error_message,
            }
        )
    return snapshot


def _render_reasoning_only_contract() -> str:
    return """
{
  "decision": string,
  "reasoning": string
}"""


def _render_action_contract() -> str:
    return """
{
  "decision": string,
  "reasoning": string,
  "actions": [
    {
      "action_class": string,
      "context_ref": string,
      "feature_name": string,
      "related_feature_name": string (optional - omit unless checking a feature pair)
    }
  ]
}"""


def _render_finish_contract() -> str:
    return """
{
  "decision": string,
  "reasoning": string,
  "worker_result": {
    "task_id": string,
    "hypothesis_id": string,
    "status": string,
    "findings": [
      string
    ],
    "evidence_refs": [
      string
    ],
    "contradictions": [
      string
    ],
    "limitations": [
      string
    ]
  }
}"""


def _step_investigation_stage(current_step: int, max_steps: int) -> str:
    """Map step index to investigation stage."""
    if current_step >= max_steps:
        return "final_synthesis"
    mapping = {
        1: "bootstrap",
        2: "strategy_refinement",
        3: "evidence_acquisition_1",
        4: "interpretation",
        5: "evidence_acquisition_2",
        6: "investigation_review",
        7: "final_verification",
    }
    return mapping.get(current_step, "evidence_acquisition")


def _build_bootstrap_objectives() -> list[str]:
    return [
        "BOOTSTRAP OBJECTIVES",
        "",
        "Review:",
        "- hypothesis",
        "- task goal",
        "- feature summaries",
        "- local evidence",
        "",
        "Identify:",
        "- important features",
        "- likely investigation directions",
        "- key uncertainties",
        "",
        "Create:",
        "- initial investigation strategy",
        "- verification priorities",
        "- coverage targets",
        "",
        "Do not request actions.",
        "Do not draw conclusions.",
    ]


def _build_strategy_refinement_objectives() -> list[str]:
    return [
        "STRATEGY REFINEMENT OBJECTIVES",
        "",
        "Review current strategy.",
        "",
        "Determine:",
        "- highest priority targets",
        "- most important unanswered questions",
        "- highest-value evidence",
        "",
        "Identify:",
        "- what remains unknown",
        "- what should be verified first",
        "",
        "Prepare for evidence acquisition.",
        "",
        "Do not request actions.",
    ]


def _build_evidence_acquisition_objectives() -> list[str]:
    return [
        "ACTION OBJECTIVES",
        "",
        "Select actions that maximize:",
        "1. uncertainty reduction",
        "2. task progress",
        "3. verification value",
        "",
        "Prioritize:",
        "- direct verification",
        "- unresolved high-priority targets",
        "- unresolved task questions",
        "",
        "Avoid redundant exploration.",
    ]


def _build_interpretation_objectives() -> list[str]:
    return [
        "INTERPRETATION OBJECTIVES",
        "",
        "Review new evidence.",
        "",
        "Determine:",
        "- what changed",
        "- what gained support",
        "- what weakened",
        "",
        "Update investigation strategy.",
        "Update priorities.",
        "Update unresolved questions.",
        "",
        "Interpret evidence.",
        "Do not summarize.",
    ]


def _build_investigation_review_objectives() -> list[str]:
    return [
        "INVESTIGATION REVIEW OBJECTIVES",
        "",
        "Determine:",
        "- what has been resolved",
        "- what remains unresolved",
        "- whether direct verification remains available",
        "",
        "Identify remaining obligations.",
    ]


def _build_final_verification_objectives() -> list[str]:
    return [
        "FINAL VERIFICATION OBJECTIVES",
        "",
        "Prioritize:",
        "- unresolved task questions",
        "- unresolved high-priority targets",
        "- contradiction resolution",
        "",
        "Avoid exploratory actions.",
        "Focus on closure.",
    ]


def _build_final_synthesis_objectives() -> list[str]:
    return [
        "FINAL SYNTHESIS OBJECTIVES",
        "",
        "Produce:",
        "- findings",
        "- evidence",
        "- contradictions",
        "- limitations",
        "",
        "Assign status based on:",
        "- evidence quality",
        "- investigation completeness",
        "- remaining uncertainty",
        "",
        "Do not generate new hypotheses.",
    ]


def _build_investigation_stage_objectives(stage: str) -> list[str]:
    mapping = {
        "bootstrap": _build_bootstrap_objectives,
        "strategy_refinement": _build_strategy_refinement_objectives,
        "evidence_acquisition_1": _build_evidence_acquisition_objectives,
        "interpretation": _build_interpretation_objectives,
        "evidence_acquisition_2": _build_evidence_acquisition_objectives,
        "investigation_review": _build_investigation_review_objectives,
        "final_verification": _build_final_verification_objectives,
        "final_synthesis": _build_final_synthesis_objectives,
    }
    builder = mapping.get(stage, _build_evidence_acquisition_objectives)
    return builder()


def _build_investigation_memory(
    current_investigation_memory: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build the investigation memory section from system-provided state."""
    if current_investigation_memory and isinstance(current_investigation_memory, dict):
        memory = dict(current_investigation_memory)
    else:
        memory = {}

    result = {
        "task_goal": memory.get("task_goal", "Not yet defined."),
        "current_strategy": memory.get("current_strategy", "Not yet defined."),
        "high_priority_targets": list(memory.get("high_priority_targets", [])),
        "verified_targets": list(memory.get("verified_targets", [])),
        "remaining_targets": list(memory.get("remaining_targets", [])),
        "open_questions": list(memory.get("open_questions", [])),
        "completion_criteria": list(memory.get("completion_criteria", [])),
        "constraints": list(memory.get("constraints", [])),
    }
    if memory.get("prior_step_reasoning"):
        result["prior_step_reasoning"] = list(memory["prior_step_reasoning"])
    return result


def _build_coverage_tracking(
    current_investigation_memory: dict[str, Any] | None,
) -> dict[str, list[str]]:
    """Build coverage tracking from system-provided investigation memory."""
    if not current_investigation_memory or not isinstance(current_investigation_memory, dict):
        return {
            "verified_targets": [],
            "remaining_targets": [],
        }
    return {
        "verified_targets": list(current_investigation_memory.get("verified_targets", [])),
        "remaining_targets": list(current_investigation_memory.get("remaining_targets", [])),
    }


def _build_completion_guidance() -> list[str]:
    return [
        "COMPLETION GUIDANCE",
        "",
        "Do not conclude while:",
        "",
        "- high-priority targets remain unverified",
        "- direct verification opportunities remain available",
        "- key task questions remain unresolved",
        "",
        "Coverage supports task completion.",
        "Coverage is not itself the task objective.",
        "Do not require verification of every feature.",
        "Focus on task resolution.",
    ]


def _build_investigation_guidance_lines(stage: str) -> list[str]:
    """Build stage-specific guidance about the investigation process."""
    guidance = {
        "bootstrap": [
            "This is the bootstrap stage. Build your initial investigation strategy.",
            "Do not request actions. Do not draw conclusions.",
        ],
        "strategy_refinement": [
            "This is a strategy refinement step. Review and prioritize before acquiring evidence.",
            "Do not request actions.",
        ],
        "evidence_acquisition_1": [
            "This is an evidence acquisition step. Request actions to gather the highest-value evidence.",
            "Focus on uncertainty reduction and task progress.",
        ],
        "interpretation": [
            "This is an interpretation step. Review new evidence and update your understanding.",
            "Do not request actions.",
        ],
        "evidence_acquisition_2": [
            "This is an evidence acquisition step. Focus on reducing remaining uncertainty.",
            "Prioritize unresolved questions and high-priority targets.",
        ],
        "investigation_review": [
            "This is an investigation review step. Evaluate completeness and identify remaining obligations.",
            "Do not request actions.",
        ],
        "final_verification": [
            "This is a final verification step. Close remaining gaps before concluding.",
            "Prioritize unresolved task questions. Avoid exploratory actions.",
        ],
        "final_synthesis": [
            "This is the final synthesis step. Produce conclusions based on all evidence collected.",
            "Do not propose actions.",
        ],
    }
    return guidance.get(stage, ["Continue the investigation."])


def _build_feature_summaries(
    local_context_records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Extract compact feature summaries from local context records.

    Uses structured signals and metrics from feature_summary() outputs
    rather than free-text parsing whenever possible.
    """
    summaries: list[dict[str, Any]] = []
    seen_features: set[str] = set()
    for record in local_context_records:
        if not isinstance(record, dict):
            continue
        context_ref = str(record.get("context_ref") or "")
        feature_names = list(record.get("feature_names") or [])
        source_items = list(record.get("source_items") or [])
        for feature_name in feature_names:
            if feature_name in seen_features:
                continue
            seen_features.add(feature_name)
            signals: list[str] = []
            for source in source_items:
                if not isinstance(source, dict):
                    continue
                source_kind = str(source.get("source_kind") or "")
                summary_text = str(source.get("summary") or "")
                # Prefer structured signals from feature_summary outputs
                if source_kind == "feature_summary":
                    summary_lower = summary_text.lower()
                    for token in summary_lower.split(","):
                        token = token.strip()
                        if token in ("low_variance", "low_diversity", "high_variance_imbalance"):
                            signals.append(token)
                # Fallback text matching for non-structured sources
                else:
                    if "low_variance" in summary_text.lower():
                        signals.append("low_variance")
                    if "low_diversity" in summary_text.lower():
                        signals.append("low_diversity")
                    if "high_variance" in summary_text.lower() or "variance_ratio" in summary_text.lower():
                        signals.append("high_variance_imbalance")
            summaries.append(
                {
                    "feature": feature_name,
                    "context_ref": context_ref,
                    "signals": sorted(set(signals)),
                    "source_count": len(source_items),
                }
            )
    return summaries


def build_adaptive_worker_prompt(
    *,
    batch_id: str,
    round_id: str,
    worker_task: dict[str, Any],
    local_context_records: list[dict[str, Any]],
    action_guidance: list[dict[str, Any]],
    tool_events: list[dict[str, Any]],
    budget_rules: dict[str, Any],
    current_step: int,
    step_mode: str,
    repair_note: str | None = None,
    prior_response: str | None = None,
    investigation_memory: dict[str, Any] | None = None,
    batch_prior_facts: list[str] | None = None,
    batch_prior_call_ids: set[str] | None = None,
    task_progress_state: dict[str, Any] | None = None,
) -> str:
    """Compact Structured ReAct prompt with hard-capped 3-level memory and recency placement."""
    task_id = str(worker_task.get("task_id") or "unknown_task")
    hypothesis_id = str(worker_task.get("hypothesis_id") or "unknown_hypothesis")
    max_steps = int(budget_rules.get("max_steps") or 10)
    is_final = step_mode == "final_synthesis"
    is_step1 = step_mode == "initial_plan_and_acquire"

    inv_mem = _build_investigation_memory(investigation_memory)
    # Trim verbose reasoning notes to 3 x 180 chars
    if inv_mem.get("prior_step_reasoning"):
        inv_mem["prior_step_reasoning"] = [
            str(n)[:180] for n in inv_mem["prior_step_reasoning"][-3:]
        ]

    # Compact local context (strip redundant boilerplate while keeping refs & feature names)
    compact_local_ctx = []
    for rec in local_context_records:
        if not isinstance(rec, dict):
            continue
        compact_local_ctx.append(
            {
                "context_ref": rec.get("context_ref"),
                "feature_names": rec.get("feature_names", []),
                "summary": str(rec.get("summary") or rec.get("observation_text") or "")[:260],
            }
        )

    verified_table = format_verified_facts_table(tool_events, max_chars=2500)
    prior_facts = list(batch_prior_facts or [])[:12]

    sections: list[str] = [
        "ROLE:",
        "You are the Phase 3A Worker. Stay inside one bounded local worker task after Router and before Aggregation.",
        "Acquire grounded empirical evidence to reduce uncertainty on this task while preserving epistemic caution and provenance integrity.",
        "Use action_class values only (never exact tool names). Return exactly one valid JSON object (no markdown, no code fences).",
        "",
        "TASK:",
        _compact_json(
            {
                "batch_id": batch_id,
                "round_id": round_id,
                "task_id": task_id,
                "hypothesis_id": hypothesis_id,
                "task_scope": worker_task.get("task_scope"),
                "allowed_actions": worker_task.get("allowed_actions", []),
                "local_context_refs": worker_task.get("local_context_refs", []),
                "stop_conditions": worker_task.get("stop_conditions", []),
            }
        ),
        "",
        "ACTION_GUIDANCE:",
        _compact_json(action_guidance),
        "",
        "LOCAL_CONTEXT:",
        _compact_json(compact_local_ctx),
        "",
        "INVESTIGATION_MEMORY_AND_COVERAGE:",
        _compact_json(inv_mem),
    ]

    if verified_table:
        sections.extend([
            "",
            "VERIFIED_FACTS_TABLE (this worker's completed tool calls — cite these call_ids):",
            *verified_table,
        ])
    else:
        sections.extend(["", "VERIFIED_FACTS_TABLE: (none yet)"])

    if prior_facts:
        sections.extend([
            "",
            "BATCH_PRIOR_FACTS (optional cached hints verified earlier in this batch — you may cite their [call_id] directly in worker_result.evidence_refs to save steps, or re-run any check if you want full/fresh detail; repeated checks are served from cache automatically):",
            *prior_facts,
        ])

    # Place TASK_PROGRESS_STATE immediately before decision contract (anti-lost-in-the-middle)
    progress = dict(task_progress_state or {})
    progress.setdefault("current_step", current_step)
    progress.setdefault("max_steps", max_steps)
    progress.setdefault("step_mode", step_mode)
    sections.extend([
        "",
        "TASK_PROGRESS_STATE:",
        _compact_json(progress),
    ])

    if is_step1:
        sections.extend([
            "",
            "STEP_INSTRUCTIONS (INITIAL PLAN + FIRST ACQUISITION):",
            "1. In `reasoning`, briefly state your priority targets, key uncertainties, and why these initial actions best reduce uncertainty.",
            "2. Return decision='action' with 1-4 non-redundant actions targeting unique (action_class, feature_name, related_feature_name) regardless of context_ref.",
            "3. BATCH_PRIOR_FACTS entries are optional hints — prefer untried checks to avoid redundant work, or re-run a prior check if you need full detail (cached hits return immediately). Omit related_feature_name unless checking a feature pair (or passing up to 6 conditioning features for conditional_contribution_verification). For subgroup_stratification_verification, feature_name is the STRATIFYING feature (e.g. Destination Port, state) and optional related_feature_name is the TARGET tested inside each stratum — never swap them.",
            "",
            "OUTPUT CONTRACT:",
            _render_action_contract(),
        ])
    elif not is_final:
        sections.extend([
            "",
            "STEP_INSTRUCTIONS (ITERATIVE VERIFICATION OR EARLY FINISH):",
            "1. In `reasoning`, interpret what changed from the latest VERIFIED_FACTS_TABLE, what gaps remain, and whether stop_conditions are now answered.",
            "2. Choose decision='action' if untried, non-redundant checks in remaining_novel_actions meaningfully reduce uncertainty (you may follow up to 2 discovered partner features).",
            "3. Choose decision='finish' early as soon as stop_conditions are satisfied or no high-value untried checks remain. When finishing, map each stop_condition in `reasoning` to satisfied (<call_id>) or unobservable.",
            "4. Prefer untried canonical (action_class, feature_name, related_feature_name) actions over repeating VERIFIED_FACTS_TABLE, and avoid duplicate actions in the same step (BATCH_PRIOR_FACTS may be cited directly or re-run if you need full detail). For subgroup_stratification_verification, keep the grouping variable in feature_name and the target inside related_feature_name (do not swap them across steps).",
            "",
            "IF decision='action':",
            _render_action_contract(),
            "",
            "IF decision='finish':",
            _render_finish_contract(),
            "status must be one of: completed, partial, failed, inconclusive.",
            "evidence_refs must cite valid call_id values from VERIFIED_FACTS_TABLE or BATCH_PRIOR_FACTS.",
        ])
    else:
        sections.extend([
            "",
            "STEP_INSTRUCTIONS (FINAL SYNTHESIS):",
            "Return decision='finish' now. Do not propose actions.",
            "Report ONLY metrics, signals, and sample sizes observed in VERIFIED_FACTS_TABLE or BATCH_PRIOR_FACTS.",
            "Cite exact class supports when available and distinguish correlation, shortcut accuracy, and row-identical equivalence.",
            "status must be one of: completed, partial, failed, inconclusive.",
            "evidence_refs must contain one or more valid call_ids from VERIFIED_FACTS_TABLE or BATCH_PRIOR_FACTS (never context_refs like e1).",
            "",
            "OUTPUT CONTRACT:",
            _render_finish_contract(),
        ])

    if repair_note:
        sections.extend(["", "REPAIR_NOTE:", repair_note])
        valid_call_ids = list(dict.fromkeys(
            [str(ev.get("call_id")) for ev in tool_events if isinstance(ev, dict) and ev.get("call_id")]
            + sorted(batch_prior_call_ids or ())
        ))
        if valid_call_ids:
            sections.extend(["VALID_EVIDENCE_REFS:", _compact_json(valid_call_ids)])
        if prior_response:
            sections.extend(["PREVIOUS_INVALID_RESPONSE:", prior_response[:2000]])
        sections.append("Fix every validation error above and return one valid JSON object now.")

    return "\n".join(sections).strip() + "\n"


def build_worker_prompt(
    *,
    batch_id: str,
    round_id: str,
    worker_task: dict[str, Any],
    local_context_records: list[dict[str, Any]],
    action_guidance: list[dict[str, Any]],
    tool_events: list[dict[str, Any]],
    budget_rules: dict[str, Any],
    current_step: int,
    repair_note: str | None = None,
    prior_response: str | None = None,
    investigation_memory: dict[str, Any] | None = None,
    step_protocol: str = "legacy_staged",
    step_mode_override: str | None = None,
    batch_prior_facts: list[str] | None = None,
    batch_prior_call_ids: set[str] | None = None,
    task_progress_state: dict[str, Any] | None = None,
) -> str:
    if step_protocol == "adaptive":
        resolved_mode = step_mode_override or (
            "final_synthesis"
            if current_step >= int(budget_rules.get("max_steps") or 10)
            else ("initial_plan_and_acquire" if current_step == 1 else "iterative_verification")
        )
        return build_adaptive_worker_prompt(
            batch_id=batch_id,
            round_id=round_id,
            worker_task=worker_task,
            local_context_records=local_context_records,
            action_guidance=action_guidance,
            tool_events=tool_events,
            budget_rules=budget_rules,
            current_step=current_step,
            step_mode=resolved_mode,
            repair_note=repair_note,
            prior_response=prior_response,
            investigation_memory=investigation_memory,
            batch_prior_facts=batch_prior_facts,
            batch_prior_call_ids=batch_prior_call_ids,
            task_progress_state=task_progress_state,
        )
    task_id = str(worker_task.get("task_id") or "unknown_task")
    hypothesis_id = str(worker_task.get("hypothesis_id")
                        or "unknown_hypothesis")
    max_steps = int(budget_rules.get("max_steps") or 0)
    investigation_stage = _step_investigation_stage(current_step, max_steps)
    investigation_stage_objectives = _build_investigation_stage_objectives(
        investigation_stage)
    investigation_guidance = _build_investigation_guidance_lines(
        investigation_stage)

    # Determine step mode for contract selection
    is_reasoning_stage = investigation_stage in {
        "bootstrap", "strategy_refinement", "interpretation", "investigation_review"
    }
    is_action_stage = investigation_stage in {
        "evidence_acquisition_1", "evidence_acquisition_2", "final_verification"
    }
    is_final_synthesis = investigation_stage == "final_synthesis"
    # Coverage tracking starts at step 5 (evidence_acquisition_2 onward)
    has_coverage_tracking = investigation_stage in {
        "evidence_acquisition_2", "investigation_review", "final_verification", "final_synthesis"
    }
    # Completion guidance for step 7 (final_verification) and step 8 (final_synthesis)
    has_completion_guidance = investigation_stage in {
        "final_verification", "final_synthesis"
    }

    output_examples: list[str] = []
    step_rules: list[str] = []

    if is_reasoning_stage:
        step_rules.extend(
            [
                "This is a reasoning-only step.",
                "Do not propose actions and do not finish the task on this step.",
                "Return decision='continue' with a short bounded reasoning update.",
            ]
        )

        output_examples.extend(
            [
                "=== OUTPUT CONTRACT ===",
                _render_reasoning_only_contract(),
                "",
                "=== FIELD RULES ===",
                "decision must be 'continue'.",
            ]
        )

    elif is_action_stage:
        step_rules.extend(
            [
                "This is an action window for grounded evidence acquisition.",
                "Select the non-redundant actions (typically 2-4 when multiple distinct questions or targets remain) that maximize uncertainty reduction.",
                "Every action inside this step's actions[] array must target a unique (action_class, feature_name, related_feature_name); never emit duplicate actions in the same step.",
                "Do not repeat an already completed (action_class, feature_name) check recorded in EXECUTION_HISTORY.",
                "Only return decision='continue' if all unresolved questions are answered or no non-redundant bounded actions remain.",
            ]
        )

        output_examples.extend(
            [
                "IF decision='action':",
                _render_action_contract(),
                "",
                "FIELD RULES:",
                "decision must be 'action'.",
                "action_class must be one of the allowed action classes.",
                "context_ref must be one of the allowed local_context_refs.",
                "related_feature_name must be a non-empty string when present.",
                "related_feature_name is OPTIONAL.",
                "IF NOT REQUIRED, OMIT THE FIELD COMPLETELY.",
                "DO NOT EMIT related_feature_name WITH '', ' ', null, OR ANY EMPTY VALUE.",
                "ONLY INCLUDE related_feature_name FOR PAIRWISE ACTIONS (relation_verification OR BIVARIATE shortcut_verification).",
                "You may follow up to 2 partner features surfaced in EXECUTION_HISTORY summary_metrics (top_partner or pair).",
                "",
                "IF decision='continue':",
                _render_reasoning_only_contract(),
                "",
                "FIELD RULES:",
                "decision must be 'continue'.",
            ]
        )

    else:
        step_rules.extend(
            [
                "This is the final synthesis step.",
                "Do not propose actions.",
                "Return decision='finish' with the authoritative worker_result for this task.",
                "EPISTEMIC HONESTY RULES:",
                "- Report ONLY metrics, signals, and sample sizes actually observed in EXECUTION_HISTORY.",
                "- Distinguish correlation (label_corr / pearson_corr) from shortcut predictability (cv_balanced_acc) and from row-identical equivalence.",
                "- Never claim temporal evolution, cross-partition drift, causal mechanisms, or deduplication effects unless a tool actually tested them.",
                "- If extreme_class_imbalance or low minority_support (<100) appears, cite the minority sample size alongside cv_balanced_acc.",
            ]
        )

        output_examples.extend(
            [
                "=== OUTPUT CONTRACT ===",
                _render_finish_contract(),
                "",
                "=== FIELD RULES ===",
                "decision must be 'finish'.",
                "status must be one of: completed, partial, failed, inconclusive.",
                "evidence_refs must contain one or more call_id values from EXECUTION_HISTORY.",
                "Do NOT use weak_signal_ids, context_refs, or any other identifiers from LOCAL_CONTEXT as evidence_refs.",
            ]
        )

    sections: list[str] = [
        "ROLE:",
        "You are the Worker. Stay inside one bounded local worker task after Router and before Aggregation.",
        "You are part of a forensic dataset auditing system focused on identifying structural irregularities, representation-sensitive patterns, shortcut-like signals, unstable dependencies, and epistemically suspicious regularities inside telemetry datasets.",
        "You are a bounded forensic investigator operating on localized telemetry evidence. Your role is to reduce uncertainty through local evidence acquisition while preserving epistemic caution and provenance integrity.",
        "Your role is not to optimize predictive performance or maximize classification accuracy.",
        "Do not reroute, rank, replan globally, aggregate across workers, or mutate canonical state.",
        "Use action_class values only. Do not mention exact tool names.",
        "Context summaries are not equivalent to locally observed evidence.",
        "When no local evidence exists yet, budget remains available, unresolved tensions remain, and bounded actions are available, prefer bounded evidence acquisition before finishing inconclusive.",
        "",
        "=== OUTPUT COMPLIANCE ===",
        "Return exactly one valid JSON object matching the schema below (no markdown, no code fences, no extra fields).",
        "",
        "HIGH-VALUE VERIFICATION RULES:",
        "When local evidence suggests that a specific feature or small feature set may act as a shortcut-like signal, label-sensitive separator, leakage candidate, or unusually strong predictor, direct verification should be treated as HIGH VALUE evidence acquisition.",
        "Examples include:",
        "- strong class-conditioned concentration,",
        "- suspicious separability,",
        "- unusually low entropy within one class,",
        "- near-deterministic thresholds,",
        "- repeated observations that a feature may dominate prediction,",
        "- explicit shortcut-like signals reported by previous observations.",
        "",
        "When direct verification remains available, prefer obtaining direct evidence before spending most of the remaining budget on additional indirect exploration.",
        "",
        "Confirming or rejecting a plausible shortcut candidate is usually more valuable than collecting additional weak supporting evidence.",
        "",
        "TASK:",
        _json_block(
            {
                "batch_id": batch_id,
                "round_id": round_id,
                "task_id": task_id,
                "hypothesis_id": hypothesis_id,
                "task_scope": worker_task.get("task_scope"),
                "allowed_actions": worker_task.get("allowed_actions", []),
                "local_context_refs": worker_task.get("local_context_refs", []),
                "stop_conditions": worker_task.get("stop_conditions", []),
            }
        ),
        "",
        "ACTION_GUIDANCE:",
        _json_block(action_guidance),
        "",
        "LOCAL_CONTEXT:",
        _json_block(local_context_records),
    ]

    # Phase 2: Feature summaries injected through first action window (steps 1-3)
    if investigation_stage in {"bootstrap", "strategy_refinement", "evidence_acquisition_1"}:
        feature_summaries = _build_feature_summaries(local_context_records)
        if feature_summaries:
            sections.extend([
                "",
                "FEATURE_SUMMARIES:",
                _json_block(feature_summaries),
                "",
                "Use these grounded feature summaries through initial evidence acquisition to prioritize direct verification.",
            ])

    # Phase 3: Investigation memory — system-provided reference state
    investigation_memory_block = _build_investigation_memory(
        investigation_memory)
    sections.extend([
        "",
        "INVESTIGATION_MEMORY:",
        _json_block(investigation_memory_block),
        "",
        "Use INVESTIGATION_MEMORY as the current investigation reference.",
        "The 'task_goal' describes what you need to resolve.",
        "The 'current_strategy' describes the investigation approach.",
        "'high_priority_targets' are features that most need verification.",
        "'verified_targets' are features already confirmed.",
        "'remaining_targets' are features still needing verification.",
        "'open_questions' are unresolved questions that need answers.",
        "'completion_criteria' define what constitutes sufficient resolution.",
        "'constraints' are boundaries the investigation must respect.",
    ])

    # Phase 5: Coverage tracking (starts at step 5)
    if has_coverage_tracking:
        coverage = _build_coverage_tracking(investigation_memory)
        sections.extend([
            "",
            "COVERAGE_TRACKING:",
            _json_block(coverage),
        ])

    # Phase 6: Completion guidance (steps 7 and 8)
    if has_completion_guidance:
        sections.extend([
            "",
            *_build_completion_guidance(),
        ])

    sections.extend([
        "",
        "EXECUTION_HISTORY:",
        _json_block(_history_snapshot(tool_events)),
        "",
        "BUDGET:",
        _json_block(
            {
                "current_step": current_step,
                "max_steps": budget_rules.get("max_steps"),
                "max_retries": budget_rules.get("max_retries"),
                "step_mode": investigation_stage,
            }
        ),
        "",
        "INVESTIGATION_STAGE:",
        investigation_stage.replace("_", " ").title(),
        "",
        *investigation_guidance,
        "",
        *investigation_stage_objectives,
        "",
        "STEP_RULES:",
        *step_rules,
        "",
        "OUTPUT_RULES:",
        "Return exactly one JSON object.",
        *output_examples,
        "Only cite evidence_refs that already appeared in EXECUTION_HISTORY (call_id values from tool events).",
        "Do NOT use weak_signal_ids, context_refs, or any other identifiers from LOCAL_CONTEXT as evidence_refs.",
        "Keep findings local and grounded in observed signals or explicit failure limits.",
    ])

    if repair_note:
        sections.extend([
            "",
            "REPAIR_NOTE:",
            repair_note,
        ])
        if is_final_synthesis and tool_events:
            valid_call_ids = list(dict.fromkeys(
                str(event.get("call_id"))
                for event in tool_events
                if isinstance(event, dict) and event.get("call_id")
            ))
            if valid_call_ids:
                sections.extend([
                    "",
                    "VALID_EVIDENCE_REFS:",
                    _json_block(valid_call_ids),
                    "Use ONLY call_id strings listed in VALID_EVIDENCE_REFS for evidence_refs.",
                ])
        if prior_response:
            bounded_prior = prior_response if len(prior_response) <= 2500 else (
                prior_response[:2500] + "\n...[truncated]..."
            )
            sections.extend([
                "",
                "PREVIOUS_INVALID_RESPONSE:",
                bounded_prior,
            ])
        sections.append(
            "Correct the last response and return one valid JSON object now."
        )

    return "\n".join(sections).strip() + "\n"