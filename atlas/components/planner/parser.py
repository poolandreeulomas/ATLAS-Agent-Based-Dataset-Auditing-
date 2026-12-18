"""Strict parser for Planner model output."""

from __future__ import annotations

import json
from typing import Any

from json_repair import repair_json


TOP_LEVEL_FIELDS = {
    "batch_id",
    "round_id",
    "planner_strategies",
}


def _strip_code_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```") and stripped.endswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3:
            return "\n".join(lines[1:-1]).strip()
    return stripped


def parse_planner_response(response_text: str) -> dict[str, Any]:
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
            raise ValueError("planner response is not valid JSON")

    if not isinstance(payload, dict):
        raise ValueError("planner response must be a JSON object")

    if set(payload.keys()) == {"planner_round_output"}:
        payload = payload["planner_round_output"]
    elif set(payload.keys()) == {"planner_output"}:
        payload = payload["planner_output"]

    if not isinstance(payload, dict):
        raise ValueError("planner_round_output must be a JSON object")

    keys = set(payload.keys())
    optional_fields = {"critic_override_justifications"}
    if not (TOP_LEVEL_FIELDS <= keys <= (TOP_LEVEL_FIELDS | optional_fields)):
        raise ValueError(
            "planner response must contain exactly batch_id, round_id, planner_strategies"
        )

    return payload