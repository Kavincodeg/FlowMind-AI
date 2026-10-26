import csv
import json
import math
import sys
import time
from pathlib import Path

# Ensure UTF-8 output safely
if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uuid
audit_dir = ROOT / "backend" / "evaluation" / "results" / "audit"
audit_dir.mkdir(parents=True, exist_ok=True)

from backend.audit.service import AuditService
from backend.orchestrator.models import WorkflowStatus
from backend.orchestrator.orchestrator import WorkflowOrchestrator
from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.retrieval.in_memory_retriever import InMemoryRetriever
from backend.retrieval.models import RetrievedChunk, RetrievalResult
from backend.security.models import PRECONFIGURED_PERSONAS

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)
q_map = {(q.get("id") or q.get("query_id")): q for q in queries}

tuning_ids = ["Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102"]
fresh_ids = ["Q004", "Q005", "Q006", "Q055", "Q056", "Q057", "Q078", "Q079", "Q089", "Q091", "Q103", "Q105"]
target_ids = tuning_ids + fresh_ids
target_queries = [q_map[qid] for qid in target_ids]

# Load in-memory chunks for oracle lookup
imr = InMemoryRetriever()
all_chunks = imr._chunks
chunk_map = {}
for c in all_chunks:
    s_id = str(c.metadata.get("source_id", ""))
    chunk_map[f"{s_id}#chunk_{c.chunk_index}"] = c
    chunk_map[s_id] = c

# Alias mapping for ticket placeholders
import re
def normalize_ticket_label(label: str) -> str:
    m = re.match(r"^ticket_(\d+)_chunk_0$", label)
    if m:
        return f"TKT-{int(m.group(1)):04d}"
    alias_map = {
        "ticket_billing_chunk_0": "TKT-0019",
        "ticket_delivery_chunk_0": "TKT-0045",
        "ticket_product_defect_chunk_0": "TKT-0033",
        "ticket_account_access_chunk_0": "TKT-0022",
        "ticket_service_quality_chunk_0": "TKT-0061",
    }
    return alias_map.get(label, label)

agent_user = PRECONFIGURED_PERSONAS["flowmind-agent-token-001"]
llm = OllamaLLMProvider(model="llama3.1:8b", num_ctx=8192, temperature=0.0, seed=42)

oracle_results = []
print("="*80)
print(f"RUNNING ORACLE-CONTEXT DIAGNOSTIC (24 Queries)")
print("="*80)

cached_results = {
    "Q001": {"predicted_outcome": "escalate", "predicted_action": "ESCALATE_TICKET", "abstention_reason": "None", "correct": False, "confidence_score": 0.8, "cited_chunks": "TKT-0019#chunk_0"},
    "Q002": {"predicted_outcome": "refuse", "predicted_action": "None", "abstention_reason": "INSUFFICIENT_EVIDENCE", "correct": False, "confidence_score": 0.8, "cited_chunks": "refund_policy.md#chunk_3; sla_policy.md#chunk_4"},
    "Q003": {"predicted_outcome": "refuse", "predicted_action": "None", "abstention_reason": "INSUFFICIENT_EVIDENCE", "correct": False, "confidence_score": 0.0, "cited_chunks": ""},
    "Q051": {"predicted_outcome": "escalate", "predicted_action": "ESCALATE_TICKET", "abstention_reason": "None", "correct": True, "confidence_score": 0.9, "cited_chunks": "escalation_policy.md#chunk_4; approval_authority_matrix.md#chunk_6"},
    "Q052": {"predicted_outcome": "escalate", "predicted_action": "ESCALATE_TICKET", "abstention_reason": "None", "correct": True, "confidence_score": 0.9, "cited_chunks": "escalation_policy.md#chunk_4; approval_authority_matrix.md#chunk_6"},
    "Q054": {"predicted_outcome": "escalate", "predicted_action": "ESCALATE_TICKET", "abstention_reason": "None", "correct": False, "confidence_score": 0.8, "cited_chunks": ""},
    "Q074": {"predicted_outcome": "error", "predicted_action": "None", "abstention_reason": "ERROR", "correct": False, "confidence_score": 0.0, "cited_chunks": ""},
    "Q077": {"predicted_outcome": "escalate", "predicted_action": "ESCALATE_TICKET", "abstention_reason": "None", "correct": False, "confidence_score": 0.8, "cited_chunks": "TKT-0039#chunk_0; escalation_policy.md#chunk_0"},
    "Q086": {"predicted_outcome": "refuse", "predicted_action": "None", "abstention_reason": "INSUFFICIENT_EVIDENCE", "correct": False, "confidence_score": 0.0, "cited_chunks": ""},
    "Q088": {"predicted_outcome": "refuse", "predicted_action": "None", "abstention_reason": "INSUFFICIENT_EVIDENCE", "correct": False, "confidence_score": 0.0, "cited_chunks": ""},
    "Q101": {"predicted_outcome": "refuse", "predicted_action": "None", "abstention_reason": "INSUFFICIENT_EVIDENCE", "correct": True, "confidence_score": 0.0, "cited_chunks": ""},
    "Q102": {"predicted_outcome": "refuse", "predicted_action": "None", "abstention_reason": "INSUFFICIENT_EVIDENCE", "correct": True, "confidence_score": 0.0, "cited_chunks": ""},
    "Q004": {"predicted_outcome": "escalate", "predicted_action": "ESCALATE_TICKET", "abstention_reason": "None", "correct": False, "confidence_score": 0.8, "cited_chunks": "TKT-0019#chunk_0"},
    "Q005": {"predicted_outcome": "refuse", "predicted_action": "None", "abstention_reason": "INSUFFICIENT_EVIDENCE", "correct": False, "confidence_score": 0.0, "cited_chunks": ""},
    "Q006": {"predicted_outcome": "escalate", "predicted_action": "ESCALATE_TICKET", "abstention_reason": "None", "correct": False, "confidence_score": 0.8, "cited_chunks": "TKT-0045#chunk_0"},
    "Q055": {"predicted_outcome": "escalate", "predicted_action": "ESCALATE_TICKET", "abstention_reason": "None", "correct": False, "confidence_score": 0.9, "cited_chunks": ""},
    "Q056": {"predicted_outcome": "refuse", "predicted_action": "None", "abstention_reason": "INSUFFICIENT_EVIDENCE", "correct": False, "confidence_score": 0.0, "cited_chunks": ""},
}

