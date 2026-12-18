"""Validation helpers for the Phase 3A Aggregation runtime."""

from __future__ import annotations

import re
from enum import Enum
from typing import Any

from atlas.components.aggregation.contracts import MAX_UPDATE_FOCUS_CHARS
from atlas.components.worker.contracts import VALID_WORKER_STATUSES


class ValidationSeverity(str, Enum):
    FATAL = "FATAL"
    REPAIRABLE = "REPAIRABLE"
    WARNING = "WARNING"


_WORKER_RESULT_SET_FIELDS = {
    "batch_id",
    "round_id",
    "hypothesis_id",
    "worker_results",
}
_WORKER_RESULT_FIELDS = {
    "task_id",
    "hypothesis_id",
    "status",
    "findings",
    "evidence_refs",
    "contradictions",
    "limitations",
}
_AGGREGATION_HANDOFF_FIELDS = {
    "batch_id",
    "round_id",
    "hypothesis_id",
    "merged_findings",
    "preserved_contradiction_ids",
    "open_gaps",
    "update_focus",
}
_FORBIDDEN_OUTPUT_PATTERNS = {
    "planning_language": re.compile(r"\bplan(?:ning|ned|s)?\b|\breplan(?:ning|ned|s)?\b|\bstrategy\b", re.IGNORECASE),
    "state_mutation_language": re.compile(r"\bcanonical state\b|\bmutate(?:d|ion)?\b|\bcommit(?:ted)?\b.*\bstate\b|\bstate manager\b|\brefin(?:e|ement|ed)\b", re.IGNORECASE),
    "critic_language": re.compile(r"\bcritic\b|\bprocess quality\b|\bfixation\b|\bmeta[- ]?feedback\b", re.IGNORECASE),
}


def _error(field: str, message: str) -> dict[str, str]:
    return {"field": field, "message": message}


def _issue(field: str, message: str, *, severity: ValidationSeverity) -> dict[str, str]:
    return {"field": field, "message": message, "severity": severity.value}


def _report(
    *,
    ok: bool,
    errors: list[dict[str, str]],
    warnings: list[dict[str, str]] | None = None,
    severity: ValidationSeverity = ValidationSeverity.FATAL,
    repairable: bool = False,
    repaired: bool = False,
    repair_attempts: list[dict[str, Any]] | None = None,
    stats: dict[str, Any] | None = None,
    forbidden_language_hits: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ok": ok,
        "severity": severity.value,
        "repairable": repairable,
        "repaired": repaired,
        "errors": errors,
        "warnings": warnings or [],
    }
    if repair_attempts is not None:
        payload["repair_attempts"] = repair_attempts
    if stats is not None:
        payload["stats"] = stats
    if forbidden_language_hits is not None:
        payload["forbidden_language_hits"] = forbidden_language_hits
    return payload


def _is_non_empty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_string_list(value: object, *, allow_empty: bool = True) -> bool:
    if not isinstance(value, list):
        return False
    if not allow_empty and not value:
        return False
    return all(_is_non_empty_string(item) for item in value)


def _collect_forbidden_language(field_name: str, value: object) -> list[dict[str, str]]:
    if not isinstance(value, str):
        return []
    hits: list[dict[str, str]] = []
    for code, pattern in _FORBIDDEN_OUTPUT_PATTERNS.items():
        if pattern.search(value):
            hits.append({"field": field_name, "code": code})
    return hits


def _normalize_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())


_RAW_CALL_REF_PATTERN = re.compile(r"\b[a-zA-Z0-9_-]+_step_\d+_call_\d+\b")


def _extract_ungrounded_prose_refs(
    texts: list[str],
    known_evidence_refs: set[str],
) -> list[str]:
    if not known_evidence_refs:
        return []
    bad: list[str] = []
    for text in texts:
        if not isinstance(text, str):
            continue
        for match in _RAW_CALL_REF_PATTERN.findall(text):
            if match not in known_evidence_refs and match not in bad:
                bad.append(match)
    return bad


