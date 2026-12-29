"""Verify browser training updates and recovery on the original job."""

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from playwright.sync_api import Page, Route, expect

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize("terminal", ["completed", "failed", "cancelled"])
@pytest.mark.parametrize("recovery", ["resume", "refresh"])
def test_training_events(page: Page, live_server_url: str, terminal: str, recovery: str) -> None:
    """Recover an interrupted training stream without submitting or polling twice."""
    requests: list[str] = []
    refresh = False
    terminal_list = False
    job = {"job_id": "trial", "status": "queued", "created_at": "2026-01-01T00:00:00Z"}

    def serve(route: Route) -> None:
        """End the first subscription early and supply a terminal snapshot on resume."""
        path = route.request.url.split("/training/")[1]
        requests.append(path)
        if path == "start":
            route.fulfill(json=job)
        elif path == "jobs?limit=10":
            jobs = [job] if "start" in requests else []
            if terminal_list:
                jobs = [{**job, "status": terminal}]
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
    if recovery == "refresh":
        terminal_list = True
        page.get_by_role("button", name="Refresh", exact=True).click()
    else:
        resume.click()
    expect(status).to_have_text(terminal)
    expect(page.get_by_role("button", name="Start Training", exact=True)).to_be_enabled()
    expect(resume).to_have_count(0)
    terminal_list = False
    refresh = True
    page.get_by_role("button", name="Refresh", exact=True).click()
    recent = page.locator('[x-text="job.status"]')
    expect(recent).to_have_count(2)
    expect(recent.first).to_have_text(terminal)
    assert requests.count("start") == 1
    assert requests.count("jobs/trial/events") == (2 if recovery == "resume" else 1)
    assert not any(path.startswith("status/") for path in requests)


def test_live_training_events(page: Page, live_server_url: str) -> None:
    """Observe cancellation over the live stream without launching a training worker."""
    from img_classifier_api.routers.training import JobStatus, TrainingStatusResponse, training_jobs

    job_id = str(uuid4())
    job_url = f"{live_server_url}/api/v1/training/jobs/{job_id}"
    training_jobs.add(
        job_id,
        TrainingStatusResponse(
            job_id=job_id,
            status=JobStatus.QUEUED,
            progress=0.0,
            current_epoch=None,
            total_epochs=1,
            current_metrics=None,
            final_results=None,
            error=None,
            created_at=datetime.now(UTC),
            started_at=None,
            completed_at=None,
        ),
    )
    try:
        page.goto(f"{live_server_url}/train")
        page.locator('[x-model="form.dataset_path"]').fill("sample")
        page.locator('[x-model="form.project_name"]').fill(job_id)
        with page.expect_response(f"{job_url}/events") as stream:
            page.locator('[x-text="job.status"]').filter(has_text="queued").click()
        assert stream.value.headers["content-type"].startswith("text/event-stream")
        status = page.locator('[x-text^="currentJob?.status"]')
        expect(status).to_have_text("queued")
        assert page.request.delete(job_url).ok
        expect(status).to_have_text("cancelled")
        expect(page.get_by_role("button", name="Start Training", exact=True)).to_be_enabled()
    finally:
        if job_id in training_jobs:
            training_jobs.remove(job_id)


@pytest.mark.parametrize("outcome", ["success", "rejected", "disconnected"])
def test_training_teardown_during_submission(
    page: Page, live_server_url: str, outcome: str
) -> None:
    """Do not refresh jobs or signal success to a page removed during submission."""

    def respond(route: Route) -> None:
        """Resolve the outstanding submission after component removal."""
        if outcome == "disconnected":
            route.abort()
        elif outcome == "rejected":
            route.fulfill(status=400, json={"detail": "invalid"})
        else:
            route.fulfill(json={"job_id": "late"})

    page.route("**/api/v1/training/start", respond)
    page.goto(f"{live_server_url}/train")
    page.locator('[x-model="form.dataset_path"]').fill("sample")
    page.locator('[x-model="form.project_name"]').fill("trial")
    result = page.evaluate(
        """async () => {
            const root = document.querySelector('[x-data="trainingPage()"]');
            const state = Alpine.$data(root);
            const effects = [];
            window.showToast = () => effects.push("toast");
            state.loadJobs = () => effects.push("refresh");
            const response = state.startTraining();
            const submitted = state.submitting;
            root.remove();
            await response;
            return [submitted, state.destroyed, state.stream === null, state.error, effects];
        }"""
    )
    assert result == [True, True, True, None, []]


@pytest.mark.parametrize("status", [404, 503])
def test_dismiss_interrupted_training(page: Page, live_server_url: str, status: int) -> None:
    """Release a disconnected selection without assuming the underlying job stopped."""
    requests: list[str] = []

    def serve(route: Route) -> None:
        """Lose the connection before a cancellation or temporary outage."""
        path = route.request.url.split("/training/")[1]
        requests.append(path)
        if path == "start":
            route.fulfill(json={"job_id": "trial"})
        elif path == "jobs?limit=10":
            route.fulfill(json={"jobs": []})
        elif path == "jobs/trial/events" and requests.count(path) == 1:
            data = json.dumps({"job_id": "trial", "status": "running"})
            route.fulfill(content_type="text/event-stream", body=f"data: {data}\n\n")
        else:
            route.fulfill(status=status)

    page.route("**/api/v1/training/**", serve)
    page.goto(f"{live_server_url}/train")
    page.locator('[x-model="form.dataset_path"]').fill("sample")
    page.locator('[x-model="form.project_name"]').fill("trial")
    start = page.get_by_role("button", name="Start Training", exact=True)
    start.click()
    resume = page.get_by_role("button", name="Resume training updates")
    resume.click()
    expect(resume).to_be_visible()
    expect(page.get_by_role("button", name="Training in Progress")).to_be_disabled()
    dismiss = page.get_by_role("button", name="Stop watching")
    assert dismiss.count() == 1
    for action in (resume, dismiss):
        assert action.evaluate("el => getComputedStyle(el).transitionProperty") == "none"
    dismiss.click()
    expect(resume).to_have_count(0)
    expect(start).to_be_enabled()
    expect(page.get_by_role("heading", name="Training Status")).to_be_hidden()
    assert [path for path in requests if path != "jobs?limit=10"] == [
        "start",
        "jobs/trial/events",
        "jobs/trial/events",
    ]
