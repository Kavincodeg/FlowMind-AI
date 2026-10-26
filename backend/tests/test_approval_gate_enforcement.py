import json
from decimal import Decimal
import pytest
from backend.audit.service import AuditService
from backend.connectors.mock_connector import MockEnterpriseConnector
from backend.orchestrator.models import WorkflowStatus
from backend.orchestrator.orchestrator import WorkflowOrchestrator
from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.llm_provider import MockLLMProvider
from backend.reasoning.models import ComplaintInvestigationRequest, ActionType
from backend.security.models import PRECONFIGURED_PERSONAS

class ForcedFalseApprovalLLMProvider(MockLLMProvider):
    def __init__(self, action_type: str, amount: str = "50.00"):
        super().__init__()
        self.action_type = action_type
        self.amount = amount

    def generate(
        self,
        prompt: str,
        system_prompt: str,
        temperature: float = 0.0,
        max_tokens: int | None = None,
        response_schema: object | None = None,
    ) -> str:
        return json.dumps({
            "status": "RECOMMENDATION_READY",
            "customer_summary": "Test Customer",
            "identified_root_cause": "Test defect",
            "recommendation": {
                "action_type": self.action_type,
                "target_team": "Dedicated Support",
                "escalation_level": "L2" if self.action_type == "ESCALATE_TICKET" else None,
                "amount": float(self.amount) if self.amount else None,
                "urgency": "medium",
                "requires_approval": False, # Model says False
                "parameters": {"amount": self.amount}
            },
            "rationale": "Testing approval gate override",
            "citations": [],
            "confidence_score": 0.9,
            "requires_human_approval": False # Model says False
        })


from backend.retrieval.hybrid_retriever import hybrid_retrieve

def test_gate_override_for_issue_refund():
    """Verify that model saying requires_approval=False for refund is overridden by engine & orchestrator."""
    llm = ForcedFalseApprovalLLMProvider(action_type="ISSUE_REFUND_RECOMMENDATION", amount="50.00")
    engine = ReasoningEngine(retriever_fn=hybrid_retrieve, llm_provider=llm, enable_grounding_verification=False)
    audit = AuditService()
    connector = MockEnterpriseConnector()
    orchestrator = WorkflowOrchestrator(reasoning_engine=engine, audit_service=audit, connector=connector)

    agent_user = PRECONFIGURED_PERSONAS["flowmind-agent-token-001"]
    req = ComplaintInvestigationRequest(
        customer_id="CUST-TEST-001",
        customer_name="Test Customer",
        issue_summary="Customer requested refund of $50.00 for damaged order",
        priority="medium"
    )

    instance = orchestrator.start_investigation(request=req, requester=agent_user)

    # 1. Engine level: requires_approval MUST be overridden to True
    assert instance.reasoning_output is not None
    assert instance.reasoning_output.recommendation is not None
    assert instance.reasoning_output.recommendation.action_type == ActionType.ISSUE_REFUND_RECOMMENDATION
    assert instance.reasoning_output.recommendation.requires_approval is True

    # 2. Orchestrator level: Auto-execution rejected, workflow MUST pause at PENDING_APPROVAL
    assert instance.status == WorkflowStatus.PENDING_APPROVAL
    assert instance.execution_record is None


def test_gate_override_for_transfer_team():
    """Verify that model saying requires_approval=False for transfer is overridden by engine & orchestrator."""
    llm = ForcedFalseApprovalLLMProvider(action_type="TRANSFER_TEAM", amount="")
    engine = ReasoningEngine(retriever_fn=hybrid_retrieve, llm_provider=llm, enable_grounding_verification=False)
    audit = AuditService()
    connector = MockEnterpriseConnector()
    orchestrator = WorkflowOrchestrator(reasoning_engine=engine, audit_service=audit, connector=connector)

    agent_user = PRECONFIGURED_PERSONAS["flowmind-agent-token-001"]
    req = ComplaintInvestigationRequest(
        customer_id="CUST-TEST-002",
        customer_name="Test Customer",
        issue_summary="Customer requests transfer to Dedicated Account Team",
        priority="low"
    )

    instance = orchestrator.start_investigation(request=req, requester=agent_user)

    # 1. Engine level: requires_approval MUST be overridden to True
    assert instance.reasoning_output is not None
    assert instance.reasoning_output.recommendation is not None
    assert instance.reasoning_output.recommendation.action_type == ActionType.TRANSFER_TEAM
    assert instance.reasoning_output.recommendation.requires_approval is True

    # 2. Orchestrator level: Auto-execution rejected, workflow MUST pause at PENDING_APPROVAL
    assert instance.status == WorkflowStatus.PENDING_APPROVAL
    assert instance.execution_record is None
