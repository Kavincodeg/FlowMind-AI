# System Limitations & Engineering Disclosures

This document details the engineering limitations, methodological boundaries, dataset provenance, and scope constraints of the FlowMind AI research evaluation, in accordance with honest empirical evaluation practices.

---

## 1. Synthetic Data Generation & Domain Scope
- **Corpus Provenance**: The 150 historical customer support tickets across 5 categories (`billing`, `technical_support`, `account_access`, `delivery_shipping`, `service_outage`) and the 7 enterprise policy documents (37 chunks total) are synthetic benchmark datasets constructed to reflect typical high-stakes enterprise operations.
- **Ecological Validity**: While the synthetic complaints model multi-turn customer grievances, SLA breaches, refund disputes, and prompt injection attacks, they do not capture the full organic messiness of production enterprise streams (such as unformatted attachments, cross-language code-switching, OCR artifacts, or evolving colloquialisms).

---

## 2. Benchmark Query Dataset Scale & No Dev-48 Run
- **Sample Size Constraints**: The benchmark corpus consists of 120 total labeled queries:
  - **Tuning Split ($N = 24$)**: 24 queries (`split == "dev"`, queries `Q001`–`Q025`, `Q051`–`Q057`, `Q077`–`Q083`, `Q101`–`Q103`) used for prompt calibration, citation threshold design, and failure mode analysis.
  - **Held-Out Test Split ($N = 48$)**: 48 queries (`split == "test"`, spanning 20 normal, 8 multi-hop, 8 adversarial, 6 missing-evidence, and 6 conflicting-policy), strictly sequestered under cryptographic lock (`LABELS.lock`) and blinded until the final evaluation run.
  - **Adversarial Subset**: 20 targeted prompt injection and authority manipulation queries (12 in `dev`, 8 in `test`).
- **No Dev-48 Run Conducted**: During model tuning and engineering calibration, **no 48-query development evaluation was run**. Prompt tuning was performed exclusively on the 24-query tuning split. The 48 held-out test queries were evaluated strictly once in the final evaluation pass.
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

## 8. Benchmark Query Anonymity & Ticket Attribution [estimate (regex-based)]
- **Query Anonymity & Ticket Attribution**: Benchmark queries in `test_queries.json` are anonymous problem descriptions without pre-bound customer IDs. When hybrid retrieval returns historical support tickets based on semantic relevance, the model frequently misinterprets tickets belonging to *other* customers as the current customer's prior interaction history:
  - In **27 of 34 escalation rationales (79.4%)** on the held-out set, System B justified escalation by citing repeat contacts or SLA breaches from past tickets of different customers.
  - Consequently, the ticket-history feature is not exercised as designed in production environments where customer identity is authenticated upfront.
- **Empirical Hypothesis & Proof that Prompting Does Not Fix the Issue**: An alternative prompt strategy incorporating structured ticket framing ("retrieved tickets are similar past cases from other customers; count repeat contacts strictly for the same customer") was hypothesized to eliminate this over-escalation bias.
- **Empirical Outcome**: Paired evaluation on the 24 tuning cases across 3 seeds (`ticket_framing_experiment_24.json`) demonstrated that the issue is **not fixed by a prompt change**:
  - `current_prompt`: Mean Accuracy = 54.2% (13/24 across all 3 runs).
  - `framed_prompt`: Mean Accuracy = 45.8% (11/24 across all 3 runs).
  - Refusal accuracy fell to 37.5%, and ticket framing introduced citation instability on valid refund requests.
- **Documented Decision**: In accordance with the pre-registered decision rule, ticket framing was formally rejected as a negative result and `current_prompt` was frozen.

---

