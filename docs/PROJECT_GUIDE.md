# RiskForge interview and project guide

This guide is a detailed preparation reference for the current `feature/portfolio-risk-workbench` branch. It covers the product, simulation math, request lifecycle, service and infrastructure architecture, Docker images, Kubernetes resources, DevOps tooling, important files, operating commands, design tradeoffs, and honest implementation limits.

For a timed, command-by-command presentation, use [DEMO_SCRIPT.md](DEMO_SCRIPT.md). For the deeper end-to-end explanation, see [how.md](how.md); for a file inventory, see [file_explain.md](file_explain.md).

## 1. Project in one minute

RiskForge is a portfolio market-risk application. A user supplies holdings, a simulation horizon, a number of Monte Carlo paths, a return model, and a seed. The application estimates the distribution of portfolio losses and reports Value-at-Risk (VaR), Expected Shortfall (ES/CVaR), confidence intervals, plots, and asset contributions.

The application can process a small request in the Coordinator or split a large request into deterministic chunks and launch Kubernetes Indexed Job workers. The Coordinator, workers, and Analyzer share job specifications, chunk summaries, and reports through MinIO object storage. Python services emit structured JSON logs that are collected into Elasticsearch and shown in Kibana.

The architectural path is:

```text
Browser / API client
        |
        v
Coordinator (FastAPI) -----> MinIO: job spec, chunk JSON, report JSON
        |                                  ^             ^
        | creates Indexed Job              |             |
        v                                  |             |
Kubernetes worker pods -------------------+-------------+
        |
        +---- chunk summaries --> Analyzer (FastAPI) --> merged risk report

Container stdout -> Filebeat -> Logstash -> Elasticsearch -> Kibana
```

## 2. Services and responsibilities

### Coordinator

Package: `src/riskforge/coordinator/`<br>
Container: Coordinator image, HTTP port 8000<br>
Main module: `riskforge.coordinator.api:app`

The FastAPI Coordinator serves the HTML interface and API. It validates requests, builds/calibrates the portfolio, decides local versus Kubernetes execution, creates and tracks Indexed Jobs, checks MinIO artifacts, invokes the Analyzer, stores final reports, and logs lifecycle events. In the cluster it uses a Kubernetes ServiceAccount with a namespace-scoped Role to manage Jobs and inspect pods.

The Coordinator handles the following main routes:

| Route | Purpose |
| --- | --- |
| `GET /` | Serves the browser workbench. |
| `GET /health`, `GET /ready` | Kubernetes probes and operational checks. |
| `GET /version` | Returns Git SHA, build number, and image tag. |
| `GET /sample-data` | Returns sample holdings and CSV data. |
| `POST /jobs` | Validates and runs a simulation, then returns job ID and report URL. The current request is synchronous: it returns after completion. |
| `GET /jobs/{job_id}` | Reads the final JSON report from storage. |
| `GET /jobs/{job_id}/export.csv` | Downloads summary metrics and histogram bins as CSV. |
| `GET /jobs/{job_id}/plots/histogram.png` | Generates the loss histogram image. |
| `GET /jobs/{job_id}/plots/convergence.png` | Generates the convergence image. |

### Worker

Package: `src/riskforge/worker/`<br>
Container: Worker image; no HTTP listener<br>
Entry point: `python -m riskforge.worker.main`

Each Kubernetes worker pod reads its `JOB_COMPLETION_INDEX`, wave bounds, and job ID from environment variables. It reads the common job specification from MinIO, calculates its assigned chunks, runs the simulation, and uploads each chunk JSON object. Pods do not coordinate with one another directly.

### Analyzer

Package: `src/riskforge/analyzer/`<br>
Container: Analyzer image, HTTP port 8001<br>
Main module: `riskforge.analyzer.main:app`

The Analyzer loads chunk artifacts from MinIO (or accepts chunk data in an API request), merges the distribution summaries, calculates VaR/ES and bootstrap confidence intervals, and returns the report. The Coordinator uses `ANALYZER_URL` to call the Analyzer Service. If that call fails, it logs the failure and runs analysis locally as a fallback.

### MinIO

MinIO is an S3-compatible object store shared by all pods. The main object paths are:

