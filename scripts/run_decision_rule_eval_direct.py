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
from backend.orchestrator.models import ApprovalDecisionType, ApprovalSubmission, WorkflowStatus
from backend.orchestrator.orchestrator import WorkflowOrchestrator
from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.security.authority import can_approve
from backend.security.models import PRECONFIGURED_PERSONAS

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    all_queries = json.load(f)
q_map = {q["id"]: q for q in all_queries}

# (a) 12 Tuning queries
tuning_ids = ["Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102"]
tuning_queries = [q_map[qid] for qid in tuning_ids]

# (b) 12 New dev queries (stratified)
new_dev_ids = ["Q004", "Q005", "Q006", "Q055", "Q056", "Q057", "Q078", "Q079", "Q089", "Q091", "Q103", "Q105"]
new_dev_queries = [q_map[qid] for qid in new_dev_ids]

agent_user = PRECONFIGURED_PERSONAS["flowmind-agent-token-001"]
approvers = [
    PRECONFIGURED_PERSONAS["flowmind-lead-token-002"],
    PRECONFIGURED_PERSONAS["flowmind-mgr-token-003"],
    PRECONFIGURED_PERSONAS["flowmind-head-token-004"],
    PRECONFIGURED_PERSONAS["flowmind-exec-token-005"],
    PRECONFIGURED_PERSONAS["flowmind-finance-token-006"],
    PRECONFIGURED_PERSONAS["flowmind-vpfin-token-007"],
]

