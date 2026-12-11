# RiskForge project guide

## What the system does

RiskForge estimates portfolio Value-at-Risk (VaR) and Expected Shortfall (ES / CVaR) via Monte Carlo simulation.

- **Portfolio & Historical Calibration:** Users can enter positions in the web UI or upload a portfolio CSV (`ticker,amount` or `ticker,weight`) alongside a historical prices CSV (`date,TICKER...`). From price history, RiskForge computes daily log-returns, annualized drift and volatility vectors, and a positive-definite correlation matrix with Cholesky decomposition.
- **Models:** Users can choose **GBM** (normal log-returns) or **Student-t** (multivariate fat-tailed shocks with configurable degrees of freedom `df`), with the report explicitly stating GBM's tail-risk limitation.
- **Deterministic Parallel Chunks:** Master random seeds use `numpy.random.SeedSequence(seed).spawn(...)` per fixed-size chunk (`chunk_paths`), ensuring identical results whether executed locally or across N Kubernetes worker pods.
- **Accurate Distribution Merging:** Workers write integer histograms plus per-bin loss sums (`bin_loss_sums`), underflow/overflow sums, and per-asset loss contributions to MinIO (`jobs/<job_id>/chunks/chunk_<k>.json`). The **Analyzer** merges distributions first and computes VaR, ES, and multinomial bootstrap confidence intervals afterward—never averaging worker VaRs.

## End-to-end architecture

1. **Coordinator (`riskforge-coordinator`):** Validates inputs, calibrates covariance/Cholesky, stores `jobs/<job_id>/spec.json` in MinIO, sizes local vs. distributed mode (`choose_mode`), and orchestrates waves.
2. **Workers (`riskforge-worker`):** Launched dynamically as Kubernetes `Indexed` Jobs (`batch/v1`, `completionMode: Indexed`, `backoffLimit: 2`, `ttlSecondsAfterFinished: 300`). Each pod reads `JOB_COMPLETION_INDEX`, simulates its assigned contiguous slice of chunks, and uploads artifacts to MinIO.
3. **Analyzer (`riskforge-analyzer`):** Dedicated FastAPI service that reads chunk artifacts from MinIO, merges histograms, computes VaR/ES/bootstrap CIs, and serves report data.
4. **Adaptive Wave Stopping:** When enabled, the coordinator checks the bootstrap CI width after each wave and stops early once precision meets `target_ci_pct`.
5. **Observability & Admin Analytics:** All 3 services emit one-line JSON logs (`http_request`, `job_submitted`, `wave_done`, `worker_done`, `analyzer_done`, `job_completed`, `job_failed`) shipped by Filebeat -> Logstash -> Elasticsearch -> Kibana (**RiskForge Operations** dashboard in `infra/elk/kibana/dashboard.ndjson`).

## Why each tool is here

- **Python 3.12+ / FastAPI / pandas / NumPy / SciPy / Matplotlib:** API, historical calibration, vectorized simulation, and PNG histogram/convergence plots.
- **Docker + Compose (`coordinator`, `worker`, `analyzer`, `minio`):** Reproducible non-root containers (`USER 10001:10001`) with a slim `requirements-worker.txt` for lightweight worker pods.
- **Jenkins:** Multi-stage CI/CD (`Preflight & Secrets Check` -> `Vault Secrets` -> `Ruff Lint` -> `Pytest` -> `3-image Build` -> `Docker Hub Push / kind load` -> `Ansible Deploy` -> `End-to-End Job Smoke Test`).
- **HashiCorp Vault:** Stores Docker Hub and MinIO credentials via KV v2 + AppRole; never committed to Git or baked into images.
- **Ansible + Helm + kind:** Declarative cluster bootstrap (`kind_cluster`, `metrics_server`, `minio`, `elk`) and zero-downtime deployment (`vault_secrets`, `app_deploy`, `maxUnavailable: 0`, RBAC, HPA).
- **Locust:** Load tests `POST /jobs` to demonstrate coordinator CPU HPA scaling (2 to 5 replicas).

## Recreate the project (macOS or Linux)

```bash
git clone <public-repository-url>
cd RiskForge
cp config/project.example.yaml config/project.yaml
./scripts/install_prereqs.sh
make doctor
make test
make lint
```

For local multi-container execution without Kubernetes (Coordinator + Analyzer + MinIO):

```bash
make up-local
```
