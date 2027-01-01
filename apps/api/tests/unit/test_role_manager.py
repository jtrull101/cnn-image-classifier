"""The role manager against an in-memory stand-in for Keycloak's token endpoint and admin API."""

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from keycloak_admin_fake import (
    ADMIN,
    API_UUID,
    ISSUER,
    ROLE_MANAGER_ENV,
    TOKEN_LIFETIME,
    Clock,
    FakeKeycloak,
)
from oidc_tokens import write_ca

from img_classifier_api.auth import AuthConfigurationError, load_oidc_settings
from img_classifier_api.role_manager import (
    ManagedUser,
    RoleManager,
    RoleManagerRefused,
    RoleManagerSettings,
    RoleManagerUnavailable,
    UnknownUser,
    load_role_manager_settings,
)

pytestmark = pytest.mark.unit

_CONCURRENT_CALLS = 20
_ENV = {"IMG_CLASSIFIER_OIDC_ISSUER_URL": ISSUER, **ROLE_MANAGER_ENV}


def _settings(env: dict[str, str] | None = None) -> RoleManagerSettings:
    """Settings read from ``env`` (the defaults above)."""
    environment = env if env is not None else _ENV
    settings = load_role_manager_settings(environment, load_oidc_settings(environment))
    assert settings is not None
    return settings


def _manager(keycloak: FakeKeycloak, clock: Callable[[], float] | None = None) -> RoleManager:
    """A role manager talking to ``keycloak``."""
    transport = httpx.MockTransport(keycloak.handle)
    return RoleManager(_settings(), transport=transport, clock=clock or Clock())


def test_the_settings_come_from_the_issuer_and_the_api_roles() -> None:
    """Token and admin URLs follow the realm; the user role is the default, the others handed out."""
    settings = _settings()
    assert settings.token_url == ISSUER + "/protocol/openid-connect/token"
    assert settings.admin_url == ADMIN
    assert settings.client_id == "cnn-image-classifier-roles"
    assert settings.client_secret == "s3"
    assert settings.api_client_id == "cnn-image-classifier"
    assert settings.default_role == "classifier-user"
    assert settings.admin_role == "classifier-admin"
    assert settings.managed_roles == ("classifier-creator", "classifier-admin")


def test_an_in_cluster_realm_url_replaces_the_issuer_for_keycloak_calls() -> None:
    """Pods reach Keycloak at its service name; tokens still name the public issuer."""
    internal = "https://platform-keycloak.platform.svc:8443/realms/apps"
    settings = _settings(_ENV | {"IMG_CLASSIFIER_ROLE_MANAGER_REALM_URL": f" {internal} "})
    assert settings.token_url == internal + "/protocol/openid-connect/token"
    assert settings.admin_url == "https://platform-keycloak.platform.svc:8443/admin/realms/apps"


def test_the_role_names_follow_the_oidc_settings() -> None:
    """A realm that names its roles differently is configured, not patched."""
    env = _ENV | {"IMG_CLASSIFIER_CREATOR_ROLE": "maker", "IMG_CLASSIFIER_ADMIN_ROLE": "boss"}
    settings = _settings(env)
    assert settings.managed_roles == ("maker", "boss")
    assert settings.admin_role == "boss"


def test_the_private_ca_is_the_oidc_one(tmp_path: Path) -> None:
    """Keycloak's certificate is checked against the same CA as the signing keys."""
    ca = str(write_ca(tmp_path, "cluster-ca"))
    assert _settings(_ENV | {"IMG_CLASSIFIER_OIDC_CA_CERT": ca}).ca_file == ca
    assert _settings().ca_file is None


def test_no_client_id_means_no_role_manager() -> None:
    """The admin page is optional: without a client id there is nothing to configure."""
    env = {k: v for k, v in _ENV.items() if "ROLE_MANAGER" not in k}
    assert load_role_manager_settings(env, load_oidc_settings(env)) is None
    blank = _ENV | {"IMG_CLASSIFIER_ROLE_MANAGER_CLIENT_ID": "  "}
    assert load_role_manager_settings(blank, load_oidc_settings(blank)) is None


