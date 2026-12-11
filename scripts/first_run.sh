#!/usr/bin/env bash
# One-shot, idempotent RiskForge bootstrap: local checks -> platform -> kind -> Vault -> images -> deploy -> verify.
# Safe to re-run. Every step checks "already done?" first.
#
# Usage:
#   make everything                 # standard run
#   make everything REGISTRY=kind-load
#   make everything SKIP_TESTS=1 SKIP_ELK=1
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

# ---------------------------------------------------------------------------
# Configurable knobs (override via env, e.g. `make everything REGISTRY=kind-load`)
# ---------------------------------------------------------------------------
REGISTRY="${REGISTRY:-kind-load}"        # kind-load | dockerhub
CLUSTER_NAME="${CLUSTER_NAME:-riskforge}"
KIND_NODE_IMAGE="${KIND_NODE_IMAGE:-}"   # blank = kind's default for its release
SKIP_TESTS="${SKIP_TESTS:-0}"
SKIP_ELK="${SKIP_ELK:-0}"
VAULT_TOKEN="${VAULT_TOKEN:-riskforge-dev-token}"
VAULT_ADDR_HOST="${VAULT_ADDR_HOST:-http://127.0.0.1:8200}"
APP_PORT="${APP_PORT:-30080}"

log()  { printf '\033[1;36m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m  ok  %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m warn %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31m fail %s\033[0m\n' "$*" >&2; exit 1; }

need() { command -v "$1" >/dev/null 2>&1 || die "Missing required command: $1"; }

# ---------------------------------------------------------------------------
# 0. Preconditions
# ---------------------------------------------------------------------------
log "Checking host tools and repository"
for c in docker kubectl kind helm jq vault git make python3; do need "$c"; done
[[ -x .venv/bin/python ]] || die "Missing .venv. Run: uv venv --python 3.13 .venv && uv pip install -r requirements.txt ansible"
PY=.venv/bin/python
[[ -x .venv/bin/ansible-playbook ]] || die "Missing .venv/bin/ansible-playbook. Run: uv pip install ansible"
docker info >/dev/null 2>&1 || die "Docker daemon not reachable. Start Docker Desktop."
[[ -f config/project.yaml ]] || die "Missing config/project.yaml (cp config/project.example.yaml config/project.yaml and fill it)."
ok "tools present, Docker reachable"

log "Stopping leftover minikube to free RAM (ignored if absent)"
minikube stop >/dev/null 2>&1 || true

log "Running secret hygiene check"
./scripts/check_secrets.sh

log "Syncing Python deps into .venv"
if command -v uv >/dev/null 2>&1; then
  uv pip install --python .venv/bin/python -r requirements.txt >/dev/null
  uv pip install --python .venv/bin/python ansible locust >/dev/null
else
  "$PY" -m pip install --upgrade pip >/dev/null
  "$PY" -m pip install -r requirements.txt ansible locust >/dev/null
fi
.venv/bin/ansible-galaxy collection install kubernetes.core community.hashi_vault >/dev/null

if [[ "$SKIP_TESTS" != "1" ]]; then
  log "Running tests and lint"
  "$PY" -m pytest -q
  "$PY" -m ruff check .
fi

# ---------------------------------------------------------------------------
# 1. Docker network + Jenkins/Vault platform
# ---------------------------------------------------------------------------
log "Ensuring external Docker network 'kind'"
docker network inspect kind >/dev/null 2>&1 || docker network create kind >/dev/null
ok "network kind ready"

log "Starting Jenkins + Vault (Compose)"
"$PY" scripts/render_env.py
docker compose -f infra/platform/docker-compose.yml up -d --build
vault_ready=0
for _ in $(seq 1 60); do
  if VAULT_ADDR="$VAULT_ADDR_HOST" VAULT_TOKEN="$VAULT_TOKEN" vault status >/dev/null 2>&1; then vault_ready=1; break; fi
  sleep 2
done
[[ "$vault_ready" == "1" ]] \
  || die "Vault did not come up at $VAULT_ADDR_HOST (docker compose -f infra/platform/docker-compose.yml logs vault)"
ok "Vault reachable at $VAULT_ADDR_HOST"

# ---------------------------------------------------------------------------
# 2. kind cluster (native arm64 node on macOS unless KIND_NODE_IMAGE set)
# ---------------------------------------------------------------------------
log "Ensuring kind cluster '$CLUSTER_NAME'"
if ! kind get clusters 2>/dev/null | grep -qx "$CLUSTER_NAME"; then
  cat > /tmp/riskforge-kind-config.yaml <<EOF
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
- role: control-plane
  extraPortMappings:
  - containerPort: 30080
    hostPort: 30080
    protocol: TCP
  - containerPort: 30601
    hostPort: 30601
    protocol: TCP
  - containerPort: 30901
    hostPort: 30901
    protocol: TCP
