"""Keycloak bearer-token authentication and role checks for the API."""

import os
import ssl
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated
from urllib.parse import urlsplit

import jwt
from fastapi import HTTPException, Request, Security, WebSocket, WebSocketException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.security.utils import get_authorization_scheme_param
from jwt import PyJWKClient, PyJWKClientConnectionError
from starlette.concurrency import run_in_threadpool

_DISABLED_ENV_VAR = "IMG_CLASSIFIER_AUTH_DISABLED"
_DISABLED_VALUE = "true"
_ISSUER_ENV_VAR = "IMG_CLASSIFIER_OIDC_ISSUER_URL"
_JWKS_ENV_VAR = "IMG_CLASSIFIER_OIDC_JWKS_URL"
_AUDIENCE_ENV_VAR = "IMG_CLASSIFIER_OIDC_AUDIENCE"
_CA_ENV_VAR = "IMG_CLASSIFIER_OIDC_CA_CERT"
_USER_ROLE_ENV_VAR = "IMG_CLASSIFIER_USER_ROLE"
_CREATOR_ROLE_ENV_VAR = "IMG_CLASSIFIER_CREATOR_ROLE"

_DEFAULT_AUDIENCE = "cnn-image-classifier"
_DEFAULT_USER_ROLE = "classifier-user"
_DEFAULT_CREATOR_ROLE = "classifier-creator"
_KEYCLOAK_CERTS_PATH = "/protocol/openid-connect/certs"

_ROLES_CLAIM = "roles"
_ALGORITHMS = ("RS256",)
_REQUIRED_CLAIMS = ["exp", "iss", "aud"]
_JWKS_TIMEOUT_SECONDS = 5.0
_READ_METHODS = frozenset({"GET", "HEAD"})
_BEARER = "bearer"
_AUTHORIZATION_HEADER = "Authorization"
_CHALLENGE_HEADERS = {"WWW-Authenticate": "Bearer"}

_bearer_header = HTTPBearer(auto_error=False, description="Access token issued by Keycloak")
_Credentials = Annotated[HTTPAuthorizationCredentials | None, Security(_bearer_header)]


class AuthConfigurationError(RuntimeError):
    """The authentication settings are missing or unsafe."""


class SigningKeysUnavailable(Exception):
    """The identity provider's signing keys could not be fetched."""


@dataclass(frozen=True)
class OidcSettings:
    """Where tokens come from and which roles they must carry."""

    issuer: str
    jwks_url: str
    audience: str
    ca_file: str | None
    user_role: str
    creator_role: str


def _value(env: Mapping[str, str], name: str, default: str = "") -> str:
    """The trimmed value of ``name``, or ``default`` when unset or blank."""
    return env.get(name, "").strip() or default


def _https_url(name: str, url: str) -> str:
    """``url`` if it is an HTTPS URL; keys and issuers must not travel in plain text."""
    if urlsplit(url).scheme != "https":
        raise AuthConfigurationError(f"{name} must be an https:// URL")
    return url


def load_oidc_settings(env: Mapping[str, str]) -> OidcSettings | None:
    """Read the settings, or None when authentication is explicitly switched off.

    Raises:
        AuthConfigurationError: when authentication is on and the issuer is missing, a URL is
            not HTTPS, or the opt-out has any value other than ``true``.
    """
    disabled = _value(env, _DISABLED_ENV_VAR)
    if disabled == _DISABLED_VALUE:
        return None
    if disabled:
        raise AuthConfigurationError(f"{_DISABLED_ENV_VAR} must be 'true' or unset")
    issuer = _https_url(_ISSUER_ENV_VAR, _value(env, _ISSUER_ENV_VAR))
    jwks_url = _value(env, _JWKS_ENV_VAR, issuer + _KEYCLOAK_CERTS_PATH)
    return OidcSettings(
        issuer=issuer,
        jwks_url=_https_url(_JWKS_ENV_VAR, jwks_url),
        audience=_value(env, _AUDIENCE_ENV_VAR, _DEFAULT_AUDIENCE),
        ca_file=_value(env, _CA_ENV_VAR) or None,
        user_role=_value(env, _USER_ROLE_ENV_VAR, _DEFAULT_USER_ROLE),
        creator_role=_value(env, _CREATOR_ROLE_ENV_VAR, _DEFAULT_CREATOR_ROLE),
    )


