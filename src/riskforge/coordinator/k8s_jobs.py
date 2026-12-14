"""Kubernetes Indexed Job definitions and wave execution for distributed simulation."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path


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


def chunks_for_worker(
    wave_assignments: list[ChunkAssignment],
    worker_index: int,
    workers: int,
) -> list[ChunkAssignment]:
    """Deterministically partition a wave's chunks across `workers` Indexed Job pods."""
    if worker_index < 0 or worker_index >= workers:
        return []
    total = len(wave_assignments)
    if total == 0:
        return []
    base, extra = divmod(total, workers)
    start = worker_index * base + min(worker_index, extra)
    size = base + (1 if worker_index < extra else 0)
    return wave_assignments[start : start + size]


def k8s_in_cluster() -> bool:
    return Path("/var/run/secrets/kubernetes.io/serviceaccount/token").exists()


def indexed_job_manifest(
    job_id: str,
    image: str,
    workers: int,
    namespace: str = "riskforge",
    wave: int = 0,
    wave_start_chunk: int = 0,
    wave_end_chunk: int | None = None,
    paths: int = 1_000_000,
    chunk_paths: int = 100_000,
    seed: int = 42,
    worker_cpu_limit: str = "1",
    worker_memory_limit: str = "300Mi",
    minio_endpoint: str = "minio.riskforge.svc.cluster.local:9000",
    minio_bucket: str = "riskforge",
    image_pull_policy: str = "IfNotPresent",
) -> dict:
    """Return a server-ready Indexed Job manifest; workers read JOB_COMPLETION_INDEX."""
    end_chunk_str = "" if wave_end_chunk is None else str(wave_end_chunk)
    job_name = f"riskforge-{job_id[:16]}-w{wave}".lower()
    env_list = [
        {"name": "JOB_ID", "value": job_id},
        {"name": "WORKERS", "value": str(workers)},
        {"name": "WAVE_START_CHUNK", "value": str(wave_start_chunk)},
        {"name": "WAVE_END_CHUNK", "value": end_chunk_str},
        {"name": "PATHS", "value": str(paths)},
        {"name": "CHUNK_PATHS", "value": str(chunk_paths)},
        {"name": "MASTER_SEED", "value": str(seed)},
        {"name": "GIT_SHA", "value": os.getenv("GIT_SHA", "dev")},
        {"name": "MINIO_ENDPOINT", "value": minio_endpoint},
        {"name": "MINIO_BUCKET", "value": minio_bucket},
        {"name": "MINIO_SECURE", "value": os.getenv("MINIO_SECURE", "false")},
        {
            "name": "MINIO_ACCESS_KEY",
            "valueFrom": {"secretKeyRef": {"name": "riskforge-minio", "key": "root-user"}},
        },
        {
            "name": "MINIO_SECRET_KEY",
            "valueFrom": {"secretKeyRef": {"name": "riskforge-minio", "key": "root-password"}},
        },
    ]

    return {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {
            "name": job_name,
            "namespace": namespace,
            "labels": {"app": "riskforge-worker", "riskforge-job": job_id[:20]},
        },
        "spec": {
            "completionMode": "Indexed",
            "completions": workers,
            "parallelism": workers,
            "backoffLimit": 2,
            "ttlSecondsAfterFinished": 300,
            "template": {
                "metadata": {"labels": {"app": "riskforge-worker", "riskforge-job": job_id[:20]}},
                "spec": {
                    "restartPolicy": "Never",
                    "securityContext": {"runAsNonRoot": True, "runAsUser": 10001},
                    "containers": [
                        {
                            "name": "worker",
                            "image": image,
                            "imagePullPolicy": image_pull_policy,
                            "env": env_list,
                            "resources": {
                                "requests": {"cpu": "250m", "memory": "128Mi"},
                                "limits": {"cpu": worker_cpu_limit, "memory": worker_memory_limit},
                            },
                        }
                    ],
                },
            },
        },
    }


def run_k8s_indexed_job(manifest: dict, namespace: str = "riskforge", timeout_seconds: int = 300) -> dict:
    """Submit a Kubernetes Indexed Job and wait for all completions."""
    from kubernetes import client, config

    if k8s_in_cluster():
        config.load_incluster_config()
    else:
        config.load_kube_config()

    batch_api = client.BatchV1Api()
    job_name = manifest["metadata"]["name"]
    completions = int(manifest["spec"]["completions"])
    batch_api.create_namespaced_job(namespace=namespace, body=manifest)

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        status = batch_api.read_namespaced_job_status(name=job_name, namespace=namespace).status
        succeeded = int(status.succeeded or 0)
        failed = int(status.failed or 0)
        if succeeded >= completions:
            return {"job_name": job_name, "succeeded": succeeded, "failed": failed}
        for condition in status.conditions or []:
            if condition.type == "Failed" and condition.status == "True":
                raise RuntimeError(f"Kubernetes job {job_name} failed: {condition.message}")
        time.sleep(0.5)

    raise TimeoutError(f"Kubernetes job {job_name} timed out after {timeout_seconds}s")
