# RiskForge live demo (12–15 minutes)

## 0–2 min — setup and context

```bash
source .venv/bin/activate
kubectl get nodes
kubectl -n riskforge get pods
kubectl -n elk get pods
```

Say: “This is a finance VaR service. The same deterministic chunks can run locally or on indexed workers.”

## 2–4 min — visible application change

```bash
kubectl -n riskforge port-forward svc/riskforge-coordinator 30080:8000
```

Open `http://localhost:30080/`, submit 50,000 paths, and show the report. Explain the footer/version metadata and the 95%/99% VaR plus ES.

## 4–6 min — API and reproducibility

```bash
curl -s http://localhost:30080/health
curl -s -X POST http://localhost:30080/jobs -H 'content-type: application/json' -d '{"paths":10000,"seed":42}'
```

Repeat with the same seed and explain that fixed chunk streams make the result reproducible.

## 6–8 min — logs and Kibana

```bash
kubectl -n elk exec statefulset/elasticsearch -- curl -s 'localhost:9200/_cat/indices?v'
```

Open Kibana at `http://localhost:30601` and show the **RiskForge Operations** dashboard: jobs over time, local/distributed share, duration, workers, errors, and requests per pod.

## 8–10 min — Vault and HPA

```bash
make vault-seed
kubectl -n riskforge get hpa -w
make loadtest
```

Explain that Jenkins gets Docker Hub credentials through Vault AppRole and the HPA responds to CPU pressure. If live scaling is slow, show `kubectl top pods -n riskforge` and the HPA target.

## 10–12 min — distributed and fault tolerance

```bash
curl -s -X POST http://localhost:30080/jobs -H 'content-type: application/json' -d '{"paths":1000000,"seed":42}'
kubectl -n riskforge get pods -w
```

For the full worker implementation, show the Indexed Job manifest and delete one worker pod during execution. Kubernetes retries the indexed completion; the coordinator merges only completed chunk artifacts.

## 12–15 min — innovation and close

```bash
make benchmark
cat benchmark-results/benchmark.csv
```

Explain the measured crossover, adaptive confidence-interval stopping, and why histogram merging is mathematically valid.

Fallbacks: if Kibana is not ready, show the Elasticsearch index; if HPA has no metrics, show the HPA YAML and `kubectl top`; if Docker Hub is rate-limited, use `registry_mode: kind-load` and show the local image loaded into kind.

