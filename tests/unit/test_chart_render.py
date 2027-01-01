"""deploy/chart: what `helm template` renders, and the values its schema refuses."""

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml


pytestmark = pytest.mark.unit

_ROOT = Path(__file__).parents[2]
_CHART = _ROOT / "deploy" / "chart"
_HELM = os.environ.get("HELM") or str(_ROOT / ".tools" / "helm-v4.3.3" / "helm")
_RELEASE = "classifier"
_NAMESPACE = "classifier"
_HELM_SECONDS = 60
_PINNED_IMAGE = re.compile(r"^[a-z0-9./-]+:[\w.-]+@sha256:[0-9a-f]{64}$")
_HTTPS_PORT = 8443
_METRICS_PORT = 44443
_LOOPBACK = "127.0.0.1"
# nginx variables holding the query string or the referer; $request_method and $uri are safe.
_QUERY_VARIABLES = re.compile(r"\$(?:request|request_uri|args|arg_\w+|query_string|http_referer)\b")
_CONTAINER_UIDS = {"api": 10001, "oauth2-proxy": 65532, "nginx": 101}
_KEEP = {
    "helm.sh/resource-policy": "keep",
    "argocd.argoproj.io/sync-options": "Prune=false,Delete=false",
}

Manifest = dict[str, Any]


def _helm_template(*settings: str) -> subprocess.CompletedProcess[str]:
    """Render the chart with `--set-json` overrides; stderr is kept for the refusals."""
    command = [_HELM, "template", _RELEASE, str(_CHART), "--namespace", _NAMESPACE]
    for setting in settings:
        command += ["--set-json", setting]
    return subprocess.run(
        command, capture_output=True, text=True, check=False, timeout=_HELM_SECONDS
    )


def _render(*settings: str) -> list[Manifest]:
    """The rendered objects, which are YAML parsed once here; Helm must accept the values."""
    result = _helm_template(*settings)
    assert result.returncode == 0, result.stderr
    return [doc for doc in yaml.safe_load_all(result.stdout) if doc]


def _one(manifests: list[Manifest], kind: str) -> Manifest:
    """The single object of this kind."""
    found = [manifest for manifest in manifests if manifest["kind"] == kind]
    assert len(found) == 1, f"{len(found)} {kind} objects"
    return found[0]


def _pod(manifests: list[Manifest]) -> Manifest:
    """The Deployment's pod spec."""
    return _one(manifests, "Deployment")["spec"]["template"]["spec"]


def _containers(manifests: list[Manifest]) -> dict[str, Manifest]:
    """The pod's containers by name."""
    return {container["name"]: container for container in _pod(manifests)["containers"]}


def _env(container: Manifest) -> dict[str, str]:
    """A container's literal environment values (secret references are left out)."""
    return {item["name"]: item["value"] for item in container.get("env", []) if "value" in item}


@pytest.fixture(scope="module")
def default() -> list[Manifest]:
    """The chart rendered with its own values, as the NUC runs it."""
    return _render()


def test_lint_passes_strictly() -> None:
    """Helm's own checks pass with warnings treated as failures."""
    result = subprocess.run(
        [_HELM, "lint", "--strict", str(_CHART)],
        capture_output=True,
        text=True,
        check=False,
        timeout=_HELM_SECONDS,
    )

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("cert_manager", "kinds"),
    [
        (
            True,
            [
                "Certificate",
                "ConfigMap",
                "Deployment",
                "Ingress",
                "NetworkPolicy",
                "PersistentVolumeClaim",
                "PersistentVolumeClaim",
                "ServersTransport",
                "Service",
            ],
        ),
        (
            False,
            [
                "ConfigMap",
                "Deployment",
                "Ingress",
                "NetworkPolicy",
                "PersistentVolumeClaim",
                "PersistentVolumeClaim",
                "ServersTransport",
                "Service",
            ],
        ),
    ],
    ids=["cert-manager-issues-the-certificate", "certificate-supplied-by-hand"],
)
def test_renders_these_objects(cert_manager: bool, kinds: list[str]) -> None:
    """cert-manager on adds the Certificate; off, the chart expects the TLS Secret to exist."""
    manifests = _render(f"tls.certManager={json.dumps(cert_manager)}")

    assert sorted(manifest["kind"] for manifest in manifests) == kinds


