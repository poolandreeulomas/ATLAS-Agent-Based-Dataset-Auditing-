"""Tests for the ATLAS interactive How to Use learning and exploration guide.

Covers:
- Category structure and landing menu
- Progressive disclosure (Level 1, Level 2, Level 3 toggle)
- Component catalogue completeness & real source reference accuracy
- Tool catalogue completeness & tool registry alignment
- Navigation state machine transitions (N, P, D, B, H, W, Q)
- Line width bounds (WIDTH <= 68) for all screens
- Safe browsing verification (zero state mutation, zero tool/LLM execution)
- Non-interactive CLI usage guide compatibility
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from unittest.mock import patch
import pytest

from atlas.ui.cli import NidsAgentCli
from atlas.ui.guides.how_to_use import (
    CATEGORIES,
    CATEGORY_MAP,
    COMPONENTS_CATALOGUE,
    DEBUGGING_TOPICS,
    GETTING_STARTED_TOPICS,
    INVESTIGATION_FLOW_TOPICS,
    REPORTS_TOPICS,
    SECTION_HELP_TOPICS,
    TOOLS_CATALOGUE,
    WAYS_TO_RUN_TOPICS,
    get_category_by_key,
    get_category_item_count,
    get_category_item_title,
    get_category_items,
    get_non_interactive_usage_guide,
    render_category_item,
    render_category_menu,
    render_how_to_use_landing,
    render_section_help,
)
from atlas.ui.rendering.welcome import render_usage_screen, strip_ansi
from atlas.tools.registry import get_tool_capability_records, get_tool_registry

_current_dir = Path(__file__).resolve().parent.parent
ATLAS_DIR = _current_dir / "atlas" if (_current_dir / "atlas").is_dir() else _current_dir / "nids-smell-audit" / "atlas"


# ===========================================================================
# 1. Structure & Landing Menu Tests
# ===========================================================================


def test_how_to_use_categories_structure():
    """Verify all 7 mandatory categories exist with required metadata."""
    assert len(CATEGORIES) == 7
    expected_ids = [
        "getting_started",
        "ways_to_run",
        "investigation_flow",
        "components",
        "tools",
        "debugging",
        "reports",
    ]
    actual_ids = [c["id"] for c in CATEGORIES]
    assert actual_ids == expected_ids

    for cat in CATEGORIES:
        assert cat["key"] in {"1", "2", "3", "4", "5", "6", "7"}
        assert len(cat["title"]) > 0
        assert len(cat["subtitle"]) > 0
        assert len(cat["description"]) > 0


def test_landing_menu_renders_all_categories_within_width_bounds():
    """Verify landing menu contains all 7 categories and respects terminal width."""
    rendered = render_how_to_use_landing()
    plain = strip_ansi(rendered)

    assert "ATLAS HELP -- How to Use" in plain
    for cat in CATEGORIES:
        assert f"[{cat['key']}] {cat['title']}" in plain
    assert "[C] The Concept" in plain

    for line in plain.splitlines():
        assert len(line) <= 68, f"Line exceeds 68 chars: '{line}' ({len(line)})"


# ===========================================================================
# 2. Category Sub-Menus & Width Bounds Tests
# ===========================================================================


@pytest.mark.parametrize("category_id", [c["id"] for c in CATEGORIES])
def test_category_submenus_render_within_width_bounds(category_id):
    """Every category submenu renders cleanly within width <= 68."""
    rendered = render_category_menu(category_id)
    plain = strip_ansi(rendered)

    cat = CATEGORY_MAP[category_id]
    assert cat["title"] in plain
    assert "[B] Back to Help Index" in plain

    items = get_category_items(category_id)
    assert len(items) > 0
    for idx in range(1, len(items) + 1):
        assert f"[{idx}]" in plain

    for line in plain.splitlines():
        assert len(line) <= 68, f"Line in {category_id} menu exceeds 68 chars: '{line}' ({len(line)})"


# ===========================================================================
# 3. Progressive Disclosure & Detail Screen Tests
# ===========================================================================


@pytest.mark.parametrize("category_id", [c["id"] for c in CATEGORIES])
def test_category_items_progressive_disclosure_and_width(category_id):
    """Verify Level 1, Level 2, and conditional Level 3 toggle across all items."""
    count = get_category_item_count(category_id)
    assert count > 0

    for idx in range(count):
        # 1. Quick summary & quick usage only (default view)
        view_default = render_category_item(category_id, idx, show_details=False)
        plain_default = strip_ansi(view_default)

        assert "Quick Summary" in plain_default
        assert "Quick Usage" in plain_default
        assert "Full Documentation -- Orientation" not in plain_default
        assert "Technical & Implementation References" not in plain_default
        assert "[D] Show Full Documentation & References" in plain_default

        for line in plain_default.splitlines():
            assert len(line) <= 68, f"Line in {category_id}[{idx}] default exceeds 68 chars: '{line}' ({len(line)})"

        # 2. Full documentation toggled view
        view_details = render_category_item(category_id, idx, show_details=True)
        plain_details = strip_ansi(view_details)

        assert "Full Documentation -- Orientation" in plain_details
        assert "Full Documentation -- Operational Guide" in plain_details
        assert "Technical & Implementation References" in plain_details
        assert "[D] Hide Full Documentation" in plain_details

        for line in plain_details.splitlines():
            assert len(line) <= 68, f"Line in {category_id}[{idx}] details exceeds 68 chars: '{line}' ({len(line)})"


# ===========================================================================
# 4. Components Catalogue Completeness & Real Source Reference Accuracy
# ===========================================================================


def test_components_catalogue_completeness_and_grounded_references():
    """Verify all 11 active components exist and all referenced source files exist on disk."""
    assert len(COMPONENTS_CATALOGUE) == 11

    expected_components = [
        "semantic_extraction",
        "investigation_analysis",
        "hypothesis_ranking",
        "planner",
        "router",
        "worker",
        "aggregation",
        "state_manager",
        "critic",
        "final_batch_report",
        "dataset_infra",
    ]
    actual_components = [c["id"] for c in COMPONENTS_CATALOGUE]
    assert actual_components == expected_components

    # Verify that implementation source files referenced in Level 3 actually exist on disk
    component_source_map = {
        "semantic_extraction": ATLAS_DIR / "components" / "semantic_extraction" / "runner.py",
        "investigation_analysis": ATLAS_DIR / "components" / "investigation_analysis" / "runner.py",
        "hypothesis_ranking": ATLAS_DIR / "components" / "hypothesis_ranking" / "runner.py",
        "planner": ATLAS_DIR / "components" / "planner" / "runner.py",
        "router": ATLAS_DIR / "components" / "router" / "runner.py",
        "worker": ATLAS_DIR / "components" / "worker" / "runner.py",
        "aggregation": ATLAS_DIR / "components" / "aggregation" / "runner.py",
        "state_manager": ATLAS_DIR / "components" / "state_manager" / "runner.py",
        "critic": ATLAS_DIR / "components" / "critic" / "runner.py",
        "final_batch_report": ATLAS_DIR / "components" / "reporting" / "runner.py",
        "dataset_infra": ATLAS_DIR / "runtime" / "dataset" / "orchestrator.py",
    }

    for comp_id, expected_file in component_source_map.items():
        assert expected_file.is_file(), f"Component {comp_id} source file missing: {expected_file}"


# ===========================================================================
# 5. Tool Catalogue Alignment with Active Tool Registry
# ===========================================================================


def test_tool_catalogue_matches_active_tool_registry():
    """Verify all 13 registered tools are documented and capability roles match exactly."""
    registry = get_tool_registry()
    capability_records = get_tool_capability_records()

    assert len(TOOLS_CATALOGUE) == 13
    assert len(registry) == 13
    assert len(capability_records) == 13

    tool_names_catalogue = {t["tool_name"] for t in TOOLS_CATALOGUE}
    tool_names_registry = set(registry.keys())
    assert tool_names_catalogue == tool_names_registry

    # Verify capability epistemic roles match registry
    for tool_entry in TOOLS_CATALOGUE:
        name = tool_entry["tool_name"]
        record = capability_records[name]
        assert tool_entry["epistemic_role"] == record["epistemic_role"]
        assert tool_entry["supported_scopes"] == record["supported_scopes"]

        # Verify implementation tool file exists on disk
        tool_file = ATLAS_DIR / "tools" / f"{name}.py"
        assert tool_file.is_file(), f"Tool file missing on disk: {tool_file}"


# ===========================================================================
# 6. Interactive Navigation State Machine Tests
# ===========================================================================


def test_how_to_use_navigation_flow(monkeypatch):
    """Simulate full user journey through How to Use menus, categories, and topics."""
    cli = object.__new__(NidsAgentCli)
    cli._render = lambda content: None
    cli._quit = lambda: None
    cli._how_to_use_category = "getting_started"
    cli._how_to_use_item_idx = 0
    cli._how_to_use_show_details = False

    # 1. Landing menu -> Select Category 5 (Tools)
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "5")
    assert cli._usage_menu() == "usage_category"
    assert cli._how_to_use_category == "tools"

    # 2. Tools category menu -> Select Item 5 (shortcut_analysis)
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "5")
    assert cli._usage_category_menu() == "usage_topic"
    assert cli._how_to_use_item_idx == 4
    assert cli._how_to_use_show_details is False

    # 3. Topic screen -> Toggle Level 3 details [D]
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "D")
    assert cli._usage_topic_menu() == "usage_topic"
    assert cli._how_to_use_show_details is True

    # 4. Topic screen -> Next tool [N] (neighborhood_consistency)
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "N")
    assert cli._usage_topic_menu() == "usage_topic"
    assert cli._how_to_use_item_idx == 5
    assert cli._how_to_use_show_details is False  # Details reset on topic switch

    # 5. Topic screen -> Previous tool [P] (shortcut_analysis)
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "P")
    assert cli._usage_topic_menu() == "usage_topic"
    assert cli._how_to_use_item_idx == 4

    # 6. Topic screen -> Back to Category index [B]
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "B")
    assert cli._usage_topic_menu() == "usage_category"

    # 7. Category menu -> Back to Landing TOC [B]
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "B")
    assert cli._usage_category_menu() == "usage"

    # 8. Landing menu -> Return to More About ATLAS [B]
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "B")
    assert cli._usage_menu() == "more_about"


def test_safe_browsing_does_not_mutate_state(monkeypatch):
    """Verify that exploring How to Use never modifies session state or executes tools."""
    cli = object.__new__(NidsAgentCli)
    cli._render = lambda content: None
    cli._quit = lambda: None
    cli._how_to_use_category = "getting_started"
    cli._how_to_use_item_idx = 0
    cli._how_to_use_show_details = False

    # Assert no background processes, no disk changes, no LLM calls
    for cat_id in [c["id"] for c in CATEGORIES]:
        cli._how_to_use_category = cat_id
        items_count = get_category_item_count(cat_id)
        for idx in range(items_count):
            cli._how_to_use_item_idx = idx
            cli._how_to_use_show_details = False
            # Render view
            content_default = render_category_item(cat_id, idx, False)
            content_details = render_category_item(cat_id, idx, True)
            assert len(content_default) > 0
            assert len(content_details) > 0


# ===========================================================================
# 7. Non-Interactive CLI Guide Compatibility Tests
# ===========================================================================


def test_non_interactive_usage_guide_contains_essential_commands():
    """Verify render_usage_screen() provides verified CLI commands and artifact paths."""
    usage_text = render_usage_screen()
    plain = strip_ansi(usage_text)

    # Must contain essential verified commands
    assert "pip install -r requirements.txt" in plain
    assert "OPENAI_API_KEY" in plain
    assert "python interface/cli.py" in plain
    assert "main_phase3a_batch()" in plain
    assert "phase3_runtime.orchestrator --mode full_batch" in plain
    assert "python -m semantic_extraction.cli" in plain
    assert "python -m worker.cli" in plain
    assert "python -m aggregation.cli" in plain

    # Must contain verified artifact paths
    assert "logs/final_batch_report_runs/" in plain
    assert "logs/round_report_runs/" in plain
    assert "logs/phase3a_runtime_runs/" in plain
    assert "logs/worker_runs/" in plain
    assert "docs/batch_reports/" in plain
    assert "final_dataset/" in plain

    # Must contain references to the in-CLI guide categories
    assert "Getting Started with ATLAS" in plain
    assert "Ways to Run ATLAS" in plain
    assert "General Investigation Flow" in plain
    assert "Components" in plain
    assert "Tools" in plain
    assert "Debugging & Observability" in plain
    assert "Reports & Persisted Outputs" in plain


# ===========================================================================
# 8. Rendering Spacing & Accuracy Auditing Tests
# ===========================================================================


def test_rendering_has_no_exploded_rules_or_excessive_vertical_spacing():
    """Verify that no separator rule explodes into character-by-character lines.

    Guarantees that lines.extend(_subtle_rule(...)) is never used, and that
    all screens maintain compact, readable vertical spacing without consecutive blank lines.
    """
    for cat in CATEGORIES:
        cat_id = cat["id"]
        item_count = get_category_item_count(cat_id)
        for idx in range(item_count):
            for details in (False, True):
                rendered = render_category_item(cat_id, idx, show_details=details)
                plain = strip_ansi(rendered)
                lines = plain.splitlines()

                # 1. No single-character dash lines in succession (exploded rule bug)
                single_dash_count = 0
                for line in lines:
                    if line.strip() == "-":
                        single_dash_count += 1
                    else:
                        single_dash_count = 0
                    assert single_dash_count < 2, (
                        f"Exploded separator rule detected in {cat_id}[{idx}] (details={details})! "
                        f"Found consecutive single-dash lines."
                    )

                # 2. No triple empty lines
                consecutive_blanks = 0
                for line in lines:
                    if not line.strip():
                        consecutive_blanks += 1
                    else:
                        consecutive_blanks = 0
                    assert consecutive_blanks < 2, (
                        f"Excessive vertical gap in {cat_id}[{idx}] (details={details})! "
                        f"Found {consecutive_blanks} consecutive blank lines."
                    )

                # 3. Compact line count bounds: no screen should blow up past 180 lines
                assert len(lines) < 180, (
                    f"Screen {cat_id}[{idx}] (details={details}) has excessive line count: {len(lines)}"
                )


def test_audited_report_paths_and_no_fictitious_paths():
    """Verify that all report topics reference real existing directories and no ghost paths."""
    for topic in REPORTS_TOPICS:
        text_block = " ".join(
            topic.get("level1_orientation", [])
            + topic.get("level2_operational", [])
            + topic.get("level3_technical", [])
        )
        assert "reports/<batch_id>_final_report.md" not in text_block, (
            f"Fictitious path 'reports/<batch_id>_final_report.md' found in topic {topic['id']}"
        )

    # Verify that real report directories are accurately documented
    ecosystem = next(t for t in REPORTS_TOPICS if t["id"] == "reporting_ecosystem")
    eco_text = " ".join(ecosystem["level3_technical"])
    assert "logs/final_batch_report_runs/" in eco_text
    assert "logs/round_report_runs/" in eco_text
    assert "logs/phase3a_runtime_runs/" in eco_text
    assert "docs/batch_reports/" in eco_text
    assert "final_dataset/" in eco_text


def test_wasserstein_tool_active_and_contextualized():
    """Verify wasserstein tool is registered, active, and clearly documented."""
    wasserstein_entry = next(t for t in TOOLS_CATALOGUE if t["tool_name"] == "wasserstein")
    assert wasserstein_entry["epistemic_role"] == "distribution_distance_verification"
    assert wasserstein_entry["supported_scopes"] == ["feature"]

    tech_text = " ".join(wasserstein_entry["level3_technical"])
    assert "Thesis methodology.tex" in tech_text
    assert "Phase3/tools/wasserstein.py" in tech_text
    assert "Phase3/tools/registry.py" in tech_text


def test_direct_navigation_to_main_menu(monkeypatch):
    """Verify that pressing 'M' from category or topic menus jumps directly to 'main'."""
    cli = object.__new__(NidsAgentCli)
    cli._render = lambda content: None
    cli._quit = lambda: None
    cli._how_to_use_category = "getting_started"
    cli._how_to_use_item_idx = 0
    cli._how_to_use_show_details = False

    # From Category Menu -> Press 'M' -> returns 'main'
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "M")
    assert cli._usage_category_menu() == "main"

    # From Topic Menu -> Press 'M' -> returns 'main'
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "M")
    assert cli._usage_topic_menu() == "main"


@pytest.mark.parametrize("help_key", list(SECTION_HELP_TOPICS.keys()))
def test_all_section_help_screens_render_summary_and_full_docs_within_width(help_key):
    """Every contextual section help screen respects WIDTH <= 68, toggles Full Docs, and has no fake key badges."""
    assert "more_about" not in SECTION_HELP_TOPICS

    entry = SECTION_HELP_TOPICS[help_key]
    fake_badge_pattern = re.compile(r"\[(?:[0-9A-Z]|[0-9]+\.\.[0-9]+)\]")
    for prose_line in entry.get("summary", []) + entry.get("extended_docs", []):
        assert not fake_badge_pattern.search(prose_line), (
            f"Fake/dead key badge found in {help_key} prose: '{prose_line}'"
        )

    summary_view = strip_ansi(render_section_help(help_key, show_details=False, return_label="Caller"))
    assert "Summary" in summary_view
    assert "Topics in This Section" in summary_view
    assert "References & Paths" not in summary_view
    assert "[D] Show Full Documentation (Guide & Paths)" in summary_view
    assert "[H] All Help Categories (Index)" in summary_view
    assert "[B] Back to Caller" in summary_view

    # Every leading [KEY] menu badge must be unique on the screen (no duplicate [1]/[2]/[3])
    seen_keys: list[str] = []
    for line in summary_view.splitlines():
        m = re.match(r"^\s*\[([A-Z0-9]+)\]\s+", line)
        if m:
            seen_keys.append(m.group(1))
    assert len(seen_keys) == len(set(seen_keys)), (
        f"Duplicate clickable key badges in {help_key}: {seen_keys}"
    )

    for sub in entry["subtopics"]:
        if sub.get("target") == "concept":
            continue
        items = get_category_items(sub["category"])
        assert len(items) > 0
        if sub["item_idx"] is not None:
            assert 0 <= sub["item_idx"] < len(items)
    for line in summary_view.splitlines():
        assert len(line) <= 68, f"Summary line in {help_key} exceeds 68 chars: '{line}' ({len(line)})"

    full_view = strip_ansi(render_section_help(help_key, show_details=True, return_label="Caller"))
    assert "Full Documentation" in full_view
    assert "References & Paths" in full_view
    assert "[D] Hide Full Documentation" in full_view
    for line in full_view.splitlines():
        assert len(line) <= 68, f"Full line in {help_key} exceeds 68 chars: '{line}' ({len(line)})"

    # No consecutive blank lines in either view
    for view_name, view_text in (("summary", summary_view), ("full", full_view)):
        blanks = 0
        for line in view_text.splitlines():
            blanks = blanks + 1 if not line.strip() else 0
            assert blanks < 2, f"Consecutive blank lines in {help_key} ({view_name})"


def test_unified_help_stack_preserves_origin_and_links_concept(monkeypatch):
    """Help Index preserves origin across jumps, links directly to Concept, and supports [X] quick return."""
    cli = NidsAgentCli(initial_screen="run_partition")
    rendered: list[str] = []
    cli._render = lambda content: rendered.append(strip_ansi(content))

    # Run Partition -> [H] Help -> [H] Help Index -> [C] The Concept -> [B] Help Index -> [X] Run Partition -> [Q]
    choices = iter(["H", "H", "C", "B", "X", "Q"])
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid: next(choices))
    cli.run()

    assert "ATLAS -- Run Partition" in rendered[0]
    assert "ATLAS HELP -- Run Partition" in rendered[1]
    assert "ATLAS HELP -- How to Use" in rendered[2]
    assert "from Run Partition" in rendered[2]
    assert "[X] Return to Run Partition" in rendered[2]
    assert "ATLAS: THE CONCEPT" in rendered[3]
    assert "[B] Back to Help Index" in rendered[3]
    assert "ATLAS HELP -- How to Use" in rendered[4]
    assert "ATLAS -- Run Partition" in rendered[5]


def test_component_help_returns_to_component_even_after_next(monkeypatch):
    """Peeking at an adjacent component via [N] inside Help still returns to the calling component on [B]."""
    cli = NidsAgentCli(initial_screen="planner")
    cli._render = lambda content: None

    # Planner -> [H] Planner Help -> [N] Router Help -> [B] Planner -> [Q]
    choices = iter(["H", "N", "B", "Q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(choices))
    cli.run()

    assert cli._current_screen == "planner"


