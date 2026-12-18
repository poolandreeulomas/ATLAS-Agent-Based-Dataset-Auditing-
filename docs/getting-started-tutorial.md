# Getting Started Tutorial & Custom Dataset Onboarding

## Summary

ATLAS audits labeled tabular NIDS datasets (`.csv`, `.tsv`, `.tab`) read-only by pairing LLM-driven investigation planning with **13 deterministic Python analytical tools** that measure the raw file directly.

- **Launch in one command:** Run `.\run.ps1` (Windows), `./run.sh` (macOS/Linux), or `python run.py` (any OS). The launcher creates `.venv/`, caches dependencies via SHA-256, prompts for `OPENAI_API_KEY` (stored in gitignored `.env`), and opens the interactive Textual TUI.
- **Zero-copy custom dataset onboarding:** Drop any labeled flow table into `data/` or pass a filesystem path. `inspect_custom_dataset_preflight()` validates headers, delimiter, encoding, numeric features, label distribution, and sibling leakage columns on bounded samples without loading multi-GB files into memory.
- **Four execution scopes:** Choose `full_batch` (default multi-round audit + Critic + final report), `full_round` (single round), `cognitive_only` (schema & hypotheses dry-run), or `cognitive_workers`.
- **Reproducible, inspectable outputs:** Every run writes JSON provenance, tool logs, and Markdown reports under `runs/partition_audits/` and `docs/batch_reports/`, which you can browse later at zero LLM cost via **`L` Review Latest** or **`V` Saved Audits**.

---

## 1. Prerequisites & Accepted Dataset Formats

### Software & API Requirements
- **Python:** `3.10+` (checked automatically by `run.py`).
- **OpenAI API key:** Required for LLM stages (`OPENAI_API_KEY`). Saved locally to `.env` (gitignored; `0600` permissions on POSIX).
- **OS:** Windows (PowerShell), macOS, or Linux.

### Supported Tabular Formats
ATLAS operates read-only on labeled flow-level tabular files with a header row:
- **Extensions:** `.csv`, `.tsv`, `.tab`.
- **Delimiters:** Automatically resolved by `_resolve_delimiter_for_path()` in [`atlas/data_io/validation.py`](../atlas/data_io/validation.py):
  - `.tsv` / `.tab` default to tab (`\t`).
  - `.csv` inspects the first line and uses `\t` or `;` if more frequent than `,`, otherwise defaults to `,`.
- **Encoding:** Reads UTF-8 first, falling back automatically to `latin-1` with a non-fatal warning if non-ASCII bytes are encountered.
- **Column Normalization:** Leading and trailing whitespace in column headers is stripped by default (`strip_column_names=True`), handling quirks such as CICIDS2017's `" Destination Port"` or `" Label"`.
- **Feature Types:** Numeric columns are audited directly by statistical tools; non-numeric metadata columns are handled according to `non_numeric_policy="encode_metadata"` unless explicitly placed in `ignored_columns`.

### Built-in Presets vs. Custom Datasets
[`atlas/data_io/dataset_config.py`](../atlas/data_io/dataset_config.py) defines built-in `DatasetConfig` presets:
- **`cic_ids_2017` (default):** `label_column="Label"`, `normal_labels=["BENIGN"]`, `attack_label_mode="non_normal"`.
- **`unsw_nb15`:** `label_column="label"`, `normal_labels=["0"]`, `attack_labels=["1"]`, `attack_label_mode="explicit_attack_labels"`, `ignored_columns=["id", "attack_cat"]`, `auxiliary_stratification_columns=["attack_cat"]`.

Any other dataset is handled through interactive pre-flight inspection and registered dynamically via `create_custom_dataset_config()` and `register_custom_dataset_config()`.

---

## 2. First Run with One Command

Clone the repository and run the platform launcher:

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

Universal fallback on any OS: `python run.py`.

### What the Launcher Automates
1. Verifies Python `>= 3.10`.
2. Creates or reuses a local `.venv/` (or a parent workspace `.venv/` that already has `atlas` installed).
3. Installs `requirements.txt`, `requirements-tui.txt` (unless `--classic` is passed), and editable `atlas` (`pip install --no-deps -e .`). A SHA-256 stamp over `requirements.txt`, `requirements-tui.txt`, and `pyproject.toml` skips `pip` on subsequent launches.
4. Checks `.env` / environment for a valid, non-placeholder `OPENAI_API_KEY`; if missing, prompts via hidden input (`getpass`) and writes `.env`.
5. Starts ATLAS in the modern Textual TUI (`--tui`, default).

### Launcher & Entrypoint Flags
| Flag / Command | Purpose |
| :--- | :--- |
| `--tui` | Launch modern Textual TUI *(default)* |
| `--classic` | Launch classic plain-terminal CLI |
| `--batch` | Run headless batch execution (`atlas.batch`) |
| `--reset-key` | Prompt to replace the saved `OPENAI_API_KEY` in `.env` |
| `--reinstall` | Force reinstalling Python dependencies |
| `--check-only` | Prepare `.venv` and API key without launching the UI |
| `--theme night` / `--theme day` | Start in Night (dark, white text) or Day (warm light) theme |
| `--enter` | Skip the Welcome screen and open `[1] Use ATLAS` directly |
| `--usage` / `--concept` / `--version` | Print usage, concept overview, or version and exit |

For manual installation or direct CLI entrypoints (`atlas`, `atlas --tui`, `atlas-batch`), see [`docs/configuration.md`](configuration.md).