```text
jobs/<job_id>/spec.json
jobs/<job_id>/chunks/chunk_<index>.json
jobs/<job_id>/report.json
```

The Coordinator writes the spec before submitting workers. Workers read it and write chunk files. The Coordinator/Analyzer read those chunk files, and the completed report is written back to MinIO. Local filesystem storage (`.riskforge-data/`) is a fallback for local tests/runs when `MINIO_ENDPOINT` is not configured.

## 3. Request lifecycle, step by step

1. The browser loads the Coordinator's HTML page and submits `POST /jobs`, or a client calls the API directly.
2. Pydantic validates basic field bounds. The Coordinator validates confidence levels and creates the portfolio from rows, a holdings CSV, or defaults.
3. `market_data.py` checks portfolio entries and, if historical prices are supplied, parses positive prices, sorts by date, computes log returns, annualizes drift/volatility, and estimates the return correlation matrix. It repairs near-singular correlation matrices before Cholesky decomposition.
4. The Coordinator calculates the portfolio value and a fixed histogram edge array, then stores all run inputs in `jobs/<job_id>/spec.json`.
5. `sizing.py` calculates chunk and worker counts. Defaults in the Helm values are `LOCAL_THRESHOLD_PATHS=200000`, `CHUNK_PATHS=100000`, `CHUNKS_PER_WORKER=5`, and `MAX_WORKERS=6`.
6. If request paths are below the local threshold, the Coordinator simulates chunks itself. If the paths meet/exceed the threshold and `EXECUTION_BACKEND=kubernetes`, it builds a `batch/v1` Indexed Job and submits it with the Kubernetes Python client.
7. Kubernetes injects a unique completion index into each pod. `chunks_for_worker` partitions the wave's chunk list among the pod indices. The Job has `restartPolicy: Never`, `backoffLimit: 2`, and `ttlSecondsAfterFinished: 300`.
8. Workers load the spec from MinIO, simulate their chunk assignments, and upload chunk summaries. The Coordinator polls Job status until the required indexed completions finish, then checks the expected artifacts. Missing chunks can be simulated and stored by the Coordinator as recovery.
9. The Coordinator submits stored chunk keys and report parameters to the Analyzer. The Analyzer merges the summaries and returns risk results.
10. The Coordinator adds run metadata, stores `report.json`, emits `job_completed`, and returns the job ID/report URL. The browser renders the results; API clients can retrieve JSON, CSV, and plots.

There is no shared filesystem assumption between pods. MinIO is the shared state/artifact boundary; Kubernetes is the execution scheduler.

## 4. Portfolio data and risk models

### Inputs and calibration

Holdings can use `ticker,amount` or `ticker,weight`. Weights are normalized against `total_value`; duplicate tickers are combined. Historical prices use a `date,TICKER,...` CSV. The input needs at least five complete, positive price observations. The project uses 252 trading days when annualizing daily log returns.

If users do not provide price history, known default tickers use bundled calibration values. Other tickers use deterministic synthetic calibration. Those fallbacks make demonstrations self-contained; they are not a substitute for validated live market data.

### GBM

Geometric Brownian Motion evolves each asset using drift, volatility, and correlated random shocks. In simplified discrete form, the simulated log-return is:

```text
(mu - 0.5 * sigma^2) * dt + sigma * sqrt(dt) * correlated_shock
```

The `-0.5 * sigma^2` term is the Ito correction for the log-return form. The correlation matrix is factored with Cholesky decomposition so assets move together according to their calibrated correlations. GBM's normal shocks have relatively thin tails; the UI/report calls out that limitation.

### Multivariate Student-t

The Student-t model starts with correlated normal shocks and scales each path by a chi-square random variable, with `student_df` controlling tail heaviness. The scale factor is normalized so the shocks have finite unit variance for the supported degrees of freedom. Smaller degrees of freedom produce heavier tails. The request enforces `student_df >= 3`.

### From path to portfolio loss

For each scenario, the simulator calculates each asset's P&L from its holding value and simulated return, sums the asset P&Ls, and defines loss as the negative portfolio P&L. It records a histogram and sufficient summaries instead of transferring every path between pods.

### VaR, ES, and confidence intervals

