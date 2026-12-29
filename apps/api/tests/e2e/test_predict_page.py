"""E2E tests for the Single Image Prediction page (/predict)."""

import json

import pytest
from fixtures.api_responses import (
    MODELS_EMPTY,
    MODELS_ONE_LOADED,
    MODELS_TWO_LOADED,
    PREDICTION_RESULT,
)
from fixtures.test_image import create_png_1x1
from playwright.sync_api import FilePayload, Page, Route, expect

pytestmark = [pytest.mark.e2e, pytest.mark.serial]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _goto_predict(page: Page, live_server_url: str, models_stub: dict) -> None:
    page.route(
        "**/api/v1/models",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(models_stub),
        ),
    )
    page.goto(f"{live_server_url}/predict")
    page.wait_for_load_state("networkidle")
    # Wait for Alpine.js to initialize and render x-if / x-for templates
    page.wait_for_function("window.Alpine !== undefined", timeout=10_000)


def _upload_test_image(page: Page, tmp_path) -> None:
    """Write a minimal PNG to disk and set it on the hidden file input."""
    img_path = tmp_path / "test.png"
    img_path.write_bytes(create_png_1x1())
    page.locator("input[type='file'][accept='image/*']").set_input_files(str(img_path))


# ---------------------------------------------------------------------------
# Page structure
# ---------------------------------------------------------------------------


def test_predict_heading_present(page: Page, live_server_url: str) -> None:
    """The 'Single Image Prediction' h1 is visible."""
    _goto_predict(page, live_server_url, MODELS_EMPTY)
    expect(page.locator("h1")).to_contain_text("Single Image Prediction")


def test_upload_zone_visible(page: Page, live_server_url: str) -> None:
    """The upload drop zone is visible on the page."""
    _goto_predict(page, live_server_url, MODELS_EMPTY)
    expect(page.get_by_text("Click to upload or drag & drop")).to_be_visible(timeout=10_000)


def test_no_models_warning_shows_link_to_models_ui(page: Page, live_server_url: str) -> None:
    """When no models are loaded, a link to /models-ui is shown."""
    _goto_predict(page, live_server_url, MODELS_EMPTY)
    page.wait_for_load_state("networkidle")
    link = page.locator("a[href='/models-ui']").filter(has_text="Load one")
    expect(link).to_be_visible(timeout=8_000)


# ---------------------------------------------------------------------------
# Model selector
# ---------------------------------------------------------------------------


def test_model_select_has_options_when_model_loaded(page: Page, live_server_url: str) -> None:
    """The model <select> has an option for the loaded model."""
    _goto_predict(page, live_server_url, MODELS_ONE_LOADED)
    page.wait_for_load_state("networkidle")
    option = page.locator("select option[value='alzheimer_cnn_v1']")
    expect(option).to_be_attached(timeout=8_000)


# ---------------------------------------------------------------------------
# File upload
# ---------------------------------------------------------------------------


def test_file_upload_shows_preview_image(page: Page, live_server_url: str, tmp_path) -> None:
    """Uploading a file renders a preview <img> tag in the upload zone."""
    _goto_predict(page, live_server_url, MODELS_EMPTY)
    _upload_test_image(page, tmp_path)
    # The preview img should appear inside the upload zone
    expect(page.locator(".upload-zone img")).to_be_visible(timeout=6_000)


def test_clear_button_resets_preview(page: Page, live_server_url: str, tmp_path) -> None:
    """Clicking 'Clear' removes the preview image and restores the placeholder."""
    _goto_predict(page, live_server_url, MODELS_EMPTY)
    _upload_test_image(page, tmp_path)
    expect(page.locator(".upload-zone img")).to_be_visible(timeout=6_000)

    page.locator("button:has-text('Clear')").click()
    expect(page.locator(".upload-zone img")).to_be_hidden(timeout=4_000)
    expect(page.get_by_text("Click to upload or drag & drop")).to_be_visible()
    expect(page.locator('input[type="file"]')).to_have_value("")


# ---------------------------------------------------------------------------
# Classify button state
# ---------------------------------------------------------------------------


def test_classify_button_disabled_without_model_selection(
    page: Page, live_server_url: str, tmp_path
) -> None:
    """Classify Image button stays disabled when no model is selected."""
    _goto_predict(page, live_server_url, MODELS_ONE_LOADED)
    _upload_test_image(page, tmp_path)
    # Deselect model (select the blank option)
    page.select_option("select", value="")
    classify_btn = page.locator("button:has-text('Classify Image')")
    expect(classify_btn).to_be_disabled(timeout=4_000)


