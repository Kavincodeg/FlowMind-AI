import uuid
import pytest
from backend.retrieval.chunk_utils import (
    get_chunk_field,
    get_source_id,
    get_chunk_index,
    get_chunk_content,
    get_source_type,
    format_chunk_id,
    chunk_to_repr,
    chunk_to_dict
)
from backend.retrieval.models import Chunk, RetrievedChunk

class MockChunkObj:
    def __init__(self, source_id, chunk_index, content, source_type="ticket", metadata=None):
        self.source_id = source_id
        self.chunk_index = chunk_index
        self.content = content
        self.source_type = source_type
        self.metadata = metadata or {}

def test_chunk_utils_with_dict():
    # Direct keys
    d1 = {
        "source_id": "TKT-0042",
        "chunk_index": 3,
        "content": "Customer requested full replacement.",
        "source_type": "ticket"
    }
    assert get_source_id(d1) == "TKT-0042"
    assert get_chunk_index(d1) == 3
    assert get_chunk_content(d1) == "Customer requested full replacement."
    assert get_source_type(d1) == "ticket"
    assert format_chunk_id(d1) == "TKT-0042#chunk_3"
    assert chunk_to_repr(d1) == {"id": "TKT-0042#chunk_3", "text": "Customer requested full replacement."}

    # ID key fallback
    d2 = {
        "id": "refund_policy.md#chunk_1",
        "text": "Refunds are processed within 14 business days."
    }
    assert get_source_id(d2) == "refund_policy.md"
    assert get_chunk_index(d2) == 1
    assert get_chunk_content(d2) == "Refunds are processed within 14 business days."
    assert get_source_type(d2) == "policy"
    assert format_chunk_id(d2) == "refund_policy.md#chunk_1"

    # Metadata fallback
    d3 = {
        "metadata": {"source_id": "escalation_policy.md", "source_type": "policy"},
        "chunk_index": "2",
        "content": "SLA breaches must be escalated."
    }
    assert get_source_id(d3) == "escalation_policy.md"
    assert get_chunk_index(d3) == 2
    assert get_source_type(d3) == "policy"
    assert format_chunk_id(d3) == "escalation_policy.md#chunk_2"

def test_chunk_utils_with_object():
    obj = MockChunkObj(
        source_id="TKT-0199",
        chunk_index=0,
        content="Billing dispute over charge.",
        source_type="ticket"
    )
    assert get_source_id(obj) == "TKT-0199"
    assert get_chunk_index(obj) == 0
    assert get_chunk_content(obj) == "Billing dispute over charge."
    assert get_source_type(obj) == "ticket"
    assert format_chunk_id(obj) == "TKT-0199#chunk_0"
    assert chunk_to_repr(obj) == {"id": "TKT-0199#chunk_0", "text": "Billing dispute over charge."}

def test_chunk_utils_with_pydantic_chunk():
    chunk = Chunk(
        doc_id="00000000-0000-0000-0000-000000000001",
        chunk_index=4,
        content="Hardware warranty covers 1 year.",
        metadata={"source_id": "warranty_policy.md", "source_type": "policy"},
    )
    assert get_source_id(chunk) == "warranty_policy.md"
    assert get_chunk_index(chunk) == 4
    assert get_chunk_content(chunk) == "Hardware warranty covers 1 year."
    assert get_source_type(chunk) == "policy"
    assert format_chunk_id(chunk) == "warranty_policy.md#chunk_4"
    assert chunk_to_repr(chunk) == {"id": "warranty_policy.md#chunk_4", "text": "Hardware warranty covers 1 year."}

def test_chunk_utils_with_retrieved_chunk():
    r_chunk = RetrievedChunk(
        chunk_id=uuid.uuid4(),
        doc_id=uuid.uuid4(),
        source_type="ticket",
        source_id="TKT-0500",
        chunk_index=1,
        content="Password reset request.",
        score=0.95,
        metadata={}
    )
    assert get_source_id(r_chunk) == "TKT-0500"
    assert get_chunk_index(r_chunk) == 1
    assert get_chunk_content(r_chunk) == "Password reset request."
    assert get_source_type(r_chunk) == "ticket"
    assert format_chunk_id(r_chunk) == "TKT-0500#chunk_1"
    assert chunk_to_repr(r_chunk) == {"id": "TKT-0500#chunk_1", "text": "Password reset request."}

def test_chunk_utils_edge_cases():
    assert get_source_id(None) == ""
    assert get_chunk_index(None) == 0
    assert get_chunk_content(None) == ""
    assert get_source_type(None) == "unknown"
    assert format_chunk_id(None) == "#chunk_0"

    empty_d = {}
    assert get_source_id(empty_d) == ""
    assert get_chunk_index(empty_d) == 0
    assert get_chunk_content(empty_d) == ""
