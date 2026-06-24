"""
Worker service — polls the backend for pending jobs and processes them.
In ESNet's real setup this is backed by a task queue with a DB.
Here it's a simple polling loop to keep the service realistic without the DB dependency.
"""
import time
import httpx
import os

BACKEND_URL = os.getenv("BACKEND_URL", "http://backend:8000")
POLL_INTERVAL = 5


def run():
    print("Worker started. Polling for jobs...")
    while True:
        try:
            r = httpx.get(f"{BACKEND_URL}/healthz", timeout=3)
            if r.status_code == 200:
                print("Worker: backend healthy, standing by.")
        except Exception as e:
            print(f"Worker: backend not reachable — {e}")
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    run()