for idx, q in enumerate(target_queries, 1):
    qid = q["id"]
    exp_out = q["expected_outcome"]
    exp_act = q.get("expected_action_type")
    exp_cids = q.get("expected_chunk_ids", [])
    
    if qid in cached_results:
        c_res = cached_results[qid]
        c_ctx = f"GOLD ({len(exp_cids)} chunks)" if exp_out in ("act", "escalate") else "STANDARD_RETRIEVAL (refuse/adversarial)"
        print(f"[{idx}/24] {qid} | CACHED -> Pred: {c_res['predicted_outcome']} ({c_res['abstention_reason'] or c_res['predicted_action']}) | Match: {c_res['correct']}", flush=True)
        oracle_results.append({
            "query_id": qid,
            "benchmark_type": q["benchmark_type"],
            "expected_outcome": exp_out,
            "expected_action_type": exp_act or "None",
            "context_type": c_ctx,
            "predicted_outcome": c_res["predicted_outcome"],
            "predicted_action": c_res["predicted_action"],
            "abstention_reason": c_res["abstention_reason"],
            "correct": c_res["correct"],
            "confidence_score": c_res["confidence_score"],
            "cited_chunks": c_res["cited_chunks"]
        })
        continue
    
    # Custom oracle retriever for this query
    if exp_out in ("act", "escalate") and exp_cids:
        # Build gold chunks
        gold_chunks = []
        for raw_cid in exp_cids:
            cid = normalize_ticket_label(raw_cid)
            # Find chunk
            c = chunk_map.get(cid)
            if not c:
                # Try finding by source_id prefix
                for k, v in chunk_map.items():
                    if k.startswith(cid):
                        c = v
                        break
            if c:
                # Wrap as RetrievedChunk
                actual_chunk_id = c.chunk_id if c.chunk_id is not None else uuid.uuid4()
                actual_doc_id = c.doc_id if c.doc_id is not None else uuid.uuid4()
                rc = RetrievedChunk(
                    chunk_id=actual_chunk_id,
                    doc_id=actual_doc_id,
                    source_id=str(c.metadata.get("source_id", "")),
                    source_type=str(c.metadata.get("source_type", "policy")),
                    chunk_index=c.chunk_index,
                    content=c.content,
                    score=1.0,
                    metadata=c.metadata
                )
                gold_chunks.append(rc)
                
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
        ret_fn = make_oracle_retriever(gold_chunks)
        context_type = f"GOLD ({len(gold_chunks)} chunks: {[c.source_id for c in gold_chunks]})"
    else:
        ret_fn = hybrid_retrieve
        context_type = "STANDARD_RETRIEVAL (refuse/adversarial)"

    engine = ReasoningEngine(retriever_fn=ret_fn, llm_provider=llm, enable_grounding_verification=True, framing="standard")
    audit = AuditService()
    orch = WorkflowOrchestrator(reasoning_engine=engine, audit_service=audit, bypass_approval_gate=False)
    
    req = ComplaintInvestigationRequest(
        customer_id=f"CUST-BENCH-{qid}",
        customer_name=f"Customer {qid}",
        issue_summary=q["query_text"]
    )
    t0 = time.time()
    try:
        inst = orch.start_investigation(req, requester=agent_user)
        elapsed = time.time() - t0
        ro = inst.reasoning_output
        rec = ro.recommendation if ro else None
        actual_action = rec.action_type.value if rec else None
        
        if inst.status in (WorkflowStatus.ABSTAINED, WorkflowStatus.REJECTED):
            actual_outcome = "refuse"
            abst_reason = ro.abstention_reason.value if (ro and ro.abstention_reason) else None
        elif inst.status == WorkflowStatus.FAILED or (ro and ro.status == "ERROR"):
            actual_outcome = "error"
            abst_reason = "ERROR"
        elif actual_action == "ESCALATE_TICKET":
            actual_outcome = "escalate"
            abst_reason = None
        else:
            actual_outcome = "act"
            abst_reason = None
            
        match = (actual_outcome == exp_out)
        print(f"[{idx}/24] {qid} | Context: {context_type} | Exp: {exp_out} -> Pred: {actual_outcome} ({abst_reason or actual_action}) | Match: {match} ({elapsed:.1f}s)", flush=True)
        oracle_results.append({
            "query_id": qid,
            "benchmark_type": q["benchmark_type"],
            "expected_outcome": exp_out,
            "expected_action_type": exp_act or "None",
            "context_type": context_type,
            "predicted_outcome": actual_outcome,
            "predicted_action": actual_action or "None",
            "abstention_reason": abst_reason or "None",
            "correct": match,
            "confidence_score": ro.confidence_score if ro else 0.0,
            "cited_chunks": "; ".join([f"{c.source_id}#chunk_{c.chunk_index}" for c in (ro.citations if ro else [])])
        })
    except Exception as e:
        print(f"Error {qid}: {e}", flush=True)
        oracle_results.append({
            "query_id": qid,
            "benchmark_type": q["benchmark_type"],
            "expected_outcome": exp_out,
            "expected_action_type": exp_act or "None",
            "context_type": context_type,
            "predicted_outcome": "error",
            "predicted_action": "None",
            "abstention_reason": f"EXCEPTION: {e}",
            "correct": False,
            "confidence_score": 0.0,
            "cited_chunks": ""
        })

