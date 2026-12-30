"""E2E tests for the main dashboard (/ route, index.html)."""

import json
from pathlib import Path

import pytest
from fixtures.api_responses import (
    ANALYTICS_SUMMARY_EMPTY,
    MODELS_EMPTY,
    MODELS_ONE_LOADED,
    PREDICTION_RESULT,
)
from fixtures.test_image import create_png_1x1
from playwright.sync_api import Locator, Page, Route, expect

_AXE = Path(__file__).resolve().parents[4] / "scripts/ui/node_modules/axe-core/axe.min.js"

pytestmark = [pytest.mark.e2e, pytest.mark.serial]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _stub_empty(page: Page) -> None:
    """Route API calls to return empty / zero data."""
    page.route(
        "**/api/v1/models",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(MODELS_EMPTY),
        ),
    )
    page.route(
        "**/api/v1/analytics/summary",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(ANALYTICS_SUMMARY_EMPTY),
        ),
    )


def _stat_value(page: Page, title: str) -> Locator:
    """The value shown in the stat card whose title is exactly ``title``."""
    return page.locator(".stat", has=page.locator(f".stat-title:text-is('{title}')")).locator(
        ".stat-value"
    )


# ---------------------------------------------------------------------------
# Page structure
# ---------------------------------------------------------------------------


def test_dashboard_heading_present(page: Page, live_server_url: str) -> None:
    """The h1 'Dashboard' heading is visible."""
    _stub_empty(page)
    page.goto(f"{live_server_url}/")
    expect(page.locator("h1")).to_contain_text("Dashboard")


def test_four_stat_cards_present(page: Page, live_server_url: str) -> None:
    """All four stat-card headings are rendered."""
    _stub_empty(page)
    page.goto(f"{live_server_url}/")
    page.wait_for_load_state("networkidle")

    titles = page.locator(".stat-title")
    expect(titles).to_have_text(
        ["Total Predictions", "Active Model", "Avg Confidence", "Models Loaded"]
    )


def test_stat_cards_show_zero_for_empty_data(page: Page, live_server_url: str) -> None:
    """Stats cards show 0/No model when API returns empty data."""
    _stub_empty(page)
    page.goto(f"{live_server_url}/")
    page.wait_for_load_state("networkidle")

    # Total Predictions should be 0
    expect(_stat_value(page, "Total Predictions")).to_have_text("0", timeout=8_000)

    # Models Loaded should be 0
    expect(_stat_value(page, "Models Loaded")).to_have_text("0", timeout=8_000)


def test_active_model_card_shows_none(page: Page, live_server_url: str) -> None:
    """The Active Model stat card shows 'None' when no model is loaded."""
    _stub_empty(page)
    page.goto(f"{live_server_url}/")
    page.wait_for_load_state("networkidle")

    expect(_stat_value(page, "Active Model")).to_have_text("None", timeout=8_000)


# ---------------------------------------------------------------------------
# Model selector sidebar
# ---------------------------------------------------------------------------


def test_model_selector_shows_loaded_model(page: Page, live_server_url: str) -> None:
    """The Active Model sidebar card shows the model name when one is loaded."""
    page.route(
        "**/api/v1/models",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(MODELS_ONE_LOADED),
        ),
    )
    page.route(
        "**/api/v1/analytics/summary",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(ANALYTICS_SUMMARY_EMPTY),
        ),
    )
    page.goto(f"{live_server_url}/")
    page.wait_for_load_state("networkidle")

    expect(_stat_value(page, "Active Model")).to_have_text("alzheimer_cnn_v1", timeout=8_000)


# ---------------------------------------------------------------------------
# Upload zone
# ---------------------------------------------------------------------------


def test_quick_prediction_upload_zone_present(page: Page, live_server_url: str) -> None:
    """The Quick Prediction card has the 'Click to upload' upload zone."""
    _stub_empty(page)
    page.goto(f"{live_server_url}/")
    expect(page.get_by_text("Click to upload or drag and drop")).to_be_visible()


# ---------------------------------------------------------------------------
# Quick Actions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "href"),
    [("Compare Models", "/compare")],
)
def test_quick_action_links(page: Page, live_server_url: str, label: str, href: str) -> None:
    """Each Quick Actions link is present and points to the correct route."""
    _stub_empty(page)
    page.goto(f"{live_server_url}/")
    link = page.locator(f"a.btn[href='{href}']").filter(has_text=label)
    expect(link).to_be_visible()


