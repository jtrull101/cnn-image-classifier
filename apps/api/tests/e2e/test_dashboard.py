"""E2E tests for the main dashboard (/ route, index.html)."""

import json

import pytest
from fixtures.api_responses import (
    ANALYTICS_SUMMARY_EMPTY,
    MODELS_EMPTY,
    MODELS_ONE_LOADED,
)
from playwright.sync_api import Locator, Page, expect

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
    # HTMX history widget — return minimal empty HTML
    page.route(
        "**/api/v1/history*",
        lambda route: route.fulfill(
            status=200,
            content_type="text/html",
            body="<p class='text-gray-400 text-sm'>No predictions yet.</p>",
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
    page.route(
        "**/api/v1/history*",
        lambda route: route.fulfill(
            status=200,
            content_type="text/html",
            body="<p></p>",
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


def test_dashboard_scripts_match_the_pinned_versions(page: Page, live_server_url: str) -> None:
    """A real browser must accept every pinned hash and block a mismatched one."""
    _stub_empty(page)
    response = page.goto(f"{live_server_url}/")
    assert response is not None
    policy = response.headers["content-security-policy"]
    scripts = next(rule for rule in policy.split(";") if rule.strip().startswith("script-src "))
    assert {source for source in scripts.split() if source.startswith("https:")} == {
        f"https://cdnjs.cloudflare.com/ajax/libs/{name}/"
        for name in ("htmx", "alpinejs", "Chart.js")
    }
    for library, symbol in (("htmx", "htmx"), ("alpinejs", "Alpine"), ("Chart.js", "Chart")):
        version = page.evaluate("symbol => window[symbol].version", symbol)
        source = page.locator(f'script[src*="/libs/{library}/"]').get_attribute("src")
        assert source is not None and f"/{version}/" in source

    assert page.evaluate(
        """() => new Promise(resolve => {
            const script = document.createElement('script');
            script.src = document.querySelector('script[src*="/libs/htmx/"]').src;
            script.crossOrigin = 'anonymous';
            script.integrity = 'sha512-' + 'A'.repeat(86) + '==';
            script.onload = () => resolve(false);
            script.onerror = () => resolve(true);
            document.head.append(script);
        })"""
    )