def test_classify_button_enabled_with_file_and_model(
    page: Page, live_server_url: str, tmp_path
) -> None:
    """Classify Image button is enabled when both file and model are selected."""
    _goto_predict(page, live_server_url, MODELS_ONE_LOADED)
    page.wait_for_load_state("networkidle")
    _upload_test_image(page, tmp_path)
    # Select the model
    page.select_option("select", value="alzheimer_cnn_v1")
    classify_btn = page.locator("button:has-text('Classify Image')")
    expect(classify_btn).to_be_enabled(timeout=4_000)


# ---------------------------------------------------------------------------
# Prediction result
# ---------------------------------------------------------------------------


def test_predict_result_card_visible_after_successful_classify(
    page: Page, live_server_url: str, tmp_path
) -> None:
    """After a successful prediction, the Result card is visible."""
    _goto_predict(page, live_server_url, MODELS_ONE_LOADED)
    page.route(
        "**/api/v1/predict*",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(PREDICTION_RESULT),
        ),
    )
    page.wait_for_load_state("networkidle")
    _upload_test_image(page, tmp_path)
    page.select_option("select", value="alzheimer_cnn_v1")
    page.locator("button:has-text('Classify Image')").click()

    result_card = page.locator(".card").filter(has_text="Result").first
    expect(result_card).to_be_visible(timeout=10_000)


def test_predict_result_shows_class_name(page: Page, live_server_url: str, tmp_path) -> None:
    """The result card displays the predicted class name."""
    _goto_predict(page, live_server_url, MODELS_ONE_LOADED)
    page.route(
        "**/api/v1/predict*",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(PREDICTION_RESULT),
        ),
    )
    page.wait_for_load_state("networkidle")
    _upload_test_image(page, tmp_path)
    page.select_option("select", value="alzheimer_cnn_v1")
    page.locator("button:has-text('Classify Image')").click()

    expect(page.locator("p.text-4xl")).to_have_text("NonDemented", timeout=10_000)


def test_predict_result_shows_confidence_bar(page: Page, live_server_url: str, tmp_path) -> None:
    """The result card renders the confidence bar element."""
    _goto_predict(page, live_server_url, MODELS_ONE_LOADED)
    page.route(
        "**/api/v1/predict*",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(PREDICTION_RESULT),
        ),
    )
    page.wait_for_load_state("networkidle")
    _upload_test_image(page, tmp_path)
    page.select_option("select", value="alzheimer_cnn_v1")
    page.locator("button:has-text('Classify Image')").click()

    expect(page.locator(".confidence-bar")).to_be_visible(timeout=10_000)


def test_predict_result_shows_probability_rows(page: Page, live_server_url: str, tmp_path) -> None:
    """All four class probability rows are rendered in the result card."""
    _goto_predict(page, live_server_url, MODELS_ONE_LOADED)
    page.route(
        "**/api/v1/predict*",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(PREDICTION_RESULT),
        ),
    )
    page.wait_for_load_state("networkidle")
    _upload_test_image(page, tmp_path)
    page.select_option("select", value="alzheimer_cnn_v1")
    page.locator("button:has-text('Classify Image')").click()

    # Wait for result to render
    expect(page.locator("p.text-4xl")).to_have_text("NonDemented", timeout=10_000)

    labels = page.locator("span.w-32")
    expect(labels).to_have_count(len(PREDICTION_RESULT["probabilities"]), timeout=4_000)
    assert set(labels.all_inner_texts()) == set(PREDICTION_RESULT["probabilities"])


def test_classify_another_clears_result(page: Page, live_server_url: str, tmp_path) -> None:
    """Clicking 'Classify another image' clears the result card."""
    _goto_predict(page, live_server_url, MODELS_ONE_LOADED)
    page.route(
        "**/api/v1/predict*",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(PREDICTION_RESULT),
        ),
    )
    page.wait_for_load_state("networkidle")
    _upload_test_image(page, tmp_path)
    page.select_option("select", value="alzheimer_cnn_v1")
    page.locator("button:has-text('Classify Image')").click()
    expect(page.locator("p.text-4xl")).to_have_text("NonDemented", timeout=10_000)

    page.locator("button:has-text('Classify another image')").click()
    expect(page.locator(".card").filter(has_text="Result")).to_be_hidden(timeout=4_000)
    expect(page.get_by_text("Click to upload or drag & drop")).to_be_visible()


def test_predict_error_banner_shown_on_api_failure(
    page: Page, live_server_url: str, tmp_path
) -> None:
    """An error banner appears when the predict API returns a 500."""
    _goto_predict(page, live_server_url, MODELS_ONE_LOADED)
    page.route(
        "**/api/v1/predict*",
        lambda route: route.fulfill(
            status=500,
            content_type="application/json",
            body=json.dumps({"detail": "Internal server error"}),
        ),
    )
    page.wait_for_load_state("networkidle")
    _upload_test_image(page, tmp_path)
    page.select_option("select", value="alzheimer_cnn_v1")
    page.locator("button:has-text('Classify Image')").click()

    # Error div has x-show="error" and x-text="error"
    error_div = page.locator("[x-show='error']").filter(has_text="Internal server error")
    expect(error_div).to_be_visible(timeout=8_000)