def test_dashboard_styles_load_locally(page: Page, live_server_url: str) -> None:
    """The dashboard loads its theme, utilities and Inter under the app's CSP."""
    _stub_empty(page)
    page.goto(f"{live_server_url}/")
    expect(page.locator("body")).to_have_css("font-family", "Inter, ui-sans-serif, system-ui")
    button = page.get_by_role("button", name="Manage Models", exact=True)
    expect(button).to_have_css("display", "flex")
    expect(button).to_have_css("height", "32px")
    assert page.evaluate("async () => (await document.fonts.load('400 16px Inter')).length") == 1


def test_recent_predictions(page: Page, live_server_url: str) -> None:
    """Only the last five page results appear, even when shared history is unavailable."""
    requests: list[str] = []
    page.on(
        "request", lambda req: requests.append(req.url) if "/api/v1/history" in req.url else None
    )
    page.route("**/api/v1/history*", lambda route: route.fulfill(status=503))
    page.goto(f"{live_server_url}/")
    expect(page.locator(".stat-value").first).to_be_visible()
    assert requests == []
    preview = page.get_by_role("region", name="Recent Predictions")
    expect(preview.get_by_text("No predictions on this page yet.")).to_be_visible()
    page.evaluate("""() => {
        for (let i = 0; i < 100; ++i) {
            Alpine.store("app").setPrediction({model_name: 'M' + i, class_name: '<b>A</b>'});
        }
    }""")
    expect(preview.get_by_role("listitem")).to_have_text(
        [f"M{i} · <b>A</b>" for i in range(99, 94, -1)]
    )
    page.add_script_tag(path=_AXE)
    assert page.evaluate("async () => (await axe.run('#recent-results')).violations") == []
    page.reload()
    expect(preview.get_by_text("No predictions on this page yet.")).to_be_visible()
    assert requests == []


@pytest.mark.parametrize("failure", [False, True], ids=["success", "503-then-retry"])
def test_pending_quick_prediction(page: Page, live_server_url: str, failure: bool) -> None:
    """Keep the submitted file and result together through replacement attempts and retry."""
    pending: list[Route] = []
    page.route("**/api/v1/predict", lambda route: pending.append(route))
    page.goto(f"{live_server_url}/")
    zone = page.locator(".upload-zone")
    upload = zone.locator('input[type="file"]')
    upload.set_input_files(
        {"name": "first.png", "mimeType": "image/png", "buffer": create_png_1x1()}
    )
    clear = zone.get_by_role("button", name="Clear", exact=True)
    classify = zone.get_by_role("button", name="Classify Image", exact=True)
    preview = page.get_by_role("region", name="Recent Predictions")
    with page.expect_request("**/api/v1/predict") as sent:
        classify.click()
    assert b'filename="first.png"' in (sent.value.post_data_buffer or b"")
    zone.dispatch_event("dragover")
    assert "border-primary" not in zone.evaluate("zone => Array.from(zone.classList)")
    zone.evaluate("""zone => {
        const dataTransfer = new DataTransfer();
        dataTransfer.items.add(new File(["replacement"], "second.png", {type: "image/png"}));
        zone.dispatchEvent(new DragEvent("drop", {dataTransfer, bubbles: true}));
    }""")
    assert zone.evaluate("zone => Alpine.$data(zone).file.name") == "first.png"
    upload.set_input_files(
        {"name": "third.png", "mimeType": "image/png", "buffer": create_png_1x1()}
    )
    assert zone.evaluate("zone => Alpine.$data(zone).file.name") == "first.png"
    expect(upload).to_be_disabled()
    expect(clear).to_be_disabled()
    if failure:
        pending.pop().fulfill(status=503, json={"detail": "Unavailable"})
        expect(page.get_by_text("Unavailable", exact=True).first).to_be_visible()
        expect(preview.get_by_role("listitem")).to_have_count(0)
        expect(clear).to_be_enabled()
        with page.expect_request("**/api/v1/predict"):
            classify.click()
    pending.pop().fulfill(json=PREDICTION_RESULT)
    expect(preview.get_by_role("listitem")).to_have_text("alzheimer_cnn_v1 · NonDemented")
    assert page.evaluate("Alpine.store('history').local[0].image_name") == "first.png"
    expect(upload).to_be_enabled()
    clear.click()
    expect(zone.locator("img")).to_have_count(0)
