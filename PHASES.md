# Learn the claims QA project in ten phases

Each phase has a separate Jenkins job and can be rerun independently. The ZIP includes the workflow, evaluation runner, test suite, and HTTP API. Work through the jobs in order to see what each layer checks.

## Set up Jenkins once

1. Extract the project and push the contents of the `multi-agent-claims` folder to the root of a Git repository you control.
2. Use a Windows Jenkins agent labeled `windows` with Python 3.10+ on its PATH. Jenkins needs Pipeline, Git and JUnit support. The test jobs also need access to your Python package index to install the test dependencies.
3. Create one **Pipeline** job per row below. Choose **Pipeline script from SCM**, select Git, enter the repository URL and branch, and copy that row's **Script Path**.
4. Click **Build Now** for the phase you are studying. Check **Console Output** and the result listed below.

| Phase | Script Path | Expected result |
| --- | --- | --- |
| 1. Agent integration | `pipelines/01-agent-integration.Jenkinsfile` | 8 workflow tests and a JUnit test report |
| 2. Ground-truth evals | `pipelines/02-ground-truth-evals.Jenkinsfile` | 10/11 cases, 90.9%, and the archived `baseline-report.json` |
| 3. Parallel PyTest | `pipelines/03-parallel-pytest.Jenkinsfile` | 12 workflow and eval-runner tests, with results from `gw0` and `gw1` |
| 4. HTTP API testing | `pipelines/04-api-testing.Jenkinsfile` | 5 API tests covering 200, 201, 400, 404 and 500 |
| 5. SonarQube code quality | `pipelines/05-sonarqube-quality.Jenkinsfile` | Coverage XML, source analysis, and the server quality gate |
| 6. Defensive security checks | `pipelines/06-security-checks.Jenkinsfile` | API tests, Bandit JSON, and a high-severity gate |
| 7. QA release readiness | `pipelines/07-qa-release-readiness.Jenkinsfile` | Commit SHA, check results, and a release candidate ZIP after all gates pass |
| 8. Browser UI testing | `pipelines/08-ui-testing.Jenkinsfile` | Playwright checks for success, policy review and invalid input |
| 9. Database testing | `pipelines/09-database-testing.Jenkinsfile` | SQL row checks, GET after API restart, and DB error handling |
| 10. System Integration Testing | `pipelines/10-system-integration-testing.Jenkinsfile` | One browser submission verified through API, SQLite, and restart |

## Phase 1. Trace an agent handoff

Run the commands from the project root in PowerShell. Install dependencies once for local phases 1, 3 and 4.

```powershell
python -m pip install -r requirements-test.txt
python -m claims examples/claim.txt --policies examples/policies.json
python -m pytest -v tests/test_workflow.py
```

Open `claims/workflow.py`. Follow the extracted claim into the classification and policy agents, then find their two outputs in the final JSON. In Jenkins, open the test report and find the test that checks the full CLI response.

## Phase 2. Score against ground truth

```powershell
python -m claims.evaluate --report baseline-report.json --min-pass-rate 0.90
```

Open the report and find the `semantic-orthopedic` mismatch. On a practice branch, change the threshold in the Phase 2 Jenkinsfile to `1.0`. The build should fail and still publish the report. Restore the threshold to `0.90` after the exercise. The default pipeline uses the keyword baseline, so it runs with Python alone.

## Phase 3. Distribute tests across workers

```powershell
python -m pytest -n 2 --dist load -v tests/test_workflow.py tests/test_evaluate.py
```

Find `gw0` and `gw1` in the console and identify one test each ran. This pipeline demonstrates parallel execution of PyTest test items. The standalone dataset evaluation in Phase 2 runs its cases in sequence.

## Phase 4. Verify the HTTP contract

```powershell
python -m pytest -v tests/test_api.py
```

Follow the test that sends POST and checks `201 Created`, then follows the Location header and checks `200 OK`. Next, review the checks for invalid input, missing report and unexpected workflow error. The 500 test injects an exception and asserts the public JSON error. The test suite starts local servers on available ports. For a manual request from PowerShell, see the API section in the README.

## Phase 5. Analyze code quality with SonarQube

Generate a coverage report locally:

```powershell
python -m pip install -r requirements-quality.txt
python -m pytest -q --cov --cov-report=xml:coverage.xml
```

Configure the Jenkins **SonarQube Scanner** plugin with a SonarQube installation named `SonarQube` and a scanner tool named `SonarScanner`. Store the analysis token in Jenkins credentials. Create or select the project with the key from `sonar-project.properties`. In SonarQube, configure a webhook to the Jenkins instance at `/sonarqube-webhook/`. Use a practice repository and a SonarQube instance authorized for its source code.

Run Phase 5. Open the job artifact to see coverage XML, then open the SonarQube dashboard to see the imported coverage and code issues. The quality gate uses the rules configured on your server. The Jenkins step waits up to five minutes for the result.

## Phase 6. Review security findings

```powershell
python -m pytest -v tests/test_api.py
python -m bandit -r claims -f json -o bandit-report.json --exit-zero
python -m bandit -r claims -lll
```

