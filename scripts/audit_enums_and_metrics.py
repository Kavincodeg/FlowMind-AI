import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.reasoning.models import AbstentionReason

print("=" * 80)
print(f"AbstentionReason Enum ({len(AbstentionReason)} members):")
print("=" * 80)
for m in AbstentionReason:
    print(f"  {m.name:<30} = {m.value}")

