#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"
command -v python3 >/dev/null || { echo 'Python 3.12.3 is required.' >&2; exit 1; }
python3 --version
[[ -f config/project.yaml ]] || cp config/project.example.yaml config/project.yaml
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install ansible pytest ruff hvac locust
ansible-galaxy collection install kubernetes.core community.hashi_vault
python -m pytest -q
python -m ruff check .
echo 'Recreate complete. Fill config/project.yaml, then follow docs/MANUAL_STEPS.md.'
