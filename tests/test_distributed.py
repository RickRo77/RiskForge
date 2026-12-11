from riskforge.analyzer.main import AnalyzeRequest, run_analysis
from riskforge.coordinator.api import _load_or_recover_chunks
from riskforge.coordinator.k8s_jobs import assignments, chunks_for_worker, indexed_job_manifest
from riskforge.simulation import default_portfolio, edges_for, simulate_chunk
from riskforge.storage import FileStorage
from riskforge.worker.main import run_worker


def test_assignments_cover_paths_without_overlap():
    chunks = assignments(250_000, 100_000)
    assert [(c.start, c.count) for c in chunks] == [(0, 100_000), (100_000, 100_000), (200_000, 50_000)]


def test_chunks_for_worker_partitions_all_chunks_exactly_once():
    wave = assignments(550_000, 100_000)  # 6 chunks
    assigned = [c.index for w in range(4) for c in chunks_for_worker(wave, w, 4)]
    assert assigned == [0, 1, 2, 3, 4, 5]


def test_indexed_job_has_fault_tolerance_and_security_settings():
    manifest = indexed_job_manifest("abc123", "riskforge/worker:test", 3)
    assert manifest["spec"]["completionMode"] == "Indexed"
    assert manifest["spec"]["ttlSecondsAfterFinished"] == 300
    assert manifest["spec"]["backoffLimit"] == 2
    assert manifest["spec"]["parallelism"] == 3
    pod_spec = manifest["spec"]["template"]["spec"]
    assert pod_spec["securityContext"]["runAsNonRoot"] is True
    container = pod_spec["containers"][0]
    assert container["resources"]["limits"]["cpu"] == "1"
    env_names = {entry["name"] for entry in container["env"]}
    assert {"JOB_ID", "MINIO_ENDPOINT", "MINIO_ACCESS_KEY", "MINIO_SECRET_KEY"} <= env_names


def test_end_to_end_worker_storage_analyzer_equivalence(tmp_path, monkeypatch):
    storage = FileStorage(tmp_path)
    portfolio = default_portfolio()
    edges = edges_for(portfolio.value, volatility=portfolio.approximate_annual_volatility, horizon_days=portfolio.horizon_days)
    job_id = "dist-eq-job"
    paths = 30_000
    chunk_paths = 10_000

    storage.put_json(
        f"jobs/{job_id}/spec.json",
        {
            "job_id": job_id,
            "paths": paths,
            "chunk_paths": chunk_paths,
            "seed": 42,
            "model": "gbm",
            "student_df": 5,
            "horizon_days": portfolio.horizon_days,
            "portfolio": portfolio.to_dict(),
            "edges": edges.tolist(),
        },
    )

    monkeypatch.setenv("JOB_ID", job_id)
    monkeypatch.setenv("WORKERS", "2")
    monkeypatch.setenv("WAVE_START_CHUNK", "0")
    monkeypatch.setenv("WAVE_END_CHUNK", "3")

    chunk_keys = []
    for worker_idx in range(2):
        monkeypatch.setenv("JOB_COMPLETION_INDEX", str(worker_idx))
        run_worker(storage=storage)

    for idx in range(3):
        key = f"jobs/{job_id}/chunks/chunk_{idx}.json"
        assert storage.exists(key)
        chunk_keys.append(key)

    dist_report = run_analysis(
        AnalyzeRequest(
            job_id=job_id,
            chunk_keys=chunk_keys,
            edges=edges.tolist(),
            seed=42,
            tickers=list(portfolio.tickers or ()),
            portfolio_values=portfolio.values.tolist(),
            portfolio_value=portfolio.value,
        ),
        storage=storage,
    )

    local_chunks = [simulate_chunk(portfolio, i * chunk_paths, chunk_paths, 42, edges, chunk_index=i) for i in range(3)]
    local_report = run_analysis(
        AnalyzeRequest(
            job_id="local-eq-job",
            chunks=local_chunks,
            edges=edges.tolist(),
            seed=42,
            tickers=list(portfolio.tickers or ()),
            portfolio_values=portfolio.values.tolist(),
            portfolio_value=portfolio.value,
        ),
        storage=storage,
    )

    assert dist_report["histogram"] == local_report["histogram"]
    assert dist_report["var_95"] == local_report["var_95"]
    assert dist_report["var_99"] == local_report["var_99"]
    assert dist_report["es_95"] == local_report["es_95"]


def test_missing_worker_chunk_is_recovered(tmp_path):
    storage = FileStorage(tmp_path)
    portfolio = default_portfolio()
    edges = edges_for(portfolio.value)
    wave = assignments(20_000, 10_000)
    chunk0 = simulate_chunk(portfolio, 0, 10_000, 42, edges, chunk_index=0)
    storage.put_json("jobs/recover-1/chunks/chunk_0.json", chunk0)

    # chunk_1 is intentionally absent to simulate a lost worker pod
    loaded = _load_or_recover_chunks("recover-1", wave, portfolio, 42, edges, "gbm", 5, storage)
    assert len(loaded) == 2
    assert storage.exists("jobs/recover-1/chunks/chunk_1.json")
