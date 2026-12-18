"""Validation helpers for the Phase 3A Critic runtime."""

from __future__ import annotations

import re
from typing import Any

from atlas.components.critic.contracts import (
    CRITICAL_ONLY_TARGET_MODULES,
    MAX_CRITIC_DIRECTIVES,
    MAX_CRITIC_OBSERVATIONS,
    MAX_INSTRUCTION_CHARS,
    MAX_OBSERVED_ISSUE_CHARS,
    MAX_PROMPT_SNIPPET_CHARS,
    MAX_RATIONALE_CHARS,
    MAX_SUGGESTION_CHARS,
    VALID_ACTIONS_BY_MODULE,
    VALID_CLAIM_STATUSES,
    VALID_MODULE_NAMES,
    VALID_OBSERVATION_TYPES,
    VALID_OVERALL_AUDIT_VERDICTS,
    VALID_PRIORITIES,
    VALID_PRIOR_OUTCOMES,
    VALID_REPORT_ACTIONS,
    VALID_ROUND_VERDICTS,
    VALID_RUBRIC_AXES,
    VALID_RUBRIC_VERDICTS,
    VALID_TARGET_MODULES,
)


_CRITIC_CONTEXT_FIELDS = {
    "critic_input_min",
    "semantic_landscape_summary",
    "hypothesis_universe",
    "investigation_history",
    "ranking_history",
    "investigation_outcomes",
    "active_hypothesis_gaps",
}
_CRITIC_INPUT_MIN_FIELDS = {
    "batch_id",
    "round_id",
}
_SEMANTIC_LANDSCAPE_REGION_FIELDS = {
    "region_id",
    "kind",
    "status",
}
_HYPOTHESIS_UNIVERSE_ITEM_FIELDS = {
    "hypothesis_id",
    "status",
    "one_line_summary",
}
_ACTIVE_GAP_ITEM_FIELDS = {
    "hypothesis_id",
    "open_gaps",
}
_INVESTIGATION_HISTORY_FIELDS = {
    "round_id",
    "selected_hypothesis_ids",
    "state_version_start",
    "state_version_end",
}
_RANKING_HISTORY_FIELDS = {
    "round_id",
    "candidate_hypothesis_ids",
    "selected_hypothesis_ids",
}
_INVESTIGATION_OUTCOME_FIELDS = {
    "round_id",
    "hypothesis_id",
    "revision_delta",
    "new_findings_count",
    "resolved_gaps_count",
    "state_change_summary",
}
_CRITIC_OBSERVATIONS_PAYLOAD_FIELDS = {
    "batch_id",
    "round_id",
    "critic_observations",
}
_CRITIC_OBSERVATION_FIELDS = {
    "observation_id",
    "observation_type",
    "target_module",
    "priority",
    "hypothesis_ids",
    "rationale",
    "guidance",
    "prompt_snippet",
}
_FORBIDDEN_SUGGESTION_PATTERNS = {
    "state_mutation": re.compile(r"\bmutate\b.+\bcanonical\s+state\b|\boverwrite\b.+\bstate\b", re.IGNORECASE),
}


def _error(field: str, message: str) -> dict[str, str]:
    return {"field": field, "message": message}


def _report(
    *,
    ok: bool,
    errors: list[dict[str, str]],
    warnings: list[dict[str, str]] | None = None,
    stats: dict[str, Any] | None = None,
    forbidden_language_hits: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ok": ok,
        "errors": errors,
        "warnings": warnings or [],
    }
    if stats is not None:
        payload["stats"] = stats
    if forbidden_language_hits is not None:
        payload["forbidden_language_hits"] = forbidden_language_hits
    return payload


def _is_non_empty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _string_list(value: object, *, allow_empty: bool = True) -> list[str] | None:
    if not isinstance(value, list):
        return None

    normalized: list[str] = []
    for item in value:
        if not _is_non_empty_string(item):
            return None
        normalized.append(str(item).strip())

    if not allow_empty and not normalized:
        return None
    return list(dict.fromkeys(normalized))


def _int_value(value: object) -> int | None:
    try:
        return int(value)
    except Exception:
        return None


def _collect_forbidden_language(field_name: str, value: object) -> list[dict[str, str]]:
    if not isinstance(value, str):
        return []

    hits: list[dict[str, str]] = []
    for code, pattern in _FORBIDDEN_SUGGESTION_PATTERNS.items():
        if pattern.search(value):
            hits.append({"field": field_name, "code": code})
    return hits


_VALID_REGION_KINDS = {
    "redundancy_region",
    "dependency_region",
    "concentration_region",
    "low_diversity_region",
    "localized_separability_region",
    "representation_sensitive_region",
    "topology_motif_region",
    "mixed_structural_region",
}


