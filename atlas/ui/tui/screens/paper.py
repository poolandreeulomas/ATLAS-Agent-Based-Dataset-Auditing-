"""Paper & Reproducibility Hub screen — spacious two-card editorial reading layout."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Markdown, Static

from atlas.ui.guides.paper_reproducibility import PAPER_SECTION_MAP, PAPER_SECTIONS
from atlas.ui.tui.screens.base import AtlasScreen, GradientScroll
from atlas.ui.tui.widgets import ActionItem, ActionList, AtlasFooter, AtlasHeader, _tokens


def _build_main_section_markdown(sec: dict) -> str:
    """Format a Paper Hub section as one continuous, comfortable editorial document."""
    is_scripts = sec.get("id") == "scripts"
    lines = [
        f"# {sec['title']}",
        f"*{sec['subtitle']}*",
        "",
        str(sec.get("summary", "")).strip(),
        "",
        "## Tracked Items",
        "",
    ]
    for name, detail in sec.get("entries", []):
        clean_name = str(name).strip()
        clean_detail = str(detail).strip()
        lines.append(f"### {clean_name}")
        if is_scripts and clean_detail.startswith("python "):
            lines.extend(["```bash", clean_detail, "```", ""])
        else:
            lines.extend([clean_detail, ""])
    return "\n".join(lines).rstrip() + "\n"


def _build_paths_markdown(sec: dict) -> str:
    """Format expected workspace paths and reviewer orientation as a second spacious card."""
    lines = [
        "## Expected Workspace Paths & References",
        "",
        "Artifacts and manifests for this section are tracked under the following repository locations:",
        "",
    ]
    for path_str in sec.get("expected_paths", []):
        lines.append(f"- `{path_str}`")
    lines.extend([
        "",
        "---",
        "*Press `H` for the Paper & Reproducibility guide, or `U` to open the interactive ATLAS console.*",
    ])
    return "\n".join(lines).rstrip() + "\n"


class PaperHubScreen(AtlasScreen):
    """Reviewer-oriented reproducibility hub with two large editorial reading blocks."""

    BREADCRUMB = "Paper & Reproducibility Hub"
    HELP_SECTION_KEY = "paper_hub"
    ORIGIN_LABEL = "Paper Hub"

    BINDINGS = [
        Binding("u", "open_console", "Use ATLAS", show=False),
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._active_section_id: str = PAPER_SECTIONS[0]["id"]

    def _sidebar_items(self) -> list[ActionItem | None]:
        return [
            ActionItem(sec["id"], sec["key"], sec["title"])
            for sec in PAPER_SECTIONS
        ]

    def compose(self) -> ComposeResult:
        yield AtlasHeader(self.BREADCRUMB)
        with Horizontal(classes="split-layout"):
            with Vertical(classes="sidebar-pane domain-paper compact-side"):
                yield Static("PAPER SECTIONS", classes="sidebar-title")
                yield ActionList(self._sidebar_items(), id="paper-list", classes="compact borderless domain-paper")
            with GradientScroll(classes="content-pane", id="paper-content-scroll"):
                with Vertical(classes="reading-column wide"):
                    yield Static("", classes="status-pill domain-paper", id="paper-status-pill")
                    with Vertical(classes="reading-card domain-paper", id="paper-main-card"):
                        yield Markdown("", id="paper-main-md")
                    with Vertical(classes="reading-card secondary-card", id="paper-paths-card"):
                        yield Markdown("", id="paper-paths-md")
        yield AtlasFooter([
            ("↑↓", "Section"),
            ("↵", "Select"),
            ("1-5", "Jump"),
            ("U", "Use ATLAS"),
            ("H", "Help"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def on_mount(self) -> None:
        self._show_section(self._active_section_id)
        super().on_mount()

    def refresh_view(self) -> None:
        super().refresh_view()
        try:
            self.query_one("#paper-list", ActionList).rebuild(self._sidebar_items())
            self._update_status_pill(PAPER_SECTION_MAP.get(self._active_section_id, PAPER_SECTIONS[0]))
        except Exception:
            pass

    def _update_status_pill(self, sec: dict) -> None:
        tok = _tokens()
        t = Text()
        t.append("○ STATUS  ", style=f"bold {tok['accent']}")
        t.append(str(sec.get("status", "")), style=tok["fg_soft"])
        self.query_one("#paper-status-pill", Static).update(t)

    def _show_section(self, section_id: str) -> None:
        sec = PAPER_SECTION_MAP.get(section_id, PAPER_SECTIONS[0])
        self._active_section_id = sec["id"]
        self._update_status_pill(sec)
        self.query_one("#paper-main-md", Markdown).update(_build_main_section_markdown(sec))
        self.query_one("#paper-paths-md", Markdown).update(_build_paths_markdown(sec))
        self.query_one("#paper-content-scroll", VerticalScroll).scroll_home(animate=False)

    def action_open_console(self) -> None:
        self.atlas_app.push_screen("main")

    def handle_action(self, action_id: str) -> None:
        if action_id in PAPER_SECTION_MAP:
            self._show_section(action_id)
