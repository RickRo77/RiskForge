.PHONY: doctor install-prereqs render-env recreate test lint up-local platform-up platform-down bootstrap deploy vault-seed loadtest benchmark status demo-up demo-down

PYTHON ?= python3

doctor:
	./scripts/doctor.sh

install-prereqs:
	./scripts/install_prereqs.sh

recreate:
	./scripts/recreate.sh

render-env:
	python3 scripts/render_env.py

test:
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m ruff check .

up-local:
	docker compose -f docker/docker-compose.yml up --build

platform-up:
	-docker network create kind
	docker compose -f infra/platform/docker-compose.yml up -d --build

platform-down:
	docker compose -f infra/platform/docker-compose.yml down

bootstrap:
	ansible-playbook infra/ansible/site.yml

deploy:
	ansible-playbook infra/ansible/deploy.yml

status:
	kubectl get pods -A

vault-seed:
	./scripts/seed_vault.sh

loadtest:
	locust -f loadtest/locustfile.py --host http://localhost:30080

benchmark:
	$(PYTHON) scripts/benchmark.py

demo-up demo-down:
	@echo "Target '$@' is documented in docs/DEMO_SCRIPT.md."

