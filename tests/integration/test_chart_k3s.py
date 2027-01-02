"""deploy/chart installed on a real k3s (the NUC's version) in a throwaway container.

Covers what rendering can't: the pod starts under the restricted Pod Security Standard, Traefik
reaches nginx over verified TLS, anonymous browsers are sent to Keycloak's public sign-in, other
namespaces are kept out, the API fails closed and fast when Keycloak is down, data survives losing
the pod and an uninstall, and /health holds up under load.
"""

import base64
import http.client
import json
import os
import secrets
import socket
import ssl
import subprocess
import tempfile
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pytest
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import LogMessageWaitStrategy


# One k3s costs a few GB and minutes to start (the API image alone is large), so every test here
# shares one, on one xdist worker. Tests run in file order; the last one uninstalls.
pytestmark = [pytest.mark.integration, pytest.mark.k3s, pytest.mark.xdist_group("chart-k3s")]

_ROOT = Path(__file__).parents[2]
_CHART = _ROOT / "deploy" / "chart"
_HELM = os.environ.get("HELM") or str(_ROOT / ".tools" / "helm-v4.3.3" / "helm")
# The NUC's k3s (the homelab's roles/k3s/defaults/main.yml), pinned by digest.
_K3S_IMAGE = (
    "rancher/k3s:v1.37.4-k3s1"
    "@sha256:df13d70f3ae9f8b4fc60516ef6c78d6f7da7367e41016611ed9a7f2e9b804f9a"
)
# nginx's pinned image doubles as the client pod: its busybox has nc.
_CLIENT_IMAGE = (
    "nginx:1.31.11-alpine@sha256:25a0ee122bb000ec1286aa01f6dd34c8e01fb1a2c730e723398c513093cdc2c8"
)
_CLIENT_UID = 101
_K3S_API_PORT = 6443
_K3S_MEMORY = "6g"
_K3S_READY_SECONDS = 240
_TRAEFIK_HTTPS_PORT = 443
_TRAEFIK_JOB = "job/helm-install-traefik"
_TRAEFIK_CRD = "crd/serverstransports.traefik.io"
_NAMESPACE = "classifier"
_OUTSIDER = "outsider"
_RELEASE = "classifier"
_DEPLOYMENT = f"deployment/{_RELEASE}"
_HOST = "classifier.example.test"
_ISSUER = "https://auth.example.test/realms/classifier"
_INSTALL_TIMEOUT = "15m"
_WAIT_TIMEOUT = "600s"
_COMMAND_SECONDS = 1200
_HTTP_TIMEOUT_SECONDS = 30
_CONNECT_PROBE_SECONDS = 5
# The API's key fetch gives up after 5 s (auth._JWKS_TIMEOUT_SECONDS); allow for DNS and proxies.
_FAIL_CLOSED_BUDGET_SECONDS = 15.0
_LOAD_REQUESTS = 200
_LOAD_WORKERS = 20
_LOAD_P95_BUDGET_SECONDS = 1.0
_MARKER = "/app/apps/api/data/chaos-marker"
_OK = 200
_FOUND = 302
_UNAUTHORIZED = 401
_UNAVAILABLE = 503
# Traefik loads a new Ingress and backends with no event to wait for: ask this often, this long.
_ROUTE_POLL_SECONDS = 1.0
_ROUTE_DEADLINE_SECONDS = 120.0


def _container_id(container: DockerContainer) -> str:
    """The running container's Docker id."""
    container_id = container.get_wrapped_container().id
    if container_id is None:
        raise RuntimeError("the k3s container has no id")
    return container_id


class _SniConnection(http.client.HTTPSConnection):
    """HTTPS to the k3s container's mapped port, presenting and checking the public name."""

    def __init__(self, host: str, port: int, *, cafile: Path) -> None:
        """Connect to host:port; the certificate must be the test CA's and name _HOST."""
        super().__init__(host, port, timeout=_HTTP_TIMEOUT_SECONDS)
        self._verifying = ssl.create_default_context(cafile=str(cafile))

    def connect(self) -> None:
        """Open the socket and start TLS with _HOST as the server name."""
        raw = socket.create_connection((self.host, self.port), self.timeout)
        self.sock = self._verifying.wrap_socket(raw, server_hostname=_HOST)


