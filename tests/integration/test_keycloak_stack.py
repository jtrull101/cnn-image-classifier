"""The compose stack against a real Keycloak: sign-in, tokens and roles, end to end.

It runs the repository's own compose files, certificate and settings scripts and realm. Only the
published ports differ, so the test never collides with a running stack, and sessions are renewed as
soon as oauth2-proxy allows.
"""

import asyncio
import os
import re
import ssl
import subprocess
import time
import uuid
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx
import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus


_STARTUP_SECONDS = 600
# The global --timeout is shorter than the stack's own startup budget and would cut setup short
# when the machine is busy, so this module's limit covers that budget plus its requests.
pytestmark = [
    pytest.mark.integration,
    pytest.mark.image,
    pytest.mark.slow,
    pytest.mark.xdist_group("keycloak_stack"),
    pytest.mark.timeout(_STARTUP_SECONDS + 120),
]

_ROOT = Path(__file__).parents[2]
_REALM = "cnn-image-classifier-local"
_TIMEOUT = 30
_MAX_REDIRECTS = 10
_OK, _UNAUTHORIZED, _FORBIDDEN, _NOT_FOUND = 200, 401, 403, 404
_RENEWAL_DEADLINE_SECONDS = 10
_LOAD_REQUESTS, _LOAD_CLIENTS, _P95_BUDGET_SECONDS = 400, 20, 2.0
_PORTS_OVERRIDE = """
services:
  oauth2-proxy:
    environment:
      # Renew sessions as soon as possible, to exercise the refresh path
      OAUTH2_PROXY_COOKIE_REFRESH: 1ns
  nginx:
    ports: !override ["127.0.0.1::443"]
  keycloak:
    ports: !override ["127.0.0.1::8443"]
"""


@dataclass(frozen=True)
class _Stack:
    """The running stack: its settings and where its two public endpoints were published."""

    settings: dict[str, str]
    tls: ssl.SSLContext
    addresses: dict[str, str]
    compose: Callable[..., str]

    def reach(self, url: str) -> str:
        """The published address standing for ``url``'s public host and port."""
        parts = urlsplit(url)
        netloc = self.addresses.get(f"{parts.scheme}://{parts.netloc}", parts.netloc)
        return urlunsplit(parts._replace(netloc=netloc))

    def client(self) -> httpx.Client:
        """A browser-like client that trusts only this stack's certificates."""
        return httpx.Client(verify=self.tls, timeout=_TIMEOUT, follow_redirects=False)


def _compose(project: str, env_file: Path, ports: Path, env: dict[str, str], *args: str) -> str:
    """Run docker compose on the repository's files and return its output."""
    command = [
        *("docker", "compose", "--project-name", project, "--env-file", str(env_file)),
        *("-f", str(_ROOT / "docker-compose.yml")),
        *("-f", str(_ROOT / "docker-compose.keycloak.yml")),
        "-f",
        str(ports),
    ]
    if env.get("CLASSIFIER_CHECK_IMAGE"):
        command.extend(("-f", str(_ROOT / "tests/integration/check-image.yml")))
    command.extend(args)
    done = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr[-4000:]
    return done.stdout.strip()


@pytest.fixture(scope="module")
def stack(tmp_path_factory: pytest.TempPathFactory) -> Generator[_Stack]:
    """Start Keycloak, oauth2-proxy, nginx and the API, and remove them afterwards."""
    work = tmp_path_factory.mktemp("stack")
    # Containers run as other users and must be able to read the throwaway certificates.
    work.chmod(0o755)
    env = {
        **os.environ,
        "IMG_CLASSIFIER_TLS_CERTS_DIR": str(work / "tls"),
        "IMG_CLASSIFIER_KEYCLOAK_CERTS_DIR": str(work / "keycloak"),
    }
    env_file = work / "local.env"
    for script, args in (("generate-certs.sh", []), ("generate-local-env.sh", [str(env_file)])):
        subprocess.run(
            ["bash", str(_ROOT / "scripts" / script), *args],
            env=env,
            check=True,
            capture_output=True,
        )
    ports = work / "ports.yml"
    ports.write_text(_PORTS_OVERRIDE, encoding="utf-8")
    project = f"classifier-test-{uuid.uuid4().hex[:8]}"

    def run(*args: str) -> str:
        return _compose(project, env_file, ports, env, *args)

    try:
        build = "--no-build" if env.get("CLASSIFIER_CHECK_IMAGE") else "--build"
        run("up", build, "--detach", "--wait", "--wait-timeout", str(_STARTUP_SECONDS))
        tls = ssl.create_default_context(cafile=str(work / "keycloak" / "ca.crt"))
        tls.load_verify_locations(cafile=str(work / "tls" / "cert.pem"))
        settings = dict(
            line.split("=", 1) for line in env_file.read_text(encoding="utf-8").splitlines()
        )
        yield _Stack(
            settings=settings,
            tls=tls,
            compose=run,
            addresses={
                "https://localhost": run("port", "nginx", "443"),
                "https://localhost:8443": run("port", "keycloak", "8443"),
            },
        )
    finally:
        run("down", "--volumes", "--timeout", "5")


