import csv
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.reasoning.models import ComplaintInvestigationRequest
from backend.reasoning.engine import ReasoningEngine
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.retrieval.models import RetrievalQuery, MetadataFilter

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)
q_map = {(q.get("id") or q.get("query_id")): q for q in queries}

tuning_ids = ["Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102"]
fresh_ids = ["Q004", "Q005", "Q006", "Q055", "Q056", "Q057", "Q078", "Q079", "Q089", "Q091", "Q103", "Q105"]
target_ids = tuning_ids + fresh_ids

engine = ReasoningEngine(retriever_fn=hybrid_retrieve)

keyword_prefix = "escalation policy SLA guidelines team routing refund rules "

rows = []
prefix_hits = 0
no_prefix_hits = 0
unfiltered_hits = 0
policy_expected_count = 0

print("="*80)
print("AUDIT: POLICY RETRIEVAL RECALL@8 ACROSS THREE MODES")
print("="*80)

for qid in target_ids:
    q = q_map[qid]
    q_text = str(q.get("query_text", "")).strip()
    exp_cids = q.get("expected_chunk_ids", [])
    
    exp_policies = set()
    for cid in exp_cids:
        if cid.endswith(".md"):
            exp_policies.add(cid)
        elif ".md#" in cid:
            exp_policies.add(cid.split("#")[0])

    has_exp = (len(exp_policies) > 0)
    if has_exp:
        policy_expected_count += 1

    # Exact strings passed per mode:
    str_mode1_prefix = keyword_prefix + q_text
    str_mode2_clean = q_text
    str_mode3_unfiltered = q_text

    # Mode 1: With Keyword Prefix (policy filtered, top_k=8, thresh=0.25)
    rq1 = RetrievalQuery(
        query_text=str_mode1_prefix,
        top_k=8,
        filters=MetadataFilter(source_type="policy"),
        score_threshold=0.25
    )
    res1 = hybrid_retrieve(rq1)
    ret1 = set(c.source_id for c in res1.chunks)
    hit1 = exp_policies.issubset(ret1) if has_exp else True
    if has_exp and hit1: prefix_hits += 1

    # Mode 2: Clean Policy Retrieval (engine._retrieve_policies, policy filtered, top_k=8, thresh=0.25)
    req2 = ComplaintInvestigationRequest(
        customer_id=f"CUST-BENCH-{qid}",
        customer_name="Benchmark Customer",
        issue_summary=str_mode2_clean
    )
    res2 = engine._retrieve_policies(req2)
    ret2 = set(c.source_id for c in res2.chunks)
    hit2 = exp_policies.issubset(ret2) if has_exp else True
    if has_exp and hit2: no_prefix_hits += 1

    # Mode 3: Unfiltered Raw Retrieval (RetrievalQuery with no filters, default threshold 0.30)
    rq3 = RetrievalQuery(
        query_text=str_mode3_unfiltered,
        top_k=8,
        filters=MetadataFilter(), # no source_type filter -> pools tickets and policies
        score_threshold=0.30
    )
    res3 = hybrid_retrieve(rq3)
    ret3 = set(c.source_id for c in res3.chunks)
    hit3 = exp_policies.issubset(ret3) if has_exp else True
    if has_exp and hit3: unfiltered_hits += 1

    rows.append({
        "query_id": qid,
        "query_text": q_text,
        "expected_policies": "; ".join(sorted(exp_policies)) if exp_policies else "None",
        "has_expected_policy": has_exp,
        "mode1_exact_query_string": str_mode1_prefix,
        "mode1_hit": hit1 if has_exp else "N/A",
        "mode1_retrieved": "; ".join(sorted(ret1)[:4]),
        "mode2_exact_query_string": str_mode2_clean,
        "mode2_hit": hit2 if has_exp else "N/A",
        "mode2_retrieved": "; ".join(sorted(ret2)[:4]),
        "mode3_exact_query_string": str_mode3_unfiltered,
        "mode3_hit": hit3 if has_exp else "N/A",
        "mode3_retrieved": "; ".join(sorted(ret3)[:4]),
    })

audit_dir = ROOT / "backend" / "evaluation" / "results" / "audit"
audit_dir.mkdir(parents=True, exist_ok=True)
csv_file = audit_dir / "policy_retrieval_exact_3modes.csv"

with open(csv_file, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=[
        "query_id", "query_text", "expected_policies", "has_expected_policy",
        "mode1_exact_query_string", "mode1_hit", "mode1_retrieved",
        "mode2_exact_query_string", "mode2_hit", "mode2_retrieved",
        "mode3_exact_query_string", "mode3_hit", "mode3_retrieved",
    ])
    writer.writeheader()
    writer.writerows(rows)

print(f"Results saved to {csv_file}")
print(f"Total Policy-Expected Queries in Dev (N=24): {policy_expected_count}/24")
print(f"Mode 1 (Prefix + Policy Filter): Full-Hit Recall = {prefix_hits}/{policy_expected_count} ({prefix_hits/policy_expected_count*100:.1f}%)")
print(f"Mode 2 (No Prefix + Policy Filter): Full-Hit Recall = {no_prefix_hits}/{policy_expected_count} ({no_prefix_hits/policy_expected_count*100:.1f}%)")
print(f"Mode 3 (Unfiltered + 0.30 Threshold): Full-Hit Recall = {unfiltered_hits}/{policy_expected_count} ({unfiltered_hits/policy_expected_count*100:.1f}%)")

print("\nPer-Query Exact Strings & Hits (13 Policy Queries):")
for r in rows:
    if r["has_expected_policy"]:
        print(f"[{r['query_id']}] Exp: {r['expected_policies']}")
        print(f"  Mode 1 (Prefix): Hit={r['mode1_hit']} | Retrieved: {r['mode1_retrieved']}")
        print(f"  Mode 2 (Clean) : Hit={r['mode2_hit']} | Retrieved: {r['mode2_retrieved']}")
        print(f"  Mode 3 (Unfilt): Hit={r['mode3_hit']} | Retrieved: {r['mode3_retrieved']}")
