#!/usr/bin/env python3
"""
Loads initial test data into the backend after a fresh deploy.
This is the step that gets skipped when `kubectl wait` times out on NSO readiness.
If this doesn't run, integration tests will fail immediately because the
baseline data they rely on doesn't exist.
"""
import httpx
import time
import sys

BASE_URL = "http://localhost:8000"

SEED_JOBS = [
    {"id": "seed-001", "payload": "baseline-config"},
    {"id": "seed-002", "payload": "test-fixtures"},
    {"id": "seed-003", "payload": "mock-processes"},
]


def wait_for_backend(retries=10, delay=3):
    for i in range(retries):
        try:
            r = httpx.get(f"{BASE_URL}/healthz", timeout=3)
            if r.status_code == 200:
                print("Backend is up.")
                return True
        except Exception:
            pass
        print(f"Waiting for backend... ({i + 1}/{retries})")
        time.sleep(delay)
    return False


def load_seed_data():
    for job in SEED_JOBS:
        r = httpx.post(f"{BASE_URL}/jobs", json=job, timeout=10)
        r.raise_for_status()
        print(f"Seeded job: {job['id']}")


if __name__ == "__main__":
    if not wait_for_backend():
        print("ERROR: Backend never became ready. Exiting.")
        sys.exit(1)
    load_seed_data()
    print("Test data loaded successfully.")
