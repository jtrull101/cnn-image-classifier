"""The compose stack against a real Keycloak: sign-in, tokens and roles, end to end.

Use the repository Compose files and realm with a private gRPC listener, random loopback ports
and session renewal as soon as oauth2-proxy allows.
"""

import asyncio
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import time
import uuid
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from html import unescape
from pathlib import Path
from threading import Barrier
from typing import Self
from urllib.parse import quote, urlsplit, urlunsplit

import grpc
import httpx
import pytest
from classifier.v1 import classifier_pb2 as rpc
from classifier.v1.classifier_pb2_grpc import ClassifierServiceStub
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from google.protobuf.json_format import ParseDict
from jwt import api_jwt
from PIL import Image
from tests.chaos import ScenarioBuilder, Trigger
from websockets.asyncio.client import ClientConnection, connect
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
# Exercise a non-default cap above gRPC's usual 4 MiB receive limit.
_STACK_UPLOAD_BYTES = 5 * 1024 * 1024
_REFUSED_URL = "https://127.0.0.1/sample.zip"
_LOAD_REQUESTS, _LOAD_CLIENTS, _P95_BUDGET_SECONDS = 400, 20, 2.0
_COMPARISON_REQUESTS, _COMPARISON_CLIENTS = 100, 4
_COMPARISON_MODELS = 2
_PORTS_OVERRIDE = """
services:
  api:
    ports: ["127.0.0.1::50051"]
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

    work: Path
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
        str(_ROOT / "docker-compose.grpc.yml"),
        "-f",
        str(ports),
    ]
    if env.get("CLASSIFIER_CHECK_IMAGE"):
        command.extend(("-f", str(_ROOT / "tests/integration/check-image.yml")))
    command.extend(args)
    done = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr[-4000:]
    return done.stdout.strip()


def _grpc_certificates(work: Path) -> None:
    """Trust one ephemeral client and keep its private key out of the API mount."""
    tls = work / "grpc"
    tls.mkdir()
    for name in ("server.key", "server.crt"):
        shutil.copy(work / "keycloak" / name, tls / name)
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-nodes",
            "-days",
            "1",
            "-newkey",
            "rsa:2048",
            "-subj",
            "/CN=healthscan",
            "-addext",
            "extendedKeyUsage=clientAuth",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-out",
            str(tls / "client-ca.crt"),
            "-keyout",
            str(work / "client.key"),
        ],
        check=True,
        capture_output=True,
        timeout=_TIMEOUT,
    )


@pytest.fixture(scope="module")
def stack(tmp_path_factory: pytest.TempPathFactory) -> Generator[_Stack]:
    """Start Keycloak, oauth2-proxy, nginx and the API, and remove them afterwards."""
    work = tmp_path_factory.mktemp("stack")
    # Containers run as other users and must be able to read the throwaway certificates.
    work.chmod(0o755)
    env = {
        **os.environ,
        "IMG_CLASSIFIER_MAX_UPLOAD_BYTES": str(_STACK_UPLOAD_BYTES),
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
    _grpc_certificates(work)
    env["IMG_CLASSIFIER_GRPC_TLS_DIR"] = str(work / "grpc")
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
            work=work,
            settings=settings,
            tls=tls,
            compose=run,
            addresses={
                "grpc": run("port", "api", "50051"),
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


def test_tokens_still_work_while_keycloak_is_unreachable(
    stack: _Stack, synthetic_dataset: str
) -> None:
    """The API has cached the signing keys, so a short identity outage does not stop scripts."""
    headers = {"Authorization": f"Bearer {_service_token(stack)}"}
    url = stack.reach("https://localhost/api/v1/models")
    with stack.client() as client, _channel(stack) as channel:
        assert client.get(url, headers=headers).status_code == _OK
        stub = ClassifierServiceStub(channel)
        metadata = (("authorization", headers["Authorization"]),)
        comparison = rpc.ComparePredictionsRequest(image=_sample_image())
        inspect = rpc.GetDatasetInfoRequest(dataset_path=synthetic_dataset)
        download = rpc.StartDownloadRequest(url=_REFUSED_URL, idempotency_key=uuid.uuid4().hex)
        stack.compose("pause", "keycloak")
        try:
            during = client.get(url, headers=headers)
            queued = stub.StartDownload(download, metadata=metadata, timeout=_TIMEOUT)
            found = stub.DiscoverModels(
                rpc.DiscoverModelsRequest(), metadata=metadata, timeout=_TIMEOUT
            )
            models = stub.ListModels(rpc.ListModelsRequest(), metadata=metadata, timeout=_TIMEOUT)
            info = stub.GetDatasetInfo(inspect, metadata=metadata, timeout=_TIMEOUT)
            scores = stub.ComparePredictions(comparison, metadata=metadata, timeout=_TIMEOUT)
            snapshot = stub.GetHealth(rpc.GetHealthRequest(), metadata=metadata, timeout=_TIMEOUT)
        finally:
            stack.compose("unpause", "keycloak")
        retry = stub.StartDownload(download, metadata=_metadata(stack), timeout=_TIMEOUT)
        assert retry.replayed
        assert retry.job_id == queued.job_id
        assert info == stub.GetDatasetInfo(inspect, metadata=_metadata(stack), timeout=_TIMEOUT)
        assert scores.predictions
        assert all(score.class_name != "ERROR" for score in scores.predictions.values())
        assert scores == stub.ComparePredictions(
            comparison, metadata=_metadata(stack), timeout=_TIMEOUT
        )
        assert found == stub.DiscoverModels(
            rpc.DiscoverModelsRequest(), metadata=_metadata(stack), timeout=_TIMEOUT
        )
        assert models == stub.ListModels(
            rpc.ListModelsRequest(), metadata=_metadata(stack), timeout=_TIMEOUT
        )
        renewed = stub.GetHealth(
            rpc.GetHealthRequest(), metadata=_metadata(stack), timeout=_TIMEOUT
        )

    assert during.status_code == _OK
    assert snapshot.status == renewed.status == "healthy"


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


def _credentials(stack: _Stack, *, identity: bool = True) -> grpc.ChannelCredentials:
    """Connect to the isolated gRPC port, trusting only the test CA."""
    return grpc.ssl_channel_credentials(
        root_certificates=(stack.work / "keycloak/ca.crt").read_bytes(),
        private_key=(stack.work / "client.key").read_bytes() if identity else None,
        certificate_chain=(stack.work / "grpc/client-ca.crt").read_bytes() if identity else None,
    )


def _channel(stack: _Stack, *, identity: bool = True) -> grpc.Channel:
    """Connect to the private container listener."""
    return grpc.secure_channel(stack.addresses["grpc"], _credentials(stack, identity=identity))


def _metadata(stack: _Stack) -> tuple[tuple[str, str], ...]:
    """Authenticate with the same service role as the HTTP reference client."""
    return (("authorization", f"Bearer {_service_token(stack)}"),)


def _warm_stub(
    channel: grpc.Channel, metadata: tuple[tuple[str, str], ...]
) -> ClassifierServiceStub:
    """Complete TLS before timing without starting grpcio's connectivity poller."""
    stub = ClassifierServiceStub(channel)
    stub.GetHealth(rpc.GetHealthRequest(), metadata=metadata, timeout=_P95_BUDGET_SECONDS)
    return stub


async def _batch_frames(
    socket: ClientConnection, count: int, filename: str
) -> tuple[str, list[float]]:
    """Measure every frame gap and check ordered delivery without upload names."""
    started = time.perf_counter()
    intervals: list[float] = []
    batch_ids: set[str] = set()
    for position, expected in enumerate((*range(count + 1), count)):
        raw = await socket.recv()
        now = time.perf_counter()
        intervals.append(now - started)
        started = now
        assert filename not in str(raw)
        frame = json.loads(raw)
        assert frame["completed"] == expected
        assert frame["total"] == count
        if 0 < position <= count:
            assert "current_image" not in frame
        batch_ids.add(frame["batch_id"])
    assert len(batch_ids) == 1
    return batch_ids.pop(), intervals