def _repair_structured_findings(
    raw_findings: Any,
    known_evidence_ids: set[str] | None,
) -> tuple[list[dict[str, Any]], list[str], list[dict[str, str]]]:
    kept_valid: list[dict[str, Any]] = []
    uncited_texts: list[str] = []
    seen_texts: set[str] = set()
    pruned_ids: list[str] = []
    all_entries: list[dict[str, Any]] = []
    for item in raw_findings:
        if not isinstance(item, dict):
            continue
        text = _normalize_text(item.get("text"))
        if not text or text in seen_texts:
            continue
        seen_texts.add(text)
        raw_ids = item.get("evidence_ids") if isinstance(item.get("evidence_ids"), list) else []
        kept_ids: list[str] = []
        for eid in raw_ids:
            if not _is_non_empty_string(eid):
                continue
            norm_eid = str(eid).strip()
            if known_evidence_ids is not None and norm_eid not in known_evidence_ids:
                pruned_ids.append(norm_eid)
                continue
            if norm_eid not in kept_ids:
                kept_ids.append(norm_eid)
        entry = {"text": text, "evidence_ids": kept_ids}
        all_entries.append(entry)
        if known_evidence_ids is None or kept_ids:
            kept_valid.append(entry)
        else:
            uncited_texts.append(text)

    actions: list[dict[str, str]] = []
    if pruned_ids:
        actions.append(
            {
                "field": "merged_findings",
                "action": "prune_unknown_evidence_ids",
                "reason": f"Removed ungrounded evidence_ids: {sorted(set(pruned_ids))}.",
            }
        )
    if kept_valid and uncited_texts:
        actions.append(
            {
                "field": "merged_findings",
                "action": "relocate_uncited_findings_to_open_gaps",
                "reason": f"Moved {len(uncited_texts)} uncited limitation/finding item(s) out of merged_findings into open_gaps.",
            }
        )
        return kept_valid, uncited_texts, actions
    return all_entries, [], actions


def repair_aggregation_handoff(
    aggregation_handoff: dict[str, Any],
    *,
    known_evidence_refs: set[str] | None = None,
    known_evidence_ids: set[str] | None = None,
    source_limitations: list[str] | None = None,
    source_gap_signal_count: int = 0,
) -> dict[str, Any]:
    raw = aggregation_handoff if isinstance(aggregation_handoff, dict) else {}
    repaired = dict(raw)
    repair_actions: list[dict[str, str]] = []

    repaired["update_focus"] = _normalize_text(repaired.get("update_focus"))

    relocated_gaps: list[str] = []
    if isinstance(repaired.get("merged_findings"), list):
        repaired["merged_findings"], relocated_gaps, finding_actions = _repair_structured_findings(
            repaired["merged_findings"],
            known_evidence_ids,
        )
        repair_actions.extend(finding_actions)

    for field_name in ("preserved_contradiction_ids", "open_gaps"):
        if not isinstance(repaired.get(field_name), list):
            continue
        normalized_items: list[str] = []
        seen: set[str] = set()
        for item in repaired[field_name]:
            text = _normalize_text(item)
            if text and text not in seen:
                seen.add(text)
                normalized_items.append(text)
        if normalized_items != list(repaired[field_name]):
            repair_actions.append(
                {
                    "field": field_name,
                    "action": "normalize_list",
                    "reason": "Whitespace and duplicate sentence normalization applied.",
                }
            )
        repaired[field_name] = normalized_items

    if relocated_gaps:
        existing_gaps = list(repaired.get("open_gaps") or []) if isinstance(repaired.get("open_gaps"), list) else []
        existing_norm = {g.lower() for g in existing_gaps}
        for gap_text in relocated_gaps:
            if gap_text.lower() not in existing_norm:
                existing_gaps.append(gap_text)
                existing_norm.add(gap_text.lower())
        repaired["open_gaps"] = existing_gaps

    current_gaps = repaired.get("open_gaps") if isinstance(repaired.get("open_gaps"), list) else []
    if not current_gaps and (source_limitations or source_gap_signal_count > 0):
        populated: list[str] = []
        seen_gaps: set[str] = set()
        for raw_lim in (source_limitations or []):
            lim_text = _normalize_text(raw_lim)
            if not lim_text:
                continue
            if len(lim_text) > 240:
                lim_text = lim_text[:237].rstrip() + "..."
            key = lim_text.lower()
            if key not in seen_gaps:
                seen_gaps.add(key)
                populated.append(lim_text)
            if len(populated) >= 5:
                break
        if not populated:
            populated.append(
                "One or more source worker tasks reported unresolved limitations or non-success status."
            )
        repaired["open_gaps"] = populated
        repair_actions.append(
            {
                "field": "open_gaps",
                "action": "populate_open_gaps_from_source_limitations",
                "reason": f"Populated {len(populated)} open_gap entry(ies) from source worker limitations/non-success signals.",
            }
        )

    return {"repaired_output": repaired, "repair_actions": repair_actions}


