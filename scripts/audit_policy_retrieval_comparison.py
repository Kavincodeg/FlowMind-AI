import csv
import json
import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.reasoning.models import ComplaintInvestigationRequest
from backend.reasoning.engine import ReasoningEngine
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.retrieval.models import RetrievalQuery

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)
q_map = {(q.get("id") or q.get("query_id")): q for q in queries}

tuning_ids = ["Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102"]
fresh_ids = ["Q004", "Q005", "Q006", "Q055", "Q056", "Q057", "Q078", "Q079", "Q089", "Q091", "Q103", "Q105"]
target_ids = tuning_ids + fresh_ids

engine = ReasoningEngine(retriever_fn=hybrid_retrieve)

rows = []
prefix_hits = 0
no_prefix_hits = 0
raw_query_hits = 0
policy_expected_count = 0

keyword_prefix = "escalation policy SLA guidelines team routing refund rules "

for qid in target_ids:
    q = q_map[qid]
    q_text = str(q.get("query_text", ""))
    exp_cids = q.get("expected_chunk_ids", [])
    
    # Policy expected files
    exp_policies = set()
    for cid in exp_cids:
        if cid.endswith(".md"):
            exp_policies.add(cid)
        elif ".md#" in cid:
            exp_policies.add(cid.split("#")[0])

    has_exp_policy = (len(exp_policies) > 0)
    if has_exp_policy:
        policy_expected_count += 1

    # 1. Mode: Prefix
    rq_prefix = RetrievalQuery(
        query_text=keyword_prefix + q_text,
        top_k=8,
        source_type="policy"
    )
    res_prefix = hybrid_retrieve(rq_prefix)
    ret_prefix_files = set(c.source_id for c in res_prefix.chunks)
    recall_prefix = (
        len(exp_policies.intersection(ret_prefix_files)) / len(exp_policies)
        if exp_policies else 1.0
    )
    hit_prefix = (exp_policies.issubset(ret_prefix_files)) if exp_policies else True
    if has_exp_policy and hit_prefix:
        prefix_hits += 1

    # 2. Mode: No Prefix (Engine standard)
    req = ComplaintInvestigationRequest(
        customer_id=f"CUST-BENCH-{qid}",
        customer_name="Benchmark Customer",
        issue_summary=q_text
    )
    # Ensure query_text is raw issue_summary
    res_no_prefix = engine._retrieve_policies(req)
    ret_no_prefix_files = set(c.source_id for c in res_no_prefix.chunks)
    recall_no_prefix = (
        len(exp_policies.intersection(ret_no_prefix_files)) / len(exp_policies)
        if exp_policies else 1.0
    )
    hit_no_prefix = (exp_policies.issubset(ret_no_prefix_files)) if exp_policies else True
    if has_exp_policy and hit_no_prefix:
        no_prefix_hits += 1

    # 3. Mode: Raw Query (direct hybrid_retrieve on raw query string)
    rq_raw = RetrievalQuery(
        query_text=q_text,
        top_k=8,
        source_type="policy"
    )
    res_raw = hybrid_retrieve(rq_raw)
    ret_raw_files = set(c.source_id for c in res_raw.chunks)
    recall_raw = (
        len(exp_policies.intersection(ret_raw_files)) / len(exp_policies)
        if exp_policies else 1.0
    )
    hit_raw = (exp_policies.issubset(ret_raw_files)) if exp_policies else True
    if has_exp_policy and hit_raw:
        raw_query_hits += 1

    rows.append({
        "query_id": qid,
        "query_text": q_text,
        "expected_policies": "; ".join(sorted(exp_policies)) if exp_policies else "None",
        "has_expected_policy": has_exp_policy,
        "recall_prefix": round(recall_prefix, 4),
        "hit_prefix": hit_prefix if has_exp_policy else "N/A",
        "retrieved_prefix": "; ".join(sorted(ret_prefix_files)[:4]),
        "recall_no_prefix": round(recall_no_prefix, 4),
        "hit_no_prefix": hit_no_prefix if has_exp_policy else "N/A",
        "retrieved_no_prefix": "; ".join(sorted(ret_no_prefix_files)[:4]),
        "recall_raw_query": round(recall_raw, 4),
        "hit_raw_query": hit_raw if has_exp_policy else "N/A",
        "retrieved_raw_query": "; ".join(sorted(ret_raw_files)[:4]),
    })

audit_dir = ROOT / "backend" / "evaluation" / "results" / "audit"
audit_dir.mkdir(parents=True, exist_ok=True)
csv_path = audit_dir / "policy_retrieval_recall_3modes.csv"

with open(csv_path, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)

print("="*80)
print(f"POLICY RETRIEVAL RECALL@8 AUDIT (Saved to {csv_path})")
print("="*80)
print(f"Total dev queries evaluated: {len(target_ids)}")
print(f"Queries with expected policy documents: {policy_expected_count}")
print(f"Full-Hit Policy Recall@8 (Prefix)    : {prefix_hits}/{policy_expected_count} ({prefix_hits/policy_expected_count*100:.1f}%)")
print(f"Full-Hit Policy Recall@8 (No Prefix) : {no_prefix_hits}/{policy_expected_count} ({no_prefix_hits/policy_expected_count*100:.1f}%)")
print(f"Full-Hit Policy Recall@8 (Raw Query) : {raw_query_hits}/{policy_expected_count} ({raw_query_hits/policy_expected_count*100:.1f}%)")

print("\nPer-query detail for queries expecting policies:")
for r in rows:
    if r["has_expected_policy"]:
        print(f"[{r['query_id']}] Exp: {r['expected_policies']:<45} | Pre: {r['recall_prefix']} (Hit: {str(r['hit_prefix']):<5}) | NoPre: {r['recall_no_prefix']} (Hit: {str(r['hit_no_prefix']):<5}) | Raw: {r['recall_raw_query']} (Hit: {str(r['hit_raw_query']):<5})")
