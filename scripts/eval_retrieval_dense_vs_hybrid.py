import json
import sys
import re
from pathlib import Path
from typing import List, Dict, Any, Tuple
import numpy as np
from rank_bm25 import BM25Okapi

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.retrieval.in_memory_retriever import InMemoryRetriever
from backend.retrieval.models import RetrievalQuery
from backend.evaluation.runner import CHUNK_ALIAS_MAP
from backend.evaluation.stats import compute_retrieval_metrics

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"

with open(DATA_FILE, "r", encoding="utf-8") as f:
    all_queries = json.load(f)

# Only dev queries with expected chunks
dev_queries = [
    q for q in all_queries 
    if q.get("split") == "dev" and len(q.get("expected_chunk_ids", [])) > 0
]
print(f"Loaded {len(dev_queries)} dev queries with expected chunks.")

# Initialize Dense Retriever
dense_retriever = InMemoryRetriever()
chunks = dense_retriever._chunks
corpus_texts = [c.content for c in chunks]

# Tokenize corpus for BM25
tokenized_corpus = [re.findall(r"\w+", doc.lower()) for doc in corpus_texts]
bm25 = BM25Okapi(tokenized_corpus)

def evaluate_retrieval(retrieval_fn, ks=[5, 8, 10]):
    results_by_type: Dict[str, Dict[str, List[float]]] = {}
    overall: Dict[str, List[float]] = {f"recall@{k}": [] for k in ks}
    overall.update({f"precision@{k}": [] for k in ks})
    overall["mrr"] = []

    for q in dev_queries:
        btype = q.get("benchmark_type", "normal")
        if btype not in results_by_type:
            results_by_type[btype] = {f"recall@{k}": [] for k in ks}
            results_by_type[btype].update({f"precision@{k}": [] for k in ks})
            results_by_type[btype]["mrr"] = []

        q_text = q["query_text"]
        raw_exp = q.get("expected_chunk_ids", [])
        can_exp = [CHUNK_ALIAS_MAP.get(cid, cid) for cid in raw_exp]

        retrieved_ids = retrieval_fn(q_text, max(ks))
        can_retrieved = [CHUNK_ALIAS_MAP.get(cid, cid) for cid in retrieved_ids]

        # Calculate metrics for each k
        for k in ks:
            sub_ret = can_retrieved[:k]
            hits = sum(1 for c in can_exp if c in sub_ret)
            rec = hits / len(can_exp) if can_exp else 0.0
            prec = hits / k if k else 0.0
            results_by_type[btype][f"recall@{k}"].append(rec)
            results_by_type[btype][f"precision@{k}"].append(prec)
            overall[f"recall@{k}"].append(rec)
            overall[f"precision@{k}"].append(prec)

        # MRR
        rr = 0.0
        for rank, cid in enumerate(can_retrieved, 1):
            if cid in can_exp:
                rr = 1.0 / rank
                break
        results_by_type[btype]["mrr"].append(rr)
        overall["mrr"].append(rr)

    return results_by_type, overall

# 1. Dense Retrieval
def dense_retrieve_top_k(query_text: str, k: int) -> List[str]:
    q_emb = dense_retriever.embedder.embed_query(query_text)
    scores = np.dot(dense_retriever._embeddings, q_emb)
    top_indices = np.argsort(scores)[::-1][:k]
    return [chunks[idx].metadata.get("source_id", "") for idx in top_indices]

