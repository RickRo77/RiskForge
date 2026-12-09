#!/usr/bin/env bash
set -u

root_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
config_file="$root_dir/config/project.yaml"
failures=0

check() {
  local label="$1"; shift
  if "$@" >/dev/null 2>&1; then printf 'OK   %s\n' "$label"; else printf 'FAIL %s\n' "$label"; failures=$((failures + 1)); fi
}

printf 'RiskForge local doctor (%s)\n' "$root_dir"
check 'repository is not under /mnt/c' test "${root_dir#/mnt/c}" = "$root_dir"
check 'config/project.yaml exists' test -f "$config_file"
check 'Docker is reachable' docker info
check 'Python 3 is installed' python3 --version
check 'Make is installed' make --version
check 'kubectl is installed' kubectl version --client
check 'kind is installed' kind version
check 'Helm is installed' helm version --client
check 'Ansible is installed' ansible --version
check 'jq is installed' jq --version
check 'Vault CLI is installed' vault version

if [[ -f "$config_file" ]] && grep -q '^github:' "$config_file" && grep -q '^app:' "$config_file" && grep -q '^minio:' "$config_file"; then
  printf 'OK   required config sections are present\n'
else
  printf 'FAIL required config sections are present\n'; failures=$((failures + 1))
fi

if [[ -r /proc/sys/vm/max_map_count ]] && [[ "$(< /proc/sys/vm/max_map_count)" -ge 262144 ]]; then
  printf 'OK   vm.max_map_count >= 262144\n'
else
  printf 'FAIL vm.max_map_count >= 262144\n'; failures=$((failures + 1))
fi

if command -v docker >/dev/null 2>&1; then
  memory_bytes="$(docker info --format '{{.MemTotal}}' 2>/dev/null || true)"
  if [[ "$memory_bytes" =~ ^[0-9]+$ ]] && (( memory_bytes >= 8 * 1024 * 1024 * 1024 )); then printf 'OK   Docker exposes at least 8 GiB\n'; else printf 'FAIL Docker exposes at least 8 GiB\n'; failures=$((failures + 1)); fi
fi

if (( failures == 0 )); then printf 'Doctor result: GREEN\n'; else printf 'Doctor result: RED (%d check(s) failed)\n' "$failures"; exit 1; fi

