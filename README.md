# ATLAS

**Autonomous multi-agent auditing that uncovers shortcut learning, leakage, and redundancy in tabular NIDS datasets.**

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)
[![License: CC BY-NC-ND 4.0](https://img.shields.io/badge/License-CC%20BY--NC--ND%204.0-lightgrey)](LICENSE)
[![Status: Research Prototype](https://img.shields.io/badge/status-research%20prototype-amber)](docs/atlas_system_audit.md)

![ATLAS — Agent-Based Auditing for Tabular NIDS Datasets](assets/readme/hero.svg)

> **Status:** Active research prototype (SIGMETRICS artifact in preparation). Non-commercial licence ([CC BY-NC-ND 4.0](LICENSE)).

---

## Why ATLAS?

Academic NIDS benchmarks (**CICIDS2017**, **UNSW-NB15**) often hide structural artefacts — rigid port assignments, collinear header fields, duplicate flows, and row-order leakage — that let classifiers score 99%+ in lab evaluation while failing on live networks.

- **Manual EDA** is slow and hard to reproduce across partitions.
- **Static scripts** only test bugs anticipated in advance.
- **Plain LLMs** cannot inspect large CSVs accurately and risk hallucinating statistics.

**ATLAS separates reasoning from measurement:** LLM agents decide *what* to investigate, while **13 deterministic Python tools** compute every statistic on the raw CSV and record every prompt, validation check, and output under `runs/`.

---

## Quickstart (One Command)

Requires **Python 3.10+** and your own **OpenAI API key**. No manual virtualenvs, `pip install`, or `.env` editing.

```powershell
# Windows (PowerShell)
git clone https://github.com/poolandreeulomas/nids-smell-audit.git
cd nids-smell-audit
.\run.ps1
```

```bash
# macOS / Linux
git clone https://github.com/poolandreeulomas/nids-smell-audit.git
cd nids-smell-audit
./run.sh
```

*(Universal fallback on any OS: `python run.py`.)*

**What happens automatically:**
1. Creates a local `.venv/` and installs `requirements.txt`, `requirements-tui.txt`, and `atlas` (cached via hash after the first run).
2. Prompts you with hidden input for your **`OPENAI_API_KEY`** and saves it locally to `.env` (gitignored, never committed).
3. Launches ATLAS directly in the interactive TUI. Press **`M`** (or click **`⇄ Classic [M]`**) anytime to switch between the modern TUI and classic CLI.

Useful flags: `--classic` (plain CLI), `--batch` (headless run), `--reset-key` (replace saved key), `--reinstall`, `--theme night`, `--enter`.

---

## Example Output (Real Partition Audit)

Running ATLAS on `CICIDS2017` (`Friday-WorkingHours-Afternoon-DDos.pcap_ISCX.csv`) produces a traceable Markdown report plus full JSON evidence ([read full sample report](docs/batch_reports/Friday-WorkingHours-Afternoon-DDos.md)):

```text
Finding: Strong Redundancy and Near-Perfect Linear Dependencies Among Packet Length, Flag, and Subflow Features
Impact: 75/100 (High)   |   Confidence: 85/100 (Strong)
Evidence: Collinear cluster across Fwd Header Length, Average Packet Size, and Subflow Fwd Bytes;
          extreme class-conditioned shift on Destination Port; near-constant Bwd PSH/URG Flags.
```

Drop any `.csv` / `.tsv` file inside `data/` (automatically discovered and ignored by Git), then press **`1` → Use ATLAS → `1` Analyze Dataset → `1` Run Partition** — or inspect saved runs with zero LLM cost via **`L` Review Latest** / **`V` Saved Audits**.

---

## How It Works

![ATLAS Three-Layer Investigation Architecture](assets/readme/architecture.svg)

1. **Cognitive Layer** (`atlas/components/`): *Semantic Extraction* builds a compact schema substrate; *Investigation Analysis*, *Hypothesis Ranking*, and *Planner* formulate and prioritize testable hypotheses.
2. **Execution Layer** (`atlas/tools/`): *Router* assigns bounded tasks to *ReAct Workers*, which invoke **13 deterministic Python tools** directly on the CSV (cardinality, correlation, duplication, row-order leakage, shortcut analysis, Wasserstein shift, subgroup & neighborhood consistency).
3. **Synthesis & Critic** (`atlas/runtime/`): *Aggregation* merges findings while preserving contradictions, *State Manager* appends to `CanonicalBatchState`, *Critic* checks round-over-round convergence, and *Reporting* writes the final Markdown report + JSON bundle.

| Execution Mode | Scope |
| :--- | :--- |
| `full_batch` | Multi-round audit + Critic + Final Partition Report *(default)* |
| `full_round` | Single end-to-end round + Round Report |
| `cognitive_only` | Substrate, hypotheses, ranking & plan only (no worker tool calls) |
| `cognitive_workers` | Router, workers, tools, aggregation, state & critic |

---

## Documentation & Reference

- **[Configuration, Manual Install & Environment Variables](docs/configuration.md)** — `ATLAS_*` options, manual `pip` setup, repository map, and `pytest` commands.
- **[System Architecture Audit](docs/atlas_system_audit.md)** — detailed component contracts and provenance design.
- **[Evaluation Pipeline](evaluation/README.md)** — corpus validation and metric extraction scripts.
- **[License](LICENSE)** — Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International (`CC BY-NC-ND 4.0`).
