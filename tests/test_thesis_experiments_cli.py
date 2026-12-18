"""Tests for the redesigned Paper & Reproducibility Hub and removal of Thesis Experiments from menus."""

from __future__ import annotations

from atlas.ui.cli import NidsAgentCli
from atlas.ui.guides.paper_reproducibility import (
    PAPER_SECTIONS,
    render_paper_menu,
    render_paper_section,
)
from atlas.ui.rendering.terminal_ui import render_main_menu
from atlas.ui.rendering.welcome import render_welcome_screen, strip_ansi


def test_thesis_experiments_removed_from_welcome_and_main_menus():
    welcome = strip_ansi(render_welcome_screen())
    assert "[1] Use ATLAS" in welcome
    assert "[2] Paper" in welcome
    assert "[3] More About ATLAS" in welcome
    assert "Thesis Experiments" not in welcome

    main_menu = strip_ansi(
        render_main_menu(
            model_name="gpt-4.1-mini",
            dataset_name="demo.csv",
            trace_enabled=False,
            max_steps=10,
            evaluation_window=5,
            stored_runs_count=0,
            has_cli_run=False,
        )
    )
    assert "[1] Analyze Dataset (Run & Review)" in main_menu
    assert "[2] Debugging Components (Inspect & Debug)" in main_menu
    assert "[3] Session Configuration" in main_menu
    assert "[H] Help (Quick Guide)" in main_menu
    assert "Thesis Experiments" not in main_menu


def test_all_paper_hub_screens_conform_to_width_limit():
    screens = [render_paper_menu()]
    for sec in PAPER_SECTIONS:
        screens.append(render_paper_section(sec["id"]))

    for screen_text in screens:
        plain = strip_ansi(screen_text)
        for line in plain.splitlines():
            assert len(line) <= 68, f"Line exceeds 68 chars ({len(line)}): {line}"


def test_paper_hub_menu_contains_all_reproducibility_sections():
    plain = strip_ansi(render_paper_menu())
    assert "ATLAS -- Paper & Reproducibility Hub" in plain
    assert "[1] Executed Experiments & Runs" in plain
    assert "[2] Ablation Studies" in plain
    assert "[3] Statistical Baselines (Flood et al.)" in plain
    assert "[4] Configurations & Frozen Manifests" in plain
    assert "[5] Reproducibility Scripts & Commands" in plain
    assert "[H] Help" in plain


def test_paper_hub_navigation_and_contextual_help(monkeypatch):
    cli = NidsAgentCli(initial_screen="welcome")
    rendered = []
    cli._render = lambda content: rendered.append(strip_ansi(content))

    choices = iter([
        "2",  # welcome -> paper
        "2",  # paper -> paper_detail (ablations)
        "H",  # paper_detail -> usage_topic (contextual help)
        "B",  # usage_topic -> paper_detail (returns directly!)
        "B",  # paper_detail -> paper
        "H",  # paper -> usage_topic (contextual help)
        "B",  # usage_topic -> paper (returns directly!)
        "U",  # paper -> main (Use ATLAS)
        "Q",  # quit
    ])
    monkeypatch.setattr(cli, "_read_menu_choice", lambda valid: next(choices))

    cli.run()

    assert "ATLAS -- Paper & Reproducibility Hub" in rendered[1]
    assert "Paper: Ablation Studies" in rendered[2]
    assert "Back to Paper Section" in rendered[3]
    assert "Paper: Ablation Studies" in rendered[4]
    assert "ATLAS -- Paper & Reproducibility Hub" in rendered[5]
    assert "Back to Paper Hub" in rendered[6]
    assert "ATLAS -- Paper & Reproducibility Hub" in rendered[7]
    assert "ATLAS -- Use ATLAS" in rendered[8]
