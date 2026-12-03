"""Read the Kaggle credentials from OpenBao at download time.

The API holds no Kaggle secret. When a download starts it logs in to OpenBao (AppRole, or a
token it was given), reads one KV v2 secret and uses the values for that download only. Every
way this can fail is a ``SecretStoreError`` whose message says what to fix and never contains a
token, a secret id or a Kaggle value.
"""

import logging
import os
import re
import ssl
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger(__name__)

_ENV_PREFIX = "IMG_CLASSIFIER_OPENBAO_"
_ADDRESS_VAR = f"{_ENV_PREFIX}ADDR"
_TOKEN_VAR = f"{_ENV_PREFIX}TOKEN"
_ROLE_ID_VAR = f"{_ENV_PREFIX}ROLE_ID"
_SECRET_ID_VAR = f"{_ENV_PREFIX}SECRET_ID"
_APPROLE_MOUNT_VAR = f"{_ENV_PREFIX}APPROLE_MOUNT"
_KV_MOUNT_VAR = f"{_ENV_PREFIX}KV_MOUNT"
_SECRET_PATH_VAR = f"{_ENV_PREFIX}KAGGLE_SECRET_PATH"
_CA_CERT_VAR = f"{_ENV_PREFIX}CA_CERT"
_TIMEOUT_VAR = f"{_ENV_PREFIX}TIMEOUT_SECONDS"

_DEFAULT_APPROLE_MOUNT = "approle"
_DEFAULT_KV_MOUNT = "secret"
_DEFAULT_SECRET_PATH = "img-classifier/kaggle"
_DEFAULT_TIMEOUT_SECONDS = 5.0
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_PATH_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*$")
_TOKEN_HEADER = "X-Vault-Token"
_AUTH_REJECTED = frozenset({400, 401, 403})
_NOT_FOUND = 404


class SecretStoreErrorCode(StrEnum):
    """Why the Kaggle credentials could not be obtained."""

    NOT_CONFIGURED = "openbao_not_configured"
    UNREACHABLE = "openbao_unreachable"
    AUTH_FAILED = "openbao_auth_failed"
    SECRET_UNAVAILABLE = "kaggle_secret_unavailable"


