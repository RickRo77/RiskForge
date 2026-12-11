# RiskForge live demo (12–15 minutes)

## 0–2 min — setup and context

```bash
kubectl get nodes
kubectl -n riskforge get pods
kubectl -n elk get pods
```

Say: “RiskForge is a distributed Monte Carlo VaR platform with three services: Coordinator, Indexed Job Workers, and Analyzer sharing MinIO object storage.”

## 2–4 min — user inputs & report UI

Open `http://localhost:30080/` (or port-forward `kubectl -n riskforge port-forward svc/riskforge-coordinator 30080:8000`):

1. Click **Load Sample CSV Data** (or upload custom portfolio/price CSVs), set `50,000` paths, select **Student-t (Fat tails)**, and submit.
2. Show the report: 95%/99% VaR with bootstrap CI, Expected Shortfall, Loss Distribution Histogram PNG, Convergence Plot PNG, per-asset contributions, and JSON/CSV download buttons.

## 4–6 min — API, reproducibility & CI/CD

```bash
curl -s http://localhost:30080/health
curl -s http://localhost:30080/version
curl -s -X POST http://localhost:30080/jobs \
  -H 'content-type: application/json' \
  -d '{"paths":10000,"horizon_days":10,"model":"gbm","seed":42}'
```

Repeat with the same seed and explain that `SeedSequence` chunk streams make local and distributed results identical. Point out the Jenkins pipeline (`Jenkinsfile`) running secret checks, Vault login, Ruff, Pytest, 3-image Docker build, Ansible rollout, and a live `POST /jobs` smoke test.

## 6–8 min — admin analytics in Kibana

```bash
make kibana-import
kubectl -n elk exec statefulset/elasticsearch -- curl -s 'localhost:9200/_cat/indices?v'
```

Open Kibana at `http://localhost:30601` and show the **RiskForge Operations** dashboard: completed jobs, per-worker throughput (`worker_done`), coordinator HTTP traffic per pod (`http_request`), and errors.

## 8–10 min — Vault and HPA

```bash
make vault-seed
kubectl -n riskforge get hpa -w
make loadtest
```

Explain that Vault seeds both Jenkins (Docker Hub creds via AppRole) and Kubernetes Secrets (`riskforge-minio` via Ansible `vault_secrets`), while HPA scales coordinator replicas (2 to 5) under concurrent Locust traffic.

## 10–12 min — distributed Indexed Jobs & fault tolerance

```bash
curl -s -X POST http://localhost:30080/jobs \
  -H 'content-type: application/json' \
  -d '{"paths":1000000,"model":"student_t","seed":42,"adaptive_stopping":false}'
kubectl -n riskforge get pods -w
```

Watch the Indexed Job worker pods run in parallel (`riskforge-<id>-w0-0..N`), delete one worker pod mid-run (`kubectl -n riskforge delete pod <worker-pod>`), and show that Kubernetes retries it (`backoffLimit: 2`) and the coordinator still completes and merges every chunk.

## 12–15 min — crossover benchmark & adaptive stopping

```bash
make benchmark
cat benchmark-results/benchmark.csv
```

Show `benchmark-results/benchmark.png` comparing single-worker vs. parallel workers, then explain adaptive wave stopping and histogram-based merging.