def validate_worker_result_set(
    worker_result_set: dict[str, Any],
    *,
    expected_task_ids: set[str] | None = None,
) -> dict[str, Any]:
    raw = worker_result_set if isinstance(worker_result_set, dict) else {}
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    if not isinstance(worker_result_set, dict):
        errors.append(_error("worker_result_set",
                      "worker_result_set must be an object."))

    unsupported_fields = sorted(set(raw.keys()) - _WORKER_RESULT_SET_FIELDS)
    if unsupported_fields:
        errors.append(
            _error(
                "worker_result_set",
                f"worker_result_set contains unsupported fields: {unsupported_fields}.",
            )
        )

    batch_id = raw.get("batch_id")
    if not _is_non_empty_string(batch_id):
        errors.append(
            _error("batch_id", "batch_id must be a non-empty string."))

    round_id = raw.get("round_id")
    if not _is_non_empty_string(round_id):
        errors.append(
            _error("round_id", "round_id must be a non-empty string."))

    hypothesis_id = raw.get("hypothesis_id")
    normalized_hypothesis_id = str(hypothesis_id).strip(
    ) if _is_non_empty_string(hypothesis_id) else ""
    if not normalized_hypothesis_id:
        errors.append(
            _error("hypothesis_id", "hypothesis_id must be a non-empty string."))

    worker_results = raw.get("worker_results")
    if not isinstance(worker_results, list) or not worker_results:
        errors.append(
            _error("worker_results", "worker_results must be a non-empty list."))
        worker_results = []

    seen_task_ids: set[str] = set()
    evidence_ref_count = 0
    contradiction_count = 0
    limitation_count = 0
    non_success_count = 0

    for index, worker_result in enumerate(worker_results):
        field_prefix = f"worker_results[{index}]"
        if not isinstance(worker_result, dict):
            errors.append(
                _error(field_prefix, "Each worker_result must be an object."))
            continue

        unsupported_worker_fields = sorted(
            set(worker_result.keys()) - _WORKER_RESULT_FIELDS)
        if unsupported_worker_fields:
            errors.append(
                _error(
                    field_prefix,
                    f"worker_result contains unsupported fields: {unsupported_worker_fields}.",
                )
            )

        task_id = worker_result.get("task_id")
        if not _is_non_empty_string(task_id):
            errors.append(_error(f"{field_prefix}.task_id",
                          "task_id must be a non-empty string."))
        else:
            normalized_task_id = str(task_id).strip()
            if normalized_task_id in seen_task_ids:
                errors.append(
                    _error(f"{field_prefix}.task_id", f"Duplicate task_id '{normalized_task_id}'."))
            seen_task_ids.add(normalized_task_id)

        result_hypothesis_id = worker_result.get("hypothesis_id")
        if not _is_non_empty_string(result_hypothesis_id):
            errors.append(_error(
                f"{field_prefix}.hypothesis_id", "hypothesis_id must be a non-empty string."))
        elif str(result_hypothesis_id).strip() != normalized_hypothesis_id:
            errors.append(
                _error(
                    f"{field_prefix}.hypothesis_id",
                    f"worker_result hypothesis_id must match '{normalized_hypothesis_id}'.",
                )
            )

        status = worker_result.get("status")
        if status not in VALID_WORKER_STATUSES:
            errors.append(
                _error(
                    f"{field_prefix}.status",
                    f"status must be one of {sorted(VALID_WORKER_STATUSES)}.",
                )
            )
        elif status not in {"completed", "partial"}:
            non_success_count += 1
            warnings.append(_error(
                f"{field_prefix}.status", f"worker_result status is '{status}' and should remain visible downstream."))

        findings = worker_result.get("findings")
        if not _is_string_list(findings):
            errors.append(
                _error(f"{field_prefix}.findings", "findings must be a list of strings."))
            findings = []

        evidence_refs = worker_result.get("evidence_refs")
        if not _is_string_list(evidence_refs):
            errors.append(_error(
                f"{field_prefix}.evidence_refs", "evidence_refs must be a list of strings."))
            evidence_refs = []
        evidence_ref_count += len(evidence_refs)

        contradictions = worker_result.get("contradictions")
        if not _is_string_list(contradictions):
            errors.append(_error(
                f"{field_prefix}.contradictions", "contradictions must be a list of strings."))
            contradictions = []
        contradiction_count += len(contradictions)

        limitations = worker_result.get("limitations")
        if not _is_string_list(limitations):
            errors.append(
                _error(f"{field_prefix}.limitations", "limitations must be a list of strings."))
            limitations = []
        limitation_count += len(limitations)

        if status in {"completed", "partial"} and not findings:
            errors.append(_error(
                f"{field_prefix}.findings", f"status '{status}' requires at least one finding."))
        if status in {"completed", "partial"} and not evidence_refs:
            errors.append(_error(f"{field_prefix}.evidence_refs",
                          f"status '{status}' requires at least one evidence_ref."))
        if status == "failed" and not limitations:
            errors.append(_error(f"{field_prefix}.limitations",
                          "failed worker_result must explain at least one limitation."))

    if expected_task_ids is not None:
        missing_task_ids = sorted(expected_task_ids - seen_task_ids)
        extra_task_ids = sorted(seen_task_ids - expected_task_ids)
        if missing_task_ids:
            errors.append(_error(
                "worker_results", f"Missing worker_results for task_ids: {missing_task_ids}."))
        if extra_task_ids:
            errors.append(_error(
                "worker_results", f"Unexpected worker_results for task_ids: {extra_task_ids}."))

    return _report(
        ok=not errors,
        errors=errors,
        warnings=warnings,
        stats={
            "worker_result_count": len(worker_results),
            "evidence_ref_count": evidence_ref_count,
            "contradiction_count": contradiction_count,
            "limitation_count": limitation_count,
            "non_success_count": non_success_count,
        },
    )


