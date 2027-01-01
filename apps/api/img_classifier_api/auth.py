"""Keycloak bearer-token authentication and role checks for the API."""

import logging
import os
import ssl
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated
from urllib.parse import urlsplit

import jwt
from fastapi import HTTPException, Request, Security, WebSocket, WebSocketException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.security.utils import get_authorization_scheme_param
from jwt import PyJWK, PyJWKClient, PyJWKClientConnectionError, PyJWKClientError, PyJWKSetError
from starlette.concurrency import run_in_threadpool

_DISABLED_ENV_VAR = "IMG_CLASSIFIER_AUTH_DISABLED"
_DISABLED_VALUE = "true"
_ISSUER_ENV_VAR = "IMG_CLASSIFIER_OIDC_ISSUER_URL"
_JWKS_ENV_VAR = "IMG_CLASSIFIER_OIDC_JWKS_URL"
_AUDIENCE_ENV_VAR = "IMG_CLASSIFIER_OIDC_AUDIENCE"
_CA_ENV_VAR = "IMG_CLASSIFIER_OIDC_CA_CERT"
_USER_ROLE_ENV_VAR = "IMG_CLASSIFIER_USER_ROLE"
_CREATOR_ROLE_ENV_VAR = "IMG_CLASSIFIER_CREATOR_ROLE"
_ADMIN_ROLE_ENV_VAR = "IMG_CLASSIFIER_ADMIN_ROLE"

_DEFAULT_AUDIENCE = "cnn-image-classifier"
_DEFAULT_USER_ROLE = "classifier-user"
_DEFAULT_CREATOR_ROLE = "classifier-creator"
_DEFAULT_ADMIN_ROLE = "classifier-admin"
_KEYCLOAK_CERTS_PATH = "/protocol/openid-connect/certs"

_ROLES_CLAIM = "roles"
_SUBJECT_CLAIM = "sub"
_ALGORITHMS = ("RS256",)
_REQUIRED_CLAIMS = ["exp", "iss", "aud"]
_JWKS_TIMEOUT_SECONDS = 5.0
# Keys are refreshed in the background this long after a fetch, and sooner after a failed one.
_JWKS_REFRESH_AFTER_SECONDS = 240.0
_JWKS_RETRY_AFTER_SECONDS = 30.0
# If refreshing keeps failing this long, requests wait for a fetch again (and get 503 without one).
_JWKS_MAX_AGE_SECONDS = 3600.0
_REFRESH_THREAD_NAME = "jwks-refresh"
_READ_METHODS = frozenset({"GET", "HEAD"})
_BEARER = "bearer"
_AUTHORIZATION_HEADER = "Authorization"
_CHALLENGE_HEADERS = {"WWW-Authenticate": "Bearer"}

logger = logging.getLogger(__name__)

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
    admin_role: str


@dataclass(frozen=True)
class _Caller:
    """Who a verified token speaks for: its roles, and its subject (None when it names none)."""

    settings: OidcSettings
    roles: frozenset[str]
    subject: str | None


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
        admin_role=_value(env, _ADMIN_ROLE_ENV_VAR, _DEFAULT_ADMIN_ROLE),
    )


def _start_in_background(task: Callable[[], None]) -> None:
    """Run ``task`` on its own daemon thread, so a refresh never delays a request or shutdown."""
    threading.Thread(target=task, name=_REFRESH_THREAD_NAME, daemon=True).start()


class _SigningKeys:
    """One endpoint's signing keys, refreshed in the background while the cached ones serve.

    pyjwt refetches an expired key set on the request path, holding a lock every request shares,
    so one slow fetch stalled every concurrent call. Here the key set lives for
    ``_JWKS_MAX_AGE_SECONDS`` and a request past ``refresh_after`` only starts a refresh. A
    request still waits when there are no keys yet, for an unknown key ID (pyjwt's cooldown
    limits those fetches) and once the cached set has outlived the maximum age.
    """

    def __init__(
        self,
        client: PyJWKClient,
        *,
        refresh_after: float,
        retry_after: float,
        clock: Callable[[], float] = time.monotonic,
        start: Callable[[Callable[[], None]], None] = _start_in_background,
    ) -> None:
        """Wrap ``client``; ``clock`` and ``start`` are injectable for tests."""
        self._client = client
        self._refresh_after = refresh_after
        self._retry_after = retry_after
        self._clock = clock
        self._start = start
        # The refresh schedule is shared by the request threads, so it changes only under this lock.
        self._lock = threading.Lock()
        self._due: float | None = None
        self._refreshing = threading.Event()

    def for_token(self, token: str) -> PyJWK:
        """The key that signed ``token``, starting a background refresh when one is due.

        Raises:
            PyJWKClientConnectionError: when keys must be fetched and the endpoint is unreachable.
            jwt.PyJWTError: when no key matches the token.
        """
        key = self._client.get_signing_key_from_jwt(token)
        if self._claim_refresh():
            self._start(self._refresh)
        return key

    def _claim_refresh(self) -> bool:
        """Whether this caller should start the refresh; at most one runs at a time."""
        now = self._clock()
        with self._lock:
            if self._due is None:
                # The first request fetched the keys itself.
                self._due = now + self._refresh_after
                return False
            if self._refreshing.is_set() or now < self._due:
                return False
            self._refreshing.set()
            return True

    def _refresh(self) -> None:
        """Fetch the key set into the cache; on failure keep the cached keys and retry sooner."""
        delay = self._retry_after
        try:
            self._client.get_jwk_set(refresh=True)
            delay = self._refresh_after
        except (PyJWKClientError, PyJWKSetError) as error:
            logger.warning(
                "Could not refresh the identity provider's signing keys: %s",
                type(error).__name__,
            )
        finally:
            with self._lock:
                self._due = self._clock() + delay
                self._refreshing.clear()


