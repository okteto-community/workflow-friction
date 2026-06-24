# Okteto Friction Point Reproduction Repo

Minimal reproduction of three Okteto friction points surfaced during a customer
call. Use this to validate the recommended fixes before presenting them.

---

## Prerequisites

- Okteto CLI installed and context pointed at your Okteto cluster
- `helm` CLI installed
- `kubectl` CLI installed
- `just` installed (`brew install just`)

---

## Repo Structure

```
.
├── okteto.yml              # Buggy manifest — reproduces friction points 1 and 2
├── okteto-fixed.yml        # Fixed manifest — validates all recommendations
├── justfile                # Convenience commands
├── charts/
│   └── app/
│       ├── Chart.yaml
│       ├── values.yaml
│       └── templates/
│           ├── backend-configmap.yaml      # App code mounted into pod
│           ├── backend-deployment.yaml     # FastAPI app with --reload
│           ├── backend-service.yaml
│           ├── worker-configmap.yaml
│           ├── worker-deployment.yaml
│           ├── slow-service-deployment.yaml         # Slow-starting service (200s delay)
│           ├── slow-service-pvc.yaml                # Standalone PVC — triggers FP2
│           ├── database-statefulset.yaml       # StatefulSet with its own PVC
│           └── database-service.yaml
└── backend/
    ├── main.py                             # FastAPI job queue app
    ├── test_integration.py                 # Polling test suite
    ├── load_test_data.py                   # Seed script
    ├── .stignore
    └── requirements.txt
```

---

## Available Commands

```bash
just deploy          # Deploy with buggy manifest (reproduces FP1 and FP2)
just deploy-fixed    # Deploy with fixed manifest
just down            # Destroy with buggy manifest (reproduces FP2)
just down-fixed      # Destroy with fixed manifest
just up              # Start dev session (for FP3 reproduction)
just test            # Run tests via okteto test (FP3 fix validation)
just test-dev        # Run tests via kubectl exec while dev session is active (FP3 reproduction)
just pods            # Check pod status
just pvcs            # Check PVC status
just status          # Check all workloads
just force-destroy   # Force destroy environment
```

---

## Friction Point 1 — Slow-Starting Service Causes Deploy to Fail

### What happens

The deploy fails mid-way and the data loading step never runs. Every subsequent
test run fails because the baseline data is missing, and the only recovery is a
full redeploy.

### Why

The `kubectl wait --for=condition=ready` command has a default timeout of 30
seconds. Services that take longer than 30 seconds to start (database
initialization, package loading, migrations) always cause the wait to time out,
which puts the deploy in an error state and skips all subsequent steps —
including any data loading or migration commands.

### Reproduce

```bash
just deploy
```

The deploy will fail after 30 seconds at the `kubectl wait` step. The data
loading step will never execute.

```bash
just pods
# slow-starting pod shows 0/1 Running — still initializing
```

### Fix

Increase the `--timeout` flag on `kubectl wait` to match the service's actual
startup time. In `okteto-fixed.yml`:

```yaml
# Before
- kubectl wait --for=condition=ready pod -l app=slow-service --timeout=30s

# After
- kubectl wait --for=condition=ready pod -l app=slow-service --timeout=5m
```

### Validate the fix

```bash
just deploy-fixed
```

The wait succeeds after the service becomes ready, and the data loading step
runs automatically.

---

## Friction Point 2 — PVC Deletion Race Condition on Destroy

### What happens

`kubectl delete pvc <name>` fails with:
```
Error from server (NotFound): persistentvolumeclaims "<name>" not found
```
on almost every destroy, requiring a manual force-destroy loop from the UI.

### Why

`helm uninstall` without `--wait` is asynchronous — it dispatches deletions and
returns immediately. Standalone PVC templates (not from a StatefulSet) are
managed by helm and get deleted during uninstall. By the time the explicit
`kubectl delete pvc` line runs, helm has already removed it.

PVCs created by StatefulSet `volumeClaimTemplates` are intentionally **not**
deleted by helm — those explicit `kubectl delete` lines are still needed.

### Reproduce

```bash
just deploy
just down
```

Expected output during destroy:
```
helm uninstall app --wait                      # deletes standalone PVC
kubectl delete pvc data-database-0                 # succeeds (StatefulSet PVC)
kubectl delete pvc slow-service-data                    # ERROR: not found
```

```bash
just pvcs
# No resources found — the env is clean despite the error
```

### Fix

Two changes in `okteto-fixed.yml`:

1. Add `--wait` to `helm uninstall` so it blocks until all helm-managed
   resources are fully deleted before moving on
2. Remove the explicit `kubectl delete` for the standalone PVC — helm handles
   it when `--wait` is used

```yaml
# Before
- helm uninstall app
- kubectl delete pvc data-database-0 --ignore-not-found
- kubectl delete pvc slow-service-data                  # always fails

# After
- helm uninstall app --wait                    # blocks until slow-service-data is gone
- kubectl delete pvc data-database-0 --ignore-not-found
# slow-service-data line removed entirely
```

### Validate the fix

```bash
just deploy-fixed
just down-fixed
```

All destroy steps complete cleanly with no errors.

```bash
just pvcs
# No resources found — clean and silent
```

---

## Friction Point 3 — Hot Reloading Kills Integration Tests Mid-Run