def _validate_structured_findings(
    raw_merged_findings: Any,
    *,
    source_finding_count: int,
    known_evidence_ids: set[str],
    known_evidence_refs: set[str],
) -> tuple[list[str], list[str], list[dict[str, str]]]:
    errors: list[dict[str, str]] = []
    finding_texts: list[str] = []
    collected_ids: list[str] = []

    if not isinstance(raw_merged_findings, list) or not all(
        isinstance(item, dict) for item in raw_merged_findings
    ):
        errors.append(_issue(
            "merged_findings",
            "merged_findings must be a list of {text, evidence_ids} objects.",
            severity=ValidationSeverity.FATAL,
        ))
        return finding_texts, collected_ids, errors

    if source_finding_count > 0 and not raw_merged_findings:
        errors.append(_issue(
            "merged_findings",
            "merged_findings must not be empty when worker findings are available.",
            severity=ValidationSeverity.FATAL,
        ))

    total_valid_ids = 0
    valid_finding_items = 0
    empty_id_indices: list[int] = []
    unknown_id_entries: list[tuple[int, str]] = []
    for index, item in enumerate(raw_merged_findings):
        extra_keys = sorted(set(item.keys()) - {"text", "evidence_ids"})
        if extra_keys:
            errors.append(_issue(
                f"merged_findings[{index}]",
                f"Unsupported finding keys: {extra_keys}.",
                severity=ValidationSeverity.FATAL,
            ))
        text_val = item.get("text")
        has_valid_text = _is_non_empty_string(text_val)
        if not has_valid_text:
            errors.append(_issue(
                f"merged_findings[{index}].text",
                "Finding text must be a non-empty string.",
                severity=ValidationSeverity.FATAL,
            ))
        else:
            finding_texts.append(str(text_val).strip())

        ev_ids = item.get("evidence_ids")
        if not _is_string_list(ev_ids):
            errors.append(_issue(
                f"merged_findings[{index}].evidence_ids",
                "evidence_ids must be a list of strings.",
                severity=ValidationSeverity.FATAL,
            ))
            ev_ids = []
        elif known_evidence_ids and not ev_ids:
            empty_id_indices.append(index)

        item_valid_ids = 0
        for eid in ev_ids:
            norm_eid = str(eid).strip()
            if known_evidence_ids and norm_eid not in known_evidence_ids:
                unknown_id_entries.append((index, norm_eid))
            else:
                item_valid_ids += 1
                total_valid_ids += 1
                collected_ids.append(norm_eid)
        if has_valid_text and item_valid_ids > 0:
            valid_finding_items += 1

    if empty_id_indices:
        empty_sev = ValidationSeverity.REPAIRABLE if valid_finding_items > 0 else ValidationSeverity.FATAL
        for idx in empty_id_indices:
            errors.append(_issue(
                f"merged_findings[{idx}].evidence_ids",
                "Each merged finding requires at least one evidence_id.",
                severity=empty_sev,
            ))

    if unknown_id_entries:
        sev = ValidationSeverity.REPAIRABLE if total_valid_ids > 0 else ValidationSeverity.FATAL
        for idx, bad_eid in unknown_id_entries:
            errors.append(_issue(
                f"merged_findings[{idx}].evidence_ids",
                f"Unknown evidence_id '{bad_eid}'.",
                severity=sev,
            ))
    if not collected_ids and known_evidence_refs:
        collected_ids = sorted(known_evidence_refs)
    return finding_texts, collected_ids, errors


