#!/usr/bin/env python3
"""Zero-friction, one-command launcher for ATLAS.

Uses only the Python standard library so anyone can clone the repository and
run a single command without manually creating virtual environments, installing
dependencies, or editing configuration files:

    Windows (PowerShell):  .\\run.ps1          (or: python run.py)
    macOS / Linux:         ./run.sh            (or: python3 run.py)

What this script does automatically:
1. Checks Python >= 3.10.
2. Creates/reuses a local virtual environment (``.venv`` inside the repo).
3. Installs ``requirements.txt``, ``requirements-tui.txt`` (unless ``--classic``),
   and the editable ``atlas`` package (cached via a SHA-256 stamp so repeat
   launches skip ``pip`` when dependencies have not changed).
4. Requires a valid, non-placeholder ``OPENAI_API_KEY`` before launching. If
   missing, prompts with hidden input (``getpass``) and saves it locally to
   ``.env`` (gitignored; ``0600`` permissions on POSIX).
5. Launches ATLAS directly (modern TUI by default, or ``--classic`` / ``--batch``).
"""

from __future__ import annotations

import getpass
import hashlib
import os
import re
import subprocess
import sys
import venv
from pathlib import Path

MIN_PYTHON = (3, 10)
REPO_ROOT = Path(__file__).resolve().parent

_PLACEHOLDER_KEYS = frozenset({
    "",
    "your_openai_api_key_here",
    "your-openai-api-key-here",
    "your_api_key_here",
    "your-api-key-here",
    "your_api_key",
    "your-api-key",
    "changeme",
    "replace_me",
    "replace-me",
    "todo",
    "none",
    "null",
    "xxx",
    "sk-...",
    "sk-xxx",
    "sk-your-key",
    "sk-your-api-key",
})

_ENV_KEY_RE = re.compile(r"^\s*(?:export\s+)?OPENAI_API_KEY\s*=\s*(.*?)\s*$")


def _print_help() -> None:
    print(
        """ATLAS One-Command Launcher

Usage:
  python run.py [launcher options] [atlas options]

Launcher options:
  --tui          Launch the modern Textual TUI (default)
  --classic      Launch the classic plain-terminal CLI
  --batch        Run headless batch execution (atlas.batch)
  --reset-key    Prompt to replace the saved OPENAI_API_KEY in .env
  --reinstall    Force reinstalling Python dependencies
  --check-only   Prepare environment & API key without launching ATLAS
  -h, --help     Show this help message

Any other options (e.g. --theme night, --enter) are forwarded to ATLAS.
"""
    )


def _check_python_version() -> None:
    if sys.version_info < MIN_PYTHON:
        sys.stderr.write(
            f"Error: ATLAS requires Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ "
            f"(found {sys.version_info.major}.{sys.version_info.minor}).\n"
            "Install a newer Python from https://www.python.org/downloads/\n"
        )
        sys.exit(1)


