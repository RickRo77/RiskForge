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

mapfile -t values < <(python3 - "$config_file" <<'PY'
import sys
from pathlib import Path
import yaml

data = yaml.safe_load(Path(sys.argv[1]).read_text())
for value in (
    data["dockerhub"]["username"],
    data["dockerhub"]["access_token"],
    data["minio"]["root_user"],
    data["minio"]["root_password"],
):
    print(value or "")
PY
)
dockerhub_user="${values[0]}"
dockerhub_token="${values[1]}"
minio_user="${values[2]}"
minio_password="${values[3]}"
[[ -n "$dockerhub_user" && -n "$dockerhub_token" ]] || { echo 'Fill dockerhub.username and dockerhub.access_token first.' >&2; exit 1; }
if [[ -z "$minio_password" ]]; then
  minio_password="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  printf 'Generated a MinIO password for Vault; it is not written to tracked files.\n'
fi

: "${VAULT_ADDR:=http://localhost:8200}"
: "${VAULT_TOKEN:=riskforge-dev-token}"
export VAULT_ADDR VAULT_TOKEN
vault status >/dev/null
vault secrets enable -path=secret kv-v2 2>/dev/null || true
vault kv put secret/riskforge/dockerhub username="$dockerhub_user" access_token="$dockerhub_token"
vault kv put secret/riskforge/minio root_user="$minio_user" root_password="$minio_password"
vault policy write riskforge-read - <<'POLICY'
path "secret/data/riskforge/*" { capabilities = ["read"] }
POLICY
vault auth enable approle 2>/dev/null || true
vault write auth/approle/role/riskforge token_policies=riskforge-read token_ttl=1h token_max_ttl=4h >/dev/null
role_id="$(vault read -field=role_id auth/approle/role/riskforge/role-id)"
secret_id="$(vault write -field=secret_id -f auth/approle/role/riskforge/secret-id)"
printf 'Vault seeded. Store these as Jenkins credentials VAULT_ROLE_ID and VAULT_SECRET_ID:\n%s\n%s\n' "$role_id" "$secret_id"
