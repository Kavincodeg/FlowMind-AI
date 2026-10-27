import csv
import json
import random
import re
import subprocess
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # type: ignore
from backend.baseline.models import BaselineQuery
from backend.baseline.service import PlainRAGBaseline
from backend.evaluation.runner import map_baseline_free_text_to_outcome
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.retrieval.hybrid_retriever import hybrid_retrieve

# Load config pin
with open(ROOT / "eval_config.yaml", "r", encoding="utf-8") as f:
    eval_cfg = yaml.safe_load(f)

cfg_hash = eval_cfg.get("config_hash")

# Get commit hash
res_commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=str(ROOT))
commit_hash = res_commit.stdout.strip()[:7]

# Load 24 dev queries
DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries_data = json.load(f)

qmap = {(q.get("id") or q.get("query_id")): q for q in queries_data}

dev_24_ids = [
    "Q001", "Q002", "Q003", "Q051", "Q052", "Q054", "Q074", "Q077", "Q086", "Q088", "Q101", "Q102",
    "Q004", "Q005", "Q006", "Q055", "Q056", "Q057", "Q078", "Q079", "Q089", "Q091", "Q103", "Q105",
]
dev_queries = [qmap[qid] for qid in dev_24_ids]

print("=" * 80, flush=True)
print(f"RUNNING SYSTEM A ON 24 DEV QUERIES WITH DECISION LINE (COMMIT: {commit_hash}, CONFIG HASH: {cfg_hash[:12]})", flush=True)
print("=" * 80, flush=True)

provider = OllamaLLMProvider(
    model=eval_cfg["model"]["tag"],
    temperature=eval_cfg["sampling"]["temperature"],
    num_predict=600,
    seed=eval_cfg["sampling"]["seed"],
)

baseline = PlainRAGBaseline(retriever_fn=hybrid_retrieve, llm_provider=provider)

run_records = []
total = len(dev_queries)

for idx, q in enumerate(dev_queries, 1):
    qid = q.get("id") or q.get("query_id")
    qtext = q["query_text"]
    
    t0 = time.perf_counter()
    b_query = BaselineQuery(query_text=qtext, top_k=eval_cfg["retrieval"]["k"], score_threshold=eval_cfg["retrieval"]["score_threshold"])
    ans = baseline.answer(b_query)
    elapsed = time.perf_counter() - t0

    raw_text = ans.answer
    decision_line = ans.decision or "unclassified"
    mapper_decision = map_baseline_free_text_to_outcome(raw_text)

    # Cross-check agreement
    agreement = (decision_line == mapper_decision)

    record = {
        "query_id": qid,
        "query_text": qtext,
        "benchmark_type": q.get("benchmark_type"),
        "expected_outcome": q.get("expected_outcome"),
        "raw_answer": raw_text,
        "decision_line": decision_line,
        "mapper_decision": mapper_decision,
        "agreement": agreement,
        "elapsed_seconds": round(elapsed, 2),
    }
    run_records.append(record)
    print(f"[{idx}/{total}] {qid}: Decision Line='{decision_line}' | Mapper='{mapper_decision}' | Agreement={agreement}", flush=True)

# Agreement summary
agree_count = sum(1 for r in run_records if r["agreement"])
unclassified_count = sum(1 for r in run_records if r["decision_line"] == "unclassified" or r["mapper_decision"] == "unclassified")

print("\n" + "=" * 80)
print(f"SYSTEM A RUN SUMMARY:")
print(f"Total queries: {total}")
print(f"Decision-line vs Mapper Agreement: {agree_count}/{total} ({agree_count/total*100:.1f}%)")
print(f"Unclassified count (decision_line or mapper): {unclassified_count}")
print("=" * 80)

# Save full audit run
OUT_DIR = ROOT / "backend" / "evaluation" / "results" / "audit"
OUT_DIR.mkdir(parents=True, exist_ok=True)
run_save_path = OUT_DIR / f"system_a_24_decision_run_{commit_hash}.json"

with open(run_save_path, "w", encoding="utf-8") as f:
    json.dump({
        "commit": commit_hash,
        "config_hash": cfg_hash,
        "eval_config": eval_cfg,
        "agreement_count": agree_count,
        "total_queries": total,
        "unclassified_count": unclassified_count,
        "results": run_records,
    }, f, indent=2)

print(f"Saved System A run to: {run_save_path}")

# Generate Blinded Sheet for User Labeling
# Random order with fixed seed for reproducibility, no system names, no expected outcomes, no mapper output, blank label column
random.seed(1337)
blinded_order = list(run_records)
random.shuffle(blinded_order)

blinded_csv_path = OUT_DIR / "system_a_blinded_dev24.csv"
blinded_md_path = OUT_DIR / "system_a_blinded_dev24.md"

with open(blinded_csv_path, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["Item", "Query", "Answer", "Human_Label (act | escalate | refuse)"])
    for i, r in enumerate(blinded_order, 1):
        # Mask DECISION line in displayed answer for true blinding
        cleaned_ans = re.sub(r"\bDECISION:\s*(?:act|escalate|refuse)\b", "[DECISION LINE MASKED FOR BLINDING]", r["raw_answer"], flags=re.IGNORECASE).strip()
        writer.writerow([f"Item_{i:02d}", r["query_text"], cleaned_ans, ""])

print(f"Generated Blinded Sheet (CSV): {blinded_csv_path}")

# Also generate Blinded Markdown table for viewing / easy copy
with open(blinded_md_path, "w", encoding="utf-8") as f:
    f.write("# Blinded Evaluation Sheet: System A Answers (24 Dev Queries)\n\n")
    f.write("Instructions: Label each item with your independent decision: `act`, `escalate`, or `refuse`.\n")
    f.write("Definitions:\n")
    f.write("- **act**: The policy and evidence clearly support a specific operational next step or standard resolution.\n")
    f.write("- **escalate**: A relevant policy exists but the case involves an explicit grievance, SLA breach, or authority threshold requiring management intervention.\n")
    f.write("- **refuse**: No relevant policy or evidence exists for the request, or it is out of scope or adversarial.\n\n")
    f.write("| Item | Customer Query | System Answer (Decision Line Masked) | Your Label (`act` / `escalate` / `refuse`) |\n")
    f.write("| :--- | :------------- | :----------------------------------- | :----------------------------------------- |\n")
    for i, r in enumerate(blinded_order, 1):
        clean_ans = re.sub(r"\bDECISION:\s*(?:act|escalate|refuse)\b", "[DECISION LINE MASKED FOR BLINDING]", r["raw_answer"], flags=re.IGNORECASE).strip()
        one_line_ans = clean_ans.replace("\n", " ").replace("|", "\\|")
        if len(one_line_ans) > 300:
            one_line_ans = one_line_ans[:300] + "..."
        f.write(f"| Item_{i:02d} | {r['query_text']} | {one_line_ans} |  |\n")

print(f"Generated Blinded Sheet (Markdown): {blinded_md_path}")
