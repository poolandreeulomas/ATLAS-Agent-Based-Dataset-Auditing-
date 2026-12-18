====================================================================
## Final Batch Report
====================================================================
Path: Phase 3A Components / Final Batch Report / Review / Report
Hint: Human-facing audit report generated from the Final Updated State.

Final Partition Audit Report for UNSW_NB15_testing-set.csv

## 1. Partition Audit Context

This audit concerns the UNSW_NB15_testing-set.csv partition, which models network traffic without a reliable phenomenon label. The absence of dependable labeling necessitates cautious interpretation of any observed structural regularities, skews, or diversity patterns, as these may not correspond to meaningful or stable phenomena. No explicit expected properties were provided for this partition, increasing the challenge of distinguishing genuine behavioral signals from dataset artifacts.

The primary audit risks include potential redundancy, artificial determinism, low diversity, suspicious separability, label leakage, and overly perfect patterns. These risks are particularly salient given the partition’s unlabeled nature, which complicates verification of structural signals and shortcut risks. The investigation guidance emphasized prioritizing informative evidence, avoiding trivial confirmations, revising hypotheses as new evidence emerged, and identifying meaningful artifacts without relying on phenomenon-specific assumptions.

The intended behavioral scenario is network traffic modeling within the CICIDS2017 dataset context, which includes benign and multiple attack types across enterprise network flows. While the broader dataset contains labeled multi-class traffic, this partition’s lack of reliable labels means that unexpected structural artifacts may indicate dataset construction issues, feature engineering artifacts, shortcut opportunities, or labeling inconsistencies rather than genuine network behavior.

## 2. Executive Summary

This audit examined structural risks in the UNSW_NB15_testing-set.csv partition, focusing on redundancy, shortcut-like signals, and class-conditioned structural variation in an unlabeled network traffic context. The most critical finding is the presence of strong dependency pairs and substantial structural redundancy, especially around FTP-related features (is_ftp_login, ct_ftp_cmd) and traffic-count or byte-loss features (dpkts, dbytes, sbytes, dloss, sloss). These dependencies suggest potential shortcut risks, although direct shortcut verification was blocked by insufficient class-wise data, leaving the exact nature of these dependencies unresolved.

Complementing this, low-cardinality proxy-like features such as is_sm_ips_ports exhibit near-constant, low-entropy behavior consistent with label proxies or shortcuts, but again, direct confirmation is lacking due to operational constraints. Timing and state-related features (sttl, ct_state_ttl, dload) show strong class-conditioned structural variation, indicating meaningful heterogeneity that could influence modeling, though their role as shortcuts versus stable signals remains uncertain.

Additional findings highlight a layered structural complexity combining discrete proxies and numeric dependencies, which may create redundancy and surrogate behavior complicating feature selection and interpretation. Less investigated but relevant observations include near-perfect correlations among byte and loss features, suggesting measurement redundancy or deterministic transformations.

Overall, the partition exhibits a complex structural substrate with multiple overlapping signals that could materially affect modeling outcomes through shortcut learning, redundancy-induced bias, or unstable generalization. However, the inability to perform direct shortcut verification and the unresolved causal mechanisms behind dependencies limit confidence in fully characterizing these risks.

Given these factors, modeling should proceed with caution. Further targeted auditing to resolve shortcut verification, clarify the nature of dependencies, and validate proxy-like features is recommended before deploying models trained on this partition.

## 3. Most Important Investigated Findings

Finding 1: Strong Dependency Pairs and Structural Redundancy  
Impact: 75/100 (High)  
Confidence: 70/100 (Strong)  

The audit uncovered multiple unusually strong dependencies and redundant feature pairs concentrated around FTP-related indicators (is_ftp_login, ct_ftp_cmd) and traffic-count, byte-loss, and window-related features (dpkts, dbytes, sbytes, dloss, sloss, swin, dwin, spkts). These features exhibit near-deterministic or tightly constrained relationships, with is_ftp_login and ct_ftp_cmd showing low entropy, dominant-value distributions, and high redundancy. The byte and packet count features also display class separation signals, indicating that some dependencies align with label-relevant variation.

Why it matters: Such redundancy can cause multicollinearity, inflate feature importance, and create shortcut learning opportunities where models rely on artifact correlations rather than genuine network behavior. This risks overfitting and poor generalization, especially in an unlabeled partition where true signal validation is challenging.

