"""Saved runs browser and two-pane Run Inspector with full classic-CLI debugging parity."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, HorizontalScroll, Vertical, VerticalScroll
from textual.widgets import Button, DataTable, Markdown, Static, Tree
from textual.widgets.tree import TreeNode

from atlas.ui.tui.inspector_formatters import (
    format_json_block,
    format_text_block,
    get_component_subviews,
    get_stage_guide,
    get_worker_traces,
    render_batch_ledger_md,
    render_component_subview,
    render_event_stream_md,
    render_hypothesis_lineage_md,
    render_round_overview_md,
    render_runtime_overview_md,
    render_state_evolution_md,
    render_technical_details_md,
    render_worker_step_md,
)
from atlas.components.aggregation.runtime_artifacts import list_aggregation_run_dirs, load_aggregation_bundle
from atlas.components.critic.runtime_artifacts import list_critic_run_dirs, load_critic_bundle
from atlas.components.hypothesis_ranking.runtime_artifacts import (
    list_hypothesis_ranking_run_dirs,
    load_hypothesis_ranking_bundle,
)
from atlas.paths import resolve_saved_artifact_path
from atlas.ui.tui.screens.base import AtlasScreen, GradientScroll
from atlas.ui.tui.widgets import AtlasFooter, AtlasHeader, _tokens
from atlas.components.investigation_analysis.runtime_artifacts import load_investigation_analysis_bundle
from atlas.runtime.partition.context_builder import build_round_snapshot
from atlas.runtime.partition.inter_hypothesis_aggregation import (
    list_inter_hypothesis_run_dirs,
    load_inter_hypothesis_bundle,
)
from atlas.runtime.partition.runtime_artifacts import (
    list_phase3a_runtime_run_dirs,
    load_phase3a_runtime_bundle,
)
from atlas.components.planner.runtime_artifacts import list_planner_run_dirs, load_planner_bundle
from atlas.components.router.runtime_artifacts import list_router_run_dirs, load_router_bundle
from atlas.components.state_manager.runtime_artifacts import (
    list_state_manager_run_dirs,
    load_state_manager_bundle,
)
from atlas.components.worker.runtime_artifacts import list_worker_run_dirs, load_worker_bundle


def _read_light_run_meta(run_dir: Path) -> tuple[str, str, str, str, str]:
    """Read compact metadata from component_run.json without loading the full ledger."""
    comp_file = run_dir / "component_run.json"
    mode = "—"
    dataset = "—"
    status = "—"
    rounds = "—"
    if comp_file.is_file():
        try:
            data = json.loads(comp_file.read_text(encoding="utf-8"))
            mode = str(data.get("execution_mode", "—"))
            raw_ds = str(data.get("dataset_path", data.get("dataset_name", "—")))
            dataset = Path(raw_ds).name if raw_ds not in {"", "—"} else "—"
            status = str(data.get("final_status") or data.get("status") or "—")
            rounds = str(data.get("round_count", "—"))
        except Exception:
            status = "unreadable"
    return (run_dir.name, mode, dataset, status, rounds)


def _find_report_paths(bundle: dict[str, Any]) -> list[tuple[str, Path]]:
    """Locate persisted final/round Markdown reports referenced by a runtime bundle."""
    found: list[tuple[str, Path]] = []
    seen: set[str] = set()
    ap = dict(bundle.get("artifact_paths", {}) or {})
    candidates = [
        ("Final Partition Report", ap.get("final_report_path")),
        ("Round Report", ap.get("round_report_path")),
        (
            "Final Partition Report",
            (bundle.get("final_batch_report_bundle") or {}).get("artifact_paths", {}).get("report_path"),
        ),
        (
            "Round Report",
            (bundle.get("round_report_bundle") or {}).get("artifact_paths", {}).get("report_path"),
        ),
    ]
    for label, raw in candidates:
        if not raw:
            continue
        p = resolve_saved_artifact_path(str(raw).strip())
        if p.is_file() and str(p) not in seen:
            seen.add(str(p))
            found.append((label, p))
    return found


def _short_worker_label(worker_run_path: str, index: int) -> str:
    raw = str(worker_run_path or "").strip()
    if not raw:
        return f"Worker {index}"
    p = Path(raw)
    name = p.parent.name if p.suffix == ".json" else p.name
    if len(name) > 28:
        return f"W{index} · …{name[-20:]}"
    return f"W{index} · {name}"


def _parse_iso_timestamp(value: Any) -> float | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).timestamp()
    except Exception:
        return None


def _compute_run_time_window(
    run_dir: Path,
    ledger_dict: dict[str, Any],
) -> tuple[float | None, float | None]:
    """Return a padded (start_ts, end_ts) window around a run's execution lifetime."""
    start_ts = _parse_iso_timestamp(ledger_dict.get("created_at"))
    end_ts = _parse_iso_timestamp(ledger_dict.get("completed_at"))

    if start_ts is None:
        for fname in ("initial_state.json", "batch_ledger.json", "component_run.json"):
            fpath = run_dir / fname
            if fpath.is_file():
                try:
                    start_ts = fpath.stat().st_mtime - 600.0
                    break
                except Exception:
                    pass
    if end_ts is None:
        for fname in ("runtime_terminal.log", "event_stream.jsonl", "component_run.json"):
            fpath = run_dir / fname
            if fpath.is_file():
                try:
                    end_ts = fpath.stat().st_mtime
                    break
                except Exception:
                    pass
    if start_ts is not None and end_ts is not None:
        return (start_ts - 900.0, max(end_ts, start_ts) + 900.0)
    return (None, None)


