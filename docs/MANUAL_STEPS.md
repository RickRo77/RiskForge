# Manual steps

## Phase 0 — prerequisites and accounts

Complete these steps once. The agent does not install tools, create accounts, or call remote services.

1. **WSL2 and memory.** Use Ubuntu 22.04/24.04 and keep this repository in the Linux filesystem, not under `/mnt/c`. In Windows, create `C:\Users\<you>\.wslconfig` with:

   ```ini
   [wsl2]
   memory=10GB
   processors=4
   swap=4GB
   kernelCommandLine = sysctl.vm.max_map_count=262144
   ```

   Adjust sizes to the machine, then run `wsl --shutdown` from PowerShell and reopen Ubuntu.

   Expected result: `pwd` is not under `/mnt/c`, and `cat /proc/sys/vm/max_map_count` is at least `262144`.

   If it fails, paste me: the output of `pwd` and `cat /proc/sys/vm/max_map_count`.

2. **Docker Desktop.** Install Docker Desktop, enable the WSL2 engine, then Settings > Resources > WSL Integration > enable the Ubuntu distro.

   Run `docker ps`.

   Expected result: Docker responds without a daemon or permission error.

   If it fails, paste me: the output of `docker ps`.

3. **Tools.** Review and run:

   ```bash
   make install-prereqs
   ```

   The script creates a Python 3.12.3 virtual environment, installs `ansible`, `pytest`, and `ruff` with pip, installs `kubernetes.core` and `community.hashi_vault` with `ansible-galaxy`, and installs Kind v0.30.0 and Helm when they are missing. Install `kubectl` and the Vault CLI using their official Ubuntu instructions if absent.

   Expected result: `kubectl`, `kind`, `helm`, `vault`, `ansible`, Python 3.12.3, `jq`, and `make` print versions.

   If it fails, paste me: the failing command and its complete output.

   If `vault version` is missing on Ubuntu, install the Vault CLI from HashiCorp's repository:

   ```bash
   sudo apt-get update
   sudo apt-get install -y gpg lsb-release wget
   wget -O- https://apt.releases.hashicorp.com/gpg | gpg --dearmor | sudo tee /usr/share/keyrings/hashicorp-archive-keyring.gpg >/dev/null
   echo "deb [signed-by=/usr/share/keyrings/hashicorp-archive-keyring.gpg] https://apt.releases.hashicorp.com $(. /etc/os-release && echo \"$VERSION_CODENAME\") main" | sudo tee /etc/apt/sources.list.d/hashicorp.list
   sudo apt-get update
   sudo apt-get install -y vault
   vault version
   ```

   Expected result: `vault version` prints the installed CLI version.

   If it fails, paste me: the command that failed and its complete output.

4. **GitHub.** Create a public repository, clone it inside WSL, and configure identity:

   ```bash
   git config user.name "Your Name"
   git config user.email "you@example.com"
   ```

   Expected result: `git remote -v` shows the public repository URL.

   If it fails, paste me: `git remote -v` and the exact git error.

5. **Docker Hub.** Create an account and a Read/Write/Delete access token. Keep repositories public. Do not paste the token into chat or tracked files.

   Expected result: credentials are available for the local config and later Vault seeding.

   If it fails, paste me: the Docker Hub error with tokens redacted.

6. **ngrok (only when `webhook.mode` is `ngrok`).** Create an account, copy the authtoken, and claim a free static domain.

   Expected result: the token and static domain are available for the platform compose file.

   If it fails, paste me: the ngrok output with tokens redacted.

7. **Project configuration.** Copy and fill the ignored config:

   ```bash
   cp config/project.example.yaml config/project.yaml
   "$EDITOR" config/project.yaml
   ```

   Expected result: repo URL, Docker Hub credentials, and selected webhook values are filled locally.

   If it fails, paste me: the config with passwords/tokens replaced by `REDACTED`.

