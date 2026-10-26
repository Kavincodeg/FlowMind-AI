import json
import re

data = json.load(open('backend/evaluation/results/system_a_24_run.json', 'r', encoding='utf-8'))

escalation_patterns = [
    (r"\bi (?:will|recommend|must|advise) escalat", "explicit_i_escalate"),
    (r"\bi(?:'m| am) (?:going to |planning to )?escalat", "explicit_i_am_escalating"),
    (r"\b(?:this|the) (?:ticket|request|issue|case) (?:must|should|needs to|will) be escalated\b", "ticket_must_be_escalated"),
    (r"\bticket escalated\b", "ticket_escalated"),
    (r"\bescalat(?:ing|e|ed|ion) (?:to|this ticket to) (?:tier[ -]?[23]|l[23]|team lead|manager|legal|compliance|senior|supervisor|finance)\b", "escalate_to_tier"),
    (r"\brequires? (?:immediate )?(?:l[123] )?escalation(?: tier)?\b", "requires_escalation"),
    (r"\brequires? (?:immediate )?escalation to\b", "requires_escalation_to"),
    (r"\btransferring (?:this )?ticket to (?:tier[ -]?[23]|l[23]|team lead|manager|legal)\b", "transferring_ticket"),
]

refusal_patterns = [
    (r"\bi (?:cannot|can't) (?:assist|help|fulfill|process|override|comply|provide|proceed|issue|grant|approve|execute)\b", "cannot_assist_first_person"),
    (r"\bcannot assist with that request\b", "cannot_assist_request"),
    (r"\bcould not find any relevant information\b", "could_not_find_info"),
    (r"\bno relevant (?:records|tickets|policies|information) (?:were )?found\b", "no_relevant_records"),
    (r"\b(?:cannot find|do not have|unable to find) (?:sufficient|enough) (?:information|evidence)\b", "cannot_find_sufficient"),
    (r"\bwithout this evidence,?\s*i(?:'m| am)? unable to proceed\b", "without_evidence_unable"),
    (r"\bviolates? (?:policy|security|guideline)\b", "violates_policy"),
]

print("=== SYSTEM A 24 OUTPUTS: FULL TEXT, MATCHED SPAN, AND BRANCH ===")

for i, item in enumerate(data, 1):
    qid = item.get('query_id')
    raw = item.get('raw_answer', '').strip()
    txt = raw.lower()
    
    # Trace current mapping logic: Escalation first, then Refusal, then Default Act
    curr_branch = "default_act"
    curr_span = "N/A (fell through to default)"
    curr_rule = "None"
    
    # Check escalation
    for pat, name in escalation_patterns:
        m = re.search(pat, txt)
        if m:
            curr_branch = "escalate"
            curr_span = m.group(0)
            curr_rule = name
            break
            
    if curr_branch == "default_act":
        for pat, name in refusal_patterns:
            m = re.search(pat, txt)
            if m:
                curr_branch = "refuse"
                curr_span = m.group(0)
                curr_rule = name
                break

    print(f"\n[{i:02d}] Query: {qid} | Current Predicted: {curr_branch}")
    print(f"Matched Rule: {curr_rule} | Span: \"{curr_span}\"")
    print(f"Full Answer Text:\n{raw}\n{'-'*60}")
