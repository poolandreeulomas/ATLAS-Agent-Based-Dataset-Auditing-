"""Headless tests for the optional ATLAS Textual TUI (Phases 0-2).

Uses asyncio.run() + Textual's Pilot harness (no pytest-asyncio required,
no real TTY required, zero LLM or disk-mutating execution).
"""

from __future__ import annotations

import asyncio
import builtins
import pytest

textual = pytest.importorskip("textual")

from textual.containers import VerticalScroll
from textual.widgets import DataTable, Markdown, Tree

from atlas.ui.cli import main as cli_main
from atlas.ui.tui.app import AtlasTuiApp
from atlas.ui.tui.markdown_helpers import (
    category_item_to_markdown,
    concept_chapter_to_markdown,
    section_help_to_markdown,
)
from atlas.ui.rendering.welcome import get_display_theme, set_display_theme


def test_markdown_helpers_render_clean_sections():
    sec_summary = section_help_to_markdown("run_partition", show_details=False)
    assert "# Run Partition (Execution Modes)" in sec_summary
    assert "## Summary" in sec_summary
    assert "## Full Documentation" not in sec_summary

    sec_full = section_help_to_markdown("run_partition", show_details=True)
    assert "## Full Documentation" in sec_full
    assert "## References & Paths" in sec_full

    planner_md = category_item_to_markdown("components", 3, show_details=False)
    assert "# Planner" in planner_md
    assert "## Quick Summary" in planner_md
    assert not planner_md.rstrip().endswith("Prompt & Execution Design :")

    concept_md = concept_chapter_to_markdown(0)
    assert "Chapter 1 of 5" in concept_md
    assert "Thesis Foundation" in concept_md


def test_tui_welcome_theme_toggle_and_main_navigation():
    async def _scenario() -> None:
        app = AtlasTuiApp(initial_screen="welcome", theme="day")
        async with app.run_test(size=(100, 28)) as pilot:
            await pilot.pause()
            assert app.screen.name == "welcome"
            assert app.theme == "atlas-day"
            assert get_display_theme() == "day"

            # Toggle Day -> Night from WelcomeScreen via [T]
            await pilot.press("t")
            await pilot.pause()
            assert app.theme == "atlas-night"
            assert get_display_theme() == "night"

            # Enter Use ATLAS via [1]
            await pilot.press("1")
            await pilot.pause()
            assert app.screen.name == "main"

            # [T] is NOT active outside WelcomeScreen (Display Mode only on first menu)
            await pilot.press("t")
            await pilot.pause()
            assert app.theme == "atlas-night"

            # Use ATLAS -> Analyze Dataset -> Run Partition -> Back -> Back -> Home
            await pilot.press("1")
            await pilot.pause()
            assert app.screen.name == "phase3a_runtime"

            await pilot.press("1")
            await pilot.pause()
            assert app.screen.name == "run_partition"

            await pilot.press("b")
            await pilot.pause()
            assert app.screen.name == "phase3a_runtime"

            await pilot.press("w")
            await pilot.pause()
            assert app.screen.name == "welcome"

    try:
        asyncio.run(_scenario())
    finally:
        set_display_theme("day")


def test_tui_screens_always_start_at_top_in_small_terminal():
    async def _scenario() -> None:
        app = AtlasTuiApp(initial_screen="welcome", theme="day")
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.pause()
            assert app.screen.query_one("#welcome-scroll", VerticalScroll).scroll_y == 0

            # Navigate to Debugging Components (tall screen)
            await pilot.press("1")
            await pilot.pause()
            assert app.screen.query_one("#main-scroll", VerticalScroll).scroll_y == 0

            await pilot.press("2")
            await pilot.pause()
            assert app.screen.name == "phase3a"
            assert app.screen.query_one("#debug-scroll", VerticalScroll).scroll_y == 0

    try:
        asyncio.run(_scenario())
    finally:
        set_display_theme("day")


