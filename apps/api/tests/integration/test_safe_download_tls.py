"""Pinned downloads over real TLS: the certificate is checked against the host name, not the IP.

The server listens on loopback with a certificate generated for the run, so the address rule is
replaced here; it has its own unit tests.
"""

import ssl
import subprocess
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from img_classifier_api.safe_download import DownloadLimits, DownloadRefused, Network, download

pytestmark = [pytest.mark.integration, pytest.mark.xdist_group("tls-download")]

_HOST = "files.test"
_LOOPBACK = "127.0.0.1"
_BODY = b"dataset-bytes" * 1000
_LIMITS = DownloadLimits(max_bytes=1_000_000, max_seconds=30.0)


class _Handler(BaseHTTPRequestHandler):
    """Serves the body at /data and redirects /moved to it."""

    def do_GET(self) -> None:
        """Answer one request."""
        if self.path.startswith("/signed") and self.path != "/signed?signature=test-value":
            self.send_error(403)
            return
        if self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "/data")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(_BODY)))
        self.end_headers()
        self.wfile.write(_BODY)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the test output quiet."""


@dataclass(frozen=True)
class _Server:
    """A running TLS server and the CA that signed its certificate."""

    port: int
    ca: Path


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Server]:
    """A loopback HTTPS server whose certificate names only ``files.test``."""
    directory = tmp_path_factory.mktemp("tls")
    key, cert = directory / "key.pem", directory / "cert.pem"
    subprocess.run(
        [
            *("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1"),
            *("-subj", f"/CN={_HOST}", "-addext", f"subjectAltName=DNS:{_HOST}"),
            *("-keyout", str(key), "-out", str(cert)),
        ],
        check=True,
        capture_output=True,
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    httpd = ThreadingHTTPServer((_LOOPBACK, 0), _Handler)
    httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
    thread = threading.Thread(target=httpd.serve_forever)
    thread.start()
    try:
        yield _Server(httpd.server_address[1], cert)
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


def _network(server: _Server) -> Network:
    """Resolve every name to the test server and trust only its certificate."""
    return Network(
        resolve=lambda host, port: [_LOOPBACK],
        allows=lambda address: address == _LOOPBACK,
        tls=ssl.create_default_context(cafile=str(server.ca)),
    )


@pytest.mark.parametrize("path", ["/data", "/moved", "/signed?signature=test-value#local"])
def test_downloads_through_the_pinned_address(server: _Server, tmp_path: Path, path: str) -> None:
    """Connecting by IP still verifies the host name, directly and after a redirect."""
    url = f"https://{_HOST}:{server.port}{path}"

    download(url, tmp_path / "f", {}, _LIMITS, _network(server))

    assert (tmp_path / "f").read_bytes() == _BODY


def test_a_certificate_for_another_name_is_rejected(server: _Server, tmp_path: Path) -> None:
    """Pinning does not weaken verification: the wrong host name fails the handshake."""
    url = f"https://other.test:{server.port}/data"

    with pytest.raises(httpx.ConnectError, match="CERTIFICATE_VERIFY_FAILED"):
        download(url, tmp_path / "f", {}, _LIMITS, _network(server))


def test_the_default_rules_refuse_a_loopback_server(server: _Server, tmp_path: Path) -> None:
    """With the real address rule the same server is unreachable."""
    network = Network(resolve=lambda host, port: [_LOOPBACK])

    with pytest.raises(DownloadRefused):
        download(f"https://{_HOST}:{server.port}/data", tmp_path / "f", {}, _LIMITS, network)
