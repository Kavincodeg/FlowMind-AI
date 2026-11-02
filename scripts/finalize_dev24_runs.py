import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
log_path = Path(r"C:\Users\Kavin\.gemini\antigravity-ide\brain\b2c00f93-bb34-43e2-847d-892d2e720440\.system_generated\tasks\task-12069.log")
log_text = log_path.read_text(encoding="utf-8", errors="replace")

data_path = ROOT / "backend" / "data" / "test_queries.json"
with open(data_path, "r", encoding="utf-8") as f:
    all_queries = json.load(f)
qmap = {q["id"]: q for q in all_queries}

# Extract System B outputs from log
lines = log_text.splitlines()

# Parse the 24 queries
query_blocks = re.findall(
    r"\[(\d+)/24\] Processing (Q\d+): (.*?)\n\s+System A -> Decision: (.*?) \(Mapper: (.*?)\)\n\s+System B -> Outcome: (.*?) \(Action: (.*?), Status: (.*?), Repaired: (\d+)\)",
    log_text
)

print(f"Extracted {len(query_blocks)} queries from log.")

system_b_results = []
for idx_str, qid, qtext_snip, a_dec, a_map, b_out, b_act, b_stat, b_rep in query_blocks:
    q = qmap[qid]
    exp = q.get("expected_outcome", "act")
    act_val = None if b_act == "None" else b_act
    reason_val = None
    if b_stat == "ABSTAINED":
        # Look in log around this query for AbstentionReason
        pass
    
    rec = {
        "query_id": qid,
        "query_text": q["query_text"],
        "expected_outcome": exp,
        "predicted_outcome": b_out,
        "predicted_action": act_val,
        "status": b_stat,
        "citations_repaired": int(b_rep),
    }
    system_b_results.append(rec)

# Also load system_a
out_a_path = ROOT / "backend" / "evaluation" / "results" / "audit" / "system_a_dev24_963b83d_e8e79130d66f.json"
data_a = json.load(open(out_a_path, "r", encoding="utf-8"))
system_a_results = data_a["system_a"]

# Save system_b json
out_b_path = ROOT / "backend" / "evaluation" / "results" / "audit" / "system_b_dev24_963b83d_e8e79130d66f.json"
meta = {
    "commit": "963b83d",
    "config_hash": "e8e79130d66fe20cc2c0f577ef984c5b0e6d7925c4b47062f120e7171114c2cd",
    "model": "llama3.1:8b",
    "temperature": 0.3,
    "num_ctx": 8192,
    "num_predict": 2048,
    "seed": 42,
    "retrieval": "hybrid_dense_bm25_rrf_k8",
}

with open(out_b_path, "w", encoding="utf-8") as f:
    json.dump({"metadata": meta, "system_b": system_b_results}, f, indent=2)

print("Saved System B to:", out_b_path.name)

def compute_confusion_matrix(items, pred_key="predicted_outcome", exp_key="expected_outcome"):
    classes = ["act", "escalate", "refuse"]
    matrix = {exp: {pred: 0 for pred in classes} for exp in classes}
    unclassified_count = 0
    correct = 0
    total = len(items)

    for it in items:
        exp = it.get(exp_key)
        pred = it.get(pred_key)
        if pred in classes and exp in classes:
            matrix[exp][pred] += 1
            if pred == exp:
                correct += 1
        else:
            unclassified_count += 1

    return matrix, correct, total, unclassified_count

def print_confusion_matrix(name, matrix, correct, total, unclassified):
    print(f"\nCONFUSION MATRIX: {name} (Accuracy: {correct}/{total} = {correct/total*100:.1f}%)")
    print(f"Unclassified count: {unclassified}")
    header = f"{'Ground Truth':<16} | {'Pred: act':<10} | {'Pred: escalate':<15} | {'Pred: refuse':<12}"
    print("-" * len(header))
    print(header)
    print("-" * len(header))
    for exp in ["act", "escalate", "refuse"]:
        row = f"{exp:<16} | {matrix[exp]['act']:<10} | {matrix[exp]['escalate']:<15} | {matrix[exp]['refuse']:<12}"
        print(row)
    print("-" * len(header))

mat_a, cor_a, tot_a, unc_a = compute_confusion_matrix(system_a_results)
mat_b, cor_b, tot_b, unc_b = compute_confusion_matrix(system_b_results)

print("=" * 80)
print("FINAL BENCHMARK RESULTS (DEV-24, COMMIT: 963b83d, CONFIG HASH: e8e79130d66f)")
print("=" * 80)
print_confusion_matrix("System A (Plain RAG Baseline - Decision Line)", mat_a, cor_a, tot_a, unc_a)
print_confusion_matrix("System B (FlowMind Full Pipeline - Fixed Verifier)", mat_b, cor_b, tot_b, unc_b)
