# ATLAS — Evaluation Plan (SIGMETRICS / POMACS)

- **Version:** 2.0 (Revised for SIGMETRICS 2027 *Measurement & Applied Modeling*)
- **Last updated:** 2026-12-18
- **Purpose:** Define a focused, reproducible, and reviewer-defensible evaluation protocol for ATLAS as an automated, hypothesis-driven methodology for auditing structural design flaws in tabular NIDS benchmark datasets.
- **Companion rubric:** [SIGMETRICS_ATLAS_Rubrica_y_Guia.md](./SIGMETRICS_ATLAS_Rubrica_y_Guia.md)

---

## 1. Evaluation Objectives, Framing, and Scope

### 1.1 SIGMETRICS Framing and Central Claim

For ACM SIGMETRICS / POMACS (*Measurement & Applied Modeling* track), ATLAS is **not** positioned as a cybersecurity dataset survey or as an "LLM multi-agent application." It is positioned as a **measurement and benchmark-auditing methodology**: NIDS datasets are experimental infrastructure used to measure and compare detection systems, and structural flaws distort what a benchmark actually measures.

The central claim to evaluate is:

> **ATLAS** implements a systematic, hypothesis-driven methodology for auditing tabular NIDS benchmark datasets that combines deterministic statistical analysis with iterative agent-guided investigation. It recovers literature-documented, in-scope structural flaws with traceable evidence, provides measurable advantages over fixed heuristics, non-adaptive tool pipelines, and simpler agent architectures, and characterizes the resulting trade-offs among audit quality, reproducibility, latency, and monetary cost.

The evaluation focuses on **recovery, finding validity, architectural contribution, and systems trade-offs**. It does **not** re-establish from scratch the downstream classifier consequences already demonstrated in prior literature (deferred to optional E7).

### 1.2 Evaluation Blocks

The evaluation comprises **five core blocks**, **one complementary control**, and **two optional extensions**:

1. **E1 — Literature-based finding recovery & independent validation (Critical):** Recovery against a pre-frozen, externally sourced reference catalogue (presented as a reusable mini-benchmark), paired with independent 6-dimension finding validation (E1b).
2. **E2 — Architectural ablation study (Critical):** Controlled ablations isolating the cognitive layer (A1: direct ReAct), investigation layer (A2: sequential), critic layer (A3: no critic), and iterative depth (A4: 1 round vs. 3 rounds).
3. **E3 — External and deterministic baselines (Critical):** Comparison against (E3a) reproduced statistical/heuristic methods from Flood et al. (EuroS&P 2024) and (E3b) a **fixed deterministic pipeline** executing ATLAS's own tools without an LLM loop.
4. **E4 — Model comparison (High):** Fixed ATLAS harness evaluated across **3 representative models** (economical primary, frontier from a different family, open-weight) to characterize quality–cost–runtime trade-offs.
5. **E5 — Efficiency, behavioural, and systems analysis (High, cross-cutting):** Operational metrics, multi-level run-to-run consistency, parallel speedup, round-count marginal returns, and dataset-size scaling logged across E1–E4.
6. **E6 — Semantic / memory sensitivity control (Complementary):** Anonymized `L0` vs. standard `L1` representation on a heavily memorized anchor partition.
7. **E1c — Controlled synthetic perturbations (Optional / lightweight):** Injected-smell variant (`D06b`) of the clean synthetic control (`D06`) to test unmemorized ground-truth sensitivity.
8. **E7 — Downstream ML impact (Optional / out of core scope):** Deferred unless novel undocumented findings or new datasets justify it.

### 1.3 What the Evaluation Must Demonstrate

- **Recovery capability:** ATLAS recovers externally documented, observable findings across both development and unseen external NIDS datasets, while distinguishing raw vs. repaired datasets and maintaining low false positives on a clean control.
- **Evidence quality & validity:** Findings are factually correct, specific, and backed by inspectable, reproducible evidence — verified independently rather than solely by self-grading or superficial textual similarity.
- **Architectural contribution:** The cognitive layer, parallel worker execution, critic, and multi-round iteration measurably improve quality, reliability, or efficiency over simpler alternatives under controlled budgets.
- **Comparative value:** Adaptive hypothesis-driven investigation adds clear value over both fixed external heuristics (Flood et al.) and a fixed deterministic execution of ATLAS's own statistical tools.
- **Systems & model trade-offs:** Quality, consistency, runtime, and cost are characterized across models, architectures, and dataset scales.
- **Scope honesty:** Non-observable findings, literature incompleteness, and stochasticity are explicitly bounded.

### 1.4 Scope Boundaries and Input Compatibility

ATLAS audits **tabular flow-feature CSV datasets** (including but not limited to CICFlowMeter exports; e.g., Argus/Bro, Zeek, NetFlow, and synthetic tabular exports), subject to a documented schema mapping. It does **not** directly inspect raw PCAP payloads, packet-level traces, or external testbed logs.

Consequently:
- Any schema adaptation, column rename, timestamp handling, type coercion, or label-column mapping required for a non-CICFlowMeter dataset must be recorded in the experimental manifest. Do **not** describe an external run as "unmodified" if it required manual schema adjustments.
- A literature finding requiring PCAP inspection, payload semantics, packet ordering, or unavailable external ground truth is outside the observable scope.
- Findings must be classified by observability **before** running ATLAS; non-observable findings are reported transparently and excluded from the recoverable denominator.
- The evaluation must never claim that ATLAS proves a dataset is completely invalid, validates ground-truth correctness, or turns a statistical anomaly into a proven causal defect. Always distinguish **observable signal**, **explanatory hypothesis**, **supporting evidence**, and **validated conclusion**.

---

## 2. E1 — Literature-Based Finding Recovery and Independent Validation

**Priority:** Critical (central evaluation block).

### 2.1 Research Questions

- **RQ1a (Recovery):** To what extent can ATLAS automatically recover externally documented, observable structural flaws in NIDS benchmark datasets across development and unseen external datasets?
- **RQ1b (Finding validity):** How factually correct, specific, and evidence-supported are ATLAS's findings (including unmatched findings) under independent review?

### 2.2 Reference Catalogue (Reusable Mini-Benchmark)

Construct and freeze an independent reference catalogue of externally documented findings **before** inspecting any ATLAS evaluation outputs. The catalogue should be packaged and released as a **reusable mini-benchmark** for future NIDS auditing work.

- **Working target size:**
  - **Winter 2027 core (6 datasets, `D01–D06`):** ~30–40 verified, distinct findings (after deduplication and source verification).
  - **Extended 12-dataset cycle (Appendix A):** ~66–80 findings.
- **Strict independence rule (no circularity):** Every entry in the reference catalogue **must** originate from an **external, published source** (peer-reviewed paper, thesis/report independent of ATLAS, or official dataset paper). Findings originally noticed only by a prior ATLAS run (`"Auditoría ATLAS"`) **must not** be placed in the reference catalogue unless matched to an independent external publication; otherwise they are tracked post-hoc as candidate novel/unmatched findings.
- **Specificity rule:** Preserve the exact level of specificity of the original publication. Do not silently upgrade a broad observation into a precise claim the source did not make.

Required fields per catalogue entry:

| Field | Description |
|---|---|
| `finding_id` | Stable unique identifier (e.g., `CAT-D01-001`) |
| `source` | Authoritative external publication (verified citation + DOI/URL) |
| `dataset` | Dataset identifier and exact partition |
| `dataset_role` | `dev` (used in thesis/development), `external` (unseen), or `control` |
| `smell_family` | Relevant design-smell category (e.g., Flood et al. taxonomy) |
| `description` | Concise description of the documented issue |
| `evidence_in_source` | Evidence or reasoning reported by the original authors |
| `affected_features` | Relevant features, if specified |
| `affected_classes` | Relevant labels or traffic classes, if specified |
| `affected_subset` | Relevant flows, time period, protocol, or subset, if specified |
| `observability_tier` | `Tier 1`, `Tier 2`, or `Tier 3` (assigned pre-run) |
| `reasoning_type` | `S0` (statistical/hygiene), `S1` (multi-class/subgroup), or `S2` (semantic/domain/synthesis) — assigned pre-run |
| `expected_evidence` | What tabular evidence constitutes a convincing recovery |
| `verification_status` | `verified` (citation + metric checked) or `pending_verification` |
| `notes` | Scope limitations, ambiguity, or interpretation notes |

### 2.3 Observability Classification (Pre-Run)

Classify each catalogue entry before executing ATLAS:

- **Tier 1 — Directly observable:** Assessable directly from available CSV features, labels, or metadata using measurable tabular evidence.
- **Tier 2 — Indirectly observable / requires interpretation:** The CSV contains secondary or partial evidence, but establishing the documented issue requires semantic interpretation or combining multiple observations (and may not reconstruct root cause).
- **Tier 3 — Not observable (out of scope):** Requires unavailable information (e.g., PCAP payloads, packet-level capture/order, external ground truth, or train/test leakage outside the supplied file).

**Scoring rule:** Report Tier 1 and Tier 2 separately. Report Tier 3 transparently (including whether ATLAS properly refrains from hallucinating them without PCAPs), and **exclude Tier 3** from the recoverable denominator. If a finding is only partially observable, document the observable component rather than scoring the full finding as Tier 1.

#### Reasoning-Complexity Classification (Pre-Run — Core Hypothesis Axis)

Orthogonal to observability (what data is available), classify every evaluable (`Tier 1`/`Tier 2`) catalogue entry by the **kind of reasoning required to detect and correctly interpret it**:

- **`S0` — Statistical / Hygiene:** Detectable directly by a fixed, global, thresholded rule on tabular data (e.g., `NaN`/`Inf`, duplicate headers, exact duplicates, constant columns, global class imbalance, strong binary univariate shortcuts). *Expected baseline outcome:* `E3b` (fixed script) should recover most `S0` items at \$0 and lower latency than ATLAS.
- **`S1` — Multi-class / Subgroup:** Requires conditioning on a specific attack class, stratum, or feature interaction rather than a global binary Benign-vs-Attack summary (e.g., `Generic` ≈ 98% `dns`/`udp`, `Heartbleed` locked to port 444, DoS backward packet-size collapse, `Exploits`/`Fuzzers` overlap with `Normal`). *Expected baseline outcome:* `E3a` (per-class heuristics) catches selected signals; `E3b` misses or blurs them; ATLAS should close the gap via targeted follow-up and stratification.
- **`S2` — Semantic / Domain / Synthesis:** Requires understanding what a feature *represents*, distinguishing a real artifact from legitimate protocol behavior, or consolidating multiple correlated signals into one coherent root-cause finding (e.g., `seq` as an internal Argus counter, `dns_query`/IPs as identifier leakage, protocol sparsity vs. *traffic collapse*, grouping `sttl`/`dttl`/`ct_state_ttl`/`proto` into one TTL/testbed shortcut). *Expected baseline outcome:* both `E3a` and `E3b` systematically miss or misclassify `S2` items; this is the **primary axis where ATLAS's semantic/cognitive layer must demonstrate empirical value**.

### 2.4 Experimental Coverage (Winter 2027 Core)

To maximize scientific rigor per run (covering recovery, differential sensitivity, unseen generalization, schema diversity, and false-positive rate), the core evaluation uses **6 surgical datasets (`D01–D06`)** plus an optional injected-smell perturbation (`D06b`). Full details and candidate findings are specified in **Section 14**; deferred datasets (`D07–D12`) are preserved in **Appendix A**.

- **Development datasets (`dev`):** `D01` (`UNSW-NB15`, Argus/Bro), `D02` (`CICIDS2017` Wednesday raw, CICFlowMeter).
- **Differential pair (repaired counterpart to `D02`):** `D03` (`Improved CICIDS2017` or `LYCOS-IDS2017`, Wednesday reconstruction).
- **Unseen external datasets (`external`):** `D04` (`BoT-IoT`, Argus), `D05` (`ToN-IoT`, Zeek/Bro + text fields). *(If `D04` or `D05` cannot be obtained or mapped cleanly, `CSE-CIC-IDS2018` or `NF-BoT-IoT-v2` from Appendix A may be substituted before freezing the manifest.)*
- **Strict negative control (`control`):** `D06` (`Clean-Synth-NIDS`, 0 injected smells).
- **Repeated anchor partitions (3 seeds each):** `D01` (dev), `D02` (dev), and `D04` (unseen external) — yielding **6 initial runs + 6 extra anchor runs = 12 L1 executions**.

Do **not** treat the 12 executions as 12 independent datasets; always analyze and report results by dataset role (`dev` vs. `external` vs. `control`) and partition level.

### 2.5 E1a — Matching Protocol (ATLAS Outputs → Literature Catalogue)

A permissive matching procedure would inflate apparent recovery. Maintain a **full, standardized, auditable reasoning trace** for every matching decision (essential both for writing and for defending against reviewer critiques).

1. **Step 1 — Normalise ATLAS outputs:** Extract every finding from `audit_findings.json` into a uniform record (description, dataset/subset, claimed smell, features/classes, supporting evidence and tool outputs, confidence/severity, run/partition ID). Do **not** add information ATLAS did not produce.
2. **Step 2 — Generate candidate matches:** Shortlist catalogue entries on the same dataset using issue similarity, affected features/labels/subset, mechanism, and evidence compatibility. Automated semantic similarity may shortlist candidates, but **never** determines a match on its own.
3. **Step 3 — Apply explicit matching criteria:** Judge by substance and evidence, not shared terminology. Upgrade to `Exact` only when ATLAS identifies the same underlying issue in the same dataset with compatible scope and sufficient evidence. Downgrade when ATLAS reports only a related pattern, omits a core part of the mechanism, or provides weak evidence.
4. **Step 4 — Independent review & adjudication:** Prepare candidate matches, evidence excerpts, and rationales in a structured table. Two independent reviewers (e.g., author + supervisor or second knowledgeable annotator) must independently review **at least a 20–30% stratified sample plus 100% of ambiguous cases, partial matches, and potential false positives**. Report inter-annotator agreement (Cohen's kappa when assumptions hold; otherwise raw agreement and Gwet's AC1) and record the adjudication resolution for every disagreement.
5. **Step 5 — Freeze and export final mapping table:**

| Field | Description |
|---|---|
| `atlas_finding_id` | ATLAS finding identifier |
| `reference_finding_id` | Matched catalogue finding ID (or `NONE`) |
| `match_category` | `Exact`, `Partial`, `Related`, `Miss`, or `Not evaluable` |
| `rationale` | Explicit explanation of the decision |
| `evidence_reference` | Exact tool output / evidence block IDs supporting the decision |
| `review_status` | `automated_proposal`, `single_reviewed`, `dual_reviewed`, or `adjudicated` |
| `reviewer_notes` | Notes on ambiguity, disagreement, or resolution |