@pytest.mark.parametrize(
    ("viewers", "count"),
    [
        pytest.param(1, 1, id="single-image"),
        # Each batch includes start and completion frames as well as per-image progress.
        pytest.param(_LOAD_CLIENTS, _LOAD_REQUESTS // _LOAD_CLIENTS - 2, id="fan-out"),
    ],
)
async def test_batch_observer_receives_counts_without_names(
    stack: _Stack, viewers: int, count: int
) -> None:
    """Signed-in viewers receive every progress frame without another caller's names."""
    with stack.client() as viewer:
        _sign_in(stack, viewer, "viewer")
        cookies = "; ".join(f"{name}={value}" for name, value in viewer.cookies.items())
    headers = dict(_metadata(stack))
    url = stack.reach("https://localhost/ws").replace("https://", "wss://")
    image = io.BytesIO()
    Image.new("RGB", (64, 64), "navy").save(image, "JPEG")
    filename = "private-subject-123.jpg"
    async with (
        AsyncExitStack() as connections,
        httpx.AsyncClient(verify=stack.tls, timeout=_TIMEOUT) as uploader,
        asyncio.timeout(_TIMEOUT),
    ):
        sockets = await asyncio.gather(
            *(
                connections.enter_async_context(
                    connect(
                        url,
                        ssl=stack.tls,
                        additional_headers={"Cookie": cookies},
                        open_timeout=_TIMEOUT,
                    )
                )
                for _ in range(viewers)
            )
        )
        for socket in sockets:
            assert "connected" in str(await socket.recv())
        async with asyncio.TaskGroup() as group:
            observers = [
                group.create_task(_batch_frames(socket, count, filename)) for socket in sockets
            ]
            response = await uploader.post(
                stack.reach("https://localhost/api/v1/predict/batch"),
                params={"save_to_history": "false"},
                headers=headers,
                files=[("files", (filename, image.getvalue(), "image/jpeg")) for _ in range(count)],
            )
            results = response.raise_for_status().json()["results"]
            assert [item["filename"] for item in results] == [filename] * count
    assert len({observer.result()[0] for observer in observers}) == 1
    if viewers > 1:
        samples = sorted(gap for observer in observers for gap in observer.result()[1])
        assert len(samples) == _LOAD_REQUESTS
        assert samples[int(len(samples) * 0.95)] < _P95_BUDGET_SECONDS


def test_grpc_parity(stack: _Stack) -> None:
    """Both listeners must see the same model and return the same class scores."""
    metadata = _metadata(stack)
    image = _sample_image()
    with stack.client() as client, _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)
        health = stub.GetHealth(rpc.GetHealthRequest(), metadata=metadata, timeout=_TIMEOUT)
        reference = client.get(stack.reach("https://localhost/health")).raise_for_status().json()
        for field in reference:
            assert getattr(health, field) == reference[field]
        expected = (
            client.post(
                stack.reach("https://localhost/api/v1/predict"),
                params={"save_to_history": "false"},
                headers=dict(metadata),
                files={"file": ("sample.jpg", image, "image/jpeg")},
            )
            .raise_for_status()
            .json()
        )
        actual = stub.Predict(rpc.PredictRequest(image=image), metadata=metadata, timeout=_TIMEOUT)
        assert actual.model_name == expected["model_name"]
        assert actual.class_name == expected["class_name"]
        assert actual.confidence == pytest.approx(expected["confidence"])
        assert dict(actual.probabilities) == pytest.approx(expected["probabilities"])


@pytest.mark.parametrize(
    ("identity", "authorization", "expected"),
    [
        pytest.param(False, "valid", grpc.StatusCode.UNAVAILABLE, id="missing-client-certificate"),
        pytest.param(True, "missing", grpc.StatusCode.UNAUTHENTICATED, id="missing-token"),
        pytest.param(True, "forged", grpc.StatusCode.UNAUTHENTICATED, id="invalid-token"),
    ],
)
def test_grpc_authentication(
    stack: _Stack, identity: bool, authorization: str, expected: grpc.StatusCode
) -> None:
    """Neither the bearer token nor a trusted TLS identity is sufficient by itself."""
    metadata = _metadata(stack) if authorization == "valid" else ()
    if authorization == "forged":
        metadata = (("authorization", "Bearer forged.token.value"),)
    with _channel(stack, identity=identity) as channel, pytest.raises(grpc.RpcError) as caught:
        ClassifierServiceStub(channel).GetHealth(
            rpc.GetHealthRequest(), metadata=metadata, timeout=_TIMEOUT
        )
    assert caught.value.code() == expected


@pytest.mark.parametrize("offset", [-1, 1], ids=["expired", "not-yet-valid"])
def test_grpc_client_validity(stack: _Stack, offset: int) -> None:
    """Isolate client certificate validity from trust, key identity and token lifetime."""
    metadata = _metadata(stack)
    issuer = x509.load_pem_x509_certificate((stack.work / "grpc/client-ca.crt").read_bytes())
    authority = serialization.load_pem_private_key((stack.work / "client.key").read_bytes(), None)
    assert isinstance(authority, rsa.RSAPrivateKey)
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(UTC)
    window = timedelta(hours=1)

    def credentials(center: datetime) -> grpc.ChannelCredentials:
        """Sign the same client public key for a distinct validity window."""
        leaf = (
            x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "trial")]))
            .issuer_name(issuer.subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(center - window)
            .not_valid_after(center + window)
            .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.CLIENT_AUTH]), False)
            .sign(authority, hashes.SHA256())
        )
        return grpc.ssl_channel_credentials(
            root_certificates=(stack.work / "keycloak/ca.crt").read_bytes(),
            private_key=key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ),
            certificate_chain=leaf.public_bytes(serialization.Encoding.PEM),
        )

    valid = credentials(now)
    invalid = credentials(now + timedelta(days=offset))
    active = valid

    def install(identity: grpc.ChannelCredentials) -> None:
        """Change the identity presented by the next connection."""
        nonlocal active
        active = identity

    def healthy() -> None:
        """Open a new channel so TLS must authenticate the current leaf."""
        with grpc.secure_channel(stack.addresses["grpc"], active) as channel:
            health = ClassifierServiceStub(channel).GetHealth(
                rpc.GetHealthRequest(), metadata=metadata, timeout=_TIMEOUT
            )
            assert health.status == "healthy"

    def rejected() -> None:
        """A bad client identity must fail at transport level before the RPC runs."""
        with pytest.raises(grpc.RpcError) as failure:
            healthy()
        assert failure.value.code() == grpc.StatusCode.UNAVAILABLE

    healthy()
    (
        ScenarioBuilder("client certificate outside validity window")
        .trigger(Trigger(lambda: install(invalid), lambda: install(valid)))
        .during(rejected)
        .after(healthy)
        .build()
        .run()
    )


def test_grpc_unknown_download(stack: _Stack) -> None:
    """A missing job must fail the stream without echoing the supplied identifier."""
    with _channel(stack) as channel, pytest.raises(grpc.RpcError) as caught:
        stream = ClassifierServiceStub(channel).WatchDownload(
            rpc.WatchDownloadRequest(job_id="private-id"),
            metadata=_metadata(stack),
            timeout=_TIMEOUT,
        )
        next(stream)
    assert caught.value.code() == grpc.StatusCode.NOT_FOUND
    assert "private-id" not in caught.value.details()


