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
print("REPLAY ENGINE ON STORED RAW OUTPUTS (BEFORE ASYMMETRIC RULE)")
print("=" * 80)

reproduced_status = 0
reproduced_act = 0

for idx, r in enumerate(run1, 1):
    qid = r["query_id"]
    q = QMAP[qid]
    stored_status = r["status"]
    stored_act = r.get("predicted_action")
    raw_response = r.get("raw_llm_response")
    
    req = ComplaintInvestigationRequest(
        customer_id=q.get("customer_id", f"CUST-DEV-{qid}"),
        customer_name=q.get("customer_name", "Benchmark Customer"),
        issue_summary=q["query_text"],
    )
    
    ro = engine.investigate(req, precomputed_raw_response=raw_response)
    act = ro.recommendation.action_type.value if ro.recommendation else None
    
    # In run1, ro.status was RECOMMENDATION_READY which orchestrator auto-approved to COMPLETED
    # So RECOMMENDATION_READY matches COMPLETED/RECOMMENDATION_READY
    status_str = ro.status if isinstance(ro.status, str) else ro.status.value
    stored_status_str = stored_status if isinstance(stored_status, str) else stored_status.value
    
    # Action match is primary
    act_match = (str(act) == str(stored_act))
    status_match = (status_str == stored_status_str or (status_str == "RECOMMENDATION_READY" and stored_status_str == "COMPLETED"))
    
    if status_match and act_match:
        reproduced_status += 1
        reproduced_act += 1
    else:
        print(f"Mismatch on {qid}: StoredAction={stored_act}, ReplayAction={act} | StoredStatus={stored_status_str}, ReplayStatus={status_str}")

print("-" * 80)
print(f"Action & Status Reproduction: {reproduced_act}/24 ({reproduced_act/24*100:.1f}%)")
print("=" * 80)
