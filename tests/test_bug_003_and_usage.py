"""Reproducing regression tests for BUG-003 (artifact index >= 1000 & parallel dir collision)
and PRE-002 (OpenAI Responses API token usage capture).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from atlas.tools.runtime_artifacts import build_tool_run_artifact_paths, get_next_tool_run_index
from atlas.utils.openai_response import (
    extract_response_text,
    register_usage_listener,
    unregister_usage_listener,
)
from atlas.components.worker.runtime_artifacts import build_worker_artifact_paths, get_next_worker_run_index


def test_bug_003_worker_index_scales_past_999_and_is_thread_safe(tmp_path: Path) -> None:
    """BUG-003: worker_runs >= 1000 must increment past 1000 and never collide across threads."""
    (tmp_path / "worker_run_999_16-11_task_001").mkdir()
    (tmp_path / "worker_run_1000_16-11_task_001").mkdir()

    assert get_next_worker_run_index(tmp_path) == 1001

    def _claim(_idx: int) -> Path:
        paths = build_worker_artifact_paths(task_id="task_001", log_dir=tmp_path)
        return paths["run_dir"]

    with ThreadPoolExecutor(max_workers=6) as pool:
        dirs = list(pool.map(_claim, range(6)))

    assert len(set(dirs)) == 6


def test_bug_003_tool_index_scales_past_999_and_is_thread_safe(tmp_path: Path) -> None:
    """BUG-003: tool_runs >= 1000 must increment past 1000 and never collide across threads."""
    (tmp_path / "tool_run_999_16-11_wasserstein_feature").mkdir()
    (tmp_path / "tool_run_1000_16-11_wasserstein_feature").mkdir()

    assert get_next_tool_run_index(tmp_path) == 1001

    def _claim(_idx: int) -> Path:
        paths = build_tool_run_artifact_paths(
            tool_name="wasserstein",
            target_scope="feature",
            log_dir=tmp_path,
        )
        return paths["run_dir"]

    with ThreadPoolExecutor(max_workers=6) as pool:
        dirs = list(pool.map(_claim, range(6)))

    assert len(set(dirs)) == 6


def test_pre_002_extract_response_text_notifies_usage_listener() -> None:
    """PRE-002: extract_response_text captures model & usage telemetry when present."""
    events: list[dict[str, object]] = []
    register_usage_listener(events.append)
    try:
        fake_response = SimpleNamespace(
            model="gpt-4.1-mini-2025-04-14",
            output=[
                SimpleNamespace(
                    type="message",
                    content=[SimpleNamespace(type="output_text", text='{"ok": true}')],
                )
            ],
            usage=SimpleNamespace(
                input_tokens=1200,
                output_tokens=150,
                total_tokens=1350,
                input_tokens_details=SimpleNamespace(cached_tokens=200),
            ),
        )
        text = extract_response_text(fake_response)
        assert text == '{"ok": true}'
    finally:
        unregister_usage_listener(events.append)

    assert len(events) == 1
    assert events[0]["model"] == "gpt-4.1-mini-2025-04-14"
    assert events[0]["input_tokens"] == 1200
    assert events[0]["output_tokens"] == 150
    assert events[0]["cached_tokens"] == 200
    assert events[0]["total_tokens"] == 1350
