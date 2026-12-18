"""Tests for the zero-friction one-command launcher (run.py)."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

import run as launcher


def test_is_valid_api_key_rejects_empty_and_placeholders():
    for bad in (
        None,
        "",
        "   ",
        "short",
        "your_openai_api_key_here",
        "YOUR_OPENAI_API_KEY_HERE",
        "sk-...",
        "changeme",
        "sk-proj-with space-inside",
        "my-placeholder-key-12345",
    ):
        assert launcher.is_valid_api_key(bad) is False, f"Should reject {bad!r}"

    for good in (
        "sk-test-1234567890",
        '"sk-proj-abcdef123456"',
        "custom-proxy-token-9999",
    ):
        assert launcher.is_valid_api_key(good) is True, f"Should accept {good!r}"


def test_ensure_api_key_prompts_until_valid_and_preserves_other_env_lines(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    example = tmp_path / ".env.example"
    example.write_text(
        "# comment\nOPENAI_API_KEY=your_openai_api_key_here\nOPENAI_MODEL=gpt-6-luna\n",
        encoding="utf-8",
    )
    env_file = tmp_path / ".env"
    answers = iter(["", "your_openai_api_key_here", "has space", "sk-valid-secret-key-42"])

    key = launcher.ensure_api_key(
        env_path=env_file,
        example_path=example,
        prompt_fn=lambda _msg: next(answers),
    )

    assert key == "sk-valid-secret-key-42"
    assert os.environ["OPENAI_API_KEY"] == "sk-valid-secret-key-42"
    saved = env_file.read_text(encoding="utf-8")
    assert "OPENAI_API_KEY=sk-valid-secret-key-42" in saved
    assert "OPENAI_MODEL=gpt-6-luna" in saved
    assert "your_openai_api_key_here" not in saved
    if os.name != "nt":
        assert stat.S_IMODE(env_file.stat().st_mode) == 0o600


def test_ensure_api_key_exits_nonzero_on_cancel(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    env_file = tmp_path / ".env"

    def _cancel(_msg: str) -> str:
        raise KeyboardInterrupt

    with pytest.raises(SystemExit) as exc:
        launcher.ensure_api_key(env_path=env_file, prompt_fn=_cancel)
    assert exc.value.code == 1
    assert not env_file.exists()


def test_ensure_api_key_reuses_existing_valid_env_without_prompting(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("OPENAI_API_KEY=sk-existing-valid-99\n", encoding="utf-8")

    def _must_not_prompt(_msg: str) -> str:
        raise AssertionError("Should not prompt when valid key is already saved")

    key = launcher.ensure_api_key(env_path=env_file, prompt_fn=_must_not_prompt)
    assert key == "sk-existing-valid-99"


def test_parse_args_splits_launcher_and_forwarded_flags():
    mode, reset_key, reinstall, check_only, fwd = launcher.parse_args(
        ["--classic", "--reset-key", "--theme", "night", "--enter"]
    )
    assert mode == "classic"
    assert reset_key is True
    assert reinstall is False
    assert check_only is False
    assert fwd == ["--theme", "night", "--enter"]


def test_run_sh_uses_lf_line_endings():
    sh_path = Path(__file__).resolve().parent.parent / "run.sh"
    raw = sh_path.read_bytes()
    assert b"\r\n" not in raw, "run.sh must use LF line endings for macOS/Linux compatibility"