def test_certificate_names_the_service_and_the_public_host(default: list[Manifest]) -> None:
    """Traefik checks the service name; the Ingress serves the hostname."""
    spec = _one(default, "Certificate")["spec"]

    assert spec["secretName"] == f"{_RELEASE}-tls"
    assert spec["issuerRef"] == {"kind": "ClusterIssuer", "name": "nuc-cluster-ca"}
    assert sorted(spec["dnsNames"]) == sorted(
        [
            _RELEASE,
            f"{_RELEASE}.{_NAMESPACE}",
            f"{_RELEASE}.{_NAMESPACE}.svc",
            f"{_RELEASE}.{_NAMESPACE}.svc.cluster.local",
            "classifier.trull.duckdns.org",
        ]
    )


@pytest.mark.parametrize("name", sorted(_CONTAINER_UIDS))
def test_images_are_pinned_by_tag_and_digest(default: list[Manifest], name: str) -> None:
    """A moving tag would change what runs without a reviewed commit."""
    assert _PINNED_IMAGE.match(_containers(default)[name]["image"])


@pytest.mark.parametrize(("name", "uid"), sorted(_CONTAINER_UIDS.items()))
def test_containers_are_hardened(default: list[Manifest], name: str, uid: int) -> None:
    """Non-root, read-only root, no capabilities, no escalation and a memory limit."""
    container = _containers(default)[name]
    security = container["securityContext"]

    assert security == {
        "allowPrivilegeEscalation": False,
        "readOnlyRootFilesystem": True,
        "runAsNonRoot": True,
        "runAsUser": uid,
        "runAsGroup": uid,
        "capabilities": {"drop": ["ALL"]},
        "seccompProfile": {"type": "RuntimeDefault"},
    }
    assert set(container["resources"]["limits"]) == {"memory"}
    assert set(container["resources"]["requests"]) == {"cpu", "memory"}


@pytest.mark.parametrize("name", sorted(_CONTAINER_UIDS))
def test_containers_have_health_checks(default: list[Manifest], name: str) -> None:
    """Every container is restarted when it stops answering and kept out of service until ready."""
    container = _containers(default)[name]

    assert "readinessProbe" in container
    assert "livenessProbe" in container


def test_pod_gets_no_service_account_token(default: list[Manifest]) -> None:
    """Nothing in the pod talks to the Kubernetes API."""
    pod = _pod(default)

    assert pod["automountServiceAccountToken"] is False
    assert pod["enableServiceLinks"] is False


def test_only_nginx_and_the_metrics_port_listen_off_loopback(default: list[Manifest]) -> None:
    """The API and oauth2-proxy's main listener bind to loopback; only HTTPS ports are declared."""
    containers = _containers(default)
    args = containers["api"]["args"]

    assert args[args.index("--host") + 1] == _LOOPBACK
    assert _env(containers["oauth2-proxy"])["OAUTH2_PROXY_HTTP_ADDRESS"].startswith(f"{_LOOPBACK}:")
    declared = {
        name: [port["containerPort"] for port in container.get("ports", [])]
        for name, container in containers.items()
    }
    assert declared == {"api": [], "oauth2-proxy": [_METRICS_PORT], "nginx": [_HTTPS_PORT]}


def test_nginx_reaches_the_others_over_loopback(default: list[Manifest]) -> None:
    """One pod: nginx's upstreams are the loopback ports the other containers bind."""
    env = _env(_containers(default)["nginx"])

    assert env["IMG_CLASSIFIER_API_UPSTREAM"] == f"{_LOOPBACK}:8000"
    assert env["IMG_CLASSIFIER_OAUTH2_PROXY_UPSTREAM"] == f"{_LOOPBACK}:4180"
    assert env["IMG_CLASSIFIER_HTTPS_PORT"] == str(_HTTPS_PORT)


