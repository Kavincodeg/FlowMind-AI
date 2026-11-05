"""
FlowMind AI - Low-Load Held-Out Benchmark Runner (Phase 4).

Execution Protocol:
1. Gate: Requires backend/data/LABELS.lock to be present and verified.
2. Split: 48 unseen held-out test queries (split="test").
3. Configuration: runs=1, seed=42, temperature=0.3, systems A & B (C & D shared from B).
4. Mode: --no-judge (deterministic citation scanner checks only).
5. Batches: 6 batches of 8 queries with --resume and --batch-size 8.
6. Thermal Safety: Logs GPU temp (nvidia-smi) before/after each batch.
   If temp >= 85°C, pauses until temp falls below 70°C.
7. Keep-Awake: SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) via ctypes.
8. Cooldown: 120s cooldown sleep between batches.
9. Resilience: Auto-restarts up to 5 times on crash using --resume.
10. Strict Pre-registration: DO NOT run aggregation or report accuracy until SCORING.lock exists.
    Outputs completion log only.
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
LOCK_FILE = ROOT / "backend" / "data" / "LABELS.lock"
SCORING_LOCK_FILE = ROOT / "backend" / "data" / "SCORING.lock"
RESULTS_DIR = ROOT / "backend" / "evaluation" / "results"
CHECKPOINT_FILE = RESULTS_DIR / "checkpoint_held_out_pass1.json"
PYTHON_EXE = sys.executable

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("HeldOutBatchRunner")

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def acquire_keep_awake():
    """Prevents Windows system sleep/standby during benchmark execution."""
    try:
        prev = ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        logger.info("Windows keep-awake activated via SetThreadExecutionState (prev=0x%X)", prev)
    except Exception as e:
        logger.warning("Could not set Windows keep-awake state: %s", e)


def release_keep_awake():
    """Restores standard Windows sleep behavior on exit."""
    try:
        rel = ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
        logger.info("Windows keep-awake released via SetThreadExecutionState (rel=0x%X)", rel)
    except Exception as e:
        logger.warning("Could not release Windows keep-awake state: %s", e)


def get_gpu_temperature() -> int:
    """Reads current GPU temperature in Celsius via nvidia-smi."""
    try:
        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
        if res.returncode == 0 and res.stdout.strip():
            return int(res.stdout.strip().splitlines()[0].strip())
    except Exception as e:
        logger.warning("Could not read GPU temperature via nvidia-smi: %s", e)
    return -1


def enforce_thermal_limits(max_temp: int = 85, cool_temp: int = 70):
    """If GPU temperature reaches max_temp, pauses until it drops below cool_temp."""
    current_temp = get_gpu_temperature()
    if current_temp < 0:
        return
    if current_temp >= max_temp:
        logger.warning(
            "THERMAL GATE TRIGGERED: GPU temperature is %d°C (>= %d°C). Pausing for cooldown...",
            current_temp,
            max_temp,
        )
        while True:
            time.sleep(15)
            t = get_gpu_temperature()
            logger.info("Cooldown polling: GPU temperature is %d°C (target: < %d°C)", t, cool_temp)
            if t < 0 or t < cool_temp:
                logger.info("GPU cooled to %d°C. Resuming execution.", t)
                break


def verify_labels_lock() -> bool:
    """Verifies that LABELS.lock exists and is valid."""
    from scripts.generate_labels_lock import verify_lock_file
    if not LOCK_FILE.exists():
        logger.error(
            "GATE CHECK FAILED: backend/data/LABELS.lock does NOT exist! "
            "Execution is blocked until user gives explicit 'lock' confirmation."
        )
        return False
    if not verify_lock_file():
        logger.error("GATE CHECK FAILED: LABELS.lock verification failed!")
        return False
    logger.info("LABELS.lock verified successfully.")
    return True


def get_checkpoint_completed_count() -> int:
    """Reads number of completed queries from checkpoint file."""
    if not CHECKPOINT_FILE.exists():
        return 0
    try:
        with open(CHECKPOINT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return len(data.get("completed_queries_list", []))
    except Exception:
        return 0


def run_batch_iteration(batch_idx: int, max_restarts: int = 5) -> bool:
    """Runs one batch of 8 queries with crash retry and thermal logging."""
    logger.info("=" * 80)
    logger.info("STARTING HELD-OUT BATCH %d / 6", batch_idx)
    logger.info("=" * 80)

    # 1. Check thermal before batch
    t_before = get_gpu_temperature()
    logger.info("GPU temperature BEFORE batch %d: %d°C", batch_idx, t_before)
    enforce_thermal_limits(max_temp=85, cool_temp=70)

    restarts = 0
    completed_before = get_checkpoint_completed_count()
    logger.info("Checkpoint status before batch: %d / 48 queries completed", completed_before)

    while restarts <= max_restarts:
        cmd = [
            PYTHON_EXE,
            "-m", "backend.evaluation.runner",
            "--split", "held_out",
            "--runs", "1",
            "--resume",
            "--no-judge",
            "--batch-size", "8",
        ]

        logger.info("Invoking runner: %s (attempt %d)", " ".join(cmd), restarts + 1)
        sub_env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        res = subprocess.run(cmd, cwd=str(ROOT), env=sub_env)

        if res.returncode == 0:
            completed_after = get_checkpoint_completed_count()
            logger.info(
                "Batch %d execution completed successfully. Total completed: %d / 48 queries.",
                batch_idx,
                completed_after,
            )
            t_after = get_gpu_temperature()
            logger.info("GPU temperature AFTER batch %d: %d°C", batch_idx, t_after)
            enforce_thermal_limits(max_temp=85, cool_temp=70)
            return True
        else:
            restarts += 1
            logger.error("Runner crashed with return code %d. Restart %d / %d...", res.returncode, restarts, max_restarts)
            if restarts > max_restarts:
                logger.error("FATAL: Exceeded maximum allowed restarts (%d). Aborting.", max_restarts)
                return False
            time.sleep(10)

    return False


def main():
    print("=" * 80)
    print("FLOWMIND AI: LOW-LOAD HELD-OUT EVALUATION PROTOCOL (48 QUERIES, SEED 42)")
    print("=" * 80)

    # 1. Gate Check: LABELS.lock
    if not verify_labels_lock():
        print("\n[STOPPED] Execution safely halted: LABELS.lock is missing or invalid.")
        sys.exit(1)

    # 2. Preflight Check
    preflight_script = ROOT / "scripts" / "preflight.py"
    pf_res = subprocess.run([PYTHON_EXE, str(preflight_script)], cwd=str(ROOT))
    if pf_res.returncode != 0:
        print("\n[STOPPED] Preflight check failed! Fix preflight issues before launching.")
        sys.exit(1)

    acquire_keep_awake()

    start_wall_clock = time.time()
    max_observed_gpu_temp = get_gpu_temperature()
    total_restarts = 0

    try:
        TOTAL_BATCHES = 6
        BATCH_SLEEP_SECONDS = 120  # 120s cooldown between batches per instruction

        for b in range(1, TOTAL_BATCHES + 1):
            completed = get_checkpoint_completed_count()
            if completed >= 48:
                logger.info("All 48 queries already completed according to checkpoint.")
                break

            success = run_batch_iteration(b, max_restarts=5)
            if not success:
                logger.error("Batch %d failed to complete. Aborting.", b)
                sys.exit(1)

            cur_temp = get_gpu_temperature()
            if cur_temp > max_observed_gpu_temp:
                max_observed_gpu_temp = cur_temp

            completed_now = get_checkpoint_completed_count()
            if completed_now >= 48:
                logger.info("All 48 held-out queries completed in Pass 1!")
                break

            if b < TOTAL_BATCHES:
                logger.info("Cooling cooldown: sleeping %d seconds (120s) between batches...", BATCH_SLEEP_SECONDS)
                time.sleep(BATCH_SLEEP_SECONDS)

        # Final Pass to finalize evaluation run JSON if needed
        completed_final = get_checkpoint_completed_count()
        logger.info("Finalizing evaluation across completed queries (%d / 48)...", completed_final)
        final_cmd = [
            PYTHON_EXE,
            "-m", "backend.evaluation.runner",
            "--split", "held_out",
            "--runs", "1",
            "--resume",
            "--no-judge",
        ]
        sub_env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        res_final = subprocess.run(final_cmd, cwd=str(ROOT), env=sub_env)
        if res_final.returncode != 0:
            logger.error("Final evaluation pass returned non-zero code: %d", res_final.returncode)

    finally:
        release_keep_awake()

    total_wall_clock = time.time() - start_wall_clock

    # Inspect the latest held-out result file for completion log metrics ONLY
    run_files = sorted(RESULTS_DIR.glob("eval_run_held_out_*.json"), key=os.path.getmtime)
    if not run_files:
        run_files = sorted(RESULTS_DIR.glob("eval_run_test_*.json"), key=os.path.getmtime)

    calls_per_system = {"System_A": 0, "System_B": 0, "System_C": 0, "System_D": 0}
    failure_classes_by_sys = {"System_A": {}, "System_B": {}, "System_C": {}, "System_D": {}}
    harness_errors_count = 0

    if run_files:
        latest_file = run_files[-1]
        try:
            with open(latest_file, "r", encoding="utf-8") as f:
                rdata = json.load(f)
            pqr = rdata.get("per_query_results", [])
            for qitem in pqr:
                for sys_name, sinfo in qitem.get("systems", {}).items():
                    if sys_name in calls_per_system:
                        calls_per_system[sys_name] += 1
                        fc = sinfo.get("failure_class", "ok")
                        failure_classes_by_sys[sys_name][fc] = failure_classes_by_sys[sys_name].get(fc, 0) + 1
                        if fc == "harness_error":
                            harness_errors_count += 1
        except Exception as e:
            logger.warning("Could not read completion stats from %s: %s", latest_file, e)

    print("\n" + "=" * 80)
    print("HELD-OUT EVALUATION EXECUTION COMPLETION LOG (ACCURACY WITHHELD PENDING SCORING.lock)")
    print("=" * 80)
    print(f"Total Wall-Clock Time:   {total_wall_clock:.1f} s ({total_wall_clock / 60.0:.2f} min)")
    print(f"Max GPU Temperature:     {max_observed_gpu_temp} °C")
    print(f"Total Harness Errors:    {harness_errors_count}")
    print(f"Process Crashes/Retries: {total_restarts}")
    print("-" * 80)
    print("Calls Completed Per System:")
    for sname, count in calls_per_system.items():
        print(f"  {sname:<12}: {count} queries evaluated")
    print("-" * 80)
    print("Failure Classes Breakdown by System (Generation/Schema/Refusal):")
    for sname, fc_dict in failure_classes_by_sys.items():
        print(f"  {sname:<12}: {fc_dict}")
    print("=" * 80)
    print("NOTE: Aggregation script and accuracy numbers withheld until SCORING.lock is generated.")
    print("=" * 80)


if __name__ == "__main__":
    main()
