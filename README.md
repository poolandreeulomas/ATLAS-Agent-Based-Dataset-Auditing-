# ATLAS

**Autonomous multi-agent auditing that uncovers shortcut learning, leakage, and redundancy in tabular NIDS datasets.**

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)
[![License: CC BY-NC-ND 4.0](https://img.shields.io/badge/License-CC%20BY--NC--ND%204.0-lightgrey)](LICENSE)
[![Status: Research Prototype](https://img.shields.io/badge/status-research%20prototype-amber)](docs/atlas_system_audit.md)

![ATLAS — Agent-Based Auditing for Tabular NIDS Datasets](assets/readme/hero.svg)

> **Status:** Active research prototype developed at *Technical University of Vienna (TU Wien)* (SIGMETRICS evaluation artifact in preparation). Non-commercial license ([CC BY-NC-ND 4.0](LICENSE)).

---

## Why ATLAS?

Academic NIDS benchmarks (**CICIDS2017**, **UNSW-NB15**) often hide structural artefacts — rigid destination-port assignments, collinear header fields, duplicated flows, and row-order leakage — that let classifiers score 99%+ in lab evaluation while failing on live networks.

- **Manual EDA** is slow and hard to reproduce across partitions.
- **Static scripts** only catch defects anticipated in advance.
- **Plain LLMs** cannot inspect large CSVs accurately and risk hallucinating statistics.

**ATLAS separates reasoning from measurement:** LLM agents decide *what* to investigate across iterative rounds, while **13 deterministic Python tools** compute every statistic on the raw CSV and record every prompt, validation check, and tool output under `runs/`.

**What ATLAS deliberately does not do:** ATLAS audits labeled tabular flow files (`.csv`, `.tsv`, `.tab`) read-only; it does not inspect raw PCAP packet payloads, modify source datasets automatically, or replace domain-level validation.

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
1. Creates a local `.venv/` and installs `requirements.txt`, `requirements-tui.txt`, and editable `atlas` (SHA-256 cached after the first run).
2. Prompts with hidden input for your **`OPENAI_API_KEY`** and saves it locally to `.env` (gitignored, `0600` on POSIX).
3. Launches ATLAS directly in the interactive TUI. Press **`M`** (or click **`⇄ Classic [M]`**) anytime to switch between the modern TUI and classic CLI.

Launcher & CLI flags: `--classic` (plain CLI), `--batch` (headless run), `--reset-key` (replace saved key), `--reinstall`, `--check-only`, `--theme night`, `--enter`, `--usage`, `--concept`, `--version`.

**Auditing your own CSV:** Drop any labeled `.csv` / `.tsv` / `.tab` file into `data/` (auto-discovered, gitignored), run pre-flight schema confirmation if labels are ambiguous, and select **`1` → Use ATLAS → `1` Analyze Dataset → `1` Run Partition** — or browse saved audits at zero LLM cost via **`L` Review Latest** / **`V` Saved Audits**.

---

## Real Audit Proof (CICIDS2017)

Running ATLAS on `CICIDS2017` produces structured Markdown audit dossiers backed by machine-checked JSON provenance:

### Sample 1 — Packet-Length & Subflow Collinearity (`Friday-WorkingHours-Afternoon-DDos`)

```text
Finding: Strong Redundancy and Near-Perfect Linear Dependencies Among Packet Length, Flag, and Subflow Features
Impact: 75/100 (High)   |   Confidence: 85/100 (Strong)
Evidence: Collinear cluster across Fwd Header Length, Average Packet Size, and Subflow Fwd Bytes;
          extreme class-conditioned shift on Destination Port; near-constant Bwd PSH/URG Flags.
```

Read the complete generated dossier: [`docs/batch_reports/Friday-WorkingHours-Afternoon-DDos.md`](docs/batch_reports/Friday-WorkingHours-Afternoon-DDos.md).

### Sample 2 — Feature Redundancy & Flow Duplication (`Friday-WorkingHours-Morning`)

On `Friday-WorkingHours-Morning.pcap_ISCX.csv` ([report](docs/batch_reports/Friday-WorkingHours-Morning.md)), ATLAS autonomously surfaced:
- **Near-constant flags & bulk features** (`Impact: 55/100`, `Confidence: 75/100`), such as `CWE Flag Count`, `Bwd PSH Flags`, `Bwd URG Flags`, and bulk rate columns.
- **Partition-wide collinear redundancy** (`Impact: 60/100`, `Confidence: 70/100`) across packet-count, header-length, and subflow metrics (reflecting known CICFlowMeter header duplication defects such as `Fwd Header Length` vs. `Fwd Header Length.1`).
- **Dataset-level duplication & imbalance** (`2,564` duplicated rows and an approximate `225:1` class imbalance).

Example preprocessing remediation once verified in a downstream pipeline:

```python
# Remove duplicated or zero-variance flow columns flagged in the audit dossier
df = df.drop_duplicates().drop(columns=["Fwd Header Length.1", "Subflow Fwd Bytes"], errors="ignore")
```

---

## How It Works

![ATLAS Three-Layer Investigation Architecture](assets/readme/architecture.svg)

1. **Cognitive Layer** (`atlas/components/`): *Semantic Extraction* builds a compact structural substrate; *Investigation Analysis*, *Hypothesis Ranking*, and *Planner* formulate and prioritize testable hypotheses.
2. **Execution Layer** (`atlas/tools/`): *Router* assigns bounded tasks to *ReAct Workers*, which call **13 deterministic Python tools** directly on the dataset partition (sharing cached facts via `BatchEvidenceStore`).
3. **Synthesis, Resilience & Critic** (`atlas/runtime/`): *Aggregation* merges findings while keeping contradictions and `open_gaps` explicit; *State Manager* commits append-only updates to `CanonicalBatchState`; *Critic* evaluates convergence across rounds; bounded validation retries and partial-hypothesis survival prevent single-step hiccups from aborting long runs.

| Execution Mode | Scope |
| :--- | :--- |
| `full_batch` | Multi-round audit + Critic + Final Partition Report *(default)* |
| `full_round` | Single end-to-end round + Round Report |
| `cognitive_only` | Substrate, hypotheses, ranking & plan only (no worker tool calls) |
| `cognitive_workers` | Router, workers, tools, aggregation, state & critic |

### Deterministic Analytical Tools (13 Registered)

Registered in [`atlas/tools/registry.py`](atlas/tools/registry.py) so every quantitative claim traces back to a tool `call_id`:

- **Distribution & Cardinality:** `feature_summary`, `distribution_analysis`, `cardinality_analysis`, `wasserstein`, `correlation`
- **Redundancy & Conditioning:** `feature_relation`, `dependency_concentration_analysis`, `conditional_feature_analysis`
- **Shortcuts, Locality & Leakage:** `shortcut_analysis`, `subgroup_stratified_analysis`, `neighborhood_consistency_analysis`, `duplication_analysis`, `row_order_leakage_analysis`

---

## Evaluation & Reproducibility

ATLAS includes a frozen baseline evaluation corpus and read-only metric extraction scripts under [`evaluation/`](evaluation/README.md) targeting three research questions:

- **RQ1 (Artifact Recovery):** Autonomous recovery of dataset artefacts documented in NIDS literature without hard-coded detection rules.
- **RQ2 (Investigation Dynamics):** Tool diversity, hypothesis evolution, and state stability across multi-round execution.
- **RQ3 (Cross-Dataset Generalization):** Behavior across **10 traffic partitions** (8 `CICIDS2017` partitions + 2 `UNSW-NB15` partitions; **15 runs** in [`evaluation/outputs/evaluation_summary_corrected.md`](evaluation/outputs/evaluation_summary_corrected.md)).

Baseline summary across the 15-run corpus: Tool Diversity Index mean `1.833`, Feature Revisit Rate mean `0.8589`, History Completeness `1.0`, and Provenance Completeness `1.0`.

Reproduce the read-only evaluation pipeline (zero LLM calls):

```bash
python evaluation/scripts/validate_corpus.py
python evaluation/scripts/extract_metrics.py
python evaluation/scripts/aggregate_metrics.py
python evaluation/scripts/extract_findings.py
```

---

## Limitations & Scope

- **LLM Runtime & Cost:** Full 3-round batch audits involve multi-agent reasoning steps across workers and synthesis stages; use `full_round` or `cognitive_only` for rapid checks.
- **Tabular Feature Level:** Operates on extracted CSV/TSV flow tables rather than raw PCAP packet payloads.
- **Supervised Target Required:** Class-conditioned drift and shortcut checks require a benign baseline label (resolved interactively during pre-flight inspection if non-standard).
- **Experimental Corpus:** The included 15-run baseline establishes initial coverage over CICIDS2017 and UNSW-NB15; broader benchmark replications remain ongoing work.

---

## Documentation & Reference

- **[Getting Started Tutorial & Custom Datasets](docs/getting-started-tutorial.md)** — one-command launch, `.csv`/`.tsv`/`.tab` onboarding, pre-flight schema checks, and execution scopes.
- **[Architecture & Resilience Contracts](docs/architecture.md)** — three-layer pipeline, `BatchEvidenceStore`, `CanonicalBatchState`, validation gates, and partial survival.
- **[Deterministic Tools Reference (13 Tools)](docs/tools-reference.md)** — `phase3a.tools.v1` contract, `call_id` provenance, and full catalogue of all 13 statistical tools.
- **[UI, Debugging & Run Observability](docs/ui-and-observability.md)** — Textual TUI vs. Classic CLI (`M`), Day/Night themes, `LiveRunScreen` events, and `RunInspectorScreen`.
- **[Paper Artifact & Reproducibility Guide](docs/reproducibility-and-artifact-guide.md)** — Paper Hub (`[2] Paper`), 15-run baseline corpus, zero-LLM-cost metric/figure scripts, and `pytest`.
- **[Configuration, Manual Install, Env Vars & Repository Map](docs/configuration.md)** — `ATLAS_*` overrides, repository layout, manual `pip` setup, and `pytest` commands.
- **[System Architecture Audit](docs/atlas_system_audit.md)** — detailed empirical component audit, state transitions, and provenance findings.
- **[Evaluation Pipeline](evaluation/README.md)** — corpus inventory and metric definitions.
- **[License](LICENSE)** — Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International (`CC BY-NC-ND 4.0`).

---
## Citation

If you use ATLAS in academic work, please cite:

```bibtex
@thesis{andreu2025atlas,
  author       = {Andreu, Pol},
  title        = {Auditing NIDS Datasets Using LLM Agents},
  school       = {Technische Universität Wien (TU Wien},
  year         = {2025},
  type         = {Bachelor's Thesis}
}
```
