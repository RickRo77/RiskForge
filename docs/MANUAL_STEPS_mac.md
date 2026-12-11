# Manual steps (macOS)

This is the macOS equivalent of [MANUAL_STEPS.md](MANUAL_STEPS.md). Every command assumes **zsh** (the default macOS shell) or **bash** in Terminal/iTerm2.

## Phase 0 — prerequisites and accounts

Complete these steps once.

1. **Homebrew.** Install [Homebrew](https://brew.sh) if it is not already installed:

   ```zsh
   brew --version
   ```

   If missing, follow the installer command on `https://brew.sh`, then add Homebrew to your shell profile (`~/.zprofile`) as instructed by the installer.

   Expected result: `brew --version` prints the installed Homebrew version.

2. **Docker Desktop for Mac.** Install [Docker Desktop for Mac](https://www.docker.com/products/docker-desktop/) (Apple Silicon or Intel build matching your Mac), open it, and configure **Settings > Resources**:

   - **Memory:** at least `10 GB` (minimum `8 GB`)
   - **CPUs:** at least `4`
   - **Swap:** `2 GB`–`4 GB`
   - *(Apple Silicon only)* In **Settings > General**, enable **Use Rosetta for x86_64/amd64 emulation on Apple Silicon** so any `amd64`-only images run smoothly.

   Verify Docker is running and check `vm.max_map_count` inside Docker Desktop's Linux VM (needed by Elasticsearch):

   ```zsh
   docker ps
   docker run --rm alpine sysctl vm.max_map_count
   ```

   Expected result: `docker ps` succeeds without daemon errors, and `vm.max_map_count` is at least `262144` (modern Docker Desktop for Mac sets `262144` or higher by default). If it is lower, run:

   ```zsh
   docker run --rm --privileged alpine sysctl -w vm.max_map_count=262144
   ```

   If it fails, check Docker Desktop is running and paste the output of `docker ps` and `docker info`.

3. **CLI tools and existing `uv` `.venv`.** `scripts/install_prereqs.sh` is now OS-independent and supports macOS via Homebrew + `uv`. Since your repo already has `uv` and `.venv` (CPython 3.13) set up, you can either run:

   ```zsh
   ./scripts/install_prereqs.sh
   ```

   or install only the missing system CLI tools directly with Homebrew (`bash 5.x` is no longer strictly required because `scripts/seed_vault.sh` is Bash 3.2-compatible, though `brew install jq make kubectl kind helm hashicorp/tap/vault` covers everything):

   ```zsh
   brew install jq make kubectl kind helm hashicorp/tap/vault
   source .venv/bin/activate
   uv pip install -r requirements.txt ansible
   ansible-galaxy collection install kubernetes.core community.hashi_vault
   ```

   Verify the installed versions:

   ```zsh
   docker --version
   kubectl version --client
   kind version
   helm version
   vault version
   ansible --version
   uv --version
   python --version
   jq --version
   bash --version | head -n 1
   ```

   Expected result: every tool prints its version, `python --version` shows `3.13.x` from `.venv`, and `bash --version` shows version `5.x`.

4. **GitHub.** Create a public repository, clone it to a local folder (e.g. `~/Documents/GitHub/RiskForge`), and configure identity:

   ```zsh
   git config user.name "Your Name"
   git config user.email "you@example.com"
   ```

   Expected result: `git remote -v` shows the public repository URL.

5. **Docker Hub.** Create an account and a Read/Write/Delete access token. Keep repositories public. Do not paste the token into chat or tracked files.

   Expected result: credentials are available for the local config and later Vault seeding.

6. **ngrok (only when `webhook.mode` is `ngrok`).** Create an account, copy the authtoken, and claim a free static domain, then install ngrok:

   ```zsh
   brew install ngrok/ngrok/ngrok
   ngrok config add-authtoken <your-authtoken>
   ```

   Expected result: `ngrok version` prints the installed version and the static domain is ready for webhook setup.

7. **Project configuration.** Copy and fill the ignored config:

   ```zsh
   cp config/project.example.yaml config/project.yaml
   open -e config/project.yaml   # or use nano / vim / code
   ```

   Expected result: repo URL, Docker Hub credentials, and selected webhook values are filled locally.

8. **Doctor & secret hygiene checks.** Run:

   ```zsh
   make doctor
   make check-secrets
   ```

   `scripts/doctor.sh` automatically detects macOS and checks `vm.max_map_count` inside Docker Desktop's Linux VM (instead of Linux `/proc/sys/vm/max_map_count`). Confirm every check prints `OK` and `Doctor result: GREEN`.

## Phase 1 — local application check

Activate `.venv` and sync the remaining pinned application dependencies (such as `hvac` and `matplotlib`) with `uv`:

```zsh
source .venv/bin/activate
uv pip install -r requirements.txt
make test
make lint
```

*(Alternatively, without activating `.venv`, run `uv run pytest -q` and `uv run ruff check .`.)*

Expected result: `pytest` passes all tests and `ruff` reports no violations.

To run the local API after the checks:

```zsh
PYTHONPATH=src uv run uvicorn riskforge.coordinator.api:app --host 0.0.0.0 --port 8000
```

In a second terminal:

```zsh
curl http://localhost:8000/health
```

Expected result: returns `{"status":"ok"}`.

## Phase 2 — Jenkins, kind, and deployment

1. Create the external Docker network and start the local platform:

   ```zsh
   docker network create kind 2>/dev/null || true
   make platform-up
   ```

   Expected result: Jenkins is available at `http://localhost:8080` and Vault at `http://localhost:8200`.

   If it fails, inspect logs with:

   ```zsh
   docker compose -f infra/platform/docker-compose.yml logs --tail=80
   ```

2. Create the kind cluster and export its internal kubeconfig for Jenkins:

   ```zsh
   make bootstrap
   ./scripts/export_kubeconfig_for_jenkins.sh riskforge
   docker compose -f infra/platform/docker-compose.yml restart jenkins
   ```

   Expected result: `kubectl get nodes` shows the kind control-plane and workers, and Jenkins can use `/var/jenkins_home/.kube/config`.

3. Configure the public GitHub repository in Jenkins. In Jenkins (`http://localhost:8080`), open the generated job > **Configure > Build Triggers** and enable **GitHub hook trigger for GITScm polling**.

   If exposing local Jenkins with ngrok, run in a separate terminal:

   ```zsh
   ngrok http --url=<your-static-domain> 8080
   ```

   Add a GitHub webhook at **Repository > Settings > Webhooks > Add webhook** with payload URL `https://<ngrok-domain>/github-webhook/`, content type `application/json`, and **Just the push event**.

   Expected result: a test delivery shows a green tick and a push starts the pipeline.

4. Run the local deployment smoke test after image/build configuration is filled:

   ```zsh
   make deploy
   curl --fail http://localhost:30080/health
   curl --fail http://localhost:30080/version
   ```

   > **macOS note:** If `localhost:30080` is unreachable (for example, if the kind cluster was created without port mappings), forward the service in another terminal:
   > `kubectl -n riskforge port-forward svc/riskforge-coordinator 30080:8000`

   Expected result: health returns HTTP 200 and `/version` exposes the deployed build metadata.

## Phase 3 — ELK and Kibana dashboard

1. Apply the ELK role and wait for the components:

   ```zsh
   make bootstrap
   kubectl -n elk get pods -w
   ```

   Expected result: Elasticsearch, Logstash, Kibana, and one Filebeat pod per kind node become `Running` or `Ready`.

2. Submit several jobs through `http://localhost:30080/`, then check ingestion:

   ```zsh
   kubectl -n elk exec statefulset/elasticsearch -- curl -s 'localhost:9200/_cat/indices?v'
   ```

   Expected result: an index named `riskforge-logs-YYYY.MM.dd` exists and its document count increases.

3. Import the pre-built **RiskForge Operations** Kibana dashboard and Data View (`riskforge-logs-*`):

   ```zsh
   make kibana-import
   ```

   Open Kibana at `http://localhost:30601` (or run `kubectl -n elk port-forward svc/kibana 30601:5601` if needed), navigate to **Analytics > Dashboard > RiskForge Operations**, and inspect completed jobs, per-worker activity (`worker_done`), coordinator HTTP traffic (`http_request`), and errors.

## Phase 4 — Vault and HPA

1. Install Locust in the existing `.venv` with `uv`:

   ```zsh
   source .venv/bin/activate
   uv pip install locust
   locust --version
   ```

   Expected result: `locust --version` prints a version.

2. Seed Vault after filling `config/project.yaml` (ensure Homebrew Bash 5.x is active on `PATH` from Phase 0 Step 3):

   ```zsh
   make vault-seed
   ```

   Expected result: Vault reports successful KV writes and prints a role ID and secret ID. Add them to Jenkins as protected values named `VAULT_ROLE_ID` and `VAULT_SECRET_ID`; never commit or paste the secret ID.

3. Configure `VAULT_ADDR` (`http://vault:8200` on the Docker network, or `http://host.docker.internal:8200`), `VAULT_ROLE_ID`, and `VAULT_SECRET_ID` in Jenkins, then run a pipeline. Confirm the **Fetch secrets** stage succeeds without printing secret values.

4. Watch the HPA while running the load test (use three Terminal tabs/windows):

   ```zsh
   kubectl -n riskforge get hpa -w
   kubectl -n riskforge get pods -w
   make loadtest
   ```

   Expected result: coordinator replicas rise above 2 under CPU load and later fall back toward the minimum.

> **Image note:** The local MinIO deployment uses the `elestio/minio` public mirror because the historical `minio/minio` Docker Hub repository is unavailable in current Docker pulls. Production deployments should replace this with an organization-controlled, pinned registry image.

## Phase 5 — distributed simulation, benchmark, and final rehearsal

1. Run the deterministic tests and benchmark:

   ```zsh
   make test
   make lint
   make benchmark
   cat benchmark-results/benchmark.csv
   ```

   Expected result: tests and lint pass; `benchmark-results/benchmark.csv` and `benchmark-results/benchmark.png` (if `matplotlib` is installed) are created.

2. Recreate the project from scratch with `uv` (verification):

   ```zsh
   git clone <public-repository-url>
   cd RiskForge
   cp config/project.example.yaml config/project.yaml
   uv venv --python 3.13 .venv
   source .venv/bin/activate
   uv pip install -r requirements.txt ansible locust
   ansible-galaxy collection install kubernetes.core community.hashi_vault
   uv run pytest -q
   uv run ruff check .
   ```

   *(Note: `make recreate` uses `python3 -m venv` and `pip` instead of `uv`, so prefer the `uv` commands above on macOS, and remember the `/proc/sys/vm/max_map_count` macOS caveat if running `make doctor`.)*

3. Rehearse [DEMO_SCRIPT.md](DEMO_SCRIPT.md) once. Keep these fallbacks ready: `kubectl port-forward` if NodePorts are not directly reachable, Elasticsearch index output instead of Kibana, `kubectl top` instead of a visible HPA jump, and local `kind load docker-image` (`registry_mode: kind-load`) if Docker Hub is rate-limited.
