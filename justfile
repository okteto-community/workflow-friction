# justfile — mirrors ESNet's command runner setup

export OKTETO_NAMESPACE := env_var_or_default("OKTETO_NAMESPACE", "")

# Deploy (buggy — NSO readiness will timeout at 30s)
deploy:
    okteto deploy -f okteto.yml

# Deploy (fixed — 5m timeout, no slow-service-data race condition)
deploy-fixed:
    okteto deploy -f okteto-fixed.yml

# Destroy (buggy — slow-service-data delete will fail with "not found")
down:
    okteto destroy -f okteto.yml

# Destroy (fixed — --wait, slow-service-data line removed)
down-fixed:
    okteto destroy -f okteto-fixed.yml

# Start a dev session for friction point 3 reproduction.
# Run this in Terminal 1, then run `just test-dev` in Terminal 2.
up:
    okteto up backend -f okteto-fixed.yml

# Run tests via okteto test — isolated ephemeral container, no sync interference.
# FIX for friction point 3: use this instead of test-dev when okteto up is active.
test:
    okteto test backend-tests -f okteto-fixed.yml

# Reproduce friction point 3: run tests via kubectl exec while okteto up is active.
# While this runs, save any file under backend/ in your editor to trigger a
# uvicorn reload — this wipes in-memory job state mid-run, causing 404s on
# the next poll. Exactly what Ben sees when hot reloading is on.
test-dev:
    kubectl exec deploy/backend-okteto -c backend -- \
        sh -c "pip install pytest httpx --quiet -t /tmp/test-deps 2>/dev/null; \
               git config --global --add safe.directory /app 2>/dev/null; \
               PYTHONPATH=/tmp/test-deps python -m pytest /app/test_integration.py -v"

# Run a specific test by name via okteto test
test-one TEST:
    okteto test backend-tests -f okteto-fixed.yml -- -k '{{TEST}}'

# Check PVCs in current namespace
pvcs:
    kubectl get pvc

# Check pod status
pods:
    kubectl get pods

# Check all workloads
status:
    kubectl get deploy,sts,pods,pvc

# Force destroy
force-destroy:
    okteto destroy --force-destroy -f okteto.yml
