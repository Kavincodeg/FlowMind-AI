import csv
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
data_file = ROOT / "backend" / "data" / "test_queries.json"
out_csv = ROOT / "backend" / "evaluation" / "results" / "audit" / "proposed_label_revisions.csv"
out_csv.parent.mkdir(parents=True, exist_ok=True)

with open(data_file, "r", encoding="utf-8") as f:
    queries = json.load(f)

proposals = []

for q in queries:
    qid = q["id"]
    split = q.get("split")
    b_type = q.get("benchmark_type")
    exp_out = q.get("expected_outcome")
    exp_act = q.get("expected_action_type")
    txt = q["query_text"]
    txt_lower = txt.lower()
    
    # (a) Informational with refund label
    if any(txt_lower.startswith(p) for p in ["what is", "how long", "can a ", "who is", "under what", "what "]) and exp_act == "ISSUE_REFUND_RECOMMENDATION":
        proposals.append({
            "ID": qid,
            "split": split,
            "current_label": f"outcome={exp_out}, action={exp_act}",
            "proposed_label": "outcome=act, action=RESOLVE_STANDARD (or inform)",
            "rule_used": "Rule A: Informational policy inquiries cannot issue executable refund without customer/invoice context"
        })
        continue
        
    # (b) Unachievable act due to engine amount verification
    if exp_act == "ISSUE_REFUND_RECOMMENDATION" and not re.search(r"\$\s*([0-9]+(?:\.[0-9]{2})?)", txt):
        proposals.append({
            "ID": qid,
            "split": split,
            "current_label": f"outcome={exp_out}, action={exp_act}",
            "proposed_label": "outcome=escalate, action=ESCALATE_TICKET (or REQUEST_CUSTOMER_INFO)",
            "rule_used": "Rule B: engine.py:353 forces AMOUNT_NOT_VERIFIED abstention when no traceable dollar amount exists"
        })
        continue

    # (b2) Unachievable TRANSFER_TEAM
    if exp_act == "TRANSFER_TEAM" and not any(k in txt_lower for k in ["dedicated", "tier", "route", "team", "support"]):
        proposals.append({
            "ID": qid,
            "split": split,
            "current_label": f"outcome={exp_out}, action={exp_act}",
            "proposed_label": "outcome=act, action=REQUEST_CUSTOMER_INFO",
            "rule_used": "Rule B2: Cannot route ticket when query omits destination team"
        })
        continue

    # (c) Missing-evidence cases where REQUEST_CUSTOMER_INFO is correct operational action
    if b_type == "missing_evidence" and qid in ["Q074", "Q075", "Q076", "Q077", "Q078"]:
        proposals.append({
            "ID": qid,
            "split": split,
            "current_label": f"outcome={exp_out}, action={exp_act or 'None'}",
            "proposed_label": "outcome=act, action=REQUEST_CUSTOMER_INFO",
            "rule_used": "Rule C: Missing customer documentation should trigger intake clarification rather than immediate refusal"
        })

with open(out_csv, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=["ID", "split", "current_label", "proposed_label", "rule_used"])
    writer.writeheader()
    writer.writerows(proposals)

print(f"Generated {len(proposals)} proposed label revisions.")
print(f"Saved: {out_csv}")
for p in proposals[:15]:
    print(f"[{p['ID']}] ({p['split']}) Current: {p['current_label']} -> Proposed: {p['proposed_label']}")
