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
	docker compose -f infra/platform/docker-compose.yml up -d --build

platform-down:
	docker compose -f infra/platform/docker-compose.yml down

bootstrap:
	ansible-playbook infra/ansible/site.yml

deploy:
	ansible-playbook infra/ansible/deploy.yml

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
