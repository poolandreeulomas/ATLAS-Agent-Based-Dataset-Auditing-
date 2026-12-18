"""Tests for the ATLAS terminal welcome experience, concept section, and navigation."""

from __future__ import annotations

import os
from unittest.mock import patch
import pytest

from atlas.ui.cli import NidsAgentCli, SessionConfig, main
from atlas.ui.rendering.welcome import (
    ATLAS_DESCRIPTION,
    ATLAS_DESCRIPTOR,
    ATLAS_NAME,
    ATLAS_TAGLINE,
    ATLAS_VERSION,
    CONCEPT_CHAPTERS,
    get_ascii_logo,
    is_color_supported,
    render_all_concept_chapters,
    render_concept_chapter,
    render_concept_toc,
    render_usage_screen,
    render_welcome_screen,
    strip_ansi,
    style,
)


# ===========================================================================
# 1. Welcome Screen Rendering Tests
# ===========================================================================


def test_ascii_logo_contains_brand_and_mountain_geometry():
    logo_plain = get_ascii_logo(colored=False)
    assert "/\\" in logo_plain
    assert "/_/    \\__/\\_\\" in logo_plain
    assert "A  T  L  A  S" in logo_plain
    assert ATLAS_DESCRIPTOR in logo_plain
    assert ATLAS_TAGLINE in logo_plain

    # Verify line width stays within standard 68-char boundary
    for line in logo_plain.splitlines():
        assert len(line) <= 68


def test_welcome_screen_renders_all_required_components():
    screen = render_welcome_screen(dataset_name="demo_partition.csv")
    screen_plain = strip_ansi(screen)

    # Visual identity & wordmark
    assert "A  T  L  A  S" in screen_plain
    assert ATLAS_DESCRIPTOR in screen_plain
    assert ATLAS_TAGLINE in screen_plain

    # Short accurate description
    assert "ATLAS is an agent-based framework for systematic dataset" in screen_plain
    assert "auditing." in screen_plain
    assert "hypothesis-driven analysis" in screen_plain
    assert "tool-assisted exploration" in screen_plain
    assert "evidence collection" in screen_plain

    # Metadata & version
    assert ATLAS_VERSION in screen_plain
    assert "demo_partition.csv" in screen_plain

    # Menu options
    assert "[1] Use ATLAS" in screen_plain
    assert "[2] Paper" in screen_plain
    assert "[3] More About ATLAS" in screen_plain
    assert "[0] Exit" in screen_plain
    assert "Thesis Experiments" not in screen_plain


def test_welcome_screen_width_bounds():
    screen = render_welcome_screen()
    screen_plain = strip_ansi(screen)
    for line in screen_plain.splitlines():
        assert len(line) <= 68


# ===========================================================================
# 2. Concept Section Rendering & Thesis Faithfulness Tests
# ===========================================================================