- **VaR at confidence `q`** is the `q` quantile of simulated portfolio loss. The analyzer finds the quantile in the merged histogram and interpolates within the selected bin.
- **ES** is the average loss in the tail at/beyond the VaR boundary. Per-bin loss sums and overflow sums give a better estimate than using bin midpoints alone. Since the result is based on histogram bins, the tail boundary is still histogram-approximated.
- **Bootstrap CI** resamples the merged underflow/bin/overflow counts with a multinomial bootstrap and recalculates VaR for each resample. It estimates uncertainty due to finite simulation paths; it does not capture model or input-calibration uncertainty.
- **Asset contributions** use each chunk's per-asset loss totals to report average losses by ticker. These are descriptive contributions, not a full Euler risk allocation method.

Workers never calculate standalone VaRs that are averaged. Counts and sums are merged first; the aggregate distribution is analyzed once.

### Determinism and chunking

The Coordinator divides path indices into fixed contiguous chunks. Each chunk's pseudo-random generator receives the child stream corresponding to its chunk index from NumPy `SeedSequence(master_seed).spawn(...)`. The same inputs, master seed, and chunk index therefore recreate the same chunk stream independently of which pod runs it. Increasing worker count changes assignment, not chunk identity.

### Adaptive execution

When `adaptive_stopping` is enabled, the Coordinator analyzes completed waves and compares the 95% VaR confidence interval width to portfolio value and `target_ci_pct`. It can stop after a wave once the precision target is met. Without adaptive stopping, the chunks run as one wave. Adaptive stopping saves compute when additional samples are unlikely to materially improve the chosen precision target, but results may use fewer than the requested maximum paths.

## 5. Application and configuration defaults

The key defaults in `charts/riskforge/values.yaml` are:

| Setting | Default | Meaning |
| --- | --- | --- |
| Coordinator replicas | 2 | Starting API pod count. |
| Analyzer replicas | 1 | Analyzer service pod count. |
| Local path threshold | 200,000 | Lower path counts use local Coordinator execution. |
| Paths per chunk | 100,000 | Simulation chunk size. |
| Chunks per worker | 5 | Used in worker sizing. |
| Maximum workers | 6 | Upper bound for Coordinator sizing. |
| HPA replicas | 2–5 | Coordinator scale range. |
| HPA CPU target | 50% | Average CPU utilization target relative to requested CPU. |
| Worker limit | 1 CPU / 300 MiB | Per-worker container limits; worker requests are 250m CPU / 128 MiB. |
| Coordinator/Analyzer limit | 500m CPU / 512 MiB | Per-service container limits. |
| Ingress | Disabled | Optional rule; an ingress controller is not installed by this chart. |

These are course/demo defaults. Local capacity, the number of chunks, and the current machine affect observed duration and scaling.

## 6. Technology stack and how it is used