def _recover_round_manifests_fast(
    *,
    run_dir: Path,
    bundle: dict[str, Any],
    ledger_dict: dict[str, Any],
    event_round_ids: list[str],
) -> list[dict[str, Any]]:
    """Recover missing round_manifests cleanly without scanning all historical folders.

    Filters component run directories by the run's execution timestamp window and
    reads only ``component_run.json`` before loading matching full bundles.
    """
    component_run = dict(bundle.get("component_run", {}) or {})
    batch_id = str(
        component_run.get("batch_id") or ledger_dict.get("batch_id") or ""
    ).strip()
    if not batch_id or not event_round_ids:
        return []

    win_start, win_end = _compute_run_time_window(run_dir, ledger_dict)

    def _fast_match(
        list_dirs_fn: Callable[..., list[Path]],
        load_bundle_fn: Callable[[Path], dict[str, Any]],
        *,
        round_id: str,
    ) -> list[dict[str, Any]]:
        matches: list[dict[str, Any]] = []
        for candidate_dir in list_dirs_fn():
            try:
                if win_start is not None and win_end is not None:
                    mtime = candidate_dir.stat().st_mtime
                    if mtime < win_start or mtime > win_end:
                        continue
                comp_file = candidate_dir / "component_run.json"
                if not comp_file.is_file():
                    continue
                cr = json.loads(comp_file.read_text(encoding="utf-8"))
                if str(cr.get("batch_id") or "").strip() != batch_id:
                    continue
                if str(cr.get("round_id") or "").strip() != round_id:
                    continue
                matches.append(load_bundle_fn(candidate_dir))
            except Exception:
                continue
        return matches

    def _bpath(cand: dict[str, Any] | None, key: str) -> str:
        if not cand:
            return ""
        return str((cand.get("artifact_paths", {}) or {}).get(key, "") or "").strip()

    analysis_run_path = str(
        ledger_dict.get("initial_investigation_analysis_run_path", "") or ""
    ).strip()
    initial_hypothesis_set: dict[str, Any] = {}
    if analysis_run_path:
        try:
            ap = resolve_saved_artifact_path(analysis_run_path)
            if ap.parent.is_dir():
                ab = load_investigation_analysis_bundle(ap.parent)
                initial_hypothesis_set = dict(
                    ab.get("parsed_output", {}) or ab.get("hypothesis_set", {}) or {}
                )
        except Exception:
            initial_hypothesis_set = {}

    initial_state = dict(bundle.get("initial_state", {}) or {})
    initial_state_version = int(
        initial_state.get("state_version")
        or ledger_dict.get("initial_state_version", 0)
        or 0
    )
    analysis_mode = str(
        component_run.get("analysis_mode")
        or ledger_dict.get("analysis_mode")
        or "initial"
    )
    final_terminal_reason = str(
        (ledger_dict.get("finalization") or {}).get("terminal_reason", "")
        or component_run.get("terminal_reason", "")
        or ""
    ).strip()

    recovered: list[dict[str, Any]] = []
    for fallback_idx, round_id in enumerate(event_round_ids, start=1):
        m = re.search(r"(\d+)$", round_id)
        round_index = int(m.group(1)) if m else fallback_idx

        ranking_bundles = _fast_match(list_hypothesis_ranking_run_dirs, load_hypothesis_ranking_bundle, round_id=round_id)
        planner_bundles = _fast_match(list_planner_run_dirs, load_planner_bundle, round_id=round_id)
        critic_bundles = _fast_match(list_critic_run_dirs, load_critic_bundle, round_id=round_id)
        router_bundles = _fast_match(list_router_run_dirs, load_router_bundle, round_id=round_id)
        aggregation_bundles = _fast_match(list_aggregation_run_dirs, load_aggregation_bundle, round_id=round_id)
        state_manager_bundles = _fast_match(list_state_manager_run_dirs, load_state_manager_bundle, round_id=round_id)
        worker_bundles = _fast_match(list_worker_run_dirs, load_worker_bundle, round_id=round_id)
        global_agg_bundles = _fast_match(list_inter_hypothesis_run_dirs, load_inter_hypothesis_bundle, round_id=round_id)

        ranking_bundle = ranking_bundles[0] if ranking_bundles else {}
        planner_bundle = planner_bundles[0] if planner_bundles else {}
        critic_bundle = critic_bundles[0] if critic_bundles else {}
        global_agg_bundle = global_agg_bundles[0] if global_agg_bundles else {}

        ranking_output = dict(
            ranking_bundle.get("parsed_output", {})
            or ranking_bundle.get("ranking_decision", {})
            or {}
        )
        selected_ids = [str(x).strip() for x in list(ranking_output.get("selected_hypothesis_ids", []) or []) if str(x).strip()]
        deferred_ids = [str(x).strip() for x in list(ranking_output.get("deferred_hypothesis_ids", []) or []) if str(x).strip()]

        planner_strategies = [
            dict(item)
            for item in list(dict(planner_bundle.get("parsed_output", {}) or {}).get("planner_strategies", []) or [])
            if isinstance(item, dict)
        ]
        ordered_hids = [
            str(item.get("hypothesis_id") or "").strip()
            for item in planner_strategies
            if str(item.get("hypothesis_id") or "").strip()
        ]

        router_by_hid: dict[str, dict[str, Any]] = {}
        for rb in router_bundles:
            hid = str((rb.get("component_run") or {}).get("hypothesis_id") or "").strip()
            if hid and hid not in router_by_hid:
                router_by_hid[hid] = rb
            if hid and hid not in ordered_hids:
                ordered_hids.append(hid)

        agg_by_hid: dict[str, dict[str, Any]] = {}
        for ab in aggregation_bundles:
            hid = str((ab.get("component_run") or {}).get("hypothesis_id") or "").strip()
            if hid and hid not in agg_by_hid:
                agg_by_hid[hid] = ab
            if hid and hid not in ordered_hids:
                ordered_hids.append(hid)

        sm_by_hid: dict[str, dict[str, Any]] = {}
        for sb in state_manager_bundles:
            hid = str((sb.get("component_run") or {}).get("hypothesis_id") or "").strip()
            if hid and hid not in sm_by_hid:
                sm_by_hid[hid] = sb
            if hid and hid not in ordered_hids:
                ordered_hids.append(hid)

        worker_index: dict[tuple[str, str], dict[str, Any]] = {}
        workers_by_hid: dict[str, list[dict[str, Any]]] = {}
        for wb in worker_bundles:
            wcr = dict(wb.get("component_run", {}) or {})
            hid = str(wcr.get("hypothesis_id") or "").strip()
            tid = str(wcr.get("task_id") or "").strip()
            if hid:
                workers_by_hid.setdefault(hid, []).append(wb)
            if hid and tid and (hid, tid) not in worker_index:
                worker_index[(hid, tid)] = wb
            if hid and hid not in ordered_hids:
                ordered_hids.append(hid)

        hyp_runs: list[dict[str, Any]] = []
        for hid in ordered_hids:
            rb = router_by_hid.get(hid, {})
            rrun = dict(rb.get("component_run", {}) or {})
            rout = dict(rb.get("parsed_output", {}) or {})
            task_ids = [
                str(item.get("task_id") or "").strip()
                for item in list(rout.get("worker_tasks", []) or [])
                if isinstance(item, dict) and str(item.get("task_id") or "").strip()
            ]
            worker_paths: list[str] = []
            for tid in task_ids:
                wp = _bpath(worker_index.get((hid, tid)), "component_run_path")
                if wp and wp not in worker_paths:
                    worker_paths.append(wp)
            for wb in workers_by_hid.get(hid, []):
                wp = _bpath(wb, "component_run_path")
                if wp and wp not in worker_paths:
                    worker_paths.append(wp)

            ab = agg_by_hid.get(hid, {})
            arun = dict(ab.get("component_run", {}) or {})
            sb = sm_by_hid.get(hid, {})
            srun = dict(sb.get("component_run", {}) or {})
            prior_state = dict(sb.get("prior_state", {}) or {})
            updated_state = dict(sb.get("updated_batch_state", {}) or {})
            delta_rec = dict(sb.get("state_delta_record", {}) or {})
            start_v = int(
                prior_state.get("state_version")
                or srun.get("expected_prior_state_version")
                or initial_state_version
                or 0
            )
            end_v = int(
                updated_state.get("state_version")
                or delta_rec.get("state_version")
                or srun.get("state_version")
                or start_v
            )
            strat_id = str(
                rrun.get("planner_strategy_id")
                or next(
                    (str(it.get("strategy_id") or "").strip() for it in planner_strategies if str(it.get("hypothesis_id") or "").strip() == hid),
                    "",
                )
            ).strip()

            hyp_runs.append({
                "hypothesis_id": hid,
                "planner_strategy_id": strat_id,
                "router_run_path": _bpath(rb, "component_run_path"),
                "task_ids": task_ids,
                "worker_run_paths": worker_paths,
                "aggregation_run_path": _bpath(ab, "component_run_path"),
                "state_manager_run_path": _bpath(sb, "component_run_path"),
                "start_state_version": start_v,
                "end_state_version": end_v,
                "status": str(
                    srun.get("status")
                    or arun.get("status")
                    or rrun.get("status")
                    or component_run.get("status")
                    or "pending"
                ),
            })

        try:
            frozen_snapshot = build_round_snapshot(
                batch_id=batch_id,
                round_id=round_id,
                round_index=round_index,
                analysis_mode=analysis_mode,
                canonical_batch_state=initial_state,
                initial_hypothesis_set=initial_hypothesis_set,
            )
        except Exception:
            frozen_snapshot = {}

        recovered.append({
            "round_id": round_id,
            "round_index": round_index,
            "analysis_mode": analysis_mode,
            "analysis_run_path": analysis_run_path,
            "frozen_snapshot_path": str(run_dir / "round_manifests" / f"{round_id}_snapshot.json"),
            "frozen_snapshot": frozen_snapshot,
            "global_aggregation_path": _bpath(global_agg_bundle, "parsed_output_path"),
            "ranking_run_path": _bpath(ranking_bundle, "component_run_path"),
            "planner_run_path": _bpath(planner_bundle, "component_run_path"),
            "selected_hypothesis_ids": selected_ids,
            "deferred_hypothesis_ids": deferred_ids,
            "start_state_version": initial_state_version,
            "end_state_version": int(hyp_runs[-1]["end_state_version"] if hyp_runs else initial_state_version),
            "status": str(component_run.get("status") or ledger_dict.get("status") or "failed"),
            "terminal_reason": final_terminal_reason,
            "critic_run_path": _bpath(critic_bundle, "component_run_path"),
            "hypothesis_runs": hyp_runs,
        })

    return recovered


