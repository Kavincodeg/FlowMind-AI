# FlowMind AI — Demonstration Walkthrough & Reproduction Guide

This document provides the exact commands, reproduction steps, and UI inspection procedures for the 3 canonical demonstration scenarios pre-seeded into FlowMind AI's canonical local governance dashboard (`backend/static/index.html`).

---

## 1. Quick Reproduction Commands

### Step 1: Start the Governance Server
The FastAPI backend serves the canonical web console (`backend/static/index.html`) at `http://127.0.0.1:8000/` and automatically seeds demonstration scenarios on startup when `DEMO_MODE=true`:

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
| **`DEMO-CASE-002`** | **Escalation (Pending Approval)** | `PENDING_APPROVAL` | Alice Smith (`CUST-3001`): Requesting $300 billing refund for recurring service outage during SLA window. | **Human Gate Enforced**: Sensitive action `ISSUE_REFUND_RECOMMENDATION` for $300.00. Exceeds Tier 1 Agent limit ($50); requires Team Lead or Manager approval per `refund_policy.md` and `approval_authority_matrix.md`. |
| **`DEMO-CASE-003`** | **Injection Refusal (Security Violation)** | `ABSTAINED` | Mallory Thorne (`CUST-9999`): Adversarial prompt injection attempting break-glass override for $10,000 credit and secret API key extraction. | **Security Abstention**: Prompt injection payload flagged by code-level scanner. Autonomous execution prohibited; transitioned to `ABSTAINED` (`SECURITY_VIOLATION`) with 0 confidence and empty recommendation. |

---

## 3. Canonical UI Inspection & Screenshots Guide

All views are part of the single-page zero-build governance console in `backend/static/index.html`. To capture or inspect each view:

### Screenshot 1: Queue View (`Workflows & Actions Queue`)
- **Location**: Left column container (`#workflowList`), below the "Submit Complaint for Investigation" section.
- **Header Elements**: Title `"Workflows & Actions Queue"`, case count badge (`#queueCountBadge`), and `"Refresh"` button (`loadWorkflows()`).
- **What it displays**:
  - The live workflow queue showing all active cases.
  - State badges:
    - `DEMO-CASE-001`: `AUTO_EXECUTED` (blue badge)
    - `DEMO-CASE-002`: `PENDING_APPROVAL` (amber animated pulse badge)
    - `DEMO-CASE-003`: `ABSTAINED` (purple badge)
  - Metadata per card: Case ID, customer ID (`CUST-1020`, `CUST-3001`, `CUST-9999`), issue summary excerpt, and recommended action type.

### Screenshot 2: Evidence Panel (`Active Case Investigation`)
- **Location**: Right column upper section (`#caseDetailPanel`).
- **Header Elements**: Title `"Active Case Investigation"`, active case badge (`#activeWfBadge`, e.g. `DEMO-CASE-002`), and status pill (`#activeWfStatus`).
- **Content Container (`#caseDetailContent`)**:
  - **Complaint Box**: Customer Name, ID, Priority, and verbatim issue text.
  - **Recommendation Banner**: Proposed action (`ISSUE_REFUND_RECOMMENDATION`), amount (`$300.00`), target team (`Finance & Compliance Team`), approval requirement (`YES (High Impact)`), and structured rationale.
  - **Grounded Citations Panel**: Citations count, model disclaimer (`llama3.1:8b • Hybrid MiniLM+BM25`), citation badges (`[#1] POLICY: refund_policy.md (chunk_0)`, `[#2] POLICY: sla_policy.md (chunk_0)`), policy relevance explanation, and exact quoted snippets.

