"""Tests verifying native Textual TUI parity across all debugging components."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from atlas.ui.cli import NidsAgentCli
from atlas.ui.tui.app import AtlasTuiApp
from atlas.ui.tui.inspector_formatters import get_component_subviews, render_component_subview
from atlas.ui.tui.screens.components import (
    COMPONENT_SPECS,
    ComponentHubScreen,
    ComponentRunInspectorScreen,
    SavedComponentRunsScreen,
    ToolInventoryScreen,
    _import_callable,
)
from atlas.ui.tui.screens.console import DebuggingComponentsScreen
from atlas.ui.tui.screens.dataset import DatasetHubScreen


def test_all_component_specs_have_valid_callables_and_cli_hooks():
    expected_keys = {
        "semantic_extraction",
        "investigation_analysis",
        "hypothesis_ranking",
        "planner",
        "router",
        "worker",
        "aggregation",
        "inter_hypothesis_aggregation",
        "state_manager",
        "critic",
        "final_batch_report",
        "partition_memory",
        "coverage_builder",
        "dataset_merger",
        "tools",
    }
    assert set(COMPONENT_SPECS.keys()) == expected_keys

    cli = object.__new__(NidsAgentCli)
    for key, spec in COMPONENT_SPECS.items():
        list_fn = _import_callable(*spec.list_dirs_path)
        load_fn = _import_callable(*spec.load_bundle_path)
        assert callable(list_fn), f"{key} list_dirs not callable"
        assert callable(load_fn), f"{key} load_bundle not callable"
        if spec.cli_run_method is not None:
            assert hasattr(cli, spec.cli_run_method), f"{key} missing CLI method {spec.cli_run_method}"
        if spec.cli_context_loader is not None:
            assert hasattr(cli, spec.cli_context_loader), f"{key} missing CLI loader {spec.cli_context_loader}"


def test_debugging_components_menu_has_native_handler_for_every_item():
    screen = DebuggingComponentsScreen()
    items = [item for item in screen._menu_items() if item is not None]
    for item in items:
        assert (
            item.id in COMPONENT_SPECS
            or item.id in {"analyze", "dataset_runtime"}
        ), f"Unmapped debugging item: {item.id}"


def test_inspector_formatters_cover_critic_v3_and_extra_components():
    # Critic v3 inter_round
    critic_ir = {
        "component_run": {"status": "ok", "model_name": "gpt-5", "round_id": "round-002", "mode": "inter_round", "schema_version": "phase3a.critic.v3"},
        "critic_dossier": {"world_and_budget": {"round_index": 2, "max_rounds": 3}},
        "critic_observations_payload": {
            "mode": "inter_round",
            "round_verdict": "CONTINUE",
            "round_verdict_rationale": "h3 still untested.",
            "rubric": {
                "substantive_progress": {"verdict": "CONCERN", "rationale": "Reworded gap."},
                "inquiry_and_routing": {"verdict": "FAIL", "rationale": "Router dropped check."},
            },
            "directives": [{
                "directive_id": "d_001",
                "target_module": "hypothesis_ranking",
                "action": "rotate_in",
                "priority": "high",
                "hypothesis_ids": ["h3"],
                "cited_refs": ["call_1"],
                "rationale": "Never selected.",
                "instruction": "Select h3 next round.",
            }],
        },
        "validation_report": {"ok": True},
        "runtime_metrics": {"duration_ms": 1200, "retries_used": 0},
    }
    md0 = render_component_subview("critic", "Critic", critic_ir, "0")
    assert "5-Axis Rubric" in md0
    assert "CONTINUE" in md0
    assert "d_001" in md0
    assert "Select h3 next round." in md0
    md1 = render_component_subview("critic", "Critic", critic_ir, "1")
    assert "critic_dossier" in md1

    # Critic v3 final_audit
    critic_fa = {
        "component_run": {"status": "ok", "mode": "final_audit"},
        "critic_observations_payload": {
            "mode": "final_audit",
            "overall_audit_verdict": "NEEDS_CAVEATS",
            "overall_rationale": "Small class caveat.",
            "claim_verification_ledger": [{
                "claim_id": "c1",
                "hypothesis_id": "h1",
                "finding_excerpt": "Port shortcut 0.94",
                "status": "QUALIFIED",
                "report_action": "include_with_caveat",
                "caveat_or_reason": "Heartbleed n=11.",
            }],
            "unaddressed_blind_spots": ["row_order_leakage_analysis not run"],
        },
        "validation_report": {"ok": True},
    }
    md_fa = render_component_subview("critic", "Critic", critic_fa, "0")
    assert "Claim Verification Ledger" in md_fa
    assert "NEEDS_CAVEATS" in md_fa
    assert "Heartbleed n=11." in md_fa

    # Report subviews
    assert get_component_subviews("final_batch_report")[1] == ("1", "Report")
    assert get_component_subviews("dataset_merger")[1] == ("1", "Report")
    rep_md = render_component_subview(
        "final_batch_report",
        "Final Report",
        {"component_run": {"status": "ok"}, "report_markdown": "# Hello Audit\n\nBody text."},
        "1",
    )
    assert "# Hello Audit" in rep_md

    # Tools / partition_memory / coverage_builder / dataset_merger
    for kind, bundle, expected in (
        ("tools", {"component_run": {"status": "ok", "tool_name": "shortcut_analysis"}, "parsed_output": {"acc": 0.9}}, "shortcut_analysis"),
        ("partition_memory", {"component_run": {"status": "ok"}, "partition_memory": {"partition_name": "mon.csv"}}, "mon.csv"),
        ("coverage_builder", {"component_run": {"status": "ok"}, "dataset_memory": {"dataset_name": "cic"}}, "cic"),
        ("dataset_merger", {"component_run": {"status": "ok"}, "report_json": {"merged": True}, "report_markdown": "# Merged"}, "Merged"),
    ):
        assert expected in render_component_subview(kind, kind, bundle, "0") + render_component_subview(kind, kind, bundle, "1") + render_component_subview(kind, kind, bundle, "2")


def test_tui_navigation_through_component_hub_inspector_and_tools(tmp_path: Path, monkeypatch):
    # Create one fake saved critic v3 run
    critic_dir = tmp_path / "critic_run_001_18-12_round_001"
    critic_dir.mkdir(parents=True)
    obs_path = critic_dir / "critic_observations.json"
    dossier_path = critic_dir / "critic_dossier.json"
    input_path = critic_dir / "critic_input_bundle.json"
    val_path = critic_dir / "validation_report.json"
    met_path = critic_dir / "runtime_metrics.json"
    rep_path = critic_dir / "replay_metadata.json"
    prompt_path = critic_dir / "rendered_prompt.txt"
    raw_path = critic_dir / "raw_response.txt"
    comp_path = critic_dir / "component_run.json"

    obs_path.write_text(json.dumps({
        "batch_id": "b1",
        "round_id": "round-001",
        "mode": "inter_round",
        "round_verdict": "CONTINUE",
        "round_verdict_rationale": "Explore h2.",
        "rubric": {"substantive_progress": {"verdict": "PASS", "rationale": "Good."}},
        "directives": [],
        "critic_observations": [],
    }), encoding="utf-8")
    dossier_path.write_text(json.dumps({"mode": "inter_round", "world_and_budget": {"round_index": 1}}), encoding="utf-8")
    input_path.write_text(json.dumps({"batch_id": "b1", "round_id": "round-001"}), encoding="utf-8")
    val_path.write_text(json.dumps({"ok": True}), encoding="utf-8")
    met_path.write_text(json.dumps({"duration_ms": 500}), encoding="utf-8")
    rep_path.write_text(json.dumps({}), encoding="utf-8")
    prompt_path.write_text("PROMPT_BODY", encoding="utf-8")
    raw_path.write_text("{}", encoding="utf-8")
    comp_path.write_text(json.dumps({
        "component": "critic",
        "batch_id": "b1",
        "round_id": "round-001",
        "status": "ok",
        "validation_ok": True,
        "mode": "inter_round",
        "round_verdict": "CONTINUE",
        "model_name": "gpt-6-luna",
        "artifact_paths": {
            "component_run_path": str(comp_path),
            "critic_input_bundle_path": str(input_path),
            "critic_observations_path": str(obs_path),
            "critic_dossier_path": str(dossier_path),
            "validation_report_path": str(val_path),
            "runtime_metrics_path": str(met_path),
            "replay_metadata_path": str(rep_path),
            "rendered_prompt_path": str(prompt_path),
            "raw_response_path": str(raw_path),
        },
    }), encoding="utf-8")

    import atlas.ui.tui.screens.components as comp_mod
    monkeypatch.setattr(
        comp_mod,
        "list_component_runs",
        lambda spec, limit=None: [critic_dir] if spec.key == "critic" else [],
    )

    async def _scenario() -> None:
        app = AtlasTuiApp(initial_screen="phase3a", theme="day")
        async with app.run_test(size=(110, 32)) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, DebuggingComponentsScreen)

            # Open Critic hub natively (no classic suspension!)
            app.screen.handle_action("critic")
            await pilot.pause()
            assert isinstance(app.screen, ComponentHubScreen)
            assert app.screen.spec.key == "critic"
            assert app._resolve_classic_target_screen() == "critic"

            # Open Saved Runs browser
            app.screen.handle_action("browse_saved")
            await pilot.pause()
            assert isinstance(app.screen, SavedComponentRunsScreen)
            assert app.screen.query_one("#comp-runs-table").row_count == 1  # type: ignore[attr-defined]

            # Open Inspector on the saved run and switch tabs
            app.open_component_inspector("critic", critic_dir)
            await pilot.pause()
            assert isinstance(app.screen, ComponentRunInspectorScreen)
            for tab in ("0", "1", "2", "3", "4", "5"):
                app.screen.action_subview(tab)
                await pilot.pause()

            # Navigate to previously-broken partition_memory hub
            app.open_component_hub("partition_memory")
            await pilot.pause()
            assert isinstance(app.screen, ComponentHubScreen)
            assert app.screen.spec.key == "partition_memory"

            # Navigate to Tools hub -> Tool Inventory
            app.open_component_hub("tools")
            await pilot.pause()
            app.screen.handle_action("tool_inventory")
            await pilot.pause()
            assert isinstance(app.screen, ToolInventoryScreen)
            assert app.screen.query_one("#tool-inv-table").row_count >= 13  # type: ignore[attr-defined]

            # dataset_runtime routes straight to native DatasetHubScreen
            app.push_screen("phase3a")
            await pilot.pause()
            app.screen.handle_action("dataset_runtime")  # type: ignore[attr-defined]
            await pilot.pause()
            assert isinstance(app.screen, DatasetHubScreen)

    asyncio.run(_scenario())
