"""Welcome and More About ATLAS screens — elevated hero banner + crisp hierarchy."""

from __future__ import annotations

from rich.text import Text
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
    _tokens,
    build_gradient_logo,
)
from atlas.ui.rendering.welcome import ATLAS_VERSION, get_display_theme


class WelcomeScreen(AtlasScreen):
    """Initial ATLAS welcome screen with 3D extruded gradient banner and Day/Night toggle."""

    BREADCRUMB = "Welcome"
    ORIGIN_LABEL = "Welcome Screen"

    BINDINGS = [
        Binding("t", "toggle_theme", "Day/Night", show=False),
        Binding("q,0", "quit_app", "Quit", show=False),
    ]

    def _footer_hints(self) -> list[tuple[str, str]]:
        mode_next = "Day" if get_display_theme() == "night" else "Night"
        return [
            ("↑↓", "Navigate"),
            ("↵", "Open"),
            ("1-3", "Jump"),
            ("T", f"Switch to {mode_next}"),
            ("M", "Classic UI"),
            ("0", "Exit"),
        ]

    def _menu_items(self) -> list[ActionItem | None]:
        return [
            ActionItem(
                "use_atlas",
                "1",
                "Use ATLAS",
                "Analyze datasets, run partitions, and inspect audit reports.",
            ),
            None,
            ActionItem(
                "paper",
                "2",
                "Paper",
                "Experiments, ablations, baselines, configs & reproducibility scripts.",
            ),
            None,
            ActionItem(
                "more_about",
                "3",
                "More About ATLAS",
                "Unified Help & guide, concept analogy, components & tools.",
            ),
        ]

    def _metrics(self) -> list[tuple[str, str]]:
        snap = self.atlas_app.bridge.get_snapshot()
        is_night = get_display_theme() == "night"
        mode_label = "◐ Night (White Text)" if is_night else "○ Day (Default)"
        return [
            ("Version", ATLAS_VERSION),
            ("Active Partition", snap.dataset_label),
            ("Display Mode", mode_label),
        ]

    def _utility_text(self) -> Text:
        tok = _tokens()
        is_night = get_display_theme() == "night"
        next_mode = "Day (default)" if is_night else "Night (white text)"
        t = Text(no_wrap=True)
        t.append(" T ", style=f"bold {tok['key_fg']} on {tok['key_bg']}")
        t.append(f" Display Mode → {next_mode}", style=tok["dim"])
        t.append("     ", style=tok["sep"])
        t.append(" 0 ", style=f"bold {tok['key_fg']} on {tok['key_bg']}")
        t.append(" Exit ATLAS", style=tok["dim"])
        return t

    def compose(self) -> ComposeResult:
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="welcome-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="hero-zone"):
                    yield Static(build_gradient_logo(), classes="hero-logo", id="welcome-logo")
                    yield Static(
                        "Multi-agent auditing for tabular NIDS datasets — deterministic tools & provenance.",
                        classes="hero-desc",
                    )
                yield SessionStrip(self._metrics(), id="welcome-metrics")
                yield Static("SELECT A WORKSPACE", classes="eyebrow")
                yield ActionList(self._menu_items(), id="welcome-menu", classes="compact")
        yield AtlasFooter(self._footer_hints(), id="welcome-footer")

    def refresh_view(self) -> None:
        super().refresh_view()
        try:
            self.query_one("#welcome-logo", Static).update(build_gradient_logo())
            self.query_one("#welcome-metrics", SessionStrip).update_metrics(self._metrics())
            self.query_one("#welcome-menu", ActionList).rebuild(self._menu_items())
            self.query_one("#welcome-footer", AtlasFooter).set_hints(self._footer_hints())
        except Exception:
            pass

    def action_toggle_theme(self) -> None:
        self.atlas_app.toggle_atlas_theme()
        self.refresh_view()

    def handle_action(self, action_id: str) -> None:
        if action_id == "use_atlas":
            self.atlas_app.push_screen("main")
        elif action_id == "paper":
            self.atlas_app.open_paper_hub()
        elif action_id == "more_about":
            self.atlas_app.push_screen("more_about")
        elif action_id == "toggle_theme":
            self.action_toggle_theme()
        elif action_id == "exit":
            self.app.exit()


class MoreAboutScreen(AtlasScreen):
    """Clean launcher for Help, The Concept, Components, and Analytical Tools."""

    BREADCRUMB = "More About ATLAS"
    ORIGIN_LABEL = "More About ATLAS"

    BINDINGS = [
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def _menu_items(self) -> list[ActionItem | None]:
        return [
            ActionItem(
                "help_index",
                "1",
                "Help & How to Use ATLAS",
                "Unified guide: quick summaries, execution modes, debugging & full docs.",
            ),
            None,
            ActionItem(
                "concept",
                "2",
                "The Concept",
                "The 5-chapter explorer analogy: dataset auditing as cartography.",
            ),
            None,
            ActionItem(
                "components",
                "3",
                "Components (11 Active Stages)",
                "Browse every active pipeline stage from semantic extraction to merge.",
            ),
            None,
            ActionItem(
                "tools",
                "4",
                "Analytical Tools (13 Tools)",
                "Browse all deterministic statistical tools executed by workers.",
            ),
        ]

    def compose(self) -> ComposeResult:
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="more-about-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="page-heading domain-paper"):
                    yield Static("DOCUMENTATION & ARCHITECTURE", classes="page-eyebrow")
                    yield Static("More About ATLAS", classes="page-title")
                    yield Static(
                        "Learn how ATLAS works, how to run your first partition audit, "
                        "and what each component and analytical tool establishes.",
                        classes="page-subtitle",
                    )
                yield ActionList(self._menu_items(), id="more-about-menu", classes="domain-paper")
        yield AtlasFooter([
            ("↑↓", "Navigate"),
            ("↵", "Open"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def refresh_view(self) -> None:
        super().refresh_view()
        try:
            self.query_one("#more-about-menu", ActionList).rebuild(self._menu_items())
        except Exception:
            pass

    def handle_action(self, action_id: str) -> None:
        if action_id == "help_index":
            self.atlas_app.open_help(origin_label="More About ATLAS")
        elif action_id == "concept":
            self.atlas_app.open_help(concept_idx=0, origin_label="More About ATLAS")
        elif action_id == "components":
            self.atlas_app.open_help(category_id="components", origin_label="More About ATLAS")
        elif action_id == "tools":
            self.atlas_app.open_help(category_id="tools", origin_label="More About ATLAS")
