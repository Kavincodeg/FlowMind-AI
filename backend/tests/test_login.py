"""
Tests for FlowMind AI login mode (AUTH_MODE=login vs persona), salted scrypt verification,
stateless HMAC-SHA256 session tokens, brute-force lockout, RBAC parity, and secret hygiene.
"""
from __future__ import annotations

import logging
import os
import time
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.audit.service import AuditService, get_audit_service
from backend.connectors.mock_connector import MockEnterpriseConnector
from backend.orchestrator.orchestrator import WorkflowOrchestrator, get_orchestrator
from backend.reasoning.engine import ReasoningEngine
from backend.retrieval.mock_retriever import mock_retrieve
from backend.security import accounts
from backend.security.models import PRECONFIGURED_PERSONAS

client = TestClient(app)

TEST_SESSION_SECRET = "unit-test-only-signing-key-9f4c8e2a"
TEST_DEMO_PASSWORD = "CustomTestDemoPass!2026"


@pytest.fixture(autouse=True)
def reset_auth_state_and_seeded_orchestrator():
    """Keep limiter, seeded workflows, and dependency overrides isolated per test."""
    accounts.login_limiter.clear_all()
    accounts.login_limiter.now_fn = time.time

    test_audit = AuditService()
    test_orch = WorkflowOrchestrator(
        reasoning_engine=ReasoningEngine(retriever_fn=mock_retrieve),
        connector=MockEnterpriseConnector(simulate_latency_ms=0.0),
        audit_service=test_audit,
    )
    from scripts import demo_seed
    with (
        patch.object(demo_seed, "get_orchestrator", return_value=test_orch),
        patch.object(demo_seed, "get_audit_service", return_value=test_audit),
    ):
        demo_seed.seed_demo_scenarios()

    app.dependency_overrides[get_orchestrator] = lambda: test_orch
    app.dependency_overrides[get_audit_service] = lambda: test_audit
    yield test_orch, test_audit
    app.dependency_overrides.clear()
    accounts.login_limiter.clear_all()
    accounts.login_limiter.now_fn = time.time


def _login_as(username: str, password: str = TEST_DEMO_PASSWORD):
    return client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
    )


def test_persona_mode_unchanged_and_login_returns_404():
    env_clean = {k: v for k, v in os.environ.items() if k != "AUTH_MODE"}
    env_clean["DEMO_MODE"] = "true"
    with patch.dict(os.environ, env_clean, clear=True):
        wfs = client.get(
            "/api/workflows",
            headers={"Authorization": "Bearer flowmind-lead-token-002"},
        )
        login_res = _login_as("marcus.vance", "FlowMind-Demo-2026")
        health = client.get("/health")

    assert wfs.status_code == 200
    assert len(wfs.json()) == 3
    assert login_res.status_code == 404
    assert "persona" in login_res.json()["detail"].lower()
    assert health.status_code == 200
    assert health.json()["auth_mode"] == "persona"
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"
    assert health.headers.get("Referrer-Policy") == "no-referrer"


def test_login_mode_rejects_demo_tokens_and_hides_personas():
    with patch.dict(
        os.environ,
        {
            "DEMO_MODE": "true",
            "AUTH_MODE": "login",
            "DEMO_LOGIN_PASSWORD": TEST_DEMO_PASSWORD,
            "SESSION_SECRET": TEST_SESSION_SECRET,
        },
    ):
        wfs_demo = client.get(
            "/api/workflows",
            headers={"Authorization": "Bearer flowmind-lead-token-002"},
        )
        me_demo = client.get(
            "/api/auth/me",
            headers={"Authorization": "Bearer flowmind-agent-token-001"},
        )
        personas_res = client.get("/api/users/personas")
        health = client.get("/health")

    assert wfs_demo.status_code == 401
    assert me_demo.status_code == 401
    assert personas_res.status_code == 404
    assert health.status_code == 200
    assert health.json()["auth_mode"] == "login"


