pipeline {
  agent any
  options { timestamps(); disableConcurrentBuilds(); skipDefaultCheckout(true) }
  environment {
    IMAGE_PREFIX = "${DOCKERHUB_USERNAME}/${DOCKERHUB_REPO_PREFIX}"
    IMAGE_TAG = "${env.GIT_COMMIT.take(7)}-${env.BUILD_NUMBER}"
  }
  stages {
    stage('Checkout') { steps { checkout scm } }
    stage('Fetch secrets') {
      steps {
        sh '''set +x
          test -n "$VAULT_ADDR" -a -n "$VAULT_ROLE_ID" -a -n "$VAULT_SECRET_ID"
          login=$(vault write -format=json auth/approle/login role_id="$VAULT_ROLE_ID" secret_id="$VAULT_SECRET_ID")
          export VAULT_TOKEN=$(echo "$login" | jq -r .auth.client_token)
          test "$VAULT_TOKEN" != "null"
          export DOCKERHUB_USERNAME=$(vault kv get -field=username secret/riskforge/dockerhub)
          export DOCKERHUB_TOKEN=$(vault kv get -field=access_token secret/riskforge/dockerhub)
          echo 'Vault login succeeded; secret values are not printed.'
        '''
      }
    }
    stage('Lint') { steps { sh 'python3 -m ruff check .' } }
    stage('Tests') { steps { sh 'python3 -m pytest -q' } }
    stage('Build') { steps { sh 'docker build -f docker/coordinator.Dockerfile -t "$IMAGE_PREFIX-coordinator:$IMAGE_TAG" .' ; sh 'docker build -f docker/worker.Dockerfile -t "$IMAGE_PREFIX-worker:$IMAGE_TAG" .' } }
    stage('Push') {
      when { expression { env.REGISTRY_MODE == 'dockerhub' } }
      steps { sh 'echo "$DOCKERHUB_TOKEN" | docker login -u "$DOCKERHUB_USERNAME" --password-stdin'; sh 'docker push "$IMAGE_PREFIX-coordinator:$IMAGE_TAG"'; sh 'docker push "$IMAGE_PREFIX-worker:$IMAGE_TAG"' }
    }
    stage('Deploy') { steps { sh 'ansible-playbook infra/ansible/deploy.yml -e image_tag="$IMAGE_TAG" -e git_sha="$GIT_COMMIT"' } }
    stage('Smoke test') { steps { sh 'curl --fail http://localhost:30080/health'; sh 'curl --fail http://localhost:30080/version' } }
  }
  post { always { junit allowEmptyResults: true, testResults: 'test-results/**/*.xml'; archiveArtifacts allowEmptyArchive: true, artifacts: 'test-results/**' } }
}

