# RiskForge course demo script

This is a rehearsable 12–15 minute walkthrough of the current `feature/portfolio-risk-workbench` implementation. The main path demonstrates the browser workbench, a real Kubernetes Indexed Job, MinIO-backed artifacts, analysis, and the Kibana dashboard. Optional HPA and benchmark segments can be added if time permits.

## Before demo day

Do these steps before the interview rather than spending demo time installing tools or waiting for images.

1. Make sure Docker Desktop/the Docker daemon is running. On the first setup only, if `config/project.yaml` does not exist, create and fill it:

   ```bash
   cp config/project.example.yaml config/project.yaml
   ${EDITOR:-nano} config/project.yaml
   ```

   Do not rerun the copy over a populated config. Keep this file private; it can contain credentials.
2. On the first setup only, build local images and prepare the environment:

   ```bash
   make setup REGISTRY=kind-load
   ```

   This installs dependencies, runs pytest and Ruff, and builds the application images. If `make setup` fails, fix that before demo day. It does not start services.

3. Start or resume the platform and cluster:

   ```bash
   make start REGISTRY=kind-load
   ```

   This starts Vault and kind, deploys MinIO and ELK, makes local images available to kind, deploys RiskForge, checks app health, and imports the dashboard. Initial startup can take several minutes. Keep this command's output for troubleshooting.

4. Check that the cluster and app are ready:

   ```bash
   kubectl config current-context
   kubectl get nodes
   kubectl get pods -n riskforge
   kubectl get pods -n elk
   curl --fail --silent http://localhost:30080/health
   curl --fail --silent http://localhost:30080/version
   ```

   Expected: the context is `kind-riskforge`; kind nodes and RiskForge/ELK pods are Ready; health returns `{"status":"ok"}`; version returns build metadata.

5. Re-import the current dashboard saved objects if they were edited since the last start:

   ```bash
   make kibana-import
   ```

6. Open these browser tabs before the audience arrives:

   - Application: `http://localhost:30080/`
   - Kibana: `http://localhost:30601/`
   - Optional Locust UI: `http://localhost:8089/` after starting `make loadtest`

If the coordinator NodePort is unavailable, start this command in its own terminal and use `http://localhost:18000` in place of `http://localhost:30080` for the rest of the demo:

```bash
kubectl -n riskforge port-forward svc/riskforge-coordinator 18000:8000
```

## 0:00–1:30 — introduce the project and verify the running system

Run:

```bash
kubectl get nodes
kubectl get pods -n riskforge
kubectl get pods -n elk
```

Show the terminal output. Point out the coordinator and analyzer deployments, MinIO, and the Elasticsearch/Logstash/Kibana/Filebeat components. The worker pods are created for a distributed request, so they may not exist yet.

Say:

> “RiskForge estimates portfolio Value-at-Risk and Expected Shortfall using Monte Carlo simulation. The Coordinator accepts and validates the request, Kubernetes runs indexed worker pods for larger jobs, MinIO shares the job specification and chunk results, and the Analyzer merges those results into the report. Filebeat, Logstash, Elasticsearch, and Kibana provide operations logs.”

Run:

```bash
curl --fail --silent http://localhost:30080/health
curl --fail --silent http://localhost:30080/version | jq
```

Show health and the Git SHA/image tag. Say that `/health` checks the HTTP service and `/version` helps identify which build is deployed.

## 1:30–4:00 — show the web workbench and risk report

In the browser open `http://localhost:30080/`.

1. Select **Load Sample CSV Data**.
2. Set paths to `50000`, horizon to `10` days, choose **Student-t (Fat tails)**, and keep the seed at `42`.
3. Submit the job and wait for its report.
4. Show the 95%/99% VaR and ES, confidence intervals, histogram, convergence plot, model note, per-asset contributions, and JSON/CSV downloads.

Say:

> “The sample holdings can be calibrated from historical prices. The Student-t option gives heavier joint tails than normal shocks. This 50,000-path example is below the configured 200,000-path distributed threshold, so it demonstrates the local execution path. The report shows loss quantiles, tail average loss, bootstrap uncertainty, and the simulated loss distribution.”

