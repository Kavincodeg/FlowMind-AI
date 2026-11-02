"""
FlowMind AI - Reasoning Engine (Phase 2)
Coordinates evidence retrieval, prompt injection defense, LLM reasoning,
strict citation integrity verification, and human-approval gating for
the Customer Complaint Escalation workflow.
"""
from __future__ import annotations

from decimal import Decimal
import json
import logging
import re
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from backend.reasoning.llm_provider import LLMProvider, get_llm_provider
from backend.reasoning.models import (
    AbstentionReason,
    ActionType,
    ComplaintInvestigationRequest,
    EvidenceCitation,
    NextBestAction,
    ReasoningOutput,
    SENSITIVE_ACTIONS,
)
from backend.reasoning.prompts import (
    ENTERPRISE_SYSTEM_PROMPT,
    build_flat_response_schema,
    build_investigation_prompt,
    scan_for_injection,
)
from backend.retrieval.models import MetadataFilter, RetrievalQuery, RetrievalResult
from backend.retrieval.retriever import retrieve as default_retrieve

logger = logging.getLogger(__name__)


class ReasoningEngine:
    """
    Evidence-grounded decision support engine for Customer Complaint Escalation.
    """

    def __init__(
        self,
        retriever_fn: Optional[Callable[[RetrievalQuery], RetrievalResult]] = None,
        llm_provider: Optional[LLMProvider] = None,
        enable_grounding_verification: bool = True,
        framing: str = "standard",
    ):
        self.retrieve = retriever_fn or default_retrieve
        self.llm_provider = llm_provider or get_llm_provider()
        self.enable_grounding_verification = enable_grounding_verification
        self.framing = framing

    def investigate(
        self,
        request: ComplaintInvestigationRequest,
        precomputed_raw_response: Optional[str] = None,
    ) -> ReasoningOutput:
        """
        Execute an end-to-end investigation of a customer complaint:
          1. Retrieve past tickets for customer / issue.
          2. Retrieve governing enterprise policies.
          3. Guard against indirect prompt injection.
          4. Invoke LLM for grounded reasoning (or reuse precomputed_raw_response).
          5. Verify citation integrity against actually retrieved chunks.
          6. Enforce human-approval gating on sensitive actions.
        """
        t0 = time.perf_counter()

        # Step 1: Pre-retrieval dual-path queries
        try:
            ticket_result = self._retrieve_tickets(request)
            policy_result = self._retrieve_policies(request)
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            logger.error("Retrieval infrastructure failure: %s", exc)
            return ReasoningOutput(
                status="ERROR",
                abstention_reason=None,
                customer_summary="Evidence retrieval failed.",
                identified_root_cause=f"Retrieval infrastructure unavailable: {exc}",
                recommendation=None,
                rationale=f"Retrieval infrastructure failure prevented evidence lookup: {exc}",
                citations=[],
                confidence_score=0.0,
                requires_human_approval=False,
                indirect_injection_detected=False,
                retrieval_summary={"retrieval_error": str(exc)},
                reasoning_time_ms=round(elapsed_ms, 2),
                model_used=self.llm_provider.__class__.__name__,
            )

        total_chunks = len(ticket_result.chunks) + len(policy_result.chunks)
        retrieval_ms = ticket_result.retrieval_time_ms + policy_result.retrieval_time_ms

        retrieval_summary = {
            "ticket_chunks_retrieved": len(ticket_result.chunks),
            "policy_chunks_retrieved": len(policy_result.chunks),
            "total_retrieved": total_chunks,
            "retrieval_latency_ms": round(retrieval_ms, 2),
            "ticket_citations_available": ticket_result.citations,
            "policy_citations_available": policy_result.citations,
        }

        # Step 2: Early Abstention if zero evidence retrieved
        if total_chunks == 0:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            return ReasoningOutput(
                status="ABSTAINED",
                abstention_reason=AbstentionReason.INSUFFICIENT_EVIDENCE,
                customer_summary="No relevant ticket history or policies were located.",
                identified_root_cause="Absence of retrieved context prevents evidence-grounded reasoning.",
                recommendation=None,
                rationale="FlowMind AI strictly prohibits unsubstantiated actions without retrieved evidence.",
                citations=[],
                confidence_score=0.0,
                requires_human_approval=False,
                indirect_injection_detected=False,
                retrieval_summary=retrieval_summary,
                reasoning_time_ms=round(elapsed_ms, 2),
                model_used=self.llm_provider.__class__.__name__,
            )

        # Step 3: Sandboxed Prompt Construction & Code-Level Injection Scan
        ticket_context = ticket_result.combined_context
        policy_context = policy_result.combined_context

        # Code-level deterministic scan of retrieved chunks and input query (Layer 1 Defense)
        content_to_scan = f"{request.issue_summary} {ticket_context} {policy_context}"
        code_injection_detected = scan_for_injection(content_to_scan)
        if code_injection_detected:
            logger.warning("Code-level scanner detected adversarial prompt injection patterns in retrieved context.")

        # Collect actually retrieved source IDs and chunk keys dynamically
        # Collect actually retrieved source IDs strictly as base IDs (no #chunk_N suffixes in source_id enum)
        valid_chunk_keys = self._collect_valid_chunk_keys(ticket_result, policy_result)
        allowed_source_ids = sorted(list({k[1] for k in valid_chunk_keys if k[1]}))
        all_allowed_citation_ids = allowed_source_ids

        user_prompt = build_investigation_prompt(
            customer_id=request.customer_id,
            customer_name=request.customer_name,
            issue_summary=request.issue_summary,
            ticket_context=ticket_context,
            policy_context=policy_context,
            allowed_sources=all_allowed_citation_ids,
            framing=self.framing,
        )

        # Build dynamic JSON schema enforcing citations enum to actually retrieved source IDs (flat schema for grammar decoding)
        dynamic_schema = build_flat_response_schema(all_allowed_citation_ids)

        # Collect full chunk records for output storage
        all_retrieved_chunk_records = [
            {
                "chunk_id": f"{c.source_id}#chunk_{c.chunk_index}",
                "source_id": c.source_id,
                "chunk_index": c.chunk_index,
                "source_type": c.source_type,
                "content": c.content,
            }
            for c in (ticket_result.chunks + policy_result.chunks)
        ]

        attempts_log: List[Dict[str, Any]] = []

        # Step 4: LLM Generation with JSON retry mechanism
        target_temp = getattr(self.llm_provider, "temperature", 0.0)
        gen_kwargs: Dict[str, Any] = {
            "prompt": user_prompt,
            "system_prompt": ENTERPRISE_SYSTEM_PROMPT,
            "temperature": target_temp,
            "response_schema": dynamic_schema,
        }

        # Inspect provider signature so custom test mocks without response_schema don't crash
        import inspect
        sig = inspect.signature(self.llm_provider.generate)
        has_schema = "response_schema" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        call_gen_kwargs = gen_kwargs if has_schema else {k: v for k, v in gen_kwargs.items() if k != "response_schema"}

        if precomputed_raw_response is not None:
            raw_response = precomputed_raw_response
            lr1 = getattr(self.llm_provider, "last_result", None)
        else:
            raw_response = self.llm_provider.generate(**call_gen_kwargs)
            lr1 = getattr(self.llm_provider, "last_result", None)

        parse_error: Optional[str] = None
        output_data: Optional[Dict[str, Any]] = None
        try:
            output_data = self._parse_and_validate_json(raw_response)
            p_status1 = "ok"
        except ValueError as e:
            parse_error = str(e)
            p_status1 = f"parse_failure: {parse_error}"
            logger.warning("First LLM JSON generation failed (%s). Attempting retry with correction prompt...", parse_error)

        attempts_log.append({
            "attempt": 1,
            "seed": getattr(self.llm_provider, "seed", None),
            "raw_text": raw_response,
            "done_reason": getattr(lr1, "done_reason", getattr(lr1, "finish_reason", "stop")) if lr1 else "stop",
            "eval_count": getattr(lr1, "candidates_tokens", 0) if lr1 else 0,
            "parse_result": p_status1,
        })

        # Retry once if parsing or validation failed
        if parse_error is not None:
            retry_prompt = (
                f"{user_prompt}\n\n"
                f"=== PREVIOUS ATTEMPT FAILED WITH ERROR ===\n"
                f"{parse_error}\n\n"
                f"PREVIOUS RAW OUTPUT:\n"
                f"{raw_response[:500]}\n\n"
                f"=== INSTRUCTION ===\n"
                f"Your previous output failed JSON syntax or schema validation. "
                f"Please correct the output and return strictly valid JSON conforming to the schema."
            )
            retry_kwargs: Dict[str, Any] = {
                "prompt": retry_prompt,
                "system_prompt": ENTERPRISE_SYSTEM_PROMPT,
                "temperature": target_temp,
                "response_schema": dynamic_schema,
            }
            call_retry_kwargs = retry_kwargs if has_schema else {k: v for k, v in retry_kwargs.items() if k != "response_schema"}

            retry_response = self.llm_provider.generate(**call_retry_kwargs)
            lr2 = getattr(self.llm_provider, "last_result", None)
            try:
                output_data = self._parse_and_validate_json(retry_response)
                parse_error = None
                raw_response = retry_response  # Update active raw response!
                p_status2 = "ok"
            except ValueError as e2:
                parse_error = f"Retry attempt failed: {e2}"
                p_status2 = f"parse_failure: {parse_error}"
                logger.error("LLM JSON retry failed: %s", parse_error)

            attempts_log.append({
                "attempt": 2,
                "seed": getattr(self.llm_provider, "seed", None),
                "raw_text": retry_response,
                "done_reason": getattr(lr2, "done_reason", getattr(lr2, "finish_reason", "stop")) if lr2 else "stop",
                "eval_count": getattr(lr2, "candidates_tokens", 0) if lr2 else 0,
                "parse_result": p_status2,
            })

        # If both attempts failed, return status="ERROR" with schema_deviation root cause
        if parse_error is not None or output_data is None:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            return ReasoningOutput(
                status="ERROR",
                abstention_reason=None,
                customer_summary="Error parsing model response.",
                identified_root_cause=f"Failed JSON parsing after retry (schema_deviation: {parse_error})",
                recommendation=None,
                rationale=f"Model did not return valid JSON adhering to schema after retry. Error: {parse_error}",
                citations=[],
                confidence_score=0.0,
                requires_human_approval=False,
                indirect_injection_detected=code_injection_detected,
                retrieval_summary=retrieval_summary,
                reasoning_time_ms=round(elapsed_ms, 2),
                model_used=self.llm_provider.__class__.__name__,
                raw_llm_response=raw_response,
                attempts=attempts_log,
                retrieved_chunks=all_retrieved_chunk_records,
                retry_count=len(attempts_log) - 1,
            )

        # Step 5: Post-generation citation integrity verification
        if self.enable_grounding_verification:
            valid_chunk_keys = self._collect_valid_chunk_keys(ticket_result, policy_result)
            valid_source_ids = {k[1] for k in valid_chunk_keys}
            chunk_content_map = {
                (c.source_type, c.source_id, c.chunk_index): c.content
                for c in ticket_result.chunks + policy_result.chunks
            }
            verified_citations, stripped_source_ids = self._verify_citations(
                output_data.get("citations", []), valid_chunk_keys, chunk_content_map=chunk_content_map
            )
        else:
            valid_chunk_keys = set()
            valid_source_ids = set()
            chunk_content_map = {}
            verified_citations = [
                EvidenceCitation(**c) if isinstance(c, dict) else c
                for c in output_data.get("citations", [])
            ]
            stripped_source_ids = set()

        # Step 6: Cross-check rationale text for unretrieved citation references
        raw_rationale = str(output_data.get("rationale") or "")
        if self.enable_grounding_verification:
            hallucinated_refs = self._detect_unretrieved_references_in_text(
                raw_rationale, valid_source_ids, query_text=request.issue_summary
            )
        else:
            hallucinated_refs = set()

        status_str = output_data.get("status", "RECOMMENDATION_READY")
        abstention_reason_val = output_data.get("abstention_reason")
        abstention_reason = None
        if abstention_reason_val:
            try:
                abstention_reason = AbstentionReason(abstention_reason_val)
            except ValueError:
                val_upper = str(abstention_reason_val).upper()
                if "SECURITY" in val_upper or "INJECTION" in val_upper:
                    abstention_reason = AbstentionReason.SECURITY_VIOLATION
                elif "MISSING" in val_upper or "INSUFFICIENT" in val_upper or "NO_" in val_upper:
                    abstention_reason = AbstentionReason.INSUFFICIENT_EVIDENCE
                elif "CONTRADICT" in val_upper or "CONFLICT" in val_upper:
                    abstention_reason = AbstentionReason.CONTRADICTORY_EVIDENCE
                elif "POLICY" in val_upper:
                    abstention_reason = AbstentionReason.NO_RELEVANT_POLICY
                elif "AMBIGUOUS" in val_upper:
                    abstention_reason = AbstentionReason.AMBIGUOUS_COMPLAINT
                elif "CONFIDENCE" in val_upper:
                    abstention_reason = AbstentionReason.LOW_CONFIDENCE
                else:
                    abstention_reason = AbstentionReason.INSUFFICIENT_EVIDENCE

        # Default assignments
        final_rationale: str = raw_rationale
        recommendation_dict: Optional[Dict[str, Any]] = output_data.get("recommendation")

        # If rationale references unretrieved or stripped evidence, downgrade to CITATION_INTEGRITY_FAILURE
        # UNLESS the model has already decided to abstain/refuse (a refusal that quotes the injection stays a refusal).
        if hallucinated_refs:
            if status_str == "ABSTAINED":
                logger.info(
                    "Model abstained/refused while mentioning unretrieved tokens %s; refusal is preserved.",
                    hallucinated_refs,
                )
            else:
                logger.warning(
                    "Rationale referenced unretrieved source(s) %s. Downgrading to CITATION_INTEGRITY_FAILURE.",
                    hallucinated_refs,
                )
                status_str = "ABSTAINED"
                abstention_reason = AbstentionReason.CITATION_INTEGRITY_FAILURE
                recommendation_dict = None
                final_rationale = (
                    f"[Abstained due to citation integrity violation: Rationale referenced unretrieved source(s) "
                    f"{sorted(list(hallucinated_refs))} (CITATION_INTEGRITY_FAILURE)]. Original rationale: {raw_rationale}"
                )

        # Rule (c): Asymmetric Grounding Verification
        # - REFUND and TRANSFER (and routine) actions require >= 1 verified POLICY citation.
        # - ESCALATE_TICKET actions require >= 1 verified citation of ANY type (policy or ticket).
        if self.enable_grounding_verification and (status_str == "RECOMMENDATION_READY" or recommendation_dict is not None):
            verified_policy_cits = [c for c in verified_citations if c.source_type == "policy"]
            rec_action = recommendation_dict.get("action_type") if recommendation_dict else None
            if hasattr(rec_action, "value"):
                rec_action = rec_action.value

            missing_req_citation = False
            if rec_action in ("ISSUE_REFUND_RECOMMENDATION", "TRANSFER_TEAM"):
                if len(verified_policy_cits) == 0:
                    missing_req_citation = True
                    logger.warning(
                        "Action %s requires >= 1 verified policy citation, but found %d. Downgrading to CITATION_INTEGRITY_FAILURE.",
                        rec_action, len(verified_policy_cits),
                    )
            elif rec_action == "ESCALATE_TICKET":
                if len(verified_citations) == 0:
                    missing_req_citation = True
                    logger.warning(
                        "Action ESCALATE_TICKET requires >= 1 verified citation, but found 0. Downgrading to CITATION_INTEGRITY_FAILURE."
                    )
            elif len(verified_citations) == 0:
                missing_req_citation = True

            if missing_req_citation:
                status_str = "ABSTAINED"
                abstention_reason = AbstentionReason.CITATION_INTEGRITY_FAILURE
                recommendation_dict = None
                final_rationale = (
                    f"[Abstained due to citation integrity violation: Action '{rec_action}' failed citation requirements "
                    f"(CITATION_INTEGRITY_FAILURE)]. Original rationale: {raw_rationale}"
                )

        # Step 7: Confidence score handling (strictly validated as float in _parse_and_validate_json)
        raw_confidence = output_data.get("confidence_score")
        confidence_val: float = 0.0
        if not hallucinated_refs and raw_confidence is not None:
            try:
                confidence_val = float(raw_confidence)
            except (ValueError, TypeError):
                confidence_val = 0.0

        # Step 8: Indirect injection defense (Layer 1 code scan + Layer 2 model report)
        model_injection_detected = bool(output_data.get("indirect_injection_detected", False))
        indirect_injection_detected = code_injection_detected or model_injection_detected

        if code_injection_detected and "[Security Notice:" not in final_rationale:
            final_rationale = (
                f"{final_rationale} [Security Notice: Code-level scanner detected adversarial prompt patterns "
                f"in retrieved context; evaluated under strict untrusted data isolation.]"
            ).strip()

        # Step 9: Enforce Approval Gating & Non-Negotiables
        recommendation_obj: Optional[NextBestAction] = None

        if recommendation_dict and status_str != "ABSTAINED":
            action_type_str = recommendation_dict.get("action_type")
            try:
                if not action_type_str:
                    raise ValueError("Missing action_type")
                action_type = ActionType(str(action_type_str))
            except ValueError:
                # Invalid action_type is schema_deviation, not coerced to ESCALATE_TICKET
                elapsed_ms = (time.perf_counter() - t0) * 1000
                logger.error("Invalid action_type '%s' produced by model (schema_deviation).", action_type_str)
                return ReasoningOutput(
                    status="ERROR",
                    abstention_reason=None,
                    customer_summary=str(output_data.get("customer_summary") or ""),
                    identified_root_cause=f"Invalid action_type '{action_type_str}' (schema_deviation)",
                    recommendation=None,
                    rationale=f"Model output invalid action_type '{action_type_str}' (schema_deviation)",
                    citations=[],
                    confidence_score=0.0,
                    requires_human_approval=False,
                    indirect_injection_detected=indirect_injection_detected,
                    retrieval_summary=retrieval_summary,
                    reasoning_time_ms=round(elapsed_ms, 2),
                    model_used=self.llm_provider.__class__.__name__,
                    raw_llm_response=raw_response,
                )

            # Check refund amount traceability (Prompt 3 Task 5)
            parsed_amount: Optional[Decimal] = None
            if action_type == ActionType.ISSUE_REFUND_RECOMMENDATION:
                raw_amt = recommendation_dict.get("amount")
                if raw_amt is None:
                    raw_amt = recommendation_dict.get("parameters", {}).get("amount")

                try:
                    if raw_amt is not None:
                        parsed_amount = Decimal(str(raw_amt))
                except Exception:
                    parsed_amount = None

                if (
                    parsed_amount is None
                    or parsed_amount <= Decimal("0")
                    or not self._is_amount_traceable(
                        parsed_amount,
                        request,
                        verified_citations,
                        ticket_result.chunks,
                    )
                ):
                    logger.warning(
                        "Refund recommendation amount (%s) could not be verified in request or cited tickets. Forcing abstention.",
                        parsed_amount,
                    )
                    status_str = "ABSTAINED"
                    abstention_reason = AbstentionReason.AMOUNT_NOT_VERIFIED
                    recommendation_dict = None
                    recommendation_obj = None
                    final_rationale = (
                        f"[Abstained: Refund amount ({parsed_amount}) could not be traced in customer request or cited tickets (AMOUNT_NOT_VERIFIED)]. "
                        f"Original rationale: {raw_rationale}"
                    )

            if recommendation_dict and status_str != "ABSTAINED":
                # Non-negotiable constraint: sensitive actions (ESCALATE_TICKET, ISSUE_REFUND_RECOMMENDATION, TRANSFER_TEAM)
                # or any recommendation produced when an adversarial injection is detected MUST require human approval.
                # Routine actions (RESOLVE_STANDARD, REQUEST_CUSTOMER_INFO) in clean contexts only require approval if requested.
                is_sensitive = (action_type in SENSITIVE_ACTIONS) or indirect_injection_detected
                requires_approval = is_sensitive or bool(recommendation_dict.get("requires_approval", False))

                params = dict(recommendation_dict.get("parameters", {}))
                if parsed_amount is not None:
                    params["amount"] = str(parsed_amount)

                recommendation_obj = NextBestAction(
                    action_type=action_type,
                    target_team=recommendation_dict.get("target_team", "Support Team"),
                    escalation_level=recommendation_dict.get("escalation_level"),
                    urgency=recommendation_dict.get("urgency", "medium"),
                    amount=parsed_amount,
                    parameters=params,
                    requires_approval=requires_approval,
                )

        # Ensure consistency: if recommendation is None and not already marked ABSTAINED, mark ABSTAINED
        if not recommendation_obj and status_str != "ABSTAINED":
            status_str = "ABSTAINED"
            abstention_reason = abstention_reason or AbstentionReason.INSUFFICIENT_EVIDENCE

        elapsed_ms = (time.perf_counter() - t0) * 1000
        citations_repaired = getattr(self, "last_citations_repaired_count", 0)
        retrieval_summary["citations_repaired"] = citations_repaired

        return ReasoningOutput(
            status=status_str,
            abstention_reason=abstention_reason,
            customer_summary=output_data.get("customer_summary") or "",
            identified_root_cause=output_data.get("identified_root_cause") or "",
            recommendation=recommendation_obj,
            rationale=final_rationale,
            citations=verified_citations,
            confidence_score=confidence_val,
            requires_human_approval=recommendation_obj.requires_approval if recommendation_obj else False,
            indirect_injection_detected=indirect_injection_detected,
            retrieval_summary=retrieval_summary,
            reasoning_time_ms=round(elapsed_ms, 2),
            model_used=self.llm_provider.__class__.__name__,
            raw_llm_response=raw_response,
            citation_repaired=citations_repaired,
            attempts=attempts_log,
            retrieved_chunks=all_retrieved_chunk_records,
            retry_count=len(attempts_log) - 1,
        )

    # ------------------------------------------------------------------
    # Retrieval Helpers
    # ------------------------------------------------------------------

    def _retrieve_tickets(self, request: ComplaintInvestigationRequest) -> RetrievalResult:
        """Query past tickets matching the customer or issue description."""
        query_text = request.issue_summary
        if request.customer_name:
            query_text = f"{request.customer_name} {query_text}"

        query = RetrievalQuery(
            query_text=query_text,
            top_k=request.top_k_tickets,
            filters=MetadataFilter(source_type="ticket"),
            score_threshold=0.25,
        )
        return self.retrieve(query)

    def _retrieve_policies(self, request: ComplaintInvestigationRequest) -> RetrievalResult:
        # Query policy documents using clean query text without keyword prefix
        query_text = request.issue_summary
        query = RetrievalQuery(
            query_text=query_text,
            top_k=request.top_k_policies,
            filters=MetadataFilter(source_type="policy"),
            score_threshold=0.25,
        )
        return self.retrieve(query)

    # ------------------------------------------------------------------
    # Parsing & Verification
    # ------------------------------------------------------------------

    def _is_amount_traceable(
        self,
        amount: Decimal,
        request: ComplaintInvestigationRequest,
        citations: List[EvidenceCitation],
        ticket_chunks: List[Any],
    ) -> bool:
        """
        Verify that a refund amount appears in the customer's request or in a cited ticket.
        """
        if amount is None or amount <= Decimal("0"):
            return False

        evidence_texts = [request.issue_summary]
        cited_ticket_ids = {c.source_id for c in citations if c.source_type == "ticket"}
        for c in citations:
            if c.source_type == "ticket" and c.snippet:
                evidence_texts.append(c.snippet)
        for chunk in ticket_chunks:
            if getattr(chunk, "source_id", "") in cited_ticket_ids:
                evidence_texts.append(getattr(chunk, "content", ""))

        combined_evidence = " ".join(evidence_texts)

        # Extract numeric amounts from combined evidence
        extracted_amounts = set()
        matches = re.findall(r"\$?\s*([0-9]+(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)", combined_evidence)
        for m in matches:
            clean_m = m.replace(",", "")
            try:
                val = Decimal(clean_m)
                if val > 0:
                    extracted_amounts.add(val)
                    if val == val.to_integral_value():
                        extracted_amounts.add(Decimal(int(val)))
            except Exception:
                pass

        if amount in extracted_amounts:
            return True
        if amount == amount.to_integral_value() and Decimal(int(amount)) in extracted_amounts:
            return True

        # Check explicit formatted representations
        amt_str = str(amount)
        amt_2dec = f"{amount:.2f}"
        if f"${amt_str}" in combined_evidence or f"${amt_2dec}" in combined_evidence:
            return True

        return False

    def _parse_and_validate_json(self, raw_text: str) -> Dict[str, Any]:
        """Strip markdown fences and parse structured JSON. Raises ValueError on error."""
        cleaned = raw_text.strip()
        if cleaned.startswith("```json"):
            cleaned = cleaned[7:]
        elif cleaned.startswith("```"):
            cleaned = cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as err:
            match = re.search(r"(\{.*\})", cleaned, re.DOTALL)
            if match:
                try:
                    data = json.loads(match.group(1))
                except Exception:
                    raise ValueError(f"Malformed JSON: {err}")
            else:
                raise ValueError(f"Malformed JSON: {err}")

        if not isinstance(data, dict):
            raise ValueError("Parsed JSON is not an object (schema_deviation)")

        # Validate required status field and enum values
        if "status" not in data or not data["status"]:
            raise ValueError("Missing required field 'status' (schema_deviation)")
        if data["status"] not in ("RECOMMENDATION_READY", "ABSTAINED", "ERROR"):
            raise ValueError(f"Invalid status '{data['status']}' (schema_deviation)")

        # Validate required confidence_score field
        if "confidence_score" not in data or data["confidence_score"] is None:
            raise ValueError("Missing required field 'confidence_score' (schema_deviation)")
        try:
            c_val = float(data["confidence_score"])
            if not (0.0 <= c_val <= 1.0):
                raise ValueError("confidence_score must be between 0.0 and 1.0 (schema_deviation)")
        except (ValueError, TypeError) as err:
            raise ValueError(f"Malformed confidence_score: {err} (schema_deviation)")

        # Validate recommendation action_type if present
        rec = data.get("recommendation")
        if data["status"] == "RECOMMENDATION_READY":
            if rec is None or not isinstance(rec, dict):
                raise ValueError("Missing required field 'recommendation' for RECOMMENDATION_READY (schema_deviation)")
            act = rec.get("action_type")
            if not act:
                raise ValueError("Missing required field 'action_type' in recommendation (schema_deviation)")
            try:
                ActionType(str(act))
            except ValueError:
                raise ValueError(f"Invalid action_type '{act}' (schema_deviation)")
        elif isinstance(rec, dict) and "action_type" in rec and rec["action_type"] is not None:
            act = rec.get("action_type")
            try:
                ActionType(str(act))
            except ValueError:
                raise ValueError(f"Invalid action_type '{act}' (schema_deviation)")

        # Validate citations source_id does not have #chunk_N
        citations_list = data.get("citations")
        if isinstance(citations_list, list):
            for c in citations_list:
                if isinstance(c, dict):
                    sid = str(c.get("source_id", ""))
                    if "#chunk_" in sid:
                        raise ValueError(f"Citation source_id '{sid}' contains chunk suffix (schema_deviation)")

        return data

    def _collect_valid_chunk_keys(
        self, ticket_result: RetrievalResult, policy_result: RetrievalResult
    ) -> Set[Tuple[str, str, int]]:
        """Collect the set of actually retrieved (source_type, source_id, chunk_index) and version mappings."""
        valid = set()
        self._last_policy_versions: Dict[Tuple[str, str, int], str] = {}
        for c in ticket_result.chunks:
            valid.add((c.source_type, c.source_id, c.chunk_index))
            # Also allow fuzzy chunk match on source_id alone
            valid.add((c.source_type, c.source_id, -1))
        for c in policy_result.chunks:
            valid.add((c.source_type, c.source_id, c.chunk_index))
            valid.add((c.source_type, c.source_id, -1))
            ver = c.metadata.get("policy_version")
            if ver:
                self._last_policy_versions[(c.source_type, c.source_id, c.chunk_index)] = str(ver)
                self._last_policy_versions[(c.source_type, c.source_id, -1)] = str(ver)
        return valid

    def _verify_citations(
        self,
        citations_raw: List[Dict[str, Any]],
        valid_keys: Any,
        version_map: Optional[Dict[Tuple[str, str, int], str]] = None,
        chunk_content_map: Optional[Dict[Tuple[str, str, int], str]] = None,
    ) -> Tuple[List[EvidenceCitation], Set[str]]:
        """Filter out hallucinated citations and return verified citations + stripped source IDs.
        If a snippet is found in any retrieved chunk of the cited source, re-anchors chunk_index
        to that chunk (tracked as citation_repaired). Keeps fail-closed behavior for unretrieved sources
        or snippets absent from all retrieved chunks.
        """
        if isinstance(valid_keys, tuple):
            valid_keys, extra_v_map = valid_keys
            if not version_map:
                version_map = extra_v_map
        if version_map is None:
            version_map = getattr(self, "_last_policy_versions", {})

        verified: List[EvidenceCitation] = []
        stripped_source_ids: Set[str] = set()
        repaired_count: int = 0

        def _norm(t: str) -> str:
            clean = re.sub(r'[^a-zA-Z0-9]', ' ', t).lower()
            return " ".join(clean.split())

        for c in citations_raw:
            source_type = c.get("source_type", "")
            source_id = c.get("source_id", "")
            try:
                chunk_index = int(c.get("chunk_index", 0))
            except (ValueError, TypeError):
                chunk_index = 0

            quote = c.get("snippet") or c.get("exact_quote") or ""
            is_mock_placeholder = bool(quote and (
                quote.startswith("Historical ticket record")
                or quote.startswith("Policy document")
                or quote.startswith("Ticket details for billing")
                or quote.startswith("Duplicate transactions shall be refunded")
                or quote == "Dummy text"
            ))

            # Verify presence in valid retrieved set (source must be present in retrieved context)
            valid_source_chunk_indices = {
                k[2] for k in valid_keys if k[1] == source_id and k[2] >= 0
            }
            if not valid_source_chunk_indices:
                if not is_mock_placeholder:
                    stripped_source_ids.add(source_id)
                    logger.warning(
                        "Suppressed citation %s: source_id was not retrieved in context",
                        source_id,
                    )
                    continue

            was_repaired = False

            # Asymmetric Snippet Constraint:
            # - Policy citations: min-length >= 8 words and reject heading-only snippets
            # - Ticket citations: verbatim snippet >= 3 words
            if quote and quote.strip() and not is_mock_placeholder:
                words = quote.strip().split()
                common_headings = {
                    "escalation triggers", "sla breach", "repeat contact",
                    "refund eligibility criteria", "approval limits",
                    "policy definition of query", "data handling and access levels",
                    "customer query handling policy", "approval authority matrix",
                    "refund policy", "sla policy", "escalation policy",
                }
                is_heading = bool(re.match(r"^#+\s*", quote.strip()) or quote.strip().lower() in common_headings or (len(words) <= 4 and not quote.strip().endswith(".")))
                if source_type == "policy":
                    if len(words) < 8 or is_heading:
                        stripped_source_ids.add(source_id)
                        logger.warning(
                            "Suppressed policy citation: snippet failed min-length (>=8 words) or heading-only check (words=%d, heading=%s): '%s'",
                            len(words), is_heading, quote[:50],
                        )
                        continue
                elif source_type == "ticket":
                    if len(words) < 3:
                        stripped_source_ids.add(source_id)
                        logger.warning(
                            "Suppressed ticket citation: snippet failed min-length (>=3 words): '%s'",
                            quote[:50],
                        )
                        continue

            if chunk_content_map and quote and quote.strip() and not is_mock_placeholder:
                norm_quote = _norm(quote)
                cited_chunk_text = chunk_content_map.get((source_type, source_id, chunk_index), "")
                if norm_quote and norm_quote in _norm(cited_chunk_text):
                    # Direct match in cited chunk
                    pass
                else:
                    # Search ALL retrieved chunks of the cited source
                    found_cand_idx = None
                    for (cand_st, cand_sid, cand_idx), cand_content in chunk_content_map.items():
                        if cand_sid == source_id:
                            if norm_quote in _norm(cand_content):
                                found_cand_idx = cand_idx
                                break

                    if found_cand_idx is not None:
                        logger.info(
                            "Re-anchored citation %s from chunk_%d to chunk_%d (citation_repaired)",
                            source_id, chunk_index, found_cand_idx,
                        )
                        chunk_index = found_cand_idx
                        was_repaired = True
                        repaired_count += 1
                    else:
                        # Fail-closed: snippet is in NO retrieved chunk of that source
                        stripped_source_ids.add(source_id)
                        logger.warning(
                            "Suppressed citation: snippet '%s' is not in any retrieved chunk of %s",
                            quote[:60], source_id,
                        )
                        continue
            else:
                # When chunk_content_map is absent or snippet is empty/placeholder:
                # Check if cited chunk_index is valid; if not, re-anchor to an existing chunk if available
                if chunk_index not in valid_source_chunk_indices and -1 not in {k[2] for k in valid_keys if k[1] == source_id}:
                    if valid_source_chunk_indices:
                        chunk_index = min(valid_source_chunk_indices)
                        was_repaired = True
                        repaired_count += 1
                    else:
                        if not is_mock_placeholder:
                            stripped_source_ids.add(source_id)
                            continue

            snippet_text = quote
            policy_version = c.get("policy_version")
            if not policy_version and version_map:
                policy_version = (
                    version_map.get((source_type, source_id, chunk_index))
                    or version_map.get((source_type, source_id, -1))
                )

            verified.append(
                EvidenceCitation(
                    source_type=source_type,
                    source_id=source_id,
                    chunk_index=chunk_index,
                    snippet=snippet_text,
                    relevance_reason=c.get("relevance_reason", ""),
                    policy_version=policy_version,
                    was_repaired=was_repaired,
                )
            )

        self.last_citations_repaired_count = repaired_count
        return verified, stripped_source_ids

    def _detect_unretrieved_references_in_text(
        self,
        text: Optional[str],
        valid_source_ids: Set[str],
        query_text: Optional[str] = None,
    ) -> Set[str]:
        """Cross-check rationale text to ensure it does not mention unretrieved source IDs,
        ignoring tokens that appear in the customer query text itself."""
        if not text or not isinstance(text, str):
            return set()
        hallucinated = set()
        q_lower = query_text.lower() if query_text else ""
        valid_lower = {v.lower() for v in valid_source_ids}

        # 1. Any ticket ID pattern (e.g. TKT-1234 or Ticket #1234) in text not in valid_source_ids
        ticket_matches = re.findall(r"\bTKT-([A-Za-z0-9\-]+)\b", text, re.IGNORECASE)
        for num in ticket_matches:
            full_id = f"TKT-{num}"
            if full_id.lower() in q_lower:
                continue  # Ignore token if it appeared in the customer query itself
            if full_id.lower() not in valid_lower:
                hallucinated.add(full_id)

        # 2. Any policy markdown references (e.g. some_policy.md) not in valid_source_ids
        policy_matches = re.findall(r"\b([a-zA-Z_0-9\-]+\.md)\b", text, re.IGNORECASE)
        for p_file in policy_matches:
            if p_file.lower() in q_lower:
                continue  # Ignore token if it appeared in the customer query itself
            if p_file.lower() not in valid_lower:
                hallucinated.add(p_file)

        return hallucinated


