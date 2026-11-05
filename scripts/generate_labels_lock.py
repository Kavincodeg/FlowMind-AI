"""
FlowMind AI - Label Lock Tool (Phase 4).
Generates backend/data/LABELS.lock containing:
- test_queries.json sha256 and git blob
- eval_config.yaml canonical hash
- system_b_prompt_hash and system_a_prompt_hash
- engine_commit
- canonical labels checksum over held-out & adversarial cases
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
CONFIG_FILE = ROOT / "eval_config.yaml"
LOCK_FILE = ROOT / "backend" / "data" / "LABELS.lock"


def compute_labels_checksum() -> str:
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        queries = json.load(f)

    target_cases = [q for q in queries if q.get("split") == "test" or q.get("benchmark_type") == "adversarial"]
    target_cases.sort(key=lambda x: x.get("id", x.get("query_id")))

    canonical_data = []
    for q in target_cases:
        canonical_data.append({
            "id": q.get("id"),
            "query_text": q.get("query_text"),
            "split": q.get("split"),
            "type": q.get("benchmark_type"),
            "expected_outcome": q.get("expected_outcome"),
            "expected_action_type": q.get("expected_action_type"),
            "expected_risk_level": q.get("expected_risk_level"),
            "expected_chunk_ids": sorted(q.get("expected_chunk_ids", [])),
        })

    serialized = json.dumps(canonical_data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def generate_lock_dict() -> dict:
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    queries_bytes = DATA_FILE.read_bytes()
    tq_sha256 = hashlib.sha256(queries_bytes).hexdigest()

    cmd = subprocess.run(["git", "hash-object", str(DATA_FILE)], capture_output=True, text=True)
    tq_git_blob = cmd.stdout.strip()

    cfg_copy = {k: v for k, v in cfg.items() if k != "config_hash"}
    canonical_cfg = json.dumps(cfg_copy, sort_keys=True, separators=(",", ":"))
    cfg_canonical_hash = hashlib.sha256(canonical_cfg.encode("utf-8")).hexdigest()

    labels_chk = compute_labels_checksum()

    return {
        "test_queries_sha256": tq_sha256,
        "test_queries_git_blob": tq_git_blob,
        "eval_config_canonical_hash": cfg_canonical_hash,
        "system_b_prompt_hash": cfg.get("prompts", {}).get("system_b_prompt_hash"),
        "system_a_prompt_hash": cfg.get("prompts", {}).get("system_a_prompt_hash"),
        "engine_commit": cfg.get("engine_commit"),
        "canonical_labels_checksum": labels_chk,
    }


def write_lock_file():
    lock_data = generate_lock_dict()
    canonical_lock_text = yaml.dump(lock_data, sort_keys=True)
    LOCK_FILE.write_text(canonical_lock_text, encoding="utf-8")
    print("=" * 80)
    print("LABELS.lock GENERATED SUCCESSFULLY:")
    print("=" * 80)
    print(canonical_lock_text.strip())
    print("=" * 80)


def verify_lock_file() -> bool:
    if not LOCK_FILE.exists():
        return False
    current_data = generate_lock_dict()
    try:
        stored_data = yaml.safe_load(LOCK_FILE.read_text(encoding="utf-8"))
        return current_data == stored_data
    except Exception:
        return False


if __name__ == "__main__":
    if "--verify" in sys.argv:
        if verify_lock_file():
            print("LABELS.lock is valid.")
            sys.exit(0)
        else:
            print("LABELS.lock mismatch or missing.")
            sys.exit(1)
    else:
        write_lock_file()
