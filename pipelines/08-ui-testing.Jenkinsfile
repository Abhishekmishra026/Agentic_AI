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

        stage('Test claim review UI') {
            steps {
                bat '.venv\\Scripts\\python.exe -m pytest -v tests/browser_checks.py -k "not test_sit" --junitxml=ui-tests.xml'
            }
        }
    }

    post {
        always {
            junit testResults: 'ui-tests.xml', allowEmptyResults: true
        }
    }
}
