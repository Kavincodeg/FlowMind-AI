"""
Run decision rule experiments:
(a) 12 tuning queries (llama3.1:8b gen, qwen2.5:7b judge)
(b) 12 new dev queries (llama3.1:8b gen, qwen2.5:7b judge)
(c) 12 tuning queries (qwen2.5:7b gen, llama3.1:8b judge)

Saves results to separate json files and prints comparative metrics.
"""
import copy
import json
import os
import sys
import time
from pathlib import Path

os.environ["DEMO_MODE"] = "false"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.evaluation.runner import ComparativeEvaluator
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.retrieval.hybrid_retriever import hybrid_retrieve

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    all_queries = json.load(f)
q_map = {q["id"]: q for q in all_queries}

# 12 Tuning queries
tuning_ids = ["Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102"]
tuning_queries = [q_map[qid] for qid in tuning_ids]

# 12 New dev queries (stratified)
new_dev_ids = ["Q004", "Q005", "Q006", "Q055", "Q056", "Q057", "Q078", "Q079", "Q089", "Q091", "Q103", "Q105"]
new_dev_queries = [q_map[qid] for qid in new_dev_ids]

def run_suite(name, query_set, gen_model, judge_model):
    print("\n" + "="*80)
    print(f"RUNNING SUITE: {name}")
    print(f"Queries ({len(query_set)}): {[q['id'] for q in query_set]}")
    print(f"Generator: {gen_model} | Judge: {judge_model}")
    print("="*80)
    
    llm = OllamaLLMProvider(model=gen_model, num_ctx=8192, temperature=0.3, seed=42)
    judge = OllamaLLMProvider(model=judge_model, num_ctx=8192, temperature=0.0, seed=42)
    
    evaluator = ComparativeEvaluator(
        llm_provider=llm,
        temperature=0.3,
        runs=1,
        split="dev",
        is_pilot=False,  # We explicitly assign queries
        retriever_fn=hybrid_retrieve,
    )
    evaluator.judge_provider = judge
    evaluator.queries = query_set
    
    results = evaluator.run_evaluation()
    
    out_path = ROOT / "backend" / "evaluation" / "results" / f"eval_experiment_{name}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Saved {name} results to {out_path}")
    return results

def compute_metrics(results, sys_name="System_B"):
    pqr = results.get("per_query_results", [])
    total = len(pqr)
    out_corr_k = sum(1 for item in pqr if item.get("systems", {}).get(sys_name, {}).get("outcome_correct") == 1.0)
    
    abst_items = [item for item in pqr if item.get("systems", {}).get(sys_name, {}).get("status") == "ABSTAINED"]
    abst_k = len(abst_items)
    
    reasons = {}
    for item in abst_items:
        r = item.get("systems", {}).get(sys_name, {}).get("abstention_reason")
        reasons[r] = reasons.get(r, 0) + 1
        
    act_queries = [item for item in pqr if item.get("expected_outcome") == "act"]
    act_corr_k = sum(
        1 for item in act_queries
        if item.get("systems", {}).get(sys_name, {}).get("action_correct") == 1.0
        and item.get("systems", {}).get(sys_name, {}).get("predicted_outcome") == "act"
    )
    
    non_abst_items = [item for item in pqr if item.get("systems", {}).get(sys_name, {}).get("status") != "ABSTAINED"]
    non_abst_corr_k = sum(1 for item in non_abst_items if item.get("systems", {}).get(sys_name, {}).get("outcome_correct") == 1.0)
    
    return {
        "outcome_correctness": f"{out_corr_k}/{total} ({out_corr_k/total:.1%})",
        "abstention_rate": f"{abst_k}/{total} ({abst_k/total:.1%})",
        "abstention_reasons": reasons,
        "action_recall": f"{act_corr_k}/{len(act_queries)} ({act_corr_k/len(act_queries):.1%})" if act_queries else "N/A",
        "non_abstained_accuracy": f"{non_abst_corr_k}/{len(non_abst_items)} ({non_abst_corr_k/len(non_abst_items):.1%})" if non_abst_items else "N/A (0 non-abstained)",
    }

if __name__ == "__main__":
    t0 = time.time()
    # (a) 12 tuning queries (llama3.1:8b gen, qwen2.5:7b judge)
    res_a = run_suite("tuning_llama3_1", tuning_queries, "llama3.1:8b", "qwen2.5:7b")
    metrics_a = compute_metrics(res_a)
    
    # (b) 12 new dev queries (llama3.1:8b gen, qwen2.5:7b judge)
    res_b = run_suite("new_dev_llama3_1", new_dev_queries, "llama3.1:8b", "qwen2.5:7b")
    metrics_b = compute_metrics(res_b)
    
    # (c) 12 tuning queries with qwen2.5:7b as generator, llama3.1:8b as judge
    res_c = run_suite("tuning_qwen2_5", tuning_queries, "qwen2.5:7b", "llama3.1:8b")
    metrics_c = compute_metrics(res_c)
    
    print("\n" + "="*80)
    print("DECISION RULE EXPERIMENTAL SUMMARY (SYSTEM B)")
    print("="*80)
    print("1. Tuning Set (12 queries, llama3.1:8b):", json.dumps(metrics_a, indent=2))
    print("\n2. New Dev Set (12 queries, llama3.1:8b):", json.dumps(metrics_b, indent=2))
    print("\n3. Tuning Set (12 queries, qwen2.5:7b):", json.dumps(metrics_c, indent=2))
    print(f"\nTotal time: {time.time()-t0:.1f}s")
