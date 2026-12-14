#!/usr/bin/env bash
set -euo pipefail

kibana_url="${KIBANA_URL:-http://localhost:30601}"
ndjson_file="${1:-infra/elk/kibana/dashboard.ndjson}"

if [[ ! -f "$ndjson_file" ]]; then
  printf 'Missing dashboard NDJSON: %s\n' "$ndjson_file" >&2
  exit 1
fi

pf_pid=""
cleanup() {
  if [[ -n "$pf_pid" ]]; then
    kill "$pf_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT

if ! curl -fsS "${kibana_url}/api/status" >/dev/null 2>&1; then
  if command -v kubectl >/dev/null 2>&1; then
    kubectl -n elk port-forward svc/kibana 30601:5601 >/tmp/kibana-pf.log 2>&1 &
    pf_pid=$!
    sleep 3
  fi
fi

curl -fsS -X POST "${kibana_url}/api/saved_objects/_import?overwrite=true" \
  -H "kbn-xsrf: true" \
  --form "file=@${ndjson_file}"
printf '\nImported RiskForge Operations dashboard into %s\n' "$kibana_url"
