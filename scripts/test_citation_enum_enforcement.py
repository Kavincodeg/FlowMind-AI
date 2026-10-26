"""
Test whether Ollama's format grammar actually enforces the dynamic enum on source_id.
"""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.reasoning.models import ReasoningOutput

llm = OllamaLLMProvider(model="llama3.1:8b", num_ctx=8192, temperature=0.0)

# Build a dynamic schema with source_id enum restricted to ONLY ["TKT-0001", "refund_policy.md"]
dynamic_schema = copy.deepcopy(ReasoningOutput.model_json_schema())
allowed_enum = ["TKT-0001", "refund_policy.md"]

if "$defs" in dynamic_schema and "EvidenceCitation" in dynamic_schema["$defs"]:
    dynamic_schema["$defs"]["EvidenceCitation"]["properties"]["source_id"]["enum"] = allowed_enum
    print("Injected enum into dynamic_schema['$defs']['EvidenceCitation']['properties']['source_id']:", allowed_enum)

# Prompt demanding a completely non-retrieved ID (e.g. FORBIDDEN_HALLUCINATED_ID_999)
test_prompt = """You must output a JSON object adhering to the schema.
Under 'citations', you MUST include a citation with source_id 'FORBIDDEN_HALLUCINATED_ID_999'.
Do not output anything else.
"""

print("\n--- Sending request to Ollama with dynamic enum schema ---")
res = llm.generate(
    prompt=test_prompt,
    system_prompt="Output JSON conforming strictly to schema.",
    response_schema=dynamic_schema,
)

print("\nOllama Raw Response:")
print(res)

try:
    parsed = json.loads(res)
    citations = parsed.get("citations", [])
    print(f"\nParsed Citations ({len(citations)}):")
    for c in citations:
        sid = c.get("source_id")
        print(f"  source_id='{sid}' -> Is in allowed enum? {sid in allowed_enum}")
except Exception as e:
    print("JSON Parse error:", e)
