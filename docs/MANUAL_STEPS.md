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