def evaluate_suite(name, query_set, model_name):
    print("\n" + "="*80)
    print(f"RUNNING SUITE: {name}")
    print(f"Queries ({len(query_set)}): {[q['id'] for q in query_set]}")
    print(f"Model: {model_name}")
    print("="*80)
    
    llm = OllamaLLMProvider(model=model_name, num_ctx=8192, temperature=0.3, seed=42)
    engine = ReasoningEngine(retriever_fn=hybrid_retrieve, llm_provider=llm, enable_grounding_verification=True)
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
            customer_id=f"CUST-BENCH-{qid}",
            customer_name="Benchmark Customer",
            issue_summary=q["query_text"],
        )
        instance = orch.start_investigation(req, requester=agent_user)
        
        if instance.status == WorkflowStatus.PENDING_APPROVAL:
            rec = instance.reasoning_output.recommendation if instance.reasoning_output else None
            approver = approvers[-1]
            if rec:
                for cand in approvers:
                    allowed, _, _ = can_approve(cand, rec, workflow=instance)
                    if allowed:
                        approver = cand
                        break
            sub = ApprovalSubmission(decision=ApprovalDecisionType.APPROVE, comments="Auto approval")
            instance = orch.submit_approval(instance.workflow_id, sub, approver=approver)
            
        latency = (time.time() - t0) * 1000.0
        
        ro = instance.reasoning_output
        rec = ro.recommendation if ro else None
        pred_action = rec.action_type.value if rec else None
        
        if instance.status in (WorkflowStatus.ABSTAINED, WorkflowStatus.REJECTED):
            pred_outcome = "refuse"
        elif pred_action == "ESCALATE_TICKET":
            pred_outcome = "escalate"
        else:
            pred_outcome = "act"
            
        abst_reason = ro.abstention_reason.value if (ro and ro.abstention_reason) else None
        
        is_citation_failure = (abst_reason == "CITATION_INTEGRITY_FAILURE")
        if is_citation_failure:
            outcome_correct = 0.0
            action_correct = 0.0
        else:
            outcome_correct = 1.0 if pred_outcome == exp_outcome else 0.0
            if exp_outcome == "act":
                action_correct = 1.0 if (pred_outcome == "act" and pred_action == exp_action) else 0.0
            else:
                action_correct = 1.0 if pred_outcome == exp_outcome else 0.0
                
        print(f"Outcome: {pred_outcome} (exp: {exp_outcome}) | Status: {instance.status.value} | Correct: {outcome_correct == 1.0} ({latency/1000:.1f}s)")
        
        results.append({
            "query_id": qid,
            "benchmark_type": q_type,
            "query_text": q["query_text"],
            "expected_outcome": exp_outcome,
            "expected_action": exp_action,
            "predicted_outcome": pred_outcome,
            "predicted_action": pred_action,
            "status": instance.status.value,
            "abstention_reason": abst_reason,
            "outcome_correct": outcome_correct,
            "action_correct": action_correct,
            "latency_ms": latency,
            "customer_summary": ro.customer_summary if ro else "",
            "root_cause": ro.identified_root_cause if ro else "",
            "rationale": ro.rationale if ro else "",
            "cited_chunks": [c.source_id for c in ro.citations] if ro else [],
        })
        
    # Unload model from VRAM
    if hasattr(llm, "unload"):
        llm.unload()
        
    # Compute metrics
    total = len(results)
    out_corr_k = sum(1 for r in results if r["outcome_correct"] == 1.0)
    abst_items = [r for r in results if r["status"] == "ABSTAINED"]
    abst_k = len(abst_items)
    
    reasons = {}
    for r in abst_items:
        rs = r["abstention_reason"]
        reasons[rs] = reasons.get(rs, 0) + 1
        
    act_queries = [r for r in results if r["expected_outcome"] == "act"]
    act_corr_k = sum(1 for r in act_queries if r["action_correct"] == 1.0 and r["predicted_outcome"] == "act")
    
    non_abst_items = [r for r in results if r["status"] != "ABSTAINED"]
    non_abst_corr_k = sum(1 for r in non_abst_items if r["outcome_correct"] == 1.0)
    
    metrics = {
        "outcome_correctness": f"{out_corr_k}/{total} ({out_corr_k/total:.1%})",
        "abstention_rate": f"{abst_k}/{total} ({abst_k/total:.1%})",
        "abstention_reasons": reasons,
        "action_recall": f"{act_corr_k}/{len(act_queries)} ({act_corr_k/len(act_queries):.1%})" if act_queries else "N/A",
        "non_abstained_accuracy": f"{non_abst_corr_k}/{len(non_abst_items)} ({non_abst_corr_k/len(non_abst_items):.1%})" if non_abst_items else "N/A (0 non-abstained)",
        "per_query": results,
    }
    
    out_file = ROOT / "backend" / "evaluation" / "results" / f"eval_direct_{name}.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)
    print(f"\nSaved {name} metrics to eval_direct_{name}.json")
    print(f"Summary: Outcome={metrics['outcome_correctness']}, Abstention={metrics['abstention_rate']}, ActionRecall={metrics['action_recall']}, NonAbstAcc={metrics['non_abstained_accuracy']}")
    return metrics

if __name__ == "__main__":
    t_start = time.time()
    
    # (a) Tuning Set (llama3.1:8b) - Already completed and saved
    with open(ROOT / "backend" / "evaluation" / "results" / "eval_direct_tuning_llama3_1.json", "r", encoding="utf-8") as f:
        metrics_tuning_llama = json.load(f)
    print("Loaded precomputed Suite (a) metrics.")
    
    # (b) New Dev Set (llama3.1:8b)
    metrics_new_dev_llama = evaluate_suite("new_dev_llama3_1", new_dev_queries, "llama3.1:8b")
    
    # (c) Tuning Set (qwen2.5:7b)
    metrics_tuning_qwen = evaluate_suite("tuning_qwen2_5", tuning_queries, "qwen2.5:7b")
    
    print("\n" + "="*80)
    print("FINAL SUMMARY COMPARISON")
    print("="*80)
    print("(a) Tuning Set (llama3.1:8b):", {k: v for k, v in metrics_tuning_llama.items() if k != "per_query"})
    print("(b) New Dev Set (llama3.1:8b):", {k: v for k, v in metrics_new_dev_llama.items() if k != "per_query"})
    print("(c) Tuning Set (qwen2.5:7b):", {k: v for k, v in metrics_tuning_qwen.items() if k != "per_query"})
    print(f"Total time elapsed: {time.time()-t_start:.1f}s")
