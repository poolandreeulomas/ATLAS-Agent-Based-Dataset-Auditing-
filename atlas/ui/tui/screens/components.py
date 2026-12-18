"""Native Textual debugging screens for every isolated ATLAS pipeline component.

Replaces forced classic-terminal menus inside ``DebuggingComponentsScreen`` with:
- ``ComponentHubScreen``: per-component dashboard (SessionStrip + ActionList)
- ``SavedComponentRunsScreen``: DataTable browser of persisted component runs
- ``ComponentRunInspectorScreen``: tabbed Markdown inspector (0-7, Full Text, Prev/Next run)
- ``ToolInventoryScreen``: interactive catalog of all 13 deterministic Python tools
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import HorizontalScroll, Vertical
from textual.widgets import Button, DataTable, Markdown, Static

from atlas.ui.tui.inspector_formatters import (
    get_component_subviews,
    get_stage_guide,
    render_component_subview,
)
from atlas.ui.tui.screens.base import AtlasScreen, GradientScroll
from atlas.ui.tui.widgets import (
    ActionItem,
    ActionList,
    AtlasFooter,
    AtlasHeader,
    SessionStrip,
)


@dataclass(frozen=True)
class ComponentSpec:
    """Declarative metadata linking a component key to its artifact loaders and UI actions."""

    key: str
    title: str
    eyebrow: str
    subtitle: str
    list_dirs_path: tuple[str, str]
    load_bundle_path: tuple[str, str]
    cli_context_loader: str | None = None
    cli_run_method: str | None = None
    classic_screen: str = "phase3a"
    model_role: str | None = None
    help_category_id: str | None = None
    help_item_idx: int | None = None
    help_section_key: str | None = None
    show_latest_batch_jump: bool = False
    is_tools: bool = False


def _import_callable(module_name: str, attr_name: str) -> Callable[..., Any]:
    import importlib

    mod = importlib.import_module(module_name)
    return getattr(mod, attr_name)


COMPONENT_SPECS: dict[str, ComponentSpec] = {
    "semantic_extraction": ComponentSpec(
        key="semantic_extraction",
        title="Semantic Extraction",
        eyebrow="STAGE 01 · COGNITIVE",
        subtitle="Extract structural metadata and compressed semantic substrate from the partition.",
        list_dirs_path=("atlas.components.semantic_extraction.runtime_artifacts", "list_semantic_extraction_run_dirs"),
        load_bundle_path=("atlas.components.semantic_extraction.runtime_artifacts", "load_semantic_extraction_bundle"),
        cli_context_loader="_load_semantic_extraction_run_context",
        cli_run_method="_run_semantic_extraction_flow",
        classic_screen="semantic_extraction",
        model_role="semantic_extraction",
        help_category_id="components",
        help_item_idx=0,
    ),
    "investigation_analysis": ComponentSpec(
        key="investigation_analysis",
        title="Investigation Analysis",
        eyebrow="STAGE 02 · COGNITIVE",
        subtitle="Formulate competing, falsifiable hypotheses from the semantic substrate.",
        list_dirs_path=("atlas.components.investigation_analysis.runtime_artifacts", "list_investigation_analysis_run_dirs"),
        load_bundle_path=("atlas.components.investigation_analysis.runtime_artifacts", "load_investigation_analysis_bundle"),
        cli_context_loader="_load_investigation_analysis_run_context",
        cli_run_method="_run_investigation_analysis_flow",
        classic_screen="investigation_analysis",
        model_role="investigation_analysis",
        help_category_id="components",
        help_item_idx=1,
    ),
    "hypothesis_ranking": ComponentSpec(
        key="hypothesis_ranking",
        title="Hypothesis Ranking",
        eyebrow="STAGE 03 · COGNITIVE",
        subtitle="Prioritize candidate hypotheses by value of information (primary Critic steering lever).",
        list_dirs_path=("atlas.components.hypothesis_ranking.runtime_artifacts", "list_hypothesis_ranking_run_dirs"),
        load_bundle_path=("atlas.components.hypothesis_ranking.runtime_artifacts", "load_hypothesis_ranking_bundle"),
        cli_context_loader="_load_hypothesis_ranking_run_context",
        cli_run_method="_run_hypothesis_ranking_flow",
        classic_screen="hypothesis_ranking",
        model_role="hypothesis_ranking",
        help_category_id="components",
        help_item_idx=2,
    ),
    "planner": ComponentSpec(
        key="planner",
        title="Planner",
        eyebrow="STAGE 04 · COGNITIVE",
        subtitle="Build strategic verification plans, key checks, success criteria, and router constraints.",
        list_dirs_path=("atlas.components.planner.runtime_artifacts", "list_planner_run_dirs"),
        load_bundle_path=("atlas.components.planner.runtime_artifacts", "load_planner_bundle"),
        cli_context_loader="_load_planner_run_context",
        cli_run_method="_run_planner_flow",
        classic_screen="planner",
        model_role="planner",
        help_category_id="components",
        help_item_idx=3,
    ),
    "router": ComponentSpec(
        key="router",
        title="Router",
        eyebrow="STAGE 05 · EXECUTION",
        subtitle="Decompose strategic plans into bounded worker tasks with scoped action classes.",
        list_dirs_path=("atlas.components.router.runtime_artifacts", "list_router_run_dirs"),
        load_bundle_path=("atlas.components.router.runtime_artifacts", "load_router_bundle"),
        cli_context_loader="_load_router_run_context",
        cli_run_method="_run_router_flow",
        classic_screen="router",
        model_role="router",
        help_category_id="components",
        help_item_idx=4,
    ),
    "worker": ComponentSpec(
        key="worker",
        title="Worker Agent",
        eyebrow="STAGE 06 · EXECUTION",
        subtitle="Bounded ReAct agent executing deterministic Python tools against the raw CSV.",
        list_dirs_path=("atlas.components.worker.runtime_artifacts", "list_worker_run_dirs"),
        load_bundle_path=("atlas.components.worker.runtime_artifacts", "load_worker_bundle"),
        cli_context_loader="_load_worker_run_context",
        cli_run_method="_run_worker_flow",
        classic_screen="worker",
        model_role="worker",
        help_category_id="components",
        help_item_idx=5,
    ),
    "aggregation": ComponentSpec(
        key="aggregation",
        title="Aggregation",
        eyebrow="STAGE 07 · SYNTHESIS",
        subtitle="Synthesize worker outputs per hypothesis while preserving contradictions and open gaps.",
        list_dirs_path=("atlas.components.aggregation.runtime_artifacts", "list_aggregation_run_dirs"),
        load_bundle_path=("atlas.components.aggregation.runtime_artifacts", "load_aggregation_bundle"),
        cli_context_loader="_load_aggregation_run_context",
        cli_run_method="_run_aggregation_flow",
        classic_screen="aggregation",
        model_role="aggregation",
        help_category_id="components",
        help_item_idx=6,
        show_latest_batch_jump=True,
    ),
    "inter_hypothesis_aggregation": ComponentSpec(
        key="inter_hypothesis_aggregation",
        title="Inter-Hypothesis Aggregation",
        eyebrow="STAGE 07B · SYNTHESIS",
        subtitle="Round-level cross-hypothesis aggregation combining investigated leads with provenance.",
        list_dirs_path=("atlas.runtime.partition.inter_hypothesis_aggregation", "list_inter_hypothesis_run_dirs"),
        load_bundle_path=("atlas.runtime.partition.inter_hypothesis_aggregation", "load_inter_hypothesis_bundle"),
        cli_context_loader=None,
        cli_run_method=None,
        classic_screen="phase3a",
        model_role="aggregation",
        help_category_id="components",
        help_item_idx=6,
        show_latest_batch_jump=True,
    ),
    "state_manager": ComponentSpec(
        key="state_manager",
        title="State Manager",
        eyebrow="STAGE 08 · CANONICAL STATE",
        subtitle="Append-oriented updater committing evidence-referenced deltas to canonical batch state.",
        list_dirs_path=("atlas.components.state_manager.runtime_artifacts", "list_state_manager_run_dirs"),
        load_bundle_path=("atlas.components.state_manager.runtime_artifacts", "load_state_manager_bundle"),
        cli_context_loader="_load_state_manager_run_context",
        cli_run_method="_run_state_manager_flow",
        classic_screen="state_manager",
        model_role="state_manager",
        help_category_id="components",
        help_item_idx=7,
        show_latest_batch_jump=True,
    ),
    "critic": ComponentSpec(
        key="critic",
        title="Critic (LLM-as-a-Judge)",
        eyebrow="STAGE 09 · SUPERVISION",
        subtitle="5-axis rubric, Plan → Router → Execution audit, typed directives & final-round claim ledger.",
        list_dirs_path=("atlas.components.critic.runtime_artifacts", "list_critic_run_dirs"),
        load_bundle_path=("atlas.components.critic.runtime_artifacts", "load_critic_bundle"),
        cli_context_loader="_load_critic_run_context",
        cli_run_method="_run_critic_flow",
        classic_screen="critic",
        model_role="critic",
        help_category_id="components",
        help_item_idx=8,
        show_latest_batch_jump=True,
    ),
    "final_batch_report": ComponentSpec(
        key="final_batch_report",
        title="Final Partition Report",
        eyebrow="REPORT · PARTITION",
        subtitle="Generate and inspect traceable Markdown partition audit dossiers.",
        list_dirs_path=("atlas.components.reporting.runtime_artifacts", "list_final_batch_report_run_dirs"),
        load_bundle_path=("atlas.components.reporting.runtime_artifacts", "load_final_batch_report_bundle"),
        cli_context_loader=None,
        cli_run_method="_run_final_batch_report_flow",
        classic_screen="final_batch_report",
        model_role="final_batch_report",
        help_category_id="components",
        help_item_idx=9,
        show_latest_batch_jump=True,
    ),
    "partition_memory": ComponentSpec(
        key="partition_memory",
        title="Partition Memory Extractor",
        eyebrow="DATASET · MEMORY",
        subtitle="Compress a completed partition audit into structured cross-partition memory.",
        list_dirs_path=("atlas.components.partition_memory.runtime_artifacts", "list_partition_memory_run_dirs"),
        load_bundle_path=("atlas.components.partition_memory.runtime_artifacts", "load_partition_memory_bundle"),
        cli_context_loader=None,
        cli_run_method="_run_partition_memory_flow",
        classic_screen="phase3a",
        model_role="partition_memory",
        help_category_id="components",
        help_item_idx=10,
    ),
    "coverage_builder": ComponentSpec(
        key="coverage_builder",
        title="Coverage Builder",
        eyebrow="DATASET · COVERAGE",
        subtitle="Deterministic aggregator computing cross-partition flaw coverage.",
        list_dirs_path=("atlas.components.coverage_builder.runtime_artifacts", "list_coverage_builder_run_dirs"),
        load_bundle_path=("atlas.components.coverage_builder.runtime_artifacts", "load_coverage_builder_bundle"),
        cli_context_loader=None,
        cli_run_method="_run_coverage_builder_flow",
        classic_screen="phase3a",
        model_role=None,
        help_section_key="debugging_components",
    ),
    "dataset_merger": ComponentSpec(
        key="dataset_merger",
        title="Dataset Merger",
        eyebrow="DATASET · SYNTHESIS",
        subtitle="Synthesize unified multi-partition dataset reports from coverage and memories.",
        list_dirs_path=("atlas.components.reporting.runtime_artifacts", "list_merger_run_dirs"),
        load_bundle_path=("atlas.components.reporting.runtime_artifacts", "load_merger_bundle"),
        cli_context_loader=None,
        cli_run_method="_run_dataset_merger_flow",
        classic_screen="phase3a",
        model_role="dataset_merger",
        help_section_key="debugging_components",
    ),
    "tools": ComponentSpec(
        key="tools",
        title="Deterministic Tools (13)",
        eyebrow="TOOLS · MEASUREMENT",
        subtitle="Inspect the 13 registered analytical Python tools or browse saved tool executions.",
        list_dirs_path=("atlas.tools.runtime_artifacts", "list_tool_run_dirs"),
        load_bundle_path=("atlas.tools.runtime_artifacts", "load_tool_run_bundle"),
        cli_context_loader=None,
        cli_run_method="_run_tool_flow",
        classic_screen="tools",
        model_role=None,
        help_section_key="tools_overview",
        is_tools=True,
    ),
}


def list_component_runs(spec: ComponentSpec, *, limit: int | None = None) -> list[Path]:
    """Return persisted run directories for ``spec`` sorted newest-first."""
    try:
        fn = _import_callable(*spec.list_dirs_path)
        return list(fn(limit=limit) or [])
    except Exception:
        return []


def load_component_context(spec: ComponentSpec, run_dir: Path, cli: Any = None) -> Any:
    """Load a component run as a CLI RunContext when supported, else as a raw bundle dict."""
    if spec.cli_context_loader and cli is not None and hasattr(cli, spec.cli_context_loader):
        try:
            loader = getattr(cli, spec.cli_context_loader)
            return loader(run_dir)
        except Exception:
            pass
    fn = _import_callable(*spec.load_bundle_path)
    return fn(run_dir)


def _read_light_component_row(spec: ComponentSpec, run_dir: Path) -> tuple[str, str, str, str, str]:
    """Extract compact metadata row from component_run.json without loading full bundles."""
    comp_file = run_dir / "component_run.json"
    status = "—"
    scope = "—"
    model_or_tool = "—"
    detail = "—"
    if comp_file.is_file():
        try:
            cr = json.loads(comp_file.read_text(encoding="utf-8"))
            status = str(cr.get("status") or ("ok" if cr.get("validation_ok") else "—"))
            round_id = str(cr.get("round_id") or "").strip()
            hyp_id = str(cr.get("hypothesis_id") or "").strip()
            part = str(cr.get("partition_name") or cr.get("dataset_name") or "").strip()
            scope = " · ".join(p for p in (round_id, hyp_id or part) if p) or "—"
            if spec.is_tools:
                model_or_tool = str(cr.get("tool_name") or "—")
            elif spec.model_role is None:
                model_or_tool = "deterministic"
            else:
                model_or_tool = str(cr.get("model_name") or "—")
            if spec.key == "critic":
                mode = str(cr.get("mode") or "v2")
                verdict = str(cr.get("round_verdict") or cr.get("overall_audit_verdict") or "").strip()
                detail = f"{mode}:{verdict}" if verdict else mode
            else:
                ts = str(cr.get("created_at") or "").strip()
                detail = ts[:19].replace("T", " ") if ts else str(cr.get("schema_version") or "—")
        except Exception:
            status = "unreadable"
    return (run_dir.name, status, scope, model_or_tool, detail)


def _open_spec_help(screen: AtlasScreen, spec: ComponentSpec) -> None:
    if spec.help_category_id is not None:
        screen.atlas_app.open_help(
            category_id=spec.help_category_id,
            item_idx=spec.help_item_idx,
            origin_label=spec.title,
        )
    else:
        screen.atlas_app.open_help(
            section_key=spec.help_section_key or "debugging_components",
            origin_label=spec.title,
        )


class ComponentHubScreen(AtlasScreen):
    """Native per-component debugging hub replacing classic ``_<component>_menu`` flows."""

    ORIGIN_LABEL = "Component Hub"

    BINDINGS = [
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(self, component_key: str) -> None:
        super().__init__()
        self.spec = COMPONENT_SPECS[component_key]
        self.BREADCRUMB = f"Use ATLAS / Debugging / {self.spec.title}"
        self.ORIGIN_LABEL = self.spec.title
        self._runs: list[Path] = []

    def _refresh_runs(self) -> None:
        self._runs = list_component_runs(self.spec, limit=60)

    def _metrics(self) -> list[tuple[str, str]]:
        snap = self.atlas_app.bridge.get_snapshot()
        cli = self.atlas_app.bridge.cli
        if self.spec.model_role and hasattr(cli, "_resolve_phase3a_model_name"):
            model_val = str(cli._resolve_phase3a_model_name(self.spec.model_role))
        elif self.spec.model_role is None:
            model_val = "deterministic"
        else:
            model_val = snap.default_model
        latest = self._runs[0].name if self._runs else "none"
        return [
            ("Partition", snap.dataset_label),
            ("Engine / Model", model_val),
            ("Saved Runs", str(len(self._runs))),
            ("Latest Run", latest),
        ]

    def _menu_items(self) -> list[ActionItem | None]:
        items: list[ActionItem | None] = []
        if self._runs:
            items.append(
                ActionItem(
                    "inspect_latest",
                    "L",
                    f"Inspect Latest {self.spec.title} Run",
                    f"Open {self._runs[0].name} in the native tabbed inspector (zero LLM cost).",
                    badge="Ready",
                    tag="READ-ONLY",
                )
            )
        else:
            items.append(
                ActionItem(
                    "inspect_latest",
                    "L",
                    f"Inspect Latest {self.spec.title} Run",
                    "No saved runs yet — run this component or a partition audit first.",
                    tag="EMPTY",
                )
            )
        items.append(
            ActionItem(
                "browse_saved",
                "V",
                f"Browse Saved Runs ({len(self._runs)})",
                "Open a searchable table of all persisted runs on disk.",
                tag="READ-ONLY",
            )
        )
        if self.spec.is_tools:
            items.append(None)
            items.append(
                ActionItem(
                    "tool_inventory",
                    "I",
                    "Tool Inventory (13 Deterministic Tools)",
                    "Inspect enabled/disabled status, epistemic roles, scopes, and contracts.",
                    tag="CATALOG",
                )
            )
        if self.spec.cli_run_method:
            items.append(None)
            items.append(
                ActionItem(
                    "run_isolated",
                    "R",
                    f"Run Isolated {self.spec.title}",
                    "Launch the interactive single-component runner (pick upstream artifacts & execute).",
                    tag="RUN",
                )
            )
        if self.spec.show_latest_batch_jump:
            items.append(None)
            items.append(
                ActionItem(
                    "latest_batch",
                    "Y",
                    "Inspect Latest Partition Audit",
                    "Jump into the full Run Inspector tree for the most recent partition audit.",
                    tag="AUDIT",
                )
            )
        if self.spec.model_role is not None:
            items.append(
                ActionItem(
                    "config",
                    "C",
                    "Configure Model & Session",
                    "Adjust the active model override, dataset partition, or execution settings.",
                    tag="CONFIG",
                )
            )
        items.append(None)
        items.append(
            ActionItem(
                "help",
                "H",
                f"{self.spec.title} Guide & Documentation",
                "Read what this stage does, its inputs/outputs, and how to debug it.",
                tag="DOCS",
            )
        )
        return items

    def compose(self) -> ComposeResult:
        self._refresh_runs()
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="comp-hub-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="page-heading domain-debug"):
                    yield Static(self.spec.eyebrow, classes="page-eyebrow")
                    yield Static(self.spec.title, classes="page-title")
                    yield Static(self.spec.subtitle, classes="page-subtitle")
                yield SessionStrip(self._metrics(), id="comp-hub-metrics")
                yield Static("ACTIONS", classes="eyebrow")
                yield ActionList(self._menu_items(), id="comp-hub-menu", classes="domain-debug")
        yield AtlasFooter([
            ("↑↓", "Navigate"),
            ("↵", "Open"),
            ("M", "Classic UI"),
            ("H", "Help"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def refresh_view(self) -> None:
        super().refresh_view()
        self._refresh_runs()
        try:
            self.query_one("#comp-hub-metrics", SessionStrip).update_metrics(self._metrics())
            self.query_one("#comp-hub-menu", ActionList).rebuild(self._menu_items())
        except Exception:
            pass

    def action_open_help(self) -> None:
        _open_spec_help(self, self.spec)

    def handle_action(self, action_id: str) -> None:
        if action_id == "inspect_latest":
            self._refresh_runs()
            if self._runs:
                self.atlas_app.open_component_inspector(self.spec.key, self._runs[0])
            else:
                self.notify(f"No saved {self.spec.title} runs found yet.", severity="warning")
        elif action_id == "browse_saved":
            self.atlas_app.open_saved_component_runs(self.spec.key)
        elif action_id == "tool_inventory":
            self.atlas_app.open_tool_inventory()
        elif action_id == "run_isolated":
            method_name = self.spec.cli_run_method
            if not method_name or not hasattr(self.atlas_app.bridge.cli, method_name):
                self.notify(f"Isolated runner for '{self.spec.title}' is unavailable.", severity="warning")
                return
            before_latest = self._runs[0].name if self._runs else None
            self.atlas_app.run_in_classic_terminal(method_name)
            self.refresh_view()
            after_latest = self._runs[0].name if self._runs else None
            if after_latest and after_latest != before_latest:
                self.notify(f"Saved {after_latest} — press L to inspect natively.", severity="information")
        elif action_id == "latest_batch":
            from atlas.runtime.partition.runtime_artifacts import list_phase3a_runtime_run_dirs

            runs = list_phase3a_runtime_run_dirs(limit=1)
            if runs:
                self.atlas_app.open_run_inspector(runs[0], initial_view="overview")
            else:
                self.notify("No saved partition audits found yet.", severity="warning")
        elif action_id == "config":
            self.atlas_app.open_session_config()
        elif action_id == "help":
            _open_spec_help(self, self.spec)


class SavedComponentRunsScreen(AtlasScreen):
    """DataTable browser of persisted runs for a single component."""

    BINDINGS = [
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(self, component_key: str, *, limit: int = 60) -> None:
        super().__init__()
        self.spec = COMPONENT_SPECS[component_key]
        self._limit = limit
        self._run_dirs: list[Path] = []
        self.BREADCRUMB = f"Debugging / {self.spec.title} / Saved Runs"
        self.ORIGIN_LABEL = f"{self.spec.title} Runs"

    def compose(self) -> ComposeResult:
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="comp-runs-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="page-heading domain-safe"):
                    yield Static(f"{self.spec.eyebrow} · HISTORY", classes="page-eyebrow")
                    yield Static(f"Saved {self.spec.title} Runs", classes="page-title")
                    yield Static(
                        "Read-only inspection of persisted component artifacts (zero LLM cost). Press Enter to open.",
                        classes="page-subtitle",
                    )
                yield DataTable(id="comp-runs-table", zebra_stripes=True, cursor_type="row")
                yield Static("", id="comp-runs-empty", classes="status-pill")
        yield AtlasFooter([
            ("↑↓", "Select"),
            ("↵", "Inspect"),
            ("H", "Help"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def on_mount(self) -> None:
        self._load_table()
        super().on_mount()

    def _load_table(self) -> None:
        table = self.query_one("#comp-runs-table", DataTable)
        empty = self.query_one("#comp-runs-empty", Static)
        table.clear(columns=True)
        col4 = "Tool" if self.spec.is_tools else "Model"
        col5 = "Mode / Verdict" if self.spec.key == "critic" else "Created"
        table.add_columns("Run Directory", "Status", "Round / Scope", col4, col5)
        self._run_dirs = list_component_runs(self.spec, limit=self._limit)
        if not self._run_dirs:
            table.display = False
            empty.display = True
            empty.update(f"○ No saved {self.spec.title} runs found.")
            return
        table.display = True
        empty.display = False
        for run_dir in self._run_dirs:
            table.add_row(*_read_light_component_row(self.spec, run_dir))

    def _focus_primary(self) -> None:
        table = self.query_one("#comp-runs-table", DataTable)
        if table.display and table.row_count > 0:
            table.focus(scroll_visible=False)
            self._reset_scroll_to_top()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        idx = event.cursor_row
        if 0 <= idx < len(self._run_dirs):
            self.atlas_app.open_component_inspector(self.spec.key, self._run_dirs[idx])

    def action_open_help(self) -> None:
        _open_spec_help(self, self.spec)


class ComponentRunInspectorScreen(AtlasScreen):
    """Tabbed Markdown inspector for one standalone saved component run."""

    BINDINGS = [
        Binding("0", "subview('0')", "Summary", show=False),
        Binding("1", "subview('1')", "Inputs/Report", show=False),
        Binding("2", "subview('2')", "Output/Steps", show=False),
        Binding("3", "subview('3')", "Validation", show=False),
        Binding("4", "subview('4')", "Prompt", show=False),
        Binding("5", "subview('5')", "Technical", show=False),
        Binding("6", "subview('6')", "Trace", show=False),
        Binding("7", "subview('7')", "Worker Tech", show=False),
        Binding("f", "toggle_full_text", "Full Text", show=False),
        Binding("p,[", "step_run(1)", "Older", show=False),
        Binding("n,]", "step_run(-1)", "Newer", show=False),
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(self, component_key: str, run_dir: Path, *, initial_subview: str = "0") -> None:
        super().__init__()
        self.spec = COMPONENT_SPECS[component_key]
        self._run_dir = Path(run_dir)
        self._active_subview = initial_subview
        self._full_text = False
        self._ctx: Any = None
        self._load_error: str | None = None
        self._siblings: list[Path] = []
        self.BREADCRUMB = f"Debugging / {self.spec.title} / {self._run_dir.name}"
        self.ORIGIN_LABEL = f"{self.spec.title} Inspector"

    def compose(self) -> ComposeResult:
        yield AtlasHeader(f"{self.spec.title} · {self._run_dir.name}", id="comp-insp-header")
        with GradientScroll(classes="page-scroll", id="comp-insp-scroll"):
            with Vertical(classes="reading-column wide"):
                what, check = get_stage_guide(self.spec.key)
                yield Static(f"ℹ {what}  ·  Check: {check}", classes="status-pill domain-debug", id="comp-insp-guide")
                yield HorizontalScroll(classes="subview-bar", id="comp-insp-subview-bar")
                with Vertical(classes="reading-card domain-safe", id="comp-insp-card"):
                    yield Markdown("", id="comp-insp-md")
        yield AtlasFooter([
            ("0-5", "Tab" if self.spec.key != "worker" else "0-7 Tab"),
            ("F", "Full Text"),
            ("P/N", "Older/Newer"),
            ("H", "Help"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def on_mount(self) -> None:
        self._siblings = list_component_runs(self.spec, limit=60)
        self._mount_subview_buttons()
        self._load_and_render()
        super().on_mount()

    def _mount_subview_buttons(self) -> None:
        bar = self.query_one("#comp-insp-subview-bar", HorizontalScroll)
        bar.remove_children()
        for key, label in get_component_subviews(self.spec.key):
            cls = "primary-pill" if key == self._active_subview else ""
            bar.mount(Button(f"[{key}] {label}", name=key, classes=cls))

    def _sync_button_states(self) -> None:
        bar = self.query_one("#comp-insp-subview-bar", HorizontalScroll)
        for btn in bar.query(Button):
            btn.set_class(btn.name == self._active_subview, "primary-pill")

    def _load_and_render(self) -> None:
        self._load_error = None
        try:
            self._ctx = load_component_context(self.spec, self._run_dir, cli=self.atlas_app.bridge.cli)
        except Exception as exc:  # noqa: BLE001
            self._ctx = None
            self._load_error = str(exc)
        self._render_markdown()

    def _render_markdown(self) -> None:
        md_widget = self.query_one("#comp-insp-md", Markdown)
        if self._load_error:
            md_widget.update(
                f"# Failed to Load {self.spec.title} Run\n\n`{self._run_dir}`\n\n```text\n{self._load_error}\n```"
            )
            return
        title = f"{self.spec.title} (`{self._run_dir.name}`)"
        rendered = render_component_subview(
            self.spec.key,
            title,
            self._ctx,
            self._active_subview,
            full_text=self._full_text,
            cli=self.atlas_app.bridge.cli,
        )
        md_widget.update(rendered)
        self._reset_scroll_to_top()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.name is not None:
            self.action_subview(str(event.button.name))

    def action_subview(self, key: str) -> None:
        valid_keys = {k for k, _ in get_component_subviews(self.spec.key)}
        if key not in valid_keys:
            return
        self._active_subview = key
        self._sync_button_states()
        self._render_markdown()

    def action_toggle_full_text(self) -> None:
        self._full_text = not self._full_text
        self.notify("Full untruncated text: ON" if self._full_text else "Full untruncated text: OFF")
        self._render_markdown()

    def action_step_run(self, delta: int) -> None:
        """Jump to an older (+1) or newer (-1) saved run directory."""
        if not self._siblings:
            self._siblings = list_component_runs(self.spec, limit=60)
        names = [p.name for p in self._siblings]
        if self._run_dir.name not in names:
            return
        idx = names.index(self._run_dir.name) + int(delta)
        if not (0 <= idx < len(self._siblings)):
            self.notify("Reached the end of saved runs." if delta > 0 else "Already on the newest run.")
            return
        self._run_dir = self._siblings[idx]
        self.BREADCRUMB = f"Debugging / {self.spec.title} / {self._run_dir.name}"
        try:
            header = self.query_one("#comp-insp-header", AtlasHeader)
            header._breadcrumb = f"{self.spec.title} · {self._run_dir.name}"
            header.query_one("#header-left", Static).update(header._build_left())
        except Exception:
            pass
        self._load_and_render()

    def action_open_help(self) -> None:
        _open_spec_help(self, self.spec)


class ToolInventoryScreen(AtlasScreen):
    """Native catalog of all registered deterministic analytical Python tools."""

    BREADCRUMB = "Debugging / Deterministic Tools / Inventory"
    ORIGIN_LABEL = "Tool Inventory"

    BINDINGS = [
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._records: list[tuple[str, bool, dict[str, Any]]] = []

    def compose(self) -> ComposeResult:
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="tool-inv-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="page-heading domain-debug"):
                    yield Static("TOOLS · REGISTRY", classes="page-eyebrow")
                    yield Static("Deterministic Analytical Tools", classes="page-title")
                    yield Static(
                        "All registered Python tools in atlas/tools/registry.py. Highlight a row to read its contract.",
                        classes="page-subtitle",
                    )
                yield DataTable(id="tool-inv-table", zebra_stripes=True, cursor_type="row")
                with Vertical(classes="reading-card domain-safe", id="tool-inv-card"):
                    yield Markdown("", id="tool-inv-md")
        yield AtlasFooter([
            ("↑↓", "Select Tool"),
            ("H", "Help"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def on_mount(self) -> None:
        from atlas.tools.registry import get_tool_capability_records, is_tool_enabled

        all_recs = get_tool_capability_records(include_disabled=True)
        self._records = [
            (name, bool(is_tool_enabled(name)), dict(rec or {}))
            for name, rec in sorted(all_recs.items())
        ]
        table = self.query_one("#tool-inv-table", DataTable)
        table.clear(columns=True)
        table.add_columns("Tool Name", "Status", "Epistemic Role", "Scopes", "Required Inputs")
        for name, enabled, rec in self._records:
            table.add_row(
                name,
                "enabled" if enabled else "DISABLED",
                str(rec.get("epistemic_role") or "—"),
                ", ".join(rec.get("supported_scopes") or []) or "—",
                ", ".join(rec.get("required_inputs") or []) or "none",
            )
        if self._records:
            self._render_detail(0)
        super().on_mount()

    def _render_detail(self, idx: int) -> None:
        if not (0 <= idx < len(self._records)):
            return
        name, enabled, rec = self._records[idx]
        status_badge = "enabled" if enabled else "**DISABLED** (env flag)"
        md = "\n".join([
            f"## `{name}` — {status_badge}",
            "",
            f"- **Epistemic Role:** `{rec.get('epistemic_role', '—')}`",
            f"- **Supported Scopes:** `{', '.join(rec.get('supported_scopes') or []) or '—'}`",
            f"- **Required Inputs:** `{', '.join(rec.get('required_inputs') or []) or 'none'}`",
            f"- **Result Shape:** `{rec.get('result_shape', '—')}`",
            "",
            f"**Notes:** {rec.get('boundedness_notes', '—')}",
        ])
        self.query_one("#tool-inv-md", Markdown).update(md)

    def _focus_primary(self) -> None:
        table = self.query_one("#tool-inv-table", DataTable)
        if table.row_count > 0:
            table.focus(scroll_visible=False)
            self._reset_scroll_to_top()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        self._render_detail(event.cursor_row)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self._render_detail(event.cursor_row)

    def action_open_help(self) -> None:
        self.atlas_app.open_help(section_key="tools_overview", origin_label="Tool Inventory")