def venv_python_path(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def resolve_venv_dir(repo_root: Path = REPO_ROOT) -> Path:
    """Locate the repo-local ``.venv`` (or a parent workspace ``.venv`` with atlas)."""
    local_venv = repo_root / ".venv"
    if venv_python_path(local_venv).is_file():
        return local_venv

    parent_venv = repo_root.parent / ".venv"
    parent_py = venv_python_path(parent_venv)
    if parent_py.is_file():
        probe = subprocess.run(
            [str(parent_py), "-c", "import atlas"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if probe.returncode == 0:
            return parent_venv

    return local_venv


def ensure_venv(venv_dir: Path) -> Path:
    """Create the virtual environment if it does not yet exist."""
    py = venv_python_path(venv_dir)
    if py.is_file():
        return py

    print(f"[ATLAS] Creating virtual environment in {venv_dir} ...")
    builder = venv.EnvBuilder(with_pip=True)
    builder.create(str(venv_dir))
    if not py.is_file():
        raise RuntimeError(f"Failed to create virtual environment at {venv_dir}.")
    return py


def compute_deps_stamp(repo_root: Path, *, include_tui: bool) -> str:
    """Hash dependency manifests so pip is skipped on unchanged subsequent runs."""
    h = hashlib.sha256()
    files = ["requirements.txt", "pyproject.toml"]
    if include_tui:
        files.append("requirements-tui.txt")
    for rel in files:
        p = repo_root / rel
        h.update(rel.encode("utf-8"))
        if p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()


def ensure_dependencies(
    py: Path,
    venv_dir: Path,
    *,
    repo_root: Path = REPO_ROOT,
    include_tui: bool = True,
    force_reinstall: bool = False,
) -> None:
    """Install core + optional TUI dependencies and editable atlas package."""
    stamp_file = venv_dir / ".atlas_deps_stamp"
    expected_stamp = compute_deps_stamp(repo_root, include_tui=include_tui)

    if not force_reinstall and stamp_file.is_file():
        try:
            if stamp_file.read_text(encoding="utf-8").strip() == expected_stamp:
                return
        except OSError:
            pass

    # Quick probe: if an existing environment already has everything installed
    # (e.g. reused workspace .venv), skip slow pip unless forced.
    if not force_reinstall:
        imports = "import atlas, openai, pandas, numpy, scipy, dotenv, json_repair, sklearn, pydantic"
        if include_tui:
            imports += ", textual"
        probe = subprocess.run(
            [str(py), "-c", imports],
            cwd=str(repo_root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if probe.returncode == 0:
            try:
                stamp_file.write_text(expected_stamp, encoding="utf-8")
            except OSError:
                pass
            return

    print("[ATLAS] Installing dependencies (this only happens once) ...")
    subprocess.run(
        [str(py), "-m", "pip", "install", "--upgrade", "pip"],
        cwd=str(repo_root),
        check=True,
    )

    req_args = ["-r", "requirements.txt"]
    if include_tui and (repo_root / "requirements-tui.txt").is_file():
        req_args.extend(["-r", "requirements-tui.txt"])
    subprocess.run(
        [str(py), "-m", "pip", "install", *req_args],
        cwd=str(repo_root),
        check=True,
    )

    subprocess.run(
        [str(py), "-m", "pip", "install", "--no-deps", "-e", "."],
        cwd=str(repo_root),
        check=True,
    )

    try:
        stamp_file.write_text(expected_stamp, encoding="utf-8")
    except OSError:
        pass
    print("[ATLAS] Dependencies ready.")


def _strip_quotes(val: str) -> str:
    s = val.strip()
    if len(s) >= 2 and ((s[0] == s[-1] == '"') or (s[0] == s[-1] == "'")):
        return s[1:-1].strip()
    return s


def is_valid_api_key(value: str | None) -> bool:
    """Return True if the supplied API key is non-empty and not a placeholder."""
    if not value:
        return False
    cleaned = _strip_quotes(value)
    if len(cleaned) < 8 or any(ch.isspace() for ch in cleaned):
        return False
    lowered = cleaned.lower()
    if lowered in _PLACEHOLDER_KEYS:
        return False
    if "your_openai_api_key" in lowered or "your-openai-api-key" in lowered or "placeholder" in lowered:
        return False
    return True


def read_env_api_key(env_path: Path) -> str | None:
    """Read OPENAI_API_KEY from a .env file without importing python-dotenv."""
    if not env_path.is_file():
        return None
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.lstrip().startswith("#"):
                continue
            match = _ENV_KEY_RE.match(line)
            if match:
                return _strip_quotes(match.group(1))
    except OSError:
        return None
    return None


def write_env_api_key(env_path: Path, api_key: str, *, example_path: Path | None = None) -> None:
    """Create or update OPENAI_API_KEY inside .env without touching other settings."""
    if env_path.is_file():
        lines = env_path.read_text(encoding="utf-8").splitlines()
    elif example_path is not None and example_path.is_file():
        lines = example_path.read_text(encoding="utf-8").splitlines()
    else:
        lines = ["OPENAI_MODEL=gpt-6-luna", "OPENAI_TEMPERATURE=0.0"]

    replaced = False
    new_lines: list[str] = []
    for line in lines:
        if not line.lstrip().startswith("#") and _ENV_KEY_RE.match(line):
            new_lines.append(f"OPENAI_API_KEY={api_key}")
            replaced = True
        else:
            new_lines.append(line)
    if not replaced:
        new_lines.insert(0, f"OPENAI_API_KEY={api_key}")

    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    if os.name != "nt":
        try:
            os.chmod(env_path, 0o600)
        except OSError:
            pass


def ensure_api_key(
    *,
    env_path: Path,
    example_path: Path | None = None,
    force_prompt: bool = False,
    prompt_fn=getpass.getpass,
) -> str:
    """Ensure a valid OPENAI_API_KEY is available, prompting until provided."""
    if not force_prompt:
        env_var = os.environ.get("OPENAI_API_KEY")
        if is_valid_api_key(env_var):
            return _strip_quotes(str(env_var))
        file_val = read_env_api_key(env_path)
        if is_valid_api_key(file_val):
            os.environ["OPENAI_API_KEY"] = str(file_val)
            return str(file_val)

    print()
    print("[ATLAS] An OpenAI API key is required before running ATLAS.")
    print("        Input is hidden and will be saved locally to .env (ignored by git).")
    print("        Press Ctrl+C to cancel.")
    print()

    while True:
        try:
            entered = prompt_fn("Enter your OPENAI_API_KEY: ")
        except (KeyboardInterrupt, EOFError):
            print("\n[ATLAS] API key is required to run ATLAS. Exiting.")
            sys.exit(1)

        cleaned = _strip_quotes(entered or "")
        if is_valid_api_key(cleaned):
            write_env_api_key(env_path, cleaned, example_path=example_path)
            os.environ["OPENAI_API_KEY"] = cleaned
            print("[ATLAS] API key saved locally to .env (ignored by git).")
            return cleaned

        print("[ATLAS] Invalid or empty API key (must not be a placeholder or contain spaces). Please try again.")


def parse_args(argv: list[str]) -> tuple[str, bool, bool, bool, list[str]]:
    """Split launcher-specific flags from arguments forwarded to ATLAS."""
    mode = "tui"
    reset_key = False
    reinstall = False
    check_only = False
    forwarded: list[str] = []

    for arg in argv:
        if arg in {"-h", "--help"}:
            _print_help()
            sys.exit(0)
        elif arg == "--classic":
            mode = "classic"
        elif arg == "--tui":
            mode = "tui"
        elif arg == "--batch":
            mode = "batch"
        elif arg == "--reset-key":
            reset_key = True
        elif arg == "--reinstall":
            reinstall = True
        elif arg == "--check-only":
            check_only = True
        else:
            forwarded.append(arg)
    return mode, reset_key, reinstall, check_only, forwarded


def main(argv: list[str] | None = None) -> None:
    _check_python_version()
    mode, reset_key, reinstall, check_only, forwarded = parse_args(
        list(sys.argv[1:] if argv is None else argv)
    )

    venv_dir = resolve_venv_dir(REPO_ROOT)
    py = ensure_venv(venv_dir)
    ensure_dependencies(
        py,
        venv_dir,
        repo_root=REPO_ROOT,
        include_tui=(mode == "tui"),
        force_reinstall=reinstall,
    )
    ensure_api_key(
        env_path=REPO_ROOT / ".env",
        example_path=REPO_ROOT / ".env.example",
        force_prompt=reset_key,
    )

    if check_only:
        print("[ATLAS] Environment and API key are configured and ready.")
        return

    if mode == "batch":
        cmd = [str(py), "-m", "atlas.batch", *forwarded]
    elif mode == "classic":
        cmd = [str(py), "-m", "atlas", *forwarded]
    else:
        cmd = [str(py), "-m", "atlas", "--tui", *forwarded]

    if os.name != "nt":
        os.chdir(REPO_ROOT)
        os.execv(str(py), cmd)

    try:
        proc = subprocess.run(cmd, cwd=str(REPO_ROOT), check=False)
        sys.exit(proc.returncode)
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
