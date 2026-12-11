"""Command-line entry point for a local report."""

from __future__ import annotations

import argparse
import asyncio
import json

from riskforge.coordinator.api import JobRequest, submit


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--paths", type=int, default=50_000)
    parser.add_argument("--horizon-days", type=int, default=10)
    parser.add_argument("--model", choices=("gbm", "student_t"), default="gbm")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    req = JobRequest(paths=args.paths, horizon_days=args.horizon_days, model=args.model, seed=args.seed)
    print(json.dumps(asyncio.run(submit(req)), indent=2))


if __name__ == "__main__":
    main()
