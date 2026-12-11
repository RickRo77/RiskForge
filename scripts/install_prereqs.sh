#!/usr/bin/env bash
set -euo pipefail

os_name="$(uname -s)"
arch_raw="$(uname -m)"
case "$arch_raw" in
  x86_64|amd64) arch="amd64" ;;
  arm64|aarch64) arch="arm64" ;;
  *) printf 'Unsupported architecture: %s\n' "$arch_raw" >&2; exit 1 ;;
esac

printf 'RiskForge prerequisite setup (%s / %s)\n' "$os_name" "$arch"

if [[ "$os_name" == "Darwin" ]]; then
  if ! command -v brew >/dev/null 2>&1; then
    printf 'Homebrew is required on macOS. Install from https://brew.sh and re-run.\n' >&2
    exit 1
  fi
  brew install jq make kubectl kind helm hashicorp/tap/vault uv || true
  if ! command -v python3 >/dev/null 2>&1; then
    brew install python@3.12
  fi
elif [[ "$os_name" == "Linux" ]]; then
  if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update
    sudo apt-get install -y curl jq make ca-certificates gnupg
    if ! command -v python3 >/dev/null 2>&1; then
      sudo apt-get install -y python3 python3-venv python3-pip
    fi
  elif command -v dnf >/dev/null 2>&1; then
    sudo dnf install -y curl jq make python3 python3-pip
  fi

  if ! command -v uv >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
  fi
  if ! command -v kind >/dev/null 2>&1; then
    curl -fL -o /tmp/kind "https://kind.sigs.k8s.io/dl/v0.30.0/kind-linux-${arch}"
    chmod +x /tmp/kind
    sudo install -m 0755 /tmp/kind /usr/local/bin/kind
    rm -f /tmp/kind
  fi
  if ! command -v kubectl >/dev/null 2>&1; then
    kver="$(curl -fsSL https://dl.k8s.io/release/stable.txt)"
    curl -fL -o /tmp/kubectl "https://dl.k8s.io/release/${kver}/bin/linux/${arch}/kubectl"
    sudo install -m 0755 /tmp/kubectl /usr/local/bin/kubectl
    rm -f /tmp/kubectl
  fi
  if ! command -v helm >/dev/null 2>&1; then
    curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
  fi
else
  printf 'Unsupported OS: %s (expected Darwin or Linux)\n' "$os_name" >&2
  exit 1
fi

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

if command -v uv >/dev/null 2>&1; then
  [[ -d .venv ]] || uv venv .venv
  uv pip install --python .venv/bin/python -r requirements.txt
  uv pip install --python .venv/bin/python ansible
  .venv/bin/ansible-galaxy collection install kubernetes.core community.hashi_vault
else
  [[ -d .venv ]] || python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt ansible
  .venv/bin/ansible-galaxy collection install kubernetes.core community.hashi_vault
fi

printf 'Prerequisite setup complete. Verify with: make doctor\n'
