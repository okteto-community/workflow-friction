import asyncio
import time
import uuid
from typing import Optional
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI()

# In-memory job store (simulates the database ESNet uses in their integration tests)
jobs: dict[str, dict] = {}


class JobRequest(BaseModel):
    id: Optional[str] = None
    payload: Optional[str] = "default"


class JobStatus(BaseModel):
    id: str
    status: str
    created_at: float
    completed_at: Optional[float] = None
    result: Optional[str] = None


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.post("/jobs", response_model=JobStatus)
async def submit_job(request: JobRequest):
    """Submit a job. Simulates ESNet's form submission -> task queue -> polling pattern."""
    job_id = request.id or str(uuid.uuid4())
    job = {
        "id": job_id,
        "status": "pending",
        "created_at": time.time(),
        "completed_at": None,
        "result": None,
    }
    jobs[job_id] = job

    # Simulate async processing — worker picks this up and marks it done
    # In ESNet's real setup this goes through a task queue backed by a DB
    asyncio.create_task(_process_job(job_id))

    return job


@app.get("/jobs/{job_id}", response_model=JobStatus)
def get_job(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    return jobs[job_id]


async def _process_job(job_id: str):
    """
    Simulates ESNet's slow job processing.
    Each job takes 10-30 seconds to complete, mimicking their DB-backed task runner.
    Running 10+ of these sequentially (as their test suite does) adds up fast,
    especially under cluster resource contention.
    """
    await asyncio.sleep(15)  # Increase to 30 to simulate heavier contention
    if job_id in jobs:
        jobs[job_id]["status"] = "done"
        jobs[job_id]["completed_at"] = time.time()
        jobs[job_id]["result"] = f"processed"
