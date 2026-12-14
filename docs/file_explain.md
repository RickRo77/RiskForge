# RiskForge file guide

This is a guide to the files tracked in the project. Generated environments, caches, local credentials, and ignored runtime state are not listed because they are machine-specific. Keep local `.env`, `config/project.yaml`, kubeconfigs, and generated credentials private.

## Project root

| File | Purpose |
| --- | --- |
| `README.md` | Project summary, quick start, and links to operating/demo guides. |
| `AGENT_PROMPT.md` | Project-specific context/instructions used by coding agents or contributors. |
| `DEVLOG.md` | Development history and implementation notes. |
| `Makefile` | Common entry points for setup/start/stop, tests, lint, Ansible, Compose, dashboard import, load testing, and status. |
| `Jenkinsfile` | Declarative CI/CD pipeline: checkout, secret checks, lint/tests, image build/push or kind load, deploy, and smoke test. |
| `pyproject.toml` | Pytest Python path and Ruff target/version/style settings. |
| `requirements.txt` | Pinned Python dependencies for API services, tests, tooling, analysis, and plotting. |
| `requirements-worker.txt` | Smaller pinned dependency set for ephemeral worker containers. |
| `prices.csv` | Sample historical price data for calibration and demonstrations. |
| `.gitattributes` | Git attributes, including consistent text-file handling. |
| `.gitignore` | Excludes virtual environments, caches, local config/secrets, generated data, and runtime state from Git. |
| `.dockerignore` | Excludes Git metadata, local credentials, environments, caches, generated data, and logs from Docker build contexts. |

## `src/riskforge/`: application code

| File | Purpose |
| --- | --- |
| `__init__.py` | Declares the Python package and its version. |
| `simulation.py` | Portfolio representation, correlated GBM/Student-t scenario generation, random seeding, chunk simulation, and histogram-edge construction. |
| `market_data.py` | Default sample portfolio and market parameters; parses portfolio/prices CSV, estimates annualized parameters/correlation, and builds the simulation portfolio. |
| `sizing.py` | Chooses local/distributed execution sizing from path, chunk, and worker limits. |
| `analysis.py` | Computes VaR/ES, histogram quantiles, multinomial bootstrap CIs, and asset-level output from merged summaries. |
| `merge.py` | Combines chunk histograms, underflow/overflow, sums, and asset-level aggregates into one distribution summary. |
| `adaptive.py` | Bootstrap interval helpers and the CI-width stopping decision used between execution waves. |
| `storage.py` | Storage backend interface and MinIO/S3 object operations used for job specs, chunks, and reports. |
| `plots.py` | Generates histogram and convergence plot images for reports/UI. |
| `logging_setup.py` | Configures compact structured JSON logging shared by Coordinator, Worker, and Analyzer. |
| `cli.py` | Small command-line entry point that submits a local job and prints the response as JSON. |

### `src/riskforge/coordinator/`

| File | Purpose |
| --- | --- |
| `__init__.py` | Marks the coordinator package. |
| `api.py` | FastAPI application and main workflow: UI, validation, job creation, local/distributed orchestration, MinIO state, Analyzer call, report routes, health/readiness/version, and request/event logs. |
| `k8s_jobs.py` | Defines deterministic chunk assignments, worker partitioning, Indexed Job manifest creation, Kubernetes client submission, and completion polling. |
| `templates/index.html` | Browser UI for entering/uploading inputs, submitting simulations, and viewing/downloading results and charts. |

### `src/riskforge/worker/`

| File | Purpose |
| --- | --- |
| `__init__.py` | Marks the worker package. |
| `main.py` | Worker process entry point. Reads the job spec and Indexed Job index from environment/storage, simulates its assigned chunks, writes chunk JSON to MinIO, and logs completion. |

### `src/riskforge/analyzer/`

| File | Purpose |
| --- | --- |
| `__init__.py` | Marks the Analyzer package. |
| `main.py` | FastAPI Analyzer endpoint. Loads chunks or chunk keys, merges the summaries, calculates risk metrics, optionally saves the report, and logs analysis. |

## `docker/`: app container definitions

| File | Purpose |
| --- | --- |
| `coordinator.Dockerfile` | Builds the Coordinator image from Python 3.12 slim, installs app requirements, copies source, switches to UID 10001, and starts Uvicorn on port 8000. |
| `worker.Dockerfile` | Builds a lightweight worker image using `requirements-worker.txt`, runs non-root, and starts the worker module. |
| `analyzer.Dockerfile` | Builds the Analyzer image, installs API requirements, runs non-root, and starts Uvicorn on port 8001. |
| `docker-compose.yml` | Optional local-only stack with MinIO, Analyzer, and Coordinator; Coordinator uses local execution backend. |