def validate_critic_input_bundle(
    critic_context: dict[str, Any],
    *,
    expected_batch_id: str,
    expected_round_id: str,
) -> dict[str, Any]:
    raw = critic_context if isinstance(critic_context, dict) else {}
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    if not isinstance(critic_context, dict):
        errors.append(
            _error("critic_context", "critic_context must be an object."))

    unsupported_fields = sorted(set(raw.keys()) - _CRITIC_CONTEXT_FIELDS)
    if unsupported_fields:
        errors.append(
            _error(
                "critic_context",
                f"critic_context contains unsupported fields: {unsupported_fields}.",
            )
        )

    critic_input_min = raw.get("critic_input_min")
    if not isinstance(critic_input_min, dict):
        errors.append(_error("critic_input_min",
                      "critic_input_min must be an object."))
        critic_input_min = {}
    else:
        unsupported_fields = sorted(
            set(critic_input_min.keys()) - _CRITIC_INPUT_MIN_FIELDS)
        if unsupported_fields:
            errors.append(_error(
                "critic_input_min", f"critic_input_min contains unsupported fields: {unsupported_fields}."))

    for key, expected_value in (("batch_id", expected_batch_id), ("round_id", expected_round_id)):
        value = critic_input_min.get(key)
        if not _is_non_empty_string(value):
            errors.append(
                _error(f"critic_input_min.{key}", f"{key} must be a non-empty string."))
        elif str(value).strip() != expected_value:
            errors.append(
                _error(f"critic_input_min.{key}", f"{key} must match '{expected_value}'."))

    # Validate compressed semantic landscape: {"regions": [...]}
    semantic_landscape_summary = raw.get("semantic_landscape_summary")
    region_count = 0
    if not isinstance(semantic_landscape_summary, dict):
        errors.append(_error("semantic_landscape_summary",
                      "semantic_landscape_summary must be an object."))
        semantic_landscape_summary = {}
    else:
        unsupported_fields = sorted(
            set(semantic_landscape_summary.keys()) - {"regions"})
        if unsupported_fields:
            errors.append(_error("semantic_landscape_summary",
                          f"semantic_landscape_summary must only contain 'regions'. Found: {unsupported_fields}."))
        regions = semantic_landscape_summary.get("regions")
        if not isinstance(regions, list):
            errors.append(_error("semantic_landscape_summary.regions",
                          "regions must be a list."))
            regions = []
        else:
            seen_region_ids: set[str] = set()
            for index, region in enumerate(regions):
                field_prefix = f"semantic_landscape_summary.regions[{index}]"
                if not isinstance(region, dict):
                    errors.append(_error(field_prefix, "Each region must be an object."))
                    continue
                unsupported = sorted(set(region.keys()) - _SEMANTIC_LANDSCAPE_REGION_FIELDS)
                if unsupported:
                    errors.append(_error(field_prefix, f"Unsupported fields: {unsupported}."))
                region_id = region.get("region_id")
                if not _is_non_empty_string(region_id):
                    errors.append(_error(f"{field_prefix}.region_id", "region_id must be a non-empty string."))
                else:
                    normalized_id = str(region_id).strip()
                    if normalized_id in seen_region_ids:
                        errors.append(_error(f"{field_prefix}.region_id", "region_id must be unique."))
                    seen_region_ids.add(normalized_id)
                kind = region.get("kind")
                if not _is_non_empty_string(kind):
                    errors.append(_error(f"{field_prefix}.kind", "kind must be a non-empty string."))
                elif str(kind).strip() not in _VALID_REGION_KINDS:
                    errors.append(_error(f"{field_prefix}.kind",
                                  f"kind must be a valid region kind. Got: '{kind}'."))
                status = region.get("status")
                if not _is_non_empty_string(status):
                    errors.append(_error(f"{field_prefix}.status", "status must be a non-empty string."))
            region_count = len(regions)

    # Validate lightweight hypothesis universe: [{hypothesis_id, status, one_line_summary}]
    def _validate_hypothesis_universe() -> list[dict[str, Any]]:
        items = raw.get("hypothesis_universe")
        if not isinstance(items, list):
            errors.append(_error("hypothesis_universe", "hypothesis_universe must be a list."))
            return []
        if not items:
            errors.append(_error("hypothesis_universe", "hypothesis_universe must be a non-empty list."))
        normalized: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for index, item in enumerate(items):
            field_prefix = f"hypothesis_universe[{index}]"
            if not isinstance(item, dict):
                errors.append(_error(field_prefix, "Each item must be an object."))
                continue
            unsupported = sorted(set(item.keys()) - _HYPOTHESIS_UNIVERSE_ITEM_FIELDS)
            if unsupported:
                errors.append(_error(field_prefix, f"Unsupported fields: {unsupported}."))
            hypothesis_id = item.get("hypothesis_id")
            if not _is_non_empty_string(hypothesis_id):
                errors.append(_error(f"{field_prefix}.hypothesis_id", "hypothesis_id must be a non-empty string."))
            else:
                normalized_id = str(hypothesis_id).strip()
                if normalized_id in seen_ids:
                    errors.append(_error(f"{field_prefix}.hypothesis_id", "hypothesis_id must be unique."))
                seen_ids.add(normalized_id)
            if not _is_non_empty_string(item.get("status")):
                errors.append(_error(f"{field_prefix}.status", "status must be a non-empty string."))
            if not _is_non_empty_string(item.get("one_line_summary")):
                errors.append(_error(f"{field_prefix}.one_line_summary", "one_line_summary must be a non-empty string."))
            elif len(str(item.get("one_line_summary")).strip()) > 200:
                warnings.append(_error(f"{field_prefix}.one_line_summary", "one_line_summary exceeds recommended 200 characters; continuing."))
            normalized.append(item)
        return normalized

    hypothesis_universe = _validate_hypothesis_universe()

    # Validate active_hypothesis_gaps: [{hypothesis_id, open_gaps}]
    def _validate_active_gaps() -> list[dict[str, Any]]:
        items = raw.get("active_hypothesis_gaps")
        if not isinstance(items, list):
            errors.append(_error("active_hypothesis_gaps", "active_hypothesis_gaps must be a list."))
            return []
        normalized: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for index, item in enumerate(items):
            field_prefix = f"active_hypothesis_gaps[{index}]"
            if not isinstance(item, dict):
                errors.append(_error(field_prefix, "Each item must be an object."))
                continue
            unsupported = sorted(set(item.keys()) - _ACTIVE_GAP_ITEM_FIELDS)
            if unsupported:
                errors.append(_error(field_prefix, f"Unsupported fields: {unsupported}."))
            hypothesis_id = item.get("hypothesis_id")
            if not _is_non_empty_string(hypothesis_id):
                errors.append(_error(f"{field_prefix}.hypothesis_id", "hypothesis_id must be a non-empty string."))
            else:
                normalized_id = str(hypothesis_id).strip()
                if normalized_id in seen_ids:
                    errors.append(_error(f"{field_prefix}.hypothesis_id", "hypothesis_id must be unique."))
                seen_ids.add(normalized_id)
            open_gaps = _string_list(item.get("open_gaps"))
            if open_gaps is None:
                errors.append(_error(f"{field_prefix}.open_gaps", "open_gaps must be a list of non-empty strings."))
            elif not open_gaps:
                errors.append(_error(f"{field_prefix}.open_gaps", "open_gaps must be a non-empty list."))
            normalized.append(item)
        return normalized

    active_hypothesis_gaps = _validate_active_gaps()

    def _validate_history_list(field_name: str, required_fields: set[str]) -> list[dict[str, Any]]:
        items = raw.get(field_name)
        if not isinstance(items, list) or not items:
            errors.append(
                _error(field_name, f"{field_name} must be a non-empty list."))
            return []
        normalized_items: list[dict[str, Any]] = []
        seen_round_ids: set[str] = set()
        for index, item in enumerate(items):
            field_prefix = f"{field_name}[{index}]"
            if not isinstance(item, dict):
                errors.append(
                    _error(field_prefix, "Each item must be an object."))
                continue
            unsupported_fields = sorted(set(item.keys()) - required_fields)
            if unsupported_fields:
                errors.append(
                    _error(field_prefix, f"Unsupported fields: {unsupported_fields}."))
            round_value = item.get("round_id")
            if not _is_non_empty_string(round_value):
                errors.append(
                    _error(f"{field_prefix}.round_id", "round_id must be a non-empty string."))
            else:
                normalized_round_id = str(round_value).strip()
                if normalized_round_id in seen_round_ids:
                    errors.append(_error(
                        f"{field_prefix}.round_id", f"Duplicate round_id '{normalized_round_id}'."))
                seen_round_ids.add(normalized_round_id)
            normalized_items.append(item)
        if expected_round_id and seen_round_ids and expected_round_id not in seen_round_ids:
            errors.append(_error(
                field_name, f"{field_name} must include current round '{expected_round_id}'."))
        return normalized_items

    investigation_history = _validate_history_list(
        "investigation_history", _INVESTIGATION_HISTORY_FIELDS)
    ranking_history = _validate_history_list(
        "ranking_history", _RANKING_HISTORY_FIELDS)

    investigation_outcomes = raw.get("investigation_outcomes")
    if not isinstance(investigation_outcomes, list) or not investigation_outcomes:
        errors.append(_error("investigation_outcomes",
                      "investigation_outcomes must be a non-empty list."))
        investigation_outcomes = []
    else:
        for index, item in enumerate(investigation_outcomes):
            field_prefix = f"investigation_outcomes[{index}]"
            if not isinstance(item, dict):
                errors.append(
                    _error(field_prefix, "Each item must be an object."))
                continue
            unsupported_fields = sorted(
                set(item.keys()) - _INVESTIGATION_OUTCOME_FIELDS)
            if unsupported_fields:
                errors.append(
                    _error(field_prefix, f"Unsupported fields: {unsupported_fields}."))
            if not _is_non_empty_string(item.get("round_id")):
                errors.append(
                    _error(f"{field_prefix}.round_id", "round_id must be a non-empty string."))
            elif str(item.get("round_id")).strip() != expected_round_id:
                errors.append(_error(
                    f"{field_prefix}.round_id", f"round_id must match '{expected_round_id}'."))
            if not _is_non_empty_string(item.get("hypothesis_id")):
                errors.append(_error(
                    f"{field_prefix}.hypothesis_id", "hypothesis_id must be a non-empty string."))
            if _int_value(item.get("revision_delta")) is None:
                errors.append(
                    _error(f"{field_prefix}.revision_delta", "revision_delta must be an integer."))
            for key in ("new_findings_count", "resolved_gaps_count"):
                value = _int_value(item.get(key))
                if value is None or value < 0:
                    errors.append(
                        _error(f"{field_prefix}.{key}", f"{key} must be a non-negative integer."))
            if not _is_non_empty_string(item.get("state_change_summary")):
                errors.append(_error(f"{field_prefix}.state_change_summary",
                              "state_change_summary must be a non-empty string."))

    # Cross-checks: hypothesis_ids in history/ranking/outcomes must exist in universe
    known_ids = {str(item.get("hypothesis_id", "") or "").strip()
                 for item in hypothesis_universe if _is_non_empty_string(item.get("hypothesis_id"))}
    for field_name in ("investigation_history", "ranking_history"):
        for index, item in enumerate(raw.get(field_name, []) if isinstance(raw.get(field_name), list) else []):
            if not isinstance(item, dict):
                continue
            for key in ("selected_hypothesis_ids", "candidate_hypothesis_ids"):
                ids = _string_list(item.get(key))
                if ids is None:
                    continue
                for hypothesis_id in ids:
                    if known_ids and hypothesis_id not in known_ids:
                        errors.append(_error(
                            f"{field_name}[{index}].{key}", f"Unknown hypothesis_id '{hypothesis_id}'."))

    return _report(
        ok=not errors,
        errors=errors,
        warnings=warnings,
        stats={
            "semantic_landscape_region_count": region_count,
            "hypothesis_universe_count": len(hypothesis_universe),
            "investigation_history_count": len(investigation_history),
            "ranking_history_count": len(ranking_history),
            "investigation_outcome_count": len(investigation_outcomes),
            "active_hypothesis_gap_count": len(active_hypothesis_gaps),
        },
    )


