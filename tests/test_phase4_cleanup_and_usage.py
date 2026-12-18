"""Unit tests for Phase 4 (PR-4): per-component token tracking, constants alignment, cleanup."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import atlas.config as config
from atlas.runtime.partition.ledger import FinalizationRecord
from atlas.runtime.partition.orchestrator import _UsageCollector
from atlas.components.router.contracts import DEFAULT_MAX_WORKER_STEPS as ROUTER_MAX_STEPS
from atlas.utils.openai_response import (
    extract_response_text,
    register_usage_listener,
    unregister_usage_listener,
    usage_component_scope,
)
from atlas.components.worker.contracts import DEFAULT_MAX_WORKER_STEPS as WORKER_MAX_STEPS


def _fake_response(model: str, inp: int, out: int, cached: int = 0) -> SimpleNamespace:
    return SimpleNamespace(
        model=model,
        output=[],
        output_text="ok",
        usage=SimpleNamespace(
            input_tokens=inp,
            output_tokens=out,
            total_tokens=inp + out,
            input_tokens_details=SimpleNamespace(cached_tokens=cached),
        ),
    )


def test_usage_collector_attributes_tokens_per_component_across_threads() -> None:
    collector = _UsageCollector()
    register_usage_listener(collector.record)
    try:
        def _run_comp(comp: str, inp: int, out: int) -> None:
            with usage_component_scope(comp):
                extract_response_text(_fake_response("gpt-4.1-mini", inp, out, cached=10))

        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [
                pool.submit(_run_comp, "worker", 100, 20),
                pool.submit(_run_comp, "worker", 150, 30),
                pool.submit(_run_comp, "planner", 200, 40),
                pool.submit(_run_comp, "state_manager", 300, 50),
            ]
            for f in futs:
                f.result()
    finally:
        unregister_usage_listener(collector.record)

    summary = collector.summary()
    assert summary["total_calls"] == 4
    assert summary["input_tokens"] == 750
    assert summary["output_tokens"] == 140
    assert summary["by_component"]["worker"]["calls"] == 2
    assert summary["by_component"]["worker"]["input_tokens"] == 250
    assert summary["by_component"]["planner"]["calls"] == 1
    assert summary["by_component"]["state_manager"]["total_tokens"] == 350


def test_step_constants_and_finalization_record_alignment() -> None:
    assert config.MAX_STEPS == 10
    assert WORKER_MAX_STEPS == 10
    assert ROUTER_MAX_STEPS == 10

    rec = FinalizationRecord.from_dict(
        {
            "terminal_reason": "all_hypotheses_closed",
            "final_state_manager_run_path": "sm/run.json",
            "final_batch_report_run_path": "fbr/report.md",
            "final_state_version": 4,
            "final_status": "completed",
        }
    )
    assert rec.final_batch_report_run_path == "fbr/report.md"
    assert rec.final_batch_auditor_run_path == ""
    assert rec.to_dict()["final_batch_report_run_path"] == "fbr/report.md"


def test_main_critic_defaults_enabled_and_callables_are_component_scoped(monkeypatch) -> None:
    import atlas.batch as main_module

    monkeypatch.delenv("PHASE3A_ENABLE_CRITIC", raising=False)
    captured: dict[str, object] = {}

    def _fake_run_batch(dataset_path, **kwargs):
        captured.update(kwargs)
        return {"component_run": {"status": "completed"}}

    monkeypatch.setattr(main_module, "_select_dataset_path", lambda _: "dummy.csv")
    monkeypatch.setattr(main_module, "run_phase3a_batch", _fake_run_batch)

    main_module.main_phase3a_batch()
    assert captured["enable_critic"] is True
    callables = captured["llm_callables"]
    # Different components using the same model get distinct scoped wrappers
    assert callables["planner"] is not callables["worker"]
