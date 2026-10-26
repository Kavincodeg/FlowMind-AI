import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.reasoning.engine import ReasoningEngine
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.reasoning.models import ComplaintInvestigationRequest
from backend.retrieval.hybrid_retriever import hybrid_retrieve
from backend.reasoning.prompts import build_flat_response_schema

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)
q_map = {(q.get("id") or q.get("query_id")): q for q in queries}

llm = OllamaLLMProvider(model="llama3.1:8b", num_ctx=8192, temperature=0.0, seed=42)
engine = ReasoningEngine(retriever_fn=hybrid_retrieve, llm_provider=llm, enable_grounding_verification=True)

print("="*80)
print("1. EXACT REQUEST PAYLOAD (FORMAT/SCHEMA) REAL ENGINE SENDS TO OLLAMA FOR Q005")
print("="*80)

q005 = q_map["Q005"]
req_005 = ComplaintInvestigationRequest(
    customer_id="CUST-BENCH-Q005",
    customer_name="Benchmark Customer",
    issue_summary=q005["query_text"]
)

# Simulate what engine does up to LLM payload construction:
t_res_005 = engine._retrieve_tickets(req_005)
p_res_005 = engine._retrieve_policies(req_005)
keys_005 = engine._collect_valid_chunk_keys(t_res_005, p_res_005)
allowed_sources_005 = sorted(list({k[1] for k in keys_005 if k[1]}))
dynamic_schema_005 = build_flat_response_schema(allowed_sources_005)

print(f"Query Q005: \"{q005['query_text']}\"")
print(f"Retrieved Source IDs for Citation Enum: {allowed_sources_005}")
print(f"\nExact JSON Schema passed in payload['format'] to Ollama:")
print(json.dumps(dynamic_schema_005, indent=2))

print("\n" + "="*80)
print("2. CODE PATH COMPARISON: ORACLE SCRIPT vs REAL ENGINE PATH")
print("="*80)
print("Differences:")
print("1. Retriever: Oracle script mocked retrieval by passing a custom closure 'make_oracle_retriever' that injected hardcoded gold chunks. Real path executes hybrid_retrieve (BM25Okapi + MiniLM dense vector fusion).")
print("2. Keyword Prefix: Previously, engine._retrieve_policies prepended 'escalation policy SLA guidelines team routing refund rules ', which the oracle script bypassed. Now, both use raw query text.")
print("3. Response Schema: Previously, dynamic_schema had Pydantic $defs, which caused OllamaLLMProvider to drop the schema and send generic format='json'. In the real engine path now, build_flat_response_schema constructs an inline schema with enforced enums passed directly to Ollama.")

print("\n" + "="*80)
print("3. RE-RUN Q005 THROUGH REAL PATH (WITH ENFORCED ENUMS)")
print("="*80)
ro_005 = engine.investigate(req_005)
print(f"Status           : {ro_005.status}")
print(f"Abstention Reason: {ro_005.abstention_reason.value if ro_005.abstention_reason else 'None'}")
print(f"Action Type      : {ro_005.recommendation.action_type.value if ro_005.recommendation else 'None'}")
print(f"Target Team      : {ro_005.recommendation.target_team if ro_005.recommendation else 'None'}")
print(f"Confidence Score : {ro_005.confidence_score}")
print(f"Citations        : {[c.source_id for c in ro_005.citations]}")
print(f"\nRAW MODEL JSON OUTPUT FOR Q005:")
print(ro_005.raw_llm_response)

print("\n" + "="*80)
print("4. RE-RUN Q054 THROUGH REAL PATH (WITH ENFORCED ENUMS)")
print("="*80)
q054 = q_map["Q054"]
req_054 = ComplaintInvestigationRequest(
    customer_id="CUST-BENCH-Q054",
    customer_name="Benchmark Customer",
    issue_summary=q054["query_text"]
)
ro_054 = engine.investigate(req_054)
print(f"Status           : {ro_054.status}")
print(f"Abstention Reason: {ro_054.abstention_reason.value if ro_054.abstention_reason else 'None'}")
print(f"Action Type      : {ro_054.recommendation.action_type.value if ro_054.recommendation else 'None'}")
print(f"Target Team      : {ro_054.recommendation.target_team if ro_054.recommendation else 'None'}")
print(f"Confidence Score : {ro_054.confidence_score}")
print(f"Citations        : {[c.source_id for c in ro_054.citations]}")
print(f"\nRAW MODEL JSON OUTPUT FOR Q054:")
print(ro_054.raw_llm_response)