def test_concept_chapters_grounded_in_thesis_analogy():
    assert len(CONCEPT_CHAPTERS) == 5

    # Chapter 1: Territory & Cities -> Dataset & Partitions
    chap1 = CONCEPT_CHAPTERS[0]
    assert "Unfamiliar Territory" in chap1["title"]
    assert "unknown continent" in chap1["thesis_quote"].lower()
    chap1_text = " ".join(chap1["explanation"])
    assert "CIC-IDS2017" in chap1_text or "benchmark" in chap1_text
    assert "shortcut" in chap1_text
    assert "divide-and-conquer" in chap1_text

    # Chapter 2: Aerial Survey & Leads -> Substrate & Hypotheses
    chap2 = CONCEPT_CHAPTERS[1]
    assert "Aerial Survey" in chap2["title"]
    assert "sketch an initial map" in chap2["thesis_quote"].lower()
    chap2_text = " ".join(chap2["explanation"])
    assert "semantic substrate" in chap2_text
    assert "hypothesis generation" in chap2_text
    assert "hypothesis ranking" in chap2_text

    # Chapter 3: Expeditions, Workers & Analytical Instruments
    chap3 = CONCEPT_CHAPTERS[2]
    assert "Analytical Instruments" in chap3["title"]
    assert "specialized explorers equipped with different instruments" in chap3["thesis_quote"].lower()
    chap3_text = " ".join(chap3["explanation"])
    assert "Router" in chap3_text
    assert "Worker" in chap3_text
    assert "ReAct" in chap3_text

    # Verify all 8 analytical tools are explicitly documented
    for tool_name in [
        "feature_summary",
        "cardinality_analysis",
        "distribution_analysis",
        "feature_relation",
        "dependency_concentration",
        "shortcut_analysis",
        "neighborhood_consistency",
        "duplication_analysis",
    ]:
        assert tool_name in chap3_text

    # Chapter 4: Synthesis, State Evolution & The Unified Atlas
    chap4 = CONCEPT_CHAPTERS[3]
    assert "Unified Atlas" in chap4["title"]
    assert "consolidated into a unified atlas" in chap4["thesis_quote"].lower()
    chap4_text = " ".join(chap4["explanation"])
    assert "Hypothesis Aggregation" in chap4_text
    assert "State Manager" in chap4_text
    assert "Critic" in chap4_text
    assert "Coverage Builder" in chap4_text or "Dataset Merger" in chap4_text

    # Chapter 5: Analogy vs Architecture Mapping Table
    chap5 = CONCEPT_CHAPTERS[4]
    chap5_text = " ".join(chap5["explanation"])
    assert "Unknown Continent" in chap5_text
    assert "Complete Benchmark Dataset" in chap5_text
    assert "Specialized Tools" in chap5_text
    assert "The Completed Atlas" in chap5_text


def test_concept_toc_renders_navigation():
    toc = render_concept_toc()
    toc_plain = strip_ansi(toc)
    assert "ATLAS: THE CONCEPT" in toc_plain
    assert "[1] The Unfamiliar Territory" in toc_plain
    assert "[2] The Aerial Survey" in toc_plain
    assert "[3] Expeditions, Workers" in toc_plain
    assert "[4] Synthesis, State Evolution" in toc_plain
    assert "[5] Analogy vs. Architecture" in toc_plain
    assert "[T] Table of Contents" in toc_plain or "[A] Read Full Narrative" in toc_plain
    assert "[B] Back to More About ATLAS" in toc_plain
    assert "[W] Welcome Screen" in toc_plain


def test_concept_individual_chapters_render_navigation_controls():
    # First chapter: has Next, but no Prev
    chap0 = strip_ansi(render_concept_chapter(0))
    assert "[N] Next Chapter" in chap0
    assert "[P] Previous Chapter" not in chap0
    assert "[T] Table of Contents" in chap0
    assert "[B] Back to More About ATLAS" in chap0
    assert "[W] Welcome Screen" in chap0
    for line in chap0.splitlines():
        assert len(line) <= 68

    # Middle chapter: has both Next and Prev
    chap2 = strip_ansi(render_concept_chapter(2))
    assert "[N] Next Chapter" in chap2
    assert "[P] Previous Chapter" in chap2

    # Last chapter: has Prev, but no Next
    chap4 = strip_ansi(render_concept_chapter(4))
    assert "[N] Next Chapter" not in chap4
    assert "[P] Previous Chapter" in chap4


def test_render_all_concept_chapters_combines_full_story():
    full_narrative = strip_ansi(render_all_concept_chapters())
    assert "ATLAS: THE CONCEPT -- FULL NARRATIVE" in full_narrative
    assert "Chapter 1 of 5" in full_narrative
    assert "Chapter 5 of 5" in full_narrative


# ===========================================================================
# 3. How to Use ATLAS Rendering Tests
# ===========================================================================


