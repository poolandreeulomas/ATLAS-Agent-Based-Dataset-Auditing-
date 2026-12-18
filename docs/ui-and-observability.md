# UI, Debugging & Run Observability Guide

## Summary

ATLAS provides two synchronized interactive frontends—a **modern Textual TUI** (`--tui`, default) and a **classic plain-terminal CLI** (`--classic`)—with live bidirectional switching and full post-run debugging parity.

- **Live TUI ↔ CLI Switching:** Press **`M`** (or click **`⇄ Classic [M]`**) at any time to switch between the Textual TUI and Classic CLI while preserving the active dataset, theme, and session state.
- **Day & Night Themes:** Toggle between `atlas-day` (warm editorial light theme) and `atlas-night` (high-contrast dark theme with white text) using **`T`** or `--theme night` / `--theme day`.
- **Non-Blocking Live Monitoring:** `LiveRunScreen` executes `run_phase3a_batch()` in a background thread while tailing `event_stream.jsonl` and stdout/stderr in real time across 7 structured instrumentation event types.
- **Zero-Cost Post-Run Inspection (`RunInspectorScreen`):** Press **`L` (Review Latest)** or **`V` (Saved Audits)** to inspect reports, per-round snapshots, hypothesis lineages, individual worker step traces, prompts, raw LLM outputs, and validation diagnostics—all from disk at zero LLM cost.

---

## 1. Switching Between Modern TUI & Classic CLI

### Launch Modes & Themes
- **Textual TUI (default):** `python run.py` or `atlas --tui` (skip Welcome with `--enter`).
- **Classic CLI:** `python run.py --classic` or `atlas`.
- **Display Themes:** Defined in [`atlas/ui/tui/app.py`](../atlas/ui/tui/app.py) (`ATLAS_DAY_THEME` and `ATLAS_NIGHT_THEME`) using a 5-tier semantic surface ladder (background canvas, recessed telemetry strip, editorial heading anchor, elevated interactive cards, and domain accents for Run/Safe/Paper/Debug/Config). Pass `--theme night` or `--theme day`, or press **`T`** on the Welcome screen.

### Live Bidirectional Toggle (`M`)
Pressing **`M`** (or clicking **`⇄ Classic [M]`**) transitions seamlessly between the Textual TUI and the Classic CLI via [`atlas/ui/tui/bridge.py`](../atlas/ui/tui/bridge.py) (`AtlasCliBridge`), keeping your selected dataset, `DatasetConfig`, and active state intact.

---

## 2. Main Navigation & Unified Help

### Welcome Screen (`WelcomeScreen`)
[`atlas/ui/tui/screens/welcome.py`](../atlas/ui/tui/screens/welcome.py) presents three top-level workspaces:
1. **`[1] Use ATLAS`** (`ConsoleScreen` / `SessionScreen`): Select/onboard datasets, run partition or dataset audits, launch isolated component/tool debug runs, or review saved audits.
2. **`[2] Paper`** (`PaperHubScreen`, [`atlas/ui/tui/screens/paper.py`](../atlas/ui/tui/screens/paper.py)): Two-card editorial reading hub for conference reviewers covering experiments, ablations, baselines, frozen configs, and reproducibility commands.
3. **`[3] More About ATLAS`**: Unified Help & Guide, concept analogy, pipeline components, and the 13 deterministic tools.

### Contextual Help Routing
Every screen defines a `HELP_SECTION_KEY` (e.g., `run_partition`, `paper_hub`), allowing **`H`** to open the Unified Help screen directly to the relevant section, with quick summaries alongside deep component references.

---

## 3. Live Run Monitoring (`LiveRunScreen`)

[`atlas/ui/tui/screens/runner.py`](../atlas/ui/tui/screens/runner.py) runs `run_phase3a_batch()` in a background worker thread so the UI remains responsive. It captures stdout/stderr via `_QueueWriter` and tails `event_stream.jsonl` emitted by [`atlas/runtime/instrumentation.py`](../atlas/runtime/instrumentation.py).

### Live Controls
| Key | Action |
| :--- | :--- |
| `S` / `Enter` | Start the selected execution mode (`full_batch`, `full_round`, `cognitive_only`, `cognitive_workers`) |
| `N` | Toggle `neighborhood_consistency_analysis` on/off before starting |
| `O` | Open `RunInspectorScreen` on the active/completed run |
| `R` | Open the generated Markdown audit report |
| `B` / `Esc` | Navigate back |

