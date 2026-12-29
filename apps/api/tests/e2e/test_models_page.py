"""E2E tests for the Model Management page (/models-ui)."""

import json
import re

import pytest
from fixtures.api_responses import (
    DISCOVER_MODELS_RESPONSE,
    MODELS_EMPTY,
    MODELS_ONE_LOADED,
)
from playwright.sync_api import Page, expect

pytestmark = [pytest.mark.e2e, pytest.mark.serial]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _goto_models(page: Page, live_server_url: str, models_stub: dict) -> None:
    """Navigate to /models-ui with a given /api/v1/models stub pre-routed."""
    page.route(
        "**/api/v1/models",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(models_stub),
        ),
    )
    page.goto(f"{live_server_url}/models-ui")
    page.wait_for_load_state("networkidle")
    # Wait for Alpine.js to initialize and render x-if / x-for templates
    page.wait_for_function("window.Alpine !== undefined", timeout=10_000)


# ---------------------------------------------------------------------------
# Page structure
# ---------------------------------------------------------------------------


def test_models_page_heading_present(page: Page, live_server_url: str) -> None:
    """The 'Model Management' h1 heading is visible."""
    _goto_models(page, live_server_url, MODELS_EMPTY)
    expect(page.locator("h1")).to_contain_text("Model Management")


# ---------------------------------------------------------------------------
# Empty state
# ---------------------------------------------------------------------------


def test_empty_state_shows_no_models_text(page: Page, live_server_url: str) -> None:
    """When no models are loaded, the empty-state message is shown."""
    _goto_models(page, live_server_url, MODELS_EMPTY)
    expect(page.get_by_text("No models loaded")).to_be_visible(timeout=8_000)


# ---------------------------------------------------------------------------
# One loaded model
# ---------------------------------------------------------------------------


def test_loaded_model_card_shows_name(page: Page, live_server_url: str) -> None:
    """The model card displays the model name."""
    _goto_models(page, live_server_url, MODELS_ONE_LOADED)
    expect(page.locator(".model-card h3")).to_have_text("alzheimer_cnn_v1", timeout=8_000)


def test_loaded_model_card_shows_num_classes(page: Page, live_server_url: str) -> None:
    """The model card displays class count."""
    _goto_models(page, live_server_url, MODELS_ONE_LOADED)
    classes = page.locator(".model-card div:has(> span:text-is('Classes:'))")
    expect(classes).to_have_text(re.compile(r"Classes:\s*4"), timeout=8_000)


def test_loaded_model_card_shows_accuracy(page: Page, live_server_url: str) -> None:
    """The model card displays the accuracy percentage."""
    _goto_models(page, live_server_url, MODELS_ONE_LOADED)
    # Accuracy 0.947 → "94.7%"
    expect(page.get_by_text("94.7%")).to_be_visible(timeout=8_000)


def test_loaded_model_card_shows_input_shape(page: Page, live_server_url: str) -> None:
    """The model card displays the input shape."""
    _goto_models(page, live_server_url, MODELS_ONE_LOADED)
    # Input shape [176, 208, 3] → "176 × 208 × 3"
    expect(page.get_by_text("176 × 208 × 3")).to_be_visible(timeout=8_000)


def test_active_model_has_active_badge(page: Page, live_server_url: str) -> None:
    """The current active model's card displays the '✓ Active' badge."""
    _goto_models(page, live_server_url, MODELS_ONE_LOADED)
    expect(page.locator(".model-card .badge")).to_have_text("Active", timeout=8_000)


def test_activate_button_disabled_for_current_model(page: Page, live_server_url: str) -> None:
    """The Activate button is disabled when the model is already the active model."""
    _goto_models(page, live_server_url, MODELS_ONE_LOADED)
    # The activate button for the current model should be disabled
    activate_btn = page.locator("button:has-text('Activate')").first
    expect(activate_btn).to_be_disabled(timeout=8_000)


# ---------------------------------------------------------------------------
# Load model panel
# ---------------------------------------------------------------------------