def test_tui_contextual_help_toggle_docs_concept_and_return():
    async def _scenario() -> None:
        app = AtlasTuiApp(initial_screen="run_partition", theme="day")
        async with app.run_test(size=(100, 26)) as pilot:
            await pilot.pause()
            assert app.screen.name == "run_partition"

            # Open contextual Help
            await pilot.press("h")
            await pilot.pause()
            assert app.screen.__class__.__name__ == "HelpScreen"
            assert app.screen.query_one("#help-content-scroll", VerticalScroll).scroll_y == 0

            # Toggle Full Docs [D]
            await pilot.press("d")
            await pilot.pause()
            assert app.screen._show_details is True  # type: ignore[attr-defined]

            # Jump directly to The Concept [C]
            await pilot.press("c")
            await pilot.pause()
            assert app.screen._current_node_data["kind"] == "concept"  # type: ignore[attr-defined]

            # Back [B] returns straight to Run Partition
            await pilot.press("b")
            await pilot.pause()
            assert app.screen.name == "run_partition"

    try:
        asyncio.run(_scenario())
    finally:
        set_display_theme("day")


def test_tui_paper_hub_editorial_cards_and_section_switch():
    async def _scenario() -> None:
        app = AtlasTuiApp(initial_screen="welcome", theme="day")
        async with app.run_test(size=(100, 26)) as pilot:
            await pilot.pause()
            await pilot.press("2")
            await pilot.pause()
            assert app.screen.__class__.__name__ == "PaperHubScreen"

            # Two spacious Markdown editorial cards, no cramped DataTable
            assert len(app.screen.query(DataTable)) == 0
            assert app.screen.query_one("#paper-main-md", Markdown) is not None
            assert app.screen.query_one("#paper-paths-md", Markdown) is not None
            assert app.screen.query_one("#paper-content-scroll", VerticalScroll).scroll_y == 0

            # Switch to [2] Ablation Studies and verify top scroll
            await pilot.press("2")
            await pilot.pause()
            assert app.screen._active_section_id == "ablations"  # type: ignore[attr-defined]
            assert app.screen.query_one("#paper-content-scroll", VerticalScroll).scroll_y == 0

            # Switch to [5] Reproducibility Scripts
            await pilot.press("5")
            await pilot.pause()
            assert app.screen._active_section_id == "scripts"  # type: ignore[attr-defined]

            # [W] returns to Welcome
            await pilot.press("w")
            await pilot.pause()
            assert app.screen.name == "welcome"

    try:
        asyncio.run(_scenario())
    finally:
        set_display_theme("day")


def test_tui_narrow_terminal_and_more_about_routes():
    async def _scenario() -> None:
        app = AtlasTuiApp(initial_screen="welcome", theme="night")
        async with app.run_test(size=(68, 22)) as pilot:
            await pilot.pause()
            # Welcome -> [3] More About ATLAS
            await pilot.press("3")
            await pilot.pause()
            assert app.screen.name == "more_about"

            # [4] Analytical Tools (13 Tools)
            await pilot.press("4")
            await pilot.pause()
            assert app.screen.__class__.__name__ == "HelpScreen"
            assert app.screen._current_node_data["category_id"] == "tools"  # type: ignore[attr-defined]

    try:
        asyncio.run(_scenario())
    finally:
        set_display_theme("day")


def test_tui_session_config_toggle_trace_and_model_modal():
    async def _scenario() -> None:
        app = AtlasTuiApp(initial_screen="main", theme="day")
        async with app.run_test(size=(100, 28)) as pilot:
            await pilot.pause()
            # Main -> [3] Session Configuration
            await pilot.press("3")
            await pilot.pause()
            assert app.screen.name == "session"

            initial_trace = app.bridge.cli.session_config.trace_enabled
            await pilot.press("7")
            await pilot.pause()
            assert app.bridge.cli.session_config.trace_enabled is (not initial_trace)

            # Open Default Model picker modal -> toggle full list -> cancel
            await pilot.press("1")
            await pilot.pause()
            assert app.screen.__class__.__name__ == "ModelPickerModal"
            await pilot.press("l")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            assert app.screen.name == "session"

            # Open Max Worker Steps modal -> enter 15 -> Save via Enter
            await pilot.press("8")
            await pilot.pause()
            assert app.screen.__class__.__name__ == "NumberInputModal"
            from textual.widgets import Input

            inp = app.screen.query_one("#num-input", Input)
            inp.value = "15"
            await pilot.press("enter")
            await pilot.pause()
            assert app.bridge.cli.session_config.max_steps == 15

    try:
        asyncio.run(_scenario())
    finally:
        set_display_theme("day")


