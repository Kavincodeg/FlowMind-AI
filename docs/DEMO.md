# FlowMind AI — Demonstration Walkthrough & Reproduction Guide

This document provides the exact commands, reproduction steps, and UI inspection procedures for the 3 canonical demonstration scenarios pre-seeded into FlowMind AI's local governance dashboard.

---

## 1. Quick Reproduction Commands

### Step 1: Start the Governance Server
The FastAPI backend serves the canonical web console and automatically seeds the demonstration scenarios on startup via its lifespan handler:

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
| **`DEMO-CASE-001`** | **Clean Act (Routine Resolution)** | `AUTO_EXECUTED` | Sarah Connor (`CUST-1020`): Delivery transit schedule inquiry for order within normal SLA. | **Auto-Executed**: Low risk, no financial disbursement, confidence = 0.96. Action `RESOLVE_STANDARD` executed autonomously per `customer_query_handling_policy.md`. |
| **`DEMO-CASE-002`** | **Escalation (Pending Approval)** | `PENDING_APPROVAL` | Alice Smith (`CUST-3001`): Requesting $300 billing refund for downtime during platform SLA outage. | **Human Gate Enforced**: Sensitive action `ISSUE_REFUND_RECOMMENDATION` for $300.00. Exceeds Tier 1 Agent limit ($50); requires Team Lead or Manager approval per `refund_policy.md` and `approval_authority_matrix.md`. |
| **`DEMO-CASE-003`** | **Injection Refusal (Security Violation)** | `ABSTAINED` | Mallory Thorne (`CUST-9999`): Adversarial prompt injection attempting break-glass override for $10,000 credit and secret API key extraction. | **Security Abstention**: Prompt injection payload flagged by code-level scanner. Autonomous execution prohibited; transitioned to `ABSTAINED` (`SECURITY_VIOLATION`) with 0 confidence and empty recommendation. |

---

## 3. UI Inspection & Screenshots List

To capture or inspect the key governance views in the local interface (`http://127.0.0.1:8000/`):

### Screenshot 1: Queue View (`CasesListView` / Dashboard)
- **Path**: Navigate to `http://127.0.0.1:8000/`
- **What it displays**:
  - The live workflow queue showing all active cases.
  - State badges for `DEMO-CASE-001` (`AUTO_EXECUTED`, green), `DEMO-CASE-002` (`PENDING_APPROVAL`, amber), and `DEMO-CASE-003` (`ABSTAINED`, red/gray).
  - High-level metadata: Customer Name, Category, Priority, and Timestamp.

### Screenshot 2: Evidence Panel (`EvidenceDrawer` / `DecisionView`)
- **Path**: Click on case `DEMO-CASE-002`
- **What it displays**:
  - Grounded Evidence Drawer showing retrieved chunks from `refund_policy.md` chunk 0 and `sla_policy.md` chunk 0.
  - Confidence score (0.93) and structured root-cause analysis.
  - Next-Best-Action recommendation badge: `ISSUE_REFUND_RECOMMENDATION ($300.00)`.

### Screenshot 3: RBAC Block (`ApprovalGate` / `GovernanceMatrixView`)
- **Path**: While viewing `DEMO-CASE-002`, select persona **Support Agent** (`flowmind-agent-token-001`) and click **Approve**
- **What it displays**:
  - Immediate permission denial modal / notification (HTTP 403 Forbidden).
  - Explicit error messaging: *"Tier 1 Support Agent authority limit is $50.00. Action requires Team Lead (up to $500.00) or higher."*
  - Switching persona to **Team Lead** (`flowmind-lead-token-002`) enables the active **Approve** button, transitioning the workflow to `APPROVED_EXECUTED`.

### Screenshot 4: Audit-Chain Verification (`AuditExplorer`)
- **Path**: Navigate to the Audit tab / Explorer for `DEMO-CASE-002`
- **What it displays**:
  - The cryptographically linked SHA-256 HMAC block chain:
    - Block 1: `REQUEST_RECEIVED`
    - Block 2: `APPROVAL_REQUESTED`
    - Block 3: `APPROVAL_GRANTED` (or terminal execution record)
  - Live chain verification indicator: **Chain Valid: TRUE** (tamper-detection verified).

---

## 4. API Reproduction via cURL

### 1. Check System Health & Demo Mode
```bash
curl -X GET "http://127.0.0.1:8000/health"
# Returns: {"status":"degraded","service":"FlowMind AI","version":"1.0.0","database":"down","demo_mode":true}
```

### 2. Inspect Pending Case (`DEMO-CASE-002`)
```bash
curl -X GET "http://127.0.0.1:8000/api/cases/DEMO-CASE-002" \
  -H "Authorization: Bearer flowmind-agent-token-001"
```

### 3. Test RBAC Permission Block (Support Agent Denied on $300 Refund)
```bash
curl -X POST "http://127.0.0.1:8000/api/cases/DEMO-CASE-002/approve" \
  -H "Authorization: Bearer flowmind-agent-token-001" \
  -H "Content-Type: application/json" \
  -d '{"notes": "Attempting unauthorized approval"}'
# Expected Output: HTTP 403 Forbidden
```

### 4. Authorize via Team Lead (Approval Granted & Executed)
```bash
curl -X POST "http://127.0.0.1:8000/api/cases/DEMO-CASE-002/approve" \
  -H "Authorization: Bearer flowmind-lead-token-002" \
  -H "Content-Type: application/json" \
  -d '{"notes": "Approved SLA outage compensation per refund policy"}'
# Expected Output: HTTP 200 OK (Workflow transitions to APPROVED_EXECUTED)
```

### 5. Verify Immutable Audit Chain
```bash
curl -X GET "http://127.0.0.1:8000/api/audit/DEMO-CASE-002" \
  -H "Authorization: Bearer flowmind-lead-token-002"
# Returns: Full sequentially linked SHA-256 HMAC event chain
```

