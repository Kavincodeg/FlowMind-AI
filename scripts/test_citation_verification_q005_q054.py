import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.reasoning.llm_provider import MockLLMProvider

engine = ReasoningEngine(retriever_fn=hybrid_retrieve, llm_provider=MockLLMProvider())

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)
q_map = {(q.get("id") or q.get("query_id")): q for q in queries}

# Q005 citations from real engine run:
q005_citations_raw = [
    {
        "source_type": "policy",
        "source_id": "sla_policy.md",
        "chunk_index": 2,
        "snippet": "Billing disputes: Must have first response within 2 hours regardless of priority.",
        "relevance_reason": "SLA limit for billing disputes"
    }
]

# Q054 citations from real engine run:
q054_citations_raw = [
    {
        "source_type": "policy",
        "source_id": "customer_query_handling_policy.md",
        "chunk_index": 0,
        "snippet": "A case with an active escalation trigger MUST NOT be closed (see Escalation Policy).",
        "relevance_reason": "Escalation trigger"
    },
    {
        "source_type": "ticket",
        "source_id": "TKT-0149",
        "chunk_index": 0,
        "snippet": "Customer reports incorrect advice given. This is the second time they have contacted support about this issue.",
        "relevance_reason": "Repeat contact"
    },
    {
        "source_type": "ticket",
        "source_id": "TKT-0039",
        "chunk_index": 0,
        "snippet": "Customer reports damaged goods. This is the first time they have contacted support about this issue.",
        "relevance_reason": "SLA breach"
    }
]

print("="*80)
print("DETERMINISTIC CITATION VERIFICATION TEST (Q005 & Q054)")
print("="*80)

for qid, citations in [("Q005", q005_citations_raw), ("Q054", q054_citations_raw)]:
    q = q_map[qid]
    req = ComplaintInvestigationRequest(
        customer_id=f"CUST-BENCH-{qid}",
        customer_name="Benchmark Customer",
        issue_summary=q["query_text"]
    )
    t_res = engine._retrieve_tickets(req)
    p_res = engine._retrieve_policies(req)
    valid_keys = engine._collect_valid_chunk_keys(t_res, p_res)
    chunk_content_map = {
        (c.source_type, c.source_id, c.chunk_index): c.content
        for c in t_res.chunks + p_res.chunks
    }
    
    verified, stripped = engine._verify_citations(
        citations, valid_keys, chunk_content_map=chunk_content_map
    )
    print(f"\nQuery {qid}: \"{q['query_text']}\"")
    print(f"Total Citations Submitted: {len(citations)}")
    print(f"Verified Citations       : {len(verified)}")
    print(f"Stripped Citations       : {len(stripped)} (Stripped source IDs: {sorted(list(stripped))})")
    for vc in verified:
        print(f"  - Verified: [{vc.source_id}#chunk_{vc.chunk_index}] snippet: \"{vc.snippet[:60]}...\"")
        chunk_text = chunk_content_map.get((vc.source_type, vc.source_id, vc.chunk_index), "")
        is_sub = (" ".join(vc.snippet.split()).lower() in " ".join(chunk_text.split()).lower())
        print(f"    Substring check: {is_sub} | Chunk text length: {len(chunk_text)}")