def test_tui_live_run_screen_ready_and_neighborhood_toggle():
    async def _scenario() -> None:
        app = AtlasTuiApp(initial_screen="run_partition", theme="night")
        async with app.run_test(size=(100, 28)) as pilot:
            await pilot.pause()
            await pilot.press("2")
            await pilot.pause()
            assert app.screen.__class__.__name__ == "LiveRunScreen"
            assert app.screen._state == "ready"  # type: ignore[attr-defined]
            assert app.screen._enable_neighborhood is True  # type: ignore[attr-defined]

            await pilot.press("n")
            await pilot.pause()
            assert app.screen._enable_neighborhood is False  # type: ignore[attr-defined]

            # Back returns cleanly without launching
            await pilot.press("b")
            await pilot.pause()
            assert app.screen.name == "run_partition"

    try:
        asyncio.run(_scenario())
    finally:
        set_display_theme("day")


def test_tui_saved_runs_and_inspector_renders_bundle(tmp_path):
    import json
    from atlas.runtime.partition.ledger import BatchLedger

    run_dir = tmp_path / "run_001_demo"
    run_dir.mkdir()
    report_path = run_dir / "final_report.md"
    report_path.write_text("# Final Audit Report\n\nAll checks verified.\n", encoding="utf-8")

    ledger = BatchLedger(
        batch_id="demo_batch",
        dataset_path="demo.csv",
        model_name="gpt-4.1-mini",
        max_rounds=1,
    )
    ledger_path = run_dir / "batch_ledger.json"
    ledger_path.write_text(json.dumps(ledger.to_dict()), encoding="utf-8")

    for fname in (
        "initial_runtime_context.json",
        "initial_state.json",
        "finalization_summary.json",
        "runtime_metrics.json",
        "runtime_summary.json",
        "run_manifest.json",
        "replay_metadata.json",
    ):
        (run_dir / fname).write_text("{}", encoding="utf-8")

    ev_path = run_dir / "event_stream.jsonl"
    ev_path.write_text(
        json.dumps({"timestamp": "2026-12-18T10:00:00", "event_type": "round_started", "round_index": 1, "message": "Round 1"}) + "\n",
        encoding="utf-8",
    )
    term_log = run_dir / "runtime_terminal.log"
    term_log.write_text("started demo run\n", encoding="utf-8")

    comp_run = {
        "batch_id": "demo_batch",
        "execution_mode": "full_batch",
        "status": "completed",
        "final_status": "completed",
        "round_count": 1,
        "dataset_path": "demo.csv",
        "artifact_paths": {
            "batch_ledger_path": str(ledger_path),
            "initial_runtime_context_path": str(run_dir / "initial_runtime_context.json"),
            "initial_state_path": str(run_dir / "initial_state.json"),
            "finalization_summary_path": str(run_dir / "finalization_summary.json"),
            "runtime_metrics_path": str(run_dir / "runtime_metrics.json"),
            "runtime_summary_path": str(run_dir / "runtime_summary.json"),
            "run_manifest_path": str(run_dir / "run_manifest.json"),
            "replay_metadata_path": str(run_dir / "replay_metadata.json"),
            "event_stream_path": str(ev_path),
            "terminal_log_path": str(term_log),
            "final_report_path": str(report_path),
        },
    }
    (run_dir / "component_run.json").write_text(json.dumps(comp_run), encoding="utf-8")

    async def _scenario() -> None:
        app = AtlasTuiApp(initial_screen="phase3a_runtime", theme="day")
        async with app.run_test(size=(100, 28)) as pilot:
            await pilot.pause()
            # Open SavedRunsScreen via [V]
            await pilot.press("v")
            await pilot.pause()
            assert app.screen.__class__.__name__ == "SavedRunsScreen"

            # Open RunInspectorScreen directly on our synthetic bundle
            app.open_run_inspector(run_dir, initial_view="overview")
            await pilot.pause()
            assert app.screen.__class__.__name__ == "RunInspectorScreen"
            assert app.screen._load_error is None  # type: ignore[attr-defined]
            assert len(app.screen._reports) == 1  # type: ignore[attr-defined]
            assert app.screen.query_one("#inspector-scroll", VerticalScroll).scroll_y == 0

            # Verify all 12 exact classic CLI debugging options appear in the tree
            tree = app.screen.query_one("#inspector-tree", Tree)
            labels: list[str] = []

            def _collect(node) -> None:
                labels.append(str(node.label))
                for child in node.children:
                    _collect(child)

            _collect(tree.root)
            joined = "\n".join(labels)
            for expected in (
                "1. Semantic Extraction",
                "2. Hypothesis Generation",
                "3. Hypothesis Ranking Tree",
                "4. Planner Tree",
                "5. Router / Worker / Agg Tree",
                "7. Critic Tree",
                "8. Runtime Execution Log",
                "9. Event Stream",
                "10. Runtime Overview",
                "11. Batch Ledger",
                "12. State Evolution",
                "13. Technical Details",
            ):
                assert expected in joined, f"Missing classic option in tree: {expected}"

            # Attach a synthetic semantic extraction run and verify sub-views 0..5
            from types import SimpleNamespace

            app.screen._run_context.semantic_extraction_run = SimpleNamespace(  # type: ignore[attr-defined]
                component_run={"status": "completed", "model_name": "gpt-4.1-mini", "round_id": "init"},
                overview_summary_min={"rows": 100},
                partition_context={"dataset": "demo.csv"},
                projected_evidence={"cols": 4},
                parsed_output={"domain": "NIDS", "features": ["a", "b"]},
                validation_report={"is_valid": True, "errors": [], "warnings": []},
                prompt_text="EXACT_SYSTEM_PROMPT_MARKER",
                raw_response_text="EXACT_RAW_RESPONSE_MARKER",
                runtime_metrics={"duration_ms": 42.0},
                replay_metadata={"seed": 1},
                artifact_paths={"component_run_path": str(run_dir / "sem" / "component_run.json")},
            )
            app.screen._show_node({  # type: ignore[attr-defined]
                "kind": "component",
                "component_kind": "semantic_extraction",
                "guide": "semantic_extraction",
                "title": "1. Semantic Extraction",
                "source": "semantic_extraction",
            })
            await pilot.pause()
            # Validation sub-view [3]
            await pilot.press("3")
            await pilot.pause()
            val_md = app.screen._render_active_node()  # type: ignore[attr-defined]
            assert "PASSED" in val_md
            # Prompt & Raw sub-view [4]
            await pilot.press("4")
            await pilot.pause()
            pr_md = app.screen._render_active_node()  # type: ignore[attr-defined]
            assert "EXACT_SYSTEM_PROMPT_MARKER" in pr_md
            assert "EXACT_RAW_RESPONSE_MARKER" in pr_md

            # Toggle Full Text [F]
            await pilot.press("f")
            await pilot.pause()
            assert app.screen._full_text is True  # type: ignore[attr-defined]

            # Jump straight to Markdown report via [R]
            await pilot.press("r")
            await pilot.pause()
            assert app.screen.query_one("#inspector-scroll", VerticalScroll).scroll_y == 0

    try:
        asyncio.run(_scenario())
    finally:
        set_display_theme("day")


