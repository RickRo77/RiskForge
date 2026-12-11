# RiskForge development log

| Phase | State |
|---|---|
| 0 | done |
| 1 | done |
| 2 | done |
| 3 | done |
| 4 | done |
| 5 | done |

## Phase 0–5 Completion Summary

- **Finance & Simulation Core:** Added portfolio CSV (`amount`/`weight`) and historical prices CSV (`pandas`/`scipy`/`numpy`) calibration, correlated GBM and multivariate Student-t models, exact `bin_loss_sums` / overflow Expected Shortfall, multinomial bootstrap VaR CIs, per-asset risk contributions, and Matplotlib PNG histogram/convergence plots.
- **Distributed Runtime Pipeline:** Wired shared `MinioStorage` (with `FileStorage` fallback), stateless Coordinator -> Kubernetes `Indexed` Job wave execution -> Worker pod chunk slicing -> dedicated Analyzer FastAPI microservice (`docker/analyzer.Dockerfile`), plus missing-chunk fault recovery and fixed adaptive wave stopping.
- **Web UI & Exports:** Replaced minimal stub UI with interactive portfolio builder, CSV uploads, model/horizon/confidence controls, embedded histogram/convergence charts, and downloadable JSON/CSV reports.
- **OS-Independent DevOps & Security:** Updated `scripts/install_prereqs.sh`, `scripts/doctor.sh`, `scripts/seed_vault.sh`, `scripts/recreate.sh`, and `scripts/render_env.py` for macOS + Linux/WSL2; added `.dockerignore`, `requirements-worker.txt`, non-root `securityContext`, `scripts/check_secrets.sh`, multi-arch `Dockerfile.jenkins`, full 3-image + Vault + live job smoke-test `Jenkinsfile`, Helm `analyzer` + optional `ingress`, and importable Kibana `RiskForge Operations` dashboard (`infra/elk/kibana/dashboard.ndjson`).
