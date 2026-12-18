"""Module entry point: python -m atlas.ui.tui."""

from __future__ import annotations

from pathlib import Path
import sys

if __package__ in {None, ""}:
    repo_root = str(Path(__file__).resolve().parent.parent.parent.parent)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

from atlas.ui.cli import main

if __name__ == "__main__":
    main(["--tui", *sys.argv[1:]])
