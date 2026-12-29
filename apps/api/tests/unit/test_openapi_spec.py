"""The committed OpenAPI spec is the API's contract: generated from the app, never edited by hand."""

import json
from pathlib import Path

import pytest
from openapi_spec_validator import validate

from img_classifier_api.app import app
from img_classifier_api.openapi_spec import SPEC_PATH, main, render

pytestmark = pytest.mark.unit


def test_the_committed_spec_matches_the_app() -> None:
    """Fails when a route or schema changed without `make openapi`, so clients never drift."""
    assert SPEC_PATH.read_text(encoding="utf-8") == render(app), "run `make openapi`"


def test_rendering_is_stable() -> None:
    """Two renders are byte-identical, so the drift check never fails on ordering alone."""
    assert render(app) == render(app)


@pytest.mark.parametrize(
    ("path", "method"),
    [
        ("/api/v1/predict", "post"),
        ("/api/v1/models", "get"),
        ("/api/v1/training/start", "post"),
        ("/health", "get"),
    ],
)
def test_the_spec_describes_the_api_routes(path: str, method: str) -> None:
    """The routes clients call are in the spec."""
    assert method in app.openapi()["paths"][path]


@pytest.mark.parametrize(
    ("written", "check", "code"),
    [
        ("current", True, 0),
        ("stale", True, 1),
        ("missing", True, 1),
        ("stale", False, 0),
    ],
    ids=[
        "check passes when current",
        "check fails when stale",
        "check fails when missing",
        "write",
    ],
)
def test_main_writes_or_checks_the_spec(
    tmp_path: Path, written: str, check: bool, code: int
) -> None:
    """`main` rewrites the file, or with `--check` exits non-zero when it differs from the app."""
    target = tmp_path / "openapi.json"
    if written == "current":
        target.write_text(render(app), encoding="utf-8")
    elif written == "stale":
        target.write_text("{}\n", encoding="utf-8")
    args = [str(target), "--check"] if check else [str(target)]

    assert main(args) == code
    if not check:
        assert target.read_text(encoding="utf-8") == render(app)


def _schemas() -> dict[str, dict]:
    """The component schemas FastAPI generates, which is JSON read from the app once."""
    return app.openapi()["components"]["schemas"]


def _reference(schema: dict) -> str | None:
    """The schema name a property points at, whether directly or as ``X | None``."""
    options = [schema, *schema.get("anyOf", [])]
    refs = [option["$ref"].rsplit("/", 1)[-1] for option in options if "$ref" in option]
    return refs[0] if refs else None


@pytest.mark.parametrize(
    ("field", "schema_name"),
    [("current_metrics", "TrainingMetrics"), ("final_results", "TrainingResults")],
)
def test_training_status_fields_are_named_schemas(field: str, schema_name: str) -> None:
    """Clients get typed models for training metrics, not loose JSON objects."""
    assert _reference(_schemas()["TrainingStatusResponse"]["properties"][field]) == schema_name


def _types(prop: dict) -> list[str]:
    """The JSON types a property allows, sorted, for ``number | None`` style unions."""
    return sorted(option["type"] for option in prop.get("anyOf", [prop]))


@pytest.mark.parametrize(
    ("schema_name", "not_scores"),
    [("TrainingMetrics", {"epoch"}), ("TrainingResults", {"model_path"})],
)
def test_training_scores_are_nullable_numbers(schema_name: str, not_scores: set[str]) -> None:
    """Every score is a number that may be missing, so a client never reads a made-up zero."""
    properties = _schemas()[schema_name]["properties"]

    scores = {name: _types(prop) for name, prop in properties.items() if name not in not_scores}

    assert set(map(tuple, scores.values())) == {("null", "number")}


@pytest.mark.parametrize("schema_name", ["TrainingMetrics", "TrainingResults"])
def test_training_schemas_reject_unknown_keys(schema_name: str) -> None:
    """The schemas are closed, so they describe exactly what the API sends."""
    assert _schemas()[schema_name]["additionalProperties"] is False


_EVENT_PATHS = [
    ("/api/v1/training/jobs/{job_id}/events", "TrainingStatusResponse"),
    ("/api/v1/datasets/download/{job_id}/events", "DownloadStatusResponse"),
]