- role: worker
- role: worker
EOF
  kind create cluster --name "$CLUSTER_NAME" --config /tmp/riskforge-kind-config.yaml --wait 120s
else
  ok "cluster already exists"
fi
kubectl config use-context "kind-$CLUSTER_NAME" >/dev/null
kubectl wait --for=condition=Ready nodes --all --timeout=180s >/dev/null
ok "nodes ready: $(kubectl get nodes --no-headers | wc -l | tr -d ' ')"

log "Installing metrics-server (for HPA)"
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml >/dev/null
if ! kubectl -n kube-system get deployment metrics-server \
     -o jsonpath='{.spec.template.spec.containers[0].args}' | grep -q -- '--kubelet-insecure-tls'; then
  kubectl -n kube-system patch deployment metrics-server --type=json \
    -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]' >/dev/null
fi
ok "metrics-server configured"

# ---------------------------------------------------------------------------
# 3. MinIO + ELK (Ansible roles; idempotent)
# ---------------------------------------------------------------------------
log "Deploying platform roles (site.yml: kind_cluster, metrics_server, minio, elk)"
DENV=(ANSIBLE_LOCAL_TEMP=/tmp/ansible-tmp ANSIBLE_HOST_KEY_CHECKING=False)
env "${DENV[@]}" .venv/bin/ansible-playbook -i localhost, infra/ansible/site.yml

kubectl -n riskforge wait --for=condition=Available deployment/minio --timeout=180s >/dev/null
ok "MinIO available"

if [[ "$SKIP_ELK" != "1" ]]; then
  log "Waiting for ELK pods (Elasticsearch needs vm.max_map_count >= 262144)"
  kubectl -n elk rollout status statefulset/elasticsearch --timeout=300s >/dev/null || warn "Elasticsearch not Ready yet"
  kubectl -n elk rollout status deploy/logstash --timeout=300s >/dev/null || warn "Logstash not Ready yet"
  kubectl -n elk rollout status deploy/kibana --timeout=300s >/dev/null || warn "Kibana not Ready yet"
  ok "ELK rolled out"
fi

# ---------------------------------------------------------------------------
# 4. Vault seeding (KV v2 + AppRole + AppRole login credentials)
# ---------------------------------------------------------------------------
log "Seeding Vault (KV v2 secrets + AppRole)"
VAULT_ADDR="$VAULT_ADDR_HOST" VAULT_TOKEN="$VAULT_TOKEN" ./scripts/seed_vault.sh > /tmp/riskforge-vault.out
ROLE_ID="$(tail -2 /tmp/riskforge-vault.out | sed -n '1p')"
SECRET_ID="$(tail -1 /tmp/riskforge-vault.out)"
[[ -n "$ROLE_ID" && -n "$SECRET_ID" ]] || die "Vault seeding produced no AppRole credentials (see /tmp/riskforge-vault.out)"
ok "Vault seeded; AppRole credentials in /tmp/riskforge-vault.out"

# ---------------------------------------------------------------------------
# 5. Build images (prefixed so the cluster can pull them from Docker Hub)
# ---------------------------------------------------------------------------
[[ -f .env ]] || "$PY" scripts/render_env.py >/dev/null
set -a; . .env; set +a
IMAGE_PREFIX="${DOCKERHUB_USERNAME:-riskforge}/${DOCKERHUB_REPO_PREFIX:-riskforge}"
TAG="${IMAGE_TAG:-local}"

log "Building 3 images as ${IMAGE_PREFIX}-{coordinator,worker,analyzer}:${TAG}"
docker build -f docker/coordinator.Dockerfile -t "${IMAGE_PREFIX}-coordinator:${TAG}" .
docker build -f docker/worker.Dockerfile      -t "${IMAGE_PREFIX}-worker:${TAG}"      .
docker build -f docker/analyzer.Dockerfile    -t "${IMAGE_PREFIX}-analyzer:${TAG}"    .
ok "images built"

if [[ "$REGISTRY" == "dockerhub" ]]; then
  log "Pushing images to Docker Hub"
  TOKEN="$("$PY" - <<'PY'
import yaml, pathlib
print((yaml.safe_load(pathlib.Path("config/project.yaml").read_text()).get("dockerhub") or {}).get("access_token") or "")
PY
)"
  [[ -n "$TOKEN" ]] || die "dockerhub.access_token empty in config/project.yaml"
  printf '%s' "$TOKEN" | docker login -u "$DOCKERHUB_USERNAME" --password-stdin >/dev/null
  docker push "${IMAGE_PREFIX}-coordinator:${TAG}"
  docker push "${IMAGE_PREFIX}-worker:${TAG}"
  docker push "${IMAGE_PREFIX}-analyzer:${TAG}"
  PULL_POLICY=Always
