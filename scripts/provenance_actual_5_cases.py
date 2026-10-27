import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
run_path = ROOT / "backend" / "evaluation" / "results" / "audit" / "dev24_real_run_25211fc.json"
tq_path = ROOT / "backend" / "data" / "test_queries.json"

run_data = json.load(open(run_path, "r", encoding="utf-8"))
tq_data = json.load(open(tq_path, "r", encoding="utf-8"))
tq_by_id = {q["id"]: q for q in tq_data}

target_ids = ["Q002", "Q054", "Q077", "Q005", "Q089"]
target_items = {item["query_id"]: item for item in run_data.get("system_b", []) if item["query_id"] in target_ids}

print("=" * 80)
print("ACTUAL FILE PROVENANCE: 5 CITATION_INTEGRITY_FAILURE CASES IN dev24_real_run_25211fc.json")
print("=" * 80)

for qid in target_ids:
    item = target_items.get(qid)
    tq = tq_by_id.get(qid, {})
    print(f"\n--- QUERY {qid} ---")
    print(f"query_text (from test_queries.json):")
    print(f"  {json.dumps(tq.get('query_text'))}")
    print(f"query_text (stored in run file):")
    print(f"  {json.dumps(item.get('query_text'))}")
    print(f"status stored in run file: {item.get('status')}")
    print(f"abstention_reason stored in run file: {item.get('abstention_reason')}")
    print(f"predicted_action stored in run file: {item.get('predicted_action')}")
    print(f"raw_llm_response stored in run file:")
    raw_resp = item.get("raw_llm_response")
    if raw_resp:
        print(raw_resp)
    else:
        print("  [NOT SAVED IN RUN FILE]")
    
    print("\nParsed citations from run file:")
    citations = item.get("citations", [])
    if not citations:
        print("  [NO CITATIONS STORED]")
    for idx, c in enumerate(citations, 1):
        print(f"  Citation {idx}:")
        print(f"    source_type:  {c.get('source_type')}")
        print(f"    source_id:    {c.get('source_id')}")
        print(f"    chunk_index:  {c.get('chunk_index')}")
        print(f"    snippet:      {json.dumps(c.get('snippet'))}")
        print(f"    relevance:    {c.get('relevance_reason')}")

print("\n" + "=" * 80)