@lru_cache(maxsize=8)
def _key_client(jwks_url: str, ca_file: str | None) -> PyJWKClient:
    """One caching key client per endpoint, so keys are not fetched on every request."""
    return PyJWKClient(
        jwks_url,
        ssl_context=ssl.create_default_context(cafile=ca_file),
        timeout=_JWKS_TIMEOUT_SECONDS,
    )


def _roles_of(token: str, settings: OidcSettings) -> frozenset[str]:
    """Verify ``token`` and return its roles.

    Raises:
        jwt.PyJWTError: when the token is not a valid one of this issuer for this API.
        SigningKeysUnavailable: when the signing keys cannot be fetched.
    """
    client = _key_client(settings.jwks_url, settings.ca_file)
    try:
        key = client.get_signing_key_from_jwt(token)
    except PyJWKClientConnectionError as error:
        raise SigningKeysUnavailable from error
    claims = jwt.decode(
        token,
        key,
        algorithms=list(_ALGORITHMS),
        issuer=settings.issuer,
        audience=settings.audience,
        options={"require": _REQUIRED_CLAIMS},
    )
    roles = claims.get(_ROLES_CLAIM)
    if not isinstance(roles, list):
        return frozenset()
    return frozenset(role for role in roles if isinstance(role, str))


def _may(roles: frozenset[str], settings: OidcSettings, *, write: bool) -> bool:
    """Whether ``roles`` allow the request; the creator role includes the user role."""
    if write:
        return settings.creator_role in roles
    return bool(roles & {settings.user_role, settings.creator_role})


def _refuse(code: int, detail: str) -> HTTPException:
    """An HTTP refusal, with the Bearer challenge on 401."""
    headers = _CHALLENGE_HEADERS if code == status.HTTP_401_UNAUTHORIZED else None
    return HTTPException(status_code=code, detail=detail, headers=headers)


def _authorize(credentials: HTTPAuthorizationCredentials | None, *, write: bool = False) -> None:
    """Let the request through, or raise 401, 403 or 503."""
    settings = load_oidc_settings(os.environ)
    if settings is None:
        return
    if credentials is None:
        raise _refuse(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    try:
        roles = _roles_of(credentials.credentials, settings)
    except SigningKeysUnavailable:
        raise _refuse(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The identity provider is unavailable"
        ) from None
    except jwt.PyJWTError:
        raise _refuse(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from None
    if not _may(roles, settings, write=write):
        raise _refuse(status.HTTP_403_FORBIDDEN, "Your roles do not allow this")


def require_user(credentials: _Credentials = None) -> None:
    """Require the user (or creator) role.

    Synchronous so that fetching signing keys runs in the thread pool, not on the event loop.
    """
    _authorize(credentials)


def require_creator(credentials: _Credentials = None) -> None:
    """Require the same creator privilege for RPCs as for HTTP writes."""
    _authorize(credentials, write=True)


def require_creator_for_writes(request: Request, credentials: _Credentials = None) -> None:
    """Require the user role to read and the creator role for any other method."""
    _authorize(credentials, write=request.method not in _READ_METHODS)


async def require_websocket_user(websocket: WebSocket) -> None:
    """Apply the user role check to a WebSocket handshake.

    The token is read from the ``Authorization`` header (nginx adds it for browsers) and never
    from the URL, where it would end up in access logs.

    Raises:
        WebSocketException 1008: the connection is closed before it is accepted.
    """
    scheme, token = get_authorization_scheme_param(websocket.headers.get(_AUTHORIZATION_HEADER))
    credentials = (
        HTTPAuthorizationCredentials(scheme=scheme, credentials=token)
        if scheme.lower() == _BEARER and token
        else None
    )
    try:
        await run_in_threadpool(_authorize, credentials)
    except HTTPException:
        raise WebSocketException(code=status.WS_1008_POLICY_VIOLATION) from None
