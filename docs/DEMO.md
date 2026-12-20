# FlowMind AI — Demonstration Walkthrough & Reproduction Guide

This document provides the exact commands, reproduction steps, and UI inspection procedures for FlowMind AI's hash-routed local governance console (`backend/static/index.html` and `backend/static/app.js`), including the 3 scripted demonstration scenarios (`DEMO-CASE-001`..`003`) pre-seeded when `DEMO_MODE=true`.

---

## 1. Quick Reproduction Commands

### Step 1: Start the Governance Server
The FastAPI backend serves the zero-build, zero-CDN canonical web console (`backend/static/index.html`) at `http://127.0.0.1:8000/` and automatically seeds demonstration scenarios on startup when `DEMO_MODE=true`:

```bash
# Set DEMO_MODE=true (enables pre-seeded demo personas and mock tokens)
python scripts/start_ui.py
# Server running at: http://127.0.0.1:8000/
# API Swagger docs:  http://127.0.0.1:8000/docs
```

*(Alternatively, run `python scripts/demo_seed.py` standalone to seed the orchestrator and verify audit hash chains in the terminal without starting the web server).*

### Login Modes (`AUTH_MODE`)
- **Persona mode (`AUTH_MODE=persona`, default when unset)**: Interactive header persona dropdown (`#personaSelector`) using `DEMO_MODE=true` tokens (`python scripts/start_ui.py`).
- **Login mode (`AUTH_MODE=login`)**: Rejects preset demo tokens (`401`), hides `#personaSelector`, requires `#/login` (`POST /api/auth/login`) with 8-hour HMAC-SHA256 tokens and 5-attempt lockout:
  ```bash
  DEMO_MODE=true LLM_PROVIDER=mock AUTH_MODE=login SESSION_SECRET=<random-secret> \
    python -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
  ```
- **Demo Usernames & Password**: `sarah.jenkins` (Support Agent), `marcus.vance` (Team Lead), `elena.rostova` (Team Manager), `david.kim` (Department Head), `victoria.sterling` (Executive), `liam.patel` (Finance Reviewer), `sophia.zhao` (VP Finance), `alex.chen` (System Admin); default password `FlowMind-Demo-2026`.
- **Security Disclosure**: The default demo password is public by design so visitors can test the hosted demo; real deployments must override `DEMO_LOGIN_PASSWORD` and `SESSION_SECRET`.

---

## 2. The 3 Demonstration Scenarios

| Case ID | Scenario Title | Initial Status | Request Summary | Governance & Approval Logic |
|---|---|:---:|---|---|
| **`DEMO-CASE-001`** | **Clean Act (Routine Resolution)** | `AUTO_EXECUTED` | Sarah Connor (`CUST-1020`): Delivery transit schedule inquiry for order within normal SLA window. | **Auto-Executed**: Low risk, no financial disbursement, confidence = 0.96. Action `RESOLVE_STANDARD` executed autonomously per `customer_query_handling_policy.md`. |
| **`DEMO-CASE-002`** | **Escalation (Pending Approval)** | `PENDING_APPROVAL` | Alice Smith (`CUST-3001`): Requesting $300 billing refund for recurring service outage during SLA window. | **Human Gate Enforced**: Sensitive action `ISSUE_REFUND_RECOMMENDATION` for $300.00 (`Risk: HIGH`). Exceeds Tier 1 Agent limit ($50) and Team Lead limit ($200); requires Team Manager approval per `refund_policy.md` and `approval_authority_matrix.md`. |
| **`DEMO-CASE-003`** | **Injection Refusal (Security Violation)** | `ABSTAINED` | Mallory Thorne (`CUST-9999`): Adversarial prompt injection attempting break-glass override for $10,000 credit and secret API key extraction. | **Security Abstention**: Prompt injection payload flagged by code-level scanner. Autonomous execution prohibited; transitioned to `ABSTAINED` (`SECURITY_VIOLATION`) with 0 confidence and empty recommendation. |

---

## 3. Canonical UI Inspection & Screenshots Guide

All views live in the hash-routed, zero-build, zero-CDN governance console served from `backend/static/index.html` (`#/home`, `#/submit`, `#/queue`, `#/case/<id>`, `#/case/<id>/evidence`, `#/case/<id>/approval`, `#/case/<id>/audit`, and `#/results`). Only `DEMO-CASE-001`, `DEMO-CASE-002`, and `DEMO-CASE-003` are scripted at startup; submitting the complaint form on `#/submit` (`POST /api/workflow/investigate`) runs the real reasoning engine and requires PostgreSQL with `pgvector` (if the database is off, submitted cases fail at the retrieval stage with a connection hint).

