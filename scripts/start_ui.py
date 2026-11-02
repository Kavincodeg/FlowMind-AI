"""
FlowMind AI - Single-Command Local UI Server (Day 1 Task 4)
Starts the FastAPI backend and serves the local web interface on http://127.0.0.1:8000.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if __name__ == "__main__":
    import uvicorn

    os.environ["DEMO_MODE"] = "true"

    print("=" * 80)
    print("FLOWMIND AI - LOCAL GOVERNANCE DASHBOARD")
    print("Serving at:               http://127.0.0.1:8000")
    print("Swagger API documentation: http://127.0.0.1:8000/docs")
    print("Pre-seeded Scenarios:      Clean Act, Escalation ($300), Injection Refusal")
    print("=" * 80)

    uvicorn.run("backend.api.main:app", host="127.0.0.1", port=8000, reload=False)

