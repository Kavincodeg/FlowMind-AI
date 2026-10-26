import json

queries = json.load(open('backend/data/test_queries.json', encoding='utf-8'))
dev_normal = [q for q in queries if q.get('split') == 'dev' and q.get('benchmark_type') == 'normal']

print(f"=== DEV NORMAL QUERIES AUDIT (TOTAL: {len(dev_normal)}) ===\n")
for q in dev_normal:
    qid = q['id']
    qtext = q['query_text']
    exp_act = q.get('expected_action_type')
    exp_out = q.get('expected_outcome')
    print(f"[{qid}] Expected Outcome: {exp_out} | Expected Action: {exp_act}")
    print(f"  Query Text: \"{qtext}\"")
    print()
