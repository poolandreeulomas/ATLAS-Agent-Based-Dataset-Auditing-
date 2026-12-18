"""Contracts and defaults for the Phase 3A Critic runtime (v3 LLM-as-a-Judge)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


SCHEMA_VERSION = "phase3a.critic.v3"
LEGACY_SCHEMA_VERSION = "phase3a.critic.v2"

VALID_CRITIC_MODES = {"inter_round", "final_audit"}

MAX_CRITIC_OBSERVATIONS = 3
MAX_CRITIC_DIRECTIVES = 6
MAX_RATIONALE_CHARS = 350
MAX_INSTRUCTION_CHARS = 400
MAX_PROMPT_SNIPPET_CHARS = 180

VALID_TARGET_MODULES = {
    "hypothesis_ranking",
    "planner",
    "router",
    "state_manager",
    "investigation_analysis",
    "runtime",
}
LEGACY_TARGET_MODULES = {
    "investigation_analysis",
    "hypothesis_ranking",
    "planner",
}
# Planner and Router are only disturbed by critical (priority == "high") directives;
# Hypothesis Ranking is the primary steering lever.
CRITICAL_ONLY_TARGET_MODULES = {"planner", "router"}

VALID_PRIORITIES = {"high", "medium", "low"}

VALID_RUBRIC_AXES = (
    "substantive_progress",
    "epistemic_calibration",
    "inquiry_and_routing",
    "coverage_and_opportunity_cost",
    "closure_discipline",
)
VALID_RUBRIC_VERDICTS = {"PASS", "CONCERN", "FAIL"}
VALID_ROUND_VERDICTS = {"CONTINUE", "CONVERGED", "PLATEAU"}

VALID_PRIOR_OUTCOMES = {
    "followed_effective",
    "followed_ineffective",
    "partially_followed",
    "ignored",
    "overridden_justified",
}

VALID_ACTIONS_BY_MODULE: dict[str, set[str]] = {
    "hypothesis_ranking": {
        "prioritize",
        "deprioritize",
        "rotate_in",
        "keep_active",
    },
    "planner": {
        "sharpen_discriminator",
        "tighten_router_constraints",
        "add_dataset_check",
        "avoid_redundant_check",
        "merge_overlap",
    },
    "router": {
        "fix_task_decomposition",
        "broaden_allowed_actions",
        "narrow_task_scope",
        "respect_router_constraint",
        "avoid_cached_repeat",
    },
    "state_manager": {
        "review_closure",
        "preserve_contradiction",
        "calibrate_status",
        "deduplicate_gaps",
    },
    "investigation_analysis": {
        "reframe_hypothesis",
        "split_hypothesis",
        "merge_hypothesis",
    },
    "runtime": {
        "cooldown_hypothesis",
        "reserve_rotation_slot",
        "stop_early",
    },
}

# Final-round Pre-Report Judge (mode == "final_audit")
VALID_OVERALL_AUDIT_VERDICTS = {"SOLID", "NEEDS_CAVEATS", "WEAK"}
VALID_CLAIM_STATUSES = {"VERIFIED", "QUALIFIED", "CONTESTED", "UNSUPPORTED"}
VALID_REPORT_ACTIONS = {
    "include",
    "include_with_caveat",
    "move_to_unverified",
    "exclude",
}

# Legacy v2 observation types retained for compatibility with historical runs/tests.
VALID_OBSERVATION_TYPES = {
    "underexplored_hypothesis",
    "underexplored_region",
    "premature_convergence",
    "exploration_bias",
    "weak_signal_neglect",
    "diminishing_returns",
    "persistent_unresolved_tension",
    "investigation_imbalance",
    "high_uncertainty_high_potential",
    "investigation_focus",
    "productive_active_line",
}

_ACTION_TO_LEGACY_OBS_TYPE: dict[str, str] = {
    "prioritize": "high_uncertainty_high_potential",
    "deprioritize": "diminishing_returns",
    "rotate_in": "underexplored_hypothesis",
    "keep_active": "productive_active_line",
    "sharpen_discriminator": "investigation_focus",
    "tighten_router_constraints": "investigation_focus",
    "add_dataset_check": "underexplored_region",
    "avoid_redundant_check": "diminishing_returns",
    "merge_overlap": "investigation_imbalance",
    "fix_task_decomposition": "investigation_focus",
    "broaden_allowed_actions": "exploration_bias",
    "narrow_task_scope": "investigation_focus",
    "respect_router_constraint": "investigation_focus",
    "avoid_cached_repeat": "diminishing_returns",
    "review_closure": "premature_convergence",
    "preserve_contradiction": "persistent_unresolved_tension",
    "calibrate_status": "persistent_unresolved_tension",
    "deduplicate_gaps": "investigation_focus",
    "reframe_hypothesis": "investigation_focus",
    "split_hypothesis": "investigation_focus",
    "merge_hypothesis": "investigation_imbalance",
    "cooldown_hypothesis": "diminishing_returns",
    "reserve_rotation_slot": "underexplored_hypothesis",
    "stop_early": "diminishing_returns",
}

# Compatibility aliases retained for historical loaders and review surfaces.
MAX_MODULE_FEEDBACK_ITEMS = MAX_CRITIC_OBSERVATIONS
MAX_OBSERVED_ISSUE_CHARS = MAX_RATIONALE_CHARS
MAX_SUGGESTION_CHARS = MAX_PROMPT_SNIPPET_CHARS
VALID_MODULE_NAMES = VALID_TARGET_MODULES | {
    "semantic_extraction",
    "worker",
    "aggregation",
    "critic",
    "tools",
}


def _clone_json_like(value: Any) -> Any:
    try:
        return deepcopy(value)
    except Exception:
        return value


def _normalized_text(value: Any, default: str) -> str:
    return str(value or default).strip() or default


def _truncate_snippet(text: str, max_chars: int = MAX_PROMPT_SNIPPET_CHARS) -> str:
    stripped = str(text or "").strip()
    if len(stripped) <= max_chars:
        return stripped
    return stripped[: max_chars - 3].rstrip() + "..."


def directives_to_legacy_observations(
    directives: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Derive a v2-compatible critic_observations list from v3 directives."""
    items: list[dict[str, Any]] = []
    for idx, directive in enumerate(directives or [], start=1):
        if not isinstance(directive, dict):
            continue
        action = str(directive.get("action") or "").strip()
        target_module = str(directive.get("target_module") or "").strip()
        instruction = str(directive.get("instruction") or "").strip()
        rationale = str(directive.get("rationale") or "").strip()
        items.append(
            {
                "observation_id": str(directive.get("directive_id") or f"dir_{idx:03d}").strip(),
                "observation_type": _ACTION_TO_LEGACY_OBS_TYPE.get(action, "investigation_focus"),
                "target_module": target_module,
                "priority": str(directive.get("priority") or "medium").strip(),
                "hypothesis_ids": list(directive.get("hypothesis_ids") or []),
                "rationale": rationale,
                "guidance": instruction,
                "prompt_snippet": _truncate_snippet(instruction),
            }
        )
    return items


