"""The nginx edge must enforce Keycloak roles and keep the API key out of the browser.

nginx runs with the repository's own config template. Only the services around it are stand-ins:
one for oauth2-proxy (the login and role check) and one for the API, which echoes what it got.
"""

import re
import ssl
import subprocess
from collections.abc import Generator
from contextlib import ExitStack
from pathlib import Path
from typing import NamedTuple

import httpx
import pytest
import yaml
from testcontainers.core.container import DockerContainer
from testcontainers.core.network import Network
from testcontainers.core.wait_strategies import LogMessageWaitStrategy


pytestmark = [pytest.mark.integration, pytest.mark.xdist_group("sso_nginx")]

_ROOT = Path(__file__).parents[2]
_STUBS = Path(__file__).parent / "sso_stubs"
_TEMPLATE = _ROOT / "nginx" / "templates" / "default.conf.template"
_API_KEY = "edge-injected-key"
_USER_ROLE = "classifier-user"
_CREATOR_ROLE = "classifier-creator"
_CLIENT_KEY = "machine-client-key"
_HTTPS_PORT = 443
_HTTP_PORT = 80
_STARTUP_TIMEOUT = 60
_REQUEST_TIMEOUT = 10
_OK, _FOUND, _FORBIDDEN = 200, 302, 403


class _Edge(NamedTuple):
    """Where the running nginx can be reached, and the certificate that proves it."""

    https_url: str
    http_url: str
    certificate: Path


def _image(source: str, pattern: str) -> str:
    """Take an image reference from a file that already pins it, so tests use the same one."""
    match = re.search(pattern, source, re.MULTILINE)
    assert match, f"no image matches {pattern}"
    return match.group(1)


