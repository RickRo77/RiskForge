"""FastAPI coordinator for local and Kubernetes-distributed Monte Carlo VaR jobs."""

from __future__ import annotations

import csv
import io
import os
import time
from pathlib import Path
from typing import Literal
from uuid import uuid4

import httpx
import numpy as np
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from riskforge.adaptive import should_stop
from riskforge.analyzer.main import AnalyzeRequest, run_analysis
from riskforge.coordinator.k8s_jobs import (
    ChunkAssignment,
    assignments,
    indexed_job_manifest,
    k8s_in_cluster,
    run_k8s_indexed_job,
)
from riskforge.logging_setup import configure_logging
from riskforge.market_data import build_portfolio, sample_portfolio_csv, sample_portfolio_items, sample_prices_csv
from riskforge.plots import render_convergence_png, render_histogram_png
from riskforge.simulation import Portfolio, edges_for, simulate_chunk
from riskforge.sizing import choose_mode
from riskforge.storage import StorageBackend, get_storage_from_env

app = FastAPI(title="RiskForge")
logger = configure_logging("coordinator")
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


class PortfolioItem(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)
    amount: float | None = Field(default=None, gt=0)
    weight: float | None = Field(default=None, gt=0)


class JobRequest(BaseModel):
    paths: int = Field(default=50_000, ge=1, le=10_000_000)
    seed: int = 42
    horizon_days: int = Field(default=10, ge=1, le=1000)
    confidence_levels: list[float] = Field(default_factory=lambda: [0.95, 0.99])
    model: Literal["gbm", "student_t"] = "gbm"
    student_df: int = Field(default=5, ge=3, le=100)
    portfolio: list[PortfolioItem] | None = None
    portfolio_csv: str | None = None
    prices_csv: str | None = None
    total_value: float = Field(default=1_000_000.0, gt=0)
    adaptive_stopping: bool = False
    target_ci_pct: float = Field(default=0.5, gt=0.01, le=25.0)
    workers_override: int | None = Field(default=None, ge=1, le=16)


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
    logger.info(
        "http_request",
        extra={
            "fields": {
                "event": "http_request",
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            }
        },
    )
    return response


def _validate_confidence_levels(levels: list[float]) -> list[float]:
    if not levels:
        raise ValueError("At least one confidence level is required")
    cleaned: list[float] = []
    for raw in levels:
        val = float(raw)
        if val > 1.0:
            val = val / 100.0
        if not (0.5 < val < 1.0):
            raise ValueError(f"Confidence level {raw} must be between 0.50 and 0.9999 (or 50%–99.99%)")
        cleaned.append(val)
    return sorted(set(cleaned))


def _execution_backend() -> str:
    configured = os.getenv("EXECUTION_BACKEND", "auto").strip().lower()
    if configured == "auto":
        return "kubernetes" if k8s_in_cluster() else "local"
    return configured


def _call_analyzer(
    analyze_req: AnalyzeRequest,
    storage: StorageBackend,
) -> dict:
    analyzer_url = os.getenv("ANALYZER_URL", "").strip()
    if analyzer_url:
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(f"{analyzer_url.rstrip('/')}/analyze", json=analyze_req.model_dump())
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            logger.warning(
                "analyzer_fallback",
                extra={"fields": {"event": "analyzer_fallback", "job_id": analyze_req.job_id, "error": str(exc)}},
            )
    return run_analysis(analyze_req, storage=storage)


def _load_or_recover_chunks(
    job_id: str,
    wave_assignments: list[ChunkAssignment],
    portfolio: Portfolio,
    seed: int,
    edges: np.ndarray,
    model: str,
    student_df: int,
    storage: StorageBackend,
) -> list[dict]:
    """Verify every chunk artifact exists in storage and simulate any missing chunk."""
    loaded: list[dict] = []
    for assignment in wave_assignments:
        key = f"jobs/{job_id}/chunks/chunk_{assignment.index}.json"
        if storage.exists(key):
            loaded.append(storage.get_json(key))
        else:
            logger.warning(
                "chunk_recovered",
                extra={"fields": {"event": "chunk_recovered", "job_id": job_id, "chunk_index": assignment.index}},
            )
            chunk = simulate_chunk(
                portfolio,
                assignment.start,
                assignment.count,
                seed,
                edges,
                chunk_index=assignment.index,
                model=model,
                student_df=student_df,
            )
            storage.put_json(key, chunk)
            loaded.append(chunk)
    return loaded


