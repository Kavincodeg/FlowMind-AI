"""
Inspect retrieved lists and chunk text for Q001-Q003 undercounting examples.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.retrieval.models import RetrievalQuery, MetadataFilter

with open("backend/data/test_queries.json", "r", encoding="utf-8") as f:
    queries = json.load(f)
q_map = {q["id"]: q for q in queries}

with open("backend/data/synthetic/tickets.json", "r", encoding="utf-8") as f:
    tickets = json.load(f)
t_map = {t["ticket_id"]: t for t in tickets}

targets = ["Q001", "Q002", "Q003"]

for qid in targets:
    q = q_map[qid]
    print("\n" + "="*80)
    print(f"QUERY {qid}: {q['query_text']}")
    print(f"Expected chunks (Gold): {q.get('expected_chunk_ids')}")
    print("="*80)
    
    t_res = hybrid_retrieve(RetrievalQuery(query_text=q["query_text"], top_k=8, filters=MetadataFilter(source_type="ticket")))
    p_res = hybrid_retrieve(RetrievalQuery(query_text=q["query_text"], top_k=8, filters=MetadataFilter(source_type="policy")))
    
    print("\nTop Retrieved Tickets:")
    for rank, c in enumerate(t_res.chunks[:5], 1):
        t_data = t_map.get(c.source_id, {})
        print(f"  {rank}. {c.source_id} (RRF score={c.score:.4f}, cat={t_data.get('issue_category')}):")
        print(f"     Customer: {t_data.get('customer_name')}")
        print(f"     Description: {t_data.get('issue_description')[:140]}...")
        
    print("\nTop Retrieved Policies:")
    for rank, c in enumerate(p_res.chunks[:5], 1):
        print(f"  {rank}. {c.source_id}#chunk_{c.chunk_index} (RRF score={c.score:.4f}):")
        print(f"     Snippet: {c.content[:140]}...")
