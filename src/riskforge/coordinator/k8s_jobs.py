"""Kubernetes Indexed Job definitions for distributed simulation waves."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkAssignment:
    index: int
    start: int
    count: int


def assignments(paths: int, chunk_paths: int) -> list[ChunkAssignment]:
    if paths < 1 or chunk_paths < 1:
        raise ValueError("paths and chunk_paths must be positive")
    result = []
    start = 0
    index = 0
    while start < paths:
        count = min(chunk_paths, paths - start)
        result.append(ChunkAssignment(index=index, start=start, count=count))
        start += count
        index += 1
    return result


def indexed_job_manifest(job_id: str, image: str, workers: int, namespace: str = "riskforge") -> dict:
    """Return a server-ready Indexed Job manifest; workers read JOB_COMPLETION_INDEX."""
    return {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {"name": f"riskforge-{job_id[:20]}", "namespace": namespace},
        "spec": {
            "completionMode": "Indexed",
            "completions": workers,
            "parallelism": workers,
            "backoffLimit": 2,
            "ttlSecondsAfterFinished": 300,
            "template": {
                "spec": {
                    "restartPolicy": "Never",
                    "containers": [{
                        "name": "worker",
                        "image": image,
                        "env": [
                            {"name": "JOB_ID", "value": job_id},
                            {"name": "PATHS", "value": "1000000"},
                            {"name": "CHUNK_PATHS", "value": "100000"},
                            {"name": "MASTER_SEED", "value": "42"},
                        ],
                    }],
                }
            },
        },
    }

