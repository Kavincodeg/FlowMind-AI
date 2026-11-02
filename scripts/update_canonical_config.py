import hashlib
import json
import yaml
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

config_dict = {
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
        "seeds": [42, 43, 44],
        "seed_formula": "42 + run_idx",
    },
    "retrieval": {
        "strategy": "hybrid_dense_bm25_rrf",
        "k": 8,
        "score_threshold": 0.25,
        "policy_filter": True,
        "query_prefix": "",
    },
    "prompts": {
        "system_b_prompt_hash": "5eea05ab258742c084410c520d9c269624978848e13e8f5e301dde53ad1af33e",
        "system_a_prompt_hash": "72e63a2f4049c40addb01751cf15c7c5d5910aaa07a53ba1c087ede38999226e",
    },
    "engine_commit": "c9239974265b4f4f2b49c59ba6150888b081f556",
    "test_queries_sha256": "2ead74032f9d67c92023ff74d68d0d1649417e83c20b205e5a86405227649f70",
    "test_queries_git_blob": "497a88d254ca853f400d23266c156ca139406a03",
}

# Canonical hash of everything except config_hash
canonical_json = json.dumps(config_dict, sort_keys=True, separators=(",", ":"))
computed_hash = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()

config_dict["config_hash"] = computed_hash

cfg_path = ROOT / "eval_config.yaml"
with open(cfg_path, "w", encoding="utf-8") as f:
    yaml.dump(config_dict, f, sort_keys=False)

print(f"Computed Canonical Hash: {computed_hash}")
print(f"Updated eval_config.yaml successfully.")