@pytest.mark.parametrize(
    ("env", "message"),
    [
        pytest.param(
            {k: v for k, v in _ENV.items() if k != "IMG_CLASSIFIER_ROLE_MANAGER_SECRET"},
            "IMG_CLASSIFIER_ROLE_MANAGER_SECRET must be set with IMG_CLASSIFIER_ROLE_MANAGER_CLIENT_ID",
            id="secret-unset",
        ),
        pytest.param(
            _ENV | {"IMG_CLASSIFIER_ROLE_MANAGER_SECRET": " "},
            "IMG_CLASSIFIER_ROLE_MANAGER_SECRET must be set with IMG_CLASSIFIER_ROLE_MANAGER_CLIENT_ID",
            id="no-secret",
        ),
        pytest.param(
            _ENV | {"IMG_CLASSIFIER_AUTH_DISABLED": "true"},
            "IMG_CLASSIFIER_ROLE_MANAGER_CLIENT_ID needs authentication turned on",
            id="auth-off",
        ),
        pytest.param(
            _ENV | {"IMG_CLASSIFIER_OIDC_ISSUER_URL": "https://auth.test/oidc"},
            "must be an https:// Keycloak realm URL",
            id="not-a-realm-url",
        ),
        pytest.param(
            _ENV | {"IMG_CLASSIFIER_OIDC_ISSUER_URL": "https://auth.test/realms/apps/extra"},
            "must be an https:// Keycloak realm URL",
            id="realm-url-with-a-suffix",
        ),
        pytest.param(
            _ENV | {"IMG_CLASSIFIER_ROLE_MANAGER_REALM_URL": "http://keycloak:8080/realms/apps"},
            "must be an https:// Keycloak realm URL",
            id="plain-http-realm-url",
        ),
        pytest.param(
            _ENV | {"IMG_CLASSIFIER_ROLE_MANAGER_REALM_URL": "https://keycloak/auth"},
            "must be an https:// Keycloak realm URL",
            id="realm-url-not-a-realm",
        ),
    ],
)
def test_half_configured_role_managers_are_refused(env: dict[str, str], message: str) -> None:
    """A client id without a secret, without authentication or off a realm URL fails at startup."""
    with pytest.raises(AuthConfigurationError, match=message):
        load_role_manager_settings(env, load_oidc_settings(env))


def test_users_come_with_the_classifier_roles_they_hold() -> None:
    """Roles of other clients are dropped; roles keep the default-then-managed order."""
    keycloak = FakeKeycloak()
    keycloak.add("u1", "alice", "classifier-admin", "classifier-user", "other", email="a@x.test")
    keycloak.add("u2", "bob", "classifier-user")
    users = _manager(keycloak).list_users("", 0, 10)
    assert users == [
        ManagedUser("u1", "alice", "a@x.test", ("classifier-user", "classifier-admin")),
        ManagedUser("u2", "bob", None, ("classifier-user",)),
    ]


def test_the_user_list_passes_search_and_paging_through() -> None:
    """Search only when given; first and max as asked; brief representations."""
    keycloak = FakeKeycloak()
    for index in range(5):
        keycloak.add(f"u{index}", f"user{index}")
    manager = _manager(keycloak)
    assert [u.username for u in manager.list_users("", 1, 2)] == ["user1", "user2"]
    first = next(r for r in keycloak.requests if r.url.path.endswith("/users"))
    assert dict(first.url.params) == {"first": "1", "max": "2", "briefRepresentation": "true"}
    assert [u.username for u in manager.list_users("user3", 0, 2)] == ["user3"]
    last = [r for r in keycloak.requests if r.url.path.endswith("/users")][-1]
    assert last.url.params["search"] == "user3"


