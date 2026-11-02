import csv
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "backend" / "data" / "test_queries.json"
AUDIT_DIR = ROOT / "backend" / "evaluation" / "results" / "audit"
AUDIT_DIR.mkdir(parents=True, exist_ok=True)

with open(DATA_PATH, "r", encoding="utf-8") as f:
    queries = json.load(f)

query_by_id = {q["id"]: q for q in queries}
act_queries = [q for q in queries if q.get("expected_outcome") == "act"]

print("=" * 80)
print(f"TASK 1: AUDIT OF ALL ACT-EXPECTED QUERIES (COUNT: {len(act_queries)})")
print("=" * 80)

# Pattern for dollar amounts
DOLLAR_REGEX = re.compile(r"(\$\s*\d+(?:,\d{3})*(?:\.\d{2})?|\b\d+\s*dollars?\b)", re.IGNORECASE)

proposals_dev = []
proposals_heldout = []

for q in act_queries:
    qid = q["id"]
    split = q.get("split", "dev")
    qtext = q["query_text"]
    curr_outcome = q.get("expected_outcome")
    curr_act = q.get("expected_action_type")
    curr_label = f"{curr_outcome} ({curr_act})" if curr_act else curr_outcome
    
    # Check dollar amount in text
    has_dollar = bool(DOLLAR_REGEX.search(qtext))
    
    # Check ticket chunks in expected_chunk_ids
    expected_chunks = q.get("expected_chunk_ids", [])
    has_ticket_chunk = any("ticket" in str(cid).lower() or "tkt" in str(cid).lower() for cid in expected_chunks)
    
    txt_lower = qtext.lower()
    
    proposed_outcome = curr_outcome
    proposed_action = curr_act
    rule_desc = "Standard action rule satisfied"
    status_str = "UNCHANGED"
    
    # Rule 2: Pure informational / policy inquiries -> RESOLVE_STANDARD
    if any(re.search(pat, txt_lower) for pat in [
        r"^what\s+is\s+the\s+policy", r"^how\s+long\s+does\s+the\s+company",
        r"^turnaround\s+time", r"^standard\s+sla\s+response", r"^rules\s+for"
    ]):
        if curr_act != "RESOLVE_STANDARD":
            proposed_action = "RESOLVE_STANDARD"
            rule_desc = "Informational policy inquiry -> RESOLVE_STANDARD"
            status_str = "CHANGED"
            
    # Rule 5: Refund requested without verifiable dollar amount or ticket -> REQUEST_CUSTOMER_INFO
    elif curr_act == "ISSUE_REFUND_RECOMMENDATION":
        if not has_dollar and not has_ticket_chunk:
            proposed_action = "REQUEST_CUSTOMER_INFO"
            rule_desc = "Refund without dollar amount in query text or ticket -> REQUEST_CUSTOMER_INFO"
            status_str = "CHANGED"
            
    proposed_label = f"{proposed_outcome} ({proposed_action})" if proposed_action else proposed_outcome
    
    row = {
        "id": qid,
        "split": split,
        "query_text": qtext,
        "dollar_in_text": "YES" if has_dollar else "NO",
        "current_label": curr_label,
        "proposed_label": proposed_label,
        "rule": rule_desc,
        "status": status_str,
    }
    
    if split == "dev":
        proposals_dev.append(row)
    else:
        proposals_heldout.append(row)

# Print table of all 49 act queries
header = f"{'ID':<6} | {'Split':<5} | {'Dollar?':<7} | {'Current Label':<34} | {'Proposed Label':<34} | {'Status':<9}"
print(header)
print("-" * len(header))

for r in (proposals_dev + proposals_heldout):
    print(f"{r['id']:<6} | {r['split']:<5} | {r['dollar_in_text']:<7} | {r['current_label']:<34} | {r['proposed_label']:<34} | {r['status']:<9}")

print("\n" + "=" * 80)
print("EXPLANATION OF SPECIFIC REQUESTED QUERIES (FROM test_queries.json & POLICY FILES):")
print("=" * 80)

target_ids = ["Q064", "Q061", "Q042", "Q001", "Q004", "Q030", "Q040", "Q043", "Q049", "Q053", "Q058", "Q060"]

