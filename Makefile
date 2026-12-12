.PHONY: setup start stop doctor install-prereqs render-env recreate test lint check-secrets up-local platform-up platform-down bootstrap deploy vault-seed kibana-import loadtest benchmark status demo-up demo-down

# Install dependencies, build local images, and push app images when REGISTRY=dockerhub.
setup:
	@chmod +x ./scripts/setup.sh
	REGISTRY=$(REGISTRY) SKIP_TESTS=$(or $(SKIP_TESTS),0) ./scripts/setup.sh

# Start or resume the platform and RiskForge using the prepared local images.
start:
	@chmod +x ./scripts/start.sh
	REGISTRY=$(REGISTRY) CLUSTER_NAME=$(or $(CLUSTER_NAME),riskforge) SKIP_ELK=$(or $(SKIP_ELK),0) ./scripts/start.sh

# Stop project processes, Compose services, and kind pods while preserving state.
stop:
	@chmod +x ./scripts/stop.sh
	CLUSTER_NAME=$(or $(CLUSTER_NAME),riskforge) ./scripts/stop.sh

PYTHON ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python3; fi)

doctor:
	./scripts/doctor.sh

install-prereqs:
	./scripts/install_prereqs.sh

recreate:
	./scripts/recreate.sh

render-env:
	$(PYTHON) scripts/render_env.py

check-secrets:
	./scripts/check_secrets.sh

test:
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m ruff check .

up-local:
	docker compose -f docker/docker-compose.yml up --build

platform-up:
	-docker network create kind 2>/dev/null || true
	docker compose -f infra/platform/docker-compose.yml up -d --build --force-recreate jenkins
	@vault_id=$$(docker compose -f infra/platform/docker-compose.yml ps -q vault); \
	if [ -n "$$vault_id" ]; then \
	  network_info=$$(docker inspect --format '{{json .NetworkSettings.Networks.kind}}' "$$vault_id"); \
	  if [ "$$network_info" = "null" ]; then docker network connect --alias vault kind "$$vault_id"; fi; \
	fi

platform-down:
	docker compose -f infra/platform/docker-compose.yml down

bootstrap:
	ansible-playbook infra/ansible/site.yml

deploy:
	@set -a; \
	if [ -f .env ]; then . ./.env; fi; \
	set +a; \
	VAULT_ADDR="$${VAULT_ADDR_HOST:-$${VAULT_ADDR:-http://127.0.0.1:$${VAULT_HOST_PORT:-8200}}}"; \
	VAULT_TOKEN="$${VAULT_TOKEN:-$${VAULT_ROOT_TOKEN:-riskforge-dev-token}}"; \
	IMAGE_PREFIX="$${DOCKERHUB_USERNAME:-riskforge}/$${DOCKERHUB_REPO_PREFIX:-riskforge}"; \
	IMAGE_TAG="$${IMAGE_TAG:-$(or $(IMAGE_TAG),local)}"; \
	export VAULT_ADDR VAULT_TOKEN; \
	mkdir -p /tmp/ansible-tmp; \
	ANSIBLE_LOCAL_TEMP=/tmp/ansible-tmp ANSIBLE_HOST_KEY_CHECKING=False \
	ansible-playbook infra/ansible/deploy.yml \
	  -e "vault_addr=$$VAULT_ADDR" \
	  -e "image_tag=$$IMAGE_TAG" \
	  -e "coordinator_image_repository=$$IMAGE_PREFIX-coordinator" \
	  -e "worker_image_repository=$$IMAGE_PREFIX-worker" \
	  -e "analyzer_image_repository=$$IMAGE_PREFIX-analyzer"

vault-seed:
	./scripts/seed_vault.sh

kibana-import:
	./scripts/import_kibana_dashboard.sh

loadtest:
	$(PYTHON) -m locust -f loadtest/locustfile.py --host http://localhost:30080

benchmark:
	$(PYTHON) scripts/benchmark.py

status:
	kubectl get pods -A

demo-up demo-down:
	@echo "Target '$@' is documented in docs/DEMO_SCRIPT.md."
