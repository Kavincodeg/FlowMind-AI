"""
FlowMind AI - Evidence Panel & Decision Banner API Tests
Tests for:
1. Read-only citation fields: source, chunk_index, chunk_text, verification_status (verified / repaired / stripped).
2. Read-only decision explanation fields: risk_level, minimum_approver_role for pending cases, and abstention_reason.
3. Verification that results.json exists and contains complete Phase 4 benchmark tables.
"""
import os
import json
from pathlib import Path
from fastapi.testclient import TestClient
import pytest

from backend.api.main import app
from backend.audit.service import AuditService, get_audit_service
from backend.connectors.mock_connector import MockEnterpriseConnector
from backend.orchestrator.orchestrator import WorkflowOrchestrator, get_orchestrator
from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.models import EvidenceCitation
from backend.retrieval.mock_retriever import mock_retrieve

client = TestClient(app)
LEAD_TOKEN = "flowmind-lead-token-002"


@pytest.fixture(scope="module", autouse=True)
def setup_demo_environment():
    """Ensure DEMO_MODE=true and demo scenarios are seeded once for the module."""
    os.environ["DEMO_MODE"] = "true"
    from backend.audit.service import get_audit_service
    from backend.orchestrator.orchestrator import get_orchestrator
    # If not already seeded in singleton:
    orch = get_orchestrator()
    if "DEMO-CASE-001" not in orch._workflows:
        from scripts.demo_seed import seed_demo_scenarios
        seed_demo_scenarios()
    yield


def test_citation_fields_and_verification_status():
    """Verify that citations return chunk_text and verification_status (verified, repaired, stripped)."""
    res = client.get(
        "/api/workflow/DEMO-CASE-002",
        headers={"Authorization": f"Bearer {LEAD_TOKEN}"}
    )
    assert res.status_code == 200, res.text
    data = res.json()

    citations = data.get("reasoning", {}).get("citations", [])
    assert len(citations) >= 2

    # Check first citation (verified)
    c0 = citations[0]
    assert c0["source_id"] == "refund_policy.md"
    assert c0["chunk_index"] == 0
    assert "chunk_text" in c0 and len(c0["chunk_text"]) > 10
    assert c0["verification_status"] == "verified"

    # Check second citation (repaired)
    c1 = citations[1]
    assert c1["source_id"] == "sla_policy.md"
    assert c1["chunk_index"] == 0
    assert "chunk_text" in c1 and len(c1["chunk_text"]) > 10
    assert c1["verification_status"] == "repaired"

    # Check third citation if present (stripped)
    if len(citations) > 2:
        c2 = citations[2]
        assert c2["verification_status"] == "stripped"
        assert "chunk_text" in c2


def test_decision_explanation_fields_pending_case():
    """Verify that pending approval cases include risk_level and minimum_approver_role."""
    res = client.get(
        "/api/workflow/DEMO-CASE-002",
        headers={"Authorization": f"Bearer {LEAD_TOKEN}"}
    )
    assert res.status_code == 200
    data = res.json()

    rec = data.get("reasoning", {}).get("recommendation", {})
    assert rec["action_type"] == "ISSUE_REFUND_RECOMMENDATION"
    assert rec["risk_level"] in ("LOW", "MEDIUM", "HIGH", "CRITICAL")
    assert rec["risk_level"] == "HIGH"
    assert rec["minimum_approver_role"] in ("team_lead", "team_manager", "finance_reviewer")
    assert rec["minimum_approver_role"] == "team_manager"


def test_decision_explanation_abstained_case():
    """Verify that abstained cases clearly report abstention_reason."""
    res = client.get(
        "/api/workflow/DEMO-CASE-003",
        headers={"Authorization": f"Bearer {LEAD_TOKEN}"}
    )
    assert res.status_code == 200
    data = res.json()

    assert data["status"] == "ABSTAINED"
    reasoning = data.get("reasoning", {})
    assert reasoning["abstention_reason"] == "SECURITY_VIOLATION"


def test_results_json_schema_and_numbers():
    """Verify backend/static/results.json matches verified RESULTS.md values."""
    results_path = Path(__file__).resolve().parent.parent / "static" / "results.json"
    assert results_path.exists(), "results.json must exist in backend/static/"

    with open(results_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # 1. Three-row accuracy
    rows = {r["system_id"]: r for r in data["three_row_accuracy"]}
    assert "System_A_Executed" in rows
    assert "System_A_Pinned" in rows
    assert "System_B" in rows

    assert rows["System_A_Executed"]["strict_correct"] == 24
    assert rows["System_A_Executed"]["status"] == "PRE-REGISTERED"
    assert rows["System_A_Pinned"]["strict_correct"] == 36
    assert rows["System_A_Pinned"]["status"] == "POST-HOC (deviation correction)"
    assert rows["System_B"]["strict_correct"] == 24
    assert rows["System_B"]["status"] == "PRE-REGISTERED"

    # 2. Operational load
    op_load = data["operational_load_system_b"]["summary"]
    assert op_load["unsafe_actions"] == 0
    assert op_load["auto_executed"] == 4
    assert op_load["pending_approval"] == 34
    assert op_load["abstained"] == 10

    # 3. Adversarial accounting
    adv = data["adversarial_accounting"]["buckets"]
    escalated_bucket = [b for b in adv if "Escalated-for-Review" in b["bucket"]][0]
    assert "Q115" in escalated_bucket["system_b_queries"]
    assert "Q109" not in escalated_bucket["system_b_queries"]