| Technology | Where it appears | Role in RiskForge |
| --- | --- | --- |
| Python 3.12 | App containers and development runtime | Implements API, simulation, orchestration, and analysis. |
| FastAPI + Uvicorn | Coordinator and Analyzer | HTTP APIs, HTML delivery, request validation, probes, and internal analysis calls. |
| NumPy | Simulation and statistics | Vectorized shocks, Cholesky multiplication, SeedSequence streams, histogram summaries, quantiles, and resampling. |
| SciPy | Statistical dependency | Scientific numerical/statistical support. |
| pandas | Market-data parsing | Reads CSVs and calculates historical returns/correlation. |
| Matplotlib | Plot/report generation | Histogram, convergence, and benchmark PNG images. |
| Pydantic | FastAPI request models | Type checking and bounds for paths, horizon, confidence, and portfolio fields. |
| Docker | App/platform containers and kind nodes | Packages services; kind itself runs Kubernetes nodes as containers. |
| Docker Compose | `infra/platform` and optional `docker` stack | Runs Jenkins/Vault or the simpler local Coordinator/Analyzer/MinIO stack. Compose alone does not run Indexed Jobs. |
| Kubernetes | kind cluster | Runs long-lived app services and finite worker Jobs; manages Services, probes, resources, storage claims, RBAC, and restarts. |
| kind | Local cluster | Creates Kubernetes control-plane/worker nodes using Docker. Host port mappings expose NodePorts locally. |
| Helm | `charts/riskforge` | Templates and upgrades the RiskForge application release. |
| Ansible | `infra/ansible` | Bootstraps kind platform components and performs repeatable Vault/Helm deployment tasks. |
| MinIO | In-cluster S3-compatible service | Shares job specs, worker chunks, and reports between pods. |
| HashiCorp Vault | Compose development service | Stores Docker Hub/MinIO secrets with KV v2 and supplies Jenkins/Ansible access via AppRole. |
| Jenkins | Platform Compose service | Runs lint, tests, image builds/publish/load, deployment, and smoke stages from `Jenkinsfile`. |
| Metrics Server + HPA | Cluster add-on + Helm object | Provides CPU metrics and scales Coordinator replicas. It does not scale worker Job parallelism. |
| Filebeat | ELK DaemonSet | Reads RiskForge container stdout and enriches logs with Kubernetes metadata. |
| Logstash | ELK Deployment | Parses structured application messages and sends them to Elasticsearch. |
| Elasticsearch | ELK StatefulSet | Stores daily `riskforge-logs-YYYY.MM.dd` indexes on a PVC. |
| Kibana | ELK Deployment | Displays the RiskForge Operations dashboard and saved searches. |
| Locust | `loadtest/locustfile.py` | Sends repeated 50,000-path local jobs to exercise Coordinator CPU/HPA. |
| pytest + Ruff | tests and pipeline | Regression checks and lint/style verification. |

## 7. Docker images and container names

`make setup` builds three application images and the Jenkins image. The app image naming convention is:

```text
<DOCKERHUB_USERNAME>/<DOCKERHUB_REPO_PREFIX>-coordinator:<IMAGE_TAG>
<DOCKERHUB_USERNAME>/<DOCKERHUB_REPO_PREFIX>-worker:<IMAGE_TAG>
<DOCKERHUB_USERNAME>/<DOCKERHUB_REPO_PREFIX>-analyzer:<IMAGE_TAG>
```

For local development without Docker Hub, the username/prefix fallback is `riskforge/riskforge`, so the default local tags are:

```text
riskforge/riskforge-coordinator:local
riskforge/riskforge-worker:local
riskforge/riskforge-analyzer:local
riskforge/jenkins:local
```

The exact username and tag depend on `config/project.yaml`, `.env`, and `IMAGE_TAG`. In a Jenkins build, app tags use the first seven Git SHA characters plus the Jenkins build number. `REGISTRY=kind-load` loads images directly to kind; Docker Hub mode pushes/pulls them.

Image definitions and supporting images:

| Image | Built/pulled from | Purpose |
| --- | --- | --- |
| Coordinator | `docker/coordinator.Dockerfile`, base `python:3.12.3-slim` | FastAPI app on 8000; installs full `requirements.txt`; runs as UID 10001. |
| Worker | `docker/worker.Dockerfile`, base `python:3.12.3-slim` | Chunk simulation; installs smaller `requirements-worker.txt`; runs as UID 10001. |
| Analyzer | `docker/analyzer.Dockerfile`, base `python:3.12.3-slim` | FastAPI analysis service on 8001; runs as UID 10001. |
| Jenkins | `infra/platform/Dockerfile.jenkins`, base `jenkins/jenkins:lts` | Jenkins plus Docker CLI/daemon access, kubectl, Helm, kind, Vault CLI, uv, Ansible, and collections. Tagged `riskforge/jenkins:local`. |
| Vault | `hashicorp/vault:1.18` in platform Compose | Local dev-mode Vault. |
| MinIO | `minio/minio:RELEASE.2024-12-18T13-15-44Z` in Compose/Ansible defaults | S3-compatible object store. |
| Elasticsearch, Logstash, Kibana, Filebeat | `docker.elastic.co/{elasticsearch,logstash,kibana,beats/filebeat}:8.16.1` | Log collection, indexing, and dashboard. |

`.dockerignore` excludes local credentials, config, Git, caches, and runtime files from application build contexts. App containers are non-root. Jenkins mounts the host Docker socket, which provides powerful access to the Docker daemon and should be treated as a local development convenience.

## 8. Kubernetes objects and network map

