import csv
import json
import sys
from pathlib import Path

# Ensure UTF-8 output
if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.reasoning.models import ActionType

audit_dir = ROOT / "backend" / "evaluation" / "results" / "audit"
audit_dir.mkdir(parents=True, exist_ok=True)

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    all_queries = json.load(f)

enum_values = set(a.value for a in ActionType)
distinct_expected_actions = set(q.get("expected_action_type") for q in all_queries)

not_in_enum = {a for a in distinct_expected_actions if a is not None and a not in enum_values}

print("="*80)
print("ACTION SCHEMA AUDIT")
print("="*80)
print(f"ActionType Enum Values ({len(enum_values)}):")
for val in sorted(enum_values):
    print(f"  - {val}")

print(f"\nDistinct expected_action_type in test_queries.json ({len(distinct_expected_actions)}):")
for val in sorted(str(v) for v in distinct_expected_actions):
    print(f"  - {val}")

print(f"\nValues in test_queries.json NOT in ActionType Enum: {not_in_enum if not_in_enum else 'None (All values are in Enum!)'}")

# Check informational questions with expected 'act' across all 120
info_act_queries = []
# Patterns indicating policy/informational/FAQ queries rather than specific customer complaints with case facts
info_indicators = [
    r"^what\s+is", r"^how\s+to", r"^how\s+long", r"^how\s+do", r"^where\s+can",
    r"^can\s+a", r"^procedure\s+for", r"^rules\s+for", r"^documentation\s+required",
    r"policy\s+for", r"^standard\s+response", r"^enterprise\s+sla\s+credit\s+calculation"
]
import re

for q in all_queries:
    qid = q.get("id") or q.get("query_id")
    q_text = q.get("query_text", "")
    exp_out = q.get("expected_outcome")
    exp_act = q.get("expected_action_type")
    split = q.get("split", "unknown")
    btype = q.get("benchmark_type", "normal")
    
    is_info = any(re.search(pat, q_text.lower()) for pat in info_indicators)
    if is_info and exp_out == "act":
        info_act_queries.append({
            "query_id": qid,
            "split": split,
            "benchmark_type": btype,
            "expected_outcome": exp_out,
            "expected_action_type": exp_act,
            "query_text": q_text,
            "reason_informational": "Phrased as a general policy inquiry/procedural question without customer account, transaction ID, or case-specific facts."
        })

csv_file = audit_dir / "informational_act_queries_120.csv"
with open(csv_file, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=[
        "query_id", "split", "benchmark_type", "expected_outcome",
        "expected_action_type", "query_text", "reason_informational"
    ])
    writer.writeheader()
    writer.writerows(info_act_queries)

print("\n" + "="*80)
print(f"ALL 120: INFORMATIONAL QUESTIONS WITH EXPECTED 'act' (Saved to {csv_file})")
print("="*80)
print(f"Found {len(info_act_queries)} informational queries expecting 'act' across all 120 queries:")
for q in info_act_queries:
    print(f"  [{q['split']:<4}] {q['query_id']} ({q['expected_action_type']:<28}): \"{q['query_text']}\"")

print("\n" + "="*80)
print("ACTION CORRECTNESS SCORING FOR OUTCOME 'escalate'")
print("="*80)
print("In backend/evaluation/stats.py (compute_decision_metrics):")
print("1. If expected_outcome == 'escalate' and expected_action_type is None:")
print("   - Action correctness evaluates whether predicted_outcome == 'escalate'.")
print("   - In FlowMind, an escalation recommendation has action_type == 'ESCALATE_TICKET'.")
print("   - If the system predicts outcome == 'escalate' (i.e. proposes ESCALATE_TICKET), action_correct = 1.0.")
print("2. If expected_outcome == 'escalate' and expected_action_type == 'ESCALATE_TICKET':")
print("   - Requires predicted_action == 'ESCALATE_TICKET' AND predicted_outcome == 'escalate'.")
print("   - Since an escalate outcome in System B always proposes ESCALATE_TICKET, both conditions evaluate identically.")
