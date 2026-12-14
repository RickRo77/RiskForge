pipeline {
  agent any
  options {
    timestamps()
    disableConcurrentBuilds()
    skipDefaultCheckout(true)
  }
  environment {
    REGISTRY_MODE = "${env.REGISTRY_MODE ?: 'dockerhub'}"
    DOCKERHUB_REPO_PREFIX = "${env.DOCKERHUB_REPO_PREFIX ?: 'riskforge'}"
    VAULT_ADDR = "${env.VAULT_ADDR ?: 'http://vault:8200'}"
    CLUSTER_NAME = "${env.CLUSTER_NAME ?: 'riskforge'}"
  }

  stages {
    stage('Checkout') {
      steps {
        script {
          def checkoutInfo = checkout scm
          env.GIT_COMMIT = checkoutInfo.GIT_COMMIT ?: sh(script: 'git rev-parse HEAD', returnStdout: true).trim()
          env.IMAGE_TAG = "${env.GIT_COMMIT.take(7)}-${env.BUILD_NUMBER}"
        }
      }
    }

    stage('Preflight & Dependencies') {
      steps {
        sh '''#!/usr/bin/env bash
          set -euxo pipefail
          ./scripts/check_secrets.sh
          for cmd in docker kubectl helm vault ansible-playbook uv; do
            if ! command -v "$cmd" >/dev/null 2>&1; then
              echo "ERROR: required executable '$cmd' is missing from the Jenkins agent image." >&2
              exit 127
            fi
          done
          case "$REGISTRY_MODE" in
            dockerhub|kind-load) ;;
            *) echo "ERROR: REGISTRY_MODE must be dockerhub or kind-load (got '$REGISTRY_MODE')." >&2; exit 2 ;;
          esac
          kubectl config current-context
          kubectl get namespace riskforge >/dev/null
          uv venv --clear .venv
          uv pip install --python .venv/bin/python -r requirements.txt
        '''
      }
    }

    stage('Bootstrap platform services') {
      steps {
        sh '''#!/usr/bin/env bash
          set -euo pipefail
          mkdir -p /tmp/ansible-tmp
          ANSIBLE_LOCAL_TEMP=/tmp/ansible-tmp ANSIBLE_HOST_KEY_CHECKING=False \
            ansible-playbook -i localhost, infra/ansible/site.yml
        '''
      }
    }

    stage('Fetch secrets') {
      steps {
        script {
          withCredentials([
            string(credentialsId: 'VAULT_ROLE_ID', variable: 'VAULT_ROLE_ID'),
            string(credentialsId: 'VAULT_SECRET_ID', variable: 'VAULT_SECRET_ID')
          ]) {
            def dockerUser = sh(
              script: '''set +x
                login=$(vault write -format=json auth/approle/login role_id="$VAULT_ROLE_ID" secret_id="$VAULT_SECRET_ID")
                VAULT_TOKEN=$(echo "$login" | jq -r .auth.client_token)
                test -n "$VAULT_TOKEN" -a "$VAULT_TOKEN" != "null"
                export VAULT_TOKEN
                vault kv get -field=username secret/riskforge/dockerhub
              ''',
              returnStdout: true
            ).trim()
            env.DOCKERHUB_USERNAME = dockerUser
            env.IMAGE_PREFIX = "${dockerUser}/${env.DOCKERHUB_REPO_PREFIX}"
            echo "Vault AppRole login succeeded for ${dockerUser} (tokens masked)."
          }
        }
      }
    }

    stage('Lint') {
      steps {
        sh '.venv/bin/python -m ruff check .'
      }
    }

    stage('Tests') {
      steps {
        sh 'mkdir -p test-results && .venv/bin/python -m pytest -q --junitxml=test-results/junit.xml'
      }
    }

    stage('Build') {
      steps {
        sh '''#!/usr/bin/env bash
          set -euo pipefail
          docker build -f docker/coordinator.Dockerfile -t "${IMAGE_PREFIX}-coordinator:${IMAGE_TAG}" .
          docker build -f docker/worker.Dockerfile -t "${IMAGE_PREFIX}-worker:${IMAGE_TAG}" .
          docker build -f docker/analyzer.Dockerfile -t "${IMAGE_PREFIX}-analyzer:${IMAGE_TAG}" .
        '''
      }
    }

    stage('Push or Load') {
      steps {
        script {
          if (env.REGISTRY_MODE == 'dockerhub') {
            env.IMAGE_PULL_POLICY = 'Always'
            withCredentials([
              string(credentialsId: 'VAULT_ROLE_ID', variable: 'VAULT_ROLE_ID'),
              string(credentialsId: 'VAULT_SECRET_ID', variable: 'VAULT_SECRET_ID')
            ]) {
              sh '''set +x
                login=$(vault write -format=json auth/approle/login role_id="$VAULT_ROLE_ID" secret_id="$VAULT_SECRET_ID")
                VAULT_TOKEN=$(echo "$login" | jq -r .auth.client_token)
                export VAULT_TOKEN
                vault kv get -field=access_token secret/riskforge/dockerhub | docker login -u "$DOCKERHUB_USERNAME" --password-stdin
                docker push "${IMAGE_PREFIX}-coordinator:${IMAGE_TAG}"
                docker push "${IMAGE_PREFIX}-worker:${IMAGE_TAG}"
                docker push "${IMAGE_PREFIX}-analyzer:${IMAGE_TAG}"
              '''
            }
          } else {
            env.IMAGE_PULL_POLICY = 'IfNotPresent'
            sh '''#!/usr/bin/env bash
              set -euo pipefail
              kind load docker-image "${IMAGE_PREFIX}-coordinator:${IMAGE_TAG}" --name "$CLUSTER_NAME"
              kind load docker-image "${IMAGE_PREFIX}-worker:${IMAGE_TAG}" --name "$CLUSTER_NAME"
              kind load docker-image "${IMAGE_PREFIX}-analyzer:${IMAGE_TAG}" --name "$CLUSTER_NAME"
            '''
          }
        }
      }
    }

    stage('Deploy') {
      steps {
        script {
          withCredentials([
            string(credentialsId: 'VAULT_ROLE_ID', variable: 'VAULT_ROLE_ID'),
            string(credentialsId: 'VAULT_SECRET_ID', variable: 'VAULT_SECRET_ID')
          ]) {
            sh '''set +x
              login=$(vault write -format=json auth/approle/login role_id="$VAULT_ROLE_ID" secret_id="$VAULT_SECRET_ID")
              VAULT_TOKEN=$(echo "$login" | jq -r .auth.client_token)
              export VAULT_TOKEN
              ansible-playbook infra/ansible/deploy.yml \
                -e vault_addr="$VAULT_ADDR" \
                -e image_tag="$IMAGE_TAG" \
                -e image_pull_policy="$IMAGE_PULL_POLICY" \
                -e git_sha="${GIT_COMMIT:-dev}" \
                -e build_number="$BUILD_NUMBER" \
                -e coordinator_image_repository="${IMAGE_PREFIX}-coordinator" \
                -e worker_image_repository="${IMAGE_PREFIX}-worker" \
                -e analyzer_image_repository="${IMAGE_PREFIX}-analyzer"
            '''
          }
        }
      }
    }

    stage('Smoke test') {
      steps {
        sh '''#!/usr/bin/env bash
          set -euo pipefail
          kubectl -n riskforge rollout status deploy/minio --timeout=180s
          kubectl -n riskforge rollout status deploy/riskforge-coordinator --timeout=120s
          kubectl -n riskforge rollout status deploy/riskforge-analyzer --timeout=120s
          kubectl -n riskforge port-forward svc/riskforge-coordinator 18000:8000 >/tmp/pf.log 2>&1 &
          pf_pid=$!
          trap 'kill $pf_pid 2>/dev/null || true' EXIT
          sleep 3
          curl --fail -s http://127.0.0.1:18000/health
          curl --fail -s http://127.0.0.1:18000/version | jq -e --arg sha "$GIT_COMMIT" '.git_sha == $sha'
          job_resp=$(curl --fail -s -X POST http://127.0.0.1:18000/jobs \
            -H 'content-type: application/json' \
            -d '{"paths":1000000,"horizon_days":10,"model":"student_t","seed":42}')
          job_id=$(echo "$job_resp" | jq -r .job_id)
          test -n "$job_id" -a "$job_id" != "null"
          curl --fail -s "http://127.0.0.1:18000/jobs/${job_id}" | jq -e '.status == "completed" and .var_95 > 0'
        '''
      }
    }

    stage('Import Kibana dashboard') {
      steps {
        sh '''#!/usr/bin/env bash
          set -euo pipefail
          KIBANA_URL=http://localhost:30601 ./scripts/import_kibana_dashboard.sh \
            || echo 'WARNING: Kibana dashboard import failed; application deployment succeeded.'
        '''
      }
    }
  }

  post {
    always {
      junit allowEmptyResults: true, testResults: 'test-results/**/*.xml'
      archiveArtifacts allowEmptyArchive: true, artifacts: 'test-results/**'
    }
  }
}