# ---------------------------------------------------------------------------
# WebSocket Live badge
# ---------------------------------------------------------------------------


def test_ws_live_badge_visible_when_connected(page: Page, live_server_url: str) -> None:
    """The ⚡ Live badge is shown in the upload card when WS is connected."""
    _goto_predict(page, live_server_url, MODELS_EMPTY)
    # The badge is rendered with x-show="wsConnected" which mirrors WS state
    badge = page.locator("span.badge:has-text('Live')")
    expect(badge).to_be_visible(timeout=12_000)


def test_prediction_scripts_without_cdn(page: Page, live_server_url: str) -> None:
    """Prediction must initialise with both external script providers offline."""
    page.route("https://**/*", lambda route: route.abort())
    response = page.goto(f"{live_server_url}/predict")
    assert response is not None
    assert page.evaluate(
        "() => [window.htmx?.version, window.Alpine?.version, window.Chart?.version]"
    ) == ["1.9.10", "3.13.5", "4.4.1"]
    policy = response.headers["content-security-policy"]
    assert "https://unpkg.com" not in policy
    assert "https://cdn.jsdelivr.net" not in policy


@pytest.mark.parametrize(
    "success", [pytest.param(True, id="success"), pytest.param(False, id="503")]
)
def test_pending_prediction_inputs(page: Page, live_server_url: str, success: bool) -> None:
    """A second request must keep its original preview, session settings and model."""
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    pending: list[Route] = []
    page.route("**/api/v1/models", lambda route: route.fulfill(json=MODELS_TWO_LOADED))
    page.route("**/api/v1/predict?*", lambda route: pending.append(route))
    page.route("**/api/v1/predict?*", lambda route: route.fulfill(json=PREDICTION_RESULT), times=1)
    page.clock.install()
    page.goto(f"{live_server_url}/predict")
    upload = page.locator('input[type="file"]')
    upload.set_input_files(
        {"name": "first.png", "mimeType": "image/png", "buffer": create_png_1x1()}
    )
    model = page.get_by_label("Model", exact=True)
    model.select_option(value=MODELS_TWO_LOADED["current_model"])
    classify = page.get_by_role("button", name="Classify Image", exact=True)
    with page.expect_request("**/api/v1/predict?*"):
        classify.click()
    another = page.get_by_role("button", name="Classify another image")
    expect(another).to_be_visible()
    result = page.get_by_role("heading", name="Result", exact=True)
    chart = page.locator("#prob-chart")
    expect(result).to_be_visible()
    expect(chart).to_be_visible()
    progress = page.locator('[x-show="isProcessing"] .prob-bar')
    assert progress.evaluate("bar => bar.style.width") == "0%"
    with page.expect_request("**/api/v1/predict?*"):
        classify.click()
    expect(result).to_be_hidden()
    expect(chart).to_be_hidden()
    page.clock.fast_forward(1000)
    assert progress.evaluate("bar => bar.style.width") == "40%"
    zone = page.locator(".upload-zone")
    source = zone.locator("img").get_attribute("src")
    zone.dispatch_event("dragover")
    assert "border-primary" not in zone.evaluate("element => Array.from(element.classList)")
    zone.evaluate(
        """zone => {
            const dataTransfer = new DataTransfer();
            dataTransfer.items.add(new File(["replacement"], "second.png", {type: "image/png"}));
            zone.dispatchEvent(new DragEvent("drop", {dataTransfer, bubbles: true}));
        }"""
    )
    expect(zone.locator("img")).to_have_attribute("alt", "first.png")
    cards = page.locator(".model-card")
    expect(cards).to_have_count(len(MODELS_TWO_LOADED["models"]))
    controls = (
        upload,
        another,
        model,
        page.get_by_role("button", name="Clear", exact=True),
        page.get_by_role("checkbox", name="Save to history"),
        page.get_by_label("Session tag"),
        *cards.all(),
    )
    for control in controls:
        expect(control).to_be_disabled()
    (route,) = pending
    if success:
        route.fulfill(json=PREDICTION_RESULT)
    else:
        route.fulfill(status=503, json={"detail": "Unavailable"})
        expect(page.get_by_role("alert").filter(has_text="Unavailable").first).to_be_visible()
    expect(classify).to_be_enabled()
    if success:
        expect(result).to_be_visible()
        assert not errors
        expect(chart).to_be_visible()
    else:
        expect(result).to_be_hidden()
        expect(chart).to_be_hidden()
    previews = page.get_by_alt_text("first.png", exact=True)
    expect(previews).to_have_count(3 if success else 2)
    assert all(image.get_attribute("src") == source for image in previews.all())
    for control in controls:
        expect(control).to_be_enabled()
    cards.last.press("Enter")
    expect(model).to_have_value(MODELS_TWO_LOADED["models"][-1]["name"])
    expect(result).to_be_hidden()
    expect(chart).to_be_hidden()
    with page.expect_request("**/api/v1/predict?*"):
        classify.click()
    expect(page.get_by_role("button", name="Classifying…")).to_be_disabled()
    next_model = MODELS_TWO_LOADED["models"][-1]["name"]
    page.evaluate(
        """() => Chart.register({
            id: 'verify-retry',
            afterUpdate(chart) {
                chart.canvas.dataset.topClass = chart.data.labels[0];
            }
        })"""
    )
    recovered = {
        "model_name": next_model,
        "class_name": "sample",
        "confidence": 0.75,
        "probabilities": {"other": 0.25, "sample": 0.75},
    }
    _, retry = pending
    retry.fulfill(json=recovered)
    expect(chart).to_have_attribute("data-top-class", recovered["class_name"])
    assert chart.evaluate("canvas => Chart.getChart(canvas).data.datasets[0].data") == [75, 25]
    expect(result).to_be_visible()
    expect(chart).to_be_visible()
    expect(page.get_by_text(f"Model: {next_model}", exact=True)).to_be_visible()
    expect(previews).to_have_count(4 if success else 3)
    assert not errors


