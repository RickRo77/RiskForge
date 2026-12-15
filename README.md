# RiskForge

RiskForge is a portfolio risk analysis application for estimating Value at Risk (VaR) and Expected Shortfall (ES) with Monte Carlo simulations. Submit a portfolio through the web interface or API, choose simulation settings, and review or download the resulting report.

## Technology stack

| Technology | Used for |
| --- | --- |
| 🐍 **Python** | Application services, simulation, and analysis |
| ⚡ **FastAPI** | Web interface and HTTP API |
| 🐳 **Docker** | Building and running application and platform containers |
| ☸️ **Kubernetes** | Running the application locally in a kind cluster |
| ⛵ **Helm** | Application deployment configuration |
| 🔧 **Jenkins** | Continuous integration and deployment pipeline |
| 🔐 **HashiCorp Vault** | Development secrets and pipeline credentials |
| 🪣 **MinIO** | S3-compatible object storage |
| 📈 **Elasticsearch, Logstash, Kibana (ELK)** | Log collection and viewing |
| 🛠️ **Ansible** | Platform setup and application deployment automation |
| 🧮 **NumPy, SciPy, pandas, Matplotlib** | Numerical analysis, data handling, and charts |
| 🧪 **pytest, Ruff, Locust** | Tests, linting, and load testing |

## Requirements

- macOS or Linux (including WSL2)
- Docker with its daemon running
- Git
- Python 3.12 or newer
- `make`
- `jq`, `kubectl`, `kind`, `helm`, and the HashiCorp Vault CLI

On macOS or Linux, `scripts/install_prereqs.sh` can install the supported host tools and Python dependencies. It may require Homebrew on macOS or `sudo` on Linux. Start Docker before proceeding.

```bash
./scripts/install_prereqs.sh
make doctor
```

## Install and start

1. Clone the repository and enter the project directory:

   ```bash
   git clone <repository-url>
   cd RiskForge
   ```

2. Create the local project configuration and edit it:

   ```bash
   cp config/project.example.yaml config/project.yaml
   ```

   The default registry mode is `dockerhub`. Set your Docker Hub username and access token under `dockerhub` in `config/project.yaml`. To build and load images directly into kind instead, set `registry_mode` to `kind-load`; Docker Hub credentials are then not needed.

3. Install Python dependencies and build the images:

   ```bash
   make setup
   ```

   Setup runs the test and lint checks by default. To skip those checks, use `make setup SKIP_TESTS=1`.

4. Start the local services and application:

   ```bash
   make start
   ```

5. Open the application at **http://localhost:30080**.

The first startup can take several minutes while the local cluster and services are prepared. A generated `.env` file holds local settings and credentials; keep it private.

To stop the running services, use `make stop`. To start them again later, run `make start`.

## Useful addresses

| Service | Address |
| --- | --- |
| RiskForge application | [http://localhost:30080](http://localhost:30080) |
| Kibana | [http://localhost:30601](http://localhost:30601) |
| MinIO console | [http://localhost:30901](http://localhost:30901) |
| Jenkins | [http://localhost:8080](http://localhost:8080) |
| Vault | [http://localhost:8200](http://localhost:8200) |

## Directory structure

```text
.
├── charts/          Kubernetes Helm chart for the application
├── config/          Example and local project configuration
├── docker/          Application Dockerfiles and local Compose stack
├── infra/
│   ├── ansible/     Cluster setup and deployment automation
│   ├── elk/         Log collection and Kibana dashboard configuration
│   └── platform/    Jenkins and Vault container setup
├── loadtest/        Locust load test definitions
├── scripts/         Setup, start, stop, and maintenance commands
├── src/riskforge/   RiskForge application source
└── tests/           Automated test suite
```

## Local development

Install the Python dependencies into a virtual environment and run the checks:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
python -m ruff check .
```

The `make up-local` target starts the coordinator, analyzer, and MinIO using Docker Compose for local application development.
