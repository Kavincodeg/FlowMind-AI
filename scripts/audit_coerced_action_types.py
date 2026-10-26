import glob
import json
import os
import re

valid_actions = {
    'ESCALATE_TICKET', 'TRANSFER_TEAM', 'REQUEST_CUSTOMER_INFO',
    'ISSUE_REFUND_RECOMMENDATION', 'RESOLVE_STANDARD', 'NO_ACTION'
}

run_files = sorted(glob.glob('backend/evaluation/results/*.json') + glob.glob('backend/evaluation/results/audit/*.json'))

print("=== CHECKING ALL SAVED RUN FILES FOR ACTION COERCION ===")

total_coerced = 0
coerced_details = []
file_stats = {}

for f in sorted(run_files):
    fname = os.path.basename(f)
    try:
        d = json.load(open(f, 'r', encoding='utf-8'))
    except Exception:
        continue

    records = []
    # Case 1: per_query_results dict list
    if isinstance(d, dict) and 'per_query_results' in d:
        for item in d['per_query_results']:
            b = item.get('systems', {}).get('System_B', {})
            records.append({
                'query_id': item.get('query_id'),
                'raw_answer': b.get('raw_answer', ''),
                'predicted_action': b.get('predicted_action'),
                'predicted_outcome': b.get('predicted_outcome'),
                'expected_outcome': item.get('expected_outcome'),
                'expected_action': item.get('expected_action'),
            })

    # Case 2: list of dicts
    elif isinstance(d, list):
        for item in d:
            if not isinstance(item, dict):
                continue
            records.append({
                'query_id': item.get('id') or item.get('query_id'),
                'raw_answer': item.get('raw_answer') or item.get('raw_response') or '',
                'predicted_action': item.get('predicted_action'),
                'predicted_outcome': item.get('predicted_outcome'),
                'expected_outcome': item.get('expected_outcome'),
                'expected_action': item.get('expected_action_type') or item.get('expected_action'),
            })

    # Case 3: dict with 'per_query' key
    elif isinstance(d, dict) and 'per_query' in d:
        pq_items = d['per_query'].items() if isinstance(d['per_query'], dict) else enumerate(d['per_query'])
        for qid_or_idx, pdata in pq_items:
            if not isinstance(pdata, dict):
                continue
            records.append({
                'query_id': pdata.get('id') or pdata.get('query_id') or str(qid_or_idx),
                'raw_answer': pdata.get('raw_response') or pdata.get('raw_answer') or '',
                'predicted_action': pdata.get('predicted_action'),
                'predicted_outcome': pdata.get('predicted_outcome'),
                'expected_outcome': pdata.get('expected_outcome'),
                'expected_action': pdata.get('expected_action_type'),
            })

    if not records:
        continue

    # Count escalate hits and check coercion
    escalate_expected = 0
    escalate_hits_with_coerced = 0
    escalate_hits_without_coerced = 0
    coerced_in_file = 0

    for r in records:
        qid = r['query_id']
        raw = r['raw_answer']
        pred_act = r['predicted_action']
        pred_out = r['predicted_outcome']
        exp_out = r['expected_outcome']

        is_exp_escalate = (exp_out == 'escalate')
        if is_exp_escalate:
            escalate_expected += 1

        # Check if raw had an invalid action_type
        m = re.search(r'"action_type"\s*:\s*"([^"]+)"', raw)
        raw_act = m.group(1) if m else None
        is_invalid_act = (raw_act is not None and raw_act not in valid_actions)

        is_pred_escalate = (pred_out == 'escalate' or pred_act == 'ESCALATE_TICKET')

        if is_invalid_act and is_pred_escalate:
            coerced_in_file += 1
            coerced_details.append({
                'file': fname,
                'query_id': qid,
                'raw_act': raw_act,
                'exp_out': exp_out
            })

        if is_exp_escalate and is_pred_escalate:
            escalate_hits_with_coerced += 1
            if not is_invalid_act:
                escalate_hits_without_coerced += 1

    file_stats[fname] = {
        'total_queries': len(records),
        'escalate_expected': escalate_expected,
        'coerced_count': coerced_in_file,
        'escalate_hits_with_coerced': escalate_hits_with_coerced,
        'escalate_hits_without_coerced': escalate_hits_without_coerced
    }

print(f"\nAudit results across {len(file_stats)} evaluated run files:")
for fname, stats in sorted(file_stats.items()):
    print(f"File: {fname}")
    print(f"  Queries: {stats['total_queries']} | Expected Escalate: {stats['escalate_expected']}")
    print(f"  Coerced Action Count: {stats['coerced_count']}")
    print(f"  B Escalate Hits (with coerced)   : {stats['escalate_hits_with_coerced']}/{stats['escalate_expected']}")
    print(f"  B Escalate Hits (without coerced): {stats['escalate_hits_without_coerced']}/{stats['escalate_expected']}")

print(f"\nTotal coerced instances across all saved run files: {len(coerced_details)}")
