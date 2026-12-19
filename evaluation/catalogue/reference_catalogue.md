# ATLAS NIDS Dataset Design-Flaw Mini-Benchmark (Frozen v1.1)

- **Status:** `frozen_v1.1_pdf_verified` (`2026-12-19`)
- **Source file:** [reference_catalogue.json](./reference_catalogue.json) (SHA-256: `946af0a2ba67`)
- **Total entries:** **61** (`Tier 1`: 30, `Tier 2`: 16, `Tier 3` out-of-scope: 15)
- **Core evaluable (`D01–D05`, excl. `Tier 3` & `D06` neg. control):** **32** (`S0`: 12, `S1`: 11, `S2`: 9)
- **Extended evaluable (`D07, D08, D09, D11, D12`, excl. `Tier 3`):** **13** (`S0`: 7, `S1`: 3, `S2`: 3)

## Summary by Dataset

| Dataset | Role | Total | Tier 1 | Tier 2 | Tier 3 | S0 | S1 | S2 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `D01` | dev | 9 | 4 | 4 | 1 | 2 | 5 | 1 |
| `D02` | dev | 13 | 7 | 2 | 4 | 6 | 2 | 1 |
| `D03` | control | 3 | 2 | 0 | 1 | 1 | 1 | 0 |
| `D04` | external | 8 | 3 | 4 | 1 | 2 | 1 | 4 |
| `D05` | external | 6 | 2 | 4 | 0 | 1 | 2 | 3 |
| `D06` | control | 1 | 1 | 0 | 0 | 1 | 0 | 0 |
| `D07` | extended | 5 | 3 | 0 | 2 | 2 | 1 | 0 |
| `D08` | extended | 9 | 4 | 1 | 4 | 2 | 1 | 2 |
| `D09` | extended | 3 | 1 | 1 | 1 | 0 | 1 | 1 |
| `D11` | extended | 2 | 2 | 0 | 0 | 2 | 0 | 0 |
| `D12` | control | 2 | 1 | 0 | 1 | 1 | 0 | 0 |

## Entries

