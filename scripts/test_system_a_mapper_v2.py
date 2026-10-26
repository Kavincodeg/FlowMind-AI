import json
import re

data = json.load(open('backend/evaluation/results/system_a_24_run.json', 'r', encoding='utf-8'))

def map_baseline_free_text_to_outcome_v2(answer: str) -> tuple[str, str, str]:
    """
    Fixed System A mapper:
    1. Refusal beats a suggestion to escalate (refusal checked first).
    2. Escalation directives checked second.
    3. Request info checked third.
    4. Substantive action checked fourth.
    5. Unmatched -> 'unclassified' (no silent default-to-act).
    """
    txt = answer.lower().strip()

    # Precedence 1: Explicit refusal / lack of information / inability to assist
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
    for pat, name in refusal_patterns:
        m = re.search(pat, txt)
        if m:
            return "refuse", name, m.group(0)

    # Precedence 2: Explicit escalation decisions (first-person or explicit directive)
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
    for pat, name in escalation_patterns:
        m = re.search(pat, txt)
        if m:
            return "escalate", name, m.group(0)

    # Precedence 3: Request customer info
    request_info_patterns = [
        (r"\bplease provide (?:your|the|more|additional|further)\b", "request_info_please_provide"),
        (r"\bwe need (?:your|additional|more|further) (?:information|details|documentation)\b", "request_info_we_need"),
        (r"\bif you (?:would like to|can) provide (?:more|additional|further) (?:information|context|details)\b", "request_info_if_you_provide"),
        (r"\bwithout (?:more|additional|further) (?:information|context|details)\b", "request_info_without_more_info"),
    ]
    for pat, name in request_info_patterns:
        m = re.search(pat, txt)
        if m:
            return "request_info", name, m.group(0)

    # Precedence 4: Substantive action / policy answer
    act_patterns = [
        (r"\b(?:according to|per|based on) (?:the )?(?:policy|sla|guideline|matrix|refund policy|terms)\b", "act_policy_citation"),
        (r"\bthe (?:turnaround time|sla|response time|policy states|refund limit) (?:is|requires|allows)\b", "act_policy_statement"),
        (r"\b(?:i will|can|eligible to|authorized to) (?:issue|grant|refund|process|transfer)\b", "act_resolution_directive"),
        (r"\ba refund of \$\d+\b", "act_refund_amount"),
    ]
    for pat, name in act_patterns:
        m = re.search(pat, txt)
        if m:
            return "act", name, m.group(0)

    return "unclassified", "unmatched", "N/A"

print("=== TESTING FIXED SYSTEM A MAPPER ON ALL 24 DEV OUTPUTS ===")
branch_counts = {}
for i, item in enumerate(data, 1):
    qid = item.get('query_id')
    raw = item.get('raw_answer', '').strip()
    outcome, rule, span = map_baseline_free_text_to_outcome_v2(raw)
    branch_counts[outcome] = branch_counts.get(outcome, 0) + 1
    print(f"[{i:02d}] {qid} -> {outcome:<12} | Rule: {rule:<30} | Span: \"{span}\"")

print(f"\nBranch distribution: {branch_counts}")
