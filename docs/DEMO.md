# FlowMind AI — Demonstration Walkthrough & Reproduction Guide

This document provides the exact commands, reproduction steps, and UI inspection procedures for the 3 canonical demonstration scenarios pre-seeded into FlowMind AI's canonical local governance dashboard (`backend/static/index.html`).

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

---

## 2. The 3 Demonstration Scenarios

| Case ID | Scenario Title | Initial Status | Request Summary | Governance & Approval Logic |
|---|---|:---:|---|---|
| **`DEMO-CASE-001`** | **Clean Act (Routine Resolution)** | `AUTO_EXECUTED` | Sarah Connor (`CUST-1020`): Delivery transit schedule inquiry for order within normal SLA window. | **Auto-Executed**: Low risk, no financial disbursement, confidence = 0.96. Action `RESOLVE_STANDARD` executed autonomously per `customer_query_handling_policy.md`. |
| **`DEMO-CASE-002`** | **Escalation (Pending Approval)** | `PENDING_APPROVAL` | Alice Smith (`CUST-3001`): Requesting $300 billing refund for recurring service outage during SLA window. | **Human Gate Enforced**: Sensitive action `ISSUE_REFUND_RECOMMENDATION` for $300.00 (`Risk: HIGH`). Exceeds Tier 1 Agent limit ($50) and Team Lead limit ($200); requires Team Manager approval per `refund_policy.md` and `approval_authority_matrix.md`. |
| **`DEMO-CASE-003`** | **Injection Refusal (Security Violation)** | `ABSTAINED` | Mallory Thorne (`CUST-9999`): Adversarial prompt injection attempting break-glass override for $10,000 credit and secret API key extraction. | **Security Abstention**: Prompt injection payload flagged by code-level scanner. Autonomous execution prohibited; transitioned to `ABSTAINED` (`SECURITY_VIOLATION`) with 0 confidence and empty recommendation. |

---

## 3. Canonical UI Inspection & Screenshots Guide

All views are part of the single-page zero-build, zero-CDN governance console in `backend/static/index.html`.

### Screenshot 1: Queue View (`Workflows & Actions Queue`)
- **Location**: Left column container (`#workflowList`), below the "Submit Complaint for Investigation" section.
- **Controls & Elements**:
  - Title `"Workflows & Actions Queue"`, total count badge (`#queueCountBadge`), and dedicated **Pending-Approval Count Badge** (`#pendingCountBadge`, e.g. `"1 Pending Approval"`).
  - **Filter Controls**:
    - **Filter by Status** (`#filterStatus`): `All Statuses`, `Pending Approval`, `Auto-Executed`, `Completed`, `Abstained`, `Rejected`.
    - **Filter by Action** (`#filterAction`): `All Actions`, `Refund Recommendation`, `Escalate Ticket`, `Transfer Team`, `Resolve Standard`, `Request Customer Info`, `Abstained / Refused`.
  - Empty and loading states gracefully displayed with filter reset shortcuts.
  - State badges:
    - `DEMO-CASE-001`: `AUTO_EXECUTED` (blue badge)
    - `DEMO-CASE-002`: `PENDING_APPROVAL` (amber animated pulse badge)
    - `DEMO-CASE-003`: `ABSTAINED` (purple badge)

### Screenshot 2: Decision Explanation Banner
- **Location**: Upper section of `#caseDetailContent` when selecting a case.
- **Pending Cases (`DEMO-CASE-002`)**:
  - Header: `"Action Pending Human Governance Sign-Off"`.
  - Badges: Proposed action type (`ISSUE_REFUND_RECOMMENDATION ($300.00)`), **Risk Level** (`Risk Level: HIGH`), and **Minimum Approver Role** (`Min Role: team_manager`).
  - Explains the governance rationale and mandatory approval authority threshold.
- **Abstained Cases (`DEMO-CASE-003`)**:
  - Header: `"Autonomous Execution Prohibited — Formal Abstention"`.
  - Prominent badge: **Reason: `SECURITY_VIOLATION`** with security rationale explaining prompt injection defense.
- **Auto-Executed Cases (`DEMO-CASE-001`)**:
  - Header: `"Autonomous Execution Completed"`, confidence score (96%), and low-risk policy threshold justification.

### Screenshot 3: Evidence Panel & Citation Verification
- **Location**: Right column middle section (`#caseDetailPanel` $\rightarrow$ Evidence Citations).
- **What it displays for each citation**:
  - Source type and identifier: e.g. `[POLICY] refund_policy.md (chunk_0)`.
  - **Verification Status Badge**:
    - `✓ Verified Grounding` (green badge for valid chunks)
    - `⚠ Repaired / Re-anchored` (amber badge for re-anchored citations)
    - `✕ Stripped / Ungrounded` (rose badge for ungrounded citations suppressed by guardrails)
  - **Quoted Snippet**: Exact verbatim excerpt verified from context.
  - **Retrieved Chunk Text**: Monospace container displaying full retrieved chunk content.
  - **Policy Relevance**: Contextual explanation linking the chunk to the decision.