@dataclass(frozen=True)
class _Reply:
    """An HTTP response: status and Location header (empty when absent)."""

    status: int
    location: str


@dataclass(frozen=True)
class _Cluster:
    """A running k3s with the chart installed: how to run kubectl and Helm against it."""

    container: DockerContainer
    kubeconfig: Path
    work: Path

    def kubectl(
        self, *args: str, stdin: str | None = None, check: bool = True
    ) -> subprocess.CompletedProcess[str]:
        """Run kubectl inside the k3s container."""
        container_id = _container_id(self.container)
        command = ["docker", "exec", "-i", container_id, "kubectl", *args]
        result = subprocess.run(
            command,
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            timeout=_COMMAND_SECONDS,
        )
        if check:
            assert result.returncode == 0, result.stderr
        return result

    def helm(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Run Helm on the host against the cluster; fails the test on error."""
        command = [_HELM, "--kubeconfig", str(self.kubeconfig), *args]
        result = subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=_COMMAND_SECONDS
        )
        assert result.returncode == 0, result.stderr
        return result

    def request(self, path: str, headers: dict[str, str] | None = None) -> _Reply:
        """GET path through Traefik as _HOST, checking nginx's certificate against the test CA."""
        port = int(self.container.get_exposed_port(_TRAEFIK_HTTPS_PORT))
        host = self.container.get_container_host_ip()
        connection = _SniConnection(host, port, cafile=self.work / "ca.crt")
        try:
            connection.request("GET", path, headers={"Host": _HOST, **(headers or {})})
            response = connection.getresponse()
            response.read()
            return _Reply(response.status, response.getheader("Location") or "")
        finally:
            connection.close()

    def api(self, *command: str) -> str:
        """Run a command in the API container; returns its output."""
        return self.kubectl(
            "exec", "-n", _NAMESPACE, _DEPLOYMENT, "-c", "api", "--", *command
        ).stdout


def _openssl(*args: str) -> None:
    """Run openssl with fixed arguments; fail the test on error."""
    subprocess.run(["openssl", *args], check=True, capture_output=True, timeout=60)


def _make_certificates(work: Path) -> None:
    """A throwaway cluster CA and the serving certificate cert-manager would issue."""
    _openssl(
        "req",
        "-x509",
        "-nodes",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:P-256",
        "-days",
        "1",
        "-subj",
        "/CN=test-cluster-ca",
        # The extensions cert-manager's CA carries; strict verifiers (Python's) require them.
        "-addext",
        "basicConstraints=critical,CA:TRUE",
        "-addext",
        "keyUsage=critical,keyCertSign,cRLSign",
        "-addext",
        "subjectKeyIdentifier=hash",
        "-keyout",
        str(work / "ca.key"),
        "-out",
        str(work / "ca.crt"),
    )
    service = f"{_RELEASE}.{_NAMESPACE}.svc"
    names = ",".join(
        f"DNS:{name}" for name in (_RELEASE, f"{_RELEASE}.{_NAMESPACE}", service, _HOST)
    )
    _openssl(
        "req",
        "-new",
        "-nodes",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:P-256",
        "-subj",
        f"/CN={service}",
        "-keyout",
        str(work / "tls.key"),
        "-out",
        str(work / "tls.csr"),
    )
    extensions = work / "tls.ext"
    extensions.write_text(
        f"subjectAltName={names}\n"
        "basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature\n"
        "extendedKeyUsage=serverAuth\n"
        "subjectKeyIdentifier=hash\n"
        "authorityKeyIdentifier=keyid,issuer\n",
        encoding="utf-8",
    )
    _openssl(
        "x509",
        "-req",
        "-in",
        str(work / "tls.csr"),
        "-CA",
        str(work / "ca.crt"),
        "-CAkey",
        str(work / "ca.key"),
        "-CAcreateserial",
        "-days",
        "1",
        "-extfile",
        str(extensions),
        "-out",
        str(work / "tls.crt"),
    )


def _copy_into(cluster: _Cluster, source: Path) -> str:
    """Copy a file into the k3s container; returns its path there."""
    target = f"/tmp/{source.name}"
    container_id = _container_id(cluster.container)
    subprocess.run(
        ["docker", "cp", str(source), f"{container_id}:{target}"], check=True, timeout=60
    )
    return target


def _create_secret(cluster: _Cluster, name: str, *args: str) -> None:
    """Create a generic Secret in the release's namespace from kubectl --from-* arguments."""
    manifest = cluster.kubectl(
        "create",
        "secret",
        "generic",
        name,
        "-n",
        _NAMESPACE,
        *args,
        "--dry-run=client",
        "-o",
        "yaml",
    ).stdout
    cluster.kubectl("apply", "-f", "-", stdin=manifest)


def _values() -> list[str]:
    """Helm arguments: the test certificate and names, and an API small enough for the test node."""
    return [
        "--namespace",
        _NAMESPACE,
        "--set-json",
        "tls.certManager=false",
        "--set-json",
        f'hostname="{_HOST}"',
        "--set-json",
        f'oidc.issuerUrl="{_ISSUER}"',
        "--set-json",
        'resources.api.requests={"cpu": "100m", "memory": "512Mi"}',
        "--wait",
        "--timeout",
        _INSTALL_TIMEOUT,
    ]


def _pod_uid(cluster: _Cluster) -> str:
    """The UID of the release's running pod."""
    return cluster.kubectl(
        "get",
        "pods",
        "-n",
        _NAMESPACE,
        "-l",
        f"app.kubernetes.io/instance={_RELEASE}",
        "-o",
        "jsonpath={.items[0].metadata.uid}",
    ).stdout


def _volumes(cluster: _Cluster) -> str:
    """The PersistentVolumes the release's claims are bound to."""
    return cluster.kubectl(
        "get", "pvc", "-n", _NAMESPACE, "-o", "jsonpath={.items[*].spec.volumeName}"
    ).stdout


@pytest.fixture(scope="module")
def cluster() -> Iterator[_Cluster]:
    """A k3s with Traefik (as on the NUC), the test secrets and the chart installed and ready."""
    container = (
        DockerContainer(_K3S_IMAGE)
        .with_command("server")
        .with_exposed_ports(_K3S_API_PORT, _TRAEFIK_HTTPS_PORT)
        .with_kwargs(privileged=True, mem_limit=_K3S_MEMORY)
        .with_tmpfs_mount("/run")
        .with_tmpfs_mount("/var/run")
        .waiting_for(
            LogMessageWaitStrategy("Node controller sync successful").with_startup_timeout(
                _K3S_READY_SECONDS
            )
        )
    )
    with container, tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        container_id = _container_id(container)
        config = subprocess.run(
            ["docker", "exec", container_id, "cat", "/etc/rancher/k3s/k3s.yaml"],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout
        host, port = container.get_container_host_ip(), container.get_exposed_port(_K3S_API_PORT)
        kubeconfig = work / "kubeconfig"
        kubeconfig.write_text(
            config.replace(f"https://127.0.0.1:{_K3S_API_PORT}", f"https://{host}:{port}"),
            encoding="utf-8",
        )
        kubeconfig.chmod(0o600)
        result = _Cluster(container, kubeconfig, work)
        # k3s installs Traefik through a Helm job after the node is ready; its CRDs come with it.
        wait = f"--timeout={_WAIT_TIMEOUT}"
        result.kubectl("wait", "--for=create", _TRAEFIK_JOB, "-n", "kube-system", wait)
        result.kubectl(
            "wait", "--for=jsonpath={.status.succeeded}=1", _TRAEFIK_JOB, "-n", "kube-system", wait
        )
        result.kubectl("wait", "--for=condition=Established", _TRAEFIK_CRD, wait)
        _make_certificates(work)
        for namespace in (_NAMESPACE, _OUTSIDER):
            result.kubectl("create", "namespace", namespace)
        # The pod must meet the restricted standard, as every app namespace on the NUC should.
        result.kubectl(
            "label", "namespace", _NAMESPACE, "pod-security.kubernetes.io/enforce=restricted"
        )
        _create_secret(
            result,
            f"{_RELEASE}-tls",
            *(
                f"--from-file={key}={_copy_into(result, work / key)}"
                for key in ("tls.crt", "tls.key", "ca.crt")
            ),
        )
        _create_secret(
            result,
            "classifier-oauth2-proxy",
            f"--from-literal=client-secret={secrets.token_urlsafe(32)}",
            f"--from-literal=cookie-secret={secrets.token_urlsafe(24)}",
        )
        # The admin page's client secret: the API reads it at start, as on the NUC.
        _create_secret(
            result,
            "classifier-role-manager",
            f"--from-literal=secret={secrets.token_urlsafe(32)}",
        )
        result.helm("install", _RELEASE, str(_CHART), *_values())
        _await_routed(result)
        yield result


def _await_available(cluster: _Cluster) -> None:
    """Block until the Deployment's pod has started and passed its readiness checks."""
    cluster.kubectl(
        "rollout", "status", _DEPLOYMENT, "-n", _NAMESPACE, f"--timeout={_WAIT_TIMEOUT}"
    )


def _await_routed(cluster: _Cluster) -> None:
    """Block until Traefik routes to the pod; Helm's --wait covers the pod, not Traefik.

    Traefik answers 503 until it has loaded the Ingress, its ServersTransport and the Service's
    endpoints, and announces none of that, so keep asking, up to an explicit deadline.
    """
    deadline = time.monotonic() + _ROUTE_DEADLINE_SECONDS
    while time.monotonic() < deadline:
        if cluster.request("/health").status != _UNAVAILABLE:
            return
        time.sleep(_ROUTE_POLL_SECONDS)
    raise AssertionError("Traefik never routed to the pod")


def test_the_pod_runs_every_container_ready(cluster: _Cluster) -> None:
    """The API, oauth2-proxy and nginx start and pass their probes under the restricted standard."""
    ready = cluster.kubectl(
        "get",
        "pods",
        "-n",
        _NAMESPACE,
        "-l",
        f"app.kubernetes.io/instance={_RELEASE}",
        "-o",
        "jsonpath={range .items[0].status.containerStatuses[*]}{.name}={.ready} {end}",
    ).stdout

    assert sorted(ready.split()) == ["api=true", "nginx=true", "oauth2-proxy=true"]


def test_health_answers_through_traefik_over_verified_tls(cluster: _Cluster) -> None:
    """Traefik checks nginx's certificate (ServersTransport); the client checks Traefik's."""
    assert cluster.request("/health").status == _OK


def test_anonymous_browsers_go_to_keycloaks_public_sign_in(cluster: _Cluster) -> None:
    """nginx starts oauth2-proxy's login internally; the browser goes to Keycloak's sign-in."""
    login = cluster.request("/")

    assert login.status == _FOUND
    assert login.location.startswith(f"{_ISSUER}/protocol/openid-connect/auth?")
    assert f"redirect_uri=https%3A%2F%2F{_HOST}%2Foauth2%2Fcallback" in login.location


def test_a_request_without_a_token_is_refused_by_the_api(cluster: _Cluster) -> None:
    """A bearer header that isn't a token reaches the API, which refuses it."""
    reply = cluster.request("/api/v1/models", {"Authorization": "Bearer junk"})

    assert reply.status == _UNAUTHORIZED


def _token_needing_keys() -> str:
    """A well-formed but unsigned token: checking it needs the realm's signing keys."""

    def part(value: dict[str, str]) -> str:
        """One base64url segment."""
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'RS256', 'kid': 'test', 'typ': 'JWT'})}.{part({'iss': _ISSUER})}.c2ln"


