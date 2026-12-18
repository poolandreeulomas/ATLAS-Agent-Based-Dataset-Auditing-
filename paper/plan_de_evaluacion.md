ATLAS --- Evaluation Plan
Version: Working protocol
Purpose: Define a focused, reproducible evaluation of ATLAS as an
automated methodology for auditing structural design flaws in NIDS
benchmark datasets.
1. Evaluation objectives and scope
The evaluation is designed to establish whether ATLAS can automatically
recover structural flaws in NIDS benchmark datasets that have previously
been identified through substantial manual or analytical investigation;
whether its architecture contributes measurable value to that task; and
how its performance depends on the underlying language model and
operational cost.

The central claim to evaluate is:
ATLAS can systematically recover literature-documented design flaws
in NIDS benchmark datasets through an automated, hypothesis-driven
audit process, while providing traceable evidence and practical
efficiency advantages over existing auditing approaches.

The evaluation focuses on the recovery and investigation of documented
findings. It does not aim to re-establish, from scratch, all
downstream consequences of NIDS dataset design flaws. Those consequences
have already been studied in prior literature. A downstream-impact
experiment may be added if new datasets or previously undocumented
findings make it scientifically valuable, but it is not part of the core
evaluation.

The evaluation has five principal blocks:
1. Literature-based finding recovery and matching.
2. Architectural ablations.
3. Comparison with the statistical and heuristic methods of Flood et
   al.
4. Comparison across language models.
5. Efficiency and behavioural analysis, collected throughout the
   experiments.
A small semantic/memory control is complementary. Downstream impact
remains optional.
1.1 What the evaluation should demonstrate
The evaluation should provide evidence for the following claims:
- Recovery capability: ATLAS recovers findings already documented
  in the literature across multiple NIDS datasets.
- Evidence quality: recovered findings are supported by
  inspectable, relevant evidence rather than superficial similarity or
  unsupported assertions.
- Architectural contribution: the cognitive layer, parallel
  investigation workers and critic contribute to the quality or
  reliability of the audit.
- Comparative value: ATLAS provides capabilities that complement
  or extend existing statistical and heuristic auditing methods.
- Model dependence: performance, cost and runtime vary with the
  underlying LLM, and the evaluation characterises these trade-offs.
- Operational feasibility: the system's quality can be interpreted
  alongside its token use, tool calls, runtime, errors and monetary
  cost.
1.2 Scope boundaries
ATLAS currently audits tabular flow-feature data derived from
CICFlowMeter CSV files. It does not directly inspect raw PCAP payloads
or packet-level evidence unless such information is explicitly
incorporated into a future version of the pipeline.

Consequently:
- A literature finding that requires PCAP inspection, payload
  semantics or unavailable external ground truth may be outside the
  observable scope.
- Findings must be classified according to their observability from
  the inputs available to ATLAS.
- A finding that is not observable must not be counted as a failure to
  recover.
- The evaluation must not imply that ATLAS verifies every aspect of a
  dataset's ground truth or network behaviour.
The evaluation should distinguish what ATLAS can establish from the
available tabular evidence from what would require additional data or
human investigation.
2. E1 --- Literature-based finding recovery
Priority: Critical. This is the central evaluation block.
2.1 Research question
To what extent can ATLAS automatically recover structural flaws in
NIDS benchmark datasets that have previously been documented in the
literature?

This block measures the extent to which ATLAS can reproduce knowledge
that researchers have already established through manual inspection,
statistical analysis or other investigative processes.

The reference is not a generic statistical oracle. The primary reference
is a catalogue of findings documented in the literature. Statistical
checks and manual review are supporting mechanisms for validating
evidence and adjudicating matches; they do not replace the literature
catalogue as the reference set.
2.2 Reference catalogue
Construct an independent catalogue containing the literature findings to
be evaluated. The current working target is approximately 66--80
findings, subject to the final literature audit and removal of
duplicates or findings outside the available data scope.

Each catalogue entry should contain, where available:
  Field                               Description
  finding_id                        Stable unique identifier

  source                            Paper or other authoritative
publication

  dataset                           NIDS dataset concerned

  smell_family                      Relevant design-smell category

  description                       Concise description of the
documented issue

  evidence_in_source                Evidence or reasoning reported by
the authors

  affected_features                 Relevant features, if specified

  affected_classes                  Relevant labels or traffic classes,
if specified

  affected_subset                   Relevant flows, time period,
protocol or subset, if specified

  observability_tier                Whether the issue can be assessed
with ATLAS's available inputs

  expected_evidence                 What evidence would constitute a
convincing recovery
notes                             Scope limitations, ambiguity or
interpretation notes
The catalogue should preserve the level of specificity of the original
publication. Do not silently turn a broad observation into a precise
claim that the source did not make.
2.3 Observability classification
Before running ATLAS, classify each reference finding according to
whether it can be evaluated using the available input data.

A practical classification is:
- Tier 1 --- Directly observable: the finding can be assessed from
  available CSV features, labels or metadata using measurable
  evidence.
- Tier 2 --- Observable with interpretation: the data contain
  relevant evidence, but identifying the documented issue requires
  semantic interpretation or combining multiple observations.
- Tier 3 --- Not observable in the current setup: the finding
  requires unavailable information, such as PCAP payloads,
  packet-level inspection, external ground truth or other data not
  supplied to ATLAS.
The primary recovery metrics should use the findings that are evaluable
under the declared scope. Tier 3 findings should be reported
transparently but excluded from the denominator of recoverable findings.

If a finding is only partially observable, document which part can be
assessed and avoid scoring the entire finding as fully recoverable.
2.4 Experimental coverage
The recovery experiment should cover:
- Multiple NIDS benchmark datasets, not just one dataset.
- A broad set of literature findings across relevant smell families.
- Multiple dataset partitions or configurations where applicable.
- Repeated executions on selected partitions to assess run-to-run
  variability.
The current working execution plan is:
- Run ATLAS on all 12 planned partitions using the standard L1
  representation.
- Add two additional executions for each of three anchor partitions:
  D01, D02 and D12.
- This gives 18 L1 executions in total, assuming the three anchor
  partitions are included among the 12.
The precise mapping from partition IDs to datasets, subsets and seeds
must be recorded in the experimental manifest. The 18 executions are not
18 independent datasets: results must be analysed at the appropriate
dataset and partition levels.
2.5 Matching ATLAS findings to literature findings
This is one of the most important methodological elements of the paper.
A weak or overly permissive matching procedure could inflate the
apparent recovery rate.

