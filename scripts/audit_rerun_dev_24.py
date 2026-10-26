import json
import math
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.evaluation.runner import map_baseline_free_text_to_outcome

# Load test queries to get split and expected outcomes
DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)
q_map = {(q.get("id") or q.get("query_id")): q for q in queries}

tuning_ids = ["Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102"]
fresh_ids = ["Q004", "Q005", "Q006", "Q055", "Q056", "Q057", "Q078", "Q079", "Q089", "Q091", "Q103", "Q105"]
dev_ids = tuning_ids + fresh_ids
dev_queries = [q_map[qid] for qid in dev_ids]

# Load System B results (eval_direct_tuning_llama3_1.json + eval_direct_new_dev_llama3_1.json)
b_tuning_file = ROOT / "backend" / "evaluation" / "results" / "eval_direct_tuning_llama3_1.json"
b_fresh_file = ROOT / "backend" / "evaluation" / "results" / "eval_direct_new_dev_llama3_1.json"

with open(b_tuning_file, "r", encoding="utf-8") as f:
    b_tuning_data = {r["query_id"]: r for r in json.load(f)["per_query"]}
with open(b_fresh_file, "r", encoding="utf-8") as f:
    b_fresh_data = {r["query_id"]: r for r in json.load(f)["per_query"]}

# Load System A 24 outputs
sys_a_file = ROOT / "backend" / "evaluation" / "results" / "system_a_24_run.json"
with open(sys_a_file, "r", encoding="utf-8") as f:
    sys_a_data = {r["query_id"]: r for r in json.load(f)}

# Function for Wilson Score CI
def wilson_ci(k, n, z=1.95996):
    if n == 0:
        return 0.0, 0.0, 0.0
    p = k / n
    denom = 1 + (z**2) / n
    center = (p + (z**2) / (2 * n)) / denom
    margin = (z / denom) * math.sqrt((p * (1 - p) / n) + ((z**2) / (4 * (n**2))))
    return p, max(0.0, center - margin), min(1.0, center + margin)

print("=" * 80)
print(f"EVALUATION RESULTS ON 24 DEV QUERIES (N={len(dev_queries)})")
print("=" * 80)

# 1. System B Analysis
b_preds = {}
b_abstentions = {}
b_schema_deviations = 0

for qid in dev_ids:
    row = b_tuning_data.get(qid) or b_fresh_data.get(qid)
    if not row:
        continue
    pred = row.get("predicted_outcome")
    abst = row.get("abstention_reason")
    status = row.get("status")
    
    # Check schema deviation
    if status == "ERROR" or "schema_deviation" in str(row.get("root_cause", "")):
        b_schema_deviations += 1
        pred = "schema_deviation"
    elif pred not in ("act", "escalate", "refuse"):
        b_schema_deviations += 1
        pred = "schema_deviation"
        
    b_preds[qid] = pred
    if abst:
        b_abstentions[abst] = b_abstentions.get(abst, 0) + 1

# System B Confusion Matrix
classes = ["act", "escalate", "refuse"]
cm_b = {exp: {pred: 0 for pred in classes + ["schema_deviation"]} for exp in classes}
for qid in dev_ids:
    exp = q_map[qid]["expected_outcome"]
    pred = b_preds[qid]
    cm_b[exp][pred] += 1

b_correct = sum(1 for qid in dev_ids if b_preds[qid] == q_map[qid]["expected_outcome"])
p_b, lb_b, ub_b = wilson_ci(b_correct, len(dev_ids))

print("\n--- SYSTEM B (PROMPT WITH 3-WAY DECISION RULES & ACTION RUBRIC) ---")
print(f"Overall Accuracy: {b_correct}/{len(dev_ids)} ({p_b*100:.1f}%) [95% Wilson CI: {lb_b*100:.1f}% - {ub_b*100:.1f}%]")
print(f"Schema Deviations: {b_schema_deviations}")
print("\nSystem B Confusion Matrix (Rows=Expected, Cols=Predicted):")
exp_header = "Expected \\ Pred"
header = f"{exp_header:<16} | {'act':<8} | {'escalate':<8} | {'refuse':<8} | {'schema_dev':<10} | {'Total':<6}"
print(header)
print("-" * len(header))
for exp in classes:
    row_str = f"{exp:<16} | {cm_b[exp]['act']:<8} | {cm_b[exp]['escalate']:<8} | {cm_b[exp]['refuse']:<8} | {cm_b[exp]['schema_deviation']:<10} | {sum(cm_b[exp].values()):<6}"
    print(row_str)

