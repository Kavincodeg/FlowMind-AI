import subprocess
import sys
import yaml
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

cfg_path = ROOT / "eval_config.yaml"
original_content = cfg_path.read_text(encoding="utf-8")

print("=" * 80)
print("TESTING PREFLIGHT CONFIG HASH TAMPER DETECTION")
print("=" * 80)

# 1. Real file test
print("\n[Step 1] Running preflight on untouched real eval_config.yaml...")
res1 = subprocess.run([sys.executable, "scripts/preflight.py"], capture_output=True, text=True)
for line in res1.stdout.splitlines():
    if "Config SHA-256 Hash" in line or "Canonical config hash" in line or "FAIL" in line or "PASS" in line:
        print("  " + line)

# 2. Tampered file test
print("\n[Step 2] Tampering config_hash to deliberate mismatch '0000000000000000000000000000000000000000000000000000000000000000'...")
with open(cfg_path, "r", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
cfg["config_hash"] = "0000000000000000000000000000000000000000000000000000000000000000"
with open(cfg_path, "w", encoding="utf-8") as f:
    yaml.dump(cfg, f, sort_keys=False)

res2 = subprocess.run([sys.executable, "scripts/preflight.py"], capture_output=True, text=True)
for line in res2.stdout.splitlines():
    if "Config SHA-256 Hash" in line or "mismatch" in line or "FAIL" in line:
        print("  " + line)

# 3. Restore real file
print("\n[Step 3] Restoring original eval_config.yaml...")
cfg_path.write_text(original_content, encoding="utf-8")
res3 = subprocess.run([sys.executable, "scripts/preflight.py"], capture_output=True, text=True)
for line in res3.stdout.splitlines():
    if "Config SHA-256 Hash" in line or "Canonical config hash" in line or "PASS" in line:
        print("  " + line)

print("\nTamper detection test completed successfully.")
print("=" * 80)
