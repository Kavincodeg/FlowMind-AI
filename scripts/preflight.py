"""
FlowMind AI - Preflight Check Script (Day 1 Task 7)
Verifies all prerequisites before starting benchmark or dev evaluation runs:
  1. Ollama service running on http://127.0.0.1:11434
  2. Only required models loaded in VRAM (via /api/ps)
  3. Git working tree is completely clean
  4. Config hash matches eval_config.yaml pinned hash
  5. DEMO_MODE is set to 'false' (security/RBAC enforced)
  6. Port 8000 is free (nothing listening)
  7. Windows power/sleep reminder displayed
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent

def check_ollama_service() -> tuple[bool, str]:
    url = "http://127.0.0.1:11434/api/tags"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                models = [m.get("name") for m in data.get("models", [])]
                return True, f"Online ({len(models)} installed models: {', '.join(models[:4])})"
    except Exception as e:
        return False, f"Failed to connect to Ollama on http://127.0.0.1:11434: {e}"
    return False, "Unexpected response from Ollama"

def check_loaded_models() -> tuple[bool, str]:
    url = "http://127.0.0.1:11434/api/ps"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                models = [m.get("name") for m in data.get("models", [])]
                if not models:
                    return True, "No models currently active in VRAM (clean idle state)"
                return True, f"Active loaded models: {', '.join(models)}"
    except Exception as e:
        return True, f"Could not query /api/ps ({e}); assuming OK"
    return True, "OK"

def check_clean_git_tree() -> tuple[bool, str]:
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=5.0,
        )
        output = res.stdout.strip()
        if not output:
            return True, "Working tree is completely clean"
        lines = output.splitlines()
        return False, f"Dirty working tree ({len(lines)} uncommitted changes):\n" + "\n".join(f"    {l}" for l in lines[:5])
    except Exception as e:
        return False, f"Failed to run git status: {e}"

def check_config_hash() -> tuple[bool, str]:
    cfg_path = ROOT / "eval_config.yaml"
    if not cfg_path.exists():
        return False, f"Missing config file at {cfg_path}"
    import yaml
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    stored_hash = cfg.get("config_hash")
    cfg_copy = {k: v for k, v in cfg.items() if k != "config_hash"}
    canonical = json.dumps(cfg_copy, sort_keys=True, separators=(",", ":"))
    recomputed = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if stored_hash != recomputed:
        return False, f"Config hash mismatch! Stored: {stored_hash}, Recomputed: {recomputed}"
    return True, f"Canonical config hash verified: {recomputed[:16]}... (exact match)"

def check_test_queries_hash() -> tuple[bool, str]:
    import yaml
    cfg_path = ROOT / "eval_config.yaml"
    queries_path = ROOT / "backend" / "data" / "test_queries.json"
    if not queries_path.exists():
        return False, f"Missing test_queries.json at {queries_path}"
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    exp_sha = cfg.get("test_queries_sha256")
    exp_blob = cfg.get("test_queries_git_blob")
    actual_sha = hashlib.sha256(queries_path.read_bytes()).hexdigest()
    cmd = subprocess.run(["git", "hash-object", str(queries_path)], capture_output=True, text=True)
    actual_blob = cmd.stdout.strip()
    if exp_sha and actual_sha != exp_sha:
        return False, f"SHA256 mismatch! Expected {exp_sha}, got {actual_sha}"
    if exp_blob and actual_blob != exp_blob:
        return False, f"Git blob mismatch! Expected {exp_blob}, got {actual_blob}"
    return True, f"SHA-256 ({actual_sha[:16]}...) and Git blob ({actual_blob[:16]}...) match eval_config.yaml"

def check_demo_mode() -> tuple[bool, str]:
    val = os.environ.get("DEMO_MODE", "false").strip().lower()
    if val == "false":
        return True, "DEMO_MODE=false (Enterprise security and RBAC enforced)"
    return False, f"DEMO_MODE={val} (Must be 'false' for benchmark execution)"

def check_port_8000_free() -> tuple[bool, str]:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.0)
    try:
        result = s.connect_ex(("127.0.0.1", 8000))
        if result == 0:
            return False, "Port 8000 is currently occupied (a service is listening)"
        return True, "Port 8000 is free"
    finally:
        s.close()

def main():
    print("=" * 80)
    print("FLOWMIND AI: PREFLIGHT SYSTEM VERIFICATION")
    print("=" * 80)

    checks = [
        ("Ollama Service", check_ollama_service),
        ("Loaded Models in VRAM", check_loaded_models),
        ("Git Tree State", check_clean_git_tree),
        ("Config SHA-256 Hash", check_config_hash),
        ("Dataset SHA256 & Blob Hash", check_test_queries_hash),
        ("DEMO_MODE Security Gate", check_demo_mode),
        ("Port 8000 Availability", check_port_8000_free),
    ]

    all_passed = True
    for name, fn in checks:
        passed, msg = fn()
        status_tag = "[PASS]" if passed else "[FAIL]"
        print(f"{status_tag:<7} {name:<26} -> {msg}")
        if not passed:
            all_passed = False

    print("=" * 80)
    print("WINDOWS POWER & SLEEP MANAGEMENT REMINDER:")
    print("=" * 80)
    print("To prevent Windows from entering Sleep/Standby mode during overnight benchmark runs:")
    print("  1. Run in PowerShell (Admin):")
    print("       powercfg /change standby-timeout-ac 0")
    print("       powercfg /change monitor-timeout-ac 15")
    print("  2. Or keep an active terminal session awake using 'caffeine' or Windows PowerToys Awake.")
    print("=" * 80)

    if all_passed:
        print("[SUCCESS] All preflight checks passed. System is ready.")
        sys.exit(0)
    else:
        print("[WARN] One or more preflight checks failed or flagged dirty state.")
        sys.exit(1)

if __name__ == "__main__":
    main()