def test_valid_login_token_works_across_api_and_logout():
    with patch.dict(
        os.environ,
        {
            "DEMO_MODE": "true",
            "AUTH_MODE": "login",
            "DEMO_LOGIN_PASSWORD": TEST_DEMO_PASSWORD,
            "SESSION_SECRET": TEST_SESSION_SECRET,
        },
    ):
        login_res = _login_as("elena.rostova")
        assert login_res.status_code == 200
        data = login_res.json()
        assert data["token"]
        assert data["expires_at"] > int(time.time())
        assert data["user"] == {
            "user_id": "USR-003",
            "name": "Elena Rostova",
            "role": "team_manager",
            "department": "Customer Experience Management (L2)",
        }

        hdrs = {"Authorization": f"Bearer {data['token']}"}
        wfs = client.get("/api/workflows", headers=hdrs)
        me = client.get("/api/auth/me", headers=hdrs)
        logout = client.post("/api/auth/logout", headers=hdrs)

    assert wfs.status_code == 200
    assert len(wfs.json()) == 3
    assert me.status_code == 200
    assert me.json()["user_id"] == "USR-003"
    assert logout.status_code == 204


def test_wrong_password_and_unknown_user_return_identical_response():
    with patch.dict(
        os.environ,
        {
            "DEMO_MODE": "true",
            "AUTH_MODE": "login",
            "DEMO_LOGIN_PASSWORD": TEST_DEMO_PASSWORD,
            "SESSION_SECRET": TEST_SESSION_SECRET,
        },
    ):
        wrong_pw = _login_as("sarah.jenkins", "definitely-wrong-password")
        unknown_user = _login_as("does.not.exist", "definitely-wrong-password")

    assert wrong_pw.status_code == 401
    assert unknown_user.status_code == 401
    assert wrong_pw.json() == unknown_user.json() == {"detail": "Invalid username or password"}


def test_tampered_and_expired_tokens_return_401():
    user = PRECONFIGURED_PERSONAS["flowmind-mgr-token-003"]
    with patch.dict(
        os.environ,
        {
            "DEMO_MODE": "true",
            "AUTH_MODE": "login",
            "DEMO_LOGIN_PASSWORD": TEST_DEMO_PASSWORD,
            "SESSION_SECRET": TEST_SESSION_SECRET,
        },
    ):
        valid_tok, _ = accounts.create_session_token(user)
        tampered_sig = valid_tok[:-1] + ("A" if valid_tok[-1] != "A" else "B")
        payload_part, sig_part = valid_tok.split(".")
        tampered_payload = payload_part[:-2] + "aa" + "." + sig_part

        expired_tok, _ = accounts.create_session_token(
            user,
            now_fn=lambda: time.time() - (accounts.SESSION_TTL_SECONDS + 120),
        )

        r_sig = client.get("/api/workflows", headers={"Authorization": f"Bearer {tampered_sig}"})
        r_pay = client.get("/api/workflows", headers={"Authorization": f"Bearer {tampered_payload}"})
        r_exp = client.get("/api/workflows", headers={"Authorization": f"Bearer {expired_tok}"})

    assert r_sig.status_code == 401
    assert r_pay.status_code == 401
    assert r_exp.status_code == 401


def test_bruteforce_lockout_after_five_failures_and_recovery_after_clock_advance():
    fake_now = [1_700_000_000.0]
    accounts.login_limiter.now_fn = lambda: fake_now[0]

    with patch.dict(
        os.environ,
        {
            "DEMO_MODE": "true",
            "AUTH_MODE": "login",
            "DEMO_LOGIN_PASSWORD": TEST_DEMO_PASSWORD,
            "SESSION_SECRET": TEST_SESSION_SECRET,
        },
    ):
        for _ in range(5):
            r = _login_as("sarah.jenkins", "bad-pass")
            assert r.status_code == 401

        # 6th attempt inside 15-minute window is rejected with 429 even with valid password
        locked_res = _login_as("sarah.jenkins", TEST_DEMO_PASSWORD)
        assert locked_res.status_code == 429
        assert "15 minutes" in locked_res.json()["detail"]

        # Another account is unaffected
        other_ok = _login_as("marcus.vance", TEST_DEMO_PASSWORD)
        assert other_ok.status_code == 200

        # Advance fake clock past 15-minute lockout without sleeping
        fake_now[0] += accounts.LOCKOUT_SECONDS + 1
        unlocked_res = _login_as("sarah.jenkins", TEST_DEMO_PASSWORD)
        assert unlocked_res.status_code == 200


