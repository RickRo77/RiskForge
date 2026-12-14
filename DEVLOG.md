# RiskForge development log

| Phase | State |
|---|---|
| 0 | done |
| 1 | in-progress |
| 2 | in-progress |
| 3 | in-progress |
| 4 | in-progress |
| 5 | in-progress |

## Phase 0

- Created repository hygiene files, config template, Makefile stubs, and local scripts.
- Added manual setup instructions for WSL2, Docker Desktop, accounts, and config.
- No remote operations or git operations performed by the agent.
- Updated prerequisite installation for the working Python 3.12.3, Ansible collection, Kind, and Helm commands.
- DoD: human confirmed `make doctor` is green.
- Next agent: start Phase 1 application core and tests.

## Phase 1

- Added Python 3.12.3 application core, deterministic chunk simulation, histogram merge, VaR/ES analysis, sizing, JSON logging, FastAPI API, tests, and local Docker Compose.
- Cheap validation passed: Python compilation, shell syntax, and `git diff --check`.
- Full pytest/ruff checks are pending because the active system interpreter has no pytest/ruff installed.
- Next agent: activate `.venv`, install `requirements.txt`, run `make test` and `make lint`, then fix any findings.

## Phase 2

- Added Jenkins pipeline, Jenkins/Vault Compose platform, Helm coordinator deployment, NodePort, probes, RBAC, HPA, and zero-downtime RollingUpdate settings.
- Added Ansible bootstrap/deploy playbooks and roles for kind, metrics-server, MinIO, ELK placeholder, and app deployment.
- Cheap validation passed: Helm lint/template, Ansible syntax check, Docker Compose config, shell syntax, and diff check.
- Remote cluster creation, image pushes, Jenkins execution, and webhook setup remain manual.
- Next agent: complete platform integration and run the documented human bootstrap checkpoint.

## Phase 3

- Added pinned Elastic 8.16.1 Elasticsearch, Logstash, Kibana, and Filebeat manifests through the Ansible `elk` role.
- Filebeat filters logs to namespace `riskforge`; Logstash parses JSON and writes `riskforge-logs-YYYY.MM.dd` indices.
- Added exact Kibana data-view, panel, KQL, and dashboard instructions to `docs/MANUAL_STEPS.md`.
- Cheap validation passed: Ansible syntax, Compose config, shell syntax, and diff check.
- Next agent: run `make bootstrap`, verify ingestion, and build the Kibana dashboard manually.

## Phase 4

- Added Vault KV/AppRole seeding, Jenkins Vault-login stage, Vault-backed MinIO Kubernetes Secret role, and Locust HPA load test.
- Fixed Vault lookup dependencies/return shape, Ansible reserved-variable recursion, MinIO image migration, kind port mappings, and Filebeat YAML parsing.
- Live verification passed: coordinator health, MinIO readiness, HPA metrics (`4%/50%`), Filebeat running, and a growing `riskforge-logs-2026.12.09` index.
- Secrets remain outside tracked files; AppRole IDs are intended for Jenkins credentials.
- Next agent: commit Phase 4 fixes, configure Jenkins credentials, and demonstrate HPA scaling.

## Phase 5

- Added deterministic chunk assignments, Kubernetes Indexed Job manifest generation, adaptive confidence-interval stopping, benchmark CSV/PNG tooling, and distributed tests.
- Added `make recreate`, reproducibility instructions, a plain-language project guide, viva questions, and a timed demo script with fallbacks.
- Validation passed: 7 tests, Ruff, shell syntax, Ansible syntax, benchmark CSV generation, and diff checks.
- Live cluster verification: coordinator health, MinIO, ELK/Filebeat, HPA metrics, and growing log index all worked.
- Remaining manual proof: run the large distributed worker Job and rehearse the demo/dashboard.

## `feature/portfolio-risk-workbench` changes relative to `main`

The feature branch starts from the current `main` snapshot and adds the work below. This summary is based on the committed feature-branch changes plus the fixes currently present in this feature-branch working tree.

### Portfolio workbench and risk calculation

- Expanded the original fixed-input VaR demo into a portfolio workbench. Users can enter holdings as amounts or weights, upload portfolio and historical-price CSV files, choose the horizon/model/confidence levels, and see convergence, charts, and downloadable JSON/CSV reports.
- Added market calibration from price history, including annualized return and volatility estimates, correlation estimation and positive-definite repair, default/sample market data, and ticker/holding validation.
- Added correlated GBM and multivariate Student-t Monte Carlo models, deterministic chunk seeding, per-asset loss summaries, histogram-bin loss sums, underflow/overflow handling, and multinomial bootstrap confidence intervals for VaR.
- Added a dedicated Analyzer API for combining chunk distributions and producing the final report. VaR/ES are computed after merging worker distributions rather than averaging worker-level VaR values.
- Added adaptive execution waves driven by confidence-interval width and recovery of missing chunk artifacts.

### Distributed execution and storage

- Added the Coordinator path for creating real Kubernetes `batch/v1` Indexed Jobs in distributed Kubernetes mode. It submits each wave through the Kubernetes Batch API and polls Job status until completion or failure; each worker uses `JOB_COMPLETION_INDEX` to determine its chunk assignments.
- Added worker pods that read the shared job specification, simulate deterministic chunks, and write chunk summaries to MinIO. The Coordinator reads artifacts back, recovers missing chunks, and supplies stored chunk keys to the Analyzer. Local/in-process execution and filesystem storage remain available for local mode and tests.
- Expanded Helm resources and settings for the Analyzer, worker image/resources, runtime backend, build metadata, HPA, probes, RBAC, rolling updates, and optional Ingress.

### DevOps, operations, and fixes

- Expanded Jenkins into a build/test/deploy/smoke-test pipeline for all three application images, with Docker Hub push or kind image loading and Vault AppRole retrieval for deployment credentials. Added multi-architecture tools to the Jenkins image and persistent Jenkins data/kubeconfig/Docker access wiring. Jenkins CasC and automatic pipeline-job creation still require separate setup.
- Added repeatable setup/start/stop scripts coordinating Docker Compose, kind, MinIO, ELK, Vault, image loading, Ansible, and Helm. Improved macOS and Linux/WSL2 prerequisite checks, local config generation, secret hygiene, worker image size, and non-root application execution.
- Added Vault-to-Kubernetes MinIO secret synchronization, persistent MinIO and Elasticsearch storage, Metrics Server configuration for kind, and the Kibana Operations dashboard/import flow.
- Fixed the ELK event-ingestion failure found during live use: Filebeat had decoded RiskForge JSON into the root event and overwritten Filebeat's ECS `event` object, causing Beats-to-Logstash connection resets and leaving dashboard event queries empty. RiskForge JSON is now nested under `riskforge`; Logstash parses into that namespace and restores the application timestamp; the dashboard searches `riskforge.*` fields and defaults to a 24-hour range. The Ansible ELK role now restarts Filebeat and Logstash after applying changed configuration.
- Live verification after that fix: imported all six Kibana saved objects successfully; confirmed existing completed simulation events in Elasticsearch; submitted a 300,000-path distributed simulation and confirmed `job_submitted`, three `worker_done`, `analyzer_done`, and `job_completed` events were indexed. ELK YAML/NDJSON parsing, Ansible syntax check, and `git diff --check` passed.

### Remaining branch gaps

- Jenkins has a declarative `Jenkinsfile` and a plugin list, but CasC configuration and automatic job/seed-job creation are not wired into the Jenkins image or Compose startup.
- Indexed Job completion is currently polled with repeated Kubernetes status reads rather than the Kubernetes streaming watch API.