| ID | Dataset | Tier | Reasoning | Smell Family | Source | Description |
|---|---|---|---|---|---|---|
| `CAT-D01-001` | `D01` | Tier 1 | `S2` | `highly_dependent_features` | Flood et al. (2024), EuroS&P; Sarhan et al. (2020), arXiv:2011.09144 | TTL and protocol/state features (sttl, dttl, ct_state_ttl, proto) separate benign from attack traffic trivially; TTL inadvertently fingerprints OSes in the testbed. |
| `CAT-D01-002` | `D01` | Tier 1 | `S1` | `unclear_ground_truth` | Flood et al. (2024), EuroS&P | Generic attack class consists predominantly of DNS records with extreme repetitiveness and single-feature separability, despite its cipher-attack definition. |
| `CAT-D01-003` | `D01` | Tier 2 | `S1` | `poor_data_diversity` | Flood et al. (2024), EuroS&P | Reconnaissance flows are heavily dominated by Portmap traffic with very low variation. |
| `CAT-D01-004` | `D01` | Tier 1 | `S0` | `class_imbalance` | Zoghi & Serpen (2021/2023), Security and Privacy | Severe between-class imbalance in official 175,341-row split (Normal=56,000 vs Worms=130). |
| `CAT-D01-005` | `D01` | Tier 2 | `S1` | `wrong_labels` | Zoghi & Serpen (2021/2023), Security and Privacy; Flood et al. (2024), EuroS&P | Substantial feature-space overlap between Normal and attack families Exploits, Fuzzers, and Shellcode (plus 40% shared packet-count combos across Exploits, Shellcode, and Reconnaissance). |
| `CAT-D01-006` | `D01` | Tier 2 | `S1` | `poor_data_diversity` | Zoghi & Serpen (2021/2023), Security and Privacy | Within-class imbalance: individual attack classes (Exploits, Worms, Normal) split into a few large compact clusters and many small subclusters. |
| `CAT-D01-007` | `D01` | Tier 1 | `S1` | `traffic_collapse` | Flood et al. (2024), EuroS&P | High repetitiveness / traffic collapse across synthetic IXIA-generated classes, notably Shellcode (PDD_C=0.97, TC_C=0.95) and Generic (PDD_C=0.98, TC_C=0.92). |
| `CAT-D01-008` | `D01` | Tier 2 | `S0` | `redundant_features` | Zoghi & Serpen (2021/2023), Security and Privacy | High collinearity / non-informativeness: 17 of 41 non-target features are zeroed out by Elastic Net (alpha=0.0003, L1 ratio=0.5). |
| `CAT-D01-009` | `D01` | Tier 3 | `N/A` | `unclear_ground_truth` | Flood et al. (2024), EuroS&P | IXIA PerfectStorm Fuzzers contain dubious routing 'strikes' with no associated CVE, producing flows indistinguishable from benign traffic. |
| `CAT-D02-001` | `D02` | Tier 1 | `S0` | `data_hygiene` | Rosay et al. (2022), ICISSP; Liu et al. (2022), IEEE CNS | NaN, Infinity, and empty-feature rows in CICFlowMeter CSVs (notably rate columns Flow Bytes/s and Flow Packets/s). |
| `CAT-D02-002` | `D02` | Tier 1 | `S0` | `redundant_features` | Rosay et al. (2022), ICISSP | Four exact duplicated feature pairs in original ISCX CSVs: Average Packet Size == Packet Length Mean, Fwd Packet Length Mean == Fwd Segment Size Avg, Bwd Packet Length Mean == Bwd Segment Size Avg, and Fwd Header Length == Fwd Header Length.1. |
| `CAT-D02-003` | `D02` | Tier 1 | `S0` | `poor_data_diversity` | Rosay et al. (2022), ICISSP; Lanvin et al. (2023), CRiSIS/LNCS | Eight always-null (zero-variance) columns in CICIDS2017 CSVs: Bwd PSH Flags, Bwd URG Flags, and all 6 Bulk columns. |
| `CAT-D02-004` | `D02` | Tier 1 | `S0` | `highly_dependent_features` | Flood et al. (2024), EuroS&P; Liu et al. (2022), IEEE CNS; Engelen et al. (2021), IEEE SPW | Destination Port acts as a dominant shortcut in Wednesday DoS/benign separation (port 80). |
| `CAT-D02-005` | `D02` | Tier 1 | `S1` | `poor_data_diversity` | Flood et al. (2024), EuroS&P | DoS attacks target a single default Apache webpage, collapsing total backward packet size around ~11,595 bytes (+/- 1%). |
| `CAT-D02-006` | `D02` | Tier 2 | `S1` | `highly_dependent_features` | Jacobs et al. (2022), ACM CCS; Flood et al. (2024), EuroS&P | Heartbleed (only 11 flows) exhibits extreme unclosed-TCP shortcut on Bwd Packet Length Max (>12k), Bwd IAT Total, and Total Length of Fwd Packets (7920 in 72.7%), causing F1 collapse from 1.0 to 0.0 on OOD flows. |
| `CAT-D02-007` | `D02` | Tier 1 | `S0` | `class_imbalance` | Jacobs et al. (2022), ACM CCS; Engelen et al. (2021), IEEE SPW | Extreme class imbalance in Wednesday CICIDS2017 (BENIGN vs Heartbleed=11, ratio ~40,000:1). |
| `CAT-D02-008` | `D02` | Tier 1 | `S0` | `wrong_labels` | Liu et al. (2022), IEEE CNS | Identical feature vectors across conflicting labels (Wednesday: DoS Hulk / BENIGN = 4,872 conflicting records). |
| `CAT-D02-009` | `D02` | Tier 2 | `S2` | `artificial_diversity` | Rosay et al. (2022), ICISSP | CICFlowMeter protocol-parsing & FIN-split CSV markers (Protocol=0/ports=0, 2-packet FIN flows inconsistently labelled benign vs attack). |
| `CAT-D02-010` | `D02` | Tier 3 | `N/A` | `artificial_diversity` | Engelen et al. (2021), IEEE SPW | TCP appendices caused by premature FIN flow termination (~25.9% of flows; e.g., DoS Hulk 230,124 -> 159,048). |
| `CAT-D02-011` | `D02` | Tier 3 | `N/A` | `artificial_diversity` | Lanvin et al. (2023), CRiSIS/LNCS | PCAP-level packet duplication (3.48% Wed / ~4.5% avg), misordered packets (12,654 Wed), and incoherent SYN-ACK < SYN timestamps. |
| `CAT-D02-012` | `D02` | Tier 3 | `N/A` | `artificial_diversity` | Engelen et al. (2021), IEEE SPW; Liu et al. (2022), IEEE CNS; Flood et al. (2024), EuroS&P | PCAP-level DoS Hulk HTTP Connection:Close bug and >15% TCP retransmission rate (>3% typical bound). |
| `CAT-D02-013` | `D02` | Tier 3 | `N/A` | `artificial_diversity` | Rosay et al. (2022), ICISSP | 34 miscalculated features in original ISCX CSVs (integer division in 11 features, inverted SYN/PSH & FIN/URG flags, double-counted first packet, Init_Win_bytes_backward stores last value). |
| `CAT-D03-001` | `D03` | Tier 1 | `S0` | `data_hygiene` | Engelen et al. (2021), IEEE SPW; Liu et al. (2022), IEEE CNS | Differential negative check: duplicate header Fwd Header Length.1 and invalid extractor columns resolved in Improved CICIDS2017. |
| `CAT-D03-002` | `D03` | Tier 1 | `S1` | `highly_dependent_features` | Flood et al. (2024), EuroS&P; Liu et al. (2022), IEEE CNS | Differential positive check: underlying testbed shortcuts and low scripted diversity persist after fixing the extractor (e.g., Heartbleed TLFP=7920 rises 72.7% -> 100%, DoS BL(C) hits 1.000). |
| `CAT-D03-003` | `D03` | Tier 3 | `N/A` | `artificial_diversity` | Lanvin et al. (2023), CRiSIS/LNCS | Unremediated PCAP-level errors in Engelen's Improved CICIDS2017: misordered packets, 3.48% Wed packet duplication, and SYN-ACK < SYN timestamps. |
| `CAT-D04-001` | `D04` | Tier 2 | `S2` | `order_or_temporal_leakage` | Peterson, Leevy & Khoshgoftaar (2021), IEEE SOSE | seq is an internal monotonically increasing Argus synchronization counter erroneously included in the official 10-Best features (alongside pkSeqID, stime, ltime). |
| `CAT-D04-002` | `D04` | Tier 1 | `S0` | `class_imbalance` | Peterson, Leevy & Khoshgoftaar (2021), IEEE SOSE; Flood et al. (2024), EuroS&P; Sarhan et al. (2020), arXiv:2011.09144 | Catastrophic inverted class imbalance: Full Set has 9,543 Normal vs ~73.36M attacks (~0.013% benign); 5% subset has 477 Normal vs 3.668M attacks. |
| `CAT-D04-003` | `D04` | Tier 2 | `S2` | `highly_dependent_features` | Peterson, Leevy & Khoshgoftaar (2021), IEEE SOSE | Private vs public IP shortcut leakage: 100% of attack traffic uses private IPs in both saddr and daddr, vs only 36% of normal traffic (64% of normal rows trivially separable via public IP). |
| `CAT-D04-004` | `D04` | Tier 2 | `S2` | `data_hygiene` | Peterson, Leevy & Khoshgoftaar (2021), IEEE SOSE | Malformed hexadecimal port values in sport/dport for ICMP records (should be -1 or 0 matching ARP). |
| `CAT-D04-005` | `D04` | Tier 2 | `S2` | `wrong_labels` | Peterson, Leevy & Khoshgoftaar (2021), IEEE SOSE | Mislabeled ARP instances not labeled as Normal traffic. |
| `CAT-D04-006` | `D04` | Tier 1 | `S1` | `redundant_features` | Peterson, Leevy & Khoshgoftaar (2021), IEEE SOSE | Subcategory label collision (DoS and DDoS share identical TCP/UDP/HTTP subcategory values). Note: *_number columns are absent in Full Set. |
| `CAT-D04-007` | `D04` | Tier 1 | `S0` | `highly_dependent_features` | Flood et al. (2024), EuroS&P | Extremely high single-feature efficacy across all 4 attack classes (HDF_C = 0.98–1.00). |
| `CAT-D04-008` | `D04` | Tier 3 | `N/A` | `artificial_diversity` | Flood et al. (2024), EuroS&P | PCAP-level TCP retransmission rate >34% (>3% typical bound) and Theft attack launched against closed ports. |
| `CAT-D05-001` | `D05` | Tier 1 | `S1` | `traffic_collapse` | Flood et al. (2024), EuroS&P | Severe repetitiveness and traffic collapse across multiple attack classes (backdoor PDD_C=1.0/TC_C=1.0, dos 0.99/0.97, ddos 0.99/0.98, passwords TC_C=1.0, scanning 0.97/0.95). |
| `CAT-D05-002` | `D05` | Tier 2 | `S2` | `unclear_ground_truth` | Flood et al. (2024), EuroS&P | DNS background traffic consistently labeled as malicious across attack classes (mitm UGT_C=0.56, xss=0.27, ddos=0.12; DoS 55% and XSS 28% of functioning flows are DNS). |
| `CAT-D05-003` | `D05` | Tier 2 | `S2` | `highly_dependent_features` | Sarhan et al. (2020), arXiv:2011.09144 | Original ToN-IoT carries protocol-specific application/payload text fields (dns_*, ssl_*, http_*, weird_*) alongside identifiers (IPs/ports) that enable multi-class shortcuts (dropping from 0.87 F1 to 0.60 F1 in NetFlow). |
| `CAT-D05-004` | `D05` | Tier 2 | `S1` | `wrong_labels` | Flood et al. (2024), EuroS&P; Dharini, Janani & Katiravan (2026), Scientific Reports | Substantial feature-space overlap / potential mislabelling and poor class separability in backdoor (WL_C=0.31) and mitm (WL_C=0.27; Dharini F1=0.652, Recall=0.617). |
| `CAT-D05-005` | `D05` | Tier 2 | `S2` | `highly_dependent_features` | Dharini, Janani & Katiravan (2026), Scientific Reports | Fixed predefined offensive IP addresses in subnet 192.168.1.0/24 (192.168.1.{30-39}) and predefined ports serve as artificial attack-family identifiers across src_ip, dst_ip, src_port, and dst_port. |
| `CAT-D05-006` | `D05` | Tier 1 | `S0` | `class_imbalance` | Dharini, Janani & Katiravan (2026), Scientific Reports | Severe class imbalance on minority attack class mitm relative to normal and other attacks (287.5:1 normal-to-mitm in 461k variant test split; 47.9:1 in our 211,043-row train_test_network.csv). |
| `CAT-D06-NEG` | `D06` | Tier 1 | `S0` | `data_hygiene` | ATLAS evaluation protocol (generate_synth_nids.py, seed=2027) | Strict negative control: 0 injected smells (0 duplicates, 0 NaN/Inf, 0 constants, max \|r_ij\|=0.354, max \|r_label\|=0.112, runs_z=-0.034, 4 balanced classes of 25,000). Any design-smell finding is a false positive. |
| `CAT-D07-001` | `D07` | Tier 3 | `N/A` | `order_or_temporal_leakage` | Flood et al. (2024), EuroS&P | Timestamp temporal leakage in raw CSE-CIC-IDS2018 (SSH-BF F1 0.8687->0.1214, Infiltration 0.9999->0.0537 when Timestamp removed). |
| `CAT-D07-002` | `D07` | Tier 1 | `S0` | `wrong_labels` | Liu et al. (2022), IEEE CNS | Massive cross-class feature-vector collisions (DoS Slow HTTP/FTP-Patator=100,760; DoS Slow HTTP/SSH-Patator=89,438; FTP/SSH-Patator=169,745; Infiltration/Benign=36,889). |
| `CAT-D07-003` | `D07` | Tier 1 | `S0` | `poor_data_diversity` | Rosay et al. (2022), ICISSP | Inherited CICFlowMeter constant Bulk features (zero variance from extractor bug). |
| `CAT-D07-004` | `D07` | Tier 1 | `S1` | `highly_dependent_features` | Flood et al. (2024), EuroS&P | Init Fwd Win Byts achieves near-perfect single-feature F1 classifying DoS Hulk on CSE-CIC-IDS2018. |
| `CAT-D07-005` | `D07` | Tier 3 | `N/A` | `wrong_labels` | Liu et al. (2022), IEEE CNS | 7.53% corpus-wide label corruption (4.86M / 64.56M flows); Infiltration 76.84% benign contamination, DoS Slow HTTP 100% mislabeled FTP-Patator-Attempted, FTP-Patator 100% Attempted. |
| `CAT-D08-001` | `D08` | Tier 1 | `S1` | `highly_dependent_features` | Noura & Salman (2026), arXiv:2612.10484 (IoT-PRISM) | Number and Weight are packet-window extraction constants that encode the flood vs non-flood attack family (carrying 30.5% fine-grained / 57.2% binary LightGBM TreeSHAP share on CICIoT2023). |
| `CAT-D08-002` | `D08` | Tier 1 | `S2` | `order_or_temporal_leakage` | Noura & Salman (2026), arXiv:2612.10484 (IoT-PRISM) | In the 46-feature CICIoT2023 release (and official CICIoMT2024 CSV), IAT is a capture-clock timestamp rather than true inter-arrival time (IAT x 10 or x 20 recovers Unix capture time in Sep-Nov 2022). |
| `CAT-D08-003` | `D08` | Tier 1 | `S0` | `poor_data_diversity` | Noura & Salman (2026), arXiv:2612.10484 (IoT-PRISM) | High exact row duplication in the merged CICIoT2023 release (23.8% exact duplicates within file across >45.0M rows; 39.9% ignoring IAT), inflating random-split evaluation scores. |
| `CAT-D08-004` | `D08` | Tier 1 | `S0` | `poor_data_diversity` | Noura & Salman (2026), arXiv:2612.10484 (IoT-PRISM) | Broken near-constant LLC indicator (LLC = 1 on every IP row because extractor LLC test is always true). |
| `CAT-D08-005` | `D08` | Tier 2 | `S2` | `artificial_diversity` | Noura & Salman (2026), arXiv:2612.10484 (IoT-PRISM) | Broken IRC protocol indicator (set for TCP port 21 / FTP) and window-position-dependent flag counts. |
| `CAT-D08-006` | `D08` | Tier 3 | `N/A` | `wrong_labels` | Noura & Salman (2026), arXiv:2612.10484 (IoT-PRISM) | Capture-file-name labeling contaminates 14 of 33 CICIoT2023 attack captures with >50% background packets (e.g., XSS 1.6% attack, Command injection 2.0%, Uploading 2.8%, Backdoor 3.7%, MITM ARP 5.4%, SQLi 7.1%). |
| `CAT-D08-007` | `D08` | Tier 3 | `N/A` | `wrong_labels` | Noura & Salman (2026), arXiv:2612.10484 (IoT-PRISM) | Attacking Raspberry Pis' ordinary background traffic (Chromecast port 8009, Hue/SSDP, mDNS, ARP) is labeled as attack (1,394,312 attacker_background records in rebuilt CICIoT2023). |
| `CAT-D08-008` | `D08` | Tier 3 | `N/A` | `unclear_ground_truth` | Noura & Salman (2026), arXiv:2612.10484 (IoT-PRISM) | DoS vs DDoS named by capture file rather than attacker count (DDoS-SYN 9.4%, DDoS-TCP 7.3%, DDoS-UDP 1.9% have only 1 attacker within 10 s), partial spoofing mixes normal/spoofed traffic, and intra-capture attack drift (VulnerabilityScan 97% TCP -> 32-60%; DNS_Spoofing 92% UDP burst). |
| `CAT-D08-009` | `D08` | Tier 3 | `N/A` | `artificial_diversity` | Noura & Salman (2026), arXiv:2612.10484 (IoT-PRISM) | PCAP-level capture/extractor artefacts invisible in original CSVs: two-direction tap clock offset (-0.16 to +0.16 s), GRO/LRO coalesced super-frames >1,514 B (0.62%, up to 9.4% in DoS-HTTP vs 2.2% DDoS-HTTP), UDP-fragmentation clock setback, non-first IPv4 fragment decoding bug (32,726 frames), and irreparable whole-network 10/100-packet row aggregation. |
| `CAT-D09-001` | `D09` | Tier 1 | `S1` | `wrong_labels` | Flood et al. (2024), EuroS&P | Severe overlap between Neris 1 Botnet and Background traffic (WL_C=1.0 vs Background; Background comprises >95% of capture). |
| `CAT-D09-002` | `D09` | Tier 2 | `S2` | `unclear_ground_truth` | Flood et al. (2024), EuroS&P; Goldschmidt & Chuda (2025) | Background ambiguity, payload anonymization, and hyper-granular label merging (up to 73 granular labels in Neris 2). |
| `CAT-D09-003` | `D09` | Tier 3 | `N/A` | `artificial_diversity` | Flood et al. (2024), EuroS&P | Non-existent/impossible UDP flows and mislabelled NetBIOS in Scenario 4 (99.9% of UDP Attempt); BG Ports produces ~20% FPR due to malicious DNS/ICMP. |
| `CAT-D11-001` | `D11` | Tier 1 | `S0` | `poor_data_diversity` | Tavallaee et al. (2009), IEEE CISDA | Massive exact row duplication in KDD99 (78.05% full train, 93.32% attacks, 16.44% normal; 75.15% test). |
| `CAT-D11-002` | `D11` | Tier 1 | `S0` | `class_imbalance` | Tavallaee et al. (2009), IEEE CISDA | Extreme dominance of smurf & neptune DoS attacks (>71% of test; ~78.5% of 10% subset) and severe rarity of U2R classes (e.g., spy=2), paired with trivial separability (97.97% classified by 21/21 learners). |
| `CAT-D12-001` | `D12` | Tier 1 | `S0` | `poor_data_diversity` | Tavallaee et al. (2009), IEEE CISDA | Differential negative check: NSL-KDD KDDTrain+ removes exact duplicate records (0% duplicate ratio vs ~70-78% in D11 KDD99). |
| `CAT-D12-002` | `D12` | Tier 3 | `N/A` | `unclear_ground_truth` | Tavallaee et al. (2009), IEEE CISDA; Goldschmidt & Chuda (2025) | Inherited DARPA'98 synthetic/collection validity flaws (unvalidated false-alarm behavior, possible unexamined tcpdump packet drops, >25-year age). Note: Mahoney & Chan TTL/window artifacts do NOT affect KDD/NSL-KDD features. |

## Excluded (No External Source — Anti-Circularity)

- D01 UNSW-NB15: 74,072 exact duplicate rows (42.24%) after dropping id (previously cited only to 'Auditoria ATLAS')
- D01 UNSW-NB15: exact redundancy is_ftp_login==ct_ftp_cmd and swin==dwin (previously cited only to 'Auditoria ATLAS')
- D02 CICIDS2017 Wed: 81,909 exact duplicate rows (11.82%) (previously cited only to 'Auditoria ATLAS')
- D02 CICIDS2017 Wed: Init_Win_bytes_forward/backward low-unique-value shortcut (previously cited only to 'Auditoria ATLAS')

## Pending External PDFs

- D08 CIC-IoT-2023: Neto et al. (Sensors 2023, 23(13):5941) — original dataset paper (IoT-PRISM arXiv:2612.10484 now verified)
- D10 NF-BoT-IoT-v2: Sarhan et al. v2/v3 & FlowGuard (only v1 arXiv:2011.09144 PDF is in paper/refs/)
