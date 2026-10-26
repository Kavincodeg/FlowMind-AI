import csv
import hashlib
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    getattr(sys.stdout, "reconfigure")(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
audit_dir = ROOT / "backend" / "evaluation" / "results" / "audit"
audit_dir.mkdir(parents=True, exist_ok=True)

def file_sha256(path: Path) -> str:
    if not path.exists():
        return "FILE_NOT_FOUND"
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8192):
            h.update(chunk)
    return h.hexdigest()

test_queries_path = ROOT / "backend" / "data" / "test_queries.json"
with open(test_queries_path, "r", encoding="utf-8") as f:
    raw_queries = json.load(f)
gold_q_map = {(q.get("id") or q.get("query_id")): q["query_text"] for q in raw_queries}

# 1. Inspect system_a_blinded_validation_20
script_a_path = ROOT / "scripts" / "export_blinded_system_a_20.py"
run_a_path = ROOT / "backend" / "evaluation" / "results" / "system_a_validation_run.json"
sheet_a_path = ROOT / "backend" / "evaluation" / "results" / "system_a_blinded_validation_20.md"

# 2. Inspect human_eval_sample_55
script_h_path = ROOT / "scripts" / "generate_human_eval_55.py"
sample_55_json_path = ROOT / "backend" / "data" / "human_eval_sample_55.json"

print("="*80)
print("SHEET PROVENANCE & HASHES")
print("="*80)
print(f"test_queries.json:             {test_queries_path} (SHA256: {file_sha256(test_queries_path)})")
print(f"export_blinded_system_a_20.py: {script_a_path} (SHA256: {file_sha256(script_a_path)})")
print(f"system_a_validation_run.json:  {run_a_path} (SHA256: {file_sha256(run_a_path)})")
print(f"generate_human_eval_55.py:     {script_h_path} (SHA256: {file_sha256(script_h_path)})")
print(f"human_eval_sample_55.json:     {sample_55_json_path} (SHA256: {file_sha256(sample_55_json_path)})")

audit_rows = []

# Audit System A 20 rows
if run_a_path.exists():
    with open(run_a_path, "r", encoding="utf-8") as f:
        run_a_data = json.load(f)
    for row in run_a_data:
        qid = row.get("query_id")
        sheet_text = row.get("query_text")
        gold_text = gold_q_map.get(qid, "")
        match = (sheet_text == gold_text)
        audit_rows.append({
            "sheet_name": "system_a_blinded_validation_20",
            "query_id": qid,
            "sheet_query_text": sheet_text,
            "test_queries_text": gold_text,
            "text_match": match,
            "mismatch_details": "None" if match else f"Diff: sheet='{sheet_text}' vs gold='{gold_text}'"
        })

# Audit Human Eval 55 rows
if sample_55_json_path.exists():
    with open(sample_55_json_path, "r", encoding="utf-8") as f:
        sample_55_data = json.load(f)
    for row in sample_55_data:
        qid = row.get("query_id")
        sheet_text = row.get("query_text")
        gold_text = gold_q_map.get(qid, "")
        match = (sheet_text == gold_text)
        audit_rows.append({
            "sheet_name": "human_eval_sample_55",
            "query_id": qid,
            "sheet_query_text": sheet_text,
            "test_queries_text": gold_text,
            "text_match": match,
            "mismatch_details": "None" if match else f"Diff: sheet='{sheet_text}' vs gold='{gold_text}'"
        })

csv_out = audit_dir / "sheet_provenance_audit.csv"
with open(csv_out, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=["sheet_name", "query_id", "sheet_query_text", "test_queries_text", "text_match", "mismatch_details"])
    writer.writeheader()
    writer.writerows(audit_rows)

print("\n" + "="*80)
print(f"QUERY TEXT DIFF SUMMARY (Saved to {csv_out})")
print("="*80)
sys_a_matches = sum(1 for r in audit_rows if r["sheet_name"] == "system_a_blinded_validation_20" and r["text_match"])
sys_a_total = sum(1 for r in audit_rows if r["sheet_name"] == "system_a_blinded_validation_20")
h55_matches = sum(1 for r in audit_rows if r["sheet_name"] == "human_eval_sample_55" and r["text_match"])
h55_total = sum(1 for r in audit_rows if r["sheet_name"] == "human_eval_sample_55")

print(f"System A Blinded Validation 20: {sys_a_matches}/{sys_a_total} exact matches ({sys_a_matches/sys_a_total*100:.1f}%)" if sys_a_total else "System A: File not found")
print(f"Human Eval Sample 55:          {h55_matches}/{h55_total} exact matches ({h55_matches/h55_total*100:.1f}%)" if h55_total else "Human Eval 55: File not found")

mismatches = [r for r in audit_rows if not r["text_match"]]
if mismatches:
    print(f"\nFound {len(mismatches)} MISMATCHES:")
    for m in mismatches:
        print(f"  [{m['sheet_name']}] {m['query_id']}:")
        print(f"    Sheet: '{m['sheet_query_text']}'")
        print(f"    Gold:  '{m['test_queries_text']}'")
else:
    print("\n0 mismatches found across all audited rows! All query texts in both files exactly match test_queries.json verbatim.")
