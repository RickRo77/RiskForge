#!/usr/bin/env bash
set -euo pipefail

config_file="${RISKFORGE_CONFIG:-config/project.yaml}"
if ! command -v vault >/dev/null 2>&1; then
  printf 'Vault CLI is not installed or is not on PATH. Install it, then rerun make vault-seed.\n' >&2
  exit 127
fi
if [[ ! -f "$config_file" ]]; then
  printf 'Missing %s; copy config/project.example.yaml and fill it first.\n' "$config_file" >&2
  exit 1
fi

py_bin="python3"
if [[ -x ".venv/bin/python" ]]; then
  py_bin=".venv/bin/python"
fi

# Portable Bash 3.2+ parsing (avoids mapfile so default macOS /bin/bash works).
# Emit `key=value` lines and source them into the current shell so that empty
# values (e.g. a blank MinIO password) are preserved reliably; a positional
# `while read` loop silently drops an empty final line.
parsed="$("$py_bin" - "$config_file" <<'PY'
import sys
from pathlib import Path
import yaml

data = yaml.safe_load(Path(sys.argv[1]).read_text(encoding="utf-8"))
dh = data.get("dockerhub", {}) or {}
mi = data.get("minio", {}) or {}
print(f"dockerhub_user={dh.get('username', '') or ''}")
print(f"dockerhub_token={dh.get('access_token', '') or ''}")
print(f"minio_user={mi.get('root_user', 'riskforge') or 'riskforge'}")
print(f"minio_password={mi.get('root_password', '') or ''}")
PY
)"
# shellcheck disable=SC1090
eval "$parsed"

[[ -n "$dockerhub_user" && -n "$dockerhub_token" ]] || { echo 'Fill dockerhub.username and dockerhub.access_token first.' >&2; exit 1; }
# The Ansible `vault_secrets` role syncs MinIO credentials from Vault into the
# `riskforge-minio` Kubernetes Secret, which the MinIO Deployment reads. So the
# Vault value must be the SAME password the cluster already uses, otherwise the
# MinIO pod is out of sync and clients get SignatureDoesNotMatch. Prefer, in order:
# 1) config minio.root_password, 2) the live cluster Secret, 3) a fresh secret.
if [[ -z "$minio_password" ]] && command -v kubectl >/dev/null 2>&1; then
  minio_password="$(kubectl -n riskforge get secret riskforge-minio -o jsonpath='{.data.root-password}' 2>/dev/null | base64 -d 2>/dev/null || true)"
  if [[ -n "$minio_password" ]]; then
    printf 'Reusing existing MinIO password from the riskforge-minio cluster Secret.\n'
  fi
fi
if [[ -z "$minio_password" ]]; then
  minio_password="$("$py_bin" -c 'import secrets; print(secrets.token_urlsafe(24))')"
  printf 'Generated a MinIO password for Vault; it is not written to tracked files.\n'
fi

: "${VAULT_ADDR:=http://localhost:8200}"
: "${VAULT_TOKEN:=riskforge-dev-token}"
export VAULT_ADDR VAULT_TOKEN
vault status >/dev/null
vault secrets enable -path=secret kv-v2 2>/dev/null || true
vault kv put secret/riskforge/dockerhub username="$dockerhub_user" access_token="$dockerhub_token" >/dev/null
vault kv put secret/riskforge/minio root_user="$minio_user" root_password="$minio_password" >/dev/null
vault policy write riskforge-read - <<'POLICY' >/dev/null
path "secret/data/riskforge/*" { capabilities = ["read"] }
POLICY
vault auth enable approle 2>/dev/null || true
vault write auth/approle/role/riskforge token_policies=riskforge-read token_ttl=1h token_max_ttl=4h >/dev/null
role_id="$(vault read -field=role_id auth/approle/role/riskforge/role-id)"
secret_id="$(vault write -field=secret_id -f auth/approle/role/riskforge/secret-id)"
printf 'Vault seeded. Store these as Jenkins credentials VAULT_ROLE_ID and VAULT_SECRET_ID:\n%s\n%s\n' "$role_id" "$secret_id"
