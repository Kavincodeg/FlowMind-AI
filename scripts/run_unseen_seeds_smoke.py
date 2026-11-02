import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.retrieval.hybrid_retriever import hybrid_retrieve

# Load test_queries.json
queries_path = ROOT / "backend" / "data" / "test_queries.json"
with open(queries_path, "r", encoding="utf-8") as f:
    ALL_QUERIES = json.load(f)
QMAP = {q["id"]: q for q in ALL_QUERIES}

test_qids = ["Q007", "Q044"]

print("=" * 100)
print("REAL-PATH SEED DIVERSITY TEST (UNSEEN DEV QUERIES: Q007 & Q044)")
print("Engine: Flat Enum Schema + Real Hybrid Retrieval + Asymmetric Verifier")
print("=" * 100)

for qid in test_qids:
    q = QMAP[qid]
    print(f"\n=========================================================================================")
    print(f"QUERY {qid} (Expected: {q['expected_outcome']} | {q.get('expected_action')})")
    print(f"Text: {q['query_text']}")
    print(f"=========================================================================================")
    
    req = ComplaintInvestigationRequest(
        customer_id=q.get("customer_id", f"CUST-DEV-{qid}"),
        customer_name=q.get("customer_name", "Benchmark Customer"),
        issue_summary=q["query_text"],
    )
    
    for seed in [42, 43]:
        print(f"\n--- Running {qid} with SEED = {seed} ---")
        provider = OllamaLLMProvider(temperature=0.3, seed=seed)
        engine = ReasoningEngine(retriever_fn=hybrid_retrieve, llm_provider=provider)
        
        ro = engine.investigate(req)
        
        act = ro.recommendation.action_type.value if ro.recommendation else "None"
        print(f"Final Status: {ro.status}")
        print(f"Final Action: {act}")
        print(f"Attempts Count: {len(ro.attempts)}")
        for att in ro.attempts:
            print(f"  Attempt {att.get('attempt')}: recorded_seed={att.get('seed')}, eval_count={att.get('eval_count')}, done_reason={att.get('done_reason')}")
        print(f"Raw Output:\n{ro.raw_llm_response}")

print("\n" + "=" * 100)
print("REAL-PATH SEED DIVERSITY TEST COMPLETE")
print("=" * 100)