@pytest.mark.parametrize("first_ready", [True, False], ids=["displayed", "pending"])
def test_preview_order(page: Page, live_server_url: str, first_ready: bool) -> None:
    """A replacement must never show a previous image under its own filename."""
    page.route("**/api/v1/models", lambda route: route.fulfill(json=MODELS_TWO_LOADED))
    page.goto(f"{live_server_url}/predict")
    page.evaluate("""() => {
        window.previews = {};
        window.utils.createImagePreview = file =>
            new Promise(resolve => { window.previews[file.name] = resolve; });
    }""")
    upload = page.locator('input[type="file"]')
    first: FilePayload = {"name": "first.png", "mimeType": "image/png", "buffer": create_png_1x1()}
    upload.set_input_files(first)
    if first_ready:
        page.evaluate("window.previews['first.png']('/first.png')")
        expect(page.get_by_alt_text("first.png")).to_have_attribute("src", "/first.png")
    upload.set_input_files({**first, "name": "second.png"})
    second = page.get_by_alt_text("second.png")
    expect(second).to_have_count(0)
    page.evaluate("window.previews['second.png']('/second.png')")
    expect(second).to_have_attribute("src", "/second.png")
    if not first_ready:
        page.evaluate("window.previews['first.png']('/first.png')")
        page.evaluate("() => Alpine.nextTick()")
        expect(second).to_have_attribute("src", "/second.png")


@pytest.mark.parametrize("replace", [False, True], ids=["retry", "superseded"])
def test_failed_preview(page: Page, live_server_url: str, replace: bool) -> None:
    """A failed read only clears its own selection and permits immediate retry."""
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/api/v1/models", lambda route: route.fulfill(json=MODELS_TWO_LOADED))
    page.goto(f"{live_server_url}/predict")
    page.evaluate("""() => {
        const read = FileReader.prototype.readAsDataURL;
        FileReader.prototype.readAsDataURL = function () {
            FileReader.prototype.readAsDataURL = read;
            window.failRead = () => this.dispatchEvent(new ProgressEvent("error"));
        };
    }""")
    upload = page.locator('input[type="file"]')
    image: FilePayload = {
        "name": "private.png",
        "mimeType": "image/png",
        "buffer": create_png_1x1(),
    }
    upload.set_input_files(image)
    if replace:
        upload.set_input_files({**image, "name": "next.png"})
        expect(page.get_by_alt_text("next.png")).to_be_visible()
    page.evaluate("window.failRead()")
    page.evaluate("() => Alpine.nextTick()")
    banner = page.locator('[x-show="error"]')
    if not replace:
        expect(banner).to_have_text(
            "Could not read the image. Select it again or choose another file."
        )
        expect(upload).to_have_value("")
        expect(page.get_by_role("button", name="Classify Image")).to_have_count(0)
        upload.set_input_files(image)
    expect(page.get_by_alt_text("next.png" if replace else "private.png")).to_be_visible()
    expect(banner).to_be_hidden()
    assert not errors