def validate_aggregation_handoff(
    aggregation_handoff: dict[str, Any],
    *,
    expected_batch_id: str,
    expected_round_id: str,
    expected_hypothesis_id: str,
    known_evidence_refs: set[str],
    source_contradictions: list[dict[str, Any]],
    source_contradiction_ids: set[str],
    source_gap_signal_count: int,
    source_finding_count: int,
    known_evidence_ids: set[str] | None = None,
) -> dict[str, Any]:
    raw = aggregation_handoff if isinstance(aggregation_handoff, dict) else {}
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    repair_attempts: list[dict[str, Any]] = []
    forbidden_language_hits: list[dict[str, str]] = []
    resolved_evidence_ids = set(known_evidence_ids) if known_evidence_ids is not None else set()

    if not isinstance(aggregation_handoff, dict):
        errors.append(_issue("aggregation_handoff",
                      "aggregation_handoff must be an object.", severity=ValidationSeverity.FATAL))

    unsupported_fields = sorted(set(raw.keys()) - _AGGREGATION_HANDOFF_FIELDS)
    if unsupported_fields:
        errors.append(
            _issue(
                "aggregation_handoff",
                f"aggregation_handoff contains unsupported fields: {unsupported_fields}.",
                severity=ValidationSeverity.FATAL,
            )
        )

    for key, expected_value in (
        ("batch_id", expected_batch_id),
        ("round_id", expected_round_id),
        ("hypothesis_id", expected_hypothesis_id),
    ):
        value = raw.get(key)
        if not _is_non_empty_string(value):
            errors.append(_issue(
                key, f"{key} must be a non-empty string.", severity=ValidationSeverity.FATAL))
        elif str(value).strip() != expected_value:
            errors.append(_issue(
                key, f"{key} must match '{expected_value}'.", severity=ValidationSeverity.FATAL))

    finding_texts, collected_evidence_refs, finding_errors = _validate_structured_findings(
        raw.get("merged_findings"),
        source_finding_count=source_finding_count,
        known_evidence_ids=resolved_evidence_ids,
        known_evidence_refs=known_evidence_refs,
    )
    errors.extend(finding_errors)

    preserved_contradiction_ids = raw.get("preserved_contradiction_ids")
    if not _is_string_list(preserved_contradiction_ids):
        errors.append(_issue("preserved_contradiction_ids",
                      "preserved_contradiction_ids must be a list of strings.", severity=ValidationSeverity.FATAL))
        preserved_contradiction_ids = []
    else:
        for cid in preserved_contradiction_ids:
            if cid not in source_contradiction_ids:
                errors.append(
                    _issue(
                        "preserved_contradiction_ids",
                        f"Unknown preserved_contradiction_id '{cid}'.",
                        severity=ValidationSeverity.FATAL,
                    )
                )
    if source_contradiction_ids and not preserved_contradiction_ids:
        errors.append(_issue("preserved_contradiction_ids",
                      "Source contradictions must remain explicit in the handoff (at least one ID required).", severity=ValidationSeverity.FATAL))

    open_gaps = raw.get("open_gaps")
    if not _is_string_list(open_gaps):
        errors.append(_issue(
            "open_gaps", "open_gaps must be a list of strings.", severity=ValidationSeverity.FATAL))
        open_gaps = []
    if source_gap_signal_count > 0 and not open_gaps:
        errors.append(_issue(
            "open_gaps", "open_gaps must remain explicit when source limitations or non-success results exist.", severity=ValidationSeverity.REPAIRABLE))

    for bad_prose_ref in _extract_ungrounded_prose_refs(finding_texts + list(open_gaps), known_evidence_refs):
        errors.append(_issue(
            "merged_findings",
            f"Prose cited unknown evidence_ref '{bad_prose_ref}'.",
            severity=ValidationSeverity.FATAL,
        ))

    update_focus = raw.get("update_focus")
    if not _is_non_empty_string(update_focus):
        errors.append(_issue(
            "update_focus", "update_focus must be a non-empty string.", severity=ValidationSeverity.FATAL))
    elif len(str(update_focus).strip()) > MAX_UPDATE_FOCUS_CHARS:
        warnings.append(_issue(
            "update_focus",
            f"update_focus exceeds the recommended {MAX_UPDATE_FOCUS_CHARS} characters; continuing.",
            severity=ValidationSeverity.WARNING,
        ))

    for index, finding in enumerate(finding_texts):
        forbidden_language_hits.extend(_collect_forbidden_language(
            f"merged_findings[{index}]", finding))
    for index, gap in enumerate(open_gaps):
        forbidden_language_hits.extend(
            _collect_forbidden_language(f"open_gaps[{index}]", gap))
    forbidden_language_hits.extend(
        _collect_forbidden_language("update_focus", update_focus))

    if forbidden_language_hits:
        warnings.extend(
            _issue(
                hit["field"], f"Semantic language flag detected ({hit['code']}).", severity=ValidationSeverity.WARNING)
            for hit in forbidden_language_hits
        )

    if known_evidence_refs and len(set(collected_evidence_refs)) < min(1, len(known_evidence_refs)):
        warnings.append(_issue(
            "evidence_refs", "aggregation_handoff retained very little source evidence provenance.", severity=ValidationSeverity.WARNING))

    fatal_errors = [error for error in errors if error.get(
        "severity") == ValidationSeverity.FATAL.value]
    repairable_errors = [error for error in errors if error.get(
        "severity") == ValidationSeverity.REPAIRABLE.value]
    severity = ValidationSeverity.WARNING
    if fatal_errors:
        severity = ValidationSeverity.FATAL
    elif repairable_errors:
        severity = ValidationSeverity.REPAIRABLE

    ok = not fatal_errors and not repairable_errors

    return _report(
        ok=ok,
        errors=errors,
        warnings=warnings,
        severity=severity,
        repairable=bool(repairable_errors),
        repaired=False,
        repair_attempts=repair_attempts,
        stats={
            "merged_finding_count": len(finding_texts),
            "evidence_ref_count": len(collected_evidence_refs),
            "preserved_contradiction_count": len(preserved_contradiction_ids),
            "open_gap_count": len(open_gaps),
        },
        forbidden_language_hits=forbidden_language_hits,
    )
