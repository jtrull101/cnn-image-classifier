"""The API accepts only tokens its Keycloak issued, and checks the role each route needs."""

import threading
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from jwt import PyJWKClient, PyJWKClientConnectionError
from jwt.jwk_set_cache import PyJWTSetWithTimestamp
from oidc_tokens import AUDIENCE, CREATOR_ROLE, ISSUER, KEY_ID, USER_ROLE, Signer, write_ca
from starlette.websockets import WebSocketDisconnect

from img_classifier_api.app import app
from img_classifier_api.auth import AuthConfigurationError, load_oidc_settings

pytestmark = pytest.mark.unit

_SIGNER = Signer.generate()
_OTHER_SIGNER = Signer.generate()
_READ = "/api/v1/models"
_WRITE = "/api/v1/models/missing"
_ISSUER_REFUSED = "IMG_CLASSIFIER_OIDC_ISSUER_URL must be an https:// URL"
# pyjwt's own key set lifetime, after which it used to refetch on the request path.
_PYJWT_DEFAULT_LIFESPAN_SECONDS = 300
# A request answered from cached keys takes milliseconds; Keycloak's stall below never ends by itself.
_PROMPT_SECONDS = 5
_STUCK_FETCH_DEADLINE_SECONDS = 60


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
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "exp": int(time.time()) + 300,
        "roles": [CREATOR_ROLE],
    }
    return jwt.encode(claims, "x" * 32, algorithm="HS256", headers={"kid": KEY_ID})


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(lambda: "not-a-jwt", id="garbage->401"),
        pytest.param(lambda: _OTHER_SIGNER.token(USER_ROLE), id="other-key->401"),
        pytest.param(
            lambda: _SIGNER.token(USER_ROLE, exp=int(time.time()) - 60), id="expired->401"
        ),
        pytest.param(lambda: _SIGNER.token(USER_ROLE, exp=None), id="no-expiry->401"),
        pytest.param(
            lambda: _SIGNER.token(USER_ROLE, iss="https://evil/realms/test"), id="issuer->401"
        ),
        pytest.param(lambda: _SIGNER.token(USER_ROLE, iss=None), id="no-issuer->401"),
        pytest.param(
            lambda: _SIGNER.token(USER_ROLE, aud="health-scan-ai-api"), id="audience->401"
        ),
        pytest.param(lambda: _SIGNER.token(USER_ROLE, aud=None), id="no-audience->401"),
        pytest.param(_hs256_signed_with_nothing_secret, id="hs256->401"),
    ],
)
def test_a_token_that_is_not_ours_is_refused(client: TestClient, token: Callable[[], str]) -> None:
    """Every defect in a token gives 401 with a Bearer challenge."""
    # Mutation workers can run longer than the token lifetime after collection.
    response = client.get(_READ, headers=_bearer(token()))

    assert (response.status_code, response.json()["detail"]) == (401, "Invalid or expired token")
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
    response = client.get(_READ, headers=headers)

    assert (response.status_code, response.json()["detail"]) == (401, "Missing bearer token")


@pytest.mark.parametrize(
    ("method", "path", "roles", "status"),
    [
        pytest.param("GET", _READ, [USER_ROLE], 200, id="user-reads->200"),
        pytest.param("GET", _READ, [CREATOR_ROLE], 200, id="creator-reads->200"),
        pytest.param("GET", _READ, [], 403, id="no-role-reads->403"),
        pytest.param("GET", _READ, ["DOCTOR"], 403, id="other-apps-role->403"),
        pytest.param("DELETE", _WRITE, [USER_ROLE], 403, id="user-deletes-model->403"),
        pytest.param("DELETE", _WRITE, [CREATOR_ROLE], 404, id="creator-deletes-model->404"),
        pytest.param("DELETE", "/api/v1/datasets/x", [USER_ROLE], 403, id="user-dataset->403"),
        pytest.param(
            "DELETE", "/api/v1/training/jobs/x", [USER_ROLE], 403, id="user-training->403"
        ),
        pytest.param(
            "POST", "/api/v1/predict", [USER_ROLE], 422, id="user-predicts-without-file->422"
        ),
    ],
)
def test_the_role_decides_what_a_valid_token_may_do(
    client: TestClient, method: str, path: str, roles: list[str], status: int
) -> None:
    """Users read and predict; only creators change models, datasets and training jobs."""
    response = client.request(method, path, headers=_bearer(_SIGNER.token(*roles)))

    assert response.status_code == status
    if status == 403:
        assert response.json()["detail"] == "Your roles do not allow this"
        assert "WWW-Authenticate" not in response.headers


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
    monkeypatch.setenv("IMG_CLASSIFIER_OIDC_JWKS_URL", f"https://down.test/{uuid.uuid4()}")

    response = client.get(_READ, headers=_bearer(_SIGNER.token(USER_ROLE)))

    assert (response.status_code, response.json()["detail"]) == (
        503,
        "The identity provider is unavailable",
    )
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
        pytest.param(
            {"Authorization": f"Basic {_SIGNER.token(USER_ROLE)}"}, id="wrong-scheme->1008"
        ),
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
    ("environment", "message"),
    [
        pytest.param({}, _ISSUER_REFUSED, id="nothing-set->error"),
        pytest.param(
            {"IMG_CLASSIFIER_OIDC_ISSUER_URL": "  "}, _ISSUER_REFUSED, id="blank-issuer->error"
        ),
        pytest.param(
            {"IMG_CLASSIFIER_OIDC_ISSUER_URL": "http://kc/realms/x"},
            _ISSUER_REFUSED,
            id="plain->error",
        ),
        pytest.param(
            {
                "IMG_CLASSIFIER_OIDC_ISSUER_URL": ISSUER,
                "IMG_CLASSIFIER_OIDC_JWKS_URL": "http://kc/certs",
            },
            "IMG_CLASSIFIER_OIDC_JWKS_URL must be an https:// URL",
            id="plain-jwks->error",
        ),
        pytest.param(
            {"IMG_CLASSIFIER_AUTH_DISABLED": "yes"},
            "IMG_CLASSIFIER_AUTH_DISABLED must be 'true' or unset",
            id="not-true->error",
        ),
    ],
)
def test_incomplete_settings_are_refused(environment: dict[str, str], message: str) -> None:
    """Nothing short of an explicit opt-out turns authentication off."""
    with pytest.raises(AuthConfigurationError) as refused:
        load_oidc_settings(environment)

    assert str(refused.value) == message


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


