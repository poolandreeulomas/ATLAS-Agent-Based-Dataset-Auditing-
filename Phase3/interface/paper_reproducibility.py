"""Paper Reproducibility Hub for ATLAS (SIGMETRICS / POMACS reviewer menu).

Provides a structured menu surface for paper reviewers to inspect:
1. Executed experiments & runs (recovery, external transfer, model matrix)
2. Architectural ablation studies (A1 Direct ReAct, A2 Sequential, A3 No Critic)
3. Statistical & heuristic baselines (Flood et al. common-scope comparison)
4. Frozen configurations, manifests, checksums & reference catalogue
5. Reproducibility scripts & exact commands to regenerate runs and tables

All experiment execution tables remain explicitly marked as awaiting the frozen
paper evaluation campaign until their artifact bundles are populated.
"""

from __future__ import annotations

from textwrap import fill
from typing import Any

from interface.welcome import _rule, _subtle_rule, is_color_supported, style

WIDTH = 68

PAPER_SECTIONS: list[dict[str, Any]] = [
    {
        "id": "experiments",
        "key": "1",
        "title": "Executed Experiments & Runs",
        "subtitle": "Literature recovery (E1), external transfer, models (E4) & L0/L1 (E6)",
        "status": "Planned / awaiting frozen campaign",
        "summary": (
            "Houses the frozen partition runs across CICIDS2017, UNSW-NB15, and "
            "external unseen datasets (e.g., ToN-IoT), repeated seeds on anchor "
            "partitions, model comparisons, and L0/L1 semantic sensitivity runs."
        ),
        "entries": [
            ("E1 -- Literature Recovery", "Pending frozen campaign (12 partitions + anchor repeats)"),
            ("E4 -- Model Comparison", "Pending model matrix on fixed ATLAS harness"),
            ("E6 -- Semantic Control (L0/L1)", "Pending paired anonymised runs on anchor partition"),
            ("External Dataset Transfer", "Pending unseen schema evaluation (e.g., ToN-IoT)"),
        ],
        "expected_paths": [
            "paper/plan_de_evaluacion.md",
            "nids-smell-audit/Phase3/logs/phase3a_runtime_runs/",
            "nids-smell-audit/evaluation/outputs/",
        ],
    },
    {
        "id": "ablations",
        "key": "2",
        "title": "Ablation Studies",
        "subtitle": "Controlled layer isolations (A1 Direct ReAct, A2 Sequential, A3 No Critic)",
        "status": "Planned / awaiting ablation runs",
        "summary": (
            "Isolates the contribution of ATLAS's cognitive, worker-execution, "
            "and critic layers under matched budgets, tools, and partitions."
        ),
        "entries": [
            ("A1 -- Direct ReAct (Single Agent)", "Same substrate + tools, no hypothesis/planner workflow"),
            ("A2 -- Sequential Investigation", "Full cognitive layer with sequential execution"),
            ("A3 -- ATLAS without Critic", "Full pipeline with round-to-round critic disabled"),
            ("Full ATLAS Reference", "Matched anchor partitions and seeds for paired comparison"),
        ],
        "expected_paths": [
            "paper/plan_de_evaluacion.md (Section 3)",
            "nids-smell-audit/Phase3/phase3_runtime/orchestrator.py",
        ],
    },
    {
        "id": "baselines",
        "key": "3",
        "title": "Statistical Baselines (Flood et al.)",
        "subtitle": "Common-scope reproduction of existing NIDS dataset heuristics",
        "status": "Planned / awaiting baseline scripts",
        "summary": (
            "Reproduces applicable CSV statistical and heuristic analyses from "
            "Flood et al. (EuroS&P 2024) on identical partitions for fair "
            "common-scope comparison."
        ),
        "entries": [
            ("Diversity & Repetition Checks", "Pending common-scope reproduction script"),
            ("Feature Dependency Heuristics", "Pending common-scope reproduction script"),
            ("Per-Finding Comparison Matrix", "Pending matched outcome adjudication table"),
        ],
        "expected_paths": [
            "paper/plan_de_evaluacion.md (Section 4)",
            "nids-smell-audit/evaluation/scripts/",
        ],
    },
    {
        "id": "configs",
        "key": "4",
        "title": "Configurations & Frozen Manifests",
        "subtitle": "Model versions, prompt commits, dataset hashes & reference catalogue",
        "status": "Drafting / awaiting freeze",
        "summary": (
            "Tracks exact commit hashes, dataset checksums, model identifiers, "
            "token budgets, and the pre-registered literature reference catalogue."
        ),
        "entries": [
            ("Frozen Literature Catalogue", "In preparation (target: audited T1/T2/T3 catalogue)"),
            ("Experimental Run Manifests", "Recorded per run in run_manifest.json"),
            ("Dataset Checksums & Splits", "Pending frozen manifest export"),
            ("Prompt & Tool Versions", "Tracked per run via component_run.json / replay_metadata.json"),
        ],
        "expected_paths": [
            "paper/SIGMETRICS_ATLAS_Rubrica_y_Guia.md",
            "nids-smell-audit/Phase3/data/",
        ],
    },
    {
        "id": "scripts",
        "key": "5",
        "title": "Reproducibility Scripts & Commands",
        "subtitle": "Exact entry points to re-run audits, extract metrics & rebuild tables",
        "status": "Partially available (pipeline scripts pending paper freeze)",
        "summary": (
            "Provides direct commands for reviewers to reproduce partition runs, "
            "validate logs, extract evaluation metrics, and regenerate tables."
        ),
        "entries": [
            ("Partition CLI (Single Mode)", "python -m phase3_runtime.orchestrator --mode full_batch"),
            ("Corpus Validation", "python evaluation/scripts/validate_corpus.py"),
            ("Metric Extraction", "python evaluation/scripts/extract_metrics.py"),
            ("Metric Aggregation", "python evaluation/scripts/aggregate_metrics.py"),
            ("Paper Campaign Runner", "Pending unified paper_eval runner script"),
        ],
        "expected_paths": [
            "nids-smell-audit/evaluation/scripts/",
            "nids-smell-audit/evaluation/README.md",
            "paper/manuscript/main.tex",
        ],
    },
]