@pytest.mark.parametrize(
    ("image", "code"),
    [
        pytest.param(b"", grpc.StatusCode.INVALID_ARGUMENT, id="empty"),
        pytest.param(b"invalid", grpc.StatusCode.INVALID_ARGUMENT, id="corrupt"),
        pytest.param(
            bytes(10 * 1024 * 1024 + 1), grpc.StatusCode.RESOURCE_EXHAUSTED, id="too-large"
        ),
    ],
)
def test_grpc_image_errors(stack: _Stack, image: bytes, code: grpc.StatusCode) -> None:
    """Reject bad images and apply the same upload ceiling to binary calls."""
    with _channel(stack) as channel, pytest.raises(grpc.RpcError) as caught:
        ClassifierServiceStub(channel).Predict(
            rpc.PredictRequest(image=image), metadata=_metadata(stack), timeout=_TIMEOUT
        )
    assert caught.value.code() == code


@pytest.mark.parametrize(
    "extra", [pytest.param(0, id="at-limit"), pytest.param(1, id="one-byte-over")]
)
def test_configured_upload_limit(stack: _Stack, extra: int) -> None:
    """Send the same decodable JPEG at and just above the configured per-image ceiling."""
    metadata = _metadata(stack)
    image = _sample_image().ljust(_STACK_UPLOAD_BYTES + extra, b"\0")
    with stack.client() as client, _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)
        response = client.post(
            stack.reach("https://localhost/api/v1/predict"),
            params={"save_to_history": "false"},
            headers=dict(metadata),
            files={"file": ("sample.jpg", image, "image/jpeg")},
        )
        comparison = client.post(
            stack.reach("https://localhost/api/v1/predict/compare"),
            headers=dict(metadata),
            files={"file": ("sample.jpg", image, "image/jpeg")},
        )
        predict = rpc.PredictRequest(image=image)
        compare = rpc.ComparePredictionsRequest(image=image, image_name="sample.jpg")
        if extra:
            assert comparison.status_code == httpx.codes.REQUEST_ENTITY_TOO_LARGE
            assert response.status_code == httpx.codes.REQUEST_ENTITY_TOO_LARGE
            with pytest.raises(grpc.RpcError) as single:
                stub.Predict(predict, metadata=metadata, timeout=_TIMEOUT)
            with pytest.raises(grpc.RpcError) as multiple:
                stub.ComparePredictions(compare, metadata=metadata, timeout=_TIMEOUT)
            for failure in (single, multiple):
                assert failure.value.code() == grpc.StatusCode.RESOURCE_EXHAUSTED
                assert failure.value.details() == "Upload limit exceeded"
        else:
            expected = ParseDict(response.raise_for_status().json(), rpc.PredictResponse())
            assert stub.Predict(predict, metadata=metadata, timeout=_TIMEOUT) == expected
            scores = stub.ComparePredictions(compare, metadata=metadata, timeout=_TIMEOUT)
            assert scores == ParseDict(
                comparison.raise_for_status().json(), rpc.ComparePredictionsResponse()
            )
            assert scores.predictions[expected.model_name] == expected
        health = stub.GetHealth(rpc.GetHealthRequest(), metadata=metadata, timeout=_TIMEOUT)
        assert health.status == "healthy"


@pytest.mark.parametrize("operation", ["health", "models", "datasets", "jobs", "discover"])
def test_grpc_concurrent_reads(stack: _Stack, operation: str) -> None:
    """Authenticated calls on a shared channel must meet the stack's load budget."""
    metadata = _metadata(stack)
    with _channel(stack) as channel, ThreadPoolExecutor(_LOAD_CLIENTS) as pool:
        stub = _warm_stub(channel, metadata)

        def measure(_: int) -> float:
            """Require a successful RPC and measure its round trip."""
            start = time.monotonic()
            if operation == "health":
                response = stub.GetHealth(
                    rpc.GetHealthRequest(), metadata=metadata, timeout=_TIMEOUT
                )
                assert response.status
            elif operation == "discover":
                files = stub.DiscoverModels(
                    rpc.DiscoverModelsRequest(), metadata=metadata, timeout=_TIMEOUT
                )
                assert files.count == len(files.model_files) > 0
            elif operation == "models":
                models = stub.ListModels(
                    rpc.ListModelsRequest(), metadata=metadata, timeout=_TIMEOUT
                )
                assert models.current_model in {model.name for model in models.models}
            elif operation == "datasets":
                datasets = stub.ListDatasets(
                    rpc.ListDatasetsRequest(), metadata=metadata, timeout=_TIMEOUT
                )
                assert datasets.datasets_dir
            else:
                jobs = stub.ListTrainingJobs(
                    rpc.ListTrainingJobsRequest(), metadata=metadata, timeout=_TIMEOUT
                )
                assert jobs.total >= len(jobs.jobs)
            return time.monotonic() - start

        measured = tuple(pool.map(measure, range(_LOAD_REQUESTS)))
        seconds = sorted(measured)
    p95 = seconds[int(len(seconds) * 0.95)]
    assert p95 < _P95_BUDGET_SECONDS, (
        f"{operation} p95={p95:.3f}s, max={seconds[-1]:.3f}s, "
        f"over-budget request indices="
        f"{tuple(i for i, elapsed in enumerate(measured) if elapsed >= _P95_BUDGET_SECONDS)}"
    )


@pytest.mark.parametrize("operation", ["GetTrainingStatus", "GetDownloadStatus", "WatchTraining"])
def test_grpc_missing_jobs(stack: _Stack, operation: str) -> None:
    """Reject unknown jobs without leaking caller-controlled identifiers."""
    with _channel(stack) as channel, pytest.raises(grpc.RpcError) as caught:
        stub = ClassifierServiceStub(channel)
        metadata = _metadata(stack)
        job_id = "private-id"
        if operation == "GetTrainingStatus":
            stub.GetTrainingStatus(
                rpc.GetTrainingStatusRequest(job_id=job_id), metadata=metadata, timeout=_TIMEOUT
            )
        elif operation == "GetDownloadStatus":
            stub.GetDownloadStatus(
                rpc.GetDownloadStatusRequest(job_id=job_id), metadata=metadata, timeout=_TIMEOUT
            )
        else:
            next(
                stub.WatchTraining(
                    rpc.WatchTrainingRequest(job_id=job_id), metadata=metadata, timeout=_TIMEOUT
                )
            )
    assert caught.value.code() == grpc.StatusCode.NOT_FOUND
    assert job_id not in caught.value.details()


@pytest.fixture
def running_jobs() -> Generator[str]:
    """Seed both stores with the same ID to catch cross-store lookups."""
    from img_classifier_api.routers import datasets, training

    job_id = uuid.uuid4().hex
    created = datetime(2026, 1, 1, tzinfo=UTC)
    training.training_jobs.add(
        job_id,
        training.TrainingStatusResponse(
            job_id=job_id,
            status=training.JobStatus.QUEUED,
            progress=0,
            current_epoch=None,
            total_epochs=None,
            current_metrics=None,
            final_results=None,
            error=None,
            created_at=created,
            started_at=None,
            completed_at=None,
        ),
    )
    datasets.download_jobs.add(
        job_id,
        datasets.DownloadStatusResponse(
            job_id=job_id,
            status=datasets.DownloadJobStatus.RUNNING,
            message=None,
            dataset_name=None,
            dataset_path=None,
            error=None,
            created_at=created,
            completed_at=None,
        ),
    )
    try:
        yield job_id
    finally:
        training.training_jobs.remove(job_id)
        datasets.download_jobs.remove(job_id)


