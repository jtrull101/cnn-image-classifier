"""The role manager against a real Keycloak, set up as the homelab's realm Job does (ADR 0026).

Keycloak's fine-grained admin permissions (v2) limit the role manager to listing users and mapping
the creator and admin roles; every user holds the user role through the realm's default role.
"""

import re
import ssl
import subprocess
import time
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import LogMessageWaitStrategy

from img_classifier_api.auth import load_oidc_settings
from img_classifier_api.role_manager import (
    RoleManager,
    RoleManagerRefused,
    RoleManagerUnavailable,
    UnknownUser,
    load_role_manager_settings,
)


_STARTUP_SECONDS = 300
pytestmark = [
    pytest.mark.integration,
    pytest.mark.slow,
    pytest.mark.xdist_group("role_manager_keycloak"),
    pytest.mark.timeout(_STARTUP_SECONDS + 300),
]

_ROOT = Path(__file__).parents[2]
_HTTPS_PORT = 8443
_REALM = "apps"
_API = "cnn-image-classifier"
_OTHER_API = "health-scan-ai"
_ROLE_MANAGER = "cnn-image-classifier-roles"
_USER, _CREATOR, _ADMIN = "classifier-user", "classifier-creator", "classifier-admin"
_MANAGED = (_CREATOR, _ADMIN)
_BOOTSTRAP_USER = "bootstrap"
_TIMEOUT = 30
_CONCURRENT_GRANTS = 20
# A dead Keycloak must fail a call fast: well inside the role manager's own timeout.
_DOWN_BUDGET_SECONDS = 15


def _keycloak_image() -> str:
    """The Keycloak image the local compose stack pins."""
    compose = (_ROOT / "docker-compose.keycloak.yml").read_text(encoding="utf-8")
    match = re.search(r"image: (quay\.io/keycloak/keycloak:\S+)", compose)
    assert match is not None
    return match[1]


def _certificate(directory: Path) -> tuple[Path, Path]:
    """A throwaway self-signed certificate for localhost, valid for the test run only."""
    cert, key = directory / "cert.pem", directory / "key.pem"
    subprocess.run(
        [
            *("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1"),
            *("-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"),
            *("-keyout", str(key), "-out", str(cert)),
        ],
        check=True,
        capture_output=True,
    )
    # Keycloak runs as uid 1000 and must read the key; it is a throwaway for this run.
    key.chmod(0o644)
    return cert, key


@dataclass(frozen=True)
class _Keycloak:
    """A running Keycloak with the apps realm set up, and how to reach it."""

    container: DockerContainer
    base: str
    cert: Path
    bootstrap_password: str
    secret: str

    def http(self) -> httpx.Client:
        """An HTTPS client that trusts only the test certificate."""
        return httpx.Client(
            verify=ssl.create_default_context(cafile=str(self.cert)), timeout=_TIMEOUT
        )

    def admin_token(self) -> str:
        """A master-realm admin token, to set the realm up and inspect it."""
        form = {"grant_type": "password", "client_id": "admin-cli", "username": _BOOTSTRAP_USER}
        form["password"] = self.bootstrap_password
        with self.http() as http:
            reply = http.post(f"{self.base}/realms/master/protocol/openid-connect/token", data=form)
        reply.raise_for_status()
        return str(reply.json()["access_token"])

    def admin(self, method: str, path: str, body: Any = None) -> httpx.Response:
        """One admin-API call on the apps realm as the bootstrap admin; must succeed."""
        headers = {"Authorization": f"Bearer {self.admin_token()}"}
        with self.http() as http:
            reply = http.request(
                method, f"{self.base}/admin/realms/{_REALM}{path}", headers=headers, json=body
            )
        assert reply.status_code < 300, (method, path, reply.status_code, reply.text)
        return reply

    def id_of(self, path: str) -> str:
        """The id of the one object a search finds."""
        [found] = self.admin("GET", path).json()
        return str(found["id"])

    def manager(self, secret: str | None = None) -> RoleManager:
        """A role manager configured as the chart configures the API."""
        env = {
            "IMG_CLASSIFIER_OIDC_ISSUER_URL": f"{self.base}/realms/{_REALM}",
            "IMG_CLASSIFIER_OIDC_CA_CERT": str(self.cert),
            "IMG_CLASSIFIER_ROLE_MANAGER_CLIENT_ID": _ROLE_MANAGER,
            "IMG_CLASSIFIER_ROLE_MANAGER_SECRET": secret or self.secret,
        }
        settings = load_role_manager_settings(env, load_oidc_settings(env))
        assert settings is not None
        return RoleManager(settings)

    def make_user(self, username: str) -> str:
        """A user, created as registering would create it (so with the default role)."""
        self.admin("POST", "/users", {"username": username, "enabled": True})
        return self.id_of(f"/users?username={username}&exact=true")

    def roles_of(self, user: str, client: str) -> set[str]:
        """The client's roles a user holds, directly or through a composite."""
        client_id = self.id_of(f"/clients?clientId={client}")
        path = f"/users/{user}/role-mappings/clients/{client_id}/composite"
        return {str(role["name"]) for role in self.admin("GET", path).json()}