def test_load_model_path_input_present(page: Page, live_server_url: str) -> None:
    """The Load Model path input is present."""
    _goto_models(page, live_server_url, MODELS_EMPTY)
    expect(page.locator("#model-path")).to_be_visible()


def test_load_model_button_disabled_when_input_empty(page: Page, live_server_url: str) -> None:
    """The Load Model button is disabled when the path input is empty."""
    _goto_models(page, live_server_url, MODELS_EMPTY)
    load_btn = page.locator("button:has-text('Load Model')")
    expect(load_btn).to_be_disabled(timeout=8_000)


def test_load_model_button_enables_after_filling_path(page: Page, live_server_url: str) -> None:
    """The Load Model button becomes enabled after a path is entered."""
    _goto_models(page, live_server_url, MODELS_EMPTY)
    page.fill("#model-path", "/path/to/model.keras")
    load_btn = page.locator("button:has-text('Load Model')")
    expect(load_btn).to_be_enabled(timeout=4_000)


# ---------------------------------------------------------------------------
# Discover models
# ---------------------------------------------------------------------------


def test_discover_button_present(page: Page, live_server_url: str) -> None:
    """The 'Discover Models' button is visible."""
    _goto_models(page, live_server_url, MODELS_EMPTY)
    # Use role=button to avoid strict mode violation (tips section also has "Discover Models" text)
    expect(page.get_by_role("button", name=re.compile(r"Discover Models"))).to_be_visible()


def test_discover_button_triggers_api_call(page: Page, live_server_url: str) -> None:
    """Clicking Discover Models fires a request to /api/v1/models/discover."""
    _goto_models(page, live_server_url, MODELS_EMPTY)

    discover_called: list[bool] = []

    def handle_discover(route) -> None:
        discover_called.append(True)
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(DISCOVER_MODELS_RESPONSE),
        )

    page.route("**/api/v1/models/discover", handle_discover)
    page.get_by_role("button", name=re.compile(r"Discover Models")).click()
    page.wait_for_load_state("networkidle")
    assert discover_called, "Expected /api/v1/models/discover to have been requested"


# ---------------------------------------------------------------------------
# Unload confirmation dialog
# ---------------------------------------------------------------------------


def test_unload_button_opens_confirmation_dialog(page: Page, live_server_url: str) -> None:
    """Clicking the Unload button shows the confirmation dialog with the model name."""
    _goto_models(page, live_server_url, MODELS_ONE_LOADED)
    unload_btn = page.locator("button:has-text('Unload')").first
    unload_btn.click()
    # Dialog should show the model name in bold
    dialog_text = page.locator("text=Unload Model?")
    expect(dialog_text).to_be_visible(timeout=4_000)
    expect(page.locator("strong[x-text='confirmUnloadName']")).to_have_text("alzheimer_cnn_v1")


def test_cancel_button_dismisses_unload_dialog(page: Page, live_server_url: str) -> None:
    """Clicking Cancel in the unload dialog hides it."""
    _goto_models(page, live_server_url, MODELS_ONE_LOADED)
    page.locator("button:has-text('Unload')").first.click()
    expect(page.locator("text=Unload Model?")).to_be_visible()

    page.locator("button:has-text('Cancel')").click()
    expect(page.locator("text=Unload Model?")).to_be_hidden(timeout=4_000)