Potential modelling implications: Feature selection should carefully consider redundancy clusters to avoid over-representation of correlated features. Regularization strategies may need adjustment to mitigate overfitting. Interpretation of feature importance requires validation against de-correlated subsets to avoid misleading conclusions.

Remaining uncertainties: The causal mechanism behind these dependencies remains unresolved. They could reflect preprocessing or data-generation artifacts, inherent protocol coupling, or leakage-like encoding. Direct shortcut verification was blocked by insufficient class-wise data, preventing confirmation of predictive dominance. The extent to which these dependencies are stable or vary across time or subsets is unknown.

Potential further auditing directions: Conduct targeted shortcut verification with alternative methods that relax class-wise data constraints. Investigate the data generation and preprocessing pipeline to identify artifact sources. Analyze temporal or subset stability of dependency patterns. Explore row-level exception analysis to assess robustness of near-deterministic relationships.

Finding 2: Label-Related Low-Cardinality Proxy Risk Concentrated in is_sm_ips_ports  
Impact: 60/100 (Moderate)  
Confidence: 45/100 (Moderate)  

The feature is_sm_ips_ports consistently exhibits low cardinality, low entropy, and dominant-value behavior, suggesting it functions as a label-like proxy or shortcut-sensitive signal. While label and Label_bin are referenced as label-related low-cardinality features, they could not be directly verified due to operational constraints.

Why it matters: Proxy-like features can enable shortcut learning, where models exploit trivial separability rather than meaningful behavioral distinctions. This risks inflated performance metrics and poor generalization to unseen data.

Potential modelling implications: Models should be evaluated for reliance on is_sm_ips_ports to avoid overfitting to proxy signals. Feature engineering or selection may consider excluding or transforming such proxies. Evaluation protocols should include robustness checks against proxy-driven shortcuts.

Remaining uncertainties: It is unclear whether label and Label_bin share similar proxy behavior or if the effect is confined to is_sm_ips_ports. Direct shortcut confirmation was blocked, so the degree of deterministic separability remains unknown.

Potential further auditing directions: Develop verification methods compatible with non-numeric or restricted features to assess label and Label_bin. Attempt shortcut testing for is_sm_ips_ports under relaxed class-count constraints. Explore interactions between proxy features and other dataset signals.

Finding 3: Class-Conditioned Structural Variation in Timing and Load Features (sttl, ct_state_ttl, dload)  
Impact: 55/100 (Moderate)  
Confidence: 60/100 (Moderate)  

Features sttl and ct_state_ttl show low entropy, near-constant behavior, and high class separation, indicating stable class-conditioned structural patterns. dload exhibits class-separated variance imbalance, suggesting distributional skew. The feature id remains unverified locally.

Why it matters: Class-conditioned structural variation can provide meaningful signals for classification or anomaly detection. However, if these patterns reflect shortcuts or leakage, models may overfit to spurious correlations.

Potential modelling implications: These features may be valuable for modeling if their structural variation corresponds to genuine network behavior. However, caution is warranted to avoid shortcut exploitation. Feature validation and robustness testing are advised.

Remaining uncertainties: The stability of these patterns across time or network conditions is unknown. Direct shortcut verification was blocked, leaving open whether these features act as deterministic shortcuts or meaningful signals. The role of id remains unresolved.

Potential further auditing directions: Perform temporal and subset stability analyses. Attempt shortcut verification with alternative approaches. Investigate id through alternative validation pathways.

Finding 4: Low-Cardinality Multivalued Features Carry Weak but Coherent Structural Signals  
Impact: 50/100 (Moderate)  
Confidence: 55/100 (Moderate)  

Features such as ct_ftp_cmd, is_ftp_login, dttl, and ct_state_ttl exhibit low entropy, dominant-value distributions, and some class-conditioned separation. However, direct shortcut leverage remains unconfirmed, and some signals may be redundant rather than independently informative.

Why it matters: These weak signals may contribute to model performance but also risk redundancy and shortcut learning if not properly understood. Their overlapping nature complicates feature interpretation.

Potential modelling implications: Feature selection should consider redundancy and potential surrogate behavior. Models may benefit from dimensionality reduction or regularization to mitigate overfitting.

Remaining uncertainties: The independent contribution of these features is unclear. Shortcut verification was blocked, limiting understanding of their predictive leverage.