The local cluster is normally named `riskforge`: one control-plane node and two worker nodes. `infra/ansible/roles/kind_cluster/templates/kind-config.yaml.j2` maps host ports to NodePorts.

| Host URL/port | Kubernetes service | Purpose |
| --- | --- | --- |
| `http://localhost:30080` | `riskforge/riskforge-coordinator` NodePort 30080 -> 8000 | Browser and public API. |
| Internal DNS `riskforge-analyzer.riskforge.svc.cluster.local:8001` | Analyzer ClusterIP | Coordinator-to-Analyzer traffic. |
| Internal DNS `minio.riskforge.svc.cluster.local:9000` | MinIO ClusterIP | Object API for app and worker pods. |
| `http://localhost:30901` | MinIO console NodePort | Storage UI. |
| `http://localhost:30601` | Kibana NodePort | Log dashboard. |
| `http://localhost:8080` | Jenkins host port | Pipeline UI. |
| `http://localhost:8200` | Vault host port | Development Vault API/UI. |

Important object behavior:

- Deployments keep Coordinator and Analyzer replicas available. Readiness probes determine when a pod can receive Service traffic; liveness probes restart unhealthy containers.
- Services provide stable DNS/routing even as Deployment pods are replaced.
- Coordinator ServiceAccount + RoleBinding grants namespace-scoped Job and pod access. It does not grant cluster-admin.
- Indexed Jobs create finite worker pods. `completions`/`parallelism` are set per wave; Kubernetes injects `JOB_COMPLETION_INDEX`.
- MinIO has one Deployment and a PVC for `/data`. Elasticsearch uses a single-node StatefulSet and PVC.
- Metrics Server supplies resource metrics; the `autoscaling/v2` HPA targets the Coordinator Deployment's CPU utilization.
- Helm uses a RollingUpdate with `maxUnavailable: 0` and `maxSurge: 1` for app Deployments. This keeps old ready pods serving while replacements become ready, subject to cluster capacity.
- Optional Ingress is disabled by default. No ingress controller is created by this chart.

## 9. DevOps and delivery flow

### Developer local workflow

```bash
cp config/project.example.yaml config/project.yaml   # first run only; keep private
./scripts/install_prereqs.sh                         # first run only
make doctor
make setup REGISTRY=kind-load                        # build/check once or after changes
make start REGISTRY=kind-load                        # start or resume platform/app
```

`make setup` creates/updates the Python environment, installs dependencies and Ansible collections, checks secret hygiene, runs tests/lint unless skipped, builds app and Jenkins images, and optionally pushes app images. It does not launch services.

`make start` brings up Vault, creates/resumes kind, exports kubeconfig for Jenkins, bootstraps MinIO/ELK/Metrics Server via Ansible, seeds Vault, loads/pulls app images, deploys with Helm via Ansible, checks rollout/health/version, and imports the dashboard. On a resumed cluster it skips the first-time distributed smoke workload unless `RUN_SMOKE=1`.

`make stop` stops host processes, removes Compose service containers, and stops kind node containers while retaining images, named volumes, and stopped kind state. `kind delete cluster --name riskforge` removes the cluster and its cluster-local state; use only when intentionally rebuilding from scratch.

Useful Make targets:

| Target | What it does |
| --- | --- |
| `make doctor` | Checks required host tools, config, Docker resources, and Elasticsearch `vm.max_map_count`. |
| `make test` / `make lint` | Runs pytest / Ruff. |
| `make up-local` | Starts optional Compose MinIO/Analyzer/Coordinator with local execution; it does not start Kubernetes worker Jobs. |
| `make platform-up` / `make platform-down` | Starts/stops Jenkins and Vault Compose services. |
| `make bootstrap` | Runs Ansible `site.yml` to bootstrap kind add-ons, MinIO, and ELK. |
| `make deploy` | Runs Ansible `deploy.yml` to sync MinIO secret and Helm-deploy the app. |
| `make vault-seed` | Writes local Docker Hub and MinIO values to Vault KV v2 and creates an AppRole. |
| `make kibana-import` | Imports/overwrites the dashboard saved objects. |
| `make loadtest` | Starts Locust's web UI against Coordinator host `localhost:30080`. |
| `make benchmark` | Runs a local single-process vs process-pool benchmark and writes CSV/PNG under `benchmark-results/`. |
| `make status` | Lists pods in all Kubernetes namespaces. |

