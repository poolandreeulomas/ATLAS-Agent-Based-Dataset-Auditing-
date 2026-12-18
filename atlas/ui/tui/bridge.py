"""Bridge between the Textual TUI and the existing NidsAgentCli session/runtime."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from atlas.ui.rendering.welcome import get_display_theme, set_display_theme, toggle_display_theme
from atlas.runtime.partition.runtime_artifacts import list_phase3a_runtime_run_dirs

if TYPE_CHECKING:
    from atlas.ui.cli import NidsAgentCli


@dataclass(frozen=True)
class SessionSnapshot:
    """Read-only summary of the active CLI session for headers and dashboards."""

    dataset_label: str
    default_model: str
    planning_model: str
    worker_model: str
    synthesis_model: str
    critic_model: str
    max_steps: int
    trace_enabled: bool
    evaluation_window: int
    latest_run_name: str | None
    display_theme: str


class AtlasCliBridge:
    """Lazy wrapper around NidsAgentCli so the TUI reuses all existing backend logic."""

    def __init__(self, cli: NidsAgentCli | None = None) -> None:
        self._cli: NidsAgentCli | None = cli

    @property
    def cli(self) -> NidsAgentCli:
        if self._cli is None:
            from atlas.ui.cli import NidsAgentCli

            self._cli = NidsAgentCli(initial_screen="welcome")
        return self._cli

    def get_snapshot(self) -> SessionSnapshot:
        c = self.cli
        latest_run_name: str | None = None
        if getattr(c, "_last_phase3a_runtime_run", None) is not None:
            from pathlib import Path

            raw_path = c._last_phase3a_runtime_run.artifact_paths.get("component_run_path", "")
            latest_run_name = Path(raw_path).parent.name or None
        else:
            try:
                runs = list_phase3a_runtime_run_dirs(limit=1)
                if runs:
                    latest_run_name = runs[0].name
            except Exception:
                latest_run_name = None

        return SessionSnapshot(
            dataset_label=c._get_selected_dataset_label(),
            default_model=c.session_config.model_name,
            planning_model=c._resolve_phase3a_model_name("planner"),
            worker_model=c._resolve_phase3a_model_name("worker"),
            synthesis_model=c._resolve_phase3a_model_name("aggregation"),
            critic_model=c._resolve_phase3a_model_name("critic"),
            max_steps=c.session_config.max_steps,
            trace_enabled=c.session_config.trace_enabled,
            evaluation_window=c.session_config.evaluation_window,
            latest_run_name=latest_run_name,
            display_theme=get_display_theme(),
        )

    def set_theme(self, theme: str) -> str:
        return set_display_theme(theme)

    def toggle_theme(self) -> str:
        return toggle_display_theme()

    def invoke_classic_method(self, method_name: str, *args: Any, **kwargs: Any) -> Any:
        """Invoke a classic NidsAgentCli interactive method while Textual is suspended."""
        method = getattr(self.cli, method_name)
        return method(*args, **kwargs)
