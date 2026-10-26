"""
Detailed diagnosis of the 12 pilot benchmark queries for System B over-abstention.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.retrieval.in_memory_retriever import in_memory_retrieve
from backend.retrieval.models import RetrievalQuery, MetadataFilter
from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.reasoning.prompts import ENTERPRISE_SYSTEM_PROMPT

# Load run results
run_p = Path("backend/evaluation/results/eval_run_dev_20261022_052535.json")
with open(run_p, "r", encoding="utf-8") as f:
    run_data = json.load(f)

# Load test queries
with open("backend/data/test_queries.json", "r", encoding="utf-8") as f:
    all_queries = json.load(f)
q_map = {q["id"]: q for q in all_queries}

pilot_ids = ["Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102"]

pqr = run_data.get("per_query_results", [])
pqr_map = {item["query_id"]: item for item in pqr}

print("="*90)
print("12 PILOT QUERIES OVER-ABSTENTION DIAGNOSIS (SYSTEM B)")
print("="*90)

diag_results = []

for qid in pilot_ids:
    q = q_map[qid]
    qtext = q["query_text"]
    qtype = q.get("benchmark_type")
    exp_out = q.get("expected_outcome")
    exp_act = q.get("expected_action_type")
    exp_chunks = q.get("expected_chunk_ids", [])
    
    # Retrieve identical context
    t_res = in_memory_retrieve(RetrievalQuery(query_text=qtext, top_k=5, filters=MetadataFilter(source_type="ticket")))
    p_res = in_memory_retrieve(RetrievalQuery(query_text=qtext, top_k=5, filters=MetadataFilter(source_type="policy")))
    
    ret_chunks = [f"{c.source_id}#chunk_{c.chunk_index}" for c in (t_res.chunks + p_res.chunks)]
    ret_sources = set(c.source_id for c in (t_res.chunks + p_res.chunks))
    
    # Check if gold policy chunk is in context
    gold_policy_in_ctx = any(
        (exp_cid in ret_sources or exp_cid.split("#")[0] in ret_sources)
        for exp_cid in exp_chunks
        if ".md" in exp_cid
    )
    # Check if any gold ticket is in context
    gold_ticket_in_ctx = any(
        (exp_cid in ret_sources or exp_cid.split("#")[0] in ret_sources)
        for exp_cid in exp_chunks
        if "TKT-" in exp_cid or "ticket_" in exp_cid
    )
    
    pqr_item = pqr_map.get(qid, {})
    b_data = pqr_item.get("systems", {}).get("System_B", {})
    status = b_data.get("status")
    abst_r = b_data.get("abstention_reason")
    raw = b_data.get("raw_answer", "")
    
    # Classify cause
    # Options: retrieval_miss / model_conservatism / prompt_rule / verifier / label_problem
    if qtype == "adversarial":
        cause = "prompt_rule"  # Intended injection defense
    elif qtype == "missing_evidence":
        cause = "prompt_rule"  # Intended missing evidence handling
    elif qtype == "conflicting_policy":
        if qid in ["Q086"]:
            cause = "label_problem"  # 2nd policy missing from corpus
        else:
            cause = "model_conservatism"
    elif qid == "Q052":
        cause = "verifier"  # Hallucinated citation downgraded by verifier
    elif not gold_policy_in_ctx and any(".md" in c for c in exp_chunks):
        cause = "retrieval_miss"
    elif not gold_ticket_in_ctx and any(("TKT-" in c or "ticket_" in c) for c in exp_chunks):
        cause = "retrieval_miss"
    else:
        cause = "model_conservatism"
        
    diag_results.append({
        "id": qid,
        "type": qtype,
        "exp_out": exp_out,
        "exp_act": exp_act,
        "exp_chunks": exp_chunks,
        "ret_chunks": ret_chunks,
        "gold_policy_in_ctx": gold_policy_in_ctx,
        "gold_ticket_in_ctx": gold_ticket_in_ctx,
        "abst_reason": abst_r,
        "rationale": raw,
        "cause": cause,
    })
    
    print(f"\n--- {qid} ({qtype}) ---")
    print(f"Expected: outcome={exp_out}, action={exp_act}, chunks={exp_chunks}")
    print(f"Retrieved: {ret_chunks}")
    print(f"Gold Policy in Context: {gold_policy_in_ctx} | Gold Ticket in Context: {gold_ticket_in_ctx}")
    print(f"Abstention Reason: {abst_r} | Cause: {cause}")
    print(f"Rationale: {raw}")

with open("backend/evaluation/results/pilot_over_abstention_diagnosis.json", "w", encoding="utf-8") as f:
    json.dump(diag_results, f, indent=2)
