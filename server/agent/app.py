from __future__ import annotations

import asyncio
import logging

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel

from .config import settings
from .orchestrator import Orchestrator

logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("agent")

app = FastAPI(title="Eng Agent")
orchestrator = Orchestrator()

# In-flight job set so we can refuse duplicates
_active: set[str] = set()
_lock = asyncio.Lock()


def _require_secret(secret: str) -> None:
    if secret != settings.agent_shared_secret:
        raise HTTPException(status_code=401, detail="unauthorized")


class StartJob(BaseModel):
    jobId: str
    ticket: str
    space: str
    thread: str
    requestedBy: str | None = None
    target: str = "auto"  # backend | frontend | both | auto


@app.post("/jobs")
async def start_job(req: StartJob, background: BackgroundTasks, secret: str = Query(...)):
    _require_secret(secret)
    if req.target not in ("backend", "frontend", "both", "auto"):
        raise HTTPException(status_code=400, detail=f"invalid target: {req.target}")
    async with _lock:
        if req.jobId in _active:
            raise HTTPException(status_code=409, detail="job already running")
        _active.add(req.jobId)

    async def _run_and_cleanup():
        try:
            await orchestrator.run_job(
                job_id=req.jobId,
                ticket=req.ticket,
                space=req.space,
                thread=req.thread,
                requested_by=req.requestedBy or "someone",
                target=req.target,  # type: ignore[arg-type]
            )
        finally:
            async with _lock:
                _active.discard(req.jobId)

    background.add_task(_run_and_cleanup)
    return {"accepted": True, "jobId": req.jobId, "target": req.target}


@app.get("/healthz")
async def health():
    return {"ok": True, "active_jobs": len(_active)}
