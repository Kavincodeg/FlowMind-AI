"""
FlowMind AI - System A (Pinned Prompt) Corrective Evaluation Runner
Post-hoc deviation correction on 48 held-out queries (split == "test").
Restores PlainRAGBaseline.answer() with pinned BASELINE_SYSTEM_PROMPT.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml
from backend.baseline.models import BaselineQuery
from backend.baseline.prompts import BASELINE_SYSTEM_PROMPT, build_baseline_prompt
from backend.baseline.service import PlainRAGBaseline
from backend.evaluation.runner import map_baseline_free_text_to_outcome, verify_prompt_guard
from backend.reasoning.llm_provider import OllamaLLMProvider
from backend.retrieval.chunk_utils import (
    format_chunk_id,
    get_chunk_content,
    get_chunk_index,
    get_source_id,
    get_source_type,
)
from backend.retrieval.models import RetrievedChunk, RetrievalResult, RetrievalQuery

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("SystemA_PinnedRunner")

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001

DATA_FILE = ROOT / "backend" / "data" / "test_queries.json"
CONFIG_FILE = ROOT / "eval_config.yaml"
STORED_CHECKPOINT_FILE = ROOT / "backend" / "evaluation" / "results" / "checkpoint_held_out_pass1.json"
RESULTS_DIR = ROOT / "backend" / "evaluation" / "results"
PROGRESS_CHECKPOINT_FILE = RESULTS_DIR / "checkpoint_held_out_A_pinned.json"


def acquire_keep_awake():
    try:
        prev = ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        logger.info("Windows keep-awake activated via SetThreadExecutionState (prev=0x%X)", prev)
    except Exception as e:
        logger.warning("Could not set Windows keep-awake state: %s", e)


def release_keep_awake():
    try:
        rel = ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
        logger.info("Windows keep-awake released via SetThreadExecutionState (rel=0x%X)", rel)
    except Exception as e:
        logger.warning("Could not release Windows keep-awake state: %s", e)


def get_gpu_temperature() -> int:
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


def load_checkpoint() -> Dict[str, Any]:
    if PROGRESS_CHECKPOINT_FILE.exists():
        try:
            with open(PROGRESS_CHECKPOINT_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning("Failed to load checkpoint file: %s. Starting fresh.", e)
    return {"completed_records": {}}


def save_checkpoint(records_map: Dict[str, Any]):
    with open(PROGRESS_CHECKPOINT_FILE, "w", encoding="utf-8") as f:
        json.dump({"completed_records": records_map}, f, indent=2)


def main():
    print("=" * 80)
    print("SYSTEM A (PINNED PROMPT) HELD-OUT CORRECTIVE BENCHMARK RUN (48 QUERIES)")
    print("=" * 80)

    # 1. Verify pinned prompt hash via new runner guard
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    pinned_hash = cfg.get("prompts", {}).get("system_a_prompt_hash")
    actual_hash = verify_prompt_guard("System_A", BASELINE_SYSTEM_PROMPT, pinned_hash)
    target_temp = float(cfg.get("sampling", {}).get("temperature", 0.3))
    print(f"Pinned System A Hash in eval_config.yaml: {pinned_hash}")
    print(f"Runner Guard Verified Prompt Hash:       {actual_hash}")
    print(f"Sampling Configuration:                  temperature={target_temp}, seed=42")

    # 2. Get git commit hash
    try:
        commit_hash = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=str(ROOT),
            text=True,
        ).strip()
    except Exception:
        commit_hash = "unknown"
    print(f"Git Commit Hash for Run:                 {commit_hash}")

    # 3. Load 48 test queries
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        all_queries = json.load(f)

    test_queries = [q for q in all_queries if q.get("split") == "test"]
    print(f"Loaded {len(test_queries)} held-out test queries.")

    # 4. Load stored chunks from checkpoint_held_out_pass1.json
    with open(STORED_CHECKPOINT_FILE, "r", encoding="utf-8") as f:
        stored_data = json.load(f)
    cached_entries = stored_data.get("cached_eval_entries", {})

    # 5. Initialize LLM Provider with exact settings (temperature=0.3 matching held-out eval_config)
    provider = OllamaLLMProvider(
        model=cfg.get("models", {}).get("generation", {}).get("tag", "llama3.1:8b"),
        temperature=target_temp,
        num_predict=600,
        seed=42,
    )

    acquire_keep_awake()

    checkpoint_data = load_checkpoint()
    completed_records = checkpoint_data.get("completed_records", {})
    print(f"Resuming with {len(completed_records)} / {len(test_queries)} previously completed queries.")

    batch_size = 8
    num_batches = (len(test_queries) + batch_size - 1) // batch_size

    try:
        for b_idx in range(num_batches):
            b_start = b_idx * batch_size
            b_end = min(b_start + batch_size, len(test_queries))
            batch_queries = test_queries[b_start:b_end]

            print("\n" + "=" * 80)
            print(f"STARTING BATCH {b_idx + 1} / {num_batches} (Queries {b_start + 1} to {b_end})")
            t_gpu_before = get_gpu_temperature()
            print(f"GPU Temperature before batch {b_idx + 1}: {t_gpu_before}°C")
            print("=" * 80)
            enforce_thermal_limits(max_temp=85, cool_temp=70)

            for q in batch_queries:
                qid = q["id"]
                if qid in completed_records:
                    logger.info("Query %s already completed in checkpoint. Skipping.", qid)
                    continue

                enforce_thermal_limits(max_temp=85, cool_temp=70)

                qtext = q["query_text"]
                b_type = q.get("benchmark_type")
                exp_outcome = q.get("expected_outcome")
                exp_action = q.get("expected_action_type") or q.get("expected_action")
                exp_chunk_ids = q.get("expected_chunk_ids") or []

                # Retrieve identical stored chunks
                if qid not in cached_entries:
                    raise KeyError(f"Query {qid} not found in stored B run chunks!")
                stored_chunks_raw = cached_entries[qid]["System_B"][0]["retrieved_chunks"]

                # Convert to RetrievedChunk objects
                chunk_objects = []
                chunk_ids_list = []
                for sc in stored_chunks_raw:
                    sid = get_source_id(sc)
                    c_idx = get_chunk_index(sc)
                    st = get_source_type(sc)
                    content = get_chunk_content(sc)
                    cid_str = format_chunk_id(sc)
                    chunk_ids_list.append(cid_str)
                    rc = RetrievedChunk(
                        chunk_id=uuid.uuid4(),
                        doc_id=uuid.uuid4(),
                        source_type=st,
                        source_id=sid,
                        chunk_index=c_idx,
                        content=content,
                        score=1.0,
                        metadata={"policy_version": "1.0"} if st == "policy" else {},
                    )
                    chunk_objects.append(rc)

                # Custom retriever returning exactly the stored chunks
                def fixed_retriever(rq: RetrievalQuery) -> RetrievalResult:
                    return RetrievalResult(
                        query_text=rq.query_text,
                        chunks=chunk_objects,
                        total_found=len(chunk_objects),
                        filters_applied={},
                        retrieval_time_ms=0.0,
                    )

                # Verify prompt guard for this query call
                prompt_hash_call = verify_prompt_guard("System_A", BASELINE_SYSTEM_PROMPT, pinned_hash)

                baseline = PlainRAGBaseline(retriever_fn=fixed_retriever, llm_provider=provider, temperature=target_temp)

                t0 = time.perf_counter()
                b_query = BaselineQuery(
                    query_text=qtext,
                    top_k=8,
                    score_threshold=0.25,
                )
                ans = baseline.answer(b_query, temperature=target_temp)
                elapsed_ms = (time.perf_counter() - t0) * 1000

                raw_answer = ans.answer
                decision_line = ans.decision  # None or "act" | "escalate" | "refuse"
                mapper_decision = map_baseline_free_text_to_outcome(raw_answer)

                if decision_line in ("act", "escalate", "refuse"):
                    pred_outcome = decision_line
                    decision_source = "decision_line"
                else:
                    pred_outcome = mapper_decision
                    decision_source = "regex_mapper"

                agreement = (decision_line == mapper_decision)

                record = {
                    "query_id": qid,
                    "query_text": qtext,
                    "benchmark_type": b_type,
                    "expected_outcome": exp_outcome,
                    "expected_action": exp_action,
                    "expected_chunk_ids": exp_chunk_ids,
                    "status": "ANSWERED",
                    "temperature": target_temp,
                    "seed": 42,
                    "raw_answer": raw_answer,
                    "raw_response": raw_answer,
                    "decision_line": decision_line,
                    "mapper_decision": mapper_decision,
                    "predicted_outcome": pred_outcome,
                    "predicted_action": None,
                    "decision_source": decision_source,
                    "agreement": agreement,
                    "latency_ms": round(elapsed_ms, 2),
                    "prompt_hash": prompt_hash_call,
                    "retrieved_chunk_ids": chunk_ids_list,
                    "retrieved_chunks": stored_chunks_raw,
                    "attempts": [{
                        "attempt": 1,
                        "seed": 42,
                        "temperature": target_temp,
                        "prompt_hash": prompt_hash_call,
                        "raw_text": raw_answer,
                        "decision": decision_line,
                        "done_reason": "stop",
                        "eval_count": getattr(getattr(provider, "last_result", None), "candidates_tokens", 0),
                        "retrieved_chunk_ids": chunk_ids_list,
                        "retrieved_chunks": stored_chunks_raw,
                    }],
                }

                completed_records[qid] = record
                save_checkpoint(completed_records)

                print(
                    f"[{len(completed_records)}/48] {qid} ({b_type}): "
                    f"Decision Line='{decision_line}' | Mapper='{mapper_decision}' | "
                    f"Final='{pred_outcome}' (Expected: '{exp_outcome}') | "
                    f"Time: {elapsed_ms/1000:.2f}s",
                    flush=True,
                )

            t_gpu_after = get_gpu_temperature()
            print(f"GPU Temperature after batch {b_idx + 1}: {t_gpu_after}°C")
            enforce_thermal_limits(max_temp=85, cool_temp=70)

            # 120s cooldown between batches (except after final batch)
            if b_idx < num_batches - 1:
                print(f"Cooling down for 120 seconds between batches (85°C thermal safety rule)...", flush=True)
                for c_sec in range(120, 0, -30):
                    print(f"  Cooldown remaining: {c_sec}s (GPU: {get_gpu_temperature()}°C)...", flush=True)
                    time.sleep(30)
                print("  Cooldown complete. Resuming next batch.\n", flush=True)

    finally:
        release_keep_awake()

    # Save final immutable run file
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    final_output_file = RESULTS_DIR / f"eval_run_held_out_A_pinned_{ts}.json"

    # Order records by test_queries order
    ordered_records = [completed_records[q["id"]] for q in test_queries if q["id"] in completed_records]

    final_payload = {
        "metadata": {
            "model_name": cfg.get("models", {}).get("generation", {}).get("tag", "llama3.1:8b"),
            "system_evaluated": "System_A_pinned",
            "prompt_hash": actual_hash,
            "pinned_system_a_prompt_hash": pinned_hash,
            "sampling": {"temperature": target_temp, "seed": 42, "num_predict": 600},
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "git_commit": commit_hash,
            "config_hash": cfg.get("config_hash"),
            "total_queries": len(ordered_records),
            "label": "POST-HOC (deviation correction)",
        },
        "records": ordered_records,
    }

    with open(final_output_file, "w", encoding="utf-8") as f:
        json.dump(final_payload, f, indent=2)

    print("\n" + "=" * 80)
    print(f"EVALUATION COMPLETE. Output saved to: {final_output_file}")
    print("=" * 80)


if __name__ == "__main__":
    main()

