# Deterministic Analytical Tools Reference (13 Registered Tools)

## Summary

ATLAS never asks LLMs to compute statistics directly. All quantitative measurements are executed by **13 deterministic Python tools** registered in [`atlas/tools/registry.py`](../atlas/tools/registry.py) and dispatched through [`execute_tool_call()`](../atlas/tools/execution.py).

- **1-to-1 Epistemic Mapping:** Each tool maps to a unique `epistemic_role` (worker `action_class`), explicit `supported_scopes` (`feature`, `feature_pair`, `dataset`), and validated `input_refs`.
- **Normalized Grounding Contract:** Every call produces a `phase3a.tools.v1` result containing `call_id`, `status` (`ok`, `skipped`, `error`), `observations` (`signals`, `metrics`, `support`, `provenance`), `evidence_refs`, and `limitations`.
- **Two-Level Caching:** Calls are deduplicated within a DataFrame via `get_or_cache()` and shared across all workers and rounds via `BatchEvidenceStore` (`canonical_tool_key`), eliminating redundant computation while preserving `origin_call_id` provenance.

---

## 1. Tool Execution, Validation & Grounding Contract

### Registry & Capability Metadata
`get_tool_capability_records()` in [`atlas/tools/registry.py`](../atlas/tools/registry.py) publishes the authoritative capability inventory consumed by `router`, `worker`, and `validator.py`:
- `tool_name`: Exact Python tool identifier.
- `epistemic_role`: The `action_class` used by planners, routers, and workers.
- `supported_scopes`: Allowed `target_scope` values (`feature`, `feature_pair`, `dataset`).
- `required_inputs`: Required keys inside `input_refs` (e.g., `["feature_name"]` or `[]`).
- `result_shape`: Normalized observation shape (`feature_observation`, `pair_observation`, or `dataset_observation`).
- `boundedness_notes`: Explicit scope and computational bounds enforced by the tool.

### Request & Result Schemas (`phase3a.tools.v1`)
Defined in [`atlas/tools/contracts.py`](../atlas/tools/contracts.py) and validated by [`atlas/tools/validator.py`](../atlas/tools/validator.py):

```json
{
  "call_id": "call_r1_h1_w1_01",
  "tool_name": "shortcut_analysis",
  "target_scope": "feature",
  "input_refs": {
    "feature_name": "Destination Port",
    "related_feature_name": null
  },
  "preprocessing_profile_ref": "default",
  "execution_constraints": {
    "cache_policy": "reuse"
  }
}
```

When `execute_tool_call()` runs:
1. **Inventory & Request Validation:** `validate_tool_inventory()` and `validate_tool_call_request()` verify the tool is registered, enabled, and receives valid `target_scope` and `input_refs`. Invalid requests return `INVALID_TOOL_REQUEST` without touching the dataset.
2. **Input & Feature Resolution:** `resolve_tool_inputs()` resolves the `DatasetConfig`, DataFrame, and valid numeric features. Feature names pass through `resolve_feature_name()`, which normalizes whitespace, casing, and common abbreviations (e.g., `fwd` → `forward`, `bwd` → `backward`, `pkt` → `packet`, `len` → `length`).
3. **Cache Lookup:** When `cache_policy == "reuse"` (default), `get_or_cache()` checks the DataFrame cache using `exec::<tool_name>::<input_refs>`. At the batch orchestration level, `BatchEvidenceStore` also intercepts duplicate `(tool_name, feature_name, related_feature_name)` queries across workers and rounds.
4. **Result Normalization & Persistence:** `normalize_legacy_tool_result()` packages `observations`, `evidence_refs`, and `limitations`, validates via `validate_tool_result()`, and persists `component_run.json`, request/result payloads, and `tool_metrics` under `runs/components/tools/`.

---

## 2. Registered Tool Catalogue

| Tool Name | Epistemic Role (`action_class`) | Supported Scopes | Required Inputs | Result Shape |
| :--- | :--- | :--- | :--- | :--- |
| `feature_summary` | `structural_summary` | `feature` | `feature_name` | `feature_observation` |
| `distribution_analysis` | `distribution_verification` | `feature` | `feature_name` | `feature_observation` |
| `cardinality_analysis` | `cardinality_verification` | `feature` | `feature_name` | `feature_observation` |
| `wasserstein` | `distribution_distance_verification` | `feature` | `feature_name` | `feature_observation` |
| `correlation` | `label_association_verification` | `feature` | `feature_name` | `feature_observation` |
| `feature_relation` | `relation_verification` | `feature`, `feature_pair` | `feature_name` | `pair_observation` |
| `dependency_concentration_analysis` | `dependency_contextualization` | `feature` | `feature_name` | `feature_observation` |
| `conditional_feature_analysis` | `conditional_contribution_verification` | `feature`, `feature_pair` | `feature_name` | `feature_observation` |
| `shortcut_analysis` | `shortcut_verification` | `feature`, `feature_pair` | `feature_name` | `feature_observation` |
| `neighborhood_consistency_analysis` | `local_consistency_verification` | `feature`, `feature_pair` | `feature_name` | `feature_observation` |
| `subgroup_stratified_analysis` | `subgroup_stratification_verification` | `feature`, `feature_pair`, `dataset` | `[]` | `feature_observation` |
| `row_order_leakage_analysis` | `order_structure_verification` | `dataset` | `[]` | `dataset_observation` |
| `duplication_analysis` | `duplication_verification` | `dataset` | `[]` | `dataset_observation` |

### Group A: Distribution, Cardinality & Label Association

