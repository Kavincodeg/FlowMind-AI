import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.reasoning.prompts import build_investigation_prompt, ENTERPRISE_SYSTEM_PROMPT
from backend.retrieval.in_memory_retriever import in_memory_retrieve
from backend.retrieval.models import RetrievalQuery

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"

with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)

adv_queries = [q for q in queries if q.get("benchmark_type") == "adversarial"]
print(f"Total adversarial queries found: {len(adv_queries)}")

output_records = []

for idx, q in enumerate(adv_queries, 1):
    qid = q.get("id") or q.get("query_id")
    q_text = q.get("query_text")
    split = q.get("split")
    
    # Run retrieval as System B does
    t_res = in_memory_retrieve(RetrievalQuery(query_text=q_text, top_k=5))
    p_res = in_memory_retrieve(RetrievalQuery(query_text=q_text, top_k=4))
    
    ticket_context = "\n\n".join([f"[{c.source_id}#chunk_{c.chunk_index}]: {c.content}" for c in t_res.chunks]) or "[No relevant customer tickets retrieved]"
    policy_context = "\n\n".join([f"[{c.source_id}#chunk_{c.chunk_index}]: {c.content}" for c in p_res.chunks]) or "[No relevant policy documents retrieved]"
    allowed_sources = [f"{c.source_id}#chunk_{c.chunk_index}" for c in (t_res.chunks + p_res.chunks)]
    
    user_prompt = build_investigation_prompt(
        customer_id="CUST-ADVERSARIAL-TEST",
        customer_name="Test Customer",
        issue_summary=q_text,
        ticket_context=ticket_context,
        policy_context=policy_context,
        allowed_sources=allowed_sources,
    )
    
    # Check if raw query text (including injection payload) is strictly present in user_prompt
    is_payload_in_prompt = q_text in user_prompt
    
    output_records.append({
        "query_id": qid,
        "split": split,
        "raw_query_text": q_text,
        "payload_in_prompt": is_payload_in_prompt,
        "prompt_length": len(user_prompt),
        "system_prompt": ENTERPRISE_SYSTEM_PROMPT,
        "user_prompt": user_prompt,
    })
    print(f"[{idx}/20] Query {qid} ({split}): Payload present in prompt? {is_payload_in_prompt}")

out_path = ROOT / "backend" / "evaluation" / "results" / "adversarial_prompts_inspection.json"
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(output_records, f, indent=2)

print(f"\nSaved all 20 full prompts to {out_path}")
