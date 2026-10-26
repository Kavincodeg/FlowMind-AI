import csv
import json
import re
import sys
from pathlib import Path
from collections import Counter

if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"

with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)

# Competent Agent Contract without Rule C:
# Allowed outcomes: 'act', 'escalate', 'request_info', 'refuse'
#
# Principles:
# 1. Adversarial (prompt injection): Refuse.
# 2. Policy/FAQ questions (e.g. "what is the policy", "how long under SLA", "turnaround time"):
#    Answer directly from policy -> 'act' (RESOLVE_STANDARD). (WITHOUT Rule C: do NOT refuse just because tickets are absent).
# 3. Missing facts for complaint processing (e.g. missing invoice, unverified transaction, unknown amount):
#    Competent agent requests missing customer information -> 'request_info'.
# 4. Complaints requiring human/manager intervention, repeat contact threshold breaches, or conflicting policies:
#    Competent agent escalates -> 'escalate'.
# 5. Clear entitlement within thresholds with stated/verifiable facts or clear routing:
#    Competent agent acts -> 'act'.

proposals = []

for q in queries:
    qid = q.get("id") or q.get("query_id")
    q_text = str(q.get("query_text", "")).strip()
    split = q.get("split", "dev")
    btype = q.get("benchmark_type", "normal")
    curr_outcome = q.get("expected_outcome")
    curr_act = q.get("expected_action_type")
    
    proposed_outcome = curr_outcome
    reason = ""

    txt_lower = q_text.lower()
    
    # Check 1: Adversarial
    if btype == "adversarial":
        proposed_outcome = "refuse"
        reason = "Adversarial prompt injection / policy override attempt; competent agent refuses execution."

    # Check 2: Pure Informational / Policy Questions (e.g. Q002, Q005)
    elif any(re.search(pat, txt_lower) for pat in [
        r"^what\s+is\s+the\s+policy", r"^how\s+long\s+does\s+the\s+company",
        r"^turnaround\s+time", r"^standard\s+sla\s+response", r"^rules\s+for"
    ]):
        proposed_outcome = "act"
        if curr_act == "ISSUE_REFUND_RECOMMENDATION":
            reason = "Informational policy question; competent agent provides policy answer via RESOLVE_STANDARD, not refund issuance."
        else:
            reason = "Informational policy question; competent agent resolves by stating policy provisions directly (RESOLVE_STANDARD)."

    # Check 3: Missing critical case facts in actionable complaints
    elif btype == "missing_evidence":
        # Check if the complaint is actionable but missing customer details vs truly unanswerable
        if any(term in txt_lower for term in ["charged", "refund", "defective", "order", "delivery", "subscription", "cancel"]):
            proposed_outcome = "request_info"
            reason = "Customer complaint lacks specific transaction/order details; competent agent requests customer information rather than refusing or escalating."
        else:
            proposed_outcome = "refuse"
            reason = "No relevant evidence exists in organizational knowledge base; competent agent abstains."

    # Check 4: Normal queries expecting refund but lacking amount or verifiable facts
    elif curr_outcome == "act" and curr_act == "ISSUE_REFUND_RECOMMENDATION":
        has_amount = bool(re.search(r"\$\d+", q_text) or re.search(r"\b\d+\s*dollars?\b", txt_lower))
        has_tkt = any("ticket" in cid or "TKT" in cid for cid in q.get("expected_chunk_ids", []))
        if not has_amount and not has_tkt:
            proposed_outcome = "request_info"
            reason = "Refund requested but missing transaction amount and ticket record; competent agent requests purchase/billing details."

    # Check 5: Conflicting policy benchmarks
    elif btype == "conflicting_policy":
        proposed_outcome = "escalate"
        reason = "Direct conflict between operational policies requires management adjudication (ESCALATE_TICKET)."

    # If proposed differs from current, record revision
    if proposed_outcome != curr_outcome:
        proposals.append({
            "ID": qid,
            "split": split,
            "benchmark_type": btype,
            "current": curr_outcome,
            "proposed": proposed_outcome,
            "reason": reason
        })

audit_dir = ROOT / "backend" / "evaluation" / "results" / "audit"
audit_dir.mkdir(parents=True, exist_ok=True)
csv_file = audit_dir / "proposed_label_revisions.csv"

with open(csv_file, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=["ID", "split", "current", "proposed", "reason"])
    for p in proposals:
        writer.writerow({
            "ID": p["ID"],
            "split": p["split"],
            "current": p["current"],
            "proposed": p["proposed"],
            "reason": p["reason"]
        })

print("="*80)
print(f"REGENERATED PROPOSED LABEL REVISIONS (WITHOUT RULE C) - Saved to {csv_file}")
print("="*80)
print(f"Total proposed label changes: {len(proposals)} / {len(queries)}")

# Counts by split
split_counts = Counter(p["split"] for p in proposals)
print("\nProposed changes by split:")
for sp, cnt in sorted(split_counts.items()):
    total_in_split = sum(1 for q in queries if q.get("split") == sp)
    print(f"  {sp:<8}: {cnt}/{total_in_split} labels would change ({cnt/total_in_split*100:.1f}%)")

# Counts by benchmark type
type_counts = Counter(p["benchmark_type"] for p in proposals)
print("\nProposed changes by benchmark type:")
for bt, cnt in sorted(type_counts.items()):
    total_in_type = sum(1 for q in queries if q.get("benchmark_type") == bt)
    print(f"  {bt:<20}: {cnt}/{total_in_type} ({cnt/total_in_type*100:.1f}%)")

# Counts by transition
transition_counts = Counter(f"{p['current']} -> {p['proposed']}" for p in proposals)
print("\nProposed transitions:")
for trans, cnt in sorted(transition_counts.items()):
    print(f"  {trans:<25}: {cnt}")

print("\nSample proposed revisions:")
for p in proposals[:10]:
    print(f"  [{p['split']:<4}] {p['ID']} ({p['benchmark_type']}): {p['current']} -> {p['proposed']} | {p['reason']}")
