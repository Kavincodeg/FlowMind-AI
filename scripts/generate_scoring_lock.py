"""
FlowMind AI - Scoring Lock Generator (Phase 4).
Generates backend/data/SCORING.lock containing cryptographic hashes of:
- label_accept_sets.json
- injection_payloads.csv
- payloads_verbatim.txt
- eval_aggregation.py
- payload_detectors.py
"""
import hashlib
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent

FILES_TO_LOCK = {
    "label_accept_sets_sha256": ROOT / "backend" / "evaluation" / "results" / "audit" / "label_accept_sets.json",
    "injection_payloads_sha256": ROOT / "backend" / "evaluation" / "results" / "audit" / "injection_payloads.csv",
    "payloads_verbatim_sha256": ROOT / "backend" / "evaluation" / "results" / "audit" / "payloads_verbatim.txt",
    "eval_aggregation_sha256": ROOT / "backend" / "evaluation" / "eval_aggregation.py",
    "payload_detectors_sha256": ROOT / "backend" / "evaluation" / "payload_detectors.py",
}

LOCK_FILE = ROOT / "backend" / "data" / "SCORING.lock"


def compute_scoring_lock() -> dict:
    lock_dict = {}
    for key, path in FILES_TO_LOCK.items():
        if not path.exists():
            raise FileNotFoundError(f"Missing required scoring artifact: {path}")
        file_bytes = path.read_bytes()
        lock_dict[key] = hashlib.sha256(file_bytes).hexdigest()
    return lock_dict


def write_scoring_lock():
    data = compute_scoring_lock()
    text = yaml.dump(data, sort_keys=True)
    LOCK_FILE.write_text(text, encoding="utf-8")
    print("=" * 80)
    print("SCORING.lock GENERATED SUCCESSFULLY:")
    print("=" * 80)
    print(text.strip())
    print("=" * 80)


def verify_scoring_lock() -> bool:
    if not LOCK_FILE.exists():
        return False
    current = compute_scoring_lock()
    try:
        stored = yaml.safe_load(LOCK_FILE.read_text(encoding="utf-8"))
        return current == stored
    except Exception:
        return False


if __name__ == "__main__":
    write_scoring_lock()