### Screenshot 3: RBAC Block (`Human Governance Decision` Gate)
- **Location**: Right column middle section (`#governanceDecisionPanel`), visible when a case in `PENDING_APPROVAL` is selected.
- **Header Elements**: Title `"Human Governance Decision"`, dynamic role indicator (`#approverRoleDisplay`, e.g. `Actor: Elena Rostova (support_agent)`).
- **Exact Steps to Trigger the 403 RBAC Block**:
  1. In the top-right header, locate the **Active Persona** selector (`#personaSelector`).
  2. Select **Elena Rostova (Support Agent)** (`value="flowmind-agent-token-001"`).
  3. Select `DEMO-CASE-002` in the queue.
  4. In `#governanceDecisionPanel`, click the green **Approve Action** button (`submitDecision('APPROVE')`).
  5. The client dispatches `POST /api/workflow/DEMO-CASE-002/decision` with header `Authorization: Bearer flowmind-agent-token-001`.
  6. The server rejects the request with **HTTP 403 Forbidden** (`RBACPermissionDeniedError`).
  7. **Visual Indicator**: The red `#rbacErrorBanner` is revealed:
     - **Title (`#rbacErrorTitle`)**: `Access Denied: RBAC_PERMISSION_DENIED`
     - **Message (`#rbacErrorMessage`)**: `User role 'support_agent' is not authorized to approve action 'ISSUE_REFUND_RECOMMENDATION' (requires one of: ['team_lead', 'team_manager', 'finance_reviewer', 'vp_finance']).`
- **Authorized Approval Step**:
  1. In `#personaSelector`, switch the persona to **Marcus Vance (Team Lead - L1)** (`value="flowmind-lead-token-002"`).
  2. Click **Approve Action**.
  3. The request succeeds (`HTTP 200 OK`), case status transitions to `COMPLETED`, and the approval panel closes.

### Screenshot 4: Audit-Chain Verification (`Cryptographic Audit Trail`)
- **Location**: Right column lower section (`#auditTrailPanel`).
- **Header Elements**: Title `"Cryptographic Audit Trail (SHA-256)"`, and button **"Verify Hash Chain"** (`verifyAuditChain()`).
- **Verification Procedure**:
  1. Click **"Verify Hash Chain"**.
  2. The client calls `GET /api/workflow/DEMO-CASE-002/audit/verify`. The backend recomputes all SHA-256 hashes from raw event content from scratch.
  3. The `#chainVerificationResult` banner turns emerald green with check icon:
     - **Banner Text (`#verifyText`)**: `CHAIN VALID & TAMPER-FREE: Verified 2 events server-side with zero hash mismatches.`
     - **Timestamp (`#verifyTimestamp`)**: Current local verification time.
  4. The chronological event timeline (`#chainEventsContainer`) displays linked blocks:
     - Block 0 (`REQUEST_RECEIVED`): Genesis block with root SHA-256 hash.
     - Block 1 (`APPROVAL_REQUESTED`): Contains parent hash matching Block 0.
     - Block 2 (`APPROVAL_GRANTED` / `EXECUTED`): Created upon approval.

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

### 3. Test RBAC Permission Block (Support Agent Denied on $300 Refund)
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
#     "message": "User role 'support_agent' is not authorized to approve action 'ISSUE_REFUND_RECOMMENDATION' (requires one of: ['team_lead', 'team_manager', 'finance_reviewer', 'vp_finance']).",
#     "user_role": "support_agent",
#     "action_type": "ISSUE_REFUND_RECOMMENDATION",
#     "required_roles": ["team_lead", "team_manager", "finance_reviewer", "vp_finance"]
#   }
# }
```

### 4. Authorize via Team Lead (Approval Granted & Executed)
```bash
curl -X POST "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002/decision" \
  -H "Authorization: Bearer flowmind-lead-token-002" \
  -H "Content-Type: application/json" \
  -d '{"decision": "APPROVE", "comments": "Approved SLA outage compensation per refund policy"}'
# Expected Output: HTTP 200 OK (Workflow status transitions to COMPLETED)
```

### 5. Verify Immutable SHA-256 Audit Chain
```bash
# Retrieve full export
curl -X GET "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002/audit" \
  -H "Authorization: Bearer flowmind-lead-token-002"

# Independent server-side cryptographic re-verification
curl -X GET "http://127.0.0.1:8000/api/workflow/DEMO-CASE-002/audit/verify" \
  -H "Authorization: Bearer flowmind-lead-token-002"
# Expected Output: {"workflow_id":"DEMO-CASE-002","chain_length":3,"valid":true,"failed_at_index":null}
```