def _load_report(job_id: str) -> dict:
    storage = get_storage_from_env()
    key = f"jobs/{job_id}/report.json"
    try:
        return storage.get_json(key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="job not found") from exc


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return (TEMPLATES_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict:
    return {"status": "ready"}


@app.get("/version")
async def version() -> dict:
    return {
        "git_sha": os.getenv("GIT_SHA", "dev"),
        "build_number": os.getenv("BUILD_NUMBER", "local"),
        "image_tag": os.getenv("IMAGE_TAG", "local"),
    }


@app.get("/sample-data")
async def sample_data() -> dict:
    return {
        "portfolio": sample_portfolio_items(),
        "portfolio_csv": sample_portfolio_csv(),
        "prices_csv": sample_prices_csv(),
    }


@app.post("/jobs")
async def submit(request: JobRequest) -> dict:
    job_id = uuid4().hex
    started = time.perf_counter()

    try:
        confidence_levels = _validate_confidence_levels(request.confidence_levels)
        portfolio_items = [item.model_dump() for item in request.portfolio] if request.portfolio else None
        portfolio, market_meta = build_portfolio(
            portfolio_items=portfolio_items,
            portfolio_csv=request.portfolio_csv,
            prices_csv=request.prices_csv,
            horizon_days=request.horizon_days,
            total_value=request.total_value,
        )
    except ValueError as exc:
        logger.error(
            "job_failed",
            extra={"fields": {"event": "job_failed", "job_id": job_id, "error": str(exc), "status": "failed"}},
        )
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    local_threshold = int(os.getenv("LOCAL_THRESHOLD_PATHS", "200000"))
    chunk_paths = int(os.getenv("CHUNK_PATHS", "100000"))
    chunks_per_worker = int(os.getenv("CHUNKS_PER_WORKER", "5"))
    max_workers = int(os.getenv("MAX_WORKERS", "6"))

    sizing = choose_mode(request.paths, local_threshold, chunk_paths, chunks_per_worker, max_workers)
    if request.workers_override is not None and sizing["mode"] == "distributed":
        sizing["workers"] = min(request.workers_override, sizing["chunks"])

    backend = _execution_backend()
    effective_distributed = sizing["mode"] == "distributed" and backend == "kubernetes"

    logger.info(
        "job_submitted",
        extra={
            "fields": {
                "event": "job_submitted",
                "job_id": job_id,
                "paths": request.paths,
                "horizon_days": request.horizon_days,
                "model": request.model,
                "mode": sizing["mode"],
                "workers": sizing["workers"],
                "chunks": sizing["chunks"],
            }
        },
    )

    storage = get_storage_from_env()
    edges = edges_for(
        portfolio.value,
        volatility=portfolio.approximate_annual_volatility,
        horizon_days=portfolio.horizon_days,
    )
    spec = {
        "job_id": job_id,
        "paths": request.paths,
        "chunk_paths": chunk_paths,
        "seed": request.seed,
        "model": request.model,
        "student_df": request.student_df,
        "horizon_days": portfolio.horizon_days,
        "confidence_levels": confidence_levels,
        "portfolio": portfolio.to_dict(),
        "edges": edges.tolist(),
    }
    storage.put_json(f"jobs/{job_id}/spec.json", spec)

    all_assignments = assignments(request.paths, chunk_paths)
    wave_size = max(sizing["workers"], 1) if sizing["mode"] == "distributed" else len(all_assignments)
    if not request.adaptive_stopping:
        wave_size = len(all_assignments)

    collected_chunks: list[dict] = []
    collected_keys: list[str] = []
    convergence: list[dict] = []
    stopped_early = False
    workers_launched = 0

    try:
        wave_idx = 0
        for wave_start in range(0, len(all_assignments), max(wave_size, 1)):
            wave_slice = all_assignments[wave_start : wave_start + max(wave_size, 1)]
            wave_end = wave_start + len(wave_slice)
            wave_workers = min(sizing["workers"], len(wave_slice))

            if effective_distributed:
                workers_launched = max(workers_launched, wave_workers)
                manifest = indexed_job_manifest(
                    job_id=job_id,
                    image=os.getenv("WORKER_IMAGE", "riskforge/worker:local"),
                    workers=wave_workers,
                    namespace=os.getenv("K8S_NAMESPACE", "riskforge"),
                    wave=wave_idx,
                    wave_start_chunk=wave_start,
                    wave_end_chunk=wave_end,
                    paths=request.paths,
                    chunk_paths=chunk_paths,
                    seed=request.seed,
                    worker_cpu_limit=os.getenv("WORKER_CPU_LIMIT", "1"),
                    worker_memory_limit=os.getenv("WORKER_MEMORY_LIMIT", "300Mi"),
                    minio_endpoint=os.getenv("MINIO_ENDPOINT", "minio.riskforge.svc.cluster.local:9000"),
                    minio_bucket=os.getenv("MINIO_BUCKET", "riskforge"),
                    image_pull_policy=os.getenv("WORKER_IMAGE_PULL_POLICY", "IfNotPresent"),
                )
                run_k8s_indexed_job(manifest, namespace=os.getenv("K8S_NAMESPACE", "riskforge"))
                wave_chunks = _load_or_recover_chunks(
                    job_id,
                    wave_slice,
                    portfolio,
                    request.seed,
                    edges,
                    request.model,
                    request.student_df,
                    storage,
                )
                collected_chunks.extend(wave_chunks)
                collected_keys.extend(f"jobs/{job_id}/chunks/chunk_{a.index}.json" for a in wave_slice)
            else:
                for assignment in wave_slice:
                    chunk = simulate_chunk(
                        portfolio,
                        assignment.start,
                        assignment.count,
                        request.seed,
                        edges,
                        chunk_index=assignment.index,
                        model=request.model,
                        student_df=request.student_df,
                    )
                    key = f"jobs/{job_id}/chunks/chunk_{assignment.index}.json"
                    storage.put_json(key, chunk)
                    collected_chunks.append(chunk)
                    collected_keys.append(key)

                    # Record incremental convergence points during local runs
                    if len(all_assignments) == 1 or len(collected_chunks) == len(all_assignments) or request.adaptive_stopping:
                        interim = _call_analyzer(
                            AnalyzeRequest(
                                job_id=job_id,
                                chunks=collected_chunks,
                                edges=edges.tolist(),
                                confidence_levels=confidence_levels,
                                seed=request.seed,
                                portfolio_value=portfolio.value,
                                model=request.model,
                                student_df=request.student_df,
                            ),
                            storage=storage,
                        )
                        ci_95 = tuple(interim["confidence_intervals"]["95"])
                        stop, width_pct = should_stop(
                            [],
                            request.target_ci_pct,
                            portfolio.value,
                            ci_bounds=(ci_95[0], ci_95[1]),
                        )
                        convergence.append(
                            {
                                "wave": len(convergence) + 1,
                                "paths": sum(item["count"] for item in collected_chunks),
                                "var_95": round(float(interim["var_95"]), 2),
                                "ci_low": round(float(ci_95[0]), 2),
                                "ci_high": round(float(ci_95[1]), 2),
                                "ci_width_pct": round(width_pct, 4),
                            }
                        )
                        logger.info(
                            "wave_done",
                            extra={
                                "fields": {
                                    "event": "wave_done",
                                    "job_id": job_id,
                                    "wave": len(convergence),
                                    "paths": convergence[-1]["paths"],
                                    "ci_width_pct": convergence[-1]["ci_width_pct"],
                                    "status": "completed" if stop else "running",
                                }
                            },
                        )
                        if request.adaptive_stopping and stop and len(collected_chunks) >= 2:
                            stopped_early = True
                            break
                if stopped_early:
                    break
                wave_idx += 1
                continue

            # Distributed wave analysis & adaptive stopping check
            interim = _call_analyzer(
                AnalyzeRequest(
                    job_id=job_id,
                    chunk_keys=collected_keys,
                    chunks=[] if os.getenv("ANALYZER_URL", "").strip() else collected_chunks,
                    edges=edges.tolist(),
                    confidence_levels=confidence_levels,
                    seed=request.seed,
                    portfolio_value=portfolio.value,
                    model=request.model,
                    student_df=request.student_df,
                ),
                storage=storage,
            )
            ci_95 = tuple(interim["confidence_intervals"]["95"])
            stop, width_pct = should_stop(
                [],
                request.target_ci_pct,
                portfolio.value,
                ci_bounds=(ci_95[0], ci_95[1]),
            )
            convergence.append(
                {
                    "wave": wave_idx + 1,
                    "paths": sum(item["count"] for item in collected_chunks),
                    "var_95": round(float(interim["var_95"]), 2),
                    "ci_low": round(float(ci_95[0]), 2),
                    "ci_high": round(float(ci_95[1]), 2),
                    "ci_width_pct": round(width_pct, 4),
                }
            )
            logger.info(
                "wave_done",
                extra={
                    "fields": {
                        "event": "wave_done",
                        "job_id": job_id,
                        "wave": wave_idx + 1,
                        "paths": convergence[-1]["paths"],
                        "ci_width_pct": convergence[-1]["ci_width_pct"],
                        "status": "completed" if stop else "running",
                    }
                },
            )
            if request.adaptive_stopping and stop and wave_end < len(all_assignments):
                stopped_early = True
                break
            wave_idx += 1

        report = _call_analyzer(
            AnalyzeRequest(
                job_id=job_id,
                chunk_keys=collected_keys,
                chunks=[] if os.getenv("ANALYZER_URL", "").strip() else collected_chunks,
                edges=edges.tolist(),
                confidence_levels=confidence_levels,
                seed=request.seed,
                tickers=list(portfolio.tickers or ()),
                portfolio_values=portfolio.values.tolist(),
                portfolio_value=portfolio.value,
                model=request.model,
                student_df=request.student_df,
                save_report=False,
            ),
            storage=storage,
        )
    except Exception as exc:
        logger.error(
            "job_failed",
            extra={"fields": {"event": "job_failed", "job_id": job_id, "error": str(exc), "status": "failed"}},
        )
        raise HTTPException(status_code=500, detail=f"simulation failed: {exc}") from exc

    duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
    simulated_paths = sum(item["count"] for item in collected_chunks)
    report.update(
        {
            "job_id": job_id,
            "paths": simulated_paths,
            "requested_paths": request.paths,
            "horizon_days": portfolio.horizon_days,
            "portfolio_value": portfolio.value,
            "tickers": list(portfolio.tickers or ()),
            "market_source": market_meta["market_source"],
            "observations": market_meta["observations"],
            "seed": request.seed,
            "model": request.model,
            "student_df": request.student_df if request.model == "student_t" else None,
            "mode": sizing["mode"],
            "execution_backend": "kubernetes" if effective_distributed else "local",
            "chunks": len(collected_chunks),
            "planned_chunks": len(all_assignments),
            "workers": workers_launched if effective_distributed else sizing["workers"],
            "adaptive_stopping": request.adaptive_stopping,
            "stopped_early": stopped_early,
            "convergence": convergence,
            "duration_ms": duration_ms,
            "build_sha": os.getenv("GIT_SHA", "dev"),
            "image_tag": os.getenv("IMAGE_TAG", "local"),
            "status": "completed",
        }
    )
    storage.put_json(f"jobs/{job_id}/report.json", report)

    logger.info(
        "job_completed",
        extra={
            "fields": {
                "event": "job_completed",
                "job_id": job_id,
                "mode": sizing["mode"],
                "execution_backend": report["execution_backend"],
                "model": request.model,
                "paths": simulated_paths,
                "requested_paths": request.paths,
                "chunks": len(collected_chunks),
                "workers": report["workers"],
                "duration_ms": duration_ms,
                "var_95": round(float(report["var_95"]), 2),
                "var_99": round(float(report["var_99"]), 2),
                "status": "completed",
            }
        },
    )
    return {"job_id": job_id, "status": "completed", "report_url": f"/jobs/{job_id}"}


@app.get("/jobs/{job_id}")
async def get_job(job_id: str) -> dict:
    return _load_report(job_id)


@app.get("/jobs/{job_id}/export.csv")
async def export_job_csv(job_id: str) -> Response:
    report = _load_report(job_id)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["metric", "value"])
    for key in ("job_id", "status", "mode", "execution_backend", "model", "paths", "horizon_days", "portfolio_value", "var_95", "es_95", "var_99", "es_99", "mean_loss", "std_loss", "duration_ms"):
        writer.writerow([key, report.get(key, "")])
    writer.writerow([])
    writer.writerow(["bin_start", "bin_end", "count"])
    edges = report["edges"]
    histogram = report["histogram"]
    for idx, count in enumerate(histogram):
        writer.writerow([edges[idx], edges[idx + 1], count])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="riskforge-{job_id[:8]}.csv"'},
    )


@app.get("/jobs/{job_id}/plots/histogram.png")
async def histogram_plot(job_id: str) -> Response:
    report = _load_report(job_id)
    return Response(content=render_histogram_png(report), media_type="image/png")


@app.get("/jobs/{job_id}/plots/convergence.png")
async def convergence_plot(job_id: str) -> Response:
    report = _load_report(job_id)
    return Response(content=render_convergence_png(report), media_type="image/png")
