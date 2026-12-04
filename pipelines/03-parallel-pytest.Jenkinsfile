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
        stage('Run two PyTest workers') {
            steps {
                bat '.venv\\Scripts\\python.exe -m pytest -n 2 --dist load -v tests/test_workflow.py tests/test_evaluate.py --junitxml=03-parallel-pytest.xml'
            }
        }
    }

    post {
        always {
            junit testResults: '03-parallel-pytest.xml', allowEmptyResults: true
        }
    }
}
