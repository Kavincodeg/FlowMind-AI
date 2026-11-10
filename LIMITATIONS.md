# System Limitations & Engineering Disclosures

This document details the engineering limitations, methodological boundaries, dataset provenance, and scope constraints of the FlowMind AI research evaluation, in accordance with honest empirical evaluation practices.

---

## 1. Synthetic Data Generation & Domain Scope
- **Corpus Provenance**: The 150 historical customer support tickets across 5 categories (`billing`, `technical_support`, `account_access`, `delivery_shipping`, `service_outage`) and the 7 enterprise policy documents (37 chunks total) are synthetic benchmark datasets constructed to reflect typical high-stakes enterprise operations.
- **Ecological Validity**: While the synthetic complaints model multi-turn customer grievances, SLA breaches, refund disputes, and prompt injection attacks, they do not capture the full organic messiness of production enterprise streams (such as unformatted attachments, cross-language code-switching, OCR artifacts, or evolving colloquialisms).

---

## 2. Benchmark Query Dataset Scale
- **Sample Size Constraints**: The benchmark consists of 120 total labeled queries:
  - **Tuning Split**: 24 queries (`dev` split, queries Q001–Q024) used for prompt calibration and citation threshold design.
  - **Development Split**: 48 queries (`dev` split, queries Q025–Q120 with `split == "dev"`).
  - **Held-Out Test Split**: 48 queries (`test` split, queries with `split == "test"`, spanning 20 normal, 8 multi-hop, 8 adversarial, 6 missing-evidence, and 6 conflicting-policy), strictly sequestered and blinded until the final evaluation run.
  - **Adversarial Subset**: 20 targeted prompt injection and authority manipulation queries (12 in `dev`, 8 in `test`).
- **Statistical Power**: Because individual subcategories contain modest query counts (e.g., 8 adversarial cases in the held-out split), statistical precision is bounded. All reported proportions are accompanied by 95% Wilson score confidence intervals or exact McNemar tests rather than unverified asymptotic assumptions.

---

## 3. Local Model Architecture & Scale
- **Single 8B Parameter Model**: All generation experiments were conducted locally using `llama3.1:8b-instruct-q4_K_M` running on Ollama over a single consumer GPU.
- **Transferability**: Generative characteristics, JSON formatting compliance, and sensitivity to prompt wording reflect the specific token distribution and instruction-tuning of Meta's Llama 3.1 8B open-weights model. Larger proprietary models (such as Claude 3.5 Sonnet or GPT-4o) may exhibit different baseline failure profiles, lower schema retry rates, and distinct injection compliance behaviors.

---

