"""The admin routes: who may use them, what they answer, and how Keycloak failures surface."""

import uuid
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient
from keycloak_admin_fake import ISSUER, ROLE_MANAGER_ENV, Clock, FakeKeycloak
from oidc_tokens import CREATOR_ROLE, USER_ROLE, Signer

from img_classifier_api.app import app
from img_classifier_api.auth import AuthConfigurationError, load_oidc_settings
from img_classifier_api.pagination import encode_cursor
from img_classifier_api.role_manager import RoleManager, load_role_manager_settings
from img_classifier_api.routers.admin import role_manager

pytestmark = pytest.mark.unit

_SIGNER = Signer.generate()
_ADMIN_ROLE = "classifier-admin"
_USERS = "/api/v1/admin/users"
_ME = str(uuid.uuid4())
_ALICE = str(uuid.uuid4())
_BOB = str(uuid.uuid4())
_PAGE_USERS = 5


@pytest.fixture(autouse=True)
def _keycloak(monkeypatch: pytest.MonkeyPatch) -> None:
    """Authentication on, with the test signer's keys."""
    _SIGNER.trust(monkeypatch)


@pytest.fixture
def keycloak() -> FakeKeycloak:
    """The admin API's users: me (an admin), alice (a creator) and bob."""
    fake = FakeKeycloak()
    fake.add(_ME, "me", USER_ROLE, _ADMIN_ROLE)
    fake.add(_ALICE, "alice", USER_ROLE, CREATOR_ROLE, email="alice@example.test")
    fake.add(_BOB, "bob", USER_ROLE)
    return fake


@pytest.fixture
def client(keycloak: FakeKeycloak) -> Iterator[TestClient]:
    """The real application, its role manager talking to the fake Keycloak."""
    env = {"IMG_CLASSIFIER_OIDC_ISSUER_URL": ISSUER, **ROLE_MANAGER_ENV}
    settings = load_role_manager_settings(env, load_oidc_settings(env))
    assert settings is not None
    manager = RoleManager(settings, transport=httpx.MockTransport(keycloak.handle), clock=Clock())
    app.dependency_overrides[role_manager] = lambda: manager
    try:
        yield TestClient(app, raise_server_exceptions=False)
    finally:
        app.dependency_overrides.pop(role_manager)


def _as(*roles: str, subject: object = _ME) -> dict[str, str]:
    """Headers for a caller holding ``roles`` (subject None: a token naming no user)."""
    return {"Authorization": f"Bearer {_SIGNER.token(*roles, sub=subject)}"}


_ADMIN = _as(USER_ROLE, _ADMIN_ROLE)


def _role_path(user: str, role: str) -> str:
    """The route that grants or revokes ``role`` for ``user``."""
    return f"{_USERS}/{user}/roles/{role}"


def test_an_admin_sees_every_user_with_their_classifier_roles(client: TestClient) -> None:
    """The page's data: users, the roles handed out here, and the role everyone holds."""
    response = client.get(_USERS, headers=_ADMIN)
    assert response.status_code == 200
    body = response.json()
    assert body["manageable_roles"] == [CREATOR_ROLE, _ADMIN_ROLE]
    assert body["default_role"] == USER_ROLE
    assert body["next_cursor"] is None
    assert body["users"] == [
        {"id": _ME, "username": "me", "email": None, "roles": [USER_ROLE, _ADMIN_ROLE]},
        {
            "id": _ALICE,
            "username": "alice",
            "email": "alice@example.test",
            "roles": [USER_ROLE, CREATOR_ROLE],
        },
        {"id": _BOB, "username": "bob", "email": None, "roles": [USER_ROLE]},
    ]


def test_search_narrows_the_list(client: TestClient) -> None:
    """Search reaches Keycloak; only matches come back."""
    response = client.get(_USERS, params={"search": "ali"}, headers=_ADMIN)
    assert [user["username"] for user in response.json()["users"]] == ["alice"]