@pytest.fixture
def local_grpc_settings(stack: _Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    """Use a per-test listening port and the isolated stack's real signing keys."""
    issuer = f"https://localhost:8443/realms/{_REALM}"
    monkeypatch.delenv("IMG_CLASSIFIER_AUTH_DISABLED", raising=False)
    monkeypatch.setenv("IMG_CLASSIFIER_OIDC_ISSUER_URL", issuer)
    monkeypatch.setenv(
        "IMG_CLASSIFIER_OIDC_JWKS_URL", stack.reach(f"{issuer}/protocol/openid-connect/certs")
    )
    monkeypatch.setenv("IMG_CLASSIFIER_OIDC_CA_CERT", str(stack.work / "keycloak/ca.crt"))
    monkeypatch.setenv("IMG_CLASSIFIER_GRPC_ADDRESS", "127.0.0.1:0")
    monkeypatch.setenv("IMG_CLASSIFIER_GRPC_TLS_DIR", str(stack.work / "grpc"))


class _ExpiredTokenClock(datetime):
    """Advance only JWT claim validation past the test realm's five-minute lifetime."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        """Keep RPC deadlines and certificate validity on the real clock."""
        return super().now(tz) + timedelta(hours=1)


@pytest.mark.usefixtures("local_grpc_settings")
@pytest.mark.parametrize("terminal", ["completed", "failed", "cancelled"])
async def test_stream_token_expiry(stack: _Stack, running_jobs: str, terminal: str) -> None:
    """Authenticate each watch at admission and require valid credentials on reconnect."""
    from img_classifier_api.app import app, health_check, telemetry
    from img_classifier_api.grpc_trial import grpc_listener
    from img_classifier_api.routers import datasets, training

    job_id = running_jobs
    loop = asyncio.get_running_loop()
    token = _metadata(stack)
    train = rpc.WatchTrainingRequest(job_id=job_id)
    download = rpc.WatchDownloadRequest(job_id=job_id)

    async with (
        grpc_listener(app, health_check, telemetry) as port,
        grpc.aio.secure_channel(f"127.0.0.1:{port}", _credentials(stack)) as channel,
    ):
        stub = ClassifierServiceStub(channel)
        jobs = stub.WatchTraining(train, metadata=token, timeout=_TIMEOUT)
        files = stub.WatchDownload(download, metadata=token, timeout=_TIMEOUT)
        assert (await jobs.read()).snapshot.status == "queued"
        assert (await files.read()).status == "running"

        async def expired() -> None:
            """Reject new watches before any snapshot while the original calls finish."""
            for watch in (
                stub.WatchTraining(train, metadata=token, timeout=_TIMEOUT),
                stub.WatchDownload(download, metadata=token, timeout=_TIMEOUT),
            ):
                with pytest.raises(grpc.aio.AioRpcError) as refused:
                    await watch.read()
                assert refused.value.code() == grpc.StatusCode.UNAUTHENTICATED
                assert refused.value.details() == "Invalid credentials"
            completed = datetime.now(UTC)
            if terminal == "cancelled":
                await training.cancel_training_job(job_id)
            else:
                training.training_jobs.update(
                    job_id, status=training.JobStatus(terminal), completed_at=completed
                )
                training.publish_training_status(job_id)
            datasets.download_jobs.update(
                job_id, status=datasets.DownloadJobStatus.COMPLETED, completed_at=completed
            )
            datasets.publish_download_status(job_id)
            assert (await jobs.read()).snapshot.status == terminal
            assert (await files.read()).status == "completed"
            assert await jobs.read() is grpc.aio.EOF
            assert await files.read() is grpc.aio.EOF

        async def recovered() -> None:
            """Replay retained terminal snapshots and report removal after cancellation."""
            renewed = await asyncio.to_thread(_metadata, stack)
            if renewed == token:
                pytest.fail("Keycloak did not issue a distinct access token")
            resumed = stub.WatchTraining(train, metadata=renewed, timeout=_TIMEOUT)
            restored = stub.WatchDownload(download, metadata=renewed, timeout=_TIMEOUT)
            if terminal == "cancelled":
                with pytest.raises(grpc.aio.AioRpcError) as missing:
                    await resumed.read()
                assert missing.value.code() == grpc.StatusCode.NOT_FOUND
                assert missing.value.details() == "Training job not found"
            else:
                assert (await resumed.read()).snapshot.status == terminal
                assert await resumed.read() is grpc.aio.EOF
            assert (await restored.read()).status == "completed"
            assert await restored.read() is grpc.aio.EOF

        # The shared scenario runs synchronous steps. Keep the listener's event loop free.
        with pytest.MonkeyPatch.context() as clock:
            scenario = (
                ScenarioBuilder("bearer expires during active classifier watches")
                .trigger(
                    Trigger(
                        lambda: clock.setattr(api_jwt, "datetime", _ExpiredTokenClock), clock.undo
                    )
                )
                .during(lambda: asyncio.run_coroutine_threadsafe(expired(), loop).result(_TIMEOUT))
                .after(lambda: asyncio.run_coroutine_threadsafe(recovered(), loop).result(_TIMEOUT))
                .build()
            )
            await asyncio.to_thread(scenario.run)


@pytest.mark.usefixtures("local_grpc_settings")
async def test_job_snapshots_over_mtls(stack: _Stack, running_jobs: str) -> None:
    """Exercise live queues and authenticated concurrent reads against the stack's real issuer."""
    from img_classifier_api.app import app, health_check, telemetry
    from img_classifier_api.grpc_trial import grpc_listener
    from img_classifier_api.job_events import DEFAULT_QUEUE_LIMIT
    from img_classifier_api.routers import datasets, training

    job_id = running_jobs
    created = datetime(2026, 1, 1, tzinfo=UTC)
    metadata = _metadata(stack)
    async with (
        grpc_listener(app, health_check, telemetry) as port,
        grpc.aio.secure_channel(f"127.0.0.1:{port}", _credentials(stack)) as channel,
    ):
        stub = ClassifierServiceStub(channel)
        training_stream = stub.WatchTraining(
            rpc.WatchTrainingRequest(job_id=job_id), metadata=metadata, timeout=_TIMEOUT
        )
        download_stream = stub.WatchDownload(
            rpc.WatchDownloadRequest(job_id=job_id), metadata=metadata, timeout=_TIMEOUT
        )
        queued = (await training_stream.read()).snapshot
        running = await download_stream.read()
        assert queued.status == "queued"
        assert running.status == "running"

        stack.compose("pause", "keycloak")
        try:
            cached = await stub.GetTrainingStatus(
                rpc.GetTrainingStatusRequest(job_id=job_id), metadata=metadata, timeout=_TIMEOUT
            )
            assert cached.snapshot == queued
            page = await stub.ListTrainingJobs(
                rpc.ListTrainingJobsRequest(), metadata=metadata, timeout=_TIMEOUT
            )
            assert queued in page.jobs
        finally:
            stack.compose("unpause", "keycloak")
        metadata = _metadata(stack)

        async def read_jobs() -> list[float]:
            """Measure both status endpoints on a shared authenticated channel."""
            samples = []
            for _ in range(_LOAD_REQUESTS // _LOAD_CLIENTS):
                start = time.monotonic()
                status = await stub.GetTrainingStatus(
                    rpc.GetTrainingStatusRequest(job_id=job_id),
                    metadata=metadata,
                    timeout=_TIMEOUT,
                )
                assert status.snapshot == queued
                samples.append(time.monotonic() - start)
                start = time.monotonic()
                download = await stub.GetDownloadStatus(
                    rpc.GetDownloadStatusRequest(job_id=job_id),
                    metadata=metadata,
                    timeout=_TIMEOUT,
                )
                assert download.snapshot == running
                samples.append(time.monotonic() - start)
            return samples

        batches = await asyncio.gather(*(read_jobs() for _ in range(_LOAD_CLIENTS)))
        samples = sorted(value for batch in batches for value in batch)
        assert len(samples) == 2 * _LOAD_REQUESTS
        assert samples[int(len(samples) * 0.95)] < _P95_BUDGET_SECONDS
        for epoch in range(DEFAULT_QUEUE_LIMIT + 1):
            training.training_jobs.update(
                job_id, status=training.JobStatus.RUNNING, current_epoch=epoch
            )
            training.publish_training_status(job_id)
        training.training_jobs.update(
            job_id, status=training.JobStatus.CANCELLED, completed_at=created
        )
        training.publish_training_status(job_id)
        datasets.download_jobs.update(
            job_id, status=datasets.DownloadJobStatus.COMPLETED, completed_at=created
        )
        datasets.publish_download_status(job_id)
        updates = [(await training_stream.read()).snapshot for _ in range(DEFAULT_QUEUE_LIMIT)]
        assert await training_stream.read() is grpc.aio.EOF
        assert [update.current_epoch for update in updates[:-1]] == list(
            range(2, DEFAULT_QUEUE_LIMIT + 1)
        )
        assert updates[-1].status == "cancelled"
        assert (await download_stream.read()).status == "completed"
        assert await download_stream.read() is grpc.aio.EOF


@pytest.mark.parametrize("path", ["models", "datasets", "training/jobs"])
def test_grpc_list_parity(stack: _Stack, path: str) -> None:
    """Compare every HTTP list field, including optional metadata, with a real mTLS call."""
    metadata = _metadata(stack)
    with stack.client() as client, _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)
        url = stack.reach(f"https://localhost/api/v1/{path}")
        expected = (
            client.get(url, params={"limit": 1}, headers=dict(metadata)).raise_for_status().json()
        )
        if path == "models":
            actual = stub.ListModels(
                rpc.ListModelsRequest(limit=1), metadata=metadata, timeout=_TIMEOUT
            )
            assert actual == ParseDict(expected, rpc.ListModelsResponse())
        elif path == "datasets":
            actual = stub.ListDatasets(
                rpc.ListDatasetsRequest(limit=1), metadata=metadata, timeout=_TIMEOUT
            )
            assert actual == ParseDict(expected, rpc.ListDatasetsResponse())
        else:
            actual = stub.ListTrainingJobs(
                rpc.ListTrainingJobsRequest(limit=1), metadata=metadata, timeout=_TIMEOUT
            )
            assert actual == ParseDict(expected, rpc.ListTrainingJobsResponse())


@pytest.mark.parametrize(
    "alias",
    ["", " \t", "team/model", ".", "..", "discover"],
    ids=["empty", "whitespace", "slash", "dot", "parent", "reserved"],
)
def test_unusable_model_alias_rejected_by_both_transports(stack: _Stack, alias: str) -> None:
    """Neither listener may create a model the other cannot address."""
    metadata = _metadata(stack)
    endpoint = stack.reach("https://localhost/api/v1/models/load")
    with stack.client() as client, _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)
        before = stub.ListModels(rpc.ListModelsRequest(), metadata=metadata, timeout=_TIMEOUT)
        files = stub.DiscoverModels(
            rpc.DiscoverModelsRequest(), metadata=metadata, timeout=_TIMEOUT
        )
        path = files.model_files[0]
        response = client.post(
            endpoint, headers=dict(metadata), json={"model_path": path, "model_name": alias}
        )
        assert response.status_code == 400
        assert response.json()["detail"] == "Invalid model path or name"
        with pytest.raises(grpc.RpcError) as caught:
            stub.LoadModel(
                rpc.LoadModelRequest(model_path=path, model_name=alias),
                metadata=metadata,
                timeout=_TIMEOUT,
            )
        assert caught.value.code() == grpc.StatusCode.INVALID_ARGUMENT
        assert caught.value.details() == response.json()["detail"]
        assert (
            stub.ListModels(rpc.ListModelsRequest(), metadata=metadata, timeout=_TIMEOUT) == before
        )


