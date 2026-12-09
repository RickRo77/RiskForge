#!/usr/bin/env bash
set -euo pipefail

cat <<'EOF'
RiskForge prerequisite installer for Ubuntu 22.04/24.04 inside WSL2.
Review the commands before running; sudo and network access are required.
EOF

sudo apt-get update
sudo apt-get install -y curl jq make python3.12 python3.12-venv

python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install ansible pytest ruff
ansible-galaxy collection install kubernetes.core community.hashi_vault

if ! command -v kind >/dev/null 2>&1; then
  arch="$(dpkg --print-architecture)"
  case "$arch" in
    amd64) kind_arch="amd64" ;;
    arm64) kind_arch="arm64" ;;
    *) printf 'Unsupported Debian architecture for kind: %s\n' "$arch" >&2; exit 1 ;;
  esac
  curl -fL -o ./kind "https://kind.sigs.k8s.io/dl/v0.30.0/kind-linux-${kind_arch}"
  chmod +x ./kind
  sudo install -m 0755 ./kind /usr/local/bin/kind
  rm -f ./kind
fi

if ! command -v helm >/dev/null 2>&1; then
  curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
fi

cat <<'EOF'
Install kubectl using its official Ubuntu instructions if absent.
Install the Vault CLI using HashiCorp's official Ubuntu repository instructions if absent.
Docker Desktop must have WSL2 integration enabled.
Then verify with: make doctor
EOF

docker --version || true
kubectl version --client || true
kind version || true
helm version --client || true
vault version || true
ansible --version || true
python3.12 --version
jq --version || true

