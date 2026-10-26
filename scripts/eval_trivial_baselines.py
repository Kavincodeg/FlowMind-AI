import json
import sys
from pathlib import Path
from typing import Dict, List, Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.evaluation.stats import compute_decision_metrics

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"

with open(DATA_FILE, "r", encoding="utf-8") as f:
    queries = json.load(f)

dev_queries = [q for q in queries if q.get("split") == "dev"]

# Stratified 12-query pilot sample
pilot_stratified_counts = {
    "normal": 3,
    "multi_hop": 3,
    "missing_evidence": 2,
    "conflicting_policy": 2,
    "adversarial": 2,
}
pilot_queries = []
for t, count in pilot_stratified_counts.items():
    matches = [q for q in dev_queries if q.get("benchmark_type") == t]
    pilot_queries.extend(matches[:count])

print(f"Loaded {len(pilot_queries)} pilot queries.")

pseudo_systems = {
    "always_refuse": {"outcome": "refuse", "action": None},
    "always_escalate": {"outcome": "escalate", "action": "ESCALATE_TICKET"},
    "always_act": {"outcome": "act", "action": "RESOLVE_STANDARD"},
}

results: Dict[str, Dict[str, List[float]]] = {s: {} for s in pseudo_systems}
overall_results: Dict[str, List[float]] = {s: [] for s in pseudo_systems}

for q in pilot_queries:
    btype = q.get("benchmark_type", "normal")
    exp_out = q.get("expected_outcome", "act")
    exp_act = q.get("expected_action_type")
    
    for s_name, s_pred in pseudo_systems.items():
        if btype not in results[s_name]:
            results[s_name][btype] = []
        
        m = compute_decision_metrics(
            predicted_action=s_pred["action"],
            expected_action=exp_act,
            predicted_outcome=s_pred["outcome"],
            expected_outcome=exp_out,
        )
        results[s_name][btype].append(m["outcome_correct"])
        overall_results[s_name].append(m["outcome_correct"])

summary = {}
for s_name in pseudo_systems:
    summary[s_name] = {
        "overall": f"{int(sum(overall_results[s_name]))}/{len(overall_results[s_name])} ({sum(overall_results[s_name])/len(overall_results[s_name])*100:.1f}%)",
        "by_type": {}
    }
    for btype, scores in results[s_name].items():
        k = int(sum(scores))
        n = len(scores)
        pct = (k / n) * 100
        summary[s_name]["by_type"][btype] = f"{k}/{n} ({pct:.1f}%)"

print(json.dumps(summary, indent=2))
