import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.retrieval.hybrid_retriever import hybrid_retrieve

# Load test_queries.json
queries_path = ROOT / "backend" / "data" / "test_queries.json"
with open(queries_path, "r", encoding="utf-8") as f:
    ALL_QUERIES = json.load(f)
QMAP = {q["id"]: q for q in ALL_QUERIES}

# Load run 1 of current_prompt from ticket_framing_experiment_24.json
run_path = ROOT / "backend" / "evaluation" / "results" / "audit" / "ticket_framing_experiment_24.json"
with open(run_path, "r", encoding="utf-8") as f:
    exp_data = json.load(f)

run1 = exp_data["current_prompt"][0]
engine = ReasoningEngine(retriever_fn=hybrid_retrieve)

print("=" * 80)
print("EVALUATING TUNING-24 ACCURACY UNDER NEW ASYMMETRIC CITATION RULE")
print("=" * 80)

correct_count = 0
for idx, r in enumerate(run1, 1):
    qid = r["query_id"]
    q = QMAP[qid]
    exp = q["expected_outcome"]
    raw_response = r.get("raw_llm_response")
    
    req = ComplaintInvestigationRequest(
        customer_id=q.get("customer_id", f"CUST-DEV-{qid}"),
        customer_name=q.get("customer_name", "Benchmark Customer"),
        issue_summary=q["query_text"],
    )
    
    ro = engine.investigate(req, precomputed_raw_response=raw_response)
    
    # Determine outcome
    if ro.status == "ABSTAINED":
        pred_outcome = "refuse"
    elif ro.recommendation:
        if ro.recommendation.action_type.value == "ESCALATE_TICKET":
            pred_outcome = "escalate"
        else:
            pred_outcome = "act"
    else:
        pred_outcome = "refuse"
        
    is_cor = (pred_outcome == exp)
    if is_cor:
        correct_count += 1
        
    act_str = ro.recommendation.action_type.value if ro.recommendation else "None"
    print(f"[{idx:2d}/24] {qid}: Pred={pred_outcome:<8} (Exp={exp:<8}) | Action={act_str:<26} | Correct={str(is_cor):<5} | Status={ro.status}")

print("-" * 80)
print(f"Tuning-24 Accuracy under New Asymmetric Rule: {correct_count}/24 ({correct_count/24*100:.1f}%)")
print("=" * 80)
