import json
from pathlib import Path
import sys

ROOT = Path('.').resolve()
sys.path.insert(0, str(ROOT))

from backend.retrieval.ingestion import load_tickets
from backend.evaluation.runner import CHUNK_ALIAS_MAP
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.retrieval.models import RetrievalQuery, MetadataFilter

queries = json.load(open('backend/data/test_queries.json', encoding='utf-8'))
docs_t, chunks_t = load_tickets(ROOT / 'backend' / 'data' / 'synthetic' / 'tickets.json')
tickets_by_id = {c.metadata['source_id']: c for c in chunks_t}

alias_queries = []
for q in queries:
    for cid in q.get('expected_chunk_ids', []):
        if 'ticket_' in cid and '_chunk_0' in cid:
            alias_queries.append((q['id'], q.get('split'), cid, q['query_text']))

print(f"=== COMPLETE LIST OF QUERIES WITH ticket_*_chunk_0 LABELS (TOTAL: {len(alias_queries)}) ===\n")
for qid, split, raw_label, qtext in alias_queries:
    target_sid = CHUNK_ALIAS_MAP.get(raw_label, "UNKNOWN")
    target_chunk = tickets_by_id.get(target_sid)
    target_text = target_chunk.content if target_chunk else "TARGET TICKET NOT FOUND IN TICKETS.JSON"
    
    # Retrieve top 3 tickets
    rq = RetrievalQuery(
        query_text=qtext,
        top_k=3,
        filters=MetadataFilter(source_type="ticket"),
    )
    ret_res = hybrid_retrieve(rq)
    
    print(f"--------------------------------------------------------------------------------")
    print(f"QUERY ID: {qid} | SPLIT: {split} | RAW LABEL: {raw_label}")
    print(f"QUERY TEXT: \"{qtext}\"")
    print(f"ALIAS TARGET: {target_sid}")
    print(f"ALIAS TARGET FULL TEXT:\n{target_text}\n")
    print("TOP-3 RETRIEVED TICKETS:")
    for i, c in enumerate(ret_res.chunks[:3], 1):
        print(f"  {i}. [{c.source_id}#chunk_{c.chunk_index}] (score={c.score:.4f}):")
        print(f"     {c.content}")
    print()
