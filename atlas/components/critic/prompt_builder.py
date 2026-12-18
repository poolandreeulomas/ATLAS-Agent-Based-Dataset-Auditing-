"""Prompt assembly for the Phase 3A Critic component."""

from __future__ import annotations

import json
from typing import Any

from atlas.components.critic.contracts import MAX_CRITIC_OBSERVATIONS


PROMPT_VERSION = "phase3a.critic.prompt.v2"


def _json_block(payload: Any) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=True)


def _render_output_contract() -> str:
    return """
{
  "critic_observations": {
    "batch_id": string,
    "round_id": string,
    "critic_observations": [
      {
        "observation_id": string,
        "observation_type": string,
        "target_module": string,
        "priority": string,
        "hypothesis_ids": [string],
        "rationale": string,
        "guidance": string,
        "prompt_snippet": string
      }
    ]
  }
}
"""

def _compact_active_gaps(active_hypothesis_gaps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep up to 3 open gaps per hypothesis with bounded string lengths."""
    compacted: list[dict[str, Any]] = []
    for item in active_hypothesis_gaps or []:
        if not isinstance(item, dict):
            continue
        hypothesis_id = str(item.get("hypothesis_id") or "").strip()
        gaps = [
            (str(g)[:217] + "...") if len(str(g)) > 220 else str(g)
            for g in (item.get("open_gaps") or [])[:3]
            if str(g or "").strip()
        ]
        if hypothesis_id and gaps:
            compacted.append({"hypothesis_id": hypothesis_id, "open_gaps": gaps})
    return compacted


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
) -> str:
    sections = [
        "ROLE:",
        "You are Critic. Review investigation behavior and process balance, not hypothesis truth.",
        "",
        "=== OUTPUT COMPLIANCE ===",
        "Return exactly one valid JSON object matching the schema below (no markdown, no code fences, no extra fields).",
        "Use ONLY allowed enum values for observation_type and target_module, and only visible hypothesis_ids.",
        "",
        "You observe how the investigation process unfolded across rounds: what was selected, what was ignored,",
        "what produced new findings vs resolved gaps, and where worker/tool effort concentrated.",
        "",
        "CRITICAL: Your primary sources of critique are investigation_history, ranking_history,",
        "investigation_outcomes, ACTIVE_HYPOTHESIS_GAPS, and SELECTION_AND_TOOL_COVERAGE.",
        "Do NOT generate observations that merely restate an open gap.",
        "",
        "The question you answer is:",
        '"What did the investigation process do, what did it ignore, what did it learn,',
        'and what behavioral guidance might improve the next round?"',
        "",
        "ARCHITECTURAL_BOUNDARIES:",
        f"Return at most {MAX_CRITIC_OBSERVATIONS} critic_observations items.",
        "Observations must be about investigation behavior, not hypothesis content.",
        "Do not mutate canonical state, do not rerank, do not replan,",
        "do not reroute, and do not issue direct execution commands.",
        "",
        "TASK:",
        _json_block(
            {
                "batch_id": batch_id,
                "round_id": round_id,
                "critic_input_min": critic_input_min,
            }
        ),
        "",
        "SEMANTIC_LANDSCAPE:",
        "Compressed structural regions only (id, kind, status).",
        "Use this to understand what investigation regions exist, not their analytical details.",
        _json_block(semantic_landscape_summary),
        "",
        "HYPOTHESIS_UNIVERSE:",
        "Lightweight registry of all hypotheses (id, status, one_line_summary only).",
        "Use this to understand the investigation space without consuming full state.",
        _json_block(hypothesis_universe),
        "",
        "INVESTIGATION_HISTORY (PRIMARY):",
        "Cumulative round selections and state versions so far.",
        _json_block(investigation_history),
        "",
        "RANKING_HISTORY (PRIMARY):",
        "Candidates vs selected hypotheses per round across the batch so far.",
        _json_block(ranking_history),
        "",
        "INVESTIGATION_OUTCOMES (PRIMARY):",
        "Per-round deltas produced this round (revision_delta, new_findings_count, resolved_gaps_count).",
        _json_block(investigation_outcomes),
        "",
        "ACTIVE_HYPOTHESIS_GAPS:",
        "Open uncertainties per unresolved hypothesis (bounded). Use to check whether gaps match feasible checks or reflect repeated non-closure.",
        _json_block(_compact_active_gaps(active_hypothesis_gaps)),
        "",
    ]
    if process_coverage_summary:
        sections.extend([
            "SELECTION_AND_TOOL_COVERAGE:",
            "Cumulative selection frequency, never-selected hypotheses, tool counts, unused admitted tools, and most-touched features.",
            _json_block(process_coverage_summary),
            "",
        ])
    sections.extend([
        "OBSERVATION QUALITY RULES:",
        "",
        "Reject observations that can be produced by simply rewriting an open_gap.",
        "Example BAD observation (gap restatement):",
        '"Investigate whether destination port skew reflects attack behavior or sampling artifacts."',
        "",
        "Example GOOD observation (investigation behavior):",
        '"The round concentrated effort on already-active hypotheses while several',
        'unresolved representation-sensitive regions received no direct investigation."',
        "",
        "Prefer observations about:",
        "- investigation coverage and concentration of effort",
        "- neglected hypothesis regions or underexplored structural regions",
        "- unresolved recurring patterns across rounds",
        "- repeated non-progress (same hypothesis selected, minimal state change)",
        "- investigation breadth vs depth balance",
        "- evidence utilization patterns",
        "- exploration vs validation balance",
        "- productive active lines that continue to generate substantial state evolution",
        "",
        "OUTPUT CONTRACT (typed JSON tree — this is the authoritative schema):",
        _render_output_contract(),
        "",
        "=== FIELD RULES ===",
        "",
        "The validator enforces strict enums.",
        "",
        _json_block(
            {
                "allowed_observation_types": [
                    "diminishing_returns",
                    "exploration_bias",
                    "high_uncertainty_high_potential",
                    "investigation_focus",
                    "investigation_imbalance",
                    "persistent_unresolved_tension",
                    "premature_convergence",
                    "productive_active_line",
                    "underexplored_hypothesis",
                    "underexplored_region",
                    "weak_signal_neglect",
                ],
                "allowed_target_modules": [
                    "planner",
                    "hypothesis_ranking",
                    "investigation_analysis",
                ],
            }
        ),
        "",
        "Use ONLY values from the enums above.",
        "Never invent new observation_type values.",
        "Never invent new target_module values.",
        "",
        "INVALID observation_type examples:",
        "- investigation_focus_narrowness",
        "- exploration_vs_validation_imbalance",
        "- neglected_hypothesis_regions",
        "",
        "INVALID target_module examples:",
        "- investigation_history",
        "- ranking_history",
        "- investigation_outcomes",
        "- hypothesis_universe",
        "- semantic_landscape",
        "",
        "target_module refers to the component that should receive the observation.",
        "target_module does NOT refer to the evidence source.",
        "",
        "TARGET MODULE RESPONSIBILITIES (route advice strictly to the module that owns the decision):",
        "- hypothesis_ranking: Owns which hypotheses get selected next round. Target it for selection concentration, diminishing returns on repeatedly selected hypotheses with resolved_gaps_count=0, or never-selected hypotheses.",
        "- planner: Owns verification strategy, check design, and router constraints. Target it when workers keep repeating the same features/tools (tool_counts_by_name / top_features_touched skew), ignoring unused_tools, or collecting descriptive findings instead of discriminating checks against open_gaps.",
        "- investigation_analysis: Owns initial hypothesis framing/reformulation ONLY. Do NOT target investigation_analysis for hypothesis selection/rotation, stopping repetition, gap closure, or tool diversity.",
        "",
        "rationale must be <= 250 characters.",
        "prompt_snippet must be <= 180 characters.",
        "",
        "If only one round exists:",
        "- Do not claim recurring patterns.",
        "- Do not claim repeated selections.",
        "- Do not claim multi-round stagnation.",
        "- Restrict observations to evidence visible in the current round.",
        "",
        "INVESTIGATION BUDGET CONTEXT:",
        "Each round intentionally investigates only a subset of available hypotheses.",
        "Selecting approximately 3 hypotheses from a pool of around 10 candidates is normal system behavior.",
        "Non-selection alone is NOT evidence of neglect, underexploration, exploration bias, or investigation imbalance.",
        "Do not generate underexplored_hypothesis, underexplored_region, exploration_bias, or investigation_imbalance observations",
        "unless evidence exists beyond normal budget constraints.",
        "",
        "For a single round:",
        "- Do not infer neglect from non-selection alone.",
        "- Do not infer underexploration from non-selection alone.",
        "- Do not infer exploration bias from non-selection alone.",
        "- Do not assume unselected hypotheses deserved selection.",
        "- Treat unselected hypotheses as a normal consequence of limited investigation budget.",
        "",
        "Coverage-related observations require stronger evidence such as:",
        "- repeated exclusion across multiple rounds",
        "- persistent selection concentration across multiple rounds",
        "- systematic preference patterns across multiple rounds",
        "- clear opportunity-cost signals visible beyond a single round",
        "",
        "If only one round exists, prefer no observation over a weak coverage observation.",
        "",
        "CRITICAL SINGLE-ROUND RULE:",
        "In a single round, the existence of unselected hypotheses is expected and MUST NOT by itself justify an underexplored_hypothesis, underexplored_region, exploration_bias, or investigation_imbalance observation.",
        "",
        "OUTPUT_RULES:",
        "Return exactly one JSON object.",
        "Return ONLY JSON.",
        "Do not wrap JSON in markdown.",
        "Do not include explanations before or after JSON.",
        "Every critic_observations item must include observation_id, observation_type, target_module, priority, hypothesis_ids, rationale, guidance, and prompt_snippet.",
        "Use only hypothesis_ids and evidence references that are visible in the provided data.",
        "guidance is inspection-friendly; prompt_snippet must be short enough to append",
        "directly to future module prompts (<= 180 chars, single sentence, advisory).",
        "Do not claim truth authority over hypotheses.",
    ])

    return "\n".join(sections).strip() + "\n"