def test_rbac_rules_preserved_in_login_mode():
    with patch.dict(
        os.environ,
        {
            "DEMO_MODE": "true",
            "AUTH_MODE": "login",
            "DEMO_LOGIN_PASSWORD": TEST_DEMO_PASSWORD,
            "SESSION_SECRET": TEST_SESSION_SECRET,
        },
    ):
        t_agent = _login_as("sarah.jenkins").json()["token"]
        t_lead = _login_as("marcus.vance").json()["token"]
        t_mgr = _login_as("elena.rostova").json()["token"]

        # Support Agent self-approval on DEMO-CASE-002 ($300) -> 403
        res_agent = client.post(
            "/api/workflow/DEMO-CASE-002/decision",
            json={"decision": "APPROVE", "comments": "Agent attempt in login mode"},
            headers={"Authorization": f"Bearer {t_agent}"},
        )
        # Team Lead $200 limit on DEMO-CASE-002 ($300) -> 403
        res_lead = client.post(
            "/api/workflow/DEMO-CASE-002/decision",
            json={"decision": "APPROVE", "comments": "Lead attempt in login mode"},
            headers={"Authorization": f"Bearer {t_lead}"},
        )
        # Team Manager ($500 limit) -> 200 COMPLETED
        res_mgr = client.post(
            "/api/workflow/DEMO-CASE-002/decision",
            json={"decision": "APPROVE", "comments": "Manager approval in login mode"},
            headers={"Authorization": f"Bearer {t_mgr}"},
        )

    assert res_agent.status_code == 403
    assert res_agent.json()["detail"]["error"] == "RBAC_PERMISSION_DENIED"
    assert res_lead.status_code == 403
    assert "limit $200" in res_lead.json()["detail"]["message"]
    assert res_mgr.status_code == 200
    assert res_mgr.json()["status"] == "COMPLETED"


def test_no_passwords_hashes_or_secrets_leaked_in_responses_or_logs(caplog):
    accounts._STARTUP_WARNINGS_LOGGED = False
    secret_val = "super-secret-signing-key-should-never-log"
    custom_pw = "UniqueSecretPassForLeakCheck!99"

    env_default = {k: v for k, v in os.environ.items() if k not in ("DEMO_LOGIN_PASSWORD", "SESSION_SECRET")}
    env_default.update({"DEMO_MODE": "true", "AUTH_MODE": "login"})

    with caplog.at_level(logging.INFO):
        with patch.dict(os.environ, env_default, clear=True):
            accounts.log_login_mode_startup_warnings()
            r_fail = _login_as("sarah.jenkins", "wrong-guess")
            r_ok = _login_as("sarah.jenkins", accounts.DEFAULT_DEMO_LOGIN_PASSWORD)

        accounts._STARTUP_WARNINGS_LOGGED = False
        with patch.dict(
            os.environ,
            {
                "DEMO_MODE": "true",
                "AUTH_MODE": "login",
                "DEMO_LOGIN_PASSWORD": custom_pw,
                "SESSION_SECRET": secret_val,
            },
        ):
            r_custom = _login_as("marcus.vance", custom_pw)

    combined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    combined_bodies = "\n".join([r_fail.text, r_ok.text, r_custom.text])

    for sensitive in (accounts.DEFAULT_DEMO_LOGIN_PASSWORD, custom_pw, secret_val):
        assert sensitive not in combined_logs
        assert sensitive not in combined_bodies

    # Verify hashed password digests do not leak in responses/logs
    for acct in accounts._get_seeded_accounts().values():
        hex_digest = acct.password_digest.hex()
        assert hex_digest not in combined_logs
        assert hex_digest not in combined_bodies