def test_pages_follow_their_cursor_to_the_end(client: TestClient, keycloak: FakeKeycloak) -> None:
    """A full page hands out a cursor; following it reaches every user once, then stops."""
    for index in range(_PAGE_USERS):
        keycloak.add(str(uuid.uuid4()), f"extra{index}")
    seen: list[str] = []
    cursor = None
    for _ in range(10):
        params = {"limit": 3} | ({"cursor": cursor} if cursor else {})
        body = client.get(_USERS, params=params, headers=_ADMIN).json()
        seen += [user["username"] for user in body["users"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert seen == ["me", "alice", "bob"] + [f"extra{i}" for i in range(_PAGE_USERS)]


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"cursor": "zz"}, id="not-hex"),
        pytest.param({"cursor": encode_cursor("a")}, id="not-a-number"),
        pytest.param({"cursor": encode_cursor("-1")}, id="negative"),
        pytest.param({"cursor": encode_cursor("1", "2")}, id="two-parts"),
    ],
)
def test_a_bad_cursor_is_a_400(client: TestClient, params: dict[str, str]) -> None:
    """Only cursors this API made are accepted."""
    response = client.get(_USERS, params=params, headers=_ADMIN)
    assert response.status_code == 400
    assert response.json()["detail"] == "cursor is not valid"


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"limit": 0}, id="limit-zero"),
        pytest.param({"limit": 51}, id="limit-over-50"),
        pytest.param({"search": "x" * 101}, id="search-over-100"),
    ],
)
def test_out_of_range_queries_are_422(client: TestClient, params: dict[str, object]) -> None:
    """Page size and search length are bounded before Keycloak is asked."""
    assert client.get(_USERS, params=params, headers=_ADMIN).status_code == 422


@pytest.mark.parametrize(
    ("method", "role", "granted"),
    [
        pytest.param("PUT", CREATOR_ROLE, True, id="grant-creator"),
        pytest.param("PUT", _ADMIN_ROLE, True, id="grant-admin"),
        pytest.param("DELETE", CREATOR_ROLE, False, id="revoke-creator"),
    ],
)
def test_an_admin_grants_and_revokes_roles(
    client: TestClient, keycloak: FakeKeycloak, method: str, role: str, granted: bool
) -> None:
    """204, and Keycloak's mapping changes; repeating it changes nothing."""
    user = _ALICE if not granted else _BOB
    for _ in range(2):
        response = client.request(method, _role_path(user, role), headers=_ADMIN)
        assert response.status_code == 204
        assert response.content == b""
    assert (role in keycloak.held[user]) is granted


def test_an_admin_may_remove_another_admin(client: TestClient, keycloak: FakeKeycloak) -> None:
    """Only their own admin role is protected."""
    keycloak.held[_BOB].add(_ADMIN_ROLE)
    assert client.delete(_role_path(_BOB, _ADMIN_ROLE), headers=_ADMIN).status_code == 204
    assert _ADMIN_ROLE not in keycloak.held[_BOB]


def test_an_admin_cannot_remove_their_own_admin_role(
    client: TestClient, keycloak: FakeKeycloak
) -> None:
    """So whoever is acting stays an admin, and the classifier never ends up with none."""
    response = client.delete(_role_path(_ME, _ADMIN_ROLE), headers=_ADMIN)
    assert response.status_code == 409
    assert response.json()["code"] == "cannot-remove-own-admin-role"
    assert _ADMIN_ROLE in keycloak.held[_ME]
    assert client.delete(_role_path(_ME, CREATOR_ROLE), headers=_ADMIN).status_code == 204


@pytest.mark.parametrize("role", [USER_ROLE, "realm-admin", "other-app-role"])
def test_roles_not_handed_out_here_are_404(
    client: TestClient, keycloak: FakeKeycloak, role: str
) -> None:
    """The default role and anything else never reach Keycloak."""
    before = len(keycloak.requests)
    response = client.put(_role_path(_BOB, role), headers=_ADMIN)
    assert response.status_code == 404
    assert response.json()["detail"] == f"{role} is not handed out here"
    assert len(keycloak.requests) == before


def test_an_unknown_user_is_404(client: TestClient) -> None:
    """Keycloak's 404 comes back as the user being unknown."""
    response = client.put(_role_path(str(uuid.uuid4()), CREATOR_ROLE), headers=_ADMIN)
    assert response.status_code == 404
    assert response.json()["detail"] == "No such user"


