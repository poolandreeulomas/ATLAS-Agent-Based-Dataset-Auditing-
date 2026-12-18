"""Markdown formatters for the Modern TUI Dataset Inspector (Global & Partition views)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from atlas.paths import resolve_saved_artifact_path
from atlas.runtime.dataset.runtime_artifacts import (
    DatasetRuntimeArtifacts,
    SinglePartitionResult,
)


def _coverage_bar(count: int, total: int, width: int = 10) -> str:
    if total <= 0:
        return "░" * width + " 0%"
    ratio = max(0.0, min(1.0, count / total))
    filled = int(round(ratio * width))
    pct = int(round(ratio * 100))
    return f"{'█' * filled}{'░' * (width - filled)} {pct}%"


def _parse_ratio(text: str) -> tuple[int, int]:
    try:
        left, right = str(text).split("/", 1)
        return int(left.strip()), int(right.strip())
    except Exception:
        return 0, 0


def _fmt_duration(seconds: float | None) -> str:
    if seconds is None or seconds <= 0:
        return "—"
    secs = int(round(seconds))
    if secs < 60:
        return f"{secs}s"
    return f"{secs // 60}m {secs % 60:02d}s"


def _short_tier(text: str) -> str:
    """Extract a compact tier badge from full-sentence risk/confidence descriptions."""
    raw = str(text or "").strip().replace("\n", " ")
    if not raw or raw == "—":
        return "—"
    low = raw.lower()
    if low.startswith("moderate to high") or low.startswith("moderate-to-high") or low.startswith("moderate-high"):
        return "Moderate–High"
    if low.startswith("low to moderate") or low.startswith("low-to-moderate") or low.startswith("low-moderate"):
        return "Low–Moderate"
    for prefix, label in (
        ("critical", "Critical"),
        ("very high", "Very High"),
        ("high", "High"),
        ("strong", "Strong"),
        ("moderate", "Moderate"),
        ("medium", "Medium"),
        ("limited", "Limited"),
        ("low", "Low"),
        ("weak", "Weak"),
    ):
        if low.startswith(prefix):
            return label
    head = raw.split(";", 1)[0].split(":", 1)[0].strip()
    return head if len(head) <= 22 else head[:19] + "…"


def _load_json_safe(path_str: str | None) -> dict[str, Any]:
    if not path_str:
        return {}
    p = resolve_saved_artifact_path(path_str)
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def render_dataset_overview_md(artifacts: DatasetRuntimeArtifacts, run_dir: Path) -> str:
    """Render the top-level executive summary of a dataset audit run."""
    report = artifacts.final_dataset_report if isinstance(artifacts.final_dataset_report, dict) else {}
    dm = artifacts.dataset_memory if isinstance(artifacts.dataset_memory, dict) else {}
    meta = dm.get("execution_metadata") or {}

    title = str(report.get("title") or f"{artifacts.dataset_name} — Dataset Audit")
    lines = [f"# {title}", ""]

    staged_note = (
        f" (of {artifacts.total_batches_staged} staged)"
        if artifacts.total_batches_staged
        else ""
    )
    total_dur = sum(float(r.duration_seconds or 0.0) for r in artifacts.partition_results if r.status == "completed")
    families_n = len(dm.get("artifact_family_coverage") or [])
    findings_n = len(dm.get("finding_coverage") or [])
    contradictions_n = len(report.get("contradictions") or [])

    lines.extend([
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| **Run ID** | `{artifacts.run_id}` |",
        f"| **Dataset** | {artifacts.dataset_name} |",
        f"| **Overall Status** | **{artifacts.overall_status}** |",
        f"| **Partitions Audited** | {artifacts.completed_partitions} / {artifacts.total_partitions}{staged_note} |",
        f"| **Failed / Skipped** | {artifacts.failed_partitions} / {artifacts.skipped_partitions} |",
        f"| **Stop Reason** | `{artifacts.stop_reason or meta.get('stop_reason') or 'all_completed'}` |",
        f"| **Total Partition Time** | {_fmt_duration(total_dur)} |",
        f"| **Artifact Families Covered** | {families_n} |",
        f"| **Canonical Findings Covered** | {findings_n} |",
        f"| **Contradictions Flagged** | {contradictions_n} |",
        "",
    ])

    if artifacts.novelty_curve:
        curve_str = " → ".join(f"+{n}" for n in artifacts.novelty_curve)
        lines.append(f"> **Discovery Novelty Curve (new families + findings per batch):** `{curve_str}`")
        lines.append("")

    if artifacts.error_message:
        lines.extend([
            "## Runtime Warnings / Errors",
            f"- {artifacts.error_message}",
            "",
        ])

    overview = str(report.get("dataset_overview") or "").strip()
    if overview:
        lines.extend(["## Dataset Overview", overview, ""])

    rec = str(report.get("final_recommendation") or "").strip()
    if rec:
        lines.extend(["## Final Recommendation", rec, ""])

    if not overview and not rec:
        lines.extend([
            "## Synthesis Status",
            "No synthesized `FinalDatasetReport` is attached to this run yet. "
            "Check **Coverage Matrix & Impact** and individual **Partitions** in the sidebar.",
            "",
        ])

    lines.append(f"*Artifacts directory:* `{run_dir}`")
    return "\n".join(lines).strip()


def render_coverage_and_impact_md(artifacts: DatasetRuntimeArtifacts) -> str:
    """Render deterministic cross-partition coverage tables and per-partition impact."""
    dm = artifacts.dataset_memory if isinstance(artifacts.dataset_memory, dict) else {}
    lines = ["# Coverage Matrix & Impact", ""]

    if not dm:
        lines.append("No `dataset_memory` coverage data is available for this run.")
        return "\n".join(lines)

    # 1. Artifact Family Coverage (with aggregated impact when present)
    fam_cov = list(dm.get("artifact_family_coverage") or [])
    lines.append("## Artifact Family Coverage")
    if fam_cov:
        lines.extend([
            "| Artifact Family | Coverage | Prevalence | Mean / Max Impact |",
            "| :--- | :---: | :--- | :---: |",
        ])
        for item in sorted(
            fam_cov,
            key=lambda x: (
                -_parse_ratio(x.get("coverage", "0/1"))[0],
                -(float(x.get("mean_impact") or 0.0)),
            ),
        ):
            fam = str(item.get("family") or "—")
            cov_str = str(item.get("coverage") or "0/0")
            c, t = _parse_ratio(cov_str)
            mean_imp = item.get("mean_impact")
            max_imp = item.get("max_impact")
            if mean_imp is not None and max_imp is not None:
                imp_str = f"`{float(mean_imp):.0f} / {float(max_imp):.0f}`"
            elif mean_imp is not None:
                imp_str = f"`{float(mean_imp):.0f}`"
            else:
                imp_str = "—"
            lines.append(f"| **{fam}** | `{cov_str}` | `{_coverage_bar(c, t)}` | {imp_str} |")
    else:
        lines.append("No artifact families recorded.")
    lines.append("")

    # 2. Canonical Finding Coverage
    find_cov = list(dm.get("finding_coverage") or [])
    lines.append("## Canonical Finding Coverage")
    if find_cov:
        lines.extend([
            "| Finding | Coverage | Prevalence |",
            "| :--- | :---: | :--- |",
        ])
        for item in sorted(find_cov, key=lambda x: -_parse_ratio(x.get("coverage", "0/1"))[0]):
            fname = str(item.get("finding") or "—")
            cov_str = str(item.get("coverage") or "0/0")
            c, t = _parse_ratio(cov_str)
            lines.append(f"| {fname} | `{cov_str}` | `{_coverage_bar(c, t)}` |")
    else:
        lines.append("No canonical findings recorded.")
    lines.append("")

    # 3. Per-Partition Impact / Risk Summary
    summaries = list(dm.get("partition_summaries") or [])
    lines.append("## Per-Partition Risk & Impact")
    if summaries:
        lines.extend([
            "| Partition | Risk | Confidence | Findings | Families | Open Risks | Recommendation |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
        ])
        detail_notes: list[str] = []
        for ps in summaries:
            pid = str(ps.get("partition_id") or "—")
            risk_full = str(ps.get("risk_level") or "—").strip()
            conf_full = str(ps.get("confidence_level") or "—").strip()
            risk = _short_tier(risk_full)
            conf = _short_tier(conf_full)
            fc = ps.get("major_findings_count", 0)
            ac = ps.get("artifact_families_count", 0)
            rc = ps.get("open_risks_count", 0)
            rec = str(ps.get("recommendation") or "—").replace("\n", " ")
            if len(rec) > 48:
                rec = rec[:45] + "…"
            lines.append(f"| `{pid}` | **{risk}** | {conf} | {fc} | {ac} | {rc} | {rec} |")
            if len(risk_full) > 28 or len(conf_full) > 28:
                detail_notes.append(f"- **`{pid}`** — *Risk:* {risk_full} · *Confidence:* {conf_full}")
        if detail_notes:
            lines.extend(["", "### Detailed Partition Assessments", *detail_notes])
    else:
        lines.append("No partition summaries available.")
    lines.append("")

    # 4. Coverage interpretation from FinalDatasetReport (if available)
    report = artifacts.final_dataset_report if isinstance(artifacts.final_dataset_report, dict) else {}
    interp = str(report.get("coverage_interpretation") or "").strip()
    if interp:
        lines.extend(["## Coverage Interpretation (Dataset Merger)", interp, ""])

    return "\n".join(lines).strip()


def render_recurring_families_md(artifacts: DatasetRuntimeArtifacts) -> str:
    """Render recurring artifact families with severity/impact and partition support."""
    report = artifacts.final_dataset_report if isinstance(artifacts.final_dataset_report, dict) else {}
    families = list(report.get("recurring_artifact_families") or [])
    lines = ["# Recurring Artifact Families", ""]
    if not families:
        lines.append("No recurring artifact families were reported by the Dataset Merger.")
        return "\n".join(lines)

    for af in families:
        name = str(af.get("pattern_name") or "Unnamed Pattern")
        sev = str(af.get("severity") or "unspecified")
        desc = str(af.get("description") or "").strip()
        batches = [str(b) for b in (af.get("observed_in_batches") or [])]
        lines.append(f"## {name}")
        lines.append(f"- **Severity / Impact:** `{sev}`")
        lines.append(f"- **Observed in ({len(batches)}):** {', '.join(f'`{b}`' for b in batches) or '—'}")
        lines.append("")
        if desc:
            lines.append(desc)
            lines.append("")
    return "\n".join(lines).strip()


def render_recurring_findings_md(artifacts: DatasetRuntimeArtifacts) -> str:
    """Render recurring cross-partition findings."""
    report = artifacts.final_dataset_report if isinstance(artifacts.final_dataset_report, dict) else {}
    findings = list(report.get("recurring_findings") or [])
    lines = ["# Recurring Findings", ""]
    if not findings:
        lines.append("No recurring findings were reported by the Dataset Merger.")
        return "\n".join(lines)

    for rf in findings:
        fid = str(rf.get("finding_id") or "Finding")
        ftype = str(rf.get("finding_type") or "—")
        desc = str(rf.get("description") or "").strip()
        batches = [str(b) for b in (rf.get("batch_ids") or [])]
        note = str(rf.get("consistency_note") or "").strip()
        lines.append(f"## {fid}")
        lines.append(f"- **Type:** `{ftype}`")
        lines.append(f"- **Observed in ({len(batches)}):** {', '.join(f'`{b}`' for b in batches) or '—'}")
        if note:
            lines.append(f"- **Consistency Note:** {note}")
        lines.append("")
        if desc:
            lines.append(desc)
            lines.append("")
    return "\n".join(lines).strip()


def render_synthesis_and_contradictions_md(artifacts: DatasetRuntimeArtifacts) -> str:
    """Render cross-partition synthesis narrative and explicit contradictions."""
    report = artifacts.final_dataset_report if isinstance(artifacts.final_dataset_report, dict) else {}
    lines = ["# Cross-Partition Synthesis & Contradictions", ""]

    synth = str(report.get("cross_partition_synthesis") or "").strip()
    lines.append("## Cross-Partition Synthesis")
    lines.append(synth if synth else "No cross-partition synthesis narrative recorded.")
    lines.append("")

    contradictions = list(report.get("contradictions") or [])
    lines.append(f"## Contradictions ({len(contradictions)})")
    if not contradictions:
        lines.append("No contradictions were flagged across audited partitions.")
    else:
        for c in contradictions:
            cid = str(c.get("contradiction_id") or "Contradiction")
            status = str(c.get("resolution_status") or "unresolved")
            lines.append(f"### {cid} (`{status}`)")
            lines.append(f"- **{c.get('batch_a', 'Batch A')}:** {c.get('finding_a', '—')}")
            lines.append(f"- **{c.get('batch_b', 'Batch B')}:** {c.get('finding_b', '—')}")
            desc = str(c.get("description") or "").strip()
            if desc:
                lines.append(f"\n{desc}")
            lines.append("")
    return "\n".join(lines).strip()


def render_final_report_md(artifacts: DatasetRuntimeArtifacts, run_dir: Path) -> str:
    """Load the persisted `final_dataset_report.md` if present, else format JSON."""
    candidates: list[Path] = []
    if artifacts.final_report_output_dir:
        out_dir = resolve_saved_artifact_path(artifacts.final_report_output_dir)
        candidates.append(out_dir / "final_dataset_report.md")
    candidates.append(run_dir / "final_report" / "final_dataset_report.md")

    for cand in candidates:
        if cand.is_file():
            try:
                return cand.read_text(encoding="utf-8").strip()
            except Exception:
                pass

    if artifacts.final_dataset_report:
        return (
            "# Final Dataset Report (JSON)\n\n```json\n"
            + json.dumps(artifacts.final_dataset_report, indent=2, ensure_ascii=True, default=str)
            + "\n```"
        )
    return "# Final Dataset Report\n\nNo final dataset report has been generated for this run."


def render_global_profile_md(artifacts: DatasetRuntimeArtifacts) -> str:
    """Render Capa 0 streaming profile summary if available."""
    gp = _load_json_safe(artifacts.global_profile_path)
    lines = ["# Global Streaming Profile (0 LLM)", ""]
    if not gp:
        lines.append(
            "No `global_profile.json` was recorded for this run "
            "(pre-partitioned multi-file runs skip single-file streaming profiling)."
        )
        return "\n".join(lines)

    dup_tag = "exact" if gp.get("duplication_exact", True) else "sampled estimate"
    size_mb = float(gp.get("file_size_bytes") or 0) / (1024.0 * 1024.0)
    lines.extend([
        "| Property | Value |",
        "| :--- | :--- |",
        f"| **Source** | `{gp.get('source_path', '—')}` |",
        f"| **Total Rows** | {int(gp.get('total_rows') or 0):,} ({size_mb:.1f} MB) |",
        f"| **Normal vs. Attack** | {int(gp.get('normal_count') or 0):,} vs. {int(gp.get('attack_count') or 0):,} |",
        f"| **Inverted Imbalance** | `{bool(gp.get('inverted_imbalance'))}` |",
        f"| **Empty Rows** | {int(gp.get('empty_row_count') or 0):,} |",
        f"| **Global Duplicates** | {int(gp.get('global_duplicate_rows') or 0):,} ({float(gp.get('global_duplicate_rate') or 0) * 100:.2f}%, {dup_tag}) |",
        f"| **Cross-Chunk Duplicates** | {int(gp.get('cross_chunk_duplicate_rows') or 0):,} ({float(gp.get('cross_chunk_duplicate_rate') or 0) * 100:.2f}%) |",
        f"| **Label Transition Rate** | `{gp.get('label_transition_rate', '—')}` |",
        f"| **Mean / Max Chunk Drift** | `{gp.get('mean_chunk_drift', '—')}` / `{gp.get('max_chunk_drift', '—')}` |",
        f"| **Recommended Strategy** | `{gp.get('recommended_strategy', '—')}` |",
        "",
    ])
    rare = list(gp.get("rare_classes") or [])
    if rare:
        lines.append(f"**Rare classes protected:** {', '.join(f'`{r}`' for r in rare)}")
        lines.append("")
    const_cols = list(gp.get("global_constant_columns") or [])
    if const_cols:
        lines.append(f"**Global constant columns ({len(const_cols)}):** {', '.join(f'`{c}`' for c in const_cols[:25])}")
        lines.append("")
    label_counts = gp.get("label_counts") or {}
    if label_counts:
        lines.extend(["## Class Distribution", "| Label | Count |", "| :--- | ---: |"])
        for lbl, cnt in sorted(label_counts.items(), key=lambda kv: -int(kv[1])):
            lines.append(f"| `{lbl}` | {int(cnt):,} |")
        lines.append("")
    return "\n".join(lines).strip()


def render_partition_detail_md(
    result: SinglePartitionResult,
    run_dir: Path,
    *,
    include_full_report: bool = True,
) -> str:
    """Render one partition's audit status, extracted memory, and markdown report."""
    lines = [f"# Partition · {result.partition_name}", ""]
    can_drill = bool(result.partition_run_dir and resolve_saved_artifact_path(result.partition_run_dir).is_dir())
    lines.extend([
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| **Status** | **{result.status}** |",
        f"| **Duration** | {_fmt_duration(result.duration_seconds)} |",
        f"| **Attempts** | {result.attempt_count} |",
        f"| **Deep Partition Trace** | {'Available — press `I` to open Run Inspector' if can_drill else 'Not linked'} |",
        "",
    ])

    if result.error_message:
        lines.extend(["## Error", f"```\n{result.error_message}\n```", ""])

    pm = result.partition_memory if isinstance(result.partition_memory, dict) else {}
    if pm and "error" not in pm:
        assess = pm.get("overall_assessment") or {}
        if assess:
            lines.append("## Overall Assessment")
            if assess.get("risk_level"):
                lines.append(f"- **Risk Level:** {assess.get('risk_level')}")
            if assess.get("confidence_level"):
                lines.append(f"- **Confidence Level:** {assess.get('confidence_level')}")
            lines.append("")
        rec = str(pm.get("recommendation") or "").strip()
        if rec:
            lines.extend(["## Recommendation", rec, ""])
        fams = list(pm.get("artifact_families") or [])
        if fams:
            lines.append("## Artifact Families")
            for f in fams:
                if isinstance(f, dict):
                    fname = str(f.get("family") or "—")
                    impact = f.get("impact")
                    imp_badge = f" *(impact: {impact}/100)*" if impact is not None else ""
                    support = str(f.get("support") or f.get("summary") or "").strip()
                    ev_raw = f.get("evidence")
                    ev_str = ""
                    if isinstance(ev_raw, list) and ev_raw:
                        ev_str = "\n  - *Evidence:* " + ", ".join(f"`{e}`" for e in ev_raw)
                    elif isinstance(ev_raw, str) and ev_raw.strip():
                        ev_str = f"\n  - *Evidence:* {ev_raw.strip()}"
                    body = f": {support}" if support else ""
                    lines.append(f"- **{fname}**{imp_badge}{body}{ev_str}")
                else:
                    lines.append(f"- **{f}**")
            lines.append("")
        findings = list(pm.get("major_findings") or [])
        if findings:
            lines.append("## Major Findings")
            for item in findings:
                if isinstance(item, dict):
                    canonical = str(item.get("canonical_name") or "").strip()
                    display = str(item.get("display_name") or item.get("title") or "").strip()
                    desc = str(item.get("summary") or item.get("description") or "").strip()
                    impact = item.get("impact")
                    conf = item.get("confidence")
                    meta_bits: list[str] = []
                    if impact is not None:
                        meta_bits.append(f"impact: {impact}/100")
                    if conf is not None:
                        meta_bits.append(f"confidence: {conf}%")
                    meta_str = f" *({', '.join(meta_bits)})*" if meta_bits else ""
                    if display and canonical and display != canonical:
                        header = f"**{display}** (`{canonical}`){meta_str}"
                    else:
                        header = f"**{display or canonical or 'Finding'}**{meta_str}"
                    lines.append(f"- {header}" + (f": {desc}" if desc else ""))
                else:
                    lines.append(f"- {item}")
            lines.append("")
        risks = list(pm.get("open_risks") or [])
        if risks:
            lines.append("## Open Risks")
            for rk in risks:
                lines.append(f"- {rk}")
            lines.append("")

    if include_full_report:
        md_candidates: list[Path] = []
        if result.report_markdown_path:
            md_candidates.append(resolve_saved_artifact_path(result.report_markdown_path))
        if result.batch_report:
            bp = resolve_saved_artifact_path(result.batch_report)
            if bp.is_file() and bp.suffix.lower() == ".md":
                md_candidates.append(bp)
            elif bp.is_dir():
                md_candidates.append(bp / "final_report.md")
        md_candidates.append(run_dir / "batch_reports" / f"{result.partition_name}.md")

        for cand in md_candidates:
            if cand.is_file():
                try:
                    body = cand.read_text(encoding="utf-8").strip()
                    if body:
                        lines.extend(["---", "", "## Full Partition Audit Report", "", body])
                        break
                except Exception:
                    pass

    return "\n".join(lines).strip()
