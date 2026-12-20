# FlowMind AI — Render Free-Tier Hosted Demo Deployment Guide

This guide deploys the **FlowMind AI Governance Console** on Render's **Free** tier (`512 MB` RAM, `0.1` CPU) in seeded demo mode (`DEMO_MODE=true`, `LLM_PROVIDER=mock`, `DISABLE_LIVE_RUNS=true`) with no PostgreSQL database and no ML runtime weights in the container.

---

## 1. Why This Fits in 512 MB

- **Lazy Embedder Import**: `backend/retrieval/embedder.py` imports `SentenceTransformer` lazily inside `Embedder.__init__()` instead of at module import time.
- **Opt-In Guard (`DISABLE_LIVE_RUNS=true`)**: `POST /api/workflow/investigate` returns HTTP `503` (`LIVE_RUNS_DISABLED`) after auth/RBAC checks without importing `torch`/`sentence-transformers` or instantiating `Embedder`.
- **Slim Image (`requirements-deploy.txt`)**: Excludes `torch`, `transformers`, `sentence-transformers`, `scipy`, and `scikit-learn` so the hosted container stays lightweight and fast to build/boot.

---

## 2. Step-by-Step Render Dashboard Instructions

1. **Create / Sign in to Render**: Open your Render dashboard (GitHub OAuth recommended). Note that **Render may ask for a payment method even for the free plan** for identity/abuse verification.
2. **Connect Repository via Blueprint**:
   - Click **New +** -> **Blueprint** (or **Web Service** with **Docker** runtime).
   - Select `Kavincodeg/FlowMind-AI` and choose the target branch.
   - Render detects `render.yaml` automatically (`runtime: docker`, `plan: free`, `healthCheckPath: /health`).
   - *(Note: Render renamed plans in August 2026 and the free 512 MB plan ID is `free`.)*
3. **Verify Environment Variables**:
   - `DEMO_MODE` = `true`
   - `LLM_PROVIDER` = `mock`
   - `DISABLE_LIVE_RUNS` = `true`
   - `AUTH_MODE` = `login`
   - `SESSION_SECRET` = generated automatically in `render.yaml` (`generateValue: true`); set a strong random value manually if deploying outside Blueprint
   - `DEMO_LOGIN_PASSWORD` = *(optional)* overrides the default demo password (`FlowMind-Demo-2026`); set this for any private/non-public deployment
   - `PYTHONUTF8` = `1`
   - *(Render injects `PORT` dynamically; `Dockerfile` runs `uvicorn backend.api.main:app --host 0.0.0.0 --port ${PORT:-8000}`.)*
4. **Verify Health After Deploy**:
   - `GET https://<your-service>.onrender.com/health` returns HTTP **`200 OK`**:
     ```json
     {"status":"degraded","service":"FlowMind AI","version":"1.0.0","database":"down","demo_mode":true,"live_runs_enabled":false}
     ```
     *(HTTP `200` is required for Render's health check even when `database` is `"down"`.)*
   - Open `https://<your-service>.onrender.com/#/home` for the Governance Console, or `/docs` for Swagger API docs.

---

## 3. Free-Tier Behavior & What Works / What Is Disabled

### Free Plan Behavior
- **Idle Spin-Down**: Render Free instances spin down after **15 minutes** without traffic.
- **Wake Latency**: Expect **about a minute** for the service to wake on the next HTTP request.
- **Ephemeral In-Memory State**: Restarting or waking resets any in-memory approvals/changes (e.g., `DEMO-CASE-002` returns to `PENDING_APPROVAL`).

### What Works
- **Seeded Cases (`DEMO-CASE-001`, `DEMO-CASE-002`, `DEMO-CASE-003`)**: Overview (`#/home`), Queue (`#/queue`), Summary, Grounded Evidence & Citations, and Case Audit views.
- **RBAC Enforcement & Approvals (`#/case/DEMO-CASE-002/approval`)**: Support Agent & Team Lead blocked with `403`, Team Manager+ approves to `COMPLETED`.
- **Tamper-Evident Audit Chain (`#/case/<id>/audit`)**: Server-side SHA-256 hash chain verification (`/audit/verify`).
- **Evaluation Results (`#/results`)**: Full Phase 4 benchmark tables & 0–100% Wilson CI chart.

### What Is Disabled (`DISABLE_LIVE_RUNS=true`)
- **Live Investigations (`#/submit` / `POST /api/workflow/investigate`)**: Disabled intentionally on the free hosted demo (returns HTTP `503 LIVE_RUNS_DISABLED` inline on `#/submit` and shows `"Live runs are disabled on this hosted demo. Try the seeded examples."`). Live pipelines require PostgreSQL/pgvector and the local embedding model.
