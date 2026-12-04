pipeline {
    agent { label 'windows' }
    options { skipDefaultCheckout() }

    stages {
        stage('Checkout') {
            steps {
                deleteDir()
                checkout scm
            }
        }
        stage('Install test dependencies') {
            steps {
                bat 'python -m venv .venv'
                bat '.venv\\Scripts\\python.exe -m pip install -r requirements-test.txt'
            }
        }
        stage('Test agent handoffs') {
            steps {
                bat '.venv\\Scripts\\python.exe -m pytest -v tests/test_workflow.py --junitxml=01-agent-integration.xml'
            }
        }
    }

    post {
        always {
            junit testResults: '01-agent-integration.xml', allowEmptyResults: true
        }
    }
}