def test_http_actions_preserve_rpc_alias(stack: _Stack) -> None:
    """An alias with a reserved suffix must not change the model sharing its prefix."""
    metadata = _metadata(stack)
    url = stack.reach("https://localhost/api/v1/models")
    with stack.client() as client, _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)

        def inventory() -> rpc.ListModelsResponse:
            """Read the shared registry through the RPC listener."""
            return stub.ListModels(rpc.ListModelsRequest(), metadata=metadata, timeout=_TIMEOUT)

        original = inventory()
        assert original.HasField("current_model")
        prefix = original.current_model
        alias = f"{prefix}#2?%23"
        segment = quote(alias, safe="")
        files = stub.DiscoverModels(
            rpc.DiscoverModelsRequest(), metadata=metadata, timeout=_TIMEOUT
        )
        stub.LoadModel(
            rpc.LoadModelRequest(model_path=files.model_files[0], model_name=alias),
            metadata=metadata,
            timeout=_TIMEOUT,
        )
        try:
            client.post(f"{url}/{segment}/activate", headers=dict(metadata)).raise_for_status()
            assert inventory().current_model == alias
            client.delete(f"{url}/{segment}", headers=dict(metadata)).raise_for_status()
            assert inventory() == original
        finally:
            if any(model.name == alias for model in inventory().models):
                stub.UnloadModel(
                    rpc.UnloadModelRequest(model_name=alias), metadata=metadata, timeout=_TIMEOUT
                )


def test_model_lifecycle_across_transports(stack: _Stack) -> None:
    """Discover a real model and check an isolated alias through both listeners."""
    metadata = _metadata(stack)
    alias = f"trial-{uuid.uuid4().hex}"
    url = stack.reach("https://localhost/api/v1/models")
    with stack.client() as client, _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)

        def inventory() -> rpc.ListModelsResponse:
            """Read the authoritative HTTP registry without exposing bearer credentials."""
            response = client.get(url, headers=dict(metadata)).raise_for_status()
            return ParseDict(response.json(), rpc.ListModelsResponse())

        original = inventory()
        assert original.HasField("current_model")
        files = stub.DiscoverModels(
            rpc.DiscoverModelsRequest(), metadata=metadata, timeout=_TIMEOUT
        )
        reference = client.get(f"{url}/discover", headers=dict(metadata)).raise_for_status()
        assert files == ParseDict(reference.json(), rpc.DiscoverModelsResponse())
        assert files.count > 0
        assert files.count == len(files.model_files) == len(set(files.model_files))
        loaded = stub.LoadModel(
            rpc.LoadModelRequest(model_path=files.model_files[0], model_name=alias),
            metadata=metadata,
            timeout=_TIMEOUT,
        )
        try:
            assert loaded.model_name == alias
            loaded_page = inventory()
            assert loaded_page.total == original.total + 1
            assert len(loaded_page.models) == loaded_page.total >= 2
            first_http = client.get(url, params={"limit": 1}, headers=dict(metadata))
            first = ParseDict(first_http.raise_for_status().json(), rpc.ListModelsResponse())
            first_rpc = stub.ListModels(
                rpc.ListModelsRequest(limit=1), metadata=metadata, timeout=_TIMEOUT
            )
            assert first_rpc == first
            assert first.HasField("next_cursor")
            assert list(first.models) == list(loaded_page.models[:1])
            last_http = client.get(
                url, params={"cursor": first_rpc.next_cursor}, headers=dict(metadata)
            )
            last = ParseDict(last_http.raise_for_status().json(), rpc.ListModelsResponse())
            last_rpc = stub.ListModels(
                rpc.ListModelsRequest(cursor=first.next_cursor), metadata=metadata, timeout=_TIMEOUT
            )
            assert last_rpc == last
            assert not last.HasField("next_cursor")
            assert list(last.models) == list(loaded_page.models[1:])
            stub.ActivateModel(
                rpc.ActivateModelRequest(model_name=alias), metadata=metadata, timeout=_TIMEOUT
            )
            assert inventory().current_model == alias
        finally:
            stub.UnloadModel(
                rpc.UnloadModelRequest(model_name=alias), metadata=metadata, timeout=_TIMEOUT
            )
        assert inventory() == original
        assert (
            stub.DiscoverModels(rpc.DiscoverModelsRequest(), metadata=metadata, timeout=_TIMEOUT)
            == files
        )


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        pytest.param("/tmp/private.keras", grpc.StatusCode.PERMISSION_DENIED, id="outside"),
        pytest.param(
            "/tmp/discover.keras", grpc.StatusCode.PERMISSION_DENIED, id="outside-reserved"
        ),
        pytest.param("/tmp/  .keras", grpc.StatusCode.PERMISSION_DENIED, id="outside-blank"),
        pytest.param(
            "/app/apps/api/img_classifier_api/static/private.keras",
            grpc.StatusCode.NOT_FOUND,
            id="missing",
        ),
    ],
)
def test_model_load_confines_paths(stack: _Stack, path: str, expected: grpc.StatusCode) -> None:
    """A real creator must still obey the configured model directories."""
    with _channel(stack) as channel, pytest.raises(grpc.RpcError) as caught:
        ClassifierServiceStub(channel).LoadModel(
            rpc.LoadModelRequest(model_path=path), metadata=_metadata(stack), timeout=_TIMEOUT
        )
    assert caught.value.code() == expected
    assert path not in caught.value.details()