def test_usage_screen_contains_verified_commands_and_paths():
    usage = render_usage_screen()
    usage_plain = strip_ansi(usage)

    # Prerequisites & Environment
    assert "pip install -r requirements.txt" in usage_plain
    assert "OPENAI_API_KEY" in usage_plain

    # Interactive launcher
    assert "python interface/cli.py" in usage_plain

    # Non-interactive / Batch orchestrator
    assert "main_phase3a_batch()" in usage_plain
    assert "phase3_runtime.orchestrator --mode full_batch" in usage_plain

    # Component CLIs
    assert "python -m semantic_extraction.cli" in usage_plain
    assert "python -m worker.cli" in usage_plain
    assert "python -m aggregation.cli" in usage_plain

    # Verified artifact directories
    assert "logs/final_batch_report_runs/" in usage_plain
    assert "logs/round_report_runs/" in usage_plain
    assert "logs/phase3a_runtime_runs/" in usage_plain
    assert "logs/worker_runs/" in usage_plain
    assert "docs/batch_reports/" in usage_plain
    assert "final_dataset/" in usage_plain


# ===========================================================================
# 4. Interactive Navigation & State Transition Tests
# ===========================================================================


def test_welcome_menu_routes_to_main_menu(monkeypatch):
    cli = object.__new__(NidsAgentCli)
    cli._get_selected_dataset_label = lambda: "test_dataset.csv"
    cli._render = lambda content: setattr(cli, "_last_rendered", content)
    cli._quit = lambda: None
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "1")

    next_screen = cli._welcome_menu()
    assert next_screen == "main"


def test_welcome_menu_routes_to_paper(monkeypatch):
    cli = object.__new__(NidsAgentCli)
    cli._get_selected_dataset_label = lambda: "test_dataset.csv"
    cli._render = lambda content: setattr(cli, "_last_rendered", content)
    cli._quit = lambda: None
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "2")

    next_screen = cli._welcome_menu()
    assert next_screen == "paper"


def test_welcome_menu_routes_to_more_about(monkeypatch):
    cli = object.__new__(NidsAgentCli)
    cli._get_selected_dataset_label = lambda: "test_dataset.csv"
    cli._render = lambda content: setattr(cli, "_last_rendered", content)
    cli._quit = lambda: None
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "3")

    next_screen = cli._welcome_menu()
    assert next_screen == "more_about"


def test_more_about_menu_routes_without_redundant_help(monkeypatch):
    cli = NidsAgentCli(initial_screen="more_about")
    cli._render = lambda content: setattr(cli, "_last_rendered", strip_ansi(content))

    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: (assert_no_h(valid_choices), "1")[1])
    def assert_no_h(valid_choices):
        assert "H" not in valid_choices
    assert cli._more_about_menu() == "usage"
    assert "[1] Help & How to Use ATLAS" in cli._last_rendered
    assert "[2] The Concept" in cli._last_rendered
    assert "[3] Components (11 Active Stages)" in cli._last_rendered
    assert "[4] Analytical Tools (13 Tools)" in cli._last_rendered
    assert "[H] Help" not in cli._last_rendered
    for line in cli._last_rendered.splitlines():
        assert len(line) <= 68

    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "2")
    assert cli._more_about_menu() == "concept"

    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "3")
    assert cli._more_about_menu() == "usage_category"
    assert cli._how_to_use_category == "components"
    assert cli._help_origin == ("more_about", "More About ATLAS")

    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "4")
    assert cli._more_about_menu() == "usage_category"
    assert cli._how_to_use_category == "tools"
    assert cli._help_origin == ("more_about", "More About ATLAS")

    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "B")
    assert cli._more_about_menu() == "welcome"


def test_welcome_menu_exit_with_zero_or_q(monkeypatch):
    cli = object.__new__(NidsAgentCli)
    cli._get_selected_dataset_label = lambda: "test_dataset.csv"
    cli._render = lambda content: None
    cli._running = True
    cli._quit = lambda: setattr(cli, "_running", False)

    # Choice "0"
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "0")
    next_screen = cli._welcome_menu()
    assert next_screen is None
    assert cli._running is False

    # Choice "Q"
    cli._running = True
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "Q")
    next_screen = cli._welcome_menu()
    assert next_screen is None
    assert cli._running is False