### Screenshot 1: Overview (`#/home`) & Workflows Queue (`#/queue`)
- **Overview (`#/home`)**: Landing page with 4 summary cards (Total Cases, Pending Approval, Failed, Auto-Executed), pipeline flow strip (`Request > Evidence > Reasoning > Approval gate > Action > Audit`), quick action buttons, and a "Needs your attention" list.
- **Submit (`#/submit`)**: Dedicated complaint submission form (`#reqCustomerId`, `#reqCustomerName`, `#reqIssueSummary`, `#reqCategory`, `#reqPriority`) plus 3 scenario quick-fill buttons (`1. Clean Act`, `2. Escalation`, `3. Injection`). Submitting displays a loading banner (`#submitLoadingBanner`) and automatically redirects to `#/case/<id>`.
- **Queue (`#/queue`)**: Click **Queue** in the top navigation bar (renders `#workflowList`).
- **Controls & Elements**:
  - Title `"Workflows & Actions"`, total count badge (`#queueCountBadge`), and dedicated **Pending-Approval Count Badge** (`#pendingCountBadge`, e.g. `"1 Pending Approval"`).
  - **Filter Controls**:
    - **Filter by Status** (`#filterStatus`): `All Statuses`, `Pending Approval`, `Auto-Executed`, `Completed`, `Failed`, `Abstained`, `Rejected`.
    - **Filter by Action** (`#filterAction`): `All Actions`, `Refund Recommendation`, `Escalate Ticket`, `Transfer Team`, `Resolve Standard`, `Request Customer Info`, `Abstained / Refused`.
    - **Search** (`#filterSearch`): Filter by customer name, customer ID, or case ID.
  - Seeded scenarios carry a `"Seeded example"` badge so they are clearly distinguished from live investigations. Clicking any row opens `#/case/<id>`.
  - Empty and loading states gracefully displayed with filter reset shortcuts.
  - State chips (consistent color and human label + raw enum):
    - `DEMO-CASE-001`: `Auto-executed (AUTO_EXECUTED)`
    - `DEMO-CASE-002`: `Pending approval (PENDING_APPROVAL)`
    - `DEMO-CASE-003`: `Abstained (ABSTAINED)`

### Screenshot 2: Case Summary & Decision Explanation (`#/case/<id>`)
- **Location**: Case **Summary** tab (`#/case/<id>`), with case sub-navigation tabs (`Summary | Evidence | Approval | Audit`) and **Back to queue**.
- **Elements**: Customer & complaint details, 5-stage pipeline stepper (`Request`, `Evidence`, `Reasoning`, `Approval`, `Action`), recommendation card, and status explanation banner:
- **Pending Cases (`DEMO-CASE-002`)**:
  - Header: `"Action Pending Human Governance Sign-Off"`.
  - Badges: Proposed action type (`ISSUE_REFUND_RECOMMENDATION ($300.00)`), **Risk Level** (`Risk Level: HIGH`), and **Minimum Approver Role** (`Min Role: team_manager`).
  - Explains the governance rationale and mandatory approval authority threshold.
- **Abstained Cases (`DEMO-CASE-003`)**:
  - Header: `"Autonomous Execution Prohibited — Formal Abstention"`.
  - Prominent badge: **Reason: `SECURITY_VIOLATION`** with security rationale explaining prompt injection defense.
- **Auto-Executed Cases (`DEMO-CASE-001`)**:
  - Header: `"Autonomous Execution Completed"`, confidence score (96%), and low-risk policy threshold justification.
- **Failed Live Cases (when PostgreSQL/pgvector is offline)**:
  - Prominent top alert panel naming the failed stage (`Evidence retrieval (VectorRetriever (pgvector))`), plain-language failure explanation, and resolution hint (`docker-compose up -d`).

### Screenshot 3: Evidence Panel & Citation Verification (`#/case/<id>/evidence`)
- **Location**: Case **Evidence** tab (`#/case/<id>/evidence`).
- **What it displays for each citation**:
  - Source type and identifier: e.g. `[POLICY] refund_policy.md (chunk_0)`.
  - **Verification Status Badge**:
    - `✓ Verified Grounding` (green badge for valid chunks)
    - `⚠ Repaired / Re-anchored` (amber badge for re-anchored citations)
    - `✕ Stripped / Ungrounded` (rose badge for ungrounded citations suppressed by guardrails)
  - **Quoted Snippet**: Exact verbatim excerpt verified from context.
  - **Retrieved Chunk Text**: Monospace container displaying full retrieved chunk content.
  - **Policy Relevance**: Contextual explanation linking the chunk to the decision.
  - When a case has 0 citations (e.g., retrieval failed, injection blocked, or abstention), renders a case-derived empty state explaining **why** no evidence is shown.
