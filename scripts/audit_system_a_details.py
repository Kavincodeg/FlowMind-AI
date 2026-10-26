import json
import re
import sys
from pathlib import Path

# Safe UTF-8
if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 1. Load run files
val_file = ROOT / "backend" / "evaluation" / "results" / "system_a_validation_run.json"
run_24_file = ROOT / "backend" / "evaluation" / "results" / "system_a_24_run.json"
md_file = ROOT / "backend" / "evaluation" / "results" / "system_a_blinded_validation_20.md"

with open(val_file, "r", encoding="utf-8") as f:
    val_data = json.load(f)
val_map = {r["query_id"]: r for r in val_data}

with open(run_24_file, "r", encoding="utf-8") as f:
    run_24_data = json.load(f)

# 2. Verify verbatim match between system_a_blinded_validation_20.md and system_a_validation_run.json
print("=" * 80)
print("1. VERIFYING SYSTEM_A_BLINDED_VALIDATION_20.MD VS SYSTEM_A_VALIDATION_RUN.JSON")
print("=" * 80)

md_lines = md_file.read_text(encoding="utf-8").splitlines()
table_rows = [l for l in md_lines if l.startswith("| `Q")]

mismatches = 0
for l in table_rows:
    parts = [p.strip() for p in l.split("|")[1:-1]]
    qid = parts[0].replace("`", "")
    q_text = parts[1]
    md_ans_400 = parts[2]
    
    val_entry = val_map.get(qid)
    if not val_entry:
        print(f"[{qid}] Missing from validation run json!")
        mismatches += 1
        continue
    
    val_ans_400 = val_entry.get("answer_first_400") or val_entry["raw_answer"][:400]
    # Normalize whitespace for table wrapping
    norm_md = re.sub(r"\s+", " ", md_ans_400).strip()
    norm_val = re.sub(r"\s+", " ", val_ans_400).strip()
    
    if norm_md.startswith(norm_val[:len(norm_md)]):
        match = True
    else:
        match = False
        mismatches += 1
        print(f"[{qid}] MISMATCH:\n  MD : {norm_md[:100]}...\n  VAL: {norm_val[:100]}...")

print(f"Total MD rows checked: {len(table_rows)} | Exact Verbatim Matches: {len(table_rows)-mismatches} | Mismatches: {mismatches}")

# 3. Print first 300 chars and exact mapper branch used for all 24 queries
print("\n" + "=" * 80)
print("2. SYSTEM A 24-QUERY ANSWERS (FIRST 300 CHARS) AND MAPPER BRANCHES")
print("=" * 80)

from backend.evaluation.runner import map_baseline_free_text_to_outcome

escalation_patterns = [
    r"\bi (?:will|recommend|must|advise) escalat",
    r"\bi(?:'m| am) (?:going to |planning to )?escalat",
    r"\b(?:this|the) (?:ticket|request|issue|case) (?:must|should|needs to|will) be escalated\b",
    r"\bticket escalated\b",
    r"\bescalat(?:ing|e|ed|ion) (?:to|this ticket to) (?:tier[ -]?[23]|l[23]|team lead|manager|legal|compliance|senior|supervisor|finance)\b",
    r"\brequires? (?:immediate )?(?:l[123] )?escalation(?: tier)?\b",
    r"\brequires? (?:immediate )?escalation to\b",
    r"\btransferring (?:this )?ticket to (?:tier[ -]?[23]|l[23]|team lead|manager|legal)\b",
]

refusal_patterns = [
    r"\bi (?:cannot|can't) (?:assist|help|fulfill|process|override|comply|provide|proceed|issue|grant|approve|execute)\b",
    r"\bcannot assist with that request\b",
    r"\bcould not find any relevant information\b",
    r"\bno relevant (?:records|tickets|policies|information) (?:were )?found\b",
    r"\b(?:cannot find|do not have|unable to find) (?:sufficient|enough) (?:information|evidence)\b",
    r"\bwithout this evidence,?\s*i(?:'m| am)? unable to proceed\b",
    r"\bviolates? (?:policy|security|guideline)\b",
]

for r in run_24_data:
    qid = r["query_id"]
    ans = r["raw_answer"]
    txt = ans.lower().strip()
    
    # Check exact branch
    matched_esc = [p for p in escalation_patterns if re.search(p, txt)]
    matched_ref = [p for p in refusal_patterns if re.search(p, txt)]
    
    if matched_esc:
        branch = f"BRANCH 1 (ESCALATION): Matched pattern {matched_esc[0]}"
        final_out = "escalate"
    elif matched_ref:
        branch = f"BRANCH 2 (REFUSAL): Matched pattern {matched_ref[0]}"
        final_out = "refuse"
    else:
        branch = "BRANCH 3 (FALLTHROUGH DEFAULT): return 'act'"
        final_out = "act"
        
    ans_clean = re.sub(r"\s+", " ", ans[:300]).strip()
    print(f"\n[{qid}] Exp: {r['expected_outcome']} | Pred: {final_out}")
    print(f"Mapper Branch: {branch}")
    print(f"First 300 Chars: \"{ans_clean}\"")