## `config/`

| File | Purpose |
| --- | --- |
| `project.example.yaml` | Safe template for developer settings, registry, ports, cluster sizing, HPA, ELK, Vault, and MinIO. Copy to ignored `config/project.yaml` and fill local credentials. |
| `project.yaml` (local, ignored) | Developer's actual settings and credentials, read by setup/Vault scripts. It should not be committed. |

## `scripts/`: setup and operations

| File | Purpose |
| --- | --- |
| `install_prereqs.sh` | Installs host prerequisites on macOS or Linux and prepares Python/Ansible dependencies. |
| `doctor.sh` | Checks required tools, config presence, Docker capacity, and Elasticsearch's kernel map-count prerequisite. |
| `check_secrets.sh` | Fails if known credential files are tracked or common token/private-key patterns appear in tracked files. |
| `render_env.py` | Creates ignored `.env` from project config, generating local secrets as needed and setting restrictive file permissions. |
| `setup.sh` | Installs Python/Ansible dependencies, runs tests/lint unless skipped, builds three app images and Jenkins image, pulls Vault, and optionally pushes app images. Does not start services. |
| `start.sh` | Starts/resumes Vault and kind, exports kubeconfig for host/Jenkins, deploys MinIO/ELK, seeds Vault, makes app images available, and deploys the Helm release. |
| `stop.sh` | Stops host RiskForge processes, Compose containers, kind node containers, and standalone RiskForge containers while retaining images, named volumes, and stopped cluster state. |
| `recreate.sh` | Rebuilds the Python environment and dependencies, installs Ansible collections, then runs tests and lint. |
| `seed_vault.sh` | Reads configured credentials and writes Docker Hub/MinIO values, policy, and AppRole into Vault; prints the AppRole values that must be stored in Jenkins credentials. |
| `export_kubeconfig_for_jenkins.sh` | Writes an internal kind kubeconfig into the ignored Jenkins bind-mount directory with restrictive permissions. |
| `import_kibana_dashboard.sh` | Imports the saved-object NDJSON dashboard into Kibana, using port-forwarding if the local endpoint is unavailable. |
| `benchmark.py` | Runs local benchmark workloads and records performance output. |

## `charts/riskforge/`: Helm application chart

| File | Purpose |
| --- | --- |
| `Chart.yaml` | Chart metadata and chart/application versions. |
| `values.yaml` | Default image names/tags, replicas, service ports, execution sizing, resources, MinIO settings, optional ingress, build metadata, and HPA bounds. |
| `templates/_helpers.tpl` | Shared Helm naming helper. |
| `templates/deployment.yaml` | Coordinator Deployment, runtime environment, MinIO secret references, probes, security context, resources, and rolling-update settings. |
| `templates/service.yaml` | Coordinator NodePort Service, exposing port 8000 through node port 30080. |
| `templates/serviceaccount.yaml` | Coordinator ServiceAccount used for in-cluster API access. |
| `templates/rbac.yaml` | Namespace Role and RoleBinding allowing Coordinator to manage/read worker Jobs and pods. |
| `templates/hpa.yaml` | CPU-based autoscaler for Coordinator replicas. |
| `templates/analyzer-deployment.yaml` | Analyzer Deployment, including runtime config, MinIO credentials, probes, and resources. |
| `templates/analyzer-service.yaml` | Internal ClusterIP Service for Analyzer on port 8001. |
| `templates/ingress.yaml` | Optional Ingress rule; disabled by default and requires an ingress controller. |

## `infra/ansible/`: platform bootstrap and app deployment

