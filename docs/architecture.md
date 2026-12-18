# ATLAS System Architecture & Component Contracts

## Summary

ATLAS separates **epistemic planning** (LLM agents deciding what to investigate) from **empirical measurement** (13 deterministic Python tools computing statistics on the raw CSV/TSV partition).

- **Three-Layer Pipeline:**
  1. **Cognitive Initialization & Planning:** `semantic_extraction` → `investigation_analysis` → `hypothesis_ranking` → `planner`.
  2. **Bounded Execution & Evidence Caching:** `router` → concurrent ReAct `worker` agents → 13 deterministic tools (`atlas/tools/`) backed by `BatchEvidenceStore`.
  3. **Synthesis, Canonical State & Critic:** per-hypothesis `aggregation` → `inter_hypothesis_aggregation` → `state_manager` (`CanonicalBatchState`) → `critic` → `reporting` (`round_report` / `final_batch_report`).
- **Resilience by Design:** Contract validators, deterministic handoff repairs, bounded retries, partial worker/hypothesis survival in `round_executor.py`, and `partial_round_manifest` persistence in `batch_ledger.json` ensure long audits degrade gracefully rather than losing completed work.
- **Full Provenance:** Every finding traces back through `CanonicalBatchState`, `BatchLedger`, `evidence_ids`, `call_id` records, and `tool_events.json` under `runs/`.

---

## 1. Architectural Separation of Concerns

ATLAS enforces a strict boundary between reasoning and computation:
- **LLMs never compute dataset statistics directly.** They inspect compact structural summaries, formulate falsifiable hypotheses, route bounded tasks, and synthesize findings.
- **Deterministic Python tools (`atlas/tools/`) perform all measurements** on the pandas DataFrame loaded by `atlas/data_io/`, returning normalized JSON observations with `call_id` provenance.
- **Anti-leakage factual cache (`BatchEvidenceStore`):** Shared cross-worker memory stores *only* deterministic empirical outputs (`metrics`, `signals`, `support`, `origin_call_id`), never interpretive hypothesis prose.

### Package Layout
| Package | Responsibility |
| :--- | :--- |
| [`atlas/components/`](../atlas/components/) | Isolated pipeline stages (`semantic_extraction`, `investigation_analysis`, `hypothesis_ranking`, `planner`, `router`, `worker`, `aggregation`, `state_manager`, `critic`, `reporting`, `coverage_builder`, `partition_memory`). Each stage follows a uniform `contracts.py`, `prompt_builder.py`, `parser.py`, `validator.py`, `runner.py`, `runtime_artifacts.py` structure. |
| [`atlas/runtime/`](../atlas/runtime/) | Authoritative orchestration: `partition/` (`orchestrator.py`, `round_executor.py`, `batch_evidence_store.py`, `ledger.py`, `inter_hypothesis_aggregation.py`, `context_builder.py`), `state/` (`schema.py`, `store.py`), `dataset/` (multi-partition coordination), and `instrumentation.py` (structured event bus). |
| [`atlas/tools/`](../atlas/tools/) | 13 deterministic CSV auditing tools, capability registry (`registry.py`), execution wrapper (`execution.py`), request/result validator (`validator.py`), and DataFrame caching (`common.py`). |
| [`atlas/data_io/`](../atlas/data_io/) | `DatasetConfig` presets & custom registration (`dataset_config.py`), bounded pre-flight schema inspection (`validation.py`), and partition loading (`loader.py`, `feature_index.py`). |
| [`atlas/ui/`](../atlas/ui/) | Modern Textual TUI (`tui/`), classic CLI (`cli.py`), terminal/observability renderers (`rendering/`), and guides (`guides/`). |
| [`atlas/paths.py`](../atlas/paths.py) | Centralized directory resolution (`ATLAS_DATA_DIR`, `ATLAS_RUNS_DIR`) and backwards-compatible `Phase3/logs/` path remapping (`resolve_saved_artifact_path()`). |

---

## 2. Three-Layer Pipeline Walkthrough

The partition orchestrator [`run_phase3a_batch()`](../atlas/runtime/partition/orchestrator.py) drives execution across four modes (`full_batch`, `full_round`, `cognitive_only`, `cognitive_workers`), collecting per-model and per-component OpenAI Responses API token usage via a thread-safe `_UsageCollector`.

### Layer 1: Cognitive Initialization & Planning
1. **`semantic_extraction`:** Runs once per batch on initial dataset overview metadata and column names (`build_initial_semantic_inputs`), producing a compact semantic substrate describing the partition's schema, label semantics, and candidate feature groups.
2. **`investigation_analysis`:** Generates competing, falsifiable hypotheses about potential NIDS dataset smells (shortcuts, redundancy, leakage, duplication, distributional collapse). On Round 1 it runs in `initial` mode; on subsequent rounds it runs in iterative mode informed by `CanonicalBatchState` and Critic guidance.
3. **`hypothesis_ranking`:** Scores and filters candidate hypotheses by expected value of information and selects the round's active subset within `DEFAULT_SELECTION_BUDGET`.
4. **`planner`:** Produces a strategic investigation plan (questions, target features, verification criteria, stopping conditions) for each selected hypothesis.

