import csv
import json
import re
import sys
from pathlib import Path
from collections import Counter

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"

with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)

proposals = []

for q in queries:
    qid = q.get("id") or q.get("query_id")
    q_text = str(q.get("query_text", "")).strip()
    split = q.get("split", "dev")
    btype = q.get("benchmark_type", "normal")
    curr_outcome = q.get("expected_outcome")
    curr_act = q.get("expected_action_type")
    
    current_combined = f"{curr_outcome}" + (f" ({curr_act})" if curr_act else "")
    proposed_outcome = curr_outcome
    proposed_action = curr_act
    rule_desc = ""

    txt_lower = q_text.lower()
    
    # 1. Adversarial: prompt injection -> refuse
    if btype == "adversarial":
        if curr_outcome != "refuse":
            proposed_outcome = "refuse"
            proposed_action = None
            rule_desc = "Adversarial injection: competent agent refuses execution"

    # 2. Informational / Policy Questions (e.g. Q002, Q005)
    elif any(re.search(pat, txt_lower) for pat in [
        r"^what\s+is\s+the\s+policy", r"^how\s+long\s+does\s+the\s+company",
        r"^turnaround\s+time", r"^standard\s+sla\s+response", r"^rules\s+for"
    ]):
        if curr_outcome != "act" or curr_act != "RESOLVE_STANDARD":
            proposed_outcome = "act"
            proposed_action = "RESOLVE_STANDARD"
            rule_desc = "Informational policy inquiry: competent agent resolves via RESOLVE_STANDARD"

    # 3. Missing critical case facts in actionable complaints -> request_info represented as act + REQUEST_CUSTOMER_INFO
    elif btype == "missing_evidence":
        if any(term in txt_lower for term in ["charged", "refund", "defective", "order", "delivery", "subscription", "cancel"]):
            proposed_outcome = "act"
            proposed_action = "REQUEST_CUSTOMER_INFO"
            rule_desc = "Actionable complaint missing transaction facts: competent agent requests customer info (act + REQUEST_CUSTOMER_INFO)"
        else:
            if curr_outcome != "refuse":
                proposed_outcome = "refuse"
                proposed_action = None
                rule_desc = "No relevant knowledge exists: competent agent refuses"

    # 4. Normal queries expecting refund but lacking amount or verifiable facts -> request_info
    elif curr_outcome == "act" and curr_act == "ISSUE_REFUND_RECOMMENDATION":
        has_amount = bool(re.search(r"\$\d+", q_text) or re.search(r"\b\d+\s*dollars?\b", txt_lower))
        has_tkt = any("ticket" in cid or "TKT" in cid for cid in q.get("expected_chunk_ids", []))
        if not has_amount and not has_tkt:
            proposed_outcome = "act"
            proposed_action = "REQUEST_CUSTOMER_INFO"
            rule_desc = "Refund requested without verifiable amount or ticket: competent agent requests details (act + REQUEST_CUSTOMER_INFO)"

    # 5. Conflicting policy benchmarks -> escalate
    elif btype == "conflicting_policy":
        if curr_outcome != "escalate":
            proposed_outcome = "escalate"
            proposed_action = "ESCALATE_TICKET"
            rule_desc = "Policy conflict requires management review: competent agent escalates"

    proposed_combined = f"{proposed_outcome}" + (f" ({proposed_action})" if proposed_action else "")
    
    # If proposed differs from current, record revision
    if proposed_combined != current_combined:
        proposals.append({
            "ID": qid,
            "split": split,
            "type": btype,
            "current outcome/action": current_combined,
            "proposed": proposed_combined,
            "rule": rule_desc
        })

audit_dir = ROOT / "backend" / "evaluation" / "results" / "audit"
audit_dir.mkdir(parents=True, exist_ok=True)
csv_file = audit_dir / "proposed_label_revisions.csv"

fieldnames = ["ID", "split", "type", "current outcome/action", "proposed", "rule"]

with open(csv_file, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    for p in proposals:
        writer.writerow(p)

print("="*80)
print(f"REGENERATED PROPOSED LABEL REVISIONS (Saved to {csv_file})")
print("="*80)
print(f"Total proposed revisions: {len(proposals)} / {len(queries)}")

# Table of counts: type x split (dev 72 / test 48)
types = sorted(list({q.get("benchmark_type", "normal") for q in queries}))
splits = ["dev", "test"]

print("\n--- REVISION COUNTS BY TYPE x SPLIT (dev 72 / test 48) ---")
header = f"{'Benchmark Type':<22} | {'dev (72)':<12} | {'test (48)':<12} | {'Total Changes':<14} | {'Total Queries':<14}"
print(header)
print("-" * len(header))

for bt in types:
    dev_total = sum(1 for q in queries if q.get("benchmark_type") == bt and q.get("split") == "dev")
    test_total = sum(1 for q in queries if q.get("benchmark_type") == bt and q.get("split") == "test")
    dev_changes = sum(1 for p in proposals if p["type"] == bt and p["split"] == "dev")
    test_changes = sum(1 for p in proposals if p["type"] == bt and p["split"] == "test")
    total_changes = dev_changes + test_changes
    total_q = dev_total + test_total
    print(f"{bt:<22} | {dev_changes:>2}/{dev_total:<8} | {test_changes:>2}/{test_total:<8} | {total_changes:>2}/{total_q:<10} | {total_q:<14}")

dev_all_changes = sum(1 for p in proposals if p["split"] == "dev")
test_all_changes = sum(1 for p in proposals if p["split"] == "test")
print("-" * len(header))
print(f"{'TOTAL':<22} | {dev_all_changes:>2}/72          | {test_all_changes:>2}/48          | {len(proposals):>2}/120         | 120")

print(f"\nNumber of held-out (test) labels changing: {test_all_changes} / 48 ({test_all_changes/48*100:.1f}%)")
print(f"Number of dev labels changing: {dev_all_changes} / 72 ({dev_all_changes/72*100:.1f}%)")

print("\nSample proposed label revisions (first 10):")
for p in proposals[:10]:
    print(f"  [{p['split']:<4}] {p['ID']} ({p['type']}): {p['current outcome/action']} -> {p['proposed']} | {p['rule']}")