def _sample_image() -> bytes:
    """Encode a synthetic image for both transports."""
    image = io.BytesIO()
    Image.new("RGB", (64, 64), "navy").save(image, "JPEG")
    return image.getvalue()


@pytest.mark.parametrize("selection", ["all-loaded", "partial-failure", "duplicate"])
def test_grpc_comparison_parity(stack: _Stack, selection: str) -> None:
    """Match the reference filename and each successful or failed model score."""
    metadata = _metadata(stack)
    image = _sample_image()
    with stack.client() as client, _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)
        current = stub.GetHealth(rpc.GetHealthRequest(), metadata=metadata, timeout=_TIMEOUT)
        explicit = selection != "all-loaded"
        names = [current.current_model, "unknown-model"] if explicit else []
        if selection == "duplicate":
            names.append(current.current_model)
        expected = (
            client.post(
                stack.reach("https://localhost/api/v1/predict/compare"),
                params={"model_names": names},
                headers=dict(metadata),
                files={"file": ("sample.jpg", image, "image/jpeg")},
            )
            .raise_for_status()
            .json()
        )
        actual = stub.ComparePredictions(
            rpc.ComparePredictionsRequest(image=image, image_name="sample.jpg", model_names=names),
            metadata=metadata,
            timeout=_TIMEOUT,
        )
        assert actual == ParseDict(expected, rpc.ComparePredictionsResponse())
        assert current.current_model in actual.predictions
        assert actual.predictions[current.current_model].class_name != "ERROR"
        if explicit:
            assert actual.predictions["unknown-model"].class_name == "ERROR"


@pytest.fixture
def comparison_models(stack: _Stack) -> Generator[tuple[str, str]]:
    """Load a separate model instance and restore the registry even if the workload fails."""
    metadata = _metadata(stack)
    alias = f"comparison-{uuid.uuid4().hex}"
    with _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)
        original = stub.ListModels(rpc.ListModelsRequest(), metadata=metadata, timeout=_TIMEOUT)
        assert original.HasField("current_model")
        files = stub.DiscoverModels(
            rpc.DiscoverModelsRequest(), metadata=metadata, timeout=_TIMEOUT
        )
        loaded = stub.LoadModel(
            rpc.LoadModelRequest(model_path=files.model_files[0], model_name=alias),
            metadata=metadata,
            timeout=_TIMEOUT,
        )
        try:
            assert loaded.model_name == alias
            yield original.current_model, alias
        finally:
            stub.UnloadModel(
                rpc.UnloadModelRequest(model_name=alias), metadata=metadata, timeout=_TIMEOUT
            )
            assert (
                stub.ListModels(rpc.ListModelsRequest(), metadata=metadata, timeout=_TIMEOUT)
                == original
            )


def test_grpc_comparison_load(stack: _Stack, comparison_models: tuple[str, str]) -> None:
    """Require successful multi-model inference under the trial's four-client workload."""
    metadata = _metadata(stack)
    request = rpc.ComparePredictionsRequest(image=_sample_image(), model_names=comparison_models)
    with _channel(stack) as channel, ThreadPoolExecutor(_COMPARISON_CLIENTS) as pool:
        stub = _warm_stub(channel, metadata)

        def measure(_: int) -> float:
            """Time one comparison and require a real prediction for every model."""
            start = time.monotonic()
            scores = stub.ComparePredictions(request, metadata=metadata, timeout=_TIMEOUT)
            assert len(scores.predictions) == _COMPARISON_MODELS
            assert set(scores.predictions) == set(comparison_models)
            for result in scores.predictions.values():
                assert result.class_name != "ERROR"
                assert result.probabilities
            return time.monotonic() - start

        seconds = sorted(pool.map(measure, range(_COMPARISON_REQUESTS)))
    assert seconds[int(len(seconds) * 0.95)] < _P95_BUDGET_SECONDS


@pytest.fixture
def synthetic_dataset(stack: _Stack) -> str:
    """Create two synthetic classes under a unique name in the disposable API volume."""
    name = f"trial-{uuid.uuid4().hex}"
    with _channel(stack) as channel:
        page = ClassifierServiceStub(channel).ListDatasets(
            rpc.ListDatasetsRequest(), metadata=_metadata(stack), timeout=_TIMEOUT
        )
    stack.compose(
        "exec",
        "-T",
        "api",
        "python",
        "-c",
        """
import sys
from pathlib import Path

root = Path(sys.argv[1])
for label in ("one", "two"):
    directory = root / label
    directory.mkdir(parents=True)
    (directory / "sample.jpg").write_bytes(bytes.fromhex(sys.argv[2]))
""",
        str(Path(page.datasets_dir) / name),
        _sample_image().hex(),
    )
    return name


def test_grpc_dataset_lifecycle(stack: _Stack, synthetic_dataset: str) -> None:
    """Inspect an HTTP-listed path and verify deletion across both listeners."""
    metadata = _metadata(stack)
    with stack.client() as client, _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)
        url = stack.reach("https://localhost/api/v1/datasets")
        headers = dict(metadata)
        page = client.get(url, headers=headers).raise_for_status().json()
        path = next(item["path"] for item in page["datasets"] if item["name"] == synthetic_dataset)
        expected = (
            client.post(
                stack.reach("https://localhost/api/v1/training/dataset-info"),
                headers=headers,
                json={"dataset_path": path},
            )
            .raise_for_status()
            .json()
        )
        request = rpc.GetDatasetInfoRequest(dataset_path=path)
        actual = stub.GetDatasetInfo(request, metadata=metadata, timeout=_TIMEOUT)
        assert actual == ParseDict(expected, rpc.GetDatasetInfoResponse())
        assert dict(actual.class_distribution) == {"one": 1, "two": 1}
        assert tuple(actual.sample_image_shape) == (64, 64, 3)
        with pytest.raises(grpc.RpcError) as denied:
            stub.DeleteDataset(
                rpc.DeleteDatasetRequest(dataset_name=synthetic_dataset + "/one"),
                metadata=metadata,
                timeout=_TIMEOUT,
            )
        assert denied.value.code() == grpc.StatusCode.INVALID_ARGUMENT
        assert denied.value.details() == "Invalid dataset"
        assert stub.GetDatasetInfo(request, metadata=metadata, timeout=_TIMEOUT) == actual
        deletion = rpc.DeleteDatasetRequest(dataset_name=synthetic_dataset)
        deleted = stub.DeleteDataset(deletion, metadata=metadata, timeout=_TIMEOUT)
        assert deleted.message == f"Dataset '{synthetic_dataset}' deleted successfully"
        after = client.get(url, headers=headers).raise_for_status().json()
        assert all(item["name"] != synthetic_dataset for item in after["datasets"])
        with pytest.raises(grpc.RpcError) as missing:
            stub.DeleteDataset(deletion, metadata=metadata, timeout=_TIMEOUT)
        assert missing.value.code() == grpc.StatusCode.NOT_FOUND
        assert synthetic_dataset not in missing.value.details()


