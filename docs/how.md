# How RiskForge works

This guide follows the code and manifests in this repository. It explains the application calculation path first, then the local Kubernetes platform, delivery pipeline, observability, and practical operating commands.

## 1. What the project does

RiskForge estimates portfolio Value-at-Risk (VaR) and Expected Shortfall (ES, also called CVaR) by simulating many possible portfolio outcomes. A user submits portfolio holdings, a time horizon, simulation count, confidence levels, a random seed, and a return model. The service returns risk estimates, confidence intervals, distribution data, and a report that can be downloaded or plotted.

The application has three services:

1. **Coordinator** accepts requests, validates/calibrates the portfolio, decides local versus distributed execution, creates worker jobs, tracks completion, and exposes the web page and job API.
2. **Workers** run independent deterministic chunks of Monte Carlo paths. In Kubernetes, each worker process runs in a pod created by an Indexed Job.
3. **Analyzer** merges worker output and calculates portfolio-level statistics once all results are available.

MinIO is shared object storage. The coordinator stores the job specification there; workers store chunk artifacts there; the analyzer can read them and the final report can be saved there. This means pods do not need to share a filesystem.

## 2. A request from browser to report

1. A browser loads `GET /` from the coordinator. The page in `src/riskforge/coordinator/templates/index.html` offers portfolio inputs, price-history CSV upload, simulation settings, and result display/downloads.
2. The browser sends `POST /jobs`. The API validates request fields and confidence levels. Inputs may be passed as portfolio rows, a portfolio CSV (`ticker,amount` or `ticker,weight`), and historical prices (`date,TICKER,...`).
3. `market_data.py` combines duplicate tickers, turns weights into dollar amounts, computes portfolio weights, and, when provided, estimates annualized returns, volatilities, and correlations from historical log returns. It repairs near-singular correlation matrices to make Cholesky factorization usable. Without uploaded prices, known tickers use calibrated defaults; other tickers use deterministic synthetic calibration.
4. The coordinator sizes the calculation using `LOCAL_THRESHOLD_PATHS`, `CHUNK_PATHS`, `CHUNKS_PER_WORKER`, and `MAX_WORKERS`. Small calculations can run locally. Distributed execution is active when the selected backend is Kubernetes. The Kubernetes deployment sets that backend explicitly; local Compose sets it to `local`.
5. The coordinator derives histogram edges from portfolio value, volatility, and horizon, then writes a JSON job specification under `jobs/<job_id>/spec.json` in MinIO. The spec includes the calibrated portfolio, seed, path count, chunk size, model, and histogram edges so every worker uses identical inputs.
6. The calculation is divided into contiguous chunks. Chunk `k` receives a child seed derived from a NumPy `SeedSequence` based on the master seed and chunk index. A given chunk therefore produces the same pseudo-random stream whether it runs on the coordinator or any worker pod, and changing the worker count does not redefine the chunks.
7. For Kubernetes execution the coordinator builds a `batch/v1` Indexed Job. It sets `completions` and `parallelism` to the wave's worker count. Kubernetes injects `JOB_COMPLETION_INDEX` into each pod; RiskForge partitions the wave's chunk list deterministically across those indices. Each pod reads the spec from MinIO, simulates its chunks, and uploads `jobs/<job_id>/chunks/chunk_<k>.json`.
8. The coordinator waits for the Job to finish, checks expected artifacts, and can re-run any missing chunk itself for recovery. With adaptive stopping enabled it can submit another wave or stop when the merged VaR confidence interval width reaches the requested target.
9. The coordinator calls the Analyzer over HTTP when `ANALYZER_URL` is configured. If that call fails, it logs a fallback event and can analyze locally. The Analyzer merges counts and sums from every chunk and computes VaR, ES, bootstrap intervals, mean/standard deviation of loss, and asset-level loss contributions. It saves `jobs/<job_id>/report.json` when requested.
10. The job endpoint returns status/report information. The UI renders the results and plots; API routes also provide JSON/CSV downloads and chart images.

## 3. Quantitative calculation

### Portfolio and market calibration

