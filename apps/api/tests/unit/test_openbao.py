"""OpenBao settings and the Kaggle credential lookup, including every way they can fail."""

import json
import logging
import ssl
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from img_classifier_api.openbao import (
    AppRoleAuth,
    KaggleCredentials,
    OpenBaoSettings,
    SecretStoreError,
    SecretStoreErrorCode,
    TokenAuth,
    fetch_kaggle_credentials,
)

pytestmark = pytest.mark.unit

_ADDRESS = "https://openbao.internal:8200"
_TOKEN = "s.token-value-1234"
_ROLE_ID = "role-id-value"
_SECRET_ID = "secret-id-value-9876"
_USERNAME = "kaggle-user-abc"
_KEY = "kaggle-key-def456"
_CLIENT_TOKEN = "s.client-token-5555"
_NOT_CONFIGURED = SecretStoreErrorCode.NOT_CONFIGURED
_UNREACHABLE = SecretStoreErrorCode.UNREACHABLE
_AUTH_FAILED = SecretStoreErrorCode.AUTH_FAILED
_UNAVAILABLE = SecretStoreErrorCode.SECRET_UNAVAILABLE
_SECRETS = (_TOKEN, _SECRET_ID, _KEY, _CLIENT_TOKEN, _USERNAME)


def _env(**overrides: str | None) -> dict[str, str]:
    """A complete token-auth environment, with ``overrides`` applied (None removes a key)."""
    base = {
        "IMG_CLASSIFIER_OPENBAO_ADDR": _ADDRESS,
        "IMG_CLASSIFIER_OPENBAO_TOKEN": _TOKEN,
    }
    base.update({f"IMG_CLASSIFIER_OPENBAO_{k}": v for k, v in overrides.items() if v is not None})
    for key, value in overrides.items():
        if value is None:
            base.pop(f"IMG_CLASSIFIER_OPENBAO_{key}", None)
    return base


def _approle_env(**overrides: str | None) -> dict[str, str]:
    """An AppRole environment instead of a token."""
    return _env(**{"TOKEN": None, "ROLE_ID": _ROLE_ID, "SECRET_ID": _SECRET_ID, **overrides})


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def test_defaults_for_a_token_setup() -> None:
    """Only an address and a credential are required; the rest has safe defaults."""
    settings = OpenBaoSettings.from_environment(_env())

    assert (
        settings.address,
        settings.kv_mount,
        settings.secret_path,
        settings.timeout_seconds,
        settings.ca_cert,
        settings.auth,
        settings.approle_mount,
    ) == (_ADDRESS, "secret", "img-classifier/kaggle", 5.0, None, TokenAuth(_TOKEN), "approle")


def test_approle_settings_and_overrides() -> None:
    """Every setting can be changed through the environment."""
    settings = OpenBaoSettings.from_environment(
        _approle_env(
            KV_MOUNT="kv",
            KAGGLE_SECRET_PATH="team/kaggle",
            TIMEOUT_SECONDS="2.5",
            APPROLE_MOUNT="ci-approle",
        )
    )

    assert (
        settings.kv_mount,
        settings.secret_path,
        settings.timeout_seconds,
        settings.approle_mount,
        settings.auth,
    ) == ("kv", "team/kaggle", 2.5, "ci-approle", AppRoleAuth(_ROLE_ID, _SECRET_ID))