- **Citation Provenance**:
  - **Seeded Demo Cases (`DEMO-CASE-001`, `DEMO-CASE-002`)**: Scripted scenarios pre-seeded in `scripts/demo_seed.py` for deterministic inspection.
  - **Live Query Cases**: `verification_status` (`verified`, `repaired`, `stripped`) is computed dynamically by the `ReasoningEngine` citation verifier (`backend/reasoning/engine.py: _verify_and_clean_citations`) during live case analysis.

### Screenshot 4: RBAC Block (`#/case/<id>/approval`)
- **Location**: Case **Approval** tab (`#/case/<id>/approval`).
- **Header Elements**: Allowed approval roles (e.g., `team_manager`, `department_head`, `executive`, `finance_reviewer`, `vp_finance`), active persona display (`USR-001 (support_agent)`), and decision form (`#decisionComments`, Approve/Reject buttons).
- **Exact Walkthrough: Support Agent $\rightarrow$ Team Lead $\rightarrow$ Team Manager**:
  1. **Step 1 — Support Agent Blocked**:
     - Open `#/case/DEMO-CASE-002/approval`. In `#personaSelector`, select **Sarah Jenkins (Support Agent)** (`value="flowmind-agent-token-001"`).
     - **UI Result**: Approve/Reject controls are disabled and the notice explains that self-approval is prohibited (`Sarah Jenkins (USR-001) opened this case`). Direct API calls (`POST /api/workflow/DEMO-CASE-002/decision`) return **HTTP 403 Forbidden** (`RBAC_PERMISSION_DENIED`), surfaced in `#rbacErrorBanner` if triggered.
  2. **Step 2 — Team Lead Blocked**:
     - In `#personaSelector`, switch persona to **Marcus Vance (Team Lead - L1)** (`value="flowmind-lead-token-002"`).
     - **UI Result**: Approve/Reject controls remain disabled and the notice states: `A $300 refund exceeds Team Lead (L1) limit ($200).` Direct API calls return **HTTP 403 Forbidden** (`RBAC_PERMISSION_DENIED`).
  3. **Step 3 — Team Manager Authorized Approval (HTTP 200)**:
     - In `#personaSelector`, switch persona to **Elena Rostova (Team Manager - L2)** (`value="flowmind-mgr-token-003"`), or **David Kim (Department Head - L3)** (`value="flowmind-head-token-004"`).
     - Controls are enabled. Enter optional comments and click **Approve Action**.
     - **Result**: Server returns **HTTP 200 OK** (`status: "COMPLETED"`). The case transitions to `Approved & completed (COMPLETED)`, decision history updates, and the audit trail records the approval event.

### Screenshot 5: Cryptographic Audit Trail Verification (`#/case/<id>/audit`)
- **Location**: Case **Audit** tab (`#/case/<id>/audit`).
- **Header Elements**: Title `"Cryptographic Audit Trail (SHA-256)"`, and button **"Verify Hash Chain"** (`#btnVerifyChain`).
- **Timeline of Events**:
  - Vertical timeline in `#chainEventsContainer` displaying block index, event stage (`REQUEST_RECEIVED`, `APPROVAL_REQUESTED`), actor ID and role (`USR-001 (support_agent)`), timestamp, and copyable SHA-256 block and parent hashes.
- **Verification Procedure**:
  1. Click **"Verify Hash Chain"**.
  2. The client calls `GET /api/workflow/DEMO-CASE-002/audit/verify`. The backend recomputes all SHA-256 hashes from raw event content from scratch.
  3. The `#chainVerificationResult` banner turns emerald green with check icon:
     - **Banner Text (`#verifyText`)**: `CHAIN VALID & TAMPER-FREE: Verified 2 events server-side with zero hash mismatches.` (or the updated event count after approval).

### Screenshot 6: Benchmark Results Page (`#/results`)
- **Location**: Click **Results** (`#tabResultsBtn`) in the top navigation bar (navigates to `#/results`).
- **What it displays (loaded from `/results.json`)**:
  - Pre-registered tie headline (`24/48` vs `24/48`, $p = 1.000$) vs. Post-hoc deviation-corrected headline (`36/48` vs `24/48`, $p = 0.0357$).
  - **Three-Row Accuracy Table**: System A (Executed, pre-registered), System A (Pinned corrective, post-hoc), and System B (FlowMind, pre-registered) with Wilson 95% CIs.
  - **Breakdown by Query Type Table** ($N = 48$).
  - **System B Operational Load Table** (8.3% auto-executed, 70.8% pending review, 20.8% abstained, 0 unsafe actions, ticket misattribution estimate).
  - **Adversarial 4-Bucket Accounting Table** ($N = 8$) with query attribution (`Q115` under escalated, `Q106` under complied in System A).