The matching process should be explicit, auditable and applied
consistently.
Step 1 --- Normalise ATLAS outputs
Extract findings from audit_findings.json and convert them into a
common representation containing:
- Finding description.
- Dataset and affected subset.
- Claimed smell or issue.
- Features, labels or classes involved.
- Evidence and supporting tool outputs.
- Confidence or severity fields, if present.
- Run and partition identifiers.
Normalisation should preserve the original finding and its evidence. It
must not add information that ATLAS did not produce.
Step 2 --- Generate candidate matches
For each ATLAS finding, propose candidate entries from the reference
catalogue using relevant information such as:
- Dataset identity.
- Similarity of the underlying issue.
- Affected features or labels.
- Affected subset or traffic class.
- Mechanism described in the literature.
- Evidence compatibility.
Automated semantic similarity can help shortlist candidates, but
similarity alone must not determine a successful recovery.
Step 3 --- Apply explicit matching criteria
A match should be based on the substance of the finding, not merely
shared terminology.

A proposed match should be considered strong when the ATLAS finding
identifies the same underlying issue in the same dataset and provides
evidence compatible with the documented issue.

A match should be downgraded when ATLAS only identifies a related
pattern, omits an essential part of the documented issue, or does not
provide sufficient evidence.
Step 4 --- Human adjudication
Review candidate matches, especially:
- Ambiguous matches.
- Partial recoveries.
- Related observations.
- Potential false positives.
- Disagreements between automated matching and manual interpretation.
The supervisor should not need to independently reconstruct the entire
catalogue or review every finding from scratch. The research team should
prepare the catalogue, candidate matches, evidence and rationale; the
supervisor can review a targeted sample and the most ambiguous cases.
Exactly it is crucial that we have a full trace of the reasoning and standarized process that led to the matching of differetn findings, both for the writing of the paper, but MOST IMPORTANTLY the reviews critiques.

Where feasible, two reviewers should independently assess a shared
sample. Report the agreement measure used and the adjudication
procedure. Cohen's kappa may be appropriate for categorical judgements
when its assumptions are met; otherwise report raw agreement and explain
the chosen measure.
Step 5 --- Freeze and report the final mapping
Maintain a final mapping table with at least:

  Field                    Description
  atlas_finding_id       ATLAS finding identifier
reference_finding_id   Matched literature finding, if any
match_category         Exact, partial, related, miss or not evaluable
rationale              Explanation of the decision
evidence_reference     Evidence supporting the match
review_status          Automated proposal, human reviewed or adjudicated
reviewer_notes         Notes on ambiguity or disagreement

The reference catalogue should be frozen before the ATLAS results are
inspected for matching. This reduces the risk of adapting the reference
set to fit the system's outputs.
It should be presented as a specific mini benchmark that people could use in the future.

2.6 Match categories
Use the following mutually distinguishable outcomes:
  Category              Definition              Counts as recovered in the
primary metric?
  Exact recovery        ATLAS identifies the                           Yes
same underlying
documented issue with
sufficiently
compatible scope and
evidence.             

  Partial recovery      ATLAS identifies the     Report separately; not in
core issue but misses              strict recovery
relevant scope,
details or part of
the documented
mechanism.            

  Related observation   ATLAS identifies a                              No
phenomenon related to
the reference finding
but does not
establish that it is
the same issue.       

  Miss                  The finding is                                  No
observable and should
be within scope, but
ATLAS does not
recover it.           
Not evaluable         The finding cannot be    Excluded from denominator
assessed with the
available input data
or experimental
setup.
The paper may report both strict recovery and a broader recovery measure
that includes partial recovery, but the definitions must be stated in
advance. Related observations must not be silently counted as recovered
findings.

2.7 Metrics
Report at least:
- Strict literature recovery: exact recoveries divided by the
  number of evaluable reference findings.
- Recovery including partial matches: exact plus partial
  recoveries, reported separately.
- Per-dataset recovery: results broken down by dataset.
- Per-tier recovery: Tier 1 and Tier 2 reported separately.
- Per-smell-family recovery: where the number of reference
  findings supports meaningful interpretation.
- Misses: count and proportion of evaluable reference findings not
  recovered.
- Related observations: reported separately from true recovery.
- Unsupported findings / false alarms: ATLAS findings that cannot
  be matched to the literature catalogue or otherwise substantiated by
  their evidence.
Unmatched ATLAS findings are not automatically false positives: the
literature catalogue is incomplete by design. They should be classified
through evidence review into, for example, potentially novel
observations, unsupported claims, duplicate findings or out-of-scope
observations.

Do not describe the catalogue-based recovery rate as a complete measure
of precision over all possible dataset flaws. The literature catalogue
is a partial reference set, not an exhaustive ground truth.

2.8 Repeated executions and variability (Here we can learn a lot from the thesis but give the results in a lot more condensed way)
Use repeated runs on selected anchor partitions to estimate how stable
the recovery process is. Because one very important thing in auditing is consistency of reports and findings and LLM's put that in risk so it has to be evaluated.

Report:
- Whether the same reference findings are recovered across runs.
- Which findings are recovered inconsistently.
- Variation in the number and category of findings.
- Variation in evidence quality and unsupported findings.
- Usage of tools, and creations of hypothesis
  
Do not treat repeated runs on the same partition as independent dataset
samples. Present run-level variability separately from variation across
datasets and partitions. With only a small number of repeated seeds,
avoid strong statistical claims based on significance tests or narrow
confidence intervals.

2.9 Memory / semantic-information control
This is a small complementary experiment, not a second primary
evaluation block.

The purpose is to investigate whether recovery is influenced by
recognisable dataset names, semantic identifiers or prior model
familiarity, rather than solely by the evidence available in the data.

A practical comparison is:
- L1: the standard representation used in the main experiment.
- L0: the manually anonymised or reduced-semantic representation
  defined for the control.

Run the comparison on one anchor partition, with three L0 executions and
the three corresponding L1 executions already included in the main
recovery experiment, if the protocol and partition alignment permit
paired comparison.

Keep all other settings unchanged. Document exactly what is anonymised
or transformed; do not describe L0 as removing model memory or
guaranteeing that the model cannot recognise the dataset.

Analyse changes in recovery, findings generated and evidence quality.
Interpret this as a sensitivity analysis to semantic information, not a
definitive test of memorisation.

