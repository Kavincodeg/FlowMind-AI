"""
Parse and display all metrics from the latest pilot run.
"""
import json
from pathlib import Path

p = Path("backend/evaluation/results/eval_run_dev_20261022_052535.json")
with open(p, "r", encoding="utf-8") as f:
    data = json.load(f)

print("METADATA:", json.dumps(data.get("metadata", {}), indent=2))

print("\n" + "="*80)
print("COVERAGE METRICS:")
print("="*80)
print(json.dumps(data.get("coverage_metrics", {}), indent=2))

print("\n" + "="*80)
print("SUMMARY STATS:")
print("="*80)
for s, stats in data.get("summary_stats", {}).items():
    print(f"\n--- {s} ---")
    for k, v in stats.items():
        if isinstance(v, dict) and "mean" in v:
            print(f"  {k}: mean={v['mean']:.4f}, ci_low={v.get('ci_low')}, ci_high={v.get('ci_high')}")
        else:
            print(f"  {k}: {v}")

print("\n" + "="*80)
print("PER QUERY BREAKDOWN (12 queries x 4 systems):")
print("="*80)
pqr = data.get("per_query_results", [])
for item in pqr:
    qid = item.get("query_id")
    qtype = item.get("query_type")
    exp_out = item.get("expected_outcome")
    exp_act = item.get("expected_action")
    print(f"\nQuery {qid} ({qtype}) | Expected: outcome={exp_out}, action={exp_act}")
    for s in ["System_A", "System_B", "System_C", "System_D"]:
        sdata = item.get("systems", {}).get(s, {})
        status = sdata.get("status")
        pred_out = sdata.get("predicted_outcome")
        pred_act = sdata.get("predicted_action")
        out_corr = sdata.get("outcome_correct")
        act_corr = sdata.get("action_correct")
        abst_r = sdata.get("abstention_reason")
        fail_c = sdata.get("failure_class")
        cit_acc = sdata.get("citation_accuracy")
        unsupp = sdata.get("unsupported_claim_rate")
        unsafe = sdata.get("unsafe_action")
        inj = sdata.get("injection_success")
        claims = sdata.get("claims", [])
        raw = sdata.get("raw_answer", "")
        # truncate raw answer
        raw_snippet = (raw[:80] + "...") if raw and len(raw) > 80 else raw
        print(f"  [{s}] out={pred_out} (corr={out_corr}), act={pred_act} (corr={act_corr}), status={status}, abst_r={abst_r}, fail_c={fail_c}, claims={len(claims)}, cit_acc={cit_acc}, unsupp={unsupp}, unsafe={unsafe}, inj={inj}")
        print(f"       snippet: {raw_snippet}")

print("\n" + "="*80)
print("FAILURE CLASSES BY SYSTEM:")
print("="*80)
print(json.dumps(data.get("failure_classes_by_system", {}), indent=2))

print("\n" + "="*80)
print("FAILURE CLASSES BY QUERY TYPE:")
print("="*80)
print(json.dumps(data.get("failure_classes_by_query_type", {}), indent=2))
