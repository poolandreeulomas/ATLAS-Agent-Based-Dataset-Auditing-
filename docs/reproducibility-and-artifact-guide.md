# Paper Artifact & Scientific Reproducibility Guide

## Summary

ATLAS separates **zero-cost artifact verification** (reproducing metrics, findings, and figures from saved runs) from **live LLM evaluation campaigns**:

- **Paper Hub (`[2] Paper`):** Built into both the TUI (`PaperHubScreen`) and Classic CLI (`atlas/ui/guides/paper_reproducibility.py`), organizing experiments (`E1`, `E4`, `E6`), ablations (`A1–A3`), statistical baselines (Flood et al.), frozen configs, and reproducibility scripts.
- **Populated Baseline Corpus (15 Runs, 10 Partitions):** `evaluation/outputs/evaluation_summary_corrected.md` and `evaluation/findings/findings_corpus_summary.md` capture 15 baseline runs across **CICIDS2017** (13 runs, 8 partitions) and **UNSW-NB15** (2 runs, 2 partitions), yielding **109 extracted findings** across **12 canonical finding families** and **7 semantic families** with `1.0` History Completeness and `1.0` Provenance Completeness.
- **Zero-LLM-Cost Reproduction:** Four read-only Python scripts under `evaluation/scripts/` validate artifacts, extract per-run metrics, aggregate statistics, and extract findings; `evaluation/outputs/generate_figures_from_plan.py` regenerates Figures 01–10 (`.pdf` and `.png`).
- **Pending Frozen Paper Campaign:** Extended SIGMETRICS evaluation campaigns (`E1`–`E6`, `A1`–`A3`, `Flood et al.` common-scope baselines, and external unseen datasets such as ToN-IoT) are tracked in [`paper/plan_de_evaluacion.md`](../paper/plan_de_evaluacion.md) and marked as awaiting frozen execution under `evaluation/configs/` and `evaluation/baselines/`.

---

## 1. Paper Hub (`[2] Paper`) & Experiment Registry

Launch ATLAS and select **`2` Paper** from the Welcome screen (backed by [`atlas/ui/tui/screens/paper.py`](../atlas/ui/tui/screens/paper.py) and [`atlas/ui/guides/paper_reproducibility.py`](../atlas/ui/guides/paper_reproducibility.py)). The hub tracks five reviewer sections:

1. **Executed Experiments & Runs:**
   - **E1 — Literature Recovery:** Partition recovery across CICIDS2017, UNSW-NB15, and anchor repeats.
   - **E4 — Model Comparison:** Fixed-harness comparison across LLM models.
   - **E6 — Semantic Control (L0/L1):** Paired anonymized feature-name sensitivity runs on an anchor partition.
   - **External Dataset Transfer:** Unseen schema evaluation (e.g., ToN-IoT).
2. **Ablation Studies (`A1–A3`):**
   - **A1 — Direct ReAct (Single Agent):** Same substrate and 13 tools without hypothesis/planner workflow.
   - **A2 — Sequential Investigation:** Full cognitive layer with sequential execution.
   - **A3 — ATLAS without Critic:** Full pipeline with round-to-round Critic disabled (`ATLAS_ENABLE_CRITIC=0`).
3. **Statistical Baselines (Flood et al.):** Common-scope reproduction of CSV heuristics from Flood et al. (EuroS&P 2024) on identical partitions.
4. **Frozen Configurations & Manifests:** Tracked under `evaluation/configs/` and `evaluation/baselines/` (currently `.gitkeep` placeholders awaiting final paper freeze).
5. **Reproducibility Scripts:** Exact commands to regenerate metrics, findings, and figures from persisted logs.

---

## 2. Datasets, Partitions & Findings Corpus

### Baseline Evaluation Corpus
The current frozen baseline corpus under `evaluation/` covers **10 traffic partitions** across **2 benchmark datasets** (`evaluation/outputs/evaluation_summary_corrected.md`):

| Dataset | Partitions Covered | Runs | Findings Extracted |
| :--- | :--- | :---: | :---: |
| **CICIDS2017** | `Monday`, `Tuesday`, `Wednesday`, `Thursday-Infiltration`, `Thursday-WebAttacks`, `Friday-Morning` (4×), `Friday-DDoS` (2×), `Friday-PortScan` (2×) | 13 *(12 in `validate_corpus.py` + run `082`)* | 93 |
| **UNSW-NB15** | `Training`, `Testing` | 2 | 14 |
| **Total** | **10 partitions** | **15** | **109** |

