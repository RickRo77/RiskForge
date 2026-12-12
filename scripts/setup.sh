#!/usr/bin/env bash
# Install project tooling and build app/platform images. Does not start services.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

SKIP_TESTS="${SKIP_TESTS:-0}"

log()  { printf '\033[1;36m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m  ok  %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31m fail %s\033[0m\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "Missing required command: $1"; }

for cmd in docker python3 git; do need "$cmd"; done
docker info >/dev/null 2>&1 || die "Docker daemon not reachable. Start Docker Desktop."
[[ -f config/project.yaml ]] || die "Missing config/project.yaml (copy config/project.example.yaml and configure it first)."

if [[ ! -x .venv/bin/python ]]; then
  if command -v uv >/dev/null 2>&1; then uv venv .venv; else python3 -m venv .venv; fi
fi
PY=.venv/bin/python

log "Checking repository secret hygiene"
./scripts/check_secrets.sh

log "Installing Python dependencies and Ansible collections"
if command -v uv >/dev/null 2>&1; then
  uv pip install --python "$PY" -r requirements.txt >/dev/null
  uv pip install --python "$PY" ansible locust >/dev/null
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

# Keep generated credentials stable between setup/start cycles.
[[ -f .env ]] || "$PY" scripts/render_env.py >/dev/null
set -a
# shellcheck disable=SC1091
. .env
set +a

REGISTRY="${REGISTRY:-${REGISTRY_MODE:-kind-load}}"
DOCKERHUB_USERNAME="${DOCKERHUB_USERNAME:-}"
DOCKERHUB_REPO_PREFIX="${DOCKERHUB_REPO_PREFIX:-riskforge}"
if [[ "$REGISTRY" == "dockerhub" && -z "$DOCKERHUB_USERNAME" ]]; then
  DOCKERHUB_USERNAME="$("$PY" - <<'PY'
import pathlib
import yaml

config = yaml.safe_load(pathlib.Path("config/project.yaml").read_text()) or {}
print((config.get("dockerhub") or {}).get("username") or "")
PY
)"
fi
if [[ "$REGISTRY" == "dockerhub" ]]; then
  [[ -n "$DOCKERHUB_USERNAME" ]] || die "Docker Hub username is empty; configure dockerhub.username"
fi
IMAGE_PREFIX="${DOCKERHUB_USERNAME:-riskforge}/${DOCKERHUB_REPO_PREFIX}"
TAG="${IMAGE_TAG:-local}"

log "Building coordinator, worker, and analyzer images (${IMAGE_PREFIX}-*:${TAG})"
docker build -f docker/coordinator.Dockerfile -t "${IMAGE_PREFIX}-coordinator:${TAG}" .
docker build -f docker/worker.Dockerfile -t "${IMAGE_PREFIX}-worker:${TAG}" .
docker build -f docker/analyzer.Dockerfile -t "${IMAGE_PREFIX}-analyzer:${TAG}" .

log "Building Jenkins image and pulling the Vault image"
docker build -f infra/platform/Dockerfile.jenkins -t riskforge/jenkins:local infra/platform
docker pull hashicorp/vault:1.18

if [[ "$REGISTRY" == "dockerhub" ]]; then
  TOKEN="$("$PY" - <<'PY'
import pathlib
import yaml

config = yaml.safe_load(pathlib.Path("config/project.yaml").read_text()) or {}
print((config.get("dockerhub") or {}).get("access_token") or "")
PY
)"
  [[ -n "$TOKEN" ]] || die "Docker Hub access token is empty; configure dockerhub.access_token"

  log "Pushing the three app images to Docker Hub"
  printf '%s' "$TOKEN" | docker login --username "$DOCKERHUB_USERNAME" --password-stdin >/dev/null
  docker push "${IMAGE_PREFIX}-coordinator:${TAG}"
  docker push "${IMAGE_PREFIX}-worker:${TAG}"
  docker push "${IMAGE_PREFIX}-analyzer:${TAG}"
fi

ok "setup complete (registry mode: ${REGISTRY}); run 'make start' to launch the project"
