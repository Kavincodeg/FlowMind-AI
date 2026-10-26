import csv
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
audit_dir = ROOT / "backend" / "evaluation" / "results" / "audit"
audit_dir.mkdir(parents=True, exist_ok=True)

tuning_path = ROOT / "backend" / "evaluation" / "results" / "eval_direct_tuning_llama3_1.json"
new_dev_path = ROOT / "backend" / "evaluation" / "results" / "eval_direct_new_dev_llama3_1.json"

with open(tuning_path, "r", encoding="utf-8") as f:
    tuning_data = json.load(f)["per_query"]

with open(new_dev_path, "r", encoding="utf-8") as f:
    new_dev_data = json.load(f)["per_query"]

b_all_24 = tuning_data + new_dev_data

rows = []
for q in b_all_24:
    qid = q["query_id"]
    status = q.get("status")
    pred_out = q.get("predicted_outcome")
    abst_reason = q.get("abstention_reason")
    conf = float(q.get("confidence_score", 0.0))
    is_abstained = (status == "ABSTAINED" or pred_out == "refuse")
    rows.append({
        "query_id": qid,
        "benchmark_type": q["benchmark_type"],
        "status": status,
        "predicted_outcome": pred_out,
        "abstention_reason": abst_reason or "None",
        "confidence_score": conf,
        "is_abstained": is_abstained
    })

csv_file = audit_dir / "confidence_gating_distribution.csv"
with open(csv_file, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=["query_id", "benchmark_type", "status", "predicted_outcome", "abstention_reason", "confidence_score", "is_abstained"])
    writer.writeheader()
    writer.writerows(rows)

abstained_confs: list[float] = [float(r["confidence_score"]) for r in rows if r["is_abstained"]]
ready_confs: list[float] = [float(r["confidence_score"]) for r in rows if not r["is_abstained"]]

print("="*80)
print(f"CONFIDENCE SCORE DISTRIBUTION (24 Outputs) - Saved to {csv_file}")
print("="*80)
print(f"Abstained Outputs (N={len(abstained_confs)}):")
print(f"  Scores: {sorted(abstained_confs)}")
print(f"  Min: {min(abstained_confs):.2f}, Max: {max(abstained_confs):.2f}, Mean: {sum(abstained_confs)/len(abstained_confs):.2f}" if abstained_confs else "  None")

print(f"\nNon-Abstained Outputs (RECOMMENDATION_READY / Escalate / Act) (N={len(ready_confs)}):")
print(f"  Scores: {sorted(ready_confs)}")
print(f"  Min: {min(ready_confs):.2f}, Max: {max(ready_confs):.2f}, Mean: {sum(ready_confs)/len(ready_confs):.2f}" if ready_confs else "  None")

print("\n" + "="*80)
print("GATING LOGIC & LOW_CONFIDENCE AUDIT")
print("="*80)
print("1. Assignment location: backend/reasoning/engine.py:281-282:")
print("   if 'CONFIDENCE' in val_upper: abstention_reason = AbstentionReason.LOW_CONFIDENCE")
print("2. Threshold: Currently, there is NO hardcoded engine-level numerical confidence cutoff (e.g. if conf < 0.7).")
print("   Instead, the prompt schema requests confidence_score in [0.0, 1.0], and the LLM assigns status='ABSTAINED'")
print("   with abstention_reason='LOW_CONFIDENCE' or 'INSUFFICIENT_EVIDENCE' directly when uncertainty is high.")
