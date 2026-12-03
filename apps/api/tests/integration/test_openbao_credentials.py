"""The Kaggle credentials come from a real OpenBao over TLS, and every failure is typed and quiet.

OpenBao runs in a Testcontainer in dev mode with its own TLS certificate. The token, the AppRole
and the Kaggle values are generated for each run, so nothing here is a real secret.
"""

import logging
import secrets
import socket
import ssl
import subprocess
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import LogMessageWaitStrategy

from img_classifier_api.openbao import (
    KaggleCredentials,
    OpenBaoSettings,
    SecretStoreError,
    SecretStoreErrorCode,
    fetch_kaggle_credentials,
)

pytestmark = [pytest.mark.integration, pytest.mark.xdist_group("openbao")]

# Pinned by tag and digest, like every image in this repository.
_IMAGE = "ghcr.io/openbao/openbao:2.7.3@sha256:ba4b133eb9586630024e71a617e66f37f29cc3534cdd46a6233e098ceded8dc9"
_PORT = 8200
_STARTUP_TIMEOUT = 90
_REQUEST_TIMEOUT = 10
_LOOKUP_TIMEOUT_SECONDS = 1.0
_TIMEOUT_BOUND_SECONDS = 5.0
_SECRET_BYTES = 12
_KAGGLE_PATH = "img-classifier/kaggle"
_INCOMPLETE_PATH = "team/incomplete"
_MISSING_PATH = "team/missing"
_CODE = SecretStoreErrorCode


@dataclass(frozen=True)
class _Vault:
    """A running OpenBao and everything a test needs to talk to it."""

    container: DockerContainer
    address: str
    ca_cert: Path
    role_id: str
    secret_id: str
    token: str
    username: str
    key: str
    others: tuple[str, ...]


def _generated() -> str:
    """A random value for a test secret."""
    return secrets.token_hex(_SECRET_BYTES)


def _policy(path: str) -> str:
    """An ACL policy that lets the holder read KV v2 data under ``path``."""
    return f'path "secret/data/{path}" {{ capabilities = ["read"] }}'


def _provision(client: httpx.Client, base: str, root: dict[str, str]) -> tuple[str, str, str]:
    """Create the AppRole, a limited token and the secrets; return role id, secret id, token."""
    steps = [
        ("POST", "/v1/sys/auth/approle", {"type": "approle"}),
        ("PUT", "/v1/sys/policies/acl/classifier", {"policy": _policy(f"{_KAGGLE_PATH}")}),
        ("PUT", "/v1/sys/policies/acl/team", {"policy": _policy("team/*")}),
        (
            "POST",
            "/v1/auth/approle/role/classifier",
            {"token_policies": ["classifier", "team"], "token_ttl": "5m"},
        ),
    ]
    for method, path, body in steps:
        client.request(method, f"{base}{path}", headers=root, json=body).raise_for_status()
    role_id = client.get(f"{base}/v1/auth/approle/role/classifier/role-id", headers=root).json()
    secret_id = client.post(f"{base}/v1/auth/approle/role/classifier/secret-id", headers=root)
    token = client.post(
        f"{base}/v1/auth/token/create", headers=root, json={"policies": ["classifier", "team"]}
    )
    return (
        role_id["data"]["role_id"],
        secret_id.json()["data"]["secret_id"],
        token.json()["auth"]["client_token"],
    )


