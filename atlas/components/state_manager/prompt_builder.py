"""Prompt assembly for the Phase 3A State Manager component."""

from __future__ import annotations

import json
from typing import Any

from atlas.components.state_manager.contracts import VALID_HYPOTHESIS_STATUSES


PROMPT_VERSION = "phase3a.state_manager.prompt.v1"


def _json_block(payload: Any) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=True)


def _render_output_contract() -> str:
    return """
{
  "state_delta_record": {
    "batch_id": string,
    "round_id": string,
    "hypothesis_id": string,
    "summary": string,
    "status": string,
    "evidence_refs": [
      string
    ],
    "preserved_contradictions": [
      string
    ],
    "open_gaps": [
      string
    ],
    "merged_findings": [
      string
    ],
    "update_focus": string,
    "applied_updates": [
      {
        "field": string,
        "reason": string
      }
    ]
  }
}"""

def build_state_manager_prompt(
    *,
    batch_id: str,
    round_id: str,
    hypothesis_id: str,
    state_manager_context: dict[str, Any],
    repair_note: str | None = None,
    prior_response: str | None = None,
) -> str:
    sections = [
        "GLOBAL_MISSION:",
        "Preserve one evidence-grounded canonical batch state for the active batch.",
        "The grounded structural substrate is stable. Only the targeted interpretive hypothesis may change here.",
        "",
        "=== OUTPUT COMPLIANCE ===",
        "Return exactly one valid JSON object matching the schema below (no markdown, no code fences, no extra fields).",
        "",
        "THE VALIDATOR IS AUTHORITATIVE.",
        "Every state transition and field reduction must be justified by direct evidence and documented in applied_updates.",
        "Do NOT invent unsupported transitions, and do NOT keep resolved hypotheses artificially open once empirical evidence settles them.",
        "",
        "HYPOTHESIS CLOSURE & LIFECYCLE POLICY:",
        "- Use 'supported' when direct tool evidence verifies the hypothesis and no observable in-partition gaps remain.",
        "- Use 'refuted' when direct tool evidence disproves the hypothesis.",
        "- Use 'closed_partial' when the core observable mechanism is empirically resolved and the only remaining gaps require unobservable external data (e.g., PCAP payloads, external splits, independent captures, causal provenance, or missing timestamps).",
        "- IMPORTANT: Move permanent unobservable external limitations OUT of open_gaps and record them concisely inside summary or merged_findings (as scope limitations), documenting {'field': 'open_gaps', 'reason': 'Reclassified unobservable external limitation out of actionable open_gaps'} in applied_updates. Do NOT keep unobservable external questions inside open_gaps once the observable core is verified.",
        "- Use 'uncertain_unobservable' when the hypothesis cannot be resolved from the tabular partition alone.",
        "- Keep 'active', 'emerging', 'weakened', or 'unresolved' ONLY when concrete, observable in-partition tool checks still remain.",
        "- Whenever you change status (especially to 'supported', 'refuted', 'closed_partial', or 'uncertain_unobservable'), record {'field': 'status', 'reason': '...'} in applied_updates.",
        "",
        "LOCAL_ROLE:",
        "You are State Manager. Apply one conservative, evidence-referenced, hypothesis-local update after Aggregation and before Critic or the next planning round.",
        "Do not rewrite the structural substrate, re-aggregate worker results, reroute work, replan strategy, or emit critic feedback.",
        "",
        "ARCHITECTURAL_BOUNDARIES:",
        "Prefer patch-style updates over whole-state reconstruction.",
        "Carry forward contradictions, open gaps, and traceable evidence unless the current inputs explicitly justify a bounded shift.",
        "Only emit the resulting state delta record for the targeted hypothesis.",
        "",
        "TASK:",
        _json_block(
            {
                "batch_id": batch_id,
                "round_id": round_id,
                "hypothesis_id": hypothesis_id,
                "previous_state_version": state_manager_context.get("state_version", 0),
            }
        ),
        "",
        "CURRENT_TARGET_STATE:",
        _json_block(state_manager_context.get("target_hypothesis", {})),
        "",
        "STRUCTURAL_SUBSTRATE_REFERENCE:",
        _json_block(state_manager_context.get("structural_substrate_ref", {})),
        "",
        "RECENT_REVISION_CONTEXT:",
        _json_block(state_manager_context.get("recent_revision_log", [])),
        "",
        "AGGREGATION_HANDOFF:",
        _json_block(state_manager_context.get("aggregation_handoff", {})),
        "",
    ]
    closure_notes = [
        str(n).strip()
        for n in (state_manager_context.get("closure_and_calibration_notes") or [])
        if str(n or "").strip()
    ]
    if closure_notes:
        sections.extend([
            "CLOSURE_AND_CALIBRATION_REVIEW_NOTES:",
            "Review these points when updating status, open_gaps, and contradictions. Do NOT mention external reviewers in output content fields; ground any status transition strictly in empirical evidence and observability limits.",
            *[f"- {note}" for note in closure_notes],
            "",
        ])
    sections.extend([
        "OPEN_GAP_PERSISTENCE_RULES:",
        "open_gaps are persistent state, not transient handoff data.",
        "Start from CURRENT_TARGET_STATE.open_gaps.",
        "Treat newly observed open gaps from the handoff as additions to the existing state.",
        "Do NOT replace the existing open_gaps list with the handoff list.",
        "A previously existing open gap may only disappear if it is explicitly resolved.",
        "Any resolved open gap must be documented in applied_updates.",
        "Removing an existing open gap without an explicit resolution is invalid.",
        "",
        "CONTRADICTION_PERSISTENCE_RULES:",
        "Start from CURRENT_TARGET_STATE.preserved_contradictions.",
        "Treat newly observed contradictions from the handoff as additive.",
        "Do not remove prior contradictions unless explicitly resolved and documented in applied_updates.",
        "",
        "MERGED_FINDINGS_PERSISTENCE_RULES:",
        "Start from CURRENT_TARGET_STATE.merged_findings.",
        "Merge newly supported findings from the handoff.",
        "Do not silently remove previously accepted findings.",
        "",
        "",
        "STATE HYGIENE & PRESERVATION RULES:",
        "1. evidence_refs are strictly append-only: preserve every prior and newly supplied evidence_ref.",
        "2. For open_gaps: keep ONLY concrete, observable in-partition checks still pending. Remove any prior open gap that is now empirically answered by AGGREGATION_HANDOFF, AND remove permanent unobservable external-data limitations (independent captures, PCAPs, causal mechanisms, external splits) after recording them as scope limitations in summary/merged_findings — whenever removing or revising any prior open_gap, document {'field': 'open_gaps', 'reason': '...'} in applied_updates.",
        "3. For preserved_contradictions: retain unresolved contradictions verbatim unless resolved by evidence (in which case document {'field': 'preserved_contradictions', 'reason': '...'} in applied_updates).",
        "4. For merged_findings: keep genuinely distinct verified findings; you may deduplicate or consolidate near-identical findings to prevent bloat provided you document {'field': 'merged_findings', 'reason': '...'} in applied_updates.",
        "5. If you do NOT include a field in applied_updates, copy its existing items verbatim and only append new items.",
        "",
        "STATE UPDATE MODEL:",
        "result_open_gaps = prior_open_gaps + newly_discovered_open_gaps - explicitly_resolved_open_gaps",
        "result_contradictions = prior_contradictions + newly_preserved_contradictions - explicitly_resolved_contradictions",
        "result_merged_findings = prior_findings + newly_supported_findings - explicitly_retracted_or_deduplicated_findings",
        "",
        "OUTPUT CONTRACT (typed JSON tree — this is the authoritative schema):",
        _render_output_contract(),
        "",
        "=== FIELD RULES ===",
        "The output schema is closed.",
        "The object inside state_delta_record must contain exactly and only the following fields:",
        "* batch_id",
        "* round_id",
        "* hypothesis_id",
        "* summary",
        "* status",
        "* evidence_refs",
        "* preserved_contradictions",
        "* open_gaps",
        "* merged_findings",
        "* update_focus",
        "* applied_updates",
        "Do NOT emit any additional fields.",
        "Forbidden examples include:",
        "* last_updated_round",
        "* revision_count",
        "* state_version",
        "* timestamp",
        "* confidence",
        "* metadata",
        "If an additional field is emitted, the response will fail validation.",
        "Do not attempt to track revision counters, state versions, timestamps, or bookkeeping information inside the state_delta_record.",
        "",
        "OUTPUT_RULES:",
        "Return exactly one JSON object.",
        "The output lists must represent the resulting target-hypothesis state after this round, not only the newly introduced items.",
        "Preserve all current and newly supplied evidence_refs, preserved_contradictions, open_gaps, and merged_findings unless a field is genuinely unchanged and already present.",
        "If any open_gaps remain unresolved, keep them explicit; if one is resolved, state that resolution in applied_updates.",
        f"Use only these status values: {sorted(VALID_HYPOTHESIS_STATUSES)}.",
        "Do not mention planning, worker execution, routing, critic supervision, or canonical-state commit mechanics in the content fields.",
    ])

    if repair_note:
        sections.extend([
            "",
            "REPAIR_NOTE:",
            repair_note,
        ])
        valid_evidence_refs = [
            str(ref)
            for ref in (state_manager_context.get("known_evidence_refs") or [])
            if str(ref or "").strip()
        ]
        if valid_evidence_refs:
            sections.extend([
                "",
                "VALID_EVIDENCE_REFS:",
                _json_block(valid_evidence_refs),
                "Use ONLY strings listed in VALID_EVIDENCE_REFS for evidence_refs.",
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
            "Correct the last response and return one valid JSON object matching the schema now."
        )

    return "\n".join(sections).strip() + "\n"