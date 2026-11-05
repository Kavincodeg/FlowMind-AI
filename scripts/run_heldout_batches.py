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
7. Sleep: 5 minutes (300s) between batches.
8. Resilience: Auto-restarts up to 5 times on crash using --resume.
9. Aggregation: Aggregates results via eval_aggregation and prints final audit report.
"""
from __future__ import annotations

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
RESULTS_DIR = ROOT / "backend" / "evaluation" / "results"
CHECKPOINT_FILE = RESULTS_DIR / "checkpoint_held_out_pass1.json"
PYTHON_EXE = sys.executable

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("HeldOutBatchRunner")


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
    """Verifies that LABELS.lock exists and is non-empty."""
    if not LOCK_FILE.exists():
        logger.error(
            "GATE CHECK FAILED: backend/data/LABELS.lock does NOT exist! "
            "Execution is blocked until user gives explicit 'lock' confirmation."
        )
        return False
    lock_content = LOCK_FILE.read_text(encoding="utf-8").strip()
    if not lock_content or len(lock_content) < 32:
        logger.error("GATE CHECK FAILED: LABELS.lock is empty or invalid.")
        return False
    logger.info("LABELS.lock verified: %s", lock_content[:16] + "...")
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
        res = subprocess.run(cmd, cwd=str(ROOT))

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
        print("\n[STOPPED] Execution safely halted: LABELS.lock is missing.")
        print("Wait for explicit user 'lock' instruction before generating lock file.")
        sys.exit(1)

    # 2. Preflight Check
    preflight_script = ROOT / "scripts" / "preflight.py"
    pf_res = subprocess.run([PYTHON_EXE, str(preflight_script)], cwd=str(ROOT))
    if pf_res.returncode != 0:
        print("\n[STOPPED] Preflight check failed! Fix preflight issues before launching.")
        sys.exit(1)

    start_wall_clock = time.time()
    max_observed_gpu_temp = get_gpu_temperature()

    # 3. Execute 6 Batches of 8 queries
    TOTAL_BATCHES = 6
    BATCH_SLEEP_SECONDS = 300  # 5 minutes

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
            logger.info("All 48 held-out queries completed in Pass 1! Proceeding to final aggregation.")
            break

        if b < TOTAL_BATCHES:
            logger.info("Sleeping %d seconds (5 minutes) between batches for cooling...", BATCH_SLEEP_SECONDS)
            for remaining in range(BATCH_SLEEP_SECONDS, 0, -60):
                logger.info("Cooling countdown: %d seconds remaining...", remaining)
                time.sleep(min(60, remaining))

    total_wall_clock = time.time() - start_wall_clock
    logger.info("=" * 80)
    logger.info("HELD-OUT GENERATION & EVALUATION FINISHED")
    logger.info("Wall-clock time: %.1f seconds (%.2f minutes)", total_wall_clock, total_wall_clock / 60.0)
    logger.info("Max GPU Temperature observed: %d°C", max_observed_gpu_temp)
    logger.info("=" * 80)

    # 4. Run Aggregation Script
    agg_script = ROOT / "backend" / "evaluation" / "eval_aggregation.py"
    if agg_script.exists():
        logger.info("Running eval_aggregation.py on final evaluation results...")
        subprocess.run([PYTHON_EXE, str(agg_script)], cwd=str(ROOT))


if __name__ == "__main__":
    main()
