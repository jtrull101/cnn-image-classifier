"""Lists Keycloak users and grants or revokes the classifier's roles, as the role-manager client.

Keycloak's fine-grained admin permissions limit that client to listing users, seeing this API's
client and mapping the roles it manages (ADR 0026 in the homelab repo): this module can't edit,
delete or reset anyone, whatever it asks for.
"""

import math
import re
import ssl
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http import HTTPMethod
from typing import Any, Self
from urllib.parse import urlsplit

import httpx

from img_classifier_api.auth import AuthConfigurationError, OidcSettings

_CLIENT_ID_ENV_VAR = "IMG_CLASSIFIER_ROLE_MANAGER_CLIENT_ID"
_CREDENTIAL_ENV_VAR = "IMG_CLASSIFIER_ROLE_MANAGER_SECRET"
# The realm at Keycloak's in-cluster address; the issuer when unset.
_REALM_URL_ENV_VAR = "IMG_CLASSIFIER_ROLE_MANAGER_REALM_URL"
_REALM_PATH = re.compile(r"^(?P<base>.*)/realms/(?P<realm>[^/]+)$")
_TOKEN_PATH = "/protocol/openid-connect/token"
_TIMEOUT_SECONDS = 10.0
# A cached token is replaced this long before it expires, so no request carries an expired one.
_TOKEN_EARLY_REFRESH_SECONDS = 30.0
_NO_CONTENT = 204
_NOT_FOUND = 404
_REFUSALS = frozenset({401, 403})
_CLIENT_ERRORS = 400
_SERVER_ERRORS = 500
_AUTHORIZATION_HEADER = "Authorization"


class RoleManagerUnavailable(Exception):
    """Keycloak did not answer, or answered with a server error."""


class RoleManagerRefused(Exception):
    """Keycloak refused the role manager: its secret or permissions are wrong."""


class UnknownUser(Exception):
    """No user has that id."""


@dataclass(frozen=True)
class RoleManagerSettings:
    """How to reach Keycloak's admin API as the role manager, and which roles it hands out."""

    token_url: str
    admin_url: str
    client_id: str
    client_secret: str
    api_client_id: str
    ca_file: str | None
    default_role: str
    admin_role: str
    managed_roles: tuple[str, ...]


@dataclass(frozen=True)
class _Token:
    """An access token and the clock reading after which it must be fetched again."""

    value: str
    renew_at: float


# No token yet: due for renewal at any clock reading.
_NO_TOKEN = _Token(value="", renew_at=-math.inf)


@dataclass(frozen=True)
class ManagedUser:
    """A Keycloak user and which of the classifier's roles they hold."""

    id: str
    username: str
    email: str | None
    roles: tuple[str, ...]


def load_role_manager_settings(
    env: Mapping[str, str], oidc: OidcSettings | None
) -> RoleManagerSettings | None:
    """Read the settings, or None when no role manager is configured.

    Raises:
        AuthConfigurationError: when a client id is set without its secret, or authentication is
            off, or the issuer is not a Keycloak realm URL.
    """
    client_id = env.get(_CLIENT_ID_ENV_VAR, "").strip()
    if not client_id:
        return None
    credential = env.get(_CREDENTIAL_ENV_VAR, "").strip()
    if not credential:
        raise AuthConfigurationError(f"{_CREDENTIAL_ENV_VAR} must be set with {_CLIENT_ID_ENV_VAR}")
    if oidc is None:
        raise AuthConfigurationError(f"{_CLIENT_ID_ENV_VAR} needs authentication turned on")
    realm_url = env.get(_REALM_URL_ENV_VAR, "").strip() or oidc.issuer
    match = _REALM_PATH.match(realm_url)
    if match is None or urlsplit(realm_url).scheme != "https":
        raise AuthConfigurationError(
            f"{_REALM_URL_ENV_VAR} (or the issuer) must be an https:// Keycloak realm URL"
        )
    return RoleManagerSettings(
        token_url=realm_url + _TOKEN_PATH,
        admin_url=f"{match['base']}/admin/realms/{match['realm']}",
        client_id=client_id,
        client_secret=credential,
        api_client_id=oidc.audience,
        ca_file=oidc.ca_file,
        default_role=oidc.user_role,
        admin_role=oidc.admin_role,
        managed_roles=(oidc.creator_role, oidc.admin_role),
    )