Holdings become dollar values and normalized weights. A historical prices file must contain at least five complete positive price rows. The code sorts by date if a date column exists, calculates log returns `ln(P[t]/P[t-1])`, annualizes drift and volatility using 252 trading days, and estimates cross-asset correlation. The simulator models correlated assets using the correlation matrix's Cholesky factor. The matrix is symmetrized and, if needed, small eigenvalues are floored before re-normalizing the diagonal to one.

### Simulation models

- **GBM** uses correlated normally distributed shocks and geometric Brownian motion. It is a useful baseline but has thin normal tails and may understate extreme crash risk; the report includes this limitation.
- **Student-t** uses correlated multivariate Student-t shocks with configurable degrees of freedom (`student_df`, at least 3). Its heavier tails represent more extreme joint outcomes than the normal model.

The simulation computes portfolio loss at the requested horizon across `paths` scenarios. It records a fixed-edge histogram plus exact per-bin loss sums, underflow/overflow counts and sums, squared loss totals, and per-asset loss totals. Histogram counts alone would lose detail inside each bin; retaining sums improves ES calculation.

### Combining results correctly

Workers return sufficient distribution summaries, not a worker VaR to be averaged. `merge.py` adds compatible histograms and their associated counts/sums. The Analyzer then calculates quantiles from the merged distribution and estimates confidence intervals by multinomially resampling the merged histogram counts. This avoids the statistical error of averaging independently calculated worker quantiles.

VaR is the selected loss quantile (normally 95% and 99%). ES is the average loss in the tail at or beyond that VaR, using per-bin sums plus overflow loss sums. The report also includes bootstrap CI bounds, CI width as a percentage of portfolio value, and optionally mean loss contribution per ticker. `adaptive.py` compares the 95% CI width against `target_ci_pct` between waves.

## 4. Docker and container images

Docker packages a service with its Python runtime and dependencies so the host and Kubernetes run the same application environment. There are three app images:

| Image | Entrypoint | Contents |
| --- | --- | --- |
| coordinator | Uvicorn serving `riskforge.coordinator.api:app` on 8000 | FastAPI, Kubernetes client, plotting/API code, and coordinator logic |
| worker | `python -m riskforge.worker.main` | Minimal numerical/runtime dependencies and chunk simulation code |
| analyzer | Uvicorn serving `riskforge.analyzer.main:app` on 8001 | Analysis API, histogram merging, and reporting logic |

Each app Dockerfile starts from a pinned Python 3.12 slim image, installs its requirements, copies `src`, sets `PYTHONPATH`, disables bytecode writes, and runs as UID/GID 10001 rather than root. The worker has a separate smaller requirements file. The images expose only the service port when they host HTTP; Kubernetes settings separately define probes and resource limits. `.dockerignore` keeps local environments, config credentials, Git metadata, and logs out of the build context.

Docker Compose has two different purposes here:

- `docker/docker-compose.yml` is an optional, simpler local application mode: MinIO, Analyzer, and Coordinator. The Coordinator is configured with the local execution backend, so this does not provide the Kubernetes Indexed Job path.
- `infra/platform/docker-compose.yml` runs Jenkins and a development-mode Vault on the host. Jenkins mounts the Docker socket so pipeline steps can build/push images and mounts a generated kubeconfig to deploy to kind. Both services and the kind nodes run as Docker containers, but the Kubernetes pods are managed by the kind control plane.

`make setup` creates/builds images; `make start` launches the platform and cluster. The default registry mode is selected from environment/config, commonly Docker Hub. In `kind-load` mode images are copied directly into kind nodes, allowing the cluster to start without pulling them. The exact image repository/tag is passed to Helm and made available to worker Job pods too.

## 5. Kubernetes and kind

### The local cluster

`kind` (Kubernetes in Docker) runs a Kubernetes control plane and worker nodes as Docker containers. The setup config creates one control-plane and two worker nodes and maps host ports to NodePorts: the coordinator at 30080, Kibana at 30601, and MinIO console at 30901. The cluster is named `riskforge` by default. This is a local teaching/development cluster, not a highly available production control plane.