@pytest.mark.parametrize("granted", [True, False], ids=["grant", "revoke"])
def test_a_managed_role_is_granted_and_revoked(granted: bool) -> None:
    """The role's representation goes to the user's client role mappings."""
    keycloak = FakeKeycloak()
    keycloak.add("u1", "alice", *([] if granted else ["classifier-creator"]))
    _manager(keycloak).set_role("u1", "classifier-creator", granted=granted)
    assert ("classifier-creator" in keycloak.held["u1"]) is granted
    change = keycloak.requests[-1]
    assert change.method == ("POST" if granted else "DELETE")
    assert change.url.path == f"/admin/realms/apps/users/u1/role-mappings/clients/{API_UUID}"
    assert json.loads(change.content) == [
        {"id": "id-classifier-creator", "name": "classifier-creator"}
    ]


@pytest.mark.parametrize("role", ["classifier-user", "other", "realm-admin"])
def test_only_managed_roles_can_be_set(role: str) -> None:
    """The default role and anything outside the API's managed roles never reach Keycloak."""
    keycloak = FakeKeycloak()
    keycloak.add("u1", "alice")
    with pytest.raises(ValueError, match=f"{role} is not a managed role"):
        _manager(keycloak).set_role("u1", role, granted=True)
    assert keycloak.requests == []


def test_an_unknown_user_is_reported_as_such() -> None:
    """Keycloak's 404 on a user's path means no such user, for listing roles and for changing them."""
    keycloak = FakeKeycloak()
    manager = _manager(keycloak)
    with pytest.raises(UnknownUser) as changing:
        manager.set_role("nobody", "classifier-creator", granted=True)
    assert changing.value.args == (f"/users/nobody/role-mappings/clients/{API_UUID}",)
    with pytest.raises(UnknownUser) as listing:
        manager._roles_of("nobody")
    assert listing.value.args == (f"/users/nobody/role-mappings/clients/{API_UUID}/composite",)


def test_a_role_missing_from_keycloak_is_a_misconfiguration_not_an_unknown_user() -> None:
    """A 404 for the role itself means the realm lacks it: the operator's problem, not the user's."""
    keycloak = FakeKeycloak()
    keycloak.add("u1", "alice")
    settings = _settings(_ENV | {"IMG_CLASSIFIER_CREATOR_ROLE": "missing-role"})
    manager = RoleManager(settings, transport=httpx.MockTransport(keycloak.handle), clock=Clock())
    with pytest.raises(RoleManagerRefused):
        manager.set_role("u1", "missing-role", granted=True)


@pytest.mark.parametrize("status", [401, 403], ids=["unauthorized", "forbidden"])
def test_a_refused_admin_call_is_a_refusal(status: int) -> None:
    """Keycloak refusing the role manager is a misconfiguration (wrong secret or permissions)."""
    keycloak = FakeKeycloak()
    manager = _manager(keycloak)
    manager._access_token()
    keycloak.fail_with = status
    with pytest.raises(RoleManagerRefused) as refused:
        manager.list_users("", 0, 10)
    assert refused.value.args == (f"Keycloak refused GET /users ({status})",)


@pytest.mark.parametrize("status", [400, 401], ids=["bad-request", "bad-secret"])
def test_a_refused_token_request_is_a_refusal(status: int) -> None:
    """A wrong client secret never turns into an admin call."""
    keycloak = FakeKeycloak(token_status=status)
    with pytest.raises(RoleManagerRefused) as refused:
        _manager(keycloak).list_users("", 0, 10)
    assert refused.value.args == (f"Keycloak refused the token request ({status})",)
    assert len(keycloak.requests) == 1


@pytest.mark.parametrize("status", [500, 502, 503])
def test_keycloak_failing_is_unavailable(status: int) -> None:
    """Server errors, on the token endpoint or the admin API, mean try again later."""
    keycloak = FakeKeycloak(fail_with=status)
    with pytest.raises(RoleManagerUnavailable) as failed:
        _manager(keycloak).list_users("", 0, 10)
    assert failed.value.args == (f"Keycloak failed ({status})",)


