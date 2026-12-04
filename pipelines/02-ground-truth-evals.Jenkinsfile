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
        stage('Score ground-truth cases') {
            steps {
                bat 'python -m claims.evaluate --report baseline-report.json --min-pass-rate 0.90'
            }
        }
    }

    post {
        always {
            archiveArtifacts artifacts: 'baseline-report.json', allowEmptyArchive: true
        }
    }
}