@pytest.mark.parametrize("action", ["unload", "activate", "dashboard", "selector"])
@pytest.mark.parametrize(
    ("alias", "segment"),
    [("brain#2", "brain%232"), ("brain?2", "brain%3F2"), ("brain%232", "brain%25232")],
)
def test_model_action_preserves_alias(
    page: Page, live_server_url: str, action: str, alias: str, segment: str
) -> None:
    """The selected alias must never address its prefix or a decoded sibling."""
    model = MODELS_ONE_LOADED["models"][0]
    inventory = {
        "current_model": "brain",
        "models": [dict(model, name=name) for name in ("brain", alias)],
    }
    page.route("**/api/v1/models/**", lambda route: route.fulfill(json={"message": "ok"}))
    if action == "dashboard":
        page.route("**/api/v1/models", lambda route: route.fulfill(json=inventory))
        page.goto(live_server_url)
    else:
        _goto_models(page, live_server_url, inventory)
    card = page.locator(".model-card").filter(has_text=alias)
    expect(card).to_be_visible()
    method = "DELETE" if action == "unload" else "POST"
    with page.expect_request(lambda request: request.method == method) as sent:
        if action == "unload":
            card.get_by_role("button", name="Unload").click()
            dialog = page.locator('[x-show="confirmUnloadName"]')
            expect(dialog.locator("strong")).to_have_text(alias)
            dialog.get_by_role("button", name="Unload", exact=True).click()
        elif action == "activate":
            card.get_by_role("button", name="Activate").click()
        elif action == "dashboard":
            card.click()
        else:
            page.evaluate("name => modelSelector().activateModel(name)", alias)
    suffix = "" if action == "unload" else "/activate"
    assert sent.value.url == f"{live_server_url}/api/v1/models/{segment}{suffix}"


def _delay_startup_selection(page: Page) -> None:
    """Hold the first inventory response until the page finishes unloading."""
    page.add_init_script("""
        const originalFetch = window.fetch;
        window.fetch = (url, ...options) => {
            if (url !== "/api/v1/models") return originalFetch(url, ...options);
            window.fetch = originalFetch;
            return new Promise(resolve => {
                window.finishStartup = () => resolve({
                    ok: true,
                    json: () => ({current_model: "middle"})
                });
            });
        };
    """)


@pytest.mark.parametrize("delayed", [False, True], ids=["normal", "late-startup"])
@pytest.mark.parametrize(
    ("delete_status", "refresh_status", "expected"),
    [
        pytest.param(200, 200, "zulu", id="registration-order"),
        pytest.param(200, 503, None, id="refresh-unavailable"),
        pytest.param(503, 200, "middle", id="delete-refused"),
    ],
)
def test_unload_uses_authoritative_selection(
    page: Page,
    live_server_url: str,
    delete_status: int,
    refresh_status: int,
    expected: str | None,
    delayed: bool,
) -> None:
    """Never guess the active model from a sorted list after deleting the current one."""
    if delayed:
        _delay_startup_selection(page)
    model = MODELS_ONE_LOADED["models"][0]
    first, active, last = [dict(model, name=name) for name in ("alpha", "middle", "zulu")]
    _goto_models(
        page, live_server_url, {"models": [first, active, last], "current_model": "middle"}
    )
    page.route(
        "**/api/v1/models",
        lambda route: route.fulfill(
            status=refresh_status, json={"models": [first, last], "current_model": "zulu"}
        ),
    )
    page.route(
        "**/api/v1/models/middle",
        lambda route: route.fulfill(status=delete_status, json={"message": "unload"}),
    )
    cards = page.locator(".model-card")
    selected = cards.filter(has_text="middle")
    selected.get_by_role("button", name="Unload").click()
    dialog = page.locator('[x-show="confirmUnloadName"]')
    with page.expect_response(lambda res: res.request.method == "DELETE"):
        dialog.get_by_role("button", name="Unload", exact=True).click()
    if delete_status != 200:
        expect(page.get_by_text("Failed to unload middle", exact=True)).to_be_visible()
    expect(selected).to_have_count(int(delete_status != 200))
    if expected is None:
        expect(page.locator(".model-card-active")).to_have_count(0)
        expect(page.get_by_text("Failed to load models", exact=True)).to_be_visible()
    else:
        expect(page.locator(".model-card-active h3")).to_have_text(expected)
    assert page.evaluate('Alpine.store("app").activeModel') == expected
    if delayed:
        page.evaluate("window.finishStartup()")
        assert page.evaluate('Alpine.store("app").activeModel') == expected