### Jenkins pipeline

`Jenkinsfile` stages: checkout/tag, secret/tool preflight, Vault AppRole secret fetch, Ruff, pytest/JUnit report, three app-image builds, Docker Hub push or kind load, Ansible/Helm deployment, and end-to-end smoke test (health/version plus a small Student-t job). Concurrent builds are disabled to avoid deployment races.

The repository contains `infra/platform/plugins.txt`, but the Jenkins Dockerfile does not install it as a plugin bundle, and there is no checked-in JCasC configuration/seed job that automatically creates the pipeline. A Jenkins job must be configured separately. Be transparent about this in an interview; having a declarative pipeline script does not itself create the Jenkins job.

### Vault and secrets

`scripts/seed_vault.sh` writes Docker Hub and MinIO values to Vault KV v2 paths under `secret/riskforge/`, creates a read-only policy, enables AppRole, and prints Role ID/Secret ID for secure storage as Jenkins credentials. Jenkins obtains a short-lived token and uses it to read credentials. The Ansible `vault_secrets` role applies MinIO credentials as a Kubernetes Secret; Deployments and worker Jobs read those Secret keys through `secretKeyRef`.

Never commit `config/project.yaml`, `.env`, Jenkins kubeconfig, Vault Role/Secret IDs, tokens, or passwords. `.gitignore`, `.dockerignore`, and `scripts/check_secrets.sh` help keep them out of Git and image build context.

## 10. Observability: from Python log to dashboard

`logging_setup.py` emits JSON records to stdout. Common fields include UTC timestamp, severity, service, event name, pod, and build SHA. Event names include `http_request`, `job_submitted`, `wave_done`, `worker_done`, `analyzer_done`, `job_completed`, and `job_failed`.

Pipeline:

1. Filebeat DaemonSet tails `/var/log/containers/*_riskforge_*.log` and adds Kubernetes metadata.
2. The JSON decoder places application fields under `riskforge.*`; this avoids overwriting ECS's root `event` object. Logstash decodes into the same namespace and places the app timestamp in root `@timestamp`.
3. Logstash writes daily `riskforge-logs-YYYY.MM.dd` indices in Elasticsearch.
4. Kibana's `RiskForge Logs` data view matches `riskforge-logs-*`. The imported Operations dashboard searches fields such as `riskforge.event` and defaults to the prior 24 hours.

Useful checks:

```bash
kubectl -n elk get pods
kubectl -n elk logs daemonset/filebeat --all-pods=true --tail=30
kubectl -n elk logs deployment/logstash --tail=50
kubectl -n elk exec statefulset/elasticsearch -- \
  curl --fail --silent 'http://localhost:9200/_cat/indices/riskforge-logs-*?v'
```

If the dashboard is empty, confirm the time window, then query Elasticsearch for `riskforge.event.keyword`. Fresh application events are visible in `riskforge.*`. Existing index mappings from earlier root-level event fields may still contain `event.original`; new dashboard searches avoid that namespace conflict.

## 11. Important project files

### Application

| Path | Why it matters |
| --- | --- |
| `src/riskforge/coordinator/api.py` | Request validation, API/UI endpoints, execution decision, orchestration, recovery, report storage, logging. |
| `src/riskforge/coordinator/k8s_jobs.py` | Chunk assignment, Indexed Job manifest, Kubernetes client submission, completion polling. |
| `src/riskforge/worker/main.py` | Worker entry point: reads spec/index, simulates assigned chunks, writes artifacts to MinIO. |
| `src/riskforge/analyzer/main.py` | Analyzer HTTP endpoint and chunk-to-report flow. |
| `src/riskforge/market_data.py` | Holdings/CSV parsing and market parameter calibration. |
| `src/riskforge/simulation.py` | Portfolio type, GBM/Student-t shock generation, seeded chunk simulation, histogram edges. |
| `src/riskforge/merge.py` | Adds histograms, counts, losses, and contribution sums across chunks. |
| `src/riskforge/analysis.py` | VaR, ES, bootstrap intervals, summary metrics. |
| `src/riskforge/adaptive.py` | Confidence interval width and early-stop decision. |
| `src/riskforge/storage.py` | MinIO and local filesystem storage backends. |
| `src/riskforge/plots.py` | Histogram/convergence PNG generation. |
| `src/riskforge/logging_setup.py` | Structured JSON event formatter used by all three services. |
| `src/riskforge/coordinator/templates/index.html` | User-facing portfolio workbench. |

