# RiskForge

RiskForge is a distributed Monte Carlo Value-at-Risk (VaR) and Expected Shortfall platform for the CSE 816 Software Production Engineering final project.

## Highlights

- **Quantitative Risk Engine:** Correlated Geometric Brownian Motion (GBM) and multivariate Student-t (fat-tailed) models with Cholesky decomposition, fixed-edge histogram merging, bootstrap VaR confidence intervals, per-asset risk contributions, and adaptive wave stopping.
- **User-Configurable Inputs & Report UI:** Web form & CSV uploads for portfolio holdings (`amount` or `weight`) and historical prices (estimating mean returns, volatilities, and correlation matrix), plus downloadable JSON/CSV reports and Matplotlib histogram/convergence charts.
- **Distributed Architecture:** FastAPI **Coordinator**, stateless **Worker** pods (Kubernetes `Indexed` Jobs), **Analyzer** microservice, and **MinIO** object storage.
- **DevOps Factory:** Multi-arch Jenkins pipeline, HashiCorp Vault AppRole secret injection, Helm + HPA + zero-downtime RollingUpdate, Ansible roles, ELK structured JSON logging with an importable Kibana **RiskForge Operations** dashboard, Locust load testing, and OS-independent scripts for **macOS** and **Linux/WSL2**.

## Quick Start

- **macOS:** Follow [docs/MANUAL_STEPS_mac.md](docs/MANUAL_STEPS_mac.md)
- **Linux / WSL2:** Follow [docs/MANUAL_STEPS.md](docs/MANUAL_STEPS.md)
- **Architecture & Viva Guide:** Read [docs/PROJECT_GUIDE.md](docs/PROJECT_GUIDE.md)
- **Live Demo Script:** Follow [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)
