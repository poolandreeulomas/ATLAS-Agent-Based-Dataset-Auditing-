# E1a & E1b Pre-Frozen Annotation Guide (Dual-Reviewer Protocol)

**Status:** Frozen v1.0 (2026-12-19) — **do not alter criteria after inspecting evaluation outputs.**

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