def _set_up_realm(keycloak: _Keycloak) -> None:
    """The realm as the homelab's realm Job leaves it: APIs, default role, role manager."""
    keycloak_admin = keycloak.admin  # short name: this function is nothing but admin calls
    with keycloak.http() as http:
        headers = {"Authorization": f"Bearer {keycloak.admin_token()}"}
        realm = {"realm": _REALM, "enabled": True, "adminPermissionsEnabled": True}
        http.post(f"{keycloak.base}/admin/realms", headers=headers, json=realm).raise_for_status()
    for client, roles in ((_API, (_USER, _CREATOR, _ADMIN)), (_OTHER_API, ("health-user",))):
        keycloak_admin("POST", "/clients", {"clientId": client, "bearerOnly": True})
        uuid_ = keycloak.id_of(f"/clients?clientId={client}")
        for role in roles:
            keycloak_admin("POST", f"/clients/{uuid_}/roles", {"name": role})
    api = keycloak.id_of(f"/clients?clientId={_API}")
    user_role = keycloak_admin("GET", f"/clients/{api}/roles/{_USER}").json()
    keycloak_admin("POST", f"/roles/default-roles-{_REALM}/composites", [user_role])
    keycloak_admin(
        "POST",
        "/clients",
        {
            "clientId": _ROLE_MANAGER,
            "publicClient": False,
            "secret": keycloak.secret,
            "serviceAccountsEnabled": True,
            "standardFlowEnabled": False,
        },
    )
    manager = keycloak.id_of(f"/clients?clientId={_ROLE_MANAGER}")
    account = keycloak_admin("GET", f"/clients/{manager}/service-account-user").json()["id"]
    realm_management = keycloak.id_of("/clients?clientId=realm-management")
    reads = [
        keycloak_admin("GET", f"/clients/{realm_management}/roles/{name}").json()
        for name in ("query-users", "view-users", "query-clients")
    ]
    keycloak_admin("POST", f"/users/{account}/role-mappings/clients/{realm_management}", reads)
    scopes = keycloak_admin("GET", "/client-scopes").json()
    [admin_scope] = [scope["id"] for scope in scopes if scope["name"] == "kc-admin-api"]
    keycloak_admin("PUT", f"/clients/{manager}/default-client-scopes/{admin_scope}")
    server = (
        f"/clients/{keycloak.id_of('/clients?clientId=admin-permissions')}/authz/resource-server"
    )
    policy = f"role-manager-{_ROLE_MANAGER}"
    keycloak_admin("POST", f"{server}/policy/client", {"name": policy, "clients": [manager]})
    managed = [
        keycloak_admin("GET", f"/clients/{api}/roles/{role}").json()["id"] for role in _MANAGED
    ]
    for name, kind, resources, scope in (
        ("view-api", "Clients", [api], "view"),
        ("map-roles", "Roles", managed, "map-role"),
        ("map-users", "Users", [], "map-roles"),
    ):
        keycloak_admin(
            "POST",
            f"{server}/permission/scope",
            {
                "name": f"{_ROLE_MANAGER}-{name}",
                "resourceType": kind,
                "resources": resources,
                "scopes": [scope],
                "policies": [policy],
            },
        )


@pytest.fixture(scope="module")
def keycloak(tmp_path_factory: pytest.TempPathFactory) -> Generator[_Keycloak]:
    """Keycloak over TLS with the apps realm set up."""
    work = tmp_path_factory.mktemp("keycloak")
    cert, key = _certificate(work)
    password = uuid.uuid4().hex
    container = (
        DockerContainer(_keycloak_image())
        .with_env("KC_BOOTSTRAP_ADMIN_USERNAME", _BOOTSTRAP_USER)
        .with_env("KC_BOOTSTRAP_ADMIN_PASSWORD", password)
        .with_env("KC_HTTPS_CERTIFICATE_FILE", "/tls/cert.pem")
        .with_env("KC_HTTPS_CERTIFICATE_KEY_FILE", "/tls/key.pem")
        .with_volume_mapping(str(cert), "/tls/cert.pem", "ro")
        .with_volume_mapping(str(key), "/tls/key.pem", "ro")
        .with_command("start-dev --http-enabled=false")
        .with_exposed_ports(_HTTPS_PORT)
        .waiting_for(LogMessageWaitStrategy("started in").with_startup_timeout(_STARTUP_SECONDS))
    )
    with container:
        base = f"https://localhost:{container.get_exposed_port(_HTTPS_PORT)}"
        running = _Keycloak(container, base, cert, password, uuid.uuid4().hex)
        _set_up_realm(running)
        yield running


