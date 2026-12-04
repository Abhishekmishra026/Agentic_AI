"""Browser checks selected explicitly by the UI pipeline."""

import json
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Thread

import pytest
from playwright.sync_api import expect, sync_playwright

from claims.api import make_server
from claims.workflow import load_policies

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def running_api(db_path=":memory:"):
    policies = load_policies(ROOT / "examples/policies.json")
    with make_server("127.0.0.1", 0, policies, db_path=db_path) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join(5)


@pytest.fixture(scope="module")
def base_url():
    with running_api() as url:
        yield url


@pytest.fixture
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.getenv("CLAIMS_CHROMIUM_EXECUTABLE") or None
        )
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture
def page(base_url, browser):
    page = browser.new_page()
    page.goto(base_url)
    return page


def test_submit_sample_and_open_report(page):
    page.get_by_role("button", name="Load sample").click()
    page.get_by_role("button", name="Run claim").click()
    expect(page.get_by_role("status")).to_have_text("Checks passed")
    expect(page.get_by_text("orthopedic", exact=True)).to_be_visible()
    with page.expect_response(lambda response: "/claims/" in response.url) as report:
        page.get_by_role("link", name="Open JSON report").click()
    assert report.value.status == 200
    assert report.value.json()["claim_id"] == "CLAIM-101"


def test_review_and_invalid_input(page):
    report_input = page.get_by_label("Claim document")
    report_input.fill((ROOT / "examples/review.txt").read_text(encoding="utf-8"))
    page.get_by_role("button", name="Run claim").click()
    expect(page.get_by_role("status")).to_have_text("Needs review")
    expect(page.get_by_text("OUTSIDE_POLICY_PERIOD, LIMIT_EXCEEDED")).to_be_visible()
    report_input.fill("claim_id: INVALID")
    page.get_by_role("button", name="Run claim").click()
    expect(page.get_by_role("alert")).to_contain_text("Missing fields")
    expect(page.get_by_role("link", name="Open JSON report")).to_be_hidden()

def test_sit_claim_report_survives_api_restart(browser, tmp_path):
    db_path = tmp_path / "sit-claims.db"
    page = browser.new_page()

    with running_api(db_path) as url:
        page.goto(url)
        page.get_by_role("button", name="Load sample").click()
        with page.expect_response(
            lambda response: response.url == f"{url}/claims" and response.request.method == "POST"
        ) as response:
            page.get_by_role("button", name="Run claim").click()
        assert response.value.status == 201
        created = response.value.json()
        assert created["claim_id"] == "CLAIM-101"
        assert created["review_queue"] == "orthopedic"
        assert created["status"] == "checks_passed"
        assert created["issues"] == []
        location = response.value.headers["location"]
        assert location == f"/claims/{created['report_id']}"
        expect(page.get_by_role("status")).to_have_text("Checks passed")
        expect(page.get_by_role("link", name="Open JSON report")).to_have_attribute("href", location)

    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute(
            "SELECT report_json FROM claim_reports WHERE report_id = ?", (created["report_id"],)
        ).fetchone()
        assert row is not None, "API returned 201 but the report row was missing"
        assert json.loads(row[0]) == created

    with running_api(db_path) as restarted_url:
        retrieved = page.request.get(restarted_url + location)
        assert retrieved.status == 200
        assert retrieved.json() == created