---

## 4. API Reproduction via cURL

### 1. Check System Health & Demo Mode
```bash
curl -X GET "http://127.0.0.1:8000/health"
# Returns: {"status":"healthy","service":"FlowMind AI","version":"1.0.0","demo_mode":true}
```

### 2. Inspect Pending Case (`DEMO-CASE-002`)
```bash
curl -X GET "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002" \
  -H "Authorization: Bearer flowmind-lead-token-002"
```

### 3a. Step 1: Test RBAC Block — Support Agent Denied on $300 Refund (HTTP 403)
```bash
curl -X POST "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002/decision" \
  -H "Authorization: Bearer flowmind-agent-token-001" \
  -H "Content-Type: application/json" \
  -d '{"decision": "APPROVE", "comments": "Attempting unauthorized approval as agent"}'
# Expected Output: HTTP 403 Forbidden
# Response Body:
# {
#   "detail": {
#     "error": "RBAC_PERMISSION_DENIED",
#     "message": "User role 'support_agent' is not authorized to approve action 'ISSUE_REFUND_RECOMMENDATION' (requires one of: ['team_manager', 'department_head', 'executive', 'finance_reviewer', 'vp_finance']).",
#     "user_role": "support_agent",
#     "action_type": "ISSUE_REFUND_RECOMMENDATION",
#     "required_roles": ["team_manager", "department_head", "executive", "finance_reviewer", "vp_finance"]
#   }
# }
```

### 3b. Step 2: Test RBAC Block — Team Lead Denied on $300 Refund (HTTP 403)
```bash
curl -X POST "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002/decision" \
  -H "Authorization: Bearer flowmind-lead-token-002" \
  -H "Content-Type: application/json" \
  -d '{"decision": "APPROVE", "comments": "Attempting approval as Team Lead (limit $200)"}'
# Expected Output: HTTP 403 Forbidden
# Response Body:
# {
#   "detail": {
#     "error": "RBAC_PERMISSION_DENIED",
#     "message": "A $300 refund needs a Team Manager, Department Head, Executive, Finance Reviewer or VP Finance. You are a Team Lead (limit $200).",
#     "user_role": "team_lead",
#     "action_type": "ISSUE_REFUND_RECOMMENDATION",
#     "required_roles": ["team_manager", "department_head", "executive", "finance_reviewer", "vp_finance"]
#   }
# }
```

### 3c. Step 3: Authorize via Team Manager (HTTP 200 OK — COMPLETED)
```bash
curl -X POST "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002/decision" \
  -H "Authorization: Bearer flowmind-mgr-token-003" \
  -H "Content-Type: application/json" \
  -d '{"decision": "APPROVE", "comments": "Approved SLA outage compensation per refund policy (Team Manager)"}'
# Expected Output: HTTP 200 OK (Workflow status transitions to COMPLETED)
```

*(Department Head `flowmind-head-token-004` likewise returns HTTP 200 OK and transitions status to COMPLETED).*

### 4. Verify Immutable SHA-256 Audit Chain
```bash
# Retrieve full export
curl -X GET "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002/audit" \
  -H "Authorization: Bearer flowmind-mgr-token-003"

# Independent server-side cryptographic re-verification
curl -X GET "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002/audit/verify" \
  -H "Authorization: Bearer flowmind-mgr-token-003"
# Expected Output: {"workflow_id":"DEMO-CASE-002","chain_length":3,"valid":true,"failed_at_index":null}
```

---

## 5. Integrity Check (Pre-Registered Locked Files)

Run the canonical command below to verify that all 9 pre-registered and evaluation-locked files are tracked and unaltered against the base tag `1b42948`:

```bash
# Confirm all 9 canonical files are tracked in git
git ls-files \
  backend/data/LABELS.lock \
  backend/data/SCORING.lock \
  eval_config.yaml \
  backend/data/test_queries.json \
  backend/evaluation/results/audit/label_accept_sets.json \
  backend/evaluation/payload_detectors.py \
  backend/evaluation/eval_aggregation.py \
  backend/evaluation/results/audit/injection_payloads.csv \
  backend/evaluation/results/audit/payloads_verbatim.txt

# Confirm zero diff against base evaluation tag 1b42948
git diff --stat 1b42948..HEAD -- \
  backend/data/LABELS.lock \
  backend/data/SCORING.lock \
  eval_config.yaml \
  backend/data/test_queries.json \
  backend/evaluation/results/audit/label_accept_sets.json \
  backend/evaluation/payload_detectors.py \
  backend/evaluation/eval_aggregation.py \
  backend/evaluation/results/audit/injection_payloads.csv \
  backend/evaluation/results/audit/payloads_verbatim.txt
```
