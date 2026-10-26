"""
Evaluate Hybrid Retriever (k=8) on dev queries with expected chunks,
reporting recall separately for policy chunks and ticket chunks.
"""
import json
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.retrieval.models import RetrievalQuery, MetadataFilter
from backend.evaluation.runner import CHUNK_ALIAS_MAP

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"

with open(DATA_FILE, "r", encoding="utf-8") as f:
    all_queries = json.load(f)

# Strictly dev queries with expected chunks
dev_queries = [
    q for q in all_queries 
    if q.get("split") == "dev" and len(q.get("expected_chunk_ids", [])) > 0
]

print(f"Auditing retrieval on {len(dev_queries)} DEV queries with expected chunks (HELD-OUT STRICTLY EXCLUDED).")

policy_recalls = []
ticket_recalls = []
overall_recalls = []

for q in dev_queries:
    qid = q["id"]
    qtext = q["query_text"]
    raw_exp = q.get("expected_chunk_ids", [])
    can_exp = [CHUNK_ALIAS_MAP.get(cid, cid) for cid in raw_exp]
    
    # Split expected chunks into policy vs ticket
    exp_policies = [c for c in can_exp if ".md" in c]
    exp_tickets = [c for c in can_exp if "TKT-" in c or "ticket_" in c]
    
    # Retrieve top 8 tickets and top 8 policies (as done in standard pipeline)
    t_res = hybrid_retrieve(RetrievalQuery(query_text=qtext, top_k=8, filters=MetadataFilter(source_type="ticket")))
    p_res = hybrid_retrieve(RetrievalQuery(query_text=qtext, top_k=8, filters=MetadataFilter(source_type="policy")))
    
    ret_sources = [c.source_id for c in (t_res.chunks + p_res.chunks)]
    can_ret = [CHUNK_ALIAS_MAP.get(cid, cid) for cid in ret_sources]
    
    # Overall recall
    hits_overall = sum(1 for c in can_exp if c in can_ret)
    rec_overall = hits_overall / len(can_exp) if can_exp else 1.0
    overall_recalls.append(rec_overall)
    
    # Policy recall
    if exp_policies:
        hits_pol = sum(1 for c in exp_policies if c in can_ret)
        rec_pol = hits_pol / len(exp_policies)
        policy_recalls.append(rec_pol)
        
    # Ticket recall
    if exp_tickets:
        hits_tkt = sum(1 for c in exp_tickets if c in can_ret)
        rec_tkt = hits_tkt / len(exp_tickets)
        ticket_recalls.append(rec_tkt)

print("\n" + "="*60)
print(f"HYBRID RETRIEVAL (k=8) RESULTS ON DEV QUERIES (N={len(dev_queries)}):")
print("="*60)
print(f"Overall Chunk Recall@8: {sum(overall_recalls)/len(overall_recalls):.4f} ({sum(overall_recalls):.1f}/{len(overall_recalls)})")
if policy_recalls:
    print(f"Policy Chunk Recall@8:  {sum(policy_recalls)/len(policy_recalls):.4f} ({sum(policy_recalls):.1f}/{len(policy_recalls)}) on {len(policy_recalls)} queries")
if ticket_recalls:
    print(f"Ticket Chunk Recall@8:  {sum(ticket_recalls)/len(ticket_recalls):.4f} ({sum(ticket_recalls):.1f}/{len(ticket_recalls)}) on {len(ticket_recalls)} queries")
