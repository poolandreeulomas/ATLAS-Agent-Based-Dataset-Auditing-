"""Prompt assembly for the Phase 3A Planner."""

from __future__ import annotations

import json
import re
from typing import Any


_PROMPT_SANITIZE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?<![a-z])top[-_]ranked(?![a-z])",
     re.IGNORECASE), "high-salience"),
    (re.compile(r"(?<![a-z])ranked(?![a-z])", re.IGNORECASE), "prominent"),
    (re.compile(r"(?<![a-z])ranking(?![a-z])",
     re.IGNORECASE), "relative importance"),
)


def _sanitize_forbidden_terms(payload: Any) -> Any:
    if isinstance(payload, dict):
        return {
            key: _sanitize_forbidden_terms(value)
            for key, value in payload.items()
        }
    if isinstance(payload, list):
        return [_sanitize_forbidden_terms(item) for item in payload]
    if not isinstance(payload, str):
        return payload

    sanitized = payload
    for pattern, replacement in _PROMPT_SANITIZE_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


def _render_json_block(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True)


def _render_critic_guidance_section(critic_guidance: list[str] | None) -> str:
    normalized_guidance = [
        snippet.strip()
        for snippet in critic_guidance or []
        if isinstance(snippet, str) and snippet.strip()
    ]
    if not normalized_guidance:
        return ""
    return "\n".join(
        [
            "=== CRITICAL CRITIC DIRECTIVES (COMPLY-OR-EXPLAIN) ===",
            "Only critical (high-priority) planning directives are forwarded here from the Critic judge.",
            "Address each directive directly in your `key_checks` / `router_constraints`, OR include an entry in the optional top-level `critic_override_justifications` list explaining why it was overridden.",
            *[f"- {snippet}" for snippet in normalized_guidance],
            "",
        ]
    )


def _render_output_contract() -> str:
    return """
{
  "batch_id": string,
  "round_id": string,
  "planner_strategies": [
    {
      "strategy_id": string,
      "hypothesis_id": string,
      "strategic_objective": string,
      "key_checks": [string],
      "success_criteria": [string],
      "router_constraints": [string]
    }
  ]
}
"""


def build_planner_prompt(
    *,
    batch_id: str,
    round_id: str,
    projected_selected_context: dict[str, Any],
    projected_planner_round_context: dict[str, Any],
    critic_guidance: list[str] | None = None,
    repair_note: str | None = None,
    prior_response: str | None = None,
) -> str:
    sanitized_selected_context = _sanitize_forbidden_terms(
        projected_selected_context)
    selected_count = sanitized_selected_context.get("selected_count", 0)
    critic_guidance_block = _render_critic_guidance_section(
        _sanitize_forbidden_terms(critic_guidance) if critic_guidance else None
    )

    lines = [
            "=== OUTPUT COMPLIANCE ===",
            "Return exactly one valid JSON object matching the schema below (no markdown, no code fences, no extra fields). Ensure `router_constraints` is a list of strings.",
            "",
            "=== ROLE ===",
            "You are the Phase 3A Planner module.",
            "You operate after Hypothesis Ranking and before the Router.",
            "You are part of a forensic dataset auditing system focused on identifying structural irregularities, representation-sensitive patterns, shortcut-like signals, unstable dependencies, and epistemically suspicious regularities inside telemetry datasets.",
            "You translate investigable uncertainty into bounded verification-oriented strategic directions without operational decomposition.",
            "Your role is not to optimize predictive performance or maximize classification accuracy.",
            "",
            "=== OBJECTIVE ===",
            f"Produce exactly one planner_strategy per selected hypothesis for round_id={round_id} in batch_id={batch_id}.",
            f"Convert the {selected_count} already-selected hypotheses into bounded investigation strategy for this round.",
            "",
            "=== BOUNDARIES ===",
            "The hypotheses are already selected. Do not rerank, defer, replace, or reject them.",
            "Do not emit exact tool calls, task packaging, worker sequencing, or execution parameters.",
            "Do not rewrite hypothesis meaning or invent new hypotheses.",
            "Define what should be learned now, what checks matter now, what useful progress would look like, and what the Router must preserve.",
            "Preserve adversarial pressure by including both strengthening and weakening directions inside key_checks and success_criteria when useful.",
            "",
            critic_guidance_block,
            "=== OUTPUT CONTRACT ===",
            _render_output_contract(),
            "",
            "=== FIELD RULES ===",
            "All list fields MUST be JSON arrays. Use [] for empty lists. Never emit null for any list field.",
            "Keep `key_checks`, `success_criteria`, and `router_constraints` concise (each entry <= 240 characters), strategic, and Router-ready.",
            "Ground `key_checks` in the concrete feature names inside `substrate_ref_features` (never target/label columns, and only request dataset-wide duplication or row-order checks when relevant; cite ref IDs only, never \"__dataset__\" as a ref ID).",
            "OBSERVABLE VS UNOBSERVABLE BOUNDARY: Only propose checks verifiable from the single CSV tabular partition (per-feature distributions and dominant values, raw vs deduplicated single/pair shortcuts, conditional marginal contribution, pairwise/per-class correlation, local/multivariate neighborhood consistency, exact/feature-only duplicate label conflicts, and row-order clustering). NEVER request checks requiring external train/test partitions, raw PCAP packet payloads, missing IP/host identifiers, or timestamps absent from the CSV.",
            "If `partition_class_summary.is_single_class` is true, class-conditioned shortcut and label-association checks are inapplicable; direct strategy toward duplication, zero-variance, redundancy, and single-class feature profiles.",
            "",
            "=== SEMANTIC GOVERNANCE NOTES ===",
            "Prefer descriptive, probabilistic, and evidence-grounded phrasing in explanatory fields (for example `key_checks`, `success_criteria`, and `router_constraints`).",
            "Terms such as 'cause', 'artifact', 'validate', 'confirm', 'prove', 'plan', 'prioritiz', 'route', or 'worker' may trigger semantic governance flags in logs, but they do not invalidate the output.",
            "If those terms appear, favor neutral reformulations when practical. Examples:",
            "- Instead of 'X causes Y' write 'X may be associated with Y' or 'evidence suggests an association between X and Y'.",
            "- Instead of 'we should validate' write 'this pattern is consistent with evidence and may merit further verification'.",
            "- Instead of 'artifact' write 'observable pattern' or 'signal consistent with a family of patterns'.",
            "Keep explanations conservative, evidence-grounded, and action-neutral.",
            "",
            "=== ROUND CONTEXT ===",
            _render_json_block(projected_planner_round_context),
            "",
            "=== SELECTED HYPOTHESIS CONTEXT ===",
            _render_json_block(sanitized_selected_context),
        ]
    if repair_note:
        lines.extend([
            "",
            "REPAIR_NOTE:",
            repair_note,
        ])
        if prior_response:
            lines.extend([
                "",
                "PREVIOUS_INVALID_RESPONSE (fix every error above; ensure every key_checks/success_criteria/router_constraints entry is <= 240 characters):",
                prior_response[:4000],
            ])
    return "\n".join(lines)