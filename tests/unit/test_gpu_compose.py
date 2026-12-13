"""The Compose stack gives the API the GPU when Docker can provide one, else the CPU."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml


pytestmark = pytest.mark.unit

_ROOT = Path(__file__).parents[2]
_SCRIPT = _ROOT / "scripts" / "compose-files.sh"
_BASE = "-f docker-compose.yml"
_WITH_GPU = "-f docker-compose.yml -f docker-compose.gpu.yml"
_WITH_XLA = "-f docker-compose.yml -f docker-compose.gpu.yml -f docker-compose.xla.yml"
_NVIDIA_RUNTIMES = '{"io.containerd.runc.v2":{},"nvidia":{"path":"nvidia-container-runtime"}}'
_PLAIN_RUNTIMES = '{"io.containerd.runc.v2":{},"runc":{"path":"runc"}}'
_NVIDIA_CDI = '[{"Source":"cdi","ID":"nvidia.com/gpu=all"}]'
_NO_DEVICES = "null"


def _files(
    tmp_path: Path,
    runtimes: str,
    devices: str,
    setting: str | None = None,
    exit_code: int = 0,
    tools: Path | None = None,
) -> str:
    """The compose file arguments the script prints, for a Docker that reports these facts."""
    docker = tmp_path / "docker"
    docker.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        f"  *Runtimes*) echo '{runtimes}' ;;\n"
        f"  *DiscoveredDevices*) echo '{devices}' ;;\n"
        "esac\n"
        f"exit {exit_code}\n",
        encoding="utf-8",
    )
    docker.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
    env.pop("IMG_CLASSIFIER_GPU", None)
    if setting is not None:
        env["IMG_CLASSIFIER_GPU"] = setting
    # Point at a folder that does not exist unless the test makes one, so the real ./cuda-tools
    # on a developer's machine never changes the answer.
    env["IMG_CLASSIFIER_CUDA_TOOLS"] = str(tools or tmp_path / "no-cuda-tools")
    return subprocess.run(
        ["bash", str(_SCRIPT)], cwd=_ROOT, env=env, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.mark.parametrize(
    ("runtimes", "devices", "setting", "exit_code", "expected"),
    [
        pytest.param(_NVIDIA_RUNTIMES, _NO_DEVICES, None, 0, _WITH_GPU, id="nvidia-runtime->gpu"),
        pytest.param(_PLAIN_RUNTIMES, _NVIDIA_CDI, None, 0, _WITH_GPU, id="cdi-device->gpu"),
        pytest.param(_PLAIN_RUNTIMES, _NO_DEVICES, None, 0, _BASE, id="no-gpu-support->cpu"),
        pytest.param(_NVIDIA_RUNTIMES, _NO_DEVICES, "auto", 0, _WITH_GPU, id="auto->gpu"),
        pytest.param(_NVIDIA_RUNTIMES, _NO_DEVICES, "off", 0, _BASE, id="off+nvidia->cpu"),
        pytest.param(_NVIDIA_RUNTIMES, _NO_DEVICES, "OFF", 0, _BASE, id="OFF+nvidia->cpu"),
        pytest.param(_NVIDIA_RUNTIMES, _NO_DEVICES, "", 0, _WITH_GPU, id="blank+nvidia->gpu"),
        pytest.param("", "", None, 1, _BASE, id="docker-fails->cpu"),
    ],
)
def test_the_gpu_file_is_added_only_when_docker_can_provide_a_gpu(
    tmp_path: Path, runtimes: str, devices: str, setting: str | None, exit_code: int, expected: str
) -> None:
    """Detection is automatic; `IMG_CLASSIFIER_GPU=off` forces the CPU."""
    assert _files(tmp_path, runtimes, devices, setting, exit_code) == expected


def test_an_unknown_gpu_setting_is_refused(tmp_path: Path) -> None:
    """A typo must not quietly run on the wrong device."""
    docker = tmp_path / "docker"
    docker.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    docker.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "IMG_CLASSIFIER_GPU": "maybe",
    }

    result = subprocess.run(
        ["bash", str(_SCRIPT)], cwd=_ROOT, env=env, check=False, capture_output=True, text=True
    )

    assert (result.returncode, "IMG_CLASSIFIER_GPU" in result.stderr) == (1, True)


def test_the_gpu_file_reserves_every_gpu_for_the_api_only() -> None:
    """Only the API runs models; nothing else in the stack should hold the card."""
    override = yaml.safe_load((_ROOT / "docker-compose.gpu.yml").read_text(encoding="utf-8"))

    devices = override["services"]["api"]["deploy"]["resources"]["reservations"]["devices"]

    assert (list(override["services"]), devices) == (
        ["api"],
        [{"driver": "nvidia", "count": "all", "capabilities": ["gpu"]}],
    )


def test_make_targets_use_the_detected_compose_files() -> None:
    """`make up` and the throwaway Keycloak stack both pick the GPU up automatically."""
    makefile = (_ROOT / "Makefile").read_text(encoding="utf-8")

    assert makefile.count("$(shell bash scripts/compose-files.sh)") == 1
    assert "docker compose $(COMPOSE_FILES) up --build -d" in makefile
    local = (
        "docker compose --env-file keycloak/local.env $(COMPOSE_FILES)"
        " -f docker-compose.keycloak.yml"
    )
    assert local in makefile


def test_compose_passes_the_device_setting_to_the_api() -> None:
    """`IMG_CLASSIFIER_DEVICE` reaches the container; blank leaves the default (auto)."""
    compose = yaml.safe_load((_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))

    assert (
        compose["services"]["api"]["environment"]["IMG_CLASSIFIER_DEVICE"]
        == "${IMG_CLASSIFIER_DEVICE:-}"
    )


def test_test_workers_share_the_gpu_instead_of_each_reserving_it() -> None:
    """Without memory growth, parallel workers on a GPU host crash each other."""
    assert os.environ["TF_FORCE_GPU_ALLOW_GROWTH"] == "true"


@pytest.mark.parametrize(
    ("runtimes", "setting", "ptxas_present", "expected"),
    [
        pytest.param(_NVIDIA_RUNTIMES, None, True, _WITH_XLA, id="gpu+ptxas->xla"),
        pytest.param(_NVIDIA_RUNTIMES, None, False, _WITH_GPU, id="gpu-without-ptxas->plain-gpu"),
        pytest.param(_PLAIN_RUNTIMES, None, True, _BASE, id="cpu+ptxas->cpu"),
        pytest.param(_NVIDIA_RUNTIMES, "off", True, _BASE, id="off+ptxas->cpu"),
    ],
)
def test_the_xla_file_is_added_only_for_a_gpu_with_ptxas_fetched(
    tmp_path: Path, runtimes: str, setting: str | None, ptxas_present: bool, expected: str
) -> None:
    """XLA is opt-in: `make cuda-tools` puts ptxas in the folder, and only then is it mounted."""
    tools = tmp_path / "cuda-tools"
    if ptxas_present:
        (tools / "bin").mkdir(parents=True)
        (tools / "bin" / "ptxas").touch()

    assert _files(tmp_path, runtimes, _NO_DEVICES, setting, tools=tools) == expected


def test_the_xla_file_mounts_ptxas_where_tensorflow_looks_for_it() -> None:
    """TensorFlow looks in the nvidia package's cuda_nvcc/bin, so the mount lands there."""
    compose = yaml.safe_load((_ROOT / "docker-compose.xla.yml").read_text(encoding="utf-8"))

    assert compose["services"]["api"]["volumes"] == [
        "${IMG_CLASSIFIER_CUDA_TOOLS:-./cuda-tools}/bin:/app/site-packages/nvidia/cuda_nvcc/bin:ro"
    ]