def test_oauth2_proxy_signs_in_publicly_and_redeems_in_cluster(default: list[Manifest]) -> None:
    """Browsers go to Keycloak's public name; tokens and keys come from its in-cluster address."""
    env = _env(_containers(default)["oauth2-proxy"])
    public = "https://auth.trull.duckdns.org/realms/apps/protocol/openid-connect"
    internal = "https://platform-keycloak.platform.svc:8443/realms/apps/protocol/openid-connect"

    assert env["OAUTH2_PROXY_LOGIN_URL"] == f"{public}/auth"
    assert env["OAUTH2_PROXY_REDEEM_URL"] == f"{internal}/token"
    assert env["OAUTH2_PROXY_OIDC_JWKS_URL"] == f"{internal}/certs"
    assert (
        env["OAUTH2_PROXY_REDIRECT_URL"] == "https://classifier.trull.duckdns.org/oauth2/callback"
    )
    assert env["OAUTH2_PROXY_TRUSTED_PROXY_IPS"] == f"{_LOOPBACK}/32"


def test_oauth2_proxy_secrets_come_from_the_secret(default: list[Manifest]) -> None:
    """The client and cookie secrets are never literal values."""
    env = {item["name"]: item for item in _containers(default)["oauth2-proxy"]["env"]}

    for name, key in [
        ("OAUTH2_PROXY_CLIENT_SECRET", "client-secret"),
        ("OAUTH2_PROXY_COOKIE_SECRET", "cookie-secret"),
    ]:
        assert env[name] == {
            "name": name,
            "valueFrom": {"secretKeyRef": {"name": "classifier-oauth2-proxy", "key": key}},
        }


def test_api_checks_tokens_against_the_realm(default: list[Manifest]) -> None:
    """The issuer is the public one; keys come in-cluster, checked against the cluster CA."""
    env = _env(_containers(default)["api"])

    assert env["IMG_CLASSIFIER_OIDC_ISSUER_URL"] == "https://auth.trull.duckdns.org/realms/apps"
    assert env["IMG_CLASSIFIER_OIDC_JWKS_URL"].startswith(
        "https://platform-keycloak.platform.svc:8443/"
    )
    assert env["IMG_CLASSIFIER_OIDC_AUDIENCE"] == "cnn-image-classifier"
    assert env["IMG_CLASSIFIER_OIDC_CA_CERT"] == "/etc/classifier-tls/ca.crt"


def test_service_exposes_https_only(default: list[Manifest]) -> None:
    """One port, to nginx's HTTPS listener, which Traefik reaches over TLS."""
    service = _one(default, "Service")

    assert service["spec"]["ports"] == [
        {"name": "https", "port": _HTTPS_PORT, "targetPort": "https"}
    ]
    assert (
        service["metadata"]["annotations"]["traefik.ingress.kubernetes.io/service.serversscheme"]
        == "https"
    )


def test_traefik_checks_the_pods_certificate(default: list[Manifest]) -> None:
    """The ServersTransport trusts the cluster CA and expects the service's name."""
    spec = _one(default, "ServersTransport")["spec"]

    assert spec["serverName"] == f"{_RELEASE}.{_NAMESPACE}.svc"
    assert spec["rootCAs"] == [{"secret": f"{_RELEASE}-tls"}]
    assert "insecureSkipVerify" not in spec


def test_ingress_serves_the_hostname_over_tls(default: list[Manifest]) -> None:
    """The websecure entry point only, with the classifier's certificate."""
    ingress = _one(default, "Ingress")

    assert ingress["spec"]["tls"] == [
        {"hosts": ["classifier.trull.duckdns.org"], "secretName": f"{_RELEASE}-tls"}
    ]
    assert (
        ingress["metadata"]["annotations"]["traefik.ingress.kubernetes.io/router.entrypoints"]
        == "websecure"
    )