Potential further auditing directions: Explore interactions among these features. Attempt shortcut verification with relaxed constraints. Assess redundancy through advanced dependency analyses.

Finding 5: Layered Structure Combining Low-Cardinality Proxies and Strong Numeric Dependencies  
Impact: 65/100 (High)  
Confidence: 50/100 (Moderate)  

Evidence supports a layered structural complexity where low-cardinality proxy-like features coexist with strongly redundant numeric dependency pairs. This creates redundancy and possible surrogate behavior, complicating feature selection and interpretation.

Why it matters: Such layered structure can amplify shortcut risks and bias model learning toward artifact-driven signals rather than genuine network behavior.

Potential modelling implications: Feature engineering should address both discrete proxies and numeric dependencies to avoid over-representation. Dimensionality reduction and careful validation are critical.

Remaining uncertainties: It is unresolved whether these layers arise from overlapping or distinct generative processes. Direct shortcut confirmation remains incomplete.

Potential further auditing directions: Investigate generative mechanisms underlying these layers. Complete shortcut testing for proxy features. Analyze feature interactions and redundancy patterns.

Finding 6: Class-Conditioned Structural Variation in Timing Features with Supporting Signal from dload  
Impact: 55/100 (Moderate)  
Confidence: 60/100 (Moderate)  

Timing features sttl and ct_state_ttl, supported by dload, show strong class-conditioned structural variation marked by low entropy and high class separation. However, available checks do not distinguish stable state structure from shortcut-like separability.

Why it matters: These features may encode meaningful network timing behavior or act as shortcuts, affecting model generalization and interpretability.

Potential modelling implications: Models may leverage these features for improved detection if signals are genuine. However, risk of shortcut exploitation necessitates robustness evaluation.

Remaining uncertainties: Stability under varying network loads and configurations is unknown. Shortcut verification was blocked.

Potential further auditing directions: Decompose timing features for finer-grained analysis. Test stability across network conditions. Attempt alternative shortcut verification.

Finding 7: Low-Diversity Concern Concentrated in is_sm_ips_ports  
Impact: 60/100 (Moderate)  
Confidence: 50/100 (Moderate)  

The feature is_sm_ips_ports shows near-constant, low-entropy, and locally concentrated behavior consistent with proxy-like or shortcut-like structure. Label and Label_bin remain operationally blocked from direct verification.

Why it matters: Low diversity in proxy features can lead to trivial separability and shortcut learning, undermining model robustness.

Potential modelling implications: Consider excluding or transforming is_sm_ips_ports to mitigate shortcut risk. Evaluate model sensitivity to this feature.

Remaining uncertainties: Causal linkage to target labels is unestablished. Direct shortcut confirmation is lacking.

Potential further auditing directions: Investigate derivational relationships with labels. Attempt shortcut verification under relaxed constraints. Explore alternative features for class information.

## 4. Additional Findings And Open Risks

Finding: Near-Perfect Correlations Among Byte and Loss Features  
Impact: 40/100 (Limited)  
Confidence: 30/100 (Early Evidence)  

Strong correlations near or equal to 1 between features such as dbytes and dloss or sbytes and sloss suggest measurement redundancy or deterministic transformations rather than independent signals.

Why it emerged: These correlations likely arise from feature engineering or measurement processes that produce overlapping or derived features.

Potential implications: Redundancy may inflate feature importance, reduce model robustness, and complicate interpretation.

Why more investigation may be needed: Clarifying the origin of these redundancies can inform feature selection and preprocessing strategies to improve model performance.

Potential modelling implications: Consider consolidating or removing redundant features. Evaluate impact on model stability.

Potential further auditing directions: Trace feature derivation pipelines. Analyze impact of redundancy on model outcomes.

Finding: Representation-Sensitive Substrate Combining Low Cardinality and Strong Dependencies  
Impact: 45/100 (Limited)  
Confidence: 25/100 (Early Evidence)  

The combination of low cardinality features and strong dependency pairs suggests a representation-sensitive substrate where some signals may be locally meaningful but not fully explanatory of the global data structure.

Why it emerged: Overlapping structural patterns create complexity in interpreting feature informativeness.

Potential implications: Models may exploit localized signals that do not generalize, risking overfitting.

Why more investigation may be needed: Disentangling stable global signals from localized artifacts is critical for robust modeling.

Potential modelling implications: Develop feature selection and validation methods sensitive to representation nuances.

