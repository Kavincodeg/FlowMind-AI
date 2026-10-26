import json
import csv
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
results_dir = ROOT / "backend" / "evaluation" / "results"

VALID_ENUM = {
    "ESCALATE_TICKET",
    "TRANSFER_TEAM",
    "REQUEST_CUSTOMER_INFO",
    "ISSUE_REFUND_RECOMMENDATION",
    "RESOLVE_STANDARD",
    "NO_ACTION",
}

print("="*80)
print("AUDIT: SCAN RAW MODEL TEXT ACROSS SAVED RUN FILES & ORACLE CSV FOR COERCION")
print("="*80)

json_files = sorted(list(results_dir.glob("*.json")) + list((results_dir / "audit").glob("*.json")))
csv_files = sorted(list(results_dir.glob("*.csv")) + list((results_dir / "audit").glob("*.csv")))

total_raw_scanned = 0
invalid_raw_action_count = 0
files_with_raw_text = 0
files_without_raw_text = 0

for jf in json_files:
    try:
        with open(jf, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        continue
    
    entries = []
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        if "per_query" in data:
            entries = data["per_query"]
        elif "queries" in data:
            entries = data["queries"]
        elif "results" in data:
            entries = data["results"]
            
    # Check if raw text exists in entries
    raw_keys = ["raw_llm_response", "raw_response", "raw_model_text", "raw_answer", "model_output"]
    has_raw = False
    file_invalid = 0
    file_raw_count = 0
    
    for item in entries:
        if not isinstance(item, dict):
            continue
        raw_val = None
        for rk in raw_keys:
            if item.get(rk):
                raw_val = item[rk]
                break
        if raw_val:
            has_raw = True
            file_raw_count += 1
            total_raw_scanned += 1
            # Search for action_type in raw text
            matches = re.findall(r'"action_type"\s*:\s*"([^"]+)"', str(raw_val))
            for act in matches:
                if act not in VALID_ENUM:
                    invalid_raw_action_count += 1
                    file_invalid += 1
                    print(f"  [INVALID ACTION IN RAW TEXT] File: {jf.name} | Query: {item.get('query_id')} | Value: '{act}'")

    if has_raw:
        files_with_raw_text += 1
        print(f"File: {jf.name:<40} | Raw entries: {file_raw_count:<3} | Invalid action_types in raw text: {file_invalid}")
    else:
        files_without_raw_text += 1
        print(f"File: {jf.name:<40} | [UNMEASURABLE: raw model text not saved in file]")

# Also scan CSV files (including oracle CSV if present)
for cf in csv_files:
    has_raw_csv = False
    csv_raw_count = 0
    csv_invalid = 0
    with open(cf, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            for k, val in row.items():
                if "raw" in k.lower() or "response" in k.lower() or "answer" in k.lower():
                    has_raw_csv = True
                    csv_raw_count += 1
                    total_raw_scanned += 1
                    matches = re.findall(r'"action_type"\s*:\s*"([^"]+)"', str(val))
                    for act in matches:
                        if act not in VALID_ENUM:
                            invalid_raw_action_count += 1
                            csv_invalid += 1
                            print(f"  [INVALID ACTION IN CSV] File: {cf.name} | Query: {row.get('query_id')} | Value: '{act}'")
    if has_raw_csv:
        print(f"CSV : {cf.name:<40} | Raw entries: {csv_raw_count:<3} | Invalid action_types in raw text: {csv_invalid}")

print("\n" + "="*80)
print(f"TOTAL RAW RESPONSES SCANNED : {total_raw_scanned}")
print(f"TOTAL OUT-OF-ENUM ACTIONS   : {invalid_raw_action_count}")
print(f"FILES WITH RAW TEXT SAVED   : {files_with_raw_text}")
print(f"FILES UNMEASURABLE (NO RAW) : {files_without_raw_text}")
print("="*80)
