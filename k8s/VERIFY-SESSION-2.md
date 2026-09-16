# Session 2 verification script

Run on your machine, against your `maestro-cluster` Kind cluster. Steps marked
**[BLOCKS]** hold a terminal open — run them in a second terminal, or background them
with `&` as noted.

Substitute `<postgres-pod>` with the actual pod name from `kubectl get pods -n
maestro`, `<db>` with your real `POSTGRES_DB` value, and `<agent_readonly password>`
with the real `AGENT_READONLY_DB_PASSWORD` from your `.env` (both were placeholders in
`k8s/base/secret.example.yaml` — you filled in real values in your own `secret.yaml`
back in Session 1).

## a) Build and load the image

```
docker build -t maestro-backend:dev .
kind load docker-image maestro-backend:dev --name maestro-cluster
```
Expect: build completes; `kind load` prints no error (it's silent on success).

## b) Apply the workload manifests

```
kubectl apply -f k8s/base/fastapi-deployment.yaml
kubectl apply -f k8s/base/fastapi-service.yaml
kubectl apply -f k8s/base/worker-deployment.yaml
kubectl apply -f k8s/base/beat-deployment.yaml
kubectl apply -f k8s/base/flower-deployment.yaml
kubectl apply -f k8s/base/flower-service.yaml
kubectl apply -f k8s/base/provision-agent-role-job.yaml
```
Expect: `created` (or `configured` on re-apply) for each resource.

## c) Confirm pods are Running

```
kubectl get pods -n maestro
```
Expect: `fastapi-xxxxx` ×2, `celery-worker-xxxxx` ×1, `celery-beat-xxxxx` ×1,
`flower-xxxxx` ×1, all `Running`, plus `provision-agent-role-xxxxx` showing
`Completed` (it's a Job, not a long-running pod).

## d) Health endpoints — **[BLOCKS: port-forward needs a second terminal]**

Terminal 1:
```
kubectl port-forward -n maestro svc/fastapi-service 8000:8000
```
Terminal 2:
```
curl -i http://localhost:8000/health
curl -i http://localhost:8000/health/ready
```
Expect: both `HTTP/1.1 200 OK` — `{"status":"ok"}` and `{"status":"ready"}`
respectively. If `/health/ready` returns 503, the body names which dependency
(`postgres unreachable: ...` or `redis unreachable: ...`) — that tells you which
Session 1 Service to check.

## e) Submit a job

```
curl -i -X POST http://localhost:8000/jobs \
  -H 'Content-Type: application/json' \
  -d '{"job_type": "etl_pipeline", "payload": {}}'
```
Expect: `HTTP/1.1 202 Accepted`, body like
`{"job_id": "<uuid>", "status": "pending", "created_at": "..."}`. Save the `job_id`.

Note: `payload.source` is the only field `run_etl_pipeline` reads (default
`data/spotify_export`); `payload.destination` (used in some older test fixtures) is
never consumed by the task at all, so it's omitted here. Whether this job does
meaningful ETL work depends on whether your built image actually has streaming-history
JSON files at `data/spotify_export` — I could not verify that path from my sandbox (no
`data/` directory exists there). If it fails fast with "No streaming history files
found", that's an expected outcome given an image without that data baked in, not a
bug in this session's manifests — the job still reaches `complete`/`failed`, which is
enough to prove step (f)'s receive→completion flow either way.

## f) Confirm the worker processed it — **[BLOCKS: -f follows logs, second terminal]**

```
kubectl logs -n maestro -l app=celery-worker -f
```
Expect: a `Received task` line containing the `job_id` from step (e), followed by a
`succeeded`/`failed` line for the same id. Ctrl-C to stop following once you see it.

## g) Security check — agent_readonly boundary (most important step this session)

Single non-interactive commands — no password prompt, nothing to type at a terminal:

```
kubectl exec -n maestro -it <postgres-pod> -- env PGPASSWORD='<agent_readonly password>' \
  psql -U agent_readonly -d <db> -c "SELECT * FROM listening_history LIMIT 1;"

kubectl exec -n maestro -it <postgres-pod> -- env PGPASSWORD='<agent_readonly password>' \
  psql -U agent_readonly -d <db> -c "SELECT * FROM jobs LIMIT 1;"
```
Expect: the first returns a row (or an empty result set) with no error. The second
returns:
```
ERROR:  permission denied for table jobs
```
That's the read-only role's grant boundary (listening_history/track_metadata only)
surviving the migration from Compose to Kubernetes.

## h) Resilience demo — task_acks_late under real pod churn

```
for i in $(seq 1 50); do
  curl -s -o /dev/null -X POST http://localhost:8000/jobs \
    -H 'Content-Type: application/json' \
    -d '{"job_type": "etl_pipeline", "payload": {}, "idempotency_key": "resilience-demo-'"$i"'"}' &
done
wait

kubectl delete pod -n maestro -l app=celery-worker --grace-period=0 --force
```

A single `etl_pipeline` job can complete in well under a second (fast-fail without
source files, or instant if enrichment is skipped without Spotify credentials), so
this fires a burst of 50 to guarantee a queue exists at the moment of deletion rather
than betting on one job still being in flight.

`--grace-period=0 --force` is required, not cosmetic: Celery's default response to a
plain `SIGTERM` is a *warm* shutdown — it stops consuming new tasks but lets the
current one finish. With `terminationGracePeriodSeconds: 300` on the worker, an
ordinary `kubectl delete pod` would let any in-flight task complete normally and
prove nothing about redelivery. The forced delete simulates a hard kill (cold
shutdown, no warm-shutdown grace), so a task that was delivered-but-unacked at that
instant becomes eligible for redelivery once Redis notices the consumer is gone.

```
kubectl get pods -n maestro -l app=celery-worker
kubectl logs -n maestro -l app=celery-worker
```
Expect: once the replacement pod is `Running`, its logs show a `Received task` line
for a job UUID that *already* appeared as `Received` once before the deletion — that
repeat receipt is `task_acks_late` proving itself under real pod churn, not a
retry-from-scratch or a lost job.

## i) Compose regression check

This session touched the Dockerfile and `app/main.py` — confirm the Compose dev loop
(the fallback while the K8s migration is in progress) still works:

```
docker compose up --build
```
Expect: `postgres`, `redis` become healthy; `fastapi`, `worker`, `beat`, `flower` all
start without crash-looping. Then:
```
docker compose down
```
Expect: clean teardown, no errors.