### Structured Instrumentation Events
[`atlas/runtime/instrumentation.py`](../atlas/runtime/instrumentation.py) emits 7 structured event types to registered listeners and `event_stream.jsonl`:
- `PHASE_START` / `PHASE_END`: Component lifecycle boundaries with IDs and `elapsed_s` timing.
- `VALIDATION_RESULT`: Schema/contract validation outcome (`OK` / `FAILED`) plus optional raw error payloads.
- `BARRIER_STATUS`: Concurrent worker/hypothesis synchronization (`expected`, `completed`, `waiting_for`).
- `WORKER_STEP`: Per-step ReAct progress (`step_index`, action, target, tool status).
- `PHASE_MESSAGE`: Mid-phase progress messages (e.g., cache hits, retries, early finishes).
- `EXCEPTION`: Structured error and traceback notifications.

### Console Verbosity Flags
In headless or Classic CLI runs, instrumentation output can be tuned via environment variables:
- `PHASE3A_VERBOSE_RUNTIME` (master toggle, default `True`)
- `PHASE3A_PRINT_VALIDATION`, `PHASE3A_PRINT_TIMING`, `PHASE3A_PRINT_WORKER_STEPS`, `PHASE3A_PRINT_BARRIERS`, `PHASE3A_PRINT_RAW_VALIDATION_ERRORS`

---

## 4. Post-Run & Historical Inspection (`RunInspectorScreen`)

[`atlas/ui/tui/screens/inspector.py`](../atlas/ui/tui/screens/inspector.py) and [`atlas/ui/tui/inspector_formatters.py`](../atlas/ui/tui/inspector_formatters.py) provide a two-pane tree browser and Markdown/JSON inspector with full Classic CLI parity (`atlas/ui/cli.py`).

### Opening Saved Runs (Zero LLM Cost)
- **`L` (Review Latest):** Jumps directly to the most recent run under `runs/partition_audits/`.
- **`V` (Saved Audits):** Lists all saved runs with lightweight metadata (`_read_light_run_meta`: run index, execution mode, dataset filename, final status, round count) without eagerly parsing full ledgers.
- **Legacy Path Compatibility:** `resolve_saved_artifact_path()` in `atlas/paths.py` transparently remaps historical `Phase3/logs/...` references to `runs/`.

### Inspection Views & Tree Hierarchy
The left tree organizes each run into inspectable nodes backed by `STAGE_GUIDES` and dedicated Markdown formatters:
1. **Runtime Overview** (`render_runtime_overview_md`): Models used, stop reason, round count, hypothesis/worker totals, token usage, cache metrics, and error counts.
2. **Generated Reports** (`_find_report_paths`): Final Partition Report and per-round Markdown reports.
3. **Round Summaries** (`render_round_overview_md`): Per-round snapshots (`round_manifests/*_snapshot.json`), frozen start state (`frozen_snapshot`), `investigation_analysis`, `hypothesis_ranking`, `planner`, `inter_hypothesis_aggregation`, `critic`, and `round_report`.
4. **Hypothesis Lineages** (`render_hypothesis_lineage_md`): End-to-end trace per hypothesis linking `Router` → `Workers` → `Aggregation` → `StateManager`.
5. **Worker & Step Traces** (`get_worker_traces`, `render_worker_step_md`): Every ReAct step (`WorkerStepTrace`), including model attempts, deterministic repair notes, validator outcomes, and raw `tool_events.json` results.
6. **Component Subviews** (`render_component_subview`): Per-component inspection of parsed outputs, prompts, raw LLM responses, validation reports, and runtime artifacts.
7. **Ledger, State & Telemetry Views:** `BatchLedger` (`render_batch_ledger_md`), `CanonicalBatchState` evolution (`render_state_evolution_md`), `event_stream.jsonl` (`render_event_stream_md`), and technical/artifact diagnostics (`render_technical_details_md`).

### Inspecting Partially Failed or Recovered Runs
If a run crashed mid-round before writing `round_manifests/`, `_recover_round_manifests_fast()` in `inspector.py` uses the run's execution timestamp window and `batch_id` to reconstruct round timelines and component links from `runs/components/`, while `batch_ledger.json` preserves any `partial_round_manifest` committed by `round_executor.py`.
