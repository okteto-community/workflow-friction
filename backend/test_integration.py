"""
Integration tests mimicking ESNet's pattern:
- Submit a job via API (simulates form submission)
- Poll until the job completes (simulates their task queue + process runner)
- Repeat sequentially for multiple jobs

This is intentionally slow. Each job takes ~15 seconds to process.
Running 10 jobs sequentially = ~150 seconds minimum, before any cluster overhead.
Under resource contention in Okteto this balloons significantly.

BUG TO REPRODUCE (hot reload):
- Start `okteto up` in one terminal (hot reloading is on by default via --reload)
- Run `just test` in another terminal
- Save any .py file in the backend/ directory while tests are running
- Watch pytest get killed mid-run as uvicorn restarts the Python process
"""
import time

import httpx
import pytest

import os

# BACKEND_URL is set to the FQDN when running via `okteto test` (cross-namespace).
# Falls back to short name for `just test-dev` (kubectl exec, same namespace).
BASE_URL = os.getenv("BACKEND_URL", "http://backend:8000")
POLL_INTERVAL = 5   # seconds between status checks
JOB_TIMEOUT = 120   # seconds before we give up on a single job


def submit_and_wait(job_id: str, payload: str = "test") -> dict:
    """
    Submit a job and poll until completion.
    This is the core pattern of ESNet's integration test suite.
    """
    # Submit
    r = httpx.post(f"{BASE_URL}/jobs", json={"id": job_id, "payload": payload}, timeout=10)
    r.raise_for_status()

    # Poll
    deadline = time.time() + JOB_TIMEOUT
    while time.time() < deadline:
        r = httpx.get(f"{BASE_URL}/jobs/{job_id}", timeout=10)
        r.raise_for_status()
        job = r.json()
        if job["status"] == "done":
            return job
        time.sleep(POLL_INTERVAL)

    raise TimeoutError(f"Job {job_id} did not complete within {JOB_TIMEOUT}s")


def test_healthcheck():
    r = httpx.get(f"{BASE_URL}/healthz", timeout=5)
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


@pytest.mark.parametrize("job_num", range(10))
def test_job_pipeline(job_num):
    """
    Run 10 jobs sequentially, each polling until done.
    This is what takes ~1 hour locally and ~3 hours in Okteto under contention.
    """
    job_id = f"test-job-{job_num:03d}"
    result = submit_and_wait(job_id)
    assert result["status"] == "done"
    assert result["completed_at"] is not None