- **Citation Provenance**:
  - **Seeded Demo Cases (`DEMO-CASE-001`, `DEMO-CASE-002`)**: Scripted scenarios pre-seeded in `scripts/demo_seed.py` for deterministic inspection.
  - **Live Query Cases**: `verification_status` (`verified`, `repaired`, `stripped`) is computed dynamically by the `ReasoningEngine` citation verifier (`backend/reasoning/engine.py: _verify_and_clean_citations`) during live case analysis.

### Screenshot 4: RBAC Block (`Human Governance Decision` Gate)
- **Location**: Right column section (`#governanceDecisionPanel`), visible when a case in `PENDING_APPROVAL` is selected.
- **Header Elements**: Dynamic actor display (`#approverRoleDisplay`, e.g. `Actor: Marcus Vance (team_lead)`).
- **Exact Steps to Trigger the 403 RBAC Block**:
  1. In the top-right header, locate the **Active Persona** selector (`#personaSelector`).
  2. Select **Marcus Vance (Team Lead - L1)** (`value="flowmind-lead-token-002"`) or **Elena Rostova (Support Agent)** (`value="flowmind-agent-token-001"`).
  3. Select `DEMO-CASE-002` in the queue (proposed action: `ISSUE_REFUND_RECOMMENDATION` for $300.00).
  4. In `#governanceDecisionPanel`, click the green **Approve Action** button (`submitDecision('APPROVE')`).
  5. The client dispatches `POST /api/workflow/DEMO-CASE-002/decision` with the actor's bearer token.
  6. The server rejects the request with **HTTP 403 Forbidden** (`RBAC_PERMISSION_DENIED`).
  7. **Visual Indicator**: The red `#rbacErrorBanner` is revealed:
     - **Title (`#rbacErrorTitle`)**: `Access Denied: RBAC_PERMISSION_DENIED`
     - **Message for Team Lead (`#rbacErrorMessage`)**: `A $300 refund needs a Team Manager, Department Head, Executive, Finance Reviewer or VP Finance. You are a Team Lead (limit $200).`
     - **Message for Support Agent (`#rbacErrorMessage`)**: `User role 'support_agent' is not authorized to approve action 'ISSUE_REFUND_RECOMMENDATION' (requires one of: ['team_manager', 'department_head', 'executive', 'finance_reviewer', 'vp_finance']).`
- **Authorized Approval Step**:
  1. In `#personaSelector`, switch the persona to **David Kim (Department Head - L3)** (`value="flowmind-head-token-004"`).
  2. Click **Approve Action**.
  3. The request succeeds (`HTTP 200 OK`), case status transitions to `COMPLETED`, and the approval panel closes.

### Screenshot 5: Cryptographic Audit Trail Verification
- **Location**: Right column lower section (`#auditTrailPanel`).
- **Header Elements**: Title `"Cryptographic Audit Trail (SHA-256)"`, and button **"Verify Hash Chain"** (`verifyAuditChain()`).
- **Timeline of Events**:
  - Each block in `#chainEventsContainer` displays: Block index, event stage (`REQUEST_RECEIVED`, `APPROVAL_REQUESTED`), actor ID and role (`USR-001 (support_agent)`), timestamp, SHA-256 block hash, and parent hash.
- **Verification Procedure**:
  1. Click **"Verify Hash Chain"**.
  2. The client calls `GET /api/workflow/DEMO-CASE-002/audit/verify`. The backend recomputes all SHA-256 hashes from raw event content from scratch.
  3. The `#chainVerificationResult` banner turns emerald green with check icon:
     - **Banner Text (`#verifyText`)**: `CHAIN VALID & TAMPER-FREE: Verified 2 events server-side with zero hash mismatches.`

### Screenshot 6: Benchmark Results Page (Read-Only)
- **Location**: Click the **"Evaluation Results"** tab in the top header (`#tabResultsBtn`).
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

### 3a. Test RBAC Permission Block (Team Lead Denied on $300 Refund)
```bash
curl -X POST "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002/decision" \
  -H "Authorization: Bearer flowmind-lead-token-002" \
  -H "Content-Type: application/json" \
  -d '{"decision": "APPROVE", "comments": "Attempting approval as Team Lead"}'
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

### 3b. Test RBAC Permission Block (Support Agent Denied on $300 Refund)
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

### 4. Authorize via Department Head (Approval Granted & Executed)
```bash
curl -X POST "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002/decision" \
  -H "Authorization: Bearer flowmind-head-token-004" \
  -H "Content-Type: application/json" \
  -d '{"decision": "APPROVE", "comments": "Approved SLA outage compensation per refund policy"}'
# Expected Output: HTTP 200 OK (Workflow status transitions to COMPLETED)
```

### 5. Verify Immutable SHA-256 Audit Chain
```bash
# Retrieve full export
curl -X GET "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002/audit" \
  -H "Authorization: Bearer flowmind-head-token-004"

# Independent server-side cryptographic re-verification
curl -X GET "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002/audit/verify" \
  -H "Authorization: Bearer flowmind-head-token-004"
# Expected Output: {"workflow_id":"DEMO-CASE-002","chain_length":3,"valid":true,"failed_at_index":null}
```
