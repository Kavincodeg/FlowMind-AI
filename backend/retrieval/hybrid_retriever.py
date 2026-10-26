"""
FlowMind AI - Hybrid Retriever (Dense MiniLM + BM25 Reciprocal Rank Fusion)

Combines:
  1. Dense semantic search: SentenceTransformers all-MiniLM-L6-v2 cosine similarity.
  2. Sparse lexical search: BM25Okapi over tokenized chunks.
  3. Reciprocal Rank Fusion (RRF) with default k=60.

Applies metadata filtering (e.g. source_type='ticket' or 'policy') consistently.
Shared across System A (Plain-RAG) and System B (Grounded Pipeline).
"""
from __future__ import annotations

import logging
import re
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
import numpy as np
from rank_bm25 import BM25Okapi

from backend.retrieval.in_memory_retriever import InMemoryRetriever, get_in_memory_retriever
from backend.retrieval.models import (
    Chunk,
    MetadataFilter,
    RetrievalQuery,
    RetrievalResult,
    RetrievedChunk,
)

logger = logging.getLogger(__name__)


class HybridRetriever:
    """
    Hybrid retriever fusing dense sentence embeddings and BM25 lexical scores via RRF.
    """

    def __init__(
        self,
        dense_retriever: Optional[InMemoryRetriever] = None,
        rrf_constant: int = 60,
    ):
        self.dense_retriever = dense_retriever or get_in_memory_retriever()
        self.rrf_constant = rrf_constant

        # Pre-tokenize all chunks in the corpus for BM25
        self._chunks = self.dense_retriever._chunks
        self._corpus_tokens = [
            re.findall(r"\w+", (c.content or "").lower())
            for c in self._chunks
        ]
        self._bm25 = BM25Okapi(self._corpus_tokens)
        logger.info(
            "Initialized HybridRetriever with %d indexed chunks (Dense MiniLM + BM25Okapi, RRF k=%d)",
            len(self._chunks),
            self.rrf_constant,
        )

    def retrieve(self, query: RetrievalQuery) -> RetrievalResult:
        """Execute hybrid retrieval combining dense and sparse rankings via RRF."""
        t0 = time.perf_counter()

        # 1. Apply metadata filtering to identify candidate indices
        filter_dict = query.filters.model_dump(exclude_none=True) if query.filters else {}
        candidate_indices = []
        for idx, chunk in enumerate(self._chunks):
            if filter_dict:
                meta = chunk.metadata
                match = True
                for k, v in filter_dict.items():
                    if meta.get(k) != v:
                        match = False
                        break
                if not match:
                    continue
            candidate_indices.append(idx)

        if not candidate_indices:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            return RetrievalResult(
                query_text=query.query_text,
                chunks=[],
                total_found=0,
                filters_applied=filter_dict,
                retrieval_time_ms=round(elapsed_ms, 2),
            )

        # 2. Dense Cosine Similarity
        query_vec = self.dense_retriever.embedder.embed_query(query.query_text)
        cand_embeddings = self.dense_retriever._embeddings[candidate_indices]
        dense_sims = cand_embeddings @ query_vec

        # Dense rank order among candidates (0-indexed rank)
        dense_ranked_order = np.argsort(-dense_sims)
        dense_ranks = {
            candidate_indices[cand_pos]: rank + 1
            for rank, cand_pos in enumerate(dense_ranked_order)
        }

        # 3. BM25 Lexical Ranking
        query_tokens = re.findall(r"\w+", query.query_text.lower())
        bm25_all_scores = self._bm25.get_scores(query_tokens)
        bm25_cand_scores = [bm25_all_scores[idx] for idx in candidate_indices]

        # BM25 rank order among candidates
        bm25_ranked_order = np.argsort(-np.array(bm25_cand_scores))
        bm25_ranks = {
            candidate_indices[cand_pos]: rank + 1
            for rank, cand_pos in enumerate(bm25_ranked_order)
        }

        # 4. Reciprocal Rank Fusion (RRF)
        rrf_scores = []
        for idx in candidate_indices:
            r_dense = dense_ranks[idx]
            r_bm25 = bm25_ranks[idx]
            rrf_score = (1.0 / (self.rrf_constant + r_dense)) + (1.0 / (self.rrf_constant + r_bm25))
            rrf_scores.append((rrf_score, idx))

        # Sort descending by RRF score
        rrf_scores.sort(key=lambda x: x[0], reverse=True)

        results: List[RetrievedChunk] = []
        for rrf_score, orig_idx in rrf_scores[:query.top_k]:
            chunk = self._chunks[orig_idx]
            meta = dict(chunk.metadata)
            stype = meta.get("source_type", "ticket")
            sid = meta.get("source_id", "")

            doc_id = uuid.uuid5(uuid.NAMESPACE_DNS, f"{stype}:{sid}")
            chunk_id = uuid.uuid5(uuid.NAMESPACE_DNS, f"{stype}:{sid}:{chunk.chunk_index}")

            results.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    doc_id=doc_id,
                    source_type=stype,
                    source_id=sid,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    score=round(float(rrf_score), 5),
                    metadata=meta,
                )
            )

        elapsed_ms = (time.perf_counter() - t0) * 1000
        return RetrievalResult(
            query_text=query.query_text,
            chunks=results,
            total_found=len(results),
            filters_applied=filter_dict,
            retrieval_time_ms=round(elapsed_ms, 2),
        )


# Global singleton instance
_hybrid_retriever: Optional[HybridRetriever] = None


def get_hybrid_retriever() -> HybridRetriever:
    """Get or initialize the hybrid retriever singleton."""
    global _hybrid_retriever
    if _hybrid_retriever is None:
        _hybrid_retriever = HybridRetriever()
    return _hybrid_retriever


def hybrid_retrieve(query: RetrievalQuery) -> RetrievalResult:
    """Functional retrieval interface for HybridRetriever."""
    return get_hybrid_retriever().retrieve(query)