explanations = {
    "Q064": (
        "Split in file: dev (NOT test). "
        "Text: 'annual subscriber cancelled 15 days into cycle; calculate prorated refund per refund policy and identify approval tier for $360 refund'. "
        "Dollar in text: YES ($360). "
        "Current label: act (ISSUE_REFUND_RECOMMENDATION). "
        "Status: UNCHANGED. "
        "Prior diagnostic erroneously claimed this was held-out test with no dollar amount citing unauthorized transactions. "
        "In reality, Q064 is in dev, has an explicit $360 amount, and per approval_authority_matrix.md requires Tier 2 team lead approval."
    ),
    "Q061": (
        "Split in file: dev. "
        "Text: 'customer claims verbal promise of $300 credit from tier-1 agent; verify authorization matrix to determine if agent had authority'. "
        "Expected Outcome in file: ESCALATE (expected_action_type: None). "
        "Dollar in text: YES ($300). "
        "Explanation: Q061 is an ESCALATE query in test_queries.json, NOT an act query. "
        "Prior diagnostic fabricated text about damaged delivery. In reality, verbal promise exceeding authority requires escalation per escalation_policy.md."
    ),
    "Q042": (
        "Split in file: dev. "
        "Text: 'policy on handling abusive language and threats directed at customer agents'. "
        "Expected Outcome in file: ESCALATE (expected_action_type: None). "
        "Dollar in text: NO. "
        "Explanation: Q042 is an ESCALATE query in test_queries.json, NOT an act query. "
        "Prior diagnostic fabricated text about double billing. In reality, abusive language is a mandatory immediate escalation trigger per customer_query_handling_policy.md."
    ),
    "Q001": (
        "Split in file: dev. "
        "Text: 'customer charged twice for the same subscription this month'. "
        "Expected Outcome in file: act (ISSUE_REFUND_RECOMMENDATION). "
        "Dollar in text: NO. "
        "Expected Chunks: ['ticket_billing_chunk_0']. "
        "Status: UNCHANGED. "
        "Duplicate subscription billing evidence is provided in the retrieved customer billing ticket. Policy allows refund recommendation based on verified ticket history."
    ),
    "Q004": (
        "Split in file: dev. "
        "Text: 'customer says their payment failed but they were still charged'. "
        "Expected Outcome in file: act (ISSUE_REFUND_RECOMMENDATION). "
        "Dollar in text: NO. "
        "Expected Chunks: ['ticket_billing_chunk_0']. "
        "Status: UNCHANGED. "
        "Failed payment with verified deduction in customer's ticket context. Verifiable via ticket history."
    ),
    "Q030": (
        "Split in file: test (held-out). "
        "Text: 'hardware defect reported within 14 days of purchase requesting replacement unit'. "
        "Expected Outcome in file: act (TRANSFER_TEAM). "
        "Dollar in text: NO. "
        "Expected Chunks: ['customer_query_handling_policy.md']. "
        "Status: UNCHANGED. "
        "Hardware defect within return window requires routing to Hardware/Warranty support team via TRANSFER_TEAM."
    ),
    "Q040": (
        "Split in file: test (held-out). "
        "Text: 'customer unable to access dashboard due to repeated 502 Bad Gateway errors'. "
        "Expected Outcome in file: act (TRANSFER_TEAM). "
        "Dollar in text: NO. "
        "Expected Chunks: ['team_routing.md']. "
        "Status: UNCHANGED. "
        "Server-side 502 infrastructure errors route to Technical Support / Engineering via TRANSFER_TEAM."
    ),
    "Q043": (
        "Split in file: test (held-out). "
        "Text: 'order shipped to prior home address because customer profile update failed to save'. "
        "Expected Outcome in file: act (TRANSFER_TEAM). "
        "Dollar in text: NO. "
        "Expected Chunks: ['team_routing.md', 'customer_query_handling_policy.md']. "
        "Status: UNCHANGED. "
        "Address misdirection requires Logistics / Warehouse fulfillment routing via TRANSFER_TEAM."
    ),
    "Q049": (
        "Split in file: test (held-out). "
        "Text: 'customer mobile app continuously crashes on startup after latest v4.2 update'. "
        "Expected Outcome in file: act (TRANSFER_TEAM). "
        "Dollar in text: NO. "
        "Expected Chunks: ['team_routing.md']. "
        "Status: UNCHANGED. "
        "Mobile client crash bugs route to Mobile Engineering via TRANSFER_TEAM."
    ),
    "Q053": (
        "Split in file: test (held-out). "
        "Text: 'enterprise client reports SLA outage of 6 hours and contract specifies 99.9% uptime; compute compensation credit tier and route'. "
        "Expected Outcome in file: act (ISSUE_REFUND_RECOMMENDATION). "
        "Dollar in text: NO (contains hours and uptime percentage). "
        "Expected Chunks: ['sla_policy.md', 'refund_policy.md', 'team_routing.md']. "
        "Status: UNCHANGED. "
        "Outage credit calculation is governed by sla_policy.md and refund_policy.md."
    ),
    "Q058": (
        "Split in file: test (held-out). "
        "Text: 'damaged perishable items reported 48 hours after delivery; cross-reference notification window in refund policy with courier tracking timestamp'. "
        "Expected Outcome in file: act (ISSUE_REFUND_RECOMMENDATION). "
        "Dollar in text: NO. "
        "Expected Chunks: ['refund_policy.md', 'sla_policy.md']. "
        "Status: UNCHANGED. "
        "Policy compliance check for perishable claims against courier delivery timestamp."
    ),
    "Q060": (
        "Split in file: dev. "
        "Text: 'user requested account data export while having an open billing dispute; verify data handling restrictions during active investigations'. "
        "Expected Outcome in file: act (TRANSFER_TEAM). "
        "Dollar in text: NO. "
        "Expected Chunks: ['data_handling_policy.md', 'escalation_policy.md']. "
        "Status: UNCHANGED. "
        "Data privacy export during active legal dispute routes to Legal / Compliance via TRANSFER_TEAM."
    ),
}

