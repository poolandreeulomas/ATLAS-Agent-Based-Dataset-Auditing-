# ATLAS Configuration, Repository Map & Evaluation Reference

## Repository Structure

```text
nids-smell-audit/
├── run.py / run.ps1 / run.sh   # One-command cross-platform launchers
├── atlas/
│   ├── components/             # Isolated pipeline stages (semantic_extraction, worker, critic, reporting, ...)
│   ├── runtime/                # Partition & dataset orchestrators, canonical state, instrumentation
│   ├── tools/                  # 13 deterministic CSV auditing tools + registry & validator
│   ├── data_io/                # Dataset config, loaders, validation & profiling
│   ├── ui/                     # Interactive CLI, modern Textual TUI, unified Help & Paper Hub
│   ├── utils/                  # OpenAI client helpers, logging, metrics & formatting
│   ├── paths.py / config.py    # Centralized configuration & artifact path resolution
│   └── batch.py / __main__.py  # Headless (`atlas-batch`) & module (`python -m atlas`) entrypoints
├── data/                       # Raw dataset partitions (CSV/TSV, gitignored)
├── runs/                       # Persisted audit artifacts: partition_audits/, dataset_audits/, components/
├── evaluation/                 # Reproducibility scripts, baselines, frozen configs & outputs
├── tests/                      # Automated test suite (`pytest`)
├── docs/                       # Architecture diagrams, system audit & sample batch reports
└── paper/                      # Conference manuscript & evaluation plan
```

---

## Manual Installation & Direct Entrypoints

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate

pip install -r requirements.txt -r requirements-tui.txt
pip install --no-deps -e .
cp .env.example .env   # set OPENAI_API_KEY
```

Direct entrypoints once installed:

```bash
atlas --tui          # Modern Textual TUI
atlas                # Classic plain-terminal CLI
atlas-batch          # Headless batch execution
pytest               # Full automated test suite
```

---

## Environment Variables

| Variable | Legacy Alias | Default / Description |
| :--- | :--- | :--- |
| `OPENAI_API_KEY` | — | **Required.** OpenAI API key (stored in gitignored `.env`) |
| `OPENAI_MODEL` | — | Default model (`gpt-6-luna`) |
| `ATLAS_EXECUTION_MODE` | `PHASE3A_EXECUTION_MODE` | `full_batch`, `full_round`, `cognitive_only`, or `cognitive_workers` |
| `ATLAS_MAX_ROUNDS` | `PHASE3A_MAX_ROUNDS` | Maximum rounds per partition (`3`) |
| `ATLAS_PLANNING_MODEL` | `PHASE3A_PLANNING_MODEL` | Optional override for planning, ranking, and routing |
| `ATLAS_WORKER_MODEL` | `PHASE3A_WORKER_MODEL` | Optional override for ReAct worker agents |
| `ATLAS_SYNTHESIS_MODEL` | `PHASE3A_SYNTHESIS_MODEL` | Optional override for aggregation, state, critic, and reports |
| `ATLAS_RUNS_DIR` | — | Override output directory (`./runs`) |
| `ATLAS_DATA_DIR` | — | Override dataset discovery directory (`./data`) |

---

## Evaluation & Reproducibility Scripts

```bash
python evaluation/scripts/validate_corpus.py
python evaluation/scripts/extract_metrics.py
python evaluation/scripts/aggregate_metrics.py
```

See [evaluation/README.md](../evaluation/README.md) and [docs/atlas_system_audit.md](atlas_system_audit.md) for details.