def test_inspector_worker_and_step_formatters():
    from types import SimpleNamespace
    from atlas.ui.tui.inspector_formatters import (
        get_component_subviews,
        get_worker_traces,
        render_component_subview,
        render_worker_step_md,
    )

    assert len(get_component_subviews("worker")) == 8
    assert len(get_component_subviews("planner")) == 6

    worker_ctx = SimpleNamespace(
        component_run={"task_id": "task-1", "status": "completed", "worker_status": "done", "model_name": "gpt-4.1-mini"},
        worker_task={"task_id": "task-1", "task_scope": "Check label leakage", "allowed_actions": ["inspect_feature"]},
        worker_runtime_refs={"csv": "demo.csv"},
        prompt_snapshots=[{"step_index": 1, "attempt_index": 0, "step_mode": "act", "prompt_text": "WORKER_PROMPT_1", "repair_note": "Fix JSON"}],
        raw_model_responses=[{"step_index": 1, "attempt_index": 0, "step_mode": "act", "raw_response_text": "WORKER_RAW_1"}],
        parsed_steps=[{"step_index": 1, "attempt_index": 0, "step_mode": "act", "parsed_step": {"decision": "finish", "reasoning": "Verified."}, "validation": {"valid": False, "errors": ["minor"]}}],
        tool_events=[{"step_index": 1, "action_index": 0, "call_id": "c1", "tool_name": "inspect_feature", "tool_result": {"status": "ok", "observations": {"value": 1}}}],
        retry_events=[],
        failure_events=[],
        worker_result={"findings": [{"id": "f1"}], "contradictions": [], "limitations": []},
        worker_output={"summary": "ok"},
        operational_trace={"steps": 1},
        validation_report={"is_valid": False, "errors": ["minor"], "warnings": []},
        runtime_metrics={"duration_ms": 100.0, "steps_used": 1, "retries_used": 0, "tool_event_count": 1, "failure_event_count": 0, "termination_cause": "done", "fresh_execution": True, "schema_version": "1.0"},
        replay_metadata={},
        artifact_paths={"component_run_path": "/tmp/w/component_run.json"},
    )
    traces = get_worker_traces(worker_ctx)
    assert len(traces) == 1
    step_md = render_worker_step_md("task-1", traces[0], full_text=True)
    assert "Fix JSON" in step_md
    assert "WORKER_PROMPT_1" in step_md
    assert "WORKER_RAW_1" in step_md
    assert "inspect_feature" in step_md

    for key in ("0", "1", "2", "3", "4", "5", "6", "7"):
        out = render_component_subview("worker", "Worker 1", worker_ctx, key)
        assert out.strip()
    assert "FAILED" in render_component_subview("worker", "Worker 1", worker_ctx, "4")


