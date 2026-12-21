"""Browser coverage for download job event streams."""

import json

import pytest
from playwright.sync_api import Page, Route, expect

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize(
    ("source", "field", "value", "button", "terminal"),
    [
        ("url", "urlForm.url", "https://example.org/data.zip", "Queue Download", "completed"),
        ("kaggle", "kaggleForm.dataset", "owner/data", "Queue Kaggle Download", "failed"),
    ],
)
def test_download_events(
    page: Page,
    live_server_url: str,
    source: str,
    field: str,
    value: str,
    button: str,
    terminal: str,
) -> None:
    """Resume an interrupted stream and finish the original job without polling."""
    requests: list[str] = []
    job = {"job_id": "trial-job", "dataset_name": "sample"}

    def serve(route: Route) -> None:
        """Disconnect after a running snapshot and deliver terminal state on resubscription."""
        kind = route.request.url.rsplit("/", 1)[-1]
        requests.append(kind)
        if kind == source:
            route.fulfill(json={**job, "status": "queued"})
        elif kind == "events":
            status = "running" if requests.count(kind) == 1 else terminal
            event = json.dumps({**job, "status": status})
            route.fulfill(content_type="text/event-stream", body=f"data: {event}\n\n")
        else:
            route.fulfill(status=503)

    page.route("**/api/v1/datasets/download/**", serve)
    page.goto(f"{live_server_url}/datasets-ui")
    page.locator(f'[x-model="{field}"]').fill(value)
    page.get_by_role("button", name=button, exact=True).click()
    resume = page.get_by_role("button", name="Resume updates")
    expect(resume).to_be_visible()
    expect(page.locator('[x-text="job.status"]')).to_have_text("running")
    resume.click()
    expect(page.locator('[x-text="job.status"]')).to_have_text(terminal)
    expect(page.locator('[x-text="activeJobs.length"]')).to_have_text("0")
    expect(resume).to_have_count(0)
    assert requests == [source, "events", "events"]