def test_network_policy_admits_only_the_ingress_controller(default: list[Manifest]) -> None:
    """Only kube-system (Traefik) reaches the pod, and only on HTTPS."""
    spec = _one(default, "NetworkPolicy")["spec"]

    assert spec["policyTypes"] == ["Ingress"]
    assert spec["ingress"] == [
        {
            "ports": [{"port": _HTTPS_PORT}],
            "from": [
                {
                    "namespaceSelector": {
                        "matchLabels": {"kubernetes.io/metadata.name": "kube-system"}
                    }
                }
            ],
        }
    ]


def test_volumes_survive_uninstall_and_prune(default: list[Manifest]) -> None:
    """Neither Helm nor Argo CD deletes the predictions or the trained models."""
    claims = [manifest for manifest in default if manifest["kind"] == "PersistentVolumeClaim"]

    assert sorted(claim["metadata"]["name"] for claim in claims) == [
        f"{_RELEASE}-data",
        f"{_RELEASE}-share",
    ]
    for claim in claims:
        assert claim["metadata"]["annotations"] == _KEEP


def test_config_checksum_matches_the_config_map(default: list[Manifest]) -> None:
    """A changed nginx config rolls the pod, because the checksum is of the ConfigMap itself."""
    annotation = _one(default, "Deployment")["spec"]["template"]["metadata"]["annotations"][
        "checksum/nginx"
    ]
    rendered = _helm_template().stdout
    config_map = rendered.split("# Source: cnn-image-classifier/templates/configmap.yaml\n", 1)[
        1
    ].split("\n---", 1)[0]

    assert annotation == hashlib.sha256(config_map.encode()).hexdigest()


def test_nginx_logs_no_query_strings(default: list[Manifest]) -> None:
    """Query strings can carry tokens; the log format leaves them and the referer out."""
    config = _one(default, "ConfigMap")["data"]["nginx.conf"]
    log_format = config.split("log_format", 1)[1].split(";", 1)[0]

    assert _QUERY_VARIABLES.findall(log_format) == []
    assert "$request_method $uri" in log_format


def test_api_runs_one_worker_and_recreates(default: list[Manifest]) -> None:
    """SQLite and a ReadWriteOnce volume: never two API processes at once."""
    deployment = _one(default, "Deployment")
    args = _containers(default)["api"]["args"]

    assert deployment["spec"]["replicas"] == 1
    assert deployment["spec"]["strategy"] == {"type": "Recreate"}
    assert args[args.index("--workers") + 1] == "1"


_REFUSED = [
    ("unpinned-image", 'images.api.tag="latest"'),
    ("tag-without-digest", 'images.nginx.tag="1.31.11-alpine"'),
    ("plain-http-issuer", 'oidc.issuerUrl="http://auth.trull.duckdns.org/realms/classifier"'),
    ("issuer-with-query", 'oidc.issuerUrl="https://auth.example.test/realms/x?y=1"'),
    ("hostname-with-scheme", 'hostname="https://classifier.example.test"'),
    ("hostname-with-underscore", 'hostname="my_app.example.test"'),
    ("unknown-key", "debug=true"),
    ("cpu-limit", 'resources.api.limits={"memory": "4Gi", "cpu": "2"}'),
    ("missing-memory-limit", "resources.nginx.limits.memory=null"),
    ("role-with-space", 'roles.user="classifier user"'),
    ("zero-body-size", 'maxBodySize="0"'),
    ("unknown-issuer-kind", 'tls.issuer.kind="SelfSigned"'),
    ("cert-manager-as-string", 'tls.certManager="yes"'),
    ("storage-without-unit", 'storage.dataSize="10"'),
    ("secret-name-uppercase", 'oidc.secretName="Classifier"'),
    ("role-manager-client-with-space", 'roleManager.clientId="role manager"'),
    ("role-manager-secret-uppercase", 'roleManager.secretName="Roles"'),
    ("role-manager-unknown-key", 'roleManager.secret="inline"'),
    ("admin-role-with-space", 'roles.admin="classifier admin"'),
    ("no-admin-role", "roles.admin=null"),
]