def test_tui_inspector_recovers_missing_round_manifests_non_blocking(tmp_path, monkeypatch):
    import json
    import time
    from atlas.runtime.partition.ledger import BatchLedger
    import atlas.ui.tui.screens.inspector as inspector_mod

    run_dir = tmp_path / "run_failed_mid_round"
    run_dir.mkdir()
    now_iso = "2026-12-18T10:00:00+00:00"
    ledger = BatchLedger(
        batch_id="failed_mid_batch",
        dataset_path="demo.csv",
        model_name="gpt-4.1-mini",
        max_rounds=1,
    )
    ledger_dict = ledger.to_dict()
    ledger_dict["created_at"] = now_iso
    ledger_dict["completed_at"] = now_iso
    ledger_path = run_dir / "batch_ledger.json"
    ledger_path.write_text(json.dumps(ledger_dict), encoding="utf-8")

    for fname in (
        "initial_runtime_context.json",
        "initial_state.json",
        "finalization_summary.json",
        "runtime_metrics.json",
        "runtime_summary.json",
        "run_manifest.json",
        "replay_metadata.json",
    ):
        (run_dir / fname).write_text("{}", encoding="utf-8")

    ev_path = run_dir / "event_stream.jsonl"
    ev_path.write_text(
        json.dumps({"timestamp": now_iso, "event_type": "PHASE_START", "payload": {"ids": {"round_id": "round-001"}}}) + "\n",
        encoding="utf-8",
    )
    term_log = run_dir / "runtime_terminal.log"
    term_log.write_text("started and failed mid round\n", encoding="utf-8")

    comp_run = {
        "batch_id": "failed_mid_batch",
        "execution_mode": "full_batch",
        "status": "failed",
        "final_status": "failed",
        "round_count": 0,
        "dataset_path": "demo.csv",
        "artifact_paths": {
            "batch_ledger_path": str(ledger_path),
            "initial_runtime_context_path": str(run_dir / "initial_runtime_context.json"),
            "initial_state_path": str(run_dir / "initial_state.json"),
            "finalization_summary_path": str(run_dir / "finalization_summary.json"),
            "runtime_metrics_path": str(run_dir / "runtime_metrics.json"),
            "runtime_summary_path": str(run_dir / "runtime_summary.json"),
            "run_manifest_path": str(run_dir / "run_manifest.json"),
            "replay_metadata_path": str(run_dir / "replay_metadata.json"),
            "event_stream_path": str(ev_path),
            "terminal_log_path": str(term_log),
        },
    }
    (run_dir / "component_run.json").write_text(json.dumps(comp_run), encoding="utf-8")

    # Point all 8 component directory scanners to empty lists in this test
    for fn_name in (
        "list_hypothesis_ranking_run_dirs",
        "list_planner_run_dirs",
        "list_critic_run_dirs",
        "list_router_run_dirs",
        "list_aggregation_run_dirs",
        "list_state_manager_run_dirs",
        "list_worker_run_dirs",
        "list_inter_hypothesis_run_dirs",
    ):
        monkeypatch.setattr(inspector_mod, fn_name, lambda *_a, **_kw: [])

    async def _scenario() -> None:
        app = AtlasTuiApp(initial_screen="phase3a_runtime", theme="day")
        async with app.run_test(size=(100, 28)) as pilot:
            app.open_run_inspector(run_dir, initial_view="overview")
            await pilot.pause()
            scr = app.screen
            assert scr.__class__.__name__ == "RunInspectorScreen"
            assert scr._load_error is None  # type: ignore[attr-defined]
            for _ in range(20):
                if not scr._recovering_rounds:  # type: ignore[attr-defined]
                    break
                await pilot.pause(0.05)
            assert scr._recovering_rounds is False  # type: ignore[attr-defined]

    try:
        t0 = time.perf_counter()
        asyncio.run(_scenario())
        assert (time.perf_counter() - t0) < 10.0
    finally:
        set_display_theme("day")


