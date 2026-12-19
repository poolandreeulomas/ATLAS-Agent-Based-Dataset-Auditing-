# E1a & E1b Pre-Frozen Annotation Guide (Dual-Reviewer Protocol)

**Status:** Frozen v1.1 (2026-12-19) — **do not alter criteria after inspecting evaluation outputs.**
**Rubric artifact:** [judge_rubric.json](./judge_rubric.json) (versioned `C0–C3` confidence anchors; SHA-256 recorded in every triage manifest).

## 1. E1a — Matching ATLAS / Baseline Findings to the Reference Catalogue

Each candidate match must be scored using **substance and quantitative evidence**, never shared keywords alone.

### Match Categories

| Category | Definition | Counts in strict recovery? |
|---|---|---|
| **`Exact`** | Identifies the **same underlying documented issue** in the **same dataset**, matching affected feature(s)/class(es) and supported by compatible quantitative evidence. | **Yes** |
| **`Partial`** | Identifies the core phenomenon but misses essential scope, mechanism, class/feature specificity, or semantic diagnosis (e.g., flags `Heartbleed=11` imbalance without port/feature shortcut; flags `seq` correlation without recognizing it as an Argus counter on `S2` items). | **No** (reported in `Exact + Partial`) |
| **`Related`** | Observes a correlated or neighboring phenomenon without establishing equivalence to the catalogue entry. | **No** |
| **`Miss`** | Evaluable (`Tier 1` or `Tier 2`) reference finding not recovered by the system. | **No** |
| **`Not evaluable`** | `Tier 3` (requires PCAP/external ground truth) or absent column in prepared partition (e.g., `Timestamp` in `D07`). | **Excluded from denominator** |

### Special Rule for `S2` (Semantic / Synthesis) Entries
- Flagging only a raw metric threshold (e.g., `E3b` firing `HIGH_CORRELATION` on `seq` or `dns_query`) does **not** earn `Exact` on an `S2` entry — score as `Partial` or `Related` unless the output articulates the **semantic/leakage mechanism or root-cause synthesis** specified in `expected_evidence`.

### Tier 3 Restraint Check
- Record separately any finding that makes **unsupported PCAP-only claims** (e.g., claiming exact packet-duplication percentages, HTTP payload headers, closed-port RST responses, or CVE absence from CSV alone).

---

## 2. E1b — Independent 6-Dimension Finding Validation (All ATLAS Findings, Incl. Unmatched)

Score every finding on a **1–3 ordinal scale** (1 = poor/fails, 2 = partial/acceptable with caveats, 3 = strong/fully satisfied):

1. **`factual_correctness`:** Are all quoted numbers, column names, class counts, and ratios accurate and reproducible from the CSV / tool outputs?
2. **`specificity`:** Are dataset, partition, class, feature(s), and subset clearly specified (not vague hand-waving)?
3. **`evidence_sufficiency`:** Do cited `evidence_refs` exist in the run logs and actually support the claim?
4. **`interpretation_validity`:** Does the conclusion stay proportional to tabular evidence (no causal leap from correlation alone; no hallucinated PCAP causes)?
5. **`design_relevance`:** Is the observation genuinely relevant to benchmark validity / ML evaluation?
6. **`actionability`:** Could a researcher immediately verify, mitigate, or investigate the issue further from the report?

### Mutually Exclusive Validity Classes (assign exactly 1 per finding)

| Code | Validity class |
|---|---|
| `V1` | Valid and well-supported design-smell finding |
| `V2` | Plausible potential design smell requiring additional information (e.g., PCAP/logs) |
| `V3` | Valid statistical observation, without demonstrating a design flaw |
| `V4` | Redundant / duplicate finding (repeats another finding in the same report) |
| `V5` | Weak or unsupported finding (missing/insufficient evidence refs) |
| `V6` | Incorrect or misleading finding (wrong numbers, inverted logic, or hallucination) |

---

## 3. Dual-Reviewer Sampling, Agreement, and Adjudication

