"""The compose stack gives the API the GPU when Docker can provide one, and the CPU if not.

It starts only the `api` service, with the compose files `make up` would choose on this machine,
and reads the device the running container reports. On a host without a GPU the same test asserts
the CPU, so the fallback is proved there and the GPU path wherever a GPU is present.
"""

import json
import os
import secrets
import subprocess
import uuid
from collections.abc import Generator
from pathlib import Path

import pytest


_STARTUP_SECONDS = 900
pytestmark = [
    pytest.mark.integration,
    pytest.mark.image,
    pytest.mark.slow,
    pytest.mark.xdist_group("compose_gpu"),
    pytest.mark.timeout(_STARTUP_SECONDS + 120),
]

_ROOT = Path(__file__).parents[2]
_HEALTH_PROBE = (
    "import urllib.request; "
    "print(urllib.request.urlopen('http://127.0.0.1:5042/health', timeout=10).read().decode())"
)


def _compose_files() -> list[str]:
    """The `-f` arguments `make up` would use here."""
    chosen = subprocess.run(
        ["bash", str(_ROOT / "scripts" / "compose-files.sh")],
        cwd=_ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout
    return chosen.split()


@pytest.fixture
def api_project(tmp_path: Path) -> Generator[list[str]]:
    """A running `api` service in its own project, as the `docker compose` command prefix."""
    project = f"classifier-gpu-{uuid.uuid4().hex[:8]}"
    # The device probe only needs loopback. Isolate it from any live classifier.
    isolated = tmp_path / "isolated.yml"
    isolated.write_text("services: {api: {network_mode: none}}", encoding="utf-8")
    prefix = [
        "docker",
        "compose",
        "--project-name",
        project,
        *_compose_files(),
        "-f",
        str(isolated),
    ]
    env = {
        **os.environ,
        # The server refuses to start without an issuer; /health never contacts it.
        "IMG_CLASSIFIER_OIDC_ISSUER_URL": "https://keycloak.invalid/realms/ci",
        # Compose reads every service's required settings, though only `api` starts. These are
        # never used, and generated here so no secret-like value is committed.
        "IMG_CLASSIFIER_OIDC_CLIENT_ID": "unused",
        "IMG_CLASSIFIER_OIDC_CLIENT_SECRET": secrets.token_hex(16),
        "IMG_CLASSIFIER_OIDC_COOKIE_SECRET": secrets.token_hex(16),
        "IMG_CLASSIFIER_PUBLIC_URL": "https://localhost",
    }
    try:
        subprocess.run(
            [
                *prefix,
                "up",
                "--build",
                "--detach",
                "--wait",
                "--wait-timeout",
                "600",
                "--no-deps",
                "api",
            ],
            cwd=_ROOT,
            env=env,
            check=True,
            capture_output=True,
            text=True,
            timeout=_STARTUP_SECONDS,
        )
        yield prefix
    finally:
        subprocess.run(
            [*prefix, "down", "--volumes"],
            cwd=_ROOT,
            env=env,
            check=False,
            capture_output=True,
            timeout=300,
        )


def test_make_up_gives_the_api_the_gpu_when_docker_can_provide_one(api_project: list[str]) -> None:
    """The stack's own files, not the test, decide: a GPU host gets `gpu`, any other gets `cpu`."""
    expects_gpu = "docker-compose.gpu.yml" in api_project

    health = json.loads(
        subprocess.run(
            [*api_project, "exec", "-T", "api", "python", "-c", _HEALTH_PROBE],
            cwd=_ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=120,
        ).stdout
    )

    assert (health["compute_device"], health["gpu_count"] >= 1) == (
        ("gpu", True) if expects_gpu else ("cpu", False)
    )
