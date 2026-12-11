#!/usr/bin/env python3
"""Render ignored .env file from config/project.yaml without leaking secrets to stdout."""

from __future__ import annotations

import secrets
from pathlib import Path

import yaml


def main() -> None:
    config_path = Path("config/project.yaml")
    if not config_path.exists():
        raise SystemExit("Missing config/project.yaml; copy config/project.example.yaml first.")

    data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    dockerhub = data.get("dockerhub", {})
    jenkins = data.get("jenkins", {})
    vault = data.get("vault", {})
    minio = data.get("minio", {})

    lines = [
        f"DOCKERHUB_USERNAME={dockerhub.get('username', '')}",
        f"DOCKERHUB_REPO_PREFIX={dockerhub.get('repo_prefix', 'riskforge')}",
        f"REGISTRY_MODE={data.get('registry_mode', 'dockerhub')}",
        f"JENKINS_HOST_PORT={jenkins.get('host_port', 8080)}",
        f"VAULT_HOST_PORT={vault.get('host_port', 8200)}",
        f"VAULT_ROOT_TOKEN={vault.get('root_token') or 'riskforge-dev-token'}",
        f"MINIO_ROOT_USER={minio.get('root_user') or 'riskforge'}",
        f"MINIO_ROOT_PASSWORD={minio.get('root_password') or secrets.token_urlsafe(18)}",
    ]

    env_path = Path(".env")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    env_path.chmod(0o600)
    print(f"Rendered {env_path} from {config_path} (permissions 0600; secrets not printed).")


if __name__ == "__main__":
    main()
