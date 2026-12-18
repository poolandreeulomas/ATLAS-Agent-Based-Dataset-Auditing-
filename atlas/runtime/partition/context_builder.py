"""Deterministic input builders for the authoritative Phase 3A runtime."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from atlas.components.hypothesis_ranking.context_resolver import build_ranking_state_min
from atlas.components.investigation_analysis.input_builder import (
    build_analysis_context_min,
    build_analysis_iteration_context_min,
)
from atlas.components.investigation_analysis.substrate_loader import collect_valid_evidence_ids
from atlas.components.planner.context_resolver import build_planner_round_context, collect_related_substrate_refs
from atlas.components.router.context_reducer import build_router_context_min
from atlas.components.critic.runtime_artifacts import load_critic_bundle
from atlas.components.semantic_extraction.input_builder import build_overview_summary_min, build_partition_context
from atlas.data_io.dataset_config import DatasetConfig, serialize_dataset_config
from atlas.runtime.state.schema import CanonicalBatchState


DEFAULT_SELECTION_BUDGET = 3


def _string_value(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()


def _string_list(values: object) -> list[str]:
    if not isinstance(values, list):
        return []

    normalized: list[str] = []
    for value in values:
        stripped = _string_value(value)
        if stripped:
            normalized.append(stripped)
    return normalized


def _manifest_string_value(manifest: object, key: str) -> str:
    if isinstance(manifest, dict):
        return _string_value(manifest.get(key))
    return _string_value(getattr(manifest, key, ""))


def build_critic_guidance_context(previous_round_manifest: object | None) -> dict[str, Any]:
    from atlas.components.critic.contracts import CRITICAL_ONLY_TARGET_MODULES

    critic_run_path = _manifest_string_value(
        previous_round_manifest, "critic_run_path")
    previous_round_id = _manifest_string_value(
        previous_round_manifest, "round_id")
    empty_payload: dict[str, Any] = {
        "source_round_id": previous_round_id,
        "source_critic_run_path": critic_run_path,
        "mode": "",
        "round_verdict": "",
        "observations": [],
        "directives": [],
        "runtime_directives": [],
        "per_module": {},
    }
    if not critic_run_path:
        empty_payload["source_critic_run_path"] = ""
        return empty_payload

    try:
        bundle = load_critic_bundle(Path(critic_run_path).parent)
    except Exception:
        return empty_payload

    payload = dict(bundle.get("critic_observations", {}) or {})
    mode = _string_value(payload.get("mode"))
    round_verdict = _string_value(payload.get("round_verdict"))
    raw_directives = payload.get("directives") if isinstance(payload.get("directives"), list) else []
    critic_observations = payload.get("critic_observations") if isinstance(payload.get("critic_observations"), list) else []

    observations: list[dict[str, Any]] = []
    directives: list[dict[str, Any]] = []
    runtime_directives: list[dict[str, Any]] = []
    per_module: dict[str, dict[str, Any]] = {}

    def _bucket(module_name: str) -> dict[str, Any]:
        return per_module.setdefault(
            module_name,
            {
                "target_module": module_name,
                "source_round_id": previous_round_id,
                "source_critic_run_path": critic_run_path,
                "observations": [],
                "directives": [],
                "active_directives": [],
                "filtered_out_directives": [],
                "prompt_snippets": [],
            },
        )

    if raw_directives:
        for idx, item in enumerate(raw_directives, start=1):
            if not isinstance(item, dict):
                continue
            target_module = _string_value(item.get("target_module"))
            instruction = _string_value(item.get("instruction"))
            if not target_module or not instruction:
                continue
            priority = _string_value(item.get("priority")) or "medium"
            normalized_directive = {
                "directive_id": _string_value(item.get("directive_id")) or f"dir_{idx:03d}",
                "target_module": target_module,
                "action": _string_value(item.get("action")),
                "priority": priority,
                "hypothesis_ids": _string_list(item.get("hypothesis_ids")),
                "tool_names": _string_list(item.get("tool_names")),
                "feature_names": _string_list(item.get("feature_names")),
                "cited_refs": _string_list(item.get("cited_refs")),
                "rationale": _string_value(item.get("rationale")),
                "instruction": instruction,
            }
            directives.append(normalized_directive)
            if target_module == "runtime":
                runtime_directives.append(normalized_directive)
                continue
            module_bucket = _bucket(target_module)
            module_bucket["directives"].append(normalized_directive)
            # Planner & Router are only affected by critical (high-priority) directives.
            is_active = (
                priority == "high"
                if target_module in CRITICAL_ONLY_TARGET_MODULES
                else True
            )
            if is_active:
                module_bucket["active_directives"].append(normalized_directive)
                target_parts: list[str] = []
                if normalized_directive["hypothesis_ids"]:
                    target_parts.append("hyp=" + ",".join(normalized_directive["hypothesis_ids"]))
                if normalized_directive["tool_names"]:
                    target_parts.append("tools=" + ",".join(normalized_directive["tool_names"]))
                if normalized_directive["feature_names"]:
                    target_parts.append("features=" + ",".join(normalized_directive["feature_names"]))
                target_tag = f" ({'; '.join(target_parts)})" if target_parts else ""
                rationale_tag = f" — Why: {normalized_directive['rationale']}" if normalized_directive["rationale"] else ""
                snippet = (
                    f"[{normalized_directive['directive_id']}|{priority.upper()}|{normalized_directive['action']}]"
                    f"{target_tag}: {instruction}{rationale_tag}"
                )
                module_bucket["prompt_snippets"].append(snippet)
            else:
                module_bucket["filtered_out_directives"].append(normalized_directive)

    for item in critic_observations:
        if not isinstance(item, dict):
            continue
        target_module = _string_value(item.get("target_module"))
        prompt_snippet = _string_value(item.get("prompt_snippet"))
        if not target_module or not prompt_snippet:
            continue
        normalized_observation = {
            "observation_id": _string_value(item.get("observation_id")),
            "observation_type": _string_value(item.get("observation_type")),
            "target_module": target_module,
            "priority": _string_value(item.get("priority")),
            "hypothesis_ids": _string_list(item.get("hypothesis_ids")),
            "guidance": _string_value(item.get("guidance")),
            "prompt_snippet": prompt_snippet,
        }
        observations.append(normalized_observation)
        if not raw_directives:
            module_bucket = _bucket(target_module)
            module_bucket["observations"].append(normalized_observation)
            module_bucket["prompt_snippets"].append(prompt_snippet)

    return {
        "source_round_id": previous_round_id,
        "source_critic_run_path": critic_run_path,
        "mode": mode,
        "round_verdict": round_verdict,
        "observations": observations,
        "directives": directives,
        "runtime_directives": runtime_directives,
        "per_module": per_module,
    }


def _load_canonical_batch_state(canonical_batch_state: CanonicalBatchState | dict[str, Any]) -> CanonicalBatchState:
    if isinstance(canonical_batch_state, CanonicalBatchState):
        return canonical_batch_state
    return CanonicalBatchState.from_dict(dict(canonical_batch_state or {}))


def build_phase3a_batch_id(dataset_path: str | Path, *, timestamp: datetime | None = None) -> str:
    ts = timestamp or datetime.now(UTC)
    dataset_stem = Path(dataset_path).stem.lower().replace(" ", "_")
    return f"phase3a_batch_{ts.strftime('%d%m%H%M%S')}_{dataset_stem}_{uuid4().hex[:6]}"


def default_investigation_artifact_framing_refs() -> list[dict[str, str]]:
    return [
        {
            "framing_id": "dependency_backed_regularity",
            "label": "dependency-backed regularity",
            "description": "Broad paired or dependency-backed structure may reflect a stable regularity rather than a single narrow handle.",
        },
        {
            "framing_id": "localized_representation_sensitive_handle",
            "label": "localized representation-sensitive handle",
            "description": "A narrow or representation-sensitive signal may remain locally meaningful even when it does not explain the full substrate.",
        },
        {
            "framing_id": "overlap_preserving_competing_framings",
            "label": "overlap-preserving competing framing",
            "description": "Contradictions and tensions may justify multiple partially compatible hypotheses that should remain alive together.",
        },
    ]


def build_initial_semantic_inputs(
    dataset_path: str | Path,
    batch_id: str,
    dataset_config: DatasetConfig | None = None,
) -> dict[str, Any]:
    dataset = Path(dataset_path)
    partition_context = build_partition_context(dataset.name, dataset_config=dataset_config)
    return {
        "overview_summary_min": build_overview_summary_min(
            dataset, batch_id=batch_id, dataset_config=dataset_config
        ),
        "partition_context": partition_context,
    }


def build_initial_analysis_context(
    dataset_path: str | Path,
    dataset_config: DatasetConfig | None = None,
) -> dict[str, Any]:
    dataset = Path(dataset_path)
    return build_analysis_context_min(
        build_partition_context(dataset.name, dataset_config=dataset_config),
        default_investigation_artifact_framing_refs(),
    )


def build_current_state_ref(canonical_batch_state: CanonicalBatchState | dict[str, Any]) -> dict[str, Any]:
    state = _load_canonical_batch_state(canonical_batch_state)
    state_notes: list[str] = [f"state_version={state.state_version}"]
    substrate_evidence_ids = collect_valid_evidence_ids(state.structural_substrate)

    for hypothesis in state.interpretive_hypotheses:
        state_notes.append(
            " | ".join(
                [
                    f"hypothesis_id={hypothesis.hypothesis_id}",
                    f"status={hypothesis.status}",
                    f"summary={hypothesis.summary}",
                    f"last_updated_round={hypothesis.last_updated_round or 'initialization'}",
                    f"revision_count={hypothesis.revision_count}",
                ]
            )
        )
        evidence_ref_count = 0
        for evidence_ref in hypothesis.evidence_refs:
            if evidence_ref not in substrate_evidence_ids:
                continue
            evidence_ref_count += 1
            if evidence_ref_count > 4:
                break
            state_notes.append(
                f"{hypothesis.hypothesis_id} evidence_ref={evidence_ref}")
        for open_gap in hypothesis.open_gaps[:3]:
            state_notes.append(
                f"{hypothesis.hypothesis_id} open_gap={open_gap}")
        for contradiction in hypothesis.preserved_contradictions[:3]:
            state_notes.append(
                f"{hypothesis.hypothesis_id} preserved_contradiction={contradiction}")
        for finding in hypothesis.merged_findings[:3]:
            state_notes.append(
                f"{hypothesis.hypothesis_id} merged_finding={finding}")

    return {
        "state_id": f"{state.batch_id}:v{state.state_version}",
        "state_notes": state_notes,
    }


def build_analysis_iteration_context(
    initial_hypothesis_set: dict[str, Any],
    canonical_batch_state: CanonicalBatchState | dict[str, Any],
    *,
    critic_guidance: list[str] | None = None,
) -> dict[str, Any]:
    iteration_context = build_analysis_iteration_context_min(
        initial_hypothesis_set_ref=initial_hypothesis_set,
        current_state_ref=build_current_state_ref(canonical_batch_state),
    )
    if critic_guidance is not None:
        iteration_context["critic_guidance"] = list(critic_guidance)
    return iteration_context


def build_round_snapshot(
    *,
    batch_id: str,
    round_id: str,
    round_index: int,
    analysis_mode: str,
    canonical_batch_state: CanonicalBatchState | dict[str, Any],
    initial_hypothesis_set: dict[str, Any],
) -> dict[str, Any]:
    state = _load_canonical_batch_state(canonical_batch_state)
    return {
        "batch_id": batch_id,
        "round_id": round_id,
        "round_index": round_index,
        "analysis_mode": analysis_mode,
        "round_start_state_version": state.state_version,
        "current_state_ref": build_current_state_ref(state),
        "initial_hypothesis_set_ref": {
            "analysis_id": _string_value(initial_hypothesis_set.get("analysis_id")),
            "hypothesis_refs": [
                {
                    "hypothesis_id": _string_value(item.get("hypothesis_id")),
                    "summary": _string_value(item.get("summary")),
                }
                for item in (initial_hypothesis_set.get("hypotheses") if isinstance(initial_hypothesis_set.get("hypotheses"), list) else [])
                if isinstance(item, dict) and _string_value(item.get("hypothesis_id"))
            ],
        },
    }


from atlas.components.state_manager.contracts import TERMINAL_HYPOTHESIS_STATUSES


def build_round_ranking_state(
    canonical_batch_state: CanonicalBatchState | dict[str, Any],
    *,
    round_id: str,
    selection_budget: int = DEFAULT_SELECTION_BUDGET,
    critic_guidance: list[str] | None = None,
) -> dict[str, Any]:
    state = _load_canonical_batch_state(canonical_batch_state)
    has_open = any(
        h.status not in TERMINAL_HYPOTHESIS_STATUSES
        for h in state.interpretive_hypotheses
        if h.hypothesis_id
    )
    hypothesis_state_refs = [
        {
            "hypothesis_id": hypothesis.hypothesis_id,
            "state_notes": [
                f"status={hypothesis.status}",
                *(
                    ["closure_state=terminal_deprioritize_unless_reopened"]
                    if hypothesis.status in TERMINAL_HYPOTHESIS_STATUSES
                    else ["closure_state=open_for_investigation"]
                ),
                f"summary={hypothesis.summary}",
                f"revision_count={hypothesis.revision_count}",
                f"last_updated_round={hypothesis.last_updated_round or 'initialization'}",
                *[f"open_gap={item}" for item in hypothesis.open_gaps[:3]],
                *[f"preserved_contradiction={item}" for item in hypothesis.preserved_contradictions[:3]],
                *[f"merged_finding={item}" for item in hypothesis.merged_findings[:3]],
            ],
        }
        for hypothesis in state.interpretive_hypotheses
        if hypothesis.hypothesis_id
    ]
    round_constraints = [
        f"selection_budget={selection_budget}",
        "allocation_only",
        "preserve_deferred_hypotheses",
        f"round_start_state_version={state.state_version}",
    ]
    if has_open:
        round_constraints.append("prioritize_open_non_terminal_hypotheses")
    ranking_state = build_ranking_state_min(
        round_id=round_id,
        selection_budget=selection_budget,
        hypothesis_state_refs=hypothesis_state_refs,
        round_constraints=round_constraints,
    )
    if critic_guidance is not None:
        ranking_state["critic_guidance"] = list(critic_guidance)
    return ranking_state


def overlay_hypothesis_current_status(
    investigation_hypothesis_set: dict[str, Any],
    canonical_batch_state: CanonicalBatchState | dict[str, Any],
) -> dict[str, Any]:
    state = _load_canonical_batch_state(canonical_batch_state)
    status_by_hypothesis_id = {
        hypothesis.hypothesis_id: hypothesis.status
        for hypothesis in state.interpretive_hypotheses
        if hypothesis.hypothesis_id
    }
    payload = dict(investigation_hypothesis_set or {})
    hypotheses = []
    for item in payload.get("hypotheses", []) or []:
        if not isinstance(item, dict):
            continue
        hypothesis = dict(item)
        hypothesis_id = _string_value(hypothesis.get("hypothesis_id"))
        if hypothesis_id and hypothesis_id in status_by_hypothesis_id:
            hypothesis["current_status"] = status_by_hypothesis_id[hypothesis_id]
        hypotheses.append(hypothesis)
    payload["hypotheses"] = hypotheses
    return payload


def collect_substrate_ref_features(
    semantic_substrate: dict[str, Any] | None,
    refs: list[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Map substrate region/weak_signal/contradiction/tension IDs to concrete features and summaries."""
    substrate = dict(semantic_substrate or {})
    allowed_refs = {str(ref).strip() for ref in (refs or []) if str(ref).strip()}
    region_index: dict[str, dict[str, Any]] = {}
    ref_map: dict[str, dict[str, Any]] = {}

    def _index_evidence_refs(item_refs: Any, entry: dict[str, Any]) -> None:
        for eref in _string_list(item_refs):
            if allowed_refs and eref not in allowed_refs:
                continue
            existing = ref_map.get(eref)
            if existing is None:
                ref_map[eref] = {
                    "kind": entry["kind"],
                    "features": list(entry["features"]),
                    "summary": entry["summary"],
                }
            else:
                for feat in entry["features"]:
                    if feat not in existing["features"]:
                        existing["features"].append(feat)

    for region in list(substrate.get("compressed_regions") or []):
        if not isinstance(region, dict):
            continue
        rid = _string_value(region.get("region_id"))
        if not rid:
            continue
        feature_scope = region.get("feature_scope") if isinstance(region.get("feature_scope"), dict) else {}
        entry = {
            "kind": "region",
            "features": _string_list(feature_scope.get("features")),
            "summary": _string_value(region.get("summary")),
        }
        region_index[rid] = entry
        if not allowed_refs or rid in allowed_refs:
            ref_map[rid] = entry
        _index_evidence_refs(region.get("evidence_refs"), entry)

    for ws in list(substrate.get("preserved_weak_signals") or []):
        if not isinstance(ws, dict):
            continue
        wid = _string_value(ws.get("weak_signal_id"))
        if not wid:
            continue
        feature_scope = ws.get("feature_scope") if isinstance(ws.get("feature_scope"), dict) else {}
        entry = {
            "kind": "weak_signal",
            "features": _string_list(feature_scope.get("features")),
            "summary": _string_value(ws.get("descriptor")),
        }
        region_index[wid] = entry
        if not allowed_refs or wid in allowed_refs:
            ref_map[wid] = entry
        _index_evidence_refs(ws.get("evidence_refs"), entry)

    for collection_key, id_key, kind_name in (
        ("contradictions", "contradiction_id", "contradiction"),
        ("unresolved_tensions", "tension_id", "tension"),
    ):
        for item in list(substrate.get(collection_key) or []):
            if not isinstance(item, dict):
                continue
            item_id = _string_value(item.get(id_key))
            if not item_id or (allowed_refs and item_id not in allowed_refs):
                continue
            rel_regions = _string_list(item.get("related_region_ids"))
            features: list[str] = []
            for rid in rel_regions:
                for feat in region_index.get(rid, {}).get("features", []):
                    if feat not in features:
                        features.append(feat)
            ref_map[item_id] = {
                "kind": kind_name,
                "features": features,
                "summary": _string_value(item.get("description") or item.get("summary")),
            }
    return ref_map


