# RiskForge project guide

## What the system does

RiskForge estimates portfolio Value-at-Risk (VaR) with Monte Carlo simulation. VaR answers: “What loss will the portfolio not exceed with a chosen confidence over the time horizon?” A 95% VaR of $X means the simulated loss is at or below $X in 95% of paths. Expected Shortfall averages the losses beyond VaR, so it describes the tail more honestly.

The portfolio uses correlated geometric Brownian motion. Cholesky decomposition turns independent normal samples into correlated asset shocks. Every simulation path uses a deterministic master seed. Paths are split into fixed virtual chunks; chunk `k` uses a stable `SeedSequence` child. Therefore changing the number of workers changes scheduling, not the result.

## End-to-end flow

1. A browser or CI smoke test submits paths and a seed to the FastAPI coordinator.
2. Sizing chooses local mode below the threshold, or distributed mode above it.
3. Chunks produce integer fixed-edge histograms plus count, sum, and sum of squares. Integer histogram addition is the merge operation; worker VaRs are never averaged.
4. Waves record convergence. The coordinator can stop once the bootstrap confidence-interval width is below the target percentage.
5. The Phase 5 Kubernetes abstraction creates an Indexed Job: each pod reads `JOB_COMPLETION_INDEX`, processes its assigned chunk range, and retains the finished Job for 300 seconds for Filebeat.
6. Structured stdout logs travel through Filebeat, Logstash, Elasticsearch, and Kibana.

## Why each tool is here

- Python/FastAPI: readable service API and finance calculation.
- NumPy: fast vectorized correlated GBM and histogram work.
- Docker: repeatable coordinator/worker packaging.
- Jenkins: checkout, lint, tests, image build/push, deployment, and smoke test.
- Ansible: repeatable platform orchestration and roles.
- kind: local Kubernetes cluster with mapped NodePorts.
- Helm: versioned coordinator Deployment, HPA, RBAC, probes, and rolling updates.
- Vault: dev-mode local secret source; production would use sealed, highly available Vault.
- MinIO: object storage boundary for inputs, chunks, and reports; the local fallback uses a public mirror because the historical official Docker Hub image is unavailable.
- Filebeat is the light Elastic log shipper; it sends Kubernetes container logs to Logstash, which parses JSON and writes Elasticsearch indices. Kibana visualizes those indices.

## Recreate the project

```bash
git clone <public-repository-url>
cd RiskForge
git switch main
cp config/project.example.yaml config/project.yaml
make recreate
```

Fill the ignored `config/project.yaml`, then follow `docs/MANUAL_STEPS.md`. For a full local platform run `make platform-up`, `make bootstrap`, and `make deploy`. Use `kubectl port-forward` if the existing kind cluster predates the host mappings.

## Rubric map

- Working project: Jenkins pipeline, Docker images, Helm deployment, smoke endpoints, ELK ingestion, and Kibana dashboard.
- Advanced marks: Vault secrets, Ansible roles, and CPU-based HPA.
- Innovation: adaptive wave stopping and measured local/distributed crossover benchmark.
- Finance: correlated GBM, 95%/99% VaR, Expected Shortfall, histogram, and bootstrap interval.
- Reliability: immutable chunk streams, Indexed Jobs, TTL cleanup, probes, and rolling updates.

## Viva questions and short answers

1. **What is VaR?** A loss quantile at a selected confidence and horizon.
2. **Why Expected Shortfall?** It measures the average severity beyond VaR.
3. **Why Monte Carlo?** It handles multiple assets, correlations, nonlinear extensions, and arbitrary portfolios.
4. **Why GBM?** It is a transparent baseline model with positive prices and log-normal returns.
5. **Why Cholesky?** It converts independent normals into shocks with the portfolio correlation matrix.
6. **Why fixed chunks?** Stable chunk seeds make local and distributed answers exactly comparable.
7. **Why histograms instead of raw losses?** They bound memory and merge by integer addition.
8. **Why not average worker VaRs?** Quantiles are nonlinear; averaging them is statistically incorrect.
9. **What does the HPA measure?** Average CPU utilization against the configured target.
10. **Why two coordinator replicas?** The coordinator is stateless enough for rolling updates and horizontal scaling.
11. **Where is state kept?** In the storage boundary/MinIO design, not coordinator process memory in the production path.
12. **What is an Indexed Job?** Kubernetes gives each parallel completion a stable integer index.
13. **What happens if a worker dies?** Kubernetes retries the indexed completion and the coordinator can detect missing chunks.
14. **Why Vault?** Credentials are retrieved at runtime instead of being placed in Git, images, or Helm values.
15. **Why Filebeat and Logstash?** Filebeat is lightweight collection; Logstash provides JSON parsing and routing.
16. **How do you prove reproducibility?** Run the same seed and fixed chunks locally and with another worker grouping; compare merged histograms and VaR.
17. **What is adaptive stopping?** Stop adding waves once the confidence interval is narrower than the target.
18. **How is the crossover selected?** Benchmark equal workloads, then choose the path count where distributed execution becomes faster.
19. **What does a rolling update guarantee?** `maxUnavailable: 0` keeps an old ready replica while the new one starts.
20. **What would change in production?** Real Vault HA/sealing, private image registry, TLS/security, durable MinIO, and a calibrated risk model.

