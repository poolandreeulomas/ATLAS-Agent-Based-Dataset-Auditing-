"""Parser for Critic model output (supports v3 inter_round, v3 final_audit, and legacy v2)."""

from __future__ import annotations

import json
from typing import Any

from json_repair import repair_json


LEGACY_TOP_LEVEL_FIELDS = {"batch_id", "round_id", "critic_observations"}
V3_INTER_ROUND_REQUIRED = {"batch_id", "round_id", "mode", "rubric", "round_verdict", "directives"}
V3_FINAL_AUDIT_REQUIRED = {"batch_id", "round_id", "mode", "overall_audit_verdict", "claim_verification_ledger"}


def _strip_code_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```") and stripped.endswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3:
            return "\n".join(lines[1:-1]).strip()
    return stripped


def is_v3_payload(payload: dict[str, Any]) -> bool:
    if not isinstance(payload, dict):
        return False
    mode = str(payload.get("mode") or "").strip()
    if mode in {"inter_round", "final_audit"}:
        return True
    if "rubric" in payload and "directives" in payload:
        return True
    if "claim_verification_ledger" in payload:
        return True
    return False


def parse_critic_response(response_text: str) -> dict[str, Any]:
    try:
        payload = json.loads(_strip_code_fences(response_text))
    except json.JSONDecodeError:
        print("[JSON_RECOVERY] attempting repair")
        text = _strip_code_fences(response_text)
        try:
            repaired_text = repair_json(text)
            payload = json.loads(repaired_text)
            print("[JSON_RECOVERY] repair successful")
        except Exception:
            print("[JSON_RECOVERY] repair failed")
            raise ValueError("critic response is not valid JSON")

    if not isinstance(payload, dict):
        raise ValueError("critic response must be a JSON object")

    # Unwrap optional wrapper objects
    for wrapper_key in ("critic_output", "critic_verdict", "critic_audit", "critic_observations"):
        inner = payload.get(wrapper_key)
        if isinstance(inner, dict) and {"batch_id", "round_id"}.issubset(set(inner.keys())):
            payload = inner
            break

    keys = set(payload.keys())

    if V3_INTER_ROUND_REQUIRED.issubset(keys):
        return payload

    if V3_FINAL_AUDIT_REQUIRED.issubset(keys):
        return payload

    if LEGACY_TOP_LEVEL_FIELDS.issubset(keys):
        return payload

    raise ValueError(
        "critic response must match v3 inter_round, v3 final_audit, or legacy critic_observations schema"
    )
