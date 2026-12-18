"""Live partition execution screen with background thread & event_stream.jsonl tailing (Phase 4)."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import queue
import time
from typing import Any

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, RichLog, Static, TabbedContent, TabPane

from atlas.ui.tui.screens.base import AtlasScreen, GradientVertical
from atlas.ui.tui.widgets import AtlasFooter, AtlasHeader, SessionStrip, _tokens
from atlas.runtime.partition.runtime_artifacts import (
    ensure_phase3a_runtime_runs_dir,
    list_phase3a_runtime_run_dirs,
)


_MODE_LABELS = {
    "full_batch": "Full Partition Audit",
    "full_round": "Full Round",
    "cognitive_only": "Only Cognitive Chain",
    "cognitive_workers": "Workers (Execution Only)",
}


class _QueueWriter(io.TextIOBase):
    """Thread-safe stream forwarding stdout/stderr lines into a queue."""

    def __init__(self, target: queue.Queue[str]) -> None:
        self._target = target
        self._buf = ""

    def write(self, s: str) -> int:
        if not s:
            return 0
        self._buf += s
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            self._target.put(line)
        return len(s)

    def flush(self) -> None:
        if self._buf:
            self._target.put(self._buf)
            self._buf = ""


class LiveRunScreen(AtlasScreen):
    """Executes run_phase3a_batch() in a worker thread while tailing event_stream.jsonl."""

    BREADCRUMB = "Use ATLAS / Live Execution"
    HELP_SECTION_KEY = "run_partition"
    ORIGIN_LABEL = "Live Execution"

    BINDINGS = [
        Binding("s,enter", "start_run", "Start", show=False),
        Binding("n", "toggle_neighborhood", "Neighborhood", show=False),
        Binding("o", "open_inspector", "Inspect", show=False),
        Binding("r", "open_report", "Report", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(self, execution_mode: str = "full_batch") -> None:
        super().__init__()
        self._execution_mode = execution_mode
        self._mode_label = _MODE_LABELS.get(execution_mode, execution_mode)
        self._enable_neighborhood = True
        self._state = "ready"  # ready | running | completed | failed
        self._start_ts: float | None = None
        self._elapsed_str = "00:00"
        self._existing_run_names: set[str] = set()
        self._tracked_event_file: Path | None = None
        self._event_offset: int = 0
        self._event_count: int = 0
        self._log_queue: queue.Queue[str] = queue.Queue()
        self._completed_run_dir: Path | None = None
        self._error_message: str | None = None
        self._poll_timer = None

    def _metrics(self) -> list[tuple[str, str]]:
        snap = self.atlas_app.bridge.get_snapshot()
        status_map = {
            "ready": "○ Ready",
            "running": "● Running…",
            "completed": "✓ Completed",
            "failed": "✕ Failed",
        }
        return [
            ("Mode", self._mode_label),
            ("Partition", snap.dataset_label),
            ("Status", status_map.get(self._state, self._state)),
            ("Elapsed", self._elapsed_str),
        ]

    def compose(self) -> ComposeResult:
        yield AtlasHeader(f"Live Run · {self._mode_label}")
        with GradientVertical(classes="runner-shell"):
            yield SessionStrip(self._metrics(), id="runner-metrics")
            with Horizontal(classes="toolbar-row", id="runner-toolbar"):
                yield Button("▶ Start Run [S]", id="btn-start", classes="primary-pill")
                yield Button("Neighborhood: ON [N]", id="btn-neighborhood")
                yield Button("Inspect Run [O]", id="btn-inspect")
                yield Button("View Report [R]", id="btn-report")
                yield Button("← Back [B]", id="btn-back")
            yield Static(self._banner_text(), id="runner-banner", classes="status-pill")
            with TabbedContent(id="runner-tabs"):
                with TabPane("Events (Live)", id="tab-events"):
                    yield DataTable(id="events-table", zebra_stripes=True, cursor_type="row")
                with TabPane("Terminal Log", id="tab-log"):
                    yield RichLog(id="runner-log", highlight=True, markup=False, wrap=True)
        yield AtlasFooter([
            ("S", "Start"),
            ("N", "Neighborhood"),
            ("O", "Inspect"),
            ("R", "Report"),
            ("B", "Back"),
            ("W", "Welcome"),
        ], id="runner-footer")

    def on_mount(self) -> None:
        self._ensure_backdrop()
        table = self.query_one("#events-table", DataTable)
        table.add_columns("#", "Time", "Round", "Event", "Detail")
        self._sync_controls()
        self.call_after_refresh(self._focus_start)

    def _focus_start(self) -> None:
        try:
            self.query_one("#btn-start", Button).focus(scroll_visible=False)
        except Exception:
            pass

    def _banner_text(self) -> Text:
        tok = _tokens()
        t = Text()
        if self._state == "ready":
            t.append("○ READY  ", style=f"bold {tok['accent']}")
            t.append("Press S (or click Start Run) to launch execution. Events will stream live below.", style=tok["fg_soft"])
        elif self._state == "running":
            t.append("● RUNNING  ", style=f"bold {tok['accent']}")
            t.append(f"Streaming runtime events ({self._event_count} received)…", style=tok["fg_soft"])
        elif self._state == "completed":
            name = self._completed_run_dir.name if self._completed_run_dir else "run"
            t.append("✓ COMPLETED  ", style=f"bold {tok['ok']}")
            t.append(f"Saved to {name}. Press O to inspect or R to open the report.", style=tok["fg_soft"])
        else:
            t.append("✕ FAILED  ", style="bold #F87171")
            t.append(self._error_message or "Execution failed.", style=tok["fg_soft"])
        return t

    def _sync_controls(self) -> None:
        btn_start = self.query_one("#btn-start", Button)
        btn_nb = self.query_one("#btn-neighborhood", Button)
        btn_inspect = self.query_one("#btn-inspect", Button)
        btn_report = self.query_one("#btn-report", Button)

        btn_start.disabled = self._state == "running"
        btn_start.label = "Running…" if self._state == "running" else ("↻ Run Again [S]" if self._state != "ready" else "▶ Start Run [S]")
        btn_nb.disabled = self._state == "running"
        btn_nb.label = f"Neighborhood: {'ON' if self._enable_neighborhood else 'OFF'} [N]"
        can_inspect = self._state == "completed" and self._completed_run_dir is not None
        btn_inspect.display = can_inspect
        btn_report.display = can_inspect

        self.query_one("#runner-metrics", SessionStrip).update_metrics(self._metrics())
        self.query_one("#runner-banner", Static).update(self._banner_text())

    def action_toggle_neighborhood(self) -> None:
        if self._state == "running":
            return
        self._enable_neighborhood = not self._enable_neighborhood
        self._sync_controls()

    def action_start_run(self) -> None:
        if self._state == "running":
            return
        self._state = "running"
        self._start_ts = time.monotonic()
        self._elapsed_str = "00:00"
        self._error_message = None
        self._completed_run_dir = None
        self._tracked_event_file = None
        self._event_offset = 0
        self._event_count = 0
        self.query_one("#events-table", DataTable).clear()
        self.query_one("#runner-log", RichLog).clear()

        try:
            self._existing_run_names = {p.name for p in list_phase3a_runtime_run_dirs(limit=100)}
        except Exception:
            self._existing_run_names = set()

        self._sync_controls()
        if self._poll_timer is None:
            self._poll_timer = self.set_interval(0.25, self._poll_progress)
        self._execute_batch_worker()

    @work(thread=True, exclusive=True)
    def _execute_batch_worker(self) -> None:
        from atlas.batch import build_phase3a_llm_callables
        from atlas.runtime.partition.orchestrator import run_phase3a_batch

        cli = self.atlas_app.bridge.cli
        dataset_path = cli._get_selected_dataset_path()
        dataset_config = cli._get_selected_dataset_config()
        model_name = cli.session_config.model_name
        component_model_names = cli._build_phase3a_component_model_names()
        max_rounds = 3 if self._execution_mode == "full_batch" else 1
        enable_critic = self._execution_mode in {"full_round", "full_batch"}

        prev_nb = os.environ.get("PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS")
        cli.session_config.enable_neighborhood_consistency_analysis = self._enable_neighborhood
        os.environ["PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS"] = "1" if self._enable_neighborhood else "0"

        writer = _QueueWriter(self._log_queue)
        try:
            with contextlib.redirect_stdout(writer), contextlib.redirect_stderr(writer):
                bundle = run_phase3a_batch(
                    dataset_path,
                    dataset_config=dataset_config,
                    model_name=model_name,
                    max_rounds=max_rounds,
                    execution_mode=self._execution_mode,
                    enable_critic=enable_critic,
                    caller_mode="cli",
                    llm_callables=build_phase3a_llm_callables(model_name, 0.0, component_model_names),
                    component_model_names=component_model_names,
                )
            writer.flush()
            self.app.call_from_thread(self._on_run_finished, bundle, None)
        except Exception as exc:  # noqa: BLE001
            writer.flush()
            self.app.call_from_thread(self._on_run_finished, None, str(exc))
        finally:
            if prev_nb is None:
                os.environ.pop("PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS", None)
            else:
                os.environ["PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS"] = prev_nb

    def _poll_progress(self) -> None:
        if self._state == "running" and self._start_ts is not None:
            secs = int(time.monotonic() - self._start_ts)
            self._elapsed_str = f"{secs // 60:02d}:{secs % 60:02d}"

        # Flush captured stdout/stderr lines
        log_widget = self.query_one("#runner-log", RichLog)
        flushed = 0
        while flushed < 50:
            try:
                line = self._log_queue.get_nowait()
            except queue.Empty:
                break
            log_widget.write(line)
            flushed += 1

        # Discover newly created event_stream.jsonl
        if self._tracked_event_file is None and self._state == "running":
            try:
                runs_dir = ensure_phase3a_runtime_runs_dir()
                for candidate in sorted(runs_dir.iterdir(), key=lambda p: p.name, reverse=True):
                    if candidate.is_dir() and candidate.name not in self._existing_run_names:
                        ev_path = candidate / "event_stream.jsonl"
                        if ev_path.is_file():
                            self._tracked_event_file = ev_path
                            break
            except Exception:
                pass

        # Tail event_stream.jsonl
        if self._tracked_event_file is not None and self._tracked_event_file.is_file():
            try:
                with self._tracked_event_file.open("r", encoding="utf-8") as fh:
                    fh.seek(self._event_offset)
                    new_lines = fh.readlines()
                    self._event_offset = fh.tell()
                table = self.query_one("#events-table", DataTable)
                for raw in new_lines:
                    stripped = raw.strip()
                    if not stripped:
                        continue
                    try:
                        ev = json.loads(stripped)
                    except json.JSONDecodeError:
                        continue
                    self._event_count += 1
                    ts = str(ev.get("timestamp", "") or "")[-8:]
                    rnd = str(ev.get("round_index", ev.get("round", "—")))
                    ev_type = str(ev.get("event_type", ev.get("stage", ev.get("type", "event"))))
                    detail = str(
                        ev.get("message")
                        or ev.get("component")
                        or ev.get("status")
                        or ev.get("summary")
                        or ""
                    )[:80]
                    table.add_row(str(self._event_count), ts, rnd, ev_type, detail)
                if new_lines and table.row_count > 0:
                    table.move_cursor(row=table.row_count - 1)
            except Exception:
                pass

        if self._state == "running":
            self.query_one("#runner-metrics", SessionStrip).update_metrics(self._metrics())
            self.query_one("#runner-banner", Static).update(self._banner_text())

    def _on_run_finished(self, bundle: dict[str, Any] | None, error: str | None) -> None:
        self._poll_progress()
        if error is not None:
            self._state = "failed"
            self._error_message = error
        else:
            self._state = "completed"
            cli = self.atlas_app.bridge.cli
            run_dir: Path | None = None
            if bundle:
                comp_path = str(bundle.get("artifact_paths", {}).get("component_run_path", "") or "").strip()
                if comp_path:
                    run_dir = Path(comp_path).parent
                try:
                    ctx = cli._build_phase3a_runtime_run_context(bundle)
                    cli._last_phase3a_runtime_run = ctx
                    cli._selected_phase3a_runtime_run = ctx
                except Exception:
                    pass
            self._completed_run_dir = run_dir
        self._sync_controls()

    def action_open_inspector(self) -> None:
        if self._completed_run_dir is not None:
            self.atlas_app.open_run_inspector(self._completed_run_dir, initial_view="overview")

    def action_open_report(self) -> None:
        if self._completed_run_dir is not None:
            self.atlas_app.open_run_inspector(self._completed_run_dir, initial_view="report")

    def action_go_back(self) -> None:
        if self._state == "running":
            self.notify("Wait for the current run to finish before leaving.", severity="warning")
            return
        super().action_go_back()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-start":
            self.action_start_run()
        elif bid == "btn-neighborhood":
            self.action_toggle_neighborhood()
        elif bid == "btn-inspect":
            self.action_open_inspector()
        elif bid == "btn-report":
            self.action_open_report()
        elif bid == "btn-back":
            self.action_go_back()