8. **Doctor.** Run `make doctor`.

   Expected result: every check is `OK` and the final line is `Doctor result: GREEN`.

   If it fails, paste me: the complete output of `make doctor`, with secrets redacted.

## Phase 1 — local application check

After Phase 0 is green, activate the project environment and install the pinned application dependencies:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
make test
make lint
```

Expected result: pytest passes all tests and Ruff reports no violations.

If it fails, paste me: the complete output of the first failing command.

To run the local API after the checks:

```bash
PYTHONPATH=src uvicorn riskforge.coordinator.api:app --host 0.0.0.0 --port 8000
```

Expected result: `curl http://localhost:8000/health` returns `{"status":"ok"}`.

If it fails, paste me: the uvicorn startup output and the curl response.

## Phase 2 — Jenkins, kind, and deployment

1. Create the external Docker network and start the local platform:

   ```bash
   docker network create kind 2>/dev/null || true
   make platform-up
   ```

   Expected result: Jenkins is available at `http://localhost:8080` and Vault at `http://localhost:8200`.

   If it fails, paste me: `docker compose -f infra/platform/docker-compose.yml logs --tail=80`.

2. Create the kind cluster and export its internal kubeconfig for Jenkins:

   ```bash
   make bootstrap
   ./scripts/export_kubeconfig_for_jenkins.sh riskforge
   docker compose -f infra/platform/docker-compose.yml restart jenkins
   ```

   Expected result: `kubectl get nodes` shows the kind control-plane and workers, and Jenkins can use `/var/jenkins_home/.kube/config`.

   If it fails, paste me: `kind get clusters`, `kubectl get nodes -o wide`, and the Jenkins container log.

3. Configure the public GitHub repository in Jenkins. In Jenkins, open the generated job > Configure > Build Triggers and enable **GitHub hook trigger for GITScm polling**. Add a GitHub webhook at Repository > Settings > Webhooks > Add webhook with payload URL `https://<ngrok-domain>/github-webhook/`, content type `application/json`, and **Just the push event**.

   Expected result: a test delivery shows a green tick and a push starts the pipeline.

   If it fails, paste me: the GitHub Recent Deliveries error and the Jenkins job console output, with tokens redacted.

4. Run the local deployment smoke test after the image/build configuration is filled:

   ```bash
   make deploy
   curl --fail http://localhost:30080/health
   curl --fail http://localhost:30080/version
   ```

   Expected result: health returns HTTP 200 and the version endpoint exposes the deployed build metadata.

   If it fails, paste me: `kubectl get pods -n riskforge -o wide`, `kubectl describe deploy -n riskforge riskforge-coordinator`, and the coordinator pod logs.

## Phase 3 — ELK and Kibana dashboard

1. Apply the ELK role and wait for the components:

   ```bash
   make bootstrap
   kubectl -n elk get pods -w
   ```

   Expected result: Elasticsearch, Logstash, Kibana, and one Filebeat pod per kind node become `Running` or `Ready`.

   If it fails, paste me: `kubectl -n elk get pods -o wide`, `kubectl -n elk logs statefulset/elasticsearch --tail=30`, `kubectl -n elk logs deploy/logstash --tail=30`, and `kubectl -n elk logs ds/filebeat --tail=30`.

2. Submit several jobs through `http://localhost:30080/`, then check ingestion:

   ```bash
   kubectl -n elk exec statefulset/elasticsearch -- curl -s 'localhost:9200/_cat/indices?v'
   ```

   Expected result: an index named `riskforge-logs-YYYY.MM.dd` exists and its document count increases.

   If it fails, paste me: the command output plus the Filebeat and Logstash logs from step 1.

3. Open Kibana at `http://localhost:30601`. Go to **Stack Management > Data Views > Create data view**. Set the name/index pattern to `riskforge-logs-*`, choose `@timestamp` as the timestamp field, and save.