def validate_critic_observations_payload(
    critic_observations_payload: dict[str, Any],
    *,
    expected_batch_id: str,
    expected_round_id: str,
    known_hypothesis_ids: set[str],
    allowed_target_modules: set[str] | None = None,
) -> dict[str, Any]:
    raw = critic_observations_payload if isinstance(
        critic_observations_payload, dict) else {}
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    forbidden_language_hits: list[dict[str, str]] = []
    allowed_modules = set(allowed_target_modules or VALID_TARGET_MODULES)

    if not isinstance(critic_observations_payload, dict):
        errors.append(_error("critic_observations_payload",
                      "critic_observations_payload must be an object."))

    unsupported_fields = sorted(
        set(raw.keys()) - _CRITIC_OBSERVATIONS_PAYLOAD_FIELDS)
    if unsupported_fields:
        errors.append(
            _error(
                "critic_observations_payload",
                f"critic_observations_payload contains unsupported fields: {unsupported_fields}.",
            )
        )

    for key, expected_value in (("batch_id", expected_batch_id), ("round_id", expected_round_id)):
        value = raw.get(key)
        if not _is_non_empty_string(value):
            errors.append(_error(key, f"{key} must be a non-empty string."))
        elif str(value).strip() != expected_value:
            errors.append(_error(key, f"{key} must match '{expected_value}'."))

    critic_observations = raw.get("critic_observations")
    if not isinstance(critic_observations, list):
        errors.append(_error("critic_observations",
                      "critic_observations must be a list."))
        critic_observations = []
    elif len(critic_observations) > MAX_CRITIC_OBSERVATIONS:
        warnings.append(
            _error(
                "critic_observations",
                f"critic_observations exceeds recommended {MAX_CRITIC_OBSERVATIONS} items; continuing.",
            )
        )

    seen_ids: set[str] = set()
    for index, observation_item in enumerate(critic_observations):
        field_prefix = f"critic_observations[{index}]"
        if not isinstance(observation_item, dict):
            errors.append(
                _error(field_prefix, "Each critic_observation item must be an object."))
            continue
        unsupported_fields = sorted(
            set(observation_item.keys()) - _CRITIC_OBSERVATION_FIELDS)
        if unsupported_fields:
            errors.append(
                _error(field_prefix, f"Unsupported fields: {unsupported_fields}."))

        observation_id = observation_item.get("observation_id")
        if not _is_non_empty_string(observation_id):
            errors.append(_error(
                f"{field_prefix}.observation_id", "observation_id must be a non-empty string."))
        else:
            normalized_id = str(observation_id).strip()
            if normalized_id in seen_ids:
                errors.append(
                    _error(f"{field_prefix}.observation_id", "observation_id must be unique."))
            seen_ids.add(normalized_id)

        observation_type = observation_item.get("observation_type")
        if not _is_non_empty_string(observation_type):
            errors.append(_error(f"{field_prefix}.observation_type",
                          "observation_type must be a non-empty string."))
        elif str(observation_type).strip() not in VALID_OBSERVATION_TYPES:
            errors.append(_error(f"{field_prefix}.observation_type",
                          f"observation_type must be one of {sorted(VALID_OBSERVATION_TYPES)}."))

        target_module = observation_item.get("target_module")
        if not _is_non_empty_string(target_module):
            errors.append(_error(
                f"{field_prefix}.target_module", "target_module must be a non-empty string."))
        elif str(target_module).strip() not in VALID_TARGET_MODULES:
            errors.append(_error(f"{field_prefix}.target_module",
                          f"target_module must be one of {sorted(VALID_TARGET_MODULES)}."))
        elif str(target_module).strip() not in allowed_modules:
            errors.append(
                _error(
                    f"{field_prefix}.target_module",
                    f"target_module must be one of the allowed runtime targets: {sorted(allowed_modules)}.",
                )
            )

        priority = observation_item.get("priority")
        if not _is_non_empty_string(priority):
            errors.append(
                _error(f"{field_prefix}.priority", "priority must be a non-empty string."))
        elif str(priority).strip() not in VALID_PRIORITIES:
            errors.append(_error(
                f"{field_prefix}.priority", f"priority must be one of {sorted(VALID_PRIORITIES)}."))

        hypothesis_ids = _string_list(observation_item.get("hypothesis_ids"))
        if hypothesis_ids is None:
            errors.append(_error(
                f"{field_prefix}.hypothesis_ids", "hypothesis_ids must be a list of strings."))
            hypothesis_ids = []
        else:
            for hypothesis_id in hypothesis_ids:
                if hypothesis_id not in known_hypothesis_ids:
                    errors.append(_error(
                        f"{field_prefix}.hypothesis_ids", f"Unknown hypothesis_id '{hypothesis_id}'."))

        rationale = observation_item.get("rationale")
        if not _is_non_empty_string(rationale):
            errors.append(
                _error(f"{field_prefix}.rationale", "rationale must be a non-empty string."))
        elif len(str(rationale).strip()) > 250:
            warnings.append(
                _error(
                    f"{field_prefix}.rationale",
                    "rationale exceeds recommended 250 characters; continuing.",
                )
            )

        guidance = observation_item.get("guidance")
        if not _is_non_empty_string(guidance):
            errors.append(
                _error(f"{field_prefix}.guidance", "guidance must be a non-empty string."))

        prompt_snippet = observation_item.get("prompt_snippet")
        if not _is_non_empty_string(prompt_snippet):
            errors.append(_error(
                f"{field_prefix}.prompt_snippet", "prompt_snippet must be a non-empty string."))
        elif len(str(prompt_snippet).strip()) > MAX_PROMPT_SNIPPET_CHARS:
            warnings.append(
                _error(
                    f"{field_prefix}.prompt_snippet",
                    f"prompt_snippet exceeds recommended {MAX_PROMPT_SNIPPET_CHARS} characters; continuing.",
                )
            )
        forbidden_language_hits.extend(
            _collect_forbidden_language(
                f"{field_prefix}.prompt_snippet", prompt_snippet)
        )

    if forbidden_language_hits:
        warnings.extend(
            _error(hit["field"],
                   f"Semantic language flag detected ({hit['code']}).")
            for hit in forbidden_language_hits
        )

    snippet_lengths = [
        len(str(item.get("prompt_snippet", "") or "").strip())
        for item in critic_observations
        if isinstance(item, dict)
    ]
    average_snippet_length = round(
        sum(snippet_lengths) / len(snippet_lengths), 3) if snippet_lengths else 0.0

    return _report(
        ok=not errors,
        errors=errors,
        warnings=warnings,
        stats={
            "observation_count": len(critic_observations),
            "observations_committed": not errors,
            "average_prompt_snippet_length": average_snippet_length,
        },
        forbidden_language_hits=forbidden_language_hits,
    )


