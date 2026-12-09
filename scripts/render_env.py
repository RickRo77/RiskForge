#!/usr/bin/env python3
"""Phase 0 placeholder; config rendering is implemented with the application stack."""

from pathlib import Path


def main() -> None:
    config = Path("config/project.yaml")
    if not config.exists():
        raise SystemExit("Missing config/project.yaml; copy config/project.example.yaml first.")
    print(f"Found {config}; rendering will be enabled in Phase 1.")


if __name__ == "__main__":
    main()

