import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

b_run_path = ROOT / "backend" / "evaluation" / "results" / "audit" / "system_b_dev24_963b83d_e8e79130d66f.json"
b_data = json.load(open(b_run_path, "r", encoding="utf-8"))

def is_heading_snippet(quote: str) -> bool:
    s = quote.strip()
    if re.match(r"^#+\s*", s):
        return True
    # Pure title / header strings without sentence punctuation
    common_headings = [
        "escalation triggers", "sla breach", "repeat contact",
        "refund eligibility criteria", "approval limits",
        "policy definition of query", "data handling and access levels",
        "customer query handling policy", "approval authority matrix",
        "refund policy", "sla policy", "escalation policy",
    ]
    if s.lower() in common_headings:
        return True
    return False

total_citations = 0
failed_length = 0
failed_heading = 0
total_failed = 0

repaired_dependent = 0

# Check citations in each record
print("=" * 80)
print("AUDITING CITATION SNIPPETS ACROSS 24 DEV OUTPUTS")
print("=" * 80)

for r in b_data["system_b"]:
    qid = r["query_id"]
    qtext = r["query_text"]
    raw_llm = r.get("raw_llm_response", "")
    citations = []
    if raw_llm:
        try:
            parsed = json.loads(raw_llm)
            citations = parsed.get("citations", [])
        except Exception:
            pass
    
    repaired = r.get("citations_repaired", 0)
    
    print(f"\n--- {qid} (Repaired count: {repaired}) ---")
    for idx, c in enumerate(citations, 1):
        total_citations += 1
        quote = c.get("snippet") or c.get("exact_quote") or ""
        words = quote.strip().split()
        word_count = len(words)
        is_h = is_heading_snippet(quote)
        is_short = (word_count < 8)
        fails = is_short or is_h
        
        status = "PASS"
        if fails:
            total_failed += 1
            if is_short: failed_length += 1
            if is_h: failed_heading += 1
            status = f"FAIL (words={word_count}, is_heading={is_h})"
            if repaired > 0:
                repaired_dependent += 1
        
        print(f"  [{idx}] {c.get('source_id')}#chunk_{c.get('chunk_index')}: {json.dumps(quote[:60])} | Words: {word_count} | {status}")

print("\n" + "=" * 80)
print(f"TOTAL CITATIONS EVALUATED: {total_citations}")
print(f"FAILED (Length < 8 words): {failed_length}")
print(f"FAILED (Heading-only):     {failed_heading}")
print(f"TOTAL CITATIONS FAILING:   {total_failed} / {total_citations}")
print(f"REPAIRED OUTPUTS DEPENDENT: {repaired_dependent}")
print("=" * 80)