def build_critic_observations_payload(
    *,
    batch_id: str,
    round_id: str,
    critic_observations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a legacy v2 critic_observations payload."""
    return {
        "batch_id": _normalized_text(batch_id, "unknown_batch"),
        "round_id": _normalized_text(round_id, "unknown_round"),
        "critic_observations": _clone_json_like(critic_observations),
    }


def build_critic_inter_round_payload(
    *,
    batch_id: str,
    round_id: str,
    rubric: dict[str, dict[str, str]],
    round_verdict: str,
    round_verdict_rationale: str,
    directives: list[dict[str, Any]],
    prior_directive_assessments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a v3 inter-round Critic payload with backward-compatible critic_observations."""
    cloned_directives = _clone_json_like(directives or [])
    return {
        "schema_version": SCHEMA_VERSION,
        "batch_id": _normalized_text(batch_id, "unknown_batch"),
        "round_id": _normalized_text(round_id, "unknown_round"),
        "mode": "inter_round",
        "rubric": _clone_json_like(rubric or {}),
        "round_verdict": _normalized_text(round_verdict, "CONTINUE"),
        "round_verdict_rationale": str(round_verdict_rationale or "").strip(),
        "directives": cloned_directives,
        "prior_directive_assessments": _clone_json_like(prior_directive_assessments or []),
        "critic_observations": directives_to_legacy_observations(cloned_directives),
    }


def build_critic_final_audit_payload(
    *,
    batch_id: str,
    round_id: str,
    overall_audit_verdict: str,
    overall_rationale: str,
    claim_verification_ledger: list[dict[str, Any]],
    unaddressed_blind_spots: list[str] | None = None,
) -> dict[str, Any]:
    """Build a v3 final-round Pre-Report Judge payload."""
    return {
        "schema_version": SCHEMA_VERSION,
        "batch_id": _normalized_text(batch_id, "unknown_batch"),
        "round_id": _normalized_text(round_id, "unknown_round"),
        "mode": "final_audit",
        "overall_audit_verdict": _normalized_text(overall_audit_verdict, "NEEDS_CAVEATS"),
        "overall_rationale": str(overall_rationale or "").strip(),
        "claim_verification_ledger": _clone_json_like(claim_verification_ledger or []),
        "unaddressed_blind_spots": [
            str(item).strip()
            for item in (unaddressed_blind_spots or [])
            if str(item or "").strip()
        ],
        "directives": [],
        "critic_observations": [],
    }
