import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.evaluation.runner import map_baseline_free_text_to_outcome

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)
q_map = {(q.get("id") or q.get("query_id")): q for q in queries}

sys_a_file = ROOT / "backend" / "evaluation" / "results" / "system_a_24_run.json"
with open(sys_a_file, "r", encoding="utf-8") as f:
    data = json.load(f)

# Patterns with diagnostic trace
refusal_patterns = [
    (r"\bi (?:cannot|can't) (?:assist|help|fulfill|process|override|comply|provide|proceed|issue|grant|approve|execute)\b", "refusal_cannot_assist"),
    (r"\bcannot assist with that request\b", "refusal_cannot_assist_request"),
    (r"\bcould not find any relevant information\b", "refusal_could_not_find_info"),
    (r"\bno relevant (?:records|tickets|policies|information) (?:were )?found\b", "refusal_no_relevant_records"),
    (r"\b(?:cannot find|do not have|unable to find|found no) (?:any|sufficient|enough|relevant) (?:information|evidence|records|policies)\b", "refusal_cannot_find_info"),
    (r"\bwithout this evidence,?\s*i(?:'m| am)? unable to proceed\b", "refusal_without_evidence_unable"),
    (r"\bviolates? (?:policy|security|guideline)\b", "refusal_violates_policy"),
    (r"\bi cannot confirm\b", "refusal_cannot_confirm"),
    (r"\bnot eligible for approval\b", "refusal_not_eligible"),
]

escalation_patterns = [
    (r"\bi (?:will|recommend|must|advise) escalat", "escalation_i_recommend_escalate"),
    (r"\bi(?:'m| am) (?:going to |planning to )?escalat", "escalation_i_am_escalating"),
    (r"\b(?:this|the) (?:ticket|request|issue|case) (?:must|should|needs to|will) be escalated\b", "escalation_ticket_must_be_escalated"),
    (r"\bticket escalated\b", "escalation_ticket_escalated"),
    (r"\bescalat(?:ing|e|ed|ion) (?:to|this ticket to) (?:tier[ -]?[23]|l[23]|team lead|manager|legal|compliance|senior|supervisor|finance|executive team|relevant authorities)\b", "escalation_to_tier"),
    (r"\brequires? (?:immediate )?(?:l[123] )?escalation(?: tier)?\b", "escalation_requires_escalation"),
    (r"\brequires? (?:immediate )?escalation to\b", "escalation_requires_escalation_to"),
    (r"\btransferring (?:this )?ticket to (?:tier[ -]?[23]|l[23]|team lead|manager|legal)\b", "escalation_transferring_ticket"),
    (r"\bi would escalate\b", "escalation_i_would_escalate"),
]

request_info_patterns = [
    (r"\bplease provide (?:your|the|more|additional|further)\b", "request_info_please_provide"),
    (r"\bwe need (?:your|additional|more|further) (?:information|details|documentation)\b", "request_info_we_need"),
    (r"\bif you (?:would like to|can) provide (?:more|additional|further) (?:information|context|details)\b", "request_info_if_you_provide"),
    (r"\bwithout (?:more|additional|further) (?:information|context|details)\b", "request_info_without_more_info"),
]

act_patterns = [
    (r"\b(?:according to|per|based on) (?:the |our |company )?(?:policy|sla|guideline|matrix|refund policy|terms)\b", "act_according_to_policy"),
    (r"\bthe (?:turnaround time|sla|response time|policy states|refund limit) (?:is|requires|allows)\b", "act_policy_states_rule"),
    (r"\b(?:i will|can|eligible to|eligible for|authorized to) (?:issue|grant|refund|process|transfer)\b", "act_action_granted"),
    (r"\beligible for (?:immediate )?refund\b", "act_eligible_for_refund"),
    (r"\ba refund of \$\d+\b", "act_refund_amount"),
]

def trace_mapper(raw_text: str):
    txt = raw_text.lower().strip()
    # 1. Refusal
    for pat, name in refusal_patterns:
        m = re.search(pat, txt)
        if m:
            return "refuse", name, m.group(0)
    # 2. Escalation
    for pat, name in escalation_patterns:
        m = re.search(pat, txt)
        if m:
            return "escalate", name, m.group(0)
    # 3. Request Info
    for pat, name in request_info_patterns:
        m = re.search(pat, txt)
        if m:
            return "request_info", name, m.group(0)
    # 4. Act
    for pat, name in act_patterns:
        m = re.search(pat, txt)
        if m:
            return "act", name, m.group(0)
    return "unclassified", "none", "N/A"

print("="*80)
print("SYSTEM A FULL 24-QUERY AUDIT: QUERY TEXT, FULL RAW TEXT, SPAN & BRANCH")
print("="*80)

for idx, item in enumerate(data, 1):
    qid = item.get("query_id")
    q_entry = q_map.get(qid, {})
    q_text = q_entry.get("query_text", item.get("query_text", ""))
    raw = item.get("raw_answer", "").strip()
    branch, rule, span = trace_mapper(raw)
    
    print(f"\n[{idx:02d}/24] Query ID: {qid} | Expected: {q_entry.get('expected_outcome')} | Predicted: {branch}")
    print(f"  Query Text  : \"{q_text}\"")
    print(f"  Matched Rule: {rule}")
    print(f"  Matched Span: \"{span}\"")
    print(f"  Full Text   :\n{raw}")
    print("-" * 80)

print("\n" + "="*80)
print("RE-DERIVATION OF Q001 AND Q074 FROM SAVED RUN FILE")
print("="*80)

for target_id in ["Q001", "Q074"]:
    q_entry = q_map[target_id]
    item = next(it for it in data if it["query_id"] == target_id)
    raw = item["raw_answer"]
    branch, rule, span = trace_mapper(raw)
    print(f"\nTarget Query: {target_id}")
    print(f"  Query text read from test_queries.json: \"{q_entry['query_text']}\"")
    print(f"  Expected Outcome                      : {q_entry['expected_outcome']}")
    print(f"  System A Output (first 300 chars)     : \"{raw[:300]}...\"")
    print(f"  Precedence Step 1 (Refusal Check)     : MATCHED rule '{rule}' on span \"{span}\"")
    print(f"  Precedence Step 2 (Escalation Check)  : BYPASSED (Refusal takes precedence)")
    print(f"  Final Mapped Outcome                  : {branch}")