Kubernetes maintains the desired state declared in objects. A Deployment keeps a requested number of service pods alive; a Service gives changing pods a stable in-cluster DNS name and routes traffic to ready pods; a Job runs finite work to completion. Namespaces (`riskforge`, `elk`) group resources. The control plane schedules pods onto nodes based on resource requests and limits.

### Helm release and service exposure

`charts/riskforge/Chart.yaml` identifies the Helm chart and `values.yaml` contains default replicas, image tags, ports, execution sizing, resources, MinIO connection, and HPA thresholds. Templates render Kubernetes YAML. `helm upgrade --install` creates or updates the `riskforge` release in the `riskforge` namespace. Ansible supplies image repositories/tags and build metadata at deployment time.

- Coordinator Deployment: two replicas by default, HTTP port 8000, non-root UID 10001, resource requests/limits, startup/readiness and liveness HTTP probes, and a rolling update with `maxUnavailable: 0` and `maxSurge: 1`. The `preStop` delay gives endpoints time to drain during replacement.
- Analyzer Deployment: one replica by default with similar non-root settings, HTTP probes, and zero-unavailable rolling update.
- Coordinator Service: NodePort 30080 routes host traffic to the coordinator Service port 8000. In-cluster clients use its DNS name.
- Analyzer Service: ClusterIP on 8001; only cluster services need it.
- Optional Ingress: disabled by default. If enabled, an ingress controller must already exist and the host must resolve appropriately.
- ServiceAccount, Role, and RoleBinding: the coordinator can create/read/watch/delete Jobs and read/watch/delete pods only in its namespace. The Kubernetes client uses the mounted service-account token and the namespace-scoped RBAC permissions when running inside the cluster.

### Indexed worker Jobs and waves

The Coordinator builds each worker Job through `coordinator/k8s_jobs.py`. `completionMode: Indexed` assigns indices `0..N-1`; each worker receives the whole wave's boundaries and computes its own deterministic slice via `JOB_COMPLETION_INDEX`. `parallelism` controls how many indexed tasks can run concurrently. Kubernetes retries failed pods up to the configured backoff limit of two. Finished Job objects are eligible for automatic cleanup after 300 seconds, while output data remains in MinIO.

Worker pods request 250 millicores and 128 MiB and have configurable CPU/memory limits (default 1 CPU and 300 MiB). The worker pod is non-root and uses `restartPolicy: Never`. Work is separated into bounded chunks so load can be distributed and missing artifacts can be retried independently. The `MAX_WORKERS` and `CHUNKS_PER_WORKER` settings bound concurrency and wave sizes; Kubernetes resource capacity can still make pods wait in Pending state.

### Autoscaling

The `autoscaling/v2` HPA targets coordinator Deployment CPU utilization at 50% of its CPU request, with a floor of two and ceiling of five replicas by default. The Metrics Server provides the resource metrics used by HPA. The `metrics_server` Ansible role installs it and adds `--kubelet-insecure-tls`, a compatibility setting for the local kind kubelets. HPA scales the HTTP coordinator pods; it does not scale worker Jobs directly. Worker parallelism comes from each submitted Job. Requests/limits affect scheduling and CPU utilization calculations.

### MinIO storage

MinIO is an S3-compatible object store. A Deployment runs one server, a PersistentVolumeClaim backs `/data`, and Services expose the API internally on 9000 and console on NodePort 30901. The application creates/uses the configured `riskforge` bucket and stores JSON objects using job-prefixed keys. This is central to decoupling workers and retaining artifacts after ephemeral Job pods are deleted. The one-replica deployment and local PVC are suitable for this project setup, not a highly available object-storage cluster.

Kubernetes Secrets provide MinIO credentials to coordinator, analyzer, MinIO, and workers through `secretKeyRef`; credentials are not inserted as plain Helm values. Kubernetes Secret data is base64-encoded and should not be mistaken for encrypted secret management on its own. Vault is the credential source used by this project's deploy flow.

## 6. Jenkins, Vault, Ansible, and Helm delivery

### Jenkins pipeline

The root `Jenkinsfile` defines the pipeline. Jenkins runs in its own Docker container, uses a persistent `jenkins_home` volume, and has Docker, kubectl, Helm, kind, Vault CLI, uv, and Ansible installed in its custom image. The mounted Docker socket allows builds against the host daemon. A kubeconfig mounted read-only lets Jenkins use the kind cluster.