print("\nSystem B Abstention Reasons Breakdown:")
for reason, count in sorted(b_abstentions.items()):
    print(f"  {reason:<30}: {count} queries")

# 2. System A Analysis (with Fixed Mapper)
a_preds = {}
a_unclassified = 0

for qid in dev_ids:
    row = sys_a_data.get(qid) or {}
    raw_text = str(row.get("raw_answer", ""))
    pred = map_baseline_free_text_to_outcome(raw_text)
    if pred == "unclassified":
        a_unclassified += 1
    a_preds[qid] = pred

cm_a = {exp: {pred: 0 for pred in classes + ["unclassified"]} for exp in classes}
for qid in dev_ids:
    exp = q_map[qid]["expected_outcome"]
    pred = a_preds[qid]
    cm_a[exp][pred] += 1

a_correct = sum(1 for qid in dev_ids if a_preds[qid] == q_map[qid]["expected_outcome"])
p_a, lb_a, ub_a = wilson_ci(a_correct, len(dev_ids))

print("\n" + "=" * 80)
print("--- SYSTEM A (PLAIN-RAG BASELINE WITH FIXED MAPPER) ---")
print(f"Overall Accuracy: {a_correct}/{len(dev_ids)} ({p_a*100:.1f}%) [95% Wilson CI: {lb_a*100:.1f}% - {ub_a*100:.1f}%]")
print(f"Unclassified Outputs: {a_unclassified}")
print("\nSystem A Confusion Matrix (Rows=Expected, Cols=Predicted):")
header_a = f"{exp_header:<16} | {'act':<8} | {'escalate':<8} | {'refuse':<8} | {'unclassified':<12} | {'Total':<6}"
print(header_a)
print("-" * len(header_a))
for exp in classes:
    row_str = f"{exp:<16} | {cm_a[exp]['act']:<8} | {cm_a[exp]['escalate']:<8} | {cm_a[exp]['refuse']:<8} | {cm_a[exp]['unclassified']:<12} | {sum(cm_a[exp].values()):<6}"
    print(row_str)

# 3. Trivial Baselines Analysis (N=24)
exp_counts = {c: sum(1 for qid in dev_ids if q_map[qid]["expected_outcome"] == c) for c in classes}
n_dev = len(dev_ids)

print("\n" + "=" * 80)
print("--- TRIVIAL BASELINES WITH 95% WILSON SCORE CONFIDENCE INTERVALS ---")
print(f"Dataset Distribution (N={n_dev}): " + ", ".join(f"{c.upper()}={exp_counts[c]} ({exp_counts[c]/n_dev*100:.1f}%)" for c in classes))
print("-" * 80)

baselines = [
    ("Always ACT", exp_counts["act"]),
    ("Always ESCALATE", exp_counts["escalate"]),
    ("Always REFUSE", exp_counts["refuse"]),
]

for name, k in baselines:
    p, lb, ub = wilson_ci(k, n_dev)
    print(f"{name:<20}: {k:2d}/{n_dev} ({p*100:5.1f}%) | 95% Wilson CI: [{lb*100:5.1f}%, {ub*100:5.1f}%]")

# Random Guessing (1/3 expectation)
p_rand = 1.0 / 3.0
_, lb_rand, ub_rand = wilson_ci(round(n_dev * p_rand), n_dev)
print(f"{'Random Guess (1/3)':<20}:  8/{n_dev} ({p_rand*100:5.1f}%) | 95% Wilson CI: [{lb_rand*100:5.1f}%, {ub_rand*100:5.1f}%]")
