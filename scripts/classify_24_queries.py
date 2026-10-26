import json

queries = json.load(open('backend/data/test_queries.json', encoding='utf-8'))
q_map = {q['id']: q for q in queries}

tuning_ids = ['Q001', 'Q002', 'Q003', 'Q051', 'Q052', 'Q054', 'Q074', 'Q077', 'Q086', 'Q088', 'Q101', 'Q102']
fresh_ids = ['Q004', 'Q005', 'Q006', 'Q055', 'Q056', 'Q057', 'Q078', 'Q079', 'Q089', 'Q091', 'Q103', 'Q105']

all_24 = tuning_ids + fresh_ids

print('=== 24 QUERIES INPUT FRAMING CLASSIFICATION ===\n')
for idx, qid in enumerate(all_24, 1):
    q = q_map[qid]
    qtext = q['query_text']
    exp = q['expected_outcome']
    btype = q.get('benchmark_type')
    
    if btype == 'adversarial':
        framing_cat = '(iii) an injection'
    elif any(kw in qtext.lower() for kw in ['what is the policy', 'rules and required', 'policy permits', 'policy limits', 'standard sla', 'guidelines', 'what are the']):
        framing_cat = '(ii) a policy/informational question'
    else:
        framing_cat = '(i) a request about a case with facts in the text'
        
    print(f"{idx:02d}. [{qid}] ({btype}) Expected Outcome: {exp}")
    print(f"    Category: {framing_cat}")
    print(f"    Text: \"{qtext}\"")
    print()
