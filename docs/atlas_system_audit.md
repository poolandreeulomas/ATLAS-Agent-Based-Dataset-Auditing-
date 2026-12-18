# Comprehensive Technical and Scientific Audit of the ATLAS Multi-Agent System

**Audit Scope:** Thesis methodology ([TFG_Report](file:///C:/Users/Uni/Desktop/TFG/Thesis_reports/TFG_Report/TFG.tex)), documentation, Phase 3A implementation ([nids-smell-audit/Phase3](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/main.py)), and the two most recent completed real executions (**Run 124** on CICIDS2017 `Wednesday-workingHours.pcap_ISCX.csv` and **Run 125** on UNSW-NB15 `UNSW_NB15_testing-set.csv`, executed on 2026-11-18). *(Note: the chronologically newer folder `dataset_run_20261118_135442` was excluded as a synthetic test fixture containing `"error_message": "Simulated failure"`).*  
**Audit Posture:** Read-only empirical investigation. No repository source code, prompts, configurations, or runtime scripts were modified.

---

## 1. Executive Summary

### Central Verdict
ATLAS (**Agent-based Testing and Labelling Audit System** / multi-agent Phase 3A framework) **partially fulfils its intended research purpose as a hypothesis-driven structural screening assistant, while systematically failing to achieve autonomous verification closure, full-feature discovery coverage, and cross-hypothesis synthesis**. Across Runs 124 and 125, the framework reliably recovers prominent single-feature shortcuts (`Destination Port` balanced accuracy `0.9446` in CICIDS2017 Wednesday; `sttl` `0.8772`, `dttl`, and `ct_state_ttl` `0.8485` in UNSW-NB15), exact duplicate-row ratios (`81,909` rows / `11.82%` in Run 124; `74,072` rows / `42.24%` in Run 125), and exact/near-exact redundant feature pairs (`Total Fwd Packets` == `Subflow Fwd Packets`, `Fwd Header Length` == `Fwd Header Length.1`, `is_ftp_login` == `ct_ftp_cmd`). However, **0 of 11 hypotheses across both runs reached resolution (`status="unresolved"` for all `h1–h6` in Run 124 and `h1–h5` in Run 125)**, critical dataset design smells were blind-spotted by deterministic ingestion bottlenecks, and more than half of all tool executions and worker LLM turns generated zero new evidence.

### Quantitative Snapshot of Runs 124 & 125

| Metric | Run 124 (`Wednesday-workingHours.pcap_ISCX.csv`) | Run 125 (`UNSW_NB15_testing-set.csv`) |
|---|---|---|
| **Batch ID** | `phase3a_batch_1811141350_wednesday-workinghours.pcap_iscx_9008f2` | `phase3a_batch_1811150812_unsw_nb15_testing-set_d5ef03` |
| **Dataset Dimensions (raw CSV)** | `692,703` rows × `79` cols (`6` classes, `4.0e4` imbalance) | `175,341` rows × `45` cols (`2` modeled classes after dropping `id`, `attack_cat`; `2.131` imbalance) |
| **Model & Config** | `gpt-6-luna` everywhere; `temperature=0.0` (stripped by client); `critic_enabled=True`; `max_rounds=3`; `selection_budget=3`; `max_worker_steps=8`; `max_tasks_per_hypothesis=4` | Same (`gpt-6-luna` everywhere; `critic_enabled=True`; `max_rounds=3`; `PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS` disabled in runtime env) |
| **Wall-Clock Duration** | `30.30 min` (`1,817,951 ms`) orchestrator; `31.36 min` to end of `final_batch_report` (`63.07 s`) | `14.35 min` (`860,757 ms`) orchestrator; `15.08 min` to end of `final_batch_report` (`43.87 s`) |
| **Total API Calls / Tokens** | `227` calls / `1,066,686` tokens (`914,824` in, `151,862` out, `0` cached) | `212` calls / `991,127` tokens (`849,542` in, `141,585` out, `0` cached) |
| **Overview Feature Coverage** | `40 / 78` features entered `overview_summary_min` (`48.7%` excluded) | `22 / 42` numeric/encoded features entered `overview_summary_min` (`47.6%` excluded) |
| **Tool Calls (Total / Unique / Redundant)** | `182` total / `87` unique / `95` repeated (`52.2%` redundant), `0` tool errors | `174` total / `83` unique / `91` repeated (`52.3%` redundant), `0` tool errors (`5` skipped-disabled) |
| **Resolved Hypotheses (`v10`)** | `0 / 6` resolved (all `status="unresolved"`) | `0 / 5` resolved (all `status="unresolved"`) |
| **Final State Commitment** | `final_audit_committed: false`; `final_batch_auditor_run_path: ""` | `final_audit_committed: false`; `final_batch_auditor_run_path: ""` |

### Key Systemic Root Causes Identified
1. **Structural Blindness at Ingestion (`src/explore.py` & `semantic_extraction/input_builder.py`):** `overview_summary_min` admits only `40/79` columns in Run 124 and `22/45` in Run 125 (`top_features` truncates at 8). In CICIDS2017 Wednesday, `Init_Win_bytes_forward` (which has only `5–15` unique values across all 4 DoS classes vs `5,698` in `BENIGN`) and `Init_Win_bytes_backward` (`4` unique values in 231,073 `DoS Hulk` rows) never entered the structural substrate. In UNSW-NB15, `DatasetConfig` drops `attack_cat` completely, and integer rank-encoding of `proto` and `service` discards value codebooks—making ATLAS blind to `Generic -> service=dns` (`39,116 / 40,000` rows) and attack-family-specific artefacts.
2. **Self-Inflicted Metric Distortion (`src/explore.py::distribution_metrics`):** Computing per-class dominant ratio and entropy over **20 global quantile bins** across `692,703` rows collapses all `11` distinct Heartbleed packet-size values (`Average Packet Size` range `1603.6–1713.9`) into a single top quantile bin (`dominant_ratio=1.0`, `entropy=0.0`), directly conflicting with `analyze_feature_by_class` (`unique_values=11`). This instrumentation artifact spawned an entire spurious hypothesis (`h5` in Run 124) that consumed `2` rounds (`R2` & `R3`) without ever diagnosing its own binning code. Likewise, SciPy Jensen-Shannon *distance* saturates at $\sqrt{\ln 2} \approx 0.832555$ whenever any class has disjoint support, leaving both worker and report modules baffled.
3. **Zero-Value LLM & Orchestration Overhead (`inter_hypothesis_aggregation`, `worker`, `state_manager`):**
   - `inter_hypothesis_aggregation` spends `103.56 s` (Run 124) and `102.31 s` (Run 125) prompting an LLM to copy `aggregation` JSON **character-for-character verbatim** (`0` semantic diffs across all `6/6` round invocations).
   - `worker` uses a rigid 8-step state machine forcing `4` reasoning-only `continue` LLM calls per task; even single-tool duplication tasks consume `8` LLM calls (`81.1%` and `79.7%` of all API calls belong to `worker`).
   - `state_manager` prompts (`WHEN IN DOUBT PRESERVE`) and append-only invariants accumulate monotonic lists of findings (`19`), open gaps (`9–10`), and contradictions (`8–14` preserved) without ever resolving a single gap or closing a hypothesis.
4. **Broken Reporting & Context Propagation (`partition_context.py`, `final_batch_report`):** Neither `Wednesday-workingHours.pcap_ISCX.csv` nor `UNSW_NB15_testing-set.csv` matches a partition phenomenon rule, defaulting both runs to `generic_network_traffic.txt` ("without a reliable phenomenon label"). `final_batch_report/prompt_builder.py` injects contradictory compliance boilerplate (`DO NOT RETURN MARKDOWN ... RETURN ONLY A FULLY VALID OUTPUT OBJECT` vs `Return the complete report as Markdown text`), while `final_batch_report/input_resolver.py` drops `dataset_config`, reads nonexistent `.get("description")` keys on updates/contradictions (always emitting `"No major updates recorded."`), and has no direct access to raw tool metrics.

---

## 2. Research Objectives and Intended Methodology

### 2.1 Thesis Objectives & Research Questions (Phase 1.1)
According to [introduction.tex](file:///C:/Users/Uni/Desktop/TFG/Thesis_reports/TFG_Report/introduction.tex), [state_of_art.tex](file:///C:/Users/Uni/Desktop/TFG/Thesis_reports/TFG_Report/state_of_art.tex), and [methodology.tex](file:///C:/Users/Uni/Desktop/TFG/Thesis_reports/TFG_Report/methodology.tex), ATLAS is formulated as an **assistive, evidence-grounded forensic auditing framework** for tabular processed NIDS benchmark datasets (evaluated on CICIDS2017 and UNSW-NB15)—explicitly framed as a researcher support system rather than an autonomous expert replacement ([introduction.tex](file:///C:/Users/Uni/Desktop/TFG/Thesis_reports/TFG_Report/introduction.tex)).

Its three core research questions are:
- **RQ1 (Literature Artefact Recovery):** Can an agentic auditing framework recover documented NIDS dataset flaws, biases, and shortcut-learning artefacts known from prior literature?
- **RQ2 (Autonomous Investigation Quality):** Can multi-stage agentic reasoning form testable structural hypotheses, select targeted statistical checks, revise hypotheses across rounds, and avoid redundant or unsupported claims?
- **RQ3 (Cross-Dataset Generalization):** Does the methodology generalize across datasets built with heterogeneous traffic-generation and feature-extraction pipelines (CICFlowMeter / CICIDS2017 vs IXIA PerfectStorm + Argus/Bro-IDS / UNSW-NB15) without hardcoding dataset-specific exploit rules?

### 2.2 Taxonomy of NIDS Dataset Design Smells & Literature Catalogue
Drawing on Flood et al. (2024) ("Bad Design Smells in Benchmark NIDS Datasets"), Geirhos et al. (shortcut learning), Jacobs et al., Lanvin et al. (2022), and Zoghi & Serpen (2021) ([state_of_art.tex](file:///C:/Users/Uni/Desktop/TFG/Thesis_reports/TFG_Report/state_of_art.tex)), the thesis organizes smells into **six conceptual families** (poor data diversity, highly dependent features, unclear ground truth, wrong labels, traffic collapse, artificial diversity) and operationalizes a **16-artefact evaluation catalogue** across three detectability tiers ([appendices.tex](file:///C:/Users/Uni/Desktop/TFG/Thesis_reports/TFG_Report/appendices.tex)):

- **Tier 1 (Directly detectable from tabular statistics, `6` artefacts):** `CIC-01` (duplicate packets/rows), `CIC-03` (duplicated `Fwd Header Length` & `Subflow` / derived feature redundancy), `CIC-04` (DoS fixed packet sizes/ports), `CIC-05` (Heartbleed uniform packet lengths/port 444), `UNSW-01` (`sttl`/`ct_state_ttl`/protocol dominance shortcuts), `UNSW-02` (severe binary/class imbalance).
- **Tier 2 (Partially detectable via indirect proxies, `5` artefacts):** `CIC-06` (SSH/traffic distribution anomalies / artificial regularity), `CIC-08` (limited traffic diversity / constant bulk-metric & TCP flag blocks), `UNSW-04` (synthetic IXIA traffic artefacts / near-constant & low-cardinality structures), `UNSW-05` (Reconnaissance/Portmap & service/protocol concentration), `UNSW-06` (duplicate/repeated flow representations).
- **Tier 3 (Unobservable or weakly observable in tabular CSV splits, `5` artefacts):** `CIC-02` (mislabelled PortScan/session ground truth), `CIC-07` (fixed temporal attack execution schedules lacking timestamps in processed CSVs), `CIC-09` (PCAP/flow-extraction timeout & payload truncations), `UNSW-03` (Shellcode/Exploits attack-category class overlap in feature space), `UNSW-07` (Shellcode DNS/attack-category-specific artefacts).

### 2.3 Intended Architectural & Epistemic Principles
The thesis ([methodology.tex](file:///C:/Users/Uni/Desktop/TFG/Thesis_reports/TFG_Report/methodology.tex)) intentionally migrated away from a monolithic ReAct single-agent loop ([docs/architecture/Current_architecture.md](file:///C:/Users/Uni/Desktop/TFG/docs/architecture/Current_architecture.md)) toward a decomposed Phase 3A runtime built around six methodological principles:
1. **Separation of Exploration, Strategy, Routing, Execution, and State Mutation:** Prevents tool-calling loops from corrupting global hypotheses or bypassing evidence grounding.
2. **Evidence-Substrate Grounding:** Every hypothesis and claim must bind to immutable evidence identifiers (`e1..eN` from deterministic profiling, `call_id` references from tool runs).
3. **Preservation of Contradictions & Negative Evidence:** Tensions should not be smoothed away prematurely; conflicting metrics must survive into canonical state for targeted resolution.
4. **Adaptive Multi-Round Investigation (`R1 -> R2 -> R3`):** Hypothesis Ranking, Planning, and a meta-cognitive Critic are expected to shift effort toward unresolved gaps and away from saturated features.
5. **Anti-Leakage Isolation:** Workers receive only local task scopes and allowed actions, keeping tool execution empirical rather than narrative-driven.
6. **Conservative Epistemic Reporting:** Conclusions must separate observed partition associations from causal mechanisms or cross-partition generalization claims.

### 2.4 Audit Evaluation Reference Framework (Phase 1.2)
To evaluate actual ATLAS behaviour independently of surface prose polish, this audit establishes seven evaluation criteria:

| Dimension | Definition & Operational Success Criteria |
|---|---|
| **1. Discovery Capability** | Coverage of the dataset's feature space; recall of documented Tier 1/Tier 2 smells and genuine non-trivial dataset flaws; absence of blind spots created by preprocessing truncation. |
| **2. Investigation Quality** | Hypothesis specificity, progressive narrowing from broad exploration to discriminating checks, avoidance of circular verification, and closure of open gaps (`status` transition from `unresolved`). |
| **3. Evidence Quality** | Quantitative precision (sample supports, denominators, within-class rates), alignment between metric definitions (`nunique`, quantile entropy, JS distance), and faithful preservation from tool outputs to final report. |
| **4. Specificity** | Exact identification of implicated features, value concentrations, class subsets, and feature-pair boundaries—versus generic hedging ("several features show differences"). |
| **5. Reliability** | Structural determinism of deterministic modules, reproducibility of validation contracts, and consistent adherence to configuration flags across runs and datasets. |
| **6. Efficiency** | Ratio of unique informative tool calls and productive LLM calls to total latency, token spend, and step budget; minimization of duplicate calls and pass-through LLM steps. |
| **7. Scientific Validity** | Consistency between reported findings and raw dataset ground truth; separation of instrumentation artifacts from dataset flaws; calibrated epistemic scope. |

---

## 3. Actual Architecture and Component Contracts

### 3.1 End-to-End Execution Pipeline (Phase 2.1)
Inspection of [main.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/main.py), [phase3_runtime/orchestrator.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/phase3_runtime/orchestrator.py), and [phase3_runtime/round_executor.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/phase3_runtime/round_executor.py) reveals the actual runtime topology executed in Runs 124 and 125:

```mermaid
flowchart TD
    A["CLI / main.py<br/>DatasetConfig + Env Flags"] --> B["DatasetLoader + explore.py + feature_index.py<br/>Deterministic Partition Profiling"]
    B --> C["semantic_extraction/input_builder + evidence_projector<br/>overview_summary_min + e1..eN Evidence Records"]
    C --> D["Semantic Extraction (LLM)<br/>Compressed Regions + Contradictions + Tensions"]
    D --> E["Initial Investigation Analysis (LLM, R0)<br/>Generates h1..hK + Initial Canonical State v1"]
    E --> F{"Round Loop r = 1..max_rounds (3)"}
    F --> G["Hypothesis Ranking (LLM)<br/>Selects <= 3 Hypotheses from Unresolved Pool"]
    G --> H["Planner (LLM)<br/>1 Strategy/Selected Hyp + Critic Guidance Injection"]
    H --> I["Per-Hypothesis Loop (Sequential Routing -> Parallel Workers -> Seq Agg)"]
    I --> I1["Router (LLM)<br/>Splits Strategy into 1..4 WorkerTasks + Allowed Action Classes"]
    I1 --> I2["Workers (Parallel ThreadPool, 8-Step Choreography)<br/>Tool Registry Execution (10 Registered Tools)"]
    I2 --> I3["Aggregation (LLM)<br/>Merges WorkerResults + Validates Evidence Refs"]
    I3 --> J["Inter-Hypothesis Aggregation (LLM)<br/>Verbatim Copy Check Against Aggregation Outputs"]
    J --> K["State Manager (Sequential LLM per Selected Hyp, v -> v+1)<br/>Monotonic Append to Findings, Gaps, Contradictions"]
    K --> L{"r < max_rounds (3)?"}
    L -- "Yes (R1, R2)" --> M["Critic (LLM)<br/>Emits prompt_snippet for Next Round"]
    M --> N["Post-Round Investigation Analysis (LLM)<br/>Revises/Adds Hypotheses (R2, R3)"]
    N --> F
    L -- "No (R3)" --> O["Critic (Skipped Internally) -> Finalization Check<br/>final_batch_auditor Stub Skipped (Dead)"]
    O --> P["Final Batch Report (LLM)<br/>Markdown Synthesis from State v10 Only"]
```

Key architectural control details verified in code:
- **Orchestration Concurrency:** Within a round ([round_executor.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/phase3_runtime/round_executor.py)), hypotheses are routed sequentially, worker tasks for a hypothesis run concurrently via `ThreadPoolExecutor`, and `state_manager` commits run sequentially (`v1->v2->v3->v4` in R1, `v4->v7` in R2, `v7->v10` in R3).
- **State Store & Versioning ([state/store.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/state/store.py), [state/schema.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/state/schema.py)):** Canonical state holds `structural_substrate`, `interpretive_hypotheses`, and `revision_log`. Each selected hypothesis mutation increments `state_version` by 1 (`v1` -> `v10` over 3 rounds × 3 hypotheses).
- **Tool Registry ([tools/registry.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/tools/registry.py), [tools/contracts.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/tools/contracts.py)):** Exactly **10** deterministic tools are registered and mapped 1-to-1 from worker action classes: `duplication_analysis`, `feature_summary`, `cardinality_analysis`, `distribution_analysis`, `feature_relation`, `shortcut_analysis`, `wasserstein`, `correlation`, `dependency_concentration_analysis`, and `neighborhood_consistency_analysis`.
- **LLM Wrapper ([utils/openai_response.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/utils/openai_response.py)):** Calls OpenAI `client.responses.create(...)`. Any model starting with `"gpt-6"` (such as `gpt-6-luna` used throughout Runs 124–125) has `temperature` silently stripped (lines 38, 63–66).

### 3.2 Explicit Discrepancies: Thesis vs. Documentation vs. Actual Implementation

| Aspect | Thesis ([methodology.tex](file:///C:/Users/Uni/Desktop/TFG/Thesis_reports/TFG_Report/methodology.tex), [results.tex](file:///C:/Users/Uni/Desktop/TFG/Thesis_reports/TFG_Report/results.tex)) | Documentation ([README.md](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/README.md), [Current_architecture.md](file:///C:/Users/Uni/Desktop/TFG/docs/architecture/Current_architecture.md)) | Actual Implementation & Observed Runs 124–125 |
|---|---|---|---|
| **Overall Architecture** | Multi-stage Phase 3A pipeline with `final_batch_auditor` Which has been eliminated because it didn't add any value at end | [Current_architecture.md](file:///C:/Users/Uni/Desktop/TFG/docs/architecture/Current_architecture.md) describes an obsolete single-agent ReAct loop (`agent/loop.py`, 5 tools) (simply because it is an obsolete document) | Phase 3A multi-agent runtime ([orchestrator.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/phase3_runtime/orchestrator.py)); `final_batch_auditor` dead; replaced by `final_batch_report` |
| **Registered Tool Suite** | Table 3.1 lists `8` tools, omitting `wasserstein` and `correlation` | [README.md](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/README.md) claims `9` tools including nonexistent `gini_analysis` and `ks_analysis` while omitting `dependency_concentration_analysis` & `neighborhood_consistency_analysis` The readMe should be updated then | `10` tools registered in [tools/registry.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/tools/registry.py); `neighborhood_consistency_analysis` gated by `PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS` (disabled in Run 125) |
| **Model Allocation** | Orchestration: `gpt-4.1-mini`; Workers: `gpt-5.4-mini` (~15.5 min, ~€0.881/run) | Code defaults in [main.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/main.py) set `gpt-4.1-mini` | Both Runs 124 & 125 executed **all** 11 LLM components on `gpt-6-luna` (`temperature` stripped)|
| **Critic Activation** | Claims Critic enabled in intermediate rounds (`PHASE3A_ENABLE_CRITIC` default 0 in Appendix) It should be activated so we see it's effects on the system | [README.md](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/README.md) table says default `1`; [main.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/main.py) hardcodes default `"0"` | Live runs overrode Critic ON (`critic_enabled: True`); [round_executor.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/phase3_runtime/round_executor.py) still invokes Critic wrapper in R3 before internal `skipped` gate |
| **Inter-Hypothesis Aggregation** | Described as synthesizing cross-hypothesis findings across workers | Framed as cross-hypothesis aggregation | Prompt ([inter_hypothesis_aggregation.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/phase3_runtime/inter_hypothesis_aggregation.py)) forces a **character-for-character verbatim copy** of `aggregation` outputs (`0` semantic diffs in 6/6 calls) |
| **Final Batch Auditor vs Report** | `final_batch_auditor` checks audit completeness before finalization | [README.md](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/README.md) documents `final_batch_auditor` | `final_batch_auditor_bundle = {}` never populated; `final_audit_committed` always `false`; `final_batch_report` runs *after* `runtime_metrics` initial commit |
| **Worker Step Budget** | Config step limit `10` (`NIDS_MAX_STEPS`) | Both 8 and 10 mentioned in appendices | [config.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/config.py) sets `MAX_STEPS=10`, orchestrator runs `max_worker_steps=8`, prompt hardcodes an 8-step reasoning/action schedule |

---

## 4. Component-by-Component Evaluation (Specification A–G & Observed Behaviour)

### 4.1 DatasetConfig, DatasetLoader & Partition Context
- **Intended Responsibility:** Parse CSV partitions safely, distinguish label vs feature columns, drop surrogate identifiers, and supply accurate behavioral context about the partition's expected traffic phenomena ([data/dataset_config.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/data/dataset_config.py), [data/loader.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/data/loader.py), [data/partition_context.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/data/partition_context.py)).
- **Actual Implementation:** Drops configured ignored columns (`["id", "attack_cat"]` in UNSW-NB15), converts non-numeric columns (`proto`, `service`, `state`) to integer rank codes via `pd.factorize` / categorical ordering without saving a decoding table, and resolves `partition_context` via filename token matching.
- **Inputs & Outputs:** Receives CSV path + preset (`cicids2017` / `unsw_nb15`). Outputs cleaned `DataFrame`, `DatasetConfig`, and phenomenon context text.
- **Observed Behaviour (Runs 124–125):**
  - *Rank encoding loss:* UNSW `proto` and `service` were converted to opaque integers with no mapping dictionary exposed downstream.
  - *Label collapse:* Dropping `attack_cat` reduced UNSW-NB15 from 10 attack/normal categories (`Generic`, `Exploits`, `Fuzzers`, `DoS`, `Reconnaissance`, `Analysis`, `Backdoor`, `Shellcode`, `Worms`, `Normal`) to binary `0/1`. We should not loss this information no.
  - *Context Fallback Failure:* `resolve_partition_phenomenon("Wednesday-workingHours.pcap_ISCX.csv")` returned `None` (no `wednesday` or `dos` match rule active for that path/filename logic) and `UNSW_NB15` has no directory under `data/partition_contexts/`. Both runs fell back to [generic_network_traffic.txt](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/data/partition_contexts/cicids2017/generic_network_traffic.txt) (`"without a reliable phenomenon label"`).
- **Verdict:** **Prevents system from fulfilling intended function** (on phenomenon attribution, UNSW categorical decoding, and multi-class attack inspection).

### 4.2 Deterministic Data Exploration & Evidence Projector
- **Intended Responsibility:** Compute deterministic partition overview statistics (`analyze_partition`, `feature_cardinality`, `shortcut_analysis`) and project concise structured evidence records (`e1..eN`) as an empirical substrate ([src/explore.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/src/explore.py), [src/feature_index.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/src/feature_index.py), [semantic_extraction/input_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/semantic_extraction/input_builder.py), [evidence_projector.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/semantic_extraction/evidence_projector.py)).
- **Actual Implementation:** Caches single-feature summaries, cross-validated depth-2 stump balanced accuracy, duplication counts, high-correlation pairs, constant features, and class-conditioned distribution metrics (`distribution_metrics` at [src/explore.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/src/explore.py#L108-L128)), then projects a bounded subset (`overview_summary_min`) and `evidence_records`.
- **Critical Weaknesses Validated in Runs 124–125:**
  1. **Severe Feature Truncation (`feature_scope_refs`):** Only `40 / 78` numeric features in Run 124 (`53` evidence records) and `22 / 42` in Run 125 (`46` evidence records) entered `overview_summary_min`, with `top_features` capped at `8` (representative features selected: `['Destination Port', 'Average Packet Size', 'Packet Length Mean']` in Run 124; `['sttl', 'dttl', 'ct_state_ttl']` in Run 125). Consequently, `39` raw columns in Wednesday (`Init_Win_bytes_forward`, `Init_Win_bytes_backward`, `PSH/ACK/URG/FIN Flag Count`, `Flow IAT *`, `Flow Bytes/s`) and `23` in UNSW (`proto`, `service`, `dur`, `rate`, `sload`, `tcprtt`, `smean`, `dmean`, etc.) were effectively invisible at hypothesis formation. It should not have this severe truncation.
  2. **20-Quantile Global Binning Artifact:** For float columns with `>50` unique values, `distribution_metrics` computes **global 20-quantile bins** over all rows before slicing per class, whereas `analyze_feature_by_class` computes raw `nunique()`. On Heartbleed (`n=11`), all 11 values of `Average Packet Size` (`1603.60–1713.91`) sit in the top global bin `(1000.833, 2612.0]`, producing `dominant_ratio=1.0, entropy=0.0` despite `nunique=11`.
  3. **JS-Distance Saturation:** `scipy.spatial.distance.jensenshannon` (square root of divergence) outputs $\sqrt{\ln 2} \approx 0.832555$ whenever two class distributions are disjoint over the binned grid (e.g., `e50–e53` in Run 124), conveying zero discrimination magnitude across disjoint pairs.
- **Verdict:** **Reduces investigation quality / partially prevents fulfilling function** (core engine is fast and accurate for surfaced features, but truncation and global binning directly cause blind spots and false contradictions).

### 4.3 Semantic Extraction
- **Intended Responsibility:** Compress `e1..eN` substrate evidence into coherent structural regions, weak signals, contradictions, and unresolved tensions without inventing ungrounded patterns ([semantic_extraction/prompt_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/semantic_extraction/prompt_builder.py), [runner.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/semantic_extraction/runner.py)).
- **Observed Behaviour:** Executed once per run (`39.33 s` Run 124, `34,432 -> 12,923` chars; `27.87 s` Run 125, `25,983 -> 9,873` chars), `0` retries, valid JSON schema on first pass.
  - Run 124 (`53` evidence inputs): produced `5` structural regions, `2` preserved weak signals, `1` contradiction (the Heartbleed summary conflict), `1` unresolved tension.
  - Run 125 (`46` evidence inputs): produced `4` structural regions, `1` weak signal, `0` contradictions, `1` unresolved tension (`ct_state_ttl` equal unique count vs distributional divergence).
- **Assessment:** Cleanly grouped surfaced signals and faithfully flagged the Heartbleed and `ct_state_ttl` tensions present in its input; entirely limited by the upstream `overview_summary_min` truncation.
- **Verdict:** **Correct behaviour** (given its truncated inputs).

### 4.4 Investigation Analysis
- **Intended Responsibility:** Form initial falsifiable hypotheses (`mode="initial"`) and incrementally refine/propose new hypotheses after rounds (`mode="post_round"`) based on emerging findings and critic feedback ([investigation_analysis/input_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/investigation_analysis/input_builder.py), [prompt_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/investigation_analysis/prompt_builder.py), [runner.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/investigation_analysis/runner.py)).
- **Observed Behaviour:** Ran `3` times per batch (`38.33 s` total Run 124 -> `h1..h6`; `31.73 s` Run 125 -> `h1..h5`), `0` retries. In both runs, initial hypotheses accurately spanned the substrate regions (`h1` duplicates, `h2` feature redundancy, `h3` constant/low-diversity features, `h4` class-conditioned/shortcut features, plus tension hypotheses `h5`/`h6`). Post-round invocations (`R2`, `R3`) did not add new hypotheses or resolve existing ones, largely preserving initial framings.
- **Verdict:** **Suboptimal but acceptable** (strong initial structural taxonomy within substrate limits, minimal iterative evolution post-round). How could we make it better?

### 4.5 Hypothesis Ranking
- **Intended Responsibility:** Prioritize up to `selection_budget` (`3`) hypotheses per round based on unresolved risk, uncertainty, and breadth/novelty tradeoffs ([hypothesis_ranking/context_resolver.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/hypothesis_ranking/context_resolver.py), [prompt_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/hypothesis_ranking/prompt_builder.py), [runner.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/hypothesis_ranking/runner.py)).
- **Observed Behaviour:** Fast (~6–7 s/round; `19.89 s` Run 124, `20.24 s` Run 125), `0` retries.
  - Run 124 selections: `R1=['h1','h2','h4']`, `R2=['h4','h3','h5']`, `R3=['h4','h5','h6']` — ensured all 6 hypotheses were investigated at least once while keeping high-risk `h4` active across all 3 rounds.
  - Run 125 selections: `R1=['h4','h2','h3']`, `R2=['h1','h4','h5']`, `R3=['h4','h1','h2']` — similarly covered all 5 hypotheses while re-investigating high-leverage `h4`, `h1`, and `h2`.
- **Weakness:** Cannot distinguish a genuinely unresolved scientific question from an unclosable monotonic gap count because all selected hypotheses remain `"unresolved"` with growing gap lists.
- **Verdict:** **Correct behaviour** (balanced coverage and sensible priority allocation).

### 4.6 Planner
- **Intended Responsibility:** Translate each selected hypothesis + current state gaps + Critic guidance into a strategy containing `strategic_objective`, `key_checks`, `success_criteria`, and `router_constraints` without naming exact tool names or worker packaging ([planner/context_resolver.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/planner/context_resolver.py), [prompt_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/planner/prompt_builder.py), [validator.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/planner/validator.py)).
- **Actual Weaknesses & Observed Behaviour:** Executed `3` times per run (`54.50 s` Run 124, `53.10 s` Run 125), `0` retries.
  - Notice regex guardrails in [planner/validator.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/planner/validator.py#L11-L24) ban exact tool names and operational words (`budget`, `assign to`, `execute`). Consequently, Planner emits abstract methodological requests (*"compare class-conditioned patterns across alternative partition views"*, *"examine whether unique counts and dominant ratios use aligned rows"*) that **exceed what ATLAS's 10 single-dataset tabular tools can actually execute**. Workers have no SQL/Python REPL, no external partition access, no row-level inspection, and no duplicate-group clustering tool—creating a chronic **Planner–Tool Capability Mismatch** that forces repetitive descriptive tool calls instead of gap closure.
  - *Critic responsiveness:* In Run 125 R3, Planner explicitly incorporated R2 Critic (`obs_2`) feedback by instructing `h4` to *"Test whether ct_state_ttl adds separable evidence beyond sttl, dttl, and state, addressing whether further ct_state_ttl distribution work is discriminating or redundant"*. In Run 124 R3, however, despite R2 Critic urging specialized tools, Planner repeated near-identical `Destination Port` / Heartbleed checks across `h4`, `h5`, `h6`.
- **Verdict:** **Reduces investigation quality** (frequently demands analyses impossible under the 10-tool schema). How could it be upgraded?

### 4.7 Router
- **Intended Responsibility:** Decompose each planner strategy into bounded `WorkerTask` specifications (`max_tasks = min(max_tasks_per_hypothesis, max(1, key_check_count))` per [context_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/phase3_runtime/context_builder.py#L486)), bind `local_context_refs`, and assign `allowed_actions` ([router/context_reducer.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/router/context_reducer.py), [prompt_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/router/prompt_builder.py)).
- **Observed Behaviour:** Executed `9` times per run (`131.97 s` Run 124 -> `23` tasks; `102.96 s` Run 125 -> `21` tasks), `0` retries.
- **Concrete Failures Observed:**
  1. **Admitted Disabled Tool (`neighborhood_consistency_verification`):** In Run 125 R3 (`h4-task-3`), Router admitted `neighborhood_consistency_verification` in `allowed_actions` even though `PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS` was disabled in runtime configuration—resulting in `5` wasted skipped tool calls.
  2. **Over-narrow `local_context_refs`:** In Run 124 R1 `h2` (`router_run_527`), all three tasks (`h2-task-1..3`) were bound solely to `['e20']`, ignoring `32` other correlation/dependency refs in the substrate, until later rounds. Conversely, in Run 124 R3 `h4`, a broad ref slice caused repeated re-execution across tasks.
  3. **Task Over-splitting & Unbounded Action Lists:** Workers dispatched multiple tasks covering identical features without cross-task deduplication (`95/182` and `91/174` repeated tool calls).
- **Verdict:** **Reduces investigation quality**. How can we avoid these errors?

### 4.8 Worker & Execution Adapter
- **Intended Responsibility:** Iteratively choose deterministic verification tools over scoped features, inspect outputs, check consistency, and emit grounded `WorkerResult` evidence blocks ([worker/prompt_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/worker/prompt_builder.py), [runner.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/worker/runner.py), [execution_adapter.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/worker/execution_adapter.py), [validator.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/worker/validator.py)).
- **Actual Implementation Defect — Hardcoded 8-Step Choreography:** Each worker task is forced through an 8-step prompt schedule (`steps 1, 2, 4, 6` must return `decision="continue"` pure prose reasoning; `steps 3, 5, 7` emit tool `actions`; `step 8` must emit `decision="finish"`). Every single worker task across both runs executed **all 8 LLM steps**, even single-tool duplication tasks (`Run 124 R1 h1-task-1` ran `1` tool in `step 3` and spent steps `4, 5, 6, 7` emitting empty/idle continuations before `step 8 finish`—`8` LLM calls for `1` tool call!).
- **Duplicate Validation Bypass (`worker/validator.py:367-372`):** Intra-step uniqueness keys actions by `(action_class, context_ref, feature_name, related_feature_name)`. Including `context_ref` in the signature allows the **exact same tool and feature** to run multiple times inside the same step when attached to different `context_ref` IDs—directly observed in Run 125 R2 `h4_task_3` step 5 (`dttl` × 2 via `e5`/`e29`; `state` × 2 via `e7`/`e31`) and `h5-task-2` step 3 (`ct_state_ttl` `wasserstein` × 2 and `shortcut_analysis` × 2 via `e12`/`e43`).
- **Observed Overhead:** `184` LLM calls (`5,859.24 s` cumulative thread-time, `3,051,525` prompt chars) in Run 124 and `169` calls (`1,654.12 s`, `2,753,758` prompt chars, `1` `result_repair` retry in R3 `h2-task-1` for unknown ref `h2-task-07_call_01`) in Run 125.
- **Verdict:** **Reduces investigation quality & severely degrades efficiency**.

### 4.9 Tool Layer (10 Deterministic Statistical Tools)
- **Intended Responsibility:** Compute deterministic dataset-wide and per-class statistics without LLM hallucination ([tools/registry.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/tools/registry.py)).
- **Actual Capabilities & Gaps:**
  - `duplication_analysis` (`2` calls Run 124, `2` Run 125): Returns partition-wide duplicate counts and top per-class counts, **not per-class rates, denominators, group-size distributions, or conflicting-label duplicate checks**. Workers cannot answer Planner/StateManager duplicate-group questions.
  - `distribution_analysis`: Exhibits the global 20-quantile binning distortion (`h5` Heartbleed) and sciPy JS-distance $\sqrt{\ln 2}$ saturation (`0.832555`).
  - `shortcut_analysis`: Useful 1D decision-stump CV balanced accuracy (raw and deduplicated), `35` calls Run 124, `30` Run 125—heavily over-called on identical features.
  - `feature_relation`, `feature_summary`, `cardinality_analysis`: Reliable single-feature/pair computations, though lacking class-conditioned correlation recalculation or subset filtering.
  - `wasserstein` (`3` calls Run 124, `9` Run 125) and `correlation` (`1` call each): Valid binary-label checks (`attack` vs `normal`), occasionally invoked on already-characterized features.
  - `dependency_concentration_analysis` (`0` calls Run 124, `11` Run 125): Valid Herfindahl-like concentration index over squared correlations, ignored completely in Run 124 despite Critic prompts.
  - `neighborhood_consistency_analysis` (`0` calls Run 124, `5` calls Run 125): Computes 5-NN label agreement on 10,000 stratified rows; **runtime-disabled in Run 125**, silently returning `{"skipped": True, "reason": "disabled_by_runtime_config", "metrics": {}}` with `status="ok"`.
- **Verdict:** **Partially helpful / locally flawed** (good deterministic core for 1D checks, missing conditional/multivariate/group-structure tools and broken binning/disable-flag reporting).

### 4.10 Per-Hypothesis Aggregation & Validation/Repair Engine
- **Intended Responsibility:** Consolidate up to 4 parallel `WorkerResult` objects per hypothesis per round, preserve contradictions (`preserved_contradiction_ids`), map `evidence_ids` -> verified `call_id` strings, and identify remaining `open_gaps` ([aggregation/input_resolver.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/aggregation/input_resolver.py), [prompt_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/aggregation/prompt_builder.py), [runner.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/aggregation/runner.py), [validator.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/aggregation/validator.py), [validation_repair_engine/integration.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/validation_repair_engine/integration.py)).
- **Observed Behaviour:** Executed `9` times per run (`153.08 s` Run 124, `147.15 s` Run 125). Enforces strict grounding: invalid/invented `call_id` references are pruned or repaired deterministically without losing provenance refs in handoff JSON (`evidence_refs` and `merged_finding_records`).
- **Weakness:** Summary compression strips away exact numerical distributions and sample counts present inside `worker/tool_events.json` unless explicitly copied into worker prose, initiating prose-level information dilution before `state_manager`.
- **Verdict:** **Suboptimal but acceptable**.

### 4.11 Inter-Hypothesis Aggregation
- **Intended Responsibility (Thesis):** Perform cross-hypothesis synthesis across active hypotheses after a round ([methodology.tex](file:///C:/Users/Uni/Desktop/TFG/Thesis_reports/TFG_Report/methodology.tex)).
- **Actual Implementation ([inter_hypothesis_aggregation.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/phase3_runtime/inter_hypothesis_aggregation.py)):** Constructs a large JSON prompt containing all per-hypothesis aggregation handoffs and instructs the LLM to reproduce `source_hypothesis_records` **character-for-character verbatim**.
- **Observed Behaviour:** Executed `3` times per run (`103.56 s`, `70,167` prompt / `60,765` resp chars in Run 124; `102.31 s`, `66,581` prompt / `57,073` resp chars in Run 125). Direct diff check confirms **`semantic_diffs_vs_aggregation = 0`** across all `6/6` executions.
- **Verdict:** **Prevents system from fulfilling intended cross-hypothesis function & pure efficiency waste** (`>100 s` and `~130k` chars per run spent copying JSON verbatim).

### 4.12 State Store & State Manager
- **Intended Responsibility:** Update canonical hypothesis statuses (`unresolved` -> `resolved` / `refuted` / `supported`), consolidate merged findings cleanly, close answered gaps, and carry unresolved tensions ([state_manager/prompt_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/state_manager/prompt_builder.py), [runner.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/state_manager/runner.py), [validator.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/state_manager/validator.py)).
- **Actual Implementation Defect:** Validator invariants and prompt rules (`WHEN IN DOUBT PRESERVE`) enforce monotonic preservation of existing `evidence_refs`, prior findings, and open gaps. In Runs 124 and 125 (`9` LLM calls each: `149.84 s` Run 124, `167.65 s` Run 125, `0` repairs), **zero gaps were closed**, contradictions monotonically accumulated (`h4` reached `8` preserved contradictions in Run 124 and `14` in Run 125), and **100% of hypotheses stayed `"unresolved"`** (`0 / 11` closed).
- **Verdict:** **Prevents system from fulfilling hypothesis-closure function**.

### 4.13 Critic
- **Intended Responsibility:** Audit process quality between rounds (gap resolution, tool concentration, feature fixation) and inject actionable `prompt_snippet` guidance into subsequent Planner, Hypothesis Ranking, and Investigation Analysis stages ([critic/input_resolver.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/critic/input_resolver.py), [prompt_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/critic/prompt_builder.py), [runner.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/critic/runner.py)).
- **Observed Behaviour:** Executed in `R1` and `R2`, cleanly skipped internally on `R3` (`4.4 ms` Run 124, `2.9 ms` Run 125). Accurately diagnosed process stalls in **both** runs:
  - *Run 124 R1 (`obs-001`, `9.29 s`):* Flagged `0` resolved gaps and heavy concentration on `Destination Port` / `feature_relation`; urged specialized unused tools.
  - *Run 124 R2 (`round002_verification_balance`, `17.27 s`):* Flagged `15` new findings with `0` gaps resolved and packet-size fixation; urged unused tools (`duplication_analysis`, `dependency_concentration_analysis`).
  - *Run 125 R1 (`13.73 s`, `2` obs):* Flagged `cardinality_analysis` concentration (`21` calls) with `0` gaps resolved.
  - *Run 125 R2 (`17.42 s`, `2` obs):* Flagged `20` distribution calls, `17` `ct_state_ttl` touches, and unused `neighborhood_consistency_analysis` (`obs_2`). This directly triggered Planner & Router in R3 to add `neighborhood_consistency_analysis`—which then failed silently because the tool itself was env-disabled!
- **Verdict:** **Correct behaviour** (diagnostic observations were accurate and concise, though upstream/downstream constraints limited their impact, especially in Run 124).

### 4.14 Final Batch Auditor (Dead) & Final Batch Report
- **Final Batch Auditor:** Documented in thesis and stubbed in [orchestrator.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/phase3_runtime/orchestrator.py), where `final_batch_auditor_bundle` remains `{}` (`final_audit_committed: false`). Completely non-functional.
- **Final Batch Report ([final_batch_report/input_resolver.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/final_batch_report/input_resolver.py), [prompt_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/final_batch_report/prompt_builder.py), [runner.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/final_batch_report/runner.py)):** Generates the final Markdown audit report (`Run 026` in `63.07 s` -> `24,893` chars; `Run 027` in `43.87 s` -> `22,713` chars).
- **Verified Bugs & Weaknesses:**
  1. **Contradictory Prompt Instructions:** Lines 1–57 of both `prompt.txt` artifacts prepend JSON-object compliance boilerplate (`DO NOT RETURN MARKDOWN ... RETURN ONLY A FULLY VALID OUTPUT OBJECT`), directly contradicting lines 461–465 (`Return the complete report as Markdown text. Do not add JSON wrapper`). Both `gpt-6-luna` runs followed the trailing Markdown instruction, avoiding catastrophic formatting failure despite the prompt conflict.
  2. **Broken Input Projections (`input_resolver.py`):** Line 72 omits `dataset_config` when calling `build_partition_context`; line 177 reads `update.get("description")` (missing key), causing both reports to falsely state `"No major updates recorded."` despite 9 state revisions (`v1 -> v10`); lines 283/291 read `.get("summary")` on contradiction/tension objects that store `"description"`.
  3. **Tool-Evidence Amnesia:** `_INTERNAL_ID_RE` strips `e\d+` and `task_\d+_step_\d+` references, and raw `tool_events` are not supplied—preventing the report writer from checking denominator counts (e.g., `Heartbleed n=11` or `BENIGN=440,031` class totals) or diagnosing why `Heartbleed` or `JS=0.832555` occurred.
- **Verdict:** **Suboptimal / Flawed** (produces nuanced, well-calibrated epistemic prose while inheriting broken context strings and missing raw quantitative tables).

---

## 5. Execution Analysis of the Two Most Recent Real Runs

### 5.1 Run Comparability
Runs 124 and 125 are comparable at the **runtime and model level** (identical `Phase3` runtime codebase, identical `gpt-6-luna` model across all components, `max_rounds=3`, `selection_budget=3`, `max_worker_steps=8`, `critic_enabled=True`, executed 24 minutes apart on 2026-11-18). They differ intentionally at the **dataset level** (evaluating RQ3 cross-benchmark generalization):
- **Run 124 (`Wednesday-workingHours.pcap_ISCX.csv`):** 6-class extreme imbalance (`4.0e4`: `BENIGN 440,031`, `DoS Hulk 231,073`, `DoS GoldenEye 10,293`, `DoS slowloris 5,796`, `DoS Slowhttptest 5,499`, `Heartbleed 11`), `79` raw columns, pure numeric CICFlowMeter outputs.
- **Run 125 (`UNSW_NB15_testing-set.csv`):** Binary-collapsed (`label 1 = 119,341` [68.06%], `label 0 = 56,000`), `45` raw columns (2 dropped, 3 categorical rank-encoded), `42.24%` duplicates post-drop (`0` full-row duplicates with `id`), `PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS` disabled in env.

### 5.2 Exact Pipeline Reconciliation (227 Calls / 212 Calls)

| Component | Invocations (R124 / R125) | LLM Calls (R124 / R125) | Cumulative Duration (R124 / R125) | Retries / Repairs |
|---|---|---|---|---|
| `semantic_extraction` | 1 / 1 | 1 / 1 | 39.33 s / 27.87 s | 0 / 0 |
| `investigation_analysis` | 3 / 3 | 3 / 3 | 38.33 s / 31.73 s | 0 / 0 |
| `hypothesis_ranking` | 3 / 3 | 3 / 3 | 19.89 s / 20.24 s | 0 / 0 |
| `planner` | 3 / 3 | 3 / 3 | 54.50 s / 53.10 s | 0 / 0 |
| `router` | 9 / 9 | 9 / 9 | 131.97 s / 102.96 s | 0 / 0 |
| `worker` | 23 tasks / 21 tasks | 184 / 169 | 5,859.24 s* / 1,654.12 s* | 0 / 1 (`result_repair`) |
| `aggregation` | 9 / 9 | 9 / 9 | 153.08 s / 147.15 s | — |
| `inter_hypothesis_aggregation` | 3 / 3 | 3 / 3 | 103.56 s / 102.31 s | 0 / 0 |
| `state_manager` | 9 / 9 | 9 / 9 | 149.84 s / 167.65 s | 0 / 0 |
| `critic` | 2 active + 1 skipped / same | 2 / 2 | 26.56 s / 31.15 s | — |
| `final_batch_report` | 1 / 1 | 1 / 1 | 63.07 s / 43.87 s | — |
| **Exact Total Verified** | — | **227 / 212** | **31.36 min / 15.08 min wall-clock** | **0 / 1** |

*\*Note: `worker` duration sums across concurrent `ThreadPoolExecutor` tasks within each hypothesis, explaining why `5,859.24 s` exceeds `30.30 min` wall-clock time.*

### 5.3 Hypothesis Evolution & Information Flow Trace

#### Run 124 (`Wednesday-workingHours.pcap_ISCX.csv`)
Initial hypotheses generated at `v1` and carried to `v10`:
- `h1` *(R1; rev=1, mf=2, g=4, c=0, ev=2)*: Exact duplicate rows (`81,909` / `11.82%`).
- `h2` *(R1; rev=1, mf=6, g=4, c=0, ev=33)*: Exact/strong packet/header/timing/flag redundancies (`Total Fwd Packets == Subflow Fwd Packets`, `Total Length of Fwd Packets == Subflow Fwd Bytes`, `Fwd Header Length == Fwd Header Length.1`, `Packet Length Mean ~ Average Packet Size` $r=0.9982$).
- `h3` *(R2; rev=1, mf=5, g=4, c=0, ev=30)*: 10 single-valued bulk-metric and flag features (8 confirmed single-valued; `Bwd Avg Bulk Rate` and `Bwd Avg Bytes/Bulk` left unchecked).
- `h4` *(R1, R2, R3; rev=3, mf=19, g=9, c=8, ev=44)*: Strong class-conditioned and 1D shortcut signals in `Destination Port` (`0.9446` CV balanced accuracy raw/deduped) and packet-size features (`Average Packet Size` `0.9079`, `Packet Length Mean` `0.9036`).
- `h5` *(R2, R3; rev=2, mf=9, g=6, c=8, ev=49)*: Apparent Heartbleed contradiction (`nunique=11` vs `dominant_ratio=1.0, entropy=0.0`).
- `h6` *(R3; rev=1, mf=5, g=4, c=3, ev=11)*: Class-imbalance distortion risk on class-conditioned profiles.

**End-to-End Lineage & Distortion Trace (`h5` Heartbleed Mystery):**  
`src/explore.py` computed raw `nunique=11` (`feature_summary` -> `Average Packet Size` `min=1603.60, max=1713.91`), while `distribution_metrics` binned all `692,703` rows into 20 global quantiles (`top bin = (1000.833, 2612.0]`), assigning all 11 Heartbleed rows to 1 bin (`dominant_ratio=1.0, entropy=0.0`). `Semantic Extraction` flagged this as a contradiction (`e50–e53`). `Investigation Analysis` turned it into `h5`. `Planner` and `Worker` ran `feature_summary` and `distribution_analysis` **repeatedly across R2 and R3**, reproducing the exact same numbers without noticing the quantile binning code, and also observed repeated identical JS values (`0.832555` = $\sqrt{\ln 2}$) across disjoint classes. `State Manager` preserved `8` contradictions on `h5`. Finally, `Final Batch Report` ([report.md](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/logs/final_batch_report_runs/final_batch_report_run_026_18-11_phase3a_batch_1811141350_wednesday_worki/report.md#L83-L102)) responsibly refused to declare Heartbleed constant, treating it as an "unresolved summary-alignment problem"—accurate epistemic caution, yet caused entirely by ATLAS auditing its own unaligned metric implementation.

#### Run 125 (`UNSW_NB15_testing-set.csv`)
Initial hypotheses generated at `v1` and carried to `v10`:
- `h1` *(R2, R3; rev=2, mf=2, g=3, c=0, ev=3)*: Partition-wide duplicate rows (`74,072` / `42.24%` after dropping `id, attack_cat`; `69,962` class `1`, `4,110` class `0`).
- `h2` *(R1, R3; rev=2, mf=8, g=4, c=4, ev=55)*: Pairwise dependencies (`is_ftp_login == ct_ftp_cmd`, `dwin–swin` row-equal `0.995`, byte/packet/loss pairs, vs near-zero `ct_srv_dst–dbytes`).
- `h3` *(R1; rev=1, mf=5, g=2, c=0, ev=29)*: Low-cardinality features (`10` scoped features: binary/FTP/state/window/depth).
- `h4` *(R1, R2, R3; rev=3, mf=19, g=10, c=14, ev=96)*: Localized class separation & 1D shortcuts (`sttl`, `dttl`, `ct_state_ttl`, `state`, `ct_dst_sport_ltm`, `dload`, `dpkts`), stump balanced accuracies `0.7026–0.8772`, Wasserstein drift (`sttl=1.486`, `ct_state_ttl=1.329`, `dttl=0.482`), and mixed dedup behavior.
- `h5` *(R2; rev=1, mf=5, g=3, c=0, ev=14)*: `ct_state_ttl` having equal unique-value count (`5` in both classes) alongside high stump score (`0.8485`) and differing distributions.

**Information Loss Observed Across Stages in Both Runs:**
- **Totals & Denominator Stripping:** Both final reports complained that *class sample counts were unavailable* (`Heartbleed support` in Run 124; overall `BENIGN`/`attack` totals for duplication rate calculation in Runs 124–125) and that *dominant port/TTL values were unknown*—**even though `support.per_class` (`11` Heartbleed, `440,031` BENIGN, `56,000` Normal, `119,341` Attack) WAS present in `tool_events.json`!** Narrative compression in `worker -> aggregation -> state_manager` discarded class denominators.
- **Verbatim Copy & Blind Disabling:** Run 125 `R3 h4-task-3` executed 5 `neighborhood_consistency_analysis` calls (`dttl`, `dpkts`, `ct_dst_sport_ltm`, `dload`, `state`), all returning `skipped=True, disabled_by_runtime_config` with empty metrics, consuming action steps without flagging an environment configuration error.

---

## 6. Findings and Literature Comparison (Phase 5)

### 6.1 Systematic Recovery Against the 16 Appendix C Artefacts
Ground-truth verification directly against `Wednesday-workingHours.pcap_ISCX.csv` (`692,703` rows) and `UNSW_NB15_testing-set.csv` (`175,341` rows) establishes what Runs 124 and 125 actually recovered vs. missed:

| ID (Tier) | Documented Literature Artefact | Dataset Partition Applicability | Observed Recovery in Run 124 / Run 125 | Verification & Structural Explanation |
|---|---|---|---|---|
| **CIC-01 (T1)** | Duplicated packets / exact duplicate rows | **Applicable** (`81,909` exact dup rows) | **Recovered (`h1`)** | Exact count (`81,909`, `11.82%`) confirmed; lacks duplicate-group size & per-class rates (`DoS Hulk` vs `BENIGN` totals stripped in prose). |
| **CIC-02 (T3)** | Mislabelled PortScan flows | *Not applicable to Wednesday* (no `PortScan` class) | **N/A** | `Label` contains only `BENIGN`, `DoS Hulk/GoldenEye/slowloris/Slowhttptest`, `Heartbleed`. |
| **CIC-03 (T1)** | Duplicated `Fwd Header Length` & derived redundancy | **Applicable** (`Fwd Header Length == .1`, `Subflow == Total`) | **Recovered (`h2`)** | Exact row-equality confirmed for 3 pairs + $r=0.9982$ packet-size relation. |
| **CIC-04 (T1)** | DoS fixed packet sizes & destination ports | **Applicable** (4 DoS classes on Port `80`) | **Partially Recovered (`h4`)** | Recovered `Destination Port` shortcut (`0.9446`) & `Average Packet Size` (`0.9079`), **failed to report Port `80` value** and **missed `Init_Win_bytes_forward`/`backward`** (`5–15` unique values per DoS class) due to `40/78` truncation. |
| **CIC-05 (T1)** | Heartbleed uniform payload / Port `444` | **Applicable** (`n=11`, Port `444: 11`) | **Partially / Distorted (`h4, h5`)** | Missed explicit Port `444` identity and `Total Length of Fwd Packets` distribution (`{13712: 4, 12264: 3, ...}`); **invented false `dominant_ratio=1.0, entropy=0.0` tension (`h5`)** via 20-quantile binning bug. |
| **CIC-06 (T2)** | SSH / uniform window & traffic regularity | *Partially applicable (TCP window/flag low diversity on DoS, no SSH class)* | **Missed** | No SSH class on Wednesday; TCP `Init_Win_bytes_forward`/`backward` & `PSH Flag Count` low diversity excluded from `overview_summary_min`. |
| **CIC-07 (T3)** | Fixed temporal attack schedule | **Unobservable in processed CSV** | **Unobservable** | Processed CSV omits flow timestamps, making temporal bursts invisible to tabular tools. |
| **CIC-08 (T2)** | Limited traffic diversity / constant bulk-flag columns | **Applicable** (`10` zero-variance bulk/flag cols) | **Recovered (`h3`)** | `8` of `10` verified single-valued; `2` left unverified (`Bwd Avg Bulk Rate`, `Bwd Avg Bytes/Bulk`). |
| **CIC-09 (T3)** | Extraction/truncation/timeout artefacts | *Weakly observable* | **Not directly recovered** | Flow-level extraction artefacts require PCAP context absent from CSVs. |
| **UNSW-01 (T1)** | TTL (`sttl`, `dttl`, `ct_state_ttl`) & protocol dominance shortcuts | **Applicable** (`sttl` depth-2 DT accuracy = `0.9206`; `ct_state_ttl` = `0.9068`) | **Recovered for TTL (`h4, h5`); Missed `proto`/`service`** | Strongly recovered `sttl` (`0.8772` balanced acc), `dttl`, `ct_state_ttl` (`0.8485`), `Wasserstein` drift (`sttl=1.486`). Failed to surface actual TTL values (`normal sttl=31: 39,455` vs `attack sttl=254: 103,513`) or `proto`/`service` encoding (`excluded >22`, no codebook). |
| **UNSW-02 (T1)** | Class / binary imbalance | **Partially Applicable** (`68.06%` attack vs `31.94%` normal; severe imbalance only in `attack_cat`: `Worms=130`, `Shellcode=1,133`) | **Partially Recovered (`h1, h4`)** | Binary `0.6806` share cited as evaluation context, but `DatasetConfig` **dropped `attack_cat`**, hiding the true `431:1` `Normal:Worms` (`56,000` vs `130`) multi-class imbalance. |
| **UNSW-03 (T3)** | `Shellcode` / `Exploits` feature-space class overlap | *Blocked by `attack_cat` drop* | **Missed** | Impossible to detect class-specific overlap when `attack_cat` is stripped at ingestion. |
| **UNSW-04 (T2)** | Synthetic IXIA patterns / constant & low-cardinality structure | **Applicable** | **Recovered (`h3`, `h2`)** | Identified `10` low-cardinality indicators/state/depth features and `is_ftp_login == ct_ftp_cmd`, `dwin ~ swin` (`0.995` equal). |
| **UNSW-05 (T2)** | Reconnaissance/Generic service/protocol shortcuts (`Generic -> UDP/DNS`) | **Applicable** (`39,116 / 40,000 Generic` rows have `service=dns`, `39,229` `proto=udp`) | **Missed** | Blocked jointly by `attack_cat` drop, rank-encoding without codebook, and `22/42` feature truncation. |
| **UNSW-06 (T2)** | Duplicate/repeated flow representations | **Applicable** (`74,072` duplicate rows post-drop = `42.24%`) | **Recovered (`h1`)** | Exact duplicate count (`74,072`) & class counts (`69,962` / `4,110`) recovered; missing group sizes & `0`-raw-dup contrast pre/post `id` drop. |
| **UNSW-07 (T3)** | `Shellcode` DNS / protocol-specific artefacts | *Blocked by `attack_cat` drop* | **Missed** | Requires both `attack_cat` and decoded `service`/`proto` labels. |

### 6.2 Assessment Against `literature_matching_audit.md` & Novel / Spurious Findings
The internal critique in [evaluation/audit/literature_matching_audit.md](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/evaluation/audit/literature_matching_audit.md) highlights a critical conceptual risk: equating a statistical phenomenon (e.g., high variation or port concentration) directly with a literature design smell skips a needed semantic abstraction layer and inflates recovery claims (even noting `9` strong, `4` partial, and `6` weak literature mappings). Runs 124 and 125 empirically validate that warning:
- **Spurious Self-Inflicted Finding (`Run 124 h5`):** Global 20-quantile discretization produced an apparent contradiction inside `Heartbleed` packet sizes (`nunique=11` vs `entropy=0.0`), misdirecting two full rounds of worker calls away from uninvestigated features like `Init_Win_bytes_forward`.
- **Nuance & Epistemic Rigour (`final_batch_report`):** Encouragingly, the `final_batch_report` component did **not** overclaim dataset-construction causes; it explicitly separated `ct_state_ttl` unique-value equality (`5 == 5`) from frequency skewness, refused to treat constant bulk columns as confirmed predictive shortcuts (`0.5` balanced accuracy), and resisted diagnosing leakage without cross-partition verification.

---

## 7. Efficiency, Cost, and Budget Usage (Phase 6)

### 7.1 Resource & Latency Profile
- **Run 124:** `227` API calls, `1,066,686` total tokens (`0` cached tokens), `31.36 min` wall-clock end-to-end.
- **Run 125:** `212` API calls, `991,127` total tokens (`0` cached tokens), `15.08 min` wall-clock end-to-end.
- *(Instrumentation gap: `runtime_metrics.json` aggregates OpenAI token counts only at the batch level via `_UsageCollector`; per-component token counts are not persisted individually, though prompt/response character counts are recorded per component run.)*

### 7.2 Quantified Waste Sources

| Inefficiency Category | Run 124 Measurement | Run 125 Measurement | Root Cause |
|---|---|---|---|
| **Redundant Canonical Tool Calls** | `95 / 182` (`52.2%`) repeated canonical `(tool, feature, related)` calls | `91 / 174` (`52.3%`) repeated canonical calls (`incl. 4 intra-step duplicates in R2`) | Cross-task/cross-round re-dispatch + `context_ref` in intra-step uniqueness key ([worker/validator.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/worker/validator.py#L367-L372)) |
| **Forced Worker Reasoning Choreography** | `184` LLM calls (`81.1%` of all API calls; `3.05M` prompt chars; `~92` calls in reasoning-only steps `1,2,4,6` + idle windows) | `169` LLM calls (`79.7%` of all API calls; `2.75M` prompt chars; `~84` non-tool/idle step calls) | Hardcoded 8-step prompt schedule forcing 4 `continue` calls even on 1-tool tasks (`h1-task-1`) |
| **Verbatim LLM Copy (`inter_hypothesis_aggregation`)** | `103.56 s`, `70,167` prompt + `60,765` resp chars (`0` diffs) | `102.31 s`, `66,581` prompt + `57,073` resp chars (`0` diffs) | LLM tasked with copying `source_hypothesis_records` character-for-character verbatim |
| **Disabled Tool Admittance** | `0` | `5` wasted action calls (`h4_task_3` R3) returning empty `skipped=True` | `Router` admits `neighborhood_consistency_verification` regardless of env disable flag |
| **Non-Closing State Updates** | `9` LLM calls (`149.84 s`), `0 / 6` hypotheses resolved | `9` LLM calls (`167.65 s`), `0 / 5` hypotheses resolved | Append-only `state_manager` prevents termination before `max_rounds=3` |

Even without modifying analytical scope, eliminating `inter_hypothesis_aggregation` verbatim LLM copies (`~103 s/run`), collapsing the worker's empty `continue` turns (`~50%` of `169–184` worker calls), and caching/blocking duplicate canonical tool calls (`52%` of tool executions) would reclaim the overwhelming majority of both API cost and wall-clock latency.

---

## 8. Global System Assessment (Phase 7.1)

| Evaluation Dimension | Observed Rating | Evidence-Based Assessment Across Runs 124 & 125 |
|---|---|---|
| **1. Discovery Capability** | **Moderate** | Successfully catches high-signal univariate shortcuts (`Destination Port`, `sttl`, `ct_state_ttl`), exact duplicate rows, and collinear pairs among top-ranked features. Systematically blind to ~50% of columns (`Init_Win_bytes_*`, `proto`, `service`) and multi-class `attack_cat` patterns due to `overview_summary_min` truncation and `DatasetConfig` drops. |
| **2. Investigation Quality** | **Weak-to-Moderate** | Forms sensible initial hypotheses (`h1..h6`, `h1..h5`), but fails to close **any** gap (`0/11` resolved). Planner issues instructions beyond tool capabilities while Workers loop through identical descriptive checks (`52%` redundancy). |
| **3. Evidence Quality** | **Moderate (Asymmetric)** | Deterministic tools (barring `distribution_metrics` binning & disabled NCA) produce accurate local metrics, and `aggregation` validates `call_id` provenance strictly. However, downstream compression strips sample denominators (`n=11`, `BENIGN=440,031`) and exact dominant values (`Port 80/444`, `sttl=31/254`), weakening explanations. |
| **4. Specificity** | **Moderate** | Accurately names implicated features (`Destination Port`, `sttl`, `ct_state_ttl`, exact feature pairs) and exact duplicate totals, yet repeatedly omits class-conditional rates, specific dominant category values, and duplicate-group distributions. |
| **5. Reliability** | **Mixed** | Structural JSON validation and repair (`0` retries Run 124; `1` recovered retry Run 125) are rock-solid. Config/contract consistency is weak: prompt compliance header contradicts output format, `partition_context` misfires, `recent_updates` reads empty keys, and a disabled tool executes with `status="ok"`. |
| **6. Efficiency** | **Poor** | ~80% of API calls occur inside an 8-step fixed worker loop; >52% of tool calls duplicate prior calls; `inter_hypothesis_aggregation` wastes >100 s copying JSON verbatim; `state_manager` never exits early before `max_rounds=3`. |
| **7. Scientific Validity** | **Moderate (Strong Caution, Incomplete Diagnosis)** | Reports maintain exemplary epistemic restraint (separating observed associations from causal leakage/generalization). However, ATLAS lacked the tooling and self-diagnostic checks to distinguish an internal 20-quantile binning bug (`Run 124 h5`) from a genuine dataset flaw, and overstates uncertainty where raw tool `support` already contained answers. |

### Causal Attribution Caveat
Because Runs 124 and 125 are two observational full-pipeline executions on distinct datasets under `gpt-6-luna`, this audit **directly proves** deterministic defects in source code (truncation caps, 20-quantile binning, `context_ref` deduplication bypass, verbatim-copy prompt, missing key reads, disabled-tool routing), **directly observes** component-level behaviours in logs (`0/11` closed hypotheses, `52.2%/52.3%` tool duplication), and **infers** causal downstream impact where controlled ablations have not yet been executed (e.g., exactly how many additional Tier 1/2 smells would be discovered if `overview_summary_min` exposed all 78/42 features, or how quickly hypotheses would resolve with a stateful closure critic + duplicate-group tool).

---

## 9. Component Contribution Assessment (Phase 7.2)

| Component | Net Value Verdict | Role in Achieving or Limiting Research Objectives |
|---|---|---|
| **Deterministic Tool Suite & Substrate Profiling (`src/explore`, `tools/*`)** | **Highest Value (Core Engine)** | Generates every empirical metric, CV stump score, duplicate count, and collinearity ratio. Limited by `40/78` & `22/42` feature truncation, 20-quantile global binning, and missing duplicate-group / value-frequency tools. |
| **Semantic Extraction** | **Valuable** | Effectively organizes unstructured numeric anomalies into coherent structural regions (`5` and `4` regions) and surfaces contradictions/tensions cleanly with zero schema retries. |
| **Hypothesis Ranking** | **Valuable** | Successfully balances exploration across all `5–6` hypotheses while maintaining focus on top-risk hypotheses (`h4`) over 3 rounds. |
| **Critic** | **Moderately Valuable (Under-utilized)** | Correctly diagnoses unresolved gap stalls, descriptive tool fixation (`feature_relation`, `distribution_analysis`, `ct_state_ttl`), and unused tools; impact constrained when Planner/Router lack tools to act on its advice (Run 124) or route into disabled tools (Run 125 R3). |
| **Final Batch Report** | **Valuable Output / Flawed Plumbing** | Synthesizes disciplined, researcher-oriented prose respecting uncertainty bounds; handicapped by `No major updates recorded` / `generic_network_traffic` bugs, contradictory JSON/Markdown compliance header, and stripped tool denominators. |
| **Aggregation & Validation Repair** | **Partially Helpful / Heavy** | Enforces strict `call_id` grounding (`0` hallucinated refs survive); however, strips numeric richness into narrative strings at `~150 s/run`. |
| **Investigation Analysis** | **Mixed** | Good initial hypothesis decomposition (`R0`); post-round `R2/R3` calls add marginal value when no hypotheses close or split. |
| **Planner & Router** | **Noisy / Suboptimal** | Planner frequently demands counterfactual/subset/group analyses that don't exist in the 10-tool registry; Router binds overly narrow/overlapping refs, misses cross-task deduplication, and admits disabled tools. |
| **Worker (`8`-step wrapper)** | **High Cost / Low Incremental Reasoning Value** | Necessary to bind features to tools, but the forced 8-step choreography (`4` prose-only `continue` calls) and `context_ref`-keyed duplicate bypass create ~80% of API calls and >52% redundant tool work. |
| **State Manager** | **Counterproductive (Closure Bottleneck)** | Append-only preservation rules guarantee `0/11` hypotheses resolve (`status="unresolved"` across every hypothesis) and contradictions pile up mechanically. |
| **Inter-Hypothesis Aggregation** | **Pure Redundant Overhead** | Verified `0` semantic diffs across all `6/6` executions (`>100 s/run`, `~130k` chars/run) while providing none of the cross-hypothesis synthesis described in the thesis. |
| **Final Batch Auditor & `partition_context`** | **Broken / Dead** | `final_batch_auditor` is unimplemented dead code; `partition_context` defaults both real datasets to reliable-label-free fallback warnings. |

---

## 10. Prioritised Recommendations (Phase 7.3 & 8.10)

### Priority 1 — Critical Structural & Correctness Fixes
1. **Fix `src/explore.py::distribution_metrics` Per-Class Binning Alignment:** Compute per-class concentration (`dominant_ratio`, `entropy`) on raw categorical/discrete values or per-class adaptive bins aligned with `analyze_feature_by_class`, and replace raw SciPy JS *distance* saturation ($\sqrt{\ln 2}$) with bounded overlap/support counts or Wasserstein/KS comparisons so small classes like `Heartbleed` (`n=11`) no longer generate false zero-entropy contradictions (`Run 124 h5`).
2. **Eliminate the Ingestion Feature Truncation Bottleneck (`overview_summary_min`):** Expose compact summary rows (cardinality, max class imbalance/variance ratio, stump score, top correlation) for **all** non-constant numeric/encoded features rather than truncating at `40/78` or `22/42` and cutting `top_features` at `8`—ensuring `Init_Win_bytes_forward`/`backward` (CICIDS2017) and `proto`/`service` (UNSW-NB15) enter hypothesis formation.
3. **Preserve Categorical Codebooks & `attack_cat` Stratification (`DatasetConfig` / `DatasetLoader`):** Persist integer-to-string decoding maps (e.g., `service=dns`, `proto=udp`) inside evidence summaries so findings name actual categories instead of opaque codes, and optionally allow auxiliary `attack_cat` class-conditioned inspection on UNSW-NB15 (`UNSW-02`, `UNSW-03`, `UNSW-05`, `UNSW-07`).
4. **Filter Disabled Tools Out of Router Action Menus:** Synchronize `tools/registry.py` runtime feature flags (such as `PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS`) with Router `allowed_actions` so workers never burn step budget calling disabled tools returning empty `skipped=True` payloads.
5. **Repair `final_batch_report` Prompt & Context Bugs:** Remove the contradictory JSON `CRITICAL OUTPUT COMPLIANCE REQUIREMENT` header from Markdown report prompts ([prompt_builder.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/final_batch_report/prompt_builder.py)), pass `dataset_config` into `build_partition_context`, fix field lookups (`.get("description")` vs actual state revision/contradiction schema keys) in [input_resolver.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/final_batch_report/input_resolver.py), and restore phenomenon mappings for `Wednesday-workingHours.pcap_ISCX.csv` and `UNSW_NB15`.

### Priority 2 — High-Impact Efficiency & Deduplication Improvements
1. **Remove or Replace `inter_hypothesis_aggregation` LLM Pass:** Until genuine cross-hypothesis synthesis is implemented and validated, replace the verbatim-copy LLM pass with deterministic Python record forwarding—immediately saving `~102–104 s` and `~124k–131k` characters per 3-round run with zero functional loss.
2. **Replace Hardcoded 8-Step Worker Loop with Dynamic Termination + Action Caching:** Remove mandatory reasoning-only `continue` steps (`1, 2, 4, 6`) so simple tasks finish in 2 calls (`action -> finish`), and deduplicate canonical tool invocations `(tool_name, feature_name, related_feature_name)` globally across steps, `context_ref` values, and tasks within a batch ([worker/validator.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/worker/validator.py), [execution_adapter.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/worker/execution_adapter.py)) to eliminate the observed `52.2%–52.3%` tool redundancy.

### Priority 3 — Medium-Impact Analytical & State-Management Improvements
1. **Add Missing Forensic Tools Requested by Planner:** Implement (a) **Duplicate-Group & Label-Conflict Analysis** (group sizes, within-group label purity, per-class duplication rates with denominators), (b) **Top-Value / Frequency Breakdown** (reporting exact dominant values like `Port 80`, `Port 444`, `sttl=31 vs 254`), and (c) **Conditional / Residual Feature Evaluation** (e.g., multi-feature stump/tree drop-column importance for `ct_state_ttl` given `sttl, dttl, state`).
2. **Enable Genuine Gap Closure in `State Manager`:** Distinguish *empirical resolution* (e.g., confirmed identical features or verified class counts closing an open gap) from *permanent dataset limitation* (`uncertain_unobservable` when timestamps/PCAPs don't exist), allowing hypotheses to transition cleanly to `supported`, `refuted`, or `closed_partial` instead of looping all hypotheses to `max_rounds_reached`.
3. **Preserve Numeric Evidence Tables End-to-End:** Pass a compact read-only structured metrics digest (feature supports `per_class`, dominant values, raw vs dedup CV scores) alongside narrative findings into `final_batch_report` so final reports never claim sample counts or dominant values are "unavailable" when tools already measured them.

### Priority 4 — Documentation, Instrumentation, and Hygiene Refinements
1. **Reconcile Thesis & Repository Documentation:** Retire or archive [docs/architecture/Current_architecture.md](file:///C:/Users/Uni/Desktop/TFG/docs/architecture/Current_architecture.md), update [README.md](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/README.md) to reflect the actual `10` tools (removing nonexistent `gini_analysis`/`ks_analysis`), align `MAX_STEPS` (`config.py` `10` vs orchestrator `8`) and `PHASE3A_ENABLE_CRITIC` defaults, and either implement or remove dead `final_batch_auditor` placeholders in [orchestrator.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/phase3_runtime/orchestrator.py) and `batch_ledger.json`.
2. **Per-Component Token Accounting:** Extend `_UsageCollector` in [orchestrator.py](file:///C:/Users/Uni/Desktop/TFG/nids-smell-audit/Phase3/phase3_runtime/orchestrator.py) to attribute exact OpenAI input/output/cached token counts inside each component's `runtime_metrics.json`.
3. **Controlled Ablation Benchmarks:** Run targeted ablations (with vs. without full-feature `overview_summary_min`, with vs. without `Critic`, with vs. without gap closure and `duplication_group` tooling) to move component attribution from observational diagnosis to causal proof.