def validate_critic_v3_payload(
    payload: dict[str, Any],
    *,
    expected_batch_id: str,
    expected_round_id: str,
    expected_mode: str,
    known_hypothesis_ids: set[str],
    known_refs: set[str] | None = None,
    known_tool_names: set[str] | None = None,
    disabled_tools: set[str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate a v3 Critic payload using schema + existence-only checks (no heuristics).

    Returns (validation_report, sanitized_payload).
    - Disabled tools in `tool_names` are stripped with a warning.
    - `runtime` directives with no valid `cited_refs` are dropped with a warning.
    """
    raw = dict(payload) if isinstance(payload, dict) else {}
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    forbidden_language_hits: list[dict[str, str]] = []
    valid_refs = set(known_refs or set()) | set(known_hypothesis_ids or set())
    valid_tools = set(known_tool_names or set())
    disabled_set = set(disabled_tools or set())

    for key, expected_value in (
        ("batch_id", expected_batch_id),
        ("round_id", expected_round_id),
        ("mode", expected_mode),
    ):
        value = raw.get(key)
        if not _is_non_empty_string(value):
            errors.append(_error(key, f"{key} must be a non-empty string."))
        elif str(value).strip() != expected_value:
            errors.append(_error(key, f"{key} must match '{expected_value}'."))

    if expected_mode == "final_audit":
        overall = str(raw.get("overall_audit_verdict") or "").strip()
        if overall not in VALID_OVERALL_AUDIT_VERDICTS:
            errors.append(_error(
                "overall_audit_verdict",
                f"overall_audit_verdict must be one of {sorted(VALID_OVERALL_AUDIT_VERDICTS)}.",
            ))
        if not _is_non_empty_string(raw.get("overall_rationale")):
            errors.append(_error("overall_rationale", "overall_rationale must be a non-empty string."))

        ledger = raw.get("claim_verification_ledger")
        sanitized_ledger: list[dict[str, Any]] = []
        if not isinstance(ledger, list):
            errors.append(_error("claim_verification_ledger", "claim_verification_ledger must be a list."))
        else:
            seen_claim_ids: set[str] = set()
            for idx, item in enumerate(ledger):
                prefix = f"claim_verification_ledger[{idx}]"
                if not isinstance(item, dict):
                    errors.append(_error(prefix, "Each claim entry must be an object."))
                    continue
                cid = str(item.get("claim_id") or "").strip()
                if not cid:
                    errors.append(_error(f"{prefix}.claim_id", "claim_id must be non-empty."))
                elif cid in seen_claim_ids:
                    errors.append(_error(f"{prefix}.claim_id", f"Duplicate claim_id '{cid}'."))
                seen_claim_ids.add(cid)

                hid = str(item.get("hypothesis_id") or "").strip()
                if not hid:
                    errors.append(_error(f"{prefix}.hypothesis_id", "hypothesis_id must be non-empty."))
                elif known_hypothesis_ids and hid not in known_hypothesis_ids:
                    errors.append(_error(f"{prefix}.hypothesis_id", f"Unknown hypothesis_id '{hid}'."))

                if not _is_non_empty_string(item.get("finding_excerpt")):
                    errors.append(_error(f"{prefix}.finding_excerpt", "finding_excerpt must be non-empty."))
                cstatus = str(item.get("status") or "").strip()
                if cstatus not in VALID_CLAIM_STATUSES:
                    errors.append(_error(f"{prefix}.status", f"status must be one of {sorted(VALID_CLAIM_STATUSES)}."))
                raction = str(item.get("report_action") or "").strip()
                if raction not in VALID_REPORT_ACTIONS:
                    errors.append(_error(f"{prefix}.report_action", f"report_action must be one of {sorted(VALID_REPORT_ACTIONS)}."))
                cited = _string_list(item.get("cited_refs"))
                if cited is None:
                    errors.append(_error(f"{prefix}.cited_refs", "cited_refs must be a list of strings."))
                    cited = []
                else:
                    for ref in cited:
                        if valid_refs and ref not in valid_refs:
                            warnings.append(_error(f"{prefix}.cited_refs", f"Unrecognized ref '{ref}' (kept as warning)."))
                if not _is_non_empty_string(item.get("caveat_or_reason")):
                    errors.append(_error(f"{prefix}.caveat_or_reason", "caveat_or_reason must be non-empty."))
                sanitized_ledger.append({
                    "claim_id": cid,
                    "hypothesis_id": hid,
                    "finding_excerpt": str(item.get("finding_excerpt") or "").strip(),
                    "status": cstatus,
                    "cited_refs": cited,
                    "caveat_or_reason": str(item.get("caveat_or_reason") or "").strip(),
                    "report_action": raction,
                })

        blind_spots = _string_list(raw.get("unaddressed_blind_spots", []))
        if blind_spots is None:
            errors.append(_error("unaddressed_blind_spots", "unaddressed_blind_spots must be a list of strings."))
            blind_spots = []

        sanitized = {
            **raw,
            "claim_verification_ledger": sanitized_ledger,
            "unaddressed_blind_spots": blind_spots,
        }
        claim_counts = {
            s: sum(1 for c in sanitized_ledger if c["status"] == s)
            for s in sorted(VALID_CLAIM_STATUSES)
        }
        return (
            _report(
                ok=not errors,
                errors=errors,
                warnings=warnings,
                stats={
                    "mode": "final_audit",
                    "claim_count": len(sanitized_ledger),
                    "claim_counts": claim_counts,
                    "blind_spot_count": len(blind_spots),
                },
                forbidden_language_hits=forbidden_language_hits,
            ),
            sanitized,
        )

    # inter_round validation
    rubric = raw.get("rubric")
    sanitized_rubric: dict[str, dict[str, str]] = {}
    if not isinstance(rubric, dict):
        errors.append(_error("rubric", "rubric must be an object."))
    else:
        for axis in VALID_RUBRIC_AXES:
            entry = rubric.get(axis)
            if not isinstance(entry, dict):
                errors.append(_error(f"rubric.{axis}", f"Missing rubric axis '{axis}'."))
                continue
            verdict = str(entry.get("verdict") or "").strip()
            if verdict not in VALID_RUBRIC_VERDICTS:
                errors.append(_error(
                    f"rubric.{axis}.verdict",
                    f"verdict must be one of {sorted(VALID_RUBRIC_VERDICTS)}.",
                ))
            rationale = str(entry.get("rationale") or "").strip()
            if not rationale:
                errors.append(_error(f"rubric.{axis}.rationale", "rationale must be non-empty."))
            sanitized_rubric[axis] = {"verdict": verdict, "rationale": rationale}

    rverdict = str(raw.get("round_verdict") or "").strip()
    if rverdict not in VALID_ROUND_VERDICTS:
        errors.append(_error("round_verdict", f"round_verdict must be one of {sorted(VALID_ROUND_VERDICTS)}."))
    if not _is_non_empty_string(raw.get("round_verdict_rationale")):
        errors.append(_error("round_verdict_rationale", "round_verdict_rationale must be non-empty."))

    directives = raw.get("directives")
    sanitized_directives: list[dict[str, Any]] = []
    dropped_ungrounded_runtime = 0
    if not isinstance(directives, list):
        errors.append(_error("directives", "directives must be a list."))
    else:
        if len(directives) > MAX_CRITIC_DIRECTIVES:
            warnings.append(_error(
                "directives",
                f"directives exceeds recommended {MAX_CRITIC_DIRECTIVES} items; continuing.",
            ))
        seen_dir_ids: set[str] = set()
        for idx, item in enumerate(directives):
            prefix = f"directives[{idx}]"
            if not isinstance(item, dict):
                errors.append(_error(prefix, "Each directive must be an object."))
                continue
            did = str(item.get("directive_id") or "").strip()
            if not did:
                errors.append(_error(f"{prefix}.directive_id", "directive_id must be non-empty."))
            elif did in seen_dir_ids:
                errors.append(_error(f"{prefix}.directive_id", f"Duplicate directive_id '{did}'."))
            seen_dir_ids.add(did)

            target = str(item.get("target_module") or "").strip()
            if target not in VALID_TARGET_MODULES:
                errors.append(_error(f"{prefix}.target_module", f"target_module must be one of {sorted(VALID_TARGET_MODULES)}."))
            action = str(item.get("action") or "").strip()
            allowed_actions = VALID_ACTIONS_BY_MODULE.get(target, set())
            if target in VALID_TARGET_MODULES and action not in allowed_actions:
                errors.append(_error(
                    f"{prefix}.action",
                    f"action '{action}' invalid for target_module '{target}'; allowed: {sorted(allowed_actions)}.",
                ))
            priority = str(item.get("priority") or "").strip()
            if priority not in VALID_PRIORITIES:
                errors.append(_error(f"{prefix}.priority", f"priority must be one of {sorted(VALID_PRIORITIES)}."))
            if target in CRITICAL_ONLY_TARGET_MODULES and priority != "high":
                warnings.append(_error(
                    f"{prefix}.priority",
                    f"{target} only receives critical ('high') directives; '{did}' will be logged but not injected.",
                ))

            hids = _string_list(item.get("hypothesis_ids", []))
            if hids is None:
                errors.append(_error(f"{prefix}.hypothesis_ids", "hypothesis_ids must be a list of strings."))
                hids = []
            else:
                for hid in hids:
                    if known_hypothesis_ids and hid not in known_hypothesis_ids:
                        errors.append(_error(f"{prefix}.hypothesis_ids", f"Unknown hypothesis_id '{hid}'."))

            tnames = _string_list(item.get("tool_names", []))
            if tnames is None:
                errors.append(_error(f"{prefix}.tool_names", "tool_names must be a list of strings."))
                tnames = []
            else:
                cleaned_tools: list[str] = []
                for tname in tnames:
                    if tname in disabled_set:
                        warnings.append(_error(f"{prefix}.tool_names", f"Stripped disabled tool '{tname}'."))
                        continue
                    if valid_tools and tname not in valid_tools:
                        warnings.append(_error(f"{prefix}.tool_names", f"Unknown tool_name '{tname}' (stripped)."))
                        continue
                    cleaned_tools.append(tname)
                tnames = cleaned_tools

            fnames = _string_list(item.get("feature_names", []))
            if fnames is None:
                errors.append(_error(f"{prefix}.feature_names", "feature_names must be a list of strings."))
                fnames = []

            cited = _string_list(item.get("cited_refs", []))
            if cited is None:
                errors.append(_error(f"{prefix}.cited_refs", "cited_refs must be a list of strings."))
                cited = []
            valid_cited: list[str] = []
            for ref in cited:
                if valid_refs and ref not in valid_refs:
                    warnings.append(_error(f"{prefix}.cited_refs", f"Unrecognized ref '{ref}'."))
                else:
                    valid_cited.append(ref)

            rationale = str(item.get("rationale") or "").strip()
            if not rationale:
                errors.append(_error(f"{prefix}.rationale", "rationale must be non-empty."))
            elif len(rationale) > MAX_RATIONALE_CHARS:
                warnings.append(_error(f"{prefix}.rationale", f"rationale exceeds {MAX_RATIONALE_CHARS} chars; continuing."))

            instruction = str(item.get("instruction") or "").strip()
            if not instruction:
                errors.append(_error(f"{prefix}.instruction", "instruction must be non-empty."))
            elif len(instruction) > MAX_INSTRUCTION_CHARS:
                warnings.append(_error(f"{prefix}.instruction", f"instruction exceeds {MAX_INSTRUCTION_CHARS} chars; continuing."))

            forbidden_language_hits.extend(_collect_forbidden_language(f"{prefix}.instruction", instruction))

            # Ungrounded runtime directives are dropped rather than blindly executed.
            if target == "runtime" and not valid_cited:
                dropped_ungrounded_runtime += 1
                warnings.append(_error(
                    prefix,
                    f"Dropped ungrounded runtime directive '{did}' (requires at least one valid cited_ref).",
                ))
                continue

            sanitized_directives.append({
                "directive_id": did,
                "target_module": target,
                "action": action,
                "priority": priority,
                "hypothesis_ids": hids,
                "tool_names": tnames,
                "feature_names": fnames,
                "cited_refs": valid_cited if valid_refs else cited,
                "rationale": rationale,
                "instruction": instruction,
            })

    prior_assessments = raw.get("prior_directive_assessments", [])
    sanitized_assessments: list[dict[str, str]] = []
    if not isinstance(prior_assessments, list):
        errors.append(_error("prior_directive_assessments", "prior_directive_assessments must be a list."))
    else:
        for idx, item in enumerate(prior_assessments):
            prefix = f"prior_directive_assessments[{idx}]"
            if not isinstance(item, dict):
                errors.append(_error(prefix, "Each assessment must be an object."))
                continue
            did = str(item.get("directive_id") or "").strip()
            outcome = str(item.get("outcome") or "").strip()
            note = str(item.get("note") or "").strip()
            if not did:
                errors.append(_error(f"{prefix}.directive_id", "directive_id must be non-empty."))
            if outcome not in VALID_PRIOR_OUTCOMES:
                errors.append(_error(f"{prefix}.outcome", f"outcome must be one of {sorted(VALID_PRIOR_OUTCOMES)}."))
            sanitized_assessments.append({"directive_id": did, "outcome": outcome, "note": note})

    if forbidden_language_hits:
        warnings.extend(
            _error(hit["field"], f"Semantic language flag detected ({hit['code']}).")
            for hit in forbidden_language_hits
        )

    sanitized = {
        **raw,
        "rubric": sanitized_rubric,
        "directives": sanitized_directives,
        "prior_directive_assessments": sanitized_assessments,
    }
    return (
        _report(
            ok=not errors,
            errors=errors,
            warnings=warnings,
            stats={
                "mode": "inter_round",
                "round_verdict": rverdict,
                "directive_count": len(sanitized_directives),
                "observation_count": len(sanitized_directives),
                "observations_committed": not errors,
                "dropped_ungrounded_runtime": dropped_ungrounded_runtime,
                "prior_assessment_count": len(sanitized_assessments),
            },
            forbidden_language_hits=forbidden_language_hits,
        ),
        sanitized,
    )
