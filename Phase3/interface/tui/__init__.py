"""Optional modern Textual TUI for ATLAS (runs alongside the classic CLI)."""

from __future__ import annotations

__all__ = ["run_tui"]


def run_tui(*, initial_screen: str = "welcome", theme: str = "day") -> None:
    """Launch the ATLAS Textual TUI application."""
    from interface.tui.app import run_tui as _run_tui

    _run_tui(initial_screen=initial_screen, theme=theme)
