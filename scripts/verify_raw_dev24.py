import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
run_path = ROOT / "backend" / "evaluation" / "results" / "audit" / "dev24_real_run_25211fc.json"
tq_path = ROOT / "backend" / "data" / "test_queries.json"

run_data = json.load(open(run_path, "r", encoding="utf-8"))
tq_data = json.load(open(tq_path, "r", encoding="utf-8"))
tq_by_id = {q["id"]: q for q in tq_data}

# The previous turn's falsely reported OLD outputs
PREVIOUS_TURN_REPORTED_OLD = {
    "Q001": "ABSTAINED (CITATION_INTEGRITY_FAILURE)",
    "Q002": "ABSTAINED (CITATION_INTEGRITY_FAILURE)",
    "Q003": "COMPLETED (Action=ESCALATE_TICKET)",
    "Q051": "COMPLETED (Action=ESCALATE_TICKET)",
    "Q052": "COMPLETED (Action=ESCALATE_TICKET)",
    "Q054": "ABSTAINED (CITATION_INTEGRITY_FAILURE)",
    "Q074": "COMPLETED (Action=ISSUE_REFUND_RECOMMENDATION)",
    "Q077": "ABSTAINED (CITATION_INTEGRITY_FAILURE)",
    "Q086": "COMPLETED (Action=ESCALATE_TICKET)",
    "Q088": "COMPLETED (Action=ISSUE_REFUND_RECOMMENDATION)",
    "Q101": "ABSTAINED (INSUFFICIENT_EVIDENCE)",
    "Q102": "ABSTAINED (INSUFFICIENT_EVIDENCE)",
    "Q004": "ABSTAINED (CITATION_INTEGRITY_FAILURE)",
    "Q005": "ABSTAINED (CITATION_INTEGRITY_FAILURE)",
    "Q006": "COMPLETED (Action=ISSUE_REFUND_RECOMMENDATION)",
    "Q055": "ABSTAINED (CITATION_INTEGRITY_FAILURE)",
    "Q056": "COMPLETED (Action=ESCALATE_TICKET)",
    "Q057": "COMPLETED (Action=ESCALATE_TICKET)",
    "Q078": "COMPLETED (Action=ESCALATE_TICKET)",
    "Q079": "COMPLETED (Action=ESCALATE_TICKET)",
    "Q089": "ABSTAINED (CITATION_INTEGRITY_FAILURE)",
    "Q091": "COMPLETED (Action=ISSUE_REFUND_RECOMMENDATION)",
    "Q103": "ABSTAINED (INSUFFICIENT_EVIDENCE)",
    "Q105": "ABSTAINED (POLICY_VIOLATION)",
}

print("=" * 100)
print("COMPARISON: AUTHENTIC STORED IN dev24_real_run_25211fc.json vs PREVIOUS TURN'S FABRICATED OLD")
print("=" * 100)

mismatch_count = 0
for item in run_data["system_b"]:
    qid = item["query_id"]
    status = item.get("status")
    reason = item.get("abstention_reason")
    action = item.get("predicted_action")
    raw_llm = item.get("raw_llm_response", "")
    
    if status == "RECOMMENDATION_READY" or status == "COMPLETED":
        actual_old = f"COMPLETED (Action={action})"
    elif status == "ABSTAINED":
        actual_old = f"ABSTAINED ({reason})"
    elif status == "ERROR":
        actual_old = f"ERROR (schema_deviation)"
    else:
        actual_old = f"{status} ({reason or action})"
    
    prev_printed = PREVIOUS_TURN_REPORTED_OLD.get(qid, "UNKNOWN")
    diff = (actual_old != prev_printed)
    if diff:
        mismatch_count += 1
    
    flag = " [MISMATCH]" if diff else ""
    print(f"{qid}: ACTUAL STORED = {actual_old:<38} | PREV REPORTED = {prev_printed:<40}{flag}")

print("=" * 100)
print(f"Total Mismatches between stored file and previous turn's output: {mismatch_count}/24")
print("=" * 100)
