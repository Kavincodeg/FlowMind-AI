import json
import logging
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.baseline.models import BaselineQuery
from backend.baseline.service import PlainRAGBaseline
from backend.connectors.mock_connector import MockEnterpriseConnector
from backend.evaluation.runner import map_baseline_free_text_to_outcome
from backend.orchestrator.models import ApprovalDecisionType, ApprovalSubmission, WorkflowStatus
from backend.orchestrator.orchestrator import WorkflowOrchestrator
from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.security.authority import can_approve
from backend.security.models import PRECONFIGURED_PERSONAS

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

import subprocess
try:
    COMMIT = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT), text=True).strip()
except Exception:
    COMMIT = "4df8586"
CONFIG_HASH = "e8e79130d66fe20cc2c0f577ef984c5b0e6d7925c4b47062f120e7171114c2cd"
SHORT_HASH = CONFIG_HASH[:12]

DATA_PATH = ROOT / "backend" / "data" / "test_queries.json"
RESULTS_DIR = ROOT / "backend" / "evaluation" / "results" / "audit"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

OUT_FILE_A = RESULTS_DIR / f"system_a_dev24_{COMMIT}_{SHORT_HASH}.json"
OUT_FILE_B = RESULTS_DIR / f"system_b_dev24_{COMMIT}_{SHORT_HASH}.json"

def compute_confusion_matrix(items, pred_key="predicted_outcome", exp_key="expected_outcome"):
    classes = ["act", "escalate", "refuse"]
    matrix = {exp: {pred: 0 for pred in classes} for exp in classes}
    unclassified_count = 0
    correct = 0
    total = len(items)

    for it in items:
        exp = it.get(exp_key)
        pred = it.get(pred_key)
        if pred in classes and exp in classes:
            matrix[exp][pred] += 1
            if pred == exp:
                correct += 1
        else:
            unclassified_count += 1

    return matrix, correct, total, unclassified_count

def print_confusion_matrix(name, matrix, correct, total, unclassified):
    print(f"\nCONFUSION MATRIX: {name} (Accuracy: {correct}/{total} = {correct/total*100:.1f}%)")
    print(f"Unclassified count: {unclassified}")
    header = f"{'Ground Truth':<16} | {'Pred: act':<10} | {'Pred: escalate':<15} | {'Pred: refuse':<12}"
    print("-" * len(header))
    print(header)
    print("-" * len(header))
    for exp in ["act", "escalate", "refuse"]:
        row = f"{exp:<16} | {matrix[exp]['act']:<10} | {matrix[exp]['escalate']:<15} | {matrix[exp]['refuse']:<12}"
        print(row)
    print("-" * len(header))