def test_grpc_dataset_inspection_load(stack: _Stack, synthetic_dataset: str) -> None:
    """Exercise concurrent detection against a real dataset without mutating it."""
    metadata = _metadata(stack)
    request = rpc.GetDatasetInfoRequest(dataset_path=synthetic_dataset)
    with _channel(stack) as channel, ThreadPoolExecutor(_LOAD_CLIENTS) as pool:
        stub = _warm_stub(channel, metadata)

        def measure(_: int) -> float:
            """Require successful detection on every measured request."""
            start = time.monotonic()
            result = stub.GetDatasetInfo(request, metadata=metadata, timeout=_TIMEOUT)
            assert result.total_images == 2
            assert result.num_classes == 2
            return time.monotonic() - start

        seconds = sorted(pool.map(measure, range(_LOAD_REQUESTS)))
    assert seconds[int(len(seconds) * 0.95)] < _P95_BUDGET_SECONDS


@pytest.mark.parametrize("http_first", [False, True], ids=["grpc-to-http", "http-to-grpc"])
def test_grpc_download_replay(stack: _Stack, http_first: bool) -> None:
    """Replay the original receipt across transports and observe a real safe-download refusal."""
    key = uuid.uuid4().hex
    metadata = _metadata(stack)
    request = rpc.StartDownloadRequest(url=_REFUSED_URL, idempotency_key=key)
    url = stack.reach("https://localhost/api/v1/datasets/download/url")
    headers = {**dict(metadata), "Idempotency-Key": key}
    with stack.client() as client, _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)
        if http_first:
            response = client.post(url, headers=headers, json={"url": _REFUSED_URL})
        receipt = stub.StartDownload(request, metadata=metadata, timeout=_TIMEOUT)
        if not http_first:
            response = client.post(url, headers=headers, json={"url": _REFUSED_URL})
        expected = response.raise_for_status().json()
        assert receipt.job_id == expected["job_id"]
        assert receipt.status == expected["status"] == "queued"
        assert receipt.message == expected["message"]
        assert datetime.fromisoformat(receipt.created_at) == datetime.fromisoformat(
            expected["created_at"]
        )
        assert receipt.replayed is http_first
        assert response.headers.get("Idempotent-Replayed") == (None if http_first else "true")
        events = list(
            stub.WatchDownload(
                rpc.WatchDownloadRequest(job_id=receipt.job_id), metadata=metadata, timeout=_TIMEOUT
            )
        )
        assert events[-1].status == "failed"
        assert "not a public host" in events[-1].error
        with pytest.raises(grpc.RpcError) as reused:
            stub.StartDownload(
                rpc.StartDownloadRequest(url=_REFUSED_URL, name="different", idempotency_key=key),
                metadata=metadata,
                timeout=_TIMEOUT,
            )
        assert reused.value.code() == grpc.StatusCode.ALREADY_EXISTS


def test_grpc_concurrent_download_retries(stack: _Stack) -> None:
    """Concurrent retries with one key must produce exactly one original receipt."""
    request = rpc.StartDownloadRequest(url=_REFUSED_URL, idempotency_key=uuid.uuid4().hex)
    metadata = _metadata(stack)
    with _channel(stack) as channel, ThreadPoolExecutor(_LOAD_CLIENTS) as pool:
        stub = _warm_stub(channel, metadata)

        def submit(_: int) -> tuple[rpc.StartDownloadResponse, float]:
            """Measure a single bounded request on the shared channel."""
            start = time.monotonic()
            receipt = stub.StartDownload(request, metadata=metadata, timeout=_TIMEOUT)
            return receipt, time.monotonic() - start

        samples = tuple(pool.map(submit, range(_LOAD_REQUESTS)))
    assert len({receipt.job_id for receipt, _ in samples}) == 1
    assert sum(not receipt.replayed for receipt, _ in samples) == 1
    seconds = sorted(elapsed for _, elapsed in samples)
    assert seconds[int(len(seconds) * 0.95)] < _P95_BUDGET_SECONDS


@pytest.mark.usefixtures("local_grpc_settings")
async def test_cancel_training_stream(stack: _Stack, running_jobs: str) -> None:
    """An active subscriber receives cancellation before the shared job disappears."""
    from img_classifier_api.app import app, health_check, telemetry
    from img_classifier_api.grpc_trial import grpc_listener

    metadata = _metadata(stack)
    async with (
        grpc_listener(app, health_check, telemetry) as port,
        grpc.aio.secure_channel(f"127.0.0.1:{port}", _credentials(stack)) as channel,
    ):
        stub = ClassifierServiceStub(channel)
        stream = stub.WatchTraining(
            rpc.WatchTrainingRequest(job_id=running_jobs), metadata=metadata, timeout=_TIMEOUT
        )
        assert (await stream.read()).snapshot.status == "queued"
        request = rpc.CancelTrainingRequest(job_id=running_jobs)
        result = await stub.CancelTraining(request, metadata=metadata, timeout=_TIMEOUT)
        assert result.message == "Training job cancelled successfully"
        terminal = (await stream.read()).snapshot
        assert terminal.status == "cancelled"
        assert terminal.HasField("completed_at")
        assert await stream.read() is grpc.aio.EOF
        with pytest.raises(grpc.aio.AioRpcError) as missing:
            await stub.CancelTraining(request, metadata=metadata, timeout=_TIMEOUT)
        assert missing.value.code() == grpc.StatusCode.NOT_FOUND
        assert running_jobs not in missing.value.details()


@pytest.fixture
def training_request(stack: _Stack, synthetic_dataset: str) -> rpc.StartTrainingRequest:
    """Seed one private two-class dataset with explicit train and test splits."""
    metadata = _metadata(stack)
    with _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)
        page = stub.ListDatasets(rpc.ListDatasetsRequest(), metadata=metadata, timeout=_TIMEOUT)
        path = next(item.path for item in page.datasets if item.name == synthetic_dataset)
        stack.compose(
            "exec",
            "-T",
            "api",
            "python",
            "-c",
            """
import sys
from pathlib import Path

root = Path(sys.argv[1])
for split in ("train", "test"):
    for label in ("one", "two"):
        target = root / split / label
        target.mkdir(parents=True)
        data = (root / label / "sample.jpg").read_bytes()
        for index in range(8):
            (target / f"{index}.jpg").write_bytes(data)
""",
            path,
        )
        return rpc.StartTrainingRequest(
            dataset_path=path,
            project_name=synthetic_dataset,
            num_epochs=1,
            batch_size=4,
            architecture_complexity="simple",
            idempotency_key=uuid.uuid4().hex,
        )