def _nginx_image() -> str:
    """The nginx image pinned in docker-compose.yml."""
    compose = yaml.safe_load((_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    return compose["services"]["nginx"]["image"]


def _python_image() -> str:
    """The Python image the API Dockerfile builds on."""
    dockerfile = (_ROOT / "apps" / "api" / "Dockerfile").read_text(encoding="utf-8")
    return _image(dockerfile, r"^FROM (python:\S+)")


def _certificate(directory: Path) -> tuple[Path, Path]:
    """Create a throwaway self-signed certificate for localhost, valid for the test run only."""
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
    return cert, key


def _logs(message: str) -> LogMessageWaitStrategy:
    """Wait for a container to log ``message``, which is its own signal that it is ready."""
    return LogMessageWaitStrategy(message).with_startup_timeout(_STARTUP_TIMEOUT)


def _stub(stack: ExitStack, network: Network, alias: str, script: str) -> None:
    """Start a stand-in service reachable on the network under the name nginx expects."""
    container = (
        DockerContainer(_python_image())
        .with_network(network)
        .with_network_aliases(alias)
        .with_volume_mapping(str(_STUBS / script), f"/stub/{script}", "ro")
        .with_command(f"python -u /stub/{script}")
        .waiting_for(_logs("ready"))
    )
    stack.enter_context(container)


def _nginx(network: Network, cert: Path, key: Path) -> DockerContainer:
    """Configure nginx with the repo's template and the edge's role and key settings."""
    # Docker would create a missing mount source as a root-owned directory, which then lingers.
    assert _TEMPLATE.is_file(), f"missing {_TEMPLATE}"
    return (
        DockerContainer(_nginx_image())
        .with_network(network)
        .with_env("IMG_CLASSIFIER_API_KEY", _API_KEY)
        .with_env("IMG_CLASSIFIER_USER_ROLE", _USER_ROLE)
        .with_env("IMG_CLASSIFIER_CREATOR_ROLE", _CREATOR_ROLE)
        .with_env("NGINX_ENVSUBST_FILTER", "^IMG_CLASSIFIER_")
        .with_volume_mapping(str(_TEMPLATE), "/etc/nginx/templates/default.conf.template", "ro")
        .with_volume_mapping(str(cert), "/etc/nginx/certs/cert.pem", "ro")
        .with_volume_mapping(str(key), "/etc/nginx/certs/key.pem", "ro")
        .with_exposed_ports(_HTTPS_PORT, _HTTP_PORT)
        .waiting_for(_logs("start worker processes"))
    )


@pytest.fixture(scope="module")
def edge(tmp_path_factory: pytest.TempPathFactory) -> Generator[_Edge]:
    """Run nginx with the repo's template in front of the stand-in services."""
    cert, key = _certificate(tmp_path_factory.mktemp("edge"))
    with ExitStack() as stack:
        network = stack.enter_context(Network())
        _stub(stack, network, "oauth2-proxy", "auth_stub.py")
        _stub(stack, network, "api", "api_stub.py")
        nginx = stack.enter_context(_nginx(network, cert, key))
        host = nginx.get_container_host_ip()
        yield _Edge(
            https_url=f"https://{host}:{nginx.get_exposed_port(_HTTPS_PORT)}",
            http_url=f"http://{host}:{nginx.get_exposed_port(_HTTP_PORT)}",
            certificate=cert,
        )


def _request(
    edge: _Edge,
    method: str,
    path: str,
    session: str | None = None,
    api_key: str | None = None,
    extra_headers: dict[str, str] | None = None,
) -> httpx.Response:
    """Send one request through nginx, verifying its certificate, without following redirects."""
    headers = {} if api_key is None else {"X-API-Key": api_key}
    headers.update(extra_headers or {})
    if session is not None:
        headers["Cookie"] = f"session={session}"
    with httpx.Client(
        verify=ssl.create_default_context(cafile=str(edge.certificate)),
        follow_redirects=False,
        timeout=_REQUEST_TIMEOUT,
    ) as client:
        return client.request(method, f"{edge.https_url}{path}", headers=headers)


@pytest.mark.parametrize(
    ("session", "method", "path", "status"),
    [
        pytest.param(None, "GET", "/", _FOUND, id="anonymous-page-goes-to-login"),
        pytest.param("outsider", "GET", "/", _FORBIDDEN, id="user-without-role-is-refused"),
        pytest.param("viewer", "GET", "/api/models", _OK, id="viewer-reads-models"),
        pytest.param("viewer", "POST", "/api/predict", _OK, id="viewer-predicts"),
        pytest.param("viewer", "GET", "/api/training/jobs", _OK, id="viewer-lists-jobs"),
        pytest.param("viewer", "POST", "/api/training/start", _FORBIDDEN, id="viewer-cannot-train"),
        pytest.param("creator", "POST", "/api/training/start", _OK, id="creator-trains"),
        pytest.param("viewer", "DELETE", "/api/datasets/x", _FORBIDDEN, id="viewer-cannot-delete"),
        pytest.param("creator", "DELETE", "/api/datasets/x", _OK, id="creator-deletes-dataset"),
        pytest.param("viewer", "POST", "/api/models/load", _FORBIDDEN, id="viewer-cannot-load"),
        pytest.param("creator", "POST", "/api/datasets/download/url", _OK, id="creator-downloads"),
        pytest.param("outsider", "POST", "/api/predict", _FORBIDDEN, id="outsider-cannot-predict"),
        pytest.param(None, "POST", "/api/training/start", _FOUND, id="anonymous-cannot-train"),
        pytest.param("viewer", "GET", "/ws", _OK, id="viewer-opens-progress-socket"),
        pytest.param(None, "GET", "/ws", _FOUND, id="anonymous-socket-goes-to-login"),
    ],
)
def test_roles_decide_access(
    edge: _Edge, session: str | None, method: str, path: str, status: int
) -> None:
    """Each user reaches only what their Keycloak roles allow."""
    assert _request(edge, method, path, session).status_code == status


def test_login_starts_the_oidc_flow_and_remembers_the_requested_page(edge: _Edge) -> None:
    """An anonymous browser gets oauth2-proxy's redirect to Keycloak, with its page to return to."""
    response = _request(edge, "GET", "/predict?x=1&y=2")

    assert (response.headers["location"], response.headers["x-seen-redirect"]) == (
        "https://keycloak.example/realms/any/auth",
        "/predict?x=1&y=2",
    )


def test_signed_in_requests_carry_the_edge_key_to_the_api(edge: _Edge) -> None:
    """The API sees the key nginx holds, so the browser never needs it."""
    body = _request(edge, "GET", "/api/models", "viewer").json()

    assert (body["api_key"], body["user"]) == (_API_KEY, "viewer")


def test_edge_key_replaces_one_the_browser_sent_with_an_empty_value(edge: _Edge) -> None:
    """An empty X-API-Key header is not a machine client: it still needs a login."""
    assert _request(edge, "GET", "/api/models", api_key="").status_code == _FOUND


def test_machine_client_key_goes_to_the_api_unchanged(edge: _Edge) -> None:
    """A script that brings its own key skips the login; the API alone judges that key."""
    body = _request(edge, "POST", "/api/training/start", api_key=_CLIENT_KEY).json()

    assert body["api_key"] == _CLIENT_KEY


def test_machine_client_cannot_pass_itself_off_as_a_signed_in_user(edge: _Edge) -> None:
    """The user header comes from oauth2-proxy only; a client's copy never reaches the API."""
    body = _request(
        edge,
        "GET",
        "/api/models",
        api_key=_CLIENT_KEY,
        extra_headers={"X-Auth-Request-User": "admin"},
    ).json()

    assert body["user"] is None


def test_health_needs_no_login(edge: _Edge) -> None:
    """Container health checks and load balancers call /health without credentials."""
    assert _request(edge, "GET", "/health").status_code == _OK


def test_plain_http_redirects_to_https(edge: _Edge) -> None:
    """Nothing is served over plain HTTP."""
    response = httpx.get(f"{edge.http_url}/api/models", follow_redirects=False)

    assert (response.status_code, response.headers["location"].startswith("https://")) == (
        301,
        True,
    )