@lru_cache(maxsize=8)
def _key_client(jwks_url: str, ca_file: str | None) -> _SigningKeys:
    """One key cache per endpoint, so keys are not fetched on every request."""
    client = PyJWKClient(
        jwks_url,
        lifespan=_JWKS_MAX_AGE_SECONDS,
        ssl_context=ssl.create_default_context(cafile=ca_file),
        timeout=_JWKS_TIMEOUT_SECONDS,
    )
    return _SigningKeys(
        client,
        refresh_after=_JWKS_REFRESH_AFTER_SECONDS,
        retry_after=_JWKS_RETRY_AFTER_SECONDS,
    )


def _verify(token: str, settings: OidcSettings) -> _Caller:
    """Verify ``token`` and return who it speaks for.

    Raises:
        jwt.PyJWTError: when the token is not a valid one of this issuer for this API.
        SigningKeysUnavailable: when the signing keys cannot be fetched.
    """
    keys = _key_client(settings.jwks_url, settings.ca_file)
    try:
        key = keys.for_token(token)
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
    listed = claims.get(_ROLES_CLAIM)
    roles = listed if isinstance(listed, list) else []
    return _Caller(
        settings=settings,
        roles=frozenset(role for role in roles if isinstance(role, str)),
        # jwt.decode rejects a sub that is not a string, so it is a string or absent here.
        subject=claims.get(_SUBJECT_CLAIM),
    )


def _may(roles: frozenset[str], settings: OidcSettings, *, write: bool) -> bool:
    """Whether ``roles`` allow the request; the creator role includes the user role."""
    if write:
        return settings.creator_role in roles
    return bool(roles & {settings.user_role, settings.creator_role})


def _refuse(code: int, detail: str) -> HTTPException:
    """An HTTP refusal, with the Bearer challenge on 401."""
    headers = _CHALLENGE_HEADERS if code == status.HTTP_401_UNAUTHORIZED else None
    return HTTPException(status_code=code, detail=detail, headers=headers)


def _caller(credentials: HTTPAuthorizationCredentials | None) -> _Caller | None:
    """Who the request's token speaks for, or None when authentication is off; raises 401 or 503."""
    settings = load_oidc_settings(os.environ)
    if settings is None:
        return None
    if credentials is None:
        raise _refuse(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    try:
        return _verify(credentials.credentials, settings)
    except SigningKeysUnavailable:
        raise _refuse(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The identity provider is unavailable"
        ) from None
    except jwt.PyJWTError:
        raise _refuse(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from None


def _authorize(credentials: HTTPAuthorizationCredentials | None, *, write: bool = False) -> None:
    """Let the request through, or raise 401, 403 or 503."""
    caller = _caller(credentials)
    if caller is not None and not _may(caller.roles, caller.settings, write=write):
        raise _refuse(status.HTTP_403_FORBIDDEN, "Your roles do not allow this")


def require_user(credentials: _Credentials = None) -> None:
    """Require the user (or creator) role.

    Synchronous so that fetching signing keys runs in the thread pool, not on the event loop.
    """
    _authorize(credentials)


def require_admin(credentials: _Credentials = None) -> str | None:
    """Require the admin role, held by a token that names its user.

    Returns:
        The caller's subject (Keycloak user id), or None when authentication is off.
    """
    caller = _caller(credentials)
    if caller is None:
        return None
    if caller.settings.admin_role not in caller.roles or not caller.subject:
        raise _refuse(status.HTTP_403_FORBIDDEN, "Your roles do not allow this")
    return caller.subject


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