@pytest.fixture(scope="module")
def vault(tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Vault]:
    """Start OpenBao with TLS and a freshly provisioned AppRole, token and secrets."""
    root_token = _generated()
    username, key = _generated(), _generated()
    container = (
        DockerContainer(_IMAGE)
        .with_kwargs(cap_add=["IPC_LOCK"])
        .with_command(
            f"server -dev -dev-tls -dev-root-token-id={root_token} "
            f"-dev-listen-address=0.0.0.0:{_PORT}"
        )
        .with_exposed_ports(_PORT)
        .waiting_for(
            LogMessageWaitStrategy("OpenBao server started!").with_startup_timeout(_STARTUP_TIMEOUT)
        )
    )
    with container:
        exit_code, ca_pem = container.get_wrapped_container().exec_run(
            ["sh", "-c", "cat /tmp/vault-tls*/vault-ca.pem"]
        )
        assert exit_code == 0, "could not read the dev CA certificate"
        assert isinstance(ca_pem, bytes)
        ca_cert = tmp_path_factory.mktemp("openbao") / "ca.pem"
        ca_cert.write_bytes(ca_pem)
        base = f"https://{container.get_container_host_ip()}:{container.get_exposed_port(_PORT)}"
        root = {"X-Vault-Token": root_token}
        with httpx.Client(
            verify=ssl.create_default_context(cafile=str(ca_cert)), timeout=_REQUEST_TIMEOUT
        ) as client:
            role_id, secret_id, token = _provision(client, base, root)
            for path, data in (
                (_KAGGLE_PATH, {"username": username, "key": key}),
                (_INCOMPLETE_PATH, {"username": username}),
            ):
                client.post(
                    f"{base}/v1/secret/data/{path}", headers=root, json={"data": data}
                ).raise_for_status()
        yield _Vault(
            container, base, ca_cert, role_id, secret_id, token, username, key, (root_token,)
        )


def _settings(vault: _Vault, **overrides: str) -> OpenBaoSettings:
    """Settings for the test OpenBao: AppRole by default, TLS verified with its CA."""
    env = {
        "IMG_CLASSIFIER_OPENBAO_ADDR": vault.address,
        "IMG_CLASSIFIER_OPENBAO_CA_CERT": str(vault.ca_cert),
        "IMG_CLASSIFIER_OPENBAO_ROLE_ID": vault.role_id,
        "IMG_CLASSIFIER_OPENBAO_SECRET_ID": vault.secret_id,
        "IMG_CLASSIFIER_OPENBAO_TIMEOUT_SECONDS": str(_LOOKUP_TIMEOUT_SECONDS),
    }
    env.update({f"IMG_CLASSIFIER_OPENBAO_{k}": v for k, v in overrides.items() if v})
    for name in [k for k, v in overrides.items() if not v]:
        env.pop(f"IMG_CLASSIFIER_OPENBAO_{name}", None)
    return OpenBaoSettings.from_environment(env)


async def _failure(settings: OpenBaoSettings) -> SecretStoreError:
    """The SecretStoreError a lookup raises."""
    with pytest.raises(SecretStoreError) as caught:
        await fetch_kaggle_credentials(settings)
    return caught.value


def _secrets_in(text: str, vault: _Vault) -> list[str]:
    """Which secrets of this run appear in ``text``."""
    secrets_of_run = (vault.token, vault.secret_id, vault.key, vault.username, *vault.others)
    return [secret for secret in secrets_of_run if secret in text]


async def test_approle_login_reads_the_kaggle_secret(vault: _Vault) -> None:
    """AppRole login against a real OpenBao over TLS gives the stored credentials."""
    credentials = await fetch_kaggle_credentials(_settings(vault))

    assert credentials == KaggleCredentials(username=vault.username, key=vault.key)
    assert (credentials.username, credentials.key) == (vault.username, vault.key)


async def test_a_token_reads_the_kaggle_secret(vault: _Vault) -> None:
    """A static token works without any login."""
    settings = _settings(vault, ROLE_ID="", SECRET_ID="", TOKEN=vault.token)

    credentials = await fetch_kaggle_credentials(settings)

    assert (credentials.username, credentials.key) == (vault.username, vault.key)


async def test_a_wrong_secret_id_is_an_auth_failure(
    vault: _Vault, caplog: pytest.LogCaptureFixture
) -> None:
    """OpenBao refuses the login; the error says so and shows no secret."""
    wrong = _generated()

    with caplog.at_level(logging.DEBUG):
        error = await _failure(_settings(vault, SECRET_ID=wrong))

    assert (
        error.code,
        _secrets_in(f"{error.message} {caplog.text}", vault),
        wrong in caplog.text,
    ) == (
        _CODE.AUTH_FAILED,
        [],
        False,
    )