### Navigating the Initial Screen
From the Welcome screen:
1. Select **`1` Use ATLAS** to open the interactive console.
2. Select **`1` Analyze Dataset** → **`1` Run Partition**.
3. Pick a discovered dataset under `data/` or enter a custom path.
4. Press **`M`** (or click **`⇄ Classic [M]`**) at any time to switch between the Textual TUI and Classic CLI while preserving your active session.

---

## 3. Auditing Custom CSVs (`data/` or Custom Path)

You can onboard any labeled tabular dataset in two ways:
- **Drop into `data/`:** Place `.csv`, `.tsv`, or `.tab` files anywhere under `data/` (gitignored). ATLAS discovers them recursively.
- **Custom filesystem path:** Choose the custom path option in the dataset selector and enter an absolute or relative path.

### Bounded Pre-Flight Schema Inspection
Before running any LLM or statistical tool, ATLAS runs `inspect_custom_dataset_preflight()` ([`atlas/data_io/validation.py`](../atlas/data_io/validation.py)):
1. **Path & Format Checks:** Verifies the file exists, is a regular file, is non-empty, and has a `.csv`, `.tsv`, or `.tab` extension.
2. **Bounded Sample Read:** Reads only `sample_rows=100` rows to inspect column headers, detect numeric columns, and identify candidate label columns—never loading multi-GB CSVs eagerly.
3. **Fast Row Estimation:** `_fast_count_lines()` performs an exact newline count for files `<= 25 MB` and estimates total rows from a `100 KB` sample for larger files.
4. **Full Label & Sibling-Leakage Scan:** `_scan_label_and_sibling_columns()` streams only the selected label column and candidate sibling-label columns (such as `attack_cat`, `category`, `subcategory`, `label_bin`, `ground_truth`) in `250,000`-row chunks via `usecols`. It computes `label_value_counts` and flags `suggested_ignored_columns`—columns whose values map 1-to-1 to the label and would otherwise leak ground truth into feature audits.

### Interactive Disambiguation
If the label column or benign baseline is non-standard (not `Label` / `BENIGN`), the UI presents the pre-flight report so you can:
1. Confirm or select the **ground-truth label column**.
2. Select one or more **normal/benign baseline values** (`normal_labels`).
3. Confirm **ignored columns** (pre-populated with `suggested_ignored_columns` such as `id` or `attack_cat`).

---

## 4. Choosing an Execution Scope & Runtime Controls

ATLAS supports four execution modes (configurable in the UI or via `ATLAS_EXECUTION_MODE` / `PHASE3A_EXECUTION_MODE`):

| Mode | Pipeline Stages Executed | When to Use |
| :--- | :--- | :--- |
| `full_batch` *(default)* | Semantic extraction → multi-round loop (Analysis, Ranking, Planner, Router, Workers, Aggregation, State Manager, Critic) → Final Partition Report | Complete autonomous audit across up to `ATLAS_MAX_ROUNDS` (default `3`). |
| `full_round` | Semantic extraction → 1 full investigation round + Round Report | Fast single-round audit to inspect hypotheses and initial tool evidence. |
| `cognitive_only` | Semantic extraction → Analysis → Ranking → Planner (no Router or Worker tool calls) | Rapid schema & hypothesis dry-run at minimal token cost. |
| `cognitive_workers` | Full cognitive + execution + synthesis + Critic loop without final batch report | Testing worker/tool/critic dynamics. |

### Headless Batch Execution
For scripted or CI runs without the interactive UI, set `NIDS_DATASET_PATH` (and optional `ATLAS_*` overrides in [`docs/configuration.md`](configuration.md)) and run:

```bash
python run.py --batch
# or directly inside .venv:
atlas-batch
```

---

## 5. Reading Outputs & Applying Remediations

### Where Artifacts Are Written
- **Partition audit runs:** `runs/partition_audits/phase3a_runtime_run_<index>_<dd-mm>_<batch_tag>/`
  Contains `batch_ledger.json`, `initial_state.json`, `runtime_summary.json`, `runtime_metrics.json`, `event_stream.jsonl`, `runtime_terminal.log`, `round_manifests/`, and `run_manifest.json`.
- **Dataset-level runs:** `runs/dataset_audits/`
- **Isolated component/tool debug runs:** `runs/components/<component>/`
- **Generated Markdown dossiers:** `docs/batch_reports/<partition>.md` (plus `final_batch_report` artifacts under `runs/components/final_batch_report/`).

### Reviewing Saved Audits (Zero LLM Cost)
Press **`L`** (**Review Latest**) or **`V`** (**Saved Audits**) from the UI to open `RunInspectorScreen` on any historical run without making LLM calls.

### Interpreting a Dossier & Applying Fixes
Each Markdown report (e.g., [`docs/batch_reports/Friday-WorkingHours-Afternoon-DDos.md`](batch_reports/Friday-WorkingHours-Afternoon-DDos.md)) organizes findings with:
- **Impact & Confidence scores** (`0–100`) and severity classification.
- **Evidence & Provenance:** Every quantitative claim links to tool `call_id` / `evidence_ids` backed by deterministic CSV measurements.
- **Contradictions & `open_gaps`:** Explicitly preserved uncertainties where evidence was mixed or incomplete.
- **Recommended Mitigations:** Concrete preprocessing checks you can validate in your downstream ML pipeline—for example:
  ```python
  # Example remediation after verifying audit findings on CICIDS2017:
  df = df.drop_duplicates()
  df = df.drop(columns=["Fwd Header Length.1", "Subflow Fwd Bytes", "Destination Port"], errors="ignore")
  ```
