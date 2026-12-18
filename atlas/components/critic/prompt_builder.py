"""Prompt assembly for the Phase 3A Critic component (v3 LLM-as-a-Judge)."""

from __future__ import annotations

import json
from typing import Any

from atlas.components.critic.contracts import (
    MAX_CRITIC_DIRECTIVES,
    VALID_ACTIONS_BY_MODULE,
    VALID_CLAIM_STATUSES,
    VALID_OVERALL_AUDIT_VERDICTS,
    VALID_REPORT_ACTIONS,
    VALID_ROUND_VERDICTS,
    VALID_RUBRIC_AXES,
    VALID_RUBRIC_VERDICTS,
)


PROMPT_VERSION = "phase3a.critic.prompt.v3"


def _json_block(payload: Any) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=True, default=str)


def _compact_json_block(payload: Any) -> str:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=True, default=str)


def _render_inter_round_output_contract() -> str:
    return """
{
  "batch_id": string,
  "round_id": string,
  "mode": "inter_round",
  "rubric": {
    "substantive_progress": { "verdict": "PASS|CONCERN|FAIL", "rationale": string },
    "epistemic_calibration": { "verdict": "PASS|CONCERN|FAIL", "rationale": string },
    "inquiry_and_routing": { "verdict": "PASS|CONCERN|FAIL", "rationale": string },
    "coverage_and_opportunity_cost": { "verdict": "PASS|CONCERN|FAIL", "rationale": string },
    "closure_discipline": { "verdict": "PASS|CONCERN|FAIL", "rationale": string }
  },
  "round_verdict": "CONTINUE|CONVERGED|PLATEAU",
  "round_verdict_rationale": string,
  "directives": [
    {
      "directive_id": string,
      "target_module": "hypothesis_ranking|planner|router|state_manager|investigation_analysis|runtime",
      "action": string,
      "priority": "high|medium|low",
      "hypothesis_ids": [string],
      "tool_names": [string],
      "feature_names": [string],
      "cited_refs": [string],
      "rationale": string,
      "instruction": string
    }
  ],
  "prior_directive_assessments": [
    {
      "directive_id": string,
      "outcome": "followed_effective|followed_ineffective|partially_followed|ignored|overridden_justified",
      "note": string
    }
  ]
}
"""


def _render_final_audit_output_contract() -> str:
    return """
{
  "batch_id": string,
  "round_id": string,
  "mode": "final_audit",
  "overall_audit_verdict": "SOLID|NEEDS_CAVEATS|WEAK",
  "overall_rationale": string,
  "claim_verification_ledger": [
    {
      "claim_id": string,
      "hypothesis_id": string,
      "finding_excerpt": string,
      "status": "VERIFIED|QUALIFIED|CONTESTED|UNSUPPORTED",
      "cited_refs": [string],
      "caveat_or_reason": string,
      "report_action": "include|include_with_caveat|move_to_unverified|exclude"
    }
  ],
  "unaddressed_blind_spots": [string]
}
"""