1. E2 --- Architectural ablation study
Priority: Critical.
3.1 Research question
To what extent do the main architectural layers of ATLAS contribute to
the quality, reliability and efficiency of automated dataset auditing?

The ablations should correspond to the actual design of ATLAS. They
should not be arbitrary feature removals. Each variant should isolate a
meaningful architectural decision.

The three architectural layers considered are:
1. Cognitive layer: transforms extracted dataset metadata and
   semantic representations into hypotheses, priorities and
   investigation plans.
2. Investigation layer: dispatches and executes investigation plans
   through specialised or parallel workers using the available tools.
3. Critic layer: reviews intermediate or final results, identifies
   weaknesses and triggers corrections or revisions.

The metadata extraction and semantic representation pipeline should be
treated as the common input/perception layer for these comparisons
unless a separate experiment explicitly studies it.

3.2 Common experimental controls

For each ablation, keep the following as constant as possible:
- Dataset and partition.
- Initial extracted metadata and semantic context.
- LLM model and model parameters.
- Tool availability and tool implementations.
- Output schema and finding format.
- Maximum investigation budget.
- Token and tool-call limits, where feasible.
- Evaluation and matching procedure.
  
Ablations must be compared against the full ATLAS system under the same
conditions.

A key issue is budget fairness. A sequential system may need more
wall-clock time than a parallel system, while a parallel system may use
more simultaneous resources. Report both the configured budget and
actual resource consumption. If equalising one resource makes another
incomparable, state that explicitly rather than claiming perfect
equivalence.

3.3 A1 --- Cognitive-layer ablation: direct ReAct agent

Question: Does explicit hypothesis generation, prioritisation and
planning improve auditing compared with a single agent that investigates
directly?

Variant:
- Use the same metadata and semantic extraction output as full ATLAS.
- Give one ReAct agent access to the same tools.
- The agent decides which tools to invoke and how to continue its
  investigation.
- Remove the explicit cognitive workflow that structures the process
  into generated, ranked and planned hypotheses.
- Produce findings in the same structured output format as ATLAS.
  
This is the single-agent baseline as well as the first ablation. It
should not be counted as a separate experiment if it is implemented and
evaluated once under the same protocol.

The comparison tests the value of the explicit cognitive architecture,
not the value of tools or semantic extraction, because those remain
available to both systems.

Measure:
- Literature recovery.
- Exact and partial matches.
- Unsupported findings.
- Evidence quality.
- Investigation coverage.
- Cost, tool calls and runtime.
  
Interpretation: if ATLAS outperforms the direct ReAct agent under
comparable budgets, this supports the value of explicit
hypothesis-driven planning. It does not by itself prove that every
individual cognitive subcomponent is necessary.

3.4 A2 --- Investigation-layer ablation: sequential execution
Question: Does the worker-based investigation architecture
contribute value beyond the cognitive layer's plans?

Variant:
- Retain the full cognitive layer and its hypotheses and investigation
  plans.
- Replace parallel or specialised worker execution with a single
  sequential execution process, or another clearly specified
  non-parallel alternative.
- Preserve access to the same tools.
- Preserve the content of the plans as far as possible.
- Keep the same output and evidence requirements.
  
This isolates the contribution of the investigation architecture more
directly than removing the entire worker layer without replacement.

Measure:
- Literature recovery and finding quality.
- Completeness of plan execution.
- Evidence quality.
- Duplicate or conflicting findings.
- Runtime and resource consumption.
- Whether parallel execution enables broader coverage within a fixed
  budget.

Important: the sequential alternative must not be unintentionally
handicapped by a smaller investigation budget. Conversely, if parallel
workers use more total tokens or tool calls, that additional resource
use must be visible in the results.

3.5 A3 --- Critic ablation
Question: Does the critic improve the reliability and quality of
findings?

Variant:
- Run full ATLAS without the critic's review and correction stage.
- Keep the remaining architecture unchanged.
- Compare with the full system under matched settings.
The critic may be a less influential component than the cognitive and
investigation layers. That is a reason to measure its contribution
rather than assume it is essential.

Focus especially on:
- Unsupported findings.
- Incorrect or incomplete interpretations.
- Evidence-to-claim consistency.
- Duplicate or contradictory findings.
- Corrections made by the critic.
- Whether critic intervention changes final literature recovery.
- Additional tokens, tool calls and runtime attributable to the
  critic.

A critic that increases cost without improving quality should be
reported as such. A critic that changes findings but does not improve
their evidence support should not automatically be considered
beneficial.

Fourth ablation should be with just one round. Does the system with the critic and 3 rounds attain much better results?

3.6 Replication and analysis

Run each ablation on the same anchor partition or partitions used for
the full-system comparison. Two or three seeds per variant are
preferable if resources allow.

The minimum practical design is:
- Full ATLAS reference runs.
- A1 direct ReAct.
- A2 sequential investigation.
- A3 without critic.
- A4 without 3 rounds
- 
The number of runs should be set after checking the available execution
budget. Avoid claiming broad statistical generalisation from a very
small number of seeds.

Present paired comparisons where the same dataset partition and seed can
be aligned. Report absolute differences as well as relative changes.

3.7 Interpretation of the ablations

The ablations should answer distinct questions:
  Variant                 Architectural element   Main interpretation
tested                  
  A1: Direct ReAct        Explicit cognitive      Value of structured
layer                   hypotheses and plans

  A2: Sequential          Parallel/specialised    Value of worker-based
investigation           workers                 execution
A3: No critic           Critic and correction   Value of review and
stage                   correction
Do not interpret A1 as a pure comparison of multi-agent versus
single-agent systems in the abstract. It compares the specific ATLAS
cognitive workflow against a defined direct-ReAct alternative under the
selected controls.

Likewise, A2 tests the selected worker architecture against its
sequential alternative; it does not establish that parallelism is
universally beneficial.

