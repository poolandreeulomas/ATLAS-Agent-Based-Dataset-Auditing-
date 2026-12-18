"""High-craft widgets: twin-peak mountain emblem + 3D ATLAS logo, semantic tags, dark chrome."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.message import Message
from textual.widgets import Button, OptionList, Static
from textual.widgets.option_list import Option

from atlas.ui.rendering.welcome import ATLAS_DESCRIPTOR, ATLAS_TAGLINE, get_display_theme

# 6-row geometric twin-peak mountain emblem (17 cols wide) — sits beside 3D ATLAS wordmark.
_MOUNTAIN_EMBLEM_ROWS = (
    "      ▲          ",
    "     ◢█◣    ▲    ",
    "    ◢█▀█◣  ◢█◣   ",
    "   ◢█▀ ▀█◣◢█▀█◣  ",
    "  ◢█▀   ▀██▀ ▀█◣ ",
    " ▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀ ",
)
_MOUNTAIN_ROW_COLORS = (
    "#FEF08A",  # summit gold highlight
    "#FDE047",  # bright ridge
    "#FBBF24",  # amber ridge
    "#F59E0B",  # molten ochre
    "#EA580C",  # burnt sienna base
    "#9A3412",  # grounded horizon
)

# 6-row ANSI Shadow wordmark (41 cols wide).
_ATLAS_BANNER_ROWS = (
    " █████╗ ████████╗██╗      █████╗ ███████╗",
    "██╔══██╗╚══██╔══╝██║     ██╔══██╗██╔════╝",
    "███████║   ██║   ██║     ███████║███████╗",
    "██╔══██║   ██║   ██║     ██╔══██║╚════██║",
    "██║  ██║   ██║   ███████╗██║  ██║███████║",
    "╚═╝  ╚═╝   ╚═╝   ╚══════╝╚═╝  ╚═╝╚══════╝",
)
_SHADOW_CHARS = frozenset("╔╗╚╝═║")


def _tokens() -> dict[str, str]:
    """Return harmonized 4-level Rich color tokens for the active Day/Night theme."""
    if get_display_theme() == "night":
        return {
            "fg": "#FFFFFF",
            "fg_soft": "#F4F4F5",
            "muted": "#F0F0F2",
            "dim": "#B8B8C2",
            "sep": "#52525B",
            "accent": "#FDE047",
            "key_fg": "#FFFFFF",
            "key_bg": "#36343C",
            "key_act_fg": "#09090B",
            "key_act_bg": "#FBBF24",
            "ok": "#4ADE80",
            "ok_bg": "#123320",
            "chrome_fg": "#FAFAF9",
            "chrome_muted": "#E4E4E7",
            "chrome_dim": "#8A8A96",
            "chrome_key_fg": "#FDE047",
            "chrome_key_bg": "#30281C",
        }
    return {
        "fg": "#09090B",
        "fg_soft": "#1C140E",
        "muted": "#3E342C",
        "dim": "#6B5B4D",
        "sep": "#8D7B68",
        "accent": "#5C280B",
        "key_fg": "#2E1A0E",
        "key_bg": "#DDD0BC",
        "key_act_fg": "#FFFFFF",
        "key_act_bg": "#5C280B",
        "ok": "#15803D",
        "ok_bg": "#DCFCE7",
        "chrome_fg": "#FAFAF9",
        "chrome_muted": "#E5DDD0",
        "chrome_dim": "#9C8B7A",
        "chrome_key_fg": "#FBBF24",
        "chrome_key_bg": "#33281E",
    }


def _tag_style(tag: str) -> str:
    """Return semantic foreground+background pill style for an option category tag."""
    key = tag.strip().upper()
    is_night = get_display_theme() == "night"
    if key in {"RUN", "MODEL"}:
        return "bold #FBBF24 on #2B2112" if is_night else "bold #9A3412 on #FEF3C7"
    if key in {"CONFIG"}:
        return "bold #FDBA74 on #2E1D12" if is_night else "bold #C2410C on #FFEDD5"
    if key in {"READ-ONLY", "DATA"}:
        return "bold #4ADE80 on #0F291A" if is_night else "bold #166534 on #DCFCE7"
    if key.startswith("STAGE") or key == "DEBUG":
        return "bold #7DD3FC on #0E2436" if is_night else "bold #075985 on #E0F2FE"
    if key in {"SYNTHESIS", "STATE", "CRITIC"}:
        return "bold #C4B5FD on #1E1838" if is_night else "bold #4338CA on #E0E7FF"
    if key in {"TOOLS", "DATASET", "REPORT", "RUNTIME"}:
        return "bold #5EEAD4 on #0D2624" if is_night else "bold #115E59 on #CCFBF1"
    return "bold #D4D4D8 on #23232B" if is_night else "bold #44403C on #E7E5E4"


def _lerp_hex(stops: tuple[str, ...], t: float) -> str:
    """Linearly interpolate a smooth RGB hex color across multi-stop gradients."""
    t = max(0.0, min(1.0, t))
    scaled = t * (len(stops) - 1)
    idx = min(int(scaled), len(stops) - 2)
    frac = scaled - idx
    c1 = stops[idx].lstrip("#")
    c2 = stops[idx + 1].lstrip("#")
    r1, g1, b1 = int(c1[0:2], 16), int(c1[2:4], 16), int(c1[4:6], 16)
    r2, g2, b2 = int(c2[0:2], 16), int(c2[2:4], 16), int(c2[4:6], 16)
    r = round(r1 + (r2 - r1) * frac)
    g = round(g1 + (g2 - g1) * frac)
    b = round(b1 + (b2 - b1) * frac)
    return f"#{r:02X}{g:02X}{b:02X}"


def truncate_middle(value: str, max_len: int = 28) -> str:
    """Compact long filenames without wrapping or losing extension/suffix context."""
    text = str(value).strip()
    if len(text) <= max_len or max_len < 10:
        return text
    keep = max_len - 1
    head = keep // 2
    tail = keep - head
    return f"{text[:head]}…{text[-tail:]}"


def build_gradient_logo() -> Text:
    """Render the twin-peak mountain emblem beside the 3D ANSI Shadow ATLAS wordmark."""
    # Always rendered on the dark editorial hero surface (#181512 Day / #11131B Night).
    stops = ("#C2410C", "#EA580C", "#F59E0B", "#FBBF24", "#FDE047")
    shadow_col = "#78350F"
    width = max(len(r) for r in _ATLAS_BANNER_ROWS)

    t = Text(no_wrap=True)
    for row_idx, (emblem, word) in enumerate(zip(_MOUNTAIN_EMBLEM_ROWS, _ATLAS_BANNER_ROWS)):
        m_col = _MOUNTAIN_ROW_COLORS[row_idx]
        t.append(emblem, style=f"bold {m_col}")
        t.append("   ")
        for col_idx, ch in enumerate(word):
            if ch == " ":
                t.append(" ")
            elif ch in _SHADOW_CHARS:
                t.append(ch, style=shadow_col)
            else:
                color = _lerp_hex(stops, col_idx / max(1, width - 1))
                t.append(ch, style=f"bold {color}")
        t.append("\n")

    t.append("▲ ", style="bold #F59E0B")
    t.append(ATLAS_DESCRIPTOR.upper(), style="bold #FAFAF9")
    t.append("   ·   ", style="#78716C")
    t.append(ATLAS_TAGLINE, style="italic #FBBF24")
    return t


@dataclass(frozen=True)
class ActionItem:
    """One selectable menu item with keycap, title, description, optional semantic tag & badge."""

    id: str
    key: str
    title: str
    description: str = ""
    badge: str = ""
    tag: str = ""


class AtlasHeader(Horizontal):
    """Anchored dark editorial 1-line top bar with brand glyph, breadcrumb, and session pills."""

    def __init__(self, breadcrumb: str, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self._breadcrumb = breadcrumb

    def compose(self) -> ComposeResult:
        yield Static(self._build_left(), id="header-left")
        yield Static(self._build_right(), id="header-right")
        btn = Button("⇄ Classic [M]", id="btn-switch-classic", classes="header-switch-btn")
        btn.tooltip = "Switch to the Classic Terminal UI (M)"
        yield btn

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-switch-classic":
            event.stop()
            switch_fn = getattr(self.app, "switch_to_classic_ui", None)
            if callable(switch_fn):
                switch_fn()

    def _build_left(self) -> Text:
        tok = _tokens()
        t = Text(no_wrap=True, overflow="ellipsis")
        t.append("▲", style="bold #F59E0B")
        t.append(" ATLAS", style=f"bold {tok['chrome_fg']}")
        if self._breadcrumb:
            t.append("  /  ", style=tok["chrome_dim"])
            t.append(self._breadcrumb, style=tok["chrome_muted"])
        return t

    def _build_right(self) -> Text:
        tok = _tokens()
        bridge = getattr(self.app, "bridge", None)
        if bridge is not None:
            snap = bridge.get_snapshot()
            dataset = truncate_middle(snap.dataset_label, 28)
            model = snap.default_model
        else:
            dataset = "—"
            model = "—"
        is_night = get_display_theme() == "night"
        mode_glyph = "◐" if is_night else "○"
        mode = "Night" if is_night else "Day"
        t = Text(no_wrap=True)
        t.append("● ", style="#4ADE80")
        t.append(dataset, style=f"bold {tok['chrome_fg']}")
        t.append("  ·  ", style=tok["chrome_dim"])
        t.append(model, style=tok["chrome_muted"])
        t.append("  ·  ", style=tok["chrome_dim"])
        t.append(f"{mode_glyph} {mode}", style="#FBBF24")
        return t

    def refresh_status(self, breadcrumb: str | None = None) -> None:
        if breadcrumb is not None:
            self._breadcrumb = breadcrumb
        try:
            self.query_one("#header-left", Static).update(self._build_left())
            self.query_one("#header-right", Static).update(self._build_right())
        except Exception:
            pass


class AtlasFooter(Static):
    """Anchored dark editorial 1-line shortcut bar with tactile keycaps."""

    def __init__(self, hints: Iterable[tuple[str, str]], *, id: str | None = None) -> None:
        self._hints = list(hints)
        super().__init__(self._build_text(), id=id)

    def _build_text(self) -> Text:
        tok = _tokens()
        t = Text(no_wrap=True, overflow="ellipsis")
        for idx, (key, label) in enumerate(self._hints):
            if idx > 0:
                t.append("   ", style=tok["chrome_dim"])
            t.append(f" {key} ", style=f"bold {tok['chrome_key_fg']} on {tok['chrome_key_bg']}")
            t.append(f" {label}", style=tok["chrome_muted"])
        return t

    def set_hints(self, hints: Iterable[tuple[str, str]]) -> None:
        self._hints = list(hints)
        self.update(self._build_text())

    def refresh_style(self) -> None:
        self.update(self._build_text())


class SessionStrip(Horizontal):
    """Recessed passive telemetry strip — visually subordinate to action cards."""

    def __init__(self, metrics: Iterable[tuple[str, str]], *, id: str | None = None) -> None:
        super().__init__(id=id)
        self._metrics = list(metrics)

    def compose(self) -> ComposeResult:
        for idx, (label, value) in enumerate(self._metrics):
            cls = "metric-cell last" if idx == len(self._metrics) - 1 else "metric-cell"
            yield Static(self._render_cell(label, value), classes=cls)

    @staticmethod
    def _render_cell(label: str, value: str) -> Text:
        tok = _tokens()
        t = Text(no_wrap=True, overflow="ellipsis")
        t.append(f"{label.upper()}\n", style=f"bold {tok['dim']}")
        t.append(truncate_middle(value, 30), style=f"bold {tok['fg_soft']}")
        return t

    def update_metrics(self, metrics: Iterable[tuple[str, str]]) -> None:
        self._metrics = list(metrics)
        cells = list(self.query(".metric-cell"))
        for cell, (label, value) in zip(cells, self._metrics):
            if isinstance(cell, Static):
                cell.update(self._render_cell(label, value))


def _render_action_prompt(item: ActionItem, *, active: bool = False) -> Text:
    """Render option row with ▌ bar, solid amber keycap when active, semantic tag pill & →."""
    tok = _tokens()
    t = Text()
    if active:
        t.append("▌ ", style=f"bold {tok['accent']}")
    else:
        t.append("  ")

    if item.key:
        k_txt = f" {item.key:>2} " if len(item.key) == 2 else f" {item.key} "
        if active:
            t.append(k_txt, style=f"bold {tok['key_act_fg']} on {tok['key_act_bg']}")
        else:
            t.append(k_txt, style=f"bold {tok['key_fg']} on {tok['key_bg']}")
        t.append("  ")

    tag_width = 0
    if item.tag:
        pill_txt = f" {item.tag:<9} "
        t.append(pill_txt, style=_tag_style(item.tag))
        t.append("  ")
        tag_width = len(pill_txt) + 2

    t.append(item.title, style=f"bold {tok['fg']}")

    if item.badge:
        t.append("   ")
        t.append(f" ● {item.badge} ", style=f"bold {tok['ok']} on {tok['ok_bg']}")

    if active:
        t.append("   →", style=f"bold {tok['accent']}")

    if item.description:
        key_pad = 6 if len(item.key) == 2 else (5 if item.key else 0)
        bar_prefix = "▌ " if active else "  "
        t.append("\n")
        t.append(bar_prefix, style=f"bold {tok['accent']}" if active else "")
        t.append(" " * (key_pad + tag_width))
        t.append(item.description, style=tok["muted"] if active else tok["dim"])
    return t


class ActionList(OptionList):
    """Tactile menu list with instant live active-row indicator (▌ + inverted keycap + →)."""

    class Chosen(Message):
        """Emitted when an ActionItem is selected via Enter, click, or shortcut key."""

        def __init__(self, action_id: str, action_list: ActionList) -> None:
            super().__init__()
            self.action_id = action_id
            self.action_list = action_list

    def __init__(
        self,
        items: Iterable[ActionItem | None],
        *,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        self._items: list[ActionItem | None] = list(items)
        self._selectable_items: list[ActionItem] = []
        self._key_map: dict[str, str] = {}
        self._allow_parent_scroll = False
        self._last_active_idx: int | None = None
        options: list[Option | None] = []
        for entry in self._items:
            if entry is None:
                options.append(None)
            else:
                if entry.key:
                    self._key_map[entry.key.upper()] = entry.id
                opt_idx = len(self._selectable_items)
                self._selectable_items.append(entry)
                is_first = opt_idx == 0
                if is_first:
                    self._last_active_idx = 0
                options.append(Option(_render_action_prompt(entry, active=is_first), id=entry.id))
        super().__init__(*options, id=id, classes=classes)

    def on_mount(self) -> None:
        self.call_after_refresh(self._enable_parent_scroll)

    def _enable_parent_scroll(self) -> None:
        self._allow_parent_scroll = True

    def _paint_active_index(self, new_idx: int | None) -> None:
        prev_idx = self._last_active_idx
        if prev_idx is not None and prev_idx != new_idx and 0 <= prev_idx < len(self._selectable_items):
            try:
                self.replace_option_prompt_at_index(
                    prev_idx, _render_action_prompt(self._selectable_items[prev_idx], active=False)
                )
            except Exception:
                pass
        if new_idx is not None and 0 <= new_idx < len(self._selectable_items):
            try:
                self.replace_option_prompt_at_index(
                    new_idx, _render_action_prompt(self._selectable_items[new_idx], active=True)
                )
            except Exception:
                pass
        self._last_active_idx = new_idx

    def rebuild(self, items: Iterable[ActionItem | None]) -> None:
        """Refresh option styling (e.g. after Day/Night theme toggle)."""
        self._allow_parent_scroll = False
        self._items = list(items)
        self._selectable_items.clear()
        self._key_map.clear()
        highlighted = self.highlighted if self.highlighted is not None else 0
        self.clear_options()
        for entry in self._items:
            if entry is None:
                self.add_option(None)
            else:
                if entry.key:
                    self._key_map[entry.key.upper()] = entry.id
                opt_idx = len(self._selectable_items)
                self._selectable_items.append(entry)
                self.add_option(Option(_render_action_prompt(entry, active=(opt_idx == highlighted)), id=entry.id))
        if self.option_count > 0:
            clamped = min(highlighted, self.option_count - 1)
            self.highlighted = clamped
            self._last_active_idx = clamped
        else:
            self._last_active_idx = None
        self.call_after_refresh(self._enable_parent_scroll)

    def resolve_shortcut(self, key: str) -> str | None:
        return self._key_map.get(key.upper())

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        self._paint_active_index(event.option_index)
        if not self._allow_parent_scroll or not self.has_focus:
            return
        scroller = next((a for a in self.ancestors if isinstance(a, VerticalScroll)), None)
        if scroller is not None and event.option_index is not None:
            try:
                if event.option_index == 0:
                    scroller.scroll_home(animate=False)
                else:
                    ratio = event.option_index / max(1, self.option_count - 1)
                    target_y = self.region.y - scroller.content_region.y + int(ratio * max(0, self.region.height - 2))
                    scroller.scroll_to(y=max(0, target_y - scroller.size.height // 2), animate=False)
            except Exception:
                pass

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if event.option_id is not None:
            self.post_message(self.Chosen(str(event.option_id), self))
