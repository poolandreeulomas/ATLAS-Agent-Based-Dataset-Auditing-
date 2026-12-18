"""Native Modern TUI screens for Full Dataset Auditing & Global/Partition Inspection.

Screens:
    - DatasetHubScreen: pick a curated dataset group (CICIDS2017, UNSW-NB15, ...),
      auto-batch a single large file, or inspect saved dataset audits.
    - LiveDatasetRunScreen: execute a sequential/adaptive multi-partition audit in
      a background worker thread with live partition status table and log streaming.
    - SavedDatasetRunsScreen: browse historical dataset audits from runs/dataset_audits/.
    - DatasetInspectorScreen: two-pane (Tree + Markdown) explorer for Global report,
      Coverage & Impact, Recurring Families/Findings, Contradictions, and
      partition-by-partition drill-down into the full RunInspectorScreen.
"""

from __future__ import annotations

import contextlib
import json
from pathlib import Path
import queue
import time
from typing import Any

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, HorizontalScroll, Vertical
from textual.widgets import Button, DataTable, Markdown, RichLog, Static, TabbedContent, TabPane, Tree

from atlas.data_io.batching.models import BatchingConfig
from atlas.data_io.dataset_config import DatasetConfig, get_dataset_config
from atlas.data_io.dataset_groups import DatasetGroup, discover_dataset_groups
from atlas.paths import resolve_saved_artifact_path
from atlas.runtime.dataset.runtime_artifacts import (
    DatasetRuntimeArtifacts,
    SinglePartitionResult,
    build_dataset_run_path,
    list_dataset_run_dirs,
    load_dataset_run_record,
)
from atlas.ui.tui.dataset_formatters import (
    render_coverage_and_impact_md,
    render_dataset_overview_md,
    render_final_report_md,
    render_global_profile_md,
    render_partition_detail_md,
    render_recurring_families_md,
    render_recurring_findings_md,
    render_synthesis_and_contradictions_md,
)
from atlas.ui.tui.screens.base import AtlasScreen, GradientScroll, GradientVertical
from atlas.ui.tui.screens.runner import _QueueWriter
from atlas.ui.tui.widgets import (
    ActionItem,
    ActionList,
    AtlasFooter,
    AtlasHeader,
    SessionStrip,
    _tokens,
)


def _read_light_dataset_run_meta(run_dir: Path) -> tuple[str, str, str, str, str, str]:
    """Read compact summary columns from dataset_run_record.json."""
    rec_file = run_dir / "dataset_run_record.json"
    dataset = "—"
    status = "—"
    parts = "—"
    stop = "—"
    has_report = "No"
    if rec_file.is_file():
        try:
            raw = json.loads(rec_file.read_text(encoding="utf-8"))
            dataset = str(raw.get("dataset_name") or "—")
            status = str(raw.get("overall_status") or "—")
            comp = int(raw.get("completed_partitions") or 0)
            tot = int(raw.get("total_partitions") or 0)
            staged = raw.get("total_batches_staged")
            parts = f"{comp}/{tot}" + (f" (of {staged})" if staged else "")
            stop = str(raw.get("stop_reason") or "all_completed")
            if raw.get("final_dataset_report") or (run_dir / "final_report" / "final_dataset_report.md").is_file():
                has_report = "Yes"
        except Exception:
            status = "unreadable"
    return (run_dir.name, dataset, status, parts, stop, has_report)


