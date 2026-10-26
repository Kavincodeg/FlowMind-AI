import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
data_file = ROOT / "backend" / "data" / "test_queries.json"

with open(data_file, "r", encoding="utf-8") as f:
    queries = json.load(f)

act_queries = [q for q in queries if q.get("expected_outcome") == "act"]
print(f"Total act-expected queries across all 120: {len(act_queries)}")

results = []
for q in act_queries:
    qid = q["id"]
    split = q.get("split")
    b_type = q.get("benchmark_type")
    exp_act = q.get("expected_action_type")
    txt = q["query_text"]
    
    # Check for dollar amount in text
    has_explicit_dollar = bool(re.search(r"\$\s*([0-9]+(?:\.[0-9]{2})?)", txt))
    has_numeric = bool(re.search(r"\b\d+\b", txt))
    
    unachievable = False
    reason = "Achievable"
    
    if exp_act == "ISSUE_REFUND_RECOMMENDATION":
        if not has_explicit_dollar:
            unachievable = True
            reason = "ISSUE_REFUND_RECOMMENDATION requires traceable positive amount in request/tickets (engine.py:353)"
    elif exp_act == "TRANSFER_TEAM":
        if not any(k in txt.lower() for k in ["transfer", "team", "dedicated", "tier", "route"]):
            unachievable = True
            reason = "TRANSFER_TEAM requires identifiable destination team"
            
    results.append({
        "id": qid,
        "split": split,
        "benchmark_type": b_type,
        "expected_action_type": exp_act,
        "query_text": txt,
        "has_explicit_dollar": has_explicit_dollar,
        "unachievable_by_engine_rule": unachievable,
        "reason": reason
    })

print(f"\nBreakdown of Achievability:")
unachievable_list = [r for r in results if r["unachievable_by_engine_rule"]]
print(f"Total Unachievable: {len(unachievable_list)} / {len(results)} ({len(unachievable_list)/len(results)*100:.1f}%)")

print("\nCounts of Unachievable by Split:")
for s, cnt in Counter(r["split"] for r in unachievable_list).items():
    print(f"  {s}: {cnt}")

print("\nCounts of Unachievable by Benchmark Type:")
for t, cnt in Counter(r["benchmark_type"] for r in unachievable_list).items():
    print(f"  {t}: {cnt}")

print("\nCounts of Unachievable by Action Type:")
for a, cnt in Counter(r["expected_action_type"] for r in unachievable_list).items():
    print(f"  {a}: {cnt}")

print("\nDetailed Per-Query Audit of Expected-Act Queries:")
print(f"{'ID':<6} | {'Split':<6} | {'Type':<12} | {'Expected Action':<28} | {'Dollar?':<8} | {'Unachievable?':<14} | Reason")
print("-" * 110)
for r in results:
    print(f"{r['id']:<6} | {r['split']:<6} | {r['benchmark_type']:<12} | {str(r['expected_action_type']):<28} | {str(r['has_explicit_dollar']):<8} | {str(r['unachievable_by_engine_rule']):<14} | {r['reason']}")
