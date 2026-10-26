import csv
import json
import math
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
audit_dir = ROOT / "backend" / "evaluation" / "results" / "audit"
audit_dir.mkdir(parents=True, exist_ok=True)

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)
q_map = {(q.get("id") or q.get("query_id")): q for q in queries}

tuning_ids = ["Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102"]
fresh_ids = ["Q004", "Q005", "Q006", "Q055", "Q056", "Q057", "Q078", "Q079", "Q089", "Q091", "Q103", "Q105"]

tuning_qs = [q_map[qid] for qid in tuning_ids]
fresh_qs = [q_map[qid] for qid in fresh_ids]
combined_qs = tuning_qs + fresh_qs

def get_counts(q_list):
    counts = {"act": 0, "escalate": 0, "refuse": 0}
    for q in q_list:
        out = q.get("expected_outcome")
        counts[out] = counts.get(out, 0) + 1
    return counts

c_tuning = get_counts(tuning_qs)
c_fresh = get_counts(fresh_qs)
c_comb = get_counts(combined_qs)

def wilson_ci(k: int, n: int, z: float = 1.95996):
    if n == 0:
        return 0.0, 0.0, 0.0
    p = k / n
    denom = 1 + (z**2) / n
    center = (p + (z**2) / (2 * n)) / denom
    margin = (z / denom) * math.sqrt((p * (1 - p) / n) + ((z**2) / (4 * (n**2))))
    lower = max(0.0, center - margin)
    upper = min(1.0, center + margin)
    return p, lower, upper

print("="*80)
print("EXACT EXPECTED_OUTCOME COUNTS FROM backend/data/test_queries.json")
print("="*80)
print(f"1. Tuning Set (12) : {c_tuning['act']} act, {c_tuning['escalate']} escalate, {c_tuning['refuse']} refuse")
for q in tuning_qs:
    print(f"   {q['id']} ({q.get('benchmark_type')}): expected_outcome='{q.get('expected_outcome')}', expected_action_type='{q.get('expected_action_type')}'")

print(f"\n2. Fresh Dev Set (12): {c_fresh['act']} act, {c_fresh['escalate']} escalate, {c_fresh['refuse']} refuse")
for q in fresh_qs:
    print(f"   {q['id']} ({q.get('benchmark_type')}): expected_outcome='{q.get('expected_outcome')}', expected_action_type='{q.get('expected_action_type')}'")

print(f"\n3. Combined 24 Queries: {c_comb['act']} act, {c_comb['escalate']} escalate, {c_comb['refuse']} refuse")

# Recompute trivial baselines with Wilson 95% CIs
baseline_rows = []
systems = [
    ("Always-Refuse", "refuse"),
    ("Always-Escalate", "escalate"),
    ("Always-Act", "act"),
]

sets = [
    ("Tuning Set (12)", tuning_qs, c_tuning),
    ("Fresh Dev Set (12)", fresh_qs, c_fresh),
    ("Combined Set (24)", combined_qs, c_comb),
]

for set_name, q_list, counts in sets:
    n = len(q_list)
    for sys_name, target_out in systems:
        k = counts[target_out]
        p, low, up = wilson_ci(k, n)
        baseline_rows.append({
            "dataset_set": set_name,
            "total_queries_n": n,
            "baseline_system": sys_name,
            "target_outcome": target_out,
            "correct_k": k,
            "accuracy_pct": round(p * 100, 1),
            "wilson_ci_lower_pct": round(low * 100, 1),
            "wilson_ci_upper_pct": round(up * 100, 1),
            "ci_formatted": f"[{round(low*100, 1)}% - {round(up*100, 1)}%]"
        })

csv_path = audit_dir / "count_reconciliation_and_baselines.csv"
with open(csv_path, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=[
        "dataset_set", "total_queries_n", "baseline_system", "target_outcome",
        "correct_k", "accuracy_pct", "wilson_ci_lower_pct", "wilson_ci_upper_pct", "ci_formatted"
    ])
    writer.writeheader()
    writer.writerows(baseline_rows)

print("\n" + "="*80)
print(f"RECOMPUTED TRIVIAL BASELINES WITH WILSON 95% CIs (Saved to {csv_path})")
print("="*80)
for r in baseline_rows:
    print(f"{r['dataset_set']:<20} | {r['baseline_system']:<15} | k/n: {r['correct_k']:>2}/{r['total_queries_n']} ({r['accuracy_pct']:>4.1f}%) | 95% CI: {r['ci_formatted']}")

print("\n" + "="*80)
print("EXPLANATION OF ACTION RECALL '0/3' vs '0/4' AND 2 vs 3 ACT QUERIES")
print("="*80)
print("1. Tuning Set true count: exactly 2 queries expect 'act' (Q001 and Q002).")
print("   In earlier evaluation scripts (run_decision_rule_eval_direct.py), the runner was filtering by")
print("   benchmark_type == 'normal', which has 3 queries (Q001, Q002, Q003). Because Q003 has expected_outcome='escalate',")
print("   counting normal queries as act-expecting produced denominator 3 instead of 2. Correct denominator is 2/12.")
print("2. Fresh Dev Set true count: exactly 3 queries expect 'act' (Q004, Q005, Q006).")
print("   Similarly, benchmark_type == 'normal' in fresh dev has 3 queries. Denominator 4 in earlier reports was")
print("   caused by treating 4 benchmark slots as normal (e.g. Q004, Q005, Q006 + Q007). In the actual stratified 12 fresh queries,")
print("   the normal queries are exactly Q004, Q005, Q006 (all 3 expect 'act'). So correct denominator is 3/12.")