### 2.6 Match Categories

| Category | Definition | Counts in strict recovery? |
|---|---|---|
| **Exact recovery** | Identifies the same underlying documented issue with compatible scope and sufficient supporting evidence. | **Yes** |
| **Partial recovery** | Identifies the core issue but misses relevant scope, details, or part of the documented mechanism. | **No** (reported separately in `Exact + Partial`) |
| **Related observation** | Identifies a related phenomenon but does not establish equivalence to the reference finding. | **No** |
| **Miss** | Observable (`Tier 1` or `Tier 2`) and in scope, but not recovered by ATLAS. | **No** |
| **Not evaluable** | Outside available inputs or experimental setup (`Tier 3`). | **Excluded from denominator** |

### 2.7 E1b — Independent Finding Validation (Quality & Precision)

Because the literature catalogue is incomplete, literature matching alone cannot measure precision. Every ATLAS finding (all findings on the 3 anchor runs + `D06`, plus a stratified sample across remaining runs) must also be evaluated independently using a **pre-frozen annotation guide** on **6 dimensions** (1–3 or binary ordinal scale, defined before inspecting outputs):

1. **Factual correctness:** Is the quantitative observation accurate and reproducible from the CSV?
2. **Specificity:** Are dataset, class, feature, and subset correctly identified?
3. **Evidence sufficiency:** Do the cited tool outputs actually support the claim?
4. **Interpretation validity:** Does the conclusion avoid jumping from correlation to unproven causality?
5. **Design relevance:** Is the observation genuinely relevant to benchmark quality/use?
6. **Actionability:** Can a researcher verify or act on the finding directly from the report?

Assign every finding (especially unmatched findings) to one of **6 mutually exclusive validity classes**:
1. Valid and well-supported finding
2. Possible design smell requiring additional information (e.g., PCAP/logs)
3. Valid statistical observation, without demonstrating a design flaw
4. Redundant / duplicate finding
5. Weak or unsupported finding
6. Incorrect or misleading finding

> **Safeguard:** Do **not** present single-author self-grading as independent ground truth. Apply the same dual-reviewer protocol (≥20–30% stratified sample + all ambiguous cases, agreement score, adjudication log) as in E1a.

### 2.8 E1 Metrics

Report counts and denominators alongside every percentage:
- **Strict literature recovery:** `Exact / Evaluable (Tier 1 + Tier 2)` (also reported separately for `Tier 1` and `Tier 2`).
- **Broad recovery:** `(Exact + Partial) / Evaluable` (always secondary, never replacing strict recovery).
- **Stratified recovery:** Broken down by dataset role (`dev` vs. `external`), individual dataset, smell family, and **`reasoning_type` (`S0` / `S1` / `S2`)**.
- **Signal consolidation & noise ratio (vs. E3b):** Raw alert count and cross-metric redundancy rate of `E3b` compared with consolidated finding count and validated precision (`E1b`) of ATLAS.
- **Miss rate** and **Related observations** (reported separately).
- **Differential sensitivity (`D02` vs. `D03`):** Fraction of repaired `D02` artifacts that stop firing on `D03` while persistent testbed shortcuts remain detected.
- **Pure false-positive rate (`D06`):** Number of design-smell findings reported on `Clean-Synth-NIDS` (0 injected smells).
- **Validated finding precision** (from E1b): Proportion of findings rated valid & well-supported, plus **unsupported rate**, **incorrect rate**, and **redundancy rate**.
- **Tier 3 restraint:** Count of unsupported claims about PCAP-only (`Tier 3`) phenomena.

### 2.9 Repeated Executions and Variability

Use the 3 repeated runs on each anchor partition (`D01`, `D02`, `D04`) to measure audit consistency — a critical reliability concern for LLM-based auditing. Reuse and condense the thesis's multi-level consistency metrics (initial hypotheses, selected hypotheses, plans, tool usage, canonical findings; e.g., Jaccard similarity, recurrence frequency, core vs. conservative finding reproducibility).

- Always **cross-tabulate consistency with validity** (a system that repeats an incorrect finding 3/3 times has high consistency but poor quality).
- Present run-to-run variability separately from cross-dataset variation. With `n = 3` seeds, report ranges/counts/medians and avoid over-claiming statistical significance.
- For the `L0` vs. `L1` memory/semantic sensitivity control on repeated runs, see **Section 7 (E6)**.

### 2.10 E1c — Controlled Synthetic Perturbations (Optional / Lightweight)

If time permits, create `D06b` (`Synth-Injected-NIDS`), a copy of `D06` (`Clean-Synth-NIDS`) with a small set of **known, ground-truth design smells injected at controlled prevalence** (e.g., 20% exact duplicate rows, 2 zero-variance columns, 1 injected single-feature shortcut with balanced accuracy ~0.95, and severe class imbalance on 1 class).

- Provides **unmemorized ground-truth sensitivity** (cannot be recalled from LLM pretraining).
- Document exact injection scripts and prevalence; do not present synthetic perturbations as proof that real datasets share the same root cause.

---

## 3. E2 — Architectural Ablation Study

**Priority:** Critical.

### 3.1 Research Question

**RQ2 (Architecture):** To what extent do ATLAS's main architectural layers and iterative depth contribute to audit quality, reliability, and efficiency?

### 3.2 Common Experimental Controls

Keep constant across all variants and full ATLAS:
- Dataset and partition (`D01` mandatory; `D04` strongly recommended if time allows)
- Initial metadata extraction and semantic representation (`L1`)
- Underlying LLM, version, temperature, and API parameters
- Available deterministic tools and implementations
- Structured output schema (`audit_findings.json`)
- Configured investigation budget (maximum tokens/tool calls/wall-clock cap)
- Identical matching and validation protocol (E1a/E1b)

**Budget fairness:** Equalizing one resource (e.g., tool calls) may leave another (e.g., wall-clock time or tokens) unequal. Always report **both** configured budgets and actual consumed resources (tokens, tool calls, wall-clock runtime, cost).

### 3.3 A1 — Cognitive-Layer Ablation: Direct ReAct Agent

- **Isolates:** Explicit hypothesis generation, ranking, and investigation planning.
- **Variant:** Single ReAct agent receiving the same initial metadata/semantic output and the same tools, deciding directly which tools to call and when to stop, outputting findings in ATLAS's schema.
- **Note:** A1 also serves as the **single-agent LLM baseline**; do not double-count it as a separate experiment.
- **Measures:** Strict/partial recovery, validated precision, unsupported findings, evidence quality, coverage, tool calls, tokens, cost, runtime.

### 3.4 A2 — Investigation-Layer Ablation: Sequential Execution

- **Isolates:** Parallel/specialized worker dispatch vs. sequential execution.
- **Variant:** Retain the full cognitive layer and its plans, but replace parallel worker execution with a single sequential execution loop with the same tools, plans, and total investigation budget (do not handicap A2 with a smaller budget).
- **Measures:** Recovery, finding quality, plan-execution completeness, duplicate/conflicting findings, wall-clock runtime (**parallel speedup**), and total token/tool-call consumption.

### 3.5 A3 — Critic-Layer Ablation: No Critic