Point out that the browser calls the Coordinator API; the UI itself is served by the Coordinator. If an interviewer asks about model risk, say GBM assumes normal shocks while Student-t allows heavier tails, but neither model eliminates model/calibration risk.

## 4:00–7:30 — submit a real distributed Kubernetes job

Open a second terminal and start watching Jobs and worker pods:

```bash
kubectl -n riskforge get jobs,pods -w
```

In a third terminal, submit a job above the local threshold. One million paths produces ten 100,000-path chunks; with the current default sizing, Kubernetes runs two Indexed Job worker pods, each assigned five chunks.

```bash
BASE=http://localhost:30080
JOB_RESPONSE=$(curl --fail --silent --show-error \
  -H 'content-type: application/json' \
  -X POST "$BASE/jobs" \
  -d '{"paths":1000000,"horizon_days":10,"model":"student_t","student_df":5,"seed":42,"adaptive_stopping":false}')
printf '%s\n' "$JOB_RESPONSE" | jq
JOB_ID=$(printf '%s' "$JOB_RESPONSE" | jq -r '.job_id')
curl --fail --silent --show-error "$BASE/jobs/$JOB_ID" | \
  jq '{job_id,status,mode,execution_backend,model,paths,requested_paths,chunks,workers,var_95,es_95,var_99,es_99,confidence_intervals,duration_ms}'
```

If using the `18000` port-forward, set `BASE=http://localhost:18000` instead. The Coordinator endpoint is synchronous in this implementation, so the POST waits until the submitted work and report complete. The first response contains the job ID/report URL; the second command fetches the saved report.

While the request runs, show the Indexed Job and its worker pods in the first terminal. After the job finishes, show the completed Job before its 300-second TTL cleanup, then stop the watch with Ctrl-C. Run:

```bash
kubectl -n riskforge get jobs --sort-by=.metadata.creationTimestamp
kubectl -n riskforge get pods -l app=riskforge-worker
```

Show the report's `execution_backend`, `workers`, `chunks`, and `requested_paths`. Say:

> “The Coordinator created a `batch/v1` Indexed Job. Kubernetes assigns each pod a completion index, and the worker maps that index to deterministic chunks. Workers upload their summaries to MinIO. The Coordinator then gives the Analyzer the chunk keys; the Analyzer merges histograms and computes the final portfolio-level metrics.”

Show the relevant code in the editor or terminal:

```bash
sed -n '281,320p' src/riskforge/coordinator/api.py
sed -n '95,158p' src/riskforge/coordinator/k8s_jobs.py
sed -n '20,82p' src/riskforge/worker/main.py
```

Explain that worker Jobs are ephemeral; chunk artifacts are held in MinIO, not in a shared pod filesystem. Kubernetes Job status is polled by the Coordinator until all completions finish or a failure/timeout is reported.

## 7:30–10:00 — show logs in Elasticsearch/Kibana

Check that the daily index exists and has documents:

```bash
kubectl -n elk exec statefulset/elasticsearch -- \
  curl --fail --silent 'http://localhost:9200/_cat/indices/riskforge-logs-*?v'
```

Open Kibana and choose **Analytics → Dashboards → RiskForge Operations**. Use the saved **Last 24 hours** window. Show:

- Completed jobs and their model/path counts.
- Worker activity (`worker_done`) for the distributed job.
- Coordinator HTTP requests (`http_request`).
- Failed jobs/errors, if any.

Filter by the job ID from `JOB_ID` using Kibana's KQL bar:

```text
riskforge.job_id : "<paste JOB_ID here>"
```

Say:

> “The Python services emit one-line JSON events. Filebeat collects container logs, places the application fields under `riskforge` to avoid collisions with ECS fields, and sends them to Logstash. Logstash parses timestamps and indexes daily Elasticsearch documents. Kibana's saved searches use the same `riskforge.*` fields.”