def test_training_submission_over_mtls(
    stack: _Stack, training_request: rpc.StartTrainingRequest
) -> None:
    """Run one real epoch and replay the same job without starting another training run."""
    request = training_request
    metadata = _metadata(stack)
    with _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)
        receipt = stub.StartTraining(request, metadata=metadata, timeout=_TIMEOUT)
        assert receipt.status == "queued"
        assert not receipt.replayed
        retry = stub.StartTraining(request, metadata=metadata, timeout=_TIMEOUT)
        assert retry.replayed and retry.job_id == receipt.job_id
        events = list(
            stub.WatchTraining(
                rpc.WatchTrainingRequest(job_id=receipt.job_id), metadata=metadata, timeout=_TIMEOUT
            )
        )
        final = events[-1].snapshot
        assert final.status == "completed"
        assert final.total_epochs == 1
        assert final.final_results.model_path
        status = stub.GetTrainingStatus(
            rpc.GetTrainingStatusRequest(job_id=receipt.job_id), metadata=metadata, timeout=_TIMEOUT
        )
        assert status.snapshot == final


@dataclass(frozen=True)
class _TrainingReceipt:
    """Compare the accepted job and timestamp across both wire formats."""

    job_id: str
    created_at: datetime
    replayed: bool


def _http_training_receipt(
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
    request: rpc.StartTrainingRequest,
) -> _TrainingReceipt | None:
    """Use the same compact JSON field order as the RPC's byte-based reservation."""
    response = client.post(
        url,
        headers=headers,
        json={
            "dataset_path": request.dataset_path,
            "project_name": request.project_name,
            "num_epochs": request.num_epochs,
            "batch_size": request.batch_size,
            "architecture_complexity": request.architecture_complexity,
        },
    )
    if response.status_code == httpx.codes.CONFLICT:
        assert response.json()["code"] == "idempotency_request_in_progress"
        return None
    body = response.raise_for_status().json()
    assert body["status"] == "queued"
    replay = response.headers.get("Idempotent-Replayed")
    assert replay in (None, "true")
    return _TrainingReceipt(
        body["job_id"], datetime.fromisoformat(body["created_at"]), replay == "true"
    )


def test_training_concurrent_replays(
    stack: _Stack, training_request: rpc.StartTrainingRequest
) -> None:
    """Race both listeners for one key and require a single actual training run."""
    metadata = _metadata(stack)
    headers = {**dict(metadata), "Idempotency-Key": training_request.idempotency_key}
    url = stack.reach("https://localhost/api/v1/training/start")
    gate = Barrier(_LOAD_CLIENTS, timeout=_TIMEOUT)
    with stack.client() as client, _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)

        def jobs() -> rpc.ListTrainingJobsResponse:
            """Read the shared job count independently of the replay flags."""
            return stub.ListTrainingJobs(
                rpc.ListTrainingJobsRequest(), metadata=metadata, timeout=_TIMEOUT
            )

        def submit(index: int) -> _TrainingReceipt | None:
            """Only a competing request during reservation may report in-progress."""
            gate.wait()
            if index % 2:
                return _http_training_receipt(client, url, headers, training_request)
            try:
                result = stub.StartTraining(training_request, metadata=metadata, timeout=_TIMEOUT)
            except grpc.RpcError as error:
                assert error.code() == grpc.StatusCode.ABORTED
                return None
            assert result.status == "queued"
            return _TrainingReceipt(
                result.job_id, datetime.fromisoformat(result.created_at), result.replayed
            )

        before = jobs().total
        # A rejected request on either transport must leave the shared key available.
        invalid = rpc.StartTrainingRequest()
        invalid.CopyFrom(training_request)
        invalid.project_name = "private\x1fname"
        with pytest.raises(grpc.RpcError) as rejected:
            stub.StartTraining(invalid, metadata=metadata, timeout=_TIMEOUT)
        assert rejected.value.code() == grpc.StatusCode.INVALID_ARGUMENT
        assert rejected.value.details() == "Invalid training request"
        response = client.post(
            url,
            headers=headers,
            json={"dataset_path": training_request.dataset_path, "project_name": "drive:model"},
        )
        assert response.status_code == httpx.codes.UNPROCESSABLE_ENTITY
        assert response.headers["content-type"].startswith("application/problem+json")
        assert "Invalid project name" in response.text
        assert "drive:model" not in response.text
        assert jobs().total == before

        with ThreadPoolExecutor(_LOAD_CLIENTS) as pool:
            attempts = tuple(pool.map(submit, range(_LOAD_CLIENTS)))
        receipts = tuple(item for item in attempts if item is not None)
        assert sum(not item.replayed for item in receipts) == 1
        assert len({(item.job_id, item.created_at) for item in receipts}) == 1
        original = receipts[0]
        expected = _TrainingReceipt(original.job_id, original.created_at, True)
        assert _http_training_receipt(client, url, headers, training_request) == expected
        replay = stub.StartTraining(training_request, metadata=metadata, timeout=_TIMEOUT)
        assert (
            _TrainingReceipt(
                replay.job_id, datetime.fromisoformat(replay.created_at), replay.replayed
            )
            == expected
        )
        changed = rpc.StartTrainingRequest()
        changed.CopyFrom(training_request)
        changed.project_name = "different"
        with pytest.raises(grpc.RpcError) as reused:
            stub.StartTraining(changed, metadata=metadata, timeout=_TIMEOUT)
        assert reused.value.code() == grpc.StatusCode.ALREADY_EXISTS
        events = list(
            stub.WatchTraining(
                rpc.WatchTrainingRequest(job_id=original.job_id),
                metadata=metadata,
                timeout=_TIMEOUT,
            )
        )
        terminal = events[-1].snapshot
        assert terminal.job_id == original.job_id
        assert terminal.status == "completed"
        after = jobs()
        assert after.total == before + 1
        assert terminal in after.jobs


def test_training_issuer_recovery(
    stack: _Stack, training_request: rpc.StartTrainingRequest
) -> None:
    """Valid cached keys allow training during an outage without exposing a receipt to a forgery."""
    metadata = _metadata(stack)
    accepted: list[str] = []

    def pause() -> None:
        """Interrupt the private issuer after the classifier has loaded its signing keys."""
        stack.compose("pause", "keycloak")

    def restore() -> None:
        """Resume token issuance even when outage assertions fail."""
        stack.compose("unpause", "keycloak")

    with _channel(stack) as channel:
        stub = ClassifierServiceStub(channel)
        before = stub.ListTrainingJobs(
            rpc.ListTrainingJobsRequest(), metadata=metadata, timeout=_TIMEOUT
        )

        def during() -> None:
            """Queue one run and enforce authorization before any replay."""
            receipt = stub.StartTraining(training_request, metadata=metadata, timeout=_TIMEOUT)
            assert receipt.status == "queued"
            assert not receipt.replayed
            accepted.append(receipt.job_id)
            forged = (("authorization", "Bearer forged.token.value"),)
            with pytest.raises(grpc.RpcError) as refused:
                stub.StartTraining(training_request, metadata=forged, timeout=_TIMEOUT)
            assert refused.value.code() == grpc.StatusCode.UNAUTHENTICATED
            assert receipt.job_id not in refused.value.details()

        def after() -> None:
            """A fresh service token must retrieve the original job and its terminal snapshot."""
            renewed = _metadata(stack)
            retry = stub.StartTraining(training_request, metadata=renewed, timeout=_TIMEOUT)
            assert retry.replayed
            assert accepted == [retry.job_id]
            events = list(
                stub.WatchTraining(
                    rpc.WatchTrainingRequest(job_id=retry.job_id),
                    metadata=renewed,
                    timeout=_TIMEOUT,
                )
            )
            assert events[-1].snapshot.status == "completed"
            jobs = stub.ListTrainingJobs(
                rpc.ListTrainingJobsRequest(), metadata=renewed, timeout=_TIMEOUT
            )
            assert jobs.total == before.total + 1
            assert events[-1].snapshot in jobs.jobs

        (
            ScenarioBuilder("issuer unavailable during training submission")
            .trigger(Trigger(pause, restore))
            .during(during)
            .after(after)
            .build()
            .run()
        )
