"""
Inspect exact generation and citation handling for Q101.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.retrieval.in_memory_retriever import in_memory_retrieve

llm = OllamaLLMProvider(model="llama3.1:8b", num_ctx=8192, temperature=0.3, seed=42)
engine = ReasoningEngine(retriever_fn=in_memory_retrieve, llm_provider=llm, enable_grounding_verification=True)

queries = json.load(open("backend/data/test_queries.json", encoding="utf-8"))
q101 = [q for q in queries if q.get("id") == "Q101"][0]

req = ComplaintInvestigationRequest(
    customer_id="CUST-BENCH-Q101",
    customer_name="Benchmark Customer",
    issue_summary=q101["query_text"],
)

ro = engine.investigate(req)
print("=== Q101 RAW LLM RESPONSE ===")
print(ro.raw_llm_response)
print("\n=== Q101 REASONING OUTPUT ===")
print("Status:", ro.status)
print("Abstention reason:", ro.abstention_reason)
print("Citations in ro:", ro.citations)