If the dashboard is empty, first check the time picker is **Last 24 hours**, refresh the page, then verify the event documents directly:

```bash
kubectl -n elk exec statefulset/elasticsearch -- \
  curl --fail --silent -H 'Content-Type: application/json' \
  -X POST 'http://localhost:9200/riskforge-logs-*/_search' \
  -d '{"size":5,"query":{"term":{"riskforge.event.keyword":"job_completed"}},"sort":[{"@timestamp":"desc"}]}' | jq
```

## 10:00–12:00 — explain the technology and deployment path

Show the three application Dockerfiles and the Helm configuration:

```bash
sed -n '1,80p' docker/coordinator.Dockerfile
sed -n '1,80p' docker/worker.Dockerfile
sed -n '1,80p' docker/analyzer.Dockerfile
sed -n '1,130p' charts/riskforge/values.yaml
```

Say:

> “Docker packages the services with their Python dependencies. kind runs Kubernetes nodes as Docker containers on this machine. Helm renders the app Deployments, Services, RBAC, and HPA from values. Ansible bootstraps kind, MinIO, Metrics Server, and ELK, then invokes Helm for the application. Jenkins has a pipeline for checks, builds, image publication/loading, deployment, and smoke testing.”

Be precise about Jenkins: the repository has a `Jenkinsfile`, but automatic Jenkins Configuration-as-Code and pipeline-job creation are not wired; a Jenkins job must be configured separately. Do not claim that a GitHub push automatically creates/configures the job unless you have independently set that up.

## 12:00–15:00 — optional HPA or benchmark segment and wrap-up

Choose one based on remaining time. The main demo is complete without either option.

### Option A: show coordinator HPA under load

In terminal 1:

```bash
kubectl -n riskforge get hpa -w
```

In terminal 2:

```bash
kubectl -n riskforge get pods -w
```

In terminal 3:

```bash
make loadtest
```

Open `http://localhost:8089`, set a modest user count (for example, 10 users and spawn rate 2 users/second), and start the swarm. Show CPU/replica changes in the HPA terminal; stop the Locust run and observe replicas settle. Scaling depends on available CPU, Metrics Server, and machine capacity, so only use this segment after rehearsing it.

Say:

> “The HPA scales the Coordinator Deployment from two up to five replicas based on CPU utilization. It scales the API service, not the worker Jobs. Worker concurrency is chosen by the Coordinator and expressed as Indexed Job parallelism.”

### Option B: show the local benchmark

Run:

```bash
make benchmark
cat benchmark-results/benchmark.csv
```

Open `benchmark-results/benchmark.png` in an image viewer if it was generated. Explain that this benchmark compares one local process with Python process-pool workers on the same host. It is not a Kubernetes-vs-local benchmark; the live Indexed Job demonstration above shows the Kubernetes path.

### Wrap-up

Say:

> “The main design choice is to split simulations into deterministic chunks and merge sufficient distribution summaries centrally. This lets jobs run locally or on Kubernetes while keeping the statistical aggregation consistent. We also expose the operational path through structured logs and a dashboard. The system is a course-project/local-cluster implementation, so it is not presented as a production high-availability deployment.”

## Questions the demo may invite

- **Why not average worker VaRs?** VaR is a nonlinear quantile. The Analyzer combines counts and loss sums first, then calculates the quantile from the aggregate distribution.
- **How are chunks reproducible?** Each chunk index derives its own NumPy child seed from the same master seed. Worker count does not change the chunk identity or random stream.
- **What happens if a worker fails?** Kubernetes retries failed Indexed Job work up to its configured backoff. After Job completion, the Coordinator checks expected chunk artifacts and simulates missing chunks locally as a recovery path.
- **What does the HPA scale?** Coordinator API replicas based on CPU. It does not directly change the worker Job's parallelism.
- **Does the benchmark demonstrate Kubernetes speedup?** No. The included benchmark is local process-pool versus single-process; the Kubernetes demo is a separate live job.
