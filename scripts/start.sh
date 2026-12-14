#!/usr/bin/env bash
# Start or resume the local RiskForge cluster and its Compose services.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

# ---------------------------------------------------------------------------
# Configurable knobs (override via make, e.g. `make start REGISTRY=kind-load`)
# ---------------------------------------------------------------------------
CLUSTER_NAME="${CLUSTER_NAME:-riskforge}"
SKIP_ELK="${SKIP_ELK:-0}"
VAULT_TOKEN="${VAULT_TOKEN:-}"
VAULT_ADDR_HOST="${VAULT_ADDR_HOST:-}"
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
[[ -x .venv/bin/python ]] || die "Missing .venv. Run 'make setup' first"
PY=.venv/bin/python
[[ -x .venv/bin/ansible-playbook ]] || die "Missing .venv/bin/ansible-playbook. Run 'make setup' first"
docker info >/dev/null 2>&1 || die "Docker daemon not reachable. Start Docker Desktop."
[[ -f config/project.yaml ]] || die "Missing config/project.yaml (cp config/project.example.yaml config/project.yaml and fill it)."
ok "tools present, Docker reachable"

# Keep generated credentials stable across stop/start cycles.
[[ -f .env ]] || "$PY" scripts/render_env.py >/dev/null
set -a; . .env; set +a
VAULT_TOKEN="${VAULT_TOKEN:-${VAULT_ROOT_TOKEN:-riskforge-dev-token}}"
VAULT_ADDR_HOST="${VAULT_ADDR_HOST:-http://127.0.0.1:${VAULT_HOST_PORT:-8200}}"
REGISTRY="${REGISTRY:-${REGISTRY_MODE:-kind-load}}"
IMAGE_PREFIX="${DOCKERHUB_USERNAME:-riskforge}/${DOCKERHUB_REPO_PREFIX:-riskforge}"
TAG="${IMAGE_TAG:-local}"

for image in coordinator worker analyzer; do
  docker image inspect "${IMAGE_PREFIX}-${image}:${TAG}" >/dev/null 2>&1 \
    || die "Missing ${IMAGE_PREFIX}-${image}:${TAG}; run 'make setup' first"
done
docker image inspect riskforge/jenkins:local >/dev/null 2>&1 \
  || die "Missing riskforge/jenkins:local; run 'make setup' first"

# ---------------------------------------------------------------------------
# 1. Docker network + Jenkins/Vault platform
# ---------------------------------------------------------------------------
log "Ensuring external Docker network 'kind'"
docker network inspect kind >/dev/null 2>&1 || docker network create kind >/dev/null
ok "network kind ready"

# Keep the bind-mounted kubeconfig path a file on first setup. Docker otherwise
# creates a directory when the source file does not exist yet.
mkdir -p infra/platform/kubeconfig-jenkins
if [[ -d infra/platform/kubeconfig-jenkins/config ]]; then
  rmdir infra/platform/kubeconfig-jenkins/config \
    || die "infra/platform/kubeconfig-jenkins/config is a non-empty directory; move its contents and rerun make start"
fi
[[ -f infra/platform/kubeconfig-jenkins/config ]] || : > infra/platform/kubeconfig-jenkins/config

log "Starting Vault (Compose)"
docker compose -f infra/platform/docker-compose.yml up -d vault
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
stopped_kind_nodes="$(docker ps -aq --filter "label=io.x-k8s.kind.cluster=${CLUSTER_NAME}" --filter status=exited)"
if [[ -n "$stopped_kind_nodes" ]]; then
  log "Resuming stopped kind node containers"
  while IFS= read -r node_id; do
    if [[ -n "$node_id" ]]; then docker start "$node_id" >/dev/null; fi
  done <<< "$stopped_kind_nodes"
fi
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
log "Refreshing host kubeconfig from kind"
kind export kubeconfig --name "$CLUSTER_NAME"
kubectl config use-context "kind-$CLUSTER_NAME" >/dev/null
log "Waiting for kind nodes and cluster authorization to become ready"
nodes_ready=0
for _ in $(seq 1 60); do
  if kubectl wait --for=condition=Ready nodes --all --timeout=1s >/dev/null 2>/tmp/riskforge-node-wait.err; then
    nodes_ready=1
    break
  fi
  sleep 2
done
if [[ "$nodes_ready" != "1" ]]; then
  cat /tmp/riskforge-node-wait.err >&2
  die "kind nodes did not become Ready with the refreshed kubeconfig (see kubectl get nodes and kubectl auth whoami)"
fi
ok "nodes ready: $(kubectl get nodes --no-headers | wc -l | tr -d ' ')"

log "Refreshing Jenkins kubeconfig"
./scripts/export_kubeconfig_for_jenkins.sh "$CLUSTER_NAME"
docker compose -f infra/platform/docker-compose.yml up -d --force-recreate jenkins

# ---------------------------------------------------------------------------
# 3. MinIO + ELK (Ansible roles; idempotent)
# ---------------------------------------------------------------------------
log "Deploying platform roles (site.yml: kind_cluster, metrics_server, minio, elk)"
DENV=(ANSIBLE_LOCAL_TEMP=/tmp/ansible-tmp ANSIBLE_HOST_KEY_CHECKING=False)
env "${DENV[@]}" .venv/bin/ansible-playbook -i localhost, infra/ansible/site.yml

if ! kubectl -n riskforge wait --for=condition=Available deployment/minio --timeout=180s >/dev/null; then
  warn "MinIO did not become available; collecting pod, PVC, and event diagnostics"
  kubectl -n riskforge get pods -l app=minio -o wide >&2 || true
  kubectl -n riskforge get pvc minio-data >&2 || true
  kubectl -n riskforge describe pods -l app=minio >&2 || true
  kubectl -n riskforge get events --sort-by=.lastTimestamp >&2 || true
  die "MinIO did not become available within 180 seconds"
fi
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
# 5. Load the prepared images (built and optionally pushed by `make setup`)
# ---------------------------------------------------------------------------
if [[ "$REGISTRY" == "dockerhub" ]]; then
  log "Using images pushed by make setup"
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
APP_ALREADY_DEPLOYED=0
if kubectl -n riskforge get deployment/riskforge-coordinator >/dev/null 2>&1; then
  APP_ALREADY_DEPLOYED=1
fi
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

kubectl -n riskforge rollout status deploy/minio --timeout=180s >/dev/null || warn "MinIO not Ready yet"
kubectl -n riskforge rollout restart deploy/riskforge-coordinator deploy/riskforge-analyzer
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

if [[ "$APP_ALREADY_DEPLOYED" != "1" ]] || [[ "${RUN_SMOKE:-0}" == "1" ]]; then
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
else
  ok "existing cluster resumed; skipped the one-time distributed smoke workload"
fi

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