| File | Purpose |
| --- | --- |
| `site.yml` | Platform bootstrap playbook: kind cluster, Metrics Server, MinIO, and ELK roles. |
| `deploy.yml` | App deployment playbook: sync MinIO credentials from Vault and deploy the Helm release. |
| `roles/kind_cluster/defaults/main.yml` | Default cluster name, worker-node count, and host port mappings. |
| `roles/kind_cluster/tasks/main.yml` | Checks for the named kind cluster and creates it from a rendered config if absent. |
| `roles/kind_cluster/templates/kind-config.yaml.j2` | Kind node roles and host-to-node port mappings for app/Kibana/MinIO console. |
| `roles/metrics_server/defaults/main.yml` | Metrics Server release version. |
| `roles/metrics_server/tasks/main.yml` | Installs Metrics Server and patches it for kind kubelet TLS behavior. |
| `roles/minio/defaults/main.yml` | MinIO namespace, local development credentials/image, and storage size defaults. |
| `roles/minio/tasks/main.yml` | Creates namespace and Kubernetes Secret, renders MinIO objects, and applies them. Secret task output is hidden. |
| `roles/minio/templates/minio.yaml.j2` | MinIO Deployment, persistent volume claim, API Service, and console NodePort Service. |
| `roles/vault_secrets/defaults/main.yml` | Vault address/token and target app namespace defaults. |
| `roles/vault_secrets/tasks/main.yml` | Reads MinIO KV values from Vault and applies them as the app namespace Kubernetes Secret, suppressing secret output. |
| `roles/app_deploy/defaults/main.yml` | Helm chart path, namespace, local defaults, image repositories/tags, and image pull policy. |
| `roles/app_deploy/tasks/main.yml` | Runs `helm upgrade --install` with image and build metadata values. |
| `roles/elk/defaults/main.yml` | Elasticsearch/Kibana/Logstash version, namespace, heap, and storage settings. |
| `roles/elk/tasks/main.yml` | Creates the ELK namespace, checks legacy Elasticsearch PVC shape, renders manifests, and applies them. |
| `roles/elk/templates/elk.yaml.j2` | Renders Elasticsearch, Logstash, Kibana, Filebeat DaemonSet/config, services, PVC, RBAC, and namespace resources. |

## `infra/platform/`: Jenkins and Vault containers

| File | Purpose |
| --- | --- |
| `docker-compose.yml` | Runs Jenkins and development-mode Vault, persists Jenkins home, mounts Docker socket and Jenkins kubeconfig, and joins Jenkins to the kind network. |
| `Dockerfile.jenkins` | Extends Jenkins LTS with Docker, kubectl, Helm, kind, Vault CLI, uv, Ansible, and required collections. |
| `plugins.txt` | Jenkins plugin list for Git, Pipeline, GitHub, credentials, configuration, JUnit, timestamps, and workspace cleanup. |
| `kubeconfig-jenkins/config` (generated, ignored) | Internal kind cluster credentials mounted read-only into Jenkins; generated by the export script. |

## `infra/elk/`: observability configuration

| File | Purpose |
| --- | --- |
| `filebeat/filebeat.yml` | Filebeat container log input, Kubernetes metadata/JSON decoding, and Logstash output configuration. The Ansible template also embeds equivalent configuration. |
| `logstash/pipeline.conf` | Beats input, JSON and timestamp parsing, and daily Elasticsearch index output. |
| `kibana/dashboard.ndjson` | Kibana saved objects for the RiskForge Operations dashboard, imported by the dashboard script. |

## `tests/`, `loadtest/`, and `docs/`

| File | Purpose |
| --- | --- |
| `tests/test_core.py` | Tests core simulation, merging, analysis, sizing, and mathematical behavior. |
| `tests/test_api.py` | Tests Coordinator API request/response behavior and validation. |
| `tests/test_distributed.py` | Tests deterministic distribution/chunking and distributed execution behavior. |
| `tests/test_security_hygiene.py` | Tests repository secret-hygiene expectations. |
| `loadtest/locustfile.py` | Locust user/task definitions for load against `POST /jobs`; `make loadtest` supplies the host. |
| `docs/MANUAL_STEPS.md` | Step-by-step Linux/WSL2 setup and operation guide. |
| `docs/MANUAL_STEPS_mac.md` | macOS-specific setup and operation guide. |
| `docs/PROJECT_GUIDE.md` | Existing architecture and project/viva overview. |
| `docs/DEMO_SCRIPT.md` | Suggested live demonstration sequence. |
| `docs/how.md` | End-to-end explanation of application behavior, Docker, Kubernetes, DevOps, and operations. |
| `docs/file_explain.md` | This repository file-by-file map. |

## Generated and ignored files

These may exist on a developer machine but are not source files to share:

- `.env`: generated runtime values read by Compose and scripts.
- `config/project.yaml`: real local configuration and credentials copied from the example.
- `.venv/`, `.pytest_cache/`, `.ruff_cache/`, `__pycache__/`: local Python environment and caches.
- `infra/platform/kubeconfig-jenkins/`: generated cluster credentials for Jenkins.
- `infra/platform/jenkins_home` volume: Jenkins jobs and plugin state.
- `benchmark-results/`, logs, and `.riskforge-data/`: generated run output.