@pytest.mark.parametrize(
    ("env", "needle"),
    [
        pytest.param({}, "IMG_CLASSIFIER_OPENBAO_ADDR", id="address-missing"),
        pytest.param(_env(ADDR="   "), "IMG_CLASSIFIER_OPENBAO_ADDR", id="address-blank"),
        pytest.param(_env(ADDR="http://openbao.internal:8200"), "https", id="plain-http-remote"),
        pytest.param(_env(ADDR="openbao:8200"), "https", id="no-scheme"),
        pytest.param(_env(TOKEN=None), "token or an AppRole", id="no-credential"),
        pytest.param(_env(ROLE_ID=_ROLE_ID), "AppRole", id="role-id-without-secret-id"),
        pytest.param(_env(SECRET_ID=_SECRET_ID), "AppRole", id="secret-id-without-role-id"),
        pytest.param(_approle_env(TOKEN=_TOKEN), "not both", id="token-and-approle"),
        pytest.param(_env(TIMEOUT_SECONDS="soon"), "TIMEOUT", id="timeout-not-a-number"),
        pytest.param(_env(TIMEOUT_SECONDS="0"), "TIMEOUT", id="timeout-zero"),
        pytest.param(_env(TIMEOUT_SECONDS="-1"), "TIMEOUT", id="timeout-negative"),
        pytest.param(_env(KAGGLE_SECRET_PATH="../sys/seal"), "PATH", id="path-traversal"),
        pytest.param(_env(KAGGLE_SECRET_PATH="/abs/path"), "PATH", id="path-absolute"),
        pytest.param(_env(KAGGLE_SECRET_PATH="a b"), "PATH", id="path-with-space"),
        pytest.param(_env(KAGGLE_SECRET_PATH="a?x=1"), "PATH", id="path-with-query"),
        pytest.param(_env(KV_MOUNT="a/../b"), "MOUNT", id="mount-traversal"),
        pytest.param(_env(APPROLE_MOUNT="x y"), "MOUNT", id="approle-mount-space"),
        pytest.param(_env(CA_CERT="/no/such/ca.pem"), "CA_CERT", id="ca-file-missing"),
    ],
)
def test_bad_settings_are_reported_as_not_configured(env: dict[str, str], needle: str) -> None:
    """A missing or invalid setting is a typed error that says what to fix."""
    with pytest.raises(SecretStoreError) as caught:
        OpenBaoSettings.from_environment(env)

    assert (caught.value.code, needle in caught.value.message) == (_NOT_CONFIGURED, True)


@pytest.mark.parametrize(
    "address",
    ["http://localhost:8200", "http://127.0.0.1:8200", "http://[::1]:8200", "https://bao:8200"],
)
def test_https_is_required_except_on_loopback(address: str) -> None:
    """Plain HTTP is accepted only for a local OpenBao, such as a test container."""
    assert OpenBaoSettings.from_environment(_env(ADDR=address)).address == address


def test_ca_certificate_file_is_accepted(tmp_path: Path) -> None:
    """A private CA is trusted by path; verification stays on."""
    ca = tmp_path / "ca.pem"
    ca.write_text("pem", encoding="utf-8")

    assert OpenBaoSettings.from_environment(_env(CA_CERT=str(ca))).ca_cert == ca


def test_secrets_are_not_in_the_repr_of_settings_or_credentials() -> None:
    """Printing or logging settings or credentials never exposes a secret."""
    shown = repr(OpenBaoSettings.from_environment(_approle_env())) + repr(
        KaggleCredentials(username=_USERNAME, key=_KEY)
    )

    assert [secret for secret in (*_SECRETS, _ROLE_ID) if secret in shown] == []


# ---------------------------------------------------------------------------
# Lookup
# ---------------------------------------------------------------------------

Handler = Callable[[httpx.Request], httpx.Response]


def _kv_body(data: dict[str, object]) -> dict[str, object]:
    """A KV v2 read response holding ``data``."""
    return {"data": {"data": data, "metadata": {"version": 1}}}


def _vault(
    *,
    login: Handler | None = None,
    read: Handler | None = None,
    seen: list[httpx.Request] | None = None,
) -> httpx.MockTransport:
    """A fake OpenBao that answers the AppRole login and the KV read."""

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if request.url.path.endswith("/login"):
            return (login or _login_ok)(request)
        return (read or _read_ok)(request)

    return httpx.MockTransport(handler)


def _login_ok(request: httpx.Request) -> httpx.Response:
    """A successful AppRole login."""
    return httpx.Response(200, json={"auth": {"client_token": _CLIENT_TOKEN}})


def _read_ok(request: httpx.Request) -> httpx.Response:
    """A successful read of the Kaggle secret."""
    return httpx.Response(200, json=_kv_body({"username": _USERNAME, "key": _KEY}))


async def test_token_auth_reads_the_secret_with_that_token() -> None:
    """A static token is sent as X-Vault-Token on the KV v2 data path, with no login."""
    seen: list[httpx.Request] = []

    credentials = await fetch_kaggle_credentials(
        OpenBaoSettings.from_environment(_env()), transport=_vault(seen=seen)
    )

    assert (
        credentials,
        [(r.method, r.url.path, r.headers["X-Vault-Token"]) for r in seen],
    ) == (
        KaggleCredentials(username=_USERNAME, key=_KEY),
        [("GET", "/v1/secret/data/img-classifier/kaggle", _TOKEN)],
    )


