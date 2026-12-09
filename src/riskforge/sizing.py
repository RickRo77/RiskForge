"""Local/distributed sizing decisions."""

from math import ceil


def choose_mode(paths: int, local_threshold_paths: int, chunk_paths: int, chunks_per_worker: int, max_workers: int) -> dict:
    if min(paths, local_threshold_paths, chunk_paths, chunks_per_worker, max_workers) < 1:
        raise ValueError("sizing values must be positive")
    chunks = ceil(paths / chunk_paths)
    if paths < local_threshold_paths:
        return {"mode": "local", "chunks": chunks, "workers": 1}
    return {"mode": "distributed", "chunks": chunks, "workers": min(ceil(chunks / chunks_per_worker), max_workers)}

