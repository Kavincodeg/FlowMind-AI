import hashlib
import json
import subprocess
import sys
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.reasoning.prompts import ENTERPRISE_SYSTEM_PROMPT
from backend.baseline.prompts import BASELINE_SYSTEM_PROMPT

from typing import Any, Dict

def sha256_str(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()

# Compute prompt hashes
b_prompt_hash = sha256_str(ENTERPRISE_SYSTEM_PROMPT.strip())
a_prompt_hash = sha256_str(BASELINE_SYSTEM_PROMPT.strip())

config_dict: Dict[str, Any] = {
    "models": {
        "generation": {
            "tag": "llama3.1:8b",
            "digest": "46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e",
        },
        "embedding": {
            "tag": "sentence-transformers/all-MiniLM-L6-v2",
            "digest": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        },
    },
    "alternative_models": [
        {
            "tag": "qwen2.5:7b",
            "digest": "845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e",
        }
    ],
    "sampling": {
        "temperature": 0.3,
        "num_ctx": 8192,
        "num_predict": 2048,
        "seed": 42,
    },
    "retrieval": {
        "strategy": "hybrid_dense_bm25_rrf",
        "k": 8,
        "score_threshold": 0.25,
        "policy_filter": True,
        "query_prefix": "",
    },
    "prompts": {
        "system_b_prompt_hash": b_prompt_hash,
        "system_a_prompt_hash": a_prompt_hash,
    },
}

# Deterministic canonical config hash
canonical_json = json.dumps(config_dict, sort_keys=True, separators=(",", ":"))
config_hash = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()

config_dict["config_hash"] = config_hash

yaml_path = ROOT / "eval_config.yaml"
with open(yaml_path, "w", encoding="utf-8") as f:
    yaml.dump(config_dict, f, sort_keys=False, default_flow_style=False)

print("=" * 80)
print(f"CREATED eval_config.yaml (CONFIG HASH: {config_hash})")
print("=" * 80)
print(yaml.dump(config_dict, sort_keys=False, default_flow_style=False))