- **`feature_summary`** (`structural_summary`, [`atlas/tools/feature_summary.py`](../atlas/tools/feature_summary.py)):
  Summarizes one numeric feature under class-conditioned evidence: descriptive statistics, non-zero ratios, missing/finite counts, and class-level support counts.
- **`distribution_analysis`** (`distribution_verification`, [`atlas/tools/distribution_analysis.py`](../atlas/tools/distribution_analysis.py)):
  Computes class-conditioned distribution profiles and quantiles (benign vs. attack) to detect degenerate ranges, extreme skew, or class-conditioned collapse.
- **`cardinality_analysis`** (`cardinality_verification`, [`atlas/tools/cardinality_analysis.py`](../atlas/tools/cardinality_analysis.py)):
  Measures unique value counts, unique ratios, and dominant-value concentration to flag constant, near-constant, or singleton-heavy features (e.g., saturated TCP flag counters).
- **`wasserstein`** (`distribution_distance_verification`, [`atlas/tools/wasserstein.py`](../atlas/tools/wasserstein.py)):
  Computes normalized 1D Earth Mover's Distance (Wasserstein distance) between benign and attack distributions for a single numeric feature.
- **`correlation`** (`label_association_verification`, [`atlas/tools/correlation.py`](../atlas/tools/correlation.py)):
  Measures direct linear Pearson correlation between one numeric feature and the binary attack label.

### Group B: Redundancy & Conditional Contribution

- **`feature_relation`** (`relation_verification`, [`atlas/tools/feature_relation.py`](../atlas/tools/feature_relation.py)):
  Measures bounded pairwise linear/monotonic relationships between `feature_name` and `related_feature_name` (or top correlated partner when `related_feature_name` is omitted), never expanding beyond two features.
- **`dependency_concentration_analysis`** (`dependency_contextualization`, [`atlas/tools/dependency_concentration_analysis.py`](../atlas/tools/dependency_concentration_analysis.py)):
  Evaluates whether a feature's dependency profile is concentrated into a narrow structural cluster (e.g., CICFlowMeter header/subflow collinearity groups) rather than spread across unrelated features.
- **`conditional_feature_analysis`** (`conditional_contribution_verification`, [`atlas/tools/conditional_feature_analysis.py`](../atlas/tools/conditional_feature_analysis.py)):
  Measures directional marginal predictive contribution $\Delta(\text{feature} \mid \text{conditioning\_set})$ beyond one partner, a comma-separated list of up to 6 conditioning features, or top correlated partners—reported on both **raw** and **deduplicated** data.

### Group C: Shortcuts, Local Consistency & Leakage

- **`shortcut_analysis`** (`shortcut_verification`, [`atlas/tools/shortcut_analysis.py`](../atlas/tools/shortcut_analysis.py)):
  Fits a deterministic, bounded 1-feature decision stump (or optional 2-feature depth-2 tree when `related_feature_name` is provided) using cross-validated balanced accuracy on both raw and deduplicated rows to test shortcut-like predictive leverage.
- **`neighborhood_consistency_analysis`** (`local_consistency_verification`, [`atlas/tools/neighborhood_consistency_analysis.py`](../atlas/tools/neighborhood_consistency_analysis.py)):
  Measures stratified 5-NN local label-topology consistency along one feature or a standardized multivariate feature pair/subspace.
- **`subgroup_stratified_analysis`** (`subgroup_stratification_verification`, [`atlas/tools/subgroup_stratified_analysis.py`](../atlas/tools/subgroup_stratified_analysis.py)):
  Evaluates within-stratum metrics across discrete or quantile-binned strata. **Direction matters:** `feature_name` is the **stratifying** feature defining groups (e.g., `Destination Port`, `state`, or `"__auxiliary__"` for `attack_cat`), and optional `related_feature_name` is the **target** feature evaluated inside each stratum. Also surfaces exact top discrete values when quantile-binned.
- **`row_order_leakage_analysis`** (`order_structure_verification`, [`atlas/tools/row_order_leakage_analysis.py`](../atlas/tools/row_order_leakage_analysis.py)):
  Tests dataset-level row-order and capture-window class clustering using the Wald-Wolfowitz runs test, contiguous block-length statistics, and row-position cross-validated balanced accuracy.
- **`duplication_analysis`** (`duplication_verification`, [`atlas/tools/duplication_analysis.py`](../atlas/tools/duplication_analysis.py)):
  Computes exact duplicate row counts, duplication ratios, and cross-class duplicate overlap (identical feature vectors carrying conflicting benign/attack labels) at dataset scope.

---

## 3. Known Measurement Caveats & Interpretation Notes

- **Runtime Tool Gating:** `neighborhood_consistency_analysis` can be disabled by setting `PHASE3A_ENABLE_NEIGHBORHOOD_CONSISTENCY_ANALYSIS=0` (or toggled in the TUI Live Run screen with `N`). When disabled, `is_tool_enabled()` returns `False`, and calls return `status="skipped"` with limitation code `TOOL_DISABLED`.
- **Raw vs. Deduplicated Divergence:** Both `shortcut_analysis` and `conditional_feature_analysis` report raw and deduplicated metrics. A large drop after deduplication indicates that apparent predictive signal is inflated by repeated flow records.
- **Stratification Directionality:** In `subgroup_stratified_analysis`, never swap `feature_name` (stratifier) and `related_feature_name` (target). Use `"__auxiliary__"` when stratifying by dataset auxiliary columns such as `attack_cat` in UNSW-NB15.
- **Boundedness Limits:** `conditional_feature_analysis` caps explicit conditioning sets at 6 features, `feature_relation` is strictly pairwise, and `shortcut_analysis` uses shallow depth-1/depth-2 trees so results measure low-complexity shortcut separability rather than full model capacity.