def build_planner_context(
    selected_hypothesis_context: dict[str, Any],
    round_id: str,
    *,
    critic_guidance: list[str] | None = None,
    semantic_substrate: dict[str, Any] | None = None,
    overview_summary_min: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from atlas.tools.registry import get_tool_capability_records

    tool_capability_records = get_tool_capability_records()
    related_refs = collect_related_substrate_refs(selected_hypothesis_context)
    planner_round_context = build_planner_round_context(
        round_id=round_id,
        related_substrate_refs=related_refs,
        tool_capability_refs=sorted(tool_capability_records.keys()),
        round_constraints=[
            "strategic_only",
            "no_exact_tool_calls",
            "preserve_selected_scope",
            "router_ready_handoff",
        ],
    )
    if critic_guidance is not None:
        planner_round_context["critic_guidance"] = list(critic_guidance)
    if semantic_substrate:
        substrate_ref_features = collect_substrate_ref_features(semantic_substrate, related_refs)
        if substrate_ref_features:
            planner_round_context["substrate_ref_features"] = substrate_ref_features
    if isinstance(overview_summary_min, dict):
        class_summary = overview_summary_min.get("partition_class_summary")
        if isinstance(class_summary, dict) and class_summary:
            planner_round_context["partition_class_summary"] = dict(class_summary)
    return planner_round_context


def build_router_context(
    *,
    planner_round_context: dict[str, Any],
    selected_hypothesis_context: dict[str, Any],
    planner_strategy: dict[str, Any],
    max_worker_steps: int,
    max_worker_retries: int,
    max_tasks_per_hypothesis: int,
) -> dict[str, Any]:
    hypothesis_id = _string_value(planner_strategy.get("hypothesis_id"))
    selected_hypotheses = selected_hypothesis_context.get(
        "selected_hypotheses", [])
    selected_hypothesis = next(
        (
            item
            for item in selected_hypotheses
            if isinstance(item, dict) and _string_value(item.get("hypothesis_id")) == hypothesis_id
        ),
        {},
    )

    related_substrate_refs = _string_list(
        selected_hypothesis.get("evidence_refs"))
    if not related_substrate_refs:
        related_substrate_refs = _string_list(
            planner_round_context.get("related_substrate_refs"))

    round_constraints = _string_list(
        planner_round_context.get("round_constraints"))
    guardrails = list(
        dict.fromkeys(
            [
                "bounded_local_scope",
                "no_exact_tool_calls",
                "no_hidden_replanning",
                *round_constraints,
            ]
        )
    )
    key_check_count = len(_string_list(planner_strategy.get("key_checks")))
    max_tasks = min(max_tasks_per_hypothesis, max(1, key_check_count))

    router_context = build_router_context_min(
        related_substrate_refs=related_substrate_refs,
        tool_capability_refs=_string_list(
            planner_round_context.get("tool_capability_refs")),
        execution_budget={
            "max_worker_steps": max_worker_steps,
            "max_tasks": max_tasks,
            "max_retries": max_worker_retries,
        },
        guardrails=guardrails,
    )
    raw_ref_features = planner_round_context.get("substrate_ref_features")
    if isinstance(raw_ref_features, dict) and raw_ref_features:
        scoped_ref_features = {
            ref: raw_ref_features[ref]
            for ref in related_substrate_refs
            if ref in raw_ref_features
        }
        if scoped_ref_features:
            router_context["substrate_ref_features"] = scoped_ref_features
    class_summary = planner_round_context.get("partition_class_summary")
    if isinstance(class_summary, dict) and class_summary:
        router_context["partition_class_summary"] = dict(class_summary)
    return router_context


def build_worker_runtime_refs(
    *,
    router_context_min: dict[str, Any],
    semantic_substrate: dict[str, Any],
    dataset_path: str | Path,
    dataset_config: DatasetConfig | dict[str, Any] | None = None,
) -> dict[str, Any]:
    execution_budget = (
        dict(router_context_min.get("execution_budget") or {})
        if isinstance(router_context_min.get("execution_budget"), dict)
        else {}
    )
    dataset_handles: dict[str, Any] = {
        "dataset_path": str(dataset_path),
        "semantic_substrate": dict(semantic_substrate or {}),
    }
    if dataset_config is not None:
        dataset_handles["dataset_config"] = serialize_dataset_config(dataset_config)
    return {
        "tool_handles": {},
        "dataset_handles": dataset_handles,
        "budget_rules": {
            "max_steps": int(execution_budget.get("max_worker_steps") or 0),
            "max_retries": int(execution_budget.get("max_retries") or 0),
        },
    }