@pytest.mark.parametrize(
    "error",
    [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")],
    ids=["down", "timeout"],
)
def test_keycloak_not_answering_is_unavailable(error: httpx.HTTPError) -> None:
    """A dead or hung Keycloak fails the call within the client's timeout, as unavailable."""

    def broken(request: httpx.Request) -> httpx.Response:
        raise error

    manager = RoleManager(_settings(), transport=httpx.MockTransport(broken), clock=Clock())
    with pytest.raises(RoleManagerUnavailable) as failed:
        manager.list_users("", 0, 10)
    assert failed.value.args == ("Keycloak did not answer",)
    assert failed.value.__cause__ is error


def test_a_role_change_keycloak_answers_oddly_is_not_reported_as_done() -> None:
    """Anything but 204 to a role change is a failure, never silently a success."""
    keycloak = FakeKeycloak()
    keycloak.add("u1", "alice")

    def odd(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and "/role-mappings/" in request.url.path:
            return httpx.Response(200)
        return keycloak.handle(request)

    manager = RoleManager(_settings(), transport=httpx.MockTransport(odd), clock=Clock())
    with pytest.raises(RoleManagerUnavailable, match="200"):
        manager.set_role("u1", "classifier-creator", granted=True)


def test_the_token_is_reused_until_shortly_before_it_expires() -> None:
    """One token request per lifetime, renewed early so no call carries an expired token."""
    keycloak = FakeKeycloak()
    clock = Clock()
    manager = _manager(keycloak, clock)
    manager.list_users("", 0, 1)
    manager.list_users("", 0, 1)
    tokens = [r for r in keycloak.requests if r.url.path.endswith("/token")]
    assert len(tokens) == 1
    assert dict(httpx.QueryParams(tokens[0].content.decode())) == {
        "grant_type": "client_credentials",
        "client_id": "cnn-image-classifier-roles",
        "client_secret": "s3",
    }
    clock.now = TOKEN_LIFETIME - 31
    manager.list_users("", 0, 1)
    assert len([r for r in keycloak.requests if r.url.path.endswith("/token")]) == 1
    clock.now = TOKEN_LIFETIME - 30
    manager.list_users("", 0, 1)
    assert len([r for r in keycloak.requests if r.url.path.endswith("/token")]) == 2


def test_the_api_client_is_looked_up_once() -> None:
    """Its id never changes, so later calls skip the lookup."""
    keycloak = FakeKeycloak()
    keycloak.add("u1", "alice")
    manager = _manager(keycloak)
    manager.set_role("u1", "classifier-creator", granted=True)
    manager.set_role("u1", "classifier-admin", granted=True)
    assert len([r for r in keycloak.requests if r.url.path.endswith("/clients")]) == 1


def test_an_api_client_the_role_manager_cannot_see_is_a_refusal() -> None:
    """No permission to view the API's client (an empty search) is a misconfiguration."""
    keycloak = FakeKeycloak()

    def hidden(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/clients"):
            return httpx.Response(200, json=[])
        return keycloak.handle(request)

    manager = RoleManager(_settings(), transport=httpx.MockTransport(hidden), clock=Clock())
    with pytest.raises(RoleManagerRefused, match="^The role manager cannot see this API's client$"):
        manager.set_role("u1", "classifier-creator", granted=True)


def test_concurrent_grants_share_one_token_and_all_land() -> None:
    """Several admins at once: one token request, every grant applied."""
    keycloak = FakeKeycloak()
    for index in range(_CONCURRENT_CALLS):
        keycloak.add(f"u{index}", f"user{index}")
    manager = _manager(keycloak)
    with ThreadPoolExecutor(max_workers=_CONCURRENT_CALLS) as pool:
        list(
            pool.map(
                lambda i: manager.set_role(f"u{i}", "classifier-creator", granted=True),
                range(_CONCURRENT_CALLS),
            )
        )
    assert all("classifier-creator" in keycloak.held[f"u{i}"] for i in range(_CONCURRENT_CALLS))
    assert len([r for r in keycloak.requests if r.url.path.endswith("/token")]) == 1