### Layer 2: Execution & Caching Layer (`round_executor.py`)
1. **`router`:** Decomposes each hypothesis's strategic plan into bounded, executable worker tasks with explicit `allowed_actions` (subset of the 13 registered tool action classes) and target scopes.
2. **`worker` (Adaptive ReAct Agents):** Executed concurrently via `ThreadPoolExecutor` (bounded by `ATLAS_MAX_CONCURRENT_HYPOTHESES` and `ATLAS_MAX_CONCURRENT_WORKERS`). Each worker iterates up to `DEFAULT_MAX_WORKER_STEPS` (or `MAX_STEPS = 10` in `atlas/config.py`), issuing tool requests validated by `validate_tool_call_request()` and executed via `execute_tool_call()`.
3. **`BatchEvidenceStore` ([`batch_evidence_store.py`](../atlas/runtime/partition/batch_evidence_store.py)):** Thread-safe (`threading.RLock`) batch-wide evidence cache keyed by `canonical_tool_key(tool_name, feature_name, related_feature_name)`.
   - Eliminates redundant tool calls across workers and rounds, tracking `cache_hits`, `batch_memory_citations`, `redundant_actions_prevented`, `worker_early_finishes`, and `prompt_chars`.
   - Formats compact fact lines (`format_compact_fact_line`) prioritized by `_ACTION_PRIORITY` (with `shortcut_verification` and `conditional_contribution_verification` highest) so worker prompts stay bounded.

### Layer 3: Synthesis, Canonical State & Critic
1. **`aggregation` (Hypothesis-Level):** Merges all worker outputs for a single hypothesis into `aggregation_handoff` (`merged_findings`, `preserved_contradictions`, `open_gaps`, `evidence_refs`, `update_focus`). Contradictions and unresolved gaps are explicitly preserved.
2. **`inter_hypothesis_aggregation` (Round-Level):** Combines all hypothesis aggregations in the round into a unified cross-hypothesis record with source provenance (`_build_global_aggregation_summary` + `run_inter_hypothesis_aggregation`).
3. **`state_manager`:** Applies append-oriented updates to [`CanonicalBatchState`](../atlas/runtime/state/schema.py) (`EvidenceBlock`, `InterpretiveHypothesis`, `StateRevisionRecord`), incrementing `state_version` deterministically while capturing a frozen baseline snapshot (`build_round_snapshot`) at the start of every round.
4. **`critic`:** Evaluates round-over-round progress, feature/hypothesis coverage, and convergence when `enable_critic=True` (disabled when `ATLAS_ENABLE_CRITIC=0`), emitting stopping recommendations or guidance for the next round.
5. **`reporting`:** Generates per-round Markdown reports (`round_report`) and the final partition dossier (`final_batch_report`) under `docs/batch_reports/` and `runs/components/final_batch_report/`.

---

## 3. Resilience, Validation Gates & Partial Survival

ATLAS is engineered to prevent single-step LLM formatting errors or isolated worker failures from aborting multi-round audits:

- **Schema & Contract Validators:** Every component runs a dedicated `validator.py` and emits structured `VALIDATION_RESULT` events via `atlas/runtime/instrumentation.py`.
- **Deterministic Handoff Repairs:** Components normalize and repair minor structural drift (preserving `open_gaps`, reconciling `evidence_refs`, and resolving model-produced feature name aliases to canonical column names via `resolve_feature_name()`).
- **Bounded Retries & Forced Synthesis:** When a ReAct worker approaches its step budget or encounters repeated validation/tool errors, it triggers a bounded retry or forced `final_synthesis` step so accumulated tool evidence is still returned.
- **Partial Worker & Hypothesis Survival:** Inside `execute_round()` ([`round_executor.py`](../atlas/runtime/partition/round_executor.py)), `barrier_status` tracks concurrent worker/hypothesis completion. If one worker or hypothesis fails, surviving workers and hypotheses continue to `aggregation` and `state_manager`.
- **Partial Manifest Persistence:** `_attach_partial_manifest()` attaches `partial_round_manifest` (with `status="failed"`, `terminal_reason`, and `end_state_version`) to exceptions so `orchestrator.py` commits the partial `RoundManifest` into `batch_ledger.json` before terminating.

---

## 4. Artifact & Provenance Model

### Directory Layout under `runs/`
```text
runs/
├── partition_audits/
│   └── phase3a_runtime_run_<idx>_<dd-mm>_<batch_tag>/
│       ├── batch_ledger.json          # Authoritative BatchLedger (rounds, hypotheses, finalization)
│       ├── component_run.json         # Top-level run metadata (mode, dataset, status, rounds)
│       ├── initial_state.json         # Initial CanonicalBatchState (v0)
│       ├── runtime_summary.json       # Final state, token usage, cache & timing summary
│       ├── runtime_metrics.json       # Quantitative runtime telemetry
│       ├── event_stream.jsonl         # Append-only structured instrumentation events
│       ├── runtime_terminal.log       # Captured terminal output
│       ├── run_manifest.json          # Artifact path index
│       └── round_manifests/           # Per-round RoundManifest + *_snapshot.json files
├── dataset_audits/                    # Multi-partition dataset-level runs
├── components/                        # Isolated per-stage & per-tool run artifacts
└── legacy/                            # Legacy single-run logs
```

### End-to-End Provenance Chain
Every claim in a generated Markdown report (`docs/batch_reports/*.md`) is traceable through:
1. **Report Claim** → cites hypothesis IDs and `evidence_ids` / `evidence_refs`.
2. **`CanonicalBatchState` & `BatchLedger`** → links each hypothesis round to its `Router`, `Worker`, `Aggregation`, and `StateManager` component run directories.
3. **Worker Artifacts** → `parsed_steps.json`, `worker_result.json`, and `tool_events.json` record the exact `call_id`s invoked.
4. **Tool Artifacts** → `runs/components/tools/` persists the normalized `tool_call_request`, `tool_result`, `validation_report`, and `tool_metrics` for each `call_id`.

For a deep empirical audit of historical component runs and state transitions, see [`docs/atlas_system_audit.md`](atlas_system_audit.md).