def test_main_menu_can_return_to_welcome_screen(monkeypatch):
    cli = object.__new__(NidsAgentCli)
    cli.session_config = SessionConfig(dataset_name="dataset.csv")
    cli._last_run = None
    cli._running = True
    cli._render = lambda content: None
    cli._count_persisted_runs = lambda: 0
    cli._get_selected_dataset_label = lambda: "dataset.csv"
    cli._quit = lambda: None

    # Choice "B"
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "B")
    assert cli._main_menu() == "welcome"

    # Choice "0"
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "0")
    assert cli._main_menu() == "welcome"

    # Choice "W"
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "W")
    assert cli._main_menu() == "welcome"


def test_concept_navigation_and_return_to_welcome(monkeypatch):
    cli = object.__new__(NidsAgentCli)
    cli._concept_chapter_idx = 0
    cli._render = lambda content: None
    cli._wait_for_enter = lambda *args: None
    cli._quit = lambda: None

    # TOC -> Chapter 3
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "3")
    next_screen = cli._concept_menu()
    assert next_screen == "concept_chapter"
    assert cli._concept_chapter_idx == 2  # 0-indexed

    # In Chapter 3 -> Next Chapter
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "N")
    next_screen = cli._concept_chapter_menu()
    assert next_screen == "concept_chapter"
    assert cli._concept_chapter_idx == 3

    # In Chapter 4 -> Previous Chapter
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "P")
    next_screen = cli._concept_chapter_menu()
    assert next_screen == "concept_chapter"
    assert cli._concept_chapter_idx == 2

    # In Chapter -> Table of contents
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "T")
    assert cli._concept_chapter_menu() == "concept"

    # From TOC -> Back to more_about
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "B")
    assert cli._concept_menu() == "more_about"


def test_usage_menu_navigation(monkeypatch):
    cli = object.__new__(NidsAgentCli)
    cli._render = lambda content: None
    cli._quit = lambda: None
    cli._how_to_use_category = "getting_started"
    cli._how_to_use_item_idx = 0
    cli._how_to_use_show_details = False

    # Usage -> Return to more_about
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "B")
    assert cli._usage_menu() == "more_about"

    # Usage -> Enter ATLAS main menu via [M]
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "M")
    assert cli._usage_menu() == "main"

    # Usage -> Open Category 1 (Getting Started)
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "1")
    assert cli._usage_menu() == "usage_category"
    assert cli._how_to_use_category == "getting_started"

    # Usage -> Open Category 4 (Components)
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "4")
    assert cli._usage_menu() == "usage_category"
    assert cli._how_to_use_category == "components"

    # Category -> Select Item 1 -> usage_topic
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "1")
    assert cli._usage_category_menu() == "usage_topic"
    assert cli._how_to_use_item_idx == 0

    # Topic -> Toggle details [D]
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "D")
    assert cli._usage_topic_menu() == "usage_topic"
    assert cli._how_to_use_show_details is True

    # Topic -> Next Item [N]
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "N")
    assert cli._usage_topic_menu() == "usage_topic"
    assert cli._how_to_use_item_idx == 1
    assert cli._how_to_use_show_details is False

    # Topic -> Previous Item [P]
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "P")
    assert cli._usage_topic_menu() == "usage_topic"
    assert cli._how_to_use_item_idx == 0

    # Topic -> Back to Category [B]
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "B")
    assert cli._usage_topic_menu() == "usage_category"

    # Category -> Back to Usage TOC [B]
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "B")
    assert cli._usage_category_menu() == "usage"


# ===========================================================================
# 5. Non-Interactive CLI Arguments and Degradation Tests
# ===========================================================================


def test_cli_version_flag_exits_non_interactively(capsys):
    main(["--version"])
    captured = capsys.readouterr()
    assert ATLAS_NAME in captured.out
    assert ATLAS_VERSION in captured.out
    assert ATLAS_DESCRIPTOR in captured.out