def test_the_api_fails_closed_and_fast_while_keycloak_is_down(cluster: _Cluster) -> None:
    """No Keycloak here: the key fetch fails and the API answers 503 within its timeout."""
    started = time.monotonic()
    reply = cluster.request("/api/v1/models", {"Authorization": f"Bearer {_token_needing_keys()}"})
    elapsed = time.monotonic() - started

    assert reply.status == _UNAVAILABLE
    assert elapsed < _FAIL_CLOSED_BUDGET_SECONDS


def test_another_namespace_cannot_reach_the_pod(cluster: _Cluster) -> None:
    """The NetworkPolicy admits the ingress controller alone: a pod elsewhere can't connect."""
    pod = json.dumps(
        {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": "probe"},
            "spec": {
                "automountServiceAccountToken": False,
                "restartPolicy": "Never",
                "containers": [
                    {
                        "name": "probe",
                        "image": _CLIENT_IMAGE,
                        "command": [
                            "nc",
                            "-z",
                            "-w",
                            str(_CONNECT_PROBE_SECONDS),
                            f"{_RELEASE}.{_NAMESPACE}.svc",
                            "8443",
                        ],
                        "securityContext": {
                            "runAsNonRoot": True,
                            "runAsUser": _CLIENT_UID,
                            "allowPrivilegeEscalation": False,
                            "capabilities": {"drop": ["ALL"]},
                        },
                    }
                ],
            },
        }
    )
    cluster.kubectl("apply", "-n", _OUTSIDER, "-f", "-", stdin=pod)
    cluster.kubectl(
        "wait",
        "--for=jsonpath={.status.phase}=Failed",
        "pod/probe",
        "-n",
        _OUTSIDER,
        f"--timeout={_WAIT_TIMEOUT}",
    )