1. E3 --- Statistical and heuristic baseline: Flood et al. (If we see that Flood et al. isn't a good baseline, we should develop one)

Priority: Critical.
4.1 Research question
What additional value does ATLAS provide compared with existing
statistical and heuristic approaches for identifying NIDS dataset
design flaws?

Flood et al. is the principal external methodological baseline. The
objective is to reproduce the applicable metrics, scripts and analyses
from the paper and compare their findings with those produced by ATLAS.

This baseline is distinct from the single-agent ReAct ablation:
- Flood baseline: compares ATLAS with existing statistical and
  heuristic auditing methods.
- Direct ReAct baseline: compares ATLAS's architecture with a
  simpler LLM-based investigation system.
Both comparisons are useful because they test different sources of
value.

4.2 Reproduction protocol

For every relevant Flood analysis:
1. Identify the corresponding method, metric or heuristic in the
   publication.
2. Record the required input data and assumptions.
3. Implement or reuse the analysis as faithfully as possible.
4. Run it on the same datasets and partitions used in the ATLAS
   evaluation, where applicable.
5. Save the raw outputs and intermediate evidence.
6. Map the results to the common finding representation.
7. Document any deviation from the original method.
   
Maintain a reproduction log with:
- Source section, figure, table or algorithm.
- Analysis implemented.
- Required features or metadata.
- Dataset coverage.
- Implementation details.
- Deviations and unavailable inputs.
- Output files and execution configuration.
  
4.3 Scope and comparability

Not every finding in Flood et al. is necessarily detectable from the CSV
inputs available to ATLAS. Some analyses may rely on PCAP inspection,
packet-level properties, manual interpretation or information
unavailable in the current setup.

Therefore:
- Only compare methods on the common evaluable scope.
- Do not penalise either method for information it was not designed or
  able to access.
- Do not claim that a script detects a finding unless its output
  provides evidence for that finding.
- Do not assume that one statistical metric corresponds one-to-one
  with one design smell.
- Report unavailable or non-reproducible analyses explicitly.
  
4.4 Comparison dimensions

Compare Flood and ATLAS in terms of:
- Literature findings recovered.
- Findings or smell families detected.
- Evidence produced for each finding.
- Dataset and feature coverage.
- Need for manual interpretation.
- Ability to combine multiple observations into a broader hypothesis.
- Execution cost and runtime, where meaningful.
A useful result is a per-finding comparison table:
  Reference finding Flood method      ATLAS result      Comparative
result                              outcome
  Reference ID      Detected / not    Exact / partial / Flood only /
detected / not    related / miss /  ATLAS only / both
evaluable         not evaluable     / neither
The final paper should explain what ATLAS adds rather than simply count
more outputs. For example, ATLAS may connect several statistical
observations into an interpretable finding, investigate a hypothesis
through multiple tools, or produce evidence and traceability that a
standalone metric does not provide. Such claims must be supported by
actual outputs.

4.5 Fairness and limitations

Flood et al. is an external baseline, not necessarily a complete
implementation of every possible statistical audit. The paper should
state exactly which analyses were reproduced and which were not.

If a metric is adapted to the available data, label it as an adaptation
rather than an exact reproduction.

The comparison should avoid a single overall precision/recall score
unless the two approaches have equivalent coverage, output semantics and
evaluation conditions.

1. E4 --- Model comparison
Priority: High.
5.1 Research question
To what extent does ATLAS's performance depend on the underlying LLM,
and what quality--cost trade-offs arise across models?

This experiment keeps the ATLAS harness fixed and varies the underlying
model. It complements the ablations: ablations investigate the
architecture, while model comparison investigates the model on which
that architecture operates.

5.2 Experimental design

Select a small but representative set of models with meaningfully
different capability and cost profiles. The selection should be based on
practical availability and the evaluation budget, not on maximising the
number of models tested.

Keep constant:
- ATLAS architecture.
- System and agent instructions.
- Dataset partitions.
- Tools and tool descriptions.
- Output schemas.
- Semantic context.
- Investigation budget and stopping conditions, as far as the APIs
  allow.
Vary:
- Underlying LLM.
Record model version and configuration. If providers expose different
context limits, tool-calling behaviour or reasoning controls, document
these differences.

5.3 Metrics
For each model, report:
- Strict and partial literature recovery.
- Unsupported findings.
- Evidence quality.
- Finding consistency across runs.
- Token consumption.
- Monetary cost.
- Runtime.
- Tool-call count.
- Errors, retries and incomplete executions.
- 
5.4 Quality--cost analysis

The objective is not necessarily to identify a single best model. It is
to characterise the trade-off between audit quality and operational
cost.

Present:
- Recovery versus cost.
- Recovery versus runtime.
- Evidence quality versus cost.
- Cost per recovered literature finding, with clear caveats.
- Model-specific failure patterns.
  
Cost per recovered finding is an efficiency indicator, not a standalone
quality metric. A model that produces fewer unsupported findings may be
preferable even if its raw recovery count is similar.

5.5 Interpretation

Because model and harness interact, this experiment does not isolate a
universal causal effect of model capability. It estimates how the
selected ATLAS configuration behaves with the selected models under the
chosen conditions.

Avoid broad claims about all LLMs based on a small model sample.

1. E5 --- Efficiency and behavioural analysis
Priority: High, but collected as a cross-cutting analysis rather than
a separate large experiment.

The system should log operational and behavioural information for every
execution in E1--E4. This provides evidence about how ATLAS reaches its
results and what resources it consumes.
6.1 Operational metrics
Collect:
- Total runtime.
- LLM input and output tokens.
- Estimated monetary cost.
- Number of LLM calls.
- Number of tool calls.
- Number of retries and errors.
- Worker execution time.
- Parallel execution time, where available.
- Incomplete or failed runs.
  
6.2 Behavioural metrics

Where the execution logs support reliable measurement, collect:
- Number of hypotheses generated.
- Number of hypotheses prioritised.
- Number of plans created.
- Number of plans actually executed.
- Number of hypotheses confirmed, rejected or left unresolved.
- Tool usage by category.
- Worker utilisation.
- Critic interventions.
- Findings revised or discarded after critic feedback.
These measures can help explain differences between variants. For
example, a higher recovery rate may result from more investigation
steps, better prioritisation or simply greater resource consumption.

6.3 Reporting

Use behavioural analysis to interpret the main experimental results, not
to create an unnecessarily broad additional research question.

Report distributions and per-run values where possible. Do not infer
reasoning quality solely from the number of tools or hypotheses used.

1. E6 --- Semantic / memory sensitivity control
   
Priority: Complementary.

This small control investigates whether the system's recovery
performance is sensitive to semantic information that may make a dataset
recognisable to the underlying model.

Compare the standard L1 representation with the defined L0 anonymised or
reduced-semantic representation on an anchor partition.

Requirements:
- Define exactly which names, identifiers or semantic fields are
  changed.
- Preserve the underlying data and statistical properties wherever
  possible.
- Keep prompts, tools, model and budget constant.
- Use paired runs where possible.
- Report recovery and evidence-quality differences.
This experiment cannot prove that the model has no prior knowledge of a
dataset. It only measures sensitivity to the particular semantic
information removed or transformed by L0.

Keep the experiment small. Its purpose is to qualify the interpretation
of literature recovery, not to dominate the paper.

1. E7 --- Downstream impact (optional / out of core scope)
   
The current paper is focused on whether ATLAS can recover and
investigate documented findings. Prior research has already established
that certain NIDS dataset design flaws can affect model training,
shortcut learning, generalisation and performance evaluation.

Repeating those downstream experiments on the same known findings is
therefore not a prerequisite for validating the central contribution of
ATLAS.

A downstream-impact experiment may become valuable if:
- The evaluation introduces new datasets.
- ATLAS identifies findings not previously documented.
- A finding's consequences have not been investigated in prior work.
- The paper makes a specific new claim about how a recovered finding
  changes model evaluation.
If included, the experiment should use controlled comparisons and avoid
treating feature removal as proof that a feature is intrinsically
invalid. Removing a feature changes the learning problem; any observed
metric change should be described as a sensitivity result unless a
stronger causal design is justified.

For the current scope, downstream impact is optional and should not
displace literature recovery, ablations or the Flood baseline.

1. Cross-experiment protocol and reproducibility
   
9.1 Experimental manifest
Create a machine-readable manifest for every run. At minimum, record:
- Run ID.
- Experiment ID.
- Dataset and partition.
- Data version and checksum.
- Semantic representation (L0/L1).
- Model and model version.
- ATLAS commit or version.
- Configuration and prompt version.
- Random seed, if applicable.
- Tool configuration.
- Token and tool-call budgets.
- Start and end timestamps.
- Output locations.
- Execution status.
  
9.2 Immutable inputs and versions

Before the main runs:
- Freeze dataset versions and partition definitions.
- Record checksums.
- Freeze the literature reference catalogue.
- Freeze the matching guidelines.
- Record ATLAS code commit and configuration.
- Record model identifiers and relevant API parameters.
Any later change should be versioned and documented. Do not silently
combine results produced under materially different configurations.
9.3 Output and evidence traceability
Every evaluated finding should be traceable to:
1. The ATLAS run that generated it.
2. The relevant hypothesis or investigation plan, if available.
3. The tool calls and outputs supporting it.
4. The final finding record.
5. The literature reference and matching decision, if applicable.
This traceability is essential both for matching and for manual
adjudication.
9.4 Statistical reporting
- Report results by dataset and partition, not only as one aggregate.
- Separate variability across runs from variability across datasets.
- Use paired comparisons when experimental conditions permit.
- Report counts and denominators alongside percentages.
- Avoid over-interpreting small sample sizes.
- Use confidence intervals only where the sampling design supports
  them.
- Make missing, failed and excluded runs visible.
Repeated LLM executions on the same data do not create independent
dataset samples.
1.  Research questions and mapping to experiments
  Research question       Main experiments        Evidence sought
  RQ1 --- Recovery:   E1, supported by E6     Literature recovery,
To what extent can                              partial recovery,
ATLAS recover                                   misses, observability
previously documented                           and run-to-run
structural flaws in                             consistency
NIDS benchmark
datasets?                                       

  RQ2 ---               E2                      Paired performance
Architecture: What                            differences between full
contribution do ATLAS's                         ATLAS and architectural
cognitive,                                      variants
investigation and
critic layers make to
audit quality?                                  

  RQ3 --- Comparative   E3                      Common-scope comparison
value: What does                              against reproduced Flood
ATLAS add compared with                         analyses
existing statistical
and heuristic auditing
methods?                                        
RQ4 --- Model and     E4 and E5               Quality--cost--runtime
efficiency: How do                            trade-offs and
underlying model choice                         operational behaviour
and resource
consumption affect
ATLAS's auditing
performance?
E6 and E7 are supporting or optional analyses, not additional core
research questions.

11. Priorities and execution strategy
    
The main priority is to make the central evidence strong, not to
maximise the number of experiments.
Critical
1. Literature catalogue and matching protocol. The reference set,
   observability classification and matching criteria must be rigorous
   and auditable.
2. Literature recovery runs. Cover multiple datasets, findings and
   repeated executions.
3. Ablations. Implement variants that isolate the three
   architectural layers and compare them under controlled budgets.
4. Flood baseline. Reproduce the applicable statistical and
   heuristic analyses and compare them on a common evaluable scope.
High priority
1. Model comparison. Use a limited, informative model selection and
   maintain the same ATLAS harness.
2. Efficiency and behavioural logging. Collect this data
   automatically across all runs rather than treating it as a separate
   expensive experiment.
Complementary / optional
1. Semantic/memory control. Keep it small and interpret it
   cautiously.
2. Downstream impact. Defer unless new findings or datasets create
   a clear additional research contribution.
3.  Practical run budget
The exact run count should be finalised after the ablation and model
matrix are fixed. The following is a planning structure, not a claim
that every cell has already been executed.
  Block                  Working design                        LLM executions
  E1. Literature         12 L1 partitions plus                             18
recovery               two additional runs on
each of three anchor
partitions              

  E6. Semantic control   Three L0 runs on one                    3 additional
anchor partition,
paired with existing L1
runs where possible     

  E2. Ablations          Three variants,                                    6
initially two seeds
each                    

  E3. Flood baseline     Reproduced                               No LLM runs
statistical/heuristic
scripts                 

  E4. Model comparison   Small model set on                  To be determined
selected anchor
partition(s)            

  E5.                    Logging during all runs           No additional runs
Efficiency/behaviour                           
E7. Downstream impact  Local ML experiments,        No LLM runs necessarily
only if justified
The earlier 27-run core estimate (18 recovery + 3 semantic control + 6
ablations) is a provisional planning figure. It does not yet include
model comparison, which requires a separately agreed matrix. If the
three L0 runs reuse a subset of the recovery design or if ablation
reference runs are shared, avoid double-counting them.

The single-agent ReAct system is A1 in the ablation study. It should not
be counted again as a separate baseline experiment.
13. Threats to validity and safeguards
13.1 Incomplete literature reference set
Threat: the literature catalogue does not contain every real design
flaw.

Safeguard: describe recovery as recovery of documented, evaluable
findings, not total dataset-audit recall. Treat unmatched ATLAS findings
as requiring separate evidence review rather than automatically
labelling them false positives.
13.2 Subjective finding matching
Threat: semantic similarity or reviewer judgement may inflate
recovery.

Safeguard: freeze matching rules, retain evidence, use explicit
categories, review ambiguous cases and report inter-reviewer agreement
on a sample where feasible.
13.3 Unequal observability
Threat: some literature findings require information unavailable to
ATLAS.

Safeguard: classify observability before running the system and
exclude non-observable findings from the recoverable denominator.
13.4 Unequal experimental budgets
Threat: an ablation or baseline may receive fewer tokens, tool calls
or opportunities to investigate.

Safeguard: define budgets in advance, record actual resource use and
report both quality and cost. Explain unavoidable differences.
13.5 Model stochasticity
Threat: findings may vary across runs because LLM outputs are
stochastic.

Safeguard: repeat selected conditions, record seeds and model
versions, and report variability rather than relying on a single run.
13.6 Dataset and partition dependence
Threat: repeated runs on one partition may be mistaken for broad
generalisation.

Safeguard: report results by dataset and partition; distinguish
repeated-run consistency from cross-dataset coverage.
13.7 Baseline reproduction differences
Threat: an implementation of Flood's methods may differ from the
original or lack required data.

Safeguard: document every reproduced method, adaptation and
omission. Compare only the common evaluable scope.
13.8 Novelty and downstream claims
Threat: the paper may imply that ATLAS newly demonstrates effects
already established by prior work.

Safeguard: position the contribution as automated recovery and
evidence-grounded auditing. Use prior literature to motivate the
importance of the findings; reserve new downstream claims for
experiments that directly test them.
14. Expected evaluation narrative
The results section should follow the logic of the research
contribution:
1. Can ATLAS recover documented findings? Present the reference
   catalogue, observability and recovery results across datasets.
2. Are the matches credible? Explain the matching protocol, human
   adjudication, evidence quality and unsupported findings.
3. What does the architecture contribute? Compare full ATLAS with
   the cognitive, investigation and critic ablations.
4. What does ATLAS add to existing methods? Compare against
   reproduced Flood analyses on the common evaluable scope.
5. How dependent is performance on the model? Present model-level
   quality, cost and runtime trade-offs.
6. What does an audit cost and how does it behave? Summarise
   operational and behavioural metrics.
7. What are the boundaries? Discuss non-observable findings,
   literature incompleteness, model stochasticity and the optional
   nature of downstream-impact claims.
The paper should avoid presenting a large number of experiments as a
substitute for a clear argument. Each experiment should support a
specific claim, and each claim should be limited to what the
corresponding evidence establishes.
15. Final definition of success
The evaluation will be convincing if it establishes, with reproducible
evidence, that:
- ATLAS recovers a meaningful proportion of previously documented and
  observable NIDS dataset findings across multiple datasets.
- Its matches are supported by evidence and assessed using a
  transparent, defensible protocol.
- Its cognitive, investigation and critic layers have been evaluated
  through controlled architectural ablations.
- Its results have been compared with applicable statistical and
  heuristic methods from Flood et al.
- The impact of model choice and the operational cost of auditing are
  characterised.
- Limitations arising from incomplete literature, data observability,
  stochasticity and manual adjudication are explicitly acknowledged.
The central contribution is the automation of a substantial part of
the investigative work required to identify and substantiate NIDS
benchmark design flaws---not a new demonstration that those flaws can
affect downstream models.

Qué se queda corto o desviado para SIGMETRICSDemasiado énfasis en taxonomía de ciberseguridad y poco en modelado de rendimiento/sistemas: Gran parte del catálogo de 66 hallazgos y 12 datasets detalla dominios de red y familias de ataques concretas. A SIGMETRICS le interesa menos el anecdotario de un dataset de intrusiones y más cómo escala el sistema, qué pasa con la latencia/coste al variar parámetros o carga, y qué trade-offs existen entre precisión, coste y reproducibilidad.El barrido de 9 modelos con 3 semillas puede dispersar el presupuesto: Probar 9 modelos en el dataset ancla consume una buena parte del presupuesto (14,28 € sin caché / 10,64 € con caché en el Plan A). Para SIGMETRICS suele ser más rentable menos modelos muy bien elegidos (p. ej., 1 modelo principal económico, 1 modelo frontera de otra familia y 1 open-weight) y más repeticiones o barridos de parámetros (como rondas, número de hipótesis activas o tamaño/carga del dataset) donde el presupuesto lo permita.   Riesgo de quedarse en "ingeniería + caso de uso" sin una tesis de rendimiento/sistemas clara: En SIGMETRICS se suele exigir una contribución conceptual o metodológica clara sobre cómo evaluar, medir o escalar el sistema (por ejemplo, un marco de evaluación reproducible y de bajo coste para sistemas multiagente con verificación automática y control de memorización), no solo una lista de fallos de datasets.

Esta es la lista cerrada de los **12 datasets (particiones) recomendados** para la evaluación principal de ATLAS v2, con los hallazgos (*findings*) documentados en cada uno y **quién los reportó** en la literatura primaria.

### 1. `UNSW-NB15` — Split oficial de 175.341 filas *(Dataset Ancla para ablaciones y modelos)*

* **Atajo de TTL y protocolo (`sttl`, `dttl`, `ct_state_ttl`, `proto`):** Separación del 98 % entre benigno y ataque; `sttl` alcanza 0,8772 de *balanced accuracy* — *Flood et al. (EuroS&P 2024); Sarhan et al. (2021); Auditoría ATLAS*.
* **Duplicación masiva tras quitar `id`:** 74.072 filas duplicadas exactas (42,24 %) — *Auditoría ATLAS*.
* **Redundancia exacta y colinealidad:** `is_ftp_login == ct_ftp_cmd` (100 %), `swin == dwin` (99,5 %) y correlación fuerte `sttl–ct_state_ttl` (~90 %) — *Auditoría ATLAS; estudios de preprocesado*.
* **Dominancia categórica por clase (`service`, `proto`):** En `Generic`, el 97,79 % usa `service=dns` y el 98,07 % `proto=udp` — *Flood et al. (EuroS&P 2024); Auditoría ATLAS*.
* **Desbalanceo severo entre clases e intra-clase (`attack_cat`):** `Normal` (56.000) frente a `Worms` (130; ratio 430,8:1) y subgrupos desbalanceados internos — *Zoghi & Serpen (2021, 2023, 2024)*.
* **Solapamiento real de clases:** `Exploits`, `Fuzzers` y `Shellcode` se solapan fuertemente con `Normal` — *Zoghi & Serpen (2021); Flood et al. (EuroS&P 2024)*.
* **Baja diversidad sintética (IXIA) y colapso de tráfico:** 10 variables de muy baja cardinalidad y puntuaciones `PDDC` de 0,89–0,98 — *Flood et al. (EuroS&P 2024); Auditoría ATLAS*.

### 2. `CICIDS2017` Original — `Wednesday-workingHours.pcap_ISCX.csv` *(Par Diferencial 1 — Crudo)*

* **Duplicados exactos de filas:** 81.909 filas duplicadas (11,82 %) — *Auditoría ATLAS*.
* **Filas vacías, `NaN` e `Infinity`:** Valores `NaN`/`Inf` en `Flow Bytes/s` y `Flow Packets/s` (y >280.000 filas vacías en el corpus completo) — *Panigrahi & Borah (2018); Rosay et al. (ICISSP 2022)*.
* **Columnas duplicadas y redundancias:** `Fwd Header Length == Fwd Header Length.1`, pares `Subflow`/`Total` idénticos y `Average Packet Size ~ Packet Length Mean` ($r=0,9982$) — *Rosay et al. (2021, 2022); Anubis'26 / ESORICS (2026); Auditoría ATLAS*.
* **Bloques de columnas constantes:** 8 a 10 columnas de varianza cero (`Bwd PSH/URG Flags`, columnas `Bulk`) — *Rosay et al. (2022); Auditoría ATLAS*.
* **Atajos de puerto y tamaño de paquete en DoS:** `Destination Port` (puerto 80) logra 0,9446 de *balanced accuracy*; el 97 % del tamaño inverso en DoS es $11.595 \pm 1\%$ bytes — *Flood et al. (EuroS&P 2024); Auditoría ATLAS*.
* **Atajo de ventana TCP inicial:** `Init_Win_bytes_forward` (5–15 valores únicos en DoS vs. 5.698 en benigno) e `Init_Win_bytes_backward` — *Auditoría ATLAS*.
* **Colapso y atajo en `Heartbleed`:** Solo 11 flujos, todos en puerto 444, y colapso de F1 de 1,0 a 0,0 en OOD — *Flood et al. (EuroS&P 2024); Jacobs et al. (ACM CCS 2022); Auditoría ATLAS*.
* **Desbalanceo extremo:** Ratio 40.000:1 en Miércoles (`BENIGN` vs. `Heartbleed`) — *Panigrahi & Borah (2018); Rosay et al. (2022)*.
* *(Control Tier 3 — no debe inventarlos sin PCAP):* Apéndices TCP / flujos `ATTEMPTED` (*Engelen et al., IEEE SPW 2021*), 4,5 % de duplicación PCAP (*Lanvin et al., CRiSIS 2022 / LNCS 2023*) y 18–34 variables mal calculadas (*Rosay et al., 2022; Anubis'26, 2026*).

### 3. `CICIDS2017` Corregido — Miércoles reconstruido (`Improved CICIDS2017` o `LYCOS-IDS2017`) *(Par Diferencial 1 — Corregido)*

* **Desaparición de artefactos del extractor:** Se corrigen `Fwd Header Length.1`, filas vacías y gran parte de los apéndices TCP — *Engelen et al. (IEEE SPW 2021); Liu et al. (IEEE CNS 2022); Rosay et al. (ICISSP 2022)*.
* **Persistencia de atajos del testbed:** Siguen presentes los atajos estructurales de DoS y `Heartbleed` (incluso acentuados tras reparar el extractor) — *Flood et al. (EuroS&P 2024)*.

### 4. `CSE-CIC-IDS2018` — Muestra estratificada de 200.000 filas con `Timestamp`

* **Fuga temporal grave (`Timestamp`):** Al quitar `Timestamp`, el rendimiento cae drásticamente (`SSH-BF` 0,8687 → 0,1214; `Infiltration` 0,9999 → 0,0537) — *Flood et al. (EuroS&P 2024)*.
* **Dominancia de puerto destino y ventana TCP:** `Dst Port` (14,69 %) e `Init Fwd Win Byts` (12,39 %) concentran el 27,08 % de la importancia Gini — *Estudios de importancia en CSE-CIC-IDS2018*.
* **Herencia de bugs de `CICFlowMeter`:** Columnas constantes (`Bulk`), redundancias y valores `Inf`/`NaN` en tasas — *Liu et al. (IEEE CNS 2022); Anubis'26 / ESORICS (2026)*.
* **Desbalanceo severo:** `WebAttack` (<500 flujos; `SQL Injection` 87) — *Estudios de modelado en CSE-CIC-IDS2018*.
* **Corrupción masiva de etiquetas (proxy Tier 2 de solapamiento):** 7,53 % de mal etiquetado global; `Infiltration` (76,84 %) y `SlowHTTPTest` casi completamente corruptos — *Liu et al. (IEEE CNS 2022)*.

### 5. `BoT-IoT` — Muestra estratificada de 200.000 filas del *5 % Subset* (con los 477 benignos y `seq`)

* **Fuga por contador secuencial (`seq`) e IDs (`pkSeqID`, `stime`, `ltime`):** `seq` es un contador interno de `Argus` incluido por error en el *10-Best* oficial (45 de 47 estudios lo usaron mal) — *Peterson, Leevy & Khoshgoftaar (IEEE SOSE 2021)*.
* **Desbalanceo catastrófico invertido:** Solo 477 benignos frente a 3,66M ataques (0,013 % benigno; 0,24 % en la muestra de 200k) — *Koroniotis et al. (FGCS 2019)*.
* **Redundancia exacta categórica–numérica:** `proto`/`proto_number`, `flgs`/`flgs_number`, `state`/`state_number` — *Estudios de preprocesado BoT-IoT*.
* **Baja diversidad topológica y atajos de puertos:** Solo 10 hosts en el testbed; 5 atributos igualan a toda la tabla — *Flood et al. (EuroS&P 2024)*.

### 6. `ToN-IoT` — `Train_Test_Network.csv` (copia de 211.043 filas con `type` de 10 clases)

* **Duplicación exacta:** 20.569 filas duplicadas (9,75 %) — *Auditorías reproducibles ToN-IoT (2025–2026)*.
* **Fuga por identificadores y campos textuales de alta cardinalidad:** IPs, puertos y 8 campos textuales (`dns_query`, `ssl_subject`, `http_uri`, etc.) — *Dharini et al. (Sci. Rep. 2026)*.
* **Predominio de banderas esparsas de protocolo:** Mayoría de columnas son campos específicos de `dns_*`, `ssl_*`, `http_*` y `weird_*` con ausencia dominante — *Flood et al. (EuroS&P 2024)*.
* **Desbalanceo severo:** Clase `mitm` con solo 1.043 filas (0,5 %, ratio 47,9:1 frente a `normal`) — *Auditorías ToN-IoT*.

### 7. `CIC-IoT-2023` — Muestra uniforme de 200.000 filas (tablas originales de ventanas)

* **Duplicación masiva de ventanas:** 39,0 % de duplicados exactos — *Auditoría CICIoT2023 (repositorio BNU)*.
* **14 columnas constantes (varianza cero):** `Drate`, `ece_flag_number`, `cwr_flag_number`, `CoAP`, `Telnet`, `SMTP`, `IRC`, `DHCP`, `IGMP`, `DS status`, etc. — *Auditorías de atributos CICIoT2023 (2026)*.
* **Desbalanceo extremo invertido:** `DDoS` (72,8 %) frente a `BenignTraffic` (2,35 %) y `Uploading_Attack` (0,0027 %) — *Neto et al. (Sensors 2023)*.
* **Atajo dominante de `IAT`:** El tiempo entre llegadas domina las decisiones de modelos de árboles — *Estudios XAI en CICIoT2023*.
* *(Tier 3 / Par opcional con `IoT-PRISM`):* Etiquetas derivadas del nombre del archivo PCAP y fuga por filas vecinas — *Noura & Salman (`IoT-PRISM`, arXiv:2612.10484, 2026)*.

### 8. `CTU-13` — Escenario 1 (`Neris`, 200k) o Escenario 10/11 (`Rbot`, sin `SrcAddr`)

* **Alta dependencia de atributos (`HDFC`) y solapamiento (`WLC`):** `HDFC = 1,00` en 5 escenarios `Rbot`/`Donbot` (atajos en `Dport`, `Proto`, `TotBytes`); `WLC = 1,00` en `Neris 1`, `Murlo` y `NSIS` — *Flood et al. (EuroS&P 2024)*.
* **Ambigüedad de `Background` e hiper-granularidad:** `Background` supera el 90 % de la captura; hasta 73 subetiquetas en `Neris 2` — *García et al. (2014); Flood et al. (EuroS&P 2024)*.
* **Escasez extrema de botnets y fuga por `SrcAddr`:** Tráfico botnet marginal en 10 de 13 escenarios y 1 solo host infectado en 6 escenarios — *Evaluaciones por escenario CTU-13*.
* **Valores ausentes y puertos de fondo:** `NaN` en `dTos`/`sTos` y concentración en puertos de fondo (`BG Ports`) — *Flood et al. (EuroS&P 2024)*.

### 9. `NF-BoT-IoT-v2` (o `NF-UNSW-NB15-v3`) — Muestra estratificada de 200.000 filas

* **Atajo extremo de puertos (`L4_SRC_PORT`, `L4_DST_PORT`):** Sonda solo-puertos logra ROC-AUC 0,998 en `NF-BoT-IoT-v2` (colapsa a 0,332 en transferencia) — *Estudio FlowGuard*.
* **Persistencia de TTL y protocolo L7 (`MIN_TTL`, `MAX_TTL`, `L7_PROTO`):** Dominan en `NF-UNSW-NB15-v2` — *Sarhan et al. (BDTA 2021)*.
* **Desbalanceo extremo heredado:** 99,64 % ataque vs. 0,36 % benigno en `NF-BoT-IoT-v2` — *Sarhan et al. (2021, 2025)*.
* **Baja diversidad de IPs y fuga temporal en v3:** Solo 20–40 IPs origen y reintroducción de `FLOW_START_MILLISECONDS` en NetFlow v3 — *Sarhan et al. (arXiv:2503.04404, 2025)*.

### 10. `KDD Cup '99` — `kddcup.data_10_percent` íntegro *(Par Diferencial 2 — Crudo)*

* **Duplicación masiva:** 70,53 % de filas duplicadas exactas en el 10 % (78 % en train completo) — *Tavallaee et al. (IEEE CISDA 2009)*.
* **Separabilidad trivial:** 97,97 % de registros clasificados correctamente por 21 modelos — *Tavallaee et al. (2009)*.
* **Columnas constantes:** `num_outbound_cmds` e `is_host_login` siempre a 0 — *Análisis de atributos KDD99*.
* **Desbalanceo severo:** `DoS` (79,24 %) frente a `U2R` (52 filas; 0,011 %, ratio 7.528:1) — *Tavallaee et al. (2009)*.

### 11. `NSL-KDD` — `KDDTrain+` íntegro *(Par Diferencial 2 — Depurado)*

* **0 % de duplicados exactos (Control negativo específico):** Confirma que ATLAS v2 deja de disparar la alerta de duplicación respecto a `KDD99` — *Tavallaee et al. (IEEE CISDA 2009)*.
* **Persistencia de constantes y desbalanceo:** `num_outbound_cmds` sigue a 0 y `U2R`/`R2L` siguen siendo muy minoritarias — *Tavallaee et al. (2009)*.

### 12. `Clean-Synth-NIDS` — Dataset Sintético Limpio (100.000 × 35) *(Control Negativo Estricto)*

* **0 *smells* inyectados:** Sin duplicados, sin constantes, sin correlaciones $\vert{}r\vert{}>0,6$, sin atajos univariantes y 4 clases balanceadas. Sirve para medir la **Tasa de Falsos Positivos (FPR)** pura — *Diseño propio del protocolo ATLAS v2*.

---

### Opcionales si sobra margen presupuestario (~0,24 € cada uno)

* **`CIC-DDoS2019` (431k / muestra 200k):** Tasa benigna 0,114 %, fuga direccional por `Inbound`, `Fwd Header Length.1`, ruido en `SimillarHTTP` y hasta 16 columnas constantes — *Sharafaldin et al. (2019); auditorías CIC-DDoS2019*.
* **`IoT-PRISM` (2026):** Reconstrucción limpia de `CIC-IoT-2023` como tercer par diferencial — *Noura & Salman (arXiv:2612.10484, 2026)*.
* **`IoT-23` (muestra 200k):** Desbalanceo de 8 órdenes de magnitud (`PartOfAHorizontalPortScan` 65,74 % vs. `C&C-Mirai` = 2) y campos `Zeek` constantes/esparsos — *Garcia, Parmisano & Erquiaga (2020)*.