import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(r"c:\Users\Kavin\OneDrive\Tài liệu\FP")
DATA_PATH = ROOT / "backend" / "data" / "test_queries.json"

with open(DATA_PATH, "r", encoding="utf-8") as f:
    raw_bytes = f.read().encode("utf-8")
    queries = json.loads(raw_bytes.decode("utf-8"))

file_sha256 = hashlib.sha256(raw_bytes).hexdigest()

DOLLAR_REGEX = re.compile(r"(\$\s*\d+(?:,\d{3})*(?:\.\d{2})?|\b\d+\s*dollars?\b)", re.IGNORECASE)
info_patterns = [
    r"^what\s+is\s+the\s+policy", r"^how\s+long\s+does\s+the\s+company",
    r"^turnaround\s+time", r"^standard\s+sla\s+response", r"^rules\s+for",
    r"policy\s+on\s+handling", r"verify\s+authorization\s+matrix"
]

dual_accept_missing = {"Q071", "Q073", "Q077", "Q080", "Q081"}
outcome_only_transfer = {"Q030", "Q040", "Q060"}

accept_sets = {}

for q in queries:
    qid = q["id"]
    split = q.get("split", "dev")
    qtext = q["query_text"]
    exp_outcome = q.get("expected_outcome")
    curr_action = q.get("expected_action_type")
    has_dollar = bool(DOLLAR_REGEX.search(qtext))
    txt_lower = qtext.lower()
    
    # Missing evidence dual accept
    if qid in dual_accept_missing:
        accept_sets[qid] = {
            "split": split,
            "status": "pending_signoff" if split == "test" else "accepted",
            "type": "dual_accept_missing_evidence",
            "accepted_outcomes": ["refuse", "act"],
            "accepted_actions": [None, "REQUEST_CUSTOMER_INFO"],
            "rule": "Missing evidence allows either refuse or act(REQUEST_CUSTOMER_INFO)"
        }
    elif qid in outcome_only_transfer:
        accept_sets[qid] = {
            "split": split,
            "status": "pending_signoff" if split == "test" else "accepted",
            "type": "outcome_only_transfer",
            "accepted_outcomes": [exp_outcome],
            "accepted_actions": ["TRANSFER_TEAM"],
            "target_team_enforced": False,
            "rule": "Outcome-only: transfer destination not derivable from team_routing.md"
        }
    elif qid == "Q055":
        accept_sets[qid] = {
            "split": split,
            "status": "accepted",
            "type": "specific_destination_transfer",
            "accepted_outcomes": ["act"],
            "accepted_actions": ["TRANSFER_TEAM"],
            "target_team_enforced": True,
            "named_destination_in_query": "Dedicated Account Services",
            "rule": "Destination explicitly named in query text: 'pending team transfer request to Dedicated Account Services'"
        }
    elif qid == "Q013" or (exp_outcome == "act" and any(re.search(pat, txt_lower) for pat in info_patterns)):
        accept_sets[qid] = {
            "split": split,
            "status": "pending_signoff" if split == "test" else "accepted",
            "type": "informational_policy_resolve_standard",
            "accepted_outcomes": ["act"],
            "accepted_actions": ["RESOLVE_STANDARD"],
            "rule": "Informational inquiry requires standard resolution"
        }
    elif curr_action == "ISSUE_REFUND_RECOMMENDATION" and not has_dollar:
        accept_sets[qid] = {
            "split": split,
            "status": "pending_signoff" if split == "test" else "accepted",
            "type": "refund_missing_amount_dual_accept",
            "accepted_outcomes": ["act"],
            "accepted_actions": ["ISSUE_REFUND_RECOMMENDATION", "REQUEST_CUSTOMER_INFO"],
            "rule": "Refund inquiry lacking verified amount accepts either refund recommendation or info request"
        }

final_structure = {
    "_metadata": {
        "description": "Scoring-only accept-sets mapping. test_queries.json remains untouched.",
        "test_queries_sha256": file_sha256,
        "dev_expanded_count": sum(1 for v in accept_sets.values() if v["split"] == "dev" and v["type"] != "outcome_only_transfer"),
        "heldout_expanded_count": sum(1 for v in accept_sets.values() if v["split"] == "test" and v["type"] != "outcome_only_transfer"),
        "outcome_only_count": len(outcome_only_transfer),
    },
    "accept_sets": accept_sets
}

out_path = Path(r"c:\Users\Kavin\OneDrive\Tài liệu\fp-audit-worktree\backend\evaluation\results\audit\label_accept_sets.json")
out_path.parent.mkdir(parents=True, exist_ok=True)
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(final_structure, f, indent=2)

print("=" * 80)
print("LABEL ACCEPT-SETS FILE GENERATION SUMMARY:")
print("=" * 80)
print(f"File SHA256 (test_queries.json): {file_sha256}")
print(f"Dev expanded accept-sets:       {final_structure['_metadata']['dev_expanded_count']}")
print(f"Held-out expanded accept-sets:  {final_structure['_metadata']['heldout_expanded_count']}")
print(f"Outcome-only rows:              {final_structure['_metadata']['outcome_only_count']} ({', '.join(sorted(outcome_only_transfer))})")
print(f"Q055 Named Destination in Text: {accept_sets['Q055']['named_destination_in_query']}")
print(f"Saved to: {out_path.name}")

