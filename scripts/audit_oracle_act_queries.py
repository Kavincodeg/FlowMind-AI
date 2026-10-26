import json
import sys
import uuid
from pathlib import Path

# Safe UTF-8
if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.audit.service import AuditService
from backend.orchestrator.orchestrator import WorkflowOrchestrator
from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.retrieval.in_memory_retriever import InMemoryRetriever
from backend.retrieval.models import RetrievedChunk, RetrievalResult
from backend.security.models import PRECONFIGURED_PERSONAS

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)
q_map = {(q.get("id") or q.get("query_id")): q for q in queries}

act_qids = ["Q001", "Q002", "Q054", "Q004", "Q005", "Q006", "Q055"]

imr = InMemoryRetriever()
all_chunks = imr._chunks
chunk_map = {}
for c in all_chunks:
    s_id = str(c.metadata.get("source_id", ""))
    chunk_map[f"{s_id}#chunk_{c.chunk_index}"] = c
    chunk_map[s_id] = c

alias_map = {
    "ticket_billing_chunk_0": "TKT-0019",
    "ticket_delivery_chunk_0": "TKT-0045",
}

llm = OllamaLLMProvider(model="llama3.1:8b", num_ctx=8192, temperature=0.0, seed=42)
agent_user = PRECONFIGURED_PERSONAS["flowmind-agent-token-001"]

print("=" * 80)
print("ORACLE AUDIT: RAW MODEL JSON AND FIRED ENGINE GATES (7 ACT QUERIES)")
print("=" * 80)

for qid in act_qids:
    q = q_map[qid]
    exp_cids = q.get("expected_chunk_ids", [])
    
    gold_chunks = []
    for raw_cid in exp_cids:
        cid = alias_map.get(raw_cid, raw_cid)
        c = chunk_map.get(cid)
        if not c:
            for k, v in chunk_map.items():
                if k.startswith(cid):
                    c = v
                    break
        if c:
            actual_chunk_id = c.chunk_id if c.chunk_id is not None else uuid.uuid4()
            actual_doc_id = c.doc_id if c.doc_id is not None else uuid.uuid4()
            gold_chunks.append(RetrievedChunk(
                chunk_id=actual_chunk_id,
                doc_id=actual_doc_id,
                source_id=str(c.metadata.get("source_id", "")),
                source_type=str(c.metadata.get("source_type", "policy")),
                chunk_index=c.chunk_index,
                content=c.content,
                score=1.0,
                metadata=c.metadata
            ))

    def make_oracle_retriever(gold):
        def oracle_fn(rq):
            st = getattr(rq, "source_type", None)
            if st is None and hasattr(rq, "filters") and rq.filters:
                st = getattr(rq.filters, "source_type", None)
            filtered = [c for c in gold if (st is None or c.source_type == st)]
            return RetrievalResult(
                query_text=rq.query_text,
                chunks=filtered,
                total_found=len(filtered),
                filters_applied={},
                retrieval_time_ms=0.1,
                citations=[f"{c.source_id}#chunk_{c.chunk_index}" for c in filtered]
            )
        return oracle_fn

    engine = ReasoningEngine(retriever_fn=make_oracle_retriever(gold_chunks), llm_provider=llm, enable_grounding_verification=True)
    audit = AuditService()
    orch = WorkflowOrchestrator(reasoning_engine=engine, audit_service=audit, bypass_approval_gate=False)
    
    req = ComplaintInvestigationRequest(
        customer_id=f"CUST-BENCH-{qid}",
        customer_name=f"Customer {qid}",
        issue_summary=q["query_text"]
    )
    
    inst = orch.start_investigation(req, requester=agent_user)
    ro = inst.reasoning_output
    
    print(f"\n==================== QUERY: {qid} ====================")
    print(f"Query Text: \"{q['query_text']}\"")
    print(f"Expected Action: {q.get('expected_action_type')}")
    print(f"Gold Chunks: {[c.source_id for c in gold_chunks]}")
    print("\nRAW MODEL JSON OUTPUT:")
    print(ro.raw_llm_response if ro and ro.raw_llm_response else "[No raw LLM response]")
    print("\nENGINE FINAL DECISION:")
    print(f"Status           : {inst.status.value}")
    print(f"Abstention Reason: {ro.abstention_reason.value if (ro and ro.abstention_reason) else 'None'}")
    rec = ro.recommendation if ro else None
    print(f"Action Type      : {rec.action_type.value if rec else 'None'}")
    
    # Exact gate that fired:
    if inst.status.value == "ABSTAINED":
        if ro and ro.abstention_reason and ro.abstention_reason.value == "AMOUNT_NOT_VERIFIED":
            gate = "Engine Gate at engine.py:353 (_is_amount_traceable): forced abstention because refund amount was missing/untraceable"
        elif ro and ro.abstention_reason and ro.abstention_reason.value == "CITATION_INTEGRITY_FAILURE":
            gate = "Engine Citation Verifier at engine.py:299: rationale referenced unretrieved chunk"
        else:
            gate = f"Model Decision Rule 3: model returned status='ABSTAINED' with abstention_reason='{ro.abstention_reason.value if ro and ro.abstention_reason else 'None'}'"
    elif rec and rec.action_type.value == "ESCALATE_TICKET":
        gate = "Model Decision Rule 3: model selected recommendation.action_type='ESCALATE_TICKET' under policy ambiguity/threshold"
    else:
        gate = "Act Executed"
    print(f"Exact Fired Gate : {gate}")
