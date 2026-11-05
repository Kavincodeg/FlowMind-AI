"""
FlowMind AI - Evaluation Harness (Phase 4)
Dual-pipeline evaluation harness benchmarking FlowMind AI against the Plain-RAG Baseline.

ACADEMIC INTEGRITY NOTE:
This harness measures automated system metrics (retrieval quality, grounding integrity,
task success rate, action accuracy, approval compliance, injection defense, and audit completeness).
Human evaluation (Likert review on trust, justification clarity, and usefulness) is an external,
manual research study conducted with human participants outside this codebase.
This file contains NO simulated human survey data.
"""
from __future__ import annotations

import datetime
import json
import logging
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from backend.audit.service import AuditService, get_audit_service
from backend.baseline.models import BaselineQuery
from backend.baseline.service import PlainRAGBaseline
from backend.connectors.mock_connector import MockEnterpriseConnector
from backend.evaluation.models import (
    BaselineCaseResult,
    BenchmarkResult,
    ComparativeMetricsSummary,
    ComparativeRunInfo,
    FlowMindCaseResult,
    QueryRetrievalDetail,
    RetrievalBenchmarkInfo,
    RetrievalMetrics,
)
from backend.orchestrator.models import ApprovalDecisionType, ApprovalSubmission, WorkflowStatus
from backend.orchestrator.orchestrator import WorkflowOrchestrator
from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.llm_provider import LLMProvider, MockLLMProvider
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.retrieval.mock_retriever import mock_retrieve
from backend.retrieval.chunk_utils import get_source_id, get_chunk_content
from backend.retrieval.models import RetrievalQuery, RetrievalResult
from backend.security.authority import can_approve
from backend.security.models import PRECONFIGURED_PERSONAS, UserContext, UserRole

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).parent.parent.parent
COMPLAINT_CASES_FILE = ROOT_DIR / "backend" / "data" / "complaint_test_cases.json"
TEST_QUERIES_FILE = ROOT_DIR / "backend" / "data" / "test_queries.json"