### What happens

Saving any file while integration tests are running restarts the application
server, wiping all in-memory state. Tests that were mid-flight return 404s or
die with a connection reset, with no clear indication of why. The full test
suite must be re-run from scratch.

This makes it impossible to work on code while tests are running on the same
branch, and makes parallel review of a colleague's branch impractical since
tests can take several hours.

### Why

`okteto up` activates file synchronization and runs the server with `--reload`
enabled. Any file change — including saves made while editing, auto-formatters,
or pytest's own cache writes — triggers a server restart. The server process
and all its in-memory state is lost instantly. Tests running via `kubectl exec`
into that container are killed with no recovery path.

### Reproduce

```bash
# First deploy the environment
just deploy-fixed

# Terminal 1 — start a dev session (activates file sync + --reload)
just up

# Terminal 2 — run the integration tests
just test-dev

# While tests are running, open any .py file under backend/ in your editor
# and save it. Okteto syncs the change into /app, uvicorn detects it and
# restarts — pytest gets 404s on in-flight jobs or the exec connection dies.
```

### Fix

Use `okteto test` instead of `kubectl exec` to run the integration suite.
`okteto test` runs tests in a dedicated ephemeral container that is completely
isolated from the dev session — no file sync, no `--reload`, no shared state.
It also removes the need to know whether to target `deploy/backend` or
`deploy/backend-okteto` depending on whether a dev session is active.

In `okteto-fixed.yml`:

```yaml
test:
  backend-tests:
    image: python:3.11-slim
    context: ./backend
    commands:
      - pip install pytest httpx --quiet
      - BACKEND_URL=http://backend.${OKTETO_NAMESPACE}.svc.cluster.local:8000 pytest test_integration.py -v
```

Note: The `BACKEND_URL` uses the Kubernetes FQDN
(`<service>.<namespace>.svc.cluster.local`) because `okteto test` containers
run in a different namespace than the application and cannot resolve short
service names. The FQDN works cross-namespace per standard Kubernetes service
discovery.

### Validate the fix

With the dev session still running in Terminal 1:

```bash
just test
```

All 11 tests pass cleanly regardless of any file saves happening in the dev
session. The test container is completely isolated.

---

## Friction Point 3 in CI — Preview Environments via GitLab

The same `okteto test` approach works directly in a GitLab CI/CD pipeline using
Okteto Preview Environments. This enables a per-branch isolated test flow:
open an MR → Okteto deploys a fresh namespace → tests run automatically →
namespace is destroyed on pass, left up for debugging on fail.

### Setup

Add `OKTETO_TOKEN` and `OKTETO_CONTEXT` as CI/CD variables in your GitLab
repository under **Settings → CI/CD → Variables**.

### `.gitlab-ci.yml`

```yaml
image: ghcr.io/okteto/okteto:latest

stages:
  - review
  - test

review:
  stage: review
  variables:
    PREVIEW_NAME: review-$CI_COMMIT_REF_SLUG
  script:
    - okteto preview deploy $PREVIEW_NAME
        --branch $CI_COMMIT_REF_NAME
        --repository $CI_PROJECT_URL
  environment:
    name: review/$CI_COMMIT_REF_SLUG
    on_stop: stop-review
  only:
    - branches
  except:
    - main

run-tests:
  stage: test
  variables:
    PREVIEW_NAME: review-$CI_COMMIT_REF_SLUG
    # Each preview environment gets its own namespace named after the branch.
    # Set OKTETO_NAMESPACE explicitly so the FQDN in okteto test resolves
    # to the correct namespace for this preview.
    OKTETO_NAMESPACE: $PREVIEW_NAME
  script:
    - okteto test backend-tests -f okteto-fixed.yml
  only:
    - branches
  except:
    - main

stop-review:
  stage: review
  when: manual
  environment:
    name: review/$CI_COMMIT_REF_SLUG
    action: stop
  script:
    - okteto preview destroy review-$CI_COMMIT_REF_SLUG
  variables:
    GIT_STRATEGY: none
  only:
    - branches
  except:
    - main
```

### Key points

- `PREVIEW_NAME` uses `$CI_COMMIT_REF_SLUG` to ensure each branch gets its
  own isolated namespace
- `OKTETO_NAMESPACE` is set explicitly in the `run-tests` job so the FQDN
  `http://backend.${OKTETO_NAMESPACE}.svc.cluster.local:8000` resolves to the
  correct preview namespace for that branch
- The `stop-review` job destroys the preview environment when the MR is merged
  or the branch is deleted
- To leave the namespace up on test failure for debugging, add
  `allow_failure: false` to `run-tests` and configure `stop-review` to only
  run on success

---

## Summary

| | Buggy (`okteto.yml`) | Fixed (`okteto-fixed.yml`) |
|---|---|---|
| **FP1** Service readiness | Times out at 30s, deploy fails | `--timeout=5m`, deploy succeeds |
| **FP1** Data loading | Skipped when wait fails | Runs reliably after service ready |
| **FP2** PVC race condition | Standalone PVC delete fails every time | `--wait` + line removed, clean destroy |
| **FP3** Hot reload kills tests | File save restarts server mid-run | `okteto test` runs in isolated container |
| **FP3** CI integration | No CI path | `okteto test` works in GitLab pipelines |