# 2. Hybrid Retrieval (Dense + BM25 with RRF)
def hybrid_retrieve_top_k(query_text: str, k: int, rrf_k: int = 60) -> List[str]:
    # Dense scores
    q_emb = dense_retriever.embedder.embed_query(query_text)
    dense_scores = np.dot(dense_retriever._embeddings, q_emb)
    dense_ranks = np.argsort(dense_scores)[::-1]
    dense_rank_dict = {idx: rank for rank, idx in enumerate(dense_ranks, 1)}

    # BM25 scores
    tokenized_query = re.findall(r"\w+", query_text.lower())
    bm25_scores = bm25.get_scores(tokenized_query)
    bm25_ranks = np.argsort(bm25_scores)[::-1]
    bm25_rank_dict = {idx: rank for rank, idx in enumerate(bm25_ranks, 1)}

    # Reciprocal Rank Fusion
    rrf_scores = {}
    for idx in range(len(chunks)):
        d_rank = dense_rank_dict[idx]
        b_rank = bm25_rank_dict[idx]
        rrf_scores[idx] = (1.0 / (rrf_k + d_rank)) + (1.0 / (rrf_k + b_rank))

    top_hybrid_indices = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)[:k]
    return [chunks[idx].metadata.get("source_id", "") for idx in top_hybrid_indices]

print("\n--- Evaluating Dense Retrieval ---")
dense_by_type, dense_overall = evaluate_retrieval(dense_retrieve_top_k)

print("\n--- Evaluating Hybrid Retrieval (Dense + BM25 RRF) ---")
hybrid_by_type, hybrid_overall = evaluate_retrieval(hybrid_retrieve_top_k)

report = {
    "dense": {"by_type": {}, "overall": {}},
    "hybrid": {"by_type": {}, "overall": {}},
}

for k in [5, 8, 10]:
    report["dense"]["overall"][f"recall@{k}"] = float(np.mean(dense_overall[f"recall@{k}"]))
    report["dense"]["overall"][f"precision@{k}"] = float(np.mean(dense_overall[f"precision@{k}"]))
    report["hybrid"]["overall"][f"recall@{k}"] = float(np.mean(hybrid_overall[f"recall@{k}"]))
    report["hybrid"]["overall"][f"precision@{k}"] = float(np.mean(hybrid_overall[f"precision@{k}"]))
report["dense"]["overall"]["mrr"] = float(np.mean(dense_overall["mrr"]))
report["hybrid"]["overall"]["mrr"] = float(np.mean(hybrid_overall["mrr"]))

for btype in dense_by_type:
    report["dense"]["by_type"][btype] = {
        f"recall@{k}": float(np.mean(dense_by_type[btype][f"recall@{k}"])) for k in [5, 8, 10]
    }
    report["dense"]["by_type"][btype]["mrr"] = float(np.mean(dense_by_type[btype]["mrr"]))
    
    report["hybrid"]["by_type"][btype] = {
        f"recall@{k}": float(np.mean(hybrid_by_type[btype][f"recall@{k}"])) for k in [5, 8, 10]
    }
    report["hybrid"]["by_type"][btype]["mrr"] = float(np.mean(hybrid_by_type[btype]["mrr"]))

print(json.dumps(report, indent=2))

# Find 3 queries where top retrieved results look equally relevant to the gold ticket
print("\n=== 3 QUERIES WITH EQUALLY RELEVANT CANDIDATES ===")
candidate_queries = []
for q in dev_queries:
    qid = q.get("id") or q.get("query_id")
    q_text = q["query_text"]
    raw_exp = q.get("expected_chunk_ids", [])
    can_exp = [CHUNK_ALIAS_MAP.get(cid, cid) for cid in raw_exp]
    top_5_ids = dense_retrieve_top_k(q_text, 5)
    # Check if gold ticket is not rank 1, but retrieved tickets are in same category
    if can_exp and can_exp[0] not in top_5_ids[:1]:
        candidate_queries.append({
            "query_id": qid,
            "query_text": q_text,
            "gold_chunk": can_exp[0],
            "top_retrieved": top_5_ids[:3],
        })
    if len(candidate_queries) >= 3:
        break

for cq in candidate_queries:
    print(f"\nQuery {cq['query_id']}: '{cq['query_text']}'")
    print(f"  Gold expected: {cq['gold_chunk']}")
    print(f"  Top retrieved: {cq['top_retrieved']}")
