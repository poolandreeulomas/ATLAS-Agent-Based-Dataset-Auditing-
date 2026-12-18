"""Operational console screens — Bento session strip + clean neutral ActionLists."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import Static

from atlas.ui.tui.screens.base import AtlasScreen, GradientScroll
from atlas.ui.tui.widgets import (
    ActionItem,
    ActionList,
    AtlasFooter,
    AtlasHeader,
    SessionStrip,
)


def _compact_model_label(snap) -> str:
    if (
        snap.planning_model == snap.default_model
        and snap.worker_model == snap.default_model
        and snap.synthesis_model == snap.default_model
    ):
        return f"{snap.default_model} (all)"
    return f"{snap.default_model} (custom roles)"


class MainConsoleScreen(AtlasScreen):
    """Use ATLAS main console separating running from debugging."""

    BREADCRUMB = "Use ATLAS"
    HELP_SECTION_KEY = "use_atlas"
    ORIGIN_LABEL = "Use ATLAS"

    BINDINGS = [
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def _metrics(self) -> list[tuple[str, str]]:
        snap = self.atlas_app.bridge.get_snapshot()
        return [
            ("Partition", snap.dataset_label),
            ("Model", _compact_model_label(snap)),
            ("Max Steps", str(snap.max_steps)),
            ("Live Trace", "on" if snap.trace_enabled else "off"),
        ]

    def _menu_items(self) -> list[ActionItem | None]:
        return [
            ActionItem(
                "analyze",
                "1",
                "Analyze Dataset",
                "Run a partition or full dataset audit, or inspect saved audit reports.",
                badge="Recommended",
                tag="RUN",
            ),
            None,
            ActionItem(
                "debug",
                "2",
                "Debugging Components",
                "Run or inspect isolated pipeline stages and deterministic tools.",
                tag="DEBUG",
            ),
            None,
            ActionItem(
                "session",
                "3",
                "Session Configuration",
                "Select dataset/partition, LLM models, and execution parameters.",
                tag="CONFIG",
            ),
        ]

    def compose(self) -> ComposeResult:
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="main-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="page-heading domain-run"):
                    yield Static("MAIN CONSOLE", classes="page-eyebrow")
                    yield Static("Use ATLAS", classes="page-title")
                    yield Static(
                        "Central workspace separating dataset auditing from isolated stage debugging.",
                        classes="page-subtitle",
                    )
                yield SessionStrip(self._metrics(), id="main-metrics")
                yield Static("WORKSPACE", classes="eyebrow")
                yield ActionList(self._menu_items(), id="main-menu", classes="domain-run")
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
        try:
            self.query_one("#main-metrics", SessionStrip).update_metrics(self._metrics())
            self.query_one("#main-menu", ActionList).rebuild(self._menu_items())
        except Exception:
            pass

    def handle_action(self, action_id: str) -> None:
        if action_id == "analyze":
            self.atlas_app.push_screen("phase3a_runtime")
        elif action_id == "debug":
            self.atlas_app.push_screen("phase3a")
        elif action_id == "session":
            self.atlas_app.open_session_config()


class AnalyzeDatasetScreen(AtlasScreen):
    """Analyze Dataset screen: Run Partition, Run Full Dataset, and read-only review."""

    BREADCRUMB = "Use ATLAS / Analyze Dataset"
    HELP_SECTION_KEY = "analyze_dataset"
    ORIGIN_LABEL = "Analyze Dataset"

    BINDINGS = [
        Binding("c", "open_config", "Config", show=False),
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def _metrics(self) -> list[tuple[str, str]]:
        snap = self.atlas_app.bridge.get_snapshot()
        return [
            ("Partition", snap.dataset_label),
            ("Models", _compact_model_label(snap)),
            ("Latest Run", snap.latest_run_name or "none"),
        ]

    def _menu_items(self) -> list[ActionItem | None]:
        return [
            ActionItem(
                "run_partition",
                "1",
                "Run Partition",
                "Full Partition Audit, Full Round, Cognitive Chain, or Workers only.",
                tag="RUN",
            ),
            None,
            ActionItem(
                "run_full_dataset",
                "2",
                "Full Dataset Audits",
                "Run grouped datasets (CICIDS2017, UNSW-NB15), auto-batch large files, or inspect global reports.",
                tag="RUN",
            ),
            None,
            ActionItem(
                "review_latest",
                "L",
                "Review Latest Partition Audit",
                "Read-only inspection of the most recent saved audit (zero LLM cost).",
                tag="READ-ONLY",
            ),
            None,
            ActionItem(
                "view_saved",
                "V",
                "View Saved Partition Audits",
                "Browse historical partition audits, hypotheses, traces & reports.",
                tag="READ-ONLY",
            ),
            None,
            ActionItem(
                "review_latest_dataset",
                "D",
                "Review Latest Dataset Audit",
                "Open the most recent full dataset report, coverage & partition drill-down.",
                tag="READ-ONLY",
            ),
            None,
            ActionItem(
                "view_saved_datasets",
                "G",
                "View Saved Dataset Audits",
                "Browse historical multi-partition dataset audits in runs/dataset_audits/.",
                tag="READ-ONLY",
            ),
        ]

    def compose(self) -> ComposeResult:
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="analyze-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="page-heading domain-run"):
                    yield Static("AUDITING & REVIEW", classes="page-eyebrow")
                    yield Static("Analyze Dataset", classes="page-title")
                    yield Static(
                        "Execute partition or dataset-level audits and inspect persisted reports safely.",
                        classes="page-subtitle",
                    )
                yield SessionStrip(self._metrics(), id="analyze-metrics")
                yield Static("ACTIONS", classes="eyebrow")
                yield ActionList(self._menu_items(), id="analyze-menu")
        yield AtlasFooter([
            ("↑↓", "Navigate"),
            ("↵", "Open"),
            ("C", "Config"),
            ("H", "Help"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def refresh_view(self) -> None:
        super().refresh_view()
        try:
            self.query_one("#analyze-metrics", SessionStrip).update_metrics(self._metrics())
            self.query_one("#analyze-menu", ActionList).rebuild(self._menu_items())
        except Exception:
            pass

    def action_open_config(self) -> None:
        self.atlas_app.open_session_config()

    def handle_action(self, action_id: str) -> None:
        if action_id == "run_partition":
            self.atlas_app.push_screen("run_partition")
        elif action_id == "run_full_dataset":
            self.atlas_app.open_dataset_hub()
        elif action_id == "review_latest":
            from pathlib import Path
            from atlas.runtime.partition.runtime_artifacts import list_phase3a_runtime_run_dirs

            last_ctx = getattr(self.atlas_app.bridge.cli, "_last_phase3a_runtime_run", None)
            last_comp = str(getattr(last_ctx, "artifact_paths", {}).get("component_run_path", "") or "").strip() if last_ctx else ""
            if last_comp and Path(last_comp).parent.is_dir():
                self.atlas_app.open_run_inspector(Path(last_comp).parent, initial_view="overview")
                return
            runs = list_phase3a_runtime_run_dirs(limit=1)
            if runs:
                self.atlas_app.open_run_inspector(runs[0], initial_view="overview")
            else:
                self.notify("No saved partition audits found yet.", severity="warning")
        elif action_id == "view_saved":
            self.atlas_app.open_saved_runs()
        elif action_id == "review_latest_dataset":
            from atlas.runtime.dataset.runtime_artifacts import list_dataset_run_dirs

            runs = list_dataset_run_dirs(limit=1)
            if runs:
                self.atlas_app.open_dataset_inspector(runs[0])
            else:
                self.notify("No saved dataset audits found yet.", severity="warning")
        elif action_id == "view_saved_datasets":
            self.atlas_app.open_saved_dataset_runs()


class RunPartitionScreen(AtlasScreen):
    """Execution mode picker for the active CSV partition."""

    BREADCRUMB = "Use ATLAS / Analyze Dataset / Run Partition"
    HELP_SECTION_KEY = "run_partition"
    ORIGIN_LABEL = "Run Partition"

    BINDINGS = [
        Binding("c", "open_config", "Config", show=False),
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def _metrics(self) -> list[tuple[str, str]]:
        snap = self.atlas_app.bridge.get_snapshot()
        return [
            ("Target Partition", snap.dataset_label),
            ("Models", _compact_model_label(snap)),
        ]

    def _menu_items(self) -> list[ActionItem | None]:
        return [
            ActionItem(
                "full_batch",
                "1",
                "Run Full Partition Audit",
                "Multi-round iterative audit + Critic + Final Partition Report.",
                badge="Recommended",
            ),
            None,
            ActionItem(
                "full_round",
                "2",
                "Run Full Round",
                "Single end-to-end investigation round + Round Report (fast test).",
            ),
            None,
            ActionItem(
                "cognitive_only",
                "3",
                "Run Only Cognitive Chain",
                "Substrate, hypotheses, ranking & plan (no worker tool calls).",
            ),
            None,
            ActionItem(
                "cognitive_workers",
                "4",
                "Run Workers (Execution Only)",
                "Execute router, ReAct workers, tools, aggregation, state & critic.",
            ),
        ]

    def compose(self) -> ComposeResult:
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="run-partition-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="page-heading domain-run"):
                    yield Static("EXECUTION DEPTH", classes="page-eyebrow")
                    yield Static("Run Partition", classes="page-title")
                    yield Static(
                        "Choose how deeply to execute the active CSV partition.",
                        classes="page-subtitle",
                    )
                yield SessionStrip(self._metrics(), id="rp-metrics")
                yield Static("EXECUTION MODES", classes="eyebrow")
                yield ActionList(self._menu_items(), id="run-partition-menu")
        yield AtlasFooter([
            ("↑↓", "Navigate"),
            ("↵", "Run"),
            ("C", "Config"),
            ("H", "Help"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def refresh_view(self) -> None:
        super().refresh_view()
        try:
            self.query_one("#rp-metrics", SessionStrip).update_metrics(self._metrics())
            self.query_one("#run-partition-menu", ActionList).rebuild(self._menu_items())
        except Exception:
            pass

    def action_open_config(self) -> None:
        self.atlas_app.open_session_config()

    def handle_action(self, action_id: str) -> None:
        if action_id in {"full_batch", "full_round", "cognitive_only", "cognitive_workers"}:
            self.atlas_app.open_live_run(action_id)


class DebuggingComponentsScreen(AtlasScreen):
    """Isolated pipeline stages, tools, and dataset infrastructure with aligned stage tags."""

    BREADCRUMB = "Use ATLAS / Debugging Components"
    HELP_SECTION_KEY = "debugging_components"
    ORIGIN_LABEL = "Debugging Components"

    BINDINGS = [
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    _METHOD_MAP = {
        "semantic_extraction": "_semantic_extraction_menu",
        "investigation_analysis": "_investigation_analysis_menu",
        "hypothesis_ranking": "_hypothesis_ranking_menu",
        "planner": "_planner_menu",
        "router": "_router_menu",
        "worker": "_worker_menu",
        "aggregation": "_aggregation_menu",
        "state_manager": "_state_manager_menu",
        "critic": "_critic_menu",
        "tools": "_tools_menu",
        "final_batch_report": "_final_batch_report_menu",
        "partition_memory": "_partition_memory_menu",
        "coverage_builder": "_coverage_builder_menu",
        "dataset_merger": "_dataset_merger_menu",
        "dataset_runtime": "_dataset_runtime_menu",
    }

    def _menu_items(self) -> list[ActionItem | None]:
        return [
            ActionItem("semantic_extraction", "1", "Semantic Extraction", "Extract metadata & semantic substrate.", tag="STAGE 01"),
            ActionItem("investigation_analysis", "2", "Investigation Analysis", "Formulate competing hypotheses.", tag="STAGE 02"),
            ActionItem("hypothesis_ranking", "3", "Hypothesis Ranking", "Prioritize leads by value of information.", tag="STAGE 03"),
            None,
            ActionItem("planner", "4", "Planner", "Build strategic investigation plans & router constraints.", tag="STAGE 04"),
            ActionItem("router", "5", "Router", "Decompose plans into bounded worker tasks.", tag="STAGE 05"),
            ActionItem("worker", "6", "Worker Agent", "ReAct exploration with deterministic tools.", tag="STAGE 06"),
            None,
            ActionItem("aggregation", "7", "Aggregation", "Synthesize findings preserving contradictions.", tag="SYNTHESIS"),
            ActionItem("inter_hypothesis_aggregation", "I", "Inter-Hypothesis Aggregation", "Round-level cross-hypothesis aggregation & provenance.", tag="SYNTHESIS"),
            ActionItem("state_manager", "8", "State Manager", "Append-oriented canonical memory.", tag="STATE"),
            ActionItem("critic", "9", "Critic", "LLM-as-a-judge: rubric, routing, directives & final audit.", tag="CRITIC"),
            ActionItem("final_batch_report", "13", "Final Partition Report", "Generate traceable partition report.", tag="REPORT"),
            None,
            ActionItem("partition_memory", "14", "Partition Memory Extractor", "Extract structured partition memory.", tag="DATASET"),
            ActionItem("coverage_builder", "15", "Coverage Builder", "Compute cross-partition flaw coverage.", tag="DATASET"),
            ActionItem("dataset_merger", "16", "Dataset Merger", "Synthesize unified dataset report.", tag="DATASET"),
            ActionItem("dataset_runtime", "17", "Full Dataset Runtime", "Orchestrate audits across all partitions.", tag="DATASET"),
            None,
            ActionItem("tools", "11", "Deterministic Tools (13)", "Inspect tool registry or saved analytical runs.", tag="TOOLS"),
            ActionItem("analyze", "12", "Analyze Dataset", "Jump to partition runtime menu.", tag="RUNTIME"),
        ]

    def compose(self) -> ComposeResult:
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="debug-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="page-heading domain-debug"):
                    yield Static("DIAGNOSTICS & OBSERVABILITY", classes="page-eyebrow")
                    yield Static("Debugging Components", classes="page-title")
                    yield Static(
                        "Isolate, run, and inspect individual pipeline stages and deterministic tools.",
                        classes="page-subtitle",
                    )
                yield ActionList(self._menu_items(), id="debug-menu", classes="compact domain-debug")
        yield AtlasFooter([
            ("↑↓", "Scroll & Select"),
            ("↵", "Open"),
            ("H", "Help"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def refresh_view(self) -> None:
        super().refresh_view()
        try:
            self.query_one("#debug-menu", ActionList).rebuild(self._menu_items())
        except Exception:
            pass

    def handle_action(self, action_id: str) -> None:
        from atlas.ui.tui.screens.components import COMPONENT_SPECS

        if action_id == "analyze":
            self.atlas_app.push_screen("phase3a_runtime")
        elif action_id == "dataset_runtime":
            self.atlas_app.open_dataset_hub()
        elif action_id in COMPONENT_SPECS:
            self.atlas_app.open_component_hub(action_id)
        elif action_id in self._METHOD_MAP:
            method_name = self._METHOD_MAP[action_id]
            if hasattr(self.atlas_app.bridge.cli, method_name):
                self.atlas_app.run_in_classic_terminal(method_name)
                self.refresh_view()
            else:
                self.notify(f"Classic menu '{action_id}' is not registered.", severity="warning")