async def test_a_bad_token_is_an_auth_failure(
    vault: _Vault, caplog: pytest.LogCaptureFixture
) -> None:
    """A token OpenBao does not know is refused, and its value is not logged."""
    bad = _generated()

    with caplog.at_level(logging.DEBUG):
        error = await _failure(_settings(vault, ROLE_ID="", SECRET_ID="", TOKEN=bad))

    assert (error.code, bad in f"{error.message} {caplog.text}") == (_CODE.AUTH_FAILED, False)


async def test_a_path_outside_the_policy_is_an_auth_failure(vault: _Vault) -> None:
    """OpenBao answers 403 for a path the policy does not cover, so it reads as denied access."""
    error = await _failure(_settings(vault, KAGGLE_SECRET_PATH="somewhere/else"))

    assert error.code == _CODE.AUTH_FAILED


async def test_a_missing_secret_is_unavailable(vault: _Vault) -> None:
    """A readable path with no secret is a missing secret, not an auth problem."""
    error = await _failure(_settings(vault, KAGGLE_SECRET_PATH=_MISSING_PATH))

    assert error.code == _CODE.SECRET_UNAVAILABLE


async def test_a_secret_without_a_key_is_unavailable_and_not_leaked(
    vault: _Vault, caplog: pytest.LogCaptureFixture
) -> None:
    """The secret exists but lacks the key; the error says so without printing its contents."""
    with caplog.at_level(logging.DEBUG):
        error = await _failure(_settings(vault, KAGGLE_SECRET_PATH=_INCOMPLETE_PATH))

    assert (error.code, _secrets_in(f"{error.message} {caplog.text}", vault)) == (
        _CODE.SECRET_UNAVAILABLE,
        [],
    )


async def test_tls_is_verified_so_an_unknown_ca_fails(vault: _Vault) -> None:
    """Without the CA that signed OpenBao's certificate the connection is refused."""
    error = await _failure(_settings(vault, CA_CERT=""))

    assert error.code == _CODE.UNREACHABLE


async def test_a_different_ca_fails(vault: _Vault, tmp_path: Path) -> None:
    """Trusting some other CA does not make OpenBao's certificate acceptable."""
    other = tmp_path / "other-ca.pem"
    other.write_text(_self_signed(tmp_path), encoding="utf-8")

    error = await _failure(_settings(vault, CA_CERT=str(other)))

    assert error.code == _CODE.UNREACHABLE


def _self_signed(directory: Path) -> str:
    """A throwaway certificate unrelated to OpenBao, made with openssl."""
    key, cert = directory / "k.pem", directory / "c.pem"
    subprocess.run(
        [
            *("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1"),
            *("-subj", "/CN=other", "-keyout", str(key), "-out", str(cert)),
        ],
        check=True,
        capture_output=True,
    )
    return cert.read_text(encoding="utf-8")


async def test_a_closed_port_is_unreachable_quickly(vault: _Vault) -> None:
    """Nothing listening is reported as unreachable, not as a hang."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
    started = time.monotonic()

    error = await _failure(_settings(vault, ADDR=f"https://127.0.0.1:{free_port}"))

    assert (error.code, time.monotonic() - started < _TIMEOUT_BOUND_SECONDS) == (
        _CODE.UNREACHABLE,
        True,
    )


async def test_a_frozen_openbao_times_out_within_the_configured_bound(vault: _Vault) -> None:
    """A paused OpenBao accepts connections but never answers; the timeout ends the wait."""
    wrapped = vault.container.get_wrapped_container()
    wrapped.pause()
    started = time.monotonic()
    try:
        error = await _failure(_settings(vault))
        elapsed = time.monotonic() - started
    finally:
        wrapped.unpause()

    assert (error.code, elapsed < _TIMEOUT_BOUND_SECONDS) == (_CODE.UNREACHABLE, True)


async def test_the_lookup_recovers_after_openbao_comes_back(vault: _Vault) -> None:
    """After a freeze ends the very next lookup succeeds, with no state to reset."""
    wrapped = vault.container.get_wrapped_container()
    wrapped.pause()
    try:
        await _failure(_settings(vault))
    finally:
        wrapped.unpause()

    credentials = await fetch_kaggle_credentials(_settings(vault))

    assert credentials.username == vault.username