@pytest.mark.parametrize(
    "setting", [setting for _, setting in _REFUSED], ids=[name for name, _ in _REFUSED]
)
def test_schema_refuses(setting: str) -> None:
    """Bad values stop the render with a schema error, before anything reaches the cluster."""
    result = _helm_template(setting)

    assert result.returncode != 0
    assert "values don't meet the specifications of the schema" in result.stderr


def test_schema_accepts_a_namespaced_issuer() -> None:
    """An Issuer in the namespace is as good as the cluster's issuer."""
    manifests = _render('tls.issuer={"kind": "Issuer", "name": "local-ca"}')

    assert _one(manifests, "Certificate")["spec"]["issuerRef"] == {
        "kind": "Issuer",
        "name": "local-ca",
    }


@pytest.mark.parametrize("release", ["c", "a" * 53])
def test_long_and_short_release_names_render(release: str) -> None:
    """Object names stay within Kubernetes' limits whatever the release is called."""
    result = subprocess.run(
        [_HELM, "template", release, str(_CHART), "--namespace", _NAMESPACE],
        capture_output=True,
        text=True,
        check=False,
        timeout=_HELM_SECONDS,
    )

    assert result.returncode == 0, result.stderr
    for manifest in yaml.safe_load_all(result.stdout):
        if manifest:
            assert len(manifest["metadata"]["name"]) <= 63


def test_the_pod_restarts_when_a_secret_it_reads_at_start_changes(
    default: list[Manifest],
) -> None:
    """Reloader restarts it for a renewed certificate or rotated OIDC secrets."""
    deployment = _one(default, "Deployment")
    names = deployment["metadata"]["annotations"]["secret.reloader.stakater.com/reload"].split(",")
    assert names == [f"{_RELEASE}-tls", "classifier-oauth2-proxy", "classifier-role-manager"]
    pod_text = json.dumps(deployment["spec"]["template"])
    for name in names:
        assert f'"{name}"' in pod_text, name


def test_api_turns_off_onednn_whatever_the_image(default: list[Manifest]) -> None:
    """On the NUC's CPU oneDNN takes a slow path (~5 s a prediction, not ~50 ms); images before
    #206 don't turn it off themselves, so the chart does."""
    assert _env(_containers(default)["api"])["TF_ENABLE_ONEDNN_OPTS"] == "0"


def test_api_manages_roles_as_the_role_manager_in_cluster(default: list[Manifest]) -> None:
    """The admin page's client: its id, the admin role, Keycloak's in-cluster realm, the secret."""
    api = _containers(default)["api"]
    env = _env(api)
    assert env["IMG_CLASSIFIER_ADMIN_ROLE"] == "classifier-admin"
    assert env["IMG_CLASSIFIER_ROLE_MANAGER_CLIENT_ID"] == "cnn-image-classifier-roles"
    assert (
        env["IMG_CLASSIFIER_ROLE_MANAGER_REALM_URL"]
        == "https://platform-keycloak.platform.svc:8443/realms/apps"
    )
    [secret] = [item for item in api["env"] if item["name"] == "IMG_CLASSIFIER_ROLE_MANAGER_SECRET"]
    assert secret["valueFrom"] == {
        "secretKeyRef": {"name": "classifier-role-manager", "key": "secret"}
    }


def test_an_empty_role_manager_client_turns_the_admin_page_off() -> None:
    """No role-manager settings reach the API, and no Secret is waited on or watched."""
    manifests = _render('roleManager.clientId=""')
    api = _containers(manifests)["api"]
    names = {item["name"] for item in api["env"]}
    assert not {name for name in names if name.startswith("IMG_CLASSIFIER_ROLE_MANAGER_")}
    assert "IMG_CLASSIFIER_ADMIN_ROLE" in names
    deployment = _one(manifests, "Deployment")
    reload = deployment["metadata"]["annotations"]["secret.reloader.stakater.com/reload"]
    assert reload == f"{_RELEASE}-tls,classifier-oauth2-proxy"
    assert "classifier-role-manager" not in json.dumps(deployment)