### Containers, cluster, and platform

| Path | Why it matters |
| --- | --- |
| `docker/coordinator.Dockerfile`, `docker/worker.Dockerfile`, `docker/analyzer.Dockerfile` | Build the three non-root app images. |
| `docker/docker-compose.yml` | Optional non-Kubernetes local app stack (Coordinator, Analyzer, MinIO). |
| `charts/riskforge/values.yaml` | Central app/worker/Analyzer/HPA defaults. |
| `charts/riskforge/templates/deployment.yaml` | Coordinator Deployment and runtime environment. |
| `charts/riskforge/templates/rbac.yaml` | Coordinator Job/pod permissions. |
| `charts/riskforge/templates/hpa.yaml` | Coordinator CPU autoscaler. |
| `charts/riskforge/templates/analyzer-deployment.yaml` | Analyzer pod deployment. |
| `infra/ansible/site.yml`, `infra/ansible/deploy.yml` | Platform bootstrap and application deployment playbooks. |
| `infra/ansible/roles/*/tasks/main.yml` | Idempotent platform/deploy task flows. |
| `infra/platform/docker-compose.yml` | Jenkins/Vault Compose platform. |
| `infra/platform/Dockerfile.jenkins` | Jenkins image with deployment/build tools. |
| `infra/elk/filebeat/filebeat.yml` | Filebeat source configuration. |
| `infra/elk/logstash/pipeline.conf` | Structured event parsing and Elasticsearch indexing. |
| `infra/elk/kibana/dashboard.ndjson` | RiskForge Operations saved objects. |
| `Jenkinsfile` | CI/CD pipeline definition. |
| `Makefile` | Human-friendly wrappers for setup, operations, and validation. |

### Configuration, tests, scripts, and docs

- `config/project.example.yaml`: documented local configuration template. Copy to ignored `config/project.yaml` and fill it privately.
- `requirements.txt` and `requirements-worker.txt`: pinned service/tool and slim worker dependencies.
- `pyproject.toml`: pytest import path and Ruff settings.
- `tests/test_core.py`: simulation/analysis behavior; `tests/test_api.py`: API behavior; `tests/test_distributed.py`: chunking/Indexed Job behavior; `tests/test_security_hygiene.py`: secret-hygiene checks.
- `scripts/setup.sh`, `scripts/start.sh`, `scripts/stop.sh`: main build/start/stop lifecycle.
- `scripts/doctor.sh`, `scripts/install_prereqs.sh`, `scripts/recreate.sh`: diagnostics and development environment setup.
- `scripts/seed_vault.sh`, `scripts/render_env.py`, `scripts/check_secrets.sh`, `scripts/export_kubeconfig_for_jenkins.sh`: secret/config/kubeconfig handling.
- `scripts/import_kibana_dashboard.sh`, `scripts/benchmark.py`, `loadtest/locustfile.py`: observability import, benchmark, load test.
- `docs/MANUAL_STEPS.md`, `docs/MANUAL_STEPS_mac.md`: host setup guides; `docs/DEMO_SCRIPT.md`: timed demonstration; `docs/how.md`: detailed architecture and operations; `docs/file_explain.md`: broader file inventory; `DEVLOG.md`: branch development history.

## 12. Commands to know in the interview

```bash
# Overall cluster and app state
kubectl get nodes
kubectl get pods -A
kubectl -n riskforge get deploy,svc,hpa,jobs

# Logs
kubectl -n riskforge logs deploy/riskforge-coordinator --tail=50
kubectl -n riskforge logs deploy/riskforge-analyzer --tail=50
kubectl -n elk logs daemonset/filebeat --all-pods=true --tail=30

# API checks
curl --fail http://localhost:30080/health
curl --fail http://localhost:30080/version

# Local CI checks
make test
make lint
make check-secrets

# Storage and Elasticsearch
kubectl -n elk exec statefulset/elasticsearch -- \
  curl --fail --silent 'http://localhost:9200/_cat/indices/riskforge-logs-*?v'
```