def _compact_active_gaps(active_hypothesis_gaps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    compacted: list[dict[str, Any]] = []
    for item in active_hypothesis_gaps or []:
        if not isinstance(item, dict):
            continue
        hypothesis_id = str(item.get("hypothesis_id") or "").strip()
        gaps = [
            (str(g)[:217] + "...") if len(str(g)) > 220 else str(g)
            for g in (item.get("open_gaps") or [])[:4]
            if str(g or "").strip()
        ]
        if hypothesis_id and gaps:
            compacted.append({"hypothesis_id": hypothesis_id, "open_gaps": gaps})
    return compacted


def build_final_audit_critic_prompt(
    *,
    batch_id: str,
    round_id: str,
    critic_dossier: dict[str, Any],
    repair_note: str | None = None,
    prior_response: str | None = None,
) -> str:
    """Build the single-shot Final-Round Pre-Report Judge prompt."""
    sections = [
        "ROLE:",
        "You are Critic running in FINAL-ROUND PRE-REPORT AUDIT mode (independent, skeptical LLM-as-a-judge).",
        "Before the final partition report is written, audit EVERY material claim across ALL hypotheses against the verified quantitative measurements, class support denominators, contradictions, and partition observability limits.",
        "",
        "=== OUTPUT COMPLIANCE ===",
        "Return exactly one valid JSON object matching the schema below (no markdown, no code fences, no extra fields).",
        f"batch_id must be '{batch_id}', round_id must be '{round_id}', mode must be 'final_audit'.",
        "",
        "WHAT TO CHECK:",
        "- Does each finding align with VERIFIED_METRICS_DIGEST and actual class_support denominators?",
        "- Are small-support classes (e.g. n < 50), single-class partitions, or raw-vs-deduplicated discrepancies properly qualified?",
        "- Are preserved_contradictions ignored or smoothed over in the hypothesis summary or findings?",
        "- Are causal or cross-partition generalization claims stated as facts without support?",
        "- Are there obvious dataset-level smells or regions left unexamined (list in unaddressed_blind_spots)?",
        "",
        "CLAIM STATUS & REPORT ACTION RULES:",
        f"- overall_audit_verdict: {sorted(VALID_OVERALL_AUDIT_VERDICTS)}",
        f"- claim status: {sorted(VALID_CLAIM_STATUSES)}",
        f"- report_action: {sorted(VALID_REPORT_ACTIONS)}",
        "  * VERIFIED -> include",
        "  * QUALIFIED -> include_with_caveat (state exact caveat/denominator in caveat_or_reason)",
        "  * CONTESTED -> move_to_unverified or include_with_caveat (explain the unresolved contradiction)",
        "  * UNSUPPORTED -> move_to_unverified or exclude (explain what is missing or contradicted)",
        "- Only cite hypothesis_ids, evidence_refs, or call_ids visible in the dossier.",
        "",
        "WORLD_AND_BUDGET:",
        _json_block(critic_dossier.get("world_and_budget") or {}),
        "",
        "ALL_HYPOTHESES (final state):",
        _compact_json_block(critic_dossier.get("all_hypotheses") or []),
        "",
        "CUMULATIVE_COVERAGE_AND_MEMORY:",
        _json_block(critic_dossier.get("cumulative_coverage_and_memory") or {}),
        "",
        "VERIFIED_METRICS_DIGEST:",
        _compact_json_block(critic_dossier.get("verified_metrics_digest") or {}),
        "",
    ]
    if critic_dossier.get("global_aggregation_summary"):
        sections.extend([
            "GLOBAL_AGGREGATION_SUMMARY:",
            _json_block(critic_dossier["global_aggregation_summary"]),
            "",
        ])
    sections.extend([
        "OUTPUT CONTRACT:",
        _render_final_audit_output_contract(),
    ])
    if repair_note:
        sections.extend([
            "",
            "=== REPAIR NOTE ===",
            repair_note,
        ])
        if prior_response:
            sections.extend([
                "PREVIOUS INVALID RESPONSE:",
                prior_response[:4000],
            ])
    return "\n".join(sections).strip() + "\n"


def build_critic_prompt(
    *,
    batch_id: str,
    round_id: str,
    critic_input_min: dict[str, Any],
    semantic_landscape_summary: dict[str, Any],
    hypothesis_universe: list[dict[str, Any]],
    investigation_history: list[dict[str, Any]],
    ranking_history: list[dict[str, Any]],
    investigation_outcomes: list[dict[str, Any]],
    active_hypothesis_gaps: list[dict[str, Any]],
    process_coverage_summary: dict[str, Any] | None = None,
    critic_dossier: dict[str, Any] | None = None,
    critic_mode: str | None = None,
    repair_note: str | None = None,
    prior_response: str | None = None,
) -> str:
    """Build the single-shot Critic LLM-as-a-judge prompt."""
    dossier = dict(critic_dossier or {})
    mode = critic_mode or str(dossier.get("mode") or "inter_round").strip() or "inter_round"
    if mode == "final_audit":
        return build_final_audit_critic_prompt(
            batch_id=batch_id,
            round_id=round_id,
            critic_dossier=dossier,
            repair_note=repair_note,
            prior_response=prior_response,
        )

    actions_map = {k: sorted(v) for k, v in sorted(VALID_ACTIONS_BY_MODULE.items())}
    sections = [
        "ROLE:",
        "You are Critic, an independent, skeptical LLM-as-a-judge overseeing an autonomous NIDS dataset audit.",
        "Evaluate BOTH (a) investigation process & routing quality and (b) epistemic calibration of claims against verified metrics.",
        "Do NOT be polite or vague. Name specific hypothesis IDs, tools, features, tasks, and evidence refs.",
        "Do NOT mutate canonical state directly; instead emit structured, evidence-grounded directives.",
        "",
        "=== OUTPUT COMPLIANCE ===",
        "Return exactly one valid JSON object matching the schema below (no markdown, no code fences, no extra fields).",
        f"batch_id must be '{batch_id}', round_id must be '{round_id}', mode must be 'inter_round'.",
        f"Return at most {MAX_CRITIC_DIRECTIVES} directives (prefer 1-4 sharp, high-value directives over noisy filler; return [] if the round was strong).",
        "",
        "=== QUALITATIVE RUBRIC (5 AXES) ===",
        f"Grade each axis as one of {sorted(VALID_RUBRIC_VERDICTS)} with a concise, evidence-backed rationale:",
        "1. substantive_progress: Compare prior vs current summary, status, open_gaps, and new_findings side by side. Did this round yield genuinely new understanding, or mostly restate/pad findings and reword the same gaps?",
        "2. epistemic_calibration: Compare new_findings and preserved_contradictions against VERIFIED_METRICS_DIGEST and class_support. Are claims proportional to evidence, or are there overclaims, small-support issues, missing raw-vs-dedup caveats, or ignored contradictions?",
        "3. inquiry_and_routing: Trace Plan (incl. router_constraints) -> Router (worker_tasks) -> Execution trace -> State delta. Did Planner specify discriminating checks? Did Router respect router_constraints, assign the needed allowed_actions, and avoid overly broad/duplicate tasks? Did workers execute cleanly or loop/error on cached/descriptive calls?",
        "4. coverage_and_opportunity_cost: Given cumulative coverage and rounds_remaining, is effort missing a higher-value hypothesis, semantic region, or untouched dataset-level check (e.g. duplication_analysis, row_order_leakage_analysis)? Are two hypotheses duplicating each other?",
        "5. closure_discipline: Are any hypotheses empirically settled or blocked by tabular observability limits (e.g. needing PCAPs, timestamps, or external splits) and ready to close? Respect single-class partitions (do NOT demand supervised tools when is_single_class is true).",
        "",
        "=== TARGET MODULE RESPONSIBILITIES & STEERING PRIORITY ===",
        "- hypothesis_ranking (PRIMARY LEVER): Owns WHICH hypotheses get investigated next round (prioritize, deprioritize, rotate_in, keep_active). Do NOT put tool-level constraints (e.g. 'do not repeat duplication_analysis' or 'use conditional_feature_analysis') inside hypothesis_ranking directives — Ranking cannot control tools.",
        "- planner (CRITICAL ONLY — only 'high' priority directives are forwarded!): Emit ONLY for critical strategic/tool flaws (e.g. repeating an already-run dataset check like duplication_analysis, repeated descriptive-only loops ignoring a decisive discriminator, missing dataset-level check, overlapping hypotheses). Lower-priority planner directives are filtered out to avoid micro-management.",
        "- router (CRITICAL ONLY — only 'high' priority directives are forwarded!): Emit ONLY for critical routing bugs (e.g. ignoring Planner's router_constraints, omitting allowed_actions required by a key_check, collapsing sibling tasks onto one ref, or repeating already-cached checks). Lower-priority router directives will be filtered out.",
        "- state_manager: Target when a hypothesis is ready for closure review (supported / refuted / closed_partial / uncertain_unobservable), needs status calibration, dropped a contradiction, or has redundant gaps.",
        "- investigation_analysis: Target ONLY to reframe, split, or merge malformed hypotheses.",
        "- runtime: High-impact controls executed by the orchestrator (cooldown_hypothesis, reserve_rotation_slot, stop_early). EVERY runtime directive MUST include at least one valid cited_ref (call_id, evidence_ref, or hypothesis_id) or it will be dropped.",
        "",
        "=== ALLOWED ENUMS ===",
        _json_block({
            "rubric_axes": list(VALID_RUBRIC_AXES),
            "rubric_verdicts": sorted(VALID_RUBRIC_VERDICTS),
            "round_verdicts": sorted(VALID_ROUND_VERDICTS),
            "actions_by_target_module": actions_map,
        }),
        "",
        "SINGLE-ROUND & DISABLED-TOOL RULES:",
        "- Never recommend a tool listed in disabled_tools.",
        "- If is_single_class is true, do not recommend supervised class-comparison tools (shortcut_analysis, conditional_feature_analysis, wasserstein, distribution_analysis for class shift).",
        "- If only 1 round has run, do not claim multi-round stagnation or neglect from non-selection alone; still evaluate epistemic calibration, plan/routing quality, and single-round progress.",
        "- For each directive, instruction MUST name the concrete hypothesis/tool/feature directly (do NOT drop IDs into vague prose).",
        "- If PRIOR_CRITIC_LEDGER contains prior directives, populate prior_directive_assessments for each one; otherwise return [].",
        "",
        "WORLD_AND_BUDGET:",
        _json_block(dossier.get("world_and_budget") or {}),
        "",
    ]

    prior_ledger = dossier.get("prior_critic_ledger")
    if prior_ledger:
        sections.extend([
            "PRIOR_CRITIC_LEDGER:",
            _json_block(prior_ledger),
            "",
        ])

    sections.extend([
        "SELECTED_HYPOTHESIS_DOSSIERS (Plan -> Routing -> Execution -> State Delta):",
        _compact_json_block(dossier.get("selected_hypothesis_dossiers") or []),
        "",
        "UNSELECTED_AND_CLOSED_UNIVERSE:",
        _json_block(dossier.get("unselected_and_closed_universe") or {}),
        "",
        "CUMULATIVE_COVERAGE_AND_MEMORY:",
        _json_block(dossier.get("cumulative_coverage_and_memory") or {}),
        "",
        "VERIFIED_METRICS_DIGEST:",
        _compact_json_block(dossier.get("verified_metrics_digest") or {}),
        "",
        "SEMANTIC_LANDSCAPE:",
        _compact_json_block(semantic_landscape_summary),
        "",
        "INVESTIGATION_HISTORY (PRIMARY):",
        _compact_json_block(investigation_history),
        "",
    ])

    if not dossier.get("selected_hypothesis_dossiers"):
        sections.extend([
            "RANKING_HISTORY (PRIMARY):",
            _compact_json_block(ranking_history),
            "",
            "ACTIVE_HYPOTHESIS_GAPS:",
            _compact_json_block(_compact_active_gaps(active_hypothesis_gaps)),
            "",
        ])
    elif active_hypothesis_gaps:
        sections.extend([
            "ACTIVE_HYPOTHESIS_GAPS:",
            _compact_json_block(_compact_active_gaps(active_hypothesis_gaps)),
            "",
        ])

    if process_coverage_summary and not dossier.get("cumulative_coverage_and_memory"):
        sections.extend([
            "SELECTION_AND_TOOL_COVERAGE:",
            _compact_json_block(process_coverage_summary),
            "",
        ])

    sections.extend([
        "OUTPUT CONTRACT:",
        _render_inter_round_output_contract(),
    ])

    if repair_note:
        sections.extend([
            "",
            "=== REPAIR NOTE ===",
            repair_note,
        ])
        if prior_response:
            sections.extend([
                "PREVIOUS INVALID RESPONSE:",
                prior_response[:4000],
            ])

    return "\n".join(sections).strip() + "\n"
