#!/usr/bin/env bash
# Tear down everything `make everything` starts. Idempotent; safe to run twice.
#
# Usage:
#   make stop           # stop + delete cluster & containers, keep Jenkins/Vault data + images
#   make nuke           # same, but also delete Jenkins volume and RiskForge Docker images
#   KEEP_CLUSTER=1 make stop   # keep the kind cluster, only stop Jenkins + Vault
set -uo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

CLUSTER_NAME="${CLUSTER_NAME:-riskforge}"
KEEP_CLUSTER="${KEEP_CLUSTER:-0}"
DELETE_VOLUMES="${DELETE_VOLUMES:-0}"   # 1 = also remove the Jenkins home volume
DELETE_IMAGES="${DELETE_IMAGES:-0}"     # 1 = also remove built riskforge images

log()  { printf '\033[1;36m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m  ok  %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m warn %s\033[0m\n' "$*"; }

# 1. Kill any background port-forwards started by first_run.sh
log "Killing stray kubectl port-forwards"
pkill -f "kubectl.*port-forward.*riskforge" 2>/dev/null && ok "port-forwards stopped" || ok "none running"

# 2. Jenkins + Vault containers (on the shared 'kind' network)
log "Stopping Jenkins + Vault (Compose)"
if docker compose -f infra/platform/docker-compose.yml ps -q 2>/dev/null | grep -q .; then
  if [[ "$DELETE_VOLUMES" == "1" ]]; then
    docker compose -f infra/platform/docker-compose.yml down -v >/dev/null
    ok "containers + volumes removed"
  else
    docker compose -f infra/platform/docker-compose.yml down >/dev/null
    ok "containers stopped (Jenkins volume kept)"
  fi
else
  ok "not running"
fi

# 3. kind cluster (this also stops all app/ELK/MinIO pods inside it)
if [[ "$KEEP_CLUSTER" == "1" ]]; then
  warn "KEEP_CLUSTER=1: leaving kind cluster '$CLUSTER_NAME' running"
else
  log "Deleting kind cluster '$CLUSTER_NAME'"
  if kind get clusters 2>/dev/null | grep -qx "$CLUSTER_NAME"; then
    kind delete cluster --name "$CLUSTER_NAME"
  else
    ok "cluster not present"
  fi
fi

# 4. The external 'kind' Docker network only exists because of this project
log "Removing external Docker network 'kind'"
docker network rm kind >/dev/null 2>&1 && ok "network removed" || ok "network not present"

# 5. Optional: drop built images
if [[ "$DELETE_IMAGES" == "1" ]]; then
  log "Removing built RiskForge images"
  imgs="$(docker images --format '{{.Repository}}:{{.Tag}}' | grep -E '/riskforge-(coordinator|worker|analyzer):' || true)"
  if [[ -n "$imgs" ]]; then
    printf '%s\n' "$imgs" | xargs -r docker rmi -f >/dev/null 2>&1 || true
    ok "images removed"
  else
    ok "no images to remove"
  fi
fi

log "Done. Remaining RiskForge Docker containers:"
docker ps -a --filter "name=platform-" --filter "name=riskforge" --format '  {{.Names}} ({{.Status}})' | grep . || echo "  none"
