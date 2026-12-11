#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

[[ -f config/project.yaml ]] || cp config/project.example.yaml config/project.yaml

if command -v uv >/dev/null 2>&1; then
  uv venv --clear .venv
  uv pip install --python .venv/bin/python -r requirements.txt
  uv pip install --python .venv/bin/python ansible
else
  command -v python3 >/dev/null || { echo 'Python 3.11+ or uv is required.' >&2; exit 1; }
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt ansible
fi

.venv/bin/ansible-galaxy collection install kubernetes.core community.hashi_vault
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check .
printf 'Recreate complete. Fill config/project.yaml, then follow docs/MANUAL_STEPS.md (Linux) or docs/MANUAL_STEPS_mac.md (macOS).\n'
