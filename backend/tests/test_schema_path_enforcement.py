import pytest
import json
from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.models import ComplaintInvestigationRequest, ActionType
from backend.reasoning.prompts import build_flat_response_schema
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.reasoning.llm_provider import MockLLMProvider

def test_flat_response_schema_enums():
    """Verify action_type and source_id enums strictly exclude 'ACT' and '#chunk_N'."""
    allowed = ["refund_policy.md", "TKT-0019"]
    schema = build_flat_response_schema(allowed)
    
    # Verify action_type enum
    act_enum = schema["properties"]["recommendation"]["properties"]["action_type"]["enum"]
    assert "ACT" not in act_enum
    assert set(act_enum) == {a.value for a in ActionType}
    
    # Verify source_id enum
    source_enum = schema["properties"]["citations"]["items"]["properties"]["source_id"]["enum"]
    assert source_enum == allowed
    for sid in source_enum:
        assert "#chunk_" not in sid

from typing import Any, Optional

def test_engine_schema_path_enforcement():
    """Verify that invalid action_type or #chunk_N in source_id triggers schema_deviation."""
    class BadLLMProvider(MockLLMProvider):
        def generate(
            self,
            prompt: str,
            system_prompt: str,
            temperature: float = 0.0,
            max_tokens: Optional[int] = None,
            response_schema: Optional[Any] = None,
        ) -> str:
            # Attempt to emit invalid action_type 'ACT'
            return json.dumps({
                "status": "RECOMMENDATION_READY",
                "customer_summary": "Test complaint",
                "identified_root_cause": "Test defect",
                "recommendation": {
                    "action_type": "ACT",
                    "requires_approval": False
                },
                "rationale": "Testing schema deviation",
                "citations": [],
                "confidence_score": 0.85
            })

    engine = ReasoningEngine(retriever_fn=hybrid_retrieve, llm_provider=BadLLMProvider())
    req = ComplaintInvestigationRequest(
        customer_id="CUST-TEST-001",
        customer_name="Test Customer",
        issue_summary="Test issue for schema enforcement"
    )
    ro = engine.investigate(req)
    assert ro.status == "ERROR"
    assert "schema_deviation" in (ro.identified_root_cause or "")
    assert ro.recommendation is None

def test_engine_citation_chunk_suffix_rejected():
    """Verify that citation source_id containing #chunk_N triggers schema_deviation."""
    class BadCitationLLMProvider(MockLLMProvider):
        def generate(
            self,
            prompt: str,
            system_prompt: str,
            temperature: float = 0.0,
            max_tokens: Optional[int] = None,
            response_schema: Optional[Any] = None,
        ) -> str:
            return json.dumps({
                "status": "RECOMMENDATION_READY",
                "customer_summary": "Test complaint",
                "identified_root_cause": "Test defect",
                "recommendation": {
                    "action_type": "RESOLVE_STANDARD",
                    "requires_approval": False
                },
                "rationale": "Testing citation chunk suffix rejection",
                "citations": [{
                    "source_type": "policy",
                    "source_id": "refund_policy.md#chunk_0",
                    "chunk_index": 0,
                    "snippet": "test",
                    "relevance_reason": "test"
                }],
                "confidence_score": 0.85
            })

    engine = ReasoningEngine(retriever_fn=hybrid_retrieve, llm_provider=BadCitationLLMProvider())
    req = ComplaintInvestigationRequest(
        customer_id="CUST-TEST-002",
        customer_name="Test Customer",
        issue_summary="Test issue for citation suffix enforcement"
    )
    ro = engine.investigate(req)
    assert ro.status == "ERROR"
    assert "schema_deviation" in (ro.identified_root_cause or "")
