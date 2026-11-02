import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
AUDIT_DIR = ROOT / "backend" / "evaluation" / "results" / "audit"

# Source file of the 14/36 citations
run_file = AUDIT_DIR / "dev24_real_run_25211fc.json"
with open(run_file, "r", encoding="utf-8") as f:
    run_data = json.load(f)
records = run_data["system_b"]

common_headings = {
    "escalation triggers", "sla breach", "repeat contact",
    "refund eligibility criteria", "approval limits",
    "policy definition of query", "data handling and access levels",
    "customer query handling policy", "approval authority matrix",
    "refund policy", "sla policy", "escalation policy",
}

print("=" * 80)
print(f"TASK 2: CITATION SUPPRESSION AUDIT")
print(f"Source file: {run_file.name} (Commit: {run_data.get('commit_hash', '25211fc')})")
print("=" * 80)

total_citations = 0
suppressed_8_words = []

# Evaluate 8-word rule
for r in records:
    qid = r["query_id"]
    cits = r.get("citations", [])
    for c in cits:
        total_citations += 1
        quote = c.get("snippet", "").strip()
        words = quote.split()
        wcount = len(words)
        is_h = bool(re.match(r"^#+\s*", quote) or quote.lower() in common_headings or (wcount <= 4 and not quote.endswith(".")))
        is_short_8 = (wcount < 8)
        
        if is_short_8 or is_h:
            suppressed_8_words.append({
                "query_id": qid,
                "source_type": c.get("source_type"),
                "source_id": c.get("source_id"),
                "chunk_index": c.get("chunk_index"),
                "snippet": quote,
                "word_count": wcount,
                "is_heading": is_h,
            })

print(f"\nTotal citations evaluated: {total_citations}")
print(f"Total citations suppressed under >= 8 words rule: {len(suppressed_8_words)} / {total_citations}")
print("\n--- LIST OF THE 14 SUPPRESSED CITATIONS ---")
header = f"{'Query':<6} | {'Source ID':<32} | {'Words':<5} | {'Heading?':<8} | {'Snippet'}"
print(header)
print("-" * 100)
for idx, s in enumerate(suppressed_8_words, 1):
    snip_preview = s['snippet'][:45] + ("..." if len(s['snippet']) > 45 else "")
    print(f"[{idx:2d}] {s['query_id']:<4} | {s['source_id']:<32} | {s['word_count']:<5} | {str(s['is_heading']):<8} | \"{snip_preview}\"")

# Impact on Query Status: Count how many of the 24 B outputs change status under 8-word rule
print("\n" + "=" * 80)
print("STATUS CHANGE IMPACT ON 24 DEV OUTPUTS UNDER >= 8 WORDS RULE")
print("=" * 80)

def simulate_status_changes(min_words: int):
    status_changes = []
    for r in records:
        qid = r["query_id"]
        orig_status = r.get("status")
        orig_action = r.get("predicted_action")
        orig_outcome = r.get("predicted_outcome")
        cits = r.get("citations", [])
        
        # Count remaining valid citations
        valid_cits = []
        for c in cits:
            quote = c.get("snippet", "").strip()
            words = quote.split()
            wcount = len(words)
            is_h = bool(re.match(r"^#+\s*", quote) or quote.lower() in common_headings or (wcount <= 4 and not quote.endswith(".")))
            if wcount >= min_words and not is_h:
                valid_cits.append(c)
                
        # If recommendation was ready but now 0 valid citations -> downgrades to ABSTAINED (CITATION_INTEGRITY_FAILURE)
        new_status = orig_status
        new_action = orig_action
        new_outcome = orig_outcome
        
        if orig_status in ("RECOMMENDATION_READY", "COMPLETED") and len(valid_cits) == 0:
            new_status = "ABSTAINED"
            new_action = None
            new_outcome = "refuse"
            
        if new_status != orig_status or new_outcome != orig_outcome:
            status_changes.append({
                "query_id": qid,
                "orig_status": orig_status,
                "new_status": new_status,
                "orig_outcome": orig_outcome,
                "new_outcome": new_outcome,
                "orig_cits": len(cits),
                "remaining_cits": len(valid_cits),
            })
    return status_changes

changes_8 = simulate_status_changes(8)
changes_5 = simulate_status_changes(5)

print(f"Queries changing status under >= 8 words rule: {len(changes_8)}")
for c in changes_8:
    print(f"  {c['query_id']}: Status {c['orig_status']} -> {c['new_status']} | Outcome {c['orig_outcome']} -> {c['new_outcome']} (Valid citations: {c['orig_cits']} -> {c['remaining_cits']})")

print(f"\nQueries changing status under >= 5 words rule: {len(changes_5)}")
for c in changes_5:
    print(f"  {c['query_id']}: Status {c['orig_status']} -> {c['new_status']} | Outcome {c['orig_outcome']} -> {c['new_outcome']} (Valid citations: {c['orig_cits']} -> {c['remaining_cits']})")

print("\n" + "=" * 80)
print("PROMPT LINE RECOMMENDATION:")
print("=" * 80)
print('If min_words >= 5 is adopted, add instruction to prompt:')
print('"In \'citations\', quote a full sentence verbatim (at least 5 words). Do not quote headings or isolated phrases."')

