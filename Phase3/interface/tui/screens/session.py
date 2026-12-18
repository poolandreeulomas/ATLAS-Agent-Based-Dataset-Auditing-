"""Native Session Configuration screen and sleek picker modals (Phase 3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Static

from interface.tui.screens.base import AtlasScreen, GradientScroll
from interface.tui.widgets import (
    ActionItem,
    ActionList,
    AtlasFooter,
    AtlasHeader,
    SessionStrip,
)


class ModelPickerModal(ModalScreen[str | None]):
    """Centered modal to pick a featured/full model or type a custom OpenAI model ID."""

    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=False),
        Binding("l", "toggle_full", "Toggle Full List", show=False),
    ]

    def __init__(
        self,
        *,
        role_label: str,
        current_model: str,
        allow_reset: bool = False,
    ) -> None:
        super().__init__()
        self._role_label = role_label
        self._current_model = current_model
        self._allow_reset = allow_reset
        self._show_full = False

    def _model_items(self) -> list[ActionItem | None]:
        from interface.cli import OPENAI_FULL_MODEL_OPTIONS, OPENAI_MODEL_OPTIONS

        opts = OPENAI_FULL_MODEL_OPTIONS if self._show_full else OPENAI_MODEL_OPTIONS
        items: list[ActionItem | None] = []
        for idx, (label, model_id) in enumerate(opts, 1):
            badge = "current" if model_id == self._current_model else ""
            key = str(idx) if idx <= 9 else ""
            items.append(ActionItem(f"model:{model_id}", key, label.strip(), badge=badge))
        if self._allow_reset:
            items.append(None)
            items.append(ActionItem("reset", "R", "Use default session model", "Clear per-role override."))
        return items

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-card"):
            yield Static(f"Select {self._role_label}", classes="modal-title")
            yield Static(f"Current: {self._current_model}", classes="modal-subtitle")
            with Horizontal(classes="toolbar-row"):
                yield Button("Show Full List [L]", id="btn-toggle-full")
                yield Button("Cancel [Esc]", id="btn-cancel")
            with VerticalScroll(classes="modal-scroll"):
                yield ActionList(self._model_items(), id="modal-model-list", classes="compact")
            yield Static("OR ENTER CUSTOM MODEL ID", classes="eyebrow")
            with Horizontal(classes="modal-input-row"):
                yield Input(placeholder="e.g. gpt-5.4-mini", id="custom-model-input")
                yield Button("Apply", id="btn-apply-custom", classes="primary-pill")

    def on_mount(self) -> None:
        ml = self.query_one("#modal-model-list", ActionList)
        ml.focus(scroll_visible=False)
        if ml.option_count > 0:
            ml.highlighted = 0

    def action_cancel(self) -> None:
        self.dismiss(None)

    def action_toggle_full(self) -> None:
        self._show_full = not self._show_full
        self.query_one("#modal-model-list", ActionList).rebuild(self._model_items())
        btn = self.query_one("#btn-toggle-full", Button)
        btn.label = "Featured Models [L]" if self._show_full else "Show Full List [L]"

    def on_action_list_chosen(self, event: ActionList.Chosen) -> None:
        event.stop()
        if event.action_id == "reset":
            self.dismiss("__RESET__")
        elif event.action_id.startswith("model:"):
            self.dismiss(event.action_id[len("model:"):])

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-cancel":
            self.dismiss(None)
        elif event.button.id == "btn-toggle-full":
            self.action_toggle_full()
        elif event.button.id == "btn-apply-custom":
            self._submit_custom()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "custom-model-input":
            self._submit_custom()

    def _submit_custom(self) -> None:
        val = self.query_one("#custom-model-input", Input).value.strip()
        if val:
            self.dismiss(val)


class PartitionPickerModal(ModalScreen[str | None]):
    """Centered modal to pick an existing CSV partition or launch custom CSV registration."""

    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, paths: list[Path], current_name: str | None) -> None:
        super().__init__()
        self._paths = paths
        self._current_name = current_name

    def _items(self) -> list[ActionItem | None]:
        items: list[ActionItem | None] = []
        for idx, path in enumerate(self._paths, 1):
            badge = "active" if path.name == self._current_name else ""
            key = str(idx) if idx <= 9 else ""
            items.append(ActionItem(f"path:{path.name}", key, path.name, badge=badge))
        items.append(None)
        items.append(
            ActionItem(
                "custom_csv",
                "C",
                "Register custom CSV dataset",
                "Opens interactive preflight (label column, benign value, ignored IDs).",
            )
        )
        return items

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-card"):
            yield Static("Select Dataset Partition", classes="modal-title")
            yield Static(f"Current: {self._current_name or 'none'}", classes="modal-subtitle")
            with VerticalScroll(classes="modal-scroll"):
                yield ActionList(self._items(), id="modal-partition-list", classes="compact")
            with Horizontal(classes="toolbar-row"):
                yield Button("Cancel [Esc]", id="btn-cancel")

    def on_mount(self) -> None:
        pl = self.query_one("#modal-partition-list", ActionList)
        pl.focus(scroll_visible=False)
        if pl.option_count > 0:
            pl.highlighted = 0

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_action_list_chosen(self, event: ActionList.Chosen) -> None:
        event.stop()
        if event.action_id == "custom_csv":
            self.dismiss("__CUSTOM__")
        elif event.action_id.startswith("path:"):
            self.dismiss(event.action_id[len("path:"):])

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-cancel":
            self.dismiss(None)


class NumberInputModal(ModalScreen[int | None]):
    """Centered modal for updating a positive integer session parameter."""

    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, *, title: str, subtitle: str, current_value: int, min_value: int = 1) -> None:
        super().__init__()
        self._title = title
        self._subtitle = subtitle
        self._current_value = current_value
        self._min_value = min_value

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-card modal-small"):
            yield Static(self._title, classes="modal-title")
            yield Static(self._subtitle, classes="modal-subtitle")
            with Horizontal(classes="modal-input-row"):
                yield Input(value=str(self._current_value), id="num-input")
                yield Button("Save", id="btn-save", classes="primary-pill")
                yield Button("Cancel", id="btn-cancel")
            yield Static("", id="num-error", classes="modal-error")

    def on_mount(self) -> None:
        inp = self.query_one("#num-input", Input)
        inp.focus(scroll_visible=False)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-cancel":
            self.dismiss(None)
        elif event.button.id == "btn-save":
            self._submit()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._submit()

    def _submit(self) -> None:
        raw = self.query_one("#num-input", Input).value.strip()
        try:
            val = int(raw)
        except ValueError:
            self.query_one("#num-error", Static).update("Please enter a valid whole number.")
            return
        if val < self._min_value:
            self.query_one("#num-error", Static).update(f"Value must be at least {self._min_value}.")
            return
        self.dismiss(val)


class SessionConfigScreen(AtlasScreen):
    """Interactive Session Configuration backed directly by NidsAgentCli.session_config."""

    BREADCRUMB = "Use ATLAS / Session Configuration"
    HELP_SECTION_KEY = "session_config"
    ORIGIN_LABEL = "Session Configuration"

    BINDINGS = [
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def _metrics(self) -> list[tuple[str, str]]:
        snap = self.atlas_app.bridge.get_snapshot()
        return [
            ("Default Model", snap.default_model),
            ("Partition", snap.dataset_label),
            ("Max Steps", str(snap.max_steps)),
            ("Live Trace", "on" if snap.trace_enabled else "off"),
        ]

    def _menu_items(self) -> list[ActionItem | None]:
        c = self.atlas_app.bridge.cli.session_config
        snap = self.atlas_app.bridge.get_snapshot()
        return [
            ActionItem("model_default", "1", "Default Model", f"Active: {snap.default_model}", tag="MODEL"),
            ActionItem("model_planning", "2", "Planning Model", f"Active: {snap.planning_model}" + ("" if c.planning_model_name else " (inherited)"), tag="MODEL"),
            ActionItem("model_worker", "3", "Worker Model", f"Active: {snap.worker_model}" + ("" if c.worker_model_name else " (inherited)"), tag="MODEL"),
            ActionItem("model_synthesis", "4", "Synthesis Model", f"Active: {snap.synthesis_model}" + ("" if c.synthesis_model_name else " (inherited)"), tag="MODEL"),
            ActionItem("model_critic", "5", "Critic Model", f"Active: {snap.critic_model}" + ("" if c.critic_model_name else " (inherited)"), tag="MODEL"),
            None,
            ActionItem("partition", "6", "Select Partition", f"Active: {snap.dataset_label}", tag="DATA"),
            ActionItem("toggle_trace", "7", "Toggle Live Trace", f"Currently: {'on' if snap.trace_enabled else 'off'} (press to toggle)", tag="RUNTIME"),
            ActionItem("max_steps", "8", "Change Max Worker Steps", f"Currently: {snap.max_steps} steps per task", tag="RUNTIME"),
            ActionItem("eval_window", "9", "Change Evaluation Window", f"Currently: {snap.evaluation_window} recent runs", tag="RUNTIME"),
        ]

    def compose(self) -> ComposeResult:
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="session-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="page-heading domain-config"):
                    yield Static("RUNTIME SETTINGS", classes="page-eyebrow")
                    yield Static("Session Configuration", classes="page-title")
                    yield Static(
                        "Changes apply to the active session until you exit ATLAS.",
                        classes="page-subtitle",
                    )
                yield SessionStrip(self._metrics(), id="session-metrics")
                yield Static("MODELS & RUNTIME OPTIONS", classes="eyebrow")
                yield ActionList(self._menu_items(), id="session-menu", classes="compact domain-config")
        yield AtlasFooter([
            ("↑↓", "Select"),
            ("↵", "Edit"),
            ("H", "Help"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def refresh_view(self) -> None:
        super().refresh_view()
        try:
            self.query_one("#session-metrics", SessionStrip).update_metrics(self._metrics())
            self.query_one("#session-menu", ActionList).rebuild(self._menu_items())
        except Exception:
            pass

    def _open_model_picker(self, *, attr: str, role_label: str, current: str, allow_reset: bool) -> None:
        def _on_done(selected: str | None) -> None:
            if selected is None:
                return
            cfg = self.atlas_app.bridge.cli.session_config
            if selected == "__RESET__" and allow_reset:
                setattr(cfg, attr, None)
                self.notify(f"{role_label} reset to default model.")
            else:
                setattr(cfg, attr, selected)
                self.notify(f"{role_label} set to {selected}.")
            self.refresh_view()

        self.app.push_screen(
            ModelPickerModal(role_label=role_label, current_model=current, allow_reset=allow_reset),
            callback=_on_done,
        )

    def handle_action(self, action_id: str) -> None:
        c = self.atlas_app.bridge.cli
        snap = self.atlas_app.bridge.get_snapshot()

        if action_id == "model_default":
            self._open_model_picker(attr="model_name", role_label="Default Model", current=snap.default_model, allow_reset=False)
        elif action_id == "model_planning":
            self._open_model_picker(attr="planning_model_name", role_label="Planning Model", current=snap.planning_model, allow_reset=True)
        elif action_id == "model_worker":
            self._open_model_picker(attr="worker_model_name", role_label="Worker Model", current=snap.worker_model, allow_reset=True)
        elif action_id == "model_synthesis":
            self._open_model_picker(attr="synthesis_model_name", role_label="Synthesis Model", current=snap.synthesis_model, allow_reset=True)
        elif action_id == "model_critic":
            self._open_model_picker(attr="critic_model_name", role_label="Critic Model", current=snap.critic_model, allow_reset=True)
        elif action_id == "partition":
            paths = c._get_available_dataset_paths()

            def _on_part(choice: str | None) -> None:
                if choice is None:
                    return
                if choice == "__CUSTOM__":
                    self.atlas_app.run_in_classic_terminal("_change_dataset_partition")
                else:
                    c.session_config.dataset_name = choice
                    c.session_config.custom_dataset_path = None
                    c.session_config.custom_dataset_config = None
                    self.notify(f"Partition set to {choice}.")
                self.refresh_view()

            self.app.push_screen(PartitionPickerModal(paths, c.session_config.dataset_name), callback=_on_part)
        elif action_id == "toggle_trace":
            c.session_config.trace_enabled = not c.session_config.trace_enabled
            self.notify(f"Live trace {'enabled' if c.session_config.trace_enabled else 'disabled'}.")
            self.refresh_view()
        elif action_id == "max_steps":
            def _on_steps(val: int | None) -> None:
                if val is not None:
                    c.session_config.max_steps = val
                    self.notify(f"Max worker steps set to {val}.")
                    self.refresh_view()

            self.app.push_screen(
                NumberInputModal(
                    title="Max Worker Steps",
                    subtitle="Maximum ReAct reasoning/tool steps per worker task.",
                    current_value=snap.max_steps,
                    min_value=1,
                ),
                callback=_on_steps,
            )
        elif action_id == "eval_window":
            def _on_win(val: int | None) -> None:
                if val is not None:
                    c.session_config.evaluation_window = val
                    self.notify(f"Evaluation window set to {val}.")
                    self.refresh_view()

            self.app.push_screen(
                NumberInputModal(
                    title="Evaluation Window",
                    subtitle="Number of recent runs included in aggregate summaries.",
                    current_value=snap.evaluation_window,
                    min_value=1,
                ),
                callback=_on_win,
            )
