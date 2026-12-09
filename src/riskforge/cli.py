"""Command-line entry point for a local report."""

import argparse
import asyncio
import json

from riskforge.coordinator.api import submit, JobRequest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--paths", type=int, default=50_000)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(submit(JobRequest(paths=args.paths))), indent=2))


if __name__ == "__main__":
    main()