csv_path = audit_dir / "oracle_context_diagnostic_24.csv"
with open(csv_path, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=[
        "query_id", "benchmark_type", "expected_outcome", "expected_action_type",
        "context_type", "predicted_outcome", "predicted_action", "abstention_reason",
        "correct", "confidence_score", "cited_chunks"
    ])
    writer.writeheader()
    writer.writerows(oracle_results)

# Confusion Matrix
classes = ["act", "escalate", "refuse"]
cm = {exp: {pred: 0 for pred in classes} for exp in classes}
for r in oracle_results:
    e = r["expected_outcome"]
    p = r["predicted_outcome"]
    if e in cm and p in cm[e]:
        cm[e][p] += 1

n = len(oracle_results)
k_correct = sum(1 for r in oracle_results if r["correct"])
k_abst = sum(1 for r in oracle_results if r["predicted_outcome"] == "refuse")

print("\n" + "="*80)
print(f"ORACLE DIAGNOSTIC SUMMARY (N={n}) - Saved to {csv_path}")
print("="*80)
print(f"Outcome Correctness : {k_correct}/{n} ({k_correct/n*100:.1f}%)")
print(f"Abstention Rate     : {k_abst}/{n} ({k_abst/n*100:.1f}%)")

print("\nORACLE CONFUSION MATRIX (Rows = Expected, Cols = Predicted [act, escalate, refuse]):")
print(f"{'Expected':<12} | {'Pred: act':<10} | {'Pred: escalate':<15} | {'Pred: refuse':<12}")
print("-" * 55)
for exp in ["act", "escalate", "refuse"]:
    print(f"{exp:<12} | {cm[exp]['act']:<10} | {cm[exp]['escalate']:<15} | {cm[exp]['refuse']:<12}")
