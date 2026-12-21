"""Verify browser training updates and recovery on the original job."""

import json

import pytest
from playwright.sync_api import Page, Route, expect

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize("terminal", ["completed", "failed", "cancelled"])
def test_training_events(page: Page, live_server_url: str, terminal: str) -> None:
    """Resume an interrupted training stream without submitting or polling twice."""
    requests: list[str] = []
    refresh = False
    job = {"job_id": "trial", "status": "queued", "created_at": "2026-01-01T00:00:00Z"}

    def serve(route: Route) -> None:
        """End the first subscription early and supply a terminal snapshot on resume."""
        path = route.request.url.split("/training/")[1]
        requests.append(path)
        if path == "start":
            route.fulfill(json=job)
        elif path == "jobs?limit=10":
            jobs = [job] if "start" in requests else []
            if refresh:
                jobs.append({**job, "job_id": "another"})
            route.fulfill(json={"jobs": jobs})
        elif path == "jobs/trial/events":
            status = "running" if requests.count(path) == 1 else terminal
            data = json.dumps({**job, "status": status, "progress": 50})
            route.fulfill(content_type="text/event-stream", body=f"data: {data}\n\n")
        else:
            route.fulfill(status=503)

    page.route("**/api/v1/training/**", serve)
    page.goto(f"{live_server_url}/train")
    page.locator('[x-model="form.dataset_path"]').fill("sample")
    page.locator('[x-model="form.project_name"]').fill("trial")
    page.get_by_role("button", name="Start Training", exact=True).click()
    resume = page.get_by_role("button", name="Resume training updates")
    expect(resume).to_be_visible()
    status = page.locator('[x-text^="currentJob?.status"]')
    expect(status).to_have_text("running")
    resume.click()
    expect(status).to_have_text(terminal)
    expect(page.get_by_role("button", name="Start Training", exact=True)).to_be_enabled()
    expect(resume).to_have_count(0)
    refresh = True
    page.get_by_role("button", name="Refresh", exact=True).click()
    recent = page.locator('[x-text="job.status"]')
    expect(recent).to_have_count(2)
    expect(recent.first).to_have_text(terminal)
    assert requests.count("start") == 1
    assert requests.count("jobs/trial/events") == 2
    assert not any(path.startswith("status/") for path in requests)
