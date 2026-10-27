import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

run_path = ROOT / "backend" / "evaluation" / "results" / "audit" / "dev24_real_run_25211fc.json"
tq_path = ROOT / "backend" / "data" / "test_queries.json"

run_data = json.load(open(run_path, "r", encoding="utf-8"))
tq_data = json.load(open(tq_path, "r", encoding="utf-8"))
tq_by_id = {q["id"]: q for q in tq_data}

print(f"Commit hash in run file: {run_data.get('commit_hash')}")
print(f"Timestamp in run file:   {run_data.get('timestamp_utc')}")
print(f"Model in run file:       {run_data.get('model')}")
print(f"Total system_b items:    {len(run_data.get('system_b', []))}")
print("=" * 80)

correct_count = 0
for i, item in enumerate(run_data.get("system_b", [])):
    qid = item["query_id"]
    tq = tq_by_id.get(qid, {})
    qtext = tq.get("query_text", item.get("query_text", ""))
    status = item.get("status")
    reason = item.get("abstention_reason")
    pred_action = item.get("predicted_action")
    pred_outcome = item.get("predicted_outcome")
    exp_outcome = item.get("expected_outcome")
    is_correct = (pred_outcome == exp_outcome)
    if is_correct:
        correct_count += 1
    
    print(f"[{i+1:02d}] {qid}: Status={status} | Reason={reason} | PredAction={pred_action} | PredOutcome={pred_outcome} | ExpOutcome={exp_outcome} | Correct={is_correct}")

print("=" * 80)
print(f"System B Accuracy stored in run file: {correct_count}/{len(run_data.get('system_b', []))} ({correct_count/len(run_data.get('system_b', []))*100:.1f}%)")
