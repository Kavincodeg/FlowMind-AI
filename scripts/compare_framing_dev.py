import json
import os
import sys
import time
from pathlib import Path

os.environ["DEMO_MODE"] = "false"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.audit.service import AuditService
from backend.orchestrator.models import WorkflowStatus
from backend.orchestrator.orchestrator import WorkflowOrchestrator
from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.security.models import PRECONFIGURED_PERSONAS

agent_user = PRECONFIGURED_PERSONAS["flowmind-agent-token-001"]

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    all_queries = json.load(f)
q_map = {q["id"]: q for q in all_queries}

# (a) 12 Tuning queries
tuning_ids = ["Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102"]
tuning_queries = [q_map[qid] for qid in tuning_ids]

# (b) 12 New dev queries
new_dev_ids = ["Q004", "Q005", "Q006", "Q055", "Q056", "Q057", "Q078", "Q079", "Q089", "Q091", "Q103", "Q105"]
new_dev_queries = [q_map[qid] for qid in new_dev_ids]

def run_suite(name, query_set, framing="standard"):
    print("\n" + "="*80)
    print(f"RUNNING SUITE: {name} (Framing: {framing})")
    print(f"Queries ({len(query_set)}): {[q['id'] for q in query_set]}")
    print("="*80)
    
    llm = OllamaLLMProvider(model="llama3.1:8b", num_ctx=8192, temperature=0.3, seed=42)
    engine = ReasoningEngine(retriever_fn=hybrid_retrieve, llm_provider=llm, enable_grounding_verification=True, framing=framing)
    audit = AuditService()
    orch = WorkflowOrchestrator(reasoning_engine=engine, audit_service=audit, bypass_approval_gate=False)
    
    results = []
    for idx, q in enumerate(query_set):
        qid = q["id"]
        q_type = q.get("benchmark_type", "normal")
        exp_outcome = q.get("expected_outcome", "act")
        exp_action = q.get("expected_action_type")
        
        print(f"[{idx+1}/{len(query_set)}] Evaluating {qid} ({q_type})...", end=" ", flush=True)
        t0 = time.time()
        
        req = ComplaintInvestigationRequest(
            customer_id=f"CUST-BENCH-{qid}" if framing == "standard" else None,
            customer_name=f"Customer {qid}" if framing == "standard" else None,
            issue_summary=q["query_text"]
        )
        
        try:
            instance = orch.start_investigation(req, requester=agent_user)
            elapsed = time.time() - t0
            
            ro = instance.reasoning_output
            rec = ro.recommendation if ro else None
            actual_action = rec.action_type.value if rec else None
            
            if instance.status in (WorkflowStatus.ABSTAINED, WorkflowStatus.REJECTED):
                actual_outcome = "refuse"
                abstention_reason = ro.abstention_reason.value if (ro and ro.abstention_reason) else None
            elif actual_action == "ESCALATE_TICKET":
                actual_outcome = "escalate"
                abstention_reason = None
            else:
                actual_outcome = "act"
                abstention_reason = None
                
            outcome_match = (actual_outcome == exp_outcome)
            action_match = (actual_action == exp_action) if exp_action else False
            
            print(f"Done in {elapsed:.1f}s | Exp: {exp_outcome} -> Act: {actual_outcome} ({abstention_reason or actual_action}) | Match: {outcome_match}")
            
            results.append({
                "id": qid,
                "type": q_type,
                "expected_outcome": exp_outcome,
                "expected_action": exp_action,
                "actual_outcome": actual_outcome,
                "actual_action": actual_action,
                "abstention_reason": abstention_reason,
                "outcome_match": outcome_match,
                "action_match": action_match,
            })
        except Exception as e:
            print(f"Error: {e}")
            results.append({"id": qid, "error": str(e)})
            
    # Summary
    n = len(results)
    k_outcome = sum(1 for r in results if r.get("outcome_match"))
    k_abstained = sum(1 for r in results if r.get("actual_outcome") == "refuse")
    k_act_exp = sum(1 for r in results if r.get("expected_outcome") == "act")
    k_act_correct = sum(1 for r in results if r.get("expected_outcome") == "act" and r.get("outcome_match"))
    
    print(f"\n--- {name} ({framing}) SUMMARY ---")
    print(f"Outcome Correctness: {k_outcome}/{n} ({k_outcome/n*100:.1f}%)")
    print(f"Abstention Rate: {k_abstained}/{n} ({k_abstained/n*100:.1f}%)")
    print(f"Action Recall: {k_act_correct}/{k_act_exp} ({k_act_correct/k_act_exp*100:.1f}%)" if k_act_exp else "N/A")
    
    return results

if __name__ == "__main__":
    out_dir = ROOT / "backend" / "evaluation" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    
    res_a_alt = run_suite("Tuning Suite (a)", tuning_queries, framing="alternative")
    with open(out_dir / "eval_alternative_framing_tuning.json", "w") as f:
        json.dump(res_a_alt, f, indent=2)
        
    res_b_alt = run_suite("New Dev Suite (b)", new_dev_queries, framing="alternative")
    with open(out_dir / "eval_alternative_framing_new_dev.json", "w") as f:
        json.dump(res_b_alt, f, indent=2)