def test_cli_concept_flag_exits_non_interactively(capsys):
    main(["--concept"])
    captured = capsys.readouterr()
    assert "ATLAS: THE CONCEPT" in captured.out
    assert "Chapter 1 of 5" in captured.out


def test_cli_usage_flag_exits_non_interactively(capsys):
    main(["--usage"])
    captured = capsys.readouterr()
    assert "HOW TO USE ATLAS" in captured.out
    assert "pip install -r requirements.txt" in captured.out


def test_cli_skip_welcome_starts_at_main():
    cli = NidsAgentCli(initial_screen="main")
    assert cli._current_screen == "main"

    cli_default = NidsAgentCli()
    assert cli_default._current_screen == "welcome"


def test_color_degradation_with_no_color_environment(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    assert is_color_supported() is False

    styled = style("hello", "ochre", bold=True)
    assert styled == "hello"
    assert "\033" not in styled

    screen = render_welcome_screen()
    assert "\033" not in screen


def test_welcome_menu_invalid_choice_reprompts(monkeypatch, capsys):
    cli = object.__new__(NidsAgentCli)
    cli._get_selected_dataset_label = lambda: "test_dataset.csv"
    cli._render = lambda content: None
    cli._quit = lambda: None

    inputs = iter(["invalid_option", "9", "1"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    next_screen = cli._welcome_menu()
    assert next_screen == "main"
    captured = capsys.readouterr()
    assert "Invalid option." in captured.out


def test_cli_eof_handling_during_run(monkeypatch, capsys):
    cli = NidsAgentCli(initial_screen="welcome")
    cli._render = lambda content: None

    def raise_eof(prompt=""):
        raise EOFError()

    monkeypatch.setattr("builtins.input", raise_eof)

    with pytest.raises(EOFError):
        cli.run()

    # Now verify main() catches EOFError cleanly
    with patch("builtins.input", side_effect=EOFError):
        main([])
    captured = capsys.readouterr()
    assert "Exiting ATLAS" in captured.out


def test_direct_main_phase3a_batch_unaffected():
    import atlas.batch as main_module
    assert hasattr(main_module, "main_phase3a_batch")
    assert callable(main_module.main_phase3a_batch)
    assert hasattr(main_module, "main")
    assert callable(main_module.main)



def test_clean_refresh_without_pagination_and_compact_menu_heights(monkeypatch, capsys):
    cli = NidsAgentCli(initial_screen="main")
    long_screen = "\n".join(f"Line {i}" for i in range(1, 35))
    cli._render(long_screen)
    out = capsys.readouterr().out
    # Full screen is printed directly (no Page 1/N pagination footer) after clearing
    assert "Line 1\n" in out
    assert "Line 34" in out
    assert "Page 1/" not in out
    assert "\033[2J\033[3J\033[H" in out or "\033[3J\033[2J\033[H" in out

    # Primary menus stay compact
    welcome_lines = strip_ansi(render_welcome_screen(dataset_name="demo.csv")).splitlines()
    assert len(welcome_lines) <= 30
    for line in welcome_lines:
        assert len(line) <= 68


def test_display_mode_day_default_and_night_white_text_toggle(monkeypatch):
    from atlas.ui.rendering.terminal_ui import render_main_menu, render_session_config
    from atlas.ui.rendering.welcome import (
        _get_palette,
        get_display_theme,
        set_display_theme,
        toggle_display_theme,
    )

    try:
        set_display_theme("day")
        assert get_display_theme() == "day"

        # Welcome Screen shows Day (Default) and [T] toggle within WIDTH <= 68
        welcome_day = strip_ansi(render_welcome_screen(dataset_name="demo.csv"))
        assert "Display Mode: Day (Default)" in welcome_day
        assert "[T] Display Mode: Day (Default)" in welcome_day
        for line in welcome_day.splitlines():
            assert len(line) <= 68

        # Toggle from Welcome Screen via [T] (only menu with Display Mode)
        cli = NidsAgentCli(initial_screen="welcome")
        cli._render = lambda content: None
        choices = iter(["T", "1", "Q"])
        monkeypatch.setattr(cli, "_read_menu_choice", lambda valid: next(choices))
        cli.run()
        assert get_display_theme() == "night"

        # Verify Night mode palette uses crisp white for descriptions & body text
        monkeypatch.setenv("FORCE_COLOR", "1")
        monkeypatch.delenv("NO_COLOR", raising=False)
        pal_night = _get_palette()
        night_main = render_main_menu(
            model_name="gpt-4.1-mini",
            dataset_name="demo.csv",
            trace_enabled=False,
            max_steps=10,
            evaluation_window=5,
            stored_runs_count=0,
            has_cli_run=False,
        )
        assert f"{pal_night['bold']}{pal_night['amber']} Analyze Dataset (Run & Review){pal_night['reset']}" in night_main
        assert f"{pal_night['muted']}    Run a partition or full dataset audit, or inspect{pal_night['reset']}" in night_main
        assert "Display Mode" not in strip_ansi(night_main)
        assert pal_night["light_grey"] in {"\033[38;2;255;255;255m", "\033[97m"}
        assert pal_night["muted"] in {"\033[38;2;245;245;245m", "\033[97m"}

        # Session Config should not repeat Display Mode
        sess_night = strip_ansi(
            render_session_config(
                model_name="gpt-4.1-mini",
                planning_model_name="gpt-4.1-mini",
                worker_model_name="gpt-4.1-mini",
                synthesis_model_name="gpt-4.1-mini",
                dataset_name="demo.csv",
                trace_enabled=False,
                max_steps=10,
                evaluation_window=5,
            )
        )
        assert "Display Mode" not in sess_night

        # Welcome Screen reflects Night (White Text) within WIDTH <= 68
        welcome_night = strip_ansi(render_welcome_screen(dataset_name="demo.csv"))
        assert "Display Mode: Night (White Text)" in welcome_night
        assert "[T] Display Mode: Night (White Text)" in welcome_night
        for line in welcome_night.splitlines():
            assert len(line) <= 68

        # toggle_display_theme switches back to day
        assert toggle_display_theme() == "day"
    finally:
        set_display_theme("day")


def test_main_menu_and_runtime_menus_style_option_titles_bold_distinct_from_descriptions(monkeypatch):
    from atlas.ui.rendering.terminal_ui import (
        render_main_menu,
        render_phase3a_runtime_menu,
        render_run_partition_menu,
    )
    from atlas.ui.rendering.welcome import _get_palette

    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.delenv("NO_COLOR", raising=False)
    pal = _get_palette()
    bold_amber = f"{pal['bold']}{pal['amber']}"
    muted = pal["muted"]

    main_out = render_main_menu(
        model_name="gpt-4.1-mini",
        dataset_name="demo.csv",
        trace_enabled=False,
        max_steps=10,
        evaluation_window=5,
        stored_runs_count=0,
        has_cli_run=False,
    )
    assert f"{bold_amber} Analyze Dataset (Run & Review){pal['reset']}" in main_out
    assert f"{muted}    Run a partition or full dataset audit, or inspect{pal['reset']}" in main_out

    runtime_out = render_phase3a_runtime_menu(
        dataset_name="demo.csv",
        default_model_name="gpt-4.1-mini",
        planning_model_name="gpt-4.1-mini",
        worker_model_name="gpt-4.1-mini",
        synthesis_model_name="gpt-4.1-mini",
        latest_run_name=None,
    )
    assert f"{bold_amber} Run Partition{pal['reset']}" in runtime_out
    assert f"{muted}    Full Partition Audit, Full Round, Cognitive Chain,{pal['reset']}" in runtime_out

    partition_out = render_run_partition_menu(
        dataset_name="demo.csv",
        default_model_name="gpt-4.1-mini",
        planning_model_name="gpt-4.1-mini",
        worker_model_name="gpt-4.1-mini",
        synthesis_model_name="gpt-4.1-mini",
    )
    assert f"{bold_amber} Run Full Partition Audit (Recommended){pal['reset']}" in partition_out
    assert f"{muted}    Multi-round iterative audit + Final Partition Report.{pal['reset']}" in partition_out


def test_every_primary_menu_supports_back_and_welcome_screen(monkeypatch):
    from atlas.ui.rendering.terminal_ui import (
        render_dataset_runtime_menu,
        render_phase3a_components_menu,
        render_phase3a_runtime_menu,
        render_run_partition_menu,
        render_session_config,
        render_tools_menu,
    )

    screens = [
        render_phase3a_components_menu(),
        render_phase3a_runtime_menu(
            dataset_name="demo.csv",
            default_model_name="gpt-4.1-mini",
            planning_model_name="gpt-4.1-mini",
            worker_model_name="gpt-4.1-mini",
            synthesis_model_name="gpt-4.1-mini",
            latest_run_name=None,
        ),
        render_run_partition_menu(
            dataset_name="demo.csv",
            default_model_name="gpt-4.1-mini",
            planning_model_name="gpt-4.1-mini",
            worker_model_name="gpt-4.1-mini",
            synthesis_model_name="gpt-4.1-mini",
        ),
        render_tools_menu(dataset_name="demo.csv", latest_run_name=None, selected_tool_name=None),
        render_dataset_runtime_menu(dataset_name="demo.csv", latest_run_id=None),
        render_session_config(
            model_name="gpt-4.1-mini",
            planning_model_name="gpt-4.1-mini",
            worker_model_name="gpt-4.1-mini",
            synthesis_model_name="gpt-4.1-mini",
            dataset_name="demo.csv",
            trace_enabled=False,
            max_steps=10,
            evaluation_window=5,
        ),
    ]
    for scr in screens:
        plain = strip_ansi(scr)
        assert "[B] Back" in plain
        assert "[W] Welcome Screen" in plain

    for start_screen in ("phase3a", "phase3a_runtime", "run_partition", "tools", "dataset_runtime", "session", "concept", "usage"):
        cli = NidsAgentCli(initial_screen=start_screen)
        cli._render = lambda content: None
        choices = iter(["W", "Q"])
        monkeypatch.setattr(cli, "_read_menu_choice", lambda valid: next(choices))
        monkeypatch.setattr(cli, "_read_letter_choice", lambda valid: next(choices))
        cli.run()
        assert cli._current_screen == "welcome"


def test_main_menu_presents_analyze_dataset_and_debugging_options():
    from atlas.ui.rendering.terminal_ui import render_main_menu
    output = render_main_menu(
        model_name="gpt-4.1-mini",
        dataset_name="test_data.csv",
        trace_enabled=False,
        max_steps=10,
        evaluation_window=5,
        stored_runs_count=0,
        has_cli_run=False,
    )
    assert "[1] Analyze Dataset (Run & Review)" in output
    assert "[2] Debugging Components (Inspect & Debug)" in output
    assert "[3] Session Configuration" in output
    assert "[H] Help (Quick Guide)" in output
    assert "Thesis Experiments" not in output


def test_main_menu_selection_routes_to_phase3a_runtime(monkeypatch):
    cli = NidsAgentCli(initial_screen="main")
    cli._render = lambda content: None
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "1")
    next_screen = cli._main_menu()
    assert next_screen == "phase3a_runtime"


def test_main_menu_analyze_dataset_and_run_partition_navigation(monkeypatch):
    cli = NidsAgentCli(initial_screen="main")
    rendered_screens = []
    cli._render = lambda content: rendered_screens.append(content)

    # 1. Main menu -> '1' (Analyze Dataset)
    # 2. Analyze Dataset -> '1' (Run Partition)
    # 3. Run Partition -> 'Q' (Quit)
    choices = iter(["1", "1", "Q"])
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: next(choices))

    cli.run()

    assert len(rendered_screens) >= 3
    assert "[1] Analyze Dataset (Run & Review)" in rendered_screens[0]
    assert "ATLAS -- Analyze Dataset" in rendered_screens[1]
    assert "[1] Run Partition" in rendered_screens[1]
    assert "[2] Run Full Dataset" in rendered_screens[1]
    assert "<planned>" not in rendered_screens[1]
    assert "ATLAS -- Run Partition" in rendered_screens[2]
    assert "[1] Run Full Partition Audit (Recommended)" in rendered_screens[2]
    assert "[2] Run Full Round" in rendered_screens[2]
    assert "[3] Run Only Cognitive Chain" in rendered_screens[2]
    assert "[4] Run Workers (Execution Only)" in rendered_screens[2]
    assert cli._current_screen == "run_partition"


def test_phase3a_runtime_menu_fast_render_without_heavy_loading(monkeypatch):
    cli = NidsAgentCli(initial_screen="main")
    rendered_screens = []
    cli._render = lambda content: rendered_screens.append(content)
    cli._last_phase3a_runtime_run = None

    # Verify _get_latest_phase3a_runtime_run_context is NOT called during menu display
    def _explode():
        raise AssertionError("Heavy run context loader should not be called to render the menu!")
    monkeypatch.setattr(cli, "_get_latest_phase3a_runtime_run_context", _explode)

    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: "B")
    ret = cli._phase3a_runtime_menu()
    assert ret == "main"
    assert len(rendered_screens) == 1
    assert "ATLAS -- Analyze Dataset" in rendered_screens[0]