def test_a_flood_of_unknown_keys_does_not_flood_keycloak(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Forged key IDs are refused without fetching the key set for each one."""
    fetches: list[None] = []

    def _counting(self: PyJWKClient) -> dict[str, Any]:
        fetches.append(None)
        # What a real fetch records, and what the refresh cooldown is measured from
        self._last_successful_fetch = time.monotonic()
        return _SIGNER.jwks()

    monkeypatch.setattr(PyJWKClient, "fetch_data", _counting)
    monkeypatch.setenv("IMG_CLASSIFIER_OIDC_JWKS_URL", f"https://flood.test/{uuid.uuid4()}")
    forged = [
        jwt.encode({"iss": ISSUER}, "x" * 32, algorithm="HS256", headers={"kid": f"forged-{n}"})
        for n in range(200)
    ]

    statuses = {client.get(_READ, headers=_bearer(token)).status_code for token in forged}

    assert statuses == {401}
    assert len(fetches) == 1


def test_only_rs256_is_accepted_even_if_the_key_set_offers_more(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The accepted algorithm is ours to choose, not the key endpoint's."""
    monkeypatch.setattr(PyJWKClient, "fetch_data", lambda self: _SIGNER.jwks("RS512"))
    monkeypatch.setenv("IMG_CLASSIFIER_OIDC_JWKS_URL", f"https://rs512.test/{uuid.uuid4()}")
    token = _SIGNER.token(USER_ROLE, algorithm="RS512")

    assert client.get(_READ, headers=_bearer(token)).status_code == 401


def test_the_configured_private_ca_verifies_the_key_endpoint(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Keys from a Keycloak with a private certificate are fetched trusting that CA."""
    ca_file = write_ca(tmp_path, "Private test CA")
    trusted: list[str] = []

    def _recording(self: PyJWKClient) -> dict[str, Any]:
        assert self.ssl_context is not None
        for certificate in self.ssl_context.get_ca_certs():
            trusted.extend(value for part in certificate["subject"] for _, value in part)
        return _SIGNER.jwks()

    monkeypatch.setattr(PyJWKClient, "fetch_data", _recording)
    monkeypatch.setenv("IMG_CLASSIFIER_OIDC_JWKS_URL", f"https://ca.test/{uuid.uuid4()}")
    monkeypatch.setenv("IMG_CLASSIFIER_OIDC_CA_CERT", str(ca_file))

    response = client.get(_READ, headers=_bearer(_SIGNER.token(USER_ROLE)))

    assert (response.status_code, "Private test CA" in trusted) == (200, True)


def test_a_request_after_the_key_set_ages_does_not_wait_for_keycloak(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Five minutes after the last fetch, requests still answer from the cached keys.

    pyjwt refetched an expired key set on the request path, under a lock every request shares,
    so one slow fetch held up every concurrent call (the gRPC load test's 6 s stalls).
    """
    stuck = threading.Event()
    fetches: list[None] = []

    def _first_then_stuck(self: PyJWKClient) -> dict[str, Any]:
        fetches.append(None)
        if len(fetches) > 1:
            stuck.wait(_STUCK_FETCH_DEADLINE_SECONDS)
        return _SIGNER.jwks()

    monkeypatch.setattr(PyJWKClient, "fetch_data", _first_then_stuck)
    monkeypatch.setenv("IMG_CLASSIFIER_OIDC_JWKS_URL", f"https://aging.test/{uuid.uuid4()}")
    headers = _bearer(_SIGNER.token(USER_ROLE))
    assert client.get(_READ, headers=headers).status_code == 200
    fetched_at = time.monotonic() - _PYJWT_DEFAULT_LIFESPAN_SECONDS - 1
    monkeypatch.setattr(PyJWTSetWithTimestamp, "get_timestamp", lambda self: fetched_at)

    with ThreadPoolExecutor(1) as pool:
        later = pool.submit(client.get, _READ, headers=headers)
        try:
            status = later.result(timeout=_PROMPT_SECONDS).status_code
        finally:
            stuck.set()

    assert status == 200
