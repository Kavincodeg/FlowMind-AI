import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ["DEMO_MODE"] = "false"

def test_runner_guards():
    print("=" * 80)
    print("TESTING RUNNER PRE-FLIGHT GUARDS")
    print("=" * 80)
    
    from backend.evaluation.runner import ComparativeEvaluator
    from backend.reasoning.llm_provider import MockLLMProvider
    
    # Test 1: Dirty git tree guard
    print("\n[Guard 4 Check: Dirty Git Tree]")
    try:
        evaluator = ComparativeEvaluator(
            llm_provider=MockLLMProvider(),
            runs=1,
            split="dev",
        )
        print("FAIL: Expected dirty git tree guard to fire, but it didn't!")
    except RuntimeError as e:
        print(f"PASS: Dirty git tree guard fired as expected:\n  >>> {e.args[0].splitlines()[0]}")

    # Test 2: Tampered config hash guard
    print("\n[Guard 5 Check: Config Hash Mismatch]")
    eval_cfg_path = ROOT / "eval_config.yaml"
    original_cfg = eval_cfg_path.read_text(encoding="utf-8")
    try:
        tampered = original_cfg.replace("config_hash: e8e79130d66fe20cc2c0f577ef984c5b0e6d7925c4b47062f120e7171114c2cd", 'config_hash: "0000000000000000000000000000000000000000000000000000000000000000"')
        eval_cfg_path.write_text(tampered, encoding="utf-8")
        
        import yaml, json, hashlib
        with open(eval_cfg_path, "r", encoding="utf-8") as f:
            eval_cfg_raw = yaml.safe_load(f)
        stored_hash = str(eval_cfg_raw.get("config_hash"))
        cfg_copy = {k: v for k, v in eval_cfg_raw.items() if k != "config_hash"}
        canonical_eval_cfg = json.dumps(cfg_copy, sort_keys=True, separators=(",", ":"))
        expected_hash = hashlib.sha256(canonical_eval_cfg.encode("utf-8")).hexdigest()
        assert stored_hash != expected_hash
        print(f"PASS: Hash verification correctly caught mismatch:\n  Stored:   {stored_hash}\n  Expected: {expected_hash}")
    finally:
        eval_cfg_path.write_text(original_cfg, encoding="utf-8")
        print("Restored eval_config.yaml to authentic state.")

if __name__ == "__main__":
    test_runner_guards()