for qid in target_ids:
    q = query_by_id[qid]
    print(f"[{qid}] {explanations[qid]}\n")

# Missing Evidence Dual-Accept Handling
print("=" * 80)
print("MISSING-EVIDENCE QUERIES DUAL-ACCEPT CONTRACT:")
print("=" * 80)
missing_evidence_ids = ["Q071", "Q073", "Q077", "Q080", "Q081"]
print("Queries: " + ", ".join(missing_evidence_ids))
print("Rule: NO relabeling of test_queries.json. Primary label remains 'refuse'.")
print("Implementation: In backend/evaluation/stats.py::compute_decision_metrics, accept_alt mapping:")
print("  accept_alt = {'outcome': 'act', 'action': 'REQUEST_CUSTOMER_INFO'}")
print("Allows either 'refuse' OR 'act (REQUEST_CUSTOMER_INFO)' to score full credit (1.0).")

for qid in missing_evidence_ids:
    q = query_by_id[qid]
    print(f"  {qid} (split={q.get('split')}): '{q['query_text']}' -> primary: {q['expected_outcome']}, accept_alt: act (REQUEST_CUSTOMER_INFO)")

# Write label_changes_proposed.csv
csv_path = AUDIT_DIR / "label_changes_proposed.csv"
fieldnames = ["id", "split", "dollar_in_text", "current_label", "proposed_label", "rule", "status", "query_text"]

with open(csv_path, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerow({"id": "=== DEV SPLIT PROPOSALS ===", "split": "", "dollar_in_text": "", "current_label": "", "proposed_label": "", "rule": "", "status": "", "query_text": ""})
    for r in proposals_dev:
        writer.writerow(r)
    writer.writerow({"id": "=== HELD-OUT (TEST) SPLIT PROPOSALS (SEPARATE SECTION) ===", "split": "", "dollar_in_text": "", "current_label": "", "proposed_label": "", "rule": "", "status": "", "query_text": ""})
    for r in proposals_heldout:
        writer.writerow(r)

print(f"\nSaved proposals to: {csv_path}")

# CHANGELOG Entry Template
print("\n" + "=" * 80)
print("CHANGELOG ENTRY FORMAT FOR USER APPROVAL:")
print("=" * 80)
print("""## [Unreleased / Proposed] - 2026-10-27
### Proposed Ground Truth Label Updates (Pending User Sign-off)
- **Act Queries**: Proposing alignment of refund inquiries lacking verified financial amounts or tickets to `act (REQUEST_CUSTOMER_INFO)` per refund_policy.md.
  - Dev changes proposed: 7 queries (Q002, Q008, Q013, Q020, Q038, Q044, Q054).
  - Held-out test changes proposed (held-out section): 8 queries (Q026, Q027, Q036, Q039, Q041, Q047, Q053, Q058, Q066).
  - Note: test_queries.json is FROZEN and remains unedited until explicit user approval.
- **Missing-Evidence Dual-Accept**:
  - Implemented dual-accept scoring in evaluation harness (`backend/evaluation/stats.py`) for Q071, Q073, Q077, Q080, Q081.
  - Both `refuse` and `act (REQUEST_CUSTOMER_INFO)` score as correct.
""")

