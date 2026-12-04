pipeline {
    agent { label 'windows' }
    options { skipDefaultCheckout() }

    stages {
        stage('Checkout candidate') {
            steps {
                deleteDir()
                checkout scm
                bat 'git rev-parse HEAD > candidate-commit.txt'
                bat 'python -m venv .venv'
                bat '.venv\\Scripts\\python.exe -m pip install -r requirements-quality.txt'
            }
        }

        stage('Regression and API checks') {
            steps {
                bat '.venv\\Scripts\\python.exe -m pytest -n 2 --dist load -v --junitxml=release-tests.xml --cov --cov-report=xml:coverage.xml'
            }
        }

        stage('Eval quality gate') {
            steps {
                bat '.venv\\Scripts\\python.exe -m claims.evaluate --report release-evals.json --min-pass-rate 0.90'
            }
        }

        stage('Defensive source scan') {
            steps {
                bat '.venv\\Scripts\\python.exe -m bandit -r claims -f json -o release-security.json --exit-zero'
                bat '.venv\\Scripts\\python.exe -m bandit -r claims -lll'
            }
        }

        stage('SonarQube analysis') {
            steps {
                script {
                    def scannerHome = tool 'SonarScanner'
                    withSonarQubeEnv('SonarQube') {
                        bat "call \"${scannerHome}\\bin\\sonar-scanner.bat\""
                    }
                }
            }
        }

        stage('SonarQube quality gate') {
            steps {
                timeout(time: 5, unit: 'MINUTES') {
                    waitForQualityGate abortPipeline: true
                }
            }
        }

        stage('Package verified candidate') {
            steps {
                bat 'git archive --format=zip --prefix=multi-agent-claims/ --output=release-candidate.zip HEAD'
                archiveArtifacts artifacts: 'release-candidate.zip', fingerprint: true
            }
        }
    }

    post {
        always {
            junit testResults: 'release-tests.xml', allowEmptyResults: true
            archiveArtifacts artifacts: 'candidate-commit.txt,release-evals.json,release-security.json,coverage.xml',
                             allowEmptyArchive: true
        }
    }
}
