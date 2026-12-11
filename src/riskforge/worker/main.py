"""Worker entry point: processes assigned chunks in an Indexed Job and writes results to storage."""

from __future__ import annotations

import os
import time

import numpy as np

from riskforge.coordinator.k8s_jobs import assignments, chunks_for_worker
from riskforge.logging_setup import configure_logging
from riskforge.simulation import Portfolio, default_portfolio, edges_for, simulate_chunk
from riskforge.storage import StorageBackend, get_storage_from_env


def run_worker(storage: StorageBackend | None = None) -> list[dict]:
    active_storage = storage or get_storage_from_env()
    logger = configure_logging("worker")

    job_id = os.environ.get("JOB_ID", "local-job")
    worker_index = int(os.environ.get("JOB_COMPLETION_INDEX", "0"))
    wave_start_chunk = int(os.environ.get("WAVE_START_CHUNK", "0"))
    wave_end_chunk_raw = os.environ.get("WAVE_END_CHUNK", "")
    workers = int(os.environ.get("WORKERS", "1"))

    spec_key = f"jobs/{job_id}/spec.json"
    if active_storage.exists(spec_key):
        spec = active_storage.get_json(spec_key)
        portfolio = Portfolio.from_dict(spec["portfolio"])
        edges = np.asarray(spec["edges"], dtype=float)
        paths = int(spec["paths"])
        chunk_paths = int(spec["chunk_paths"])
        seed = int(spec["seed"])
        model = str(spec.get("model", "gbm"))
        student_df = int(spec.get("student_df", 5))
    else:
        paths = int(os.environ.get("PATHS", "100000"))
        chunk_paths = int(os.environ.get("CHUNK_PATHS", "100000"))
        seed = int(os.environ.get("MASTER_SEED", "42"))
        model = os.environ.get("MODEL", "gbm")
        student_df = int(os.environ.get("STUDENT_DF", "5"))
        portfolio = default_portfolio()
        edges = edges_for(portfolio.value, volatility=portfolio.approximate_annual_volatility, horizon_days=portfolio.horizon_days)

    all_assignments = assignments(paths, chunk_paths)
    wave_end_chunk = int(wave_end_chunk_raw) if wave_end_chunk_raw.strip() else len(all_assignments)
    wave_assignments = all_assignments[wave_start_chunk:wave_end_chunk]
    my_chunks = chunks_for_worker(wave_assignments, worker_index=worker_index, workers=max(workers, 1))

    results: list[dict] = []
    for chunk in my_chunks:
        started = time.perf_counter()
        result = simulate_chunk(
            portfolio,
            chunk.start,
            chunk.count,
            seed,
            edges,
            chunk_index=chunk.index,
            model=model,
            student_df=student_df,
        )
        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        chunk_key = f"jobs/{job_id}/chunks/chunk_{chunk.index}.json"
        active_storage.put_json(chunk_key, result)
        results.append(result)
        logger.info(
            "worker_done",
            extra={
                "fields": {
                    "event": "worker_done",
                    "job_id": job_id,
                    "worker_index": worker_index,
                    "chunk_index": chunk.index,
                    "seed_index": chunk.index,
                    "paths": chunk.count,
                    "paths_simulated": chunk.count,
                    "duration_ms": duration_ms,
                    "model": model,
                    "status": "completed",
                }
            },
        )
    return results


def main() -> None:
    run_worker()


if __name__ == "__main__":
    main()
