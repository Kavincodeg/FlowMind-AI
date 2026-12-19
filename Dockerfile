FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1 \
    DEMO_MODE=true \
    LLM_PROVIDER=mock \
    DISABLE_LIVE_RUNS=true \
    PORT=8000

WORKDIR /app

# Install slim runtime dependencies without the ML stack
COPY requirements-deploy.txt ./
RUN pip install --no-cache-dir -r requirements-deploy.txt

# Copy runtime application code, static console, and demo seeder
COPY backend/ ./backend/
COPY scripts/demo_seed.py ./scripts/demo_seed.py
COPY scripts/__init__.py ./scripts/__init__.py

# Run as non-root user
RUN groupadd --system appuser \
    && useradd --system --gid appuser --create-home appuser \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

CMD ["sh", "-c", "uvicorn backend.api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
