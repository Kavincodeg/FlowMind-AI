"""
Tests for hosted-demo live-run guard (DISABLE_LIVE_RUNS) and lazy embedder import.
"""
from __future__ import annotations

import os
import subprocess
import sys
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.audit.service import AuditService, get_audit_service
from backend.connectors.mock_connector import MockEnterpriseConnector
from backend.orchestrator.orchestrator import WorkflowOrchestrator, get_orchestrator
from backend.reasoning.engine import ReasoningEngine
from backend.retrieval.mock_retriever import mock_retrieve

client = TestClient(app)

AGENT_TOKEN = "flowmind-agent-token-001"
LEAD_TOKEN = "flowmind-lead-token-002"
ADMIN_TOKEN = "flowmind-admin-token-008"

SAMPLE_PAYLOAD = {
    "customer_id": "CUST-1020",
    "customer_name": "Sarah Connor",
    "issue_summary": "Delivery inquiry for standard shipment within SLA window.",
    "category": "delivery",
    "priority": "low",
}


@pytest.fixture
def isolated_orchestrator():
    """Configure an isolated orchestrator + audit service using mock_retrieve."""
    test_audit = AuditService()
    test_orch = WorkflowOrchestrator(
        reasoning_engine=ReasoningEngine(retriever_fn=mock_retrieve),
        connector=MockEnterpriseConnector(simulate_latency_ms=0.0),
        audit_service=test_audit,
    )
    app.dependency_overrides[get_orchestrator] = lambda: test_orch
    app.dependency_overrides[get_audit_service] = lambda: test_audit
    yield test_orch, test_audit
    app.dependency_overrides.clear()


@pytest.mark.parametrize("flag_value", ["true", "TRUE", "True"])
def test_guard_on_returns_503_without_workflow_audit_or_embedder(isolated_orchestrator, flag_value):
    test_orch, test_audit = isolated_orchestrator

    def fail_if_called(*args, **kwargs):
        raise AssertionError("Embedder must not be called when DISABLE_LIVE_RUNS=true")

    with patch.dict(os.environ, {"DEMO_MODE": "true", "DISABLE_LIVE_RUNS": flag_value}):
        with (
            patch("backend.retrieval.embedder.get_embedder", side_effect=fail_if_called),
            patch("backend.retrieval.embedder.Embedder", side_effect=fail_if_called),
        ):
            res = client.post(
                "/api/workflow/investigate",
                json=SAMPLE_PAYLOAD,
                headers={"Authorization": f"Bearer {AGENT_TOKEN}"},
            )
            health_res = client.get("/health")

    assert res.status_code == 503
    body = res.json()
    assert body["detail"]["error"] == "LIVE_RUNS_DISABLED"
    assert (
        body["detail"]["message"]
        == "Live investigations are disabled on this hosted demo. Open one of the seeded examples from the queue instead."
    )
    assert len(test_orch.list_workflows()) == 0
    assert len(test_audit._records) == 0
    assert health_res.status_code == 200
    assert health_res.json()["live_runs_enabled"] is False


def test_guard_off_preserves_existing_investigate_behavior(isolated_orchestrator):
    test_orch, _ = isolated_orchestrator
    env_without_guard = {k: v for k, v in os.environ.items() if k != "DISABLE_LIVE_RUNS"}
    env_without_guard["DEMO_MODE"] = "true"
    env_without_guard["LLM_PROVIDER"] = "mock"

    with patch.dict(os.environ, env_without_guard, clear=True):
        health_res = client.get("/health")
        res = client.post(
            "/api/workflow/investigate",
            json=SAMPLE_PAYLOAD,
            headers={"Authorization": f"Bearer {AGENT_TOKEN}"},
        )

    assert health_res.status_code == 200
    assert health_res.json()["live_runs_enabled"] is True
    assert res.status_code == 200
    assert res.json()["workflow_id"] in test_orch.list_workflows()


def test_guard_on_still_enforces_auth_and_rbac_first(isolated_orchestrator):
    with patch.dict(os.environ, {"DEMO_MODE": "true", "DISABLE_LIVE_RUNS": "true"}):
        unauth = client.post("/api/workflow/investigate", json=SAMPLE_PAYLOAD)
        bad_auth = client.post(
            "/api/workflow/investigate",
            json=SAMPLE_PAYLOAD,
            headers={"Authorization": "Bearer invalid-token"},
        )
        admin_res = client.post(
            "/api/workflow/investigate",
            json=SAMPLE_PAYLOAD,
            headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
        )

    assert unauth.status_code == 401
    assert bad_auth.status_code == 401
    assert admin_res.status_code == 403
    assert "System Administrators have no approval authority" in admin_res.json()["detail"]


def test_app_imports_and_serves_seeded_cases_without_ml_packages():
    script = """
import os, sys
for mod in ("sentence_transformers", "torch", "transformers"):
    sys.modules[mod] = None

os.environ["DEMO_MODE"] = "true"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["DISABLE_LIVE_RUNS"] = "true"

from fastapi.testclient import TestClient
from backend.api.main import app

with TestClient(app) as client:
    h = client.get("/health")
    assert h.status_code == 200, h.text
    assert h.json()["live_runs_enabled"] is False
    wfs = client.get("/api/workflows", headers={"Authorization": "Bearer flowmind-lead-token-002"})
    assert wfs.status_code == 200, wfs.text
    ids = {w["workflow_id"] for w in wfs.json()}
    assert {"DEMO-CASE-001", "DEMO-CASE-002", "DEMO-CASE-003"}.issubset(ids), ids
    guard = client.post(
        "/api/workflow/investigate",
        json={"customer_id": "C1", "customer_name": "Test", "issue_summary": "Delivery test inquiry"},
        headers={"Authorization": "Bearer flowmind-agent-token-001"},
    )
    assert guard.status_code == 503, guard.text
    assert guard.json()["detail"]["error"] == "LIVE_RUNS_DISABLED"
print("SUBPROCESS_OK")
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "SUBPROCESS_OK" in proc.stdout
