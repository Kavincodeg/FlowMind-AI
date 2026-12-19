# FlowMind AI — Render Public Demo Deployment Guide

This guide describes how to deploy the **FlowMind AI Governance Console** on Render in read-only/seeded `DEMO_MODE=true` without a PostgreSQL database.

---

## 1. Memory Sizing & Recommended Instance

Empirical local measurement of `uvicorn backend.api.main:app --host 127.0.0.1 --port 8000` (`DEMO_MODE=true`, `LLM_PROVIDER=mock`):
- **Cold start to `/health`**: `21.87s`
- **Startup RSS (before any HTTP traffic)**: `579.8 MB`
- **After `#/home` + 3 seeded cases**: `580.4 MB` – `581.0 MB`
- **After one failed live submit**: `645.0 MB`

**Why `579.8 MB` at startup?** `backend/api/main.py` imports `routes` -> `orchestrator` -> `engine` -> `retriever` -> `backend/retrieval/embedder.py`, which runs `from sentence_transformers import SentenceTransformer` (`L16`), loading `transformers` and `torch` into RAM at boot.

- **Does the current repo fit in Render's 512 MB Free/Starter tier?** **No.** Without modifying backend code, a 512 MB container will OOM (`exit 137`) at startup.
- **Recommended out-of-the-box setup**: Use `render.yaml` (`plan: standard`, 2 GB RAM) + `Dockerfile` (`requirements-deploy.txt` with CPU-only PyTorch `torch==2.10.0+cpu`, avoiding CUDA GPU wheels).
- **Optional 512 MB path**: Apply the lazy-import diff in `backend/retrieval/embedder.py` (move `from sentence_transformers import SentenceTransformer` into `Embedder.__init__`) so seeded demos never load PyTorch; live submissions without a database still fail cleanly, or would load PyTorch if triggered.

---

## 2. Step-by-Step Render Dashboard Instructions

1. **Create a Render Account**: Sign in at Render (GitHub OAuth recommended).
2. **Connect Repository**: Click **New +** -> **Blueprint** (or **Web Service**) and connect `Kavincodeg/FlowMind-AI` (choose the target branch).
3. **Choose Instance Type**:
   - **Recommended (no code changes)**: Select **Standard (2 GB RAM)** as defined in `render.yaml`.
   - **Free / Starter (512 MB)**: Only select this if you have first applied the lazy-import modification to `backend/retrieval/embedder.py`.
4. **Configure Environment Variables** (pre-filled automatically if using `render.yaml` Blueprint):
   - `DEMO_MODE` = `true`
   - `LLM_PROVIDER` = `mock`
   - `PYTHONUTF8` = `1`
   - *(Render injects `PORT` automatically; `Dockerfile` binds `0.0.0.0:${PORT:-8000}`.)*
5. **Health Check Path**: Set to `/health`.
6. **First-Deploy Expectations**:
   - Initial Docker build takes ~2–4 minutes while installing CPU PyTorch and `sentence-transformers`.
   - Initial container boot takes ~20–25 seconds before `/health` responds.
   - If running on Render's **Free** tier (only viable after lazy-import), note Render spins instances down after **15 minutes of inactivity**, causing a ~20–50s cold wake-up on the next request (which also resets in-memory state of `DEMO-CASE-002` back to `PENDING_APPROVAL`).

---

## 3. Verifying the Deployed Demo

Once Render marks the deploy **Live**, verify:

1. **Health Endpoint**:
   ```text
   GET https://<your-service>.onrender.com/health
   ```
   Expected HTTP `200 OK`:
   ```json
   {"status":"degraded","service":"FlowMind AI","version":"1.0.0","database":"down","demo_mode":true}
   ```
   *(HTTP `200` with `"database": "down"` is expected when no PostgreSQL/pgvector database is attached; Render's HTTP health check passes on status `200`.)*
2. **Console UI**: Open `https://<your-service>.onrender.com/#/home`.
3. **Swagger API Docs**: Open `https://<your-service>.onrender.com/docs`.

---

## 4. What Works vs. What Fails Without a Database

### Works Without a Database
- **Overview (`#/home`)**: Summary stat cards, 6-step governance pipeline stepper, Needs Attention alerts, Guided Demo, and Recent Cases.
- **Queue (`#/queue`)**: All 3 pre-seeded demonstration scenarios (`DEMO-CASE-001`, `DEMO-CASE-002`, `DEMO-CASE-003`) with filters, search, sorting, and RBAC waiting indicators.
- **Seeded Case Inspection (`#/case/DEMO-CASE-001..003`)**:
  - Summary & pipeline progress stepper
  - Evidence & grounded citations (`DEMO-CASE-001`, `DEMO-CASE-002`) and abstention explanation (`DEMO-CASE-003`)
  - Interactive RBAC gate on `DEMO-CASE-002` ($300 refund: Support Agent & Team Lead blocked `403`, Team Manager+ approves to `COMPLETED`)
  - Tamper-evident SHA-256 audit timeline & server-side `/audit/verify`
- **Persona Switcher & `/api/users/personas`**: All 8 demo personas in `DEMO_MODE=true`.
- **Evaluation Results (`#/results`)**: Complete Phase 4 benchmark tables & 0–100% Wilson CI chart from `backend/static/results.json`.

### Fails Without a Database (Expected)
- **Live Submissions (`#/submit` / `POST /api/workflow/investigate`)**: Fail at evidence retrieval (`FAILED` status) because PostgreSQL/pgvector is not configured; the UI displays the failure panel and setup hint.
- **Embedding Model on Uncached Hosts**: `backend/retrieval/embedder.py` sets `HF_HUB_OFFLINE=1` by default (`os.environ.setdefault("HF_HUB_OFFLINE", "1")`). Without a pre-downloaded Hugging Face cache (`~/.cache/huggingface`), calling `get_embedder()` on a live submission raises an offline cache error before even reaching PostgreSQL unless `HF_HUB_OFFLINE=0` / `TRANSFORMERS_OFFLINE=0` is set or the model is baked into the image.
- **Live Vector Knowledge Search (`/api/knowledge/search`)**: Unavailable without pgvector.
- **`/health` DB Flag**: Reports `"status": "degraded"` and `"database": "down"` (HTTP `200`).
