#!/usr/bin/env bash
set -euo pipefail

# Verify no sensitive files or secret literals are tracked by Git.
tracked_forbidden="$(git ls-files | grep -E '(^config/project\.yaml$|^\.env$|^secrets\.txt$|\.pem$|\.key$)' || true)"
if [[ -n "$tracked_forbidden" ]]; then
  printf 'SECURITY FAIL: sensitive files are tracked in git:\n%s\n' "$tracked_forbidden" >&2
  exit 1
fi

secret_hits="$(git grep -nE '(dckr_pat_[A-Za-z0-9_-]+|ghp_[A-Za-z0-9]{20,}|BEGIN (RSA|EC|OPENSSH) PRIVATE KEY|AKIA[0-9A-Z]{16})' -- ':!docs/' || true)"
if [[ -n "$secret_hits" ]]; then
  printf 'SECURITY FAIL: potential secret token detected in tracked files:\n%s\n' "$secret_hits" >&2
  exit 1
fi

printf 'Secret hygiene check passed.\n'