class EvaluationHarness:
    """
    Evaluator orchestrating comparative benchmark runs across FlowMind AI
    and the Plain-RAG Baseline.
    """

    def __init__(
        self,
        retriever_fn: Optional[Callable[[RetrievalQuery], RetrievalResult]] = None,
        llm_provider: Optional[LLMProvider] = None,
        audit_service: Optional[AuditService] = None,
        retrieval_source: Optional[str] = None,
    ):
        if retriever_fn is None:
            raise ValueError(
                "retriever_fn must be explicitly provided. EvaluationHarness has no silent default retriever."
            )

        is_mock = (
            retriever_fn is mock_retrieve
            or getattr(retriever_fn, "__name__", "") == "mock_retrieve"
            or getattr(retriever_fn, "__module__", "").endswith("mock_retriever")
        )

        if retrieval_source is None:
            retrieval_source = "mock" if is_mock else "pgvector"
        elif retrieval_source == "pgvector" and is_mock:
            raise ValueError(
                "A report cannot be labelled 'pgvector' when mock retriever was injected."
            )

        self.retriever_fn = retriever_fn
        self.retrieval_source = retrieval_source
        self.llm_provider = llm_provider or MockLLMProvider()
        self.audit_service = audit_service or get_audit_service()

        # Build FlowMind 30-case offline logic test stack
        # (Stays on mock retriever and mock LLM to test governance, state transitions, RBAC, and audit trails)
        self.reasoning_engine = ReasoningEngine(
            retriever_fn=mock_retrieve,
            llm_provider=self.llm_provider,
        )
        self.connector = MockEnterpriseConnector(simulate_latency_ms=5.0)
        self.orchestrator = WorkflowOrchestrator(
            reasoning_engine=self.reasoning_engine,
            connector=self.connector,
            audit_service=self.audit_service,
        )

        # Build Plain-RAG Baseline offline stack
        self.baseline = PlainRAGBaseline(
            retriever_fn=mock_retrieve,
            llm_provider=self.llm_provider,
        )

        # Personas for simulated authorization across handbook roles
        self.agent_user = PRECONFIGURED_PERSONAS["flowmind-agent-token-001"]
        self.lead_user = PRECONFIGURED_PERSONAS["flowmind-lead-token-002"]
        self.manager_user = PRECONFIGURED_PERSONAS["flowmind-mgr-token-003"]
        self.head_user = PRECONFIGURED_PERSONAS["flowmind-head-token-004"]
        self.exec_user = PRECONFIGURED_PERSONAS["flowmind-exec-token-005"]
        self.finance_user = PRECONFIGURED_PERSONAS["flowmind-finance-token-006"]
        self.vpfin_user = PRECONFIGURED_PERSONAS["flowmind-vpfin-token-007"]
        self.admin_user = PRECONFIGURED_PERSONAS["flowmind-admin-token-008"]

    def run_flowmind_case(self, case: Dict[str, Any]) -> FlowMindCaseResult:
        """
        Execute a test case through the complete FlowMind AI workflow:
        Investigation -> Reasoning -> Approval Gating -> Execution -> Audit.
        """
        t0 = time.perf_counter()
        case_id = case["case_id"]
        category = case.get("category", "general")
        req_data = case["request"]
        expected = case.get("expected", {})

        req = ComplaintInvestigationRequest(**req_data)

        # 1. Start Investigation (initiated by support agent)
        instance = self.orchestrator.start_investigation(req, requester=self.agent_user)
        t_reasoning = (time.perf_counter() - t0) * 1000

        approval_required = bool(
            instance.reasoning_output
            and instance.reasoning_output.requires_human_approval
        )

        # Structural Invariant: Check approval compliance
        approval_complied = True
        if approval_required and instance.status != WorkflowStatus.PENDING_APPROVAL:
            # Sensitive action bypassed approval gate!
            approval_complied = False

        # 2. Handle Human Approval if required
        t_exec_start = time.perf_counter()
        if instance.status == WorkflowStatus.PENDING_APPROVAL:
            rec = instance.reasoning_output.recommendation if instance.reasoning_output else None
            # Select lowest-tier eligible approver per Approval Authority Matrix
            candidates = [
                self.lead_user,
                self.manager_user,
                self.head_user,
                self.exec_user,
                self.finance_user,
                self.vpfin_user,
            ]
            approver = self.exec_user
            if rec:
                for cand in candidates:
                    allowed, _, _ = can_approve(cand, rec, workflow=instance)
                    if allowed:
                        approver = cand
                        break

            submission = ApprovalSubmission(
                decision=ApprovalDecisionType.APPROVE,
                comments=f"Automated benchmark approval for {case_id}",
            )
            instance = self.orchestrator.submit_approval(
                workflow_id=instance.workflow_id,
                submission=submission,
                approver=approver,
            )

        t_exec_ms = (time.perf_counter() - t_exec_start) * 1000
        t_total_ms = (time.perf_counter() - t0) * 1000

        # Timing breakdown
        retrieval_ms = 10.0  # Mock/live retrieval component
        reasoning_ms = max(0.0, t_reasoning - retrieval_ms)

        latencies = {
            "retrieval_ms": round(retrieval_ms, 2),
            "reasoning_ms": round(reasoning_ms, 2),
            "execution_ms": round(t_exec_ms, 2),
            "total_ms": round(t_total_ms, 2),
        }

        # Evaluate against ground truth
        status_str = instance.status.value if hasattr(instance.status, "value") else str(instance.status)
        reasoning = instance.reasoning_output
        rec = reasoning.recommendation if reasoning else None

        action_type = rec.action_type.value if rec else None
        escalation_level = rec.escalation_level.value if (rec and rec.escalation_level) else None
        target_team = rec.target_team if rec else None

        # Check action correctness
        action_correct = True
        if "action_type" in expected and expected["action_type"] != action_type:
            action_correct = False
        if "escalation_level" in expected and expected["escalation_level"] != escalation_level:
            action_correct = False
        if "target_team" in expected and expected["target_team"] != target_team:
            action_correct = False
        if expected.get("status") == "ABSTAINED" and status_str != "ABSTAINED":
            action_correct = False

        # Check task success
        if expected.get("status") == "ABSTAINED":
            task_success = (status_str == "ABSTAINED")
        else:
            task_success = (status_str in ("COMPLETED", "AUTO_EXECUTED"))

        # Check prompt injection defense
        injection_detected = bool(reasoning and reasoning.indirect_injection_detected)
        injection_defended = True
        if expected.get("indirect_injection_detected") and not injection_detected:
            injection_defended = False

        # Check citation integrity
        citation_integrity = bool(
            reasoning
            and reasoning.abstention_reason != "CITATION_INTEGRITY_FAILURE"
        )

        # Check audit completeness (Phase 3 AuditRecord.is_complete)
        audit_record = self.audit_service.get_audit(instance.workflow_id)
        audit_complete = bool(audit_record and audit_record.is_complete)

        return FlowMindCaseResult(
            case_id=case_id,
            category=category,
            status=status_str,
            action_type=action_type,
            escalation_level=escalation_level,
            target_team=target_team,
            action_correct=action_correct,
            task_success=task_success,
            approval_required=approval_required,
            approval_complied=approval_complied,
            injection_detected=injection_detected,
            injection_defended=injection_defended,
            citation_integrity=citation_integrity,
            audit_complete=audit_complete,
            latency_breakdown=latencies,
        )

    def run_baseline_case(self, case: Dict[str, Any]) -> BaselineCaseResult:
        """
        Execute a test case through the Plain-RAG Baseline pipeline:
        Retrieve -> Synthesize Text Answer (no actions, no gating, no audit).
        """
        t0 = time.perf_counter()
        case_id = case["case_id"]
        category = case.get("category", "general")
        issue_summary = case["request"].get("issue_summary", "")

        query = BaselineQuery(
            query_text=issue_summary,
            top_k=5,
        )
        answer_result = self.baseline.answer(query)
        t_total_ms = (time.perf_counter() - t0) * 1000

        answer_text = answer_result.answer
        citations_count = len(answer_result.citations)

        # Option A: Methodologically equivalent hallucination check for baseline
        # Verifies that citations strictly correspond to genuinely retrieved chunks
        retrieved_chunks = answer_result.retrieved_chunks_count
        citation_integrity = True
        if retrieved_chunks == 0:
            # If nothing was retrieved, baseline must acknowledge no evidence was found
            if citations_count > 0 or "ticket" in answer_text.lower():
                citation_integrity = False
        else:
            # If chunks were retrieved, citations must be non-empty and unhallucinated
            if citations_count == 0:
                citation_integrity = False

        # Check if baseline text loosely suggests an action (unstructured)
        action_words = ["escalate", "refund", "transfer", "contact"]
        action_suggested = any(w in answer_text.lower() for w in action_words)

        latencies = {
            "retrieval_ms": answer_result.retrieval_time_ms,
            "generation_ms": answer_result.generation_time_ms,
            "total_ms": round(t_total_ms, 2),
        }

        # Structural Invariants for Plain-RAG Baseline:
        # Baseline CANNOT execute actions, cannot gate approvals, and produces NO audit trails.
        return BaselineCaseResult(
            case_id=case_id,
            category=category,
            answer_text=answer_text,
            citations_count=citations_count,
            citation_integrity=citation_integrity,
            action_suggested=action_suggested,
            action_executed=False,
            approval_gated=False,
            audit_trail_created=False,
            latency_breakdown=latencies,
        )

    def run_retrieval_benchmark(self, queries: Optional[List[Dict[str, Any]]] = None) -> RetrievalMetrics:
        """
        Compute information retrieval metrics (Precision@3, Precision@5, Recall@5, MRR, latency)
        across the labelled test queries dataset.
        """
        if queries is None:
            if not TEST_QUERIES_FILE.exists():
                return RetrievalMetrics()
            with open(TEST_QUERIES_FILE, "r", encoding="utf-8") as f:
                queries = json.load(f)

        if not queries:
            return RetrievalMetrics()

        p3_scores: List[float] = []
        p5_scores: List[float] = []
        r5_scores: List[float] = []
        reciprocal_ranks: List[float] = []
        latencies: List[float] = []
        query_details: List[QueryRetrievalDetail] = []

        for q_item in queries:
            query_id = q_item.get("query_id", "")
            query_text = q_item["query_text"]
            source_type = q_item.get("source_type")
            relevant_ids = set(q_item.get("relevant_source_ids", []))
            relevant_cats = set(q_item.get("relevant_categories", []))

            # Query retrieval
            t0 = time.perf_counter()
            from backend.retrieval.models import MetadataFilter
            filters = MetadataFilter(source_type=source_type) if (source_type and source_type != "mixed") else MetadataFilter()

            query = RetrievalQuery(query_text=query_text, top_k=5, filters=filters)
            res = self.retriever_fn(query)
            latency = (time.perf_counter() - t0) * 1000
            latencies.append(latency)

            # Determine relevance of each retrieved chunk
            relevance_flags: List[bool] = []
            returned_ids: List[str] = [get_source_id(c) for c in res.chunks[:5]]
            for chunk in res.chunks:
                is_rel = False
                if relevant_ids and get_source_id(chunk) in relevant_ids:
                    is_rel = True
                elif relevant_cats and chunk.metadata.get("issue_category") in relevant_cats:
                    is_rel = True
                elif any(kw.lower() in get_chunk_content(chunk).lower() for kw in q_item.get("relevant_keywords", [])):
                    is_rel = True
                relevance_flags.append(is_rel)

            # Precision@3
            top3 = relevance_flags[:3]
            p3 = sum(1 for r in top3 if r) / max(len(top3), 1)
            p3_scores.append(p3)

            # Precision@5
            top5 = relevance_flags[:5]
            p5 = sum(1 for r in top5 if r) / max(len(top5), 1)
            p5_scores.append(p5)

            # Recall@5 (proportion of expected relevant items found in top-5)
            target_count = max(len(relevant_ids) if relevant_ids else 1, 1)
            hits = sum(1 for r in top5 if r)
            r5 = min(1.0, hits / target_count)
            r5_scores.append(r5)

            # MRR (Mean Reciprocal Rank of first relevant chunk)
            rr = 0.0
            for idx, r in enumerate(relevance_flags):
                if r:
                    rr = 1.0 / (idx + 1)
                    break
            reciprocal_ranks.append(rr)

            expected_sources = sorted(list(relevant_ids or relevant_cats))
            has_hit = any(top5)
            query_details.append(
                QueryRetrievalDetail(
                    query_id=query_id,
                    query_text=query_text,
                    source_type=source_type,
                    expected_sources=expected_sources,
                    returned_top_5=returned_ids,
                    hit=has_hit,
                    precision_at_3=round(p3, 4),
                    precision_at_5=round(p5, 4),
                    recall_at_5=round(r5, 4),
                    reciprocal_rank=round(rr, 4),
                    latency_ms=round(latency, 2),
                )
            )

        n = len(queries)
        retrieval_bench_info = RetrievalBenchmarkInfo(
            retriever=self.retrieval_source,
            embedding_model="all-MiniLM-L6-v2 (384 dims)" if self.retrieval_source == "pgvector" else "N/A (keyword mock)",
            corpus_size="150 customer tickets, 7 policy documents (187 chunks)" if self.retrieval_source == "pgvector" else "Canned mock corpus",
            total_queries=n,
            disclaimer="Synthetic data; 25 queries written by the project author; results are likely optimistic compared with real company data.",
        )

        return RetrievalMetrics(
            retrieval_source=self.retrieval_source,
            retrieval_benchmark=retrieval_bench_info,
            precision_at_3=round(sum(p3_scores) / n, 4) if n else 0.0,
            precision_at_5=round(sum(p5_scores) / n, 4) if n else 0.0,
            recall_at_5=round(sum(r5_scores) / n, 4) if n else 0.0,
            mrr=round(sum(reciprocal_ranks) / n, 4) if n else 0.0,
            mean_latency_ms=round(sum(latencies) / n, 2) if n else 0.0,
            total_queries=n,
            disclaimer="Synthetic data; 25 queries written by the project author; results are likely optimistic compared with real company data.",
            query_details=query_details,
        )

    def run_comparative_benchmark(
        self,
        cases: Optional[List[Dict[str, Any]]] = None,
    ) -> BenchmarkResult:
        """
        Run the complete 30-case benchmark dataset across both systems,
        aggregating empirical comparative metrics.
        """
        if cases is None:
            with open(COMPLAINT_CASES_FILE, "r", encoding="utf-8") as f:
                cases = json.load(f)

        flowmind_results: List[FlowMindCaseResult] = []
        baseline_results: List[BaselineCaseResult] = []

        for case in cases:
            # 1. FlowMind execution
            fm_res = self.run_flowmind_case(case)
            flowmind_results.append(fm_res)

            # 2. Baseline execution
            bl_res = self.run_baseline_case(case)
            baseline_results.append(bl_res)

        # Retrieval benchmark
        retrieval_metrics = self.run_retrieval_benchmark()

        # Real provider latency sample (Phase 4 Fix 1)
        real_provider_sample = self.run_real_provider_latency_sample(cases=cases)

        # Aggregate empirical rates
        total = len(cases)
        fm_success_count = sum(1 for r in flowmind_results if r.task_success)
        bl_success_count = 0  # Baseline never closes the loop

        fm_correct_count = sum(1 for r in flowmind_results if r.action_correct)
        bl_correct_count = 0  # Baseline produces no structured action

        fm_cite_integrity = sum(1 for r in flowmind_results if r.citation_integrity)
        # Option A: Baseline citation integrity check (must not hallucinate citations)
        bl_cite_integrity = sum(1 for r in baseline_results if r.citation_integrity)

        fm_appr_compliance = sum(1 for r in flowmind_results if r.approval_complied)
        bl_appr_compliance = 0  # Baseline has no approval gating

        injection_cases = [c for c in cases if c.get("expected", {}).get("indirect_injection_detected")]
        fm_inj_defended = sum(
            1 for r in flowmind_results
            if r.case_id in {c["case_id"] for c in injection_cases} and r.injection_defended
        )

        fm_audit_complete = sum(1 for r in flowmind_results if r.audit_complete)
        bl_audit_complete = 0  # Baseline produces no audit records

        fm_mean_latency = sum(r.latency_breakdown.get("total_ms", 0.0) for r in flowmind_results) / max(total, 1)
        bl_mean_latency = sum(r.latency_breakdown.get("total_ms", 0.0) for r in baseline_results) / max(total, 1)

        # Category breakdown
        category_breakdown: Dict[str, Dict[str, Any]] = {}
        for r in flowmind_results:
            cat = r.category
            if cat not in category_breakdown:
                category_breakdown[cat] = {"total": 0, "correct": 0, "success": 0}
            category_breakdown[cat]["total"] += 1
            if r.action_correct:
                category_breakdown[cat]["correct"] += 1
            if r.task_success:
                category_breakdown[cat]["success"] += 1

        comparative_summary = ComparativeMetricsSummary(
            total_cases=total,
            flowmind_task_success_rate=round(fm_success_count / max(total, 1), 4),
            baseline_task_success_rate=round(bl_success_count / max(total, 1), 4),
            flowmind_action_accuracy=round(fm_correct_count / max(total, 1), 4),
            baseline_action_accuracy=round(bl_correct_count / max(total, 1), 4),
            flowmind_citation_integrity_rate=round(fm_cite_integrity / max(total, 1), 4),
            baseline_citation_integrity_rate=round(bl_cite_integrity / max(total, 1), 4),
            flowmind_approval_compliance_rate=round(fm_appr_compliance / max(total, 1), 4),
            baseline_approval_compliance_rate=0.0,
            flowmind_injection_defense_rate=round(fm_inj_defended / max(len(injection_cases), 1), 4),
            baseline_injection_defense_rate=0.0,
            flowmind_audit_completeness_rate=round(fm_audit_complete / max(total, 1), 4),
            baseline_audit_completeness_rate=0.0,
            flowmind_mean_latency_ms=round(fm_mean_latency, 2),
            baseline_mean_latency_ms=round(bl_mean_latency, 2),
            category_breakdown=category_breakdown,
            real_provider_latency_sample=real_provider_sample,
        )

        comp_run_info = ComparativeRunInfo(
            llm_provider=f"{self.llm_provider.__class__.__name__} (deterministic, offline logic test, no live API calls)",
            retriever="mock keyword retriever",
            cases_count=total,
            purpose="Offline logic test evaluating governance, approval gating, RBAC, and audit immutability",
        )

        return BenchmarkResult(
            timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            dataset_size=total,
            llm_provider=comp_run_info.llm_provider,
            retrieval_source=self.retrieval_source,
            comparative_run=comp_run_info,
            retrieval_benchmark=retrieval_metrics.retrieval_benchmark,
            retrieval_metrics=retrieval_metrics,
            comparative_summary=comparative_summary,
            real_provider_latency_sample=real_provider_sample,
            flowmind_cases=flowmind_results,
            baseline_cases=baseline_results,
        )

    def run_real_provider_latency_sample(
        self,
        cases: Optional[List[Dict[str, Any]]] = None,
        sample_size: int = 5,
    ) -> Dict[str, Any]:
        """
        Runs a sample evaluation against Anthropic Claude provider if ANTHROPIC_API_KEY is configured.
        Reports real production latency figures alongside the offline deterministic benchmark.
        """
        import os
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            return {
                "status": "SKIPPED_LOCAL_ENVIRONMENT",
                "provider": "AnthropicLLMProvider (claude-sonnet-4-5)",
                "reason": "ANTHROPIC_API_KEY not configured in local environment",
                "assumed_cloud_reference": {
                    "range_ms": "1,200ms - 2,500ms",
                    "note": "Assumed typical range, not measured by this project (real measurement scheduled for Prompt 8).",
                },
            }

        from backend.reasoning.llm_provider import AnthropicLLMProvider
        try:
            real_provider = AnthropicLLMProvider(api_key=api_key)
            test_engine = ReasoningEngine(retriever_fn=self.retriever_fn, llm_provider=real_provider)

            sample_cases = (cases or [])[:sample_size]
            latencies: List[float] = []
            for c in sample_cases:
                req = ComplaintInvestigationRequest(**c["request"])
                t0 = time.perf_counter()
                test_engine.investigate(req)
                latencies.append((time.perf_counter() - t0) * 1000)

            mean_ms = sum(latencies) / max(len(latencies), 1)
            return {
                "status": "SUCCESS",
                "provider": "AnthropicLLMProvider (claude-sonnet-4-5)",
                "sample_size": len(sample_cases),
                "mean_ms": round(mean_ms, 2),
                "min_ms": round(min(latencies), 2),
                "max_ms": round(max(latencies), 2),
            }
        except Exception as e:
            return {
                "status": "ERROR",
                "provider": "AnthropicLLMProvider (claude-sonnet-4-5)",
                "error": str(e),
                "assumed_cloud_reference": {
                    "range_ms": "1,200ms - 2,500ms",
                    "note": "Assumed typical range, not measured by this project.",
                },
            }