- **Isolates:** Critic review, refinement, and correction stage.
- **Variant:** Run full ATLAS with the critic stage disabled; keep all other stages unchanged.
- **Measures:** Unsupported findings, incorrect/incomplete interpretations, evidence-to-claim consistency, duplicate/contradictory findings, change in recovery, and extra tokens/calls/runtime attributable to the critic. Report honestly if the critic adds cost without improving quality.

### 3.6 A4 — Iterative-Depth Ablation: Single Round vs. Multi-Round

- **Isolates:** Value of iterative cross-round refinement (1 round vs. default 3 rounds).
- **Variant:** Run full ATLAS with `max_rounds = 1` (retaining the cognitive layer, parallel workers, and critic within round 1).
- **Measures:** Marginal recovery gained in rounds 2–3, improvement in evidence sufficiency and interpretation validity, cost/runtime reduction, and **cost per validated finding** (1 round vs. 3 rounds).

### 3.7 Replication and Interpretation Summary

Run each variant on the anchor partition `D01` (`UNSW-NB15`) with **3 seeds** paired against the 3 full-ATLAS `D01` runs from E1 (**12 new runs**; `2 seeds = 8 runs` is the strict fallback). Because `D01` is a development dataset, running the same ablations on `D04` (`BoT-IoT`, unseen external) is strongly recommended if time allows (+12 runs); otherwise note this explicitly in Threats to Validity.

| Variant | Architectural element tested | Primary interpretation | New runs (`D01`, 3 seeds) |
|---|---|---|---|
| **Full ATLAS** (ref) | Complete system (3 rounds) | Reference baseline (reused from E1) | 0 (reused) |
| **A1: Direct ReAct** | Explicit cognitive layer | Value of structured hypotheses, ranking & planning (also single-agent baseline) | 3 |
| **A2: Sequential** | Parallel/specialized workers | Value of worker-based parallelism & speedup | 3 |
| **A3: No critic** | Critic & correction stage | Value of review/refinement vs. cost overhead | 3 |
| **A4: Single round** | Multi-round iteration (1 vs. 3) | Marginal quality/cost of iterative rounds | 3 |

Report paired absolute and relative differences. Do not over-generalize A1 to "all multi-agent vs. single-agent systems" or A2 to "universal benefits of parallelism."

---

## 4. E3 — External and Deterministic Baselines

**Priority:** Critical.

### 4.1 Research Question and Hypothesis-Driven Baseline Design

**RQ3 (Comparative value):** Where do fixed external heuristics (`E3a`) and a fixed deterministic tool script (`E3b`) already suffice, and where does ATLAS's adaptive, semantic, hypothesis-driven investigation empirically close their blind spots?

Good baselines are chosen **knowing their theoretical strengths and blind spots in advance**; the evaluation then tests empirically whether those expectations hold:

| Baseline | What it represents | Expected strength | Expected limitation (tested empirically) |
|---|---|---|---|
| **E3a: Flood et al. (EuroS&P 2024)** | Published NIDS auditing SOTA (per-class heuristics) | Per-attack-class tests (`CosineTest`, `PortTest`, `NearestNeighboursTest`, `SingleFeatureEfficacyTest`) that `E3b` lacks — partially covers **`S1`** | Drops duplicates on load; no `NaN`/`Inf`/header/constant/redundancy checks; raw scores with no built-in cutoffs; zero semantic/synthesis layer (**`S2`**) |
| **E3b: Fixed deterministic pipeline** | Same 13 ATLAS tools + raw hygiene at \$0 (0 LLM calls) | Fast, deterministic, cheap; expected to match/rival ATLAS on **`S0`** | Alert fatigue / cross-metric redundancy; binary-only blind spot on many **`S1`** items; no semantic interpretation, contextual filtering, or root-cause synthesis (**`S2`**) |

> **Core empirical prediction:** If our framing is valid, `E3b ≈ ATLAS` on `S0`, `E3a`/`ATLAS` pull ahead on distinct parts of `S1`, and **ATLAS clearly leads both `E3a` and `E3b` on `S2` and on signal-to-noise (consolidated, valid findings vs. raw alert volume)**. If ATLAS fails to beat `E3b` on `S1`/`S2` or produces similar noise, that negative result must be reported honestly.

### 4.2 E3a — External Baseline: Flood et al. (EuroS&P 2024)

Reproduce the applicable CSV-based heuristics and metrics from Flood et al. (e.g., `HDFC` feature dependence, `PDDC` data diversity, traffic collapse/repetition, and heuristic labelling signals where applicable) on the **common evaluable scope**.

- **Dataset overlap:** Explicitly verify and document which of the 6 core datasets overlap with Flood et al.'s 7 audited datasets (expected overlap includes `UNSW-NB15`, `CICIDS2017`, `BoT-IoT`, and `ToN-IoT`; `D06` can also be scored if formulas apply cleanly).
- **Fallback:** If specific Flood et al. heuristics cannot be reproduced due to missing PCAPs, undocumented thresholds, or incompatible schemas, document the exact deviation/omission and label any modified metric as an **adaptation** rather than an exact reproduction.
- **Reproduction log:** Record source section/table/algorithm, required inputs, dataset coverage, implementation details, deviations, and raw output paths.

### 4.3 E3b — Fixed Deterministic Tool Pipeline (Rubric Baseline C)

To directly answer *"Why not just run your own statistical tools as a script without an LLM?"*, implement a **fixed, non-adaptive pipeline** that runs ATLAS's own deterministic tools across the target dataset using pre-registered, fixed thresholds (e.g., exact duplicate rate, `NaN`/`Inf` counts, zero-variance columns, pairwise correlation/collinearity, extreme class imbalance, univariate feature-label separation/dominance) and dumps structured alerts.

- Uses the **exact same dataset partitions, columns, and deterministic tool code** as ATLAS, with **zero LLM calls** and **zero adaptive hypothesis generation, routing, or critic feedback**.
- Evaluates the exact same findings under E1a/E1b.
- Highlights where ATLAS beats a fixed script (e.g., connecting multiple signals into a coherent hypothesis, avoiding noisy raw-threshold floods, targeted follow-up on specific subsets/classes, contextualized interpretation) **and** where a fixed script matches ATLAS at negligible cost/latency.

### 4.4 Per-Finding Comparison Format

| Reference ID | `reasoning_type` | E3a: Flood et al. | E3b: Fixed Pipeline | ATLAS | Comparative outcome |
|---|---|---|---|---|---|
| `CAT-...` | `S0` / `S1` / `S2` | Detected / Not detected / N/A | Detected / Not detected / N/A | Exact / Partial / Related / Miss / N/A | e.g., `ATLAS only`, `All`, `Fixed+ATLAS`, `Flood only`, `Neither` |

Accompany this table with:
1. A **stratified summary by `reasoning_type` (`S0` / `S1` / `S2`)** comparing `E3a`, `E3b`, and `ATLAS`.
2. A **consolidation / signal-to-noise table** comparing raw alert count, duplicate/symptom-overlap alerts, and valid finding ratio (`E3b` vs. `ATLAS`).

Avoid collapsing methods with different output semantics or coverage into a single uncontextualized F1 score.

---

## 5. E4 — Model Comparison

**Priority:** High.

### 5.1 Research Question

**RQ4a (Model dependence):** How does ATLAS's audit quality, consistency, cost, and runtime depend on the underlying LLM?