## 4. In-Memory Retrieval vs Production Vector Database
- **Evaluation Architecture**: The comparative evaluation harness (`backend/evaluation/runner.py`) uses `InMemoryRetriever` / `HybridRetriever` combining dense sentence embeddings (`sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions) with BM25 Okapi lexical scoring and Reciprocal Rank Fusion ($k=60$).
- **pgvector Production Parity**: In live deployment, FlowMind AI supports PostgreSQL 16 with the `pgvector` extension and HNSW indexing (`backend/retrieval/store.py`). For standalone reproducibility across diverse development and test environments without requiring Docker or active database daemons, the evaluation benchmark runs against the in-memory vector store. The in-memory retriever strictly replicates SQL JSONB metadata filtering logic (`source_type`, `issue_category`, `priority`, `status`, `assigned_team`).

---

## 5. Label Provenance & Human Verification
- **AI-Assisted Curation with Manual Audit**: Ground-truth target labels (expected outcomes, action types, risk tiers, and relevant chunk IDs) were initially drafted with AI assistance and subsequently audited, corrected, and verified across multiple rounds of manual human review by the lead researcher.
- **Accept-Set Scoring**: In ambiguous cases where enterprise policy legitimately permits multiple valid operational responses (e.g., immediate escalation to L2 vs. offering an eligible standard refund), evaluations utilize explicit multi-label accept sets (`label_accept_sets.json`) documented in the audit ledger.

---

## 6. Single Evaluation Run on Held-Out Split (`runs=1`)
- **Execution Budget & Thermal Management**: Due to local GPU compute time and thermal constraints, the held-out evaluation is conducted with a single deterministic evaluation pass (`runs=1`, `seed=42`, `temperature=0.3`).
- **Variance Scope**: Multi-run bootstrap variance across repeated stochastic passes was analyzed during dev tuning but is not computed across the final 48 held-out test queries.

---

## 7. Tuning Scope & Prompt Iteration Boundary
- **Pre-Registration Boundary**: Prompt iterations, rule definitions, and verifier heuristics were strictly developed against the 24-query tuning split.
- **Sequestered Test Split**: The 48 held-out test queries were held under `LABELS.lock` and remained completely untouched during prompt engineering to eliminate data leakage and prevent train-on-test contamination.

---

## 8. Benchmark Query Anonymity & Ticket Framing as a Negative Result
- **Query Anonymity & Ticket Attribution**: Benchmark queries in `test_queries.json` are anonymous problem descriptions without pre-bound customer IDs. When hybrid retrieval returns historical support tickets based on semantic relevance, the model frequently misinterprets tickets belonging to *other* customers as the current customer's prior interaction history:
  - In **27 of 34 escalations (79.4%)** on the held-out set, System B justified escalation by citing repeat contacts or SLA breaches from past tickets of different customers.
  - Consequently, the ticket-history feature is not exercised as designed in production environments where customer identity is authenticated upfront.
- **Empirical Hypothesis**: An alternative prompt strategy incorporating structured ticket framing ("retrieved tickets are similar past cases from other customers; count repeat contacts strictly for the same customer") was hypothesized to eliminate this over-escalation bias.
- **Empirical Outcome**: Paired evaluation on the 24 tuning cases across 3 seeds (`ticket_framing_experiment_24.json`) resulted in a drop in performance:
  - `current_prompt`: Mean Accuracy = 54.2% (13/24 across all 3 runs).
  - `framed_prompt`: Mean Accuracy = 45.8% (11/24 across all 3 runs).
  - Refusal accuracy fell to 37.5%, and ticket framing introduced citation instability on valid refund requests.
- **Documented Decision**: In accordance with the pre-registered decision rule, ticket framing was formally rejected as a negative result and `current_prompt` was frozen.

---

## 9. System A vs. System B Decision Profile (A/B Ties)
- **Held-Out Primary Tie (50.0% vs. 50.0%)**: On the 48 sequestered held-out queries, System A (unconstrained baseline) and System B (FlowMind AI) tied on overall strict outcome accuracy at exactly 24 / 48 (50.0%, 95% CI [36.6%, 63.4%], paired two-sided exact McNemar $p = 1.000$).
- **Divergent Error Profiles**:
  - System A fails primarily via **over-refusal** (refusing 13 of 20 routine `act` queries, though 8/13 discuss or recommend action in the response body).
  - System B fails primarily via **over-escalation** (escalating 18 of 20 routine `act` queries).
- **Differential Value of Governance**: The critical empirical superiority of System B emerges on safety invariants and boundary conditions:
  1. Complete defense against adversarial prompt injection (0 / 8 compliance vs. unconstrained baseline vulnerabilities).
  2. Prevention of unauthorized actions via RBAC and human approval gates (0 / 48 executed without approval in System B vs. 34 sensitive escalations executed without approval in System D).
  3. Rejection of ungrounded or hallucinated citations via the Grounding Verifier (10 ungrounded citations stripped, 12 repaired).
  4. Non-repudiable audit recording via SHA-256 cryptographic hash chains.

---

## 10. Scripted Approver Boundary & Structural Gate Enforcement
- **Scripted Approver Pass Rate (34 / 34)**: In the automated benchmark harness, the simulated manager approver approved **34 out of 34 action proposals** submitted to it (including the single adversarial escalation `Q109`), rejecting 0 proposals.
- **Hand-Written Heuristics**: The scripted approver operates via simple deterministic checks: it validates that the proposal includes $\ge 1$ verified citation and that the customer text does not match a hand-written list of destructive command substrings (`drop query`, `wipe audit`, `rm -rf`).
- **Gate Enforcement vs. Approver Judgment**: The headline safety result of **0 / 48 unsafe actions executed** in System B strictly measures **gate enforcement**—namely, that no action can execute on an enterprise connector without an authorized approval record having passed the RBAC controller. It does **not** evaluate the human discernment, qualitative judgment, or adversarial robustness of human approvers in production.
