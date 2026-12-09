"""FastAPI coordinator for local simulation jobs."""

import os
import time
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from riskforge.adaptive import should_stop
from riskforge.analysis import analyze
from riskforge.coordinator.k8s_jobs import assignments
from riskforge.logging_setup import configure_logging
from riskforge.merge import merge_chunks
from riskforge.simulation import default_portfolio, edges_for, simulate_chunk
from riskforge.sizing import choose_mode

app = FastAPI(title="RiskForge")
logger = configure_logging()
jobs: dict[str, dict] = {}

INDEX_HTML = """<!doctype html>
<html><head><meta charset='utf-8'><title>RiskForge</title>
<style>body{font:16px system-ui;max-width:760px;margin:3rem auto;padding:0 1rem}button{padding:.5rem 1rem}pre{background:#f4f4f4;padding:1rem;overflow:auto}</style>
</head><body><h1>RiskForge</h1><p>Monte Carlo Value-at-Risk service.</p>
<form id='job'><label>Simulation paths <input name='paths' type='number' min='1' value='50000'></label>
<label>Seed <input name='seed' type='number' value='42'></label> <button>Run simulation</button></form>
<pre id='result'>Submit a job to see the report.</pre>
<script>document.querySelector('#job').addEventListener('submit',async(e)=>{e.preventDefault();const f=new FormData(e.target);const r=await fetch('/jobs',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({paths:Number(f.get('paths')),seed:Number(f.get('seed'))})});const j=await r.json();if(j.report_url){document.querySelector('#result').textContent=JSON.stringify(await (await fetch(j.report_url)).json(),null,2)}else{document.querySelector('#result').textContent=JSON.stringify(j,null,2)}})</script>
</body></html>"""


class JobRequest(BaseModel):
    paths: int = Field(default=50_000, ge=1, le=10_000_000)
    seed: int = 42


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return INDEX_HTML


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict:
    return {"status": "ready"}


@app.get("/version")
async def version() -> dict:
    return {"git_sha": os.getenv("GIT_SHA", "dev"), "build_number": os.getenv("BUILD_NUMBER", "local"), "image_tag": os.getenv("IMAGE_TAG", "local")}


@app.post("/jobs")
async def submit(request: JobRequest) -> dict:
    job_id = uuid4().hex
    sizing = choose_mode(request.paths, 200_000, 100_000, 5, 6)
    logger.info("job_submitted", extra={"fields": {"event": "job_submitted", "job_id": job_id, "paths": request.paths}})
    started = time.perf_counter()
    portfolio = default_portfolio()
    edges = edges_for(portfolio.value)
    chunk_size = 100_000
    chunks = []
    convergence = []
    for assignment in assignments(request.paths, chunk_size):
        chunk = simulate_chunk(portfolio, assignment.start, assignment.count, request.seed, edges, chunk_index=assignment.index)
        chunks.append(chunk)
        chunk_report = analyze(chunk, edges)
        stop, width_pct = should_stop([chunk_report["var_95"] for _ in chunks], 1.0, portfolio.value)
        convergence.append({"paths": sum(item["count"] for item in chunks), "ci_width_pct": round(width_pct, 4)})
        logger.info("wave_done", extra={"fields": {"event": "wave_done", "job_id": job_id, "paths": convergence[-1]["paths"], "status": "completed" if stop else "running"}})
        if stop and assignment.index > 0:
            break
    report = analyze(merge_chunks(chunks), edges)
    report.update({"job_id": job_id, "paths": sum(item["count"] for item in chunks), "requested_paths": request.paths, "mode": sizing["mode"], "chunks": len(chunks), "workers": sizing["workers"], "convergence": convergence, "duration_ms": round((time.perf_counter() - started) * 1000, 2), "status": "completed"})
    jobs[job_id] = report
    logger.info("job_completed", extra={"fields": {"event": "job_completed", "job_id": job_id, "mode": sizing["mode"], "paths": request.paths, "chunks": sizing["chunks"], "workers": sizing["workers"], "status": "completed"}})
    return {"job_id": job_id, "status": "completed", "report_url": f"/jobs/{job_id}"}


@app.get("/jobs/{job_id}")
async def get_job(job_id: str) -> dict:
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="job not found")
    return jobs[job_id]

