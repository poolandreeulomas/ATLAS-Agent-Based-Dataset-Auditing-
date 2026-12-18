"""Module entry point: python -m interface.tui."""

from __future__ import annotations

from pathlib import Path
import sys

if __package__ in {None, ""}:
    phase3_root = str(Path(__file__).resolve().parent.parent.parent)
    if phase3_root not in sys.path:
        sys.path.insert(0, phase3_root)

from interface.cli import main

if __name__ == "__main__":
    main(["--tui", *sys.argv[1:]])
