"""Shared base screen ensuring always-top scroll, theme refresh, and shortcuts."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.segment import Segment
from rich.style import Style
from textual.binding import Binding
from textual.color import Gradient
from textual.containers import Vertical, VerticalScroll
from textual.events import Key
from textual.screen import Screen
from textual.strip import Strip

from atlas.ui.tui.widgets import ActionList, AtlasFooter, AtlasHeader
from atlas.ui.rendering.welcome import get_display_theme

_DAY_BG_GRADIENT = Gradient.from_colors("#C9B79C", "#E8DFD1", "#B9A384")
_NIGHT_BG_GRADIENT = Gradient.from_colors("#070B18", "#121420", "#2C1C0E")


def _gradient_strip(width: int, height: int, y: int) -> Strip:
    w = max(1, width)
    h = max(1, height)
    ratio = max(0.0, min(1.0, y / max(1, h - 1)))
    grad = _NIGHT_BG_GRADIENT if get_display_theme() == "night" else _DAY_BG_GRADIENT
    return Strip([Segment(" " * w, Style(bgcolor=grad.get_color(ratio).hex))], w)


class GradientScroll(VerticalScroll):
    """VerticalScroll that paints a smooth viewport-pinned vertical background gradient."""

    def render_line(self, y: int) -> Strip:
        return _gradient_strip(self.size.width, self.size.height, y)


class GradientVertical(Vertical):
    """Vertical container that paints a smooth viewport-pinned vertical background gradient."""

    def render_line(self, y: int) -> Strip:
        return _gradient_strip(self.size.width, self.size.height, y)

if TYPE_CHECKING:
    from atlas.ui.tui.app import AtlasTuiApp


class AtlasScreen(Screen[None]):
    """Base screen for ATLAS TUI views with consistent scroll-to-top and refresh."""

    AUTO_FOCUS = None
    BREADCRUMB: str = ""
    HELP_SECTION_KEY: str | None = None
    ORIGIN_LABEL: str = "Previous Screen"
    BINDINGS = [
        Binding("m", "switch_to_classic", "Classic UI", show=False),
    ]

    @property
    def atlas_app(self) -> AtlasTuiApp:
        return self.app  # type: ignore[return-value]

    def _ensure_backdrop(self) -> None:
        pass

    def on_mount(self) -> None:
        self._reset_scroll_to_top()
        self.call_after_refresh(self._focus_primary)

    def on_screen_resume(self) -> None:
        self.refresh_view()
        self._reset_scroll_to_top()
        self.call_after_refresh(self._focus_primary)

    def _reset_scroll_to_top(self) -> None:
        for scroller in self.query(VerticalScroll):
            scroller.scroll_home(animate=False)

    def _focus_primary(self) -> None:
        for action_list in self.query(ActionList):
            action_list._allow_parent_scroll = False
            action_list.focus(scroll_visible=False)
            if action_list.option_count > 0:
                action_list.highlighted = 0
            action_list.call_after_refresh(action_list._enable_parent_scroll)
            break
        self._reset_scroll_to_top()

    def refresh_view(self) -> None:
        """Refresh gradient containers, header/footer styling, and dynamic widgets."""
        for bg in self.query(GradientScroll):
            bg.refresh()
        for bg in self.query(GradientVertical):
            bg.refresh()
        for header in self.query(AtlasHeader):
            header.refresh_status(self.BREADCRUMB)
        for footer in self.query(AtlasFooter):
            footer.refresh_style()

    def action_go_back(self) -> None:
        self.atlas_app.go_back()

    def action_go_home(self) -> None:
        self.atlas_app.go_home()

    def action_open_help(self) -> None:
        self.atlas_app.open_help(
            section_key=self.HELP_SECTION_KEY,
            origin_label=self.ORIGIN_LABEL,
        )

    def action_switch_to_classic(self) -> None:
        self.atlas_app.switch_to_classic_ui()

    def action_quit_app(self) -> None:
        self.app.exit(result=None)

    def handle_action(self, action_id: str) -> None:
        """Override in subclasses to react to an ActionList selection."""

    def on_action_list_chosen(self, event: ActionList.Chosen) -> None:
        event.stop()
        self.handle_action(event.action_id)

    def on_key(self, event: Key) -> None:
        if not event.character or not event.is_printable:
            return
        ch = event.character.upper()
        for action_list in self.query(ActionList):
            action_id = action_list.resolve_shortcut(ch)
            if action_id is not None:
                event.stop()
                event.prevent_default()
                self.handle_action(action_id)
                return
