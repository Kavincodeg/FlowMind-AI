import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.retrieval.in_memory_retriever import InMemoryRetriever

retriever = InMemoryRetriever()
print(f"Total chunks indexed: {len(retriever.chunks)}")

chunk_map = {f"{c.source_id}#chunk_{c.chunk_index}": c for c in retriever.chunks}
sample_cids = ["refund_policy.md#chunk_1", "escalation_policy.md#chunk_1", "team_routing.md#chunk_2"]
for cid in sample_cids:
    c = chunk_map.get(cid)
    print(cid, "Found:", c is not None, "Len:", len(c.content) if c else 0)
