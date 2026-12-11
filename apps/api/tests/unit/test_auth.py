"""The API accepts only tokens its Keycloak issued, and checks the role each route needs."""

import time
from collections.abc import Iterator
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from jwt import PyJWKClient, PyJWKClientConnectionError
from oidc_tokens import AUDIENCE, CREATOR_ROLE, ISSUER, KEY_ID, USER_ROLE, Signer
from starlette.websockets import WebSocketDisconnect

from img_classifier_api.app import app
from img_classifier_api.auth import AuthConfigurationError, load_oidc_settings

pytestmark = pytest.mark.unit

_SIGNER = Signer.generate()
_OTHER_SIGNER = Signer.generate()
_NOW = int(time.time())
_READ = "/api/models"
_WRITE = "/api/models/missing"


@pytest.fixture(autouse=True)
def _keycloak(monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn authentication on, with the test signer's keys in place of Keycloak's."""
    _SIGNER.trust(monkeypatch)


@pytest.fixture
def client() -> Iterator[TestClient]:
    """A client of the real application."""
    yield TestClient(app, raise_server_exceptions=False)


def _bearer(token: str) -> dict[str, str]:
    """The Authorization header carrying ``token``."""
    return {"Authorization": f"Bearer {token}"}


def _hs256_signed_with_nothing_secret() -> str:
    """A symmetric token, which must never be accepted whatever its claims."""
    claims = {"iss": ISSUER, "aud": AUDIENCE, "exp": _NOW + 300, "roles": [CREATOR_ROLE]}
    return jwt.encode(claims, "x" * 32, algorithm="HS256", headers={"kid": KEY_ID})


@pytest.mark.parametrize(
    "token",
    [
        pytest.param("not-a-jwt", id="garbage->401"),
        pytest.param(_OTHER_SIGNER.token(USER_ROLE), id="other-key->401"),
        pytest.param(_SIGNER.token(USER_ROLE, exp=_NOW - 60), id="expired->401"),
        pytest.param(_SIGNER.token(USER_ROLE, exp=None), id="no-expiry->401"),
        pytest.param(_SIGNER.token(USER_ROLE, iss="https://evil/realms/test"), id="issuer->401"),
        pytest.param(_SIGNER.token(USER_ROLE, iss=None), id="no-issuer->401"),
        pytest.param(_SIGNER.token(USER_ROLE, aud="health-scan-ai-api"), id="audience->401"),
        pytest.param(_SIGNER.token(USER_ROLE, aud=None), id="no-audience->401"),
        pytest.param(_hs256_signed_with_nothing_secret(), id="hs256->401"),
    ],
)
def test_a_token_that_is_not_ours_is_refused(client: TestClient, token: str) -> None:
    """Every defect in a token gives 401 with a Bearer challenge."""
    response = client.get(_READ, headers=_bearer(token))

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="none->401"),
        pytest.param({"X-API-Key": "anything"}, id="old-api-key->401"),
        pytest.param({"Authorization": "Basic dXNlcjpwdw=="}, id="basic->401"),
    ],
)
def test_a_request_without_a_bearer_token_is_refused(
    client: TestClient, headers: dict[str, str]
) -> None:
    """Only a bearer token authenticates."""
    assert client.get(_READ, headers=headers).status_code == 401


@pytest.mark.parametrize(
    ("method", "path", "roles", "status"),
    [
        pytest.param("GET", _READ, [USER_ROLE], 200, id="user-reads->200"),
        pytest.param("GET", _READ, [CREATOR_ROLE], 200, id="creator-reads->200"),
        pytest.param("GET", _READ, [], 403, id="no-role-reads->403"),
        pytest.param("GET", _READ, ["DOCTOR"], 403, id="other-apps-role->403"),
        pytest.param("DELETE", _WRITE, [USER_ROLE], 403, id="user-deletes-model->403"),
        pytest.param("DELETE", _WRITE, [CREATOR_ROLE], 404, id="creator-deletes-model->404"),
        pytest.param("DELETE", "/api/datasets/x", [USER_ROLE], 403, id="user-dataset->403"),
        pytest.param("DELETE", "/api/training/jobs/x", [USER_ROLE], 403, id="user-training->403"),
        pytest.param("DELETE", "/api/history/999999", [USER_ROLE], 404, id="user-history->404"),
    ],
)
def test_the_role_decides_what_a_valid_token_may_do(
    client: TestClient, method: str, path: str, roles: list[str], status: int
) -> None:
    """Users read and predict; only creators change models, datasets and training jobs."""
    response = client.request(method, path, headers=_bearer(_SIGNER.token(*roles)))

    assert response.status_code == status


@pytest.mark.parametrize(
    "claim",
    [
        pytest.param(None, id="missing->403"),
        pytest.param("classifier-user", id="string-not-list->403"),
        pytest.param({"classifier-user": True}, id="object->403"),
        pytest.param([1, None], id="not-strings->403"),
    ],
)
def test_a_malformed_roles_claim_grants_nothing(client: TestClient, claim: Any) -> None:
    """Only a list of role names counts."""
    token = _SIGNER.token(roles=claim)

    assert client.get(_READ, headers=_bearer(token)).status_code == 403


def test_the_role_names_are_configurable(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A realm that names its roles differently is configured, not patched."""
    monkeypatch.setenv("IMG_CLASSIFIER_USER_ROLE", "reader")

    assert client.get(_READ, headers=_bearer(_SIGNER.token("reader"))).status_code == 200
    assert client.get(_READ, headers=_bearer(_SIGNER.token(USER_ROLE))).status_code == 403


def test_unreachable_signing_keys_give_503_not_access(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With Keycloak down the API says so and lets nobody in."""

    def _down(self: PyJWKClient) -> dict[str, Any]:
        raise PyJWKClientConnectionError("connection refused")

    monkeypatch.setattr(PyJWKClient, "fetch_data", _down)
    monkeypatch.setenv("IMG_CLASSIFIER_OIDC_JWKS_URL", "https://down.test/certs")

    response = client.get(_READ, headers=_bearer(_SIGNER.token(USER_ROLE)))

    assert response.status_code == 503
    assert "connection refused" not in response.text


def test_health_needs_no_token(client: TestClient) -> None:
    """Load balancers check health without signing in."""
    assert client.get("/health").status_code == 200


def test_a_websocket_with_a_users_token_connects(client: TestClient) -> None:
    """The progress socket takes the same token as the HTTP routes."""
    with client.websocket_connect("/ws", headers=_bearer(_SIGNER.token(USER_ROLE))) as socket:
        socket.send_json({"type": "ping", "timestamp": 1})
        assert socket.receive_json()["type"] in {"connected", "pong"}


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="none->1008"),
        pytest.param(_bearer("not-a-jwt"), id="garbage->1008"),
        pytest.param(_bearer(_SIGNER.token()), id="no-role->1008"),
    ],
)
def test_a_websocket_without_access_is_closed(client: TestClient, headers: dict[str, str]) -> None:
    """The handshake is refused before the connection is accepted."""
    with (
        pytest.raises(WebSocketDisconnect) as refused,
        client.websocket_connect("/ws", headers=headers),
    ):
        pass

    assert refused.value.code == 1008


@pytest.mark.parametrize(
    "environment",
    [
        pytest.param({}, id="nothing-set->error"),
        pytest.param({"IMG_CLASSIFIER_OIDC_ISSUER_URL": "  "}, id="blank-issuer->error"),
        pytest.param({"IMG_CLASSIFIER_OIDC_ISSUER_URL": "http://kc/realms/x"}, id="plain->error"),
        pytest.param(
            {
                "IMG_CLASSIFIER_OIDC_ISSUER_URL": ISSUER,
                "IMG_CLASSIFIER_OIDC_JWKS_URL": "http://kc/certs",
            },
            id="plain-jwks->error",
        ),
        pytest.param({"IMG_CLASSIFIER_AUTH_DISABLED": "yes"}, id="not-true->error"),
    ],
)
def test_incomplete_settings_are_refused(environment: dict[str, str]) -> None:
    """Nothing short of an explicit opt-out turns authentication off."""
    with pytest.raises(AuthConfigurationError):
        load_oidc_settings(environment)


def test_settings_default_to_the_keycloak_key_endpoint() -> None:
    """Only the issuer is required; the rest follows Keycloak's and the realm's names."""
    settings = load_oidc_settings({"IMG_CLASSIFIER_OIDC_ISSUER_URL": ISSUER})

    assert settings is not None
    assert settings.jwks_url == f"{ISSUER}/protocol/openid-connect/certs"
    assert (settings.audience, settings.ca_file) == (AUDIENCE, None)
    assert (settings.user_role, settings.creator_role) == (USER_ROLE, CREATOR_ROLE)


def test_authentication_is_off_only_when_asked() -> None:
    """The opt-out gives no settings."""
    assert load_oidc_settings({"IMG_CLASSIFIER_AUTH_DISABLED": "true"}) is None


def test_the_server_refuses_to_start_unconfigured(monkeypatch: pytest.MonkeyPatch) -> None:
    """Startup fails fast instead of serving every request an error."""
    monkeypatch.delenv("IMG_CLASSIFIER_OIDC_ISSUER_URL")

    with pytest.raises(AuthConfigurationError), TestClient(app):
        pass
