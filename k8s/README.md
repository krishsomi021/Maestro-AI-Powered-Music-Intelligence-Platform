# Maestro on Kubernetes (Kind)

Local 2-node Kind cluster. No cloud resources, no remote registry — everything here
targets a `maestro-cluster` Kind cluster on your own machine.

## Session 1 — storage layer (already applied)

Namespace, ConfigMap, `postgres`/`redis` StatefulSets + Services, the migrations
ConfigMap. See `k8s/base/*.yaml` from that session for details.

## Session 2 — build the backend image, apply application workloads

### 1. Build and load the image

```
docker build -t maestro-backend:dev .
kind load docker-image maestro-backend:dev --name maestro-cluster
```

**Use the `:dev` tag, not `:latest`.** Kubernetes defaults `imagePullPolicy` to
`Always` for the `:latest` tag specifically — with that default, the kubelet ignores
the image `kind load` just pushed into every node's local containerd store and tries
to pull `maestro-backend:latest` from Docker Hub instead, which doesn't exist there
and fails. `:dev` gets `imagePullPolicy: IfNotPresent` (set explicitly on every
Deployment/Job below anyway, but the tag choice avoids relying on that alone).

Re-run both commands after every code change — `kind load docker-image` only pushes
the current image into the cluster's node(s), it does not restart pods using it.
Follow with a rollout restart (e.g. `kubectl rollout restart deployment/fastapi -n
maestro`) to pick up the new image.

### 2. Apply order

```
kubectl apply -f k8s/base/fastapi-deployment.yaml
kubectl apply -f k8s/base/fastapi-service.yaml
kubectl apply -f k8s/base/worker-deployment.yaml
kubectl apply -f k8s/base/beat-deployment.yaml
kubectl apply -f k8s/base/flower-deployment.yaml
kubectl apply -f k8s/base/flower-service.yaml
kubectl apply -f k8s/base/provision-agent-role-job.yaml
```

The provisioning Job goes last and only after the image is loaded — it uses
`maestro-backend:dev` and waits on Postgres readiness via its own initContainer, but
it still needs the image present on the nodes to start at all.

See `k8s/VERIFY-SESSION-2.md` for the full verification script and expected output.