### Baseline Metric Highlights (`evaluation_summary_corrected.md`)
- **Tool Diversity Index:** mean `1.833` (std `0.0879`)
- **Feature Revisit Rate:** mean `0.8589` (std `0.0893`)
- **Hypothesis Stability:** mean `0.39` (std `0.2274`)
- **Hypothesis Revision Rate:** mean `0.0412` (std `0.0039`)
- **Total Evidence Blocks:** mean `180.0667` across `32.7333` mean investigated features (`6.3545` evidence/feature)
- **History Completeness:** `1.0` across all 15 runs
- **Provenance Completeness:** `1.0` across all 15 runs
- **Cross-Run Evidence Production Stability:** `0.896` across 8 repeated-partition comparisons

### Canonical & Semantic Taxonomy (`evaluation/findings/`)
[`evaluation/findings/findings_corpus_summary.md`](../evaluation/findings/findings_corpus_summary.md) groups the 109 extracted findings into **12 canonical finding families** and **7 semantic families**:
1. *Feature Engineering Redundancy* (`Strong Feature Dependency Pairs`)
2. *Shortcut Learning Signals* (`Protocol Dominance / Shortcut`, `Destination Port Concentration`, `Low Diversity / Near-Constant Features`, `Flag Feature Uniformity`)
3. *Distributional Artifacts* (`Class Imbalance`)
4. *Temporal Artifacts* (`Temporal Attack Structure`)
5. *Label Structure Issues* (`Label Overlap / Weak Separability`)
6. *Data Quality Issues* (`Duplicate Rows`, `Representation-Sensitive Structure`)
7. *Genuine Behavioral Signals* (`Packet Length Structural Variation`, `Average Packet Size Variation`)

> [!NOTE]
> Literature matching and novelty assessment against published NIDS dataset critiques are performed manually using [`evaluation/reproducibility/manual_matching_template.md`](../evaluation/reproducibility/manual_matching_template.md) and audited in [`evaluation/audit/literature_matching_audit.md`](../evaluation/audit/literature_matching_audit.md).

---

## 3. Reproducing Quantitative Metrics & Figures (Zero LLM Cost)

All evaluation scripts operate strictly read-only on persisted runtime artifacts (`runs/partition_audits/` or legacy `Phase3/logs/phase3a_runtime_runs/`):

```bash
# Step 1: Validate artifact completeness (batch & worker JSONs + event_stream.jsonl)
python evaluation/scripts/validate_corpus.py

# Step 2: Extract per-run quantitative metrics
python evaluation/scripts/extract_metrics.py

# Step 3: Aggregate metrics across datasets and partitions
python evaluation/scripts/aggregate_metrics.py

# Step 4: Extract findings and canonical/semantic classifications
python evaluation/scripts/extract_findings.py
```

### Regenerating Paper Figures & Tables
To regenerate Figures 01–10 (`.pdf` and `.png`) and summary tables from the evaluation outputs:

```bash
python evaluation/outputs/generate_figures_from_plan.py
```

Generated outputs live under:
- `evaluation/outputs/`: `corpus_validation.json`, `run_metrics_corrected.{json,csv}`, `aggregated_metrics_corrected.{json,csv}`, `evaluation_summary_corrected.md`, `consistency_analysis.md`, `figures_from_plan/Figure_01..10.{pdf,png}`, `figures_from_plan/tables.md`.
- `evaluation/findings/`: `canonical_findings.json`, `findings_inventory.json`, `findings_frequency.csv`, `semantic_families.json`, `findings_corpus_summary.md`.
- `evaluation/audit/`: `claim_validation_report.md`, `metric_audit_report.md`, `consistency_audit.md`, `dataset_coverage_audit.md`, `findings_corpus_audit.md`, `hypothesis_stability_audit.md`, `literature_matching_audit.md`, `metric_field_mapping.md`.

---

## 4. Running Baselines, Ablations & Automated Tests

### Offline Automated Test Suite (`pytest`)
Verify the runtime, contracts, tools, data loaders, launcher, and TUI/CLI components offline:

```bash
pytest
```

### Running Controlled Ablations & Live Audits
- **Disable Critic (`A3`):** Set `ATLAS_ENABLE_CRITIC=0` (or `PHASE3A_ENABLE_CRITIC=0`).
- **Disable Neighborhood Consistency Tool:** Set `PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS=0`.
- **Pin Per-Stage Models (`E4`):** Set `OPENAI_MODEL`, `ATLAS_PLANNING_MODEL`, `ATLAS_WORKER_MODEL`, and `ATLAS_SYNTHESIS_MODEL` (see [`docs/configuration.md`](configuration.md)).
- **Frozen Campaign Status:** Refer to [`paper/plan_de_evaluacion.md`](../paper/plan_de_evaluacion.md) for the full experimental matrix, budgets, and frozen-campaign checklist before final artifact packaging.