The HTTP tests check invalid input and verify that an unexpected workflow error returns a generic public response. Bandit scans the Python source. Open `bandit-report.json` and inspect the file, line, severity and confidence for each finding. The pipeline archives all severities and fails its scan stage on high-severity findings. Medium and low results remain visible for review.

## Phase 7. DevOps use case from a QA perspective

**Scenario.** A developer changes how the classification agent routes claims. QA needs evidence that the candidate commit still produces valid reports, the API contract still works, and the code clears the configured quality and security gates.

1. Push a candidate commit to a practice branch and point the Phase 7 job at that branch. Use the Windows agent and SonarQube setup from Phase 5. Jenkins checks out the candidate once and saves its full commit SHA in `candidate-commit.txt`.
2. The job runs regression and HTTP API tests on two workers, checks the ground-truth score against the 90% gate, scans for high-severity source findings, and waits for the configured SonarQube gate. Each stage uses the same checkout.
3. When all gates pass, Jenkins fingerprints and publishes `release-candidate.zip` from the checked-out commit. It also publishes the available reports. QA can share the Jenkins build and commit SHA as release evidence. Promotion and deployment are outside this practice job.
4. On a separate practice branch, change the Phase 7 eval threshold from `0.90` to `1.0` and rerun. The known semantic classification mismatch should fail the gate. Find the expected and actual queue in `release-evals.json` and confirm the failed build has no release candidate ZIP.

| Question QA needs to answer | Evidence |
| --- | --- |
| Which revision did we validate? | `candidate-commit.txt` |
| Did regression or API behavior change? | Jenkins Test Results from `release-tests.xml` |
| Did agent output quality change? | `release-evals.json` |
| What did static checks find? | `release-security.json` and the SonarQube dashboard |
| What should be handed off after the checks pass? | Fingerprinted `release-candidate.zip` |

## Phase 8. Test the claim review UI with Playwright

Run `python -m claims.api` and open http://127.0.0.1:8000 in your browser. Load the sample, click **Run claim**, and open its JSON report. Paste the contents of `examples/review.txt` to see two policy issues. Use fictional claim data.

Run the browser checks separately:

```powershell
python -m pip install -r requirements-ui.txt
python -m playwright install chromium
python -m pytest -v tests/browser_checks.py
```

The checks start their own API, launch Chromium, and verify the real UI and API together. The UI job reports its results independently and downloads Chromium on the Jenkins agent. The Phase 7 release job keeps its existing regression and quality gates. Phase 8 is the browser practice job.

Local development and Jenkins browser tests use localhost. If you want a public demo later, choose Python-capable hosting first and check its included subdomain. Keep using fictional data. The API uses a local SQLite file and would need a deployment and access-control design for real claims.

## Phase 9. Test persistence and data integrity

```powershell
python -m claims.api --db claims.db
```

Create a fictional report in the UI and copy its JSON report URL. Stop the API, start it again with the same database path, and reopen the URL. The report should still return 200. The API stores the generated report and its ID. The CLI and standalone evals run the workflow independently of the database.

```powershell
python -m pytest -v tests/test_storage.py
```

These tests use temporary databases. They compare the API response to the stored SQL row, retrieve the report after reopening the database, confirm invalid inputs leave the table empty, and exercise the API response to a simulated write failure.

### Industry extensions from a QA perspective

| Priority | Add-on | QA acceptance check |
| --- | --- | --- |
| 1 | API and agent contracts | Validate OpenAPI schemas and fail CI when a required field is removed or changes type. |
| 2 | Idempotency and retries | Resubmit the same request after a timeout and verify one report is stored for the same idempotency key. |
| 3 | Audit trail and observability | Link UI, API and agent events with a correlation ID. Verify a failed run can be traced to its agent and model version. |
| 4 | Auth and role-based access | Verify an analyst can only read authorized reports and supervisors can access their permitted scope. |
| 5 | PostgreSQL and migrations | Apply an ordered schema change to a previous schema and verify existing reports remain readable. |
| 6 | Dataset and model versioning | Capture eval dataset, model and prompt versions. Compare per-queue scores before promoting a release. |
| 7 | Containerized staging and performance | Run the same smoke tests against staging and set a measurable p95 latency target for the workflow. |
| 8 | Human review workflow | Route flagged reports to a reviewer and verify decision history, permissions and state transitions. |

## Phase 10. System Integration Testing

Run one synthetic transaction across the real browser, API, agent workflow and SQLite.
The test captures the POST response and checks HTTP 201, the expected classification,
and the UI's report link. It queries the database in read-only mode by the same report ID
and compares the saved JSON. It then starts a new API instance against the same temporary
database and checks HTTP 200 and the same report.

Jenkins Script Path is `pipelines/10-system-integration-testing.Jenkinsfile`.
The job publishes `sit-tests.xml` to Jenkins Test Results.

```powershell
python -m pip install -r requirements-ui.txt
python -m playwright install chromium
python -m pytest -v tests/browser_checks.py::test_sit_claim_report_survives_api_restart
```

In a practice branch, change the test's expected review queue to `general` to see
the expected-versus-actual assertion failure in Jenkins. Restore `orthopedic` after the exercise.