The stages are:

1. **Checkout:** checks out SCM and creates an immutable image tag from the first seven Git SHA characters plus Jenkins build number.
2. **Preflight & dependencies:** checks secret hygiene and tool availability, creates a clean Python environment, and installs dependencies.
3. **Fetch secrets:** Jenkins credentials contain Vault AppRole Role ID and Secret ID. Jenkins authenticates to Vault and reads the Docker Hub username. The access token is read only during push.
4. **Lint and Tests:** Ruff checks style; pytest runs the suite and emits JUnit XML for Jenkins.
5. **Build:** builds coordinator, worker, and analyzer images with the commit/build tag.
6. **Push or Load:** Docker Hub mode authenticates and pushes images; local mode loads all three images into the named kind cluster.
7. **Deploy:** Ansible reads MinIO credentials from Vault and invokes Helm with image metadata.
8. **Smoke test:** waits for coordinator/analyzer rollouts, port-forwards the coordinator, checks health/version, submits a small Student-t job, and verifies a completed report with positive VaR.

The pipeline disables concurrent builds so two releases do not race the same local cluster. The post block publishes JUnit test results and archives them.

### Vault

Vault stores Docker Hub credentials and MinIO credentials under KV v2 paths (`secret/riskforge/dockerhub` and `secret/riskforge/minio`). `scripts/seed_vault.sh` writes the values, installs a read-only policy for those paths, enables AppRole, and creates a role. The operator stores the resulting Role ID and Secret ID in Jenkins credentials named `VAULT_ROLE_ID` and `VAULT_SECRET_ID`. Jenkins exchanges these for a short-lived Vault token; Ansible uses that token to read MinIO credentials and apply a namespaced Kubernetes Secret.

The Compose Vault is explicitly in development mode and uses a local root token. It is convenient for a local project environment; it does not provide production Vault initialization, storage, TLS, HA, or token lifecycle management. Keep generated `.env`, `config/project.yaml`, kubeconfigs, and AppRole credentials private.

### Ansible and Helm

Ansible playbooks provide repeatable orchestration around the cluster. `site.yml` bootstraps the platform: ensure kind cluster exists, install Metrics Server, deploy MinIO, and deploy ELK. `deploy.yml` synchronizes Vault-managed MinIO credentials to Kubernetes and deploys the app chart. Each role has defaults and tasks; Jinja templates render kind, MinIO, and ELK manifests. Ansible is being used as the host-side deployment runner; Kubernetes objects themselves are applied by `kubectl` or Helm.

Helm applies the app release declaratively and updates it when the same release is run with new image tags. Kubernetes Deployments then perform the rolling update, while readiness probes keep unready replacement pods out of Service endpoints. `kubectl rollout status` is the deployment gate. Jenkins verifies app behavior with an end-to-end job after rollout.

## 7. Logs and operations dashboard

All three Python services emit compact one-line JSON logs with UTC timestamp, severity, service, event, pod, build SHA, and event-specific fields. The logging middleware records HTTP method/path/status/duration; lifecycle events cover job submission, wave completion, worker chunks, analyzer completion, and job completion/failure.

ELK runs in the `elk` namespace:

1. **Filebeat DaemonSet** runs on each node and tails container logs for the `riskforge` namespace. It adds Kubernetes metadata and decodes JSON messages. Its service account has read-only access to pod/node/namespace metadata; it mounts host container log directories.
2. **Logstash** listens for Beats on port 5044, parses JSON and timestamps, and forwards events into Elasticsearch. A configuration option can bypass Logstash and send Filebeat directly to Elasticsearch.
3. **Elasticsearch** stores daily `riskforge-logs-YYYY.MM.dd` indices. It runs single-node with a modest heap and a PVC. It requires a sufficiently high `vm.max_map_count` host kernel setting; `doctor.sh` checks this (or warns on macOS Docker VM).
4. **Kibana** queries Elasticsearch and exposes the dashboard UI at `http://localhost:30601` through its NodePort mapping. `dashboard.ndjson` is imported by `make kibana-import` / `scripts/import_kibana_dashboard.sh`.