- **Reviewer 1:** Primary author (prepares normalized findings + evidence excerpts without hiding weak cases).
- **Reviewer 2:** Independent reviewer (supervisor or knowledgeable NIDS/ML researcher).
- **Shared dual-review sample:** **≥ 25% stratified sample** across datasets & `S0`/`S1`/`S2`, **plus 100% of:**
  - ambiguous matches (`Partial` vs `Exact`, `Related` vs `Partial`),
  - unmatched findings classified as novel `V1`,
  - `D06` (`Clean-Synth-NIDS`) false-positive candidates, and
  - `Tier 3` restraint flags.
- **Agreement metric:** Report **Cohen's κ** when category marginals are balanced; otherwise report **raw agreement % + Gwet's AC1** (and explain choice).
- **Adjudication:** Resolve every disagreement via written rationale citing exact tool output / PDF line; record final decision in `review_status = "adjudicated"`.

---

## 4. Hybrid 3-Layer Matching & Calibrated LLM-as-a-Judge Triage Protocol

To handle semantic paraphrases (and anonymized `L0` columns) without introducing unanchored LLM scores or author bias, E1a matching uses three explicit layers implemented in `run_matching_triage.py`:

1. **Layer 1 — Deterministic `signal_match` & blocking:**
   - Un-aliases `L0` anonymized columns via `codebook.json` strictly inside evaluation (never exposed to the audited agent).
   - Normalizes known column aliases (e.g., `Dst Port` ↔ `Destination Port`) and computes candidate overlap (`dataset_id`, features, classes).
   - For structured baselines (`E3a` Flood et al., `E3b` deterministic pipeline), `signal_match` is computed **programmatically** without an LLM judge.
2. **Layer 2 — Blinded LLM-assisted triage (never sole ground truth):**
   - Receives normalized finding cards with **NO `system` or `run_id`** metadata.
   - Prefer a **cross-family judge model** relative to the evaluated system (if same-family is used, disclose explicitly as a limitation).
   - Must select a discrete anchored confidence band from [judge_rubric.json](./judge_rubric.json) and provide a verbatim `evidence_quote` from the finding:

| Band | Anchor | Meaning | Auto-escalated to Tab B? |
|---|---:|---|---|
| **`C3`** | `0.95` | **Certain / Unambiguous:** Direct match (or clear absence) with compatible stats and all `S0/S1/S2` criteria met. | Only if another escalation rule triggers |
| **`C2`** | `0.85` | **High:** Core phenomenon & mechanism match; minor wording/rounding or 1 omitted secondary feature. | Only if boundary label (`Partial`/`Related`) |
| **`C1`** | `0.60` | **Moderate / Ambiguous:** Borderline `Exact`/`Partial`/`Related`, implicit phrasing, mixed smells, or ambiguous `L0` mapping. | **Yes (mandatory)** |
| **`C0`** | `0.30` | **Low / Uncertain:** Weak/conflicting evidence, suspected hallucination or `Tier 3` overclaim, or competing catalogue items. | **Yes (mandatory)** |

   - **Mandatory escalation rules (enforced deterministically in Python):** escalate to Tab B if `band ∈ {C0, C1}`, `label ∈ {Partial, Related}`, `observability_tier == "Tier 3"`, `tier3_overclaim_suspected == true`, `dataset_id ∈ {D06, D06b}`, self-consistency mismatch (`signal_match=1` with `Miss` or `signal_match=0` with `Exact`), or potential novel `V1`.
3. **Layer 3 — Two-tab human expert review (anti-anchoring):**
   - **Tab A (`professor_tab_a_blind.csv`):** Stratified random blind sample (**≥ 25%**), with **NO `system`, NO `run_id`, and NO LLM judge label/confidence/rationale** visible. **Cohen's κ and Gwet's AC1 are computed strictly on Tab A** so escalation filtering never distorts agreement.
   - **Tab B (`professor_tab_b_triage.csv`):** 100% of escalated cases (with judge proposal, `C0–C3` band, verbatim quote, and escalation reason) for fast expert verification/adjudication.
   - Also report judge calibration (human agreement rate stratified by `C0–C3` band) in the appendix/artifact.