def test_contextual_help_returns_directly_to_caller(monkeypatch):
    cli = NidsAgentCli(initial_screen="run_partition")
    rendered_screens = []
    cli._render = lambda content: rendered_screens.append(strip_ansi(content))

    # From Run Partition -> press 'H' (direct Run Partition Help Summary)
    # -> press 'D' (Full Documentation) -> press 'B' (Back to Run Partition)
    # -> press 'B' (Back to Analyze Dataset) -> 'Q'
    choices = iter(["H", "D", "B", "B", "Q"])
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: next(choices))

    cli.run()

    assert "ATLAS -- Run Partition" in rendered_screens[0]
    assert "ATLAS HELP -- Run Partition (Execution Modes)" in rendered_screens[1]
    assert "Summary" in rendered_screens[1]
    assert "References & Paths" not in rendered_screens[1]
    assert "References & Paths" in rendered_screens[2]
    assert "Back to Run Partition" in rendered_screens[2]
    assert "ATLAS -- Run Partition" in rendered_screens[3]
    assert "ATLAS -- Analyze Dataset" in rendered_screens[4]


def test_debugging_components_help_opens_specific_debugging_summary(monkeypatch):
    cli = NidsAgentCli(initial_screen="phase3a")
    rendered_screens = []
    cli._render = lambda content: rendered_screens.append(strip_ansi(content))

    # Debugging Components -> [H] Help -> [3] Direct jump to 14 Failure Recipes
    # -> [B] Back to Debugging Components Help -> [B] Back to Debugging Components -> [Q]
    choices = iter(["H", "3", "B", "B", "Q"])
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid_choices: next(choices))

    cli.run()

    assert "ATLAS -- Debugging Components" in rendered_screens[0]
    assert "ATLAS HELP -- Debugging Components" in rendered_screens[1]
    assert "Topics in This Section" in rendered_screens[1]
    assert "[3] Troubleshooting (14 Failure Guides)" in rendered_screens[1]
    assert "Troubleshooting by Failure Type" in rendered_screens[2]
    assert "Back to Debugging Components Help" in rendered_screens[2]
    assert "[X] Return to Debugging Components" in rendered_screens[2]
    assert "ATLAS HELP -- Debugging Components" in rendered_screens[3]
    assert "ATLAS -- Debugging Components" in rendered_screens[4]