async def test_approle_logs_in_then_reads_with_the_issued_token() -> None:
    """AppRole exchanges role and secret id for a client token, then uses that token."""
    seen: list[httpx.Request] = []

    credentials = await fetch_kaggle_credentials(
        OpenBaoSettings.from_environment(_approle_env(KV_MOUNT="kv", KAGGLE_SECRET_PATH="a/b")),
        transport=_vault(seen=seen),
    )

    login, read = seen
    assert (
        credentials.username,
        login.url.path,
        json.loads(login.content),
        read.url.path,
        read.headers["X-Vault-Token"],
    ) == (
        _USERNAME,
        "/v1/auth/approle/login",
        {"role_id": _ROLE_ID, "secret_id": _SECRET_ID},
        "/v1/kv/data/a/b",
        _CLIENT_TOKEN,
    )


@pytest.mark.parametrize(
    ("login_status", "expected"),
    [
        pytest.param(400, _AUTH_FAILED, id="invalid-role-or-secret-id"),
        pytest.param(401, _AUTH_FAILED, id="unauthorised"),
        pytest.param(403, _AUTH_FAILED, id="forbidden"),
        pytest.param(500, _UNREACHABLE, id="server-error"),
        pytest.param(503, _UNREACHABLE, id="sealed-or-standby"),
    ],
)
async def test_failed_login_is_mapped_to_a_typed_error(
    login_status: int, expected: SecretStoreErrorCode
) -> None:
    """Rejected credentials and an unavailable server are told apart."""
    transport = _vault(login=lambda _: httpx.Response(login_status, json={"errors": ["x"]}))

    with pytest.raises(SecretStoreError) as caught:
        await fetch_kaggle_credentials(
            OpenBaoSettings.from_environment(_approle_env()), transport=transport
        )

    assert caught.value.code == expected


@pytest.mark.parametrize(
    ("read_status", "expected"),
    [
        pytest.param(401, _AUTH_FAILED, id="bad-token"),
        pytest.param(403, _AUTH_FAILED, id="no-permission"),
        pytest.param(404, _UNAVAILABLE, id="secret-missing"),
        pytest.param(429, _UNREACHABLE, id="rate-limited"),
        pytest.param(500, _UNREACHABLE, id="server-error"),
        pytest.param(503, _UNREACHABLE, id="sealed"),
        pytest.param(418, _UNREACHABLE, id="unexpected-status"),
    ],
)
async def test_failed_read_is_mapped_to_a_typed_error(
    read_status: int, expected: SecretStoreErrorCode
) -> None:
    """Each failure of the KV read becomes the error that tells the operator what to fix."""
    transport = _vault(read=lambda _: httpx.Response(read_status, json={"errors": ["x"]}))

    with pytest.raises(SecretStoreError) as caught:
        await fetch_kaggle_credentials(
            OpenBaoSettings.from_environment(_env()), transport=transport
        )

    assert caught.value.code == expected


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"data": {"data": {"username": _USERNAME}}}, id="key-missing"),
        pytest.param({"data": {"data": {"key": _KEY}}}, id="username-missing"),
        pytest.param({"data": {"data": {"username": "", "key": _KEY}}}, id="username-empty"),
        pytest.param({"data": {"data": {"username": _USERNAME, "key": ""}}}, id="key-empty"),
        pytest.param({"data": {"data": {"username": 7, "key": _KEY}}}, id="username-not-text"),
        pytest.param({"data": {"data": None}}, id="no-data"),
        pytest.param({"data": {}}, id="no-inner-data"),
        pytest.param({}, id="empty-body"),
        pytest.param([], id="not-an-object"),
    ],
)
async def test_a_malformed_secret_is_unavailable(body: object) -> None:
    """The secret must hold a non-empty username and key, or the download cannot run."""
    transport = _vault(read=lambda _: httpx.Response(200, json=body))

    with pytest.raises(SecretStoreError) as caught:
        await fetch_kaggle_credentials(
            OpenBaoSettings.from_environment(_env()), transport=transport
        )

    assert caught.value.code == _UNAVAILABLE


