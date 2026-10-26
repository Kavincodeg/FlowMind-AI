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

for f in sorted(run_files):
    fname = os.path.basename(f)
    try:
        d = json.load(open(f, 'r', encoding='utf-8'))
    except Exception:
        continue

    # Case 1: per_query_results dict list
    if isinstance(d, dict) and 'per_query_results' in d:
        for item in d['per_query_results']:
            qid = item.get('query_id')
            b = item.get('systems', {}).get('System_B', {})
            raw = b.get('raw_answer', '')
            pred_act = b.get('predicted_action')
            pred_out = b.get('predicted_outcome')
            exp_out = item.get('expected_outcome')
            exp_act = item.get('expected_action')
            
            # Look for action_type in raw
            m = re.search(r'"action_type"\s*:\s*"([^"]+)"', raw)
            if m:
                raw_act = m.group(1)
                if raw_act not in valid_actions:
                    coerced = (pred_act == 'ESCALATE_TICKET' or pred_out == 'escalate')
                    coerced_details.append({
                        'file': fname,
                        'query_id': qid,
                        'raw_action_type': raw_act,
                        'predicted_action': pred_act,
                        'predicted_outcome': pred_out,
                        'expected_outcome': exp_out,
                        'expected_action': exp_act,
                        'was_coerced': coerced
                    })
                    if coerced:
                        total_coerced += 1

    # Case 2: list of dicts (e.g. eval_fresh_dev_old_prompt_results.json, eval_alternative_*.json)
    elif isinstance(d, list):
        for item in d:
            if not isinstance(item, dict):
                continue
            qid = item.get('id') or item.get('query_id')
            pred_act = item.get('predicted_action')
            pred_out = item.get('predicted_outcome')
            exp_out = item.get('expected_outcome')
            exp_act = item.get('expected_action_type')
            raw = item.get('raw_answer') or item.get('raw_response') or ''
            
            m = re.search(r'"action_type"\s*:\s*"([^"]+)"', raw)
            if m:
                raw_act = m.group(1)
                if raw_act not in valid_actions:
                    coerced = (pred_act == 'ESCALATE_TICKET' or pred_out == 'escalate')
                    coerced_details.append({
                        'file': fname,
                        'query_id': qid,
                        'raw_action_type': raw_act,
                        'predicted_action': pred_act,
                        'predicted_outcome': pred_out,
                        'expected_outcome': exp_out,
                        'expected_action': exp_act,
                        'was_coerced': coerced
                    })
                    if coerced:
                        total_coerced += 1

    # Case 3: dict with 'per_query' key (e.g. eval_direct_*.json)
    elif isinstance(d, dict) and 'per_query' in d:
        pq_items = d['per_query'].items() if isinstance(d['per_query'], dict) else enumerate(d['per_query'])
        for qid_or_idx, pdata in pq_items:
            if not isinstance(pdata, dict):
                continue
            qid = pdata.get('id') or pdata.get('query_id') or str(qid_or_idx)
            pred_out = pdata.get('predicted_outcome')
            exp_out = pdata.get('expected_outcome')
            exp_act = pdata.get('expected_action_type')
            raw = pdata.get('raw_response') or pdata.get('raw_answer') or ''
            m = re.search(r'"action_type"\s*:\s*"([^"]+)"', raw)
            if m:
                raw_act = m.group(1)
                if raw_act not in valid_actions:
                    coerced = (pred_act == 'ESCALATE_TICKET' or pred_out == 'escalate')
                    coerced_details.append({
                        'file': fname,
                        'query_id': qid,
                        'raw_action_type': raw_act,
                        'predicted_action': pred_act,
                        'predicted_outcome': pred_out,
                        'expected_outcome': exp_out,
                        'expected_action': exp_act,
                        'was_coerced': coerced
                    })
                    if coerced:
                        total_coerced += 1

print(f"Total invalid action_type instances found: {len(coerced_details)}")
print(f"Total coerced to ESCALATE_TICKET: {total_coerced}")
for item in coerced_details:
    print(item)
