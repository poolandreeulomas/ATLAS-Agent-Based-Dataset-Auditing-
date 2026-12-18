"""Contracts and defaults for the Phase 3A Worker runtime."""

from __future__ import annotations

from typing import Any


SCHEMA_VERSION = "phase3a.worker.v1"
DEFAULT_MAX_WORKER_STEPS = 10
DEFAULT_MAX_RETRIES = 1
VALID_WORKER_STATUSES = {
    "completed",
    "partial",
    "failed",
    "inconclusive",
}


_DATASET_SCOPED_TOOLS = {
    "duplication_analysis",
    "row_order_leakage_analysis",
}


def _normalize_conditioning_list(raw_rel: str) -> str:
    if "," not in raw_rel:
        return raw_rel
    parts = sorted({p.strip() for p in raw_rel.split(",") if p.strip()})
    return ",".join(parts)


def canonical_tool_key(
    tool_name: str,
    feature_name: str | None,
    related_feature_name: str | None = None,
) -> tuple[str, str, str]:
    """Build a canonical cache key independent of context_ref or pair ordering."""
    t = str(tool_name or "").strip().lower()
    if t in _DATASET_SCOPED_TOOLS:
        return (t, "__dataset__", "")
    f1 = str(feature_name or "").strip()
    if t == "subgroup_stratified_analysis" and not f1:
        f1 = "__auxiliary__"
    f2 = str(related_feature_name or "").strip()
    if t == "conditional_feature_analysis" and f2:
        f2 = _normalize_conditioning_list(f2)
    if t == "feature_relation" and f1 and f2:
        a, b = sorted((f1, f2))
        return (t, a, b)
    return (t, f1, f2)


def canonical_action_signature(
    action_class: str,
    feature_name: str | None,
    related_feature_name: str | None = None,
) -> tuple[str, str, str]:
    """Build a canonical action signature without context_ref."""
    ac = str(action_class or "").strip()
    if ac in {"duplication_verification", "order_structure_verification"}:
        return (ac, "__dataset__", "")
    f1 = str(feature_name or "").strip()
    if ac == "subgroup_stratification_verification" and not f1:
        f1 = "__auxiliary__"
    f2 = str(related_feature_name or "").strip()
    if ac == "conditional_contribution_verification" and f2:
        f2 = _normalize_conditioning_list(f2)
    if ac == "relation_verification" and f1 and f2:
        a, b = sorted((f1, f2))
        return (ac, a, b)
    return (ac, f1, f2)


def format_compact_fact_line(
    *,
    call_id: str,
    action_class: str,
    feature_name: str | None,
    related_feature_name: str | None,
    compact_summary: dict[str, Any],
    signals: list[str],
    max_line_chars: int = 280,
) -> str:
    """Format one verified tool observation as a single high-density line without cutting mid-token."""
    target = str(feature_name or "__dataset__")
    if related_feature_name:
        target = f"{target}|{related_feature_name}"
    parts: list[str] = []
    for k, v in compact_summary.items():
        if isinstance(v, dict):
            inner = ",".join(f"{ik}:{iv}" for ik, iv in list(v.items())[:4])
            parts.append(f"{k}={{{inner}}}")
        else:
            parts.append(f"{k}={v}")
    prefix = f"[{call_id}] {action_class}({target}): "
    sig_str = f" sigs=[{','.join(signals[:3])}]" if signals else ""

    if not parts:
        line = prefix + "ok" + sig_str
        return line if len(line) <= max_line_chars else (line[: max_line_chars - 3] + "...")

    kept: list[str] = []
    budget = max_line_chars - len(prefix) - len(sig_str)
    cur_len = 0
    for token in parts:
        add_len = len(token) + (1 if kept else 0)
        if kept and cur_len + add_len > budget:
            break
        if not kept and len(token) > max(40, budget):
            kept.append(token[: max(37, budget - 3)] + "...")
            break
        kept.append(token)
        cur_len += add_len
    line = prefix + " ".join(kept) + sig_str
    if len(line) > max_line_chars:
        return line[: max_line_chars - 3] + "..."
    return line


def build_worker_output(
    *,
    batch_id: str,
    round_id: str,
    worker_result: dict[str, Any],
) -> dict[str, Any]:
    return {
        "batch_id": str(batch_id or "unknown_batch").strip() or "unknown_batch",
        "round_id": str(round_id or "unknown_round").strip() or "unknown_round",
        "worker_result": dict(worker_result or {}),
    }