# RiskForge

RiskForge is a distributed Monte Carlo Value-at-Risk (VaR) and Expected Shortfall platform for the CSE 816 Software Production Engineering final project.

## Highlights

- **Quantitative Risk Engine:** Correlated Geometric Brownian Motion (GBM) and multivariate Student-t (fat-tailed) models with Cholesky decomposition, fixed-edge histogram merging, bootstrap VaR confidence intervals, per-asset risk contributions, and adaptive wave stopping.
- **User-Configurable Inputs & Report UI:** Web form & CSV uploads for portfolio holdings (`amount` or `weight`) and historical prices (estimating mean returns, volatilities, and correlation matrix), plus downloadable JSON/CSV reports and Matplotlib histogram/convergence charts.
- **Distributed Architecture:** FastAPI **Coordinator**, stateless **Worker** pods (Kubernetes `Indexed` Jobs), **Analyzer** microservice, and **MinIO** object storage.
- **DevOps Factory:** Multi-arch Jenkins pipeline, HashiCorp Vault AppRole secret injection, Helm + HPA + zero-downtime RollingUpdate, Ansible roles, ELK structured JSON logging with an importable Kibana **RiskForge Operations** dashboard, Locust load testing, and OS-independent scripts for **macOS** and **Linux/WSL2**.

## Quick Start

- Run `make setup` once to install project dependencies and build the local images. With `REGISTRY_MODE=dockerhub` in `.env`, it also pushes the coordinator, worker, and analyzer images to Docker Hub. It does not start services.
- Run `make start` to create or resume the project services.
- Run `make stop` when finished. It stops RiskForge host processes, removes both Compose stacks' service containers, and stops the kind node containers (therefore all pods), while keeping images, cluster state, and Docker volumes for the next `make start`.

The app and its Indexed Jobs run inside the kind Kubernetes cluster, so Docker Compose alone cannot start the full stack. The Make targets coordinate kind, Kubernetes, and the Jenkins/Vault Compose services.

- **macOS:** Follow [docs/MANUAL_STEPS_mac.md](docs/MANUAL_STEPS_mac.md)
- **Linux / WSL2:** Follow [docs/MANUAL_STEPS.md](docs/MANUAL_STEPS.md)
- **Architecture & Viva Guide:** Read [docs/PROJECT_GUIDE.md](docs/PROJECT_GUIDE.md)
- **Live Demo Script:** Follow [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)
