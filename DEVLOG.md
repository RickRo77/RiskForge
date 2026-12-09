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