def _follow(stack: _Stack, client: httpx.Client, response: httpx.Response) -> httpx.Response:
    """Follow redirects between the app and Keycloak by their public names."""
    for _ in range(_MAX_REDIRECTS):
        if not response.is_redirect:
            return response
        target = response.next_request
        assert target is not None
        response = client.get(stack.reach(str(target.url)))
    raise AssertionError("too many redirects")


def _sign_in(stack: _Stack, client: httpx.Client, user: str) -> httpx.Response:
    """Walk the browser's path: app, Keycloak login form, back to the app."""
    page = _follow(stack, client, client.get(stack.reach("https://localhost/api/v1/models")))
    form = re.search(r'<form[^>]+id="kc-form-login"[^>]+action="([^"]+)"', page.text) or re.search(
        r'action="([^"]+login-actions/authenticate[^"]+)"', page.text
    )
    assert form, f"no login form in {page.status_code} {page.text[:500]}"
    credentials = {"username": user, "password": stack.settings["IMG_CLASSIFIER_LOCAL_PASSWORD"]}
    posted = client.post(stack.reach(unescape(form.group(1))), data=credentials)
    return _follow(stack, client, posted)


def _service_token(stack: _Stack) -> str:
    """A script's token, obtained with its client credentials."""
    url = f"https://localhost:8443/realms/{_REALM}/protocol/openid-connect/token"
    with stack.client() as client:
        response = client.post(
            stack.reach(url),
            data={"grant_type": "client_credentials"},
            auth=(
                "cnn-image-classifier-service",
                stack.settings["IMG_CLASSIFIER_SERVICE_CLIENT_SECRET"],
            ),
        )
    return response.raise_for_status().json()["access_token"]


@pytest.mark.parametrize(
    ("user", "read", "write"),
    [
        pytest.param("viewer", _OK, _FORBIDDEN, id="viewer-reads-only"),
        pytest.param("creator", _OK, _NOT_FOUND, id="creator-may-change"),
    ],
)
def test_a_signed_in_user_does_what_their_roles_allow(
    stack: _Stack, user: str, read: int, write: int
) -> None:
    """Sign-in through Keycloak ends with the API accepting the user's own token."""
    with stack.client() as client:
        landed = _sign_in(stack, client, user)
        changed = client.delete(stack.reach("https://localhost/api/v1/models/missing"))

    assert (landed.status_code, changed.status_code) == (read, write)


def test_a_user_without_a_role_is_refused(stack: _Stack) -> None:
    """A realm account alone gives no access to the classifier."""
    with stack.client() as client:
        assert _sign_in(stack, client, "outsider").status_code == _FORBIDDEN


@pytest.mark.parametrize(
    ("authorization", "status"),
    [
        pytest.param("service", _OK, id="service-token->200"),
        pytest.param("Bearer forged.token.value", _UNAUTHORIZED, id="forged->401"),
    ],
)
def test_a_script_is_judged_by_its_token(stack: _Stack, authorization: str, status: int) -> None:
    """Client-credentials tokens work without a browser; anything else is refused by the API."""
    if authorization == "service":
        authorization = f"Bearer {_service_token(stack)}"
    with stack.client() as client:
        response = client.get(
            stack.reach("https://localhost/api/v1/models"), headers={"Authorization": authorization}
        )

    assert response.status_code == status


def _first_renewal(stack: _Stack, client: httpx.Client) -> httpx.Response:
    """The first response that carries a renewed session cookie.

    oauth2-proxy renews a session once the clock passes into the second after it was issued and
    announces that only on the request that did it, so there is no event to wait for: keep asking,
    up to an explicit deadline.
    """
    deadline = time.monotonic() + _RENEWAL_DEADLINE_SECONDS
    url = stack.reach("https://localhost/api/v1/models")
    while time.monotonic() < deadline:
        response = client.get(url)
        assert response.status_code == _OK
        if "_oauth2_proxy" in response.headers.get("set-cookie", ""):
            return response
    raise AssertionError("the session was never renewed")


