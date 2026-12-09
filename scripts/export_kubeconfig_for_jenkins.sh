#!/usr/bin/env bash
set -euo pipefail
cluster_name="${1:-riskforge}"
output_dir="infra/platform/kubeconfig-jenkins"
output="$output_dir/config"
mkdir -p "$output_dir"
kind get kubeconfig --name "$cluster_name" --internal > "$output"
chmod 600 "$output"
printf 'Wrote %s\n' "$output"