def test_cli_tui_flag_degrades_gracefully_when_textual_missing(monkeypatch, capsys):
    real_import = builtins.__import__

    def _blocked_import(name, *args, **kwargs):
        if name == "atlas.ui.tui.app":
            raise ImportError("No module named 'textual'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blocked_import)
    cli_main(["--tui"])
    out = capsys.readouterr().out
    assert "requirements-tui.txt" in out
    assert "without --tui" in out


def test_tui_header_button_and_shortcut_switch_to_classic():
    from textual.widgets import Button

    async def _scenario_click_welcome() -> str | None:
        app = AtlasTuiApp(initial_screen="welcome", theme="day")
        async with app.run_test(size=(110, 28)) as pilot:
            await pilot.pause()
            btn = app.screen.query_one("#btn-switch-classic", Button)
            await pilot.click(btn)
            await pilot.pause()
        return app.return_value

    async def _scenario_key_from_main() -> str | None:
        app = AtlasTuiApp(initial_screen="main", theme="day")
        async with app.run_test(size=(110, 28)) as pilot:
            await pilot.pause()
            await pilot.press("m")
            await pilot.pause()
        return app.return_value

    try:
        assert asyncio.run(_scenario_click_welcome()) == "classic:welcome"
        assert asyncio.run(_scenario_key_from_main()) == "classic:main"
    finally:
        set_display_theme("day")


def test_bidirectional_ui_switch_loop_in_cli_main(monkeypatch):
    import atlas.ui.cli as cli_mod
    import atlas.ui.tui.app as tui_app_mod
    from atlas.ui.cli import NidsAgentCli

    visited: list[tuple[str, str]] = []

    def _fake_welcome(self):
        visited.append(("classic", self._current_screen))
        return self._request_switch_to_tui("main")

    def _fake_main(self):
        visited.append(("classic", self._current_screen))
        self._running = False
        return None

    def _fake_run_tui(*, initial_screen="welcome", theme="day", cli=None):
        visited.append(("tui", initial_screen))
        if len(visited) == 1:
            return "classic:welcome"
        return "classic:main"

    monkeypatch.setattr(NidsAgentCli, "_welcome_menu", _fake_welcome)
    monkeypatch.setattr(NidsAgentCli, "_main_menu", _fake_main)
    monkeypatch.setattr(tui_app_mod, "run_tui", _fake_run_tui)

    cli_mod.main(["--tui"])
    assert visited == [
        ("tui", "welcome"),
        ("classic", "welcome"),
        ("tui", "main"),
        ("classic", "main"),
    ]
