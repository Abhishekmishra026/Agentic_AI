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
        stage('Test database persistence') {
            steps {
                bat '.venv\\Scripts\\python.exe -m pytest -v tests/test_storage.py --junitxml=09-database-testing.xml'
            }
        }
    }

    post {
        always {
            junit testResults: '09-database-testing.xml', allowEmptyResults: true
        }
    }
}
