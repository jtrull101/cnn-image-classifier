"""Everything the build, CI and the browser fetch is pinned to an exact version."""

import base64
import hashlib
import re
import tomllib
from pathlib import Path
from urllib.parse import unquote

import pytest
import yaml


pytestmark = pytest.mark.unit

_ROOT = Path(__file__).parents[2]
_WORKFLOWS = sorted((_ROOT / ".github" / "workflows").glob("*.yml"))
_TEMPLATES = sorted((_ROOT / "apps" / "api" / "img_classifier_api" / "templates").rglob("*.html"))
_EXACT_PYTHON = re.compile(r"^\d+\.\d+\.\d+$")
_ASSET_TAG = re.compile(r"<(script|link)\b[^>]*>", re.IGNORECASE)
_EXTERNAL_URL = re.compile(r"""(?:src|href)=["'](https://[^"']+)["']""")
_EXACT_VERSION_IN_URL = re.compile(r"[@/]\d+\.\d+\.\d+(?:[/.]|$)")
_INTEGRITY = re.compile(r"""integrity=["']sha384-[A-Za-z0-9+/]{64}["']""")


def _workflow(path: Path) -> dict:
    """The parsed workflow file."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _steps(workflow: dict) -> list[dict]:
    """Every step of every job."""
    return [step for job in workflow["jobs"].values() for step in job.get("steps", [])]


@pytest.mark.parametrize("workflow", _WORKFLOWS, ids=lambda path: path.name)
def test_jobs_run_on_a_fixed_runner_image(workflow: Path) -> None:
    """`ubuntu-latest` moves to a new release without a reviewed commit."""
    runners = {job["runs-on"] for job in _workflow(workflow)["jobs"].values()}

    assert "ubuntu-latest" not in runners


@pytest.mark.parametrize("workflow", _WORKFLOWS, ids=lambda path: path.name)
def test_python_is_installed_at_an_exact_patch_version(workflow: Path) -> None:
    """A minor version alone would pick up each new patch release."""
    parsed = _workflow(workflow)
    versions = [
        step["run"].split("uv python install", 1)[1].split()[0]
        for step in _steps(parsed)
        if "uv python install" in step.get("run", "")
    ]
    # A step that installs the matrix's version is covered by the matrix entries checked below.
    versions = [v for v in versions if v != "${{"]
    for job in parsed["jobs"].values():
        matrix = job.get("strategy", {}).get("matrix", {})
        versions += [entry["python-version"] for entry in matrix.get("include", [])]
        versions += matrix.get("python-version", [])

    assert [v for v in versions if not _EXACT_PYTHON.fullmatch(v)] == []


@pytest.mark.parametrize("template", _TEMPLATES, ids=lambda path: path.name)
def test_external_assets_have_an_exact_version_and_an_integrity_hash(template: Path) -> None:
    """A CDN file that changes, or is swapped, must not run in the page unnoticed."""
    problems = []
    for tag in _ASSET_TAG.finditer(template.read_text(encoding="utf-8")):
        for url in _EXTERNAL_URL.findall(tag.group(0)):
            if "preconnect" in tag.group(0):
                continue
            if not _EXACT_VERSION_IN_URL.search(url):
                problems.append(f"{url}: no exact version")
            if not _INTEGRITY.search(tag.group(0)):
                problems.append(f"{url}: no sha384 integrity")

    assert problems == []


def test_ui_build_compares_a_fresh_directory_with_the_committed_assets() -> None:
    """Rebuilding in place masks missing files and leaves stale assets untouched."""
    workflow = _workflow(_ROOT / ".github/workflows/pr-checks.yml")
    commands = next(
        step["run"] for step in _steps(workflow) if "make ui-assets" in step.get("run", "")
    )
    assert "generated=$(mktemp -d)" in commands
    assert 'make ui-assets UI_ASSETS="$generated"' in commands
    assert 'diff -ru apps/api/img_classifier_api/static/ui "$generated"' in commands


@pytest.mark.parametrize("router", ("history", "analytics"))
def test_dashboard_fragments_use_compiled_theme_classes(router: str) -> None:
    """HTMX fragments must use the active theme and have styles in the shipped bundle."""
    app = _ROOT / "apps/api/img_classifier_api"
    source = (app / "routers" / f"{router}.py").read_text(encoding="utf-8")
    css = (app / "static/ui/bundle.css").read_text(encoding="utf-8")
    classes = {name for group in re.findall(r'class="([^"]+)"', source) for name in group.split()}
    assert classes
    for name in sorted(classes):
        selector = "." + name.replace(":", r"\:").replace("/", r"\/")
        assert re.search(re.escape(selector) + r"(?=[\s:,{.])", css)
        assert "-gray-" not in name


def test_api_runtime_is_pinned_and_does_not_restore_the_vulnerable_base() -> None:
    """Prevent reintroducing the runtime with CVE-2026-146838 while the scan checks new pins."""
    dockerfile = (_ROOT / "apps/api/Dockerfile").read_text(encoding="utf-8")
    runtime = [line.split()[1] for line in dockerfile.splitlines() if line.startswith("FROM ")][-1]
    repository, separator, digest = runtime.partition("@sha256:")
    assert separator
    assert re.fullmatch(r"registry\.access\.redhat\.com/ubi10/ubi-micro:\d+\.\d+-\d+", repository)
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert digest != "147226966a55b5d45e282d5c504872f2b0abcc2ef2a3a7eba44f8e175f872bdd"


_DEBIAN_LOCK = _ROOT / "apps/api/debian.lock"
_SNAPSHOT = re.compile(
    r"https://snapshot\.debian\.org/archive/debian(?:-security)?/"
    r"(?P<stamp>\d{8}T\d{6}Z)/pool/(?:updates/)?main/[^/]+/[^/]+/(?P<archive>[^/]+\.deb)"
)


def test_debian_install_uses_only_verified_archives() -> None:
    """The image must not resolve packages or upgrade them against a moving repository."""
    dockerfile = (_ROOT / "apps/api/Dockerfile").read_text(encoding="utf-8")
    assert "apt-get update" not in dockerfile
    assert "apt-get upgrade" not in dockerfile
    assert "apps/api/debian.lock" in dockerfile
    assert 'apt-helper download-file "$url" "/debs/$file" "SHA256:$digest"' in dockerfile
    assert "install -d -o _apt /debs" in dockerfile
    assert "RUN --network=none DEBIAN_FRONTEND=noninteractive apt-get install" in dockerfile
    assert "--no-install-recommends /debs/*.deb" in dockerfile


def test_debian_lock_covers_the_runtime_libraries() -> None:
    """Each package must come from the same dated snapshot with a unique exact version."""
    stamps: set[str] = set()
    packages: set[str] = set()
    for line in _DEBIAN_LOCK.read_text(encoding="utf-8").splitlines():
        digest, file, url = line.split()
        assert re.fullmatch(r"[a-f0-9]{64}", digest)
        match = _SNAPSHOT.fullmatch(url)
        assert match, url
        stamps.add(match["stamp"])
        name, version, arch = unquote(file).split("_")
        assert re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", name)
        assert re.fullmatch(r"(?:\d+:)?\d[0-9A-Za-z.+~-]*", version)
        assert arch in {"amd64.deb", "all.deb"}
        # Debian stores the epoch in APT's cache filename but omits it in the pool.
        assert unquote(match["archive"]) == f"{name}_{version.split(':')[-1]}_{arch}"
        assert name not in packages
        packages.add(name)

    assert len(stamps) == 1
    assert {
        "libglib2.0-0t64",
        "libsm6",
        "libxext6",
        "libxrender1",
        "libgomp1",
        "libgl1",
    } <= packages


@pytest.mark.parametrize("filename", ["htmx.min.js", "alpine.min.js", "chart.umd.js"])
def test_local_script_integrity(filename: str) -> None:
    """The browser must accept exactly the script bytes built from the UI lockfile."""
    app = _ROOT / "apps/api/img_classifier_api"
    content = (app / "static/ui" / filename).read_bytes()
    digest = base64.b64encode(hashlib.sha384(content).digest()).decode("ascii")
    template = (app / "templates/base.html").read_text(encoding="utf-8")
    scripts = [
        tag.group(0)
        for tag in _ASSET_TAG.finditer(template)
        if tag.group(1) == "script" and f'src="/static/ui/{filename}"' in tag.group(0)
    ]
    assert len(scripts) == 1
    assert f'integrity="sha384-{digest}"' in scripts[0]


def test_rpc_build_backend_is_locked() -> None:
    """All direct requirements of the isolated RPC backend resolve to hashed workspace pins."""
    lock = tomllib.loads((_ROOT / "uv.lock").read_text("utf-8"))
    proto = tomllib.loads((_ROOT / "proto/pyproject.toml").read_text("utf-8"))
    packages = {
        f"{pkg['name']}=={pkg['version']}"
        for pkg in lock["package"]
        if pkg.get("wheels") and all(wheel["hash"].startswith("sha256:") for wheel in pkg["wheels"])
    }
    assert set(proto["build-system"]["requires"]) <= packages


def test_docker_workspace_build_is_offline() -> None:
    """Workspace packages must build with the locked backend, without implicit downloads."""
    dockerfile = (_ROOT / "apps/api/Dockerfile").read_text(encoding="utf-8")
    setup, source = dockerfile.split("COPY packages/ packages/", maxsplit=1)
    assert "--group rpc-build" in setup
    assert "RUN --network=none uv sync --locked" in source
    assert "--no-build-isolation" in source
    assert "--offline" in source


def test_local_font_seed_is_not_an_image_input() -> None:
    """The runtime must generate its own Matplotlib index from the installed fonts."""
    patterns = (_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "apps/api/img_classifier_api/_font_cache" in patterns