else
  log "Loading images into kind (no registry)"
  kind load docker-image "${IMAGE_PREFIX}-coordinator:${TAG}" --name "$CLUSTER_NAME"
  kind load docker-image "${IMAGE_PREFIX}-worker:${TAG}"      --name "$CLUSTER_NAME"
  kind load docker-image "${IMAGE_PREFIX}-analyzer:${TAG}"    --name "$CLUSTER_NAME"
  PULL_POLICY=IfNotPresent
fi
ok "images available to the cluster"

# ---------------------------------------------------------------------------
# 6. Deploy with Helm (through the Ansible app_deploy role for consistency)
# ---------------------------------------------------------------------------
log "Deploying Helm release"
env "${DENV[@]}" VAULT_ADDR="$VAULT_ADDR_HOST" VAULT_TOKEN="$VAULT_TOKEN" \
  .venv/bin/ansible-playbook -i localhost, infra/ansible/deploy.yml \
    -e vault_addr="$VAULT_ADDR_HOST" \
    -e image_tag="$TAG" \
    -e git_sha="$(git rev-parse --short HEAD 2>/dev/null || echo dev)" \
    -e build_number="local" \
    -e image_pull_policy="$PULL_POLICY" \
    -e coordinator_image_repository="${IMAGE_PREFIX}-coordinator" \
    -e worker_image_repository="${IMAGE_PREFIX}-worker" \
    -e analyzer_image_repository="${IMAGE_PREFIX}-analyzer"

# The vault_secrets role just re-synced riskforge-minio; restart MinIO so the
# running pod picks up the Secret (a stale env password causes SignatureDoesNotMatch).
kubectl -n riskforge rollout restart deploy/minio >/dev/null 2>&1 || true
kubectl -n riskforge rollout status deploy/minio --timeout=180s >/dev/null || warn "MinIO not Ready yet"
kubectl -n riskforge rollout status deploy/riskforge-coordinator --timeout=180s
kubectl -n riskforge rollout status deploy/riskforge-analyzer --timeout=180s
ok "app rolled out"

# ---------------------------------------------------------------------------
# 7. Verify (HTTP health/version/job + Kibana import)
# ---------------------------------------------------------------------------
log "Verifying app on http://localhost:${APP_PORT}"
BASE="http://localhost:${APP_PORT}"
if ! curl -fsS -o /dev/null "${BASE}/health" 2>/dev/null; then
  warn "NodePort ${APP_PORT} not reachable; using port-forward on :18000"
  kubectl -n riskforge port-forward svc/riskforge-coordinator 18000:8000 >/tmp/riskforge-pf.log 2>&1 &
  PF_PID=$!
  trap 'kill $PF_PID 2>/dev/null || true' EXIT
  sleep 3
  BASE="http://localhost:18000"
fi
curl -fsS "${BASE}/health" >/dev/null || die "coordinator /health failed at ${BASE}"
curl -fsS "${BASE}/version" >/dev/null || die "coordinator /version failed at ${BASE}"
ok "/health and /version OK"

log "Running an end-to-end distributed job (Indexed worker Jobs + Analyzer)"
JOB_JSON="$(curl -fsS -X POST "${BASE}/jobs" -H 'content-type: application/json' \
  -d '{"paths":1000000,"horizon_days":10,"model":"student_t","seed":42}')"
JOB_ID="$(printf '%s' "$JOB_JSON" | jq -r '.job_id // empty')"
[[ -n "$JOB_ID" ]] || die "job submission failed: $JOB_JSON"
job_ok=0
for _ in $(seq 1 40); do
  st="$(curl -fsS "${BASE}/jobs/${JOB_ID}" 2>/dev/null | jq -r '.status // "pending"' 2>/dev/null || echo pending)"
  [[ "$st" == "completed" ]] && { job_ok=1; break; }
  sleep 3
done
[[ "$job_ok" == "1" ]] || die "distributed job ${JOB_ID} did not complete (kubectl -n riskforge logs deploy/riskforge-coordinator --tail=50)"
ok "distributed job ${JOB_ID} completed"

if [[ "$SKIP_ELK" != "1" ]]; then
  log "Importing Kibana dashboard"
  KIBANA_URL="http://localhost:30601" ./scripts/import_kibana_dashboard.sh || warn "Kibana import failed"
fi

cat <<EOF

\033[1;32mDone.\033[0m
  App UI:        http://localhost:${APP_PORT}/
  Kibana:        http://localhost:30601
  MinIO console: http://localhost:30901
  Jenkins:       http://localhost:8080
  Vault:         http://localhost:8200
  Images:        ${IMAGE_PREFIX}-*:${TAG}  (registry=${REGISTRY})
  AppRole creds: /tmp/riskforge-vault.out -> set VAULT_ROLE_ID / VAULT_SECRET_ID in Jenkins
EOF