def test_users_come_with_the_default_role_and_nothing_more(keycloak: _Keycloak) -> None:
    """A new user holds the user role through the realm default, and appears in the list."""
    keycloak.make_user("newcomer")
    with keycloak.manager() as manager:
        [user] = manager.list_users("newcomer", 0, 10)
    assert user.username == "newcomer"
    assert user.roles == (_USER,)


def test_the_creator_and_admin_roles_are_granted_and_revoked(keycloak: _Keycloak) -> None:
    """Grants land in Keycloak and show in the list; revokes take them away again."""
    user = keycloak.make_user("promoted")
    with keycloak.manager() as manager:
        for role in _MANAGED:
            manager.set_role(user, role, granted=True)
        assert keycloak.roles_of(user, _API) == {_USER, _CREATOR, _ADMIN}
        assert manager.list_users("promoted", 0, 1)[0].roles == (_USER, _CREATOR, _ADMIN)
        manager.set_role(user, _ADMIN, granted=False)
        assert keycloak.roles_of(user, _API) == {_USER, _CREATOR}


def test_granting_twice_and_revoking_what_is_not_held_change_nothing(keycloak: _Keycloak) -> None:
    """Both are no-ops in Keycloak, not errors, so a double click is harmless."""
    user = keycloak.make_user("repeated")
    with keycloak.manager() as manager:
        manager.set_role(user, _CREATOR, granted=True)
        manager.set_role(user, _CREATOR, granted=True)
        manager.set_role(user, _ADMIN, granted=False)
        assert keycloak.roles_of(user, _API) == {_USER, _CREATOR}


def test_an_unknown_user_is_reported_as_such(keycloak: _Keycloak) -> None:
    """Keycloak's 404 for a user that doesn't exist."""
    with keycloak.manager() as manager, pytest.raises(UnknownUser):
        manager.set_role(str(uuid.uuid4()), _CREATOR, granted=True)


def test_a_wrong_secret_is_a_refusal(keycloak: _Keycloak) -> None:
    """The role manager never reaches the admin API without its own secret."""
    with keycloak.manager(secret="wrong") as manager, pytest.raises(RoleManagerRefused):
        manager.list_users("", 0, 1)


def test_keycloaks_permissions_stop_a_role_the_realm_does_not_let_it_map(
    keycloak: _Keycloak,
) -> None:
    """Defence in depth: even if the API asked for another app's role, Keycloak refuses."""
    user = keycloak.make_user("elsewhere")
    with keycloak.manager() as ours:
        settings = replace(ours.settings, api_client_id=_OTHER_API, managed_roles=("health-user",))
    with RoleManager(settings) as manager, pytest.raises(RoleManagerRefused):
        manager.set_role(user, "health-user", granted=True)
    assert keycloak.roles_of(user, _OTHER_API) == set()


def test_concurrent_grants_all_land(keycloak: _Keycloak) -> None:
    """Several admins granting at once: every grant applied, none lost."""
    users = [keycloak.make_user(f"burst-{index}") for index in range(_CONCURRENT_GRANTS)]
    with keycloak.manager() as manager:
        with ThreadPoolExecutor(max_workers=_CONCURRENT_GRANTS) as pool:
            list(pool.map(lambda user: manager.set_role(user, _CREATOR, granted=True), users))
        for user in users:
            assert keycloak.roles_of(user, _API) == {_USER, _CREATOR}


def test_a_stopped_keycloak_is_unavailable_fast_and_recovery_needs_no_restart(
    keycloak: _Keycloak,
) -> None:
    """With Keycloak paused, calls fail within the timeout as unavailable; once it is back, the
    same role manager works again."""
    with keycloak.manager() as manager:
        manager.list_users("", 0, 1)
        wrapped = keycloak.container.get_wrapped_container()
        wrapped.pause()
        try:
            started = time.monotonic()
            with pytest.raises(RoleManagerUnavailable):
                manager.list_users("", 0, 1)
            assert time.monotonic() - started < _DOWN_BUDGET_SECONDS
        finally:
            wrapped.unpause()
        assert manager.list_users("", 0, 1)
