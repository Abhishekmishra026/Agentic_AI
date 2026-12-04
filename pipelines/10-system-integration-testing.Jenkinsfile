pipeline {
    agent { label 'windows' }
    options { skipDefaultCheckout() }

    stages {
        stage('Checkout and install browser tools') {
            steps {
                deleteDir()
                checkout scm
                bat 'python -m venv .venv'
                bat '.venv\\Scripts\\python.exe -m pip install -r requirements-ui.txt'
                bat '.venv\\Scripts\\python.exe -m playwright install chromium'
            }
        }

        stage('Verify UI, API and database together') {
            steps {
                bat '.venv\\Scripts\\python.exe -m pytest -v tests/browser_checks.py::test_sit_claim_report_survives_api_restart --junitxml=sit-tests.xml'
            }
        }
    }

    post {
        always {
            junit testResults: 'sit-tests.xml', allowEmptyResults: true
        }
    }
}
