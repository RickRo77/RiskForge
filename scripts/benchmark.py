#!/usr/bin/env python3
"""Benchmark single-machine vs. multi-worker distributed chunk execution and plot speedup."""

from __future__ import annotations

import csv
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, "src")

from riskforge.coordinator.k8s_jobs import assignments, chunks_for_worker
from riskforge.merge import merge_chunks
from riskforge.simulation import Portfolio, default_portfolio, edges_for, simulate_chunk


def _run_worker_slice(args: tuple[dict, list[tuple[int, int, int]], int, list[float]]) -> list[dict]:
    portfolio_dict, slice_items, seed, edges_list = args
    import numpy as np

    portfolio = Portfolio.from_dict(portfolio_dict)
    edges = np.asarray(edges_list, dtype=float)
    return [
        simulate_chunk(portfolio, start, count, seed, edges, chunk_index=idx)
        for idx, start, count in slice_items
    ]


def main() -> None:
    output_dir = Path("benchmark-results")
    output_dir.mkdir(exist_ok=True)
    portfolio = default_portfolio(horizon_days=252)
    edges = edges_for(portfolio.value, volatility=portfolio.approximate_annual_volatility, horizon_days=252)
    portfolio_dict = portfolio.to_dict()
    edges_list = edges.tolist()
    max_workers = min(4, os.cpu_count() or 2)
    chunk_size = 100_000
    rows: list[dict] = []

    for paths in (50_000, 200_000, 500_000, 1_500_000, 10_000_000):
        # Single-worker baseline
        t0 = time.perf_counter()
        local_chunks = [
            simulate_chunk(portfolio, c.start, c.count, 42, edges, chunk_index=c.index)
            for c in assignments(paths, chunk_size)
        ]
        merge_chunks(local_chunks)
        local_sec = round(time.perf_counter() - t0, 4)
        rows.append({"mode": "single-worker", "paths": paths, "workers": 1, "seconds": local_sec})

        # Multi-worker parallel fan-out
        all_chunks = assignments(paths, chunk_size)
        workers = min(max_workers, len(all_chunks))
        worker_payloads = []
        for w_idx in range(workers):
            w_slice = [(c.index, c.start, c.count) for c in chunks_for_worker(all_chunks, w_idx, workers)]
            worker_payloads.append((portfolio_dict, w_slice, 42, edges_list))

        t1 = time.perf_counter()
        with ProcessPoolExecutor(max_workers=workers) as pool:
            nested = list(pool.map(_run_worker_slice, worker_payloads))
        dist_chunks = [chunk for group in nested for chunk in group]
        merge_chunks(dist_chunks)
        dist_sec = round(time.perf_counter() - t1, 4)
        rows.append({"mode": "parallel-workers", "paths": paths, "workers": workers, "seconds": dist_sec})

    with (output_dir / "benchmark.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    try:
        import matplotlib.pyplot as plt

        local_rows = [r for r in rows if r["mode"] == "single-worker"]
        dist_rows = [r for r in rows if r["mode"] == "parallel-workers"]
        plt.figure(figsize=(7.5, 4.2), dpi=140)
        plt.plot([r["paths"] for r in local_rows], [r["seconds"] for r in local_rows], marker="o", label="Single worker (baseline)")
        plt.plot([r["paths"] for r in dist_rows], [r["seconds"] for r in dist_rows], marker="s", label=f"Parallel workers (up to {max_workers})")
        plt.xlabel("Simulation paths")
        plt.ylabel("Seconds")
        plt.title("RiskForge Crossover & Scaling Benchmark (252d horizon)")
        plt.grid(True, alpha=0.25)
        plt.legend()
        plt.tight_layout()
        plt.savefig(output_dir / "benchmark.png")
    except ImportError:
        print("matplotlib is not installed; CSV was still written")
    print(f"Wrote {output_dir / 'benchmark.csv'}")


if __name__ == "__main__":
    main()
