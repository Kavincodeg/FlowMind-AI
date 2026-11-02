import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 1. Inspect task-12069.log for first-pass failures, retries, done_reason, eval_count
log_path = Path(r"C:\Users\Kavin\.gemini\antigravity-ide\brain\b2c00f93-bb34-43e2-847d-892d2e720440\.system_generated\tasks\task-12069.log")
log_text = log_path.read_text(encoding="utf-8", errors="replace")

print("=" * 80)
print("AUDIT: FIRST-PASS JSON FAILURES & RETRIES IN 24 DEV RUN")
print("=" * 80)

# Check for warnings like 'First LLM JSON generation failed' or 'Attempting retry'
retry_matches = re.findall(r"First LLM JSON generation failed \((.*?)\)\. Attempting retry", log_text)
print(f"Total retry trigger messages found in log: {len(retry_matches)}")
for m in retry_matches:
    print("  -> Failure reason:", m)

# 2. Inspect citations in System A and System B run files
b_run_path = ROOT / "backend" / "evaluation" / "results" / "audit" / "system_b_dev24_963b83d_e8e79130d66f.json"
a_run_path = ROOT / "backend" / "evaluation" / "results" / "audit" / "system_a_dev24_963b83d_e8e79130d66f.json"

b_data = json.load(open(b_run_path, "r", encoding="utf-8"))
a_data = json.load(open(a_run_path, "r", encoding="utf-8"))

print("\n" + "=" * 80)
print("AUDIT: CITATION SNIPPETS IN 24 SYSTEM B OUTPUTS")
print("=" * 80)

# Also check citations from raw_llm_response or log
# In system_b_dev24_963b83d_e8e79130d66f.json, check raw_response or raw_llm_response
print(f"Total System B records: {len(b_data['system_b'])}")
for r in b_data['system_b'][:5]:
    print(r['query_id'], "Repaired:", r.get('citations_repaired'), "Status:", r.get('status'), "Action:", r.get('predicted_action'))
