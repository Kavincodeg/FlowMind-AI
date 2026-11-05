"""
FlowMind AI - 2-Query Smoke Test through the Real Runner Path (Gate 2a)
Tests Q007 and Q044 through ComparativeEvaluator real runner path (1 run, seed 42):
Asserts:
  1. Non-empty cached attempts for all systems.
  2. Non-empty retrieved chunk IDs and texts in each system output.
  3. Structured per-system outputs (System_A, System_B, System_C, System_D).
  4. Zero harness errors or dictionary attribute exceptions.
"""
import json
import logging
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.evaluation.runner import ComparativeEvaluator

def run_smoke_test():
    print("=" * 80)
    print("RUNNER GATE 2(A): 2-QUERY SMOKE TEST (Q007, Q044, 1 RUN, SEED 42)")
    print("=" * 80)

    # 1. Initialize evaluator for dev split
    evaluator = ComparativeEvaluator(
        runs=1,
        split="dev",
        temperature=0.3,
        is_pilot=False,
        unseen_only=True,
        allow_dirty=True,
    )

    # 2. Filter queries to strictly Q007 and Q044
    target_ids = ["Q007", "Q044"]
    smoke_queries = [q for q in evaluator.queries if q.get("id") in target_ids]
    if len(smoke_queries) < 2:
        # Check all_queries if not in unseen pool
        all_q_path = ROOT / "backend" / "data" / "test_queries.json"
        with open(all_q_path, "r", encoding="utf-8") as f:
            all_queries = json.load(f)
        qmap = {q["id"]: q for q in all_queries}
        smoke_queries = [qmap[qid] for qid in target_ids]

    evaluator.queries = smoke_queries
    print(f"Loaded {len(evaluator.queries)} target queries: {[q['id'] for q in evaluator.queries]}")

    # 3. Execute through the real runner path (skip judge pass for smoke test)
    results = evaluator.run_evaluation(resume=False, skip_judge=True)

    print("\n" + "=" * 80)
    print("ASSERTION VERIFICATIONS:")
    print("=" * 80)

    systems = ["System_A", "System_B", "System_C", "System_D"]
    per_query = results.get("per_query_results", [])
    assert len(per_query) == 2, f"Expected 2 query results, got {len(per_query)}"

    for q_entry in per_query:
        qid = q_entry["query_id"]
        print(f"\n[Query {qid}]")
        sys_res = q_entry["systems"]

        for s in systems:
            assert s in sys_res, f"Missing system {s} in query {qid}"
            s_out = sys_res[s]
            status = s_out.get("status")
            f_class = s_out.get("failure_class")
            attempts = s_out.get("attempts", [])
            ret_ids = s_out.get("retrieved_chunk_ids", [])
            ret_chunks = s_out.get("retrieved_chunks", [])

            status_str = str(status)
            f_class_str = str(f_class)
            print(f"  {s:<10} -> Status: {status_str:<10} | Failure Class: {f_class_str:<10} | Attempts: {len(attempts)} | Chunks: {len(ret_ids)}")

            # Assert non-empty attempts
            assert len(attempts) > 0, f"Query {qid} {s} has empty attempts!"
            assert attempts[0].get("seed") == 42, f"Query {qid} {s} expected seed 42, got {attempts[0].get('seed')}"

            # Assert non-empty retrieved chunk IDs and texts
            assert len(ret_ids) > 0, f"Query {qid} {s} has empty retrieved_chunk_ids!"
            assert len(ret_chunks) > 0, f"Query {qid} {s} has empty retrieved_chunks!"
            for rc in ret_chunks:
                assert "id" in rc and rc["id"], f"Query {qid} {s} missing chunk id in {rc}"
                assert "text" in rc and rc["text"], f"Query {qid} {s} missing chunk text in {rc}"

            # Assert no harness error
            assert f_class != "harness_error", f"Query {qid} {s} flagged harness_error!"

    print("\n" + "=" * 80)
    print("[PASS] Gate 2(a) Smoke test passed all assertions successfully.")
    print("=" * 80)

if __name__ == "__main__":
    run_smoke_test()
