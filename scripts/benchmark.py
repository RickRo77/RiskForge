#!/usr/bin/env python3
"""Measure local chunk execution and write a CSV plus a PNG when matplotlib exists."""

import csv
import sys
import time
from pathlib import Path

sys.path.insert(0, "src")

from riskforge.simulation import default_portfolio, edges_for, simulate_chunk


def main() -> None:
    output_dir = Path("benchmark-results")
    output_dir.mkdir(exist_ok=True)
    rows = []
    portfolio = default_portfolio()
    edges = edges_for(portfolio.value)
    for paths in (10_000, 50_000, 100_000, 200_000, 500_000):
        started = time.perf_counter()
        simulate_chunk(portfolio, 0, paths, 42, edges, chunk_index=0)
        rows.append({"mode": "local", "paths": paths, "workers": 1, "seconds": round(time.perf_counter() - started, 4)})
    with (output_dir / "benchmark.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    try:
        import matplotlib.pyplot as plt
        plt.plot([r["paths"] for r in rows], [r["seconds"] for r in rows], marker="o")
        plt.xlabel("Simulation paths")
        plt.ylabel("Seconds")
        plt.title("RiskForge local crossover benchmark")
        plt.savefig(output_dir / "benchmark.png", dpi=140, bbox_inches="tight")
    except ImportError:
        print("matplotlib is not installed; CSV was still written")
    print(f"Wrote {output_dir / 'benchmark.csv'}")


if __name__ == "__main__":
    main()

