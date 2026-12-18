"""Main Textual application shell for ATLAS — 5-tier semantic surface & attention system."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from textual.app import App
from textual.binding import Binding
from textual.screen import ModalScreen
from textual.theme import Theme

from atlas.ui.tui.bridge import AtlasCliBridge
from atlas.ui.rendering.welcome import set_display_theme

if TYPE_CHECKING:
    from atlas.ui.cli import NidsAgentCli


# 5-tier semantic surface ladder so every box communicates its attention priority:
#   Tier 0: background (calm grounded canvas)
#   Tier 1: recessed-bg (passive telemetry: SessionStrip, status pills, quotes)
#   Tier 2: heading-bg / hero-bg (deep editorial dark anchor for maximum title authority)
#   Tier 3: card-bg (primary interactive focus: luminous elevated ActionList / DataTable)
#   Tier 4: domain accents (amber=run/brand, emerald=read-only/safe, indigo=paper/docs, sky=debug, copper=config)
ATLAS_DAY_THEME = Theme(
    name="atlas-day",
    primary="#7C3A12",
    secondary="#5C280B",
    accent="#4A1E07",
    foreground="#09090B",
    background="#E0D6C5",
    surface="#EFE6D8",
    panel="#D5C8B4",
    boost="#E8D4B8",
    warning="#7C3A12",
    error="#B91C1C",
    success="#15803D",
    dark=False,
    variables={
        "text": "#09090B",
        "text-muted": "#3E342C",
        "text-dim": "#6B5B4D",
        "border-outline": "#7E6752",
        "border-outline-soft": "#9C8873",
        "border-subtle": "#B5A38F",
        "border-rim": "#8A715B",
        "border-shadow": "#574332",
        "border-focus": "#5C280B",
        "card-bg": "#FAF6EF",
        "recessed-bg": "#E8DFD0",
        "recessed-border": "#9C8873",
        "hero-bg": "#1A1512",
        "hero-border": "#6E4B32",
        "heading-bg": "#211B16",
        "heading-fg": "#FAFAF9",
        "heading-sub": "#D6D3D1",
        "chrome-bg": "#181410",
        "chrome-border": "#5C4330",
        "sidebar-bg": "#D9CEBC",
        "sidebar-paper-bg": "#DCE3EF",
        "sidebar-safe-bg": "#D8E8DF",
        "keycap-bg": "#DDD0BC",
        "keycap-fg": "#382214",
        "row-active-bg": "#E9D6B8",
        "row-hover-bg": "#F2E6D2",
        "pill-primary-fg": "#FFFFFF",
        "domain-run": "#8C3D10",
        "domain-safe": "#166534",
        "domain-paper": "#3730A3",
        "domain-debug": "#075985",
        "domain-config": "#7C2D12",
    },
)

ATLAS_NIGHT_THEME = Theme(
    name="atlas-night",
    primary="#FBBF24",
    secondary="#FDE047",
    accent="#FEF08A",
    foreground="#FFFFFF",
    background="#0C0D12",
    surface="#2E2C28",
    panel="#38342E",
    boost="#463419",
    warning="#FBBF24",
    error="#F87171",
    success="#4ADE80",
    dark=True,
    variables={
        "text": "#FFFFFF",
        "text-muted": "#F0F0F2",
        "text-dim": "#B8B8C2",
        "border-outline": "#575046",
        "border-outline-soft": "#3D4352",
        "border-subtle": "#454039",
        "border-rim": "#6E6354",
        "border-shadow": "#040406",
        "border-focus": "#FBBF24",
        "card-bg": "#242320",
        "recessed-bg": "#141821",
        "recessed-border": "#3A4254",
        "hero-bg": "#151822",
        "hero-border": "#5E4B32",
        "heading-bg": "#161A26",
        "heading-fg": "#FFFFFF",
        "heading-sub": "#F0F0F2",
        "chrome-bg": "#0F1118",
        "chrome-border": "#3A3630",
        "sidebar-bg": "#141720",
        "sidebar-paper-bg": "#151B2E",
        "sidebar-safe-bg": "#11211A",
        "keycap-bg": "#36343C",
        "keycap-fg": "#FFFFFF",
        "row-active-bg": "#473417",
        "row-hover-bg": "#362C1E",
        "pill-primary-fg": "#09090B",
        "domain-run": "#FBBF24",
        "domain-safe": "#34D399",
        "domain-paper": "#818CF8",
        "domain-debug": "#38BDF8",
        "domain-config": "#FB923C",
    },
)


class AtlasTuiApp(App["str | None"]):
    """Modern reactive terminal interface for ATLAS."""

    TITLE = "ATLAS"
    SUB_TITLE = "Agent-Based Dataset Auditing Framework"
    CSS_PATH = str(Path(__file__).resolve().parent / "styles.tcss")
    BINDINGS = [
        Binding("m", "switch_to_classic_ui", "Classic UI", show=False),
    ]

    def __init__(
        self,
        *,
        initial_screen: str = "welcome",
        theme: str = "day",
        cli: NidsAgentCli | None = None,
    ) -> None:
        super().__init__()
        self._initial_screen = initial_screen
        self._initial_theme = "night" if str(theme).strip().lower() == "night" else "day"
        self.bridge = AtlasCliBridge(cli=cli)
        self.bridge.set_theme(self._initial_theme)
        self.register_theme(ATLAS_DAY_THEME)
        self.register_theme(ATLAS_NIGHT_THEME)
        self.theme = "atlas-night" if self._initial_theme == "night" else "atlas-day"

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return {
            "text-dim": "#B8B8C2",
            "border-outline": "#575046",
            "border-outline-soft": "#3D4352",
            "border-subtle": "#454039",
            "border-rim": "#6E6354",
            "border-shadow": "#040406",
            "border-focus": "#FBBF24",
            "card-bg": "#242320",
            "recessed-bg": "#141821",
            "recessed-border": "#3A4254",
            "hero-bg": "#151822",
            "hero-border": "#5E4B32",
            "heading-bg": "#161A26",
            "heading-fg": "#FFFFFF",
            "heading-sub": "#F0F0F2",
            "chrome-bg": "#0F1118",
            "chrome-border": "#3A3630",
            "sidebar-bg": "#141720",
            "sidebar-paper-bg": "#151B2E",
            "sidebar-safe-bg": "#11211A",
            "keycap-bg": "#36343C",
            "keycap-fg": "#FFFFFF",
            "row-active-bg": "#473417",
            "row-hover-bg": "#362C1E",
            "pill-primary-fg": "#09090B",
            "domain-run": "#FBBF24",
            "domain-safe": "#34D399",
            "domain-paper": "#818CF8",
            "domain-debug": "#38BDF8",
            "domain-config": "#FB923C",
        }

    def on_mount(self) -> None:
        self.apply_atlas_theme(self._initial_theme)

        from atlas.ui.tui.screens.console import (
            AnalyzeDatasetScreen,
            DebuggingComponentsScreen,
            MainConsoleScreen,
            RunPartitionScreen,
        )
        from atlas.ui.tui.screens.session import SessionConfigScreen
        from atlas.ui.tui.screens.welcome import MoreAboutScreen, WelcomeScreen

        self.install_screen(WelcomeScreen(name="welcome"), name="welcome")
        self.install_screen(MoreAboutScreen(name="more_about"), name="more_about")
        self.install_screen(MainConsoleScreen(name="main"), name="main")
        self.install_screen(AnalyzeDatasetScreen(name="phase3a_runtime"), name="phase3a_runtime")
        self.install_screen(RunPartitionScreen(name="run_partition"), name="run_partition")
        self.install_screen(DebuggingComponentsScreen(name="phase3a"), name="phase3a")
        self.install_screen(SessionConfigScreen(name="session"), name="session")

        start = self._initial_screen if self._initial_screen in self._installed_screens else "welcome"
        self.push_screen(start)

    def apply_atlas_theme(self, theme: str) -> str:
        normalized = set_display_theme(theme)
        self.theme = "atlas-night" if normalized == "night" else "atlas-day"
        return normalized

    def toggle_atlas_theme(self) -> str:
        new_theme = self.bridge.toggle_theme()
        self.apply_atlas_theme(new_theme)
        return new_theme

    def go_home(self) -> None:
        """Return directly to the Welcome screen, clearing the pushed screen stack."""
        while len(self.screen_stack) > 2:
            self.pop_screen()
        self.switch_screen("welcome")

    def go_back(self) -> None:
        """Pop the top screen or fall back to Welcome if at root."""
        if len(self.screen_stack) > 2:
            self.pop_screen()
        elif self.screen.name != "welcome":
            self.switch_screen("welcome")

    def open_help(
        self,
        *,
        section_key: str | None = None,
        category_id: str | None = None,
        item_idx: int | None = None,
        concept_idx: int | None = None,
        origin_label: str = "Previous Screen",
    ) -> None:
        """Push the unified two-pane Help & Concept screen preserving caller stack."""
        from atlas.ui.tui.screens.help import HelpScreen

        self.push_screen(
            HelpScreen(
                section_key=section_key,
                category_id=category_id,
                item_idx=item_idx,
                concept_idx=concept_idx,
                origin_label=origin_label,
            )
        )

    def open_paper_hub(self) -> None:
        """Push the Paper & Reproducibility Hub screen."""
        from atlas.ui.tui.screens.paper import PaperHubScreen

        self.push_screen(PaperHubScreen())

    def open_session_config(self) -> None:
        """Push the native Session Configuration screen."""
        self.push_screen("session")

    def open_live_run(self, execution_mode: str = "full_batch") -> None:
        """Push the Live Partition Execution screen with event streaming."""
        from atlas.ui.tui.screens.runner import LiveRunScreen

        self.push_screen(LiveRunScreen(execution_mode=execution_mode))

    def open_saved_runs(self) -> None:
        """Push the Saved Partition Audits browser."""
        from atlas.ui.tui.screens.inspector import SavedRunsScreen

        self.push_screen(SavedRunsScreen())

    def open_run_inspector(self, run_dir: Path, *, initial_view: str = "overview") -> None:
        """Push the two-pane Run Inspector (Tree + Markdown) for a persisted run."""
        from atlas.ui.tui.screens.inspector import RunInspectorScreen

        self.push_screen(RunInspectorScreen(run_dir=run_dir, initial_view=initial_view))

    def open_dataset_hub(self) -> None:
        """Push the native Full Dataset Audits hub (grouped datasets & saved reports)."""
        from atlas.ui.tui.screens.dataset import DatasetHubScreen

        self.push_screen(DatasetHubScreen())

    def open_live_dataset_run(
        self,
        *,
        dataset_name: str,
        source_paths: list[Path],
        dataset_config: Any = None,
        batching_config: Any = None,
        enable_batching: bool = False,
        max_rounds: int = 3,
        enable_critic: bool = True,
        max_batches: int | None = None,
        early_stop_patience: int | None = None,
    ) -> None:
        """Push the native Live Dataset Execution screen."""
        from atlas.ui.tui.screens.dataset import LiveDatasetRunScreen

        self.push_screen(
            LiveDatasetRunScreen(
                dataset_name=dataset_name,
                source_paths=source_paths,
                dataset_config=dataset_config,
                batching_config=batching_config,
                enable_batching=enable_batching,
                max_rounds=max_rounds,
                enable_critic=enable_critic,
                max_batches=max_batches,
                early_stop_patience=early_stop_patience,
            )
        )

    def open_saved_dataset_runs(self, *, log_dir: Path | None = None) -> None:
        """Push the Saved Dataset Audits browser."""
        from atlas.ui.tui.screens.dataset import SavedDatasetRunsScreen

        self.push_screen(SavedDatasetRunsScreen(log_dir=log_dir))

    def open_dataset_inspector(self, run_dir: Path, *, initial_node: str = "global:overview") -> None:
        """Push the two-pane Global & Partition Dataset Inspector."""
        from atlas.ui.tui.screens.dataset import DatasetInspectorScreen

        self.push_screen(DatasetInspectorScreen(run_dir=run_dir, initial_node=initial_node))

    def open_component_hub(self, component_key: str) -> None:
        """Push the native per-component debugging hub."""
        from atlas.ui.tui.screens.components import ComponentHubScreen

        self.push_screen(ComponentHubScreen(component_key))

    def open_saved_component_runs(self, component_key: str) -> None:
        """Push the native DataTable browser of saved runs for one component."""
        from atlas.ui.tui.screens.components import SavedComponentRunsScreen

        self.push_screen(SavedComponentRunsScreen(component_key))

    def open_component_inspector(
        self,
        component_key: str,
        run_dir: Path,
        *,
        initial_subview: str = "0",
    ) -> None:
        """Push the native tabbed Markdown inspector for one standalone component run."""
        from atlas.ui.tui.screens.components import ComponentRunInspectorScreen

        self.push_screen(
            ComponentRunInspectorScreen(
                component_key,
                run_dir,
                initial_subview=initial_subview,
            )
        )

    def open_tool_inventory(self) -> None:
        """Push the native catalog of all registered deterministic analytical tools."""
        from atlas.ui.tui.screens.components import ToolInventoryScreen

        self.push_screen(ToolInventoryScreen())

    def run_in_classic_terminal(self, method_name: str, *args: Any, **kwargs: Any) -> Any:
        """Temporarily suspend Textual to invoke a classic NidsAgentCli flow safely."""
        try:
            with self.suspend():
                return self.bridge.invoke_classic_method(method_name, *args, **kwargs)
        except Exception as exc:
            self.notify(f"Classic handoff unavailable: {exc}", severity="warning")
            return None

    def _resolve_classic_target_screen(self) -> str:
        """Map the active TUI screen to the closest equivalent Classic CLI screen."""
        screen = self.screen
        name = getattr(screen, "name", None) or ""
        cls_name = screen.__class__.__name__
        if name in {"welcome", "more_about", "main", "phase3a_runtime", "run_partition", "phase3a", "session"}:
            return str(name)
        if cls_name == "PaperHubScreen":
            return "paper"
        if cls_name in {
            "SavedRunsScreen",
            "RunInspectorScreen",
            "LiveRunScreen",
            "DatasetHubScreen",
            "LiveDatasetRunScreen",
            "SavedDatasetRunsScreen",
            "DatasetInspectorScreen",
        }:
            return "phase3a_runtime"
        if cls_name == "HelpScreen":
            return "more_about"
        if cls_name in {"ComponentHubScreen", "SavedComponentRunsScreen", "ComponentRunInspectorScreen"}:
            spec = getattr(screen, "spec", None)
            if spec is not None and getattr(spec, "classic_screen", ""):
                return str(spec.classic_screen)
            return "phase3a"
        if cls_name == "ToolInventoryScreen":
            return "tools"
        return "welcome"

    def switch_to_classic_ui(self) -> None:
        """Exit the Textual TUI cleanly and hand control back to the Classic CLI."""
        screen = self.screen
        if isinstance(screen, ModalScreen):
            return
        if screen.__class__.__name__ in {"LiveRunScreen", "LiveDatasetRunScreen"} and getattr(screen, "_state", "") == "running":
            self.notify("Wait for the active run to finish before switching UIs.", severity="warning")
            return
        target = self._resolve_classic_target_screen()
        self.exit(result=f"classic:{target}")

    def action_switch_to_classic_ui(self) -> None:
        self.switch_to_classic_ui()


def run_tui(
    *,
    initial_screen: str = "welcome",
    theme: str = "day",
    cli: NidsAgentCli | None = None,
) -> str | None:
    """Create and execute the ATLAS Textual application."""
    app = AtlasTuiApp(initial_screen=initial_screen, theme=theme, cli=cli)
    return app.run()