class SecretStoreError(Exception):
    """The credential store cannot supply the Kaggle credentials.

    ``message`` is safe to show to a client and to log: it never holds a secret.
    """

    def __init__(self, code: SecretStoreErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class TokenAuth:
    """Authenticate with a token that was issued to the API."""

    token: str = field(repr=False)


@dataclass(frozen=True)
class AppRoleAuth:
    """Authenticate with an AppRole, exchanged for a short-lived token on every lookup."""

    role_id: str = field(repr=False)
    secret_id: str = field(repr=False)


@dataclass(frozen=True)
class KaggleCredentials:
    """Kaggle API credentials, kept out of ``repr`` so they cannot end up in a log line."""

    username: str = field(repr=False)
    key: str = field(repr=False)


@dataclass(frozen=True)
class OpenBaoSettings:
    """Where and how to reach OpenBao, parsed and checked once from the environment."""

    address: str
    auth: TokenAuth | AppRoleAuth
    kv_mount: str = _DEFAULT_KV_MOUNT
    secret_path: str = _DEFAULT_SECRET_PATH
    approle_mount: str = _DEFAULT_APPROLE_MOUNT
    timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS
    ca_cert: Path | None = None

    @classmethod
    def from_environment(cls, env: Mapping[str, str] | None = None) -> "OpenBaoSettings":
        """Build the settings from ``env`` (default: the process environment).

        Raises:
            SecretStoreError: NOT_CONFIGURED when a setting is missing or invalid.
        """
        values = os.environ if env is None else env
        return cls(
            address=_address(values),
            auth=_auth(values),
            kv_mount=_path(values, _KV_MOUNT_VAR, _DEFAULT_KV_MOUNT),
            secret_path=_path(values, _SECRET_PATH_VAR, _DEFAULT_SECRET_PATH),
            approle_mount=_path(values, _APPROLE_MOUNT_VAR, _DEFAULT_APPROLE_MOUNT),
            timeout_seconds=_timeout(values),
            ca_cert=_ca_cert(values),
        )


def _not_configured(message: str) -> SecretStoreError:
    """The error for any missing or invalid setting."""
    return SecretStoreError(SecretStoreErrorCode.NOT_CONFIGURED, message)


def _setting(values: Mapping[str, str], name: str) -> str:
    """The trimmed value of ``name``, empty when unset."""
    return values.get(name, "").strip()


def _address(values: Mapping[str, str]) -> str:
    """The OpenBao address; HTTPS, or HTTP only for a loopback address such as a test container."""
    address = _setting(values, _ADDRESS_VAR)
    if not address:
        raise _not_configured(f"OpenBao is not configured: set {_ADDRESS_VAR}")
    parts = urlsplit(address)
    secure = parts.scheme == "https" or (
        parts.scheme == "http" and parts.hostname in _LOOPBACK_HOSTS
    )
    if not secure or not parts.hostname:
        raise _not_configured(f"{_ADDRESS_VAR} must be an https URL (http only for loopback)")
    return address.rstrip("/")


def _auth(values: Mapping[str, str]) -> TokenAuth | AppRoleAuth:
    """The credential to log in with: a token, or an AppRole, not both."""
    token = _setting(values, _TOKEN_VAR)
    role_id = _setting(values, _ROLE_ID_VAR)
    secret_id = _setting(values, _SECRET_ID_VAR)
    if token and (role_id or secret_id):
        raise _not_configured(f"Set either {_TOKEN_VAR} or an AppRole, not both")
    if token:
        return TokenAuth(token)
    if role_id and secret_id:
        return AppRoleAuth(role_id, secret_id)
    if role_id or secret_id:
        raise _not_configured(f"An AppRole needs both {_ROLE_ID_VAR} and {_SECRET_ID_VAR}")
    raise _not_configured(
        f"Set a token or an AppRole: {_TOKEN_VAR}, or {_ROLE_ID_VAR} and {_SECRET_ID_VAR}"
    )


def _path(values: Mapping[str, str], name: str, default: str) -> str:
    """A mount or secret path, checked so it cannot reach other API routes or add a query."""
    value = _setting(values, name) or default
    segments = value.split("/")
    if not _PATH_PATTERN.match(value) or any(segment in {".", ".."} for segment in segments):
        raise _not_configured(f"{name} must be letters, digits, '_', '-', '.' and '/' only")
    return value


def _timeout(values: Mapping[str, str]) -> float:
    """The per-request timeout in seconds."""
    raw = _setting(values, _TIMEOUT_VAR)
    if not raw:
        return _DEFAULT_TIMEOUT_SECONDS
    try:
        seconds = float(raw)
    except ValueError:
        seconds = 0.0
    if seconds <= 0:
        raise _not_configured(f"{_TIMEOUT_VAR} must be a number of seconds above 0")
    return seconds


def _ca_cert(values: Mapping[str, str]) -> Path | None:
    """The CA bundle that signed OpenBao's certificate, when it is a private CA."""
    raw = _setting(values, _CA_CERT_VAR)
    if not raw:
        return None
    path = Path(raw)
    if not path.is_file():
        raise _not_configured(f"{_CA_CERT_VAR} does not point to a file")
    return path


# ---------------------------------------------------------------------------
# Responses, parsed once at the boundary
# ---------------------------------------------------------------------------


class _AppRoleAuthBody(BaseModel):
    """The ``auth`` block of an AppRole login response."""

    model_config = ConfigDict(extra="ignore")

    client_token: str = Field(min_length=1)


class _AppRoleLogin(BaseModel):
    """An AppRole login response."""

    model_config = ConfigDict(extra="ignore")

    auth: _AppRoleAuthBody


class _KaggleSecret(BaseModel):
    """The fields of the Kaggle secret."""

    model_config = ConfigDict(extra="ignore")

    username: str = Field(min_length=1)
    key: str = Field(min_length=1)


class _KvData(BaseModel):
    """The inner ``data`` object of a KV v2 read."""

    model_config = ConfigDict(extra="ignore")

    data: _KaggleSecret


class _KvRead(BaseModel):
    """A KV v2 read response."""

    model_config = ConfigDict(extra="ignore")

    data: _KvData


# ---------------------------------------------------------------------------
# Lookup
# ---------------------------------------------------------------------------


async def fetch_kaggle_credentials(
    settings: OpenBaoSettings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> KaggleCredentials:
    """Read the Kaggle credentials from OpenBao.

    Args:
        settings: Where to read from; the environment's settings when omitted.
        transport: HTTP transport to use instead of the network, for tests.

    Raises:
        SecretStoreError: when OpenBao is not configured, cannot be reached, rejects the
            login or read, or the secret is missing or incomplete.
    """
    resolved = settings or OpenBaoSettings.from_environment()
    try:
        async with httpx.AsyncClient(
            base_url=resolved.address,
            verify=_tls_context(resolved),
            timeout=resolved.timeout_seconds,
            transport=transport,
            follow_redirects=False,
        ) as client:
            token = await _token(client, resolved)
            return await _read_secret(client, resolved, token)
    except httpx.TransportError as error:
        # Only the exception type is reported: its text may echo the request.
        logger.warning("OpenBao unreachable: %s", type(error).__name__)
        raise SecretStoreError(
            SecretStoreErrorCode.UNREACHABLE,
            f"Could not reach OpenBao ({type(error).__name__}); check its address, TLS and network",
        ) from None


def _tls_context(settings: OpenBaoSettings) -> ssl.SSLContext | bool:
    """Verify OpenBao's certificate with the system roots, or the given CA alone."""
    if settings.ca_cert is None:
        return True
    return ssl.create_default_context(cafile=str(settings.ca_cert))


async def _token(client: httpx.AsyncClient, settings: OpenBaoSettings) -> str:
    """The token to read with: the given one, or one issued by an AppRole login."""
    auth = settings.auth
    if isinstance(auth, TokenAuth):
        return auth.token
    response = await client.post(
        f"/v1/auth/{settings.approle_mount}/login",
        json={"role_id": auth.role_id, "secret_id": auth.secret_id},
    )
    _raise_for_status(response, "AppRole login")
    try:
        return _AppRoleLogin.model_validate_json(response.content).auth.client_token
    except ValidationError:
        raise SecretStoreError(
            SecretStoreErrorCode.AUTH_FAILED, "OpenBao's AppRole login gave no usable token"
        ) from None


async def _read_secret(
    client: httpx.AsyncClient, settings: OpenBaoSettings, token: str
) -> KaggleCredentials:
    """Read and validate the Kaggle secret."""
    response = await client.get(
        f"/v1/{settings.kv_mount}/data/{settings.secret_path}", headers={_TOKEN_HEADER: token}
    )
    _raise_for_status(response, "secret read")
    try:
        secret = _KvRead.model_validate_json(response.content).data.data
    except ValidationError:
        raise SecretStoreError(
            SecretStoreErrorCode.SECRET_UNAVAILABLE,
            f"The OpenBao secret '{settings.secret_path}' must hold non-empty 'username' and 'key'",
        ) from None
    return KaggleCredentials(username=secret.username, key=secret.key)


def _raise_for_status(response: httpx.Response, step: str) -> None:
    """Turn a failed OpenBao response into the typed error for that failure."""
    status = response.status_code
    if response.is_success:
        return
    logger.warning("OpenBao %s failed with HTTP %d", step, status)
    if status in _AUTH_REJECTED:
        raise SecretStoreError(
            SecretStoreErrorCode.AUTH_FAILED,
            f"OpenBao rejected the {step} (HTTP {status}); check the token or AppRole and its policy",
        )
    if status == _NOT_FOUND:
        raise SecretStoreError(
            SecretStoreErrorCode.SECRET_UNAVAILABLE,
            f"OpenBao has no secret at the configured path ({step}, HTTP 404)",
        )
    raise SecretStoreError(
        SecretStoreErrorCode.UNREACHABLE,
        f"OpenBao is unavailable for the {step} (HTTP {status}); it may be sealed or overloaded",
    )