@pytest.mark.parametrize(
    "stage",
    [pytest.param("login", id="login-body"), pytest.param("read", id="read-body")],
)
async def test_a_non_json_response_is_a_typed_error(stage: str) -> None:
    """A proxy error page instead of JSON must not leak as a raw exception."""

    def garbage(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>bad gateway</html>")

    transport = _vault(**{stage: garbage})

    with pytest.raises(SecretStoreError):
        await fetch_kaggle_credentials(
            OpenBaoSettings.from_environment(_approle_env()), transport=transport
        )


@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError("refused"),
        httpx.ConnectTimeout("slow"),
        httpx.ReadTimeout("slow"),
        httpx.RemoteProtocolError("reset"),
    ],
    ids=lambda error: type(error).__name__,
)
async def test_network_failures_are_unreachable(error: httpx.TransportError) -> None:
    """Connection, timeout and TLS failures all mean OpenBao cannot be used right now."""

    def fail(request: httpx.Request) -> httpx.Response:
        raise error

    with pytest.raises(SecretStoreError) as caught:
        await fetch_kaggle_credentials(
            OpenBaoSettings.from_environment(_env()), transport=httpx.MockTransport(fail)
        )

    assert caught.value.code == _UNREACHABLE


@pytest.mark.parametrize("failure", ["wrong-token", "unreachable", "malformed", "login-rejected"])
async def test_secrets_never_reach_errors_or_logs(
    failure: str, caplog: pytest.LogCaptureFixture
) -> None:
    """Whatever fails, no token, secret id or Kaggle value appears in the error or the log."""

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot connect with {_TOKEN} {_SECRET_ID}")

    transports = {
        "wrong-token": _vault(read=lambda _: httpx.Response(403, json={"errors": [_TOKEN]})),
        "unreachable": httpx.MockTransport(boom),
        "malformed": _vault(read=lambda _: httpx.Response(200, json=_kv_body({"key": _KEY}))),
        "login-rejected": _vault(
            login=lambda _: httpx.Response(400, json={"errors": [_SECRET_ID]})
        ),
    }
    env = _approle_env() if failure == "login-rejected" else _env()

    with caplog.at_level(logging.DEBUG), pytest.raises(SecretStoreError) as caught:
        await fetch_kaggle_credentials(
            OpenBaoSettings.from_environment(env), transport=transports[failure]
        )

    visible = f"{caught.value} {caught.value.message} {caplog.text}"
    assert [secret for secret in (*_SECRETS, _ROLE_ID) if secret in visible] == []


async def test_settings_are_read_from_the_environment_when_not_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without explicit settings the lookup uses the process environment, as the API does."""
    for name, value in _env().items():
        monkeypatch.setenv(name, value)

    credentials = await fetch_kaggle_credentials(transport=_vault())

    assert credentials == KaggleCredentials(username=_USERNAME, key=_KEY)


async def test_an_unconfigured_lookup_fails_without_touching_the_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With no OpenBao settings the answer is NOT_CONFIGURED and nothing is requested."""
    monkeypatch.delenv("IMG_CLASSIFIER_OPENBAO_ADDR", raising=False)
    seen: list[httpx.Request] = []

    with pytest.raises(SecretStoreError) as caught:
        await fetch_kaggle_credentials(transport=_vault(seen=seen))

    assert (caught.value.code, seen) == (_NOT_CONFIGURED, [])


@pytest.mark.parametrize(
    ("env", "message"),
    [
        pytest.param(
            _env(ROLE_ID=_ROLE_ID, TOKEN=None),
            "An AppRole needs both IMG_CLASSIFIER_OPENBAO_ROLE_ID and "
            "IMG_CLASSIFIER_OPENBAO_SECRET_ID",
            id="half-an-approle",
        ),
        pytest.param(
            _env(TOKEN=None),
            "Set a token or an AppRole: IMG_CLASSIFIER_OPENBAO_TOKEN, or "
            "IMG_CLASSIFIER_OPENBAO_ROLE_ID and IMG_CLASSIFIER_OPENBAO_SECRET_ID",
            id="nothing",
        ),
    ],
)
def test_credential_errors_say_exactly_what_to_set(env: dict[str, str], message: str) -> None:
    """The message is what the client sees, and is also the exception's text."""
    with pytest.raises(SecretStoreError) as caught:
        OpenBaoSettings.from_environment(env)

    assert (caught.value.message, str(caught.value)) == (message, message)


def test_a_dot_segment_in_a_path_is_refused() -> None:
    """``.`` is as unwelcome as ``..``."""
    with pytest.raises(SecretStoreError):
        OpenBaoSettings.from_environment(_env(KAGGLE_SECRET_PATH="a/./b"))


def test_a_short_timeout_and_a_trailing_slash_are_accepted() -> None:
    """Any positive timeout works, and the address is normalised."""
    settings = OpenBaoSettings.from_environment(_env(TIMEOUT_SECONDS="0.5", ADDR=f"{_ADDRESS}/"))

    assert (settings.timeout_seconds, settings.address) == (0.5, _ADDRESS)