def test_health_holds_up_under_concurrent_load(cluster: _Cluster) -> None:
    """Sustained concurrent requests all succeed, with p95 latency inside the budget."""

    def timed(_: int) -> tuple[int, float]:
        """One request and how long it took."""
        started = time.monotonic()
        status = cluster.request("/health").status
        return status, time.monotonic() - started

    with ThreadPoolExecutor(max_workers=_LOAD_WORKERS) as pool:
        results = list(pool.map(timed, range(_LOAD_REQUESTS)))

    assert [status for status, _ in results] == [_OK] * _LOAD_REQUESTS
    latencies = sorted(seconds for _, seconds in results)
    assert latencies[int(len(latencies) * 0.95) - 1] < _LOAD_P95_BUDGET_SECONDS


def test_an_unchanged_upgrade_keeps_the_pod(cluster: _Cluster) -> None:
    """Re-applying the same values (Argo CD's self-heal) doesn't restart anything."""
    before = _pod_uid(cluster)

    cluster.helm("upgrade", _RELEASE, str(_CHART), *_values())

    assert _pod_uid(cluster) == before


def test_data_survives_losing_the_pod(cluster: _Cluster) -> None:
    """A deleted pod comes back on the same volumes, with what the API wrote still there."""
    marker = secrets.token_hex(8)
    # The image has Python but no shell.
    cluster.api("python", "-c", f"open('{_MARKER}', 'w').write('{marker}')")
    volumes = _volumes(cluster)
    before = _pod_uid(cluster)

    cluster.kubectl(
        "delete", "pod", "-n", _NAMESPACE, "-l", f"app.kubernetes.io/instance={_RELEASE}", "--wait"
    )
    _await_available(cluster)
    _await_routed(cluster)

    assert _pod_uid(cluster) != before
    assert _volumes(cluster) == volumes
    assert cluster.api("python", "-c", f"print(open('{_MARKER}').read(), end='')") == marker
    assert cluster.request("/health").status == _OK


def test_uninstall_keeps_the_volumes(cluster: _Cluster) -> None:
    """Removing the release leaves the predictions and models behind (resource-policy: keep)."""
    volumes = _volumes(cluster)

    cluster.helm("uninstall", _RELEASE, "--namespace", _NAMESPACE, "--wait")

    assert _volumes(cluster) == volumes
    remaining = cluster.kubectl("get", "deployments", "-n", _NAMESPACE, "-o", "name").stdout
    assert remaining == ""
