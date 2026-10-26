import csv
import json
import math
import sys
import time
from pathlib import Path

# Safe UTF-8
if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.audit.service import AuditService
from backend.orchestrator.models import WorkflowStatus
from backend.orchestrator.orchestrator import WorkflowOrchestrator
from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.retrieval.in_memory_retriever import InMemoryRetriever
from backend.retrieval.models import RetrievalQuery, MetadataFilter
from backend.security.models import PRECONFIGURED_PERSONAS

audit_dir = ROOT / "backend" / "evaluation" / "results" / "audit"
audit_dir.mkdir(parents=True, exist_ok=True)

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)
q_map = {(q.get("id") or q.get("query_id")): q for q in queries}

dev_24_ids = [
    "Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102",
    "Q004", "Q005", "Q006", "Q055", "Q056", "Q057", "Q078", "Q079", "Q089", "Q091", "Q103", "Q105"
]

imr = InMemoryRetriever()

print("=" * 80)
print("1. RECOMPUTING POLICY RECALL@8 PER QUERY (WHOLE-FILE MATCHING)")
print("=" * 80)

def eval_policy_recall_per_query(use_prefix: bool):
    results = []
    hits = 0
    total = 0
    for qid in dev_24_ids:
        q = q_map[qid]
        raw_exp = q.get("expected_chunk_ids", [])
        pol_exp = [c for c in raw_exp if c.endswith(".md") or ".md#" in c]
        if not pol_exp:
            continue
        total += 1
        q_text = f"escalation policy SLA guidelines team routing refund rules {q['query_text']}" if use_prefix else q["query_text"]
        rq = RetrievalQuery(
            query_text=q_text,
            top_k=8,
            filters=MetadataFilter(source_type="policy"),
            score_threshold=0.0
        )
        res = hybrid_retrieve(rq)
        ret_sources = set(c.source_id for c in res.chunks)
        # Whole-file matching: exp can be 'refund_policy.md' or 'refund_policy.md#chunk_1'
        # Matches if ret_sources has the file prefix
        matched = all(any(c.startswith(exp.split("#")[0]) for c in ret_sources) for exp in pol_exp)
        if matched:
            hits += 1
        results.append({
            "query_id": qid,
            "expected": pol_exp,
            "retrieved": sorted(list(ret_sources)),
            "hit": matched
        })
    return hits, total, results

hits_pref, tot_pref, det_pref = eval_policy_recall_per_query(use_prefix=True)
hits_raw, tot_raw, det_raw = eval_policy_recall_per_query(use_prefix=False)

print(f"Policy Recall@8 WITH Prefix   : {hits_pref}/{tot_pref} ({hits_pref/tot_pref*100:.1f}%)")
print(f"Policy Recall@8 WITHOUT Prefix: {hits_raw}/{tot_raw} ({hits_raw/tot_raw*100:.1f}%)")

print("\nPer-Query Recall Differences:")
for dp, dr in zip(det_pref, det_raw):
    qid = dp["query_id"]
    print(f"[{qid}] Exp: {dp['expected']} | With Prefix Hit: {dp['hit']} | Without Prefix Hit: {dr['hit']}")

# -----------------------------------------------------------------------------
# 2. RUN SYSTEM B ON 24 DEV QUERIES: WITH vs WITHOUT PREFIX
# -----------------------------------------------------------------------------
print("\n" + "=" * 80)
print("2. RUNNING SYSTEM B ON 24 DEV QUERIES (WITH vs WITHOUT KEYWORD PREFIX)")
print("=" * 80)

