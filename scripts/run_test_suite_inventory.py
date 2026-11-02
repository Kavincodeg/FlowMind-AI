import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent

cmd = [
    r"C:\Users\Kavin\AppData\Local\Programs\Python\Python310\python.exe",
    "-m", "pytest",
    "backend/tests/",
    "-v",
    "--no-header"
]

res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)

# Parse output
file_counts = {}
current_file = None
passed_total = 0
failed_total = 0

for line in res.stdout.splitlines():
    if "::" in line:
        parts = line.split("::")
        fpath = parts[0].strip()
        status = line.split()[-2] if len(line.split()) >= 2 else "UNKNOWN"
        file_counts[fpath] = file_counts.get(fpath, 0) + 1
        if "PASSED" in line:
            passed_total += 1
        elif "FAILED" in line:
            failed_total += 1

print("=" * 80)
print("TEST SUITE INVENTORY & PER-FILE COUNTS")
print("=" * 80)
for fpath, cnt in sorted(file_counts.items()):
    print(f"  {fpath:<50}: {cnt:3d} tests")

print("-" * 80)
print(f"Total Test Files: {len(file_counts)}")
print(f"Total Passed:     {passed_total}")
print(f"Total Failed:     {failed_total}")
print("=" * 80)
