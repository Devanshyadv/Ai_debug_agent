"""FastAPI REST API for the AI Debug Agent."""

from __future__ import annotations

import asyncio
import gc
import logging
import os
import sys
from pathlib import Path
from typing import Any

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).parent))
load_dotenv()  # Load .env file for local dev (no-op in production where env vars are set directly)

from core.models import DebugSession, FixCandidate
from core.orchestrator import Orchestrator, save_report

logger = logging.getLogger(__name__)

app = FastAPI(
    title="AI Code Debug Agent API",
    description="Production-grade AI code debugging and fixing via Claude claude-opus-4-6",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─────────────────────────────────────────────────────────────────────────────
# Session store (capped to 100 sessions for Railway free-tier memory)
# ─────────────────────────────────────────────────────────────────────────────

class SessionStore:
    def __init__(self, max_sessions: int = 100):
        self._store: dict[str, DebugSession] = {}
        self._max = max_sessions

    def set(self, key: str, value: DebugSession) -> None:
        if len(self._store) >= self._max:
            oldest = next(iter(self._store))
            del self._store[oldest]
        self._store[key] = value

    def get(self, key: str) -> DebugSession | None:
        return self._store.get(key)

    def delete(self, key: str) -> bool:
        if key in self._store:
            del self._store[key]
            return True
        return False

    def values(self):
        return self._store.values()

    def __contains__(self, key: str) -> bool:
        return key in self._store

    def __len__(self) -> int:
        return len(self._store)


session_store = SessionStore(max_sessions=100)


# ─────────────────────────────────────────────────────────────────────────────
# Lifecycle events
# ─────────────────────────────────────────────────────────────────────────────

@app.on_event("startup")
async def startup_event() -> None:
    api_key = os.getenv("ANTHROPIC_API_KEY", "")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY environment variable not set")
    if not api_key.startswith("sk-ant-"):
        raise RuntimeError("ANTHROPIC_API_KEY appears invalid (must start with sk-ant-)")
    env = os.getenv("ENVIRONMENT", "production")
    print(f"[startup] API key validated. Environment: {env}", flush=True)


# ─────────────────────────────────────────────────────────────────────────────
# Global exception handler
# ─────────────────────────────────────────────────────────────────────────────

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled error: %s", exc, exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "detail": str(exc)},
    )


# ─────────────────────────────────────────────────────────────────────────────
# Request / Response models
# ─────────────────────────────────────────────────────────────────────────────

class DebugRequest(BaseModel):
    code: str
    language: str = "python"
    filename: str = "code.py"
    auto_fix: bool = True


class ApplyFixRequest(BaseModel):
    fix_id: str


class ApplyFixResponse(BaseModel):
    fixed_code: str
    diff: str
    approach: str


class HealthResponse(BaseModel):
    status: str
    model: str
    environment: str
    version: str
    active_sessions: int


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Check API health — returns fast, no Anthropic API call."""
    return HealthResponse(
        status="ok",
        model="claude-opus-4-6",
        environment=os.getenv("ENVIRONMENT", "production"),
        version="1.0.0",
        active_sessions=len(session_store),
    )


@app.post("/debug", response_model=DebugSession, status_code=202)
async def debug_code(request: DebugRequest) -> DebugSession:
    """Submit code for debugging and fixing.

    Runs the full multi-agent pipeline:
    1. Executes code to capture runtime errors
    2. Debug Agent analyzes the bug
    3. Fix Agent generates 3 fix candidates
    4. Test Agent validates and ranks fixes

    Returns the complete debug session with bug report, fixes, and test results.
    Times out after 55s to respect Railway's 60s request limit.
    """
    if request.language.lower() != "python":
        raise HTTPException(
            status_code=400,
            detail=f"Only Python is supported. Got: {request.language}",
        )

    if not request.code.strip():
        raise HTTPException(status_code=400, detail="Code cannot be empty")

    if len(request.code) > 50_000:
        raise HTTPException(
            status_code=413,
            detail=f"Code too large: {len(request.code)} chars (max 50,000)",
        )

    orchestrator = Orchestrator()

    try:
        session = await asyncio.wait_for(
            orchestrator.run(
                code=request.code,
                filename=request.filename,
            ),
            timeout=55.0,
        )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=408,
            detail="Request timed out after 55s. Try a smaller code snippet.",
        )
    except Exception as exc:
        logger.exception("Pipeline failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    finally:
        gc.collect()

    session_store.set(session.session_id, session)

    try:
        await save_report(session)
    except Exception:
        logger.warning("Failed to save report for session %s", session.session_id)

    return session


@app.get("/debug/{session_id}", response_model=DebugSession)
async def get_session(session_id: str) -> DebugSession:
    """Retrieve a cached debug session by ID."""
    session = session_store.get(session_id)
    if not session:
        json_path = Path("reports") / f"{session_id}.json"
        if json_path.exists():
            import json
            data = json.loads(json_path.read_text(encoding="utf-8"))
            session = DebugSession(**data)
            session_store.set(session_id, session)
        else:
            raise HTTPException(
                status_code=404,
                detail=f"Session not found: {session_id}",
            )
    return session


@app.post("/debug/{session_id}/apply-fix", response_model=ApplyFixResponse)
async def apply_fix(session_id: str, request: ApplyFixRequest) -> ApplyFixResponse:
    """Apply a specific fix to the code from a debug session."""
    session = session_store.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")

    fix = next(
        (c for c in session.fix_candidates if c.fix_id == request.fix_id),
        None,
    )
    if not fix:
        raise HTTPException(status_code=404, detail=f"Fix not found: {request.fix_id}")

    session.best_fix = fix
    session_store.set(session_id, session)

    diff = fix.diff or ""
    if not diff:
        import difflib
        diff = "\n".join(
            difflib.unified_diff(
                session.original_code.splitlines(keepends=True),
                fix.fixed_code.splitlines(keepends=True),
                fromfile="original.py",
                tofile=f"fixed_{fix.approach.value}.py",
            )
        )

    return ApplyFixResponse(
        fixed_code=fix.fixed_code,
        diff=diff,
        approach=fix.approach.value,
    )


@app.get("/sessions", response_model=list[dict[str, Any]])
async def list_sessions() -> list[dict[str, Any]]:
    """List all active debug sessions (summary view)."""
    return [
        {
            "session_id": s.session_id,
            "filename": s.filename,
            "state": s.state.value,
            "bug_type": s.bug_report.bug_type.value if s.bug_report else None,
            "severity": s.bug_report.severity.value if s.bug_report else None,
            "created_at": s.created_at,
            "completed_at": s.completed_at,
        }
        for s in session_store.values()
    ]


@app.delete("/sessions/{session_id}", status_code=204)
async def delete_session(session_id: str) -> None:
    """Delete a session from memory."""
    if not session_store.delete(session_id):
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")


# ─────────────────────────────────────────────────────────────────────────────
# Run server
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(
        "api:app",
        host=host,
        port=port,
        reload=False,
        log_level="info",
    )