class SavedRunsScreen(AtlasScreen):
    """DataTable browser of persisted partition audit runs."""

    BREADCRUMB = "Use ATLAS / Analyze Dataset / Saved Audits"
    HELP_SECTION_KEY = "analyze_dataset"
    ORIGIN_LABEL = "Saved Audits"

    BINDINGS = [
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(self, *, limit: int = 40) -> None:
        super().__init__()
        self._limit = limit
        self._run_dirs: list[Path] = []

    def compose(self) -> ComposeResult:
        yield AtlasHeader(self.BREADCRUMB)
        with GradientScroll(classes="page-scroll", id="saved-runs-scroll"):
            with Vertical(classes="page-container"):
                with Vertical(classes="page-heading domain-safe"):
                    yield Static("AUDIT HISTORY", classes="page-eyebrow")
                    yield Static("Saved Partition Audits", classes="page-title")
                    yield Static(
                        "Read-only inspection of persisted runs (zero LLM cost). Press Enter to open.",
                        classes="page-subtitle",
                    )
                yield DataTable(id="saved-runs-table", zebra_stripes=True, cursor_type="row")
                yield Static("", id="saved-runs-empty", classes="status-pill")
        yield AtlasFooter([
            ("↑↓", "Select"),
            ("↵", "Inspect"),
            ("H", "Help"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def on_mount(self) -> None:
        self._load_table()
        super().on_mount()

    def _load_table(self) -> None:
        table = self.query_one("#saved-runs-table", DataTable)
        empty = self.query_one("#saved-runs-empty", Static)
        table.clear(columns=True)
        table.add_columns("Run ID", "Mode", "Dataset", "Status", "Rounds")
        try:
            self._run_dirs = list_phase3a_runtime_run_dirs(limit=self._limit)
        except Exception:
            self._run_dirs = []

        if not self._run_dirs:
            table.display = False
            empty.display = True
            empty.update("○ No saved partition audits found in runs/partition_audits/.")
            return

        table.display = True
        empty.display = False
        for run_dir in self._run_dirs:
            table.add_row(*_read_light_run_meta(run_dir))

    def _focus_primary(self) -> None:
        table = self.query_one("#saved-runs-table", DataTable)
        if table.display and table.row_count > 0:
            table.focus(scroll_visible=False)
            self._reset_scroll_to_top()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        idx = event.cursor_row
        if 0 <= idx < len(self._run_dirs):
            self.atlas_app.open_run_inspector(self._run_dirs[idx], initial_view="overview")


class RunInspectorScreen(AtlasScreen):
    """Two-pane Tree + Markdown inspector with exact classic-CLI debugging parity."""

    BREADCRUMB = "Run Inspector"
    HELP_SECTION_KEY = "debugging_components"
    ORIGIN_LABEL = "Run Inspector"

    BINDINGS = [
        Binding("0", "subview('0')", "Summary", show=False),
        Binding("1", "subview('1')", "Inputs", show=False),
        Binding("2", "subview('2')", "Output", show=False),
        Binding("3", "subview('3')", "Validation", show=False),
        Binding("4", "subview('4')", "Prompt", show=False),
        Binding("5", "subview('5')", "Technical", show=False),
        Binding("6", "subview('6')", "Trace", show=False),
        Binding("7", "subview('7')", "Worker Tech", show=False),
        Binding("f", "toggle_full_text", "Full Text", show=False),
        Binding("r", "jump_report", "Report", show=False),
        Binding("c", "open_classic_debugger", "Classic", show=False),
        Binding("h", "open_help", "Help", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(self, run_dir: Path, *, initial_view: str = "overview") -> None:
        super().__init__()
        self._run_dir = Path(run_dir)
        self._initial_view = initial_view
        self._bundle: dict[str, Any] = {}
        self._run_context: Any = None
        self._reports: list[tuple[str, Path]] = []
        self._round_manifests: list[dict[str, Any]] = []
        self._round_cache: dict[str, Any] = {}
        self._lineage_cache: dict[tuple[str, int], Any] = {}
        self._initial_analysis_loaded: bool = False
        self._initial_analysis_ctx: Any = None
        self._load_error: str | None = None
        self._active_node: dict[str, Any] = {"kind": "overview", "guide": "overview"}
        self._active_subview: str = "0"
        self._mounted_subview_kind: str | None = None
        self._full_text: bool = False
        self._recovering_rounds: bool = False
        self._pending_recovery_round_ids: list[str] = []

    def compose(self) -> ComposeResult:
        yield AtlasHeader(f"Inspector · {self._run_dir.name}")
        with Horizontal(classes="split-layout"):
            with Vertical(classes="sidebar-pane domain-safe inspector-side"):
                yield Static("RUN DEBUGGER TREE", classes="sidebar-title")
                yield Tree(self._run_dir.name, id="inspector-tree")
            with GradientScroll(classes="content-pane", id="inspector-scroll"):
                with Vertical(classes="reading-column wide"):
                    yield Static("", classes="status-pill domain-debug", id="inspector-guide-pill")
                    yield HorizontalScroll(classes="subview-bar", id="inspector-subview-bar")
                    with Vertical(classes="reading-card domain-safe", id="inspector-main-card"):
                        yield Markdown("", id="inspector-md")
        yield AtlasFooter([
            ("↑↓", "Browse"),
            ("↵", "Open"),
            ("0-7", "Subview"),
            ("F", "Full Text"),
            ("R", "Report"),
            ("C", "Classic"),
            ("H", "Help"),
            ("B", "Back"),
            ("W", "Welcome"),
            ("Q", "Quit"),
        ])

    def _extract_event_round_ids(self) -> list[str]:
        round_ids: set[str] = set()
        for ev in list(self._bundle.get("event_stream", []) or []):
            if not isinstance(ev, dict):
                continue
            payload = dict(ev.get("payload", {}) or {})
            ids = dict(payload.get("ids", {}) or {})
            rid = str(
                ev.get("round_id")
                or payload.get("round_id")
                or ids.get("round_id")
                or ""
            ).strip()
            if rid:
                round_ids.add(rid)
        return sorted(round_ids)

    def _load_run_context_fast(self) -> Any:
        """Load Phase3ARuntimeRunContext immediately without slow full-disk scans."""
        cli = self.atlas_app.bridge.cli
        raw_ledger = self._bundle.get("batch_ledger")
        ledger_dict = raw_ledger.to_dict() if hasattr(raw_ledger, "to_dict") else dict(raw_ledger or {})
        has_manifests = bool(list(ledger_dict.get("round_manifests", []) or []))
        if has_manifests:
            return cli._load_phase3a_runtime_run_context(self._run_dir)

        from atlas.ui.cli import Phase3ARuntimeRunContext

        self._pending_recovery_round_ids = self._extract_event_round_ids()
        return Phase3ARuntimeRunContext(
            artifact_paths=dict(self._bundle.get("artifact_paths", {}) or {}),
            component_run=dict(self._bundle.get("component_run", {}) or {}),
            batch_ledger=ledger_dict,
            initial_runtime_context=dict(self._bundle.get("initial_runtime_context", {}) or {}),
            initial_state=dict(self._bundle.get("initial_state", {}) or {}),
            finalization_summary=dict(self._bundle.get("finalization_summary", {}) or {}),
            runtime_metrics=dict(self._bundle.get("runtime_metrics", {}) or {}),
            runtime_summary=dict(self._bundle.get("runtime_summary", {}) or {}),
            run_manifest=dict(self._bundle.get("run_manifest", {}) or {}),
            event_stream=list(self._bundle.get("event_stream", []) or []),
            terminal_log_text=str(self._bundle.get("terminal_log_text", "") or ""),
            semantic_extraction_run=cli._load_optional_component_context(
                str(ledger_dict.get("semantic_extraction_run_path", "") or ""),
                cli._load_semantic_extraction_run_context,
            ),
            replay_metadata=(
                dict(self._bundle.get("replay_metadata", {}))
                if self._bundle.get("replay_metadata")
                else None
            ),
        )

    @work(thread=True, exclusive=True)
    def _recover_rounds_worker(self, round_ids: list[str]) -> None:
        recovered: list[dict[str, Any]] = []
        try:
            recovered = _recover_round_manifests_fast(
                run_dir=self._run_dir,
                bundle=self._bundle,
                ledger_dict=dict(self._run_context.batch_ledger or {}),
                event_round_ids=round_ids,
            )
        except Exception:
            recovered = []
        if self.is_mounted:
            try:
                self.app.call_from_thread(self._apply_recovered_manifests, recovered)
            except Exception:
                pass

    def _apply_recovered_manifests(self, recovered: list[dict[str, Any]]) -> None:
        self._recovering_rounds = False
        if not self.is_mounted or self._run_context is None:
            return
        if recovered:
            self._run_context.batch_ledger["round_manifests"] = recovered
            self._round_manifests = list(recovered)
            count = len(recovered)
            for target in (
                self._run_context.component_run,
                self._run_context.runtime_summary,
                self._run_context.runtime_metrics,
            ):
                if isinstance(target, dict) and not int(target.get("round_count", 0) or 0):
                    target["round_count"] = count
            self._populate_tree()
        self._update_guide_pill(str(self._active_node.get("guide", "overview")))
        if self._active_node.get("kind") == "overview":
            self.query_one("#inspector-md", Markdown).update(self._render_active_node())

    def on_mount(self) -> None:
        self._ensure_backdrop()
        self.query_one("#inspector-subview-bar", HorizontalScroll).display = False
        try:
            self._bundle = load_phase3a_runtime_bundle(self._run_dir)
            self._reports = _find_report_paths(self._bundle)
            self._run_context = self._load_run_context_fast()
            self._round_manifests = list(self._run_context.batch_ledger.get("round_manifests", []) or [])
        except Exception as exc:  # noqa: BLE001
            self._load_error = str(exc)

        self._populate_tree()
        if self._initial_view == "report" and self._reports:
            self._show_node({
                "kind": "report",
                "guide": "report",
                "label": self._reports[0][0],
                "path": str(self._reports[0][1]),
            })
        else:
            self._show_node({"kind": "overview", "guide": "overview"})
        if not self._load_error and self._pending_recovery_round_ids and not self._round_manifests:
            self._recovering_rounds = True
            self._update_guide_pill(str(self._active_node.get("guide", "overview")))
            self._recover_rounds_worker(list(self._pending_recovery_round_ids))
        self.call_after_refresh(self._focus_tree)

    def _focus_tree(self) -> None:
        try:
            self.query_one("#inspector-tree", Tree).focus(scroll_visible=False)
        except Exception:
            pass

    def _get_round_context(self, round_idx: int) -> Any:
        if not (0 <= round_idx < len(self._round_manifests)):
            return None
        manifest = self._round_manifests[round_idx]
        key = str(manifest.get("round_id") or f"round-{round_idx + 1}")
        if key not in self._round_cache:
            try:
                self._round_cache[key] = self.atlas_app.bridge.cli._build_phase3a_runtime_round_context(manifest)
            except Exception:
                self._round_cache[key] = None
        return self._round_cache[key]

    def _get_lineage_context(self, round_idx: int, hyp_idx: int) -> Any:
        key = (str(round_idx), hyp_idx)
        if key not in self._lineage_cache:
            if not (0 <= round_idx < len(self._round_manifests)):
                return None
            hyp_runs = list(self._round_manifests[round_idx].get("hypothesis_runs", []) or [])
            if not (0 <= hyp_idx < len(hyp_runs)):
                return None
            try:
                self._lineage_cache[key] = self.atlas_app.bridge.cli._build_phase3a_hypothesis_lineage_context(
                    hyp_runs[hyp_idx]
                )
            except Exception:
                self._lineage_cache[key] = None
        return self._lineage_cache[key]

    def _get_initial_analysis_context(self) -> Any:
        if not self._initial_analysis_loaded:
            self._initial_analysis_loaded = True
            cli = self.atlas_app.bridge.cli
            raw_path = str(self._run_context.batch_ledger.get("initial_investigation_analysis_run_path", "") or "")
            if raw_path:
                self._initial_analysis_ctx = cli._load_optional_component_context(
                    raw_path,
                    cli._load_investigation_analysis_run_context,
                )
        return self._initial_analysis_ctx

    def _add_hypothesis_nodes(self, parent: TreeNode[Any], round_idx: int, hyp_runs: list[dict[str, Any]]) -> None:
        if not hyp_runs:
            parent.add_leaf("(no hypotheses)", data={"kind": "info", "guide": "hypothesis_lineage", "title": "Hypotheses", "body": "No persisted hypothesis executions were recorded for this round."})
            return
        for h_idx, rec in enumerate(hyp_runs):
            hid = str(rec.get("hypothesis_id") or f"H{h_idx + 1}")
            worker_paths = list(rec.get("worker_run_paths", []) or [])
            h_node = parent.add(
                f"{hid} ({len(worker_paths)}w)",
                expand=False,
                data={
                    "kind": "hypothesis_lineage",
                    "guide": "hypothesis_lineage",
                    "round_idx": round_idx,
                    "hyp_idx": h_idx,
                },
            )
            h_node.add_leaf(
                "Lineage Summary",
                data={"kind": "hypothesis_lineage", "guide": "hypothesis_lineage", "round_idx": round_idx, "hyp_idx": h_idx},
            )
            h_node.add_leaf(
                "Router",
                data={
                    "kind": "component",
                    "component_kind": "router",
                    "guide": "router",
                    "title": f"Router · {hid}",
                    "source": "lineage_router",
                    "round_idx": round_idx,
                    "hyp_idx": h_idx,
                },
            )
            w_group = h_node.add(
                f"Workers ({len(worker_paths)})",
                expand=False,
                data={"kind": "info", "guide": "worker", "title": f"Workers · {hid}", "body": f"Select a worker below to inspect its routed task, step timeline, tool calls, prompts, raw responses, and validation report ({len(worker_paths)} worker runs)."},
            )
            for w_idx, wp in enumerate(worker_paths):
                w_node = w_group.add(
                    _short_worker_label(str(wp), w_idx + 1),
                    expand=False,
                    allow_expand=True,
                    data={
                        "kind": "component",
                        "component_kind": "worker",
                        "guide": "worker",
                        "title": f"Worker {w_idx + 1} · {hid}",
                        "source": "lineage_worker",
                        "round_idx": round_idx,
                        "hyp_idx": h_idx,
                        "worker_idx": w_idx,
                        "lazy_steps": False,
                    },
                )
            h_node.add_leaf(
                "Aggregation",
                data={
                    "kind": "component",
                    "component_kind": "aggregation",
                    "guide": "aggregation",
                    "title": f"Aggregation · {hid}",
                    "source": "lineage_aggregation",
                    "round_idx": round_idx,
                    "hyp_idx": h_idx,
                },
            )
            h_node.add_leaf(
                "State Manager",
                data={
                    "kind": "component",
                    "component_kind": "state_manager",
                    "guide": "state_manager",
                    "title": f"State Manager · {hid}",
                    "source": "lineage_state_manager",
                    "round_idx": round_idx,
                    "hyp_idx": h_idx,
                },
            )

    def _populate_tree(self) -> None:
        tree = self.query_one("#inspector-tree", Tree)
        tree.show_root = False
        tree.clear()

        if self._load_error or self._run_context is None:
            tree.root.add_leaf("✕ Load Error", data={"kind": "overview", "guide": "overview"})
            return

        # Reports (Markdown)
        if self._reports:
            rep_node = tree.root.add(
                f"REPORTS ({len(self._reports)})",
                expand=True,
                data={"kind": "info", "guide": "report", "title": "Markdown Reports", "body": "Select a generated Markdown report below, or press `R` from anywhere to jump to the primary report."},
            )
            for label, path in self._reports:
                rep_node.add_leaf(
                    label,
                    data={"kind": "report", "guide": "report", "label": label, "path": str(path)},
                )

        # Group 1: Cognitive Chain & Hypotheses (classic options 1..5)
        cog = tree.root.add(
            "COGNITIVE CHAIN & HYPOTHESES",
            expand=True,
            data={"kind": "info", "guide": "group_cognitive", "title": "Cognitive Chain & Hypotheses (Options 1–5)", "body": "Mirrors the classic CLI Cognitive Chain & Hypotheses group. Expand any stage below to inspect Inputs, Parsed Output, Validation Report, Prompt & Raw LLM Response, and Technical Details."},
        )
        sem_tag = "✓" if self._run_context.semantic_extraction_run is not None else "○"
        cog.add_leaf(
            f"1. Semantic Extraction {sem_tag}",
            data={
                "kind": "component",
                "component_kind": "semantic_extraction",
                "guide": "semantic_extraction",
                "title": "1. Semantic Extraction",
                "source": "semantic_extraction",
            },
        )
        init_ana_tag = "✓" if self._run_context.batch_ledger.get("initial_investigation_analysis_run_path") else "○"
        cog.add_leaf(
            f"2. Hypothesis Generation {init_ana_tag}",
            data={
                "kind": "component",
                "component_kind": "investigation_analysis",
                "guide": "investigation_analysis",
                "title": "2. Hypothesis Generation (Initial)",
                "source": "initial_analysis",
            },
        )

        # 3. Hypothesis Ranking Tree
        rank_node = cog.add(
            f"3. Hypothesis Ranking Tree ({len(self._round_manifests)})",
            expand=False,
            data={"kind": "info", "guide": "group_list", "title": "3. Hypothesis Ranking Tree", "body": "Select a round below to inspect its Hypothesis Ranking inputs, prioritized selection, validation, and prompt/raw response."},
        )
        # 4. Planner Tree
        plan_node = cog.add(
            f"4. Planner Tree ({len(self._round_manifests)})",
            expand=False,
            data={"kind": "info", "guide": "group_list", "title": "4. Planner Tree", "body": "Select a round below to inspect the Planner's strategic investigation plans, validation, and prompt/raw response."},
        )
        # 5. Router / Worker / Aggregation Tree
        rwa_node = cog.add(
            f"5. Router / Worker / Agg Tree ({len(self._round_manifests)})",
            expand=False,
            data={"kind": "info", "guide": "group_list", "title": "5. Router / Worker / Aggregation Tree", "body": "Select a round and hypothesis below to drill into Router tasks, individual Workers, step-by-step ReAct traces, tool calls, Aggregation, and State Manager."},
        )

        # Group 2: Auditing & Supervision (classic option 7)
        aud = tree.root.add(
            "AUDITING & SUPERVISION",
            expand=True,
            data={"kind": "info", "guide": "group_auditing", "title": "Auditing & Supervision (Option 7)", "body": "Mirrors classic CLI option [7] Review Critic Tree. Select a round below to inspect Critic observations and convergence assessments."},
        )
        critic_node = aud.add(
            f"7. Critic Tree ({len(self._round_manifests)})",
            expand=False,
            data={"kind": "info", "guide": "group_list", "title": "7. Critic Tree", "body": "Select a round below to inspect its Critic run (inputs, observations, validation, prompt/raw response, and technical details)."},
        )

        # Group 3: Rounds (Complete classic Round Review 1..8)
        rounds_root = tree.root.add(
            f"ROUNDS ({len(self._round_manifests)})",
            expand=False,
            data={"kind": "info", "guide": "group_rounds", "title": "Per-Round Complete View", "body": "Each round contains the exact 8 classic Round Review items: Frozen Snapshot, Investigation Analysis, Ranking, Planner, Inter-Hypothesis Aggregation, Hypothesis Lineages, Critic, and Round Report."},
        )

        for r_idx, manifest in enumerate(self._round_manifests):
            rid = str(manifest.get("round_id") or f"round-{r_idx + 1}")
            hyp_runs = list(manifest.get("hypothesis_runs", []) or [])

            rank_node.add_leaf(
                f"{rid} · Ranking",
                data={"kind": "component", "component_kind": "hypothesis_ranking", "guide": "hypothesis_ranking", "title": f"Ranking · {rid}", "source": "round_ranking", "round_idx": r_idx},
            )
            plan_node.add_leaf(
                f"{rid} · Planner",
                data={"kind": "component", "component_kind": "planner", "guide": "planner", "title": f"Planner · {rid}", "source": "round_planner", "round_idx": r_idx},
            )
            critic_node.add_leaf(
                f"{rid} · Critic",
                data={"kind": "component", "component_kind": "critic", "guide": "critic", "title": f"Critic · {rid}", "source": "round_critic", "round_idx": r_idx},
            )

            rwa_round = rwa_node.add(
                f"{rid} ({len(hyp_runs)}h)",
                expand=False,
                data={"kind": "round_summary", "guide": "round_summary", "round_idx": r_idx},
            )
            rwa_round.add_leaf(
                "Inter-Hypothesis Aggregation",
                data={"kind": "component", "component_kind": "inter_hypothesis_aggregation", "guide": "inter_hypothesis_aggregation", "title": f"Inter-Hypothesis Agg · {rid}", "source": "round_global_agg", "round_idx": r_idx},
            )
            self._add_hypothesis_nodes(rwa_round, r_idx, hyp_runs)

            # Complete Round Review subtree
            r_node = rounds_root.add(
                f"{rid} · {manifest.get('status', '?')} ({len(hyp_runs)}h)",
                expand=False,
                data={"kind": "round_summary", "guide": "round_summary", "round_idx": r_idx},
            )
            r_node.add_leaf("1. Frozen Snapshot", data={"kind": "frozen_snapshot", "guide": "frozen_snapshot", "round_idx": r_idx})
            r_node.add_leaf("2. Investigation Analysis", data={"kind": "component", "component_kind": "investigation_analysis", "guide": "investigation_analysis", "title": f"Analysis · {rid}", "source": "round_analysis", "round_idx": r_idx})
            r_node.add_leaf("3. Ranking", data={"kind": "component", "component_kind": "hypothesis_ranking", "guide": "hypothesis_ranking", "title": f"Ranking · {rid}", "source": "round_ranking", "round_idx": r_idx})
            r_node.add_leaf("4. Planner", data={"kind": "component", "component_kind": "planner", "guide": "planner", "title": f"Planner · {rid}", "source": "round_planner", "round_idx": r_idx})
            r_node.add_leaf("5. Inter-Hypothesis Agg", data={"kind": "component", "component_kind": "inter_hypothesis_aggregation", "guide": "inter_hypothesis_aggregation", "title": f"Inter-Hypothesis Agg · {rid}", "source": "round_global_agg", "round_idx": r_idx})
            lin_node = r_node.add(f"6. Hypothesis Lineage ({len(hyp_runs)})", expand=False, data={"kind": "round_summary", "guide": "hypothesis_lineage", "round_idx": r_idx})
            self._add_hypothesis_nodes(lin_node, r_idx, hyp_runs)
            r_node.add_leaf("7. Critic", data={"kind": "component", "component_kind": "critic", "guide": "critic", "title": f"Critic · {rid}", "source": "round_critic", "round_idx": r_idx})
            r_node.add_leaf("8. Round Report", data={"kind": "round_report", "guide": "report", "round_idx": r_idx})

        if not self._round_manifests:
            empty_msg = {"kind": "info", "guide": "group_rounds", "title": "No Rounds Recorded", "body": "This run contains no persisted round manifests (e.g., cognitive-only or interrupted before round 1)."}
            rank_node.add_leaf("(no rounds)", data=empty_msg)
            plan_node.add_leaf("(no rounds)", data=empty_msg)
            rwa_node.add_leaf("(no rounds)", data=empty_msg)
            critic_node.add_leaf("(no rounds)", data=empty_msg)
            rounds_root.add_leaf("(no rounds)", data=empty_msg)

        # Group 4: Observability & Artifacts (classic options 8..13)
        obs = tree.root.add(
            "OBSERVABILITY & ARTIFACTS",
            expand=True,
            data={"kind": "info", "guide": "group_observability", "title": "Observability & Artifacts (Options 8–13)", "body": "Mirrors the classic CLI Observability & Artifacts section: execution log, event stream, runtime overview, batch ledger, state evolution, and technical details."},
        )
        ev_count = len(self._run_context.event_stream or [])
        obs.add_leaf("8. Runtime Execution Log", data={"kind": "runtime_log", "guide": "runtime_log"})
        obs.add_leaf(f"9. Event Stream ({ev_count})", data={"kind": "event_stream", "guide": "event_stream"})
        obs.add_leaf("10. Runtime Overview", data={"kind": "overview", "guide": "overview"})
        obs.add_leaf("11. Batch Ledger", data={"kind": "batch_ledger", "guide": "batch_ledger"})
        obs.add_leaf("12. State Evolution", data={"kind": "state_evolution", "guide": "state_evolution"})
        obs.add_leaf("13. Technical Details", data={"kind": "technical_details", "guide": "technical_details"})

    def _ensure_worker_steps_loaded(self, node: TreeNode[Any]) -> None:
        data = node.data
        if not isinstance(data, dict) or data.get("source") != "lineage_worker" or data.get("lazy_steps"):
            return
        data["lazy_steps"] = True
        lineage = self._get_lineage_context(int(data["round_idx"]), int(data["hyp_idx"]))
        worker_runs = list(getattr(lineage, "worker_runs", []) or [])
        w_idx = int(data["worker_idx"])
        if not (0 <= w_idx < len(worker_runs)):
            node.add_leaf("(artifact missing)", data={"kind": "info", "guide": "worker", "title": "Worker Missing", "body": "Could not load this worker artifact from disk."})
            return
        worker_ctx = worker_runs[w_idx]
        traces = get_worker_traces(worker_ctx)
        if not traces:
            node.add_leaf("(no steps)", data={"kind": "info", "guide": "worker_step", "title": "No Steps", "body": "No persisted step traces were found for this worker."})
            return
        for s_idx, tr in enumerate(traces):
            flag_mark = " ⚠" if tr.flags else ""
            node.add_leaf(
                f"Step {tr.step_index} · {tr.step_mode}{flag_mark}",
                data={
                    "kind": "worker_step",
                    "guide": "worker_step",
                    "round_idx": data["round_idx"],
                    "hyp_idx": data["hyp_idx"],
                    "worker_idx": w_idx,
                    "step_idx": s_idx,
                },
            )

    def _resolve_component(self, data: dict[str, Any]) -> tuple[Any, Any]:
        """Return (component_context, optional_round_context) for a component tree node."""
        source = data.get("source")
        if source == "semantic_extraction":
            return (self._run_context.semantic_extraction_run, None)
        if source == "initial_analysis":
            return (self._get_initial_analysis_context(), None)
        r_idx = int(data.get("round_idx", -1))
        if source in {"round_analysis", "round_ranking", "round_planner", "round_critic", "round_global_agg"}:
            rctx = self._get_round_context(r_idx)
            if rctx is None:
                return (None, None)
            if source == "round_analysis":
                return (rctx.analysis_run, rctx)
            if source == "round_ranking":
                return (rctx.ranking_run, rctx)
            if source == "round_planner":
                return (rctx.planner_run, rctx)
            if source == "round_critic":
                return (rctx.critic_run, rctx)
            return (rctx.global_aggregation_summary or None, rctx)
        h_idx = int(data.get("hyp_idx", -1))
        lineage = self._get_lineage_context(r_idx, h_idx)
        if lineage is None:
            return (None, None)
        if source == "lineage_router":
            return (lineage.router_run, None)
        if source == "lineage_aggregation":
            return (lineage.aggregation_run, None)
        if source == "lineage_state_manager":
            return (lineage.state_manager_run, None)
        if source == "lineage_worker":
            w_idx = int(data.get("worker_idx", -1))
            workers = list(getattr(lineage, "worker_runs", []) or [])
            return (workers[w_idx] if 0 <= w_idx < len(workers) else None, None)
        return (None, None)

    def _update_guide_pill(self, guide_key: str) -> None:
        what, check = get_stage_guide(guide_key)
        tok = _tokens()
        t = Text()
        if self._recovering_rounds:
            t.append("◌ RECOVERING  ", style=f"bold {tok['accent']}")
            t.append("Recovering partial round component artifacts in background…  ", style=tok["fg_soft"])
        else:
            t.append("GUIDE  ", style=f"bold {tok['accent']}")
        t.append(what + " ", style=tok["fg_soft"])
        t.append("Check: ", style=f"bold {tok['accent']}")
        t.append(check, style=tok["muted"])
        self.query_one("#inspector-guide-pill", Static).update(t)

    def _sync_subview_bar(self, data: dict[str, Any]) -> None:
        bar = self.query_one("#inspector-subview-bar", HorizontalScroll)
        if data.get("kind") != "component" or self._load_error:
            bar.display = False
            return
        comp_kind = str(data.get("component_kind", ""))
        bar_kind = "worker" if comp_kind == "worker" else "standard"
        subviews = get_component_subviews(comp_kind)
        valid_keys = {k for k, _ in subviews}
        if self._active_subview not in valid_keys:
            self._active_subview = "0"
        bar.display = True
        if self._mounted_subview_kind == bar_kind:
            for btn in bar.query(Button):
                btn.set_class(btn.name == self._active_subview, "primary-pill")
            return
        self._mounted_subview_kind = bar_kind
        bar.remove_children()
        for key, label in subviews:
            cls = "primary-pill" if key == self._active_subview else ""
            bar.mount(Button(f"[{key}] {label}", name=key, classes=cls))

    def _render_active_node(self) -> str:
        if self._load_error or self._run_context is None:
            return f"# Failed to Load Run\n\n`{self._run_dir}`\n\n```text\n{self._load_error or 'Unknown error'}\n```"

        data = self._active_node
        kind = data.get("kind")
        ft = self._full_text
        cli = self.atlas_app.bridge.cli

        if kind == "overview":
            return render_runtime_overview_md(self._run_dir.name, self._run_context, len(self._reports), full_text=ft)
        if kind == "info":
            return f"# {data.get('title', 'Info')}\n\n{data.get('body', '')}"
        if kind == "report":
            p = Path(str(data["path"]))
            try:
                return p.read_text(encoding="utf-8")
            except Exception as exc:  # noqa: BLE001
                return f"# Report Error\n\nCould not read `{p}`: {exc}"
        if kind == "round_report":
            rctx = self._get_round_context(int(data["round_idx"]))
            rpath = cli._find_round_report_path(rctx) if rctx is not None else None
            if not rpath:
                return "# Round Report\n\n*No Markdown round report has been generated for this round yet.*"
            try:
                return Path(rpath).read_text(encoding="utf-8")
            except Exception as exc:  # noqa: BLE001
                return f"# Round Report Error\n\nCould not read `{rpath}`: {exc}"
        if kind == "round_summary":
            rctx = self._get_round_context(int(data["round_idx"]))
            if rctx is None:
                return "# Round Unavailable\n\n*Could not load this round context.*"
            rpath = cli._find_round_report_path(rctx)
            return render_round_overview_md(rctx, report_path=rpath)
        if kind == "frozen_snapshot":
            rctx = self._get_round_context(int(data["round_idx"]))
            snap = getattr(rctx, "frozen_snapshot", {}) if rctx is not None else {}
            rid = (getattr(rctx, "round_manifest", {}) or {}).get("round_id", "round") if rctx else "round"
            return f"# Frozen Round Snapshot — {rid}\n\n{format_json_block(snap, full_text=ft)}"
        if kind == "hypothesis_lineage":
            lineage = self._get_lineage_context(int(data["round_idx"]), int(data["hyp_idx"]))
            if lineage is None:
                return "# Hypothesis Lineage\n\n*Could not load this hypothesis lineage.*"
            return render_hypothesis_lineage_md(lineage, full_text=ft)
        if kind == "component":
            ctx, rctx = self._resolve_component(data)
            return render_component_subview(
                str(data.get("component_kind", "")),
                str(data.get("title", "Component")),
                ctx,
                self._active_subview,
                full_text=ft,
                cli=cli,
                round_context=rctx,
            )
        if kind == "worker_step":
            lineage = self._get_lineage_context(int(data["round_idx"]), int(data["hyp_idx"]))
            workers = list(getattr(lineage, "worker_runs", []) or [])
            w_idx = int(data["worker_idx"])
            s_idx = int(data["step_idx"])
            if 0 <= w_idx < len(workers):
                wctx = workers[w_idx]
                traces = get_worker_traces(wctx)
                if 0 <= s_idx < len(traces):
                    task_id = str(getattr(wctx, "component_run", {}).get("task_id", f"worker-{w_idx + 1}"))
                    return render_worker_step_md(task_id, traces[s_idx], full_text=ft)
            return "# Worker Step\n\n*Could not load this worker step trace.*"
        if kind == "runtime_log":
            txt = str(self._run_context.terminal_log_text or "").strip()
            return (
                "# 8. Runtime Execution Log\n\n"
                + (format_text_block(txt, limit=24000, full_text=ft) if txt else "*(No persisted runtime terminal log is available for this run.)*")
            )
        if kind == "event_stream":
            return render_event_stream_md(list(self._run_context.event_stream or []), full_text=ft)
        if kind == "batch_ledger":
            return render_batch_ledger_md(dict(self._run_context.batch_ledger or {}), full_text=ft)
        if kind == "state_evolution":
            payload = cli._build_phase3a_state_evolution_payload(self._run_context)
            return render_state_evolution_md(payload, full_text=ft)
        if kind == "technical_details":
            return render_technical_details_md(self._run_context, full_text=ft)
        return "# Empty"

    def _show_node(self, data: dict[str, Any], *, reset_subview: bool = True) -> None:
        self._active_node = dict(data)
        if reset_subview:
            self._active_subview = "0"
        self._update_guide_pill(str(data.get("guide", "overview")))
        self._sync_subview_bar(self._active_node)
        self.query_one("#inspector-md", Markdown).update(self._render_active_node())
        self.query_one("#inspector-scroll", VerticalScroll).scroll_home(animate=False)

    def on_tree_node_expanded(self, event: Tree.NodeExpanded[Any]) -> None:
        self._ensure_worker_steps_loaded(event.node)

    def on_tree_node_selected(self, event: Tree.NodeSelected[Any]) -> None:
        node: TreeNode[Any] = event.node
        self._ensure_worker_steps_loaded(node)
        if isinstance(node.data, dict):
            self._show_node(node.data, reset_subview=True)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        key = str(event.button.name or "")
        if key:
            self.action_subview(key)

    def action_subview(self, key: str) -> None:
        if self._active_node.get("kind") != "component":
            return
        valid = {k for k, _ in get_component_subviews(str(self._active_node.get("component_kind", "")))}
        if key not in valid:
            return
        self._active_subview = key
        self._sync_subview_bar(self._active_node)
        self.query_one("#inspector-md", Markdown).update(self._render_active_node())
        self.query_one("#inspector-scroll", VerticalScroll).scroll_home(animate=False)

    def action_toggle_full_text(self) -> None:
        self._full_text = not self._full_text
        mode = "Full untruncated text" if self._full_text else "Compact preview"
        self.notify(f"Inspector view: {mode}")
        self.query_one("#inspector-md", Markdown).update(self._render_active_node())

    def action_jump_report(self) -> None:
        if self._reports:
            label, path = self._reports[0]
            self._show_node({"kind": "report", "guide": "report", "label": label, "path": str(path)})
        else:
            self.notify("No Markdown report file attached to this run.", severity="warning")

    def action_open_classic_debugger(self) -> None:
        """Suspend Textual and open the exact classic CLI runtime review loop on this run."""
        if self._run_context is None:
            self.notify("Cannot open classic debugger: run failed to load.", severity="warning")
            return
        cli = self.atlas_app.bridge.cli
        try:
            with self.atlas_app.suspend():
                while True:
                    cli._render_phase3a_runtime_run_review(self._run_context)
                    choice = cli._read_menu_choice(
                        {"1", "2", "3", "4", "5", "7", "8", "9", "10", "11", "12", "13", "B", "Q"}
                    )
                    if choice in {"B", "Q"}:
                        break
                    cli._handle_phase3a_runtime_review_choice(choice, self._run_context)
        except Exception as exc:  # noqa: BLE001
            self.notify(f"Classic debugger handoff unavailable: {exc}", severity="warning")