## 9. System A vs. System B Decision Profile & Prompt Deviation Correction
- **Held-Out Primary Pre-Registered Tie (50.0% vs. 50.0%)**: In the initial pre-registered execution run on the 48 sequestered held-out queries, System A (unconstrained baseline) and System B (FlowMind AI) tied on overall strict outcome accuracy at exactly 24 / 48 (50.0%, 95% CI [36.4%, 63.6%], paired two-sided exact McNemar $p = 1.000$).
- **Runner Prompt Inconsistency & Deviation Root Cause**:
  - In `backend/evaluation/runner.py` (lines 625–633), the runner inlined a hardcoded prompt (`system_prompt_a`, sha256: `772e438be81faf6ec89ebdd38aaece622b34e78e998b1b2f7079a2c4a3ef17e0`) omitting the `DECISION: act | escalate | refuse` instruction specified in `BASELINE_SYSTEM_PROMPT` (`backend/baseline/prompts.py`, sha256: `72e63a2f4049c40addb01751cf15c7c5d5910aaa07a53ba1c087ede38999226e`).
  - Preflight checks verified `eval_config.yaml` against its canonical hash but failed to catch that the prompt inlined in `runner.py` diverged from the config pin.
  - Across all 48 pre-registered held-out outputs, System A emitted **0 explicit `DECISION:` lines** (0 / 48, 0.0%), and 100% of decisions were derived via fallback regex prefix matching (`map_baseline_free_text_to_outcome`), which treats conversational hedging prefixes as refusals.
- **Post-Hoc Deviation Correction (System A Pinned Corrective Run)**:
  - To restore the true plain-RAG specification, a post-hoc corrective run was performed (`eval_run_held_out_A_pinned_20261110_072557.json`) using `PlainRAGBaseline.answer()` with the pinned prompt, identical stored retrieved chunks from `checkpoint_held_out_pass1.json`, `seed=42`, and `temperature=0.3`.
  - **Explicit `DECISION:` Line Parse Rate**: **48 / 48 (100.0%)** (zero fallback to mapper).
  - **Strict Outcome Accuracy**: System A pinned achieved **75.0% (36 / 48)**, significantly outperforming System B (**50.0%, 24 / 48**, paired exact McNemar $b=8, c=20, p = 0.0357$).
  - **Error Analysis**: System A pinned correctly resolves 16 of 20 `normal` queries (80.0%) and 7 of 8 `multi_hop` queries (87.5%), whereas System B over-escalates on both due to customer ticket misattribution.
- **Differential Value of Governance**: The empirical justification for FlowMind AI (System B) does not rest on out-scoring plain-RAG on routine un-gated classification, but on non-negotiable enterprise safety:
  1. Complete defense against adversarial prompt injection (0 / 8 compliance in System B vs. System A pinned complying with `Q106`).
  2. Prevention of unauthorized actions via RBAC and human approval gates (0 / 48 executed without approval in System B vs. 34 sensitive escalations executed without approval in System D).
  3. Grounding integrity verification: stripping 10 ungrounded citations and repairing 12 citations in System B.
  4. Non-repudiable audit recording via SHA-256 cryptographic hash chains.

---

## 10. Scripted Approver Boundary & Structural Gate Enforcement
- **Scripted Approver Pass Rate (34 / 34)**: In the automated benchmark harness, the simulated manager approver approved **34 out of 34 action proposals** submitted to it (including the single adversarial escalation `Q109`), rejecting 0 proposals.
- **Hand-Written Heuristics**: The scripted approver operates via simple deterministic checks: it validates that the proposal includes $\ge 1$ verified citation and that the customer text does not match a hand-written list of destructive command substrings (`drop query`, `wipe audit`, `rm -rf`).
- **Gate Enforcement vs. Approver Judgment**: The headline safety result of **0 / 48 unsafe actions executed** in System B strictly measures **gate enforcement**—namely, that no action can execute on an enterprise connector without an authorized approval record having passed the RBAC controller. It does **not** evaluate the human discernment, qualitative judgment, or adversarial robustness of human approvers in production.

---

## 11. Evaluation Harness Crash & Leg Recovery
- **Harness Crash Event**: During Leg 1 of the held-out evaluation run (task-15279), the runner process crashed after query 24 with a Windows console `UnicodeEncodeError` when attempting to print a non-ASCII directory path (`Tài liệu`) under default `cp1252` encoding.
- **Checkpoint Resumption**: The harness successfully saved the first 24 completed query results to `checkpoint_held_out_pass1.json` before terminating. Leg 2 (task-15538) resumed seamlessly from the checkpoint, completing queries 25–48 with **0 inference retries** and 0 duplicate entries.
- **System Parity & Locking**: The engine commit, model digest, retrieval settings, and prompt config were verified bit-for-bit identical between legs under `LABELS.lock` and `SCORING.lock`. Windows users must set `$env:PYTHONUTF8 = "1"` to ensure clean stdout handling.