class DatasetHubScreen(AtlasScreen):
    """Dataset selector & hub for grouped full-dataset audits and saved dataset reports."""

    BREADCRUMB = "Use ATLAS / Analyze Dataset / Full Dataset"
    HELP_SECTION_KEY = "analyze_dataset"
    ORIGIN_LABEL = "Full Dataset Hub"

    BINDINGS = [
        Binding("c", "open_config", "Config", show=False),
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(self, *, name: str | None = None) -> None:
        super().__init__(name=name)
        self._groups: list[DatasetGroup] = []

    def _refresh_groups(self) -> None:
        self._groups = discover_dataset_groups()

    def _metrics(self) -> list[tuple[str, str]]:
        snap = self.atlas_app.bridge.get_snapshot()
        saved_count = len(list_dataset_run_dirs(limit=100))
        return [
            ("Dataset Groups", str(len(self._groups))),
            ("Default Model", snap.default_model),
            ("Saved Audits", str(saved_count)),
        ]

    def _menu_items(self) -> list[ActionItem | None]:
        items: list[ActionItem | None] = []
        for idx, grp in enumerate(self._groups, 1):
            key = str(idx) if idx <= 9 else ""
            badge = f"{grp.partition_count} parts · {grp.total_size_mb:.0f} MB"
            items.append(
                ActionItem(
                    f"group:{grp.group_id}",
                    key,
                    grp.display_name,
                    grp.description,
                    badge=badge,
                    tag="RUN",
                )
            )
            items.append(None)

        items.append(
            ActionItem(
                "single_file_batch",
                "S",
                "Single Large File (Auto-Batch)",
                "Profile any single CSV/TSV/Parquet file in streaming and split into sequential, by-class, or stratified batches.",
                tag="RUN",
            )
        )
        items.append(None)
        items.append(
            ActionItem(
                "review_latest_dataset",
                "L",
                "Review Latest Dataset Audit",
                "Inspect global coverage, impact, final dataset report, and drill into each partition.",
                tag="READ-ONLY",
            )
        )
        items.append(None)
        items.append(
            ActionItem(
                "view_saved_datasets",
                "V",
                "View Saved Dataset Audits",
                "Browse historical multi-partition dataset audits stored in runs/dataset_audits/.",
                tag="READ-ONLY",
            )
        )
        return items

    def compose(self) -> ComposeResult:
        self._refresh_groups()
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="dataset-hub-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="page-heading domain-run"):
                    yield Static("MULTI-PARTITION & LARGE SCALE", classes="page-eyebrow")
                    yield Static("Full Dataset Audits", classes="page-title")
                    yield Static(
                        "Run sequential audits across grouped benchmark partitions (CICIDS2017, UNSW-NB15), "
                        "auto-batch oversized files, or inspect unified global reports.",
                        classes="page-subtitle",
                    )
                yield SessionStrip(self._metrics(), id="dataset-hub-metrics")
                yield Static("DATASETS & ACTIONS", classes="eyebrow")
                yield ActionList(self._menu_items(), id="dataset-hub-menu")
        yield AtlasFooter([
            ("↑↓", "Navigate"),
            ("↵", "Open"),
            ("1-9", "Dataset"),
            ("S", "Auto-Batch"),
            ("L", "Latest"),
            ("V", "Saved"),
            ("B", "Back"),
            ("Q", "Quit"),
        ])

    def refresh_view(self) -> None:
        super().refresh_view()
        self._refresh_groups()
        try:
            self.query_one("#dataset-hub-metrics", SessionStrip).update_metrics(self._metrics())
            self.query_one("#dataset-hub-menu", ActionList).rebuild(self._menu_items())
        except Exception:
            pass

    def action_open_config(self) -> None:
        self.atlas_app.open_session_config()

    def handle_action(self, action_id: str) -> None:
        if action_id.startswith("group:"):
            gid = action_id.split(":", 1)[1]
            grp = next((g for g in self._groups if g.group_id == gid), None)
            if grp is None:
                self.notify(f"Dataset group '{gid}' not found.", severity="warning")
                return
            ds_cfg: DatasetConfig | None = None
            if grp.dataset_config_name:
                try:
                    ds_cfg = get_dataset_config(grp.dataset_config_name)
                except KeyError:
                    ds_cfg = None
            self.atlas_app.open_live_dataset_run(
                dataset_name=grp.display_name,
                source_paths=list(grp.partitions),
                dataset_config=ds_cfg,
                enable_batching=False,
            )
        elif action_id == "single_file_batch":
            self.atlas_app.run_in_classic_terminal("_run_full_dataset_flow")
            self.refresh_view()
        elif action_id == "review_latest_dataset":
            runs = list_dataset_run_dirs(limit=1)
            if runs:
                self.atlas_app.open_dataset_inspector(runs[0])
            else:
                self.notify("No saved dataset audits found yet.", severity="warning")
        elif action_id == "view_saved_datasets":
            self.atlas_app.open_saved_dataset_runs()


class LiveDatasetRunScreen(AtlasScreen):
    """Executes run_adaptive_dataset_audit() in a background thread with live partition tracking."""

    BREADCRUMB = "Use ATLAS / Full Dataset / Live Execution"
    HELP_SECTION_KEY = "analyze_dataset"
    ORIGIN_LABEL = "Live Dataset Execution"

    BINDINGS = [
        Binding("s", "start_run", "Start", show=False),
        Binding("d", "cycle_rounds", "Rounds", show=False),
        Binding("c", "toggle_critic", "Critic", show=False),
        Binding("k", "cycle_max_partitions", "Max Parts", show=False),
        Binding("e", "cycle_early_stop", "Early Stop", show=False),
        Binding("o", "open_inspector", "Inspect", show=False),
        Binding("r", "open_report", "Report", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(
        self,
        *,
        dataset_name: str,
        source_paths: list[Path],
        dataset_config: DatasetConfig | None = None,
        batching_config: BatchingConfig | None = None,
        enable_batching: bool = False,
        max_rounds: int = 3,
        enable_critic: bool = True,
        max_batches: int | None = None,
        early_stop_patience: int | None = None,
    ) -> None:
        super().__init__()
        self._dataset_name = dataset_name
        self._source_paths = list(source_paths)
        self._dataset_config = dataset_config
        self._batching_config = batching_config
        self._enable_batching = enable_batching
        self._max_rounds = max(1, int(max_rounds))
        self._enable_critic = bool(enable_critic)
        self._max_batches = max_batches
        self._early_stop_patience = early_stop_patience

        self._state = "ready"  # ready | running | completed | failed
        self._phase_label = "Ready"
        self._start_ts: float | None = None
        self._elapsed_str = "00:00"
        self._completed_count = 0
        self._total_count = len(self._source_paths)
        self._log_queue: queue.Queue[str] = queue.Queue()
        self._completed_run_dir: Path | None = None
        self._error_message: str | None = None
        self._poll_timer = None
        self._row_keys: dict[str, Any] = {}

    def _effective_partition_list(self) -> list[Path]:
        if self._max_batches is not None and self._max_batches > 0:
            return self._source_paths[: self._max_batches]
        return list(self._source_paths)

    def _metrics(self) -> list[tuple[str, str]]:
        status_map = {
            "ready": "○ Ready",
            "running": f"● {self._phase_label}",
            "completed": "✓ Completed",
            "failed": "✕ Failed",
        }
        target_total = len(self._effective_partition_list())
        return [
            ("Dataset", self._dataset_name),
            ("Progress", f"{self._completed_count} / {target_total}"),
            ("Status", status_map.get(self._state, self._state)),
            ("Elapsed", self._elapsed_str),
        ]

    def compose(self) -> ComposeResult:
        yield AtlasHeader(f"Dataset Run · {self._dataset_name}")
        with GradientVertical(classes="runner-shell"):
            yield SessionStrip(self._metrics(), id="ds-runner-metrics")
            with HorizontalScroll(classes="toolbar-row", id="ds-runner-toolbar"):
                yield Button("Inspect Dataset [O]", id="btn-ds-inspect", classes="primary-pill")
                yield Button("View Report [R]", id="btn-ds-report")
                yield Button("▶ Start Run [S]", id="btn-ds-start", classes="primary-pill")
                yield Button("Rounds: 3 [D]", id="btn-ds-rounds")
                yield Button("Critic: ON [C]", id="btn-ds-critic")
                yield Button("Max Parts: ALL [K]", id="btn-ds-maxk")
                yield Button("Early Stop: OFF [E]", id="btn-ds-early")
                yield Button("← Back [B]", id="btn-ds-back")
            yield Static(self._banner_text(), id="ds-runner-banner", classes="status-pill")
            with TabbedContent(id="ds-runner-tabs"):
                with TabPane("Partitions (Live)", id="tab-ds-parts"):
                    yield DataTable(id="ds-parts-table", zebra_stripes=True, cursor_type="row")
                with TabPane("Terminal Log", id="tab-ds-log"):
                    yield RichLog(id="ds-runner-log", highlight=True, markup=False, wrap=True)
        yield AtlasFooter([
            ("S", "Start"),
            ("O", "Inspect"),
            ("R", "Report"),
            ("D", "Rounds"),
            ("K", "Max Parts"),
            ("B", "Back"),
        ], id="ds-runner-footer")

    def on_mount(self) -> None:
        self._ensure_backdrop()
        table = self.query_one("#ds-parts-table", DataTable)
        table.add_columns("#", "Partition", "Size", "Status", "Findings", "Duration", "Detail")
        self._populate_ready_table()
        self._sync_controls()
        self.call_after_refresh(self._focus_start)

    def _focus_start(self) -> None:
        try:
            self.query_one("#btn-ds-start", Button).focus(scroll_visible=False)
        except Exception:
            pass

    def _populate_ready_table(self) -> None:
        table = self.query_one("#ds-parts-table", DataTable)
        table.clear()
        self._row_keys.clear()
        active_paths = self._effective_partition_list()
        for idx, p in enumerate(active_paths, 1):
            size_mb = f"{p.stat().st_size / (1024 * 1024):.1f} MB" if p.is_file() else "—"
            rk = table.add_row(str(idx), p.name, size_mb, "○ pending", "—", "—", "Queued")
            self._row_keys[p.name] = rk
        self._total_count = len(active_paths)

    def _banner_text(self) -> Text:
        tok = _tokens()
        t = Text()
        if self._state == "ready":
            t.append("○ READY  ", style=f"bold {tok['accent']}")
            t.append(
                f"Will audit {len(self._effective_partition_list())} partition(s) sequentially, "
                "extract partition memories, build cross-partition coverage, and synthesize the Final Dataset Report. "
                "Press S to start.",
                style=tok["fg_soft"],
            )
        elif self._state == "running":
            t.append("● RUNNING  ", style=f"bold {tok['accent']}")
            t.append(
                f"{self._phase_label} — {self._completed_count}/{self._total_count} partitions completed…",
                style=tok["fg_soft"],
            )
        elif self._state == "completed":
            name = self._completed_run_dir.name if self._completed_run_dir else "run"
            t.append("✓ COMPLETED  ", style=f"bold {tok['ok']}")
            t.append(
                f"Saved to {name}. Press O to inspect Global & Partitions, or R to open the Final Dataset Report.",
                style=tok["fg_soft"],
            )
        else:
            t.append("✕ FAILED  ", style="bold #F87171")
            t.append(self._error_message or "Dataset execution failed.", style=tok["fg_soft"])
        return t

    def _sync_controls(self) -> None:
        running = self._state == "running"
        completed = self._state == "completed" and self._completed_run_dir is not None
        btn_start = self.query_one("#btn-ds-start", Button)
        btn_rounds = self.query_one("#btn-ds-rounds", Button)
        btn_critic = self.query_one("#btn-ds-critic", Button)
        btn_maxk = self.query_one("#btn-ds-maxk", Button)
        btn_early = self.query_one("#btn-ds-early", Button)
        btn_inspect = self.query_one("#btn-ds-inspect", Button)
        btn_report = self.query_one("#btn-ds-report", Button)

        btn_inspect.display = completed
        btn_report.display = completed

        btn_start.disabled = running
        btn_start.label = "Running…" if running else ("↻ Run Again [S]" if self._state != "ready" else "▶ Start Run [S]")
        if completed:
            btn_start.remove_class("primary-pill")
        else:
            btn_start.add_class("primary-pill")

        # Hide pre-run config buttons once completed so Inspect/Report stay front-and-center
        for btn in (btn_rounds, btn_critic, btn_maxk, btn_early):
            btn.display = not completed
            btn.disabled = running
        btn_rounds.label = f"Rounds: {self._max_rounds} [D]"
        btn_critic.label = f"Critic: {'ON' if self._enable_critic else 'OFF'} [C]"
        btn_maxk.label = f"Max Parts: {self._max_batches or 'ALL'} [K]"
        btn_early.label = f"Early Stop: {self._early_stop_patience or 'OFF'} [E]"

        self.query_one("#ds-runner-metrics", SessionStrip).update_metrics(self._metrics())
        self.query_one("#ds-runner-banner", Static).update(self._banner_text())

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-ds-start":
            self.action_start_run()
        elif bid == "btn-ds-rounds":
            self.action_cycle_rounds()
        elif bid == "btn-ds-critic":
            self.action_toggle_critic()
        elif bid == "btn-ds-maxk":
            self.action_cycle_max_partitions()
        elif bid == "btn-ds-early":
            self.action_cycle_early_stop()
        elif bid == "btn-ds-inspect":
            self.action_open_inspector()
        elif bid == "btn-ds-report":
            self.action_open_report()
        elif bid == "btn-ds-back":
            self.action_go_back()

    def action_cycle_rounds(self) -> None:
        if self._state == "running":
            return
        order = [1, 2, 3]
        self._max_rounds = order[(order.index(self._max_rounds) + 1) % len(order)] if self._max_rounds in order else 3
        self._sync_controls()

    def action_toggle_critic(self) -> None:
        if self._state == "running":
            return
        self._enable_critic = not self._enable_critic
        self._sync_controls()

    def action_cycle_max_partitions(self) -> None:
        if self._state == "running":
            return
        n = len(self._source_paths)
        options: list[int | None] = [None] + [k for k in (1, 2, 3, 4, 5) if k < n]
        if self._max_batches in options:
            self._max_batches = options[(options.index(self._max_batches) + 1) % len(options)]
        else:
            self._max_batches = options[0]
        self._populate_ready_table()
        self._sync_controls()

    def action_cycle_early_stop(self) -> None:
        if self._state == "running":
            return
        options: list[int | None] = [None, 1, 2]
        if self._early_stop_patience in options:
            self._early_stop_patience = options[(options.index(self._early_stop_patience) + 1) % len(options)]
        else:
            self._early_stop_patience = None
        self._sync_controls()

    def action_go_back(self) -> None:
        if self._state == "running":
            self.notify("Wait for the dataset run to finish before leaving.", severity="warning")
            return
        super().action_go_back()

    def action_open_inspector(self) -> None:
        if self._completed_run_dir is not None:
            self.atlas_app.open_dataset_inspector(self._completed_run_dir)

    def action_open_report(self) -> None:
        if self._completed_run_dir is not None:
            self.atlas_app.open_dataset_inspector(self._completed_run_dir, initial_node="global:report")

    def action_start_run(self) -> None:
        if self._state == "running":
            return
        self._state = "running"
        self._phase_label = "Starting…"
        self._start_ts = time.monotonic()
        self._elapsed_str = "00:00"
        self._completed_count = 0
        self._error_message = None
        self._completed_run_dir = None
        self._populate_ready_table()
        self.query_one("#ds-runner-log", RichLog).clear()
        self._sync_controls()

        if self._poll_timer is None:
            self._poll_timer = self.set_interval(0.25, self._poll_progress)
        self._execute_dataset_worker()

    def _on_partition_event(self, event: str, pid: str, info: dict[str, Any]) -> None:
        self.app.call_from_thread(self._apply_partition_event, event, pid, info)

    def _apply_partition_event(self, event: str, pid: str, info: dict[str, Any]) -> None:
        table = self.query_one("#ds-parts-table", DataTable)
        rk = self._row_keys.get(pid)
        if rk is None and event in {"start", "completed", "failed"}:
            rk = table.add_row(str(len(self._row_keys) + 1), pid, "—", "○ pending", "—", "—", "")
            self._row_keys[pid] = rk

        cols = list(table.columns.keys())
        if event == "start" and rk is not None:
            mode = info.get("mode", "regular")
            attempt = info.get("attempt", 1)
            self._phase_label = f"Auditing {pid[:24]}"
            table.update_cell(rk, cols[3], "● running")
            table.update_cell(rk, cols[6], f"Phase 3A ({mode}, attempt {attempt})")
        elif event == "phase":
            phase = str(info.get("phase") or "")
            if phase == "partition_memory" and rk is not None:
                self._phase_label = "Extracting memory"
                table.update_cell(rk, cols[6], "Partition Memory Extractor…")
            elif phase == "coverage_builder":
                self._phase_label = "Coverage Builder"
            elif phase == "dataset_merger":
                self._phase_label = "Dataset Merger"
        elif event == "completed" and rk is not None:
            self._completed_count = int(info.get("completed") or (self._completed_count + 1))
            dur = float(info.get("duration_seconds") or 0.0)
            dur_str = f"{int(dur // 60)}m {int(dur % 60):02d}s" if dur >= 60 else f"{int(dur)}s"
            fc = str(info.get("findings_count", "—"))
            table.update_cell(rk, cols[3], "✓ done")
            table.update_cell(rk, cols[4], fc)
            table.update_cell(rk, cols[5], dur_str)
            table.update_cell(rk, cols[6], "Completed")
        elif event == "failed" and rk is not None:
            err = str(info.get("error") or "Failed")[:60]
            table.update_cell(rk, cols[3], "✕ failed")
            table.update_cell(rk, cols[6], err)
        elif event == "saturation_stop":
            self._phase_label = "Saturation reached"
        self._sync_controls()

    @work(thread=True, exclusive=True)
    def _execute_dataset_worker(self) -> None:
        from atlas.batch import build_phase3a_llm_callables
        from atlas.runtime.dataset.pipeline import run_adaptive_dataset_audit

        cli = self.atlas_app.bridge.cli
        model_name = cli.session_config.model_name
        component_model_names = cli._build_phase3a_component_model_names()

        writer = _QueueWriter(self._log_queue)
        try:
            with contextlib.redirect_stdout(writer), contextlib.redirect_stderr(writer):
                artifacts = run_adaptive_dataset_audit(
                    list(self._source_paths),
                    dataset_name=self._dataset_name,
                    dataset_config=self._dataset_config,
                    batching_config=self._batching_config,
                    enable_batching=self._enable_batching,
                    max_batches=self._max_batches,
                    early_stop_patience=self._early_stop_patience,
                    max_retries=1,
                    model_name=model_name,
                    max_rounds=self._max_rounds,
                    enable_critic=self._enable_critic,
                    component_model_names=component_model_names,
                    caller_mode="tui",
                    llm_callables=build_phase3a_llm_callables(model_name, 0.0, component_model_names),
                    on_partition_event=self._on_partition_event,
                )
            run_dir = build_dataset_run_path(artifacts.run_id)
            writer.flush()
            self.app.call_from_thread(self._on_run_finished, run_dir, None)
        except Exception as exc:  # noqa: BLE001
            writer.flush()
            self.app.call_from_thread(self._on_run_finished, None, str(exc))

    def _poll_progress(self) -> None:
        if self._state == "running" and self._start_ts is not None:
            secs = int(time.monotonic() - self._start_ts)
            self._elapsed_str = f"{secs // 60:02d}:{secs % 60:02d}"
            try:
                self.query_one("#ds-runner-metrics", SessionStrip).update_metrics(self._metrics())
            except Exception:
                pass
        log_widget = self.query_one("#ds-runner-log", RichLog)
        flushed = 0
        while flushed < 200:
            try:
                line = self._log_queue.get_nowait()
            except queue.Empty:
                break
            log_widget.write(line)
            flushed += 1

    def _on_run_finished(self, run_dir: Path | None, error: str | None) -> None:
        self._poll_progress()
        if error is None and run_dir is not None:
            self._state = "completed"
            self._completed_run_dir = run_dir
        else:
            self._state = "failed"
            self._error_message = error or "Unknown error"
        self._sync_controls()
        if self._state == "completed":
            try:
                self.query_one("#ds-runner-toolbar", HorizontalScroll).scroll_home(animate=False)
                self.query_one("#btn-ds-inspect", Button).focus(scroll_visible=False)
            except Exception:
                pass


class SavedDatasetRunsScreen(AtlasScreen):
    """Read-only table of persisted multi-partition dataset audits."""

    BREADCRUMB = "Use ATLAS / Full Dataset / Saved Audits"
    HELP_SECTION_KEY = "analyze_dataset"
    ORIGIN_LABEL = "Saved Dataset Audits"

    BINDINGS = [
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(self, *, log_dir: Path | None = None) -> None:
        super().__init__()
        self._log_dir = log_dir
        self._run_dirs: list[Path] = []

    def compose(self) -> ComposeResult:
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="saved-ds-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="page-heading domain-safe"):
                    yield Static("DATASET AUDIT HISTORY", classes="page-eyebrow")
                    yield Static("Saved Dataset Audits", classes="page-title")
                    yield Static(
                        "Read-only inspection of multi-partition dataset audits (zero LLM cost). Press Enter to open.",
                        classes="page-subtitle",
                    )
                yield DataTable(id="saved-ds-table", zebra_stripes=True, cursor_type="row")
                yield Static("", id="saved-ds-empty", classes="status-pill")
        yield AtlasFooter([
            ("↑↓", "Select"),
            ("↵", "Inspect"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def on_mount(self) -> None:
        self._load_table()
        super().on_mount()

    def _load_table(self) -> None:
        table = self.query_one("#saved-ds-table", DataTable)
        empty = self.query_one("#saved-ds-empty", Static)
        table.clear(columns=True)
        table.add_columns("Run ID", "Dataset", "Status", "Partitions", "Stop Reason", "Final Report")
        self._run_dirs = list_dataset_run_dirs(log_dir=self._log_dir, limit=100)
        if not self._run_dirs:
            table.display = False
            empty.display = True
            empty.update("No saved dataset audits found yet. Run a Full Dataset audit first.")
            return
        table.display = True
        empty.display = False
        for rdir in self._run_dirs:
            table.add_row(*_read_light_dataset_run_meta(rdir))
        table.focus(scroll_visible=False)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        idx = event.cursor_row
        if 0 <= idx < len(self._run_dirs):
            self.atlas_app.open_dataset_inspector(self._run_dirs[idx])


class DatasetInspectorScreen(AtlasScreen):
    """Two-pane (Tree + Markdown) inspector for Global Dataset Report & Partition Drill-Down."""

    BREADCRUMB = "Use ATLAS / Dataset Inspector"
    HELP_SECTION_KEY = "analyze_dataset"
    ORIGIN_LABEL = "Dataset Inspector"

    BINDINGS = [
        Binding("i", "open_partition_inspector", "Open Partition", show=False),
        Binding("r", "show_full_report", "Full Report", show=False),
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(self, run_dir: Path, *, initial_node: str = "global:overview") -> None:
        super().__init__()
        self._run_dir = Path(run_dir)
        self._initial_node = initial_node
        self._artifacts: DatasetRuntimeArtifacts | None = None
        self._selected_partition_run_dir: Path | None = None
        self._partition_by_key: dict[str, SinglePartitionResult] = {}

    def compose(self) -> ComposeResult:
        yield AtlasHeader(f"Dataset Inspector · {self._run_dir.name}")
        with Horizontal(classes="split-layout"):
            with Vertical(classes="sidebar-pane domain-safe inspector-side"):
                yield Static("GLOBAL & PARTITIONS", classes="sidebar-title")
                yield Tree(self._run_dir.name, id="ds-inspector-tree")
            with GradientScroll(classes="content-pane", id="ds-inspector-scroll"):
                with Vertical(classes="reading-column wide"):
                    yield Static("", classes="status-pill domain-debug", id="ds-inspector-pill")
                    with HorizontalScroll(classes="toolbar-row", id="ds-inspector-toolbar"):
                        yield Button("Overview", id="btn-view-overview", classes="primary-pill")
                        yield Button("Coverage & Impact", id="btn-view-coverage")
                        yield Button("Full Report [R]", id="btn-view-report")
                        yield Button("Open Partition Inspector [I]", id="btn-open-part-insp")
                    with Vertical(classes="reading-card domain-safe", id="ds-inspector-card"):
                        yield Markdown("", id="ds-inspector-md")
        yield AtlasFooter([
            ("↑↓", "Browse"),
            ("↵", "Open"),
            ("R", "Full Report"),
            ("I", "Partition Inspector"),
            ("B", "Back"),
            ("W", "Welcome"),
        ])

    def on_mount(self) -> None:
        self._ensure_backdrop()
        try:
            self._artifacts = load_dataset_run_record(self._run_dir)
        except Exception as exc:
            self.query_one("#ds-inspector-md", Markdown).update(f"# Error loading run\n\n`{exc}`")
            return
        self._build_tree()
        self._show_node(self._initial_node)
        self.query_one("#ds-inspector-tree", Tree).focus(scroll_visible=False)

    def _build_tree(self) -> None:
        assert self._artifacts is not None
        tree = self.query_one("#ds-inspector-tree", Tree)
        tree.clear()
        tree.root.label = f"{self._artifacts.dataset_name}"
        tree.root.expand()

        global_node = tree.root.add("Global Synthesis", expand=True)
        global_node.add_leaf("Overview & Summary", data="global:overview")
        global_node.add_leaf("Final Dataset Report (Full)", data="global:report")
        global_node.add_leaf("Coverage Matrix & Impact", data="global:coverage")
        global_node.add_leaf("Recurring Artifact Families", data="global:families")
        global_node.add_leaf("Recurring Findings", data="global:findings")
        global_node.add_leaf("Synthesis & Contradictions", data="global:contradictions")
        if self._artifacts.global_profile_path:
            global_node.add_leaf("Global Streaming Profile", data="global:profile")

        parts_node = tree.root.add(
            f"Partitions ({self._artifacts.completed_partitions}/{self._artifacts.total_partitions})",
            expand=True,
        )
        self._partition_by_key.clear()
        # Keep the latest entry per partition (in case a partition was retried)
        latest_by_name: dict[str, SinglePartitionResult] = {}
        for pr in self._artifacts.partition_results:
            latest_by_name[pr.partition_name] = pr
        for idx, (pname, pr) in enumerate(latest_by_name.items()):
            key = f"part:{idx}"
            self._partition_by_key[key] = pr
            icon = "✓" if pr.status == "completed" else ("✕" if pr.status == "failed" else "○")
            short = pname if len(pname) <= 30 else pname[:27] + "…"
            parts_node.add_leaf(f"{icon} {short}", data=key)

    def _show_node(self, node_key: str) -> None:
        if self._artifacts is None:
            return
        self._selected_partition_run_dir = None
        pill = self.query_one("#ds-inspector-pill", Static)
        md_widget = self.query_one("#ds-inspector-md", Markdown)
        btn_part = self.query_one("#btn-open-part-insp", Button)

        if node_key == "global:overview":
            pill.update("GLOBAL · Executive overview, run telemetry & final recommendation.")
            md = render_dataset_overview_md(self._artifacts, self._run_dir)
        elif node_key == "global:report":
            pill.update("GLOBAL · Full Final Dataset Report generated by the Dataset Merger.")
            md = render_final_report_md(self._artifacts, self._run_dir)
        elif node_key == "global:coverage":
            pill.update("GLOBAL · Deterministic cross-partition coverage (k/N) & per-partition risk/impact.")
            md = render_coverage_and_impact_md(self._artifacts)
        elif node_key == "global:families":
            pill.update("GLOBAL · Recurring artifact families with severity/impact across partitions.")
            md = render_recurring_families_md(self._artifacts)
        elif node_key == "global:findings":
            pill.update("GLOBAL · Recurring canonical findings and consistency notes.")
            md = render_recurring_findings_md(self._artifacts)
        elif node_key == "global:contradictions":
            pill.update("GLOBAL · Cross-partition synthesis narrative & explicit contradictions.")
            md = render_synthesis_and_contradictions_md(self._artifacts)
        elif node_key == "global:profile":
            pill.update("GLOBAL · Capa 0 streaming profile (0 LLM calls, full-dataset statistics).")
            md = render_global_profile_md(self._artifacts)
        elif node_key in self._partition_by_key:
            pr = self._partition_by_key[node_key]
            if pr.partition_run_dir:
                resolved = resolve_saved_artifact_path(pr.partition_run_dir)
                if resolved.is_dir():
                    self._selected_partition_run_dir = resolved
            pill.update(
                f"PARTITION · {pr.partition_name} "
                + ("(press I to inspect rounds, hypotheses & workers)" if self._selected_partition_run_dir else "")
            )
            md = render_partition_detail_md(pr, self._run_dir)
        else:
            return

        btn_part.display = self._selected_partition_run_dir is not None
        md_widget.update(md)
        try:
            self.query_one("#ds-inspector-scroll", GradientScroll).scroll_home(animate=False)
        except Exception:
            pass

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        if isinstance(event.node.data, str):
            self._show_node(event.node.data)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-view-overview":
            self._show_node("global:overview")
        elif bid == "btn-view-coverage":
            self._show_node("global:coverage")
        elif bid == "btn-view-report":
            self._show_node("global:report")
        elif bid == "btn-open-part-insp":
            self.action_open_partition_inspector()

    def action_show_full_report(self) -> None:
        self._show_node("global:report")

    def action_open_partition_inspector(self) -> None:
        if self._selected_partition_run_dir is not None:
            self.atlas_app.open_run_inspector(self._selected_partition_run_dir, initial_view="overview")
        else:
            self.notify("Select a partition with a linked trace to open its Run Inspector.", severity="information")
