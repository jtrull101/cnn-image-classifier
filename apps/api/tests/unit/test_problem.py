"""Every error the API sends is an RFC 9457 `application/problem+json` document."""

from http import HTTPStatus
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from img_classifier_api import problem
from img_classifier_api.app import app as real_app
from img_classifier_api.problem import PROBLEM_MEDIA_TYPE, FieldError, Problem, ProblemError

pytestmark = pytest.mark.unit

_SECRET = "/srv/private/data.keras: INSERT INTO prediction_history"


class _Body(BaseModel):
    """A request body with a required field, to provoke validation errors."""

    name: str
    count: int


def _build_app() -> FastAPI:
    """A small app wired like the real one, with routes that fail in each way."""
    app = FastAPI()
    problem.install(app)

    @app.get("/missing")
    def missing() -> None:
        """Fail with a plain HTTPException."""
        raise HTTPException(404, "Model not found: m1")

    @app.get("/protected")
    def protected() -> None:
        """Fail like the auth dependency does, with a challenge header."""
        raise HTTPException(401, "Missing token", headers={"WWW-Authenticate": "Bearer"})

    @app.get("/coded")
    def coded() -> None:
        """Fail with a machine-readable code."""
        raise ProblemError(503, "Kaggle credentials are not configured", code="secret_not_found")

    @app.get("/boom")
    def boom() -> None:
        """Fail with an unexpected exception whose text must not reach the client."""
        raise RuntimeError(_SECRET)

    @app.post("/items")
    def items(body: _Body) -> _Body:
        """Echo a valid body."""
        return body

    return app


@pytest.fixture
def client() -> TestClient:
    """A client that keeps server errors as responses."""
    return TestClient(_build_app(), raise_server_exceptions=False)


def _problem(response: Any) -> dict[str, Any]:
    """The response body, after checking it is served as a problem document."""
    assert response.headers["content-type"].split(";")[0] == PROBLEM_MEDIA_TYPE
    return response.json()


@pytest.mark.parametrize(
    ("path", "status", "title", "detail"),
    [
        pytest.param("/missing", 404, "Not Found", "Model not found: m1", id="http-exception"),
        pytest.param("/no-such-route", 404, "Not Found", "Not Found", id="unknown-route"),
    ],
)
def test_http_errors_become_problem_documents(
    client: TestClient, path: str, status: int, title: str, detail: str
) -> None:
    """The status, a short title, the specific detail and the request path are all present."""
    response = client.get(path)

    assert response.status_code == status
    assert _problem(response) == {
        "type": "about:blank",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": path,
    }


def test_the_wrong_method_keeps_its_allow_header(client: TestClient) -> None:
    """Headers the framework sets, such as `Allow`, survive the conversion."""
    response = client.post("/missing")

    assert (response.status_code, response.headers["allow"]) == (405, "GET")
    assert _problem(response)["title"] == "Method Not Allowed"


def test_the_auth_challenge_header_is_kept(client: TestClient) -> None:
    """A 401 still tells the client how to authenticate."""
    response = client.get("/protected")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert _problem(response)["detail"] == "Missing token"


def test_a_problem_error_adds_its_code(client: TestClient) -> None:
    """Machine-readable codes go in an extension member; `detail` stays a readable string."""
    body = _problem(client.get("/coded"))

    assert (body["status"], body["code"], body["detail"]) == (
        503,
        "secret_not_found",
        "Kaggle credentials are not configured",
    )


def test_invalid_requests_list_each_field_without_echoing_input(client: TestClient) -> None:
    """422 names each bad field and why, and never repeats what the client sent."""
    response = client.post("/items", json={"name": 7, "count": "x", "token": _SECRET})

    body = _problem(response)

    assert response.status_code == 422
    assert body["title"] == HTTPStatus(422).phrase
    assert body["detail"] == "The request is invalid"
    assert sorted(error["location"] for error in body["errors"]) == ["body.count", "body.name"]
    assert all(set(error) == {"location", "message", "type"} for error in body["errors"])
    assert _SECRET not in response.text


def test_unexpected_failures_reach_clients_as_a_fixed_message(client: TestClient) -> None:
    """The exception text stays in the log, not the response."""
    response = client.get("/boom")

    body = _problem(response)

    assert response.status_code == 500
    assert body["detail"] == "Internal server error"
    assert _SECRET not in response.text


def test_the_problem_models_are_immutable() -> None:
    """A problem document is a value; it is copied, never edited."""
    assert Problem.model_config.get("frozen") is True
    assert FieldError.model_config.get("frozen") is True


def _error_responses(spec: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """Every declared 4xx and 5xx response in the spec, with its path and status code."""
    return [
        (path, code, response)
        for path, operations in spec["paths"].items()
        for operation in operations.values()
        for code, response in operation["responses"].items()
        if code[0] in "45"
    ]


def test_every_declared_error_response_is_a_problem_document() -> None:
    """The contract clients generate SDKs from says errors are `application/problem+json`."""
    spec = real_app.openapi()

    declared = _error_responses(spec)

    assert declared
    for path, code, response in declared:
        assert response["content"] == {
            PROBLEM_MEDIA_TYPE: {"schema": {"$ref": "#/components/schemas/Problem"}}
        }, (path, code)


def test_the_old_error_schemas_are_gone() -> None:
    """One error schema, so SDKs have one error type."""
    schemas = real_app.openapi()["components"]["schemas"]

    assert "Problem" in schemas
    assert not {
        "ErrorDetail",
        "HTTPValidationError",
        "ValidationError",
        "SecretStoreProblem",
    } & set(schemas)


def test_the_real_app_answers_unknown_routes_with_a_problem() -> None:
    """The handlers are installed on the application, not just on test apps."""
    response = TestClient(real_app).get("/no-such-route")

    assert _problem(response)["status"] == 404