PAPER_SECTION_MAP: dict[str, dict[str, Any]] = {s["id"]: s for s in PAPER_SECTIONS}


def _wrap(text: str, indent: str = "  ") -> list[str]:
    if not text.strip():
        return [""]
    wrapped = fill(
        text.strip(),
        width=WIDTH,
        initial_indent=indent,
        subsequent_indent=indent,
    ).splitlines()
    if is_color_supported():
        return [style(line, "light_grey") for line in wrapped]
    return wrapped


def _menu_item(key: str, label: str, desc: str | None = None) -> list[str]:
    use_color = is_color_supported()
    badge = f"[{key}]"
    prefix = f"  {badge} "
    wrapped = fill(
        label,
        width=WIDTH,
        initial_indent=prefix,
        subsequent_indent=" " * len(prefix),
    ).splitlines()
    out: list[str] = []
    for idx, line in enumerate(wrapped):
        if idx == 0 and use_color:
            out.append(f"  {style(badge, 'gold', bold=True)} {style(line[len(prefix):], 'amber', bold=True)}")
        elif use_color:
            out.append(style(line, "amber", bold=True))
        else:
            out.append(line)
    if desc:
        sub = fill(desc, width=WIDTH, initial_indent="      ", subsequent_indent="      ").splitlines()
        if use_color:
            out.extend(style(l, "muted") for l in sub)
        else:
            out.extend(sub)
    return out


def _block(title: str, body: list[str]) -> str:
    use_color = is_color_supported()
    top = _rule("=", "ochre")
    t_lines = fill(title, width=WIDTH - 4, initial_indent="  ", subsequent_indent="  ").splitlines()
    header = [style(l, "amber", bold=True) if use_color else l for l in t_lines]
    return "\n".join([top, *header, top, *body, top])


def render_paper_menu() -> str:
    """Render the Paper Reproducibility Hub menu for reviewers."""
    use_color = is_color_supported()
    body: list[str] = [
        *_wrap("Reviewer-oriented reproducibility hub: executed campaigns, ablations, baselines, frozen configs, and regeneration scripts."),
        _subtle_rule("-", "brown"),
        style("  Paper Sections", "gold", bold=True) if use_color else "  Paper Sections",
    ]
    for sec in PAPER_SECTIONS:
        body.extend(_menu_item(sec["key"], sec["title"], sec["subtitle"]))

    body.extend([
        _subtle_rule("-", "brown"),
        style("  Navigation", "gold", bold=True) if use_color else "  Navigation",
        *_menu_item("H", "Help (Paper & Reproducibility Guide)"),
        *_menu_item("U", "Use ATLAS (Interactive Console)"),
        *_menu_item("B", "Back to Welcome Screen"),
        *_menu_item("Q", "Quit"),
    ])
    return _block("ATLAS -- Paper & Reproducibility Hub", body)


def render_paper_section(section_id: str) -> str:
    """Render details for one Paper Reproducibility Hub subsection."""
    sec = PAPER_SECTION_MAP.get(section_id, PAPER_SECTIONS[0])
    use_color = is_color_supported()
    status_raw = f"  Status : {sec['status']}"
    wrapped_status = fill(
        status_raw,
        width=WIDTH,
        initial_indent="",
        subsequent_indent="           ",
    ).splitlines()
    if use_color:
        status_lines = [
            f"  {style('Status :', 'gold')} {style(line[11:], 'light_grey')}"
            if i == 0
            else style(line, "light_grey")
            for i, line in enumerate(wrapped_status)
        ]
    else:
        status_lines = wrapped_status

    body: list[str] = [
        *status_lines,
        "",
        *_wrap(sec["summary"]),
        "",
        _subtle_rule("-", "brown"),
        "",
        style("  Tracked Items", "gold", bold=True) if use_color else "  Tracked Items",
        "",
    ]
    for name, detail in sec["entries"]:
        body.extend(_menu_item("-", name, detail))
        body.append("")

    body.extend([
        _subtle_rule("-", "brown"),
        "",
        style("  Workspace Paths", "gold", bold=True) if use_color else "  Workspace Paths",
        "",
    ])
    for path_str in sec["expected_paths"]:
        body.extend(_wrap(f"- {path_str}"))

    body.extend([
        "",
        _subtle_rule("-", "brown"),
        "",
        *_menu_item("H", "Help (Paper & Reproducibility Guide)"),
        *_menu_item("B", "Back to Paper Hub"),
        *_menu_item("W", "Welcome Screen"),
        *_menu_item("Q", "Quit"),
    ])
    return _block(f"Paper: {sec['title']}", body)
