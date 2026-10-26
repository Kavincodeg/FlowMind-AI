import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
POLICIES_DIR = ROOT / "backend" / "data" / "policies"
TICKETS_FILE = ROOT / "backend" / "data" / "synthetic" / "tickets.json"

import sys
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.evaluation.runner import CHUNK_ALIAS_MAP

with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)

# Collect existing policies on disk
policy_files = set(p.name for p in POLICIES_DIR.glob("*.md"))

# Collect existing tickets on disk
with open(TICKETS_FILE, "r", encoding="utf-8") as f:
    tickets_data = json.load(f)
ticket_ids = set()
for t in tickets_data:
    ticket_ids.add(t.get("ticket_id"))
    ticket_ids.add(t.get("id"))

print("=== 1. AUDIT OF EXPECTED CHUNK IDS ACROSS ALL 120 QUERIES ===")
unresolved_raw = {}
unresolved_after_alias = {}

for q in queries:
    qid = q.get("id") or q.get("query_id")
    for exp in q.get("expected_chunk_ids", []):
        base = exp.split("#")[0]
        # Check raw resolution
        is_policy = base in policy_files
        is_ticket = base in ticket_ids
        if not (is_policy or is_ticket):
            unresolved_raw.setdefault(base, []).append(qid)
            
        # Check after alias map
        alias_mapped = CHUNK_ALIAS_MAP.get(base, base)
        is_policy_alias = alias_mapped in policy_files
        is_ticket_alias = alias_mapped in ticket_ids
        if not (is_policy_alias or is_ticket_alias):
            unresolved_after_alias.setdefault(base, {"mapped_to": alias_mapped, "queries": []})
            unresolved_after_alias[base]["queries"].append(qid)

print("Unresolved raw (before alias map):", len(unresolved_raw))
for k, v in unresolved_raw.items():
    print(f"  - {k}: {len(v)} queries ({v[:5]})")

print("\nUnresolved after alias map:", len(unresolved_after_alias))
for k, v in unresolved_after_alias.items():
    print(f"  - {k} (mapped to {v['mapped_to']}): {len(v['queries'])} queries ({v['queries'][:5]})")

print("\n=== 2. AUDIT OF ALL 15 CONFLICTING-POLICY QUERIES (Q086 - Q100) ===")
conflict_queries = [q for q in queries if q.get("benchmark_type") == "conflicting_policy"]
print(f"Found {len(conflict_queries)} conflicting policy queries:")

for q in conflict_queries:
    qid = q.get("id") or q.get("query_id")
    split = q.get("split")
    txt = q.get("query_text")
    exp = q.get("expected_chunk_ids", [])
    print(f"\n[{qid}] ({split}): {txt}")
    print(f"  Expected chunk IDs: {exp}")