def test_a_renewed_session_keeps_working(stack: _Stack) -> None:
    """The cookie oauth2-proxy renews during a request reaches the browser intact."""
    with stack.client() as client:
        _sign_in(stack, client, "viewer")
        before = client.cookies.get("_oauth2_proxy")
        _first_renewal(stack, client)
        after = client.cookies.get("_oauth2_proxy")
        again = client.get(stack.reach("https://localhost/api/v1/models"))

    assert (after != before, again.status_code) == (True, _OK)


async def _socket(stack: _Stack, headers: dict[str, str]) -> str:
    """Open the progress WebSocket through nginx and return the first message."""
    url = stack.reach("https://localhost/ws").replace("https://", "wss://")
    # Keep TLS reads and writes on one event loop during the upgrade.
    async with connect(
        url, ssl=stack.tls, additional_headers=headers, open_timeout=_TIMEOUT
    ) as socket:
        async with asyncio.timeout(_TIMEOUT):
            return str(await socket.recv())


@pytest.mark.parametrize("caller", ["browser", "script"])
async def test_the_progress_socket_takes_the_callers_token(stack: _Stack, caller: str) -> None:
    """Browsers get their token added by nginx; scripts send their own."""
    with stack.client() as client:
        if caller == "browser":
            _sign_in(stack, client, "viewer")
            cookies = "; ".join(f"{name}={value}" for name, value in client.cookies.items())
            headers = {"Cookie": cookies}
        else:
            headers = {"Authorization": f"Bearer {_service_token(stack)}"}

    assert "connected" in await _socket(stack, headers)


async def test_concurrent_script_sockets_complete_the_handshake(stack: _Stack) -> None:
    """Every simultaneous TLS upgrade must return the authenticated welcome message."""
    headers = {"Authorization": f"Bearer {_service_token(stack)}"}
    messages = await asyncio.gather(*(_socket(stack, headers) for _ in range(_LOAD_CLIENTS)))
    assert all("connected" in message for message in messages)


async def test_the_progress_socket_refuses_a_forged_token(stack: _Stack) -> None:
    """The handshake fails before the connection opens."""
    with pytest.raises(InvalidStatus):
        await _socket(stack, {"Authorization": "Bearer forged.token.value"})


def test_tokens_still_work_while_keycloak_is_unreachable(stack: _Stack) -> None:
    """The API has cached the signing keys, so a short identity outage does not stop scripts."""
    headers = {"Authorization": f"Bearer {_service_token(stack)}"}
    url = stack.reach("https://localhost/api/v1/models")
    with stack.client() as client:
        assert client.get(url, headers=headers).status_code == _OK
        stack.compose("pause", "keycloak")
        try:
            during = client.get(url, headers=headers)
        finally:
            stack.compose("unpause", "keycloak")

    assert during.status_code == _OK


def test_concurrent_script_requests_stay_fast_and_succeed(stack: _Stack) -> None:
    """Token checks hold up under sustained concurrent load."""
    headers = {"Authorization": f"Bearer {_service_token(stack)}"}
    url = stack.reach("https://localhost/api/v1/models")
    with stack.client() as client, ThreadPoolExecutor(_LOAD_CLIENTS) as pool:
        responses = list(
            pool.map(lambda _: client.get(url, headers=headers), range(_LOAD_REQUESTS))
        )

    seconds = sorted(response.elapsed.total_seconds() for response in responses)
    assert {response.status_code for response in responses} == {_OK}
    assert seconds[int(len(seconds) * 0.95)] < _P95_BUDGET_SECONDS


_WRITE_CHECK = """
import pathlib, sys

def writable(directory: str) -> bool:
    try:
        (pathlib.Path(directory) / "probe").write_text("x")
    except OSError:
        return False
    return True

print(*(writable(d) for d in sys.argv[1:]))
"""


def test_the_api_writes_only_to_its_data_volumes_and_scratch_space(stack: _Stack) -> None:
    """With a read-only root filesystem, data still persists and the image cannot be changed."""
    directories = [
        "/app/apps/api/data",
        "/home/app/.local/share/img_classifier",
        "/tmp",
        "/app/apps/api",
        "/home/app",
    ]

    answer = stack.compose("exec", "-T", "api", "python", "-c", _WRITE_CHECK, *directories)

    assert answer == "True True True False False"