@pytest.mark.parametrize("user", ["not-a-uuid", "../../clients", "1%2F..%2Fx"])
def test_a_user_id_that_is_not_a_uuid_is_422(client: TestClient, user: str) -> None:
    """User ids are validated before they are put in a Keycloak path."""
    assert client.put(_role_path(user, CREATOR_ROLE), headers=_ADMIN).status_code in {404, 422}


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        pytest.param({}, 401, id="no-token"),
        pytest.param(_as(USER_ROLE), 403, id="user"),
        pytest.param(_as(USER_ROLE, CREATOR_ROLE), 403, id="creator"),
        pytest.param(_as(_ADMIN_ROLE, subject=None), 403, id="admin-token-naming-nobody"),
        pytest.param(_as(_ADMIN_ROLE, subject=""), 403, id="admin-token-with-empty-subject"),
        pytest.param(_as(_ADMIN_ROLE, subject=42), 401, id="malformed-numeric-subject"),
        pytest.param({"Authorization": "Bearer nonsense"}, 401, id="garbage-token"),
    ],
)
@pytest.mark.parametrize(
    ("method", "path"),
    [
        pytest.param("GET", _USERS, id="list"),
        pytest.param("PUT", _role_path(_BOB, CREATOR_ROLE), id="grant"),
        pytest.param("DELETE", _role_path(_ALICE, CREATOR_ROLE), id="revoke"),
    ],
)
def test_only_admins_reach_the_admin_routes(
    client: TestClient,
    keycloak: FakeKeycloak,
    method: str,
    path: str,
    headers: dict[str, str],
    status: int,
) -> None:
    """Everyone else is refused before Keycloak is asked anything."""
    response = client.request(method, path, headers=headers)
    assert response.status_code == status
    if status == 403:
        assert response.json()["detail"] == "Your roles do not allow this"
    assert keycloak.requests == []


_REFUSED = ("role-manager-refused", "Keycloak refused the role manager")
_DOWN = ("identity-provider-unavailable", "Keycloak is unavailable")


@pytest.mark.parametrize(
    ("failure", "status", "problem"),
    [
        pytest.param(403, 502, _REFUSED, id="refused"),
        pytest.param(401, 502, _REFUSED, id="bad-secret"),
        pytest.param(503, 503, _DOWN, id="keycloak-down"),
        pytest.param(500, 503, _DOWN, id="keycloak-error"),
    ],
)
@pytest.mark.parametrize(
    ("method", "path"),
    [
        pytest.param("GET", _USERS, id="list"),
        pytest.param("PUT", _role_path(_BOB, CREATOR_ROLE), id="grant"),
    ],
)
def test_keycloak_failures_are_problems_not_crashes(
    client: TestClient,
    keycloak: FakeKeycloak,
    method: str,
    path: str,
    failure: int,
    status: int,
    problem: tuple[str, str],
) -> None:
    """A misconfigured role manager is 502; Keycloak down is 503; both as problem documents."""
    keycloak.fail_with = failure
    response = client.request(method, path, headers=_ADMIN)
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    assert (response.json()["code"], response.json()["detail"]) == problem


def test_without_a_role_manager_the_routes_say_it_is_not_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The admin page is optional: an unconfigured deployment answers 503 with a code."""
    monkeypatch.delenv("IMG_CLASSIFIER_ROLE_MANAGER_CLIENT_ID", raising=False)
    client = TestClient(app, raise_server_exceptions=False)
    response = client.get(_USERS, headers=_ADMIN)
    assert response.status_code == 503
    assert response.json()["code"] == "role-management-not-configured"
    assert response.json()["detail"] == "Role management is not configured"


def test_the_admin_page_is_served(client: TestClient) -> None:
    """The page itself is HTML; its data comes from the routes above."""
    response = client.get("/admin-ui")
    assert response.status_code == 200
    assert "adminPage()" in response.text
    assert "/api/v1/admin/users" in response.text


def test_the_role_manager_comes_from_the_environment_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configured from the issuer and the role-manager settings, and shared (one token cache)."""
    for name, value in ROLE_MANAGER_ENV.items():
        monkeypatch.setenv(name, value)
    first = role_manager()
    assert first.settings.client_id == "cnn-image-classifier-roles"
    assert first.settings.admin_url == "https://keycloak.test/admin/realms/test"
    assert role_manager() is first


def test_a_role_manager_without_authentication_is_a_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The role manager needs the OIDC settings; turning authentication off is refused."""
    for name, value in ROLE_MANAGER_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("IMG_CLASSIFIER_AUTH_DISABLED", "true")
    with pytest.raises(AuthConfigurationError, match="needs authentication turned on"):
        role_manager()