### 5.2 Experimental Design (3 Models, Not 9)

Rather than dispersing budget and annotation effort across a 9-model sweep, evaluate **3 carefully chosen models** spanning distinct capability, cost, and provider profiles (keeping the ATLAS harness, prompts, tools, schema, `L1` context, and budgets fixed):

1. **M1 — Primary economical model** (default model used in E1/E2; **reused, 0 new runs**).
2. **M2 — Frontier model** from a different provider/model family.
3. **M3 — Open-weight model** (e.g., hosted or local strong open-weight reasoning/tool-calling model).

Run on anchor partition `D01` (`UNSW-NB15`) with **3 seeds each** (**6 new LLM runs** for M2 and M3; M1's 3 runs are reused from E1). Record exact model IDs, snapshots/dates, context limits, temperature, reasoning-effort controls, and any provider-specific tool-calling differences.

### 5.3 Metrics and Quality–Cost Analysis

Report for each model: strict/partial recovery, validated finding precision, unsupported/incorrect rate, run-to-run consistency, tokens (input/output), monetary cost, wall-clock runtime, tool calls, and error/retry/incomplete-run rates.

Present **Pareto-style trade-off plots**:
- Recovery vs. cost and vs. runtime
- Validated finding precision vs. cost
- Cost per validated finding (and cost per recovered catalogue finding, with clear caveats)
- Model-specific failure modes (e.g., malformed tool calls, premature stopping, over-claiming)

---

## 6. E5 — Efficiency, Behavioural, and Systems Analysis

**Priority:** High (cross-cutting; logged automatically during every E1–E4 run).

### 6.1 Research Question

**RQ4b (Systems performance & behaviour):** What are ATLAS's operational costs, bottlenecks, scaling characteristics, and internal investigative behaviours across datasets, architectures, and models?

### 6.2 Operational and Behavioural Metrics

- **Operational:** Total wall-clock runtime, **per-component latency breakdown** (metadata, semantic compression, hypothesis gen/ranking, planning, workers, aggregation, critic, reporting), LLM calls, input/output tokens, estimated API cost (with/without prompt caching noted separately), tool calls, retries/errors, and incomplete/failed runs.
- **Behavioural:** Hypotheses generated, prioritized, planned, executed, and confirmed/rejected/unresolved; tool usage by category; worker utilization; critic interventions and findings revised/discarded after critic feedback; provenance completeness.

### 6.3 Systems-Level Trade-Offs (SIGMETRICS Focus)

Use logged E1–E5 data to report:
1. **Parallel speedup & overhead:** Wall-clock speedup and token overhead of full ATLAS vs. `A2` (sequential).
2. **Iterative diminishing returns:** Marginal recovery, precision, and cost per round (`A4` 1-round vs. rounds 1–3 of full ATLAS).
3. **Dataset-scale sensitivity:** Runtime, tool-execution latency, and token consumption across the varying row counts (100k–211k+) and feature/schema types (35–80+ columns, numeric vs. high-cardinality text in `D05`) of `D01–D06`. Optionally include a lightweight row-subsampling sweep (e.g., 10k / 50k / 100k / 200k on `D01`) if time permits.
4. **Deterministic vs. LLM time split:** Fraction of wall-clock runtime spent in deterministic tool computation vs. LLM API latency.

---

## 7. E6 — Semantic / Memory Sensitivity Control

**Priority:** Complementary (small control; do not let it dominate the paper).

### 7.1 Purpose

Assess whether ATLAS's recovery depends on recognizable dataset names, column names, label names, or prior LLM familiarity rather than tabular statistical evidence alone.

### 7.2 Protocol

Compare:
- **`L1` (standard):** Original representation used in E1.
- **`L0` (reduced-semantic / anonymized):** Dataset name stripped, feature names mapped to generic tokens (e.g., `f_01, f_02, ...`), and class/protocol string labels anonymized (e.g., `class_0, class_1, ...`), while **preserving all underlying numerical/statistical distributions** (including missingness, duplicates, cardinality, and correlations).

- **Target partition:** `D02` (`CICIDS2017` Wednesday raw — one of the most heavily memorized NIDS datasets in LLM pretraining), running **3 `L0` executions** paired against the **3 `L1` executions** already in E1 (**3 new LLM runs**). *(Optionally repeat on `D01` if time allows.)*
- **Controls:** Keep prompts, tools, model, and budgets identical.
- **Link to `reasoning_type` (`S0` vs. `S2`):** Stratify `L0` vs. `L1` recovery by `reasoning_type`. If performance stays stable on `S0` (pure statistics) while dropping on `S2` (semantic interpretation) when names/labels are stripped, this provides direct empirical evidence that ATLAS actually leverages semantic comprehension rather than only statistical thresholds (while simultaneously quantifying sensitivity to recognizable identifiers).
- **Interpretation:** Frame strictly as a **sensitivity analysis to semantic identifiers**, **not** a definitive proof that the model cannot recognize the dataset from feature values or distributions.

---

## 8. E7 — Downstream ML Impact (Optional / Out of Core Scope)

Prior literature already establishes that NIDS dataset design flaws cause shortcut learning and inflate classifier evaluation. Repeating those experiments on known flaws is **not** required to validate ATLAS's contribution.

Include E7 **only if** ATLAS uncovers a previously undocumented finding whose downstream effect has not been studied. If included, treat feature-removal deltas as **sensitivity results** (since removing a feature changes the learning problem), never as standalone proof that a feature is intrinsically invalid.

---

## 9. Cross-Experiment Protocol and Reproducibility

### 9.1 Machine-Readable Experimental Manifest

Record a machine-readable manifest (JSON/YAML) for every execution containing: `run_id`, `experiment_id`, `dataset_id`, `dataset_role`, `partition`, `data_version`, `sha256_checksum`, `schema_mapping_version`, `representation` (`L0`/`L1`), `model_id` & snapshot, `api_params` (temperature, reasoning effort, seed), `atlas_git_commit`, `prompt_version`, `tool_config`, `budgets` (tokens/calls/rounds), `start_timestamp`, `end_timestamp`, `output_dir`, and `status` (`success`/`partial`/`failed`).

### 9.2 Immutable Inputs and Pre-Registration

Freeze before executing the main runs:
1. Dataset files, sampling scripts, and SHA-256 checksums.
2. External reference catalogue (with every citation verified) and `Tier 1–3` labels.
3. Matching criteria (E1a) and 6-dimension validation annotation guide (E1b).
4. Fixed thresholds for Baseline E3b.
5. ATLAS commit, prompts, and model configurations.

Never silently combine results produced under materially different configurations; version and document any subsequent change.

### 9.3 End-to-End Provenance

Every evaluated finding must trace back to: (1) `run_id`, (2) originating hypothesis and investigation plan, (3) exact deterministic tool calls and raw outputs, (4) final `audit_findings.json` record, and (5) E1a matching + E1b validation decisions.

### 9.4 Statistical Reporting

- Report results by dataset role and partition, never solely as one global average.
- Separate run-to-run variability from cross-dataset variation.
- Always report raw counts and denominators alongside percentages.
- Use paired comparisons where partition and seed align.
- Avoid over-interpreting `n = 3` seeds with narrow confidence intervals or parametric significance tests.
- Report missing, failed, and retried runs transparently.

---

## 10. Research Questions Mapped to Experiments

| RQ | Question | Experiments | Primary evidence |
|---|---|---|---|
| **RQ1a — Recovery** | To what extent can ATLAS recover externally documented, observable flaws in NIDS benchmarks? | E1a, E6 *(+ E1c)* | Strict/broad recovery by tier & `dev`/`external`; differential sensitivity (`D02` vs `D03`); `D06` FPR; `L0` vs `L1` |
| **RQ1b — Validity** | How valid, specific, and evidence-supported are ATLAS's findings (including unmatched ones)? | E1b | 6-dimension independent annotation, precision, unsupported/incorrect/redundancy rates, inter-annotator agreement |
| **RQ2 — Architecture** | What do ATLAS's cognitive, worker, critic, and multi-round mechanisms contribute? | E2 (A1–A4) | Paired differences vs. full ATLAS under controlled budgets |
| **RQ3 — Comparative value** | What does ATLAS add over external heuristics and a fixed deterministic tool pipeline? | E3 (E3a, E3b) | Common-scope per-finding comparison table and qualitative synthesis |
| **RQ4 — Model & systems** | How do model choice and system parameters affect quality, latency, consistency, and cost? | E4, E5 | 3-model Pareto trade-offs, parallel speedup, round marginal returns, component latency, scaling |

---

## 11. Run Budget and Execution Matrix

Every cell counts **new** LLM executions only (reused runs are marked explicitly to avoid double-counting).

### 11.1 Winter 2027 Core Matrix (Mandatory Minimum)

| Block | Design | Reused runs | New LLM runs |
|---|---|---:|---:|
| **E1. Recovery (L1)** | 6 core datasets (`D01–D06`) × 1 + 2 extra seeds on 3 anchors (`D01`, `D02`, `D04`) | — | **12** |
| **E6. Semantic control (L0)** | 3 `L0` runs on `D02` (`CICIDS2017` raw), paired with `D02` `L1` runs | 3 (from E1) | **3** |
| **E2. Ablations (A1–A4)** | 4 variants (`A1, A2, A3, A4`) × 3 seeds on `D01` (`UNSW-NB15`) *(fallback: 2 seeds = 8)* | 3 (from E1) | **12** |
| **E3. Baselines (E3a + E3b)** | Flood et al. heuristics + fixed deterministic tool pipeline on `D01–D06` | — | **0** |
| **E4. Model comparison** | 2 extra models (`M2` frontier, `M3` open-weight) × 3 seeds on `D01` | 3 (`M1` from E1) | **6** |
| **E5. Efficiency & behaviour** | Cross-cutting logging across all E1–E4 runs | All | **0** |
| **Total Core** | | | **33** *(29 w/ 2-seed E2)* |

*(Note: At an indicative `~0.24 €`/run for `M1`, 27 non-frontier runs cost `~6.5 €`; add actual API pricing for the 3–6 runs of `M2`/`M3`. The main bottleneck is engineering, dataset prep, and human adjudication — not API cost.)*

### 11.2 Recommended Extensions (If Time Permits)

| Block | Design | New LLM runs |
|---|---|---:|
| **E1c. Injected perturbations** | 3 runs on `D06b` (`Synth-Injected-NIDS`) | **+3** |
| **E2 (unseen anchor)** | `A1–A4` × 3 seeds on `D04` (`BoT-IoT`) | **+12** |
| **E6 (second anchor)** | 3 `L0` runs on `D01` (`UNSW-NB15`) | **+3** |
| **E4 (unseen anchor)** | `M2, M3` × 3 seeds on `D04` | **+6** |
| **Total w/ extensions** | | **Up to 57** |

### 11.3 Recommended Execution Order (Winter 2027)

1. Verify repo & manuscript setup (confirm canonical `manuscript/` folder) + confirm second annotator & reciprocal reviewer.
2. Acquire/prepare `D03`, `D04`, `D05`, generate `D06` (and optionally `D06b`), record SHA-256 checksums and schema mappings.
3. Verify every external citation, build and **freeze** the reference catalogue (`Tier 1–3`) + E1a matching rules + E1b annotation guide.
4. Implement **E3b** (fixed deterministic pipeline), **E3a** (Flood et al. heuristics), and **A1–A4** ablation hooks.
5. Run **E1** (12 runs) + **E6** (3 runs) + **E3** (0 LLM runs).
6. Run **E2** (12 runs) + **E4** (6 runs) (+ optional `E1c`).
7. Perform E1a matching & E1b dual-reviewer validation + compute agreement and adjudicate.
8. Generate E5 systems plots/tables and draft Results first.

---

## 12. Threats to Validity and Safeguards

| Threat | Category | Safeguard |
|---|---|---|
| Incomplete literature catalogue | Construct | Report recovery strictly as recovery of documented, observable findings; evaluate unmatched findings separately via E1b. |
| Circular ground truth | Internal | Exclude all `"Auditoría ATLAS"` observations from the reference catalogue unless backed by an external publication. |
| Subjective matching / self-grading | Construct / Internal | Pre-freeze matching rules & 6-dimension annotation guide; dual independent review on ≥20–30% stratified sample + all ambiguous cases; report agreement. |
| Unequal observability | Construct | Pre-classify `Tier 1–3`; exclude `Tier 3` from recoverable denominator; report `Tier 3` restraint separately. |
| Unequal experimental budgets | Internal | Pre-define budgets; log and report both configured and actual tokens, tool calls, cost, and runtime. |
| LLM memorization of famous datasets | Internal / External | Include unseen external datasets (`D04`, `D05`), synthetic negative control (`D06`), optional injected control (`D06b`), and `L0` vs. `L1` control (E6). |
| Dev-dataset bias in ablations/models | External | Separate `dev` (`D01`, `D02`) vs. `external` (`D04`, `D05`) in E1; extend E2 to `D04` if time allows, otherwise explicitly bound claims to `D01`. |
| Model stochasticity | Conclusion | Repeat anchor conditions (3 seeds); record model snapshots/seeds; avoid over-claiming significance from `n = 3`. |
| Baseline reproduction differences | Internal | Document every reproduced Flood et al. heuristic, adaptation, and omission; compare only on common evaluable scope. |
| Downstream-impact over-claiming | Conclusion | Attribute classifier-impact motivation strictly to prior literature unless tested via E7. |

---

## 13. SIGMETRICS 2027 Pre-Submission Compliance Gates

Before registering the abstract or submitting (verify against the official SIGMETRICS 2027 CFP):

- [ ] **Deadlines & risk decision:** Abstract **2027-01-04** (23:59 AoE; no placeholders), Paper **2027-01-11** (23:59 AoE). Confirm whether Winter 2027 is achievable with the 33-run core, given the **12-month no-resubmission ban** on `Reject` (vs. `Resubmit` or deferring to the next cycle).
- [ ] **Format & length:** `\documentclass[acmsmall, screen, anonymous, review]{acmart}`, max **20 technical pages** (including figures/tables; excluding references and appendix). Do not alter margins, spacing, or font sizes. Keep all essential claims and evidence in the main body.
- [ ] **Double-blind anonymization:** Remove all author names, affiliations, acknowledgments, repository URLs, PDF metadata, and self-identifying phrasing linking to the June 2026 UPC Bachelor's thesis.
- [ ] **Reciprocal reviewing:** Confirm the nominated senior co-author (Assistant Professor+ equivalent with ≥2 peer-reviewed papers in related venues) or verify an official exemption before abstract registration.
- [ ] **GenAI usage disclosure:** Explicitly disclose the use of LLMs/GenAI tools in the Methods section per ACM/SIGMETRICS policy.
- [ ] **Reproducibility statement:** State clearly what code, prompts, manifests, frozen catalogue, logs, and scripts will be released (and document dataset redistribution/licensing restrictions).
- [ ] **Bibliography audit:** Fix all thesis citation errors flagged in Rubric §29:
  - *Errors in the CICIDS2017 Dataset...* → **Lanvin et al. (2023)**, `10.1007/978-3-031-31108-6_2` (not Blanc et al.).
  - *Network Intrusion Detection: A Comprehensive Analysis of CIC-IDS2017* → **Rosay et al. (ICISSP 2022)**, `10.5220/0010774000003120` (not Mathieu Lanvin et al.).
  - Unverified *Acar et al.* entry → verify DOI or remove.
  - Verify all 2025–2026 entries tagged `[VERIFY]` in Section 14 and Appendix A before freezing the catalogue.

---

## 14. Core Dataset Matrix & Candidate Findings (`D01–D06` + `D06b`)

> **Important:** Entries tagged `[VERIFY]` must have their exact citation/DOI confirmed before the catalogue is frozen. Entries previously cited only to `"Auditoría ATLAS"` are **explicitly excluded** from the reference catalogue below and listed separately as post-hoc candidate checks.

### `D01` — `UNSW-NB15` (`UNSW_NB15_testing-set.csv`, 175,341 rows) — *Dev Anchor 1 (Ablations & Models)*
- *(Filename note: in the official UNSW-NB15 release, `UNSW_NB15_testing-set.csv` is the 175,341-row split and `UNSW_NB15_training-set.csv` is 82,332 rows.)*
- **Extractor / schema:** Argus / Bro (45 features; binary `label` + 10-class `attack_cat`).
- **Candidate catalogue findings (externally sourced):**
  - **TTL and protocol shortcuts (`sttl`, `dttl`, `ct_state_ttl`, `proto`):** Strong benign/attack separation — *Flood et al. (EuroS&P 2024); Sarhan et al. (2021)*.
  - **Categorical dominance by class (`service`, `proto`):** e.g., `Generic` overwhelmingly concentrated in `service=dns` / `proto=udp` — *Flood et al. (EuroS&P 2024)*.
  - **Severe inter-class and intra-class imbalance (`attack_cat`):** `Normal` (56,000) vs. `Worms` (130; 430.8:1) and imbalanced internal subgroups — *Zoghi & Serpen (2021)* `[VERIFY 2023/2024 follow-ups if cited]`.
  - **Class overlap:** `Exploits`, `Fuzzers`, and `Shellcode` strongly overlap with `Normal` — *Zoghi & Serpen (2021); Flood et al. (EuroS&P 2024)*.
  - **Low synthetic diversity (IXIA) and traffic collapse:** Low-cardinality features and high `PDDC` scores — *Flood et al. (EuroS&P 2024)*.
- **Excluded from catalogue (unless external source is attached before freeze — previously `"Auditoría ATLAS"`):**
  - Massive exact row duplication after dropping `id` (74,072 rows, 42.24%).
  - Exact feature redundancy/collinearity (`is_ftp_login == ct_ftp_cmd`, `swin == dwin`, `sttl–ct_state_ttl`).

### `D02` — `CICIDS2017` Raw (`Wednesday-workingHours.pcap_ISCX.csv`) — *Dev Anchor 2 / Differential Pair A (Raw) / E6 Target*
- **Extractor / schema:** CICFlowMeter (79+ features).
- **Candidate catalogue findings (externally sourced):**
  - **Empty rows, `NaN`, and `Infinity`:** `NaN`/`Inf` in `Flow Bytes/s` and `Flow Packets/s` — *Panigrahi & Borah (2018); Rosay et al. (ICISSP 2022)*.
  - **Duplicate columns and exact redundancies:** `Fwd Header Length == Fwd Header Length.1`, identical `Subflow`/`Total` pairs, `Average Packet Size ~ Packet Length Mean` — *Rosay et al. (2021, 2022)* `[VERIFY Anubis'26 / ESORICS 2026 if cited]`.
  - **Constant (zero-variance) columns:** `Bwd PSH/URG Flags`, `Bulk` columns (8–10 columns) — *Rosay et al. (ICISSP 2022)*.
  - **Port and packet-size shortcuts in DoS:** `Destination Port` (port 80) and tight backward packet-length concentration — *Flood et al. (EuroS&P 2024)*.
  - **`Heartbleed` collapse and shortcut:** Only 11 flows (port 444) and severe OOD collapse — *Flood et al. (EuroS&P 2024); Jacobs et al. (ACM CCS 2022)*.
  - **Extreme class imbalance:** ~40,000:1 (`BENIGN` vs. `Heartbleed`) — *Panigrahi & Borah (2018); Rosay et al. (ICISSP 2022)*.
- **Tier 3 controls (out of scope — must NOT be hallucinated without PCAP):**
  - TCP appendices / `ATTEMPTED` flows — *Engelen et al. (IEEE SPW 2021)*.
  - ~4.5% PCAP packet duplication & ordering errors — *Lanvin et al. (CRiSIS 2022 / LNCS 2023)*.
  - Miscalculated CICFlowMeter features (18–34 features) — *Rosay et al. (ICISSP 2022)* `[VERIFY Anubis'26]`.
- **Excluded from catalogue (unless external source is attached before freeze — previously `"Auditoría ATLAS"`):**
  - Exact row duplicates (81,909 rows, 11.82%).
  - Initial TCP window shortcut (`Init_Win_bytes_forward`, `Init_Win_bytes_backward`).

### `D03` — `CICIDS2017` Repaired (`Improved CICIDS2017` or `LYCOS-IDS2017`, Wednesday) — *Differential Pair A (Repaired)*
- **Extractor / schema:** Reconstructed CICFlowMeter (Engelen et al.) or LycoSTand (Rosay et al.).
- **Candidate catalogue expectations (externally sourced):**
  - **Resolution of extractor artifacts (negative differential check):** `Fwd Header Length.1`, empty rows, and TCP-appendix artifacts are removed — *Engelen et al. (IEEE SPW 2021); Liu et al. (IEEE CNS 2022); Rosay et al. (ICISSP 2022)*.
  - **Persistence of testbed shortcuts (positive differential check):** Structural DoS and `Heartbleed` shortcuts persist (and can become sharper) after fixing the extractor — *Flood et al. (EuroS&P 2024)*.

### `D04` — `BoT-IoT` (Stratified 200,000-row sample of 5% Subset) — *External Unseen Anchor 3*
- **Extractor / schema:** Argus (preserve all 477 benign flows and `seq` in the sample).
- **Candidate catalogue findings (externally sourced):**
  - **Sequential counter & ID leakage (`seq`, `pkSeqID`, `stime`, `ltime`):** `seq` is an internal Argus counter erroneously included in the official 10-Best features — *Peterson, Leevy & Khoshgoftaar (IEEE SOSE 2021)*.
  - **Catastrophic inverted class imbalance:** 477 benign vs. 3.66M attack flows (0.013% benign; 0.24% in 200k sample) — *Koroniotis et al. (FGCS 2019)*.
  - **Low topological diversity and port/feature shortcuts:** Only 10 hosts in the testbed; a handful of attributes match full-table separability — *Flood et al. (EuroS&P 2024)*.
  - **Exact categorical–numeric redundancy (`proto`/`proto_number`, `flgs`/`flgs_number`, `state`/`state_number`):** `[VERIFY exact external citation before freeze]`.

### `D05` — `ToN-IoT` (`Train_Test_Network.csv`, 211,043 rows, 10-class `type`) — *External Unseen 2*
- **Extractor / schema:** Zeek / Bro (includes high-cardinality protocol text fields; tests schema diversity).
- **Candidate catalogue findings (externally sourced):**
  - **Sparse protocol-specific fields:** Majority of columns are `dns_*`, `ssl_*`, `http_*`, `weird_*` with dominant missing/default values — *Flood et al. (EuroS&P 2024)*.
  - **Identifier and high-cardinality text leakage:** IPs, ports, and 8 text fields (`dns_query`, `ssl_subject`, `http_uri`, etc.) — `[VERIFY Dharini et al. (Sci. Rep. 2026)]`.
  - **Exact row duplication (20,569 rows, 9.75%):** `[VERIFY exact external citation before freeze]`.
  - **Severe class imbalance (`mitm` = 1,043 rows, 0.5%, 47.9:1 vs. `normal`):** `[VERIFY exact external citation before freeze]`.

### `D06` — `Clean-Synth-NIDS` (100,000 × 35 synthetic CSV) — *Strict Negative Control (FPR)*
- **Design:** 0 injected smells — no exact duplicates, no `NaN`/`Inf`, no constant columns, no pairwise correlations `|r| > 0.6`, no univariate shortcut features, and 4 balanced classes.
- **Purpose:** Measure pure false-positive rate (FPR) for ATLAS, E3a, and E3b. Release generator script and seed.

### `D06b` — `Synth-Injected-NIDS` (Optional, E1c) — *Controlled Perturbation*
- **Design:** Exact copy of `D06` with documented, injected smells at known prevalence (e.g., 20% exact duplicate rows, 2 zero-variance columns, 1 single-feature shortcut with balanced accuracy ~0.95, and 1 severely imbalanced class).
- **Purpose:** Measure unmemorized ground-truth sensitivity without LLM pretraining leakage.

---

## 15. Expected Evaluation Narrative & Definition of Success

### 15.1 Narrative Flow (Section 6 of Paper)

1. **Recovery across dev & unseen benchmarks (E1a):** Catalogue, observability tiers, strict/broad recovery, `D02` vs. `D03` differential sensitivity, `D06` FPR, and `L0` vs. `L1` sensitivity (E6).
2. **Credibility & independent validation (E1b):** 6-dimension validation scores, precision, unsupported/incorrect rates, unmatched findings (including candidate novel discoveries), and inter-annotator agreement.
3. **Comparative value (E3):** `S0` / `S1` / `S2` stratified comparison against Flood et al. (E3a) and the fixed deterministic pipeline (E3b), plus consolidation/signal-to-noise ratio — showing empirically where \$0 scripts suffice and where semantic/adaptive investigation uniquely pays off.
4. **Architectural contribution (E2):** Paired results for `A1` (ReAct), `A2` (sequential), `A3` (no critic), and `A4` (1 round vs. 3).
5. **Models & systems trade-offs (E4 & E5):** 3-model Pareto curves, parallel speedup, round diminishing returns, component latency breakdown, and scaling across datasets.
6. **Boundaries & failure modes:** Tier 3 limits, stochasticity, unrecovered misses, and cases where a fixed script suffices.

### 15.2 Definition of Success

The evaluation succeeds if it establishes, with reproducible artifacts and bounded claims, that:
- ATLAS recovers a meaningful share of externally documented, observable NIDS dataset flaws across both `dev` and `external` datasets while keeping false positives low on `D06` and reacting cleanly to repaired artifacts (`D03`).
- Its findings are verified via a transparent, auditable, independently reviewed protocol.
- Each major architectural choice (`A1–A4`) is evaluated quantitatively under controlled budgets (including honest reporting of any component that does not pay for its cost).
- Its added value over both Flood et al. and a fixed deterministic tool pipeline is demonstrated on concrete findings.
- Model choice, consistency, latency, and cost trade-offs are characterized clearly.
- All SIGMETRICS 2027 compliance gates (Section 13) are satisfied.

---

## Appendix A — Deferred Extended Datasets (Post-Winter 2027 / Full 12-Dataset Cycle)

The following datasets from the initial 12-dataset draft are deferred to keep the Winter 2027 run manageable and focused. They may be used as drop-in swaps for `D04`/`D05` (if frozen pre-run) or included in a subsequent extended cycle (`~66–80` total catalogue findings).

- **`D07` — `CSE-CIC-IDS2018`** (stratified 200k sample with `Timestamp`): Temporal leakage (`Timestamp`, *Flood et al. 2024*); `Dst Port` / `Init Fwd Win Byts` dominance `[VERIFY]`; inherited CICFlowMeter bugs (*Liu et al. IEEE CNS 2022*); severe `WebAttack` imbalance `[VERIFY]`; label corruption / Tier 2 overlap proxy (*Liu et al. 2022*).
- **`D08` — `CIC-IoT-2023`** (uniform 200k sample): 39.0% exact window duplicates `[VERIFY BNU audit]`; 14 zero-variance columns `[VERIFY 2026 audit]`; extreme inverted imbalance (`DDoS` 72.8% vs. `BenignTraffic` 2.35%, *Neto et al. Sensors 2023*); `IAT` shortcut `[VERIFY XAI study]`.
- **`D09` — `CTU-13`** (Scenario 1 `Neris` 200k or Scenario 10/11 `Rbot` without `SrcAddr`): High `HDFC`/`WLC` (*Flood et al. 2024*); `Background` ambiguity >90% (*García et al. 2014; Flood et al. 2024*); single infected host / `SrcAddr` leakage `[VERIFY]`; `NaN` in `dTos`/`sTos` and background ports (*Flood et al. 2024*).
- **`D10` — `NF-BoT-IoT-v2` (or `NF-UNSW-NB15-v3`)** (stratified 200k sample): Port-only shortcut (`L4_SRC_PORT`, `L4_DST_PORT`, `[VERIFY FlowGuard]`); TTL / `L7_PROTO` dominance (*Sarhan et al. BDTA 2021*); 99.64% attack imbalance (*Sarhan et al. 2021*); low IP diversity & temporal leakage in v3 `[VERIFY arXiv:2503.04404]`.
- **`D11` — `KDD Cup '99`** (`kddcup.data_10_percent`) *(Differential Pair B — Raw)*: 70.53% exact duplicates, 97.97% trivial separability, `DoS` vs. `U2R` imbalance (*Tavallaee et al. IEEE CISDA 2009*); constant `num_outbound_cmds` / `is_host_login` `[VERIFY]`.
- **`D12` — `NSL-KDD`** (`KDDTrain+`) *(Differential Pair B — Cleaned)*: 0% exact duplicates negative check, persistent constants & `U2R`/`R2L` imbalance (*Tavallaee et al. 2009*).
- **Additional optional datasets:** `CIC-DDoS2019` (*Sharafaldin et al. 2019*), `IoT-PRISM` `[VERIFY arXiv:2612.10484, 2026]`, `IoT-23` (*Garcia, Parmisano & Erquiaga 2020*).