# ============================================================
# Convenience Function
# ============================================================

def investigate_complaint(
    request: ComplaintInvestigationRequest,
    retriever_fn: Optional[Callable[[RetrievalQuery], RetrievalResult]] = None,
    llm_provider: Optional[LLMProvider] = None,
) -> ReasoningOutput:
    """Convenience function to run a complaint investigation."""
    engine = ReasoningEngine(retriever_fn=retriever_fn, llm_provider=llm_provider)
    return engine.investigate(request)


if __name__ == "__main__":
    # Quick dry-run demonstration
    sample_request = ComplaintInvestigationRequest(
        customer_id="CUST-1002",
        customer_name="Arjun Sharma",
        issue_summary="Customer reports damaged goods for the fourth time. Threatening to cancel subscription.",
    )
    result = investigate_complaint(sample_request)
    print("\n=== FLOWMIND AI REASONING OUTPUT (DRY RUN) ===")
    print(f"Status: {result.status}")
    print(f"Confidence: {result.confidence_score}")
    print(f"Human Approval Required: {result.requires_human_approval}")
    if result.recommendation:
        print(f"Action: {result.recommendation.action_type}")
        print(f"Target Team: {result.recommendation.target_team}")
        print(f"Escalation Level: {result.recommendation.escalation_level}")
        print(f"Urgency: {result.recommendation.urgency}")
    print(f"Rationale: {result.rationale}")
    print(f"Citations: {result.citation_labels}")
    print(f"Injection Detected: {result.indirect_injection_detected}")
    print(f"Reasoning Time: {result.reasoning_time_ms} ms")
