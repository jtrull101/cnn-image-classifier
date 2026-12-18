"""docker-compose.yml must put the API behind Keycloak sign-in and never expose it directly."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml


pytestmark = pytest.mark.unit

_COMPOSE = Path(__file__).parents[2] / "docker-compose.yml"
_PINNED_IMAGE = re.compile(r"^[\w./-]+:[\w.-]+@sha256:[0-9a-f]{64}$")
_REQUIRED_VALUE = re.compile(r"^\$\{(\w+):\?.+\}$")


def _services() -> dict[str, dict[str, Any]]:
    """Parse the compose file, which is YAML read once at the boundary."""
    return yaml.safe_load(_COMPOSE.read_text(encoding="utf-8"))["services"]


def test_edge_services_exist() -> None:
    """The stack holds the API, nginx and oauth2-proxy."""
    assert sorted(_services()) == ["api", "nginx", "oauth2-proxy"]


@pytest.mark.parametrize("service", ["nginx", "oauth2-proxy"])
def test_third_party_images_are_pinned_by_tag_and_digest(service: str) -> None:
    """A moving tag would change the sign-in layer without a reviewed commit."""
    assert _PINNED_IMAGE.match(_services()[service]["image"])


@pytest.mark.parametrize("service", ["api", "oauth2-proxy", "nginx", "keycloak"])
def test_host_network_without_port_publication(service: str) -> None:
    """All listeners use the host namespace, including the optional issuer."""
    local = yaml.safe_load(_COMPOSE.with_name("docker-compose.keycloak.yml").read_text())
    config = (_services() | {"keycloak": local["services"]["keycloak"]})[service]
    assert config.get("network_mode") == "host"
    assert not {"ports", "expose", "networks"} & config.keys()
    if service == "keycloak":
        assert config["environment"]["KC_HTTP_HOST"] == "127.0.0.1"
        assert "https://keycloak:" not in str(local)


def test_only_nginx_accepts_external_connections() -> None:
    """Check actual listener arguments and matching nginx upstreams."""
    services = _services()
    api = services["api"]["command"]
    assert api[api.index("--host") + 1] == "127.0.0.1"
    assert api[api.index("--port") + 1] == "5042"
    assert "127.0.0.1:5042/health" in str(services["api"]["healthcheck"])
    proxy = services["oauth2-proxy"]["environment"]
    assert proxy["OAUTH2_PROXY_HTTP_ADDRESS"] == "127.0.0.1:4180"
    nginx = services["nginx"]["environment"]
    assert nginx["IMG_CLASSIFIER_API_UPSTREAM"] == "127.0.0.1:5042"
    assert nginx["IMG_CLASSIFIER_AUTH_UPSTREAM"] == "127.0.0.1:4180"
    template = (_COMPOSE.parent / "nginx/templates/default.conf.template").read_text()
    assert "listen 443 ssl;" in template
    assert "server ${IMG_CLASSIFIER_API_UPSTREAM};" in template
    assert "server ${IMG_CLASSIFIER_AUTH_UPSTREAM};" in template


@pytest.mark.parametrize(
    ("service", "variable"),
    [
        ("api", "IMG_CLASSIFIER_OIDC_ISSUER_URL"),
        ("oauth2-proxy", "OAUTH2_PROXY_CLIENT_SECRET"),
        ("oauth2-proxy", "OAUTH2_PROXY_COOKIE_SECRET"),
        ("oauth2-proxy", "OAUTH2_PROXY_CLIENT_ID"),
        ("oauth2-proxy", "OAUTH2_PROXY_OIDC_ISSUER_URL"),
    ],
)
def test_secrets_and_identity_settings_must_be_provided(service: str, variable: str) -> None:
    """Compose fails to start without them instead of running with auth off or a blank secret."""
    assert _REQUIRED_VALUE.match(str(_services()[service]["environment"][variable]))


def test_nginx_substitutes_only_the_repository_variables() -> None:
    """Other $variables in the template belong to nginx and must stay as written."""
    assert _services()["nginx"]["environment"]["NGINX_ENVSUBST_FILTER"] == "^IMG_CLASSIFIER_"


def test_nginx_renders_the_template_from_the_repository() -> None:
    """The nginx config is the template the integration tests run against."""
    volumes = _services()["nginx"]["volumes"]

    assert (
        "./nginx/templates/default.conf.template:/etc/nginx/templates/default.conf.template:ro"
        in volumes
    )


def test_secure_cookie_and_pkce_are_on() -> None:
    """The session cookie is HTTPS-only and the code exchange uses PKCE."""
    environment = _services()["oauth2-proxy"]["environment"]

    assert (
        environment["OAUTH2_PROXY_COOKIE_SECURE"],
        environment["OAUTH2_PROXY_CODE_CHALLENGE_METHOD"],
    ) == (
        "true",
        "S256",
    )


def test_no_service_takes_a_static_api_key() -> None:
    """Tokens are the only credential."""
    assert "API_KEY" not in _COMPOSE.read_text(encoding="utf-8")


def test_the_session_is_renewed_before_the_access_token_expires() -> None:
    """oauth2-proxy forwards the token and refreshes it inside Keycloak's five minutes."""
    environment = _services()["oauth2-proxy"]["environment"]

    assert (
        environment["OAUTH2_PROXY_PASS_ACCESS_TOKEN"],
        environment["OAUTH2_PROXY_COOKIE_REFRESH"],
    ) == ("true", "4m")


@pytest.mark.parametrize("service", ["api", "nginx", "oauth2-proxy"])
def test_containers_are_locked_down(service: str) -> None:
    """Read-only root filesystem, no capabilities by default, no privilege gain, bounded size."""
    definition = _services()[service]

    assert definition["read_only"] is True
    assert definition["cap_drop"] == ["ALL"]
    assert definition["security_opt"] == ["no-new-privileges:true"]
    assert re.fullmatch(r"\d+[mg]", str(definition["mem_limit"]))
    assert isinstance(definition["pids_limit"], int)


def test_nginx_regains_only_the_capabilities_it_needs() -> None:
    """Its entrypoint starts as root, changes user, binds ports 80 and 443 and reads the key."""
    added = _services()["nginx"]["cap_add"]

    assert sorted(added) == ["CHOWN", "DAC_READ_SEARCH", "NET_BIND_SERVICE", "SETGID", "SETUID"]


def test_the_api_keeps_its_data_outside_the_read_only_image() -> None:
    """The database, models, datasets and training output live on volumes, not the image."""
    volumes = _services()["api"]["volumes"]

    assert sorted(volumes) == [
        "api-data:/app/apps/api/data",
        "api-share:/home/app/.local/share/img_classifier",
    ]


def test_nginx_accepts_batches_of_full_size_images_by_default() -> None:
    """The edge's body limit defaults to more than 100 files at the API's per-file limit."""
    environment = _services()["nginx"]["environment"]

    assert environment["IMG_CLASSIFIER_MAX_BODY_SIZE"] == "${IMG_CLASSIFIER_MAX_BODY_SIZE:-1g}"


def test_oauth2_proxy_trusts_forwarded_headers_only_from_loopback() -> None:
    """Only local nginx should supply forwarded headers."""
    environment = _services()["oauth2-proxy"]["environment"]

    assert environment["OAUTH2_PROXY_TRUSTED_PROXY_IPS"] == "127.0.0.1/32"
