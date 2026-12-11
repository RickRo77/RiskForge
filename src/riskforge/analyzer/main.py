"""FastAPI Analyzer microservice: merges partial distributions and computes VaR, ES, and bootstrap CI."""

from __future__ import annotations

import os
import time

import numpy as np
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from riskforge.analysis import analyze
from riskforge.logging_setup import configure_logging
from riskforge.merge import merge_chunks
from riskforge.storage import StorageBackend, get_storage_from_env

app = FastAPI(title="RiskForge Analyzer")
logger = configure_logging("analyzer")


class AnalyzeRequest(BaseModel):
    job_id: str
    chunk_keys: list[str] = Field(default_factory=list)
    chunks: list[dict] = Field(default_factory=list)
    edges: list[float]
    confidence_levels: list[float] = Field(default_factory=lambda: [0.95, 0.99])
    seed: int = 42
    tickers: list[str] = Field(default_factory=list)
    portfolio_values: list[float] = Field(default_factory=list)
    portfolio_value: float | None = None
    model: str = "gbm"
    student_df: int = 5
    save_report: bool = False


def run_analysis(request: AnalyzeRequest, storage: StorageBackend | None = None) -> dict:
    started = time.perf_counter()
    active_storage = storage or get_storage_from_env()

    loaded_chunks = list(request.chunks)
    if not loaded_chunks and request.chunk_keys:
        for key in request.chunk_keys:
            loaded_chunks.append(active_storage.get_json(key))
    if not loaded_chunks:
        raise ValueError("No chunks or chunk_keys provided to analyzer")

    merged = merge_chunks(loaded_chunks)
    edges = np.asarray(request.edges, dtype=float)
    report = analyze(
        merged,
        edges,
        confidence_levels=request.confidence_levels,
        seed=request.seed,
        tickers=request.tickers or None,
        portfolio_values=request.portfolio_values or None,
        model=request.model,
        student_df=request.student_df,
        portfolio_value=request.portfolio_value,
    )
    duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
    report["analyzer_duration_ms"] = duration_ms
    if request.save_report:
        active_storage.put_json(f"jobs/{request.job_id}/report.json", report)

    logger.info(
        "analyzer_done",
        extra={
            "fields": {
                "event": "analyzer_done",
                "job_id": request.job_id,
                "chunks": len(loaded_chunks),
                "paths": merged["count"],
                "var_95": round(float(report["var_95"]), 2),
                "var_99": round(float(report["var_99"]), 2),
                "es_95": round(float(report["es_95"]), 2),
                "duration_ms": duration_ms,
                "status": "completed",
            }
        },
    )
    return report


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict:
    return {"status": "ready"}


@app.post("/analyze")
async def analyze_endpoint(request: AnalyzeRequest) -> dict:
    try:
        return run_analysis(request)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "riskforge.analyzer.main:app",
        host="0.0.0.0",
        port=int(os.getenv("ANALYZER_PORT", "8001")),
    )
