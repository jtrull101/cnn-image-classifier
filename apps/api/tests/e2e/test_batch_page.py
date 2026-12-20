"""Browser coverage for the queue and its generated multipart client."""

from pathlib import Path

import pytest
from playwright.sync_api import FilePayload, Page, Route, expect

pytestmark = [pytest.mark.e2e, pytest.mark.serial]
_AXE = Path(__file__).resolve().parents[4] / "scripts/ui/node_modules/axe-core/axe.min.js"
_NAME = "private-subject.png"


def _image() -> FilePayload:
    """Build a synthetic upload without opening any user files."""
    return {"name": _NAME, "mimeType": "image/png", "buffer": b"invalid image"}


def _accessible(page: Page) -> None:
    """Check every axe rule applicable to the new queue."""
    page.add_script_tag(path=_AXE)
    assert page.evaluate("async () => (await axe.run('#batch')).violations") == []
    assert page.evaluate("async () => (await axe.run('nav')).violations") == []


@pytest.mark.parametrize("width", [390, 768, 1024, 1280, 1440])
def test_batch_queue_keyboard_and_privacy(page: Page, live_server_url: str, width: int) -> None:
    """Use keyboard controls, post to FastAPI and verify the original name stays local."""
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"{live_server_url}/batch")
    chooser = page.get_by_label("Add images")
    submit = page.get_by_role("button", name="Classify images")
    expect(submit).to_be_disabled()
    chooser.set_input_files([_image(), _image()])
    rows = page.locator("#batch li")
    expect(rows).to_have_count(2)
    page.get_by_role("button", name="Remove image 1").press("Enter")
    expect(rows).to_have_count(1)
    expect(chooser).to_be_focused()
    _accessible(page)
    # Chromium omits file bodies from request.post_data_buffer. Observe the actual
    # FormData entries and confirm the parsed filename in FastAPI's response.
    page.evaluate(
        """() => {
            const append = FormData.prototype.append;
            window.uploadNames = [];
            FormData.prototype.append = function (...args) {
                const result = append.apply(this, args);
                window.uploadNames = this.getAll("files").map(file => file.name);
                return result;
            };
        }"""
    )
    with page.expect_response("**/api/v1/predict/batch*") as pending:
        submit.press("Enter")
    response = pending.value
    assert response.status == 200
    assert "save_to_history=false" in response.url
    assert page.evaluate("window.uploadNames") == ["image-0"]
    assert response.json()["failed"] == 1
    assert response.json()["errors"][0]["filename"] == "image-0"
    assert _NAME not in response.text()
    expect(rows.first).to_contain_text(_NAME)
    expect(rows.first).to_contain_text("Failed")
    expect(page.get_by_text("0 classified · 1 failed")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.evaluate(
        """() => Array.from(document.querySelectorAll('body *'))
        .filter(el => el.getBoundingClientRect().right > innerWidth)
        .map(el => el.outerHTML.slice(0,100))"""
    )
    _accessible(page)
    page.get_by_role("button", name="New batch").press("Enter")
    expect(rows).to_have_count(0)
    expect(chooser).to_be_focused()


def test_batch_mixed_outcomes(page: Page, live_server_url: str) -> None:
    """Map mixed outcomes to duplicate names and render server data as text."""
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{live_server_url}/batch")
    page.route(
        "**/api/v1/predict/batch*",
        lambda route: route.fulfill(
            json={
                "total": 2,
                "successful": 1,
                "failed": 1,
                "results": [
                    {
                        "filename": "image-1",
                        "prediction": {
                            "class_name": "cat",
                            "confidence": 0.875,
                            "model_name": "tiny",
                            "probabilities": {"cat": 0.875, "dog": 0.125},
                        },
                    }
                ],
                "errors": [{"filename": "image-0", "error": "<b>Invalid</b>"}],
            }
        ),
    )
    page.get_by_label("Add images").set_input_files([_image(), _image()])
    page.get_by_role("button", name="Classify images").click()
    rows = page.locator("#batch li")
    expect(rows.first).to_contain_text("<b>Invalid</b>")
    expect(rows.last).to_contain_text("cat")
    expect(rows.last).to_contain_text("87.5%")
    expect(rows.last).to_contain_text("tiny")
    _accessible(page)
    page.get_by_role("button", name="New batch").click()
    expect(rows).to_have_count(0)
    page.get_by_label("Add images").set_input_files(_image())
    expect(rows).to_have_count(1)
    expect(rows.first).not_to_contain_text("Invalid")
    assert errors == []


def test_batch_recovers_after_interrupted_upload(page: Page, live_server_url: str) -> None:
    """Keep the selection after a network fault and retry only on explicit submission."""
    page.goto(f"{live_server_url}/batch")
    page.get_by_label("Add images").set_input_files(_image())
    page.route("**/api/v1/predict/batch*", lambda route: route.abort(), times=1)
    submit = page.get_by_role("button", name="Classify images")
    submit.click()
    expect(page.locator("#batch [role=alert]")).to_contain_text("Could not process")
    expect(page.locator("#batch li")).to_contain_text(_NAME)
    expect(submit).to_be_enabled()
    expect(page.locator("#batch [role=alert]")).to_be_focused()
    _accessible(page)
    with page.expect_response("**/api/v1/predict/batch*") as retry:
        submit.click()
    assert retry.value.status == 200
    expect(page.get_by_text("0 classified · 1 failed")).to_be_visible()
    expect(page.locator("#batch [role=alert]")).to_be_hidden()


def test_batch_capacity(page: Page, live_server_url: str) -> None:
    """Reject an extra image atomically and clear a full queue from the keyboard."""
    page.goto(f"{live_server_url}/batch")
    chooser = page.get_by_label("Add images")
    chooser.set_input_files([_image() for _ in range(100)])
    rows = page.locator("#batch li")
    expect(rows).to_have_count(100)
    chooser.set_input_files(_image())
    expect(page.locator("#batch [role=alert]")).to_contain_text("Too many images")
    expect(rows).to_have_count(100)
    page.get_by_role("button", name="Clear queue").press("Enter")
    expect(rows).to_have_count(0)
    expect(chooser).to_be_focused()
    expect(page.locator("#batch [role=alert]")).to_be_hidden()


def test_batch_status_ignores_unrelated_broadcasts(page: Page, live_server_url: str) -> None:
    """Keep shared progress available to listeners without announcing other users' batches."""
    page.goto(f"{live_server_url}/batch")
    events = page.evaluate(
        """() => {
            const frames = [];
            const toasts = [];
            window.addEventListener('toast', event => toasts.push(event.detail.message));
            window.wsClient.on('batch_progress', frame => frames.push(frame.batch_id));
            for (const completed of [1, 2, 2]) {
                window.wsClient.handleMessage({
                    type: 'batch_progress', batch_id: 'other', completed, total: 2
                });
            }
            return {frames, toasts};
        }"""
    )
    assert events == {"frames": ["other"] * 3, "toasts": []}


def test_batch_status_visible_after_long_queue(page: Page, live_server_url: str) -> None:
    """After a long submission, bring the result count back into view for keyboard users."""
    page.set_viewport_size({"width": 390, "height": 700})
    page.goto(f"{live_server_url}/batch")
    page.get_by_label("Add images").set_input_files([_image() for _ in range(20)])
    page.get_by_role("button", name="Classify images").click()
    summary = page.get_by_text("0 classified · 20 failed")
    expect(summary).to_be_visible()
    expect(summary).to_be_in_viewport()
    expect(summary).to_be_focused()


def test_batch_status_focus_after_pending_request(page: Page, live_server_url: str) -> None:
    """Focus the summary even when rendering the pending state finishes before the reply."""
    page.goto(f"{live_server_url}/batch")
    page.get_by_label("Add images").set_input_files(_image())
    requests: list[Route] = []
    page.route("**/api/v1/predict/batch*", lambda route: requests.append(route))
    submit = page.get_by_role("button", name="Classify images")
    with page.expect_request("**/api/v1/predict/batch*"):
        submit.click()
    expect(page.get_by_text("Classifying images…")).to_be_visible()
    expect(submit).to_be_disabled()
    assert len(requests) == 1
    requests[0].continue_()
    expect(page.get_by_text("0 classified · 1 failed")).to_be_focused()