This ELK setup disables Elasticsearch security and runs single node, so it is for local demonstration. The generated resource manifests are rendered by Ansible from the role template.

## 8. Start, inspect, and stop

Typical local flow:

```bash
cp config/project.example.yaml config/project.yaml
# Fill the local configuration and Docker Hub values if using registry mode.
./scripts/install_prereqs.sh
make doctor
make setup
make start
```

Open the app at `http://localhost:30080`, Kibana at `http://localhost:30601`, and MinIO console at `http://localhost:30901`. Jenkins is normally at `http://localhost:8080`; Vault at `http://localhost:8200`. The Make targets are the supported wrappers for scripts and pass through options such as `REGISTRY`, `CLUSTER_NAME`, and `SKIP_ELK`.

Useful inspection commands:

```bash
kubectl get nodes
kubectl get pods -A
kubectl -n riskforge get deploy,svc,jobs
kubectl -n riskforge logs deploy/riskforge-coordinator
kubectl -n elk get pods
docker compose -f infra/platform/docker-compose.yml logs -f jenkins vault
```

`make stop` stops host-side RiskForge processes, removes Compose service containers, and stops kind node containers. It intentionally retains built images, named Docker volumes, and the stopped kind cluster state so `make start` can resume. `make platform-down` removes the Jenkins/Vault Compose stack independently; Docker Compose `down` does not remove named volumes unless asked. To remove the kind cluster itself, use `kind delete cluster --name riskforge`; this is destructive to cluster-local objects and PVC data.

`make up-local` starts only the optional Compose application mode. It does not start kind worker Jobs. `make status` shows pods in all namespaces; `make loadtest` runs Locust against the coordinator NodePort; `make benchmark` runs the local benchmark script.

## 9. Tool map

| Tool | Role in this repository |
| --- | --- |
| Python / NumPy / SciPy / pandas | Market calibration, correlated simulations, statistical calculations, and data parsing |
| FastAPI / Uvicorn | Coordinator and Analyzer HTTP services |
| Docker | Packages services and runs kind nodes, Jenkins, Vault, and optional Compose services |
| Docker Compose | Starts the auxiliary Jenkins/Vault platform or optional local app stack |
| kind | Runs a local Kubernetes cluster using Docker containers as nodes |
| Kubernetes / kubectl | Schedules service pods and Indexed worker Jobs; manages health, Services, storage, and scaling |
| Helm | Templates and upgrades the RiskForge application release |
| Ansible | Bootstraps cluster platform resources and invokes Helm deployment consistently |
| HashiCorp Vault | Stores credentials and exposes them to Jenkins/Ansible via AppRole and KV v2 |
| Jenkins | Automates checkout, checks, tests, image build/publish, deployment, and smoke test |
| MinIO | Shared S3-compatible storage for specs, chunks, and reports |
| Filebeat / Logstash / Elasticsearch / Kibana | Collect, transform, index, and display structured logs |
| Metrics Server / HPA | Supplies pod CPU metrics and scales coordinator replicas within configured bounds |
| Locust | Generates HTTP load against `POST /jobs` to exercise coordinator scaling |
| Ruff / pytest | Static linting and automated tests, also used in CI |

## 10. Important operational boundaries

- The default configuration is a local, single-machine demonstration. The cluster, Vault, ELK, MinIO, and Jenkins settings are not a hardened production design.
- The Jenkins container's Docker socket gives it control over the Docker daemon. Protect Jenkins and the host as you would any service with that access.
- The Kubernetes MinIO password is delivered as a Kubernetes Secret sourced from Vault, but Kubernetes Secret encryption-at-rest depends on cluster configuration. The local kind setup is not configured here as a production secrets boundary.
- The coordinator's HPA depends on Metrics Server and CPU requests. It scales API replicas, while Indexed Job parallelism is calculated separately.
- Object artifacts outlive worker pods, but their persistence and backups depend on the MinIO PVC and local Docker/kind storage lifecycle.
- Reproducibility depends on the same input spec, chunk boundaries, seed, and numerical runtime behavior. It is deterministic within this implementation's NumPy execution model; no cross-version bit-for-bit promise is specified.

