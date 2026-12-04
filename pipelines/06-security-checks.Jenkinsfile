pipeline {
    agent { label 'windows' }
    options { skipDefaultCheckout() }

    stages {
        stage('Checkout and install tools') {
            steps {
                deleteDir()
                checkout scm
                bat 'python -m venv .venv'
                bat '.venv\\Scripts\\python.exe -m pip install -r requirements-quality.txt'
            }
        }

        stage('Check API error handling') {
            steps {
                bat '.venv\\Scripts\\python.exe -m pytest -v tests/test_api.py --junitxml=security-api.xml'
            }
        }

        stage('Scan Python source') {
            steps {
                bat '.venv\\Scripts\\python.exe -m bandit -r claims -f json -o bandit-report.json --exit-zero'
                bat '.venv\\Scripts\\python.exe -m bandit -r claims -lll'
            }
        }
    }

    post {
        always {
            junit testResults: 'security-api.xml', allowEmptyResults: true
            archiveArtifacts artifacts: 'bandit-report.json', allowEmptyArchive: true
        }
    }
}
