"""The role manager's TLS and timeout against a loopback HTTPS server: what a mock transport hides.

Keycloak's certificate must be checked against the configured CA (and the system's otherwise), and
a Keycloak that accepts the connection but never answers must fail within the timeout.
"""

import ipaddress
import json
import ssl
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from img_classifier_api.role_manager import (
    RoleManager,
    RoleManagerSettings,
    RoleManagerUnavailable,
)

pytestmark = pytest.mark.integration

_HOST = "127.0.0.1"
_SHORT_TIMEOUT = 0.5
# Well under httpx's own 5 s default, so a lost timeout setting shows.
_TIMEOUT_BUDGET_SECONDS = 2.0


def _name(common_name: str) -> x509.Name:
    """A subject or issuer with just a common name."""
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _certificate(
    subject: str,
    key: ec.EllipticCurvePrivateKey,
    issuer: tuple[x509.Certificate, ec.EllipticCurvePrivateKey] | None,
) -> x509.Certificate:
    """A day-long certificate: a CA when ``issuer`` is None, else a leaf for 127.0.0.1 it signs."""
    now = datetime.now(UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(_name(subject))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
    )
    if issuer is None:
        builder = (
            builder.issuer_name(_name(subject))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=False,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=True,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
        )
        return builder.sign(key, hashes.SHA256())
    ca, ca_key = issuer
    builder = (
        builder.issuer_name(ca.subject)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
        )
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(_HOST))]),
            critical=False,
        )
    )
    return builder.sign(ca_key, hashes.SHA256())


@dataclass(frozen=True)
class _Pki:
    """A throwaway CA file and a server certificate and key it signed."""

    ca_file: Path
    cert_file: Path
    key_file: Path


@pytest.fixture(scope="module")
def pki(tmp_path_factory: pytest.TempPathFactory) -> _Pki:
    """Generated for this run; nothing is committed."""
    work = tmp_path_factory.mktemp("pki")
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = _certificate("role-manager-test-ca", ca_key, None)
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = _certificate("keycloak", key, (ca, ca_key))
    paths = _Pki(work / "ca.pem", work / "server.pem", work / "server.key")
    paths.ca_file.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    paths.cert_file.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    paths.key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return paths


class _Server(ThreadingHTTPServer):
    """The HTTPS server; while ``hang`` is set, handlers wait for ``release`` instead of replying."""

    def __init__(self, *, hang: bool) -> None:
        """Listen on a free loopback port."""
        super().__init__((_HOST, 0), _Keycloak)
        self.hang = hang
        self.release = threading.Event()


class _Keycloak(BaseHTTPRequestHandler):
    """Answers the token request and an empty user list; hangs instead when the server says so."""

    def do_POST(self) -> None:
        """The token endpoint."""
        self._answer({"access_token": "tok", "expires_in": 300})

    def do_GET(self) -> None:
        """The user list."""
        self._answer([])

    def _answer(self, body: object) -> None:
        """Reply with ``body`` as JSON, unless the server is set to hang."""
        server = self.server
        if isinstance(server, _Server) and server.hang:
            server.release.wait()
            return
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        payload = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def _serve(pki: _Pki, *, hang: bool) -> Iterator[_Server]:
    """An HTTPS server on a free loopback port, with the test certificate."""
    server = _Server(hang=hang)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pki.cert_file, pki.key_file)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.release.set()
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def keycloak(pki: _Pki) -> Iterator[_Server]:
    """A loopback Keycloak that answers."""
    yield from _serve(pki, hang=False)


@pytest.fixture
def hung_keycloak(pki: _Pki) -> Iterator[_Server]:
    """A loopback Keycloak that accepts connections and never replies."""
    yield from _serve(pki, hang=True)


def _settings(server: _Server, ca_file: Path | None) -> RoleManagerSettings:
    """Settings pointing at ``server``, trusting ``ca_file`` (the system's CAs when None)."""
    base = f"https://{_HOST}:{server.server_address[1]}"
    return RoleManagerSettings(
        token_url=f"{base}/realms/apps/protocol/openid-connect/token",
        admin_url=f"{base}/admin/realms/apps",
        client_id="cnn-image-classifier-roles",
        client_secret="s3",
        api_client_id="cnn-image-classifier",
        ca_file=str(ca_file) if ca_file else None,
        default_role="classifier-user",
        admin_role="classifier-admin",
        managed_roles=("classifier-creator", "classifier-admin"),
    )


def test_keycloak_is_trusted_through_the_configured_ca(keycloak: _Server, pki: _Pki) -> None:
    """With the cluster CA configured, the token request and the admin call go through."""
    with RoleManager(_settings(keycloak, pki.ca_file)) as manager:
        assert manager.list_users("", 0, 10) == []


def test_keycloak_is_refused_without_its_ca(keycloak: _Server) -> None:
    """The system's CAs don't vouch for the test CA: no call is made over an unchecked connection."""
    with (
        RoleManager(_settings(keycloak, None)) as manager,
        pytest.raises(RoleManagerUnavailable) as failed,
    ):
        manager.list_users("", 0, 10)
    assert "CERTIFICATE_VERIFY_FAILED" in repr(failed.value.__cause__)


def test_a_keycloak_that_never_answers_fails_within_the_timeout(
    hung_keycloak: _Server, pki: _Pki
) -> None:
    """A hung Keycloak is unavailable after the per-request timeout, never an endless wait."""
    with RoleManager(_settings(hung_keycloak, pki.ca_file), timeout=_SHORT_TIMEOUT) as manager:
        started = time.monotonic()
        with pytest.raises(RoleManagerUnavailable):
            manager.list_users("", 0, 10)
        assert time.monotonic() - started < _TIMEOUT_BUDGET_SECONDS
