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
        stage('Test HTTP responses') {
            steps {
                bat '.venv\\Scripts\\python.exe -m pytest -v tests/test_api.py --junitxml=04-api-testing.xml'
            }
        }
    }

    post {
        always {
            junit testResults: '04-api-testing.xml', allowEmptyResults: true
        }
    }
}