def test_the_committed_spec_is_valid_openapi() -> None:
    """The spec declares OpenAPI 3.1, so it must use only 3.1 keywords (generators reject others)."""
    spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))

    validate(spec)


@pytest.mark.parametrize(("path", "payload"), _EVENT_PATHS)
def test_event_streams_describe_their_event_payload(path: str, payload: str) -> None:
    """The stream is plain text events; the description names the typed JSON in each data line."""
    response = app.openapi()["paths"][path]["get"]["responses"]["200"]

    assert response["content"]["text/event-stream"] == {"schema": {"type": "string"}}
    assert f"`{payload}`" in response["description"]


@pytest.mark.parametrize(("path", "payload"), _EVENT_PATHS)
@pytest.mark.parametrize("code", ["401", "404"])
def test_event_streams_declare_their_error_responses(path: str, payload: str, code: str) -> None:
    """The auth and unknown-job answers are in the spec as typed problem documents."""
    response = app.openapi()["paths"][path]["get"]["responses"][code]

    assert response["content"]["application/problem+json"]["schema"] == {
        "$ref": "#/components/schemas/Problem"
    }


def test_training_status_has_a_cancelled_state() -> None:
    """Deleting a job is announced as a terminal `cancelled` event, so clients must know it."""
    assert "cancelled" in _schemas()["JobStatus"]["enum"]


def test_only_training_jobs_can_be_cancelled() -> None:
    """Both job kinds end in completed or failed; only training also ends in cancelled."""
    schemas = _schemas()

    assert (
        sorted(schemas["JobStatus"]["enum"]),
        sorted(schemas["DownloadJobStatus"]["enum"]),
    ) == (
        ["cancelled", "completed", "failed", "queued", "running"],
        ["completed", "failed", "queued", "running"],
    )


def test_operation_ids_are_the_handler_names_and_unique() -> None:
    """Generated clients name their methods after these, so they must read well and not clash."""
    ids = [
        operation["operationId"]
        for item in app.openapi()["paths"].values()
        for operation in item.values()
    ]
    assert len(ids) == len(set(ids))
    assert [i for i in ids if "_api_v1_" in i or i.endswith(("_get", "_post", "_delete"))] == []


@pytest.mark.parametrize("code", ["400", "404", "500"])
def test_model_load_problems(code: str) -> None:
    """Document invalid names, missing model files and loader failures for both clients."""
    response = app.openapi()["paths"]["/api/v1/models/load"]["post"]["responses"][code]
    assert response["content"]["application/problem+json"]["schema"] == {
        "$ref": "#/components/schemas/Problem"
    }
    if code == "400":
        assert "discover" in response["description"]


@pytest.mark.parametrize(
    ("method", "route"),
    [
        pytest.param("get", "/models/{model_name}", id="metadata"),
        pytest.param("post", "/models/{model_name}/activate", id="activate"),
        pytest.param("delete", "/models/{model_name}", id="unload"),
    ],
)
def test_unknown_model_problem(method: str, route: str) -> None:
    """Expose the typed 404 for each operation that looks up a loaded model."""
    response = app.openapi()["paths"][f"/api/v1{route}"][method]["responses"]["404"]
    assert response["content"]["application/problem+json"]["schema"] == {
        "$ref": "#/components/schemas/Problem"
    }


@pytest.mark.parametrize(
    ("route", "code"),
    [
        pytest.param("/predict", "400", id="invalid-image"),
        pytest.param("/predict", "404", id="unknown-model"),
        pytest.param("/predict", "413", id="oversized-image"),
        pytest.param("/predict", "500", id="inference-failure"),
        pytest.param("/predict/batch", "400", id="too-many-files"),
        pytest.param("/predict/compare", "400", id="no-models"),
        pytest.param("/predict/compare", "413", id="oversized-comparison"),
    ],
)
def test_prediction_problem_contract(route: str, code: str) -> None:
    """Document request failures separately from per-file and per-model errors."""
    response = app.openapi()["paths"][f"/api/v1{route}"]["post"]["responses"][code]
    assert response["content"]["application/problem+json"]["schema"] == {
        "$ref": "#/components/schemas/Problem"
    }
