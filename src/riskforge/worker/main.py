"""Process one deterministic Indexed Job chunk and write a JSON artifact."""

import json
import os
from pathlib import Path

from riskforge.coordinator.k8s_jobs import assignments
from riskforge.logging_setup import configure_logging
from riskforge.simulation import default_portfolio, edges_for, simulate_chunk


def main() -> None:
    job_id = os.environ.get("JOB_ID", "local-job")
    index = int(os.environ.get("JOB_COMPLETION_INDEX", "0"))
    paths = int(os.environ.get("PATHS", "100000"))
    chunk_paths = int(os.environ.get("CHUNK_PATHS", "100000"))
    seed = int(os.environ.get("MASTER_SEED", "42"))
    chunk = assignments(paths, chunk_paths)[index]
    portfolio = default_portfolio()
    result = simulate_chunk(portfolio, chunk.start, chunk.count, seed, edges_for(portfolio.value), chunk_index=index)
    output = Path(os.environ.get("OUTPUT_DIR", ".riskforge-data"))
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{job_id}-chunk-{index}.json").write_text(json.dumps(result), encoding="utf-8")
    configure_logging("worker").info("worker_done", extra={"fields": {"event": "worker_done", "job_id": job_id, "worker_index": index, "paths": chunk.count, "status": "completed"}})


if __name__ == "__main__":
    main()

