import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.retrieval.models import MetadataFilter, RetrievalQuery

# Load dev24 run file
run_file = ROOT / "backend" / "evaluation" / "results" / "audit" / "dev24_real_run_25211fc.json"
with open(run_file, "r", encoding="utf-8") as f:
    data = json.load(f)

b_entries = {r["query_id"]: r for r in data["system_b"]}
target_ids = ["Q002", "Q054", "Q005", "Q077", "Q089"]

def normalize(text: str) -> str:
    clean = re.sub(r'[^a-zA-Z0-9]', ' ', text).lower()
    return " ".join(clean.split())

print("=" * 80)
print("DETAILED VERIFIER DIAGNOSTIC FOR 5 CITATION_INTEGRITY_FAILURE CASES")
print("=" * 80)

from backend.reasoning.engine import ReasoningEngine
engine = ReasoningEngine(retriever_fn=hybrid_retrieve)

for qid in target_ids:
    row = b_entries[qid]
    qtext = row["query_text"]
    raw_json_str = row["raw_llm_response"] or ""
    clean_json = raw_json_str.strip()
    if clean_json.count("{") > clean_json.count("}"):
        clean_json = clean_json.rstrip() + "\n  ]\n}"
    try:
        model_obj = json.loads(clean_json)
    except Exception as e:
        print(f"Error parsing json for {qid}: {e}")
        model_obj = {}
    
    print("\n" + "#" * 80)
    print(f"QUERY {qid}: \"{qtext}\"")
    print(f"Expected Outcome: {row['expected_outcome']} | Expected Action: {row['expected_action_type']}")
    print(f"Recorded Status : {row['status']} | Recorded Abstention: {row['abstention_reason']}")
    print(f"Recorded Rationale: {row['rationale']}")
    print("-" * 80)
    print("RAW MODEL JSON:")
    print(raw_json_str)
    print("-" * 80)
    
    # Retrieve the exact chunks available to the engine for this query
    t_res = hybrid_retrieve(RetrievalQuery(query_text=qtext, top_k=8, filters=MetadataFilter(source_type="ticket"), score_threshold=0.25))
    p_res = hybrid_retrieve(RetrievalQuery(query_text=qtext, top_k=8, filters=MetadataFilter(source_type="policy"), score_threshold=0.25))
    all_retrieved = t_res.chunks + p_res.chunks
    
    retrieved_map = {}
    for c in all_retrieved:
        retrieved_map[(c.source_type, c.source_id, c.chunk_index)] = c.content
        
    retrieved_sources = {c.source_id for c in all_retrieved}
    print(f"Retrieved Chunks Count: {len(all_retrieved)}")
    print(f"Retrieved Sources: {sorted(list(retrieved_sources))}")
    for c in all_retrieved:
        print(f"  - [{c.source_type}] {c.source_id}#chunk_{c.chunk_index} (len={len(c.content)})")
        
    print("\nCITATIONS SUBMITTED BY MODEL & MATCH ANALYSIS:")
    citations = model_obj.get("citations", [])
    for idx, cit in enumerate(citations, 1):
        st = cit.get("source_type")
        sid = cit.get("source_id")
        cidx = cit.get("chunk_index", 0)
        snippet = cit.get("snippet", "")
        norm_snip = normalize(snippet)
        
        print(f"\n  Citation {idx}: source_id='{sid}', chunk_index={cidx}, snippet='{snippet[:80]}...'")
        
        # Check 1: was source_id retrieved?
        if sid not in retrieved_sources:
            print(f"    Check fired: SOURCE_NOT_RETRIEVED ('{sid}' was never retrieved in top-k)")
            continue
            
        # Check 2: check cited chunk
        cited_content = retrieved_map.get((st, sid, cidx))
        if cited_content is not None:
            norm_cited = normalize(cited_content)
            if norm_snip in norm_cited:
                print(f"    Match found: Exact cited chunk {sid}#chunk_{cidx} CONTAINS the snippet!")
                continue
            else:
                print(f"    Mismatch: Cited chunk {sid}#chunk_{cidx} does NOT contain snippet.")
        else:
            retrieved_indices_for_sid = [k[2] for k in retrieved_map if k[1] == sid]
            print(f"    Mismatch: Cited chunk_index {cidx} was not retrieved for '{sid}' (retrieved chunks: {retrieved_indices_for_sid})")
            
        # Check 3: search ANY retrieved chunk for this source
        found_in_chunks = []
        for (c_st, c_sid, c_idx), content in retrieved_map.items():
            if c_sid == sid:
                if norm_snip in normalize(content):
                    found_in_chunks.append(c_idx)
                    
        if found_in_chunks:
            print(f"    REPAIRABLE: Snippet FOUND in other retrieved chunk(s) of '{sid}': {found_in_chunks}")
        else:
            print(f"    Check fired: SNIPPET_NOT_IN_ANY_RETRIEVED_CHUNK for '{sid}'")

print("\n" + "=" * 80)
