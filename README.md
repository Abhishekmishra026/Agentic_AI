# Multi-agent insurance claim QA demo

A Python 3.10+ project that runs a four-agent claim review workflow using fictional data.

```mermaid
flowchart TD
    A["Local claim text"] --> B["Extraction agent"]
    B --> C["Classification agent"]
    B --> D["Policy validation agent"]
    C --> E["Reporting agent"]
    D --> E
    E --> F["JSON output with source lines"]
```

The orchestrator fans out after extraction, runs classification and policy validation in parallel, then joins both results. The optional Ollama model can choose a review queue. The policy agent owns the demo policy checks.

## Run from PowerShell

Extract the ZIP and open PowerShell inside the extracted `multi-agent-claims` folder. The standard-library mode needs only Python.

```powershell
python -m claims examples/claim.txt --policies examples/policies.json
python -m claims examples/review.txt --policies examples/policies.json
```

| Sample | Status | Expected details |
| --- | --- | --- |
| `claim.txt` | `checks_passed` | Orthopedic queue and source line for each extracted field |
| `review.txt` | `needs_review` | Psychological queue, outside policy period, and over the limit |

The text document uses one `field: value` line for each of the five sample fields. Extra lines are ignored. Dates use ISO date format and amounts are positive whole rupees. Policy dates and the limit are inclusive. Missing or duplicate fields produce a readable error on stderr and exit code 2. Both completed workflow statuses produce JSON and exit code 0.

## Review one synthetic PDF per run

Install the PDF text-extraction dependency and start the command-line selector:

```powershell
python -m pip install -r requirements-pdf.txt
python -m claims.pdf_review
```

Choose one PDF from `Synthetic_data` in the numbered prompt. Run the command again
to choose a different PDF, or pass one file directly:

```powershell
python -m claims.pdf_review Synthetic_data\ACC-QA-001.pdf
```

Each selected PDF is processed independently. The supplied synthetic PDFs contain
two claim records each, so the script extracts both and saves a separate report for
each to `claims.db` (override the database with `--db`). The report labels the
expected outcome as provided by the sample; it does not independently validate
coverage because these PDFs do not contain the policy rules. The extracted reports
are also printed as JSON.

## Optional Ollama mode

With Ollama running on your laptop and `qwen2.5:1.5b` already installed, run:

```powershell
python -m claims examples/claim.txt --policies examples/policies.json --ollama-model qwen2.5:1.5b
```

Only the fictional description goes to the loopback Ollama endpoint. The classifier accepts one of three queue values. If Ollama is unavailable, times out, or returns an invalid queue, the report shows `keyword_fallback`. Without the model flag the report shows `keyword`.

## Run QA checks

```powershell
python -m unittest discover -s tests -v
```

The same suite also runs with PyTest:

```powershell
python -m pip install -r requirements-test.txt
python -m pytest -q
```

The end-to-end test invokes the real command and checks the full JSON contract. Integration tests cover aggregated rules, inclusive limits, unknown policy, missing or duplicate input, model routing isolation, and model failure fallback. Ollama responses are mocked in the automated tests.

## Run the tests in parallel

Install the test dependencies once and run from the project folder:

```powershell
python -m pip install -r requirements-test.txt
python -m pytest -n 2 --dist load -v
```

PyTest-xdist starts two worker processes and distributes individual test items between them. The verbose output shows which worker ran each item. Existing tests use temporary report paths and mocked Ollama calls, so workers can run independently. The same command works in CI. Use a single process for debugging with `python -m pytest -q`.

The standalone `python -m claims.evaluate` command still evaluates the full dataset and writes the consolidated quality report. Within the PyTest suite, each test invoking this command is scheduled as one test item.

## Where to read the code

| File | What to inspect |
| --- | --- |
| `claims/__main__.py` | CLI, file loading and error handling |
| `claims/workflow.py` | Parallel execution and fan-in |
| `claims/agents.py` | Typed handoffs, role logic and source evidence |
| `tests/test_workflow.py` | End-to-end and integration assertions |

This demo supports local text inputs and a JSON policy catalog. The workflow status describes the outcome of the sample checks. Use fictional claims for practice.

## Run the agent evaluation framework

Run from the project folder in PowerShell:

```powershell
python -m claims.evaluate --report baseline-report.json --min-pass-rate 0.90
```

The supplied ground truth in `evals/claims.json` contains 11 fictional cases. Each case stores raw input text and its independently specified expected values. To add a case, copy one object, give it a unique ID, and set the expected values before running the workflow.