class RoleManager:
    """Keycloak's admin API, as the role manager; safe to share between threads."""

    def __init__(
        self,
        settings: RoleManagerSettings,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        timeout: float = _TIMEOUT_SECONDS,
    ) -> None:
        """Connect with ``settings``; ``transport``, ``clock`` and ``timeout`` (seconds, per
        request) stand in for the network and time in tests."""
        self.settings = settings
        # The private CA when one is configured (as for the signing keys), else the system's.
        tls = ssl.create_default_context(cafile=settings.ca_file)
        self._http = httpx.Client(timeout=timeout, verify=tls, transport=transport)
        self._clock = clock
        self._lock = threading.Lock()
        # Fetched lazily and kept: mutable for that reason, and guarded by the lock.
        self._token = _NO_TOKEN
        self._api_uuid: str | None = None

    def close(self) -> None:
        """Close the connections to Keycloak."""
        self._http.close()

    def __enter__(self) -> Self:
        """Use the role manager in a ``with`` block, which closes it at the end."""
        return self

    def __exit__(self, *_exc: object) -> None:
        """Close the connections to Keycloak."""
        self.close()

    def _access_token(self) -> str:
        """A client-credentials token, fetched again shortly before the cached one expires."""
        with self._lock:
            if self._clock() < self._token.renew_at:
                return self._token.value
            form = {
                "grant_type": "client_credentials",
                "client_id": self.settings.client_id,
                "client_secret": self.settings.client_secret,
            }
            reply = self._send(HTTPMethod.POST, self.settings.token_url, data=form)
            if reply.status_code >= _CLIENT_ERRORS:
                raise RoleManagerRefused(
                    f"Keycloak refused the token request ({reply.status_code})"
                )
            body = reply.json()
            self._token = _Token(
                value=str(body["access_token"]),
                renew_at=self._clock() + float(body["expires_in"]) - _TOKEN_EARLY_REFRESH_SECONDS,
            )
            return self._token.value

    def _send(self, method: str, url: str, **options: Any) -> httpx.Response:
        """One request; network failures and server errors become RoleManagerUnavailable."""
        try:
            reply = self._http.request(method, url, **options)
        except httpx.HTTPError as error:
            raise RoleManagerUnavailable("Keycloak did not answer") from error
        if reply.status_code >= _SERVER_ERRORS:
            raise RoleManagerUnavailable(f"Keycloak failed ({reply.status_code})")
        return reply

    def _admin(
        self, method: str, path: str, *, of_user: bool = False, **options: Any
    ) -> httpx.Response:
        """An admin-API request. A refusal becomes RoleManagerRefused; a 404 is UnknownUser on a
        user's path (``of_user``), and a misconfiguration (RoleManagerRefused) anywhere else."""
        headers = {_AUTHORIZATION_HEADER: f"Bearer {self._access_token()}"}
        reply = self._send(method, self.settings.admin_url + path, headers=headers, **options)
        if reply.status_code == _NOT_FOUND and of_user:
            raise UnknownUser(path)
        if reply.status_code in _REFUSALS or reply.status_code == _NOT_FOUND:
            raise RoleManagerRefused(f"Keycloak refused {method} {path} ({reply.status_code})")
        return reply

    def _api_client_uuid(self) -> str:
        """The internal id of this API's client, which the role-mapping paths take."""
        if self._api_uuid is not None:
            return self._api_uuid
        found = self._admin(
            HTTPMethod.GET, "/clients", params={"clientId": self.settings.api_client_id}
        ).json()
        if not isinstance(found, list) or len(found) != 1:
            raise RoleManagerRefused("The role manager cannot see this API's client")
        with self._lock:
            self._api_uuid = str(found[0]["id"])
        return self._api_uuid

    def _roles_of(self, user_id: str) -> tuple[str, ...]:
        """The classifier roles a user holds, directly or through the realm's default role."""
        path = f"/users/{user_id}/role-mappings/clients/{self._api_client_uuid()}/composite"
        held = {
            str(role["name"]) for role in self._admin(HTTPMethod.GET, path, of_user=True).json()
        }
        known = (self.settings.default_role, *self.settings.managed_roles)
        return tuple(role for role in known if role in held)

    def list_users(self, search: str, first: int, count: int) -> list[ManagedUser]:
        """Up to ``count`` users matching ``search`` (all when empty), from the ``first``th on."""
        params: dict[str, str | int] = {"first": first, "max": count, "briefRepresentation": "true"}
        if search:
            params["search"] = search
        users = self._admin(HTTPMethod.GET, "/users", params=params).json()
        return [
            ManagedUser(
                id=str(user["id"]),
                username=str(user["username"]),
                email=str(user["email"]) if user.get("email") else None,
                roles=self._roles_of(str(user["id"])),
            )
            for user in users
        ]

    def set_role(self, user_id: str, role: str, *, granted: bool) -> None:
        """Grant (or revoke) one of the managed roles; a no-op when it is already so.

        Raises:
            ValueError: when ``role`` is not one the role manager hands out.
        """
        if role not in self.settings.managed_roles:
            raise ValueError(f"{role} is not a managed role")
        api = self._api_client_uuid()
        representation = self._admin(HTTPMethod.GET, f"/clients/{api}/roles/{role}").json()
        path = f"/users/{user_id}/role-mappings/clients/{api}"
        reply = self._admin(
            HTTPMethod.POST if granted else HTTPMethod.DELETE,
            path,
            of_user=True,
            json=[representation],
        )
        if reply.status_code != _NO_CONTENT:
            raise RoleManagerUnavailable(f"Keycloak answered {reply.status_code} to a role change")