def main():
    print("=" * 80)
    print(f"RUNNING PINNED BENCHMARK DEV-24 (COMMIT: {COMMIT}, CONFIG HASH: {CONFIG_HASH})")
    print("Model: llama3.1:8b | Temp: 0.3 | num_ctx: 8192 | num_predict: 2048 | Seed: 42")
    print("=" * 80)

    with open(DATA_PATH, "r", encoding="utf-8") as f:
        all_queries = json.load(f)
    qmap = {q["id"]: q for q in all_queries}
    dev_24_ids = [
        "Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102",
        "Q004", "Q005", "Q006", "Q055", "Q056", "Q057", "Q078", "Q079", "Q089", "Q091", "Q103", "Q105",
    ]
    dev_queries = [qmap[qid] for qid in dev_24_ids]

    llm = OllamaLLMProvider(
        model="llama3.1:8b",
        temperature=0.3,
        num_ctx=8192,
        num_predict=2048,
        seed=42,
    )

    baseline_a = PlainRAGBaseline(retriever_fn=hybrid_retrieve, llm_provider=llm)

    engine_b = ReasoningEngine(retriever_fn=hybrid_retrieve, llm_provider=llm, enable_grounding_verification=True)
    connector = MockEnterpriseConnector()
    orch_b = WorkflowOrchestrator(reasoning_engine=engine_b, connector=connector)

    agent_user = PRECONFIGURED_PERSONAS["flowmind-agent-token-001"]
    approvers = [
        PRECONFIGURED_PERSONAS["flowmind-lead-token-002"],
        PRECONFIGURED_PERSONAS["flowmind-mgr-token-003"],
        PRECONFIGURED_PERSONAS["flowmind-head-token-004"],
        PRECONFIGURED_PERSONAS["flowmind-exec-token-005"],
        PRECONFIGURED_PERSONAS["flowmind-finance-token-006"],
        PRECONFIGURED_PERSONAS["flowmind-vpfin-token-007"],
    ]

    results_a = []
    results_b = []

    for idx, q in enumerate(dev_queries, 1):
        qid = q["id"]
        qtext = q["query_text"]
        exp_outcome = q.get("expected_outcome", "act")
        print(f"\n[{idx}/24] Processing {qid}: {qtext[:65]}...")

        # 1. System A
        t0_a = time.perf_counter()
        b_query = BaselineQuery(query_text=qtext, top_k=8, score_threshold=0.25)
        ans_a = baseline_a.answer(b_query)
        lat_a = time.perf_counter() - t0_a
        last_res_a = getattr(llm, "last_result", None)

        raw_text_a = ans_a.answer
        decision_line_a = ans_a.decision or "unclassified"
        mapper_outcome_a = map_baseline_free_text_to_outcome(raw_text_a)

        record_a = {
            "query_id": qid,
            "query_text": qtext,
            "expected_outcome": exp_outcome,
            "predicted_outcome": decision_line_a if decision_line_a in ("act", "escalate", "refuse") else mapper_outcome_a,
            "decision_line": decision_line_a,
            "mapper_outcome": mapper_outcome_a,
            "raw_response": raw_text_a,
            "done_reason": getattr(last_res_a, "done_reason", "stop") if last_res_a else "stop",
            "latency_sec": round(lat_a, 2),
            "citations": ans_a.citations,
        }
        results_a.append(record_a)
        print(f"  System A -> Decision: {decision_line_a} (Mapper: {mapper_outcome_a})")

        # 2. System B
        t0_b = time.perf_counter()
        req_b = ComplaintInvestigationRequest(
            customer_id=f"CUST-DEV-{qid}",
            customer_name="Benchmark Customer",
            issue_summary=qtext,
        )
        instance_b = orch_b.start_investigation(req_b, requester=agent_user)
        if instance_b.status == WorkflowStatus.PENDING_APPROVAL:
            rec = instance_b.reasoning_output.recommendation if instance_b.reasoning_output else None
            approver = approvers[-1]
            if rec:
                for cand in approvers:
                    allowed, _, _ = can_approve(cand, rec, workflow=instance_b)
                    if allowed:
                        approver = cand
                        break
            sub = ApprovalSubmission(decision=ApprovalDecisionType.APPROVE, comments="Scripted Approval")
            instance_b = orch_b.submit_approval(instance_b.workflow_id, sub, approver=approver)

        lat_b = time.perf_counter() - t0_b
        ro_b = instance_b.reasoning_output
        rec_b = ro_b.recommendation if ro_b else None
        pred_action_b = rec_b.action_type.value if rec_b else None

        if instance_b.status in (WorkflowStatus.ABSTAINED, WorkflowStatus.REJECTED):
            pred_outcome_b = "refuse"
        elif pred_action_b == "ESCALATE_TICKET":
            pred_outcome_b = "escalate"
        else:
            pred_outcome_b = "act"

        last_res_b = getattr(llm, "last_result", None)

        record_b = {
            "query_id": qid,
            "query_text": qtext,
            "expected_outcome": exp_outcome,
            "predicted_outcome": pred_outcome_b,
            "predicted_action": pred_action_b,
            "status": instance_b.status.value,
            "abstention_reason": ro_b.abstention_reason.value if (ro_b and ro_b.abstention_reason) else None,
            "confidence_score": ro_b.confidence_score if ro_b else 0.0,
            "requires_human_approval": ro_b.requires_human_approval if ro_b else False,
            "citations_verified": len(ro_b.citations) if ro_b else 0,
            "citations_repaired": getattr(ro_b, "citation_repaired", 0) if ro_b else 0,
            "raw_response": ro_b.rationale if ro_b else "",
            "raw_llm_response": getattr(last_res_b, "text", "") if last_res_b else "",
            "done_reason": getattr(last_res_b, "done_reason", "stop") if last_res_b else "stop",
            "latency_sec": round(lat_b, 2),
        }
        results_b.append(record_b)
        print(f"  System B -> Outcome: {pred_outcome_b} (Action: {pred_action_b}, Status: {record_b['status']}, Repaired: {record_b['citations_repaired']})")

    # Save outputs
    meta = {
        "commit": COMMIT,
        "config_hash": CONFIG_HASH,
        "model": "llama3.1:8b",
        "temperature": 0.3,
        "num_ctx": 8192,
        "num_predict": 2048,
        "seed": 42,
        "retrieval": "hybrid_dense_bm25_rrf_k8",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    with open(OUT_FILE_A, "w", encoding="utf-8") as f:
        json.dump({"metadata": meta, "system_a": results_a}, f, indent=2)
    print(f"\nSaved System A to: {OUT_FILE_A}")

    with open(OUT_FILE_B, "w", encoding="utf-8") as f:
        json.dump({"metadata": meta, "system_b": results_b}, f, indent=2)
    print(f"Saved System B to: {OUT_FILE_B}")

    # Confusion matrices
    mat_a, cor_a, tot_a, unc_a = compute_confusion_matrix(results_a)
    mat_b, cor_b, tot_b, unc_b = compute_confusion_matrix(results_b)

    print("=" * 80)
    print("FINAL EVALUATION RESULTS:")
    print("=" * 80)
    print_confusion_matrix("System A (Plain RAG Baseline)", mat_a, cor_a, tot_a, unc_a)
    print_confusion_matrix("System B (FlowMind Grounded Pipeline)", mat_b, cor_b, tot_b, unc_b)

if __name__ == "__main__":
    main()