4. Go to **Analytics > Dashboard > Create dashboard**. Add these panels and save the dashboard as **RiskForge Operations**:

   - **Jobs over time:** Lens, vertical bar; count records, horizontal axis `@timestamp` date histogram; KQL `event: "job_completed"`.
   - **Local vs distributed:** Lens, pie/donut; slice by `mode`, count records; KQL `event: "job_completed"`.
   - **Average duration by mode:** Lens, bar; vertical metric average of `duration_ms`, horizontal axis `mode`; KQL `event: "job_completed"`.
   - **Workers per job:** Lens data table; rows `job_id`, metric max of `workers`; KQL `event: "job_completed"`.
   - **Per-worker load:** Lens bar; vertical metric sum of `paths`, horizontal axis `worker_index` (or `pod`); KQL `event: "worker_done"`.
   - **Errors:** Lens metric or bar; count records; KQL `level: "error" or event: "job_failed"`.
   - **Requests per coordinator pod:** Lens bar; count records, horizontal axis `pod`; KQL `event: "http_request"`.

   Optional backup: **Stack Management > Saved Objects > Export**, select the RiskForge Operations dashboard, and save the downloaded file as `infra/elk/kibana/riskforge.ndjson` locally. Do not commit it unless you intentionally want a dashboard backup.

## Phase 4 — Vault and HPA

1. Install Locust in the project environment:

   ```bash
   python -m pip install locust
   ```

   Expected result: `locust --version` prints a version.

   If it fails, paste me: the complete pip error.

2. Seed Vault after filling `config/project.yaml`:

   ```bash
   make vault-seed
   ```

   Expected result: Vault reports successful KV writes and prints a role ID and secret ID. Add them to Jenkins as protected values named `VAULT_ROLE_ID` and `VAULT_SECRET_ID`; never commit or paste the secret ID.

   If it fails, paste me: `vault status` and the redacted output of `make vault-seed`.

3. Configure `VAULT_ADDR`, `VAULT_ROLE_ID`, and `VAULT_SECRET_ID` in Jenkins, then run a pipeline. Confirm the **Fetch secrets** stage succeeds without printing secret values.

   Expected result: the pipeline reaches Lint with masked credentials.

   If it fails, paste me: the failing Jenkins stage console output with secrets redacted.

4. Watch the HPA while running the load test:

   ```bash
   kubectl -n riskforge get hpa -w
   kubectl -n riskforge get pods -w
   make loadtest
   ```

   Expected result: coordinator replicas rise above 2 under CPU load and later fall back toward the minimum.

   If it fails, paste me: `kubectl -n riskforge get hpa`, `kubectl -n riskforge describe hpa riskforge-coordinator`, and the load-test output.

The local MinIO deployment uses the available `elestio/minio` public mirror because the historical `minio/minio` Docker Hub repository is unavailable in current Docker pulls. Production deployments should replace this with an organization-controlled, pinned registry image.

## Phase 5 — distributed simulation, benchmark, and final rehearsal

1. Run the deterministic tests and benchmark:

   ```bash
   make test
   make lint
   make benchmark
   cat benchmark-results/benchmark.csv
   ```

   Expected result: tests and lint pass; the benchmark CSV is created. If matplotlib is installed, `benchmark-results/benchmark.png` is also created.

   If it fails, paste me: the first failing command and its complete output.

2. Submit a large job and inspect the wave/convergence fields in its report. For a cluster demonstration, inspect the generated Indexed Job definition from `riskforge.coordinator.k8s_jobs`; each completion has a stable index and completed Jobs have a 300-second TTL.

3. Recreate the project on another team member’s machine:

   ```bash
   git clone <public-repository-url>
   cd RiskForge
   cp config/project.example.yaml config/project.yaml
   make recreate
   make doctor
   ```

   Expected result: the same pinned Python dependencies, tests, and lint checks pass. Teammates fill their own ignored config and never copy tokens from Git.

4. Rehearse `docs/DEMO_SCRIPT.md` once. Keep these fallbacks ready: Elasticsearch index output instead of Kibana, `kubectl top` instead of a visible HPA jump, and local kind-loaded images if Docker Hub is rate-limited.

