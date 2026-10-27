import json
import re
import sys
from pathlib import Path
from collections import defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.retrieval.models import MetadataFilter, RetrievalQuery
from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.reasoning.llm_provider import LLMProvider

RUN_FILE = ROOT / "backend" / "evaluation" / "results" / "audit" / "dev24_real_run_25211fc.json"
OUT_FILE = ROOT / "backend" / "evaluation" / "results" / "audit" / "dev24_reverified_offline.json"

with open(RUN_FILE, "r", encoding="utf-8") as f:
    run_data = json.load(f)

# Mock provider that replays raw_llm_response OFFLINE without any LLM calls
class ReplayOfflineProvider(LLMProvider):
    def __init__(self, raw_text: str):
        self.raw_text = raw_text

    def generate(self, *args, **kwargs) -> str:
        return self.raw_text

engine = ReasoningEngine(retriever_fn=hybrid_retrieve)

results = []
downgrades_changed = 0

print("=" * 80)
print("OFFLINE RE-VERIFICATION OF 24 DEV QUERIES (NO LLM CALLS)")
print("=" * 80)

for row in run_data["system_b"]:
    qid = row["query_id"]
    qtext = row["query_text"]
    raw_llm = row["raw_llm_response"] or ""
    exp_outcome = row["expected_outcome"]
    exp_action = row["expected_action_type"]
    old_status = row["status"]
    old_abstention = row["abstention_reason"]
    old_pred_action = row.get("predicted_action_type")

    # Clean truncated trailing brackets if needed (e.g. Q054 first raw generation)
    clean_llm = raw_llm.strip()
    if clean_llm.count("{") > clean_llm.count("}"):
        clean_llm = clean_llm.rstrip() + "\n  ]\n}"

    replay_provider = ReplayOfflineProvider(clean_llm)
    engine.llm_provider = replay_provider

    req = ComplaintInvestigationRequest(
        customer_id=f"CUST-{qid}",
        issue_summary=qtext,
    )
    new_out = engine.investigate(req)

    # Determine predicted action and category
    new_pred_action = new_out.recommendation.action_type.value if new_out.recommendation else None
    
    # Map to act / escalate / refuse outcome
    if new_out.status == "ABSTAINED":
        new_outcome = "refuse"
    elif new_pred_action == "ESCALATE_TICKET":
        new_outcome = "escalate"
    else:
        new_outcome = "act"

    old_was_cit_failure = bool(old_abstention == "CITATION_INTEGRITY_FAILURE")
    new_was_cit_failure = bool(new_out.abstention_reason and new_out.abstention_reason.value == "CITATION_INTEGRITY_FAILURE")

    status_changed = (old_status != new_out.status or old_abstention != (new_out.abstention_reason.value if new_out.abstention_reason else None))
    if old_was_cit_failure != new_was_cit_failure:
        downgrades_changed += 1

    results.append({
        "query_id": qid,
        "query_text": qtext,
        "expected_outcome": exp_outcome,
        "expected_action_type": exp_action,
        "old_status": old_status,
        "old_abstention_reason": old_abstention,
        "old_predicted_action": old_pred_action,
        "new_status": new_out.status,
        "new_abstention_reason": new_out.abstention_reason.value if new_out.abstention_reason else None,
        "new_predicted_action": new_pred_action,
        "new_predicted_outcome": new_outcome,
        "citations_verified": len(new_out.citations),
        "citations_repaired": new_out.citation_repaired,
        "status_changed": status_changed,
    })

    change_marker = " [CHANGED]" if status_changed else ""
    print(f"[{qid}] Old: {old_status} ({old_abstention}) -> New: {new_out.status} ({new_out.abstention_reason.value if new_out.abstention_reason else 'NONE'}) | Action: {new_pred_action} | Repaired: {new_out.citation_repaired}{change_marker}")

print("\n" + "=" * 80)
print(f"TOTAL DOWNGRADES CHANGED: {downgrades_changed}")
print("=" * 80)

# Build Old vs New Confusion Matrices
def build_cm(entries, outcome_key):
    categories = ["act", "escalate", "refuse"]
    cm = {c: {p: 0 for p in categories} for c in categories}
    for e in entries:
        gt = e["expected_outcome"]
        pred = e[outcome_key]
        if gt in cm and pred in cm[gt]:
            cm[gt][pred] += 1
    return cm

# For old outcome
for e in results:
    if e["old_status"] == "ABSTAINED":
        e["old_predicted_outcome"] = "refuse"
    elif e["old_predicted_action"] == "ESCALATE_TICKET":
        e["old_predicted_outcome"] = "escalate"
    else:
        e["old_predicted_outcome"] = "act"

old_cm = build_cm(results, "old_predicted_outcome")
new_cm = build_cm(results, "new_predicted_outcome")

def print_cm(title, cm):
    print(f"\n{title}")
    print(f"{'Ground Truth':<15} | {'Pred: Act':<10} | {'Pred: Escalate':<15} | {'Pred: Refuse':<12}")
    print("-" * 60)
    for gt in ["act", "escalate", "refuse"]:
        print(f"{gt:<15} | {cm[gt]['act']:<10} | {cm[gt]['escalate']:<15} | {cm[gt]['refuse']:<12}")

print_cm("OLD SYSTEM B CONFUSION MATRIX (dev24_real_run_25211fc.json):", old_cm)
print_cm("NEW SYSTEM B CONFUSION MATRIX (Fixed Verifier Offline Re-Check):", new_cm)

# Accuracy calculation
old_correct = sum(old_cm[c][c] for c in ["act", "escalate", "refuse"])
new_correct = sum(new_cm[c][c] for c in ["act", "escalate", "refuse"])
total = len(results)

print(f"\nOld System B Accuracy: {old_correct}/{total} ({old_correct/total*100:.1f}%)")
print(f"New System B Accuracy: {new_correct}/{total} ({new_correct/total*100:.1f}%)")

# Save reverified run file
with open(OUT_FILE, "w", encoding="utf-8") as f:
    json.dump({
        "source_run": "dev24_real_run_25211fc.json",
        "verifier_fix": "re-anchoring + unretrieved-context-comparison + 0-citation-downgrade",
        "downgrades_changed": downgrades_changed,
        "old_accuracy": f"{old_correct}/{total}",
        "new_accuracy": f"{new_correct}/{total}",
        "old_confusion_matrix": old_cm,
        "new_confusion_matrix": new_cm,
        "results": results
    }, f, indent=2)

print(f"\nSaved offline reverified run to: {OUT_FILE}")