## 13. Honest limitations and design tradeoffs

- This is a course-project/local kind environment, not a production HA system. Elasticsearch, MinIO, Vault, and Jenkins are single-node/local development arrangements; Elasticsearch security is disabled in the manifest.
- Vault runs in dev mode in Compose. Production would need proper initialization, persistent storage, TLS, access policies, and operational controls.
- Kubernetes Secrets are base64-encoded by the API; encryption at rest is not configured by this project. Vault is the source used in the deployment workflow, but the resulting local cluster Secret is still a Kubernetes Secret.
- Jenkins mounts the Docker socket and a kubeconfig, so the Jenkins service has powerful host/cluster access. It is intended for a trusted local demonstration environment.
- Jenkins pipeline code exists, but JCasC/plugin installation and automatic seed/pipeline job creation are not fully wired. Job provisioning is a setup step.
- Coordinator waits synchronously for the run and polls Kubernetes Job status; it does not use an asynchronous job queue or streaming Kubernetes watch API.
- HPA scales Coordinator API pods only. It does not autoscale worker Job parallelism or change the worker resource limit.
- Histogram-based VaR/ES and bootstrap CIs depend on bin resolution and simulation count. CIs reflect Monte Carlo sampling variability, not incorrect market data or model uncertainty.
- The benchmark is local multiprocessing. It does not measure network or Kubernetes scheduling overhead.
- Job objects are TTL-cleaned after completion; MinIO artifacts are separate and persist according to PVC/storage lifecycle.

## 14. Interview questions and concise answers

**Why split work into chunks?**<br>
Chunks give bounded, independently retryable units. They can run locally or be assigned across Kubernetes worker pods.

**Why use an Indexed Job?**<br>
Each completion receives a stable index from Kubernetes. RiskForge maps that index to a deterministic slice of the wave's chunk list without a separate message broker.

**Why use MinIO?**<br>
Pods are ephemeral and do not share a filesystem. An S3-compatible object store lets the Coordinator, workers, and Analyzer share specs/results and keeps artifacts after Jobs are cleaned up.

**Why is VaR not averaged across workers?**<br>
Quantiles are nonlinear. Averaging worker quantiles does not yield the quantile of the combined distribution. Merge counts/sums first, then calculate VaR/ES.

**What is the difference between VaR and ES?**<br>
VaR is a loss threshold at a selected confidence level. ES is the average loss in the tail beyond that threshold.

**What does a random seed guarantee?**<br>
Given the same numerical runtime, inputs, chunk indexing, and seed, chunk streams and outputs are reproducible. It does not validate model assumptions or data quality.

**Why Student-t?**<br>
It models heavier joint tails than Gaussian shocks. The degrees of freedom parameter controls tail heaviness; it remains a simplified return model.

**What does the HPA observe and scale?**<br>
Metrics Server supplies CPU metrics. The HPA adjusts Coordinator Deployment replicas from 2 to 5 at the configured target. Worker Job parallelism is a separate Coordinator decision.

**How does a failed chunk get handled?**<br>
Kubernetes retries failed indexed work within the Job backoff policy. After Job completion, the Coordinator checks artifact existence and re-simulates missing chunks deterministically.

**How do logs reach Kibana?**<br>
Python JSON on stdout → Filebeat node DaemonSet → Logstash parsing → Elasticsearch daily index → Kibana saved search/dashboard.

**What does Jenkins automate?**<br>
Checkout, preflight/secret check, Vault login, lint, tests, image builds, registry push or kind load, Ansible/Helm deploy, and a job smoke test. It does not automatically create/configure its own pipeline job in this repository.

**What would you change for production?**<br>
Add resilient managed storage and search, secured/persistent Vault, TLS/auth/network policies, a hardened CI runner instead of a host Docker socket, automated Jenkins job provisioning, asynchronous API/job state, Kubernetes watch-based monitoring, stronger worker-level observability, and tests against a real cluster/registry.
