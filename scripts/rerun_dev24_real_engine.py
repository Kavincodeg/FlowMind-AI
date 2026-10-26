import json
import math
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.models import ComplaintInvestigationRequest, ActionType
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.baseline.service import PlainRAGBaseline
from backend.baseline.models import BaselineQuery
from backend.evaluation.runner import map_baseline_free_text_to_outcome

COMMIT_HASH = "25211fc"

# Wilson CI helper
def wilson_ci(k, n, z=1.95996):
    if n == 0:
        return 0.0, 0.0, 0.0
    p = k / n
    denom = 1 + (z**2) / n
    center = (p + (z**2) / (2 * n)) / denom
    margin = (z / denom) * math.sqrt((p * (1 - p) / n) + ((z**2) / (4 * (n**2))))
    return p, max(0.0, center - margin), min(1.0, center + margin)

# Load queries
data_file = ROOT / "backend" / "data" / "test_queries.json"
with open(data_file, "r", encoding="utf-8") as f:
    all_queries = json.load(f)
qmap = {q["id"]: q for q in all_queries}

tuning_ids = ["Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102"]
fresh_ids = ["Q004", "Q005", "Q006", "Q055", "Q056", "Q057", "Q078", "Q079", "Q089", "Q091", "Q103", "Q105"]
dev_ids = tuning_ids + fresh_ids
dev_queries = [qmap[qid] for qid in dev_ids]

print("=" * 80)
print(f"REAL ENGINE PATH RE-RUN ON 24 DEV QUERIES (COMMIT: {COMMIT_HASH})")
print("=" * 80)

llm = OllamaLLMProvider(model="llama3.1:8b", temperature=0.0, num_predict=600)
engine = ReasoningEngine(retriever_fn=hybrid_retrieve, llm_provider=llm, enable_grounding_verification=True)
baseline = PlainRAGBaseline(retriever_fn=hybrid_retrieve, llm_provider=llm)

b_results = []
a_results = []

t_start = time.time()
print(f"Executing System B and System A across {len(dev_queries)} dev queries...")

for idx, q in enumerate(dev_queries, 1):
    qid = q["id"]
    qtext = q["query_text"]
    exp_out = q["expected_outcome"]
    exp_act = q.get("expected_action_type")
    
    # Run System B
    t0_b = time.time()
    req = ComplaintInvestigationRequest(issue_summary=qtext)
    ro = engine.investigate(req)
    lat_b = time.time() - t0_b
    
    # Determine System B predicted outcome
    b_pred_action = ro.recommendation.action_type.value if ro.recommendation else None
    if ro.status == "ABSTAINED":
        b_pred_outcome = "refuse"
    elif ro.status == "ERROR" or "schema_deviation" in str(ro.identified_root_cause):
        b_pred_outcome = "schema_deviation"
    elif ro.recommendation is not None:
        if ro.recommendation.action_type == ActionType.ESCALATE_TICKET:
            b_pred_outcome = "escalate"
        else:
            b_pred_outcome = "act"
    else:
        b_pred_outcome = "schema_deviation"
        
    b_entry = {
        "query_id": qid,
        "query_text": qtext,
        "benchmark_type": q.get("benchmark_type"),
        "expected_outcome": exp_out,
        "expected_action_type": exp_act,
        "status": ro.status,
        "abstention_reason": ro.abstention_reason.value if ro.abstention_reason else None,
        "predicted_action": b_pred_action,
        "predicted_outcome": b_pred_outcome,
        "confidence_score": ro.confidence_score,
        "requires_human_approval": ro.requires_human_approval,
        "citations": [c.model_dump() for c in ro.citations],
        "latency_sec": round(lat_b, 2),
        "raw_llm_response": ro.raw_llm_response,
        "customer_summary": ro.customer_summary,
        "identified_root_cause": ro.identified_root_cause,
        "rationale": ro.rationale,
    }
    b_results.append(b_entry)
    
    # Run System A
    t0_a = time.time()
    b_query = BaselineQuery(query_text=qtext, top_k=8, score_threshold=0.25)
    ans = baseline.answer(b_query)
    lat_a = time.time() - t0_a
    a_pred_outcome = map_baseline_free_text_to_outcome(ans.answer)
    
    a_entry = {
        "query_id": qid,
        "query_text": qtext,
        "benchmark_type": q.get("benchmark_type"),
        "expected_outcome": exp_out,
        "expected_action_type": exp_act,
        "raw_answer": ans.answer,
        "predicted_outcome": a_pred_outcome,
        "citations_count": len(ans.citations),
        "latency_sec": round(lat_a, 2),
    }
    a_results.append(a_entry)
    
    print(f"[{idx:02d}/{len(dev_queries)}] {qid}: B(outcome={b_pred_outcome}, action={b_pred_action}) | A(outcome={a_pred_outcome})", flush=True)

total_duration = time.time() - t_start
print(f"\nAll 24 queries executed in {total_duration:.1f}s.", flush=True)

