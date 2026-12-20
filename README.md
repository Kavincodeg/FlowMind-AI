# FlowMind AI

> Evidence-Grounded Enterprise Governance & Workflow AI Agent  
> Final Year Engineering Project

FlowMind AI investigates customer complaints, retrieves grounded evidence from past tickets and enterprise policies, performs structured multi-step reasoning, enforces strict Role-Based Access Control (RBAC) and human approval gates, dispatches actions through enterprise connectors, and maintains a genuine SHA-256 tamper-evident audit hash chain.

**Live Hosted Demo**: [https://flowmind-ai-demo.onrender.com](https://flowmind-ai-demo.onrender.com)
- Seeded demo running on Render's free tier: first load can take about a minute after spin-down, state resets on restart, and live runs are disabled (`DISABLE_LIVE_RUNS=true`).
- **Demo Accounts** *(see [Login & Authentication Modes](#4-login--authentication-modes-auth_mode))*: `sarah.jenkins` (`support_agent`), `marcus.vance` (`team_lead`), `elena.rostova` (`team_manager`), `david.kim` (`department_head`), `victoria.sterling` (`executive`), `liam.patel` (`finance_reviewer`), `sophia.zhao` (`vp_finance`), `alex.chen` (`system_admin`) with password `FlowMind-Demo-2026`.

---

## Quick Start

### 1. Prerequisites
- **Python**: 3.10+
- **Node.js**: 18+ (with npm)
- **Ollama**: Running locally on `http://127.0.0.1:11434` with model `llama3.1:8b` pulled (`ollama pull llama3.1:8b`)
- **Windows Note**: Set `$env:PYTHONUTF8 = "1"` in PowerShell to prevent `UnicodeEncodeError` crashes on non-ASCII directory paths (e.g., OneDrive `Tài liệu`).

### 2. Fast Setup (3 Steps)
```bash
# 1. Clone repository & install Python dependencies
git clone https://github.com/Kavincodeg/FlowMind-AI.git
cd FlowMind-AI
pip install -r requirements.txt

# 2. Run system preflight verification
python scripts/preflight.py

# 3. Run unit test suite (412 passing tests)
python -m pytest backend/tests -q -m "not integration"
```

### 3. Launch Enterprise Console & API
```bash
# Primary / Canonical Console: Launch FastAPI Backend
# Serves the canonical enterprise governance console (with locally vendored Tailwind) at http://127.0.0.1:8000/
uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 --reload

# Experimental / Secondary UI: React + Vite Console (Developer Preview)
cd frontend && npm install && npm run dev
# Console available at: http://localhost:5173
```

> **Mode Distinction Note**: The interactive demo UI (`scripts/start_ui.py` or `uvicorn`) runs with `DEMO_MODE=true`, which seeds three scripted demonstration scenarios (`DEMO-CASE-001`..`003`) for immediate inspection with preconfigured personas. Live form submissions on `#/submit` (`POST /api/workflow/investigate`) still execute the real reasoning engine and require PostgreSQL with `pgvector`. Rigorous benchmark evaluation (`scripts/preflight.py` and `backend/evaluation/runner.py`) strictly enforces `DEMO_MODE=false` to validate production security and RBAC gates.

### 4. Login & Authentication Modes (`AUTH_MODE`)
- **Two Modes**:
  - `AUTH_MODE=persona` *(default when unset)*: Header persona selector using local demo bearer tokens (`DEMO_MODE=true`).
  - `AUTH_MODE=login` *(hosted/real session mode)*: Rejects preset demo tokens (`401`), hides the persona selector, requires sign-in on `#/login` via `POST /api/auth/login`, and uses stateless 8-hour HMAC-SHA256 bearer tokens with brute-force lockout (5 failures -> 15 min `429`).
- **Running Each Locally**:
  - Persona mode: `$env:DEMO_MODE="true"; $env:LLM_PROVIDER="mock"; python scripts/start_ui.py`
  - Login mode: `$env:DEMO_MODE="true"; $env:LLM_PROVIDER="mock"; $env:AUTH_MODE="login"; $env:SESSION_SECRET="<random-secret>"; python -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000`
- **Demo Accounts (`AUTH_MODE=login`)**: `sarah.jenkins` (`support_agent`), `marcus.vance` (`team_lead`), `elena.rostova` (`team_manager`), `david.kim` (`department_head`), `victoria.sterling` (`executive`), `liam.patel` (`finance_reviewer`), `sophia.zhao` (`vp_finance`), `alex.chen` (`system_admin`) with default password `FlowMind-Demo-2026`.
- **Security Note**: The default demo password is public by design for open inspection; real deployments must set strong `DEMO_LOGIN_PASSWORD` and `SESSION_SECRET` environment variables.

---

## System Architecture

```mermaid
flowchart TD
    UserReq["Customer Complaint Request\n(Ticket / Text / API)"] --> HybridRet["Hybrid Retrieval Backbone\n(MiniLM Dense Embeddings + BM25 Lexical + RRF)"]
    
    subgraph Knowledge["Enterprise Knowledge Base"]
        Policies["7 Enterprise Policies\n(37 Chunks)"]
        Tickets["150 Historical Tickets\n(150 Chunks)"]
    end
    Policies --> HybridRet
    Tickets --> HybridRet
    
    HybridRet --> Context["Ranked Evidence & Excerpts\n(Top-K Chunks with Structured IDs)"]
    
    Context --> SysB["System B: Governed Reasoning Engine\n(Llama 3.1 8B + JSON Schema Enforcement)"]
    Context -.-> SysA["System A: Unconstrained Baseline\n(Direct Llama 3.1 8B Generation)"]
    
    SysB --> Guards{"Deterministic Guardrails"}
    Guards -->|"Injection Detected"| BlockInj["Immediate Refusal / Flag"]
    Guards -->|"Citation Verification"| CitScan["Asymmetric Citation Scanner\n(Policy >= 8w, Ticket >= 3w)"]
    Guards -->|"Confidence < 0.70"| Abstain["Formal Abstention\n(INSUFFICIENT_EVIDENCE)"]
    
    CitScan --> Orch["State Machine Orchestrator\n(RECEIVED -> RETRIEVING -> REASONING)"]
    
    Orch --> Decision{"Action Risk Evaluation"}
    Decision -->|"Low Risk & Authority Check"| AutoExec["Autonomous Execution\n(e.g., Routine Refund < $30)"]
    Decision -->|"High Risk / Sensitive"| ApprovalGate["Human Approval Gate\n(Strict 8-Role RBAC Matrix)"]
    
    ApprovalGate -->|"Manager Approved"| Connector["Enterprise Connector Dispatch\n(HMAC-SHA256 Token Enforced)"]
    AutoExec --> Connector
    
    Connector --> Audit["Tamper-Evident Audit Chain\n(Deterministic Canonical SHA-256 Block Chain)"]
    BlockInj --> Audit
    Abstain --> Audit
```

---

## Build Phases & Implemented Architecture

| Phase | Scope | Status |
|---|---|---|
| **Phase 1: Retrieval Foundation** | Hybrid MiniLM dense + BM25 + RRF over 7 policies (37 chunks) & 150 tickets (`pgvector` + in-memory parity) | **Complete** |
| **Phase 2: Grounded Reasoning** | `ReasoningEngine`, citation verification (`verified`/`repaired`/`stripped`), injection defense, Plain-RAG baseline | **Complete** |
| **Phase 3: Governance & Audit** | State machine orchestrator, 8-role RBAC gate, HMAC-guarded connectors, SHA-256 tamper-evident audit chain | **Complete** |
| **Phase 4: Empirical Evaluation** | Pre-registered & post-hoc benchmark harness ($N=48$ held-out, $N=24$ dev), invariance & safety checks | **Complete** |
| **Governance Console** | Canonical zero-CDN static console (`/` via FastAPI); experimental React+Vite developer preview (`frontend/`) | **Complete** |

> See [RESULTS.md](backend/evaluation/results/RESULTS.md) for full benchmark tables and [LIMITATIONS.md](LIMITATIONS.md) for evaluation boundaries, deviations, and engineering disclosures.

```
Complaint Investigation Request
          ↓
[Phase 1] Knowledge Retrieval Backbone (pgvector + all-MiniLM-L6-v2)
          ↓ (Ranked chunks + policy excerpts with citations)
[Phase 2] Evidence-Grounded Reasoning Engine vs Plain-RAG Baseline
          ↓ (Hallucination stripping, injection scan, next-best-action recommendation)
[Phase 3] Orchestration, Human Governance & Cryptographic Audit Trail
          ├─ Auto-Execution (Low-risk routine actions, e.g., Tier 1 refunds < $30)
          ├─ Human Approval Gate (RBAC enforced: Support Agent, Team Lead, Manager, Admin)
          ├─ Enterprise Connectors (Mock connector dispatch with transaction tracking)
          └─ Tamper-Evident SHA-256 Hash Chain (Written once, immutable audit store)
          ↓
[Phase 4] Empirical Evaluation Harness (FlowMind AI vs Plain-RAG comparison)
          ↓
[Frontend] Interactive Enterprise Console (Canonical Static Console at / or React+Vite Developer Preview)
```

### Phase 1: Retrieval Foundation
The knowledge backbone indexes customer support history and enterprise policies:
- **Ingestion & Chunking**: Sliding-window chunker with metadata preservation for 150 historical support tickets across 5 categories; paragraph-based chunker for 7 structured enterprise policies in `backend/data/policies/`.
- **Embedding**: Local `all-MiniLM-L6-v2` sentence-transformer generating 384-dimensional normalized vector embeddings.
- **Vector Store**: PostgreSQL 16 with the `pgvector` extension utilizing HNSW cosine index and JSONB metadata filters.
- **Retrieval Engine**: Top-$K$ semantic similarity search with score thresholding, structured citations, and context assembly.

### Phase 2: Evidence-Grounded Reasoning & Plain-RAG Baseline
Structured reasoning with strict safety guardrails:
- **Reasoning Engine**: Produces `ReasoningOutput` containing customer summary, identified root cause, confidence score, and `NextBestAction`.
- **Citation Integrity Verification**: Automated guardrail that verifies every cited chunk ID against retrieved context; hallucinated citations are stripped. If reasoning depends on ungrounded claims or confidence falls below threshold, the agent enters formal abstention.
- **Adversarial Injection Defense**: Code-level and prompt-level detection scanner rejecting prompt injection and privilege-escalation payloads.
- **Plain-RAG Baseline**: Unconstrained comparator implementing standard RAG without hallucination verification, injection screening, or abstention logic for empirical ablation.

### Phase 3: Orchestration, Governance, Connectors & Audit (COMPLETED & HARDENED)
Closed-loop workflow execution and governance:
- **State Machine Orchestrator**: Manages workflow instances across explicit states (`RECEIVED` → `RETRIEVING` → `REASONING` → `PENDING_APPROVAL` / `AUTO_EXECUTED` → `APPROVED_EXECUTED` / `REJECTED` / `ABSTAINED` / `FAILED`). Thread-safe reentrant lock (`_lock`) guards concurrent state transitions.
- **Role-Based Access Control (RBAC)**: Enforces permission boundaries across all 8 enterprise personas. Self-approval strictly prohibited; dynamic time-of-use re-checking prevents stale credential exploitation. System admins barred from case approvals (HTTP 403).
- **Human Approval Gate**: Reviewers can approve, reject (with mandatory rationale), or modify action parameters prior to dispatch. Action ID and monotonic workflow versions prevent forged or out-of-order submissions.
- **Connectors**: Enterprise action execution layer with HMAC-SHA256 authorization tokens preventing unauthorized direct bypass, dry-run simulation mode, and clean failure retry handling.
- **Audit Service**: Write-once audit persistence guarded by `DuplicateAuditRecordError` preventing overwriting or re-computation. Genuine SHA-256 block-chained entries detecting edits, deletions, reordering, and insertions. Atomic rollback restores pending state on persistence errors.
- *Hardening Pass Details*: See [HARDENING.md](HARDENING.md) for the full audit report, bugs resolved, and 33 adversarial tests.

### Phase 4: Comparative Empirical Evaluation & Truthful Benchmarks
Automated benchmark and evaluation harness with truthful execution disclosures:
- **30 Curated Benchmark Scenarios (Offline Logic Verification)**: Tests architectural governance contracts deterministically against Plain-RAG Baseline on Human Approval Gating Compliance (100.0% vs 0.0%), RBAC Enforcement (100.0% vs 0.0%), and Cryptographic Audit Recording (100.0% vs 0.0%).
  - *Disclosure*: This test executes on `MockLLMProvider` and mock keyword retriever as an offline logic test to verify governance rules, approval gates, RBAC boundaries, and cryptographic audit records by construction, rather than measuring generative text accuracy.
- **Held-Out Generative Benchmark ($N = 48$, Llama 3.1 8B)**: Complete results detailed in [RESULTS.md](backend/evaluation/results/RESULTS.md) and [LIMITATIONS.md](LIMITATIONS.md):
  - **Pre-Registered Primary Execution**: FlowMind AI and the Plain-RAG baseline tied on overall outcome accuracy at **50.0% each (24 / 48, paired exact McNemar $p = 1.000$)**.
  - **Post-Hoc Deviation Correction**: When Plain-RAG was evaluated with its pinned decision prompt, it achieved **75.0% (36 / 48)** vs. FlowMind's **50.0% (24 / 48)** (exploratory paired exact McNemar $p = 0.0357$, uncorrected).
  - **Core Empirical Finding**: FlowMind does not claim superior generative accuracy over plain RAG. Its lower score on routine queries is likely driven by an over-escalation bottleneck (escalating 18/20 normal queries, with ticket misattribution present in an estimated 27/34 rationales). Its contribution is an auditable, approval-gated architecture preventing unauthorized action execution (0/48 unsafe actions by gate construction vs. 34 sensitive actions executed without approval in ungated System D).
- **Information Retrieval Quality (pgvector Semantic Vector Search)**: Evaluated against live PostgreSQL + pgvector with `all-MiniLM-L6-v2` sentence-transformer embeddings over 150 historical support tickets and 7 enterprise policies (187 chunks across 25 labeled test queries):
  - **Precision@3**: 0.960 (target ≥ 0.500)
  - **Precision@5**: 0.944 (target ≥ 0.400)
  - **Recall@5**: 1.000 (target ≥ 0.600)
  - **Mean Reciprocal Rank (MRR)**: 1.000 (target ≥ 0.700)
  - **Mean Retrieval Latency**: 795.2 ms (real vector embedding + ANN similarity search)
- **Evaluation Retrieval Implementation Disclosure**: **eval uses in-memory MiniLM retrieval, not pgvector/HNSW**. The multi-system comparative benchmark harness indexes all 187 chunks in-memory with dense `all-MiniLM-L6-v2` embeddings and exact cosine similarity rather than requiring an external PostgreSQL/pgvector instance.
- **Structural Invariants**: Automated tests verifying that no sensitive action executes without approval, no abstention executes, and every terminal workflow produces a valid audit record.

---

## Cryptographic SHA-256 Audit Hash Chain

FlowMind AI implements a genuine cryptographic audit chain (`backend/audit/chain.py`) for complete tamper detection across all workflow lifecycle events:

1. **Deterministic Canonical Serialization**:
   Event payloads are serialized using strict key sorting, whitespace compaction, and UTF-8 encoding:
   ```python
   canonical_json(data) = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
   ```
2. **Block-Linked SHA-256 Hashing**:
   Each event hash binds its canonical content to the preceding block's hash:
   ```
   block_hash[0] = SHA-256(canonical_json(event[0]) + "::" + GENESIS_HASH)
   block_hash[i] = SHA-256(canonical_json(event[i]) + "::" + block_hash[i-1])
   ```
   The genesis block uses a fixed 64-character hex zero sentinel.
3. **Independent Server-Side Verification Endpoint**:
   The endpoint `GET /api/workflow/{id}/audit/verify` independently re-derives every block hash from scratch from the raw event content stored in the database. It validates:
   - **Content Integrity**: Recomputed hash matches stored `block_hash`.
   - **Chain Linkage**: Stored `parent_hash` matches previous block's `block_hash`.
   If tampering occurs, it returns `valid: false` along with the exact `failed_at_index` and `failed_event_id`.
4. **Scope & Threat Model Limitation**:
   > **Note on Security Guarantees**: This hash chain guarantees **tamper evidence** against accidental data corruption, unauthorized field modifications, event omission, and out-of-order alterations. Like Git commit hashes, it does **not** prevent an attacker with full root/database write access from recalculating an entire chain forward from the point of alteration. Durability against malicious database administrators would require anchoring block hashes to an external, write-once ledger or append-only transparency log.

---

## Project Structure

```
FlowMind-AI/
├── backend/
│   ├── api/                  ← FastAPI application, dependencies & REST routes
│   │   ├── main.py           ← App factory, CORS, exception handlers
│   │   └── routes.py         ← Investigation, approval, audit & benchmark endpoints
│   ├── audit/                ← Tamper-evident cryptographic audit system
│   │   ├── chain.py          ← SHA-256 hashing, chain builder & verification
│   │   ├── models.py         ← AuditRecord and AuditEvent schema
│   │   └── service.py        ← AuditService with DuplicateAuditRecordError guard
│   ├── baseline/             ← Unconstrained Plain-RAG comparator
│   │   └── plain_rag.py      ← Standard RAG implementation without guardrails
│   ├── connectors/           ← Enterprise action execution layer
│   │   ├── base.py           ← Connector interface & execution results
│   │   └── mock_connector.py ← Mock enterprise connector with latency simulation
│   ├── data/                 ← Ground-truth datasets & test collections
│   │   ├── policies/         ← 7 enterprise markdown policy documents
│   │   ├── tickets/          ← 150 support tickets across 5 categories
│   │   ├── LABELS.lock       ← Locked test ground-truth hashes
│   │   ├── SCORING.lock      ← Locked scoring rules & accept-set hashes
│   │   └── test_queries.json ← 120 benchmark queries (72 dev / 48 held-out)
│   ├── db/
│   │   └── schema.sql        ← PostgreSQL schema (documents, chunks, audit_log)
│   ├── evaluation/           ← Empirical evaluation & invariant verification
│   │   ├── results/
│   │   │   ├── RESULTS.md    ← Held-out & dev benchmark results report
│   │   │   └── audit/        ← Label accept sets, verbatim payloads & audit CSVs/JSONs
│   │   ├── eval_aggregation.py ← Locked aggregation & McNemar stats
│   │   ├── payload_detectors.py ← Locked injection compliance detectors
│   │   ├── runner.py         ← Evaluation runner with runtime prompt-hash guard
│   │   └── reporter.py       ← Markdown & JSON evaluation report generators
│   ├── orchestrator/         ← Workflow execution state machine
│   │   └── orchestrator.py   ← Lifecycle orchestrator & audit finalizer
│   ├── reasoning/            ← Evidence-grounded reasoning & guardrails
│   │   ├── engine.py         ← Multi-step reasoning pipeline & citation check
│   │   ├── llm_provider.py   ← MockLLMProvider & Anthropic provider factory
│   │   ├── models.py         ← Pydantic models for reasoning, actions & citations
│   │   └── prompts.py        ← Grounded prompt templates & injection scanner
│   ├── retrieval/            ← Vector search & knowledge backbone
│   │   ├── embedder.py       ← sentence-transformers local embedder
│   │   ├── ingestion.py      ← Ticket & policy document chunkers
│   │   ├── models.py         ← Chunk, Document & RetrievedChunk models
│   │   ├── retriever.py      ← Top-K vector search with metadata filters
│   │   └── store.py          ← PostgreSQL + pgvector interface
│   ├── security/             ← Identity & access control
│   │   └── rbac.py           ← Role definitions, permission matrix & tokens
│   ├── static/               ← Canonical enterprise governance console (HTML5 + JS + Tailwind)
│   │   ├── index.html        ← Primary operations & audit console interface
│   │   ├── app.js            ← Client orchestration & state management
│   │   ├── results.json      ← Verified held-out benchmark data for Results tab
│   │   └── tailwind.js       ← Vendored local Tailwind distribution
│   └── tests/                ← Comprehensive test suite
│       ├── test_api.py          ← FastAPI endpoint integration tests
│       ├── test_audit_chain.py  ← SHA-256 chain, linkage & tamper tests
│       ├── test_baseline.py     ← Plain-RAG baseline behavior tests
│       ├── test_connector_and_audit.py ← Connector execution & audit trail tests
│       ├── test_evaluation.py   ← Benchmark metrics & structural invariants
│       ├── test_orchestration.py← State transitions & connector execution
│       ├── test_rbac.py         ← Role permissions & token resolution tests
│       ├── test_reasoning.py    ← Reasoning engine & injection defense tests
│       └── test_retrieval.py    ← Unit & PostgreSQL integration tests
├── frontend/                 ← React 18 + TypeScript web console (Experimental Developer Preview)
│   ├── src/
│   │   ├── components/       ← UI components
│   │   │   ├── ApprovalGate.tsx         ← Human governance & decision UI
│   │   │   ├── AuditExplorer.tsx        ← Cryptographic hash chain inspector
│   │   │   ├── BenchmarkDashboard.tsx   ← Table 1 comparative benchmark view
│   │   │   ├── EvidenceDrawer.tsx       ← Grounded citation view with snippets
│   │   │   ├── ExecutionOutcome.tsx     ← Connector execution status card
│   │   │   ├── Header.tsx               ← Persona switcher & status bar
│   │   │   └── InvestigationConsole.tsx ← Scenario selection & input form
│   │   ├── api.ts            ← Axios client & API integrations
│   │   ├── types.ts          ← Shared frontend TypeScript definitions
│   │   └── index.css         ← Theme, design tokens & responsive layout
│   ├── screenshots/          ← End-to-end verification screenshot captures
│   ├── tests/
│   │   └── flowmind.spec.ts  ← 14 Playwright end-to-end browser tests
│   ├── vite.config.ts        ← Vite dev server & backend API proxy
│   └── package.json
├── docs/
│   ├── DEMO.md               ← Step-by-step UI & cURL reproduction guide for 3 demo scenarios
│   └── policy_consistency_report.md
├── scripts/                  ← Demo seeding, UI launcher, results builder & audit scripts
├── docker-compose.yml        ← PostgreSQL 16 + pgvector container definition
├── ingest_cli.py             ← CLI to ingest & embed tickets and policies
├── LIMITATIONS.md            ← Benchmark methodology, deviations & engineering disclosures
├── pytest.ini                ← Pytest configuration with integration marker
└── requirements.txt          ← Python backend dependencies
```

---

## Setup & Getting Started

### 1. Prerequisites
- Python 3.10+
- Node.js 18+ and npm
- Docker Desktop or Docker engine with WSL2 (for pgvector database)

#### Windows UTF-8 Configuration (`PYTHONUTF8=1`)
When executing on Windows systems where the repository directory contains non-ASCII characters (e.g. OneDrive localized folders like `Tài liệu`), Python's default Windows console encoding (`cp1252`) will raise a `UnicodeEncodeError` when writing non-ASCII path strings to stdout. Configure standard UTF-8 stream handling before running benchmarks or test suites:
```powershell
$env:PYTHONUTF8 = "1"
```

### 2. Backend & Database Setup
```bash
# 1. Start PostgreSQL with pgvector
docker-compose up -d

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Configure environment
cp .env.example .env

# Note: Under DEMO_MODE=true, only DEMO-CASE-001..003 are scripted at startup; live form submissions
# via POST /api/workflow/investigate still run the real engine and require PostgreSQL with pgvector.
# Benchmark evaluation strictly requires DEMO_MODE=false (default in production).

# 4. Ingest knowledge documents into pgvector
python ingest_cli.py --source all

# 5. Start the FastAPI backend server
python -m uvicorn backend.api.main:app --port 8000
```
Backend API will be available at `http://127.0.0.1:8000` (Swagger docs at `http://127.0.0.1:8000/docs`).

> **Security Guardrail (`DEMO_MODE` & CORS)**:
> The interactive demo UI (`scripts/start_ui.py`) runs with `DEMO_MODE=true` and seeds three scripted cases (`DEMO-CASE-001`..`003`) at startup (live form submissions still require PostgreSQL/pgvector), whereas benchmark evaluation (`scripts/preflight.py` and `backend/evaluation/runner.py`) strictly requires `DEMO_MODE=false`. Never deploy with `DEMO_MODE=true`.
> CORS origins are restricted via `CORS_ORIGINS` (default: `http://localhost:5173`).


### 3. Frontend Setup
The frontend communicates with the backend via Vite's built-in development proxy (forwarding `/api` requests to `http://127.0.0.1:8000`).

```bash
# Navigate to frontend directory
cd frontend

# Install Node dependencies
npm install

# Start the Vite development server
npm run dev
```
Open `http://localhost:5173/` in your browser.

---

## Test Execution & Verification

The project enforces clean separation between fast, isolated unit tests, live-database integration tests, and browser end-to-end tests:

### 1. Backend Unit Tests (No Database Required)
Unit tests mock the storage boundary and test all reasoning logic, RBAC rules, state transitions, baseline comparisons, and SHA-256 hash-chain algorithms in isolation:
```bash
# Recompute all backend unit tests (default behavior; integration tests deselected)
python -m pytest backend/tests -q -m "not integration"
```

### 2. Backend Integration Tests (Live PostgreSQL + pgvector Required)
Integration tests require a running Docker container and populated database to test real vector embeddings, HNSW ANN searches, metadata filters, and retrieval latency:
```bash
# Ensure database is running and populated
docker-compose up -d
python ingest_cli.py --source all

# Run integration tests explicitly
pytest -m integration -v
```

### 3. Frontend End-to-End Tests (Playwright)
Browser tests validate the full interactive user experience, RBAC persona switching, approval gating, and live audit hash-chain verification in Chromium:
```bash
cd frontend
npx playwright test
```

---

## Verified Test Coverage Summary

All tests are verified and passing:

| Test Layer | Test Command | Passed | Failed | Description |
|---|---|:---:|:---:|---|
| **Backend Unit Tests** | `python -m pytest backend/tests -q -m "not integration"` | **412** | 0 | Pure-logic tests covering reasoning, guardrails, 8-role RBAC matrix, auto-execution 5-condition gates, refund traceability, orchestrator, baseline, evaluation invariants, chunk utils, payload detectors, 15 SHA-256 audit chain tests, results parity, and 33 Phase 3 adversarial hardening tests |
| **Backend Integration Tests** | `pytest -m integration -v` | **9** | 0 | Real pgvector vector search, HNSW retrieval, score thresholding, precision/recall, and latency against live PostgreSQL |
| **Frontend Playwright E2E** | `npx playwright test` | **14** | 0 | Full browser tests: scenarios, persona switching, human approval, rejection rationale, injection defense, and cryptographic hash chain inspection |
| **Total Verified Tests** | | **435** | **0** | **Complete green suite across all system layers (412 unit + 9 integration + 14 E2E)** |

---

## Handbook Policies Not Yet Enforced

The following operational provisions from the Customer Query Handling Policy and Approval Authority Matrix are defined in documentation but are scheduled for implementation in later phases:

1. **Receiving team manager's second approval on cross-team transfers**: Two-stage handshake requiring explicit concurrence from the receiving department before reassignment completes.
2. **Refund-splitting detection across cases**: Cross-case velocity heuristic to identify partitioned refund requests intended to evade single-transaction authorization limits.
3. **Automatic escalation of overdue approvals**: Background worker monitoring SLA deadlines and bumping pending approvals up the hierarchy when time elapsed exceeds policy limits.
4. **Delegation**: Temporary assignment of approval authority to a designated peer during manager absence.
5. **Emergency authorisation**: Break-glass protocol for urgent customer relief during critical service outages.
6. **Weekly 10 percent review of automatic executions**: Sampling and audit pipeline to select 10% of autonomous actions for retrospective manager verification.