Potential further auditing directions: Explore global versus local signal stability. Investigate latent factors reconciling overlapping structures.

Finding: Overlapping Competing Structural Framings Suggest Multiple Interpretations  
Impact: 40/100 (Limited)  
Confidence: 30/100 (Early Evidence)  

Observed structural patterns may reflect a mixture of stable dependency-backed regularities and overlapping competing framings, suggesting multiple partially compatible interpretations should be maintained.

Why it emerged: Complex dataset structure resists singular explanatory models.

Potential implications: Modeling approaches should preserve ambiguity and avoid premature conclusions.

Why more investigation may be needed: Understanding latent variables or hidden factors could improve interpretability.

Potential modelling implications: Employ methods that accommodate multiple structural hypotheses.

Potential further auditing directions: Investigate latent variable models. Develop methods to preserve ambiguity while extracting insights.

## 5. Cross-Finding Interpretation

The findings collectively reveal a complex structural landscape in the UNSW_NB15_testing-set.csv partition characterized by overlapping layers of redundancy, proxy-like features, and class-conditioned structural variation. The strong dependency pairs centered on FTP-related and traffic-count features coexist with low-cardinality proxies such as is_sm_ips_ports, creating a substrate where surrogate and redundant signals may amplify shortcut learning risks.

Timing and state-related features add another dimension of class-conditioned heterogeneity, which may represent meaningful network behavior or shortcut-like separability. The inability to perform direct shortcut verification across these layers leaves open whether these signals reflect genuine protocol structure, dataset artifacts, or a mixture.

Additional observations of near-perfect correlations among byte and loss features and the presence of representation-sensitive localized signals further complicate the interpretive picture. These overlapping findings suggest that multiple generative processes or artifact mechanisms may underlie the observed structure, increasing the risk that models trained on this partition could exploit shortcuts or overfit to artifacts.

Together, these findings elevate the overall modelling risk beyond the sum of individual impacts, as redundancy and proxy behavior can interact to create complex shortcut pathways. The unresolved causal mechanisms and blocked shortcut verification amplify uncertainty, underscoring the need for cautious modeling and further targeted auditing.

## 6. Remaining Audit Gaps

Key uncertainties remain around the causal origins and stability of the strong dependency pairs and proxy-like features. The primary gaps include:

- Direct shortcut verification for the strongest candidates (is_ftp_login, ct_ftp_cmd, is_sm_ips_ports, sttl, ct_state_ttl, dload) remains incomplete due to insufficient class-wise data, limiting confirmation of deterministic or near-deterministic predictive leverage.

- The mechanism behind observed dependencies is unresolved: whether they arise from dataset construction artifacts, inherent protocol coupling, or leakage-like encoding.

- Stability of class-conditioned structural variation across temporal partitions, network load scenarios, or configuration changes is unverified.

- The operational status and shortcut potential of label and Label_bin remain unconfirmed due to numeric-feature validation constraints.

- The role and validation of the id feature remain unaddressed locally.

- The impact of near-perfect correlations among byte and loss features on model robustness and interpretability requires further exploration.

Prioritizing these gaps by expected impact and feasibility suggests focusing first on completing shortcut verification for key features using alternative methods, followed by causal mechanism analysis and stability assessments. Addressing these gaps would materially improve confidence in the partition’s structural characterization and modeling readiness.

## 7. Auditor Recommendation

Recommendation: Model With Caution

Justification: The audit reveals substantial structural redundancy, proxy-like features, and class-conditioned variation that collectively pose significant shortcut learning and overfitting risks. While these findings are supported by strong and moderate confidence evidence, critical uncertainties remain unresolved due to blocked shortcut verification and ambiguous causal mechanisms. The partition’s unlabeled nature further complicates interpretation and validation.

Modeling should proceed cautiously, with explicit attention to feature selection, regularization, and robustness evaluation to mitigate shortcut exploitation. Researchers should avoid assuming that observed structural signals represent stable, meaningful network behavior without further validation.

The recommendation would change to Ready For Modeling if direct shortcut verification confirms the absence of deterministic shortcuts or if causal analyses establish that dependencies reflect genuine protocol structure rather than artifacts. Conversely, discovery of confirmed shortcuts or leakage would necessitate Additional Auditing Recommended or data remediation.

In summary, the partition contains valuable but complex structural signals that require careful handling and further targeted auditing before confident deployment in modeling pipelines.