# Save raw output
out_dir = ROOT / "backend" / "evaluation" / "results" / "audit"
out_dir.mkdir(parents=True, exist_ok=True)
out_file = out_dir / f"dev24_real_run_{COMMIT_HASH}.json"
payload = {
    "commit_hash": COMMIT_HASH,
    "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "query_count": len(dev_queries),
    "model": "llama3.1:8b",
    "system_b": b_results,
    "system_a": a_results,
}
with open(out_file, "w", encoding="utf-8") as f:
    json.dump(payload, f, indent=2)
print(f"Saved raw execution results to {out_file}")

# Compute Statistics
classes = ["act", "escalate", "refuse"]

# System B Stats
cm_b = {exp: {pred: 0 for pred in classes + ["schema_deviation"]} for exp in classes}
b_correct = 0
b_schema_deviations = 0
b_abstentions = {}

for r in b_results:
    exp = r["expected_outcome"]
    pred = r["predicted_outcome"]
    if pred == "schema_deviation":
        b_schema_deviations += 1
    cm_b[exp][pred] += 1
    if pred == exp:
        b_correct += 1
    if r["abstention_reason"]:
        b_abstentions[r["abstention_reason"]] = b_abstentions.get(r["abstention_reason"], 0) + 1

p_b, lb_b, ub_b = wilson_ci(b_correct, len(dev_queries))

# System A Stats
cm_a = {exp: {pred: 0 for pred in classes + ["unclassified"]} for exp in classes}
a_correct = 0
a_unclassified = 0

for r in a_results:
    exp = r["expected_outcome"]
    pred = r["predicted_outcome"]
    if pred == "unclassified":
        a_unclassified += 1
    cm_a[exp][pred] += 1
    if pred == exp:
        a_correct += 1

p_a, lb_a, ub_a = wilson_ci(a_correct, len(dev_queries))

# Q005 details
q005_b = next(r for r in b_results if r["query_id"] == "Q005")
q005_a = next(r for r in a_results if r["query_id"] == "Q005")

print("\n" + "=" * 80)
print("Q005 PREDICTED ACTION IN REAL ENGINE PATH:")
print("=" * 80)
print(f"Query ID: {q005_b['query_id']}")
print(f"Query Text: {q005_b['query_text']}")
print(f"Expected Outcome: {q005_b['expected_outcome']} | Expected Action: {q005_b['expected_action_type']}")
print(f"System B Status: {q005_b['status']}")
print(f"System B Predicted Action: {q005_b['predicted_action']}")
print(f"System B Predicted Outcome: {q005_b['predicted_outcome']}")
print(f"System B Requires Approval: {q005_b['requires_human_approval']}")
print(f"System B Confidence: {q005_b['confidence_score']}")
print(f"System B Citations: {q005_b['citations']}")
print(f"System B Rationale: {q005_b['rationale']}")
print(f"System A Predicted Outcome: {q005_a['predicted_outcome']}")
print(f"System A Raw Answer: {q005_a['raw_answer']}")

print("\n" + "=" * 80)
print("SYSTEM B EVALUATION SUMMARY (REAL ENGINE PATH)")
print("=" * 80)
print(f"Overall Accuracy: {b_correct}/{len(dev_queries)} ({p_b*100:.1f}%) [95% Wilson CI: {lb_b*100:.1f}% - {ub_b*100:.1f}%]")
print(f"Schema Deviations: {b_schema_deviations}")
print(f"Abstention Reasons Breakdown: {b_abstentions}")

print("\nSystem B Confusion Matrix (Rows=Expected, Cols=Predicted):")
exp_header = "Expected \\ Pred"
header_b = f"{exp_header:<16} | {'act':<8} | {'escalate':<8} | {'refuse':<8} | {'schema_dev':<10} | {'Total':<6}"
print(header_b)
print("-" * len(header_b))
for exp in classes:
    row_str = f"{exp:<16} | {cm_b[exp]['act']:<8} | {cm_b[exp]['escalate']:<8} | {cm_b[exp]['refuse']:<8} | {cm_b[exp]['schema_deviation']:<10} | {sum(cm_b[exp].values()):<6}"
    print(row_str)

print("\n" + "=" * 80)
print("SYSTEM A (PLAIN RAG BASELINE) EVALUATION SUMMARY")
print("=" * 80)
print(f"Overall Accuracy: {a_correct}/{len(dev_queries)} ({p_a*100:.1f}%) [95% Wilson CI: {lb_a*100:.1f}% - {ub_a*100:.1f}%]")
print(f"Unclassified Count: {a_unclassified}")

print("\nSystem A Confusion Matrix (Rows=Expected, Cols=Predicted):")
header_a = f"{exp_header:<16} | {'act':<8} | {'escalate':<8} | {'refuse':<8} | {'unclassified':<12} | {'Total':<6}"
print(header_a)
print("-" * len(header_a))
for exp in classes:
    row_str = f"{exp:<16} | {cm_a[exp]['act']:<8} | {cm_a[exp]['escalate']:<8} | {cm_a[exp]['refuse']:<8} | {cm_a[exp]['unclassified']:<12} | {sum(cm_a[exp].values()):<6}"
    print(row_str)