@pytest.mark.parametrize("ca", [False, True], ids=["system-roots", "private-ca"])
async def test_the_client_is_configured_defensively(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ca: bool
) -> None:
    """Verified TLS (with only the private CA when given), the set timeout and no redirects."""
    certificate = tmp_path / "ca.pem"
    certificate.write_text("pem", encoding="utf-8")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    trusted: list[object] = []

    def make_context(cafile: str | None = None) -> ssl.SSLContext:
        trusted.append(cafile)
        return context

    built: list[dict[str, object]] = []
    real = httpx.AsyncClient

    def record(**kwargs: Any) -> httpx.AsyncClient:
        built.append({k: v for k, v in kwargs.items() if k != "transport"})
        return real(**kwargs)

    env = _env(TIMEOUT_SECONDS="2.5", CA_CERT=str(certificate) if ca else None)
    settings = OpenBaoSettings.from_environment(env)
    monkeypatch.setattr(ssl, "create_default_context", make_context)
    monkeypatch.setattr(httpx, "AsyncClient", record)

    await fetch_kaggle_credentials(settings, transport=_vault())

    assert built == [
        {
            "base_url": _ADDRESS,
            "verify": context if ca else True,
            "timeout": 2.5,
            "follow_redirects": False,
        }
    ]
    assert trusted == ([str(certificate)] if ca else [])


@pytest.mark.parametrize(
    ("transport", "message", "logged"),
    [
        pytest.param(
            _vault(login=lambda _: httpx.Response(403)),
            "OpenBao rejected the AppRole login (HTTP 403); "
            "check the token or AppRole and its policy",
            "OpenBao AppRole login failed with HTTP 403",
            id="login-rejected",
        ),
        pytest.param(
            _vault(login=lambda _: httpx.Response(200, json={})),
            "OpenBao's AppRole login gave no usable token",
            None,
            id="login-without-token",
        ),
        pytest.param(
            _vault(read=lambda _: httpx.Response(404)),
            "OpenBao has no secret at the configured path (secret read, HTTP 404)",
            "OpenBao secret read failed with HTTP 404",
            id="no-secret",
        ),
        pytest.param(
            _vault(read=lambda _: httpx.Response(503)),
            "OpenBao is unavailable for the secret read (HTTP 503); it may be sealed or overloaded",
            "OpenBao secret read failed with HTTP 503",
            id="sealed",
        ),
        pytest.param(
            _vault(read=lambda _: httpx.Response(200, json={})),
            "The OpenBao secret 'img-classifier/kaggle' must hold non-empty 'username' and 'key'",
            None,
            id="incomplete-secret",
        ),
    ],
)
async def test_each_failure_is_explained_and_logged(
    transport: httpx.MockTransport,
    message: str,
    logged: str | None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The client message and the operator's log line name the failing step."""
    with pytest.raises(SecretStoreError) as caught:
        await fetch_kaggle_credentials(
            OpenBaoSettings.from_environment(_approle_env()), transport=transport
        )

    ours = [r.getMessage() for r in caplog.records if r.name == "img_classifier_api.openbao"]
    assert (caught.value.message, ours) == (message, [logged] if logged else [])


async def test_a_login_without_a_token_is_an_auth_failure() -> None:
    """A 200 login with no token is still an authentication problem."""
    transport = _vault(login=lambda _: httpx.Response(200, json={}))

    with pytest.raises(SecretStoreError) as caught:
        await fetch_kaggle_credentials(
            OpenBaoSettings.from_environment(_approle_env()), transport=transport
        )

    assert caught.value.code == _AUTH_FAILED


async def test_an_unreachable_server_is_explained_by_error_type(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Only the failure's type is reported, never its text."""

    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(_TOKEN)

    with pytest.raises(SecretStoreError) as caught:
        await fetch_kaggle_credentials(
            OpenBaoSettings.from_environment(_env()), transport=httpx.MockTransport(fail)
        )

    ours = [r.getMessage() for r in caplog.records if r.name == "img_classifier_api.openbao"]
    assert (caught.value.message, ours) == (
        "Could not reach OpenBao (ConnectError); check its address, TLS and network",
        ["OpenBao unreachable: ConnectError"],
    )


def test_only_slashes_are_trimmed_from_the_address() -> None:
    """A path prefix keeps its last letters."""
    settings = OpenBaoSettings.from_environment(_env(ADDR=f"{_ADDRESS}/proxyX//"))

    assert settings.address == f"{_ADDRESS}/proxyX"
