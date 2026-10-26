import csv
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
audit_dir = ROOT / "backend" / "evaluation" / "results" / "audit"
audit_dir.mkdir(parents=True, exist_ok=True)

# Load System B files
tuning_path = ROOT / "backend" / "evaluation" / "results" / "eval_direct_tuning_llama3_1.json"
new_dev_path = ROOT / "backend" / "evaluation" / "results" / "eval_direct_new_dev_llama3_1.json"

with open(tuning_path, "r", encoding="utf-8") as f:
    tuning_data = json.load(f)["per_query"]

with open(new_dev_path, "r", encoding="utf-8") as f:
    new_dev_data = json.load(f)["per_query"]

b_all_24 = tuning_data + new_dev_data

# Also check retrieval for top-8 chunk IDs for each query
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.retrieval.models import RetrievalQuery

csv_rows = []
for q in b_all_24:
    qid = q["query_id"]
    q_text = q["query_text"]
    exp_out = q["expected_outcome"]
    exp_act = q.get("expected_action")
    pred_out = q.get("predicted_outcome")
    pred_act = q.get("predicted_action")
    abst_reason = q.get("abstention_reason")
    conf_score = q.get("confidence_score", 0.0)
    cited = q.get("cited_chunks", [])
    correct = (pred_out == exp_out)
    
    # Retrieve top-8 chunks using standard hybrid retriever
    try:
        t_res = hybrid_retrieve(RetrievalQuery(query_text=q_text, top_k=5, source_type="ticket"))
        p_res = hybrid_retrieve(RetrievalQuery(query_text=q_text, top_k=4, source_type="policy"))
        retrieved_chunks = [f"{c.source_id}#chunk_{c.chunk_index}" for c in (t_res.chunks + p_res.chunks)[:8]]
    except Exception as e:
        retrieved_chunks = ["retrieval_error"]
        
    csv_rows.append({
        "query_id": qid,
        "type": q["benchmark_type"],
        "expected_outcome": exp_out,
        "expected_action_type": exp_act or "None",
        "predicted_outcome": pred_out,
        "predicted_action": pred_act or "None",
        "abstention_reason": abst_reason or "None",
        "confidence_score": conf_score,
        "retrieved_chunk_ids_top8": "; ".join(retrieved_chunks),
        "cited_chunk_ids": "; ".join(cited),
        "correct": correct,
    })

csv_file = audit_dir / "per_query_b_new_prompt_24.csv"
fieldnames = [
    "query_id", "type", "expected_outcome", "expected_action_type",
    "predicted_outcome", "predicted_action", "abstention_reason",
    "confidence_score", "retrieved_chunk_ids_top8", "cited_chunk_ids", "correct"
]
with open(csv_file, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(csv_rows)

print(f"Per-Query Table saved to: {csv_file}")
print("="*100)
for r in csv_rows:
    print(f"{r['query_id']} ({r['type']:<18}) | Exp: {r['expected_outcome']:<8} | Pred: {r['predicted_outcome']:<8} ({r['abstention_reason'] or r['predicted_action']:<25}) | Correct: {str(r['correct']):<5} | Cited: {r['cited_chunk_ids']}")

# Confusion Matrices
def compute_cm(predictions, expectations):
    classes = ["act", "escalate", "refuse"]
    cm = {exp: {pred: 0 for pred in classes} for exp in classes}
    for p, e in zip(predictions, expectations):
        if e in cm and p in cm[e]:
            cm[e][p] += 1
    return cm

exp_24 = [r["expected_outcome"] for r in csv_rows]
pred_b_24 = [r["predicted_outcome"] for r in csv_rows]

cm_b = compute_cm(pred_b_24, exp_24)
cm_always_refuse = compute_cm(["refuse"]*24, exp_24)
cm_always_escalate = compute_cm(["escalate"]*24, exp_24)
cm_always_act = compute_cm(["act"]*24, exp_24)

# Load System A 20 rows if available
run_a_path = ROOT / "backend" / "evaluation" / "results" / "system_a_validation_run.json"
cm_a = None
if run_a_path.exists():
    with open(run_a_path, "r", encoding="utf-8") as f:
        run_a = json.load(f)
    exp_a = [r["expected_outcome"] for r in run_a]
    pred_a = [r["mapper_decision"] for r in run_a]
    cm_a = compute_cm(pred_a, exp_a)

print("\n" + "="*80)
print("CONFUSION MATRICES (Rows = Expected, Columns = Predicted: [act, escalate, refuse])")
print("="*80)

def print_cm(title, cm):
    print(f"\n--- {title} ---")
    print(f"{'Expected':<12} | {'Pred: act':<10} | {'Pred: escalate':<15} | {'Pred: refuse':<12}")
    print("-" * 55)
    for exp in ["act", "escalate", "refuse"]:
        print(f"{exp:<12} | {cm[exp]['act']:<10} | {cm[exp]['escalate']:<15} | {cm[exp]['refuse']:<12}")

print_cm("System B (New Prompt, 24 queries)", cm_b)
if cm_a:
    print_cm("System A (Mapped Free Text, 20 queries)", cm_a)
print_cm("Baseline: Always-Refuse (24 queries)", cm_always_refuse)
print_cm("Baseline: Always-Escalate (24 queries)", cm_always_escalate)
print_cm("Baseline: Always-Act (24 queries)", cm_always_act)

# Export confusion matrices CSV
cm_csv = audit_dir / "confusion_matrices.csv"
cm_rows = []
all_cms = [
    ("System B (New Prompt, 24q)", cm_b),
    ("Always-Refuse (24q)", cm_always_refuse),
    ("Always-Escalate (24q)", cm_always_escalate),
    ("Always-Act (24q)", cm_always_act),
]
if cm_a:
    all_cms.insert(1, ("System A (Mapped Free Text, 20q)", cm_a))

for sys_name, cm in all_cms:
    for exp in ["act", "escalate", "refuse"]:
        cm_rows.append({
            "system": sys_name,
            "expected_outcome": exp,
            "pred_act": cm[exp]["act"],
            "pred_escalate": cm[exp]["escalate"],
            "pred_refuse": cm[exp]["refuse"],
            "total_expected": cm[exp]["act"] + cm[exp]["escalate"] + cm[exp]["refuse"]
        })

with open(cm_csv, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=["system", "expected_outcome", "pred_act", "pred_escalate", "pred_refuse", "total_expected"])
    writer.writeheader()
    writer.writerows(cm_rows)
print(f"\nConfusion matrices saved to: {cm_csv}")