| Metric | How it is scored |
| --- | --- |
| Extraction | Exact matches for the claim ID, policy ID, incident date, and amount |
| Evidence | Expected source line number for each of the five input fields |
| Classification | Exact match for the review queue |
| Policy | Exact match for the issue list, ignoring order |
| Reporting | Exact match for the final workflow status |
| Input handling | Valid input runs and malformed input is rejected with the expected reason |
| End to end | Every applicable check must pass for that case |

The keyword baseline is expected to score **10/11 (90.9%) end to end**. The semantic case describes a broken wrist without using a keyword the classifier recognizes. The report identifies the field, expected value, and actual value for each failure.

Try the same dataset with your local model and a separate report:

```powershell
python -m claims.evaluate --ollama-model qwen2.5:1.5b --report ollama-report.json --min-pass-rate 1.0
```

Run the Ollama command with the service active and the model installed. A fallback is reported explicitly and fails that case in Ollama mode, even when its queue matches. The live model's score depends on its output. The JSON report records actual outputs and aggregate scores. The command returns 0 when the end-to-end score meets the threshold, 1 when it falls below the threshold, and 2 for input or configuration errors. The default threshold is 1.0.

These are reference-based evaluations. The evidence metric checks traceability to annotated input lines. It does not calculate RAG faithfulness, and the demo has no retriever or free-text answer judge.

## Run and test the local HTTP API

Start the API in PowerShell from the project folder:

```powershell
python -m claims.api
```

In another PowerShell window, create and retrieve a synthetic claim report:

```powershell
$body = @{ document = (Get-Content examples/claim.txt -Raw) } | ConvertTo-Json
$created = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/claims -ContentType application/json -Body $body
$created
Invoke-RestMethod -Uri "http://127.0.0.1:8000/claims/$($created.report_id)"
```

| Status | API scenario |
| --- | --- |
| 200 | GET an existing claim report |
| 201 | POST creates a report and returns a Location header. Both checks_passed and needs_review can produce a report. |
| 400 | Malformed JSON, invalid document type, or missing required claim fields |
| 404 | The report ID does not exist |
| 500 | Unexpected workflow failure returns a generic JSON error |

Reports are saved to `claims.db` by default and survive an API restart. Use `--db another.db` for a separate database or `--db :memory:` for a temporary session. The API binds to localhost and is intended for fictional test data. POST uses the same workflow as the CLI and evaluation runner.

Run the API tests in parallel without manually starting the server:

```powershell
python -m pip install -r requirements-test.txt
python -m pytest -n 2 -v tests/test_api.py
```

Each test starts its own local HTTP server on an available port. The 500 test injects a workflow exception and checks the real HTTP response body.

## Learn one pipeline at a time

See [PHASES.md](PHASES.md) for the ten independent Jenkins jobs, local commands, expected results, and a practice exercise for each feature.

## Architecture and phase tracker

With `python -m claims.api` running, open http://127.0.0.1:8000/architecture. The page maps the running claim pipeline and the evaluation path. Your verification progress is saved in this browser for this local address. See [PHASES.md](PHASES.md) for commands and Jenkins Script Paths.

## Google sign-in

In Google Cloud, configure the OAuth consent screen and create a **Web application**
OAuth client. Add `http://localhost:8000/auth/google/callback` to **Authorized redirect URIs**.
If the consent screen is in testing mode, add your Google account as a test user.

Set the client ID and secret in the PowerShell session that starts the app:

```powershell
python -m pip install -r requirements-auth.txt
$env:GOOGLE_CLIENT_ID = "<your-client-id>"
$env:GOOGLE_CLIENT_SECRET = "<your-client-secret>"
python -m claims.api
```

Open http://localhost:8000 using the same hostname and port as the registered redirect.
The default callback is derived from the port. Set `GOOGLE_REDIRECT_URI` to an exact
registered callback if you need a different origin. Keep the secret out of Git.
With credentials configured, the home page and reports require sign-in. Each report
belongs to its signed-in Google account. Existing local demo reports remain readable
in demo mode. Sessions are in memory and sign-in is required again after an API restart.
Without Google credentials, the project starts in local demo mode for the existing test phases.

```powershell
python -m pytest -v tests/test_api.py -k google_login
```

The test exercises the HTTP login flow with a mocked Google response, including
callback replay, account isolation and logout.

### Troubleshoot Google 401 invalid_client

Compare the `client_id` shown in the Google error details with the full Client ID of an active
**Web application** client in Google Auth Platform. If they differ, restart the app from the
PowerShell session where you set the current Client ID and its matching secret. The redirect
URI must also exactly match the entry on that client. The app checks the Client ID format at
startup. Only Google can confirm that an ID exists.
