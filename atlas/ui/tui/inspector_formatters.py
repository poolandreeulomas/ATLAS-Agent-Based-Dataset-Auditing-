"""Pure Markdown formatters and newcomer guides for the ATLAS Run Inspector.

Kept free of Textual imports so formatting mirrors the exact classic CLI
review payloads (`interface/cli.py`) and can be unit-tested independently.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from atlas.ui.rendering.observability import WorkerStepTrace, build_worker_step_traces

DEFAULT_JSON_LIMIT = 14000
DEFAULT_TEXT_LIMIT = 18000

STAGE_GUIDES: dict[str, tuple[str, str]] = {
    "overview": (
        "High-level dashboard of this partition audit: models used, stop reason, rounds, hypotheses, workers, and error counts.",
        "Confirm final_status is completed, failed_components is 0, and inspect any warnings or errors before trusting conclusions.",
    ),
    "report": (
        "Human-readable audit report generated from persisted evidence artifacts.",
        "Verify every reported flaw cites traceable hypothesis or worker evidence and check the limitations section.",
    ),
    "semantic_extraction": (
        "Stage 1 — Translates raw dataset overview statistics and column names into a compact semantic substrate describing what the partition represents.",
        "Check that columns, labels, and data types match the CSV accurately and that the validation report passes with zero errors.",
    ),
    "investigation_analysis": (
        "Stage 2 — Reads the semantic substrate and formulates competing, testable hypotheses about potential data quality smells or leakage.",
        "Check that hypotheses are concrete, falsifiable, and not duplicated. Use [4] Prompt & Raw if a hypothesis looks invented.",
    ),
    "hypothesis_ranking": (
        "Stage 3 — Prioritizes candidate hypotheses by expected value of information and selects which ones to investigate in this round.",
        "Check why top hypotheses were chosen and whether previously confirmed/refuted ones were properly filtered out.",
    ),
    "planner": (
        "Stage 4 — Designs a strategic investigation plan (questions, target features, verification criteria) for each selected hypothesis.",
        "Check that every selected hypothesis received a focused strategy with clear evidence goals and stopping criteria.",
    ),
    "router": (
        "Stage 5 — Decomposes a single hypothesis's strategic plan into bounded, executable worker tasks with restricted tool lists.",
        "Check task scopes and allowed_actions: overly narrow or overly broad tasks often explain weak worker evidence.",
    ),
    "worker": (
        "Stage 6 — Bounded ReAct agent that executes deterministic Python analytical tools to test one routed task against the real CSV.",
        "Inspect [2] Steps and tool calls to confirm findings come from real tool outputs, and check retry/failure events.",
    ),
    "worker_step": (
        "One reasoning-and-action iteration inside a Worker agent, including every model attempt, repair note, validator outcome, and tool result.",
        "Look for validation warnings, repair notes, or tool errors that caused the worker to retry or change direction.",
    ),
    "aggregation": (
        "Stage 7 (Hypothesis-level) — Synthesizes all worker outputs for one hypothesis into a consolidated verdict while preserving contradictions.",
        "Verify contradictions and limitations from workers were kept (not silently dropped) and check any repair_attempts.",
    ),
    "inter_hypothesis_aggregation": (
        "Stage 7 (Round-level) — Combines all investigated hypotheses in a round into one canonical cross-hypothesis record with provenance.",
        "Check that all selected_hypothesis_ids are represented and source provenance links back to each hypothesis.",
    ),
    "state_manager": (
        "Stage 8 — Append-oriented memory updater that merges an aggregation handoff into the canonical batch state and bumps state_version.",
        "Check state_delta_record to verify new evidence was appended cleanly without erasing prior rounds.",
    ),
    "critic": (
        "Stage 9 — Independent LLM-as-a-judge evaluating round progress, epistemic calibration, routing quality, coverage, and closure discipline — plus a final-round Pre-Report Claim Verification Ledger.",
        "Inspect the 5-axis rubric, directives (only high-priority reach Planner/Router), critic_dossier inputs, and final-round claim verification ledger.",
    ),
    "final_batch_report": (
        "Report Stage — Generates a human-readable, traceable Markdown partition audit report from the final canonical state and verified quantitative digest.",
        "Switch to [1] Report to read the rendered Markdown, and check [4] Prompt & Raw to confirm the Claim Verification Ledger was supplied.",
    ),
    "partition_memory": (
        "Dataset Stage — Extracts a compact, structured partition memory record from a completed partition audit for cross-partition synthesis.",
        "Check that major flaws, evidence references, and scope limitations were accurately compressed without inventing findings.",
    ),
    "coverage_builder": (
        "Dataset Stage — Deterministic aggregator computing cross-partition flaw coverage and shared structural patterns across partition memories.",
        "Check [2] Output to inspect how findings cluster across partitions and confirm no partition was silently dropped.",
    ),
    "dataset_merger": (
        "Dataset Stage — Synthesizes a unified multi-partition dataset audit report (JSON + Markdown) from coverage and partition memories.",
        "Switch to [1] Report to read the unified Markdown report and [2] Output JSON for the structured schema.",
    ),
    "tools": (
        "Deterministic Tools — Read-only Python statistical checks executed directly on the raw CSV partition (zero LLM hallucination).",
        "Inspect [1] Inputs for exact parameters, [2] Output for computed metrics and signals, and [3] Validation for schema/status checks.",
    ),
    "frozen_snapshot": (
        "Read-only copy of the canonical batch state captured at the exact start of this round so every component sees the same baseline.",
        "Compare start_state_version with the previous round's end_state_version to confirm continuity.",
    ),
    "hypothesis_lineage": (
        "End-to-end execution record for one hypothesis within a round, linking its Router, Workers, Aggregation, and State Manager runs.",
        "Use this summary to verify every stage ran in order and locate the exact artifact path on disk.",
    ),
    "round_summary": (
        "Complete snapshot of one investigation round (analysis, ranking, planner, hypothesis executions, critic, and optional round report).",
        "Expand the round in the tree to jump directly into any component or hypothesis executed during this iteration.",
    ),
    "runtime_log": (
        "Exact terminal transcript recorded while the runtime executed this run.",
        "Useful for reproducing live progress timing, console warnings, and the order of user-visible messages.",
    ),
    "event_stream": (
        "Machine-readable chronological timeline (event_stream.jsonl) of every lifecycle transition emitted by the runtime.",
        "Scan for failure, retry, or unexpected terminal_reason events to pinpoint the exact moment something went wrong.",
    ),
    "batch_ledger": (
        "Authoritative bookkeeping ledger tracking every round manifest, artifact reference, model configuration, and finalization record.",
        "Inspect this when debugging missing round links, resume/replay behavior, or unexpected round counts.",
    ),
    "state_evolution": (
        "Version lineage showing how the canonical state evolved from initial_state through each hypothesis update to finalization.",
        "Confirm state versions advance monotonically across rounds without gaps or stalled updates.",
    ),
    "technical_details": (
        "Raw runtime metadata, execution metrics, replay fingerprint, and exact filesystem paths for every persisted artifact.",
        "Copy artifact paths from here when sharing a reproducible bug report or opening raw files externally.",
    ),
    "group_cognitive": (
        "Classic CLI options [1]–[5]: the reasoning and execution pipeline that discovers, plans, and investigates dataset hypotheses.",
        "Expand a stage below to inspect its exact inputs, parsed output, schema validation, prompt, and raw LLM response.",
    ),
    "group_auditing": (
        "Classic CLI option [7]: independent supervision that reviews round behavior and convergence after execution.",
        "Expand a round under Critic Tree to read its observations and validation report.",
    ),
    "group_rounds": (
        "Per-round view mirroring the classic CLI Round Review menu (Snapshot, Analysis, Ranking, Planner, Aggregation, Lineages, Critic, Report).",
        "Open a round to trace everything that happened inside a single iteration from start to finish.",
    ),
    "group_observability": (
        "Classic CLI options [8]–[13]: execution logs, structured event stream, runtime overview, batch ledger, state lineage, and technical paths.",
        "Start with [10] Runtime Overview for a quick health check, then drill into [8] Log or [9] Event Stream.",
    ),
    "group_list": (
        "Browse the individual persisted artifacts recorded for this stage across rounds.",
        "Select any child item in the tree to inspect its Summary, Inputs, Output, Validation, Prompt & Raw response, and Paths.",
    ),
}

STANDARD_SUBVIEWS: list[tuple[str, str]] = [
    ("0", "Summary"),
    ("1", "Inputs"),
    ("2", "Output"),
    ("3", "Validation"),
    ("4", "Prompt & Raw"),
    ("5", "Technical"),
]

WORKER_SUBVIEWS: list[tuple[str, str]] = [
    ("0", "Summary"),
    ("1", "Inputs"),
    ("2", "Steps"),
    ("3", "Latest Step"),
    ("4", "Validation"),
    ("5", "Prompt & Raw"),
    ("6", "Trace & Result"),
    ("7", "Technical"),
]

REPORT_SUBVIEWS: list[tuple[str, str]] = [
    ("0", "Summary"),
    ("1", "Report"),
    ("2", "Output JSON"),
    ("3", "Validation"),
    ("4", "Prompt & Raw"),
    ("5", "Technical"),
]


def get_stage_guide(guide_key: str) -> tuple[str, str]:
    """Return (what_it_does, what_to_check) for a tree node."""
    return STAGE_GUIDES.get(guide_key, STAGE_GUIDES["overview"])


def get_component_subviews(component_kind: str) -> list[tuple[str, str]]:
    """Return the exact classic-CLI-aligned sub-view tabs for a component kind."""
    if component_kind == "worker":
        return list(WORKER_SUBVIEWS)
    if component_kind in {"final_batch_report", "dataset_merger"}:
        return list(REPORT_SUBVIEWS)
    return list(STANDARD_SUBVIEWS)


def _safe_fence(text: str, lang: str = "text") -> str:
    """Wrap text in a Markdown code fence that cannot be prematurely closed."""
    fence = "````" if "```" in text else "```"
    if "````" in text:
        fence = "`````"
    return f"{fence}{lang}\n{text}\n{fence}"


def format_text_block(
    text: str,
    *,
    limit: int = DEFAULT_TEXT_LIMIT,
    full_text: bool = False,
    lang: str = "text",
) -> str:
    """Render a fenced text block with optional truncation and clear toggle hint."""
    raw = text or ""
    if not raw.strip():
        return "*(empty)*"
    total = len(raw)
    if not full_text and total > limit:
        shown = raw[:limit]
        return (
            f"{_safe_fence(shown, lang=lang)}\n\n"
            f"*Showing first {limit:,} of {total:,} characters. Press `F` to show full untruncated text.*"
        )
    return _safe_fence(raw, lang=lang)


def format_json_block(
    payload: Any,
    *,
    limit: int = DEFAULT_JSON_LIMIT,
    full_text: bool = False,
) -> str:
    """Serialize any payload to pretty JSON inside a Markdown fence."""
    if payload is None or payload == {} or payload == []:
        return "*(empty)*"
    try:
        serialized = json.dumps(payload, indent=2, default=str, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001
        return f"*(Could not serialize payload: {exc})*"
    return format_text_block(serialized, limit=limit, full_text=full_text, lang="json")


def _kv_table(pairs: list[tuple[str, str]]) -> str:
    lines = ["| Field | Value |", "| :--- | :--- |"]
    for key, val in pairs:
        safe_val = str(val).replace("\n", " ").replace("|", "\\|")
        lines.append(f"| **{key}** | `{safe_val}` |")
    return "\n".join(lines)


def _extract_validation_stats(report: dict[str, Any]) -> tuple[str, int, int]:
    """Summarize a validation_report dict into (status_label, error_count, warning_count)."""
    if not report:
        return ("NOT RECORDED", 0, 0)
    errors = report.get("errors")
    warnings = report.get("warnings")
    err_count = len(errors) if isinstance(errors, list) else (1 if errors else 0)
    warn_count = len(warnings) if isinstance(warnings, list) else (1 if warnings else 0)
    if "is_valid" in report:
        ok = bool(report["is_valid"])
    elif "valid" in report:
        ok = bool(report["valid"])
    elif "ok" in report:
        ok = bool(report["ok"])
    else:
        ok = err_count == 0
    if ok and err_count == 0 and warn_count == 0:
        return ("PASSED", 0, 0)
    if ok and err_count == 0:
        return ("PASSED WITH WARNINGS", 0, warn_count)
    return ("FAILED", err_count, warn_count)


def render_validation_banner(report: dict[str, Any]) -> str:
    """Render a quick pass/fail summary blockquote for any validation report."""
    status, errs, warns = _extract_validation_stats(report)
    icon = "✓" if status == "PASSED" else ("⚠" if "WARN" in status else ("✕" if status == "FAILED" else "○"))
    return f"> **{icon} Validation Status: `{status}`** · Errors: `{errs}` · Warnings: `{warns}`"


def render_runtime_overview_md(
    run_name: str,
    run_context: Any,
    reports_count: int,
    *,
    full_text: bool = False,
) -> str:
    """Render classic CLI option [10] Runtime Overview (exact 20 summary_pairs + JSON)."""
    cr = dict(getattr(run_context, "component_run", {}) or {})
    irc = dict(getattr(run_context, "initial_runtime_context", {}) or {})
    ledger = dict(getattr(run_context, "batch_ledger", {}) or {})
    runtime_summary = dict(getattr(run_context, "runtime_summary", {}) or {})
    component_models = dict(irc.get("component_models", {}) or {})
    default_model_name = str(
        irc.get("model_name") or cr.get("model_name") or "unknown"
    )
    round_manifests = list(ledger.get("round_manifests", []) or [])
    hypothesis_count = sum(len(list(m.get("hypothesis_runs", []) or [])) for m in round_manifests)
    worker_task_count = sum(
        len(list(rec.get("worker_run_paths", []) or []))
        for m in round_manifests
        for rec in list(m.get("hypothesis_runs", []) or [])
    )
    summary_errors = list(runtime_summary.get("errors", []) or [])
    summary_warnings = list(runtime_summary.get("warnings", []) or [])
    completed_components = list(runtime_summary.get("completed_components", []) or [])
    failed_components = list(runtime_summary.get("failed_components", []) or [])
    error_message = ""
    if summary_errors and isinstance(summary_errors[0], dict):
        error_message = str(summary_errors[0].get("message", ""))

    summary_pairs = [
        ("batch_id", str(cr.get("batch_id", "unknown"))),
        ("dataset", str(irc.get("dataset_path", cr.get("dataset_path", "unknown")))),
        ("execution_mode", str(cr.get("execution_mode", irc.get("execution_mode", "unknown")))),
        ("default_model", default_model_name),
        ("planning_model", str(component_models.get("planner") or default_model_name)),
        ("worker_model", str(component_models.get("worker") or default_model_name)),
        ("synthesis_model", str(component_models.get("aggregation") or default_model_name)),
        ("status", str(cr.get("status", "unknown"))),
        ("final_status", str(cr.get("final_status", "unknown"))),
        ("terminal_reason", str(cr.get("terminal_reason", "unknown"))),
        ("round_count", str(int(cr.get("round_count", 0) or len(round_manifests)))),
        ("rounds", str(len(round_manifests))),
        ("hypotheses", str(hypothesis_count)),
        ("worker_tasks", str(worker_task_count)),
        ("final_state_version", str(cr.get("final_state_version", "unknown"))),
        ("completed_components", str(len(completed_components))),
        ("failed_components", str(len(failed_components))),
        ("warnings", str(len(summary_warnings))),
        ("errors", str(len(summary_errors))),
        ("error", error_message or "none"),
    ]

    parts = [
        f"# 10. Runtime Overview — {run_name}",
        f"*Attached Markdown reports: `{reports_count}` · Events: `{len(getattr(run_context, 'event_stream', []) or [])}`*",
        "",
        "## Execution Summary (20 Runtime Fields)",
        _kv_table(summary_pairs),
    ]
    if failed_components:
        parts.extend(["", f"## Failed Components ({len(failed_components)})"])
        for item in failed_components:
            parts.append(f"- `{item}`")
    if summary_errors:
        parts.extend(["", f"## Errors ({len(summary_errors)})", format_json_block(summary_errors, full_text=full_text)])
    if summary_warnings:
        parts.extend(["", f"## Warnings ({len(summary_warnings)})"])
        for w in summary_warnings[:30]:
            parts.append(f"- `{w}`")
        if len(summary_warnings) > 30:
            parts.append(f"\n*... and {len(summary_warnings) - 30} more warnings (see full payload below).*")

    if completed_components:
        parts.extend([
            "",
            f"## Completed Components ({len(completed_components)})",
            ", ".join(f"`{c}`" for c in completed_components),
        ])

    overview_payload = {
        "component_run": cr,
        "run_manifest": getattr(run_context, "run_manifest", {}) or {},
        "initial_runtime_context": irc,
        "finalization_summary": getattr(run_context, "finalization_summary", {}) or {},
        "runtime_metrics": getattr(run_context, "runtime_metrics", {}) or {},
        "runtime_summary": runtime_summary,
        "event_count": len(getattr(run_context, "event_stream", []) or []),
    }
    parts.extend(["", "## Full Runtime Overview Payload", format_json_block(overview_payload, full_text=full_text)])
    return "\n".join(parts)


def render_round_overview_md(round_context: Any, *, report_path: str | None = None) -> str:
    """Render a summary of one investigation round mirroring classic Round Review."""
    rm = dict(getattr(round_context, "round_manifest", {}) or {})
    round_id = str(rm.get("round_id", "unknown"))
    hyp_runs = list(rm.get("hypothesis_runs", []) or [])
    worker_total = sum(len(list(r.get("worker_run_paths", []) or [])) for r in hyp_runs)
    pairs = [
        ("round_id", round_id),
        ("status", str(rm.get("status", "unknown"))),
        ("analysis_mode", str(rm.get("analysis_mode", "unknown"))),
        ("terminal_reason", str(rm.get("terminal_reason", "unknown"))),
        ("start_state_version", str(rm.get("start_state_version", "—"))),
        ("end_state_version", str(rm.get("end_state_version", "—"))),
        ("hypotheses_executed", str(len(hyp_runs))),
        ("worker_runs", str(worker_total)),
        ("round_report", report_path or "not generated"),
    ]
    parts = [
        f"# Round {round_id}",
        "",
        "## Round Metadata",
        _kv_table(pairs),
        "",
        "## Available Artifacts in This Round",
        f"- **Frozen Snapshot:** {'present' if getattr(round_context, 'frozen_snapshot', None) else 'missing'}",
        f"- **Investigation Analysis:** {'present' if getattr(round_context, 'analysis_run', None) else 'missing'}",
        f"- **Hypothesis Ranking:** {'present' if getattr(round_context, 'ranking_run', None) else 'missing'}",
        f"- **Planner:** {'present' if getattr(round_context, 'planner_run', None) else 'missing'}",
        f"- **Inter-Hypothesis Aggregation:** {'present' if getattr(round_context, 'global_aggregation_summary', None) else 'missing'}",
        f"- **Hypothesis Lineages:** {len(hyp_runs)}",
        f"- **Critic:** {'present' if getattr(round_context, 'critic_run', None) else 'missing'}",
    ]
    if hyp_runs:
        parts.extend(["", "## Hypotheses in This Round"])
        for idx, rec in enumerate(hyp_runs, 1):
            hid = rec.get("hypothesis_id", f"H{idx}")
            wcount = len(list(rec.get("worker_run_paths", []) or []))
            strat = rec.get("planner_strategy_id", "—")
            parts.append(f"- **{hid}** · strategy `{strat}` · workers `{wcount}`")
    return "\n".join(parts)


def render_hypothesis_lineage_md(lineage_context: Any, *, full_text: bool = False) -> str:
    """Render exact classic CLI hypothesis lineage summary (option 5 in hypothesis menu)."""
    rec = dict(getattr(lineage_context, "hypothesis_record", {}) or {})
    hid = str(rec.get("hypothesis_id", "unknown_hypothesis"))
    worker_runs = list(getattr(lineage_context, "worker_runs", []) or [])
    payload = {
        "hypothesis_record": rec,
        "worker_run_paths": [
            str(getattr(w, "artifact_paths", {}).get("component_run_path", ""))
            for w in worker_runs
        ],
    }
    parts = [
        f"# Hypothesis Lineage — {hid}",
        "",
        "## Lineage Components",
        f"- **Router:** {'present' if getattr(lineage_context, 'router_run', None) else 'missing'}",
        f"- **Workers:** {len(worker_runs)}",
        f"- **Aggregation:** {'present' if getattr(lineage_context, 'aggregation_run', None) else 'missing'}",
        f"- **State Manager:** {'present' if getattr(lineage_context, 'state_manager_run', None) else 'missing'}",
        "",
        "## Lineage Record & Paths",
        format_json_block(payload, full_text=full_text),
    ]
    return "\n".join(parts)


def render_event_stream_md(events: list[dict[str, Any]], *, full_text: bool = False) -> str:
    """Render classic CLI option [9] Structured Runtime Event Stream."""
    parts = [f"# 9. Structured Runtime Event Stream ({len(events)} events)", ""]
    if not events:
        parts.append("*No structured runtime events were recorded for this run.*")
        return "\n".join(parts)

    counts: dict[str, int] = {}
    for ev in events:
        etype = str(ev.get("event_type") or ev.get("stage") or "event")
        counts[etype] = counts.get(etype, 0) + 1
    parts.append("## Event Type Counts")
    parts.append(_kv_table([(k, str(v)) for k, v in sorted(counts.items())]))
    parts.extend(["", "## Chronological Timeline"])

    limit = len(events) if full_text else min(len(events), 250)
    for idx, ev in enumerate(events[:limit], 1):
        ts = str(ev.get("timestamp", "") or "")
        short_ts = ts[-8:] if len(ts) >= 8 else ts or "—"
        etype = str(ev.get("event_type") or ev.get("stage") or "event")
        round_id = ev.get("round_id") or ev.get("round_index") or ""
        rnd_tag = f" `r={round_id}`" if round_id != "" else ""
        msg = str(ev.get("message") or ev.get("status") or ev.get("component") or "").strip()
        parts.append(f"- **{idx}.** `{short_ts}` `{etype}`{rnd_tag} — {msg}")
    if len(events) > limit:
        parts.append(f"\n*Showing first {limit} of {len(events)} events. Press `F` to show all events.*")

    parts.extend(["", "## Raw Event Stream JSON", format_json_block(events[:limit], full_text=full_text)])
    return "\n".join(parts)


def render_batch_ledger_md(batch_ledger: dict[str, Any], *, full_text: bool = False) -> str:
    """Render classic CLI option [11] Batch Ledger."""
    rounds = list(batch_ledger.get("round_manifests", []) or [])
    pairs = [
        ("batch_id", str(batch_ledger.get("batch_id", "unknown"))),
        ("dataset_path", str(batch_ledger.get("dataset_path", "unknown"))),
        ("model_name", str(batch_ledger.get("model_name", "unknown"))),
        ("max_rounds", str(batch_ledger.get("max_rounds", "unknown"))),
        ("rounds_recorded", str(len(rounds))),
    ]
    parts = [
        "# 11. Batch Ledger",
        "",
        "## Ledger Header",
        _kv_table(pairs),
        "",
        "## Full Batch Ledger JSON",
        format_json_block(batch_ledger, full_text=full_text),
    ]
    return "\n".join(parts)


def render_state_evolution_md(payload: dict[str, Any], *, full_text: bool = False) -> str:
    """Render classic CLI option [12] State Evolution."""
    parts = [
        "# 12. State Evolution",
        "",
        _kv_table([
            ("initial_state_version", str(payload.get("initial_state_version", 0))),
            ("final_state_version", str(payload.get("final_state_version", 0))),
            ("rounds", str(len(list(payload.get("rounds", []) or [])))),
        ]),
    ]
    for r in list(payload.get("rounds", []) or []):
        sv = dict(r.get("state_versions", {}) or {})
        parts.append(
            f"\n### Round `{r.get('round_id', 'unknown')}` "
            f"(v{sv.get('start', '?')} → v{sv.get('end', '?')}) · `{r.get('terminal_reason', '—')}`"
        )
        for h in list(r.get("hypothesis_state_updates", []) or []):
            hsv = dict(h.get("state_versions", {}) or {})
            parts.append(
                f"- **{h.get('hypothesis_id', '?')}**: v{hsv.get('start', '?')} → v{hsv.get('end', '?')}"
            )
    parts.extend(["", "## Full State Evolution JSON", format_json_block(payload, full_text=full_text)])
    return "\n".join(parts)


def render_technical_details_md(run_context: Any, *, full_text: bool = False) -> str:
    """Render classic CLI option [13] Technical Details."""
    ap = dict(getattr(run_context, "artifact_paths", {}) or {})
    payload = {
        "component_run": getattr(run_context, "component_run", {}) or {},
        "runtime_metrics": getattr(run_context, "runtime_metrics", {}) or {},
        "replay_metadata": getattr(run_context, "replay_metadata", {}) or {},
        "artifact_paths": ap,
    }
    parts = ["# 13. Technical Details", "", "## Artifact Paths"]
    if ap:
        for k, v in sorted(ap.items()):
            parts.append(f"- **{k}:** `{v}`")
    else:
        parts.append("*(no artifact paths recorded)*")
    parts.extend(["", "## Full Technical Payload", format_json_block(payload, full_text=full_text)])
    return "\n".join(parts)


def _extract_standard_payloads(
    component_kind: str,
    ctx: Any,
    *,
    cli: Any = None,
    round_context: Any = None,
) -> dict[str, Any]:
    """Extract classic-CLI-exact sections (inputs, output, validation, prompt, raw, tech) for a component."""
    if component_kind == "inter_hypothesis_aggregation":
        summary = dict(ctx or {})
        parsed = dict(summary.get("parsed_output") or summary)
        if cli is not None and round_context is not None and hasattr(cli, "_build_phase3a_inter_hypothesis_parsed_output"):
            try:
                output_payload = cli._build_phase3a_inter_hypothesis_parsed_output(round_context)
            except Exception:
                output_payload = parsed
        else:
            output_payload = parsed
        return {
            "component_run": dict(summary.get("component_run", {}) or {}),
            "inputs": {
                "batch_id": parsed.get("batch_id", ""),
                "round_id": parsed.get("round_id", ""),
                "selected_hypothesis_ids": list(parsed.get("selected_hypothesis_ids", []) or []),
                "source_hypothesis_records": list(parsed.get("source_hypothesis_records", []) or []),
            },
            "output": output_payload,
            "validation": dict(summary.get("validation_report", {}) or {}),
            "prompt": str(summary.get("rendered_prompt") or summary.get("prompt_text") or ""),
            "raw": str(summary.get("raw_response") or summary.get("raw_response_text") or ""),
            "metrics": dict(summary.get("runtime_metrics", {}) or {}),
            "replay": dict(summary.get("replay_metadata", {}) or {}),
            "paths": dict(summary.get("artifact_paths", {}) or {}),
            "extra_summary": [
                ("selected_hypotheses", str(len(list(parsed.get("selected_hypothesis_ids", []) or [])))),
                ("source_records", str(len(list(parsed.get("source_hypothesis_records", []) or [])))),
            ],
        }

    def _fget(obj: Any, key: str, default: Any = None) -> Any:
        if isinstance(obj, dict):
            return obj.get(key, default)
        return getattr(obj, key, default)

    cr = dict(_fget(ctx, "component_run", {}) or {})
    validation = dict(_fget(ctx, "validation_report", {}) or {})
    metrics = dict(_fget(ctx, "runtime_metrics", {}) or _fget(ctx, "tool_metrics", {}) or {})
    replay = dict(_fget(ctx, "replay_metadata", {}) or {})
    paths = dict(_fget(ctx, "artifact_paths", {}) or {})
    prompt = str(_fget(ctx, "prompt_text", "") or _fget(ctx, "rendered_prompt", "") or "")
    raw = str(_fget(ctx, "raw_response_text", "") or _fget(ctx, "raw_response", "") or "")
    extra: list[tuple[str, str]] = []
    report_markdown = ""

    if component_kind == "semantic_extraction":
        inputs = {
            "overview_summary_min": getattr(ctx, "overview_summary_min", {}),
            "partition_context": getattr(ctx, "partition_context", {}),
            "projected_evidence": getattr(ctx, "projected_evidence", {}),
        }
        output = getattr(ctx, "parsed_output", {})
    elif component_kind == "investigation_analysis":
        inputs = {
            "semantic_substrate_input": getattr(ctx, "semantic_substrate_input", {}),
            "analysis_context_min": getattr(ctx, "analysis_context_min", {}),
            "analysis_iteration_context_min": getattr(ctx, "analysis_iteration_context_min", {}),
            "projected_substrate": getattr(ctx, "projected_substrate", {}),
            "projected_analysis_context": getattr(ctx, "projected_analysis_context", {}),
            "projected_iteration_context": getattr(ctx, "projected_iteration_context", {}),
        }
        output = {
            "parsed_output": getattr(ctx, "parsed_output", {}),
            "hypothesis_index": getattr(ctx, "hypothesis_index", {}),
        }
        hyps = (getattr(ctx, "parsed_output", {}) or {}).get("hypotheses", [])
        if isinstance(hyps, list):
            extra.append(("hypotheses_generated", str(len(hyps))))
    elif component_kind == "hypothesis_ranking":
        inputs = {
            "candidate_hypotheses": getattr(ctx, "candidate_hypotheses", {}),
            "ranking_state_snapshot": getattr(ctx, "ranking_state_snapshot", {}),
            "projected_candidate_context": getattr(ctx, "projected_candidate_context", {}),
            "projected_ranking_state": getattr(ctx, "projected_ranking_state", {}),
        }
        output = {
            "parsed_output": getattr(ctx, "parsed_output", {}),
            "selection_index": getattr(ctx, "selection_index", {}),
        }
    elif component_kind == "planner":
        inputs = {
            "ranking_decision_min": getattr(ctx, "ranking_decision_min", {}),
            "selected_hypothesis_context": getattr(ctx, "selected_hypothesis_context", {}),
            "planner_round_context": getattr(ctx, "planner_round_context", {}),
            "projected_selected_context": getattr(ctx, "projected_selected_context", {}),
            "projected_planner_round_context": getattr(ctx, "projected_planner_round_context", {}),
        }
        output = {
            "parsed_output": getattr(ctx, "parsed_output", {}),
            "strategy_index": getattr(ctx, "strategy_index", {}),
        }
    elif component_kind == "router":
        inputs = {
            "planner_strategy": getattr(ctx, "planner_strategy", {}),
            "router_context_min": getattr(ctx, "router_context_min", {}),
            "reduced_context": getattr(ctx, "reduced_context", {}),
        }
        output = {
            "parsed_output": getattr(ctx, "parsed_output", {}),
            "task_bundle_index": getattr(ctx, "task_bundle_index", {}),
        }
    elif component_kind == "aggregation":
        inputs = {
            "worker_result_set": getattr(ctx, "worker_result_set", {}),
            "normalized_inputs": getattr(ctx, "normalized_inputs", {}),
            "overlap_diagnostics": getattr(ctx, "overlap_diagnostics", []),
        }
        output = {
            "parsed_output": getattr(ctx, "parsed_output", {}),
            "aggregation_handoff": getattr(ctx, "aggregation_handoff", {}),
            "repair_attempts": getattr(ctx, "repair_attempts", []),
        }
        extra.append(("repair_attempts", str(len(list(getattr(ctx, "repair_attempts", []) or [])))))
    elif component_kind == "state_manager":
        inputs = {
            "prior_state": getattr(ctx, "prior_state", {}),
            "aggregation_handoff": getattr(ctx, "aggregation_handoff", {}),
            "state_manager_context": getattr(ctx, "state_manager_context", {}),
        }
        output = {
            "state_delta_record": getattr(ctx, "state_delta_record", {}),
            "updated_batch_state": getattr(ctx, "updated_batch_state", {}),
            "state_update_result": getattr(ctx, "state_update_result", {}),
        }
    elif component_kind == "critic":
        dossier = dict(_fget(ctx, "critic_dossier", {}) or {})
        inputs = {
            "critic_input_min": _fget(ctx, "critic_input_min", {}),
            "critic_dossier": dossier,
            "refined_state_summary": _fget(ctx, "refined_state_summary", {}),
            "module_behavior_summaries": _fget(ctx, "module_behavior_summaries", []),
            "process_signal_summary": _fget(ctx, "process_signal_summary", {}),
        }
        output = dict(
            _fget(ctx, "critic_observations_payload", {})
            or _fget(ctx, "critic_observations", {})
            or {}
        )
        mode = str(output.get("mode") or cr.get("mode") or "legacy_v2")
        extra.append(("mode", mode))
        extra.append(("schema_version", str(cr.get("schema_version") or output.get("schema_version") or "—")))
        if metrics.get("retries_used") is not None:
            extra.append(("retries_used", str(metrics.get("retries_used"))))
        if mode == "inter_round":
            extra.append(("round_verdict", str(output.get("round_verdict") or "—")))
            extra.append(("directives", str(len(output.get("directives") or []))))
            rubric = output.get("rubric") or {}
            if isinstance(rubric, dict) and rubric:
                counts = {
                    v: sum(1 for e in rubric.values() if isinstance(e, dict) and e.get("verdict") == v)
                    for v in ("PASS", "CONCERN", "FAIL")
                }
                extra.append(("rubric", f"PASS={counts['PASS']} CONCERN={counts['CONCERN']} FAIL={counts['FAIL']}"))
        elif mode == "final_audit":
            extra.append(("overall_audit_verdict", str(output.get("overall_audit_verdict") or "—")))
            ledger = output.get("claim_verification_ledger") or []
            if isinstance(ledger, list):
                extra.append(("claims_audited", str(len(ledger))))
                cc = {
                    s: sum(1 for c in ledger if isinstance(c, dict) and c.get("status") == s)
                    for s in ("VERIFIED", "QUALIFIED", "CONTESTED", "UNSUPPORTED")
                }
                extra.append(("claim_counts", " ".join(f"{k}={v}" for k, v in cc.items())))
    elif component_kind == "tools":
        inputs = {
            "tool_call_request": _fget(ctx, "tool_call_request", {}),
            "tool_capability_record": _fget(ctx, "tool_capability_record", {}),
            "normalized_inputs": _fget(ctx, "normalized_inputs", {}),
        }
        output = {
            "parsed_output": _fget(ctx, "parsed_output", {}),
            "raw_tool_output": _fget(ctx, "raw_tool_output", {}),
        }
        extra.append(("tool_name", str(cr.get("tool_name") or (inputs["tool_call_request"] or {}).get("tool_name") or "—")))
        extra.append(("cache_hit", str(bool((_fget(ctx, "cache_record") or {}).get("cache_hit", False)))))
    elif component_kind == "final_batch_report":
        report_markdown = str(_fget(ctx, "report_markdown", "") or "")
        inputs = {"component_run": cr}
        output = {"report_chars": len(report_markdown), "report_path": paths.get("report_path", "")}
        extra.append(("report_chars", f"{len(report_markdown):,}"))
    elif component_kind == "dataset_merger":
        report_markdown = str(_fget(ctx, "report_markdown", "") or "")
        inputs = {"component_run": cr}
        output = dict(_fget(ctx, "report_json", {}) or {})
        extra.append(("report_chars", f"{len(report_markdown):,}"))
    elif component_kind == "partition_memory":
        inputs = {"component_run": cr}
        output = dict(_fget(ctx, "partition_memory", {}) or {})
        extra.append(("partition", str(output.get("partition_name") or cr.get("partition_name") or "—")))
    elif component_kind == "coverage_builder":
        inputs = {"component_run": cr}
        output = dict(_fget(ctx, "dataset_memory", {}) or {})
        extra.append(("dataset", str(output.get("dataset_name") or cr.get("dataset_name") or "—")))
    else:
        inputs = {}
        output = {}

    return {
        "component_run": cr,
        "inputs": inputs,
        "output": output,
        "validation": validation,
        "prompt": prompt,
        "raw": raw,
        "metrics": metrics,
        "replay": replay,
        "paths": paths,
        "extra_summary": extra,
        "report_markdown": report_markdown,
    }


def _render_critic_v3_overview(output: dict[str, Any]) -> str:
    """Render readable Markdown tables for Critic v3 inter_round or final_audit payloads."""
    if not isinstance(output, dict):
        return ""
    mode = str(output.get("mode") or "").strip()
    lines: list[str] = []
    if mode == "inter_round":
        rv = str(output.get("round_verdict") or "—")
        rv_rat = str(output.get("round_verdict_rationale") or "").strip()
        lines.append(f"## Round Verdict: `{rv}`")
        if rv_rat:
            lines.append(f"> {rv_rat}")
        rubric = output.get("rubric") or {}
        if isinstance(rubric, dict) and rubric:
            lines.extend(["", "## 5-Axis Rubric", "", "| Axis | Verdict | Rationale |", "| :--- | :--- | :--- |"])
            for axis, entry in rubric.items():
                if not isinstance(entry, dict):
                    continue
                v = str(entry.get("verdict") or "—")
                r = str(entry.get("rationale") or "").replace("|", "\\|").replace("\n", " ")
                lines.append(f"| `{axis}` | **{v}** | {r} |")
        directives = [d for d in (output.get("directives") or []) if isinstance(d, dict)]
        lines.extend(["", f"## Directives ({len(directives)})", ""])
        if not directives:
            lines.append("*(No directives emitted this round.)*")
        for d in directives:
            did = str(d.get("directive_id") or "")
            prio = str(d.get("priority") or "").upper()
            tgt = str(d.get("target_module") or "")
            act = str(d.get("action") or "")
            instr = str(d.get("instruction") or "")
            rat = str(d.get("rationale") or "")
            refs = ", ".join(str(r) for r in (d.get("cited_refs") or []))
            hids = ", ".join(str(h) for h in (d.get("hypothesis_ids") or []))
            meta_bits = [b for b in (f"hyp: `{hids}`" if hids else "", f"refs: `{refs}`" if refs else "") if b]
            meta = f" ({' · '.join(meta_bits)})" if meta_bits else ""
            lines.append(f"- **`[{did} | {prio}]` `{tgt}.{act}`**{meta}: {instr}")
            if rat:
                lines.append(f"  - *Why:* {rat}")
        assessments = [a for a in (output.get("prior_directive_assessments") or []) if isinstance(a, dict)]
        if assessments:
            lines.extend(["", "## Prior Directive Assessments", "", "| Directive | Outcome | Note |", "| :--- | :--- | :--- |"])
            for a in assessments:
                lines.append(
                    f"| `{a.get('directive_id', '')}` | `{a.get('outcome', '')}` | "
                    f"{str(a.get('note', '')).replace('|', '\\|')} |"
                )
    elif mode == "final_audit":
        ov = str(output.get("overall_audit_verdict") or "—")
        ov_rat = str(output.get("overall_rationale") or "").strip()
        lines.append(f"## Final Audit Verdict: `{ov}`")
        if ov_rat:
            lines.append(f"> {ov_rat}")
        ledger = [c for c in (output.get("claim_verification_ledger") or []) if isinstance(c, dict)]
        lines.extend(["", f"## Claim Verification Ledger ({len(ledger)})", ""])
        if not ledger:
            lines.append("*(No claims listed in ledger.)*")
        else:
            lines.extend(["| Claim | Hyp | Status | Action | Excerpt & Caveat |", "| :--- | :--- | :--- | :--- | :--- |"])
            for c in ledger:
                exc = str(c.get("finding_excerpt") or "").replace("|", "\\|").replace("\n", " ")
                cav = str(c.get("caveat_or_reason") or "").replace("|", "\\|").replace("\n", " ")
                lines.append(
                    f"| `{c.get('claim_id', '')}` | `{c.get('hypothesis_id', '')}` | "
                    f"**{c.get('status', '')}** | `{c.get('report_action', '')}` | {exc} *(Note: {cav})* |"
                )
        blind = [str(b).strip() for b in (output.get("unaddressed_blind_spots") or []) if str(b or "").strip()]
        if blind:
            lines.extend(["", "## Unaddressed Blind Spots", ""])
            for b in blind:
                lines.append(f"- {b}")
    return "\n".join(lines).strip()


def render_worker_step_md(task_id: str, trace: WorkerStepTrace, *, full_text: bool = False) -> str:
    """Render one reconstructed WorkerStepTrace with all attempts, prompts, and tool results."""
    parts = [
        f"# Worker `{task_id}` — Step {trace.step_index} ({trace.step_mode})",
        "",
        _kv_table([
            ("step_index", str(trace.step_index)),
            ("step_mode", trace.step_mode),
            ("attempts", str(len(trace.attempts))),
            ("decision", trace.decision or "—"),
            ("proposed_actions", str(len(trace.proposed_actions))),
            ("executed_actions", str(len(trace.executed_actions))),
            ("retries", str(len(trace.retry_events))),
            ("failures", str(len(trace.failure_events))),
        ]),
    ]
    if trace.flags:
        parts.extend(["", "## Flags / Warnings / Errors"])
        for flag in trace.flags:
            parts.append(f"- `{flag}`")
    if trace.reasoning_summary:
        parts.extend(["", "## Reasoning Summary", trace.reasoning_summary])
    if trace.proposed_actions:
        parts.extend(["", "## Proposed Actions", format_json_block(trace.proposed_actions, full_text=full_text)])
    if trace.action_results:
        parts.extend(["", "## Executed Tool Results", format_json_block(trace.action_results, full_text=full_text)])
    if trace.retry_events:
        parts.extend(["", "## Retry Events", format_json_block(trace.retry_events, full_text=full_text)])
    if trace.failure_events:
        parts.extend(["", "## Failure Events", format_json_block(trace.failure_events, full_text=full_text)])
    if trace.execution_history_before_step:
        parts.extend([
            "",
            f"## Execution History Before Step ({len(trace.execution_history_before_step)})",
            format_json_block(trace.execution_history_before_step, full_text=full_text),
        ])

    for attempt in trace.attempts:
        parts.extend([
            "",
            f"## Model Attempt {attempt.attempt_index} (`{attempt.step_mode}` · decision `{attempt.decision or '—'}`)",
        ])
        if attempt.repair_note:
            parts.append(f"> **Repair Note:** {attempt.repair_note}")
        if attempt.validator_output:
            parts.extend(["", "### Validator Output", render_validation_banner(attempt.validator_output), format_json_block(attempt.validator_output, full_text=full_text)])
        if attempt.parsed_output:
            parts.extend(["", "### Parsed Step Output", format_json_block(attempt.parsed_output, full_text=full_text)])
        parts.extend([
            "",
            f"### Prompt ({len(attempt.prompt_text):,} chars)",
            format_text_block(attempt.prompt_text, full_text=full_text),
            "",
            f"### Raw Model Response ({len(attempt.raw_response_text):,} chars)",
            format_text_block(attempt.raw_response_text, full_text=full_text),
        ])
    return "\n".join(parts)


def get_worker_traces(worker_ctx: Any) -> list[WorkerStepTrace]:
    """Reconstruct WorkerStepTrace list using the canonical observability helper."""
    return build_worker_step_traces(
        prompt_snapshots=list(getattr(worker_ctx, "prompt_snapshots", []) or []),
        raw_model_responses=list(getattr(worker_ctx, "raw_model_responses", []) or []),
        parsed_steps=list(getattr(worker_ctx, "parsed_steps", []) or []),
        tool_events=list(getattr(worker_ctx, "tool_events", []) or []),
        retry_events=list(getattr(worker_ctx, "retry_events", []) or []),
        failure_events=list(getattr(worker_ctx, "failure_events", []) or []),
    )


def _render_worker_subview(
    title: str,
    ctx: Any,
    subview_key: str,
    *,
    full_text: bool = False,
) -> str:
    cr = dict(getattr(ctx, "component_run", {}) or {})
    task = dict(getattr(ctx, "worker_task", {}) or {})
    metrics = dict(getattr(ctx, "runtime_metrics", {}) or {})
    validation = dict(getattr(ctx, "validation_report", {}) or {})
    result = dict(getattr(ctx, "worker_result", {}) or {})
    output = dict(getattr(ctx, "worker_output", {}) or {})
    task_id = str(cr.get("task_id") or task.get("task_id") or title)

    if subview_key == "0":
        findings = result.get("findings") or output.get("findings") or []
        contradictions = result.get("contradictions") or output.get("contradictions") or []
        limitations = result.get("limitations") or output.get("limitations") or []
        pairs = [
            ("task_id", task_id),
            ("status", str(cr.get("status", "unknown"))),
            ("worker_status", str(cr.get("worker_status", "unknown"))),
            ("model", str(cr.get("model_name", "unknown"))),
            ("steps_used", str(metrics.get("steps_used", len(getattr(ctx, "parsed_steps", []) or [])))),
            ("retries_used", str(metrics.get("retries_used", len(getattr(ctx, "retry_events", []) or [])))),
            ("tool_events", str(metrics.get("tool_event_count", len(getattr(ctx, "tool_events", []) or [])))),
            ("failure_events", str(metrics.get("failure_event_count", len(getattr(ctx, "failure_events", []) or [])))),
            ("duration_ms", str(metrics.get("duration_ms", "—"))),
            ("findings", str(len(findings) if isinstance(findings, list) else 0)),
            ("contradictions", str(len(contradictions) if isinstance(contradictions, list) else 0)),
            ("limitations", str(len(limitations) if isinstance(limitations, list) else 0)),
        ]
        parts = [
            f"# {title} — Summary",
            "",
            render_validation_banner(validation),
            "",
            _kv_table(pairs),
        ]
        scope = str(task.get("task_scope") or "").strip()
        if scope:
            parts.extend(["", "## Task Scope", scope])
        allowed = list(task.get("allowed_actions", []) or [])
        if allowed:
            parts.extend(["", "## Allowed Actions", ", ".join(f"`{a}`" for a in allowed)])
        parts.extend(["", "*Use tabs `1`–`7` above (or expand this worker's steps in the tree) to inspect every prompt, tool call, and validation check.*"])
        return "\n".join(parts)

    if subview_key == "1":
        return "\n".join([
            f"# {title} — [1] Inputs (Task & Runtime Context)",
            "",
            format_json_block({
                "worker_task": task,
                "worker_runtime_refs": getattr(ctx, "worker_runtime_refs", {}),
            }, full_text=full_text),
        ])

    if subview_key == "2":
        traces = get_worker_traces(ctx)
        parts = [f"# {title} — [2] Step Timeline ({len(traces)} steps)", ""]
        if not traces:
            parts.append("*No persisted Worker steps are available for this run.*")
            return "\n".join(parts)
        for tr in traces:
            tools = ", ".join(
                str(a.get("tool_name") or a.get("action_name") or "tool")
                for a in tr.action_results
            ) or "none"
            parts.append(
                f"### Step {tr.step_index} · `{tr.step_mode}` · decision `{tr.decision or '—'}` "
                f"· attempts `{len(tr.attempts)}` · tools `{tools}`"
            )
            if tr.reasoning_summary:
                parts.append(tr.reasoning_summary[:400])
            if tr.flags:
                parts.append("Flags: " + "; ".join(f"`{f}`" for f in tr.flags))
            parts.append("")
        parts.append("*Select an individual `Step N` node in the left tree to inspect its full prompt, raw response, and tool outputs.*")
        return "\n".join(parts)

    if subview_key == "3":
        traces = get_worker_traces(ctx)
        if not traces:
            return f"# {title} — [3] Latest Step\n\n*No persisted Worker steps are available for this run.*"
        return render_worker_step_md(task_id, traces[-1], full_text=full_text)

    if subview_key == "4":
        return "\n".join([
            f"# {title} — [4] Validation Report",
            "",
            render_validation_banner(validation),
            "",
            format_json_block(validation, full_text=full_text),
        ])

    if subview_key == "5":
        prompts = list(getattr(ctx, "prompt_snapshots", []) or [])
        responses = list(getattr(ctx, "raw_model_responses", []) or [])
        parts = [
            f"# {title} — [5] Prompts & Raw Responses",
            f"*Prompt snapshots: `{len(prompts)}` · Raw responses: `{len(responses)}`*",
            "",
        ]
        if not prompts and not responses:
            parts.append("*No prompt snapshots or raw responses persisted.*")
            return "\n".join(parts)
        for idx, p in enumerate(prompts, 1):
            label = f"Step {p.get('step_index', idx)} Attempt {p.get('attempt_index', 0)}"
            text = str(p.get("prompt_text", "") if isinstance(p, dict) else p)
            parts.extend([f"## Prompt {idx} ({label} · {len(text):,} chars)", format_text_block(text, full_text=full_text), ""])
        for idx, r in enumerate(responses, 1):
            label = f"Step {r.get('step_index', idx)} Attempt {r.get('attempt_index', 0)}"
            text = str(r.get("raw_response_text", "") if isinstance(r, dict) else r)
            parts.extend([f"## Raw Response {idx} ({label} · {len(text):,} chars)", format_text_block(text, full_text=full_text), ""])
        return "\n".join(parts)

    if subview_key == "6":
        return "\n".join([
            f"# {title} — [6] Trace & Result",
            "",
            format_json_block({
                "parsed_steps": getattr(ctx, "parsed_steps", []),
                "tool_events": getattr(ctx, "tool_events", []),
                "retry_events": getattr(ctx, "retry_events", []),
                "failure_events": getattr(ctx, "failure_events", []),
                "worker_result": result,
                "worker_output": output,
                "operational_trace": getattr(ctx, "operational_trace", {}),
            }, full_text=full_text),
        ])

    # subview_key == "7": Technical Details
    tech_pairs = [
        ("duration_ms", str(metrics.get("duration_ms", 0.0))),
        ("steps_used", str(metrics.get("steps_used", 0))),
        ("retries_used", str(metrics.get("retries_used", 0))),
        ("tool_event_count", str(metrics.get("tool_event_count", 0))),
        ("failure_event_count", str(metrics.get("failure_event_count", 0))),
        ("termination_cause", str(metrics.get("termination_cause", "unknown"))),
        ("fresh_execution", str(metrics.get("fresh_execution", True))),
        ("schema_version", str(metrics.get("schema_version", "unknown"))),
    ]
    ap = dict(getattr(ctx, "artifact_paths", {}) or {})
    parts = [
        f"# {title} — [7] Technical Details",
        "",
        "## Worker Metrics",
        _kv_table(tech_pairs),
        "",
        "## Artifact Paths",
    ]
    for k, v in sorted(ap.items()):
        parts.append(f"- **{k}:** `{v}`")
    parts.extend([
        "",
        "## Replay Metadata & Component Run",
        format_json_block({
            "component_run": cr,
            "replay_metadata": getattr(ctx, "replay_metadata", {}) or {},
        }, full_text=full_text),
    ])
    return "\n".join(parts)


def render_component_subview(
    component_kind: str,
    title: str,
    ctx: Any,
    subview_key: str = "0",
    *,
    full_text: bool = False,
    cli: Any = None,
    round_context: Any = None,
) -> str:
    """Render one exact sub-view for any persisted ATLAS component run."""
    if ctx is None:
        return f"# {title}\n\n*No persisted artifact is available for this component in the selected run.*"

    if component_kind == "worker":
        return _render_worker_subview(title, ctx, subview_key, full_text=full_text)

    data = _extract_standard_payloads(component_kind, ctx, cli=cli, round_context=round_context)
    cr = data["component_run"]
    validation = data["validation"]
    metrics = data["metrics"]

    if subview_key == "0":
        pairs = [
            ("status", str(cr.get("status", "unknown"))),
            ("model_name", str(cr.get("model_name", "unknown"))),
            ("duration_ms", str(metrics.get("duration_ms", "—"))),
            ("round_id", str(cr.get("round_id", "—"))),
            ("prompt_chars", f"{len(data['prompt']):,}"),
            ("raw_response_chars", f"{len(data['raw']):,}"),
            *data["extra_summary"],
        ]
        run_path = str(data["paths"].get("component_run_path", ""))
        if run_path:
            pairs.append(("run_dir", Path(run_path).parent.name))
        parts = [
            f"# {title} — Summary",
            "",
            render_validation_banner(validation),
            "",
            _kv_table(pairs),
        ]
        if component_kind == "critic":
            critic_md = _render_critic_v3_overview(data["output"])
            if critic_md:
                parts.extend(["", critic_md])
        parts.extend([
            "",
            "*Switch tabs `1`–`5` above to inspect Inputs/Report, Parsed Output, Validation Report, exact Prompt & Raw LLM Response, or Technical Details.*",
        ])
        return "\n".join(parts)

    if subview_key == "1":
        if component_kind in {"final_batch_report", "dataset_merger"} and data.get("report_markdown"):
            return f"# {title} — [1] Rendered Report\n\n{data['report_markdown']}"
        return f"# {title} — [1] Inputs\n\n{format_json_block(data['inputs'], full_text=full_text)}"

    if subview_key == "2":
        if component_kind == "critic":
            critic_md = _render_critic_v3_overview(data["output"])
            if critic_md:
                return f"# {title} — [2] Parsed Output\n\n{critic_md}\n\n## Raw JSON\n\n{format_json_block(data['output'], full_text=full_text)}"
        return f"# {title} — [2] Parsed Output\n\n{format_json_block(data['output'], full_text=full_text)}"

    if subview_key == "3":
        return "\n".join([
            f"# {title} — [3] Validation Report",
            "",
            render_validation_banner(validation),
            "",
            format_json_block(validation, full_text=full_text),
        ])

    if subview_key == "4":
        prompt = data["prompt"]
        raw = data["raw"]
        return "\n".join([
            f"# {title} — [4] Prompt & Raw LLM Response",
            f"*Prompt: `{len(prompt):,}` chars · Raw response: `{len(raw):,}` chars*",
            "",
            "## Rendered Prompt",
            format_text_block(prompt, full_text=full_text),
            "",
            "## Raw Model Response",
            format_text_block(raw, full_text=full_text),
        ])

    # subview_key == "5": Technical Details
    parts = [f"# {title} — [5] Technical Details", "", "## Artifact Paths"]
    if data["paths"]:
        for k, v in sorted(data["paths"].items()):
            parts.append(f"- **{k}:** `{v}`")
    else:
        parts.append("*(no artifact paths recorded)*")
    parts.extend([
        "",
        "## Metrics, Replay & Component Run",
        format_json_block({
            "component_run": cr,
            "runtime_metrics": metrics,
            "replay_metadata": data["replay"],
        }, full_text=full_text),
    ])
    return "\n".join(parts)
