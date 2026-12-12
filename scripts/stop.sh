#!/usr/bin/env bash
# Stop project containers but retain the kind cluster, images, and volumes.
set -euo pipefail

CLUSTER_NAME="${CLUSTER_NAME:-riskforge}"

log() { printf '\033[1;36m==> %s\033[0m\n' "$*"; }
ok()  { printf '\033[1;32m  ok  %s\033[0m\n' "$*"; }

stop_process() {
  local pattern="$1"
  local label="$2"
  if pkill -f "$pattern" 2>/dev/null; then
    ok "$label stopped"
  else
    ok "no $label running"
  fi
}

log "Stopping RiskForge host processes"
stop_process '[k]ubectl.*port-forward.*(riskforge|elk|30080|18000|30601|30901)' "kubectl port-forward"
stop_process '[u]vicorn.*riskforge\.(coordinator|analyzer)\.' "RiskForge API server"
stop_process '[p]ython.*-m riskforge\.worker\.main' "RiskForge worker"
stop_process '[l]ocust.*loadtest/locustfile\.py' "RiskForge load test"

log "Stopping the optional local Docker Compose stack"
docker compose -f docker/docker-compose.yml stop || true

log "Stopping Jenkins and Vault (keeping containers and volumes)"
docker compose -f infra/platform/docker-compose.yml stop || true

log "Stopping kind nodes for '$CLUSTER_NAME' (this stops all pods in that cluster)"
kind_nodes="$(docker ps -q --filter "label=io.x-k8s.kind.cluster=${CLUSTER_NAME}")"
if [[ -n "$kind_nodes" ]]; then
  while IFS= read -r node_id; do
    if [[ -n "$node_id" ]]; then docker stop "$node_id" >/dev/null; fi
  done <<< "$kind_nodes"
  ok "kind cluster stopped; run 'make start' to resume"
else
  ok "no running kind nodes found"
fi

log "Stopping any standalone RiskForge containers"
standalone_containers="$(docker ps -q --filter name=riskforge)"
if [[ -n "$standalone_containers" ]]; then
  while IFS= read -r container_id; do
    if [[ -n "$container_id" ]]; then docker stop "$container_id" >/dev/null; fi
  done <<< "$standalone_containers"
  ok "standalone RiskForge containers stopped"
else
  ok "no standalone RiskForge containers running"
fi

ok "stopped; Docker images, cluster containers, and volumes are preserved"
