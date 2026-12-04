pipeline {
    agent none
    options { skipDefaultCheckout() }

    stages {
        stage('Test and analyze source') {
            agent { label 'windows' }
            steps {
                deleteDir()
                checkout scm
                bat 'python -m venv .venv'
                bat '.venv\\Scripts\\python.exe -m pip install -r requirements-quality.txt'
                bat '.venv\\Scripts\\python.exe -m pytest -q --cov --cov-report=xml:coverage.xml'
                script {
                    def scannerHome = tool 'SonarScanner'
                    withSonarQubeEnv('SonarQube') {
                        bat "\"${scannerHome}\\bin\\sonar-scanner.bat\""
                    }
                }
            }
            post {
                always {
                    archiveArtifacts artifacts: 'coverage.xml', allowEmptyArchive: true
                }
            }
        }

        stage('Check quality gate') {
            steps {
                timeout(time: 5, unit: 'MINUTES') {
                    waitForQualityGate abortPipeline: true
                }
            }
        }
    }
}
