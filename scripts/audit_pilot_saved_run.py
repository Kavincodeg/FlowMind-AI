import json

path = 'backend/evaluation/results/eval_direct_tuning_llama3_1.json'
with open(path, 'r', encoding='utf-8') as f:
    data = json.load(f)

print(f'=== AUDIT OF 12 PILOT QUERIES FROM {path} ===')
for item in data['per_query']:
    qid = item['query_id']
    btype = item['benchmark_type']
    qtext = item['query_text']
    cited = item.get('cited_chunks', [])
    status = item['status']
    reason = item.get('abstention_reason')
    pred = item.get('predicted_outcome')
    print(f"Query {qid} ({btype}):")
    print(f"  Text: {qtext}")
    print(f"  Status: {status} | Reason: {reason} | Outcome: {pred}")
    print(f"  Cited Chunks: {cited}")
    print("  Rationale: " + item.get("rationale", "")[:160] + "...")
    print()