# Check if we have cached results for With Prefix
# From per_query_b_new_prompt_24.csv, we already have System B WITH prefix results!
b_with_prefix_csv = audit_dir / "per_query_b_new_prompt_24.csv"
b_with_prefix_results = {}
if b_with_prefix_csv.exists():
    with open(b_with_prefix_csv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            b_with_prefix_results[row["query_id"]] = row

# Custom Engine subclass that overrides _retrieve_policies to omit prefix
class NoPrefixReasoningEngine(ReasoningEngine):
    def _retrieve_policies(self, request: ComplaintInvestigationRequest):
        query = RetrievalQuery(
            query_text=request.issue_summary, # RAW QUERY TEXT ONLY
            top_k=request.top_k_policies,
            filters=MetadataFilter(source_type="policy"),
            score_threshold=0.25,
        )
        return self.retrieve(query)

llm = OllamaLLMProvider(model="llama3.1:8b", num_ctx=8192, temperature=0.0, seed=42)
engine_no_pref = NoPrefixReasoningEngine(retriever_fn=hybrid_retrieve, llm_provider=llm, enable_grounding_verification=True)
audit_svc = AuditService()
orch_no_pref = WorkflowOrchestrator(reasoning_engine=engine_no_pref, audit_service=audit_svc, bypass_approval_gate=False)
agent_user = PRECONFIGURED_PERSONAS["flowmind-agent-token-001"]

b_no_prefix_results = []
for idx, qid in enumerate(dev_24_ids, 1):
    q = q_map[qid]
    exp_out = q["expected_outcome"]
    req = ComplaintInvestigationRequest(
        customer_id=f"CUST-BENCH-{qid}",
        customer_name=f"Customer {qid}",
        issue_summary=q["query_text"]
    )
    t0 = time.time()
    try:
        inst = orch_no_pref.start_investigation(req, requester=agent_user)
        elapsed = time.time() - t0
        ro = inst.reasoning_output
        rec = ro.recommendation if ro else None
        actual_action = rec.action_type.value if rec else None
        if inst.status in (WorkflowStatus.ABSTAINED, WorkflowStatus.REJECTED):
            actual_outcome = "refuse"
            abst_reason = ro.abstention_reason.value if (ro and ro.abstention_reason) else None
        elif inst.status == WorkflowStatus.FAILED or (ro and ro.status == "ERROR"):
            actual_outcome = "error"
            abst_reason = "ERROR"
        elif actual_action == "ESCALATE_TICKET":
            actual_outcome = "escalate"
            abst_reason = None
        else:
            actual_outcome = "act"
            abst_reason = None
            
        match = (actual_outcome == exp_out)
        print(f"[{idx}/24] {qid} | NO-PREFIX | Exp: {exp_out} -> Pred: {actual_outcome} ({abst_reason or actual_action}) | Match: {match} ({elapsed:.1f}s)", flush=True)
        b_no_prefix_results.append({
            "query_id": qid,
            "expected_outcome": exp_out,
            "predicted_outcome": actual_outcome,
            "predicted_action": actual_action or "None",
            "abstention_reason": abst_reason or "None",
            "correct": match
        })
    except Exception as e:
        print(f"[{idx}/24] {qid} | ERROR: {e}", flush=True)
        b_no_prefix_results.append({
            "query_id": qid,
            "expected_outcome": exp_out,
            "predicted_outcome": "error",
            "predicted_action": "None",
            "abstention_reason": f"EXCEPTION: {e}",
            "correct": False
        })

# -----------------------------------------------------------------------------
# 3. CONFUSION MATRICES: WITH vs WITHOUT PREFIX
# -----------------------------------------------------------------------------
classes = ["act", "escalate", "refuse"]

# Confusion matrix with prefix
cm_pref = {e: {p: 0 for p in classes} for e in classes}
for qid in dev_24_ids:
    row = b_with_prefix_results.get(qid, {})
    e = q_map[qid]["expected_outcome"]
    p = row.get("predicted_outcome", "refuse")
    if e in cm_pref and p in cm_pref[e]:
        cm_pref[e][p] += 1

# Confusion matrix without prefix
cm_no_pref = {e: {p: 0 for p in classes} for e in classes}
for r in b_no_prefix_results:
    e = r["expected_outcome"]
    p = r["predicted_outcome"]
    if e in cm_no_pref and p in cm_no_pref[e]:
        cm_no_pref[e][p] += 1

print("\n" + "=" * 80)
print("CONFUSION MATRIX: SYSTEM B WITH KEYWORD PREFIX (24 DEV QUERIES)")
print("=" * 80)
print(f"{'Expected':<12} | {'Pred: act':<10} | {'Pred: escalate':<15} | {'Pred: refuse':<12}")
print("-" * 55)
for exp in classes:
    print(f"{exp:<12} | {cm_pref[exp]['act']:<10} | {cm_pref[exp]['escalate']:<15} | {cm_pref[exp]['refuse']:<12}")

print("\n" + "=" * 80)
print("CONFUSION MATRIX: SYSTEM B WITHOUT KEYWORD PREFIX (24 DEV QUERIES)")
print("=" * 80)
print(f"{'Expected':<12} | {'Pred: act':<10} | {'Pred: escalate':<15} | {'Pred: refuse':<12}")
print("-" * 55)
for exp in classes:
    print(f"{exp:<12} | {cm_no_pref[exp]['act']:<10} | {cm_no_pref[exp]['escalate']:<15} | {cm_no_pref[exp]['refuse']:<12}")

acc_pref = sum(cm_pref[c][c] for c in classes) / 24
acc_no_pref = sum(cm_no_pref[c][c] for c in classes) / 24
print(f"\nAccuracy With Prefix   : {sum(cm_pref[c][c] for c in classes)}/24 ({acc_pref*100:.1f}%)")
print(f"Accuracy Without Prefix: {sum(cm_no_pref[c][c] for c in classes)}/24 ({acc_no_pref*100:.1f}%)")
